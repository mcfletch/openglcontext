"""The calls that desktop GL and OpenGL ES spell differently, each on both.

Every case runs on a desktop context and on an ES context and checks the GL
state or the bytes that come back, so a form that works on one API only fails
the other's run.
"""

import ctypes
import logging

import numpy as np
import pytest
from OpenGL import GL

from OpenGLContext.renderapi import capabilities, glcompat


@pytest.fixture(params=['gl', 'gles'])
def api_context(request):
    name = 'gl_context' if request.param == 'gl' else 'es_context'
    context = request.getfixturevalue(name)
    capabilities.reset_detected()
    glcompat.reset_warnings()
    return request.param, context


class TestDepthRange:
    def test_the_range_is_set(self, api_context):
        glcompat.depth_range(0.25, 0.75)
        assert [round(float(v), 4) for v in GL.glGetFloatv(GL.GL_DEPTH_RANGE)] == [0.25, 0.75]
        glcompat.depth_range(0.0, 1.0)
        assert [float(v) for v in GL.glGetFloatv(GL.GL_DEPTH_RANGE)] == [0.0, 1.0]

    def test_no_gl_error_is_left_behind(self, api_context):
        glcompat.depth_range(0.0, 0.5)
        assert GL.glGetError() == GL.GL_NO_ERROR


class TestNoColourOutput:
    def depth_only_framebuffer(self):
        texture = GL.glGenTextures(1)
        GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
        GL.glTexStorage2D(GL.GL_TEXTURE_2D, 1, GL.GL_DEPTH_COMPONENT24, 8, 8)
        framebuffer = GL.glGenFramebuffers(1)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, framebuffer)
        GL.glFramebufferTexture2D(
            GL.GL_FRAMEBUFFER, GL.GL_DEPTH_ATTACHMENT, GL.GL_TEXTURE_2D, texture, 0
        )
        return framebuffer

    def test_a_depth_only_framebuffer_is_complete(self, api_context):
        self.depth_only_framebuffer()
        glcompat.select_no_colour()
        assert GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER) == GL.GL_FRAMEBUFFER_COMPLETE
        assert GL.glGetError() == GL.GL_NO_ERROR

    def test_the_draw_and_read_buffers_are_none(self, api_context):
        self.depth_only_framebuffer()
        glcompat.select_no_colour()
        assert int(GL.glGetIntegerv(GL.GL_DRAW_BUFFER0)) == int(GL.GL_NONE)
        assert int(GL.glGetIntegerv(GL.GL_READ_BUFFER)) == int(GL.GL_NONE)


class TestDrawBuffers:
    def two_attachment_framebuffer(self):
        framebuffer = GL.glGenFramebuffers(1)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, framebuffer)
        textures = []
        for index in range(2):
            texture = GL.glGenTextures(1)
            GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
            GL.glTexStorage2D(GL.GL_TEXTURE_2D, 1, GL.GL_RGBA8, 4, 4)
            GL.glFramebufferTexture2D(
                GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0 + index, GL.GL_TEXTURE_2D, texture, 0)
            textures.append(texture)
        return framebuffer

    def pixel(self, attachment):
        GL.glReadBuffer(GL.GL_COLOR_ATTACHMENT0 + attachment)
        return bytes(GL.glReadPixels(0, 0, 1, 1, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE))

    def test_drawing_to_the_second_attachment_alone_leaves_the_first(self, api_context):
        self.two_attachment_framebuffer()
        glcompat.draw_to_attachments(0, 1)
        GL.glClearColor(0.0, 0.0, 0.0, 0.0)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT)
        glcompat.draw_to_attachments(1)
        GL.glClearColor(1.0, 0.0, 0.0, 1.0)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT)
        assert self.pixel(0) == b'\x00\x00\x00\x00'
        assert self.pixel(1) == b'\xff\x00\x00\xff'
        assert GL.glGetError() == GL.GL_NO_ERROR

    def test_the_list_puts_each_attachment_at_its_own_position(self, api_context):
        self.two_attachment_framebuffer()
        glcompat.draw_to_attachments(1)
        assert [int(GL.glGetIntegerv(GL.GL_DRAW_BUFFER0 + i)) for i in range(2)] == [
            int(GL.GL_NONE), int(GL.GL_COLOR_ATTACHMENT1)]

    def test_all_of_them_is_the_ordinary_list(self, api_context):
        self.two_attachment_framebuffer()
        glcompat.draw_to_attachments(0, 1)
        assert [int(GL.glGetIntegerv(GL.GL_DRAW_BUFFER0 + i)) for i in range(2)] == [
            int(GL.GL_COLOR_ATTACHMENT0), int(GL.GL_COLOR_ATTACHMENT1)]

    def test_no_attachment_is_refused(self, api_context):
        with pytest.raises(ValueError, match='attachment'):
            glcompat.draw_to_attachments()


