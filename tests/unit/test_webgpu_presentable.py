"""Which WebGPU adapters can present to a window, answered before a surface is configured for one.

wgpu aborts the process when a surface is configured for an adapter that cannot present to it, so
the check stands in front of the call.  The adapters and wgpu's answers here are tables; the real
window, where wgpu's own answers are read, is ``test_webgpu_glfw_real_window.py``.
"""
import os
from types import SimpleNamespace

import pytest

from OpenGLContext.render.device import DeviceUnavailable
from OpenGLContext.renderapi.webgpu import presentable
from OpenGLContext.renderapi.webgpu.presentable import NotPresentable, presentable_adapters, require_presentable


def adapter(device, backend, kind, vendor=1, ident=0):
    return SimpleNamespace(info={'device': device, 'backend_type': backend, 'adapter_type': kind,
                                 'vendor_id': vendor, 'device_id': ident})


RADV = adapter('Radeon', 'Vulkan', 'IntegratedGPU', 4098, 5510)
LAVAPIPE = adapter('llvmpipe Vulkan', 'Vulkan', 'CPU', 65541)
GL = adapter('Radeon GL', 'OpenGL', 'Unknown', 4098)
ALL = [RADV, LAVAPIPE, GL]


def wgpu_says(*answers):
    """A request that answers with the adapter named for ``(backend, fallback)``, or None for a pair not given."""
    table = dict(answers)
    calls = []

    def request(canvas, backend, fallback, power):
        calls.append((backend, fallback, power))
        return table.get((backend, fallback))

    request.calls = calls
    return request


def test_the_adapters_wgpu_answers_for_the_surface_are_the_presentable_ones():
    request = wgpu_says((('Vulkan', False), RADV), (('Vulkan', True), LAVAPIPE))
    assert presentable_adapters(ALL, 'canvas', request) == [RADV, LAVAPIPE]


def test_each_backend_and_kind_is_asked_for_with_both_power_preferences():
    request = wgpu_says()
    presentable_adapters(ALL, 'canvas', request)
    assert sorted(request.calls) == [
        ('OpenGL', False, 'high-performance'), ('OpenGL', False, 'low-power'),
        ('Vulkan', False, 'high-performance'), ('Vulkan', False, 'low-power'),
        ('Vulkan', True, 'high-performance'), ('Vulkan', True, 'low-power')]


def test_a_second_gpu_of_a_backend_is_presentable_when_the_other_power_preference_names_it():
    second = adapter('Discrete', 'Vulkan', 'DiscreteGPU', 4318, 1)

    def request(canvas, backend, fallback, power):
        return second if power == 'low-power' else RADV

    assert presentable_adapters([RADV, second], 'canvas', request) == [RADV, second]


def test_an_adapter_that_can_present_is_returned():
    assert require_presentable(RADV, ALL, 'canvas', wgpu_says((('Vulkan', False), RADV))) is RADV


def test_an_adapter_that_cannot_present_raises_a_device_unavailable_naming_it_and_the_ones_that_can():
    request = wgpu_says((('Vulkan', False), RADV), (('Vulkan', True), LAVAPIPE))
    with pytest.raises(NotPresentable) as raised:
        require_presentable(GL, ALL, 'canvas', request)
    assert isinstance(raised.value, DeviceUnavailable)
    message = str(raised.value)
    assert 'Radeon GL (Unknown, OpenGL)' in message
    assert 'Radeon (IntegratedGPU, Vulkan)' in message and 'llvmpipe Vulkan (CPU, Vulkan)' in message
    assert 'OPENGLCONTEXT_WEBGPU_ADAPTER' in message


def test_the_error_names_the_window_system_once_it_is_told_which():
    error = NotPresentable('A (CPU, Vulkan)', ['B (CPU, Vulkan)'])
    error.window = 'webgpu-glfw'
    assert 'cannot present to a webgpu-glfw window' in str(error)


