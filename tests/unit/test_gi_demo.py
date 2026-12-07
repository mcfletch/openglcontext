"""oglc-gi-demo: the neon-lit alley the traced global illumination page shows off.

:class:`GIDemo` is the demo without a window: the scene and what each key does.
"""
from pathlib import Path

import numpy as np
import pytest

from OpenGLContext.bin import gi_demo
from OpenGLContext.bin.gi_alley import NEON, Alley
from OpenGLContext.bin.gi_demo import INTENSITIES, SCALES, GIDemo
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from tests.helpers.tomlreader import tomllib


def materials(node):
    """Every PhysicalMaterial under ``node``."""
    found = []
    stack = [node]
    while stack:
        each = stack.pop()
        stack.extend(getattr(each, 'children', None) or [])
        look = getattr(each, 'appearance', None)
        if look is not None and isinstance(getattr(look, 'material', None), PhysicalMaterial):
            found.append(look.material)
    return found


def test_the_alley_has_a_glowing_surface_of_each_neon_colour_and_no_lamp():
    alley = Alley()
    glowing = [m for child in alley.children for m in materials(child) if max(m.emissiveColor) * m.emissiveStrength > 1.0]
    assert len(glowing) >= len(NEON)
    lamps = [child for child in alley.children if isinstance(child, (basenodes.PointLight, basenodes.SpotLight))]
    assert lamps == []


def test_the_alley_is_made_of_textured_materials():
    alley = Alley()
    textured = [m for child in alley.children for m in materials(child) if m.baseTexture is not None]
    assert len(textured) > 30


def test_g_switches_the_traced_and_the_screen_space_light_together():
    definition, demo = ContextDefinition(), GIDemo()
    assert demo.press('g', definition) == 'traced global illumination on'
    assert definition.rayTracedGI and definition.screenSpaceGI
    assert demo.press('g', definition) == 'traced global illumination off'
    assert not definition.rayTracedGI and not definition.screenSpaceGI


def test_the_demo_opens_with_its_glowing_surfaces_as_lamps_and_e_switches_them():
    from types import SimpleNamespace  # noqa: PLC0415 kept with its use
    fields = GIDemo.definition_fields(SimpleNamespace(no_reflections=False, no_gi=False, no_lamps=False, taa='taau', render_scale=0.667))
    assert fields['emissiveLights'] is True
    assert GIDemo.definition_fields(SimpleNamespace(no_reflections=False, no_gi=False, no_lamps=True, taa='taau', render_scale=0.667))['emissiveLights'] is False
    definition, demo = ContextDefinition(), GIDemo()
    definition.emissiveLights = True
    assert demo.press('e', definition) == 'emissive lamps off'
    assert demo.press('e', definition) == 'emissive lamps on'


def test_r_and_b_switch_reflections_and_bloom():
    definition, demo = ContextDefinition(), GIDemo()
    assert demo.press('r', definition) == 'traced reflections on'
    assert demo.press('b', definition) == 'bloom on'
    assert demo.press('b', definition) == 'bloom off'


def test_the_intensity_keys_halve_and_double_within_the_range():
    definition, demo = ContextDefinition(), GIDemo()
    for _ in range(8):
        demo.press('[', definition)
    assert definition.rayTracedGIIntensity == INTENSITIES[0]
    for _ in range(8):
        demo.press(']', definition)
    assert definition.rayTracedGIIntensity == INTENSITIES[1]


def test_m_steps_through_the_render_scales():
    definition, demo = ContextDefinition(), GIDemo()
    seen = []
    for _ in SCALES:
        demo.press('m', definition)
        seen.append(definition.renderScale)
    assert seen == [SCALES[1], SCALES[2], SCALES[0]]


def test_a_key_the_demo_does_not_use_says_nothing():
    assert GIDemo().press('q', ContextDefinition()) == ''


def test_the_help_names_every_key():
    assert all(key in GIDemo.help() for key in GIDemo.KEYS)


def test_the_command_is_installed():
    project = tomllib.loads((Path(__file__).resolve().parents[2] / 'pyproject.toml').read_text(encoding='utf-8'))
    assert project['project']['scripts']['oglc-gi-demo'] == 'OpenGLContext.bin.gi_demo:main'


def test_the_command_line_sets_the_starting_options():
    options = gi_demo.arguments(['--taa', 'taa', '--no-gi', '--no-reflections', '--render-scale', '0.5'])
    fields = GIDemo.definition_fields(options)
    assert (fields['temporalAA'], fields['rayTracedGI'], fields['rayTracedReflections'], fields['renderScale']) == ('taa', False, False, 0.5)
    assert gi_demo.arguments([]).api == 'vulkan'
    assert GIDemo.definition_fields(gi_demo.arguments([]))['rayTracedGI'] is True


def test_help_prints_usage_and_opens_no_window(capsys):
    with pytest.raises(SystemExit):
        gi_demo.main(['--help'])
    assert 'keys:' in capsys.readouterr().out


def test_the_alley_takes_the_colour_of_its_neon_when_it_is_drawn():
    from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: PLC0415 GL
    from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: PLC0415 GL
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    pictures = {}
    for name, traced in (('off', False), ('on', True)):
        with scene_context(Alley().children, size=(192, 108), api='vulkan', software=True, rayTracedShadows=True,
                           rayTracedGI=traced, ibl='off') as context:
            if not context.windowsystem.device.ray_queries:
                pytest.skip('no ray queries')
            for _ in range(16):
                pictures[name] = drawn_image(context).astype(float)
    wall = (slice(10, 50), slice(130, 190))
    assert not np.allclose(pictures['off'][wall], pictures['on'][wall], atol=2.0)
    lit = pictures['on'][wall].mean(axis=(0, 1))
    # The wall is lit by a pink strip and a cyan one, so its colour is a mix of the two that goes from one to the other as the light gathers
    # over the frames: it is the neon's and not a grey when its strongest channel is well above its weakest.
    assert lit.max() > 1.3 * lit.min(), lit
