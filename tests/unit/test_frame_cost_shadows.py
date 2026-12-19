"""What the shadow pass costs a frame in which nothing it is fitted to has changed.

The cascades are fitted to the camera and the casters. A frame that finds both,
the light and the depth layers as the frame before left them draws nothing into
the maps and answers the same bindings; any of them changed draws the maps again.
"""
import numpy as np
import pytest

from OpenGLContext.passes import shadowmath
from OpenGLContext.passes.shadowmixin import ShadowMapMixin
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.memo import check_memo_inputs
from OpenGLContext.testing.scenes import drawn_image
from tests.unit.frame_costs import counting as _counting


def _lit(geometry, colour):
    return basenodes.Shape(geometry=geometry, appearance=basenodes.Appearance(
        material=PhysicalMaterial(baseColor=colour)))


class _Room:
    """Spheres over a floor, a light and a viewpoint, each a node a test edits"""

    def __init__(self, count=10):
        self.light = basenodes.DirectionalLight(direction=(-1, -1, -1))
        self.balls = [basenodes.Transform(translation=(0.6 * x - 0.3 * count, 0, -2), children=[
            _lit(basenodes.Sphere(radius=0.4), (0.8, 0.3, 0.2))]) for x in range(count)]
        floor = basenodes.Transform(translation=(0, -1, 0), children=[
            _lit(basenodes.Box(size=(20, 0.2, 20)), (0.6, 0.6, 0.6))])
        self.nodes = [self.light, *self.balls, floor]


def _frame(context):
    """The frame as it is presented: a read after the swap is of a back buffer whose contents are undefined (a double buffered window)."""
    return drawn_image(context)


@pytest.fixture
def room_context(scene_context):
    room = _Room()
    with scene_context(room.nodes, size=(96, 96), ibl='off', shadows=True, shadowCascades=2) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        yield room, context


def test_a_still_frame_draws_no_cascade_and_fits_none(room_context, monkeypatch):
    _room, context = room_context
    drawn = _counting(monkeypatch, ShadowMapMixin, '_renderDepth')
    fitted = _counting(monkeypatch, shadowmath, 'directional_cascade')
    _frame(context)
    assert not drawn and not fitted


def test_a_moved_camera_or_caster_or_light_draws_the_cascades(room_context, monkeypatch):
    room, context = room_context
    drawn = _counting(monkeypatch, ShadowMapMixin, '_renderDepth')
    for edit in (lambda: setattr(context.getViewPlatform(), 'position', (1, 6, 12)),
                 lambda: setattr(room.balls[2], 'translation', (0, 2, -2)),
                 lambda: setattr(room.light, 'direction', (-1, -2, -1))):
        drawn.clear()
        edit()
        _frame(context)
        assert drawn
        drawn.clear()
        _frame(context)
        assert not drawn


def test_the_picture_follows_every_input_the_cascades_are_drawn_from(room_context, monkeypatch):
    room, context = room_context

    def fresh():
        with monkeypatch.context() as patched:
            patched.setattr(ShadowMapMixin, '_directional_memo', property(lambda self: {}))
            return _frame(context)
    check_memo_inputs(lambda: _frame(context), [
        ('the camera', lambda: setattr(context.getViewPlatform(), 'position', (3, 6, 12))),
        ('a caster', lambda: setattr(room.balls[4], 'translation', (4, 3, -2))),
        ('the light', lambda: setattr(room.light, 'direction', (1, -1, -1))),
        ('the shadow distance', lambda: setattr(context.contextDefinition, 'shadowDistance', 12.0)),
        ('a caster scaled', lambda: setattr(room.balls[6], 'scale', (3, 3, 3))),
    ], fresh=fresh, same=lambda a, b: bool(np.array_equal(a, b)))


@pytest.mark.parametrize('count', [8, 32])
def test_a_moving_camera_over_still_casters_reads_their_boxes_made_before(scene_context, monkeypatch, count):
    from OpenGLContext.passes import shadowmixin
    room = _Room(count)
    boxes = _counting(monkeypatch, shadowmixin, '_local_box')
    entries = _counting(monkeypatch, ShadowMapMixin, '_casterEntries')
    with scene_context(room.nodes, size=(64, 64), ibl='off', shadows=True, shadowCascades=2) as context:
        platform = context.getViewPlatform()
        x = 0.0
        for _ in range(3):
            x += 0.1
            platform.position = (x, 0, 10)
            context.OnDraw(force=1)
        boxes.clear()
        entries.clear()
        x += 0.1
        platform.position = (x, 0, 10)
        context.OnDraw(force=1)
        # The camera-visible casters' points are made again for the fit; the pool's boxes and the
        # cascades' reach are read from what the frame before made.
        assert not boxes and len(entries) <= 1


