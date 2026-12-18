"""Octahedral coding of unit vectors, for the G-buffer's normal attachment.

A unit vector goes to two numbers in [-1, 1]: the sphere is folded onto an octahedron and the octahedron
unfolded to a square (Cigolle et al., "A Survey of Efficient Representations for Independent Unit
Vectors", JCGT 2014). Two components are 4 bytes in RG16F or RG16_SNORM against RGB8's 3, with an angular
error of about 0.015 degrees mean for RG16F and 0.0013 for RG16_SNORM, against RGB8's 0.17.

The codes are sampled with nearest filtering only: filtering across the square's folds gives
directions that belong to neither texel.

``shaders/_octahedral_inc.glsl`` holds the same arithmetic for the shaders; this module is the
reference the tests hold it to and what a caller working a normal out on the CPU uses.
"""
from __future__ import annotations

import numpy as np

__all__ = ['encode', 'decode', 'through_half', 'through_snorm16', 'angular_error_degrees']

_SNORM16 = 32767.0


def _fold(code: np.ndarray) -> np.ndarray:
    """The reflection of the octahedron's lower half into the square's corners (an involution)."""
    sign = np.where(code >= 0.0, 1.0, -1.0)
    folded: np.ndarray = (1.0 - np.abs(code[..., ::-1])) * sign
    return folded


def encode(normals: np.ndarray) -> np.ndarray:
    """Each row of ``normals`` (N by 3, not necessarily unit length) as a row of two codes in [-1, 1]."""
    n = np.asarray(normals, dtype='d')
    n = n / np.abs(n).sum(axis=-1, keepdims=True)
    code = n[..., :2]
    return np.asarray(np.where(n[..., 2:3] >= 0.0, code, _fold(code)), dtype='d')


def decode(codes: np.ndarray) -> np.ndarray:
    """Each row of ``codes`` (N by 2) as a unit vector."""
    code = np.asarray(codes, dtype='d')
    z = 1.0 - np.abs(code).sum(axis=-1, keepdims=True)
    xy = np.where(z >= 0.0, code, _fold(code))
    n = np.concatenate([xy, z], axis=-1)
    return np.asarray(n / np.linalg.norm(n, axis=-1, keepdims=True), dtype='d')


def through_half(codes: np.ndarray) -> np.ndarray:
    """``codes`` as an RG16F attachment holds them."""
    return np.asarray(codes, dtype='e').astype('d')


def through_snorm16(codes: np.ndarray) -> np.ndarray:
    """``codes`` as an RG16_SNORM attachment holds them: the nearest of 32767 steps each way."""
    scaled = np.clip(np.asarray(codes, dtype='d'), -1.0, 1.0) * _SNORM16
    return np.asarray(np.rint(scaled) / _SNORM16, dtype='d')


def angular_error_degrees(expected: np.ndarray, actual: np.ndarray) -> np.ndarray:
    """The angle in degrees between each row of ``expected`` and the same row of ``actual``."""
    a = np.asarray(expected, dtype='d')
    b = np.asarray(actual, dtype='d')
    a = a / np.linalg.norm(a, axis=-1, keepdims=True)
    b = b / np.linalg.norm(b, axis=-1, keepdims=True)
    # the chord's half-length keeps the precision arccos loses near zero
    chord = np.linalg.norm(a - b, axis=-1)
    return np.asarray(np.degrees(2.0 * np.arcsin(np.clip(chord / 2.0, 0.0, 1.0))), dtype='d')
