"""Aerial perspective's arithmetic (``OpenGLContext.passes.atmosphere``) and the fields of the Fog that set it, with no device."""
import math

import numpy as np
import pytest

from OpenGLContext.passes import atmosphere
from OpenGLContext.passes.device import lighttiles, framescene
from OpenGLContext.passes.atmosphere import Atmosphere, Haze
from OpenGLContext.scenegraph.fog import Aerial, Fog


def numeric_depth(extinction, falloff, base, height, slope, near, far, steps=200_000):
    """The optical depth by the midpoint rule, which the closed form is compared with."""
    t = near + (np.arange(steps) + 0.5) * (far - near) / steps
    h = height + slope * t
    return float((extinction * np.exp(-falloff * np.maximum(h - base, 0.0))).sum() * (far - near) / steps)


class TestTheOpticalDepth:

    def test_a_medium_of_one_density_takes_its_extinction_times_the_distance(self):
        assert atmosphere.optical_depth(0.01, 0.0, 0.0, 5.0, 0.3, 10.0, 110.0) == pytest.approx(1.0)

    def test_a_medium_that_thins_with_height_matches_the_integral_taken_numerically(self):
        for slope in (-0.6, -0.05, 0.0, 0.02, 0.3, 0.9):
            for height in (-5.0, 0.0, 12.0, 80.0):
                found = atmosphere.optical_depth(0.004, 0.02, 3.0, height, slope, 7.0, 900.0)
                assert found == pytest.approx(numeric_depth(0.004, 0.02, 3.0, height, slope, 7.0, 900.0), rel=1e-4), (slope, height)

    def test_a_ray_that_crosses_the_base_height_takes_the_full_extinction_below_it(self):
        found = atmosphere.optical_depth(0.01, 0.05, 0.0, -10.0, 0.5, 0.0, 40.0)
        below = 0.01 * 40.0
        assert found == pytest.approx(numeric_depth(0.01, 0.05, 0.0, -10.0, 0.5, 0.0, 40.0), rel=1e-4)
        assert found < below

    def test_a_ray_that_climbs_for_ever_has_the_depth_the_exponential_gives(self):
        slope, falloff, extinction, height = 0.2, 0.01, 0.002, 10.0
        far = atmosphere.optical_depth(extinction, falloff, 0.0, height, slope, 0.0, 1e7)
        assert far == pytest.approx(extinction * math.exp(-falloff * height) / (falloff * slope), rel=1e-4)

    def test_a_ray_along_the_horizon_has_no_series_error(self):
        found = atmosphere.optical_depth(0.01, 0.1, 0.0, 4.0, 1e-12, 0.0, 100.0)
        assert found == pytest.approx(0.01 * math.exp(-0.4) * 100.0, rel=1e-6)

    def test_no_distance_has_no_depth_and_the_depth_never_shrinks_with_distance(self):
        assert atmosphere.optical_depth(0.01, 0.02, 0.0, 3.0, 0.1, 50.0, 50.0) == 0.0
        depths = [atmosphere.optical_depth(0.01, 0.02, 0.0, 3.0, -0.1, 0.0, far) for far in (10.0, 40.0, 160.0, 640.0)]
        assert depths == sorted(depths)

    def test_the_transmittance_is_the_exponential_of_the_depth(self):
        assert atmosphere.transmittance(0.01, 0.0, 0.0, 0.0, 0.0, 0.0, 100.0) == pytest.approx(math.exp(-1.0))


class TestThePhaseFunctionAndTheBlend:

    def test_the_phase_function_integrates_to_one_over_the_sphere(self):
        for g in (0.0, 0.4, 0.8):
            cosines = np.linspace(-1.0, 1.0, 400_001)
            total = np.trapezoid(atmosphere.henyey_greenstein(cosines, g), cosines) * 2.0 * math.pi
            assert total == pytest.approx(1.0, rel=1e-3)

    def test_the_weight_is_nothing_at_the_start_and_one_at_the_end(self):
        assert atmosphere.blend_weight(80.0, 80.0, 160.0) == 0.0
        assert atmosphere.blend_weight(160.0, 80.0, 160.0) == 1.0
        assert atmosphere.blend_weight(9000.0, 80.0, 160.0) == 1.0
        assert atmosphere.blend_weight(120.0, 80.0, 160.0) == pytest.approx(0.5)

    def test_a_ray_that_looks_at_the_ground_reads_the_sky_at_the_horizon(self):
        low = atmosphere.haze_direction(np.array([0.0, -0.8, -0.6]))
        assert low[1] == pytest.approx(atmosphere.HORIZON / math.hypot(atmosphere.HORIZON, 0.6))
        assert np.linalg.norm(low) == pytest.approx(1.0)
        high = atmosphere.haze_direction(np.array([0.0, 0.8, -0.6]))
        assert high == pytest.approx((0.0, 0.8, -0.6))


