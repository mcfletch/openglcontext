"""``scene_context(software=True)`` draws on a CPU rasteriser, whatever the machine's GPU is."""
import pytest

from OpenGLContext.testing import glcontext
from OpenGLContext.testing.glcontext import GLDescription, GLUnavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context


@pytest.fixture(autouse=True)
def the_environment_names_no_adapter(monkeypatch):
    monkeypatch.delenv('OPENGLCONTEXT_WEBGPU_ADAPTER', raising=False)


class TestTheSettings:
    def test_webgpu_names_the_software_adapter_in_the_environment(self):
        assert glcontext.software_settings('webgpu') == ({}, {'OPENGLCONTEXT_WEBGPU_ADAPTER': 'software'})

    def test_desktop_gl_on_a_cpu_rasteriser_needs_nothing(self, monkeypatch):
        monkeypatch.setattr(glcontext, 'describe_gl', lambda: GLDescription('Mesa', 'llvmpipe (LLVM 20)', '4.5'))
        assert glcontext.software_settings('gl') == ({}, {})

    def test_desktop_gl_on_a_gpu_is_the_egl_window_system_on_the_software_device(self, monkeypatch):
        monkeypatch.setattr(glcontext, 'describe_gl', lambda: GLDescription('AMD', 'Radeon 8060S', '4.6'))
        assert glcontext.software_settings('gl') == ({'windowsystem': 'egl'}, {'LIBGL_ALWAYS_SOFTWARE': '1'})

    def test_an_api_with_no_cpu_rasteriser_setting_is_refused_by_name(self):
        with pytest.raises(ValueError, match='gles'):
            glcontext.software_settings('gles')
        assert 'gles' in glcontext.software_unavailable('gles')

    def test_a_scene_asks_the_machine_before_it_asks_for_a_cpu_rasteriser(self, monkeypatch):
        monkeypatch.setattr(glcontext, 'software_unavailable', lambda api: 'no CPU device for %s here' % (api,))
        with pytest.raises(GLUnavailable, match='no CPU device for gl here'), scene_context([], api='gl', software=True):
            pass

    def test_api_unavailable_asks_for_the_cpu_rasteriser_first(self, monkeypatch):
        monkeypatch.setattr(glcontext, 'software_unavailable', lambda api: 'no CPU device for %s here' % (api,))
        assert glcontext.api_unavailable('gl', software=True) == 'no CPU device for gl here'


def test_desktop_gl_is_drawn_by_a_cpu_rasteriser():
    reason = glcontext.api_unavailable('gl', software=True)
    if reason:
        pytest.skip(reason)
    from OpenGL.GL import GL_RENDERER, glGetString

    with scene_context([], size=(8, 8), api='gl', software=True) as context:
        drawn_image(context)
        renderer = glGetString(GL_RENDERER).decode()
    assert GLDescription('', renderer, '').software, renderer


def test_webgpu_is_drawn_by_the_software_adapter():
    reason = glcontext.api_unavailable('webgpu', software=True)
    if reason:
        pytest.skip(reason)
    with scene_context([], size=(8, 8), api='webgpu', software=True) as context:
        assert context.windowsystem.device.software


def test_the_environment_is_put_back_after_the_scene(monkeypatch):
    import os

    reason = glcontext.api_unavailable('webgpu', software=True)
    if reason:
        pytest.skip(reason)
    monkeypatch.delenv('OPENGLCONTEXT_WEBGPU_ADAPTER', raising=False)
    with scene_context([], size=(8, 8), api='webgpu', software=True):
        assert os.environ['OPENGLCONTEXT_WEBGPU_ADAPTER'] == 'software'
    assert 'OPENGLCONTEXT_WEBGPU_ADAPTER' not in os.environ
