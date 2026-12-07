"""oglc-forecourt: the petrol forecourt the Vulkan lighting page shows off.

:class:`Forecourt` is the demo without a window: the scene and what each key does.
"""
from pathlib import Path

import pytest

from OpenGLContext.bin import forecourt
from OpenGLContext.bin.forecourt import BULBS, MODES, STRINGS, Forecourt
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.scenegraph import basenodes
from tests.helpers.tomlreader import tomllib


def lights_of(node):
    found = []
    if isinstance(node, (basenodes.PointLight, basenodes.SpotLight, basenodes.DirectionalLight)):
        found.append(node)
    for child in getattr(node, 'children', None) or ():
        found += lights_of(child)
    return found


def test_the_scene_has_a_hundred_and_twenty_bulbs_over_the_forecourt():
    fc = Forecourt()
    assert len(fc.bulbs) == BULBS * len(STRINGS) == 120
    assert all(isinstance(light, basenodes.PointLight) for light in fc.bulbs)
    assert len({tuple(light.color) for light in fc.bulbs}) == len(forecourt.BULB_COLOURS)


def test_the_scene_has_more_lights_than_a_frame_block_held():
    count = sum(len(lights_of(node)) for node in Forecourt().children)
    assert count == 120 + 4 + 1


def test_the_emissive_shapes_are_over_the_threshold_and_the_bulbs_under_it():
    material = forecourt._glow((1.0, 0.06, 0.04), 9.0)
    assert max(material.emissiveColor) * material.emissiveStrength >= forecourt.LIGHT_THRESHOLD
    assert max(forecourt.BULB_COLOURS[0]) * forecourt.BULB_GLOW < forecourt.LIGHT_THRESHOLD


def test_e_s_and_b_switch_the_options_and_the_bulbs():
    definition, fc = ContextDefinition(emissiveLights=False, rayTracedShadows=False), Forecourt()
    assert fc.press('e', definition) == 'emissive lights on'
    assert definition.emissiveLights is True
    assert fc.press('s', definition) == 'traced shadows on'
    assert fc.press('b', definition) == 'bulbs off: 0 lights'
    assert not any(light.on for light in fc.bulbs)
    assert fc.press('b', definition) == 'bulbs on: 120 lights'
    assert all(light.on for light in fc.bulbs)


def test_t_steps_through_the_temporal_modes():
    definition, fc = ContextDefinition(temporalAA='off'), Forecourt()
    seen = [fc.press('t', definition) for _ in MODES]
    assert seen[0] == 'temporal anti-aliasing: taa'
    assert definition.temporalAA == 'off'


def test_a_key_the_forecourt_does_not_use_says_nothing():
    assert Forecourt().press('q', ContextDefinition()) == ''


def test_the_help_names_every_key():
    assert all(key in Forecourt.help() for key in Forecourt.KEYS)


def test_the_command_is_installed():
    project = tomllib.loads((Path(__file__).resolve().parents[2] / 'pyproject.toml').read_text(encoding='utf-8'))
    assert project['project']['scripts']['oglc-forecourt'] == 'OpenGLContext.bin.forecourt:main'


def test_the_command_line_sets_the_starting_options():
    options = forecourt.arguments(['--taa', 'taau', '--no-emissive', '--no-rays', '--render-scale', '0.5'])
    fields = forecourt.definition_fields(options)
    assert (fields['temporalAA'], fields['emissiveLights'], fields['renderScale']) == ('taau', False, 0.5)
    assert 'rayTracedShadows' not in fields


def test_the_defaults_trace_shadows_reflections_and_occlusion_through_emissive_lights():
    fields = forecourt.definition_fields(forecourt.arguments([]))
    assert fields['emissiveLights'] and fields['rayTracedShadows'] and fields['rayTracedReflections'] and fields['rayTracedOcclusion']
    assert fields['api'] == 'vulkan'
    assert fields['emissiveLightThreshold'] == forecourt.LIGHT_THRESHOLD


def test_help_prints_usage_and_opens_no_window(capsys):
    with pytest.raises(SystemExit):
        forecourt.main(['--help'])
    assert 'keys:' in capsys.readouterr().out


def test_the_forecourt_draws_lit_by_its_neon_on_a_vulkan_device():
    pytest.importorskip('OpenGL.vk')
    from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: PLC0415 GL
    from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: PLC0415 GL
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    fields = forecourt.definition_fields(forecourt.arguments([]))
    fields.pop('api'), fields.pop('windowsystem', None)
    fields['temporalAA'] = 'off'
    with scene_context(Forecourt().children, size=(160, 90), api='vulkan', software=True, **fields) as context:
        for _ in range(4):
            image = drawn_image(context)
        assert not context.windowsystem.device.messages
    assert image.max() > 120
