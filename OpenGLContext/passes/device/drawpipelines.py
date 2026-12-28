"""The pipelines, bind groups and draw recording of a device pass.

:func:`describe` is the pipeline of a draw from its :class:`DrawTraits` and the
:class:`~OpenGLContext.passes.device.passstates.PassState` of the pass, with no device.  A :class:`DevicePipelines`
keeps the pipelines, bind groups and plans made on one device and records draws into a render pass with them.  The
buffers of the frame being drawn are its host's (:class:`DrawSources`).
"""

from __future__ import annotations

import dataclasses
import functools
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, NamedTuple, Optional, Union, cast

import numpy as np

from OpenGLContext.backends.common.passdraws import PassDraws
from OpenGLContext.backends.common import pipelines
from OpenGLContext.passes import shadowmath
from OpenGLContext.passes.device import (
    castercolumns, glassdraws, environmentprobe, lightbuffers, maptables, materialextensions, motionbuffers,
    oittargets, picktargets, probegridbuffers, rayshadows, scattertargets, framescene, shadowlayers, jointpalette,
    gbuffertargets,
)
from OpenGLContext.passes.device.framedraws import CasterRun, Draw, Layers, Mesh, Resources
from OpenGLContext.passes.device.passstates import PassReads, PassState
from OpenGLContext.render import slang
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, BlendState, Buffer, BufferBinding, CompareFunction, CullMode, DepthState,
    Device, DeviceUnavailable, FrontFace, IndexFormat, Pipeline, PrimitiveTopology, RenderPassEncoder, Sampler,
    SamplerBinding, ShaderStages, SourceProgram, Texture, TextureBinding, TextureFormat, VertexLayout,
)
from OpenGLContext.render.batcheddraws import MESH_ROW_WIDTH, MeshPlan, MeshSet, RUN_ROW_WIDTH, RunPlan
from OpenGLContext.render.state import PipelineState
from OpenGLContext.scenegraph.texturelayers import MAX_LAYERS

if TYPE_CHECKING:
    from OpenGLContext.passes.device.mirrorstage import DeviceMirrors
    from OpenGLContext.passes.device.devicepass import DevicePass


#: The Slang module of the lit surface, which also draws the backgrounds, lines, points, shadow casters, picks, G-buffer
#: and motion.
LIT_MODULE = 'pbr_lit'


def lit_defines(layers: bool = True, blockers: bool = True, rays: bool = False, tabled: bool = False) -> dict[str, int]:
    """The definitions of the variant of :data:`LIT_MODULE` for a choice of ``layers``, ``blockers``, ``rays`` and
    ``tabled``.

    With ``layers`` false the module has no texture layer bindings and a chain reads white, for a device whose stages
    bind fewer than :data:`LIT_TEXTURES` textures (:func:`layers_fit`).  With ``blockers`` false a soft spot shadow
    filters over a fixed radius where the module would search the shadow map for the blockers, for a device that cannot
    read a depth texture texel by texel.  With ``rays`` its lights' shadows are traced
    (:mod:`~OpenGLContext.passes.device.rayshadows`), which Vulkan alone has.  With ``tabled`` the maps are read from a
    table of textures (:mod:`~OpenGLContext.passes.device.maptables`), which Vulkan alone binds.
    """
    return {'LAYERS': int(layers), 'BLOCKERS': int(blockers), 'RAY_SHADOWS': int(rays), 'TABLE': int(tabled)}


#: The sampled textures the lit pipelines bind to the fragment stage: 13 in the object group, the shadow maps' 2 and the
#: environment's 7.
LIT_TEXTURES = 22
#: Those the lit pipelines bind without the texture layers, which are 4 textures, a cube array and a 3D texture.
LIT_TEXTURES_WITHOUT_LAYERS = 16
#: The bindings of the object group that are the texture layers' textures and samplers.
LAYER_BINDINGS = range(20, 30)


def layers_fit(limit: int) -> bool:
    """Whether a device whose stages bind ``limit`` sampled textures can bind the texture layers too.

    ``DeviceUnavailable`` where it cannot bind the lit pipelines' other textures either.
    """
    if limit < LIT_TEXTURES_WITHOUT_LAYERS:
        raise DeviceUnavailable(
            'the lit pipelines bind %d sampled textures to a stage and this device allows %d '
            '(max-sampled-textures-per-shader-stage)' % (LIT_TEXTURES_WITHOUT_LAYERS, limit))
    return limit >= LIT_TEXTURES


def lit_groups(group: tuple[BindingLayout, ...], layers: bool) -> tuple[BindingLayout, ...]:
    """``group`` as a device binds it: with ``layers`` false, without the bindings of the texture layers."""
    if layers:
        return group
    return tuple(each for each in group if each.index not in LAYER_BINDINGS)


#: The frame's bind group: the view's ``Frame`` block, the lights of the frame and the tile lists of the views that have
#: them.
FRAME_GROUP = (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),
               BindingLayout(4, BindingKind.STORAGE, ShaderStages.FRAGMENT),
               BindingLayout(5, BindingKind.STORAGE, ShaderStages.FRAGMENT))
#: The motion pass's frame group: the frame block, the table of the matrices of the draws that moved, the joint palette
#: of the frame before and the model-view each instance of an instanced draw had.
MOTION_FRAME_GROUP = (*FRAME_GROUP, *motionbuffers.FRAME_BINDINGS)
#: A draw of lines, points, a background or a shadow caster reads its object block alone.
PLAIN_GROUP = (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),)
#: A lit surface: the object block, the coordinate mapping, a texture and sampler for each of
#: :data:`~OpenGLContext.passes.device.framescene.MAP_CHANNELS`, and the array of extension maps with its sampler.
#: The textures are 13 of the stage's, with the shadow maps' two and the environment's five beside them; the device asks
#: for more than the 16 WebGPU guarantees (:data:`~OpenGLContext.backends.webgpu.device.STAGE_TEXTURES`).
OBJECT_GROUP = (
    BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),
    BindingLayout(1, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),
    *(BindingLayout(2 + index, BindingKind.TEXTURE, ShaderStages.FRAGMENT)
      for index in range(len(framescene.MAP_CHANNELS))),
    *(BindingLayout(2 + len(framescene.MAP_CHANNELS) + index, BindingKind.SAMPLER, ShaderStages.FRAGMENT)
      for index in range(len(framescene.MAP_CHANNELS))),
    BindingLayout(16, BindingKind.TEXTURE_ARRAY, ShaderStages.FRAGMENT),
    BindingLayout(17, BindingKind.SAMPLER, ShaderStages.FRAGMENT),
    # The texture layers: a 2D texture and a sampler for each place in the chain, a cube map and a 3D texture.
    *(BindingLayout(20 + index, BindingKind.TEXTURE, ShaderStages.FRAGMENT) for index in range(MAX_LAYERS)),
    *(BindingLayout(20 + MAX_LAYERS + index, BindingKind.SAMPLER, ShaderStages.FRAGMENT)
      for index in range(MAX_LAYERS)),
    BindingLayout(28, BindingKind.TEXTURE_CUBE_ARRAY, ShaderStages.FRAGMENT),
    BindingLayout(29, BindingKind.TEXTURE_3D, ShaderStages.FRAGMENT),
    # The table of states: a draw's LocalFog, ClipPlanes, baked light and wave (statetable.py), which water's vertex
    # stage reads too.
    BindingLayout(31, BindingKind.STORAGE, ShaderStages.GRAPHICS),
    # The table of zone states: the environment layers of the zones that reach a draw (framezones.py).
    BindingLayout(32, BindingKind.STORAGE, ShaderStages.FRAGMENT),
    # The table of mirror states: the reflection a mirror draw reads (mirroratlas.py).
    BindingLayout(33, BindingKind.STORAGE, ShaderStages.FRAGMENT),
)


