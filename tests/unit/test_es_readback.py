"""The shim that lets the suite's RGB pixel reads run on OpenGL ES."""

import numpy as np
import pytest
from OpenGL import GL

from OpenGLContext.testing import esreadback


@pytest.fixture
def shimmed(monkeypatch):
    monkeypatch.setattr(GL, 'glReadPixels', GL.glReadPixels)
    monkeypatch.setattr(esreadback, '_ORIGINAL', [])
    esreadback.install()
    assert esreadback.installed()
    return GL.glReadPixels


def clear(colour):
    GL.glClearColor(*colour)
    GL.glClear(GL.GL_COLOR_BUFFER_BIT)


def test_an_rgb_byte_read_on_es_answers_three_channels(es_context, shimmed):
    clear((1.0, 0.0, 0.0, 1.0))
    raw = shimmed(0, 0, 4, 2, GL.GL_RGB, GL.GL_UNSIGNED_BYTE)
    pixels = np.frombuffer(raw, dtype=np.uint8).reshape(2, 4, 3)
    assert (pixels == [255, 0, 0]).all()


def test_an_rgb_float_read_on_es_answers_floats_in_zero_to_one(es_context, shimmed):
    clear((0.0, 1.0, 0.0, 1.0))
    pixels = np.asarray(shimmed(0, 0, 2, 2, GL.GL_RGB, GL.GL_FLOAT), dtype=np.float32)
    assert pixels.shape == (2, 2, 3)
    assert np.allclose(pixels, [0.0, 1.0, 0.0])


def test_a_read_in_another_format_goes_through_untouched(es_context, shimmed):
    clear((0.0, 0.0, 1.0, 1.0))
    raw = shimmed(0, 0, 2, 2, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE)
    assert len(raw) == 2 * 2 * 4


@pytest.mark.usefixtures('desktop_gl')
def test_a_desktop_context_answers_the_same_read_unchanged(gl_context, shimmed):
    clear((1.0, 1.0, 1.0, 1.0))
    raw = shimmed(0, 0, 2, 2, GL.GL_RGB, GL.GL_UNSIGNED_BYTE)
    assert np.frombuffer(raw, dtype=np.uint8).tolist() == [255] * 12
    assert GL.glGetError() == GL.GL_NO_ERROR
