"""Shapes the static store holds that move are placed by writing their columns: the picture is the one the shapes drawn one at a time give,
and a frame asks nothing of the shapes that stand still (``passes/webgpustore.py``, ``passes/webgpuwatch.py``)."""
import contextlib

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.devicestored import DeviceStored  # noqa: E402 after the skip
from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.passes.webgpupass import WebGPUPass  # noqa: E402 after the skip
from OpenGLContext.passes.webgpustore import StaticStore  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.nodepath import NodePath  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scaling import check_scaling  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip
from tests.unit.test_webgpu_mesh_pool import triangle  # noqa: E402 after the skip

SIZE = (64, 64)


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def field(count=12, columns=4):
    """``count`` static triangles in two materials, each under a transform of its own; the transforms."""
    shared = [basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.3 + 0.4 * n, 0.2), roughness=0.9, metallic=0.0)) for n in range(2)]
    places = []
    for n in range(count):
        shape = basenodes.Shape(geometry=triangle(0.0, 0.0, 0.7), appearance=shared[n % 2])
        places.append(basenodes.Transform(translation=(-3.0 + 1.6 * (n % columns), -2.5 + 1.6 * (n // columns), 0.0), children=[shape]))
    return [scenes.sun(), *places], places


def step(places, frame, count=3):
    """Move the first ``count`` transforms along a line, each a different distance."""
    for number, place in enumerate(places[:count]):
        x, y, _z = place.translation
        place.translation = (x + 0.05 * (number + 1), y + 0.03 * (-1) ** number, 0.0)


def pictures(monkeypatch, frames=4, held=True, **definition):
    """The pictures of ``frames`` frames in which three of the shapes move, drawn from the store or one at a time."""
    if not held:
        monkeypatch.setattr(DeviceStored, 'stores', lambda *given: False)
    children, places = field()
    found = []
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', **definition) as context:
        for _ in range(3):
            drawn_image(context)
        for frame in range(frames):
            step(places, frame)
            found.append(drawn_image(context).astype(int))
        assert not context.windowsystem.device.messages
        if held:
            entries = webgpu_pass(context).last_view.stored
            assert len(entries) == len(places) and sum(entry.dynamic for entry in entries) == 3
    return found


@pytest.mark.parametrize('definition', [
    {}, {'shadows': True}, {'reflections': {'method': 'rays'}, 'occlusion': {'method': 'rays'}, 'shadowing': {'method': 'rays'}}],
    ids=['plain', 'shadows', 'traced'])
def test_shapes_that_move_every_frame_are_drawn_as_the_shapes_drawn_one_at_a_time_are(monkeypatch, definition):
    with_store = pictures(monkeypatch, **definition)
    without = pictures(monkeypatch, held=False, **definition)
    for held, alone in zip(with_store, without, strict=True):
        assert held.max() > 60
        assert np.abs(held - alone).mean() < 1.0
        assert np.abs(held - alone).max() <= 3


def test_the_motion_of_shapes_the_store_holds_is_the_motion_the_shapes_drawn_one_at_a_time_have(monkeypatch):
    def motion(held):
        if not held:
            monkeypatch.setattr(DeviceStored, 'stores', lambda *given: False)
        children, places = field()
        with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', quality={'temporalAA': 'taa'}) as context:
            for _ in range(3):
                drawn_image(context)
            for frame in range(3):
                step(places, frame)
                drawn_image(context)
            texture = webgpu_pass(context).motion.texture
            assert texture is not None
            return context.windowsystem.device.read_texture(texture.texture).astype('d')

    with_store = motion(True)
    monkeypatch.undo()
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')
    without = motion(False)
    assert with_store[..., 3].sum() > 0
    assert np.abs(with_store - without).max() < 0.01


def test_a_frame_in_which_shapes_move_asks_the_store_for_none_of_them_and_holds_none_anew(monkeypatch):
    children, places = field()
    asked, held = [], []
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(3):
            drawn_image(context)
        store = webgpu_pass(context)._store
        find, hold = store.find, store.hold
        monkeypatch.setattr(store, 'find', lambda shape, at=None: asked.append(shape) or find(shape, at))
        monkeypatch.setattr(store, 'hold', lambda *given: held.append(given) or hold(*given))
        for frame in range(4):
            step(places, frame)
            drawn_image(context)
    assert asked == [] and held == []


def test_shapes_that_stop_moving_are_held_with_those_that_stand_still_again(monkeypatch):
    from OpenGLContext.passes import webgpustore

    monkeypatch.setattr(webgpustore, 'REST_FRAMES', 3)
    children, places = field()
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(3):
            drawn_image(context)
        step(places, 0)
        drawn_image(context)
        pool = webgpu_pass(context)
        assert sum(entry.dynamic for entry in pool.last_view.stored) == 3
        for _ in range(8):
            drawn_image(context)
        assert sum(entry.dynamic for entry in pool.last_view.stored) == 0
        assert len(pool.last_view.stored) == len(places)


def test_a_shape_that_moves_with_the_group_above_it_is_placed_by_the_group():
    children, places = field(4, 2)
    group = basenodes.Transform(translation=(0.0, 0.0, 0.0), children=places)
    with scene_context([children[0], group], size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(3):
            drawn_image(context)
        group.translation = (0.5, 0.25, 0.0)
        drawn_image(context)
        pool = webgpu_pass(context)
        assert all(entry.dynamic for entry in pool.last_view.stored)
        for place, entry in zip(places, sorted(pool.last_view.stored, key=lambda held: held.slot), strict=True):
            expected = np.array(NodePath([group, place, place.children[0]]).transformMatrix())
            assert np.allclose(entry.world, expected)


def test_the_work_of_a_frame_in_which_three_shapes_move_does_not_grow_with_the_shapes_that_stand_still(monkeypatch):
    """Counted are the asks a frame makes of the store for a shape and of a path for its matrix."""
    calls = []
    find, original = StaticStore.find, NodePath.transformMatrix
    monkeypatch.setattr(StaticStore, 'find', lambda self, shape, at=None: calls.append(1) or find(self, shape, at))
    monkeypatch.setattr(NodePath, 'transformMatrix', lambda self, *given, **named: calls.append(1) or original(self, *given, **named))
    with contextlib.ExitStack() as stack:
        def prepare(n):
            children, places = field(n, 8)
            context = stack.enter_context(scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off'))
            for _ in range(80):
                drawn_image(context)
                if not context.wantsMoreFrames():
                    break
            assert len(webgpu_pass(context).last_view.stored) == n
            frame = [0]

            def run():
                calls.clear()
                frame[0] += 1
                step(places, frame[0], 3)
                drawn_image(context)
                return len(calls)
            return run

        found = check_scaling(prepare, n=16, most=1.5, measure='count')
    assert found.costs[0] > 0


def test_a_store_is_asked_to_move_only_the_entries_under_the_transforms_that_moved(monkeypatch):
    children, places = field()
    moved = []
    real = StaticStore._put
    monkeypatch.setattr(StaticStore, '_put', lambda self, places, *given: moved.append(sum(len(place) for place, _matrix in places)) or real(self, places, *given))
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(3):
            drawn_image(context)
        moved.clear()
        step(places, 0, 5)
        drawn_image(context)
    assert [count for count in moved if count] == [5]


def test_the_work_of_a_frame_grows_with_the_shapes_that_move_and_no_faster(monkeypatch):
    """Four times the shapes moved ask four times the paths for their matrices at most, of the same 64 shapes."""
    calls = []
    original = NodePath.transformMatrix
    monkeypatch.setattr(NodePath, 'transformMatrix', lambda self, *given, **named: calls.append(1) or original(self, *given, **named))
    with contextlib.ExitStack() as stack:
        def prepare(moving):
            children, places = field(64, 8)
            context = stack.enter_context(scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off'))
            for _ in range(80):
                drawn_image(context)
                if not context.wantsMoreFrames():
                    break
            frame = [0]

            def run():
                calls.clear()
                frame[0] += 1
                step(places, frame[0], moving)
                drawn_image(context)
                return len(calls)
            return run

        found = check_scaling(prepare, n=4, most=4.6, measure='count')
    assert found.costs[0] > 0


def test_the_changes_of_a_scene_count_the_signals_of_their_nodes_with_no_argument_matching(monkeypatch):
    """A ``Changes`` hears every signal: it is a tap where the dispatcher has taps, and so costs no ``robustApply`` a signal."""
    from pydispatch import dispatcher, robustapply

    if not hasattr(dispatcher, 'tap'):
        pytest.skip('the dispatcher installed has no taps')
    from OpenGLContext.passes import webgpuwatch

    node = basenodes.Transform()
    changes = webgpuwatch.Changes()
    changes.watch([node])
    matched = []
    original = robustapply.robustApply
    monkeypatch.setattr(robustapply, 'robustApply', lambda receiver, *given, **named: matched.append(receiver) or original(receiver, *given, **named))
    before = changes.generation
    dispatcher.send(signal='anything', sender=node)
    assert changes.generation == before + 1
    assert not [each for each in matched if getattr(each, '__self__', None) is changes]
