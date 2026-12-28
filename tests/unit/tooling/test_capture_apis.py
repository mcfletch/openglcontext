"""Reading the finished frame back works on a desktop context and an ES context."""

import numpy as np
import pytest
from OpenGL import GL

from OpenGLContext import capture
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import state as render_state


@pytest.fixture(params=['gl', 'gles'])
def api_context(request):
    return request.param, request.getfixturevalue(
        'gl_context' if request.param == 'gl' else 'es_context')


def test_the_presented_buffer_is_one_the_framebuffer_has(api_context):
    api, _context = api_context
    cache = render_state.cache()
    cache.presented = None
    buffer = render_backend.current_gl().target_kit.presented_buffer(cache)
    assert GL.glGetError() == GL.GL_NO_ERROR
    if api == 'gles':
        assert buffer == GL.GL_BACK
    else:
        assert buffer in (GL.GL_BACK, GL.GL_FRONT)


def test_a_cleared_frame_reads_back_as_the_clear_colour(api_context):
    GL.glClearColor(0.0, 1.0, 0.0, 1.0)
    GL.glClear(GL.GL_COLOR_BUFFER_BIT)
    pixels, width, height = capture.read_back_buffer()
    assert pixels.shape == (height, width, 3)
    assert (pixels == np.array([0, 255, 0], dtype=np.uint8)).all()
    assert GL.glGetError() == GL.GL_NO_ERROR
