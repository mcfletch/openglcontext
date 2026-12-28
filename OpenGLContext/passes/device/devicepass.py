"""The raster pass of an ``api='webgpu'`` or ``api='vulkan'`` context.

:class:`DevicePass` draws a context's scenegraph through its window system's
:class:`~OpenGLContext.render.device.Device`.  It takes everything it can from the GL pass's own Python so a scene means
the same here: the camera is the context's view platform, the lights are recorded by
:func:`~OpenGLContext.passes.shaderpass.configure_light_from_node`, a material's factors are
:func:`~OpenGLContext.passes.pbrpass._material_factors`, and the display settings are
:func:`~OpenGLContext.passes.tonemapping.display`.

What it draws: the triangles of every shape whose geometry answers
``meshArrays()``, lit by the engine's directional, point and spot lights and the
headlight over a flat ambient fill, with metallic/roughness materials, their base
colour, metallic-roughness, normal, occlusion, emissive and light maps (each
through its coordinate set and texture transform, with the texture's filters and
mip levels), vertex colours, exposure and the tone curve.
Opaque shapes are drawn in scene order and blended ones after them, back to
front.

The environment is the analytic sky or, with ``ibl`` of ``full``, a prefiltered probe of the
scene's image-based light, a panorama, a face set or the studio (:mod:`~OpenGLContext.passes.device.environmentprobe`).

Transmissive materials (``transmission`` and the volume's thickness, attenuation and dispersion)
refract a copy of the opaque picture, as the GL pass's ``transmission`` mode ``full`` does, through a thickness
measured against the back faces of the glass where that is less than the declared one, or blend in ``blend``
(:mod:`~OpenGLContext.passes.device.glassdraws`).

Transparent surfaces are drawn as the GL pass draws them: order-independently where the definition's
``orderIndependentTransparency`` is on (:mod:`~OpenGLContext.passes.device.oittargets`), else blended back to front.

A frame that has pointer events draws the pickable surfaces once more into an id and a depth target and
resolves the events from them (:mod:`~OpenGLContext.passes.device.picktargets`).

The glTF material extensions (clearcoat, sheen, specular, iridescence, anisotropy, diffuse transmission,
retroreflection and the maps of each) are read from the end of the draw's ``Mapping`` block and one array texture
(:mod:`~OpenGLContext.passes.device.materialextensions`).

A scene read from a document is lit by X3D's rules: a Material by the Phong equation, with the ``shading``
choices (``flat``, ``gouraud``, ``phong``, and ``point`` and ``wireframe`` as the triangles' corners and edges),
light scope, a back material and ``FillProperties`` (``docs/renderapi.rst``, ``webgpu-document-lighting``).

X3D's ``MultiTexture``, cube map and 3D texture layers and the texture projectors are drawn as the GL pass draws them
(:mod:`~OpenGLContext.passes.device.layerplan`), and a ``SpecularGlossinessMaterial`` by the flag of its block.

A scene with a ``LayerSet`` or ``Viewport`` nodes, or a context with several views, is drawn as the parts of
:mod:`~OpenGLContext.passes.device.frameparts`: each part a rectangle drawn through a camera with its own lights,
background and draws.

A ``GeneratedCubeMapTexture`` or ``RenderedTexture`` is drawn before the frame, as the plans of parts, from the shape
that wears it (:mod:`~OpenGLContext.passes.device.generatedtargets`).

Materials with a ``VolumeScatterMaterialExtension`` have their light scattered beneath the surface, from a buffer their
opaque draws fill first (:mod:`~OpenGLContext.passes.device.scattertargets`).

What it does not draw: the pieces of ``docs/renderapi.rst#webgpu-gaps``.  A shape that needs one of these is drawn
without it.

The HUD and the open screens are drawn over the finished frame (:mod:`~OpenGLContext.passes.device.overlayrenderer`).

See ``docs/backends.rst#webgpu-window-system``.
"""
from __future__ import annotations

import contextlib
import functools
import logging
import weakref
from collections.abc import Callable, Iterable, Iterator, Sequence
from typing import Any, Optional, cast

import numpy as np

from OpenGLContext import gcpacing, lighting, renderoptions
from OpenGLContext.passes import (
    clipscope, glowlights, levelchoice, lightscope, localfog, shading, shadowmath, tonemapping, shadowcascades,
)
from OpenGLContext.passes.device import (
    glassdraws, environmentprobe, layerplan, oittargets, picktargets, rayrecords, rayshadows, rayreflections,
    generatedtargets, nodedrawers, frameparts, scattertargets, framescene, shadowlayers, jointpalette, statetable,
    framezones, mirroratlas, gbuffertargets, motionbuffers, lighttiles, lightbinning, emitterlights, weatherblock,
)
from OpenGLContext.passes.device import qualitypacer
from OpenGLContext.passes.device import mirrorstage, rayscene
from OpenGLContext.passes.device.framedraws import (lets_through, CasterRun, Draw, Planned,
    Step, oit_enabled, emits, placed_worlds)
from OpenGLContext.passes.device.drawpipelines import (
    FRAME_GROUP, GROUP_FRAMES, HDR_FORMAT, DevicePipelines, DrawSources, layers_fit)
from OpenGLContext.passes.device.passreport import PassReport
from OpenGLContext.passes.device.sharedstate import FrameState
from OpenGLContext.passes.device.backgrounds import DeviceBackground
from OpenGLContext.passes.device.bloomstage import DeviceBloom
from OpenGLContext.passes.device.motionstage import DeviceMotion
from OpenGLContext.passes.device.screenstage import DeviceScreen
from OpenGLContext.passes.device.pickstage import DevicePicks
from OpenGLContext.passes.device.uploadstage import DeviceUploads
from OpenGLContext.passes.device.environmentstage import AdaptedIbl, DeviceEnvironment
from OpenGLContext.passes.device.shadowstage import DeviceShadows
from OpenGLContext.passes.device.crowddraws import DeviceCrowds
from OpenGLContext.passes.device.shapestage import DeviceShapes
from OpenGLContext.passes.device.viewvalues import ShapeView, ViewRequest, ViewShapes
from OpenGLContext.passes.device.storedstage import DeviceStored
from OpenGLContext.passes.device.nodestage import DeviceNodes
from OpenGLContext.passes.device.skinstage import DeviceSkin
from OpenGLContext.passes.device.texturestage import DeviceTextures
from OpenGLContext.passes.device.shapestatics import DeviceStatics
from OpenGLContext.passes.device import fogpasses
from OpenGLContext.passes.device import storedgridlight
from OpenGLContext.passes import firstload
from OpenGLContext.passes.layerguard import FailureLog
from OpenGLContext.backends.common import pipelines
from OpenGLContext.backends.common.renderpasses import begin_pass
from OpenGLContext.render.device import (
    Buffer, BufferBinding, BufferUsage, Device, Frame, RenderPassEncoder, SamplerBinding, Texture, TextureBinding,
    TextureFormat, TextureUsage,
)
from OpenGLContext.render.framelist import FrameList
from OpenGLContext.passes import quality
from OpenGLContext.passes import priming, temporalaa
from OpenGLContext.passes.device import readahead, staticstore, changewatch, tracedwater
from OpenGLContext.passes.renderstats import RenderStats
from OpenGLContext.passes.device.passstates import PassReads, PassState
from OpenGLContext.scenegraph import billboard, instancedgl
from OpenGLContext.scenegraph.textureprojector import projector_matrix
from OpenGLContext.strictfailures import reraise_if_strict
from vrml.vrml97 import nodetypes
from vrml.x3d import binding
from vrml.x3d import nodes as x3dnodes
from vrml.x3d.scene import X3DScene

log = logging.getLogger(__name__)

__all__ = ['DevicePass']


class _Found:
    """What :func:`viewpointbinding.publish_viewpoints` reads of a pass: its scene and the paths it found."""

    def __init__(self, scene: Any, paths: dict) -> None:
        self.scene = scene
        self.paths = paths


