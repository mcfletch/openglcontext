"""A mirror's probe: what its surroundings look like from a point on its plane, in six faces.

A mirror that is not drawn a live view of the scene -- because drawing the scene
again is more than the frame can pay -- reflects what its probe holds instead.
The probe is the cube a capture made from the mirror's own place (``bake_mirror_probes``),
read back as six square faces of linear radiance in the order GL numbers a cube's:
+X, -X, +Y, -Y, +Z, -Z. It is kept as one Radiance picture, the faces side by side.
A program reads it as one latitude-longitude picture (:func:`equirect`) through the sampler
that reads a frame's reflections, which a mirror drawn no view has no use for, so a probe
takes no sampler of its own.

A probe is taken from one point and a mirror is not one: a river's stretch is a hundred
metres long. The lookup is therefore corrected for the place a fragment is at, by
reading the cube where the reflected ray meets a box about the probe -- the mirror's
bounds with the margin the nearest things reflected in it stand at
(:func:`box_direction`). The arithmetic here is the shader's, in numpy, for the tests.

The pictures a document's probes decoded to are in :data:`PROBES`, by the key a
mirror's ``probe`` field carries, so a loader thread can decode them and the render
thread find them.
"""
from __future__ import annotations

import collections
import hashlib
import threading
from typing import Any, NamedTuple, Optional

import numpy as np
from numpy.typing import ArrayLike

__all__ = ['FACE_TABLE', 'KEPT', 'LARGEST', 'PROBES', 'ProbeLookup', 'box_direction', 'cube_lookup', 'decode', 'encode',
           'equirect', 'image_for',
           'is_probed', 'lookup_for', 'register']

#: The largest face a probe may have, texels on a side: what a file may claim before anything is allocated for it.
LARGEST = 1024

#: How many probes the store keeps; the one least recently looked up goes first.
KEPT = 32

#: The probes' latitude-longitude pictures by key, least recently used first.
PROBES: 'collections.OrderedDict[str, np.ndarray]' = collections.OrderedDict()
_LOCK = threading.Lock()


def encode(faces: np.ndarray) -> bytes:
    """``faces``, an ``(6, N, N, 3)`` array of linear radiance, as a Radiance file: the six faces side by side, an ``N``
    by ``6 N`` picture
    """
    from OpenGLContext.loaders import hdr
    array = np.asarray(faces, dtype=np.float32)
    if array.ndim != 4 or array.shape[0] != 6 or array.shape[1] != array.shape[2] or array.shape[3] != 3:
        raise ValueError('a probe is six square faces of shape (6, N, N, 3), not %r' % (array.shape,))
    return hdr.save_hdr_bytes(np.concatenate(list(array), axis=1))


def decode(data: bytes) -> np.ndarray:
    """The ``(6, N, N, 3)`` float32 faces a probe file holds. Raises ``ValueError`` for one that is not six squares or
    is larger than :data:`LARGEST`
    """
    from OpenGLContext.loaders import hdr
    strip = hdr.load_hdr_bytes(data)
    height, width = strip.shape[:2]
    if width != 6 * height:
        raise ValueError('a probe is six square faces side by side, not a picture %d by %d' % (width, height))
    if height > LARGEST:
        raise ValueError('a probe face is %d texels on a side; the largest is %d' % (height, LARGEST))
    return np.ascontiguousarray(strip.reshape(height, 6, height, 3).transpose(1, 0, 2, 3), dtype=np.float32)


def register(faces: np.ndarray) -> str:
    """Keep the picture of ``faces`` for the render thread, and answer the key that finds it; the same faces give the
    same key

    The picture is made here (:func:`equirect`), on the thread that decoded the faces, so the render
    thread has only to upload it.
    """
    array = np.ascontiguousarray(faces, dtype=np.float32)
    key = 'probe:' + hashlib.sha1(array.tobytes() + repr(array.shape).encode()).hexdigest()[:20]
    with _LOCK:
        known = key in PROBES
    picture = None if known else equirect(array)
    with _LOCK:
        if picture is not None:
            PROBES[key] = picture
        PROBES.move_to_end(key)
        while len(PROBES) > KEPT:
            PROBES.popitem(last=False)
    return key


def image_for(key: str) -> Optional[np.ndarray]:
    """The ``(H, W, 3)`` half-float latitude-longitude picture registered under ``key``, or None where there is none"""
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
FACE_TABLE = _FACE_TABLE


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


