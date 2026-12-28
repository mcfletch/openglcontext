"""The graphics APIs are registered by name, and a package can register one.

``plugins.RenderAPI`` names a backend class by its dotted path, as
``plugins.WindowSystem`` does for a window system.  The engine registers ``gl``,
``gles`` and ``webgpu``; a distribution registers another through the
``openglcontext.renderapis`` entry-point group.  Nothing is imported until a
context asks for the name.
"""
import subprocess
import sys
from importlib import metadata

import pytest

from OpenGLContext import plugins
from OpenGLContext.render import api as render_api
from OpenGLContext.render.device import APIUnavailable, DeviceUnavailable
from OpenGLContext.windowsystem import WindowSystemUnavailable
from tests.helpers import fake_render_api


class TestTheEnginesOwnApis:
    def test_gl_gles_and_webgpu_are_registered_in_that_order(self):
        assert render_api.names()[:3] == ('gl', 'gles', 'webgpu')

    def test_each_names_its_backend_class_by_path(self):
        paths = {plugin.name: plugin.import_path for plugin in plugins.RenderAPI.all()}
        assert paths['gl'] == 'OpenGLContext.backends.gl.GLBackend'
        assert paths['gles'] == 'OpenGLContext.backends.gles.GLESBackend'
        assert paths['webgpu'] == 'OpenGLContext.backends.webgpu.WebGPUBackend'

    def test_registering_loads_no_binding(self):
        code = (
            'import sys; import OpenGLContext.render.api as api; api.names(); '
            'bad = [m for m in ("OpenGL.GL", "OpenGL.GLES3", "wgpu") if m in sys.modules]; '
            'sys.exit(1 if bad else 0)')
        result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
        assert result.returncode == 0, result.stderr

    def test_the_registry_modules_are_listed_for_a_freezer(self):
        modules = plugins.registered_modules('OpenGLContext.backends')
        assert {'OpenGLContext.backends.gl', 'OpenGLContext.backends.gles',
                'OpenGLContext.backends.webgpu'} <= set(modules)


class TestAThirdPartyApi:
    def test_an_entry_point_registers_an_api_without_importing_it(self, monkeypatch):
        entry = metadata.EntryPoint(
            name='epapi', value='tests.helpers.fake_render_api:FakeBackend',
            group=render_api.ENTRY_POINT_GROUP)
        monkeypatch.setattr(plugins, '_entryPoints', lambda group: [entry] if group == render_api.ENTRY_POINT_GROUP else [])
        monkeypatch.setattr(plugins, '_DISCOVERED', set())
        monkeypatch.setattr(plugins.RenderAPI, 'registry', list(plugins.RenderAPI.registry))
        monkeypatch.setattr(render_api, '_BACKENDS', {})
        assert 'epapi' in render_api.names()
        assert plugins.RenderAPI.by_name('epapi').import_path == 'tests.helpers.fake_render_api.FakeBackend'

    def test_for_api_makes_the_registered_backend_once(self):
        with fake_render_api.registered():
            backend = render_api.for_api('fake4')
            assert isinstance(backend, fake_render_api.FakeBackend)
            assert render_api.for_api('fake4') is backend
            assert backend in render_api.made()

    def test_the_names_include_it_and_its_value_is_a_valid_api(self):
        with fake_render_api.registered():
            assert 'fake4' in render_api.names()
            assert render_api.canonical('fake4') == 'fake4'
        assert 'fake4' not in render_api.names()

    def test_an_api_whose_package_will_not_import_says_what_it_needs(self):
        plugins_before = list(plugins.RenderAPI.registry)
        broken = plugins.RenderAPI(
            'broken4', 'no_such_package_at_all.Backend', install='pip install no-such-package')
        try:
            with pytest.raises(DeviceUnavailable) as raised:
                render_api.for_api('broken4')
            assert 'no_such_package_at_all' in str(raised.value)
            assert 'pip install no-such-package' in str(raised.value)
            assert isinstance(raised.value.__cause__, ImportError)
        finally:
            plugins.RenderAPI.registry[:] = plugins_before
            render_api.forget('broken4')
        assert broken not in plugins.RenderAPI.registry


class TestTheNames:
    def test_an_unknown_name_names_the_registered_apis(self):
        with pytest.raises(ValueError, match=r"'metal'.*gl, gles, webgpu, vulkan"):
            render_api.for_api('metal')

    @pytest.mark.parametrize('spelling', ['GLES', ' gles ', 'Gles'])
    def test_a_spelling_is_the_name_in_lower_case(self, spelling):
        assert render_api.canonical(spelling) == 'gles'
        assert render_api.for_api(spelling) is render_api.for_api('gles')


class TestOneBaseForUnavailable:
    def test_a_missing_device_is_an_unavailable_api(self):
        assert issubclass(DeviceUnavailable, APIUnavailable)

    def test_a_missing_window_system_is_an_unavailable_api(self):
        assert issubclass(WindowSystemUnavailable, APIUnavailable)

    def test_the_base_is_a_runtime_error(self):
        assert issubclass(APIUnavailable, RuntimeError)
