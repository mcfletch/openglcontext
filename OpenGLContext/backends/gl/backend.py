"""The desktop OpenGL backend object."""
from __future__ import annotations

from OpenGL import GL, platform
from OpenGL.error import GLError

from OpenGLContext.backends.common.family import FamilyBackend
from OpenGLContext.backends.gl import (
    compat, depthprobe, dialect, draws, extensions, immediate, programs, resources, shaders, statereport, targets,
    uniforms,
)

__all__ = ['GLBackend']


class GLBackend(FamilyBackend):
    """Desktop OpenGL, reached through ``OpenGL.GL``."""

    api = 'gl'

    #: The fixed-function verbs of the compatibility profile; see :mod:`OpenGLContext.render.compat`.
    compat = compat.COMPAT

    translate_shader = staticmethod(dialect.translate)
    read_state = staticmethod(statereport.read_state)

    def __init__(self) -> None:
        super().__init__(
            binding=GL, platform=platform, report_kind='GL', api_error=GLError,
            immediate=immediate, extensions=extensions, shaders=shaders, resources=resources, draws=draws,
            programs=programs, targets=targets, uniforms=uniforms, depthprobe=depthprobe)
