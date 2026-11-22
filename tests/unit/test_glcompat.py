"""The calls that desktop GL and OpenGL ES spell differently, each on both.

Every case runs on a desktop context and on an ES context and checks the GL
state or the bytes that come back, so a form that works on one API only fails
the other's run.
"""

import ctypes
import logging

import numpy as np
import pytest
from OpenGL import GL, GLES3

from OpenGLContext.render import capabilities
from OpenGLContext.render import immediate


class _Binding:
    """The PyOpenGL binding the running case's context is made on

    ``OpenGL.GL`` for a desktop context and ``OpenGL.GLES3`` for an ES one, so a
    case reads and writes through the entry points of the API it runs on.  A
    name ES does not have (a desktop-only constant a case compares against) is
    ``OpenGL.GL``'s.
    """

    def __init__(self):
        self.binding = GL

    def __getattr__(self, name):
        if self.binding is not GL:
            try:
                return getattr(self.binding, name)
            except AttributeError:
                pass
        return getattr(GL, name)


gl = _Binding()


@pytest.fixture(params=['gl', 'gles'])
def api_context(request):
    if request.param == 'gl':
        request.getfixturevalue('desktop_gl')
    name = 'gl_context' if request.param == 'gl' else 'es_context'
    context = request.getfixturevalue(name)
    capabilities.reset_detected()
    immediate.reset_warnings()
    gl.binding = GL if request.param == 'gl' else GLES3
    yield request.param, context
    gl.binding = GL


class TestDepthRange:
    def test_the_range_is_set(self, api_context):
        immediate.depth_range(0.25, 0.75)
        assert [round(float(v), 4) for v in gl.glGetFloatv(gl.GL_DEPTH_RANGE)] == [0.25, 0.75]
        immediate.depth_range(0.0, 1.0)
        assert [float(v) for v in gl.glGetFloatv(gl.GL_DEPTH_RANGE)] == [0.0, 1.0]

    def test_no_gl_error_is_left_behind(self, api_context):
        immediate.depth_range(0.0, 0.5)
        assert gl.glGetError() == gl.GL_NO_ERROR


class TestNoColourOutput:
    def depth_only_framebuffer(self):
        texture = gl.glGenTextures(1)
        gl.glBindTexture(gl.GL_TEXTURE_2D, texture)
        gl.glTexStorage2D(gl.GL_TEXTURE_2D, 1, gl.GL_DEPTH_COMPONENT24, 8, 8)
        framebuffer = gl.glGenFramebuffers(1)
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, framebuffer)
        gl.glFramebufferTexture2D(
            gl.GL_FRAMEBUFFER, gl.GL_DEPTH_ATTACHMENT, gl.GL_TEXTURE_2D, texture, 0
        )
        return framebuffer

    def test_a_depth_only_framebuffer_is_complete(self, api_context):
        self.depth_only_framebuffer()
        immediate.select_no_colour()
        assert gl.glCheckFramebufferStatus(gl.GL_FRAMEBUFFER) == gl.GL_FRAMEBUFFER_COMPLETE
        assert gl.glGetError() == gl.GL_NO_ERROR

    def test_the_draw_and_read_buffers_are_none(self, api_context):
        self.depth_only_framebuffer()
        immediate.select_no_colour()
        assert int(gl.glGetIntegerv(gl.GL_DRAW_BUFFER0)) == int(gl.GL_NONE)
        assert int(gl.glGetIntegerv(gl.GL_READ_BUFFER)) == int(gl.GL_NONE)


