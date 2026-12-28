""":data:`OpenGLContext.renderoptions.OPTIONS`: every rendering option's field, variable, default and graphics APIs."""
import ast
import operator
import re
from pathlib import Path
from typing import Any

import pytest
from vrml import protofunctions

import OpenGLContext
from OpenGLContext import rendersettings, renderoptions
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.passes import fogvolume, ibl, lightchoice, quality, shading, tonemapping, uploadbudget, zoneprobes
from OpenGLContext.passes.device import lighttiles, rayshadows
from OpenGLContext.testing.paths import tests_root

OPTIONS = renderoptions.OPTIONS
PACKAGE = Path(OpenGLContext.__file__).parent
PAGE = tests_root(__file__).parent / 'docs' / 'environment.rst'

#: The fields of a definition that are no rendering option: what the window and its context are made with, settings
#: nodes, and the overlay's diagnostics.
NOT_OPTIONS = {
    'size', 'title', 'windowsystem', 'profileFile', 'sizeInPixels', 'navigation', 'doubleBuffer', 'depthBuffer',
    'accumulationBuffer', 'stencilBuffer', 'rgb', 'alpha', 'multisampleBuffer', 'stereo', 'debugBBox', 'debugSelection',
    'debug', 'pickAsync', 'profile', 'api', 'apiFallback', 'webgpuAdapter', 'version', 'audio', 'physics', 'externalURL', 'DEF',
}

#: A value each kind of variable may be given that is not the default of any option of the kind.
SPELLINGS = {'flag': None, 'unless': '1', 'number': '0.75', 'integer': '3', 'text': 'none'}


@pytest.fixture(autouse=True)
def _nothing_set(monkeypatch):
    for option in OPTIONS.values():
        if option.variable:
            monkeypatch.delenv(option.variable, raising=False)
    renderoptions.reset_env_cache()
    yield
    renderoptions.reset_env_cache()


def _field(definition: Any, name: str) -> Any:
    """The field ``name`` of a definition, or of one of its settings nodes for ``group.field``."""
    return operator.attrgetter(name)(definition)


def _plain(value: Any) -> Any:
    if hasattr(value, 'tolist'):
        value = value.tolist()
    return list(value) if isinstance(value, (list, tuple)) else value


def test_every_rendering_field_is_in_the_table():
    fields = {declared.name for declared in protofunctions.getFields(ContextDefinition) if not declared.name.startswith(' ')}
    for group, node in rendersettings.GROUPS.items():
        fields.remove(group)
        fields |= {'%s.%s' % (group, declared.name) for declared in protofunctions.getFields(node)
                   if not declared.name.startswith(' ') and declared.name not in ('DEF', 'externalURL')}
    assert fields - NOT_OPTIONS == set(OPTIONS)


@pytest.mark.parametrize('name', sorted(OPTIONS))
def test_the_field_has_the_table_s_default(name):
    default = OPTIONS[name].default
    if callable(default):
        default = default(renderoptions.PLAIN)
    assert _plain(_field(ContextDefinition(), name)) == _plain(default)
    assert _plain(renderoptions.option_default(name)) == _plain(default)


@pytest.mark.parametrize('name', sorted(n for n, o in OPTIONS.items() if o.variable and o.kind != 'choice'))
def test_the_readers_and_the_field_answer_the_variable(monkeypatch, name):
    option = OPTIONS[name]
    spelling = SPELLINGS[option.kind]
    if spelling is None:
        spelling = '0' if option_default_is_on(name) else '1'
    monkeypatch.setenv(option.variable, spelling)
    renderoptions.reset_env_cache()
    reader = {'flag': renderoptions.option_flag, 'unless': renderoptions.option_flag, 'number': renderoptions.option_number,
              'integer': renderoptions.option_integer, 'text': renderoptions.option_choice}[option.kind]
    found = reader(None, name)
    assert found == _plain(_field(ContextDefinition(), name))
    assert found == reader(ContextDefinition(), name)
    if option.bounds is None and option.kind in ('number', 'integer'):
        assert found == float(spelling)
    elif option.kind == 'flag':
        assert found == (spelling == '1')
    elif option.kind == 'unless':
        assert found is False


def option_default_is_on(name: str) -> bool:
    default = OPTIONS[name].default
    return bool(default(renderoptions.PLAIN) if callable(default) else default)