#: A lit surface drawn as lines or points reads its mesh as storage: the vertices and the corner indices.
WIRE_GROUP = (*OBJECT_GROUP, BindingLayout(18, BindingKind.STORAGE, ShaderStages.VERTEX),
              BindingLayout(19, BindingKind.STORAGE, ShaderStages.VERTEX))
#: A skinned mesh drawn as lines or points also reads each vertex's joints and weights, and the joint palette.
SKINNED_WIRE_GROUP = (*WIRE_GROUP, BindingLayout(30, BindingKind.STORAGE, ShaderStages.VERTEX),
                      BindingLayout(35, BindingKind.STORAGE, ShaderStages.VERTEX))

#: A skinned lit surface also reads the joint palette, which is binding 30 of the group (``joint_palette`` in the
#: shader).
SKINNED_OBJECT_GROUP = (*OBJECT_GROUP, BindingLayout(30, BindingKind.STORAGE, ShaderStages.VERTEX))
#: A skinned shadow caster reads its object block and the palette.
SKINNED_PLAIN_GROUP = (*PLAIN_GROUP, BindingLayout(30, BindingKind.STORAGE, ShaderStages.VERTEX))
#: A shadow caster that ClipPlanes clip reads its planes from the table of states.
CLIPPED_PLAIN_GROUP = (*PLAIN_GROUP, BindingLayout(31, BindingKind.STORAGE, ShaderStages.FRAGMENT))
SKINNED_CLIPPED_PLAIN_GROUP = (*SKINNED_PLAIN_GROUP, BindingLayout(31, BindingKind.STORAGE, ShaderStages.FRAGMENT))
#: A shadow caster that is water reads its wave from the table of states in the vertex stage.
WAVED_PLAIN_GROUP = (*PLAIN_GROUP, BindingLayout(31, BindingKind.STORAGE, ShaderStages.VERTEX))

#: A lit surface drawn instanced: the object block's place is taken by the table of every instance's record.
INSTANCED_OBJECT_GROUP = (
    BindingLayout(1, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),
    *OBJECT_GROUP[2:],
    BindingLayout(14, BindingKind.STORAGE, ShaderStages.GRAPHICS),
)
#: The same for the static store's draws on a device with a table of textures: the maps are the table's, whose group
#: (:data:`~OpenGLContext.passes.device.maptables.TABLE_GROUP`) is the pipeline's last.
TABLED_OBJECT_GROUP = tuple(each for each in INSTANCED_OBJECT_GROUP
                            if each.index not in range(2, 2 + len(framescene.MAP_CHANNELS)))
#: A skinned shape of placements also reads the joint palette.
SKINNED_INSTANCED_OBJECT_GROUP = (*INSTANCED_OBJECT_GROUP, BindingLayout(30, BindingKind.STORAGE, ShaderStages.VERTEX))
#: So does a run of the static store's skinned figures whose maps are the table's.
SKINNED_TABLED_OBJECT_GROUP = (*TABLED_OBJECT_GROUP, BindingLayout(30, BindingKind.STORAGE, ShaderStages.VERTEX))
#: A shadow caster drawn instanced reads the matrix of each instance from a table.
SHADOW_INSTANCED_GROUP = (BindingLayout(15, BindingKind.STORAGE, ShaderStages.VERTEX),)
SKINNED_SHADOW_INSTANCED_GROUP = (*SHADOW_INSTANCED_GROUP, BindingLayout(30, BindingKind.STORAGE, ShaderStages.VERTEX))


