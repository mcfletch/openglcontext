"""Keeping wgpu's OpenGL backend away from a thread that holds a GLX context

wgpu finds adapters on every backend it has, and its OpenGL one is EGL.  Where
the calling thread has a GLX context current, EGL refuses to bind there
(``EGL_BAD_ACCESS``), and wgpu aborts the process -- while it looks for
adapters, and again as an OpenGL adapter is released, which happens whenever
Python collects one.  :func:`enumerate_adapters` and :func:`request_adapter`
look with no GLX context current, and keep each OpenGL adapter for the life of
the process.  Every adapter the engine or its tests use comes from one of them.
"""
from __future__ import annotations

import ctypes
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

log = logging.getLogger(__name__)

#: The ``backend_type`` values of the adapters of wgpu's OpenGL backend.
GL_BACKENDS = ('OpenGL', 'OpenGLES')


def _glx() -> Any:
    """PyOpenGL's GLX binding, or None where this machine or platform has no GLX."""
    try:
        from OpenGLContext.backends.windowing.glx import GLX  # noqa: PLC0415 imports libGL, which a machine may not have
        return GLX if bool(GLX.glXGetCurrentContext) else None
    except Exception:  # noqa: BLE001 no libGL, or a PyOpenGL platform with no GLX
        log.debug('no GLX here', exc_info=True)
        return None


def glx_is_current() -> bool:
    """Whether the calling thread has a GLX context current."""
    glx = _glx()
    return glx is not None and bool(glx.glXGetCurrentContext())


@contextmanager
def glx_released() -> Iterator[None]:
    """No GLX context current for the body; the one that was, current again afterwards."""
    glx = _glx()
    context = glx.glXGetCurrentContext() if glx is not None else None
    if not context:
        yield
        return
    display = glx.glXGetCurrentDisplay()
    draw, read = glx.glXGetCurrentDrawable(), glx.glXGetCurrentReadDrawable()
    glx.glXMakeContextCurrent(display, 0, 0, None)
    try:
        yield
    finally:
        glx.glXMakeContextCurrent(display, draw, read, context)


def enumerate_adapters(wgpu: Any) -> list[Any]:
    """Every adapter wgpu offers, safe to drop whatever GL context the thread holds."""
    with glx_released():
        return [_kept(adapter) for adapter in wgpu.gpu.enumerate_adapters_sync()]


def request_adapter(wgpu: Any, **options: Any) -> Any:
    """The adapter wgpu gives for ``options``, those of ``wgpu.gpu.request_adapter_sync``, safe to drop as those of :func:`enumerate_adapters` are."""
    with glx_released():
        return _kept(wgpu.gpu.request_adapter_sync(**options))


def _kept(adapter: Any) -> Any:
    """``adapter``, never released where it is an OpenGL one: that aborts with a GLX context current."""
    if adapter.info.get('backend_type') in GL_BACKENDS:
        ctypes.pythonapi.Py_IncRef(ctypes.py_object(adapter))
    return adapter
