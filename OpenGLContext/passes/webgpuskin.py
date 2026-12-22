"""Skinned meshes on WebGPU: the joints and weights of each vertex, and the joint palette.

A skinned :class:`~OpenGLContext.scenegraph.pbrmesh.PBRMesh` keeps its rest pose in its
arrays and its pose as one matrix for each joint, which the vertex stage blends four at a time
(``pose_of`` of ``shaders/slang/pbr_lit.slang``, as ``_skinning_inc.glsl`` does).  The matrices of every
skinned mesh of a device are in one storage buffer, the palette: a mesh is given a range of it,
writes its matrices there when its pose changes, and its draws carry the first joint of the
range in the fourth component of the object block's scope row.

Nothing here touches a device except :class:`SkinPalette`, which holds the buffer.
"""
from __future__ import annotations

import bisect
import hashlib
import operator
import queue
import struct
import weakref
from collections.abc import Callable, Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.render.device import BufferUsage, Device, VertexAttribute, VertexFormat, VertexLayout

__all__ = ['SKIN_LAYOUT', 'SkinPalette', 'is_skinned', 'joint_scope', 'posed_corners', 'posed_corners_of', 'posed_corners_stack', 'scope_joint', 'skin_digest',
           'skin_vertex_data']

#: A skinned vertex's joints (as floats, which name an index exactly) and weights: locations 7 and 8.
SKIN_LAYOUT = VertexLayout(
    stride=32,
    attributes=(VertexAttribute(VertexFormat.FLOAT32X4, 0, 7), VertexAttribute(VertexFormat.FLOAT32X4, 16, 8)),
)

_FLOAT = struct.Struct('<f')

#: Bytes of one joint matrix in the palette: 4 by 4 floats.
MATRIX_BYTES = 64

#: Joints the palette holds before it grows.
INITIAL_JOINTS = 1024


#: Which of a box's two ends each coordinate of its eight corners is at, in the order x, y, z with the low end first.
_CORNER_ENDS = np.array([(x, y, z) for x in (False, True) for y in (False, True) for z in (False, True)])


def is_skinned(geometry: Any) -> bool:
    """Whether ``geometry`` is a mesh whose pose the vertex stage applies.

    A mesh the CPU deforms (``skin_on_gpu`` false) holds its posed arrays and is drawn like any other.
    """
    return getattr(geometry, 'skin_joints', None) is not None and bool(getattr(geometry, 'skin_on_gpu', False))


def skin_vertex_data(geometry: Any) -> bytes:
    """The joints and weights of every vertex of a skinned ``geometry``, for :data:`SKIN_LAYOUT`."""
    joints = np.asarray(geometry.skin_joint_floats, dtype=np.float32).reshape(-1, 4)
    weights = np.asarray(geometry.skin_weights, dtype=np.float32).reshape(-1, 4)
    return np.concatenate([joints, weights], axis=1).tobytes()


def skin_digest(data: bytes) -> str:
    """A value two meshes share when their vertices have the same joints and weights (``skin_vertex_data``)."""
    return hashlib.blake2b(data, digest_size=16).hexdigest()


def joint_scope(tail: bytes, base: Optional[int]) -> bytes:
    """``tail``, the material half of an object block, with the draw's first joint in the scope row's last float.

    The float holds the joint's index plus one, and 0 for a mesh that has no pose yet, which
    the shader draws in its rest pose.
    """
    if base is None:
        return tail
    return tail[:-4] + _FLOAT.pack(float(base) + 1.0)


def scope_joint(tail: bytes) -> float:
    """The joint a draw's ``tail`` names: the first joint of its range plus one, 0 for a draw that is not posed (:func:`joint_scope`)."""
    return float(np.frombuffer(tail[-4:], dtype=np.float32)[0])


def posed_corners(geometry: Any) -> np.ndarray:
    """The eight corners of the box that holds ``geometry`` in its pose, ``(8, 3)``, in the mesh's own space."""
    extent = geometry.posed_extent() if hasattr(geometry, 'posed_extent') else None
    if extent is not None:
        return np.asarray(np.where(_CORNER_ENDS, extent[1], extent[0]))
    points = np.asarray(geometry.boundingVolume().getPoints(), dtype=np.float64).reshape(-1, 4)[:, :3]
    return np.where(_CORNER_ENDS, points.max(axis=0), points.min(axis=0))