class TestReadingABufferBack:
    def filled(self, data):
        buffer = GL.glGenBuffers(1)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, buffer)
        GL.glBufferData(GL.GL_ARRAY_BUFFER, len(data), data, GL.GL_STATIC_DRAW)
        return buffer

    def test_a_range_of_the_buffer_comes_back(self, api_context):
        data = bytes(range(32))
        self.filled(data)
        assert glcompat.read_buffer(GL.GL_ARRAY_BUFFER, 8, 12) == data[8:20]

    def test_the_whole_buffer_comes_back(self, api_context):
        data = np.arange(16, dtype=np.uint32).tobytes()
        self.filled(data)
        assert glcompat.read_buffer(GL.GL_ARRAY_BUFFER, 0, len(data)) == data

    def test_the_buffer_is_left_unmapped(self, api_context):
        self.filled(bytes(16))
        glcompat.read_buffer(GL.GL_ARRAY_BUFFER, 0, 16)
        assert not GL.glGetBufferParameteriv(GL.GL_ARRAY_BUFFER, GL.GL_BUFFER_MAPPED)
        assert GL.glGetError() == GL.GL_NO_ERROR

    def test_the_bytes_are_a_copy_and_outlive_the_buffer(self, api_context):
        buffer = self.filled(bytes([9] * 16))
        data = glcompat.read_buffer(GL.GL_ARRAY_BUFFER, 0, 16)
        GL.glDeleteBuffers(1, [buffer])
        assert data == bytes([9] * 16)

    def test_a_range_past_the_end_is_an_error_naming_it(self, api_context):
        self.filled(bytes(16))
        with pytest.raises(ValueError, match='16'):
            glcompat.read_buffer(GL.GL_ARRAY_BUFFER, 8, 32)


class TestReadingPixelsBack:
    def cleared(self, colour):
        GL.glClearColor(*colour)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT)

    def test_a_cleared_window_reads_back_as_three_channels(self, api_context):
        self.cleared((1.0, 0.5, 0.0, 1.0))
        pixels = glcompat.read_pixels_rgb(0, 0, 4, 3)
        assert pixels.shape == (3, 4, 3)
        assert pixels.dtype == np.uint8
        assert (pixels[..., 0] == 255).all()
        assert (pixels[..., 1] == 128).all() or (pixels[..., 1] == 127).all()
        assert (pixels[..., 2] == 0).all()

    def test_rows_are_in_gl_order_from_the_bottom(self, api_context):
        self.cleared((0.0, 0.0, 0.0, 1.0))
        GL.glEnable(GL.GL_SCISSOR_TEST)
        GL.glScissor(0, 0, 4, 1)
        GL.glClearColor(1.0, 1.0, 1.0, 1.0)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT)
        GL.glDisable(GL.GL_SCISSOR_TEST)
        pixels = glcompat.read_pixels_rgb(0, 0, 4, 3)
        assert (pixels[0] == 255).all()
        assert (pixels[1:] == 0).all()

    def test_no_pixel_store_state_is_left_changed(self, api_context):
        GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, 4)
        self.cleared((0.0, 0.0, 0.0, 1.0))
        glcompat.read_pixels_rgb(0, 0, 3, 3)
        assert int(GL.glGetIntegerv(GL.GL_PACK_ALIGNMENT)) == 4
        assert GL.glGetError() == GL.GL_NO_ERROR


