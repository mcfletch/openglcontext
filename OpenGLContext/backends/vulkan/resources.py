"""The buffers, textures and samplers of a Vulkan device, and the device's calls that make and read them."""
from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from typing import TYPE_CHECKING, Any, Optional, cast

import numpy as np
from OpenGL import vk

from OpenGLContext.backends.vulkan import formats
from OpenGLContext.backends.vulkan.memory import Allocation, MemoryPool
from OpenGLContext.backends.vulkan.placement import kind_of
from OpenGLContext.render.device import (
    BindingKind, Buffer, BufferHint, BufferUsage, CompareFunction, Device, DeviceUnavailable, FilterMode, MipmapMode, Sampler, Texture, TextureFormat, TextureUsage, WrapMode,
)

if TYPE_CHECKING:
    from OpenGLContext.backends.vulkan.device import VulkanDevice
    from OpenGLContext.backends.vulkan.submission import Timeline

__all__ = ['VulkanBuffer', 'VulkanResources', 'VulkanSwapImage', 'VulkanTexture']


_FILTER_WORDS = {'nearest': FilterMode.NEAREST, 'linear': FilterMode.LINEAR}


_WRAP_WORDS = {'repeat': WrapMode.REPEAT, 'clamp': WrapMode.CLAMP_TO_EDGE, 'mirror': WrapMode.MIRROR_REPEAT}


def _destroyer(destroy: Callable[..., Any], device: Any, handle: Any) -> Callable[[], None]:
    def run() -> None:
        destroy(device, handle)

    return run


@contextmanager
def _unmade_on_error(destroy: Callable[..., Any], device: Any, handle: Any) -> Iterator[None]:
    """Destroy ``handle`` where the block, which makes it usable, raises."""
    try:
        yield
    except BaseException:
        destroy(device, handle)
        raise


@contextmanager
def _released_on_error(pool: MemoryPool, place: Allocation) -> Iterator[None]:
    """Give ``place`` back to ``pool`` where the block raises."""
    try:
        yield
    except BaseException:
        pool.release(place)
        raise


def _bytes_of(data: Any) -> memoryview:
    if isinstance(data, np.ndarray):
        data = np.ascontiguousarray(data)
    view = memoryview(data)
    if not view.c_contiguous:
        view = memoryview(view.tobytes())
    return view.cast('B')


