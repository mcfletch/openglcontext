"""``docs/adding-a-graphics-api.rst`` is held to the code it describes.

The page carries a complete graphics API, ``oglc_blank``, as code blocks with a ``:name:``.  The
blocks are extracted and run here against the registry: the module is installed in a temporary
directory, its entry points are declared from the page's own ``pyproject.toml`` block, a context
of ``api='blank'`` is made and drawn, and the page's conformance fixture is run with ``pytest``.
The protocols, members and classes the page names are checked to exist, and the component table
of ``docs/renderapi.rst`` is checked against the files and symbols it names.
"""
import importlib
import inspect
import os
import re
import subprocess
import sys
from importlib import metadata

import pytest

from OpenGLContext import plugins
from OpenGLContext.context import Context
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.render import api as render_api
from OpenGLContext.render.backend import Backend
from OpenGLContext.testing import conformance
from OpenGLContext.testing.paths import tests_root
from OpenGLContext.windowsystem import registered as registered_window_systems
from tests.helpers.tomlreader import tomllib

ROOT = tests_root(__file__).parent
PACKAGE = ROOT / 'OpenGLContext'
DOCS = ROOT / 'docs'
PAGE = DOCS / 'adding-a-graphics-api.rst'

pytestmark = pytest.mark.skipif(not PAGE.is_file(), reason='docs/ not in this checkout')


def code_blocks(text):
    """The ``.. code-block::`` directives that carry a ``:name:``, as ``{name: (language, source)}``."""
    found = {}
    lines = text.split('\n')
    index = 0
    while index < len(lines):
        opening = re.match(r'\.\. code-block:: (\w+)\s*$', lines[index])
        if opening is None:
            index += 1
            continue
        name = None
        index += 1
        while index < len(lines) and lines[index].startswith('   :'):
            option = re.match(r'   :name: (\S+)', lines[index])
            if option:
                name = option.group(1)
            index += 1
        body = []
        while index < len(lines) and (not lines[index].strip() or lines[index].startswith('   ')):
            body.append(lines[index][3:] if lines[index].strip() else '')
            index += 1
        if name:
            found[name] = (opening.group(1), '\n'.join(body).strip('\n') + '\n')
    return found


BLOCKS = code_blocks(PAGE.read_text(encoding='utf-8')) if PAGE.is_file() else {}


def block(name):
    return BLOCKS[name][1]


@pytest.fixture
def isolated_registries(monkeypatch):
    """The render API and window system registries as they are, put back when the test ends."""
    monkeypatch.delenv('OPENGLCONTEXT_BACKEND', raising=False)
    monkeypatch.setattr(plugins, '_DISCOVERED', set())
    monkeypatch.setattr(plugins.RenderAPI, 'registry', list(plugins.RenderAPI.registry))
    monkeypatch.setattr(plugins.WindowSystem, 'registry', list(plugins.WindowSystem.registry))
    monkeypatch.setattr(render_api, '_BACKENDS', {})
    yield
    sys.modules.pop('oglc_blank', None)


@pytest.fixture
def blank_module(tmp_path, isolated_registries, monkeypatch):
    """The page's module as an importable ``oglc_blank``."""
    (tmp_path / 'oglc_blank.py').write_text(block('worked-example-module'), encoding='utf-8')
    monkeypatch.syspath_prepend(str(tmp_path))
    return tmp_path


@pytest.fixture
def installed(blank_module, monkeypatch):
    """``oglc_blank`` installed: the entry points the page's ``pyproject.toml`` block declares are in the metadata."""
    declared = tomllib.loads(block('worked-example-entry-points'))['project']['entry-points']

    def entry_points(group):
        return [metadata.EntryPoint(name, value, group) for name, value in declared.get(group, {}).items()]

    monkeypatch.setattr(plugins, '_entryPoints', entry_points)


