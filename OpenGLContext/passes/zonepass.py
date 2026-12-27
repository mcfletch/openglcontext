"""The render pass's side of zones: placing them, applying them, capturing them.

Mixed into :class:`~OpenGLContext.passes._flat.FlatPass`. Once a frame
:meth:`ZonesMixin.placeZones` places every :class:`~OpenGLContext.scenegraph.zone.Zone`
in the scene; for each view :meth:`ZonesMixin.setupZones` clears what the
last view left on the program; and for each draw :meth:`ZonesMixin.applyZones`
hands the PBR program the environment layers and the light mask the object's
zones give it, uploading only when they differ from the last draw's.

What each object gets is worked out by
:mod:`OpenGLContext.passes.zonelayers` and kept per object until the object
moves past its slack, is scaled up or has new bounds, a zone near it moves or
changes, a probe finishes a capture or the lights change, so a still scene
pays a dictionary lookup per draw. A scene with no zones pays one test.

:meth:`ZonesMixin.renderZoneProbes` draws the captures zones ask for
(:mod:`OpenGLContext.passes.zoneprobes`), before any view is drawn.
"""
from __future__ import annotations

import contextlib
import logging
import time
from types import MappingProxyType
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


#: How many sets of hidden nodes have their path masks kept.
ZONE_MASKS = 8


class _ObjectZones:
    """What one object was last worked out to get from the zones.

    ``path``, ``matrix`` and ``bounds`` are the objects it was worked out
    for, held so that none of them is collected and its ``id`` given to
    another while this answers for it. ``centre`` is the object's origin in
    the world when it was classified, ``scale`` the largest scale of its
    matrix then, and ``slack`` how far it may move before any zone could see
    it differently. ``version`` is the pass's probe version ``pack`` was made
    at, and ``row`` the object's row in the pass's
    :class:`~OpenGLContext.passes.zonelayers.ObjectBoxes`. ``epoch`` is the
    pass's epoch the answer was made in; a zone changing near the object
    sets it to -1.
    """

    __slots__ = ('path', 'matrix', 'bounds', 'epoch', 'cell', 'kept', 'reach', 'mask',
                 'layers', 'pack', 'scale', 'centre', 'slack', 'version', 'lights',
                 'slots', 'row')

    def __init__(self, path: Any, matrix: Any, bounds: Any, epoch: int,
                 cell: tuple[int, ...], kept: list[Any],
                 reach: Optional[zonelayers.Reach]) -> None:
        self.path = path
        self.matrix = matrix
        self.bounds = bounds
        self.epoch = epoch
        self.cell = cell
        #: Every zone reaching the object, before the shader's limit.
        self.kept = kept
        self.reach = reach
        self.mask = 0
        self.layers: tuple[float, ...] = ()
        self.pack: Optional[ZonePack] = None
        self.scale = 0.0
        self.centre: Optional[tuple[float, float, float]] = None
        self.slack = 0.0
        self.version = -1
        #: :func:`~OpenGLContext.passes.zonelayers.light_decision`, and the
        #: slot version ``mask`` was made for.
        self.lights: tuple[frozenset[Any], bool] = (frozenset(), False)
        self.slots = -1
        self.row: Optional[int] = None


_largest_scale = zonelayers.largest_scale


def _same(these: Sequence[Any], those: Sequence[Any]) -> bool:
    """Whether two sequences hold the same objects, in order."""
    return len(these) == len(those) and all(
        one is other for one, other in zip(these, those, strict=True))


