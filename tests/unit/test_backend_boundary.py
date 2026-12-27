"""Which parts of OpenGLContext may import a graphics API, held to by syntax tree.

Outside ``OpenGLContext/backends/`` a module may import ``OpenGL`` or ``wgpu`` only
if it is on the list in pyproject.toml: the OGC171 ``per-file-ignores`` lines between the
``graphics-api imports`` markers, which ``oglc-check`` reads.  The list is what
``python tools/gl_surface.py --ignores`` prints, so a module that starts to import an
API, or one that stops, makes this test fail until the list says so.  Each backend
imports its own binding and ``backends/common`` only, and a module outside ``backends/`` imports no
backend package of one API unless ``BACKEND_IMPORTERS`` in ``tools/gl_surface.py`` lists it.  Ruff's banned-api rule names no
API, so its other checks (``os.environ``, ``urllib`` and the rest) run on every module.
No graphics context is opened.
"""

import importlib.util
from pathlib import Path

import pytest

from tests.helpers.tomlreader import tomllib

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
    assert all('OGC171' in value for value in entries.values())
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
            'regenerate the list with: python tools/gl_surface.py --ignores')
        assert [name for name in listed if name not in found] == [], (
            'these modules no longer import an API; regenerate the list with: python tools/gl_surface.py --ignores')

    def test_every_listed_path_is_a_module(self):
        assert [name for name in listed_modules() if not (PROJECT / name).is_file()] == []

    def test_no_backend_module_is_listed(self):
        assert [name for name in listed_modules() if name.startswith('OpenGLContext/backends/')] == []

    def test_oglc_check_holds_the_engine_to_the_boundary(self):
        config = tomllib.loads(PYPROJECT.read_text(encoding='utf-8'))['tool']['openglcontext-checks']
        assert 'OGC171' in config['select']
        assert config['scopes']['boundary'] == ['OpenGLContext/**']
        assert config['per-file-ignores']['OpenGLContext/backends/**'] == ['OGC171']

    def test_ruff_banned_api_names_no_graphics_api(self):
        """A per-file-ignore of TID251 also switches off os.environ and the rest, so none is needed."""
        config = tomllib.loads(PYPROJECT.read_text(encoding='utf-8'))
        banned = config['tool']['ruff']['lint']['flake8-tidy-imports']['banned-api']
        # The two adapter calls of wgpu are banned for every module, the backend's own included.
        assert [name for name in banned if name.split('.')[0] in ('OpenGL', 'wgpu')] == [
            'wgpu.gpu.enumerate_adapters_sync', 'wgpu.gpu.request_adapter_sync']
        ignored = config['tool']['ruff']['lint']['per-file-ignores']
        assert [name for name in ignored if name.startswith('OpenGLContext/') and name in listed_modules()] == []
        assert 'OpenGLContext/backends/**' not in ignored

    def test_a_module_off_the_list_that_imports_an_api_is_found(self, surface, tmp_path):
        write(tmp_path, 'scenegraph/new.py', 'from OpenGL import GL\n')
        write(tmp_path, 'scenegraph/plain.py', 'import numpy\n')
        write(tmp_path, 'backends/gl/own.py', 'from OpenGL import GL\n')
        write(tmp_path, 'passes/lazy.py', 'def f():\n    import wgpu\n    return wgpu\n')
        assert surface.api_importers(tmp_path) == [
            'OpenGLContext/passes/lazy.py', 'OpenGLContext/scenegraph/new.py']

    def test_the_block_the_tool_prints_names_each_importer_once(self, surface, tmp_path):
        write(tmp_path, 'a.py', 'import OpenGL.GL\n')
        assert surface.ignores_block(tmp_path, listed={}) == '"OpenGLContext/a.py" = ["OGC171"]\n'

    def test_the_block_keeps_the_other_codes_a_module_has(self, surface, tmp_path):
        write(tmp_path, 'a.py', 'import OpenGL.GL\n')
        block = surface.ignores_block(tmp_path, listed={'OpenGLContext/a.py': ['OGC151']})
        assert block == '"OpenGLContext/a.py" = ["OGC151", "OGC171"]\n'


class TestTheRuleThatHoldsIt:
    """The OGC171 configuration as oglc-check applies it to a path."""

    @pytest.fixture
    def config(self):
        pytest.importorskip('openglcontext_checks', reason='openglcontext-checks is not installed in this environment')
        from openglcontext_checks.config import load_config
        return load_config(str(PROJECT))

    def test_a_new_module_is_held_to_the_boundary(self, config):
        assert 'boundary' in config.scopes_for('OpenGLContext/scenegraph/brandnew.py')
        assert 'OGC171' in config.codes_for('OpenGLContext/scenegraph/brandnew.py')

    def test_a_backend_module_is_exempt(self, config):
        assert 'OGC171' not in config.codes_for('OpenGLContext/backends/gl/anything.py')

    def test_every_listed_module_is_exempt_and_only_it(self, config):
        for name in listed_modules():
            assert 'OGC171' not in config.codes_for(name)

    def test_a_violation_in_a_new_module_is_reported(self, config):
        from openglcontext_checks.engine import check_source
        path = 'OpenGLContext/scenegraph/brandnew.py'
        found = check_source('from OpenGL import GL\n', path, codes=config.codes_for(path),
                             scopes=config.scopes_for(path))
        assert [finding.code for finding in found] == ['OGC171']


