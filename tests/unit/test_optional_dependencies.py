"""The engine runs with the optional graphics packages absent.

``wgpu`` and ``rendercanvas`` belong to the ``webgpu`` extra, and ``OpenGL.EGL``
is the platform's EGL binding. Each test runs a child process whose import
system refuses the named packages, which is the machine a user has after
``pip install OpenGLContext`` with no extra.
"""
import json
import subprocess
import sys

import pytest

from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.paths import tests_root

PROJECT_ROOT = str(tests_root(__file__).parent)

#: The start of every child: an import hook that raises ImportError for the
#: packages named in ``argv[1]``, a comma-separated list of module names.
BLOCKED = '''
import importlib.abc, json, sys

blocked = tuple(sys.argv[1].split(','))


class Blocked(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name in blocked or name.partition('.')[0] in blocked:
            raise ImportError('blocked by the test: ' + name)


sys.meta_path.insert(0, Blocked())
'''

IMPORTS = BLOCKED + '''
import OpenGLContext
import OpenGLContext.context
import OpenGLContext.viewer
import OpenGLContext.bin.view
from OpenGLContext import windowsystem

windowsystem.load('webgpu')
print(json.dumps({'wgpu': 'wgpu' in sys.modules, 'rendercanvas': 'rendercanvas' in sys.modules}))
'''

DRAWS = BLOCKED + '''
import numpy as np
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.scenes import drawn_image, scene_context

box = basenodes.Shape(geometry=basenodes.Box(size=(1, 1, 1)),
                      appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(1, 0, 0))))
light = basenodes.DirectionalLight(direction=(-1, -1, -1))
with scene_context([light, box], size=(48, 32), api='gl') as context:
    image = drawn_image(context)
    print(json.dumps({'api': context.contextDefinition.api, 'shape': list(image.shape),
                      'colours': int(len(np.unique(image.reshape(-1, 3), axis=0)))}))
'''

MAKES = BLOCKED + '''
from OpenGLContext.context import Context

try:
    Context(api=sys.argv[2], windowsystem=sys.argv[3], size=(16, 16))
except Exception as error:
    print(json.dumps({'type': [kind.__name__ for kind in type(error).__mro__],
                      'message': str(error)}))
else:
    print(json.dumps({'type': [], 'message': ''}))
'''


FALLS = BLOCKED + '''
from OpenGLContext.context import Context

context = Context(api=sys.argv[2], apiFallback=sys.argv[3].split(','), windowsystem=sys.argv[4], size=(16, 16))
print(json.dumps({'api': context.contextDefinition.api, 'backend': context.backend.api,
                  'es_loaded': 'OpenGL.GLES3' in sys.modules}))
'''


def run(source, blocked, *arguments):
    """The JSON a child prints, with ``blocked`` refused by its import system."""
    result = subprocess.run(
        [sys.executable, '-c', source, ','.join(blocked), *arguments],
        capture_output=True, text=True, cwd=PROJECT_ROOT, timeout=240)
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-4000:]
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_the_engine_imports_with_no_wgpu_and_no_rendercanvas():
    found = run(IMPORTS, ['wgpu', 'rendercanvas'])
    assert found == {'wgpu': False, 'rendercanvas': False}


def test_desktop_gl_draws_with_no_wgpu_and_no_rendercanvas():
    refused = api_unavailable('gl')
    if refused:
        pytest.skip(refused)
    found = run(DRAWS, ['wgpu', 'rendercanvas'])
    assert found['api'] == 'gl'
    assert found['shape'] == [32, 48, 3]
    assert found['colours'] > 2


def test_webgpu_with_no_wgpu_names_the_extra_that_installs_it():
    found = run(MAKES, ['wgpu', 'rendercanvas'], 'webgpu', '')
    assert 'DeviceUnavailable' in found['type']
    assert 'pip install OpenGLContext[webgpu]' in found['message']
    assert 'Python 3.11' in found['message']


def test_gles_with_no_egl_binding_says_what_es_draws_through():
    found = run(MAKES, ['OpenGL.EGL'], 'gles', 'egl')
    assert 'WindowSystemUnavailable' in found['type']
    assert "api='gles'" in found['message']
    assert 'EGL' in found['message']
    assert 'OpenGL.EGL' in found['message']


def test_gles_with_no_es_binding_is_an_unavailable_api_that_says_what_es_draws_through():
    found = run(MAKES, ['OpenGL.GLES3'], 'gles', 'egl')
    assert 'DeviceUnavailable' in found['type']
    assert 'APIUnavailable' in found['type']
    assert 'OpenGL.GLES3' in found['message']
    assert 'libEGL' in found['message']


def test_desktop_gl_with_no_binding_is_an_unavailable_api():
    found = run(MAKES, ['OpenGL.GL'], 'gl', 'egl')
    assert 'DeviceUnavailable' in found['type']
    assert 'OpenGL.GL' in found['message']


def test_a_context_that_prefers_es_falls_back_to_desktop_gl_where_es_will_not_import():
    pytest.importorskip('OpenGL.EGL', reason='PyOpenGL has no EGL library to bind to on this platform', exc_type=ImportError)
    refused = api_unavailable('gl')
    if refused:
        pytest.skip(refused)
    found = run(FALLS, ['OpenGL.GLES3'], 'gles', 'gl', 'egl')
    assert found == {'api': 'gl', 'backend': 'gl', 'es_loaded': False}


class TestTheInstallInstruction:
    def test_desktop_gl_has_none(self):
        from OpenGLContext.renderapi import contexts
        from OpenGLContext.windowsystem import WindowSystemImportFailed

        error = WindowSystemImportFailed("The 'glfw' window system will not import: no glfw")
        assert contexts.explain_import_failure('gl', error) is error

    def test_a_window_system_that_is_simply_not_registered_gets_no_instruction(self):
        from OpenGLContext.renderapi import contexts
        from OpenGLContext.windowsystem import WindowSystemUnavailable

        error = WindowSystemUnavailable("No window system is registered as 'x'")
        assert contexts.explain_import_failure('webgpu', error) is error

    def test_webgpu_and_gles_append_what_they_need(self):
        from OpenGLContext.renderapi import contexts
        from OpenGLContext.windowsystem import WindowSystemImportFailed

        error = WindowSystemImportFailed("The 'webgpu-glfw' window system will not import: x")
        assert str(contexts.explain_import_failure('webgpu', error)).startswith(str(error))
        assert str(contexts.explain_import_failure('webgpu', error)).endswith(
            'pip install OpenGLContext[webgpu]')
        assert 'Python 3.11' in str(contexts.explain_import_failure('webgpu', error))
        assert 'libEGL' in str(contexts.explain_import_failure('gles', error))
