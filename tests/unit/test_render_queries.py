"""What the engine asks a context outside a draw: its driver strings, limits, errors and immediate state.

Each case runs on desktop GL and on OpenGL ES against a real offscreen context.  The values the
interface answers are compared with what the binding the backend was given reports directly
(``backend.resource_kit.api``).
"""
import numpy as np
import pytest

from OpenGLContext import backends
from OpenGLContext.backends.common import driver
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import capabilities, immediate
from OpenGLContext.render.device import DeviceUnavailable, PolygonMode
from OpenGLContext.testing.glcontext import api_unavailable, hidden_window


@pytest.fixture(params=['gl', 'gles'])
def backend(request):
    reason = api_unavailable(request.param)
    if reason:
        pytest.skip(reason)
    with hidden_window('queries', size=(32, 32), api=request.param):
        capabilities.reset_detected()
        yield render_backend.current_gl()


@pytest.fixture
def api(backend):
    return backend.resource_kit.api


def text(raw):
    return raw.decode('latin-1') if isinstance(raw, bytes) else str(raw)


class TestDriverStrings:
    def test_the_vendor_and_renderer_are_the_drivers(self, backend, api):
        caps = capabilities.RenderCapabilities.detect(force=True)
        assert caps.vendor == text(api.glGetString(api.GL_VENDOR))
        assert caps.renderer == text(api.glGetString(api.GL_RENDERER))
        assert caps.renderer

    def test_a_device_made_from_strings_names_its_driver(self):
        caps = capabilities.RenderCapabilities.from_strings('3.3', vendor='Mesa', renderer='llvmpipe')
        assert (caps.vendor, caps.renderer) == ('Mesa', 'llvmpipe')
        assert capabilities.RenderCapabilities.from_strings('3.3').renderer == ''

    def test_the_names_are_not_part_of_equality(self):
        one = capabilities.RenderCapabilities.from_strings('3.3', renderer='a')
        two = capabilities.RenderCapabilities.from_strings('3.3', renderer='b')
        assert one == two

    def test_the_report_names_the_driver(self, backend):
        report = backend.read_driver()
        assert report.renderer and report.vendor


class TestViewportLimit:
    def test_desktop_reports_the_viewport_count_and_es_none(self, backend, api):
        caps = capabilities.RenderCapabilities.detect(force=True)
        if backend.api == 'gles':
            assert caps.limit('max_viewports') is None
        else:
            assert caps.limit('max_viewports') == int(api.glGetIntegerv(api.GL_MAX_VIEWPORTS))


class MemoryQueries:
    """A binding whose memory queries answer ``kilobytes``, as a driver that fills them in part answers stack contents."""

    GL_RENDERER = 0x1F01

    def __init__(self, renderer, kilobytes):
        self.renderer, self.kilobytes = renderer, kilobytes

    def glGetString(self, name):
        return self.renderer

    def glGetIntegerv(self, name):
        return self.kilobytes


class TestVideoMemory:
    def test_the_memory_is_reported_only_where_the_driver_has_a_query(self, backend):
        caps = capabilities.RenderCapabilities.detect(force=True)
        has_query = caps.has_extension('GL_NVX_gpu_memory_info') or caps.has_extension('GL_ATI_meminfo')
        if driver.software_renderer(caps.renderer):
            assert caps.limit('video_memory_kb') is None
        else:
            assert (caps.limit('video_memory_kb') is not None) or not has_query

    @pytest.mark.parametrize('renderer', [b'llvmpipe (LLVM 22.1.2, 256 bits)', b'softpipe'])
    def test_a_cpu_rasteriser_has_no_video_memory(self, renderer):
        api = MemoryQueries(renderer, 483995277)
        assert driver.video_memory_kb(api, ['GL_NVX_gpu_memory_info', 'GL_ATI_meminfo'], RuntimeError) == 0

    def test_a_gpu_reports_what_its_query_answers(self):
        api = MemoryQueries(b'AMD Radeon 780M (radeonsi, phoenix)', 8388608)
        assert driver.video_memory_kb(api, ['GL_NVX_gpu_memory_info'], RuntimeError) == 8388608


