"""The file a baked light-probe grid is kept in.

A :class:`~OpenGLContext.scenegraph.lightprobegrid.LightProbeGrid` names its data by URL: one file of
irradiance and, optionally, one of visibility records. Both have the same small layout, all numbers
little-endian::

    4 bytes   b'OGPG'
    1 byte    version, 1
    1 byte    kind: 1 irradiance, 2 visibility
    2 bytes   zero
    12 bytes  probe counts along x, y, z as three uint32
    then      half floats: for irradiance, per probe 9 coefficients of RGB (27 values);
              for visibility, per probe an 8 x 8 tile of (mean distance, mean squared distance)

Probes follow in the grid's order, ``i + nx * (j + ny * k)``
(:class:`~OpenGLContext.passes.probegrid.ProbeLayout`). A file is read only if its length is the
header plus exactly the values its counts name, and its counts hold no more than :data:`MAXIMUM_PROBES`
probes, so a few bytes cannot claim memory.
"""
from __future__ import annotations

import base64
import struct
from typing import NamedTuple

import numpy as np

__all__ = ['IRRADIANCE', 'MAXIMUM_PROBES', 'VISIBILITY', 'ProbeFile', 'data_uri', 'decode',
           'encode_irradiance', 'encode_visibility']

_MAGIC = b'OGPG'
_VERSION = 1
_HEADER = struct.Struct('<4sBBHIII')

#: The kind byte of an irradiance file and of a visibility file.
IRRADIANCE = 1
VISIBILITY = 2

#: Most probes a file may hold: a grid of 64 by 64 by 64.
MAXIMUM_PROBES = 64 * 64 * 64

#: What one probe holds, as numbers, and the shape it is returned in, by kind.
_SHAPES = {IRRADIANCE: (9, 3), VISIBILITY: (8, 8, 2)}


class ProbeFile(NamedTuple):
    """A file's kind, probe counts and values: ``(count, 9, 3)`` or ``(count, 8, 8, 2)`` float32."""

    kind: int
    counts: tuple[int, int, int]
    values: np.ndarray


def _encode(kind: int, counts: tuple[int, int, int], values: np.ndarray) -> bytes:
    nx, ny, nz = (int(c) for c in counts)
    count = nx * ny * nz
    shape = _SHAPES[kind]
    array = np.asarray(values)
    if min(nx, ny, nz) < 1 or count > MAXIMUM_PROBES:
        raise ValueError('a probe file holds 1 to %d probes, not %dx%dx%d' % (MAXIMUM_PROBES, nx, ny, nz))
    if array.shape != (count,) + shape:
        raise ValueError('%dx%dx%d probes need values of shape %r, not %r' % (nx, ny, nz, (count,) + shape, array.shape))
    return _HEADER.pack(_MAGIC, _VERSION, kind, 0, nx, ny, nz) + np.ascontiguousarray(array, dtype='<f2').tobytes()


def encode_irradiance(counts: tuple[int, int, int], coefficients: np.ndarray) -> bytes:
    """An irradiance file for ``counts`` probes holding ``coefficients``, ``(count, 9, 3)``."""
    return _encode(IRRADIANCE, counts, coefficients)


def encode_visibility(counts: tuple[int, int, int], tiles: np.ndarray) -> bytes:
    """A visibility file for ``counts`` probes holding ``tiles``, ``(count, 8, 8, 2)``."""
    return _encode(VISIBILITY, counts, tiles)


def decode(data: bytes) -> ProbeFile:
    """The kind, counts and float32 values of a probe file; ``ValueError`` for anything that is not one."""
    if len(data) < _HEADER.size:
        raise ValueError('a probe file starts with a %d byte header' % (_HEADER.size,))
    magic, version, kind, _pad, nx, ny, nz = _HEADER.unpack_from(data)
    if magic != _MAGIC:
        raise ValueError('not a probe file: it starts with %r' % (magic,))
    if version != _VERSION:
        raise ValueError('probe file version %d is not read; this reads %d' % (version, _VERSION))
    if kind not in _SHAPES:
        raise ValueError('probe file kind %d is not irradiance (%d) or visibility (%d)' % (kind, IRRADIANCE, VISIBILITY))
    count = nx * ny * nz
    if min(nx, ny, nz) < 1 or count > MAXIMUM_PROBES:
        raise ValueError('a probe file holds 1 to %d probes, not %dx%dx%d' % (MAXIMUM_PROBES, nx, ny, nz))
    shape = (count,) + _SHAPES[kind]
    wanted = _HEADER.size + 2 * int(np.prod(shape))
    if len(data) != wanted:
        raise ValueError('%dx%dx%d probes are %d bytes; the file is %d' % (nx, ny, nz, wanted, len(data)))
    values = np.frombuffer(data, dtype='<f2', offset=_HEADER.size).reshape(shape).astype('f4')
    return ProbeFile(kind, (nx, ny, nz), values)


def data_uri(data: bytes) -> str:
    """``data`` as a ``data:`` URI, which a node's url field holds in place of a file name."""
    return 'data:application/octet-stream;base64,' + base64.b64encode(data).decode('ascii')
