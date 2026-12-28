"""Skinned figures in the ray scene of a device frame, on a device with ray queries.

A figure the static store holds is posed by the vertex stage, from the joint palette, so its triangles are nowhere in
memory where a ray could meet them.  :class:`FigureRays` gives each such figure a
:class:`~OpenGLContext.render.rays.PosedRayGeometry`: a range of positions in one buffer that a compute pass
(``shaders/slang/ray_pose.slang``) writes each frame from the figure's vertices at rest, its joints and weights and the
palette, as the skinned vertex stage poses them.  The ray scene builds a structure of each range once, in the figure's
own space, and refits it over the new positions in a frame in which the palette range of its pose was written
(:meth:`~OpenGLContext.passes.device.jointpalette.SkinPalette.written_at`): a figure the level of detail of its
animation leaves still is not refitted (:meth:`~OpenGLContext.render.rays.RayScene.refit`).  The figure's place is its
instance's transform.  :class:`RefitSchedule` builds one structure in :data:`REBUILD_FRAMES` anew in each frame, in
turn, so that no tree is refitted from a pose far from the one it was built over for longer than that.

The figures are casters: the rays of shadows meet them, those of reflections, occlusion and bounce light do not.  A
figure whose material is alpha-masked is tested by its record as any masked caster is, which reads the triangles'
coordinates from the mesh at rest: a pose moves a triangle's corners and leaves its coordinates as they were.
"""
from __future__ import annotations

import logging
import operator
import weakref
from collections.abc import Sequence
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.passes.device import jointpalette
from OpenGLContext.render import slang
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, ComputePipelineDescription, Device,
    Pipeline, ShaderStages,
)
from OpenGLContext.render.rays import PosedRayGeometry, RayScene
from OpenGLContext.scenegraph.meshpool import RangeAllocator
from OpenGLContext.strictfailures import reraise_if_strict

log = logging.getLogger(__name__)

__all__ = ['REBUILD_FRAMES', 'FigureRays', 'Posed', 'RefitSchedule', 'rest_of', 'sources_of']

#: The frames over which every figure's structure is built anew once; the others of a frame are refitted.
REBUILD_FRAMES = 120
#: The positions the buffers hold before they grow; a buffer that grows is made twice as large as it needs to be.
POSITION_ROOM = 1 << 16
#: The threads of a workgroup of ``pose_vertices``.
GROUP = 64
#: The joint of a position nothing is written to.
NOTHING = 0xFFFFFFFF

_LAYOUT = (
    BindingLayout(0, BindingKind.UNIFORM, ShaderStages.COMPUTE),
    *(BindingLayout(index, BindingKind.STORAGE, ShaderStages.COMPUTE) for index in range(1, 5)),
    BindingLayout(5, BindingKind.STORAGE_READ_WRITE, ShaderStages.COMPUTE),
)


class Rest(NamedTuple):
    """A skinned mesh's vertices at rest, ``(n, 3)`` float32, their joints and weights as
    :data:`~OpenGLContext.passes.device.jointpalette.SKIN_LAYOUT` packs them, and its triangles, ``(t, 3)`` uint32, in
    the order the ray scene's copy of the mesh numbers them."""

    positions: np.ndarray
    skin: bytes
    indices: np.ndarray


#: What each mesh is posed from, by the pass's mesh; None for one that cannot be.
_RESTS: 'weakref.WeakKeyDictionary[Any, Optional[Rest]]' = weakref.WeakKeyDictionary()


def rest_of(static: Any) -> Optional[Rest]:
    """What the posed triangles of the skinned shape ``static`` are made from: the positions of its mesh, the joints and
    weights of its geometry, one of each for each vertex, and the triangles; None where it is not a skinned mesh of
    triangles, or they do not agree.  Kept with the mesh."""
    mesh = static.mesh
    if mesh is None or static.skin is None or static.kind != 'mesh':
        return None
    try:
        return _RESTS[mesh]
    except KeyError:
        pass
    found: Optional[Rest] = None
    arrays = mesh.arrays
    if arrays is not None and 'POSITION' in arrays.attributes:
        positions = np.ascontiguousarray(arrays.attributes['POSITION'], dtype=np.float32).reshape(-1, 3)
        indices = arrays.indices
        # The triangles as the ray scene's geometry of the mesh has them (FrameRays.geometry), which a masked figure's
        # record names.
        corners = (np.arange(len(positions) - len(positions) % 3, dtype=np.uint32) if indices is None
                   else np.asarray(indices, dtype=np.uint32)).ravel()
        skin = jointpalette.skin_vertex_data(static.skin)
        if len(corners) >= 3 and len(skin) == len(positions) * jointpalette.SKIN_LAYOUT.stride:
            found = Rest(
                positions, skin, np.ascontiguousarray(corners[: len(corners) - len(corners) % 3].reshape(-1, 3))
            )
    _RESTS[mesh] = found
    return found


