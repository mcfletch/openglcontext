"""Buffers, textures and samplers on a WebGPU device, as the shared resource protocols.

:class:`WebGPUResources` wraps a :class:`~OpenGLContext.renderapi.webgpu.device.WebGPUDevice`,
which speaks WebGPU's own spellings, and answers the calls the GL and GLES backends answer:
``create_buffer(usage, size, data, hint)``, ``create_texture(description)`` and
``create_sampler(description)``.  The objects it returns hold the device's own object as
``native``, which a pass puts in a bind group, and add ``read`` and ``delete``.

WebGPU has no 3-channel formats, no clamp-to-border, no multisampled sampled textures through
this device and no buffer usages for pixel transfers or texel views; a description that needs
one raises :class:`~OpenGLContext.render.device.DeviceUnavailable`.  Anisotropy is not set.
Float16 formats take float32 arrays, converted as they are written.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.render.device import (
    BufferHint, BufferUsage, DeviceUnavailable, FilterMode, MipmapMode, SamplerDescription,
    TextureDescription, TextureDimension, TextureFormat, TextureKind, TextureTarget, TextureUsage, WrapMode,
)
from OpenGLContext.backends.webgpu.targets import WebGPUTarget
from OpenGLContext.renderapi import rhi

__all__ = ['WebGPUBuffer', 'WebGPUResources', 'WebGPUSampler', 'WebGPUTexture']

_UNSUPPORTED_FORMATS = (TextureFormat.RGB8_UNORM, TextureFormat.RGB16_FLOAT)

_BUFFER_USAGES = (
    (BufferUsage.VERTEX, rhi.BufferUsage.VERTEX), (BufferUsage.INDEX, rhi.BufferUsage.INDEX),
    (BufferUsage.UNIFORM, rhi.BufferUsage.UNIFORM), (BufferUsage.STORAGE, rhi.BufferUsage.STORAGE),
    (BufferUsage.COPY_SRC, rhi.BufferUsage.COPY_SRC), (BufferUsage.COPY_DST, rhi.BufferUsage.COPY_DST),
    (BufferUsage.INDIRECT, rhi.BufferUsage.INDIRECT),
)

_WRAPS = {WrapMode.REPEAT: 'repeat', WrapMode.CLAMP_TO_EDGE: 'clamp', WrapMode.MIRROR_REPEAT: 'mirror'}
_FILTERS = {FilterMode.NEAREST: 'nearest', FilterMode.LINEAR: 'linear'}


class WebGPUBuffer:
    """A device buffer; ``native`` is the device's own buffer."""

    def __init__(self, resources: WebGPUResources, native: Any) -> None:
        self._resources = resources
        self.native = native
        self.size: int = native.size

    def write(self, data: Any, offset: int = 0) -> None:
        """Copy ``data``, an array or bytes, into the buffer at byte ``offset``."""
        self.native.write(data, offset)

    def read(self, offset: int = 0, size: Optional[int] = None) -> bytes:
        """``size`` bytes from ``offset``, to the end where ``size`` is None."""
        length = self.size - offset if size is None else size
        if offset < 0 or length < 0 or offset + length > self.size:
            raise ValueError('bytes %d to %d are outside the %d-byte buffer' % (offset, offset + length, self.size))
        device = self._resources.device
        device._alive()
        padded_start = offset - offset % 4
        padded_end = offset + length + (-(offset + length)) % 4
        data = device.wgpu.queue.read_buffer(self.native.wgpu, padded_start, padded_end - padded_start)
        return bytes(data)[offset - padded_start:offset - padded_start + length]

    def delete(self) -> None:
        """Free the buffer's memory; calling it again does nothing."""
        wgpu = getattr(self.native, 'wgpu', None)
        if wgpu is not None:
            wgpu.destroy()
            self.native.wgpu = None


class WebGPUTexture:
    """A device texture; ``native`` is the device's own texture."""

    def __init__(self, resources: WebGPUResources, native: Any, description: TextureDescription) -> None:
        self._resources = resources
        self.native = native
        self.description = description
        self.width, self.height, self.depth = description.width, description.height, description.depth
        self.format = description.format
        self.layers, self.cube = description.layers, description.cube
        self.mip_levels, self.samples = description.mip_levels, description.samples
        self.kind = description.kind

    def write(self, texels: np.ndarray, x: int = 0, y: int = 0, level: int = 0, layer: int = 0) -> None:
        """Copy a ``(height, width, channels)`` array into mip ``level`` of ``layer``, its first texel at ``(x, y)``."""
        array = np.asarray(texels)
        if self.format.value.endswith('16float') and array.dtype != np.float16:
            array = array.astype(np.float16)
        self.native.write(array, x, y, level, layer)

    def read(self, level: int = 0, layer: Optional[int] = None, floats: bool = True) -> np.ndarray:
        """Mip ``level`` of ``layer`` as ``(height, width, 4)`` RGBA, first stored row first."""
        texels = self._resources.device.read_texture(self.native, 0 if layer is None else layer, level)
        channels = texels.shape[-1]
        if floats and texels.dtype == np.uint8:
            texels = texels.astype(np.float32) / 255.0
        full = np.zeros(texels.shape[:2] + (4,), dtype=texels.dtype)
        full[..., :channels] = texels
        if channels < 4:
            full[..., 3] = 1.0 if texels.dtype.kind == 'f' else 255
        return full

    def delete(self) -> None:
        """Free the texture's memory; calling it again does nothing."""
        wgpu = getattr(self.native, 'wgpu', None)
        if wgpu is not None:
            wgpu.destroy()
            self.native.wgpu = None


