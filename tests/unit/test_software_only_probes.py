"""A test that needs a CPU rasteriser skips on a machine with GPUs only, whatever the adapter variables name.

``OPENGLCONTEXT_VULKAN_ADAPTER`` and ``OPENGLCONTEXT_WEBGPU_ADAPTER`` outrank the adapter a call asks for, so a
probe that asks for ``software`` under a variable naming a GPU finds the GPU.  The device list here is made up
(one GPU, no CPU device) and the adapter choice is the engine's own, read from the live environment, so the
cases hold on a machine with lavapipe too.
"""
from types import SimpleNamespace

import pytest

from OpenGLContext.testing import glcontext
from OpenGLContext.testing.glcontext import GLUnavailable
from OpenGLContext.testing.scenes import scene_context

pytest.importorskip('OpenGL.vk')

VK_DISCRETE_GPU, VK_CPU = 2, 4


class Properties:
    deviceType = VK_DISCRETE_GPU
    deviceName = b'NVIDIA GeForce RTX 3060 Ti'


class Probe:
    """What a probe is handed back: a device that can be closed."""

    ray_queries = True
    description = 'a probe device'

    def close(self):
        pass



class Cpu(Properties):
    deviceType = VK_CPU
    deviceName = b'llvmpipe'


@pytest.fixture(autouse=True)
def machine(monkeypatch):
    """The devices of a machine with one GPU and no CPU device, as lists a test may add to.

    Vulkan and WebGPU devices are made over them by the engine's own adapter choice.  No answer is remembered
    from another test.
    """
    from OpenGLContext.backends.vulkan import adapters
    from OpenGLContext.backends.vulkan import device as vulkan
    from OpenGLContext.renderapi.webgpu import device as webgpu

    found = SimpleNamespace(
        vulkan=[(object(), Properties())],
        webgpu=[SimpleNamespace(info={'device': 'NVIDIA GeForce RTX 3060 Ti', 'adapter_type': 'DiscreteGPU', 'backend_type': 'Vulkan'})])

    def vulkan_create(cls, prefer='', *args, **named):
        adapters.choose_adapter(found.vulkan, prefer)
        return Probe()

    def webgpu_create(cls, prefer='', environ=None, canvas=None):
        webgpu.choose_adapter(found.webgpu, prefer, environ)
        return Probe()

    monkeypatch.setattr(vulkan.VulkanDevice, 'create', classmethod(vulkan_create))
    monkeypatch.setattr(webgpu.WebGPUDevice, 'create', classmethod(webgpu_create))
    monkeypatch.setattr(glcontext, '_VULKAN_REFUSAL', {})
    monkeypatch.setattr(glcontext, '_WEBGPU_REFUSAL', {})
    monkeypatch.delenv('LIBGL_ALWAYS_SOFTWARE', raising=False)
    monkeypatch.delenv('OPENGLCONTEXT_WEBGPU_ADAPTER', raising=False)
    monkeypatch.delenv('OPENGLCONTEXT_VULKAN_ADAPTER', raising=False)
    return found


def prefers_software(api):
    """The probe of a test that prefers the CPU rasteriser and runs on any device."""
    if api == 'vulkan':
        return glcontext.vulkan_unavailable(prefer='software')
    return glcontext.webgpu_unavailable('software')


@pytest.fixture
def adapters_name_the_gpu(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_ADAPTER', 'nvidia')
    monkeypatch.setenv('OPENGLCONTEXT_WEBGPU_ADAPTER', 'nvidia')


@pytest.mark.parametrize('api', ['vulkan', 'webgpu'])
class TestWhereTheVariableNamesAGpu:
    def test_a_test_that_needs_a_cpu_rasteriser_is_refused_with_the_reason(self, api, adapters_name_the_gpu):
        reason = glcontext.software_unavailable(api)
        assert reason and 'software' in reason

    def test_the_refusal_reaches_the_api_question_a_scene_asks(self, api, adapters_name_the_gpu):
        reason = glcontext.api_unavailable(api, software=True)
        assert reason and 'software' in reason

    def test_a_scene_that_needs_a_cpu_rasteriser_raises_the_skip(self, api, adapters_name_the_gpu):
        with pytest.raises(GLUnavailable, match='software'), scene_context([], api=api, software=True):
            pass

    def test_a_test_that_only_prefers_the_cpu_rasteriser_runs_on_the_gpu(self, api, adapters_name_the_gpu):
        assert prefers_software(api) is None

    def test_the_answer_follows_the_variable_a_test_sets_after_an_earlier_probe(self, api, adapters_name_the_gpu, monkeypatch):
        assert prefers_software(api) is None
        monkeypatch.setenv('OPENGLCONTEXT_VULKAN_ADAPTER', 'software')
        monkeypatch.setenv('OPENGLCONTEXT_WEBGPU_ADAPTER', 'software')
        reason = prefers_software(api)
        assert reason and 'software' in reason


@pytest.mark.parametrize('api', ['vulkan', 'webgpu'])
def test_the_environment_a_software_question_is_asked_under_is_put_back(api, adapters_name_the_gpu, monkeypatch):
    import os

    glcontext.software_unavailable(api)
    assert os.environ['OPENGLCONTEXT_VULKAN_ADAPTER'] == 'nvidia'
    assert os.environ['OPENGLCONTEXT_WEBGPU_ADAPTER'] == 'nvidia'


@pytest.mark.parametrize('api', ['vulkan', 'webgpu'])
def test_a_machine_with_a_cpu_device_gives_it(api, machine):
    machine.vulkan.append((object(), Cpu()))
    machine.webgpu.append(SimpleNamespace(info={'device': 'llvmpipe', 'adapter_type': 'CPU', 'backend_type': 'Vulkan'}))
    assert glcontext.software_unavailable(api) is None