def test_nothing_presentable_is_said_as_such():
    with pytest.raises(NotPresentable, match='no adapter wgpu found can present'):
        require_presentable(GL, ALL, 'canvas', wgpu_says())


class FakeGPU:
    """wgpu's ``gpu``, recording the environment it was asked in and raising where the table says."""

    def __init__(self, error=None):
        self.error = error
        self.seen = []

    def request_adapter_sync(self, **options):
        self.seen.append((dict(options), os.environ.get('WGPU_BACKEND_TYPE'), os.environ.get('WGPUPY_WGPU_ADAPTER_NAME')))
        if self.error:
            raise self.error
        return RADV


def test_the_request_forces_the_backend_and_ignores_an_adapter_named_by_the_environment_then_restores_both(monkeypatch):
    gpu = FakeGPU()
    monkeypatch.setattr(presentable, '_wgpu', lambda: SimpleNamespace(gpu=gpu))
    monkeypatch.setenv('WGPU_BACKEND_TYPE', 'Metal')
    monkeypatch.setenv('WGPUPY_WGPU_ADAPTER_NAME', 'by name')
    assert presentable.request_for('canvas', 'Vulkan', True, 'low-power') is RADV
    options, backend, named = gpu.seen[0]
    assert options == {'canvas': 'canvas', 'force_fallback_adapter': True, 'power_preference': 'low-power'}
    assert (backend, named) == ('Vulkan', None)
    assert os.environ['WGPU_BACKEND_TYPE'] == 'Metal' and os.environ['WGPUPY_WGPU_ADAPTER_NAME'] == 'by name'


def test_the_request_leaves_an_unset_environment_unset_and_answers_none_for_a_backend_with_no_adapter(monkeypatch):
    monkeypatch.setattr(presentable, '_wgpu', lambda: SimpleNamespace(gpu=FakeGPU(RuntimeError('gl not compatible'))))
    monkeypatch.delenv('WGPU_BACKEND_TYPE', raising=False)
    monkeypatch.delenv('WGPUPY_WGPU_ADAPTER_NAME', raising=False)
    assert presentable.request_for('canvas', 'OpenGL', False, 'high-performance') is None
    assert 'WGPU_BACKEND_TYPE' not in os.environ and 'WGPUPY_WGPU_ADAPTER_NAME' not in os.environ


def test_a_request_wgpu_refuses_leaves_nothing_holding_the_canvas(monkeypatch):
    """wgpu-py's refusal is an error whose traceback holds the canvas in a cycle: the canvas context, and the surface it owns, would wait for the collector."""
    import gc
    import weakref

    pytest.importorskip('wgpu')

    class Canvas:
        _surface_id = None

    canvas = Canvas()
    held = weakref.ref(canvas)
    collecting = gc.isenabled()
    gc.disable()
    try:
        # The null backend has no adapter on any platform, and wgpu-py raises for a backend with none.
        assert presentable.request_for(canvas, 'Null', False, 'high-performance') is None
        del canvas
        alive = held() is not None
    finally:
        if collecting:
            gc.enable()
    assert not alive


def test_the_forcing_warning_of_wgpu_is_not_logged_during_the_request(monkeypatch):
    import logging

    pytest.importorskip('wgpu')

    class Warns(FakeGPU):
        def request_adapter_sync(self, **options):
            logging.getLogger('wgpu').warning('Forcing backend: Vulkan (6)')
            return super().request_adapter_sync(**options)

    records = []

    class Collect(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())

    handler = Collect()
    logger = logging.getLogger('wgpu')
    logger.addHandler(handler)
    try:
        monkeypatch.setattr(presentable, '_wgpu', lambda: SimpleNamespace(gpu=Warns()))
        presentable.request_for('canvas', 'Vulkan', False, 'low-power')
        logger.warning('another warning')
    finally:
        logger.removeHandler(handler)
    assert records == ['another warning']
