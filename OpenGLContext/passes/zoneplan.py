"""Which zones reach what, and what a camera sees of them.

:class:`ZonePlanner` places every :class:`~OpenGLContext.scenegraph.zone.Zone` of a
frame, works out what each object gets from them
(:mod:`~OpenGLContext.passes.zonelayers`) and answers which nodes, mirrors and lights
the zones leave a camera to see. It makes no graphics call. A pass holds one, and
reads from it what to hand its program for each draw.

What an object gets is kept until the object moves past its slack, is scaled up or
has new bounds, a zone near it moves or changes, a probe finishes a capture or the
lights change, so a still scene pays a dictionary lookup per draw.

The pass supplies ``boundLights``, ``lightScopes``, ``zoneProbeLayer(zone)``,
``KEPT_LIMIT`` and ``CAMERA_CELL``.
"""
from __future__ import annotations

import logging
from collections.abc import Hashable, Mapping, Sequence
from types import MappingProxyType
from typing import Any, Optional

import numpy as np

from OpenGLContext.passes import zonelayers
from OpenGLContext.passes.lightchoice import GROUP_SHIFT
from OpenGLContext.passes.zonelayers import ObjectBoxes, ZonePack
from OpenGLContext.scenegraph import zone as zonenodes
from OpenGLContext.scenegraph import zones as zonemath
from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight
from OpenGLContext.scenegraph.zone import ENVIRONMENT, LIGHTS, MIRRORS, PlacedZone, Zone

log = logging.getLogger(__name__)

__all__ = ('ZonePlanner', 'ZONE_MASKS')

#: How many sets of hidden nodes have their path masks kept.
ZONE_MASKS = 8

_largest_scale = zonelayers.largest_scale