def equirect(faces: np.ndarray, width: Optional[int] = None) -> np.ndarray:
    """``faces``, ``(6, N, N, 3)``, as a latitude-longitude picture of ``(width // 2, width, 3)`` half floats; ``width``
    is 4 N unless given

    Row 0 is straight up (+Y) and column 0 is the direction ``atan2(z, x)`` of -pi, so the texel at
    ``(row, column)`` looks along ``(sin t cos p, cos t, sin t sin p)`` for ``t`` and ``p`` the colatitude and
    longitude of the texel's centre. Each texel is read from the face its direction meets, bilinearly within the face.
    """
    array = np.asarray(faces, dtype=np.float32)
    size = int(array.shape[1])
    wide = int(width) if width is not None else 4 * size
    high = wide // 2
    colatitude = (np.arange(high) + 0.5) / high * np.pi
    longitude = ((np.arange(wide) + 0.5) / wide - 0.5) * 2.0 * np.pi
    sin_t = np.sin(colatitude)[:, None]
    d = np.stack([sin_t * np.cos(longitude)[None, :], np.broadcast_to(np.cos(colatitude)[:, None], (high, wide)),
                  sin_t * np.sin(longitude)[None, :]], axis=-1).reshape(-1, 3)
    magnitude = np.abs(d)
    axis = np.argmax(magnitude, axis=1)
    major = magnitude[np.arange(len(d)), axis]
    face = 2 * axis + (d[np.arange(len(d)), axis] < 0)
    table = np.array(_FACE_TABLE)
    s = (table[face, 3] * d[np.arange(len(d)), table[face, 2]] / major + 1.0) * 0.5 * size - 0.5
    t = (table[face, 5] * d[np.arange(len(d)), table[face, 4]] / major + 1.0) * 0.5 * size - 0.5
    s0, t0 = np.clip(np.floor(s).astype(int), 0, size - 1), np.clip(np.floor(t).astype(int), 0, size - 1)
    s1, t1 = np.clip(s0 + 1, 0, size - 1), np.clip(t0 + 1, 0, size - 1)
    fs, ft = (np.clip(s - s0, 0.0, 1.0))[:, None], (np.clip(t - t0, 0.0, 1.0))[:, None]
    top = array[face, t0, s0] * (1 - fs) + array[face, t0, s1] * fs
    bottom = array[face, t1, s0] * (1 - fs) + array[face, t1, s1] * fs
    picture = top * (1 - ft) + bottom * ft
    return np.ascontiguousarray(np.clip(picture, 0.0, 65504.0).reshape(high, wide, 3).astype(np.float16))


def box_direction(point: ArrayLike, direction: ArrayLike, centre: ArrayLike, extent: ArrayLike) -> np.ndarray:
    """Where to read a probe taken at ``centre``, for the ray from ``point`` along ``direction``: from the centre to
    where the ray leaves the box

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


class ProbeLookup(NamedTuple):
    """What one mirror draw reads its probe through, in the world: the key of its faces, the point they were taken from,
    half the box about it, and the share of the light the mirror reflects
    """

    key: str
    centre: tuple[float, float, float]
    extent: tuple[float, float, float]
    reflectance: float


def lookup_for(record: Any, reflector: Any) -> Optional[ProbeLookup]:
    """The probe a draw record's mirror reads, placed in the world by the record's matrix, or None for a reflector with
    no probe

    A draw record's matrix takes its geometry's coordinates to the world, a point as a row vector;
    the box goes with it as the box that holds the placed one.
    """
    key = getattr(reflector, 'probe', '')
    if not key or reflector.replace:
        return None
    matrix = np.asarray(record[2], dtype=np.float64)
    placed = np.append(np.asarray(reflector.probeCentre, dtype=np.float64), 1.0) @ matrix
    if placed[3] == 0.0:
        return None
    centre = placed[:3] / placed[3]
    extent = np.abs(matrix[:3, :3]).T @ np.asarray(reflector.probeExtent, dtype=np.float64)
    return ProbeLookup(
        key, (float(centre[0]), float(centre[1]), float(centre[2])),
        (float(extent[0]), float(extent[1]), float(extent[2])), float(reflector.bounded('reflectance')))


def is_probed(reflector: Any) -> bool:
    """Whether ``reflector`` reflects its probe: it names one that is loaded, and it does not replace its surface's
    shading, which a probe does not do
    """
    key = getattr(reflector, 'probe', '')
    return bool(key) and not reflector.replace and image_for(key) is not None