class TestDrawBuffers:
    def two_attachment_framebuffer(self):
        framebuffer = gl.glGenFramebuffers(1)
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, framebuffer)
        textures = []
        for index in range(2):
            texture = gl.glGenTextures(1)
            gl.glBindTexture(gl.GL_TEXTURE_2D, texture)
            gl.glTexStorage2D(gl.GL_TEXTURE_2D, 1, gl.GL_RGBA8, 4, 4)
            gl.glFramebufferTexture2D(
                gl.GL_FRAMEBUFFER, gl.GL_COLOR_ATTACHMENT0 + index, gl.GL_TEXTURE_2D, texture, 0)
            textures.append(texture)
        return framebuffer

    def pixel(self, attachment):
        gl.glReadBuffer(gl.GL_COLOR_ATTACHMENT0 + attachment)
        return bytes(gl.glReadPixels(0, 0, 1, 1, gl.GL_RGBA, gl.GL_UNSIGNED_BYTE))

    def test_drawing_to_the_second_attachment_alone_leaves_the_first(self, api_context):
        self.two_attachment_framebuffer()
        immediate.draw_to_attachments(0, 1)
        gl.glClearColor(0.0, 0.0, 0.0, 0.0)
        gl.glClear(gl.GL_COLOR_BUFFER_BIT)
        immediate.draw_to_attachments(1)
        gl.glClearColor(1.0, 0.0, 0.0, 1.0)
        gl.glClear(gl.GL_COLOR_BUFFER_BIT)
        assert self.pixel(0) == b'\x00\x00\x00\x00'
        assert self.pixel(1) == b'\xff\x00\x00\xff'
        assert gl.glGetError() == gl.GL_NO_ERROR

    def test_the_list_puts_each_attachment_at_its_own_position(self, api_context):
        self.two_attachment_framebuffer()
        immediate.draw_to_attachments(1)
        assert [int(gl.glGetIntegerv(gl.GL_DRAW_BUFFER0 + i)) for i in range(2)] == [
            int(gl.GL_NONE), int(gl.GL_COLOR_ATTACHMENT1)]

    def test_all_of_them_is_the_ordinary_list(self, api_context):
        self.two_attachment_framebuffer()
        immediate.draw_to_attachments(0, 1)
        assert [int(gl.glGetIntegerv(gl.GL_DRAW_BUFFER0 + i)) for i in range(2)] == [
            int(gl.GL_COLOR_ATTACHMENT0), int(gl.GL_COLOR_ATTACHMENT1)]

    def test_no_attachment_is_refused(self, api_context):
        with pytest.raises(ValueError, match='attachment'):
            immediate.draw_to_attachments()


class TestReadingABufferBack:
    def filled(self, data):
        buffer = gl.glGenBuffers(1)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, buffer)
        gl.glBufferData(gl.GL_ARRAY_BUFFER, len(data), data, gl.GL_STATIC_DRAW)
        return buffer

    def test_a_range_of_the_buffer_comes_back(self, api_context):
        data = bytes(range(32))
        self.filled(data)
        assert immediate.read_buffer(gl.GL_ARRAY_BUFFER, 8, 12) == data[8:20]

    def test_the_whole_buffer_comes_back(self, api_context):
        data = np.arange(16, dtype=np.uint32).tobytes()
        self.filled(data)
        assert immediate.read_buffer(gl.GL_ARRAY_BUFFER, 0, len(data)) == data

    def test_the_buffer_is_left_unmapped(self, api_context):
        self.filled(bytes(16))
        immediate.read_buffer(gl.GL_ARRAY_BUFFER, 0, 16)
        assert not gl.glGetBufferParameteriv(gl.GL_ARRAY_BUFFER, gl.GL_BUFFER_MAPPED)
        assert gl.glGetError() == gl.GL_NO_ERROR

    def test_the_bytes_are_a_copy_and_outlive_the_buffer(self, api_context):
        buffer = self.filled(bytes([9] * 16))
        data = immediate.read_buffer(gl.GL_ARRAY_BUFFER, 0, 16)
        gl.glDeleteBuffers(1, [buffer])
        assert data == bytes([9] * 16)

    def test_a_range_past_the_end_is_an_error_naming_it(self, api_context):
        self.filled(bytes(16))
        with pytest.raises(ValueError, match='16'):
            immediate.read_buffer(gl.GL_ARRAY_BUFFER, 8, 32)


