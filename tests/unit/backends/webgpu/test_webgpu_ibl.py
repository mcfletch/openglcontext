"""The environment probe of a WebGPU frame: which environment it is made of, and the textures it holds.

The choice of source, the mip chains and the pass blocks are plain arrays and are checked with no device.
The live cases build probes on the CPU adapter from environments whose answers are known: a uniform
one has the same irradiance and radiance everywhere, and a cube with one bright face is brightest
on the side that faces it.
"""

import math
from types import SimpleNamespace

import numpy as np
import pytest

from OpenGLContext.passes.device import environmentprobe as probes
from OpenGLContext.render.device import Texture
from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight, face_directions


def faces(value, size=4):
    return [np.full((size, size, 3), value, np.float32) for _ in range(6)]


def lit(**named):
    """A light with one level of images and the nine coefficients that make it an environment."""
    return ImageBasedLight(specular=[faces(1.0)], irradianceCoefficients=[(1, 1, 1)] + [(0, 0, 0)] * 8, **named)


class TestChoosingASource:
    def choose(self, light=None, panorama=None, prefix=None, found=None):
        return probes.choose_source(light, panorama, 3, prefix, lambda _prefix: found)

    def test_with_nothing_the_environment_is_the_studio(self):
        source = self.choose()
        assert source.kind == 'studio' and source.studio

    def test_a_light_with_images_outranks_a_panorama_and_a_face_set(self):
        light = lit()
        source = self.choose(light, np.ones((2, 4, 3), np.float32), 'sky_', {0: faces(1.0)[0]})
        assert source.kind == 'light' and source.data is light and not source.studio

    def test_a_light_with_no_images_is_not_an_environment(self):
        assert self.choose(ImageBasedLight()).kind == 'studio'

    def test_a_light_with_no_coefficients_is_not_an_environment(self):
        assert self.choose(ImageBasedLight(specular=[faces(1.0)])).kind == 'studio'

    def test_a_light_that_is_a_generated_cube_is_not_an_environment(self):
        light = lit()
        light.generated = object()
        assert self.choose(light).kind == 'studio'

    def test_a_panorama_outranks_a_face_set(self):
        source = self.choose(None, np.ones((2, 4, 3), np.float32), 'sky_', {0: faces(1.0)[0]})
        assert source.kind == 'equirect' and source.key == ('equirect', 3)

    def test_a_face_set_is_an_environment_where_every_face_is_there(self):
        source = self.choose(prefix='sky_', found={0: faces(1.0)[0]})
        assert source.kind == 'cube' and source.key == ('cube', 'sky_')

    def test_a_face_set_with_a_missing_face_is_the_studio(self):
        assert self.choose(prefix='sky_', found=None).kind == 'studio'

    def test_a_light_is_the_same_source_until_it_is_edited(self):
        light = lit()
        before = self.choose(light)
        assert before.same_as(self.choose(light))
        light.intensity = 2.0
        assert not before.same_as(self.choose(light))
        assert not before.same_as(self.choose(lit()))

    def test_a_panorama_is_a_new_source_when_its_generation_moves(self):
        a = probes.choose_source(None, np.ones((2, 4, 3), np.float32), 3, None, lambda _p: None)
        b = probes.choose_source(None, np.ones((2, 4, 3), np.float32), 4, None, lambda _p: None)
        assert a.same_as(a) and not a.same_as(b)
        assert not a.same_as(probes.choose_source(None, None, 4, None, lambda _p: None))


class TestMipChains:
    def test_a_chain_halves_to_one_texel(self):
        chain = probes.float_mip_chain(np.zeros((8, 16, 3), np.float32))
        assert [level.shape[:2] for level in chain] == [(8, 16), (4, 8), (2, 4), (1, 2), (1, 1)]

    def test_a_level_is_the_average_of_the_four_texels_under_it(self):
        texels = np.arange(16, dtype=np.float32).reshape(4, 4, 1)
        level = probes.float_mip_chain(texels)[1]
        assert level[0, 0, 0] == pytest.approx((0 + 1 + 4 + 5) / 4)
        assert level[1, 1, 0] == pytest.approx((10 + 11 + 14 + 15) / 4)

    def test_a_side_that_is_not_even_gives_its_last_texel_the_extra_one(self):
        texels = np.array([[[0.0], [3.0], [9.0]]], np.float32)
        assert probes.float_mip_chain(texels)[1][0, 0, 0] == pytest.approx(4.0)

    def test_two_sides_that_are_not_even_are_averaged_by_the_same_weights(self):
        from OpenGLContext.passes.device import framescene

        texels = np.random.default_rng(3).random((5, 3, 3)).astype(np.float32)
        expected = np.einsum('px,oxc->opc', framescene.box_weights(3),
                             np.einsum('oy,yxc->oxc', framescene.box_weights(5), texels))
        assert probes.float_mip_chain(texels)[1] == pytest.approx(expected, abs=1e-6)

    def test_values_above_what_a_byte_holds_are_kept(self):
        assert probes.float_mip_chain(np.full((2, 2, 3), 400.0, np.float32))[1][0, 0, 0] == 400.0


