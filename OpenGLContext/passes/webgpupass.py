"""The raster pass of an ``api='webgpu'`` or ``api='vulkan'`` context.

:class:`WebGPUPass` draws a context's scenegraph through its window system's :class:`~OpenGLContext.render.device.Device`.  It
takes everything it can from the GL pass's own Python so a scene means the same
here: the camera is the context's view platform, the lights are recorded by
:func:`~OpenGLContext.passes.shaderpass.configure_light_from_node`, a material's
factors are :func:`~OpenGLContext.passes.pbrpass._material_factors`, and the
display settings are :func:`~OpenGLContext.passes.tonemapping.display`.

What it draws: the triangles of every shape whose geometry answers
``meshArrays()``, lit by the engine's directional, point and spot lights and the
headlight over a flat ambient fill, with metallic/roughness materials, their base
colour, metallic-roughness, normal, occlusion, emissive and light maps (each
through its coordinate set and texture transform, with the texture's filters and
mip levels), vertex colours, exposure and the tone curve.
Opaque shapes are drawn in scene order and blended ones after them, back to
front.

The environment is the analytic sky or, with ``ibl`` of ``full``, a prefiltered probe of the
scene's image-based light, a panorama, a face set or the studio (:mod:`~OpenGLContext.passes.webgpuibl`).

Transmissive materials (``transmission`` and the volume's thickness, attenuation and dispersion)
refract a copy of the opaque picture, as the GL pass's ``transmission`` mode ``full`` does, through a thickness
measured against the back faces of the glass where that is less than the declared one, or blend in ``blend``
(:mod:`~OpenGLContext.passes.webgpuglass`).

Transparent surfaces are drawn as the GL pass draws them: order-independently where the definition's
``orderIndependentTransparency`` is on (:mod:`~OpenGLContext.passes.webgpuoit`), else blended back to front.

A frame that has pointer events draws the pickable surfaces once more into an id and a depth target and
resolves the events from them (:mod:`~OpenGLContext.passes.webgpupick`).

The glTF material extensions (clearcoat, sheen, specular, iridescence, anisotropy, diffuse transmission,
retroreflection and the maps of each) are read from the end of the draw's ``Mapping`` block and one array texture
(:mod:`~OpenGLContext.passes.webgpumaterial`).

A scene read from a document is lit by X3D's rules: a Material by the Phong equation, with the ``shading``
choices (``flat``, ``gouraud``, ``phong``, and ``point`` and ``wireframe`` as the triangles' corners and edges),
light scope, a back material and ``FillProperties`` (``docs/renderapi.rst``, ``webgpu-document-lighting``).

X3D's ``MultiTexture``, cube map and 3D texture layers and the texture projectors are drawn as the GL pass draws them
(:mod:`~OpenGLContext.passes.webgpulayers`), and a ``SpecularGlossinessMaterial`` by the flag of its block.

A scene with a ``LayerSet`` or ``Viewport`` nodes, or a context with several views, is drawn as the parts of
:mod:`~OpenGLContext.passes.webgpuparts`: each part a rectangle drawn through a camera with its own lights, background and draws.

A ``GeneratedCubeMapTexture`` or ``RenderedTexture`` is drawn before the frame, as the plans of parts, from the shape that wears it
(:mod:`~OpenGLContext.passes.webgpugenerated`).

Materials with a ``VolumeScatterMaterialExtension`` have their light scattered beneath the surface, from a buffer their opaque draws fill
first (:mod:`~OpenGLContext.passes.webgpuscatter`).

What it does not draw: the pieces of ``docs/renderapi.rst#webgpu-gaps`` and the overlay UI.  A shape that needs one of these is drawn without it.
"""
from __future__ import annotations

import contextlib
import time
import math
import sys
from types import SimpleNamespace
import functools
import dataclasses
import itertools
import hashlib
import struct
import operator
import logging
import os
import collections
import weakref
from collections.abc import Callable, Hashable, Iterable, Iterator, Sequence
from typing import Any, NamedTuple, Optional, Union, cast

import numpy as np

from OpenGLContext import frustum, gcpacing, lighting, renderoptions
from OpenGLContext.passes import (
    clipscope, glowlights, levelchoice, lightscope, localfog, shading, shadowmath, shapestate, tonemapping, webgpuglass, webgpuibl, webgpulayers, webgpumaterial, webgpuoit, webgpupick,
    shadowcascades, webgpucrowd, webgpurays, webgpurayfigures, webgpurayshadows, webgpurayreflections, webgpurayocclusion, webgpugenerated, webgpunodes, webgpuparts, webgpuscatter, webgpuscene, webgpushadow, webgpuskin, webgpustate, webgpuzones, webgpumirrors, webgputemporal, webgpugbuffer, webgpumotion, webgpuambientocclusion, webgpureflections, webgpuscreenapply, webgpugi, webgpuraygi, webgpuframehistory, webgpulights, webgpulightbin, webgpulightstore, webgpuemitters, webgpuweather, webgpucasters)
from OpenGLContext.passes import webgpuquality
from OpenGLContext.passes import _flat
from OpenGLContext.passes import zonelayers
from OpenGLContext.passes import webgpufog
from OpenGLContext.passes import webgpugridlight
from OpenGLContext.passes import firstload
from OpenGLContext.passes import bloomkernel
from OpenGLContext.scenegraph.movietexture import MovieTexture
from OpenGLContext.scenegraph.skinstate import SKIN_STATE
from OpenGLContext.scenegraph.zone import ENVIRONMENT
from OpenGLContext.backends.webgpu import pipelines
from OpenGLContext.backends.common.passdraws import PassDraws
from OpenGLContext.backends.webgpu.targets import begin_pass
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, BlendState, Buffer, BufferBinding, BufferUsage, CompareFunction, CullMode,
    DepthState, Device, DeviceUnavailable, Frame, FrontFace, GpuTimer, IndexFormat, MESH_ROW_WIDTH, MeshPlan, MeshSet, OcclusionQueries, Pipeline, PrimitiveTopology, RUN_ROW_WIDTH, RunPlan,
    RenderPassEncoder, Sampler, SamplerBinding, ShaderStages, SourceProgram, Texture, TextureBinding, TextureFormat, TextureUsage,
    VertexLayout,
)
from OpenGLContext.render import slang
from OpenGLContext.render.framelist import FrameList
from OpenGLContext.render.state import PipelineState
from OpenGLContext.passes import webgpuparticles, webgputext
from OpenGLContext.passes import fogvolume, quality
from OpenGLContext.passes import (priming, temporalaa, webgpumaptable, webgpumeshpool, webgpuprepare, webgpuprobecapture, webgpuprobegrid, webgpustore,
                                  webgpuwatch, webgpuwater)
from OpenGLContext.scenegraph.particleswarm import swarms_of
from OpenGLContext.passes.renderstats import RenderStats
from OpenGLContext.passes.webgpupassstate import PassReads, PassState
from OpenGLContext.scenegraph import billboard, drawproperties, instancedgl, rayproxy, rendermodes, texturemapping
from OpenGLContext.scenegraph.texturelayers import COORD_SET, COORD_VOLUME, KIND_2D, KIND_3D, KIND_CUBE, MAX_LAYERS, texture_layers
from OpenGLContext.scenegraph.textureprojector import projector_matrix
from OpenGLContext.scenegraph.physicalmaterial import two_sided
from OpenGLContext.scenegraph.lightmap import lightmap_strength
from OpenGLContext.scenegraph.meshdata import geometry_arrays
from OpenGLContext.scenegraph.pbrmesh import LINE_LOOP, LINE_STRIP, LINES, POINTS, PBRMesh
from vrml.vrml97 import nodetypes
from vrml.x3d import binding
from vrml.x3d import nodes as x3dnodes
from vrml.x3d.scene import X3DScene

log = logging.getLogger(__name__)

__all__ = ['WebGPUPass']

#: The Slang module of the lit surface, which also draws the backgrounds, lines, points, shadow casters, picks, G-buffer and motion.
LIT_MODULE = 'pbr_lit'


def lit_defines(layers: bool = True, blockers: bool = True, rays: bool = False, tabled: bool = False) -> dict[str, int]:
    """The definitions of the variant of :data:`LIT_MODULE` for a choice of ``layers``, ``blockers``, ``rays`` and ``tabled``.

    With ``layers`` false the module has no texture layer bindings and a chain reads white, for a device whose stages
    bind fewer than :data:`LIT_TEXTURES` textures (:func:`layers_fit`).  With ``blockers`` false a soft spot shadow
    filters over a fixed radius where the module would search the shadow map for the blockers, for a device that cannot
    read a depth texture texel by texel.  With ``rays`` its lights' shadows are traced
    (:mod:`~OpenGLContext.passes.webgpurayshadows`), which Vulkan alone has.  With ``tabled`` the maps are read from a table of
    textures (:mod:`~OpenGLContext.passes.webgpumaptable`), which Vulkan alone binds.
    """
    return {'LAYERS': int(layers), 'BLOCKERS': int(blockers), 'RAY_SHADOWS': int(rays), 'TABLE': int(tabled)}


#: The sampled textures the lit pipelines bind to the fragment stage: 13 in the object group, the shadow maps' 2 and the environment's 7.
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


#: The frame's bind group: the view's ``Frame`` block, the lights of the frame and the tile lists of the views that have them.
FRAME_GROUP = (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),
               BindingLayout(4, BindingKind.STORAGE, ShaderStages.FRAGMENT), BindingLayout(5, BindingKind.STORAGE, ShaderStages.FRAGMENT))
#: The motion pass's frame group: the frame block, the table of the matrices of the draws that moved, the joint palette of the frame before
#: and the model-view each instance of an instanced draw had.
MOTION_FRAME_GROUP = (*FRAME_GROUP, *webgpumotion.FRAME_BINDINGS)
#: A draw of lines, points, a background or a shadow caster reads its object block alone.
PLAIN_GROUP = (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),)
#: A lit surface: the object block, the coordinate mapping, a texture and sampler for each of
#: :data:`~OpenGLContext.passes.webgpuscene.MAP_CHANNELS`, and the array of extension maps with its sampler.
#: The textures are 13 of the stage's, with the shadow maps' two and the environment's five beside them; the device asks
#: for more than the 16 WebGPU guarantees (:data:`~OpenGLContext.renderapi.webgpu.device.STAGE_TEXTURES`).
OBJECT_GROUP = (
    BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),
    BindingLayout(1, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),
    *(BindingLayout(2 + index, BindingKind.TEXTURE, ShaderStages.FRAGMENT) for index in range(len(webgpuscene.MAP_CHANNELS))),
    *(BindingLayout(2 + len(webgpuscene.MAP_CHANNELS) + index, BindingKind.SAMPLER, ShaderStages.FRAGMENT)
      for index in range(len(webgpuscene.MAP_CHANNELS))),
    BindingLayout(16, BindingKind.TEXTURE_ARRAY, ShaderStages.FRAGMENT),
    BindingLayout(17, BindingKind.SAMPLER, ShaderStages.FRAGMENT),
    # The texture layers: a 2D texture and a sampler for each place in the chain, a cube map and a 3D texture.
    *(BindingLayout(20 + index, BindingKind.TEXTURE, ShaderStages.FRAGMENT) for index in range(MAX_LAYERS)),
    *(BindingLayout(20 + MAX_LAYERS + index, BindingKind.SAMPLER, ShaderStages.FRAGMENT) for index in range(MAX_LAYERS)),
    BindingLayout(28, BindingKind.TEXTURE_CUBE_ARRAY, ShaderStages.FRAGMENT),
    BindingLayout(29, BindingKind.TEXTURE_3D, ShaderStages.FRAGMENT),
    # The table of states: a draw's LocalFog, ClipPlanes, baked light and wave (webgpustate.py), which water's vertex stage reads too.
    BindingLayout(31, BindingKind.STORAGE, ShaderStages.GRAPHICS),
    # The table of zone states: the environment layers of the zones that reach a draw (webgpuzones.py).
    BindingLayout(32, BindingKind.STORAGE, ShaderStages.FRAGMENT),
    # The table of mirror states: the reflection a mirror draw reads (webgpumirrors.py).
    BindingLayout(33, BindingKind.STORAGE, ShaderStages.FRAGMENT),
)


#: A lit surface drawn as lines or points reads its mesh as storage: the vertices and the corner indices.
WIRE_GROUP = (*OBJECT_GROUP, BindingLayout(18, BindingKind.STORAGE, ShaderStages.VERTEX), BindingLayout(19, BindingKind.STORAGE, ShaderStages.VERTEX))
#: A skinned mesh drawn as lines or points also reads each vertex's joints and weights, and the joint palette.
SKINNED_WIRE_GROUP = (*WIRE_GROUP, BindingLayout(30, BindingKind.STORAGE, ShaderStages.VERTEX), BindingLayout(35, BindingKind.STORAGE, ShaderStages.VERTEX))

#: A skinned lit surface also reads the joint palette, which is binding 30 of the group (``joint_palette`` in the shader).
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
#: (:data:`~OpenGLContext.passes.webgpumaptable.TABLE_GROUP`) is the pipeline's last.
TABLED_OBJECT_GROUP = tuple(each for each in INSTANCED_OBJECT_GROUP if each.index not in range(2, 2 + len(webgpuscene.MAP_CHANNELS)))
#: A skinned shape of placements also reads the joint palette.
SKINNED_INSTANCED_OBJECT_GROUP = (*INSTANCED_OBJECT_GROUP, BindingLayout(30, BindingKind.STORAGE, ShaderStages.VERTEX))
#: So does a run of the static store's skinned figures whose maps are the table's.
SKINNED_TABLED_OBJECT_GROUP = (*TABLED_OBJECT_GROUP, BindingLayout(30, BindingKind.STORAGE, ShaderStages.VERTEX))
#: A shadow caster drawn instanced reads the matrix of each instance from a table.
SHADOW_INSTANCED_GROUP = (BindingLayout(15, BindingKind.STORAGE, ShaderStages.VERTEX),)
SKINNED_SHADOW_INSTANCED_GROUP = (*SHADOW_INSTANCED_GROUP, BindingLayout(30, BindingKind.STORAGE, ShaderStages.VERTEX))


#: What a lit draw reads beside its shadows: the probe of :data:`~OpenGLContext.passes.webgpuibl.ENVIRONMENT_GROUP`
#: the backdrop a transmissive draw refracts, and the light-probe grid (:mod:`~OpenGLContext.passes.webgpuprobegrid`).
ENVIRONMENT_GROUP = (*webgpuibl.ENVIRONMENT_GROUP, BindingLayout(4, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
                     BindingLayout(5, BindingKind.TEXTURE_ARRAY, ShaderStages.FRAGMENT),
                     BindingLayout(6, BindingKind.TEXTURE_UNFILTERABLE, ShaderStages.FRAGMENT), BindingLayout(7, BindingKind.UNIFORM, ShaderStages.FRAGMENT),
                     BindingLayout(8, BindingKind.TEXTURE, ShaderStages.FRAGMENT), *webgpuprobegrid.layouts())

SHADOW_GROUP = (
    BindingLayout(0, BindingKind.UNIFORM, ShaderStages.FRAGMENT, dynamic=True),
    BindingLayout(1, BindingKind.DEPTH_TEXTURE_ARRAY, ShaderStages.FRAGMENT),
    BindingLayout(2, BindingKind.COMPARISON_SAMPLER, ShaderStages.FRAGMENT),
    BindingLayout(3, BindingKind.DEPTH_CUBE_ARRAY, ShaderStages.FRAGMENT),
)

#: What a shadow map's depth pass adds to a fragment's depth: GL's polygon offset.
SHADOW_FORMAT = TextureFormat.DEPTH32_FLOAT
SHADOW_DEPTH_BIAS = DepthState(True, CompareFunction.LESS, shadowmath.SHADOW_POLYGON_OFFSET_UNITS, shadowmath.SHADOW_POLYGON_OFFSET_FACTOR)


#: The linear HDR format the scene is drawn in while bloom is on, and the bloom chain's.
HDR_FORMAT = TextureFormat.RGBA16_FLOAT

POST_UNIFORM_GROUP = (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.FRAGMENT, dynamic=True),)
POST_IMAGE_GROUP = (
    BindingLayout(0, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
    BindingLayout(1, BindingKind.SAMPLER, ShaderStages.FRAGMENT),
    BindingLayout(2, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
)
#: Bytes of one post-process block: settings, direction and bounds, four floats each, and the blur's rows of taps.
POST_BYTES = 48 + 16 * bloomkernel.MAX_ROWS


def post_block(settings: Sequence[float], direction: Sequence[float], bounds: Sequence[float],
               taps: Optional[np.ndarray] = None) -> np.ndarray:
    """The floats of one post-process block (``Post`` of ``bloom.slang``): its settings, direction and bounds, and the blur's rows of taps."""
    reads = np.zeros((bloomkernel.MAX_ROWS, 4), dtype=np.float32) if taps is None else taps
    return np.concatenate([np.array([settings, direction, bounds], dtype=np.float32), reads])


class _Bloom:
    """The scene's HDR target and the two half-size targets the glow is blurred between.

    The scene target is made where the frame is drawn into it; a frame drawn into the temporal resolve's target has none.
    """

    def __init__(self, device: Device, width: int, height: int, with_scene: bool = True) -> None:
        usage = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC
        self.size = (width, height)
        self.half = (max(1, width // 2), max(1, height // 2))
        self.scene = device.create_texture(width, height, HDR_FORMAT, usage) if with_scene else None
        self.ping = (device.create_texture(*self.half, HDR_FORMAT, usage), device.create_texture(*self.half, HDR_FORMAT, usage))
        #: Whether a compute shader writes the bright pass, as the temporal resolve does on a SPIR-V device.
        self.storage = webgputemporal.computes(device)
        #: The target of the bright pass, which the blur reads first: a texture with storage usage where the resolve writes it, ``ping[0]`` where a draw does.
        self.bright = device.create_texture(*self.half, HDR_FORMAT, usage | TextureUsage.STORAGE) if self.storage else self.ping[0]
        #: The half-size target the last composite read the glow from, None before one has.
        self.glow: Optional[Texture] = None


def picture_texture(device: Device, pictures: Sequence[np.ndarray], mips: bool, layers: int = 0, cube: bool = False,
                    counted: Optional[webgpurays.AlphaCounts] = None) -> Texture:
    """A device texture holding ``pictures``, one a layer and all of one size, with every mip level where ``mips``.

    The levels are made as :func:`~OpenGLContext.passes.webgpunodes.write_pictures` makes them.  ``counted`` is the
    alpha of the first picture where it was counted ahead (:func:`~OpenGLContext.passes.webgpurays.count_alpha`).
    """
    height, width = pictures[0].shape[:2]
    levels = max(width, height).bit_length() if mips else 1
    made = device.create_texture(width, height, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST,
                                 layers=layers, cube=cube, mip_levels=levels)
    webgpunodes.write_pictures(device, made, pictures, levels)
    if not layers and not cube:
        webgpurays.note_alpha(made, pictures[0], counted)
    return made


def color_format_of(texture: Texture) -> TextureFormat:
    """The format of a colour target."""
    return texture.format


def texel_bounds(size: tuple[int, int]) -> tuple[float, float, float, float]:
    """The texture coordinates of the first and last texel centres of a texture ``size`` pixels square-on."""
    return (0.5 / size[0], 0.5 / size[1], 1.0 - 0.5 / size[0], 1.0 - 0.5 / size[1])


def placed_at(matrix: Any, origin: Any) -> np.ndarray:
    """``matrix`` for a shape whose vertices are relative to ``origin``: the translation to it, then ``matrix``, in double precision."""
    move = np.identity(4)
    move[3, :3] = origin
    return move @ np.asarray(matrix, dtype=np.float64)


class _Mesh:
    """A geometry's vertices on the device, with the arrays they were made from."""

    #: Where the mesh is on a shared page (:mod:`~OpenGLContext.passes.webgpumeshpool`), None for a mesh with buffers of its own.
    pooled: Optional[webgpumeshpool.Range] = None
    #: What is added to each index of a draw, and the first index drawn: the mesh's place on its page.
    base_vertex = first_index = 0
    #: The numbers of the meshes made, one each: a shadow map's draw names its mesh by it, which holds no reference to the mesh.
    _TOKENS = itertools.count(1)
    #: The ``deform_version`` of a mesh whose vertices are written in place, as of the upload; None for a mesh that does not deform.
    written: Optional[int] = None
    #: The vertices as a ray hit reads them, made ahead of the frame, which the ray scene takes once.
    hit_rows: Optional[np.ndarray] = None
    #: Whether the vertices are the points or the line segments of a ``PBRMesh``, drawn from the buffers as they come and shaded as triangles are.
    shaded_stream = False

    def __init__(self, device: Device, arrays: Any, packed: Optional[tuple] = None, skin: Optional[bytes] = None,
                 fog: Optional[np.ndarray] = None, estimate: bool = True, pooled: Optional[webgpumeshpool.Range] = None) -> None:
        self.arrays = arrays
        self.token = next(_Mesh._TOKENS)
        #: Whether a mesh with no tangents is given estimated ones, as GL's procedural meshes are; a ``PBRMesh`` is not.
        self.estimate = estimate
        #: A FogCoordinate's depth for each vertex, which is part of the second vertex buffer; None for a mesh with none.
        self.fog = fog
        #: The joints and weights of every vertex (``webgpuskin.skin_vertex_data``), the mesh's third vertex buffer; None for a mesh that is not posed.
        self.skin_data = skin
        self._skin_buffer: Optional[Buffer] = None
        data, self.vertex_count, self.indices = packed or webgpuscene.vertex_data(arrays)
        self.index_count = 0 if self.indices is None else len(self.indices)
        self._own: Optional[tuple[Buffer, Buffer]] = None
        if pooled is None:
            # The triangles are also read as storage by a draw of lines or points.
            self.vertices = device.create_buffer(BufferUsage.VERTEX | BufferUsage.STORAGE, data=data)
            self.index_buffer = (None if self.indices is None else device.create_buffer(
                BufferUsage.INDEX | BufferUsage.STORAGE, data=self.indices))
        else:
            self.pooled, self.base_vertex, self.first_index = pooled, pooled.base_vertex, pooled.first_index
            self.vertices, self.index_buffer = pooled.page.vertices, pooled.page.indices
        self._device = device
        self._extras: Optional[Buffer] = None
        #: The second buffer's bytes where they were made ready, until the buffer is made of them.
        self._extras_data: Optional[bytes] = None
        self._corners: Optional[np.ndarray] = None
        self._sphere: Optional[tuple[float, float, float, float]] = None
        self._box: Optional[tuple[float, float, float, float, float, float]] = None
        self._surface: Optional[np.ndarray] = None
        #: The positions of a mesh of lines, points or a background's quads, which has no arrays to take them from:
        #: the first three floats of each vertex of the packed data.
        self._positions = (None if arrays is not None or packed is None
                           else np.frombuffer(packed[0], dtype=np.float32).reshape(self.vertex_count, -1)[:, :3])

    def sphere(self, volume: Any = None) -> tuple[float, float, float, float]:
        """The centre and radius of a sphere that holds the mesh's vertices; a radius too large to leave the mesh out of any view where it has none to measure.

        ``volume`` is a bounding volume of the mesh's geometry where one is kept (the loader makes it), which is read in place of the vertices.
        """
        found = self._sphere
        if found is None and volume is not None:
            try:
                corners = np.asarray(volume.getPoints(), dtype=np.float64).reshape(-1, 4)[:, :3]
            except (AttributeError, ValueError):
                corners = None
            if corners is not None and len(corners):
                low, high = corners.min(axis=0), corners.max(axis=0)
                centre = (low + high) / 2.0
                radius = float(np.linalg.norm(high - low) / 2.0)
                if np.isfinite(centre).all() and np.isfinite(radius):
                    found = self._sphere = (float(centre[0]), float(centre[1]), float(centre[2]), radius)
                    self._box = _box_of(centre, (high - low) / 2.0)
        if found is None:
            positions = None if self.arrays is None else self.arrays.attributes.get('POSITION')
            found = (0.0, 0.0, 0.0, 1e30)
            if positions is not None and len(positions):
                points = np.asarray(positions, dtype=np.float64).reshape(-1, 3)
                low, high = points.min(axis=0), points.max(axis=0)
                centre = (low + high) / 2.0
                radius = float(np.linalg.norm(high - low) / 2.0)
                if np.isfinite(centre).all() and np.isfinite(radius):
                    found = (float(centre[0]), float(centre[1]), float(centre[2]), radius)
                    self._box = _box_of(centre, (high - low) / 2.0)
            self._sphere = found
        return found

    def box(self, volume: Any = None) -> tuple[float, float, float, float, float, float]:
        """The centre and then the half-extents of the box that holds the mesh's vertices, from the same bounds as :meth:`sphere`; zeros where there are none."""
        self.sphere(volume)
        return self._box or (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    def surface(self) -> np.ndarray:
        """The area of the mesh's triangles and the sum of their area vectors (:func:`~OpenGLContext.passes.webgpuemitters.surface_of`); zeros for a
        mesh with no triangles to read, which a glowing shape then lights as its box does."""
        if self._surface is None:
            positions = None if self.arrays is None else self.arrays.attributes.get('POSITION')
            self._surface = np.zeros(4) if positions is None else webgpuemitters.surface_of(positions, self.arrays.indices)
        return self._surface

    @classmethod
    def of(cls, device: Device, ready: 'webgpuprepare.Triangles') -> '_Mesh':
        """The mesh of a ``PBRMesh``'s triangles made ready before the frame."""
        made = cls(device, ready.arrays, ready.packed, estimate=False)
        made._extras_data, made._corners, made.hit_rows = ready.extras, ready.corners, ready.hit
        return made

    @classmethod
    def in_pool(cls, device: Device, pool: webgpumeshpool.DeviceMeshPool, arrays: Any,
                ready: 'Optional[webgpuprepare.Triangles]', skin: Optional[bytes] = None, estimate: bool = False) -> '_Mesh':
        """The mesh of a static ``PBRMesh``'s ``arrays``, or of a skinned mesh with the joints and weights ``skin``, on a page of ``pool``, or with
        buffers of its own where no page holds it."""
        packed = ready.packed if ready is not None else webgpuscene.vertex_data(arrays)
        extras = ready.extras if ready is not None else webgpuscene.vertex_extras(arrays, None, estimate)
        found = None if packed[2] is None else pool.add(packed[0], extras, packed[2], skin)
        made = cls(device, arrays, packed, skin=skin, estimate=estimate, pooled=found)
        if found is None:
            made._extras_data = extras
        else:
            made._extras = found.page.extras
            made._skin_buffer = found.page.skin
        if ready is not None:
            made._corners, made.hit_rows = ready.corners, ready.hit
        return made

    def line_buffers(self) -> tuple[Buffer, Buffer]:
        """The vertex and index buffers a draw of the triangles' edges or corners reads as storage, from their first."""
        if self.pooled is None:
            assert self.index_buffer is not None
            return self.vertices, self.index_buffer
        if self._own is None:
            data, _count, indices = webgpuscene.vertex_data(self.arrays)
            self._own = (self._device.create_buffer(BufferUsage.STORAGE, data=data),
                         self._device.create_buffer(BufferUsage.STORAGE, data=indices))
        return self._own

    def corners(self) -> Optional[np.ndarray]:
        """The eight corners of the box that holds the vertices, ``(8, 3)``; None for a mesh with neither arrays nor positions."""
        if self._corners is None:
            if self.arrays is not None:
                self._corners = webgpuscene.box_corners(self.arrays.attributes['POSITION'])
            elif self._positions is not None:
                self._corners = webgpuscene.box_corners(self._positions)
        return self._corners

    def extras(self) -> Buffer:
        """The tangents and second coordinate set, made when a draw first reads them."""
        if self._extras is None:
            data, self._extras_data = self._extras_data, None
            self._extras = self._device.create_buffer(
                BufferUsage.VERTEX, data=data or webgpuscene.vertex_extras(self.arrays, self.fog, self.estimate))
        return self._extras

    def skin_buffer(self) -> Buffer:
        """The joints and weights of every vertex, made when a draw first reads them."""
        if self._skin_buffer is None:
            self._skin_buffer = self._device.create_buffer(
                BufferUsage.VERTEX | BufferUsage.STORAGE, data=self.skin_data)
        return self._skin_buffer

    def matches(self, arrays: Any, fog: Optional[np.ndarray] = None, estimate: bool = True, skin: Optional[bytes] = None) -> bool:
        """Whether ``arrays``, the fog depths ``fog``, the joints and weights ``skin`` and the tangent rule are the ones this was made from: every attribute and every index."""
        if estimate != self.estimate or skin != self.skin_data:
            return False
        if self.fog is None or fog is None:
            if self.fog is not fog:
                return False
        elif not np.array_equal(self.fog, fog):
            return False
        held = self.arrays
        if held.attributes.keys() != arrays.attributes.keys():
            return False
        if any(not np.array_equal(held.attributes[k], arrays.attributes[k]) for k in held.attributes):
            return False
        if (held.indices is None) != (arrays.indices is None):
            return False
        return held.indices is None or bool(np.array_equal(held.indices, arrays.indices))


class _TextMode:
    """What a Text node's compile and layout ask of the render pass: the context and the font providers' mode."""

    shader_mode = True

    def __init__(self, context: Any) -> None:
        self.context = context


class _Map(NamedTuple):
    """One material map on the device: its texture and sampler, and the width of the picture it was made from (0 for a texture drawn by the device)."""

    texture: Texture
    sampler: Sampler
    width: int = 0


class _Layers(NamedTuple):
    """The textures of a draw's texture layers: a 2D texture and sampler for each place in the chain, a cube map and a 3D texture."""

    textures: tuple
    samplers: tuple
    cube: Texture
    volume: Texture


class _Resources:
    """The textures and samplers of a lit draw's maps, one object for a bind group to be cached by.

    One is made for each set of textures and samplers (:meth:`WebGPUPass.resources_for`), so two
    shapes that read the same ones share a bind group.
    """

    #: Whether the object is the shell of tabled draws: samplers, extension maps and layers, with no textures of its own
    #: because the table holds them (:class:`~OpenGLContext.passes.webgpumaptable.MapTable`).
    tabled = False

    def __init__(self, textures: tuple, samplers: tuple, extension: tuple, layers: _Layers) -> None:
        self.textures = textures
        self.samplers = samplers
        #: The array of extension maps and the sampler that reads it.
        self.extension = extension
        #: The textures of the draw's texture layers.
        self.layers = layers


class _Draw:
    """One shape ready to draw this frame."""

    #: Whether the draw is one of the surfaces a view's prepass drew, which the shadow mask is traced for.
    prepassed = False
    #: The shape of a mirror's surface, whose visibility the colour pass counts; None for any other draw.
    reflecting: Any = None
    #: For a run of the static store: what its draws share (its key and winding), which its :class:`RunPlan` is made for.
    run_key: Optional[tuple] = None
    #: Whether the draw is what a shape of the static store casts, which the ray scene takes from the store's entries.
    stored_caster = False
    #: The column of the static store's entry a stored caster is the draw of; -1 for any other draw.
    slot = -1
    #: The :attr:`_Static.token` of the static a draw of a shape is made from, or the token of the mesh a shadow map's draw draws, which its
    #: :class:`~OpenGLContext.render.device.MeshPlan` is kept by; None for a draw with neither.
    #: A token and not the static: a draw kept by a pass does not keep the shape's mesh alive.
    token: Optional[int] = None
    #: Whether the draw is of a shape that is in the shadow maps and out of the frame: it is a caster and nothing else.
    shadow_only = False
    #: Whether the draw's shape is in the ray scene (``Shape.visibleToRays``).
    rays = True
    #: Whether the draw is what a figure of the static store casts, which a frame whose figures are in the ray scene poses there (:func:`_traced_figure`).
    posed_rays = False
    #: Whether a ``RayProxy`` casts the draw's shadow where shadows are traced (``Shape.shadowByProxy``): the shape is then in no map of such a frame.
    proxied = False
    #: For a run of the static store: whether its shapes are alpha-masked, which keeps them out of a depth pass.
    cutout = False
    #: Whether the draw reads its maps from the table of textures (:class:`~OpenGLContext.passes.webgpumaptable.MapTable`).
    tabled = False

    @property
    def lit_stream(self) -> bool:
        """Whether the draw is a ``PBRMesh``'s lines or points shaded with their material: it binds what a mesh's draw binds."""
        return self.kind in ('line', 'point') and self.resources is not None

    #: For a run of pooled meshes drawn in one call: its indirect records, ``(n, 5)`` words, and where they and the
    #: same records last first are in the frame's indirect buffer.  None for a draw of one mesh.
    parts: Optional[np.ndarray] = None
    parts_at = parts_back_at = 0
    #: Whether the draw is glass, drawn after the opaque draws and over their picture, and whether a blended
    #: draw goes through the targets of order-independent transparency, as against blending in order.
    glass = False
    weighted = False
    #: Whether the draw samples the depth buffer, so that it is drawn in a pass that holds the depth read-only (a volume's ray march).
    reads_depth = False
    #: The (blending, depth state) of the appearance's BlendMode and DepthMode (``rendermodes.device_modes``), which the colour pass draws
    #: with; None for a draw of an appearance that has neither.
    modes: Any = None
    #: The path of the shape, set where the frame has pointer events; whether a pick can find it; and whether the
    #: draw is one into the pick target.
    path: Any = None
    pickable = True
    pick = False
    #: ``line`` or ``point`` where the draw is the triangles' edges or corners (the ``wireframe`` and ``point`` shadings).
    wire: Optional[str] = None
    #: ``line`` or ``point`` for a shadow draw of a line set's or point set's vertices.
    stream: Optional[str] = None
    #: Whether the material scatters light beneath its surface, so that the draw is one into the scatter buffer too.
    scatters = False
    #: The skinned geometry the draw poses by the joint palette, None for a draw of a mesh that is not skinned.
    skin: Any = None
    #: Whether ClipPlanes clip the draw, which a shadow map's draw of the shape then is too.
    clipped = False
    #: Whether a fragment of the draw may be discarded (an alpha mask, an unfilled fill or a clip plane), so that its depth is not its
    #: triangles' and a pass that wants its depth or its motion runs the fragment stage of the lit surface to find out.  A draw made from
    #: shapes whose materials say they discard nothing has it False.
    discards = True
    #: Whether the draw is of a mirror, which reads a reflection of the atlas.
    mirror = False
    #: Whether the draw is water, which its vertex stage moves by the wave of its state, a shadow map's draw of it as well.
    waved = False
    #: The geometry of a draw of water: its ``waveStyle`` and ``wave_time``, which the traced water of :mod:`~OpenGLContext.passes.webgpuwater` reads.
    wave: Any = None
    #: How far the wave moves a draw of water above and below its sheet (``webgpustate.wave_reach``), which a shadow map's culling box allows for.
    reach = 0.0
    #: What its fragment stage reads of the state it carries (``webgpustate.shader_features``), which its pipeline is compiled for.
    features = 0
    #: For a draw of a layer node (``kind`` ``node``): what records it, whether it is a shadow map's draw, and what records it into the pick pass.
    node: Any = None
    shadow_node = False
    pick_node: Any = None
    #: What stands for the path of a shape's draw from frame to frame, which the motion of its place is kept by (it holds neither the path nor the shape).
    motion_token: Optional[object] = None
    #: For an instanced draw: the shapes it stands for, which the motion pass finds the instances' motion by; None for a draw that has none to find.
    movers: Optional[webgpumotion.Movers] = None
    #: Whether an instanced draw stands for this shape's draw, which the motion pass then draws as part of the instanced draw.
    grouped = False
    #: For a run of the static store: whether its shapes moved lately, and where they are in the entries of the view, in the order of its records.
    dynamic = False
    members: Optional[np.ndarray] = None
    #: For a draw of the motion pass that draws an instanced draw again: that draw, whose records and first instance it shares, and the model-view
    #: each instance had a frame ago.
    source: Optional['_Draw'] = None
    before = b''

    def __init__(self, mesh: Optional[_Mesh], block: bytes, resources: Optional[_Resources],
                 cull: str, front_face: str, blended: bool, depth: float,
                 background: bool = False, kind: str = 'mesh', mapping: Optional[bytes] = None,
                 extras: bool = False) -> None:
        #: ``mesh``, ``background``, ``line`` or ``point``.
        self.kind = 'background' if background else kind
        self.background = background
        #: The triangles it draws; None for a line, point or text draw, which draw from the node.
        self.mesh: Any = mesh
        #: What the instancing module's groups name as their geometry.
        self.geometry: Any = mesh
        self.block = block
        #: The maps of a lit draw, and its ``Mapping`` block; None for a draw that has none.
        self.resources = resources
        self.mapping = mapping
        #: Whether the mesh's tangents and second coordinate set are bound beside its vertices.
        self.extras = extras
        self.cull = cull
        self.front_face = front_face
        self.blended = blended
        self.depth = depth
        #: Whether the shape is drawn into the shadow maps, and its world transform.
        self.caster = False
        #: False for a draw that is never a caster, text's quads, whatever its shape says.
        self.may_cast = True
        self.world: Optional[np.ndarray] = None
        #: The byte offsets of its object block and its mapping block, given as the frame is uploaded.
        self.offset = 0
        self.mapping_offset = 0
        #: What it was made from, for a draw of a shape: the material half of its block, its model-view,
        #: the placements of an InstancedShape, and the key shapes that draw alike share.
        self.tail = b''
        #: For lit points, what follows the matrices in the block a shadow map's or a pick's pass draws them with, which holds their size
        #: (:func:`~OpenGLContext.passes.webgpuscene.point_tail`); ``tail`` holds the material in its place.
        self.square_tail: Optional[bytes] = None
        self.model_view: Optional[np.ndarray] = None
        self.placements: Optional[np.ndarray] = None
        self.group_key: Any = None
        #: An instanced draw: ``instances`` records, the first of them at ``first_instance`` of the
        #: table the frame uploads, and the bytes of those records, which it has in place of a block.
        self.instanced = False
        self.instances = 1
        self.first_instance = 0
        self.instance_blocks = b''
        #: For the instanced draw of a crowd: the world matrix of each of its figures.
        self.ray_worlds: Optional[np.ndarray] = None

    def instancePlacements(self) -> Optional[np.ndarray]:
        """The placements the shape stands for, or None for a shape of one draw: what the instancing module counts by."""
        return self.placements

    def again(self) -> '_Draw':
        """A draw with every field of this one, for a pass that draws it again with a few of them changed.

        What ``copy.copy`` returns, at a tenth of its cost: a frame asks this of each run of the shapes that moved.
        """
        made = object.__new__(type(self))
        made.__dict__.update(self.__dict__)
        return made


class _PickBatch(NamedTuple):
    """The pointer events of one frame and the texels under them, which the GPU is still reading.

    The camera is the frame's, not the one a later frame has when the batch is delivered.
    """

    events: list[Any]
    read: webgpupick.PickRead
    points: list[tuple[int, int]]
    paths: list[Any]
    model_view: np.ndarray
    projection: np.ndarray
    viewport: tuple[int, int, int, int]
    #: For a frame of several parts, each part with its camera's model-view and projection, bottom first.
    parts: Sequence[tuple[webgpuparts.Part, np.ndarray, np.ndarray]] = ()


class _Found:
    """What :func:`viewpointbinding.publish_viewpoints` reads of a pass: its scene and the paths it found."""

    def __init__(self, scene: Any, paths: dict) -> None:
        self.scene = scene
        self.paths = paths


#: The seconds a frame spends making the statics of shapes it has not drawn before, once it has made :data:`STATIC_FREE` of them: the shapes of
#: a tile that arrives are drawn over the frames that follow, not in one.  The free ones are made while the frame has spent less than
#: :data:`STATIC_FREE_SECONDS`, so shapes that cost a frame milliseconds each are not made sixteen to a frame.
STATIC_SECONDS = 0.004
#: The passes of a new panorama's environment probe a frame submits where the frame already has a probe to light with: about 4 ms of
#: recording of the 85 or so a panorama takes.
PROBE_STEP_PASSES = 8
STATIC_FREE = 16
STATIC_FREE_SECONDS = 0.008
#: The seconds a frame spends on the statics of new shapes, after the first it makes, where it has other work for what arrived: it takes the
#: shapes made since the last such frame into the static store (:data:`HOLD_EVERY`), or the ray scene has meshes it has not taken in.
STATIC_BUSY_SECONDS = 0.0
#: The same for the frames before the pass has drawn all of the shapes it was first given, when no frame time is kept for what is already
#: on screen: a loading phase builds in slices of at least this many seconds, and holds what it has built in each frame.  Where the rest of a
#: frame takes longer than that, a slice is as long as the rest, up to :data:`LOADING_STRETCH` times this, so that a scene which takes long
#: to draw spends half of its load building (:class:`_LoadingPace`).
LOADING_SECONDS = 0.05
LOADING_STRETCH = 5
LOADING_FREE = 1
#: A shape new to a store that holds some is held on every this-many frames, so that what is made of the whole set (the shape walk, the ray
#: block, the shadow casters) is made again once for a tile's shapes and not for each one as its static is made.
HOLD_EVERY = 8
#: A shape whose static was made again :data:`RESTLESS_AFTER` times, each within :data:`RESTLESS_WITHIN` frames of the last, has a look that is being
#: animated (a scrolling texture, a pulsing colour).  It is drawn by itself until its static has been left alone for :data:`RESTLESS_FRAMES` frames,
#: since holding it anew makes the runs, the kept walks and what is made from them again each time.
RESTLESS_AFTER = 4
RESTLESS_WITHIN = 8
RESTLESS_FRAMES = 120
#: How many frames an ``InstancedShape`` and its placements stand still for before the static store holds them.
PLACED_STILL = 30


class _LoadingPace:
    """The seconds each frame of a loading phase builds for: as long as the rest of the frame before took, within
    :data:`LOADING_SECONDS` and :data:`LOADING_STRETCH` times that."""

    def __init__(self) -> None:
        self._began: Optional[float] = None
        self._built = 0.0

    def seconds(self, now: float) -> float:
        """The slice of a frame whose walk starts at ``now``, in the seconds of :func:`time.perf_counter`."""
        rest = 0.0 if self._began is None else now - self._began - self._built
        self._began, self._built = now, 0.0
        return max(LOADING_SECONDS, min(rest, LOADING_STRETCH * LOADING_SECONDS))

    def built(self, seconds: float) -> None:
        """Say how long the frame has spent building, which is not part of the rest of it."""
        self._built = seconds


def _budget_of_a_frame(frame: int, stored: int, rays_behind: bool) -> '_BuildBudget':
    """The budget of frame number ``frame`` after the loading phase, with ``stored`` shapes in the static store and ``rays_behind`` saying the
    ray scene left meshes of the last frame to be taken in."""
    if stored and (rays_behind or not frame % HOLD_EVERY):
        return _BuildBudget(STATIC_SECONDS, STATIC_FREE, busy=True)
    return _BuildBudget(STATIC_SECONDS, STATIC_FREE)


class _BuildBudget:
    """The time a frame may spend making statics: what is spent, and how many shapes were left for a later frame.

    Half of it is for the shapes that have a static to remake (a field of them was set) and half for the shapes that have none, so that a
    scene whose fields are set each frame does not spend all of it on the shapes it asks about first.
    """

    def __init__(self, seconds: float, free: int, busy: bool = False) -> None:
        self.seconds, self.free = seconds, free
        #: Whether new shapes have :data:`STATIC_BUSY_SECONDS` after the first.
        self.busy = busy
        self.built = [0, 0]
        self.spent = [0.0, 0.0]
        self.deferred = 0
        #: How many of the deferred shapes have no static at all, so are not in the frame.
        self.unbuilt = 0

    def another_view(self) -> '_BuildBudget':
        """The budget of another view of the same frame, a mirror's: what this one has spent is spent for both, and each counts the shapes
        it leaves."""
        other = _BuildBudget(self.seconds, self.free, self.busy)
        other.built, other.spent = self.built, self.spent
        return other

    def patience(self, remake: bool = False) -> Optional[float]:
        """The seconds the frame may wait for a shape's pictures and triangles: all it takes for the first static it makes of a kind, so that
        a frame makes progress, and what is left of its slice after."""
        part = 1 if remake else 0
        if self.built[part] < 1 or math.isinf(self.seconds):
            return None
        return max(0.0, self.seconds * (0.5 if remake else 1.0) - self.spent[part])

    def waited(self, seconds: float, remake: bool = False) -> None:
        """Count ``seconds`` spent waiting for a shape that was then left for a later frame."""
        self.spent[1 if remake else 0] += seconds
        self.deferred += 1
        if not remake:
            self.unbuilt += 1

    def allows(self, remake: bool = False) -> bool:
        """Whether another static may be made now, a new shape's or a remade one's; counts the shape left for a later frame where not.

        The first of each kind is always made, so that a frame makes progress; the free ones after it are made while the time spent is under
        :data:`STATIC_FREE_SECONDS`, and any more while it is under the budget.
        """
        part = 1 if remake else 0
        share = 0.5 if remake else 1.0
        built, spent = self.built[part], self.spent[part]
        if self.busy and not remake:
            within = spent < STATIC_BUSY_SECONDS
        else:
            within = (built < self.free * share and spent < STATIC_FREE_SECONDS * share) or spent < self.seconds * share
        if built < 1 or within:
            return True
        self.deferred += 1
        if not remake:
            self.unbuilt += 1
        return False

    def spend(self, seconds: float, remake: bool = False) -> None:
        part = 1 if remake else 0
        self.built[part] += 1
        self.spent[part] += seconds


class _FrameBuild:
    """What the views of one frame left to be made, counted together so that the frame is decided about once."""

    def __init__(self) -> None:
        self.shapes = False
        self.deferred = 0
        self.unbuilt = 0
        #: The seconds spent, which the budgets of a frame's views share.
        self.spent: Sequence[float] = ()

    def view(self, shaped: bool, budget: _BuildBudget) -> None:
        """Count a view, ``shaped`` where it walked any shape, that made statics within ``budget``."""
        self.shapes = self.shapes or shaped
        self.deferred += budget.deferred
        self.unbuilt += budget.unbuilt
        self.spent = budget.spent


def same_pairs(shapes: Sequence[Any], pairs: Sequence[Any], flat: tuple[Any, ...]) -> bool:
    """Whether ``shapes``, ``(shape, path)`` pairs as many as ``pairs``, name the same shapes at the same paths in the same order, by identity.

    ``flat`` is the shapes and paths of ``pairs`` end to end.  A walk that is kept gives its frames the same pair objects, which are compared
    without being opened; pairs made again are compared by what they hold.
    """
    return all(map(operator.is_, shapes, pairs)) or all(map(operator.is_, itertools.chain.from_iterable(shapes), flat))


class _Settled:
    """What a walk of a view's shapes found while nothing the store's shapes are drawn from changed.

    A later frame over the same shapes, with the same shapes hidden and drawn from the crowds' columns, in the same structure and with the count of
    changes where this left it, has the same entries: ``stored`` are the store's, ``known`` by shape, and ``rest`` the shapes the walk must still ask each frame.  What is not a field being
    set (a picture that arrives in a texture node, a morph target's weights, a source a cube map is read from) is looked at each frame in the
    statics of its entries that ``watching`` names, and every :attr:`REASK` frames the shapes are asked again whatever the frames showed.
    """

    def __init__(self, shapes: list, hidden: Any, changed: int, structure: tuple[int, int], stored: list, known: dict, rest: list,
                 worlds: list, bounded: bool, watching: Callable[[], Iterable[Any]], drawn: frozenset = frozenset(),
                 shared: frozenset = frozenset()) -> None:
        self.shapes, self.hidden, self.changed, self.structure = shapes, hidden, changed, structure
        #: The shapes of ``shapes`` at more than one path, which the store does not hold.
        self.shared = shared
        #: The shapes drawn from the crowds' columns, which the walk leaves out of ``stored`` and ``rest``.
        self.drawn = drawn
        #: The shapes and their paths, each pair's two end to end, which a frame's own are compared with by identity.
        self.flat = tuple(itertools.chain.from_iterable(shapes))
        self.stored, self.known, self.rest, self.worlds, self.bounded = stored, known, rest, worlds, bounded
        self.watching = watching
        #: How many frames this answered.
        self.age = 0
        #: What the entries of ``stored`` cast, made when first asked for.
        self.casters: Optional[list[Any]] = None
        #: What the frames over this walk ask of every entry, kept so that they ask once: the store's generation and the answer for each question
        #: (:meth:`token`), the entries of a kind (:meth:`among`, with the entries as a set) and their columns (:meth:`slots`).
        self._among: dict[str, tuple[int, list[Any]]] = {}
        self._tokens: dict[str, tuple[int, tuple[int, ...]]] = {}
        self._members: Optional[frozenset[Any]] = None
        self._waiting: Optional[list[Any]] = None
        self._slots: Optional[np.ndarray] = None

    def waiting(self) -> list[Any]:
        """The entries of the walk that ``watching`` names, found once: an entry that comes to be watched is one held anew, by a walk that is kept in place of this one.

        What the store holds of shapes the walk does not draw, a streamed tile's out of view, is not asked."""
        if self._waiting is None:
            members = self._members = frozenset(self.stored) if self._members is None else self._members
            self._waiting = [entry for entry in self.watching() if entry in members]
        return self._waiting

    def token(self, name: str, generation: int, wanted: Callable[[Any], Any]) -> tuple[int, ...]:
        """The identities of the entries ``wanted`` is true of, which stand for the set they are: asked of the entries once for each ``generation`` of the store, as the walk is kept."""
        held = self._tokens.get(name)
        if held is None or held[0] != generation:
            held = self._tokens[name] = (generation, tuple(itertools.compress(map(id, self.stored), map(wanted, self.stored))))  # noqa: OGC131 the entries are held by the walk
        return held[1]

    def among(self, name: str, generation: int, found: Callable[[], Iterable[Any]]) -> list[Any]:
        """The entries ``found()`` gives, the store's of the kind ``name``, that this walk holds, in its order: asked once for each
        ``generation`` of the store.  The list is the walk's, which a caller does not change."""
        held = self._among.get(name)
        if held is None or held[0] != generation:
            members = self._members
            if members is None:
                members = self._members = frozenset(self.stored)
            held = self._among[name] = (generation, [entry for entry in found() if entry in members])
        return held[1]

    def slots(self) -> np.ndarray:
        """The columns of the entries of the walk, in its order."""
        found = self._slots
        if found is None:
            found = self._slots = webgpustore.columns_of(self.stored)
        return found

    REASK = 600
    #: The share of a walk's shapes that may differ from this walk's for :meth:`patched` to answer, and how many more matrices than shapes it keeps.
    PATCHED = 0.25
    MATRICES = 2

    def holds(self, shapes: list, hidden: Any, changed: int, structure: tuple[int, int], drawn: frozenset = frozenset()) -> bool:
        """Whether the walk of ``shapes`` now is what this one walked, with ``drawn`` the shapes the crowds' columns drew."""
        if (changed != self.changed or structure != self.structure or len(shapes) != len(self.shapes) or hidden != self.hidden
                or not (drawn is self.drawn or drawn == self.drawn)
                or self.age >= self.REASK or not all(entry.current() for entry in self.waiting())):
            return False
        if same_pairs(shapes, self.shapes, self.flat):
            self.age += 1
            return True
        return False

    def patched(self, shapes: list, hidden: Any, changed: int, drawn: frozenset = frozenset()) -> Optional['_Patch']:
        """What the walk of ``shapes`` shares with this one where a few of its shapes differ (a LOD node changed its level), or None.

        The shapes this walk had that ``shapes`` has not, or has at another path, leave the entries; those ``shapes`` has that this walk had not are
        the ``walk`` the frame still asks.  Nothing is answered for a walk that differs in more than :attr:`PATCHED` of its shapes, one the store
        was made from something else for, or one that keeps more than :attr:`MATRICES` matrices a shape.
        """
        if (changed != self.changed or hidden != self.hidden or drawn != self.drawn or self.age >= self.REASK or len(self.worlds) > self.MATRICES * len(shapes) + 16
                or not all(entry.current() for entry in self.waiting())):
            return None
        arrived = _missing_from(shapes, self.shapes)
        left = _missing_from(self.shapes, shapes)
        if len(left) + len(arrived) > self.PATCHED * len(shapes):
            return None
        leaving = _paths_by_shape(left)
        known = dict(self.known)
        gone = set()
        for shape, paths in leaving.items():
            for path in paths if shape in self.shared else (None,):
                if (entry := known.pop(shape if path is None else (shape, id(path)), None)) is not None:  # noqa: OGC131 the walk holds the path
                    gone.add(entry)
        rest = [each for each in self.rest if each[0] not in leaving or not _is_in(each, leaving)]
        return _Patch(list(itertools.filterfalse(gone.__contains__, self.stored)), known, rest, list(self.worlds), arrived, self.bounded,
                      self.shared)


_SHAPE, _PATH = operator.itemgetter(0), operator.itemgetter(1)


def _shared_shapes(pairs: Sequence[tuple[Any, Any]]) -> frozenset:
    """The shapes ``pairs``, ``(shape, path)``, have at more than one path."""
    return frozenset(shape for shape, count in collections.Counter(map(_SHAPE, pairs)).items() if count > 1)


def _contents(pairs: Sequence[tuple[Any, Any]]) -> Iterator[tuple[int, int]]:
    """The identities of the shape and the path of each of ``pairs``."""
    return zip(map(id, map(_SHAPE, pairs)), map(id, map(_PATH, pairs)), strict=True)


def _missing_from(pairs: Sequence[tuple[Any, Any]], others: Sequence[tuple[Any, Any]]) -> list[tuple[Any, Any]]:
    """Those of ``pairs`` whose shape ``others`` have not got at that path, in their order; shapes and paths are compared by identity.

    A kept walk gives its frames the same pair objects, which are set aside without being opened; only a pair that is not among
    ``others`` is looked for by what it holds.
    """
    held = set(map(id, others))
    unlike = list(itertools.compress(pairs, map(operator.not_, map(held.__contains__, map(id, pairs)))))
    if not unlike:
        return unlike
    same = set(_contents(unlike)).intersection(_contents(others))
    return [each for each in unlike if (id(each[0]), id(each[1])) not in same]  # noqa: OGC131 pairs and others hold the objects


def _paths_by_shape(pairs: Iterable[tuple[Any, Any]]) -> dict[Any, list[Any]]:
    """The paths a walk's shapes are at, by shape: a shape used under several parents is at several."""
    found: dict[Any, list[Any]] = {}
    for shape, path in pairs:
        found.setdefault(shape, []).append(path)
    return found


def _is_in(pair: tuple[Any, Any], paths: dict[Any, list[Any]]) -> bool:
    """Whether the shape of ``pair`` is at its path in ``paths``."""
    return any(path is pair[1] for path in paths.get(pair[0], ()))


class _Patch(NamedTuple):
    """What a walk keeps of the one before it: the entries it still has, by shape and in a list, the shapes it must still ask each frame, the matrices
    held for the paths, the shapes to ask now, and whether every shape it kept has bounds."""

    stored: list
    known: dict
    rest: list
    worlds: list
    walk: list
    bounded: bool
    shared: frozenset


class _Static:
    """What a shape draws with that does not change from frame to frame, kept until a field it was made from does.

    ``kind`` is ``mesh``, ``line``, ``point``, ``text`` (drawn from the node each frame) or ``none``
    for a shape that draws nothing on WebGPU.  ``tail`` is the material half of the object block.
    """

    #: The numbers of the statics made, one each: a draw names its static by it, which holds no reference to the static.
    _TOKENS = itertools.count(1)

    def __init__(self, device: Device, kind: str) -> None:
        self.device = device
        self.kind = kind
        #: Whether the static store has held the shape as this: the walks kept from frame to frame then know its entry.
        self.held = False
        self.token = next(_Static._TOKENS)
        #: The points of the shape's bounding volume as the shadow plan reads them (``webgpushadow.entry_arrays``): None until asked, False where it offers none.
        self.caster_points: Any = None
        self.mesh: Optional[_Mesh] = None
        self.tail = b''
        #: As :attr:`_Draw.square_tail`.
        self.square_tail: Optional[bytes] = None
        self.resources: Optional[_Resources] = None
        #: Where a run of the static store reads its maps from the table: the resources it binds in place of ``resources``, and the
        #: static's row of the table, which ``tail`` names.  None for a static that is not tabled.
        self.shell: Optional[_Resources] = None
        self.mapping: Optional[bytes] = None
        self.extras = False
        #: What two shapes share when one instanced draw can draw them both, or None for a shape that draws alone.
        self.group_key: Any = None
        self.cull = 'none'
        self.front_face = 'ccw'
        self.blended = False
        #: As :attr:`_Draw.modes`.
        self.modes: Any = None
        self.glass = False
        self.weighted = False
        #: The draw of the back faces with the appearance's back material, where it has one and the geometry is not solid.
        self.back: Optional[_Static] = None
        #: Whether the material is alpha-masked: its fragments are discarded below a cut-off, so that its depth is not its triangles'.
        self.cutout = False
        #: Whether a fragment may be discarded: an alpha mask, or a fill that is not filled.
        self.discards = False
        #: Whether the geometry's arrays are relative to a point of its own (``PBRMesh.origin``), which places the shape.
        self.placed = False
        #: A mesh whose vertices are written while it lives (not ``PBRMesh.is_static``) and the :attr:`~OpenGLContext.scenegraph.pbrmesh.PBRMesh.deform_version` this was made at; None for any other shape.
        self.deformed: Optional[tuple[PBRMesh, int]] = None
        #: The shape's bounding volume where it has one with points, and whether it has, which lets the frame's projection be trimmed.
        self.volume: Any = None
        #: Whether the shape has a bounding volume, which lets the frame's projection be trimmed.
        self.bounded = False
        #: Whether the shape is drawn into the shadow maps (``shadowmath.casts_shadow``), which a field of it or of its material changes.
        self.casts = True
        #: The tail the static store holds for the shape where its draws read their maps from the table of textures: ``tail`` with the
        #: shape's row of the table (:func:`~OpenGLContext.passes.webgpumaptable.with_row`) in its state slot.  A draw of one shape reads
        #: ``tail``, whose state slot is the table of states'.
        self.stored_tail: Optional[bytes] = None
        #: Whether the shape is in the shadow maps and out of the frame (``Shape.shadowOnly``): it is no colour, G-buffer, pick or ray-hit draw.
        self.shadow_only = False
        #: Whether the shape is in the ray scene (``Shape.visibleToRays``).
        self.rays = True
        #: Whether the shape is a skinned mesh that is in the ray scene where the frame poses figures there (``rayTracedFigures``).
        self.posed_rays = False
        #: Whether a ``RayProxy`` casts the shape's shadow where shadows are traced (``Shape.shadowByProxy``): it is then in no map of such a frame.
        self.proxied = False
        #: The geometry, where it is water: its ``waveStyle`` and ``wave_time`` move it in the vertex stage.
        self.wave: Any = None
        #: The vector that draws the shape as an octahedral impostor's card (``webgpustate.card_row``), None for a shape that is not one.
        self.card: Optional[np.ndarray] = None
        #: Whether its material scatters light beneath its surface (KHR_materials_volume_scatter).
        self.scatters = False
        #: Each texture node of the shape's maps with the picture it was made from: a new picture is a texture that has loaded or changed.
        self.pictures: list[tuple[Any, Any]] = []
        #: What a cube map or a 3D texture layer was made from: the call that gives its faces or its volume, and what it answered.
        self.sources: list[tuple[Callable[[], Any], Any]] = []
        #: The generated textures (``GeneratedCubeMapTexture``, ``RenderedTexture``) the shape wears.
        self.generated: list[Any] = []
        #: The geometry, where its mesh is skinned and the vertex stage poses it.
        self.skin: Any = None
        #: Whether the geometry has a FogCoordinate, whose depths are in the second vertex buffer.
        self.fog_depths = False
        #: Whether the material transmits light, and where it does the static that draws the shape as a generated texture's drawing
        #: has it: with no transmission, since GL draws glass into a generated texture as an opaque surface.
        self.transmissive = False
        self.captured: Optional[_Static] = None
        #: Whether the shape's material carries a reflector (or the shape is water), so that the surface mirrors the scene.
        self.mirror = False
        #: The box of the posed geometry and the ``skin_version`` of the pose it holds, made by :meth:`WebGPUPass.crowd_batch`.
        self.posed: Optional[tuple[int, np.ndarray]] = None
        #: What shapes share when a crowd of them is drawn from a table with no draw of its own for each (:meth:`WebGPUPass.crowd_batch`);
        #: None for a shape that needs a draw of its own.
        self.crowd_key: Any = None

    def waits(self) -> bool:
        """Whether the static is made of something that can arrive or change with no field being set: a picture a texture node has not yet, a mesh that deforms, a source read each frame."""
        return self.deformed is not None or bool(self.sources) or any(image is None for _node, image in self.pictures)

    @property
    def through(self) -> bool:
        """Whether the surface is seen through, blended or glass: rays that are not shadows pass it by, and it gives no light."""
        return self.blended or self.glass

    def current(self) -> bool:
        """Whether every texture is the picture it was made with, and a deforming mesh is as deformed as it was."""
        if self.deformed is not None and self.deformed[0].deform_version != self.deformed[1]:
            return False
        for node, image in self.pictures:
            if image is not getattr(node, 'image', None):
                return False
        for read, held in self.sources:
            if read() is not held:
                return False
        return True


_STATIC_KEY = 'webgpu.shape'
class _GroupTable(dict):
    """Bind groups by key, and the :class:`~OpenGLContext.render.device.RunPlan` of each run of draws made from them, which go when the table is cleared."""

    def __init__(self, *given: Any) -> None:
        super().__init__(*given)
        self.plans: dict[tuple, Union[RunPlan, MeshPlan]] = {}
        #: Counts the times the table was cleared, which what is made of its plans is kept for as long as it is the same.
        self.epoch = 0

    def clear(self) -> None:
        super().clear()
        self.plans.clear()
        self.epoch += 1

    def let_go(self, asked: dict[tuple, int], oldest: int) -> None:
        """Remove the groups asked for no later than frame ``oldest`` and the plans last used no later than it, keeping the table, its epoch and the rest.

        ``asked`` is each group's last frame and loses the keys removed.  What a pass made of the groups that remain stays valid, so a caster set is not made again.
        """
        for key in [key for key in self if asked.get(key, oldest) <= oldest]:
            del self[key]
            asked.pop(key, None)
        for key in [key for key, plan in self.plans.items() if plan.used <= oldest]:
            del self.plans[key]


#: The mirror surfaces a frame counts the visibility of at most.
SIGHT_QUERIES = 16
#: The frames a bind group nothing asks for is kept: a view drawn every few frames asks for its groups every few frames.
GROUP_FRAMES = 16
#: Where a context's cache keeps what was uploaded of a texture node's picture, until its image is set.
_PICTURE_KEY = 'webgpu.picture'


class _Picture(NamedTuple):
    """The texture made of a node's picture: the device it is on, the picture's ``(width, height)``, and whether it has mips."""

    device: Device
    size: tuple[int, int]
    mips: bool
    texture: Texture

#: A draw that has no material of its own (a background) reads white factors.
_PLAIN_FACTORS = {'base_color': (1.0, 1.0, 1.0), 'emissive': (0.0, 0.0, 0.0), 'metallic': 0.0, 'roughness': 1.0}


def _placed_worlds(draw: _Draw) -> Iterable[np.ndarray]:
    """The world matrix of each instance a draw stands for: its own, or one for each placement."""
    world = _world_of(draw)
    if draw.placements is None:
        return (world,)
    return list(np.matmul(np.asarray(draw.placements, dtype=np.float64).reshape(-1, 4, 4), world))


#: Whether an entry of the static store is in the ray scene, and whether it casts a shadow, asked of each entry of a frame in C.
_IN_RAYS = operator.attrgetter('static.rays')
_SKIN_VERSION = operator.attrgetter('skin.skin_version')
_COMPUTED = operator.attrgetter('skin_is_computed')
_CASTS = operator.attrgetter('static.casts')
_MESH = operator.attrgetter('mesh')
_WORLD = operator.attrgetter('world')
#: The frames a shadow caster stands still before it is one of the steady columns again.
STILL_FRAMES = 30


class _PosedCasting:
    """The skinned entries among ``entries`` that cast, as the columns of the store and the slots of their meshes, with the box of each one's pose in its own space
    and the pose count it was made for (:meth:`WebGPUPass.stored_caster_arrays`)."""

    def __init__(self, entries: list[webgpustore.Entry]) -> None:
        casting = [entry for entry in entries if entry.static.casts]
        self.entries = entries
        self.skins = [entry.static.skin for entry in casting]
        self.slots = np.fromiter((entry.slot for entry in casting), np.int64, len(casting))
        self.skin_slots = SKIN_STATE.slots(self.skins)
        self.versions = np.full(len(casting), -1, dtype=np.int64)
        self.local = np.zeros((len(casting), 8, 3))


class _LampFacts(NamedTuple):
    """What a frame works out of its lamps that their nodes' fields and the rows' slots decide: the slots that cast a ray of their own, the scoped
    lights by slot with the ancestors they light under, and the light node bound to each of the first slots."""

    key: tuple[int, int]
    dedicated: int
    scoped: tuple[tuple[int, Any], ...]
    slot_lights: tuple[Any, ...]
    #: The lights that cast a shadow and the side of the maps they ask for.
    casting: tuple[Any, ...]
    resolution: int
    #: The position in the lamps of each light that casts a shadow.
    casting_at: tuple[int, ...] = ()


class _CastFigures:
    """The casters of the static store's posed figures among ``casters`` and the others, each in their order, with the columns of the figures
    and the slots of their meshes: made once for as long as the list ``casters`` is the same one, which the walk keeps while it answers frames."""

    def __init__(self, casters: list[_Draw]) -> None:
        self.casters = casters
        self.figures = [each for each in casters if each.stored_caster and each.skin is not None]
        self.others = casters if not self.figures else [each for each in casters if not (each.stored_caster and each.skin is not None)]
        self.slots = np.fromiter((each.slot for each in self.figures), np.int64, len(self.figures))
        self.skin_slots = SKIN_STATE.slots([each.skin for each in self.figures])


def _split_figures(casters: list[_Draw]) -> tuple[list[_Draw], list[_Draw]]:
    """The casters of the static store's posed figures among ``casters``, and the others, each in their order."""
    split = _CastFigures(casters)
    return split.figures, split.others


def _rays_meet(draw: _Draw) -> bool:
    """Whether rays meet the caster ``draw``: triangles where its arrays put them, not posed or waved by their vertex stage, of a shape that is in the ray scene."""
    return draw.kind == 'mesh' and draw.skin is None and not draw.waved and draw.rays


class _ProxyPlaces:
    """The ray proxies of a frame as part of the token of its fixed placements: equal where each is drawn with the same materials at the same matrix."""

    __slots__ = ('placed',)
    __hash__ = None  # type: ignore[assignment]  # compared as part of a token, never a key

    def __init__(self, proxies: Sequence[tuple['_Static', np.ndarray]]) -> None:
        self.placed = tuple(part for static, world in proxies for part in (static, static.tail, static.mapping, static.resources, world))

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _ProxyPlaces) and len(other.placed) == len(self.placed) and all(map(operator.is_, other.placed, self.placed))


class _OthersKey:
    """The key of the part of a frame's fixed ray placements that is not a shape of the static store: its ray proxies and the proxies of layer nodes."""

    __slots__ = ()


def _ray_parts(stored: Sequence[webgpustore.Entry], proxies: Sequence[Any], stand_ins: Sequence[tuple['_Static', np.ndarray]], materials: bool,
               others: _OthersKey, threshold: float = 0.0) -> webgpurays.FixedParts:
    """The fixed placements of a frame's ray scene as parts: each shape of the store that stands still, keyed by its entry, the entry's
    :attr:`~OpenGLContext.passes.webgpustore.Entry.serial` and ``threshold``, and the ray proxies of layer nodes (``proxies``) and of ``RayProxy`` nodes
    (``stand_ins``) as one part keyed by ``others``.  Reflections show the stand-ins with their materials where ``materials``.  A shape of the store
    that glows at ``threshold`` (``emissiveLights``) is a caster that does not shadow the lights of glowing shapes."""
    keys: list[Hashable] = [(entry, entry.serial, threshold) for entry in stored if entry.static.rays and not entry.dynamic]
    keys.append(others)

    def casters(key: Hashable) -> Iterable[webgpurays.Caster]:
        if key is others:
            return itertools.chain((item for found in proxies for item in found.items()),
                                   ((static.mesh, world, None) for static, world in stand_ins if static.casts))
        entry = cast(tuple, key)[0]
        return _stored_casts(entry, threshold) if entry.static.casts else ()

    def seen(key: Hashable) -> Iterable[webgpurays.Shown]:
        if key is others:
            return itertools.chain((item for found in proxies for item in found.items()), _proxy_placements(stand_ins, materials))
        entry = cast(tuple, key)[0]
        if entry.static.through and not (entry.static.glass and materials):
            return ()
        if entry.seen is None:
            entry.seen = webgpurays.HitMaterial(entry.static.tail, entry.static.mapping, entry.static.resources, glass=entry.static.glass)
        return tuple((entry.static.mesh, world, entry.seen) for world in entry.worlds())

    return webgpurays.FixedParts(keys, casters, seen)


def _proxy_placements(proxies: Sequence[tuple['_Static', np.ndarray]], materials: bool) -> Iterator[tuple[Any, np.ndarray, Optional[webgpurays.HitMaterial]]]:
    """What reflections show of the ray proxies, each with its material where ``materials``, or what occlusion alone meets."""
    for static, world in proxies:
        yield static.mesh, world, webgpurays.HitMaterial(static.tail, static.mapping, static.resources) if materials else None


def _caster_material(draw: _Draw) -> Optional[webgpurays.HitMaterial]:
    """The material of the caster ``draw`` where it is alpha-masked, for the alpha test of the rays that meet it; None where it is opaque."""
    if draw.resources is None or len(draw.tail) < 64 or struct.unpack_from('f', draw.tail, 60)[0] <= 0.0:
        return None
    return webgpurays.HitMaterial(draw.tail, draw.mapping, draw.resources)


def _stored_casts(entry: webgpustore.Entry, threshold: float = 0.0) -> Sequence[tuple[Any, np.ndarray, Optional[webgpurays.HitMaterial], bool]]:
    """``(mesh, world, material, glows)`` of a shape of the static store that casts, for each place it is drawn at: the material where it is
    alpha-masked, and whether it glows at ``threshold`` (:func:`_tail_glows`)."""
    glows = not entry.static.through and _tail_glows(entry.static.tail, threshold)
    if entry.static.cutout and entry.seen is None:
        entry.seen = webgpurays.HitMaterial(entry.static.tail, entry.static.mapping, entry.static.resources, glass=entry.static.glass)
    material = entry.seen if entry.static.cutout else None
    return [(entry.static.mesh, world, material, glows) for world in entry.worlds()]


def _tail_glows(tail: bytes, threshold: float) -> bool:
    """Whether the material block ``tail`` glows at ``threshold`` (:func:`~OpenGLContext.passes.webgpuemitters.glowing`): its emissive colour, the
    second vector of the block."""
    return len(tail) >= 28 and bool(webgpuemitters.glowing(np.frombuffer(tail, np.float32, 3, 16), threshold)[0])


def _emits(draw: '_Draw') -> bool:
    """Whether ``draw`` is one ``emissiveLights`` makes lights of where its material glows: an opaque triangle mesh, drawn, not posed or waved."""
    return draw.kind == 'mesh' and not (draw.blended or draw.glass or draw.skin is not None or draw.waved or draw.world is None or draw.shadow_only)


def _traced_figure(entry: webgpustore.Entry) -> bool:
    """Whether the figure ``entry`` of the static store is posed in the ray scene of a frame whose figures are there: a skinned mesh of
    triangles (:func:`~OpenGLContext.passes.webgpurayfigures.rest_of`) that casts and is in the ray scene."""
    static = entry.static
    return bool(entry.posed and static.casts and static.posed_rays and webgpurayfigures.rest_of(static) is not None)


def _stored_seen(plan: '_Planned') -> Iterable[tuple[Any, np.ndarray, webgpurays.HitMaterial]]:
    """What rays that are not shadows meet of the shapes the static store holds in the view ``plan``, each with its material: the opaque ones and the glass."""
    for entry in plan.stored:
        if not entry.static.rays or (entry.static.through and not entry.static.glass):
            continue
        if entry.seen is None:
            entry.seen = webgpurays.HitMaterial(entry.static.tail, entry.static.mapping, entry.static.resources, glass=entry.static.glass)
        for world in entry.worlds():
            yield entry.static.mesh, world, entry.seen


def _reflected(plan: '_Planned', states: webgpustate.StateTable, stored: bool = True) -> Iterable[tuple[Any, np.ndarray, webgpurays.HitMaterial]]:
    """What reflections of the view ``plan`` show, and the glass light is followed through (:data:`~OpenGLContext.passes.webgpurays.GLASS`): each opaque
    or glass triangle mesh that is not posed or waved by its vertex stage, placed, with its material.

    The shapes the static store holds are left out where ``stored`` is false."""
    for draw in plan.draws_of_shapes:
        if draw.kind != 'mesh' or draw.blended or draw.skin is not None or draw.waved or draw.world is None or not draw.rays:
            continue
        material = webgpurays.HitMaterial(draw.tail, draw.mapping, draw.resources, states.zone_of(draw.tail), glass=draw.glass)
        for world in _placed_worlds(draw):
            yield draw.mesh, world, material
    if stored:
        yield from _stored_seen(plan)
    for draw in plan.crowd_draws:
        if draw.skin is not None:
            continue
        assert draw.ray_worlds is not None
        # Each figure's record is its two matrices and then its material.
        tail = webgpuscene.OBJECT_BYTES - 2 * 64
        for number, world in enumerate(draw.ray_worlds):
            at = number * webgpuscene.OBJECT_BYTES + 2 * 64
            yield draw.mesh, world, webgpurays.HitMaterial(draw.instance_blocks[at:at + tail], draw.mapping, draw.resources)


def _glowing(draws: Iterable['_Draw'], threshold: float, max_parts: int = webgpuemitters.MAX_PARTS) -> Optional[webgpuemitters.Emitters]:
    """The lights of the meshes among ``draws`` that glow: each opaque triangle mesh that is not posed or waved, whose emissive colour has a channel of at least ``threshold``.

    The emissive colours of the draws are read from their tails together, so that a frame of ten thousand draws makes a light only for the few that glow.
    """
    eligible = [draw for draw in draws if _emits(draw)]
    if not eligible:
        return None
    tails = [draw.tail for draw in eligible]
    if len({len(tail) for tail in tails}) == 1 and len(tails[0]) >= 28:
        rows = np.frombuffer(b''.join(tails), np.float32).reshape(len(tails), -1)
        glowing = np.flatnonzero(rows[:, 4:7].max(axis=1) >= threshold)
    else:
        glowing = np.flatnonzero([np.frombuffer(tail, np.float32, 3, 16).max() >= threshold for tail in tails])
    found: list[tuple[Any, np.ndarray, np.ndarray]] = []
    for number in glowing:
        draw = eligible[int(number)]
        emissive = np.frombuffer(draw.tail, np.float32, 3, 16)
        for world in _placed_worlds(draw):
            found.append((draw.mesh, world, emissive))
    if not found:
        return None
    boxes = np.array([mesh.box() for mesh, _world, _emissive in found], dtype=np.float64)
    return webgpuemitters.emitters_of(np.stack([world for _mesh, world, _emissive in found]), boxes[:, :3], boxes[:, 3:],
                                      np.stack([emissive for _mesh, _world, emissive in found]).astype(np.float64), threshold,
                                      surfaces=np.stack([mesh.surface() for mesh, _world, _emissive in found]), max_parts=max_parts)


def _glowing_instances(draws: Iterable['_Draw'], threshold: float, max_parts: int = webgpuemitters.MAX_PARTS) -> Optional[webgpuemitters.Emitters]:
    """The lights of the shapes drawn as instances among ``draws`` that glow: the records of an unskinned draw hold each instance's place and material."""
    found: list[Optional[webgpuemitters.Emitters]] = []
    floats = webgpuscene.OBJECT_BYTES // 4
    for draw in draws:
        if draw.skin is not None or draw.ray_worlds is None or draw.instance_blocks is None or not len(draw.ray_worlds):
            continue
        records = np.frombuffer(draw.instance_blocks, np.float32).reshape(-1, floats)[:len(draw.ray_worlds)]
        emissive = records[:, 36:39]
        glowing = np.nonzero(emissive.max(axis=1) >= threshold)[0]
        if not len(glowing):
            continue
        box = np.array(draw.mesh.box(), dtype=np.float64)
        worlds = np.asarray(draw.ray_worlds, dtype=np.float64).reshape(-1, 4, 4)[glowing]
        found.append(webgpuemitters.emitters_of(worlds, np.tile(box[:3], (len(glowing), 1)), np.tile(box[3:], (len(glowing), 1)),
                                                emissive[glowing].astype(np.float64), threshold,
                                                surfaces=np.tile(draw.mesh.surface(), (len(glowing), 1)), max_parts=max_parts))
    return webgpuemitters.joined(*found)


def _lets_through(draw: '_Draw') -> bool:
    """Whether the surface ``draw`` draws lets light through: blended or transmissive."""
    return bool(draw.glass or draw.blended)


def _world_of(draw: _Draw) -> np.ndarray:
    """The world matrix a draw was placed with this frame."""
    world = draw.world
    assert world is not None
    return world


def _pick_record(pick: Callable[[RenderPassEncoder, webgpunodes.NodeTarget, int], None], ident: int,
                 encoder: RenderPassEncoder, target: webgpunodes.NodeTarget) -> None:
    """Record a layer node's draw into the pick pass, writing ``ident``, its place in the frame's table of paths."""
    pick(encoder, target, ident)


class _Step(NamedTuple):
    """One step of a frame's colour passes.

    ``colour`` draws into the frame's target, which keeps what it holds after the first step; ``backdrop``
    copies the target for the glass that follows; ``weighted`` draws into the targets of order-independent
    transparency and lays them over the frame; ``sampled`` draws as ``colour`` does with the depth held read-only,
    for the draws that sample it.  ``through`` marks the steps that draw what lets light through, which a frame
    with screen-space corrections draws after them.
    """

    kind: str
    draws: list[Any]
    through: bool = False


class _CasterBatch(NamedTuple):
    """The figures of one crowd that cast shadows: their mesh, worlds, first joints and boxes, as arrays.

    ``joints`` is each figure's scope value (``webgpuskin.joint_scope``) and ``local`` makes the box of each, ``(n, 8, 3)``, in its own
    space, when a frame plans shadows; ``joints`` is None and ``skin`` None for figures that are not posed.
    """

    mesh: _Mesh
    worlds: np.ndarray
    joints: Optional[np.ndarray]
    local: Callable[[], np.ndarray]
    skin: Any
    #: The ``skin_version`` of each figure's pose, which a shadow map drawn from the poses is kept while it is the same; None for figures that are not posed.
    poses: Optional[tuple[int, ...]] = None
    #: Each figure's emissive colour, ``(n, 3)``, which says the figures that glow (``emissiveLights``); None for figures none of which glows.
    emissive: Optional[np.ndarray] = None

    def glows(self, threshold: float) -> np.ndarray:
        """Which figures glow at ``threshold`` (:func:`~OpenGLContext.passes.webgpuemitters.glowing`)."""
        if self.emissive is None:
            return np.zeros(len(self.worlds), dtype=bool)
        return webgpuemitters.glowing(self.emissive, threshold)


def _box_of(centre: np.ndarray, half: np.ndarray) -> tuple[float, float, float, float, float, float]:
    """A box's centre and half-extents as the six floats :meth:`_Mesh.box` answers."""
    return (float(centre[0]), float(centre[1]), float(centre[2]), float(half[0]), float(half[1]), float(half[2]))


class _FigureCasters(NamedTuple):
    """The shadow casters of the static store's posed figures as one set of columns (:meth:`WebGPUPass.figure_casters`).

    ``casters`` are the draws the columns were made from and ``stamp`` the palette stamp their first joints are of; ``versions`` are the
    ``skin_version`` of each figure's pose its box ``local`` (``(n, 8, 3)``, in its own space) was made for.
    """

    casters: list[Any]
    stamp: int
    columns: webgpucasters.CasterColumns
    versions: np.ndarray
    local: np.ndarray


@dataclasses.dataclass(frozen=True)
class ViewRequest:
    """One view the pass is asked to plan, and what its drawing is for."""

    #: The drawable size of the window, or of the target of a drawing that is not the window's.
    window: tuple[int, int]
    #: The NavigationInfo bound for the view, None where there is none.
    navigation: Any
    #: The part of a frame of several views or of layers; None for a frame of one part.
    part: Optional[webgpuparts.Part] = None
    #: Whether this is the window's one view, which is resolved over time, fogged, corrected in screen space and traced.
    main: bool = False
    #: Whether this is a drawing that is not the window's: a generated texture, a face of a probe or of a zone, a mirror.
    capturing: bool = False
    #: Whether the drawing is linear HDR whatever the window's is.
    capture_hdr: bool = False
    #: The luminance above which a light probe's capture keeps what glows.
    capture_glow: float = 0.0
    #: The view whose mirrors this one reads, None for the viewer's own.
    seen_in: Any = None
    #: The zone whose probe this view is a face of.
    zone_capturing: Any = None
    #: Whether shadow maps are planned for the view, and whether its surfaces read them.
    shadows: bool = True
    reads_shadows: bool = True


@dataclasses.dataclass(frozen=True)
class ShapeView:
    """What the draws of a view's shapes are made with: its camera and what of the frame's state reaches it."""

    request: ViewRequest
    #: The camera's model-view and its projection, the far plane not yet trimmed, and the size it draws at.
    camera: np.ndarray
    projection: np.ndarray
    size: tuple[int, int]
    #: ``'point'`` or ``'line'`` where the view draws corners or edges.
    wire: Optional[str]
    #: Which lights, and which environment light, each path is outside the scope of.
    scopes: lightscope.ScopeMasks
    environment_scope: lightscope.ScopeMasks
    #: The LocalFogs, ClipPlanes, light grid and zones of the draws; None where the view has none of them.
    sources: Optional[tuple[Any, Any, Any, bool]]
    #: The nodes whose shapes are hidden from the viewer's place.
    hidden: frozenset[Any]
    #: The planes of the camera's frustum.
    planes: np.ndarray
    #: Whether the view is drawn mirrored, as a face of a cube is.
    flip_winding: bool
    #: The layer of the environment probe a zone is given in this view.
    zone_layer: Callable[[Any], float]


@dataclasses.dataclass
class ViewShapes:
    """The draws of a view's shapes: those made for each, those of the static store and those of the crowds."""

    view: ShapeView
    draws: list[_Draw] = dataclasses.field(default_factory=list)
    #: The layer nodes and the shapes whose geometry is one, with their paths.
    node_shapes: list[tuple[Any, Any, Any]] = dataclasses.field(default_factory=list)
    #: The entries of the static store the view draws, their multi-draws, their rows in the store's columns and the kept walk they were found by.
    stored: list[webgpustore.Entry] = dataclasses.field(default_factory=list)
    stored_runs: list[_Draw] = dataclasses.field(default_factory=list)
    stored_slots: np.ndarray = dataclasses.field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    stored_snapshot: Optional[_Settled] = None
    #: The instanced draws of the crowds, the batches that cast their shadows, their shapes and how many figures they are.
    crowd_draws: list[_Draw] = dataclasses.field(default_factory=list)
    crowd_casters: list[_CasterBatch] = dataclasses.field(default_factory=list)
    crowd_shapes: set[Any] = dataclasses.field(default_factory=set)
    crowd_used: int = 0
    #: The crowds made this walk from the shapes themselves, for :meth:`WebGPUPass.record_crowds`.
    made_crowds: Optional[tuple] = None
    #: Whether everything drawn has bounds.
    bounded: bool = True


class _Planned:
    """A frame ready to encode: its draws and uniform blocks, and the draws of each shadow map."""

    def __init__(self, draws: list[_Draw], frame_block: bytes) -> None:
        self.draws = draws
        self.frame_block = frame_block
        #: Whether the frame is drawn as linear HDR and bloomed, and the tone curve and encoding it ends in.
        self.bloom = False
        #: The environment probe made for the part, None where it has none.
        self.probe: Optional[webgpuibl.Probe] = None
        #: Whether the composite adds the glow (the ``bloom`` option); a frame drawn as linear HDR for the temporal resolve alone does not.
        self.glow = True
        #: The size the frame's colour passes draw at where the frame is resolved over time, else None.
        self.scene_size: Optional[tuple[int, int]] = None
        self.tone = 0
        self.linear = False
        self.shadows: Optional[webgpushadow.ShadowPlan] = None
        self.shadow_block = bytes(webgpushadow.SHADOWS_BYTES)
        #: The view's lights as the light buffer and the tile buffer hold them.
        self.view_lights = webgpulights.ViewLights(webgpulights.rows_of([]))
        #: For each map: the ``Frame`` block its pass reads and its casters.
        self.layer_blocks: list[bytes] = []
        self.layer_draws: list[list[_Draw]] = []
        #: For each map, whether it holds what its draws would draw, so that its pass is left out; and what the memory records once the frame is submitted.
        self.layer_kept: list[bool] = []
        self.shadow_pending: Optional[tuple] = None
        #: The lights the maps are planned from.
        self.lamps: list = []
        #: The maps the frame's probe captures read, which follow the view's own in ``layer_draws``: the index of the first,
        #: the depth array, how many layers of it they are, and the depth array of cubes.
        self.capture_maps: list[tuple[int, Texture, int, Texture]] = []
        #: The lamps of glowing shapes that shadow maps may be made for, as the view's lights hold them, and the index of the
        #: first of them in its light buffer; None where the frame draws no maps for them.
        self.lamp_lights: Optional[webgpuemitters.Emitters] = None
        self.lamp_base = 0
        self._lamp_table: Optional[np.ndarray] = None
        #: For a drawing of a probe capture: the depth arrays its surfaces read, in place of the frame's.
        self.own_maps: Optional[tuple[Texture, Texture]] = None
        #: The draws that cast shadows, whether or not the colour pass draws them instanced, other than what the static store's shapes cast, which is listed apart.
        self.loose_casters: list[_Draw] = []
        self.stored_casters: list[_Draw] = []
        #: The crowds drawn from a table of figures, which have no draws of their own, and the casters among them.
        self.crowd_casters: list[_CasterBatch] = []
        #: The casters and crowd casters the shadow maps are drawn from: all of them, or where rays trace the rest, those rays do not meet.
        self.map_casters: list[_Draw] = []
        #: ``map_casters`` split into the static store's posed figures and the rest (:class:`_CastFigures`), where the maps are planned.
        self.cast_figures: Optional[_CastFigures] = None
        self.cast_others: list[_Draw] = []
        self.map_crowd_casters: list[_CasterBatch] = []
        #: The instanced draw of each of those crowds.
        self.crowd_draws: list[_Draw] = []
        #: Whether the view's reflections and its ambient occlusion are traced by ray query.
        self.traced_reflections = False
        self.traced_occlusion = False
        #: The draws of water the view shades by ray query after its opaque surfaces are lit (``rayTracedWater``), which none of its steps draws.
        self.water_draws: list[_Draw] = []
        #: Whether its diffuse bounce light is traced by ray query too.
        self.traced_gi = False
        self.crowd_shapes: set[Any] = set()
        #: The part's frame as the layer nodes are given it, and the renderers and paths of those that cast shadows.
        self.node_frame: Any = None
        self.node_casters: list[tuple[webgpunodes.NodeDrawer, Any]] = []
        #: The layer nodes among the casters whose proxy meshes are in the ray scene.
        self.proxy_casters: list[tuple[webgpunodes.NodeDrawer, Any]] = []
        self.layer_casters: list[tuple[Any, Any]] = []
        #: The colour the target starts as: transparent black under a Background that is not opaque.
        self.clear = (0.0, 0.0, 0.0, 1.0)
        #: The colour passes of the frame in order, which together draw ``draws``.
        self.steps: list[_Step] = []
        #: Where a frame has pointer events: the events, the pick target's draws and the path each id of it names.
        self.pick_events: list[Any] = []
        self.pick_draws: list[_Draw] = []
        self.pick_paths: list[Any] = []
        #: The opaque and glass draws whose material scatters light beneath its surface: the draws of the scatter buffer.
        self.scatter_draws: list[_Draw] = []
        #: The part of the frame this plan draws (None for a frame of one), the shapes' draws before they were collapsed
        #: into groups, whether the part reads the shadow maps, and for the plan navigation drives, the plans of every part of the frame.
        self.part: Optional[webgpuparts.Part] = None
        #: Whether the part's view is cleared to a colour of its own before the part is drawn.
        self.fill = False
        self.model_view: np.ndarray = np.identity(4)
        self.projection: np.ndarray = np.identity(4)
        self.frame_slot = 0
        self.shadow_slot = 0
        #: Whether a generated texture's drawing is of the frame's own scene, so that the frame's shadow maps fall on it.
        self.of_frame = False
        self.draws_of_shapes: list[_Draw] = []
        #: The shapes drawn from the static store, which have no draws of their own, and the kept walk they are the entries of where they are.
        self.stored: list[webgpustore.Entry] = []
        self.stored_walk: Optional[_Settled] = None
        #: The statics of the shapes under the scene's ``RayProxy`` nodes, each with its place in the world: in the ray scene and not drawn.
        self.ray_proxies: list[tuple[_Static, np.ndarray]] = []
        #: The store's entry of each shape it holds this frame, by the shape.
        self.stored_by_shape: dict[Any, webgpustore.Entry] = {}
        self.reads_shadows = True
        self.stack: list[_Planned] = []
        #: The plans that draw the generated textures due this frame, on the plan navigation drives; for one of those,
        #: the node, its target and the face of a cube it draws (None for a picture).
        self.generated_plans: list[_Planned] = []
        self.capture: Optional[tuple[Any, Any, Optional[int]]] = None
        #: For a drawing of a zone's probe: whether it is drawn as linear HDR, and the layer its cube is convolved into once its last face is drawn.
        self.hdr = False
        self.convolve: Optional[int] = None
        #: For a drawing of a mirror view: the tile of the atlas it is drawn into, and whether the mirrors seen in it read the copy of
        #: the atlas the frame began with, as against the atlas.
        self.tile: Optional[tuple[int, int, int, int]] = None
        self.reads_kept = False
        #: For the first mirror view of a frame, whether the atlas is copied aside before any is drawn, and for the last, whether the blurred
        #: levels are made after.
        self.keep_atlas = False
        self.mipmap_atlas = False
        #: Whether the plan reads a reflection (its draws are mirrors), and so binds the atlas.
        self.reflects = False
        #: Whether the frame writes the G-buffer for the screen-space passes, and the opaque lit draws it writes it with.
        self.screen_space = False
        #: Which of ``ambientOcclusion``, ``screenSpaceReflections`` and ``screenSpaceGI`` the frame applies.
        self.screen_space_options = (False, False, False)
        self.gbuffer_draws: list[_Draw] = []
        #: The opaque lit draws that moved on their own since the frame before, each drawn alone in the motion pass, and the table of the matrices they read.
        self.motion_draws: list[_Draw] = []
        self.motion_table = b''
        #: The projection the frame's draws were made with, the jitter of a frame resolved over time included.
        self.clip_projection: np.ndarray = np.identity(4)
        #: The volumetric fog of the frame (:func:`~OpenGLContext.passes.webgpufog.plan_for`), None where it has none.
        self.fog: Optional[webgpufog.FogPlan] = None

    def lamp_index(self, key: bytes) -> Optional[int]:
        """The index in this view's light buffer of the lamp that ``key`` names
        (:meth:`~OpenGLContext.passes.webgpushadow.LampShadows.key`); None where the view has not got it."""
        lamps = self.lamp_lights
        if lamps is None:
            return None
        if self._lamp_table is None:
            self._lamp_table = np.concatenate([lamps.position, lamps.facings()], axis=1)
        found = np.flatnonzero(np.all(self._lamp_table == np.frombuffer(key, dtype=np.float64), axis=1))
        return None if not len(found) else self.lamp_base + int(found[0])

    @property
    def casters(self) -> list[_Draw]:
        """Every draw that casts a shadow."""
        return self.loose_casters + self.stored_casters

    def kept_walk(self) -> Optional[_Settled]:
        """The kept walk whose entries ``stored`` are, None where the frame added entries to it or has no walk kept."""
        walk = self.stored_walk
        return walk if walk is not None and len(walk.stored) == len(self.stored) else None

    @property
    def traces_surfaces(self) -> bool:
        """Whether rays meet the view's surfaces, for its reflections, its occlusion, its water or its bounce light."""
        return self.traced_reflections or self.traced_occlusion or self.traced_gi or bool(self.water_draws)

    def map_draws(self) -> list[list[_Draw]]:
        """The draws of each shadow map with a map's single casters one draw each, as a device that records no set of them draws."""
        return [[draw for each in layer for draw in (each.expanded() if isinstance(each, _CasterRun) else (each,))] for layer in self.layer_draws]


def _over_prepass(draws: list[_Draw]) -> list[_Draw]:
    """``draws`` with those a prepass drew in the reverse of their order, each in a place one of them had.

    The prepass shows the first drawn of the surfaces at one depth, as a colour pass testing ``LESS`` does.  Over its
    depth the colour pass tests ``LESS_EQUAL`` and shows the last, which in this order is the same surface.
    """
    held = reversed([each for each in draws if each.prepassed])
    return [next(held) if each.prepassed else each for each in draws]


def _moded_state(state: PipelineState, blend: Optional[BlendState], depth: Optional[DepthState]) -> PipelineState:
    """``state`` with the blending of a BlendMode and the depth state of a DepthMode, each None where the appearance has none.

    A polygon offset is of polygons, so a line's or a point's depth state is taken without it, on a whole number of steps.
    """
    if blend is not None:
        state = state.but(blend=blend)
    if depth is not None:
        polygons = state.topology is PrimitiveTopology.TRIANGLE_LIST
        state = state.but(depth=dataclasses.replace(
            depth, bias=round(depth.bias) if polygons else 0, slope_bias=depth.slope_bias if polygons else 0.0))
    return state


def _has_modes(draw: '_Draw') -> bool:
    """Whether ``draw`` has a blending or depth state of its own."""
    return draw.modes is not None


def _origin_depth(draw: _Draw) -> float:
    """The eye-space z of a draw's origin, which orders glass: ascending is farthest first."""
    assert draw.model_view is not None
    return float(draw.model_view[3][2])


def _shadow_draw(caster: _Draw, block: bytes) -> _Draw:
    """``caster`` as a shadow map's pass draws it: its mesh, placed in the light's view.

    A skinned caster keeps the first joint of its range and a clipped one the index of its state, which are in the scope row of
    its own block, and is posed and clipped as it is drawn.
    """
    if caster.skin is not None or caster.clipped or caster.waved:
        block = block[:-12] + caster.tail[-12:]
    draw = _Draw(caster.mesh, block, None, 'none', 'ccw', False, 0.0, kind='shadow')
    draw.token = caster.mesh.token
    draw.skin = caster.skin
    draw.clipped = caster.clipped
    draw.waved = caster.waved
    return draw


def _stream_shadow_draw(caster: '_Draw', model_view: np.ndarray) -> '_Draw':
    """``caster``, a draw of lines or points, as a shadow map's pass draws it: placed in the light's view.

    The block has the point size rows a point's quads are sized by, from the caster's own tail or from its ``square_tail``.
    """
    block = webgpuscene.matrix_bytes(model_view) + bytes(64) + (caster.square_tail or caster.tail)
    draw = _Draw(caster.mesh, block, None, 'none', 'ccw', False, 0.0, kind='shadow')
    draw.stream = caster.kind
    return draw


def _shadow_instances(mesh: _Mesh, records: bytes, count: int, skin: Any = None) -> _Draw:
    """A shadow map's one draw of ``count`` casters of ``mesh``, whose records (matrix in the light's view, first joint) are ``records``.

    ``skin`` is a geometry of the mesh where its casters are posed by the joint palette.
    """
    draw = _Draw(mesh, b'', None, 'none', 'ccw', False, 0.0, kind='shadow')
    draw.token = mesh.token
    draw.instanced, draw.instances, draw.instance_blocks = True, count, records
    draw.skin = skin
    return draw


class _CasterRun(_Draw):
    """A shadow map's draws of the single casters it sees, as one draw: each caster's mesh drawn once, with the object block of its own.

    ``rows`` are the casters of ``columns`` the map sees, ``members`` the template each is drawn as, and ``blocks`` their object blocks,
    ``stride`` bytes each, which the frame's upload puts in the buffer at :attr:`offset`.
    """

    def __init__(self, columns: webgpucasters.CasterColumns, seen: webgpucasters.Seen, stride: int) -> None:
        super().__init__(None, b'', None, 'none', 'ccw', False, 0.0, kind='shadow_set')
        self.columns = columns
        self.rows = seen.rows
        #: The template of ``columns`` each caster is drawn as.
        self.templates = seen.members
        self.blocks = seen.blocks
        self.stride = stride

    def __len__(self) -> int:
        return len(self.rows)

    def expanded(self) -> list[_Draw]:
        """The draws of the casters one at a time, each with its place in the buffer: what a device that records no set draws."""
        made = []
        for position, member in enumerate(self.templates.tolist()):
            template = self.columns.templates[member]
            at = position * self.stride
            draw = _Draw(template.mesh, self.blocks[at:at + webgpuscene.OBJECT_BYTES], None, 'none', 'ccw', False, 0.0, kind='shadow')
            draw.token, draw.skin, draw.clipped, draw.waved = template.token, template.skin, template.clipped, template.waved
            draw.offset = self.offset + at
            made.append(draw)
        return made


class _CasterSetPlan:
    """What a pass made of the templates of a :class:`~OpenGLContext.passes.webgpucasters.CasterColumns` for the state it drew them in."""

    __slots__ = ('drafts', 'epoch', 'meshes', 'pipelines', 'state', 'table', 'used')

    def __init__(self, meshes: MeshSet, drafts: list[_Draw], pipelines: list[Pipeline], state: tuple, table: '_GroupTable') -> None:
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


class WebGPUPass:
    """Draws a frame of a context's scene through its WebGPU device."""

    #: The attributes ``__init__`` sets and a new device leaves as they are: the context, what the frames cost, the log of what was said and the
    #: controllers that follow the frame rate.  Every other attribute is set by :meth:`_reset_device_state`.
    PERSISTENT = ('context', 'stats', 'layer_draw_counts', 'shadow_passes_drawn', '_cascade_count', '_frames', '_noted', '_ibl_controller', '_quality')

    def __init__(self, context: Any) -> None:
        self.context = context
        #: What the last frame cost, counted as the GL pass counts it, and the draws of each shadow map.
        self.stats = RenderStats()
        self.layer_draw_counts: list[int] = []
        #: The shadow maps' depth passes the last frame encoded; a map that is as it was drawn is not drawn again.
        self.shadow_passes_drawn = 0
        #: The count of cascades the frame rate allows a directional light that no definition pins.
        self._cascade_count = shadowcascades.CascadeCount()
        self._noted: set[str] = set()
        self._frames = 0
        #: Moves the environment mode between ``full`` and ``analytic`` by the frame rate, for ``ibl`` ``auto``.
        self._ibl_controller: Optional[Any] = None
        #: The quality ladder (``qualityLadder``), which the settings it may change are read through.
        self._quality = webgpuquality.QualityPacer()
        # A streamed world's shapes are read on its loader thread, ahead of the frame that draws them.
        priming.also_prepare(webgpuprepare.prepare)
        self._reset_device_state()

    def _reset_device_state(self) -> None:
        """Set everything that belongs to one device and the frames drawn on it to what a new pass holds.

        That is what was made on the device (buffers, textures, pipelines, bind groups) and the tables of what they were made from, what the frame
        being drawn plans and the scene state kept between frames.  A pass made for a context and a pass given a new device start here, so an
        attribute set here is dropped with the device; ``__init__`` sets only :attr:`PERSISTENT`.
        """
        self._device: Optional[Device] = None
        #: The camera's ``cuts`` as the frame before saw them; None before the first frame.
        self._cuts_seen: Optional[int] = None
        #: Whether the device binds the texture layers beside the lit pipelines' other textures (:func:`layers_fit`).
        self._fitted: Optional[Device] = None
        self._layers_bound = True
        #: Whether the device reads a depth texture texel by texel, which the soft shadows' blocker search does.
        self._depth_loads = True
        #: Whether the device can make the pick targets, whose depth is a 32-bit float colour target.
        self._can_pick = True
        #: Whether the device can make the scatter buffer, a 32-bit float colour target.
        self._scatter_fits = True
        self._pipelines: dict[tuple, Pipeline] = {}
        self._meshes: 'weakref.WeakKeyDictionary[Any, _Mesh]' = weakref.WeakKeyDictionary()
        #: The static each shape was last made, which is drawn while the frame's budget defers the shape's rebuild after a field of it was set.
        self._last_statics: 'weakref.WeakKeyDictionary[Any, _Static]' = weakref.WeakKeyDictionary()
        #: The frame each shape's static was last made again in, and how many times in a row it was within :data:`RESTLESS_WITHIN` frames.
        self._remade: 'weakref.WeakKeyDictionary[Any, tuple[int, int]]' = weakref.WeakKeyDictionary()
        #: Each posed geometry's box and the ``skin_version`` of the pose it holds.
        self._posed_boxes: 'weakref.WeakKeyDictionary[Any, tuple[int, np.ndarray]]' = weakref.WeakKeyDictionary()
        #: Each movie's texture: the device, the picture's size, the number of the frame in it and its mip levels.
        self._movies: 'weakref.WeakKeyDictionary[Any, tuple[Device, tuple[int, int], int, int, Texture]]' = weakref.WeakKeyDictionary()
        self._textures: 'weakref.WeakKeyDictionary[Any, tuple[tuple, bool, Texture]]' = (
            weakref.WeakKeyDictionary())
        #: The texture and sampler sets of lit draws, held for as long as a shape holds one.
        self._resources: 'weakref.WeakValueDictionary[tuple, _Resources]' = weakref.WeakValueDictionary()
        self._mappings: Optional[Buffer] = None
        #: The table of textures the static store's draws read their maps from, on a device that has one.
        self._map_table: Optional[webgpumaptable.MapTable] = None
        #: Meshes by what they hold (:func:`~OpenGLContext.passes.webgpuscene.content_key`), so geometries
        #: with the same triangles draw from one, and the tables of every instance's record the frame uploads.
        self._contents: 'weakref.WeakValueDictionary[tuple, _Mesh]' = weakref.WeakValueDictionary()
        self._instances: Optional[Buffer] = None
        self._caster_views: Optional[Buffer] = None
        self._shadow_memory = webgpushadow.ShadowMemory()
        #: The crowds of the last frame's shapes as columns, which a frame with the same shapes in the same state draws from.
        self._crowd_rows = webgpucrowd.CrowdRows()
        self._skies: 'weakref.WeakKeyDictionary[Any, tuple[np.ndarray, _Mesh]]' = (
            weakref.WeakKeyDictionary())
        #: A Background's image sides (layout, the picture of each side, and a mesh and maps for each that has one),
        #: and an HDRBackground's panorama (the radiance it was made from, its cube and its map).
        self._faces: 'weakref.WeakKeyDictionary[Any, tuple[str, tuple, list[tuple[_Mesh, _Resources]]]]' = (
            weakref.WeakKeyDictionary())
        self._panoramas: 'weakref.WeakKeyDictionary[Any, tuple[np.ndarray, _Mesh, _Resources]]' = (
            weakref.WeakKeyDictionary())
        #: Line and point vertices on the device, with the bytes they were made from.
        self._samplers: dict[Any, Sampler] = {}
        self._white: Optional[Texture] = None
        self._white_array: Optional[Texture] = None
        #: The one-texel textures of a draw with no texture layers, and the cubes and volumes of the layers that have them.
        self._no_layers: Optional[_Layers] = None
        self._layer_textures: 'weakref.WeakKeyDictionary[Any, tuple[tuple, Texture]]' = weakref.WeakKeyDictionary()
        #: The array of the texture projectors' pictures, the picture each layer holds, and the one-layer stand-in's use.
        self._projector_images: Optional[Texture] = None
        #: The image each projected texture node held and the texels decoded from it (:meth:`projector_texels`).
        self._projector_texels: 'weakref.WeakKeyDictionary[Any, tuple[Any, Optional[np.ndarray]]]' = weakref.WeakKeyDictionary()
        self._projector_pictures: list[Optional[tuple[Any, np.ndarray]]] = [None] * webgpulayers.MAX_PROJECTORS
        #: Arrays of extension maps by the digest of their pictures, held while a draw's resources hold them.
        self._extension_arrays: 'weakref.WeakValueDictionary[tuple, Texture]' = weakref.WeakValueDictionary()
        self._frame_buffer: Optional[Buffer] = None
        #: Every draw's object block, one per ``stride`` bytes, in one buffer.
        self._objects: Optional[Buffer] = None
        self._groups = _GroupTable()
        #: The frame each group was last asked for in (:meth:`let_go_groups`).
        self._asked: dict[tuple, int] = {}
        self._frame_stride = 0
        #: The atlas of drawn lines, and the quads of texts already laid out.
        self._pages: Optional[webgputext.TextPages] = None
        self._layouts: 'collections.OrderedDict[tuple, list[tuple[int, _Mesh]]]' = collections.OrderedDict()
        #: The renderers of the layer nodes (terrain, vegetation, ...) by node, what they share by object, and the layer shapes of the frame being planned.
        self._drawers: 'weakref.WeakKeyDictionary[Any, webgpunodes.NodeDrawer]' = weakref.WeakKeyDictionary()
        #: The count of changes to what the static store's shapes are drawn from, and the answers of the last frames' walks of the shapes that it has not moved from.
        self._changes = webgpuwatch.Changes()
        self._node_shared = webgpunodes.SharedResources(self._changes)
        #: Whether the frame being planned has draws of layer nodes, which are the only ones that record compute work.
        self._layered = False
        #: The frame and colour target the overlay is drawn into, set while the pass asks the context to draw it.
        self.overlay_frame: Optional[Frame] = None
        self.overlay_target: Optional[Texture] = None
        #: The layer nodes whose renderer failed, which are drawn no more.
        self._broken: 'weakref.WeakSet[Any]' = weakref.WeakSet()
        self._projection = np.identity(4)
        #: The walk of the scene, kept while nothing that shapes it changes; its paths answer their transforms from the scenegraph's cache.
        self._scene_walk = webgpuscene.SceneWalk()
        self._probe_grid: Optional[webgpuprobegrid.DeviceProbeGrid] = None
        #: The paths of the grids the frame may be lit from, and what says whether a shape has moved since the frame before.
        self._probe_paths: Sequence[Any] = ()
        self._probe_watched: Any = None
        self._probe_seen = 0
        #: The scene's top-level nodes of the frame being prepared, which a walk starts from again when a level changes.
        self._nodes: Iterable[Any] = ()
        #: What chooses each LOD node's level, the paths it was last given, and a count that moves when they change.
        self._levels = levelchoice.LevelChoice(warm=True)
        self._levelled: list[Any] = []
        #: The LOD nodes at those paths, which a shape of one of their levels is drawn alone under until the store holds it.
        self._level_nodes: frozenset[Any] = frozenset()
        #: How many shapes the last frame left unbuilt, which the levels' warm-up waits on.
        self._unbuilt = 0
        #: What the views of the frame being planned have left to be made.
        self._building = _FrameBuild()
        #: The shapes left out of a walk to be made in a later frame, counted over the life of the pass.
        self._deferred_shapes = 0
        self._level_generation = 0
        #: The GPU timer of the mirror views, made when the definition sets a ``reflectionMilliseconds`` and the device can time, and the time
        #: scale the views of the frame being drawn were planned at.
        self._mirror_timer: Optional[GpuTimer] = None
        self._mirror_tag = 1.0
        self._quality.forget_device()
        self._held_worlds: list = []
        self._viewpoint_keys: list[tuple] = []
        self._viewpoint_paths: list[Any] = []
        #: The shadow maps' depth array, a one-texel one for a frame with none, and the ``Shadows`` block.
        self._maps: Optional[Texture] = None
        self._bloom: Optional[_Bloom] = None
        #: The colour and depth targets the last frame's colour passes drew into, and whether they are the temporal scene target's.
        self._drawn_into: Optional[tuple[Texture, Texture, bool]] = None
        #: The lights, their projection and the rectangle of the last frame's first view, which :func:`~OpenGLContext.passes.webgpudebug.light_counts` bins again.
        self._view_lights: Optional[tuple[np.ndarray, np.ndarray, tuple[float, float, float, float]]] = None
        #: Temporal anti-aliasing (``temporalAA``), made when the option is first on, and whether the plan being made is the frame's own.
        self._temporal: Optional[webgputemporal.WebGPUTemporal] = None
        #: The G-buffer the last frame wrote for the screen-space passes, None where it wrote none.
        self._gbuffer: Optional[webgpugbuffer.GBufferTextures] = None
        #: How many frames a block's record of lights is made once in (``sampleLightsShare``).
        self._select_share = 1
        #: Whether any view of the frame being drawn reads a shadow map (:meth:`upload`).
        self._mapped = True
        self._shadow_mask: Optional[webgpurayshadows.ShadowMask] = None
        #: The lights the frame's shadow mask traces from the depth alone (``rayTracedMaskLights``).
        self._depth_lights = webgpurayshadows.MASK_LIGHTS
        self._sampled_prepass: Optional[Texture] = None
        self._sampled_shadows: Optional[webgpurayshadows.SampledShadows] = None
        #: The compute passes that bin the lights of a frame's views into tiles.
        self._light_bin: Optional[webgpulightbin.LightBin] = None
        #: The occlusion queries of the mirror surfaces, how many of their answers have been read, and what they found:
        #: whether anything of each shape showed.  The shapes the frame being encoded counts, None while none are, and
        #: the camera and places of the last frame that asked for one more to hear of a hidden mirror.
        self._sight: Optional[OcclusionQueries] = None
        self._sight_read = 0
        self._sighted: 'weakref.WeakKeyDictionary[Any, bool]' = weakref.WeakKeyDictionary()
        self._counting: Optional[list[Any]] = None
        self._sight_asked: Optional[tuple[bytes, list]] = None
        #: The shared pages of the static meshes, and the frame's indirect records, on a device that makes multi-draws.
        self._pool: Optional[webgpumeshpool.DeviceMeshPool] = None
        #: The palette's :attr:`~OpenGLContext.passes.webgpuskin.SkinPalette.stamp` the stored figures' first joints were last found under.
        self._posed_stamp = -1
        #: The static pooled shapes held as columns, and those the last ``shape_draws`` drew from them with their runs' draws.
        self._store = webgpustore.StaticStore()
        #: Whether the pass has yet to draw a frame with all the shapes it was given, which it builds in longer slices (:data:`LOADING_SECONDS`),
        #: and the threads that read ahead of it while it has.
        self._loading = True
        self._loading_pace = _LoadingPace()
        #: Whether the histories of a traced view are to start again, and the frame number its noise is counted from.
        self._first_load = firstload.FirstLoad()
        self._sample_origin = 0
        #: The number of the last frame that made statics and what it may spend on them (:meth:`build_budget`).
        self._frame_budget: Optional[tuple[int, _BuildBudget]] = None
        #: The number of the last frame whose ray scene left meshes for a later one.
        self._rays_behind: Optional[int] = None
        self._ahead: Optional[webgpuprepare.Ahead] = None
        #: The nodes bound to the context, and the walk they were found by.
        self._bound: weakref.WeakSet[Any] = weakref.WeakSet()
        self._bound_at: Optional[tuple[int, int]] = None
        #: The walk's generation as :meth:`forget_gone_nodes` last saw it.
        self._watched_at: Optional[tuple[int, int]] = None
        #: The frame the store was last told began, and the settled walk the last view's entries were found by.
        self._store_frame = -1
        #: The mirror cache and water state the last frame's mirrors were found under, its shapes and paths end to end, and the mirrors.
        self._mirrors_found: Optional[tuple[Any, tuple[bool, bool], list[Any], tuple[Any, ...], tuple[Any, ...]]] = None
        #: The meshes, worlds and columns of the shadow casters that stand still, what the columns were made under, and for each caster how many frames it has stood
        #: still (up to :data:`STILL_FRAMES`) and whether it is in the columns, whether it lets light through, and the bytes of its placements.
        self._steady_casters: Optional[tuple[tuple[bool, int], list[Any], list[Any], webgpucasters.CasterColumns, np.ndarray, np.ndarray, list[bool],
                                             list[Optional[bytes]]]] = None
        #: The casters of the static store's figures as columns, with the casters and the palette stamp they were made from, and each figure's pose version and box.
        self._figure_casters: Optional[_FigureCasters] = None
        #: The store's casters a traced frame's maps hold, with the list of casters they were chosen from (:meth:`stored_map_casters`).
        self._stored_map_casters: Optional[tuple[list[_Draw], bool, list[_Draw]]] = None
        #: The figures of a plan among the entries of the store that cast, with the boxes of their poses (:meth:`stored_caster_arrays`).
        self._posed_casting: Optional[_PosedCasting] = None
        #: The store's casters split into figures and the rest, with the list they were split from (:meth:`cast_figures`).
        self._cast_figures: Optional[_CastFigures] = None
        #: The columns of the entries that moved lately, with what they were made for.
        self._moving_slots: Optional[tuple[tuple, np.ndarray]] = None
        #: What the fixed placements of the ray scene hold besides the shapes of the store, with the key of the part they are while they are the same.
        self._ray_others: Optional[tuple[tuple, _OthersKey]] = None
        #: What each ``InstancedShape`` the store may come to hold was last seen at: its path's matrix, its placements, and the frame they were first seen
        #: (:meth:`still_placements`).
        self._placed_shapes: weakref.WeakKeyDictionary[Any, tuple[Any, Optional[bytes], int]] = weakref.WeakKeyDictionary()
        self._indirect: Optional[Buffer] = None
        #: The motion of the shapes that move on their own in a frame resolved over time: each shape's place a frame ago, the texture the motion
        #: pass draws into, and the table of the matrices it reads.
        self._shape_motion = webgpumotion.ShapeHistory()
        self._motion: Optional[webgpumotion.MotionTexture] = None
        self._motion_buffers: Optional[webgpumotion.MotionBuffers] = None
        #: Ambient occlusion (``ambientOcclusion``), made when the option is first on, and the frames it has been run for.
        self._occlusion: Optional[webgpuambientocclusion.WebGPUAmbientOcclusion] = None
        #: Screen-space reflections (``screenSpaceReflections``), made when the option is first on, and why this device cannot trace them.
        self._reflections: Optional[webgpureflections.WebGPUReflections] = None
        #: The reflections of the glass, the G-buffer they read, and what puts a corrected picture back under the glass.
        self._glass_reflections: Optional[webgpureflections.WebGPUReflections] = None
        self._glass_gbuffer: Optional[webgpugbuffer.GBufferTextures] = None
        self._copier: Optional[webgpuglass.Backdrop] = None
        self._reflections_reason: Optional[str] = None
        #: The one draw that applies both where the reflections and the occlusion are on and no bounce light is added between them.
        self._screen_apply: Optional[webgpuscreenapply.WebGPUScreenApply] = None
        #: Bounce light (``screenSpaceGI``), and the frame before, which it and the reflections shade with.
        self._bounce: Optional[webgpugi.WebGPUGI] = None
        self._traced_bounce: Optional[webgpuraygi.WebGPURayGI] = None
        self._frame_history: Optional[webgpuframehistory.WebGPUFrameHistory] = None
        #: Volumetric fog (``volumetricFog``), made when a frame first has it.
        self._fog: Optional[webgpufog.WebGPUFog] = None
        self._screen_frames = 0
        #: Water shaded by ray query (``rayTracedWater``), made when a frame first has some, and whether the frame being planned shades its water so.
        self._water: Optional[webgpuwater.TracedWater] = None
        self._water_traced = False
        #: Whether the frame traces its reflections, so that a mirror is reflected by the trace (whose hits have the frame's bounce light) and is no mirror view.
        self._mirrors_traced = False
        #: Why this device writes no G-buffer, or None where it can.
        self._screen_space_reason: Optional[str] = None
        self._post_buffer: Optional[Buffer] = None
        #: Whether the colour passes of the frame draw linear HDR.
        self._hdr = False
        self._no_maps: Optional[Texture] = None
        #: The point lights' cube depth array, and a one-texel one for a frame with none.
        self._cubes: Optional[Texture] = None
        self._no_cubes: Optional[Texture] = None
        #: The depth arrays of the maps the probe captures read (:meth:`plan_capture_shadows`).
        self._capture_textures: dict[str, tuple[Optional[Texture], Optional[Texture]]] = {}
        #: The ``Shadows`` blocks of a frame, a part's own for each part and one of no shadows after them.
        self._shadow_buffer: Optional[Buffer] = None
        self._shadow_stride = 0
        self._shadow_off_slot = 0
        #: The environment probe, what it was chosen from, the source chosen last and the key it was chosen at,
        #: and the textures a draw binds where there is no probe.
        self._probe: Optional[webgpuibl.Probe] = None
        self._probe_failed: Optional[webgpuibl.EnvironmentSource] = None
        #: The probe being drawn over several frames while ``_probe`` lights them.
        self._probe_build: Optional[webgpuibl.ProbeBuild] = None
        self._source: Optional[webgpuibl.EnvironmentSource] = None
        self._source_key: Optional[tuple] = None
        self._source_light: Any = None
        self._no_probe: Optional[tuple[Texture, Texture]] = None
        #: The probe the frame being planned is lit by, None for a frame lit by the analytic sky or by none.
        self._lit_by: Optional[webgpuibl.Probe] = None
        #: How transmissive draws are drawn (resolved once), the backdrop of the target's size,
        #: and the one-texel stand-in for a pass with none.
        self._transmission_mode: Optional[str] = None
        self._backdrop: Optional[webgpuglass.Backdrop] = None
        #: The back faces of the glass for a target of its size, which the glass measures its thickness against.
        self._back_faces: Optional[webgpuglass.BackFaces] = None
        #: The bitmap font's glyph quads of the frame, and the size of the part being planned.
        self._bitmap_text: Optional[webgputext.BitmapText] = None
        self._no_backdrop: Optional[Texture] = None
        self._oit: Optional[webgpuoit.Targets] = None
        #: Whether the frame draws blended surfaces in any order, and so whether the static store holds them (:meth:`storable`).
        self._any_order = False
        self._pick: Optional[webgpupick.Targets] = None
        #: The joint matrices of the skinned meshes, in one buffer; made when the first is drawn.
        self._skin: Optional[webgpuskin.SkinPalette] = None
        #: The states of the frame's draws (a LocalFog, ClipPlanes, a baked light, a fog depth for each vertex) and the buffer they are written to,
        #: and for the part being planned the LocalFogs, ClipPlanes and light grid that reach its draws, which are empty for a scene with none.
        self._states = webgpustate.StateTable()
        #: The rows of that table that the shapes of the static store have under a light grid.
        self._grid_lights = webgpugridlight.StoredGridLights(self._store, self._states)
        self._state_buffer: Optional[Buffer] = None
        #: The zones of the scene and the table of the layers that reach each draw, with its buffer.
        self._zones = webgpuzones.FrameZones()
        self._zone_states = webgpustate.StateTable(webgpuzones.ZONE_BYTES)
        self._zone_buffer: Optional[Buffer] = None
        #: The lights of the frame and the tile lists of its views (:mod:`~OpenGLContext.passes.webgpulightstore`), made with the first frame.
        self._light_store: Optional[webgpulightstore.LightStore] = None
        #: The scene's lamps as rows of the light buffer, kept from frame to frame.
        self._lamp_table = webgpuscene.LampTable(webgpushadow.light_token, webgpuwatch.Changes())
        self._lamp_facts: Optional[_LampFacts] = None
        self._lamp_objects: Optional[tuple[tuple[int, int], list[Any]]] = None
        #: Which layer of the probe each zone's environment is in, the cube each capturing zone is drawn into, the
        #: cubes the probe's arrays are made to hold, and the nodes the zones hide from the frame's camera.
        self._zone_layers: Optional[webgpuzones.ProbeLayers] = None
        self._zone_cubes: 'weakref.WeakKeyDictionary[Any, webgpugenerated.CubeTarget]' = weakref.WeakKeyDictionary()
        self._probe_capacity = 1
        self._hidden: frozenset[Any] = frozenset()
        #: What the draws of the view planned last were made of, None before the first.
        self.last_view: Optional[ViewShapes] = None
        #: The planner of the mirror views and the atlas they are drawn into; the lookups the frame's mirrors read and the last frame's (which
        #: the mirrors seen in mirror views read), the view the plan being made is of, the lookups its draws read, and the levels they may blur to.
        self._mirror_planner: Optional[Any] = None
        #: Whether the note that WebGPU does not read mirror probes has been logged.
        self._probes_noted = False
        self._mirror_guard: Optional[Any] = None
        self._atlas: Optional[webgpumirrors.Atlas] = None
        self._mirror_lookups: dict[Any, Any] = {}
        self._previous_lookups: dict[Any, Any] = {}
        self._reading_lookups: dict[Any, Any] = {}
        self._base_view: Any = None
        self._mirror_levels = 0.0
        self._incomplete: set[Any] = set()
        self._mirror_states = webgpustate.StateTable(webgpumirrors.MIRROR_BYTES)
        self._mirror_buffer: Optional[Buffer] = None
        self._mirror_cache: Optional[tuple[int, 'weakref.WeakKeyDictionary[Any, bool]']] = None
        self._stack_mirrors: list[_Planned] = []
        self._no_atlas: Optional[Texture] = None
        self._cull: Optional[np.ndarray] = None
        #: The counts of the signals of the nodes on the paths of the LOD nodes and of the zones, which say whether any of them moved or was set.
        self._level_stamp = self._changes.stamp()
        self._zone_stamp = self._changes.stamp()
        self._probe_stamp = self._changes.stamp()
        #: The layer nodes with their emitters gathered into swarms, kept while none of the emitters was edited.
        self._swarm_hold = webgpuparticles.HeldSwarms(self._changes)
        self._settled: list[_Settled] = []
        #: The walk of the scene and the shapes it has at more than one path (:meth:`find_shared`).
        self._scene_shared: tuple[Optional[list], frozenset] = (None, frozenset())
        #: What the static store's shapes cast, as arrays: the token of the set of entries it was made for, and the arrays.
        self._stored_arrays: Optional[tuple[Any, Optional[tuple[np.ndarray, np.ndarray]]]] = None
        #: The world points and box of each shadow caster, kept while the caster stays where it is (:class:`~OpenGLContext.passes.webgpushadow.CasterRows`).
        self._caster_rows = webgpushadow.CasterRows()
        #: The frame number, the store's entry of each shape found for it and the matrices asked, which the views of the frame share.
        self._frame_entries: Optional[tuple[int, dict[Any, webgpustore.Entry], list[Any]]] = None
        #: What turns the Billboards of each layer, and of the scene's own, holding what each was last turned for.
        self._facings: 'weakref.WeakKeyDictionary[Any, billboard.Facing]' = weakref.WeakKeyDictionary()
        self._bottom_facing: Optional[billboard.Facing] = None
        self._clips = clipscope.ClipPlanes()
        #: What the parts of a frame share from one frame to the next.
        self._part_state = webgpuparts.PartState()
        #: The target each generated texture is drawn into, the schedule that says which are drawn this frame, and whether
        #: the plan being made is a face of a cube, whose rows run as GL's do and whose triangles wind the other way.
        self._generated: 'weakref.WeakKeyDictionary[Any, Any]' = weakref.WeakKeyDictionary()
        self._schedule: Optional[Any] = None
        #: The scatter buffer of the target's size, the buffer of no light that other draws read, and the samples a lit draw reads it by.
        self._scatter: Optional[webgpuscatter.ScatterTargets] = None
        #: The scatter targets drawn last, which the glass drawn after the corrections reads.
        self._scattered: Optional[webgpuscatter.ScatterTargets] = None
        self._no_scatter: Optional[Texture] = None
        self._scatter_samples: Optional[Buffer] = None
        #: The picks the GPU has not finished, oldest first.
        self._pick_batches: list[_PickBatch] = []
        #: Whether the frame being planned has pointer events, so that its draws carry their paths.
        self._picking = False
        #: Whether this frame's shadows are traced (``rayTracedShadows`` on a device with ray queries), what the rays of
        #: a frame meet, the block traced shadows are drawn with, and the lights of the main view that cast.
        self._traced = False
        self._scene_rays: Optional[webgpurays.FrameRays] = None
        self._proxy_shapes = rayproxy.ProxyShapes()
        #: Whether this frame's traced shadows have the store's figures in the ray scene (``rayTracedFigures``), and what poses them there.
        self._traced_figures = False
        self._figure_rays: Optional[webgpurayfigures.FigureRays] = None
        #: Whether the material of each ``Mapping`` block seen lets light through, kept for the frames after.
        self._through: dict[bytes, bool] = {}
        self._rays: Optional[webgpurayshadows.RayShadows] = None
        self._ray_mask = 0
        #: Whether the context has the ``weather`` option on, which compiles the wet surface into the lit pipelines.
        self._weathered = False

    def weather_block(self, walked: Any) -> bytes:
        """The ``weather`` words of the frame block: the scene's ``Weather`` where the context has the option on, else zeros."""
        from OpenGLContext.events import systemtime  # noqa: PLC0415 kept with its use

        found = webgpuweather.weather_of(walked.layers) if self._weathered else None
        return webgpuweather.frame_block(found, systemtime.systemTime())

    def lit_program(self, device: Device, vertex: str, fragment: Optional[str] = None, tabled: bool = False, traced: bool = False) -> SourceProgram:
        """The lit surface's program with the entry points named, in the variant this pass's device takes for draws that are ``tabled`` and trace shadows (``traced``)."""
        return slang.module_program(device, LIT_MODULE, vertex=vertex, fragment=fragment,
                                    defines=lit_defines(self._layers_bound, self._depth_loads, traced, tabled))

    # -- the frame ----------------------------------------------------------
    @staticmethod
    def traced_shadows(context: Any, device: Device) -> bool:
        """Whether the frames of ``context`` on ``device`` trace their shadows."""
        return (device.ray_queries
                and renderoptions.flag(context, 'rayTracedShadows', renderoptions.env_flag_once('OPENGLCONTEXT_RAY_SHADOWS', False))
                and renderoptions.flag(context, 'shadows', renderoptions.env_flag_once('OPENGLCONTEXT_SHADOWS', True)))

    def traced_figures(self, context: Any) -> bool:
        """Whether the traced shadows of ``context``'s frames have the static store's figures in the ray scene: none once posing them failed."""
        return (renderoptions.flag(context, 'rayTracedFigures', renderoptions.env_flag_once('OPENGLCONTEXT_RAY_FIGURES', True))
                and (self._figure_rays is None or not self._figure_rays.failed))

    @staticmethod
    def traced_reflections(context: Any, device: Device) -> bool:
        """Whether the frames of ``context`` on ``device`` trace their reflections."""
        return (webgpurayreflections.supported(device)
                and renderoptions.flag(context, 'rayTracedReflections',
                                       renderoptions.env_flag_once('OPENGLCONTEXT_RAY_REFLECTIONS', False)))

    @staticmethod
    def traced_occlusion(context: Any, device: Device) -> bool:
        """Whether the frames of ``context`` on ``device`` trace their ambient occlusion."""
        return device.ray_queries and renderoptions.flag(context, 'rayTracedOcclusion',
                                                         renderoptions.env_flag_once('OPENGLCONTEXT_RAY_OCCLUSION', False))

    @staticmethod
    def traced_water(context: Any, device: Device) -> bool:
        """Whether the frames of ``context`` on ``device`` shade their water by ray query."""
        return webgpuwater.supported(device) and renderoptions.flag(
            context, 'rayTracedWater', renderoptions.env_flag_once('OPENGLCONTEXT_RAY_WATER', False))

    @staticmethod
    def traced_gi(context: Any, device: Device) -> bool:
        """Whether the frames of ``context`` on ``device`` trace their bounce light."""
        return webgpurayreflections.supported(device) and renderoptions.option_flag(context, 'rayTracedGI')

    def scene_rays(self, device: Device) -> webgpurays.FrameRays:
        """What the rays of a frame meet, made when a frame first traces any."""
        if self._scene_rays is None:
            alpha = renderoptions.ray_alpha_mode()
            self._scene_rays = webgpurays.FrameRays(device, white=self.white(device), alpha_tests=alpha != 'off', alpha_thinned=alpha in ('thinned', 'coarse'),
                                                    joined=renderoptions.env_flag_once('OPENGLCONTEXT_RAY_JOIN', True))
        return self._scene_rays

    def upload_rays(self, device: Device, planned: '_Planned') -> None:
        """The ray scene of the frame: the triangle meshes that are not posed or waved by their vertex stage (:func:`_rays_meet`).

        The casters are placed for the rays of shadows, and where the frame's reflections or occlusion are traced,
        the opaque surfaces for those, with the material each is drawn with where reflections show it.
        """
        main = (planned.stack or [planned])[0]
        rays = self.scene_rays(device)
        # The shapes made into lights (emissiveLights) cast no shadow of those lights.
        threshold = self.lamp_threshold(self.context)
        single: Iterable[webgpurays.Caster] = (
            (draw.mesh, world, _caster_material(draw), _emits(draw) and _tail_glows(draw.tail, threshold))
            for draw in main.loose_casters if _rays_meet(draw) for world in _placed_worlds(draw))
        stored = main.stored
        materials = bool(main.traced_reflections or main.traced_gi or main.water_draws)
        # The shapes that moved lately are placed from columns whose places the frame writes, the others by the token's frames: a move changes no token.
        # Layer nodes that cast (instanced tree meshes) stand in the ray scene as proxy meshes, placed once for as long as their near set is the same,
        # and the shapes under RayProxy nodes for as long as each is drawn the same at the same place.
        proxies = [found for drawer, path in main.proxy_casters if (found := drawer.ray_proxies(path)) is not None]
        stand_ins = main.ray_proxies
        # The fixed placements are in parts: each shape of the store by itself, so that a tile that arrives or leaves is the work of its own shapes.
        others = (_ProxyPlaces(stand_ins), materials, *proxies)
        if self._ray_others is None or self._ray_others[0] != others:
            self._ray_others = (others, _OthersKey())
        fixed = webgpurays.Fixed.in_parts(
            (self._store.generation, self.stored_token(main, 'rays', _IN_RAYS), threshold, *others),
            functools.partial(_ray_parts, stored, proxies, stand_ins, materials, self._ray_others[1], threshold))
        # Shapes drawn as one instanced batch are held apart, as columns of their places.
        batched = ((batch.mesh, world, None, bool(glows)) for batch in main.crowd_casters if batch.skin is None
                   for world, glows in zip(batch.worlds, batch.glows(threshold), strict=True))
        seen: Optional[Iterable[tuple[Any, np.ndarray, Optional[webgpurays.HitMaterial]]]] = None
        if materials:
            seen = _reflected(main, self._states, stored=False)
        elif main.traced_occlusion:
            seen = ((mesh, world, None) for mesh, world, material in _reflected(main, self._states, stored=False) if not material.glass)
        figures, posed = self.posed_rays(device, main, rays)
        refit = ((), ()) if posed is None else (posed.refitted, posed.rebuilt)
        rays.loading(self._loading, unbounded=webgpuquality.read_back(self.context))
        rays.update(itertools.chain(single, batched), seen, fixed, self.moved_rays(main, materials, seen is not None, figures, posed, threshold), refit)
        if rays.scene.pending or rays.waiting:
            self._rays_behind = self._frames
            self.request_redraw()
        if self._traced:
            if self._rays is None:
                self._rays = webgpurayshadows.RayShadows(rays)
            self._depth_lights = min(max(int(renderoptions.number(self.context, 'rayTracedMaskLights', renderoptions.env_number_once(
                'OPENGLCONTEXT_RAY_MASK_LIGHTS', webgpurayshadows.MASK_LIGHTS))), 0), webgpurayshadows.MASKED_LIGHTS)
            self._select_share = self._quality.number(self.context, 'sampleLightsShare', 1)
            self._rays.update(self._ray_mask, self._frames - self._sample_origin, self._translucent(main), renderoptions.ray_alpha_mode() == 'coarse', self._depth_lights,
                              shared=self._select_share > 1, nearest=self._quality.flag(self.context, 'sampleLightsNearest', False))

    def posed_rays(self, device: Device, main: '_Planned', rays: webgpurays.FrameRays
                   ) -> tuple[list[webgpustore.Entry], Optional[webgpurayfigures.Posed]]:
        """The figures of the static store a frame whose figures are in the ray scene poses there (:func:`_traced_figure`), and their posed geometries,
        written for the frame; none where the frame's figures are in the maps.  A failure to pose them leaves them to the maps from the next frame on."""
        if not self._traced_figures:
            return [], None
        figures = self.ray_figures(main)
        if not figures:
            return [], None
        if self._figure_rays is None or self._figure_rays.scene is not rays.scene:
            self._figure_rays = webgpurayfigures.FigureRays(device, rays.scene)
        posed = self._figure_rays.pose(figures, self.skin_palette())
        if posed is None:
            self.request_redraw()
            return [], None
        return figures, posed

    def moved_rays(self, main: '_Planned', materials: bool, shown: bool, figures: Sequence[webgpustore.Entry] = (),
                   posed: Optional[webgpurayfigures.Posed] = None, threshold: float = 0.0) -> Optional[webgpurays.Moved]:
        """The shapes of the static store that moved lately, as the ray scene places them: each one's mesh and material are the same while the set of them is, and its place is a row of the store's column.

        ``materials`` says that reflections show each with its material, ``shown`` that rays that are not shadows meet them at all.  The
        ``figures`` follow them, each a caster of its geometry of ``posed``.  A shape that glows at ``threshold`` casts no shadow of the lights of
        glowing shapes.
        """
        moving = [entry for entry in self.moving_entries(main) if entry.static.rays]
        if not moving and posed is None:
            return None
        store = self._store
        geometries = () if posed is None else tuple(posed.geometries)
        token = (store.generation, tuple(map(id, moving)), tuple(map(id, figures)), geometries, materials, shown, threshold)  # noqa: OGC131 the plan holds the entries
        held = self._moving_slots
        if held is None or held[0] != token:
            held = self._moving_slots = (token, webgpustore.columns_of([*moving, *figures]))
        slots = held[1]

        def entries() -> list[webgpurays.MovedEntry]:
            found = []
            for entry in moving:
                static = entry.static
                if entry.seen is None and (static.cutout or (shown and materials)):
                    entry.seen = webgpurays.HitMaterial(static.tail, static.mapping, static.resources, glass=static.glass)
                found.extend([webgpurays.MovedEntry(static.mesh, bool(static.casts), entry.seen if static.cutout else None, entry.seen if materials else None,
                                                    glows=not static.through and _tail_glows(static.tail, threshold),
                                                    seen=not static.through or bool(static.glass and materials))] * len(entry.columns))
            for entry, geometry in zip(figures, geometries, strict=True):
                static = entry.static
                if entry.seen is None and static.cutout:
                    entry.seen = webgpurays.HitMaterial(static.tail, static.mapping, static.resources, glass=static.glass)
                found.append(webgpurays.MovedEntry(static.mesh, True, entry.seen if static.cutout else None, None, posed=geometry))
            return found

        return webgpurays.Moved(token, entries, lambda: store.worlds_at(slots))

    def _translucent(self, main: '_Planned') -> bool:
        """Whether a surface of the frame has diffuse transmission, which the shadow mask then traces the light's side of.

        What the static store holds is looked at when its shapes change, the other draws each frame.
        """
        stored = self.stored_token(main, 'through', lambda entry: self._lets_light_through(entry.static.mapping))
        return bool(stored) or any(self._lets_light_through(draw.mapping) for draw in main.draws_of_shapes)

    def _lets_light_through(self, mapping: Optional[bytes]) -> bool:
        """Whether the material of the ``Mapping`` block ``mapping`` has diffuse transmission, kept for the next time it is asked."""
        if mapping is None:
            return False
        known = self._through.get(mapping)
        if known is None:
            known = self._through[mapping] = webgpurays.transmission_word(mapping) != 0
        return known

    def ray_proxy_statics(self, device: Device, walked: Any) -> list[tuple[_Static, np.ndarray]]:
        """The shapes under the walk's ``RayProxy`` nodes that are triangle meshes, each with what it is drawn with and its place in the world."""
        found = []
        for shape, shape_path in self._proxy_shapes.of(walked.ray_proxies):
            static = self.static_for(device, shape)
            if static is not None and static.kind == 'mesh' and static.skin is None and static.wave is None:
                # The path's cached matrix, the same array until a transform above the shape is set.
                found.append((static, shape_path.transformMatrix()))
        return found

    def traced_frame(self, device: Device, plan: '_Planned') -> webgpurayreflections.TracedFrame:
        """What the reflections of the main view ``plan`` are traced with."""
        irradiance, prefilter, _table, sampler = self.environment_probe(device, self._lit_by)
        assert self._zone_buffer is not None and self._light_store is not None
        return webgpurayreflections.TracedFrame(
            self.scene_rays(device), plan.frame_block, self._ray_mask, irradiance, prefilter, sampler, self._zone_buffer,
            self._light_store.lights, self._frames - self._sample_origin, self._light_store.tiles, plan.view_lights.rows)

    def __call__(self, context: Any) -> bool:
        """Draw the context's frame; False where there was none to draw.

        A device the driver took away is replaced by the window system, and the frame being drawn when it went is dropped.
        """
        device = context.windowsystem.liveDevice()
        if device is None:
            return False
        self._crowd_rows.advance()
        try:
            return self.draw_frame(context, device)
        except Exception as err:
            if device.lost is None:
                raise
            log.warning('a frame was dropped as the device was lost: %s', err)
            return False

    def draw_frame(self, context: Any, device: Device) -> bool:
        """The frame of ``context`` drawn on ``device``, the window system's device."""
        system = context.windowsystem
        if device is not self._device:
            self._forget(device)
        if device is not self._fitted:
            self._fit(device)
        self._layered = False
        self._traced = self.traced_shadows(context, device)
        self._traced_figures = self._traced and self.traced_figures(context)
        self._weathered = webgpuweather.enabled(context)
        self._ray_mask = 0
        if self._first_load.take():
            self.restart_histories()
        # Lights are merged where there are lamps and no traced shadows: with them a pixel shades a selection, whose cost does not follow the number.
        unmerged = self._traced or self.lamp_threshold(context) <= 0.0
        self._quality.begin(context, device, None if self._temporal is None else self._temporal.driver, loading=self.unmade() > 0,
                            without=({'emissiveMergeDistance'} if unmerged else set()) | (set() if self._levelled else {'levelDetail'}))
        planned = self.prepare(context)
        self._hdr = planned.bloom
        # Read by the developer overlay.
        context.renderStats = self.stats
        self.stats.qualityRung = self._quality.rung
        self.stats.renderScale = 1.0 if self._temporal is None else float(self._temporal.driver.plan.effective_scale)
        self.upload(device, planned)
        if self._traced or (planned.stack or [planned])[0].traces_surfaces:
            self.upload_rays(device, planned)
            self.note_loading(planned)
        frame = FrameList(device.begin_frame())
        self._quality.start(frame)
        self.bin_lights(device, frame, planned)
        self.begin_sight(device, frame, planned.stack or [planned])
        maps = self.shadow_maps(device, planned.shadows)
        cubes = self.shadow_cubes(device, planned.shadows)
        self.layer_draw_counts = [sum(len(each) if isinstance(each, _CasterRun) else 1 for each in layer_draws) for layer_draws in planned.layer_draws]
        self.shadow_passes_drawn = planned.layer_kept.count(False) if planned.layer_kept else len(planned.layer_draws)
        mapped = len(planned.shadows.layers) if planned.shadows is not None else 0
        own = planned.capture_maps
        if own:
            del self.layer_draw_counts[own[0][0]:]
            self.shadow_passes_drawn = planned.layer_kept[:own[0][0]].count(False)
        stack = planned.stack or [planned]
        every = planned.generated_plans + stack
        if self._layered:
            self.compute_nodes(frame, [*planned.layer_draws, *(plan.draws for plan in every)])
        for index, layer_draws in enumerate(planned.layer_draws):
            if planned.layer_kept and planned.layer_kept[index]:
                continue
            if not own or index < own[0][0]:
                drawn_into, layer = (maps, index) if index < mapped else (cubes, index - mapped)
            else:
                start, capture_maps, layered, capture_cubes = next(each for each in reversed(own) if index >= each[0])
                at = index - start
                drawn_into, layer = (capture_maps, at) if at < layered else (capture_cubes, at - layered)
            with begin_pass(frame, None, drawn_into, depth_layer=layer) as encoder:
                self.encode(device, encoder, layer_draws, len(every) + index, self.pass_reads(None, maps, cubes)._replace(atlas=None), self.pass_state(hdr=False))
        timed = False
        timer = self._mirror_timer
        for plan in planned.generated_plans:
            assert plan.capture is not None
            if plan.tile is not None:
                if timer is not None and timer.idle and not timed:
                    # The first mirror view of the frame, and everything after it that is a mirror view, is one measurement.
                    frame.stamp(timer, 0)
                    timed = True
                self.encode_mirror_view(device, frame, plan, maps, cubes)
                continue
            _node, held, face = plan.capture
            reads = self.pass_reads(plan, *(plan.own_maps or (maps, cubes)))._replace(atlas=None)
            state = self.pass_state(hdr=plan.hdr)
            first = True
            for step in plan.steps:
                if step.kind == 'weighted':
                    targets = held.oit_targets()
                    with begin_pass(frame, targets.accumulated, held.depth, clear=webgpuoit.CLEAR, keep_depth=True,
                                    extra_colors=(targets.weights,)) as encoder:
                        self.encode(device, encoder, step.draws, plan.frame_slot, reads, state)
                    targets.compose(frame, held.color, face or 0)
                else:
                    # A SimpleBackground has no draws: it is the colour the drawing starts as, as it is the frame's.
                    with begin_pass(frame, held.color, held.depth, clear=(*plan.clear[:3], 1.0) if first else None, color_layer=face or 0,
                                    keep_depth=not first) as encoder:
                        self.encode(device, encoder, step.draws, plan.frame_slot, reads, state)
                first = False
            if face is None or face == 5:
                held.record(frame)
            if plan.convolve is not None and self._probe is not None:
                webgpuibl.convolve_cube(device, self._probe, held.color, plan.convolve, frame)
        for target in list(self._generated.values()):
            if isinstance(target, webgpugenerated.PictureTarget):
                target.refresh(frame)
        if timed and timer is not None:
            frame.stamp(timer, 1)
            frame.resolve(timer, self._mirror_tag)
        if self._temporal is not None:
            self._temporal.start_timing(frame)
        scene = None
        if planned.scene_size is not None:
            assert self._temporal is not None
            scene = self._temporal.targets(planned.scene_size, system.depth.format)
        chain = self.bloom_chain(device, system.color.width, system.color.height, scene is None) if planned.bloom else None
        if scene is not None:
            target, depth = scene.color, scene.depth
        else:
            target, depth = system.color, system.depth
            if chain is not None:
                assert chain.scene is not None
                target = chain.scene
        prepassed = self.prepasses(device, stack)
        self._drawn_into = (target, depth, scene is not None)
        # A frame has one environment, as desktop GL's does: that of the last part drawn that has one.
        self._lit_by = next((plan.probe for plan in reversed(stack) if plan.probe is not None), None)
        mask = self.encode_prepass(device, frame, stack[0], depth, maps, cubes) if prepassed else None
        first = True
        # The screen-space and traced corrections read the surfaces a pixel shows and are added to its colour, so what lets
        # light through is drawn over the corrected picture: its steps wait until the corrections are made.
        corrects = len(stack) == 1 and planned.screen_space
        later: list[int] = []
        for plan in stack:
            reads = self.pass_reads(plan, maps, cubes)
            rect = self.part_rect(plan, target)
            if plan.fill:
                with begin_pass(frame, target, depth, clear=stack[0].clear if first else None,
                                keep_depth=not first, rect=rect) as encoder:
                    self.encode_fill(device, encoder, plan.frame_slot)
                first = False
            if plan.part is not None and plan.part.layer is not None and plan.part.layer.first and not plan.part.layer.bottom:
                # A layer above the bottom of the stack clears the depth where it is drawn.
                self.reset_depth(device, frame, depth, rect)
            if plan.scatter_draws:
                scattered = self.scatter_targets(device, target.width, target.height)
                with begin_pass(frame, scattered.color, scattered.depth, clear=(0.0, 0.0, 0.0, 0.0), rect=rect) as encoder:
                    self.encode(device, encoder, plan.scatter_draws, plan.frame_slot, reads, self.pass_state(scattering=True))
                self._scattered = scattered
                reads = reads._replace(scatter=scattered.color)
            for index, step in enumerate(plan.steps):
                if step.through and corrects:
                    later.append(index)
                    continue
                reads = self.encode_step(device, frame, plan, index, target, depth, reads, rect,
                                         stack[0].clear if first else None, prepassed or not first, prepassed, mask, opening=first)
                first = False
        self.encode_sight(device, frame, stack, target, depth, maps, cubes)
        gbuffer = self.encode_gbuffer(device, frame, planned, depth, maps, cubes, prepassed=prepassed) if planned.screen_space else None
        self.encode_water(device, frame, planned, target, depth, mask, None if gbuffer is None else gbuffer.surface, webgpuwater.options_of(context))
        corrected = None
        if gbuffer is not None:
            corrected = self.encode_screen_space(context, device, frame, planned, target, depth, gbuffer)
        else:
            self.release_screen_space(keep_gbuffer=prepassed)
        if later:
            corrected = self.encode_through(context, device, frame, stack[0], later, corrected, target, depth, maps, cubes, prepassed, mask)
        unfogged = None
        if planned.fog is not None:
            unfogged = corrected if corrected is not None else target
            corrected = self.encode_fog(device, frame, planned, unfogged, depth, maps, cubes)
        elif self._fog is not None:
            self._fog.release()
            self._fog = None
        picks = self.pick_targets(device, target.width, target.height) if planned.pick_events and self._can_pick else None
        reading = None
        if picks is not None:
            drawn_first = True
            for plan in stack:
                part = plan.part
                if part is not None and part.layer is not None and not part.layer.plan.pickable:
                    continue    # a layer that is not pickable writes no ids, so a pick passes through it
                rect = self.part_rect(plan, target)
                if part is not None and part.layer is not None and part.layer.first and not part.layer.bottom:
                    self.reset_depth(device, frame, picks.z, rect)
                with begin_pass(frame, picks.ids, picks.z, clear=(float(webgpupick.NOTHING),) * 4 if drawn_first else None,
                                extra_colors=(picks.depth,), keep_depth=not drawn_first, rect=rect) as encoder:
                    self.encode(device, encoder, plan.pick_draws, plan.frame_slot, self.pass_reads(None, maps, cubes), self.pass_state())
                drawn_first = False
            if drawn_first:
                with begin_pass(frame, picks.ids, picks.z, clear=(float(webgpupick.NOTHING),) * 4, extra_colors=(picks.depth,)):
                    pass
            reading = picks.copy_out(frame, [webgpupick.pick_point(event) for event in planned.pick_events])
        if chain is not None:
            shown = None
            bright: Optional[Texture] = None
            if scene is not None:
                assert self._temporal is not None
                from OpenGLContext.passes.bloom import BloomPass
                glow = (chain.bright, BloomPass.THRESHOLD) if planned.glow and chain.storage else None
                shown = self._temporal.resolve(frame, scene, corrected, self.encode_motion(device, frame, planned, depth, maps, cubes), glow=glow)
                bright = self._temporal.glowed if shown is not None else None
                if self._skin is not None:
                    self.motion_buffers(device).keep(frame, self._skin)
            if self._temporal is not None:
                self._temporal.stop_timing(frame)
            image = shown or corrected or (scene.color if scene is not None else chain.scene)
            self.remember_frame(frame, planned, image, unfogged)
            self.encode_bloom(device, frame, chain, system.color, planned, image, bright)
        self.encode_overlay(context, frame, system.color)
        self.end_sight(frame, (planned.stack or [planned])[0])
        if self._frames % GROUP_FRAMES == 0:
            self.let_go_groups()
        self._quality.stop(frame, 1.0 if self._temporal is None else self._temporal.driver.plan.effective_scale)
        frame.play()
        device.submit(frame.frame)
        gcpacing.collect_between_frames()
        self.remember_shadows(planned)
        if reading is not None and picks is not None:
            self.queue_picks(context, reading, planned, picks.size)
        elif planned.pick_events:
            # A device that cannot make the pick targets finds nothing under the pointer.
            self.queue_picks(context, webgpupick.PickRead(None, [False] * len(planned.pick_events)), planned, (target.width, target.height))
        self.deliver_ready_picks(context)
        self.ask_for_convergence(context)
        context.presentFrame()
        return True

    def encode_step(self, device: Device, frame: Frame, plan: '_Planned', index: int, target: Texture, depth: Texture, reads: PassReads,
                    rect: Optional[tuple[int, int, int, int]], clear: Optional[tuple], keep_depth: bool,
                    prepassed: bool, mask: Optional[Texture], opening: bool = False) -> PassReads:
        """Record step ``index`` of the colour passes of ``plan`` into ``target`` and ``depth``, reading ``reads``; what the step after it reads.

        ``clear`` is the colour the pass starts from, None to keep what the target holds, ``prepassed`` whether the depth of
        the opaque surfaces is in ``depth`` already, ``mask`` the shadows traced for them, and ``opening`` whether this is the
        first pass into ``target``, which draws the prepassed surfaces and their G-buffer.
        """
        step = plan.steps[index]
        if step.kind == 'backdrop':
            backdrop = self.backdrop_for(device, target.width, target.height, webgpuglass.backdrop_format(target.format))
            backdrop.record(frame, target)
            glass = plan.steps[index + 1].draws if index + 1 < len(plan.steps) else []
            back_faces = self.encode_back_faces(device, frame, plan, glass, target, rect, reads)
            return reads._replace(backdrop=backdrop.texture, back_faces=None if back_faces is None else back_faces.color)
        if step.kind == 'weighted':
            targets = self.oit_targets(device, target.width, target.height)
            with begin_pass(frame, targets.accumulated, depth, clear=webgpuoit.CLEAR, keep_depth=True,
                            extra_colors=(targets.weights,), rect=rect) as encoder:
                self.encode(device, encoder, step.draws, plan.frame_slot, reads, self.pass_state())
            targets.compose(frame, target)
            return reads
        sampling = step.kind == 'sampled'
        read = reads._replace(depth=depth if sampling else None, mask=mask, sampled=self._sampled_prepass if prepassed else None,
                              second=self._shadow_mask.second if mask is not None and self._shadow_mask is not None else None)
        masking = prepassed and self._traced
        selecting = masking and plan.view_lights.selects
        state = self.pass_state(over_prepass=prepassed, masking=masking, past_mask=masking and self.traced_past_mask,
                                selecting=selecting)
        draws = _over_prepass(step.draws) if prepassed else step.draws
        lit = [each for each in draws if each.prepassed and each.kind == 'mesh'] if prepassed and opening else []
        if lit:
            # The surfaces the prepass drew are drawn in a pass of their own, which writes the G-buffer; what is drawn
            # ahead of the last of them is in the pass before it and the rest, with what blends over them, after.
            last = max(at for at, each in enumerate(draws) if each.prepassed and each.kind == 'mesh')
            before = [each for each in draws[:last] if not (each.prepassed and each.kind == 'mesh')]
            after = [each for each in draws[last + 1:]]
        else:
            before, after = draws, []
        with begin_pass(frame, target, depth, clear=clear, keep_depth=keep_depth, rect=rect, depth_read_only=sampling) as encoder:
            self.encode(device, encoder, before, plan.frame_slot, read, state, backwards=prepassed)
        if lit:
            self.encode_lit_gbuffer(device, frame, plan, target, depth, lit, read, rect, state, True)
            if after:
                with begin_pass(frame, target, depth, clear=None, keep_depth=True, rect=rect) as encoder:
                    self.encode(device, encoder, after, plan.frame_slot, read, state, backwards=prepassed)
        return reads

    def encode_through(self, context: Any, device: Device, frame: Frame, plan: '_Planned', steps: list[int], corrected: Optional[Texture],
                       target: Texture, depth: Texture, maps: Texture, cubes: Texture, prepassed: bool,
                       mask: Optional[Texture]) -> Optional[Texture]:
        """Record the ``steps`` of ``plan`` that draw what lets light through, over the corrected picture.

        ``corrected`` is put back into ``target``, which the glass then refracts and the blended surfaces cover; what
        follows reads ``target``, so no other corrected picture is returned.  Where the frame has reflections, those of
        the glass are made once it is drawn.
        """
        copier: Optional[webgpuglass.Backdrop] = None
        if corrected is not None:
            copier = self.copier_for(device, target)
            copier.copy_to(frame, corrected, target)
        reads = self.pass_reads(plan, maps, cubes)._replace(scatter=self._scattered.color if plan.scatter_draws and self._scattered is not None else None)
        rect = self.part_rect(plan, target)
        for index in steps:
            reads = self.encode_step(device, frame, plan, index, target, depth, reads, rect, None, True, prepassed, mask)
            if plan.screen_space_options[1] and index and plan.steps[index - 1].kind == 'backdrop':
                reflected = self.encode_glass_reflections(context, device, frame, plan, plan.steps[index].draws, target, depth, reads)
                copier = copier or self.copier_for(device, target)
                copier.copy_to(frame, reflected, target)
        return None

    def copier_for(self, device: Device, target: Texture) -> webgpuglass.Backdrop:
        """What writes a corrected picture back over ``target``, made again when its size or format changes."""
        size = (target.width, target.height)
        if self._copier is None or self._copier.size != size or self._copier.format != target.format:
            self._copier = webgpuglass.Backdrop(device, *size, target.format)
        return self._copier

    def encode_glass_reflections(self, context: Any, device: Device, frame: Frame, plan: '_Planned', glass: Sequence[_Draw], target: Texture,
                                 depth: Texture, reads: PassReads) -> Texture:
        """``target`` with the reflections of the ``glass`` just drawn into it: the pass's reflections over a G-buffer of the glass alone.

        The glass is drawn again at the depth it wrote, so what each pane shows of the environment is replaced by what its
        reflected ray meets, as an opaque surface's is.
        """
        size = (depth.width, depth.height)
        if self._glass_gbuffer is None or self._glass_gbuffer.size != size:
            self._glass_gbuffer = webgpugbuffer.GBufferTextures(device, size)
        gbuffer = self._glass_gbuffer
        gbuffer.written += 1
        state = self.pass_state(gbuffering=True, weighing=plan.traced_reflections)
        with begin_pass(frame, gbuffer.diffuse_colour, depth, clear=(0.0, 0.0, 0.0, 0.0), extra_colors=gbuffer.attachments[1:],
                        depth_read_only=True) as encoder:
            self.encode(device, encoder, list(glass), plan.frame_slot, reads, state)
        assert self._frame_history is not None
        if self._glass_reflections is None:
            self._glass_reflections = webgpureflections.WebGPUReflections(device, self._frame_history)
        corrected, _specular = self._glass_reflections.apply(
            frame, target, depth, gbuffer, plan.clip_projection, plan.model_view,
            float(renderoptions.option_number(context, 'ssrMaxRoughness')), number=self._screen_frames - 1,
            traced_frame=self.traced_frame(device, plan) if plan.traced_reflections else None,
            share=self._quality.number(context, 'rayTracedReflectionShare', 1), unjittered=plan.projection)
        return corrected

    def unmade(self) -> int:
        """How many shapes, levels of detail and ray structures are still to be made."""
        rays = self._scene_rays
        pending = 0 if rays is None else rays.scene.pending + rays.waiting
        return self._unbuilt + self._levels.warming + pending

    def rays_settling(self) -> bool:
        """Whether what the frame's rays meet is still being made: shapes the pass has not made, which the ray scene has not been given, or ray structures."""
        rays = self._scene_rays
        return rays is not None and bool(self.unmade())

    def ask_for_convergence(self, context: Any) -> None:
        """Tell the context how many more frames a still camera wants for the history to converge, and how many shapes and ray structures are still to be made; ask for the next frame if either is more than 0."""
        rays = self._scene_rays
        pending = 0 if rays is None else rays.scene.pending + rays.waiting
        preparing = getattr(context, 'notePreparing', None)
        if preparing is not None:
            preparing(self.unmade())
        wanted = self._temporal.converging() if self._temporal is not None else 0
        if self._first_load.due:
            wanted = max(wanted, 1)
        if self._occlusion is not None:
            wanted = max(wanted, self._occlusion.converging)
        if self._reflections is not None:
            wanted = max(wanted, self._reflections.converging)
        if self._glass_reflections is not None:
            wanted = max(wanted, self._glass_reflections.converging)
        if self._probe_grid is not None:
            wanted = max(wanted, self._probe_grid.frames_to_settle(self._probe_paths))
        if self._traced_bounce is not None:
            wanted = max(wanted, self._traced_bounce.converging)
        if self._bounce is not None:
            wanted = max(wanted, self._bounce.converging)
        note = getattr(context, 'noteConvergence', None)
        if note is not None:
            note(wanted)
        if wanted > 0 or pending > 0:
            trigger = getattr(context, 'triggerRedraw', None)
            if trigger is not None:
                trigger(0)

    def remember_shadows(self, planned: '_Planned') -> None:
        """Record what the shadow maps of the frame just submitted hold."""
        pending = planned.shadow_pending
        if pending is None:
            return
        lit_by, made_of, made, plan, block, blocks, keys, maps, cubes = pending
        memory = self._shadow_memory
        memory.shadowed()
        mapped = len(plan.layers)
        if plan.layers:
            memory.commit('maps', maps, keys[:mapped])
        if plan.faces:
            memory.commit('cubes', cubes, keys[mapped:])
        memory.last = webgpushadow.KeptShadows(lit_by, made_of, plan, block, blocks, keys)
        memory.casters = made

    @staticmethod
    def part_rect(plan: '_Planned', target: Texture) -> Optional[tuple[int, int, int, int]]:
        """The rectangle of ``target`` the plan's part is drawn into, from the lower left, or None for a plan that draws the whole of it."""
        part = plan.part
        if part is None:
            return None
        rect = tuple(int(each) for each in part.rect)
        return None if rect == (0, 0, target.width, target.height) else cast(tuple[int, int, int, int], rect)

    def encode_mirror_view(self, device: Device, frame: Frame, plan: '_Planned', maps: Texture, cubes: Texture) -> None:
        """Draw a mirror view into its tile of the atlas: the tile and its gutter cleared to nothing, then the plan's draws within the tile.

        The first view of a frame copies the atlas aside when a mirror seen in a mirror view will read it, and the last makes the blurred levels.
        The mirrors in a mirror view read the copy: a pass may not read the texture it draws into.
        """
        atlas = self._atlas
        assert atlas is not None and plan.tile is not None
        if plan.keep_atlas:
            atlas.keep(frame)
        atlas.clear(frame, plan.tile)
        reads = self.pass_reads(plan, maps, cubes)._replace(atlas=atlas.kept)
        traced = self._traced and renderoptions.env_flag_once('OPENGLCONTEXT_MIRROR_RAYS', True)
        state = self.pass_state(hdr=True, traced=traced)
        for step in plan.steps:
            draws = step.draws
            # Where each fragment traces rays, the surfaces of the static store that are not masked have their depth written first, so
            # that each pixel is shaded once, by the draw that shows.
            primed = [each for each in draws if each.run_key is not None and not each.cutout] if traced else []
            if primed:
                with frame.render_pass(None, atlas.depth, clear=None, keep_depth=True) as encoder:
                    encoder.set_area(*plan.tile)
                    self.encode(device, encoder, primed, plan.frame_slot, reads, state._replace(depth_only=True))
                for each in primed:
                    each.prepassed = True
                draws = _over_prepass(draws)
                # The surfaces the prepass drew are drawn in a pass of their own that does not write the depth; what is drawn ahead of the
                # last of them is in the pass before it, and the rest after.
                last = max(index for index, each in enumerate(draws) if each.prepassed)
                passes = [(1, [each for each in draws[:last] if not each.prepassed], False),
                          (2, [each for each in draws if each.prepassed], True), (1, draws[last + 1:], False)]
            else:
                passes = [(0, draws, False)]
            for primed_state, those, read_only in passes:
                if not those:
                    continue
                with frame.render_pass(atlas.color, atlas.depth, clear=None, keep_depth=True, depth_read_only=read_only) as encoder:
                    encoder.set_area(*plan.tile)
                    self.encode(device, encoder, those, plan.frame_slot, reads, state._replace(primed=primed_state))
        if plan.mipmap_atlas:
            atlas.mipmap(frame)

    def atlas_texture(self, device: Device, reads: PassReads) -> Texture:
        """The atlas ``reads`` names, or a one texel stand-in where there is none."""
        if reads.atlas is not None:
            return reads.atlas
        if self._no_atlas is None:
            self._no_atlas = device.create_texture(1, 1, webgpumirrors.FORMAT, TextureUsage.SAMPLED)
            self._groups.clear()
        return self._no_atlas

    def encode_fill(self, device: Device, encoder: RenderPassEncoder, frame_slot: int) -> None:
        """Draw the fill colour of the frame block ``frame_slot`` and the far depth over the area the pass draws into."""
        from OpenGLContext.windowsystem.devicewindow import COLOR_FORMAT, DEPTH_FORMAT

        color = HDR_FORMAT if self._hdr else COLOR_FORMAT
        key = ('fill', color)
        if key not in self._pipelines:
            self._pipelines[key] = device.create_pipeline(pipelines.description(
                pipelines.OVERWRITE_DEPTH, program=self.lit_program(device, 'depth_reset_vertex', 'fill_fragment', traced=self._traced),
                bind_groups=(FRAME_GROUP,), color_format=color, depth_format=DEPTH_FORMAT))
        pipeline = self._pipelines[key]
        frames = self._frame_buffer
        assert frames is not None
        encoder.set_pipeline(pipeline)
        encoder.set_bind_group(0, self.group_for(
            device, pipeline, 0, ('fill-frame', color),
            lambda: self.frame_bindings(frames)),
            offsets=(frame_slot * self._frame_stride,))
        encoder.draw(3)

    def reset_depth(self, device: Device, frame: Frame, depth: Texture,
                    rect: Optional[tuple[int, int, int, int]]) -> None:
        """Put the far depth in ``rect`` of ``depth``, from the lower left (all of it where None), where a layer clears the depth buffer."""
        key = ('depth-reset', depth.format)
        if key not in self._pipelines:
            self._pipelines[key] = device.create_pipeline(pipelines.description(
                pipelines.OVERWRITE_DEPTH, program=self.lit_program(device, 'depth_reset_vertex', traced=self._traced), color_format=None,
                depth_format=depth.format))
        with begin_pass(frame, None, depth, keep_depth=True, rect=rect) as encoder:
            encoder.set_pipeline(self._pipelines[key])
            encoder.draw(3)

    def scatter_targets(self, device: Device, width: int, height: int) -> webgpuscatter.ScatterTargets:
        """The scatter buffer for a frame of this size, made again when it changes."""
        if self._scatter is None or self._scatter.size != (width, height):
            self._scatter = webgpuscatter.ScatterTargets(device, width, height)
            self._groups.clear()
        return self._scatter

    def scatter_texture(self, device: Device, draw: _Draw, state: PassState, reads: PassReads) -> Texture:
        """The scatter buffer ``draw`` reads in a pass of ``state``: the frame's for an opaque or glass draw of a colour pass, an empty one for the rest.

        The blended draws, the pick draws and the scatter pass itself read none, as the GL pass binds the buffer only
        while it draws the opaque and transmissive shapes.  Glass that measures its thickness (:func:`~OpenGLContext.passes.webgpuglass.measures`)
        reads the back faces of the frame's glass in its place.
        """
        if state.scattering or state.back_facing:
            pass
        elif webgpuglass.measures(draw):
            # The binding holds back faces for such a draw, the empty buffer where there are none to read.
            if reads.back_faces is not None:
                return reads.back_faces
        elif reads.scatter is not None and not draw.blended and not draw.pick:
            return reads.scatter
        if self._no_scatter is None:
            self._no_scatter = webgpuscatter.empty_buffer(device)
            self._groups.clear()
        return self._no_scatter

    def encode_back_faces(self, device: Device, frame: Frame, plan: '_Planned', glass: Sequence[_Draw], target: Texture,
                          rect: Optional[tuple[int, int, int, int]], reads: PassReads) -> Optional[webgpuglass.BackFaces]:
        """Draw the back faces of the draws of ``glass`` into the back faces of ``target``'s size, within ``rect``; the back faces drawn into, or None.

        None where none of the draws has back faces to measure (:func:`~OpenGLContext.passes.webgpuglass.back_face_draws`) or the device cannot
        render to the target's format, and the glass then keeps its declared thickness.
        """
        drawn = webgpuglass.back_face_draws(glass)
        if not drawn or not self._scatter_fits:
            return None
        if self._back_faces is None or self._back_faces.size != (target.width, target.height):
            self._back_faces = webgpuglass.BackFaces(device, target.width, target.height)
            self._groups.clear()
        with begin_pass(frame, self._back_faces.color, self._back_faces.depth, clear=webgpuglass.BackFaces.CLEAR, rect=rect) as encoder:
            self.encode(device, encoder, drawn, plan.frame_slot, reads, self.pass_state(back_facing=True))
        return self._back_faces

    def pick_targets(self, device: Device, width: int, height: int) -> webgpupick.Targets:
        """The pick target for a frame of this size, made again when it changes."""
        if self._pick is None or self._pick.size != (width, height):
            self._pick = webgpupick.Targets(device, width, height)
        return self._pick

    #: The picks in flight past which the oldest is waited for, so that events are delivered and staging buffers return.
    MAX_PICKS_IN_FLIGHT = 4

    def queue_picks(self, context: Any, read: webgpupick.PickRead, planned: _Planned, size: tuple[int, int]) -> None:
        """Hold the texels under this frame's pointer events until the GPU has finished with them.

        The events are delivered by :meth:`deliver_ready_picks` on a frame that follows, as the GL pass's
        events are by its fenced readback, so a frame that takes a pick does not wait for the GPU.  The batch
        keeps the camera of the frame it was drawn in.
        """
        _projection, model_view = self.camera(context)
        parts = [(each.part, each.model_view, each.projection) for each in planned.stack if each.part is not None]
        self._pick_batches.append(_PickBatch(
            planned.pick_events, read, [webgpupick.pick_point(event) for event in planned.pick_events],
            planned.pick_paths, model_view, self._projection, (0, 0, size[0], size[1]), parts))
        while len(self._pick_batches) > self.MAX_PICKS_IN_FLIGHT:
            self.deliver_batch(self._pick_batches.pop(0))

    def deliver_ready_picks(self, context: Any) -> int:
        """Deliver the batches the GPU has finished, oldest first, without waiting; the number delivered.

        While one is still being read the context is asked for another frame, so that an application
        which draws only on change does not hold a click until the next unrelated event.
        """
        delivered = 0
        while self._pick_batches and self._pick_batches[0].read.ready():
            self.deliver_batch(self._pick_batches.pop(0))
            delivered += 1
        if self._pick_batches:
            ask = getattr(context, 'triggerRedraw', None)
            if ask is not None:
                ask(0)
        return delivered

    def flushAsyncPicks(self, mode: Any = None) -> int:
        """Deliver every pick in flight, waiting for the GPU; the number of batches.

        For a caller that has to act on a click before it goes on, or a test that asserts the click arrived;
        :meth:`~OpenGLContext.context.Context.flushPendingPicks` calls it, as it calls the GL pass's of the
        same name.  ``mode`` is the GL pass's argument and is not used.
        """
        batches, self._pick_batches = self._pick_batches, []
        for batch in batches:
            self.deliver_batch(batch)
        return len(batches)

    def deliver_batch(self, batch: _PickBatch) -> None:
        """Hand the events of ``batch`` to the context, as the GL pass does.

        The events carry the path of the nearest pickable surface, or an empty one over nothing, and
        their view coordinate holds the pointer's pixel and the surface's window depth, with the
        camera's matrices and the view's rectangle.
        """
        from OpenGLContext.passes.asyncpick import _AsyncPickMixin  # noqa: PLC0415 the GL pass's module imports GL

        found = webgpupick.resolve(batch.events, batch.read.result(), batch.paths)
        for event, (x, y), (path, depth) in zip(batch.events, batch.points, found):
            matrices, layer = (batch.model_view, batch.projection, batch.viewport), None
            if batch.parts:
                depth, matrices, layer = self.resolve_pick(batch.parts, (x, y), path, depth)
            _AsyncPickMixin._dispatchPickEvent(  # noqa: SLF001 the one place a pick event is filled in
                self, event, [path] if path else [[]], x, y, depth, *matrices, layer)

    @staticmethod
    def resolve_pick(parts: Sequence[tuple[webgpuparts.Part, np.ndarray, np.ndarray]], point: tuple[int, int], path: Any,
                     depth: float) -> tuple[float, tuple[Any, Any, Any], Any]:
        """``(depth, (model-view, projection, rectangle), layer)`` a pick at ``point`` is resolved through.

        The parts are those of the view the point is in.  In a layer stack the pick is resolved through the layer that drew the path
        it hit, and where a layer drawn after it cleared the depth there the depth is measured on the shape
        (:func:`~OpenGLContext.multiview.layers.resolve_pick`); a hit on nothing goes through the part navigation drives.  In a
        frame of views the pick is the view's camera with the depth read.
        """
        from OpenGLContext.multiview import layers  # noqa: PLC0415 kept with its use

        mine = [each for each in parts if each[0].view.contains(*point)] or parts
        if all(each[0].layer is not None for each in mine):
            picked = [layers.PickedPart(cast(layers.LayerPart, each[0].layer), each[1], each[2], each[0].rect)
                      for each in mine]
            navigated = next((index for index, each in enumerate(mine) if each[0].navigated), 0)
            index, found = layers.resolve_pick(picked, navigated, path, point, depth)
            chosen = picked[index]
            return found, (chosen.modelview, chosen.projection, chosen.rect), chosen.part.plan.node
        part, model_view, projection = mine[0]
        return depth, (model_view, projection, part.rect), None

    def _fit(self, device: Device) -> None:
        """Choose what this pass draws with from what ``device`` can do, and log what it leaves out."""
        self._fitted = device
        self._layers_bound = layers_fit(device.texture_stage_limit)
        self._depth_loads = device.depth_texel_reads
        self._screen_space_reason = webgpugbuffer.unsupported_reason(device)
        self._reflections_reason = webgpureflections.unsupported_reason(device)
        self._can_pick = device.can_render_to(webgpupick.DEPTH_FORMAT)
        self._scatter_fits = device.can_render_to(webgpuscatter.COLOR_FORMAT)
        if not self._can_pick:
            log.warning('%s cannot render to %s: a pointer event finds no object', device.description, webgpupick.DEPTH_FORMAT.value)
        if not self._layers_bound:
            log.warning('%s binds %d sampled textures to a stage: a surface with texture layers is drawn as its material alone',
                        device.description, device.texture_stage_limit)

    def _forget(self, device: Device) -> None:
        """Drop what was made on another device: a context that was given a new one starts again.

        A pick still in flight is answered with nothing found, since the texels it was reading went with the device.
        """
        self._answer_picks_without_texels()
        self._reset_device_state()
        self._device = device

    def _answer_picks_without_texels(self) -> None:
        """Deliver the pick batches in flight as finding no surface, and give back their staging memory without waiting for the GPU."""
        batches, self._pick_batches = self._pick_batches, []
        for batch in batches:
            batch.read.release()
            self.deliver_batch(batch._replace(read=webgpupick.PickRead(None, [False] * len(batch.events))))


    @property
    def quality_ladder(self) -> webgpuquality.QualityPacer:
        """The quality ladder of the pass (``qualityLadder``), whose ``target_milliseconds`` an application may set."""
        return self._quality

    def note(self, key: str, message: str, level: int = logging.INFO) -> None:
        """Say once that something the scene asks for is not drawn."""
        if key not in self._noted:
            self._noted.add(key)
            log.log(level, message)

    # -- working out the frame ---------------------------------------------
    #: The far plane of a frame whose shapes all have bounds, as the GL pass trims it: past the 100 units of its
    #: background, a negative depth that the perspective matrix reads as a plane that depth never reaches.
    TRIMMED_DEPTH = -(101 * 1.01)

    def camera(self, context: Any, trim: Optional[float] = None, platform: Any = None
               ) -> tuple[np.ndarray, np.ndarray]:
        """``(projection, model_view)`` of the view platform, row-vector, the projection trimmed to ``trim`` where given.

        The platform is ``platform`` where one is given, else the context's.
        """
        if platform is None:
            getter = getattr(context, 'getViewPlatform', None)
            if getter is None:
                width, height = context.windowsystem.drawableSize()
                from OpenGLContext.move import viewplatform

                platform = viewplatform.ViewPlatform(aspect=width / float(height or 1))
            else:
                platform = getter()
        return (np.asarray(platform.viewMatrix(trim), dtype=np.float64),
                np.asarray(platform.modelMatrix(), dtype=np.float64))

    def prepare(self, context: Any) -> '_Planned':
        """The draws of this frame, in order, with its uniform blocks and its shadow maps' draws.

        A frame of several views or an X3D layer stack is drawn as its parts (:mod:`~OpenGLContext.passes.webgpuparts`);
        the answer is then the plan of the part navigation drives, whose ``stack`` holds the plan of every part, bottom first.
        """
        device = self._device
        assert device is not None
        self._frames += 1
        self._building = _FrameBuild()
        if self._temporal is not None:
            self._temporal.next_frame()
        # What the application pins to the camera, such as a first-person weapon, is posed here as the GL pass poses it: the view
        # platform is settled and nothing has been gathered.
        attach = getattr(context, 'placeViewAttachments', None)
        if attach is not None:
            attach(self)
        scene = context.getSceneGraph()
        quality.use(*quality.chosen(context))
        if scene is None:
            nodes = context.renderedChildren()
        elif isinstance(scene, nodetypes.Transforming):
            # A scene that is a Transform places what it holds, so the walk starts at the node itself
            nodes = [scene]
        else:
            nodes = scene.renderedChildren()
        self._nodes = nodes
        walked = self._scene_walk.walked(nodes)
        self.forget_gone_nodes()
        self.bind_nodes()
        self.stats.reset()
        self._states.reset()
        self._zone_states.reset()
        self._mirror_states.reset()
        # A capture (a generated texture, a zone probe) is seen from where no mirror was drawn for, so its mirrors reflect the probe.
        self._reading_lookups = {}
        self._picking = bool(context.getPickEvents())
        window = context.windowsystem.drawableSize()
        parts = webgpuparts.frame_parts(context, walked, self._part_state, window)
        self.update_probe_grid(context, scene, walked, device)
        self._water_traced = parts is None and self.traced_water(context, device)
        self._mirrors_traced = (parts is None and self.traced_reflections(context, device)
                                and self._screen_space_reason is None and self._reflections_reason is None)
        if not webgpuwater.supported(device) and renderoptions.flag(
                context, 'rayTracedWater', renderoptions.env_flag_once('OPENGLCONTEXT_RAY_WATER', False)):
            self.note('ray-water', 'rayTracedWater is off: %s traces no rays over a table of textures' % (device.description,))
        bound = None
        if parts is None:
            # A frame of one part draws the generated textures before its camera is bound, from the one the last frame left.
            self.face_billboards(walked, None, window)
        else:
            # The cameras of a stack's layers are bound and its Billboards turned toward them before anything is drawn,
            # as the GL pass turns them before the generated textures.
            walked, bound = self.stage_stack(context, scene, walked, parts, window)
        self.upload_waiting_lights()
        self.find_shared(walked.shapes)
        generated = self.plan_generated(context, scene, walked, parts)
        zone_captures = self.plan_zone_captures(context, scene, walked)
        probe_captures = self.plan_probe_captures(context, scene, walked)
        captures = zone_captures + probe_captures + generated
        if parts is None:
            navigation = self.bind_cameras(context, scene, walked)
            walked = self.level_walk(walked, None, window)
            self.face_billboards(walked, None, window)
            self.place_layouts(walked, None, window)
            mirror_views = self.plan_mirror_views(context, scene, walked, None, window)
            planned = self.prepare_part(context, scene, walked, ViewRequest(window, navigation, main=True))
            self.shade_mirror_views(planned, mirror_views)
            self.shade_mirror_views(planned, [each for each in generated if each.of_frame])
            captures = captures + mirror_views
            self.plan_capture_shadows(context, walked, planned, zone_captures, probe_captures)
        else:
            if self.temporal_wanted(context):
                self.note('temporal-views', 'temporalAA resolves a window of one view: a window of several views or of layers is drawn without it')
            if (renderoptions.option_choice(context, 'ambientOcclusion') != 'off' or renderoptions.option_flag(context, 'screenSpaceReflections')
                    or renderoptions.option_flag(context, 'screenSpaceGI')):
                self.note('screen-space-views', 'ambientOcclusion, screenSpaceReflections and screenSpaceGI correct a window of one view: '
                                                'a window of several views or of layers is drawn without them')
            planned = self.prepare_stack(context, scene, walked, parts, window, bound)
            self.shade_mirror_views(planned, self._stack_mirrors)
            self.shade_mirror_views(planned, [each for each in generated if each.of_frame])
            captures = captures + self._stack_mirrors
            self.plan_capture_shadows(context, walked, planned, zone_captures, probe_captures)
        planned.generated_plans = captures
        planned.pick_events = self.pick_events(context)
        if planned.pick_events:
            stack = planned.stack or [planned]
            paths: list[Any] = []
            for each in stack:
                each.pick_draws, found = self.pick_draws(each.draws_of_shapes + [d for d in each.draws if d.kind == 'node'], len(paths))
                paths.extend(found)
            planned.pick_paths = paths
        self.finish_build()
        return planned

    def forget_gone_nodes(self) -> None:
        """Where the walk was made again and the watched ids have outgrown what is drawn, watch again what is still drawn from."""
        found = self._scene_walk.generation
        if found == self._watched_at:
            return
        self._watched_at = found
        if self._changes.overgrown():
            self._changes.rebuild(self.watch_live)

    def watch_live(self) -> None:
        """Watch the nodes of what is held from frame to frame: the paths and pictures of the static store's entries, and the lamps."""
        self._lamp_table.forget_places()
        for entry in self._store.entries():
            path = entry.path()
            if path is not None:
                self._changes.watch_path(path)
            # Watched with no path too: a shape that comes back at a new path is held by the same static.
            self._changes.watch(node for node, _image in entry.static.pictures)

    def bind_nodes(self) -> None:
        """Bind the nodes of the scene that are bound to the context that draws them (a TimeSensor that polls the clock, a KeySensor) once each, where the walk was made again."""
        found = self._scene_walk.generation
        if found == self._bound_at:
            return
        self._bound_at = found
        for node in self._scene_walk.bindable:
            if node not in self._bound:
                self._bound.add(node)
                node.bind(self.context)

    def plan_generated(self, context: Any, scene: Any, walked: Any, parts: Optional[list[webgpuparts.Part]] = None) -> list['_Planned']:
        """The plans of the generated textures the last frame asked for: six faces of a cube, or a picture, each.

        A texture is drawn when its shape asked for it a frame ago and its ``update`` makes it due
        (:class:`~OpenGLContext.passes.generatedtextures.GeneratedSchedule`), before anything else is drawn.
        """
        schedule = self._schedule
        if schedule is None:
            return []
        plans: list[_Planned] = []
        for node, paths in schedule.take():
            try:
                plans.extend(self.plan_capture(context, scene, walked, node, paths, parts))
            except Exception:  # noqa: BLE001 one texture's failure must not take the frame with it
                log.exception('the generated texture %r could not be drawn', node)
            schedule.finished(node)
        return plans

    def plan_capture(self, context: Any, scene: Any, walked: Any, node: Any, paths: list[Any],
                     parts: Optional[list[webgpuparts.Part]] = None) -> list['_Planned']:
        """The plans that draw ``node``: its own scene (a ``RenderedTexture``'s) or the frame's, without the shapes in ``paths``.

        The frame's scene in a stack of layers is drawn in the layer navigation drives, as the GL pass draws it.
        """
        from OpenGLContext.multiview.viewpoints import camera_at  # noqa: PLC0415 kept with its use
        from OpenGLContext.multiview.views import View  # noqa: PLC0415 kept with its use
        from OpenGLContext.scenegraph import nodepath  # noqa: PLC0415 kept with its use

        target = self._generated.get(node)
        if target is None or not paths:
            return []
        seen = walked
        own = getattr(node, 'scene', None)
        if isinstance(node, x3dnodes.RenderedTexture) and own:
            seen = webgpuscene.walk(own.renderedChildren(), {})
        platform = context.getViewPlatform()
        found = None
        viewpoint = getattr(node, 'viewpoint', None)
        if isinstance(node, x3dnodes.RenderedTexture) and viewpoint:
            held = next((path for path in seen.viewpoints if path[-1] is viewpoint), None)
            found = camera_at(viewpoint, None if held is None else held.transformMatrix())
        plans = []
        for capture in webgpugenerated.capture_cameras(node, paths, platform, found):
            part = webgpuparts.Part(View(), capture.camera, (0, 0) + capture.size)
            part.shape_mask = [not any(path is held for held in paths) for _shape, path in seen.shapes]
            if parts and walked.layer_sets and seen is walked:
                table = webgpuparts.layers.PathLayers([path for _shape, path in seen.shapes])
                drawn = table.layer_mask(next((each for each in parts if each.navigated), parts[0]).node)
                part.shape_mask = [kept and bool(in_layer) for kept, in_layer in zip(part.shape_mask, drawn, strict=True)]
            part.clip = 'flipped'
            visible = self._part_state.restrict(seen, part)
            if isinstance(node, x3dnodes.RenderedTexture):
                # A picture's own background and fog stand in for the bound ones.
                for field_name, attribute in (('background', 'backgrounds'), ('fog', 'fogs')):
                    chosen = getattr(node, field_name, None)
                    if chosen:
                        setattr(visible, attribute, [(chosen, nodepath.NodePath([chosen]))])
            # The headlight is that of the scene that is drawn: the NavigationInfo it binds, none for a ``scene`` that has none.
            navigation = binding.current_path(list(seen.navigations))
            plan = self.prepare_part(context, scene, visible, ViewRequest(
                capture.size, None if navigation is None else navigation[-1], part, capturing=True, shadows=False, reads_shadows=False))
            plan.steps = self.capture_steps(plan.steps)
            plan.capture = (node, target, capture.face)
            plan.of_frame = not (isinstance(node, x3dnodes.RenderedTexture) and own)
            plans.append(plan)
        return plans

    @staticmethod
    def capture_steps(steps: list[_Step]) -> list[_Step]:
        """The colour passes of a generated texture's drawing: ``steps`` without the copy of the opaque picture that glass refracts.

        GL draws a transmissive surface in a generated texture as an opaque one, with no transmission (:meth:`mesh_draw` makes the
        draw so), so no copy of the picture is made for glass to refract.  The runs of blended draws are as the frame's: through the
        targets of order-independent transparency where the definition has it on.
        """
        kept: list[_Step] = []
        for step in steps:
            if step.kind == 'backdrop':
                continue
            if step.kind == 'colour' and kept and kept[-1].kind == 'colour':
                kept[-1].draws.extend(step.draws)
            else:
                kept.append(_Step(step.kind, list(step.draws)))
        return kept

    def stage_stack(self, context: Any, scene: Any, walked: Any, parts: list[webgpuparts.Part],
                    window: tuple[int, int]) -> tuple[Any, Any]:
        """Bind the cameras of a stack's parts and turn its Billboards toward them; ``(walked, the bound NavigationInfo)``.

        The viewpoint and navigation the context's camera binds are the navigated layer's.  A layer navigation does not drive is
        seen from the viewpoint it binds, or from X3D's default.  ``walked`` is the walk again where choosing the levels of the
        LOD nodes for these cameras changed one.
        """
        navigated = next((part for part in parts if part.navigated), parts[0])
        bound = self.bind_cameras(context, scene, self._part_state.restrict(walked, navigated))
        walked = self.level_walk(walked, parts, window)
        for part in parts:
            if not part.driven:
                part.camera = self._part_state.cameras.camera(
                    part.node, [p for p in walked.viewpoints if webgpuparts.layers.layer_of(p) is part.node])
        self.face_billboards(walked, parts, window)
        return walked, bound

    def prepare_stack(self, context: Any, scene: Any, walked: Any, parts: list[webgpuparts.Part],
                      window: tuple[int, int], bound: Any) -> '_Planned':
        """The plans of the parts of a frame, bottom first, and the one navigation drives with ``stack`` set.

        ``walked`` and ``bound`` are what :meth:`stage_stack` answered.  The layout nodes are placed for the cameras of the parts
        that draw them, before any part is planned.
        """
        navigated = next((part for part in parts if part.navigated), parts[0])
        shadows_for = next((part for part in parts if part.fitted and part.navigated), navigated)
        self._stack_mirrors = self.plan_mirror_views(context, scene, walked, parts, window)
        plans = []
        placed_for = None
        for part in parts:
            if part.view is not placed_for:
                # The layout nodes are placed for each view, before the parts that draw them are planned.
                placed_for = part.view
                self.place_layouts(walked, [each for each in parts if each.view is part.view], window)
            visible = self._part_state.restrict(walked, part)
            node = bound if part.driven else None
            if not part.driven:
                path = binding.current_path(list(visible.navigations))
                node = None if path is None else path[-1]
            plans.append(self.prepare_part(context, scene, visible, ViewRequest(
                window, node, part, seen_in=part.view, shadows=part is shadows_for,
                reads_shadows=self.reads_shadows(parts, part, navigated))))
        primary = plans[parts.index(shadows_for)]
        if primary.shadows is not None:
            for plan in plans:
                if plan is not primary and plan.reads_shadows:
                    plan.shadow_block = webgpushadow.pack_shadows(primary.shadows, plan.model_view, lamp_index=plan.lamp_index)
        primary.stack = plans
        return primary

    def level_walk(self, walked: Any, parts: Optional[list[webgpuparts.Part]], window: tuple[int, int]) -> Any:
        """``walked``, or the walk of the scene again where choosing the LOD nodes' levels for this frame's cameras changed one.

        The cameras are the context's, or those of each part of the frame; a node draws the finest level any of them asks for, as the GL pass chooses.
        """
        if not walked.levelled:
            return walked
        from OpenGLContext.scenegraph import lod  # noqa: PLC0415 kept with its use

        viewers = []
        for part in ([None] if parts is None else parts):
            with (contextlib.nullcontext() if part is None else webgpuparts.camera_context(part, window)):
                projection, model_view = self.camera(self.context, None, None if part is None else part.camera)
            platform = self.context.getViewPlatform() if part is None or part.camera is None else part.camera
            viewers.append(lod.viewer_for(platform, model_view, projection))
        if len(self._levelled) != len(walked.levelled) or any(a is not b for a, b in zip(self._levelled, walked.levelled, strict=True)):
            self._levelled, self._level_generation = list(walked.levelled), self._level_generation + 1
            self._level_nodes = frozenset(path[-1] for path in self._levelled)
            self._level_stamp.forget()
            for path in self._levelled:
                self._level_stamp.watch_path(path)
        self._levels.warm = self._loading
        scale = 1.0 if self._temporal is None else float(self._temporal.driver.plan.effective_scale)
        scale *= self._quality.measure(self.context, 'levelDetail', 1.0)
        viewers = [lod.at_scale(viewer, scale) for viewer in viewers]
        if not self._levels.choose(walked.levelled, viewers, self._level_generation, ready=not self._unbuilt, motion=self._level_stamp.count):
            return walked
        return self._scene_walk.walked(self._nodes)

    def face_billboards(self, walked: Any, parts: Optional[list[webgpuparts.Part]], window: tuple[int, int]) -> None:
        """Turn the scene's Billboards toward the camera, as the GL pass turns them once a frame.

        A frame of one part turns them toward the context's camera.  A frame of parts turns those of each layer toward the
        camera of the first part that draws the layer, and those of no layer toward the first part's; a window of
        several views turns them toward the first view's.
        """
        if not walked.billboards:
            return
        if parts is None:
            self.facing_of(None).face(walked.billboards, self.camera(self.context)[1])
            return
        done: list[Any] = []
        for part in parts:
            node = part.node if walked.layer_sets else None
            if any(node is each for each in done):
                continue
            done.append(node)
            mine = [path for path in walked.billboards if not walked.layer_sets or webgpuparts.layers.layer_of(path) is node]
            with webgpuparts.camera_context(part, window):
                model_view = self.camera(self.context, None, part.camera)[1]
            self.facing_of(node).face(mine, model_view)

    def facing_of(self, layer: Any) -> billboard.Facing:
        """What turns the Billboards of ``layer`` (None for the scene's own)."""
        if layer is None:
            if self._bottom_facing is None:
                self._bottom_facing = billboard.Facing()
            return self._bottom_facing
        found = self._facings.get(layer)
        if found is None:
            found = self._facings[layer] = billboard.Facing()
        return found

    @staticmethod
    def reads_shadows(parts: list[webgpuparts.Part], part: webgpuparts.Part, navigated: webgpuparts.Part) -> bool:
        """Whether ``part`` reads the shadow maps: every part of a frame that is not a stack, and the parts of the navigated layer of one."""
        return part.layer is None or part.node is navigated.node

    def place_layouts(self, walked: Any, parts: Optional[list[webgpuparts.Part]], window: tuple[int, int]) -> None:
        """Place the ``LayoutLayer``, ``LayoutGroup`` and ``ScreenGroup`` nodes for the camera and rectangle of the part that draws each.

        A frame of one part (``parts`` None) places them all for the context's camera and the whole target.
        """
        if not walked.placed:
            return
        from OpenGLContext.multiview import layers
        from OpenGLContext.scenegraph import layout
        from vrml.x3d import nodes as x3dnodes

        if parts is None:
            projection, model_view = self.camera(self.context)
            whole = layout.LayoutEye(model_view, projection, (int(window[0]), int(window[1])))
            layout.place_layouts(walked.placed, lambda path: whole)
            return
        eyes = []
        for part in parts:
            with webgpuparts.camera_context(part, window):
                projection, model_view = self.camera(self.context, None, part.camera)
            eyes.append(layout.LayoutEye(model_view, projection, (int(part.rect[2]), int(part.rect[3]))))

        def eye_of(path: Any) -> Any:
            node = path[-1]
            chain = layers.clip_chain(path)
            if isinstance(node, x3dnodes.LayoutGroup) and isinstance(node.viewport, x3dnodes.X3DViewportNode):
                chain = chain + (node.viewport,)
            wanted = node if isinstance(node, x3dnodes.X3DLayerNode) else layers.layer_of(path)
            index = layers.part_of([part.layer for part in parts if part.layer is not None], wanted, chain)
            if index is None:
                return next((eye for eye, part in zip(eyes, parts) if part.navigated), eyes[0]) if parts[0].layer is None else None
            return eyes[index]

        layout.place_layouts(walked.placed, eye_of)

    def prepare_part(self, context: Any, scene: Any, walked: Any, request: ViewRequest) -> '_Planned':
        """The plan of the view ``request`` asks for: its draws, blocks and, where it asks for them, its shadow maps.

        ``walked`` is what the view draws.  The camera is that of the request's part, or the context's for a frame of one part.
        """
        with contextlib.ExitStack() as scope:
            if request.part is not None:
                scope.enter_context(webgpuparts.camera_context(request.part, request.window))
            return self._prepare_part(context, scene, walked, request)

    def lamp_facts(self, lamps: list, slots: dict[int, int]) -> _LampFacts:
        """The facts of ``lamps`` that no camera moves (:class:`_LampFacts`), made again where the lamp table made its rows again or a light's field was set."""
        key = (self._lamp_table.epoch, webgpushadow.lights_generation())
        held = self._lamp_facts
        if held is not None and held.key == key:
            return held
        limit = webgpulights.SCOPED_LIGHTS
        slot_lights: list[Any] = [None] * limit
        for lamp, slot in slots.items():
            if slot < limit:
                slot_lights[slot] = lamps[lamp][0]
        scoped = tuple((slots[slot], ancestors) for slot, ancestors in lightscope.scoped_lights([path for _node, path, _matrix in lamps])
                       if slots.get(slot, limit) < limit)
        casting_at = tuple(at for at, (node, _path, _matrix) in enumerate(lamps) if getattr(node, 'shadows', True))
        casting = tuple(lamps[at][0] for at in casting_at)
        resolution = shadowmath.per_light_shadow_resolution(list(casting), webgpushadow.DEFAULT_RESOLUTION)
        held = self._lamp_facts = _LampFacts(key, webgpurayshadows.casting_mask(lamps, slots), scoped, tuple(slot_lights), casting, resolution, casting_at)
        return held

    def _prepare_part(self, context: Any, scene: Any, walked: Any, request: ViewRequest) -> '_Planned':
        device = self._device
        assert device is not None
        part, window, main = request.part, request.window, request.main
        platform = None if part is None else part.camera
        projection, model_view = self.camera(context, None, platform)
        self._projection = projection
        size = window if part is None else (part.rect[2], part.rect[3])
        shown = tonemapping.display(context, scene)
        # A glTF scene whose lights are in absolute units has a metered exposure, which the lit surfaces are scaled by; the sky
        # applies it itself (HDRBackground._effective_exposure).
        lit_exposure = shown.exposure * float(getattr(context, 'gltf_exposure', 1.0))
        chosen = renderoptions.choice(context, 'lighting', renderoptions.default_lighting())
        lighting.use(chosen)
        x3d_lit = lighting.scene_x3d_lit(scene, chosen)
        shaded = shading.frame_shading(context, scene)
        wire = {'point': 'point', 'wireframe': 'line'}.get(shaded)
        if part is not None and part.view.style.wireframe:
            wire = 'line'
        ambient = webgpuscene.scene_ambient(context, x3d_lit)
        lamps = [(node, path, None) for node, path in walked.lights]
        headlight = webgpuscene.has_headlight(len(lamps), x3d_lit, request.navigation, renderoptions.choice(context, 'headlight', 'auto'))
        lights, slots = self._lamp_table.rows(walked.lights, headlight, model_view)
        shadowing = renderoptions.flag(context, 'shadows', renderoptions.env_flag_once('OPENGLCONTEXT_SHADOWS', True))
        facts = self.lamp_facts(lamps, slots)
        dedicated = facts.dedicated
        if self._traced:
            webgpurayshadows.mark_sampled(lamps, slots, lights, dedicated)
        if main and shadowing:
            self._ray_mask = dedicated
        # A light whose ``global`` is false lights only the descendants of its parent: each draw is told the lights it is outside.
        projector_block, projector_scopes = self.projectors(device, walked)
        scopes = lightscope.ScopeMasks(facts.scoped + projector_scopes)
        self.follow_background(walked, x3d_lit)
        sky = self.environment(context, shown.document, bool(lamps), model_view, walked)
        environment_scope = self.environment_scopes(walked)
        glow = renderoptions.flag(context, 'bloom', renderoptions.env_flag_once('OPENGLCONTEXT_BLOOM', False))
        fog = webgpuscene.fog_parameters(binding.current_path([p for _n, p in walked.fogs]))
        fill = None if part is None or not (part.layer is None or part.layer.bottom) else part.view.style.clear_colour()
        sky_draws = [] if fill is not None else self.background_draws(device, walked, model_view, shown.exposure)

        sources = self.local_sources(walked)
        self._zones.view(model_view, facts.slot_lights)
        if not request.capturing:
            # A drawing that is not the window's is made with what the window's view hides.
            self._hidden = self._zones.hidden_at(self._zones.camera_point()) if self._zones else frozenset()
        view = ShapeView(request, model_view, projection, (int(size[0]), int(size[1])), wire, scopes, environment_scope, sources, self._hidden,
                         webgpustore.frustum_planes(model_view, projection), part is not None and part.clip == 'flipped',
                         functools.partial(self.zone_probe_layer, capturing=request.zone_capturing))
        shapes = self.last_view = self.shape_draws(device, walked.shapes, view)
        draws, crowd_draws, crowd_casters, crowd_shapes = shapes.draws, shapes.crowd_draws, shapes.crowd_casters, shapes.crowd_shapes
        for layer, path in walked.layers:
            if not getattr(layer, 'drawsNothing', lambda: False)():
                shapes.node_shapes.append((layer, path, layer))
                shapes.bounded = shapes.bounded and self.has_bounds(layer)
        if shapes.bounded:
            # The GL pass trims the projection's far plane where every shape has bounds.
            projection = self.camera(context, self.TRIMMED_DEPTH, platform)[0]
            self._projection = projection
        resolved_at: Optional[tuple[int, int]] = None
        clip_projection = projection
        if main and not request.capturing:
            self.note_camera_cut(context, platform)
            resolved_at = self.begin_temporal(context, scene, platform, projection, model_view, window)
            if resolved_at is not None:
                assert self._temporal is not None
                clip_projection = self._temporal.jitter(projection)
                self._temporal.end()
        options = self.screen_space_options(context) if main and not request.capturing else (False, False, False)
        screen_space = any(options)
        # The lamps of glowing shapes have shadow maps where shadows are drawn and not traced, after the lights that cast.
        lamp_maps = shadowing and not self._traced
        emitted = self.emissive_lights(context, shapes,
                                       max(0, webgpushadow.MAX_SHADOW_LIGHTS - len(facts.casting)) if lamp_maps else 0)
        if emitted is not None:
            if lamp_maps:
                emitted = emitted.brightest_first()
            apart = self._quality.measure(context, 'emissiveMergeDistance', 0.0)
            if apart > 0.0:
                emitted = emitted.merged_beyond(np.linalg.inv(np.asarray(model_view, dtype=np.float64))[3, :3], apart)
        emitted_rows = None if emitted is None else emitted.rows(model_view, sampled=self._traced)
        fogged = None
        if main and not request.capturing and webgpufog.supported(device):
            fogged = webgpufog.plan_for(context, device, walked, lights, headlight, self._ray_mask, lit_exposure, model_view, projection, clip_projection,
                                        more=emitted_rows, sky=webgpufog.sky_for(self._lit_by, walked), rays=self._traced,
                                        halos=self._quality.number(context, 'volumetricFogHaloLights', fogvolume.HALO_LIGHTS))
        if fogged is not None:
            fog = webgpufog.NO_FOG
        shades_water = main and not request.capturing and self._water_traced and any(webgpuwater.eligible(each) for each in draws)
        bloom = request.capture_hdr or glow or resolved_at is not None or screen_space or fogged is not None or shades_water
        target_size = window if resolved_at is None else resolved_at
        frame_clip = (webgpuscene.cube_face_clip(projection) if part is not None and part.clip == 'flipped'
                      else webgpuscene.webgpu_clip(clip_projection))
        frame_view = (0.0, 0.0, 0.0, 0.0) if part is None else webgpuparts.area_of(part, window[1])
        frame_block = webgpuscene.pack_frame(
            frame_clip,
            lights, ambient, lit_exposure,
            tonemapping.operator_code(shown.operator),
            tonemapping.color_space_code(shown.color_space) != 0,
            document=shown.document, fog=fog, viewport=size,
            ibl=sky[0], eye_to_world=sky[1], hdr=bloom, x3d=(*webgpuscene.x3d_shading(shaded, shown.color_space)[:3], request.capture_glow),
            projectors=projector_block, view=frame_view,
            target=target_size, fill=fill or (0.0, 0.0, 0.0, 0.0), lod_bias=0.0 if resolved_at is None else self._temporal_bias(),
            more_lights=0 if emitted is None else len(emitted), weather=self.weather_block(walked),
            environment_turn=self.environment_turn(walked), flipped=part is not None and part.clip == 'flipped')
        view_lights = webgpulights.view_lights(
            lights, frame_clip, webgpuscene.frame_area(frame_view, target_size),
            more=emitted_rows, select_from=int(renderoptions.number(context, 'sampleLightsFrom', renderoptions.env_number_once(
                'OPENGLCONTEXT_SAMPLE_LIGHTS_FROM', webgpulights.SELECT_FROM))),
            on_device=webgpulightbin.supported(device))
        opaque: list[_Draw] = []
        glass: list[_Draw] = []
        blended: list[_Draw] = []
        casters: list[_Draw] = []
        water: list[_Draw] = []
        for each in draws:
            if each.shadow_only:
                if each.caster:
                    casters.append(each)
                continue
            if shades_water and webgpuwater.eligible(each):
                # Water that is shaded by ray query lets the light through to what is under it, and casts no shadow.
                water.append(each)
                continue
            if each.glass:
                glass.append(each)
            elif each.blended:
                blended.append(each)
            else:
                opaque.append(each)
            if each.caster:
                casters.append(each)
        # Glass is drawn farthest first by where its origin is, ahead of the blended draws.
        glass.sort(key=_origin_depth)
        blended.sort(key=lambda d: d.depth)
        stored, stored_runs = shapes.stored, shapes.stored_runs
        planned_stored_casters = self.stored_casters(shapes)
        opaque = crowd_draws + self.collapse(device, opaque, shapes.crowd_used + len(shapes.stored_slots)) + [run for run in stored_runs if not _lets_through(run)]
        glass.extend(run for run in stored_runs if run.glass)
        # A shape with a BlendMode or DepthMode is drawn after the rest, as the GL pass orders them.
        opaque.sort(key=_has_modes)
        if not shapes.node_shapes:
            self._swarm_hold.clear()
        node_frame = None if not shapes.node_shapes else webgpunodes.NodeFrame(
            device, np.asarray(model_view, dtype=np.float64), np.asarray(projection, dtype=np.float64),
            webgpuscene.cube_face_clip(projection) if part is not None and part.clip == 'flipped' else webgpuscene.webgpu_clip(clip_projection),
            lit_exposure, tonemapping.operator_code(shown.operator), tonemapping.color_space_code(shown.color_space) != 0,
            shown.document,
            fog if binding.current_path([p for _n, p in walked.fogs]) is not None else instancedgl.DEFAULT_FOG,
            size if resolved_at is None else resolved_at, mirrored=part is not None and part.clip == 'flipped', serial=self._frames, hdr=bloom, lights=webgpulights.strongest_rows(lights, webgpuscene.LAYER_LIGHTS),
            window_height=target_size[1],
            origin=(0, 0) if part is None else (int(part.rect[0]), int(part.rect[1])), scopes=scopes, clips=self._clips, view=None if part is None else part.view,
            fog_bound=binding.current_path([p for _n, p in walked.fogs]) is not None, weather=self._weathered,
            sky_light=webgpuibl.mean_radiance(None if self._lit_by is None else self._lit_by.source))
        layered = self.node_draws(device, node_frame, shapes.node_shapes) if node_frame is not None else []
        solid = sky_draws + opaque + [each for each in layered if not each.blended]
        blended.extend(each for each in layered if each.blended)
        blended.extend(self.stored_through([run for run in stored_runs if run.blended], shapes.stored_slots, blended, model_view))
        blended.sort(key=lambda d: d.depth)
        planned = _Planned(solid + glass + blended, frame_block)
        planned.lamp_base, planned.lamp_lights = len(lights), emitted if lamp_maps else None
        if node_frame is not None:
            node_frame.lighting = self._lighting_of(planned)
        planned.view_lights = view_lights
        planned.steps = self.plan_steps(solid, glass, blended, apart=screen_space)
        planned.part = part
        planned.fill = fill is not None
        planned.clear = self.solid_background(walked, planned.clear, shown, bloom)
        planned.model_view = model_view
        planned.projection = projection
        planned.draws_of_shapes = [each for each in draws if not each.shadow_only]
        planned.stored = stored
        planned.stored_walk = shapes.stored_snapshot
        planned.ray_proxies = self.ray_proxy_statics(device, walked) if walked.ray_proxies else []
        planned.stored_by_shape = self._frame_entries[1] if self._frame_entries is not None else {}
        planned.loose_casters = casters
        planned.stored_casters = planned_stored_casters
        planned.crowd_casters = crowd_casters
        planned.crowd_draws = crowd_draws
        planned.traced_reflections = options[1] and self.traced_reflections(context, device)
        planned.water_draws = sorted(water, key=lambda d: -d.depth)
        planned.traced_occlusion = options[0] and self.traced_occlusion(context, device)
        planned.traced_gi = options[2] and self.traced_gi(context, device)
        planned.crowd_shapes = crowd_shapes
        planned.node_frame = node_frame
        planned.node_casters = [(drawer, path) for shape, path, node in shapes.node_shapes
                                if (drawer := self.drawer_of(device, node)) is not None and drawer.casts and shadowmath.casts_shadow(shape)]
        if self._traced:
            # What a layer node stands for in the ray scene is met by the rays of the surfaces, and is not drawn into the maps.
            planned.proxy_casters = [each for each in planned.node_casters if each[0].ray_proxies(each[1]) is not None]
            planned.node_casters = [each for each in planned.node_casters if each not in planned.proxy_casters]
        #: The layer nodes among them that are not the geometry of a shape: the shapes' casters are in the walk's own list.
        planned.layer_casters = [(node, path) for shape, path, node in shapes.node_shapes
                                 if shape is node and any(drawer.node is node for drawer, _path in planned.node_casters)]
        bound = binding.current_path([p for _n, p in walked.backgrounds])
        if bound is not None and self.background_opacity(bound[-1]) < 1.0:
            planned.clear = (0.0, 0.0, 0.0, 0.0)
        planned.scatter_draws = [each for each in opaque + glass if each.scatters]
        if planned.scatter_draws and not self._scatter_fits:
            self.note('scatter', 'the device cannot render to %s: materials that scatter light beneath their surface are drawn without it'
                      % (webgpuscatter.COLOR_FORMAT.value,), logging.WARNING)
            planned.scatter_draws = []
        self.stats.shapes += len(draws) + len(crowd_shapes) + len(stored)
        self.stats.opaque += len(opaque)
        self.stats.transparent += len(blended)
        self.stats.draws += len(opaque) + len(glass) + len(blended)
        for run in (*opaque, *glass, *blended):
            # A draw of the static store; the groups made of the frame's other draws were counted as they were made.
            if run.members is not None and run.instances > 1:
                self.stats.instanceGroups += 1
                self.stats.instances += run.instances
        planned.probe = self._lit_by
        planned.bloom = bloom
        planned.glow = glow
        planned.screen_space = screen_space
        planned.screen_space_options = options
        planned.clip_projection = clip_projection
        planned.fog = fogged
        if screen_space or (main and self._traced and not request.capturing):
            planned.gbuffer_draws = [each for each in opaque if each.kind == 'mesh' and each.wire is None]
            planned.gbuffer_draws += [each for each in layered if each.kind == 'node' and each.node.gbuffer and not each.blended]
        planned.scene_size = resolved_at
        if resolved_at is not None and webgpumotion.unsupported_reason(device) is None:
            self.plan_motion(planned, shapes, model_view, projection)
        else:
            self._shape_motion.forget()
            self._motion = None
            if self._motion_buffers is not None:
                self._motion_buffers.forget()
        planned.tone = tonemapping.operator_code(shown.operator)
        planned.linear = tonemapping.color_space_code(shown.color_space) != 0
        planned.reads_shadows = request.reads_shadows
        if request.shadows:
            self.plan_shadows(planned, context, walked, lamps, projection, model_view, view.size)
        return planned

    def plan_motion(self, planned: '_Planned', shapes: ViewShapes, model_view: np.ndarray, projection: np.ndarray) -> None:
        """Find the opaque lit draws of the frame that moved on their own, and make the draws and the table of the motion pass.

        ``shapes.draws`` are the shapes' draws before instancing collapses them, ``model_view`` and ``projection`` the camera's without a jitter.
        A shape moved when its transform or its pose changed. A draw of one shape is drawn alone; an instanced draw is drawn whole where any
        shape it stands for moved, with the model-view each instance had. An impostor, water and a draw of edges or corners are left to the
        camera's motion.
        """
        singles = [each for each in shapes.draws
                   if each.kind == 'mesh' and not each.blended and not each.glass and each.placements is None
                   and not each.waved and not each.features & (webgpustate.WAVES | webgpustate.CARDS) and not each.grouped
                   and each.motion_token is not None and each.world is not None]
        groups = [each for each in planned.draws
                  if each.instanced and each.kind == 'mesh' and each.movers is not None
                  and not each.features & (webgpustate.WAVES | webgpustate.CARDS)]
        tokens = [each.motion_token for each in singles]
        poses = [self.pose_stamp(each.skin) for each in singles]
        worlds = [np.asarray([each.world for each in singles], dtype=np.float64).reshape(-1, 4, 4)]
        for group in groups:
            assert group.movers is not None
            tokens.extend(group.movers.tokens)
            poses.extend(group.movers.poses)
            worlds.append(group.movers.worlds)
        found = self._shape_motion.step(tokens, np.concatenate(worlds), model_view, projection, poses)
        runs = [each for each in planned.draws if each.dynamic and not _lets_through(each)]
        if found.camera is None or not (found.rows or runs):
            return
        place = 0
        for row in found.rows:
            if row >= len(singles):
                break
            draw = singles[row]
            made = _Draw(draw.mesh, draw.block, draw.resources, draw.cull, draw.front_face, False, draw.depth,
                         kind='mesh', mapping=draw.mapping, extras=draw.extras)
            made.skin, made.features, made.first_instance, made.wire = draw.skin, draw.features, place, draw.wire
            made.token, made.discards = draw.token, draw.discards
            planned.motion_draws.append(made)
            place += 1
        first = len(singles)
        # What each group's instances had a frame ago is worked out for all of them together: one product and one conversion.
        before = np.ascontiguousarray(np.matmul(found.then, np.asarray(found.camera, dtype=np.float64)), dtype=np.float32) if groups else None
        for group in groups:
            assert group.movers is not None
            end = first + len(group.movers.tokens)
            if found.changed[first:end].any():
                assert before is not None
                planned.motion_draws.append(self.instanced_motion_draw(
                    group, found.then[first:end], found.camera, before[first:end].tobytes() if group.movers.placements is None else None))
            first = end
        for run in runs:
            planned.motion_draws.append(self.stored_motion_draw(run, shapes.stored_slots, found.camera))
        planned.motion_table = webgpumotion.table(webgpuscene.webgpu_clip(projection), webgpuscene.webgpu_clip(found.projection),
                                                  found.model_views[:place])

    def stored_motion_draw(self, run: _Draw, stored_slots: np.ndarray, camera: np.ndarray) -> _Draw:
        """The motion pass's draw of the run ``run`` of shapes that moved lately: its records and indirect records are the colour pass's, and each
        instance has the model-view it had a frame ago, with ``camera`` the model-view of the camera of that frame."""
        assert run.members is not None
        slots = stored_slots[np.asarray(run.members, dtype=np.intp)]
        made = run.again()
        made.source, made.prepassed, made.dynamic = run, False, False
        made.before = webgpuscene.matrix_bytes(np.matmul(self._store.before(slots), np.asarray(camera, dtype=np.float64)))
        return made

    @staticmethod
    def instanced_motion_draw(group: _Draw, then: np.ndarray, camera: np.ndarray, before: Optional[bytes] = None) -> _Draw:
        """The motion pass's draw of the instanced draw ``group``: its records are the ones the colour pass reads, and each instance has the model-view it had a frame ago.

        ``then`` is the world transform each shape ``group`` stands for had a frame ago and ``camera`` the model-view of that frame.  ``before`` is
        the model-views as the records are, where the caller has worked them out with those of other groups.
        """
        assert group.movers is not None
        made = _Draw(group.mesh, b'', group.resources, group.cull, group.front_face, False, group.depth,
                     kind='mesh', mapping=group.mapping, extras=group.extras)
        made.instanced, made.instances = True, group.instances
        made.skin, made.features = group.skin, group.features
        made.token, made.discards = group.token, group.discards
        made.source = group
        made.before = before if before is not None else webgpumotion.instance_bytes(group.movers, then, camera)
        return made

    def pose_stamp(self, skin: Any) -> object:
        """A value that is the same for as long as the pose of the skinned geometry ``skin`` is: its ``skin_version``; None for a mesh that is not skinned.

        A pose a compute pass writes (``skin_is_computed``) is new in every frame.
        """
        if skin is None:
            return None
        return self._frames if skin.skin_is_computed else skin.skin_version

    def screen_space_options(self, context: Any) -> tuple[bool, bool, bool]:
        """Whether the frame being planned applies ``ambientOcclusion``, ``screenSpaceReflections`` and ``screenSpaceGI``: the option is on and the device can.

        An option the device cannot apply says why once and is drawn as off.
        """
        device = self._device
        assert device is not None
        wanted = (renderoptions.option_choice(context, 'ambientOcclusion') != 'off' or self.traced_occlusion(context, device),
                  renderoptions.option_flag(context, 'screenSpaceReflections') or self.traced_reflections(context, device),
                  renderoptions.option_flag(context, 'screenSpaceGI') or self.traced_gi(context, device))
        reasons = (self._screen_space_reason, self._screen_space_reason or self._reflections_reason,
                   self._screen_space_reason or (self._reflections_reason if self.traced_gi(context, device) else None))
        names = (('ambient-occlusion', 'ambientOcclusion'), ('screen-space-reflections', 'screenSpaceReflections'),
                 ('screen-space-gi', 'screenSpaceGI'))
        for on, reason, (key, name) in zip(wanted, reasons, names):
            if on and reason is not None:
                self.note(key, '%s is off: %s' % (name, reason))
        if not webgpurayreflections.supported(device) and renderoptions.flag(
                context, 'rayTracedReflections', renderoptions.env_flag_once('OPENGLCONTEXT_RAY_REFLECTIONS', False)):
            self.note('ray-reflections', 'rayTracedReflections is off: %s traces no rays over a table of textures' % (device.description,))
        if renderoptions.option_flag(context, 'rayTracedGI') and not webgpurayreflections.supported(device):
            self.note('ray-gi', 'rayTracedGI is off: %s traces no rays over a table of textures' % (device.description,))
        if not device.ray_queries and renderoptions.flag(
                context, 'rayTracedOcclusion', renderoptions.env_flag_once('OPENGLCONTEXT_RAY_OCCLUSION', False)):
            self.note('ray-occlusion', 'rayTracedOcclusion is off: %s traces no rays' % (device.description,))
        occlusion, reflections, bounce = (on and reason is None for on, reason in zip(wanted, reasons))
        return occlusion, reflections, bounce

    @staticmethod
    def temporal_wanted(context: Any) -> bool:
        """Whether the definition asks for ``temporalAA``."""
        return renderoptions.option_choice(context, 'temporalAA') in ('taa', 'taau')

    def note_camera_cut(self, context: Any, platform: Any) -> None:
        """Give up what the frames before left the screen-space passes and the water when the camera was cut (``ViewPlatform.cut``).

        Their histories were drawn from another view; they are made again from this frame.
        """
        if platform is None:
            platform = getattr(context, 'getViewPlatform', lambda: None)()
        cuts = int(getattr(platform, 'cuts', 0))
        seen, self._cuts_seen = self._cuts_seen, cuts
        if seen is None or seen == cuts:
            return
        self.release_screen_space(keep_gbuffer=True)
        if self._water is not None:
            self._water.reset()

    def begin_temporal(self, context: Any, scene: Any, platform: Any, projection: np.ndarray, model_view: np.ndarray,
                       window: tuple[int, int]) -> Optional[tuple[int, int]]:
        """Plan the frame being prepared for the temporal resolve; the size its colour passes draw at, or None for a frame drawn without it.

        A frame with pointer events is drawn without it: the pick pass draws the same blocks and its texels are the window's.
        """
        device = self._device
        assert device is not None
        if self._temporal is None:
            if not self.temporal_wanted(context):
                return None
            self._temporal = webgputemporal.WebGPUTemporal(device, self.note)
            self._temporal.readable = self.keeps_targets
        if self._picking:
            if self.temporal_wanted(context):
                self.note('temporal-picks', 'a frame with pointer events is drawn without temporalAA')
            return None
        if platform is None:
            platform = getattr(context, 'getViewPlatform', lambda: None)()
        return self._temporal.begin(context, scene, platform, projection, model_view, window)

    def _temporal_bias(self) -> float:
        """The level-of-detail bias the frame's material maps are sampled with: log2 of ``renderScale`` and ``textureLodBias``."""
        assert self._temporal is not None
        return float(self._temporal.driver.mip_bias)

    def drawer_of(self, device: Device, geometry: Any) -> Optional[webgpunodes.NodeDrawer]:
        """The renderer of the layer node ``geometry``, made at its first draw; None for a node that has none or whose renderer failed."""
        found = self._drawers.get(geometry)
        if found is None and geometry not in self._broken:
            cls = webgpunodes.drawer_class(geometry)
            if cls is None:
                return None
            try:
                found = self._drawers[geometry] = cls(device, geometry, self._node_shared)
            except Exception:  # noqa: BLE001 one layer's failure must not take the frame with it
                self.broken_node(geometry)
        return found

    def broken_node(self, geometry: Any) -> None:
        """Log a layer node's failure once, and draw it no more."""
        log.exception('the %s could not be drawn and is left out of the scene', type(geometry).__name__)
        self._drawers.pop(geometry, None)
        self._broken.add(geometry)

    def record_node(self, drawn: webgpunodes.NodeDraw, record: Callable[..., None], *arguments: Any) -> None:
        """Call ``record(*arguments)``, a step of recording ``drawn``, and leave its node out of the scene where it raises.

        The first draw into a target makes the pipeline, so a shader that does not translate raises here.  The other draws
        the frame has planned for the node are not recorded.
        """
        if drawn.drawer is None:
            record(*arguments)
            return
        node = drawn.drawer.node
        if node in self._broken:
            return
        try:
            record(*arguments)
        except Exception:  # noqa: BLE001 one layer's failure must not take the frame with it
            self.broken_node(node)

    def node_draws(self, device: Device, frame: webgpunodes.NodeFrame, node_shapes: list) -> list[_Draw]:
        """The draws of the frame's layer nodes (terrain, vegetation, ...), each made by its renderer."""
        made: list[_Draw] = []
        self._layered = True
        clips = frame.clips
        scope = clips.reaching if clips else None
        for _shape, path, node in self._swarm_hold.gather(swarms_of(self, changes=self._changes), node_shapes, scope):
            drawer = self.drawer_of(device, node)
            if drawer is None:
                continue
            try:
                for each in drawer.draws(frame, path):
                    each.drawer = drawer
                    drawn = self.node_draw(each, False)
                    drawn.path, drawn.pickable = path, bool(getattr(node, 'pickable', True))
                    made.append(drawn)
            except Exception:  # noqa: BLE001 one layer's failure must not take the frame with it
                self.broken_node(node)
        return made

    def node_shadow_draws(self, drawer: webgpunodes.NodeDrawer, path: Any, frame: webgpunodes.NodeFrame,
                          view: np.ndarray, clip: np.ndarray, size: int) -> list[_Draw]:
        """The draws of a layer node into one shadow map of ``size`` texels a side."""
        try:
            made = drawer.shadow_draws(frame, path, view, clip, size)
            for each in made:
                each.drawer = drawer
            return [self.node_draw(each, True) for each in made]
        except Exception:  # noqa: BLE001 one layer's failure must not take the frame with it
            self.broken_node(drawer.node)
            return []

    @staticmethod
    def node_draw(drawn: webgpunodes.NodeDraw, shadow: bool) -> _Draw:
        """``drawn`` as an entry of a frame's list of draws, which the pass encodes by letting it record itself."""
        draw = _Draw(None, b'', None, 'none', 'ccw', drawn.blended, drawn.depth, kind='node')
        draw.node, draw.shadow_node, draw.may_cast = drawn, shadow, False
        draw.reads_depth = drawn.reads_depth
        draw.pick_node = drawn.pick
        return draw

    def local_sources(self, walked: Any) -> Optional[tuple[Any, Any, Any, bool]]:
        """The LocalFogs, ClipPlanes, light grid and zones a part's draws are given, or None where the part has none of them."""
        from OpenGLContext.scenegraph import lightgrid  # noqa: PLC0415 kept with its use

        fogs = localfog.local_fogs(walked.local_fogs)
        self._clips = self._clips.following(walked.clip_planes)
        grid = lightgrid.bound_grid(walked.light_grids)
        if self._zones.place(walked.zones, self._zone_stamp) and self._zone_layers is not None:
            self._zone_layers.keep(self._zones.zones)
        if not fogs and not self._clips and grid is None and not self._zones.active and not self._reading_lookups:
            return None
        return fogs, self._clips, grid, self._zones.active

    def projectors(self, device: Device, walked: Any) -> tuple[bytes, Any]:
        """The frame's texture projectors: their fields of the ``Frame`` block and the scope bits of the scoped ones.

        The projectors that cast are those the GL pass casts (:func:`~OpenGLContext.passes.projectorpass.cast_projectors`)
        whose texture has a picture, in the order of their paths, at most
        :data:`~OpenGLContext.passes.webgpulayers.MAX_PROJECTORS`.  Each picture is resampled into a layer of one array.
        A projector sends its picture's proportions as its ``aspectRatio``.
        """
        if not walked.projectors:
            return webgpulayers.NO_PROJECTORS, ()
        from OpenGLContext.passes import projectorpass  # noqa: PLC0415 kept with its use

        cast: list[tuple[Any, Any, Any]] = []
        for path in projectorpass.cast_projectors([path for _node, path in walked.projectors]):
            node = path[-1]
            picture = projectorpass.picture_of(node.texture)
            texels = self.projector_texels(picture) if picture is not None else None
            if texels is None:
                continue
            aspect = texels.shape[1] / texels.shape[0]
            if node.__dict__.get('_sentAspect') != aspect:
                node.__dict__['_sentAspect'] = aspect
                node.aspectRatio = aspect
            found = projector_matrix(node, path.transformMatrix(), aspect)
            if found is None:
                continue
            self.projector_picture(device, len(cast), picture, texels)
            cast.append((path, node, found))
        return (webgpulayers.pack_projectors([(node, found) for _path, node, found in cast]),
                lightscope.scoped_lights([path for path, _node, _found in cast], first=projectorpass.PROJECTOR_SCOPE_BIT))

    def projector_texels(self, node: Any) -> Optional[np.ndarray]:
        """The texels of the picture of texture ``node`` (:func:`~OpenGLContext.passes.webgpuscene.texture_texels`), decoded once
        for each image the node holds."""
        image = getattr(node, 'image', None)
        held = self._projector_texels.get(node)
        if held is None or held[0] is not image:
            held = self._projector_texels[node] = (image, webgpuscene.texture_texels(node))
        return held[1]

    def projector_picture(self, device: Device, slot: int, node: Any, texels: np.ndarray) -> None:
        """Stretch ``texels``, the picture of texture ``node``, into layer ``slot`` of the projectors' array, unless it holds them."""
        if self._projector_images is None:
            self._projector_images = device.create_texture(
                webgpulayers.PICTURE_SIZE, webgpulayers.PICTURE_SIZE, TextureFormat.RGBA8_UNORM,
                TextureUsage.SAMPLED | TextureUsage.COPY_DST, layers=webgpulayers.MAX_PROJECTORS)
            self._groups.clear()
        held = self._projector_pictures[slot]
        if held is not None and held[0] is node and held[1] is texels:
            return
        self._projector_images.write(webgpuscene.blit_linear(texels, webgpulayers.PICTURE_SIZE), layer=slot)
        self._projector_pictures[slot] = (node, texels)

    def projector_texture(self, device: Device) -> Texture:
        """The array of the projectors' pictures, or a one-texel stand-in while no projector has cast."""
        return self._projector_images if self._projector_images is not None else self.white_array(device)

    def _lighting_of(self, planned: _Planned) -> Callable[[], Optional[tuple[bytes, Buffer, Buffer]]]:
        """:attr:`~OpenGLContext.passes.webgpunodes.NodeFrame.lighting` for the view ``planned``.

        The plan holds the frame it is asked through, so the answer refers to the plan weakly: a frame's plan is freed
        when the frame is done, with nothing left for the garbage collector.
        """
        held = weakref.ref(planned)

        def lighting() -> Optional[tuple[bytes, Buffer, Buffer]]:
            plan, store = held(), self._light_store
            if plan is None or store is None:
                return None
            return plan.frame_block, store.lights, store.tiles

        return lighting

    def plan_steps(self, solid: list[_Draw], glass: list[_Draw], blended: list[_Draw], apart: bool = False) -> list[_Step]:
        """The colour passes that draw a frame: ``solid`` first, then the glass, then the blended draws.

        Glass that refracts the opaque picture is drawn after a copy of it.  The blended draws are
        runs of weighted ones, which go through the targets of order-independent transparency where the
        definition has it on, and of ones that blend in order; a draw that blends in order after a
        weighted run is drawn over its composite.  The steps that draw glass and blended surfaces are marked
        ``through``; with ``apart`` they are kept out of the solid step, so that a frame can draw them later.
        """
        steps = [_Step('colour', solid)]

        def add(kind: str, draws: list[_Draw]) -> None:
            if kind in ('colour', 'sampled') and steps[-1].kind == kind and not (apart and len(steps) == 1):
                steps[-1].draws.extend(draws)
            else:
                steps.append(_Step(kind, list(draws), through=True))

        def add_in_order(draws: list[_Draw]) -> None:
            # The draws that sample the depth buffer are drawn in passes of their own, which hold it read-only.
            for reads, first, end in webgpuoit.runs_of([d.reads_depth for d in draws]):
                add('sampled' if reads else 'colour', draws[first:end])

        if glass:
            if self.transmission_mode() == 'full':
                add('backdrop', [])
            add('colour', glass)
        if blended and self.oit_enabled():
            for weighted, first, end in webgpuoit.runs_of([d.weighted for d in blended]):
                if weighted:
                    add('weighted', blended[first:end])
                else:
                    add_in_order(blended[first:end])
        elif blended:
            for draw in blended:
                draw.weighted = False
            add_in_order(blended)
        return steps

    @staticmethod
    def pick_events(context: Any) -> list[Any]:
        """The pointer events to resolve this frame: the context's, without the moves no handler would see and with one for each pixel."""
        events = context.getPickEvents()
        if not events:
            return []
        from OpenGLContext.passes.selection import optimized_pick_events  # noqa: PLC0415 the GL pass's module imports GL

        kept = list(optimized_pick_events(events, context.hasMouseMoveHandlers()).values())
        events.clear()
        return kept

    @staticmethod
    def pick_draws(draws: list[_Draw], offset: int = 0) -> tuple[list[_Draw], list[Any]]:
        """The draws of the pick target and the table of paths their ids name, from the frame's shape draws and its layer nodes' draws.

        A layer node that can be picked (:attr:`~OpenGLContext.passes.webgpunodes.NodeDraw.pick`) draws itself with its place in the table as its id.
        Each mesh is drawn on its own, not as part of an instanced group, with its place in the
        table (from 1, after the ``offset`` paths of the parts drawn before it) as its first instance, which the shader writes as its id.  A shape of placements is
        drawn at each, all under its one id.  A shape that cannot be picked is drawn with the id 0, and
        hides what is behind it.
        """
        picks: list[_Draw] = []
        paths: list[Any] = []
        for draw in draws:
            if draw.kind == 'node':
                if draw.pick_node is not None and draw.pickable and not draw.shadow_node:
                    paths.append(draw.path)
                    picked = _Draw(None, b'', None, 'none', 'ccw', False, draw.depth, kind='node')
                    picked.node = webgpunodes.NodeDraw(functools.partial(_pick_record, draw.pick_node, offset + len(paths)), draw.depth)
                    picked.node.drawer = draw.node.drawer
                    picked.pick = True
                    picks.append(picked)
                continue
            if draw.kind not in ('mesh', 'line', 'point') or draw.path is None:
                continue
            if draw.pickable:
                paths.append(draw.path)
            if draw.kind != 'mesh':
                # Lines and points: the id goes in the block, since a point's instance index is its place in the set.
                ident = offset + len(paths) if draw.pickable else webgpupick.NOTHING
                block = draw.block if draw.square_tail is None else draw.block[:-len(draw.square_tail)] + draw.square_tail
                made = _Draw(draw.mesh, webgpuscene.with_pick_id(block, ident), None, 'none', 'ccw', False,
                             draw.depth, kind=draw.kind)
                made.pick = True
                picks.append(made)
                continue
            if draw.placements is None:
                blocks = [draw.block]
            else:
                assert draw.model_view is not None
                joined = webgpuscene.placed_blocks(draw.model_view, draw.placements, draw.tail)
                blocks = [joined[at:at + webgpuscene.OBJECT_BYTES] for at in range(0, len(joined), webgpuscene.OBJECT_BYTES)]
            for block in blocks:
                made = _Draw(draw.mesh, block, draw.resources, draw.cull, draw.front_face, False, draw.depth,
                             kind='mesh', mapping=draw.mapping, extras=draw.extras)
                made.skin = draw.skin
                made.features = draw.features
                made.pick, made.first_instance = True, offset + len(paths) if draw.pickable else webgpupick.NOTHING
                picks.append(made)
        return picks, paths

    def oit_enabled(self) -> bool:
        """Whether blended surfaces are drawn order-independently: the definition's ``orderIndependentTransparency``."""
        from OpenGLContext.passes import oit  # noqa: PLC0415 the GL pass's module imports GL

        return oit.enabled(self.context)

    def plan_shadows(self, planned: '_Planned', context: Any, walked: Any, lamps: list,
                     projection: np.ndarray, model_view: np.ndarray, size: tuple[int, int]) -> None:
        """Work out the shadow maps of the frame and the draws that fill them; none where shadows are off.

        A map whose light, casters and size are those it was last drawn from is not drawn again (:class:`~OpenGLContext.passes.webgpushadow.ShadowMemory`),
        and a frame whose lights, casters, camera and settings are those of the frame before fits and culls nothing.
        """
        memory = self._shadow_memory
        if not renderoptions.flag(context, 'shadows', renderoptions.env_flag_once('OPENGLCONTEXT_SHADOWS', True)):
            memory.unshadowed()
            return
        planned.lamps = lamps
        planned.map_casters, planned.map_crowd_casters = planned.loose_casters + planned.stored_casters, planned.crowd_casters
        stored_cast = planned.stored_casters
        loose_cast = planned.loose_casters
        if self._traced:
            # Surfaces trace the casters rays meet, and read maps of the rest; no layer node's draw samples a map.  The shapes the
            # static store holds are triangles where their arrays put them, which rays meet unless they say they are not in the ray scene.
            loose_cast = [draw for draw in planned.loose_casters if not _rays_meet(draw) and not draw.proxied]
            stored_cast = self.stored_map_casters(planned.stored_casters, self._traced_figures)
            planned.map_casters = loose_cast + stored_cast
            planned.map_crowd_casters = [batch for batch in planned.crowd_casters if batch.skin is not None]
        planned.cast_figures = self.cast_figures(stored_cast)
        planned.cast_others = loose_cast + planned.cast_figures.others
        facts = self._lamp_facts
        assert facts is not None, 'the lamps are asked of before the shadows are planned'
        casting = facts.casting
        lamps_lit = webgpushadow.lamp_shadows(planned.lamp_lights)
        if not (casting or lamps_lit is not None) or not (planned.map_casters or planned.node_casters or planned.map_crowd_casters):
            memory.unshadowed()
            return
        resolution = facts.resolution
        cascades = self.shadow_cascades(context)
        soft = renderoptions.flag(context, 'shadowsSoft', renderoptions.env_flag_once('OPENGLCONTEXT_SHADOWS_SOFT', False))
        distance = renderoptions.number(context, 'shadowDistance', 0.0)
        reads = self.source_reads(context)
        settings = (resolution, cascades, soft, distance, self.instancing_enabled(), self.instance_minimum(), reads)
        lit_by = self.shadow_lamps(lamps, model_view, projection, settings)
        if lamps_lit is not None:
            lit_by.values.append((planned.lamp_base, lamps_lit.position.tobytes(), lamps_lit.facing.tobytes(), lamps_lit.source.tobytes(),
                                  lamps_lit.reach.tobytes(), lamps_lit.world.tobytes()))
        made_of = self.shadow_casters(planned)
        kept = memory.last
        unchanged = kept is not None and memory.casters is not None and made_of.same(kept.casters)
        if memory.reuse and kept is not None and unchanged and lit_by.same(kept.lamps):
            plan, planned.shadow_block, keys = kept.plan, kept.block, kept.keys
            planned.shadows = plan
            planned.layer_kept = [True] * len(keys)
            planned.layer_draws = [[] for _ in keys]
            planned.layer_blocks = list(kept.layer_blocks)
            planned.shadow_pending = (lit_by, made_of, memory.casters, plan, kept.block, kept.layer_blocks, keys, *self.shadow_textures(plan))
            return
        made = memory.casters if unchanged and memory.casters is not None else webgpushadow.CasterSet(made_of)
        boxes: list[list[np.ndarray]] = []

        def crowd_boxes() -> list[np.ndarray]:
            """The world boxes of the crowds' casters, made once and only where the maps are fitted or drawn."""
            if not boxes:
                boxes.append(webgpuscene.world_corners_of([(each.local(), each.worlds) for each in planned.map_crowd_casters]))
            return boxes[0]

        policy = webgpushadow.map_policy(traced=self._traced, node_casters=bool(planned.node_casters))
        self.make_caster_arrays(context, walked, planned, made, crowd_boxes, policy)
        def view_planes() -> Any:
            return frustum.Frustum.fromViewingMatrix(np.dot(model_view, projection).astype('f'), normalize=1).planes

        plan = webgpushadow.plan_shadows(
            lamps, (), model_view, projection, arrays=made.arrays, needed=made.arrays[1] if policy.reach_only and made.arrays is not None else None,
            previous=None if kept is None else kept.plan, candidates=facts.casting_at,
            resolution=resolution, cascades=settings[1], soft=soft, distance=distance, view_planes=view_planes)
        if lamps_lit is not None and made.arrays is not None:
            plan.source_reads = reads
            webgpushadow.plan_lamps(plan, lamps_lit, made.arrays[1], view_planes())
        if not plan.layers and not plan.faces:
            memory.unshadowed()
            return
        planned.shadows = plan
        planned.shadow_block = webgpushadow.pack_shadows(plan, model_view, lamp_index=planned.lamp_index)
        maps, cubes = self.shadow_textures(plan)
        steady = moving = None
        if policy.reach_only or not planned.node_casters:
            # The first set of columns is the casters that are one draw each of a mesh at a place; the others, and the lines and points, are what moves.
            # A frame whose maps are all of the shapes in the columns (no layer node casts) keeps a map that sees none of what moves.
            if made.drawn is webgpushadow._UNSET:
                made.drawn = self.shadow_casting(planned, crowd_boxes())
            steady, streams = made.drawn[1][0], made.drawn[2]
            moving = np.concatenate([*(each.boxes for each in made.drawn[1][1:]), streams])
        keys = webgpushadow.map_keys(plan, made, size, steady, moving)
        mapped = len(plan.layers)
        planned.layer_kept = memory.kept('maps', maps, keys[:mapped]) + memory.kept('cubes', cubes, keys[mapped:])
        self.shadow_layer_draws(planned, plan, crowd_boxes, made)
        planned.shadow_pending = (lit_by, made_of, made, plan, planned.shadow_block, planned.layer_blocks, keys, maps, cubes)

    def cast_figures(self, stored: list[_Draw]) -> _CastFigures:
        """``stored``, the draws of what the static store's shapes cast, split into the posed figures and the rest; kept while the list is the one a kept walk holds."""
        held = self._cast_figures
        if held is None or held.casters is not stored:
            held = self._cast_figures = _CastFigures(stored)
        return held

    def stored_map_casters(self, casters: list[_Draw], figures: bool) -> list[_Draw]:
        """The casters of the static store, ``casters``, that rays do not meet and no proxy stands for: what a traced frame's maps hold of them.
        Where ``figures`` is true the figures posed in the ray scene (:attr:`_Draw.posed_rays`) are met by rays as well.

        A caster's ``rays``, ``posed_rays`` and ``proxied`` are those of its entry, so the answer is kept while the list is the one a kept walk holds.
        """
        held = self._stored_map_casters
        if held is None or held[0] is not casters or held[1] != figures:
            held = self._stored_map_casters = (
                casters, figures, [draw for draw in casters if not draw.rays and not draw.proxied and not (figures and draw.posed_rays)])
        return held[2]

    def stored_token(self, plan: '_Planned', name: str, wanted: Callable[[Any], Any]) -> tuple[int, ...]:
        """The identities of the entries of ``plan`` that ``wanted`` is true of: kept with the walk the entries were found by while it answers frames, else made."""
        walk = plan.kept_walk()
        if walk is not None:
            return walk.token(name, self._store.generation, wanted)
        stored = plan.stored
        return tuple(itertools.compress(map(id, stored), map(wanted, stored)))  # noqa: OGC131 the plan holds the entries

    def moving_entries(self, plan: '_Planned') -> list[webgpustore.Entry]:
        """The entries of ``plan`` that moved lately, in the order of their columns."""
        walk = plan.kept_walk()
        if walk is not None:
            return walk.among('moving', self._store.generation, self._store.dynamic_entries)
        return sorted((entry for entry in plan.stored if entry.dynamic), key=operator.attrgetter('slot'))

    def posed_entries(self, plan: '_Planned') -> list[webgpustore.Entry]:
        """The entries of ``plan`` that are skinned figures (:attr:`~OpenGLContext.passes.webgpustore.Entry.posed`)."""
        walk = plan.kept_walk()
        if walk is not None:
            return walk.among('posed', self._store.generation, self._store.posed_entries)
        return [entry for entry in plan.stored if entry.posed]

    def ray_figures(self, plan: '_Planned') -> list[webgpustore.Entry]:
        """The figures of ``plan`` that are posed in its ray scene (:func:`_traced_figure`)."""
        walk = plan.kept_walk()
        if walk is not None:
            store = self._store
            return walk.among('traced', store.generation, lambda: filter(_traced_figure, store.posed_entries()))
        return [entry for entry in plan.stored if _traced_figure(entry)]

    def stored_caster_arrays(self, plan: '_Planned') -> Optional[tuple[np.ndarray, np.ndarray]]:
        """The world points and boxes of what the shapes of the static store cast.

        The entries that stand still are made again only where the set of entries changes, the entries that moved lately each time.
        """
        stored = plan.stored
        token = (self._store.generation, self.stored_token(plan, 'casts', _CASTS))
        held = self._stored_arrays
        if held is None or held[0] != token:
            records = [(None, None, entry.world, entry.static.volume, None, entry)
                       for entry in stored if not entry.dynamic and entry.static.casts and entry.static.volume is not None]
            held = self._stored_arrays = (token, webgpushadow.caster_arrays(records, rows=self._caster_rows))
        plain = [entry for entry in self.moving_entries(plan) if entry.static.casts and entry.static.volume is not None]
        # A figure casts from the box of its pose.
        entries = self.posed_entries(plan)
        held_figures = self._posed_casting
        if held_figures is None or held_figures.entries is not entries:
            held_figures = self._posed_casting = _PosedCasting(entries)
        figures = None
        if len(held_figures.slots):
            versions = SKIN_STATE.versions[held_figures.skin_slots]
            stale = np.flatnonzero(versions != held_figures.versions)
            if len(stale):
                held_figures.local[stale] = np.asarray(self.posed_boxes([held_figures.skins[row] for row in stale.tolist()]))
                held_figures.versions[stale] = versions[stale]
            figures = webgpushadow.box_arrays([webgpuscene.world_corners(held_figures.local, self._store.worlds_at(held_figures.slots))])
        return webgpushadow.join_arrays(held[1], webgpushadow.entry_arrays(plain) if plain else None, figures)

    def make_caster_arrays(self, context: Any, walked: Any, planned: '_Planned', made: webgpushadow.CasterSet,
                           crowd_boxes: Callable[[], list[np.ndarray]], policy: webgpushadow.MapPolicy) -> None:
        """Give ``made`` the world points and boxes the maps of ``planned`` are fitted to, where it has none."""
        if made.arrays is webgpushadow._UNSET:
            if policy.reach_only:
                # The maps hold these casters and no others, so they are what the maps are fitted to and what a light's reach is tested against.
                if made.drawn is webgpushadow._UNSET:
                    made.drawn = self.shadow_casting(planned, crowd_boxes())
                made.arrays = webgpushadow.box_arrays([made.drawn[2], *(columns.boxes for columns in made.drawn[1])])
            else:
                known = planned.stored_by_shape
                loose = [each for each in walked.shapes if each[0] not in planned.crowd_shapes and each[0] not in known
                         and (each[0], id(each[1])) not in known]  # noqa: OGC131 the walk holds the path
                made.arrays = webgpushadow.join_arrays(
                    self.stored_caster_arrays(planned),
                    webgpushadow.caster_arrays(webgpushadow.caster_records([*loose, *planned.layer_casters], _TextMode(context)), crowd_boxes(),
                                               rows=self._caster_rows))

    def plan_capture_shadows(self, context: Any, walked: Any, planned: '_Planned', zones: list['_Planned'], probes: list['_Planned']) -> None:
        """The shadow maps the captures of the frame read, those of a zone's cube (``zones``) and of the light-probe grid
        (``probes``), and the draws that fill them.

        The view's cascades are fitted to the camera, and a cube capture looks every way from its point, so each of the two has
        maps of its own: cascades that are cubes about the middle of the points captured from, and a map for every light
        that casts, in view or not.  ``planned`` is the plan navigation drives, whose casters they are drawn from and whose
        ``layer_draws`` they are added to.
        """
        planned.capture_maps = []
        facts = self._lamp_facts
        if (facts is None or not (facts.casting or planned.lamp_lights is not None)
                or not renderoptions.flag(context, 'shadows', renderoptions.env_flag_once('OPENGLCONTEXT_SHADOWS', True))
                or not (planned.map_casters or planned.node_casters or planned.map_crowd_casters)):
            return
        for name, captures in (('zones', zones), ('probes', probes)):
            if captures:
                self.plan_capture_maps(context, walked, planned, facts, name, captures)

    def plan_capture_maps(self, context: Any, walked: Any, planned: '_Planned', facts: '_LampFacts', name: str, captures: list['_Planned']) -> None:
        """The maps the ``captures`` of one kind (``name``) read (:meth:`plan_capture_shadows`)."""
        device = self._device
        assert device is not None
        boxes: list[list[np.ndarray]] = []

        def crowd_boxes() -> list[np.ndarray]:
            if not boxes:
                boxes.append(webgpuscene.world_corners_of([(each.local(), each.worlds) for each in planned.map_crowd_casters]))
            return boxes[0]

        made = planned.shadow_pending[2] if planned.shadow_pending is not None else webgpushadow.CasterSet(self.shadow_casters(planned))
        policy = webgpushadow.map_policy(traced=self._traced, node_casters=bool(planned.node_casters))
        self.make_caster_arrays(context, walked, planned, made, crowd_boxes, policy)
        centres = np.array([self.capture_centre(each) for each in captures], dtype=np.float64)
        middle = centres.mean(axis=0)
        plan = webgpushadow.plan_shadows(
            planned.lamps, (), np.identity(4), np.identity(4), arrays=made.arrays,
            needed=made.arrays[1] if policy.reach_only and made.arrays is not None else None, candidates=facts.casting_at,
            resolution=facts.resolution, cascades=self.shadow_cascades(context),
            soft=renderoptions.flag(context, 'shadowsSoft', renderoptions.env_flag_once('OPENGLCONTEXT_SHADOWS_SOFT', False)),
            distance=renderoptions.number(context, 'shadowDistance', 0.0), around=(middle, float(np.linalg.norm(centres - middle, axis=1).max())))
        lamps_lit = webgpushadow.lamp_shadows(planned.lamp_lights)
        if lamps_lit is not None and made.arrays is not None:
            plan.source_reads = self.source_reads(context)
            webgpushadow.plan_lamps(plan, lamps_lit, made.arrays[1])
        if not plan.layers and not plan.faces:
            return
        held_maps, held_cubes = self._capture_textures.get(name, (None, None))
        if plan.layers:
            held_maps = self.depth_array(device, held_maps, plan.resolution, len(plan.layers))
        if plan.faces:
            held_cubes = self.depth_array(device, held_cubes, plan.cube_resolution, len(plan.faces), cube=True)
        self._capture_textures[name] = (held_maps, held_cubes)
        maps = held_maps if plan.layers and held_maps is not None else self.shadow_maps(device, None)
        cubes = held_cubes if plan.faces and held_cubes is not None else self.shadow_cubes(device, None)
        added = len(plan.layers) + len(plan.faces)
        blocks, draws, kept = planned.layer_blocks, planned.layer_draws, planned.layer_kept
        planned.layer_blocks, planned.layer_kept = [], [False] * added
        self.shadow_layer_draws(planned, plan, crowd_boxes, made)
        planned.capture_maps.append((len(draws), maps, len(plan.layers), cubes))
        planned.layer_blocks = [*blocks, *planned.layer_blocks]
        planned.layer_draws = [*draws, *planned.layer_draws]
        planned.layer_kept = [*(kept or [False] * len(draws)), *([False] * added)]
        for each in captures:
            each.reads_shadows, each.own_maps = True, (maps, cubes)
            each.shadow_block = webgpushadow.pack_shadows(plan, each.model_view, lamp_index=each.lamp_index)

    @staticmethod
    def capture_centre(plan: '_Planned') -> np.ndarray:
        """The point in the world a capture's plan looks from."""
        assert plan.model_view is not None
        return np.asarray(np.linalg.inv(np.asarray(plan.model_view, dtype=np.float64))[3, :3])

    @staticmethod
    def source_reads(context: Any) -> int:
        """The reads of a lamp's map across its source (``shadowSourceReads``)."""
        return int(renderoptions.number(context, 'shadowSourceReads',
                                        renderoptions.env_number_once('OPENGLCONTEXT_SHADOW_SOURCE_READS', 32, integer=True)))

    def shadow_cascades(self, context: Any) -> int:
        """The cascades of a directional light this frame: the definition's ``shadowCascades`` where it names a count, else the frame rate's (:class:`~OpenGLContext.passes.shadowcascades.CascadeCount`).

        The frame rate may add a second cascade; the GL pass adds a third and a fourth where the device says it has the memory, which a WebGPU device does not say.
        """
        pinned = int(renderoptions.number(context, 'shadowCascades', renderoptions.env_number_once('OPENGLCONTEXT_SHADOW_CASCADES', 0, integer=True)))
        if pinned:
            return max(1, min(pinned, webgpushadow.MAX_CASCADES))
        counter = getattr(context, 'frameCounter', None)
        return self._cascade_count.next(counter.recentFps() if counter is not None else 0.0, webgpushadow.DEFAULT_CASCADES)

    def shadow_textures(self, plan: webgpushadow.ShadowPlan) -> tuple[Texture, Texture]:
        """The depth array of the plan's maps and the one of its cubes, made where they are not there."""
        device = self._device
        assert device is not None
        return self.shadow_maps(device, plan), self.shadow_cubes(device, plan)

    def shadow_lamps(self, lamps: list, model_view: np.ndarray, projection: np.ndarray, settings: tuple) -> webgpushadow.MapInputs:
        """What the frame's shadow plan is made from besides its casters: the lamps, the camera that cascades are fitted to, and the settings.

        The lamps' nodes and the matrices of the places of those that cast are made again where the lamp table's rows or places were.
        """
        key = (self._lamp_table.epoch, self._lamp_table.placed_version)
        held = self._lamp_objects
        if held is not None and held[0] == key:
            objects = held[1]
        else:
            objects = []
            for node, path, _matrix in lamps:
                objects.append(node)
                if getattr(node, 'shadows', True):
                    webgpushadow.watch_light(node)
                    objects.append(path.transformMatrix())
            self._lamp_objects = (key, objects)
        return webgpushadow.MapInputs(objects, [webgpushadow.lights_generation(), settings, model_view.tobytes(), projection.tobytes()])

    def shadow_casters(self, planned: '_Planned') -> webgpushadow.MapInputs:
        """What the frame's shadows are cast from: each caster's mesh, world and pose, the crowds, and each layer node's own key."""
        objects: list[Any] = []
        values: list[Any] = [shapestate.generation(), self.instancing_enabled(), self.instance_minimum(), self._traced]
        dynamic = False
        split = planned.cast_figures
        assert split is not None, 'the maps are planned after the casters are split'
        if split.figures:
            # The store's figures by the world each one's column holds and the count of each pose.
            values += (self._posed_stamp, self._store.worlds_at(split.slots).tobytes(), SKIN_STATE.versions[split.skin_slots].tobytes())
        for draw in planned.cast_others:
            objects += (draw.mesh, draw.world)
            if draw.skin is not None:
                objects.append(draw.skin)
                values.append(draw.skin.skin_version)
            if draw.clipped or draw.waved:
                dynamic = True
            if draw.placements is not None:
                values.append(np.asarray(draw.placements, dtype=np.float64).tobytes())
        for batch in planned.map_crowd_casters:
            objects.append(batch.mesh)
            values += (batch.worlds.tobytes(), None if batch.joints is None else batch.joints.tobytes(), batch.poses)
        for drawer, path in planned.node_casters:
            found = drawer.shadow_key(path)
            if found is None:
                dynamic = True
                continue
            objects.append(drawer)
            objects.extend(found[0])
            values.append(found[1])
        return webgpushadow.MapInputs(objects, values, dynamic)

    @staticmethod
    def shadow_layer_list(plan: webgpushadow.ShadowPlan) -> list[tuple[bool, webgpushadow.ShadowLayer, np.ndarray]]:
        """Each of the plan's maps, the layers of the depth array and then the faces of the cubes: whether it is a face, the layer, and its projection in WebGPU's clip space."""
        return [(faces, layer, webgpuscene.cube_face_clip(layer.projection) if faces else webgpuscene.webgpu_clip(layer.projection))
                for faces, layers in ((False, plan.layers), (True, plan.faces)) for layer in layers]

    def shadow_layer_draws(self, planned: '_Planned', plan: webgpushadow.ShadowPlan, crowd_boxes: Callable[[], list[np.ndarray]],
                           made: webgpushadow.CasterSet) -> None:
        """The draws of each of the plan's maps that is to be drawn, and the block each map's draws read."""
        maps = self.shadow_layer_list(plan)
        # A map that holds no caster has no draws: it is the clear of its depth.
        kept = [holds or layer.empty for holds, (_faces, layer, _clip) in zip(planned.layer_kept, maps, strict=True)]
        for faces, _layer, clip in maps:
            planned.layer_blocks.append(webgpuscene.pack_layer_frame(clip, plan.cube_resolution if faces else plan.resolution))
        planned.layer_draws = [[] for _ in maps]
        if all(kept):
            return
        if made.drawn is webgpushadow._UNSET:
            made.drawn = self.shadow_casting(planned, crowd_boxes())
        streams, column_sets, stream_boxes = made.drawn
        device = self._device
        stride = webgpucasters.object_stride(device.uniform_alignment if device is not None else 1)
        left: dict[int, list[np.ndarray]] = {}
        for (faces, layer, clip), drawn, holds in zip(maps, planned.layer_draws, kept, strict=True):
            if holds:
                continue
            view = np.asarray(layer.view, dtype=np.float64)
            leave: Optional[list[np.ndarray]] = None
            if layer.home is not None:
                # A lamp's maps leave out the shape it was made from and every shape that lets light through; once for its six faces.
                leave = left.get(layer.slot)
                if leave is None:
                    leave = left[layer.slot] = [columns.clear | columns.at_place(*layer.home, webgpushadow.SAME_PLACE) for columns in column_sets]
            for number, columns in enumerate(column_sets):
                found = columns.seen(view, layer.projection, stride, None if leave is None else leave[number])
                if found is not None:
                    drawn.extend(_shadow_instances(mesh, records, count, skin) for mesh, skin, count, records in found.batches)
                    if len(found.rows):
                        drawn.append(_CasterRun(columns, found, stride))
            if streams:
                drawn += [_stream_shadow_draw(d, np.dot(_world_of(d), view)) for d, seen in zip(
                    streams, webgpushadow.inside_frustum(stream_boxes, view, layer.projection)) if seen]
            for drawer, path in planned.node_casters:
                drawn += self.node_shadow_draws(drawer, path, planned.node_frame, view, clip, plan.cube_resolution if faces else plan.resolution)

    def shadow_casting(self, planned: '_Planned', crowd_boxes: list[np.ndarray]) -> tuple:
        """What the casters of a frame are drawn into every map from: the line and point casters, the casters drawn singly and at each placement and
        the instanced batches (mesh, worlds, first joints, boxes and the geometry that poses them) as columns
        (:class:`~OpenGLContext.passes.webgpucasters.CasterColumns`), and the line and point casters' boxes."""
        # Lines and points cast too, as vertices drawn singly; triangles may be drawn instanced.
        assert planned.cast_figures is not None, 'the maps are planned after the casters are split'
        figures, cast_by_others = planned.cast_figures, planned.cast_others
        streams = [d for d in cast_by_others if d.kind != 'mesh']
        casters = [d for d in cast_by_others if d.kind == 'mesh']
        # A clipped caster reads its planes and a waved one its wave, so each is drawn alone.
        alone = [d for d in casters if d.clipped or d.waved]
        casters = [d for d in casters if not d.clipped and not d.waved]
        # What stands still, a mesh at a place or at each of its placements, is made into columns once for as long as the same meshes are at the same places; the rest is made each frame.
        steady, moved = self.steady_casters([d for d in casters if d.skin is None])
        casters = [*(d for d in casters if d.skin is not None), *moved]
        groups: list[tuple[Any, list[_Draw]]] = []
        if self.instancing_enabled():
            groups, casters = webgpuscene.caster_groups(casters, self.instance_minimum())
        # A caster that draws alone is drawn at each of its placements, a skinned or clipped or waved shape of an InstancedShape included.
        casters = [*casters, *alone]
        placed = [(each, world) for each in casters for world in _placed_worlds(each)]
        # Each batch of instanced casters: its mesh, the worlds, first joints and world boxes of its instances, and a geometry that poses it.
        batches: list[tuple[_Mesh, np.ndarray, Optional[np.ndarray], np.ndarray, Any]] = []
        clear_batches: list[np.ndarray] = []
        for mesh, members in groups:
            each_worlds = [np.asarray(_placed_worlds(d)).reshape(-1, 4, 4) for d in members]
            clear_batches.append(np.repeat([_lets_through(d) for d in members], [len(each) for each in each_worlds]))
            worlds = np.concatenate(each_worlds)
            if members[0].skin is None:
                batches.append((mesh, worlds, None, webgpuscene.world_corners(mesh.corners(), worlds), None))
                continue
            # Figures of one build are posed from ranges of their own: each instance carries its figure's first joint and box.
            counts = [len(each) for each in each_worlds]
            batches.append((mesh, worlds, np.repeat([webgpuskin.scope_joint(d.tail) for d in members], counts),
                            webgpuscene.world_corners(np.repeat(self.posed_boxes([d.skin for d in members]), counts, axis=0), worlds),
                            members[0].skin))
        # A posed figure that is a crowd of one is a single caster: one draw of a map's set of them records it with the others, where a batch is a draw of its own.
        lone: list[tuple[_CasterBatch, np.ndarray]] = []
        for each, box in zip(planned.map_crowd_casters, crowd_boxes, strict=True):
            if each.skin is not None and each.joints is not None and len(each.worlds) == 1:
                lone.append((each, box[0]))
            else:
                batches.append((each.mesh, each.worlds, each.joints, box, each.skin))
                clear_batches.append(np.zeros(len(each.worlds), dtype=bool))
        single_worlds = np.asarray([world for _each, world in placed]).reshape(-1, 4, 4)
        single_boxes = webgpuscene.world_corners(
            np.asarray([webgpustate.raised(d.mesh.corners(), d.reach) if d.reach else d.mesh.corners() if d.skin is None
                        else self.posed_box(d.skin) for d, _world in placed]).reshape(-1, 8, 3), single_worlds)
        stream_boxes = webgpuscene.world_corners(
            np.asarray([d.mesh.corners() for d in streams]).reshape(-1, 8, 3),
            np.asarray([_world_of(d) for d in streams]).reshape(-1, 4, 4))
        # What a map draws of a caster is its mesh in the light's view, which a posed, clipped or waved one reads the rest of its block from: the draws
        # that differ in nothing else are one template.
        templates: dict[tuple, _Draw] = {}
        rows = []
        for (d, world), box in zip(placed, single_boxes, strict=True):
            key = (d.mesh, d.skin is not None, d.clipped, d.waved)
            template = templates.get(key)
            if template is None:
                template = templates[key] = _shadow_draw(d, b'')
            rows.append((template, key, world, box, d.tail if d.skin is not None or d.clipped or d.waved else b''))
        for each, box in lone:
            key = (each.mesh, True, False, False)
            assert each.joints is not None, 'a lone figure is made of a batch that has its first joint'
            tail = bytes(webgpucasters.TAIL_BYTES - 4) + struct.pack('<f', float(each.joints[0]))
            template = templates.get(key)
            if template is None:
                posed = _Draw(each.mesh, b'', None, 'none', 'ccw', False, 0.0, kind='mesh')
                posed.skin = each.skin
                template = templates[key] = _shadow_draw(posed, b'')
            rows.append((template, key, each.worlds[0], box, tail))
        others = webgpucasters.CasterColumns.of(rows, batches)
        others.clear = np.concatenate([np.array([_lets_through(d) for d, _world in placed] + [False] * len(lone), dtype=bool), *clear_batches])
        column_sets = [steady, others]
        if figures.figures:
            column_sets.append(self.figure_casters(figures))
        return streams, column_sets, stream_boxes

    def figure_casters(self, split: _CastFigures) -> webgpucasters.CasterColumns:
        """The casters of the static store's posed figures (``split.figures``) as columns: one template for each mesh, the first joint of each figure's range, its world and the box of
        its pose.

        The columns are made again where the figures or the palette's ranges change (:meth:`pose_stored` gives each caster its first joint then), and a frame
        writes their worlds and boxes into them in place, the worlds from the store's columns: the box of a figure in its own space is made again where its pose's ``skin_version`` changed.
        """
        held = self._figure_casters
        figures = split.figures
        if held is None or held.stamp != self._posed_stamp or held.casters is not figures:
            templates: dict[Any, _Draw] = {}
            rows = []
            for d in figures:
                key = (d.mesh, True, False, False)
                template = templates.get(key)
                if template is None:
                    template = templates[key] = _shadow_draw(d, b'')
                rows.append((template, key, _world_of(d), np.zeros((8, 3)), d.tail))
            held = _FigureCasters(figures, self._posed_stamp, webgpucasters.CasterColumns.of(rows), np.full(len(figures), -1, dtype=np.int64),
                                  np.zeros((len(figures), 8, 3)))
        columns = held.columns
        columns.clear = np.array([_lets_through(d) for d in figures], dtype=bool)
        worlds = self._store.worlds_at(split.slots)
        versions = SKIN_STATE.versions[split.skin_slots]
        stale = np.flatnonzero(versions != held.versions)
        if len(stale):
            held.local[stale] = webgpuskin.posed_corners_of([figures[row].skin for row in stale.tolist()])
            held.versions[stale] = versions[stale]
        columns.worlds[:] = worlds
        columns.boxes[:] = webgpuscene.world_corners(held.local, worlds)
        self._figure_casters = held
        return columns

    def steady_casters(self, plain: list[_Draw]) -> tuple[webgpucasters.CasterColumns, list[_Draw]]:
        """The columns of those of the casters ``plain`` (a mesh at a place, or at each of its placements) that have stood still for :data:`STILL_FRAMES` frames, and the others.

        The columns are kept while the same meshes are at the same places and instancing is as it was.  A caster placed again has another world array (a path's matrix is the
        same object until it changes), and from then on is one of the casters answered second, made into columns with the frame's moving casters, until it has stood still
        for the frames again.  Placements are compared by what they hold, since the array of a shape's may be another each frame or be edited in place.  The columns are made again where a caster joins or leaves them, so a car that drives past does not make them again each frame.
        """
        settings = (self.instancing_enabled(), self.instance_minimum())
        meshes = list(map(_MESH, plain))
        worlds = list(map(_WORLD, plain))
        clear = list(map(_lets_through, plain))
        spots = [None if d.placements is None else np.asarray(d.placements).tobytes() for d in plain]
        held = self._steady_casters
        count = len(plain)
        quiet = np.full(count, STILL_FRAMES, dtype=np.int32)
        if held is not None and held[0] == settings and len(held[1]) == count and all(map(operator.is_, held[1], meshes)) and held[6] == clear:
            moved = np.fromiter(map(operator.is_not, held[2], worlds), dtype=bool, count=count)
            if spots != held[7]:
                moved |= np.fromiter(map(operator.ne, held[7], spots), dtype=bool, count=count)
            quiet = np.minimum(np.where(moved, 0, held[4] + 1), STILL_FRAMES).astype(np.int32)
            still = quiet >= STILL_FRAMES
            if np.array_equal(still, held[5]):
                self._steady_casters = (settings, meshes, worlds, held[3], quiet, still, clear, spots)
                return held[3], list(itertools.compress(plain, ~still))
        still = quiet >= STILL_FRAMES
        made = self.steady_columns(list(itertools.compress(plain, still)), settings)
        self._steady_casters = (settings, meshes, worlds, made, quiet, still, clear, spots)
        return made, list(itertools.compress(plain, ~still))

    def steady_columns(self, steady: list[_Draw], settings: tuple[bool, int]) -> webgpucasters.CasterColumns:
        """The shadow columns of the casters ``steady``: those of a mesh that at least ``settings[1]`` share are batches where instancing is on, the rest one row each.

        A caster of placements is a row for each.
        """
        groups: list[tuple[Any, list[_Draw]]] = []
        singles = steady
        if settings[0]:
            groups, singles = webgpuscene.caster_groups(steady, settings[1])
        batches = []
        clear: list[bool] = []
        for mesh, members in groups:
            each_worlds = [np.asarray(_placed_worlds(d)).reshape(-1, 4, 4) for d in members]
            stacked = np.concatenate(each_worlds)
            batches.append((mesh, stacked, None, webgpuscene.world_corners(mesh.corners(), stacked), None))
            for d, worlds in zip(members, each_worlds, strict=True):
                clear.extend([_lets_through(d)] * len(worlds))
        placed = [(d, world) for d in singles for world in _placed_worlds(d)]
        boxes = webgpuscene.world_corners(np.asarray([d.mesh.corners() for d, _world in placed]).reshape(-1, 8, 3),
                                          np.asarray([world for _d, world in placed]).reshape(-1, 4, 4))
        templates: dict[Any, _Draw] = {}
        rows = []
        for (d, world), box in zip(placed, boxes, strict=True):
            template = templates.get(d.mesh)
            if template is None:
                template = templates[d.mesh] = _shadow_draw(d, b'')
            rows.append((template, (d.mesh, False, False, False), world, box, b''))
        columns = webgpucasters.CasterColumns.of(rows, batches)
        columns.clear = np.array([*(_lets_through(d) for d, _world in placed), *clear], dtype=bool)
        return columns

    @staticmethod
    def follow_background(walked: Any, x3d_lit: bool) -> None:
        """Register the bound background's panorama as the environment, as the GL pass does.

        With ``x3d_lit``, a Background's sky and ground colours are an environment too
        (:func:`~OpenGLContext.passes.ibl.follow_background`).
        """
        from OpenGLContext.passes import ibl

        bound = binding.current_path([p for _n, p in walked.backgrounds])
        ibl.follow_background(None if bound is None else bound[-1], gradients=x3d_lit)

    def environment(self, context: Any, document: bool, scene_lit: bool, camera: np.ndarray, walked: Any
                    ) -> tuple[tuple[int, float, float, float], np.ndarray]:
        """The environment light of the frame and the camera's eye-to-world matrix.

        The mode is the GL pass's choice for the definition's ``ibl``: ``full`` is the prefiltered
        probe, ``analytic`` the studio sky, ``off`` none, and ``auto`` the probe on a hardware adapter
        and the sky on a software one, dropping to the sky while the frame rate is low (:meth:`adapted_mode`).
        A document's own lighting turns the studio off and keeps an environment the scene supplies.  The
        tuple is the mode's code, the intensity, the fill of a non-metal and the probe's highest mip level.
        """
        from OpenGLContext.passes import ibl

        device = self._device
        assert device is not None
        requested = renderoptions.choice(context, 'ibl', 'auto')
        renderer = device.description + (' software' if device.software else '')
        base = ibl.resolve_ibl_mode(renderer, requested=requested, probe=lambda: True)
        base = self.adapted_mode(context, requested, base)
        source = self.environment_source(walked) if base == 'full' else None
        mode = ibl.scene_mode(base, source, document)
        probe = None
        if mode == 'full' and source is not None:
            probe = self.probe_for(device, source)
            if probe is None:
                mode = ibl.scene_mode('analytic', None, document)
        self._lit_by = probe
        intensity = float(renderoptions.number(
            context, 'iblIntensity', renderoptions.env_number('OPENGLCONTEXT_IBL_INTENSITY', 1.0)))
        studio = float(renderoptions.number(
            context, 'iblStudioFill', renderoptions.env_number('OPENGLCONTEXT_IBL_STUDIO_FILL', ibl.STUDIO_FILL)))
        return ((ibl.MODE_CODE[mode], intensity, ibl.fill_scale(mode, probe, scene_lit, studio),
                 0.0 if probe is None else probe.max_lod),
                webgpuscene.inverse_of(camera))

    def adapted_mode(self, context: Any, requested: str, base: str) -> str:
        """``base``, the mode the definition asks for, as the frame rate lets it be drawn this frame.

        ``auto`` drops from ``full`` to ``analytic`` while the recent frame rate stays under the floor of
        :class:`~OpenGLContext.passes.ibl.IBLController` and climbs back with headroom, as the GL pass's
        does; a mode that was named, and any frame of a capture, is drawn as it is.
        """
        from OpenGLContext.passes import ibl

        controller = self._ibl_controller
        if controller is None or controller.base_mode != base:
            controller = self._ibl_controller = ibl.IBLController(
                base, adaptive=ibl.ibl_is_adaptive(requested, capturing=bool(getattr(context, 'renderingForCapture', False))))
        counter = getattr(context, 'frameCounter', None)
        return controller.effective_mode(counter.recentFps() if counter is not None else 0.0)

    @staticmethod
    def environment_scopes(walked: Any) -> 'lightscope.ScopeMasks':
        """The scope of the scene's EnvironmentLight where its ``global`` is false, else an empty one.

        As the GL pass settles it: the first EnvironmentLight that has an image light, and none where the
        scene has an ImageBasedLight, which lights the whole scene.
        """
        from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight

        usable = [(node, path) for node, path in walked.image_lights if not getattr(path, 'broken', False)]
        if any(isinstance(node, ImageBasedLight) for node, _path in usable):
            return lightscope.ScopeMasks()
        for node, path in usable:
            found = getattr(node, 'imageLight', None)
            if found is not None and found() is not None:
                return lightscope.ScopeMasks(lightscope.scoped_lights([path]))
        return lightscope.ScopeMasks()

    @staticmethod
    def scene_light(walked: Any) -> Any:
        """The image-based light the scene is lit by: its first ImageBasedLight, else its first EnvironmentLight that has one."""
        from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight

        for node, path in walked.image_lights:
            if isinstance(node, ImageBasedLight) and not getattr(path, 'broken', False):
                return node
        for node, path in walked.image_lights:
            found = getattr(node, 'imageLight', None)
            light = None if found is None or getattr(path, 'broken', False) else found()
            if light is not None:
                return light
        return None

    def environment_source(self, walked: Any) -> webgpuibl.EnvironmentSource:
        """What the probe is made from: the scene's light, a registered panorama, a face set or the studio.

        Chosen again only when the light or its version, the registered panorama, or the face set's
        prefix changes, since choosing reads files.
        """
        from OpenGLContext.passes import ibl

        light = self.scene_light(walked)
        generated = getattr(light, 'generated', None) if light is not None else None
        if generated is not None:
            return self.generated_environment(walked, light, generated)
        key = (light.version if light is not None else 0, ibl.equirect_env_generation(),
               ibl.equirect_hdr_path(), ibl.environment_cubemap_prefix())
        held = self._source
        if held is not None and self._source_light is light and self._source_key == key:
            return held

        def faces(prefix: str) -> Any:
            return ibl.load_cubemap_faces(prefix, webgpuibl.ENV_SIZE)

        source = webgpuibl.choose_source(light, ibl.resolve_equirect_source(), key[1], key[3], faces)
        self._source, self._source_key, self._source_light = source, key, light
        return source

    def generated_environment(self, walked: Any, light: Any, generated: Any) -> webgpuibl.EnvironmentSource:
        """The environment of a ``GeneratedCubeMapTexture`` light: the cube as it was last drawn, or the studio before its first drawing.

        The light asks for the cube to be drawn from the origin of its ``EnvironmentLight``, as a shape wearing it asks.  The probe is
        made again each time the cube is drawn again.
        """
        device = self._device
        assert device is not None
        path = next((found for node, found in walked.image_lights
                     if getattr(node, 'generatedSource', None) is not None and node.generatedSource() is generated), None)
        studio = webgpuibl.EnvironmentSource('studio', ('studio',))
        if path is None:
            return studio
        target = self.generated_target(device, generated, None)
        if self.generated_schedule().request(generated, path):
            self.request_redraw()
        drawn = self.generated_schedule().drawn(generated)
        if not drawn:
            return studio
        return webgpuibl.EnvironmentSource('generated', ('generated', drawn, light.version, tuple(light.rotation)), (target.color, light))

    def probe_for(self, device: Device, source: webgpuibl.EnvironmentSource) -> Optional[webgpuibl.Probe]:
        """The probe of ``source``, started on the first frame that asks for it; None where it cannot be built.

        Where the frame has no probe, the source is not a panorama, or the frame is a capture's, the build is finished at once.  A panorama
        that replaces the one a probe was made from is otherwise drawn :data:`PROBE_STEP_PASSES` passes a frame, and the previous probe lights the frames until the last
        pass is submitted.  A build that fails is logged once, and the frame is lit by the analytic sky.
        """
        held = self._probe
        if held is not None and held.source.same_as(source):
            self._probe_build = None
            return held
        if self._probe_failed is not None and self._probe_failed.same_as(source):
            return None
        try:
            build = self._probe_build
            if build is None or build.layers != self._probe_capacity or not build.source.same_as(source):
                build = self._probe_build = webgpuibl.ProbeBuild(device, source, self._probe_capacity)
            capturing = bool(getattr(self.context, 'renderingForCapture', False))
            made = build.step(PROBE_STEP_PASSES if held is not None and source.kind == 'equirect' and not capturing else None)
            if made is None:
                self.request_redraw()
                return held
            self._probe_build = None
            built = self.fill_layers(device, made)
        except Exception:  # noqa: BLE001 a probe that cannot be built leaves the frame lit by the analytic sky
            log.exception('the environment probe could not be built on WebGPU; the analytic sky stands in')
            self._probe_build = None
            self._probe_failed = source
            return None
        self._probe = built
        self._groups.clear()
        return built

    def shadow_bindings(self, block: Buffer, maps: Texture, cubes: Texture) -> list[Any]:
        """The bindings of a lit draw's shadows: the ``Shadows`` block, the depth array, the comparison sampler and the cube array."""
        return [BufferBinding(0, block, size=webgpushadow.SHADOWS_BYTES), TextureBinding(1, maps), SamplerBinding(2, self._samplers['shadow']),
                TextureBinding(3, cubes)]

    def environment_probe(self, device: Device, probe: Optional[webgpuibl.Probe]) -> tuple[Texture, Texture, Texture, Sampler]:
        """The irradiance and specular cubes, the BRDF table and the sampler of ``probe``, or one-texel stand-ins where there is none."""
        if probe is not None:
            return probe.irradiance, probe.prefilter, probe.brdf, probe.sampler
        if self._no_probe is None:
            self._no_probe = webgpuibl.dummy_probe_textures(device)
            self._groups.clear()
        if 'environment' not in self._samplers:
            self._samplers['environment'] = device.create_sampler(filter='linear', wrap='clamp')
        return self._no_probe[0], self._no_probe[0], self._no_probe[1], self._samplers['environment']

    def environment_bindings(self, device: Device, scatter: Texture, reads: PassReads) -> list[Any]:
        """The bindings of the probe a lit draw reads in a pass that reads ``reads``: its probe, or one-texel stand-ins where there is none.

        Then the backdrop, the projectors' pictures, the scatter buffer ``scatter`` (:meth:`scatter_texture`) and the samples it is read by.
        """
        irradiance, prefilter, table, sampler = self.environment_probe(device, reads.probe)
        return [TextureBinding(0, irradiance), TextureBinding(1, prefilter),
                TextureBinding(2, table), SamplerBinding(3, sampler),
                TextureBinding(4, self.backdrop_texture(device, reads)),
                TextureBinding(5, self.projector_texture(device)),
                TextureBinding(6, scatter),
                BufferBinding(7, self.scatter_sample_buffer(device)),
                TextureBinding(8, self.atlas_texture(device, reads)),
                *self.probe_grid(device).buffers.bindings()]

    def probe_grid(self, device: Device) -> webgpuprobegrid.DeviceProbeGrid:
        """The pass's light-probe grid, made when first asked for."""
        if self._probe_grid is None:
            self._probe_grid = webgpuprobegrid.DeviceProbeGrid(device)
        return self._probe_grid

    def update_probe_grid(self, context: Any, scene: Any, walked: Any, device: Device) -> None:
        """Keep the grids captured from the scene fresh, and choose the one this frame is lit from: none where the bounce light
        is traced, which the traced irradiance stands for.

        Nothing is captured while the pass is loading a scene's shapes: a capture of part of a scene lets light into what its
        walls close, and the captures after it are lit by what that one recorded."""
        grid = self.probe_grid(device)
        held = grid.buffers.generation
        structure = self._scene_walk.generation
        self._probe_paths = grid.paths(context, scene, walked.probe_grids, structure,
                                       off=self.traced_gi(context, device) and self.screen_space_options(context)[2])
        loading = self._loading and bool(walked.shapes)
        if not loading and (grid.state.recaptured(self._probe_paths) or grid.captures.waiting):
            if grid.update(context, scene, self._probe_paths, generation=structure, shape_states=shapestate.generation(),
                           moved=self.shapes_moved(walked, structure), lights=[path for _node, path in walked.lights],
                           glow_cutoff=self.lamp_threshold(context), deferred=self._deferred_shapes):
                self.request_redraw()
        grid.place(context, self._probe_paths)
        if grid.buffers.generation != held:
            self._groups.clear()

    def shapes_moved(self, walked: Any, structure: Any) -> bool:
        """Whether a transform over a shape was set since the last call, which the probes' captures would see."""
        if self._probe_watched != structure:
            self._probe_watched = structure
            self._probe_stamp.forget()
            for _shape, path in walked.shapes:
                self._probe_stamp.watch_path(path)
        seen, self._probe_seen = self._probe_seen, self._probe_stamp.count
        return seen != self._probe_stamp.count

    def plan_probe_captures(self, context: Any, scene: Any, walked: Any) -> list['_Planned']:
        """This frame's share of the light-probe grid's captures: faces of the cubes around the probes asked for, drawn before
        the frame as linear HDR, lit by the grid as the frame before left it."""
        grid = self._probe_grid
        if grid is None or not grid.captures.waiting:
            return []
        due = grid.captures.due(grid.state.capture_limit)
        if not due:
            return []
        from OpenGLContext.multiview.views import View  # noqa: PLC0415 kept with its use

        near, far = webgpugenerated.depth_range(context.getViewPlatform())
        projection = shadowmath.cube_projection(near, far)
        exposure = tonemapping.display(context, scene).exposure * float(getattr(context, 'gltf_exposure', 1.0))
        navigation = binding.current_path(list(walked.navigations))
        plans: list[_Planned] = []
        views = [shadowmath.cube_face_view(request.centre, face) for request, faces in due for face, _target in faces]
        in_view = webgpuprobecapture.shapes_in_view(walked.shapes, self, views, projection)
        threshold = self.lamp_threshold(context)
        if threshold > 0.0:
            # A shape with lamps of its own lights the faces that do not see it.
            in_view |= np.array([(glow := glowlights.emission_of(shape)) is not None and glow.max() >= threshold
                                 for shape, _path in walked.shapes], dtype=bool)
        seen = iter(in_view)
        cameras = iter(views)
        for request, faces in due:
            began = time.perf_counter()
            for face, target in faces:
                size = request.size
                part = webgpuparts.Part(View(), webgpugenerated.FixedCamera(next(cameras), projection), (0, 0, size, size))
                part.clip = 'flipped'
                part.shape_mask = next(seen)
                visible = self._part_state.restrict(walked, part)
                plan = self.prepare_part(context, scene, visible, ViewRequest(
                    (size, size), None if navigation is None else navigation[-1], part, capturing=True, capture_hdr=True,
                    capture_glow=request.glow_cutoff, shadows=False, reads_shadows=False))
                # Only the opaque surfaces are drawn, and the background behind them.
                plan.steps = [_Step('colour', [draw for draw in plan.draws if not draw.blended and not draw.glass])]
                plan.capture = (request, target, face)
                plan.hdr = True
                plans.append(plan)
            grid.captures.drawn(request, len(faces), (near, far), exposure, time.perf_counter() - began)
        return plans

    def scatter_sample_buffer(self, device: Device) -> Buffer:
        """The uniform of the offsets the scatter buffer is read at, made once."""
        if self._scatter_samples is None:
            self._scatter_samples = device.create_buffer(BufferUsage.UNIFORM, data=webgpuscatter.samples_block())
            self._groups.clear()
        return self._scatter_samples

    def backdrop_texture(self, device: Device, reads: PassReads) -> Texture:
        """The picture a transmissive draw refracts in a pass that reads ``reads``, or a one-texel stand-in."""
        if reads.backdrop is not None:
            return reads.backdrop
        if self._no_backdrop is None:
            self._no_backdrop = device.create_texture(
                1, 1, webgpuglass.BACKDROP_FORMAT, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
            self._groups.clear()
        return self._no_backdrop

    def bind_cameras(self, context: Any, scene: Any, walked: Any) -> Any:
        """Move the view platform to the bound Viewpoint and apply the bound NavigationInfo, as the GL pass does.

        Returns the bound NavigationInfo node, or None.
        """
        from OpenGLContext.move import navigationinfo
        from OpenGLContext.passes import viewpointbinding

        keys = [tuple(path) for path in walked.viewpoints]
        if keys != self._viewpoint_keys:
            self._viewpoint_keys = keys
            self._viewpoint_paths = list(walked.viewpoints)
        found = _Found(scene, {nodetypes.Viewpoint: tuple(self._viewpoint_paths)})
        viewpointbinding.publish_viewpoints(context, found)
        viewpointbinding.bind_scene_viewpoint(context)
        path = binding.current_path(list(walked.navigations))
        node = None if path is None else path[-1]
        navigationinfo.apply(context, node, document=isinstance(scene, X3DScene),
                             scale=viewpointbinding.speed_scale(context))
        return node

    def background_draws(self, device: Device, walked: Any, model_view: np.ndarray,
                         exposure: float) -> list[_Draw]:
        """The draws of the bound Background: its sky and ground gradient, its image sides, or its panorama.

        A Background and a TextureBackground draw the gradient, then each side that has an image over
        it; a CubeBackground draws its sides alone and an HDRBackground its panorama.  Each is drawn
        at the far plane around the camera, whatever the camera's position.  ``exposure`` is the frame's.
        """
        path = binding.current_path([p for _n, p in walked.backgrounds])
        if path is None:
            return []
        node = path[-1]
        # Turned as the Transforms the background is in turn it; moved with the camera, wherever they put it.
        placed = _flat.background_matrix(webgpuscene.without_translation(model_view), path)
        draws: list[_Draw] = []
        if hasattr(node, 'buildSphere'):
            gradient = self.gradient_draw(device, node, placed)
            if gradient is not None:
                draws.append(gradient)
        if hasattr(node, 'hasImages'):
            draws.extend(self.face_draws(device, node, placed))
        if hasattr(node, '_equirect'):
            panorama = self.panorama_draw(device, node, placed, exposure)
            if panorama is not None:
                draws.append(panorama)
        if not draws and not hasattr(node, 'buildSphere') and not hasattr(node, 'hasImages') \
                and not hasattr(node, '_equirect'):
            self.note('background:%s' % type(node).__name__, '%s is not drawn on WebGPU' % type(node).__name__)
        return draws

    @staticmethod
    def background_rotation(path: Any) -> np.ndarray:
        """The 4x4 rotation (row vectors) of the Transforms the background at the end of ``path`` is in."""
        turned = np.identity(4)
        turned[:3, :3] = np.asarray(path.transformMatrix(translate=0, scale=0, rotate=1), dtype=np.float64)[:3, :3]
        return turned

    def environment_turn(self, walked: Any) -> Optional[np.ndarray]:
        """The 3x3 turn from a world direction to the direction the environment is read in, None for none.

        The inverse of the rotation the bound background is drawn with, where the environment is that background's panorama; an
        environment light has a ``rotation`` of its own.  As the GL pass's ``environmentTurn``.
        """
        from OpenGLContext.passes import ibl  # noqa: PLC0415 kept with its use

        path = binding.current_path([p for _n, p in walked.backgrounds])
        if path is None or ibl.environment_owner() is not path[-1] or self.scene_light(walked) is not None:
            return None
        return self.background_rotation(path)[:3, :3].T

    @staticmethod
    def solid_background(walked: Any, default: tuple[float, float, float, float], shown: Optional[tonemapping.Display] = None,
                         hdr: bool = False) -> tuple[float, float, float, float]:
        """The colour the frame is cleared to: a bound SimpleBackground's ``color``, else ``default``.

        A frame drawn as linear HDR (``hdr``) is cleared to the linear colour that ``shown``'s curve and encoding turn into ``color``.
        """
        path = binding.current_path([p for _n, p in walked.backgrounds])
        node = None if path is None else path[-1]
        colour = getattr(node, 'color', None)
        if colour is None or hasattr(node, 'buildSphere') or hasattr(node, 'hasImages') or hasattr(node, '_equirect'):
            return default
        if hdr and shown is not None:
            colour = tonemapping.displayed_to_hdr(colour, shown)
        return (float(colour[0]), float(colour[1]), float(colour[2]), 1.0)

    @staticmethod
    def background_opacity(node: Any) -> float:
        """How opaque a Background's sky and ground are: 1 less its ``transparency``, in 0 to 1."""
        return float(min(max(1.0 - float(getattr(node, 'transparency', 0.0) or 0.0), 0.0), 1.0))

    def gradient_draw(self, device: Device, node: Any, placed: np.ndarray) -> Optional[_Draw]:
        """The draw of a Background's sky and ground colours, blended at its opacity; None where it has none or is clear."""
        opacity = self.background_opacity(node)
        if opacity <= 0.0:
            return None
        colours = np.asarray(node.colorSet(), dtype=np.float64)
        held = self._skies.get(node)
        if held is None or not np.array_equal(held[0], colours):
            built = webgpuscene.background_mesh(node)
            if built is None:
                return None
            positions, shades, corners = built
            data = np.concatenate([positions, shades], axis=1).astype(np.float32).tobytes()
            held = self._skies[node] = (colours.copy(), _Mesh(device, None, (data, len(positions), corners)))
        block = webgpuscene.pack_object(placed, _PLAIN_FACTORS, opacity, 0, False)
        return _Draw(held[1], block, None, 'none', 'ccw', opacity < 1.0, 0.0, background=True)

    def face_draws(self, device: Device, node: Any, placed: np.ndarray) -> list[_Draw]:
        """A draw for each side of a Background that has an image, blended over what is drawn before it."""
        from OpenGLContext.scenegraph import cubebackground  # noqa: PLC0415 the background module imports GL

        layout = str(getattr(node, 'faceLayout', 'X3D'))
        sides = [getattr(node, name) for name in cubebackground.FACES]
        pictures = tuple(getattr(side, 'image', None) if cubebackground.has_image(side) else None for side in sides)
        held = self._faces.get(node)
        if held is None or held[0] != layout or any(a is not b for a, b in zip(held[1], pictures)):
            made: list[tuple[_Mesh, _Resources]] = []
            state = webgpuscene.SamplerState('linear', 'linear', 'linear', 'clamp', 'clamp', True)
            sampler = self.sampler_for(device, state)
            for name, side, picture in zip(cubebackground.FACES, sides, pictures):
                texels = webgpuscene.texture_texels(side) if picture is not None else None
                if texels is None:
                    continue
                mesh = _Mesh(device, None, (webgpuscene.face_vertices(name, layout), 4, webgpuscene.FACE_INDICES))
                texture = self.upload_texture(device, texels, True)
                made.append((mesh, self.resources_for(device, {'baseColor': _Map(texture, sampler)})))
            held = self._faces[node] = (layout, pictures, made)
        block = webgpuscene.pack_object(placed, _PLAIN_FACTORS, 1.0, webgpuscene.MAP_BITS['baseColor'], False)
        mapping = webgpuscene.mapping_bytes(texturemapping.IDENTITY)
        return [_Draw(mesh, block, resources, 'none', 'ccw', True, 0.0, kind='face', mapping=mapping)
                for mesh, resources in held[2]]

    def panorama_draw(self, device: Device, node: Any, placed: np.ndarray, exposure: float) -> Optional[_Draw]:
        """The draw of an HDRBackground's panorama, at the exposure the node, the context and the frame give; None until it loads."""
        radiance = node._equirect
        if radiance is None:
            return None
        held = self._panoramas.get(node)
        if held is None or held[0] is not radiance:
            prepared = webgpuibl.prepared_panorama(radiance)
            texels = webgpuscene.half_panorama(radiance) if prepared is None else prepared.levels[0]
            height, width = texels.shape[:2]
            texture = device.create_texture(
                width, height, TextureFormat.RGBA16_FLOAT, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
            texture.write(texels)
            sampler = self.sampler_for(device, webgpuscene.SamplerState('linear', 'linear', 'linear', 'repeat', 'clamp', False))
            mesh = _Mesh(device, None, (webgpuscene.SKYBOX_POSITIONS.tobytes(), 8, webgpuscene.SKYBOX_INDICES))
            held = self._panoramas[node] = (
                radiance, mesh, self.resources_for(device, {'baseColor': _Map(texture, sampler)}))
        scale = float(node._effective_exposure(_TextMode(self.context))) * exposure
        block = (webgpuscene.matrix_bytes(placed) + webgpuscene.normal_matrix_bytes(placed)
                 + webgpuscene.panorama_tail(scale))
        mapping = webgpuscene.mapping_bytes(texturemapping.IDENTITY)
        return _Draw(held[1], block, held[2], 'none', 'ccw', False, 0.0, kind='panorama', mapping=mapping)

    def find_shared(self, shapes: list) -> None:
        """Note which shapes of ``shapes``, the frame's walk of the scene, are at more than one path; kept while the list is the same."""
        if self._scene_shared[0] is not shapes:
            self._scene_shared = (shapes, _shared_shapes(shapes))

    def shape_draws(self, device: Device, shapes: list, view: ShapeView) -> ViewShapes:
        """The draws of every shape of ``view``.

        Each shape's transform is asked of its path, and every model-view and normal matrix is
        worked out for the frame together.  What a shape draws with is :class:`_Static`'s.
        """
        entries = []
        worlds = []
        hidden, camera = view.hidden, view.camera
        made_of = ViewShapes(view)
        holding = self.stores(device, view)
        self.order_changed()
        if holding:
            self.grid_changed(view.sources)
        drawn = self.crowds_from_columns(device, shapes, made_of)
        bounded = self._crowd_rows.bounded if drawn else True
        # Each shape of the frame is asked of the store: whether it holds an entry made for this place and for the static the shape has now.
        stored, find, static_of = made_of.stored, self._store.find, self.context.cache.getData
        loading = self._loading
        budget = self.build_budget(loading)
        if loading:
            # Up to half of the slice goes to telling the workers what the shapes read, until all of them have been asked.
            began = time.perf_counter()
            self.read_ahead(shapes, budget.seconds / 2)
            budget.spent[0] += time.perf_counter() - began
        holds_some = len(self._store) > 0
        # The entries a frame's first view found are the entries of its other views (a mirror's): a shape is asked once a frame.
        structure = self._scene_walk.generation
        started = self._changes.generation
        settled = None
        if holding:
            settled = next((each for each in self._settled if each.holds(shapes, hidden, started, structure, drawn)), None)
        rest: list[tuple[Any, Any]] = []
        recording = holding
        #: The matrices of the shapes the store comes to hold in this walk.
        arrivals: list[Any] = []
        movers: list[webgpustore.Entry] = []
        places: list[Any] = []
        if holding:
            if self._store_frame != self._frames:
                self._store_frame = self._frames
                self._store.begin_frame()
                self._store.rest(self._frames)
            # Shapes under a transform that was moved are placed where their paths put them now, which asks nothing of the rest.
            self.place_moved(self._changes.take_moved())
        made_of.stored_snapshot = settled
        kept = None
        first_view = self._frame_entries is None or self._frame_entries[0] != self._frames
        if holding and settled is None and first_view:
            # A frame that changed a few shapes (a LOD node's level) asks those and keeps the entries of the rest; its other views (a mirror's) read the entries of its first.
            kept = next((found for each in self._settled if (found := each.patched(shapes, hidden, started, drawn)) is not None), None)
        # The store holds a shape in one place, so a shape at several paths (a mesh two nodes name) is drawn from its paths.
        # The paths are counted over the whole scene as well as this view's: a mirror or a face of a capture may see one of them alone.
        shared = settled.shared if settled is not None else (_shared_shapes(shapes) | self._scene_shared[1]) if holding else frozenset()
        if kept is not None and kept.shared != shared:
            kept = None     # a shape has come to a second path, or is left at one: the whole walk finds the entries it has now
        asked: Optional[tuple[int, dict[Any, Any], list[Any]]]
        if settled is not None:
            stored.extend(settled.stored)
            asked = self._frame_entries = (self._frames, settled.known, list(settled.worlds))
            bounded = bounded and settled.bounded
            walk: Any = settled.rest
        elif kept is not None:
            stored.extend(kept.stored)
            asked = self._frame_entries = (self._frames, kept.known, kept.worlds)
            bounded = bounded and kept.bounded
            walk = [*kept.rest, *kept.walk]
        else:
            asked = self._frame_entries
            if asked is None or asked[0] != self._frames or not holding:
                asked = self._frame_entries = (self._frames, {}, [])
            walk = shapes
        known = asked[1]
        worlds = asked[2]
        for shape, path in walk:
            if drawn and shape in drawn:
                continue
            if hidden and any(node in hidden for node in path):
                worlds.append(path.transformMatrix())
                continue
            held_here = holding
            # A shape at several paths has an entry for each, named by the path's identity (the walk keeps its paths while it is kept).
            at = path if shape in shared else None
            held_as: Any = shape if at is None else (shape, id(path))  # noqa: OGC131 the walk holds the path and the entry checks it
            if held_here:
                entry = known.get(held_as)
                if entry is not None:
                    stored.append(entry)
                    if not entry.static.bounded:
                        bounded = False
                    continue
            matrix = path.transformMatrix()
            worlds.append(matrix)
            if held_here:
                entry = find(shape, at)
                if entry is not None:
                    held = entry.static
                    if static_of(shape, _STATIC_KEY) is held and entry.current():
                        if entry.matrix is not matrix:
                            # A path made again has a matrix of its own, so the path is looked at where the matrix is another.
                            if entry.path() is not path:
                                self._store.attach(entry, path)
                                self._changes.watch_path(path)
                            movers.append(entry)
                            places.append(matrix)
                        known[held_as] = entry
                        stored.append(entry)
                        if not held.bounded:
                            bounded = False
                        continue
            if recording:
                rest.append((shape, path))
            static = self.static_for(device, shape, budget)
            if static is None:
                continue
            if static.placed:
                matrix = placed_at(matrix, shape.meshOrigin())
            if static.kind == 'node':
                if not self.draws_nothing(shape):
                    made_of.node_shapes.append((shape, path, shape.geometry))
                    bounded = bounded and self.has_bounds(shape)
            elif static.kind != 'none' and not self.draws_nothing(shape):
                placements = None
                if held_here and self.restless(shape):
                    if entry is not None:
                        # The kept walks of the other views hold the entry that is let go.
                        self._store.drop(shape)
                        self._changes.bump()
                elif held_here and self.storable(static) and (
                        not hasattr(shape, 'instancePlacements') or (placements := self.still_placements(static, shape, matrix)) is not None):
                    if entry is None and holds_some and not loading and self._frames % HOLD_EVERY:
                        if (static.skin is not None or static.through or placements is not None or getattr(shape.geometry, 'static', None) is not True
                                or (self._level_nodes and any(node in self._level_nodes for node in path))):
                            # A level that came into view (a figure's, or any shape under a LOD node), a shape seen through, or a mesh the application has not
                            # declared static (an object of a game, where a streamed tile's meshes are declared) is drawn alone until the frame that holds it.
                            entries.append((shape, static, matrix, path))
                            bounded = bounded and static.bounded
                            continue
                        budget.deferred += 1
                        budget.unbuilt += 1
                        continue
                    assert static.mesh is not None and static.mesh.pooled is not None, 'storable() holds a pooled mesh'
                    lit = self._grid_lights.grid is not None and not webgpustate.carries_lightmap(shape)
                    bound = self.run_resources(device, static)
                    key = (static.mesh.pooled.page, bound, static.mapping, static.extras, static.cull,
                           static.front_face, static.cutout, static.blended, static.glass, lit)
                    tail = None
                    if static.skin is not None:
                        base = self.joint_base(static.skin)
                        if base is None:
                            # A figure not posed yet is drawn at rest, alone, until it is.
                            entries.append((shape, static, matrix, path))
                            bounded = bounded and static.bounded
                            continue
                        tail = webgpuskin.joint_scope(static.tail if static.stored_tail is None else static.stored_tail, base)
                    if entry is not None:
                        # An entry held anew changes what another view's kept walk made of it, which that count tells it.  A shape the store
                        # had none of changes nothing a kept walk holds: the walk has it among the shapes it asks again.
                        self._changes.bump()
                    static.held = True
                    entry = self._store.hold(shape, static, matrix, key, path, tail=tail, posed=static.skin is not None, at=at, placements=placements)
                    if lit:
                        self._grid_lights.hold(entry, self.bounds_of(shape), bound.tabled)
                    else:
                        self._grid_lights.leave(entry)
                    if static.skin is not None:
                        entry.pose_version = self.pose_stamp(static.skin)
                    known[held_as] = entry
                    made_of.stored.append(entry)
                    self._store.watch(entry, static.waits() or placements is not None)
                    if recording:
                        rest.pop()
                    self._changes.watch_path(path)
                    self._changes.watch(node for node, _image in static.pictures)
                    arrivals.append(matrix)
                    bounded = bounded and static.bounded
                    continue
                entries.append((shape, static, matrix, path))
                bounded = bounded and static.bounded
                for node in static.generated:
                    if self.generated_schedule().request(node, path):
                        self.request_redraw()
        self._store.move(movers, places, self._frames)
        if holding:
            self.pose_stored()
            self._grid_lights.light()
        self._building.view(bool(shapes), budget)
        # The walk is kept with the shapes it left for a later frame among those it asks again, so the frames that make a tile's shapes ask
        # for those and not for the whole scene.  A kept walk is made again where it came to hold more.
        if holding and self._changes.generation == started and (settled is None or len(made_of.stored) != len(settled.stored)):
            latest = _Settled(list(shapes), frozenset(hidden), started, structure, list(made_of.stored), known, rest,
                              worlds if settled is None else [*settled.worlds, *arrivals], bounded, self._store.watching, drawn, shared)
            latest.age = 0 if settled is None else settled.age
            # A view with the same shapes hidden has its answer replaced, so that shapes it no longer walks are let go.
            self._settled = [latest, *[each for each in self._settled if each.hidden != latest.hidden][:1]]
        if view.request.capturing and any(entry.static.captured is not None for entry in made_of.stored):
            entries.extend(self.solid_stored(made_of))
        # The scenegraph answers a path's transform from the matrix object it gave last, which
        # it holds weakly: keeping this frame's is what lets the next frame's ask hit.
        self._held_worlds = worlds
        made_of.bounded = bounded
        walk = settled if settled is not None and len(settled.stored) == len(made_of.stored) else None
        made_of.stored_slots = webgpustore.columns_of(made_of.stored) if walk is None else walk.slots()
        made_of.stored_runs = [self.stored_draw(run, turned) for run, turned in
                               self._store.runs(made_of.stored, camera, view.flip_winding, view.planes, made_of.stored_slots)]
        if not entries:
            return made_of
        if view.sources is not None and view.sources[3]:
            # The objects that moved are classified against the zones together, before each draw asks for its answer.
            self._zones.refresh([(path, np.asarray(matrix, dtype=np.float64), self.bounds_of(shape)) for shape, _static, matrix, path in entries])
        stack = np.matmul(np.asarray([e[2] for e in entries], dtype=np.float64), camera)
        heads = webgpuscene.object_heads(stack)
        depths = stack[:, 3, 2]     # the eye-space z of each shape's origin, which the GL pass orders blended shapes by
        mirrors = webgpuscene.mirrored(stack)
        draws = made_of.draws
        taken = self.crowd_batches(entries, heads, mirrors, made_of)
        if made_of.made_crowds is not None and not drawn and not budget.deferred:
            self.record_crowds(device, shapes, made_of)
        for index, (shape, static, matrix, path) in enumerate(entries):
            if index in taken:
                continue
            world = np.asarray(matrix, dtype=np.float64)
            if static.kind == 'text':
                try:
                    made = self.text_draws(device, view, shape, stack[index], heads[index], static, path, world)
                except Exception:  # noqa: BLE001 one shape's failure must not take the frame with it
                    log.exception('the shape %r could not be prepared for WebGPU', shape)
                    continue
            else:
                made = [self.mesh_draw(view, static, heads[index], stack[index], depths[index], bool(mirrors[index]), shape, path, world)]
                if static.back is not None:
                    made.append(self.mesh_draw(
                        view, static.back, heads[index], stack[index], depths[index], bool(mirrors[index]), shape, path, world))
            for each in made:
                each.world = world
                if static.kind == 'text':
                    each.depth = float(depths[index])
                each.motion_token = webgpumotion.token_of(path)
                if self._picking:
                    each.path = path
                    each.pickable = bool(getattr(shape, 'pickable', True))
                each.caster = each.may_cast and each.kind in ('mesh', 'line', 'point') and static.casts
                draws.append(each)
        return made_of

    def finish_build(self) -> None:
        """Decide from what every view of the frame left unbuilt whether the pass is still loading, and ask for the next frame where one is due."""
        built = self._building
        if self._loading:
            self._loading_pace.built(sum(built.spent))
            if built.shapes and not built.deferred and not self._levels.warming:
                self._loading = False
                self.stop_reading_ahead()
        self._unbuilt = built.unbuilt
        self._deferred_shapes += built.deferred
        notice = getattr(self.context, 'notePreparing', None)
        if notice is not None:
            notice(built.unbuilt + self._levels.warming)
        if built.deferred or self._levels.warming:
            self.request_redraw()

    def build_budget(self, loading: bool) -> '_BuildBudget':
        """What a view of this frame may spend making statics, which its views share.

        A captured run (``Context.renderingForCapture``) or a recording reads back its frames, so each of them makes every static it
        is asked for, as desktop GL does.
        """
        if self._frame_budget is not None and self._frame_budget[0] == self._frames:
            return self._frame_budget[1].another_view()
        if webgpuquality.read_back(self.context):
            budget = _BuildBudget(math.inf, sys.maxsize)
        elif loading:
            budget = _BuildBudget(self._loading_pace.seconds(time.perf_counter()), LOADING_FREE)
        else:
            budget = _budget_of_a_frame(self._frames, len(self._store), self._rays_behind == self._frames - 1)
        self._frame_budget = (self._frames, budget)
        return budget

    def note_loading(self, planned: '_Planned') -> None:
        """Tell :class:`~OpenGLContext.passes.firstload.FirstLoad` whether the traced frame ``planned`` had all of its scene."""
        main = (planned.stack or [planned])[0]
        if main.stored or main.draws_of_shapes or main.loose_casters:
            self._first_load.drawn(not self._loading and not self.unmade())

    def restart_histories(self) -> None:
        """Drop what is accumulated from the frames before and count the noise of the traced passes from here, so that the frames
        that follow are those of a view whose scene was whole from its first frame.

        A frame shown in a window keeps the history of the temporal resolve, which fades over the frames that follow: a frame without it is
        visibly coarse.  A frame that nothing shows, or that is read back, drops it too.
        """
        self.release_screen_space(keep_gbuffer=True)
        for held in (self._fog, self._water):
            if held is not None:
                held.restart()
        self._sampled_shadows = None
        if self._temporal is not None:
            shown = not (self.context.windowsystem.offscreen or webgpuquality.read_back(self.context))
            self._temporal.restart(keep_history=shown)
        self._screen_frames = 0
        self._sample_origin = self._frames

    def read_ahead(self, shapes: list, seconds: float) -> None:
        """Have the pictures and triangles of a loading view's ``shapes`` made on worker threads
        (:class:`~OpenGLContext.passes.webgpuprepare.Ahead`), spending ``seconds`` on asking them what they read."""
        if self._ahead is None:
            self._ahead = webgpuprepare.Ahead()
        self._ahead.start(map(_SHAPE, shapes), self._meshes.__contains__, seconds)

    def stop_reading_ahead(self) -> None:
        if self._ahead is not None:
            self._ahead.close()
            self._ahead = None

    def pose_stored(self) -> None:
        """Keep the static store's skinned figures posed: the poses the CPU holds placed in the palette where they changed, and each record's first joint
        that of its figure's range where the palette's ranges changed (:attr:`~OpenGLContext.passes.webgpuskin.SkinPalette.stamp`).

        A pose a compute pass writes is in its range already, and a frame in which the ranges are as they were asks nothing of its figure.
        """
        figures = self._store.figures()
        if not len(figures):
            return
        palette = self.skin_palette()
        stamp = palette.stamp
        renew, self._posed_stamp = stamp != self._posed_stamp, stamp
        computed = figures.computed()
        # Where the ranges are as they were, the figures a compute pass poses ask nothing, and those the CPU poses are looked at where their pose count is not the one their record was made for.
        chosen = range(len(figures)) if renew else np.flatnonzero(~computed & (figures.versions() != figures.posed_at))
        for index in chosen:
            entry = figures.entry(int(index))
            skin = entry.static.skin
            if computed[index]:
                entry.pose_version = self._frames
                base = palette.reserved_base(skin)
            else:
                entry.pose_version = skin.skin_version
                base = self.joint_base(skin)
            figures.posed_at[index] = entry.pose_version
            if base is not None:
                tail = webgpuskin.joint_scope(entry.tail, base)
                if tail != entry.tail:
                    self._store.retail(entry, tail)

    def place_moved(self, nodes: list[Any]) -> None:
        """Place the shapes the static store holds under the transforming ``nodes`` that were moved where their paths put them now.

        The path to each node is asked for its matrix, once for all the shapes under it
        (:meth:`~OpenGLContext.passes.webgpustore.StaticStore.place_under`).
        """
        if nodes:
            self._store.place_under(nodes, self._frames)

    def stores(self, device: Device, view: ShapeView) -> bool:
        """Whether ``view`` draws its static pooled shapes from the store: on a device that makes
        multi-draws, a view in which none of them has a state of its own but the light of the grid the frame's other views have, and that no pick reads."""
        sources = view.sources
        plain = sources is None or (not sources[0] and not sources[1] and not sources[3])
        plain = plain and self._grid_lights.serves(None if sources is None else sources[2], self._frames)
        return (device.multi_draw and plain and not self._picking and view.wire is None
                and not view.scopes and not view.environment_scope and self.instancing_enabled())

    def still_placements(self, static: _Static, shape: Any, matrix: Any) -> Optional[np.ndarray]:
        """The placements of ``shape``, an ``InstancedShape`` drawn by ``static`` at ``matrix``, where the store may hold them: the same, at the same place, for :data:`PLACED_STILL` frames.  None where it may not.

        Placements that change are made into one instanced draw each frame, which costs less than holding them anew.  So are those one draw treats as one: a skinned shape,
        blended or glass, a shape the light of a grid is read for in the middle of all its placements, and one with a placement turned inside out, which one draw winds as the others.
        """
        placements = shape.instancePlacements()
        if (placements is None or static.skin is not None or static.through or static.modes is not None
                or self._grid_lights.grid is not None):
            return None
        said = webgpustore.placements_said(shape)
        was = self._placed_shapes.get(shape)
        if was is None or was[0] is not matrix or was[1] != said:
            self._placed_shapes[shape] = (matrix, said, self._frames)
            return None
        if self._frames - was[2] < PLACED_STILL or webgpuscene.mirrored(np.asarray(placements, dtype=np.float64)).any():
            return None
        return cast(np.ndarray, placements)

    def storable(self, static: _Static) -> bool:
        """Whether every view that stores draws a shape of ``static`` alike but for where it is seen from.

        A blended shape is where it may be drawn in any order (order-independent transparency), and is then in runs of its own.
        Glass is where it refracts the picture behind it: it writes its depth and blends with nothing, so the nearest shows in whatever order it is drawn.

        A skinned figure is, its pose being the palette's: its record names the first joint of its range, which the frame keeps
        (:meth:`pose_stored`).  The store's skinned runs are recorded natively where the native loop binds their joints and weights.
        """
        return (static.kind == 'mesh' and static.mesh is not None and static.mesh.pooled is not None
                and static.group_key is not None and not (static.scatters
                or (static.blended and (static.glass or not (static.weighted and self._any_order))) or static.mirror or static.fog_depths)
                and static.back is None and static.wave is None and static.card is None and not static.placed
                and (static.skin is None or self.stores_figures())
                and not static.shadow_only and not static.generated)

    def solid_stored(self, shapes: ViewShapes) -> list[tuple[Any, _Static, Any, Any]]:
        """The store's shapes that a capture draws otherwise than the frame does (glass, as a solid), taken out of what the view draws from the store,
        as the ``(shape, static, matrix, path)`` of a shape drawn by itself."""
        found = []
        for entry in shapes.stored:
            path = entry.path() if entry.static.captured is not None else None
            if path is not None:
                found.append((path[-1], entry.static, entry.matrix, path))
        shapes.stored = [entry for entry in shapes.stored if entry.static.captured is None]
        shapes.stored_snapshot = None
        return found

    def order_changed(self) -> None:
        """Let the static store's blended shapes go, or be asked for, where the frame draws them in another order than the frame before did."""
        any_order = self.oit_enabled()
        if any_order == self._any_order:
            return
        self._any_order = any_order
        for entry in [entry for entry in self._store.entries() if entry.static.blended]:
            path = entry.path()
            if path is not None:
                self._store.drop(path[-1])
        # The walks kept from frame to frame hold the entries that were let go.
        self._settled.clear()
        self._frame_entries = None
        self._changes.bump()

    def grid_changed(self, sources: Optional[tuple[Any, Any, Any, bool]]) -> None:
        """Light the static store by the view's light grid, and let its shapes go, to be asked for again, where there is a grid and there was none, or the other way."""
        if not self._grid_lights.follow(None if sources is None else sources[2], self._frames):
            return
        for entry in list(self._store.entries()):
            path = entry.path()
            if path is not None:
                self._store.drop(path[-1])
        self._settled.clear()
        self._frame_entries = None
        self._changes.bump()

    def stored_through(self, runs: list[_Draw], stored_slots: np.ndarray, blended: list[_Draw], camera: np.ndarray) -> list[_Draw]:
        """The blended ``runs`` of the store as draws to sort among ``blended``, the frame's other blended draws.

        The shapes of a run may be drawn in any order among themselves and not across a draw that blends in order, so a run is split
        where such a draw is between two of its shapes: each piece has the depth of the farthest of its shapes.
        """
        if not runs:
            return []
        cuts = np.array(sorted(each.depth for each in blended if not each.weighted), dtype=np.float64)
        found: list[_Draw] = []
        for run in runs:
            assert run.members is not None and run.parts is not None and run.instance_blocks is not None
            depths = self._store.origin_depths(stored_slots[np.asarray(run.members, dtype=np.intp)], camera)
            piece = np.searchsorted(cuts, depths, side='right')
            pieces = np.unique(piece)
            if len(pieces) == 1:
                run.depth = float(depths.min())
                found.append(run)
                continue
            records = np.frombuffer(run.instance_blocks, np.uint8).reshape(len(depths), -1)
            for number in pieces:
                chosen = np.flatnonzero(piece == number)
                made = run.again()
                made.members, made.instance_blocks, made.instances = run.members[chosen], records[chosen].tobytes(), len(chosen)
                made.parts = run.parts[chosen]
                made.parts[:, 4] = np.arange(len(chosen))
                made.depth = float(depths[chosen].min())
                found.append(made)
        return found

    @staticmethod
    def stores_figures() -> bool:
        """Whether the static store holds skinned figures: ``OPENGLCONTEXT_STORED_FIGURES``, on by default."""
        return renderoptions.env_flag_once('OPENGLCONTEXT_STORED_FIGURES', True)

    def stored_draw(self, run: webgpustore.Run, turned: bool) -> _Draw:
        """The multi-draw of one run of the store."""
        _page, resources, mapping, extras, cull, front_face, cutout, blended, glass, lit = run.key
        draw = _Draw(run.first.static.mesh, b'', resources, cull, webgpuscene.turned_front_face(front_face, turned), blended, 0.0,
                     kind='mesh', mapping=mapping, extras=extras)
        draw.instanced, draw.instances, draw.instance_blocks, draw.parts = True, len(run.parts), run.blocks, run.parts
        draw.run_key = (*run.key, turned)
        draw.tabled = resources.tabled
        draw.cutout = draw.discards = cutout
        draw.weighted, draw.glass = blended, glass
        draw.features = webgpustate.READS_STATE if lit else 0
        draw.dynamic, draw.members = run.dynamic, run.members
        # The figures of a run of skinned meshes are posed from the palette, each from the first joint its record names.
        draw.skin = run.first.static.skin
        return draw

    def tabling(self, device: Device) -> bool:
        """Whether the static store's draws read their maps from a table of textures on ``device``."""
        return (device.texture_table_size >= webgpumaptable.MAP_TABLE_SIZE + 64 and device.multi_draw
                and renderoptions.env_flag_once('OPENGLCONTEXT_MAP_TABLE', True))

    def run_resources(self, device: Device, static: _Static) -> _Resources:
        """What the run of the stored ``static`` binds: its own textures and samplers, or on a device with a table of
        textures the shell of its samplers, extension maps and layers, its maps being places of the table.

        A static with extension maps or texture layers, or one the table has no room for, binds its own.  Shapes of one
        shell, whatever their textures, are one run.
        """
        held = static.shell
        resources = static.resources
        assert resources is not None
        if held is not None:
            return held
        if not self.tabling(device) or resources.layers is not self.no_layers(device) or resources.extension[0] is not self.white_array(device):
            return resources
        if self._map_table is None:
            self._map_table = webgpumaptable.MapTable(device, self.white(device))
        row = self._map_table.row_for(resources, resources.textures)
        if row is None:
            return resources
        key = ('shell', *resources.samplers, *resources.extension, *resources.layers.textures, *resources.layers.samplers,
               resources.layers.cube, resources.layers.volume)
        shell = self._resources.get(key)
        if shell is None:
            shell = self._resources[key] = _Resources((), resources.samplers, resources.extension, resources.layers)
            shell.tabled = True
        static.shell = shell
        static.stored_tail = webgpumaptable.with_row(static.tail, row)
        return shell

    def stored_casters(self, shapes: ViewShapes) -> list[_Draw]:
        """What the store's entries among ``shapes`` cast into a shadow map, kept with the walk the entries were found by while it answers frames."""
        snapshot, stored = shapes.stored_snapshot, shapes.stored
        if snapshot is not None and snapshot.casters is not None and len(snapshot.stored) == len(stored):
            return snapshot.casters
        made = [self.stored_caster(entry) for entry in stored if entry.static.casts]
        if snapshot is not None and len(snapshot.stored) == len(stored):
            snapshot.casters = made
        return made

    def stored_caster(self, entry: webgpustore.Entry) -> _Draw:
        """What a stored shape casts into a shadow map, made once for its entry."""
        if entry.caster is None:
            static = entry.static
            turned = bool(np.linalg.det(entry.world[:3, :3]) < 0.0)
            made = _Draw(static.mesh, b'', static.resources, static.cull, webgpuscene.turned_front_face(static.front_face, turned),
                         False, 0.0, kind='mesh', mapping=static.mapping, extras=static.extras)
            made.world, made.caster, made.stored_caster, made.rays = entry.world, True, True, static.rays
            made.slot, made.blended, made.glass = entry.slot, static.blended, static.glass
            made.placements = entry.placements
            made.proxied = static.proxied
            if entry.posed:
                # A figure casts in its pose, from the first joint its record names.
                made.skin, made.tail = static.skin, entry.tail
                made.posed_rays = _traced_figure(entry)
            entry.caster = made
        return cast(_Draw, entry.caster)

    def crowd_batches(self, entries: list, heads: list[bytes], mirrors: np.ndarray, shapes: ViewShapes) -> set[int]:
        """Draw the crowds among ``entries`` from their tables, with no draw of a figure's own; the indices of the entries drawn so.

        Shapes that draw alike (the key of :attr:`_Static.crowd_key`, and the winding their placement gives) in a number that
        instancing collapses are one instanced draw, whose records are made here from the shapes' matrices and tails, and
        one :class:`_CasterBatch` for the shadow maps.  A frame whose draws carry state per shape (a LocalFog, ClipPlanes, zones,
        picking, the wireframe, a capture) has none.  The draws, the casters and the shapes of the last call are
        ``shapes.crowd_draws``, ``shapes.crowd_casters`` and ``shapes.crowd_shapes``.  The crowds whose figures stand for no state a frame changes
        are kept as columns (:class:`~OpenGLContext.passes.webgpucrowd.CrowdRows`), which the next frame draws from.
        """
        if not self.crowds_allowed(shapes.view):
            return set()
        # A figure the store will hold once it is posed is drawn alone until then.
        stored = self._device is not None and self.stores(self._device, shapes.view) and self.stores_figures()
        wanted: dict[Any, list[int]] = {}
        for index, (_shape, static, _matrix, _path) in enumerate(entries):
            if static.crowd_key is not None and static.kind == 'mesh' and not (stored and static.skin is not None and self.storable(static)):
                wanted.setdefault((static.crowd_key, bool(mirrors[index])), []).append(index)
        taken: set[int] = set()
        fewest = {key: self.crowd_minimum(entries[indices[0]][1]) for key, indices in wanted.items()}
        if not any(len(indices) >= fewest[key] for key, indices in wanted.items()):
            return taken
        capacity = max(1, self._device.storage_limit // webgpuscene.OBJECT_BYTES) if self._device is not None else 0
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

    def crowd_minimum(self, static: _Static) -> int:
        """The fewest shapes like ``static`` that are drawn as a crowd: one for a figure posed by a skeleton, whose draw alone costs the frame more than a row of the crowd's columns does, else the instance minimum."""
        return 1 if static.skin is not None else self.instance_minimum()

    def crowds_allowed(self, view: ShapeView) -> bool:
        """Whether ``view`` may draw its crowds from a table: none of what makes a draw carry state of its own."""
        return not (view.sources or self._picking or view.wire is not None or view.request.capturing or view.hidden
                    or not self.instancing_enabled())

    def crowd_stamp(self, device: Device, view: ShapeView) -> tuple:
        """What the columns of the crowds are made under besides the shapes: the device, the palette's ranges, the winding and the scopes of the lights."""
        palette = self._skin
        return webgpucrowd.stamp_of(device, None if palette is None else (palette.stamp, palette.generation), view.flip_winding,
                                    self.instance_minimum(), bool(view.scopes) or bool(view.environment_scope), self.stores(device, view))

    def crowds_from_columns(self, device: Device, shapes: list, made_of: ViewShapes) -> frozenset:
        """Draw the crowds of the last frame's columns again where the shapes and their states are the same; the shapes drawn so, none where they are not.

        Each path's matrix is read from the holder it was made from, and the records are made again for the figures that moved or for all of them
        where the camera has.
        """
        rows = self._crowd_rows
        if not self.crowds_allowed(made_of.view) or not rows.select(shapes, self.crowd_stamp(device, made_of.view)):
            return frozenset()
        moved = [group.place() for group in rows.groups]
        palette = self._skin
        if not all(group.pose(palette) for group in rows.groups):
            rows.forget()
            return frozenset()
        blocks = webgpucrowd.blocks_of(rows.groups, made_of.view.camera, moved)
        if any(each is None for each in blocks):
            rows.forget()
            return frozenset()
        for group, made in zip(rows.groups, blocks, strict=True):
            assert made is not None
            self.crowd_group_draw(group, made, made_of)
        made_of.crowd_shapes = set(rows.members)
        made_of.crowd_used = rows.used
        return rows.members

    def crowd_group_draw(self, group: webgpucrowd.CrowdGroup, blocks: bytes, shapes: ViewShapes) -> None:
        """The instanced draw of ``group``'s figures, with ``blocks`` for their records, and the batch of those that cast shadows."""
        first = group.first
        draw = _Draw(first.mesh, b'', first.resources, first.cull,
                     webgpuscene.turned_front_face(first.front_face, group.flipped != shapes.view.flip_winding), False, 0.0,
                     kind='mesh', mapping=first.mapping, extras=first.extras)
        draw.instanced, draw.instances = True, len(group)
        draw.token = first.token
        draw.skin = first.skin
        draw.instance_blocks = blocks
        draw.ray_worlds = group.worlds
        draw.movers = group.movers(self._frames)
        shapes.crowd_draws.append(draw)
        self.stats.instanceGroups += 1
        self.stats.instances += len(group)
        if group.casts:
            worlds, joints = group.casters()
            emissive = np.ascontiguousarray(group.tails[:, 16:28]).view(np.float32) if group.tails.shape[1] >= 28 else None
            if emissive is not None and not group.all_cast:
                emissive = emissive[group.casting]
            shapes.crowd_casters.append(_CasterBatch(first.mesh, worlds, joints, group.boxes, first.skin, group.poses(), emissive))

    def record_crowds(self, device: Device, shapes: list, made_of: ViewShapes) -> None:
        """Keep the crowds :meth:`crowd_batches` just drew as columns, where every figure of them is one a frame need ask nothing of again.

        Figures are kept whose pose a compute pass writes and whose pose the processor wrote, which each frame places in the palette as one block.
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
                joints = [self.joint_base(each) for each in geometries]
                if not all(computed):
                    palette = self.skin_palette()
                    ranges = [palette.range_of(each) for each in geometries]
                    if any(held is None for held in ranges) or len({held.count for held in ranges if held is not None}) != 1:
                        return
            groups.append(webgpucrowd.CrowdGroup([shape for shape, _s, _m, _p in members], [path for _sh, _s, _m, path in members], statics,
                                                 [matrix for _sh, _s, matrix, _p in members], flipped, joints, ranges))
        self._crowd_rows.record(shapes, groups, used, self.crowd_stamp(device, view))

    def crowd_batch(self, entries: list, indices: list[int], heads: list[bytes], flipped: bool, shapes: ViewShapes) -> None:
        """The instanced draw of the figures ``indices`` of ``entries``, and the batch of those that cast shadows."""
        first = entries[indices[0]][1]
        blocks: list[bytes] = []
        casting: list[int] = []
        joints: list[float] = []
        view = shapes.view
        scoped = bool(view.scopes) or bool(view.environment_scope)
        for at, index in enumerate(indices):
            shape, static, _matrix, path = entries[index]
            tail = (webgpuscene.scoped_tail(static.tail, view.scopes.mask(path), bool(view.environment_scope.mask(path)))
                    if scoped else static.tail)
            base = None
            if static.skin is not None:
                base = self.joint_base(static.skin)
                tail = webgpuskin.joint_scope(tail, base)
            blocks.append(heads[index] + tail)
            shapes.crowd_shapes.add(shape)
            if static.casts:
                casting.append(at)
                joints.append(0.0 if base is None else base + 1.0)
        draw = _Draw(first.mesh, b'', first.resources, first.cull,
                     webgpuscene.turned_front_face(first.front_face, flipped != view.flip_winding), False, 0.0,
                     kind='mesh', mapping=first.mapping, extras=first.extras)
        draw.instanced, draw.instances = True, len(indices)
        draw.token = first.token
        draw.skin = first.skin
        draw.instance_blocks = b''.join(blocks)
        draw.ray_worlds = np.asarray([entries[index][2] for index in indices], dtype=np.float64).reshape(-1, 4, 4)
        draw.movers = webgpumotion.Movers(
            [webgpumotion.token_of(entries[index][3]) for index in indices],
            np.asarray([entries[index][2] for index in indices], dtype=np.float64).reshape(-1, 4, 4),
            [self.pose_stamp(entries[index][1].skin) for index in indices])
        shapes.crowd_draws.append(draw)
        self.stats.instanceGroups += 1
        self.stats.instances += len(indices)
        if casting:
            members = [entries[indices[at]] for at in casting]
            statics = [static for _shape, static, _m, _p in members]
            local = ((lambda: np.asarray(self.posed_boxes_of(statics))) if first.skin is not None
                     else (lambda: np.broadcast_to(first.mesh.corners(), (len(statics), 8, 3))))
            shapes.crowd_casters.append(_CasterBatch(
                first.mesh, np.asarray([matrix for _shape, _static, matrix, _path in members], dtype=np.float64),
                np.asarray(joints, dtype=np.float32) if first.skin is not None else None, local, first.skin,
                tuple(static.skin.skin_version for static in statics) if first.skin is not None else None,
                np.array([np.frombuffer(static.tail, np.float32, 3, 16) for static in statics]) if len(first.tail) >= 28 else None))

    @staticmethod
    def draws_nothing(shape: Any) -> bool:
        """Whether ``shape`` puts nothing on screen: its state's answer, or the shape's own where it settles that for itself."""
        if shapestate.stateful(shape):
            return not shapestate.state_of(shape).drawing
        return bool(getattr(shape, 'drawsNothing', lambda: False)())

    def mesh_draw(self, view: ShapeView, static: _Static, head: bytes, model_view: np.ndarray, depth: float, mirrored: bool,
                  shape: Any, path: Any, world: Optional[np.ndarray] = None) -> _Draw:
        """The draw in ``view`` of a shape's triangles placed by ``model_view`` (and ``world``, its object's place in the world), whose matrices are ``head``."""
        if view.request.capturing and static.captured is not None:
            static = static.captured
        zone = None
        if view.sources is not None and view.sources[3] and path is not None:
            zone = self._zones.answer(path, world if world is not None else path.transformMatrix(), self.bounds_of(shape), view.zone_layer)
        mirror = 0
        if static.mirror and path is not None and self._reading_lookups:
            found = self.mirror_lookup(path, view.request.seen_in)
            if found is not None:
                mirror = self._mirror_states.add(webgpumirrors.pack_mirror(found, self._mirror_levels))
        tail = webgpuscene.scoped_tail(
            static.tail, (view.scopes.mask(path) | (0 if zone is None else zone.mask)) if path is not None else 0,
            bool(view.environment_scope.mask(path)) if path is not None else False)
        if static.skin is not None:
            tail = webgpuskin.joint_scope(tail, self.joint_base(static.skin))
        planes = None
        features = 0
        if (view.sources or static.wave is not None or static.card is not None) and path is not None:
            tail, planes, features = self.stated_tail(view, tail, static, shape, path, world, None if zone is None else zone.pack, mirror)
        elif static.fog_depths:
            tail = webgpustate.state_scope(tail, self._states.add(webgpustate.pack_state(fog_depths=True)))
            features = webgpustate.READS_STATE
        made = _Draw(static.mesh, head + tail, static.resources, static.cull,
                     webgpuscene.turned_front_face(static.front_face, mirrored != view.flip_winding),
                     static.blended, float(depth), kind=static.kind,
                     mapping=static.mapping, extras=static.extras)
        made.token = static.token
        made.tail = tail
        made.modes = static.modes
        made.square_tail = static.square_tail
        made.model_view = model_view
        made.shadow_only = static.shadow_only
        made.rays = static.rays
        made.proxied = static.proxied
        made.skin = static.skin
        made.clipped = planes is not None and len(planes) > 0
        made.discards = static.discards or made.clipped
        made.mirror = mirror > 0
        if static.mirror:
            made.reflecting = shape
        made.features = features
        made.waved = static.wave is not None
        made.wave = static.wave
        made.reach = webgpustate.wave_reach(static.wave)
        made.group_key = None if static.mirror else static.group_key
        made.scatters = static.scatters
        if static.glass:
            made.glass = True
        elif static.weighted and static.blended:
            made.weighted = True
        placements = getattr(shape, 'instancePlacements', None)
        made.placements = None if placements is None else placements()
        if view.wire is not None and static.kind == 'mesh':
            # The triangles' edges or corners, from the mesh's own storage: not instanced, and with no tangents.
            made.wire = view.wire
            made.group_key = None
            made.extras = False
        return made

    def stated_tail(self, view: ShapeView, tail: bytes, static: _Static, shape: Any, path: Any, world: Optional[np.ndarray],
                    zone_pack: Optional[Any] = None, mirror: int = 0) -> tuple[bytes, Optional[np.ndarray], int]:
        """``tail`` with the state a draw has when the frame has a LocalFog, ClipPlanes, a light grid or zones, the planes that clip it and the ``FEATURES`` its fragments read.

        The fog is the deepest LocalFog whose group the path is in; the planes are those that reach the path, in the shape's own
        space; the grid's light is the grid's at the middle of the shape, for a shape that has no lightmap of its own; the zones are
        the layers of environment that reach the shape (``zone_pack``); the wave is the water geometry's, at its ``wave_time``.
        """
        fogs, clips, grid, _zones = view.sources or (None, None, None, False)
        fog = None
        found = localfog.fog_for(fogs, path) if fogs else None
        if found is not None:
            fog = found[-1].fogParameters(found.transformMatrix())
        planes = None
        if clips and clipscope.clipped_by_pass(shape):
            planes = clips.object_planes(path, world if world is not None else path.transformMatrix())
        light = None
        if grid is not None and not webgpustate.carries_lightmap(shape):
            light = webgpustate.grid_light(grid, world if world is not None else path.transformMatrix(), self.bounds_of(shape))
        wave = webgpustate.wave_rows(static.wave)
        card = static.card
        if (fog is None and not static.fog_depths and (planes is None or not len(planes)) and light is None and zone_pack is None and not mirror
                and wave is None and card is None):
            return tail, planes, 0
        zone = 0 if zone_pack is None else self._zone_states.add(webgpuzones.pack_zone_state(zone_pack))
        block = webgpustate.pack_state(fog=fog, fog_depths=static.fog_depths, planes=planes, grid=light, zone=zone, mirror=mirror, wave=wave, card=card)
        index = self._states.add(block)
        features = webgpustate.shader_features(index, clipped=planes is not None and len(planes) > 0, zoned=zone > 0, mirrored=mirror > 0,
                                               waved=wave is not None, carded=card is not None)
        return webgpustate.state_scope(tail, index), planes, features

    # -- planar reflections ----------------------------------------------------
    def mirrors_enabled(self) -> bool:
        """Whether mirrors and water reflect the scene this frame: the definition's ``planarReflections``, until a drawing of them fails."""
        if self._mirror_guard is not None and self._mirror_guard.failed:
            return False
        return renderoptions.flag(self.context, 'planarReflections', renderoptions.env_flag_once('OPENGLCONTEXT_PLANAR_REFLECTIONS', True))

    def scene_mirrors(self, walked: Any) -> list[tuple[Any, Any]]:
        """``(shape, path)`` of each shape of the frame that is a mirror, kept while the scene's shapes and what determines which are mirrors stay as they were."""
        from OpenGLContext.passes import reflection  # noqa: PLC0415 kept with its use

        shapes = walked.shapes
        generation = reflection.mirror_generation()
        held = self._mirror_cache
        if held is None or held[0] != generation:
            held = self._mirror_cache = (generation, weakref.WeakKeyDictionary())
        # The shapes and paths of a frame that are the objects of the frame before it, and the water's state, have its mirrors.
        asked = self._mirrors_found
        traced = (self._water_traced, self._mirrors_traced)
        if (asked is not None and asked[0] is held and asked[1] == traced and len(asked[2]) == len(shapes)
                and same_pairs(shapes, asked[2], asked[4])):
            return list(asked[3])
        known = held[1]
        mirrors = []
        for pair in shapes:
            flag = known.get(pair[0])
            if flag is None:
                flag = known[pair[0]] = reflection.shape_reflector(pair[0]) is not None
            if flag:
                mirrors.append(pair)
        if self._water_traced:
            # Water shaded by ray query reflects the ray scene: it is no mirror view.
            mirrors = [pair for pair in mirrors if not getattr(getattr(pair[0], 'geometry', None), 'waveStyle', None)]
        if self._mirrors_traced:
            # A frame that traces its reflections reflects its mirrors with the trace; water is reflected by the trace only where it is traced itself.
            mirrors = [pair for pair in mirrors if getattr(getattr(pair[0], 'geometry', None), 'waveStyle', None)]
        self._mirrors_found = (held, traced, list(shapes), tuple(mirrors), tuple(itertools.chain.from_iterable(shapes)))
        return mirrors

    def plan_mirror_views(self, context: Any, scene: Any, walked: Any, parts: Optional[list[webgpuparts.Part]],
                          window: tuple[int, int]) -> list['_Planned']:
        """The mirror views of this frame: the scene drawn through each mirror's camera into a tile of the atlas, one pass each.

        The planner (:class:`~OpenGLContext.passes.reflectionplanner.ReflectionPlanner`, the GL pass's own) is told each view's mirrors and
        says which reflections to draw this frame, within the definition's budget, and which tile each mirror reads.  A failure
        is logged once and switches planar reflections off, every mirror reflecting the probe from then on
        (:class:`~OpenGLContext.passes.layerguard.LayerGuard`).
        """
        from OpenGLContext.passes.layerguard import LayerGuard  # noqa: PLC0415 kept with its use

        if self._mirror_guard is None:
            self._mirror_guard = LayerGuard('planar reflection', off=self.mirrors_off, logger=log)
        found = self._mirror_guard.run(self.plan_mirrors, context, scene, walked, parts, window)
        return found or []

    def mirrors_off(self) -> None:
        """Leave nothing a mirror would read: each reflects the probe."""
        self._mirror_lookups, self._previous_lookups, self._reading_lookups = {}, {}, {}
        self._incomplete = set()

    def read_sight(self) -> None:
        """Take in what an earlier frame found of the mirror surfaces' visibility, where its answer has arrived."""
        queries = self._sight
        if queries is None:
            return
        queries.poll()
        if queries.reading == self._sight_read or queries.seen is None:
            return
        self._sight_read = queries.reading
        found: dict[Any, bool] = {}
        for shape, shown in zip(queries.tag, queries.seen, strict=True):
            found[shape] = found.get(shape, False) or shown
        self._sighted.update(found)

    def mirror_hidden(self, record: Any) -> bool:
        """Whether nothing of the mirror surface of ``record`` showed when it was last counted."""
        return self._sighted.get(record[5]) is False

    def begin_sight(self, device: Device, frame: Frame, plans: list['_Planned']) -> None:
        """Ready the frame to count what shows of the mirror surfaces the views of ``plans`` draw, where the device can."""
        self._counting = None
        if not any(each.reflecting is not None for plan in plans for each in plan.draws):
            return
        if self._sight is None:
            self._sight = device.create_occlusion_queries(SIGHT_QUERIES)
        if self._sight is not None and self._sight.idle:
            frame.reset_occlusion(self._sight)
            self._counting = []

    def encode_sight(self, device: Device, frame: Frame, stack: list['_Planned'], target: Texture, depth: Texture,
                     maps: Texture, cubes: Texture) -> None:
        """Count what shows of the mirror surfaces of the views ``stack``: each drawn again against the finished depth, writing nothing."""
        if self._counting is None:
            return
        for plan in stack:
            surfaces = [each for each in plan.draws if each.reflecting is not None and each.wire is None]
            surfaces = surfaces[:SIGHT_QUERIES - len(self._counting)]
            if not surfaces:
                continue
            with begin_pass(frame, None, depth, depth_read_only=True, rect=self.part_rect(plan, target)) as encoder:
                self.encode(device, encoder, surfaces, plan.frame_slot, self.pass_reads(None, maps, cubes), self.pass_state(sighting=True))

    def end_sight(self, frame: Frame, planned: '_Planned') -> None:
        """Make an answer of what the frame counted, and ask for one more frame where a hidden mirror was counted and
        the view or the shapes have changed since the last such, so that a mirror come into sight is drawn."""
        counted, self._counting = self._counting, None
        if counted is None or self._sight is None:
            return
        frame.resolve_occlusion(self._sight, len(counted), tag=tuple(counted))
        if not any(self._sighted.get(shape) is False for shape in counted):
            return
        view = np.asarray(planned.model_view, dtype=np.float64).tobytes()
        asked = self._sight_asked
        if (asked is None or asked[0] != view or len(asked[1]) != len(self._held_worlds)
                or any(was is not now for was, now in zip(asked[1], self._held_worlds, strict=True))):
            self._sight_asked = (view, list(self._held_worlds))
            self.request_redraw()

    def measure_mirror_views(self, planner: Any) -> None:
        """Move the planner's time scale by what the mirror views of an earlier frame cost, where the definition sets a ``reflectionMilliseconds``.

        The views are timed on the GPU (:class:`~OpenGLContext.render.device.GpuTimer`) and the answer arrives a frame or two after the views were
        drawn; the planner is told each reading once, with the time scale its frame was planned at.  A device with no timestamp queries measures
        nothing and the scale stays at 1.
        """
        target = float(renderoptions.number(self.context, 'reflectionMilliseconds', renderoptions.env_number_once('OPENGLCONTEXT_REFLECTION_MS', 0.0)))
        device = self._device
        if target <= 0.0 or device is None:
            self.stats.mirrorMilliseconds = None
            return
        if self._mirror_timer is None:
            self._mirror_timer = device.create_timer()
        timer = self._mirror_timer
        if timer is None:
            return
        timer.poll()
        self.stats.mirrorMilliseconds = timer.milliseconds
        self._mirror_tag = planner.schedule.time_scale
        if timer.milliseconds is not None:
            planner.schedule.measured(timer.milliseconds, target, scale=timer.tag, reading=(timer, timer.reading))

    def rendered_size(self, window: tuple[int, int]) -> tuple[int, int]:
        """The size a frame of a window ``window`` pixels is drawn at: ``renderScale`` of it where ``temporalAA`` upscales."""
        if renderoptions.option_choice(self.context, 'temporalAA') != 'taau':
            return window
        scale = (float(renderoptions.option_number(self.context, 'renderScale')) if self._temporal is None
                 else self._temporal.driver.plan.effective_scale)
        return temporalaa.scaled_size(window, min(1.0, max(temporalaa.MIN_SCALE, scale)))

    def mirror_budget(self, window: tuple[int, int]) -> Any:
        """The most this frame's reflections may cost, from the definition: ``reflectionViews`` mirror views (where unset, 2, since each is a draw of the scene, and 16 in a captured run) in an atlas of ``reflectionAtlas`` of the size the frame is drawn at."""
        from OpenGLContext.passes.reflectionatlas import FILL, atlas_size  # noqa: PLC0415 the GL pass's module
        from OpenGLContext.passes.reflectiontiles import Budget, default_views  # noqa: PLC0415 kept with its use

        views = int(renderoptions.number(self.context, 'reflectionViews', renderoptions.env_number_once(
            'OPENGLCONTEXT_REFLECTION_VIEWS', 0, integer=True)))
        # A frame that traces draws each mirror view with rays per fragment, which costs by the pixel: a quarter of the frame's, unless set.
        share = max(0.05, float(renderoptions.number(self.context, 'reflectionAtlas', renderoptions.env_number_once(
            'OPENGLCONTEXT_REFLECTION_ATLAS', 0.25 if self._traced else 0.5))))
        drawn = self.rendered_size(window)
        width, height = atlas_size(int(drawn[0]), int(drawn[1]), share)
        separate = int(renderoptions.number(self.context, 'reflectionSeparateViews', renderoptions.env_number_once(
            'OPENGLCONTEXT_REFLECTION_SEPARATE_VIEWS', 4, integer=True)))
        return (width, height), Budget(views=views if views > 0 else default_views(None, bool(getattr(self.context, 'renderingForCapture', False))), separate_views=separate, texels=int(width * height * FILL))

    def note_mirror_probes(self, mirrors: list[Any]) -> None:
        """Log once that a mirror naming a probe is drawn a view of the scene, which is all a WebGPU frame does for it.

        The planner's ``probes`` stays off, so a probed mirror is planned a view like any other.
        """
        from OpenGLContext.passes import mirrorprobe  # noqa: PLC0415 kept with its use
        from OpenGLContext.passes.reflection import shape_reflector  # noqa: PLC0415 kept with its use

        if self._probes_noted or not mirrorprobe.PROBES:
            return
        if any(mirrorprobe.is_probed(shape_reflector(shape)) for shape, _path in mirrors):
            self._probes_noted = True
            log.warning('a mirror names a probe of its surroundings, which a WebGPU frame does not read; the mirror is drawn a view of the scene')

    def plan_mirrors(self, context: Any, scene: Any, walked: Any, parts: Optional[list[webgpuparts.Part]],
                     window: tuple[int, int]) -> list['_Planned']:
        from OpenGLContext.multiview.strategy import ViewFrame  # noqa: PLC0415 the GL pass's module
        from OpenGLContext.multiview.views import View  # noqa: PLC0415 kept with its use
        from OpenGLContext.passes import reflection  # noqa: PLC0415 kept with its use
        from OpenGLContext.passes.reflectionplanner import ReflectionPlanner  # noqa: PLC0415 kept with its use

        device = self._device
        assert device is not None
        self._previous_lookups = {}
        previous, self._mirror_lookups = self._mirror_lookups, {}
        self._reading_lookups = self._mirror_lookups
        self._incomplete = set()
        mirrors = self.scene_mirrors(walked) if self.mirrors_enabled() else []
        self.note_mirror_probes(mirrors)
        if self._mirror_planner is None:
            self._mirror_planner = ReflectionPlanner()
        planner = self._mirror_planner
        if not mirrors:
            planner.reset()
            return []
        self.measure_mirror_views(planner)
        self.read_sight()
        planner.hidden = self.mirror_hidden
        size, budget = self.mirror_budget(window)
        records = [webgpumirrors.mirror_record(shape, path, path.transformMatrix(), self.bounds_of(shape), np.identity(4)) for shape, path in mirrors]
        if self._base_view is None:
            self._base_view = View()
        frames = []
        for part in (parts if parts is not None else [None]):
            with (contextlib.nullcontext() if part is None else webgpuparts.camera_context(part, window)):
                projection, model_view = self.camera(context, None, None if part is None else part.camera)
            rect = (0, 0, int(window[0]), int(window[1])) if part is None else (int(part.rect[0]), int(part.rect[1]), int(part.rect[2]), int(part.rect[3]))
            frame = ViewFrame(self._base_view if part is None else part.view, None if part is None else part.camera, rect, model_view,
                              projection, np.dot(model_view, projection), None)
            frame.toRender = [(sort, (np.asarray(world, dtype=np.float64) @ np.asarray(model_view, dtype=np.float64)).astype(np.float32),
                               world, bounds, path, shape) for sort, _mv, world, bounds, path, shape in records]
            frames.append(frame)
        planner.allowed = self._zones.mirror_allowed if self._zones.mirrors_zoned() else None
        bounces = int(renderoptions.number(self.context, 'reflectionBounces', renderoptions.env_number_once(
            'OPENGLCONTEXT_REFLECTION_BOUNCES', 2, integer=True)))
        mirror_paths = [path for _shape, path in mirrors]

        def mirrors_in(frame: Any) -> list[Any]:
            return self.mirrors_seen_through(frame, records)

        plan = planner.plan(frames, size, budget, inside=mirrors_in, bounces=bounces,
                            shown=lambda frame: [record for record in frame.toRender if any(record[4] is path for path in mirror_paths)])
        if not plan.lookups:
            if plan.unfinished:
                self.request_redraw()
            return []
        atlas = self._atlas
        if atlas is None or atlas.size != size:
            from OpenGLContext.windowsystem.devicewindow import DEPTH_FORMAT  # noqa: PLC0415 kept with its use

            atlas = self._atlas = webgpumirrors.Atlas(device, size[0], size[1], DEPTH_FORMAT)
            self._groups.clear()
            previous = {}
            drawn = {draw.key for draw in plan.draws}
            planner.keep_only(drawn)
            plan.lookups = {key: lookup for key, lookup in plan.lookups.items() if plan.canonical(key) in drawn}
            if not plan.lookups:
                return []
        self._mirror_lookups = plan.lookups
        # Only what was drawn once the pass settled is passed on to another mirror.
        self._previous_lookups = {key: lookup for key, lookup in previous.items() if not lookup.provisional}
        atlas.mipmapped = plan.rough
        plans: list[_Planned] = []
        bounce = False
        try:
            for draw in plan.draws:
                self._reading_lookups = self._previous_lookups
                self._mirror_levels = 0.0
                made = self.plan_mirror_view(context, scene, walked, draw, plan, planner, atlas, window, records, mirrors_in)
                bounce = bounce or made.reflects
                plans.append(made)
        finally:
            self._reading_lookups = self._mirror_lookups
            self._mirror_levels = atlas.levels
        if self._incomplete:
            planner.redo(self._incomplete)
        for made in plans:
            made.reads_kept = True
        if plans:
            plans[0].keep_atlas = bounce
        if plans:
            plans[-1].mipmap_atlas = plan.rough
        if plan.unfinished or self._incomplete:
            self.request_redraw()
        return plans

    @staticmethod
    def shade_mirror_views(primary: '_Planned', views: list['_Planned']) -> None:
        """Let the mirror views, the drawings of generated textures of the frame's own scene and the captures of zones' probes read the shadow maps the frame's ``primary`` plan made, through their own cameras, as the GL pass's do."""
        if primary.shadows is None:
            return
        for view in views:
            view.reads_shadows = True
            view.shadow_block = webgpushadow.pack_shadows(primary.shadows, view.model_view, lamp_index=view.lamp_index)

    def mirrors_seen_through(self, frame: Any, records: list[tuple]) -> list[Any]:
        """The scene's mirrors inside the frustum of a mirror view's ``frame``, as draw records."""
        if not records:
            return []
        world = np.asarray([np.asarray(record[2], dtype=np.float64) for record in records]).reshape(-1, 4, 4)
        boxes = np.asarray([webgpuzones.world_box(record[2], record[3]) for record in records])
        corners = np.stack([np.array([(x, y, z) for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])])
                            for low, high in boxes])
        seen = webgpushadow.inside_frustum(corners, np.identity(4), frame.modelproj)
        modelview = np.asarray(frame.modelView, dtype=np.float64)
        return [(record[0], (world[index] @ modelview).astype(np.float32), record[2], record[3], record[4], record[5])
                for index, (record, kept) in enumerate(zip(records, seen, strict=True)) if kept]

    def plan_mirror_view(self, context: Any, scene: Any, walked: Any, draw: Any, plan: Any, planner: Any, atlas: webgpumirrors.Atlas,
                         window: tuple[int, int], records: list[tuple], mirrors_in: Any) -> '_Planned':
        """The plan of one mirror view: the opaque shapes in its camera's view, drawn as linear HDR into its tile of the atlas.

        The mirror's own surface is left out, and so is a mirror in the view whose reflection for it is drawn this frame for the first
        time (the view is drawn again the next frame, when that reflection is there to read).
        """
        from OpenGLContext.passes import reflection  # noqa: PLC0415 kept with its use

        mirror = draw.mirror
        camera = webgpugenerated.FixedCamera(mirror.modelView, mirror.projection)
        frame = SimpleNamespace(view=draw.view, modelView=mirror.modelView, modelproj=mirror.modelproj, projection=mirror.projection)
        inside = mirrors_in(frame)
        kept, left_out = planner.contents(plan, draw, inside, self._previous_lookups)
        if left_out:
            self._incomplete.add(draw.key)
        kept_paths = [record[4] for record in kept]
        left = [record[4] for record in inside if not any(record[4] is path for path in kept_paths)]
        own = set(draw.paths)
        part = webgpuparts.Part(draw.view, camera, draw.tile.rect)
        part.clip = 'flipped'
        part.shape_mask = [id(path) not in own and not any(path is gone for gone in left) for _shape, path in walked.shapes]  # noqa: OGC131 the planner names a view's own mirrors by the id of their live paths
        visible = self._part_state.restrict(walked, part)
        self._cull = np.asarray(mirror.modelproj, dtype=np.float64)
        try:
            made = self.prepare_part(context, scene, visible, ViewRequest(
                (atlas.size[0], atlas.size[1]), self.navigation_of(walked), part, capturing=True, capture_hdr=True, seen_in=draw.view,
                shadows=False, reads_shadows=False))
        finally:
            self._cull = None
        made.steps = [_Step('colour', webgpumirrors.view_draws(made.draws, self._zones.own_probes))]
        made.hdr = True
        made.tile = tuple(int(v) for v in draw.tile.rect)  # type: ignore[assignment]  # four ints
        made.capture = (None, atlas, None)
        made.reflects = any(d.mirror for d in made.draws)
        return made

    def navigation_of(self, walked: Any) -> Any:
        """The NavigationInfo bound in ``walked``, whose headlight a drawing of the scene takes."""
        path = binding.current_path(list(walked.navigations))
        return None if path is None else path[-1]

    def mirror_lookup(self, path: Any, seen_in: Any) -> Optional[Any]:
        """What the mirror at ``path`` reads in the view ``seen_in`` (None for the viewer's): the lookup for the view, or for the view it is seen from, and so on to the viewer's."""
        from OpenGLContext.passes.reflectionplanner import ReflectedView, lookup_key  # noqa: PLC0415 kept with its use

        lookups = self._reading_lookups
        if not lookups:
            return None
        view = seen_in if seen_in is not None else self._base_view
        found = lookups.get(lookup_key(view, path))
        while found is None and isinstance(view, ReflectedView):
            view = view.source
            found = lookups.get(lookup_key(view, path))
        return found

    def zone_layers(self) -> webgpuzones.ProbeLayers:
        """The layers of the probe that zones are given, made when the first is asked for."""
        if self._zone_layers is None:
            self._zone_layers = webgpuzones.ProbeLayers()
        return self._zone_layers

    def zone_probe_layer(self, zone: Any, capturing: Any = None) -> float:
        """Which layer of the probe ``zone``'s environment reads this frame.

        The scene's own environment for a zone that captures nothing, or whose probe is not the prefiltered one a frame lit by the
        probe reads.  A capturing zone is asked for here, since this is where the pass is told that something it lights is being drawn;
        until its first capture it reads the scene's environment, except inside that capture, where it reads none.
        """
        from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight  # noqa: PLC0415 kept with its use

        setting = zone.setting(ENVIRONMENT)
        light = getattr(setting, 'light', None) if setting is not None else None
        if self._lit_by is None:
            return zonelayers.SCENE_PROBE
        if isinstance(light, ImageBasedLight):
            return self.image_light_layer(light)
        if setting is None or not bool(getattr(setting, 'capture', False)):
            return zonelayers.SCENE_PROBE
        layers = self.zone_layers()
        if layers.schedule.request(zone.zone):
            self.request_redraw()
        layer = layers.schedule.layer(zone.zone)
        if layer is None:
            return zonelayers.NO_ENVIRONMENT if capturing is zone.zone else zonelayers.SCENE_PROBE
        return float(layer)

    def image_light_layer(self, light: Any) -> float:
        """The layer an image-based light a zone names is in, once it has been uploaded; the scene's until then."""
        layers = self.zone_layers()
        if layers.schedule.reserve(light) or (
                layers.schedule.layer(light) is not None and layers.uploaded.get(light) != light.version):
            layers.waiting[light] = light
            self.request_redraw()
        layer = layers.schedule.layer(light)
        return zonelayers.SCENE_PROBE if layer is None else float(layer)

    def grow_probe(self, wanted: int) -> None:
        """Make the probe again with arrays of room for ``wanted`` cubes, and fill each layer from what it was filled from."""
        device = self._device
        probe = self._probe
        if device is None or probe is None:
            return
        self._probe_capacity = max(self._probe_capacity, webgpuzones.capacity_for(wanted))
        if probe.layers >= self._probe_capacity:
            return
        self._probe = self.fill_layers(device, webgpuibl.build_probe(device, probe.source, self._probe_capacity))
        self._lit_by = self._probe
        self._groups.clear()
        self._zones.probe_version += 1

    def fill_layers(self, device: Device, probe: webgpuibl.Probe) -> webgpuibl.Probe:
        """``probe`` with every zone layer filled again from what it was filled from before."""
        layers = self._zone_layers
        if layers is None:
            return probe
        for layer, (kind, source) in list(layers.sources.items()):
            if layer >= probe.layers:
                continue
            if kind == 'capture':
                webgpuibl.convolve_cube(device, probe, source.color, layer)
            else:
                webgpuibl.upload_light(device, probe, source, layer)
        return probe

    def upload_waiting_lights(self) -> None:
        """Put each image-based light a zone names that is waiting for its layer into it."""
        layers = self._zone_layers
        probe = self._probe
        device = self._device
        if layers is None or probe is None or device is None or self._lit_by is None:
            return
        schedule = layers.schedule
        if not layers.waiting:
            return
        if schedule.layers > probe.layers:
            self.grow_probe(schedule.layers)
            probe = self._probe
            assert probe is not None
        for key, light in list(layers.waiting.items()):
            layer = schedule.layer_of(key)
            current = layers.uploaded.get(key) == light.version
            if layer is None or (schedule.layer(key) is not None and current):
                del layers.waiting[key]
                continue
            try:
                webgpuibl.upload_light(device, probe, light, layer)
            except Exception:  # noqa: BLE001 a light that cannot be uploaded leaves its zone lit by the scene's environment
                log.exception('the image-based light of a zone could not be uploaded; the zone is lit by the scene\'s environment')
                del layers.waiting[key]
                continue
            del layers.waiting[key]
            layers.uploaded[key] = light.version
            layers.sources[layer] = ('light', light)
            if schedule.layer(key) is None:
                schedule.finished(key)
            self._zones.probe_version += 1

    def plan_zone_captures(self, context: Any, scene: Any, walked: Any) -> list['_Planned']:
        """This frame's share of the zone captures: the faces of the nearest capturing zone's cube, drawn before the frame as linear HDR.

        A zone is captured as GL captures it (:class:`~OpenGLContext.passes.zoneprobes.CaptureSchedule`): twice when something it lights is first drawn and once
        more when the camera is first inside it, the first time with no environment of its own and each later one lit by the capture
        before.  The cube is convolved into the zone's layer of the probe after its last face (``_Planned.convolve``).
        """
        from OpenGLContext.multiview.views import View  # noqa: PLC0415 kept with its use
        from OpenGLContext.passes import shadowmath  # noqa: PLC0415 kept with its use
        from OpenGLContext.windowsystem.devicewindow import DEPTH_FORMAT  # noqa: PLC0415 kept with its use

        layers = self._zone_layers
        device = self._device
        probe = self._probe
        if layers is None or device is None or probe is None or self._lit_by is None or not self._zones.environment:
            return []
        schedule = layers.schedule
        camera = self._zones.camera_point()
        if camera is not None:
            weights = self._zones.weights_at(camera)
            for each in self._zones.environment:
                if bool(getattr(each.setting(ENVIRONMENT), 'capture', False)) and weights.get(each, 0.0) >= 1.0:
                    schedule.camera_inside(each.zone)
        by_key: dict[Any, Any] = {each.zone: each for each in self._zones.environment}

        def distance(key: Any) -> float:
            found = by_key.get(key)
            if found is None:
                return float('inf')
            return 0.0 if camera is None else max(0.0, float(found.shape.distance(camera)))

        key = schedule.next(distance)
        placed = None if key is None else by_key.get(key)
        if key is None or placed is None:
            return []
        if schedule.layers > probe.layers:
            self.grow_probe(schedule.layers)
        platform = context.getViewPlatform()
        near, far = webgpugenerated.depth_range(platform)
        projection = shadowmath.cube_projection(near, far)
        setting = placed.setting(ENVIRONMENT)
        centre = placed.to_world(getattr(setting, 'captureCentre', (0.0, 0.0, 0.0)))
        target = self._zone_cubes.get(placed.zone)
        if target is None:
            target = self._zone_cubes[placed.zone] = webgpugenerated.CubeTarget(
                device, webgpuibl.ENV_SIZE, DEPTH_FORMAT, color_format=HDR_FORMAT)
        faces = schedule.faces(key, self.zone_capture_faces())
        navigation = binding.current_path(list(walked.navigations))
        plans: list[_Planned] = []
        self._zones.probe_version += 1
        try:
            for face in faces:
                part = webgpuparts.Part(View(), webgpugenerated.FixedCamera(shadowmath.cube_face_view(centre, face), projection),
                                        (0, 0, target.size, target.size))
                part.clip = 'flipped'
                visible = self._part_state.restrict(walked, part)
                plan = self.prepare_part(context, scene, visible, ViewRequest(
                    (target.size, target.size), None if navigation is None else navigation[-1], part, capturing=True, capture_hdr=True,
                    zone_capturing=placed.zone, shadows=False, reads_shadows=False))
                # Only the opaque surfaces are drawn, and the background behind them.
                plan.steps = [_Step('colour', [draw for draw in plan.draws if not draw.blended and not draw.glass])]
                plan.capture = (placed.zone, target, face)
                plan.hdr = True
                plans.append(plan)
        finally:
            self._zones.probe_version += 1
        if schedule.drawn(key, len(faces)):
            layer = schedule.layer_of(key)
            assert layer is not None
            plans[-1].convolve = layer
            layers.sources[layer] = ('capture', target)
            schedule.finished(key)
            self._zones.probe_version += 1
        self.request_redraw()
        return plans

    def zone_capture_faces(self) -> int:
        """How many faces of a zone's cube may be drawn in one frame: the context's ``zoneCaptureFaces``, else ``OPENGLCONTEXT_ZONE_CAPTURE_FACES``, else 6."""
        from OpenGLContext.passes.zoneprobes import FACES_PER_FRAME  # noqa: PLC0415 the GL pass's module imports GL

        return max(1, min(6, int(renderoptions.number(
            self.context, 'zoneCaptureFaces',
            renderoptions.env_number_once('OPENGLCONTEXT_ZONE_CAPTURE_FACES', FACES_PER_FRAME, integer=True)))))

    @staticmethod
    def is_mirror(shape: Any) -> bool:
        """Whether ``shape``'s surface mirrors the scene: its material carries a reflector, or it is water."""
        from OpenGLContext.passes import reflection  # noqa: PLC0415 kept with its use

        return reflection.shape_reflector(shape) is not None

    def bounds_of(self, shape: Any) -> Any:
        """``shape``'s bounding volume, or None for a shape with none."""
        from OpenGLContext.scenegraph import boundingvolume  # noqa: PLC0415 kept with its use

        try:
            return shape.boundingVolume(self)
        except (AttributeError, boundingvolume.UnboundedObject):
            return None

    @staticmethod
    def posed_boxes_of(statics: list[_Static]) -> list[np.ndarray]:
        """The box of each of ``statics``' posed geometries, which share their vertices, joints and weights; kept on the static until the pose moves.

        The boxes whose pose has moved are made together (:func:`~OpenGLContext.passes.webgpuskin.posed_corners_of`).
        """
        stale = [each for each in statics if each.posed is None or each.posed[0] != each.skin.skin_version]
        if stale:
            for each, box in zip(stale, webgpuskin.posed_corners_of([each.skin for each in stale]), strict=True):
                each.posed = (each.skin.skin_version, box)
        boxes: list[np.ndarray] = []
        for each in statics:
            assert each.posed is not None
            boxes.append(each.posed[1])
        return boxes

    def posed_boxes(self, geometries: list[Any]) -> list[np.ndarray]:
        """:meth:`posed_box` of each of ``geometries``, which share their vertices, joints and weights; the boxes whose pose has moved are made together."""
        held = self._posed_boxes
        stale = [each for each in geometries if (found := held.get(each)) is None or found[0] != each.skin_version]
        if stale:
            for each, box in zip(stale, webgpuskin.posed_corners_of(stale), strict=True):
                held[each] = (each.skin_version, box)
        return [held[each][1] for each in geometries]

    def posed_box(self, geometry: Any) -> np.ndarray:
        """The eight corners of the box that holds ``geometry`` in its pose, made again when the pose is."""
        version = geometry.skin_version
        held = self._posed_boxes.get(geometry)
        if held is None or held[0] != version:
            held = self._posed_boxes[geometry] = (version, webgpuskin.posed_corners(geometry))
        return held[1]

    def skin_palette(self) -> webgpuskin.SkinPalette:
        """The device's joint palette, made when the first skinned mesh is drawn."""
        # Asked for between frames as well, as a crowd does: before the first frame, and after a loss, the window system's device is the next frame's.
        if self._device is None or self._device.lost is not None:
            device = self.context.windowsystem.liveDevice()
            if device is not None and device is not self._device:
                self._forget(device)
        if self._skin is None:
            assert self._device is not None
            self._skin = webgpuskin.SkinPalette(self._device)
        return self._skin

    def joint_base(self, geometry: Any) -> Optional[int]:
        """The first joint of ``geometry``'s range of the palette, its pose written there; None for a mesh not yet posed.

        The range of a mesh whose pose a compute pass writes (``Crowd``) is not written here.
        """
        if geometry.skin_is_computed:
            return self.skin_palette().reserved_base(geometry)
        pose = geometry.skin_pose()
        if pose is None:
            return None
        return self.skin_palette().place(geometry, pose[0], pose[1])

    def instancing_enabled(self) -> bool:
        """Whether shapes that draw alike are collapsed: the definition's ``instancing``, else ``OPENGLCONTEXT_INSTANCING``."""
        return renderoptions.flag(self.context, 'instancing', renderoptions.env_flag_once('OPENGLCONTEXT_INSTANCING', True))

    @staticmethod
    def instance_minimum() -> int:
        """The fewest instances worth one instanced draw: ``OPENGLCONTEXT_INSTANCE_MIN``, 4 where it is unset."""
        return int(renderoptions.env_number_once('OPENGLCONTEXT_INSTANCE_MIN', 4, integer=True))

    def collapse(self, device: Device, draws: list[_Draw], used: int = 0) -> list[_Draw]:
        """``draws`` with the opaque shapes that draw alike collapsed into instanced draws, as the GL pass collapses them.

        Shapes share one draw where they have the same mesh, textures and mapping, the same culling and
        winding once placed, and are not blended; their placements and material factors differ.  The
        groups come first, then what is left, in scene order.  A group has at least
        ``OPENGLCONTEXT_INSTANCE_MIN`` instances (4 by default), and a shape of placements is
        a group of its own whatever its count.  The records of a frame are kept to the device's
        storage binding size, and the groups past that are left as single draws; ``used`` records are already taken.
        """
        if not draws or not self.instancing_enabled():
            return draws
        from OpenGLContext.passes import instancing  # noqa: PLC0415 the instancing module imports GL

        records = [(None, d.model_view, d.world, None, None, d) for d in draws]
        groups, left = instancing.build_instance_groups(
            records, min_instances=self.instance_minimum(), key=lambda d: d.group_key,
            instanceable=lambda d: d.group_key is not None and d.kind == 'mesh')
        singles = [record[5] for record in left]
        # A shape that stands for placements draws them all or nothing: a group of its own where it is alone.
        for record in [r for r in left if r[5].placements is not None]:
            singles.remove(record[5])
            groups.append(instancing.InstanceGroup(record[5].group_key, record[5].mesh, None, [record]))
        capacity = max(1, device.storage_limit // webgpuscene.OBJECT_BYTES)
        made: list[_Draw] = []
        placed = [record[5] for group in groups for record in group.members if record[5].placements is not None]
        blocks = dict(zip(placed, webgpuscene.placed_block_runs(
            [d.model_view for d in placed], [d.placements for d in placed], [d.tail for d in placed]), strict=True))
        for group in groups:
            members = [record[5] for record in group.members]
            count = len(group)
            if used + count > capacity:
                singles.extend(members)
                continue
            used += count
            made.append(self.instanced_draw(members, count, blocks))
            for member in members:
                member.grouped = True
            self.stats.instanceGroups += 1
            self.stats.instances += count
        order = {draw: index for index, draw in enumerate(draws)}
        singles.sort(key=order.__getitem__)
        return made + self.pooled_runs(singles, capacity - used)

    def pooled_runs(self, draws: list[_Draw], room: int) -> list[_Draw]:
        """``draws`` with the runs of pooled meshes on one page that bind the same maps made one multi-draw each, in
        the place of the first.  ``room`` is how many more instance records the frame holds.  A skinned mesh, which reads its
        joints and weights beside the page, is drawn by itself."""
        runs: dict[tuple, list[_Draw]] = {}
        for each in draws:
            if (each.kind == 'mesh' and each.mesh.pooled is not None and each.group_key is not None and each.skin is None
                    and each.placements is None and not each.instanced and not each.blended and not each.glass
                    and not each.scatters and not each.mirror and each.wire is None):
                runs.setdefault((each.mesh.pooled.page, each.resources, each.mapping, each.extras, each.cull, each.front_face),
                                []).append(each)
        replaced: dict[_Draw, Optional[_Draw]] = {}
        for members in runs.values():
            if len(members) < 2 or len(members) > room:
                continue
            room -= len(members)
            replaced[members[0]] = self.pooled_draw(members)
            replaced.update(dict.fromkeys(members[1:]))
        if not replaced:
            return draws
        found = [replaced.get(each, each) for each in draws]
        return [each for each in found if each is not None]

    def pooled_draw(self, members: list[_Draw]) -> _Draw:
        """One draw of the pooled meshes of ``members``, a record each of an indirect multi-draw."""
        head = members[0]
        draw = _Draw(head.mesh, b'', head.resources, head.cull, head.front_face, False, head.depth,
                     kind='mesh', mapping=head.mapping, extras=head.extras)
        draw.instanced, draw.instances = True, len(members)
        draw.features = functools.reduce(operator.or_, (member.features for member in members), 0)
        draw.discards = any(member.discards for member in members)
        draw.instance_blocks = b''.join(member.block for member in members)
        parts = np.zeros((len(members), 5), np.uint32)
        parts[:, 0] = [member.mesh.index_count for member in members]
        parts[:, 1] = 1
        parts[:, 2] = [member.mesh.first_index for member in members]
        parts[:, 3] = [member.mesh.base_vertex for member in members]
        parts[:, 4] = np.arange(len(members))
        draw.parts = parts
        return draw

    def instanced_draw(self, members: list[_Draw], count: int, blocks: dict[_Draw, bytes]) -> _Draw:
        """One draw of ``members``, ``count`` instances counting each placement, in place of a draw each.

        ``blocks`` holds the object blocks of each member that stands for placements.
        """
        head = members[0]
        draw = _Draw(head.mesh, b'', head.resources, head.cull, head.front_face, False, head.depth,
                     kind='mesh', mapping=head.mapping, extras=head.extras)
        draw.instanced, draw.instances = True, count
        draw.token = head.token
        draw.modes = head.modes
        draw.blended = head.blended
        draw.scatters = head.scatters
        draw.skin = head.skin
        draw.features = functools.reduce(operator.or_, (member.features for member in members), 0)
        draw.discards = any(member.discards for member in members)
        draw.instance_blocks = b''.join(
            member.block if member.placements is None else blocks[member] for member in members)
        if all(member.motion_token is not None and member.world is not None for member in members):
            draw.movers = webgpumotion.Movers(
                [member.motion_token for member in members], np.asarray([member.world for member in members], dtype=np.float64),
                [self.pose_stamp(member.skin) for member in members],
                None if all(member.placements is None for member in members) else [member.placements for member in members])
        return draw

    def static_for(self, device: Device, shape: Any, budget: Optional['_BuildBudget'] = None) -> Optional[_Static]:
        """What ``shape`` draws with: the one made for an earlier frame while no field it was made from has been set.

        A shape that cannot be built is logged once and answers a static that draws nothing, which a field set on the shape clears.
        With a ``budget`` that is spent, the static the shape had before a field of it was set, and None for a shape that has had none:
        the frame draws the shape as it was, or without it, and the next makes it.
        """
        cache = self.context.cache
        held = cache.getData(shape, _STATIC_KEY)
        if held is not None and held.device is device and held.current():
            return cast(_Static, held)
        last = self._last_statics.get(shape)
        if last is not None and not (last.device is device and last.mesh is self._meshes.get(getattr(shape, 'geometry', None))):
            last = None
        if budget is not None and not budget.allows(last is not None):
            return last
        began = time.perf_counter()
        if budget is not None and self._ahead is not None and not self._ahead.ready(shape, budget.patience(last is not None)):
            budget.waited(time.perf_counter() - began, last is not None)
            return last
        try:
            made = self.complete_static(device, shape)
        except Exception:  # noqa: BLE001 one shape's failure must not take the frame with it
            log.exception('the shape %r could not be prepared for WebGPU and is left out until a field of it is set', shape)
            made = _Static(device, 'none')
        self.note_remade(shape)
        self._last_statics[shape] = made
        holder = webgpuwatch.StaticHolder(shape, made, _STATIC_KEY, self._changes, cache)
        shapestate.watch(holder, shape)
        if budget is not None:
            budget.spend(time.perf_counter() - began, last is not None)
        return made

    def complete_static(self, device: Device, shape: Any) -> _Static:
        """:meth:`build_static`'s static with what the shape itself says of it: its bounds, its shadows and its place in the ray scene."""
        made = self.build_static(device, shape)
        made.volume = self.volume_of(shape)
        made.bounded = made.volume is not None
        state = shapestate.state_of(shape)
        # A PBRMesh's arrays are relative to its origin; a geometry that draws through one answers them with the origin added.
        geometry = shape.geometry
        made.placed = isinstance(geometry, PBRMesh) and geometry.meshOrigin() is not None
        made.casts, made.shadow_only, made.rays, made.proxied = state.casts, state.shadow_only, state.rays, state.proxied
        # The ray scene holds triangles where their arrays put them, and a skinned mesh's are where its pose puts them.
        made.posed_rays = made.rays and made.skin is not None
        made.rays = made.rays and made.skin is None
        return made

    def note_remade(self, shape: Any) -> None:
        """Count the static of ``shape`` being made again, where it had one; not while a world loads, whose pictures arrive one after another."""
        if self._loading or shape not in self._last_statics:
            return
        frame, times = self._remade.get(shape, (self._frames, 0))
        self._remade[shape] = (self._frames, times + 1 if self._frames - frame <= RESTLESS_WITHIN else 1)

    def restless(self, shape: Any) -> bool:
        """Whether the look of ``shape`` is being animated (:data:`RESTLESS_AFTER`), so that it is drawn by itself."""
        found = self._remade.get(shape)
        return found is not None and found[1] >= RESTLESS_AFTER and self._frames - found[0] < RESTLESS_FRAMES

    def volume_of(self, shape: Any) -> Any:
        """``shape``'s bounding volume where it has one with points, else None."""
        from OpenGLContext.scenegraph import boundingvolume  # noqa: PLC0415 kept with its use

        try:
            volume = shape.boundingVolume(self)
            volume.getPoints()
        except (AttributeError, boundingvolume.UnboundedObject):
            return None
        return volume

    def has_bounds(self, shape: Any) -> bool:
        """Whether ``shape`` has a bounding volume with points, which is what the GL pass asks of each shape before it trims its projection."""
        from OpenGLContext.scenegraph import boundingvolume  # noqa: PLC0415 kept with its use

        if hasattr(shape, 'worldSphere'):
            return True     # an emitter always has a reach, and asking its box every frame costs as much as drawing it
        try:
            shape.boundingVolume(self).getPoints()
        except (AttributeError, boundingvolume.UnboundedObject):
            return False
        return True

    def mesh_pool(self, device: Device) -> webgpumeshpool.DeviceMeshPool:
        """The pages of ``device`` that pooled meshes are on, made with the first."""
        if self._pool is None:
            self._pool = webgpumeshpool.DeviceMeshPool(device)
        return self._pool

    def build_static(self, device: Device, shape: Any) -> _Static:
        geometry = shape.geometry
        if hasattr(geometry, 'effectiveFontStyle'):
            return _Static(device, 'text')
        if webgpunodes.drawer_class(geometry) is not None:
            return _Static(device, 'node')
        # A mesh whose vertices are written in place: its arrays are the ones the last upload was made from.
        written = None if not isinstance(geometry, PBRMesh) or geometry.is_static else geometry.deform_version
        ready = webgpuprepare.take_triangles(geometry)
        if written is not None:
            ready = None        # packed from the vertices the mesh had before they were written
        arrays = geometry_arrays(geometry) if ready is None else ready.arrays
        if arrays is None:
            built = self.stream_static(device, shape)
            if built is not None:
                return built
            self.note('geometry:%s' % type(geometry).__name__,
                      '%s draws no triangles and is not drawn on WebGPU' % type(geometry).__name__)
            return _Static(device, 'none')
        mesh = self._meshes.get(geometry)
        if mesh is not None and written is not None and mesh.written != written:
            mesh = None
        fog = webgpustate.fog_depths_of(geometry)
        estimate = not isinstance(geometry, PBRMesh)
        pools = device.multi_draw and isinstance(geometry, PBRMesh) and geometry.is_static
        skin = webgpuskin.skin_vertex_data(geometry) if webgpuskin.is_skinned(geometry) else None
        if mesh is None or not mesh.matches(arrays, fog, estimate, skin):
            if fog is not None:
                # Fog depths belong to the geometry, so its mesh is not shared with one that has the same triangles.
                mesh = self._meshes[geometry] = _Mesh(device, arrays, skin=skin, fog=fog, estimate=estimate)
            else:
                # Figures of one build have the same triangles, joints and weights, and share one mesh.
                content = None if written is not None and skin is None else webgpuscene.content_key(geometry, arrays)
                if content is None and skin is None and pools:
                    mesh = self._meshes[geometry] = _Mesh.in_pool(device, self.mesh_pool(device), arrays, ready)
                elif content is None and skin is not None and device.multi_draw:
                    # A skinned mesh's vertices are those of its rest pose for as long as it lives, so it is on a page of skinned meshes, which the
                    # static store draws figures from in runs.
                    mesh = self._meshes[geometry] = _Mesh.in_pool(device, self.mesh_pool(device), arrays, None, skin=skin, estimate=estimate)
                elif content is None and ready is not None:
                    mesh = self._meshes[geometry] = _Mesh.of(device, ready)
                elif content is None:
                    mesh = self._meshes[geometry] = _Mesh(device, arrays, skin=skin, estimate=estimate)
                else:
                    key = (content, estimate, None if skin is None else webgpuskin.skin_digest(skin))
                    shared = self._contents.get(key)
                    if shared is None and skin is not None and device.multi_draw:
                        shared = self._contents[key] = _Mesh.in_pool(device, self.mesh_pool(device), arrays, None, skin=skin, estimate=estimate)
                    elif shared is None and skin is None and pools:
                        # The shapes of equal triangles draw from the one range of a page, and those that differ from ranges of the same pages.
                        shared = self._contents[key] = _Mesh.in_pool(device, self.mesh_pool(device), arrays, ready)
                    elif shared is None:
                        shared = self._contents[key] = _Mesh(device, arrays, skin=skin, estimate=estimate)
                    mesh = self._meshes[geometry] = shared
            mesh.written = written
        appearance = shape.appearance or None
        static = self.mesh_static(device, shape, mesh, arrays, back=False)
        static.mirror = self.is_mirror(shape)
        if (static.group_key is not None and not (static.blended or static.glass or static.scatters or static.mirror or static.fog_depths)
                and static.card is None and not hasattr(shape, 'instancePlacements') and not getattr(shape, 'shadowOnly', False)):
            static.crowd_key = static.group_key
        if static.transmissive:
            static.captured = self.mesh_static(device, shape, mesh, arrays, back=False, transmission='off')
        if two_sided(appearance) and not getattr(geometry, 'solid', True):
            # The front faces with the material, then the back faces with the back material, each culling the other.
            static.back = self.mesh_static(device, shape, mesh, arrays, back=True)
            if static.back.transmissive:
                static.back.captured = self.mesh_static(device, shape, mesh, arrays, back=True, transmission='off')
            static.pictures.extend(static.back.pictures)
            static.generated.extend(static.back.generated)
        return static

    def mesh_static(self, device: Device, shape: Any, mesh: _Mesh, arrays: Any, back: bool,
                    transmission: Optional[str] = None) -> _Static:
        """The static of a shape's triangles drawn with the material of its front faces, or of its back faces where ``back``.

        ``transmission`` is the mode its glass is drawn under, the definition's where it is None.
        """
        from OpenGLContext.passes import pbrpass

        geometry = shape.geometry
        static = _Static(device, 'mesh')
        static.mesh = mesh
        if isinstance(geometry, PBRMesh) and not geometry.is_static:
            static.deformed = (geometry, geometry.deform_version)
        appearance = shape.appearance or None
        material = pbrpass.drawn_material(appearance, geometry, back)
        factors = webgpuprepare.factors_of(material)
        # A geometry node whose desktop draw lights it by terms of its own says which.
        own_factors = getattr(geometry, 'drawnFactors', None)
        if own_factors is not None:
            factors = own_factors(factors, arrays.attributes)
        opacity = self.opacity(appearance)
        maps = self.map_textures(device, material, static)
        mapping = texturemapping.texture_mapping(appearance, geometry)
        layers, extension = self.extension_maps(device, material, static)
        chain = texture_layers(appearance, geometry, back)
        plan, held_layers = self.layer_resources(device, chain, static, arrays, geometry)
        static.resources = self.resources_for(device, maps, extension, held_layers)
        alpha_mode, cutoff = pbrpass.appearance_alpha(appearance)
        routed = webgpuglass.route(self.transmission_of(material), transmission or self.transmission_mode(), alpha_mode == 'BLEND')
        static.transmissive = self.transmission_of(material) > 0.0 and (transmission or self.transmission_mode()) != 'off'
        if routed.opacity is not None:
            opacity = routed.opacity
        # A shape with a back material draws a side at a time, each culling the other.
        sides = two_sided(appearance) and not getattr(geometry, 'solid', True)
        solid = bool(getattr(geometry, 'solid', True))
        static.cull = 'front' if back else ('back' if solid or sides else 'none')
        static.front_face = 'ccw' if bool(getattr(geometry, 'ccw', True)) else 'cw'
        fill = drawproperties.fill_style(getattr(appearance, 'fillProperties', None))
        static.mapping = webgpuscene.mapping_bytes(
            mapping, webgpuglass.glass_bytes(factors, routed.transmission),
            webgpumaterial.pack_extension(factors, layers, fill, webgpumaterial.wire_winding(static.cull, static.front_face)),
            plan.block)
        mask = webgpuscene.map_bits(channel for channel, found in maps.items() if found is not None)
        reads_more = chain is not None and any(
            kind and (layer.coordinate == COORD_VOLUME or (layer.coordinate == COORD_SET and layer.set == 1))
            for layer, kind in zip(chain.layers, plan.kinds))
        static.extras = webgpuscene.wants_extras(mask, mapping, webgpumaterial.wants_tangents(factors, layers), reads_more)
        if mesh.skin_data is not None:
            # A posed vertex turns its tangent too, so the second buffer is always bound; the draw reads the palette.
            static.skin, static.extras = geometry, True
        if mesh.fog is not None:
            # The fog depths are in the second buffer.
            static.fog_depths, static.extras = True, True
        lightmap = lightmap_strength(material)
        if maps.get('lightmap') and getattr((getattr(material, 'textures', None) or {}).get('lightmap'), 'directional', False):
            mask |= webgpuscene.LIGHTMAP_DIRECTIONAL
        static.tail = webgpuscene.object_tail(
            factors, opacity, mask, 'COLOR_0' in arrays.attributes, lightmap,
            alpha_cutoff=cutoff if alpha_mode == 'MASK' else 0.0)
        static.cutout = alpha_mode == 'MASK'
        static.discards = static.cutout or not (fill is None or fill.filled)
        static.blended = routed.blended
        static.glass = routed.glass
        static.scatters = bool(int(factors['flags']) & pbrpass.VOLUME_SCATTER_BIT)
        static.weighted = bool(shape.drawsWeighted())
        if getattr(geometry, 'waveStyle', None):
            static.wave = geometry
        atlas = maps.get('baseColor') or maps.get('emissive')
        static.card = webgpustate.card_row(material, atlas.width if atlas is not None and atlas.width else 1)
        # Glass that blends draws alone, in the order of its origins; so does water, which each draw moves by a wave of its own.  Shapes of one skinned mesh
        # are in one pose, so they group.
        static.group_key = None if (routed.glass and routed.blended) or sides or static.wave is not None else (
            static.mesh, static.resources, static.mapping, static.extras, static.cull, static.front_face)
        self.with_modes(static, appearance, shape)
        return static

    def with_modes(self, static: _Static, appearance: Any, shape: Any) -> None:
        """Give ``static`` the blending and depth state of ``appearance``'s BlendMode and DepthMode.

        A BlendMode makes the shape blended.  A shape with either is drawn by itself; one that stands for placements keeps them
        as the one instanced draw of its own.
        """
        static.modes = rendermodes.device_modes(appearance)
        if static.modes is None:
            return
        static.blended = static.blended or static.modes[0] is not None
        if not hasattr(shape, 'instancePlacements'):
            static.group_key = None
        depth = getattr(appearance, 'depthMode', None)
        if depth and rendermodes.depth_state(depth).near_far != (0.0, 1.0):
            self.note('modes:depthRange', 'DepthMode.depthRange is not drawn on WebGPU or Vulkan')

    def transmission_mode(self) -> str:
        """How transmissive draws are drawn: ``full``, ``blend`` or ``off``, as :func:`~OpenGLContext.passes.transmission.resolve_mode` chooses for the definition's ``transmission``.

        ``auto`` is ``full`` on a hardware adapter and ``blend`` on a software one.  The answer is
        kept for the life of the device, as the GL pass keeps its own.
        """
        if self._transmission_mode is None:
            from OpenGLContext.passes import transmission  # noqa: PLC0415 the GL pass's module imports GL

            device = self._device
            assert device is not None
            renderer = device.description + (' software' if device.software else '')
            self._transmission_mode = transmission.resolve_mode(
                renderer, requested=renderoptions.choice(self.context, 'transmission', 'auto'))
        return self._transmission_mode

    @staticmethod
    def transmission_of(material: Any) -> float:
        """The transmission factor of a PhysicalMaterial, 0 for any other material."""
        from OpenGLContext.scenegraph.physicalmaterial import ChannelMaterial, source_of  # noqa: PLC0415 kept with its use

        source = source_of(material)
        if not isinstance(source, ChannelMaterial):
            return 0.0
        return float(getattr(source, 'transmission', 0.0) or 0.0)

    def oit_targets(self, device: Device, width: int, height: int) -> webgpuoit.Targets:
        """The targets of order-independent transparency for a frame of this size, made again when it changes."""
        if self._oit is None or self._oit.size != (width, height):
            self._oit = webgpuoit.Targets(device, width, height)
        return self._oit

    def backdrop_for(self, device: Device, width: int, height: int,
                     format: TextureFormat = webgpuglass.BACKDROP_FORMAT) -> webgpuglass.Backdrop:
        """The backdrop for a target of this size, in ``format``; made again when either changes."""
        if self._backdrop is None or self._backdrop.size != (width, height) or self._backdrop.format != format:
            self._backdrop = webgpuglass.Backdrop(device, width, height, format)
            self._groups.clear()
        return self._backdrop

    def map_textures(self, device: Device, material: Any, static: _Static) -> dict[str, Optional[_Map]]:
        """For each of the material's maps, its device texture, its sampler and its texels; None where it has no map.

        A map whose node has no pixels (an image still loading, a texture that is not a picture) is left
        out as GL leaves it out.  The pictures the textures were made from go to ``static``, which is made
        again when one changes.
        """
        held = getattr(material, 'textures', None) or {}
        found: dict[str, Optional[_Map]] = {}
        for channel in webgpuscene.MAP_CHANNELS:
            node = held.get(channel)
            movie = isinstance(node, MovieTexture)
            picture = self.movie_of(device, node, static) if movie else self.picture_of(device, node) if node else None
            if picture is not None:
                texture, state, width = picture
                found[channel] = _Map(texture, self.sampler_for(device, state), width)
                if not movie:
                    static.pictures.append((node, getattr(node, 'image', None)))
            elif isinstance(node, x3dnodes.RenderedTexture):
                target = self.generated_target(device, node, static)
                state = webgpuscene.sampler_state(node, target.size)
                found[channel] = _Map(target.texture, self.sampler_for(device, self.depth_sampler(state) if target.depth_map else state))
            else:
                found[channel] = None
                if node and not movie:
                    # A picture that comes to a node that has none is found when the node's ``image`` is no longer what it was.
                    static.pictures.append((node, getattr(node, 'image', None)))
        return found

    def resources_for(self, device: Device, maps: dict[str, Optional[_Map]],
                      extension: Optional[tuple[Texture, Sampler]] = None,
                      layers: Optional[_Layers] = None) -> _Resources:
        """The textures and samplers of a draw's maps, a white texture where it has none, shared with draws that read the same.

        ``extension`` is the array of extension maps and its sampler (:meth:`extension_maps`); a one-texel
        array where the draw has none.  ``layers`` are the textures of its texture layers (:meth:`layer_resources`);
        one-texel ones where it has none.
        """
        white, plain = self.white(device), self.sampler_for(device, None)
        wanted = [maps.get(channel) for channel in webgpuscene.MAP_CHANNELS]
        textures = tuple(found.texture if found is not None else white for found in wanted)
        samplers = tuple(found.sampler if found is not None else plain for found in wanted)
        if extension is None:
            extension = (self.white_array(device), plain)
        if layers is None:
            layers = self.no_layers(device)
        key = textures + samplers + extension + layers.textures + layers.samplers + (layers.cube, layers.volume)
        held = self._resources.get(key)
        if held is None:
            held = self._resources[key] = _Resources(textures, samplers, extension, layers)
        return held

    def no_layers(self, device: Device) -> _Layers:
        """The textures of a draw with no texture layers: one white texel of each kind."""
        if self._no_layers is None:
            white, plain = self.white(device), self.sampler_for(device, None)
            cube = device.create_texture(1, 1, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST,
                                         layers=6, cube=True)
            volume = device.create_texture(1, 1, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST, depth=1)
            for layer in range(6):
                cube.write(np.full((1, 1, 4), 255, dtype=np.uint8), layer=layer)
            volume.write(np.full((1, 1, 4), 255, dtype=np.uint8))
            self._no_layers = _Layers((white,) * MAX_LAYERS, (plain,) * MAX_LAYERS, cube, volume)
        return self._no_layers

    def layer_resources(self, device: Device, table: Any, static: _Static, arrays: Any, geometry: Any
                        ) -> tuple[webgpulayers.LayerPlan, _Layers]:
        """The layer fields and the textures of the chain ``table`` (:func:`~OpenGLContext.scenegraph.texturelayers.texture_layers`).

        Each 2D layer has the texture and sampler of its own place in the chain, the first cube map layer a
        cube and the first 3D layer a volume, each read with the sampler of the layer's place.  A layer whose
        texture has no pixels yet is left out.  What the textures were made from goes to ``static``, which is
        made again when it changes.
        """
        generator = getattr(geometry, 'texGen', None)
        if not self._layers_bound:
            table = None
        if table is None or not table.layers:
            return webgpulayers.plan_layers(None, (), generator=generator), self.no_layers(device)
        blank = self.no_layers(device)
        textures, samplers = list(blank.textures), list(blank.samplers)
        cube, volume = blank.cube, blank.volume
        present = []
        for index, layer in enumerate(table.layers[:MAX_LAYERS]):
            node = layer.texture
            made = False
            if layer.kind == KIND_2D:
                movie = isinstance(node, MovieTexture)
                picture = self.movie_of(device, node, static) if movie else self.picture_of(device, node)
                if picture is not None:
                    textures[index], state, _width = picture
                    samplers[index] = self.sampler_for(device, state)
                    if not movie:
                        static.pictures.append((node, getattr(node, 'image', None)))
                    made = True
                elif isinstance(node, x3dnodes.RenderedTexture):
                    target = self.generated_target(device, node, static)
                    textures[index] = target.texture
                    state = webgpuscene.sampler_state(node, target.size)
                    samplers[index] = self.sampler_for(device, self.depth_sampler(state) if target.depth_map else state)
                    made = True
            elif layer.kind == KIND_CUBE and cube is blank.cube and isinstance(node, x3dnodes.GeneratedCubeMapTexture):
                target = self.generated_target(device, node, static)
                cube = target.color
                samplers[index] = self.sampler_for(device, webgpuscene.sampler_state(node, (target.size, target.size)))
                made = True
            elif layer.kind == KIND_CUBE and cube is blank.cube:
                faces = node.faceImages() if hasattr(node, 'faceImages') else None
                if hasattr(node, 'faceImages'):
                    static.sources.append((node.faceImages, faces))
                if faces is not None:
                    state = webgpuscene.sampler_state(node, faces[0].shape[:2])
                    cube = self.cube_texture(device, node, faces, state.mips)
                    samplers[index] = self.sampler_for(device, state)
                    made = True
            elif layer.kind == KIND_3D and volume is blank.volume:
                data = node.volumeData() if hasattr(node, 'volumeData') else None
                if hasattr(node, 'volumeData'):
                    static.sources.append((node.volumeData, data))
                if data is not None:
                    depth, height, width = data.shape[:3]
                    state = webgpuscene.sampler_state(node, (width, height, depth))
                    volume = self.volume_texture(device, node, data)
                    samplers[index] = self.sampler_for(device, state._replace(mips=False))
                    made = True
            present.append(made)
        positions = arrays.attributes['POSITION'] if table.needs_box else None
        bounds = webgpulayers.bounds_of(positions) if positions is not None else ((0.0,) * 3, (1.0,) * 3)
        plan = webgpulayers.plan_layers(table, present, bounds, generator)
        return plan, _Layers(tuple(textures), tuple(samplers), cube, volume)

    def generated_schedule(self) -> Any:
        """The schedule of this pass's generated textures: which are due and where their wearers stand."""
        if self._schedule is None:
            from OpenGLContext.passes.generatedtextures import GeneratedSchedule  # noqa: PLC0415 the GL module reads GL's names

            self._schedule = GeneratedSchedule()
        return self._schedule

    def request_redraw(self) -> None:
        """Ask the context for another frame, in which a generated texture that was asked for the first time is drawn."""
        trigger = getattr(self.context, 'triggerRedraw', None)
        if trigger is not None:
            trigger(0)

    def generated_target(self, device: Device, node: Any, static: Optional[_Static]) -> Any:
        """The target ``node`` (a ``GeneratedCubeMapTexture`` or a ``RenderedTexture``) is drawn into, made when it is first asked for.

        A cube is a :class:`~OpenGLContext.passes.webgpugenerated.CubeTarget`, a picture a
        :class:`~OpenGLContext.passes.webgpugenerated.PictureTarget`.  It is made again when the node's size changes, and
        ``static`` is made again with it.  The shape wearing the node asks for it to be drawn
        (:meth:`generated_schedule`).
        """
        from OpenGLContext.windowsystem.devicewindow import DEPTH_FORMAT

        cube = isinstance(node, x3dnodes.GeneratedCubeMapTexture)
        size: Any = max(1, int(node.size)) if cube else (max(1, int(node.width)), max(1, int(node.height)))
        held = self._generated.get(node)
        if held is None or held.size != size:
            held = self._generated[node] = (webgpugenerated.CubeTarget(device, size, DEPTH_FORMAT) if cube
                                            else webgpugenerated.PictureTarget(device, size[0], size[1], DEPTH_FORMAT))
        if isinstance(held, webgpugenerated.PictureTarget):
            # The picture that is read is the depth's where the node says so; a shape is made again when the field is set.
            held.depth_map = bool(getattr(node, 'depthMap', False))
        if static is not None:
            static.generated.append(node)
            static.sources.append((functools.partial(self._generated.get, node), held))
        return held

    @staticmethod
    def depth_sampler(state: webgpuscene.SamplerState) -> webgpuscene.SamplerState:
        """``state`` for a depth picture: filtered between its texels, with no mip levels and its edge texels held, as GL's depth texture is."""
        return state._replace(mips=False, wrap_s='clamp', wrap_t='clamp')

    def cube_texture(self, device: Device, node: Any, faces: list[np.ndarray], mips: bool) -> Texture:
        """A cube map's six faces (top row first, in GL's order) as one cube on the device, with its mip levels where ``mips``."""
        rgba = [webgpuscene.rgba_of(face) for face in faces]
        key = (mips, tuple(hashlib.blake2b(face.tobytes(), digest_size=16).digest() for face in rgba))
        held = self._layer_textures.get(node)
        if held is not None and held[0] == key:
            return held[1]
        made = picture_texture(device, rgba, mips, layers=6, cube=True)
        self._layer_textures[node] = (key, made)
        return made

    def volume_texture(self, device: Device, node: Any, data: np.ndarray) -> Texture:
        """A ``(depth, height, width, channels)`` volume as a 3D texture on the device, with the one mip level it is read at."""
        rgba = np.stack([webgpuscene.rgba_of(each) for each in data])
        key = (False, hashlib.blake2b(rgba.tobytes(), digest_size=16).digest())
        held = self._layer_textures.get(node)
        if held is not None and held[0] == key:
            return held[1]
        depth, height, width = rgba.shape[:3]
        made = device.create_texture(width, height, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST, depth=depth)
        for index in range(depth):
            made.write(rgba[index], layer=index)
        self._layer_textures[node] = (key, made)
        return made

    def white_array(self, device: Device) -> Texture:
        """The one-layer array of one white texel an extension-less draw binds."""
        if self._white_array is None:
            self._white_array = device.create_texture(
                1, 1, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST, layers=1)
            self._white_array.write(np.full((1, 1, 4), 255, dtype=np.uint8))
        return self._white_array

    def extension_maps(self, device: Device, material: Any, static: _Static
                       ) -> tuple[dict[str, int], Optional[tuple[Texture, Sampler]]]:
        """The layers of a material's extension maps, and the array and sampler that hold them.

        The array has a layer for each map the material has among
        :data:`~OpenGLContext.passes.webgpumaterial.EXTENSION_CHANNELS`, all resampled to the largest, with
        every mip level; the sampler is the first map's, so the maps of one material share their filters and
        edge rules.  Both are None where the material has no such map.  A map whose node has no pixels is left out.
        """
        from OpenGLContext.passes import pbrpass  # noqa: PLC0415 kept with its use

        held = getattr(material, 'textures', None) or {}
        found: dict[str, tuple[Any, np.ndarray]] = {}
        for channel in webgpumaterial.EXTENSION_CHANNELS:
            node = held.get(channel)
            texels = webgpuscene.texture_texels(node) if node else None
            if texels is not None:
                found[channel] = (node, texels)
                static.pictures.append((node, getattr(node, 'image', None)))
        # The GL pass reads a retroreflection or multiscatter colour map through the sampler of a map it shares it with,
        # and so reads it only where the material has no map for that sampler.
        for guest, host in pbrpass.PBR_SHARED_CHANNELS.items():
            if guest in found and host in found:
                del found[guest]
        if not found:
            return {}, None
        layers = webgpumaterial.extension_layers(list(found))
        first = next(iter(found.values()))[0]
        pictures = webgpumaterial.extension_images({channel: texels for channel, (_, texels) in found.items()})
        key = tuple((channel, texels.shape, hashlib.blake2b(texels.tobytes(), digest_size=16).digest())
                    for channel, (_, texels) in found.items())
        held_array = self._extension_arrays.get(key)
        if held_array is None:
            made = picture_texture(device, pictures, True, layers=len(pictures))
            held_array = self._extension_arrays[key] = made
        state = webgpuscene.sampler_state(first, tuple(pictures[0].shape[1::-1]))
        return layers, (held_array, self.sampler_for(device, state))

    def stream_static(self, device: Device, shape: Any) -> Optional[_Static]:
        """The static of a shape's lines or points, or None where its geometry is neither.

        The lines and points of a ``PBRMesh`` are lit (:meth:`mesh_stream_static`); an X3D line set or point set is drawn in its own colours.
        """
        geometry = shape.geometry
        if isinstance(geometry, PBRMesh):
            return self.mesh_stream_static(device, shape)
        solid = webgpuscene.solid_colour(shape)
        if getattr(geometry, '_expand_line_vertices', None) is not None:
            made = webgpuscene.line_vertices(geometry, solid)
            kind = 'line'
            appearance = shape.drawnAppearance
            if made is not None and not drawproperties.line_style(
                    getattr(appearance, 'lineProperties', None)).plain:
                self.note('lines:wide', 'line width and style are not drawn on WebGPU; lines are one pixel')
        elif getattr(geometry, 'hasPointColours', None) is not None:
            made = webgpuscene.point_vertices(geometry, solid)
            kind = 'point'
        else:
            return None
        if made is None:
            return _Static(device, 'none')
        data, count = made
        static = _Static(device, kind)
        static.mesh = _Mesh(device, None, (data, count, None))
        if kind == 'line':
            factors = {'base_color': (1.0, 1.0, 1.0), 'emissive': (0.0, 0.0, 0.0),
                       'metallic': 0.0, 'roughness': 1.0}
            static.tail = webgpuscene.object_tail(factors, 1.0, False, False)
        else:
            static.tail = webgpuscene.point_tail(webgpuscene.point_size_of(geometry, getattr(shape.drawnAppearance, 'pointProperties', None)))
        self.with_modes(static, shape.drawnAppearance, shape)
        return static

    def mesh_stream_static(self, device: Device, shape: Any) -> Optional[_Static]:
        """The static of a ``PBRMesh``'s lines or points (glTF's primitive modes), None for a mesh that has none.

        They are shaded as the mesh's triangles are, with its material, its maps and the light that reaches them; glass is drawn
        opaque.  A point is a square of the size its ``PointProperties`` gives, or :data:`~OpenGLContext.scenegraph.drawproperties.MESH_POINT_SIZE`.
        """
        found = webgpuscene.mesh_stream_arrays(shape.geometry)
        if found is None:
            return None
        kind, arrays = found
        mesh = _Mesh(device, arrays, estimate=False)
        mesh.shaded_stream = True
        static = self.mesh_static(device, shape, mesh, arrays, back=False, transmission='off')
        static.kind = kind
        static.cull = 'none'
        static.group_key = None
        if kind == 'point':
            size = drawproperties.point_size(getattr(shape.drawnAppearance, 'pointProperties', None), drawproperties.MESH_POINT_SIZE)
            assert static.mapping is not None
            static.mapping = webgpuscene.with_point_size(static.mapping, size)
            static.square_tail = webgpuscene.point_tail(size)
        return static

    def text_draws(self, device: Device, view: ShapeView, shape: Any, model_view: np.ndarray, head: Optional[bytes] = None,
                   static: Optional[_Static] = None, path: Any = None, world: Optional[np.ndarray] = None) -> list[_Draw]:
        """A Text node's draws: one for each atlas page of the texture font's lines, the solid font's triangles as one lit mesh and the bitmap font's glyphs as one draw; none where it has no ink.

        ``head`` is the matrices of ``model_view`` as the frame's batch made them, which a screen-space text replaces with its own.
        The draws carry the state of the frame's LocalFog and ClipPlanes that reach ``path``, as a lit shape's do.  The fonts of the
        outline and polygon formats are not drawn by a core-profile GL pass either, and the font providers give a text of those formats
        the texture font here as they do there.
        """
        from OpenGLContext.passes import pbrpass
        from OpenGLContext.scenegraph import layout
        from OpenGLContext.scenegraph.text import pillowfont, pillowtext

        geometry = shape.geometry
        mode = _TextMode(self.context)
        cached = self.context.cache.getData(geometry)
        provider, font, lines = cached or geometry.compile(mode=mode)
        if not (provider and font and lines):
            return []
        style = geometry.effectiveFontStyle()
        width, height = self.context.windowsystem.drawableSize()
        if getattr(style, 'screen', False):
            model_view = layout.screen_modelview(model_view, view.projection, (width, height))
            head = None
        if provider.format == 'solid' and hasattr(font, 'placed_vertices'):
            return self.solid_text_draws(device, view, shape, font, lines, style, model_view, head, static, path, world, mode)
        if provider.format == 'bitmap' and hasattr(font, 'cell'):
            return self.bitmap_text_draws(device, view, font, lines, model_view)
        if not isinstance(font, pillowfont.PillowTextFont):
            self.note('font:%s' % provider.format,
                      'the %r font is not drawn on WebGPU' % provider.format)
            return []
        if self._pages is None:
            self._pages = webgputext.TextPages(device)
        pages = self._pages
        pages.begin(self._frames)
        em = pillowtext.em_pixels(
            pillowtext.pixels_per_unit(model_view, view.projection, height) * font.size)
        placed = []
        for line, x, y in font.layout(lines, style, mode=mode):
            found = pages.snippet(font.face, line.base, em)
            if found is not None:
                placed.append((found[0], found[1], x, y))
        if not placed:
            return []
        key = (font.size,) + tuple((where, x, y) for where, _box, x, y in placed)
        quads = self._layouts.get(key)
        if quads is None:
            quads = [(page, _Mesh(device, arrays)) for page, arrays in
                     webgputext.layout_quads(placed, font.size, pages.page_size).items()]
            self._layouts[key] = quads
            while len(self._layouts) > webgputext.KEPT_LAYOUTS:
                self._layouts.popitem(last=False)
        else:
            self._layouts.move_to_end(key)
        appearance = shape.appearance or None
        factors = pbrpass._material_factors(pbrpass.drawn_material(appearance, geometry))
        opacity = self.opacity(appearance)
        tail = webgpuscene.object_tail(factors, opacity, webgpuscene.MAP_BITS['baseColor'], False)
        features = 0
        if view.sources and path is not None and static is not None:
            tail, _planes, features = self.stated_tail(view, tail, static, shape, path, world)
        block = (webgpuscene.matrix_bytes(model_view) + webgpuscene.normal_matrix_bytes(model_view) if head is None else head) + tail
        assert len(block) == webgpuscene.OBJECT_BYTES
        depth = float((np.array((0.0, 0.0, 0.0, 1.0)) @ model_view)[2])
        plain = self.sampler_for(device, None)
        mapping = self.text_mapping(factors)
        draws = [_Draw(mesh, block,
                       self.resources_for(device, {'baseColor': _Map(pages.texture(page), plain)}),
                       'none', 'ccw', True, depth, mapping=mapping)
                 for page, mesh in quads]
        for each in draws:
            each.may_cast = False
            each.features = features
        return draws

    @staticmethod
    def text_mapping(factors: dict) -> bytes:
        """The ``Mapping`` block of text drawn with the material of ``factors``, whose flags say how a document's Material is lit."""
        return webgpuscene.mapping_bytes(texturemapping.IDENTITY, extension=webgpumaterial.pack_extension(factors))

    def solid_text_draws(self, device: Device, view: ShapeView, shape: Any, font: Any, lines: Any, style: Any, model_view: np.ndarray, head: Optional[bytes],
                         static: Optional[_Static], path: Any, world: Optional[np.ndarray], mode: Any) -> list[_Draw]:
        """The solid font's text as one lit mesh of its glyphs' triangles, drawn with the shape's material, back faces culled as the GL pass culls them."""
        from OpenGLContext.passes import pbrpass

        geometry = shape.geometry
        key = ('solid', font, font.prepare(lines), tuple((line.base, x, y) for line, x, y in font.layout(lines, style, mode=mode)))
        found = self._layouts.get(key)
        if found is None:
            arrays = webgputext.solid_arrays(font.placed_vertices(lines, style, mode=mode))
            found = self._layouts[key] = [] if arrays is None else [(0, _Mesh(device, arrays))]
            while len(self._layouts) > webgputext.KEPT_LAYOUTS:
                self._layouts.popitem(last=False)
        else:
            self._layouts.move_to_end(key)
        if not found:
            return []
        appearance = shape.appearance or None
        factors = pbrpass._material_factors(pbrpass.drawn_material(appearance, geometry))
        tail = webgpuscene.object_tail(factors, self.opacity(appearance), 0, False)
        features = 0
        if view.sources and path is not None and static is not None:
            tail, _planes, features = self.stated_tail(view, tail, static, shape, path, world)
        block = (webgpuscene.matrix_bytes(model_view) + webgpuscene.normal_matrix_bytes(model_view) if head is None else head) + tail
        assert len(block) == webgpuscene.OBJECT_BYTES
        mirrored = bool(np.linalg.det(np.asarray(model_view, dtype=np.float64)[:3, :3]) < 0.0)
        draw = _Draw(found[0][1], block, self.resources_for(device, {}), 'back', webgpuscene.turned_front_face('ccw', mirrored != view.flip_winding),
                     True, float((np.array((0.0, 0.0, 0.0, 1.0)) @ model_view)[2]), mapping=self.text_mapping(factors))
        draw.may_cast = False
        draw.features = features
        return [draw]

    def bitmap_text_draws(self, device: Device, view: ShapeView, font: Any, lines: Any, model_view: np.ndarray) -> list[_Draw]:
        """The bitmap font's text as white glyph quads at the pixel the node's origin projects to, drawn with no depth test (the GL renderer's own layout)."""
        if self._bitmap_text is None:
            self._bitmap_text = webgputext.BitmapText(device)
        width, height = view.size
        anchor = webgputext.anchor_of(model_view, view.projection, width, height)
        if anchor is None:
            return []
        depth = float((np.array((0.0, 0.0, 0.0, 1.0)) @ model_view)[2])
        drawn = self._bitmap_text.draw(self._frames, font, '\n'.join(line.base for line in lines), anchor, (width, height), depth)
        return [] if drawn is None else [self.node_draw(drawn, False)]

    @staticmethod
    def opacity(appearance: Any) -> float:
        """1 minus the appearance's material's ``transparency``; opaque where it has none."""
        material = getattr(appearance, 'material', None) if appearance is not None else None
        if material is None or not hasattr(material, 'transparency'):
            return 1.0
        return float(min(max(1.0 - float(material.transparency), 0.0), 1.0))

    def white(self, device: Device) -> Texture:
        """The 1x1 white texture an untextured draw binds."""
        if self._white is None:
            self._white = device.create_texture(
                1, 1, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
            self._white.write(np.full((1, 1, 4), 255, dtype=np.uint8))
        return self._white

    def picture_of(self, device: Device, node: Any) -> Optional[tuple[Texture, webgpuscene.SamplerState, int]]:
        """The device texture of ``node``'s picture, how it is sampled and the picture's width; None where the node has no pixels.

        The pixels are read when the node's picture is first drawn, when its ``image`` is set, and when its
        sampling comes to want mips or to want none.
        """
        cache = self.context.cache
        held = cache.getData(node, _PICTURE_KEY)
        if held is not None and held.device is device:
            state = webgpuscene.sampler_state(node, held.size)
            if state.mips == held.mips:
                return held.texture, state, held.size[0]
        ready = webgpuprepare.take_picture(node)
        texels = webgpuscene.texture_texels(node) if ready is None else ready.texels
        if texels is None:
            return None
        size = (texels.shape[1], texels.shape[0])
        state = webgpuscene.sampler_state(node, size)
        texture = self.texture_for(device, node, texels, state.mips, None if ready is None else ready.digest, None if ready is None else ready.alpha)
        cache.holder(node, _Picture(device, size, state.mips, texture), _PICTURE_KEY).depend(node, 'image')
        webgpuprepare.read(node)
        return texture, state, size[0]

    def movie_of(self, device: Device, node: Any, static: _Static) -> Optional[tuple[Texture, webgpuscene.SamplerState, int]]:
        """:meth:`picture_of` for a ``MovieTexture``.

        ``static`` asks for the texture again each frame it is drawn, which is when a new frame is written into it, and is
        made again when the texture is another one.
        """
        read = functools.partial(self.movie_texture, device, node)
        texture = read()
        static.sources.append((read, texture))
        if texture is None:
            return None
        width = self._movies[node][1][0]
        return texture, webgpuscene.sampler_state(node, self._movies[node][1]), width

    def movie_texture(self, device: Device, node: Any) -> Optional[Texture]:
        """The device texture holding ``node``'s movie at this moment; None where no frame of it is drawn."""
        frame = node.hostFrame(self.context)
        if frame is None:
            return None
        serial, pixels = frame
        size = (pixels.shape[1], pixels.shape[0])
        mips = webgpuscene.sampler_state(node, size).mips
        levels = max(size).bit_length() if mips else 1
        held = self._movies.get(node)
        if held is None or held[0] is not device or held[1] != size or held[3] != levels:
            texture = picture_texture(device, [pixels], mips)
        else:
            texture = held[4]
            if held[2] != serial:
                webgpunodes.write_pictures(device, texture, [pixels], levels)
        self._movies[node] = (device, size, serial, levels, texture)
        return texture

    def texture_for(self, device: Device, node: Any, texels: np.ndarray, mips: bool = True,
                    digest: Optional[bytes] = None, counted: Optional[webgpurays.AlphaCounts] = None) -> Texture:
        """``node``'s texture on the device, made again when its texels change.

        With ``mips`` the texture has every mip level (:func:`picture_texture`).  The texels are known
        by their shape and a digest, so the pass holds no copy of the picture; ``digest`` is
        :func:`~OpenGLContext.passes.webgpuprepare.digest_of` the texels where it has been worked out, and ``counted`` their alpha where that was.
        """
        key = (texels.shape, digest or webgpuprepare.digest_of(texels))
        held = self._textures.get(node)
        if held is not None and held[1] == mips and held[0] == key:
            return held[2]
        made = self.upload_texture(device, texels, mips, counted)
        self._textures[node] = (key, mips, made)
        return made

    @staticmethod
    def upload_texture(device: Device, texels: np.ndarray, mips: bool, counted: Optional[webgpurays.AlphaCounts] = None) -> Texture:
        """A device texture of ``texels``, with its mip levels where ``mips``."""
        return picture_texture(device, [texels], mips, counted=counted)

    def sampler_for(self, device: Device, state: Optional[webgpuscene.SamplerState]) -> Sampler:
        """The sampler of ``state`` (see :func:`~OpenGLContext.passes.webgpuscene.sampler_state`); repeating and linear for None."""
        if state is None:
            state = webgpuscene.sampler_state(None)
        if state not in self._samplers:
            self._samplers[state] = device.create_sampler(
                filter=state.filter, wrap=state.wrap_s, wrap_t=state.wrap_t, min_filter=state.min_filter,
                mipmap=state.mipmap, mip_levels=None if state.mips else 1)
        return self._samplers[state]

    # -- drawing ------------------------------------------------------------
    def pipeline(self, device: Device, system: Any, draw: _Draw, state: PassState) -> Pipeline:
        """The pipeline that draws ``draw`` in a pass of ``state``, made the first time one like it is asked for."""
        # The parts of the lit surface the draw's material has no use for are left out of its fragment stage.
        omitted = webgpumaterial.omissions(draw.mapping) if draw.mapping is not None and not draw.wire and (draw.kind == 'mesh' or draw.lit_stream) else 0
        # The vertex buffers of a PBRMesh's lines and points are laid out as a mesh's, whichever pass draws them.
        shaded = getattr(draw.mesh, 'shaded_stream', False)
        key = (draw.kind, draw.blended, draw.cull, draw.front_face, state.hdr and draw.kind != 'shadow', draw.extras,
               draw.instanced, draw.weighted, draw.pick, draw.wire, draw.stream, state.scattering, draw.skin is not None,
               shaded,
               draw.clipped and draw.kind == 'shadow', draw.features, draw.waved and draw.kind == 'shadow', state.gbuffering, state.moving,
               state.traced, state.weighing, state.over_prepass and draw.prepassed and (1 + state.past_mask), state.sighting, draw.tabled,
               (state.depth_only or state.moving) and draw.discards, state.depth_only, state.writing_normals, state.primed * draw.prepassed, state.lit_gbuffer,
               state.weathered, state.selecting and draw.prepassed, omitted, state.mapped, state.back_facing,
               draw.modes)
        if key not in self._pipelines:
            from OpenGLContext.windowsystem.devicewindow import COLOR_FORMAT, DEPTH_FORMAT

            topology = PrimitiveTopology.TRIANGLE_LIST
            lit = False
            depth = DepthState(write=not draw.blended, compare=CompareFunction.LESS)
            groups: tuple[Any, ...] = (FRAME_GROUP, PLAIN_GROUP)
            color: Optional[TextureFormat] = HDR_FORMAT if state.hdr else COLOR_FORMAT
            depth_format = DEPTH_FORMAT
            if draw.kind == 'background':
                entries: tuple[str, Optional[str]] = ('background_vertex', 'background_fragment')
                layouts: tuple[VertexLayout, ...] = (webgpuscene.BACKGROUND_LAYOUT,)
                depth = DepthState(write=False, compare=CompareFunction.ALWAYS)
            elif draw.kind == 'face':
                entries = ('face_vertex', 'face_fragment')
                layouts = (webgpuscene.FACE_LAYOUT,)
                groups = (FRAME_GROUP, OBJECT_GROUP)
                depth = DepthState(write=False, compare=CompareFunction.ALWAYS)
            elif draw.kind == 'panorama':
                entries = ('panorama_vertex', 'panorama_fragment')
                layouts = (webgpuscene.SKYBOX_LAYOUT,)
                groups = (FRAME_GROUP, OBJECT_GROUP)
                depth = DepthState(write=False, compare=CompareFunction.ALWAYS)
            elif draw.kind == 'line' and not draw.lit_stream:
                entries = ('line_vertex', 'line_fragment')
                layouts = (webgpuscene.VERTEX_LAYOUT if shaded else webgpuscene.BACKGROUND_LAYOUT,)
                topology = PrimitiveTopology.LINE_LIST
                # The fragment stage reads the table of states, which every pipeline that has it declares whether or not its draws carry a state.
                groups = (FRAME_GROUP, CLIPPED_PLAIN_GROUP)
            elif draw.kind == 'point' and not draw.lit_stream:
                entries = ('point_vertex', 'line_fragment')
                layouts = (webgpuscene.SPRITE_VERTEX_LAYOUT if shaded else webgpuscene.POINT_LAYOUT,)
                groups = (FRAME_GROUP, CLIPPED_PLAIN_GROUP)
            elif draw.kind == 'shadow':
                entries = ('shadow_instanced_vertex' if draw.instanced else 'shadow_vertex', None)
                layouts = (webgpuscene.VERTEX_LAYOUT,)
                depth = SHADOW_DEPTH_BIAS
                color, depth_format = None, SHADOW_FORMAT
                if draw.instanced:
                    groups = (FRAME_GROUP, SHADOW_INSTANCED_GROUP)
                if draw.skin is not None:
                    entries = ('shadow_skinned_instanced_vertex' if draw.instanced else 'shadow_skinned_vertex', None)
                    layouts = (webgpuscene.VERTEX_LAYOUT, webgpuskin.SKIN_LAYOUT)
                    groups = (FRAME_GROUP, SKINNED_SHADOW_INSTANCED_GROUP if draw.instanced else SKINNED_PLAIN_GROUP)
                if draw.waved and draw.stream is None:
                    entries = ('shadow_waved_vertex', None)
                    groups = (FRAME_GROUP, WAVED_PLAIN_GROUP)
                if draw.clipped and draw.stream is None:
                    # The planes of ClipPlanes discard fragments of a depth pass of its own, since a vertex stage has no clip distances.
                    entries = ('shadow_skinned_clipped_vertex' if draw.skin is not None else 'shadow_clipped_vertex',
                               'shadow_clipped_fragment')
                    groups = (FRAME_GROUP, SKINNED_CLIPPED_PLAIN_GROUP if draw.skin is not None else CLIPPED_PLAIN_GROUP)
                if draw.stream == 'line':
                    layouts = (webgpuscene.VERTEX_LAYOUT if shaded else webgpuscene.BACKGROUND_LAYOUT,)
                    topology = PrimitiveTopology.LINE_LIST
                elif draw.stream == 'point':
                    entries = ('shadow_point_vertex', None)
                    layouts = (webgpuscene.SPRITE_VERTEX_LAYOUT if shaded else webgpuscene.POINT_LAYOUT,)
                if draw.stream is not None:
                    # A depth bias is the offset of polygons: GL's polygon offset does not reach a line or a point.
                    depth = DepthState(write=True, compare=CompareFunction.LESS)
            else:
                lit = True
                stem = 'vertex_instanced' if draw.instanced else 'vertex_main'
                entries = (stem + '_mapped' if draw.extras and draw.instanced
                           else 'vertex_mapped' if draw.extras else stem,
                           'fragment_instanced' if draw.instanced else 'fragment_main')
                layouts = ((webgpuscene.VERTEX_LAYOUT, webgpuscene.EXTRAS_LAYOUT) if draw.extras
                           else (webgpuscene.VERTEX_LAYOUT,))
                groups = (FRAME_GROUP, TABLED_OBJECT_GROUP if draw.tabled else INSTANCED_OBJECT_GROUP if draw.instanced else OBJECT_GROUP,
                          SHADOW_GROUP, ENVIRONMENT_GROUP)
                if draw.skin is not None:
                    entries = ('vertex_skinned_instanced' if draw.instanced else 'vertex_skinned', entries[1])
                    layouts = (webgpuscene.VERTEX_LAYOUT, webgpuscene.EXTRAS_LAYOUT, webgpuskin.SKIN_LAYOUT)
                    groups = (FRAME_GROUP, SKINNED_TABLED_OBJECT_GROUP if draw.tabled else SKINNED_INSTANCED_OBJECT_GROUP if draw.instanced
                              else SKINNED_OBJECT_GROUP, SHADOW_GROUP, ENVIRONMENT_GROUP)
                if draw.wire is not None:
                    # Edges or corners of the triangles, fetched from the mesh's storage.
                    entries = ('vertex_wire_%ss' % draw.wire if draw.skin is None else 'vertex_wire_skinned_%ss' % draw.wire, 'fragment_main')
                    layouts = ()
                    groups = (FRAME_GROUP, WIRE_GROUP if draw.skin is None else SKINNED_WIRE_GROUP, SHADOW_GROUP, ENVIRONMENT_GROUP)
                    topology = PrimitiveTopology.LINE_LIST if draw.wire == 'line' else PrimitiveTopology.POINT_LIST
                if draw.kind == 'line':
                    topology = PrimitiveTopology.LINE_LIST
                elif draw.kind == 'point':
                    entries = ('vertex_sprite_mapped' if draw.extras else 'vertex_sprite', 'fragment_main')
                    layouts = ((webgpuscene.SPRITE_VERTEX_LAYOUT, webgpuscene.SPRITE_EXTRAS_LAYOUT) if draw.extras
                               else (webgpuscene.SPRITE_VERTEX_LAYOUT,))
                if state.traced:
                    groups = (*groups, webgpurayshadows.GROUP)
                if draw.tabled:
                    groups = (*groups, webgpumaptable.TABLE_GROUP)

            blend = BlendState.alpha_over() if draw.blended else None
            extra: tuple[TextureFormat, ...] = ()
            if state.scattering:
                # The light the scattering draws take in, and their distance, into the 32-bit buffer.
                entries = (entries[0], 'fragment_instanced_scatter' if draw.instanced else 'fragment_scatter')
                blend, color, depth_format = None, webgpuscatter.COLOR_FORMAT, webgpuscatter.DEPTH_FORMAT
            constants: dict[str, float] = (
                {'FEATURES': float(draw.features | (omitted if lit else 0))} if lit or (draw.kind in ('line', 'point') and not draw.pick) else {})
            if lit and state.weathered:
                constants['WEATHER'] = 1.0
            if lit and not state.mapped:
                constants['SHADOW_MAPS'] = 0.0
            if draw.lit_stream:
                constants['STREAM'] = 1.0
            if state.over_prepass and draw.prepassed:
                # At the depth the prepass left, reading the shadows traced for it where there are any.
                depth = DepthState(write=not state.lit_gbuffer, compare=CompareFunction.LESS_EQUAL)
            if state.masking and draw.prepassed:
                constants['SHADOW_MASK'] = 1.0
                if state.selecting:
                    constants['SELECTION'] = 1.0
                if state.past_mask:
                    constants['PAST_MASK'] = 1.0
            if state.gbuffering:
                # The surface into the G-buffer's targets, at the depth the colour passes left it.
                entries = (entries[0], webgpugbuffer.INSTANCED_ENTRY if draw.instanced else webgpugbuffer.ENTRY)
                blend, color, extra = None, webgpugbuffer.FORMATS[0], webgpugbuffer.FORMATS[1:]
                depth = webgpugbuffer.DEPTH
                constants.update(webgpugbuffer.TRACED_CONSTANTS if state.weighing else webgpugbuffer.CONSTANTS)
            if state.lit_gbuffer and lit:
                # The surface into the frame's colour and the G-buffer's targets at once, at the depth the prepass left.
                entries = (entries[0], webgpugbuffer.LIT_INSTANCED_ENTRY if draw.instanced else webgpugbuffer.LIT_ENTRY)
                extra = webgpugbuffer.FORMATS
                if state.weighing:
                    constants.update(webgpugbuffer.LIT_TRACED_CONSTANTS)
            if state.moving:
                # How far the surface moved since the frame before, in the motion texture, against the depth the colour passes left.
                entries = webgpumotion.entries(draw.instanced, draw.skin is not None, draw.extras, draw.wire, draw.discards)
                blend, color, extra = None, webgpumotion.FORMAT, ()
                depth = webgpumotion.DEPTH
                groups = (MOTION_FRAME_GROUP, *groups[1:])
                constants.update(webgpumotion.CONSTANTS)
            if draw.pick:
                # Ids into the pick target, the nearest surface kept by depth.
                entries = ('vertex_skinned_pick' if draw.skin is not None
                           else 'vertex_pick_mapped' if draw.extras else 'vertex_pick', 'fragment_pick')
                if draw.kind in ('line', 'point'):
                    entries = ('pick_%s_vertex' % draw.kind, 'fragment_pick_stream')
                    groups = (FRAME_GROUP, PLAIN_GROUP)
                blend, color, depth_format = None, webgpupick.ID_FORMAT, webgpupick.Z_FORMAT
                extra = (webgpupick.DEPTH_FORMAT,)
                depth = DepthState(write=True, compare=CompareFunction.LESS)
            if draw.weighted:
                # Into the two targets of order-independent transparency, tested against the opaque depth.
                entries = (entries[0], 'fragment_instanced_weighted' if draw.instanced else 'fragment_weighted')
                blend, color, extra = webgpuoit.ACCUMULATE_BLEND, webgpuoit.ACCUMULATED_FORMAT, (webgpuoit.WEIGHT_FORMAT,)
                depth = DepthState(write=False, compare=CompareFunction.LESS_EQUAL)
            fixed = PipelineState(
                topology=topology, cull=CullMode.NONE if draw.wire else CullMode(draw.cull), front_face=FrontFace(draw.front_face),
                depth=depth, blend=blend)
            if state.sighting:
                # Depth tested against what the frame drew, and nothing written: what passes is what shows.
                entries, color, extra, constants = (entries[0], None), None, (), {}
                fixed = PipelineState(
                    topology=topology, cull=fixed.cull, front_face=fixed.front_face,
                    depth=DepthState(write=False, compare=CompareFunction.LESS_EQUAL))
            if state.depth_only and lit:
                # The depth of what a later pass shows over it, the nearest kept: the vertex stage alone, or for a draw that may discard
                # the fragment stage with no colour to write.  A prepass the shadow pass wants normals from writes them as its colour.
                color, extra = webgpurayshadows.NORMAL_FORMAT if state.writing_normals else None, ()
                if draw.discards:
                    if state.writing_normals:
                        fragment = webgpurayshadows.CUTOUT_INSTANCED_NORMAL_ENTRY if draw.instanced else webgpurayshadows.CUTOUT_NORMAL_ENTRY
                    else:
                        fragment = webgpugbuffer.CUTOUT_INSTANCED_ENTRY if draw.instanced else webgpugbuffer.CUTOUT_ENTRY
                    entries = (entries[0], fragment)
                    constants.update(webgpugbuffer.CONSTANTS)
                else:
                    entries, constants = (entries[0], webgpurayshadows.NORMAL_ENTRY if state.writing_normals else None), {}
                fixed = PipelineState(
                    topology=topology, cull=fixed.cull, front_face=fixed.front_face,
                    depth=DepthState(write=True, compare=CompareFunction.LESS))
            elif state.primed and draw.prepassed and lit:
                fixed = PipelineState(
                    topology=topology, cull=fixed.cull, front_face=fixed.front_face,
                    depth=DepthState(write=state.primed == 1, compare=CompareFunction.LESS_EQUAL),
                    blend=fixed.blend)
            if state.back_facing and lit:
                # The eye-space point of the nearest back face, front faces culled, into the glass's back faces (webgpuglass.BackFaces).
                entries, constants = (entries[0], 'fragment_back_face'), {}
                color, extra, depth_format = webgpuscatter.COLOR_FORMAT, (), webgpuscatter.DEPTH_FORMAT
                fixed = PipelineState(
                    topology=topology, cull=CullMode.FRONT, front_face=fixed.front_face,
                    depth=DepthState(write=True, compare=CompareFunction.LESS))
            if draw.modes is not None and not (
                    draw.kind in ('shadow', 'background', 'face', 'panorama') or draw.pick or draw.weighted or state.gbuffering
                    or state.moving or state.depth_only or state.sighting or state.scattering or state.back_facing):
                fixed = _moded_state(fixed, *draw.modes)
            self._pipelines[key] = device.create_pipeline(pipelines.description(
                fixed, program=self.lit_program(device, entries[0], entries[1], draw.tabled, traced=state.traced),
                vertex_layouts=layouts, bind_groups=tuple(lit_groups(group, self._layers_bound) for group in groups), color_format=color, depth_format=depth_format,
                extra_color_formats=extra, constants=constants))
        return self._pipelines[key]

    def group_for(self, device: Device, pipeline: Pipeline, index: int,
                  key: tuple, entries: Callable[[], list[Any]]) -> BindGroup:
        """The bind group of ``key``: the one made for an earlier draw of this frame or a recent one where there is one.

        ``entries`` makes the bindings, and is called only where the group is made.
        """
        group = self._groups.get(key)
        if group is None:
            group = self._groups[key] = device.create_bind_group(pipeline, index, entries())
        self._asked[key] = self._frames
        return group

    def let_go_groups(self) -> None:
        """Forget the bind groups nothing has asked for in :data:`GROUP_FRAMES` frames, so a texture that has been replaced is not held by one."""
        self._groups.let_go(self._asked, self._frames - GROUP_FRAMES)

    @staticmethod
    def lamp_threshold(context: Any) -> float:
        """The emissive channel from which a shape gives lamps (``emissiveLights``), 0 where the option is off."""
        return glowlights.lamp_threshold(context)

    def emissive_lights(self, context: Any, shapes: ViewShapes, budget: int = 0) -> Optional[webgpuemitters.Emitters]:
        """The lights of the shapes that glow (``emissiveLights``): those the static store holds, from its columns, and the frame's other opaque meshes, among them the shapes drawn as instances.

        A long shape is lit by several lights along it.  With a ``budget`` of shadow maps it is split only as far as leaves every light a
        map; where even whole shapes are more than the maps, the splitting is as with no budget.
        """
        threshold = self.lamp_threshold(context)
        if threshold <= 0.0:
            return None
        def made(max_parts: int) -> Optional[webgpuemitters.Emitters]:
            stored = self._store.emitters(threshold, shapes.stored, (self._scene_walk.generation, shapes.view.hidden), max_parts)
            return webgpuemitters.joined(stored, _glowing(shapes.draws, threshold, max_parts), _glowing_instances(shapes.crowd_draws, threshold, max_parts))

        found = made(webgpuemitters.MAX_PARTS)
        if found is not None:
            max_parts = found.split_within(budget, webgpuemitters.MAX_PARTS)
            if max_parts < webgpuemitters.MAX_PARTS:
                return made(max_parts)
        return found

    def upload_lights(self, device: Device, stack: list['_Planned']) -> None:
        """Write the lights and tile lists of ``stack``'s views, and tell each view's frame block where they are."""
        if self._light_store is None:
            self._light_store = webgpulightstore.LightStore(device)
            self._groups.clear()
        store = self._light_store
        serial = store.serial
        places = store.write([plan.view_lights for plan in stack])
        if store.serial != serial:
            self._groups.clear()
        for plan, place in zip(stack, places, strict=True):
            plan.frame_block = webgpuscene.with_light_info(plan.frame_block, *place, seed=self._frames - self._sample_origin, select_from=plan.view_lights.select_from)
        first = stack[0]
        lit = first.view_lights
        shape = lit.on_device.area if lit.on_device is not None else None
        if shape is None and lit.tiles is not None:
            shape = (0.0, 0.0, float(lit.tiles.grid[0] * webgpulights.TILE), float(lit.tiles.grid[1] * webgpulights.TILE))
        self._view_lights = None if shape is None else (lit.rows, np.asarray(first.clip_projection, dtype=np.float64), shape)

    def bin_lights(self, device: Device, frame: Frame, planned: '_Planned') -> None:
        """Record the passes that make the tile lists of the views whose lights are binned on the device (:mod:`~OpenGLContext.passes.webgpulightbin`).

        A view that draws a prepass is binned after it, with its depth (:meth:`bin_lights_behind`).
        """
        stack = planned.stack or [planned]
        deferred = stack[0] if self.prepasses(device, stack) else None
        self._bin_views(device, frame, [plan for plan in planned.generated_plans + stack if plan is not deferred])

    def bin_lights_behind(self, device: Device, frame: Frame, plan: '_Planned', depth: Texture) -> None:
        """Record the passes that make the tile lists of ``plan``, a view whose opaque ``depth`` its prepass has drawn: a light wholly behind a
        tile's farthest surface is left out of the tile's list."""
        self._bin_views(device, frame, [plan], depth)

    def _bin_views(self, device: Device, frame: Frame, plans: list['_Planned'], depth: Optional[Texture] = None) -> None:
        views = []
        for plan in plans:
            tiles = plan.view_lights.on_device
            if tiles is None:
                continue
            first, base = (int(word) for word in np.frombuffer(plan.frame_block, dtype=np.uint32, count=2, offset=webgpuscene.LIGHT_INFO_OFFSET))
            if base != webgpuscene.NO_TILES:
                views.append((tiles, first, plan.view_lights.count, base))
        if views:
            assert self._light_store is not None
            if self._light_bin is None:
                self._light_bin = webgpulightbin.LightBin(device)
            self._light_bin.run(frame, views, self._light_store.lights, self._light_store.tiles, depth)

    def upload(self, device: Device, planned: _Planned) -> None:
        """Write the frame's blocks: every draw's object block, the frame blocks and the shadow block.

        The object blocks of the colour pass and of every shadow map go into one
        buffer, a block to each ``uniform_alignment`` step, in a single write;
        each draw is given the offset of its own block.
        """
        if self._skin is not None:
            self._skin.flush()
        if self._map_table is not None:
            self._map_table.sync()
        align = device.uniform_alignment
        stride = -(-webgpuscene.OBJECT_BYTES // align) * align
        stack = planned.generated_plans + (planned.stack or [planned])
        lists = [[d for d in each if not d.instanced and d.kind not in ('node', 'shadow_set')]
                 for each in (*(drawn for plan in stack for drawn in (plan.draws, plan.pick_draws, plan.motion_draws)), *planned.layer_draws)]
        # A shadow map's single casters are one draw whose object blocks are made, a stride apart, as the map is planned.
        sets = [d for each in planned.layer_draws for d in each if isinstance(d, _CasterRun)]
        total = sum(len(each) for each in lists) + sum(len(d) for d in sets)
        needed = stride * total
        if total:
            if self._objects is None or self._objects.size < needed:
                capacity = max(needed, 2 * (self._objects.size if self._objects else 0))
                self._objects = device.create_buffer(BufferUsage.UNIFORM, size=capacity)
                self._groups.clear()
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
            self._objects.write(bytes(blocks))
        self.upload_mappings(device, [d for plan in stack for d in plan.draws + plan.pick_draws + plan.motion_draws])
        self.upload_states(device)
        self._instances = self.upload_instances(
            device, self._instances, [d for plan in stack for d in plan.draws], webgpuscene.OBJECT_BYTES,
            BufferUsage.STORAGE)
        self.upload_parts(device, [d for plan in stack for d in plan.draws if d.parts is not None])
        self._caster_views = self.upload_instances(
            device, self._caster_views, [d for each in planned.layer_draws for d in each], webgpuscene.CASTER_BYTES,
            BufferUsage.STORAGE)
        self.upload_lights(device, stack)
        frames = [plan.frame_block for plan in stack] + planned.layer_blocks
        for slot, plan in enumerate(stack):
            plan.frame_slot = slot
        self._frame_stride = -(-webgpuscene.FRAME_BYTES // align) * align
        wanted = self._frame_stride * len(frames)
        if self._frame_buffer is None or self._frame_buffer.size < wanted:
            self._frame_buffer = device.create_buffer(BufferUsage.UNIFORM, size=max(wanted, 2 * (
                self._frame_buffer.size if self._frame_buffer else 0)))
            self._groups.clear()
        packed = bytearray(wanted)
        for index, block in enumerate(frames):
            packed[index * self._frame_stride:index * self._frame_stride + len(block)] = block
        self._frame_buffer.write(bytes(packed))
        # Each part reads the shadow maps through its own camera, which a block of its own holds; a part that reads none has the last.
        self._shadow_stride = -(-webgpushadow.SHADOWS_BYTES // align) * align
        blocks_wanted = self._shadow_stride * (len(stack) + 1)
        if self._shadow_buffer is None or self._shadow_buffer.size < blocks_wanted:
            self._shadow_buffer = device.create_buffer(BufferUsage.UNIFORM, size=blocks_wanted)
            self._groups.clear()
        blocks_packed = bytearray(blocks_wanted)
        for slot, plan in enumerate(stack):
            plan.shadow_slot = slot
            blocks_packed[slot * self._shadow_stride:slot * self._shadow_stride + len(plan.shadow_block)] = plan.shadow_block
        self._shadow_off_slot = len(stack)
        self._shadow_buffer.write(bytes(blocks_packed))
        # The lit pipelines of a frame with no shadow map are made without the maps' lookups.
        self._mapped = any(webgpushadow.holds_maps(plan.shadow_block) for plan in stack)

    def upload_states(self, device: Device) -> None:
        """Write the frame's table of states: the draws that have a LocalFog, planes or a baked light index it.

        The buffer holds the empty state at least, which a draw with none reads, and is written only for a frame that has more.
        """
        data = self._states.data()
        if self._state_buffer is None or self._state_buffer.size < len(data):
            held = 0 if self._state_buffer is None else self._state_buffer.size
            self._state_buffer = device.create_buffer(BufferUsage.STORAGE, size=max(len(data), 2 * held))
            self._groups.clear()
        if len(self._states) > 1:
            self._state_buffer.write(data)
        mirrors = self._mirror_states.data()
        if self._mirror_buffer is None or self._mirror_buffer.size < len(mirrors):
            held = 0 if self._mirror_buffer is None else self._mirror_buffer.size
            self._mirror_buffer = device.create_buffer(BufferUsage.STORAGE, size=max(len(mirrors), 2 * held))
            self._groups.clear()
        if len(self._mirror_states) > 1:
            self._mirror_buffer.write(mirrors)
        zones = self._zone_states.data()
        if self._zone_buffer is None or self._zone_buffer.size < len(zones):
            held = 0 if self._zone_buffer is None else self._zone_buffer.size
            self._zone_buffer = device.create_buffer(BufferUsage.STORAGE, size=max(len(zones), 2 * held))
            self._groups.clear()
        if len(self._zone_states) > 1:
            self._zone_buffer.write(zones)

    def upload_instances(self, device: Device, held: Optional[Buffer], draws: list[_Draw], record: int,
                         usage: BufferUsage) -> Optional[Buffer]:
        """Write the records of ``draws``' instances into one table, ``record`` bytes each, and give each draw its first.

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
            self._groups.clear()
        held.write(data)
        return held

    def upload_parts(self, device: Device, runs: list[_Draw]) -> None:
        """Write the indirect records of the multi-draws ``runs``, each in order and last first, once their instances are placed."""
        if not runs:
            return
        parts = [draw.parts for draw in runs]
        found = [each for each in parts if each is not None]
        assert len(found) == len(parts), 'a multi-draw has its records'
        data, offsets = webgpuscene.indirect_records(found, [draw.first_instance for draw in runs])
        for draw, records, offset in zip(runs, found, offsets, strict=True):
            draw.parts_at, draw.parts_back_at = offset, offset + webgpuscene.RECORD_BYTES * len(records)
        if self._indirect is None or self._indirect.size < len(data):
            self._indirect = device.create_buffer(BufferUsage.INDIRECT, size=max(len(data), 2 * (
                self._indirect.size if self._indirect else 0)))
        self._indirect.write(data)

    def upload_mappings(self, device: Device, draws: list[_Draw]) -> None:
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
        if self._mappings is None or self._mappings.size < needed:
            capacity = max(needed, 2 * (self._mappings.size if self._mappings else 0), 4 * stride)
            self._mappings = device.create_buffer(BufferUsage.UNIFORM, size=capacity)
            self._groups.clear()
        packed = bytearray(needed)
        for block, at in offsets.items():
            packed[at:at + len(block)] = block
        self._mappings.write(bytes(packed))

    def shadow_maps(self, device: Device, plan: Optional[webgpushadow.ShadowPlan]) -> Texture:
        """The depth array the frame's shadow maps are drawn into, or a one-texel one where it has none.

        An array holds the layers of the largest frame at its resolution, so a light that leaves the view and comes back does not make it
        again and every map with it.
        """
        usage = TextureUsage.RENDER | TextureUsage.SAMPLED
        if self.keeps_targets:
            usage |= TextureUsage.COPY_SRC
        if plan is None or not plan.layers:
            if self._no_maps is None:
                self._no_maps = device.create_texture(1, 1, SHADOW_FORMAT, usage, layers=1)
                self._groups.clear()
            return self._no_maps
        held = self._maps
        if held is None or held.width != plan.resolution or held.layers < len(plan.layers):
            self._maps = device.create_texture(
                plan.resolution, plan.resolution, SHADOW_FORMAT, usage, layers=len(plan.layers))
            self._groups.clear()
        assert self._maps is not None
        return self._maps

    def shadow_cubes(self, device: Device, plan: Optional[webgpushadow.ShadowPlan]) -> Texture:
        """The depth array of cubes the point lights' faces are drawn into, or a one-cube one where there are none; kept as :meth:`shadow_maps` keeps its array."""
        usage = TextureUsage.RENDER | TextureUsage.SAMPLED
        if plan is None or not plan.faces:
            if self._no_cubes is None:
                self._no_cubes = device.create_texture(
                    1, 1, SHADOW_FORMAT, usage, layers=webgpushadow.CUBE_FACES, cube=True)
                self._groups.clear()
            return self._no_cubes
        held = self._cubes
        if held is None or held.width != plan.cube_resolution or held.layers < len(plan.faces):
            self._cubes = device.create_texture(
                plan.cube_resolution, plan.cube_resolution, SHADOW_FORMAT, usage, layers=len(plan.faces), cube=True)
            self._groups.clear()
        assert self._cubes is not None
        return self._cubes

    def depth_array(self, device: Device, held: Optional[Texture], resolution: int, layers: int, cube: bool = False) -> Texture:
        """``held`` where it has ``layers`` layers of ``resolution``, else a new depth array that has."""
        if held is not None and held.width == resolution and held.layers >= layers:
            return held
        self._groups.clear()
        return device.create_texture(resolution, resolution, SHADOW_FORMAT, TextureUsage.RENDER | TextureUsage.SAMPLED, layers=layers, cube=cube)

    def bloom_chain(self, device: Device, width: int, height: int, with_scene: bool = True) -> _Bloom:
        """The bloom targets for a frame of this size, made again when it changes or when a scene target is wanted that it has none of."""
        held = self._bloom
        if held is None or held.size != (width, height) or (with_scene and held.scene is None):
            self._bloom = _Bloom(device, width, height, with_scene)
            self._groups.clear()
        assert self._bloom is not None
        return self._bloom

    def post_pipeline(self, device: Device, name: str, entry: str, target: TextureFormat) -> Pipeline:
        key = ('post', name)
        if key not in self._pipelines:
            self._pipelines[key] = device.create_pipeline(pipelines.description(
                PipelineState(), program=slang.module_program(device, 'bloom', vertex='screen_vertex', fragment=entry),
                bind_groups=(POST_UNIFORM_GROUP, POST_IMAGE_GROUP), color_format=target))
        return self._pipelines[key]

    @property
    def keeps_targets(self) -> bool:
        """Whether the targets the frame is drawn into are copy sources, which :meth:`debug_targets` reads them through: ``OPENGLCONTEXT_DEBUG_TARGETS``."""
        return renderoptions.env_flag_once('OPENGLCONTEXT_DEBUG_TARGETS', False)

    def debug_targets(self) -> dict[str, Texture]:
        """The intermediate targets the last frame left, by the names of :data:`~OpenGLContext.passes.webgpudebug.TARGETS`.

        A target is present where its pass ran in the last frame.  ``scene`` and ``scene-depth`` need ``OPENGLCONTEXT_DEBUG_TARGETS=1`` and
        a frame drawn into the temporal scene target (``temporalAA`` on), where the textures are made copy sources.
        """
        found: dict[str, Texture] = {}

        def add(prefix: str, textures: dict[str, Texture]) -> None:
            found.update({prefix + name: texture for name, texture in textures.items()})

        device = self._device
        if self._drawn_into is not None and self.keeps_targets and self._drawn_into[2]:
            found['scene'], found['scene-depth'] = self._drawn_into[0], self._drawn_into[1]
        if self._maps is not None and self.keeps_targets:
            found['shadow-maps'] = self._maps
        if self._shadow_mask is not None:
            add('shadow-', self._shadow_mask.debug_textures())
        if self._sampled_shadows is not None:
            add('sampled-shadows.', self._sampled_shadows.debug_textures())
        if self._gbuffer is not None:
            add('gbuffer.', self._gbuffer.debug_textures())
        if self._motion is not None:
            found['motion'] = self._motion.texture
        if device is not None and webgpureflections.has_pair(device):
            add('hiz.', webgpureflections.hiz_of(device).debug_textures())
        for prefix, held in (('reflections.', self._reflections), ('occlusion.', self._occlusion), ('screen-apply.', self._screen_apply),
                             ('gi.', self._bounce), ('ray-gi.', self._traced_bounce), ('fog.', self._fog)):
            if held is not None:
                add(prefix, held.debug_textures())
        if self._oit is not None:
            found.update({'oit.accumulated': self._oit.accumulated, 'oit.weights': self._oit.weights})
        if self._temporal is not None:
            add('temporal.', {name: texture for name, texture in self._temporal.debug_textures().items() if name == 'history'})
        if self._bloom is not None and self._bloom.glow is not None:
            found['bloom.glow'] = self._bloom.glow
        if self._device is not None and self.context.windowsystem.color is not None:
            found['output'] = self.context.windowsystem.color
        return found

    def debug_view_lights(self) -> Optional[tuple[np.ndarray, np.ndarray, tuple[float, float, float, float]]]:
        """The light rows, the projection and the rectangle of the last frame's first view, or None where it had no tiled lights."""
        return self._view_lights

    @property
    def gbuffer_textures(self) -> Optional[webgpugbuffer.GBufferTextures]:
        """The G-buffer the last frame wrote, or None where it wrote none."""
        return self._gbuffer

    @property
    def traced_past_mask(self) -> bool:
        """Whether the frame has more lights with a ray of their own than the shadow mask holds, whose rays the surfaces trace themselves."""
        return bin(self._ray_mask).count('1') > webgpurayshadows.MASKED_LIGHTS

    @property
    def mask_reads_normals(self) -> bool:
        """Whether the frame has more lights with a ray of their own than the shadow mask traces from the depth, so that its prepass writes the
        surfaces' vertex normals for the rest."""
        return bin(self._ray_mask).count('1') > self._depth_lights

    def prepasses(self, device: Device, stack: list[_Planned]) -> bool:
        """Whether the frame of the parts ``stack`` draws its opaque surfaces' depth first, so that each pixel is lit once and writes the G-buffer as it is:
        a frame of one part whose shadows are traced, for them to be traced once for each surface before the colour passes, or one whose screen-space options
        want the G-buffer where the definition's ``depthPrepass`` is on."""
        if not (len(stack) == 1 and stack[0].part is None and any(each.kind == 'mesh' for each in stack[0].gbuffer_draws)
                and webgpugbuffer.lit_unsupported_reason(device) is None):
            return False
        return self._traced or (stack[0].screen_space and renderoptions.flag(self.context, 'depthPrepass', renderoptions.env_flag('OPENGLCONTEXT_DEPTH_PREPASS', True)))

    def encode_prepass(self, device: Device, frame: Frame, plan: _Planned, depth: Texture, maps: Texture, cubes: Texture) -> Optional[Texture]:
        """Record the depth of the opaque lit surfaces of ``plan`` into ``depth``, and the shadows traced for them; the shadow mask, which a frame with no
        traced shadows has none of.

        The colour pass tests ``LESS_EQUAL`` against this depth, and writes the G-buffer as it shades (:meth:`encode_lit_gbuffer`).
        """
        # A DepthMode says what its shape writes and tests, which a prepass would not.
        meshes = [each for each in plan.gbuffer_draws if each.kind == 'mesh' and each.modes is None]
        normals = None
        if self._traced:
            if self._shadow_mask is None:
                self._shadow_mask = webgpurayshadows.ShadowMask(device)
            normals = self._shadow_mask.normals_for((depth.width, depth.height)) if self.mask_reads_normals else None
        state = self.pass_state(depth_only=True, writing_normals=normals is not None)
        with begin_pass(frame, normals, depth, clear=None if normals is None else (0.0, 0.0, 0.0, 0.0)) as encoder:
            self.encode(device, encoder, meshes, plan.frame_slot, self.pass_reads(plan, maps, cubes), state)
        for each in meshes:
            each.prepassed = True
        self.bin_lights_behind(device, frame, plan, depth)
        self._sampled_prepass = None
        if not self._traced:
            return None
        assert self._light_store is not None
        assert self._rays is not None
        assert self._shadow_mask is not None
        mask = self._shadow_mask.run(frame, depth, plan.clip_projection, plan.frame_block, self._rays, self._light_store.lights, normals)
        sampled = bool(plan.view_lights.rows[:, 22].any())
        if sampled or plan.view_lights.selects:
            if self._sampled_shadows is None:
                self._sampled_shadows = webgpurayshadows.SampledShadows(device)
            self._sampled_prepass = self._sampled_shadows.run(
                frame, depth, plan.clip_projection, plan.frame_block, self._rays, self._light_store.lights, self._light_store.tiles, sampled,
                self._select_share, len(plan.view_lights.rows))
        return mask

    def encode_lit_gbuffer(self, device: Device, frame: Frame, plan: _Planned, target: Texture, depth: Texture, draws: list[_Draw],
                           reads: PassReads, rect: Optional[tuple[int, int, int, int]], state: PassState, backwards: bool) -> None:
        """Draw the opaque lit surfaces ``draws`` into ``target`` and the G-buffer at once, at the depth the prepass left, in the ``state`` of the colour pass they are part of.

        The G-buffer's attachments start the pass cleared: a pixel no opaque lit draw owns keeps surface class 0.  The depth is read-only:
        the prepass left the depth the pass tests against, and a draw that may write depth is shaded for fragments behind the surface that
        shows, where one that may not shades each visible pixel once.

        At a ``litShadingRate`` other than 1x1 the surfaces that discard nothing are shaded once for each block of pixels.  A fragment
        that is discarded takes every pixel of its block with it, and the prepass left depth pixel by pixel, so the others are shaded at
        every pixel.
        """
        gbuffer = self.gbuffer_for(device, (depth.width, depth.height))
        gbuffer.written += 1
        state = state._replace(lit_gbuffer=True, weighing=plan.traced_reflections)
        with begin_pass(frame, target, depth, clear=None, keep_depth=True, extra_colors=gbuffer.attachments, rect=rect,
                        depth_read_only=True,
                        extra_clears=[(0.0, 0.0, 0.0, 0.0)] * len(gbuffer.attachments)) as encoder:
            rate = self._quality.shading_rate(self.context)
            if rate != (1, 1) and device.coarse_shading:
                encoder.set_shading_rate(*rate)
                self.encode(device, encoder, [each for each in draws if not each.discards], plan.frame_slot, reads, state,
                            backwards=backwards)
                encoder.set_shading_rate(1, 1)
                draws = [each for each in draws if each.discards]
            elif rate != (1, 1):
                self.note('shading-rate', 'litShadingRate is not applied: the device has no fragment shading rate')
            self.encode(device, encoder, draws, plan.frame_slot, reads, state, backwards=backwards)

    def gbuffer_for(self, device: Device, size: tuple[int, int]) -> webgpugbuffer.GBufferTextures:
        """The G-buffer's textures for a view ``size`` pixels, made again where it changed."""
        if self._gbuffer is None or self._gbuffer.size != size:
            self._gbuffer = webgpugbuffer.GBufferTextures(device, size)
        return self._gbuffer

    def encode_gbuffer(self, device: Device, frame: Frame, plan: _Planned, depth: Texture, maps: Texture, cubes: Texture,
                       prepassed: bool = False) -> webgpugbuffer.GBufferTextures:
        """The G-buffer pass: the opaque lit draws of ``plan`` drawn again into the G-buffer's targets, against ``depth`` as the colour passes left it.

        The textures are those of ``depth``'s size, made again where it changed. A pixel no draw writes stays zero, which is surface class 0.
        Where the frame was ``prepassed`` its meshes are there already, and the layer nodes' surfaces are added to them.
        """
        gbuffer = self.gbuffer_for(device, (depth.width, depth.height))
        gbuffer.written += 1
        # Testing EQUAL, every surface at the depth the colour passes left writes: in reverse order the last is the one
        # they drew first, which is the one they show.
        draws = [each for each in plan.gbuffer_draws if each.kind == 'node'] if prepassed else plan.gbuffer_draws[::-1]
        if prepassed and not draws:
            return gbuffer
        state = self.pass_state(gbuffering=True, weighing=plan.traced_reflections)
        with begin_pass(frame, gbuffer.diffuse_colour, depth, clear=None if prepassed else (0.0, 0.0, 0.0, 0.0),
                        extra_colors=gbuffer.attachments[1:], depth_read_only=True) as encoder:
            self.encode(device, encoder, draws, plan.frame_slot, self.pass_reads(plan, maps, cubes), state, backwards=not prepassed)
        return gbuffer

    def encode_motion(self, device: Device, frame: Frame, plan: _Planned, depth: Texture, maps: Texture, cubes: Texture) -> Optional[Texture]:
        """The motion pass: the draws of ``plan`` that moved on their own, drawn against ``depth`` as the colour passes left it.

        The texture is that of ``depth``'s size and holds, where a draw wrote it, how far the surface moved since the frame before. None where
        nothing moved.
        """
        if not plan.motion_draws:
            return None
        size = (depth.width, depth.height)
        if self._motion is None or self._motion.size != size:
            self._motion = webgpumotion.MotionTexture(device, size)
        buffers = self.motion_buffers(device)
        buffers.write_table(plan.motion_table)
        spans = []
        for draw in plan.motion_draws:
            if draw.source is not None:
                draw.first_instance = draw.source.first_instance
                draw.parts_at, draw.parts_back_at = draw.source.parts_at, draw.source.parts_back_at
                spans.append((draw.first_instance, draw.before))
        buffers.write_instances(spans)
        if any(draw.skin is not None for draw in plan.motion_draws):
            buffers.prepare(frame, self._skin)
        with begin_pass(frame, self._motion.texture, depth, clear=(0.0, 0.0, 0.0, 0.0), depth_read_only=True) as encoder:
            self.encode(device, encoder, plan.motion_draws, plan.frame_slot, self.pass_reads(None, maps, cubes), self.pass_state(moving=True))
        return self._motion.texture

    def motion_buffers(self, device: Device) -> webgpumotion.MotionBuffers:
        """The buffers the motion pass reads, made on first use."""
        if self._motion_buffers is None:
            self._motion_buffers = webgpumotion.MotionBuffers(device)
        return self._motion_buffers

    def encode_screen_space(self, context: Any, device: Device, frame: Frame, plan: _Planned, lit: Texture, depth: Texture,
                            gbuffer: webgpugbuffer.GBufferTextures) -> Optional[Texture]:
        """The corrections of the screen-space options that are on, recorded over the lit colour ``lit``; the corrected colour, or None where none is on.

        The projection is the one the frame was drawn with, the jitter of a frame resolved over time included. A correction reads the G-buffer
        and the depth the colour passes left.
        """
        number = self._screen_frames
        self._screen_frames += 1
        occlusion, reflections, bounce = plan.screen_space_options
        if self._frame_history is None:
            self._frame_history = webgpuframehistory.WebGPUFrameHistory(device)
        corrected: Optional[Texture] = None
        probe_specular: Optional[Texture] = None
        probe_diffuse: Optional[Texture] = None
        fused = reflections and occlusion and webgpuscreenapply.FUSE
        reflected: Optional[Texture] = None
        reflected_block = b''
        bounced: Optional[Texture] = None
        max_roughness = float(renderoptions.option_number(context, 'ssrMaxRoughness')) if reflections else 0.0
        if reflections:
            if self._reflections is None:
                self._reflections = webgpureflections.WebGPUReflections(device, self._frame_history)
            reflected_by: Optional[webgpurayreflections.TracedFrame] = None
            if plan.traced_reflections:
                # The hits are lit by the cache the bounce light wrote a frame before, which this frame's is written after them.
                held = self._traced_bounce.held_cache() if bounce and plan.traced_gi and self._traced_bounce is not None else None
                reflected_by = self.traced_frame(device, plan)._replace(cache=held)
            reflection_arguments: dict[str, Any] = dict(
                number=number, traced_frame=reflected_by, share=self._quality.number(context, 'rayTracedReflectionShare', 1),
                unjittered=plan.projection)
            if fused:
                reflected, reflected_block = self._reflections.trace(
                    frame, lit, depth, gbuffer, plan.clip_projection, plan.model_view, max_roughness, **reflection_arguments)
            else:
                corrected, probe_specular = self._reflections.apply(
                    frame, lit, depth, gbuffer, plan.clip_projection, plan.model_view, max_roughness, **reflection_arguments)
        elif self._reflections is not None:
            self._reflections.release()
            self._reflections = None
        if bounce and plan.traced_gi:
            if self._traced_bounce is None:
                self._traced_bounce = webgpuraygi.WebGPURayGI(device, self._frame_history)
            self.scene_rays(device)
            source = corrected if corrected is not None else lit
            bounced = self._traced_bounce.trace(
                frame, source, depth, gbuffer, plan.clip_projection, plan.model_view,
                plan.projection, self.traced_frame(device, plan), not self.rays_settling(),
                int(renderoptions.option_number(context, 'rayTracedGIRays')),
                float(renderoptions.option_number(context, 'rayTracedGIRange')),
                float(renderoptions.option_number(context, 'rayTracedGIIntensity')), number,
                cell=float(renderoptions.option_number(context, 'rayTracedGICell')),
                lamps=self.lamp_threshold(context), reference=int(renderoptions.option_number(context, 'rayTracedGIReference')),
                far=float(renderoptions.option_number(context, 'rayTracedGIFar')))
            if not fused:
                corrected, probe_diffuse, probe_specular = self._traced_bounce.correct(
                    frame, source, depth, gbuffer, plan.clip_projection, bounced, number, ambient_specular=probe_specular)
        elif self._traced_bounce is not None:
            self._traced_bounce.release()
            self._traced_bounce = None
        if bounce and not plan.traced_gi:
            if self._bounce is None:
                self._bounce = webgpugi.WebGPUGI(device, self._frame_history)
            source = corrected if corrected is not None else lit
            # The clip projection is jittered under temporalAA, so what says the view is as it was is the one without.
            seen = np.asarray(plan.projection).tobytes() + np.asarray(plan.model_view).tobytes() + plan.view_lights.rows.tobytes()
            bounced = self._bounce.trace(frame, source, depth, gbuffer, plan.clip_projection, plan.model_view, webgpugi.DEFAULT_RADIUS, number, seen=seen)
            if not fused:
                corrected, probe_diffuse, probe_specular = self._bounce.correct(
                    frame, source, depth, gbuffer, plan.clip_projection, bounced, webgpugi.DEFAULT_RADIUS, number, ambient_specular=probe_specular)
        elif self._bounce is not None:
            self._bounce.release()
            self._bounce = None
        if occlusion:
            if self._occlusion is None:
                self._occlusion = webgpuambientocclusion.WebGPUAmbientOcclusion(device)
            radius = float(renderoptions.option_number(context, 'ambientOcclusionRadius'))
            traced = (webgpurayocclusion.TracedOcclusion(self.scene_rays(device), plan.model_view, plan.projection)
                      if plan.traced_occlusion else None)
            share = self._quality.number(context, 'rayTracedOcclusionShare', 1)
            found: Optional[Texture] = None
            if fused:
                assert reflected is not None
                found = self._occlusion.search(frame, depth, gbuffer, plan.clip_projection, radius, number, traced, share)
                fused = webgpuscreenapply.can_fuse(reflected, found, *(() if bounced is None else (bounced,)))
                if not fused:
                    assert self._reflections is not None
                    corrected, probe_specular = self._reflections.correct(frame, lit, depth, gbuffer, reflected, reflected_block)
                    held_by = self._traced_bounce if plan.traced_gi else self._bounce
                    if bounced is not None and held_by is not None:
                        corrected, probe_diffuse, probe_specular = held_by.correct(
                            frame, corrected, depth, gbuffer, plan.clip_projection, bounced, number=number, ambient_specular=probe_specular)
            if fused:
                assert found is not None and reflected is not None
                if self._screen_apply is None:
                    self._screen_apply = webgpuscreenapply.WebGPUScreenApply(device)
                corrected = self._screen_apply.apply(frame, lit, depth, gbuffer, plan.clip_projection, max_roughness,
                                                     plan.traced_reflections, 1.0, reflected, found, bounced, plan.traced_gi)
            elif found is not None:
                corrected = self._occlusion.correct(frame, corrected if corrected is not None else lit, depth, gbuffer, plan.clip_projection,
                                                    found, radius, 1.0, number, ambient_specular=probe_specular, ambient_diffuse=probe_diffuse)
            else:
                corrected = self._occlusion.apply(frame, corrected if corrected is not None else lit, depth, gbuffer, plan.clip_projection,
                                                  radius, 1.0, number, ambient_specular=probe_specular, ambient_diffuse=probe_diffuse,
                                                  traced=traced, share=share)
        elif self._occlusion is not None:
            self._occlusion.release()
            self._occlusion = None
        if not fused and self._screen_apply is not None:
            self._screen_apply.release()
            self._screen_apply = None
        return corrected

    def encode_fog(self, device: Device, frame: Frame, plan: _Planned, lit: Texture, depth: Texture, maps: Texture, cubes: Texture) -> Texture:
        """The volumetric fog of the frame recorded over the lit colour ``lit``: the colour with the medium's light and transmittance applied.

        A light's visibility in the grid is traced where the frame traces its shadows and read from the shadow maps where it does not.
        """
        assert plan.fog is not None
        if self._fog is None:
            self._fog = webgpufog.WebGPUFog(device)
        rays = self.scene_rays(device) if self._traced else None
        _irradiance, prefilter, _table, sampler = self.environment_probe(device, self._lit_by)
        source = (webgpufog.FogSource(rays=rays, settling=self.rays_settling(), environment=(prefilter, sampler)) if rays is not None
                  else webgpufog.FogSource(shadows=(plan.shadow_block, maps, cubes), environment=(prefilter, sampler)))
        return self._fog.apply(frame, lit, depth, plan.fog, source)

    def encode_water(self, device: Device, frame: Frame, plan: _Planned, target: Texture, depth: Texture, mask: Optional[Texture] = None,
                     surface: Optional[Texture] = None, options: webgpuwater.WaterOptions = webgpuwater.DEFAULT_OPTIONS) -> None:
        """Record the water of ``plan`` over ``target``, the lit opaque colour of the frame, when it has some; ``mask`` is the frame's shadow mask.

        ``surface`` is the G-buffer's surface attachment of a frame with screen-space passes, which the sheet marks surface class 0 where it covers the bed,
        and ``options`` what the definition asks of the reflection rays (:func:`~OpenGLContext.passes.webgpuwater.options_of`).
        """
        if not plan.water_draws:
            if self._water is not None:
                self._water.reset()
            return
        if self._water is None:
            self._water = webgpuwater.TracedWater(device)
        self._water.run(frame, target, depth, [webgpuwater.sheet_of(each) for each in plan.water_draws], self.traced_frame(device, plan),
                        plan.model_view, plan.clip_projection, mask, surface, options)

    def release_screen_space(self, keep_gbuffer: bool = False) -> None:
        """Give back what the screen-space options hold: the passes' targets, the frame before and, unless ``keep_gbuffer``, the G-buffer, which a frame with the options off does not use."""
        if not keep_gbuffer:
            self._gbuffer = None
        self._glass_gbuffer = None
        for name in ('_occlusion', '_reflections', '_glass_reflections', '_screen_apply', '_bounce', '_traced_bounce', '_frame_history'):
            held = getattr(self, name)
            setattr(self, name, None)
            if held is not None:
                held.release()

    def remember_frame(self, frame: Frame, plan: _Planned, shown: Optional[Texture], unfogged: Optional[Texture] = None) -> None:
        """Keep the finished colour of the frame, ``shown`` being the HDR image before the bloom composite, for the passes of the next that read it.

        A frame with a medium keeps ``unfogged``, the lit colour the medium was applied to, in the place of ``shown``: what the reflections and the bounce
        light read from the frame before is then fogged once, by the distance of the pixel they are drawn at.  It is the frame as it was drawn, at the
        render size and with the jitter of the temporal resolve, which its camera has.
        """
        if self._water is not None and plan.water_draws and shown is not None:
            self._water.remember(frame, shown, np.asarray(plan.model_view, dtype=np.float64) @ np.asarray(plan.projection, dtype=np.float64))
        if self._frame_history is not None and (plan.screen_space_options[1] or plan.screen_space_options[2]) and shown is not None:
            if plan.traced_gi and self.rays_settling():
                # A frame drawn while the ray scene is built was shadowed by part of it, and the rays of the next gather its colour.
                self._frame_history.reset()
                return
            kept, projection = (shown, plan.projection) if unfogged is None else (unfogged, plan.clip_projection)
            self._frame_history.remember(frame, kept, np.asarray(plan.model_view, dtype=np.float64) @ np.asarray(projection, dtype=np.float64))

    def encode_bloom(self, device: Device, frame: Frame, chain: _Bloom, color: Texture,
                     planned: _Planned, source: Optional[Texture] = None, bright: Optional[Texture] = None) -> None:
        """The bright pass, the blur and the composite of the HDR scene into ``color``, as bloom.py does them.

        The scene's pixels above the threshold are blurred at half size and added back,
        scaled, before the frame's tone curve and encoding.  ``source`` is the HDR image, the chain's own scene
        target where it is None.  A frame with no glow (``planned.glow`` False) is composited alone, which tone-maps it.
        ``bright`` is the target of the bright pass where the temporal resolve has written it, which is then not drawn.
        """
        from OpenGLContext.passes.bloom import BloomPass

        image = source if source is not None else chain.scene
        assert image is not None, 'the composite reads an HDR image'
        iterations, passes = bloomkernel.blur_plan(chain.half, BloomPass.BLUR_ITERATIONS)
        steps = passes if planned.glow else 0
        align = device.uniform_alignment
        stride = -(-POST_BYTES // align) * align
        full, half = texel_bounds((image.width, image.height)), texel_bounds(chain.half)
        settings = (BloomPass.THRESHOLD, BloomPass.STRENGTH if planned.glow else 0.0, float(planned.tone), 1.0 if planned.linear else 0.0)
        blur_rows = bloomkernel.taps(iterations)
        taps = np.zeros((bloomkernel.MAX_ROWS, 4), dtype=np.float32)
        taps[:len(blur_rows), :2] = blur_rows
        blocks = []
        if planned.glow:
            blocks.append(post_block((settings[0], 0, 0, 0), (0, 0, 0, 0), full))
            for index in range(steps):
                direction = (1.0 / chain.half[0], 0.0) if index % 2 == 0 else (0.0, 1.0 / chain.half[1])
                blocks.append(post_block(settings, (*direction, len(blur_rows), 0), half, taps))
        blocks.append(post_block(settings, (0, 0, 0, 0), half))
        composite_block = len(blocks) - 1
        packed = bytearray(stride * len(blocks))
        for index, block in enumerate(blocks):
            packed[index * stride:index * stride + POST_BYTES] = block.tobytes()
        post = self._post_buffer
        if post is None or post.size < len(packed):
            post = self._post_buffer = device.create_buffer(BufferUsage.UNIFORM, size=len(packed))
            self._groups.clear()
        post.write(bytes(packed))
        if 'post' not in self._samplers:
            self._samplers['post'] = device.create_sampler(filter='linear', wrap='clamp')
        sampler = self._samplers['post']

        def draw(pipeline: Pipeline, target: Texture, image: Texture, glow: Texture,
                 block: int) -> None:
            with frame.render_pass(target, None, clear=(0.0, 0.0, 0.0, 1.0)) as encoder:
                encoder.set_pipeline(pipeline)
                encoder.set_bind_group(0, self.group_for(
                    device, pipeline, 0, ('post-settings', pipeline),
                    lambda: [BufferBinding(0, post, size=POST_BYTES)]),
                    offsets=(block * stride,))
                encoder.set_bind_group(1, self.group_for(
                    device, pipeline, 1, ('post-images', pipeline, image, glow),
                    lambda: [TextureBinding(0, image), SamplerBinding(1, sampler),
                             TextureBinding(2, glow)]))
                encoder.draw(3)

        composite = self.post_pipeline(device, 'composite', 'composite_fragment', color_format_of(color))
        glow = chain.bright
        if planned.glow:
            if bright is not chain.bright:
                draw(self.post_pipeline(device, 'bright', 'bright_fragment', HDR_FORMAT), chain.bright, image, image, 0)
            blur = self.post_pipeline(device, 'blur', 'blur_fragment', HDR_FORMAT)
            first = 1 if chain.bright is chain.ping[0] else 0
            for index in range(steps):
                written = chain.ping[(first + index) % 2]
                draw(blur, written, glow, glow, 1 + index)
                glow = written
        draw(composite, color, image, glow, composite_block)
        chain.glow = glow if planned.glow else None

    def pass_reads(self, plan: Optional['_Planned'], maps: Texture, cubes: Texture) -> PassReads:
        """What a pass that draws ``plan`` reads: the shadow maps with the block of its lights' shadows (the block of no shadows where ``plan`` is None or has none), the probe the frame is lit by and the mirror atlas."""
        slot = plan.shadow_slot if plan is not None and plan.reads_shadows else self._shadow_off_slot
        return PassReads(maps, cubes, slot, probe=self._lit_by, atlas=None if self._atlas is None else self._atlas.color)

    def pass_state(self, **named: Any) -> PassState:
        """The state of a pass of the frame being drawn: what the frame is, and what ``named`` says of the pass."""
        frame = {'hdr': self._hdr, 'traced': self._traced, 'mapped': self._mapped, 'weathered': self._weathered}
        return PassState(**{**frame, **named})

    def encode(self, device: Device, encoder: RenderPassEncoder, draws: list[_Draw],
               frame_index: int, reads: PassReads, state: PassState, backwards: bool = False) -> None:
        """Record ``draws`` into ``encoder``, a pass of ``state`` that reads ``reads``: frame block ``frame_index``, each draw's own object block.

        ``backwards`` makes the parts of each multi-draw in the reverse of their order, as ``draws`` are given
        reversed, so that the surfaces at one depth are met in reverse.
        """
        if not draws:
            return
        system = self.context.windowsystem
        frames, shadows = self._frame_buffer, self._shadow_buffer
        assert frames is not None and shadows is not None
        if 'shadow' not in self._samplers:
            self._samplers['shadow'] = device.create_sampler(filter='linear', wrap='clamp', compare='less-equal')
        current: Optional[Pipeline] = None
        bound: Optional[_Mesh] = None    # the mesh the pass's vertex and index buffers hold
        verbs = PassDraws(encoder)
        common: dict[tuple, list[tuple[int, BindGroup, tuple[int, ...]]]] = {}
        # The runs of the static store are rows in the same way (``RenderPassEncoder.draw_run_rows``): a row of ``runs`` names its plan by its
        # place in ``run_table``, and the groups it reads by theirs in ``run_lists``.
        runs: list[int] = []
        run_table: list[RunPlan] = []
        run_slots: dict[RunPlan, int] = {}
        run_lists: list[list[tuple[int, BindGroup, tuple[int, ...]]]] = []
        run_listed: dict[tuple, int] = {}
        # Draws of meshes that have a plan are recorded together as rows (see ``RenderPassEncoder.draw_mesh_rows``), each with the groups its
        # pipeline reads: ``lists`` are those, ``listed`` where each is, ``table`` the plans the rows name and ``slots`` where each is.
        rows: list[int] = []
        table: list[MeshPlan] = []
        slots: dict[MeshPlan, int] = {}
        lists: list[list[tuple[int, BindGroup, tuple[int, ...]]]] = []
        listed: dict[tuple, int] = {}

        def record_runs() -> None:
            if runs:
                assert self._indirect is not None
                encoder.draw_run_rows(run_lists, run_table, np.array(runs, dtype=np.int64).reshape(-1, RUN_ROW_WIDTH), self._indirect)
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
        palette = None if self._skin is None else self._skin.buffer
        for draw in draws:
            if draw.run_key is not None and not state.sighting:
                # A run of the static store: its plan is made once, and each frame adds one record to the call that makes them.
                if rows:
                    record_meshes()
                    current = bound = None
                plan = self._groups.plans.get((draw.run_key, state, draw.prepassed, None if draw.skin is None else palette))
                if plan is None:
                    plan = self.run_plan(device, system, draw, state)
                assert isinstance(plan, RunPlan)
                plan.used = self._frames
                # A tabled run reads the table's group as well as the shared ones.
                reads_key = ('runs', self.draw_kind(draw, state), draw.blended, draw.pick, draw.tabled)
                at = run_listed.get(reads_key)
                if at is None:
                    shared = common.get(reads_key)
                    if shared is None:
                        shared = common[reads_key] = self.shared_groups(device, plan.pipeline, draw, frames, shadows, reads, frame_index, state)
                    at = run_listed[reads_key] = len(run_lists)
                    run_lists.append(shared)
                slot = run_slots.get(plan)
                if slot is None:
                    slot = run_slots[plan] = len(run_table)
                    run_table.append(plan)
                assert draw.parts is not None
                runs.extend((slot, at, draw.mapping_offset, draw.parts_back_at if backwards else draw.parts_at, len(draw.parts)))
                continue
            if runs:
                record_runs()
                current = bound = None
            if draw.kind == 'shadow_set':
                assert isinstance(draw, _CasterRun)
                record_meshes()
                self.encode_caster_run(device, system, encoder, draw, state, meshing, frames, shadows, reads, frame_index)
                current = bound = None
                continue
            if meshing and draw.token is not None and draw.wire is None and draw.parts is None and draw.stream is None \
                    and (draw.resources is not None if draw.kind == 'mesh' else draw.kind == 'shadow' and draw.resources is None):
                made = self.mesh_plan(device, system, draw, state, palette)
                if made is not None:
                    found = common.get(made.shared_key)
                    if found is None:
                        found = common[made.shared_key] = self.shared_groups(device, made.pipeline, draw, frames, shadows, reads, frame_index, state)
                    at = listed.get(made.shared_key)
                    if at is None:
                        at = listed[made.shared_key] = len(lists)
                        lists.append(found)
                    made.used = self._frames
                    mesh = draw.mesh
                    slot = slots.get(made)
                    if slot is None:
                        slot = slots[made] = len(table)
                        table.append(made)
                    if made.mapped:
                        if draw.instanced:
                            rows.extend((slot, at, 1, draw.mapping_offset, 0, mesh.index_count, draw.instances, mesh.first_index, mesh.base_vertex,
                                         draw.first_instance))
                        else:
                            rows.extend((slot, at, 2, draw.offset, draw.mapping_offset, mesh.index_count, draw.instances, mesh.first_index,
                                         mesh.base_vertex, draw.first_instance))
                    elif draw.instanced:
                        rows.extend((slot, at, 0, 0, 0, mesh.index_count, draw.instances, mesh.first_index, mesh.base_vertex, draw.first_instance))
                    else:
                        rows.extend((slot, at, 1, draw.offset, 0, mesh.index_count, draw.instances, mesh.first_index, mesh.base_vertex,
                                     draw.first_instance))
                    continue
            if rows:
                record_meshes()
                current = bound = None
            if draw.kind == 'node':
                self.record_node(draw.node, draw.node.record, encoder, self.node_target(draw, state, reads))
                current = bound = None
                continue
            pipeline = self.pipeline(device, system, draw, state)
            kind = self.draw_kind(draw, state)
            if pipeline is not current:
                encoder.set_pipeline(pipeline)
                # What a pipeline's draws of one kind share is the same for the whole of the pass.
                found = common.get((pipeline, kind, draw.blended, draw.pick))
                if found is None:
                    found = common[(pipeline, kind, draw.blended, draw.pick)] = self.shared_groups(
                        device, pipeline, draw, frames, shadows, reads, frame_index, state)
                for index, group, group_offsets in found:
                    encoder.set_bind_group(index, group, group_offsets)
                current = pipeline
                bound = None
            self.bind_object(device, encoder, pipeline, draw, kind)
            counted = None
            if state.sighting:
                assert self._sight is not None and self._counting is not None
                counted = len(self._counting)
                self._counting.append(draw.reflecting)
                encoder.begin_occlusion(self._sight, counted)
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
                assert self._indirect is not None
                encoder.draw_indexed_indirect_many(self._indirect, draw.parts_back_at if backwards else draw.parts_at, len(draw.parts))
            else:
                verbs.draw_elements(PrimitiveTopology.TRIANGLE_LIST, draw.mesh.index_count, IndexFormat.UINT32,
                                    first_index=draw.mesh.first_index, base_vertex=draw.mesh.base_vertex,
                                    instances=draw.instances, first_instance=draw.first_instance)
            if counted is not None:
                assert self._sight is not None
                encoder.end_occlusion(self._sight, counted)
        record_runs()
        record_meshes()

    #: Whether the draws of meshes with a plan are recorded together (:meth:`mesh_plan`); a device that records them in one call is faster for it.
    MESH_PLANS = True

    def encode_caster_run(self, device: Device, system: Any, encoder: RenderPassEncoder, run: _CasterRun, state: PassState, planned: bool,
                          frames: Buffer, shadows: Buffer, reads: PassReads, frame_index: int) -> None:
        """Record the draws of ``run``, a shadow map's single casters: in one call where every template has a plan and the pass records meshes together (``planned``), else one at a time."""
        found = self.caster_set_plan(device, system, run.columns, state, None if self._skin is None else self._skin.buffer) if planned else None
        if found is None:
            self.encode(device, encoder, run.expanded(), frame_index, reads, state)
            return
        lists = [self.shared_groups(device, pipeline, draft, frames, shadows, reads, frame_index, state)
                 for draft, pipeline in zip(found.drafts, found.pipelines, strict=True)]
        encoder.draw_mesh_set(lists, found.meshes, run.templates, run.offset, run.stride)

    def caster_set_plan(self, device: Device, system: Any, columns: webgpucasters.CasterColumns, state: PassState,
                        palette: Optional[Buffer]) -> Optional[_CasterSetPlan]:
        """What the pass records the templates of ``columns`` with in ``state``, kept with the columns while the pass's bind groups are those it was made from; None where a template has no plan."""
        found = columns.resolved
        table = self._groups
        # A set no frame drew for GROUP_FRAMES frames has had its plans let go from the table, and is made again.
        if (found is None or found.table is not table or found.epoch != table.epoch or found.state != (state, palette)
                or (found.used >= 0 and self._frames - found.used > GROUP_FRAMES)):
            plans: list[MeshPlan] = []
            lists: dict[tuple, int] = {}
            drafts: list[_Draw] = []
            pipelines: list[Pipeline] = []
            index = []
            for template in columns.templates:
                made = self.mesh_plan(device, system, template, state, palette)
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
            args = np.asarray([(each.mesh.index_count, each.mesh.first_index, each.mesh.base_vertex) for each in columns.templates], dtype=np.int32).reshape(-1, 3)
            found = columns.resolved = _CasterSetPlan(MeshSet(tuple(plans), np.asarray(index, dtype=np.uint32), args), drafts, pipelines, (state, palette), table)
        if found.used != self._frames:
            # The plans are kept with the bind groups for as long as a frame has drawn them.
            found.used = self._frames
            for each in found.meshes.plans:
                each.used = self._frames
        return cast(_CasterSetPlan, found)

    def vertex_buffers_of(self, draw: _Draw) -> list[tuple[int, Buffer]]:
        """The vertex buffers ``draw`` reads, with the slot of each: its vertices, its tangents and second coordinates, and its joints and weights."""
        found: list[tuple[int, Buffer]] = [(0, draw.mesh.vertices)]
        if draw.extras:
            found.append((1, draw.mesh.extras()))
        if draw.skin is not None:
            found.append((2 if draw.extras else 1, draw.mesh.skin_buffer()))
        return found

    def mesh_plan(self, device: Device, system: Any, draw: _Draw, state: PassState,
                  palette: Optional[Buffer]) -> Optional[MeshPlan]:
        """What a pass of ``state`` binds for ``draw``, made once for the static it is made from, the state and the ``palette`` of joints there is; None where the draw is bound by itself.

        The plans go with the bind groups, so a group made again makes them again.
        """
        key = ('mesh', draw.kind, draw.token, draw.front_face, draw.features, draw.clipped, draw.waved, draw.skin is not None, draw.prepassed, draw.pick,
               draw.instanced, draw.glass, draw.weighted, state, palette)
        found = self._groups.plans.get(key)
        if isinstance(found, MeshPlan):
            return found
        made = self.make_mesh_plan(device, system, draw, state, None if draw.skin is None else self.skin_palette().buffer)
        if made is not None:
            self._groups.plans[key] = made
        return made

    def make_mesh_plan(self, device: Device, system: Any, draw: _Draw, state: PassState, palette: Optional[Buffer]) -> Optional[MeshPlan]:
        """The plan of ``draw``: its pipeline, its group at index 1, its vertex and index buffers; None where its slots are not the first few."""
        buffers = self.vertex_buffers_of(draw)
        if [slot for slot, _buffer in buffers] != list(range(len(buffers))) or draw.mesh.index_buffer is None:
            return None
        pipeline = self.pipeline(device, system, draw, state)
        kind = self.draw_kind(draw, state)
        group = self.object_group(device, pipeline, draw, kind, palette) if draw.resources is not None else self.bare_group(device, pipeline, draw, kind, palette)
        assert group is not None
        made = MeshPlan(pipeline, group, tuple(buffer for _slot, buffer in buffers), draw.mesh.index_buffer, mapped=draw.resources is not None)
        made.shared_key = (pipeline, kind, draw.blended, draw.pick)
        return made


    @staticmethod
    def draw_kind(draw: _Draw, state: PassState) -> tuple:
        """What the bind groups of ``draw`` are keyed by besides what they show: the ``state`` of the pass and what of the draw makes its pipeline.

        Last is whether the draw reads the back faces of the glass where others read the scatter buffer (:func:`~OpenGLContext.passes.webgpuglass.measures`).
        """
        return (draw.kind, draw.blended, draw.cull, draw.front_face, draw.extras, draw.instanced, draw.weighted,
                draw.pick, draw.wire, state.scattering, draw.skin is not None, draw.clipped and draw.kind == 'shadow', state.gbuffering,
                state.over_prepass and draw.prepassed, state.sighting,
                state.moving, draw.tabled, state.depth_only, state.writing_normals, state.primed * draw.prepassed, state.lit_gbuffer,
                state.back_facing, webgpuglass.measures(draw))

    def run_plan(self, device: Device, system: Any, draw: _Draw, state: PassState) -> RunPlan:
        """The plan of the run ``draw`` in a pass of ``state``, made and kept with the bind groups."""
        pipeline = self.pipeline(device, system, draw, state)
        kind = self.draw_kind(draw, state)
        resources, mesh = draw.resources, draw.mesh
        assert resources is not None and self._instances is not None and mesh.index_buffer is not None
        table = self._instances
        palette = None if draw.skin is None else self.skin_palette().buffer
        group = self.group_for(device, pipeline, 1, ('instances', kind, resources, palette),
                               lambda: self.map_bindings(resources, self.skin_bindings([BufferBinding(14, table)], palette)))
        made = RunPlan(pipeline, group, mesh.vertices, mesh.extras() if draw.extras else None, mesh.index_buffer,
                       skin=None if draw.skin is None else mesh.skin_buffer())
        assert draw.run_key is not None
        # A palette that grew is another buffer, which a skinned run's plan is made again for.
        self._groups.plans[(draw.run_key, state, draw.prepassed, palette)] = made
        return made

    def shared_groups(self, device: Device, pipeline: Pipeline, draw: _Draw, frames: Buffer, shadows: Buffer, reads: PassReads,
                      frame_index: int, state: PassState) -> list[tuple[int, BindGroup, tuple[int, ...]]]:
        """The bind groups every draw of a pass reads under ``pipeline``: the frame, and for a lit draw the shadows, the environment and the rays."""
        kind = self.draw_kind(draw, state)
        found: list[tuple[int, BindGroup, tuple[int, ...]]] = [(0, self.group_for(
            device, pipeline, 0, ('frame', kind, self._motion_buffers.bound() if state.moving and self._motion_buffers else None),
            functools.partial(self.frame_bindings, frames, state.moving)), (frame_index * self._frame_stride,))]
        if draw.kind == 'mesh' or draw.lit_stream:
            found.append((2, self.group_for(
                device, pipeline, 2, ('shadows', kind, reads.maps, reads.cubes),
                functools.partial(self.shadow_bindings, shadows, reads.maps, reads.cubes)), (reads.shadow_slot * self._shadow_stride,)))
            probe = reads.probe
            scatter = self.scatter_texture(device, draw, state, reads)
            found.append((3, self.group_for(
                device, pipeline, 3, ('environment', None if probe is None else probe.irradiance,
                                      None if probe is None else probe.prefilter,
                                      self.backdrop_texture(device, reads), self.projector_texture(device),
                                      scatter, self.atlas_texture(device, reads)),
                functools.partial(self.environment_bindings, device, scatter, reads)), ()))
            if state.traced:
                assert self._rays is not None
                mask = reads.mask or self.white(device)
                second = reads.second or self.white(device)
                sampled = reads.sampled or self.white(device)
                found.append((4, self.group_for(
                    device, pipeline, 4, ('rays', kind, self._rays.serial, mask, sampled, second),
                    functools.partial(self._rays.bindings, mask, sampled, second)), ()))
            if draw.tabled:
                assert self._map_table is not None
                found.append((5 if state.traced else 4, self._map_table.group(pipeline, 5 if state.traced else 4), ()))
        return found

    @staticmethod
    def draw_wire(verbs: PassDraws, draw: _Draw, state: PassState) -> None:
        """Record a draw of the triangles' edges (``line``) or corners (``point``) of the mesh.

        The colour pass draws a triangle to each instance. The motion pass draws every triangle's vertices as one instance, which
        is the draw's place in the motion table (``first_instance``).
        """
        corners = 6 if draw.wire == 'line' else 3
        topology = PrimitiveTopology.LINE_LIST if draw.wire == 'line' else PrimitiveTopology.POINT_LIST
        triangles = draw.mesh.index_count // 3
        if state.moving:
            verbs.draw_arrays(topology, corners * triangles, first_instance=draw.first_instance)
        else:
            verbs.draw_arrays(topology, corners, instances=triangles)

    def frame_bindings(self, frames: Buffer, moving: bool = False) -> list[Any]:
        """The bindings of group 0: the frame block, and in the motion pass (``moving``) the buffers it reads (:class:`~OpenGLContext.passes.webgpumotion.MotionBuffers`)."""
        assert self._light_store is not None
        bindings: list[Any] = [BufferBinding(0, frames, size=webgpuscene.FRAME_BYTES), *self._light_store.bindings()]
        if moving:
            assert self._motion_buffers is not None
            bindings.extend(self._motion_buffers.bindings())
        return bindings

    def encode_overlay(self, context: Any, frame: Frame, color: Texture) -> None:
        """The HUD and the screens that are open, drawn over the finished frame (:mod:`~OpenGLContext.passes.webgpuoverlay`)."""
        overlay = getattr(context, 'renderShaderOverlay', None)
        if overlay is None:
            return
        self.overlay_frame, self.overlay_target = frame, color
        try:
            overlay(self)
        except Exception:  # noqa: BLE001 the overlay failing must not take the frame with it
            log.exception('the overlay could not be drawn on WebGPU')
        finally:
            self.overlay_frame = self.overlay_target = None

    def compute_nodes(self, frame: Frame, lists: list[list[_Draw]]) -> None:
        """Record the compute work of the frame's layer node draws (a cull that fills what a draw reads) in one pass before the render passes."""
        work = [draw.node for each in lists for draw in each if draw.kind == 'node' and draw.node.compute is not None]
        if work:
            with frame.compute_pass() as encoder:
                for drawn in work:
                    self.record_node(drawn, drawn.compute, encoder)

    def node_target(self, draw: _Draw, state: PassState, reads: PassReads) -> webgpunodes.NodeTarget:
        """The formats of the pass of ``state`` a layer node's draw is recorded into, and the depth it samples where ``reads`` names one."""
        from OpenGLContext.windowsystem.devicewindow import COLOR_FORMAT, DEPTH_FORMAT

        if draw.shadow_node:
            return webgpunodes.NodeTarget(None, SHADOW_FORMAT, True)
        if state.gbuffering:
            return webgpunodes.NodeTarget(webgpugbuffer.FORMATS[0], DEPTH_FORMAT, extra_formats=webgpugbuffer.FORMATS[1:], gbuffer=True)
        if draw.pick:
            return webgpunodes.NodeTarget(webgpupick.ID_FORMAT, webgpupick.Z_FORMAT, pick=True, depth=self.context.windowsystem.depth,
                                          extra_formats=(webgpupick.DEPTH_FORMAT,))
        return webgpunodes.NodeTarget(HDR_FORMAT if state.hdr else COLOR_FORMAT, DEPTH_FORMAT, depth=reads.depth)

    def object_group(self, device: Device, pipeline: Pipeline, draw: _Draw, kind: tuple, palette: Optional[Buffer]) -> Optional[BindGroup]:
        """The group at index 1 of a lit ``draw`` that has maps and is not a wireframe: its object block or the table of its instances, and its maps and mapping.

        Its dynamic offsets are the mapping block's alone for an instanced draw, and its object block's and the mapping block's for another.
        """
        resources = draw.resources
        if resources is None or draw.wire is not None:
            return None
        if draw.instanced:
            held = self._caster_views if draw.kind == 'shadow' else self._instances
            assert held is not None
            table: Buffer = held
            return self.group_for(
                device, pipeline, 1, ('instances', kind, resources, palette),
                lambda: self.map_bindings(resources, self.skin_bindings([BufferBinding(14, table)], palette)))
        objects = self._objects
        assert objects is not None
        return self.group_for(
            device, pipeline, 1, ('object', kind, resources, palette),
            lambda: self.map_bindings(resources, self.skin_bindings(
                [BufferBinding(0, objects, size=webgpuscene.OBJECT_BYTES)], palette)))

    def bare_group(self, device: Device, pipeline: Pipeline, draw: _Draw, kind: tuple, palette: Optional[Buffer]) -> BindGroup:
        """The group at index 1 of a draw that has no maps (a shadow map's, a line's or a point's): its object block or the table of its instances.

        Its dynamic offset is its object block's, and an instanced draw has none.
        """
        if draw.instanced:
            held = self._caster_views if draw.kind == 'shadow' else self._instances
            assert held is not None
            table: Buffer = held
            return self.group_for(
                device, pipeline, 1, ('instances', kind, palette),
                lambda: self.skin_bindings([BufferBinding(15, table)], palette))
        objects = self._objects
        assert objects is not None
        states = (self._state_buffer if (draw.clipped or draw.waved) and draw.kind == 'shadow'
                  or draw.kind in ('line', 'point') and not draw.pick else None)
        return self.group_for(
            device, pipeline, 1, ('object', kind, palette, states),
            lambda: self.skin_bindings([BufferBinding(0, objects, size=webgpuscene.OBJECT_BYTES)], palette, states))

    def bind_object(self, device: Device, encoder: RenderPassEncoder, pipeline: Pipeline,
                    draw: _Draw, kind: tuple) -> None:
        """Bind group 1 for ``draw``: its object block, its maps and mapping, or the table of its instances."""
        resources = draw.resources
        palette = None if draw.skin is None else self.skin_palette().buffer
        if resources is None:
            encoder.set_bind_group(1, self.bare_group(device, pipeline, draw, kind, palette), offsets=() if draw.instanced else (draw.offset,))
            return
        if draw.wire is not None:
            objects = self._objects
            assert objects is not None
            mesh = draw.mesh
            vertices, corners = mesh.line_buffers()
            encoder.set_bind_group(1, self.group_for(
                device, pipeline, 1, ('wire', kind, resources, mesh, palette),
                lambda: self.map_bindings(resources, self.skin_bindings([
                    BufferBinding(0, objects, size=webgpuscene.OBJECT_BYTES),
                    BufferBinding(18, vertices), BufferBinding(19, corners)], palette,
                    wire_skin=None if palette is None else mesh.skin_buffer()))),
                offsets=(draw.offset, draw.mapping_offset))
            return
        group = self.object_group(device, pipeline, draw, kind, palette)
        assert group is not None
        encoder.set_bind_group(1, group, offsets=(draw.mapping_offset,) if draw.instanced else (draw.offset, draw.mapping_offset))

    @staticmethod
    def skin_bindings(bindings: list[Any], palette: Optional[Buffer], states: Optional[Buffer] = None,
                      wire_skin: Optional[Buffer] = None) -> list[Any]:
        """``bindings`` with the joint palette beside them for a draw that is skinned, the table of states for a shadow caster that is clipped or is water, and the vertices' joints and weights for a skinned draw of lines or points."""
        found = list(bindings)
        if palette is not None:
            found.append(BufferBinding(30, palette))
        if states is not None:
            found.append(BufferBinding(31, states))
        if wire_skin is not None:
            found.append(BufferBinding(35, wire_skin))
        return found

    def map_bindings(self, resources: _Resources, extra: list[Any]) -> list[Any]:
        """The bindings of a lit draw's maps: the mapping block, a texture and a sampler for each map, and ``extra``."""
        assert self._mappings is not None and self._state_buffer is not None and self._zone_buffer is not None and self._mirror_buffer is not None
        count = len(webgpuscene.MAP_CHANNELS)
        return [*extra, BufferBinding(1, self._mappings, size=webgpuscene.MAPPING_BYTES),
                BufferBinding(31, self._state_buffer), BufferBinding(32, self._zone_buffer), BufferBinding(33, self._mirror_buffer),
                *(TextureBinding(2 + index, texture) for index, texture in enumerate(resources.textures)),
                *(SamplerBinding(2 + count + index, sampler) for index, sampler in enumerate(resources.samplers)),
                TextureBinding(16, resources.extension[0]), SamplerBinding(17, resources.extension[1]),
                *self.layer_bindings(resources.layers)]

    def layer_bindings(self, layers: _Layers) -> list[Any]:
        """The bindings of the texture layers; none where the device cannot bind them."""
        if not self._layers_bound:
            return []
        return [*(TextureBinding(20 + index, texture) for index, texture in enumerate(layers.textures)),
                *(SamplerBinding(20 + MAX_LAYERS + index, sampler) for index, sampler in enumerate(layers.samplers)),
                TextureBinding(28, layers.cube), TextureBinding(29, layers.volume)]
