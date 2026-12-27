"""The render pass's side of zones: placing them, applying them, capturing them.

Mixed into :class:`~OpenGLContext.passes._flat.FlatPass`. Once a frame
:meth:`ZonesMixin.placeZones` places every :class:`~OpenGLContext.scenegraph.zone.Zone`
in the scene; for each view :meth:`ZonesMixin.setupZones` clears what the
last view left on the program; and for each draw :meth:`ZonesMixin.applyZones`
hands the PBR program the environment layers and the light mask the object's
zones give it, uploading only when they differ from the last draw's.

The pass holds a :class:`~OpenGLContext.passes.zoneplan.ZonePlanner` as
``zonePlanner``, which works out what each object gets from the zones and what a
camera sees of them. A scene with no zones pays one test.

:meth:`ZonesMixin.renderZoneProbes` draws the captures zones ask for
(:mod:`OpenGLContext.passes.zoneprobes`), before any view is drawn.
"""
from __future__ import annotations

import contextlib
import logging
import time
from functools import cached_property
from collections.abc import Callable, Hashable, Iterator, Mapping, Sequence
from typing import TYPE_CHECKING, Any, Optional

import numpy as np
from vrml.x3d import nodes as x3dnodes

from OpenGLContext import renderoptions
from OpenGLContext.passes import frameplan, zonelayers
from OpenGLContext.passes.disposal import PassResources, let_go
from OpenGLContext.passes.lightchoice import GROUP_SHIFT
from OpenGLContext.passes import lightscope
from OpenGLContext.render import state as render_state
from OpenGLContext.passes.zonelayers import (
    NO_ENVIRONMENT, SCENE_PROBE, ObjectBoxes, ZonePack,
)
from OpenGLContext.passes.zoneplan import ZonePlanner
from OpenGLContext.passes.zoneprobes import FACES_PER_FRAME, CaptureSchedule, CaptureTarget, capture_size
from OpenGLContext.scenegraph import zone as zonenodes
from OpenGLContext.scenegraph import zones as zonemath
from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight
from OpenGLContext.scenegraph.zone import (
    ENVIRONMENT, LIGHTS, MIRRORS, PlacedZone, Zone,
)

log = logging.getLogger(__name__)

__all__ = ['ENVIRONMENT_SCOPE_BIT', 'ZonesMixin']

#: The bit of the lit program's ``lightsOff`` set for a draw outside a scoped
#: EnvironmentLight's group (``ENVIRONMENT_SCOPE_BIT`` in pbr.frag).
ENVIRONMENT_SCOPE_BIT = 24