class TestTheWorkedExample:
    def test_the_blocks_the_test_runs_are_on_the_page(self):
        assert {'worked-example-module', 'worked-example-entry-points', 'worked-example-use',
                'worked-example-registration', 'worked-example-conformance'} <= set(BLOCKS)

    def test_the_entry_points_register_the_api_and_import_nothing(self, installed):
        assert 'blank' in render_api.names()
        assert 'blank' in registered_window_systems()
        assert plugins.RenderAPI.by_name('blank').import_path == 'oglc_blank.BlankBackend'
        assert 'oglc_blank' not in sys.modules

    def test_the_backend_is_made_once_on_the_first_ask(self, installed):
        backend = render_api.for_api('blank')
        assert type(backend).__name__ == 'BlankBackend'
        assert render_api.for_api('BLANK') is backend
        assert backend.api == 'blank'

    def test_the_page_runs_a_context_that_draws_a_frame(self, installed):
        namespace = {}
        exec(compile(block('worked-example-use'), 'worked-example-use', 'exec'), namespace)  # noqa: S102 the page's own code
        context = namespace['context']
        assert namespace['frames'] == 1
        assert context.contextDefinition.api == 'blank'
        assert context.windowsystem.name == 'blank'
        assert context.contextDefinition.profile == 'core'
        assert not context.windowsystem.isOpen()

    def test_a_context_made_without_the_entry_point_names_its_window_system(self, installed):
        context = Context(definition=ContextDefinition(api='blank', windowsystem='blank', size=(16, 16)))
        try:
            assert context.backend is render_api.for_api('blank')
            with pytest.raises(Exception, match='blank'):
                context.capabilities  # noqa: B018 the property raises
        finally:
            context.releaseWindow()

    def test_a_window_system_that_does_not_list_the_api_is_refused(self, installed):
        pytest.importorskip('OpenGL.EGL', reason='PyOpenGL has no EGL library to bind to on this platform', exc_type=ImportError)
        from OpenGLContext.windowsystem import WindowSystemUnavailable

        with pytest.raises(WindowSystemUnavailable, match="'blank'"):
            Context(definition=ContextDefinition(api='blank', windowsystem='egl', size=(16, 16)))

    def test_the_registration_block_carries_the_keywords_an_entry_point_cannot(self, blank_module):
        exec(compile(block('worked-example-registration'), 'worked-example-registration', 'exec'), {})  # noqa: S102 the page's own code
        registration = render_api.registration('blank')
        assert registration.install == 'pip install openglcontext-blank'
        assert registration.windowsystem == 'blank'
        assert registration.compatibility is False
        context = Context(definition=ContextDefinition(api='blank', size=(16, 16)))
        try:
            assert context.windowsystem.name == 'blank'
        finally:
            context.releaseWindow()

    def test_a_backend_that_will_not_import_says_what_to_install(self, blank_module):
        plugins.RenderAPI('blank', 'oglc_blank_missing.BlankBackend', install='pip install openglcontext-blank')
        with pytest.raises(render_api.DeviceUnavailable, match='pip install openglcontext-blank'):
            render_api.for_api('blank')


class TestTheConformanceFixtureOnThePage:
    def test_pytest_runs_the_page_fixture_against_the_registered_api(self, blank_module, tmp_path):
        run = tmp_path / 'run'
        run.mkdir()
        (run / 'conftest.py').write_text(block('worked-example-registration'), encoding='utf-8')
        (run / 'test_blank_conformance.py').write_text(block('worked-example-conformance'), encoding='utf-8')
        environment = dict(os.environ)
        environment['PYTHONPATH'] = os.pathsep.join([str(ROOT), str(blank_module), environment.get('PYTHONPATH', '')])
        result = subprocess.run(
            [sys.executable, '-m', 'pytest', '-p', 'no:cacheprovider', '-q', '-rs', str(run)],
            cwd=run, env=environment, capture_output=True, text=True, timeout=120)
        assert result.returncode == 0, result.stdout + result.stderr
        assert ' failed' not in result.stdout and ' error' not in result.stdout
        passed = re.search(r'(\d+) passed', result.stdout)
        assert passed and int(passed.group(1)) >= 3, result.stdout
        assert 'driven through a device' in result.stdout, 'the call-driven cases skip with their reason'


