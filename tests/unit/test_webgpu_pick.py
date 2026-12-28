"""A pick on WebGPU finds the object and the depth a pick on desktop GL finds.

Both draw the scene and resolve the pointer events of one frame: the path each event carries ends in
one of the scene's shapes, or is empty over nothing, and the event's view coordinate holds the window
depth under the pointer.  The same points are picked on both and the answers compared.
"""

import numpy as np
import pytest

from OpenGLContext.passes.devicestatics import DeviceStatics  # noqa: E402 after the skip
from OpenGLContext.events.mouseevents import MouseButtonEvent
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import scene_context
from tests.unit import webgpu_scenes as scenes

SIZE = (96, 96)
#: The window depth the two APIs agree on: a 24 bit depth buffer on one and 32 bit float on the other, 6e-8 apart at most.
DEPTH_TOLERANCE = 1e-5
POINTS = [(x, y) for y in (10, 34, 48, 62, 86) for x in (10, 34, 48, 62, 86)]


@pytest.fixture(autouse=True)
def both_apis_are_available():
    for api in ('gl', 'webgpu'):
        reason = api_unavailable(api)
        if reason:
            pytest.skip(reason)


def picked(api, children, points=POINTS, **definition):
    """For each point, the index among the scene's shapes of the one picked (None for none), the depth, and the event."""
    shapes = scenes.shapes_of(children)
    found = {}

    def hit(event):
        paths = event.getObjectPaths()
        node = paths[0][-1] if paths and paths[0] else None
        index = None if node is None else next(i for i, shape in enumerate(shapes) if shape is node)
        found[tuple(int(v) for v in event.getPickPoint())] = (index, float(event.viewCoordinate[2]), event)

    definition = {'ibl': 'off', 'shadowCascades': 2, 'transmission': 'full', **definition}
    with scene_context(children, size=SIZE, api=api, **definition) as context:
        context.addEventHandler('mousebutton', button=0, state=1, function=hit)
        context.OnDraw(force=1)
        for x, y in points:
            # One click a frame: events of one kind in one frame are the same news twice, and only the last is answered
            event = MouseButtonEvent()
            event.button, event.state, event.modifiers, event.pickPoint = 0, 1, (0, 0, 0), (x, y)
            context.addPickEvent(event)
            context.OnDraw(force=1)
            context.flushPendingPicks()
    return found


@pytest.mark.parametrize('name', sorted(scenes.PICK_SCENES))
def test_the_object_and_depth_under_each_point_match_desktop_gl(name):
    points = scenes.PICK_POINTS.get(name, POINTS)
    desktop = picked('gl', scenes.PICK_SCENES[name](), points)
    webgpu = picked('webgpu', scenes.PICK_SCENES[name](), points)
    assert desktop.keys() == set(points) and webgpu.keys() == set(points), 'every event was delivered'
    assert any(index is not None for index, _d, _e in desktop.values()), 'the scene has something to pick'
    for point in points:
        assert webgpu[point][0] == desktop[point][0], 'the shape at %s' % (point,)
        assert webgpu[point][1] == pytest.approx(desktop[point][1], abs=DEPTH_TOLERANCE), 'the depth at %s' % (point,)


