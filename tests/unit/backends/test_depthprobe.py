"""Reading depth on a device that cannot read it, on both APIs.

ES has no ``glReadPixels`` of depth, so a depth texture is sampled by a draw of
one point per sample into a row of RGBA8 pixels that can be read.  The probe
runs on desktop GL as well, so every case here is checked on both.
"""

import numpy as np
import pytest
from OpenGL import GL

from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import capabilities
from OpenGLContext.render.depthprobe import decode_depth, encode_depth

SIZE = 8


@pytest.fixture(params=['gl', 'gles'])
def api_context(request, gl_window, es_window):
    capabilities.reset_detected()
    if request.param == 'gl':
        return request.param, gl_window('probe', api='gl')
    return request.param, es_window('probe')


def depth_target(size=SIZE):
    """A framebuffer with a depth texture and no colour, and the texture."""
    texture = GL.glGenTextures(1)
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
    GL.glTexStorage2D(GL.GL_TEXTURE_2D, 1, GL.GL_DEPTH_COMPONENT24, size, size)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_NEAREST)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_NEAREST)
    framebuffer = GL.glGenFramebuffers(1)
    GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, framebuffer)
    GL.glFramebufferTexture2D(
        GL.GL_FRAMEBUFFER, GL.GL_DEPTH_ATTACHMENT, GL.GL_TEXTURE_2D, texture, 0)
    GL.glDrawBuffers(1, [GL.GL_NONE])
    GL.glReadBuffer(GL.GL_NONE)
    assert GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER) == GL.GL_FRAMEBUFFER_COMPLETE
    GL.glViewport(0, 0, size, size)
    return framebuffer, texture


def clear_depth(value, box=None):
    if box:
        GL.glEnable(GL.GL_SCISSOR_TEST)
        GL.glScissor(*box)
    GL.glClearDepthf(value)
    GL.glClear(GL.GL_DEPTH_BUFFER_BIT)
    GL.glDisable(GL.GL_SCISSOR_TEST)


class TestPacking:
    @pytest.mark.parametrize('depth', [0.0, 1.0, 0.5, 0.25, 1.0 / 16777215.0, 0.123456789])
    def test_a_depth_survives_the_trip_through_four_bytes(self, depth):
        assert decode_depth(encode_depth(depth)) == pytest.approx(depth, abs=1.0 / 16777215.0)

    def test_the_bytes_are_the_24_bit_value_low_byte_first_with_full_alpha(self):
        assert encode_depth(1.0) == bytes([255, 255, 255, 255])
        assert encode_depth(0.0) == bytes([0, 0, 0, 255])

    def test_a_row_of_pixels_decodes_to_a_list_of_depths(self):
        pixels = encode_depth(0.25) + encode_depth(0.75)
        assert decode_depth(pixels, count=2) == pytest.approx([0.25, 0.75], abs=1e-6)


class TestProbe:
    def test_one_sample_reads_what_the_buffer_holds(self, api_context):
        _framebuffer, texture = depth_target()
        clear_depth(0.25)
        probe = render_backend.current().depth_probe()
        try:
            assert probe.read(texture, [(2, 3)]) == pytest.approx([0.25], abs=1e-6)
        finally:
            probe.release()

    def test_each_sample_is_read_from_its_own_pixel(self, api_context):
        _framebuffer, texture = depth_target()
        clear_depth(0.9)
        clear_depth(0.1, box=(0, 0, 4, 4))
        clear_depth(0.5, box=(4, 4, 4, 4))
        probe = render_backend.current().depth_probe()
        try:
            got = probe.read(texture, [(0, 0), (7, 7), (7, 0), (3, 3), (4, 4)])
        finally:
            probe.release()
        assert got == pytest.approx([0.1, 0.5, 0.9, 0.1, 0.5], abs=1e-6)

    @pytest.mark.parametrize('depth', [0.0, 1.0, 0.99999994, 1.0 / 16777215.0])
    def test_the_ends_of_the_range_read_back_as_themselves(self, api_context, depth):
        _framebuffer, texture = depth_target()
        clear_depth(depth)
        probe = render_backend.current().depth_probe()
        try:
            got = probe.read(texture, [(3, 3)])
        finally:
            probe.release()
        assert got == pytest.approx([depth], abs=2.0 / 16777215.0)

    def test_many_samples_are_one_draw(self, api_context):
        _framebuffer, texture = depth_target()
        clear_depth(0.6)
        probe = render_backend.current().depth_probe()
        try:
            got = probe.read(texture, [(x % SIZE, x // SIZE % SIZE) for x in range(40)])
        finally:
            probe.release()
        assert got == pytest.approx([0.6] * 40, abs=1e-6)

    def test_the_callers_gl_state_is_as_it_was(self, api_context):
        framebuffer, texture = depth_target()
        clear_depth(0.3)
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glEnable(GL.GL_CULL_FACE)
        GL.glViewport(1, 2, 5, 6)
        GL.glUseProgram(0)
        probe = render_backend.current().depth_probe()
        try:
            probe.read(texture, [(1, 1)])
        finally:
            probe.release()
        assert int(GL.glGetIntegerv(GL.GL_DRAW_FRAMEBUFFER_BINDING)) == framebuffer
        assert int(GL.glGetIntegerv(GL.GL_READ_FRAMEBUFFER_BINDING)) == framebuffer
        assert [int(v) for v in GL.glGetIntegerv(GL.GL_VIEWPORT)] == [1, 2, 5, 6]
        assert int(GL.glGetIntegerv(GL.GL_CURRENT_PROGRAM)) == 0
        assert GL.glIsEnabled(GL.GL_DEPTH_TEST) and GL.glIsEnabled(GL.GL_CULL_FACE)
        assert not GL.glIsEnabled(GL.GL_BLEND) and not GL.glIsEnabled(GL.GL_SCISSOR_TEST)
        assert GL.glGetError() == GL.GL_NO_ERROR

    def test_the_probe_is_made_once_and_reused(self, api_context):
        _framebuffer, texture = depth_target()
        clear_depth(0.4)
        probe = render_backend.current().depth_probe()
        try:
            probe.read(texture, [(0, 0)])
            made = (probe.program, probe.target)
            probe.read(texture, [(1, 1), (2, 2)])
            assert (probe.program, probe.target) == made
        finally:
            probe.release()
        assert probe.program is None

    def test_no_samples_read_nothing(self, api_context):
        _framebuffer, texture = depth_target()
        probe = render_backend.current().depth_probe()
        try:
            assert probe.read(texture, []) == []
        finally:
            probe.release()

    def test_draw_leaves_the_probe_target_bound_for_reading(self, api_context):
        _framebuffer, texture = depth_target()
        clear_depth(0.8)
        probe = render_backend.current().depth_probe()
        try:
            count = probe.draw(texture, [(0, 0), (1, 1)])
            assert count == 2
            GL.glReadBuffer(GL.GL_COLOR_ATTACHMENT0)
            raw = bytes(GL.glReadPixels(0, 0, count, 1, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE))
        finally:
            probe.release()
        assert decode_depth(raw, count=2) == pytest.approx([0.8, 0.8], abs=1e-6)


def test_a_float_array_of_depths_is_returned_as_floats(api_context):
    _framebuffer, texture = depth_target()
    clear_depth(0.2)
    probe = render_backend.current().depth_probe()
    try:
        got = probe.read(texture, [(0, 0)])
    finally:
        probe.release()
    assert isinstance(got[0], float)
    assert np.isfinite(got).all()
