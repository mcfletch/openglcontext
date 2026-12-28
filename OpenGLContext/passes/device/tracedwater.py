"""Water sheets shaded by ray query for the raster pass, on a device with ray queries and a table of textures
(``water.traced``).

The frame's opaque surfaces are lit first.  :class:`TracedWater` then copies that picture and draws each sheet of water
over it (``shaders/slang/water.slang``): the sheet's vertices are moved by the wave field in the vertex stage, and a
fragment in front of the opaque depth is shaded from the copy read where the view ray bends at the surface, less what
the water between absorbs, from a ray along the reflection of the rippled normal, from the highlights of the frame's
lights and from the foam where the water is shallow.  The fragment's colour replaces the picture, so the sheet is opaque
to what is behind it and needs no place among the blended draws.

The reflection rays are traced ahead of that draw, by a compute pass: the sheets are first drawn into two textures that
hold each pixel's ray (``water_rays_fragment``), ``water_trace_compute`` traces them, and the draw that shades the
sheets reads what it found.  A compute shader crosses the ray scene in less time than a fragment shader does.  A ray
meets what a :class:`~OpenGLContext.passes.device.rayrecords.FrameRays` holds, shaded as the traced reflections shade a
hit (:mod:`~OpenGLContext.passes.device.rayreflections`): a point that was on the screen a frame ago takes the colour it
had there.  The frame before is kept here (:meth:`TracedWater.remember`), with the depth it was drawn at.  The pass
names no graphics API.
"""
from __future__ import annotations

import dataclasses
import struct
from collections.abc import Callable, Sequence
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.backends.common.passdraws import PassDraws
from OpenGLContext.backends.common import pipelines
from OpenGLContext.backends.common.renderpasses import begin_pass
from OpenGLContext.passes.device import framescene, statetable
from OpenGLContext.passes.screenspacereflections import DEFAULT_REACH, DEFAULT_THICKNESS, NEW_FRAME
from OpenGLContext.passes.device.colorhistory import ColorHistory
from OpenGLContext.passes.device.screenreflections import BLOCK_BYTES, block
from OpenGLContext.passes.device.rayreflections import LAYOUT as TRACE_LAYOUT
from OpenGLContext.passes.device.rayreflections import (
    VIEW_BYTES,
    TracedFrame,
    hit_bindings,
    supported as traces_rays,
    view_block,
)
from OpenGLContext.passes.device.rayshadows import REACH
from OpenGLContext.passes.device.fullscreenpass import GROUP_SIZE
from OpenGLContext.render import slang
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, CompareFunction, CullMode, DepthState,
    Device, Frame, ComputePipelineDescription, FrontFace, IndexFormat, Pipeline, PrimitiveTopology, SamplerBinding,
    ShaderStages, Texture, TextureBinding, TextureFormat, TextureUsage, TextureTableBinding,
)
from OpenGLContext.render.rays import AccelerationBinding
from OpenGLContext.render.state import PipelineState
from OpenGLContext.scenegraph.water import medium as water_medium
from OpenGLContext.scenegraph.water.surface import WATER_IOR, WATER_ROUGHNESS

__all__ = ['CLEAR_ABSORPTION', 'DEPTH_FORMAT', 'FOAM_DEPTH', 'FOAM_SCALE', 'FOAM_STRENGTH', 'RIPPLE_MODES', 'SCATTER',
           'SHEET_BYTES', 'Sheet', 'TracedWater',
           'DEFAULT_OPTIONS', 'WaterOptions', 'eligible', 'options_of', 'pipeline_flags', 'sheet_of', 'supported']

