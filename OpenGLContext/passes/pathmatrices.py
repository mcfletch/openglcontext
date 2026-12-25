"""The transform matrices of many paths at once, where the nodes on them moved.

:func:`path_matrices` answers what :meth:`~vrml.vrml97.nodepath._NodePath.transformMatrix` does for each path, and leaves the same cache filled: the
arrays are the ones the paths answer from then on, until a transform above them moves again. The paths that have to be worked out are taken a depth at a
time, parents first, and the rotations and products of a depth are each one NumPy call.

A node whose matrix is not a plain rotation about a centre with a translation, and a path that has not been asked for its matrix before, are asked one by one,
as all the paths are where they are few.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np
from vrml.cache import CACHE
from vrml.vrml97 import nodetypes
from vrml.x3d import behaviours

__all__ = ['path_matrices']

#: The keys the paths and the nodes keep their whole matrices under in ``vrml.cache``.
_PATH_KEY = ('matrix', True, True, True)
_LOCAL_KEY = ('local_matrices', True, True, True)
_PLAIN = behaviours.LocalMatrices.localMatrices
_TWOPI = 2.0 * np.pi
_ORIGIN = (0.0, 0.0, 0.0)
#: Up to this many paths are asked one by one, which takes less time than the arrays do.
_FEW = 24


def path_matrices(paths: Sequence[Any]) -> list[Any]:
    """The matrix of each of ``paths``."""
    if len(paths) <= _FEW:
        return [path.transformMatrix() for path in paths]
    depths: dict[int, dict[int, tuple[Any, Any]]] = {}
    for path in paths:
        while path is not None:
            holder = _held(path, _PATH_KEY)
            if holder is not None and holder.data is not None:
                break
            at, ident = depths.setdefault(len(path), {}), id(path)
            if ident in at:
                break
            at[ident] = (path, holder)
            parent = path.parent
            path = parent if parent is not None and len(parent) < len(path) else None
    for depth in sorted(depths):
        _place(list(depths[depth].values()))
    return [path.transformMatrix() for path in paths]


def _held(owner: Any, key: tuple[Any, ...]) -> Any:
    """The holder ``owner``'s matrix is kept in, or None where it has none."""
    ident = id(owner)
    found = CACHE.get(ident)
    return None if found is None else found.get(key)


def _place(entries: list[tuple[Any, Any]]) -> None:
    """Work out the matrices of the paths of one depth, whose parents have theirs."""
    ready = []
    for path, holder in entries:
        parent = path.parent
        if holder is None or parent is None or len(path) - len(parent) != 1:
            path.transformMatrix()
            continue
        base = parent.transformMatrix()
        node = path[-1]
        if isinstance(node, nodetypes.Transforming):
            ready.append((holder, node, base))
        else:
            holder.data = base
    _turn([node for _holder, node, _base in ready])
    placed = []
    for holder, node, base in ready:
        own = node.localMatrices().data[0]
        if own is None:
            holder.data = base
        else:
            placed.append((holder, own, base))
    if placed:
        products = np.matmul(np.array([own for _holder, own, _base in placed]), np.array([base for _holder, _own, base in placed]))
        for (holder, _own, _base), product in zip(placed, products, strict=True):
            # A copy, so that a path that stays does not hold the matrices of those that go on moving.
            holder.data = product.copy()


def _turn(nodes: list[Any]) -> None:
    """Fill the matrices of those of ``nodes`` that have moved and that turn about a centre and are moved, with no scale."""
    moved = {}
    for node in nodes:
        if type(node).localMatrices is _PLAIN:
            holder = _held(node, _LOCAL_KEY)
            fields = node.__dict__
            if holder is not None and holder.data is None and fields.get('rotation') is not None and _unscaled(fields):
                moved[id(node)] = (holder, fields)
    if not moved:
        return
    turns = np.array([fields['rotation'] for _holder, fields in moved.values()], np.float64)
    axes, angles = turns[:, :3], turns[:, 3]
    turning = np.fmod(angles, _TWOPI) != 0.0
    if not turning.all():
        moved = {key: value for (key, value), kept in zip(moved.items(), turning.tolist(), strict=True) if kept}
        axes, angles = axes[turning], angles[turning]
        if not moved:
            return
    places = np.array([_vector(fields, 'translation') for _holder, fields in moved.values()], np.float64)
    centers = np.array([_vector(fields, 'center') for _holder, fields in moved.values()], np.float64)
    forward = _turned(axes, angles, places, centers)
    for (holder, _fields), matrix, inverse in zip(moved.values(), forward, _undone(forward), strict=True):
        holder.data = (matrix.copy(), inverse.copy())


def _unscaled(fields: dict[str, Any]) -> bool:
    scale, orientation = fields.get('scale'), fields.get('scaleOrientation')
    return ((scale is None or scale[0] == scale[1] == scale[2] == 1.0)
            and (orientation is None or not orientation[3] % _TWOPI))


def _vector(fields: dict[str, Any], name: str) -> Any:
    found = fields.get(name)
    return _ORIGIN if found is None else found


def _turned(axes: np.ndarray, angles: np.ndarray, places: np.ndarray, centers: np.ndarray) -> np.ndarray:
    """The matrices, ``(n, 4, 4)`` for row vectors, of rotations about ``centers`` followed by a move by ``places``. An axis of no length is y."""
    lengths = np.sqrt(np.einsum('ij,ij->i', axes, axes))
    still = lengths == 0.0
    units = np.where(still[:, None], (0.0, 1.0, 0.0), axes / np.where(still, 1.0, lengths)[:, None])
    x, y, z = units.T
    c, s = np.cos(angles), np.sin(angles)
    t = 1.0 - c
    made = np.zeros((len(angles), 4, 4))
    made[:, 0, 0], made[:, 0, 1], made[:, 0, 2] = x*x*t + c, x*y*t + z*s, x*z*t - y*s
    made[:, 1, 0], made[:, 1, 1], made[:, 1, 2] = x*y*t - z*s, y*y*t + c, y*z*t + x*s
    made[:, 2, 0], made[:, 2, 1], made[:, 2, 2] = x*z*t + y*s, y*z*t - x*s, z*z*t + c
    made[:, 3, :3] = places + centers - np.einsum('ni,nij->nj', centers, made[:, :3, :3])
    made[:, 3, 3] = 1.0
    return made


def _undone(forward: np.ndarray) -> np.ndarray:
    """The inverses of the rotations and moves ``forward``: each rotation transposed, and the move turned back by it."""
    made = np.zeros_like(forward)
    made[:, :3, :3] = forward[:, :3, :3].transpose(0, 2, 1)
    made[:, 3, :3] = -np.einsum('ni,nij->nj', forward[:, 3, :3], made[:, :3, :3])
    made[:, 3, 3] = 1.0
    return made