MEDIUM = Atmosphere(extinction=0.002, falloff=0.01, base=0.0, ambient=(0.1, 0.05, 0.08), colour=(0.6, 0.5, 0.8), aerial=Aerial())
HAZE = Haze(sky=(1.5, 0.6, 0.3), sun=(0.0, 0.0, 0.0))


def grid_of(medium, height, slope, distance, grid_range):
    """The numbers the froxel grid hands the pass for a ray, where the grid scatters its medium's ambient light only."""
    def depth(at):
        return float(atmosphere.optical_depth(medium.extinction, medium.falloff, medium.base, height, slope, 0.0, at))

    reached = min(distance, grid_range)
    t_reached = math.exp(-depth(reached))
    t_start = math.exp(-depth(min(atmosphere.BLEND_START * grid_range, reached)))
    light = np.asarray(medium.ambient) * (1.0 - t_reached)
    return light, t_reached, t_start


def pixel(distance, atmosphere_=MEDIUM, haze=HAZE, scene=(0.0, 0.0, 0.0), height=20.0, slope=0.02, grid_range=160.0):
    light, t, t_start = grid_of(atmosphere_, height, slope, distance, grid_range)
    return atmosphere.composite(np.array(scene), light, t, t_start, atmosphere=atmosphere_, haze=haze, height=height, slope=slope,
                                distance=distance, grid_range=grid_range)


class TestTheComposite:

    def test_what_the_grid_covers_is_left_as_the_grid_has_it_up_to_the_blend(self):
        light, t, t_start = grid_of(MEDIUM, 20.0, 0.02, 60.0, 160.0)
        found = atmosphere.composite(np.array([0.3, 0.3, 0.3]), light, t, t_start, atmosphere=MEDIUM, haze=HAZE, height=20.0, slope=0.02,
                                     distance=60.0, grid_range=160.0)
        assert found == pytest.approx(0.3 * t + light)

    def test_the_picture_is_continuous_across_the_range_of_the_grid(self):
        for slope in (-0.2, 0.0, 0.05, 0.4):
            before, after = (pixel(160.0 + eps, scene=(0.2, 0.2, 0.2), slope=slope) for eps in (-1e-3, 1e-3))
            assert after == pytest.approx(before, abs=1e-4), slope

    def test_the_picture_is_continuous_where_the_blend_starts(self):
        before, after = (pixel(80.0 + eps, scene=(0.2, 0.2, 0.2)) for eps in (-1e-3, 1e-3))
        assert after == pytest.approx(before, abs=1e-4)

    def test_a_black_surface_far_away_is_the_haze_the_medium_scatters(self):
        far = 20000.0
        found = pixel(far)
        t = float(atmosphere.transmittance(MEDIUM.extinction, MEDIUM.falloff, MEDIUM.base, 20.0, 0.02, 0.0, far))
        assert t < 0.3
        assert found == pytest.approx(np.asarray(HAZE.sky) * (1.0 - t), rel=0.15)

    def test_farther_surfaces_are_lighter_and_closer_to_the_haze_colour(self):
        scene = np.array([0.02, 0.02, 0.02])
        colours = [pixel(d, scene=scene, haze=Haze(sky=(1.5, 0.6, 0.3), sun=(0, 0, 0))) for d in (150.0, 300.0, 600.0, 1200.0)]
        luminance = [c.sum() for c in colours]
        assert luminance == sorted(luminance)
        redness = [c[0] / c.sum() for c in colours]
        assert redness == sorted(redness) and redness[-1] > 0.5

    def test_a_distance_scale_hazes_the_distance_faster(self):
        thick = MEDIUM._replace(aerial=Aerial(distance_scale=3.0))
        assert pixel(500.0, thick).sum() > pixel(500.0).sum()

    def test_the_sun_glows_toward_it_and_only_beyond_the_grid(self):
        lit = Haze(sky=HAZE.sky, sun=(3.0, 3.0, 3.0))
        assert pixel(100.0, haze=lit) == pytest.approx(pixel(100.0))
        assert pixel(600.0, haze=lit).sum() > pixel(600.0).sum()

    def test_no_strength_leaves_the_medium_its_own_ambient_light(self):
        plain = MEDIUM._replace(aerial=Aerial(strength=0.0))
        found = pixel(600.0, plain)
        t = float(atmosphere.transmittance(MEDIUM.extinction, MEDIUM.falloff, MEDIUM.base, 20.0, 0.02, 0.0, 600.0))
        assert found == pytest.approx(np.asarray(MEDIUM.ambient) * (1.0 - t), rel=1e-6)

    def test_the_medium_colour_source_never_reads_the_sky(self):
        own = MEDIUM._replace(aerial=Aerial(from_sky=False))
        assert pixel(600.0, own) == pytest.approx(pixel(600.0, own, haze=Haze(sky=(9.0, 9.0, 9.0), sun=(0, 0, 0))))


