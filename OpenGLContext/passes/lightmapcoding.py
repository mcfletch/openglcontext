"""The directional lightmap's texels: ambient light, one dominant direction and the light that comes from it.

A baked surface holds, for each texel, the light arriving on it as two terms: ``ambient``, the
irradiance that reaches it from every direction alike, and ``directional``, the irradiance of one
dominant light that arrives from ``direction``. The light on a surface with normal ``n`` is then
``ambient + directional * max(n . direction, 0)``, so a normal map that turns ``n`` away from the
geometry's own normal changes the light baked into the texel, which a lightmap of one irradiance
per texel cannot do. ``direction`` is a unit vector in the world, pointing towards the light.

The terms are held in two RGBA8 images of the same size, which the engine reads as one texture
with the second image beside the first (:func:`pack`):

======================  ========================================================================
``ambient`` image       RGB the ambient irradiance; A the red share of the directional colour
``direction`` image     RGB the direction scaled by the root of the directional strength;
                        A the green share of the directional colour
======================  ========================================================================

Each irradiance is stored as its square root over :data:`RANGE`, which gives dark texels the
finer steps. The directional light is its strength ``m``, the mean of its three channels, and its
colour as shares of their sum (red and green held, blue the remainder). The direction image's RGB
is ``direction * sqrt(m / RANGE)`` in steps of 1/127 about the byte 128, so zero is exact and a
texel with no directional light costs none. A filtered read of that vector is shorter where
the neighbours disagree on the direction, which weakens the directional term where it is not
coherent; its direction is the vector's.

``shaders/_lightmap_directional_inc.glsl`` is the same arithmetic for the shader; this module is
the reference the tests hold it to, and what the baker writes its texels with. No GL.

Error of one round trip, for a texel stored with ``RANGE`` 8 (the figures follow from the step
sizes, and the tests hold the code to them):

* ambient irradiance a: within ``RANGE * (s / 255 + 1 / (4 * 255 ** 2))`` of the stored value,
  ``s`` being the square root of ``a / RANGE``; 0.031 at most, 3 per cent of ``a`` once ``a``
  passes 0.25 and 1 per cent once it passes 1.5.
* direction: the angle is under ``degrees(0.0069 / v)`` for ``v`` the length of the stored vector
  (0.4 degrees for a directional strength at ``RANGE``, 2 degrees at one sixteenth of it).
* directional colour: each channel within ``0.006 * m`` of the stored value, plus the strength's
  own step.
"""
from __future__ import annotations

from typing import cast
import numpy as np

__all__ = ['RANGE', 'DEFAULT_DIRECTION', 'encode', 'decode', 'irradiance', 'pack', 'unpack']

#: The irradiance a channel holds at its largest, in the engine's units (the light a surface of
#: albedo 1 returns, so a uniform environment of radiance 1 is 1). A bake scales its solution to
#: fit and gives the factor back as the node's ``intensity``.
RANGE = 8.0

#: Where a texel with no directional light says its light comes from: straight up.
DEFAULT_DIRECTION = (0.0, 1.0, 0.0)

#: The byte that holds zero in the direction image, and the steps either side of it.
_ZERO = 128.0
_STEPS = 127.0


def _bytes(unit: np.ndarray) -> np.ndarray:
    return np.asarray(np.rint(np.clip(unit, 0.0, 1.0) * 255.0), dtype=np.uint8)