#: What the previous frame's depth is kept as: its rows run from the bottom, as the reflection pyramid's do.
DEPTH_FORMAT = TextureFormat.R32_FLOAT
#: How deep the water is where its foam thins to nothing, in metres; the size of the foam's pattern in metres; how much
#: of the pattern shows at the shore, 0 to 1.
FOAM_DEPTH = 0.3
FOAM_SCALE = 0.4
FOAM_STRENGTH = 0.8
#: The multiple of the medium's attenuation each of red, green and blue suffers in clear water.
CLEAR_ABSORPTION = (1.0, 0.55, 0.4)
#: The medium's own light as a multiple of the light that arrives at the surface.
SCATTER = 3.0
#: The bytes of one sheet's block, the shader's ``WaterDraw``: two matrices, nine vectors and the world to the sheet's
#: own space.
SHEET_BYTES = 2 * 64 + 9 * 16 + 64
#: What a sheet's reflection ray follows (``water.reflectionRipple``): ``traced``, the normal the ripple gives each
#: pixel; ``shaded``, the swell's normal, which neighbouring pixels share, with the ripple applied where the ray's hit
#: is read from the frame before and where it misses.
RIPPLE_MODES = ('traced', 'shaded')

_OBJECT_ROUGHNESS = 2 * 64 + 2 * 16 + 4
_OBJECT_SCOPE = 2 * 64 + 4 * 16


def supported(device: Device) -> bool:
    """Whether ``device`` traces water: it traces reflections, reads depth texel by texel and renders to the depth
    copy's format.
    """
    return traces_rays(device) and device.depth_texel_reads and device.can_render_to(DEPTH_FORMAT)


def eligible(draw: Any) -> bool:
    """Whether the draw of a shape is water this pass shades: a mesh moved by a wave, drawn once, from its own vertices.
    """
    return (draw.kind == 'mesh' and draw.wave is not None and draw.skin is None and not draw.instanced
            and draw.wire is None
            and draw.parts is None and draw.run_key is None and not draw.extras and not draw.glass
            and draw.mesh is not None)


class Sheet(NamedTuple):
    """One draw of water: its mesh, the state of the pipeline that draws it and the bytes of its ``WaterDraw`` block."""

    mesh: Any
    cull: str
    front_face: str
    block: bytes


def sheet_of(draw: Any, medium: Optional[Any] = None) -> Sheet:
    """The sheet of ``draw``, an eligible draw.

    Its matrices and the roughness and light scope of its material are those of the draw's object block; the wave is its
    geometry's at its ``wave_time``; the medium (``water`` of :data:`~OpenGLContext.scenegraph.water.medium.MEDIA` where
    None) gives the colour that deep water takes and the distance it takes it over, unless the style has a
    ``bodyVisibility``, which replaces the medium's visibility and the style's ``bodyColor`` its colour.  The style's
    ``bodyAbsorption`` and its films (``oil``, ``litter``, ``scum``) are the last two rows.
    """
    wave = statetable.wave_rows(draw.wave)
    assert wave is not None
    held = medium if medium is not None else water_medium.MEDIA[water_medium.WATER]
    style = draw.wave.waveStyle
    rough = (
        struct.unpack_from('<f', draw.block, _OBJECT_ROUGHNESS)[0]
        if len(draw.block) > _OBJECT_ROUGHNESS + 4
        else WATER_ROUGHNESS
    )
    scope = struct.unpack_from('<f', draw.block, _OBJECT_SCOPE)[0] if len(draw.block) > _OBJECT_SCOPE + 4 else 0.0
    rows = np.zeros((9, 4), np.float32)
    rows[0:4] = wave
    body_visibility = float(getattr(style, 'bodyVisibility', 0.0))
    if body_visibility > 0.0:
        rows[4] = (*(float(each) for each in style.bodyColor), body_visibility)
    else:
        rows[4] = (*(float(each) for each in held.color), float(held.visibility))
    rows[5] = (WATER_IOR, rough, FOAM_DEPTH, scope)
    rows[6] = (FOAM_SCALE, FOAM_STRENGTH, SCATTER, float(getattr(style, 'caustics', 0.0)))
    rows[7] = (*(float(each) for each in getattr(style, 'bodyAbsorption', CLEAR_ABSORPTION)), 0.0)
    rows[8] = (float(getattr(style, 'oil', 0.0)), float(getattr(style, 'litter', 0.0)),
               float(getattr(style, 'scum', 0.0)), 0.0)
    world = np.asarray(draw.world if draw.world is not None else _IDENTITY, dtype=np.float64)
    return Sheet(draw.mesh, draw.cull, draw.front_face,
                 draw.block[:2 * 64] + rows.tobytes() + framescene.matrix_bytes(np.linalg.inv(world)))


