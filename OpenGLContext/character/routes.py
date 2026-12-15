"""Figures that walk along lines on the ground: a pavement, a promenade, a quay.

Two parts, each usable on its own and neither holding a clip, a scenegraph node or GL:

:class:`Route`
    A line on the ground (x and z), open or closed, that can be sampled at a distance along it for a place and a heading, asked how
    far a point is from it, and given rounded corners.

:class:`Walkers`
    The state of every figure on a set of routes, as arrays with a figure axis: where it is along its route, which way it goes, which
    side of the way it keeps to, how fast it walks and what it is doing at the end of an open route.  One :meth:`Walkers.step` moves them
    all in a few NumPy operations.

**Ground speed is the foot speed.** A figure's clips carry its feet backwards under its body at ``pace`` metres a second when the walk
plays at the weight ``moving`` (1 for the whole walk); the body therefore travels at ``speed = pace * moving`` and ``speed`` is
what :meth:`Walkers.step` moves it by, at each step, including while it is speeding up and coming to a halt.  A figure that is
stopped by the one in front of it, or by the end of its route, has its weight lowered with its speed, so the feet and the ground
stay together.

**Heading is measured from +Z**, as :class:`~OpenGLContext.character.wander.Wander`'s is: a figure faces ``(sin(heading), cos(heading))``,
which is a ``Transform``'s ``rotation=(0, 1, 0, heading)`` for a model authored facing +Z.

At the end of an open route a figure stops, waits for a time drawn from ``pause``, turns on the spot at ``turn_rate`` and walks back.
A closed route goes round for ever, and a route whose ``ends`` is ``'wrap'`` (a street longer than the scene, whose ends nobody sees)
starts the figure again at its other end.  Figures on one route and going one way do not pass through one another: the one behind
walks at the speed the gap to the one ahead allows.  Figures going opposite ways keep to their own right-hand lanes.

Where the native core (``native/render_core``) is installed, :meth:`Walkers.step` runs there; ``OPENGLCONTEXT_NATIVE=off`` keeps it
in NumPy.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext import entropy, renderoptions

try:
    import opengl_render_core as _native
except ImportError:
    _native = None

__all__ = ['NATIVE', 'Route', 'TURNING', 'WAITING', 'WALKING', 'Walkers']

#: The native step of :class:`Walkers` (``native/render_core``, ``walkers.rs``), None where it is not installed or ``OPENGLCONTEXT_NATIVE`` is ``off``.
NATIVE: Any = None if renderoptions.env_text('OPENGLCONTEXT_NATIVE').strip().lower() == 'off' else getattr(_native, 'walkers_step', None)

#: Walking along the route.
WALKING = 0
#: Stopped at the end of an open route.
WAITING = 1
#: Turning on the spot to face back along the route.
TURNING = 2

#: The ends an open route may have.
ENDS = ('return', 'wrap')


class Route:
    """A line on the ground that figures walk along.

    ``points`` is ``(N, 2)`` of x and z, or ``(N, 3)`` of x, y and z (the height is dropped).  ``closed`` joins the last point to the
    first.  ``ends`` says what a figure does at the end of an open route: ``'return'`` waits, turns and walks back, ``'wrap'`` starts
    again at the other end.
    """

    def __init__(self, points: Any, closed: bool = False, ends: str = 'return', name: str = '') -> None:
        found = np.asarray(points, dtype='d')
        found = found.reshape(-1, found.shape[-1]) if found.ndim > 1 else found.reshape(-1, 2)
        if found.shape[1] == 3:
            found = found[:, [0, 2]]
        if found.shape[1] != 2:
            raise ValueError('a route is made of points of x and z, or of x, y and z; got %d columns' % found.shape[1])
        if len(found) < 2:
            raise ValueError('a route needs at least two points')
        if ends not in ENDS:
            raise ValueError('the ends of a route are %s, not %r' % (' or '.join(map(repr, ENDS)), ends))
        self.points = found
        self.closed = bool(closed)
        self.ends = ends
        self.name = name
        joined = np.concatenate([found, found[:1]]) if self.closed else found
        delta = np.diff(joined, axis=0)
        #: Metres of each segment, the station each begins at and the heading it faces.
        self.lengths = np.hypot(delta[:, 0], delta[:, 1])
        self.stations = np.concatenate([[0.0], np.cumsum(self.lengths)])
        self.headings = np.arctan2(delta[:, 0], delta[:, 1])
        self._joined = joined
        self._delta = delta

    @classmethod
    def from_course(cls, course: Any, ends: str = 'return', name: str = '') -> Route:
        """The route along a :class:`~OpenGLContext.scenegraph.roadcourse.RoadCourse`'s centreline."""
        return cls(course.centreline, closed=course.closed, ends=ends, name=name)

    @classmethod
    def rounded(cls, points: Any, radius: float, closed: bool = False, ends: str = 'return', name: str = '',
                step: float = 0.2) -> Route:
        """A route along ``points`` whose corners are arcs of ``radius`` metres (less where the segments beside a corner are short).

        ``step`` is the length of the straight pieces an arc is cut into.
        """
        raw = cls(points, closed=closed, ends=ends, name=name)
        pts = raw.points
        count = len(pts)
        out: list[np.ndarray] = []
        for index in range(count):
            if not closed and index in (0, count - 1):
                out.append(pts[index])
                continue
            before, here, after = pts[index - 1], pts[index], pts[(index + 1) % count]
            a, b = here - before, after - here
            la, lb = float(np.hypot(*a)), float(np.hypot(*b))
            if la == 0.0 or lb == 0.0:
                out.append(here)
                continue
            a, b = a / la, b / lb
            turn = math.atan2(a[0] * b[1] - a[1] * b[0], float(np.dot(a, b)))
            if abs(turn) < 1e-6:
                out.append(here)
                continue
            reach = abs(radius * math.tan(turn / 2.0))
            reach = min(reach, 0.5 * la, 0.5 * lb)
            arc = reach / math.tan(abs(turn) / 2.0)
            start = here - a * reach
            centre = start + np.array([-a[1], a[0]]) * math.copysign(1.0, turn) * arc
            first = math.atan2(start[1] - centre[1], start[0] - centre[0])
            pieces = max(2, int(math.ceil(arc * abs(turn) / step)))
            for k in range(pieces + 1):
                angle = first + turn * k / pieces
                out.append(centre + arc * np.array([math.cos(angle), math.sin(angle)]))
        return cls(np.asarray(out), closed=closed, ends=ends, name=name)

    @property
    def length(self) -> float:
        """Metres along the route, including the closing segment of a closed one."""
        return float(self.stations[-1])

    def sample(self, stations: Any) -> tuple[np.ndarray, np.ndarray]:
        """``((M, 2) places, (M,) headings)`` at ``stations`` metres along the route.

        A station past an end is the end on an open route and wraps round on a closed one.
        """
        s = np.asarray(stations, dtype='d').reshape(-1)
        s = np.mod(s, self.length) if self.closed else np.clip(s, 0.0, self.length)
        at = np.clip(np.searchsorted(self.stations, s, side='right') - 1, 0, len(self.lengths) - 1)
        along = (s - self.stations[at]) / np.where(self.lengths[at] > 0.0, self.lengths[at], 1.0)
        places = self._joined[at] + self._delta[at] * along[:, None]
        return places, self.headings[at]

    def nearest(self, point: Any) -> tuple[float, float]:
        """``(station, off)`` of the point of the route nearest ``point``, an x and z.

        ``off`` is how far to the right of the route's own direction the point is, in metres, and negative to its left.
        """
        p = np.asarray(point, dtype='d').reshape(-1)
        p = p[[0, 2]] if len(p) == 3 else p[:2]
        length2 = np.where(self.lengths > 0.0, self.lengths ** 2, 1.0)
        along = np.clip(np.einsum('ij,ij->i', p - self._joined[:-1], self._delta) / length2, 0.0, 1.0)
        feet = self._joined[:-1] + self._delta * along[:, None]
        best = int(np.argmin(np.hypot(*(feet - p).T)))
        heading = self.headings[best]
        right = np.array([-math.cos(heading), math.sin(heading)])
        return float(self.stations[best] + along[best] * self.lengths[best]), float(np.dot(p - feet[best], right))

    def clearance(self, discs: Sequence[Sequence[float]]) -> float:
        """The least distance in metres from the route's line to the edge of any of ``discs``, each ``(x, z, radius)``; infinity for none.

        Negative where the line passes through one: the measure a scene's author keeps above a figure's own radius to say the
        figures do not walk into benches, bollards or water.
        """
        if not len(discs):
            return float('inf')
        found = np.asarray(discs, dtype='d').reshape(-1, 3)
        length2 = np.where(self.lengths > 0.0, self.lengths ** 2, 1.0)
        best = float('inf')
        for x, z, radius in found:
            p = np.array([x, z])
            along = np.clip(np.einsum('ij,ij->i', p - self._joined[:-1], self._delta) / length2, 0.0, 1.0)
            feet = self._joined[:-1] + self._delta * along[:, None]
            best = min(best, float(np.hypot(*(feet - p).T).min()) - float(radius))
        return best


