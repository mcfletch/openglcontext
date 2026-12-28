"""The transmission backdrop capture reads colour attachment 0 of a framebuffer object
(not whatever MRT read buffer is current, which could be the object-id target) and puts the
caller's read buffer back.

On the *default* framebuffer there is no colour attachment to name, and which buffer holds the
finished frame depends on whether it has two: the back one on a window, the front one on a
surface nothing presents. Naming a buffer that is not there is GL_INVALID_OPERATION rather than
a quiet fallback, so it is asked, and a wrong answer here would take the frame down wherever
there is glass in it, not merely spoil a screenshot.
"""
import numpy as np
import pytest
from OpenGL import GL

from OpenGLContext.passes.transmission import TransmissionBuffer
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import resources
from OpenGLContext.render import state as render_state
from OpenGLContext.render.device import (
    ColorOps, TextureDescription, TextureFormat, TextureTarget, TextureUsage,
)

RED, BLUE, GREEN = (1.0, 0.0, 0.0, 1.0), (0.0, 0.0, 1.0, 1.0), (0.0, 1.0, 0.0, 1.0)


def _buffer():
    b = TransmissionBuffer.__new__(TransmissionBuffer)
    b.tex, b.w, b.h = resources.create_texture(TextureDescription(
        4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.RENDER, mip_levels=3)), 4, 4
    return b


def _two_attachments():
    backend = render_backend.current_gl()
    textures = [resources.create_texture(TextureDescription(
        4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.RENDER)) for _ in range(2)]
    return backend.create_target([TextureTarget(texture) for texture in textures])


@pytest.mark.usefixtures('gl_context')
class TestCaptureReadBuffer:
    def test_reads_color_attachment_when_fbo_bound(self):
        target = _two_attachments()
        buffer = _buffer()
        with target.begin([ColorOps(clear=RED), ColorOps(clear=BLUE)]):
            GL.glReadBuffer(GL.GL_COLOR_ATTACHMENT1)
            buffer.capture()
            # the copy is attachment 0's, and the caller's read buffer is back
            assert int(GL.glGetIntegerv(GL.GL_READ_BUFFER)) == GL.GL_COLOR_ATTACHMENT1
        assert np.all(buffer.tex.read(floats=False) == [255, 0, 0, 255])

    def test_reads_the_frame_of_the_default_framebuffer(self):
        window = render_backend.current_gl().window_target()
        with window.begin([ColorOps(clear=GREEN)]):
            pass
        before = int(GL.glGetIntegerv(GL.GL_READ_BUFFER))
        buffer = _buffer()
        buffer.capture()
        assert int(GL.glGetIntegerv(GL.GL_READ_BUFFER)) == before
        assert np.all(buffer.tex.read(floats=False) == [0, 255, 0, 255])

    def test_does_nothing_before_it_is_sized(self):
        buffer = _buffer()
        buffer.tex = None
        buffer.capture()
        assert buffer.tex is None


class TestPresentedBuffer:
    @pytest.fixture
    def kit(self, desktop_gl, gl_context):
        backend = render_backend.current_gl()
        render_state.cache().presented = None
        return backend.target_kit

    def test_a_framebuffer_with_a_back_buffer_is_read_at_the_back(self, kit, monkeypatch):
        monkeypatch.setattr(GL, 'glGetFramebufferAttachmentParameteriv', lambda *_args: GL.GL_FRAMEBUFFER_DEFAULT)
        assert kit.presented_buffer(render_state.cache()) == GL.GL_BACK

    def test_a_framebuffer_with_no_back_buffer_is_read_at_the_front(self, kit, monkeypatch):
        monkeypatch.setattr(GL, 'glGetFramebufferAttachmentParameteriv', lambda *_args: GL.GL_NONE)
        assert kit.presented_buffer(render_state.cache()) == GL.GL_FRONT

    def test_the_answer_is_asked_once_for_a_context(self, kit, monkeypatch):
        asked = []

        def answer(*_args):
            asked.append(1)
            return GL.GL_FRAMEBUFFER_DEFAULT

        monkeypatch.setattr(GL, 'glGetFramebufferAttachmentParameteriv', answer)
        kit.presented_buffer(render_state.cache())
        kit.presented_buffer(render_state.cache())
        assert len(asked) == 1


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))
