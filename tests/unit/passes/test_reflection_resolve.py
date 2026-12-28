"""The reflections' filter (``ssr_resolve.slang``): what of the frame before a frame keeps.

A ray's coverage is 1 where it met something and 0 where it left the scene, so the average a rough surface has settled on is held by no
single frame's rays: the nine about a pixel may all have met something.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes import shadowmath  # noqa: E402 after the skip
from OpenGLContext.passes.device import screenreflections  # noqa: E402 after the skip
from OpenGLContext.passes.device.fullscreenpass import COLOUR, SAMPLED, ScreenPass  # noqa: E402 after the skip
from OpenGLContext.render.device import TextureFormat, TextureUsage  # noqa: E402 after the skip

HALF = 16
PROJECTION = shadowmath.perspective_matrix(1.0, 1.0, 0.1, 100.0).astype('d')
USAGE = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC | TextureUsage.COPY_DST
#: What a settled view holds: a quarter of the rays met something 0.2 bright.
SETTLED = (0.05, 0.05, 0.05, 0.25)
#: What every ray of this frame found.
HIT = (0.2, 0.2, 0.2, 1.0)
WEIGHT = 1.0 / 12.0


@pytest.fixture(scope='module')
def device(open_vulkan_device):
    with open_vulkan_device() as found:
        yield found


def texture(device, image):
    made = device.create_texture(HALF, HALF, TextureFormat.RGBA16_FLOAT, USAGE)
    made.write(np.broadcast_to(np.asarray(image, 'f2'), (HALF, HALF, 4)).copy())
    return made


def resolved(device, roughness, then=5.0, rays=HIT, traced=True, **view):
    """The filtered pixels of a surface 5 m away of ``roughness``, whose frame before showed a surface ``then`` metres away."""
    screen = ScreenPass(device, 'ssr_resolve', 'resolve_fragment', (TextureFormat.RGBA16_FLOAT,),
                        (COLOUR, COLOUR, COLOUR, SAMPLED, COLOUR), screenreflections.BLOCK_BYTES, filter='linear')
    output = device.create_texture(HALF, HALF, TextureFormat.RGBA16_FLOAT, USAGE)
    packed = screenreflections.block(PROJECTION, PROJECTION, (2 * HALF, 2 * HALF), (HALF, HALF), 0.6, 0.1, 0, 10.0, True, 1,
                                     WEIGHT, traced, **view)
    try:
        frame = device.begin_frame()
        screen.run(frame, (output,), packed, (texture(device, (0.0, 0.0, 1.0, 5.0)), texture(device, (roughness, 1.0, 0.0, 0.0)),
                                              texture(device, rays), texture(device, SETTLED), texture(device, (0.0, 0.0, 1.0, then))),
                   clear=(0.0,) * 4)
        device.submit(frame)
        return device.read_texture(output).astype('d')[2:-2, 2:-2].reshape(-1, 4).mean(axis=0)
    finally:
        screen.release()


def blended(history, weight=WEIGHT):
    return np.asarray(history) + (np.asarray(HIT) - history) * weight


def test_a_move_over_an_unchanged_world_keeps_what_a_rough_surface_had_settled_on(device):
    assert resolved(device, 0.3, anchored=True) == pytest.approx(blended(SETTLED), abs=0.005)


def test_a_move_holds_a_mirrors_history_to_the_rays_about_the_pixel(device):
    """A mirror's ray is the same every frame: where the rays about a pixel agree, that is what it reflects now."""
    assert resolved(device, 0.0, anchored=True)[3] > 0.95


def test_a_changed_world_does_not_take_nine_hits_for_every_ray_of_a_rough_surface(device):
    assert resolved(device, 0.3)[3] < 0.45


def test_a_still_view_takes_the_frame_before_as_it_is(device):
    assert resolved(device, 0.3, still=True) == pytest.approx(blended(SETTLED), abs=0.005)


def test_rays_walked_on_the_screen_keep_a_rough_surfaces_history_at_its_own_weight(device):
    """Held to nine rays that all met a small bright thing, or all missed it, the history shows each frame's pattern of rays."""
    walked = resolved(device, 0.3, traced=False, lobe_weight=1.0 / 16.0)
    assert walked == pytest.approx(blended(SETTLED, 1.0 / 16.0), abs=0.005)


def test_rays_walked_on_the_screen_hold_a_mirrors_history_to_the_rays_about_the_pixel(device):
    assert resolved(device, 0.0, traced=False, lobe_weight=1.0 / 16.0)[3] > 0.95


def test_the_history_of_another_surface_is_left_out(device):
    """A thin tube against the wall behind it: what the wall reflected does not carry onto the tube."""
    assert resolved(device, 0.3, then=8.0, anchored=True) == pytest.approx(HIT, abs=0.005)


def test_a_surface_no_ray_reached_and_with_no_history_is_left_to_the_environment(device):
    """Coverage 0, which the correction takes as nothing found."""
    assert resolved(device, 0.3, then=8.0, rays=(0.0, 0.0, 0.0, -1.0), anchored=True)[3] == 0.0


@pytest.mark.parametrize('scene', [2 * HALF, 2 * HALF - 1], ids=['even', 'odd'])
def test_a_still_view_finds_each_pixels_history_on_its_own_texel(device, scene):
    """A frame of an odd size has a half-size target that covers one pixel more than it: the history must not drift across it."""
    ramp = np.zeros((HALF, HALF, 4), 'f2')
    ramp[...] = (np.arange(HALF) / HALF)[None, :, None]
    screen = ScreenPass(device, 'ssr_resolve', 'resolve_fragment', (TextureFormat.RGBA16_FLOAT,),
                        (COLOUR, COLOUR, COLOUR, SAMPLED, COLOUR), screenreflections.BLOCK_BYTES, filter='linear')
    output = device.create_texture(HALF, HALF, TextureFormat.RGBA16_FLOAT, USAGE)
    packed = screenreflections.block(PROJECTION, PROJECTION, (scene, scene), (HALF, HALF), 0.6, 0.1, 0, 10.0, True, 1, 0.0, True,
                                     still=True)
    made = device.create_texture(HALF, HALF, TextureFormat.RGBA16_FLOAT, USAGE)
    made.write(ramp)
    try:
        frame = device.begin_frame()
        screen.run(frame, (output,), packed, (texture(device, (0.0, 0.0, 1.0, 5.0)), texture(device, (0.3, 1.0, 0.0, 0.0)),
                                              texture(device, HIT), made, texture(device, (0.0, 0.0, 1.0, 5.0))), clear=(0.0,) * 4)
        device.submit(frame)
        picture = device.read_texture(output).astype('d')
    finally:
        screen.release()
    assert picture[2:-2, 2:-2] == pytest.approx(ramp.astype('d')[2:-2, 2:-2], abs=0.004)
