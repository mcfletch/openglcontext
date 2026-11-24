"""Render targets, fences and timer queries on OpenGL ES; see :mod:`OpenGLContext.render.targets`.

ES 3 reads no depth with ``glReadPixels`` and has no ``GL_TIME_ELAPSED`` query; the kit reads depth
through the backend's depth probe and makes no timer queries.
"""
from __future__ import annotations

from OpenGL import GLES3

from OpenGLContext.backends.common.targets import TargetKit
from OpenGLContext.backends.gles import depthprobe, resources

__all__ = ['KIT']

#: The target objects over ``OpenGL.GLES3``.
KIT = TargetKit(GLES3, resources.KIT, es=True, depth_probe=depthprobe.DepthProbe)
