"""Keeping the GL context a thread has current while wgpu looks for adapters

wgpu finds adapters on every backend it has, and its OpenGL one is EGL.  Where
the calling thread has a GLX context current, EGL refuses to bind there
(``EGL_BAD_ACCESS``), and wgpu aborts the process -- while it looks for
adapters, and again as an OpenGL adapter is released, which happens whenever
Python collects one.  Where the thread has an EGL context current, wgpu leaves it with none.
:func:`enumerate_adapters` and :func:`request_adapter`
look with no GL context current, make the one that was current again, and keep each OpenGL adapter for the life of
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


def _egl() -> Any:
    """PyOpenGL's EGL binding, or None where this machine or platform has no EGL."""
    try:
        from OpenGLContext.backends.windowing.egl import EGL  # noqa: PLC0415 imports libEGL, which a machine may not have
        return EGL if bool(EGL.eglGetCurrentContext) else None
    except Exception:  # noqa: BLE001 no libEGL, or a PyOpenGL platform with no EGL
        log.debug('no EGL here', exc_info=True)
        return None


@contextmanager
def _glx_released() -> Iterator[None]:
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


@contextmanager
def _egl_released() -> Iterator[None]:
    """No EGL context current for the body; the one that was, and the API it is of, current again afterwards."""
    egl = _egl()
    context = egl.eglGetCurrentContext() if egl is not None else None
    if not context:
        yield
        return
    # A thread has a current context for each API EGL binds, and wgpu binds the one it draws with.
    api, display = egl.eglQueryAPI(), egl.eglGetCurrentDisplay()
    draw, read = egl.eglGetCurrentSurface(egl.EGL_DRAW), egl.eglGetCurrentSurface(egl.EGL_READ)
    egl.eglMakeCurrent(display, egl.EGL_NO_SURFACE, egl.EGL_NO_SURFACE, egl.EGL_NO_CONTEXT)
    try:
        yield
    finally:
        egl.eglBindAPI(api)
        egl.eglMakeCurrent(display, draw, read, context)


@contextmanager
def gl_released() -> Iterator[None]:
    """No GLX or EGL context current for the body; the one that was, current again afterwards."""
    with _glx_released(), _egl_released():
        yield


def enumerate_adapters(wgpu: Any) -> list[Any]:
    """Every adapter wgpu offers, safe to drop whatever GL context the thread holds."""
    with gl_released():
        return [_kept(adapter) for adapter in wgpu.gpu.enumerate_adapters_sync()]


def request_adapter(wgpu: Any, **options: Any) -> Any:
    """The adapter wgpu gives for ``options``, those of ``wgpu.gpu.request_adapter_sync``, safe to drop as those of :func:`enumerate_adapters` are."""
    with gl_released():
        return _kept(wgpu.gpu.request_adapter_sync(**options))


def _kept(adapter: Any) -> Any:
    """``adapter``, never released where it is an OpenGL one: that aborts with a GLX context current."""
    if adapter.info.get('backend_type') in GL_BACKENDS:
        ctypes.pythonapi.Py_IncRef(ctypes.py_object(adapter))
    return adapter