class TestPolygonModeEnum:
    def test_desktop_draws_lines_for_the_neutral_name(self, backend, api):
        if backend.api != 'gl':
            pytest.skip('desktop only')
        assert immediate.polygon_mode(PolygonMode.LINE) is True
        # One value or two: a core profile may answer only the one both faces share
        assert int(api.glGetIntegerv(api.GL_POLYGON_MODE)[0]) == int(api.GL_LINE)
        assert immediate.polygon_mode(PolygonMode.POINT) is True
        assert int(api.glGetIntegerv(api.GL_POLYGON_MODE)[0]) == int(api.GL_POINT)
        assert immediate.polygon_mode(PolygonMode.FILL) is True
        assert int(api.glGetIntegerv(api.GL_POLYGON_MODE)[0]) == int(api.GL_FILL)

    def test_es_fills_quietly_and_refuses_lines(self, backend):
        if backend.api != 'gles':
            pytest.skip('ES only')
        immediate.reset_warnings()
        assert immediate.polygon_mode(PolygonMode.FILL) is True
        assert immediate.polygon_mode(PolygonMode.LINE) is False

    def test_the_binding_values_still_work(self, backend, api):
        if backend.api != 'gl':
            pytest.skip('desktop only')
        assert immediate.polygon_mode(api.GL_LINE) is True
        immediate.polygon_mode(PolygonMode.FILL)


class TestAttachmentBlend:
    def test_blending_is_switched_off_for_one_attachment_alone(self, backend, api):
        api.glEnable(api.GL_BLEND)
        assert immediate.disable_attachment_blend(1) is True
        assert bool(api.glIsEnabledi(api.GL_BLEND, 0))
        assert not bool(api.glIsEnabledi(api.GL_BLEND, 1))
        api.glDisable(api.GL_BLEND)
        assert api.glGetError() == api.GL_NO_ERROR


class TestViewportArray:
    def test_the_rectangles_are_viewports_and_scissors(self, backend, api):
        if backend.api == 'gles':
            with pytest.raises(DeviceUnavailable):
                immediate.set_viewport_array(np.array([[0, 0, 8, 8]], 'f'))
            return
        rectangles = np.array([[0, 0, 8, 8], [8, 0, 8, 8]], 'f')
        immediate.set_viewport_array(rectangles)
        got = np.zeros((2, 4), 'f')
        api.glGetFloati_v(api.GL_VIEWPORT, 1, got[1])
        assert got[1].tolist() == [8, 0, 8, 8]
        scissor = np.zeros(4, 'i')
        api.glGetIntegeri_v(api.GL_SCISSOR_BOX, 1, scissor)
        assert scissor.tolist() == [8, 0, 8, 8]
        immediate.set_viewport_array(np.array([[0, 0, 32, 32]], 'f'))
        assert api.glGetError() == api.GL_NO_ERROR


class TestApiError:
    def test_the_backend_names_the_error_its_binding_raises(self, backend, api):
        assert issubclass(backend.api_error, Exception)
        with pytest.raises(backend.api_error):
            api.glBindTexture(0xFFFF, 0)


class TestSrgbFramebuffer:
    def test_the_switch_is_made_where_the_context_has_it(self, backend, api):
        has_it = capabilities.RenderCapabilities.detect().has('srgb_framebuffer_toggle')
        assert immediate.set_srgb_framebuffer(True) is has_it
        if has_it and backend.api == 'gl':
            assert bool(api.glIsEnabled(api.GL_FRAMEBUFFER_SRGB))
        assert immediate.set_srgb_framebuffer(False) is has_it
        if has_it and backend.api == 'gl':
            assert not bool(api.glIsEnabled(api.GL_FRAMEBUFFER_SRGB))
        assert api.glGetError() == api.GL_NO_ERROR


class TestClipDistances:
    def test_the_first_distances_are_enabled_and_the_rest_disabled(self, backend, api):
        if not capabilities.RenderCapabilities.detect().has('clip_distance'):
            immediate.set_clip_distances(2)
            assert api.glGetError() == api.GL_NO_ERROR
            return
        first = int(api.GL_CLIP_DISTANCE0) if hasattr(api, 'GL_CLIP_DISTANCE0') else 0x3000
        immediate.set_clip_distances(3)
        assert [bool(api.glIsEnabled(first + i)) for i in range(4)] == [True, True, True, False]
        immediate.set_clip_distances(1, 3)
        assert [bool(api.glIsEnabled(first + i)) for i in range(4)] == [True, False, False, False]
        immediate.set_clip_distances(0, 1)
        assert not bool(api.glIsEnabled(first))
        assert api.glGetError() == api.GL_NO_ERROR


