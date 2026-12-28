"""Zones on a render device: what they say about each draw and the camera, worked out with no device.

:mod:`OpenGLContext.passes.zonepass` is the GL pass's side of :mod:`OpenGLContext.scenegraph.zone`; this module is the
WebGPU pass's, over the same arithmetic (:mod:`OpenGLContext.passes.zonelayers`).  A frame's zones are placed once
(:meth:`FrameZones.place`); each draw is then asked which environment layers reach it (:meth:`FrameZones.pack`, a
:class:`~OpenGLContext.passes.zonelayers.ZonePack` as the shader's ``zone_states`` holds it), which of the lights zones
control are off for it (:meth:`FrameZones.lights_off`), and the camera which nodes zones hide
(:meth:`FrameZones.hidden_at`).  An answer is kept for a draw while its object, the zones, the probe layers and the
lights' slots are what it was worked out for.

A zone's probe layers and the captures that fill them are :class:`ProbeLayers`'.
"""
from __future__ import annotations

import logging
import operator
from collections.abc import Callable, Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.passes import zonelayers
from OpenGLContext.passes.device import changewatch
from OpenGLContext.passes.zonelayers import ZonePack
from OpenGLContext.scenegraph import zone as zonenodes
from OpenGLContext.scenegraph import zones as zonemath
from OpenGLContext.scenegraph.zone import ENVIRONMENT, LIGHTS, MIRRORS, PlacedZone

log = logging.getLogger(__name__)

__all__ = ['FrameZones', 'ZONE_BYTES', 'pack_zone_state', 'world_box']

#: Bytes of one zone state, the shader's ``ZoneState``: the layer count and the kinds (two vectors), the layers'
#: world-to-shape matrices, their dimensions, and their intensity, blend and probe layer.
ZONE_BYTES = 16 + 16 + zonelayers.MAX_ZONE_LAYERS * (64 + 16 + 16)

def pack_zone_state(pack: ZonePack) -> bytes:
    """``pack``, the zones reaching a draw, as the bytes of a ``ZoneState``."""
    layers = zonelayers.MAX_ZONE_LAYERS
    head = np.zeros((2, 4), dtype=np.float32)
    head[0, 0] = float(pack.count)
    head[1, :layers] = np.asarray(pack.kinds, dtype=np.float32)[:layers]
    return (head.tobytes() + np.ascontiguousarray(pack.to_local, dtype=np.float32).tobytes()
            + np.ascontiguousarray(pack.shape, dtype=np.float32).tobytes()
            + np.ascontiguousarray(pack.light, dtype=np.float32).tobytes())


world_box = zonelayers.world_box


class _Answer:
    """What one draw was last worked out to get: held with the objects it was made for, so none is collected and its id
    given to another.
    """

    __slots__ = ('path', 'world', 'bounds', 'epoch', 'cell', 'version', 'slots', 'kept', 'reach', 'layers', 'pack',
                 'mask', 'lights',
                 'centre', 'scale', 'slack')

    def __init__(self, path: Any, world: Any, bounds: Any, epoch: int, cell: tuple[int, ...]) -> None:
        self.path = path
        self.world = world
        self.bounds = bounds
        self.epoch = epoch
        self.cell = cell
        self.version = -1
        self.slots = -1
        #: Every zone reaching the object, before the shader's limit.
        self.kept: list[tuple[PlacedZone, bool]] = []
        self.reach: Optional[zonelayers.Reach] = None
        self.layers: tuple[float, ...] = ()
        self.pack: Optional[ZonePack] = None
        self.mask = 0
        self.lights: tuple[frozenset[Any], bool] = (frozenset(), False)
        #: Where the object's origin was, the largest scale of its matrix and how far it may move before a zone could
        #: see it differently (0 for no bounds).
        self.centre: Optional[tuple[float, float, float]] = None
        self.scale = 0.0
        self.slack = 0.0