class TestTheSun:

    def test_the_brightest_directional_light_is_the_sun(self):
        rows = lighttiles.rows_of([
            framescene.LightRecord(kind=2, intensity=50.0),
            framescene.LightRecord(kind=1, intensity=0.5, direction=(0.0, -1.0, 0.0)),
            framescene.LightRecord(kind=1, intensity=3.0, color=(1.0, 0.5, 0.25), direction=(1.0, 0.0, 0.0))])
        toward, radiance = atmosphere.sun_of(rows)
        assert toward == pytest.approx((-1.0, 0.0, 0.0))
        assert radiance == pytest.approx((3.0, 1.5, 0.75))

    def test_a_frame_with_no_directional_light_has_no_sun(self):
        assert not atmosphere.sun_of(lighttiles.rows_of([framescene.LightRecord(kind=2)]))[1].any()
        assert not atmosphere.sun_of(lighttiles.rows_of([]))[1].any()


class TestTheBlock:

    def test_the_block_is_the_size_the_shader_declares(self):
        block = atmosphere.apply_block(MEDIUM, atmosphere.sky_of(True, 2.0, 2.5), (np.array([0.0, 1.0, 0.0]), np.array([2.0, 2.0, 2.0])), np.identity(4))
        assert len(block) == atmosphere.BLOCK_BYTES

    def test_the_block_carries_the_eye_and_whether_the_sky_is_read(self):
        lifted = np.identity(4)
        lifted[3, :3] = (1.0, 7.0, -3.0)
        sun = (np.array([0.0, 1.0, 0.0]), np.array([2.0, 2.0, 2.0]))
        words = np.frombuffer(atmosphere.apply_block(MEDIUM, atmosphere.sky_of(True, 2.0, 2.5), sun, lifted), np.float32, offset=64).reshape(-1, 4)
        assert words[0] == pytest.approx((0.002, 0.01, 0.0, 1.0))
        assert words[1, 3] == 1.0 and words[2, 3] == 2.0 and words[4, 3] == 2.5
        assert words[5, :3] == pytest.approx((1.0, 7.0, -3.0))
        words = np.frombuffer(atmosphere.apply_block(MEDIUM, atmosphere.NO_SKY, sun, lifted), np.float32, offset=64).reshape(-1, 4)
        assert words[1, 3] == 0.0