class TestContextHandle:
    def test_the_current_context_is_named_and_other_threads_have_none(self, backend):
        import threading

        handle = backend.context_key()
        assert handle is not None
        seen = []
        thread = threading.Thread(target=lambda: seen.append(backend.context_key()))
        thread.start()
        thread.join()
        assert seen == [None]

    def test_binding_the_current_handle_changes_nothing(self, backend, api):
        backend.bind_context(backend.context_key())
        assert api.glGetError() == api.GL_NO_ERROR

    def test_releasing_in_a_thread_with_no_context_leaves_this_thread_current(self, backend):
        import threading

        handle = backend.context_key()
        answered = []
        thread = threading.Thread(target=lambda: answered.append(backend.release_current_context()))
        thread.start()
        thread.join()
        assert isinstance(answered[0], bool)
        assert backend.context_key() == handle


class TestExtensionNames:
    def test_the_names_are_the_capabilities_extensions_as_bytes(self, backend):
        names = backend.list_extensions()
        assert all(isinstance(name, bytes) for name in names)
        assert {name.decode() for name in names} == capabilities.RenderCapabilities.detect().extensions

    def test_the_glu_names_are_a_list_and_es_has_none(self, backend):
        names = backend.list_glu_extensions()
        assert isinstance(names, list)
        if backend.api == 'gles':
            assert names == []

    def test_listing_the_glu_extensions_leaves_no_gl_error_pending(self, backend):
        """GLU on Windows answers its extension string with INVALID_ENUM in the context's error flag; the next checked call would raise it."""
        if backend.api == 'gles':
            pytest.skip('GLU is a desktop library')
        from OpenGL.raw.GL.VERSION import GL_1_1  # noqa: PLC0415 only for the desktop API
        backend.list_glu_extensions()
        assert GL_1_1.glGetError() == 0

    def test_the_manager_lists_what_its_backend_does(self, backend):
        from OpenGLContext.extensionmanager import ExtensionManager

        manager = ExtensionManager(backend)
        assert manager.listGL() == backend.list_extensions()
        assert manager.listGLU() == backend.list_glu_extensions()

    def test_a_backend_with_no_listing_has_no_extensions(self):
        from OpenGLContext.extensionmanager import ExtensionManager

        assert ExtensionManager(object()).listGL() == []


class TestBindings:
    def test_the_binding_of_an_api_is_the_module_its_backend_draws_through(self):
        from OpenGL import GL, GLES3

        assert backends.binding('gl') is GL
        assert backends.binding('gles') is GLES3

    def test_webgpu_has_no_binding_module(self):
        with pytest.raises(ValueError, match='no binding module'):
            backends.binding('webgpu')

    def test_the_made_backends_are_listed(self):
        from OpenGL import GL

        backends.for_api('gl')
        assert GL in backends.bindings()


class TestStateReport:
    def test_es_has_no_state_tables(self, backend):
        if backend.api != 'gles':
            pytest.skip('ES only')
        with pytest.raises(DeviceUnavailable):
            backend.read_state()

    def test_a_compatibility_context_names_its_state(self):
        reason = api_unavailable('gl')
        if reason:
            pytest.skip(reason)
        with hidden_window('state', size=(16, 16), profile='compatibility', api='gl'):
            found = render_backend.current_gl().read_state()
        assert 'GL_VENDOR' in found and 'GL_COLOR_CLEAR_VALUE' in found and 'GL_LIGHTING' in found


class TestContextKind:
    def test_a_core_context_has_no_fixed_function_pipeline(self, backend):
        assert immediate.compatibility_context() is False

    def test_a_compatibility_context_has_it(self):
        reason = api_unavailable('gl')
        if reason:
            pytest.skip(reason)
        with hidden_window('compat', size=(16, 16), profile='compatibility', api='gl'):
            assert immediate.compatibility_context() is True

    def test_the_version_text_is_what_the_driver_reports(self, backend, api):
        caps = capabilities.RenderCapabilities.detect(force=True)
        assert caps.version_text == text(api.glGetString(api.GL_VERSION))