class TestTheLevelTheIrradianceBakeReadsAt:
    """The bake reads the environment at the level the desktop GL of the same kind of adapter takes."""

    @pytest.mark.parametrize('software', [True, False])
    def test_a_software_rasteriser_reads_the_finest_level(self, software, monkeypatch):
        made = {}
        monkeypatch.setattr(probes.slang, 'module_program', lambda device, module, **named: None)
        monkeypatch.setattr(probes.pipelines, 'description', lambda state, **named: named)

        def create_pipeline(described):
            made.update(described)

        stub = SimpleNamespace(software=software, uniform_alignment=256, create_sampler=lambda **named: None,
                               create_pipeline=create_pipeline)
        probes._Recorder(stub).pipeline('irradiance_fragment')
        assert made['constants'] == {'FINEST_LEVELS': int(software)}


class TestTheBlocks:
    def test_a_half_float_image_is_opaque_and_clamped_to_what_a_half_holds(self):
        half = probes.half_faces(np.array([[[1e9, -1e9, 0.5]]], np.float32))
        assert half.dtype == np.float16 and half.shape == (1, 1, 4)
        assert half[0, 0].tolist() == [65504.0, -65504.0, 0.5, 1.0]

    def test_the_turn_is_stored_by_columns_so_a_direction_reads_at_d_times_turn(self):
        turn = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]], np.float64)
        rows = probes.turn_columns(turn)[:, :3]
        direction = np.array([1.0, 2.0, 3.0])
        assert (rows @ direction) == pytest.approx(direction @ turn)

    def test_no_turn_is_the_identity(self):
        assert (probes.turn_columns(None)[:, :3] == np.identity(3)).all()

    def test_a_block_is_the_size_the_shader_declares(self):
        assert len(probes._Block().pack()) == probes.PARAMS_BYTES  # noqa: SLF001 the block the passes upload


@pytest.fixture(scope='module')
def device(webgpu_device_shared):
    return webgpu_device_shared


def read(device, texture, layer=0, level=0):
    return device.read_texture(texture, layer=layer, level=level)[..., :3]


class TestAUniformEnvironment:
    """Every direction reads radiance 2: irradiance over pi is 2 and every roughness filters to 2."""

    @pytest.fixture(scope='module')
    def probe(self, device):
        return probes.build_probe(device, probes.EnvironmentSource(
            'equirect', ('equirect', 1), np.full((8, 16, 3), 2.0, np.float32)))

    def test_the_textures_are_the_sizes_the_gl_probe_builds(self, probe):
        assert (probe.irradiance.width, probe.irradiance.layers, probe.irradiance.cube) == (32, 6, True)
        assert (probe.prefilter.width, probe.prefilter.mip_levels, probe.prefilter.cube) == (128, 5, True)
        assert (probe.brdf.width, probe.brdf.height) == (256, 256)
        assert probe.max_lod == 4.0 and not probe.studio

    def test_the_irradiance_is_the_radiance_on_every_face(self, device, probe):
        for face in range(6):
            assert read(device, probe.irradiance, face) == pytest.approx(2.0, abs=0.02)

    def test_every_level_of_the_specular_map_is_the_radiance(self, device, probe):
        for level in range(5):
            assert read(device, probe.prefilter, 3, level) == pytest.approx(2.0, abs=0.02)

    def test_the_brdf_table_is_finite_and_conserves_energy(self, device, probe):
        table = read(device, probe.brdf)
        assert np.isfinite(table).all()
        assert (table[..., 0] + table[..., 1]).max() <= 1.02

    def test_a_smooth_surface_seen_head_on_reflects_all_of_f0(self, device, probe):
        scale, bias, _ = read(device, probe.brdf)[0, -1]
        assert scale == pytest.approx(1.0, abs=0.05) and bias == pytest.approx(0.0, abs=0.05)

    def test_a_rough_surface_seen_at_a_grazing_angle_reflects_less(self, device, probe):
        table = read(device, probe.brdf)
        assert table[-1, 8, 0] + table[-1, 8, 1] < table[0, -1, 0] + table[0, -1, 1] - 0.3


