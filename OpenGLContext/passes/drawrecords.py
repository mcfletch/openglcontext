"""The matrices of a run of draws, worked out together.

A pass that draws shapes one at a time needs a modelview and a normal matrix for each.  Working them out
inside each draw costs a NumPy conversion and a Python solve per shape; here they are made for every shape
of the run in a few NumPy calls and read back by row.  The records hold arrays and no API object, so a GL,
GLES or WebGPU backend consumes them alike.

A :class:`DrawRecords` is made for the matrices of the draws a pass is about to make
(``SceneShaderProgram.set_draw_records``) and found again by the matrix object a draw is given
(:meth:`DrawRecords.row_of`): the pass keeps the matrices alive while it draws them, so an object stands
for its row.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Optional

import numpy as np

__all__ = ['DrawRecords']

#: A 3 by 3 whose determinant is this small is taken as singular, as ``normal_matrix`` takes it.
_SINGULAR = 1e-12


class DrawRecords:
    """``modelview`` (n, 4, 4) and ``normal`` (n, 3, 3), both float32 and contiguous, for ``n`` matrices.

    A row of ``normal`` is the matrix ``OpenGLContext.render.matrices.normal_matrix`` answers for the
    same modelview: the cofactor matrix over the determinant of its upper 3 by 3, or that 3 by 3 itself
    where the determinant is singular.
    """

    __slots__ = ('exact', 'held', 'modelview', 'normal', 'previous', '_derived', '_rows', '_projection',
                 '_projection_bytes')

    def __init__(self, matrices: Sequence[Any], previous: Any = None) -> None:
        #: The matrices the rows were made from, kept so that their identities stay theirs.
        self.held: Any = matrices
        #: The modelview of each draw a frame ago, ``(n, 4, 4)`` float32, where the frame draws motion; else None.
        self.previous: Any = None if previous is None else np.ascontiguousarray(previous, dtype=np.float32)
        count = len(matrices)
        if count:
            #: The matrices as given, in the precision they were made in, for what is derived from them (a level of
            #: detail, a winding).
            self.exact = np.asarray(matrices).reshape(count, 4, 4)
            self.modelview = np.ascontiguousarray(self.exact, dtype=np.float32)
        else:
            self.exact = np.zeros((0, 4, 4))
            self.modelview = np.zeros((0, 4, 4), np.float32)
        self.normal = _normals(self.modelview)
        self._rows: dict[int, int] = {}
        for row, matrix in enumerate(matrices):
            self._rows[id(matrix)] = row  # noqa: OGC131 the records hold the matrices, so no id is reused while they are in use
        self._projection: Any = None
        self._projection_bytes: bytes = b''
        self._derived: dict[str, tuple[tuple[Any, ...], Any]] = {}

    @classmethod
    def of_stack(cls, matrices: Any) -> 'DrawRecords':
        """The records of the ``(n, 4, 4)`` array ``matrices``, for a pass that reads a draw's row by its position and
        does not look one up by matrix object.
        """
        stack = np.ascontiguousarray(np.asarray(matrices), dtype=np.float32).reshape(-1, 4, 4)
        records = cls.__new__(cls)
        records.held = stack
        records.previous = None
        records.exact = stack
        records.modelview = stack
        records.normal = _normals(stack)
        records._rows = {}
        records._projection = None
        records._projection_bytes = b''
        records._derived = {}
        return records

    def row_of(self, matrix: Any) -> Optional[int]:
        """The row made from ``matrix`` (the same object), or None for a matrix the records were not made from."""
        row = self._rows.get(id(matrix))  # noqa: OGC131 the records hold the matrices, so no id is reused while they are in use
        return row

    def derived(self, name: str, inputs: tuple[Any, ...], make: Callable[[], Any]) -> Any:
        """What ``make()`` answers for ``name``, worked out once for these records and ``inputs``

        An input is the same when it is the same object or an equal number.
        """
        held = self._derived.get(name)
        if held is not None and all(a is b or (isinstance(a, (int, float)) and a == b)
                                    for a, b in zip(held[0], inputs, strict=True)):
            return held[1]
        answer = make()
        self._derived[name] = (inputs, answer)
        return answer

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
    # Row i of the cofactors is the cross product of the other two rows, written out: np.cross costs more
    # in axis handling than it does in arithmetic for the 3-vectors of a few matrices.
    cofactors = np.empty_like(upper)
    for row, (a, b) in enumerate(((1, 2), (2, 0), (0, 1))):
        first, second = upper[:, a], upper[:, b]
        cofactors[:, row, 0] = first[:, 1] * second[:, 2] - first[:, 2] * second[:, 1]
        cofactors[:, row, 1] = first[:, 2] * second[:, 0] - first[:, 0] * second[:, 2]
        cofactors[:, row, 2] = first[:, 0] * second[:, 1] - first[:, 1] * second[:, 0]
    determinant = (upper[:, 0] * cofactors[:, 0]).sum(axis=1)
    singular = np.abs(determinant) < _SINGULAR
    divisor = np.where(singular, 1.0, determinant)
    solved = np.where(singular[:, None, None], upper, cofactors / divisor[:, None, None])
    return np.ascontiguousarray(solved, dtype=np.float32)
