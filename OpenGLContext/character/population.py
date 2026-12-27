"""A population of animated figures: people standing, talking, sitting and walking along routes, each at its own point in its own clip.

:class:`~OpenGLContext.character.crowd.Crowd` poses figures and :class:`~OpenGLContext.character.routes.Walkers` moves them along lines;
a population is what a scene holds to have both done for a hundred figures at a cost that grows with what the camera can tell apart,
not with the number of figures:

* every figure's state is a row of NumPy columns: its clock, its place, its heading, its rate;
* a frame advances the clocks and the walkers in a few array operations, however many figures there are;
* :class:`~OpenGLContext.character.animationlod.AnimationLOD` and
  :class:`~OpenGLContext.character.animationlod.PoseSchedule` choose from those columns the figures that are due for a pose, and only
  those figures are visited by Python: their tracks get a time and a weight, their node a place, and their crowd poses them in one
  pass.  On a WebGPU or Vulkan device the crowds on one rig layout are posed together, from one set of tables in one set of
  dispatches (:class:`~OpenGLContext.character.crowd.JoinedCrowds`);
* a figure that is far away or out of the camera's view keeps the pose it has, and the pass that draws it finds no change.

A figure's clock is a function of the population's clock, ``offset + rate * clock``, so a figure that was frozen is at the right
point of its clip when it is posed again.  A walker's clock advances with its distance: the walk clip plays at ``pace / stride`` where
``stride`` is the speed the clip carries a body at (:func:`~OpenGLContext.character.gaitmeasure.measure_stride`), and the figure is
moved at ``pace`` times the weight the walk is played at, so its feet stay on the ground
(:class:`~OpenGLContext.character.routes.Walkers`).

A figure that is not a walker stands or sits where it was put, playing a clip (``add_idle``), with further layers over the whole clip
or part of the body where it does something more, such as holding a hand to the ear.
"""
from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.character.animationlod import FROZEN, AnimationLOD, PoseSchedule, ViewCone
from OpenGLContext.character.crowd import Crowd, JoinedCrowds, Member
from OpenGLContext.character.gpuskeleton import skeleton_batch
from OpenGLContext.character.routes import Route, Walkers
from OpenGLContext.character.wander import Gait

__all__ = ['Population']

#: What a figure is.
IDLE, WALKER, RIDER = 0, 1, 2
#: Where the time of a row of the blend tables comes from: the figure's clock, the clock of its walk, or the time the row was made with.
CLOCK, WALK, HELD = 0, 1, 2


def build_key(mixer: Any) -> bytes:
    """A key that is the same for figures of one build: the same joints at rest and the same inverse bind matrices on every skin.

    A crowd poses its figures from the first one's rest pose and bind matrices, so figures that differ in either (bodies of
    other proportions) are posed by crowds of their own.
    """
    rig = mixer.rig
    digest = hashlib.blake2b(digest_size=16)
    for part in (np.asarray(rig.indices), rig.rest_translation, rig.rest_rotation, rig.rest_scale):
        digest.update(np.ascontiguousarray(part).tobytes())
    for _skin, slots, bind, _mesh in mixer._skin_plans:
        digest.update(np.ascontiguousarray(slots).tobytes())
        digest.update(np.ascontiguousarray(bind).tobytes())
    return digest.digest()


class _Rider:
    """What a rider's pose is made of besides its base clip: the pedal layer and its track, the metres of a turn of the pedals, and the
    wheels; with the distance the vehicle had gone when the rider was last posed, and whether it had moved since the pose before."""

    __slots__ = ('layer', 'pedalling', 'period', 'metres', 'wheels', 'radius', 'travelled', 'moving')

    def __init__(self, layer: Any, pedalling: Any, period: float, metres: float, wheels: list[Any], radius: float) -> None:
        self.layer, self.pedalling, self.period, self.metres, self.wheels, self.radius = layer, pedalling, period, metres, wheels, radius
        self.travelled: Optional[float] = None
        self.moving = True

    def phase(self) -> float:
        """The time of the pedal clip for the distance gone: one turn of the pedals is ``metres`` of travel."""
        return ((self.travelled or 0.0) / self.metres * self.period) % self.period

    def ride(self, travelled: float) -> None:
        """Take the vehicle to ``travelled`` metres: the wheels roll to it, and a vehicle that has not moved has its pedals stilled."""
        self.moving = travelled != self.travelled
        self.travelled = travelled
        if self.wheels:
            roll = (-travelled / self.radius) % (2.0 * math.pi)
            for wheel in self.wheels:
                wheel.rotation = (1.0, 0.0, 0.0, roll)