class ZonesMixin(PassResources):
    """Zones for a render pass; see the module docstring."""

    if TYPE_CHECKING:  # pragma: no cover - what the pass supplies
        from OpenGLContext.passes.glmirrors import Mirrors
        paths: dict[type, list[Any]]
        shader_program: Any
        _ibl_probe: Any
        activeFrame: Any
        view: Any
        visiblePlacements: Any
        matrix: Any
        _shadow_fit: Optional[tuple[np.ndarray, float]]
        def captureShadowMaps(self) -> contextlib.AbstractContextManager[None]: ...
        def renderFrameShadows(self, frames: Sequence[Any], active: Any) -> None: ...
        def shadowFrames(self, frames: Sequence[Any]) -> list[Any]: ...
        def applyViewFrame(self, frame: Any, gl: bool = True) -> None: ...
        def renderSet(self, matrix: Any, gathered: Any, among: Any = None) -> list[Any]: ...
        def layerMask(self, gathered: Any, frame: Any = None) -> Any: ...
        def frameGather(self) -> Any: ...
        def setupViewLighting(self, view: Any, lighting: Any,
                              fitted: bool = True) -> None: ...
        def shaderRenderOpaque(self, records: Any, frustum: Any) -> Any: ...
        def clearPlanarReflection(self) -> None: ...
        def currentBackground(self) -> Any: ...
        layered: Any

        def settleMultiview(self) -> str: ...
        @property
        def mirrors(self) -> Mirrors: ...
        def renderShared(self, frames: Any, id_map: Any, lighting: Any = None, mirrored: bool = False,
                         capacity: int = 0, into_atlas: bool = False) -> Optional[dict[int, Any]]: ...

    # The defaults below are read-only or None: each pass makes its own
    # containers, so nothing one pass does is seen by another.

    #: What the program was last handed, so a run of alike draws uploads once.
    _zoneApplied: Any = None
    _lightsOffApplied = 0
    #: The light node bound to each slot, in slot order, for the light mask.
    boundLights: Sequence[Any] = ()
    #: Captures of zone probes, and the target they are drawn into.
    _zoneCaptures: Optional[CaptureSchedule] = None
    _captureTarget: Optional[CaptureTarget] = None
    #: The cube a mirror probe's capture is drawn into, and the captures asked for
    #: that have no answer yet (:mod:`~OpenGLContext.passes.mirrorprobecapture`).
    _probeTarget: Optional[CaptureTarget] = None
    _probeAtlas: Any = None
    _probeRequests: Optional[list[Any]] = None
    #: The seconds the last frame's capture draws took each, until a grid's updater takes it.
    _probeServeCost: Optional[float] = None
    #: The zone whose probe is being drawn, while it is.
    _zoneCapturing: Any = None
    #: True while a capture draws the scene's background: what a capture holds is the light surfaces are lit and reflected by, so a
    #: sky is drawn in linear radiance, and without the sun the scene is lit by as a directional light.
    capturingLight: bool = False
    #: Whether the frame's own shadow maps are drawn after the captures being drawn now (:meth:`shadowsAround`).
    _frameShadowsPending: bool = False
    #: The glow cut-off of the captures being drawn (:meth:`~OpenGLContext.passes.pbrpass.PBRShaderProgram.set_glow_cutoff`): a probe
    #: grid's with ``emissiveLights`` on, 0 for every other.
    captureGlowCutoff: float = 0.0

    def applyCaptureGlow(self, shader: Any, capturing: bool = True) -> None:
        """Tell ``shader`` the glow cut-off of the capture being drawn, or 0 where ``capturing`` is False and the frame is drawn"""
        setter = getattr(shader, 'set_glow_cutoff', None)
        if setter is not None:
            setter(self.captureGlowCutoff if capturing else 0.0)
    _zoneLighting: Any = None
    _probeLost = 0
    #: Image-based lights given a layer and not yet uploaded into it.
    _imageLights: Optional[dict[Any, Any]] = None
    #: What the scene's own image-based light was last uploaded against.
    _sceneLightMark: Any = None
    _lightVersions: Optional[dict[Any, int]] = None
    _probeSignature: Any = None

    @cached_property
    def zonePlanner(self) -> ZonePlanner:
        """Which zones reach what, and what a camera sees of them."""
        return ZonePlanner(self)

    def disposeResources(self) -> None:
        """Release the target zone probes are captured into."""
        let_go(self, '_captureTarget')
        let_go(self, '_probeTarget')
        let_go(self, '_probeAtlas')
        self._probeRequests = None
        self.zonePlanner.dropMasks()
        super().disposeResources()

    def placeZones(self) -> list[PlacedZone]:
        """Place every zone in the scene for this frame, and return them."""
        placed, changed = self.zonePlanner.place(self.paths.get(zonenodes.Zone, ()))
        if changed and self._zoneCaptures is not None:
            self._zoneCaptures.keep(self.zonePlanner.captureKeys(placed))
        return placed

    @property
    def zoneTable(self) -> Optional[zonelayers.ZoneTable]:
        """This frame's zones as a :class:`~OpenGLContext.passes.zonelayers.ZoneTable`."""
        return self.zonePlanner.table

    @property
    def zones(self) -> Sequence[PlacedZone]:
        """The zones placed for this frame."""
        return self.zonePlanner.zones

    def setupZones(self, matrix: Any) -> None:
        """Start a view: nothing is applied, and the camera is ``matrix``'s."""
        shader = self.shader_program
        self._zoneApplied = None
        self._lightsOffApplied = 0
        self.zonePlanner.beginView(matrix)
        if shader is None:
            return
        if hasattr(shader, 'set_zones'):
            shader.set_zones(None)
        if hasattr(shader, 'set_lights_off'):
            shader.set_lights_off(0)

    def zoneState(self, path: Any, tmatrix: Any, bvolume: Any) -> tuple[Optional[ZonePack], int]:
        """The environment layers and light mask the zones give one object (:meth:`ZonePlanner.state <OpenGLContext.passes.zoneplan.ZonePlanner.state>`)."""
        return self.zonePlanner.state(path, tmatrix, bvolume)

    def refreshZones(self, records: Sequence[Any]) -> None:
        """Classify, together, every record about to be drawn whose zones are stale."""
        self.zonePlanner.refresh(records)

    #: How many objects' zones are kept before the record is started afresh.
    KEPT_LIMIT = 50000

    #: How far the camera moves, in metres, before an object crossing more
    #: zones than the shader holds has its nearest zones chosen again.
    CAMERA_CELL = 32.0

    #: The scoped lights bound this frame, and each path's bits for them.
    lightScopes: lightscope.ScopeMasks = lightscope.ScopeMasks()

    def applyZones(self, shader: Any, path: Any, tmatrix: Any, bvolume: Any,
                   program: Any = None) -> None:
        """Hand the program the zones reaching the object about to be drawn

        and switch off the bound lights whose scope it is outside, and give it
        the LocalFog it is in where the pass applies them.
        """
        local_fog = getattr(self, 'applyLocalFog', None)
        if local_fog is not None:
            local_fog(shader, path)
        clip = getattr(self, 'applyClipPlanes', None)
        if clip is not None:
            clip(shader, path, tmatrix)
        scope = self.lightScopes.mask(path)
        if not self.zonePlanner.zones:
            self._applyLightsOff(shader, scope, program)
            return
        pack, mask = self.zonePlanner.stateFor(path, tmatrix, bvolume)
        self._applyZoneState(shader, pack, mask | scope, program)

    def lightsOffFor(self, path: Any, tmatrix: Any, bvolume: Any) -> int:
        """The mask of the lights that are off for an object: those the zones switch off and the scoped lights it is outside"""
        scope = self.lightScopes.mask(path)
        return self.zonePlanner.stateFor(path, tmatrix, bvolume)[1] | scope if self.zonePlanner.zones else scope

    def groupApart(self, records: Sequence[Any]) -> Optional[Callable[[Any], Hashable]]:
        """For the instance grouping of ``records``: what a record must share with the others of its group, or None

        One draw has one light mask and one set of clip planes. A zone's environment is weighed per fragment, so
        records that differ only in that share a group.
        """
        planes = getattr(self, 'clipPlanes', None)
        if not (self.lightScopes or self.zonePlanner.lightZones or planes):
            return None
        if self.zonePlanner.lightZones:
            self.refreshZones(records)
        clip = getattr(self, 'clipApart', None) if planes else None
        return lambda record: (self.lightsOffFor(record[4], record[2], record[3]),
                               None if clip is None else clip(record))

    def zoneKey(self, path: Any, tmatrix: Any, bvolume: Any) -> Hashable:
        """What :meth:`applyZones` would hand the program for an object: equal for two objects given the same zones and lights off"""
        scope = self.lightScopes.mask(path)
        if not self.zonePlanner.zones:
            return scope
        pack, mask = self.zonePlanner.stateFor(path, tmatrix, bvolume)
        return (None if pack is None else pack.key, mask | scope)

    def applyZonesToGroup(self, shader: Any, members: Sequence[Any],
                          program: Any = None, *, key: Hashable) -> None:
        """Hand the program the zones reaching any member of an instanced group.

        The group draws as one, so it takes the environment of the zones reaching
        the box around all of its members; per fragment, each member is weighted
        where it stands. The lights are those of the members, which
        :meth:`groupApart` gives the same mask. ``key`` is the group's own, the same from frame to frame
        whichever of its members are drawn
        (:attr:`~OpenGLContext.passes.instancing.InstanceGroup.key`); the box
        is made again when the members drawn, or their matrices or bounds,
        are other objects than it was made from.
        """
        if not members:
            return
        # The group draws as one, in the LocalFog of the first of it; no
        # ClipPlane clips a member of a group (ClipPlanes.apart).
        local_fog = getattr(self, 'applyLocalFog', None)
        if local_fog is not None:
            local_fog(shader, members[0][4])
        clip = getattr(self, 'applyClipPlanes', None)
        if clip is not None:
            clip(shader, None, None)
        if not self.zonePlanner.zones:
            self._applyLightsOff(shader, self._groupScope(members), program)
            return
        if len(members) == 1:
            record = members[0]
            self.applyZones(shader, record[4], record[2], record[3], program)
            return
        pack, mask = self._groupZoneState(members, key)
        self._applyZoneState(shader, pack, mask, program)

    def _groupScope(self, members: Sequence[Any]) -> int:
        """The lights that are off for the shapes of an instanced group: the scoped lights none of its members is inside the scope of"""
        scope = 0
        if self.lightScopes:
            for record in members:
                scope |= self.lightScopes.mask(record[4])
        return scope

    def _groupZoneState(self, members: Sequence[Any], key: Hashable) -> tuple[Optional[ZonePack], int]:
        """The zone pack of the box round an instanced group of two or more members, and the lights off for its members"""
        first = members[0]
        mask = self.lightsOffFor(first[4], first[2], first[3]) if self.zonePlanner.lightZones else self._groupScope(members)
        return self.zonePlanner.groupPack(members, key), mask

    def groupZoneKey(self, members: Sequence[Any], key: Hashable) -> Hashable:
        """What :meth:`applyZonesToGroup` hands the program for an instanced group: equal for two groups given the same zones and lights off"""
        if not self.zonePlanner.zones:
            return self._groupScope(members)
        if len(members) == 1:
            record = members[0]
            return self.zoneKey(record[4], record[2], record[3])
        pack, mask = self._groupZoneState(members, key)
        return (None if pack is None else pack.key, mask)

    def _applyZoneState(self, shader: Any, pack: Optional[ZonePack], mask: int,
                        program: Any) -> None:
        key = None if pack is None else pack.key
        # Identity first: a draw of an unmoved object hands back the very key
        # it was given, and comparing that one is all most draws need.
        if key is not self._zoneApplied and key != self._zoneApplied:
            setter = getattr(shader, 'set_zones', None)
            if setter is not None:
                setter(pack, program=program)
            self._zoneApplied = key
        self._applyLightsOff(shader, mask, program)

    def _applyLightsOff(self, shader: Any, mask: int, program: Any) -> None:
        if mask != self._lightsOffApplied:
            setter = getattr(shader, 'set_lights_off', None)
            if setter is not None:
                setter(mask, program=program)
            self._lightsOffApplied = mask

    @staticmethod
    def worldBox(tmatrix: Any, bvolume: Any) -> tuple[np.ndarray, np.ndarray]:
        """The world-space box around an object's bounds, or a vast one without."""
        return zonelayers.world_box(tmatrix, bvolume)

    # -- probes --------------------------------------------------------------
    def environmentZonesHaveProbes(self) -> bool:
        """Whether a zone of the frame lights from a probe of its own: an image-based light or a capture"""
        for placed in self.zonePlanner.environmentZones:
            setting = placed.setting(ENVIRONMENT)
            if isinstance(getattr(setting, 'light', None), ImageBasedLight) or bool(getattr(setting, 'capture', False)):
                return True
        return False

    def zoneProbeLayer(self, zone: PlacedZone) -> float:
        """Which probe layer ``zone``'s environment reads this frame.

        The scene's own environment for a zone that captures nothing, or
        whose capture cannot be read here -- the probe is not an array, or
        the environment is not the ``full`` probe. A capturing zone is asked
        for here, since this is where the pass learns something it lights is
        being drawn; until its first capture it reads the scene's
        environment, except inside that capture, where it reads none.
        """
        setting = zone.setting(ENVIRONMENT)
        light = getattr(setting, 'light', None) if setting is not None else None
        if isinstance(light, ImageBasedLight):
            return self._lightLayer(light)
        if setting is None or not bool(getattr(setting, 'capture', False)):
            return SCENE_PROBE
        probe = getattr(self, '_ibl_probe', None)
        lighting = self._zoneLighting
        if probe is None or not probe.arrayed or lighting is None or lighting[0] != 'full':
            return SCENE_PROBE
        schedule = self._zoneCaptures
        if schedule is None:
            schedule = self._zoneCaptures = CaptureSchedule()
        key = zone.zone
        if schedule.request(key):
            # The capture is drawn at the start of a frame, so a context that
            # draws only when asked has to be asked for one.
            self._askForFrame()
        layer = schedule.layer(key)
        if layer is None:
            return NO_ENVIRONMENT if self._zoneCapturing is zone.zone else SCENE_PROBE
        return float(layer)

    def _lightLayer(self, light: Any) -> float:
        """The layer an image-based light is in, once it has been uploaded.

        Its layer is reserved the first time it is asked for, and filled at
        the start of the next frame (:meth:`uploadImageLights`); until then
        the zone reads the scene's environment.
        """
        probe = getattr(self, '_ibl_probe', None)
        lighting = self._zoneLighting
        if probe is None or not probe.arrayed or lighting is None or lighting[0] != 'full':
            return SCENE_PROBE
        schedule = self._zoneCaptures
        if schedule is None:
            schedule = self._zoneCaptures = CaptureSchedule()
        if schedule.reserve(light) or (
                schedule.layer(light) is not None
                and self._uploadedLights().get(light) != light.version):
            self._waitingLights()[light] = light
            self._askForFrame()
        layer = schedule.layer(light)
        return SCENE_PROBE if layer is None else float(layer)

    def zoneCaptureSettled(self, zone: Any) -> bool:
        """Whether the ``Zone`` node ``zone`` has been captured and has no
        capture still to be drawn -- what a bake waits for before it reads
        :meth:`zoneLightImage`."""
        schedule = self._zoneCaptures
        return schedule is not None and schedule.settled(zone)

    def zoneLightImage(self, zone: Any) -> Optional[tuple[Any, Any]]:
        """``(irradiance, mips)`` of the ``Zone`` node ``zone``'s captured
        probe, read back from the GPU, or None before its first capture.

        ``irradiance`` is six float32 faces and ``mips`` the prefiltered
        levels, each six faces, as
        :meth:`~OpenGLContext.passes.ibl.IBLProbe.read_layer` answers them.
        Call it with the context current.
        """
        schedule = self._zoneCaptures
        probe = getattr(self, '_ibl_probe', None)
        layer = None if schedule is None else schedule.layer(zone)
        if layer is None or probe is None:
            return None
        found: tuple[Any, Any] = probe.read_layer(layer)
        return found

    def uploadImageLights(self, probe: Any) -> None:
        """Put every image-based light waiting for its layer into it, and the scene's into layer 0."""
        schedule = self._zoneCaptures
        if schedule is not None and schedule.layers > probe.layers:
            probe.grow(schedule.layers)
        if schedule is not None:
            waiting = self._waitingLights()
            uploaded = self._uploadedLights()
            for key, light in list(waiting.items()):
                layer = schedule.layer_of(key)
                current = uploaded.get(key) == light.version
                if layer is None or (schedule.layer(key) is not None and current):
                    del waiting[key]
                elif probe.upload_light(light, layer):
                    del waiting[key]
                    uploaded[key] = light.version
                    if schedule.layer(key) is None:
                        schedule.finished(key)
                    self.zonePlanner.probeVersion += 1
        scene = self.sceneImageLight()
        if scene is not None and getattr(scene, 'generated', None) is not None:
            self._convolveGenerated(probe, scene)
            return
        mark = (scene, getattr(scene, 'version', 0), probe.lost, probe.prefilter)
        if scene is not None and mark != self._sceneLightMark:
            if probe.upload_light(scene, 0):
                self._sceneLightMark = mark

    def _convolveGenerated(self, probe: Any, scene: Any) -> None:
        """Ask for the scene light's generated cube from its EnvironmentLight's
        origin, and convolve each new drawing of it into the probe's layer 0"""
        from OpenGLContext.passes.ibl import EnvironmentRead  # noqa: PLC0415 GL module
        from OpenGLContext.scenegraph.imagebasedlight import _rotation_matrix  # noqa: PLC0415 kept with its use
        found = self.sceneEnvironmentLight()
        if found is None:
            return
        source = scene.generated
        cube = self.requestGenerated(source, found[0])  # type: ignore[attr-defined]  # the pass's
        if cube is None:
            return
        drawn = self.generatedSchedule().drawn(source)  # type: ignore[attr-defined]  # the pass's
        mark = (scene, probe.lost, probe.prefilter, drawn)
        held = self._sceneLightMark
        if held is not None and held[0] is scene and held[1] == probe.lost and held[2] is probe.prefilter and held[3] == drawn:
            return
        red, green, blue = (float(value) * float(scene.intensity) for value in scene.tint[:3])
        turn = _rotation_matrix(scene.rotation) if scene.rotated else None
        if probe.convolve_scene(cube.texture, max(1, int(source.size)),
                                EnvironmentRead(turn, (red, green, blue))):
            self._sceneLightMark = mark

    def _waitingLights(self) -> dict[Any, Any]:
        """The image-based lights given a layer and not yet uploaded into it."""
        if self._imageLights is None:
            self._imageLights = {}
        return self._imageLights

    def _uploadedLights(self) -> dict[Any, int]:
        """The version each image-based light was last uploaded at."""
        if self._lightVersions is None:
            self._lightVersions = {}
        return self._lightVersions

    def sceneImageLight(self) -> Any:
        """The image-based light the scene itself is lit by, or None.

        A document's own ImageBasedLight, or else the first EnvironmentLight
        with one (:meth:`~OpenGLContext.scenegraph.environmentlight.EnvironmentLight.imageLight`).
        """
        for path in self.paths.get(ImageBasedLight, ()):
            if not getattr(path, 'broken', False):
                return path[-1]
        found = self.sceneEnvironmentLight()
        return None if found is None else found[1]

    def sceneEnvironmentLight(self) -> Optional[tuple[Any, Any]]:
        """(path, image-based light) of the first EnvironmentLight with a light; None"""
        for path in self.paths.get(x3dnodes.EnvironmentLight, ()):
            if getattr(path, 'broken', False):
                continue
            placed = getattr(path[-1], 'placed', None)
            light = placed(path) if placed is not None else None
            if light is not None:
                return path, light
        return None

    def environmentScopes(self) -> lightscope.Scoped:
        """The scene's EnvironmentLight, where its ``global`` is false, with its
        ``lightsOff`` bit: draws outside its group are drawn without it"""
        if any(not getattr(path, 'broken', False)
               for path in self.paths.get(ImageBasedLight, ())):
            return ()
        found = self.sceneEnvironmentLight()
        if found is None:
            return ()
        return lightscope.scoped_lights([found[0]], first=ENVIRONMENT_SCOPE_BIT)

    def zoneCaptureFaces(self) -> int:
        """How many faces of a zone's cube may be drawn in one frame."""
        return max(1, min(6, renderoptions.option_integer(self, 'zoneCaptureFaces')))

    def requestMirrorProbe(self, centre: Sequence[float], size: int = 256, depth: bool = False, faces_per_serve: int = 6,
                           glow_cutoff: float = 0.0) -> Any:
        """Ask for a capture of the scene from ``centre``, in the world, as the six faces of a probe.

        Returns a :class:`~OpenGLContext.passes.mirrorprobecapture.ProbeRequest`, answered by the
        frame that draws it, which is the next one: its ``faces`` are the ``(6, size, size, 3)`` array
        of linear radiance, or None while it is waiting; ``failed`` is True where drawing raised. With
        ``depth`` the request's ``depth`` is each face's depth as well
        (:class:`~OpenGLContext.passes.zoneprobes.DepthCapture`). A request with ``depth`` is drawn ``faces_per_serve`` faces
        to a frame, so a capture is spread over the frames the budget of a frame holds. Where ``glow_cutoff`` is above 0, a material
        whose emissive colour times its strength reaches it in a channel is drawn without its glow (a probe grid's capture with
        ``emissiveLights`` on).
        """
        from OpenGLContext.passes.mirrorprobecapture import ProbeRequest
        request = ProbeRequest((float(centre[0]), float(centre[1]), float(centre[2])), int(size), wants_depth=bool(depth),
                               faces_per_serve=int(faces_per_serve), glow_cutoff=float(glow_cutoff))
        if self._probeRequests is None:
            self._probeRequests = []
        self._probeRequests.append(request)
        return request

    def updateProbeGrids(self, frames: Sequence[Any]) -> None:
        """Take in the captures of the grids kept fresh, and ask for more; :class:`~OpenGLContext.passes.probegridpass.ProbeGridMixin` does."""

    #: The captures a frame serves when a bake asks for many at once; :func:`~OpenGLContext.passes.lightmapcapture.capture_cubes` sets it.
    captureBatch = 1

    #: The near plane of the captures asked for, or None for the camera's own.
    captureNear: Optional[float] = None

    def probeGridCaptureLimit(self) -> int:
        """How many probe captures a frame may serve; one, unless the grids kept fresh or a bake ask for more."""
        return max(1, int(self.captureBatch))

    def renderZoneProbes(self, frames: Sequence[Any], lighting: Any) -> None:
        """Draw this frame's share of the zone captures, before any view is drawn."""
        self._zoneLighting = lighting
        self.updateProbeGrids(frames)
        if self._probeRequests:
            from OpenGLContext.passes import mirrorprobecapture
            served = mirrorprobecapture.serve(self, self._probeRequests, frames, lighting, self.probeGridCaptureLimit())
            self._probeRequests[:] = [request for request in self._probeRequests if not request.settled]
            finished = [request.seconds for request in served if request.settled]
            if finished:
                # a capture drawn over several frames costs the sum of them
                self._probeServeCost = sum(finished) / len(finished)
        probe = getattr(self, '_ibl_probe', None)
        signature = (None if lighting is None else lighting[0], probe,
                     None if probe is None else (probe.arrayed, probe.ready))
        if signature != self._probeSignature:
            self._probeSignature = signature
            self.zonePlanner.probeVersion += 1
        schedule = self._zoneCaptures
        probe = getattr(self, '_ibl_probe', None)
        if probe is not None and schedule is None and self.sceneImageLight() is not None \
                and lighting is not None and lighting[0] == 'full' and probe.ready:
            self.uploadImageLights(probe)
        if schedule is None or probe is None or not probe.arrayed:
            return
        if lighting is None or lighting[0] != 'full' or not probe.ready:
            return
        if probe.lost != self._probeLost:
            self._probeLost = probe.lost
            schedule.lost()
            self.zonePlanner.probeVersion += 1
            self._waitingLights().update(self._everyImageLight())
        self.uploadImageLights(probe)
        camera = self._frameCamera(frames)
        if camera is not None:
            weights = self.zoneWeightsAt(camera)
            for placed in self.zonePlanner.environmentZones:
                setting = placed.setting(ENVIRONMENT)
                if bool(getattr(setting, 'capture', False)) \
                        and weights.get(placed, 0.0) >= 1.0:
                    schedule.camera_inside(placed.zone)
        by_key: dict[Hashable, PlacedZone] = {
            zone.zone: zone for zone in self.zonePlanner.environmentZones}
        key = schedule.next(lambda k: self._captureDistance(by_key.get(k), camera))
        if key is None:
            return
        zone = by_key.get(key)
        if zone is None:
            return
        if schedule.layers > probe.layers:
            probe.grow(schedule.layers)
            if probe.lost != self._probeLost:
                self._probeLost = probe.lost
                schedule.lost()
                self.zonePlanner.probeVersion += 1
            self.zonePlanner.probeVersion += 1
        faces = schedule.faces(key, self.zoneCaptureFaces())
        whole = bool(faces) and faces[-1] == 5
        name = getattr(zone.zone, 'DEF', None) or 'unnamed'
        try:
            drawn = self._drawCapture(zone, faces, frames, lighting, whole)
        except Exception:
            # One zone's capture failing leaves the others' probes, and the
            # zone reads the scene's environment until the probes are lost.
            log.exception('zone %r capture failed; it is lit by the scene\'s '
                          'environment until the probes are made again', name)
            schedule.failed(key)
            self.zonePlanner.probeVersion += 1
            return
        if not drawn:
            return
        if schedule.drawn(key, len(faces)):
            layer = schedule.layer_of(key)
            target = self._captureTarget
            if target is not None and target.cube is not None and layer is not None \
                    and probe.convolve(target.cube.id, layer, target.size):
                schedule.finished(key)
                self.zonePlanner.probeVersion += 1
                log.info('zone %r captured into probe layer %d (capture %d)',
                         name, layer, schedule.captured(key))
            elif schedule.refused(key):
                log.warning('zone %r: the probe did not take its capture into '
                            'layer %s; it is lit by the scene\'s environment '
                            'until the probes are made again', name, layer)
        # The frame after this one draws what was captured, and the next
        # capture if one is waiting.
        self._askForFrame()

    def _everyImageLight(self) -> dict[Any, Any]:
        """Every zone's image-based light, to upload again after a loss."""
        found = {}
        for zone in self.zonePlanner.environmentZones:
            light = getattr(zone.setting(ENVIRONMENT), 'light', None)
            if isinstance(light, ImageBasedLight):
                found[light] = light
        return found

    def _askForFrame(self) -> None:
        trigger = getattr(getattr(self, 'context', None), 'triggerRedraw', None)
        if trigger is not None:
            trigger(0)

    @staticmethod
    def _captureDistance(zone: Optional[PlacedZone], camera: Optional[np.ndarray]) -> float:
        if zone is None:
            return float('inf')
        if camera is None:
            return 0.0
        return max(0.0, float(zone.shape.distance(camera)))

    def _frameCamera(self, frames: Sequence[Any]) -> Optional[np.ndarray]:
        frame = self.activeFrame if self.activeFrame is not None else (frames[0] if frames else None)
        if frame is None:
            return None
        try:
            return np.linalg.inv(np.asarray(frame.modelView, 'd'))[3, :3]
        except np.linalg.LinAlgError:
            return None

    def _drawCapture(self, zone: PlacedZone, faces: Sequence[int],
                     frames: Sequence[Any], lighting: Any, whole: bool) -> bool:
        """Draw ``faces`` of ``zone``'s cube; False where there was nothing to draw from.

        ``whole`` says these faces finish the cube, whose mips are then made
        once the last is drawn. What drawing raises is raised, with the
        caller's target, view and program put back.
        """
        probe = self._ibl_probe
        target = self._captureTarget
        setting = zone.setting(ENVIRONMENT)
        size = capture_size(int(getattr(setting, 'captureSize', 0) or 0), probe.ENV_SIZE)
        if target is None or target.size != size:
            if target is not None:
                target.release()
            target = self._captureTarget = CaptureTarget(size)
        centre = zone.to_world(getattr(setting, 'captureCentre', (0.0, 0.0, 0.0)))
        return self.drawCubeFaces(target, centre, faces, frames, lighting, whole, zone.zone)

    @contextlib.contextmanager
    def shadowsAround(self, centres: Sequence[Any], frames: Sequence[Any]) -> Iterator[None]:
        """Draw the directional shadows a capture from ``centres`` reads, and put the frame's own back afterwards.

        A frame's cascades are fitted to one camera's view, and a cube capture looks every way from a point the
        camera was moved to, so a surface behind the camera or beside it would take the sun with no shadow. Inside the
        block the cascades are nested cubes about the mean of ``centres``, out to the farthest caster, drawn into the
        captures' own depth array (:meth:`~OpenGLContext.passes.shadowmixin.ShadowMapMixin.captureShadowMaps`), so the
        frame's maps are left as they are. Where the frame's own maps are still to be drawn (``_frameShadowsPending``),
        they are not drawn here as the block ends.
        """
        if not getattr(self, 'use_shadows', False):
            yield
            return
        points = np.asarray(centres, dtype='d').reshape(-1, 3)
        middle = points.mean(axis=0)
        self._shadow_fit = (middle, float(np.linalg.norm(points - middle, axis=1).max()))
        try:
            with self.captureShadowMaps():
                self.renderFrameShadows(self.shadowFrames(frames), self.activeFrame)
                yield
        finally:
            self._shadow_fit = None
            if not self._frameShadowsPending:
                self.renderFrameShadows(self.shadowFrames(frames), self.activeFrame)

    def drawCubeFaces(self, target: CaptureTarget, centre: Any, faces: Sequence[int],
                      frames: Sequence[Any], lighting: Any, whole: bool,
                      zone: Any = None, depth: Any = None, shadows: bool = True) -> bool:
        """:meth:`_drawCubeFaces` with the directional shadows fitted about ``centre``, or with those in force where
        ``shadows`` is False: a caller drawing several cubes in one :meth:`shadowsAround` of all their centres."""
        if not shadows:
            return self._drawCubeFaces(target, centre, faces, frames, lighting, whole, zone, depth)
        with self.shadowsAround([centre], frames):
            return self._drawCubeFaces(target, centre, faces, frames, lighting, whole, zone, depth)

    def _drawCubeFaces(self, target: CaptureTarget, centre: Any, faces: Sequence[int],
                       frames: Sequence[Any], lighting: Any, whole: bool,
                       zone: Any = None, depth: Any = None) -> bool:
        """Draw ``faces`` of the cube ``target`` holds, seen from ``centre`` in the world.

        ``zone`` is the zone whose own environment the capture is drawn without, or None
        for a capture the scene's environment lights. ``depth`` is a
        :class:`~OpenGLContext.passes.zoneprobes.DepthCapture` that is given the planes of
        the projection and each face's depth as it is drawn. False where there was nothing to
        draw from. What drawing raises is raised, with the caller's target, view and
        program put back.
        """
        from OpenGLContext import frustum as frustummodule
        from OpenGLContext.multiview.strategy import ViewFrame
        from OpenGLContext.passes import shadowmath
        from OpenGLContext.scenegraph.pbrmesh import PBRMesh
        template = self.activeFrame if self.activeFrame is not None else (frames[0] if frames else None)
        shader = self.shader_program
        if template is None or shader is None:
            return False
        gathered = self.frameGather()
        near, far = self._captureDepth(template, self.captureNear)
        projection = shadowmath.cube_projection(near, far)
        if depth is not None:
            depth.near, depth.far = float(near), float(far)
        active = self.activeFrame
        # A capture is seen from somewhere no mirror was drawn for, so the
        # mirrors in it show the probe rather than another view's reflection.
        mirrors = getattr(self, 'mirrors', None)
        lookups = None if mirrors is None else mirrors.lookups
        completed = False
        target.begin()
        try:
            if mirrors is not None:
                mirrors.lookups = {}
            self._zoneCapturing = zone
            self.zonePlanner.probeVersion += 1
            for face in faces:
                view = shadowmath.cube_face_view(centre, face)
                modelproj = np.dot(view, projection)
                frame = ViewFrame(
                    template.view, template.camera, (0, 0, target.size, target.size),
                    view, projection, modelproj,
                    frustummodule.Frustum.fromViewingMatrix(modelproj, normalize=1),
                    fitted=False)
                self.applyViewFrame(frame, gl=False)
                records = [record for record in self.renderSet(
                               view, gathered, self.layerMask(gathered))
                           if not record[0][0]]
                target.face(face)
                self.captureBackground(view)
                self.setupViewLighting(view, lighting, fitted=False)
                shader.use(lit=True)
                shader.set_hdr_output(True)
                self.applyCaptureGlow(shader)
                PBRMesh.reset_draw_state(self)
                self.shaderRenderOpaque(records, None)
                if depth is not None:
                    depth.faces.append(target.read_depth())
            completed = True
        finally:
            target.end(whole=whole and completed)
            PBRMesh.reset_draw_state(self)
            shader.use(lit=True)
            shader.set_hdr_output(frameplan.plan_of(self).hdr)
            self.applyCaptureGlow(shader, False)
            self._zoneCapturing = None
            self.zonePlanner.probeVersion += 1
            if mirrors is not None:
                mirrors.lookups = lookups if lookups is not None else {}
            self.clearPlanarReflection()
            if active is not None:
                self.applyViewFrame(active, gl=False)
        return True

    def drawCubeBatch(self, centres: Sequence[Any], size: int, frames: Sequence[Any],
                      lighting: Any, depths: Optional[Sequence[Any]] = None, faces: Sequence[int] = range(6)) -> Optional[np.ndarray]:
        """:meth:`_drawCubeBatch` with the directional shadows fitted about ``centres`` (:meth:`shadowsAround`)"""
        # Asked first: the caller draws the cubes one at a time where this answers None, under a fit of its own.
        if not self._cubeViewLimit(frames):
            return None
        with self.shadowsAround(centres, frames):
            return self._drawCubeBatch(centres, size, frames, lighting, depths, faces)

    def _cubeViewLimit(self, frames: Sequence[Any]) -> int:
        """The cube faces one submission draws here; 0 where the driver cannot share it or there is nothing to draw from."""
        from OpenGLContext.multiview.strategy import MultiviewCapabilities
        template = self.activeFrame if self.activeFrame is not None else (frames[0] if frames else None)
        if template is None or self.shader_program is None or self.settleMultiview() not in ('geometry', 'vertex') or self.layered:
            return 0
        limit = min(16, max(1, MultiviewCapabilities.detect().max_views))
        return limit if limit >= 2 else 0

    def _drawCubeBatch(self, centres: Sequence[Any], size: int, frames: Sequence[Any],
                       lighting: Any, depths: Optional[Sequence[Any]] = None, faces: Sequence[int] = range(6)) -> Optional[np.ndarray]:
        """The scene seen from each of ``centres``, drawn many faces to a submission: ``(N, len(faces), size, size, 3)`` radiance, the cube's six where ``faces`` is not narrowed.

        The faces are views of one shared submission (:meth:`renderShared`), each in a tile of an atlas,
        as many to a submission as the driver has viewports, so the scene is walked once for sixteen faces
        where :meth:`drawCubeFaces` walks it for each. The radiance is as the pass writes it, the
        camera's exposure not divided out. ``depths``, where given, holds one entry for each centre: a
        :class:`~OpenGLContext.passes.zoneprobes.DepthCapture` given the planes of the projection and each
        face's depth, read from its tile, or None for a centre that wants none; the depth of a ``faces`` that begins at
        face 0 replaces what the capture held and any other ``faces`` adds to it. None where nothing could be
        drawn or the driver cannot share a submission across views; the caller then draws a cube at a time.
        """
        from OpenGLContext import frustum as frustummodule
        from OpenGLContext.multiview.strategy import ViewFrame
        from OpenGLContext.passes import shadowmath
        from OpenGLContext.passes.reflectionatlas import ReflectionAtlas
        from OpenGLContext.scenegraph.pbrmesh import PBRMesh
        template = self.activeFrame if self.activeFrame is not None else (frames[0] if frames else None)
        shader = self.shader_program
        limit = self._cubeViewLimit(frames)
        if not limit:
            return None
        assert template is not None and shader is not None, '_cubeViewLimit answers 0 without them'
        columns = int(np.ceil(np.sqrt(limit)))
        atlas = self._probeAtlas
        if atlas is None:
            atlas = self._probeAtlas = ReflectionAtlas()
        atlas.ensure_size(columns * size, int(np.ceil(limit / columns)) * size)
        gathered = self.frameGather()
        near, far = self._captureDepth(template, self.captureNear)
        projection = shadowmath.cube_projection(near, far)
        wanted = list(depths) if depths is not None else [None] * len(centres)
        for depth in wanted:
            if depth is not None:
                depth.near, depth.far = float(near), float(far)
                if faces[0] == 0:
                    depth.faces.clear()
        jobs = [(index, place, face) for index in range(len(centres)) for place, face in enumerate(faces)]
        out = np.zeros((len(centres), len(faces), size, size, 3), dtype=np.float32)
        active = self.activeFrame
        mirrors = getattr(self, 'mirrors', None)
        lookups = None if mirrors is None else mirrors.lookups
        try:
            if mirrors is not None:
                mirrors.lookups = {}
            self._zoneCapturing = None
            self.zonePlanner.probeVersion += 1
            self.mirrors.claimReflectionUnit()
            atlas.unbind()
            for start in range(0, len(jobs), limit):
                part = jobs[start:start + limit]
                batch = []
                for slot, (index, _place, face) in enumerate(part):
                    view = shadowmath.cube_face_view(centres[index], face)
                    modelproj = np.dot(view, projection)
                    rect = ((slot % columns) * size, (slot // columns) * size, size, size)
                    frame = ViewFrame(
                        template.view, template.camera, rect, view, projection, modelproj,
                        frustummodule.Frustum.fromViewingMatrix(modelproj, normalize=1), fitted=False)
                    self.applyViewFrame(frame, gl=False)
                    frame.toRender = [record for record in self.renderSet(view, gathered, self.layerMask(gathered))
                                      if not record[0][0]]
                    batch.append(frame)
                if not self._drawCubeViews(atlas, batch, lighting, template):
                    return None
                image = np.asarray(atlas.texture.read(0, floats=True), dtype=np.float32)[..., :3]
                distances = (atlas.target.read_depth(0, 0, *atlas.size)
                             if any(wanted[index] is not None for index, _place, _face in part) else None)
                for slot, (index, place, _face) in enumerate(part):
                    x, y = (slot % columns) * size, (slot // columns) * size
                    out[index, place] = image[y:y + size, x:x + size]
                    depth = wanted[index]
                    if depth is not None and distances is not None:
                        depth.faces.append(distances[y:y + size, x:x + size].copy())
        finally:
            PBRMesh.reset_draw_state(self)
            shader.use(lit=True)
            shader.set_hdr_output(frameplan.plan_of(self).hdr)
            self.applyCaptureGlow(shader, False)
            self.zonePlanner.probeVersion += 1
            if mirrors is not None:
                mirrors.lookups = lookups if lookups is not None else {}
            self.clearPlanarReflection()
            if active is not None:
                self.applyViewFrame(active, gl=False)
        return out

    def captureSky(self, size: int) -> Optional[np.ndarray]:
        """The scene's background seen along each face of a cube: ``(6, size, size, 3)`` radiance, in :mod:`~OpenGLContext.passes.mirrorprobe`'s face order.

        A background is infinitely far, so every point sees the same one. The radiance is as the pass writes it,
        the camera's exposure not divided out. None where nothing could be drawn; zeros where the scene has no background.
        """
        from OpenGLContext import frustum as frustummodule
        from OpenGLContext.multiview.strategy import ViewFrame
        from OpenGLContext.passes import shadowmath
        from OpenGLContext.passes.reflectionatlas import ReflectionAtlas
        template = self.activeFrame
        if template is None or self.shader_program is None:
            return None
        atlas = self._probeAtlas
        if atlas is None:
            atlas = self._probeAtlas = ReflectionAtlas()
        columns = 3
        atlas.ensure_size(columns * size, 2 * size)
        near, far = self._captureDepth(template, self.captureNear)
        projection = shadowmath.cube_projection(near, far)
        out = np.zeros((6, size, size, 3), dtype=np.float32)
        self.mirrors.claimReflectionUnit()
        atlas.unbind()
        drawing = atlas.begin()
        try:
            batch = []
            for face in range(6):
                view = shadowmath.cube_face_view((0.0, 0.0, 0.0), face)
                modelproj = np.dot(view, projection)
                rect = ((face % columns) * size, (face // columns) * size, size, size)
                batch.append(ViewFrame(
                    template.view, template.camera, rect, view, projection, modelproj,
                    frustummodule.Frustum.fromViewingMatrix(modelproj, normalize=1), fitted=False))
            self._drawCubeBackgrounds(atlas, batch)
        finally:
            atlas.end(drawing)
            render_state.set_scissor(None)
            self.applyViewFrame(template, gl=False)
        image = np.asarray(atlas.texture.read(0, floats=True), dtype=np.float32)[..., :3]
        for face in range(6):
            x, y = (face % columns) * size, (face // columns) * size
            out[face] = image[y:y + size, x:x + size]
        return out

    def _drawCubeViews(self, atlas: Any, batch: list[Any], lighting: Any, template: Any) -> bool:
        """Draw the views of ``batch`` into their tiles of ``atlas``; False where the driver cannot share the draw."""
        from OpenGLContext.scenegraph.pbrmesh import PBRMesh
        shader = self.shader_program
        assert shader is not None, 'a capture is drawn with the pass program'
        drawing = atlas.begin()
        completed = False
        try:
            self._drawCubeBackgrounds(atlas, batch)
            found = self.renderShared(batch, None, lighting, capacity=len(batch), into_atlas=True)
            if found is None:
                return False
            for frame in batch:
                records = [record for record in frame.toRender if found.get(id(record[4])) is not record[4]]
                if not records:
                    continue
                self.applyViewFrame(frame, gl=False)
                render_state.set_viewport(*frame.rect)
                render_state.set_scissor(tuple(frame.rect))
                self.setupViewLighting(frame.modelView, lighting, fitted=False)
                shader.use(lit=True)
                shader.set_hdr_output(True)
                self.applyCaptureGlow(shader)
                PBRMesh.reset_draw_state(self)
                self.shaderRenderOpaque(records, None)
            completed = True
        finally:
            atlas.end(drawing)
            render_state.set_scissor(None)
        return completed

    def _drawCubeBackgrounds(self, atlas: Any, batch: list[Any]) -> None:
        """Clear the tile of each view of ``batch`` in ``atlas``, then draw the background behind each.

        A clear reaches the gutter round its tile, which overlaps the tiles beside it.
        """
        for frame in batch:
            atlas.clear(frame.rect)
        for frame in batch:
            self.applyViewFrame(frame, gl=False)
            render_state.set_viewport(*frame.rect)
            render_state.set_scissor(tuple(frame.rect))
            self.captureBackground(frame.modelView)

    @staticmethod
    def _captureDepth(template: Any, wanted: Optional[float] = None) -> tuple[float, float]:
        """The near and far planes of a capture, from the camera's own, ``wanted`` in place of its near plane."""
        try:
            fovy, aspect, near, far = template.camera.frustum
            near, far = max(float(near), 0.05), max(float(far), float(near) * 2.0)
        except (AttributeError, TypeError, ValueError):
            near, far = 0.1, 1000.0
        return (near if wanted is None else wanted), far

    def captureBackground(self, view: Any) -> None:
        """Draw the scene's background into a capture face looking along ``view``."""
        path = self.currentBackground()
        if path is None:
            return
        rotation = np.array(view, dtype='f')
        rotation[3, :3] = 0.0
        # As shaderBackgroundRender composes it, with the face's turn in
        # place of the camera's.
        self.matrix = np.dot(rotation,
                             path.transformMatrix(translate=0, scale=0, rotate=1))
        background = path[-1]
        self.capturingLight = True
        try:
            if hasattr(background, 'RenderShader'):
                background.RenderShader(mode=self, clear=True)
            else:
                background.Render(mode=self, clear=True)
        finally:
            self.capturingLight = False

    # -- what the camera sees ------------------------------------------------
    #: The nodes zones hide from the view being culled.
    _zoneHidden: frozenset[Any] = frozenset()

    def zoneHiddenAt(self, point: Optional[Any]) -> frozenset[Any]:
        """The nodes the zones hide from a camera at ``point`` (:meth:`ZonePlanner.hiddenAt <OpenGLContext.passes.zoneplan.ZonePlanner.hiddenAt>`)."""
        return self.zonePlanner.hiddenAt(point)

    def mirrorsZoned(self) -> bool:
        """Whether any zone has a say over which mirrors draw a reflection."""
        return self.zonePlanner.mirrorsZoned()

    def mirrorAllowed(self, record: Any, eye: Any) -> bool:
        """Whether a mirror's reflection may be drawn for a camera at ``eye``."""
        return self.zonePlanner.mirrorAllowed(record, eye)

    def zoneLightSeen(self, light: Any, frusta: Sequence[Any]) -> bool:
        """Whether ``light`` can light anything the views with ``frusta`` see."""
        return self.zonePlanner.lightSeen(light, frusta)

    def zoneWeightsAt(self, point: Any) -> dict[PlacedZone, float]:
        """Every zone's weight at ``point``, by its placement."""
        return self.zonePlanner.weightsAt(point)
