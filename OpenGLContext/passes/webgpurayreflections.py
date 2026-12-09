"""Reflections traced by ray query for the raster pass, on a device with ray queries and a table of textures.

:class:`RayReflections` is the trace of
:class:`~OpenGLContext.passes.webgpureflections.WebGPUReflections` where
reflections are traced (``rayTracedReflections``): ``shaders/slang/rt_reflect.slang``
in place of the walk through the depth pyramid, with the filter and the
correction unchanged.  What the rays meet is a
:class:`~OpenGLContext.passes.webgpurays.FrameRays`.  It names no graphics API.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.passes import webgpuscene
from OpenGLContext.passes.webgpurays import HIT_TEXTURES, FrameRays
from OpenGLContext.passes.webgpurayshadows import BIAS, REACH
from OpenGLContext.passes.webgpuscreenpass import COLOUR, DEPTH, SAMPLED, ScreenPass
from OpenGLContext.render.device import (
    AccelerationBinding, BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, Device, Frame, Sampler,
    SamplerBinding, ShaderStages, Texture, TextureBinding, TextureFormat, TextureTableBinding,
)

__all__ = ['LAYOUT', 'VIEW_BYTES', 'RayReflections', 'TracedFrame', 'hit_bindings', 'supported', 'view_block']

#: The bytes of the ``RayView`` block: two matrices and two vectors.
VIEW_BYTES = 2 * 64 + 2 * 16


def supported(device: Device) -> bool:
    """Whether ``device`` traces reflections: it has ray queries and a table of enough textures."""
    return device.ray_queries and device.texture_table_size >= HIT_TEXTURES


class TracedFrame(NamedTuple):
    """What a frame's reflections are traced with, beside what every reflection pass reads.

    ``frame_block`` is the view's ``Frame`` block, ``casting`` the lights that trace a shadow ray from a
    hit (a bit each), ``irradiance``, ``prefilter`` and ``environment_sampler`` the probe a hit is lit
    by, as the frame's lit surfaces read it, and ``zones`` the frame's table of zone states.
    """

    rays: FrameRays
    frame_block: bytes
    casting: int
    irradiance: Texture
    prefilter: Texture
    environment_sampler: Sampler
    zones: Buffer
    #: The frame's light buffer, and the number the choice of the lights a hit is lit by is made with.
    lights: Buffer
    seed: int = 0
    #: The tile lists of the views' lights (:mod:`~OpenGLContext.passes.webgpulights`), which the frame block's ``light_info`` places; water reads them.
    tiles: Optional[Buffer] = None


def view_block(model_view: np.ndarray, projection: np.ndarray, traced_height: int, casting: int, seed: int = 0, mask_read: bool = False,
               thinned: bool = False, shared: bool = False) -> bytes:
    """The ``RayView`` block of a view drawn with the row-vector ``model_view`` and ``projection``, its rays ``traced_height`` pixels high.

    ``mask_read`` says the pass that reads the block is given the frame's shadow mask, which holds the traced shadow of each of the first
    four lights that cast (:mod:`~OpenGLContext.passes.webgpurayshadows`).  ``thinned`` makes its rays meet the copies of the masked meshes
    (``OPENGLCONTEXT_RAY_ALPHA=coarse``) in place of the meshes, and ``shared`` that the pixels of a 2 by 2 quad share a reflection ray (``water.slang``).
    """
    matrix = np.asarray(model_view, dtype=np.float64)
    pixel = 2.0 / (abs(float(np.asarray(projection)[1][1])) * max(traced_height, 1))
    reach = np.array([BIAS, REACH, REACH, pixel], np.float32)
    return (webgpuscene.matrix_bytes(matrix) + webgpuscene.matrix_bytes(np.linalg.inv(matrix))
            + np.array([casting, seed & 0xFFFFFFFF, int(mask_read) | 2 * int(shared), int(thinned)], np.uint32).tobytes() + reach.tobytes())


_FRAGMENT = ShaderStages.FRAGMENT
#: Group 2 of a trace that shades what its rays hit: the ray scene, the camera and frame blocks, the hit records and what they read.
LAYOUT = (
    BindingLayout(0, BindingKind.ACCELERATION_STRUCTURE, _FRAGMENT),
    BindingLayout(1, BindingKind.UNIFORM, _FRAGMENT),
    BindingLayout(2, BindingKind.UNIFORM, _FRAGMENT),
    BindingLayout(3, BindingKind.STORAGE, _FRAGMENT),
    BindingLayout(4, BindingKind.STORAGE, _FRAGMENT),
    BindingLayout(5, BindingKind.STORAGE, _FRAGMENT),
    BindingLayout(6, BindingKind.TEXTURE_TABLE, _FRAGMENT, count=HIT_TEXTURES),
    BindingLayout(7, BindingKind.SAMPLER, _FRAGMENT),
    BindingLayout(8, BindingKind.TEXTURE_CUBE_ARRAY, _FRAGMENT),
    BindingLayout(9, BindingKind.TEXTURE_CUBE_ARRAY, _FRAGMENT),
    BindingLayout(10, BindingKind.SAMPLER, _FRAGMENT),
    BindingLayout(11, BindingKind.STORAGE, _FRAGMENT),
    BindingLayout(12, BindingKind.STORAGE, _FRAGMENT),
)


def hit_bindings(traced: TracedFrame, view: Buffer, frame: Buffer, sampler: Sampler) -> list[Any]:
    """The bindings of :data:`LAYOUT`: ``view`` holds the camera's :func:`view_block` and ``frame`` the view's ``Frame`` block, and ``sampler`` reads the table of textures."""
    rays = traced.rays
    assert rays.records is not None and rays.vertices is not None and rays.indices is not None
    return [
        AccelerationBinding(0, rays.scene),
        BufferBinding(1, view, size=VIEW_BYTES),
        BufferBinding(2, frame, size=webgpuscene.FRAME_BYTES),
        BufferBinding(3, rays.records),
        BufferBinding(4, rays.vertices),
        BufferBinding(5, rays.indices),
        TextureTableBinding(6, rays.textures),
        SamplerBinding(7, sampler),
        TextureBinding(8, traced.irradiance),
        TextureBinding(9, traced.prefilter),
        SamplerBinding(10, traced.environment_sampler),
        BufferBinding(11, traced.zones),
        BufferBinding(12, traced.lights),
    ]


class RayReflections:
    """The traced rays of one view's frames."""

    def __init__(self, device: Device, block_bytes: int) -> None:
        self._device = device
        self._pass = ScreenPass(device, 'rt_reflect', 'trace_fragment', (TextureFormat.RGBA16_FLOAT,),
                                (DEPTH, COLOUR, COLOUR, SAMPLED, COLOUR), block_bytes, filter='linear', further=LAYOUT)
        self._view = device.create_buffer(BufferUsage.UNIFORM, VIEW_BYTES)
        self._frame = device.create_buffer(BufferUsage.UNIFORM, webgpuscene.FRAME_BYTES)
        self._sampler = device.create_sampler(filter='linear', wrap='repeat')
        self._group: Optional[tuple[tuple[object, ...], BindGroup]] = None

    def run(self, frame: Frame, output: Texture, block: bytes, inputs: Sequence[Texture], model_view: np.ndarray,
            projection: np.ndarray, traced: TracedFrame) -> None:
        """Record the trace into ``output``.

        ``block`` is the reflection passes' uniform block and ``inputs`` the frame's depth, normals and surface
        and the colour and depth of the frame before.
        """
        self._view.write(view_block(model_view, projection, output.height, traced.casting, traced.seed))
        self._frame.write(traced.frame_block)
        key = (traced.rays.serial, traced.irradiance, traced.prefilter, traced.environment_sampler, traced.zones, traced.lights)
        if self._group is None or self._group[0] != key:
            self._group = (key, self._pass.group(hit_bindings(traced, self._view, self._frame, self._sampler)))
        self._pass.run(frame, (output,), block, inputs, clear=(0.0,) * 4, further=self._group[1])

    def release(self) -> None:
        """Forget the bind groups, which hold what they were made for."""
        self._group = None
        self._pass.release()