class TestWhatThePageNames:
    ROLE = re.compile(r':(?:class|func|mod|data|meth):`~?(OpenGLContext(?:\.\w+)+)`')

    @staticmethod
    def resolve(dotted):
        parts = dotted.split('.')
        for length in range(len(parts), 0, -1):
            try:
                found = importlib.import_module('.'.join(parts[:length]))
            except ImportError:
                continue
            for attribute in parts[length:]:
                found = getattr(found, attribute)
            return found
        raise ImportError(dotted)

    @pytest.mark.parametrize('page', ['adding-a-graphics-api', 'rendering-apis', 'renderapi'])
    def test_every_role_names_something_that_exists(self, page):
        text = (DOCS / ('%s.rst' % page)).read_text(encoding='utf-8')
        broken = []
        for dotted in sorted(set(self.ROLE.findall(text))):
            try:
                self.resolve(dotted)
            except (ImportError, AttributeError) as error:
                broken.append('%s (%s)' % (dotted, error))
        assert not broken, broken

    def test_every_protocol_of_the_guide_is_in_the_render_package(self):
        text = PAGE.read_text(encoding='utf-8')
        named = set(re.findall(r':class:`~OpenGLContext\.render\.(\w+)\.(\w+)`', text))
        protocols = {'backend': {'Backend', 'GLFamilyBackend', 'Activation'}, 'resources': {'ResourceBackend'},
                     'programs': {'ProgramBackend'}, 'draws': {'DrawBackend'}, 'targets': {'TargetBackend'},
                     'state': {'StateCache'}, 'depthprobe': {'DepthProbe'}, 'device': {'Device'},
                     'capabilities': {'DriverReport', 'RenderCapabilities'}}
        for module, names in protocols.items():
            for name in names:
                assert (module, name) in named, '%s.%s is not linked on the page' % (module, name)
        for module, name in named:
            assert hasattr(importlib.import_module('OpenGLContext.render.%s' % module), name), (module, name)

    def test_every_member_of_the_backend_protocol_is_in_the_page_table(self):
        text = PAGE.read_text(encoding='utf-8')
        members = set(protocol_names(Backend)) | set(inspect.get_annotations(Backend))
        missing = sorted(name for name in members if '``%s' % name not in text)
        assert not missing, 'Backend members absent from the table: %s' % (missing,)

    def test_every_conformance_class_is_on_the_page(self):
        text = PAGE.read_text(encoding='utf-8')
        missing = sorted(cls.__name__ for cls in conformance.CONFORMANCE if '``%s``' % cls.__name__ not in text)
        assert not missing, missing

    def test_every_argument_family_backend_takes_is_on_the_page(self):
        from OpenGLContext.backends.common.family import FamilyBackend

        text = PAGE.read_text(encoding='utf-8')
        parameters = [name for name in inspect.signature(FamilyBackend.__init__).parameters if name != 'self']
        missing = [name for name in parameters if '``%s``' % name not in text]
        assert not missing, 'FamilyBackend arguments absent from the page: %s' % (missing,)

    def test_every_registration_keyword_is_on_the_page(self):
        text = PAGE.read_text(encoding='utf-8')
        keywords = [name for name, value in vars(plugins.RenderAPI).items()
                    if name in ('install', 'compatibility', 'windowsystem', 'windowsystems')]
        assert sorted(keywords) == ['compatibility', 'install', 'windowsystem', 'windowsystems']
        assert all('``%s``' % name in text for name in keywords)

    def test_every_new_page_is_indexed(self):
        for page in ('index', 'documentation', 'structure'):
            assert 'adding-a-graphics-api' in (DOCS / ('%s.rst' % page)).read_text(encoding='utf-8'), page


def protocol_names(protocol):
    return [name for name, member in vars(protocol).items() if not name.startswith('_') and inspect.isfunction(member)]


class TestTheComponentTable:
    """The table of ``docs/renderapi.rst`` that says which module of each backend implements which protocol."""

    TEXT = (DOCS / 'renderapi.rst').read_text(encoding='utf-8') if (DOCS / 'renderapi.rst').is_file() else ''

    def rows(self):
        section = self.TEXT.split('.. _renderapi-components:')[1].split('.. mermaid::')[0]
        rows = re.split(r'\n   \* - ', section)[2:]
        parsed = []
        for row in rows:
            cells = re.split(r'\n     (?:- |  )', '- ' + row)
            parsed.append(cells)
        return parsed

    def symbols(self):
        found = set()
        for path in PACKAGE.rglob('*.py'):
            text = path.read_text(encoding='utf-8')
            for first, second in re.findall(r'^\s*(?:class|def)\s+(\w+)|^(\w+)\s*(?::[^=\n]+)?=', text, re.M):
                found.add(first or second)
        return found

    def test_every_file_the_table_names_exists(self):
        """A path with a package in front is under ``OpenGLContext/``; a bare one is in the column's backend package."""
        backends = {1: 'gl', 2: 'gles', 3: 'webgpu', 4: 'common'}
        broken = []
        for cells in self.rows():
            for column, backend in backends.items():
                if column >= len(cells):
                    continue
                for token in re.findall(r'``([\w/*]+(?:\.py|/))``', cells[column]):
                    candidates = [PACKAGE / token, PACKAGE / 'backends' / backend / token]
                    if not any(path.exists() for path in candidates):
                        broken.append('%s in column %d' % (token, column))
        assert not broken, broken

    def test_every_class_and_function_the_table_names_exists(self):
        symbols = self.symbols()
        names = set(render_api.names()) | set(registered_window_systems())
        broken = []
        for cells in self.rows():
            for cell in cells[1:]:
                for token in re.findall(r'``([A-Za-z_][\w.]*)(?:\(\))?``', cell):
                    if token.endswith('.py') or token in ('none', 'absent') or token in names:
                        continue
                    if token.split('.')[-1] not in symbols:
                        broken.append(token)
        assert not broken, broken
