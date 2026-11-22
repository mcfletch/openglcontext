"""Draws on OpenGL ES; see :mod:`OpenGLContext.render.draws`."""
from __future__ import annotations

from OpenGL import GLES3

from OpenGLContext.backends.common.draws import DrawKit
from OpenGLContext.backends.gles import resources

__all__ = ['KIT']

#: The draw verbs and meshes over ``OpenGL.GLES3``.
KIT = DrawKit(GLES3, resources.KIT)
