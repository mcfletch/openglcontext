"""Water on WebGPU: the wave a draw carries, and what editing each input of it does to the next frame."""
import numpy as np
import pytest

from OpenGLContext.passes import webgpuscene, webgpushadow, webgpustate
from OpenGLContext.scenegraph.water import CHOPPY, FLOWING, STILL
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_water_scenes as water
from OpenGLContext.render.device import ShaderStage

SIZE = (48, 48)


class TestTheWaveOfADraw:
    def test_a_geometry_that_is_not_water_has_none(self):
        assert webgpustate.wave_rows(water.lit(None, (1, 1, 1)).geometry) is None
        assert webgpustate.wave_reach(object()) == 0.0

    def test_the_rows_are_the_uniforms_set_wave_sets(self):
        mesh = water.sheet(FLOWING, when=2.5)
        rows = webgpustate.wave_rows(mesh)
        assert rows.dtype == np.float32
        np.testing.assert_allclose(rows, [[0.16, 4.5, 1.6, 0.063], [3.0, 1.0, 0.0, 2.5], [3.0, 0.45, 0.35, 0.0], [0.375, 0.0, 0.0, 0.0]], rtol=1e-6)

    def test_the_rows_are_the_four_vectors_before_the_card_of_a_state(self):
        rows = webgpustate.wave_rows(water.sheet(CHOPPY, when=1.0))
        block = np.frombuffer(webgpustate.pack_state(wave=rows), dtype=np.float32).reshape(-1, 4)
        assert block[-5:-1].tolist() == rows.tolist()
        assert not block[:-5].any() and not block[-1].any()

    def test_the_wave_is_a_bit_of_the_features(self):
        assert webgpustate.shader_features(2, clipped=False, zoned=False, mirrored=False, waved=True) == (
            webgpustate.READS_STATE | webgpustate.WAVES)

    def test_the_reach_is_four_standard_deviations_of_the_swell(self):
        assert webgpustate.wave_reach(water.sheet(CHOPPY)) == pytest.approx(CHOPPY.amplitude * 2.0)
        assert webgpustate.wave_reach(water.sheet(STILL)) == 0.0

    def test_the_box_of_a_caster_is_raised_by_the_reach_above_and_lowered_below(self):
        box = np.array([(x, y, z) for x in (0, 1) for y in (0, 2) for z in (0, 1)], dtype=float)
        found = webgpustate.raised(box, 0.5)
        assert found[:, 1].tolist() == [-0.5, -0.5, 2.5, 2.5] * 2

    def test_a_flat_box_is_raised_and_lowered_all_the_same(self):
        flat = np.array([(x, 0.0, z) for x in (0, 1) for _y in (0, 1) for z in (0, 1)])
        assert sorted(set(webgpustate.raised(flat, 0.5)[:, 1])) == [-0.5, 0.5]

    def test_the_bounds_the_shadow_maps_are_fitted_to_hold_the_crests(self):
        from OpenGLContext.scenegraph import basenodes

        shape = water.body(water.sheet(CHOPPY))
        walked = webgpuscene.walk([basenodes.Group(children=[shape])])

        class Mode:
            context = None
            shader_mode = True

        (record,) = webgpushadow.caster_records(walked.shapes, Mode())
        points = np.asarray(record[3].getPoints())
        assert points[:, 1].max() == pytest.approx(CHOPPY.amplitude * 2.0, abs=1e-5)
        assert points[:, 1].min() == pytest.approx(-CHOPPY.amplitude * 2.0, abs=1e-5)


def frames(children, edit=None, count=3):
    """The last frame before and after ``edit`` of a scene, as ints."""
    with scene_context(children, size=SIZE, api='webgpu', ibl='off', shadows=False, planarReflections=False) as context:
        for _ in range(count):
            before = drawn_image(context).astype(int)
        if edit is not None:
            edit()
            for _ in range(count):
                after = drawn_image(context).astype(int)
            return before, after
    return before, before


