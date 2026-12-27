"""A frame of a Vulkan device: its command buffer, its passes, and what it keeps until it has run."""
from __future__ import annotations

import weakref
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, Optional, cast

from OpenGL import vk

from OpenGLContext.backends.vulkan import audit as auditing, quirks as driver_quirks, formats, commands as recorders, encoders
from OpenGLContext.backends.vulkan.encoders import _VulkanComputeEncoder, _VulkanRenderEncoder
from OpenGLContext.backends.vulkan.pipelines import _VulkanBindGroup
from OpenGLContext.backends.vulkan.queries import _VulkanOcclusion, _VulkanReadback, _VulkanTimer
from OpenGLContext.backends.vulkan.resources import VulkanBuffer, VulkanTexture
from OpenGLContext.render.device import (
    BindGroup, Buffer, BufferUsage, ComputePassEncoder, Frame, GpuTimer, MeshPlan, OcclusionQueries, Readback, RenderPassEncoder, RunPlan, Texture, TextureFormat,
)

if TYPE_CHECKING:
    from OpenGLContext.backends.vulkan.device import VulkanDevice
    from OpenGLContext.render.framelist import FramePass


class _OpenFrame:
    """What a frame has recorded and not submitted, which the device gives up when the frame is collected without being submitted."""

    __slots__ = ('commands', 'readbacks', 'timers')

    def __init__(self, commands: Any, readbacks: list[Any], timers: list[Any]) -> None:
        self.commands = commands
        self.readbacks = readbacks
        self.timers = timers


