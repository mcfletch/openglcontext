"""Which placements of the ray scene are traced as the parts of one structure.

A ray goes into the structure of every placement whose box it crosses.  Meshes that overlap (the leaves, bark and trunk
of a tree; the surfaces of one block of a town) make it do that many times over.  Meshes placed at one transform with
one mask are traced faster as the parts of one structure (:class:`~OpenGLContext.render.rays.JoinedRayGeometry`).

:func:`groups_of` says which rows of a set of placements go together.  :class:`RayJoins` keeps the joined geometries and
has the ray scene make their structures, a few a frame: the placements are traced one by one until the structures wanted
are made.
"""
from __future__ import annotations

import itertools
import weakref
from collections.abc import Hashable, Iterable, Sequence
from typing import NamedTuple, Optional

import numpy as np

from OpenGLContext.render.rays import JoinedRayGeometry, PosedRayGeometry, RayGeometry, RayScene

__all__ = ['CELL', 'TRIANGLES', 'RayJoins', 'groups_of']

#: The side of a cell, in the units of the geometry: parts centred in one cell may be joined, so that what arrives or
#: leaves in one place makes the structures of that place again and no others.
CELL = 256.0
#: The most triangles of a joined structure, which bounds the time one takes to make.
TRIANGLES = 1 << 18


class _Shape(NamedTuple):
    #: The order geometries were first seen in, which is the order of the parts of a group.
    number: int
    cell: tuple[int, ...]
    triangles: int


_shapes: weakref.WeakKeyDictionary[RayGeometry, _Shape] = weakref.WeakKeyDictionary()
_numbers = itertools.count()


def _shape(geometry: RayGeometry) -> _Shape:
    found = _shapes.get(geometry)
    if found is None:
        centre = (geometry.positions.min(axis=0) + geometry.positions.max(axis=0)) / 2.0
        # A cell has the origin in its middle: a model's parts are about the origin of its own frame.
        cell = tuple(np.floor(np.nan_to_num(centre) / CELL + 0.5).astype(np.int64).tolist())
        found = _shapes[geometry] = _Shape(next(_numbers), cell, len(geometry.indices))
    return found


def groups_of(geometries: Sequence[RayGeometry], keys: Sequence[Optional[Hashable]]) -> list[list[int]]:
    """The rows to join, each group a list of two rows or more that have one key and geometry centred in one cell, with
    :data:`TRIANGLES` triangles at most.

    A row whose key is None, or whose geometry is posed, is not joined.  The rows of a group are in the order their
    geometries were first seen.
    """
    together: dict[tuple[Hashable, tuple[int, ...]], list[tuple[int, int, int]]] = {}
    # Many rows share a geometry: each is measured once for the call.
    measured: dict[RayGeometry, _Shape] = {}
    for row, (geometry, key) in enumerate(zip(geometries, keys, strict=True)):
        if key is None or isinstance(geometry, PosedRayGeometry):
            continue
        shape = measured.get(geometry)
        if shape is None:
            shape = measured[geometry] = _shape(geometry)
        if shape.triangles < TRIANGLES:
            together.setdefault((key, shape.cell), []).append((shape.number, row, shape.triangles))
    groups: list[list[int]] = []
    for members in together.values():
        if len(members) < 2:
            continue
        group: list[int] = []
        held = 0
        for _number, row, triangles in sorted(members):
            if held + triangles > TRIANGLES:
                if len(group) > 1:
                    groups.append(group)
                group, held = [], 0
            group.append(row)
            held += triangles
        if len(group) > 1:
            groups.append(group)
    return groups