def _glowing(draws: Iterable['Draw'], threshold: float,
             max_parts: int = emitterlights.MAX_PARTS) -> Optional[emitterlights.Emitters]:
    """The lights of the meshes among ``draws`` that glow: each opaque triangle mesh that is not posed or waved, whose
    emissive colour has a channel of at least ``threshold``.

    The emissive colours of the draws are read from their tails together, so that a frame of ten thousand draws makes a
    light only for the few that glow.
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
    return emitterlights.emitters_of(np.stack([world for _mesh, world, _emissive in found]), boxes[:, :3], boxes[:, 3:],
                                     np.stack([emissive for _mesh, _world, emissive in found]).astype(np.float64),
                                     threshold,
                                     surfaces=np.stack([mesh.surface() for mesh, _world, _emissive in found]),
                                     max_parts=max_parts)


def _glowing_instances(draws: Iterable['Draw'], threshold: float,
                       max_parts: int = emitterlights.MAX_PARTS) -> Optional[emitterlights.Emitters]:
    """The lights of the shapes drawn as instances among ``draws`` that glow: the records of an unskinned draw hold each
    instance's place and material.
    """
    found: list[Optional[emitterlights.Emitters]] = []
    floats = framescene.OBJECT_BYTES // 4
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
        found.append(emitterlights.emitters_of(worlds, np.tile(box[:3], (len(glowing), 1)),
                                               np.tile(box[3:], (len(glowing), 1)),
                                               emissive[glowing].astype(np.float64), threshold,
                                               surfaces=np.tile(draw.mesh.surface(), (len(glowing), 1)),
                                               max_parts=max_parts))
    return emitterlights.joined(*found)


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


class DevicePass:
    """Draws a frame of a context's scene through its WebGPU device."""

    #: The attributes ``__init__`` sets and a new device leaves as they are: the context, what the frames cost, the log
    #: of what was said and the controllers that follow the frame rate.  Every other attribute is set by
    #: :meth:`_reset_device_state`.
    PERSISTENT = ('context', 'stats', 'layer_draw_counts', 'shadow_passes_drawn', '_cascade_count', 'frame_state',
                  '_adapted_ibl', '_quality')

    def __init__(self, context: Any) -> None:
        self.context = context
        #: What the last frame cost, counted as the GL pass counts it, and the draws of each shadow map.
        self.stats = RenderStats()
        self.layer_draw_counts: list[int] = []
        #: The shadow maps' depth passes the last frame encoded; a map that is as it was drawn is not drawn again.
        self.shadow_passes_drawn = 0
        #: The count of cascades the frame rate allows a directional light that no definition pins.
        self._cascade_count = shadowcascades.CascadeCount()
        #: What the parts of the pass share (:class:`~OpenGLContext.passes.device.sharedstate.FrameState`).
        self.frame_state = FrameState(context)
        #: Moves the environment mode between ``full`` and ``analytic`` by the frame rate, for ``ibl`` ``auto``.
        self._adapted_ibl = AdaptedIbl()
        #: The quality ladder (``quality.adapt``), which the settings it may change are read through.
        self._quality = qualitypacer.QualityPacer()
        # A streamed world's shapes are read on its loader thread, ahead of the frame that draws them.
        priming.also_prepare(readahead.prepare)
        self._reset_device_state()

    def _reset_device_state(self) -> None:
        """Set everything that belongs to one device and the frames drawn on it to what a new pass holds.

        That is what was made on the device (buffers, textures, pipelines, bind groups) and the tables of what they were
        made from, what the frame being drawn plans and the scene state kept between frames.  A pass made for a context
        and a pass given a new device start here, so an attribute set here is dropped with the device; ``__init__`` sets
        only :attr:`PERSISTENT`.
        """
        self.frame_state.new_device()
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
        #: The array of the texture projectors' pictures, the picture each layer holds, and the one-layer stand-in's
        #: use.
        self._projector_images: Optional[Texture] = None
        #: The image each projected texture node held and the texels decoded from it (:meth:`projector_texels`).
        self._projector_texels: 'weakref.WeakKeyDictionary[Any, tuple[Any, Optional[np.ndarray]]]' = (
            weakref.WeakKeyDictionary()
        )
        self._projector_pictures: list[Optional[tuple[Any, np.ndarray]]] = [None] * layerplan.MAX_PROJECTORS
        #: The count of changes to what the static store's shapes are drawn from, and the answers of the last frames'
        #: walks of the shapes that it has not moved from.
        self._changes = changewatch.Changes()
        #: The frame and colour target the overlay is drawn into, set while the pass asks the context to draw it.
        self.overlay_frame: Optional[Frame] = None
        self.overlay_target: Optional[Texture] = None
        self._projection = np.identity(4)
        #: The walk of the scene, kept while nothing that shapes it changes; its paths answer their transforms from the
        #: scenegraph's cache.
        self._scene_walk = framescene.SceneWalk()
        #: The scene's top-level nodes of the frame being prepared, which a walk starts from again when a level changes.
        self._nodes: Iterable[Any] = ()
        #: What chooses each LOD node's level, the paths it was last given, and a count that moves when they change.
        self._levels = levelchoice.LevelChoice(warm=True)
        self._levelled: list[Any] = []
        self._level_generation = 0
        self._quality.forget_device()
        self._viewpoint_keys: list[tuple] = []
        self._viewpoint_paths: list[Any] = []
        #: The colour and depth targets the last frame's colour passes drew into, and whether they are the temporal
        #: scene target's.
        self._drawn_into: Optional[tuple[Texture, Texture, bool]] = None
        #: How many frames a block's record of lights is made once in (``lights.sampleShare``).
        self._select_share = 1
        self._shadow_mask: Optional[rayshadows.ShadowMask] = None
        #: The lights the frame's shadow mask traces from the depth alone (``shadowing.maskLights``).
        self._depth_lights = rayshadows.MASK_LIGHTS
        self._sampled_prepass: Optional[Texture] = None
        self._sampled_shadows: Optional[rayshadows.SampledShadows] = None
        #: The static pooled shapes held as columns, and those the last ``shape_draws`` drew from them with their runs'
        #: draws.
        self._store = staticstore.StaticStore()
        #: Whether the histories of a traced view are to start again, and the frame number its noise is counted from.
        self._first_load = firstload.FirstLoad()
        self._sample_origin = 0
        #: The nodes bound to the context, and the walk they were found by.
        self._bound: weakref.WeakSet[Any] = weakref.WeakSet()
        #: What is drawn again after it fails: the generated textures by node, and the overlay by its context.
        self._failures = FailureLog(log)
        self._bound_at: Optional[tuple[int, int]] = None
        #: The walk's generation as :meth:`forget_gone_nodes` last saw it.
        self._watched_at: Optional[tuple[int, int]] = None
        self._water_traced = False
        #: Whether the frame traces its reflections, so that a mirror is reflected by the trace (whose hits have the
        #: frame's bounce light) and is no mirror view.
        self._mirrors_traced = False
        #: Whether the colour passes of the frame draw linear HDR.
        self._hdr = False
        self._backdrop: Optional[glassdraws.Backdrop] = None
        #: The back faces of the glass for a target of its size, which the glass measures its thickness against.
        self._back_faces: Optional[glassdraws.BackFaces] = None
        self._no_backdrop: Optional[Texture] = None
        self._oit: Optional[oittargets.Targets] = None
        #: The states of the frame's draws (a LocalFog, ClipPlanes, a baked light, a fog depth for each vertex) and the
        #: buffer they are written to, and for the part being planned the LocalFogs, ClipPlanes and light grid that
        #: reach its draws, which are empty for a scene with none.
        self._states = statetable.StateTable()
        #: The rows of that table that the shapes of the static store have under a light grid.
        self._grid_lights = storedgridlight.StoredGridLights(self._store, self._states)
        #: The zones of the scene and the table of the layers that reach each draw, with its buffer.
        self._zones = framezones.FrameZones()
        self._zone_states = statetable.StateTable(framezones.ZONE_BYTES)
        #: The scene's lamps as rows of the light buffer, kept from frame to frame.
        self._lamp_table = framescene.LampTable(shadowlayers.light_token, changewatch.Changes())
        self._hidden: frozenset[Any] = frozenset()
        #: What the draws of the view planned last were made of, None before the first.
        self.last_view: Optional[ViewShapes] = None
        #: The mirror views of the frame, their atlas and what the mirrors read from it.
        self._mirrors = mirrorstage.DeviceMirrors(self)
        self._mirror_states = statetable.StateTable(mirroratlas.MIRROR_BYTES)
        self._stack_mirrors: list[Planned] = []
        self._no_atlas: Optional[Texture] = None
        #: The counts of the signals of the nodes on the paths of the LOD nodes and of the zones, which say whether any
        #: of them moved or was set.
        self._level_stamp = self._changes.stamp()
        self._zone_stamp = self._changes.stamp()
        #: What turns the Billboards of each layer, and of the scene's own, holding what each was last turned for.
        self._facings: 'weakref.WeakKeyDictionary[Any, billboard.Facing]' = weakref.WeakKeyDictionary()
        self._bottom_facing: Optional[billboard.Facing] = None
        self._clips = clipscope.ClipPlanes()
        #: What the parts of a frame share from one frame to the next.
        self._part_state = frameparts.PartState()
        #: The scatter buffer of the target's size, the buffer of no light that other draws read, and the samples a lit
        #: draw reads it by.
        self._scatter: Optional[scattertargets.ScatterTargets] = None
        #: The scatter targets drawn last, which the glass drawn after the corrections reads.
        self._scattered: Optional[scattertargets.ScatterTargets] = None
        self._no_scatter: Optional[Texture] = None
        self._scatter_samples: Optional[Buffer] = None
        #: What the rays of a frame meet, the block traced shadows are drawn with, and the lights of the main view that
        #: cast.
        self._ray_scene = rayscene.RayScene()
        self._rays: Optional[rayshadows.RayShadows] = None
        self._ray_mask = 0
        #: Whether the context has the ``weather`` option on, which compiles the wet surface into the lit pipelines.
        self._weathered = False
        #: The parts of the pass, each holding what it keeps from frame to frame: the device's textures, what each shape
        #: is drawn with, the skinned poses, the layer nodes, the static store's shapes, the crowds and the walk of the
        #: shapes.
        self.textures = DeviceTextures(self.frame_state)
        self.statics = DeviceStatics(self.frame_state, self.textures, self._changes)
        self.skin = DeviceSkin(self.frame_state, self._store, self._renewed_skin)
        self.layer_nodes = DeviceNodes(self.frame_state, self._changes)
        self.storing = DeviceStored(self.frame_state, self._store, self._changes, self._grid_lights)
        self.crowds = DeviceCrowds(self.frame_state, self.storing, self.skin, self.stats)
        self.shapes = DeviceShapes(
            self.frame_state, self.textures, self.statics, self.skin, self.layer_nodes, self.storing, self.crowds,
            self._store,
            self._changes, self._grid_lights, self._states, self._zones, self._zone_states, self._mirrors,
            self._mirror_states,
            self._scene_walk, self._levels, self.stats)
        self.picks = DevicePicks(self.frame_state)
        #: The buffers the frame's draws are read from.
        self.uploads = DeviceUploads(
            self.frame_state, self.skin, self.statics, self._states, self._mirror_states, self._zone_states,
            self.forget_bindings)
        #: The shadow maps of the frames: what casts into each and the arrays they are drawn into.
        self.shadows = DeviceShadows(
            self.frame_state, self._store, self.storing, self.skin, self.layer_nodes, self._lamp_table,
            self._cascade_count, self.forget_bindings)
        self.background = DeviceBackground(self.frame_state, self.textures)
        self.environment = DeviceEnvironment(
            self.frame_state, self.textures, self.statics, self.shapes, self._zones, self._scene_walk, self._part_state,
            self._changes,
            self._adapted_ibl, self.prepare_part, self.forget_bindings)
        self.bloom = DeviceBloom(self.frame_state, self.textures, self._pipelines, self.forget_bindings)
        self.motion = DeviceMotion(self._store, self.skin, self._pipelines, self.pass_state, self.pass_reads)
        #: The screen-space passes, the fog, the water and the temporal resolve.
        self.screen = DeviceScreen(
            self.frame_state, self._quality, self._pipelines, self.environment, self.scene_rays, self.traced_frame,
            self.rays_settling, self.pass_state, self.pass_reads)

    def weather_block(self, walked: Any) -> bytes:
        """The ``weather`` words of the frame block: the scene's ``Weather`` where the context has the option on, else
        zeros.
        """
        from OpenGLContext.events import systemtime  # noqa: PLC0415 kept with its use

        found = weatherblock.weather_of(walked.layers) if self._weathered else None
        return weatherblock.frame_block(found, systemtime.systemTime())

    # -- the frame ----------------------------------------------------------
    @staticmethod
    def traced_shadows(context: Any, device: Device) -> bool:
        """Whether the frames of ``context`` on ``device`` trace their shadows."""
        return (device.ray_queries
                and renderoptions.option_choice(context, 'shadowing.method',
                                                renderoptions.Drawing(device=True)) == 'rays'
                and renderoptions.option_flag(context, 'shadows'))

    def traced_figures(self, context: Any) -> bool:
        """Whether the traced shadows of ``context``'s frames have the static store's figures in the ray scene: none
        once posing them failed.
        """
        return (renderoptions.option_flag(context, 'shadowing.figures')
                and not self._ray_scene.figures_failed)

    @staticmethod
    def traced_water(context: Any, device: Device) -> bool:
        """Whether the frames of ``context`` on ``device`` shade their water by ray query."""
        return tracedwater.supported(device) and renderoptions.option_flag(context, 'water.traced')

    def scene_rays(self, device: Device) -> rayrecords.FrameRays:
        """What the rays of a frame meet, made when a frame first traces any."""
        return self._ray_scene.frame_rays(device, self.textures.white(device))

    def upload_rays(self, device: Device, planned: 'Planned') -> None:
        """Give the frame's rays what they meet (:meth:`~OpenGLContext.passes.device.rayscene.RayScene.update`), and
        write the block traced shadows are drawn with.
        """
        main = (planned.stack or [planned])[0]
        rays = self.scene_rays(device)
        behind = self._ray_scene.update(rays, main, rayscene.RayInputs(
            device=device, store=self._store, states=self._states,
            # The shapes made into lights (lights.emissive) cast no shadow of those lights.
            threshold=self.lamp_threshold(self.context),
            stored_token=functools.partial(self.storing.stored_token, main), moving=self.storing.moving_entries(main),
            figures=self.storing.ray_figures(main) if self.frame_state.traced_figures else [],
            palette=self.skin.skin_palette,
            loading=self.frame_state.loading, unbounded=qualitypacer.read_back(self.context),
            request_redraw=self.frame_state.request_redraw))
        if behind:
            self.shapes.rays_behind = self.frame_state.frames
        if self.frame_state.traced:
            if self._rays is None:
                self._rays = rayshadows.RayShadows(rays)
            self._depth_lights = min(max(renderoptions.option_integer(self.context, 'shadowing.maskLights'), 0),
                                     rayshadows.MASKED_LIGHTS)
            self._select_share = self._quality.number(self.context, 'lights.sampleShare')
            translucent = self._ray_scene.translucent(functools.partial(self.storing.stored_token, main),
                                                      main.draws_of_shapes)
            self._rays.update(self._ray_mask, self.frame_state.frames - self._sample_origin, translucent,
                              renderoptions.ray_alpha_mode() == 'coarse', self._depth_lights,
                              shared=self._select_share > 1,
                              nearest=self._quality.flag(self.context, 'lights.sampleNearest'))

    def traced_frame(self, device: Device, plan: 'Planned') -> rayreflections.TracedFrame:
        """What the reflections of the main view ``plan`` are traced with."""
        irradiance, prefilter, _table, sampler = self.environment.environment_probe(device, self.environment.lit_by)
        assert self.uploads.zone_buffer is not None and self.uploads.light_store is not None
        return rayreflections.TracedFrame(
            self.scene_rays(device), plan.frame_block, self._ray_mask, irradiance, prefilter, sampler,
            self.uploads.zone_buffer,
            self.uploads.light_store.lights, self.frame_state.frames - self._sample_origin,
            self.uploads.light_store.tiles, plan.view_lights.rows)

    def __call__(self, context: Any) -> bool:
        """Draw the context's frame; False where there was none to draw.

        A device the driver took away is replaced by the window system, and the frame being drawn when it went is
        dropped.
        """
        device = context.windowsystem.liveDevice()
        if device is None:
            return False
        self.crowds.rows.advance()
        try:
            return self.draw_frame(context, device)
        except Exception as err:  # noqa: BLE001 raised again unless the device went, when a call may raise anything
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
        self.frame_state.traced_figures = self.frame_state.traced and self.traced_figures(context)
        self._weathered = weatherblock.enabled(context)
        self._ray_mask = 0
        if self._first_load.take():
            self.restart_histories()
        # Lights are merged where there are lamps and no traced shadows: with them a pixel shades a selection, whose
        # cost does not follow the number.
        unmerged = self.frame_state.traced or self.lamp_threshold(context) <= 0.0
        self._quality.begin(context, device, None if self.screen.temporal is None else self.screen.temporal.driver,
                            loading=self.unmade() > 0,
                            without=({'lights.mergeDistance'} if unmerged else set())
                            | (set() if self._levelled else {'quality.levelDetail'}))
        planned = self.prepare(context)
        self._hdr = planned.bloom
        # Read by the developer overlay.
        context.renderStats = self.stats
        self.stats.qualityRung = self._quality.rung
        self.stats.renderScale = (
            1.0 if self.screen.temporal is None else float(self.screen.temporal.driver.plan.effective_scale)
        )
        self.uploads.upload(device, planned, self._sample_origin)
        if self.frame_state.traced or (planned.stack or [planned])[0].traces_surfaces:
            self.upload_rays(device, planned)
            self.note_loading(planned)
        frame = FrameList(device.begin_frame())
        self._quality.start(frame)
        self.bin_lights(device, frame, planned)
        self._mirrors.begin_sight(device, frame, planned.stack or [planned])
        maps = self.shadows.shadow_maps(device, planned.shadows)
        cubes = self.shadows.shadow_cubes(device, planned.shadows)
        self.layer_draw_counts = [sum(len(each) if isinstance(each, CasterRun) else 1 for each in layer_draws)
                                  for layer_draws in planned.layer_draws]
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
                self._pipelines.encode(device, encoder, layer_draws, len(every) + index,
                                       self.pass_reads(None, maps, cubes)._replace(atlas=None),
                                       self.pass_state(hdr=False))
        timed = False
        timer = self._mirrors.timer
        for plan in planned.generated_plans:
            assert plan.capture is not None
            if plan.tile is not None:
                if timer is not None and timer.idle and not timed:
                    # The first mirror view of the frame, and everything after it that is a mirror view, is one
                    # measurement.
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
                    with begin_pass(frame, targets.accumulated, held.depth, clear=oittargets.CLEAR, keep_depth=True,
                                    extra_colors=(targets.weights,)) as encoder:
                        self._pipelines.encode(device, encoder, step.draws, plan.frame_slot, reads, state)
                    targets.compose(frame, held.color, face or 0)
                else:
                    # A SimpleBackground has no draws: it is the colour the drawing starts as, as it is the frame's.
                    with begin_pass(frame, held.color, held.depth, clear=(*plan.clear[:3], 1.0) if first else None,
                                    color_layer=face or 0,
                                    keep_depth=not first) as encoder:
                        self._pipelines.encode(device, encoder, step.draws, plan.frame_slot, reads, state)
                first = False
            if face is None or face == 5:
                held.record(frame)
            if plan.convolve is not None and self.environment.probe is not None:
                environmentprobe.convolve_cube(device, self.environment.probe, held.color, plan.convolve, frame)
        for target in list(self.textures.generated.values()):
            if isinstance(target, generatedtargets.PictureTarget):
                target.refresh(frame)
        if timed and timer is not None:
            frame.stamp(timer, 1)
            frame.resolve(timer, self._mirrors.timer_tag)
        if self.screen.temporal is not None:
            self.screen.temporal.start_timing(frame)
        scene = None
        if planned.scene_size is not None:
            assert self.screen.temporal is not None
            scene = self.screen.temporal.targets(planned.scene_size, system.depth.format)
        chain = self.bloom.bloom_chain(device, system.color.width, system.color.height,
                                       scene is None) if planned.bloom else None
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
        self.environment.lit_by = next((plan.probe for plan in reversed(stack) if plan.probe is not None), None)
        mask = self.encode_prepass(device, frame, stack[0], depth, maps, cubes) if prepassed else None
        first = True
        # The screen-space and traced corrections read the surfaces a pixel shows and are added to its colour, so what
        # lets light through is drawn over the corrected picture: its steps wait until the corrections are made.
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
            if (
                plan.part is not None
                and plan.part.layer is not None
                and plan.part.layer.first
                and not plan.part.layer.bottom
            ):
                # A layer above the bottom of the stack clears the depth where it is drawn.
                self.reset_depth(device, frame, depth, rect)
            if plan.scatter_draws:
                scattered = self.scatter_targets(device, target.width, target.height)
                with begin_pass(frame, scattered.color, scattered.depth, clear=(0.0, 0.0, 0.0, 0.0),
                                rect=rect) as encoder:
                    self._pipelines.encode(device, encoder, plan.scatter_draws, plan.frame_slot, reads,
                                           self.pass_state(scattering=True))
                self._scattered = scattered
                reads = reads._replace(scatter=scattered.color)
            for index, step in enumerate(plan.steps):
                if step.through and corrects:
                    later.append(index)
                    continue
                reads = self.encode_step(device, frame, plan, index, target, depth, reads, rect,
                                         stack[0].clear if first else None, prepassed or not first, prepassed, mask,
                                         opening=first)
                first = False
        self._mirrors.encode_sight(device, frame, stack, target, depth, maps, cubes)
        gbuffer = self.screen.encode_gbuffer(device, frame, planned, depth, maps, cubes,
                                             prepassed=prepassed) if planned.screen_space else None
        self.screen.encode_water(device, frame, planned, target, depth, mask,
                                 None if gbuffer is None else gbuffer.surface, tracedwater.options_of(context))
        corrected = None
        if gbuffer is not None:
            corrected = self.screen.encode_screen_space(context, device, frame, planned, target, depth, gbuffer)
        else:
            self.screen.release_screen_space(keep_gbuffer=prepassed)
        if later:
            corrected = self.encode_through(context, device, frame, stack[0], later, corrected, target, depth, maps,
                                            cubes, prepassed, mask)
        unfogged = None
        if planned.fog is not None:
            unfogged = corrected if corrected is not None else target
            corrected = self.screen.encode_fog(device, frame, planned, unfogged, depth, maps, cubes)
        elif self.screen.fog is not None:
            self.screen.fog.release()
            self.screen.fog = None
        picks = (
            self.picks.pick_targets(device, target.width, target.height)
            if planned.pick_events and self._can_pick
            else None
        )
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
                with begin_pass(frame, picks.ids, picks.z,
                                clear=(float(picktargets.NOTHING),) * 4 if drawn_first else None,
                                extra_colors=(picks.depth,), keep_depth=not drawn_first, rect=rect) as encoder:
                    self._pipelines.encode(device, encoder, plan.pick_draws, plan.frame_slot,
                                           self.pass_reads(None, maps, cubes), self.pass_state())
                drawn_first = False
            if drawn_first:
                with begin_pass(frame, picks.ids, picks.z, clear=(float(picktargets.NOTHING),) * 4,
                                extra_colors=(picks.depth,)):
                    pass
            reading = picks.copy_out(frame, [picktargets.pick_point(event) for event in planned.pick_events])
        if chain is not None:
            shown = None
            bright: Optional[Texture] = None
            if scene is not None:
                assert self.screen.temporal is not None
                from OpenGLContext.passes.bloom import BloomPass
                glow = (chain.bright, BloomPass.THRESHOLD) if planned.glow and chain.storage else None
                shown = self.screen.temporal.resolve(
                    frame,
                    scene,
                    corrected,
                    self.motion.encode_motion(device, frame, planned, depth, maps, cubes),
                    glow=glow,
                )
                bright = self.screen.temporal.glowed if shown is not None else None
                if self.skin.palette is not None:
                    self.motion.motion_buffers(device).keep(frame, self.skin.palette)
            if self.screen.temporal is not None:
                self.screen.temporal.stop_timing(frame)
            image = shown or corrected or (scene.color if scene is not None else chain.scene)
            self.screen.remember_frame(frame, planned, image, unfogged)
            self.bloom.encode_bloom(device, frame, chain, system.color, planned, image, bright)
        self.encode_overlay(context, frame, system.color)
        self._mirrors.end_sight(frame, (planned.stack or [planned])[0], self.shapes.held_worlds)
        if self.frame_state.frames % GROUP_FRAMES == 0:
            self._pipelines.let_go(self.frame_state.frames)
        self._quality.stop(frame, 1.0 if self.screen.temporal is None
                           else self.screen.temporal.driver.plan.effective_scale)
        frame.play()
        device.submit(frame.frame)
        gcpacing.collect_between_frames()
        self.shadows.remember_shadows(planned)
        if reading is not None and picks is not None:
            self.picks.queue_picks(reading, planned, picks.size, self.camera(context)[1], self._projection)
        elif planned.pick_events:
            # A device that cannot make the pick targets finds nothing under the pointer.
            self.picks.queue_picks(picktargets.PickRead(None, [False] * len(planned.pick_events)), planned,
                                   (target.width, target.height), self.camera(context)[1], self._projection)
        self.picks.deliver_ready_picks(context)
        self.ask_for_convergence(context)
        context.presentFrame()
        return True

    def encode_step(self, device: Device, frame: Frame, plan: 'Planned', index: int, target: Texture, depth: Texture,
                    reads: PassReads,
                    rect: Optional[tuple[int, int, int, int]], clear: Optional[tuple], keep_depth: bool,
                    prepassed: bool, mask: Optional[Texture], opening: bool = False) -> PassReads:
        """Record step ``index`` of the colour passes of ``plan`` into ``target`` and ``depth``, reading ``reads``; what
        the step after it reads.

        ``clear`` is the colour the pass starts from, None to keep what the target holds, ``prepassed`` whether the
        depth of the opaque surfaces is in ``depth`` already, ``mask`` the shadows traced for them, and ``opening``
        whether this is the first pass into ``target``, which draws the prepassed surfaces and their G-buffer.
        """
        step = plan.steps[index]
        if step.kind == 'backdrop':
            backdrop = self.backdrop_for(device, target.width, target.height, glassdraws.backdrop_format(target.format))
            backdrop.record(frame, target)
            glass = plan.steps[index + 1].draws if index + 1 < len(plan.steps) else []
            back_faces = self.encode_back_faces(device, frame, plan, glass, target, rect, reads)
            return reads._replace(backdrop=backdrop.texture,
                                  back_faces=None if back_faces is None else back_faces.color)
        if step.kind == 'weighted':
            targets = self.oit_targets(device, target.width, target.height)
            with begin_pass(frame, targets.accumulated, depth, clear=oittargets.CLEAR, keep_depth=True,
                            extra_colors=(targets.weights,), rect=rect) as encoder:
                self._pipelines.encode(device, encoder, step.draws, plan.frame_slot, reads, self.pass_state())
            targets.compose(frame, target)
            return reads
        sampling = step.kind == 'sampled'
        read = reads._replace(depth=depth if sampling else None, mask=mask,
                              sampled=self._sampled_prepass if prepassed else None,
                              second=self._shadow_mask.second if mask is not None and self._shadow_mask is not None
                              else None)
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
        with begin_pass(frame, target, depth, clear=clear, keep_depth=keep_depth, rect=rect,
                        depth_read_only=sampling) as encoder:
            self._pipelines.encode(device, encoder, before, plan.frame_slot, read, state, backwards=prepassed)
        if lit:
            self.encode_lit_gbuffer(device, frame, plan, target, depth, lit, read, rect, state, True)
            if after:
                with begin_pass(frame, target, depth, clear=None, keep_depth=True, rect=rect) as encoder:
                    self._pipelines.encode(device, encoder, after, plan.frame_slot, read, state, backwards=prepassed)
        return reads

    def encode_through(self, context: Any, device: Device, frame: Frame, plan: 'Planned', steps: list[int],
                       corrected: Optional[Texture],
                       target: Texture, depth: Texture, maps: Texture, cubes: Texture, prepassed: bool,
                       mask: Optional[Texture]) -> Optional[Texture]:
        """Record the ``steps`` of ``plan`` that draw what lets light through, over the corrected picture.

        ``corrected`` is put back into ``target``, which the glass then refracts and the blended surfaces cover; what
        follows reads ``target``, so no other corrected picture is returned.  Where the frame has reflections, those of
        the glass are made once it is drawn.
        """
        copier: Optional[glassdraws.Backdrop] = None
        if corrected is not None:
            copier = self.screen.copier_for(device, target)
            copier.copy_to(frame, corrected, target)
        reads = self.pass_reads(plan, maps, cubes)._replace(scatter=self._scattered.color if plan.scatter_draws
                                                            and self._scattered is not None else None)
        rect = self.part_rect(plan, target)
        for index in steps:
            reads = self.encode_step(device, frame, plan, index, target, depth, reads, rect, None, True, prepassed,
                                     mask)
            if plan.screen_space_options[1] and index and plan.steps[index - 1].kind == 'backdrop':
                reflected = self.screen.encode_glass_reflections(context, device, frame, plan, plan.steps[index].draws,
                                                                 target, depth, reads)
                copier = copier or self.screen.copier_for(device, target)
                copier.copy_to(frame, reflected, target)
        return None

    def unmade(self) -> int:
        """How many shapes, levels of detail and ray structures are still to be made."""
        return self.shapes.unbuilt + self._levels.warming + self._ray_scene.pending

    def rays_settling(self) -> bool:
        """Whether what the frame's rays meet is still being made: shapes the pass has not made, which the ray scene has
        not been given, or ray structures.
        """
        return self._ray_scene.made is not None and bool(self.unmade())

    def ask_for_convergence(self, context: Any) -> None:
        """Tell the context how many more frames a still camera wants for the history to converge, and how many shapes
        and ray structures are still to be made; ask for the next frame if either is more than 0.
        """
        pending = self._ray_scene.pending
        preparing = getattr(context, 'notePreparing', None)
        if preparing is not None:
            preparing(self.unmade())
        wanted = self.screen.converging()
        if self._first_load.due:
            wanted = max(wanted, 1)
        if self.environment.grid is not None:
            wanted = max(wanted, self.environment.grid.frames_to_settle(self.environment.grid_paths))
        note = getattr(context, 'noteConvergence', None)
        if note is not None:
            note(wanted)
        if wanted > 0 or pending > 0:
            trigger = getattr(context, 'triggerRedraw', None)
            if trigger is not None:
                trigger(0)

    @staticmethod
    def part_rect(plan: 'Planned', target: Texture) -> Optional[tuple[int, int, int, int]]:
        """The rectangle of ``target`` the plan's part is drawn into, from the lower left, or None for a plan that draws
        the whole of it.
        """
        part = plan.part
        if part is None:
            return None
        rect = tuple(int(each) for each in part.rect)
        return None if rect == (0, 0, target.width, target.height) else cast(tuple[int, int, int, int], rect)

    def encode_mirror_view(self, device: Device, frame: Frame, plan: 'Planned', maps: Texture, cubes: Texture) -> None:
        """Draw a mirror view into its tile of the atlas: the tile and its gutter cleared to nothing, then the plan's
        draws within the tile.

        The first view of a frame copies the atlas aside when a mirror seen in a mirror view will read it, and the last
        makes the blurred levels. The mirrors in a mirror view read the copy: a pass may not read the texture it draws
        into.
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
            # Where each fragment traces rays, the surfaces of the static store that are not masked have their depth
            # written first, so that each pixel is shaded once, by the draw that shows.
            primed = [each for each in draws if each.run_key is not None and not each.cutout] if traced else []
            if primed:
                with frame.render_pass(None, atlas.depth, clear=None, keep_depth=True) as encoder:
                    encoder.set_area(*plan.tile)
                    self._pipelines.encode(device, encoder, primed, plan.frame_slot, reads,
                                           state._replace(depth_only=True))
                for each in primed:
                    each.prepassed = True
                draws = _over_prepass(draws)
                # The surfaces the prepass drew are drawn in a pass of their own that does not write the depth; what is
                # drawn ahead of the last of them is in the pass before it, and the rest after.
                last = max(index for index, each in enumerate(draws) if each.prepassed)
                passes = [(1, [each for each in draws[:last] if not each.prepassed], False),
                          (2, [each for each in draws if each.prepassed], True), (1, draws[last + 1:], False)]
            else:
                passes = [(0, draws, False)]
            for primed_state, those, read_only in passes:
                if not those:
                    continue
                with frame.render_pass(atlas.color, atlas.depth, clear=None, keep_depth=True,
                                       depth_read_only=read_only) as encoder:
                    encoder.set_area(*plan.tile)
                    self._pipelines.encode(device, encoder, those, plan.frame_slot, reads,
                                           state._replace(primed=primed_state))
        if plan.mipmap_atlas:
            atlas.mipmap(frame)

    def atlas_texture(self, device: Device, reads: PassReads) -> Texture:
        """The atlas ``reads`` names, or a one texel stand-in where there is none."""
        if reads.atlas is not None:
            return reads.atlas
        if self._no_atlas is None:
            self._no_atlas = device.create_texture(1, 1, mirroratlas.FORMAT, TextureUsage.SAMPLED)
            self.forget_bindings()
        return self._no_atlas

    def encode_fill(self, device: Device, encoder: RenderPassEncoder, frame_slot: int) -> None:
        """Draw the fill colour of the frame block ``frame_slot`` and the far depth over the area the pass draws into.
        """
        from OpenGLContext.windowsystem.devicewindow import COLOR_FORMAT, DEPTH_FORMAT

        color = HDR_FORMAT if self._hdr else COLOR_FORMAT
        key = ('fill', color)
        if key not in self._pipelines.made:
            self._pipelines.made[key] = device.create_pipeline(pipelines.description(
                pipelines.OVERWRITE_DEPTH,
                program=self._pipelines.lit_program(device, 'depth_reset_vertex', 'fill_fragment',
                                                    traced=self.frame_state.traced),
                bind_groups=(FRAME_GROUP,), color_format=color, depth_format=DEPTH_FORMAT))
        pipeline = self._pipelines.made[key]
        frames = self.uploads.frame_buffer
        assert frames is not None
        encoder.set_pipeline(pipeline)
        encoder.set_bind_group(0, self._pipelines.group_for(
            device, pipeline, 0, ('fill-frame', color),
            functools.partial(DevicePipelines.frame_bindings, self.draw_sources())),
            offsets=(frame_slot * self.uploads.frame_stride,))
        encoder.draw(3)

    def reset_depth(self, device: Device, frame: Frame, depth: Texture,
                    rect: Optional[tuple[int, int, int, int]]) -> None:
        """Put the far depth in ``rect`` of ``depth``, from the lower left (all of it where None), where a layer clears
        the depth buffer.
        """
        key = ('depth-reset', depth.format)
        if key not in self._pipelines.made:
            self._pipelines.made[key] = device.create_pipeline(pipelines.description(
                pipelines.OVERWRITE_DEPTH,
                program=self._pipelines.lit_program(device, 'depth_reset_vertex', traced=self.frame_state.traced),
                color_format=None,
                depth_format=depth.format))
        with begin_pass(frame, None, depth, keep_depth=True, rect=rect) as encoder:
            encoder.set_pipeline(self._pipelines.made[key])
            encoder.draw(3)

    def scatter_targets(self, device: Device, width: int, height: int) -> scattertargets.ScatterTargets:
        """The scatter buffer for a frame of this size, made again when it changes."""
        if self._scatter is None or self._scatter.size != (width, height):
            self._scatter = scattertargets.ScatterTargets(device, width, height)
            self.forget_bindings()
        return self._scatter

    def scatter_texture(self, device: Device, draw: Draw, state: PassState, reads: PassReads) -> Texture:
        """The scatter buffer ``draw`` reads in a pass of ``state``: the frame's for an opaque or glass draw of a colour
        pass, an empty one for the rest.

        The blended draws, the pick draws and the scatter pass itself read none, as the GL pass binds the buffer only
        while it draws the opaque and transmissive shapes.  Glass that measures its thickness
        (:func:`~OpenGLContext.passes.device.glassdraws.measures`) reads the back faces of the frame's glass in its
        place.
        """
        if state.scattering or state.back_facing:
            pass
        elif glassdraws.measures(draw):
            # The binding holds back faces for such a draw, the empty buffer where there are none to read.
            if reads.back_faces is not None:
                return reads.back_faces
        elif reads.scatter is not None and not draw.blended and not draw.pick:
            return reads.scatter
        if self._no_scatter is None:
            self._no_scatter = scattertargets.empty_buffer(device)
            self.forget_bindings()
        return self._no_scatter

    def encode_back_faces(self, device: Device, frame: Frame, plan: 'Planned', glass: Sequence[Draw], target: Texture,
                          rect: Optional[tuple[int, int, int, int]],
                          reads: PassReads) -> Optional[glassdraws.BackFaces]:
        """Draw the back faces of the draws of ``glass`` into the back faces of ``target``'s size, within ``rect``; the
        back faces drawn into, or None.

        None where none of the draws has back faces to measure
        (:func:`~OpenGLContext.passes.device.glassdraws.back_face_draws`) or the device cannot render to the target's
        format, and the glass then keeps its declared thickness.
        """
        drawn = glassdraws.back_face_draws(glass)
        if not drawn or not self._scatter_fits:
            return None
        if self._back_faces is None or self._back_faces.size != (target.width, target.height):
            self._back_faces = glassdraws.BackFaces(device, target.width, target.height)
            self.forget_bindings()
        with begin_pass(frame, self._back_faces.color, self._back_faces.depth, clear=glassdraws.BackFaces.CLEAR,
                        rect=rect) as encoder:
            self._pipelines.encode(device, encoder, drawn, plan.frame_slot, reads, self.pass_state(back_facing=True))
        return self._back_faces

    def flushAsyncPicks(self, mode: Any = None) -> int:
        """Deliver every pick in flight, waiting for the GPU; the number of batches.

        For a caller that has to act on a click before it goes on, or a test that asserts the click arrived;
        :meth:`~OpenGLContext.context.Context.flushPendingPicks` calls it, as it calls the GL pass's of the
        same name.  ``mode`` is the GL pass's argument and is not used.
        """
        return self.picks.flush()

    def _fit(self, device: Device) -> None:
        """Choose what this pass draws with from what ``device`` can do, and log what it leaves out."""
        self._fitted = device
        self.statics.layers_bound = layers_fit(device.texture_stage_limit)
        self._depth_loads = device.depth_texel_reads
        self.screen.fit(device)
        self._can_pick = device.can_render_to(picktargets.DEPTH_FORMAT)
        self._scatter_fits = device.can_render_to(scattertargets.COLOR_FORMAT)
        if not self._can_pick:
            log.warning('%s cannot render to %s: a pointer event finds no object', device.description,
                        picktargets.DEPTH_FORMAT.value)
        if not self.statics.layers_bound:
            log.warning(
                '%s binds %d sampled textures to a stage: a surface with texture layers is drawn as its material alone',
                device.description,
                device.texture_stage_limit,
            )

    def _forget(self, device: Device) -> None:
        """Drop what was made on another device: a context that was given a new one starts again.

        A pick still in flight is answered with nothing found, since the texels it was reading went with the device.
        """
        self.picks.answer_without_texels()
        self._reset_device_state()
        self.frame_state.device = device

    def skin_palette(self) -> jointpalette.SkinPalette:
        """The device's joint palette (:meth:`~OpenGLContext.passes.device.skinstage.DeviceSkin.skin_palette`), which
        crowds ask the drawing pass for.
        """
        return self.skin.skin_palette()

    def _renewed_skin(self, device: Device) -> DeviceSkin:
        """The skin of the parts made for ``device``, which the pass is made ready for."""
        self._forget(device)
        return self.skin

    @property
    def quality_ladder(self) -> qualitypacer.QualityPacer:
        """The quality ladder of the pass (``quality.adapt``), whose ``target_milliseconds`` an application may set."""
        return self._quality

    # -- working out the frame ---------------------------------------------
    #: The far plane of a frame whose shapes all have bounds, as the GL pass trims it: past the 100 units of its
    #: background, a negative depth that the perspective matrix reads as a plane that depth never reaches.
    TRIMMED_DEPTH = -(101 * 1.01)

    def camera(self, context: Any, trim: Optional[float] = None, platform: Any = None
               ) -> tuple[np.ndarray, np.ndarray]:
        """``(projection, model_view)`` of the view platform, row-vector, the projection trimmed to ``trim`` where
        given.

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

        A frame of several views or an X3D layer stack is drawn as its parts
        (:mod:`~OpenGLContext.passes.device.frameparts`); the answer is then the plan of the part navigation drives,
        whose ``stack`` holds the plan of every part, bottom first.
        """
        device = self.frame_state.device
        assert device is not None
        self.frame_state.frames += 1
        self.shapes.new_frame()
        if self.screen.temporal is not None:
            self.screen.temporal.next_frame()
        # What the application pins to the camera, such as a first-person weapon, is posed here as the GL pass poses it:
        # the view platform is settled and nothing has been gathered.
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
        # A capture (a generated texture, a zone probe) is seen from where no mirror was drawn for, so its mirrors
        # reflect the probe.
        self._mirrors.reading = {}
        self.frame_state.picking = bool(context.getPickEvents())
        window = context.windowsystem.drawableSize()
        parts = frameparts.frame_parts(context, walked, self._part_state, window)
        self.environment.update_probe_grid(context, scene, walked, device,
                               off=self.screen.traced_gi(context, device)
                               and self.screen.screen_space_options(context)[2])
        self._water_traced = parts is None and self.traced_water(context, device)
        self._mirrors_traced = (parts is None and self.screen.traced_reflections(context, device)
                                and self.screen.screen_space_reason is None and self.screen.reflections_reason is None)
        if not tracedwater.supported(device) and renderoptions.option_flag(context, 'water.traced'):
            self.frame_state.note(
                'ray-water', 'water.traced is off: %s traces no rays over a table of textures' % (device.description,)
            )
        bound = None
        if parts is None:
            # A frame of one part draws the generated textures before its camera is bound, from the one the last frame
            # left.
            self.face_billboards(walked, None, window)
        else:
            # The cameras of a stack's layers are bound and its Billboards turned toward them before anything is drawn,
            # as the GL pass turns them before the generated textures.
            walked, bound = self.stage_stack(context, scene, walked, parts, window)
        self.environment.upload_waiting_lights()
        self.shapes.find_shared(walked.shapes)
        generated = self.plan_generated(context, scene, walked, parts)
        zone_captures = self.environment.plan_zone_captures(context, scene, walked)
        probe_captures = self.environment.plan_probe_captures(context, scene, walked)
        captures = zone_captures + probe_captures + generated
        if parts is None:
            navigation = self.bind_cameras(context, scene, walked)
            walked = self.level_walk(walked, None, window)
            self.face_billboards(walked, None, window)
            walked = self.sense(walked, None, window)
            self.place_layouts(walked, None, window)
            mirror_views = self._mirrors.plan_views(self.mirror_frame(context), scene, walked, None, window)
            planned = self.prepare_part(context, scene, walked, ViewRequest(window, navigation, main=True))
            self._mirrors.shade(planned, mirror_views)
            self._mirrors.shade(planned, [each for each in generated if each.of_frame])
            captures = captures + mirror_views
            self.shadows.plan_capture_shadows(context, walked, planned, zone_captures, probe_captures)
        else:
            if self.screen.temporal_wanted(context):
                self.frame_state.note(
                    'temporal-views',
                    'quality.temporalAA resolves a window of one view: a window of several views or of layers is '
                    'drawn without it',
                )
            if (renderoptions.option_choice(context, 'occlusion.method') != 'off'
                or renderoptions.option_choice(context, 'reflections.method',
                                               renderoptions.Drawing(device=True)) != 'off'
                    or renderoptions.option_choice(context, 'gi.method', renderoptions.Drawing(device=True)) != 'off'):
                self.frame_state.note(
                    'screen-space-views',
                    'occlusion, reflections and gi correct a window of one view: '
                    'a window of several views or of layers is drawn without them',
                )
            planned = self.prepare_stack(context, scene, walked, parts, window, bound)
            self._mirrors.shade(planned, self._stack_mirrors)
            self._mirrors.shade(planned, [each for each in generated if each.of_frame])
            captures = captures + self._stack_mirrors
            self.shadows.plan_capture_shadows(context, walked, planned, zone_captures, probe_captures)
        planned.generated_plans = captures
        planned.pick_events = self.picks.pick_events(context)
        if planned.pick_events:
            stack = planned.stack or [planned]
            paths: list[Any] = []
            for each in stack:
                each.pick_draws, found = self.picks.pick_draws(
                    each.draws_of_shapes + [d for d in each.draws if d.kind == 'node'], len(paths)
                )
                paths.extend(found)
            planned.pick_paths = paths
        self.shapes.finish_build()
        return planned

    def forget_gone_nodes(self) -> None:
        """Where the walk was made again and the watched ids have outgrown what is drawn, watch again what is still
        drawn from.
        """
        found = self._scene_walk.generation
        if found == self._watched_at:
            return
        self._watched_at = found
        if self._changes.overgrown():
            self._changes.rebuild(self.watch_live)

    def watch_live(self) -> None:
        """Watch the nodes of what is held from frame to frame: the paths and pictures of the static store's entries,
        and the lamps.
        """
        self._lamp_table.forget_places()
        for entry in self._store.entries():
            path = entry.path()
            if path is not None:
                self._changes.watch_path(path)
            # Watched with no path too: a shape that comes back at a new path is held by the same static.
            self._changes.watch(node for node, _image in entry.static.pictures)

    def bind_nodes(self) -> None:
        """Bind the nodes of the scene that are bound to the context that draws them (a TimeSensor that polls the clock,
        a KeySensor) once each, where the walk was made again.
        """
        found = self._scene_walk.generation
        if found == self._bound_at:
            return
        self._bound_at = found
        for node in self._scene_walk.bindable:
            if node not in self._bound:
                self._bound.add(node)
                node.bind(self.context)

    def plan_generated(self, context: Any, scene: Any, walked: Any,
                       parts: Optional[list[frameparts.Part]] = None) -> list['Planned']:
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
                self._failures.succeeded(node)
            except Exception:  # noqa: BLE001 one texture's failure must not take the frame with it
                reraise_if_strict()
                self._failures.failed(node, 'the generated texture %r could not be drawn', node)
            schedule.finished(node)
        return plans

    def plan_capture(self, context: Any, scene: Any, walked: Any, node: Any, paths: list[Any],
                     parts: Optional[list[frameparts.Part]] = None) -> list['Planned']:
        """The plans that draw ``node``: its own scene (a ``RenderedTexture``'s) or the frame's, without the shapes in
        ``paths``.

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
            seen = framescene.walk(own.renderedChildren(), {})
        platform = context.getViewPlatform()
        found = None
        viewpoint = getattr(node, 'viewpoint', None)
        if isinstance(node, x3dnodes.RenderedTexture) and viewpoint:
            held = next((path for path in seen.viewpoints if path[-1] is viewpoint), None)
            found = camera_at(viewpoint, None if held is None else held.transformMatrix())
        plans = []
        for capture in generatedtargets.capture_cameras(node, paths, platform, found):
            part = frameparts.Part(View(), capture.camera, (0, 0) + capture.size)
            part.shape_mask = [not any(path is held for held in paths) for _shape, path in seen.shapes]
            if parts and walked.layer_sets and seen is walked:
                table = frameparts.layers.PathLayers([path for _shape, path in seen.shapes])
                drawn = table.layer_mask(next((each for each in parts if each.navigated), parts[0]).node)
                part.shape_mask = [
                    kept and bool(in_layer) for kept, in_layer in zip(part.shape_mask, drawn, strict=True)
                ]
            part.clip = 'flipped'
            visible = self._part_state.restrict(seen, part)
            if isinstance(node, x3dnodes.RenderedTexture):
                # A picture's own background and fog stand in for the bound ones.
                for field_name, attribute in (('background', 'backgrounds'), ('fog', 'fogs')):
                    chosen = getattr(node, field_name, None)
                    if chosen:
                        setattr(visible, attribute, [(chosen, nodepath.NodePath([chosen]))])
            # The headlight is that of the scene that is drawn: the NavigationInfo it binds, none for a ``scene`` that
            # has none.
            navigation = binding.current_path(list(seen.navigations))
            plan = self.prepare_part(context, scene, visible, ViewRequest(
                capture.size, None if navigation is None else navigation[-1], part, capturing=True, shadows=False,
                reads_shadows=False))
            plan.steps = self.capture_steps(plan.steps)
            plan.capture = (node, target, capture.face)
            plan.of_frame = not (isinstance(node, x3dnodes.RenderedTexture) and own)
            plans.append(plan)
        return plans

    @staticmethod
    def capture_steps(steps: list[Step]) -> list[Step]:
        """The colour passes of a generated texture's drawing: ``steps`` without the copy of the opaque picture that
        glass refracts.

        GL draws a transmissive surface in a generated texture as an opaque one, with no transmission (:meth:`mesh_draw`
        makes the draw so), so no copy of the picture is made for glass to refract.  The runs of blended draws are as
        the frame's: through the targets of order-independent transparency where the definition has it on.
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

    def stage_stack(self, context: Any, scene: Any, walked: Any, parts: list[frameparts.Part],
                    window: tuple[int, int]) -> tuple[Any, Any]:
        """Bind the cameras of a stack's parts and turn its Billboards toward them; ``(walked, the bound
        NavigationInfo)``.

        The viewpoint and navigation the context's camera binds are the navigated layer's.  A layer navigation does not
        drive is seen from the viewpoint it binds, or from X3D's default.  ``walked`` is the walk again where choosing
        the levels of the LOD nodes for these cameras changed one.
        """
        navigated = next((part for part in parts if part.navigated), parts[0])
        bound = self.bind_cameras(context, scene, self._part_state.restrict(walked, navigated))
        walked = self.level_walk(walked, parts, window)
        for part in parts:
            if not part.driven:
                part.camera = self._part_state.cameras.camera(
                    part.node, [p for p in walked.viewpoints if frameparts.layers.layer_of(p) is part.node])
        self.face_billboards(walked, parts, window)
        return self.sense(walked, parts, window), bound

    def prepare_stack(self, context: Any, scene: Any, walked: Any, parts: list[frameparts.Part],
                      window: tuple[int, int], bound: Any) -> 'Planned':
        """The plans of the parts of a frame, bottom first, and the one navigation drives with ``stack`` set.

        ``walked`` and ``bound`` are what :meth:`stage_stack` answered.  The layout nodes are placed for the cameras of
        the parts that draw them, before any part is planned.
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
                    plan.shadow_block = shadowlayers.pack_shadows(primary.shadows, plan.model_view,
                                                                  lamp_index=plan.lamp_index)
        primary.stack = plans
        return primary

    def level_walk(self, walked: Any, parts: Optional[list[frameparts.Part]], window: tuple[int, int]) -> Any:
        """``walked``, or the walk of the scene again where choosing the LOD nodes' levels for this frame's cameras
        changed one.

        The cameras are the context's, or those of each part of the frame; a node draws the finest level any of them
        asks for, as the GL pass chooses.
        """
        if not walked.levelled:
            return walked
        from OpenGLContext.scenegraph import lod  # noqa: PLC0415 kept with its use

        viewers = []
        for part, projection, model_view in self.part_cameras(parts, window):
            platform = self.context.getViewPlatform() if part is None or part.camera is None else part.camera
            viewers.append(lod.viewer_for(platform, model_view, projection))
        if len(self._levelled) != len(walked.levelled) or any(
            a is not b for a, b in zip(self._levelled, walked.levelled, strict=True)
        ):
            self._levelled, self._level_generation = list(walked.levelled), self._level_generation + 1
            self.shapes.level_nodes = frozenset(path[-1] for path in self._levelled)
            self._level_stamp.forget()
            for path in self._levelled:
                self._level_stamp.watch_path(path)
        self._levels.warm = self.frame_state.loading
        scale = 1.0 if self.screen.temporal is None else float(self.screen.temporal.driver.plan.effective_scale)
        scale *= self._quality.measure(self.context, 'quality.levelDetail')
        viewers = [lod.at_scale(viewer, scale) for viewer in viewers]
        if not self._levels.choose(walked.levelled, viewers, self._level_generation, ready=not self.shapes.unbuilt,
                                   motion=self._level_stamp.count):
            return walked
        return self._scene_walk.walked(self._nodes)

    def part_cameras(self, parts: Optional[list[frameparts.Part]], window: tuple[int, int]
                     ) -> Iterator[tuple[Optional[frameparts.Part], Any, Any]]:
        """``(part, projection, model_view)`` of each part of the frame; of the context's camera, with a part of None,
        where the frame is one part.
        """
        for part in ([None] if parts is None else parts):
            with (contextlib.nullcontext() if part is None else frameparts.camera_context(part, window)):
                projection, model_view = self.camera(self.context, None, None if part is None else part.camera)
            yield part, projection, model_view

    def sense(self, walked: Any, parts: Optional[list[frameparts.Part]], window: tuple[int, int]) -> Any:
        """Tell the scene's environmental sensors and pick sensors what they sense from this frame's cameras, as the GL
        pass does; ``walked``, or the walk again where what they set off changed it.

        The viewer is the camera navigation drives, and a box is in view where it is within any part's frustum.
        """
        if walked.environment_sensors:
            from OpenGLContext import frustum  # noqa: PLC0415 kept with its use
            from OpenGLContext.scenegraph import x3dsensors  # noqa: PLC0415 kept with its use

            cameras = list(self.part_cameras(parts, window))
            active = next((model_view for part, _projection, model_view in cameras
                           if part is None or part.navigated), cameras[0][2])
            with contextlib.suppress(np.linalg.LinAlgError):  # a view scaled to nothing has no pose to sense
                x3dsensors.sense(
                    walked.environment_sensors, self._scene_walk.node_paths(),
                    np.linalg.inv(np.asarray(active, dtype=np.float64)),
                    [frustum.Frustum.fromViewingMatrix(np.dot(model_view, projection).astype('f'), normalize=1).planes
                     for _part, projection, model_view in cameras])
        if walked.pick_sensors:
            from OpenGLContext.scenegraph import x3dpicking  # noqa: PLC0415 kept with its use

            x3dpicking.sense(walked.pick_sensors, self._scene_walk.node_paths())
        if walked.environment_sensors or walked.pick_sensors:
            return self._scene_walk.walked(self._nodes)
        return walked

    def face_billboards(self, walked: Any, parts: Optional[list[frameparts.Part]], window: tuple[int, int]) -> None:
        """Turn the scene's Billboards toward the camera, as the GL pass turns them once a frame.

        A frame of one part turns them toward the context's camera.  A frame of parts turns those of each layer toward
        the camera of the first part that draws the layer, and those of no layer toward the first part's; a window of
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
            mine = [path for path in walked.billboards if not walked.layer_sets
                    or frameparts.layers.layer_of(path) is node]
            with frameparts.camera_context(part, window):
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
    def reads_shadows(parts: list[frameparts.Part], part: frameparts.Part, navigated: frameparts.Part) -> bool:
        """Whether ``part`` reads the shadow maps: every part of a frame that is not a stack, and the parts of the
        navigated layer of one.
        """
        return part.layer is None or part.node is navigated.node

    def place_layouts(self, walked: Any, parts: Optional[list[frameparts.Part]], window: tuple[int, int]) -> None:
        """Place the ``LayoutLayer``, ``LayoutGroup`` and ``ScreenGroup`` nodes for the camera and rectangle of the part
        that draws each.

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
            with frameparts.camera_context(part, window):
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
                return next((eye for eye, part in zip(eyes, parts) if part.navigated),
                            eyes[0]) if parts[0].layer is None else None
            return eyes[index]

        layout.place_layouts(walked.placed, eye_of)

    def prepare_part(self, context: Any, scene: Any, walked: Any, request: ViewRequest) -> 'Planned':
        """The plan of the view ``request`` asks for: its draws, blocks and, where it asks for them, its shadow maps.

        ``walked`` is what the view draws.  The camera is that of the request's part, or the context's for a frame of
        one part.
        """
        with contextlib.ExitStack() as scope:
            if request.part is not None:
                scope.enter_context(frameparts.camera_context(request.part, request.window))
            return self._prepare_part(context, scene, walked, request)

    def _prepare_part(self, context: Any, scene: Any, walked: Any, request: ViewRequest) -> 'Planned':
        device = self.frame_state.device
        assert device is not None
        part, window, main = request.part, request.window, request.main
        platform = None if part is None else part.camera
        projection, model_view = self.camera(context, None, platform)
        self._projection = projection
        size = window if part is None else (part.rect[2], part.rect[3])
        shown = tonemapping.display(context, scene)
        # A glTF scene whose lights are in absolute units has a metered exposure, which the lit surfaces are scaled by;
        # the sky applies it itself (HDRBackground._effective_exposure).
        lit_exposure = shown.exposure * float(getattr(context, 'gltf_exposure', 1.0))
        chosen = renderoptions.option_choice(context, 'lighting')
        lighting.use(chosen)
        x3d_lit = lighting.scene_x3d_lit(scene, chosen)
        shaded = shading.frame_shading(context, scene)
        wire = {'point': 'point', 'wireframe': 'line'}.get(shaded)
        if part is not None and part.view.style.wireframe:
            wire = 'line'
        ambient = framescene.scene_ambient(context, x3d_lit)
        lamps = [(node, path, None) for node, path in walked.lights]
        headlight = framescene.has_headlight(len(lamps), x3d_lit, request.navigation,
                                             renderoptions.option_choice(context, 'headlight'))
        lights, slots = self._lamp_table.rows(walked.lights, headlight, model_view)
        shadowing = renderoptions.option_flag(context, 'shadows')
        facts = self.shadows.lamp_facts(lamps, slots)
        dedicated = facts.dedicated
        if self.frame_state.traced:
            rayshadows.mark_sampled(lamps, slots, lights, dedicated)
        if main and shadowing:
            self._ray_mask = dedicated
        # A light whose ``global`` is false lights only the descendants of its parent: each draw is told the lights it
        # is outside.
        projector_block, projector_scopes = self.projectors(device, walked)
        scopes = lightscope.ScopeMasks(facts.scoped + projector_scopes)
        self.background.follow_background(walked, x3d_lit)
        sky = self.environment.frame_light(context, shown.document, bool(lamps), model_view, walked)
        environment_scope = self.environment.environment_scopes(walked)
        glow = renderoptions.option_flag(context, 'bloom', renderoptions.Drawing(device=True))
        fog = framescene.fog_parameters(binding.current_path([p for _n, p in walked.fogs]))
        fill = None if part is None or not (part.layer is None or part.layer.bottom) else part.view.style.clear_colour()
        sky_draws = (
            [] if fill is not None else self.background.background_draws(device, walked, model_view, shown.exposure)
        )

        sources = self.local_sources(walked)
        self._zones.view(model_view, facts.slot_lights)
        if not request.capturing:
            # A drawing that is not the window's is made with what the window's view hides.
            self._hidden = self._zones.hidden_at(self._zones.camera_point()) if self._zones else frozenset()
        view = ShapeView(request, model_view, projection, (int(size[0]), int(size[1])), wire, scopes, environment_scope,
                         sources, self._hidden,
                         staticstore.frustum_planes(model_view, projection),
                         part is not None and part.clip == 'flipped',
                         functools.partial(self.environment.zone_probe_layer, capturing=request.zone_capturing))
        shapes = self.last_view = self.shapes.shape_draws(device, walked.shapes, view)
        draws, crowd_draws, crowd_casters, crowd_shapes = (
            shapes.draws,
            shapes.crowd_draws,
            shapes.crowd_casters,
            shapes.crowd_shapes,
        )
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
            self.screen.note_camera_cut(context, platform)
            resolved_at = self.screen.begin_temporal(context, scene, platform, projection, model_view, window)
            if resolved_at is not None:
                assert self.screen.temporal is not None
                clip_projection = self.screen.temporal.jitter(projection)
                self.screen.temporal.end()
        options = self.screen.screen_space_options(context) if main and not request.capturing else (False, False, False)
        screen_space = any(options)
        # The lamps of glowing shapes have shadow maps where shadows are drawn and not traced, after the lights that
        # cast.
        lamp_maps = shadowing and not self.frame_state.traced
        emitted = self.emissive_lights(context, shapes,
                                       max(0, shadowlayers.MAX_SHADOW_LIGHTS - len(facts.casting)) if lamp_maps else 0)
        if emitted is not None:
            if lamp_maps:
                emitted = emitted.brightest_first()
            apart = self._quality.measure(context, 'lights.mergeDistance')
            if apart > 0.0:
                emitted = emitted.merged_beyond(np.linalg.inv(np.asarray(model_view, dtype=np.float64))[3, :3], apart)
        emitted_rows = None if emitted is None else emitted.rows(model_view, sampled=self.frame_state.traced)
        fogged = None
        if main and not request.capturing and fogpasses.supported(device):
            fogged = fogpasses.plan_for(context, device, walked, lights, headlight, self._ray_mask, lit_exposure,
                                        model_view, projection, clip_projection,
                                        more=emitted_rows, sky=fogpasses.sky_for(self.environment.lit_by, walked),
                                        rays=self.frame_state.traced,
                                        halos=self._quality.number(context, 'fog.haloLights'))
        if fogged is not None:
            fog = fogpasses.NO_FOG
        shades_water = (
            main and not request.capturing and self._water_traced and any(tracedwater.eligible(each) for each in draws)
        )
        bloom = (
            request.capture_hdr or glow or resolved_at is not None or screen_space or fogged is not None or shades_water
        )
        target_size = window if resolved_at is None else resolved_at
        frame_clip = (framescene.cube_face_clip(projection) if part is not None and part.clip == 'flipped'
                      else framescene.device_clip(clip_projection))
        frame_view = (0.0, 0.0, 0.0, 0.0) if part is None else frameparts.area_of(part, window[1])
        frame_block = framescene.pack_frame(
            frame_clip,
            lights, ambient, lit_exposure,
            tonemapping.operator_code(shown.operator),
            tonemapping.color_space_code(shown.color_space) != 0,
            document=shown.document, fog=fog, viewport=size,
            ibl=sky[0], eye_to_world=sky[1], hdr=bloom,
            x3d=(*framescene.x3d_shading(shaded, shown.color_space)[:3], request.capture_glow),
            projectors=projector_block, view=frame_view,
            target=target_size, fill=fill or (0.0, 0.0, 0.0, 0.0),
            lod_bias=0.0 if resolved_at is None else self.screen.temporal_bias(),
            more_lights=0 if emitted is None else len(emitted), weather=self.weather_block(walked),
            environment_turn=self.environment.environment_turn(walked),
            flipped=part is not None and part.clip == 'flipped')
        view_lights = lighttiles.view_lights(
            lights, frame_clip, framescene.frame_area(frame_view, target_size),
            more=emitted_rows, select_from=renderoptions.option_integer(context, 'lights.sampleFrom'),
            on_device=lightbinning.supported(device))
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
            if shades_water and tracedwater.eligible(each):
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
        opaque = (
            crowd_draws
            + self.shapes.collapse(device, opaque, shapes.crowd_used + len(shapes.stored_slots))
            + [run for run in stored_runs if not lets_through(run)]
        )
        glass.extend(run for run in stored_runs if run.glass)
        # A shape with a BlendMode or DepthMode is drawn after the rest, as the GL pass orders them.
        opaque.sort(key=_has_modes)
        if not shapes.node_shapes:
            self.layer_nodes.swarm_hold.clear()
            self.layer_nodes._node_swarms().form([])            # with no layer node the swarms still age
        node_frame = None if not shapes.node_shapes else nodedrawers.NodeFrame(
            device, np.asarray(model_view, dtype=np.float64), np.asarray(projection, dtype=np.float64),
            framescene.cube_face_clip(projection) if part is not None and part.clip == 'flipped'
            else framescene.device_clip(clip_projection),
            lit_exposure, tonemapping.operator_code(shown.operator),
            tonemapping.color_space_code(shown.color_space) != 0,
            shown.document,
            fog if binding.current_path([p for _n, p in walked.fogs]) is not None else instancedgl.DEFAULT_FOG,
            size if resolved_at is None else resolved_at, mirrored=part is not None and part.clip == 'flipped',
            serial=self.frame_state.frames, hdr=bloom,
            lights=lighttiles.strongest_rows(lights, framescene.LAYER_LIGHTS),
            window_height=target_size[1],
            origin=(0, 0) if part is None else (int(part.rect[0]), int(part.rect[1])), scopes=scopes, clips=self._clips,
            view=None if part is None else part.view,
            fog_bound=binding.current_path([p for _n, p in walked.fogs]) is not None, weather=self._weathered,
            sky_light=environmentprobe.mean_radiance(None if self.environment.lit_by is None
                                                     else self.environment.lit_by.source))
        layered = self.layer_nodes.node_draws(device, node_frame, shapes.node_shapes) if node_frame is not None else []
        solid = sky_draws + opaque + [each for each in layered if not each.blended]
        blended.extend(each for each in layered if each.blended)
        blended.extend(self.storing.stored_through([run for run in stored_runs if run.blended], shapes.stored_slots,
                                                   blended, model_view))
        blended.sort(key=lambda d: d.depth)
        planned = Planned(solid + glass + blended, frame_block)
        planned.lamp_base, planned.lamp_lights = len(lights), emitted if lamp_maps else None
        if node_frame is not None:
            node_frame.lighting = self._lighting_of(planned)
        planned.view_lights = view_lights
        planned.steps = self.plan_steps(solid, glass, blended, apart=screen_space)
        planned.part = part
        planned.fill = fill is not None
        planned.clear = self.background.solid_background(walked, planned.clear, shown, bloom)
        planned.model_view = model_view
        planned.projection = projection
        planned.draws_of_shapes = [each for each in draws if not each.shadow_only]
        planned.stored = stored
        planned.stored_walk = shapes.stored_snapshot
        planned.ray_proxies = (
            self._ray_scene.proxy_statics(walked, functools.partial(self.statics.static_for, device))
            if walked.ray_proxies
            else []
        )
        planned.stored_by_shape = self.storing.frame_entries[1] if self.storing.frame_entries is not None else {}
        planned.loose_casters = casters
        planned.stored_casters = planned_stored_casters
        planned.crowd_casters = crowd_casters
        planned.crowd_draws = crowd_draws
        planned.traced_reflections = options[1] and self.screen.traced_reflections(context, device)
        planned.water_draws = sorted(water, key=lambda d: -d.depth)
        planned.traced_occlusion = options[0] and self.screen.traced_occlusion(context, device)
        planned.traced_gi = options[2] and self.screen.traced_gi(context, device)
        planned.crowd_shapes = crowd_shapes
        planned.node_frame = node_frame
        planned.node_casters = [(drawer, path) for shape, path, node in shapes.node_shapes
                                if (drawer := self.layer_nodes.drawer_of(device, node)) is not None and drawer.casts
                                and shadowmath.casts_shadow(shape)]
        if self.frame_state.traced:
            # What a layer node stands for in the ray scene is met by the rays of the surfaces, and is not drawn into
            # the maps.
            planned.proxy_casters = [each for each in planned.node_casters if each[0].ray_proxies(each[1]) is not None]
            planned.node_casters = [each for each in planned.node_casters if each not in planned.proxy_casters]
        #: The layer nodes among them that are not the geometry of a shape: the shapes' casters are in the walk's own
        #: list.
        planned.layer_casters = [
            (node, path)
            for shape, path, node in shapes.node_shapes
            if shape is node and any(drawer.node is node for drawer, _path in planned.node_casters)
        ]
        bound = binding.current_path([p for _n, p in walked.backgrounds])
        if bound is not None and self.background.background_opacity(bound[-1]) < 1.0:
            planned.clear = (0.0, 0.0, 0.0, 0.0)
        planned.scatter_draws = [each for each in opaque + glass if each.scatters]
        if planned.scatter_draws and not self._scatter_fits:
            self.frame_state.note(
                'scatter',
                'the device cannot render to %s: materials that scatter light beneath their surface are drawn '
                'without it'
                % (scattertargets.COLOR_FORMAT.value,),
                logging.WARNING,
            )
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
        planned.probe = self.environment.lit_by
        planned.bloom = bloom
        planned.glow = glow
        planned.screen_space = screen_space
        planned.screen_space_options = options
        planned.clip_projection = clip_projection
        planned.fog = fogged
        if screen_space or (main and self.frame_state.traced and not request.capturing):
            planned.gbuffer_draws = [each for each in opaque if each.kind == 'mesh' and each.wire is None]
            planned.gbuffer_draws += [each for each in layered if each.kind == 'node' and each.node.gbuffer
                                      and not each.blended]
        planned.scene_size = resolved_at
        if resolved_at is not None and motionbuffers.unsupported_reason(device) is None:
            self.motion.plan_motion(planned, shapes, model_view, projection)
        else:
            self.motion.forget()
        planned.tone = tonemapping.operator_code(shown.operator)
        planned.linear = tonemapping.color_space_code(shown.color_space) != 0
        planned.reads_shadows = request.reads_shadows
        if request.shadows:
            self.shadows.plan_shadows(planned, context, walked, lamps, projection, model_view, view.size)
        return planned

    def local_sources(self, walked: Any) -> Optional[tuple[Any, Any, Any, bool]]:
        """The LocalFogs, ClipPlanes, light grid and zones a part's draws are given, or None where the part has none of
        them.
        """
        from OpenGLContext.scenegraph import lightgrid  # noqa: PLC0415 kept with its use

        fogs = localfog.local_fogs(walked.local_fogs)
        self._clips = self._clips.following(walked.clip_planes)
        grid = lightgrid.bound_grid(walked.light_grids)
        if self._zones.place(walked.zones, self._zone_stamp) and self.environment.layers is not None:
            self.environment.layers.keep(self._zones.zones)
        if not fogs and not self._clips and grid is None and not self._zones.active and not self._mirrors.reading:
            return None
        return fogs, self._clips, grid, self._zones.active

    def projectors(self, device: Device, walked: Any) -> tuple[bytes, Any]:
        """The frame's texture projectors: their fields of the ``Frame`` block and the scope bits of the scoped ones.

        The projectors that cast are those the GL pass casts
        (:func:`~OpenGLContext.passes.projectorpass.cast_projectors`) whose texture has a picture, in the order of their
        paths, at most :data:`~OpenGLContext.passes.device.layerplan.MAX_PROJECTORS`.  Each picture is resampled into a
        layer of one array. A projector sends its picture's proportions as its ``aspectRatio``.
        """
        if not walked.projectors:
            return layerplan.NO_PROJECTORS, ()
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
        return (layerplan.pack_projectors([(node, found) for _path, node, found in cast]),
                lightscope.scoped_lights([path for path, _node, _found in cast],
                                         first=projectorpass.PROJECTOR_SCOPE_BIT))

    def projector_texels(self, node: Any) -> Optional[np.ndarray]:
        """The texels of the picture of texture ``node``
        (:func:`~OpenGLContext.passes.device.framescene.texture_texels`), decoded once for each image the node holds."""
        image = getattr(node, 'image', None)
        held = self._projector_texels.get(node)
        if held is None or held[0] is not image:
            held = self._projector_texels[node] = (image, framescene.texture_texels(node))
        return held[1]

    def projector_picture(self, device: Device, slot: int, node: Any, texels: np.ndarray) -> None:
        """Stretch ``texels``, the picture of texture ``node``, into layer ``slot`` of the projectors' array, unless it
        holds them.
        """
        if self._projector_images is None:
            self._projector_images = device.create_texture(
                layerplan.PICTURE_SIZE, layerplan.PICTURE_SIZE, TextureFormat.RGBA8_UNORM,
                TextureUsage.SAMPLED | TextureUsage.COPY_DST, layers=layerplan.MAX_PROJECTORS)
            self.forget_bindings()
        held = self._projector_pictures[slot]
        if held is not None and held[0] is node and held[1] is texels:
            return
        self._projector_images.write(framescene.blit_linear(texels, layerplan.PICTURE_SIZE), layer=slot)
        self._projector_pictures[slot] = (node, texels)

    def projector_texture(self, device: Device) -> Texture:
        """The array of the projectors' pictures, or a one-texel stand-in while no projector has cast."""
        return self._projector_images if self._projector_images is not None else self.textures.white_array(device)

    def _lighting_of(self, planned: Planned) -> Callable[[], Optional[tuple[bytes, Buffer, Buffer]]]:
        """:attr:`~OpenGLContext.passes.device.nodedrawers.NodeFrame.lighting` for the view ``planned``.

        The plan holds the frame it is asked through, so the answer refers to the plan weakly: a frame's plan is freed
        when the frame is done, with nothing left for the garbage collector.
        """
        held = weakref.ref(planned)

        def lighting() -> Optional[tuple[bytes, Buffer, Buffer]]:
            plan, store = held(), self.uploads.light_store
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
            for reads, first, end in oittargets.runs_of([d.reads_depth for d in draws]):
                add('sampled' if reads else 'colour', draws[first:end])

        if glass:
            if self.statics.transmission_mode() == 'full':
                add('backdrop', [])
            add('colour', glass)
        if blended and oit_enabled(self.context):
            for weighted, first, end in oittargets.runs_of([d.weighted for d in blended]):
                if weighted:
                    add('weighted', blended[first:end])
                else:
                    add_in_order(blended[first:end])
        elif blended:
            for draw in blended:
                draw.weighted = False
            add_in_order(blended)
        return steps

    def environment_bindings(self, device: Device, scatter: Texture, reads: PassReads) -> list[Any]:
        """The bindings of the probe a lit draw reads in a pass that reads ``reads``: its probe, or one-texel stand-ins
        where there is none.

        Then the backdrop, the projectors' pictures, the scatter buffer ``scatter`` (:meth:`scatter_texture`) and the
        samples it is read by.
        """
        irradiance, prefilter, table, sampler = self.environment.environment_probe(device, reads.probe)
        return [TextureBinding(0, irradiance), TextureBinding(1, prefilter),
                TextureBinding(2, table), SamplerBinding(3, sampler),
                TextureBinding(4, self.backdrop_texture(device, reads)),
                TextureBinding(5, self.projector_texture(device)),
                TextureBinding(6, scatter),
                BufferBinding(7, self.scatter_sample_buffer(device)),
                TextureBinding(8, self.atlas_texture(device, reads)),
                *self.environment.probe_grid(device).buffers.bindings()]

    def scatter_sample_buffer(self, device: Device) -> Buffer:
        """The uniform of the offsets the scatter buffer is read at, made once."""
        if self._scatter_samples is None:
            self._scatter_samples = device.create_buffer(BufferUsage.UNIFORM, data=scattertargets.samples_block())
            self.forget_bindings()
        return self._scatter_samples

    def backdrop_texture(self, device: Device, reads: PassReads) -> Texture:
        """The picture a transmissive draw refracts in a pass that reads ``reads``, or a one-texel stand-in."""
        if reads.backdrop is not None:
            return reads.backdrop
        if self._no_backdrop is None:
            self._no_backdrop = device.create_texture(
                1, 1, glassdraws.BACKDROP_FORMAT, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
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

    def note_loading(self, planned: 'Planned') -> None:
        """Tell :class:`~OpenGLContext.passes.firstload.FirstLoad` whether the traced frame ``planned`` had all of its
        scene.
        """
        main = (planned.stack or [planned])[0]
        if main.stored or main.draws_of_shapes or main.loose_casters:
            self._first_load.drawn(not self.frame_state.loading and not self.unmade())

    def restart_histories(self) -> None:
        """Drop what is accumulated from the frames before and count the noise of the traced passes from here, so that
        the frames that follow are those of a view whose scene was whole from its first frame.

        A frame shown in a window keeps the history of the temporal resolve, which fades over the frames that follow: a
        frame without it is visibly coarse.  A frame that nothing shows, or that is read back, drops it too.
        """
        self.screen.restart()
        self._sampled_shadows = None
        self._sample_origin = self.frame_state.frames

    def rendered_size(self, window: tuple[int, int]) -> tuple[int, int]:
        """The size a frame of a window ``window`` pixels is drawn at: ``quality.renderScale`` of it where
        ``quality.temporalAA`` upscales.
        """
        if renderoptions.option_choice(self.context, 'quality.temporalAA') != 'taau':
            return window
        scale = (renderoptions.option_number(self.context, 'quality.renderScale') if self.screen.temporal is None
                 else self.screen.temporal.driver.plan.effective_scale)
        return temporalaa.scaled_size(window, min(1.0, max(temporalaa.MIN_SCALE, scale)))

    def navigation_of(self, walked: Any) -> Any:
        """The NavigationInfo bound in ``walked``, whose headlight a drawing of the scene takes."""
        path = binding.current_path(list(walked.navigations))
        return None if path is None else path[-1]

    def mirror_frame(self, context: Any) -> mirrorstage.MirrorFrame:
        """What the mirror views of this frame are planned from."""
        assert self.frame_state.device is not None
        return mirrorstage.MirrorFrame(context, self.frame_state.device, self._zones, self.frame_state.traced,
                                       self._water_traced, self._mirrors_traced)

    def prepare_reflected(self, context: Any, scene: Any, walked: Any, part: frameparts.Part, size: tuple[int, int],
                          seen_in: Any) -> 'Planned':
        """The plan of the shapes a mirror's camera sees: ``part`` of the scene, drawn as linear HDR into a picture
        ``size`` pixels.
        """
        visible = self._part_state.restrict(walked, part)
        return self.prepare_part(context, scene, visible, ViewRequest(
            size, self.navigation_of(walked), part, capturing=True, capture_hdr=True, seen_in=seen_in, shadows=False,
            reads_shadows=False))

    def forget_bindings(self) -> None:
        """Drop the bind groups, which name the textures they were made with."""
        self._pipelines.groups.clear()

    def report(self) -> PassReport:
        """What the pass has made and holds now."""
        made = {
            'ambient_occlusion': self.screen.occlusion, 'backdrop': self._backdrop, 'motion': self.motion.texture,
            'oit': self._oit, 'pick': self.picks.target,
            'probe': self.environment.probe, 'scatter': self._scatter, 'screen_apply': self.screen.screen_apply,
            'screen_space_gi': self.screen.bounce,
            'screen_space_reflections': self.screen.reflections, 'shadow_cubes': self.shadows.cubes,
            'shadow_maps': self.shadows.maps, 'temporal': self.screen.temporal,
        }
        return PassReport(
            stages=frozenset(name for name, held in made.items() if held is not None),
            meshes=len(self.statics.meshes), textures=len(self.textures.uploads), pipelines=len(self._pipelines.made),
            bind_groups=len(self._pipelines.groups),
            states=len(self._states), zone_states=len(self._zone_states), mirror_states=len(self._mirror_states),
            picks_in_flight=len(self.picks.batches), crowd_groups=len(self.crowds.rows.groups),
            crowd_members=len(self.crowds.rows.members),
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
            self.uploads.frame_buffer, self.uploads.shadow_buffer, self.uploads.objects, self.uploads.instances,
            self.uploads.caster_views, self.uploads.indirect, self.uploads.mappings,
            self.uploads.state_buffer, self.uploads.zone_buffer, self.uploads.mirror_buffer, self.skin.palette,
            self.motion.buffers, self.uploads.light_store, self._rays,
            self.statics.map_table, self._mirrors, self.uploads.frame_stride, self.uploads.shadow_stride,
            self.frame_state.frames)

    def oit_targets(self, device: Device, width: int, height: int) -> oittargets.Targets:
        """The targets of order-independent transparency for a frame of this size, made again when it changes."""
        if self._oit is None or self._oit.size != (width, height):
            self._oit = oittargets.Targets(device, width, height)
        return self._oit

    def backdrop_for(self, device: Device, width: int, height: int,
                     format: TextureFormat = glassdraws.BACKDROP_FORMAT) -> glassdraws.Backdrop:
        """The backdrop for a target of this size, in ``format``; made again when either changes."""
        if self._backdrop is None or self._backdrop.size != (width, height) or self._backdrop.format != format:
            self._backdrop = glassdraws.Backdrop(device, width, height, format)
            self.forget_bindings()
        return self._backdrop

    @staticmethod
    def lamp_threshold(context: Any) -> float:
        """The emissive channel from which a shape gives lamps (``lights.emissive``), 0 where the option is off."""
        return glowlights.lamp_threshold(context)

    def emissive_lights(self, context: Any, shapes: ViewShapes, budget: int = 0) -> Optional[emitterlights.Emitters]:
        """The lights of the shapes that glow (``lights.emissive``): those the static store holds, from its columns, and
        the frame's other opaque meshes, among them the shapes drawn as instances.

        A long shape is lit by several lights along it.  With a ``budget`` of shadow maps it is split only as far as
        leaves every light a map; where even whole shapes are more than the maps, the splitting is as with no budget.
        """
        threshold = self.lamp_threshold(context)
        if threshold <= 0.0:
            return None
        def made(max_parts: int) -> Optional[emitterlights.Emitters]:
            stored = self._store.emitters(threshold, shapes.stored, (self._scene_walk.generation, shapes.view.hidden),
                                          max_parts)
            return emitterlights.joined(stored, _glowing(shapes.draws, threshold, max_parts),
                                        _glowing_instances(shapes.crowd_draws, threshold, max_parts))

        found = made(emitterlights.MAX_PARTS)
        if found is not None:
            max_parts = found.split_within(budget, emitterlights.MAX_PARTS)
            if max_parts < emitterlights.MAX_PARTS:
                return made(max_parts)
        return found

    def bin_lights(self, device: Device, frame: Frame, planned: 'Planned') -> None:
        """Record the passes that make the tile lists of the views whose lights are binned on the device
        (:mod:`~OpenGLContext.passes.device.lightbinning`).

        A view that draws a prepass is binned after it, with its depth (:meth:`bin_lights_behind`).
        """
        stack = planned.stack or [planned]
        deferred = stack[0] if self.prepasses(device, stack) else None
        self.uploads.bin_views(device, frame, [plan for plan in planned.generated_plans + stack
                                               if plan is not deferred])

    def debug_targets(self) -> dict[str, Texture]:
        """The intermediate targets the last frame left, by the names of
        :data:`~OpenGLContext.passes.device.debugtargets.TARGETS`.

        A target is present where its pass ran in the last frame.  ``scene`` and ``scene-depth`` need
        ``OPENGLCONTEXT_DEBUG_TARGETS=1`` and a frame drawn into the temporal scene target (``quality.temporalAA`` on),
        where the textures are made copy sources.
        """
        found: dict[str, Texture] = {}

        def add(prefix: str, textures: dict[str, Texture]) -> None:
            found.update({prefix + name: texture for name, texture in textures.items()})

        if self._drawn_into is not None and self.frame_state.keeps_targets and self._drawn_into[2]:
            found['scene'], found['scene-depth'] = self._drawn_into[0], self._drawn_into[1]
        if self.shadows.maps is not None and self.frame_state.keeps_targets:
            found['shadow-maps'] = self.shadows.maps
        if self._shadow_mask is not None:
            add('shadow-', self._shadow_mask.debug_textures())
        if self._sampled_shadows is not None:
            add('sampled-shadows.', self._sampled_shadows.debug_textures())
        self.screen.debug_textures(add, found)
        if self.motion.texture is not None:
            found['motion'] = self.motion.texture.texture
        if self._oit is not None:
            found.update({'oit.accumulated': self._oit.accumulated, 'oit.weights': self._oit.weights})
        if self.bloom.chain is not None and self.bloom.chain.glow is not None:
            found['bloom.glow'] = self.bloom.chain.glow
        if self.frame_state.device is not None and self.context.windowsystem.color is not None:
            found['output'] = self.context.windowsystem.color
        return found

    def debug_view_lights(self) -> Optional[tuple[np.ndarray, np.ndarray, tuple[float, float, float, float]]]:
        """The light rows, the projection and the rectangle of the last frame's first view, or None where it had no
        tiled lights.
        """
        return self.uploads.view_lights

    @property
    def traced_past_mask(self) -> bool:
        """Whether the frame has more lights with a ray of their own than the shadow mask holds, whose rays the surfaces
        trace themselves.
        """
        return bin(self._ray_mask).count('1') > rayshadows.MASKED_LIGHTS

    @property
    def mask_reads_normals(self) -> bool:
        """Whether the frame has more lights with a ray of their own than the shadow mask traces from the depth, so that
        its prepass writes the surfaces' vertex normals for the rest."""
        return bin(self._ray_mask).count('1') > self._depth_lights

    def prepasses(self, device: Device, stack: list[Planned]) -> bool:
        """Whether the frame of the parts ``stack`` draws its opaque surfaces' depth first, so that each pixel is lit
        once and writes the G-buffer as it is: a frame of one part whose shadows are traced, for them to be traced once
        for each surface before the colour passes, or one whose screen-space options want the G-buffer where the
        definition's ``depthPrepass`` is on."""
        if not (len(stack) == 1 and stack[0].part is None
                and any(each.kind == 'mesh' for each in stack[0].gbuffer_draws)
                and gbuffertargets.lit_unsupported_reason(device) is None):
            return False
        return self.frame_state.traced or (
            stack[0].screen_space
            and renderoptions.option_choice(self.context, 'drawing.depthPrepass', renderoptions.Drawing(device=True))
            != 'off'
        )

    def encode_prepass(self, device: Device, frame: Frame, plan: Planned, depth: Texture, maps: Texture,
                       cubes: Texture) -> Optional[Texture]:
        """Record the depth of the opaque lit surfaces of ``plan`` into ``depth``, and the shadows traced for them; the
        shadow mask, which a frame with no traced shadows has none of.

        The colour pass tests ``LESS_EQUAL`` against this depth, and writes the G-buffer as it shades
        (:meth:`encode_lit_gbuffer`).
        """
        # A DepthMode says what its shape writes and tests, which a prepass would not.
        meshes = [each for each in plan.gbuffer_draws if each.kind == 'mesh' and each.modes is None]
        normals = None
        if self.frame_state.traced:
            if self._shadow_mask is None:
                self._shadow_mask = rayshadows.ShadowMask(device)
            normals = self._shadow_mask.normals_for((depth.width, depth.height)) if self.mask_reads_normals else None
        state = self.pass_state(depth_only=True, writing_normals=normals is not None)
        with begin_pass(frame, normals, depth, clear=None if normals is None else (0.0, 0.0, 0.0, 0.0)) as encoder:
            self._pipelines.encode(device, encoder, meshes, plan.frame_slot, self.pass_reads(plan, maps, cubes), state)
        for each in meshes:
            each.prepassed = True
        self.uploads.bin_lights_behind(device, frame, plan, depth)
        self._sampled_prepass = None
        if not self.frame_state.traced:
            return None
        assert self.uploads.light_store is not None
        assert self._rays is not None
        assert self._shadow_mask is not None
        mask = self._shadow_mask.run(frame, depth, plan.clip_projection, plan.frame_block, self._rays,
                                     self.uploads.light_store.lights, normals)
        sampled = bool(plan.view_lights.rows[:, 22].any())
        if sampled or plan.view_lights.selects:
            if self._sampled_shadows is None:
                self._sampled_shadows = rayshadows.SampledShadows(device)
            self._sampled_prepass = self._sampled_shadows.run(
                frame, depth, plan.clip_projection, plan.frame_block, self._rays, self.uploads.light_store.lights,
                self.uploads.light_store.tiles, sampled,
                self._select_share, len(plan.view_lights.rows))
        return mask

    def encode_lit_gbuffer(self, device: Device, frame: Frame, plan: Planned, target: Texture, depth: Texture,
                           draws: list[Draw],
                           reads: PassReads, rect: Optional[tuple[int, int, int, int]], state: PassState,
                           backwards: bool) -> None:
        """Draw the opaque lit surfaces ``draws`` into ``target`` and the G-buffer at once, at the depth the prepass
        left, in the ``state`` of the colour pass they are part of.

        The G-buffer's attachments start the pass cleared: a pixel no opaque lit draw owns keeps surface class 0.  The
        depth is read-only: the prepass left the depth the pass tests against, and a draw that may write depth is shaded
        for fragments behind the surface that shows, where one that may not shades each visible pixel once.

        At a ``quality.shadingRate`` other than 1x1 the surfaces that discard nothing are shaded once for each block of
        pixels.  A fragment that is discarded takes every pixel of its block with it, and the prepass left depth pixel
        by pixel, so the others are shaded at every pixel.
        """
        gbuffer = self.screen.gbuffer_for(device, (depth.width, depth.height))
        gbuffer.written += 1
        state = state._replace(lit_gbuffer=True, weighing=plan.traced_reflections)
        with begin_pass(frame, target, depth, clear=None, keep_depth=True, extra_colors=gbuffer.attachments, rect=rect,
                        depth_read_only=True,
                        extra_clears=[(0.0, 0.0, 0.0, 0.0)] * len(gbuffer.attachments)) as encoder:
            rate = self._quality.shading_rate(self.context)
            if rate != (1, 1) and device.coarse_shading:
                encoder.set_shading_rate(*rate)
                self._pipelines.encode(device, encoder, [each for each in draws if not each.discards], plan.frame_slot,
                                       reads, state,
                            backwards=backwards)
                encoder.set_shading_rate(1, 1)
                draws = [each for each in draws if each.discards]
            elif rate != (1, 1):
                self.frame_state.note(
                    'shading-rate', 'quality.shadingRate is not applied: the device has no fragment shading rate'
                )
            self._pipelines.encode(device, encoder, draws, plan.frame_slot, reads, state, backwards=backwards)

    def pass_reads(self, plan: Optional['Planned'], maps: Texture, cubes: Texture) -> PassReads:
        """What a pass that draws ``plan`` reads: the shadow maps with the block of its lights' shadows (the block of no
        shadows where ``plan`` is None or has none), the probe the frame is lit by and the mirror atlas.
        """
        slot = plan.shadow_slot if plan is not None and plan.reads_shadows else self.uploads.shadow_off_slot
        return PassReads(maps, cubes, slot, probe=self.environment.lit_by,
                         atlas=None if self._mirrors.atlas is None else self._mirrors.atlas.color)

    def pass_state(self, **named: Any) -> PassState:
        """The state of a pass of the frame being drawn: what the frame is, and what ``named`` says of the pass."""
        frame = {'hdr': self._hdr, 'traced': self.frame_state.traced, 'mapped': self.uploads.mapped,
                 'weathered': self._weathered}
        return PassState(**{**frame, **named})

    def encode_overlay(self, context: Any, frame: Frame, color: Texture) -> None:
        """The HUD and the screens that are open, drawn over the finished frame
        (:mod:`~OpenGLContext.passes.device.overlayrenderer`).

        An overlay that raises is asked for again the next frame, since it holds the application's menus; its failure is
        logged when it begins.
        """
        overlay = getattr(context, 'renderShaderOverlay', None)
        if overlay is None:
            return
        self.overlay_frame, self.overlay_target = frame, color
        try:
            overlay(self)
            self._failures.succeeded(context)
        except Exception:  # noqa: BLE001 the overlay failing must not take the frame with it
            reraise_if_strict()
            self._failures.failed(context, 'the overlay could not be drawn on %s', self.context.windowsystem.device.api)
        finally:
            self.overlay_frame = self.overlay_target = None