def posed_corners_of(geometries: Sequence[Any]) -> list[np.ndarray]:
    """:func:`posed_corners` of each of ``geometries``, worked out together where they allow it.

    Geometries that share their vertices, joints and weights (the figures of one build) are bounded by the same joint reach,
    so the boxes of those whose joints alone place their vertices are one product over every pose.  The geometries whose vertices
    are placed by more than their joints, and the first of the others' reach for the rest, are taken one at a time.
    """
    found: list[Optional[np.ndarray]] = [None] * len(geometries)
    together: list[int] = []
    poses: list[Any] = []
    for at, each in enumerate(geometries):
        posed = each.skin_pose() if getattr(each, 'bounded_by_joints', lambda: False)() else None
        if posed is not None:
            together.append(at)
            poses.append(posed[0])
    if len(together) > 1:
        count = min(len(geometries[together[0]].joint_reach()[0]), min(len(pose) for pose in poses))
        boxes = posed_corners_stack(geometries[together[0]], np.stack([pose[:count] for pose in poses]))
        if boxes is not None:
            for row, at in enumerate(together):
                found[at] = boxes[row]
    return [each if each is not None else posed_corners(geometries[at]) for at, each in enumerate(found)]


def posed_corners_stack(geometry: Any, poses: np.ndarray) -> Optional[np.ndarray]:
    """The ``(f, 8, 3)`` boxes of figures of ``geometry``'s build in the ``(f, joints, 4, 4)`` ``poses``, worked out together; None where no joint reaches a vertex.

    Figures that share their vertices, joints and weights are bounded by the same joint reach, so the boxes are one product over every pose.
    """
    centres, radii, used = geometry.joint_reach()
    count = min(len(centres), poses.shape[1])
    live = np.flatnonzero(used[:count])
    if not len(live):
        return None
    matrices = poses[:, :count]
    if len(live) < count:
        matrices = matrices[:, live]
    # Each joint's centre carried by its matrix: a row of four products, as one product over every joint of every pose.
    homogeneous = np.concatenate([centres[live], np.ones((len(live), 1))], axis=1)
    moved = np.einsum('jk,fjkc->fjc', homogeneous, matrices[..., :3], optimize=True)
    reach = radii[live][None, :, None]
    lows, highs = (moved - reach).min(axis=1), (moved + reach).max(axis=1)
    return np.asarray(np.where(_CORNER_ENDS, highs[:, None, :], lows[:, None, :]))


class _Range:
    """Where a mesh's joints are in the palette and which pose they were written from."""

    __slots__ = ('base', 'computed', 'count', 'live', 'queued', 'version', 'written')

    def __init__(self, base: int, count: int) -> None:
        self.base = base
        self.count = count
        self.version = -1
        #: The joints of the last pose placed, and whether they wait in the palette's queue to be written.
        self.written = 0
        self.queued = False
        #: True while a compute pass fills the range: its matrices are in the buffer alone.
        self.computed = False
        #: False once the range has been given back.
        self.live = True


#: What submits the compute passes recorded so far on a device, for a device that has a batch of them open
#: (``character.webgpuskeleton.dispatch_batch``): a palette that is made again waits for them, which write the buffer it replaces.
OPEN_BATCHES: dict[Any, Callable[[], None]] = {}


def _give_back(palette: 'weakref.ref[SkinPalette]', held: _Range) -> None:
    """Hand ``held`` back to the palette, as the mesh that had it is collected.

    The collector runs this on whichever thread dropped the last reference to the mesh, so it only puts the range in the palette's
    queue; the render thread takes the range into the free ranges (:meth:`SkinPalette.drain`).
    """
    found = palette()
    if found is not None:
        found._returned.put(held)


