"""The parts of a WebGPU frame: X3D layer stacks and several views, drawn and picked as desktop GL draws and picks them."""

import numpy as np
import pytest

from OpenGLContext.events.mouseevents import MouseButtonEvent
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes

SIZE = (96, 96)
DEPTH_TOLERANCE = 1e-5


@pytest.fixture
def both_apis_are_available():
    for api in ('gl', 'webgpu'):
        reason = api_unavailable(api)
        if reason:
            pytest.skip(reason)


def colour_of(path):
    """Which of the scenes' glowing shapes ``path`` ends in: ``red``, ``green`` or ``blue``."""
    material = path[-1].appearance.material
    channels = tuple(int(round(float(value))) for value in material.emissiveColor)
    return {(1, 0, 0): 'red', (0, 1, 0): 'green', (0, 0, 1): 'blue'}[channels]


def clicked(api, scene, points):
    """For each point, the shape (by its colour, None for none), the layer node's number among the LayerSet's, and the depth."""
    found = {}

    def hit(event):
        paths = event.getObjectPaths()
        shape = colour_of(paths[0]) if paths and paths[0] else None
        layer = event.layer
        found[tuple(int(v) for v in event.getPickPoint())] = (shape, layer, float(event.viewCoordinate[2]))

    with scene_context(scene, size=SIZE, api=api, ibl='off') as context:
        context.addEventHandler('mousebutton', button=0, state=1, function=hit)
        context.OnDraw(force=1)
        for x, y in points:
            event = MouseButtonEvent()
            event.button, event.state, event.modifiers, event.pickPoint = 0, 1, (0, 0, 0), (x, y)
            context.addPickEvent(event)
            context.OnDraw(force=1)
            context.flushPendingPicks()
        layers = {}
        for node in scene.renderedChildren():
            if type(node).__name__ == 'LayerSet':
                layers = {id(layer): number for number, layer in enumerate(node.layers, 1)}
    return {point: (shape, layers.get(id(layer), 0 if layer is None else None), depth)
            for point, (shape, layer, depth) in found.items()}


POINTS = [(48, 48), (6, 6), (20, 70), (80, 30)]


@pytest.mark.usefixtures('both_apis_are_available')
@pytest.mark.parametrize('name', sorted(scenes.LAYER_PICK_SCENES))
def test_a_pick_is_resolved_through_the_layer_that_drew_it_as_on_desktop_gl(name):
    desktop = clicked('gl', scenes.LAYER_PICK_SCENES[name](), POINTS)
    webgpu = clicked('webgpu', scenes.LAYER_PICK_SCENES[name](), POINTS)
    assert desktop.keys() == set(POINTS) and webgpu.keys() == set(POINTS), 'every event was delivered'
    assert {shape for shape, _layer, _depth in desktop.values()} >= {'red'}, 'the scene has the world to pick'
    for point in POINTS:
        assert webgpu[point][0] == desktop[point][0], 'the shape at %s' % (point,)
        assert webgpu[point][1] == desktop[point][1], 'the layer at %s' % (point,)
        assert webgpu[point][2] == pytest.approx(desktop[point][2], abs=DEPTH_TOLERANCE), 'the depth at %s' % (point,)


