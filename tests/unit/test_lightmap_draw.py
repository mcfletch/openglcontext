"""A directional lightmap on a brick wall, drawn by the PBR pass of GL and the device pass of Vulkan."""
import numpy as np
import pytest

from OpenGLContext import renderoptions
from OpenGLContext.render import api as render_api
from OpenGLContext.testing.scenes import drawn_image, scene_context
from OpenGLContext.scenegraph.lightgrid import LightGrid
from tests.unit.lightmap_scenes import DARK, brick_wall, directional_lightmap, irradiance_lightmap

AMBIENT = (0.05, 0.05, 0.05)
FACING = (0.0, 0.0, 1.0)
GRAZING = (1.0, 0.0, 0.15)
WARM = (1.5, 1.1, 0.7)


@pytest.fixture(autouse=True, params=['gl', 'vulkan'])
def drawing_api(request, monkeypatch):
    if request.param != 'gl' and render_api.for_api(request.param).unfit_as_default():
        pytest.skip(render_api.for_api(request.param).unfit_as_default())
    monkeypatch.setenv('OPENGLCONTEXT_API', request.param)
    renderoptions.reset_env_cache()
    yield request.param
    renderoptions.reset_env_cache()


def wall(lightmap, turn=0):
    with scene_context(brick_wall(lightmap, turn), size=(96, 96), environment=DARK) as context:
        context.OnDraw(force=1)
        return drawn_image(context).astype('d')


def test_the_wall_is_lit_by_the_light_the_lightmap_holds():
    lit = wall(directional_lightmap(AMBIENT, FACING, WARM))
    dark = wall(directional_lightmap(AMBIENT, FACING, (0.0, 0.0, 0.0)))
    assert lit[40:56, 40:56].mean() > dark[40:56, 40:56].mean() + 30


def test_a_light_facing_the_wall_lights_it_more_than_one_at_a_graze():
    facing = wall(directional_lightmap(AMBIENT, FACING, WARM))
    grazing = wall(directional_lightmap(AMBIENT, GRAZING, WARM))
    assert facing[30:66, 30:66].mean() > 2.0 * grazing[30:66, 30:66].mean()


def test_the_directional_light_keeps_its_colour():
    image = wall(directional_lightmap((0.0, 0.0, 0.0), FACING, (3.0, 1.0, 0.2)))
    red, green, blue = (image[40:56, 40:56, channel].mean() for channel in range(3))
    assert red > green > blue


def test_turning_the_normal_map_changes_a_directional_lightmaps_result_and_not_an_irradiance_one():
    """The directional light is cut by the normal the map gives each point; irradiance alone is not."""
    light = (0.05, 0.05, 0.05)
    directional = [wall(directional_lightmap(light, (0.6, 0.0, 0.8), WARM), turn) for turn in (0, 1)]
    flat = [wall(irradiance_lightmap((0.9, 0.9, 0.9)), turn) for turn in (0, 1)]
    changed = np.abs(directional[0] - directional[1])[20:76, 20:76].mean()
    unchanged = np.abs(flat[0] - flat[1])[20:76, 20:76].mean()
    assert changed > 4.0
    assert unchanged < 0.5


def test_the_intensity_scales_the_baked_light():
    base = wall(directional_lightmap(AMBIENT, FACING, WARM))[30:66, 30:66].mean()
    doubled = wall(directional_lightmap(AMBIENT, FACING, WARM, intensity=0.5))[30:66, 30:66].mean()
    assert doubled < 0.8 * base
    assert doubled > 0.3 * base


@pytest.mark.parametrize('value', [0, 1])
def test_uv_set_names_the_coordinates_the_lightmap_is_addressed_by(value):
    lit = wall(directional_lightmap(AMBIENT, FACING, WARM, uvSet=value))
    assert lit[30:66, 30:66].mean() > 40


def wall_in(lightmap, environment, extra=()):
    with scene_context(list(brick_wall(lightmap)) + list(extra), size=(96, 96), environment=environment) as context:
        context.OnDraw(force=1)
        return drawn_image(context).astype('d')[24:72, 24:72]


SKY = {'OPENGLCONTEXT_IBL': 'analytic'}


def test_a_directional_lightmap_takes_the_place_of_the_environments_diffuse_light():
    """The bake holds the sky's light too; adding the sky again would light the wall twice."""
    directional = [wall_in(directional_lightmap(AMBIENT, FACING, WARM), env).mean() for env in (DARK, SKY)]
    irradiance = [wall_in(irradiance_lightmap((0.3, 0.3, 0.3)), env).mean() for env in (DARK, SKY)]
    assert abs(directional[1] - directional[0]) < 0.08 * directional[0]
    assert irradiance[1] > irradiance[0] + 15


def test_a_light_grid_does_not_light_a_surface_that_has_a_lightmap():
    grid = LightGrid(origin=(-2.0, -2.0, -2.0), spacing=(4.0, 4.0, 4.0), counts=[2, 2, 2],
                     ambient=[(2.0, 2.0, 2.0)] * 8, directional=[(0.0, 0.0, 0.0)] * 8,
                     direction=[(0.0, 1.0, 0.0)] * 8)
    without = wall_in(directional_lightmap(AMBIENT, FACING, WARM), DARK)
    with_grid = wall_in(directional_lightmap(AMBIENT, FACING, WARM), DARK, [grid])
    assert np.abs(with_grid - without).mean() < 0.5