class _GroupBox:
    """The world box round an instanced group's members, as bounds to classify."""

    __slots__ = ('points',)

    def __init__(self, low: np.ndarray, high: np.ndarray) -> None:
        from OpenGLContext.scenegraph.zones import _corners
        self.points = np.concatenate([_corners(low, high), np.ones((8, 1))], axis=1)

    def getPoints(self) -> np.ndarray:
        return self.points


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

    #: Every zone this frame, placed.
    _zones: Sequence[PlacedZone] = ()
    #: The zones with an environment setting, and those with a lights one.
    _environmentZones: Sequence[PlacedZone] = ()
    _lightZones: Sequence[PlacedZone] = ()
    #: Each light node a zone names, with the zones naming it.
    _controlledLights: Mapping[Any, list[PlacedZone]] = MappingProxyType({})
    #: Bumped when every object's answer is let go of at once.
    _zoneEpoch = 0
    #: What each object was last worked out to get, by id of its path, which
    #: is a list and not hashable. The entry holds the path, so the id is not
    #: reused while it is kept, and a lookup checks the entry is the path's.
    _zoneObjects: Optional[dict[int, '_ObjectZones']] = None
    #: Where each object's answer holds, to find those a changed zone reaches.
    _objectBoxes: Optional[ObjectBoxes] = None
    #: Each zone's placement, reused while nothing about the zone has changed.
    _zonePlacements: Optional[dict[tuple[Zone, int], Any]] = None
    #: What the program was last handed, so a run of alike draws uploads once.
    _zoneApplied: Any = None
    _lightsOffApplied = 0
    #: The light node bound to each slot, in slot order, for the light mask.
    boundLights: Sequence[Any] = ()
    _boundLightsSeen: tuple[Any, ...] = ()
    #: The camera the current view looks from, in the world.
    _zoneCamera: Optional[np.ndarray] = None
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
    _zoneWarned = False
    #: The environment zones stacked for testing all at once, remade when the
    #: zones move.
    _environmentTable: Optional[zonelayers.ZoneTable] = None
    #: The zones with a lights setting, stacked the same way.
    _lightTable: Optional[zonelayers.ZoneTable] = None
    #: Every zone an object's classification depends on, for its slack.
    _slackTable: Optional[zonelayers.ZoneTable] = None
    #: Every zone, stacked for weighing all at once at one point.
    _allTable: Optional[zonelayers.ZoneTable] = None
    #: Every environment zone's distance from this view's camera, made the
    #: first time an object crossing too many zones asks.
    _nearness: Optional[dict[PlacedZone, float]] = None
    #: Every zone's weight at the last point asked about, with the table and
    #: the point it was worked out for.
    _weightsAt: Optional[tuple[Any, tuple[float, ...], dict[PlacedZone, float]]] = None
    #: Bumped whenever a probe layer's answer may have changed: a capture or
    #: an upload finishing, a capture starting or ending, a probe lost, the
    #: environment mode changing. A draw re-reads its layers only then.
    _probeVersion = 0
    _probeSignature: Any = None
    #: Each instanced group's box, by the group's key, with the member
    #: matrices and bounds it was made from.
    _zoneGroups: Optional[dict[Hashable, tuple[tuple[Any, ...], tuple[Any, ...],
                                               '_GroupBox', np.ndarray]]] = None
    #: Bumped when lights are bound to different slots.
    _slotVersion = 0
    #: The camera's cell for the view being drawn.
    _zoneCell: tuple[int, ...] = ()

    def disposeResources(self) -> None:
        """Release the target zone probes are captured into."""
        let_go(self, '_captureTarget')
        let_go(self, '_probeTarget')
        let_go(self, '_probeAtlas')
        self._probeRequests = None
        self._zoneMasks = self._zoneLevels = None
        super().disposeResources()

    # -- once a frame --------------------------------------------------------
    def placeZones(self) -> list[PlacedZone]:
        """Place every zone in the scene for this frame, and return them."""
        if self._zonePlacements is None:
            self._zonePlacements = {}
        found = []
        for path in self.paths.get(zonenodes.Zone, ()):
            if getattr(path, 'broken', False):
                continue
            found.append((path[-1], path.transformMatrix()))
        placed = zonenodes.placed_zones(found, self._zonePlacements)
        before = self._zones
        if not _same(placed, before):
            self._zonesChanged(before, placed, [zone for zone, _matrix in found])
        return placed

    def _zonesChanged(self, before: Sequence[PlacedZone], placed: list[PlacedZone],
                      nodes: Sequence[Zone]) -> None:
        """Take ``placed`` as the frame's zones, where they differ from ``before``.

        A zone that moved or changed has a new placement, so what differs is
        the zones that came, went or changed. The tables are made again, the
        captures of zones that went are let go of, and only the objects whose
        answers such a zone reaches -- where it was or where it is -- are
        classified again.
        """
        assert self._zonePlacements is not None
        seen: dict[Zone, int] = {}
        for node in nodes:
            seen[node] = seen.get(node, 0) + 1
        for key in [key for key in self._zonePlacements if key[1] >= seen.get(key[0], 0)]:
            del self._zonePlacements[key]
        if self._zoneCaptures is not None:
            self._zoneCaptures.keep(self._captureKeys(placed))
        environment = [z for z in placed if z.setting(ENVIRONMENT) is not None]
        lights = [z for z in placed if z.setting(LIGHTS) is not None]
        self._zones = placed
        self._environmentZones = environment
        self._lightZones = lights
        self._controlledLights = zonelayers.controlled_lights(placed)
        self._environmentTable = zonelayers.ZoneTable(environment)
        self._lightTable = zonelayers.ZoneTable(lights)
        self._allTable = zonelayers.ZoneTable(placed)
        self._slackTable = zonelayers.ZoneTable(
            [z for z in placed if z.setting(ENVIRONMENT) is not None
             or z.setting(LIGHTS) is not None])
        now, was = set(placed), set(before)
        self._staleNear([z for z in placed if z not in was]
                        + [z for z in before if z not in now])

    def _staleNear(self, changed: Sequence[PlacedZone]) -> None:
        """Mark stale every object whose answer one of ``changed`` reaches."""
        boxes = self._objectBoxes
        if boxes is None or not len(boxes):
            return
        for zone in changed:
            low, high = zonelayers.world_reach(zone)
            for held in boxes.overlapping(low, high):
                held.epoch = -1

    @staticmethod
    def _captureKeys(placed: Sequence[PlacedZone]) -> set[Any]:
        """What a probe layer may be held for: each zone, and each image light a zone names."""
        keys: set[Any] = set()
        for zone in placed:
            keys.add(zone.zone)
            light = getattr(zone.setting(ENVIRONMENT), 'light', None)
            if isinstance(light, ImageBasedLight):
                keys.add(light)
        return keys

    @property
    def zoneTable(self) -> Optional[zonelayers.ZoneTable]:
        """This frame's zones as a :class:`~OpenGLContext.passes.zonelayers.ZoneTable`."""
        return self._allTable

    @property
    def zones(self) -> Sequence[PlacedZone]:
        """The zones placed for this frame."""
        return self._zones

    # -- once a view ---------------------------------------------------------
    def setupZones(self, matrix: Any) -> None:
        """Start a view: nothing is applied, and the camera is ``matrix``'s."""
        shader = self.shader_program
        self._zoneApplied = None
        self._lightsOffApplied = 0
        try:
            self._zoneCamera = np.linalg.inv(np.asarray(matrix, 'd'))[3, :3]
        except np.linalg.LinAlgError:
            self._zoneCamera = None
        self._zoneCell = self._cameraCell()
        self._nearness = None
        # Objects stream in and out of a large world, and what the dead ones
        # were given is let go of wholesale; the living are classified again.
        if any(kept is not None and len(kept) > self.KEPT_LIMIT
               for kept in (self._zoneObjects, self._zoneGroups)):
            self._forgetObjects()
        bound = tuple(self.boundLights) + tuple(getattr(self, 'lightGroups', ()))
        if not _same(bound, self._boundLightsSeen):
            # Which light is in which slot decides the mask and nothing else,
            # so the objects keep their zones and only remake their masks.
            self._boundLightsSeen = bound
            self._slotVersion += 1
        if shader is None:
            return
        if hasattr(shader, 'set_zones'):
            shader.set_zones(None)
        if hasattr(shader, 'set_lights_off'):
            shader.set_lights_off(0)

    # -- once a draw ---------------------------------------------------------
    def zoneState(self, path: Any, tmatrix: Any, bvolume: Any
                  ) -> tuple[Optional[ZonePack], int]:
        """The environment layers and light mask the zones give one object.

        Which zones reach the object is kept until a zone moves or the object
        moves further than its slack -- the distance its bounding sphere had
        to the nearest zone edge when it was classified -- so a car driving
        down the middle of a forest zone is classified again only as it nears
        the next one. An object crossing more zones than the shader holds has
        its nearest ones chosen again as the camera moves a cell. The arrays
        are packed again only when the pass's probe version has moved on and
        a probe the object reads has changed.
        """
        if not self._environmentZones and not self._controlledLights and not self._lightZones:
            return None, 0
        objects = self._zoneObjects
        if objects is None:
            objects = self._zoneObjects = {}
        held = objects.get(id(path))
        if held is None or held.path is not path or not self._current(held, tmatrix, bvolume):
            self._classify([(path, tmatrix, bvolume)])
            held = objects[id(path)]
        if held.slots != self._slotVersion:
            held.slots = self._slotVersion
            held.mask = (self._lightMask(held.lights)
                         if self._controlledLights or self._lightZones else 0)
        if held.reach is not None and held.reach.limited:
            cell = self._zoneCell
            if cell != held.cell:
                held.cell = cell
                held.reach = zonelayers.chosen(held.kept, self._zoneCamera,
                                               self._zoneWarn, self._environmentTable,
                                               self._cameraNearness())
                held.pack = None
        if held.reach is None:
            return None, held.mask
        if held.pack is None or held.version != self._probeVersion:
            layers = zonelayers.probe_layers(held.reach, self.zoneProbeLayer)
            if held.pack is None or layers != held.layers:
                held.layers = layers
                held.pack = zonelayers.pack_reach(held.reach, layers)
            held.version = self._probeVersion
        return held.pack, held.mask

    def _lightMask(self, decision: tuple[frozenset[Any], bool]) -> int:
        """The lights `decision` switches off: a bit a slot, and from
        :data:`~OpenGLContext.passes.lightchoice.GROUP_SHIFT` up a bit for each
        group of the lights listed by cell"""
        mask = zonelayers.light_mask(decision, self.boundLights, self._controlledLights)
        groups = getattr(self, 'lightGroups', ())
        if groups:
            mask |= zonelayers.light_mask(decision, groups, self._controlledLights) << GROUP_SHIFT
        return mask

    def _current(self, held: Optional['_ObjectZones'], tmatrix: Any, bvolume: Any) -> bool:
        """Whether ``held`` still answers for an object placed by ``tmatrix``, bounded by ``bvolume``.

        A node's bounds are a new object whenever they change, so other
        bounds are other answers.
        """
        if held is None or held.epoch != self._zoneEpoch or held.bounds is not bvolume:
            return False
        if held.matrix is tmatrix:
            return True
        centre = held.centre
        if centre is None or held.slack <= 0.0:
            return False
        # The sphere is centred on the object's origin, so how far it moved is
        # how far the origin did: three numbers, and no matrix product.
        row = tmatrix[3]
        dx, dy, dz = float(row[0]) - centre[0], float(row[1]) - centre[1], \
            float(row[2]) - centre[2]
        if dx * dx + dy * dy + dz * dz > held.slack * held.slack:
            return False
        # The sphere holds the bounds however the object turns, but not once
        # it is scaled up.
        if _largest_scale(tmatrix) > held.scale * (1.0 + 1e-9):
            return False
        held.matrix = tmatrix
        return True

    def refreshZones(self, records: Sequence[Any]) -> None:
        """Classify, together, every record about to be drawn whose zones are stale.

        A still object keeps what it was given, and so does one that has not
        moved past its slack, so what is left here is the objects that moved
        near an edge -- and they are classified against every zone in one
        pass (:meth:`~OpenGLContext.passes.zonelayers.ZoneTable.classify_many`)
        rather than a numpy call apiece. Called once for each draw list, before
        the draws ask for their zones one at a time.
        """
        if not self._environmentZones and not self._lightZones:
            return
        objects = self._zoneObjects
        if objects is None:
            objects = self._zoneObjects = {}
        epoch = self._zoneEpoch
        found = objects.get
        current = self._current
        stale = []
        for record in records:
            held = found(id(record[4]))
            if held is not None and held.path is record[4] and held.matrix is record[2] \
                    and held.epoch == epoch and held.bounds is record[3]:
                continue                        # the common case, inline
            if not current(held, record[2], record[3]):
                stale.append((record[4], record[2], record[3]))
        if stale:
            self._classify(stale)

    def _classify(self, items: Sequence[tuple[Any, Any, Any]]) -> None:
        """Classify ``(path, matrix, bounds)`` items against the zones, all at once."""
        objects = self._zoneObjects
        if objects is None:
            objects = self._zoneObjects = {}
        rows = self._objectBoxes
        if rows is None:
            rows = self._objectBoxes = ObjectBoxes()
        minimums, maximums, scales, radii, centres = self._measure(
            [(matrix, bounds) for _path, matrix, bounds in items])
        table = self._environmentTable
        reached = (table.classify_many(minimums, maximums)
                   if table is not None and self._environmentZones
                   else [[] for _ in items])
        lit = bool(self._controlledLights or self._lightZones)
        lighting = (self._lightTable.classify_many(minimums, maximums)
                    if lit and self._lightTable is not None else [[] for _ in items])
        bounded = ~np.isnan(radii)
        slack = np.zeros(len(items))
        if bounded.any() and self._slackTable is not None:
            slack[bounded] = self._slackTable.sphere_slack(centres[bounded], radii[bounded])
        # Where each object may go without being classified again: its box,
        # and the sphere its slack lets it move in.
        room = np.where(bounded, np.nan_to_num(radii) + slack, 0.0)[:, None]
        lows = np.where(bounded[:, None], np.minimum(minimums, centres - room), minimums)
        highs = np.where(bounded[:, None], np.maximum(maximums, centres + room), maximums)
        cell = self._zoneCell
        for index, ((path, matrix, bounds), reaching) in enumerate(zip(items, reached, strict=True)):
            kept = zonelayers.stacked(reaching)
            found = zonelayers.chosen(kept, self._zoneCamera, self._zoneWarn, table,
                                      self._cameraNearness() if len(kept) > zonelayers.MAX_ZONE_LAYERS
                                      else None)
            held = _ObjectZones(path, matrix, bounds, self._zoneEpoch, cell, kept, found)
            if lit:
                held.lights = zonelayers.light_decision(lighting[index])
                held.mask = self._lightMask(held.lights)
            held.slots = self._slotVersion
            if bounded[index]:
                x, y, z = centres[index].tolist()
                held.centre = (x, y, z)
                held.scale = float(scales[index])
                held.slack = float(slack[index])
            before = objects.get(id(path))
            reused = before.row if before is not None and before.path is path else None
            held.row = rows.place(reused, held, lows[index], highs[index])
            objects[id(path)] = held  # noqa: OGC131 held is _ObjectZones(path, ...), which holds path

    def _measure(self, items: Sequence[tuple[Any, Any]]
                 ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """The world boxes and bounding spheres of many ``(matrix, bounds)``: :func:`~OpenGLContext.passes.zonelayers.measure_objects`."""
        return zonelayers.measure_objects(items)

    def _forgetObject(self, path: Any) -> None:
        """Let go of what ``path`` was worked out to get."""
        objects = self._zoneObjects
        if objects is None:
            return
        held = objects.get(id(path))
        if held is None or held.path is not path:
            return
        del objects[id(path)]  # noqa: OGC131 the entry under this id was just found to hold path
        if held.row is not None and self._objectBoxes is not None:
            self._objectBoxes.drop(held.row)

    def _forgetObjects(self) -> None:
        """Let go of what every object and group was worked out to get."""
        for kept in (self._zoneObjects, self._zoneGroups):
            if kept is not None:
                kept.clear()
        if self._objectBoxes is not None:
            self._objectBoxes.clear()

    #: How many objects' zones are kept before the record is started afresh.
    KEPT_LIMIT = 50000

    #: How far the camera moves, in metres, before an object crossing more
    #: zones than the shader holds has its nearest zones chosen again.
    CAMERA_CELL = 32.0

    def _cameraNearness(self) -> Optional[dict[PlacedZone, float]]:
        if self._nearness is None and self._zoneCamera is not None \
                and self._environmentTable is not None:
            self._nearness = self._environmentTable.nearness(self._zoneCamera)
        return self._nearness

    def _cameraCell(self) -> tuple[int, ...]:
        camera = self._zoneCamera
        if camera is None:
            return ()
        return tuple(int(v) for v in np.floor(np.asarray(camera) / self.CAMERA_CELL))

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
        if not self._zones:
            self._applyLightsOff(shader, scope, program)
            return
        pack, mask = self._zonesOf(path, tmatrix, bvolume)
        self._applyZoneState(shader, pack, mask | scope, program)

    def _zonesOf(self, path: Any, tmatrix: Any, bvolume: Any) -> tuple[Optional[ZonePack], int]:
        """The pack of the zones reaching an object and the lights it is outside the scope of, for a pass that has zones"""
        objects = self._zoneObjects
        held = None
        if objects is not None:
            held = objects.get(id(path))
        if (held is not None and held.path is path and held.matrix is tmatrix
                and held.epoch == self._zoneEpoch
                and held.bounds is bvolume
                and held.version == self._probeVersion and held.slots == self._slotVersion
                and (held.pack is not None or held.reach is None)
                and not (held.reach is not None and held.reach.limited
                         and held.cell != self._zoneCell)):
            # The common case -- an object that has not moved since its zones
            # were packed -- in as few steps as it can be.
            return held.pack, held.mask
        return self.zoneState(path, tmatrix, bvolume)

    def lightsOffFor(self, path: Any, tmatrix: Any, bvolume: Any) -> int:
        """The mask of the lights that are off for an object: those the zones switch off and the scoped lights it is outside"""
        scope = self.lightScopes.mask(path)
        return self._zonesOf(path, tmatrix, bvolume)[1] | scope if self._zones else scope

    def groupApart(self, records: Sequence[Any]) -> Optional[Callable[[Any], Hashable]]:
        """For the instance grouping of ``records``: what a record must share with the others of its group, or None

        One draw has one light mask and one set of clip planes. A zone's environment is weighed per fragment, so
        records that differ only in that share a group.
        """
        planes = getattr(self, 'clipPlanes', None)
        if not (self.lightScopes or self._lightZones or planes):
            return None
        if self._lightZones:
            self.refreshZones(records)
        clip = getattr(self, 'clipApart', None) if planes else None
        return lambda record: (self.lightsOffFor(record[4], record[2], record[3]),
                               None if clip is None else clip(record))

    def zoneKey(self, path: Any, tmatrix: Any, bvolume: Any) -> Hashable:
        """What :meth:`applyZones` would hand the program for an object: equal for two objects given the same zones and lights off"""
        scope = self.lightScopes.mask(path)
        if not self._zones:
            return scope
        pack, mask = self._zonesOf(path, tmatrix, bvolume)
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
        if not self._zones:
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
        groups = self._zoneGroups
        if groups is None:
            groups = self._zoneGroups = {}
        matrices = tuple(record[2] for record in members)
        bounds = tuple(record[3] for record in members)
        held = groups.get(key)
        if held is None or not _same(held[0], matrices) or not _same(held[1], bounds):
            # A member moved, or the group is new: the box round all of them,
            # as the bounds of one object placed where it already is.
            lows, highs = self._measure(list(zip(matrices, bounds, strict=True)))[:2]
            low, high = lows.min(axis=0), highs.max(axis=0)
            if held is not None:
                self._forgetObject(held[2])
            held = (matrices, bounds, _GroupBox(low, high), np.identity(4))
            groups[key] = held
        _matrices, _bounds, box, where = held
        first = members[0]
        mask = self.lightsOffFor(first[4], first[2], first[3]) if self._lightZones else self._groupScope(members)
        return self.zoneState(box, where, box)[0], mask

    def groupZoneKey(self, members: Sequence[Any], key: Hashable) -> Hashable:
        """What :meth:`applyZonesToGroup` hands the program for an instanced group: equal for two groups given the same zones and lights off"""
        if not self._zones:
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

    def _zoneWarn(self, message: str) -> None:
        """Say once, for the pass, that an object crosses more zones than it can take."""
        if not self._zoneWarned:
            self._zoneWarned = True
            log.info('zones: %s; objects this large are given the zones nearest '
                     'the camera, chosen again as it moves', message)

    # -- probes --------------------------------------------------------------
    def environmentZonesHaveProbes(self) -> bool:
        """Whether a zone of the frame lights from a probe of its own: an image-based light or a capture"""
        for placed in self._environmentZones:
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
                    self._probeVersion += 1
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
        return max(1, min(6, int(renderoptions.number(
            self, 'zoneCaptureFaces',
            renderoptions.env_number_once('OPENGLCONTEXT_ZONE_CAPTURE_FACES',
                                          FACES_PER_FRAME, integer=True)))))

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
            self._probeVersion += 1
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
            self._probeVersion += 1
            self._waitingLights().update(self._everyImageLight())
        self.uploadImageLights(probe)
        camera = self._frameCamera(frames)
        if camera is not None:
            weights = self.zoneWeightsAt(camera)
            for placed in self._environmentZones:
                setting = placed.setting(ENVIRONMENT)
                if bool(getattr(setting, 'capture', False)) \
                        and weights.get(placed, 0.0) >= 1.0:
                    schedule.camera_inside(placed.zone)
        by_key: dict[Hashable, PlacedZone] = {
            zone.zone: zone for zone in self._environmentZones}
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
                self._probeVersion += 1
            self._probeVersion += 1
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
            self._probeVersion += 1
            return
        if not drawn:
            return
        if schedule.drawn(key, len(faces)):
            layer = schedule.layer_of(key)
            target = self._captureTarget
            if target is not None and target.cube is not None and layer is not None \
                    and probe.convolve(target.cube.id, layer, target.size):
                schedule.finished(key)
                self._probeVersion += 1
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
        for zone in self._environmentZones:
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
            self._probeVersion += 1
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
            self._probeVersion += 1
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
            self._probeVersion += 1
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
            self._probeVersion += 1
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
    #: :meth:`zoneShown`'s masks, by the hidden set each was made for: the walk's nodes and a bool for each path.
    _zoneMasks: Optional[dict[frozenset[Any], tuple[Any, np.ndarray]]] = None
    #: :meth:`zoneShownLevels`' last answer, with the path generation and hidden set it was made for.
    _zoneLevels: Optional[tuple[tuple[int, frozenset[Any]], list[Any]]] = None

    def zoneHiddenAt(self, point: Optional[Any]) -> frozenset[Any]:
        """The nodes the zones hide from a camera at ``point``.

        A node a ``ZoneVisibility`` shows is drawn only for a camera inside a
        zone showing it, and one it hides is drawn only for a camera outside
        every zone hiding it. Where several zones name one node, the one on
        top at the camera decides.
        """
        if point is None or not self._zones:
            return frozenset()
        return zonelayers.hidden_nodes(self._zones, lambda: self.zoneWeightsAt(point))

    def zoneShown(self, gathered: Any) -> Optional[np.ndarray]:
        """A bool for each path of ``gathered``, False where a hidden node is on it, or None where nothing is hidden.

        A mask is kept for each set of hidden nodes, so a camera that stays where it is, or crosses back and
        forth over a zone's surface, asks about no path again until the walk is of other paths.
        """
        hidden = self._zoneHidden
        if not hidden:
            return None
        masks = self._zoneMasks
        if masks is None:
            masks = self._zoneMasks = {}
        held = masks.pop(hidden, None)
        if held is None or held[0] is not gathered.nodes:
            held = (gathered.nodes, np.fromiter(map(hidden.isdisjoint, gathered.paths), bool, len(gathered.paths)))
        masks[hidden] = held
        while len(masks) > ZONE_MASKS:
            del masks[next(iter(masks))]
        return held[1]

    def zoneShownLevels(self, paths: Sequence[Any], hidden: frozenset[Any], generation: int) -> Sequence[Any]:
        """Those of ``paths`` with no node of ``hidden`` on them.

        ``generation`` is the pass's count of changes to its paths; the answer is kept until it or ``hidden`` changes.
        """
        if not hidden:
            return paths
        held = self._zoneLevels
        if held is None or held[0] != (generation, hidden):
            held = self._zoneLevels = ((generation, hidden), [path for path in paths if hidden.isdisjoint(path)])
        return held[1]

    def mirrorsZoned(self) -> bool:
        """Whether any zone has a say over which mirrors draw a reflection."""
        return any(zone.setting(MIRRORS) is not None for zone in self._zones)

    def mirrorAllowed(self, record: Any, eye: Any) -> bool:
        """Whether a mirror's reflection may be drawn for a camera at ``eye``.

        A mirror a ``ZoneMirrors`` names draws its reflection only for a
        camera inside a zone naming it. Any other mirror draws its reflection
        except for a camera wholly inside a zone that switches mirrors off.
        """
        path = record[4]
        on_path = set(path)
        candidates = []
        names: dict[Any, list[Any]] = {}
        controlled = False
        weights = self.zoneWeightsAt(eye)
        for zone in self._zones:
            setting = zone.setting(MIRRORS)
            if setting is None:
                continue
            candidate = zone.candidate(MIRRORS, weights[zone])
            candidates.append(candidate)
            if candidate[1] is not None:
                mine = [node for node in getattr(setting, 'nodes', None) or ()
                        if node in on_path]
                if mine:
                    controlled = True
                    names[candidate[0]] = ['mirror']
        stack = zonemath.layers(candidates)
        if controlled:
            return zonemath.named_shares(stack, names).get('mirror', 0.0) > 0.0
        off = sum(layer.share for layer in stack if layer.block is None)
        return off < 1.0

    def zoneLightSeen(self, light: Any, frusta: Sequence[Any]) -> bool:
        """Whether ``light`` can light anything the views with ``frusta`` see.

        A light a ``ZoneLights`` names lights only what reaches a zone naming
        it, so where every such zone's shape and blend band is outside every
        frustum, nothing it lights is seen and its shadow map is not drawn. A
        light no zone names is not ruled out here, nor is any light where a
        frustum has no planes.
        """
        naming = self._controlledLights.get(light)
        if not naming:
            return True
        from OpenGLContext.frustum import boxes_outside
        to_world = np.linalg.inv(np.array([zone.shape.to_local for zone in naming]))
        halves = np.array([np.asarray(zone.shape.reach, 'd') + zone.blend for zone in naming])
        for frustum in frusta:
            planes = getattr(frustum, 'planes', None)
            if planes is None:
                return True
            if not boxes_outside(np.zeros(3), halves, to_world, planes).all():
                return True
        return False

    def zoneWeightsAt(self, point: Any) -> dict[PlacedZone, float]:
        """Every zone's weight at ``point``, by its placement.

        Worked out for every zone at once, and kept for as long as the zones
        and the point are the same, so the questions a view asks from its
        camera share one answer.
        """
        table = self._allTable
        if table is None:
            return {}
        where = tuple(float(v) for v in np.asarray(point, dtype='d')[:3])
        kept = self._weightsAt
        if kept is not None and kept[0] is table and kept[1] == where:
            return kept[2]
        weights = zonelayers.point_weights(table, where)
        self._weightsAt = (table, where, weights)
        return weights
