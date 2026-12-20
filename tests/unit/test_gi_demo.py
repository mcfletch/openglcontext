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


#: The right wall of the alley above its plinth, in the pixels of a 192 x 108 picture.
RIGHT_WALL = (slice(10, 50), slice(130, 190))


def linear_wall(picture):
    """The mean linear light of the right wall in an sRGB ``picture``."""
    scaled = picture[RIGHT_WALL].mean(axis=(0, 1)) / 255.0
    return np.where(scaled <= 0.04045, scaled / 12.92, ((scaled + 0.055) / 1.055) ** 2.4)


def drawn_alley(traced, monkeypatch, swapped=False):
    """The picture of the alley once its context wants no more frames, with the bounce light ``traced`` or not and the colours of the magenta and cyan strips ``swapped`` or not."""
    from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: PLC0415 GL
    from OpenGLContext.testing.scenes import scene_context, settled_image  # noqa: PLC0415 GL
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    with monkeypatch.context() as patch:
        if swapped:
            magenta, cyan = NEON['magenta'], NEON['cyan']
            patch.setitem(NEON, 'magenta', cyan)
            patch.setitem(NEON, 'cyan', magenta)
        alley = Alley()
    with scene_context(alley.children, size=(192, 108), api='vulkan', software=True, rayTracedShadows=True,
                       rayTracedGI=traced, ibl='off') as context:
        if not context.windowsystem.device.ray_queries:
            pytest.skip('no ray queries')
        return settled_image(context, limit=3000).astype(float)


#: Three alleys drawn on lavapipe, the two with traced bounce light for the BOUNCE_FRAMES their light takes to gather: about a minute on a
#: machine to itself, and several times that beside a parallel run's other workers.
@pytest.mark.timeout(900)
@pytest.mark.usefixtures('built_at_once')
def test_the_alley_takes_the_colour_of_its_neon_when_it_is_drawn(monkeypatch):
    """The strips glow into the alley, so the right wall is lit across it by the magenta strip of the left wall: red first, then blue, green least.

    The wall has no light but the bounce light, and the strip of its own that it carries is flush with it and lights it at a grazing angle only.
    With the colours of the two strips exchanged the same wall turns toward cyan.
    """
    unlit = linear_wall(drawn_alley(False, monkeypatch))
    magenta = linear_wall(drawn_alley(True, monkeypatch))
    cyan = linear_wall(drawn_alley(True, monkeypatch, swapped=True))
    assert unlit.max() < 0.004, unlit
    assert magenta[0] > magenta[2] > magenta[1], magenta
    assert magenta[0] / magenta[1] > 2.0, magenta
    assert magenta[0] / magenta[1] > 1.6 * (cyan[0] / cyan[1]), (magenta, cyan)
