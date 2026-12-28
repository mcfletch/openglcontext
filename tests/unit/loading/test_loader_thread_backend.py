"""A loader thread draws with the API of the context the process opened, not the one the environment names.

A loader or scene-load thread makes no GL call of its own but builds objects (buffers, textures)
through the current backend.  In an OpenGL ES process whose context was asked for by its
definition, with ``OPENGLCONTEXT_API`` naming desktop GL, such a thread must not load ``OpenGL.GL``.
"""
import pytest

from OpenGLContext.testing.desktopgl import run_without_desktop_gl
from OpenGLContext.testing.paths import tests_root

pytest.importorskip('OpenGL.EGL', exc_type=ImportError)

pytestmark = [pytest.mark.slow, pytest.mark.timeout(600)]

CODE = '''
import numpy as np

from OpenGLContext import contextresources
from OpenGLContext.loaders.background import load_in_background, wait_for_idle
from OpenGLContext.loaders.sceneloader import SceneLoader
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import resources
from OpenGLContext.testing.scenes import scene_context

seen = []


def probe():
    backend = render_backend.current_gl()
    contextresources.context_key()
    buffer = resources.array_buffer(np.zeros(4, dtype='f4'))
    seen.append((backend.api, buffer.__class__.__name__))


with scene_context([], size=(32, 32), api='gles') as context:
    context.setCurrent()
    load_in_background('probe', probe)
    assert wait_for_idle(60)
    loader = SceneLoader()
    request = loader.submit(probe, label='probe')
    assert request.wait(60)
    loader.close()
    context.unsetCurrent()
print('SEEN', seen)
assert [entry[0] for entry in seen] == ['gles', 'gles'], seen
'''


def test_loader_threads_in_an_es_process_never_import_desktop_gl():
    result = run_without_desktop_gl(
        CODE, environment={'OPENGLCONTEXT_API': 'gl'}, cwd=str(tests_root(__file__).parent), timeout=500)
    if 'GLUnavailable' in result.stderr or 'will not give an OpenGL ES context' in result.stderr:
        pytest.skip('no OpenGL ES context on this machine')
    assert result.returncode == 0, result.stderr[-4000:]
    assert 'SEEN' in result.stdout
