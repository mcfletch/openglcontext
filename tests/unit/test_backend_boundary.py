"""Which parts of OpenGLContext may import a graphics API, held to by syntax tree.

Outside ``OpenGLContext/backends/`` a module may import ``OpenGL`` or ``wgpu`` only
if it is on the list in pyproject.toml (the ``per-file-ignores`` lines between the
``graphics-api imports`` markers, which ruff's banned-api rule reads).  The list is
what ``python tools/gl_surface.py --ruff`` prints, so a module that starts to import an
API, or one that stops, makes this test fail until the list says so.  Each backend
imports its own binding and ``backends/common`` only.  No graphics context is opened.
"""

import importlib.util
import tomllib
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[2]
PYPROJECT = PROJECT / 'pyproject.toml'
BEGIN = '# BEGIN graphics-api imports'
END = '# END graphics-api imports'


def load_tool():
    spec = importlib.util.spec_from_file_location('gl_surface', PROJECT / 'tools' / 'gl_surface.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope='module')
def surface():
    return load_tool()


def listed_modules():
    """The paths pyproject.toml allows to import an API."""
    text = PYPROJECT.read_text(encoding='utf-8')
    block = text.split(BEGIN, 1)[1].split(END, 1)[0]
    entries = tomllib.loads(block)
    assert all(value == ['TID251'] for value in entries.values())
    return sorted(entries)


def write(root, relative, source):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding='utf-8')


class TestTheList:
    def test_the_modules_that_import_an_api_are_the_modules_listed(self, surface):
        found = surface.api_importers()
        listed = listed_modules()
        assert [name for name in found if name not in listed] == [], (
            'these modules import OpenGL or wgpu outside backends/; move the calls into a backend, or '
            'regenerate the list with: python tools/gl_surface.py --ruff')
        assert [name for name in listed if name not in found] == [], (
            'these modules no longer import an API; regenerate the list with: python tools/gl_surface.py --ruff')

    def test_every_listed_path_is_a_module(self):
        assert [name for name in listed_modules() if not (PROJECT / name).is_file()] == []

    def test_no_backend_module_is_listed(self):
        assert [name for name in listed_modules() if name.startswith('OpenGLContext/backends/')] == []

    def test_ruff_bans_the_apis_by_module_name(self):
        config = tomllib.loads(PYPROJECT.read_text(encoding='utf-8'))
        banned = config['tool']['ruff']['lint']['flake8-tidy-imports']['banned-api']
        assert 'OpenGL' in banned and 'wgpu' in banned
        assert 'TID251' in config['tool']['ruff']['lint']['select']

    def test_a_module_off_the_list_that_imports_an_api_is_found(self, surface, tmp_path):
        write(tmp_path, 'scenegraph/new.py', 'from OpenGL import GL\n')
        write(tmp_path, 'scenegraph/plain.py', 'import numpy\n')
        write(tmp_path, 'backends/gl/own.py', 'from OpenGL import GL\n')
        write(tmp_path, 'passes/lazy.py', 'def f():\n    import wgpu\n    return wgpu\n')
        assert surface.api_importers(tmp_path) == [
            'OpenGLContext/passes/lazy.py', 'OpenGLContext/scenegraph/new.py']

    def test_the_block_the_tool_prints_names_each_importer_once(self, surface, tmp_path):
        write(tmp_path, 'a.py', 'import OpenGL.GL\n')
        assert surface.ruff_block(tmp_path) == '"OpenGLContext/a.py" = ["TID251"]\n'


class TestTheLayering:
    def test_the_tree_keeps_it(self, surface):
        assert surface.boundary_violations() == []

    def test_render_imports_no_api(self, surface, tmp_path):
        write(tmp_path, 'render/x.py', 'from OpenGL import GL\nimport wgpu\n')
        problems = surface.boundary_violations(tmp_path)
        assert len(problems) >= 2
        assert all('render/ names no API' in problem for problem in problems)

    def test_render_imports_no_backend(self, surface, tmp_path):
        write(tmp_path, 'render/x.py', 'from OpenGLContext import backends\n')
        write(tmp_path, 'render/y.py', 'from OpenGLContext.backends.gl import shaders\n')
        problems = surface.boundary_violations(tmp_path)
        assert sorted({p.split(' ')[0] for p in problems}) == ['render/x.py', 'render/y.py']

    def test_common_imports_no_api(self, surface, tmp_path):
        write(tmp_path, 'backends/common/x.py', 'from OpenGL import GL\n')
        assert 'backends/common names no API' in surface.boundary_violations(tmp_path)[0]

    def test_a_backend_imports_no_other_backend(self, surface, tmp_path):
        write(tmp_path, 'backends/gl/x.py', 'from OpenGLContext.backends.gles import shaders\n')
        write(tmp_path, 'backends/gles/y.py', 'import OpenGLContext.backends.gl.dialect\n')
        problems = surface.boundary_violations(tmp_path)
        assert any('gl/x.py' in p and 'another backend' in p for p in problems)
        assert any('gles/y.py' in p and 'another backend' in p for p in problems)

    def test_a_backend_may_import_itself_and_common(self, surface, tmp_path):
        write(tmp_path, 'backends/gl/x.py',
              'from OpenGLContext.backends.gl import shaders\n'
              'from OpenGLContext.backends.common import immediate\n'
              'from OpenGLContext.render import shading\n')
        assert surface.boundary_violations(tmp_path) == []

    @pytest.mark.parametrize('source', [
        'from OpenGL import GL\n',
        'from OpenGL.GL import shaders\n',
        'import OpenGL.GLU\n',
        'from OpenGL import GLX\n',
    ])
    def test_the_es_backend_loads_no_desktop_binding(self, surface, tmp_path, source):
        write(tmp_path, 'backends/gles/x.py', source)
        problems = surface.boundary_violations(tmp_path)
        assert problems and 'loads no desktop binding' in problems[0]

    @pytest.mark.parametrize('source', [
        'from OpenGL import GLES3\n',
        'from OpenGL import platform\n',
        'from OpenGL.GLES3 import glClear\n',
        'from OpenGL.arrays import vbo\n',
    ])
    def test_the_es_backend_may_import_its_own_binding_and_the_platform(self, surface, tmp_path, source):
        write(tmp_path, 'backends/gles/x.py', source)
        assert surface.boundary_violations(tmp_path) == []

    def test_the_desktop_backend_may_import_the_desktop_binding(self, surface, tmp_path):
        write(tmp_path, 'backends/gl/x.py', 'from OpenGL import GL\nfrom OpenGL.GL import shaders\n')
        assert surface.boundary_violations(tmp_path) == []
