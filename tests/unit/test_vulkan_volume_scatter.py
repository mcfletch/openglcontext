"""KHR_materials_volume_scatter in the raster pass of an ``api='vulkan'`` context: the light a medium scatters many times leaves it
tinted by the medium's multiscatter albedo.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip

SIZE = (64, 64)


def drawn_sphere(multiscatter, frames=6):
    """The linear light of a sphere that scatters light of `multiscatter` albedo (None for one that does not), as the mean of
    the pixels it covers"""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    extension = b'' if multiscatter is None else b"<VolumeScatterMaterialExtension multiscatterColor='%s'/>" % multiscatter
    scene = scenes.scattering_sphere(extension=extension)
    with scene_context(scene, size=SIZE, api='vulkan', software=True, ibl='off', toneMapping='none', colorSpace='linear') as context:
        for _ in range(frames):
            picture = drawn_image(context)
    covered = picture.astype(float).sum(axis=2) > 12.0
    assert covered.sum() > 100
    return picture[covered].astype(float).mean(axis=0) / 255.0


def test_the_light_a_medium_scatters_is_in_proportion_to_its_albedo():
    none = drawn_sphere(None)
    dark = drawn_sphere(b'0.2 0.2 0.2') - none
    bright = drawn_sphere(b'0.8 0.8 0.8') - none
    assert dark.mean() / bright.mean() < 0.4, (dark, bright)
