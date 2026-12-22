"""The code that reads a lightmap is in the lit programs of the draws that have one."""
import numpy as np

from OpenGLContext.passes import pbrpass
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.lightmap_scenes import DARK, brick_wall, directional_lightmap, irradiance_lightmap


def _wall(lightmap, **settings):
    with scene_context(brick_wall(lightmap), size=(96, 96), environment=DARK, **settings) as context:
        context.OnDraw(force=1)
        return drawn_image(context).astype(int)


class TestTheLightmapIsAPart:
    def test_a_program_without_the_part_reads_no_baked_light(self):
        program = pbrpass.PBRShaderProgram()
        program.texture_budget = 16
        assert '#define USE_LIGHTMAP 0' in program._lit_parts(frozenset()).defines
        assert '#define USE_LIGHTMAP 1' in program._lit_parts(frozenset({'lightmap'})).defines

    def test_a_program_for_a_whole_scene_holds_it_whatever_the_list_names(self):
        assert pbrpass.PBRShaderProgram._with_scene_parts(frozenset({'clearcoat'})) == {'clearcoat', 'alpha-test', 'lightmap'}
        assert pbrpass.PBRShaderProgram._with_scene_parts(None) is None


class TestAWallIsLitByItsLightmapWhicheverProgramDrawsIt:
    def test_the_program_of_its_parts_draws_what_the_program_of_every_part_does(self):
        light = (0.6, 0.5, 0.4)
        automatic = _wall(irradiance_lightmap(light), shaderFeatures='auto')
        everything = _wall(irradiance_lightmap(light), shaderFeatures='all')
        assert np.array_equal(automatic, everything)

    def test_the_lightmap_is_in_the_picture(self):
        lit = _wall(irradiance_lightmap((0.6, 0.5, 0.4)), shaderFeatures='auto')
        dark = _wall(irradiance_lightmap((0.0, 0.0, 0.0)), shaderFeatures='auto')
        assert lit[30:66, 30:66].mean() > dark[30:66, 30:66].mean() + 10

    def test_a_directional_lightmap_is_drawn_by_the_program_of_its_parts_too(self):
        light = directional_lightmap((0.05, 0.05, 0.05), (0.0, 0.0, 1.0), (1.5, 1.1, 0.7))
        automatic = _wall(light, shaderFeatures='auto')
        everything = _wall(directional_lightmap((0.05, 0.05, 0.05), (0.0, 0.0, 1.0), (1.5, 1.1, 0.7)), shaderFeatures='all')
        assert np.array_equal(automatic, everything)
