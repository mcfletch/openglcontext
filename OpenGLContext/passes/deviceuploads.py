"""The buffers a device pass's frame is drawn from: object, frame, shadow and mapping blocks, instance and state tables,
and the lights and tile lists.

:class:`DeviceUploads` keeps each buffer from frame to frame and makes a larger one when a frame needs it.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Optional

import numpy as np

from OpenGLContext.passes import (
    webgpuscene, webgpushadow, webgpustate, webgpulights, webgpulightbin, webgpulightstore)
from OpenGLContext.passes.devicedraw import (CasterRun, Draw, Planned)
from OpenGLContext.passes.devicestate import FrameState
from OpenGLContext.passes.deviceskin import DeviceSkin
from OpenGLContext.passes.devicestatics import DeviceStatics
from OpenGLContext.render.device import (
    Buffer, BufferUsage, Device, Frame, Texture,
)
from OpenGLContext.scenegraph import texturemapping

log = logging.getLogger(__name__)


class DeviceUploads:
    """The buffers of a pass's frames, written once each frame on one device."""

    def __init__(self, state: FrameState, skin: DeviceSkin, statics: DeviceStatics, states: webgpustate.StateTable,
                 mirror_states: webgpustate.StateTable, zone_states: webgpustate.StateTable,
                 forget_bindings: Callable[[], None]) -> None:
        self.state = state
        self._skin = skin
        self._statics = statics
        #: The per-draw state tables of the frame's draws, its mirrors and its zones.
        self._states = states
        self._mirror_states = mirror_states
        self._zone_states = zone_states
        #: Lets go the bind groups made with a buffer that is made again.
        self._forget_bindings = forget_bindings
        self.mappings: Optional[Buffer] = None
        self.instances: Optional[Buffer] = None
        self.caster_views: Optional[Buffer] = None
        self.frame_buffer: Optional[Buffer] = None
        #: Every draw's object block, one per ``stride`` bytes, in one buffer.
        self.objects: Optional[Buffer] = None
        self.frame_stride = 0
        #: The lights, their projection and the rectangle of the last frame's first view, which
        #: :func:`~OpenGLContext.passes.webgpudebug.light_counts` bins again.
        self.view_lights: Optional[tuple[np.ndarray, np.ndarray, tuple[float, float, float, float]]] = None
        #: Whether any view of the frame being drawn reads a shadow map (:meth:`upload`).
        self.mapped = True
        #: The compute passes that bin the lights of a frame's views into tiles.
        self.light_bin: Optional[webgpulightbin.LightBin] = None
        self.indirect: Optional[Buffer] = None
        #: The ``Shadows`` blocks of a frame, a part's own for each part and one of no shadows after them.
        self.shadow_buffer: Optional[Buffer] = None
        self.shadow_stride = 0
        self.shadow_off_slot = 0
        self.state_buffer: Optional[Buffer] = None
        self.zone_buffer: Optional[Buffer] = None
        #: The lights of the frame and the tile lists of its views (:mod:`~OpenGLContext.passes.webgpulightstore`), made
        #: with the first frame.
        self.light_store: Optional[webgpulightstore.LightStore] = None
        self.mirror_buffer: Optional[Buffer] = None

    def upload_lights(self, device: Device, stack: list['Planned'], sample_origin: int) -> None:
        """Write the lights and tile lists of ``stack``'s views, and tell each view's frame block where they are.

        ``sample_origin`` is the frame the noise of the sampled shadows is counted from.
        """
        if self.light_store is None:
            self.light_store = webgpulightstore.LightStore(device)
            self._forget_bindings()
        store = self.light_store
        serial = store.serial
        places = store.write([plan.view_lights for plan in stack])
        if store.serial != serial:
            self._forget_bindings()
        for plan, place in zip(stack, places, strict=True):
            plan.frame_block = webgpuscene.with_light_info(plan.frame_block, *place,
                seed=self.state.frames - sample_origin, select_from=plan.view_lights.select_from)
        first = stack[0]
        lit = first.view_lights
        shape = lit.on_device.area if lit.on_device is not None else None
        if shape is None and lit.tiles is not None:
            shape = (0.0, 0.0, float(lit.tiles.grid[0] * webgpulights.TILE),
                float(lit.tiles.grid[1] * webgpulights.TILE))
        self.view_lights = None if shape is None else (lit.rows, np.asarray(first.clip_projection, dtype=np.float64),
            shape)

    def bin_lights_behind(self, device: Device, frame: Frame, plan: 'Planned', depth: Texture) -> None:
        """Record the passes that make the tile lists of ``plan``, a view whose opaque ``depth`` its prepass has drawn:
        a light wholly behind a
        tile's farthest surface is left out of the tile's list."""
        self.bin_views(device, frame, [plan], depth)

    def bin_views(self, device: Device, frame: Frame, plans: list['Planned'], depth: Optional[Texture] = None) -> None:
        views = []
        for plan in plans:
            tiles = plan.view_lights.on_device
            if tiles is None:
                continue
            first, base = (int(word) for word in np.frombuffer(plan.frame_block, dtype=np.uint32, count=2,
                offset=webgpuscene.LIGHT_INFO_OFFSET))
            if base != webgpuscene.NO_TILES:
                views.append((tiles, first, plan.view_lights.count, base))
        if views:
            assert self.light_store is not None
            if self.light_bin is None:
                self.light_bin = webgpulightbin.LightBin(device)
            self.light_bin.run(frame, views, self.light_store.lights, self.light_store.tiles, depth)

    def upload(self, device: Device, planned: Planned, sample_origin: int) -> None:
        """Write the frame's blocks: every draw's object block, the frame blocks and the shadow block.

        The object blocks of the colour pass and of every shadow map go into one
        buffer, a block to each ``uniform_alignment`` step, in a single write;
        each draw is given the offset of its own block.
        """
        if self._skin.palette is not None:
            self._skin.palette.flush()
        if self._statics.map_table is not None:
            self._statics.map_table.sync()
        align = device.uniform_alignment
        stride = -(-webgpuscene.OBJECT_BYTES // align) * align
        stack = planned.generated_plans + (planned.stack or [planned])
        lists = [[d for d in each if not d.instanced and d.kind not in ('node', 'shadow_set')]
                 for each in (*(drawn for plan in stack for drawn in (plan.draws, plan.pick_draws, plan.motion_draws)),
                     *planned.layer_draws)]
        # A shadow map's single casters are one draw whose object blocks are made, a stride apart, as the map is
        # planned.
        sets = [d for each in planned.layer_draws for d in each if isinstance(d, CasterRun)]
        total = sum(len(each) for each in lists) + sum(len(d) for d in sets)
        needed = stride * total
        if total:
            if self.objects is None or self.objects.size < needed:
                capacity = max(needed, 2 * (self.objects.size if self.objects else 0))
                self.objects = device.create_buffer(BufferUsage.UNIFORM, size=capacity)
                self._forget_bindings()
            blocks = bytearray(needed)
            at = 0
            for each in lists:
                for draw in each:
                    draw.offset = at
                    blocks[at:at + len(draw.block)] = draw.block
                    at += stride
            for draw in sets:
                assert draw.stride == stride, 'a map\'s casters are made for the stride the device binds at'
                draw.offset = at
                blocks[at:at + len(draw.blocks)] = draw.blocks
                at += len(draw.blocks)
            self.objects.write(bytes(blocks))
        self.upload_mappings(device, [d for plan in stack for d in plan.draws + plan.pick_draws + plan.motion_draws])
        self.upload_states(device)
        self.instances = self.upload_instances(
            device, self.instances, [d for plan in stack for d in plan.draws], webgpuscene.OBJECT_BYTES,
            BufferUsage.STORAGE)
        self.upload_parts(device, [d for plan in stack for d in plan.draws if d.parts is not None])
        self.caster_views = self.upload_instances(
            device, self.caster_views, [d for each in planned.layer_draws for d in each], webgpuscene.CASTER_BYTES,
            BufferUsage.STORAGE)
        self.upload_lights(device, stack, sample_origin)
        frames = [plan.frame_block for plan in stack] + planned.layer_blocks
        for slot, plan in enumerate(stack):
            plan.frame_slot = slot
        self.frame_stride = -(-webgpuscene.FRAME_BYTES // align) * align
        wanted = self.frame_stride * len(frames)
        if self.frame_buffer is None or self.frame_buffer.size < wanted:
            self.frame_buffer = device.create_buffer(BufferUsage.UNIFORM, size=max(wanted, 2 * (
                self.frame_buffer.size if self.frame_buffer else 0)))
            self._forget_bindings()
        packed = bytearray(wanted)
        for index, block in enumerate(frames):
            packed[index * self.frame_stride:index * self.frame_stride + len(block)] = block
        self.frame_buffer.write(bytes(packed))
        # Each part reads the shadow maps through its own camera, which a block of its own holds; a part that reads none
        # has the last.
        self.shadow_stride = -(-webgpushadow.SHADOWS_BYTES // align) * align
        blocks_wanted = self.shadow_stride * (len(stack) + 1)
        if self.shadow_buffer is None or self.shadow_buffer.size < blocks_wanted:
            self.shadow_buffer = device.create_buffer(BufferUsage.UNIFORM, size=blocks_wanted)
            self._forget_bindings()
        blocks_packed = bytearray(blocks_wanted)
        for slot, plan in enumerate(stack):
            plan.shadow_slot = slot
            blocks_packed[slot * self.shadow_stride:slot * self.shadow_stride
                + len(plan.shadow_block)] = plan.shadow_block
        self.shadow_off_slot = len(stack)
        self.shadow_buffer.write(bytes(blocks_packed))
        # The lit pipelines of a frame with no shadow map are made without the maps' lookups.
        self.mapped = any(webgpushadow.holds_maps(plan.shadow_block) for plan in stack)

    def upload_states(self, device: Device) -> None:
        """Write the frame's table of states: the draws that have a LocalFog, planes or a baked light index it.

        The buffer holds the empty state at least, which a draw with none reads, and is written only for a frame that
        has more.
        """
        data = self._states.data()
        if self.state_buffer is None or self.state_buffer.size < len(data):
            held = 0 if self.state_buffer is None else self.state_buffer.size
            self.state_buffer = device.create_buffer(BufferUsage.STORAGE, size=max(len(data), 2 * held))
            self._forget_bindings()
        if len(self._states) > 1:
            self.state_buffer.write(data)
        mirrors = self._mirror_states.data()
        if self.mirror_buffer is None or self.mirror_buffer.size < len(mirrors):
            held = 0 if self.mirror_buffer is None else self.mirror_buffer.size
            self.mirror_buffer = device.create_buffer(BufferUsage.STORAGE, size=max(len(mirrors), 2 * held))
            self._forget_bindings()
        if len(self._mirror_states) > 1:
            self.mirror_buffer.write(mirrors)
        zones = self._zone_states.data()
        if self.zone_buffer is None or self.zone_buffer.size < len(zones):
            held = 0 if self.zone_buffer is None else self.zone_buffer.size
            self.zone_buffer = device.create_buffer(BufferUsage.STORAGE, size=max(len(zones), 2 * held))
            self._forget_bindings()
        if len(self._zone_states) > 1:
            self.zone_buffer.write(zones)

    def upload_instances(self, device: Device, held: Optional[Buffer], draws: list[Draw], record: int,
                         usage: BufferUsage) -> Optional[Buffer]:
        """Write the records of ``draws``' instances into one table, ``record`` bytes each, and give each draw its
        first.

        Returns the buffer the table is in, ``held`` while it is large enough and a larger one when it is not;
        None where no draw is instanced and there is nothing to read from it.
        """
        instanced = [d for d in draws if d.instanced]
        if not instanced:
            return held
        at = 0
        for draw in instanced:
            draw.first_instance = at
            at += draw.instances
        data = b''.join(d.instance_blocks for d in instanced)
        assert len(data) == at * record, 'every instance has a record of %d bytes' % record
        if held is None or held.size < len(data):
            held = device.create_buffer(usage, size=min(max(len(data), 2 * (held.size if held else 0)),
                                                         max(device.storage_limit, len(data))))
            self._forget_bindings()
        held.write(data)
        return held

    def upload_parts(self, device: Device, runs: list[Draw]) -> None:
        """Write the indirect records of the multi-draws ``runs``, each in order and last first, once their instances
        are placed."""
        if not runs:
            return
        parts = [draw.parts for draw in runs]
        found = [each for each in parts if each is not None]
        assert len(found) == len(parts), 'a multi-draw has its records'
        data, offsets = webgpuscene.indirect_records(found, [draw.first_instance for draw in runs])
        for draw, records, offset in zip(runs, found, offsets, strict=True):
            draw.parts_at, draw.parts_back_at = offset, offset + webgpuscene.RECORD_BYTES * len(records)
        if self.indirect is None or self.indirect.size < len(data):
            self.indirect = device.create_buffer(BufferUsage.INDIRECT, size=max(len(data), 2 * (
                self.indirect.size if self.indirect else 0)))
        self.indirect.write(data)

    def upload_mappings(self, device: Device, draws: list[Draw]) -> None:
        """Write the distinct mapping blocks of the frame's lit draws, one to each ``uniform_alignment`` step.

        The first block is the identity, which a draw with no transform reads; each draw is given the
        offset of its block.
        """
        stride = -(-webgpuscene.MAPPING_BYTES // device.uniform_alignment) * device.uniform_alignment
        identity = webgpuscene.mapping_bytes(texturemapping.IDENTITY)
        offsets = {identity: 0}
        for draw in draws:
            if draw.mapping is None:
                continue
            at = offsets.get(draw.mapping)
            if at is None:
                at = offsets[draw.mapping] = len(offsets) * stride
            draw.mapping_offset = at
        needed = stride * len(offsets)
        if self.mappings is None or self.mappings.size < needed:
            capacity = max(needed, 2 * (self.mappings.size if self.mappings else 0), 4 * stride)
            self.mappings = device.create_buffer(BufferUsage.UNIFORM, size=capacity)
            self._forget_bindings()
        packed = bytearray(needed)
        for block, at in offsets.items():
            packed[at:at + len(block)] = block
        self.mappings.write(bytes(packed))
