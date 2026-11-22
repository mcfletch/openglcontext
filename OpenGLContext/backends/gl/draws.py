"""Draws on desktop OpenGL; see :mod:`OpenGLContext.render.draws`."""
from __future__ import annotations

from OpenGL import GL

from OpenGLContext.backends.common.draws import DrawKit
from OpenGLContext.backends.gl import resources

__all__ = ['KIT']

#: The draw verbs and meshes over ``OpenGL.GL``.
KIT = DrawKit(GL, resources.KIT)
