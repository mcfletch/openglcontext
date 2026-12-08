"""A population of animated figures: people standing, talking, sitting and walking along routes, each at its own point in its own clip.

:class:`~OpenGLContext.character.crowd.Crowd` poses figures and :class:`~OpenGLContext.character.routes.Walkers` moves them along lines;
a population is what a scene holds to have both done for a hundred figures at a cost that grows with what the camera can tell apart,
not with the number of figures:

* every figure's state is a row of NumPy columns: its clock, its place, its heading, its rate;
* a frame advances the clocks and the walkers in a few array operations, however many figures there are;
* :class:`~OpenGLContext.character.animationlod.AnimationLOD` and
  :class:`~OpenGLContext.character.animationlod.PoseSchedule` choose from those columns the figures that are due for a pose, and only
  those figures are visited by Python: their tracks get a time and a weight, their node a place, and their crowd poses them in one
  pass (on a GPU device, in one dispatch for the crowd's due figures);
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
from OpenGLContext.character.crowd import Crowd, Member
from OpenGLContext.character.gpuskeleton import skeleton_batch
from OpenGLContext.character.routes import Route, Walkers
from OpenGLContext.character.wander import Gait

__all__ = ['Population']

#: What a figure is.
IDLE, WALKER, RIDER = 0, 1, 2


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
    """What a rider's pose is made of besides its base clip: the pedal track, the metres of a turn of the pedals, and the wheels."""

    __slots__ = ('pedalling', 'period', 'metres', 'wheels', 'radius')

    def __init__(self, pedalling: Any, period: float, metres: float, wheels: list[Any], radius: float) -> None:
        self.pedalling, self.period, self.metres, self.wheels, self.radius = pedalling, period, metres, wheels, radius


class Population:
    """Figures that each do something, posed as a crowd and chosen for a pose by distance and view.

    ``lod`` is the :class:`~OpenGLContext.character.animationlod.AnimationLOD` that gives each figure a pose rate (poses a second, 0 every
    frame, :data:`~OpenGLContext.character.animationlod.FROZEN` none) and ``schedule`` the
    :class:`~OpenGLContext.character.animationlod.PoseSchedule` that says which are due; a population given neither poses every figure in
    every frame.  ``routes`` are the :class:`~OpenGLContext.character.routes.Route` lines the walkers walk, and ``ground`` is a function
    of two arrays ``(x, z)`` that answers the height of the ground there, for walkers; without it figures stand at ``elevation``.
    ``facing`` is the radians between a heading measured from +Z and the rotation of a figure's node: ``math.pi`` for a node whose
    figure faces -Z at rest.  The joint matrices a mesh's bounds are worked out from are refreshed on the processor when a figure is first
    posed and then every ``bounds_interval`` seconds it is posed in; a pose on the device does not need them.
    """

    def __init__(self, *, lod: Optional[AnimationLOD] = None, schedule: Optional[PoseSchedule] = None,
                 routes: Sequence[Route] = (), ground: Optional[Callable[[np.ndarray, np.ndarray], np.ndarray]] = None,
                 elevation: Optional[float] = None, facing: float = math.pi, bounds_interval: float = 4.0, walker_options: Optional[Mapping[str, Any]] = None) -> None:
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
        self._pedalled: dict[int, float] = {}
        self._carried: list[int] = []
        self._forced = True
        self._written = np.zeros((0, 4))
        self.bounds_interval = float(bounds_interval)
        self._refreshed = np.zeros(0)

    def __len__(self) -> int:
        return len(self.nodes)

    # -- membership --------------------------------------------------------
    def _admit(self, model: Any, node: Any, kind: int, place: tuple[float, float], height: float, heading: float, track: Any,
               gait: Optional[Gait], offset: float, rate: float, duration: float, stride: float) -> int:
        mixer = model.mixer
        mixer.pose_write = 'exposed'
        key = build_key(mixer)
        crowd = self.crowds.get(key)
        if crowd is None:
            crowd = self.crowds[key] = Crowd()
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
        """Put a figure on ``route`` walking at ``pace`` metres a second, its feet the clip ``walk`` carries at ``stride`` metres a second; its row.

        With ``near``, an x and z, the figure starts at the point of the route nearest it, going the way ``heading`` faces; otherwise at ``station`` going ``direction``.  Standing, it plays ``idle`` from ``offset`` seconds at
        ``rate`` times its speed.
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
        pedalling = mixer.layer('pedal', mask=model.mask(*legs), additive=True).play(pedal, reference=0.0)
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
        self._riders[row] = _Rider(pedalling, float(period), float(metres_a_turn), list(wheels), float(wheel_radius))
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
        """Give each figure of ``rows`` its time, weights and place, and have its crowd pose it."""
        clock = self.clock
        times = ((self.offset[rows] + clock * self.rate[rows]) % self.duration[rows]).tolist()
        walkers = self.walkers
        moved = self._moved(rows)
        by_crowd: dict[int, list[int]] = {}
        for at, row in enumerate(rows.tolist()):
            gait = self._gaits[row]
            if gait is None:
                self._tracks[row].time = times[at]
                rider = self._riders.get(row)
                if rider is not None:
                    self._ride(rider, row)
            else:
                gait.idle.tracks[0].time = times[at]
                gait.walk.weight = float(walkers.moving[self._walker_of[row]])
                walking = gait.walk.tracks[0]
                walking.time = float(self.walk_clock[row] % walking.duration)
            by_crowd.setdefault(id(self._crowd_of[row]), []).append(row)
        for row, x, height, z, angle in moved:
            node = self.nodes[row]
            node.translation = (x, height, z)
            node.rotation = (0.0, 1.0, 0.0, angle)
        with skeleton_batch(mode):
            for crowd in self.crowds.values():
                chosen = by_crowd.get(id(crowd))
                if not chosen:
                    continue
                refresh = bool((clock - self._refreshed[chosen] >= self.bounds_interval).any())
                crowd.update(0.0, mode=mode, members=[self.members[row] for row in chosen], bounds=refresh)
                if refresh:
                    self._refreshed[chosen] = clock

    def _ride(self, rider: _Rider, row: int) -> None:
        """Turn a rider's pedals and wheels to the distance its vehicle has gone, and still the pedals where it has not moved."""
        travelled = float(self.travel[row])
        rider.pedalling.time = (travelled / rider.metres * rider.period) % rider.period
        stopped = travelled == self._pedalled.get(row)
        self._pedalled[row] = travelled
        layer = self.models[row].mixer.layer('pedal')
        layer.weight = 0.0 if stopped else 1.0
        if rider.wheels:
            roll = (-travelled / rider.radius) % (2.0 * math.pi)
            for wheel in rider.wheels:
                wheel.rotation = (1.0, 0.0, 0.0, roll)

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
