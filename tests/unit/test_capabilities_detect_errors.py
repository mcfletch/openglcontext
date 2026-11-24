"""What ``RenderCapabilities.detect`` answers where the backend cannot be read.

A backend that has no driver report by design (WebGPU) raises
``DeviceUnavailable``, which reaches the caller: the desktop baseline would be a
wrong answer for a device that is not OpenGL.  A thread with no context current
gets the baseline quietly, since asking early is ordinary.  A context that is
current and cannot be read gets it with a warning.
"""
import logging

import pytest

from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import capabilities
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import DeviceUnavailable
from tests.unit.test_render_backend import FakeBackend


@pytest.fixture(autouse=True)
def clean():
    capabilities.reset_detected()
    yield
    render_backend._local.activation = None
    capabilities.reset_detected()


def test_a_backend_with_no_driver_report_raises_to_the_caller():
    class Device(FakeBackend):
        drives_current_context = False

        def read_driver(self):
            raise DeviceUnavailable('the fake device has no driver report')

    render_backend.activate(Device(key=None))
    with pytest.raises(DeviceUnavailable, match='fake device'):
        RenderCapabilities.detect()


def test_the_webgpu_backend_raises_where_detect_is_asked_of_it():
    from OpenGLContext.render.api import for_api

    with render_backend.use(for_api('webgpu')):
        with pytest.raises(DeviceUnavailable, match='driver report'):
            RenderCapabilities.detect()


def test_no_context_is_the_baseline_without_a_warning(caplog):
    class NoContext(FakeBackend):
        def read_driver(self):
            raise ValueError('no context is current')

    render_backend.activate(NoContext(key=None))
    with caplog.at_level(logging.DEBUG, logger='OpenGLContext.render.capabilities'):
        for _ in range(3):
            caps = RenderCapabilities.detect()
    assert not caps.detected and caps.version == (3, 3)
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []
    assert any('baseline' in r.getMessage() for r in caplog.records)


def test_a_current_context_that_cannot_be_read_is_a_warning(caplog):
    class Broken(FakeBackend):
        def read_driver(self):
            raise ValueError('the driver answered nothing')

    render_backend.activate(Broken(key=5))
    with caplog.at_level(logging.WARNING, logger='OpenGLContext.render.capabilities'):
        RenderCapabilities.detect()
    assert 'baseline' in caplog.text
