"""The camera exposure a baked scene is shown at: metered from its lightmaps, carried in the glTF scene's extras (no GL)."""
from types import SimpleNamespace

import numpy as np
import pytest

from OpenGLContext.loaders import gltf
from OpenGLContext.passes import lightmapcapture
from tests.helpers.lightmap_scenes import glb_with_scene_extras


def baked(*levels):
    """Stand-ins for the shapes of a bake, each holding the light of ``levels`` on its texels."""
    return [SimpleNamespace(irradiance=np.asarray(level, dtype=float)) for level in levels]


def test_a_scene_is_exposed_to_put_the_average_light_on_an_average_surface_at_the_key():
    exposure = lightmapcapture.metered_exposure(baked([0.2] * 50, [0.2] * 10))
    assert exposure * lightmapcapture.AVERAGE_ALBEDO * 0.2 == pytest.approx(lightmapcapture.METERING_KEY)


def test_a_scene_lit_half_as_much_is_exposed_twice_as_much():
    bright = lightmapcapture.metered_exposure(baked([0.4] * 20))
    dim = lightmapcapture.metered_exposure(baked([0.2] * 20))
    assert dim == pytest.approx(2.0 * bright)


def test_the_average_is_of_the_logarithm_so_a_sunlit_patch_does_not_darken_the_whole_scene():
    shade = lightmapcapture.metered_exposure(baked([0.05] * 90))
    with_sun = lightmapcapture.metered_exposure(baked([0.05] * 90, [1.2] * 10))
    assert with_sun < shade
    assert with_sun > 0.5 * shade


def test_texels_that_hold_no_light_are_left_out_of_the_average():
    assert lightmapcapture.metered_exposure(baked([0.0] * 100, [0.2] * 10)) == pytest.approx(
        lightmapcapture.metered_exposure(baked([0.2] * 10)))


def test_a_scene_with_no_light_is_exposed_at_1():
    assert lightmapcapture.metered_exposure([]) == 1.0
    assert lightmapcapture.metered_exposure(baked([0.0] * 10)) == 1.0


def test_exposures_stay_within_the_range():
    low, high = lightmapcapture.EXPOSURE_RANGE
    assert lightmapcapture.metered_exposure(baked([1e-5] * 10)) == high
    assert lightmapcapture.metered_exposure(baked([1e9] * 10)) == low


def test_the_loader_reads_the_exposure_of_the_scene():
    assert gltf.load_gltf(glb_with_scene_extras({'OGLC_exposure': 3.5})).baked_exposure == 3.5


@pytest.mark.parametrize('extras', [{}, {'OGLC_exposure': 0}, {'OGLC_exposure': -2.0}, {'OGLC_exposure': 'bright'},
                                    {'OGLC_exposure': None}, {'OGLC_exposure': float('inf')}])
def test_a_scene_that_gives_no_usable_exposure_has_none(extras):
    assert gltf.load_gltf(glb_with_scene_extras(extras)).baked_exposure is None


def test_a_scene_that_says_it_carries_its_own_light_has_no_headlight():
    from OpenGLContext.move import navigationinfo
    from OpenGLContext.scenegraph.basenodes import NavigationInfo
    group = gltf.load_gltf(glb_with_scene_extras({'OGLC_headlight': False})).group
    found = [child for child in group.children if isinstance(child, NavigationInfo)]
    assert len(found) == 1
    assert not navigationinfo.headlight(found[0], 0)


@pytest.mark.parametrize('extras', [{}, {'OGLC_headlight': True}, {'OGLC_headlight': 0}, {'OGLC_headlight': 'no'}])
def test_a_scene_that_does_not_say_so_is_left_with_the_default_headlight(extras):
    from OpenGLContext.scenegraph.basenodes import NavigationInfo
    group = gltf.load_gltf(glb_with_scene_extras(extras)).group
    assert not [child for child in group.children if isinstance(child, NavigationInfo)]