class WebGPUSampler:
    """A device sampler; ``native`` is the device's own sampler."""

    def __init__(self, native: Any, description: SamplerDescription) -> None:
        self.native = native
        self.description = description

    def delete(self) -> None:
        """Nothing to free: a sampler is released with its device."""


class WebGPUResources:
    """Makes buffers, textures and samplers on ``device``, a WebGPU device."""

    api = 'webgpu'

    def __init__(self, device: Any) -> None:
        self.device = device

    def create_buffer(self, usage: BufferUsage, size: int = 0, data: Any = None,
                      hint: BufferHint = BufferHint.STATIC) -> WebGPUBuffer:
        """A buffer of ``size`` bytes, or of ``data``'s size holding ``data``; ``hint`` is not used."""
        unsupported = usage & (BufferUsage.PIXEL_PACK | BufferUsage.PIXEL_UNPACK | BufferUsage.TEXEL)
        if unsupported:
            raise DeviceUnavailable('WebGPU has no buffer usage %s' % (unsupported,))
        flags = rhi.BufferUsage(0)
        for ours, theirs in _BUFFER_USAGES:
            if ours in usage:
                flags |= theirs
        return WebGPUBuffer(self, self.device.create_buffer(flags | rhi.BufferUsage.COPY_SRC, size, data))

    def create_texture(self, description: TextureDescription) -> WebGPUTexture:
        """A texture of the described shape, writable and readable."""
        if description.format in _UNSUPPORTED_FORMATS:
            raise DeviceUnavailable('WebGPU has no %s texture format' % (description.format.value,))
        if description.samples > 1:
            raise DeviceUnavailable('this WebGPU device makes no multisampled textures to sample')
        flags = rhi.TextureUsage.COPY_DST | rhi.TextureUsage.COPY_SRC
        if TextureUsage.SAMPLED in description.usage:
            flags |= rhi.TextureUsage.SAMPLED
        if TextureUsage.RENDER in description.usage:
            flags |= rhi.TextureUsage.RENDER
        d3 = description.dimension is TextureDimension.D3
        native = self.device.create_texture(
            description.width, description.height, description.format.value, flags,
            layers=description.layers, mip_levels=description.mip_levels, cube=description.cube,
            depth=description.depth if d3 else 0)
        return WebGPUTexture(self, native, description)

    def create_renderbuffer(self, width: int, height: int, format: TextureFormat, samples: int = 1) -> WebGPUTexture:
        """Storage a pass draws into: a texture of the ``RENDER`` usage alone."""
        return self.create_texture(TextureDescription(width, height, format, TextureUsage.RENDER, samples=samples))

    def create_target(self, colors: Sequence[TextureTarget] = (), depth: Optional[TextureTarget] = None,
                      label: str = '') -> WebGPUTarget:
        """A target of these attachments; a pass begins on it in a frame."""
        return WebGPUTarget(self, colors, depth, label)

    def new_texture(self, kind: TextureKind = TextureKind.TEXTURE_2D) -> Any:
        """Raises :class:`~OpenGLContext.render.device.DeviceUnavailable`: a WebGPU texture has its storage from its description."""
        raise DeviceUnavailable('a WebGPU texture is made with its storage; use create_texture')

    def create_sampler(self, description: SamplerDescription) -> WebGPUSampler:
        """A sampler that reads as ``description`` says."""
        for wrap in (description.wrap_s, description.wrap_t, description.wrap_r):
            if wrap not in _WRAPS:
                raise DeviceUnavailable('WebGPU has no %s wrap mode' % (wrap.value,))
        mip_levels = 1 if description.mipmap is MipmapMode.NONE else description.mip_levels
        native = self.device.create_sampler(
            filter=_FILTERS[description.mag_filter], min_filter=_FILTERS[description.min_filter],
            mipmap='linear' if description.mipmap is MipmapMode.LINEAR else 'nearest',
            wrap=_WRAPS[description.wrap_s], wrap_t=_WRAPS[description.wrap_t], wrap_r=_WRAPS[description.wrap_r],
            compare=None if description.compare is None else description.compare.value,
            mip_levels=mip_levels)
        return WebGPUSampler(native, description)
