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

What it does not draw: the pieces of ``docs/renderapi.rst#webgpu-gaps``.  A shape that needs one of these is drawn without it.

The HUD and the open screens are drawn over the finished frame (:mod:`~OpenGLContext.passes.webgpuoverlay`).

See ``docs/backends.rst#webgpu-window-system``.
"""
from __future__ import annotations

import contextlib
import time
import functools
import itertools
import struct
import operator
import logging
import weakref
from collections.abc import Callable, Iterable, Sequence
from typing import Any, NamedTuple, Optional, cast

import numpy as np

from OpenGLContext import frustum, gcpacing, lighting, renderoptions
from OpenGLContext.passes import (
    clipscope, glowlights, levelchoice, lightscope, localfog, shading, shadowmath, shapestate, tonemapping, webgpuglass, webgpuibl, webgpulayers, webgpuoit, webgpupick,
    shadowcascades, webgpurays, webgpurayshadows, webgpurayreflections, webgpurayocclusion, webgpugenerated, webgpunodes, webgpuparts, webgpuscatter, webgpuscene, webgpushadow, webgpuskin, webgpustate, webgpuzones, webgpumirrors, webgputemporal, webgpugbuffer, webgpumotion, webgpuambientocclusion, webgpureflections, webgpuscreenapply, webgpugi, webgpuraygi, webgpuframehistory, webgpulights, webgpulightbin, webgpulightstore, webgpuemitters, webgpuweather, webgpucasters)
from OpenGLContext.passes import webgpuquality
from OpenGLContext.passes import devicemirrors, devicerayscene
from OpenGLContext.passes.devicedraw import (CastFigures, CasterBatch, CasterRun, Draw, Mesh, Planned,
    Resources, Step, oit_enabled, emits, placed_worlds, world_of)
from OpenGLContext.passes.devicepipelines import (
    FRAME_GROUP, GROUP_FRAMES, HDR_FORMAT, SHADOW_FORMAT, DevicePipelines, DrawSources, layers_fit)
from OpenGLContext.passes.devicerayscene import rays_meet, traced_figure
from OpenGLContext.passes.devicereport import PassReport
from OpenGLContext.passes.devicestate import FrameState
from OpenGLContext.passes.devicecrowds import DeviceCrowds
from OpenGLContext.passes.deviceshapes import DeviceShapes
from OpenGLContext.passes.deviceview import ShapeView, TextMode, ViewRequest, ViewShapes
from OpenGLContext.passes.devicestored import DeviceStored
from OpenGLContext.passes.devicenodes import DeviceNodes
from OpenGLContext.passes.deviceskin import DeviceSkin
from OpenGLContext.passes.devicetextures import DeviceTextures, Map
from OpenGLContext.passes.devicestatics import DeviceStatics
from OpenGLContext.passes import _flat
from OpenGLContext.passes import zonelayers
from OpenGLContext.passes import webgpufog
from OpenGLContext.passes import webgpugridlight
from OpenGLContext.passes import firstload
from OpenGLContext.passes import bloomkernel
from OpenGLContext.scenegraph.skinstate import SKIN_STATE
from OpenGLContext.scenegraph.zone import ENVIRONMENT
from OpenGLContext.backends.webgpu import pipelines
from OpenGLContext.backends.webgpu.targets import begin_pass
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, Device, Frame, Pipeline, RenderPassEncoder, Sampler, SamplerBinding, ShaderStages, Texture, TextureBinding, TextureFormat, TextureUsage,
)
from OpenGLContext.render import slang
from OpenGLContext.render.framelist import FrameList
from OpenGLContext.render.state import PipelineState
from OpenGLContext.passes import quality
from OpenGLContext.passes import (priming, temporalaa, webgpuprepare, webgpuprobecapture, webgpuprobegrid, webgpustore,
                                  webgpuwatch, webgpuwater)
from OpenGLContext.passes.renderstats import RenderStats
from OpenGLContext.passes.webgpupassstate import PassReads, PassState
from OpenGLContext.scenegraph import billboard, instancedgl, texturemapping
from OpenGLContext.scenegraph.textureprojector import projector_matrix
from vrml.vrml97 import nodetypes
from vrml.x3d import binding
from vrml.x3d import nodes as x3dnodes
from vrml.x3d.scene import X3DScene

log = logging.getLogger(__name__)

__all__ = ['WebGPUPass']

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


def color_format_of(texture: Texture) -> TextureFormat:
    """The format of a colour target."""
    return texture.format


def texel_bounds(size: tuple[int, int]) -> tuple[float, float, float, float]:
    """The texture coordinates of the first and last texel centres of a texture ``size`` pixels square-on."""
    return (0.5 / size[0], 0.5 / size[1], 1.0 - 0.5 / size[0], 1.0 - 0.5 / size[1])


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


#: The passes of a new panorama's environment probe a frame submits where the frame already has a probe to light with: about 4 ms of
#: recording of the 85 or so a panorama takes.
PROBE_STEP_PASSES = 8


#: A draw that has no material of its own (a background) reads white factors.
_PLAIN_FACTORS = {'base_color': (1.0, 1.0, 1.0), 'emissive': (0.0, 0.0, 0.0), 'metallic': 0.0, 'roughness': 1.0}


#: Read of each entry of a frame in C.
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


def _glowing(draws: Iterable['Draw'], threshold: float, max_parts: int = webgpuemitters.MAX_PARTS) -> Optional[webgpuemitters.Emitters]:
    """The lights of the meshes among ``draws`` that glow: each opaque triangle mesh that is not posed or waved, whose emissive colour has a channel of at least ``threshold``.

    The emissive colours of the draws are read from their tails together, so that a frame of ten thousand draws makes a light only for the few that glow.
    """
    eligible = [draw for draw in draws if emits(draw)]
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
        for world in placed_worlds(draw):
            found.append((draw.mesh, world, emissive))
    if not found:
        return None
    boxes = np.array([mesh.box() for mesh, _world, _emissive in found], dtype=np.float64)
    return webgpuemitters.emitters_of(np.stack([world for _mesh, world, _emissive in found]), boxes[:, :3], boxes[:, 3:],
                                      np.stack([emissive for _mesh, _world, emissive in found]).astype(np.float64), threshold,
                                      surfaces=np.stack([mesh.surface() for mesh, _world, _emissive in found]), max_parts=max_parts)


def _glowing_instances(draws: Iterable['Draw'], threshold: float, max_parts: int = webgpuemitters.MAX_PARTS) -> Optional[webgpuemitters.Emitters]:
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


def _lets_through(draw: 'Draw') -> bool:
    """Whether the surface ``draw`` draws lets light through: blended or transmissive."""
    return bool(draw.glass or draw.blended)


def _pick_record(pick: Callable[[RenderPassEncoder, webgpunodes.NodeTarget, int], None], ident: int,
                 encoder: RenderPassEncoder, target: webgpunodes.NodeTarget) -> None:
    """Record a layer node's draw into the pick pass, writing ``ident``, its place in the frame's table of paths."""
    pick(encoder, target, ident)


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


def _over_prepass(draws: list[Draw]) -> list[Draw]:
    """``draws`` with those a prepass drew in the reverse of their order, each in a place one of them had.

    The prepass shows the first drawn of the surfaces at one depth, as a colour pass testing ``LESS`` does.  Over its
    depth the colour pass tests ``LESS_EQUAL`` and shows the last, which in this order is the same surface.
    """
    held = reversed([each for each in draws if each.prepassed])
    return [next(held) if each.prepassed else each for each in draws]


def _has_modes(draw: 'Draw') -> bool:
    """Whether ``draw`` has a blending or depth state of its own."""
    return draw.modes is not None


def _origin_depth(draw: Draw) -> float:
    """The eye-space z of a draw's origin, which orders glass: ascending is farthest first."""
    assert draw.model_view is not None
    return float(draw.model_view[3][2])


def _shadow_draw(caster: Draw, block: bytes) -> Draw:
    """``caster`` as a shadow map's pass draws it: its mesh, placed in the light's view.

    A skinned caster keeps the first joint of its range and a clipped one the index of its state, which are in the scope row of
    its own block, and is posed and clipped as it is drawn.
    """
    if caster.skin is not None or caster.clipped or caster.waved:
        block = block[:-12] + caster.tail[-12:]
    draw = Draw(caster.mesh, block, None, 'none', 'ccw', False, 0.0, kind='shadow')
    draw.token = caster.mesh.token
    draw.skin = caster.skin
    draw.clipped = caster.clipped
    draw.waved = caster.waved
    return draw


def _stream_shadow_draw(caster: 'Draw', model_view: np.ndarray) -> 'Draw':
    """``caster``, a draw of lines or points, as a shadow map's pass draws it: placed in the light's view.

    The block has the point size rows a point's quads are sized by, from the caster's own tail or from its ``square_tail``.
    """
    block = webgpuscene.matrix_bytes(model_view) + bytes(64) + (caster.square_tail or caster.tail)
    draw = Draw(caster.mesh, block, None, 'none', 'ccw', False, 0.0, kind='shadow')
    draw.stream = caster.kind
    return draw


def _shadow_instances(mesh: Mesh, records: bytes, count: int, skin: Any = None) -> Draw:
    """A shadow map's one draw of ``count`` casters of ``mesh``, whose records (matrix in the light's view, first joint) are ``records``.

    ``skin`` is a geometry of the mesh where its casters are posed by the joint palette.
    """
    draw = Draw(mesh, b'', None, 'none', 'ccw', False, 0.0, kind='shadow')
    draw.token = mesh.token
    draw.instanced, draw.instances, draw.instance_blocks = True, count, records
    draw.skin = skin
    return draw


