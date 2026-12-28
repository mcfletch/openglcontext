"""Matrices derived from a modelview, on NumPy alone."""
from __future__ import annotations

import numpy as np
import numpy.typing as npt

__all__ = ['normal_matrix']


def normal_matrix(modelview: npt.NDArray[np.float32]) -> npt.NDArray[np.float32]:
    """Inverse-transpose of a modelview's upper-left 3x3 (the normal matrix).

    Computed as the cofactor matrix / determinant directly, avoiding a
    ``np.linalg.inv`` (LAPACK) call per shape per frame -- ~3x faster, which
    matters for high-node-count scenes (CAD assemblies, skinned characters).
    Falls back to the plain 3x3 for a singular (degenerate) transform.
    """
    a = modelview.tolist()
    (a00, a01, a02) = a[0][0], a[0][1], a[0][2]
    (a10, a11, a12) = a[1][0], a[1][1], a[1][2]
    (a20, a21, a22) = a[2][0], a[2][1], a[2][2]
    c00 = a11 * a22 - a12 * a21
    c01 = a12 * a20 - a10 * a22
    c02 = a10 * a21 - a11 * a20
    det = a00 * c00 + a01 * c01 + a02 * c02
    if -1e-12 < det < 1e-12:
        return np.ascontiguousarray(modelview[:3, :3], dtype='f')
    inv = 1.0 / det
    # Row-major cofactor matrix already equals adjugate-transpose, so cofactor/det
    # is exactly inv(M).T -- the normal matrix.
    return np.array((
        (c00 * inv, c01 * inv, c02 * inv),
        ((a02 * a21 - a01 * a22) * inv, (a00 * a22 - a02 * a20) * inv, (a01 * a20 - a00 * a21) * inv),
        ((a01 * a12 - a02 * a11) * inv, (a02 * a10 - a00 * a12) * inv, (a00 * a11 - a01 * a10) * inv),
    ), dtype='f')