class TestResolving:
    """What the pass makes of the events of a frame, and how it reads the targets."""

    def pick_one(self, children, point, **definition):
        found = picked('webgpu', children, points=[point], **definition)
        return found[point]

    def test_a_point_over_nothing_finds_no_path_and_the_far_depth(self):
        index, depth, event = self.pick_one([scenes.sun()], (30, 30))
        assert index is None and depth == 1.0
        assert event.getObjectPaths() == [[]]

    def test_a_point_outside_the_view_finds_nothing(self):
        index, depth, event = self.pick_one(scenes.pick_row(), (500, 500))
        assert index is None and depth == 1.0

    def test_the_event_carries_the_pixel_the_cameras_and_the_view(self):
        _index, _depth, event = self.pick_one(scenes.pick_row(), (48, 48))
        x, y, _z = event.viewCoordinate
        assert (x, y) == (48, 48)
        assert tuple(event.viewport) == (0, 0, 96, 96)
        assert np.asarray(event.modelViewMatrix).shape == (4, 4) and np.asarray(event.projectionMatrix).shape == (4, 4)

    def test_the_depth_unprojects_to_the_surface_that_was_picked(self):
        from OpenGLContext.scenegraph import basenodes

        scene = [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), scenes.sun(),
                 scenes.lit(basenodes.Box(size=(3.0, 3.0, 2.0)))]
        _index, depth, event = self.pick_one(scene, (48, 48))
        projection, modelview = np.asarray(event.projectionMatrix, float), np.asarray(event.modelViewMatrix, float)
        ndc = np.array([0.0, 0.0, 2.0 * depth - 1.0, 1.0])
        eye = ndc @ np.linalg.inv(projection)
        eye /= eye[3]
        world = eye @ np.linalg.inv(modelview)
        assert world[2] == pytest.approx(1.0, abs=2e-3), 'the front face of the box, at z 1'

    def test_a_frame_with_no_event_makes_no_pick_target(self):
        with scene_context(scenes.pick_row(), size=SIZE, api='webgpu', ibl='off') as context:
            context.OnDraw(force=1)
            assert 'pick' not in context._webgpuPass.report().stages

    def test_the_pick_target_is_kept_while_the_frame_is_the_same_size(self):
        found = {}

        def hit(event):
            found['paths'] = event.getObjectPaths()

        with scene_context(scenes.pick_row(), size=SIZE, api='webgpu', ibl='off') as context:
            context.addEventHandler('mousebutton', button=0, state=1, function=hit)
            held = None
            for _ in range(2):
                event = MouseButtonEvent()
                event.button, event.state, event.modifiers, event.pickPoint = 0, 1, (0, 0, 0), (48, 48)
                context.addPickEvent(event)
                context.OnDraw(force=1)
                context.flushPendingPicks()
                held = held or context._webgpuPass.picks.target
                assert context._webgpuPass.picks.target is held
        assert held is not None and held.size == SIZE and found['paths']

    def test_moves_that_no_handler_hears_are_not_resolved(self):
        from OpenGLContext.events.mouseevents import MouseMoveEvent

        with scene_context(scenes.pick_row(), size=SIZE, api='webgpu', ibl='off') as context:
            move = MouseMoveEvent()
            move.buttons, move.modifiers, move.pickPoint = (0,), (0, 0, 0), (48, 48)
            context.addPickEvent(move)
            context.OnDraw(force=1)
            assert 'pick' not in context._webgpuPass.report().stages
            assert not context.getPickEvents()

    def test_a_projection_is_trimmed_where_every_shape_has_bounds_and_is_not_where_one_has_none(self, monkeypatch):
        from OpenGLContext.passes.webgpupass import WebGPUPass

        def projection(**_):
            with scene_context(scenes.pick_row(), size=SIZE, api='webgpu', ibl='off') as context:
                context.OnDraw(force=1)
                return np.asarray(context._webgpuPass._projection)

        trimmed = projection()
        monkeypatch.setattr(DeviceStatics, 'volume_of', lambda self, shape: None)
        untrimmed = projection()
        assert trimmed[2][2] == pytest.approx(-0.99414, abs=1e-4) and trimmed[3][2] == pytest.approx(-0.59824, abs=1e-4)
        assert untrimmed[2][2] < -1.0 and untrimmed[3][2] == pytest.approx(-0.6, abs=1e-3)


class TestThePlainParts:
    def test_the_first_row_of_a_target_is_the_top_of_the_view(self):
        from OpenGLContext.passes import webgpupick

        assert [webgpupick.row_of(y, 96) for y in (0, 1, 95)] == [95, 94, 0]

    def test_an_event_gives_its_pixel_as_integers(self):
        from OpenGLContext.passes import webgpupick

        class Event:
            def getPickPoint(self):
                return (10.7, 3.2)

        assert webgpupick.pick_point(Event()) == (10, 3)

    def test_an_id_names_a_place_in_the_table_from_one_and_zero_is_nothing(self):
        from OpenGLContext.passes import webgpupick

        picks = webgpupick.resolve([None] * 4, [(1, 0.5), (2, 0.25), (0, 0.9), (7, 0.3)], ['a', 'b'])
        assert [p.path for p in picks] == ['a', 'b', [], []], 'an id past the table finds nothing'
        assert [p.depth for p in picks] == [0.5, 0.25, 0.9, 0.3], 'the depth is the nearest surface drawn there'

    def test_a_pixel_nothing_was_drawn_at_is_at_the_far_depth(self):
        from OpenGLContext.passes import webgpupick

        assert webgpupick.resolve([None], [(0, 0.0)], [])[0] == webgpupick.Pick([], 1.0)