class TestReadingPixelsBack:
    def cleared(self, colour):
        gl.glClearColor(*colour)
        gl.glClear(gl.GL_COLOR_BUFFER_BIT)

    def test_a_cleared_window_reads_back_as_three_channels(self, api_context):
        self.cleared((1.0, 0.5, 0.0, 1.0))
        pixels = immediate.read_pixels_rgb(0, 0, 4, 3)
        assert pixels.shape == (3, 4, 3)
        assert pixels.dtype == np.uint8
        assert (pixels[..., 0] == 255).all()
        assert (pixels[..., 1] == 128).all() or (pixels[..., 1] == 127).all()
        assert (pixels[..., 2] == 0).all()

    def test_rows_are_in_gl_order_from_the_bottom(self, api_context):
        self.cleared((0.0, 0.0, 0.0, 1.0))
        gl.glEnable(gl.GL_SCISSOR_TEST)
        gl.glScissor(0, 0, 4, 1)
        gl.glClearColor(1.0, 1.0, 1.0, 1.0)
        gl.glClear(gl.GL_COLOR_BUFFER_BIT)
        gl.glDisable(gl.GL_SCISSOR_TEST)
        pixels = immediate.read_pixels_rgb(0, 0, 4, 3)
        assert (pixels[0] == 255).all()
        assert (pixels[1:] == 0).all()

    def test_no_pixel_store_state_is_left_changed(self, api_context):
        gl.glPixelStorei(gl.GL_PACK_ALIGNMENT, 4)
        self.cleared((0.0, 0.0, 0.0, 1.0))
        immediate.read_pixels_rgb(0, 0, 3, 3)
        assert int(gl.glGetIntegerv(gl.GL_PACK_ALIGNMENT)) == 4
        assert gl.glGetError() == gl.GL_NO_ERROR


