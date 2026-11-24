"""The depth probe on desktop OpenGL; see :mod:`OpenGLContext.render.depthprobe`."""
from __future__ import annotations

from typing import Any, ClassVar

from OpenGL import GL

from OpenGLContext.backends.common import depthprobe as common
from OpenGLContext.backends.gl import shaders

__all__ = ['DepthProbe']


class DepthProbe(common.DepthProbe):
    """Samples depth texels into colour pixels that can be read back, over ``OpenGL.GL``."""

    api: ClassVar[Any] = GL
    shaders: ClassVar[Any] = shaders