def encode(ambient: np.ndarray, direction: np.ndarray, directional: np.ndarray,
           range_: float = RANGE) -> tuple[np.ndarray, np.ndarray]:
    """The two images' texels for the light ``ambient``, ``direction`` and ``directional``.

    Each argument is an array of shape ``(..., 3)``: the irradiance from every direction, the
    direction of the dominant light (any length; zero is no direction) and the irradiance of the
    dominant light, all in linear light. Irradiance above ``range_`` is held at ``range_``. Returns
    the ambient and the direction images as ``uint8`` arrays of shape ``(..., 4)``.
    """
    amb = np.maximum(np.asarray(ambient, dtype='d'), 0.0)
    dirc = np.asarray(direction, dtype='d')
    light = np.maximum(np.asarray(directional, dtype='d'), 0.0)
    strength = light.mean(axis=-1, keepdims=True)
    total = light.sum(axis=-1, keepdims=True)
    share = np.where(total > 0.0, light / np.where(total > 0.0, total, 1.0), 1.0 / 3.0)
    length = np.linalg.norm(dirc, axis=-1, keepdims=True)
    unit = np.where(length > 0.0, dirc / np.where(length > 0.0, length, 1.0), 0.0)
    vector = unit * np.sqrt(np.clip(strength / range_, 0.0, 1.0))
    first = np.concatenate([_bytes(np.sqrt(np.clip(amb / range_, 0.0, 1.0))), _bytes(share[..., :1])], axis=-1)
    packed = np.asarray(np.rint(np.clip(vector, -1.0, 1.0) * _STEPS) + _ZERO, dtype=np.uint8)
    second = np.concatenate([packed, _bytes(share[..., 1:2])], axis=-1)
    return first, second


def _unit(texels: np.ndarray) -> np.ndarray:
    found = np.asarray(texels)
    if found.dtype == np.uint8:
        return cast('np.ndarray', np.asarray(found, dtype='d') / 255.0)
    return np.asarray(found, dtype='d')


def decode(ambient: np.ndarray, direction: np.ndarray,
           range_: float = RANGE) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The ambient irradiance, the unit direction and the directional irradiance of two images' texels.

    ``ambient`` and ``direction`` are the images' texels, ``uint8`` or as a sampler returns them
    (floats from 0 to 1), shape ``(..., 4)``. A texel with no directional strength gets
    :data:`DEFAULT_DIRECTION`.
    """
    first = _unit(ambient)
    second = _unit(direction)
    amb = range_ * first[..., :3] ** 2
    vector = (second[..., :3] * 255.0 - _ZERO) / _STEPS
    length = np.linalg.norm(vector, axis=-1, keepdims=True)
    unit = np.where(length > 1e-6, vector / np.where(length > 1e-6, length, 1.0),
                    np.asarray(DEFAULT_DIRECTION, dtype='d'))
    strength = range_ * length * length
    red = first[..., 3:4]
    green = second[..., 3:4]
    share = np.concatenate([red, green, np.clip(1.0 - red - green, 0.0, 1.0)], axis=-1)
    return np.asarray(amb), np.asarray(unit), np.asarray(3.0 * strength * share)


def irradiance(ambient: np.ndarray, direction: np.ndarray, directional: np.ndarray,
               normal: np.ndarray) -> np.ndarray:
    """The light on a surface with unit ``normal``: ``ambient + directional * max(normal . direction, 0)``."""
    cosine = np.maximum(np.sum(np.asarray(normal, dtype='d') * np.asarray(direction, dtype='d'),
                               axis=-1, keepdims=True), 0.0)
    return np.asarray(np.asarray(ambient, dtype='d') + np.asarray(directional, dtype='d') * cosine)


def pack(ambient: np.ndarray, direction: np.ndarray) -> np.ndarray:
    """The two images as one, the direction image beside the ambient one; ``(H, 2 W, 4)``.

    Both are ``(H, W, 4)`` ``uint8`` and must be the same size.
    """
    first = np.asarray(ambient)
    second = np.asarray(direction)
    if first.shape != second.shape or first.ndim != 3 or first.shape[2] != 4:
        raise ValueError('the ambient and direction images are (H, W, 4) arrays of one size, not %r and %r'
                         % (first.shape, second.shape))
    return np.concatenate([first, second], axis=1)


def unpack(atlas: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The ambient and the direction images of a :func:`pack` result."""
    found = np.asarray(atlas)
    half = found.shape[1] // 2
    return found[:, :half], found[:, half:]
