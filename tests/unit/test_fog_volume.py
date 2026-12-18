"""The arithmetic of volumetric fog (``OpenGLContext.passes.fogvolume``) and the medium a Fog node gives it, with no device."""
import math

import numpy as np
import pytest

from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.passes import fogvolume, webgpulights, webgpuscene
from OpenGLContext.passes.fogvolume import FogGrid, FogPlan
from OpenGLContext.scenegraph.fog import EXTINCTION_AT_RANGE, Fog, VolumetricMedium


def plan(**changes):
    values = dict(
        medium=VolumetricMedium(0.02, (1.0, 0.9, 0.8), 0.4, 0.1, 0.0, 0.0), grid=FogGrid(), density=1.0,
        lights=fogvolume.FogLights(webgpulights.rows_of([webgpuscene.LightRecord(kind=1, direction=(0.0, -1.0, 0.0))]), (0,), 1), exposure=1.0,
        model_view=np.identity(4), projection=np.identity(4), drawn=np.identity(4))
    values.update(changes)
    return FogPlan(**values)


class TestTheGrid:

    def test_the_default_is_160_by_88_by_64_cells_to_160_metres(self):
        grid = FogGrid()
        assert (grid.columns, grid.rows, grid.slices, grid.range) == (160, 88, 64, 160.0)
        assert grid.cells == 901_120

    def test_the_first_slice_starts_at_the_near_depth_and_the_last_ends_at_the_range(self):
        grid = FogGrid()
        assert grid.depth_of(0) == pytest.approx(fogvolume.NEAR)
        assert grid.depth_of(grid.slices) == pytest.approx(grid.range)

    def test_slices_are_spaced_exponentially(self):
        grid = FogGrid()
        ratios = [grid.depth_of(k + 1) / grid.depth_of(k) for k in range(grid.slices)]
        assert max(ratios) == pytest.approx(min(ratios))

    def test_a_depth_and_its_slice_are_each_others_inverse(self):
        grid = FogGrid(range=80.0, slices=32)
        for depth in (0.7, 3.0, 19.0, 79.0):
            assert grid.depth_of(grid.slice_of(depth)) == pytest.approx(depth)

    def test_a_depth_nearer_than_the_first_slice_is_slice_zero(self):
        assert FogGrid().slice_of(0.1) == 0.0

    @pytest.mark.parametrize('sizes', [dict(columns=0), dict(rows=0), dict(slices=0), dict(range=0.25)])
    def test_an_empty_or_reachless_grid_is_refused(self, sizes):
        with pytest.raises(ValueError):
            FogGrid(**sizes)

    def test_a_grid_the_device_could_not_hold_is_cut_to_the_most_cells(self):
        definition = ContextDefinition()
        definition.volumetricFogGrid = [4000, 4000, 4000]
        grid = fogvolume.grid_of(definition)
        assert (grid.columns, grid.rows, grid.slices) == fogvolume.MOST_CELLS
        assert grid.cells * 16 < 128 * 1024 * 1024

    def test_the_definition_names_the_grid(self):
        definition = ContextDefinition()
        assert fogvolume.grid_of(definition) == FogGrid()
        definition.volumetricFogGrid = [80, 44, 32]
        definition.volumetricFogRange = 60.0
        assert fogvolume.grid_of(definition) == FogGrid(80, 44, 32, 60.0)


def lamp_rows(*records):
    return webgpulights.rows_of(list(records))


