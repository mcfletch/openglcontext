"""A shape whose look is set frame after frame (a scrolling texture, a pulsing colour) is drawn by itself, and the walk of the others is kept."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.device.storedstage import DeviceStored  # noqa: E402 after the skip
from OpenGLContext.passes.device import shapestatics, devicepass  # noqa: E402 after the skip
from OpenGLContext.passes.renderpass import device_pass  # noqa: E402 after the skip
from OpenGLContext.passes.device.staticstore import StaticStore  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.helpers import scenes  # noqa: E402 after the skip
from tests.helpers.webgpu_mesh_pool import triangle  # noqa: E402 after the skip

# The two pictures of a pair differ where the frame's build budget defers a shape's static, which a loaded machine makes it do.
pytestmark = [pytest.mark.needs_api('vulkan', prefer='software'), pytest.mark.usefixtures('built_at_once')]

SIZE = (64, 64)
COUNT = 12


def field(alpha=0.0):
    """Twelve triangles in a grid, each with a material of its own; the materials."""
    shapes, materials = [], []
    for n in range(COUNT):
        material = PhysicalMaterial(baseColor=(0.8, 0.2 + 0.05 * n, 0.2), roughness=0.9, metallic=0.0, transparency=alpha if n < 2 else 0.0)
        shape = basenodes.Shape(geometry=triangle(0.0, 0.0, 0.7), appearance=basenodes.Appearance(material=material))
        shapes.append(basenodes.Transform(translation=(-3.0 + 1.6 * (n % 4), -2.5 + 1.6 * (n // 4), 0.0), children=[shape]))
        materials.append(material)
    return [scenes.sun(), *shapes], materials


def pulse(materials, frame, count=2):
    for number, material in enumerate(materials[:count]):
        material.baseColor = (0.2 + 0.6 * ((frame * 3 + number) % 5) / 5.0, 0.3, 0.7)
        material.metallic = 0.02 * (frame % 3)    # a second field, set when the first has let the shape's static go


def scene(children, **definition):
    return scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', **definition)


def settle(context, frames=24):
    for _ in range(frames):
        drawn_image(context)


class TestAShapeWhoseLookIsSetEveryFrame:
    @pytest.mark.parametrize('alpha', [0.0, 0.5], ids=['opaque', 'blended'])
    def test_the_picture_is_the_one_drawn_with_no_store(self, monkeypatch, alpha):
        def pictures(held):
            if not held:
                monkeypatch.setattr(DeviceStored, 'stores', lambda *given: False)
            children, materials = field(alpha)
            found = []
            with scene(children, shadows=True) as context:
                settle(context)
                for frame in range(12):
                    pulse(materials, frame)
                    found.append(drawn_image(context).astype(int))
            return found
        for held, alone in zip(pictures(True), pictures(False), strict=True):
            assert np.abs(held - alone).max() <= 1

    def test_a_picture_scrolled_by_its_texture_transform_is_the_one_drawn_with_no_store(self, monkeypatch):
        def pictures(held):
            if not held:
                monkeypatch.setattr(DeviceStored, 'stores', lambda *given: False)
            children, materials = field()
            stripes = np.zeros((8, 8, 3), np.uint8)
            stripes[:, :4] = (255, 40, 0)
            looks = [child.children[0].appearance for child in children[1:3]]
            transforms = []
            for look, material in zip(looks, materials, strict=False):
                material.baseColor = (1.0, 1.0, 1.0)
                material.baseTexture, material.baseTextureMapping = scenes.picture_texture(stripes), 'base'
                look.textureTransform = basenodes.TextureTransformMatrix3D(mapping='base')
                transforms.append(look.textureTransform)
            found = []
            with scene(children) as context:
                settle(context)
                for frame in range(16):
                    moved = np.identity(4)
                    moved[0, 3] = 0.125 * frame
                    for transform in transforms:
                        transform.matrix = moved
                    found.append(drawn_image(context).astype(int))
                if held:
                    assert len(device_pass(context).last_view.stored) == COUNT - 2, 'both are drawn by themselves'
            return found
        held, alone = pictures(True), pictures(False)
        for one, other in zip(held, alone, strict=True):
            assert np.abs(one - other).max() <= 1
        assert all(np.abs(one - after).max() > 40 for one, after in zip(held[8:], held[9:], strict=False)), 'the picture scrolls'

    def test_the_other_shapes_are_not_asked_of_the_store_again(self, monkeypatch):
        children, materials = field()
        asked = []
        real = StaticStore.find
        monkeypatch.setattr(StaticStore, 'find', lambda self, *given: asked.append(1) or real(self, *given))
        with scene(children) as context:
            settle(context)
            assert len(device_pass(context).last_view.stored) == COUNT
            for frame in range(12):
                pulse(materials, frame)
                drawn_image(context)
            assert len(device_pass(context).last_view.stored) == COUNT - 2
            asked.clear()
            for frame in range(12, 24):
                pulse(materials, frame)
                drawn_image(context)
        assert len(asked) <= 2 * 12, 'only the two shapes that change are asked of the store'

    def test_it_goes_back_into_the_store_when_it_is_left_alone(self, monkeypatch):
        monkeypatch.setattr(shapestatics, 'RESTLESS_FRAMES', 10)
        children, materials = field()
        with scene(children) as context:
            settle(context)
            for frame in range(12):
                pulse(materials, frame)
                drawn_image(context)
            assert len(device_pass(context).last_view.stored) == COUNT - 2
            settle(context, 30)
            assert len(device_pass(context).last_view.stored) == COUNT

    def test_a_look_set_once_stays_in_the_store_and_is_drawn(self):
        children, materials = field()
        with scene(children) as context:
            settle(context)
            before = drawn_image(context).astype(int)
            materials[0].baseColor = (0.0, 0.1, 0.9)
            after = drawn_image(context).astype(int)
            assert len(device_pass(context).last_view.stored) == COUNT
        assert np.abs(after - before).max() > 40


class TestTheFramesCounts:
    @pytest.mark.parametrize('alpha', [0.0, 0.5], ids=['opaque', 'blended'])
    def test_the_shapes_a_stored_draw_stands_for_are_counted_as_instances(self, alpha):
        children, _materials = field(alpha)
        with scene(children) as context:
            settle(context)
            stats = device_pass(context).stats
            assert len(device_pass(context).last_view.stored) == COUNT
            assert stats.shapes == stats.instances + stats.draws - stats.instanceGroups == COUNT
            assert stats.instanceGroups == (1 if not alpha else 2)
