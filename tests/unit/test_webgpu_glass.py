"""Transmissive surfaces on WebGPU: which draws are glass, and the backdrop they refract.

Routing and packing are plain functions and are checked with no device.  The backdrop is made on
the CPU adapter from pictures whose averages are known.
"""

import numpy as np
import pytest

from OpenGLContext.passes import webgpuglass as glass
from OpenGLContext.render.device import TextureFormat, TextureUsage
from tests.unit.test_rhi_webgpu import webgpu_unavailable


class TestRouting:
    def test_a_draw_of_no_transmission_is_not_glass_in_any_mode(self):
        for mode in ('full', 'blend', 'off'):
            assert glass.route(0.0, mode, False) == glass.Routing(False, False, None, 0.0)

    def test_full_refracts_by_the_factor_and_does_not_blend(self):
        assert glass.route(0.7, 'full', False) == glass.Routing(True, False, None, 0.7)

    def test_blend_stands_in_a_blended_surface_of_the_opacity_that_is_left(self):
        routed = glass.route(0.7, 'blend', False)
        assert routed.glass and routed.blended and routed.transmission == 0.0
        assert routed.opacity == pytest.approx(0.3)

    def test_blend_keeps_the_highlights_of_fully_transmissive_glass(self):
        assert glass.route(1.0, 'blend', False).opacity == glass.GLASS_MIN_OPACITY == 0.08

    def test_off_draws_the_surface_solid(self):
        assert glass.route(1.0, 'off', False) == glass.Routing(False, False, None, 0.0)

    def test_a_draw_that_blends_already_goes_with_the_blended_ones_and_transmits_nothing(self):
        for mode in ('full', 'blend'):
            assert glass.route(1.0, mode, True) == glass.Routing(False, True, None, 0.0)


class TestPacking:
    FACTORS = {'ior': 1.33, 'thickness': 0.5, 'dispersion': 3.0, 'attenuation_color': (0.1, 0.2, 0.3),
               'attenuation_distance': 2.0}

    def test_the_glass_is_the_factors_of_the_material_and_the_transmission_it_is_drawn_with(self):
        block = np.frombuffer(glass.glass_bytes(self.FACTORS, 0.75), np.float32).reshape(2, 4)
        assert block[0].tolist() == pytest.approx([0.75, 1.33, 0.5, 3.0])
        assert block[1].tolist() == pytest.approx([0.1, 0.2, 0.3, 2.0])

    def test_a_backdrop_has_levels_to_one_texel_on_its_longer_side(self):
        assert [glass.levels_of(*size) for size in ((96, 96), (1, 1), (1280, 720), (3, 100), (2, 2))] == [7, 1, 11, 7, 2]


@pytest.fixture(scope='module')
def device():
    from OpenGLContext.renderapi.webgpu import device as webgpudevice

    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    made = webgpudevice.WebGPUDevice.create(prefer='software')
    yield made
    made.close()


def picture(device, texels, format_=TextureFormat.RGBA8_UNORM):
    """A target holding ``texels`` as the picture of a frame."""
    height, width = texels.shape[:2]
    texture = device.create_texture(width, height, format_, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
    texture.write(texels)
    return texture


def backdrop_of(device, scene):
    made = glass.Backdrop(device, scene.width, scene.height)
    frame = device.begin_frame()
    made.record(frame, scene)
    device.submit(frame)
    return made


class TestTheBackdrop:
    def test_level_zero_is_the_picture(self, device):
        texels = np.random.default_rng(1).integers(0, 255, (8, 8, 4), dtype=np.uint8)
        texels[..., 3] = 255
        made = backdrop_of(device, picture(device, texels))
        assert (device.read_texture(made.texture) == texels).all()

    def test_it_has_the_levels_of_the_gl_buffer(self, device):
        made = glass.Backdrop(device, 96, 40)
        assert made.texture.mip_levels == 7 and made.size == (96, 40)

    def test_a_level_is_the_average_of_the_four_texels_under_each_of_its_texels(self, device):
        texels = np.zeros((4, 4, 4), np.uint8)
        texels[..., 3] = 255
        texels[:2, :2, 0] = 200
        texels[:2, 2:, 1] = 100
        texels[2:, :2, 2] = 60
        made = backdrop_of(device, picture(device, texels))
        level = device.read_texture(made.texture, level=1)
        assert level[0, 0].tolist() == [200, 0, 0, 255]
        assert level[0, 1].tolist() == [0, 100, 0, 255]
        assert level[1, 0].tolist() == [0, 0, 60, 255]
        assert level[1, 1].tolist() == [0, 0, 0, 255]
        assert device.read_texture(made.texture, level=2)[0, 0, :3].tolist() == [50, 25, 15]

    def test_a_linear_hdr_picture_is_clamped_to_what_eight_bits_hold(self, device):
        texels = np.zeros((2, 2, 4), np.float16)
        texels[..., 0], texels[..., 1], texels[..., 2], texels[..., 3] = 4.0, 0.5, -1.0, 1.0
        made = backdrop_of(device, picture(device, texels, TextureFormat.RGBA16_FLOAT))
        assert device.read_texture(made.texture)[0, 0].tolist() == [255, 128, 0, 255]

    def test_a_side_that_is_odd_is_read_between_its_texels_as_a_gpu_blit_reads_it(self, device):
        texels = np.zeros((3, 3, 4), np.uint8)
        texels[..., 3] = 255
        texels[1, 1, 0] = 180
        made = backdrop_of(device, picture(device, texels))
        assert device.read_texture(made.texture, level=1)[0, 0, 0] == 180, 'the middle texel is all a 3 by 3 level reads'

    def test_recording_twice_makes_the_same_levels(self, device):
        texels = np.random.default_rng(2).integers(0, 255, (8, 8, 4), dtype=np.uint8)
        scene = picture(device, texels)
        made = backdrop_of(device, scene)
        first = device.read_texture(made.texture, level=2)
        frame = device.begin_frame()
        made.record(frame, scene)
        device.submit(frame)
        assert (device.read_texture(made.texture, level=2) == first).all()