class TestTheLights:

    def test_the_headlight_does_not_light_the_air(self):
        sun = webgpuscene.LightRecord(kind=1)
        headlight = webgpuscene.LightRecord(kind=1, color=(1.0, 1.0, 1.0), direction=(0.0, 0.0, -1.0))
        assert len(fogvolume.fog_lights(lamp_rows(sun, headlight), headlight=True).rows) == 1
        assert len(fogvolume.fog_lights(lamp_rows(sun, headlight), headlight=False).rows) == 2

    def test_no_more_lights_than_a_block_holds(self):
        found = fogvolume.fog_lights(lamp_rows(*[webgpuscene.LightRecord(kind=2)] * 40), headlight=False)
        assert len(found.rows) == len(found.origins) == fogvolume.MAX_FOG_LIGHTS

    def test_the_strongest_lights_are_kept_in_their_order_with_the_place_each_had(self):
        records = [webgpuscene.LightRecord(kind=2, intensity=0.1 + index) for index in range(40)]
        found = fogvolume.fog_lights(lamp_rows(*records), headlight=False)
        assert found.origins == tuple(range(24, 40))
        assert found.rows[:, webgpulights.INTENSITY].tolist() == pytest.approx([each.intensity for each in records[24:]])

    def test_a_dimmer_light_by_the_eye_outranks_a_bright_one_far_off(self):
        near = [webgpuscene.LightRecord(kind=2, intensity=10.0, position=(0.0, 0.0, -3.0 - index)) for index in range(16)]
        far = webgpuscene.LightRecord(kind=2, intensity=400.0, position=(0.0, 0.0, -900.0))
        found = fogvolume.fog_lights(lamp_rows(*near, far), headlight=False)
        assert found.origins == tuple(range(16))

    def test_a_directional_light_is_always_kept(self):
        lamps = [webgpuscene.LightRecord(kind=2, intensity=10.0, position=(0.0, 0.0, -3.0)) for _ in range(20)]
        sun = webgpuscene.LightRecord(kind=1, intensity=0.01)
        found = fogvolume.fog_lights(lamp_rows(*lamps, sun), headlight=False)
        assert 20 in found.origins

    def test_the_lights_after_the_lamps_are_lamps_of_no_place(self):
        more = lamp_rows(webgpuscene.LightRecord(kind=2, intensity=50.0))
        found = fogvolume.fog_lights(lamp_rows(webgpuscene.LightRecord(kind=1)), False, 0, more)
        assert found.origins == (0, fogvolume.NO_ORIGIN)

    def test_a_lamp_with_a_ray_and_a_sampled_light_trace(self):
        sampled = webgpuscene.LightRecord(kind=2, sampled=True)
        found = fogvolume.fog_lights(lamp_rows(webgpuscene.LightRecord(kind=1), webgpuscene.LightRecord(kind=2), sampled), False, 0b01)
        assert found.traced == 0b101

    def test_the_first_casting_lights_are_traced(self):
        assert fogvolume.traced_mask(0b1011_0110, 3) == 0b0001_0110
        assert fogvolume.traced_mask(0b1011_0110, 99) == 0b1011_0110
        assert fogvolume.traced_mask(0) == 0


class TestTheJitter:

    def test_it_stays_in_the_cell(self):
        for frame in range(40):
            assert all(0.0 <= each < 1.0 for each in fogvolume.jitter(frame))

    def test_it_repeats_every_sixteen_frames_and_covers_the_cell(self):
        assert fogvolume.jitter(3) == fogvolume.jitter(19)
        points = np.array([fogvolume.jitter(frame) for frame in range(16)])
        assert len({tuple(each) for each in points}) == 16
        assert points.mean(axis=0) == pytest.approx([0.5, 0.5, 0.5], abs=0.07)


class TestTheBlocks:

    def test_the_params_block_is_the_size_the_shader_declares(self):
        assert len(fogvolume.params_block(plan(), None, 0, (0.005, 10000.0), 1.0)) == fogvolume.PARAMS_BYTES

    def test_the_params_block_says_whether_the_history_is_read(self):
        def history_flag(previous):
            block = fogvolume.params_block(plan(), previous, 0, (0.005, 10000.0), 0.1)
            return np.frombuffer(block, np.float32, count=4, offset=192)[3]
        assert history_flag(None) == 0.0
        assert history_flag(np.identity(4)) == 1.0

    def test_the_medium_and_the_lights_are_in_the_params_block(self):
        block = fogvolume.params_block(plan(density=2.0), None, 5, (0.005, 10000.0), 0.1)
        rows = np.frombuffer(block, np.float32, count=7 * 4, offset=192).reshape(7, 4)
        assert rows[0][:3].tolist() == [160.0, 88.0, 64.0]
        assert rows[1][0] == fogvolume.NEAR and rows[1][2] == 160.0
        assert rows[2][0] == pytest.approx(0.04)
        assert rows[3][:3] == pytest.approx([1.0, 0.9, 0.8])
        assert rows[5][3] == 5.0
        counts = np.frombuffer(block, np.uint32, count=4, offset=192 + 7 * 16)
        assert counts[:2].tolist() == [1, 1]
        origins = np.frombuffer(block, np.uint32, count=fogvolume.MAX_FOG_LIGHTS, offset=192 + 7 * 16 + 16)
        assert origins[0] == 0 and (origins[1:] == fogvolume.NO_ORIGIN).all()
        light = np.frombuffer(block, np.float32, count=24, offset=192 + 7 * 16 + 16 + fogvolume.MAX_FOG_LIGHTS * 4)
        assert light[0] == 1.0

    def test_the_apply_block_is_the_size_the_shader_declares(self):
        assert len(fogvolume.apply_block(plan(), (1920, 1080))) == fogvolume.APPLY_BYTES


