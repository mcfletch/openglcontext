"""Water moved on the card casts the shadow of the wave, as water built with the wave in its vertices does."""
import numpy as np
import pytest

from OpenGLContext.scenegraph.water import CHOPPY
from OpenGLContext.scenegraph.water.surface import water_surface
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_water_scenes as water


def picture(api, on_gpu):
    """The sun's shadow of a sheet of choppy water on its bed, with no ripple in the normals so that the two builds shade alike."""
    style = CHOPPY.varied(steepness=0.0)
    mesh = water_surface(-6, 6, -6, 6, level=0.0, resolution=33, style=style, when=0.8, on_gpu=on_gpu)
    scene = [water.seen_from(position=(0, 6, 1), angle=-1.35), water.sun(), water.bed(depth=-0.9), water.body(mesh)]
    with scene_context(scene, size=(64, 64), api=api, ibl='full', shadowCascades=2, shadows=True, planarReflections=False) as context:
        for _ in range(3):
            image = drawn_image(context)
    return image.astype(int)


@pytest.mark.parametrize('api', ['gl', 'webgpu'])
def test_a_wave_moved_on_the_card_casts_the_shadow_of_the_wave(api):
    reason = api_unavailable(api)
    if reason:
        pytest.skip(reason)
    built, moved = picture(api, False), picture(api, True)
    assert np.abs(built - moved).max() <= 4
    assert float(np.abs(built - moved).mean()) < 0.2