class TestTheFogFields:

    def test_the_defaults_take_the_haze_from_the_sky(self):
        assert Fog(extinction=0.01).volumetricMedium(np.identity(4)).aerial == Aerial()

    def test_the_fields_give_the_medium_beyond_the_grid(self):
        fog = Fog(extinction=0.01, aerialPerspective=0.5, aerialDistanceScale=2.0, hazeSource='color', sunGlow=1.5, sunGlowAnisotropy=0.6)
        assert fog.volumetricMedium(np.identity(4)).aerial == Aerial(0.5, 2.0, False, 1.5, 0.6)

    def test_a_value_out_of_range_is_held_to_it_and_a_number_that_is_not_one_is_the_default(self):
        fog = Fog(extinction=0.01, aerialPerspective=-3.0, sunGlowAnisotropy=7.0, sunGlow=float('nan'))
        aerial = fog.volumetricMedium(np.identity(4)).aerial
        assert (aerial.strength, aerial.sun_anisotropy, aerial.sun_glow) == (0.0, 0.99, 1.0)


@pytest.mark.parametrize('encoding', ['xml', 'classic', 'json'])
def test_aerial_perspective_travels_through_an_x3d_document(encoding):
    from vrml import x3d as vrml_x3d  # noqa: PLC0415 kept with its use
    from vrml.x3d.scene import X3DScene  # noqa: PLC0415 kept with its use

    fog = Fog(extinction=0.01, aerialPerspective=0.7, aerialDistanceScale=2.5, hazeSource='color', sunGlow=0.4, sunGlowAnisotropy=0.55)
    read = vrml_x3d.loads(vrml_x3d.dumps(X3DScene(children=[fog]), encoding=encoding), prototypes={'Fog': Fog})
    assert not [problem for problem in read.problems if problem.severity == 'error']
    found = read.children[0]
    assert (found.aerialPerspective, found.aerialDistanceScale, found.sunGlow, found.sunGlowAnisotropy) == pytest.approx((0.7, 2.5, 0.4, 0.55))
    assert found.hazeSource == 'color'


def spot_row(position, direction, *, beam=0.2, cutoff=0.4, intensity=60.0, colour=(1.0, 1.0, 1.0), attenuation=(0.0, 0.0, 1.0)):
    return lighttiles.rows_of([framescene.LightRecord(
        kind=3, intensity=intensity, color=colour, position=position, direction=direction, attenuation=attenuation, beam_width=beam,
        cutoff_angle=cutoff)])[0]


def point_row(position, intensity=60.0):
    return lighttiles.rows_of([framescene.LightRecord(kind=2, intensity=intensity, position=position, attenuation=(0.0, 0.0, 1.0))])[0]


def reaching_row(position, *, radius=0.0, light_range=0.0, intensity=60.0):
    """A point light that reaches no farther than ``radius`` (cut off) or ``light_range`` (faded out) metres, where either is above 0."""
    return lighttiles.rows_of([framescene.LightRecord(kind=2, intensity=intensity, position=position, attenuation=(1.0, 0.0, 0.5),
                                                      radius=radius, light_range=light_range)])[0]


def quadrature(row, direction, end, medium, anisotropy, eye_to_world, steps=40_000):
    """The scattering of the light along the ray by the midpoint rule over equal steps of distance, which the equal-angle estimate is compared with."""
    world = np.asarray(eye_to_world, dtype=np.float64)
    height, slope = float(world[3, 1]), float(direction @ world[:3, :3][:, 1])
    total = np.zeros(3)
    for t in (np.arange(steps) + 0.5) * end / steps:
        attenuation, toward = atmosphere.light_attenuation(row, direction * t)
        if attenuation <= 0.0:
            continue
        extinction = medium.extinction * math.exp(-medium.falloff * max(height + slope * t - medium.base, 0.0))
        kept = math.exp(-float(atmosphere.optical_depth(medium.extinction, medium.falloff, medium.base, height, slope, 0.0, t)))
        total += (end / steps) * extinction * kept * attenuation * row[1] * np.asarray(row[4:7], dtype=np.float64) * float(
            atmosphere.henyey_greenstein(float(np.dot(toward, direction)), anisotropy))
    return total * np.asarray(medium.colour)


THIN = Atmosphere(extinction=0.02, falloff=0.0, base=0.0, ambient=(0, 0, 0), colour=(1.0, 0.9, 0.8), aerial=Aerial())
HEIGHT = Atmosphere(extinction=0.03, falloff=0.05, base=0.0, ambient=(0, 0, 0), colour=(1.0, 1.0, 1.0), aerial=Aerial())


def looking(*vector):
    vector = np.asarray(vector, dtype=np.float64)
    return vector / np.linalg.norm(vector)