class TestTheMediumAFogNodeGives:

    def test_a_visibility_range_gives_an_extinction_that_leaves_two_percent(self):
        medium = Fog(visibilityRange=100.0).volumetricMedium(np.identity(4))
        assert medium.extinction == pytest.approx(EXTINCTION_AT_RANGE / 100.0)
        assert math.exp(-medium.extinction * 100.0) == pytest.approx(0.0183, abs=1e-3)

    def test_an_extinction_of_its_own_is_taken_as_it_is(self):
        medium = Fog(visibilityRange=100.0, extinction=0.01, anisotropy=0.7, ambientIntensity=0.3).volumetricMedium(np.identity(4))
        assert (medium.extinction, medium.anisotropy, medium.ambient) == pytest.approx((0.01, 0.7, 0.3))

    def test_a_node_with_neither_has_no_medium(self):
        assert Fog().volumetricMedium(np.identity(4)) is None

    def test_a_transform_above_the_node_scales_its_range_and_its_extinction(self):
        scale = np.identity(4)
        scale[0, 0] = scale[1, 1] = scale[2, 2] = 2.0
        assert Fog(visibilityRange=50.0).volumetricMedium(scale).extinction == pytest.approx(EXTINCTION_AT_RANGE / 100.0)
        assert Fog(extinction=0.04).volumetricMedium(scale).extinction == pytest.approx(0.02)

    def test_the_base_height_is_a_height_in_the_world(self):
        lifted = np.identity(4)
        lifted[3, 1] = 10.0
        assert Fog(extinction=0.01, baseHeight=2.0).volumetricMedium(lifted).base_height == pytest.approx(12.0)

    def test_the_anisotropy_is_held_inside_the_range_the_phase_function_allows(self):
        assert Fog(extinction=0.01, anisotropy=5.0).volumetricMedium(np.identity(4)).anisotropy < 1.0


@pytest.mark.parametrize('encoding', ['xml', 'classic', 'json'])
def test_the_medium_travels_through_an_x3d_document(encoding):
    from vrml import x3d as vrml_x3d  # noqa: PLC0415 kept with its use
    from vrml.x3d.scene import X3DScene  # noqa: PLC0415 kept with its use

    fog = Fog(visibilityRange=80.0, color=(0.9, 0.8, 0.6), extinction=0.03, anisotropy=0.7, ambientIntensity=0.25,
              heightFalloff=0.2, baseHeight=3.0)
    text = vrml_x3d.dumps(X3DScene(children=[fog]), encoding=encoding)
    read = vrml_x3d.loads(text, prototypes={'Fog': Fog})
    assert not [problem for problem in read.problems if problem.severity == 'error']
    found = read.children[0]
    assert isinstance(found, Fog)
    assert (found.extinction, found.anisotropy, found.ambientIntensity, found.heightFalloff, found.baseHeight) == pytest.approx(
        (0.03, 0.7, 0.25, 0.2, 3.0))
    assert found.visibilityRange == pytest.approx(80.0)