#: The sizes a sheet's reflection is traced at (``water.reflectionScale``), as a share of the water pass's width and
#: height.
REFLECTION_SCALES = (1.0, 0.5)
#: The format of the traced reflection: its colour, and in alpha how far its ray went (``water.slang``).
REFLECTION_FORMAT = TextureFormat.RGBA16_FLOAT
#: The format of the two textures the sheets draw their rays into: where each starts, and the way it goes.
RAY_FORMAT = TextureFormat.RGBA32_FLOAT


class WaterOptions(NamedTuple):
    """What a definition asks of the sheets' reflection rays: the pixels that share one (``water.reflectionShare``),
    their length in metres, 0 the frame's (``water.reflectionReach``), the normal they follow, one of
    :data:`RIPPLE_MODES` (``water.reflectionRipple``), and the size they are traced at, one of :data:`REFLECTION_SCALES`
    (``water.reflectionScale``)."""

    share: int = 1
    reach: float = 0.0
    ripple: str = 'traced'
    scale: float = 1.0


#: The options of a definition that sets none and an environment that names none: a ray for each pixel, of the frame's
#: reach, along the ripple.
DEFAULT_OPTIONS = WaterOptions()


def options_of(source: Any) -> WaterOptions:
    """The :class:`WaterOptions` of ``source``'s definition, each from its environment variable where the definition
    sets none.
    """
    ripple = renderoptions.option_choice(source, 'water.reflectionRipple')
    return WaterOptions(
        share=renderoptions.option_integer(source, 'water.reflectionShare'),
        reach=renderoptions.option_number(source, 'water.reflectionReach'),
        ripple=ripple if ripple in RIPPLE_MODES else RIPPLE_MODES[0],
        scale=0.5 if renderoptions.option_number(source, 'water.reflectionScale') <= 0.75 else 1.0)


def pipeline_flags(mask: bool, thinned: bool, shared: bool, shaded_ripple: bool = False,
                   half_read: bool = False) -> int:
    """The ``SHEET_FLAGS`` constant of the sheet's pipelines (``water.slang``): bit 0 the sheet reads the shadow mask,
    bit 1 its rays meet the copies of the masked meshes, bit 2 the pixels of a 2 by 2 quad share one reflection ray, bit
    3 the ray follows the swell's normal (``shaded`` ripple), bit 4 the reflection is traced at half the size."""
    return int(mask) | 2 * int(thinned) | 4 * int(shared) | 8 * int(shaded_ripple) | 16 * int(half_read)


_VERTEX_FRAGMENT = ShaderStages.GRAPHICS
_FRAGMENT = ShaderStages.FRAGMENT
#: Group 0: the screen-space block the trace reads, and the sheet's block, which each draw names an offset of.
_BLOCK_GROUP = (BindingLayout(0, BindingKind.UNIFORM, _FRAGMENT),
                BindingLayout(1, BindingKind.UNIFORM, _VERTEX_FRAGMENT, dynamic=True))
#: Group 1: the opaque depth, the lit picture, the frame before and its depth, the sampler that reads the pictures, the
#: shadow mask and the traced reflection.
_IMAGE_GROUP = (
    BindingLayout(0, BindingKind.DEPTH_TEXTURE, _FRAGMENT),
    BindingLayout(1, BindingKind.TEXTURE, _FRAGMENT),
    BindingLayout(2, BindingKind.TEXTURE, _FRAGMENT),
    BindingLayout(3, BindingKind.TEXTURE_UNFILTERABLE, _FRAGMENT),
    BindingLayout(4, BindingKind.SAMPLER, _FRAGMENT),
    BindingLayout(5, BindingKind.TEXTURE_UNFILTERABLE, _FRAGMENT),
    BindingLayout(6, BindingKind.TEXTURE_UNFILTERABLE, _FRAGMENT),
)
#: Group 2: what the reflection traces read, the vertex stage reading the frame block as well.
_TRACE_GROUP = (*(dataclasses.replace(each, visibility=_VERTEX_FRAGMENT) if each.index == 2 else each
                  for each in TRACE_LAYOUT),
                BindingLayout(len(TRACE_LAYOUT), BindingKind.STORAGE, ShaderStages.FRAGMENT))
