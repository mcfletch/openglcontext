"""The environment light of a device pass: the probe and what it is made from, the light-probe grid, the zones' probe
layers and the captures that fill them.

:class:`DeviceEnvironment` keeps the probe from frame to frame.  :class:`AdaptedIbl` is the frame rate's choice of
environment, which
outlives a device.
"""

from __future__ import annotations

import contextlib
import time
import functools
import logging
import weakref
from collections.abc import Callable, Iterable, Sequence
from typing import Any, NamedTuple, Optional, cast

import numpy as np

from OpenGLContext import gcpacing, lighting, renderoptions
from OpenGLContext.passes import (
    clipscope, glowlights, levelchoice, lightscope, localfog, shading, shadowmath, shapestate, tonemapping,
        webgpuglass, webgpuibl, webgpulayers, webgpuoit, webgpupick,
    shadowcascades, webgpurays, webgpurayshadows, webgpurayreflections, webgpurayocclusion, webgpugenerated,
        webgpunodes, webgpuparts, webgpuscatter, webgpuscene, webgpushadow, webgpuskin, webgpustate, webgpuzones,
        webgpumirrors, webgputemporal, webgpugbuffer, webgpumotion, webgpuambientocclusion, webgpureflections,
        webgpuscreenapply, webgpugi, webgpuraygi, webgpuframehistory, webgpulights, webgpulightbin, webgpulightstore,
        webgpuemitters, webgpuweather)
from OpenGLContext.passes import webgpuquality
from OpenGLContext.passes import devicemirrors, devicerayscene
from OpenGLContext.passes.devicedraw import (lets_through, CasterRun, Draw, Mesh, Planned,
    Resources, Step, oit_enabled, emits, placed_worlds)
from OpenGLContext.passes.devicepipelines import (
    FRAME_GROUP, GROUP_FRAMES, HDR_FORMAT, DevicePipelines, DrawSources, layers_fit)
from OpenGLContext.passes.devicereport import PassReport
from OpenGLContext.passes.devicestate import FrameState
from OpenGLContext.passes.devicebackground import DeviceBackground
from OpenGLContext.passes.deviceshadows import DeviceShadows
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
from OpenGLContext.scenegraph.zone import ENVIRONMENT
from OpenGLContext.backends.webgpu import pipelines
from OpenGLContext.backends.webgpu.targets import begin_pass
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, Device, Frame, Pipeline, RenderPassEncoder,
        Sampler, SamplerBinding, ShaderStages, Texture, TextureBinding, TextureFormat, TextureUsage,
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


#: The passes of a new panorama's environment probe a frame submits where the frame already has a probe to light with:
#: about 4 ms of
#: recording of the 85 or so a panorama takes.
PROBE_STEP_PASSES = 8


class AdaptedIbl:
    """The controller that adapts the environment mode to the frame rate, made for the mode the definition asks for."""

    def __init__(self) -> None:
        self.controller: Optional[Any] = None


