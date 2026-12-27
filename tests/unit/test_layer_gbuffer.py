"""Terrain and vegetation write the G-buffer while the pass does (GL).

The meadow of ``oglc-cover`` is ground, grass clumps and tree meshes. With ambient occlusion on, the ground's and the
vegetation's programs are compiled with ``LAYER_GBUFFER`` and the attachments hold their surfaces: class 1, a normal
and the ambient light they were lit with.
"""
import numpy as np
import pytest

from OpenGLContext.passes import gbuffer, renderpass
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_gbuffer import _read

SIZE = 64


@pytest.fixture(scope='module')
def meadow_frame():
    from OpenGLContext.bin.cover_demo import Meadow  # noqa: PLC0415 kept with its use
    meadow = Meadow(background=False)
    with scene_context(list(meadow.children), size=(SIZE, SIZE), occlusion={'method': 'screen'}) as context:
        position, orientation = meadow.viewpoint()
        context.getViewPlatform().setPosition(position)
        context.getViewPlatform().setOrientation(orientation)
        for _ in range(4):
            meadow.update(context.getViewPlatform().position)
            image = drawn_image(context)
        textures = renderpass.current_pass()._bloom_pass.gbuffer_textures  # noqa: SLF001 the pass's own target
        assert textures is not None
        yield (image.astype(int), _read(textures.surface, 4, SIZE, SIZE), _read(textures.normal, 2, SIZE, SIZE),
               _read(textures.ambient_diffuse, 4, SIZE, SIZE))


def test_the_ground_and_the_plants_are_static_opaque_surfaces(meadow_frame):
    _image, surface, _normal, _ambient = meadow_frame
    _roughness, _metallic, classes = gbuffer.decode_surface(surface)
    lower = classes[SIZE // 2:]
    assert (lower == 1).mean() > 0.9


def test_their_normals_are_unit_vectors_facing_up_on_the_ground(meadow_frame):
    _image, surface, normal, _ambient = meadow_frame
    decoded = gbuffer.decode_normal(normal)[SIZE // 2:]
    assert np.allclose(np.linalg.norm(decoded, axis=-1), 1.0, atol=1e-3)
    assert decoded[..., 1].mean() > 0.2


def test_their_ambient_light_is_written(meadow_frame):
    _image, _surface, _normal, ambient = meadow_frame
    lower = ambient[SIZE // 2:, :, :3]
    assert lower.mean() > 0.01
    assert (lower >= 0).all()


def test_the_sky_is_left_without_a_surface(meadow_frame):
    _image, surface, _normal, _ambient = meadow_frame
    _roughness, _metallic, classes = gbuffer.decode_surface(surface)
    assert (classes[:4] == 0).all()


def test_a_tile_of_a_streamed_ground_writes_class_one():
    from tests.unit import webgpu_layer_scenes as scenes  # noqa: PLC0415 kept with its use
    with scene_context(scenes.a_tile_of_a_streamed_ground(), size=(SIZE, SIZE), occlusion={'method': 'screen'}) as context:
        drawn_image(context)
        textures = renderpass.current_pass()._bloom_pass.gbuffer_textures  # noqa: SLF001 the pass's own target
        _roughness, _metallic, classes = gbuffer.decode_surface(_read(textures.surface, 4, SIZE, SIZE))
    assert (classes == 1).sum() > 200


def test_the_billboards_of_the_cover_write_it_too():
    from OpenGLContext.scenegraph.vegetation.billboards import InstancedBillboards  # noqa: PLC0415 kept with its use
    assert InstancedBillboards.writesGBuffer is True
