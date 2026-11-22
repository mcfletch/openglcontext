"""The extension names an OpenGL ES context lists; see :class:`~OpenGLContext.extensionmanager.ExtensionManager`."""
from __future__ import annotations

from OpenGL import GLES3

from OpenGLContext.backends.common.driver import extension_names

__all__ = ['list_extensions', 'list_glu_extensions']


def list_extensions() -> list[bytes]:
    """The names of the extensions the current context lists, as bytes."""
    return [name.encode('latin-1') for name in extension_names(GLES3)]


def list_glu_extensions() -> list[bytes]:
    """Empty: GLU is a desktop library."""
    return []
