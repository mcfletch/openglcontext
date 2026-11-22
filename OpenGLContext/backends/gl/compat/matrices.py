"""The matrix stacks of the fixed-function pipeline; see :mod:`OpenGLContext.render.compat`."""
from __future__ import annotations

from typing import Any

import numpy as np
from OpenGL import GL
from OpenGL.error import GLError

from OpenGLContext.render.compat import MatrixStack

__all__ = [
    'get_matrix',
    'load_identity',
    'load_matrix',
    'matrix_mode',
    'mult_matrix',
    'orthographic',
    'pop_matrix',
    'push_matrix',
    'rotate',
    'scale',
    'translate',
]

_MODES = {
    MatrixStack.MODELVIEW: GL.GL_MODELVIEW,
    MatrixStack.PROJECTION: GL.GL_PROJECTION,
    MatrixStack.TEXTURE: GL.GL_TEXTURE,
}
_MATRICES = {
    MatrixStack.MODELVIEW: GL.GL_MODELVIEW_MATRIX,
    MatrixStack.PROJECTION: GL.GL_PROJECTION_MATRIX,
    MatrixStack.TEXTURE: GL.GL_TEXTURE_MATRIX,
}
#: The current-matrix query for each matrix mode the API reports.
_CURRENT = {mode: _MATRICES[stack] for stack, mode in _MODES.items()}


def matrix_mode(stack: MatrixStack) -> None:
    GL.glMatrixMode(_MODES[stack])


def load_identity() -> None:
    GL.glLoadIdentity()


def load_matrix(matrix: Any) -> None:
    if matrix.dtype == np.float32:
        GL.glLoadMatrixf(matrix)
    else:
        GL.glLoadMatrixd(np.asarray(matrix, dtype=np.float64))


def mult_matrix(matrix: Any) -> None:
    if matrix.dtype == np.float32:
        GL.glMultMatrixf(matrix)
    else:
        GL.glMultMatrixd(np.asarray(matrix, dtype=np.float64))


def push_matrix() -> Any:
    try:
        GL.glPushMatrix()
    except GLError:
        # The stack is full: the matrix is held here and put back by pop_matrix.
        return GL.glGetDoublev(_CURRENT[int(GL.glGetIntegerv(GL.GL_MATRIX_MODE))])
    return None


def pop_matrix(token: Any = None) -> None:
    if token is None:
        GL.glPopMatrix()
    else:
        GL.glLoadMatrixd(token)


def get_matrix(stack: MatrixStack, double: bool = True) -> Any:
    return (GL.glGetDoublev if double else GL.glGetFloatv)(_MATRICES[stack])


def translate(x: float, y: float, z: float) -> None:
    GL.glTranslated(x, y, z)


def rotate(degrees: float, x: float, y: float, z: float) -> None:
    GL.glRotated(degrees, x, y, z)


def scale(x: float, y: float, z: float) -> None:
    GL.glScaled(x, y, z)


def orthographic(left: float, right: float, bottom: float, top: float, near: float, far: float) -> None:
    GL.glOrtho(left, right, bottom, top, near, far)
