"""The probeGrid option: on by default, pinned by OPENGLCONTEXT_PROBE_GRID, offered by the settings screen."""
import pytest

from OpenGLContext import contextdefinition, renderoptions


@pytest.fixture
def definition():
    renderoptions.reset_env_cache()
    return contextdefinition.ContextDefinition()


def test_the_grid_is_on_by_default(definition):
    assert definition.gi.probeGrid is True


def test_the_variable_is_in_the_environment_a_clean_capture_drops():
    assert 'OPENGLCONTEXT_PROBE_GRID' in renderoptions.ENVIRONMENT


def test_the_environment_turns_it_off(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_PROBE_GRID', 'no')
    renderoptions.reset_env_cache()
    assert contextdefinition.ContextDefinition().gi.probeGrid is False


def test_a_settings_screen_offers_it():
    assert 'gi.probeGrid' in contextdefinition.ContextDefinition.RENDERING_FIELDS
    assert 'gi.probeGrid' in contextdefinition.ContextDefinition.UI_HINTS