_DEPTH_COPY_GROUP = (BindingLayout(0, BindingKind.DEPTH_TEXTURE, _FRAGMENT),)


def _computed(layouts: Sequence[BindingLayout]) -> tuple[BindingLayout, ...]:
    return tuple(dataclasses.replace(each, visibility=ShaderStages.COMPUTE) for each in layouts)


#: The groups of the compute pass that traces the rays: the screen-space block; the frame before, its depth and the
#: sampler that reads it, at their places in group 1 of the draws; what the rays read; and the rays' origins and
#: directions with the texture the trace writes.
_TRACER_GROUPS = (
    _computed(_BLOCK_GROUP[:1]),
    _computed([each for each in _IMAGE_GROUP if each.index in (2, 3, 4)]),
    _computed(_TRACE_GROUP),
    _computed((BindingLayout(0, BindingKind.TEXTURE_UNFILTERABLE, _FRAGMENT),
               BindingLayout(1, BindingKind.TEXTURE_UNFILTERABLE, _FRAGMENT),
               BindingLayout(2, BindingKind.STORAGE_TEXTURE, _FRAGMENT))),
)

_IDENTITY = np.identity(4)


class _Reflection(NamedTuple):
    """The textures of a traced reflection, of one size: the rays the sheets draw, the depth that keeps the nearest
    sheet's in each texel, and what the compute pass traces from them."""

    origins: Texture
    directions: Texture
    traced: Texture
    depth: Texture


