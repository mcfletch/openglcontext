"""Reading a definition's rendering option changes nothing a render pass is told."""
from operator import attrgetter
from typing import Any

import pytest
from vrml import protofunctions

from OpenGLContext import renderoptions
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.ui.session import SettingsSession, copy_node

#: What a settings screen offers: fields of the definition, and ``group.field`` for those of a settings node it holds.
OFFERED = ContextDefinition.RENDERING_FIELDS + ContextDefinition.INTERFACE_FIELDS


def _answers(definition: ContextDefinition) -> dict[str, Any]:
    """What ``renderoptions`` is told of every field a settings screen offers"""
    found = {}
    for name in OFFERED:
        value = renderoptions._value(definition, name)
        found[name] = value.tolist() if hasattr(value, 'tolist') else value
    return found


@pytest.mark.parametrize('name', OFFERED)
def test_reading_a_field_stores_nothing(name):
    definition = ContextDefinition()
    attrgetter(name)(definition)
    assert renderoptions._value(definition, name) is None
    assert not renderoptions.was_set(definition, name, 'OPENGLCONTEXT_UNSET_IN_THIS_TEST')


def test_copying_a_definition_changes_no_answer():
    definition = ContextDefinition()
    unset = _answers(definition)
    clone = copy_node(definition)
    for declared in protofunctions.getFields(definition):
        if not declared.name.startswith(' '):
            getattr(definition, declared.name, None)
            getattr(clone, declared.name, None)
    assert _answers(definition) == unset
    assert _answers(clone) == unset


def test_a_settings_screen_changes_no_answer_of_the_live_definition():
    definition = ContextDefinition()
    unset = _answers(definition)
    with SettingsSession(definition) as session:
        for name in OFFERED:
            attrgetter(name)(session.draft)
        assert not session.dirty
        session.commit()
    assert _answers(definition) == unset


def test_what_was_assigned_is_copied_the_default_included():
    definition = ContextDefinition(shadows=True, reflectionAtlas=0.5)
    clone = copy_node(definition)
    assert renderoptions._value(clone, 'shadows') is True
    assert renderoptions._value(clone, 'reflectionAtlas') == 0.5


def test_an_assigned_field_of_a_settings_node_is_copied():
    definition = ContextDefinition()
    definition.gi.rays = 3
    clone = copy_node(definition)
    assert renderoptions._value(clone, 'gi.rays') == 3
    assert renderoptions._value(clone, 'gi.range') is None
