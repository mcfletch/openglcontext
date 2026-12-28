"""An InstancedShape that stands still is drawn from the static store, a column for each placement (``passes/webgpustore.py``)."""
import gc

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes import devicedraw, devicerayscene, devicestored, webgpustore  # noqa: E402 after the skip
from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.instancedshape import InstancedShape, placement_matrices  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip
from tests.unit.test_webgpu_mesh_pool import triangle  # noqa: E402 after the skip

SIZE = (128, 96)
#: How many frames a set stands still for before the store holds it, in these tests.
STILL = 2
#: How many frames it takes to be held: the store takes in what is new to it on every ``HOLD_EVERY`` frames.
SETTLED = STILL + devicedraw.HOLD_EVERY + 2


@pytest.fixture
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setattr(devicestored, 'PLACED_STILL', STILL)


def looks(colour):
    return basenodes.Appearance(material=PhysicalMaterial(baseColor=colour, roughness=0.6, metallic=0.0))


def lattice(flip=False):
    """Fifteen placements, of several sizes, one of them turned inside out where ``flip``."""
    places = [(-3.4 + 1.5 * x, -1.6 + 1.2 * y, 0.05 * x) for y in range(3) for x in range(5)]
    scales = [(0.7 + 0.03 * index,) * 3 for index in range(15)]
    if flip:
        scales[7] = (-scales[7][0], *scales[7][1:])
    return placement_matrices(translations=places, scales=scales)


def scene(flip=False, solid=True):
    """A set of placements under a Transform, a plain shape beside it, and a wall behind them for shadows to fall on."""
    geometry = triangle(0.0, 0.0, 0.8)
    geometry.solid = solid
    held = InstancedShape(geometry=geometry, appearance=looks((0.9, 0.4, 0.2)), placements=lattice(flip))
    plain = basenodes.Transform(translation=(0.4, 0.3, 0.6), children=[basenodes.Shape(geometry=triangle(0.0, 0.0, 0.5), appearance=looks((0.2, 0.5, 0.9)))])
    wall = basenodes.Transform(translation=(0.0, 0.0, -1.5), children=[basenodes.Shape(geometry=basenodes.Box(size=(12.0, 8.0, 0.1)), appearance=looks((0.7, 0.7, 0.7)))])
    light = basenodes.DirectionalLight(direction=(-0.4, -0.5, -1.0), intensity=2.0, shadows=True)
    return held, basenodes.Transform(children=[held]), [scenes.no_headlight(), light, wall, plain]


def frames(context, count):
    for _ in range(count):
        image = drawn_image(context)
    return image.astype(int)


def held_in_store(context, shape):
    """The entry the store has of ``shape``, or None."""
    return webgpu_pass(context)._store.find(shape)


def turned(held, over):
    over.rotation = (0.0, 0.0, 1.0, 0.4)
    over.translation = (0.5, 0.2, 0.0)


def in_place(held, over):
    """An edit of the array itself, which sets no field."""
    held.placements[:, 3, 1] += 0.3


#: What is done to the scene between its frames.
EDITS = {
    'nothing': lambda held, over: None,
    'the group moved': turned,
    'the group turned inside out': lambda held, over: setattr(over, 'scale', (-1.0, 1.0, 1.0)),
    'fewer placements': lambda held, over: setattr(held, 'placements', lattice()[4:9]),
    'more placements': lambda held, over: setattr(held, 'placements', np.concatenate([lattice(), lattice() * np.array([1, 1, 1, 0.99], 'f')])),
    'an edit in place': in_place,
    'the material': lambda held, over: setattr(held.appearance.material, 'baseColor', (0.1, 0.9, 0.3)),
    'no placements': lambda held, over: setattr(held, 'placements', []),
}


