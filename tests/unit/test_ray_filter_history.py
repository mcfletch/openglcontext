"""The frame before in the filters of the traced bounce light and occlusion (``RayFilter`` with ``rt_gi_resolve`` and ``ao_resolve``).

A pixel takes the frame before only where the surface the frame before shows at the point the pixel reprojects to is at the distance the
pixel's own surface was.  A pixel that shows what was uncovered starts again, so that the light of the surface that was there does not trail.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan.device import VulkanDevice  # noqa: E402 after the skip
from OpenGLContext.passes import shadowmath  # noqa: E402 after the skip
from OpenGLContext.passes.webgpuraygi import STRIDES  # noqa: E402 after the skip
from OpenGLContext.passes.webgpurayfilter import RayFilter  # noqa: E402 after the skip
from OpenGLContext.render.device import TextureFormat, TextureUsage  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip

HALF = 16
PROJECTION = shadowmath.perspective_matrix(1.0, 1.0, 0.1, 100.0).astype('d')
USAGE = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC | TextureUsage.COPY_DST


@pytest.fixture(scope='module')
def device():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    found = VulkanDevice.create('software')
    yield found
    found.close()


def texture(device, image, size=HALF):
    made = device.create_texture(size, size, TextureFormat.RGBA16_FLOAT, USAGE)
    made.write(np.broadcast_to(np.asarray(image, 'f2'), (size, size, 4)).copy())
    return made


def samples_texture(device, samples):
    return texture(device, samples)


def guide(device, distances):
    """A guide of surfaces facing the eye at ``distances`` (an array of the target's size)."""
    image = np.zeros((HALF, HALF, 4), 'f2')
    image[..., 2] = 1.0
    image[..., 3] = distances
    return texture(device, image)


def grain():
    """Samples of 0.1 and 0.9 side by side, whose mean 0.5 is what a pixel with no history is filtered to.

    A sample of three zeros is how the occlusion trace marks a pixel it left out, so no sample here is zero."""
    image = np.zeros((HALF, HALF, 4), 'f2')
    image[..., 3] = 1.0
    image[..., :3] = (0.1 + 0.8 * ((np.arange(HALF)[:, None] + np.arange(HALF)[None, :]) % 2))[..., None]
    return image


def filtered(device, module, strides, uncovered):
    """The left and right halves of the second frame's filtered result, the frame before being 1 everywhere and this frame's rays 0.1 and 0.9 by turns.

    The second frame's surface on the left half is ``uncovered`` metres away where the first frame's was 5.
    """
    stand_in = device.create_texture(2 * HALF, 2 * HALF, TextureFormat.RGBA16_FLOAT, USAGE)
    identity = np.identity(4)
    filter = RayFilter(device, module, strides, guided=True)
    try:
        before = guide(device, np.full((HALF, HALF), 5.0))
        distances = np.full((HALF, HALF), 5.0)
        distances[:, : HALF // 2] = uncovered
        after = guide(device, distances)
        results = []
        for samples, now, then in ((np.array([1.0, 1.0, 1.0, 1.0]), before, None), (grain(), after, before)):
            frame = device.begin_frame()
            results.append(filter.run(frame, stand_in, None, samples_texture(device, samples), PROJECTION, identity, PROJECTION, 1,
                                      guide=now, previous_guide=then))
            device.submit(frame)
        picture = device.read_texture(results[-1]).astype('d')
    finally:
        filter.release()
    return picture[:, 1: HALF // 2 - 1, :3].mean(), picture[:, HALF // 2 + 1: -1, :3].mean()


MODULES = pytest.mark.parametrize('module, strides', [('rt_gi_resolve', (1, 3)), ('ao_resolve', (1,))], ids=['bounce light', 'occlusion'])


@MODULES
def test_a_surface_that_was_uncovered_starts_again(device, module, strides):
    left, right = filtered(device, module, strides, uncovered=2.0)
    # on the right the frame before is blended in, and on the left what the pixel shows now was not there
    assert right > left + 0.15, (left, right)
    assert left == pytest.approx(0.5, abs=0.1)


def test_a_frame_of_the_bounce_light_is_blended_once_with_the_frame_before(device):
    """The second frame of a view weighs a half against the first over the two draws of the bounce light's filter: each draw reads its own
    stride, and only the last blends.  Occlusion keeps the frame before within the range of the rays about it, so a step is not its test."""
    stand_in = device.create_texture(2 * HALF, 2 * HALF, TextureFormat.RGBA16_FLOAT, USAGE)
    identity = np.identity(4)
    filter = RayFilter(device, 'rt_gi_resolve', (1, 3), guided=True)
    try:
        surface = guide(device, np.full((HALF, HALF), 5.0))
        result = None
        for level, then in ((1.0, None), (0.0, surface)):
            frame = device.begin_frame()
            result = filter.run(frame, stand_in, None, samples_texture(device, np.array([level, level, level, 1.0])), PROJECTION, identity,
                                PROJECTION, 1, guide=surface, previous_guide=then)
            device.submit(frame)
        picture = device.read_texture(result).astype('d')
    finally:
        filter.release()
    assert picture[1:-1, 1:-1, :3].mean() == pytest.approx(0.5, abs=0.02)


@MODULES
def test_a_surface_that_stayed_where_it_was_keeps_its_history(device, module, strides):
    left, right = filtered(device, module, strides, uncovered=5.0)
    assert abs(left - right) < 0.03, (left, right)
    assert right > 0.6


@pytest.mark.parametrize('scene', [2 * HALF, 2 * HALF - 1], ids=['even', 'odd'])
@MODULES
def test_a_still_view_keeps_its_light_where_the_rays_put_it(device, module, strides, scene):
    """Each frame finds the frame before at the centre of the texel its surface was: the light of a still view's rays stays on their texel."""
    stand_in = device.create_texture(scene, scene, TextureFormat.RGBA16_FLOAT, USAGE)
    identity = np.identity(4)
    marked = np.zeros((HALF, HALF, 4), 'f2')
    marked[..., 3] = 1.0
    marked[HALF // 2, HALF // 2, :3] = 1.0
    filter = RayFilter(device, module, strides, guided=True)
    try:
        surface = guide(device, np.full((HALF, HALF), 5.0))
        result = None
        for number in range(30):
            frame = device.begin_frame()
            result = filter.run(frame, stand_in, None, samples_texture(device, marked), PROJECTION, identity, PROJECTION, 1,
                                guide=surface, previous_guide=surface if number else None)
            device.submit(frame)
        light = device.read_texture(result).astype('d')[..., 0]
    finally:
        filter.release()
    rows, columns = np.indices(light.shape)
    total = light.sum()
    centre = ((rows * light).sum() / total, (columns * light).sum() / total)
    assert centre == pytest.approx((HALF // 2, HALF // 2), abs=0.2), centre


@MODULES
def test_a_still_view_settles_on_what_its_rays_find_whatever_they_found_before(device, module, strides):
    """The rays of a still view find 1.0 for a while and then 1.05: the light the filter holds settles at 1.05.

    The filter's history is a half float, whose step near 1 is 1/1024.  A still view blends a frame in at 1/64, so a frame 0.05 from the history
    moves it by less than that step: unless the history is rounded so that it moves by the blend on average, it stops short of what the rays find.
    """
    stand_in = device.create_texture(2 * HALF, 2 * HALF, TextureFormat.RGBA16_FLOAT, USAGE)
    identity = np.identity(4)
    filter = RayFilter(device, module, strides, guided=True)
    try:
        surface = guide(device, np.full((HALF, HALF), 5.0))
        result = None
        for number in range(700):
            level = 1.0 if number < 100 else 1.05
            frame = device.begin_frame()
            result = filter.run(frame, stand_in, None, samples_texture(device, np.array([level, level, level, 1.0])), PROJECTION, identity,
                                PROJECTION, 1, guide=surface, previous_guide=surface if number else None)
            device.submit(frame)
        light = device.read_texture(result).astype('d')[1:-1, 1:-1, :3].mean()
    finally:
        filter.release()
    assert light == pytest.approx(1.05, abs=0.004), light


def test_a_surface_a_little_in_front_of_the_one_the_frame_before_showed_starts_again(device):
    """A porch column stands a few decimetres in front of the wall behind it: the light of the wall does not carry onto the column."""
    left, right = filtered(device, 'rt_gi_resolve', (1, 3), uncovered=4.85)
    assert right > left + 0.15, (left, right)
    assert left == pytest.approx(0.5, abs=0.1)


@pytest.mark.parametrize('uncovered', [2.0, 5.0], ids=['uncovered', 'kept'])
def test_an_uncovered_pixel_averages_its_own_frames_evenly(device, uncovered):
    """A surface uncovered late in a view has only its own frames: the second of them weighs a half, whatever the view's frames weigh by then."""
    stand_in = device.create_texture(2 * HALF, 2 * HALF, TextureFormat.RGBA16_FLOAT, USAGE)
    identity = np.identity(4)
    filter = RayFilter(device, 'rt_gi_resolve', (1, 3), guided=True)
    try:
        first = guide(device, np.full((HALF, HALF), 5.0))
        second = guide(device, np.full((HALF, HALF), uncovered))
        frames = [(1.0, first, None)] + [(1.0, first, first)] * 39 + [(0.2, second, first), (1.0, second, second)]
        result = None
        for level, now, then in frames:
            frame = device.begin_frame()
            result = filter.run(frame, stand_in, None, samples_texture(device, np.array([level, level, level, 1.0])), PROJECTION, identity,
                                PROJECTION, 1, guide=now, previous_guide=then)
            device.submit(frame)
        light = device.read_texture(result).astype('d')[1:-1, 1:-1, :3].mean()
    finally:
        filter.release()
    if uncovered == 5.0:
        assert light > 0.95, light  # the surface that stayed keeps its forty frames
    else:
        assert light == pytest.approx(0.6, abs=0.02), light


def test_the_draws_of_the_bounce_light_leave_a_flat_field_as_it_is(device):
    """Each of the draws reads what the one before wrote and writes elsewhere, the three of the engine's strides among them."""
    stand_in = device.create_texture(2 * HALF, 2 * HALF, TextureFormat.RGBA16_FLOAT, USAGE)
    identity = np.identity(4)
    filter = RayFilter(device, 'rt_gi_resolve', STRIDES, guided=True)
    try:
        surface = guide(device, np.full((HALF, HALF), 5.0))
        frame = device.begin_frame()
        result = filter.run(frame, stand_in, None, samples_texture(device, np.array([0.5, 0.5, 0.5, 1.0])), PROJECTION, identity,
                            PROJECTION, 1, guide=surface, previous_guide=None)
        device.submit(frame)
        light = device.read_texture(result).astype('d')
    finally:
        filter.release()
    assert light[..., :3] == pytest.approx(0.5, abs=0.01)


@pytest.mark.parametrize('frames, kept', [(0, False), (40, True)], ids=['new', 'gathered'])
def test_the_last_draw_takes_neighbours_for_a_pixel_of_few_frames(device, frames, kept):
    """One marked pixel among dark ones, after ``frames`` dark frames: a new pixel's light is spread over the last draw's reach, and to a
    pixel of many frames the last draw's stride makes no difference."""
    stand_in = device.create_texture(2 * HALF, 2 * HALF, TextureFormat.RGBA16_FLOAT, USAGE)
    identity = np.identity(4)
    dark = np.zeros((HALF, HALF, 4), 'f2')
    dark[..., 3] = 1.0
    marked = dark.copy()
    marked[HALF // 2, HALF // 2, :3] = 100.0
    peaks = []
    for strides in (STRIDES, (*STRIDES[:2], 2 * STRIDES[2] + 1)):
        filter = RayFilter(device, 'rt_gi_resolve', strides, guided=True)
        try:
            surface = guide(device, np.full((HALF, HALF), 5.0))
            result = None
            for number, samples in enumerate([dark] * frames + [marked]):
                frame = device.begin_frame()
                result = filter.run(frame, stand_in, None, samples_texture(device, samples), PROJECTION, identity, PROJECTION, 1,
                                    guide=surface, previous_guide=surface if number else None)
                device.submit(frame)
            peaks.append(device.read_texture(result).astype('d')[..., 0].max())
        finally:
            filter.release()
    engine, wider = peaks
    if kept:
        assert wider == pytest.approx(engine, rel=0.02), peaks
    else:
        assert wider != pytest.approx(engine, rel=0.05), peaks
