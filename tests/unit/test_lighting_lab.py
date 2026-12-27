"""oglc-lighting-lab: the hall of polished marble and metal the lighting page shows off.

:class:`LightingLab` is the demo without a window: the scene and what each key does.
"""
from pathlib import Path

import pytest

from OpenGLContext.bin import lighting_lab
from OpenGLContext.bin.lighting_lab import MODES, RADII, SCALES, SPHERES, LightingLab
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.scenegraph import basenodes
from tests.helpers.tomlreader import tomllib


def test_the_scene_holds_the_hall_a_polished_floor_and_the_spheres():
    lab = LightingLab()
    spheres = [node for node in lab.children if isinstance(node, basenodes.Transform)
               and any(isinstance(getattr(child, 'geometry', None), basenodes.Sphere) for child in node.children)]
    assert len(spheres) == len(SPHERES)
    assert len(lab.children) > 20


def test_t_steps_through_the_temporal_modes_and_back_to_off():
    definition, lab = ContextDefinition(), LightingLab()
    seen = [lab.press('t', definition) for _ in MODES]
    assert [definition.quality.temporalAA, seen[-1]] == ['off', 'temporal anti-aliasing: off']
    assert seen[0] == 'temporal anti-aliasing: taa'


def test_o_and_r_switch_occlusion_and_reflections():
    definition, lab = ContextDefinition(), LightingLab()
    assert lab.press('o', definition) == 'ambient occlusion: screen'
    assert lab.press('o', definition) == 'ambient occlusion: off'
    assert lab.press('r', definition) == 'screen-space reflections on'
    assert definition.reflections.method == 'screen'


def test_the_radius_keys_halve_and_double_within_the_range():
    definition, lab = ContextDefinition(), LightingLab()
    for _ in range(8):
        lab.press('[', definition)
    assert definition.occlusion.radius == RADII[0]
    for _ in range(8):
        lab.press(']', definition)
    assert definition.occlusion.radius == RADII[1]


def test_m_steps_through_the_render_scales():
    definition, lab = ContextDefinition(), LightingLab()
    seen = []
    for _ in SCALES:
        lab.press('m', definition)
        seen.append(definition.quality.renderScale)
    assert seen == [SCALES[1], SCALES[2], SCALES[0]]


def test_a_key_the_lab_does_not_use_says_nothing():
    assert LightingLab().press('q', ContextDefinition()) == ''


def test_the_help_names_every_key():
    assert all(key in LightingLab.help() for key in LightingLab.KEYS)


def test_the_command_is_installed():
    project = tomllib.loads((Path(__file__).resolve().parents[2] / 'pyproject.toml').read_text(encoding='utf-8'))
    assert project['project']['scripts']['oglc-lighting-lab'] == 'OpenGLContext.bin.lighting_lab:main'


def test_the_command_line_sets_the_starting_options():
    options = lighting_lab.arguments(['--taa', 'taa', '--ao', '--ssr', '--render-scale', '0.5'])
    assert (options.taa, options.ao, options.ssr, options.render_scale) == ('taa', True, True, 0.5)
    assert lighting_lab.arguments([]).api is None


def test_help_prints_usage_and_opens_no_window(capsys):
    with pytest.raises(SystemExit):
        lighting_lab.main(['--help'])
    assert 'keys:' in capsys.readouterr().out


def test_the_lab_draws_with_every_option_on():
    from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: PLC0415 GL
    with scene_context(LightingLab().children, size=(160, 90), reflections={'method': 'screen'}, occlusion={'method': 'screen'}, quality={'temporalAA': 'taa'}) as context:
        for _ in range(4):
            image = drawn_image(context)
    assert image.max() > 60
