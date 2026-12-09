"""A scene pixel that is not finite does not enter the temporal history, where it would stay and spread."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan.device import VulkanDevice  # noqa: E402 after the skip
from OpenGLContext.passes import shadowmath, temporalaa  # noqa: E402 after the skip
from OpenGLContext.passes.webgputemporal import HDR_FORMAT, WebGPUResolve  # noqa: E402 after the skip
from OpenGLContext.render.device import TextureFormat, TextureUsage  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip

SIZE = 16


@pytest.fixture(scope='module')
def device():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    made = VulkanDevice.create('software', validation=True)
    yield made
    made.close()
    assert not made.messages


def resolved(device, bad):
    """The history after four frames of a flat scene with ``bad`` at one pixel in every frame."""
    usage = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC | TextureUsage.COPY_DST
    scene = device.create_texture(SIZE, SIZE, HDR_FORMAT, usage)
    depth = device.create_texture(SIZE, SIZE, TextureFormat.DEPTH24, usage)
    plan = temporalaa.TemporalPlan(mode='taa')
    resolve = WebGPUResolve(device)
    matrix = shadowmath.perspective_matrix(1.0, 1.0, 0.1, 50.0).astype('d')
    shown = None
    for number in range(4):
        texels = np.full((SIZE, SIZE, 4), 0.5, np.float16)
        texels[8, 8, :3] = bad
        scene.write(texels)
        frame = device.begin_frame()
        with frame.render_pass(None, depth, clear=None):
            pass
        planned = plan.begin_frame(size=(SIZE, SIZE), fov=1.0, layout='one', scene=1)
        resolve.begin(frame)
        shown = resolve.resolve(scene, depth, planned, matrix, plan.accumulation)
        device.submit(frame)
    return device.read_texture(shown)


@pytest.mark.parametrize('bad', [np.nan, np.inf])
def test_a_pixel_that_is_not_finite_leaves_the_history_finite(device, bad):
    image = resolved(device, bad)
    assert np.isfinite(image).all()
    assert image[:, :, :3].max() < 100.0
