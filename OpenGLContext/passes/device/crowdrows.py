"""The figures of a crowd on a render device, kept as columns from frame to frame.

Figures that draw alike (the same mesh, material and winding) are one instanced draw whose records are one row for each
figure: the model-view and normal matrices, then the material half of the object block with the figure's first joint in
its last float.  A frame that asks each figure for its matrix, its static, its state and its joint does the same thing a
thousand times to arrive at the columns it had the frame before.  :class:`CrowdRows` keeps them: while the walk's
shapes, the state of every shape (:func:`~OpenGLContext.passes.shapestate.generation`) and the joint palette's ranges
are as they were, a frame reads each path's matrix by the cache holder it came from, makes the records of the figures
that placed differently or of every figure where the camera has moved, and has nothing else to ask of a figure.

Nothing here touches a device.  Which shapes form a group, and the draw each group makes, are the pass's; a group holds
the arrays.
"""
from __future__ import annotations

import operator
from collections.abc import Sequence
from itertools import chain, compress
from typing import Any, Optional

import numpy as np

from OpenGLContext.passes import shapestate
from OpenGLContext.passes.device import motionbuffers, framescene, jointpalette
from OpenGLContext.passes.device.framescene import OBJECT_BYTES
from vrml import cache

__all__ = ['CrowdGroup', 'CrowdRows', 'blocks_of', 'matrix_holder']

#: Bytes of an object block before its material half, and the index of the float that holds a figure's first joint.
_HEAD_BYTES = 2 * 64
_JOINT_FLOAT = OBJECT_BYTES // 4 - 1

_VERSION = operator.attrgetter('skin_version')
_COMPUTED = operator.attrgetter('skin_is_computed')

#: Where vrml's node paths keep the matrix ``transformMatrix()`` answers.
_MATRIX_KEY = ('matrix', True, True, True)


def matrix_holder(path: Any) -> Any:
    """The cache holder of ``path``'s world matrix, whose ``data`` is the matrix while it is current, or None where the
    path has none.
    """
    found = cache.CACHE.get(id(path))  # noqa: OGC131 vrml's cache is keyed by id and the caller holds the path
    return None if found is None else found.get(_MATRIX_KEY)


