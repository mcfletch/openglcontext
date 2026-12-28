"""What more than one test module takes from ``tests/unit/backends/test_render_backend.py``."""

import pytest
from contextlib import contextmanager

from OpenGLContext.render import backend as render_backend, capabilities
from OpenGLContext.render.capabilities import DriverReport


class FakeBackend:
    drives_current_context = True

    def __init__(self, api='gl', key=7, version='4.6 Mesa', **limits):
        self.api = api
        self.key = key
        self.version = version
        self.limits = limits
        self.reads = 0

    def context_key(self):
        return self.key

    def read_driver(self):
        self.reads += 1
        return DriverReport(self.version, ('GL_KHR_debug',), None, self.limits)


@contextmanager
def no_open_activation():
    """Run the body with no activation open in the process, then put back the ones that were.

    A test that builds a context and does not close it leaves an activation that answers for every
    thread of the process until the context is collected, so a test of what the backend is with
    nothing activated cannot assume the process starts that way.
    """
    thread_activation = getattr(render_backend._local, 'activation', None)
    with render_backend._entered_lock:
        entered = list(render_backend._entered)
        newest = render_backend._newest
        render_backend._entered[:] = []
        render_backend._newest = None
    render_backend._local.activation = None
    try:
        yield
    finally:
        render_backend._local.activation = thread_activation
        with render_backend._entered_lock:
            render_backend._entered[:] = entered
            render_backend._newest = newest


@pytest.fixture(autouse=True)
def clean_activation():
    capabilities.reset_detected()
    with no_open_activation():
        yield
    render_backend._local.activation = None
    capabilities.reset_detected()