def charlie_albedo(n_dot_v, roughness, samples=512):
    """The Charlie lobe times the cosine, integrated over the hemisphere by the table's own uniform samples."""
    def radical(i):
        bits = int(i)
        reversed_bits = int('{:032b}'.format(bits)[::-1], 2)
        return reversed_bits * 2.3283064365386963e-10

    alpha_g = max(roughness, 1e-6) ** 2

    def helper(x):
        k = (1.0 - alpha_g) ** 2
        a, b, c = 21.5473 + (25.3245 - 21.5473) * k, 3.82987 + (3.32435 - 3.82987) * k, 0.19823 + (0.16801 - 0.19823) * k
        d, e = -1.97760 + (-1.27393 + 1.97760) * k, -4.32054 + (-4.85967 + 4.32054) * k
        return a / (1.0 + b * x ** c) + d * x + e

    def lam(cosine):
        if abs(cosine) < 0.5:
            return math.exp(helper(cosine))
        return math.exp(2.0 * helper(0.5) - helper(1.0 - cosine))

    view = np.array([math.sqrt(1.0 - n_dot_v ** 2), 0.0, n_dot_v])
    total = 0.0
    for i in range(samples):
        cos_t = radical(i)
        sin_t = math.sqrt(max(1.0 - cos_t * cos_t, 0.0))
        phi = 2.0 * math.pi * i / samples
        light = np.array([math.cos(phi) * sin_t, math.sin(phi) * sin_t, cos_t])
        if light[2] <= 0.0:
            continue
        half = view + light
        half /= np.linalg.norm(half)
        sin2h = max(1.0 - half[2] ** 2, 0.0078125)
        distribution = (2.0 + 1.0 / alpha_g) * sin2h ** (0.5 / alpha_g) / (2.0 * math.pi)
        visibility = min(max(1.0 / ((1.0 + lam(n_dot_v) + lam(light[2])) * 4.0 * n_dot_v * light[2]), 0.0), 1.0)
        total += distribution * visibility * light[2]
    return total * 2.0 * math.pi / samples


class TestTheSheenChannelOfTheTable:
    """The blue channel is the directional albedo of the sheen lobe, as ibl_brdf.frag integrates it."""

    @pytest.fixture(scope='module')
    def table(self, device):
        probe = probes.build_probe(device, probes.EnvironmentSource(
            'equirect', ('equirect', 1), np.full((8, 16, 3), 1.0, np.float32)))
        return read(device, probe.brdf)

    @pytest.mark.parametrize('n_dot_v, roughness', [(0.5, 0.5), (0.9, 0.2), (0.2, 0.8)])
    def test_the_albedo_is_the_integral_of_the_lobe(self, table, n_dot_v, roughness):
        # texel (column, row) is at ((column + 0.5) / 256, (row + 0.5) / 256) of the table
        column, row = int(n_dot_v * 256), int(roughness * 256)
        expected = charlie_albedo((column + 0.5) / 256, (row + 0.5) / 256)
        assert table[row, column, 2] == pytest.approx(expected, rel=0.05, abs=0.01)

    def test_a_rougher_sheen_takes_more_of_the_light(self, table):
        assert table[200, 128, 2] > table[40, 128, 2]