class _ObjectZones:
    """What one object was last worked out to get from the zones.

    ``path``, ``matrix`` and ``bounds`` are the objects it was worked out
    for, held so that none of them is collected and its ``id`` given to
    another while this answers for it. ``centre`` is the object's origin in
    the world when it was classified, ``scale`` the largest scale of its
    matrix then, and ``slack`` how far it may move before any zone could see
    it differently. ``version`` is the planner's probe version ``pack`` was made
    at, and ``row`` the object's row in the planner's
    :class:`~OpenGLContext.passes.zonelayers.ObjectBoxes`. ``epoch`` is the
    planner's epoch the answer was made in; a zone changing near the object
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


class ZonePlanner:
    """The zones of one pass's frames, and what they give each object and camera."""

    #: Every zone this frame, placed; those with an environment setting, and those with a lights one.
    zones: Sequence[PlacedZone] = ()
    environmentZones: Sequence[PlacedZone] = ()
    lightZones: Sequence[PlacedZone] = ()
    #: Each light node a zone names, with the zones naming it.
    controlledLights: Mapping[Any, list[PlacedZone]] = MappingProxyType({})
    #: Every zone, stacked for weighing all at once at one point.
    table: Optional[zonelayers.ZoneTable] = None
    #: Bumped when every object's answer is let go of at once.
    epoch = 0
    #: What each object was last worked out to get, by id of its path, which
    #: is a list and not hashable. The entry holds the path, so the id is not
    #: reused while it is kept, and a lookup checks the entry is the path's.
    objects: Optional[dict[int, _ObjectZones]] = None
    #: Bumped whenever a probe layer's answer may have changed: a capture or
    #: an upload finishing, a capture starting or ending, a probe lost, the
    #: environment mode changing. A draw re-reads its layers only then.
    probeVersion = 0
    #: Bumped when lights are bound to different slots.
    slotVersion = 0
    #: The camera the current view looks from, in the world, and its cell.
    camera: Optional[np.ndarray] = None
    cell: tuple[int, ...] = ()
    #: Where each object's answer holds, to find those a changed zone reaches.
    _objectBoxes: Optional[ObjectBoxes] = None
    #: Each zone's placement, reused while nothing about the zone has changed.
    _placements: Optional[dict[tuple[Zone, int], Any]] = None
    #: The environment zones stacked for testing all at once, remade when the zones move.
    _environmentTable: Optional[zonelayers.ZoneTable] = None
    #: The zones with a lights setting, stacked the same way.
    _lightTable: Optional[zonelayers.ZoneTable] = None
    #: Every zone an object's classification depends on, for its slack.
    _slackTable: Optional[zonelayers.ZoneTable] = None
    #: Every environment zone's distance from this view's camera, made the
    #: first time an object crossing too many zones asks.
    _nearness: Optional[dict[PlacedZone, float]] = None
    #: Every zone's weight at the last point asked about, with the table and
    #: the point it was worked out for.
    _weightsAt: Optional[tuple[Any, tuple[float, ...], dict[PlacedZone, float]]] = None
    #: Each instanced group's box, by the group's key, with the member
    #: matrices and bounds it was made from.
    _groups: Optional[dict[Hashable, tuple[tuple[Any, ...], tuple[Any, ...], _GroupBox, np.ndarray]]] = None
    _boundSeen: tuple[Any, ...] = ()
    _warned = False
    #: :meth:`shown`'s masks, by the hidden set each was made for: the walk's nodes and a bool for each path.
    _masks: Optional[dict[frozenset[Any], tuple[Any, np.ndarray]]] = None
    #: :meth:`shownLevels`' last answer, with the path generation and hidden set it was made for.
    _levels: Optional[tuple[tuple[int, frozenset[Any]], list[Any]]] = None

    def __init__(self, owner: Any) -> None:
        #: The pass, for its bound lights, light scopes, probe layers and limits.
        self.owner = owner

    def dropMasks(self) -> None:
        """Let go of the masks of hidden paths, which hold the walk's nodes."""
        self._masks = self._levels = None

    def place(self, paths: Sequence[Any]) -> tuple[list[PlacedZone], bool]:
        """The zones at ``paths`` placed for this frame, and whether they differ from the last frame's."""
        if self._placements is None:
            self._placements = {}
        found = []
        for path in paths:
            if getattr(path, 'broken', False):
                continue
            found.append((path[-1], path.transformMatrix()))
        placed = zonenodes.placed_zones(found, self._placements)
        before = self.zones
        if _same(placed, before):
            return placed, False
        self._changed(before, placed, [zone for zone, _matrix in found])
        return placed, True

    def _changed(self, before: Sequence[PlacedZone], placed: list[PlacedZone],
                      nodes: Sequence[Zone]) -> None:
        """Take ``placed`` as the frame's zones, where they differ from ``before``.

        A zone that moved or changed has a new placement, so what differs is
        the zones that came, went or changed. The tables are made again, and
        only the objects whose
        answers such a zone reaches -- where it was or where it is -- are
        classified again.
        """
        assert self._placements is not None
        seen: dict[Zone, int] = {}
        for node in nodes:
            seen[node] = seen.get(node, 0) + 1
        for key in [key for key in self._placements if key[1] >= seen.get(key[0], 0)]:
            del self._placements[key]
        environment = [z for z in placed if z.setting(ENVIRONMENT) is not None]
        lights = [z for z in placed if z.setting(LIGHTS) is not None]
        self.zones = placed
        self.environmentZones = environment
        self.lightZones = lights
        self.controlledLights = zonelayers.controlled_lights(placed)
        self._environmentTable = zonelayers.ZoneTable(environment)
        self._lightTable = zonelayers.ZoneTable(lights)
        self.table = zonelayers.ZoneTable(placed)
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
    def captureKeys(placed: Sequence[PlacedZone]) -> set[Any]:
        """What a probe layer may be held for: each zone, and each image light a zone names."""
        keys: set[Any] = set()
        for zone in placed:
            keys.add(zone.zone)
            light = getattr(zone.setting(ENVIRONMENT), 'light', None)
            if isinstance(light, ImageBasedLight):
                keys.add(light)
        return keys

    # -- once a view ---------------------------------------------------------
    def beginView(self, matrix: Any) -> None:
        """Start a view, whose camera is ``matrix``'s, with the lights the pass has bound."""
        try:
            self.camera = np.linalg.inv(np.asarray(matrix, 'd'))[3, :3]
        except np.linalg.LinAlgError:
            self.camera = None
        self.cell = self._cameraCell()
        self._nearness = None
        # Objects stream in and out of a large world, and what the dead ones
        # were given is let go of wholesale; the living are classified again.
        if any(kept is not None and len(kept) > self.owner.KEPT_LIMIT
               for kept in (self.objects, self._groups)):
            self.forget()
        bound = tuple(self.owner.boundLights) + tuple(getattr(self.owner, 'lightGroups', ()))
        if not _same(bound, self._boundSeen):
            # Which light is in which slot decides the mask and nothing else,
            # so the objects keep their zones and only remake their masks.
            self._boundSeen = bound
            self.slotVersion += 1

    # -- once a draw ---------------------------------------------------------
    def state(self, path: Any, tmatrix: Any, bvolume: Any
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
        if not self.environmentZones and not self.controlledLights and not self.lightZones:
            return None, 0
        objects = self.objects
        if objects is None:
            objects = self.objects = {}
        held = objects.get(id(path))
        if held is None or held.path is not path or not self._current(held, tmatrix, bvolume):
            self._classify([(path, tmatrix, bvolume)])
            held = objects[id(path)]
        if held.slots != self.slotVersion:
            held.slots = self.slotVersion
            held.mask = (self._lightMask(held.lights)
                         if self.controlledLights or self.lightZones else 0)
        if held.reach is not None and held.reach.limited:
            cell = self.cell
            if cell != held.cell:
                held.cell = cell
                held.reach = zonelayers.chosen(held.kept, self.camera,
                                               self._warn, self._environmentTable,
                                               self._cameraNearness())
                held.pack = None
        if held.reach is None:
            return None, held.mask
        if held.pack is None or held.version != self.probeVersion:
            layers = zonelayers.probe_layers(held.reach, self.owner.zoneProbeLayer)
            if held.pack is None or layers != held.layers:
                held.layers = layers
                held.pack = zonelayers.pack_reach(held.reach, layers)
            held.version = self.probeVersion
        return held.pack, held.mask

    def stateFor(self, path: Any, tmatrix: Any, bvolume: Any) -> tuple[Optional[ZonePack], int]:
        """The pack of the zones reaching an object and the lights it is outside the scope of, for a pass that has zones
        """
        objects = self.objects
        held = None
        if objects is not None:
            held = objects.get(id(path))
        if (held is not None and held.path is path and held.matrix is tmatrix
                and held.epoch == self.epoch
                and held.bounds is bvolume
                and held.version == self.probeVersion and held.slots == self.slotVersion
                and (held.pack is not None or held.reach is None)
                and not (held.reach is not None and held.reach.limited
                         and held.cell != self.cell)):
            # The common case -- an object that has not moved since its zones
            # were packed -- in as few steps as it can be.
            return held.pack, held.mask
        return self.state(path, tmatrix, bvolume)

    def _lightMask(self, decision: tuple[frozenset[Any], bool]) -> int:
        """The lights `decision` switches off: a bit a slot, and from
        :data:`~OpenGLContext.passes.lightchoice.GROUP_SHIFT` up a bit for each
        group of the lights listed by cell"""
        mask = zonelayers.light_mask(decision, self.owner.boundLights, self.controlledLights)
        groups = getattr(self.owner, 'lightGroups', ())
        if groups:
            mask |= zonelayers.light_mask(decision, groups, self.controlledLights) << GROUP_SHIFT
        return mask

    def _current(self, held: Optional['_ObjectZones'], tmatrix: Any, bvolume: Any) -> bool:
        """Whether ``held`` still answers for an object placed by ``tmatrix``, bounded by ``bvolume``.

        A node's bounds are a new object whenever they change, so other
        bounds are other answers.
        """
        if held is None or held.epoch != self.epoch or held.bounds is not bvolume:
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

    def refresh(self, records: Sequence[Any]) -> None:
        """Classify, together, every record about to be drawn whose zones are stale.

        A still object keeps what it was given, and so does one that has not
        moved past its slack, so what is left here is the objects that moved
        near an edge -- and they are classified against every zone in one
        pass (:meth:`~OpenGLContext.passes.zonelayers.ZoneTable.classify_many`)
        rather than a numpy call apiece. Called once for each draw list, before
        the draws ask for their zones one at a time.
        """
        if not self.environmentZones and not self.lightZones:
            return
        objects = self.objects
        if objects is None:
            objects = self.objects = {}
        epoch = self.epoch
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
        objects = self.objects
        if objects is None:
            objects = self.objects = {}
        rows = self._objectBoxes
        if rows is None:
            rows = self._objectBoxes = ObjectBoxes()
        minimums, maximums, scales, radii, centres = self._measure(
            [(matrix, bounds) for _path, matrix, bounds in items])
        table = self._environmentTable
        reached = (table.classify_many(minimums, maximums)
                   if table is not None and self.environmentZones
                   else [[] for _ in items])
        lit = bool(self.controlledLights or self.lightZones)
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
        cell = self.cell
        for index, ((path, matrix, bounds), reaching) in enumerate(zip(items, reached, strict=True)):
            kept = zonelayers.stacked(reaching)
            found = zonelayers.chosen(kept, self.camera, self._warn, table,
                                      self._cameraNearness() if len(kept) > zonelayers.MAX_ZONE_LAYERS
                                      else None)
            held = _ObjectZones(path, matrix, bounds, self.epoch, cell, kept, found)
            if lit:
                held.lights = zonelayers.light_decision(lighting[index])
                held.mask = self._lightMask(held.lights)
            held.slots = self.slotVersion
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
        """The world boxes and bounding spheres of many ``(matrix, bounds)``:
        :func:`~OpenGLContext.passes.zonelayers.measure_objects`.
        """
        return zonelayers.measure_objects(items)

    def groupPack(self, members: Sequence[Any], key: Hashable) -> Optional[ZonePack]:
        """The zone pack of the box round an instanced group of two or more members"""
        groups = self._groups
        if groups is None:
            groups = self._groups = {}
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
        return self.state(box, where, box)[0]

    def _forgetObject(self, path: Any) -> None:
        """Let go of what ``path`` was worked out to get."""
        objects = self.objects
        if objects is None:
            return
        held = objects.get(id(path))
        if held is None or held.path is not path:
            return
        del objects[id(path)]  # noqa: OGC131 the entry under this id was just found to hold path
        if held.row is not None and self._objectBoxes is not None:
            self._objectBoxes.drop(held.row)

    def forget(self) -> None:
        """Let go of what every object and group was worked out to get."""
        for kept in (self.objects, self._groups):
            if kept is not None:
                kept.clear()
        if self._objectBoxes is not None:
            self._objectBoxes.clear()

    def _cameraNearness(self) -> Optional[dict[PlacedZone, float]]:
        if self._nearness is None and self.camera is not None \
                and self._environmentTable is not None:
            self._nearness = self._environmentTable.nearness(self.camera)
        return self._nearness

    def _cameraCell(self) -> tuple[int, ...]:
        camera = self.camera
        if camera is None:
            return ()
        return tuple(int(v) for v in np.floor(np.asarray(camera) / self.owner.CAMERA_CELL))

    def _warn(self, message: str) -> None:
        """Say once, for the pass, that an object crosses more zones than it can take."""
        if not self._warned:
            self._warned = True
            log.info('zones: %s; objects this large are given the zones nearest '
                     'the camera, chosen again as it moves', message)

    def hiddenAt(self, point: Optional[Any]) -> frozenset[Any]:
        """The nodes the zones hide from a camera at ``point``.

        A node a ``ZoneVisibility`` shows is drawn only for a camera inside a
        zone showing it, and one it hides is drawn only for a camera outside
        every zone hiding it. Where several zones name one node, the one on
        top at the camera decides.
        """
        if point is None or not self.zones:
            return frozenset()
        return zonelayers.hidden_nodes(self.zones, lambda: self.weightsAt(point))

    def shown(self, gathered: Any, hidden: frozenset[Any]) -> Optional[np.ndarray]:
        """A bool for each path of ``gathered``, False where a hidden node is on it, or None where ``hidden`` is empty.

        A mask is kept for each set of hidden nodes, so a camera that stays where it is, or crosses back and
        forth over a zone's surface, asks about no path again until the walk is of other paths.
        """
        if not hidden:
            return None
        masks = self._masks
        if masks is None:
            masks = self._masks = {}
        held = masks.pop(hidden, None)
        if held is None or held[0] is not gathered.nodes:
            held = (gathered.nodes, np.fromiter(map(hidden.isdisjoint, gathered.paths), bool, len(gathered.paths)))
        masks[hidden] = held
        while len(masks) > ZONE_MASKS:
            del masks[next(iter(masks))]
        return held[1]

    def shownLevels(self, paths: Sequence[Any], hidden: frozenset[Any], generation: int) -> Sequence[Any]:
        """Those of ``paths`` with no node of ``hidden`` on them.

        ``generation`` is the pass's count of changes to its paths; the answer is kept until it or ``hidden`` changes.
        """
        if not hidden:
            return paths
        held = self._levels
        if held is None or held[0] != (generation, hidden):
            held = self._levels = ((generation, hidden), [path for path in paths if hidden.isdisjoint(path)])
        return held[1]

    def mirrorsZoned(self) -> bool:
        """Whether any zone has a say over which mirrors draw a reflection."""
        return any(zone.setting(MIRRORS) is not None for zone in self.zones)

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
        weights = self.weightsAt(eye)
        for zone in self.zones:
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

    def lightSeen(self, light: Any, frusta: Sequence[Any]) -> bool:
        """Whether ``light`` can light anything the views with ``frusta`` see.

        A light a ``ZoneLights`` names lights only what reaches a zone naming
        it, so where every such zone's shape and blend band is outside every
        frustum, nothing it lights is seen and its shadow map is not drawn. A
        light no zone names is not ruled out here, nor is any light where a
        frustum has no planes.
        """
        naming = self.controlledLights.get(light)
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

    def weightsAt(self, point: Any) -> dict[PlacedZone, float]:
        """Every zone's weight at ``point``, by its placement.

        Worked out for every zone at once, and kept for as long as the zones
        and the point are the same, so the questions a view asks from its
        camera share one answer.
        """
        table = self.table
        if table is None:
            return {}
        where = tuple(float(v) for v in np.asarray(point, dtype='d')[:3])
        kept = self._weightsAt
        if kept is not None and kept[0] is table and kept[1] == where:
            return kept[2]
        weights = zonelayers.point_weights(table, where)
        self._weightsAt = (table, where, weights)
        return weights
