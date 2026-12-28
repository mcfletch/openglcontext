"""A fourth graphics API for the registry's tests: a backend and a window system that draw nothing.

``fake4`` is device-driven: it has no GL context to name, so its backend answers
``drives_current_context`` False and its lifecycle calls do nothing.  Its window
system makes no window and no GL context.  :func:`registered` puts both in the
registries for the length of a test.
"""
from __future__ import annotations

import contextlib
import weakref
from collections.abc import Iterator
from typing import Any

from OpenGLContext import plugins
from OpenGLContext.render import api as render_api
from OpenGLContext.render.device import DeviceUnavailable
from OpenGLContext.windowsystem.base import WindowSystem

NAME = 'fake4'


class FakeBackend:
    """A backend of an API that is driven through a device and has no current context."""

    api = NAME
    drives_current_context = False

    def __init__(self) -> None:
        self.forgotten: list[Any] = []
        self.passes: weakref.WeakKeyDictionary[Any, Any] = weakref.WeakKeyDictionary()

    def context_key(self) -> Any:
        return None

    def read_driver(self) -> Any:
        raise DeviceUnavailable('the fake4 backend has no driver report')

    def bind_context(self, handle: Any) -> None:
        pass

    def release_current_context(self) -> bool:
        return False

    def forget_context(self, handle: Any) -> None:
        self.forgotten.append(handle)

    def drawing_pass(self, context: Any, create: bool = True) -> Any:
        held = self.passes.get(context)
        if held is None and create:
            held = self.passes[context] = FakePass()
        return held


class FakePass:
    """What draws a frame of a fake4 context: counts the frames it was asked for."""

    def __init__(self) -> None:
        self.frames = 0

    def __call__(self, context: Any) -> Any:
        self.frames += 1
        return self


class FakeWindowSystem(WindowSystem):
    """A window system for fake4: no window, no GL context, a fixed size."""

    name = NAME
    apis = frozenset([NAME])
    offscreen = True
    drawsWithGL = False

    def open(self, definition: Any, parent: Any = None) -> bool:
        self.window = object()
        return True

    def release(self) -> None:
        self.window = None

    def makeCurrent(self) -> Any:
        return None

    def glHandle(self) -> Any:
        return None

    def swap(self) -> None:
        pass

    def drawableSize(self) -> tuple[int, int]:
        return (16, 16)


class GLOnlyWindowSystem(FakeWindowSystem):
    """A window system that, like a GL toolkit, makes desktop OpenGL contexts only."""

    name = 'gl-only'
    apis = WindowSystem.apis


@contextlib.contextmanager
def registered(name: str = NAME, **named: Any) -> Iterator[plugins.RenderAPI]:
    """``fake4`` registered as a render API, and its window system as a window system, until the block ends."""
    api = plugins.RenderAPI(name, 'tests.helpers.fake_render_api.FakeBackend', **named)
    system = plugins.WindowSystem(NAME, 'tests.helpers.fake_render_api.FakeWindowSystem')
    try:
        yield api
    finally:
        plugins.RenderAPI.registry.remove(api)
        plugins.WindowSystem.registry.remove(system)
        render_api.forget(name)
