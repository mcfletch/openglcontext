"""oglc-fog-demo: the hall at dusk in a haze, whose shafts the volumetric fog of an ``api='vulkan'`` context draws.

:class:`FogHall` is the demo without a window: the scene and what each key does.
"""
from pathlib import Path

import numpy as np
import pytest

from OpenGLContext.bin import fog_demo
from OpenGLContext.bin.fog_demo import ANISOTROPIES, DENSITIES, SPOTS, FogHall
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.fog import Fog
from tests.helpers.tomlreader import tomllib


def test_the_scene_holds_the_hall_a_fog_a_sun_and_the_spots():
    hall = FogHall()
    kinds = [type(node) for node in hall.children]
    assert kinds.count(Fog) == 1 and hall.children[kinds.index(Fog)] is hall.fog
    assert hall.sun in hall.children
    assert sum(isinstance(node, basenodes.SpotLight) for node in hall.children) == len(SPOTS)
    assert sum(isinstance(node, basenodes.Viewpoint) for node in hall.children) == 2
    assert len(hall.children) > 20


def test_the_haze_is_a_medium_with_an_extinction_of_its_own():
    medium = FogHall().fog.volumetricMedium(np.identity(4))
    assert 0.0 < medium.extinction < 0.2


def test_f_switches_the_fog():
    definition, hall = ContextDefinition(), FogHall()
    assert hall.press('f', definition) == 'volumetric fog on'
    assert definition.volumetricFog is True
    assert hall.press('f', definition) == 'volumetric fog off'


def test_the_density_keys_halve_and_double_within_the_range():
    definition, hall = ContextDefinition(), FogHall()
    for _ in range(8):
        hall.press('[', definition)
    assert definition.volumetricFogDensity == DENSITIES[0]
    for _ in range(8):
        hall.press(']', definition)
    assert definition.volumetricFogDensity == DENSITIES[1]


def test_a_steps_through_the_anisotropies_and_round():
    hall = FogHall()
    seen = []
    for _ in ANISOTROPIES:
        hall.press('a', ContextDefinition())
        seen.append(hall.fog.anisotropy)
    assert seen == pytest.approx([ANISOTROPIES[2], ANISOTROPIES[0], ANISOTROPIES[1]])


def test_s_and_l_switch_the_sun_and_the_lamps():
    definition, hall = ContextDefinition(), FogHall()
    sun, lamps = float(hall.sun.intensity), [float(lamp.intensity) for lamp in hall.lamps]
    assert hall.press('s', definition) == 'sun off' and hall.sun.intensity == 0.0
    assert hall.press('s', definition) == 'sun on' and hall.sun.intensity == sun
    assert hall.press('l', definition) == 'lamps off' and all(lamp.intensity == 0.0 for lamp in hall.lamps)
    assert hall.press('l', definition) == 'lamps on' and [float(lamp.intensity) for lamp in hall.lamps] == lamps


def test_a_key_the_demo_does_not_use_says_nothing():
    assert FogHall().press('q', ContextDefinition()) == ''


def test_the_help_names_every_key():
    assert all(key in FogHall.help() for key in FogHall.KEYS)


def test_the_command_is_installed():
    project = tomllib.loads((Path(__file__).resolve().parents[2] / 'pyproject.toml').read_text(encoding='utf-8'))
    assert project['project']['scripts']['oglc-fog-demo'] == 'OpenGLContext.bin.fog_demo:main'


def test_the_command_line_sets_the_starting_options():
    options = fog_demo.arguments(['--no-fog', '--density', '2', '--ray-shadows', '--taa', 'taau', '--render-scale', '0.5'])
    assert (options.no_fog, options.density, options.ray_shadows, options.taa, options.render_scale) == (True, 2.0, True, 'taau', 0.5)
    assert fog_demo.arguments([]).api is None


def test_help_prints_usage_and_opens_no_window(capsys):
    with pytest.raises(SystemExit):
        fog_demo.main(['--help'])
    assert 'keys:' in capsys.readouterr().out


def test_the_hall_draws_on_vulkan_with_the_fog_on():
    from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: PLC0415 GL
    from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: PLC0415 GL
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    with scene_context(FogHall().children, size=(96, 54), api='vulkan', software=True, volumetricFog=True, bloom=True,
                       iblIntensity=0.12) as context:
        for _ in range(4):
            image = drawn_image(context)
    assert image.max() > 60