class RayJoins:
    """The joined geometries of the placements of a ray ``scene``, kept for each set of placements (``'fixed'``,
    ``'moving'``) while the set uses them.
    """

    def __init__(self, scene: RayScene) -> None:
        self.scene = scene
        #: Counts the times :meth:`prepare` finished the structures that were wanted, after which a set of placements
        #: made from :meth:`join` is out of date.
        self.version = 0
        #: Whether a structure has been made since :attr:`version` last counted.
        self._fresh = False
        self._sets: dict[str, dict[tuple[RayGeometry, ...], JoinedRayGeometry]] = {}
        #: Those of each set whose structures were not made when it was last looked at: a frame with none of them does
        #: nothing here.
        self._unmade: dict[str, list[JoinedRayGeometry]] = {}
        #: Geometries whose places are not always those of what they were joined with, which a set of moving placements
        #: leaves alone.
        self._apart: weakref.WeakSet[RayGeometry] = weakref.WeakSet()

    def join(self, name: str, geometries: Sequence[RayGeometry],
             keys: Sequence[Optional[Hashable]]) -> list[tuple[list[int], JoinedRayGeometry]]:
        """``(rows, joined geometry)`` of each group of the set ``name`` whose structure is made: the rows, in the order
        of the parts, are placed as that one.

        ``keys`` names what must be the same of two rows for them to be one placement: its transform, mask and the like.
         The groups whose structures are not made are those :meth:`prepare` makes.
        """
        if name == 'moving' and self._apart:
            keys = [None if geometry in self._apart else key for geometry, key in zip(geometries, keys, strict=True)]
        before = self._sets.get(name, {})
        held: dict[tuple[RayGeometry, ...], JoinedRayGeometry] = {}
        found = []
        unmade: dict[JoinedRayGeometry, None] = {}
        for rows in groups_of(geometries, keys):
            parts = tuple(geometries[row] for row in rows)
            joined = held.get(parts) or before.get(parts) or self._other(parts) or JoinedRayGeometry(parts)
            held[parts] = joined
            if self.scene.built(joined):
                found.append((rows, joined))
            else:
                unmade[joined] = None
        self._sets[name] = held
        self._unmade[name] = list(unmade)
        return found

    def _other(self, parts: tuple[RayGeometry, ...]) -> Optional[JoinedRayGeometry]:
        """The joined geometry of ``parts`` that another set has."""
        for held in self._sets.values():
            if parts in held:
                return held[parts]
        return None

    def wanted(self) -> list[JoinedRayGeometry]:
        """The joined geometries the sets would place whose structures are not made."""
        return list(dict.fromkeys(joined for unmade in self._unmade.values() for joined in unmade))

    def prepare(self) -> None:
        """Have the scene make structures of :meth:`wanted`, as many as a frame has time for, and count :attr:`version`
        when none is left to make.

        Structures that take several frames are counted once, since making a set of placements again takes some
        milliseconds of a frame.
        """
        wanted = self.wanted()
        if wanted:
            left = self.scene.prepare(wanted)
            if left < len(wanted):
                self._fresh = True
                for name, unmade in self._unmade.items():
                    self._unmade[name] = [joined for joined in unmade if not self.scene.built(joined)]
            if left:
                return
        if self._fresh:
            self._fresh = False
            self.version += 1

    def waiting(self, name: str) -> bool:
        """Whether a group of the set ``name`` was left out of the last :meth:`join` for want of its structure."""
        return bool(self._unmade.get(name))

    def release(self, name: str, joined: JoinedRayGeometry) -> None:
        """Forget ``joined`` in the set ``name``, whose placements no longer use it."""
        held = self._sets.get(name)
        if held is not None and held.get(joined.parts) is joined:
            del held[joined.parts]
        unmade = self._unmade.get(name)
        if unmade and joined in unmade:
            unmade.remove(joined)

    def drop(self, name: str) -> None:
        """Forget the set ``name``, which places nothing."""
        self._sets.pop(name, None)
        self._unmade.pop(name, None)

    def part_ways(self, geometries: Iterable[RayGeometry]) -> None:
        """Leave ``geometries`` out of the groups of moving placements from now on: their places were one when they were
        joined and are not.
        """
        self._apart.update(geometries)