#: What a lit draw reads beside its shadows: the probe of
#: :data:`~OpenGLContext.passes.device.environmentprobe.ENVIRONMENT_GROUP` the backdrop a transmissive draw refracts,
#: and the light-probe grid (:mod:`~OpenGLContext.passes.device.probegridbuffers`).
ENVIRONMENT_GROUP = (*environmentprobe.ENVIRONMENT_GROUP, BindingLayout(4, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
                     BindingLayout(5, BindingKind.TEXTURE_ARRAY, ShaderStages.FRAGMENT),
                     BindingLayout(6, BindingKind.TEXTURE_UNFILTERABLE, ShaderStages.FRAGMENT),
                     BindingLayout(7, BindingKind.UNIFORM, ShaderStages.FRAGMENT),
                     BindingLayout(8, BindingKind.TEXTURE, ShaderStages.FRAGMENT), *probegridbuffers.layouts())

SHADOW_GROUP = (
    BindingLayout(0, BindingKind.UNIFORM, ShaderStages.FRAGMENT, dynamic=True),
    BindingLayout(1, BindingKind.DEPTH_TEXTURE_ARRAY, ShaderStages.FRAGMENT),
    BindingLayout(2, BindingKind.COMPARISON_SAMPLER, ShaderStages.FRAGMENT),
    BindingLayout(3, BindingKind.DEPTH_CUBE_ARRAY, ShaderStages.FRAGMENT),
)

#: What a shadow map's depth pass adds to a fragment's depth: GL's polygon offset.
SHADOW_FORMAT = TextureFormat.DEPTH32_FLOAT
SHADOW_DEPTH_BIAS = DepthState(True, CompareFunction.LESS, shadowmath.SHADOW_POLYGON_OFFSET_UNITS,
                               shadowmath.SHADOW_POLYGON_OFFSET_FACTOR)


#: The linear HDR format the scene is drawn in while bloom is on, and the bloom chain's.
HDR_FORMAT = TextureFormat.RGBA16_FLOAT

#: The frames a bind group nothing asks for is kept: a view drawn every few frames asks for its groups every few frames.
GROUP_FRAMES = 16


class GroupTable(dict):
    """Bind groups by key, and the :class:`~OpenGLContext.render.batcheddraws.RunPlan` of each run of draws made from
    them, which go when the table is cleared.
    """

    def __init__(self, *given: Any) -> None:
        super().__init__(*given)
        self.plans: dict[tuple, Union[RunPlan, MeshPlan]] = {}
        #: Counts the times the table was cleared, which what is made of its plans is kept for as long as it is the
        #: same.
        self.epoch = 0

    def clear(self) -> None:
        super().clear()
        self.plans.clear()
        self.epoch += 1

    def let_go(self, asked: dict[tuple, int], oldest: int) -> None:
        """Remove the groups asked for no later than frame ``oldest`` and the plans last used no later than it, keeping
        the table, its epoch and the rest.

        ``asked`` is each group's last frame and loses the keys removed.  What a pass made of the groups that remain
        stays valid, so a caster set is not made again.
        """
        for key in [key for key in self if asked.get(key, oldest) <= oldest]:
            del self[key]
            asked.pop(key, None)
        for key in [key for key, plan in self.plans.items() if plan.used <= oldest]:
            del self.plans[key]


class CasterSetPlan:
    """What a pass made of the templates of a :class:`~OpenGLContext.passes.device.castercolumns.CasterColumns` for the
    state it drew them in.
    """

    __slots__ = ('drafts', 'epoch', 'meshes', 'pipelines', 'state', 'table', 'used')

    def __init__(self, meshes: MeshSet, drafts: list[Draw], pipelines: list[Pipeline], state: tuple,
                 table: GroupTable) -> None:
        self.meshes = meshes
        #: The template each list of shared groups is made for, and the pipeline of each list.
        self.drafts = drafts
        self.pipelines = pipelines
        self.state = state
        #: The table of bind groups the plans were made with, and how many times it had been cleared.
        self.table = table
        self.epoch = table.epoch
        #: The frame that last drew the set.
        self.used = -1


def _moded_state(state: PipelineState, blend: Optional[BlendState], depth: Optional[DepthState]) -> PipelineState:
    """``state`` with the blending of a BlendMode and the depth state of a DepthMode, each None where the appearance has
    none.

    A polygon offset is of polygons, so a line's or a point's depth state is taken without it, on a whole number of
    steps.
    """
    if blend is not None:
        state = state.but(blend=blend)
    if depth is not None:
        polygons = state.topology is PrimitiveTopology.TRIANGLE_LIST
        state = state.but(depth=dataclasses.replace(
            depth, bias=round(depth.bias) if polygons else 0, slope_bias=depth.slope_bias if polygons else 0.0))
    return state


class DrawSources(NamedTuple):
    """The buffers and tables of the frame being drawn that its draws bind."""

    frames: Optional[Buffer]
    shadows: Optional[Buffer]
    objects: Optional[Buffer]
    instances: Optional[Buffer]
    caster_views: Optional[Buffer]
    indirect: Optional[Buffer]
    mappings: Optional[Buffer]
    states: Optional[Buffer]
    zones: Optional[Buffer]
    mirrors: Optional[Buffer]
    skin: Optional[jointpalette.SkinPalette]
    motion: Optional[motionbuffers.MotionBuffers]
    light_store: Optional[lightbuffers.LightStore]
    rays: Optional[rayshadows.RayShadows]
    map_table: Optional[maptables.MapTable]
    #: The mirrors, which count what shows of their surfaces.
    sights: DeviceMirrors
    frame_stride: int
    shadow_stride: int
    #: The number of the frame, which says when a plan or group was last used.
    frame: int


class DrawTraits(NamedTuple):
    """What of a draw its pipeline is made from: :func:`describe` reads nothing else of it."""

    kind: str
    blended: bool
    cull: str
    front_face: str
    extras: bool
    instanced: bool
    weighted: bool
    pick: bool
    wire: Optional[str]
    stream: Optional[str]
    skinned: bool
    #: Whether the vertex buffers are a ``PBRMesh``'s points or line segments, laid out as a mesh's.
    shaded: bool
    lit_stream: bool
    clipped: bool
    waved: bool
    features: int
    prepassed: bool
    tabled: bool
    discards: bool
    modes: Optional[tuple]
    #: The parts of the lit surface the draw's material has no use for, which are left out of its fragment stage.
    omitted: int

    @classmethod
    def of(cls, draw: Draw) -> 'DrawTraits':
        """The traits of ``draw``."""
        shadow = draw.kind == 'shadow'
        omitted = (
            materialextensions.omissions(draw.mapping)
            if draw.mapping is not None and not draw.wire and (draw.kind == 'mesh' or draw.lit_stream)
            else 0
        )
        return cls(draw.kind, draw.blended, draw.cull, draw.front_face, draw.extras, draw.instanced, draw.weighted,
                   draw.pick, draw.wire,
                   draw.stream, draw.skin is not None, getattr(draw.mesh, 'shaded_stream', False), draw.lit_stream,
                   draw.clipped and shadow, draw.waved and shadow, draw.features, draw.prepassed, draw.tabled,
                   draw.discards, draw.modes, omitted)


class Description(NamedTuple):
    """The pipeline of a draw of some traits in a pass of a state, with no device."""

    entries: tuple[str, Optional[str]]
    layouts: tuple[VertexLayout, ...]
    groups: tuple[Any, ...]
    color: Optional[TextureFormat]
    depth_format: Optional[TextureFormat]
    extra: tuple[TextureFormat, ...]
    constants: dict[str, float]
    fixed: PipelineState


def describe(traits: DrawTraits, state: PassState) -> Description:
    """The pipeline that draws a draw of ``traits`` in a pass of ``state``."""
    from OpenGLContext.windowsystem.devicewindow import COLOR_FORMAT, DEPTH_FORMAT  # noqa: PLC0415 kept with its use

    topology = PrimitiveTopology.TRIANGLE_LIST
    lit = False
    depth = DepthState(write=not traits.blended, compare=CompareFunction.LESS)
    groups: tuple[Any, ...] = (FRAME_GROUP, PLAIN_GROUP)
    color: Optional[TextureFormat] = HDR_FORMAT if state.hdr else COLOR_FORMAT
    depth_format = DEPTH_FORMAT
    if traits.kind == 'background':
        entries: tuple[str, Optional[str]] = ('background_vertex', 'background_fragment')
        layouts: tuple[VertexLayout, ...] = (framescene.BACKGROUND_LAYOUT,)
        depth = DepthState(write=False, compare=CompareFunction.ALWAYS)
    elif traits.kind == 'face':
        entries = ('face_vertex', 'face_fragment')
        layouts = (framescene.FACE_LAYOUT,)
        groups = (FRAME_GROUP, OBJECT_GROUP)
        depth = DepthState(write=False, compare=CompareFunction.ALWAYS)
    elif traits.kind == 'panorama':
        entries = ('panorama_vertex', 'panorama_fragment')
        layouts = (framescene.SKYBOX_LAYOUT,)
        groups = (FRAME_GROUP, OBJECT_GROUP)
        depth = DepthState(write=False, compare=CompareFunction.ALWAYS)
    elif traits.kind == 'line' and not traits.lit_stream:
        entries = ('line_vertex', 'line_fragment')
        layouts = (framescene.VERTEX_LAYOUT if traits.shaded else framescene.BACKGROUND_LAYOUT,)
        topology = PrimitiveTopology.LINE_LIST
        # The fragment stage reads the table of states, which every pipeline that has it declares whether or not its
        # draws carry a state.
        groups = (FRAME_GROUP, CLIPPED_PLAIN_GROUP)
    elif traits.kind == 'point' and not traits.lit_stream:
        entries = ('point_vertex', 'line_fragment')
        layouts = (framescene.SPRITE_VERTEX_LAYOUT if traits.shaded else framescene.POINT_LAYOUT,)
        groups = (FRAME_GROUP, CLIPPED_PLAIN_GROUP)
    elif traits.kind == 'shadow':
        entries = ('shadow_instanced_vertex' if traits.instanced else 'shadow_vertex', None)
        layouts = (framescene.VERTEX_LAYOUT,)
        depth = SHADOW_DEPTH_BIAS
        color, depth_format = None, SHADOW_FORMAT
        if traits.instanced:
            groups = (FRAME_GROUP, SHADOW_INSTANCED_GROUP)
        if traits.skinned:
            entries = ('shadow_skinned_instanced_vertex' if traits.instanced else 'shadow_skinned_vertex', None)
            layouts = (framescene.VERTEX_LAYOUT, jointpalette.SKIN_LAYOUT)
            groups = (FRAME_GROUP, SKINNED_SHADOW_INSTANCED_GROUP if traits.instanced else SKINNED_PLAIN_GROUP)
        if traits.waved and traits.stream is None:
            entries = ('shadow_waved_vertex', None)
            groups = (FRAME_GROUP, WAVED_PLAIN_GROUP)
        if traits.clipped and traits.stream is None:
            # The planes of ClipPlanes discard fragments of a depth pass of its own, since a vertex stage has no clip
            # distances.
            entries = ('shadow_skinned_clipped_vertex' if traits.skinned else 'shadow_clipped_vertex',
                       'shadow_clipped_fragment')
            groups = (FRAME_GROUP, SKINNED_CLIPPED_PLAIN_GROUP if traits.skinned else CLIPPED_PLAIN_GROUP)
        if traits.stream == 'line':
            layouts = (framescene.VERTEX_LAYOUT if traits.shaded else framescene.BACKGROUND_LAYOUT,)
            topology = PrimitiveTopology.LINE_LIST
        elif traits.stream == 'point':
            entries = ('shadow_point_vertex', None)
            layouts = (framescene.SPRITE_VERTEX_LAYOUT if traits.shaded else framescene.POINT_LAYOUT,)
        if traits.stream is not None:
            # A depth bias is the offset of polygons: GL's polygon offset does not reach a line or a point.
            depth = DepthState(write=True, compare=CompareFunction.LESS)
    else:
        lit = True
        stem = 'vertex_instanced' if traits.instanced else 'vertex_main'
        entries = (stem + '_mapped' if traits.extras and traits.instanced
                   else 'vertex_mapped' if traits.extras else stem,
                   'fragment_instanced' if traits.instanced else 'fragment_main')
        layouts = ((framescene.VERTEX_LAYOUT, framescene.EXTRAS_LAYOUT) if traits.extras
                   else (framescene.VERTEX_LAYOUT,))
        groups = (FRAME_GROUP, TABLED_OBJECT_GROUP if traits.tabled else INSTANCED_OBJECT_GROUP if traits.instanced
                  else OBJECT_GROUP,
                  SHADOW_GROUP, ENVIRONMENT_GROUP)
        if traits.skinned:
            entries = ('vertex_skinned_instanced' if traits.instanced else 'vertex_skinned', entries[1])
            layouts = (framescene.VERTEX_LAYOUT, framescene.EXTRAS_LAYOUT, jointpalette.SKIN_LAYOUT)
            groups = (FRAME_GROUP, SKINNED_TABLED_OBJECT_GROUP if traits.tabled else SKINNED_INSTANCED_OBJECT_GROUP
                      if traits.instanced
                      else SKINNED_OBJECT_GROUP, SHADOW_GROUP, ENVIRONMENT_GROUP)
        if traits.wire is not None:
            # Edges or corners of the triangles, fetched from the mesh's storage.
            entries = ('vertex_wire_%ss' % traits.wire if not traits.skinned
                       else 'vertex_wire_skinned_%ss' % traits.wire, 'fragment_main')
            layouts = ()
            groups = (FRAME_GROUP, WIRE_GROUP if not traits.skinned else SKINNED_WIRE_GROUP, SHADOW_GROUP,
                      ENVIRONMENT_GROUP)
            topology = PrimitiveTopology.LINE_LIST if traits.wire == 'line' else PrimitiveTopology.POINT_LIST
        if traits.kind == 'line':
            topology = PrimitiveTopology.LINE_LIST
        elif traits.kind == 'point':
            entries = ('vertex_sprite_mapped' if traits.extras else 'vertex_sprite', 'fragment_main')
            layouts = ((framescene.SPRITE_VERTEX_LAYOUT, framescene.SPRITE_EXTRAS_LAYOUT) if traits.extras
                       else (framescene.SPRITE_VERTEX_LAYOUT,))
        if state.traced:
            groups = (*groups, rayshadows.GROUP)
        if traits.tabled:
            groups = (*groups, maptables.TABLE_GROUP)

    blend = BlendState.alpha_over() if traits.blended else None
    extra: tuple[TextureFormat, ...] = ()
    if state.scattering:
        # The light the scattering draws take in, and their distance, into the 32-bit buffer.
        entries = (entries[0], 'fragment_instanced_scatter' if traits.instanced else 'fragment_scatter')
        blend, color, depth_format = None, scattertargets.COLOR_FORMAT, scattertargets.DEPTH_FORMAT
    constants: dict[str, float] = (
        {'FEATURES': float(traits.features | (traits.omitted if lit else 0))} if lit
        or (traits.kind in ('line', 'point') and not traits.pick) else {})
    if lit and state.weathered:
        constants['WEATHER'] = 1.0
    if lit and not state.mapped:
        constants['SHADOW_MAPS'] = 0.0
    if traits.lit_stream:
        constants['STREAM'] = 1.0
    if state.over_prepass and traits.prepassed:
        # At the depth the prepass left, reading the shadows traced for it where there are any.
        depth = DepthState(write=not state.lit_gbuffer, compare=CompareFunction.LESS_EQUAL)
    if state.masking and traits.prepassed:
        constants['SHADOW_MASK'] = 1.0
        if state.selecting:
            constants['SELECTION'] = 1.0
        if state.past_mask:
            constants['PAST_MASK'] = 1.0
    if state.gbuffering:
        # The surface into the G-buffer's targets, at the depth the colour passes left it.
        entries = (entries[0], gbuffertargets.INSTANCED_ENTRY if traits.instanced else gbuffertargets.ENTRY)
        blend, color, extra = None, gbuffertargets.FORMATS[0], gbuffertargets.FORMATS[1:]
        depth = gbuffertargets.DEPTH
        constants.update(gbuffertargets.TRACED_CONSTANTS if state.weighing else gbuffertargets.CONSTANTS)
    if state.lit_gbuffer and lit:
        # The surface into the frame's colour and the G-buffer's targets at once, at the depth the prepass left.
        entries = (entries[0], gbuffertargets.LIT_INSTANCED_ENTRY if traits.instanced else gbuffertargets.LIT_ENTRY)
        extra = gbuffertargets.FORMATS
        if state.weighing:
            constants.update(gbuffertargets.LIT_TRACED_CONSTANTS)
    if state.moving:
        # How far the surface moved since the frame before, in the motion texture, against the depth the colour passes
        # left.
        entries = motionbuffers.entries(traits.instanced, traits.skinned, traits.extras, traits.wire, traits.discards)
        blend, color, extra = None, motionbuffers.FORMAT, ()
        depth = motionbuffers.DEPTH
        groups = (MOTION_FRAME_GROUP, *groups[1:])
        constants.update(motionbuffers.CONSTANTS)
    if traits.pick:
        # Ids into the pick target, the nearest surface kept by depth.
        entries = ('vertex_skinned_pick' if traits.skinned
                   else 'vertex_pick_mapped' if traits.extras else 'vertex_pick', 'fragment_pick')
        if traits.kind in ('line', 'point'):
            entries = ('pick_%s_vertex' % traits.kind, 'fragment_pick_stream')
            groups = (FRAME_GROUP, PLAIN_GROUP)
        blend, color, depth_format = None, picktargets.ID_FORMAT, picktargets.Z_FORMAT
        extra = (picktargets.DEPTH_FORMAT,)
        depth = DepthState(write=True, compare=CompareFunction.LESS)
    if traits.weighted:
        # Into the two targets of order-independent transparency, tested against the opaque depth.
        entries = (entries[0], 'fragment_instanced_weighted' if traits.instanced else 'fragment_weighted')
        blend, color, extra = oittargets.ACCUMULATE_BLEND, oittargets.ACCUMULATED_FORMAT, (oittargets.WEIGHT_FORMAT,)
        depth = DepthState(write=False, compare=CompareFunction.LESS_EQUAL)
    fixed = PipelineState(
        topology=topology, cull=CullMode.NONE if traits.wire else CullMode(traits.cull),
        front_face=FrontFace(traits.front_face),
        depth=depth, blend=blend)
    if state.sighting:
        # Depth tested against what the frame drew, and nothing written: what passes is what shows.
        entries, color, extra, constants = (entries[0], None), None, (), {}
        fixed = PipelineState(
            topology=topology, cull=fixed.cull, front_face=fixed.front_face,
            depth=DepthState(write=False, compare=CompareFunction.LESS_EQUAL))
    if state.depth_only and lit:
        # The depth of what a later pass shows over it, the nearest kept: the vertex stage alone, or for a draw that may
        # discard the fragment stage with no colour to write.  A prepass the shadow pass wants normals from writes them
        # as its colour.
        color, extra = rayshadows.NORMAL_FORMAT if state.writing_normals else None, ()
        if traits.discards:
            if state.writing_normals:
                fragment = (
                    rayshadows.CUTOUT_INSTANCED_NORMAL_ENTRY if traits.instanced else rayshadows.CUTOUT_NORMAL_ENTRY
                )
            else:
                fragment = gbuffertargets.CUTOUT_INSTANCED_ENTRY if traits.instanced else gbuffertargets.CUTOUT_ENTRY
            entries = (entries[0], fragment)
            constants.update(gbuffertargets.CONSTANTS)
        else:
            entries, constants = (entries[0], rayshadows.NORMAL_ENTRY if state.writing_normals else None), {}
        fixed = PipelineState(
            topology=topology, cull=fixed.cull, front_face=fixed.front_face,
            depth=DepthState(write=True, compare=CompareFunction.LESS))
    elif state.primed and traits.prepassed and lit:
        fixed = PipelineState(
            topology=topology, cull=fixed.cull, front_face=fixed.front_face,
            depth=DepthState(write=state.primed == 1, compare=CompareFunction.LESS_EQUAL),
            blend=fixed.blend)
    if state.back_facing and lit:
        # The eye-space point of the nearest back face, front faces culled, into the glass's back faces
        # (glassdraws.BackFaces).
        entries, constants = (entries[0], 'fragment_back_face'), {}
        color, extra, depth_format = scattertargets.COLOR_FORMAT, (), scattertargets.DEPTH_FORMAT
        fixed = PipelineState(
            topology=topology, cull=CullMode.FRONT, front_face=fixed.front_face,
            depth=DepthState(write=True, compare=CompareFunction.LESS))
    if traits.modes is not None and not (
            traits.kind in ('shadow', 'background', 'face', 'panorama') or traits.pick or traits.weighted
            or state.gbuffering
            or state.moving or state.depth_only or state.sighting or state.scattering or state.back_facing):
        fixed = _moded_state(fixed, *traits.modes)
    return Description(entries, layouts, groups, color, depth_format, extra, constants, fixed)


class DevicePipelines:
    """The pipelines, bind groups and plans of one device, and the recording of draws with them."""

    #: Whether the draws of meshes with a plan are recorded together (:meth:`mesh_plan`); a device that records them in
    #: one call is faster for it.
    MESH_PLANS = True

    def __init__(self, host: DevicePass) -> None:
        self._host = host
        #: The pipelines made, by what they were made from.
        self.made: dict[Any, Pipeline] = {}
        #: The bind groups and run and mesh plans, and the frame each group was last asked for in.
        self.groups = GroupTable()
        self._asked: dict[tuple, int] = {}
        self._shadow_sampler: Optional[Sampler] = None

    def lit_program(self, device: Device, vertex: str, fragment: Optional[str] = None, tabled: bool = False,
                    traced: bool = False) -> SourceProgram:
        """The lit surface's program with the entry points named, in the variant this pass's device takes for draws that
        are ``tabled`` and trace shadows (``traced``).
        """
        return slang.module_program(device, LIT_MODULE, vertex=vertex, fragment=fragment,
                                    defines=lit_defines(self._host.layers_bound, self._host.depth_loads, traced,
                                                        tabled))

    def pipeline(self, device: Device, draw: Draw, state: PassState) -> Pipeline:
        """The pipeline that draws ``draw`` in a pass of ``state``, made the first time one like it is asked for."""
        traits = DrawTraits.of(draw)
        key = (traits, state)
        found = self.made.get(key)
        if found is None:
            of = describe(traits, state)
            layers = self._host.layers_bound
            found = self.made[key] = device.create_pipeline(pipelines.description(
                of.fixed, program=self.lit_program(device, of.entries[0], of.entries[1], traits.tabled,
                                                   traced=state.traced),
                vertex_layouts=of.layouts, bind_groups=tuple(lit_groups(group, layers) for group in of.groups),
                color_format=of.color,
                depth_format=of.depth_format, extra_color_formats=of.extra, constants=of.constants))
        return found

    def group_for(self, device: Device, pipeline: Pipeline, index: int,
                  key: tuple, entries: Callable[[], list[Any]]) -> BindGroup:
        """The bind group of ``key``: the one made for an earlier draw of this frame or a recent one where there is one.

        ``entries`` makes the bindings, and is called only where the group is made.
        """
        group = self.groups.get(key)
        if group is None:
            group = self.groups[key] = device.create_bind_group(pipeline, index, entries())
        self._asked[key] = self._host.frame_number
        return group

    def let_go(self, frame: int) -> None:
        """Forget the bind groups and plans nothing has asked for in :data:`GROUP_FRAMES` frames before ``frame``, so a
        texture that has been replaced is not held by one.
        """
        self.groups.let_go(self._asked, frame - GROUP_FRAMES)

    def encode(self, device: Device, encoder: RenderPassEncoder, draws: list[Draw],
               frame_index: int, reads: PassReads, state: PassState, backwards: bool = False) -> None:
        """Record ``draws`` into ``encoder``, a pass of ``state`` that reads ``reads``: frame block ``frame_index``,
        each draw's own object block.

        ``backwards`` makes the parts of each multi-draw in the reverse of their order, as ``draws`` are given
        reversed, so that the surfaces at one depth are met in reverse.
        """
        if not draws:
            return
        host = self._host
        of = host.draw_sources()
        if self._shadow_sampler is None:
            self._shadow_sampler = device.create_sampler(filter='linear', wrap='clamp', compare='less-equal')
        current: Optional[Pipeline] = None
        bound: Optional[Mesh] = None    # the mesh the pass's vertex and index buffers hold
        verbs = PassDraws(encoder)
        common: dict[tuple, list[tuple[int, BindGroup, tuple[int, ...]]]] = {}
        # The runs of the static store are rows in the same way (``RenderPassEncoder.draw_run_rows``): a row of ``runs``
        # names its plan by its place in ``run_table``, and the groups it reads by theirs in ``run_lists``.
        runs: list[int] = []
        run_table: list[RunPlan] = []
        run_slots: dict[RunPlan, int] = {}
        run_lists: list[list[tuple[int, BindGroup, tuple[int, ...]]]] = []
        run_listed: dict[tuple, int] = {}
        # Draws of meshes that have a plan are recorded together as rows (see ``RenderPassEncoder.draw_mesh_rows``),
        # each with the groups its pipeline reads: ``lists`` are those, ``listed`` where each is, ``table`` the plans
        # the rows name and ``slots`` where each is.
        rows: list[int] = []
        table: list[MeshPlan] = []
        slots: dict[MeshPlan, int] = {}
        lists: list[list[tuple[int, BindGroup, tuple[int, ...]]]] = []
        listed: dict[tuple, int] = {}

        def record_runs() -> None:
            if runs:
                assert of.indirect is not None
                encoder.draw_run_rows(run_lists, run_table, np.array(runs, dtype=np.int64).reshape(-1, RUN_ROW_WIDTH),
                                      of.indirect)
                runs.clear()
                run_table.clear()
                run_slots.clear()
                run_lists.clear()
                run_listed.clear()

        def record_meshes() -> None:
            if rows:
                encoder.draw_mesh_rows(lists, table, np.array(rows, dtype=np.int64).reshape(-1, MESH_ROW_WIDTH))
                rows.clear()
                table.clear()
                slots.clear()
                lists.clear()
                listed.clear()

        meshing = self.MESH_PLANS and device.multi_draw and not state.sighting
        palette = None if of.skin is None else of.skin.buffer
        for draw in draws:
            if draw.run_key is not None and not state.sighting:
                # A run of the static store: its plan is made once, and each frame adds one record to the call that
                # makes them.
                if rows:
                    record_meshes()
                    current = bound = None
                plan = self.groups.plans.get((draw.run_key, state, draw.prepassed,
                                              None if draw.skin is None else palette))
                if plan is None:
                    plan = self.run_plan(device, of, draw, state)
                assert isinstance(plan, RunPlan)
                plan.used = of.frame
                # A tabled run reads the table's group as well as the shared ones.
                reads_key = ('runs', self.draw_kind(draw, state), draw.blended, draw.pick, draw.tabled)
                at = run_listed.get(reads_key)
                if at is None:
                    shared = common.get(reads_key)
                    if shared is None:
                        shared = common[reads_key] = self.shared_groups(device, of, plan.pipeline, draw, reads,
                                                                        frame_index, state)
                    at = run_listed[reads_key] = len(run_lists)
                    run_lists.append(shared)
                slot = run_slots.get(plan)
                if slot is None:
                    slot = run_slots[plan] = len(run_table)
                    run_table.append(plan)
                assert draw.parts is not None
                runs.extend((slot, at, draw.mapping_offset, draw.parts_back_at if backwards else draw.parts_at,
                             len(draw.parts)))
                continue
            if runs:
                record_runs()
                current = bound = None
            if draw.kind == 'shadow_set':
                assert isinstance(draw, CasterRun)
                record_meshes()
                self.encode_caster_run(device, of, encoder, draw, state, meshing, reads, frame_index)
                current = bound = None
                continue
            if meshing and draw.token is not None and draw.wire is None and draw.parts is None and draw.stream is None \
                    and (draw.resources is not None if draw.kind == 'mesh' else draw.kind == 'shadow'
                         and draw.resources is None):
                made = self.mesh_plan(device, of, draw, state, palette)
                if made is not None:
                    found = common.get(made.shared_key)
                    if found is None:
                        found = common[made.shared_key] = self.shared_groups(
                            device, of, made.pipeline, draw, reads, frame_index, state
                        )
                    at = listed.get(made.shared_key)
                    if at is None:
                        at = listed[made.shared_key] = len(lists)
                        lists.append(found)
                    made.used = of.frame
                    mesh = draw.mesh
                    slot = slots.get(made)
                    if slot is None:
                        slot = slots[made] = len(table)
                        table.append(made)
                    if made.mapped:
                        if draw.instanced:
                            rows.extend((slot, at, 1, draw.mapping_offset, 0, mesh.index_count, draw.instances,
                                         mesh.first_index, mesh.base_vertex,
                                         draw.first_instance))
                        else:
                            rows.extend((slot, at, 2, draw.offset, draw.mapping_offset, mesh.index_count,
                                         draw.instances, mesh.first_index,
                                         mesh.base_vertex, draw.first_instance))
                    elif draw.instanced:
                        rows.extend((slot, at, 0, 0, 0, mesh.index_count, draw.instances, mesh.first_index,
                                     mesh.base_vertex, draw.first_instance))
                    else:
                        rows.extend((slot, at, 1, draw.offset, 0, mesh.index_count, draw.instances, mesh.first_index,
                                     mesh.base_vertex,
                                     draw.first_instance))
                    continue
            if rows:
                record_meshes()
                current = bound = None
            if draw.kind == 'node':
                host.layer_nodes.record_node(draw.node, draw.node.record, encoder,
                                             host.layer_nodes.node_target(draw, state, reads))
                current = bound = None
                continue
            pipeline = self.pipeline(device, draw, state)
            kind = self.draw_kind(draw, state)
            if pipeline is not current:
                encoder.set_pipeline(pipeline)
                # What a pipeline's draws of one kind share is the same for the whole of the pass.
                found = common.get((pipeline, kind, draw.blended, draw.pick))
                if found is None:
                    found = common[(pipeline, kind, draw.blended, draw.pick)] = self.shared_groups(
                        device, of, pipeline, draw, reads, frame_index, state)
                for index, group, group_offsets in found:
                    encoder.set_bind_group(index, group, group_offsets)
                current = pipeline
                bound = None
            self.bind_object(device, of, encoder, pipeline, draw, kind)
            counted = None
            if state.sighting:
                counted = of.sights.begin_count(encoder, draw.reflecting)
            if draw.wire is not None:
                self.draw_wire(verbs, draw, state)
                continue
            if draw.mesh is not bound:
                for slot, buffer in self.vertex_buffers_of(draw):
                    encoder.set_vertex_buffer(slot, buffer)
                if draw.kind in ('mesh', 'shadow', 'background', 'face', 'panorama') and draw.stream is None:
                    assert draw.mesh.index_buffer is not None
                    encoder.set_index_buffer(draw.mesh.index_buffer)
                bound = draw.mesh
            if draw.kind == 'line' or draw.stream == 'line':
                verbs.draw_arrays(PrimitiveTopology.LINE_LIST, draw.mesh.vertex_count)
            elif draw.kind == 'point' or draw.stream == 'point':
                verbs.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 6, instances=draw.mesh.vertex_count)
            elif draw.parts is not None:
                assert of.indirect is not None
                encoder.draw_indexed_indirect_many(of.indirect, draw.parts_back_at if backwards else draw.parts_at,
                                                   len(draw.parts))
            else:
                verbs.draw_elements(PrimitiveTopology.TRIANGLE_LIST, draw.mesh.index_count, IndexFormat.UINT32,
                                    first_index=draw.mesh.first_index, base_vertex=draw.mesh.base_vertex,
                                    instances=draw.instances, first_instance=draw.first_instance)
            if counted is not None:
                of.sights.end_count(encoder, counted)
        record_runs()
        record_meshes()

    #: Whether the draws of meshes with a plan are recorded together (:meth:`mesh_plan`); a device that records them in
    #: one call is faster for it.
    def encode_caster_run(self, device: Device, of: DrawSources, encoder: RenderPassEncoder, run: CasterRun,
                          state: PassState, planned: bool,
                          reads: PassReads, frame_index: int) -> None:
        """Record the draws of ``run``, a shadow map's single casters: in one call where every template has a plan and
        the pass records meshes together (``planned``), else one at a time.
        """
        found = self.caster_set_plan(device, of, run.columns, state,
                                     None if of.skin is None else of.skin.buffer) if planned else None
        if found is None:
            self.encode(device, encoder, run.expanded(), frame_index, reads, state)
            return
        lists = [self.shared_groups(device, of, pipeline, draft, reads, frame_index, state)
                 for draft, pipeline in zip(found.drafts, found.pipelines, strict=True)]
        encoder.draw_mesh_set(lists, found.meshes, run.templates, run.offset, run.stride)

    def caster_set_plan(self, device: Device, of: DrawSources, columns: castercolumns.CasterColumns, state: PassState,
                        palette: Optional[Buffer]) -> Optional[CasterSetPlan]:
        """What the pass records the templates of ``columns`` with in ``state``, kept with the columns while the pass's
        bind groups are those it was made from; None where a template has no plan.
        """
        found = columns.resolved
        table = self.groups
        # A set no frame drew for GROUP_FRAMES frames has had its plans let go from the table, and is made again.
        if (found is None or found.table is not table or found.epoch != table.epoch or found.state != (state, palette)
                or (found.used >= 0 and of.frame - found.used > GROUP_FRAMES)):
            plans: list[MeshPlan] = []
            lists: dict[tuple, int] = {}
            drafts: list[Draw] = []
            pipelines: list[Pipeline] = []
            index = []
            for template in columns.templates:
                made = self.mesh_plan(device, of, template, state, palette)
                if made is None:
                    columns.resolved = None
                    return None
                at = lists.get(made.shared_key)
                if at is None:
                    at = lists[made.shared_key] = len(drafts)
                    drafts.append(template)
                    pipelines.append(made.pipeline)
                plans.append(made)
                index.append(at)
            args = np.asarray([(each.mesh.index_count, each.mesh.first_index, each.mesh.base_vertex)
                               for each in columns.templates], dtype=np.int32).reshape(-1, 3)
            found = columns.resolved = CasterSetPlan(MeshSet(tuple(plans), np.asarray(index, dtype=np.uint32), args),
                                                     drafts, pipelines, (state, palette), table)
        if found.used != of.frame:
            # The plans are kept with the bind groups for as long as a frame has drawn them.
            found.used = of.frame
            for each in found.meshes.plans:
                each.used = of.frame
        return cast(CasterSetPlan, found)

    def vertex_buffers_of(self, draw: Draw) -> list[tuple[int, Buffer]]:
        """The vertex buffers ``draw`` reads, with the slot of each: its vertices, its tangents and second coordinates,
        and its joints and weights.
        """
        found: list[tuple[int, Buffer]] = [(0, draw.mesh.vertices)]
        if draw.extras:
            found.append((1, draw.mesh.extras()))
        if draw.skin is not None:
            found.append((2 if draw.extras else 1, draw.mesh.skin_buffer()))
        return found

    def mesh_plan(self, device: Device, of: DrawSources, draw: Draw, state: PassState,
                  palette: Optional[Buffer]) -> Optional[MeshPlan]:
        """What a pass of ``state`` binds for ``draw``, made once for the static it is made from, the state and the
        ``palette`` of joints there is; None where the draw is bound by itself.

        The plans go with the bind groups, so a group made again makes them again.
        """
        key = ('mesh', draw.kind, draw.token, draw.front_face, draw.features, draw.clipped, draw.waved,
               draw.skin is not None, draw.prepassed, draw.pick,
               draw.instanced, draw.glass, draw.weighted, state, palette)
        found = self.groups.plans.get(key)
        if isinstance(found, MeshPlan):
            return found
        made = self.make_mesh_plan(device, of, draw, state, None if draw.skin is None
                                   else self._host.skin.skin_palette().buffer)
        if made is not None:
            self.groups.plans[key] = made
        return made

    def make_mesh_plan(self, device: Device, of: DrawSources, draw: Draw, state: PassState,
                       palette: Optional[Buffer]) -> Optional[MeshPlan]:
        """The plan of ``draw``: its pipeline, its group at index 1, its vertex and index buffers; None where its slots
        are not the first few.
        """
        buffers = self.vertex_buffers_of(draw)
        if [slot for slot, _buffer in buffers] != list(range(len(buffers))) or draw.mesh.index_buffer is None:
            return None
        pipeline = self.pipeline(device, draw, state)
        kind = self.draw_kind(draw, state)
        group = (
            self.object_group(device, of, pipeline, draw, kind, palette)
            if draw.resources is not None
            else self.bare_group(device, of, pipeline, draw, kind, palette)
        )
        assert group is not None
        made = MeshPlan(pipeline, group, tuple(buffer for _slot, buffer in buffers), draw.mesh.index_buffer,
                        mapped=draw.resources is not None)
        made.shared_key = (pipeline, kind, draw.blended, draw.pick)
        return made

    @staticmethod
    def draw_kind(draw: Draw, state: PassState) -> tuple:
        """What the bind groups of ``draw`` are keyed by besides what they show: the ``state`` of the pass and what of
        the draw makes its pipeline.

        Last is whether the draw reads the back faces of the glass where others read the scatter buffer
        (:func:`~OpenGLContext.passes.device.glassdraws.measures`).
        """
        return (draw.kind, draw.blended, draw.cull, draw.front_face, draw.extras, draw.instanced, draw.weighted,
                draw.pick, draw.wire, state.scattering, draw.skin is not None, draw.clipped and draw.kind == 'shadow',
                state.gbuffering,
                state.over_prepass and draw.prepassed, state.sighting,
                state.moving, draw.tabled, state.depth_only, state.writing_normals, state.primed * draw.prepassed,
                state.lit_gbuffer,
                state.back_facing, glassdraws.measures(draw))

    def run_plan(self, device: Device, of: DrawSources, draw: Draw, state: PassState) -> RunPlan:
        """The plan of the run ``draw`` in a pass of ``state``, made and kept with the bind groups."""
        pipeline = self.pipeline(device, draw, state)
        kind = self.draw_kind(draw, state)
        resources, mesh = draw.resources, draw.mesh
        assert resources is not None and of.instances is not None and mesh.index_buffer is not None
        table = of.instances
        palette = None if draw.skin is None else self._host.skin.skin_palette().buffer
        group = self.group_for(
            device,
            pipeline,
            1,
            ('instances', kind, resources, palette),
            lambda: self.map_bindings(of, resources, self.skin_bindings([BufferBinding(14, table)], palette)),
        )
        made = RunPlan(pipeline, group, mesh.vertices, mesh.extras() if draw.extras else None, mesh.index_buffer,
                       skin=None if draw.skin is None else mesh.skin_buffer())
        assert draw.run_key is not None
        # A palette that grew is another buffer, which a skinned run's plan is made again for.
        self.groups.plans[(draw.run_key, state, draw.prepassed, palette)] = made
        return made

    def shared_groups(self, device: Device, of: DrawSources, pipeline: Pipeline, draw: Draw, reads: PassReads,
                      frame_index: int, state: PassState) -> list[tuple[int, BindGroup, tuple[int, ...]]]:
        """The bind groups every draw of a pass reads under ``pipeline``: the frame, and for a lit draw the shadows, the
        environment and the rays.
        """
        kind = self.draw_kind(draw, state)
        host = self._host
        frames, shadows = of.frames, of.shadows
        assert frames is not None and shadows is not None
        found: list[tuple[int, BindGroup, tuple[int, ...]]] = [(0, self.group_for(
            device, pipeline, 0, ('frame', kind, of.motion.bound() if state.moving and of.motion else None),
            functools.partial(self.frame_bindings, of, state.moving)), (frame_index * of.frame_stride,))]
        if draw.kind == 'mesh' or draw.lit_stream:
            found.append((2, self.group_for(
                device, pipeline, 2, ('shadows', kind, reads.maps, reads.cubes),
                functools.partial(self.shadow_bindings, shadows, reads.maps, reads.cubes)),
                (reads.shadow_slot * of.shadow_stride,)))
            probe = reads.probe
            scatter = host.scatter_texture(device, draw, state, reads)
            found.append((3, self.group_for(
                device, pipeline, 3, ('environment', None if probe is None else probe.irradiance,
                                      None if probe is None else probe.prefilter,
                                      host.backdrop_texture(device, reads), host.projector_texture(device),
                                      scatter, host.atlas_texture(device, reads)),
                functools.partial(host.environment_bindings, device, scatter, reads)), ()))
            if state.traced:
                rays = of.rays
                assert rays is not None
                mask = reads.mask or host.textures.white(device)
                second = reads.second or host.textures.white(device)
                sampled = reads.sampled or host.textures.white(device)
                found.append((4, self.group_for(
                    device, pipeline, 4, ('rays', kind, rays.serial, mask, sampled, second),
                    functools.partial(rays.bindings, mask, sampled, second)), ()))
            if draw.tabled:
                assert of.map_table is not None
                found.append((5 if state.traced else 4, of.map_table.group(pipeline, 5 if state.traced else 4), ()))
        return found

    @staticmethod
    def draw_wire(verbs: PassDraws, draw: Draw, state: PassState) -> None:
        """Record a draw of the triangles' edges (``line``) or corners (``point``) of the mesh.

        The colour pass draws a triangle to each instance. The motion pass draws every triangle's vertices as one
        instance, which is the draw's place in the motion table (``first_instance``).
        """
        corners = 6 if draw.wire == 'line' else 3
        topology = PrimitiveTopology.LINE_LIST if draw.wire == 'line' else PrimitiveTopology.POINT_LIST
        triangles = draw.mesh.index_count // 3
        if state.moving:
            verbs.draw_arrays(topology, corners * triangles, first_instance=draw.first_instance)
        else:
            verbs.draw_arrays(topology, corners, instances=triangles)

    @staticmethod
    def frame_bindings(of: DrawSources, moving: bool = False) -> list[Any]:
        """The bindings of group 0: the frame block, and in the motion pass (``moving``) the buffers it reads
        (:class:`~OpenGLContext.passes.device.motionbuffers.MotionBuffers`).
        """
        assert of.frames is not None and of.light_store is not None
        bindings: list[Any] = [BufferBinding(0, of.frames, size=framescene.FRAME_BYTES), *of.light_store.bindings()]
        if moving:
            assert of.motion is not None
            bindings.extend(of.motion.bindings())
        return bindings

    def shadow_bindings(self, block: Buffer, maps: Texture, cubes: Texture) -> list[Any]:
        """The bindings of a lit draw's shadows: the ``Shadows`` block, the depth array, the comparison sampler and the
        cube array.
        """
        assert self._shadow_sampler is not None
        return [BufferBinding(0, block, size=shadowlayers.SHADOWS_BYTES), TextureBinding(1, maps),
                SamplerBinding(2, self._shadow_sampler),
                TextureBinding(3, cubes)]

    def bind_object(self, device: Device, of: DrawSources, encoder: RenderPassEncoder, pipeline: Pipeline,
                    draw: Draw, kind: tuple) -> None:
        """Bind group 1 for ``draw``: its object block, its maps and mapping, or the table of its instances."""
        resources = draw.resources
        palette = None if draw.skin is None else self._host.skin.skin_palette().buffer
        if resources is None:
            encoder.set_bind_group(1, self.bare_group(device, of, pipeline, draw, kind, palette),
                                   offsets=() if draw.instanced else (draw.offset,))
            return
        if draw.wire is not None:
            objects = of.objects
            assert objects is not None
            mesh = draw.mesh
            vertices, corners = mesh.line_buffers()
            encoder.set_bind_group(1, self.group_for(
                device, pipeline, 1, ('wire', kind, resources, mesh, palette),
                lambda: self.map_bindings(of, resources, self.skin_bindings([
                    BufferBinding(0, objects, size=framescene.OBJECT_BYTES),
                    BufferBinding(18, vertices), BufferBinding(19, corners)], palette,
                    wire_skin=None if palette is None else mesh.skin_buffer()))),
                offsets=(draw.offset, draw.mapping_offset))
            return
        group = self.object_group(device, of, pipeline, draw, kind, palette)
        assert group is not None
        encoder.set_bind_group(1, group, offsets=(draw.mapping_offset,) if draw.instanced
                               else (draw.offset, draw.mapping_offset))

    def object_group(self, device: Device, of: DrawSources, pipeline: Pipeline, draw: Draw, kind: tuple,
                     palette: Optional[Buffer]) -> Optional[BindGroup]:
        """The group at index 1 of a lit ``draw`` that has maps and is not a wireframe: its object block or the table of
        its instances, and its maps and mapping.

        Its dynamic offsets are the mapping block's alone for an instanced draw, and its object block's and the mapping
        block's for another.
        """
        resources = draw.resources
        if resources is None or draw.wire is not None:
            return None
        if draw.instanced:
            held = of.caster_views if draw.kind == 'shadow' else of.instances
            assert held is not None
            table: Buffer = held
            return self.group_for(
                device, pipeline, 1, ('instances', kind, resources, palette),
                lambda: self.map_bindings(of, resources, self.skin_bindings([BufferBinding(14, table)], palette)))
        objects = of.objects
        assert objects is not None
        return self.group_for(
            device, pipeline, 1, ('object', kind, resources, palette),
            lambda: self.map_bindings(of, resources, self.skin_bindings(
                [BufferBinding(0, objects, size=framescene.OBJECT_BYTES)], palette)))

    def bare_group(self, device: Device, of: DrawSources, pipeline: Pipeline, draw: Draw, kind: tuple,
                   palette: Optional[Buffer]) -> BindGroup:
        """The group at index 1 of a draw that has no maps (a shadow map's, a line's or a point's): its object block or
        the table of its instances.

        Its dynamic offset is its object block's, and an instanced draw has none.
        """
        if draw.instanced:
            held = of.caster_views if draw.kind == 'shadow' else of.instances
            assert held is not None
            table: Buffer = held
            return self.group_for(
                device, pipeline, 1, ('instances', kind, palette),
                lambda: self.skin_bindings([BufferBinding(15, table)], palette))
        objects = of.objects
        assert objects is not None
        states = (of.states if (draw.clipped or draw.waved) and draw.kind == 'shadow'
                  or draw.kind in ('line', 'point') and not draw.pick else None)
        return self.group_for(
            device, pipeline, 1, ('object', kind, palette, states),
            lambda: self.skin_bindings([BufferBinding(0, objects, size=framescene.OBJECT_BYTES)], palette, states))

    @staticmethod
    def skin_bindings(bindings: list[Any], palette: Optional[Buffer], states: Optional[Buffer] = None,
                      wire_skin: Optional[Buffer] = None) -> list[Any]:
        """``bindings`` with the joint palette beside them for a draw that is skinned, the table of states for a shadow
        caster that is clipped or is water, and the vertices' joints and weights for a skinned draw of lines or points.
        """
        found = list(bindings)
        if palette is not None:
            found.append(BufferBinding(30, palette))
        if states is not None:
            found.append(BufferBinding(31, states))
        if wire_skin is not None:
            found.append(BufferBinding(35, wire_skin))
        return found

    def map_bindings(self, of: DrawSources, resources: Resources, extra: list[Any]) -> list[Any]:
        """The bindings of a lit draw's maps: the mapping block, a texture and a sampler for each map, and ``extra``."""
        assert of.mappings is not None and of.states is not None and of.zones is not None and of.mirrors is not None
        count = len(framescene.MAP_CHANNELS)
        return [*extra, BufferBinding(1, of.mappings, size=framescene.MAPPING_BYTES),
                BufferBinding(31, of.states), BufferBinding(32, of.zones), BufferBinding(33, of.mirrors),
                *(TextureBinding(2 + index, texture) for index, texture in enumerate(resources.textures)),
                *(SamplerBinding(2 + count + index, sampler) for index, sampler in enumerate(resources.samplers)),
                TextureBinding(16, resources.extension[0]), SamplerBinding(17, resources.extension[1]),
                *self.layer_bindings(resources.layers)]

    def layer_bindings(self, layers: Layers) -> list[Any]:
        """The bindings of the texture layers; none where the device cannot bind them."""
        if not self._host.layers_bound:
            return []
        return [*(TextureBinding(20 + index, texture) for index, texture in enumerate(layers.textures)),
                *(SamplerBinding(20 + MAX_LAYERS + index, sampler) for index, sampler in enumerate(layers.samplers)),
                TextureBinding(28, layers.cube), TextureBinding(29, layers.volume)]
