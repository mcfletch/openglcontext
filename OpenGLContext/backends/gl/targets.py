"""Render targets, fences and timer queries on desktop OpenGL; see :mod:`OpenGLContext.render.targets`."""
from __future__ import annotations

from OpenGL import GL

from OpenGLContext.backends.common.targets import TargetKit
from OpenGLContext.backends.gl import depthprobe, resources

__all__ = ['KIT']

#: The target objects over ``OpenGL.GL``.
KIT = TargetKit(GL, resources.KIT, depth_probe=depthprobe.DepthProbe)