class TestACubeWithOneBrightFace:
    """+Y is 8 and every other face 0.25, in a face set of 128 texels."""

    @pytest.fixture(scope='module')
    def probe(self, device):
        found = {face: np.full((128, 128, 3), 8.0 if face == 2 else 0.25, np.float32) for face in range(6)}
        return probes.build_probe(device, probes.EnvironmentSource('cube', ('cube', 'x'), found))

    def test_the_face_that_looks_at_the_bright_one_is_the_brightest_irradiance(self, device, probe):
        up, down, side = (read(device, probe.irradiance, face)[16, 16, 0] for face in (2, 3, 0))
        assert up > side > down

    def test_a_smooth_surface_reflects_each_face_as_it_is(self, device, probe):
        assert read(device, probe.prefilter, 2, 0)[64, 64, 0] == pytest.approx(8.0, rel=0.02)
        assert read(device, probe.prefilter, 3, 0)[64, 64, 0] == pytest.approx(0.25, rel=0.02)

    def test_a_rough_surface_reflects_a_blend(self, device, probe):
        smooth, rough = (read(device, probe.prefilter, 0, level)[1 << (6 - level), 1 << (6 - level), 0]
                         for level in (0, 4))
        assert 0.25 < smooth < rough < 8.0 or smooth < 0.3 < rough

    def test_a_texel_of_a_face_is_a_half_float_of_what_was_given(self, device, probe):
        assert read(device, probe.prefilter, 4, 0)[10, 10, 0] == pytest.approx(0.25, rel=0.01)


class TestTheStudio:
    @pytest.fixture(scope='module')
    def probe(self, device):
        return probes.build_probe(device, probes.EnvironmentSource('studio', ('studio',)))

    def test_it_is_the_studio(self, probe):
        assert probe.studio

    def test_the_sky_is_brighter_than_the_floor(self, device, probe):
        sky, floor = (read(device, probe.irradiance, face)[16, 16, 0] for face in (2, 3))
        assert sky > 3 * floor

    def test_a_smooth_surface_looking_up_reflects_the_studios_sky(self, device, probe):
        assert read(device, probe.prefilter, 2, 0)[64, 64] == pytest.approx((0.55, 0.56, 0.58), abs=0.5)


class TestAnImageLight:
    @pytest.fixture(scope='module')
    def light(self):
        chain = [[np.full((16 >> level,) * 2 + (3,), 1.0 + level, np.float32) for _ in range(6)] for level in range(5)]
        return ImageBasedLight(specular=chain, intensity=2.0, irradianceCoefficients=[(1.0, 0.5, 0.25)] + [(0, 0, 0)] * 8)

    @pytest.fixture(scope='module')
    def probe(self, device, light):
        return probes.build_probe(device, probes.EnvironmentSource('light', ('light', light.version), light))

    def test_the_irradiance_is_the_coefficients_evaluated_over_pi_and_scaled(self, device, probe, light):
        expected = light.irradiance_faces(32)[1]
        assert read(device, probe.irradiance, 1) == pytest.approx(expected, rel=2e-3, abs=2e-3)

    def test_each_level_reads_the_light_at_its_roughness_scaled_by_its_intensity(self, device, probe):
        for level in range(5):
            assert read(device, probe.prefilter, 4, level)[2, 2, 0] == pytest.approx(2.0 * (1.0 + level), rel=0.01)

    def test_a_light_that_is_not_the_studio_says_so(self, probe):
        assert not probe.studio

    def test_a_turn_reads_the_faces_from_the_turned_direction(self, device):
        chain = [[np.full((8, 8, 3), 4.0 if face == 0 else 0.0, np.float32) for face in range(6)]]
        light = ImageBasedLight(specular=chain, rotation=(0.0, np.sqrt(0.5), 0.0, np.sqrt(0.5)),
                                irradianceCoefficients=[(1, 1, 1)] + [(0, 0, 0)] * 8)
        probe = probes.build_probe(device, probes.EnvironmentSource('light', ('light', 1), light))
        # A quarter turn about y takes the +x environment to another face: the +x face of the probe goes dark.
        assert read(device, probe.prefilter, 0, 0)[64, 64, 0] < 0.5
        assert max(float(read(device, probe.prefilter, face, 0)[64, 64, 0]) for face in range(1, 6)) > 3.5

    def test_the_directions_of_the_probes_faces_are_the_lights(self):
        assert face_directions(2, 4)[0, 0, 1] > 0.5, 'face 2 looks up in the light'

    def test_a_single_level_that_is_the_environment_is_filtered_for_each_roughness(self, device):
        chain = [[np.full((16, 16, 3), 3.0, np.float32) for _ in range(6)]]
        light = ImageBasedLight(specular=chain, irradianceCoefficients=[(1, 1, 1)] + [(0, 0, 0)] * 8)
        light.prefiltered = False
        probe = probes.build_probe(device, probes.EnvironmentSource('light', ('light', 1), light))
        for level in range(5):
            assert read(device, probe.prefilter, 1, level) == pytest.approx(3.0, abs=0.05)