class TestThePartsOfAFrame:
    @pytest.fixture(autouse=True)
    def webgpu_is_available(self):
        reason = api_unavailable('webgpu')
        if reason:
            pytest.skip(reason)

    def plan(self, scene, **definition):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(scene, size=SIZE, api='webgpu', ibl='off', **definition) as context:
            drawn_image(context)
            pass_ = webgpu_pass(context)
            yield context, pass_, pass_.prepare(context)

    def planned(self, scene, **definition):
        return next(self.plan(scene, **definition))[2]

    def test_a_scene_with_no_layers_is_one_part_and_has_no_stack(self):
        planned = self.planned(scenes.box())
        assert planned.stack == [] and planned.part is None

    def test_each_layer_of_a_stack_is_a_part_bottom_first(self):
        planned = self.planned(scenes.layer_over_the_one_beneath())
        assert [part.part.layer.plan.number for part in planned.stack] == [0, 1]
        assert all(part.part.rect == (0, 0) + SIZE for part in planned.stack)

    def test_the_order_of_the_layer_set_is_the_order_of_the_parts(self):
        planned = self.planned(scenes.layer_zero_on_top())
        assert [part.part.layer.plan.number for part in planned.stack] == [1, 0]

    def test_a_layer_out_of_the_order_or_hidden_is_not_a_part(self):
        for scene in (scenes.layer_left_out_of_the_order(), scenes.hidden_layer()):
            assert [part.part.layer.plan.number for part in self.planned(scene).stack] == [0]

    def test_each_part_draws_the_shapes_of_its_layer(self):
        planned = self.planned(scenes.layer_over_the_one_beneath())
        counts = [len([draw for draw in part.draws if draw.kind == 'mesh']) for part in planned.stack]
        assert counts == [1, 1]
        assert planned.stack[0].draws_of_shapes[0] is not planned.stack[1].draws_of_shapes[0]

    def test_a_layer_in_a_viewport_is_a_part_of_that_rectangle(self):
        planned = self.planned(scenes.layer_in_its_viewport())
        assert [part.part.rect for part in planned.stack] == [(0, 0, 96, 96), (48, 48, 48, 48)]

    def test_a_viewport_group_is_a_part_of_the_layer_clipped_by_it(self):
        planned = self.planned(scenes.viewport_group())
        assert [part.part.rect for part in planned.stack] == [(0, 0, 96, 96), (0, 0, 48, 96)]

    def test_a_layer_other_than_the_bottom_clears_the_depth_where_it_is_drawn(self):
        planned = self.planned(scenes.layer_over_the_one_beneath())
        assert [(part.part.layer.first, part.part.layer.bottom) for part in planned.stack] == [(True, True), (True, False)]

    def test_each_part_has_the_lights_of_its_own_layer(self):
        planned = self.planned(scenes.a_light_lights_only_its_layer())
        # The fourth value of the frame's display vector is the number of lights in use.
        counts = [int(np.frombuffer(plan.frame_block[80:96], np.float32)[3]) for plan in planned.stack]
        assert counts == [0, 1]

    def test_each_part_has_a_slot_of_the_frame_buffer_once_uploaded(self):
        for _context, pass_, planned in self.plan(scenes.layer_over_the_one_beneath()):
            pass_.uploads.upload(pass_.frame_state.device, planned, 0)
            assert [plan.frame_slot for plan in planned.stack] == [0, 1]

    def test_the_part_navigation_drives_is_the_plan_prepare_answers(self):
        planned = self.planned(scenes.two_layers_with_two_viewpoints())
        assert planned.part is not None and planned.part.navigated
        assert planned.part.layer.plan.number == 1

    def test_a_pick_event_has_the_draws_of_every_part_and_one_table_of_paths(self):
        from OpenGLContext.events.mouseevents import MouseButtonEvent
        from OpenGLContext.passes.renderpass import webgpu_pass

        scene = scenes.pickable_layer('true')
        with scene_context(scene, size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            event = MouseButtonEvent()
            event.button, event.state, event.modifiers, event.pickPoint = 0, 1, (0, 0, 0), (48, 48)
            context.addPickEvent(event)
            planned = webgpu_pass(context).prepare(context)
        assert len(planned.pick_paths) == 2
        assert [len(plan.pick_draws) for plan in planned.stack] == [1, 1]
        assert sorted(draw.first_instance for plan in planned.stack for draw in plan.pick_draws) == [1, 2]


class TestSeveralViews:
    @pytest.fixture(autouse=True)
    def webgpu_is_available(self):
        reason = api_unavailable('webgpu')
        if reason:
            pytest.skip(reason)

    def drawn(self, scene, base, **definition):
        with scene_context(scene, size=(128, 128), api='webgpu', ibl='off', base=base, **definition) as context:
            for _ in range(3):
                image = drawn_image(context)
        return image.astype(int)

    def test_the_views_that_face_the_sphere_blend_it_over_the_box(self):
        image = self.drawn(scenes.BLENDED_VIEW_SCENE(), scenes.quad_views_context())
        # The front view and the perspective view: the sphere's red over the box's green.
        for row, column in ((32, 96), (96, 96)):
            red, green, _blue = image[row, column]
            assert red > 40 and green > 25, (row, column, image[row, column])

    def test_a_view_styled_with_a_background_colour_is_cleared_to_it(self):
        image = self.drawn(scenes.views_of_a_lit_scene(), scenes.quad_views_context())
        # The three orthographic views have the editor's grey, the window's own view the scene's black.
        assert image[2, 2].tolist() == [82, 84, 89] and image[2, 66].tolist() == [82, 84, 89]
        assert image[66, 2].tolist() == [82, 84, 89] and image[66, 66].tolist() == [0, 0, 0]


def clicked_in_views(api, children, points, base):
    """For each point, the index among the scene's shapes of the one picked (None for none) and the window depth."""
    shapes = scenes.shapes_of(children)
    found = {}

    def hit(event):
        paths = event.getObjectPaths()
        node = paths[0][-1] if paths and paths[0] else None
        index = None if node is None else next(i for i, shape in enumerate(shapes) if shape is node)
        found[tuple(int(v) for v in event.getPickPoint())] = (index, float(event.viewCoordinate[2]))

    with scene_context(children, size=(128, 128), api=api, ibl='off', base=base) as context:
        context.addEventHandler('mousebutton', button=0, state=1, function=hit)
        context.OnDraw(force=1)
        for x, y in points:
            event = MouseButtonEvent()
            event.button, event.state, event.modifiers, event.pickPoint = 0, 1, (0, 0, 0), (x, y)
            context.addPickEvent(event)
            context.OnDraw(force=1)
            context.flushPendingPicks()
    return found


@pytest.mark.usefixtures('both_apis_are_available')
def test_a_pick_in_each_view_finds_the_shape_and_depth_it_finds_on_desktop_gl():
    # Points over the box and the sphere in each of the four views, and over nothing.
    points = [(x, y) for y in (20, 44, 84, 108) for x in (10, 30, 50, 74, 94, 114)]
    desktop = clicked_in_views('gl', scenes.views_of_a_lit_scene(), points, scenes.quad_views_context())
    webgpu = clicked_in_views('webgpu', scenes.views_of_a_lit_scene(), points, scenes.quad_views_context())
    assert desktop.keys() == set(points) and webgpu.keys() == set(points), 'every event was delivered'
    assert {index for index, _depth in desktop.values()} >= {0, 1}, 'both shapes are picked somewhere'
    for point in points:
        assert webgpu[point][0] == desktop[point][0], 'the shape at %s' % (point,)
        assert webgpu[point][1] == pytest.approx(desktop[point][1], abs=1e-5), 'the depth at %s' % (point,)