class TestTheScatterOfALight:

    @pytest.mark.parametrize('aim', [(0.0, 0.0, -1.0), (0.05, 0.02, -1.0), (0.3, 0.0, -1.0), (-0.12, 0.05, -1.0)], ids=['along', 'near', 'across', 'edge'])
    def test_a_point_light_is_integrated_as_the_quadrature_has_it(self, aim):
        row = point_row((0.4, 0.3, -12.0))
        direction = looking(*aim)
        found = atmosphere.light_scatter(row, direction=direction, end=50.0, atmosphere=THIN, anisotropy=0.3, eye_to_world=np.identity(4))
        assert found == pytest.approx(quadrature(row, direction, 50.0, THIN, 0.3, np.identity(4)), rel=0.03)

    @pytest.mark.parametrize('aim', [(0.0, 0.0, -1.0), (0.03, -0.02, -1.0), (0.1, 0.0, -1.0), (-0.2, 0.0, -1.0)], ids=['axis', 'inside', 'edge', 'outside'])
    def test_a_spot_light_scatters_inside_its_cone_only_as_the_quadrature_has_it(self, aim):
        row = spot_row((0.0, -0.5, -1.0), (0.0, 0.0, -1.0))
        direction = looking(*aim)
        found = atmosphere.light_scatter(row, direction=direction, end=40.0, atmosphere=THIN, anisotropy=0.5, eye_to_world=np.identity(4))
        assert found == pytest.approx(quadrature(row, direction, 40.0, THIN, 0.5, np.identity(4)), rel=0.05, abs=1e-5)

    def test_a_medium_that_thins_with_height_is_integrated_with_its_own_extinction(self):
        row = point_row((2.0, 3.0, -9.0))
        lifted = np.identity(4)
        lifted[3, 1] = 4.0
        direction = looking(0.1, 0.1, -1.0)
        found = atmosphere.light_scatter(row, direction=direction, end=60.0, atmosphere=HEIGHT, anisotropy=0.0, eye_to_world=lifted)
        assert found == pytest.approx(quadrature(row, direction, 60.0, HEIGHT, 0.0, lifted), rel=0.03)

    def test_a_ray_that_ends_before_the_light_takes_only_the_air_it_crosses(self):
        row = point_row((0.0, 0.0, -30.0))
        near_end = atmosphere.light_scatter(row, direction=looking(0.0, 0.0, -1.0), end=10.0, atmosphere=THIN, anisotropy=0.0, eye_to_world=np.identity(4))
        far_end = atmosphere.light_scatter(row, direction=looking(0.0, 0.0, -1.0), end=40.0, atmosphere=THIN, anisotropy=0.0, eye_to_world=np.identity(4))
        assert 0.0 < near_end.sum() < far_end.sum()

    def test_the_cone_interval_holds_the_ray_where_it_is_in_the_cone(self):
        row = spot_row((0.0, 0.0, -10.0), (0.0, 0.0, 1.0), cutoff=0.3)
        near, far = atmosphere.cone_interval(row, looking(0.0, 0.0, -1.0), 50.0)
        assert (near, far) == pytest.approx((0.0, 10.0))
        away = spot_row((0.0, 0.0, -10.0), (0.0, 0.0, -1.0), cutoff=0.3)
        assert atmosphere.cone_interval(away, looking(1.0, 0.0, 0.0), 50.0) == (0.0, 0.0)
        assert atmosphere.cone_interval(away, looking(0.0, 0.0, -1.0), 50.0) == pytest.approx((10.0, 50.0))
        assert atmosphere.cone_interval(point_row((0.0, 0.0, -5.0)), looking(0.0, 0.0, -1.0), 7.0) == (0.0, 7.0)

    @pytest.mark.parametrize('radius, light_range', [(3.0, 0.0), (0.0, 3.0), (5.0, 3.0)], ids=['radius', 'range', 'both'])
    def test_the_reach_interval_is_the_ray_inside_the_light_s_sphere(self, radius, light_range):
        row = reaching_row((0.0, 1.0, -10.0), radius=radius, light_range=light_range)
        near, far = atmosphere.reach_interval(row, looking(0.0, 0.0, -1.0), 50.0)
        half = math.sqrt(3.0 ** 2 - 1.0)
        assert (near, far) == pytest.approx((10.0 - half, 10.0 + half))
        assert atmosphere.reach_interval(row, looking(0.0, 0.0, -1.0), 9.0) == pytest.approx((10.0 - half, 9.0))
        assert atmosphere.reach_interval(row, looking(1.0, 0.0, 0.0), 50.0) == (0.0, 0.0)
        assert atmosphere.reach_interval(row, looking(0.0, 0.0, 1.0), 50.0) == (0.0, 0.0)
        assert atmosphere.reach_interval(point_row((0.0, 0.0, -5.0)), looking(1.0, 0.0, 0.0), 7.0) == (0.0, 7.0)

    def test_a_light_with_a_reach_is_sampled_inside_it_only(self, monkeypatch):
        row = reaching_row((0.5, 0.2, -30.0), radius=4.0, light_range=4.0)
        direction = looking(0.0, 0.0, -1.0)
        seen = []
        measured = atmosphere.light_attenuation

        def recording(row, point):
            seen.append(np.linalg.norm(np.asarray(row[8:11], dtype=np.float64) - point))
            return measured(row, point)

        monkeypatch.setattr(atmosphere, 'light_attenuation', recording)
        found = atmosphere.light_scatter(row, direction=direction, end=80.0, atmosphere=THIN, anisotropy=0.3, eye_to_world=np.identity(4))
        assert len(seen) == atmosphere.HALO_SAMPLES and max(seen) <= 4.0
        monkeypatch.setattr(atmosphere, 'light_attenuation', measured)
        assert found == pytest.approx(quadrature(row, direction, 80.0, THIN, 0.3, np.identity(4)), rel=0.06)

    def test_a_ray_that_passes_outside_a_light_s_reach_samples_nothing(self, monkeypatch):
        row = reaching_row((6.0, 0.0, -20.0), radius=4.0)
        monkeypatch.setattr(atmosphere, 'light_attenuation', lambda *a: pytest.fail('sampled outside the reach'))
        assert not atmosphere.light_scatter(row, direction=looking(0.0, 0.0, -1.0), end=50.0, atmosphere=THIN, anisotropy=0.0,
                                            eye_to_world=np.identity(4)).any()

    def test_a_light_that_is_off_has_the_ray_to_itself(self):
        assert not atmosphere.light_scatter(point_row((0.0, 0.0, -5.0), intensity=0.0), direction=looking(0.0, 0.0, -1.0), end=20.0, atmosphere=THIN,
                                            anisotropy=0.0, eye_to_world=np.identity(4)).any()