def _place(found: Sequence[Any], wanted: Any) -> int:
    """Where ``wanted`` itself is in ``found``."""
    return next(index for index, each in enumerate(found) if each is wanted)


class _Played:
    """Figures of a population posed from one set of tables, kept from frame to frame.

    ``joined`` is their :class:`~OpenGLContext.character.crowd.JoinedCrowds` and ``rows`` the population's row of each of its figures.  Each
    track's row of the tables takes its time from the figure's clock, the clock of its walk or the time it was made with (``track_kind``), and
    a walker's walk layer its weight from how fast the walker moves (``moving_layers``).  A rider's pedal track and layer take theirs from
    the distance its vehicle has gone (``pedals``).
    """

    __slots__ = ('joined', 'rows', 'track_row', 'track_kind', 'track_duration', 'clock_tracks', 'walk_tracks', 'moving_layers',
                 'moving_walkers', 'pedals')

    def __init__(self, joined: JoinedCrowds, rows: np.ndarray) -> None:
        self.joined = joined
        self.rows = rows
        tables = joined.tables
        figure_of_layer = np.repeat(np.arange(len(rows)), tables.spans[:, 1])
        layer_of_track = np.repeat(np.arange(len(tables.layers)), np.abs(tables.layers[:, 1]).astype(np.intp))
        self.track_row = rows[figure_of_layer[layer_of_track]] if len(layer_of_track) else np.zeros(0, dtype=np.intp)
        self.track_kind = np.full(len(tables.tracks), HELD, dtype=np.int8)
        self.track_duration = np.array([max(float(track.duration), 1e-6) for track in tables.track_of])
        self.clock_tracks = self.walk_tracks = np.zeros(0, dtype=np.intp)
        #: The rows of the tables' layers that are a walker's walk, and the walker of each.
        self.moving_layers = self.moving_walkers = np.zeros(0, dtype=np.intp)
        #: ``(row of the tables' tracks, row of its layers, rider)`` of each rider's pedals.
        self.pedals: list[tuple[int, int, _Rider]] = []


