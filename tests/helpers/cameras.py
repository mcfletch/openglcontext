"""Camera matrices as the engine lays them out: a row vector times the matrix (``clip = vertex @ projection``)."""
import math
from typing import Any

import numpy as np

#: The vertical field of view of :func:`view_matrices`, in radians.
FIELD_OF_VIEW = math.radians(60.0)


def perspective(fovy: float, aspect: float = 1.0, near: float = 0.1, far: float = 100.0,
                dtype: str = 'd') -> np.ndarray:
    """A perspective projection with a vertical field of view of ``fovy`` radians."""
    f = 1.0 / math.tan(fovy / 2.0)
    projection = np.zeros((4, 4), dtype=dtype)
    projection[0, 0] = f / aspect
    projection[1, 1] = f
    projection[2, 2] = (far + near) / (near - far)
    projection[2, 3] = -1.0
    projection[3, 2] = 2 * far * near / (near - far)
    return projection


def view_matrices(eye: Any = (0.0, 10.0, 20.0), target: Any = (0.0, 0.0, 0.0), viewport: Any = (0, 0, 800, 600),
                  fov: float = FIELD_OF_VIEW) -> tuple[np.ndarray, np.ndarray, Any]:
    """The view and projection matrices of a camera at ``eye`` looking at ``target``, and ``viewport`` as given.

    The view's up is +Y, so ``eye`` is not straight above or below ``target``.  The projection covers 0.5 to 500.
    """
    forward = np.asarray(target, 'd') - np.asarray(eye, 'd')
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, (0.0, 1.0, 0.0))
    right /= np.linalg.norm(right)
    up = np.cross(right, forward)
    view = np.identity(4)
    view[:3, 0] = right
    view[:3, 1] = up
    view[:3, 2] = -forward
    view[3, :3] = -np.array([np.dot(eye, right), np.dot(eye, up), np.dot(eye, -forward)])
    return view, perspective(fov, viewport[2] / viewport[3], 0.5, 500.0), viewport