class TestTheSkyAFrameHas:

    @staticmethod
    def walked(*backgrounds):
        from types import SimpleNamespace  # noqa: PLC0415 kept with its use

        from vrml.vrml97 import nodepath  # noqa: PLC0415 kept with its use

        return SimpleNamespace(backgrounds=[(each, nodepath.NodePath([each])) for each in backgrounds])

    @staticmethod
    def probe(studio=False):
        from types import SimpleNamespace  # noqa: PLC0415 kept with its use

        return SimpleNamespace(studio=studio, max_lod=4.0)

    def test_a_frame_with_no_probe_or_the_studio_has_no_sky_of_its_own(self):
        from OpenGLContext.passes.device import fogpasses  # noqa: PLC0415 kept with its use

        assert fogpasses.sky_for(None, self.walked()) == atmosphere.NO_SKY
        assert fogpasses.sky_for(self.probe(studio=True), self.walked()) == atmosphere.NO_SKY

    def test_the_sky_is_drawn_at_the_exposure_of_the_bound_panorama(self):
        from OpenGLContext.passes.device import fogpasses  # noqa: PLC0415 kept with its use
        from OpenGLContext.scenegraph.hdrbackground import HDRBackground  # noqa: PLC0415 kept with its use

        sky = fogpasses.sky_for(self.probe(), self.walked(HDRBackground(exposure=2.5)))
        assert sky.available and sky.scale == 2.5 and sky.lod == atmosphere.HAZE_LOD
        assert fogpasses.sky_for(self.probe(), self.walked()).scale == 1.0