class _VulkanFrame(Frame):
    def __init__(self, device: VulkanDevice) -> None:
        self.device = device
        self.commands: Any = device.begin_commands()
        #: What the recorded commands name, each once, held until they have run.
        self.kept: dict[object, None] = {}
        #: The mesh and run plans whose resources are in :attr:`kept`.
        self.planned: set[MeshPlan | RunPlan] = set()
        self.readbacks: list[_VulkanReadback] = []
        self.timers: list[Any] = []
        #: The passes begun in this command buffer, for the quirk that a pass after a certain one is preceded by a reset pass.
        self.passes = driver_quirks.PassTracker(driver_quirks.COLOUR_ONLY_AFTER_DEPTH in device.quirks)
        #: The layout each ``(texture, level, layer)`` drawn into was left in, where that is not the one it rests in.  The next command that may
        #: read one is preceded by a barrier that takes all of them to rest (:meth:`_settle`), so a pass ends with no barrier of its own.
        self.left: dict[tuple[VulkanTexture, int, int], int] = {}
        #: Whether a dispatch has written what no barrier has made visible.
        self.unseen = False
        self.recorded = _OpenFrame(self.commands, self.readbacks, self.timers)
        #: What the frame's commands are recorded with, None once it is submitted.
        self.record: Any = (recorders.TapedCommands(encoders.NATIVE, device.instance, device.handle, self.commands) if device.taped
                            else recorders.DirectCommands(self.commands))
        #: Where the pass being recorded begins on the tape (its words, what they name by address and the flushes before it), and its
        #: attachments, area and signature.
        self._began = (0, 0, 0)
        self._about: tuple[Any, ...] = ((), (0, 0), None)
        #: Whether a pass of a list has been played.
        self._replayed = False
        weakref.finalize(self, device._abandoned.append, self.recorded).atexit = False
        #: Where the frame was begun, for the device's audit.
        self.site = auditing.caller() if device.audit is not None else ''

    def abandon(self) -> None:
        self.commands = self.record = None
        self.device.abandon(self.recorded)

    def hold(self, group: BindGroup) -> None:
        assert isinstance(group, _VulkanBindGroup)
        self.hold_group(group)

    def hold_group(self, group: _VulkanBindGroup) -> None:
        """Hold ``group`` until the frame has run, which uses it from here on.

        The commands being recorded name its descriptor set, which a write to the set in place would make invalid, so the group counts as
        in use by the submission this frame is (``used``) from the first time the frame binds it.
        """
        self.kept[group] = None
        group.used = max(group.used, self.device.timeline.next_number)

    def open_record(self) -> Any:
        """What the frame's commands are recorded with; ``ValueError`` once it is submitted."""
        if self.record is None:
            raise ValueError('the frame has been submitted')
        return self.record

    def recording(self) -> Any:
        """The command buffer, holding every command recorded so far, for a caller that records into it itself.

        A command recorded through the frame after this is behind it only where the caller asks again.
        """
        self.open_record().flush()
        return self.commands

    def _settle(self, wanted: Sequence[tuple[VulkanTexture, int, int, int]] = (), memory: bool = True) -> None:
        """One barrier call that takes each ``(texture, layout, level, layer)`` of ``wanted`` to its layout and everything else drawn into to rest.

        Every earlier write is visible to the commands after it where ``memory``; without it, those of the images it moves are.
        """
        left = self.left
        moves: list[tuple[VulkanTexture, int, int, Optional[int], Optional[int]]] = []
        for texture, layout, level, layer in wanted:
            old = left.pop((texture, level, layer), texture.resting)
            if old != layout:
                moves.append((texture, old, layout, level, layer))
        for (texture, level, layer), old in left.items():
            moves.append((texture, old, texture.resting, level, layer))
        left.clear()
        if moves or memory:
            self.open_record().barrier([self.device._image_barrier(*move) for move in moves], memory)
        if memory:
            self.unseen = False

    def finish(self) -> None:
        """Take everything the frame drew into to rest, and make what it wrote visible to what is submitted after it; the last command recorded."""
        self._settle(memory=self.unseen)

    @contextmanager
    def compute_pass(self, writes: Sequence[Texture] = ()) -> Iterator[ComputePassEncoder]:
        self._settle()
        self.unseen = True
        self._mark()
        yield _VulkanComputeEncoder(self)

    def stamp(self, timer: GpuTimer, index: int) -> None:
        assert isinstance(timer, _VulkanTimer)
        record = self.open_record()
        record.reset_queries(timer.queries, index, 1)
        record.timestamp(timer.queries, index)
        self.kept[timer] = None

    def resolve(self, timer: GpuTimer, tag: Any = None) -> None:
        assert isinstance(timer, _VulkanTimer)
        timer.record(tag)
        self.timers.append(timer)

    def reset_occlusion(self, queries: OcclusionQueries) -> None:
        assert isinstance(queries, _VulkanOcclusion)
        self.open_record().reset_queries(queries.queries, 0, queries.count)
        self.kept[queries] = None

    def resolve_occlusion(self, queries: OcclusionQueries, used: int, tag: Any = None) -> None:
        assert isinstance(queries, _VulkanOcclusion)
        queries.record(used, tag)
        self.timers.append(queries)

    def read_texels(self, reads: Sequence[tuple[Texture, Sequence[tuple[int, int]]]]) -> Readback:
        device = self.device
        self._settle()
        commands = self.recording()
        parts: list[tuple[VulkanBuffer, int, type, int]] = []
        for texture, points in reads:
            assert isinstance(texture, VulkanTexture)
            kind, channels = formats.texel_layout(texture.format)
            if texture.format.texel_bytes != 4:
                raise ValueError('a texel of %s is not 4 bytes, which a readback takes' % (texture.format.value,))
            for x, y in points:
                if not (0 <= x < texture.width and 0 <= y < texture.height):
                    raise ValueError('the texel (%d, %d) is not in a %dx%d texture' % (x, y, texture.width, texture.height))
            staging = device.create_buffer(BufferUsage.COPY_DST, max(4 * len(points), 4))
            device.transition(commands, texture, texture.resting, vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL)
            for number, (x, y) in enumerate(points):
                region = texture.copy_region(0, 0, x, y, 1, 1)
                region.bufferOffset = 4 * number
                vk.vkCmdCopyImageToBuffer(
                    commands, texture.image, vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, staging.handle, 1, [region])
            device.transition(commands, texture, vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, texture.resting)
            self.kept[texture] = self.kept[staging] = None
            parts.append((staging, len(points), kind, channels))
        device.barrier(commands)
        readback = _VulkanReadback(device, parts)
        self.readbacks.append(readback)
        return readback

    def copy_buffer(self, source: Buffer, destination: Buffer, size: int, source_offset: int = 0,
                    destination_offset: int = 0) -> None:
        assert isinstance(source, VulkanBuffer) and isinstance(destination, VulkanBuffer)
        if (size % 4 or source_offset % 4 or destination_offset % 4 or size <= 0
                or source_offset < 0 or destination_offset < 0
                or source_offset + size > source.size or destination_offset + size > destination.size):
            raise ValueError('a copy of %d bytes from %d to %d does not fit the buffers in words'
                             % (size, source_offset, destination_offset))
        self._settle()
        commands = self.recording()
        vk.vkCmdCopyBuffer(commands, source.handle, destination.handle, 1,
                           [vk.VkBufferCopy(source_offset, destination_offset, size)])
        self.device.barrier(commands)
        self.kept[source] = self.kept[destination] = None

    def copy_texture(self, source: Texture, destination: Texture, width: int, height: int,
                     source_origin: tuple[int, int] = (0, 0), destination_origin: tuple[int, int] = (0, 0),
                     source_level: int = 0, destination_level: int = 0) -> None:
        assert isinstance(source, VulkanTexture) and isinstance(destination, VulkanTexture)
        if source.format is not destination.format:
            raise ValueError('a copy is between textures of one format')
        for texture, level, (x, y) in ((source, source_level, source_origin),
                                       (destination, destination_level, destination_origin)):
            level_width, level_height = texture.level_size(level)
            if x < 0 or y < 0 or x + width > level_width or y + height > level_height:
                raise ValueError('the rectangle leaves the %dx%d level' % (level_width, level_height))
        device = self.device
        self._settle()
        commands = self.recording()
        device.transitions(commands, [
            (source, source.resting, vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, None, None),
            (destination, destination.resting, vk.VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, None, None)])
        first = source.copy_region(source_level, 0, source_origin[0], source_origin[1], width, height)
        second = destination.copy_region(
            destination_level, 0, destination_origin[0], destination_origin[1], width, height)
        vk.vkCmdCopyImage(
            commands, source.image, vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,
            destination.image, vk.VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1,
            [vk.VkImageCopy(first.imageSubresource, first.imageOffset,
                            second.imageSubresource, second.imageOffset, first.imageExtent)])
        device.transitions(commands, [
            (source, vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, source.resting, None, None),
            (destination, vk.VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, destination.resting, None, None)])
        self.kept[source] = self.kept[destination] = None

    def generate_mipmaps(self, texture: Texture) -> None:
        assert isinstance(texture, VulkanTexture)
        self._settle()
        self.device.make_levels(self.recording(), texture)
        self.kept[texture] = None

    def _reset_pass(self, width: int, height: int) -> None:
        """A pass with no draws, one colour attachment and one depth attachment over a ``width`` by ``height`` area, none loaded or stored.

        The Intel Windows driver faults at a colour-only pass after a pass with depth and other than one colour attachment
        (:data:`~OpenGLContext.backends.vulkan.quirks.COLOUR_ONLY_AFTER_DEPTH`); this pass is the one the driver is given before it.
        """
        colour, depth = self.device.reset_images(width, height)
        drawn = vk.VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL
        deep = int(vk.VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL)
        made = colour.attachments.get(('reset',))
        if made is None:
            made = colour.attachments[('reset',)] = vk.VkRenderingAttachmentInfo(
                imageView=colour.view(vk.VK_IMAGE_VIEW_TYPE_2D, 0, 1, 0, 1), imageLayout=drawn,
                loadOp=vk.VK_ATTACHMENT_LOAD_OP_DONT_CARE, storeOp=vk.VK_ATTACHMENT_STORE_OP_DONT_CARE)
        made_depth = depth.attachments.get(('reset',))
        if made_depth is None:
            made_depth = depth.attachments[('reset',)] = vk.VkRenderingAttachmentInfo(
                imageView=depth.view(vk.VK_IMAGE_VIEW_TYPE_2D, 0, 1, 0, 1), imageLayout=deep,
                loadOp=vk.VK_ATTACHMENT_LOAD_OP_DONT_CARE, storeOp=vk.VK_ATTACHMENT_STORE_OP_DONT_CARE)
        if driver_quirks.RESET_SIZE is not None:
            width, height = driver_quirks.RESET_SIZE
        info = vk.VkRenderingInfo(
            renderArea=vk.VkRect2D(extent=vk.VkExtent2D(width, height)), layerCount=1, pColorAttachments=[made])
        info.pDepthAttachment = made_depth
        moved = self.device._image_barrier
        record = self.open_record()
        record.barrier([moved(colour, colour.resting, drawn, 0, 0), moved(depth, depth.resting, deep, 0, 0)], True)
        record.begin_rendering(info)
        record.end_rendering()
        record.barrier([moved(colour, drawn, colour.resting, 0, 0), moved(depth, deep, depth.resting, 0, 0)], False)
        self.kept[colour] = None
        self.kept[depth] = None

    @contextmanager
    def render_pass(
        self, color: Optional[Texture], depth: Optional[Texture] = None,
        clear: Optional[Sequence[float]] = (0.0, 0.0, 0.0, 1.0), depth_layer: int = 0,
        color_layer: int = 0, color_level: int = 0, keep_depth: bool = False,
        extra_colors: Sequence[Texture] = (), extra_clears: Sequence[Optional[Sequence[float]]] = (),
        depth_clear: float = 1.0, depth_read_only: bool = False,
    ) -> Iterator[RenderPassEncoder]:
        if color is None and depth is None:
            raise ValueError('a render pass has a colour or a depth target')
        record = self.open_record()
        device = self.device
        colours: list[tuple[VulkanTexture, int, int, Optional[Sequence[float]]]] = []
        if color is not None:
            assert isinstance(color, VulkanTexture)
            colours.append((color, color_layer, color_level, clear))
        for number, texture in enumerate(extra_colors):
            assert isinstance(texture, VulkanTexture)
            own = extra_clears[number] if number < len(extra_clears) else clear
            colours.append((texture, 0, 0, own))
        if depth is not None:
            assert isinstance(depth, VulkanTexture)
            width, height = depth.level_size(0)
            depth.check_layer(0, depth_layer)
        if colours:
            width, height = colours[0][0].level_size(colours[0][2])
        drawn = vk.VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL
        attachments = []
        named: list[tuple[Any, ...]] = []
        wanted: list[tuple[VulkanTexture, int, int, int]] = []
        for texture, layer, level, value in colours:
            texture.check_layer(level, layer)
            wanted.append((texture, drawn, level, layer))
            key = (level, layer, None if value is None else tuple(value))
            attached = texture.attachments.get(key)
            if attached is None:
                attached = texture.attachments[key] = vk.VkRenderingAttachmentInfo(
                    imageView=texture.view(vk.VK_IMAGE_VIEW_TYPE_2D, level, 1, layer, 1), imageLayout=drawn,
                    loadOp=vk.VK_ATTACHMENT_LOAD_OP_LOAD if value is None else vk.VK_ATTACHMENT_LOAD_OP_CLEAR,
                    storeOp=vk.VK_ATTACHMENT_STORE_OP_STORE, clearValue=_clear_colour(texture.format, value))
            attachments.append(attached)
            named.append((weakref.ref(texture), key))
        deepest: Any = None
        if depth is not None:
            assert isinstance(depth, VulkanTexture)
            if depth_read_only:
                layout = (depth.resting if depth.resting == vk.VK_IMAGE_LAYOUT_DEPTH_STENCIL_READ_ONLY_OPTIMAL
                          else int(vk.VK_IMAGE_LAYOUT_GENERAL))
                load, store = vk.VK_ATTACHMENT_LOAD_OP_LOAD, vk.VK_ATTACHMENT_STORE_OP_NONE
            else:
                layout = int(vk.VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL)
                load = vk.VK_ATTACHMENT_LOAD_OP_LOAD if keep_depth else vk.VK_ATTACHMENT_LOAD_OP_CLEAR
                store = vk.VK_ATTACHMENT_STORE_OP_STORE
            wanted.append((depth, layout, 0, depth_layer))
            depth_key = ('depth', depth_layer, layout, int(load), int(store), depth_clear)
            attached = depth.attachments.get(depth_key)
            if attached is None:
                attached = depth.attachments[depth_key] = vk.VkRenderingAttachmentInfo(
                    imageView=depth.view(vk.VK_IMAGE_VIEW_TYPE_2D, 0, 1, depth_layer, 1), imageLayout=layout,
                    loadOp=load, storeOp=store,
                    clearValue=vk.VkClearValue(depthStencil=vk.VkClearDepthStencilValue(depth_clear, 0)))
            deepest = attached
            named.append((weakref.ref(depth), depth_key))
            self.kept[depth] = None
        info = device.rendering_info((width, height, *named), width, height, attachments, deepest, depth is not None and depth.format.has_stencil)
        if device.audit is not None:
            device.audit.uses_resources(self.recording(), [each[0] for each in colours] + ([depth] if depth is not None else []))
        signature = driver_quirks.PassSignature(len(colours), depth is not None)
        if self.passes.begin(signature):
            self._reset_pass(width, height)
        # Every earlier write is visible, the attachments are in the layouts they are drawn in and what was drawn into before is at rest, with one call.
        self._settle(wanted)
        encoder = _VulkanRenderEncoder(self)
        self._mark(tuple(wanted), (width, height), signature)
        record.begin_rendering(info)
        try:
            encoder.set_area(0, 0, width, height)
            encoder.set_shading_rate(1, 1)
            yield encoder
        finally:
            record.end_rendering()
            for texture, layout, level, layer in wanted:
                self.kept[texture] = None
                if layout != texture.resting:
                    self.left[texture, level, layer] = layout

    # -- the passes of a list ---------------------------------------------------------------

    def _mark(self, wanted: tuple[tuple[VulkanTexture, int, int, int], ...] = (), area: tuple[int, int] = (0, 0), signature: Any = None) -> None:
        """The commands of a pass begin here: what a kept pass needs of it besides its words."""
        record = self.record
        if type(record) is recorders.TapedCommands:
            self._began = (len(record.words), len(record.alive), record.flushes)
            self._about = (wanted, area, signature)

    def replay(self, listed: FramePass) -> None:
        """Record ``listed``, from the words kept of it where one of the last frames had a pass like it."""
        record = self.open_record()
        if self.watched or type(record) is not recorders.TapedCommands:
            super().replay(listed)
            return
        kept_passes = self.device.kept_passes
        if not self._replayed:
            self._replayed = True
            kept_passes.begin_frame()
        key = listed.key()
        if key is None:
            super().replay(listed)
            return
        try:
            found = kept_passes.get(key)
        except TypeError:
            # A command was given a list, so the pass has nothing to be found by.
            super().replay(listed)
            return
        if found is not None:
            self._replay_kept(record, found)
            return
        before, self.kept = self.kept, {}
        try:
            super().replay(listed)
        finally:
            named, self.kept = self.kept, before
            before.update(named)
        words, alive, flushes = self._began
        if record.flushes == flushes:
            wanted, area, signature = self._about
            kept_passes.put(key, recorders.KeptPass(
                record.words[words:], tuple(record.alive[alive:]), tuple([weakref.ref(each) for each in named]),
                tuple([(weakref.ref(texture), layout, level, layer) for texture, layout, level, layer in wanted]), area, signature))

    def _replay_kept(self, record: recorders.TapedCommands, found: recorders.KeptPass) -> None:
        """Record the pass ``found`` was made from, behind the barrier this frame needs ahead of it.

        The pass being played names each resource of ``found``, so each is alive.
        """
        wanted = [(cast(VulkanTexture, texture()), layout, level, layer) for texture, layout, level, layer in found.wanted]
        if wanted:
            if self.passes.begin(found.signature):
                self._reset_pass(*found.area)
            self._settle(wanted)
        else:
            self._settle()
            self.unseen = True
        record.words.extend(found.words)
        record.alive.append(found)
        kept = self.kept
        number = self.device.timeline.next_number
        for each in found.resources:
            resource = each()
            kept[resource] = None
            if type(resource) is _VulkanBindGroup and resource.used < number:
                resource.used = number
        for texture, layout, level, layer in wanted:
            if layout != texture.resting:
                self.left[texture, level, layer] = layout


def _clear_colour(format: TextureFormat, value: Optional[Sequence[float]]) -> Any:
    """The ``VkClearValue`` of a colour target, whole numbers for an integer format."""
    made = vk.VkClearValue()
    if value is not None:
        if format is TextureFormat.R32_UINT:
            made.color = vk.VkClearColorValue(uint32=tuple(int(part) for part in value))
        else:
            made.color = vk.VkClearColorValue(float32=tuple(float(part) for part in value))
    return made