class DeviceEnvironment:
    """The environment of a pass's frames, kept from frame to frame on one device."""

    def __init__(self, state: FrameState, textures: DeviceTextures, statics: DeviceStatics, shapes: DeviceShapes,
                 zones: webgpuzones.FrameZones, scene_walk: webgpuscene.SceneWalk, part_state: webgpuparts.PartState,
                 changes: webgpuwatch.Changes, adapted: AdaptedIbl, plan_part: Callable[..., Planned],
                 forget_bindings: Callable[[], None]) -> None:
        self.state = state
        self._textures = textures
        self._statics = statics
        self._shapes = shapes
        self._zones = zones
        self._scene_walk = scene_walk
        self._part_state = part_state
        self._adapted = adapted
        #: The pass's ``prepare_part``, which plans the draws of each face a capture draws.
        self._plan_part = plan_part
        #: Lets go the bind groups made with a texture that is made again.
        self._forget_bindings = forget_bindings
        self.grid: Optional[webgpuprobegrid.DeviceProbeGrid] = None
        #: The paths of the grids the frame may be lit from, and what says whether a shape has moved since the frame
        #: before.
        self.grid_paths: Sequence[Any] = ()
        self._probe_watched: Any = None
        self._probe_seen = 0
        #: The environment probe, what it was chosen from, the source chosen last and the key it was chosen at,
        #: and the textures a draw binds where there is no probe.
        self.probe: Optional[webgpuibl.Probe] = None
        self._probe_failed: Optional[webgpuibl.EnvironmentSource] = None
        #: The probe being drawn over several frames while ``_probe`` lights them.
        self.probe_build: Optional[webgpuibl.ProbeBuild] = None
        self._source: Optional[webgpuibl.EnvironmentSource] = None
        self._source_key: Optional[tuple] = None
        self._source_light: Any = None
        self._no_probe: Optional[tuple[Texture, Texture]] = None
        #: The probe the frame being planned is lit by, None for a frame lit by the analytic sky or by none.
        self.lit_by: Optional[webgpuibl.Probe] = None
        #: Which layer of the probe each zone's environment is in, the cube each capturing zone is drawn into, the
        #: cubes the probe's arrays are made to hold, and the nodes the zones hide from the frame's camera.
        self.layers: Optional[webgpuzones.ProbeLayers] = None
        self.zone_cubes: 'weakref.WeakKeyDictionary[Any, webgpugenerated.CubeTarget]' = weakref.WeakKeyDictionary()
        self._probe_capacity = 1
        self._probe_stamp = changes.stamp()

    def frame_light(self, context: Any, document: bool, scene_lit: bool, camera: np.ndarray, walked: Any
                    ) -> tuple[tuple[int, float, float, float], np.ndarray]:
        """The environment light of the frame and the camera's eye-to-world matrix.

        The mode is the GL pass's choice for the definition's ``ibl``: ``full`` is the prefiltered
        probe, ``analytic`` the studio sky, ``off`` none, and ``auto`` the probe on a hardware adapter
        and the sky on a software one, dropping to the sky while the frame rate is low (:meth:`adapted_mode`).
        A document's own lighting turns the studio off and keeps an environment the scene supplies.  The
        tuple is the mode's code, the intensity, the fill of a non-metal and the probe's highest mip level.
        """
        from OpenGLContext.passes import ibl

        device = self.state.device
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
        self.lit_by = probe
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

        controller = self._adapted.controller
        if controller is None or controller.base_mode != base:
            controller = self._adapted.controller = ibl.IBLController(
                base, adaptive=ibl.ibl_is_adaptive(requested,
                    capturing=bool(getattr(context, 'renderingForCapture', False))))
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
        """The image-based light the scene is lit by: its first ImageBasedLight, else its first EnvironmentLight that
        has one."""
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
        """The environment of a ``GeneratedCubeMapTexture`` light: the cube as it was last drawn, or the studio before
        its first drawing.

        The light asks for the cube to be drawn from the origin of its ``EnvironmentLight``, as a shape wearing it asks.
        The probe is
        made again each time the cube is drawn again.
        """
        device = self.state.device
        assert device is not None
        path = next((found for node, found in walked.image_lights
                     if getattr(node, 'generatedSource', None) is not None and node.generatedSource() is generated),
                         None)
        studio = webgpuibl.EnvironmentSource('studio', ('studio',))
        if path is None:
            return studio
        target = self._textures.generated_target(device, generated, None)
        if self._textures.generated_schedule().request(generated, path):
            self.state.request_redraw()
        drawn = self._textures.generated_schedule().drawn(generated)
        if not drawn:
            return studio
        return webgpuibl.EnvironmentSource('generated', ('generated', drawn, light.version, tuple(light.rotation)),
            (target.color, light))

    def probe_for(self, device: Device, source: webgpuibl.EnvironmentSource) -> Optional[webgpuibl.Probe]:
        """The probe of ``source``, started on the first frame that asks for it; None where it cannot be built.

        Where the frame has no probe, the source is not a panorama, or the frame is a capture's, the build is finished
        at once.  A panorama
        that replaces the one a probe was made from is otherwise drawn :data:`PROBE_STEP_PASSES` passes a frame, and the
        previous probe lights the frames until the last
        pass is submitted.  A build that fails is logged once, and the frame is lit by the analytic sky.
        """
        held = self.probe
        if held is not None and held.source.same_as(source):
            self.probe_build = None
            return held
        if self._probe_failed is not None and self._probe_failed.same_as(source):
            return None
        try:
            build = self.probe_build
            if build is None or build.layers != self._probe_capacity or not build.source.same_as(source):
                build = self.probe_build = webgpuibl.ProbeBuild(device, source, self._probe_capacity)
            capturing = bool(getattr(self.state.context, 'renderingForCapture', False))
            made = build.step(PROBE_STEP_PASSES if held is not None and source.kind == 'equirect' and not capturing
                else None)
            if made is None:
                self.state.request_redraw()
                return held
            self.probe_build = None
            built = self.fill_layers(device, made)
        except Exception:  # noqa: BLE001 a probe that cannot be built leaves the frame lit by the analytic sky
            log.exception('the environment probe could not be built on %s; the analytic sky stands in', device.api)
            self.probe_build = None
            self._probe_failed = source
            return None
        self.probe = built
        self._forget_bindings()
        return built

    def environment_probe(self, device: Device, probe: Optional[webgpuibl.Probe]) -> tuple[Texture, Texture, Texture,
        Sampler]:
        """The irradiance and specular cubes, the BRDF table and the sampler of ``probe``, or one-texel stand-ins where
        there is none."""
        if probe is not None:
            return probe.irradiance, probe.prefilter, probe.brdf, probe.sampler
        if self._no_probe is None:
            self._no_probe = webgpuibl.dummy_probe_textures(device)
            self._forget_bindings()
        if 'environment' not in self._textures.samplers:
            self._textures.samplers['environment'] = device.create_sampler(filter='linear', wrap='clamp')
        return self._no_probe[0], self._no_probe[0], self._no_probe[1], self._textures.samplers['environment']

    def probe_grid(self, device: Device) -> webgpuprobegrid.DeviceProbeGrid:
        """The pass's light-probe grid, made when first asked for."""
        if self.grid is None:
            self.grid = webgpuprobegrid.DeviceProbeGrid(device)
        return self.grid

    def update_probe_grid(self, context: Any, scene: Any, walked: Any, device: Device, off: bool) -> None:
        """Keep the grids captured from the scene fresh, and choose the one this frame is lit from: none where the
        bounce light
        is traced, which the traced irradiance stands for.

        Nothing is captured while the pass is loading a scene's shapes: a capture of part of a scene lets light into
        what its
        walls close, and the captures after it are lit by what that one recorded."""
        grid = self.probe_grid(device)
        held = grid.buffers.generation
        structure = self._scene_walk.generation
        self.grid_paths = grid.paths(context, scene, walked.probe_grids, structure, off=off)
        loading = self.state.loading and bool(walked.shapes)
        if not loading and (grid.state.recaptured(self.grid_paths) or grid.captures.waiting):
            if grid.update(context, scene, self.grid_paths, generation=structure, shape_states=shapestate.generation(),
                           moved=self.shapes_moved(walked, structure), lights=[path for _node, path in walked.lights],
                           glow_cutoff=glowlights.lamp_threshold(context), deferred=self._shapes.deferred_shapes):
                self.state.request_redraw()
        grid.place(context, self.grid_paths)
        if grid.buffers.generation != held:
            self._forget_bindings()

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
        """This frame's share of the light-probe grid's captures: faces of the cubes around the probes asked for, drawn
        before
        the frame as linear HDR, lit by the grid as the frame before left it."""
        grid = self.grid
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
        in_view = webgpuprobecapture.shapes_in_view(walked.shapes, self._statics, views, projection)
        threshold = glowlights.lamp_threshold(context)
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
                part = webgpuparts.Part(View(), webgpugenerated.FixedCamera(next(cameras), projection),
                    (0, 0, size, size))
                part.clip = 'flipped'
                part.shape_mask = next(seen)
                visible = self._part_state.restrict(walked, part)
                plan = self._plan_part(context, scene, visible, ViewRequest(
                    (size, size), None if navigation is None else navigation[-1], part, capturing=True,
                        capture_hdr=True,
                    capture_glow=request.glow_cutoff, shadows=False, reads_shadows=False))
                # Only the opaque surfaces are drawn, and the background behind them.
                plan.steps = [Step('colour', [draw for draw in plan.draws if not draw.blended and not draw.glass])]
                plan.capture = (request, target, face)
                plan.hdr = True
                plans.append(plan)
            grid.captures.drawn(request, len(faces), (near, far), exposure, time.perf_counter() - began)
        return plans

    def environment_turn(self, walked: Any) -> Optional[np.ndarray]:
        """The 3x3 turn from a world direction to the direction the environment is read in, None for none.

        The inverse of the rotation the bound background is drawn with, where the environment is that background's
        panorama; an
        environment light has a ``rotation`` of its own.  As the GL pass's ``environmentTurn``.
        """
        from OpenGLContext.passes import ibl  # noqa: PLC0415 kept with its use

        path = binding.current_path([p for _n, p in walked.backgrounds])
        if path is None or ibl.environment_owner() is not path[-1] or self.scene_light(walked) is not None:
            return None
        return DeviceBackground.background_rotation(path)[:3, :3].T

    def zone_layers(self) -> webgpuzones.ProbeLayers:
        """The layers of the probe that zones are given, made when the first is asked for."""
        if self.layers is None:
            self.layers = webgpuzones.ProbeLayers()
        return self.layers

    def zone_probe_layer(self, zone: Any, capturing: Any = None) -> float:
        """Which layer of the probe ``zone``'s environment reads this frame.

        The scene's own environment for a zone that captures nothing, or whose probe is not the prefiltered one a frame
        lit by the
        probe reads.  A capturing zone is asked for here, since this is where the pass is told that something it lights
        is being drawn;
        until its first capture it reads the scene's environment, except inside that capture, where it reads none.
        """
        from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight  # noqa: PLC0415 kept with its use

        setting = zone.setting(ENVIRONMENT)
        light = getattr(setting, 'light', None) if setting is not None else None
        if self.lit_by is None:
            return zonelayers.SCENE_PROBE
        if isinstance(light, ImageBasedLight):
            return self.image_light_layer(light)
        if setting is None or not bool(getattr(setting, 'capture', False)):
            return zonelayers.SCENE_PROBE
        layers = self.zone_layers()
        if layers.schedule.request(zone.zone):
            self.state.request_redraw()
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
            self.state.request_redraw()
        layer = layers.schedule.layer(light)
        return zonelayers.SCENE_PROBE if layer is None else float(layer)

    def grow_probe(self, wanted: int) -> None:
        """Make the probe again with arrays of room for ``wanted`` cubes, and fill each layer from what it was filled
        from."""
        device = self.state.device
        probe = self.probe
        if device is None or probe is None:
            return
        self._probe_capacity = max(self._probe_capacity, webgpuzones.capacity_for(wanted))
        if probe.layers >= self._probe_capacity:
            return
        self.probe = self.fill_layers(device, webgpuibl.build_probe(device, probe.source, self._probe_capacity))
        self.lit_by = self.probe
        self._forget_bindings()
        self._zones.probe_version += 1

    def fill_layers(self, device: Device, probe: webgpuibl.Probe) -> webgpuibl.Probe:
        """``probe`` with every zone layer filled again from what it was filled from before."""
        layers = self.layers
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
        layers = self.layers
        probe = self.probe
        device = self.state.device
        if layers is None or probe is None or device is None or self.lit_by is None:
            return
        schedule = layers.schedule
        if not layers.waiting:
            return
        if schedule.layers > probe.layers:
            self.grow_probe(schedule.layers)
            probe = self.probe
            assert probe is not None
        for key, light in list(layers.waiting.items()):
            layer = schedule.layer_of(key)
            current = layers.uploaded.get(key) == light.version
            if layer is None or (schedule.layer(key) is not None and current):
                del layers.waiting[key]
                continue
            try:
                webgpuibl.upload_light(device, probe, light, layer)
            except Exception:  # noqa: BLE001 the zone is lit by the scene's environment
                log.exception('the image-based light of a zone could not be uploaded; '
                              'the zone is lit by the scene\'s environment')
                del layers.waiting[key]
                continue
            del layers.waiting[key]
            layers.uploaded[key] = light.version
            layers.sources[layer] = ('light', light)
            if schedule.layer(key) is None:
                schedule.finished(key)
            self._zones.probe_version += 1

    def plan_zone_captures(self, context: Any, scene: Any, walked: Any) -> list['Planned']:
        """This frame's share of the zone captures: the faces of the nearest capturing zone's cube, drawn before the
        frame as linear HDR.

        A zone is captured as GL captures it (:class:`~OpenGLContext.passes.zoneprobes.CaptureSchedule`): twice when
        something it lights is first drawn and once
        more when the camera is first inside it, the first time with no environment of its own and each later one lit by
        the capture
        before.  The cube is convolved into the zone's layer of the probe after its last face (``Planned.convolve``).
        """
        from OpenGLContext.multiview.views import View  # noqa: PLC0415 kept with its use
        from OpenGLContext.passes import shadowmath  # noqa: PLC0415 kept with its use
        from OpenGLContext.windowsystem.devicewindow import DEPTH_FORMAT  # noqa: PLC0415 kept with its use

        layers = self.layers
        device = self.state.device
        probe = self.probe
        if layers is None or device is None or probe is None or self.lit_by is None or not self._zones.environment:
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
        target = self.zone_cubes.get(placed.zone)
        if target is None:
            target = self.zone_cubes[placed.zone] = webgpugenerated.CubeTarget(
                device, webgpuibl.ENV_SIZE, DEPTH_FORMAT, color_format=HDR_FORMAT)
        faces = schedule.faces(key, self.zone_capture_faces())
        navigation = binding.current_path(list(walked.navigations))
        plans: list[Planned] = []
        self._zones.probe_version += 1
        try:
            for face in faces:
                part = webgpuparts.Part(View(), webgpugenerated.FixedCamera(shadowmath.cube_face_view(centre, face),
                    projection),
                                        (0, 0, target.size, target.size))
                part.clip = 'flipped'
                visible = self._part_state.restrict(walked, part)
                plan = self._plan_part(context, scene, visible, ViewRequest(
                    (target.size, target.size), None if navigation is None else navigation[-1], part, capturing=True,
                        capture_hdr=True,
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
        self.state.request_redraw()
        return plans

    def zone_capture_faces(self) -> int:
        """How many faces of a zone's cube may be drawn in one frame: the context's ``zoneCaptureFaces``, else
        ``OPENGLCONTEXT_ZONE_CAPTURE_FACES``, else 6."""

        return max(1, min(6, renderoptions.option_integer(self.state.context, 'zoneCaptureFaces')))