def test_the_params_block_turns_a_depth_buffer_value_into_a_depth_along_the_view():
    near, far = 0.3, 500.0
    perspective = np.zeros((4, 4))
    perspective[0][0] = perspective[1][1] = 1.7
    perspective[2][2] = -(far + near) / (far - near)
    perspective[2][3] = -1.0
    perspective[3][2] = -2.0 * far * near / (far - near)
    block = fogvolume.params_block(plan(drawn=perspective), None, 0, (0.005, 10000.0), 1.0)
    reach = np.frombuffer(block, np.float32, count=4, offset=192 + 6 * 16)
    for depth in (near, 2.0, 40.0, far):
        ndc = -perspective[2][2] - perspective[3][2] / -depth
        assert reach[2] / (ndc + reach[3]) == pytest.approx(depth, rel=1e-4)


class TestTheHaloLights:

    @staticmethod
    def split(records, casting=0, rays=True, limit=fogvolume.HALO_LIGHTS):
        found = fogvolume.fog_lights(lamp_rows(*records), headlight=False, casting=casting)
        return fogvolume.halo_split(found, casting, rays, limit), found

    def test_point_and_spot_lights_that_nothing_shadows_are_integrated_along_the_view_rays(self):
        sun = webgpuscene.LightRecord(kind=1)
        lamp = webgpuscene.LightRecord(kind=2, intensity=70.0)
        spot = webgpuscene.LightRecord(kind=3, intensity=70.0)
        split, _found = self.split([sun, lamp, spot])
        assert [int(kind) for kind in split.rows[:, webgpulights.KIND]] == [1]
        assert [int(kind) for kind in split.halos[:, webgpulights.KIND]] == [2, 3]

    def test_a_light_whose_visibility_is_traced_stays_in_the_grid_and_the_bits_follow_the_rows(self):
        records = [webgpuscene.LightRecord(kind=2, intensity=1.0 + index) for index in range(5)]
        split, found = self.split(records, casting=0b00110)
        assert found.traced == 0b00110
        assert split.origins == (1, 2) and split.traced == 0b11
        assert len(split.halos) == 3

    def test_without_rays_a_lamp_that_casts_keeps_its_shadow_map_in_the_grid(self):
        records = [webgpuscene.LightRecord(kind=2, intensity=1.0 + index) for index in range(4)]
        split, _found = self.split(records, casting=0b0101, rays=False)
        assert split.origins == (0, 2) and len(split.halos) == 2

    def test_a_sampled_light_keeps_its_shadow(self):
        split, _found = self.split([webgpuscene.LightRecord(kind=2, sampled=True)], rays=False)
        assert len(split.rows) == 1 and len(split.halos) == 0

    def test_no_more_halos_than_a_block_holds_and_the_rest_stay_in_the_grid(self):
        split, _found = self.split([webgpuscene.LightRecord(kind=2, intensity=1.0 + index) for index in range(14)])
        assert len(split.halos) == fogvolume.HALO_LIGHTS and len(split.rows) == 14 - fogvolume.HALO_LIGHTS

    @pytest.mark.parametrize('limit, halos', [(0, 0), (3, 3), (-1, 0), (99, fogvolume.HALO_LIGHTS)])
    def test_a_limit_on_the_halo_lights_leaves_the_rest_in_the_grid(self, limit, halos):
        split, found = self.split([webgpuscene.LightRecord(kind=2, intensity=1.0 + index) for index in range(14)], limit=limit)
        assert len(split.halos) == halos and len(split.rows) == len(found.rows) - halos

    def test_the_apply_block_carries_the_halo_lights(self):
        split, _found = self.split([webgpuscene.LightRecord(kind=2, intensity=70.0)])
        block = fogvolume.apply_block(plan(lights=split), (1920, 1080))
        halo = np.frombuffer(block, np.float32, count=4, offset=fogvolume.APPLY_BYTES - 96 * fogvolume.HALO_LIGHTS - 16)
        assert halo[0] == 1.0 and halo[1] == pytest.approx(0.02) and halo[2] == pytest.approx(0.4)
        row = np.frombuffer(block, np.float32, count=24, offset=fogvolume.APPLY_BYTES - 96 * fogvolume.HALO_LIGHTS)
        assert row[0] == 2.0 and row[1] == 70.0
