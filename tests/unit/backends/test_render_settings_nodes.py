"""The settings nodes of the rendering options: in X3D and VRML97 worlds, a definition, a configuration file and the settings screen."""
import configparser

import pytest
from vrml.vrml97 import linearise

from OpenGLContext import renderoptions, rendersettings
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.loaders.loader import Loader
from OpenGLContext.rendersettings import FogSettings, ReflectionSettings, merged
from OpenGLContext.ui.session import SettingsSession

NAMES = sorted(node.PROTO for node in rendersettings.GROUPS.values())

#: A node of each kind holding a value of each kind of field.
BODY = '''
DEF shadows ShadowSettings { method "rays" maskLights 2 }
DEF lights LightSettings { emissive TRUE emissiveThreshold 0.5 }
DEF mirrors ReflectionSettings { method "screen" maxRoughness 0.25 }
DEF occlusion OcclusionSettings { method "screen" radius 2.0 }
DEF bounce GlobalIlluminationSettings { method "rays" intensity 2.0 }
DEF water WaterSettings { traced TRUE }
DEF fog FogSettings { enabled TRUE grid [ 32 18 24 ] }
DEF quality QualitySettings { temporalAA "taau" renderScale 0.5 }
DEF drawing DrawingSettings { depthPrepass "auto" }
'''
X3D = ('#X3D V4.1 utf8\nPROFILE Full\nCOMPONENT OpenGLContext:1\n' + BODY).encode('utf-8')
VRML = ('#VRML V2.0 utf8\n' + BODY).encode('utf-8')


def problems(scene):
    return [str(each) for each in getattr(scene, 'problems', ()) if each.severity != 'info']


def check(scene):
    assert [type(scene.getDEF(name)).__name__ for name in ('shadows', 'lights', 'mirrors', 'occlusion', 'bounce', 'water', 'fog',
                                                          'quality', 'drawing')] == [
        'ShadowSettings', 'LightSettings', 'ReflectionSettings', 'OcclusionSettings', 'GlobalIlluminationSettings', 'WaterSettings',
        'FogSettings', 'QualitySettings', 'DrawingSettings']
    assert (scene.getDEF('shadows').method, scene.getDEF('shadows').maskLights) == ('rays', 2)
    assert scene.getDEF('lights').emissive and scene.getDEF('lights').emissiveThreshold == pytest.approx(0.5)
    assert list(scene.getDEF('fog').grid) == [32, 18, 24]
    assert scene.getDEF('quality').renderScale == pytest.approx(0.5)
    # a field the world does not name is not assigned by reading it
    assert 'range' not in scene.getDEF('fog').__dict__


@pytest.mark.parametrize('encoding,name', [('classic', 'again.x3dv'), ('xml', 'again.x3d'), ('json', 'again.x3dj')])
def test_x3d_worlds_name_the_nodes_and_are_written_with_them(encoding, name):
    from vrml import x3d as documents
    scene = Loader.loads(X3D, 'settings.x3dv')
    assert problems(scene) == []
    check(scene)
    text = documents.dumps(scene, encoding=encoding)
    assert 'OpenGLContext' in text and all(each in text for each in NAMES)
    again = Loader.loads(text.encode('utf-8'), name)
    assert problems(again) == []
    check(again)


def test_a_vrml97_world_names_the_nodes_and_is_written_with_them():
    scene = Loader.loads(VRML, 'settings.wrl')
    check(scene)
    text = linearise.linearise(scene)
    assert all(each in text for each in NAMES)
    check(Loader.loads(text.encode('utf-8'), 'again.wrl'))


def test_a_definition_is_given_a_node_or_its_fields():
    definition = ContextDefinition(reflections=ReflectionSettings(method='screen'), fog={'enabled': True})
    assert renderoptions.option_choice(definition, 'reflections.method') == 'screen'
    assert renderoptions.was_set(definition, 'fog.enabled')
    assert not renderoptions.was_set(definition, 'fog.density')
    assert not renderoptions.was_set(definition, 'quality.temporalAA')


def test_a_group_takes_no_boolean():
    with pytest.raises(ValueError):
        ContextDefinition(fog=True)


def test_merged_joins_the_fields_of_a_group_and_the_later_wins():
    found = merged({'fog': {'enabled': True, 'range': 10.0}, 'bloom': True}, {'fog': {'range': 20.0}})
    assert found == {'fog': {'enabled': True, 'range': 20.0}, 'bloom': True}


def test_a_configuration_file_has_a_section_for_each_group():
    config = configparser.ConfigParser()
    config.read_string('[contextdefinition]\nbloom = true\n[contextdefinition.fog]\nenabled = true\ndensity = 2.0\n'
                       '[contextdefinition.reflections]\nmethod = screen\n')
    definition = ContextDefinition.fromConfig(config)
    assert definition.bloom and definition.fog.enabled and definition.fog.density == pytest.approx(2.0)
    assert definition.reflections.method == 'screen'


def test_a_change_to_a_group_is_reported_by_its_dotted_name():
    session = SettingsSession(ContextDefinition())
    session.draft.fog.enabled = True
    assert session.changed_fields() == {'fog.enabled'}


def test_a_node_is_its_own_outside_a_definition():
    assert FogSettings(density=3.0).density == pytest.approx(3.0)