def _wrap(angle: Any) -> np.ndarray:
    """Angles brought into ``[-pi, pi)``, so a turn takes the short way."""
    return np.asarray((np.asarray(angle) + np.pi) % (2.0 * np.pi) - np.pi)


class Walkers:
    """Where every figure on a set of routes is, which way it faces and what it is doing.

    Every attribute below is an array with one row per figure, read after each :meth:`step`.  A row is the number :meth:`add` answered
    and does not move.

    ``position``
        ``(N, 2)`` of x and z, in metres.
    ``heading``
        ``(N,)`` radians from +Z.
    ``station``, ``direction``
        How far along its route the figure is and which way it goes along it (1 or -1).
    ``moving``
        The weight the walk is played at, 0 to 1.
    ``speed``
        The ground speed the figure was moved at in the last step, ``pace * moving`` while it walks and 0 otherwise.
    ``pace``
        The speed in metres a second the walk's clips carry the feet at, for each figure.
    ``state``
        :data:`WALKING`, :data:`WAITING` or :data:`TURNING`.
    ``walked``, ``turned``
        Whether the last step moved the figure and whether it changed its heading; the rest of a crowd is neither in any frame.

    ``pause`` is the span of seconds a figure waits at the end of an open route, ``turn_rate`` the radians a second it turns at,
    ``turn_gait`` the share of the walk played while it turns, ``fade`` the seconds a walk takes to come in or go out, and
    ``side_rate`` the metres a second a figure moves across to the other side of the way after it turns round.
    """

    #: Metres of gap that is kept between two figures one behind the other, and beyond which one is not held back by the other.
    FOLLOW_GAP = 0.7
    FOLLOW_LOOK = 3.0
    #: Metres of lane between two figures within which they hold each other up.
    FOLLOW_WIDTH = 0.7

    def __init__(self, routes: Sequence[Route], *, stream: str = 'walkers', pause: tuple[float, float] = (1.0, 4.0),
                 turn_rate: float = 2.0, turn_gait: float = 0.5, fade: float = 0.35, side_rate: float = 0.8) -> None:
        self.routes = list(routes)
        self._pause = (float(pause[0]), float(pause[1]))
        self.turn_rate = float(turn_rate)
        self.turn_gait = float(turn_gait)
        self.fade = float(fade)
        self.side_rate = float(side_rate)
        self._rng = entropy.generator(stream)
        self._lengths = np.array([route.length for route in self.routes])
        self._closed = np.array([route.closed for route in self.routes], dtype=bool)
        self._wraps = np.array([route.ends == 'wrap' for route in self.routes], dtype=bool)
        self.route = np.zeros(0, dtype=np.int32)
        self.station = np.zeros(0)
        self.direction = np.zeros(0, dtype=np.int8)
        self.lane = np.zeros(0)
        self.side = np.zeros(0)
        self.pace = np.zeros(0)
        self.position = np.zeros((0, 2))
        self.heading = np.zeros(0)
        self.goal = np.zeros(0)
        self.moving = np.zeros(0)
        self.speed = np.zeros(0)
        self.timer = np.zeros(0)
        self.state = np.zeros(0, dtype=np.int8)
        self.walked = np.zeros(0, dtype=bool)
        self.turned = np.zeros(0, dtype=bool)
        self._pending: list[tuple[int, float, int, float, float]] = []
        self._fresh = 0
        #: The routes as the arrays the native step reads, made at its first step.
        self._packed: Optional[tuple[np.ndarray, np.ndarray, np.ndarray]] = None

    def __len__(self) -> int:
        return len(self.state) + len(self._pending)

    # -- membership --------------------------------------------------------
    def add(self, route: int, station: float = 0.0, direction: int = 1, lane: float = 0.0, pace: float = 1.3) -> int:
        """Put a figure on ``route`` at ``station`` metres along it, going ``direction`` (1 or -1) along it; its row.

        ``lane`` is how many metres to the right of its own way it keeps, and ``pace`` the speed its walk's clips carry the feet at.
        """
        if not 0 <= route < len(self.routes):
            raise ValueError('there is no route %d among %d' % (route, len(self.routes)))
        if pace <= 0.0:
            raise ValueError('a walker\'s pace is above zero, not %r' % (pace,))
        self._pending.append((int(route), float(station), 1 if direction >= 0 else -1, float(lane), float(pace)))
        return len(self) - 1

    def add_near(self, route: int, point: Sequence[float], heading: Optional[float] = None, pace: float = 1.3, lane: Optional[float] = None) -> int:
        """Put a figure on the point of ``route`` nearest ``point``, going the way ``heading`` faces; its row.

        A figure with no ``heading`` goes forward along the route.  It keeps ``lane`` metres to the right of its way, or the side of the
        route it stood on where none is given.
        """
        station, off = self.routes[route].nearest(point)
        direction = 1
        if heading is not None:
            _places, tangent = self.routes[route].sample(np.array([station]))
            direction = 1 if math.cos(heading - float(tangent[0])) >= 0.0 else -1
        return self.add(route, station, direction, lane=off * direction if lane is None else lane, pace=pace)

    def _admit(self) -> None:
        """Fold what :meth:`add` took in since the last step into the arrays."""
        if not self._pending:
            return
        taken = self._pending
        self._pending = []
        count = len(taken)
        route = np.array([row[0] for row in taken], dtype=np.int32)
        station = np.array([row[1] for row in taken])
        direction = np.array([row[2] for row in taken], dtype=np.int8)
        lane = np.array([row[3] for row in taken])
        pace = np.array([row[4] for row in taken])
        self.route = np.concatenate([self.route, route])
        self.station = np.concatenate([self.station, station])
        self.direction = np.concatenate([self.direction, direction])
        self.lane = np.concatenate([self.lane, lane])
        self.side = np.concatenate([self.side, lane * direction])
        self.pace = np.concatenate([self.pace, pace])
        self.moving = np.concatenate([self.moving, np.zeros(count)])
        self.speed = np.concatenate([self.speed, np.zeros(count)])
        self.timer = np.concatenate([self.timer, np.zeros(count)])
        self.state = np.concatenate([self.state, np.full(count, WALKING, dtype=np.int8)])
        self.position = np.concatenate([self.position, np.zeros((count, 2))])
        self.heading = np.concatenate([self.heading, np.zeros(count)])
        self.goal = np.concatenate([self.goal, np.zeros(count)])
        self._place(np.arange(len(self.state) - count, len(self.state)), initial=True)
        self._fresh += count

    # -- the frame ---------------------------------------------------------
    def step(self, dt: float) -> None:
        """Move every figure on by ``dt`` seconds and settle what each is doing."""
        self._admit()
        step = max(0.0, float(dt))
        count = len(self.state)
        self.walked = np.zeros(count, dtype=bool)
        self.turned = np.zeros(count, dtype=bool)
        if self._fresh:
            self.walked[count - self._fresh:] = True
            self.turned[count - self._fresh:] = True
            self._fresh = 0
        if not count:
            return
        if NATIVE is not None:
            self._step_native(step)
            return
        self.timer -= step
        self._wait_over()
        self._turn(step)
        self._ease(step)
        self._advance(step)
        self._cross(step)
        self._arrive()
        self._place(np.arange(count), initial=False, moved=True)

    def _step_native(self, dt: float) -> None:
        """:meth:`step` in the native core, which moves the walkers one at a time over the same arrays."""
        if self._packed is None:
            self._packed = (
                np.concatenate([np.column_stack([route._joined[:-1], route._delta, route.stations[:-1], route.lengths, route.headings])
                                for route in self.routes]),
                np.cumsum([0, *[len(route.lengths) for route in self.routes]], dtype=np.int64),
                np.column_stack([self._lengths, self._closed, self._wraps]).astype('d'))
        # A step makes these anew, so that what a caller holds of the step before is left as it was.
        self.station, self.side, self.speed = self.station.copy(), self.side.copy(), self.speed.copy()
        arrived = NATIVE(dt, self, *self._packed, self.route, self.lane, self.pace, self.station, self.direction, self.side, self.position,
                         self.heading, self.goal, self.moving, self.speed, self.timer, self.state, self.walked, self.turned)
        if arrived:
            self.timer[arrived] = self._rng.uniform(self._pause[0], self._pause[1], len(arrived))

    # -- the decisions -----------------------------------------------------
    def _remaining(self) -> np.ndarray:
        """Metres each figure has to the end of an open ``'return'`` route in its direction; infinity where there is no such end."""
        length = self._lengths[self.route]
        ahead = np.where(self.direction > 0, length - self.station, self.station)
        bounded = ~self._closed[self.route] & ~self._wraps[self.route]
        return np.where(bounded, ahead, np.inf)

    def _caps(self) -> np.ndarray:
        """The speed each walking figure is held to by the figure ahead of it and by the end of its route."""
        count = len(self.state)
        cap = np.full(count, np.inf)
        if count > 1:
            station, direction, route, side = self.station, self.direction, self.route, self.side
            gap = (station[None, :] - station[:, None]) * direction[:, None]
            closed = self._closed[route]
            span = self._lengths[route][:, None]
            gap = np.where(closed[:, None], np.mod(gap, span), gap)
            near = ((route[:, None] == route[None, :]) & (direction[:, None] == direction[None, :])
                    & (np.abs(side[:, None] - side[None, :]) < self.FOLLOW_WIDTH) & (self.state[None, :] == WALKING)
                    & (gap > 0.0) & (gap < self.FOLLOW_GAP + self.FOLLOW_LOOK))
            allowed = np.where(near, np.maximum(gap - self.FOLLOW_GAP, 0.0) / max(self.fade, 1e-6), np.inf)
            cap = allowed.min(axis=1)
        capped: np.ndarray = np.minimum(cap, self._remaining() / max(self.fade, 1e-6))
        return capped

    def _ease(self, dt: float) -> None:
        """Move each figure's walk weight towards what its state asks for."""
        # A figure whose pace is zero goes nowhere, so its walk has no weight.
        share = np.divide(self._caps(), self.pace, out=np.zeros(len(self.pace)), where=self.pace > 0.0)
        wanted = np.where(self.state == WALKING, np.minimum(1.0, share),
                          np.where(self.state == TURNING, self.turn_gait, 0.0))
        limit = dt / self.fade if self.fade > 0 else np.inf
        self.moving += np.clip(wanted - self.moving, -limit, limit)
        self.speed = np.where(self.state == WALKING, self.pace * self.moving, 0.0)

    def _advance(self, dt: float) -> None:
        """Carry each walking figure along its route by the speed its walk is worth; wrap or loop where the route does."""
        distance = self.direction * self.speed * dt
        self.walked |= distance != 0.0
        self.station = self.station + distance
        length = self._lengths[self.route]
        loops = self._closed[self.route] | self._wraps[self.route]
        self.station = np.where(loops, np.mod(self.station, length), np.clip(self.station, 0.0, length))

    def _arrive(self) -> None:
        """Figures within a hand's breadth of the end of an open route stop there."""
        near = (self.state == WALKING) & (self._remaining() < 0.03)
        rows = np.flatnonzero(near)
        if not len(rows):
            return
        length = self._lengths[self.route[rows]]
        self.station[rows] = np.where(self.direction[rows] > 0, length, 0.0)
        self.state[rows] = WAITING
        self.timer[rows] = self._rng.uniform(self._pause[0], self._pause[1], len(rows))
        self.walked[rows] = True

    def _wait_over(self) -> None:
        """Figures that have waited long enough begin turning to face back along the route."""
        rows = np.flatnonzero((self.state == WAITING) & (self.timer <= 0.0))
        if not len(rows):
            return
        self.direction[rows] = -self.direction[rows]
        self.goal[rows] = self._facing(rows)
        self.state[rows] = TURNING

    def _turn(self, dt: float) -> None:
        """Turn each turning figure at the turn rate, and set the ones that face their way walking."""
        rows = np.flatnonzero(self.state == TURNING)
        if not len(rows):
            return
        delta = _wrap(self.goal[rows] - self.heading[rows])
        limit = self.turn_rate * dt
        self.heading[rows] = _wrap(self.heading[rows] + np.clip(delta, -limit, limit))
        self.turned[rows[delta != 0.0]] = True
        arrived = rows[np.abs(delta) <= limit]
        if len(arrived):
            self.heading[arrived] = self.goal[arrived]
            self.state[arrived] = WALKING

    def _cross(self, dt: float) -> None:
        """Move each figure's lateral offset towards the side of the way its direction keeps to."""
        wanted = self.lane * self.direction
        move = np.clip(wanted - self.side, -self.side_rate * dt, self.side_rate * dt)
        self.walked |= move != 0.0
        self.side = self.side + move

    def _facing(self, rows: np.ndarray) -> np.ndarray:
        """The heading each of ``rows`` has along its route, going its way."""
        found = np.zeros(len(rows))
        for number in np.unique(self.route[rows]):
            chosen = self.route[rows] == number
            _places, tangent = self.routes[int(number)].sample(self.station[rows[chosen]])
            found[chosen] = tangent
        return _wrap(found + np.where(self.direction[rows] > 0, 0.0, np.pi))

    def _place(self, rows: np.ndarray, initial: bool, moved: bool = False) -> None:
        """Set ``position`` of ``rows`` from the routes, and the heading of the walking ones (all of them, when ``initial``) from the routes' tangents."""
        by_route = np.zeros(len(self.state), dtype=bool)
        by_route[rows] = True
        for number, route in enumerate(self.routes):
            chosen = np.flatnonzero((self.route == number) & by_route)
            if not len(chosen):
                continue
            places, tangent = route.sample(self.station[chosen])
            right = np.stack([-np.cos(tangent), np.sin(tangent)], axis=1)
            found = places + self.side[chosen, None] * right
            if moved:
                self.walked[chosen] |= np.any(found != self.position[chosen], axis=1)
            self.position[chosen] = found
            faced = _wrap(tangent + np.where(self.direction[chosen] > 0, 0.0, np.pi))
            along = chosen if initial else chosen[self.state[chosen] == WALKING]
            faced = faced if initial else faced[self.state[chosen] == WALKING]
            if len(along):
                if not initial:
                    self.turned[along[faced != self.heading[along]]] = True
                self.heading[along] = faced
