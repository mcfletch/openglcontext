"""A mirror's probe: what its surroundings look like from a point on its plane, in six faces.

A mirror that is not drawn a live view of the scene -- because drawing the scene
again is more than the frame can pay -- reflects what its probe holds instead.
The probe is the cube a capture made from the mirror's own place (``bake_mirror_probes``),
read back as six square faces of linear radiance in the order GL numbers a cube's:
+X, -X, +Y, -Y, +Z, -Z. It is kept as one Radiance picture, the faces side by side,
and is loaded into the cube a program samples (:class:`MirrorProbeProgram`).

A probe is taken from one point and a mirror is not one: a river's stretch is a hundred
metres long. The lookup is therefore corrected for the place a fragment is at, by
reading the cube where the reflected ray meets a box about the probe -- the mirror's
bounds with the margin the nearest things reflected in it stand at
(:func:`box_direction`). The arithmetic here is the shader's, in numpy, for the tests.

:data:`PROBES` holds the faces a document's probes decoded to, by the key a
mirror's ``probe`` field carries, so a loader thread can decode them and the render
thread find them.
"""
from __future__ import annotations

import collections
import hashlib
import threading
from typing import Optional

import numpy as np
from numpy.typing import ArrayLike

__all__ = ['KEPT', 'LARGEST', 'PROBES', 'box_direction', 'cube_lookup', 'decode', 'encode', 'faces_for', 'register']

#: The largest face a probe may have, texels on a side: what a file may claim before anything is allocated for it.
LARGEST = 1024

#: How many probes the store keeps; the one least recently looked up goes first.
KEPT = 64

#: The decoded probes by key, least recently used first.
PROBES: 'collections.OrderedDict[str, np.ndarray]' = collections.OrderedDict()
_LOCK = threading.Lock()


def encode(faces: np.ndarray) -> bytes:
    """``faces``, an ``(6, N, N, 3)`` array of linear radiance, as a Radiance file: the six faces side by side, an ``N`` by ``6 N`` picture"""
    from OpenGLContext.loaders import hdr
    array = np.asarray(faces, dtype=np.float32)
    if array.ndim != 4 or array.shape[0] != 6 or array.shape[1] != array.shape[2] or array.shape[3] != 3:
        raise ValueError('a probe is six square faces of shape (6, N, N, 3), not %r' % (array.shape,))
    return hdr.save_hdr_bytes(np.concatenate(list(array), axis=1))


def decode(data: bytes) -> np.ndarray:
    """The ``(6, N, N, 3)`` float32 faces a probe file holds. Raises ``ValueError`` for one that is not six squares or is larger than :data:`LARGEST`"""
    from OpenGLContext.loaders import hdr
    strip = hdr.load_hdr_bytes(data)
    height, width = strip.shape[:2]
    if width != 6 * height:
        raise ValueError('a probe is six square faces side by side, not a picture %d by %d' % (width, height))
    if height > LARGEST:
        raise ValueError('a probe face is %d texels on a side; the largest is %d' % (height, LARGEST))
    return np.ascontiguousarray(strip.reshape(height, 6, height, 3).transpose(1, 0, 2, 3), dtype=np.float32)


def register(faces: np.ndarray) -> str:
    """Keep ``faces`` for the render thread, and answer the key that finds them; the same faces give the same key"""
    array = np.ascontiguousarray(faces, dtype=np.float32)
    key = 'probe:' + hashlib.sha1(array.tobytes() + repr(array.shape).encode()).hexdigest()[:20]
    with _LOCK:
        PROBES[key] = array
        PROBES.move_to_end(key)
        while len(PROBES) > KEPT:
            PROBES.popitem(last=False)
    return key


def faces_for(key: str) -> Optional[np.ndarray]:
    """The faces registered under ``key``, or None where there are none"""
    with _LOCK:
        found = PROBES.get(key)
        if found is not None:
            PROBES.move_to_end(key)
    return found


#: Per face of GL's cube map: which components of a direction give the texel's s and t, and with what signs, as the GL
#: specification's table has them. ``(axis of the major component, sign, s component, s sign, t component, t sign)``.
_FACE_TABLE = (
    (0, 1, 2, -1, 1, -1), (0, -1, 2, 1, 1, -1),
    (1, 1, 0, 1, 2, 1), (1, -1, 0, 1, 2, -1),
    (2, 1, 0, 1, 1, -1), (2, -1, 0, -1, 1, -1),
)


def cube_lookup(faces: np.ndarray, direction: ArrayLike) -> np.ndarray:
    """The colour of the texel of ``faces`` that ``direction`` points at, as a cube map sampler picks it

    Row 0 of a face is where ``t`` is 0, as ``glTexImage2D`` takes the first row it is given.
    """
    d = np.asarray(direction, dtype=np.float64)
    axis = int(np.argmax(np.abs(d)))
    sign = 1 if d[axis] >= 0 else -1
    size = faces.shape[1]
    for index, (major, major_sign, s_axis, s_sign, t_axis, t_sign) in enumerate(_FACE_TABLE):
        if major == axis and major_sign == sign:
            s = (s_sign * d[s_axis] / abs(d[axis]) + 1.0) * 0.5
            t = (t_sign * d[t_axis] / abs(d[axis]) + 1.0) * 0.5
            column = min(size - 1, max(0, int(s * size)))
            row = min(size - 1, max(0, int(t * size)))
            return np.asarray(faces[index, row, column], dtype=np.float64)
    raise ValueError('no face for direction %r' % (direction,))   # pragma: no cover - a direction has a major component


def box_direction(point: ArrayLike, direction: ArrayLike, centre: ArrayLike, extent: ArrayLike) -> np.ndarray:
    """Where to read a probe taken at ``centre``, for the ray from ``point`` along ``direction``: from the centre to where the ray leaves the box

    The box is ``centre`` plus or minus ``extent`` (half its size, per axis). A point outside it, or an
    extent that is not all positive, has no box to project on and the direction comes back as it was.
    """
    p = np.asarray(point, dtype=np.float64)
    d = np.asarray(direction, dtype=np.float64)
    c = np.asarray(centre, dtype=np.float64)
    e = np.asarray(extent, dtype=np.float64)
    if np.any(e <= 0.0) or np.any(np.abs(p - c) > e):
        return d
    reach = np.full(3, np.inf)
    ahead = d > 0.0
    behind = d < 0.0
    reach[ahead] = (c[ahead] + e[ahead] - p[ahead]) / d[ahead]
    reach[behind] = (c[behind] - e[behind] - p[behind]) / d[behind]
    return p + d * float(reach.min()) - c