class Population:
    """Figures that each do something, posed as a crowd and chosen for a pose by distance and view.

    ``lod`` is the :class:`~OpenGLContext.character.animationlod.AnimationLOD` that gives each figure a pose rate (poses a second, 0 every
    frame, :data:`~OpenGLContext.character.animationlod.FROZEN` none) and ``schedule`` the
    :class:`~OpenGLContext.character.animationlod.PoseSchedule` that says which are due; a population given neither poses every figure in
    every frame.  ``routes`` are the :class:`~OpenGLContext.character.routes.Route` lines the walkers walk, and ``ground`` is a function
    of two arrays ``(x, z)`` that answers the height of the ground there, for walkers; without it figures stand at ``elevation``.
    ``facing`` is the radians between a heading measured from +Z and the rotation of a figure's node: ``math.pi`` for a node whose
    figure faces -Z at rest.  The joint matrices a mesh's bounds are worked out from are refreshed on the processor when a figure is first
    posed and then every ``bounds_interval`` seconds it is posed in; a pose on the device does not need them.  At most ``bounds_budget``
    figures a frame have theirs refreshed, those that have waited longest first, so that figures that joined together do not all
    come due in one frame.
    """

    def __init__(self, *, lod: Optional[AnimationLOD] = None, schedule: Optional[PoseSchedule] = None,
                 routes: Sequence[Route] = (), ground: Optional[Callable[[np.ndarray, np.ndarray], np.ndarray]] = None,
                 elevation: Optional[float] = None, facing: float = math.pi, bounds_interval: float = 4.0, bounds_budget: int = 2,
                 walker_options: Optional[Mapping[str, Any]] = None) -> None:
        self.lod = lod
        self.schedule = schedule if schedule is not None else PoseSchedule()
        self.walkers = Walkers(routes, **dict(walker_options or {}))
        self.ground = ground
        self.elevation = elevation
        self.facing = float(facing)
        #: The crowds that pose the figures, one for each build of skeleton among them.
        self.crowds: dict[bytes, Crowd] = {}
        #: Seconds of the population's own clock.
        self.clock = 0.0
        #: How many figures the last :meth:`update` posed, and how many walkers it moved.
        self.posed = 0
        self.nodes: list[Any] = []
        self.models: list[Any] = []
        self.members: list[Member] = []
        self._crowd_of: list[Crowd] = []
        self._tracks: list[Any] = []
        self._gaits: list[Optional[Gait]] = []
        self._walker_of: list[int] = []
        self._figure_of: list[int] = []
        self.kind = np.zeros(0, dtype=np.int8)
        self.places = np.zeros((0, 2))
        self.heights = np.zeros(0)
        self.headings = np.zeros(0)
        self.offset = np.zeros(0)
        self.rate = np.zeros(0)
        self.duration = np.ones(0)
        self.stride = np.ones(0)
        self.walk_clock = np.zeros(0)
        #: Metres each figure has travelled, which a rider's pedals and wheels turn by.
        self.travel = np.zeros(0)
        self._driven = np.zeros(0, dtype=bool)
        self._fixed = np.zeros(0, dtype=bool)
        self._riders: dict[int, _Rider] = {}
        self._carried: list[int] = []
        self._forced = True
        self._written = np.zeros((0, 4))
        self.bounds_interval = float(bounds_interval)
        self.bounds_budget = max(1, int(bounds_budget))
        self._refreshed = np.zeros(0)
        #: Each figure's crowd, as its place in :attr:`crowds`; the tables it is posed from, as their place in :attr:`_played`, and its
        #: place in them (both -1 for a figure posed from its mixer).
        self._crowd_number = np.zeros(0, dtype=np.intp)
        self._set = np.zeros(0, dtype=np.intp)
        self._position = np.zeros(0, dtype=np.intp)
        #: The tables the figures are posed from (:class:`_Played`); made again when a figure joins.
        self._played: list[_Played] = []
        self._played_stale = True

    def __len__(self) -> int:
        return len(self.nodes)

    def is_driven(self, row: int) -> bool:
        """Whether the figure at ``row`` is moved along a route by :attr:`walkers`."""
        return bool(self._driven[row])

    def driven_rows(self) -> np.ndarray:
        """The rows of the figures moved along a route, ascending, as an int array."""
        return np.flatnonzero(self._driven)

    def walker_of(self, row: int) -> int:
        """The index in :attr:`walkers` of the figure at ``row``; -1 for a figure not moved along a route."""
        return self._walker_of[row]

    def is_carried(self, row: int) -> bool:
        """Whether the figure at ``row`` is a rider with no route, moved by whatever carries it."""
        return row in self._carried

    def track(self, row: int) -> Any:
        """The base-layer :class:`~OpenGLContext.character.mixer.Track` the figure at ``row`` plays its clip on."""
        return self._tracks[row]

    # -- membership --------------------------------------------------------
    def _admit(self, model: Any, node: Any, kind: int, place: tuple[float, float], height: float, heading: float, track: Any,
               gait: Optional[Gait], offset: float, rate: float, duration: float, stride: float) -> int:
        mixer = model.mixer
        mixer.pose_write = 'exposed'
        key = build_key(mixer)
        crowd = self.crowds.get(key)
        if crowd is None:
            crowd = self.crowds[key] = Crowd()
        number = list(self.crowds).index(key)
        member = crowd.add(model)
        row = len(self.nodes)
        self.nodes.append(node)
        self.models.append(model)
        self.members.append(member)
        self._crowd_of.append(crowd)
        self._tracks.append(track)
        self._gaits.append(gait)
        self._walker_of.append(-1)
        self.kind = np.append(self.kind, np.int8(kind))
        self.places = np.vstack([self.places, [place]])
        self.heights = np.append(self.heights, height)
        self.headings = np.append(self.headings, heading)
        self.offset = np.append(self.offset, offset)
        self.rate = np.append(self.rate, rate)
        self.duration = np.append(self.duration, max(duration, 1e-6))
        self.stride = np.append(self.stride, stride)
        self.walk_clock = np.append(self.walk_clock, offset)
        self.travel = np.append(self.travel, 0.0)
        self._driven = np.append(self._driven, False)
        self._fixed = np.append(self._fixed, False)
        self._written = np.vstack([self._written, np.full((1, 4), np.nan)])
        self._refreshed = np.append(self._refreshed, -np.inf)
        self._crowd_number = np.append(self._crowd_number, number)
        self._set = np.append(self._set, -1)
        self._position = np.append(self._position, -1)
        self._played_stale = True
        self.schedule.grow(1)
        self._forced = True
        return row

    def _height_at(self, place: Sequence[float], node: Any) -> float:
        """The height a walker at ``place`` stands at: the ground's, else the population's elevation, else where its node stood."""
        if self.ground is not None:
            return float(self.ground(np.array([place[0]]), np.array([place[1]]))[0])
        return float(node.translation[1]) if self.elevation is None else float(self.elevation)

    def add_idle(self, model: Any, node: Any, clip: str, *, offset: float = 0.0, rate: float = 1.0,
                 overlays: Optional[Mapping[str, tuple[str, Sequence[str]]]] = None) -> int:
        """Stand a figure where its ``node`` is, playing ``clip`` from ``offset`` seconds at ``rate`` times its speed; its row.

        ``overlays`` is ``{layer name: (clip name, bones)}``: each plays its clip over the bones named (and everything below them)
        at full weight, such as a hand held to the ear over an idle.
        """
        mixer = model.mixer
        mixer.layer('base').tracks.clear()
        track = mixer.layer('base').play(clip)
        for name, (overlay, bones) in (overlays or {}).items():
            mixer.layer(name, mask=model.mask(*bones)).play(overlay)
        translation = node.translation
        heading = float(node.rotation[1]) * float(node.rotation[3]) - self.facing
        return self._admit(model, node, IDLE, (float(translation[0]), float(translation[2])), float(translation[1]), heading, track, None,
                           float(offset), float(rate), float(track.duration), 1.0)

    def add_walker(self, model: Any, node: Any, route: int, *, walk: str, idle: str, stride: float, pace: float = 1.3,
                   lane: Optional[float] = 0.0, offset: float = 0.0, rate: float = 1.0, near: Optional[Sequence[float]] = None,
                   heading: Optional[float] = None, station: float = 0.0, direction: int = 1) -> int:
        """Put a figure on ``route``, walking at ``pace`` metres a second; its row.

        ``walk`` names the clip it walks with and ``stride`` is the speed, in metres a second, at which that clip carries a body.

        With ``near``, an x and z, the figure starts at the point of the route nearest it, going the way ``heading`` faces; otherwise at
        ``station`` going ``direction``.  It keeps ``lane`` metres to the right of its way.  ``lane=None`` keeps the side of the route
        ``near`` is on, and is the middle of the route without ``near``.

        Standing, it plays ``idle`` from ``offset`` seconds at ``rate`` times its speed.
        """
        if stride <= 0.0:
            raise ValueError('a walker\'s stride is the speed its clip carries a body at, above zero; got %r' % (stride,))
        model.mixer.layer('base').tracks.clear()
        gait = Gait(model, walk=walk, idle=idle, walk_stride=stride)
        if near is not None:
            walker = self.walkers.add_near(route, near, heading, pace=pace, lane=lane)
        else:
            walker = self.walkers.add(route, station, direction, lane=0.0 if lane is None else lane, pace=pace)
        self.walkers.step(0.0)
        place = (float(self.walkers.position[walker, 0]), float(self.walkers.position[walker, 1]))
        row = self._admit(model, node, WALKER, place, self._height_at(place, node), float(self.walkers.heading[walker]), gait.idle.tracks[0], gait, float(offset), float(rate),
                          float(gait.idle.tracks[0].duration), float(stride))
        self._walker_of[row] = walker
        self._figure_of.append(row)
        self._driven[row] = True
        return row

    def add_rider(self, model: Any, node: Any, *, base: str, pedal: str, legs: Sequence[str], wheels: Sequence[Any] = (), wheel_radius: float = 0.34,
                  period: float = 1.0, metres_a_turn: float = 4.2, offset: float = 0.0, rate: float = 1.0, route: Optional[int] = None,
                  near: Optional[Sequence[float]] = None, heading: Optional[float] = None, pace: float = 4.5, lane: float = 0.0) -> int:
        """Seat a figure on a vehicle whose ``node`` it moves with: ``base`` plays on the whole body and the clip ``pedal`` (of ``period`` seconds) is added over ``legs``; its row.

        The pedals turn once for each ``metres_a_turn`` of travel and stop when the vehicle does, and each of ``wheels`` (nodes that turn about x)
        rolls ``wheel_radius`` metres of tyre to the metre.  With a ``route`` the vehicle rides it at ``pace`` metres a second, starting at the
        point nearest ``near`` and facing ``heading``, at the height its node has; without one something else moves the node and the speed is
        taken from where the node goes.
        """
        mixer = model.mixer
        mixer.layer('base').tracks.clear()
        track = mixer.layer('base').play(base)
        layer = mixer.layer('pedal', mask=model.mask(*legs), additive=True)
        pedalling = layer.play(pedal, reference=0.0)
        translation = node.translation
        angle = float(node.rotation[1]) * float(node.rotation[3]) - self.facing
        place = (float(translation[0]), float(translation[2]))
        walker = -1
        if route is not None:
            walker = self.walkers.add_near(route, place if near is None else near, angle if heading is None else heading, pace=pace, lane=lane)
            self.walkers.step(0.0)
            place = (float(self.walkers.position[walker, 0]), float(self.walkers.position[walker, 1]))
            angle = float(self.walkers.heading[walker])
        row = self._admit(model, node, RIDER, place, float(translation[1]), angle, track, None, float(offset), float(rate), float(track.duration), 1.0)
        self._fixed[row] = True
        if walker >= 0:
            self._walker_of[row] = walker
            self._figure_of.append(row)
            self._driven[row] = True
        else:
            self._carried.append(row)
        self._riders[row] = _Rider(layer, pedalling, float(period), float(metres_a_turn), list(wheels), float(wheel_radius))
        return row

    # -- the frame ---------------------------------------------------------
    def update(self, dt: float, eye: Any = None, view: Optional[ViewCone] = None, mode: Any = None) -> int:
        """Advance the population by ``dt`` seconds and pose the figures that are due; how many were posed.

        ``eye`` is the camera's position and ``view`` its :class:`~OpenGLContext.character.animationlod.ViewCone`, which the level of
        detail reads; without an ``eye`` every figure is near.  ``mode`` is the context a crowd poses on the device of.
        """
        step = max(0.0, float(dt))
        self.clock += step
        count = len(self.nodes)
        self.posed = 0
        if not count:
            return 0
        self._move_walkers(step)
        distance = np.zeros(count)
        if self.lod is not None and eye is not None:
            rates = self.lod.rates(eye, self.places, view)
            distance = np.linalg.norm(self.places - np.array([eye[0], eye[2]]), axis=1)
        else:
            rates = np.zeros(count)
        due = self.schedule.due(self.clock, rates, distance)
        if self._forced:
            due[:] = True
            self._forced = False
        rows = np.flatnonzero(due)
        if not len(rows):
            return 0
        self._pose_rows(rows, mode)
        self.posed = len(rows)
        return self.posed

    def _move_walkers(self, dt: float) -> None:
        """Step every walker and rider, and copy where they are into the columns, in a few array operations."""
        for row in self._carried:
            here = self.nodes[row].translation
            at = np.array([here[0], here[2]])
            if dt > 0.0:
                self.travel[row] += float(np.hypot(*(at - self.places[row])))
            self.places[row] = at
        walkers = self.walkers
        if not len(walkers):
            return
        walkers.step(dt)
        figures = np.asarray(self._figure_of, dtype=np.intp)
        self.places[figures] = walkers.position
        self.headings[figures] = walkers.heading
        self.walk_clock[figures] += dt * walkers.pace / self.stride[figures]
        self.travel[figures] += walkers.speed * dt
        if self.ground is not None:
            free = ~self._fixed[figures]
            self.heights[figures[free]] = self.ground(walkers.position[free, 0], walkers.position[free, 1])

    def _pose_rows(self, rows: np.ndarray, mode: Any) -> None:
        """Place the figures of ``rows`` and pose them: from the tables that hold them (:meth:`_pose_tabled`), the times and weights written
        as columns, else from each figure's mixer, given its time, weights and place here, which is also how a figure's bounds are
        refreshed."""
        for row, x, height, z, angle in self._moved(rows):
            node = self.nodes[row]
            node.translation = (x, height, z)
            node.rotation = (0.0, 1.0, 0.0, angle)
        for row, rider in self._riders.items():
            if row in rows:
                rider.ride(float(self.travel[row]))
        played = self._tables(mode)
        refresh = self._refreshing(rows)
        sets = self._set[rows]
        mixed = refresh | (sets < 0)
        with skeleton_batch(mode):
            for number, held in enumerate(played):
                chosen = (sets == number) & ~refresh
                if chosen.any() and not self._pose_tabled(held, rows[chosen]):
                    mixed |= chosen
            if mixed.any():
                self._pose_mixed(rows[mixed], refresh[mixed], mode)

    def _refreshing(self, rows: np.ndarray) -> np.ndarray:
        """Which figures of ``rows`` have their bounds refreshed by this pose: those never posed, and of those whose bounds are older than
        :attr:`bounds_interval`, the :attr:`bounds_budget` that have waited longest."""
        age = self.clock - self._refreshed[rows]
        never: np.ndarray = np.isinf(age)
        stale = np.flatnonzero((age >= self.bounds_interval) & ~never)
        if len(stale) > self.bounds_budget:
            stale = stale[np.argsort(-age[stale], kind='stable')[:self.bounds_budget]]
        never[stale] = True
        return never

    def _pose_mixed(self, rows: np.ndarray, refresh: np.ndarray, mode: Any) -> None:
        """Pose the figures of ``rows`` from their mixers, a crowd at a time, with the bounds of those ``refresh`` marks made again."""
        numbers = self._crowd_number[rows]
        crowds = list(self.crowds.values())
        for number in np.unique(numbers).tolist():
            for bounds in (False, True):
                chosen = rows[(numbers == number) & (refresh == bounds)]
                if len(chosen):
                    self._write_mixers(chosen)
                    crowds[number].update(0.0, mode=mode, members=[self.members[row] for row in chosen.tolist()], bounds=bounds)
        self._refreshed[rows[refresh]] = self.clock

    def _write_mixers(self, rows: np.ndarray) -> None:
        """Give each figure of ``rows`` its time and weights on its mixer."""
        clock = self.clock
        times = ((self.offset[rows] + clock * self.rate[rows]) % self.duration[rows]).tolist()
        walkers = self.walkers
        for at, row in enumerate(rows.tolist()):
            gait = self._gaits[row]
            if gait is None:
                self._tracks[row].time = times[at]
                rider = self._riders.get(row)
                if rider is not None:
                    rider.pedalling.time = rider.phase()
                    rider.layer.weight = 1.0 if rider.moving else 0.0
            else:
                gait.idle.tracks[0].time = times[at]
                gait.walk.weight = float(walkers.moving[self._walker_of[row]])
                walking = gait.walk.tracks[0]
                walking.time = float(self.walk_clock[row] % walking.duration)

    def _tables(self, mode: Any) -> list[_Played]:
        """The tables the figures are posed from, made again where a figure joined or a crowd's palette ranges or meshes are not those they
        were made with.  Crowds the device can pose together share one set; a crowd it does not pose from tables has none."""
        if not self._played_stale and all(held.joined.current() for held in self._played):
            return self._played
        self._played_stale = False
        self._set[:] = -1
        self._position[:] = -1
        alike: dict[Any, list[tuple[Crowd, np.ndarray]]] = {}
        for number, crowd in enumerate(self.crowds.values()):
            rows = np.flatnonzero(self._crowd_number == number)
            key = crowd.tables_key(mode) if len(rows) else None
            if key is not None:
                self._write_mixers(rows)
                alike.setdefault(key, []).append((crowd, rows))
        self._played = []
        for parts in alike.values():
            held = self._played_of(parts, mode)
            # A crowd with a figure the tables do not describe leaves the others to be posed from theirs.
            for found in [held] if held is not None else [self._played_of([part], mode) for part in parts]:
                if found is not None:
                    self._set[found.rows] = len(self._played)
                    self._position[found.rows] = np.arange(len(found.rows))
                    self._played.append(found)
        return self._played

    def _played_of(self, parts: list[tuple[Crowd, np.ndarray]], mode: Any) -> Optional[_Played]:
        """The tables of ``parts``, each ``(crowd, the rows of its figures)``, or None where the device does not pose them from one set."""
        joined = JoinedCrowds.of([(crowd, [self.members[row] for row in rows.tolist()]) for crowd, rows in parts], mode)
        if joined is None:
            return None
        rows = np.concatenate([rows for _crowd, rows in parts])
        held = _Played(joined, rows)
        tables = joined.tables
        kinds = held.track_kind
        for index, (track, row) in enumerate(zip(tables.track_of, held.track_row.tolist(), strict=True)):
            gait = self._gaits[row]
            if track is self._tracks[row]:
                kinds[index] = CLOCK
            elif gait is not None and track is gait.walk.tracks[0]:
                kinds[index] = WALK
        held.clock_tracks = np.flatnonzero(kinds == CLOCK)
        held.walk_tracks = np.flatnonzero(kinds == WALK)
        figure_of_layer = np.repeat(np.arange(len(rows)), tables.spans[:, 1])
        layers: list[int] = []
        walkers: list[int] = []
        for index, (layer, figure) in enumerate(zip(tables.layer_of, figure_of_layer.tolist(), strict=True)):
            row = int(rows[figure])
            gait = self._gaits[row]
            if gait is not None and layer is gait.walk:
                layers.append(index)
                walkers.append(self._walker_of[row])
        held.moving_layers = np.array(layers, dtype=np.intp)
        held.moving_walkers = np.array(walkers, dtype=np.intp)
        for row in rows.tolist():
            rider = self._riders.get(row)
            if rider is not None:
                held.pedals.append((_place(tables.track_of, rider.pedalling), _place(tables.layer_of, rider.layer), rider))
        return held

    def _pose_tabled(self, held: _Played, rows: np.ndarray) -> bool:
        """Pose the figures ``rows`` from ``held``'s tables, their times and weights written as columns; False where the device does not."""
        joined = held.joined
        tracks, layers = joined.tables.tracks, joined.tables.layers
        clock_tracks, walk_tracks = held.clock_tracks, held.walk_tracks
        owners = held.track_row[clock_tracks]
        tracks[clock_tracks, 1] = (self.offset[owners] + self.clock * self.rate[owners]) % held.track_duration[clock_tracks]
        owners = held.track_row[walk_tracks]
        tracks[walk_tracks, 1] = self.walk_clock[owners] % held.track_duration[walk_tracks]
        if len(held.moving_layers):
            layers[held.moving_layers, 3] = self.walkers.moving[held.moving_walkers]
        for track, layer, rider in held.pedals:
            tracks[track, 1] = rider.phase()
            layers[layer, 3] = rider.moving
        position = self._position[rows]
        if not joined.pose(position):
            return False
        reading = joined.readers[position]
        if reading.any():
            # The joints something outside the rig reads are worked out on the processor, from the mixers.
            self._write_mixers(rows[reading])
            joined.write_read_joints(position[reading])
        return True

    def _moved(self, rows: np.ndarray) -> list[tuple[int, float, float, float, float]]:
        """``(row, x, y, z, angle)`` of the figures of ``rows`` whose node is not where the columns put it, which the nodes are then written to."""
        angle = self.headings + self.facing
        found = np.empty((len(self.nodes), 4))
        found[:, 0:2], found[:, 2], found[:, 3] = self.places, self.heights, angle
        rows = rows[self._driven[rows]]
        differs = np.any(found[rows] != self._written[rows], axis=1)
        chosen = rows[differs]
        self._written[chosen] = found[chosen]
        return [(int(row), x, y, z, a) for row, (x, z, y, a) in zip(chosen.tolist(), found[chosen].tolist(), strict=True)]

    def advance(self, seconds: float, step: float = 1.0 / 15.0, eye: Any = None, view: Optional[ViewCone] = None, mode: Any = None) -> int:
        """Run the population for ``seconds`` in steps of ``step`` and pose every figure at the end; how many were posed.

        For a still taken some seconds in, or a test: the walkers walk their walk, and the figures are posed once, where they are.
        """
        done = 0.0
        while done < seconds:
            part = min(step, seconds - done)
            self.clock += part
            self._move_walkers(part)
            done += part
        self._forced = True
        return self.update(0.0, eye, view, mode)

    def frozen(self, eye: Any, view: Optional[ViewCone] = None) -> int:
        """How many figures the level of detail would leave unposed from ``eye``."""
        if self.lod is None or not len(self.nodes):
            return 0
        return int(np.count_nonzero(self.lod.rates(eye, self.places, view) == FROZEN))