class SkinPalette:
    """The joint matrices of a device's skinned meshes, in one storage buffer.

    A mesh is given a range of ``joints`` matrices the first time it is posed, and keeps it while it
    lives.  A range whose mesh has been collected joins the free ranges: the first free range that holds
    a mesh's joints is split for it, ranges that touch are one, and the end of the palette is given back
    to ``used`` where it is free, so meshes of any joint counts that come and go reuse one another's space.
    The collector may run on another thread, so a range is queued as its mesh is collected and joins the free ranges
    on the render thread (:meth:`drain`).  :meth:`place` is the interface a frame uses for a pose the CPU holds, and :meth:`reserve` the one
    for a range a compute pass fills (``character/webgpuskeleton.py``).  Poses placed in a frame are held in a copy
    of the matrices and written by :meth:`flush`, each run of neighbouring ranges in one write.  The copy
    fills the new buffer where the palette outgrows its first; the ranges a compute
    pass fills are copied from the old buffer on the device.
    """

    def __init__(self, device: Device, capacity: int = INITIAL_JOINTS) -> None:
        self._device = device
        self.capacity = max(1, int(capacity))
        self.used = 0
        self.buffer = device.create_buffer(self._USAGE, size=self.capacity * MATRIX_BYTES)
        #: Counts the times the buffer was made again: a bind group that holds the old one is stale.
        self.generation = 0
        self._stamp = 0
        self._copy = np.zeros((self.capacity, 16), dtype=np.float32)
        self._ranges: 'weakref.WeakKeyDictionary[Any, _Range]' = weakref.WeakKeyDictionary()
        #: The free ranges as ``(first joint, joints)``, in order of first joint, none of them touching another or the end of the used part.
        self._free: list[tuple[int, int]] = []
        #: The ranges of meshes that have been collected, which may be put in from any thread.
        self._returned: 'queue.SimpleQueue[_Range]' = queue.SimpleQueue()
        #: The ranges whose placed pose is not yet in the buffer.
        self._queue: list[_Range] = []
        #: Counts the writes of poses: a pose placed with a new version, a range reserved, a compute pass's ranges (:meth:`note_written`).
        self.serial = 0
        #: The :attr:`serial` of the last write to the range beginning at each joint.
        self._written = np.zeros(self.capacity, dtype=np.int64)

    _USAGE = BufferUsage.STORAGE | BufferUsage.COPY_SRC

    @property
    def device(self) -> Device:
        """The device the buffer is on."""
        return self._device

    @property
    def stamp(self) -> int:
        """Counts the ranges given out and given back: what a table of first joints was made from is as it was while this is."""
        self.drain()
        return self._stamp

    def drain(self) -> None:
        """Take the ranges of meshes that were collected into the free ranges; called on the render thread."""
        returned = self._returned
        while not returned.empty():
            self.release(returned.get_nowait())

    def reserve(self, owner: Any, joints: int) -> int:
        """The first joint of ``owner``'s range of ``joints``, for a compute pass to fill; made on the first ask.

        What :meth:`place` wrote to the range is no longer in the buffer once a pass fills it, and a pose
        placed afterwards is written again.
        """
        held = self._ranges.get(owner)
        if held is None or held.count < joints:
            if held is not None:
                self.release(held)
            held = self._reserve(owner, joints)
        held.computed = True
        held.version = -1
        self.serial += 1
        self._written[held.base] = self.serial
        return held.base

    def note_written(self, bases: np.ndarray) -> None:
        """Count a write of the ranges beginning at the joints ``bases``, which a compute pass fills in this frame."""
        self.serial += 1
        self._written[np.asarray(bases, dtype=np.intp)] = self.serial

    def written_at(self, bases: np.ndarray) -> np.ndarray:
        """The :attr:`serial` of the last write to each range beginning at the joints ``bases``: a pose is written since a frame that
        read :attr:`serial` where this is larger."""
        return self._written[np.asarray(bases, dtype=np.intp)]

    def reserved_base(self, owner: Any) -> Optional[int]:
        """The first joint of the range ``owner`` holds, or None if it holds none."""
        held = self._ranges.get(owner)
        return None if held is None else held.base

    def place(self, owner: Any, matrices: Any, version: int) -> int:
        """The first joint of ``owner``'s range, with ``matrices`` (joints, 4, 4) queued for it when ``version`` is new.

        The pose reaches the buffer at the next :meth:`flush`.  A pose with more joints than the range was made for is given a range of its own.
        """
        count = len(matrices)
        held = self._ranges.get(owner)
        if held is None or held.count < count:
            if held is not None:
                self.release(held)
            held = self._reserve(owner, count)
        if held.version != version:
            self._copy[held.base:held.base + count] = np.reshape(matrices, (count, 16))
            self.serial += 1
            self._written[held.base] = self.serial
            held.version = version
            held.computed = False
            held.written = count
            if not held.queued:
                held.queued = True
                self._queue.append(held)
        return held.base

    def range_of(self, owner: Any) -> Optional[_Range]:
        """The range ``owner`` holds, or None if it holds none."""
        return self._ranges.get(owner)

    def place_block(self, ranges: Sequence[_Range], matrices: np.ndarray, versions: Sequence[int]) -> None:
        """Queue the poses of figures that share their joint count: ``matrices`` is ``(figures, joints, 4, 4)``, one pose for each of ``ranges``.

        The poses are placed as :meth:`place` places each, with the conversion and the copy made for all of them at once.
        """
        count = matrices.shape[1]
        bases = np.fromiter((held.base for held in ranges), dtype=np.intp, count=len(ranges))
        rows = (bases[:, None] + np.arange(count)).ravel()
        self._copy[rows] = matrices.reshape(-1, 16)
        self.serial += 1
        self._written[bases] = self.serial
        for held, version in zip(ranges, versions, strict=True):
            held.version = version
            held.computed = False
            held.written = count
            if not held.queued:
                held.queued = True
                self._queue.append(held)

    def flush(self) -> int:
        """Write the poses placed since the last flush; the number of writes made.

        Ranges that follow one another are one write.  A range a compute pass has filled since its pose was
        placed, or that has been given back, is left out.
        """
        self.drain()
        queued, self._queue = self._queue, []
        runs: list[list[int]] = []
        for held in sorted(queued, key=operator.attrgetter('base')):
            held.queued = False
            if not held.live or held.computed:
                continue
            if runs and runs[-1][1] == held.base:
                runs[-1][1] = held.base + held.written
            else:
                runs.append([held.base, held.base + held.written])
        for start, end in runs:
            self.buffer.write(self._copy[start:end].tobytes(), start * MATRIX_BYTES)
        return len(runs)

    def release(self, held: _Range) -> None:
        """Give ``held``'s joints back, to be handed to a mesh that needs no more than they are with the ranges next to them."""
        if not held.live:
            return
        held.live = False
        self._stamp += 1
        free = self._free
        base, count = held.base, held.count
        at = bisect.bisect_left(free, (base, 0))
        if at and free[at - 1][0] + free[at - 1][1] == base:
            at -= 1
            base, count = free[at][0], free[at][1] + count
            del free[at]
        if at < len(free) and base + count == free[at][0]:
            count += free[at][1]
            del free[at]
        if base + count == self.used:
            self.used = base
        else:
            free.insert(at, (base, count))

    def _reserve(self, owner: Any, joints: int) -> _Range:
        self._stamp += 1
        found = self._take(joints)
        self._ranges[owner] = found
        weakref.finalize(owner, _give_back, weakref.ref(self), found)
        return found

    def _take(self, joints: int) -> _Range:
        """A range of ``joints`` matrices: the start of the first free range that holds them, else a new one at the end of the used part."""
        self.drain()
        for index, (base, count) in enumerate(self._free):
            if count >= joints:
                if count == joints:
                    del self._free[index]
                else:
                    self._free[index] = (base + joints, count - joints)
                return _Range(base, joints)
        base = self.used
        self.used += joints
        if self.used > self.capacity:
            self._grow(self.used)
        return _Range(base, joints)

    def _grow(self, wanted: int) -> None:
        """Make the buffer hold ``wanted`` joints, doubling, and fill it from the CPU copy and from the ranges a compute pass fills."""
        while self.capacity < wanted:
            self.capacity *= 2
        flush = OPEN_BATCHES.get(self._device)
        if flush is not None:
            # The passes recorded for this frame write the buffer being replaced; the ranges they fill are copied from it once they have run.
            flush()
        grown = np.zeros((self.capacity, 16), dtype=np.float32)
        grown[:len(self._copy)] = self._copy
        self._copy = grown
        self._written = np.concatenate([self._written, np.zeros(self.capacity - len(self._written), dtype=np.int64)])
        previous = self.buffer
        self.buffer = self._device.create_buffer(self._USAGE, size=self.capacity * MATRIX_BYTES)
        self.buffer.write(grown.tobytes())
        self.generation += 1
        for held in self._queue:
            held.queued = False
        self._queue.clear()
        computed = [held for held in self._ranges.values() if held.live and held.computed]
        if computed:
            frame = self._device.begin_frame()
            for held in computed:
                frame.copy_buffer(previous, self.buffer, held.count * MATRIX_BYTES, held.base * MATRIX_BYTES,
                                  held.base * MATRIX_BYTES)
            self._device.submit(frame, counted=False)