class TestWithNoProbe:
    def test_the_stand_ins_are_one_texel_each(self, device):
        cube, table = probes.dummy_probe_textures(device)
        assert (cube.width, cube.layers, cube.cube) == (1, 6, True)
        assert (table.width, table.height) == (1, 1)
        assert isinstance(cube, Texture)


from tests.helpers import scenes  # noqa: E402 beside the tests that use it


class TestAdaptingToTheFrameRate:
    """``ibl`` ``auto`` drops from the probe to the analytic sky while the frame rate is low, and climbs back."""

    @staticmethod
    def mode_of(context):
        from OpenGLContext.passes.renderpass import device_pass

        planned = device_pass(context).prepare(context)
        return int(np.frombuffer(planned.frame_block, np.float32)[16 + 4 * 4])

    @pytest.fixture
    def hardware_auto(self, monkeypatch):
        """A scene drawn with ``auto`` on an adapter that would choose the probe, whose frame rate the test sets."""
        from OpenGLContext.passes import ibl
        from OpenGLContext.testing.glcontext import api_unavailable
        from OpenGLContext.testing.scenes import scene_context

        reason = api_unavailable('webgpu')
        if reason:
            pytest.skip(reason)
        monkeypatch.setattr(ibl, 'resolve_ibl_mode', lambda renderer, requested='auto', probe=None: 'full')
        with scene_context(scenes.probe_of_the_studio_and_a_sun(), size=(16, 16), api='webgpu', ibl='auto',
                           environment={'OPENGLCONTEXT_IBL': 'auto'}) as context:
            rates = {'fps': 100.0}
            monkeypatch.setattr(type(context.frameCounter), 'recentFps', lambda self: rates['fps'])
            context.OnDraw(force=1)
            yield context, rates

    def test_a_scene_that_draws_fast_keeps_the_probe(self, hardware_auto):
        context, _rates = hardware_auto
        assert [self.mode_of(context) for _ in range(5)] == [2] * 5

    def test_a_scene_that_stays_slow_drops_to_the_sky_and_a_fast_one_climbs_back(self, hardware_auto):
        from OpenGLContext.passes import ibl

        context, rates = hardware_auto
        rates['fps'] = 20.0
        modes = [self.mode_of(context) for _ in range(ibl.IBLController.DOWN_FRAMES + 2)]
        assert modes[0] == 2 and modes[-1] == 1
        rates['fps'] = 120.0
        modes = [self.mode_of(context) for _ in range(ibl.IBLController.COOLDOWN + ibl.IBLController.UP_FRAMES + 2)]
        assert modes[0] == 1 and modes[-1] == 2

    def test_a_mode_that_was_named_is_not_adapted(self, hardware_auto, monkeypatch):
        from OpenGLContext.testing.scenes import scene_context

        _context, rates = hardware_auto
        rates['fps'] = 5.0
        with scene_context(scenes.probe_of_the_studio_and_a_sun(), size=(16, 16), api='webgpu', ibl='full') as named:
            named.OnDraw(force=1)
            assert [self.mode_of(named) for _ in range(40)] == [2] * 40

    def test_a_capture_is_not_adapted(self, hardware_auto, monkeypatch):
        context, rates = hardware_auto
        monkeypatch.setattr(type(context), 'renderingForCapture', property(lambda self: True))
        context._devicePass._adapted_ibl.controller = None
        rates['fps'] = 5.0
        assert [self.mode_of(context) for _ in range(40)] == [2] * 40


class TestTheMeanRadiance:

    def test_an_even_panorama_has_its_own_radiance(self):
        even = np.full((16, 32, 3), (0.4, 0.2, 0.1), np.float32)
        source = probes.EnvironmentSource('equirect', ('equirect', 91), even)
        assert probes.mean_radiance(source) == pytest.approx((0.4, 0.2, 0.1))

    def test_the_rows_are_weighted_by_the_solid_angle_they_cover(self):
        picture = np.zeros((16, 8, 3), np.float32)
        picture[0] = 10.0
        source = probes.EnvironmentSource('equirect', ('equirect', 92), picture)
        assert 0.0 < probes.mean_radiance(source)[0] < 10.0 / 16.0

    def test_the_mean_is_kept_while_the_panorama_is_the_same_and_made_again_for_another(self):
        first = np.full((8, 8, 3), 1.0, np.float32)
        source = probes.EnvironmentSource('equirect', ('equirect', 93), first)
        assert probes.mean_radiance(source) == pytest.approx((1.0, 1.0, 1.0))
        second = probes.EnvironmentSource('equirect', ('equirect', 93), first * 3.0)
        assert probes.mean_radiance(second) == pytest.approx((3.0, 3.0, 3.0))

    def test_no_panorama_has_no_mean(self):
        assert probes.mean_radiance(None) == (0.0, 0.0, 0.0)
        assert probes.mean_radiance(probes.EnvironmentSource('studio', ('studio',))) == (0.0, 0.0, 0.0)


