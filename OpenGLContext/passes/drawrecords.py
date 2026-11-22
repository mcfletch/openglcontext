"""The matrices of a run of draws, worked out together.

A pass that draws shapes one at a time needs a modelview and a normal matrix for each.  Working them out
inside each draw costs a NumPy conversion and a Python solve per shape; here they are made for every shape
of the run in a few NumPy calls and read back by row.  The records hold arrays and no API object, so a GL,
GLES or WebGPU backend consumes them alike.

A :class:`DrawRecords` is made for the matrices of the draws a pass is about to make
(``VRML97ShaderProgram.set_draw_records``) and found again by the matrix object a draw is given
(:meth:`DrawRecords.row_of`): the pass keeps the matrices alive while it draws them, so an object stands
for its row.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Optional

import numpy as np

__all__ = ['DrawRecords']

#: A 3 by 3 whose determinant is this small is taken as singular, as ``normal_matrix`` takes it.
_SINGULAR = 1e-12


class DrawRecords:
    """``modelview`` (n, 4, 4) and ``normal`` (n, 3, 3), both float32 and contiguous, for ``n`` matrices.

    A row of ``normal`` is the matrix ``OpenGLContext.passes.shaderpass.normal_matrix`` answers for the
    same modelview: the cofactor matrix over the determinant of its upper 3 by 3, or that 3 by 3 itself
    where the determinant is singular.
    """

    __slots__ = ('held', 'modelview', 'normal', '_rows', '_projection', '_projection_bytes')

    def __init__(self, matrices: Sequence[Any]) -> None:
        #: The matrices the rows were made from, kept so that their identities stay theirs.
        self.held = matrices
        count = len(matrices)
        if count:
            self.modelview = np.ascontiguousarray(np.asarray(matrices), dtype=np.float32).reshape(count, 4, 4)
        else:
            self.modelview = np.zeros((0, 4, 4), np.float32)
        self.normal = _normals(self.modelview)
        self._rows: dict[int, int] = {}
        for row, matrix in enumerate(matrices):
            self._rows[id(matrix)] = row  # noqa: OGC131 the records hold the matrices, so no id is reused while they are in use
        self._projection: Any = None
        self._projection_bytes: bytes = b''

    def row_of(self, matrix: Any) -> Optional[int]:
        """The row made from ``matrix`` (the same object), or None for a matrix the records were not made from."""
        row = self._rows.get(id(matrix))  # noqa: OGC131 the records hold the matrices, so no id is reused while they are in use
        return row

    def projection_bytes(self, projection: Any) -> bytes:
        """The bytes of ``projection`` as float32, converted once for the draws that share the same object."""
        if projection is not self._projection:
            self._projection_bytes = np.ascontiguousarray(projection, dtype='f').tobytes()
            self._projection = projection
        return self._projection_bytes


def _normals(modelviews: np.ndarray) -> np.ndarray:
    """The normal matrix of each modelview: the cofactors of its upper 3 by 3 over their determinant."""
    count = len(modelviews)
    if not count:
        return np.zeros((0, 3, 3), np.float32)
    upper = modelviews[:, :3, :3].astype(np.float64)
    cofactors = np.empty_like(upper)
    cofactors[:, 0] = np.cross(upper[:, 1], upper[:, 2])
    cofactors[:, 1] = np.cross(upper[:, 2], upper[:, 0])
    cofactors[:, 2] = np.cross(upper[:, 0], upper[:, 1])
    determinant = np.einsum('ij,ij->i', upper[:, 0], cofactors[:, 0])
    singular = np.abs(determinant) < _SINGULAR
    divisor = np.where(singular, 1.0, determinant)
    solved = np.where(singular[:, None, None], upper, cofactors / divisor[:, None, None])
    return np.ascontiguousarray(solved, dtype=np.float32)
