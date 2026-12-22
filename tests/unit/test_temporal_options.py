"""The options of the temporal and screen-space lighting pipeline (plans/TEMPORAL-AND-SCREEN-SPACE-LIGHTING.md).

Every one is off by default, so a frame with the definition untouched draws as it did before the
options existed.
"""
import pytest

from OpenGLContext import contextdefinition, renderoptions

FIELDS = {
    'temporalAA': ('OPENGLCONTEXT_TAA', 'off'),
    'renderScale': ('OPENGLCONTEXT_RENDER_SCALE', 1.0),
    'dynamicResolution': ('OPENGLCONTEXT_DYNAMIC_RESOLUTION', False),
    'textureLodBias': ('OPENGLCONTEXT_TEXTURE_LOD_BIAS', 0.0),
    'ambientOcclusion': ('OPENGLCONTEXT_AO', 'off'),
    'ambientOcclusionRadius': ('OPENGLCONTEXT_AO_RADIUS', 0.6),
    'screenSpaceReflections': ('OPENGLCONTEXT_SSR', False),
    'screenSpaceGI': ('OPENGLCONTEXT_SSGI', False),
    'ssrMaxRoughness': ('OPENGLCONTEXT_SSR_MAX_ROUGHNESS', 0.6),
    'qualityLadder': ('OPENGLCONTEXT_QUALITY_LADDER', False),
    'litShadingRate': ('OPENGLCONTEXT_LIT_SHADING_RATE', '1x1'),
    'vertexLighting': ('OPENGLCONTEXT_VERTEX_LIGHTING', 'off'),
    'shadowReads': ('OPENGLCONTEXT_SHADOW_READS', 'auto'),
}


@pytest.fixture
def definition():
    renderoptions.reset_env_cache()
    return contextdefinition.ContextDefinition()


@pytest.mark.parametrize('name', sorted(FIELDS))
def test_every_option_is_off_or_neutral_by_default(definition, name):
    assert getattr(definition, name) == FIELDS[name][1]


@pytest.mark.parametrize('name', sorted(FIELDS))
def test_every_option_has_an_environment_default_the_clean_environment_drops(name):
    assert FIELDS[name][0] in renderoptions.ENVIRONMENT


@pytest.mark.parametrize('name', sorted(FIELDS))
def test_a_settings_screen_offers_every_option(name):
    assert name in contextdefinition.ContextDefinition.RENDERING_FIELDS
    assert name in contextdefinition.ContextDefinition.UI_HINTS


def test_the_environment_sets_the_default(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_TAA', 'taau')
    monkeypatch.setenv('OPENGLCONTEXT_RENDER_SCALE', '0.5')
    monkeypatch.setenv('OPENGLCONTEXT_DYNAMIC_RESOLUTION', 'yes')
    monkeypatch.setenv('OPENGLCONTEXT_AO', 'gtao')
    monkeypatch.setenv('OPENGLCONTEXT_SSR', 'yes')
    monkeypatch.setenv('OPENGLCONTEXT_TEXTURE_LOD_BIAS', '-0.5')
    monkeypatch.setenv('OPENGLCONTEXT_SSR_MAX_ROUGHNESS', '0.3')
    renderoptions.reset_env_cache()
    definition = contextdefinition.ContextDefinition()
    assert definition.temporalAA == 'taau'
    assert definition.renderScale == 0.5
    assert definition.dynamicResolution is True
    assert definition.ambientOcclusion == 'gtao'
    assert definition.screenSpaceReflections is True
    assert definition.textureLodBias == -0.5
    assert definition.ssrMaxRoughness == 0.3


def test_a_value_the_option_does_not_accept_is_reported_and_the_default_stands(monkeypatch, caplog):
    monkeypatch.setenv('OPENGLCONTEXT_TAA', 'fsr')
    renderoptions.reset_env_cache()
    with caplog.at_level('WARNING'):
        definition = contextdefinition.ContextDefinition()
        assert definition.temporalAA == 'off'
    assert 'OPENGLCONTEXT_TAA' in caplog.text


def test_the_scale_is_one_of_the_per_axis_fractions_a_resolve_can_take(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_RENDER_SCALE', '0.1')
    renderoptions.reset_env_cache()
    assert contextdefinition.ContextDefinition().renderScale == 0.25
    monkeypatch.setenv('OPENGLCONTEXT_RENDER_SCALE', '3')
    renderoptions.reset_env_cache()
    assert contextdefinition.ContextDefinition().renderScale == 1.0


def test_the_choices_a_settings_screen_cycles():
    hints = contextdefinition.ContextDefinition.UI_HINTS
    assert hints['temporalAA']['options'] == ('off', 'taa', 'taau')
    assert hints['ambientOcclusion']['options'] == ('off', 'gtao')
    assert len(hints['temporalAA']['optionLabels']) == 3
