"""The OpenGL ES backend object."""
from __future__ import annotations

from typing import Any, Optional

from OpenGL import GLES3, platform
from OpenGL.error import GLError

from OpenGLContext.backends.common.family import FamilyBackend
from OpenGLContext.backends.gles import (
    depthprobe, draws, extensions, immediate, programs, resources, shaders, targets, uniforms,
)
from OpenGLContext.backends.gles.dialect import ShaderDialect
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import DeviceUnavailable

__all__ = ['GLESBackend']


class GLESBackend(FamilyBackend):
    """OpenGL ES 3, reached through ``OpenGL.GLES3``."""

    api = 'gles'

    read_state = staticmethod(extensions.read_state)

    @property
    def compat(self) -> Any:
        """Raises :class:`~OpenGLContext.render.device.DeviceUnavailable`: OpenGL ES has no fixed-function pipeline."""
        raise DeviceUnavailable(
            'OpenGL ES has no fixed-function pipeline; the compatibility profile is the gl backend only')

    def __init__(self) -> None:
        super().__init__(
            binding=GLES3, platform=platform, report_kind='ES', api_error=GLError,
            immediate=immediate, extensions=extensions, shaders=shaders, resources=resources, draws=draws,
            programs=programs, targets=targets, uniforms=uniforms, depthprobe=depthprobe)

    def translate_shader(self, source: str, stage: Optional[str] = None) -> str:
        """``source`` as an ES compiler takes it, for the current context's version and extensions."""
        return ShaderDialect.for_device(RenderCapabilities.detect()).translate(source, stage)