class TestReadingATextureBack:
    def texture_2d(self, levels=1, size=4, rgba=None):
        texture = gl.glGenTextures(1)
        gl.glBindTexture(gl.GL_TEXTURE_2D, texture)
        gl.glTexStorage2D(gl.GL_TEXTURE_2D, levels, gl.GL_RGBA8, size, size)
        if rgba is not None:
            data = np.tile(np.array(rgba, dtype=np.uint8), (size, size, 1))
            gl.glTexSubImage2D(gl.GL_TEXTURE_2D, 0, 0, 0, size, size,
                               gl.GL_RGBA, gl.GL_UNSIGNED_BYTE, data)
        return texture

    def test_bytes_come_back_as_they_were_written(self, api_context):
        texture = self.texture_2d(rgba=(10, 20, 30, 255))
        got = immediate.read_texture_rgba(texture, 4, 4, floats=False)
        assert got.dtype == np.uint8
        assert got.shape == (4, 4, 4)
        assert (got == [10, 20, 30, 255]).all()

    def test_floats_are_the_bytes_over_255(self, api_context):
        texture = self.texture_2d(rgba=(255, 0, 51, 255))
        got = immediate.read_texture_rgba(texture, 4, 4)
        assert got.dtype == np.float32
        assert np.allclose(got, [1.0, 0.0, 0.2, 1.0], atol=1e-6)

    def test_a_mip_level_is_read_at_its_own_size(self, api_context):
        texture = self.texture_2d(levels=3, size=8, rgba=(200, 100, 50, 255))
        gl.glGenerateMipmap(gl.GL_TEXTURE_2D)
        got = immediate.read_texture_rgba(texture, 2, 2, level=2, floats=False)
        assert got.shape == (2, 2, 4)
        assert (got == [200, 100, 50, 255]).all()

    def test_each_face_of_a_cube_map_is_read_by_its_target(self, api_context):
        texture = gl.glGenTextures(1)
        gl.glBindTexture(gl.GL_TEXTURE_CUBE_MAP, texture)
        gl.glTexStorage2D(gl.GL_TEXTURE_CUBE_MAP, 1, gl.GL_RGBA8, 2, 2)
        for face in range(6):
            data = np.full((2, 2, 4), face * 10, dtype=np.uint8)
            gl.glTexSubImage2D(gl.GL_TEXTURE_CUBE_MAP_POSITIVE_X + face, 0, 0, 0, 2, 2,
                               gl.GL_RGBA, gl.GL_UNSIGNED_BYTE, data)
        for face in range(6):
            got = immediate.read_texture_rgba(
                texture, 2, 2, target=gl.GL_TEXTURE_CUBE_MAP_POSITIVE_X + face, floats=False)
            assert (got == face * 10).all()

    def test_a_layer_of_an_array_texture_is_read_by_its_index(self, api_context):
        texture = gl.glGenTextures(1)
        gl.glBindTexture(gl.GL_TEXTURE_2D_ARRAY, texture)
        gl.glTexStorage3D(gl.GL_TEXTURE_2D_ARRAY, 1, gl.GL_RGBA8, 2, 2, 3)
        for layer in range(3):
            data = np.full((2, 2, 4), 40 + layer, dtype=np.uint8)
            gl.glTexSubImage3D(gl.GL_TEXTURE_2D_ARRAY, 0, 0, 0, layer, 2, 2, 1,
                               gl.GL_RGBA, gl.GL_UNSIGNED_BYTE, data)
        for layer in range(3):
            got = immediate.read_texture_rgba(
                texture, 2, 2, target=gl.GL_TEXTURE_2D_ARRAY, layer=layer, floats=False)
            assert (got == 40 + layer).all()

    def test_a_half_float_texture_comes_back_as_floats(self, api_context):
        texture = gl.glGenTextures(1)
        gl.glBindTexture(gl.GL_TEXTURE_2D, texture)
        gl.glTexStorage2D(gl.GL_TEXTURE_2D, 1, gl.GL_RGBA16F, 2, 2)
        data = np.full((2, 2, 4), 0.5, dtype=np.float32)
        gl.glTexSubImage2D(gl.GL_TEXTURE_2D, 0, 0, 0, 2, 2, gl.GL_RGBA, gl.GL_FLOAT, data)
        got = immediate.read_texture_rgba(texture, 2, 2)
        assert np.allclose(got, 0.5)

    def test_the_callers_bindings_are_as_they_were(self, api_context):
        texture = self.texture_2d(rgba=(1, 2, 3, 4))
        before = int(gl.glGetIntegerv(gl.GL_READ_FRAMEBUFFER_BINDING))
        immediate.read_texture_rgba(texture, 4, 4, floats=False)
        assert int(gl.glGetIntegerv(gl.GL_READ_FRAMEBUFFER_BINDING)) == before
        assert int(gl.glGetIntegerv(gl.GL_TEXTURE_BINDING_2D)) == texture
        assert gl.glGetError() == gl.GL_NO_ERROR

    def test_no_framebuffer_is_left_behind(self, api_context):
        texture = self.texture_2d(rgba=(1, 2, 3, 4))
        before = gl.glGenFramebuffers(1)
        gl.glDeleteFramebuffers(1, [before])
        immediate.read_texture_rgba(texture, 4, 4, floats=False)
        after = gl.glGenFramebuffers(1)
        gl.glDeleteFramebuffers(1, [after])
        assert after == before, 'a name was taken and not given back'

    def test_a_texture_that_cannot_be_drawn_to_is_refused_in_words(self, api_context, monkeypatch):
        texture = self.texture_2d(rgba=(1, 2, 3, 4))
        # The backend calls its own binding, so that is the one made to refuse.
        binding = gl.binding
        monkeypatch.setattr(binding, 'glCheckFramebufferStatus', lambda target: 0)
        with pytest.raises(RuntimeError, match='cannot be drawn to'):
            immediate.read_texture_rgba(texture, 4, 4)


