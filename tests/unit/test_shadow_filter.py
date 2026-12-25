"""The filter of the sampled lights' shadows (``rt_shadow_filter.slang``) against the same weights in NumPy, on the picture of the guide's example."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes import webgpurayshadows, webgpuscene  # noqa: E402 after the skip
from OpenGLContext.passes.webgpuscreenpass import COLOUR, ScreenPass  # noqa: E402 after the skip
from OpenGLContext.render.device import TextureFormat, TextureUsage  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from tests.unit.test_guide_lighting import load  # noqa: E402 after the skip

#: Row-vector projections with an off-centre view, as a jittered frame has: a perspective one and an orthographic one, near 0.5 and far 50.
PERSPECTIVE = np.array([[1.4, 0.0, 0.0, 0.0], [0.0, 1.8, 0.0, 0.0], [0.03, -0.02, -1.0202, -1.0], [0.0, 0.0, -1.0101, 0.0]])
ORTHOGRAPHIC = np.array([[0.4, 0.0, 0.0, 0.0], [0.0, 0.5, 0.0, 0.0], [0.0, 0.0, -0.0404, 0.0], [0.03, -0.02, -1.0202, 1.0]])


@pytest.fixture(scope='module')
def device():
    from OpenGLContext.backends.vulkan.device import VulkanDevice
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    made = VulkanDevice.create(prefer='software', validation=True)
    yield made
    made.close()


def places(projection, distance):
    """The eye-space place of each pixel, ``distance`` from the eye, of a picture whose first row is the top, each a 2 by 2 block of the frame."""
    size = distance.shape[0]
    rows, columns = np.mgrid[0:size, 0:size]
    x = (columns * 2 + 0.5) / size - 1.0
    y = ((size - 1 - rows) * 2 + 0.5) / size - 1.0
    clip_w = distance if projection[2, 3] else np.ones_like(distance)
    across = [(clip * clip_w - (projection[3, axis] - distance * projection[2, axis])) / projection[axis, axis] for axis, clip in enumerate((x, y))]
    return np.stack([*across, -distance], axis=-1)


@pytest.mark.parametrize('projection', [PERSPECTIVE, ORTHOGRAPHIC], ids=['perspective', 'orthographic'])
@pytest.mark.parametrize('step', webgpurayshadows.FILTER_STEPS)
def test_a_step_is_the_weighted_mean_the_guide_gives(device, projection, step):
    example = load('lighting_filter')
    picture = example.make_picture()
    distance = -picture.position[..., 2]
    # Places that lie as the projection has them, so that the weight of the distance from a pixel's plane follows its form.
    picture.position = places(projection, distance)
    # Noise on the tilted wall too, where a tap up or down lies off the pixel's plane by an amount that depends on the projection.
    picture.share = np.random.default_rng(3).random(distance.shape)
    picture.spread[:] = 0.5
    expected = example.atrous_step(picture, picture.share, step)
    size = distance.shape[0]

    def texture(values):
        made = device.create_texture(size, size, TextureFormat.RGBA16_FLOAT, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
        made.write(values.astype(np.float16))
        return made

    shares = texture(np.dstack([picture.share] * 3 + [distance]))
    normals = texture(np.dstack([picture.normal, picture.spread]))
    target = device.create_texture(size, size, TextureFormat.RGBA16_FLOAT, TextureUsage.RENDER | TextureUsage.COPY_SRC)
    block = (webgpuscene.matrix_bytes(webgpuscene.inverse_of(projection))
             + np.array([0.5 / size, 0.5 / size, size, size, step, 0.0, 0.0, 0.0], np.float32).tobytes())
    screen = ScreenPass(device, 'rt_shadow_filter', 'filter_fragment', (TextureFormat.RGBA16_FLOAT,), (COLOUR, COLOUR), len(block))
    frame = device.begin_frame()
    screen.run(frame, (target,), block, (shares, normals))
    device.submit(frame)
    found = np.asarray(device.read_texture(target))
    np.testing.assert_allclose(found[..., 0], expected, atol=0.01)
    np.testing.assert_array_equal(found[..., 3], distance.astype(np.float16))
    assert not device.messages
