"""The extension names a desktop context lists; see :class:`~OpenGLContext.extensionmanager.ExtensionManager`."""
from __future__ import annotations

from OpenGL import GL

from OpenGL.error import Error
from OpenGLContext.backends.common.driver import extension_names

__all__ = ['list_extensions', 'list_glu_extensions']


def list_extensions() -> list[bytes]:
    """The names of the extensions the current context lists, as bytes."""
    return [name.encode('latin-1') for name in extension_names(GL, Error)]


def list_glu_extensions() -> list[bytes]:
    """The names of the extensions the GLU library lists, empty where GLU is not installed."""
    from OpenGL.GLU import GLU_EXTENSIONS, gluGetString  # noqa: PLC0415 GLU is loaded only for a caller that asks

    if not bool(gluGetString):
        return []
    names: list[bytes] = gluGetString(GLU_EXTENSIONS).split()
    # Microsoft's GLU answers an empty string and leaves INVALID_ENUM in the context's error flag, which the next checked GL call would raise.
    # An implementation holds one flag of each kind, so a few reads empty them; the bound covers a lost context, which reports its error on every read.
    for _ in range(8):
        if GL.glGetError() == GL.GL_NO_ERROR:
            break
    return names
