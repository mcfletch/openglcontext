"""What the GL and WebGPU volume passes share of a ray march (no GL, no wgpu)

The box a volume is drawn as, the constants of the march, and the members of the uniform block a plan's program reads
(:func:`block_fields`).  :mod:`OpenGLContext.passes.volumepass` draws the march through GL and
:mod:`OpenGLContext.passes.device.volumedrawer` through WebGPU.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.render.device import UniformField, UniformType

__all__ = ['CUBE', 'FLAT', 'MAX_LIGHTS', 'MAX_STEPS', 'STEP', 'block_fields', 'box_corners', 'box_size']

#: The lights a volume program has slots for.
MAX_LIGHTS = 8
#: The most samples one ray takes.
MAX_STEPS = 2048
#: Voxels between samples along a ray.
STEP = 0.5
#: The size a zero dimension is drawn at, as a share of the largest: a volume
#: with one zero dimension is drawn as a plane (19775-1, 41.3.2).
FLAT = 1e-4

#: The unit cube's twelve triangles, wound counter-clockwise seen from outside.
CUBE = np.array([
    # -x, +x
    (-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, -1, -1), (-1, 1, 1), (-1, 1, -1),
    (1, -1, -1), (1, 1, 1), (1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1),
    # -y, +y
    (-1, -1, -1), (1, -1, 1), (-1, -1, 1), (-1, -1, -1), (1, -1, -1), (1, -1, 1),
    (-1, 1, -1), (-1, 1, 1), (1, 1, 1), (-1, 1, -1), (1, 1, 1), (1, 1, -1),
    # -z, +z
    (-1, -1, -1), (-1, 1, -1), (1, 1, -1), (-1, -1, -1), (1, 1, -1), (1, -1, -1),
    (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, -1, 1), (1, 1, 1), (-1, 1, 1),
], np.float32) * 0.5

#: The members every volume program's block has, in order, with their types.
_COMMON: tuple[tuple[str, UniformType], ...] = (
    ('uModelView', UniformType.MAT4), ('uProjection', UniformType.MAT4),
    ('uInverseModelView', UniformType.MAT4), ('uInverseProjection', UniformType.MAT4),
    ('uDimensions', UniformType.VEC3), ('uVoxels', UniformType.VEC3),
    ('uViewport', UniformType.VEC4), ('uHasSceneDepth', UniformType.BOOL),
    ('uStep', UniformType.FLOAT), ('uMaxSteps', UniformType.INT),
    ('hdrOutput', UniformType.BOOL), ('objectId', UniformType.UINT),
    ('uPickPass', UniformType.BOOL))

#: The styles' uniform types.
_STYLE_TYPES = {'float': UniformType.FLOAT, 'int': UniformType.INT, 'uint': UniformType.UINT,
                'vec3': UniformType.VEC3, 'vec4': UniformType.VEC4}


def box_size(dimensions: Sequence[float]) -> Optional[np.ndarray]:
    """The size a volume's box is drawn at: a zero dimension made :data:`FLAT`
    of the largest; None where every dimension is zero"""
    size = np.abs(np.asarray([float(value) for value in dimensions], np.float64))
    largest = float(size.max()) if size.size else 0.0
    if not largest > 0.0 or not np.isfinite(largest):
        return None
    found: np.ndarray = np.where(size > 0.0, size, largest * FLAT)
    return found


def box_corners(dimensions: Sequence[float]) -> np.ndarray:
    """The box's triangles' corners, ``(36, 3)``, ``dimensions`` across"""
    size = box_size(dimensions)
    if size is None:
        return np.zeros((0, 3), np.float32)
    corners: np.ndarray = (CUBE * size).astype(np.float32)
    return corners


def block_fields(plan: Any) -> list[UniformField]:
    """The members of a plan's block: those every volume has, then the styles' values."""
    fields = [UniformField(name, kind) for name, kind in _COMMON]
    fields += [UniformField(name, _STYLE_TYPES[kind], max(1, length))
               for name, (kind, length) in plan.uniforms.items()]
    return fields
