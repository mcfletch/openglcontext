"""The depth probe on OpenGL ES; see :mod:`OpenGLContext.render.depthprobe`."""
from __future__ import annotations

from typing import Any, ClassVar

from OpenGL import GLES3

from OpenGLContext.backends.common import depthprobe as common
from OpenGLContext.backends.gles import shaders

__all__ = ['DepthProbe']


class DepthProbe(common.DepthProbe):
    """Samples depth texels into colour pixels that can be read back, over ``OpenGL.GLES3``."""

    api: ClassVar[Any] = GLES3
    shaders: ClassVar[Any] = shaders