class TestPolygonMode:
    def test_desktop_gl_draws_lines(self, api_context):
        api, _context = api_context
        if api != 'gl':
            pytest.skip('desktop only')
        assert immediate.polygon_mode(gl.GL_LINE) is True
        assert [int(v) for v in gl.glGetIntegerv(gl.GL_POLYGON_MODE)] == [
            int(gl.GL_LINE), int(gl.GL_LINE)]
        assert immediate.polygon_mode(gl.GL_FILL) is True
        assert [int(v) for v in gl.glGetIntegerv(gl.GL_POLYGON_MODE)] == [
            int(gl.GL_FILL), int(gl.GL_FILL)]

    def test_es_has_no_polygon_mode_and_says_so_without_an_error(self, api_context, caplog):
        api, _context = api_context
        if api != 'gles':
            pytest.skip('ES only')
        with caplog.at_level(logging.WARNING, logger='OpenGLContext.render.immediate'):
            assert immediate.polygon_mode(gl.GL_LINE) is False
            assert immediate.polygon_mode(gl.GL_LINE) is False
        assert gl.glGetError() == gl.GL_NO_ERROR
        warnings = [r for r in caplog.records if 'polygon mode' in r.getMessage()]
        assert len(warnings) == 1, 'said once per device and mode, not once per call'

    def test_filling_on_es_is_a_quiet_yes(self, api_context, caplog):
        api, _context = api_context
        if api != 'gles':
            pytest.skip('ES only')
        with caplog.at_level(logging.WARNING, logger='OpenGLContext.render.immediate'):
            assert immediate.polygon_mode(gl.GL_FILL) is True
        assert not caplog.records


class TestDepthClamp:
    def test_the_clamp_is_enabled_where_the_device_has_it(self, api_context):
        api, _context = api_context
        capabilities_here = capabilities.RenderCapabilities.detect()
        enabled = immediate.set_depth_clamp(True)
        assert enabled is capabilities_here.has('depth_clamp')
        if enabled:
            assert gl.glIsEnabled(gl.GL_DEPTH_CLAMP)
            immediate.set_depth_clamp(False)
            assert not gl.glIsEnabled(gl.GL_DEPTH_CLAMP)
        assert gl.glGetError() == gl.GL_NO_ERROR

    def test_the_answer_is_false_and_nothing_is_called_where_there_is_none(
        self, api_context, monkeypatch
    ):
        monkeypatch.setattr(
            capabilities.RenderCapabilities, 'has', lambda self, name: False
        )
        assert immediate.set_depth_clamp(True) is False
        assert gl.glGetError() == gl.GL_NO_ERROR


class TestPointSizeFromTheShader:
    def test_it_can_be_switched_on_and_off_without_an_error(self, api_context):
        assert immediate.set_program_point_size(True) is True
        assert immediate.set_program_point_size(False) is True
        assert gl.glGetError() == gl.GL_NO_ERROR

    def test_desktop_gl_has_the_switch_and_es_does_not(self, api_context):
        api, _context = api_context
        immediate.set_program_point_size(True)
        if api == 'gl':
            assert gl.glIsEnabled(gl.GL_PROGRAM_POINT_SIZE)
        immediate.set_program_point_size(False)


class TestSeamlessCubeMaps:
    def test_the_switch_is_set_where_there_is_one(self, api_context):
        api, _context = api_context
        assert immediate.set_seamless_cube_maps(True) is True
        if api == 'gl':
            assert gl.glIsEnabled(gl.GL_TEXTURE_CUBE_MAP_SEAMLESS)
        assert gl.glGetError() == gl.GL_NO_ERROR

    def test_turning_it_off_on_desktop_is_reported_as_off(self, api_context):
        api, _context = api_context
        if api != 'gl':
            pytest.skip('ES cube maps are always seamless')
        assert immediate.set_seamless_cube_maps(False) is False
        assert not gl.glIsEnabled(gl.GL_TEXTURE_CUBE_MAP_SEAMLESS)


def test_the_buffer_copy_is_independent_of_the_mapping_it_came_from(api_context):
    """The bytes returned stay valid after the buffer is rewritten."""
    buffer = gl.glGenBuffers(1)
    gl.glBindBuffer(gl.GL_ARRAY_BUFFER, buffer)
    gl.glBufferData(gl.GL_ARRAY_BUFFER, 8, (ctypes.c_ubyte * 8)(*range(8)), gl.GL_DYNAMIC_DRAW)
    first = immediate.read_buffer(gl.GL_ARRAY_BUFFER, 0, 8)
    gl.glBufferSubData(gl.GL_ARRAY_BUFFER, 0, 8, (ctypes.c_ubyte * 8)(*([200] * 8)))
    assert first == bytes(range(8))
