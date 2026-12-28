"""The casters of a frame's shadow maps as columns, and what each map draws of them made over the whole column at once.

A caster is drawn into every shadow map that sees it: by a draw of its own where it is one of its mesh, and with the
others of its mesh in one instanced draw where there are several.  The pass holds the casters of a frame as
:class:`CasterColumns`: each one's world matrix, its box, the words of its record that name its joints, and which
template draw (its mesh, whether it is posed, clipped or waved) a single caster is drawn as.  A map's draws are then the
casters whose boxes are inside the light's frustum, their model-views in the light's view made with one matrix product,
and the records written as arrays: :meth:`CasterColumns.seen` makes them in a few array operations whatever the number
of casters or of batches.  It names no graphics API.
"""
from __future__ import annotations

from collections.abc import Hashable, Sequence
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.passes.device import framescene, shadowlayers

__all__ = ['TAIL_BYTES', 'Batch', 'CasterColumns', 'Seen', 'object_stride']

#: The last bytes of an object block that a posed, clipped or waved caster keeps from its own block: the first joint, or
#: the index of its state.
TAIL_BYTES = 12


def object_stride(uniform_alignment: int) -> int:
    """The bytes between two object blocks of a buffer a draw binds at a dynamic offset, for a device that aligns
    offsets to ``uniform_alignment``.
    """
    return -(-framescene.OBJECT_BYTES // max(1, uniform_alignment)) * max(1, uniform_alignment)


class Batch(NamedTuple):
    """The casters of one mesh drawn as one instanced draw: the mesh, the geometry that poses them (None where they are
    not posed), and where their rows are.
    """

    mesh: Any
    skin: Any
    start: int
    stop: int


class Seen(NamedTuple):
    """What one map sees of a set of casters.

    ``rows`` are the single casters it sees, ``members`` the template draw of each and ``blocks`` their object blocks,
    ``stride`` bytes each. ``batches`` are ``(mesh, skin, count, records)`` for each instanced batch with a caster in
    view: the records are the ``CASTER_BYTES`` of each caster, its model-view in the light's view and its first joint.
    """

    rows: np.ndarray
    members: np.ndarray
    blocks: bytes
    batches: list[tuple[Any, Any, int, bytes]]


class CasterColumns:
    """The casters of one frame's shadow maps.

    The first ``singles`` rows are the casters drawn one each: ``templates`` are the distinct draws they are made from,
    in the order of their first caster, and ``template_of[i]`` the one row ``i`` is drawn as.  The rows after them are
    the casters of ``batches``, each batch a run of rows. ``worlds`` are the ``(n, 4, 4)`` world matrices, ``boxes`` the
    ``(n, 8, 3)`` world-space corners of each caster's box, ``tails`` the ``(singles, 12)`` bytes a posed, clipped or
    waved single's block ends in (zeros for another) and ``joints`` the ``(n,)`` first joint of each caster's range of
    the palette plus one (0 for a caster that is not posed).
    """

    __slots__ = ('batches', 'boxes', 'clear', 'edges', 'joints', 'resolved', 'singles', 'template_of', 'templates',
                 'tails', 'worlds')

    def __init__(self, templates: Sequence[Any], template_of: np.ndarray, worlds: np.ndarray, boxes: np.ndarray,
                 tails: np.ndarray,
                 batches: Sequence[Batch] = (), joints: Optional[np.ndarray] = None) -> None:
        self.templates = list(templates)
        self.template_of = np.ascontiguousarray(template_of, dtype=np.uint32)
        self.singles = len(self.template_of)
        self.worlds = np.ascontiguousarray(worlds, dtype=np.float64).reshape(-1, 4, 4)
        self.boxes = np.ascontiguousarray(boxes, dtype=np.float64).reshape(-1, 8, 3)
        self.tails = np.ascontiguousarray(tails, dtype=np.uint8).reshape(-1, TAIL_BYTES)
        self.batches = list(batches)
        self.joints = (
            np.zeros(len(self.worlds), dtype=np.float32)
            if joints is None
            else np.ascontiguousarray(joints, dtype=np.float32)
        )
        if (
            not (len(self.worlds) == len(self.boxes) == len(self.joints))
            or len(self.tails) != self.singles
            or self.singles > len(self.worlds)
        ):
            raise ValueError('every caster has a world, a box and a joint, and every single a tail and a template')
        at = self.singles
        for batch in self.batches:
            if batch.start != at or batch.stop <= batch.start:
                raise ValueError('the batches follow the singles, each a run of rows after the one before')
            at = batch.stop
        if at != len(self.worlds):
            raise ValueError('every row is a single or in a batch')
        #: Where the batches' rows begin and end, which a map's visible rows are divided by.
        self.edges = np.array([self.singles, *(batch.stop for batch in self.batches)], dtype=np.int64)
        #: Whether each row's caster lets light through, which a lamp's maps leave out.
        self.clear = np.zeros(len(self.worlds), dtype=bool)
        #: What the pass made of the templates for the state it last drew in, which it keeps here while that state
        #: holds.
        self.resolved: Any = None

    @classmethod
    def of(cls, casters: Sequence[tuple[Any, Hashable, np.ndarray, np.ndarray, bytes]],
           batches: Sequence[tuple[Any, np.ndarray, Optional[np.ndarray], np.ndarray, Any]] = ()) -> 'CasterColumns':
        """The columns of ``(template, key, world, box corners, tail)`` for each single caster, in order, and the
        ``(mesh, worlds, joints, boxes, skin)`` of each batch.

        ``template`` is the draw a single is made from, taken as the template of every single that has the same ``key``;
        ``tail`` is the last bytes of its object block, empty for a caster that keeps none of its own.  ``joints`` is
        the first joint of each of a batch's casters, or None.
        """
        templates: list[Any] = []
        known: dict[Hashable, int] = {}
        of: list[int] = []
        ends: list[bytes] = []
        nothing = bytes(TAIL_BYTES)
        for template, key, _world, _box, tail in casters:
            at = known.get(key)
            if at is None:
                at = known[key] = len(templates)
                templates.append(template)
            of.append(at)
            ends.append(tail[-TAIL_BYTES:] if tail else nothing)
        template_of = np.asarray(of, dtype=np.uint32)
        tails = np.frombuffer(b''.join(ends), dtype=np.uint8).reshape(-1, TAIL_BYTES)
        worlds = [np.asarray([each[2] for each in casters], dtype=np.float64).reshape(-1, 4, 4)]
        boxes = [np.asarray([each[3] for each in casters], dtype=np.float64).reshape(-1, 8, 3)]
        joints = [np.zeros(len(casters), dtype=np.float32)]
        found: list[Batch] = []
        at = len(casters)
        for mesh, batch_worlds, batch_joints, batch_boxes, skin in batches:
            count = len(batch_worlds)
            if not count:
                continue
            found.append(Batch(mesh, skin, at, at + count))
            at += count
            worlds.append(np.asarray(batch_worlds, dtype=np.float64).reshape(-1, 4, 4))
            boxes.append(np.asarray(batch_boxes, dtype=np.float64).reshape(-1, 8, 3))
            joints.append(np.zeros(count, dtype=np.float32) if batch_joints is None
                          else np.asarray(batch_joints, dtype=np.float32))
        return cls(templates, template_of, np.concatenate(worlds), np.concatenate(boxes), tails, found,
                   np.concatenate(joints))

    def __len__(self) -> int:
        return len(self.worlds)

    def at_place(self, world: np.ndarray, corners: np.ndarray, within: float) -> np.ndarray:
        """Which rows are placed by ``world`` and have the box with the ``(8, 3)`` ``corners``, each to ``within``: the
        shape a lamp is made from.
        """
        same = (np.all(np.isclose(self.boxes.min(axis=1), corners.min(axis=0), rtol=0.0, atol=within), axis=1)
                & np.all(np.isclose(self.boxes.max(axis=1), corners.max(axis=0), rtol=0.0, atol=within), axis=1))
        if same.any():
            same &= np.all(np.isclose(self.worlds, world, rtol=0.0, atol=within), axis=(1, 2))
        return np.asarray(same)

    def seen(self, view: Any, projection: Any, stride: int, leave: Optional[np.ndarray] = None) -> Optional[Seen]:
        """The casters whose boxes are in the frustum of ``view`` and ``projection`` (both row-vector): each single's
        object block of ``stride`` bytes, and each batch's records.

        A single's block is its model-view in the light's view and the tail it keeps.  The rows ``leave`` marks are not
        drawn.  None where the map sees none.
        """
        if not len(self.worlds):
            return None
        inside = shadowlayers.inside_frustum(self.boxes, view, projection)
        rows = np.flatnonzero(inside if leave is None else inside & ~leave)
        if not len(rows):
            return None
        matrices = np.matmul(self.worlds[rows], np.asarray(view, dtype=np.float64)).astype(np.float32)
        cut = np.searchsorted(rows, self.edges)
        singles = rows[:cut[0]]
        blocks = b''
        if len(singles):
            made = np.zeros((len(singles), stride), dtype=np.uint8)
            made[:, :64] = matrices[:len(singles)].reshape(len(singles), 16).view(np.uint8)
            end = framescene.OBJECT_BYTES
            made[:, end - TAIL_BYTES:end] = self.tails[singles]
            blocks = made.tobytes()
        found: list[tuple[Any, Any, int, bytes]] = []
        if len(self.batches) and cut[-1] > cut[0]:
            records = np.zeros((len(rows) - cut[0], framescene.CASTER_BYTES // 4), dtype=np.float32)
            records[:, :16] = matrices[cut[0]:].reshape(-1, 16)
            records[:, 16] = self.joints[rows[cut[0]:]]
            for batch, begin, finish in zip(self.batches, cut[:-1], cut[1:], strict=True):
                if finish > begin:
                    found.append((batch.mesh, batch.skin, int(finish - begin),
                                  records[begin - cut[0]:finish - cut[0]].tobytes()))
        return Seen(singles, self.template_of[singles], blocks, found)