def _half_size(size: tuple[int, int]) -> tuple[int, int]:
    """The size of the reflection traced at half the size of a pass ``size`` pixels across and high: each texel stands
    for 2 by 2 pixels.
    """
    return (-(-size[0] // 2), -(-size[1] // 2))


class TracedWater:
    """The water of one view's frames: the textures it draws with, its pipelines, and the frame before."""

    def __init__(self, device: Device) -> None:
        self._device = device
        #: The finished colour of the frame before and the camera it was drawn with, which reflected points are looked
        #: up in.
        self.history = ColorHistory(device)
        self._lit: Optional[Texture] = None
        self._depth: Optional[Texture] = None
        self._depth_then: Optional[Texture] = None
        #: The textures of the traced reflection, at the size and depth format the last frame asked for.
        self._reflection: Optional[_Reflection] = None
        self._pipelines: dict[tuple, Pipeline] = {}
        #: The compute pipelines that trace the rays, by their ``SHEET_FLAGS``.
        self._tracers: dict[int, Pipeline] = {}
        self._copy: Optional[Pipeline] = None
        self._groups: dict[tuple, BindGroup] = {}
        self._sheets: Optional[Buffer] = None
        self._capacity = 0
        self._block = device.create_buffer(BufferUsage.UNIFORM, BLOCK_BYTES)
        self._view = device.create_buffer(BufferUsage.UNIFORM, VIEW_BYTES)
        self._frame = device.create_buffer(BufferUsage.UNIFORM, framescene.FRAME_BYTES)
        self._sampler = device.create_sampler(filter='linear', wrap='clamp')
        self._trace_sampler = device.create_sampler(filter='linear', wrap='repeat')
        self._stride = max(1, int(device.uniform_alignment))

    @property
    def stride(self) -> int:
        """The bytes between one sheet's block and the next in the buffer they are written to."""
        return -(-SHEET_BYTES // self._stride) * self._stride

    def _fit(self, colour: Texture, depth: Texture, sheets: int) -> None:
        size = (colour.width, colour.height)
        if self._lit is None or (self._lit.width, self._lit.height) != size or self._lit.format is not colour.format:
            self._lit = self._device.create_texture(
                *size, colour.format, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
            self._depth_then = self._device.create_texture(*size, DEPTH_FORMAT, TextureUsage.RENDER
                                                           | TextureUsage.SAMPLED)
            self._groups.clear()
            self.history.reset()
        if (
            self._depth is None
            or (self._depth.width, self._depth.height) != size
            or self._depth.format is not depth.format
        ):
            self._depth = self._device.create_texture(*size, depth.format, TextureUsage.RENDER)
            self._groups.clear()
        if sheets > self._capacity:
            self._capacity = max(sheets, 2 * self._capacity, 4)
            self._sheets = self._device.create_buffer(BufferUsage.UNIFORM, self._capacity * self.stride)
            self._groups.clear()

    def _reflection_targets(self, size: tuple[int, int], depth: Texture) -> _Reflection:
        """The textures of a reflection traced at ``size``, whose rays are drawn with a depth of ``depth``'s format."""
        held = self._reflection
        if held is None or (held.traced.width, held.traced.height) != size or held.depth.format is not depth.format:
            make = self._device.create_texture
            drawn = TextureUsage.RENDER | TextureUsage.SAMPLED
            held = self._reflection = _Reflection(
                make(*size, RAY_FORMAT, drawn), make(*size, RAY_FORMAT, drawn),
                make(*size, REFLECTION_FORMAT, TextureUsage.STORAGE | TextureUsage.SAMPLED),
                make(*size, depth.format, TextureUsage.RENDER))
            self._groups.clear()
        return held

    def _pipeline(self, colour: TextureFormat, depth: TextureFormat, sheet: Sheet, flags: int, entry: str,
                  more: tuple[TextureFormat, ...] = ()) -> Pipeline:
        """The pipeline that draws ``sheet`` with the fragment entry ``entry`` and ``flags``, into a colour target of
        format ``colour``, those of ``more`` and a depth of format ``depth``."""
        key = (colour, depth, sheet.cull, sheet.front_face, flags, more, entry)
        found = self._pipelines.get(key)
        if found is None:
            state = PipelineState(
                cull=CullMode(sheet.cull), front_face=FrontFace(sheet.front_face),
                depth=DepthState(write=True, compare=CompareFunction.LESS))
            found = self._pipelines[key] = self._device.create_pipeline(pipelines.description(
                state, program=slang.stage_modules(self._device, ('water_vertex', 'water_vertex'), ('water', entry)),
                vertex_layouts=(framescene.VERTEX_LAYOUT,), bind_groups=(_BLOCK_GROUP, _IMAGE_GROUP, _TRACE_GROUP),
                color_format=colour, depth_format=depth, extra_color_formats=more, constants={'SHEET_FLAGS': flags}))
        return found

    def _tracer(self, flags: int) -> Pipeline:
        """The compute pipeline that traces the rays of the sheets with ``flags``."""
        found = self._tracers.get(flags)
        if found is None:
            found = self._tracers[flags] = self._device.create_compute_pipeline(ComputePipelineDescription(
                slang.module_program(self._device, 'water', compute='water_trace_compute'), _TRACER_GROUPS,
                constants={'SHEET_FLAGS': flags}))
        return found

    def _group(self, pipeline: Pipeline, index: int, key: tuple, entries: Sequence[Any]) -> BindGroup:
        full = (pipeline, index, *key)
        found = self._groups.get(full)
        if found is None:
            if len(self._groups) > 64:
                self._groups.clear()
            found = self._groups[full] = self._device.create_bind_group(pipeline, index, entries)
        return found

    def run(self, frame: Frame, colour: Texture, depth: Texture, sheets: Sequence[Sheet], traced: TracedFrame,
            model_view: np.ndarray, clip_projection: np.ndarray, mask: Optional[Texture] = None,
            surface: Optional[Texture] = None, options: WaterOptions = DEFAULT_OPTIONS) -> None:
        """Record the water over ``colour``, the lit opaque picture of a frame whose depth is ``depth``.

        ``model_view`` is the camera's world-to-eye matrix and ``clip_projection`` the projection the frame was drawn
        with, the temporal jitter included, both in the row-vector convention.  ``traced`` is what the reflection rays
        are traced with.  ``mask`` is the shadow mask the frame's prepass traced for ``depth``, whose rays toward the
        sun the caustics on the bed read in place of tracing them again; with None the sheet traces them.  ``surface``
        is the surface attachment of the frame's G-buffer (:mod:`~OpenGLContext.passes.device.gbuffertargets`), where
        the frame has one: the pixels the sheet covers are given surface class 0 there, so the screen-space passes that
        follow trace nothing for them and leave their colour as the sheet made it.  ``options`` are the reflection
        rays'.
        """
        if not sheets:
            return
        self._fit(colour, depth, len(sheets))
        assert (
            self._lit is not None
            and self._depth is not None
            and self._depth_then is not None
            and self._sheets is not None
        )
        found = self.history.eye_to_previous(model_view)
        past = self.history.texture
        usable = found is not None and past is not None
        size = (colour.width, colour.height)
        self._block.write(block(clip_projection, found if found is not None else _IDENTITY, size, size, 1.0,
                                DEFAULT_THICKNESS, 0,
                                DEFAULT_REACH, usable, 0, NEW_FRAME, True))
        self._view.write(view_block(model_view, clip_projection, colour.height, traced.casting, traced.seed,
                                    reflection_reach=options.reach if options.reach > 0.0 else REACH))
        half = options.scale < 1.0
        thinned = renderoptions.ray_alpha_mode() == 'coarse'
        flags = pipeline_flags(mask is not None, thinned, options.share > 1 and not half, options.ripple == 'shaded',
                               half)
        self._frame.write(traced.frame_block)
        stride = self.stride
        packed = bytearray(len(sheets) * stride)
        for number, sheet in enumerate(sheets):
            packed[number * stride:number * stride + SHEET_BYTES] = sheet.block
        self._sheets.write(bytes(packed))
        frame.copy_texture(colour, self._lit, colour.width, colour.height)
        history = past if past is not None else self._lit
        mask_read = mask if mask is not None else self._lit
        rays = traced.rays
        assert rays.records is not None and rays.vertices is not None and rays.indices is not None
        assert traced.tiles is not None, 'the water trace reads the tile lists of the frame\'s lights'
        trace_key = (rays.serial, traced.irradiance, traced.prefilter, traced.environment_sampler, traced.zones,
                     traced.lights, traced.tiles)
        trace = [*hit_bindings(traced, self._view, self._frame, self._trace_sampler),
                 BufferBinding(len(TRACE_LAYOUT), traced.tiles)]
        reflection = self._reflection_targets(_half_size(size) if half else size, depth)
        # The rays' draw reads no traced reflection: the copy of the lit picture stands in its place.
        images = (depth, self._lit, history, self._depth_then, mask_read, self._lit)
        with begin_pass(frame, reflection.origins, reflection.depth, clear=(0.0, 0.0, 0.0, 0.0),
                        extra_colors=(reflection.directions,)) as encoder:
            self._draw(encoder, sheets, images, trace_key, trace, lambda sheet: self._pipeline(
                RAY_FORMAT, depth.format, sheet, flags, 'water_rays_fragment', (RAY_FORMAT,)))
        self._trace(frame, reflection, history, trace_key, trace, flags)
        images = (*images[:5], reflection.traced)
        entry, more = ('water_fragment', ()) if surface is None else ('water_gbuffer_fragment', (surface.format,))
        with begin_pass(frame, colour, self._depth, clear=None,
                        extra_colors=() if surface is None else (surface,)) as encoder:
            self._draw(encoder, sheets, images, trace_key, trace, lambda sheet: self._pipeline(
                colour.format, depth.format, sheet, flags, entry, more))
        self._keep_depth(frame, depth)

    def _trace(self, frame: Frame, reflection: _Reflection, history: Texture, trace_key: tuple, trace: list[Any],
               flags: int) -> None:
        """Record the compute pass that traces the rays of ``reflection`` into it, a hit that was on screen read from
        ``history``.
        """
        assert self._depth_then is not None
        pipeline = self._tracer(flags)
        groups = (
            self._group(pipeline, 0, (), [BufferBinding(0, self._block, size=BLOCK_BYTES)]),
            self._group(pipeline, 1, (history, self._depth_then), [
                TextureBinding(2, history), TextureBinding(3, self._depth_then), SamplerBinding(4, self._sampler)]),
            self._group(pipeline, 2, trace_key, trace),
            self._group(pipeline, 3, tuple(reflection), [
                TextureBinding(0, reflection.origins), TextureBinding(1, reflection.directions),
                TextureBinding(2, reflection.traced)]),
        )
        width, height = reflection.traced.width, reflection.traced.height
        with frame.compute_pass(writes=(reflection.traced,)) as encoder:
            encoder.set_pipeline(pipeline)
            for number, group in enumerate(groups):
                encoder.set_bind_group(number, group)
            encoder.dispatch((width + GROUP_SIZE - 1) // GROUP_SIZE, (height + GROUP_SIZE - 1) // GROUP_SIZE, 1)

    def _draw(self, encoder: Any, sheets: Sequence[Sheet], images: tuple[Texture, ...], trace_key: tuple,
              trace: list[Any],
              pipeline_of: Callable[[Sheet], Pipeline]) -> None:
        """Draw ``sheets`` in the pass of ``encoder`` with the pipeline ``pipeline_of`` names for each, group 1 binding
        ``images`` (the opaque depth, the lit picture, the frame before and its depth, the shadow mask and the traced
        reflection) and group 2 ``trace``."""
        assert self._sheets is not None
        current: Optional[Pipeline] = None
        verbs = PassDraws(encoder)
        for number, sheet in enumerate(sheets):
            pipeline = pipeline_of(sheet)
            if pipeline is not current:
                current = pipeline
                encoder.set_pipeline(pipeline)
                depth, lit, history, history_depth, mask_read, reflection = images
                encoder.set_bind_group(1, self._group(pipeline, 1, images, [
                    TextureBinding(0, depth), TextureBinding(1, lit), TextureBinding(2, history),
                    TextureBinding(3, history_depth),
                    SamplerBinding(4, self._sampler), TextureBinding(5, mask_read), TextureBinding(6, reflection)]))
                encoder.set_bind_group(2, self._group(pipeline, 2, trace_key, trace))
            encoder.set_bind_group(0, self._group(pipeline, 0, (self._sheets,), [
                BufferBinding(0, self._block, size=BLOCK_BYTES), BufferBinding(1, self._sheets, size=SHEET_BYTES)]),
                (number * self.stride,))
            mesh = sheet.mesh
            encoder.set_vertex_buffer(0, mesh.vertices)
            encoder.set_index_buffer(mesh.index_buffer)
            verbs.draw_elements(PrimitiveTopology.TRIANGLE_LIST, mesh.index_count, IndexFormat.UINT32,
                                first_index=mesh.first_index, base_vertex=mesh.base_vertex)

    def _keep_depth(self, frame: Frame, depth: Texture) -> None:
        """Record the opaque depth of this frame into the texture the next frame's reflected points are checked against.
        """
        assert self._depth_then is not None
        if self._copy is None:
            self._copy = self._device.create_pipeline(pipelines.description(
                PipelineState(), program=slang.module_program(self._device, 'water_depth', vertex='screen_vertex',
                                                              fragment='copy_fragment'),
                bind_groups=(_DEPTH_COPY_GROUP,), color_format=DEPTH_FORMAT))
        group = self._group(self._copy, 0, (depth,), [TextureBinding(0, depth)])
        with begin_pass(frame, self._depth_then, None, clear=(1.0, 0.0, 0.0, 1.0)) as encoder:
            encoder.set_pipeline(self._copy)
            encoder.set_bind_group(0, group)
            encoder.draw(3)

    def remember(self, frame: Frame, shown: Texture, model_projection: np.ndarray) -> None:
        """Keep ``shown``, the finished colour of the frame, and the camera it was drawn with, for the next frame's
        reflections.
        """
        self.history.remember(frame, shown, model_projection)

    def reset(self) -> None:
        """Forget the frame before: the next frame that has water traces against none."""
        self.history.reset()

    def restart(self) -> None:
        """Have the next frame reflect nothing of the frames before, as the first frame does."""
        self.history.reset()

    def release(self) -> None:
        """Give back what the pass holds."""
        self.history.release()
        self._groups.clear()
        self._pipelines.clear()
        self._tracers.clear()
        self._copy = self._reflection = None
        self._lit = self._depth = self._depth_then = self._sheets = None
        self._capacity = 0
