"""RGB pixel read-back for a run of the suite on OpenGL ES.

Many of the suite's render tests read the colour buffer with
``glReadPixels(..., GL_RGB, GL_UNSIGNED_BYTE)``, which desktop GL answers for
any colour buffer and ES answers only as ``GL_RGBA``.  When a run is made with
``OPENGLCONTEXT_API=gles`` the plugin installs :func:`install`, which answers
those two reads by reading RGBA and dropping the alpha, so the tests measure the
engine on ES and not their own helpers.  Nothing in the engine calls it: the
engine reads pixels through the :mod:`OpenGLContext.render.targets` reads.
"""
from __future__ import annotations

import functools
from typing import Any

import numpy as np
from OpenGL.error import GLError

from OpenGLContext.render.capabilities import RenderCapabilities

__all__ = ['install', 'installed']

_ORIGINAL: list[Any] = []


def installed() -> bool:
    """Whether :func:`install` has replaced ``OpenGL.GL.glReadPixels``."""
    return bool(_ORIGINAL)


def _reads_floats() -> bool:
    """Whether the colour buffer being read can be read as floats.

    A fixed-point colour buffer has no float read on ES: the driver sets
    ``GL_INVALID_OPERATION``, which PyOpenGL raises only where error checking
    reports it, so the buffer's own read type applies instead.
    """
    from OpenGL import GL  # noqa: PLC0415 importing this module needs no desktop OpenGL

    try:
        return int(GL.glGetIntegerv(GL.GL_IMPLEMENTATION_COLOR_READ_TYPE)) == int(GL.GL_FLOAT)
    except GLError:
        return False


def install() -> None:
    """Make ``OpenGL.GL.glReadPixels`` answer RGB reads on an ES context."""
    from OpenGL import GL  # noqa: PLC0415 importing this module needs no desktop OpenGL

    if _ORIGINAL:
        return
    real = GL.glReadPixels
    _ORIGINAL.append(real)

    @functools.wraps(real)
    def glReadPixels(x: int, y: int, width: int, height: int, format: Any = None,
                     type: Any = None, *args: Any, **named: Any) -> Any:
        wanted_rgb = int(format) == int(GL.GL_RGB) if format is not None else False
        floats = type is not None and int(type) == int(GL.GL_FLOAT)
        if (wanted_rgb and not args and 'array' not in named
                and RenderCapabilities.detect().api == 'gles'
                and type is not None
                and int(type) in (int(GL.GL_UNSIGNED_BYTE), int(GL.GL_FLOAT))):
            if floats and _reads_floats():
                try:
                    wide = np.frombuffer(
                        real(x, y, width, height, GL.GL_RGBA, GL.GL_FLOAT),
                        dtype=np.float32).reshape(height, width, 4)
                    return np.ascontiguousarray(wide[..., :3])
                except GLError:
                    pass
            rgba = np.frombuffer(
                real(x, y, width, height, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE),
                dtype=np.uint8).reshape(height, width, 4)
            rgb = np.ascontiguousarray(rgba[..., :3])
            if floats:
                return rgb.astype(np.float32) / 255.0
            output = named.get('outputType', bytes)
            return rgb if output is None else rgb.tobytes()
        return real(x, y, width, height, format, type, *args, **named)

    GL.glReadPixels = glReadPixels
