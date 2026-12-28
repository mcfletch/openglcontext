"""The probes of a GL pass's zones: what they capture and upload.

:class:`Zones` draws the captures zones ask for (:mod:`~OpenGLContext.passes.zoneprobes`)
before any view is drawn, uploads the image-based lights they name, and draws the cube
captures mirrors, probe grids and light maps ask for. A pass holds one as ``zoneStage``
(:class:`~OpenGLContext.passes.zonepass.ZonesMixin`), and draws the captures with its
own views, lighting and shadow maps.
"""
from __future__ import annotations

import contextlib
import logging
from collections.abc import Hashable, Iterator, Sequence
from typing import TYPE_CHECKING, Any, Optional

import numpy as np

from OpenGLContext.passes import frameplan
from OpenGLContext.passes.disposal import let_go
from OpenGLContext.passes.zonelayers import NO_ENVIRONMENT, SCENE_PROBE
from OpenGLContext.passes.zoneprobes import CaptureSchedule, CaptureTarget, capture_size
from OpenGLContext.render import state as render_state
from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight
from OpenGLContext.scenegraph.zone import ENVIRONMENT, PlacedZone
from OpenGLContext.strictfailures import reraise_if_strict

if TYPE_CHECKING:  # pragma: no cover - typing only
    from OpenGLContext.passes.zonepass import ZonesMixin

log = logging.getLogger(__name__)

__all__ = ('Zones',)