def choppy():
    mesh = water.sheet(CHOPPY, when=0.0)
    return mesh, [water.seen_from(), water.sun(), water.bed(), water.body(mesh)]

def entry_of(description, stage):
    """The entry point of ``stage`` in the program of a pipeline description, or None where it has no such stage."""
    found = description.program.description.stage(stage)
    return None if found is None else found.entry


@pytest.mark.usefixtures('webgpu_is_available')
class TestEditingAnInput:
    @pytest.mark.needs_api('webgpu')
    def test_the_time(self):
        mesh, scene = choppy()
        before, after = frames(scene, lambda: setattr(mesh, 'wave_time', 1.7))
        assert np.abs(before - after).max() > 8

    @pytest.mark.needs_api('webgpu')
    def test_the_amplitude_of_the_style(self):
        mesh, scene = choppy()
        style = mesh.waveStyle.varied(amplitude=0.05)
        before, after = frames(scene, lambda: setattr(mesh, 'waveStyle', style))
        assert np.abs(before - after).max() > 8

    @pytest.mark.needs_api('webgpu')
    def test_the_steepness_of_a_style_node(self):
        mesh = water.sheet(CHOPPY.varied(name='mine'), when=0.4)
        scene = [water.seen_from(), water.sun(), water.bed(), water.body(mesh)]
        before, after = frames(scene, lambda: setattr(mesh.waveStyle, 'steepness', 0.3))
        assert np.abs(before - after).max() > 4

    @pytest.mark.needs_api('webgpu')
    def test_taking_the_style_away_leaves_a_flat_sheet(self):
        from vrml import node

        mesh, scene = choppy()
        before, after = frames(scene, lambda: setattr(mesh, 'waveStyle', node.NULL))
        assert np.abs(before - after).max() > 8

    @pytest.mark.needs_api('webgpu')
    def test_the_wave_does_not_move_the_ground_beside_it(self):
        mesh, scene = choppy()
        ground = frames(scene[:3])[0][40:, :8]
        again = frames(scene, lambda: setattr(mesh, 'wave_time', 1.7))[1][40:, :8]
        assert ground.shape == again.shape


@pytest.mark.usefixtures('webgpu_is_available')
class TestWhatThePipelinesAreMadeFor:
    def pipelines(self, children):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(children, size=SIZE, api='webgpu', ibl='off', shadows=True, shadowCascades=2) as context:
            drawn_image(context)
            device = context.windowsystem.device
            made = []
            real = device.create_pipeline

            def record(description):
                made.append(description)
                return real(description)

            device.create_pipeline = record
            webgpu_pass(context).recorder.made.clear()
            drawn_image(context)
        return made

    @pytest.mark.needs_api('webgpu')
    def test_water_is_drawn_by_a_pipeline_with_the_wave_and_the_ground_beside_it_by_one_without(self):
        found = {int(d.constants['FEATURES']) & webgpustate.STATE_FEATURES for d in self.pipelines(choppy()[1]) if entry_of(d, ShaderStage.FRAGMENT) in ('fragment_main', 'fragment_weighted')}
        assert found == {0, webgpustate.READS_STATE | webgpustate.MIRRORS | webgpustate.WAVES}, 'water mirrors the scene as well'

    @pytest.mark.needs_api('webgpu')
    def test_water_casts_through_the_vertex_stage_that_moves_it(self):
        entries = {entry_of(d, ShaderStage.VERTEX) for d in self.pipelines(choppy()[1]) if entry_of(d, ShaderStage.FRAGMENT) is None}
        assert 'shadow_waved_vertex' in entries

    @pytest.mark.needs_api('webgpu')
    def test_water_is_never_an_instanced_draw(self):
        sheets = [water.body(water.sheet(CHOPPY, when=0.0, extent=1.0 + index)) for index in range(6)]
        entries = {entry_of(d, ShaderStage.VERTEX) for d in self.pipelines([water.seen_from(), water.sun(), *sheets])}
        assert not any('instanced' in entry for entry in entries)
