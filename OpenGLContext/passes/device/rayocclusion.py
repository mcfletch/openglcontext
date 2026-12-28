"""Ambient occlusion traced by ray query for the raster pass, on a device with ray queries.

:class:`RayOcclusion` is the search of :class:`~OpenGLContext.passes.device.screenocclusion.ScreenOcclusion` where
occlusion is traced (``occlusion.method='rays'``): ``shaders/slang/rtao.slang`` traces one ray a pixel at half
resolution against the frame's :class:`~OpenGLContext.passes.device.rayrecords.FrameRays`, and a
:class:`~OpenGLContext.passes.device.rayfilter.RayFilter` filters them and accumulates them over frames, for the
correction to read.  With a ``share`` of 2 half the pixels trace a frame, in a checkerboard that swaps each frame, and
the filter fills the others from the pixels about them and the frames before.  It names no graphics API.

See ``docs/vulkan.rst#vulkan-ray-occlusion``.
"""
from __future__ import annotations

from typing import NamedTuple, Optional

import numpy as np

from OpenGLContext.passes.device import framescene
from OpenGLContext.passes.device.gbuffertargets import GBufferTextures
from OpenGLContext.passes.device.rayfilter import RayFilter, guide_of
from OpenGLContext.passes.device.rayrecords import FrameRays, alpha_layout
from OpenGLContext.passes.device.rayshadows import BIAS
from OpenGLContext.passes.device.fullscreenpass import COLOUR, DEPTH, ComputeScreenPass
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, BufferBinding, BufferUsage, Device, Frame, ShaderStages, Texture,
    TextureFormat, TextureUsage,
)
from OpenGLContext.render.rays import AccelerationBinding

__all__ = ['RayOcclusion', 'TracedOcclusion']

_VIEW_BYTES = 64 + 16
_USAGE = TextureUsage.STORAGE | TextureUsage.SAMPLED | TextureUsage.COPY_SRC
_LAYOUT = (
    BindingLayout(0, BindingKind.ACCELERATION_STRUCTURE, ShaderStages.FRAGMENT),
    BindingLayout(1, BindingKind.UNIFORM, ShaderStages.FRAGMENT),
    *alpha_layout(2),
)


class TracedOcclusion(NamedTuple):
    """What a view's occlusion is traced with: the frame's rays, and its camera's row-vector ``model_view`` and
    unjittered ``projection``.
    """

    rays: FrameRays
    model_view: np.ndarray
    projection: np.ndarray


class RayOcclusion:
    """The traced rays of one view's frames, and what has accumulated of them."""

    def __init__(self, device: Device, block_bytes: int) -> None:
        self._device = device
        self._trace = ComputeScreenPass(device, 'rtao', 'trace_compute', 1, (DEPTH, COLOUR, COLOUR), block_bytes,
                                        further=_LAYOUT)
        self._checkerboard = ComputeScreenPass(device, 'rtao', 'checkerboard_compute', 1, (DEPTH, COLOUR, COLOUR),
                                               block_bytes, further=_LAYOUT)
        self._filter = RayFilter(device)
        self._view = device.create_buffer(BufferUsage.UNIFORM, _VIEW_BYTES)
        self._group: Optional[tuple[int, BindGroup, BindGroup]] = None
        self._rays: Optional[Texture] = None

    @property
    def converging(self) -> int:
        """The frames still wanted of a view that stays as it is before its grain is gone."""
        return self._filter.converging

    def _fit(self, size: tuple[int, int]) -> Texture:
        half = (max(1, (size[0] + 1) // 2), max(1, (size[1] + 1) // 2))
        if self._rays is None or (self._rays.width, self._rays.height) != half:
            self._rays = self._device.create_texture(*half, TextureFormat.RGBA8_UNORM, _USAGE)
            self._trace.release()
            self._checkerboard.release()
        return self._rays

    def search(self, frame: Frame, depth: Texture, gbuffer: GBufferTextures, block: bytes, drawn: np.ndarray,
               traced: TracedOcclusion, share: int = 1) -> Texture:
        """Record the rays and their filter; the visibility (alpha) and bent normal (rgb) at half the size, valid until
        the next call.

        ``block`` is the occlusion passes' uniform block and ``drawn`` the row-vector projection the frame was drawn
        with.  With ``share`` 2 half the pixels trace.
        """
        rays_found = self._fit(gbuffer.size)
        model_view = np.asarray(traced.model_view, dtype=np.float64)
        self._view.write(framescene.matrix_bytes(framescene.inverse_of(model_view))
                         + np.array([BIAS, 0, 0, 0], np.float32).tobytes())
        if self._group is None or self._group[0] != traced.rays.serial:
            entries = [AccelerationBinding(0, traced.rays.scene), BufferBinding(1, self._view, size=_VIEW_BYTES),
                       *traced.rays.alpha_bindings(2)]
            self._group = (traced.rays.serial, self._trace.group(entries), self._checkerboard.group(entries))
        if share >= 2:
            self._checkerboard.run(frame, (rays_found,), block, (depth, gbuffer.normal, gbuffer.surface),
                                   further=self._group[2],
                                   threads=((rays_found.width + 1) // 2, rays_found.height))
        else:
            self._trace.run(frame, (rays_found,), block, (depth, gbuffer.normal, gbuffer.surface),
                            further=self._group[1])
        guides = guide_of(self._device, gbuffer)
        guide = guides.run(frame, depth, gbuffer, drawn).shading
        return self._filter.run(frame, depth, gbuffer, rays_found, drawn, model_view, traced.projection,
                                traced.rays.version, guide=guide,
                                previous_guide=guides.previous.shading if guides.previous is not None else None)

    def debug_textures(self) -> dict[str, Texture]:
        """The rays' samples and the filtered occlusion, by name, for :mod:`~OpenGLContext.passes.device.debugtargets`.
        """
        if self._rays is None:
            return {}
        return {'rays': self._rays, **self._filter.debug_textures()}

    def release(self) -> None:
        """Give back the targets; the next call makes them again, with no frame before."""
        self._trace.release()
        self._checkerboard.release()
        self._filter.release()
        self._rays = self._group = None