class TestPolygonMode:
    def test_desktop_gl_draws_lines(self, api_context):
        api, _context = api_context
        if api != 'gl':
            pytest.skip('desktop only')
        assert glcompat.polygon_mode(GL.GL_LINE) is True
        assert [int(v) for v in GL.glGetIntegerv(GL.GL_POLYGON_MODE)] == [
            int(GL.GL_LINE), int(GL.GL_LINE)]
        assert glcompat.polygon_mode(GL.GL_FILL) is True
        assert [int(v) for v in GL.glGetIntegerv(GL.GL_POLYGON_MODE)] == [
            int(GL.GL_FILL), int(GL.GL_FILL)]

    def test_es_has_no_polygon_mode_and_says_so_without_an_error(self, api_context, caplog):
        api, _context = api_context
        if api != 'gles':
            pytest.skip('ES only')
        with caplog.at_level(logging.WARNING, logger='OpenGLContext.renderapi.glcompat'):
            assert glcompat.polygon_mode(GL.GL_LINE) is False
            assert glcompat.polygon_mode(GL.GL_LINE) is False
        assert GL.glGetError() == GL.GL_NO_ERROR
        warnings = [r for r in caplog.records if 'polygon mode' in r.getMessage()]
        assert len(warnings) == 1, 'said once per device and mode, not once per call'

    def test_filling_on_es_is_a_quiet_yes(self, api_context, caplog):
        api, _context = api_context
        if api != 'gles':
            pytest.skip('ES only')
        with caplog.at_level(logging.WARNING, logger='OpenGLContext.renderapi.glcompat'):
            assert glcompat.polygon_mode(GL.GL_FILL) is True
        assert not caplog.records


class TestDepthClamp:
    def test_the_clamp_is_enabled_where_the_device_has_it(self, api_context):
        api, _context = api_context
        capabilities_here = capabilities.RenderCapabilities.detect()
        enabled = glcompat.set_depth_clamp(True)
        assert enabled is capabilities_here.has('depth_clamp')
        if enabled:
            assert GL.glIsEnabled(GL.GL_DEPTH_CLAMP)
            glcompat.set_depth_clamp(False)
            assert not GL.glIsEnabled(GL.GL_DEPTH_CLAMP)
        assert GL.glGetError() == GL.GL_NO_ERROR

    def test_the_answer_is_false_and_nothing_is_called_where_there_is_none(
        self, api_context, monkeypatch
    ):
        monkeypatch.setattr(
            capabilities.RenderCapabilities, 'has', lambda self, name: False
        )
        assert glcompat.set_depth_clamp(True) is False
        assert GL.glGetError() == GL.GL_NO_ERROR


class TestPointSizeFromTheShader:
    def test_it_can_be_switched_on_and_off_without_an_error(self, api_context):
        assert glcompat.set_program_point_size(True) is True
        assert glcompat.set_program_point_size(False) is True
        assert GL.glGetError() == GL.GL_NO_ERROR

    def test_desktop_gl_has_the_switch_and_es_does_not(self, api_context):
        api, _context = api_context
        glcompat.set_program_point_size(True)
        if api == 'gl':
            assert GL.glIsEnabled(GL.GL_PROGRAM_POINT_SIZE)
        glcompat.set_program_point_size(False)


class TestSeamlessCubeMaps:
    def test_the_switch_is_set_where_there_is_one(self, api_context):
        api, _context = api_context
        assert glcompat.set_seamless_cube_maps(True) is True
        if api == 'gl':
            assert GL.glIsEnabled(GL.GL_TEXTURE_CUBE_MAP_SEAMLESS)
        assert GL.glGetError() == GL.GL_NO_ERROR

    def test_turning_it_off_on_desktop_is_reported_as_off(self, api_context):
        api, _context = api_context
        if api != 'gl':
            pytest.skip('ES cube maps are always seamless')
        assert glcompat.set_seamless_cube_maps(False) is False
        assert not GL.glIsEnabled(GL.GL_TEXTURE_CUBE_MAP_SEAMLESS)


def test_the_buffer_copy_is_independent_of_the_mapping_it_came_from(api_context):
    """The bytes returned stay valid after the buffer is rewritten."""
    buffer = GL.glGenBuffers(1)
    GL.glBindBuffer(GL.GL_ARRAY_BUFFER, buffer)
    GL.glBufferData(GL.GL_ARRAY_BUFFER, 8, (ctypes.c_ubyte * 8)(*range(8)), GL.GL_DYNAMIC_DRAW)
    first = glcompat.read_buffer(GL.GL_ARRAY_BUFFER, 0, 8)
    GL.glBufferSubData(GL.GL_ARRAY_BUFFER, 0, 8, (ctypes.c_ubyte * 8)(*([200] * 8)))
    assert first == bytes(range(8))