class FrameZones:
    """The zones of the scene and what they say about each draw, kept from frame to frame."""

    #: How many draws' answers are kept before the record starts afresh.
    KEPT_LIMIT = 50000
    #: The camera's cell, in metres, in which an object that crosses more zones than the shader holds keeps the zones it
    #: chose.
    CAMERA_CELL = 32.0

    def __init__(self) -> None:
        self._placements: dict[tuple[Any, int], Any] = {}
        self.zones: Sequence[PlacedZone] = ()
        self.environment: Sequence[PlacedZone] = ()
        self.lit: Sequence[PlacedZone] = ()
        self.controlled: Any = {}
        self._environment_table: Optional[zonelayers.ZoneTable] = None
        self._light_table: Optional[zonelayers.ZoneTable] = None
        self._all_table: Optional[zonelayers.ZoneTable] = None
        self._slack_table: Optional[zonelayers.ZoneTable] = None
        self._answers: dict[int, _Answer] = {}
        #: Moved when the zones change, which lets go of every answer.
        self.epoch = 0
        #: Moved when a probe layer's answer may have changed, and when lights are bound to other slots.
        self.probe_version = 0
        self.slot_version = 0
        self._slots: tuple[Any, ...] = ()
        self._model_view: Any = None
        self._camera_known = False
        self._camera_at: Optional[np.ndarray] = None
        self._cell_at: tuple[int, ...] = ()
        self._weights: Optional[tuple[Any, tuple[float, ...], dict[PlacedZone, float]]] = None
        #: The nodes hidden at the last camera point asked, with the zones' epoch and the point.
        self._hidden: Optional[tuple[int, tuple[float, ...], frozenset[Any]]] = None
        self._warned = False
        #: The paths of the last placing and the count of the stamp it was made at.
        self._standing: Optional[tuple[tuple[Any, ...], int]] = None

    def __bool__(self) -> bool:
        return bool(self.zones)

    @property
    def active(self) -> bool:
        """Whether any zone supplies an environment or a light, which is what a draw asks of them."""
        return bool(self.environment or self.controlled or self.lit)

    @property
    def own_probes(self) -> bool:
        """Whether a zone lights from a probe of its own: a capture, or an image-based light."""
        from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight  # noqa: PLC0415 kept with its use

        for placed in self.environment:
            setting = placed.setting(ENVIRONMENT)
            if bool(getattr(setting, 'capture', False)):
                return True
            if isinstance(getattr(setting, 'light', None), ImageBasedLight):
                return True
        return False

    # -- once a frame --------------------------------------------------------
    def place(self, paths: Sequence[Any], stamp: Optional[changewatch.Stamp] = None) -> bool:
        """Place the zones at the end of ``paths`` for this frame; whether they differ from the last frame's.

        ``stamp`` counts the signals of the nodes on the paths: a frame with the same paths and the count of the last
        places none and asks no path for its matrix.
        """
        if stamp is not None:
            held = self._standing
            if (
                held is not None
                and held[1] == stamp.count
                and len(held[0]) == len(paths)
                and all(map(operator.is_, held[0], paths))
            ):
                return False
            # The settings are nodes of their own beside the paths, and which they are is a field of the zone.
            stamp.forget()
            for path in paths:
                stamp.watch_path(path)
                stamp.watch(getattr(path[-1], 'settings', None) or ())
            self._standing = (tuple(paths), stamp.count)
        found = [(path[-1], path.transformMatrix()) for path in paths if not getattr(path, 'broken', False)]
        placed = zonenodes.placed_zones(found, self._placements)
        if len(placed) == len(self.zones) and all(one is other for one, other in zip(placed, self.zones, strict=True)):
            return False
        seen: dict[Any, int] = {}
        for node, _matrix in found:
            seen[node] = seen.get(node, 0) + 1
        for key in [key for key in self._placements if key[1] >= seen.get(key[0], 0)]:
            del self._placements[key]
        self.zones = placed
        self.environment = [zone for zone in placed if zone.setting(ENVIRONMENT) is not None]
        self.lit = [zone for zone in placed if zone.setting(LIGHTS) is not None]
        self.controlled = zonelayers.controlled_lights(placed)
        self._environment_table = zonelayers.ZoneTable(self.environment)
        self._light_table = zonelayers.ZoneTable(self.lit)
        self._all_table = zonelayers.ZoneTable(placed)
        self._slack_table = zonelayers.ZoneTable([zone for zone in placed if zone.setting(ENVIRONMENT) is not None
                                                  or zone.setting(LIGHTS) is not None])
        self._weights = None
        self._answers.clear()
        self.epoch += 1
        return True

    def view(self, model_view: Any, lights: Sequence[Any]) -> None:
        """Begin a view: the camera it looks from (worked out when it is asked for), and the light node bound to each
        slot.
        """
        self._model_view = model_view
        self._camera_known = False
        if not self.zones:
            return
        if len(self._answers) > self.KEPT_LIMIT:
            self._answers.clear()
        bound = tuple(lights)
        if len(bound) != len(self._slots) or any(
            one is not other for one, other in zip(bound, self._slots, strict=True)
        ):
            self._slots = bound
            self.slot_version += 1

    # -- once a draw ---------------------------------------------------------
    def answer(self, path: Any, world: Any, bounds: Any, probe_layer: Callable[[PlacedZone], float]) -> _Answer:
        """What the zones give the object at the end of ``path``, placed by ``world``: its environment layers and its
        light mask.
        """
        held = self._answers.get(id(path))
        if held is None or held.path is not path or not self._current(held, world, bounds):
            held = self._classify([(path, world, bounds)])[0]
        if held.slots != self.slot_version:
            held.slots = self.slot_version
            held.mask = zonelayers.light_mask(held.lights, self._slots,
                                              self.controlled) if self.controlled or self.lit else 0
        if held.reach is not None and held.reach.limited and held.cell != self._cell:
            held.cell = self._cell
            held.reach = zonelayers.chosen(held.kept, self._camera, self._warn, self._environment_table, None)
            held.pack = None
        if held.reach is not None and (held.pack is None or held.version != self.probe_version):
            layers = zonelayers.probe_layers(held.reach, probe_layer)
            if held.pack is None or layers != held.layers:
                held.layers = layers
                held.pack = zonelayers.pack_reach(held.reach, layers)
            held.version = self.probe_version
        return held

    def _current(self, held: _Answer, world: Any, bounds: Any) -> bool:
        """Whether ``held`` still answers for the object placed by ``world``: nothing it was made from has changed, or
        the object has moved less than its slack.

        The slack is the distance the object's bounding sphere had to the nearest edge of a zone's reach when it was
        classified, so an object that has moved less than that, turned any way and not scaled up, is where it was as far
        as every zone can tell.  Other bounds are another answer, since a node's bounds are a new object whenever they
        change.
        """
        if held.epoch != self.epoch or held.bounds is not bounds:
            return False
        if held.world is world:
            return True
        centre = held.centre
        if centre is None or held.slack <= 0.0:
            return False
        row = np.asarray(world)[3]
        dx, dy, dz = float(row[0]) - centre[0], float(row[1]) - centre[1], float(row[2]) - centre[2]
        if dx * dx + dy * dy + dz * dz > held.slack * held.slack:
            return False
        if zonelayers.largest_scale(world) > held.scale * (1.0 + 1e-9):
            return False
        held.world = world
        return True

    def refresh(self, items: Sequence[tuple[Any, Any, Any]]) -> None:
        """Classify, together, the objects among ``(path, world, bounds)`` whose answers are stale.

        A still object keeps its answer and so does one that has moved less than its slack; what is left is the objects
        that moved near a zone's edge, and they are measured and classified against every zone in one call
        (:meth:`~OpenGLContext.passes.zonelayers.ZoneTable.classify_many`) in place of a call to the zones for each.
         Called once for the frame's shapes, before each draw asks for its answer.
        """
        if not self.active:
            return
        answers = self._answers
        stale = []
        for path, world, bounds in items:
            held = answers.get(id(path))
            if (
                held is not None
                and held.path is path
                and held.world is world
                and held.bounds is bounds
                and held.epoch == self.epoch
            ):
                continue
            if held is None or held.path is not path or not self._current(held, world, bounds):
                stale.append((path, world, bounds))
        if stale:
            self._classify(stale)

    def _classify(self, items: Sequence[tuple[Any, Any, Any]]) -> list[_Answer]:
        """Classify ``(path, world, bounds)`` items against the zones all at once; the answers in the order of
        ``items``.
        """
        lows, highs, scales, radii, centres = zonelayers.measure_objects(
            [(world, bounds) for _path, world, bounds in items]
        )
        table = self._environment_table
        reached = table.classify_many(lows, highs) if table is not None and self.environment else [[] for _ in items]
        lit = bool(self.controlled or self.lit)
        lighting = (
            self._light_table.classify_many(lows, highs)
            if lit and self._light_table is not None
            else [[] for _ in items]
        )
        bounded = ~np.isnan(radii)
        slack = np.zeros(len(items))
        if bounded.any() and self._slack_table is not None:
            slack[bounded] = self._slack_table.sphere_slack(centres[bounded], radii[bounded])
        if len(self._answers) + len(items) >= self.KEPT_LIMIT:
            self._answers.clear()
        found = []
        for index, ((path, world, bounds), reaching) in enumerate(zip(items, reached, strict=True)):
            held = _Answer(path, world, bounds, self.epoch, self._cell)
            held.kept = zonelayers.stacked(reaching)
            held.reach = zonelayers.chosen(held.kept, self._camera, self._warn, table, None)
            if lit:
                held.lights = zonelayers.light_decision(lighting[index])
            if bounded[index]:
                x, y, z = centres[index].tolist()
                held.centre, held.scale, held.slack = (x, y, z), float(scales[index]), float(slack[index])
            self._answers[id(path)] = held  # noqa: OGC131 the answer holds the path, so its id is not reused while it is kept
            found.append(held)
        return found

    def _warn(self, message: str) -> None:
        if not self._warned:
            self._warned = True
            log.info('zones: %s; objects this large are given the zones nearest the camera, chosen again as it moves',
                     message)

    # -- the camera ----------------------------------------------------------
    def weights_at(self, point: Any) -> dict[PlacedZone, float]:
        """Every zone's weight at ``point``, kept for as long as the zones and the point are the same."""
        table = self._all_table
        if table is None:
            return {}
        where = tuple(float(value) for value in np.asarray(point, dtype='d')[:3])
        kept = self._weights
        if kept is not None and kept[0] is table and kept[1] == where:
            return kept[2]
        weights = zonelayers.point_weights(table, where)
        self._weights = (table, where, weights)
        return weights

    def hidden_at(self, point: Optional[Any]) -> frozenset[Any]:
        """The nodes the zones hide from a camera at ``point``."""
        if point is None or not self.zones:
            return frozenset()
        where = tuple(float(value) for value in np.asarray(point, dtype='d')[:3])
        kept = self._hidden
        if kept is not None and kept[0] == self.epoch and kept[1] == where:
            return kept[2]
        hidden = zonelayers.hidden_nodes(self.zones, lambda: self.weights_at(point))
        self._hidden = (self.epoch, where, hidden)
        return hidden

    def mirrors_zoned(self) -> bool:
        """Whether any zone has a say over which mirrors draw a reflection."""
        return any(zone.setting(MIRRORS) is not None for zone in self.zones)

    def mirror_allowed(self, record: Any, eye: Any) -> bool:
        """Whether the mirror ``record`` (a draw record, its path at index 4) draws its reflection for a camera at
        ``eye``.

        A mirror a ``ZoneMirrors`` names draws its reflection only for a camera inside a zone naming it.  Any other
        mirror draws its reflection except for a camera wholly inside a zone that switches mirrors off.
        """
        on_path = set(record[4])
        candidates = []
        names: dict[Any, list[Any]] = {}
        controlled = False
        weights = self.weights_at(eye)
        for zone in self.zones:
            setting = zone.setting(MIRRORS)
            if setting is None:
                continue
            candidate = zone.candidate(MIRRORS, weights[zone])
            candidates.append(candidate)
            if candidate[1] is not None and any(node in on_path for node in getattr(setting, 'nodes', None) or ()):
                controlled = True
                names[candidate[0]] = ['mirror']
        stack = zonemath.layers(candidates)
        if controlled:
            return zonemath.named_shares(stack, names).get('mirror', 0.0) > 0.0
        return sum(layer.share for layer in stack if layer.block is None) < 1.0

    def camera_point(self) -> Optional[np.ndarray]:
        """The camera of the view begun last, in the world; None where there is no view, or its matrix has no inverse.
        """
        if not self._camera_known:
            self._camera_known = True
            try:
                self._camera_at = np.linalg.inv(np.asarray(self._model_view, dtype='d'))[3, :3]
            except (np.linalg.LinAlgError, TypeError, ValueError):
                self._camera_at = None
            cell = self.CAMERA_CELL
            self._cell_at = () if self._camera_at is None else tuple(int(np.floor(value / cell))
                                                                     for value in self._camera_at)
        return self._camera_at

    @property
    def _camera(self) -> Optional[np.ndarray]:
        return self.camera_point()

    @property
    def _cell(self) -> tuple[int, ...]:
        self.camera_point()
        return self._cell_at