def pictured(edit, after=2, **options):
    held, over, others = scene(**options)
    with scene_context([*others, over], size=SIZE, api='vulkan', software=True, ibl='off', shadows=True) as context:
        frames(context, SETTLED)
        was = held_in_store(context, held)
        edit(held, over)
        image = frames(context, after)
        assert not context.windowsystem.device.messages
        return image, was, held_in_store(context, held)


@pytest.mark.parametrize('name', EDITS)
@pytest.mark.parametrize('after', [1, SETTLED])
def test_a_set_is_drawn_as_it_is_alone(available, monkeypatch, name, after):
    """The picture is that of the set collapsed into a draw of its own, in the first frame of an edit and when the set stands still again."""
    found, was, _now = pictured(EDITS[name], after)
    assert was is not None and len(was.columns) == 15
    monkeypatch.setattr(devicestored, 'PLACED_STILL', 10 ** 6)
    alone, none, _now = pictured(EDITS[name], after)
    assert none is None
    assert np.abs(found - alone).max() <= 1
    assert alone.std() > 5


@pytest.mark.parametrize('solid', [True, False])
def test_a_set_with_a_placement_turned_inside_out_stays_one_draw(available, solid):
    """One instanced draw has one winding, so holding such a set would change what is seen of it as it came to rest."""
    _found, was, _now = pictured(EDITS['nothing'], flip=True, solid=solid)
    assert was is None


def test_a_set_that_changes_each_frame_is_not_held(available):
    held, over, others = scene()
    with scene_context([*others, over], size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for step in range(8):
            held.placements = lattice() + np.eye(4, dtype='f') * 1e-3 * step
            frames(context, 1)
            assert held_in_store(context, held) is None


def test_a_held_set_that_left_the_scene_does_not_end_the_kept_walk(available):
    """A streamed tile out of view keeps its shapes; what they say is not asked of the frames that do not draw them."""
    held, over, others = scene()
    with scene_context([*others, over], size=SIZE, api='vulkan', software=True, ibl='off') as context:
        frames(context, SETTLED)
        assert held_in_store(context, held) is not None
        context.sg.children = [each for each in context.sg.children if each is not over]
        del over
        gc.collect()
        frames(context, 4)
        in_place(held, None)
        frames(context, 2)
        assert webgpu_pass(context).last_view.stored_snapshot is not None
        assert webgpu_pass(context).last_view.stored_snapshot.age >= 4


def test_the_columns_of_a_set_let_go_are_used_again(available):
    held, over, others = scene()
    with scene_context([*others, over], size=SIZE, api='vulkan', software=True, ibl='off') as context:
        frames(context, SETTLED)
        store = webgpu_pass(context)._store
        full = len(store)
        for _ in range(3):
            held.placements = lattice()[:6]
            frames(context, SETTLED)
            held.placements = lattice()
            frames(context, SETTLED)
        assert len(store) == full


def test_rays_meet_each_placement(available):
    """The ray scene, the reflections' materials and a moved set's places are each a row for a placement."""
    held, over, others = scene()
    with scene_context([*others, over], size=SIZE, api='vulkan', software=True, ibl='off') as context:
        frames(context, SETTLED)
        turned(held, over)
        frames(context, 1)
        entry = held_in_store(context, held)
        store = webgpu_pass(context)._store
        expected = lattice().astype('d') @ np.asarray(entry.matrix, 'd')
        for found in (devicerayscene._stored_casts(entry), list(devicerayscene._stored_seen(_Plan([entry])))):
            np.testing.assert_allclose(np.array([each[1] for each in found]), expected, atol=1e-9)
        np.testing.assert_allclose(store.worlds_at(webgpustore.columns_of([entry])), expected, atol=1e-9)
        entry.dynamic = False
        parts = devicerayscene._ray_parts([entry], (), (), True, devicerayscene._OthersKey())
        assert len(parts.casters(parts.keys[0])) == len(parts.seen(parts.keys[0])) == 15


class _Plan:
    def __init__(self, stored):
        self.stored = stored