class TestWithoutWaiting:
    """A frame that takes a pick copies the texel out and does not wait for it: the event comes on a frame that follows."""

    @pytest.fixture
    def context(self):
        with scene_context(scenes.pick_row(), size=SIZE, api='webgpu', ibl='off') as made:
            made.OnDraw(force=1)
            yield made

    @staticmethod
    def listen(context):
        """The events a handler on ``context`` is given; the handler is held by the context, which holds a handler weakly."""
        found = []

        def hit(event):
            found.append(event)

        context.__dict__.setdefault('_test_handlers', []).append(hit)
        context.addEventHandler('mousebutton', button=0, state=1, function=hit)
        return found

    def click(self, context, point=(48, 48)):
        found = self.listen(context)
        event = MouseButtonEvent()
        event.button, event.state, event.modifiers, event.pickPoint = 0, 1, (0, 0, 0), point
        context.addPickEvent(event)
        return found

    def test_no_texel_is_read_by_a_wait_of_its_own(self, context, monkeypatch):
        def refuse(*_args, **_kwargs):
            raise AssertionError('a pick read a texture and waited for it')

        monkeypatch.setattr(context.windowsystem.device, 'read_texture', refuse)
        found = self.click(context)
        context.OnDraw(force=1)
        context.flushPendingPicks()
        assert found and found[0].getObjectPaths()[0]

    def test_a_pick_that_the_gpu_has_not_finished_is_not_delivered_by_the_frame(self, context, monkeypatch):
        from OpenGLContext.passes import webgpupick

        monkeypatch.setattr(webgpupick.PickRead, 'ready', lambda self: False)
        found = self.click(context)
        context.OnDraw(force=1)
        pass_ = context._webgpuPass
        assert not found and pass_.report().picks_in_flight == 1
        context.OnDraw(force=1)
        assert not found, 'a later frame does not deliver it while the GPU is not done'
        assert context.flushPendingPicks() == 1
        assert found and not pass_.report().picks_in_flight

    def test_a_later_frame_delivers_it_once_the_gpu_is_done(self, context):
        found = self.click(context)
        context.OnDraw(force=1)
        for _ in range(200):
            if not context._webgpuPass.picks.batches:
                break
            context.OnDraw(force=1)
        context.DoEventCascade()
        assert found and not context._webgpuPass.report().picks_in_flight

    def test_the_event_is_answered_with_the_camera_of_the_frame_it_was_taken_in(self, context, monkeypatch):
        from OpenGLContext.passes import webgpupick

        monkeypatch.setattr(webgpupick.PickRead, 'ready', lambda self: False)
        found = self.click(context)
        context.OnDraw(force=1)
        taken = np.asarray(context._webgpuPass.picks.batches[0].model_view).copy()
        context.platform.position = (0, 0, 20)
        context.triggerRedraw(1)
        context.OnDraw(force=1)
        context.flushPendingPicks()
        assert np.allclose(np.asarray(found[0].modelViewMatrix), taken)

    def test_the_context_is_asked_for_another_frame_while_a_pick_is_in_flight(self, context, monkeypatch):
        from OpenGLContext.passes import webgpupick

        monkeypatch.setattr(webgpupick.PickRead, 'ready', lambda self: False)
        asked = []
        monkeypatch.setattr(context, 'triggerRedraw', lambda force=0: asked.append(force))
        self.click(context)
        context.OnDraw(force=1)
        assert asked
        context.flushPendingPicks()

    def test_past_the_most_in_flight_the_oldest_is_waited_for(self, context, monkeypatch):
        from OpenGLContext.passes import webgpupick

        monkeypatch.setattr(webgpupick.PickRead, 'ready', lambda self: False)
        found = self.listen(context)
        for index in range(context._webgpuPass.picks.MAX_PICKS_IN_FLIGHT + 2):
            event = MouseButtonEvent()
            event.button, event.state, event.modifiers, event.pickPoint = 0, 1, (0, 0, 0), (10 + index, 48)
            context.addPickEvent(event)
            context.OnDraw(force=1)
        assert context._webgpuPass.report().picks_in_flight == context._webgpuPass.picks.MAX_PICKS_IN_FLIGHT
        context.flushPendingPicks()
        assert len(found) == context._webgpuPass.picks.MAX_PICKS_IN_FLIGHT + 2

    def test_a_pick_in_flight_when_the_device_is_lost_is_answered_with_no_surface(self, context, monkeypatch):
        from OpenGLContext.passes import webgpupick
        from tests.unit.test_webgpu_device_loss import lose

        monkeypatch.setattr(webgpupick.PickRead, 'ready', lambda self: False)
        found = self.click(context)
        context.OnDraw(force=1)
        pass_ = context._webgpuPass
        assert not found and pass_.report().picks_in_flight == 1
        lose(context.windowsystem.device)
        context.OnDraw(force=1)
        context.DoEventCascade()
        assert len(found) == 1 and found[0].getObjectPaths() == [[]]
        assert not pass_.report().picks_in_flight

    def test_a_point_outside_the_targets_needs_no_copy(self, context):
        found = self.click(context, (500, 500))
        context.OnDraw(force=1)
        assert not context._webgpuPass.report().picks_in_flight, 'nothing was copied, so there was nothing to wait for'
        context.flushPendingPicks()
        assert found[0].getObjectPaths() == [[]]