class VulkanBuffer(Buffer):
    """A buffer in device memory.

    Where :attr:`~OpenGLContext.backends.vulkan.placement.Kind.mapped` its memory is host-visible, coherent and mapped for as long as
    the buffer lives, and the host writes and reads it in place.  A buffer of the :attr:`~OpenGLContext.backends.vulkan.placement.Kind.DEVICE`
    kind is device-local: every write is a copy from staging memory that runs ahead of the next submission, and a read copies it out.
    """

    def __init__(self, device: VulkanDevice, size: int, usage: BufferUsage, device_address: bool,
                 extra_usage: int, data: Optional[memoryview] = None, clear: bool = True, hint: Optional[BufferHint] = None) -> None:
        self.device = device
        self.size = size
        self.usage = usage
        self.hint = hint
        self.kind = kind_of(usage, hint, device.discrete)
        self.device_address, self.extra_usage = device_address, extra_usage
        #: The number of the last submission, or upload, that uses the buffer.
        self.used = 0
        flags = int(vk.VK_BUFFER_USAGE_TRANSFER_SRC_BIT | vk.VK_BUFFER_USAGE_TRANSFER_DST_BIT) | extra_usage
        for named, bit in (
                (BufferUsage.VERTEX, vk.VK_BUFFER_USAGE_VERTEX_BUFFER_BIT),
                (BufferUsage.INDEX, vk.VK_BUFFER_USAGE_INDEX_BUFFER_BIT),
                (BufferUsage.UNIFORM, vk.VK_BUFFER_USAGE_UNIFORM_BUFFER_BIT),
                (BufferUsage.STORAGE, vk.VK_BUFFER_USAGE_STORAGE_BUFFER_BIT),
                (BufferUsage.INDIRECT, vk.VK_BUFFER_USAGE_INDIRECT_BUFFER_BIT)):
            if usage & named:
                flags |= bit
        if device_address:
            flags |= vk.VK_BUFFER_USAGE_SHADER_DEVICE_ADDRESS_BIT
        handle = device.handle
        self.handle = vk.vkCreateBuffer(handle, vk.VkBufferCreateInfo(size=size, usage=flags))
        with _unmade_on_error(vk.vkDestroyBuffer, handle, self.handle):
            requirements = vk.vkGetBufferMemoryRequirements(handle, self.handle)
            place = device.reserve(requirements, 0, 'buffer', device_address, self.kind)
            with _released_on_error(device.memory, place):
                vk.vkBindBufferMemory(handle, self.handle, place.handle.memory, place.offset)
        #: The buffer's bytes where the host reads and writes them in place, None for a buffer reached by copies.
        self._view: Optional[memoryview] = (
            memoryview(place.handle.view)[place.offset:place.offset + size].cast('B')
            if self.kind.mapped and place.handle.view is not None else None)
        # A new buffer holds its data, and zeros where it has none, as the interface's other devices give it.
        given = 0 if data is None else len(data)
        if self._view is not None:
            if data is not None:
                self._view[:given] = data
            if clear:
                np.frombuffer(self._view, np.uint8)[given:] = 0
        self.address = int(vk.vkGetBufferDeviceAddress(
            handle, vk.VkBufferDeviceAddressInfo(buffer=self.handle))) if device_address else 0
        buffer, pool = self.handle, device.memory

        def destroy() -> None:
            vk.vkDestroyBuffer(handle, buffer)
            pool.release(place)

        if device.audit is not None:
            device.audit.track(self, 'buffer', handle=self.handle, size=size, address=self.address,
                               place=(place.handle, place.offset, size))
        device.own(self, destroy)
        if self._view is None:
            if data is not None:
                self._copy_in(data, 0)
            if clear:
                self._zero(given, size)

    def write(self, data: Any, offset: int = 0) -> None:
        device = self.device
        device.alive()
        view = _bytes_of(data)
        if offset < 0 or offset + len(view) > self.size:
            raise ValueError('%d bytes at %d do not fit a buffer of %d' % (len(view), offset, self.size))
        if not len(view):
            return
        if self._view is not None and device.timeline.finished(self.used):
            self.fill(view, offset)
            return
        # A buffer the host cannot reach, or a submission or an upload that has not run reads the buffer: the write goes behind it.
        self._copy_in(view, offset)

    def _copy_in(self, data: memoryview, offset: int) -> None:
        """Record a copy of ``data`` from staging memory to ``offset`` of the buffer, which runs ahead of the next submission."""
        timeline = self.device.timeline
        staging, at = timeline.stage(data)
        uploads = timeline.uploads_for(self)
        vk.vkCmdCopyBuffer(uploads, staging.handle, self.handle, 1, [vk.VkBufferCopy(at, offset, len(data))])
        timeline.written(self)
        timeline.keep(self)
        self.used = timeline.next_number

    def _zero(self, start: int, end: int) -> None:
        """Record the clearing of the bytes from ``start`` to ``end``, which runs ahead of the next submission.

        A fill takes whole words; the bytes of a word that ``start`` or ``end`` cuts are written by copies.
        """
        if end <= start:
            return
        first, last = min(end, -(-start // 4) * 4), max(start, end // 4 * 4)
        if first > start:
            self._copy_in(memoryview(bytes(first - start)), start)
        if last > first:
            timeline = self.device.timeline
            vk.vkCmdFillBuffer(timeline.uploads_for(self), self.handle, first, last - first, 0)
            timeline.written(self)
            timeline.keep(self)
            self.used = timeline.next_number
        if end > max(last, first):
            self._copy_in(memoryview(bytes(end - max(last, first))), max(last, first))

    def copy_from(self, source: VulkanBuffer) -> None:
        """Copy all of ``source`` to the start of this buffer, on the device, behind what has been submitted that uses either."""
        if source.size > self.size:
            raise ValueError('%d bytes do not fit a buffer of %d' % (source.size, self.size))
        device = self.device
        device.alive()
        timeline = device.timeline
        uploads = timeline.uploads()
        vk.vkCmdCopyBuffer(uploads, source.handle, self.handle, 1, [vk.VkBufferCopy(0, 0, source.size)])
        device.barrier(uploads)
        timeline.keep(self)
        timeline.keep(source)
        self.used = source.used = timeline.next_number

    def fill(self, view: memoryview, offset: int) -> None:
        """Put ``view`` in the buffer now; nothing the GPU has yet to run reads it."""
        assert self._view is not None, 'a buffer the host cannot reach is written by a copy'
        if self.device.audit is not None:
            self.device.audit.host_write(self)
        self._view[offset:offset + len(view)] = view

    def read(self, size: int, offset: int = 0) -> bytes:
        """``size`` bytes from ``offset``, once everything submitted that uses the buffer has run."""
        device = self.device
        device.alive()
        if self._view is None:
            if offset < 0 or size < 0 or offset + size > self.size:
                raise ValueError('%d bytes at %d are not in a buffer of %d' % (size, offset, self.size))
            if not size:
                return b''
            staging = device.create_buffer(BufferUsage.COPY_DST, size)
            with device.immediate() as commands:
                device.barrier(commands)
                vk.vkCmdCopyBuffer(commands, self.handle, staging.handle, 1, [vk.VkBufferCopy(offset, 0, size)])
                device.barrier(commands)
            return staging.read(size)
        if not device.timeline.finished(self.used):
            device.timeline.wait_for(self.used)
        return bytes(self._view[offset:offset + size])


class VulkanTexture(Texture):
    """An image in device memory, resting in the layout its usage is read in."""

    def __init__(self, device: VulkanDevice, width: int, height: int, format: TextureFormat, usage: TextureUsage,
                 layers: int, mip_levels: int, cube: bool, depth: int, samples: int) -> None:
        self.device = device
        #: The ``VkImageMemoryBarrier`` and the ``VkRenderingAttachmentInfo`` of this image already made, by what they say.
        self.barriers: dict[tuple[Any, ...], Any] = {}
        self.attachments: dict[tuple[Any, ...], Any] = {}
        self._table_entry: Optional[Any] = None
        #: The regions of the blits that make the mip levels, once they have been made.
        self.mip_blits: Optional[list[list[Any]]] = None
        self.width, self.height, self.format, self.usage = width, height, format, usage
        self.layers, self.mip_levels, self.cube, self.depth = layers, mip_levels, cube, depth
        self.samples = samples
        self.vk_format = formats.TEXTURES[format]
        if format is TextureFormat.DEPTH24_STENCIL8:
            self.aspect = int(vk.VK_IMAGE_ASPECT_DEPTH_BIT | vk.VK_IMAGE_ASPECT_STENCIL_BIT)
        elif format.is_depth:
            self.aspect = int(vk.VK_IMAGE_ASPECT_DEPTH_BIT)
        else:
            self.aspect = int(vk.VK_IMAGE_ASPECT_COLOR_BIT)
        flags = int(vk.VK_IMAGE_USAGE_TRANSFER_SRC_BIT | vk.VK_IMAGE_USAGE_TRANSFER_DST_BIT)
        if usage & TextureUsage.SAMPLED:
            flags |= vk.VK_IMAGE_USAGE_SAMPLED_BIT
        if usage & TextureUsage.STORAGE:
            flags |= vk.VK_IMAGE_USAGE_STORAGE_BIT
        if usage & TextureUsage.RENDER:
            flags |= (vk.VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT if format.is_depth
                      else vk.VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT)
        if usage & TextureUsage.STORAGE or not usage & TextureUsage.SAMPLED:
            self.resting = int(vk.VK_IMAGE_LAYOUT_GENERAL)
        elif format.is_depth:
            # The layout a depth buffer is tested against read-only in, and sampled in at the same time.
            self.resting = int(vk.VK_IMAGE_LAYOUT_DEPTH_STENCIL_READ_ONLY_OPTIMAL)
        else:
            self.resting = int(vk.VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL)
        info = vk.VkImageCreateInfo(
            flags=vk.VK_IMAGE_CREATE_CUBE_COMPATIBLE_BIT if cube else 0,
            imageType=vk.VK_IMAGE_TYPE_3D if depth else vk.VK_IMAGE_TYPE_2D,
            format=self.vk_format, extent=vk.VkExtent3D(width, height, depth or 1),
            mipLevels=mip_levels, arrayLayers=layers or 1, samples=samples,
            tiling=vk.VK_IMAGE_TILING_OPTIMAL, usage=flags)
        handle = device.handle
        try:
            self.image = vk.vkCreateImage(handle, info)
        except vk.VkError as err:
            raise DeviceUnavailable('this Vulkan device makes no %s texture of that usage: %s'
                                    % (format.value, err)) from err
        with _unmade_on_error(vk.vkDestroyImage, handle, self.image):
            place = device.reserve(vk.vkGetImageMemoryRequirements(handle, self.image),
                                   vk.VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT, 'image')
            with _released_on_error(device.memory, place):
                vk.vkBindImageMemory(handle, self.image, place.handle.memory, place.offset)
        self._views: dict[tuple[int, int, int, int, int], Any] = {}
        image, views, pool = self.image, self._views, device.memory

        def destroy() -> None:
            for view in views.values():
                vk.vkDestroyImageView(handle, view)
            vk.vkDestroyImage(handle, image)
            pool.release(place)

        if device.audit is not None:
            device.audit.track(self, 'image', handle=self.image, size=place.size, place=(place.handle, place.offset, place.size))
        device.own(self, destroy)
        self._clear(device.timeline.uploads())
        device.timeline.keep(self)

    def _clear(self, commands: Any) -> None:
        """Fill a new image with zeros and leave it in its resting layout."""
        destination = vk.VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL
        self.device.transition(commands, self, vk.VK_IMAGE_LAYOUT_UNDEFINED, destination)
        whole = vk.VkImageSubresourceRange(
            aspectMask=self.aspect, levelCount=vk.VK_REMAINING_MIP_LEVELS, layerCount=vk.VK_REMAINING_ARRAY_LAYERS)
        if self.format.is_depth:
            vk.vkCmdClearDepthStencilImage(
                commands, self.image, destination, vk.VkClearDepthStencilValue(0.0, 0), 1, [whole])
        else:
            vk.vkCmdClearColorImage(commands, self.image, destination, vk.VkClearColorValue(), 1, [whole])
        self.device.transition(commands, self, destination, self.resting)

    def view(self, kind: int, level: int, levels: int, layer: int, layers: int) -> Any:
        """A view of ``levels`` mip levels from ``level`` and ``layers`` layers from ``layer``, made once."""
        key = (kind, level, levels, layer, layers)
        found = self._views.get(key)
        if found is None:
            aspect = self.aspect
            if aspect & vk.VK_IMAGE_ASPECT_STENCIL_BIT and self.usage & TextureUsage.SAMPLED:
                aspect = int(vk.VK_IMAGE_ASPECT_DEPTH_BIT)
            found = self._views[key] = vk.vkCreateImageView(self.device.handle, vk.VkImageViewCreateInfo(
                image=self.image, viewType=kind, format=self.vk_format,
                subresourceRange=vk.VkImageSubresourceRange(
                    aspectMask=aspect, baseMipLevel=level, levelCount=levels,
                    baseArrayLayer=layer, layerCount=layers)))
            if self.device.audit is not None:
                self.device.audit.alias(found, self)
        return found

    def table_entry(self) -> Any:
        """The ``VkDescriptorImageInfo`` of this texture as a place of a texture table, made once and shared by every group that has the texture in a table."""
        if self._table_entry is None:
            self._table_entry = vk.VkDescriptorImageInfo(imageView=self.sampled_view(BindingKind.TEXTURE), imageLayout=self.resting)
        return self._table_entry

    def sampled_view(self, binding: BindingKind, levels: Optional[tuple[int, int]] = None) -> Any:
        """The view a shader reads through a ``binding`` slot: every layer, and ``(first, count)`` of the mips, all where None."""
        first, count = levels if levels is not None else (0, self.mip_levels)
        if first < 0 or count < 1 or first + count > self.mip_levels:
            raise ValueError('mip levels %d to %d are not in a texture of %d levels'
                             % (first, first + count - 1, self.mip_levels))
        kind = formats.VIEWS.get(binding)
        if kind is None:
            kind = vk.VK_IMAGE_VIEW_TYPE_3D if self.depth else (
                vk.VK_IMAGE_VIEW_TYPE_2D_ARRAY if self.layers else vk.VK_IMAGE_VIEW_TYPE_2D)
        arrayed = kind in (vk.VK_IMAGE_VIEW_TYPE_2D_ARRAY, vk.VK_IMAGE_VIEW_TYPE_CUBE_ARRAY)
        layers = (self.layers or 1) if arrayed else (6 if kind == vk.VK_IMAGE_VIEW_TYPE_CUBE else 1)
        return self.view(kind, first, count, 0, layers)

    def level_size(self, level: int) -> tuple[int, int]:
        """The ``(width, height)`` of mip ``level``; ``ValueError`` past the chain."""
        if not 0 <= level < self.mip_levels:
            raise ValueError('mip level %d is not in a texture of %d levels' % (level, self.mip_levels))
        return max(self.width >> level, 1), max(self.height >> level, 1)

    def check_layer(self, level: int, layer: int) -> None:
        """``ValueError`` where mip ``level`` has no ``layer``, or no slice of a 3D texture, of that number."""
        slices = max(self.depth >> level, 1) if self.depth else (self.layers or 1)
        if not 0 <= layer < slices:
            raise ValueError('layer %d is not in a texture of %d layers' % (layer, slices))

    def copy_region(self, level: int, layer: int, x: int, y: int, width: int, height: int) -> Any:
        """The ``VkBufferImageCopy`` of a rectangle of one level of one layer, or one slice of a 3D texture."""
        self.check_layer(level, layer)
        aspect = self.aspect & ~int(vk.VK_IMAGE_ASPECT_STENCIL_BIT)
        return vk.VkBufferImageCopy(
            imageSubresource=vk.VkImageSubresourceLayers(
                aspectMask=aspect, mipLevel=level, baseArrayLayer=0 if self.depth else layer, layerCount=1),
            imageOffset=vk.VkOffset3D(x, y, layer if self.depth else 0),
            imageExtent=vk.VkExtent3D(width, height, 1))

    def write(self, texels: np.ndarray, x: int = 0, y: int = 0, level: int = 0, layer: int = 0) -> None:
        device = self.device
        device.alive()
        kind, channels = formats.texel_layout(self.format)
        width, height = self.level_size(level)
        self.check_layer(level, layer)
        texels = np.asarray(texels)
        if texels.ndim == 2:
            texels = texels[:, :, None]
        if texels.ndim != 3:
            raise ValueError('a texture takes a (height, width, channels) array, not shape %s' % (texels.shape,))
        h, w = texels.shape[:2]
        if texels.shape[2] != channels or x < 0 or y < 0 or x + w > width or y + h > height:
            raise ValueError('an array of shape %s written at (%d, %d) goes past the %dx%d texture '
                             'or does not match its %s texels' % (texels.shape, x, y, width, height, self.format.value))
        region = self.copy_region(level, layer, x, y, w, h)
        timeline = device.timeline
        staging, region.bufferOffset = timeline.stage(_bytes_of(np.ascontiguousarray(texels, dtype=kind)))
        uploads = timeline.uploads()
        device.transition(uploads, self, self.resting, vk.VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL)
        vk.vkCmdCopyBufferToImage(
            uploads, staging.handle, self.image, vk.VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, [region])
        device.transition(uploads, self, vk.VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, self.resting)
        timeline.keep(self)


class VulkanSwapImage(VulkanTexture):
    """An image of a swapchain: a colour target the presentation engine owns, resting ready to be presented."""

    def __init__(self, device: VulkanDevice, image: Any, width: int, height: int, format: TextureFormat,
                 vk_format: int) -> None:
        self.device = device
        self.image = image
        self.width, self.height, self.format, self.vk_format = width, height, format, vk_format
        self.usage = TextureUsage.RENDER | TextureUsage.COPY_SRC
        self.layers, self.mip_levels, self.cube, self.depth, self.samples = 0, 1, False, 0, 1
        self.aspect = int(vk.VK_IMAGE_ASPECT_COLOR_BIT)
        self.resting = int(vk.VK_IMAGE_LAYOUT_PRESENT_SRC_KHR)
        self._views = {}
        self.barriers: dict[tuple[Any, ...], Any] = {}
        self.attachments: dict[tuple[Any, ...], Any] = {}
        self._prepared = False

    def prepare(self) -> None:
        """Give an image acquired for the first time its resting layout, in the uploads."""
        if not self._prepared:
            self._prepared = True
            self.device.transition(self.device.timeline.uploads(), self, vk.VK_IMAGE_LAYOUT_UNDEFINED, self.resting)

    def release(self) -> None:
        """Destroy the views of the image, whose swapchain is going; the device is idle."""
        for view in self._views.values():
            vk.vkDestroyImageView(self.device.handle, view)
        self._views.clear()
        self.attachments.clear()


class _VulkanSampler(Sampler):
    def __init__(self, device: VulkanDevice, handle: Any) -> None:
        self.handle = handle
        device.own(self, _destroyer(vk.vkDestroySampler, device.handle, handle))


class VulkanResources(Device):
    """The calls of a :class:`~OpenGLContext.backends.vulkan.device.VulkanDevice` that make and read resources."""

    if TYPE_CHECKING:
        handle: Any
        physical: Any
        description: str
        timeline: Timeline
        _depth_formats: dict[TextureFormat, bool]

        def alive(self) -> None: ...

        def immediate(self) -> AbstractContextManager[Any]: ...

        @staticmethod
        def barrier(commands: Any) -> None: ...

        @staticmethod
        def transition(commands: Any, texture: VulkanTexture, old: int, new: int,
                       level: Optional[int] = None, layer: Optional[int] = None) -> None: ...

        @staticmethod
        def transitions(commands: Any, moves: Sequence[tuple[VulkanTexture, int, int, Optional[int], Optional[int]]],
                        memory: bool = False) -> None: ...

    @property
    def _vulkan(self) -> VulkanDevice:
        """This device, typed as the class that what it makes is made on."""
        return cast('VulkanDevice', self)

    def create_buffer(self, usage: BufferUsage, size: int = 0, data: Any = None,
                      device_address: bool = False, extra_usage: int = 0, clear: bool = True,
                      hint: Optional[BufferHint] = None) -> VulkanBuffer:
        """A buffer of ``size`` bytes, or of ``data``'s size holding ``data``.

        Its memory is placed by ``usage`` and ``hint`` (:mod:`~OpenGLContext.backends.vulkan.placement`): host-visible where the device shares its
        memory with the host, and on a device with memory of its own device-local, written and read through copies, for what a shader reads.
        ``device_address`` makes :attr:`VulkanBuffer.address` readable by shaders, and
        ``extra_usage`` adds ``VkBufferUsageFlags`` the interface has no name for.  The bytes
        after ``data`` are zero unless ``clear`` is false, which leaves them as the memory held,
        for a buffer the device fills before anything reads it.
        """
        self.alive()
        payload = None if data is None else _bytes_of(data)
        if payload is not None:
            size = max(size, len(payload))
        if size <= 0:
            raise ValueError('a buffer needs a size or data')
        return VulkanBuffer(self._vulkan, size, usage, device_address, extra_usage, payload, clear, hint)

    def enlarge_buffer(self, old: VulkanBuffer, size: int) -> VulkanBuffer:
        """A buffer of ``size`` bytes that begins with what ``old`` holds, copied on the device; the bytes after are not cleared."""
        self.alive()
        if size < old.size:
            raise ValueError('a buffer of %d bytes cannot be enlarged to %d' % (old.size, size))
        made = VulkanBuffer(self._vulkan, size, old.usage, old.device_address, old.extra_usage, None, clear=False, hint=old.hint)
        made.copy_from(old)
        return made

    def create_texture(self, width: int, height: int, format: TextureFormat, usage: TextureUsage,
                       layers: int = 0, mip_levels: int = 1, cube: bool = False, depth: int = 0,
                       samples: int = 1) -> VulkanTexture:
        self.alive()
        if format in formats.UNSUPPORTED:
            raise DeviceUnavailable('Vulkan has no %s texture format' % (format.value,))
        if format.is_depth and not self._offers_depth(format):
            raise DeviceUnavailable('%s has no %s depth texture format' % (self.description, format.value))
        if cube and (layers < 6 or layers % 6):
            raise ValueError('a texture of cubes has a multiple of 6 layers, not %d' % (layers,))
        if depth and (layers or cube or mip_levels != 1):
            raise ValueError('a 3D texture has one mip level and no layers')
        if not 1 <= mip_levels <= max(width, height).bit_length():
            raise ValueError('%d mip levels do not fit a %dx%d texture' % (mip_levels, width, height))
        return VulkanTexture(self._vulkan, width, height, format, usage, layers, mip_levels, cube, depth, samples)

    def _offers_depth(self, format: TextureFormat) -> bool:
        """Whether the device uses ``format`` as a depth attachment of an optimally tiled image; the answer is kept by format."""
        known = self._depth_formats.get(format)
        if known is None:
            found = vk.vkGetPhysicalDeviceFormatProperties(self.physical, formats.TEXTURES[format])
            known = self._depth_formats[format] = bool(found.optimalTilingFeatures & vk.VK_FORMAT_FEATURE_DEPTH_STENCIL_ATTACHMENT_BIT)
        return known

    def create_sampler(self, filter: str = 'linear', wrap: str = 'repeat',
                       compare: Optional[str] = None, *, min_filter: Optional[str] = None,
                       mipmap: Optional[str] = None, wrap_t: Optional[str] = None,
                       mip_levels: Optional[int] = None, wrap_r: Optional[str] = None) -> Sampler:
        self.alive()
        for name, value in (('filter', filter), ('min_filter', min_filter or filter), ('mipmap', mipmap or filter)):
            if value not in _FILTER_WORDS:
                raise ValueError("%s %r is not 'nearest' or 'linear'" % (name, value))
        for value in (wrap, wrap_t or wrap, wrap_r or wrap):
            if value not in _WRAP_WORDS:
                raise ValueError('wrap %r is not one of %s' % (value, ', '.join(map(repr, _WRAP_WORDS))))
        if mip_levels is not None and mip_levels < 1:
            raise ValueError('a sampler reads at least one mip level, not %d' % (mip_levels,))
        mip = MipmapMode.NEAREST if (mipmap or filter) == 'nearest' else MipmapMode.LINEAR
        info = vk.VkSamplerCreateInfo(
            magFilter=formats.FILTERS[_FILTER_WORDS[filter]],
            minFilter=formats.FILTERS[_FILTER_WORDS[min_filter or filter]],
            mipmapMode=formats.MIPMAP[mip],
            addressModeU=formats.WRAP[_WRAP_WORDS[wrap]],
            addressModeV=formats.WRAP[_WRAP_WORDS[wrap_t or wrap]],
            addressModeW=formats.WRAP[_WRAP_WORDS[wrap_r or wrap]],
            maxLod=vk.VK_LOD_CLAMP_NONE if mip_levels is None else float(mip_levels - 1),
            compareEnable=compare is not None,
            compareOp=formats.COMPARE[CompareFunction(compare)] if compare is not None else vk.VK_COMPARE_OP_ALWAYS)
        return _VulkanSampler(self._vulkan, vk.vkCreateSampler(self.handle, info))

    generates_mipmaps = True

    def generate_mipmaps(self, texture: Texture) -> None:
        self.alive()
        assert isinstance(texture, VulkanTexture)
        self.make_levels(self.timeline.uploads(), texture)
        self.timeline.keep(texture)

    def make_levels(self, commands: Any, texture: VulkanTexture) -> None:
        """Record the blits that make each level of ``texture`` below the first from the one above; every level is left at rest."""
        blits = texture.mip_blits
        if blits is None:
            blits = texture.mip_blits = self._mip_blits(texture)
        if not blits:
            return
        reading, writing = int(vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL), int(vk.VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL)
        last = texture.mip_levels - 1
        self.transitions(commands, [(texture, texture.resting, reading if level == 0 else writing, level, None) for level in range(last + 1)])
        for level, blit in enumerate(blits, 1):
            vk.vkCmdBlitImage(commands, texture.image, reading, texture.image, writing, 1, blit, vk.VK_FILTER_LINEAR)
            if level < last:
                self.transition(commands, texture, writing, reading, level=level)
        self.transitions(commands, [(texture, reading if level < last else writing, texture.resting, level, None) for level in range(last + 1)])

    def _mip_blits(self, texture: VulkanTexture) -> list[list[Any]]:
        """The region of the blit that makes each level of ``texture`` below the first."""
        if texture.depth or texture.format.is_depth:
            raise ValueError('a %s texture has no levels to make' % ('3D' if texture.depth else 'depth',))
        needed = (vk.VK_FORMAT_FEATURE_BLIT_SRC_BIT | vk.VK_FORMAT_FEATURE_BLIT_DST_BIT
                  | vk.VK_FORMAT_FEATURE_SAMPLED_IMAGE_FILTER_LINEAR_BIT)
        found = vk.vkGetPhysicalDeviceFormatProperties(self.physical, texture.vk_format)
        if found.optimalTilingFeatures & needed != needed:
            raise ValueError('the device does not filter a %s texture into another' % (texture.format.value,))
        made = []
        for level in range(1, texture.mip_levels):
            sides = [vk.VkOffset3D(*texture.level_size(each), 1) for each in (level - 1, level)]
            regions = [vk.VkImageSubresourceLayers(
                aspectMask=texture.aspect, mipLevel=each, baseArrayLayer=0, layerCount=texture.layers or 1)
                for each in (level - 1, level)]
            made.append([vk.VkImageBlit(srcSubresource=regions[0], srcOffsets=[vk.VkOffset3D(0, 0, 0), sides[0]],
                                        dstSubresource=regions[1], dstOffsets=[vk.VkOffset3D(0, 0, 0), sides[1]])])
        return made

    def read_texture(self, texture: Texture, layer: int = 0, level: int = 0,
                     region: Optional[tuple[int, int, int, int]] = None) -> np.ndarray:
        self.alive()
        assert isinstance(texture, VulkanTexture)
        kind, channels = formats.texel_layout(texture.format)
        width, height = texture.level_size(level)
        x, y, w, h = region if region is not None else (0, 0, width, height)
        if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > width or y + h > height:
            raise ValueError('the region %s leaves the %dx%d level' % ((x, y, w, h), width, height))
        size = w * h * channels * np.dtype(kind).itemsize
        staging = self.create_buffer(BufferUsage.COPY_DST, size)
        with self.immediate() as commands:
            self.transition(commands, texture, texture.resting, vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL)
            vk.vkCmdCopyImageToBuffer(
                commands, texture.image, vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, staging.handle, 1,
                [texture.copy_region(level, layer, x, y, w, h)])
            self.transition(commands, texture, vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, texture.resting)
            self.barrier(commands)
        texels: np.ndarray = np.frombuffer(staging.read(size), dtype=kind).reshape(h, w, channels)
        if kind is np.float16:
            return texels.astype(np.float32)
        return texels.copy()