def test_an_assigned_field_outranks_the_variable(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_SHADOW_DISTANCE', '50')
    assert renderoptions.option_number(ContextDefinition(), 'shadowDistance') == 50.0
    assert renderoptions.option_number(ContextDefinition(shadowDistance=7), 'shadowDistance') == 7.0


@pytest.mark.parametrize('name', ['bloom', 'shadowCascades', 'quality.shadingRate', 'quality.levelDetail'])
def test_an_option_the_device_pass_reads_each_frame_is_read_once(monkeypatch, name):
    """The OpenGL passes read these variables at each asking; the device pass once."""
    option = renderoptions.OPTIONS[name]
    assert option.variable is not None
    first, second = {'flag': ('1', '0'), 'integer': ('2', '3'), 'number': ('0.5', '0.25'), 'choice': ('2x2', '1x1')}[option.kind]
    device = renderoptions.Drawing(device=True)
    renderoptions.reset_env_cache()
    monkeypatch.setenv(option.variable, first)
    read = renderoptions._answer(None, name, device)  # noqa: SLF001 one reader for every kind
    monkeypatch.setenv(option.variable, second)
    assert renderoptions._answer(None, name, device) == read  # noqa: SLF001 one reader for every kind
    assert renderoptions._answer(None, name, renderoptions.PLAIN) != read  # noqa: SLF001 one reader for every kind
    renderoptions.reset_env_cache()


def test_defaults_that_depend_on_the_frame():
    device, traced = renderoptions.Drawing(device=True), renderoptions.Drawing(device=True, traced=True)
    assert renderoptions.option_choice(None, 'drawing.depthPrepass') == 'default'
    assert renderoptions.option_choice(None, 'drawing.depthPrepass', device) == 'default'
    assert renderoptions.option_number(None, 'reflectionAtlas', device) == 0.5
    assert renderoptions.option_number(None, 'reflectionAtlas', traced) == 0.25


@pytest.mark.parametrize('name, value', [
    ('maximumLights', lightchoice.MAX_SHADED_LIGHTS), ('iblStudioFill', ibl.STUDIO_FILL),
    ('fog.haloLights', fogvolume.HALO_LIGHTS), ('fog.range', fogvolume.DEFAULT_RANGE),
    ('fog.grid', (fogvolume.DEFAULT_COLUMNS, fogvolume.DEFAULT_ROWS, fogvolume.DEFAULT_SLICES)),
    ('zoneCaptureFaces', zoneprobes.FACES_PER_FRAME), ('lights.sampleFrom', lighttiles.SELECT_FROM),
    ('shadowing.maskLights', rayshadows.MASK_LIGHTS), ('drawing.uploadMilliseconds', uploadbudget.DEFAULT_MILLISECONDS),
])
def test_the_table_agrees_with_the_constant_of_the_module(name, value):
    assert _plain(OPTIONS[name].default) == _plain(value)


def test_the_spellings_are_those_of_the_modules():
    assert dict(OPTIONS['shading'].synonyms) == shading.SYNONYMS
    assert dict(OPTIONS['multiview'].synonyms) == renderoptions.SYNONYMS['multiview']
    assert OPTIONS['shading'].choices() == shading.CHOICES
    assert OPTIONS['primitiveQuality'].choices() == quality.CHOICES
    assert OPTIONS['toneMapping'].choices() == tonemapping.TONE_MAPPING_CHOICES


@pytest.mark.parametrize('name', sorted(OPTIONS))
def test_every_option_names_the_apis_that_act_on_it(name):
    apis = OPTIONS[name].apis
    assert apis and set(apis) <= set(renderoptions.EVERY_API)


def _reads() -> list[tuple[str, str, str]]:
    """(file, function, option name) of every call of ``renderoptions`` or a quality pacer naming an option"""
    found = []
    for path in PACKAGE.rglob('*.py'):
        if path.name == 'renderoptions.py':
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and len(node.args) > 1:
                named = node.args[1]
                if (isinstance(named, ast.Constant) and named.value in OPTIONS
                        and ast.unparse(node.func.value) in ('renderoptions', 'self._quality')):
                    found.append((path.relative_to(PACKAGE).as_posix(), ast.unparse(node.func), str(named.value)))
    return found


def test_no_reader_states_a_default_of_its_own():
    stated = [read for read in _reads() if read[1] in ('renderoptions.flag', 'renderoptions.choice', 'renderoptions.number',
                                                        'renderoptions.sequence')]
    assert not stated


def test_an_option_the_device_pass_reads_names_a_device_api():
    read = {name for path, _, name in _reads() if path.startswith('passes/device/')}
    assert read
    assert not {name for name in read if not set(OPTIONS[name].apis) & set(renderoptions.DEVICE_APIS)}


@pytest.mark.skipif(not PAGE.is_file(), reason='docs/ not in this checkout')
def test_the_environment_reference_names_each_variable():
    documented = set(re.findall(r'OPENGLCONTEXT_[A-Z_0-9]+', PAGE.read_text(encoding='utf-8')))
    assert {option.variable for option in OPTIONS.values() if option.variable} <= documented