def test_a_group_of_casters_is_stacked_once_while_it_stands_still(room_context, monkeypatch):
    from OpenGLContext.passes import instancing
    _room, context = room_context
    platform = context.getViewPlatform()
    placed = []
    real = instancing.instance_matrices

    def counted(records, index=1, **named):
        placed.append(index)
        return real(records, index, **named)
    monkeypatch.setattr(instancing, 'instance_matrices', counted)
    for step in range(4):
        platform.position = (0.2 * step, 0, 10)
        context.OnDraw(force=1)
    assert placed.count(2) <= 1     # the world matrices, stacked for the first cascade drawn and kept


def test_the_instances_of_a_group_are_packed_once_for_all_the_cascades_that_draw_them(room_context, monkeypatch):
    from OpenGLContext.passes import instancing
    _room, context = room_context
    platform = context.getViewPlatform()
    packed = []
    real = instancing.pack_instance_buffer
    monkeypatch.setattr(instancing, 'pack_instance_buffer', lambda *args, **named: packed.append(1) or real(*args, **named))
    for step in range(4):
        platform.position = (0.2 * step, 0, 10)
        context.OnDraw(force=1)
    # The camera moved in each frame, so each frame drew both cascades; the colour pass packs the group's modelviews.
    assert len(packed) <= 4 + 1, len(packed)


def test_the_shadows_of_instanced_casters_are_those_of_casters_drawn_one_at_a_time(scene_context):
    pictures = []
    for instancing in (True, False):
        room = _Room()
        with scene_context(room.nodes, size=(96, 96), ibl='off', shadows=True, shadowCascades=2, instancing=instancing) as context:
            platform = context.getViewPlatform()
            for step in range(3):
                platform.position = (0.3 * step, 0, 10)
                context.OnDraw(force=1)
            pictures.append(_frame(context).astype(int))
    difference = np.abs(pictures[0] - pictures[1]).max(axis=2)
    # Edges of a shadow may land a texel apart; a caster placed wrongly moves its whole shadow.
    assert difference.mean() < 0.05 and (difference > 6).sum() <= 4


def test_the_casters_of_a_moved_view_are_read_from_the_walk(room_context, monkeypatch):
    from OpenGLContext.passes import shadowmixin
    room, context = room_context
    asked = _counting(monkeypatch, shadowmixin, 'casts_shadow')
    platform = context.getViewPlatform()
    for step in range(3):
        platform.position = (0.2 * step, 0, 10)
        context.OnDraw(force=1)
    assert len(asked) <= 3           # the frame asks the first record whether the view casts, and no more
    asked.clear()
    room.balls[2].children[0].castShadow = False       # the walk is made again, and only the shape that changed is asked
    context.OnDraw(force=1)
    assert 1 <= len(asked) <= 3


def test_a_caster_posed_by_the_palette_draws_the_cascades_again_when_its_pose_changes(scene_context, monkeypatch):
    from tests.unit import webgpu_scenes as scenes
    room = _Room(4)
    bar = scenes.skinned_bar([np.eye(4), scenes.bend(0.3)])
    bar.castShadow = True
    room.nodes.append(basenodes.Transform(translation=(0, 0, -4), scale=(0.5, 0.5, 0.5), children=[bar]))
    drawn = _counting(monkeypatch, ShadowMapMixin, '_renderDepth')
    with scene_context(room.nodes, size=(64, 64), ibl='off', shadows=True, shadowCascades=2) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        drawn.clear()
        context.OnDraw(force=1)
        assert not drawn, 'a pose that is as it was keeps the maps'
        bar.geometry.set_skin_matrices(np.array([np.eye(4), scenes.bend(1.0)]))
        context.OnDraw(force=1)
        assert drawn, 'a new pose is drawn into them'
        drawn.clear()
        context.OnDraw(force=1)
        assert not drawn
