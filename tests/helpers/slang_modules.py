"""What more than one test module takes from ``tests/unit/backends/test_slang_modules.py``."""

import pytest

from OpenGLContext.testing.glcontext import software_unavailable


def device_of(api):
    if api == 'webgpu':
        reason = software_unavailable('webgpu')
        if reason:
            pytest.skip(reason)
        from OpenGLContext.backends.webgpu.device import WebGPUDevice

        return WebGPUDevice.create('software')
    pytest.importorskip('OpenGL.vk')
    reason = software_unavailable('vulkan')
    if reason:
        pytest.skip(reason)
    from OpenGLContext.backends.vulkan.device import VulkanDevice

    return VulkanDevice.create('software', validation=True)


@pytest.fixture(params=['webgpu', 'vulkan'])
def device(request, monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_WEBGPU_ADAPTER', 'software')
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_ADAPTER', 'software')
    made = device_of(request.param)
    yield made
    messages = list(getattr(made, 'messages', []))
    made.close()
    assert not messages
