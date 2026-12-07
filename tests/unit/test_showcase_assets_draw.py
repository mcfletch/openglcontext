"""The showcase assets drawn by the Vulkan device: they draw without validation messages, their meshes go to the static store and the lights light the ground."""
from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.bin.showcase.assets import cars, props, signs, vegetation  # noqa: E402 after the skip
from OpenGLContext.bin.showcase.assets.sheet import camera_orientation  # noqa: E402 after the skip
from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip

SIZE = (160, 120)


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def scene(*assets):
    eye, target = (6.0, 2.5, -9.0), (0.0, 1.0, 0.0)
    camera = basenodes.Viewpoint(position=eye, orientation=camera_orientation(eye, target), fieldOfView=0.9)
    sun = basenodes.DirectionalLight(direction=(-0.4, -0.8, 0.5), intensity=2.0)
    return [camera, sun, *assets]


def test_a_car_a_lamp_a_palm_and_a_neon_sign_draw_cleanly_and_light_the_ground():
    car = cars.car('lowrider', paint='#8a1c2b', underglow='#20ff60')
    car.translation = (0.0, 0.0, 0.0)
    lamp = props.street_lamp()
    lamp.translation = (4.5, 0.0, 2.0)
    palm = vegetation.palm(1)
    palm.translation = (-5.0, 0.0, 3.0)
    sign = signs.neon_sign('GAS')
    sign.translation = (-3.0, 0.0, -4.0)
    with scene_context(scene(car, lamp, palm, sign), size=SIZE, api='vulkan', windowsystem='vulkan', software=True, ibl='analytic') as context:
        drawn_image(context)
        picture = drawn_image(context)
        assert not context.windowsystem.device.messages
        planned = webgpu_pass(context).prepare(context)
        assert len(planned.stored) > 10, 'the opaque meshes are held in the static store'
    assert picture.max() > 80
    assert picture.std() > 10
    assert np.isfinite(picture).all()
