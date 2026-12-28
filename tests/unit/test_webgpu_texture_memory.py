"""The pass keeps no CPU copy of the pictures it uploaded: it identifies them by a digest, and remakes a texture whose pixels changed."""

import gc
import weakref

import numpy as np
import pytest

from OpenGLContext.passes import webgpuscene
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes


@pytest.fixture(autouse=True)
def available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def arrays_in(value):
    """The NumPy arrays held in ``value``, a tuple the pass keeps for a node."""
    return [each for each in value if isinstance(each, np.ndarray)]


class TestWhatIsKeptOfAPicture:
    def test_no_entry_holds_an_array(self):
        shape = scenes.mapped(baseTexture=scenes.weave(), normalTexture=scenes.bumps())
        with scene_context([scenes.sun(), shape], size=(32, 32), api='webgpu', ibl='off') as context:
            drawn_image(context)
            held = list(context._webgpuPass.textures.uploads.values())
            assert len(held) == 2
            assert not [each for entry in held for each in arrays_in(entry)]

    def test_equal_pixels_in_another_array_are_the_texture_already_made(self):
        shape = scenes.mapped(baseTexture=scenes.weave())
        with scene_context([scenes.sun(), shape], size=(32, 32), api='webgpu', ibl='off') as context:
            drawn_image(context)
            held = context._webgpuPass
            device = context.windowsystem.device
            node, entry = next(iter(held.textures.uploads.items()))
            pixels = np.arange(8 * 8 * 4, dtype=np.uint8).reshape(8, 8, 4)
            first = held.textures.texture_for(device, node, pixels)
            assert held.textures.texture_for(device, node, pixels.copy()) is first
            assert held.textures.texture_for(device, node, pixels + 1) is not first
            assert entry is not None

    def test_the_same_pixels_with_another_mip_choice_make_another_texture(self):
        shape = scenes.mapped(baseTexture=scenes.weave())
        with scene_context([scenes.sun(), shape], size=(32, 32), api='webgpu', ibl='off') as context:
            drawn_image(context)
            held = context._webgpuPass
            device = context.windowsystem.device
            node = next(iter(held.textures.uploads))
            pixels = np.arange(8 * 8 * 4, dtype=np.uint8).reshape(8, 8, 4)
            assert held.textures.texture_for(device, node, pixels, True) is not held.textures.texture_for(device, node, pixels, False)

    def test_the_same_bytes_in_another_shape_are_another_texture(self):
        shape = scenes.mapped(baseTexture=scenes.weave())
        with scene_context([scenes.sun(), shape], size=(32, 32), api='webgpu', ibl='off') as context:
            drawn_image(context)
            held = context._webgpuPass
            device = context.windowsystem.device
            node = next(iter(held.textures.uploads))
            wide = np.zeros((4, 8, 4), dtype=np.uint8)
            tall = np.zeros((8, 4, 4), dtype=np.uint8)
            assert held.textures.texture_for(device, node, wide) is not held.textures.texture_for(device, node, tall)

    def test_a_picture_that_changes_is_uploaded_again(self):
        texture = basenodes.PixelTexture(image=[2, 2, 3, 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00])
        shape = basenodes.Shape(appearance=basenodes.Appearance(material=basenodes.Material(), texture=texture),
                                geometry=basenodes.Box(size=(2.5, 2.5, 2.5)))
        with scene_context([scenes.sun(), shape], size=(32, 32), api='webgpu', ibl='off') as context:
            before = drawn_image(context).astype(int)
            first = context._webgpuPass.textures.uploads[texture][2]
            texture.image = [2, 2, 3, 0x0000FF, 0xFF0000, 0xFFFF00, 0x00FF00]
            after = drawn_image(context).astype(int)
            assert context._webgpuPass.textures.uploads[texture][2] is not first
            assert np.abs(before - after).max() > 20

    def test_a_texture_whose_node_is_gone_goes_with_it(self):
        texture = basenodes.PixelTexture(image=[2, 2, 3, 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00])
        shape = basenodes.Shape(appearance=basenodes.Appearance(material=basenodes.Material(), texture=texture),
                                geometry=basenodes.Box(size=(2.5, 2.5, 2.5)))
        children = [scenes.sun(), shape]
        with scene_context(children, size=(32, 32), api='webgpu', ibl='off') as context:
            drawn_image(context)
            watch = weakref.ref(texture)
            context.getSceneGraph().children = [scenes.sun()]
            children.clear()
            del texture, shape
            for _ in range(3):
                drawn_image(context)
            gc.collect()
            assert watch() is None
            assert context._webgpuPass.report().textures == 0


def textured(texture, x=0.0):
    appearance = basenodes.Appearance(material=basenodes.Material(), texture=texture)
    shape = basenodes.Shape(appearance=appearance, geometry=basenodes.Box(size=(1.5, 1.5, 1.5)))
    return basenodes.Transform(translation=(x, 0.0, 0.0), children=[shape])


def checks():
    return basenodes.PixelTexture(image=[2, 2, 3, 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00])


def counting_reads(monkeypatch):
    """The nodes whose pixels are read from here on."""
    read = []
    texels = webgpuscene.texture_texels

    def counting(node):
        read.append(node)
        return texels(node)

    monkeypatch.setattr(webgpuscene, 'texture_texels', counting)
    return read


class TestWhatIsReadOfAPicture:
    def test_a_shape_that_arrives_later_reads_nothing_of_a_picture_already_uploaded(self, monkeypatch):
        texture = checks()
        with scene_context([scenes.sun(), textured(texture, -1.5)], size=(32, 32), api='webgpu', ibl='off') as context:
            drawn_image(context)
            read = counting_reads(monkeypatch)
            scene = context.getSceneGraph()
            scene.children = [*scene.children, textured(texture, 1.5)]
            picture = drawn_image(context)
            assert read == []
            assert picture[16, 22, :3].max() > 40

    def test_a_picture_set_again_is_read_again(self, monkeypatch):
        texture = checks()
        with scene_context([scenes.sun(), textured(texture)], size=(32, 32), api='webgpu', ibl='off') as context:
            drawn_image(context)
            read = counting_reads(monkeypatch)
            texture.image = texture.image
            scene = context.getSceneGraph()
            scene.children = [*scene.children, textured(texture, 1.5)]
            drawn_image(context)
            assert read == [texture]

    def test_a_sampling_that_wants_no_mips_has_a_texture_without_them(self):
        texture = checks()
        with scene_context([scenes.sun(), textured(texture)], size=(32, 32), api='webgpu', ibl='off') as context:
            drawn_image(context)
            held = context._webgpuPass
            assert held.textures.uploads[texture][2].mip_levels == 2
            texture.textureProperties = basenodes.TextureProperties(
                minificationFilter='NEAREST_PIXEL', magnificationFilter='NEAREST_PIXEL', generateMipMaps=False)
            scene = context.getSceneGraph()
            scene.children = [*scene.children, textured(texture, 1.5)]
            drawn_image(context)
            assert held.textures.uploads[texture][2].mip_levels == 1
