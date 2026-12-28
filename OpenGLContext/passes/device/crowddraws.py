"""The crowds of a device pass: shapes that draw alike, made into one instanced draw and one batch of casters from their
matrices."""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

from OpenGLContext.passes.device import crowdrows, framescene, jointpalette, motionbuffers
from OpenGLContext.passes.device.framedraws import (CasterBatch, Draw, Static)
from OpenGLContext.passes.device.sharedstate import FrameState
from OpenGLContext.passes.device.viewvalues import ShapeView, ViewShapes
from OpenGLContext.passes.device.storedstage import DeviceStored
from OpenGLContext.passes.device.skinstage import DeviceSkin
from OpenGLContext.render.device import (
    Device,
)
from OpenGLContext.passes.renderstats import RenderStats

log = logging.getLogger(__name__)



class DeviceCrowds:
    """The crowds of a pass's frames, with the columns a frame with the same shapes in the same state draws from."""

    def __init__(self, state: FrameState, storing: DeviceStored, skin: DeviceSkin, stats: RenderStats) -> None:
        self.state = state
        self._storing = storing
        self._skin = skin
        self._stats = stats
        #: The crowds of the last frame's shapes as columns, which a frame with the same shapes in the same state draws
        #: from.
        self.rows = crowdrows.CrowdRows()

    def crowd_batches(self, entries: list, heads: list[bytes], mirrors: np.ndarray, shapes: ViewShapes) -> set[int]:
        """Draw the crowds among ``entries`` from their tables, with no draw of a figure's own; the indices of the
        entries drawn so.

        Shapes that draw alike (the key of :attr:`Static.crowd_key`, and the winding their placement gives) in a number
        that
        instancing collapses are one instanced draw, whose records are made here from the shapes' matrices and tails,
        and
        one :class:`CasterBatch` for the shadow maps.  A frame whose draws carry state per shape (a LocalFog,
        ClipPlanes, zones,
        picking, the wireframe, a capture) has none.  The draws, the casters and the shapes of the last call are
        ``shapes.crowd_draws``, ``shapes.crowd_casters`` and ``shapes.crowd_shapes``.  The crowds whose figures stand
        for no state a frame changes
        are kept as columns (:class:`~OpenGLContext.passes.device.crowdrows.CrowdRows`), which the next frame draws from.
        """
        if not self.crowds_allowed(shapes.view):
            return set()
        # A figure the store will hold once it is posed is drawn alone until then.
        stored = self.state.device is not None and self._storing.stores(self.state.device,
            shapes.view) and self._storing.stores_figures()
        wanted: dict[Any, list[int]] = {}
        for index, (_shape, static, _matrix, _path) in enumerate(entries):
            if static.crowd_key is not None and static.kind == 'mesh' and not (stored and static.skin is not None
                and self._storing.storable(static)):
                wanted.setdefault((static.crowd_key, bool(mirrors[index])), []).append(index)
        taken: set[int] = set()
        fewest = {key: self.crowd_minimum(entries[indices[0]][1]) for key, indices in wanted.items()}
        if not any(len(indices) >= fewest[key] for key, indices in wanted.items()):
            return taken
        capacity = max(1,
            self.state.device.storage_limit // framescene.OBJECT_BYTES) if self.state.device is not None else 0
        used = shapes.crowd_used
        made: list[tuple[list[int], bool]] = []
        for key, indices in wanted.items():
            flipped = key[1]
            if len(indices) < fewest[key] or used + len(indices) > capacity:
                continue
            used += len(indices)
            self.crowd_batch(entries, indices, heads, flipped, shapes)
            made.append((indices, flipped))
            taken.update(indices)
        shapes.crowd_used = used
        shapes.made_crowds = (entries, made, used)
        return taken

    def crowd_minimum(self, static: Static) -> int:
        """The fewest shapes like ``static`` that are drawn as a crowd: one for a figure posed by a skeleton, whose draw
        alone costs the frame more than a row of the crowd's columns does, else the instance minimum."""
        return 1 if static.skin is not None else self.state.instance_minimum()

    def crowds_allowed(self, view: ShapeView) -> bool:
        """Whether ``view`` may draw its crowds from a table: none of what makes a draw carry state of its own."""
        return not (view.sources or self.state.picking or view.wire is not None or view.request.capturing or view.hidden
                    or not self.state.instancing_enabled())

    def crowd_stamp(self, device: Device, view: ShapeView) -> tuple:
        """What the columns of the crowds are made under besides the shapes: the device, the palette's ranges, the
        winding and the scopes of the lights."""
        palette = self._skin.palette
        return crowdrows.stamp_of(device, None if palette is None else (palette.stamp, palette.generation),
            view.flip_winding,
                                  self.state.instance_minimum(), bool(view.scopes) or bool(view.environment_scope),
                                        self._storing.stores(device, view))

    def crowds_from_columns(self, device: Device, shapes: list, made_of: ViewShapes) -> frozenset:
        """Draw the crowds of the last frame's columns again where the shapes and their states are the same; the shapes
        drawn so, none where they are not.

        Each path's matrix is read from the holder it was made from, and the records are made again for the figures that
        moved or for all of them
        where the camera has.
        """
        rows = self.rows
        if not self.crowds_allowed(made_of.view) or not rows.select(shapes, self.crowd_stamp(device, made_of.view)):
            return frozenset()
        moved = [group.place() for group in rows.groups]
        palette = self._skin.palette
        if not all(group.pose(palette) for group in rows.groups):
            rows.forget()
            return frozenset()
        blocks = crowdrows.blocks_of(rows.groups, made_of.view.camera, moved)
        if any(each is None for each in blocks):
            rows.forget()
            return frozenset()
        for group, made in zip(rows.groups, blocks, strict=True):
            assert made is not None
            self.crowd_group_draw(group, made, made_of)
        made_of.crowd_shapes = set(rows.members)
        made_of.crowd_used = rows.used
        return rows.members

    def crowd_group_draw(self, group: crowdrows.CrowdGroup, blocks: bytes, shapes: ViewShapes) -> None:
        """The instanced draw of ``group``'s figures, with ``blocks`` for their records, and the batch of those that
        cast shadows."""
        first = group.first
        draw = Draw(first.mesh, b'', first.resources, first.cull,
                     framescene.turned_front_face(first.front_face, group.flipped != shapes.view.flip_winding), False,
                         0.0,
                     kind='mesh', mapping=first.mapping, extras=first.extras)
        draw.instanced, draw.instances = True, len(group)
        draw.token = first.token
        draw.skin = first.skin
        draw.instance_blocks = blocks
        draw.ray_worlds = group.worlds
        draw.movers = group.movers(self.state.frames)
        shapes.crowd_draws.append(draw)
        self._stats.instanceGroups += 1
        self._stats.instances += len(group)
        if group.casts:
            worlds, joints = group.casters()
            emissive = np.ascontiguousarray(group.tails[:,
                16:28]).view(np.float32) if group.tails.shape[1] >= 28 else None
            if emissive is not None and not group.all_cast:
                emissive = emissive[group.casting]
            shapes.crowd_casters.append(CasterBatch(first.mesh, worlds, joints, group.boxes, first.skin, group.poses(),
                emissive))

    def record_crowds(self, device: Device, shapes: list, made_of: ViewShapes) -> None:
        """Keep the crowds :meth:`crowd_batches` just drew as columns, where every figure of them is one a frame need
        ask nothing of again.

        Figures are kept whose pose a compute pass writes and whose pose the processor wrote, which each frame places in
        the palette as one block.
        """
        view = made_of.view
        if made_of.made_crowds is None or view.scopes or view.environment_scope:
            return      # a scoped light gives each figure a tail of its own
        entries, made, used = made_of.made_crowds
        groups = []
        for indices, flipped in made:
            members = [entries[index] for index in indices]
            statics = [static for _shape, static, _matrix, _path in members]
            if any(static.generated or static.sources for static in statics):
                return
            joints = ranges = None
            if statics[0].skin is not None:
                geometries = [static.skin for static in statics]
                computed = [each.skin_is_computed for each in geometries]
                if any(computed) and not all(computed):
                    return
                joints = [self._skin.joint_base(each) for each in geometries]
                if not all(computed):
                    palette = self._skin.skin_palette()
                    ranges = [palette.range_of(each) for each in geometries]
                    if any(held is None for held in ranges) or len({held.count for held in ranges
                        if held is not None}) != 1:
                        return
            groups.append(crowdrows.CrowdGroup([shape for shape, _s, _m, _p in members],
                [path for _sh, _s, _m, path in members], statics,
                                               [matrix for _sh, _s, matrix, _p in members], flipped, joints, ranges))
        self.rows.record(shapes, groups, used, self.crowd_stamp(device, view))

    def crowd_batch(self, entries: list, indices: list[int], heads: list[bytes], flipped: bool,
        shapes: ViewShapes) -> None:
        """The instanced draw of the figures ``indices`` of ``entries``, and the batch of those that cast shadows."""
        first = entries[indices[0]][1]
        blocks: list[bytes] = []
        casting: list[int] = []
        joints: list[float] = []
        view = shapes.view
        scoped = bool(view.scopes) or bool(view.environment_scope)
        for at, index in enumerate(indices):
            shape, static, _matrix, path = entries[index]
            tail = (framescene.scoped_tail(static.tail, view.scopes.mask(path),
                bool(view.environment_scope.mask(path)))
                    if scoped else static.tail)
            base = None
            if static.skin is not None:
                base = self._skin.joint_base(static.skin)
                tail = jointpalette.joint_scope(tail, base)
            blocks.append(heads[index] + tail)
            shapes.crowd_shapes.add(shape)
            if static.casts:
                casting.append(at)
                joints.append(0.0 if base is None else base + 1.0)
        draw = Draw(first.mesh, b'', first.resources, first.cull,
                     framescene.turned_front_face(first.front_face, flipped != view.flip_winding), False, 0.0,
                     kind='mesh', mapping=first.mapping, extras=first.extras)
        draw.instanced, draw.instances = True, len(indices)
        draw.token = first.token
        draw.skin = first.skin
        draw.instance_blocks = b''.join(blocks)
        draw.ray_worlds = np.asarray([entries[index][2] for index in indices], dtype=np.float64).reshape(-1, 4, 4)
        draw.movers = motionbuffers.Movers(
            [motionbuffers.token_of(entries[index][3]) for index in indices],
            np.asarray([entries[index][2] for index in indices], dtype=np.float64).reshape(-1, 4, 4),
            [self._skin.pose_stamp(entries[index][1].skin) for index in indices])
        shapes.crowd_draws.append(draw)
        self._stats.instanceGroups += 1
        self._stats.instances += len(indices)
        if casting:
            members = [entries[indices[at]] for at in casting]
            statics = [static for _shape, static, _m, _p in members]
            local = ((lambda: np.asarray(self._skin.posed_boxes_of(statics))) if first.skin is not None
                     else (lambda: np.broadcast_to(first.mesh.corners(), (len(statics), 8, 3))))
            shapes.crowd_casters.append(CasterBatch(
                first.mesh, np.asarray([matrix for _shape, _static, matrix, _path in members], dtype=np.float64),
                np.asarray(joints, dtype=np.float32) if first.skin is not None else None, local, first.skin,
                tuple(static.skin.skin_version for static in statics) if first.skin is not None else None,
                np.array([np.frombuffer(static.tail, np.float32, 3, 16) for static in statics])
                    if len(first.tail) >= 28 else None))
