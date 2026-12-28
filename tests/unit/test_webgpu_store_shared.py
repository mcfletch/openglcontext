"""A shape the scene names at several paths is held by the static store once for each path (``passes/device/staticstore.py``)."""
import gc

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.device.storedstage import DeviceStored  # noqa: E402 after the skip
from OpenGLContext.passes.device import framedraws  # noqa: E402 after the skip
from OpenGLContext.passes.renderpass import device_pass  # noqa: E402 after the skip
from OpenGLContext.passes.device.devicepass import DevicePass  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.helpers import scenes  # noqa: E402 after the skip
from tests.helpers.webgpu_mesh_pool import triangle  # noqa: E402 after the skip

SIZE = (64, 64)


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')
    monkeypatch.setattr(framedraws, 'HOLD_EVERY', 1)


def appearance():
    return basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.2, 0.7, 0.4), roughness=0.9, metallic=0.0))


def places(shape, count):
    """``count`` transforms in a row, each holding the one ``shape``."""
    return [basenodes.Transform(translation=(-3.0 + 2.0 * index, 0.0, 0.0), children=[shape]) for index in range(count)]


def drawn(context, frames=3):
    for _ in range(frames):
        picture = drawn_image(context)
    assert not context.windowsystem.device.messages
    return picture.astype(int)


def held(context):
    """How many entries the store holds, and how many of the frame's draws are of its runs."""
    planned = device_pass(context).prepare(context)
    return len(planned.stored)


def pictures(monkeypatch, build, change=None):
    """The picture with the store and without it after ``change``, and how many entries the store held with it."""
    found, entries = [], 0
    for storing in (True, False):
        if not storing:
            monkeypatch.setattr(DeviceStored, 'stores', lambda *given: False)
        children = build()
        with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off') as context:
            drawn(context)
            if change is not None:
                change(context, children)
            found.append(drawn(context))
            if storing:
                entries = held(context)
    return found, entries


def scene(count=3):
    shape = basenodes.Shape(geometry=triangle(0.0, 0.0), appearance=appearance())
    return [scenes.sun(), *places(shape, count)]


def test_a_shape_at_three_paths_is_held_three_times(monkeypatch):
    (with_store, without), entries = pictures(monkeypatch, scene)
    assert entries == 3
    assert np.abs(with_store - without).max() <= 1
    assert with_store.max() > 60


def test_moving_one_of_the_places_moves_one_of_the_entries(monkeypatch):
    def move(_context, children):
        children[2].translation = (0.0, 2.0, 0.0)

    (with_store, without), entries = pictures(monkeypatch, scene, move)
    assert entries == 3
    assert np.abs(with_store - without).max() <= 1


def test_a_shape_that_comes_to_be_at_a_second_path_is_drawn_once_at_each(monkeypatch):
    def add(context, children):
        shape = children[1].children[0]
        graph = context.getSceneGraph()
        graph.children = [*graph.children, basenodes.Transform(translation=(2.0, -2.0, 0.0), children=[shape])]

    (with_store, without), entries = pictures(monkeypatch, lambda: scene(1), add)
    assert entries == 2
    assert np.abs(with_store - without).max() <= 1


def test_a_shape_left_at_one_path_is_held_once(monkeypatch):
    def leave(context, children):
        context.getSceneGraph().children = children[:2]

    (with_store, without), entries = pictures(monkeypatch, scene, leave)
    assert entries == 1
    assert np.abs(with_store - without).max() <= 1


def test_the_entry_of_a_path_that_is_gone_is_let_go_with_it(monkeypatch):
    del monkeypatch
    children = scene(3)
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off') as context:
        drawn(context)
        store = device_pass(context)._store
        assert len(store) == 3
        context.getSceneGraph().children = children[:3]
        drawn(context)
        del children[3]
        gc.collect()
        assert len(store) == 2
