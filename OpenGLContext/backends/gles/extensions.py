"""The extension names an OpenGL ES context lists; see :class:`~OpenGLContext.extensionmanager.ExtensionManager`."""
from __future__ import annotations

from typing import Any

from OpenGL import GLES3

from OpenGL.error import Error
from OpenGLContext.backends.common.driver import extension_names
from OpenGLContext.render.device import DeviceUnavailable

__all__ = ['list_extensions', 'list_glu_extensions', 'read_state']


def list_extensions() -> list[bytes]:
    """The names of the extensions the current context lists, as bytes."""
    return [name.encode('latin-1') for name in extension_names(GLES3, Error)]


def read_state() -> dict[str, Any]:
    """Raises :class:`~OpenGLContext.render.device.DeviceUnavailable`: the state tables name desktop GL's fixed-function state."""
    raise DeviceUnavailable('the state report names desktop GL state, which OpenGL ES does not have')


def list_glu_extensions() -> list[bytes]:
    """Empty: GLU is a desktop library."""
    return []
