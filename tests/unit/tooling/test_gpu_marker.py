"""When a test that needs a GPU runs, and when it is passed over.

A picture drawn on a GPU and a hardware decoder's frame cannot be had from a CPU rasteriser.  The decision is a
function over the renderer's description, which the ``gpu`` marker and :func:`~OpenGLContext.testing.plugin.skip_without_gpu`
apply.
"""
import pytest

from OpenGLContext.testing import plugin
from OpenGLContext.testing.glcontext import GLDescription

LLVMPIPE = GLDescription(vendor='Mesa', renderer='llvmpipe (LLVM 20.1.2)', version='4.5 (Core Profile)')
GPU = GLDescription(vendor='AMD', renderer='Radeon 8060S Graphics', version='4.6 (Core Profile)')


def test_a_gpu_is_not_a_cpu_rasteriser():
    assert plugin.cpu_rasteriser_reason(GPU) is None


def test_a_cpu_rasteriser_is_named_in_the_reason():
    assert 'llvmpipe' in plugin.cpu_rasteriser_reason(LLVMPIPE)


def test_a_machine_that_could_not_be_asked_is_not_called_a_cpu_rasteriser():
    """A test there fails on what it cannot draw, rather than being passed over for a reason that was not found."""
    assert plugin.cpu_rasteriser_reason(None) is None


def test_skip_without_gpu_skips_on_a_cpu_rasteriser_and_says_why(monkeypatch):
    monkeypatch.setattr(plugin, 'describe_gl', lambda: LLVMPIPE)
    with pytest.raises(pytest.skip.Exception) as skipped:
        plugin.skip_without_gpu('the reference picture was drawn on a GPU')
    assert 'llvmpipe' in str(skipped.value) and 'reference picture' in str(skipped.value)


def test_skip_without_gpu_runs_on_a_gpu(monkeypatch):
    monkeypatch.setattr(plugin, 'describe_gl', lambda: GPU)
    assert plugin.skip_without_gpu('the reference picture was drawn on a GPU') is None


class _Item:
    """The two calls collection makes of a test item"""

    def __init__(self, **markers):
        self.markers = markers
        self.added = []

    def get_closest_marker(self, name):
        return self.markers.get(name)

    def add_marker(self, marker):
        self.added.append(marker)


@pytest.mark.parametrize('renderer, skipped', [(LLVMPIPE, True), (GPU, False)], ids=['cpu', 'gpu'])
def test_the_marker_skips_only_on_a_cpu_rasteriser(monkeypatch, renderer, skipped):
    monkeypatch.setattr(plugin, 'describe_gl', lambda: renderer)
    marked = _Item(gpu=pytest.mark.gpu('the decoder gives GPU buffers').mark)
    plain = _Item()
    plugin.pytest_collection_modifyitems(None, [marked, plain])
    assert bool(marked.added) is skipped and not plain.added
    if skipped:
        reason = marked.added[0].kwargs['reason']
        assert 'llvmpipe' in reason and 'decoder' in reason


@pytest.mark.parametrize('device, skips', [
    ('llvmpipe (LLVM 20.1.2, 256 bits) (Vulkan 1.4.318)', True), ('Radeon 8060S Graphics (Vulkan 1.4.318)', False), ('unknown', False)])
def test_a_vulkan_test_is_skipped_by_the_vulkan_device_whatever_gl_is(monkeypatch, device, skips):
    """A machine whose OpenGL opens no context may still draw Vulkan on the CPU."""
    monkeypatch.setattr(plugin, 'describe_gl', lambda: None)
    monkeypatch.setattr(plugin, 'vulkan_device_name', lambda: device)
    if not skips:
        assert plugin.skip_without_gpu('the scene is heavy', 'vulkan') is None
        return
    with pytest.raises(pytest.skip.Exception) as skipped:
        plugin.skip_without_gpu('the scene is heavy', 'vulkan')
    assert 'llvmpipe' in str(skipped.value) and 'the scene is heavy' in str(skipped.value)
