"""A shape whose static is cleared by a field being set, and whose rebuild the frame's budget defers, is drawn as it was."""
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

SHAPES = 30


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setattr(DeviceStored, 'stores', lambda *given: False)


def field():
    materials = []
    children = [scenes.sun()]
    for n in range(SHAPES):
        material = PhysicalMaterial(baseColor=(0.1 + 0.02 * n, 0.5, 0.5), roughness=0.9, metallic=0.0)
        materials.append(material)
        shape = basenodes.Shape(geometry=triangle(0.0, 0.0), appearance=basenodes.Appearance(material=material))
        children.append(basenodes.Transform(translation=(-4.0 + 0.3 * n, 0.0, 0.0), children=[shape]))
    return children, materials


def test_every_shape_is_drawn_while_a_field_of_each_is_set_each_frame(monkeypatch):
    children, materials = field()
    with scene_context(children, size=(64, 64), api='vulkan', software=True, ibl='off') as context:
        for _ in range(8):
            drawn_image(context)
        assert len(device_pass(context).prepare(context).draws_of_shapes) == SHAPES
        monkeypatch.setattr(framedraws, 'STATIC_SECONDS', 0.0)
        monkeypatch.setattr(framedraws, 'LOADING_SECONDS', 0.0)
        monkeypatch.setattr(framedraws, 'STATIC_FREE', 2)
        monkeypatch.setattr(framedraws, 'LOADING_FREE', 2)
        for frame in range(4):
            for material in materials:
                material.roughness = 0.5 + 0.01 * frame
            drawn_image(context)
            assert len(device_pass(context).prepare(context).draws_of_shapes) == SHAPES, frame


def test_shapes_with_no_static_yet_are_made_while_the_others_are_rebuilt_each_frame(monkeypatch):
    """A frame's budget goes to the shapes whose fields were set and to the shapes that have no static, not to the first alone."""
    children, materials = field()
    monkeypatch.setattr(framedraws, 'STATIC_SECONDS', 0.0)
    monkeypatch.setattr(framedraws, 'LOADING_SECONDS', 0.0)
    monkeypatch.setattr(framedraws, 'STATIC_FREE', 4)
    monkeypatch.setattr(framedraws, 'LOADING_FREE', 4)
    with scene_context(children, size=(64, 64), api='vulkan', software=True, ibl='off') as context:
        counts = []
        for frame in range(40):
            for material in materials:
                material.roughness = 0.5 + 0.001 * frame
            drawn_image(context)
            counts.append(len(device_pass(context).prepare(context).draws_of_shapes))
        assert counts[-1] == SHAPES, counts


def test_an_offscreen_run_goes_on_while_shapes_are_still_being_prepared(monkeypatch):
    """A capture is not taken of a scene the pass has prepared a few shapes of: the loop is asked for frames until it has them all."""
    children, _materials = field()
    monkeypatch.setattr(framedraws, 'STATIC_SECONDS', 0.0)
    monkeypatch.setattr(framedraws, 'LOADING_SECONDS', 0.0)
    monkeypatch.setattr(framedraws, 'STATIC_FREE', 4)
    monkeypatch.setattr(framedraws, 'LOADING_FREE', 4)
    with scene_context(children, size=(64, 64), api='vulkan', software=True, ibl='off') as context:
        drawn_image(context)
        assert context.wantsMoreFrames()
        frames = 1
        while context.wantsMoreFrames() and frames < 100:
            drawn_image(context)
            frames += 1
        assert not context.wantsMoreFrames()
        assert len(device_pass(context).prepare(context).draws_of_shapes) == SHAPES


def test_an_offscreen_run_ends_while_a_field_of_each_shape_is_set_each_frame(monkeypatch):
    """Shapes remade each frame are in the frame, so they are not shapes the run waits for."""
    children, materials = field()
    monkeypatch.setattr(framedraws, 'STATIC_SECONDS', 0.0)
    monkeypatch.setattr(framedraws, 'LOADING_SECONDS', 0.0)
    monkeypatch.setattr(framedraws, 'STATIC_FREE', 4)
    monkeypatch.setattr(framedraws, 'LOADING_FREE', 4)
    with scene_context(children, size=(64, 64), api='vulkan', software=True, ibl='off') as context:
        frames = 0
        while frames < 100:
            for material in materials:
                material.roughness = 0.5 + 0.001 * frames
            drawn_image(context)
            frames += 1
            if not context.wantsMoreFrames():
                break
        assert not context.wantsMoreFrames()
        assert len(device_pass(context).prepare(context).draws_of_shapes) == SHAPES