def sources_of(rows: Sequence[tuple[int, int, int, float]], count: int) -> np.ndarray:
    """The ``(n, 2)`` uint32 table ``ray_pose.slang`` reads: for each of ``count`` positions, the vertex at rest it is
    posed from and the first joint of its figure plus one, from rows of ``(first position, positions, first vertex at
    rest, joint)``, where the joint is the scope's (:func:`~OpenGLContext.passes.device.jointpalette.scope_joint`: the
    first joint plus one, 0 at rest).  A position no row names is :data:`NOTHING`."""
    table = np.zeros((count, 2), dtype=np.uint32)
    table[:, 1] = NOTHING
    for first, positions, rest, joint in rows:
        table[first:first + positions, 0] = np.arange(rest, rest + positions, dtype=np.uint32)
        table[first:first + positions, 1] = int(joint)
    return table


class RefitSchedule:
    """Which of a frame's posed geometries are refitted and which are built anew: :data:`REBUILD_FRAMES` frames see each
    built once, in turn.

    No device: :meth:`frame` takes the geometries the scene holds already, in a steady order, and answers the two lists.
    """

    def __init__(self, frames: int = REBUILD_FRAMES) -> None:
        if frames < 1:
            raise ValueError('a geometry is built anew every frame at most, not every %d' % (frames,))
        self.frames = frames
        self._turn = 0

    def frame(self, held: Sequence[Any]) -> tuple[list[Any], list[Any]]:
        """``(refitted, rebuilt)`` of ``held`` this frame."""
        count = len(held)
        if not count:
            return [], []
        share = -(-count // self.frames)
        start = self._turn % count
        self._turn = (start + share) % count
        chosen = {(start + step) % count for step in range(share)}
        refitted = [each for index, each in enumerate(held) if index not in chosen]
        rebuilt = [held[index] for index in sorted(chosen)]
        return refitted, rebuilt


class _Placed:
    """A figure's posed geometry: its mesh, the geometry over its range of the buffer, its mesh's first vertex at rest,
    and the scope its first joint was written from."""

    __slots__ = ('__weakref__', 'geometry', 'mesh', 'start', 'tail')

    def __init__(self, mesh: Any, geometry: Any, start: int) -> None:
        self.mesh = mesh
        self.geometry = geometry
        self.start = start
        self.tail = b''


#: What :meth:`FigureRays._placed_of` answers where the buffers grew, after which every figure is placed again.
_GROWN = _Placed(None, None, 0)


class Posed(NamedTuple):
    """What :meth:`FigureRays.pose` made of a frame's figures: each entry's geometry in their order, and those refitted
    and built anew.
    """

    geometries: list[PosedRayGeometry]
    refitted: list[PosedRayGeometry]
    rebuilt: list[PosedRayGeometry]


class FigureRays:
    """The posed geometries of the figures of one ray scene, and the compute pass that writes them."""

    def __init__(self, device: Device, scene: RayScene) -> None:
        self.device = device
        self.scene = scene
        self.schedule = RefitSchedule()
        self._pipeline: Optional[Pipeline] = None
        self._record = device.create_buffer(BufferUsage.UNIFORM, size=16)
        self._count = -1
        self._group: Optional[tuple[tuple[Any, ...], BindGroup]] = None
        self._sources: Optional[Buffer] = None
        self._rest: Optional[Buffer] = None
        self._skin: Optional[Buffer] = None
        self._posed: Optional[Buffer] = None
        self._positions = RangeAllocator(0)
        self._vertices = RangeAllocator(0)
        #: The first vertex at rest of each mesh in the tables, and each entry's posed geometry.
        self._starts: 'weakref.WeakKeyDictionary[Any, int]' = weakref.WeakKeyDictionary()
        self._placed: 'weakref.WeakKeyDictionary[Any, _Placed]' = weakref.WeakKeyDictionary()
        #: Counts the changes of where the ranges are, which the table of sources is written again for.
        self._layout = 0
        self._written = -1
        self._extent = 0
        self._grown = False
        #: The placed geometries the table of sources was last written for, in their order, the first joint of each
        #: one's range of the palette (-1 at rest), whether the table was written again since the last frame, and the
        #: palette's serial the last frame read.
        self._order: list[_Placed] = []
        self._bases = np.zeros(0, dtype=np.intp)
        self._rewritten = False
        self._seen = 0
        #: The geometries refitted since they were last built.
        self._refitted: weakref.WeakSet[Any] = weakref.WeakSet()
        #: Set at the first failure, after which the figures are left to the shadow maps.
        self.failed = False

    def pose(self, entries: Sequence[Any], palette: jointpalette.SkinPalette) -> Optional[Posed]:
        """Write the posed positions of the static store's figures ``entries`` (each :func:`rest_of` its static), and
        answer their geometries; None where the device cannot pose them, after which the caller leaves the figures to
        the shadow maps."""
        if self.failed:
            return None
        try:
            while True:
                self._grown = False
                placed = [self._placed_of(entry) for entry in entries]
                if not self._grown:
                    break
            self._write_sources(entries, placed)
            if self._extent:
                self._dispatch(palette)
        except Exception:  # noqa: BLE001 an optional layer: the frame is drawn without it
            reraise_if_strict()
            log.exception('the figures could not be posed for the ray scene; their shadows are drawn into maps')
            self.failed = True
            return None
        geometries = [each.geometry for each in placed]
        refitted, rebuilt = self.schedule.frame(geometries)
        written = self._written_since(palette)
        if not written.all():
            moved = {geometry for geometry, posed in zip(geometries, written.tolist(), strict=True) if posed}
            refitted = [geometry for geometry in refitted if geometry in moved]
            # A structure is built anew over a pose that it was not built over, so a scene in which nothing is posed
            # changes nothing.
            rebuilt = [geometry for geometry in rebuilt if geometry in moved or geometry in self._refitted]
        self._refitted.update(refitted)
        self._refitted.difference_update(rebuilt)
        return Posed(geometries, refitted, rebuilt)

    def _written_since(self, palette: jointpalette.SkinPalette) -> np.ndarray:
        """Whether the pose of each figure of the table of sources was written since the last frame: its palette range,
        or the table itself.
        """
        seen, self._seen = self._seen, palette.serial
        if self._rewritten:
            self._rewritten = False
            return np.ones(len(self._bases), dtype=bool)
        bases = self._bases
        posed = bases >= 0
        written = np.zeros(len(bases), dtype=bool)
        written[posed] = palette.written_at(bases[posed]) > seen
        return written

    def _placed_of(self, entry: Any) -> _Placed:
        """The posed geometry of ``entry``, made where it has none or its mesh is another."""
        mesh = entry.static.mesh
        held = self._placed.get(entry)
        if held is not None and held.mesh is mesh:
            return held
        rest = rest_of(entry.static)
        assert rest is not None, 'a figure that cannot be posed is left to the maps'
        count = len(rest.positions)
        start = self._starts.get(mesh)
        if start is None:
            start = self._take('_vertices', count)
            if start is None:
                return _GROWN
            assert self._rest is not None and self._skin is not None
            self._rest.write(np.concatenate([rest.positions, np.zeros((count, 1), np.float32)], axis=1).tobytes(),
                             16 * start)
            self._skin.write(rest.skin, jointpalette.SKIN_LAYOUT.stride * start)
            self._starts[mesh] = start
            weakref.finalize(mesh, _give_back, weakref.ref(self._vertices), start, count)
        first = self._take('_positions', count)
        if first is None:
            return _GROWN
        assert self._posed is not None
        made = self._placed[entry] = _Placed(mesh, PosedRayGeometry(rest.positions, rest.indices, vertices=self._posed,
                                                                    first=first), start)
        weakref.finalize(made, _give_back, weakref.ref(self._positions), first, count)
        self._layout += 1
        return made

    def _take(self, which: str, count: int) -> Optional[int]:
        """The start of a range of ``count`` in the allocator ``which`` (``_vertices`` at rest or ``_positions`` posed);
        None where it had no room, after which its buffers are larger ones, holding nothing, and every figure is placed
        again."""
        ranges: RangeAllocator = getattr(self, which)
        start = ranges.allocate(count)
        if start is not None:
            return start
        capacity = max(POSITION_ROOM, 2 * (ranges.capacity + count))
        setattr(self, which, RangeAllocator(capacity))
        if which == '_positions':
            # Another buffer of positions: every geometry is made over it, and the scene builds each.
            self._posed = self.scene.posed_buffer(capacity)
        else:
            self._rest = self.device.create_buffer(BufferUsage.STORAGE, size=16 * capacity)
            self._skin = self.device.create_buffer(BufferUsage.STORAGE, size=jointpalette.SKIN_LAYOUT.stride * capacity)
            self._starts.clear()
        self._placed.clear()
        self._group = None
        self._grown = True
        return None

    def _write_sources(self, entries: Sequence[Any], placed: Sequence[_Placed]) -> None:
        """Write the table of sources where a range or a figure's first joint is not what it was written with."""
        tails = [entry.tail for entry in entries]
        if (self._written == self._layout and len(placed) == len(self._order)
            and all(map(operator.is_, placed, self._order))
                and all(each.tail is tail for each, tail in zip(placed, tails, strict=True))):
            return
        rows = []
        for each, tail in zip(placed, tails, strict=True):
            each.tail = tail
            geometry = each.geometry
            rows.append((geometry.first, len(geometry.positions), each.start, jointpalette.scope_joint(tail)))
        self._extent = max((first + count for first, count, _rest, _joint in rows), default=0)
        table = sources_of(rows, self._extent)
        if self._sources is None or self._sources.size < table.nbytes:
            self._sources = self.device.create_buffer(
                BufferUsage.STORAGE, size=max(table.nbytes, 2 * (0 if self._sources is None else self._sources.size), 8)
            )
            self._group = None
        if table.nbytes:
            self._sources.write(table.tobytes())
        self._written = self._layout
        self._order = list(placed)
        self._bases = np.fromiter((joint - 1 for _first, _count, _rest, joint in rows), dtype=np.intp, count=len(rows))
        self._rewritten = True

    def _dispatch(self, palette: jointpalette.SkinPalette) -> None:
        """Run the compute pass that writes the posed positions, in a frame of its own that runs ahead of the next
        submission, with what the ray scene refits after it.
        """
        device = self.device
        if self._pipeline is None:
            self._pipeline = device.create_compute_pipeline(
                ComputePipelineDescription(slang.module_program(device, 'ray_pose', compute='pose_vertices'),
                                           (_LAYOUT,)))
        if self._count != self._extent:
            self._record.write(np.array([self._extent, 0, 0, 0], dtype=np.uint32).tobytes())
            self._count = self._extent
        assert (
            self._sources is not None and self._rest is not None and self._skin is not None and self._posed is not None
        )
        buffers = (self._sources, self._rest, self._skin, palette.buffer, self._posed)
        held = self._group
        if held is None or not all(map(_same, held[0], buffers)):
            group = device.create_bind_group(self._pipeline, 0, [
                BufferBinding(0, self._record),
                *(BufferBinding(index, buffer) for index, buffer in enumerate(buffers, start=1))])
            held = self._group = (buffers, group)
        frame = device.begin_frame()
        with frame.compute_pass() as encoder:
            encoder.set_pipeline(self._pipeline)
            encoder.set_bind_group(0, held[1])
            encoder.dispatch(-(-self._extent // GROUP))
        device.submit_with_next(frame)


def _same(one: Any, other: Any) -> bool:
    return one is other


def _give_back(ranges: 'weakref.ref[RangeAllocator]', start: int, count: int) -> None:
    """Give a range back to the allocator it was taken from, where that is still the one in use."""
    found = ranges()
    if found is not None:
        found.release(start, count)