class WebGPUPass:
    """Draws a frame of a context's scene through its WebGPU device."""

    #: The attributes ``__init__`` sets and a new device leaves as they are: the context, what the frames cost, the log of what was said and the
    #: controllers that follow the frame rate.  Every other attribute is set by :meth:`_reset_device_state`.
    PERSISTENT = ('context', 'stats', 'layer_draw_counts', 'shadow_passes_drawn', '_cascade_count', 'frame_state', '_ibl_controller', '_quality')

    def __init__(self, context: Any) -> None:
        self.context = context
        #: What the last frame cost, counted as the GL pass counts it, and the draws of each shadow map.
        self.stats = RenderStats()
        self.layer_draw_counts: list[int] = []
        #: The shadow maps' depth passes the last frame encoded; a map that is as it was drawn is not drawn again.
        self.shadow_passes_drawn = 0
        #: The count of cascades the frame rate allows a directional light that no definition pins.
        self._cascade_count = shadowcascades.CascadeCount()
        #: What the parts of the pass share (:class:`~OpenGLContext.passes.devicestate.FrameState`).
        self.frame_state = FrameState(context)
        #: Moves the environment mode between ``full`` and ``analytic`` by the frame rate, for ``ibl`` ``auto``.
        self._ibl_controller: Optional[Any] = None
        #: The quality ladder (``quality.adapt``), which the settings it may change are read through.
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
        self.frame_state.new_device()
        #: The camera's ``cuts`` as the frame before saw them; None before the first frame.
        self._cuts_seen: Optional[int] = None
        #: Whether the device binds the texture layers beside the lit pipelines' other textures (:func:`layers_fit`).
        self._fitted: Optional[Device] = None
        #: Whether the device reads a depth texture texel by texel, which the soft shadows' blocker search does.
        self._depth_loads = True
        #: Whether the device can make the pick targets, whose depth is a 32-bit float colour target.
        self._can_pick = True
        #: Whether the device can make the scatter buffer, a 32-bit float colour target.
        self._scatter_fits = True
        #: The pipelines, bind groups and plans of the device, and the recording of draws with them.
        self._pipelines = DevicePipelines(self)
        self._mappings: Optional[Buffer] = None
        self._instances: Optional[Buffer] = None
        self._caster_views: Optional[Buffer] = None
        self._shadow_memory = webgpushadow.ShadowMemory()
        self._skies: 'weakref.WeakKeyDictionary[Any, tuple[np.ndarray, Mesh]]' = (
            weakref.WeakKeyDictionary())
        #: A Background's image sides (layout, the picture of each side, and a mesh and maps for each that has one),
        #: and an HDRBackground's panorama (the radiance it was made from, its cube and its map).
        self._faces: 'weakref.WeakKeyDictionary[Any, tuple[str, tuple, list[tuple[Mesh, Resources]]]]' = (
            weakref.WeakKeyDictionary())
        self._panoramas: 'weakref.WeakKeyDictionary[Any, tuple[np.ndarray, Mesh, Resources]]' = (
            weakref.WeakKeyDictionary())
        #: The array of the texture projectors' pictures, the picture each layer holds, and the one-layer stand-in's use.
        self._projector_images: Optional[Texture] = None
        #: The image each projected texture node held and the texels decoded from it (:meth:`projector_texels`).
        self._projector_texels: 'weakref.WeakKeyDictionary[Any, tuple[Any, Optional[np.ndarray]]]' = weakref.WeakKeyDictionary()
        self._projector_pictures: list[Optional[tuple[Any, np.ndarray]]] = [None] * webgpulayers.MAX_PROJECTORS
        self._frame_buffer: Optional[Buffer] = None
        #: Every draw's object block, one per ``stride`` bytes, in one buffer.
        self._objects: Optional[Buffer] = None
        self._frame_stride = 0
        #: The count of changes to what the static store's shapes are drawn from, and the answers of the last frames' walks of the shapes that it has not moved from.
        self._changes = webgpuwatch.Changes()
        #: The frame and colour target the overlay is drawn into, set while the pass asks the context to draw it.
        self.overlay_frame: Optional[Frame] = None
        self.overlay_target: Optional[Texture] = None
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
        self._level_generation = 0
        self._quality.forget_device()
        self._viewpoint_keys: list[tuple] = []
        self._viewpoint_paths: list[Any] = []
        #: The shadow maps' depth array, a one-texel one for a frame with none, and the ``Shadows`` block.
        self._maps: Optional[Texture] = None
        self._bloom: Optional[_Bloom] = None
        #: The colour and depth targets the last frame's colour passes drew into, and whether they are the temporal scene target's.
        self._drawn_into: Optional[tuple[Texture, Texture, bool]] = None
        #: The lights, their projection and the rectangle of the last frame's first view, which :func:`~OpenGLContext.passes.webgpudebug.light_counts` bins again.
        self._view_lights: Optional[tuple[np.ndarray, np.ndarray, tuple[float, float, float, float]]] = None
        #: Temporal anti-aliasing (``quality.temporalAA``), made when the option is first on, and whether the plan being made is the frame's own.
        self._temporal: Optional[webgputemporal.WebGPUTemporal] = None
        #: The G-buffer the last frame wrote for the screen-space passes, None where it wrote none.
        self._gbuffer: Optional[webgpugbuffer.GBufferTextures] = None
        #: How many frames a block's record of lights is made once in (``lights.sampleShare``).
        self._select_share = 1
        #: Whether any view of the frame being drawn reads a shadow map (:meth:`upload`).
        self._mapped = True
        self._shadow_mask: Optional[webgpurayshadows.ShadowMask] = None
        #: The lights the frame's shadow mask traces from the depth alone (``shadowing.maskLights``).
        self._depth_lights = webgpurayshadows.MASK_LIGHTS
        self._sampled_prepass: Optional[Texture] = None
        self._sampled_shadows: Optional[webgpurayshadows.SampledShadows] = None
        #: The compute passes that bin the lights of a frame's views into tiles.
        self._light_bin: Optional[webgpulightbin.LightBin] = None
        #: The static pooled shapes held as columns, and those the last ``shape_draws`` drew from them with their runs' draws.
        self._store = webgpustore.StaticStore()
        #: Whether the histories of a traced view are to start again, and the frame number its noise is counted from.
        self._first_load = firstload.FirstLoad()
        self._sample_origin = 0
        #: The nodes bound to the context, and the walk they were found by.
        self._bound: weakref.WeakSet[Any] = weakref.WeakSet()
        self._bound_at: Optional[tuple[int, int]] = None
        #: The walk's generation as :meth:`forget_gone_nodes` last saw it.
        self._watched_at: Optional[tuple[int, int]] = None
        #: The meshes, worlds and columns of the shadow casters that stand still, what the columns were made under, and for each caster how many frames it has stood
        #: still (up to :data:`STILL_FRAMES`) and whether it is in the columns, whether it lets light through, and the bytes of its placements.
        self._steady_casters: Optional[tuple[tuple[bool, int], list[Any], list[Any], webgpucasters.CasterColumns, np.ndarray, np.ndarray, list[bool],
                                             list[Optional[bytes]]]] = None
        #: The casters of the static store's figures as columns, with the casters and the palette stamp they were made from, and each figure's pose version and box.
        self._figure_casters: Optional[_FigureCasters] = None
        #: The store's casters a traced frame's maps hold, with the list of casters they were chosen from (:meth:`stored_map_casters`).
        self._stored_map_casters: Optional[tuple[list[Draw], bool, list[Draw]]] = None
        #: The figures of a plan among the entries of the store that cast, with the boxes of their poses (:meth:`stored_caster_arrays`).
        self._posed_casting: Optional[_PosedCasting] = None
        #: The store's casters split into figures and the rest, with the list they were split from (:meth:`cast_figures`).
        self._cast_figures: Optional[CastFigures] = None
        self._indirect: Optional[Buffer] = None
        #: The motion of the shapes that move on their own in a frame resolved over time: each shape's place a frame ago, the texture the motion
        #: pass draws into, and the table of the matrices it reads.
        self._shape_motion = webgpumotion.ShapeHistory()
        self._motion: Optional[webgpumotion.MotionTexture] = None
        self._motion_buffers: Optional[webgpumotion.MotionBuffers] = None
        #: Ambient occlusion (``occlusion.method``), made when the option is first on, and the frames it has been run for.
        self._occlusion: Optional[webgpuambientocclusion.WebGPUAmbientOcclusion] = None
        #: Screen-space reflections (``reflections.method``), made when the option is first on, and why this device cannot trace them.
        self._reflections: Optional[webgpureflections.WebGPUReflections] = None
        #: The reflections of the glass, the G-buffer they read, and what puts a corrected picture back under the glass.
        self._glass_reflections: Optional[webgpureflections.WebGPUReflections] = None
        self._glass_gbuffer: Optional[webgpugbuffer.GBufferTextures] = None
        self._copier: Optional[webgpuglass.Backdrop] = None
        self._reflections_reason: Optional[str] = None
        #: The one draw that applies both where the reflections and the occlusion are on and no bounce light is added between them.
        self._screen_apply: Optional[webgpuscreenapply.WebGPUScreenApply] = None
        #: Bounce light (``gi.method``), and the frame before, which it and the reflections shade with.
        self._bounce: Optional[webgpugi.WebGPUGI] = None
        self._traced_bounce: Optional[webgpuraygi.WebGPURayGI] = None
        self._frame_history: Optional[webgpuframehistory.WebGPUFrameHistory] = None
        #: Volumetric fog (``fog.enabled``), made when a frame first has it.
        self._fog: Optional[webgpufog.WebGPUFog] = None
        self._screen_frames = 0
        #: Water shaded by ray query (``water.traced``), made when a frame first has some, and whether the frame being planned shades its water so.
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
        self._backdrop: Optional[webgpuglass.Backdrop] = None
        #: The back faces of the glass for a target of its size, which the glass measures its thickness against.
        self._back_faces: Optional[webgpuglass.BackFaces] = None
        self._no_backdrop: Optional[Texture] = None
        self._oit: Optional[webgpuoit.Targets] = None
        self._pick: Optional[webgpupick.Targets] = None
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
        #: The mirror views of the frame, their atlas and what the mirrors read from it.
        self._mirrors = devicemirrors.DeviceMirrors(self)
        self._mirror_states = webgpustate.StateTable(webgpumirrors.MIRROR_BYTES)
        self._mirror_buffer: Optional[Buffer] = None
        self._stack_mirrors: list[Planned] = []
        self._no_atlas: Optional[Texture] = None
        #: The counts of the signals of the nodes on the paths of the LOD nodes and of the zones, which say whether any of them moved or was set.
        self._level_stamp = self._changes.stamp()
        self._zone_stamp = self._changes.stamp()
        self._probe_stamp = self._changes.stamp()
        #: What the static store's shapes cast, as arrays: the token of the set of entries it was made for, and the arrays.
        self._stored_arrays: Optional[tuple[Any, Optional[tuple[np.ndarray, np.ndarray]]]] = None
        #: The world points and box of each shadow caster, kept while the caster stays where it is (:class:`~OpenGLContext.passes.webgpushadow.CasterRows`).
        self._caster_rows = webgpushadow.CasterRows()
        #: What turns the Billboards of each layer, and of the scene's own, holding what each was last turned for.
        self._facings: 'weakref.WeakKeyDictionary[Any, billboard.Facing]' = weakref.WeakKeyDictionary()
        self._bottom_facing: Optional[billboard.Facing] = None
        self._clips = clipscope.ClipPlanes()
        #: What the parts of a frame share from one frame to the next.
        self._part_state = webgpuparts.PartState()
        #: The scatter buffer of the target's size, the buffer of no light that other draws read, and the samples a lit draw reads it by.
        self._scatter: Optional[webgpuscatter.ScatterTargets] = None
        #: The scatter targets drawn last, which the glass drawn after the corrections reads.
        self._scattered: Optional[webgpuscatter.ScatterTargets] = None
        self._no_scatter: Optional[Texture] = None
        self._scatter_samples: Optional[Buffer] = None
        #: The picks the GPU has not finished, oldest first.
        self._pick_batches: list[_PickBatch] = []
        #: What the rays of a frame meet, the block traced shadows are drawn with, and the lights of the main view that cast.
        self._ray_scene = devicerayscene.RayScene()
        #: Whether this frame's traced shadows have the store's figures in the ray scene (``shadowing.figures``).
        self._traced_figures = False
        self._rays: Optional[webgpurayshadows.RayShadows] = None
        self._ray_mask = 0
        #: Whether the context has the ``weather`` option on, which compiles the wet surface into the lit pipelines.
        self._weathered = False
        #: The parts of the pass, each holding what it keeps from frame to frame: the device's textures, what each shape is drawn with,
        #: the skinned poses, the layer nodes, the static store's shapes, the crowds and the walk of the shapes.
        self.textures = DeviceTextures(self.frame_state)
        self.statics = DeviceStatics(self.frame_state, self.textures, self._changes)
        self.skin = DeviceSkin(self.frame_state, self._store, self._renewed_skin)
        self.layer_nodes = DeviceNodes(self.frame_state, self._changes)
        self.storing = DeviceStored(self.frame_state, self._store, self._changes, self._grid_lights)
        self.crowds = DeviceCrowds(self.frame_state, self.storing, self.skin, self.stats)
        self.shapes = DeviceShapes(
            self.frame_state, self.textures, self.statics, self.skin, self.layer_nodes, self.storing, self.crowds, self._store,
            self._changes, self._grid_lights, self._states, self._zones, self._zone_states, self._mirrors, self._mirror_states,
            self._scene_walk, self._levels, self.stats)

    def weather_block(self, walked: Any) -> bytes:
        """The ``weather`` words of the frame block: the scene's ``Weather`` where the context has the option on, else zeros."""
        from OpenGLContext.events import systemtime  # noqa: PLC0415 kept with its use

        found = webgpuweather.weather_of(walked.layers) if self._weathered else None
        return webgpuweather.frame_block(found, systemtime.systemTime())

    # -- the frame ----------------------------------------------------------
    @staticmethod
    def traced_shadows(context: Any, device: Device) -> bool:
        """Whether the frames of ``context`` on ``device`` trace their shadows."""
        return (device.ray_queries
                and renderoptions.option_choice(context, 'shadowing.method', renderoptions.Drawing(device=True)) == 'rays'
                and renderoptions.option_flag(context, 'shadows'))

    def traced_figures(self, context: Any) -> bool:
        """Whether the traced shadows of ``context``'s frames have the static store's figures in the ray scene: none once posing them failed."""
        return (renderoptions.option_flag(context, 'shadowing.figures')
                and not self._ray_scene.figures_failed)

    @staticmethod
    def traced_reflections(context: Any, device: Device) -> bool:
        """Whether the frames of ``context`` on ``device`` trace their reflections."""
        return (webgpurayreflections.supported(device)
                and renderoptions.option_choice(context, 'reflections.method', renderoptions.Drawing(device=True)) == 'rays')

    @staticmethod
    def traced_occlusion(context: Any, device: Device) -> bool:
        """Whether the frames of ``context`` on ``device`` trace their ambient occlusion."""
        return device.ray_queries and renderoptions.option_choice(context, 'occlusion.method', renderoptions.Drawing(device=True)) == 'rays'

    @staticmethod
    def traced_water(context: Any, device: Device) -> bool:
        """Whether the frames of ``context`` on ``device`` shade their water by ray query."""
        return webgpuwater.supported(device) and renderoptions.option_flag(context, 'water.traced')

    @staticmethod
    def traced_gi(context: Any, device: Device) -> bool:
        """Whether the frames of ``context`` on ``device`` trace their bounce light."""
        return webgpurayreflections.supported(device) and renderoptions.option_choice(context, 'gi.method', renderoptions.Drawing(device=True)) == 'rays'

    def scene_rays(self, device: Device) -> webgpurays.FrameRays:
        """What the rays of a frame meet, made when a frame first traces any."""
        return self._ray_scene.frame_rays(device, self.textures.white(device))

    def upload_rays(self, device: Device, planned: 'Planned') -> None:
        """Give the frame's rays what they meet (:meth:`~OpenGLContext.passes.devicerayscene.RayScene.update`), and write the block traced shadows are drawn with."""
        main = (planned.stack or [planned])[0]
        rays = self.scene_rays(device)
        behind = self._ray_scene.update(rays, main, devicerayscene.RayInputs(
            device=device, store=self._store, states=self._states,
            # The shapes made into lights (lights.emissive) cast no shadow of those lights.
            threshold=self.lamp_threshold(self.context),
            stored_token=functools.partial(self.stored_token, main), moving=self.moving_entries(main),
            figures=self.ray_figures(main) if self._traced_figures else [], palette=self.skin.skin_palette,
            loading=self.frame_state.loading, unbounded=webgpuquality.read_back(self.context), request_redraw=self.frame_state.request_redraw))
        if behind:
            self.shapes.rays_behind = self.frame_state.frames
        if self.frame_state.traced:
            if self._rays is None:
                self._rays = webgpurayshadows.RayShadows(rays)
            self._depth_lights = min(max(renderoptions.option_integer(self.context, 'shadowing.maskLights'), 0), webgpurayshadows.MASKED_LIGHTS)
            self._select_share = self._quality.number(self.context, 'lights.sampleShare')
            translucent = self._ray_scene.translucent(functools.partial(self.stored_token, main), main.draws_of_shapes)
            self._rays.update(self._ray_mask, self.frame_state.frames - self._sample_origin, translucent, renderoptions.ray_alpha_mode() == 'coarse', self._depth_lights,
                              shared=self._select_share > 1, nearest=self._quality.flag(self.context, 'lights.sampleNearest'))

    def traced_frame(self, device: Device, plan: 'Planned') -> webgpurayreflections.TracedFrame:
        """What the reflections of the main view ``plan`` are traced with."""
        irradiance, prefilter, _table, sampler = self.environment_probe(device, self._lit_by)
        assert self._zone_buffer is not None and self._light_store is not None
        return webgpurayreflections.TracedFrame(
            self.scene_rays(device), plan.frame_block, self._ray_mask, irradiance, prefilter, sampler, self._zone_buffer,
            self._light_store.lights, self.frame_state.frames - self._sample_origin, self._light_store.tiles, plan.view_lights.rows)

    def __call__(self, context: Any) -> bool:
        """Draw the context's frame; False where there was none to draw.

        A device the driver took away is replaced by the window system, and the frame being drawn when it went is dropped.
        """
        device = context.windowsystem.liveDevice()
        if device is None:
            return False
        self.crowds.rows.advance()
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
        if device is not self.frame_state.device:
            self._forget(device)
        if device is not self._fitted:
            self._fit(device)
        self.layer_nodes.layered = False
        self.frame_state.traced = self.traced_shadows(context, device)
        self._traced_figures = self.frame_state.traced and self.traced_figures(context)
        self._weathered = webgpuweather.enabled(context)
        self._ray_mask = 0
        if self._first_load.take():
            self.restart_histories()
        # Lights are merged where there are lamps and no traced shadows: with them a pixel shades a selection, whose cost does not follow the number.
        unmerged = self.frame_state.traced or self.lamp_threshold(context) <= 0.0
        self._quality.begin(context, device, None if self._temporal is None else self._temporal.driver, loading=self.unmade() > 0,
                            without=({'lights.mergeDistance'} if unmerged else set()) | (set() if self._levelled else {'quality.levelDetail'}))
        planned = self.prepare(context)
        self._hdr = planned.bloom
        # Read by the developer overlay.
        context.renderStats = self.stats
        self.stats.qualityRung = self._quality.rung
        self.stats.renderScale = 1.0 if self._temporal is None else float(self._temporal.driver.plan.effective_scale)
        self.upload(device, planned)
        if self.frame_state.traced or (planned.stack or [planned])[0].traces_surfaces:
            self.upload_rays(device, planned)
            self.note_loading(planned)
        frame = FrameList(device.begin_frame())
        self._quality.start(frame)
        self.bin_lights(device, frame, planned)
        self._mirrors.begin_sight(device, frame, planned.stack or [planned])
        maps = self.shadow_maps(device, planned.shadows)
        cubes = self.shadow_cubes(device, planned.shadows)
        self.layer_draw_counts = [sum(len(each) if isinstance(each, CasterRun) else 1 for each in layer_draws) for layer_draws in planned.layer_draws]
        self.shadow_passes_drawn = planned.layer_kept.count(False) if planned.layer_kept else len(planned.layer_draws)
        mapped = len(planned.shadows.layers) if planned.shadows is not None else 0
        own = planned.capture_maps
        if own:
            del self.layer_draw_counts[own[0][0]:]
            self.shadow_passes_drawn = planned.layer_kept[:own[0][0]].count(False)
        stack = planned.stack or [planned]
        every = planned.generated_plans + stack
        if self.layer_nodes.layered:
            self.layer_nodes.compute_nodes(frame, [*planned.layer_draws, *(plan.draws for plan in every)])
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
                self._pipelines.encode(device, encoder, layer_draws, len(every) + index, self.pass_reads(None, maps, cubes)._replace(atlas=None), self.pass_state(hdr=False))
        timed = False
        timer = self._mirrors.timer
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
                        self._pipelines.encode(device, encoder, step.draws, plan.frame_slot, reads, state)
                    targets.compose(frame, held.color, face or 0)
                else:
                    # A SimpleBackground has no draws: it is the colour the drawing starts as, as it is the frame's.
                    with begin_pass(frame, held.color, held.depth, clear=(*plan.clear[:3], 1.0) if first else None, color_layer=face or 0,
                                    keep_depth=not first) as encoder:
                        self._pipelines.encode(device, encoder, step.draws, plan.frame_slot, reads, state)
                first = False
            if face is None or face == 5:
                held.record(frame)
            if plan.convolve is not None and self._probe is not None:
                webgpuibl.convolve_cube(device, self._probe, held.color, plan.convolve, frame)
        for target in list(self.textures.generated.values()):
            if isinstance(target, webgpugenerated.PictureTarget):
                target.refresh(frame)
        if timed and timer is not None:
            frame.stamp(timer, 1)
            frame.resolve(timer, self._mirrors.timer_tag)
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
                    self._pipelines.encode(device, encoder, plan.scatter_draws, plan.frame_slot, reads, self.pass_state(scattering=True))
                self._scattered = scattered
                reads = reads._replace(scatter=scattered.color)
            for index, step in enumerate(plan.steps):
                if step.through and corrects:
                    later.append(index)
                    continue
                reads = self.encode_step(device, frame, plan, index, target, depth, reads, rect,
                                         stack[0].clear if first else None, prepassed or not first, prepassed, mask, opening=first)
                first = False
        self._mirrors.encode_sight(device, frame, stack, target, depth, maps, cubes)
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
                    self._pipelines.encode(device, encoder, plan.pick_draws, plan.frame_slot, self.pass_reads(None, maps, cubes), self.pass_state())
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
                if self.skin.palette is not None:
                    self.motion_buffers(device).keep(frame, self.skin.palette)
            if self._temporal is not None:
                self._temporal.stop_timing(frame)
            image = shown or corrected or (scene.color if scene is not None else chain.scene)
            self.remember_frame(frame, planned, image, unfogged)
            self.encode_bloom(device, frame, chain, system.color, planned, image, bright)
        self.encode_overlay(context, frame, system.color)
        self._mirrors.end_sight(frame, (planned.stack or [planned])[0], self.shapes.held_worlds)
        if self.frame_state.frames % GROUP_FRAMES == 0:
            self._pipelines.let_go(self.frame_state.frames)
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

    def encode_step(self, device: Device, frame: Frame, plan: 'Planned', index: int, target: Texture, depth: Texture, reads: PassReads,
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
                self._pipelines.encode(device, encoder, step.draws, plan.frame_slot, reads, self.pass_state())
            targets.compose(frame, target)
            return reads
        sampling = step.kind == 'sampled'
        read = reads._replace(depth=depth if sampling else None, mask=mask, sampled=self._sampled_prepass if prepassed else None,
                              second=self._shadow_mask.second if mask is not None and self._shadow_mask is not None else None)
        masking = prepassed and self.frame_state.traced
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
            self._pipelines.encode(device, encoder, before, plan.frame_slot, read, state, backwards=prepassed)
        if lit:
            self.encode_lit_gbuffer(device, frame, plan, target, depth, lit, read, rect, state, True)
            if after:
                with begin_pass(frame, target, depth, clear=None, keep_depth=True, rect=rect) as encoder:
                    self._pipelines.encode(device, encoder, after, plan.frame_slot, read, state, backwards=prepassed)
        return reads

    def encode_through(self, context: Any, device: Device, frame: Frame, plan: 'Planned', steps: list[int], corrected: Optional[Texture],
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

    def encode_glass_reflections(self, context: Any, device: Device, frame: Frame, plan: 'Planned', glass: Sequence[Draw], target: Texture,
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
            self._pipelines.encode(device, encoder, list(glass), plan.frame_slot, reads, state)
        assert self._frame_history is not None
        if self._glass_reflections is None:
            self._glass_reflections = webgpureflections.WebGPUReflections(device, self._frame_history)
        corrected, _specular = self._glass_reflections.apply(
            frame, target, depth, gbuffer, plan.clip_projection, plan.model_view,
            renderoptions.option_number(context, 'reflections.maxRoughness'), number=self._screen_frames - 1,
            traced_frame=self.traced_frame(device, plan) if plan.traced_reflections else None,
            share=self._quality.number(context, 'reflections.rayShare'), unjittered=plan.projection)
        return corrected

    def unmade(self) -> int:
        """How many shapes, levels of detail and ray structures are still to be made."""
        return self.shapes.unbuilt + self._levels.warming + self._ray_scene.pending

    def rays_settling(self) -> bool:
        """Whether what the frame's rays meet is still being made: shapes the pass has not made, which the ray scene has not been given, or ray structures."""
        return self._ray_scene.made is not None and bool(self.unmade())

    def ask_for_convergence(self, context: Any) -> None:
        """Tell the context how many more frames a still camera wants for the history to converge, and how many shapes and ray structures are still to be made; ask for the next frame if either is more than 0."""
        pending = self._ray_scene.pending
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

    def remember_shadows(self, planned: 'Planned') -> None:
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
    def part_rect(plan: 'Planned', target: Texture) -> Optional[tuple[int, int, int, int]]:
        """The rectangle of ``target`` the plan's part is drawn into, from the lower left, or None for a plan that draws the whole of it."""
        part = plan.part
        if part is None:
            return None
        rect = tuple(int(each) for each in part.rect)
        return None if rect == (0, 0, target.width, target.height) else cast(tuple[int, int, int, int], rect)

    def encode_mirror_view(self, device: Device, frame: Frame, plan: 'Planned', maps: Texture, cubes: Texture) -> None:
        """Draw a mirror view into its tile of the atlas: the tile and its gutter cleared to nothing, then the plan's draws within the tile.

        The first view of a frame copies the atlas aside when a mirror seen in a mirror view will read it, and the last makes the blurred levels.
        The mirrors in a mirror view read the copy: a pass may not read the texture it draws into.
        """
        atlas = self._mirrors.atlas
        assert atlas is not None and plan.tile is not None
        if plan.keep_atlas:
            atlas.keep(frame)
        atlas.clear(frame, plan.tile)
        reads = self.pass_reads(plan, maps, cubes)._replace(atlas=atlas.kept)
        traced = self.frame_state.traced and renderoptions.env_flag_once('OPENGLCONTEXT_MIRROR_RAYS', True)
        state = self.pass_state(hdr=True, traced=traced)
        for step in plan.steps:
            draws = step.draws
            # Where each fragment traces rays, the surfaces of the static store that are not masked have their depth written first, so
            # that each pixel is shaded once, by the draw that shows.
            primed = [each for each in draws if each.run_key is not None and not each.cutout] if traced else []
            if primed:
                with frame.render_pass(None, atlas.depth, clear=None, keep_depth=True) as encoder:
                    encoder.set_area(*plan.tile)
                    self._pipelines.encode(device, encoder, primed, plan.frame_slot, reads, state._replace(depth_only=True))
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
                    self._pipelines.encode(device, encoder, those, plan.frame_slot, reads, state._replace(primed=primed_state))
        if plan.mipmap_atlas:
            atlas.mipmap(frame)

    def atlas_texture(self, device: Device, reads: PassReads) -> Texture:
        """The atlas ``reads`` names, or a one texel stand-in where there is none."""
        if reads.atlas is not None:
            return reads.atlas
        if self._no_atlas is None:
            self._no_atlas = device.create_texture(1, 1, webgpumirrors.FORMAT, TextureUsage.SAMPLED)
            self.forget_bindings()
        return self._no_atlas

    def encode_fill(self, device: Device, encoder: RenderPassEncoder, frame_slot: int) -> None:
        """Draw the fill colour of the frame block ``frame_slot`` and the far depth over the area the pass draws into."""
        from OpenGLContext.windowsystem.devicewindow import COLOR_FORMAT, DEPTH_FORMAT

        color = HDR_FORMAT if self._hdr else COLOR_FORMAT
        key = ('fill', color)
        if key not in self._pipelines.made:
            self._pipelines.made[key] = device.create_pipeline(pipelines.description(
                pipelines.OVERWRITE_DEPTH, program=self._pipelines.lit_program(device, 'depth_reset_vertex', 'fill_fragment', traced=self.frame_state.traced),
                bind_groups=(FRAME_GROUP,), color_format=color, depth_format=DEPTH_FORMAT))
        pipeline = self._pipelines.made[key]
        frames = self._frame_buffer
        assert frames is not None
        encoder.set_pipeline(pipeline)
        encoder.set_bind_group(0, self._pipelines.group_for(
            device, pipeline, 0, ('fill-frame', color),
            functools.partial(DevicePipelines.frame_bindings, self.draw_sources())),
            offsets=(frame_slot * self._frame_stride,))
        encoder.draw(3)

    def reset_depth(self, device: Device, frame: Frame, depth: Texture,
                    rect: Optional[tuple[int, int, int, int]]) -> None:
        """Put the far depth in ``rect`` of ``depth``, from the lower left (all of it where None), where a layer clears the depth buffer."""
        key = ('depth-reset', depth.format)
        if key not in self._pipelines.made:
            self._pipelines.made[key] = device.create_pipeline(pipelines.description(
                pipelines.OVERWRITE_DEPTH, program=self._pipelines.lit_program(device, 'depth_reset_vertex', traced=self.frame_state.traced), color_format=None,
                depth_format=depth.format))
        with begin_pass(frame, None, depth, keep_depth=True, rect=rect) as encoder:
            encoder.set_pipeline(self._pipelines.made[key])
            encoder.draw(3)

    def scatter_targets(self, device: Device, width: int, height: int) -> webgpuscatter.ScatterTargets:
        """The scatter buffer for a frame of this size, made again when it changes."""
        if self._scatter is None or self._scatter.size != (width, height):
            self._scatter = webgpuscatter.ScatterTargets(device, width, height)
            self.forget_bindings()
        return self._scatter

    def scatter_texture(self, device: Device, draw: Draw, state: PassState, reads: PassReads) -> Texture:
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
            self.forget_bindings()
        return self._no_scatter

    def encode_back_faces(self, device: Device, frame: Frame, plan: 'Planned', glass: Sequence[Draw], target: Texture,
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
            self.forget_bindings()
        with begin_pass(frame, self._back_faces.color, self._back_faces.depth, clear=webgpuglass.BackFaces.CLEAR, rect=rect) as encoder:
            self._pipelines.encode(device, encoder, drawn, plan.frame_slot, reads, self.pass_state(back_facing=True))
        return self._back_faces

    def pick_targets(self, device: Device, width: int, height: int) -> webgpupick.Targets:
        """The pick target for a frame of this size, made again when it changes."""
        if self._pick is None or self._pick.size != (width, height):
            self._pick = webgpupick.Targets(device, width, height)
        return self._pick

    #: The picks in flight past which the oldest is waited for, so that events are delivered and staging buffers return.
    MAX_PICKS_IN_FLIGHT = 4

    def queue_picks(self, context: Any, read: webgpupick.PickRead, planned: Planned, size: tuple[int, int]) -> None:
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
        self.statics.layers_bound = layers_fit(device.texture_stage_limit)
        self._depth_loads = device.depth_texel_reads
        self._screen_space_reason = webgpugbuffer.unsupported_reason(device)
        self._reflections_reason = webgpureflections.unsupported_reason(device)
        self._can_pick = device.can_render_to(webgpupick.DEPTH_FORMAT)
        self._scatter_fits = device.can_render_to(webgpuscatter.COLOR_FORMAT)
        if not self._can_pick:
            log.warning('%s cannot render to %s: a pointer event finds no object', device.description, webgpupick.DEPTH_FORMAT.value)
        if not self.statics.layers_bound:
            log.warning('%s binds %d sampled textures to a stage: a surface with texture layers is drawn as its material alone',
                        device.description, device.texture_stage_limit)

    def _forget(self, device: Device) -> None:
        """Drop what was made on another device: a context that was given a new one starts again.

        A pick still in flight is answered with nothing found, since the texels it was reading went with the device.
        """
        self._answer_picks_without_texels()
        self._reset_device_state()
        self.frame_state.device = device

    def _answer_picks_without_texels(self) -> None:
        """Deliver the pick batches in flight as finding no surface, and give back their staging memory without waiting for the GPU."""
        batches, self._pick_batches = self._pick_batches, []
        for batch in batches:
            batch.read.release()
            self.deliver_batch(batch._replace(read=webgpupick.PickRead(None, [False] * len(batch.events))))


    def skin_palette(self) -> webgpuskin.SkinPalette:
        """The device's joint palette (:meth:`~OpenGLContext.passes.deviceskin.DeviceSkin.skin_palette`), which crowds ask the drawing pass for."""
        return self.skin.skin_palette()

    def _renewed_skin(self, device: Device) -> DeviceSkin:
        """The skin of the parts made for ``device``, which the pass is made ready for."""
        self._forget(device)
        return self.skin

    @property
    def quality_ladder(self) -> webgpuquality.QualityPacer:
        """The quality ladder of the pass (``quality.adapt``), whose ``target_milliseconds`` an application may set."""
        return self._quality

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

    def prepare(self, context: Any) -> 'Planned':
        """The draws of this frame, in order, with its uniform blocks and its shadow maps' draws.

        A frame of several views or an X3D layer stack is drawn as its parts (:mod:`~OpenGLContext.passes.webgpuparts`);
        the answer is then the plan of the part navigation drives, whose ``stack`` holds the plan of every part, bottom first.
        """
        device = self.frame_state.device
        assert device is not None
        self.frame_state.frames += 1
        self.shapes.new_frame()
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
        self._mirrors.reading = {}
        self.frame_state.picking = bool(context.getPickEvents())
        window = context.windowsystem.drawableSize()
        parts = webgpuparts.frame_parts(context, walked, self._part_state, window)
        self.update_probe_grid(context, scene, walked, device)
        self._water_traced = parts is None and self.traced_water(context, device)
        self._mirrors_traced = (parts is None and self.traced_reflections(context, device)
                                and self._screen_space_reason is None and self._reflections_reason is None)
        if not webgpuwater.supported(device) and renderoptions.option_flag(context, 'water.traced'):
            self.frame_state.note('ray-water', 'water.traced is off: %s traces no rays over a table of textures' % (device.description,))
        bound = None
        if parts is None:
            # A frame of one part draws the generated textures before its camera is bound, from the one the last frame left.
            self.face_billboards(walked, None, window)
        else:
            # The cameras of a stack's layers are bound and its Billboards turned toward them before anything is drawn,
            # as the GL pass turns them before the generated textures.
            walked, bound = self.stage_stack(context, scene, walked, parts, window)
        self.upload_waiting_lights()
        self.shapes.find_shared(walked.shapes)
        generated = self.plan_generated(context, scene, walked, parts)
        zone_captures = self.plan_zone_captures(context, scene, walked)
        probe_captures = self.plan_probe_captures(context, scene, walked)
        captures = zone_captures + probe_captures + generated
        if parts is None:
            navigation = self.bind_cameras(context, scene, walked)
            walked = self.level_walk(walked, None, window)
            self.face_billboards(walked, None, window)
            self.place_layouts(walked, None, window)
            mirror_views = self._mirrors.plan_views(self.mirror_frame(context), scene, walked, None, window)
            planned = self.prepare_part(context, scene, walked, ViewRequest(window, navigation, main=True))
            self._mirrors.shade(planned, mirror_views)
            self._mirrors.shade(planned, [each for each in generated if each.of_frame])
            captures = captures + mirror_views
            self.plan_capture_shadows(context, walked, planned, zone_captures, probe_captures)
        else:
            if self.temporal_wanted(context):
                self.frame_state.note('temporal-views', 'quality.temporalAA resolves a window of one view: a window of several views or of layers is drawn without it')
            if (renderoptions.option_choice(context, 'occlusion.method') != 'off' or renderoptions.option_choice(context, 'reflections.method', renderoptions.Drawing(device=True)) != 'off'
                    or renderoptions.option_choice(context, 'gi.method', renderoptions.Drawing(device=True)) != 'off'):
                self.frame_state.note('screen-space-views', 'occlusion, reflections and gi correct a window of one view: '
                                                'a window of several views or of layers is drawn without them')
            planned = self.prepare_stack(context, scene, walked, parts, window, bound)
            self._mirrors.shade(planned, self._stack_mirrors)
            self._mirrors.shade(planned, [each for each in generated if each.of_frame])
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
        self.shapes.finish_build()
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

    def plan_generated(self, context: Any, scene: Any, walked: Any, parts: Optional[list[webgpuparts.Part]] = None) -> list['Planned']:
        """The plans of the generated textures the last frame asked for: six faces of a cube, or a picture, each.

        A texture is drawn when its shape asked for it a frame ago and its ``update`` makes it due
        (:class:`~OpenGLContext.passes.generatedtextures.GeneratedSchedule`), before anything else is drawn.
        """
        schedule = self.textures.schedule
        if schedule is None:
            return []
        plans: list[Planned] = []
        for node, paths in schedule.take():
            try:
                plans.extend(self.plan_capture(context, scene, walked, node, paths, parts))
            except Exception:  # noqa: BLE001 one texture's failure must not take the frame with it
                log.exception('the generated texture %r could not be drawn', node)
            schedule.finished(node)
        return plans

    def plan_capture(self, context: Any, scene: Any, walked: Any, node: Any, paths: list[Any],
                     parts: Optional[list[webgpuparts.Part]] = None) -> list['Planned']:
        """The plans that draw ``node``: its own scene (a ``RenderedTexture``'s) or the frame's, without the shapes in ``paths``.

        The frame's scene in a stack of layers is drawn in the layer navigation drives, as the GL pass draws it.
        """
        from OpenGLContext.multiview.viewpoints import camera_at  # noqa: PLC0415 kept with its use
        from OpenGLContext.multiview.views import View  # noqa: PLC0415 kept with its use
        from OpenGLContext.scenegraph import nodepath  # noqa: PLC0415 kept with its use

        target = self.textures.generated.get(node)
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
    def capture_steps(steps: list[Step]) -> list[Step]:
        """The colour passes of a generated texture's drawing: ``steps`` without the copy of the opaque picture that glass refracts.

        GL draws a transmissive surface in a generated texture as an opaque one, with no transmission (:meth:`mesh_draw` makes the
        draw so), so no copy of the picture is made for glass to refract.  The runs of blended draws are as the frame's: through the
        targets of order-independent transparency where the definition has it on.
        """
        kept: list[Step] = []
        for step in steps:
            if step.kind == 'backdrop':
                continue
            if step.kind == 'colour' and kept and kept[-1].kind == 'colour':
                kept[-1].draws.extend(step.draws)
            else:
                kept.append(Step(step.kind, list(step.draws)))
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
                      window: tuple[int, int], bound: Any) -> 'Planned':
        """The plans of the parts of a frame, bottom first, and the one navigation drives with ``stack`` set.

        ``walked`` and ``bound`` are what :meth:`stage_stack` answered.  The layout nodes are placed for the cameras of the parts
        that draw them, before any part is planned.
        """
        navigated = next((part for part in parts if part.navigated), parts[0])
        shadows_for = next((part for part in parts if part.fitted and part.navigated), navigated)
        self._stack_mirrors = self._mirrors.plan_views(self.mirror_frame(context), scene, walked, parts, window)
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
            self.shapes.level_nodes = frozenset(path[-1] for path in self._levelled)
            self._level_stamp.forget()
            for path in self._levelled:
                self._level_stamp.watch_path(path)
        self._levels.warm = self.frame_state.loading
        scale = 1.0 if self._temporal is None else float(self._temporal.driver.plan.effective_scale)
        scale *= self._quality.measure(self.context, 'quality.levelDetail')
        viewers = [lod.at_scale(viewer, scale) for viewer in viewers]
        if not self._levels.choose(walked.levelled, viewers, self._level_generation, ready=not self.shapes.unbuilt, motion=self._level_stamp.count):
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

    def prepare_part(self, context: Any, scene: Any, walked: Any, request: ViewRequest) -> 'Planned':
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

    def _prepare_part(self, context: Any, scene: Any, walked: Any, request: ViewRequest) -> 'Planned':
        device = self.frame_state.device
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
        chosen = renderoptions.option_choice(context, 'lighting')
        lighting.use(chosen)
        x3d_lit = lighting.scene_x3d_lit(scene, chosen)
        shaded = shading.frame_shading(context, scene)
        wire = {'point': 'point', 'wireframe': 'line'}.get(shaded)
        if part is not None and part.view.style.wireframe:
            wire = 'line'
        ambient = webgpuscene.scene_ambient(context, x3d_lit)
        lamps = [(node, path, None) for node, path in walked.lights]
        headlight = webgpuscene.has_headlight(len(lamps), x3d_lit, request.navigation, renderoptions.option_choice(context, 'headlight'))
        lights, slots = self._lamp_table.rows(walked.lights, headlight, model_view)
        shadowing = renderoptions.option_flag(context, 'shadows')
        facts = self.lamp_facts(lamps, slots)
        dedicated = facts.dedicated
        if self.frame_state.traced:
            webgpurayshadows.mark_sampled(lamps, slots, lights, dedicated)
        if main and shadowing:
            self._ray_mask = dedicated
        # A light whose ``global`` is false lights only the descendants of its parent: each draw is told the lights it is outside.
        projector_block, projector_scopes = self.projectors(device, walked)
        scopes = lightscope.ScopeMasks(facts.scoped + projector_scopes)
        self.follow_background(walked, x3d_lit)
        sky = self.environment(context, shown.document, bool(lamps), model_view, walked)
        environment_scope = self.environment_scopes(walked)
        glow = renderoptions.option_flag(context, 'bloom', renderoptions.Drawing(device=True))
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
        shapes = self.last_view = self.shapes.shape_draws(device, walked.shapes, view)
        draws, crowd_draws, crowd_casters, crowd_shapes = shapes.draws, shapes.crowd_draws, shapes.crowd_casters, shapes.crowd_shapes
        for layer, path in walked.layers:
            if not getattr(layer, 'drawsNothing', lambda: False)():
                shapes.node_shapes.append((layer, path, layer))
                shapes.bounded = shapes.bounded and self.statics.has_bounds(layer)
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
        lamp_maps = shadowing and not self.frame_state.traced
        emitted = self.emissive_lights(context, shapes,
                                       max(0, webgpushadow.MAX_SHADOW_LIGHTS - len(facts.casting)) if lamp_maps else 0)
        if emitted is not None:
            if lamp_maps:
                emitted = emitted.brightest_first()
            apart = self._quality.measure(context, 'lights.mergeDistance')
            if apart > 0.0:
                emitted = emitted.merged_beyond(np.linalg.inv(np.asarray(model_view, dtype=np.float64))[3, :3], apart)
        emitted_rows = None if emitted is None else emitted.rows(model_view, sampled=self.frame_state.traced)
        fogged = None
        if main and not request.capturing and webgpufog.supported(device):
            fogged = webgpufog.plan_for(context, device, walked, lights, headlight, self._ray_mask, lit_exposure, model_view, projection, clip_projection,
                                        more=emitted_rows, sky=webgpufog.sky_for(self._lit_by, walked), rays=self.frame_state.traced,
                                        halos=self._quality.number(context, 'fog.haloLights'))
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
            more=emitted_rows, select_from=renderoptions.option_integer(context, 'lights.sampleFrom'),
            on_device=webgpulightbin.supported(device))
        opaque: list[Draw] = []
        glass: list[Draw] = []
        blended: list[Draw] = []
        casters: list[Draw] = []
        water: list[Draw] = []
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
        planned_stored_casters = self.storing.stored_casters(shapes)
        opaque = crowd_draws + self.shapes.collapse(device, opaque, shapes.crowd_used + len(shapes.stored_slots)) + [run for run in stored_runs if not _lets_through(run)]
        glass.extend(run for run in stored_runs if run.glass)
        # A shape with a BlendMode or DepthMode is drawn after the rest, as the GL pass orders them.
        opaque.sort(key=_has_modes)
        if not shapes.node_shapes:
            self.layer_nodes.swarm_hold.clear()
            self.layer_nodes._node_swarms().form([])            # with no layer node the swarms still age
        node_frame = None if not shapes.node_shapes else webgpunodes.NodeFrame(
            device, np.asarray(model_view, dtype=np.float64), np.asarray(projection, dtype=np.float64),
            webgpuscene.cube_face_clip(projection) if part is not None and part.clip == 'flipped' else webgpuscene.webgpu_clip(clip_projection),
            lit_exposure, tonemapping.operator_code(shown.operator), tonemapping.color_space_code(shown.color_space) != 0,
            shown.document,
            fog if binding.current_path([p for _n, p in walked.fogs]) is not None else instancedgl.DEFAULT_FOG,
            size if resolved_at is None else resolved_at, mirrored=part is not None and part.clip == 'flipped', serial=self.frame_state.frames, hdr=bloom, lights=webgpulights.strongest_rows(lights, webgpuscene.LAYER_LIGHTS),
            window_height=target_size[1],
            origin=(0, 0) if part is None else (int(part.rect[0]), int(part.rect[1])), scopes=scopes, clips=self._clips, view=None if part is None else part.view,
            fog_bound=binding.current_path([p for _n, p in walked.fogs]) is not None, weather=self._weathered,
            sky_light=webgpuibl.mean_radiance(None if self._lit_by is None else self._lit_by.source))
        layered = self.layer_nodes.node_draws(device, node_frame, shapes.node_shapes) if node_frame is not None else []
        solid = sky_draws + opaque + [each for each in layered if not each.blended]
        blended.extend(each for each in layered if each.blended)
        blended.extend(self.storing.stored_through([run for run in stored_runs if run.blended], shapes.stored_slots, blended, model_view))
        blended.sort(key=lambda d: d.depth)
        planned = Planned(solid + glass + blended, frame_block)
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
        planned.ray_proxies = self._ray_scene.proxy_statics(walked, functools.partial(self.statics.static_for, device)) if walked.ray_proxies else []
        planned.stored_by_shape = self.storing.frame_entries[1] if self.storing.frame_entries is not None else {}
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
                                if (drawer := self.layer_nodes.drawer_of(device, node)) is not None and drawer.casts and shadowmath.casts_shadow(shape)]
        if self.frame_state.traced:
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
            self.frame_state.note('scatter', 'the device cannot render to %s: materials that scatter light beneath their surface are drawn without it'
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
        if screen_space or (main and self.frame_state.traced and not request.capturing):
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

    def plan_motion(self, planned: 'Planned', shapes: ViewShapes, model_view: np.ndarray, projection: np.ndarray) -> None:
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
        poses = [self.skin.pose_stamp(each.skin) for each in singles]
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
            made = Draw(draw.mesh, draw.block, draw.resources, draw.cull, draw.front_face, False, draw.depth,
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

    def stored_motion_draw(self, run: Draw, stored_slots: np.ndarray, camera: np.ndarray) -> Draw:
        """The motion pass's draw of the run ``run`` of shapes that moved lately: its records and indirect records are the colour pass's, and each
        instance has the model-view it had a frame ago, with ``camera`` the model-view of the camera of that frame."""
        assert run.members is not None
        slots = stored_slots[np.asarray(run.members, dtype=np.intp)]
        made = run.again()
        made.source, made.prepassed, made.dynamic = run, False, False
        made.before = webgpuscene.matrix_bytes(np.matmul(self._store.before(slots), np.asarray(camera, dtype=np.float64)))
        return made

    @staticmethod
    def instanced_motion_draw(group: Draw, then: np.ndarray, camera: np.ndarray, before: Optional[bytes] = None) -> Draw:
        """The motion pass's draw of the instanced draw ``group``: its records are the ones the colour pass reads, and each instance has the model-view it had a frame ago.

        ``then`` is the world transform each shape ``group`` stands for had a frame ago and ``camera`` the model-view of that frame.  ``before`` is
        the model-views as the records are, where the caller has worked them out with those of other groups.
        """
        assert group.movers is not None
        made = Draw(group.mesh, b'', group.resources, group.cull, group.front_face, False, group.depth,
                     kind='mesh', mapping=group.mapping, extras=group.extras)
        made.instanced, made.instances = True, group.instances
        made.skin, made.features = group.skin, group.features
        made.token, made.discards = group.token, group.discards
        made.source = group
        made.before = before if before is not None else webgpumotion.instance_bytes(group.movers, then, camera)
        return made


    def screen_space_options(self, context: Any) -> tuple[bool, bool, bool]:
        """Whether the frame being planned applies ``occlusion.method``, ``reflections.method`` and ``gi.method``: the option is on and the device can.

        An option the device cannot apply says why once and is drawn as off.
        """
        device = self.frame_state.device
        assert device is not None
        wanted = (renderoptions.option_choice(context, 'occlusion.method') != 'off' or self.traced_occlusion(context, device),
                  renderoptions.option_choice(context, 'reflections.method', renderoptions.Drawing(device=True)) != 'off' or self.traced_reflections(context, device),
                  renderoptions.option_choice(context, 'gi.method', renderoptions.Drawing(device=True)) != 'off' or self.traced_gi(context, device))
        reasons = (self._screen_space_reason, self._screen_space_reason or self._reflections_reason,
                   self._screen_space_reason or (self._reflections_reason if self.traced_gi(context, device) else None))
        names = (('ambient-occlusion', 'occlusion.method'), ('screen-space-reflections', 'reflections.method'),
                 ('screen-space-gi', 'gi.method'))
        for on, reason, (key, name) in zip(wanted, reasons, names):
            if on and reason is not None:
                self.frame_state.note(key, '%s is off: %s' % (name, reason))
        if not webgpurayreflections.supported(device) and renderoptions.option_choice(context, 'reflections.method', renderoptions.Drawing(device=True)) == 'rays':
            self.frame_state.note('ray-reflections', 'reflections.method rays is off: %s traces no rays over a table of textures' % (device.description,))
        if renderoptions.option_choice(context, 'gi.method', renderoptions.Drawing(device=True)) == 'rays' and not webgpurayreflections.supported(device):
            self.frame_state.note('ray-gi', 'gi.method rays is off: %s traces no rays over a table of textures' % (device.description,))
        if not device.ray_queries and renderoptions.option_choice(context, 'occlusion.method', renderoptions.Drawing(device=True)) == 'rays':
            self.frame_state.note('ray-occlusion', 'occlusion.method rays is off: %s traces no rays' % (device.description,))
        occlusion, reflections, bounce = (on and reason is None for on, reason in zip(wanted, reasons))
        return occlusion, reflections, bounce

    @staticmethod
    def temporal_wanted(context: Any) -> bool:
        """Whether the definition asks for ``quality.temporalAA``."""
        return renderoptions.option_choice(context, 'quality.temporalAA') in ('taa', 'taau')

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
        device = self.frame_state.device
        assert device is not None
        if self._temporal is None:
            if not self.temporal_wanted(context):
                return None
            self._temporal = webgputemporal.WebGPUTemporal(device, self.frame_state.note)
            self._temporal.readable = self.keeps_targets
        if self.frame_state.picking:
            if self.temporal_wanted(context):
                self.frame_state.note('temporal-picks', 'a frame with pointer events is drawn without quality.temporalAA')
            return None
        if platform is None:
            platform = getattr(context, 'getViewPlatform', lambda: None)()
        return self._temporal.begin(context, scene, platform, projection, model_view, window)

    def _temporal_bias(self) -> float:
        """The level-of-detail bias the frame's material maps are sampled with: log2 of ``quality.renderScale`` and ``quality.textureLodBias``."""
        assert self._temporal is not None
        return float(self._temporal.driver.mip_bias)


    def local_sources(self, walked: Any) -> Optional[tuple[Any, Any, Any, bool]]:
        """The LocalFogs, ClipPlanes, light grid and zones a part's draws are given, or None where the part has none of them."""
        from OpenGLContext.scenegraph import lightgrid  # noqa: PLC0415 kept with its use

        fogs = localfog.local_fogs(walked.local_fogs)
        self._clips = self._clips.following(walked.clip_planes)
        grid = lightgrid.bound_grid(walked.light_grids)
        if self._zones.place(walked.zones, self._zone_stamp) and self._zone_layers is not None:
            self._zone_layers.keep(self._zones.zones)
        if not fogs and not self._clips and grid is None and not self._zones.active and not self._mirrors.reading:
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
            self.forget_bindings()
        held = self._projector_pictures[slot]
        if held is not None and held[0] is node and held[1] is texels:
            return
        self._projector_images.write(webgpuscene.blit_linear(texels, webgpulayers.PICTURE_SIZE), layer=slot)
        self._projector_pictures[slot] = (node, texels)

    def projector_texture(self, device: Device) -> Texture:
        """The array of the projectors' pictures, or a one-texel stand-in while no projector has cast."""
        return self._projector_images if self._projector_images is not None else self.textures.white_array(device)

    def _lighting_of(self, planned: Planned) -> Callable[[], Optional[tuple[bytes, Buffer, Buffer]]]:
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

    def plan_steps(self, solid: list[Draw], glass: list[Draw], blended: list[Draw], apart: bool = False) -> list[Step]:
        """The colour passes that draw a frame: ``solid`` first, then the glass, then the blended draws.

        Glass that refracts the opaque picture is drawn after a copy of it.  The blended draws are
        runs of weighted ones, which go through the targets of order-independent transparency where the
        definition has it on, and of ones that blend in order; a draw that blends in order after a
        weighted run is drawn over its composite.  The steps that draw glass and blended surfaces are marked
        ``through``; with ``apart`` they are kept out of the solid step, so that a frame can draw them later.
        """
        steps = [Step('colour', solid)]

        def add(kind: str, draws: list[Draw]) -> None:
            if kind in ('colour', 'sampled') and steps[-1].kind == kind and not (apart and len(steps) == 1):
                steps[-1].draws.extend(draws)
            else:
                steps.append(Step(kind, list(draws), through=True))

        def add_in_order(draws: list[Draw]) -> None:
            # The draws that sample the depth buffer are drawn in passes of their own, which hold it read-only.
            for reads, first, end in webgpuoit.runs_of([d.reads_depth for d in draws]):
                add('sampled' if reads else 'colour', draws[first:end])

        if glass:
            if self.statics.transmission_mode() == 'full':
                add('backdrop', [])
            add('colour', glass)
        if blended and oit_enabled(self.context):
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
    def pick_draws(draws: list[Draw], offset: int = 0) -> tuple[list[Draw], list[Any]]:
        """The draws of the pick target and the table of paths their ids name, from the frame's shape draws and its layer nodes' draws.

        A layer node that can be picked (:attr:`~OpenGLContext.passes.webgpunodes.NodeDraw.pick`) draws itself with its place in the table as its id.
        Each mesh is drawn on its own, not as part of an instanced group, with its place in the
        table (from 1, after the ``offset`` paths of the parts drawn before it) as its first instance, which the shader writes as its id.  A shape of placements is
        drawn at each, all under its one id.  A shape that cannot be picked is drawn with the id 0, and
        hides what is behind it.
        """
        picks: list[Draw] = []
        paths: list[Any] = []
        for draw in draws:
            if draw.kind == 'node':
                if draw.pick_node is not None and draw.pickable and not draw.shadow_node:
                    paths.append(draw.path)
                    picked = Draw(None, b'', None, 'none', 'ccw', False, draw.depth, kind='node')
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
                made = Draw(draw.mesh, webgpuscene.with_pick_id(block, ident), None, 'none', 'ccw', False,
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
                made = Draw(draw.mesh, block, draw.resources, draw.cull, draw.front_face, False, draw.depth,
                             kind='mesh', mapping=draw.mapping, extras=draw.extras)
                made.skin = draw.skin
                made.features = draw.features
                made.pick, made.first_instance = True, offset + len(paths) if draw.pickable else webgpupick.NOTHING
                picks.append(made)
        return picks, paths

    def plan_shadows(self, planned: 'Planned', context: Any, walked: Any, lamps: list,
                     projection: np.ndarray, model_view: np.ndarray, size: tuple[int, int]) -> None:
        """Work out the shadow maps of the frame and the draws that fill them; none where shadows are off.

        A map whose light, casters and size are those it was last drawn from is not drawn again (:class:`~OpenGLContext.passes.webgpushadow.ShadowMemory`),
        and a frame whose lights, casters, camera and settings are those of the frame before fits and culls nothing.
        """
        memory = self._shadow_memory
        if not renderoptions.option_flag(context, 'shadows'):
            memory.unshadowed()
            return
        planned.lamps = lamps
        planned.map_casters, planned.map_crowd_casters = planned.loose_casters + planned.stored_casters, planned.crowd_casters
        stored_cast = planned.stored_casters
        loose_cast = planned.loose_casters
        if self.frame_state.traced:
            # Surfaces trace the casters rays meet, and read maps of the rest; no layer node's draw samples a map.  The shapes the
            # static store holds are triangles where their arrays put them, which rays meet unless they say they are not in the ray scene.
            loose_cast = [draw for draw in planned.loose_casters if not rays_meet(draw) and not draw.proxied]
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
        soft = renderoptions.option_flag(context, 'shadowsSoft')
        distance = renderoptions.option_number(context, 'shadowDistance')
        reads = self.source_reads(context)
        settings = (resolution, cascades, soft, distance, self.frame_state.instancing_enabled(), self.frame_state.instance_minimum(), reads)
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

        policy = webgpushadow.map_policy(traced=self.frame_state.traced, node_casters=bool(planned.node_casters))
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

    def cast_figures(self, stored: list[Draw]) -> CastFigures:
        """``stored``, the draws of what the static store's shapes cast, split into the posed figures and the rest; kept while the list is the one a kept walk holds."""
        held = self._cast_figures
        if held is None or held.casters is not stored:
            held = self._cast_figures = CastFigures(stored)
        return held

    def stored_map_casters(self, casters: list[Draw], figures: bool) -> list[Draw]:
        """The casters of the static store, ``casters``, that rays do not meet and no proxy stands for: what a traced frame's maps hold of them.
        Where ``figures`` is true the figures posed in the ray scene (:attr:`Draw.posed_rays`) are met by rays as well.

        A caster's ``rays``, ``posed_rays`` and ``proxied`` are those of its entry, so the answer is kept while the list is the one a kept walk holds.
        """
        held = self._stored_map_casters
        if held is None or held[0] is not casters or held[1] != figures:
            held = self._stored_map_casters = (
                casters, figures, [draw for draw in casters if not draw.rays and not draw.proxied and not (figures and draw.posed_rays)])
        return held[2]

    def stored_token(self, plan: 'Planned', name: str, wanted: Callable[[Any], Any]) -> tuple[int, ...]:
        """The identities of the entries of ``plan`` that ``wanted`` is true of: kept with the walk the entries were found by while it answers frames, else made."""
        walk = plan.kept_walk()
        if walk is not None:
            return walk.token(name, self._store.generation, wanted)
        stored = plan.stored
        return tuple(itertools.compress(map(id, stored), map(wanted, stored)))  # noqa: OGC131 the plan holds the entries

    def moving_entries(self, plan: 'Planned') -> list[webgpustore.Entry]:
        """The entries of ``plan`` that moved lately, in the order of their columns."""
        walk = plan.kept_walk()
        if walk is not None:
            return walk.among('moving', self._store.generation, self._store.dynamic_entries)
        return sorted((entry for entry in plan.stored if entry.dynamic), key=operator.attrgetter('slot'))

    def posed_entries(self, plan: 'Planned') -> list[webgpustore.Entry]:
        """The entries of ``plan`` that are skinned figures (:attr:`~OpenGLContext.passes.webgpustore.Entry.posed`)."""
        walk = plan.kept_walk()
        if walk is not None:
            return walk.among('posed', self._store.generation, self._store.posed_entries)
        return [entry for entry in plan.stored if entry.posed]

    def ray_figures(self, plan: 'Planned') -> list[webgpustore.Entry]:
        """The figures of ``plan`` that are posed in its ray scene (:func:`traced_figure`)."""
        walk = plan.kept_walk()
        if walk is not None:
            store = self._store
            return walk.among('traced', store.generation, lambda: filter(traced_figure, store.posed_entries()))
        return [entry for entry in plan.stored if traced_figure(entry)]

    def stored_caster_arrays(self, plan: 'Planned') -> Optional[tuple[np.ndarray, np.ndarray]]:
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
                held_figures.local[stale] = np.asarray(self.skin.posed_boxes([held_figures.skins[row] for row in stale.tolist()]))
                held_figures.versions[stale] = versions[stale]
            figures = webgpushadow.box_arrays([webgpuscene.world_corners(held_figures.local, self._store.worlds_at(held_figures.slots))])
        return webgpushadow.join_arrays(held[1], webgpushadow.entry_arrays(plain) if plain else None, figures)

    def make_caster_arrays(self, context: Any, walked: Any, planned: 'Planned', made: webgpushadow.CasterSet,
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
                    webgpushadow.caster_arrays(webgpushadow.caster_records([*loose, *planned.layer_casters], TextMode(context)), crowd_boxes(),
                                               rows=self._caster_rows))

    def plan_capture_shadows(self, context: Any, walked: Any, planned: 'Planned', zones: list['Planned'], probes: list['Planned']) -> None:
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
                or not renderoptions.option_flag(context, 'shadows')
                or not (planned.map_casters or planned.node_casters or planned.map_crowd_casters)):
            return
        for name, captures in (('zones', zones), ('probes', probes)):
            if captures:
                self.plan_capture_maps(context, walked, planned, facts, name, captures)

    def plan_capture_maps(self, context: Any, walked: Any, planned: 'Planned', facts: '_LampFacts', name: str, captures: list['Planned']) -> None:
        """The maps the ``captures`` of one kind (``name``) read (:meth:`plan_capture_shadows`)."""
        device = self.frame_state.device
        assert device is not None
        boxes: list[list[np.ndarray]] = []

        def crowd_boxes() -> list[np.ndarray]:
            if not boxes:
                boxes.append(webgpuscene.world_corners_of([(each.local(), each.worlds) for each in planned.map_crowd_casters]))
            return boxes[0]

        made = planned.shadow_pending[2] if planned.shadow_pending is not None else webgpushadow.CasterSet(self.shadow_casters(planned))
        policy = webgpushadow.map_policy(traced=self.frame_state.traced, node_casters=bool(planned.node_casters))
        self.make_caster_arrays(context, walked, planned, made, crowd_boxes, policy)
        centres = np.array([self.capture_centre(each) for each in captures], dtype=np.float64)
        middle = centres.mean(axis=0)
        plan = webgpushadow.plan_shadows(
            planned.lamps, (), np.identity(4), np.identity(4), arrays=made.arrays,
            needed=made.arrays[1] if policy.reach_only and made.arrays is not None else None, candidates=facts.casting_at,
            resolution=facts.resolution, cascades=self.shadow_cascades(context),
            soft=renderoptions.option_flag(context, 'shadowsSoft'),
            distance=renderoptions.option_number(context, 'shadowDistance'), around=(middle, float(np.linalg.norm(centres - middle, axis=1).max())))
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
    def capture_centre(plan: 'Planned') -> np.ndarray:
        """The point in the world a capture's plan looks from."""
        assert plan.model_view is not None
        return np.asarray(np.linalg.inv(np.asarray(plan.model_view, dtype=np.float64))[3, :3])

    @staticmethod
    def source_reads(context: Any) -> int:
        """The reads of a lamp's map across its source (``shadowing.sourceReads``)."""
        return renderoptions.option_integer(context, 'shadowing.sourceReads')

    def shadow_cascades(self, context: Any) -> int:
        """The cascades of a directional light this frame: the definition's ``shadowCascades`` where it names a count, else the frame rate's (:class:`~OpenGLContext.passes.shadowcascades.CascadeCount`).

        The frame rate may add a second cascade; the GL pass adds a third and a fourth where the device says it has the memory, which a WebGPU device does not say.
        """
        pinned = renderoptions.option_integer(context, 'shadowCascades', renderoptions.Drawing(device=True))
        if pinned:
            return max(1, min(pinned, webgpushadow.MAX_CASCADES))
        counter = getattr(context, 'frameCounter', None)
        return self._cascade_count.next(counter.recentFps() if counter is not None else 0.0, webgpushadow.DEFAULT_CASCADES)

    def shadow_textures(self, plan: webgpushadow.ShadowPlan) -> tuple[Texture, Texture]:
        """The depth array of the plan's maps and the one of its cubes, made where they are not there."""
        device = self.frame_state.device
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

    def shadow_casters(self, planned: 'Planned') -> webgpushadow.MapInputs:
        """What the frame's shadows are cast from: each caster's mesh, world and pose, the crowds, and each layer node's own key."""
        objects: list[Any] = []
        values: list[Any] = [shapestate.generation(), self.frame_state.instancing_enabled(), self.frame_state.instance_minimum(), self.frame_state.traced]
        dynamic = False
        split = planned.cast_figures
        assert split is not None, 'the maps are planned after the casters are split'
        if split.figures:
            # The store's figures by the world each one's column holds and the count of each pose.
            values += (self.skin.posed_stamp, self._store.worlds_at(split.slots).tobytes(), SKIN_STATE.versions[split.skin_slots].tobytes())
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

    def shadow_layer_draws(self, planned: 'Planned', plan: webgpushadow.ShadowPlan, crowd_boxes: Callable[[], list[np.ndarray]],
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
        device = self.frame_state.device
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
                        drawn.append(CasterRun(columns, found, stride))
            if streams:
                drawn += [_stream_shadow_draw(d, np.dot(world_of(d), view)) for d, seen in zip(
                    streams, webgpushadow.inside_frustum(stream_boxes, view, layer.projection)) if seen]
            for drawer, path in planned.node_casters:
                drawn += self.layer_nodes.node_shadow_draws(drawer, path, planned.node_frame, view, clip, plan.cube_resolution if faces else plan.resolution)

    def shadow_casting(self, planned: 'Planned', crowd_boxes: list[np.ndarray]) -> tuple:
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
        groups: list[tuple[Any, list[Draw]]] = []
        if self.frame_state.instancing_enabled():
            groups, casters = webgpuscene.caster_groups(casters, self.frame_state.instance_minimum())
        # A caster that draws alone is drawn at each of its placements, a skinned or clipped or waved shape of an InstancedShape included.
        casters = [*casters, *alone]
        placed = [(each, world) for each in casters for world in placed_worlds(each)]
        # Each batch of instanced casters: its mesh, the worlds, first joints and world boxes of its instances, and a geometry that poses it.
        batches: list[tuple[Mesh, np.ndarray, Optional[np.ndarray], np.ndarray, Any]] = []
        clear_batches: list[np.ndarray] = []
        for mesh, members in groups:
            each_worlds = [np.asarray(placed_worlds(d)).reshape(-1, 4, 4) for d in members]
            clear_batches.append(np.repeat([_lets_through(d) for d in members], [len(each) for each in each_worlds]))
            worlds = np.concatenate(each_worlds)
            if members[0].skin is None:
                batches.append((mesh, worlds, None, webgpuscene.world_corners(mesh.corners(), worlds), None))
                continue
            # Figures of one build are posed from ranges of their own: each instance carries its figure's first joint and box.
            counts = [len(each) for each in each_worlds]
            batches.append((mesh, worlds, np.repeat([webgpuskin.scope_joint(d.tail) for d in members], counts),
                            webgpuscene.world_corners(np.repeat(self.skin.posed_boxes([d.skin for d in members]), counts, axis=0), worlds),
                            members[0].skin))
        # A posed figure that is a crowd of one is a single caster: one draw of a map's set of them records it with the others, where a batch is a draw of its own.
        lone: list[tuple[CasterBatch, np.ndarray]] = []
        for each, box in zip(planned.map_crowd_casters, crowd_boxes, strict=True):
            if each.skin is not None and each.joints is not None and len(each.worlds) == 1:
                lone.append((each, box[0]))
            else:
                batches.append((each.mesh, each.worlds, each.joints, box, each.skin))
                clear_batches.append(np.zeros(len(each.worlds), dtype=bool))
        single_worlds = np.asarray([world for _each, world in placed]).reshape(-1, 4, 4)
        single_boxes = webgpuscene.world_corners(
            np.asarray([webgpustate.raised(d.mesh.corners(), d.reach) if d.reach else d.mesh.corners() if d.skin is None
                        else self.skin.posed_box(d.skin) for d, _world in placed]).reshape(-1, 8, 3), single_worlds)
        stream_boxes = webgpuscene.world_corners(
            np.asarray([d.mesh.corners() for d in streams]).reshape(-1, 8, 3),
            np.asarray([world_of(d) for d in streams]).reshape(-1, 4, 4))
        # What a map draws of a caster is its mesh in the light's view, which a posed, clipped or waved one reads the rest of its block from: the draws
        # that differ in nothing else are one template.
        templates: dict[tuple, Draw] = {}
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
                posed = Draw(each.mesh, b'', None, 'none', 'ccw', False, 0.0, kind='mesh')
                posed.skin = each.skin
                template = templates[key] = _shadow_draw(posed, b'')
            rows.append((template, key, each.worlds[0], box, tail))
        others = webgpucasters.CasterColumns.of(rows, batches)
        others.clear = np.concatenate([np.array([_lets_through(d) for d, _world in placed] + [False] * len(lone), dtype=bool), *clear_batches])
        column_sets = [steady, others]
        if figures.figures:
            column_sets.append(self.figure_casters(figures))
        return streams, column_sets, stream_boxes

    def figure_casters(self, split: CastFigures) -> webgpucasters.CasterColumns:
        """The casters of the static store's posed figures (``split.figures``) as columns: one template for each mesh, the first joint of each figure's range, its world and the box of
        its pose.

        The columns are made again where the figures or the palette's ranges change (:meth:`pose_stored` gives each caster its first joint then), and a frame
        writes their worlds and boxes into them in place, the worlds from the store's columns: the box of a figure in its own space is made again where its pose's ``skin_version`` changed.
        """
        held = self._figure_casters
        figures = split.figures
        if held is None or held.stamp != self.skin.posed_stamp or held.casters is not figures:
            templates: dict[Any, Draw] = {}
            rows = []
            for d in figures:
                key = (d.mesh, True, False, False)
                template = templates.get(key)
                if template is None:
                    template = templates[key] = _shadow_draw(d, b'')
                rows.append((template, key, world_of(d), np.zeros((8, 3)), d.tail))
            held = _FigureCasters(figures, self.skin.posed_stamp, webgpucasters.CasterColumns.of(rows), np.full(len(figures), -1, dtype=np.int64),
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

    def steady_casters(self, plain: list[Draw]) -> tuple[webgpucasters.CasterColumns, list[Draw]]:
        """The columns of those of the casters ``plain`` (a mesh at a place, or at each of its placements) that have stood still for :data:`STILL_FRAMES` frames, and the others.

        The columns are kept while the same meshes are at the same places and instancing is as it was.  A caster placed again has another world array (a path's matrix is the
        same object until it changes), and from then on is one of the casters answered second, made into columns with the frame's moving casters, until it has stood still
        for the frames again.  Placements are compared by what they hold, since the array of a shape's may be another each frame or be edited in place.  The columns are made again where a caster joins or leaves them, so a car that drives past does not make them again each frame.
        """
        settings = (self.frame_state.instancing_enabled(), self.frame_state.instance_minimum())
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

    def steady_columns(self, steady: list[Draw], settings: tuple[bool, int]) -> webgpucasters.CasterColumns:
        """The shadow columns of the casters ``steady``: those of a mesh that at least ``settings[1]`` share are batches where instancing is on, the rest one row each.

        A caster of placements is a row for each.
        """
        groups: list[tuple[Any, list[Draw]]] = []
        singles = steady
        if settings[0]:
            groups, singles = webgpuscene.caster_groups(steady, settings[1])
        batches = []
        clear: list[bool] = []
        for mesh, members in groups:
            each_worlds = [np.asarray(placed_worlds(d)).reshape(-1, 4, 4) for d in members]
            stacked = np.concatenate(each_worlds)
            batches.append((mesh, stacked, None, webgpuscene.world_corners(mesh.corners(), stacked), None))
            for d, worlds in zip(members, each_worlds, strict=True):
                clear.extend([_lets_through(d)] * len(worlds))
        placed = [(d, world) for d in singles for world in placed_worlds(d)]
        boxes = webgpuscene.world_corners(np.asarray([d.mesh.corners() for d, _world in placed]).reshape(-1, 8, 3),
                                          np.asarray([world for _d, world in placed]).reshape(-1, 4, 4))
        templates: dict[Any, Draw] = {}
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

        device = self.frame_state.device
        assert device is not None
        requested = renderoptions.option_choice(context, 'ibl')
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
        intensity = renderoptions.option_number(context, 'iblIntensity')
        studio = renderoptions.option_number(context, 'iblStudioFill')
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
        device = self.frame_state.device
        assert device is not None
        path = next((found for node, found in walked.image_lights
                     if getattr(node, 'generatedSource', None) is not None and node.generatedSource() is generated), None)
        studio = webgpuibl.EnvironmentSource('studio', ('studio',))
        if path is None:
            return studio
        target = self.textures.generated_target(device, generated, None)
        if self.textures.generated_schedule().request(generated, path):
            self.frame_state.request_redraw()
        drawn = self.textures.generated_schedule().drawn(generated)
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
                self.frame_state.request_redraw()
                return held
            self._probe_build = None
            built = self.fill_layers(device, made)
        except Exception:  # noqa: BLE001 a probe that cannot be built leaves the frame lit by the analytic sky
            log.exception('the environment probe could not be built on %s; the analytic sky stands in', device.api)
            self._probe_build = None
            self._probe_failed = source
            return None
        self._probe = built
        self.forget_bindings()
        return built

    def environment_probe(self, device: Device, probe: Optional[webgpuibl.Probe]) -> tuple[Texture, Texture, Texture, Sampler]:
        """The irradiance and specular cubes, the BRDF table and the sampler of ``probe``, or one-texel stand-ins where there is none."""
        if probe is not None:
            return probe.irradiance, probe.prefilter, probe.brdf, probe.sampler
        if self._no_probe is None:
            self._no_probe = webgpuibl.dummy_probe_textures(device)
            self.forget_bindings()
        if 'environment' not in self.textures.samplers:
            self.textures.samplers['environment'] = device.create_sampler(filter='linear', wrap='clamp')
        return self._no_probe[0], self._no_probe[0], self._no_probe[1], self.textures.samplers['environment']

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
        loading = self.frame_state.loading and bool(walked.shapes)
        if not loading and (grid.state.recaptured(self._probe_paths) or grid.captures.waiting):
            if grid.update(context, scene, self._probe_paths, generation=structure, shape_states=shapestate.generation(),
                           moved=self.shapes_moved(walked, structure), lights=[path for _node, path in walked.lights],
                           glow_cutoff=self.lamp_threshold(context), deferred=self.shapes.deferred_shapes):
                self.frame_state.request_redraw()
        grid.place(context, self._probe_paths)
        if grid.buffers.generation != held:
            self.forget_bindings()

    def shapes_moved(self, walked: Any, structure: Any) -> bool:
        """Whether a transform over a shape was set since the last call, which the probes' captures would see."""
        if self._probe_watched != structure:
            self._probe_watched = structure
            self._probe_stamp.forget()
            for _shape, path in walked.shapes:
                self._probe_stamp.watch_path(path)
        seen, self._probe_seen = self._probe_seen, self._probe_stamp.count
        return seen != self._probe_stamp.count

    def plan_probe_captures(self, context: Any, scene: Any, walked: Any) -> list['Planned']:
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
        plans: list[Planned] = []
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
                plan.steps = [Step('colour', [draw for draw in plan.draws if not draw.blended and not draw.glass])]
                plan.capture = (request, target, face)
                plan.hdr = True
                plans.append(plan)
            grid.captures.drawn(request, len(faces), (near, far), exposure, time.perf_counter() - began)
        return plans

    def scatter_sample_buffer(self, device: Device) -> Buffer:
        """The uniform of the offsets the scatter buffer is read at, made once."""
        if self._scatter_samples is None:
            self._scatter_samples = device.create_buffer(BufferUsage.UNIFORM, data=webgpuscatter.samples_block())
            self.forget_bindings()
        return self._scatter_samples

    def backdrop_texture(self, device: Device, reads: PassReads) -> Texture:
        """The picture a transmissive draw refracts in a pass that reads ``reads``, or a one-texel stand-in."""
        if reads.backdrop is not None:
            return reads.backdrop
        if self._no_backdrop is None:
            self._no_backdrop = device.create_texture(
                1, 1, webgpuglass.BACKDROP_FORMAT, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
            self.forget_bindings()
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
                         exposure: float) -> list[Draw]:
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
        draws: list[Draw] = []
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
            self.frame_state.note('background:%s' % type(node).__name__, '%s is not drawn on WebGPU' % type(node).__name__)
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

    def gradient_draw(self, device: Device, node: Any, placed: np.ndarray) -> Optional[Draw]:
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
            held = self._skies[node] = (colours.copy(), Mesh(device, None, (data, len(positions), corners)))
        block = webgpuscene.pack_object(placed, _PLAIN_FACTORS, opacity, 0, False)
        return Draw(held[1], block, None, 'none', 'ccw', opacity < 1.0, 0.0, background=True)

    def face_draws(self, device: Device, node: Any, placed: np.ndarray) -> list[Draw]:
        """A draw for each side of a Background that has an image, blended over what is drawn before it."""
        from OpenGLContext.scenegraph import cubebackground  # noqa: PLC0415 the background module imports GL

        layout = str(getattr(node, 'faceLayout', 'X3D'))
        sides = [getattr(node, name) for name in cubebackground.FACES]
        pictures = tuple(getattr(side, 'image', None) if cubebackground.has_image(side) else None for side in sides)
        held = self._faces.get(node)
        if held is None or held[0] != layout or any(a is not b for a, b in zip(held[1], pictures)):
            made: list[tuple[Mesh, Resources]] = []
            state = webgpuscene.SamplerState('linear', 'linear', 'linear', 'clamp', 'clamp', True)
            sampler = self.textures.sampler_for(device, state)
            for name, side, picture in zip(cubebackground.FACES, sides, pictures):
                texels = webgpuscene.texture_texels(side) if picture is not None else None
                if texels is None:
                    continue
                mesh = Mesh(device, None, (webgpuscene.face_vertices(name, layout), 4, webgpuscene.FACE_INDICES))
                texture = self.textures.upload_texture(device, texels, True)
                made.append((mesh, self.textures.resources_for(device, {'baseColor': Map(texture, sampler)})))
            held = self._faces[node] = (layout, pictures, made)
        block = webgpuscene.pack_object(placed, _PLAIN_FACTORS, 1.0, webgpuscene.MAP_BITS['baseColor'], False)
        mapping = webgpuscene.mapping_bytes(texturemapping.IDENTITY)
        return [Draw(mesh, block, resources, 'none', 'ccw', True, 0.0, kind='face', mapping=mapping)
                for mesh, resources in held[2]]

    def panorama_draw(self, device: Device, node: Any, placed: np.ndarray, exposure: float) -> Optional[Draw]:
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
            sampler = self.textures.sampler_for(device, webgpuscene.SamplerState('linear', 'linear', 'linear', 'repeat', 'clamp', False))
            mesh = Mesh(device, None, (webgpuscene.SKYBOX_POSITIONS.tobytes(), 8, webgpuscene.SKYBOX_INDICES))
            held = self._panoramas[node] = (
                radiance, mesh, self.textures.resources_for(device, {'baseColor': Map(texture, sampler)}))
        scale = float(node._effective_exposure(TextMode(self.context))) * exposure
        block = (webgpuscene.matrix_bytes(placed) + webgpuscene.normal_matrix_bytes(placed)
                 + webgpuscene.panorama_tail(scale))
        mapping = webgpuscene.mapping_bytes(texturemapping.IDENTITY)
        return Draw(held[1], block, held[2], 'none', 'ccw', False, 0.0, kind='panorama', mapping=mapping)


    def note_loading(self, planned: 'Planned') -> None:
        """Tell :class:`~OpenGLContext.passes.firstload.FirstLoad` whether the traced frame ``planned`` had all of its scene."""
        main = (planned.stack or [planned])[0]
        if main.stored or main.draws_of_shapes or main.loose_casters:
            self._first_load.drawn(not self.frame_state.loading and not self.unmade())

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
        self._sample_origin = self.frame_state.frames


    def rendered_size(self, window: tuple[int, int]) -> tuple[int, int]:
        """The size a frame of a window ``window`` pixels is drawn at: ``quality.renderScale`` of it where ``quality.temporalAA`` upscales."""
        if renderoptions.option_choice(self.context, 'quality.temporalAA') != 'taau':
            return window
        scale = (renderoptions.option_number(self.context, 'quality.renderScale') if self._temporal is None
                 else self._temporal.driver.plan.effective_scale)
        return temporalaa.scaled_size(window, min(1.0, max(temporalaa.MIN_SCALE, scale)))

    def navigation_of(self, walked: Any) -> Any:
        """The NavigationInfo bound in ``walked``, whose headlight a drawing of the scene takes."""
        path = binding.current_path(list(walked.navigations))
        return None if path is None else path[-1]

    def mirror_frame(self, context: Any) -> devicemirrors.MirrorFrame:
        """What the mirror views of this frame are planned from."""
        assert self.frame_state.device is not None
        return devicemirrors.MirrorFrame(context, self.frame_state.device, self._zones, self.frame_state.traced, self._water_traced, self._mirrors_traced)

    def prepare_reflected(self, context: Any, scene: Any, walked: Any, part: webgpuparts.Part, size: tuple[int, int],
                          seen_in: Any) -> 'Planned':
        """The plan of the shapes a mirror's camera sees: ``part`` of the scene, drawn as linear HDR into a picture ``size`` pixels."""
        visible = self._part_state.restrict(walked, part)
        return self.prepare_part(context, scene, visible, ViewRequest(
            size, self.navigation_of(walked), part, capturing=True, capture_hdr=True, seen_in=seen_in, shadows=False, reads_shadows=False))

    def forget_bindings(self) -> None:
        """Drop the bind groups, which name the textures they were made with."""
        self._pipelines.groups.clear()

    def report(self) -> PassReport:
        """What the pass has made and holds now."""
        made = {
            'ambient_occlusion': self._occlusion, 'backdrop': self._backdrop, 'motion': self._motion, 'oit': self._oit, 'pick': self._pick,
            'probe': self._probe, 'scatter': self._scatter, 'screen_apply': self._screen_apply, 'screen_space_gi': self._bounce,
            'screen_space_reflections': self._reflections, 'shadow_cubes': self._cubes, 'shadow_maps': self._maps, 'temporal': self._temporal,
        }
        return PassReport(
            stages=frozenset(name for name, held in made.items() if held is not None),
            meshes=len(self.statics.meshes), textures=len(self.textures.uploads), pipelines=len(self._pipelines.made), bind_groups=len(self._pipelines.groups),
            states=len(self._states), zone_states=len(self._zone_states), mirror_states=len(self._mirror_states),
            picks_in_flight=len(self._pick_batches), crowd_groups=len(self.crowds.rows.groups), crowd_members=len(self.crowds.rows.members),
            traced=self.frame_state.traced, loading=self.frame_state.loading)

    @property
    def recorder(self) -> DevicePipelines:
        """What makes the pipelines of the device and records draws with them."""
        return self._pipelines

    @property
    def frame_number(self) -> int:
        """The number of the frame being drawn."""
        return self.frame_state.frames

    @property
    def layers_bound(self) -> bool:
        """Whether the device can bind the textures of the material layers in the lit fragment stage."""
        return self.statics.layers_bound

    @property
    def depth_loads(self) -> bool:
        """Whether the device reads a depth texture texel by texel."""
        return self._depth_loads

    def draw_sources(self) -> DrawSources:
        """The buffers and tables of the frame being drawn that its draws bind."""
        return DrawSources(
            self._frame_buffer, self._shadow_buffer, self._objects, self._instances, self._caster_views, self._indirect, self._mappings,
            self._state_buffer, self._zone_buffer, self._mirror_buffer, self.skin.palette, self._motion_buffers, self._light_store, self._rays,
            self.statics.map_table, self._mirrors, self._frame_stride, self._shadow_stride, self.frame_state.frames)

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
            self.frame_state.request_redraw()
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
            self.frame_state.request_redraw()
        layer = layers.schedule.layer(light)
        return zonelayers.SCENE_PROBE if layer is None else float(layer)

    def grow_probe(self, wanted: int) -> None:
        """Make the probe again with arrays of room for ``wanted`` cubes, and fill each layer from what it was filled from."""
        device = self.frame_state.device
        probe = self._probe
        if device is None or probe is None:
            return
        self._probe_capacity = max(self._probe_capacity, webgpuzones.capacity_for(wanted))
        if probe.layers >= self._probe_capacity:
            return
        self._probe = self.fill_layers(device, webgpuibl.build_probe(device, probe.source, self._probe_capacity))
        self._lit_by = self._probe
        self.forget_bindings()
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
        device = self.frame_state.device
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

    def plan_zone_captures(self, context: Any, scene: Any, walked: Any) -> list['Planned']:
        """This frame's share of the zone captures: the faces of the nearest capturing zone's cube, drawn before the frame as linear HDR.

        A zone is captured as GL captures it (:class:`~OpenGLContext.passes.zoneprobes.CaptureSchedule`): twice when something it lights is first drawn and once
        more when the camera is first inside it, the first time with no environment of its own and each later one lit by the capture
        before.  The cube is convolved into the zone's layer of the probe after its last face (``Planned.convolve``).
        """
        from OpenGLContext.multiview.views import View  # noqa: PLC0415 kept with its use
        from OpenGLContext.passes import shadowmath  # noqa: PLC0415 kept with its use
        from OpenGLContext.windowsystem.devicewindow import DEPTH_FORMAT  # noqa: PLC0415 kept with its use

        layers = self._zone_layers
        device = self.frame_state.device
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
        plans: list[Planned] = []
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
                plan.steps = [Step('colour', [draw for draw in plan.draws if not draw.blended and not draw.glass])]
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
        self.frame_state.request_redraw()
        return plans

    def zone_capture_faces(self) -> int:
        """How many faces of a zone's cube may be drawn in one frame: the context's ``zoneCaptureFaces``, else ``OPENGLCONTEXT_ZONE_CAPTURE_FACES``, else 6."""

        return max(1, min(6, renderoptions.option_integer(self.context, 'zoneCaptureFaces')))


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
            self.forget_bindings()
        return self._backdrop


    @staticmethod
    def lamp_threshold(context: Any) -> float:
        """The emissive channel from which a shape gives lamps (``lights.emissive``), 0 where the option is off."""
        return glowlights.lamp_threshold(context)

    def emissive_lights(self, context: Any, shapes: ViewShapes, budget: int = 0) -> Optional[webgpuemitters.Emitters]:
        """The lights of the shapes that glow (``lights.emissive``): those the static store holds, from its columns, and the frame's other opaque meshes, among them the shapes drawn as instances.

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

    def upload_lights(self, device: Device, stack: list['Planned']) -> None:
        """Write the lights and tile lists of ``stack``'s views, and tell each view's frame block where they are."""
        if self._light_store is None:
            self._light_store = webgpulightstore.LightStore(device)
            self.forget_bindings()
        store = self._light_store
        serial = store.serial
        places = store.write([plan.view_lights for plan in stack])
        if store.serial != serial:
            self.forget_bindings()
        for plan, place in zip(stack, places, strict=True):
            plan.frame_block = webgpuscene.with_light_info(plan.frame_block, *place, seed=self.frame_state.frames - self._sample_origin, select_from=plan.view_lights.select_from)
        first = stack[0]
        lit = first.view_lights
        shape = lit.on_device.area if lit.on_device is not None else None
        if shape is None and lit.tiles is not None:
            shape = (0.0, 0.0, float(lit.tiles.grid[0] * webgpulights.TILE), float(lit.tiles.grid[1] * webgpulights.TILE))
        self._view_lights = None if shape is None else (lit.rows, np.asarray(first.clip_projection, dtype=np.float64), shape)

    def bin_lights(self, device: Device, frame: Frame, planned: 'Planned') -> None:
        """Record the passes that make the tile lists of the views whose lights are binned on the device (:mod:`~OpenGLContext.passes.webgpulightbin`).

        A view that draws a prepass is binned after it, with its depth (:meth:`bin_lights_behind`).
        """
        stack = planned.stack or [planned]
        deferred = stack[0] if self.prepasses(device, stack) else None
        self._bin_views(device, frame, [plan for plan in planned.generated_plans + stack if plan is not deferred])

    def bin_lights_behind(self, device: Device, frame: Frame, plan: 'Planned', depth: Texture) -> None:
        """Record the passes that make the tile lists of ``plan``, a view whose opaque ``depth`` its prepass has drawn: a light wholly behind a
        tile's farthest surface is left out of the tile's list."""
        self._bin_views(device, frame, [plan], depth)

    def _bin_views(self, device: Device, frame: Frame, plans: list['Planned'], depth: Optional[Texture] = None) -> None:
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

    def upload(self, device: Device, planned: Planned) -> None:
        """Write the frame's blocks: every draw's object block, the frame blocks and the shadow block.

        The object blocks of the colour pass and of every shadow map go into one
        buffer, a block to each ``uniform_alignment`` step, in a single write;
        each draw is given the offset of its own block.
        """
        if self.skin.palette is not None:
            self.skin.palette.flush()
        if self.statics.map_table is not None:
            self.statics.map_table.sync()
        align = device.uniform_alignment
        stride = -(-webgpuscene.OBJECT_BYTES // align) * align
        stack = planned.generated_plans + (planned.stack or [planned])
        lists = [[d for d in each if not d.instanced and d.kind not in ('node', 'shadow_set')]
                 for each in (*(drawn for plan in stack for drawn in (plan.draws, plan.pick_draws, plan.motion_draws)), *planned.layer_draws)]
        # A shadow map's single casters are one draw whose object blocks are made, a stride apart, as the map is planned.
        sets = [d for each in planned.layer_draws for d in each if isinstance(d, CasterRun)]
        total = sum(len(each) for each in lists) + sum(len(d) for d in sets)
        needed = stride * total
        if total:
            if self._objects is None or self._objects.size < needed:
                capacity = max(needed, 2 * (self._objects.size if self._objects else 0))
                self._objects = device.create_buffer(BufferUsage.UNIFORM, size=capacity)
                self.forget_bindings()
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
            self.forget_bindings()
        packed = bytearray(wanted)
        for index, block in enumerate(frames):
            packed[index * self._frame_stride:index * self._frame_stride + len(block)] = block
        self._frame_buffer.write(bytes(packed))
        # Each part reads the shadow maps through its own camera, which a block of its own holds; a part that reads none has the last.
        self._shadow_stride = -(-webgpushadow.SHADOWS_BYTES // align) * align
        blocks_wanted = self._shadow_stride * (len(stack) + 1)
        if self._shadow_buffer is None or self._shadow_buffer.size < blocks_wanted:
            self._shadow_buffer = device.create_buffer(BufferUsage.UNIFORM, size=blocks_wanted)
            self.forget_bindings()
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
            self.forget_bindings()
        if len(self._states) > 1:
            self._state_buffer.write(data)
        mirrors = self._mirror_states.data()
        if self._mirror_buffer is None or self._mirror_buffer.size < len(mirrors):
            held = 0 if self._mirror_buffer is None else self._mirror_buffer.size
            self._mirror_buffer = device.create_buffer(BufferUsage.STORAGE, size=max(len(mirrors), 2 * held))
            self.forget_bindings()
        if len(self._mirror_states) > 1:
            self._mirror_buffer.write(mirrors)
        zones = self._zone_states.data()
        if self._zone_buffer is None or self._zone_buffer.size < len(zones):
            held = 0 if self._zone_buffer is None else self._zone_buffer.size
            self._zone_buffer = device.create_buffer(BufferUsage.STORAGE, size=max(len(zones), 2 * held))
            self.forget_bindings()
        if len(self._zone_states) > 1:
            self._zone_buffer.write(zones)

    def upload_instances(self, device: Device, held: Optional[Buffer], draws: list[Draw], record: int,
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
            self.forget_bindings()
        held.write(data)
        return held

    def upload_parts(self, device: Device, runs: list[Draw]) -> None:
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
        if self._mappings is None or self._mappings.size < needed:
            capacity = max(needed, 2 * (self._mappings.size if self._mappings else 0), 4 * stride)
            self._mappings = device.create_buffer(BufferUsage.UNIFORM, size=capacity)
            self.forget_bindings()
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
                self.forget_bindings()
            return self._no_maps
        held = self._maps
        if held is None or held.width != plan.resolution or held.layers < len(plan.layers):
            self._maps = device.create_texture(
                plan.resolution, plan.resolution, SHADOW_FORMAT, usage, layers=len(plan.layers))
            self.forget_bindings()
        assert self._maps is not None
        return self._maps

    def shadow_cubes(self, device: Device, plan: Optional[webgpushadow.ShadowPlan]) -> Texture:
        """The depth array of cubes the point lights' faces are drawn into, or a one-cube one where there are none; kept as :meth:`shadow_maps` keeps its array."""
        usage = TextureUsage.RENDER | TextureUsage.SAMPLED
        if plan is None or not plan.faces:
            if self._no_cubes is None:
                self._no_cubes = device.create_texture(
                    1, 1, SHADOW_FORMAT, usage, layers=webgpushadow.CUBE_FACES, cube=True)
                self.forget_bindings()
            return self._no_cubes
        held = self._cubes
        if held is None or held.width != plan.cube_resolution or held.layers < len(plan.faces):
            self._cubes = device.create_texture(
                plan.cube_resolution, plan.cube_resolution, SHADOW_FORMAT, usage, layers=len(plan.faces), cube=True)
            self.forget_bindings()
        assert self._cubes is not None
        return self._cubes

    def depth_array(self, device: Device, held: Optional[Texture], resolution: int, layers: int, cube: bool = False) -> Texture:
        """``held`` where it has ``layers`` layers of ``resolution``, else a new depth array that has."""
        if held is not None and held.width == resolution and held.layers >= layers:
            return held
        self.forget_bindings()
        return device.create_texture(resolution, resolution, SHADOW_FORMAT, TextureUsage.RENDER | TextureUsage.SAMPLED, layers=layers, cube=cube)

    def bloom_chain(self, device: Device, width: int, height: int, with_scene: bool = True) -> _Bloom:
        """The bloom targets for a frame of this size, made again when it changes or when a scene target is wanted that it has none of."""
        held = self._bloom
        if held is None or held.size != (width, height) or (with_scene and held.scene is None):
            self._bloom = _Bloom(device, width, height, with_scene)
            self.forget_bindings()
        assert self._bloom is not None
        return self._bloom

    def post_pipeline(self, device: Device, name: str, entry: str, target: TextureFormat) -> Pipeline:
        key = ('post', name)
        if key not in self._pipelines.made:
            self._pipelines.made[key] = device.create_pipeline(pipelines.description(
                PipelineState(), program=slang.module_program(device, 'bloom', vertex='screen_vertex', fragment=entry),
                bind_groups=(POST_UNIFORM_GROUP, POST_IMAGE_GROUP), color_format=target))
        return self._pipelines.made[key]

    @property
    def keeps_targets(self) -> bool:
        """Whether the targets the frame is drawn into are copy sources, which :meth:`debug_targets` reads them through: ``OPENGLCONTEXT_DEBUG_TARGETS``."""
        return renderoptions.env_flag_once('OPENGLCONTEXT_DEBUG_TARGETS', False)

    def debug_targets(self) -> dict[str, Texture]:
        """The intermediate targets the last frame left, by the names of :data:`~OpenGLContext.passes.webgpudebug.TARGETS`.

        A target is present where its pass ran in the last frame.  ``scene`` and ``scene-depth`` need ``OPENGLCONTEXT_DEBUG_TARGETS=1`` and
        a frame drawn into the temporal scene target (``quality.temporalAA`` on), where the textures are made copy sources.
        """
        found: dict[str, Texture] = {}

        def add(prefix: str, textures: dict[str, Texture]) -> None:
            found.update({prefix + name: texture for name, texture in textures.items()})

        device = self.frame_state.device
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
        if self.frame_state.device is not None and self.context.windowsystem.color is not None:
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

    def prepasses(self, device: Device, stack: list[Planned]) -> bool:
        """Whether the frame of the parts ``stack`` draws its opaque surfaces' depth first, so that each pixel is lit once and writes the G-buffer as it is:
        a frame of one part whose shadows are traced, for them to be traced once for each surface before the colour passes, or one whose screen-space options
        want the G-buffer where the definition's ``depthPrepass`` is on."""
        if not (len(stack) == 1 and stack[0].part is None and any(each.kind == 'mesh' for each in stack[0].gbuffer_draws)
                and webgpugbuffer.lit_unsupported_reason(device) is None):
            return False
        return self.frame_state.traced or (stack[0].screen_space and renderoptions.option_choice(self.context, 'drawing.depthPrepass', renderoptions.Drawing(device=True)) != 'off')

    def encode_prepass(self, device: Device, frame: Frame, plan: Planned, depth: Texture, maps: Texture, cubes: Texture) -> Optional[Texture]:
        """Record the depth of the opaque lit surfaces of ``plan`` into ``depth``, and the shadows traced for them; the shadow mask, which a frame with no
        traced shadows has none of.

        The colour pass tests ``LESS_EQUAL`` against this depth, and writes the G-buffer as it shades (:meth:`encode_lit_gbuffer`).
        """
        # A DepthMode says what its shape writes and tests, which a prepass would not.
        meshes = [each for each in plan.gbuffer_draws if each.kind == 'mesh' and each.modes is None]
        normals = None
        if self.frame_state.traced:
            if self._shadow_mask is None:
                self._shadow_mask = webgpurayshadows.ShadowMask(device)
            normals = self._shadow_mask.normals_for((depth.width, depth.height)) if self.mask_reads_normals else None
        state = self.pass_state(depth_only=True, writing_normals=normals is not None)
        with begin_pass(frame, normals, depth, clear=None if normals is None else (0.0, 0.0, 0.0, 0.0)) as encoder:
            self._pipelines.encode(device, encoder, meshes, plan.frame_slot, self.pass_reads(plan, maps, cubes), state)
        for each in meshes:
            each.prepassed = True
        self.bin_lights_behind(device, frame, plan, depth)
        self._sampled_prepass = None
        if not self.frame_state.traced:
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

    def encode_lit_gbuffer(self, device: Device, frame: Frame, plan: Planned, target: Texture, depth: Texture, draws: list[Draw],
                           reads: PassReads, rect: Optional[tuple[int, int, int, int]], state: PassState, backwards: bool) -> None:
        """Draw the opaque lit surfaces ``draws`` into ``target`` and the G-buffer at once, at the depth the prepass left, in the ``state`` of the colour pass they are part of.

        The G-buffer's attachments start the pass cleared: a pixel no opaque lit draw owns keeps surface class 0.  The depth is read-only:
        the prepass left the depth the pass tests against, and a draw that may write depth is shaded for fragments behind the surface that
        shows, where one that may not shades each visible pixel once.

        At a ``quality.shadingRate`` other than 1x1 the surfaces that discard nothing are shaded once for each block of pixels.  A fragment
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
                self._pipelines.encode(device, encoder, [each for each in draws if not each.discards], plan.frame_slot, reads, state,
                            backwards=backwards)
                encoder.set_shading_rate(1, 1)
                draws = [each for each in draws if each.discards]
            elif rate != (1, 1):
                self.frame_state.note('shading-rate', 'quality.shadingRate is not applied: the device has no fragment shading rate')
            self._pipelines.encode(device, encoder, draws, plan.frame_slot, reads, state, backwards=backwards)

    def gbuffer_for(self, device: Device, size: tuple[int, int]) -> webgpugbuffer.GBufferTextures:
        """The G-buffer's textures for a view ``size`` pixels, made again where it changed."""
        if self._gbuffer is None or self._gbuffer.size != size:
            self._gbuffer = webgpugbuffer.GBufferTextures(device, size)
        return self._gbuffer

    def encode_gbuffer(self, device: Device, frame: Frame, plan: Planned, depth: Texture, maps: Texture, cubes: Texture,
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
            self._pipelines.encode(device, encoder, draws, plan.frame_slot, self.pass_reads(plan, maps, cubes), state, backwards=not prepassed)
        return gbuffer

    def encode_motion(self, device: Device, frame: Frame, plan: Planned, depth: Texture, maps: Texture, cubes: Texture) -> Optional[Texture]:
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
            buffers.prepare(frame, self.skin.palette)
        with begin_pass(frame, self._motion.texture, depth, clear=(0.0, 0.0, 0.0, 0.0), depth_read_only=True) as encoder:
            self._pipelines.encode(device, encoder, plan.motion_draws, plan.frame_slot, self.pass_reads(None, maps, cubes), self.pass_state(moving=True))
        return self._motion.texture

    def motion_buffers(self, device: Device) -> webgpumotion.MotionBuffers:
        """The buffers the motion pass reads, made on first use."""
        if self._motion_buffers is None:
            self._motion_buffers = webgpumotion.MotionBuffers(device)
        return self._motion_buffers

    def encode_screen_space(self, context: Any, device: Device, frame: Frame, plan: Planned, lit: Texture, depth: Texture,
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
        max_roughness = renderoptions.option_number(context, 'reflections.maxRoughness') if reflections else 0.0
        if reflections:
            if self._reflections is None:
                self._reflections = webgpureflections.WebGPUReflections(device, self._frame_history)
            reflected_by: Optional[webgpurayreflections.TracedFrame] = None
            if plan.traced_reflections:
                # The hits are lit by the cache the bounce light wrote a frame before, which this frame's is written after them.
                held = self._traced_bounce.held_cache() if bounce and plan.traced_gi and self._traced_bounce is not None else None
                reflected_by = self.traced_frame(device, plan)._replace(cache=held)
            reflection_arguments: dict[str, Any] = dict(
                number=number, traced_frame=reflected_by, share=self._quality.number(context, 'reflections.rayShare'),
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
                renderoptions.option_integer(context, 'gi.rays'),
                renderoptions.option_number(context, 'gi.range'),
                renderoptions.option_number(context, 'gi.intensity'), number,
                cell=renderoptions.option_number(context, 'gi.cell'),
                lamps=self.lamp_threshold(context), reference=renderoptions.option_integer(context, 'gi.reference'),
                far=renderoptions.option_number(context, 'gi.far'))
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
            radius = renderoptions.option_number(context, 'occlusion.radius')
            traced = (webgpurayocclusion.TracedOcclusion(self.scene_rays(device), plan.model_view, plan.projection)
                      if plan.traced_occlusion else None)
            share = self._quality.number(context, 'occlusion.rayShare')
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

    def encode_fog(self, device: Device, frame: Frame, plan: Planned, lit: Texture, depth: Texture, maps: Texture, cubes: Texture) -> Texture:
        """The volumetric fog of the frame recorded over the lit colour ``lit``: the colour with the medium's light and transmittance applied.

        A light's visibility in the grid is traced where the frame traces its shadows and read from the shadow maps where it does not.
        """
        assert plan.fog is not None
        if self._fog is None:
            self._fog = webgpufog.WebGPUFog(device)
        rays = self.scene_rays(device) if self.frame_state.traced else None
        _irradiance, prefilter, _table, sampler = self.environment_probe(device, self._lit_by)
        source = (webgpufog.FogSource(rays=rays, settling=self.rays_settling(), environment=(prefilter, sampler)) if rays is not None
                  else webgpufog.FogSource(shadows=(plan.shadow_block, maps, cubes), environment=(prefilter, sampler)))
        return self._fog.apply(frame, lit, depth, plan.fog, source)

    def encode_water(self, device: Device, frame: Frame, plan: Planned, target: Texture, depth: Texture, mask: Optional[Texture] = None,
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

    def remember_frame(self, frame: Frame, plan: Planned, shown: Optional[Texture], unfogged: Optional[Texture] = None) -> None:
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
                     planned: Planned, source: Optional[Texture] = None, bright: Optional[Texture] = None) -> None:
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
            self.forget_bindings()
        post.write(bytes(packed))
        if 'post' not in self.textures.samplers:
            self.textures.samplers['post'] = device.create_sampler(filter='linear', wrap='clamp')
        sampler = self.textures.samplers['post']

        def draw(pipeline: Pipeline, target: Texture, image: Texture, glow: Texture,
                 block: int) -> None:
            with frame.render_pass(target, None, clear=(0.0, 0.0, 0.0, 1.0)) as encoder:
                encoder.set_pipeline(pipeline)
                encoder.set_bind_group(0, self._pipelines.group_for(
                    device, pipeline, 0, ('post-settings', pipeline),
                    lambda: [BufferBinding(0, post, size=POST_BYTES)]),
                    offsets=(block * stride,))
                encoder.set_bind_group(1, self._pipelines.group_for(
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

    def pass_reads(self, plan: Optional['Planned'], maps: Texture, cubes: Texture) -> PassReads:
        """What a pass that draws ``plan`` reads: the shadow maps with the block of its lights' shadows (the block of no shadows where ``plan`` is None or has none), the probe the frame is lit by and the mirror atlas."""
        slot = plan.shadow_slot if plan is not None and plan.reads_shadows else self._shadow_off_slot
        return PassReads(maps, cubes, slot, probe=self._lit_by, atlas=None if self._mirrors.atlas is None else self._mirrors.atlas.color)

    def pass_state(self, **named: Any) -> PassState:
        """The state of a pass of the frame being drawn: what the frame is, and what ``named`` says of the pass."""
        frame = {'hdr': self._hdr, 'traced': self.frame_state.traced, 'mapped': self._mapped, 'weathered': self._weathered}
        return PassState(**{**frame, **named})

    def encode_overlay(self, context: Any, frame: Frame, color: Texture) -> None:
        """The HUD and the screens that are open, drawn over the finished frame (:mod:`~OpenGLContext.passes.webgpuoverlay`)."""
        overlay = getattr(context, 'renderShaderOverlay', None)
        if overlay is None:
            return
        self.overlay_frame, self.overlay_target = frame, color
        try:
            overlay(self)
        except Exception:  # noqa: BLE001 the overlay failing must not take the frame with it
            log.exception('the overlay could not be drawn on %s', self.context.windowsystem.device.api)
        finally:
            self.overlay_frame = self.overlay_target = None