class TestPreparedPanoramas:
    """What a probe's build reads of a panorama on the processor can be made ahead of it, once for the array."""

    @staticmethod
    def panorama(value=1.0):
        return np.full((8, 16, 3), value, np.float32)

    def test_the_levels_are_the_half_float_chain_down_to_one_texel_and_the_mean_is_the_sphere_mean(self):
        pixels = self.panorama(2.0)
        made = probes.prepare_panorama(pixels)
        expected = probes.float_mip_chain(pixels)
        assert len(made.levels) == len(expected) and made.levels[-1].shape[:2] == (1, 1)
        assert all(level.dtype == np.float16 and level.shape[2] == 4 for level in made.levels)
        assert made.levels[1][..., :3] == pytest.approx(expected[1], abs=1e-3)
        assert made.mean == pytest.approx((2.0, 2.0, 2.0))

    def test_the_same_array_is_prepared_once_and_another_array_is_prepared_afresh(self):
        pixels = self.panorama()
        assert probes.prepare_panorama(pixels) is probes.prepare_panorama(pixels)
        assert probes.prepared_panorama(pixels) is not None
        assert probes.prepared_panorama(self.panorama()) is None

    def test_only_the_last_few_panoramas_are_kept(self):
        first = self.panorama()
        probes.prepare_panorama(first)
        for value in range(probes._PREPARED_LIMIT):
            probes.prepare_panorama(self.panorama(value + 2.0))
        assert probes.prepared_panorama(first) is None

    def test_the_mean_radiance_of_a_prepared_panorama_is_the_one_prepared(self):
        pixels = self.panorama(3.0)
        probes.prepare_panorama(pixels)
        source = probes.EnvironmentSource('equirect', ('equirect', 94), pixels)
        assert probes.mean_radiance(source) == pytest.approx((3.0, 3.0, 3.0))
        assert source.key not in probes._MEANS

    def test_a_probe_built_from_a_prepared_panorama_makes_no_chain_of_its_own(self, device, monkeypatch):
        pixels = self.panorama(2.0)
        probes.prepare_panorama(pixels)

        def refused(_texels):
            raise AssertionError('the chain was made again')

        monkeypatch.setattr(probes, 'float_mip_chain', refused)
        probe = probes.build_probe(device, probes.EnvironmentSource('equirect', ('equirect', 95), pixels))
        assert read(device, probe.irradiance, 0) == pytest.approx(2.0, abs=0.02)


class TestAProbeBuiltOverSeveralFrames:
    @staticmethod
    def source():
        pixels = np.random.default_rng(3).uniform(0.1, 4.0, (8, 16, 3)).astype(np.float32)
        return probes.EnvironmentSource('equirect', ('equirect', 'stepped'), pixels)

    def test_the_passes_are_made_a_few_at_a_time_and_the_probe_arrives_with_the_last(self, device):
        build = probes.ProbeBuild(device, self.source())
        steps = 0
        probe = None
        while probe is None:
            probe = build.step(10)
            steps += 1
            assert steps <= build.passes
        assert steps == -(-build.passes // 10) > 1

    def test_the_stepped_probe_is_the_probe_built_at_once(self, device):
        source = self.source()
        whole = probes.build_probe(device, source)
        build = probes.ProbeBuild(device, source)
        stepped = None
        while stepped is None:
            stepped = build.step(7)
        for layer in range(6):
            assert read(device, stepped.irradiance, layer) == pytest.approx(read(device, whole.irradiance, layer), abs=1e-3)
        for level in range(probes.PREFILTER_LEVELS):
            assert read(device, stepped.prefilter, 2, level) == pytest.approx(read(device, whole.prefilter, 2, level), abs=1e-3)
        assert read(device, stepped.brdf) == pytest.approx(read(device, whole.brdf), abs=1e-3)

    def test_a_step_with_no_count_finishes_the_probe(self, device):
        assert probes.ProbeBuild(device, self.source()).step() is not None
