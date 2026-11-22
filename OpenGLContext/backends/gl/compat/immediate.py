"""Immediate-mode vertices and arrays in client memory; see :mod:`OpenGLContext.render.compat`."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Optional

import numpy as np
from OpenGL import GL

from OpenGLContext.render.compat import ArrayKind, Primitive

__all__ = [
    'disable_arrays',
    'draw_arrays',
    'draw_elements',
    'draw_immediate',
    'interleaved_arrays',
    'set_array',
]

_PRIMITIVES = {
    Primitive.POINTS: GL.GL_POINTS,
    Primitive.LINES: GL.GL_LINES,
    Primitive.LINE_LOOP: GL.GL_LINE_LOOP,
    Primitive.LINE_STRIP: GL.GL_LINE_STRIP,
    Primitive.TRIANGLES: GL.GL_TRIANGLES,
    Primitive.TRIANGLE_STRIP: GL.GL_TRIANGLE_STRIP,
    Primitive.TRIANGLE_FAN: GL.GL_TRIANGLE_FAN,
    Primitive.QUADS: GL.GL_QUADS,
    Primitive.QUAD_STRIP: GL.GL_QUAD_STRIP,
    Primitive.POLYGON: GL.GL_POLYGON,
}
_CAPABILITIES = {
    ArrayKind.VERTEX: GL.GL_VERTEX_ARRAY,
    ArrayKind.NORMAL: GL.GL_NORMAL_ARRAY,
    ArrayKind.COLOR: GL.GL_COLOR_ARRAY,
    ArrayKind.TEXCOORD: GL.GL_TEXTURE_COORD_ARRAY,
}
#: Values to a vertex where the caller names none.
_COMPONENTS = {ArrayKind.VERTEX: 3, ArrayKind.COLOR: 3, ArrayKind.TEXCOORD: 2}
_POINTERS = {
    ArrayKind.VERTEX: GL.glVertexPointer,
    ArrayKind.COLOR: GL.glColorPointer,
    ArrayKind.TEXCOORD: GL.glTexCoordPointer,
}
_INDEX_TYPES = {np.dtype(np.uint8): GL.GL_UNSIGNED_BYTE, np.dtype(np.uint16): GL.GL_UNSIGNED_SHORT}
_VERTEX: dict[int, Callable[..., None]] = {2: GL.glVertex2f, 3: GL.glVertex3f}
_COLOR: dict[int, Callable[..., None]] = {3: GL.glColor3f, 4: GL.glColor4f}


def draw_immediate(
    primitive: Primitive, positions: Any, normals: Any = None, colors: Any = None, texcoords: Any = None,
) -> None:
    rows = np.asarray(positions).tolist()
    if not rows:
        return
    vertex = _VERTEX[len(rows[0])]
    # Per-vertex attributes are read in step with the positions; a single row is set once.
    normal = _attribute(normals, GL.glNormal3f)
    colour = _attribute(colors, _COLOR.get(_width(colors)) if colors is not None else None)
    texcoord = _attribute(texcoords, GL.glTexCoord2f)
    GL.glBegin(_PRIMITIVES[primitive])
    try:
        if normal is None and colour is None and texcoord is None:
            for row in rows:
                vertex(*row)
        else:
            attributes = [stepper for stepper in (normal, colour, texcoord) if stepper is not None]
            for index, row in enumerate(rows):
                for call, values in attributes:
                    call(*values[index])
                vertex(*row)
    finally:
        GL.glEnd()


def _width(values: Any) -> int:
    array = np.asarray(values)
    return int(array.shape[-1])


def _attribute(values: Any, call: Any) -> Optional[tuple[Any, list[Any]]]:
    """``(call, rows)`` for per-vertex ``values``; None for no values, or for a single row, which is set now."""
    if values is None:
        return None
    array = np.asarray(values)
    if array.ndim == 1:
        call(*array.tolist())
        return None
    return call, array.tolist()


def set_array(kind: ArrayKind, data: Any, components: Optional[int] = None, stride: int = 0, double: bool = False) -> None:
    kind_type = GL.GL_DOUBLE if double else GL.GL_FLOAT
    if kind is ArrayKind.NORMAL:
        GL.glNormalPointer(kind_type, stride, data)
    else:
        _POINTERS[kind](components or _COMPONENTS[kind], kind_type, stride, data)
    GL.glEnableClientState(_CAPABILITIES[kind])


def disable_arrays(*kinds: ArrayKind) -> None:
    for kind in kinds:
        GL.glDisableClientState(_CAPABILITIES[kind])


def draw_arrays(primitive: Primitive, first: int, count: int) -> None:
    GL.glDrawArrays(_PRIMITIVES[primitive], first, count)


def draw_elements(primitive: Primitive, indices: Any, count: Optional[int] = None) -> None:
    dtype = getattr(indices, 'dtype', None)
    index_type = _INDEX_TYPES.get(dtype, GL.GL_UNSIGNED_INT)
    GL.glDrawElements(_PRIMITIVES[primitive], indices.size if count is None else count, index_type, indices)


def interleaved_arrays(layout: str, data: Any) -> None:
    GL.glInterleavedArrays(getattr(GL, 'GL_' + layout), 0, data)
