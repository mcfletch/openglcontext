"""Reflections traced by ray query for the raster pass, on a device with ray queries and a table of textures.

:class:`RayReflections` is the trace of
:class:`~OpenGLContext.passes.device.screenreflections.ScreenReflections` where
reflections are traced (``reflections.method='rays'``): ``shaders/slang/rt_reflect.slang``
in place of the walk through the depth pyramid, with the filter and the
correction unchanged.  What the rays meet is a
:class:`~OpenGLContext.passes.device.rayrecords.FrameRays`.  Where the bounce light is
traced, a hit's diffuse colour is lit by the irradiance cache the bounce light
wrote a frame before (:class:`HeldCache`) in place of the environment.  It names
no graphics API.

See ``docs/vulkan.rst#vulkan-ray-reflections``.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.passes.device import framescene
from OpenGLContext.passes.device.raylightgrid import LightGrid
from OpenGLContext.passes.device.rayrecords import HIT_TEXTURES, FrameRays
from OpenGLContext.passes.device.rayshadows import BIAS, REACH
from OpenGLContext.passes.device.fullscreenpass import COLOUR, DEPTH, SAMPLED, ComputeScreenPass
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, Device, Frame, Sampler, SamplerBinding,
    ShaderStages, Texture, TextureBinding, TextureFormat, TextureTableBinding, TextureUsage,
)
from OpenGLContext.render.rays import AccelerationBinding

__all__ = ['GI_VIEW_BYTES', 'LAYOUT', 'VIEW_BYTES', 'HeldCache', 'RayReflections', 'TracedFrame', 'hit_bindings',
           'lit_by', 'supported', 'view_block']

#: The bytes of the ``RayView`` block: two matrices and two vectors.
VIEW_BYTES = 2 * 64 + 2 * 16
#: The bytes of the ``GiView`` block of ``shaders/slang/_gi_view.slang``: six vectors.
GI_VIEW_BYTES = 6 * 16


class HeldCache(NamedTuple):
    """The traced bounce light's irradiance cache as a frame left it (:mod:`~OpenGLContext.passes.device.raybounce`).

    ``atlas`` holds the probes' light, ``links`` which probes see their neighbours, ``marks`` which probes were read
    lately, which the hits add to, and ``block`` the ``GiView`` block the atlas was written with, whose window places it
    in the world.
    """

    atlas: Texture
    links: Texture
    marks: Texture
    block: bytes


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
    #: The tile lists of the views' lights (:mod:`~OpenGLContext.passes.device.lighttiles`), which the frame block's
    #: ``light_info`` places; water reads them.
    tiles: Optional[Buffer] = None
    #: The view's lights as the light buffer holds them (:func:`~OpenGLContext.passes.device.lighttiles.rows_of`), which
    #: the reflections make their grid of lights from (:mod:`~OpenGLContext.passes.device.raylightgrid`).
    light_rows: Optional[np.ndarray] = None
    #: The bounce light's irradiance cache that lights a hit's diffuse colour, None where the bounce light is not
    #: traced.
    cache: Optional[HeldCache] = None


class WorldLights:
    """A frame's lights with their places and directions in the world, equal to another frame's where no light was
    moved, turned, changed or added.

    A light's row in the light buffer holds its place in the eye's space, so a camera that moves rewrites every row.
     The rows here are taken back to the world, and two are equal within :data:`TOLERANCE`, which the float32 rows of
    two cameras' eye spaces differ by.
    """

    __slots__ = ('rows',)
    #: How far a value of a row may differ, in the row's own units, between two frames of the same lights.
    TOLERANCE = (1e-4, 1e-3)

    def __init__(self, rows: np.ndarray) -> None:
        self.rows = rows

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, WorldLights):
            return NotImplemented
        return self.rows.shape == other.rows.shape and bool(np.allclose(self.rows, other.rows, rtol=self.TOLERANCE[0],
                                                                        atol=self.TOLERANCE[1]))

    def __hash__(self) -> int:
        return hash(self.rows.shape)

    @classmethod
    def of(cls, rows: np.ndarray, eye_to_world: np.ndarray) -> 'WorldLights':
        """The ``rows`` of the light buffer, in the eye space whose row-vector matrix to the world is ``eye_to_world``,
        as world-space rows.
        """
        from OpenGLContext.passes.device import lighttiles
        world = np.array(rows, dtype=np.float64)
        matrix = np.asarray(eye_to_world, dtype=np.float64)
        directional = world[:, lighttiles.KIND] == 1
        for columns in (lighttiles.POSITION, lighttiles.DIRECTION):
            vectors = world[:, columns]
            # A directional light's position is the way to the light, which is not a point.
            homogeneous = np.zeros(len(world)) if columns is lighttiles.DIRECTION else np.where(directional, 0.0, 1.0)
            world[:, columns] = (np.column_stack([vectors, homogeneous]) @ matrix)[:, :3]
        return cls(world)


def lit_by(traced: TracedFrame, eye_to_world: Optional[np.ndarray] = None) -> tuple[int, Any]:
    """What the traced light of a frame depends on besides the camera: the ray scene's version and the frame's lights.

    The answer is equal from frame to frame while neither changes, so the passes that average a still view (the
    reflections' settling and the bounce light's filter and cache) go on averaging only while the light their hits are
    lit by stays as it is.  Given ``eye_to_world``, the row-vector matrix from the eye of the frame to the world, the
    lights are those of the world (:class:`WorldLights`) and a camera that moves does not change them; without it they
    are the rows of the light buffer, which are in the eye's space.
    """
    rows = traced.light_rows
    if rows is None:
        return traced.rays.version, None
    if eye_to_world is None:
        return traced.rays.version, np.ascontiguousarray(rows).tobytes()
    return traced.rays.version, WorldLights.of(rows, eye_to_world)


def view_block(model_view: np.ndarray, projection: np.ndarray, traced_height: int, casting: int, seed: int = 0,
               reflection_reach: float = REACH) -> bytes:
    """The ``RayView`` block of a view drawn with the row-vector ``model_view`` and ``projection``, its rays
    ``traced_height`` pixels high.

    ``reflection_reach`` is the length of a reflection ray in metres; a shadow ray reaches
    :data:`~OpenGLContext.passes.device.rayshadows.REACH`.
    """
    matrix = np.asarray(model_view, dtype=np.float64)
    pixel = 2.0 / (abs(float(np.asarray(projection)[1][1])) * max(traced_height, 1))
    reach = np.array([BIAS, REACH, reflection_reach, pixel], np.float32)
    return (framescene.matrix_bytes(matrix) + framescene.matrix_bytes(framescene.inverse_of(matrix))
            + np.array([casting, seed & 0xFFFFFFFF, 0, 0], np.uint32).tobytes() + reach.tobytes())


_FRAGMENT = ShaderStages.FRAGMENT
#: Group 2 of a trace that shades what its rays hit: the ray scene, the camera and frame blocks, the hit records and
#: what they read.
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
#: The reflections' group 2: :data:`LAYOUT`, the grid of the view's lights and the ``GiView`` block of the bounce
#: light's cache.
_REFLECTION_LAYOUT = (*LAYOUT, BindingLayout(len(LAYOUT), BindingKind.STORAGE, _FRAGMENT),
                      BindingLayout(len(LAYOUT) + 1, BindingKind.UNIFORM, _FRAGMENT))


def hit_bindings(traced: TracedFrame, view: Buffer, frame: Buffer, sampler: Sampler) -> list[Any]:
    """The bindings of :data:`LAYOUT`: ``view`` holds the camera's :func:`view_block` and ``frame`` the view's ``Frame``
    block, and ``sampler`` reads the table of textures.
    """
    rays = traced.rays
    assert rays.records is not None and rays.vertices is not None and rays.indices is not None
    return [
        AccelerationBinding(0, rays.scene),
        BufferBinding(1, view, size=VIEW_BYTES),
        BufferBinding(2, frame, size=framescene.FRAME_BYTES),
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
        # The frame's depth, normals and surface, the colour and depth of the frame before, the compact target, and the
        # bounce light's cache and its links.
        inputs = (DEPTH, COLOUR, COLOUR, SAMPLED, COLOUR, COLOUR, COLOUR, COLOUR)
        self._pass = ComputeScreenPass(device, 'rt_reflect', 'trace_compute', 2, inputs, block_bytes, filter='linear',
                                       further=_REFLECTION_LAYOUT)
        #: The checkerboard of :attr:`share` 2: its traced pixels side by side, and them put in their places.
        self._compact = ComputeScreenPass(device, 'rt_reflect', 'compact_trace_compute', 2, inputs, block_bytes,
                                          filter='linear',
                                          further=_REFLECTION_LAYOUT)
        self._expand = ComputeScreenPass(device, 'rt_reflect', 'expand_compute', 1, inputs, block_bytes,
                                         filter='linear', further=_REFLECTION_LAYOUT)
        self._grid = LightGrid(device)
        self._halved: Optional[Texture] = None
        self._view = device.create_buffer(BufferUsage.UNIFORM, VIEW_BYTES)
        self._frame = device.create_buffer(BufferUsage.UNIFORM, framescene.FRAME_BYTES)
        self._sampler = device.create_sampler(filter='linear', wrap='repeat')
        self._group: Optional[tuple[tuple[object, ...], BindGroup, BindGroup, BindGroup]] = None
        #: The ``GiView`` block of the cache a frame's hits read: all zero where there is none, which the shader reads
        #: as no cache.
        self._gi = device.create_buffer(BufferUsage.UNIFORM, GI_VIEW_BYTES)
        #: What is bound in place of a cache's atlas, links and marks where there is none.
        self._no_atlas = device.create_texture(1, 1, TextureFormat.RGBA16_FLOAT,
                                               TextureUsage.SAMPLED | TextureUsage.COPY_DST)
        self._no_links = device.create_texture(1, 1, TextureFormat.R8_UNORM,
                                               TextureUsage.SAMPLED | TextureUsage.COPY_DST)
        self._no_marks = device.create_texture(1, 1, TextureFormat.R32_FLOAT, TextureUsage.STORAGE)
        self._no_atlas.write(np.zeros((1, 1, 4), np.float16))
        self._no_links.write(np.zeros((1, 1), np.uint8))

    def run(self, frame: Frame, output: Texture, block: bytes, inputs: Sequence[Texture], model_view: np.ndarray,
            projection: np.ndarray, traced: TracedFrame, share: int = 1) -> None:
        """Record the trace into ``output``, a texture of :attr:`~OpenGLContext.render.device.TextureUsage.STORAGE`.

        ``block`` is the reflection passes' uniform block and ``inputs`` the frame's depth, normals and surface and the
        colour and depth of the frame before.  With ``share`` 2 half the pixels trace, in a checkerboard that swaps each
        frame, and the others hold -1 in alpha for the filter to fill (the block's ``traced.z`` says so to the filter).
        """
        self._view.write(view_block(model_view, projection, output.height, traced.casting, traced.seed))
        self._frame.write(traced.frame_block)
        first = int(np.frombuffer(traced.frame_block, dtype=np.uint32, count=1, offset=framescene.LIGHT_INFO_OFFSET)[0])
        grid = self._grid.run(frame, traced.lights, traced.light_rows, first)
        cache = traced.cache
        self._gi.write(cache.block if cache is not None else bytes(GI_VIEW_BYTES))
        held = (cache.atlas, cache.links) if cache is not None else (self._no_atlas, self._no_links)
        marks = cache.marks if cache is not None else self._no_marks
        key = (traced.rays.serial, traced.irradiance, traced.prefilter, traced.environment_sampler, traced.zones,
               traced.lights, grid)
        if self._group is None or self._group[0] != key:
            bindings = [*hit_bindings(traced, self._view, self._frame, self._sampler), BufferBinding(len(LAYOUT), grid),
                        BufferBinding(len(LAYOUT) + 1, self._gi, size=GI_VIEW_BYTES)]
            self._group = (key, self._pass.group(bindings), self._compact.group(bindings), self._expand.group(bindings))
        # The passes that read no compact target are given the normals in its place.
        if share < 2:
            self._pass.run(frame, (output, marks), block, (*inputs, inputs[1], *held), further=self._group[1])
            return
        halved = (max(1, (output.width + 1) // 2), output.height)
        if self._halved is None or (self._halved.width, self._halved.height) != halved:
            self._halved = self._device.create_texture(*halved, TextureFormat.RGBA16_FLOAT,
                                                       TextureUsage.STORAGE | TextureUsage.SAMPLED)
            self._compact.release()
            self._expand.release()
        self._compact.run(frame, (self._halved, marks), block, (*inputs, inputs[1], *held), further=self._group[2])
        self._expand.run(frame, (output,), block, (*inputs, self._halved, *held), further=self._group[3])

    def release(self) -> None:
        """Forget the bind groups, which hold what they were made for."""
        self._group = None
        self._halved = None
        self._grid.release()
        for each in (self._pass, self._compact, self._expand):
            each.release()