def capacity_for(layers: int) -> int:
    """How many cubes a probe's arrays are made to hold for ``layers`` of them in use: the next power of two, so growing
    is rare.
    """
    return 1 << max(0, int(layers) - 1).bit_length()


class ProbeLayers:
    """Which layer of the probe each zone's environment is in, and what each layer was filled from.

    The schedule is the GL pass's own (:class:`~OpenGLContext.passes.zoneprobes.CaptureSchedule`): a capturing zone is
    asked for the first time something it lights is drawn, captured twice, and once more when the camera is first inside
    it.  A layer is filled from a cube a capture was drawn into, or from an image-based light a zone names; the source
    is kept so that a probe made again, or larger, is filled again.
    """

    def __init__(self) -> None:
        from OpenGLContext.passes.zoneprobes import CaptureSchedule  # noqa: PLC0415 the GL pass's module imports GL

        self.schedule = CaptureSchedule()
        #: Layer to ``('capture', cube target)`` or ``('light', light)``.
        self.sources: dict[int, tuple[str, Any]] = {}
        #: The version each image-based light was last uploaded at, and the lights waiting to be uploaded.
        self.uploaded: dict[Any, int] = {}
        self.waiting: dict[Any, Any] = {}
        #: The version each image-based light had when its upload failed, which is not tried again at that version.
        self.refused: dict[Any, int] = {}

    def due(self, light: Any) -> bool:
        """Whether ``light`` is to be uploaded: it was given its layer now, or was edited since it was uploaded or
        refused.
        """
        if self.schedule.reserve(light):
            return True
        if light in self.refused:
            return bool(self.refused[light] != light.version)
        return bool(self.schedule.layer(light) is not None and self.uploaded.get(light) != light.version)

    def keys_of(self, placed: Sequence[PlacedZone]) -> set[Any]:
        """What a layer may be held for: each zone, and each image-based light a zone names."""
        from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight  # noqa: PLC0415 kept with its use

        keys: set[Any] = set()
        for zone in placed:
            keys.add(zone.zone)
            light = getattr(zone.setting(ENVIRONMENT), 'light', None)
            if isinstance(light, ImageBasedLight):
                keys.add(light)
        return keys

    def keep(self, placed: Sequence[PlacedZone]) -> None:
        """Let go of the layers of zones and lights that are gone."""
        self.schedule.keep(self.keys_of(placed))
        held = {self.schedule.layer_of(key) for key in self.keys_of(placed)}
        for layer in [layer for layer in self.sources if layer not in held]:
            del self.sources[layer]
        for key in [key for key in self.waiting if self.schedule.layer_of(key) is None]:
            del self.waiting[key]