class CrowdGroup:
    """The figures of one instanced draw, as arrays: the matrices of their paths, the material half of each block and
    each first joint.

    ``statics`` are the figures' :class:`~OpenGLContext.passes.device.framedraws.Static`, ``shapes`` and ``paths`` their
    nodes and ``matrices`` the world matrices their paths answered, which stay the figures' while each path's holder
    still answers the same object.
    """

    def __init__(self, shapes: list[Any], paths: list[Any], statics: list[Any], matrices: list[Any], flipped: bool,
                 joints: Optional[Sequence[Optional[int]]], ranges: Optional[Sequence[Any]] = None) -> None:
        self.shapes = shapes
        self.paths = paths
        self.statics = statics
        self.first = statics[0]
        self.flipped = flipped
        self.matrices = list(matrices)
        self.holders = [matrix_holder(path) for path in paths]
        #: What stands for each figure's path from frame to frame, which the motion of its place is kept by.
        self.tokens = [motionbuffers.token_of(path) for path in paths]
        count = len(shapes)
        self.worlds = np.asarray(self.matrices, dtype=np.float64).reshape(count, 4, 4)
        tail = len(self.first.tail)
        tails = np.empty((count, tail), np.uint8)
        for row, each in enumerate(statics):
            tails[row] = np.frombuffer(each.tail, np.uint8)
        #: Each figure's scope value for its first joint (the joint plus one, 0 for none), or None for figures that are
        #: not posed.
        self.scope: Optional[np.ndarray] = None
        if joints is not None:
            self.scope = np.array([0.0 if base is None else base + 1.0 for base in joints], np.float32)
        self.tails = tails
        self.casting = np.array([each.casts for each in statics], dtype=bool)
        self.casts = bool(self.casting.any())
        #: Whether every figure casts, which a frame asks of each group (a call to NumPy each) and a figure's casting
        #: does not change.
        self.all_cast = bool(self.casting.all())
        self.geometries = [each.skin for each in statics] if self.first.skin is not None else None
        #: The palette ranges of figures the processor poses, which each frame writes the poses that moved to; None for
        #: figures posed by a compute pass or not at all.
        self.ranges = list(ranges) if ranges is not None else None
        self.joint_count = self.ranges[0].count if self.ranges else 0
        self._placed: list[Optional[int]] = [None] * count
        self._fresh: Optional[tuple[list[int], np.ndarray]] = None
        #: The pictures the statics were made from, which a frame compares with the nodes' now.
        self.pictures = [pair for each in statics for pair in each.pictures]
        self._camera: Optional[np.ndarray] = None
        self._blocks = b''
        self._boxes: Optional[np.ndarray] = None
        self._versions: list[Optional[int]] = [None] * count

    def __len__(self) -> int:
        return len(self.shapes)

    def current(self) -> bool:
        """Whether every texture the figures wear is the picture their statics were made with."""
        return all(image is getattr(node, 'image', None) for node, image in self.pictures)

    def place(self) -> bool:
        """Read the matrix of each path again where its holder answers another; whether any figure moved."""
        data = [holder.data if holder is not None else None for holder in self.holders]
        moved = list(compress(range(len(data)), map(operator.is_not, data, self.matrices)))
        for row in moved:
            path = self.paths[row]
            matrix = path.transformMatrix()
            self.matrices[row] = matrix
            self.worlds[row] = matrix
            self.holders[row] = matrix_holder(path)
        return bool(moved)

    def blocks(self, camera: np.ndarray, moved: bool) -> Optional[bytes]:
        """The records of the figures seen from ``camera``: ``OBJECT_BYTES`` each, in the group's order; None where a
        figure's winding is not the group's.

        They are made again where a figure moved or the camera did, and answered as they were otherwise.
        """
        if not moved and self._camera is not None and np.array_equal(camera, self._camera):
            return self._blocks
        stack = np.matmul(self.worlds, camera)
        if (framescene.mirrored(stack) != self.flipped).any():
            return None
        count = len(self)
        records = np.empty((count, OBJECT_BYTES // 4), np.float32)
        records[:, :_HEAD_BYTES // 4] = framescene.object_head_rows(stack)
        records.view(np.uint8)[:, _HEAD_BYTES:] = self.tails
        if self.scope is not None:
            records[:, _JOINT_FLOAT] = self.scope
        self._camera = np.array(camera)
        self._blocks = records.tobytes()
        return self._blocks

    def pose(self, palette: Any) -> bool:
        """Write the poses of the figures the processor poses that have moved since the last frame into ``palette``;
        False where a pose cannot be written as one block.

        A pose is as it was while its geometry's ``skin_version`` is.  The poses that moved are stacked once, for the
        palette and for the boxes.
        """
        self._fresh = None
        if self.geometries is None:
            return True
        if not (all(map(_COMPUTED, self.geometries)) if self.ranges is None
                else not any(map(_COMPUTED, self.geometries))):
            # A figure that left the compute pass's crowd, or joined it, since the columns were made is posed the other
            # way now.
            return False
        if self.ranges is None:
            return True
        versions = list(map(_VERSION, self.geometries))
        placed = self._placed
        if versions == placed:
            return True
        stale = list(compress(range(len(versions)), map(operator.ne, versions, placed)))
        try:
            stack = np.stack([self.geometries[row].skin_pose()[0] for row in stale])
        except (TypeError, ValueError):
            return False        # a figure not posed, or posed with a count of joints of its own
        if stack.shape[1] != self.joint_count:
            return False
        palette.place_block([self.ranges[row] for row in stale], stack, [versions[row] for row in stale])
        self._placed = versions
        self._fresh = (stale, stack)
        return True

    def movers(self, frame: int) -> motionbuffers.Movers:
        """The figures as the motion pass finds what moved among them: their tokens, worlds and a pose stamp each.

        A figure's pose is as it was while its geometry's ``skin_version`` is, and a pose a compute pass writes is new
        in every ``frame``.
        """
        count = len(self)
        if self.geometries is None:
            stamps: list[Any] = [None] * count
        elif self.ranges is None:
            stamps = [frame] * count
        else:
            stamps = list(map(_VERSION, self.geometries))
        return motionbuffers.Movers(self.tokens, self.worlds, stamps)

    def poses(self) -> Optional[tuple[int, ...]]:
        """The ``skin_version`` of each casting figure's pose, or None where the figures are not posed."""
        if self.geometries is None:
            return None
        versions = tuple(map(_VERSION, self.geometries))
        return versions if self.all_cast else tuple(compress(versions, self.casting))

    def casters(self) -> tuple[np.ndarray, Optional[np.ndarray]]:
        """The worlds of the figures that cast shadows, ``(n, 4, 4)``, and the scope value of each one's first joint
        (None where they are not posed).
        """
        if self.all_cast:
            return self.worlds.copy(), None if self.scope is None else self.scope.copy()
        return self.worlds[self.casting], None if self.scope is None else self.scope[self.casting]

    def boxes(self) -> np.ndarray:
        """The box of each casting figure in its own space, ``(n, 8, 3)``: the mesh's own, or the posed geometry's, made
        again for the figures whose pose moved.
        """
        casting = self.casting
        if self.geometries is None:
            return np.broadcast_to(self.first.mesh.corners(), (int(casting.sum()), 8, 3))
        geometries = self.geometries
        versions = list(map(_VERSION, geometries))
        if self._boxes is None or versions != self._versions:
            if self._boxes is None:
                stale = list(range(len(geometries)))
                self._boxes = np.empty((len(geometries), 8, 3))
            else:
                stale = list(compress(range(len(versions)), map(operator.ne, versions, self._versions)))
            stacked = None
            if self._fresh is not None and self._fresh[0] == stale:
                stacked = jointpalette.posed_corners_stack(geometries[stale[0]], self._fresh[1])
            made = (
                list(stacked)
                if stacked is not None
                else jointpalette.posed_corners_of([geometries[row] for row in stale])
            )
            for row, box in zip(stale, made, strict=True):
                self._boxes[row] = box
            self._versions = versions
        return self._boxes if self.all_cast else self._boxes[casting]


def blocks_of(groups: Sequence[CrowdGroup], camera: np.ndarray, moved: Sequence[bool]) -> list[Optional[bytes]]:
    """What each of ``groups`` answers to :meth:`CrowdGroup.blocks` for ``camera``, the groups that need their records
    made again made together.

    ``moved`` says for each group whether a figure of it moved.  A group that did not move under the camera it was last
    made for answers what it made; the others have their model-views, normal matrices and winding worked out in one
    stack, which is the work of a call to NumPy for all of them and not for each.
    """
    found: list[Optional[bytes]] = [None] * len(groups)
    todo: list[int] = []
    #: Each camera the groups were made for that has been compared with this one, and whether it is the same: groups
    #: made together share the one.
    compared: list[tuple[np.ndarray, bool]] = []
    for at, (group, flag) in enumerate(zip(groups, moved, strict=True)):
        held = group._camera  # noqa: SLF001 the table's own record of the camera
        same = False
        if not flag and held is not None:
            known = next((answer for each, answer in compared if each is held), None)
            if known is None:
                known = np.array_equal(camera, held)
                compared.append((held, known))
            same = known
        if same:
            found[at] = group._blocks  # noqa: SLF001 the table's own record of what it made
        else:
            todo.append(at)
    if not todo:
        return found
    stack = np.matmul(np.concatenate([groups[at].worlds for at in todo]), camera)
    mirrors = framescene.mirrored(stack)
    heads = framescene.object_head_rows(stack)
    seen = np.array(camera)
    first = 0
    for at in todo:
        group = groups[at]
        count = len(group)
        rows = slice(first, first + count)
        first += count
        if (mirrors[rows] != group.flipped).any():
            continue
        records = np.empty((count, OBJECT_BYTES // 4), np.float32)
        records[:, :_HEAD_BYTES // 4] = heads[rows]
        records.view(np.uint8)[:, _HEAD_BYTES:] = group.tails
        if group.scope is not None:
            records[:, _JOINT_FLOAT] = group.scope
        group._camera, group._blocks = seen, records.tobytes()  # noqa: SLF001 the table's own record of what it made
        found[at] = group._blocks  # noqa: SLF001 the table's own record of what it made
    return found


class _Table:
    """The groups made from one list of shapes under one stamp."""

    __slots__ = ('bounded', 'flat', 'groups', 'members', 'seen', 'stamp', 'used')

    def __init__(self, shapes: Sequence[tuple[Any, Any]], groups: list[CrowdGroup], used: int, stamp: Any,
                 seen: int) -> None:
        self.groups = groups
        self.used = used
        self.stamp = stamp
        #: The frame, as :meth:`CrowdRows.advance` counts them, that last made or found this table.
        self.seen = seen
        #: Whether every figure has bounds, which the frame's projection is trimmed to.
        self.bounded = all(each.bounded for group in groups for each in group.statics)
        self.members: frozenset[Any] = frozenset(shape for each in groups for shape in each.shapes)
        #: The shapes and their paths, each pair's two end to end: what a frame's own are compared with by identity.
        self.flat = _flat(shapes)


class CrowdRows:
    """The crowds of a frame's shapes as :class:`CrowdGroup` columns, and what they were made under.

    A frame of several parts draws different lists of shapes, or the same one in another winding, one after another, so
    the last few tables are kept.  :meth:`select` finds the one made from these shapes and under this stamp, and
    :attr:`groups`, :attr:`members`, :attr:`used` and :attr:`bounded` are then its.  A table holds its shapes, paths and
    meshes, so :meth:`advance`, called once for each frame, lets go of those that no frame has used for
    :attr:`STALE_FRAMES`: the shapes of a scene that was replaced are then freed.
    """

    #: How many tables are kept.
    KEPT = 4
    #: Frames a table may go unused before it is let go.
    STALE_FRAMES = 30

    def __init__(self) -> None:
        self._tables: list[_Table] = []
        #: The frames counted by :meth:`advance`.
        self.frame = 0
        self.groups: list[CrowdGroup] = []
        self.members: frozenset[Any] = frozenset()
        self.used = 0
        self.bounded = True

    def forget(self) -> None:
        """Hold no crowd."""
        self._tables = []
        self.groups = []
        self.members = frozenset()
        self.used = 0
        self.bounded = True

    def advance(self) -> None:
        """Count a frame, and let go of the tables that none of the last :attr:`STALE_FRAMES` made or found."""
        self.frame += 1
        if self._tables and self.frame - self._tables[0].seen > self.STALE_FRAMES:
            self.forget()
        elif len(self._tables) > 1:
            self._tables = [table for table in self._tables if self.frame - table.seen <= self.STALE_FRAMES]

    def record(self, shapes: Sequence[tuple[Any, Any]], groups: list[CrowdGroup], used: int, stamp: Any) -> None:
        """Hold ``groups`` as made from the walk's ``shapes`` under ``stamp``."""
        table = _Table(shapes, groups, used, stamp, self.frame)
        self._tables.insert(0, table)
        del self._tables[self.KEPT:]
        self.groups, self.members, self.used, self.bounded = table.groups, table.members, table.used, table.bounded

    def select(self, shapes: Sequence[tuple[Any, Any]], stamp: Any) -> bool:
        """Whether a table held was made from these ``shapes`` and under ``stamp`` and every figure still wears the
        picture it was made with; it is then the current one.
        """
        if not self._tables:
            return False
        flat = _flat(shapes)
        for at, table in enumerate(self._tables):
            if (table.stamp == stamp and len(flat) == len(table.flat) and all(map(operator.is_, flat, table.flat))
                    and all(each.current() for each in table.groups)):
                table.seen = self.frame
                if at:
                    self._tables.insert(0, self._tables.pop(at))
                self.groups, self.members, self.used, self.bounded = (
                    table.groups,
                    table.members,
                    table.used,
                    table.bounded,
                )
                return True
        return False


def _flat(shapes: Sequence[tuple[Any, Any]]) -> tuple[Any, ...]:
    """The shapes and the paths of ``(shape, path)`` pairs, each pair's two end to end."""
    return tuple(chain.from_iterable(shapes))


def stamp_of(*parts: Any) -> tuple[Any, ...]:
    """What a table of crowds is made under: ``parts``, and the generation and environment of the shapes' states."""
    return (*parts, shapestate.generation(), shapestate.environment_stamp())

