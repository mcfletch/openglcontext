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

:class:`~OpenGLContext.passes.glzones.Zones`, held as ``zoneStage``, draws the captures
zones ask for, before any view is drawn.
"""
from __future__ import annotations

from functools import cached_property
from collections.abc import Callable, Hashable, Sequence
from typing import TYPE_CHECKING, Any, Optional

import numpy as np
from vrml.x3d import nodes as x3dnodes

from OpenGLContext import renderoptions
from OpenGLContext.passes import zonelayers
from OpenGLContext.passes.disposal import PassResources
from OpenGLContext.passes.glzones import Zones
from OpenGLContext.passes import lightscope
from OpenGLContext.passes.zonelayers import ZonePack
from OpenGLContext.passes.zoneplan import ZonePlanner
from OpenGLContext.scenegraph import zone as zonenodes
from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight
from OpenGLContext.scenegraph.zone import (
    ENVIRONMENT, PlacedZone,
)

__all__ = ['ENVIRONMENT_SCOPE_BIT', 'ZonesMixin']

#: The bit of the lit program's ``lightsOff`` set for a draw outside a scoped
#: EnvironmentLight's group (``ENVIRONMENT_SCOPE_BIT`` in pbr.frag).
ENVIRONMENT_SCOPE_BIT = 24


class ZonesMixin(PassResources):
    """Zones for a render pass; see the module docstring."""

    if TYPE_CHECKING:  # pragma: no cover - what the pass supplies
        paths: dict[type, list[Any]]
        shader_program: Any

    # The defaults below are read-only or None: each pass makes its own
    # containers, so nothing one pass does is seen by another.

    #: What the program was last handed, so a run of alike draws uploads once.
    _zoneApplied: Any = None
    _lightsOffApplied = 0
    #: The light node bound to each slot, in slot order, for the light mask.
    boundLights: Sequence[Any] = ()
    #: The seconds the last frame's capture draws took each, until a grid's updater takes it.
    _probeServeCost: Optional[float] = None
    #: The zone whose probe is being drawn, while it is.
    _zoneCapturing: Any = None
    #: True while a capture draws the scene's background: what a capture holds is the light surfaces are lit and
    #: reflected by, so a sky is drawn in linear radiance, and without the sun the scene is lit by as a directional
    #: light.
    capturingLight: bool = False
    #: Whether the frame's own shadow maps are drawn after the captures being drawn now (:meth:`Zones.shadowsAround
    #: <OpenGLContext.passes.glzones.Zones.shadowsAround>`).
    _frameShadowsPending: bool = False
    #: The glow cut-off of the captures being drawn
    #: (:meth:`~OpenGLContext.passes.pbrpass.PBRShaderProgram.set_glow_cutoff`): a probe grid's with ``lights.emissive``
    #: on, 0 for every other.
    captureGlowCutoff: float = 0.0

    def applyCaptureGlow(self, shader: Any, capturing: bool = True) -> None:
        """Tell ``shader`` the glow cut-off of the capture being drawn, or 0 where ``capturing`` is False and the frame
        is drawn
        """
        setter = getattr(shader, 'set_glow_cutoff', None)
        if setter is not None:
            setter(self.captureGlowCutoff if capturing else 0.0)

    @cached_property
    def zonePlanner(self) -> ZonePlanner:
        """Which zones reach what, and what a camera sees of them."""
        return ZonePlanner(self)

    def disposeResources(self) -> None:
        """Release what zone probes are captured with."""
        self.zoneStage.release()
        self.zonePlanner.dropMasks()
        super().disposeResources()

    def placeZones(self) -> list[PlacedZone]:
        """Place every zone in the scene for this frame, and return them."""
        placed, changed = self.zonePlanner.place(self.paths.get(zonenodes.Zone, ()))
        captures = self.zoneStage.captures
        if changed and captures is not None:
            captures.keep(self.zonePlanner.captureKeys(placed))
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
        """The environment layers and light mask the zones give one object (:meth:`ZonePlanner.state
        <OpenGLContext.passes.zoneplan.ZonePlanner.state>`).
        """
        return self.zonePlanner.state(path, tmatrix, bvolume)

    def refreshZones(self, records: Sequence[Any]) -> None:
        """Classify, together, every record about to be drawn whose zones are stale."""
        self.zonePlanner.refresh(records)

    @cached_property
    def zoneStage(self) -> Zones:
        """The zones' probes: their captures and the lights uploaded into them."""
        return Zones(self)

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
        """The mask of the lights that are off for an object: those the zones switch off and the scoped lights it is
        outside
        """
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
        """What :meth:`applyZones` would hand the program for an object: equal for two objects given the same zones and
        lights off
        """
        scope = self.lightScopes.mask(path)
        if not self.zonePlanner.zones:
            return scope
        pack, mask = self.zonePlanner.stateFor(path, tmatrix, bvolume)
        return (None if pack is None else pack.key, mask | scope)

    def applyZonesToGroup(self, shader: Any, members: Sequence[Any],
                          program: Any = None, *, key: Hashable) -> None:
        """Hand the program the zones reaching any member of an instanced group.

        The group draws as one, so it takes the environment of the zones reaching the box around all of its members; per
        fragment, each member is weighted where it stands. The lights are those of the members, which :meth:`groupApart`
        gives the same mask. ``key`` is the group's own, the same from frame to frame whichever of its members are drawn
        (:attr:`~OpenGLContext.passes.instancing.InstanceGroup.key`); the box is made again when the members drawn, or
        their matrices or bounds, are other objects than it was made from.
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
        """The lights that are off for the shapes of an instanced group: the scoped lights none of its members is inside
        the scope of
        """
        scope = 0
        if self.lightScopes:
            for record in members:
                scope |= self.lightScopes.mask(record[4])
        return scope

    def _groupZoneState(self, members: Sequence[Any], key: Hashable) -> tuple[Optional[ZonePack], int]:
        """The zone pack of the box round an instanced group of two or more members, and the lights off for its members
        """
        first = members[0]
        mask = (
            self.lightsOffFor(first[4], first[2], first[3])
            if self.zonePlanner.lightZones
            else self._groupScope(members)
        )
        return self.zonePlanner.groupPack(members, key), mask

    def groupZoneKey(self, members: Sequence[Any], key: Hashable) -> Hashable:
        """What :meth:`applyZonesToGroup` hands the program for an instanced group: equal for two groups given the same
        zones and lights off
        """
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
        """Which probe layer ``zone``'s environment reads this frame (:meth:`Zones.probeLayer
        <OpenGLContext.passes.glzones.Zones.probeLayer>`).
        """
        return self.zoneStage.probeLayer(zone)

    def zoneCaptureSettled(self, zone: Any) -> bool:
        """Whether the ``Zone`` node ``zone`` has been captured and has no capture still to be drawn."""
        return self.zoneStage.captureSettled(zone)

    def zoneLightImage(self, zone: Any) -> Optional[tuple[Any, Any]]:
        """``(irradiance, mips)`` of the ``Zone`` node ``zone``'s captured probe, or None (:meth:`Zones.lightImage
        <OpenGLContext.passes.glzones.Zones.lightImage>`).
        """
        return self.zoneStage.lightImage(zone)

    def uploadImageLights(self, probe: Any) -> None:
        """Put every image-based light waiting for its layer into it, and the scene's into layer 0."""
        self.zoneStage.uploadImageLights(probe)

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

    def updateProbeGrids(self, frames: Sequence[Any]) -> None:
        """Take in the captures of the grids kept fresh, and ask for more;
        :class:`~OpenGLContext.passes.probegridpass.ProbeGridMixin` does.
        """

    #: The captures a frame serves when a bake asks for many at once;
    #: :func:`~OpenGLContext.passes.lightmapcapture.capture_cubes` sets it.
    captureBatch = 1

    #: The near plane of the captures asked for, or None for the camera's own.
    captureNear: Optional[float] = None

    def probeGridCaptureLimit(self) -> int:
        """How many probe captures a frame may serve; one, unless the grids kept fresh or a bake ask for more."""
        return max(1, int(self.captureBatch))

    def renderZoneProbes(self, frames: Sequence[Any], lighting: Any) -> None:
        """Draw this frame's share of the zone captures, before any view is drawn."""
        self.zoneStage.render(frames, lighting)

    def captureBackground(self, view: Any) -> None:
        """Draw the scene's background into a capture face looking along ``view``."""
        self.zoneStage.captureBackground(view)

    # -- what the camera sees ------------------------------------------------
    #: The nodes zones hide from the view being culled.
    _zoneHidden: frozenset[Any] = frozenset()

    def zoneHiddenAt(self, point: Optional[Any]) -> frozenset[Any]:
        """The nodes the zones hide from a camera at ``point`` (:meth:`ZonePlanner.hiddenAt
        <OpenGLContext.passes.zoneplan.ZonePlanner.hiddenAt>`).
        """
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
