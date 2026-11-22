"""EGL: contexts on a display, with or without a window; the binding PyOpenGL ships."""
from __future__ import annotations

from OpenGL import EGL
from OpenGL.EGL.devices import DeviceInfo, devices
from OpenGL.EGL.EXT.platform_base import eglGetPlatformDisplayEXT
from OpenGL.EGL.EXT.platform_device import EGL_PLATFORM_DEVICE_EXT

__all__ = ['DeviceInfo', 'EGL', 'EGL_PLATFORM_DEVICE_EXT', 'devices', 'eglGetPlatformDisplayEXT']
