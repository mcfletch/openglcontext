"""The OpenGL ES backend object."""
from __future__ import annotations

from typing import Any

from OpenGL import GLES3, platform

from OpenGLContext.backends.common.driver import LIMITS, text
from OpenGLContext.render.capabilities import DriverReport

__all__ = ['GLESBackend']


class GLESBackend:
    """OpenGL ES 3, reached through ``OpenGL.GLES3``."""

    api = 'gles'

    def context_key(self) -> Any:
        """The handle of the ES context current on this thread, or None."""
        try:
            return platform.GetCurrentContext() or None
        except Exception:  # noqa: BLE001 asked before PyOpenGL has a platform; there is no context to name
            return None

    def read_driver(self) -> DriverReport:
        """The current context's version, shading-language version, extensions and limits."""
        version = GLES3.glGetString(GLES3.GL_VERSION)
        if not version:
            raise ValueError('no ES context is current')
        limits: dict[str, int] = {}
        for name, constant in LIMITS:
            try:
                limits[name] = int(GLES3.glGetIntegerv(getattr(GLES3, constant)))
            except Exception:  # noqa: BLE001 a limit the API does not define stays unreported
                continue
        try:
            glsl = GLES3.glGetString(GLES3.GL_SHADING_LANGUAGE_VERSION)
        except Exception:  # noqa: BLE001 older contexts do not answer; the version implies it
            glsl = None
        return DriverReport(version, tuple(self._extension_names()), glsl, limits)

    @staticmethod
    def _extension_names() -> list[str]:
        try:
            count = int(GLES3.glGetIntegerv(GLES3.GL_NUM_EXTENSIONS))
            listed = [text(GLES3.glGetStringi(GLES3.GL_EXTENSIONS, i)) for i in range(count)]
        except Exception:  # noqa: BLE001 a context without indexed extension names lists them in one string
            listed = text(GLES3.glGetString(GLES3.GL_EXTENSIONS)).split()
        return [name for name in listed if name]