class Zones:
    """The probe captures of one pass's zones."""

    #: Which zones have a probe layer and when each is drawn, once one has asked.
    captures: Optional[CaptureSchedule] = None
    #: The cube a zone's capture is drawn into.
    captureTarget: Optional[CaptureTarget] = None
    #: The cube a mirror probe's capture is drawn into, and the captures asked for
    #: that have no answer yet (:mod:`~OpenGLContext.passes.mirrorprobecapture`).
    probeTarget: Optional[CaptureTarget] = None
    probeAtlas: Any = None
    probeRequests: Optional[list[Any]] = None
    #: The frame's lighting, whose first member is the environment mode.
    lighting: Any = None
    _probeLost = 0
    #: Image-based lights given a layer and not yet uploaded into it.
    _imageLights: Optional[dict[Any, Any]] = None
    #: What the scene's own image-based light was last uploaded against.
    _sceneLightMark: Any = None
    _lightVersions: Optional[dict[Any, int]] = None
    _probeSignature: Any = None

    def __init__(self, owner: "ZonesMixin") -> None:
        #: The pass, which draws what is captured.
        self.owner: Any = owner

    def release(self) -> None:
        """Release the targets captures are drawn into, with the owning context current. Idempotent."""
        let_go(self, 'captureTarget')
        let_go(self, 'probeTarget')
        let_go(self, 'probeAtlas')
        self.probeRequests = None

    def probeLayer(self, zone: PlacedZone) -> float:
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
        probe = getattr(self.owner, '_ibl_probe', None)
        lighting = self.lighting
        if probe is None or not probe.arrayed or lighting is None or lighting[0] != 'full':
            return SCENE_PROBE
        schedule = self.captures
        if schedule is None:
            schedule = self.captures = CaptureSchedule()
        key = zone.zone
        if schedule.request(key):
            # The capture is drawn at the start of a frame, so a context that
            # draws only when asked has to be asked for one.
            self.askForFrame()
        layer = schedule.layer(key)
        if layer is None:
            return NO_ENVIRONMENT if self.owner._zoneCapturing is zone.zone else SCENE_PROBE
        return float(layer)

    def _lightLayer(self, light: Any) -> float:
        """The layer an image-based light is in, once it has been uploaded.

        Its layer is reserved the first time it is asked for, and filled at
        the start of the next frame (:meth:`uploadImageLights`); until then
        the zone reads the scene's environment.
        """
        probe = getattr(self.owner, '_ibl_probe', None)
        lighting = self.lighting
        if probe is None or not probe.arrayed or lighting is None or lighting[0] != 'full':
            return SCENE_PROBE
        schedule = self.captures
        if schedule is None:
            schedule = self.captures = CaptureSchedule()
        if schedule.reserve(light) or (
                schedule.layer(light) is not None
                and self._uploadedLights().get(light) != light.version):
            self._waitingLights()[light] = light
            self.askForFrame()
        layer = schedule.layer(light)
        return SCENE_PROBE if layer is None else float(layer)

    def captureSettled(self, zone: Any) -> bool:
        """Whether the ``Zone`` node ``zone`` has been captured and has no
        capture still to be drawn -- what a bake waits for before it reads
        :meth:`lightImage`."""
        schedule = self.captures
        return schedule is not None and schedule.settled(zone)

    def lightImage(self, zone: Any) -> Optional[tuple[Any, Any]]:
        """``(irradiance, mips)`` of the ``Zone`` node ``zone``'s captured
        probe, read back from the GPU, or None before its first capture.

        ``irradiance`` is six float32 faces and ``mips`` the prefiltered
        levels, each six faces, as
        :meth:`~OpenGLContext.passes.ibl.IBLProbe.read_layer` answers them.
        Call it with the context current.
        """
        schedule = self.captures
        probe = getattr(self.owner, '_ibl_probe', None)
        layer = None if schedule is None else schedule.layer(zone)
        if layer is None or probe is None:
            return None
        found: tuple[Any, Any] = probe.read_layer(layer)
        return found

    def uploadImageLights(self, probe: Any) -> None:
        """Put every image-based light waiting for its layer into it, and the scene's into layer 0."""
        schedule = self.captures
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
                    self.owner.zonePlanner.probeVersion += 1
        scene = self.owner.sceneImageLight()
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
        found = self.owner.sceneEnvironmentLight()
        if found is None:
            return
        source = scene.generated
        cube = self.owner.requestGenerated(source, found[0])
        if cube is None:
            return
        drawn = self.owner.generatedSchedule().drawn(source)
        mark = (scene, probe.lost, probe.prefilter, drawn)
        held = self._sceneLightMark
        if (
            held is not None
            and held[0] is scene
            and held[1] == probe.lost
            and held[2] is probe.prefilter
            and held[3] == drawn
        ):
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

    def requestMirrorProbe(self, centre: Sequence[float], size: int = 256, depth: bool = False,
                           faces_per_serve: int = 6,
                           glow_cutoff: float = 0.0) -> Any:
        """Ask for a capture of the scene from ``centre``, in the world, as the six faces of a probe.

        Returns a :class:`~OpenGLContext.passes.mirrorprobecapture.ProbeRequest`, answered by the frame that draws it,
        which is the next one: its ``faces`` are the ``(6, size, size, 3)`` array of linear radiance, or None while it
        is waiting; ``failed`` is True where drawing raised. With ``depth`` the request's ``depth`` is each face's depth
        as well (:class:`~OpenGLContext.passes.zoneprobes.DepthCapture`). A request with ``depth`` is drawn
        ``faces_per_serve`` faces to a frame, so a capture is spread over the frames the budget of a frame holds. Where
        ``glow_cutoff`` is above 0, a material whose emissive colour times its strength reaches it in a channel is drawn
        without its glow (a probe grid's capture with ``lights.emissive`` on).
        """
        from OpenGLContext.passes.mirrorprobecapture import ProbeRequest
        request = ProbeRequest((float(centre[0]), float(centre[1]), float(centre[2])), int(size),
                               wants_depth=bool(depth),
                               faces_per_serve=int(faces_per_serve), glow_cutoff=float(glow_cutoff))
        if self.probeRequests is None:
            self.probeRequests = []
        self.probeRequests.append(request)
        return request

    def render(self, frames: Sequence[Any], lighting: Any) -> None:
        """Draw this frame's share of the zone captures, before any view is drawn."""
        self.lighting = lighting
        self.owner.updateProbeGrids(frames)
        if self.probeRequests:
            from OpenGLContext.passes import mirrorprobecapture
            served = mirrorprobecapture.serve(self.owner, self.probeRequests, frames, lighting,
                                              self.owner.probeGridCaptureLimit())
            self.probeRequests[:] = [request for request in self.probeRequests if not request.settled]
            finished = [request.seconds for request in served if request.settled]
            if finished:
                # a capture drawn over several frames costs the sum of them
                self.owner._probeServeCost = sum(finished) / len(finished)
        probe = getattr(self.owner, '_ibl_probe', None)
        signature = (None if lighting is None else lighting[0], probe,
                     None if probe is None else (probe.arrayed, probe.ready))
        if signature != self._probeSignature:
            self._probeSignature = signature
            self.owner.zonePlanner.probeVersion += 1
        schedule = self.captures
        probe = getattr(self.owner, '_ibl_probe', None)
        if probe is not None and schedule is None and self.owner.sceneImageLight() is not None \
                and lighting is not None and lighting[0] == 'full' and probe.ready:
            self.uploadImageLights(probe)
        if schedule is None or probe is None or not probe.arrayed:
            return
        if lighting is None or lighting[0] != 'full' or not probe.ready:
            return
        if probe.lost != self._probeLost:
            self._probeLost = probe.lost
            schedule.lost()
            self.owner.zonePlanner.probeVersion += 1
            self._waitingLights().update(self._everyImageLight())
        self.uploadImageLights(probe)
        camera = self.frameCamera(frames)
        if camera is not None:
            weights = self.owner.zoneWeightsAt(camera)
            for placed in self.owner.zonePlanner.environmentZones:
                setting = placed.setting(ENVIRONMENT)
                if bool(getattr(setting, 'capture', False)) \
                        and weights.get(placed, 0.0) >= 1.0:
                    schedule.camera_inside(placed.zone)
        by_key: dict[Hashable, PlacedZone] = {
            zone.zone: zone for zone in self.owner.zonePlanner.environmentZones}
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
                self.owner.zonePlanner.probeVersion += 1
            self.owner.zonePlanner.probeVersion += 1
        faces = schedule.faces(key, self.owner.zoneCaptureFaces())
        whole = bool(faces) and faces[-1] == 5
        name = getattr(zone.zone, 'DEF', None) or 'unnamed'
        try:
            drawn = self._drawCapture(zone, faces, frames, lighting, whole)
        except Exception:  # noqa: BLE001 one zone's failure leaves the other zones' probes
            reraise_if_strict()
            # One zone's capture failing leaves the others' probes, and the
            # zone reads the scene's environment until the probes are lost.
            log.exception('zone %r capture failed; it is lit by the scene\'s '
                          'environment until the probes are made again', name)
            schedule.failed(key)
            self.owner.zonePlanner.probeVersion += 1
            return
        if not drawn:
            return
        if schedule.drawn(key, len(faces)):
            layer = schedule.layer_of(key)
            target = self.captureTarget
            if target is not None and target.cube is not None and layer is not None \
                    and probe.convolve(target.cube.id, layer, target.size):
                schedule.finished(key)
                self.owner.zonePlanner.probeVersion += 1
                log.info('zone %r captured into probe layer %d (capture %d)',
                         name, layer, schedule.captured(key))
            elif schedule.refused(key):
                log.warning('zone %r: the probe did not take its capture into '
                            'layer %s; it is lit by the scene\'s environment '
                            'until the probes are made again', name, layer)
        # The frame after this one draws what was captured, and the next
        # capture if one is waiting.
        self.askForFrame()

    def _everyImageLight(self) -> dict[Any, Any]:
        """Every zone's image-based light, to upload again after a loss."""
        found = {}
        for zone in self.owner.zonePlanner.environmentZones:
            light = getattr(zone.setting(ENVIRONMENT), 'light', None)
            if isinstance(light, ImageBasedLight):
                found[light] = light
        return found

    def askForFrame(self) -> None:
        trigger = getattr(getattr(self.owner, 'context', None), 'triggerRedraw', None)
        if trigger is not None:
            trigger(0)

    @staticmethod
    def _captureDistance(zone: Optional[PlacedZone], camera: Optional[np.ndarray]) -> float:
        if zone is None:
            return float('inf')
        if camera is None:
            return 0.0
        return max(0.0, float(zone.shape.distance(camera)))

    def frameCamera(self, frames: Sequence[Any]) -> Optional[np.ndarray]:
        frame = self.owner.activeFrame if self.owner.activeFrame is not None else (frames[0] if frames else None)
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
        probe = self.owner._ibl_probe
        target = self.captureTarget
        setting = zone.setting(ENVIRONMENT)
        size = capture_size(int(getattr(setting, 'captureSize', 0) or 0), probe.ENV_SIZE)
        if target is None or target.size != size:
            if target is not None:
                target.release()
            target = self.captureTarget = CaptureTarget(size)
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
        if not getattr(self.owner, 'use_shadows', False):
            yield
            return
        points = np.asarray(centres, dtype='d').reshape(-1, 3)
        middle = points.mean(axis=0)
        self.owner._shadow_fit = (middle, float(np.linalg.norm(points - middle, axis=1).max()))
        try:
            with self.owner.captureShadowMaps():
                self.owner.renderFrameShadows(self.owner.shadowFrames(frames), self.owner.activeFrame)
                yield
        finally:
            self.owner._shadow_fit = None
            if not self.owner._frameShadowsPending:
                self.owner.renderFrameShadows(self.owner.shadowFrames(frames), self.owner.activeFrame)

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
        template = self.owner.activeFrame if self.owner.activeFrame is not None else (frames[0] if frames else None)
        shader = self.owner.shader_program
        if template is None or shader is None:
            return False
        gathered = self.owner.frameGather()
        near, far = self._captureDepth(template, self.owner.captureNear)
        projection = shadowmath.cube_projection(near, far)
        if depth is not None:
            depth.near, depth.far = float(near), float(far)
        active = self.owner.activeFrame
        # A capture is seen from somewhere no mirror was drawn for, so the
        # mirrors in it show the probe rather than another view's reflection.
        mirrors = getattr(self.owner, 'mirrors', None)
        lookups = None if mirrors is None else mirrors.lookups
        completed = False
        target.begin()
        try:
            if mirrors is not None:
                mirrors.lookups = {}
            self.owner._zoneCapturing = zone
            self.owner.zonePlanner.probeVersion += 1
            for face in faces:
                view = shadowmath.cube_face_view(centre, face)
                modelproj = np.dot(view, projection)
                frame = ViewFrame(
                    template.view, template.camera, (0, 0, target.size, target.size),
                    view, projection, modelproj,
                    frustummodule.Frustum.fromViewingMatrix(modelproj, normalize=1),
                    fitted=False)
                self.owner.applyViewFrame(frame, gl=False)
                records = [record for record in self.owner.renderSet(
                               view, gathered, self.owner.layerMask(gathered))
                           if not record[0][0]]
                target.face(face)
                self.captureBackground(view)
                self.owner.setupViewLighting(view, lighting, fitted=False)
                shader.use(lit=True)
                shader.set_hdr_output(True)
                self.owner.applyCaptureGlow(shader)
                PBRMesh.reset_draw_state(self.owner)
                self.owner.shaderRenderOpaque(records, None)
                if depth is not None:
                    depth.faces.append(target.read_depth())
            completed = True
        finally:
            target.end(whole=whole and completed)
            PBRMesh.reset_draw_state(self.owner)
            shader.use(lit=True)
            shader.set_hdr_output(frameplan.plan_of(self.owner).hdr)
            self.owner.applyCaptureGlow(shader, False)
            self.owner._zoneCapturing = None
            self.owner.zonePlanner.probeVersion += 1
            if mirrors is not None:
                mirrors.lookups = lookups if lookups is not None else {}
            self.owner.clearPlanarReflection()
            if active is not None:
                self.owner.applyViewFrame(active, gl=False)
        return True

    def drawCubeBatch(self, centres: Sequence[Any], size: int, frames: Sequence[Any],
                      lighting: Any, depths: Optional[Sequence[Any]] = None,
                      faces: Sequence[int] = range(6)) -> Optional[np.ndarray]:
        """:meth:`_drawCubeBatch` with the directional shadows fitted about ``centres`` (:meth:`shadowsAround`)"""
        # Asked first: the caller draws the cubes one at a time where this answers None, under a fit of its own.
        if not self._cubeViewLimit(frames):
            return None
        with self.shadowsAround(centres, frames):
            return self._drawCubeBatch(centres, size, frames, lighting, depths, faces)

    def _cubeViewLimit(self, frames: Sequence[Any]) -> int:
        """The cube faces one submission draws here; 0 where the driver cannot share it or there is nothing to draw
        from.
        """
        from OpenGLContext.multiview.strategy import MultiviewCapabilities
        template = self.owner.activeFrame if self.owner.activeFrame is not None else (frames[0] if frames else None)
        if (
            template is None
            or self.owner.shader_program is None
            or self.owner.settleMultiview() not in ('geometry', 'vertex')
            or self.owner.layered
        ):
            return 0
        limit = min(16, max(1, MultiviewCapabilities.detect().max_views))
        return limit if limit >= 2 else 0

    def _drawCubeBatch(self, centres: Sequence[Any], size: int, frames: Sequence[Any],
                       lighting: Any, depths: Optional[Sequence[Any]] = None,
                       faces: Sequence[int] = range(6)) -> Optional[np.ndarray]:
        """The scene seen from each of ``centres``, drawn many faces to a submission: ``(N, len(faces), size, size, 3)``
        radiance, the cube's six where ``faces`` is not narrowed.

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
        template = self.owner.activeFrame if self.owner.activeFrame is not None else (frames[0] if frames else None)
        shader = self.owner.shader_program
        limit = self._cubeViewLimit(frames)
        if not limit:
            return None
        assert template is not None and shader is not None, '_cubeViewLimit answers 0 without them'
        columns = int(np.ceil(np.sqrt(limit)))
        atlas = self.probeAtlas
        if atlas is None:
            atlas = self.probeAtlas = ReflectionAtlas()
        atlas.ensure_size(columns * size, int(np.ceil(limit / columns)) * size)
        gathered = self.owner.frameGather()
        near, far = self._captureDepth(template, self.owner.captureNear)
        projection = shadowmath.cube_projection(near, far)
        wanted = list(depths) if depths is not None else [None] * len(centres)
        for depth in wanted:
            if depth is not None:
                depth.near, depth.far = float(near), float(far)
                if faces[0] == 0:
                    depth.faces.clear()
        jobs = [(index, place, face) for index in range(len(centres)) for place, face in enumerate(faces)]
        out = np.zeros((len(centres), len(faces), size, size, 3), dtype=np.float32)
        active = self.owner.activeFrame
        mirrors = getattr(self.owner, 'mirrors', None)
        lookups = None if mirrors is None else mirrors.lookups
        try:
            if mirrors is not None:
                mirrors.lookups = {}
            self.owner._zoneCapturing = None
            self.owner.zonePlanner.probeVersion += 1
            self.owner.mirrors.claimReflectionUnit()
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
                    self.owner.applyViewFrame(frame, gl=False)
                    frame.toRender = [
                        record
                        for record in self.owner.renderSet(view, gathered, self.owner.layerMask(gathered))
                        if not record[0][0]
                    ]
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
            PBRMesh.reset_draw_state(self.owner)
            shader.use(lit=True)
            shader.set_hdr_output(frameplan.plan_of(self.owner).hdr)
            self.owner.applyCaptureGlow(shader, False)
            self.owner.zonePlanner.probeVersion += 1
            if mirrors is not None:
                mirrors.lookups = lookups if lookups is not None else {}
            self.owner.clearPlanarReflection()
            if active is not None:
                self.owner.applyViewFrame(active, gl=False)
        return out

    def captureSky(self, size: int) -> Optional[np.ndarray]:
        """The scene's background seen along each face of a cube: ``(6, size, size, 3)`` radiance, in
        :mod:`~OpenGLContext.passes.mirrorprobe`'s face order.

        A background is infinitely far, so every point sees the same one. The radiance is as the pass writes it, the
        camera's exposure not divided out. None where nothing could be drawn; zeros where the scene has no background.
        """
        from OpenGLContext import frustum as frustummodule
        from OpenGLContext.multiview.strategy import ViewFrame
        from OpenGLContext.passes import shadowmath
        from OpenGLContext.passes.reflectionatlas import ReflectionAtlas
        template = self.owner.activeFrame
        if template is None or self.owner.shader_program is None:
            return None
        atlas = self.probeAtlas
        if atlas is None:
            atlas = self.probeAtlas = ReflectionAtlas()
        columns = 3
        atlas.ensure_size(columns * size, 2 * size)
        near, far = self._captureDepth(template, self.owner.captureNear)
        projection = shadowmath.cube_projection(near, far)
        out = np.zeros((6, size, size, 3), dtype=np.float32)
        self.owner.mirrors.claimReflectionUnit()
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
            self.owner.applyViewFrame(template, gl=False)
        image = np.asarray(atlas.texture.read(0, floats=True), dtype=np.float32)[..., :3]
        for face in range(6):
            x, y = (face % columns) * size, (face // columns) * size
            out[face] = image[y:y + size, x:x + size]
        return out

    def _drawCubeViews(self, atlas: Any, batch: list[Any], lighting: Any, template: Any) -> bool:
        """Draw the views of ``batch`` into their tiles of ``atlas``; False where the driver cannot share the draw."""
        from OpenGLContext.scenegraph.pbrmesh import PBRMesh
        shader = self.owner.shader_program
        assert shader is not None, 'a capture is drawn with the pass program'
        drawing = atlas.begin()
        completed = False
        try:
            self._drawCubeBackgrounds(atlas, batch)
            found = self.owner.renderShared(batch, None, lighting, capacity=len(batch), into_atlas=True)
            if found is None:
                return False
            for frame in batch:
                records = [record for record in frame.toRender if found.get(id(record[4])) is not record[4]]
                if not records:
                    continue
                self.owner.applyViewFrame(frame, gl=False)
                render_state.set_viewport(*frame.rect)
                render_state.set_scissor(tuple(frame.rect))
                self.owner.setupViewLighting(frame.modelView, lighting, fitted=False)
                shader.use(lit=True)
                shader.set_hdr_output(True)
                self.owner.applyCaptureGlow(shader)
                PBRMesh.reset_draw_state(self.owner)
                self.owner.shaderRenderOpaque(records, None)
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
            self.owner.applyViewFrame(frame, gl=False)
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
        path = self.owner.currentBackground()
        if path is None:
            return
        rotation = np.array(view, dtype='f')
        rotation[3, :3] = 0.0
        # As shaderBackgroundRender composes it, with the face's turn in
        # place of the camera's.
        self.owner.matrix = np.dot(rotation,
                             path.transformMatrix(translate=0, scale=0, rotate=1))
        background = path[-1]
        self.owner.capturingLight = True
        try:
            if hasattr(background, 'RenderShader'):
                background.RenderShader(mode=self.owner, clear=True)
            else:
                background.Render(mode=self.owner, clear=True)
        finally:
            self.owner.capturingLight = False
