"""The extension names a desktop context lists; see :class:`~OpenGLContext.extensionmanager.ExtensionManager`."""
from __future__ import annotations

from OpenGL import GL

from OpenGLContext.backends.common.driver import extension_names

__all__ = ['list_extensions', 'list_glu_extensions']


def list_extensions() -> list[bytes]:
    """The names of the extensions the current context lists, as bytes."""
    return [name.encode('latin-1') for name in extension_names(GL)]


def list_glu_extensions() -> list[bytes]:
    """The names of the extensions the GLU library lists, empty where GLU is not installed."""
    from OpenGL.GLU import GLU_EXTENSIONS, gluGetString  # noqa: PLC0415 GLU is loaded only for a caller that asks

    if not bool(gluGetString):
        return []
    names: list[bytes] = gluGetString(GLU_EXTENSIONS).split()
    return names