class TestTheLayering:
    def test_the_tree_keeps_it(self, surface):
        assert surface.boundary_violations() == []

    def test_the_modules_that_reach_an_api_backend_are_the_modules_listed(self, surface):
        found = surface.backend_importers()
        listed = sorted(surface.BACKEND_IMPORTERS)
        assert [name for name in found if name not in listed] == [], (
            'these modules import a backend package of one API; reach it through render/, or list the module '
            'with its reason in BACKEND_IMPORTERS in tools/gl_surface.py')
        assert [name for name in listed if name not in found] == [], (
            'these modules no longer import a backend package; take them off BACKEND_IMPORTERS')

    def test_every_listed_importer_has_a_reason(self, surface):
        assert all(surface.BACKEND_IMPORTERS[name] for name in surface.BACKEND_IMPORTERS)
        assert all(name.startswith(('passes/webgpu', 'passes/device', 'windowsystem/vulkan', 'testing/'))
                   for name in surface.BACKEND_IMPORTERS)

    @pytest.mark.parametrize('source', [
        'from OpenGLContext.backends.gl import shaders\n',
        'from OpenGLContext.backends.gles.draws import KIT\n',
        'import OpenGLContext.backends.webgpu.pipelines\n',
        'from OpenGLContext.backends import gles\n',
        'def f():\n    from OpenGLContext.backends.webgpu import targets\n',
        'from OpenGLContext.backends.vulkan import device\n',
    ])
    def test_a_module_off_the_list_that_imports_an_api_backend_is_refused(self, surface, tmp_path, source):
        write(tmp_path, 'scenegraph/x.py', source)
        problems = surface.boundary_violations(tmp_path)
        assert len(problems) == 1 and 'scenegraph/x.py' in problems[0] and 'through render/' in problems[0]

    @pytest.mark.parametrize('source', [
        'from OpenGLContext import backends\n',
        'from OpenGLContext.backends import binding, for_api\n',
        'from OpenGLContext.backends.common import immediate\n',
        'from OpenGLContext.backends.windowing import available\n',
        'from OpenGLContext.render import backend\n',
    ])
    def test_the_backends_package_common_and_windowing_are_open(self, surface, tmp_path, source):
        write(tmp_path, 'windowsystem/x.py', source)
        assert surface.boundary_violations(tmp_path) == []

    def test_a_listed_module_may_import_one(self, surface, tmp_path):
        name = sorted(surface.BACKEND_IMPORTERS)[0]
        write(tmp_path, name, 'from OpenGLContext.backends.webgpu import pipelines\n')
        assert surface.boundary_violations(tmp_path) == []

    def test_a_backend_module_is_not_looked_at(self, surface, tmp_path):
        write(tmp_path, 'backends/webgpu/x.py', 'from OpenGLContext.backends.webgpu import pipelines\n')
        assert surface.backend_importers(tmp_path) == []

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

    @pytest.mark.parametrize('relative', ['scenegraph/x.py', 'render/x.py', 'backends/gl/x.py', 'backends/gles/x.py'])
    def test_a_fixed_function_call_outside_compat_is_found(self, surface, tmp_path, relative):
        write(tmp_path, relative, 'def f(gl):\n    gl.glBegin(1)\n    glMatrixMode(2)\n')
        problems = surface.boundary_violations(tmp_path)
        assert [p.split(' ')[2].rstrip(':') for p in problems if 'fixed-function' in p] == ['glBegin', 'glMatrixMode']

    def test_the_compat_package_may_call_them(self, surface, tmp_path):
        write(tmp_path, 'backends/gl/compat/x.py', 'from OpenGL import GL\nGL.glBegin(1)\nGL.glMatrixMode(2)\n')
        assert surface.boundary_violations(tmp_path) == []

    @pytest.mark.parametrize('source', [
        'from OpenGLContext.backends.gl import compat\n',
        'from OpenGLContext.backends.gl.compat import COMPAT\n',
    ])
    def test_the_other_backends_do_not_reach_compat(self, surface, tmp_path, source):
        write(tmp_path, 'backends/gles/x.py', source)
        write(tmp_path, 'backends/webgpu/x.py', source)
        write(tmp_path, 'backends/common/x.py', source)
        write(tmp_path, 'render/x.py', source)
        problems = surface.boundary_violations(tmp_path)
        assert sorted({p.split(' ')[0] for p in problems}) == [
            'backends/common/x.py', 'backends/gles/x.py', 'backends/webgpu/x.py', 'render/x.py']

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


class TestRenderPassImports:
    """A node draws through what a pass registers in ``render/``; the modules that still import a pass are listed."""

    def test_the_modules_that_import_a_render_pass_are_the_modules_listed(self, surface):
        found = surface.pass_importers()
        listed = surface.PASS_IMPORTERS
        assert [name for name in found if name not in listed] == []
        assert [name for name in listed if name not in found] == []

    @pytest.mark.parametrize('relative', [
        'scenegraph/hdrbackground.py', 'scenegraph/nurbs.py', 'character/webgpuskeleton.py'])
    def test_these_nodes_import_no_render_pass(self, surface, relative):
        assert relative not in surface.PASS_IMPORTERS

    @pytest.mark.parametrize('source', [
        'from OpenGLContext.passes import webgpuibl\n',
        'def f():\n    from OpenGLContext.passes.pbrpass import PHONG_BIT\n',
        'import OpenGLContext.passes.renderpass\n',
    ])
    def test_a_new_import_of_a_pass_is_refused(self, surface, tmp_path, source):
        write(tmp_path, 'scenegraph/thing.py', source)
        assert any('render pass' in problem for problem in surface.boundary_violations(tmp_path))

    def test_a_helper_of_the_passes_is_not_a_pass(self, surface, tmp_path):
        write(tmp_path, 'scenegraph/thing.py', 'from OpenGLContext.passes import tonemapping, shadersource\n')
        assert surface.boundary_violations(tmp_path) == []
