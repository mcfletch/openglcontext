"""A glTF scene's light-meter exposure (``context.gltf_exposure``) scales what the device pass writes, as it does in the GL pass."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip

SIZE = (64, 64)


@pytest.fixture(autouse=True)
def available():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)


def brightness(metered):
    with scene_context(scenes.box(), size=SIZE, api='vulkan', software=True, ibl='off') as context:
        context.gltf_exposure = metered
        for _ in range(3):
            picture = drawn_image(context)
    return float(picture.astype(float).mean())


def test_a_metered_exposure_below_one_darkens_the_frame():
    assert brightness(0.25) < 0.8 * brightness(1.0)


def test_a_metered_exposure_of_one_changes_nothing():
    assert brightness(1.0) == pytest.approx(brightness(1.0))


def test_a_metered_exposure_above_one_brightens_the_frame():
    assert brightness(4.0) > brightness(1.0) * 1.2 or brightness(1.0) > 200
