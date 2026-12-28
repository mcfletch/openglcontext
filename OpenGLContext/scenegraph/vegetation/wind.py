"""Wind on plants: the sway of a tree and the gusts that cross a park, as rotations of the groups a plant is built from.

A plant leans away from the wind, sways along it and across it at its own natural frequency, and the gusts that sweep over the
ground make each plant lean harder as a gust passes it.  :func:`sway` gives the rotation of a plant's base at a time, from the plant's
place, its stiffness and the wind's velocity; :func:`rotations_about` turns it into the matrices that carry a plant's vertices.

The rotation is of a whole group about a pivot.  A trunk and its crown are two nested groups, each with its own pivot and stiffness, which
is a bend in two stages: the trunk turns about its base and the crown turns further about the top of the trunk.  A rotation is also the
only motion a ray scene can follow exactly, so what a shadow ray meets is where the rasteriser draws it, to the precision of the clock
it was last set from.  :class:`WindSway` sets the rotations of the groups it is given from the scene's
:class:`~OpenGLContext.scenegraph.weather.Weather`; :mod:`~OpenGLContext.passes.device.vegetationdrawer` applies the same arithmetic, in
``shaders/slang/_wind.slang``, to the trees that a layer node draws from instance rows.

The wind has the velocity ``(x, z)`` in metres a second.  The clock is in seconds, and every rate in the arithmetic is a whole number of
turns in :data:`PERIOD` seconds, so a clock that wraps at :data:`PERIOD` (the weather's does) wraps with no step in the motion.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.physics.poses import write_rotations

__all__ = ['GUSTS', 'LEAN', 'PERIOD', 'WindSway', 'gust', 'rotation_vector', 'rotations_about', 'sway']

#: The seconds a clock wraps at, which the rates of the motion divide into whole turns.
PERIOD = 1024.0
_TURN = 2.0 * math.pi / PERIOD
#: The radians a plant of stiffness 1 leans for each metre a second of wind that reaches it.
LEAN = 0.011
#: The turns in :data:`PERIOD` seconds of the two waves of the gusts: a gust crosses the ground as a wave of 30 metres and 17 seconds.
GUSTS = (60, 137)
#: A plant's natural frequency is 400 to 456 turns in :data:`PERIOD` seconds, 0.39 to 0.45 a second.
_NATURAL = 400
#: How far the share of the wind a gust adds to the wind's mean reaches, and how much of the sway is along the wind that is across it.
_GUST_SHARE, _CROSS = 0.6, 0.35


def _fraction(value: np.ndarray) -> np.ndarray:
    part: np.ndarray = value - np.floor(value)
    return part


def gust(position: np.ndarray, time: float, wind: Sequence[float]) -> np.ndarray:
    """The gust at each ground ``position`` (``(n, 2)``, x and z) at ``time``: from 0 (lull) to 1, a pattern that travels over the ground.

    It is 0.5 where the wind is still, since a gust is the wind's own.
    """
    position = np.asarray(position, np.float64).reshape(-1, 2)
    speed = math.hypot(wind[0], wind[1])
    if speed < 1e-6:
        return np.full(len(position), 0.5)
    along = (wind[0] * position[:, 0] + wind[1] * position[:, 1]) / speed
    across = (-wind[1] * position[:, 0] + wind[0] * position[:, 1]) / speed
    travelling: np.ndarray = (0.5 + 0.3 * np.sin(0.21 * along + 0.13 * across - GUSTS[0] * _TURN * time)
                              + 0.2 * np.sin(0.53 * along - 0.31 * across + 1.7 - GUSTS[1] * _TURN * time))
    return travelling


def sway(position: np.ndarray, time: float, wind: Sequence[float], stiffness: Any = 1.0) -> np.ndarray:
    """The rotation vectors, ``(n, 3)`` in radians, of plants at the ground ``position`` (``(n, 2)``, x and z) at ``time``, in a wind of velocity ``wind``.

    Each is the axis of the turn times its angle, as a small turn that lays the plant down along the wind and across it.  A plant of
    ``stiffness`` 2 leans half as far as one of 1; the sway of each is at its own natural frequency and phase, from its place.
    The wind of 0 gives no rotation.
    """
    position = np.asarray(position, np.float64).reshape(-1, 2)
    speed = math.hypot(wind[0], wind[1])
    if speed < 1e-6:
        return np.zeros((len(position), 3))
    heading = np.array([wind[0], wind[1]]) / speed
    strength = speed * (1.0 - _GUST_SHARE + _GUST_SHARE * gust(position, time, wind))
    phase = 2.0 * math.pi * _fraction(position[:, 0] * 0.7548776662 + position[:, 1] * 0.5698402909)
    natural = _NATURAL + 8 * np.floor(8.0 * _fraction(position[:, 0] * 0.3819660113 + position[:, 1] * 0.2360679775))
    lean = LEAN * strength / np.asarray(stiffness, np.float64)
    along = lean * (1.0 + 0.45 * np.sin(natural * _TURN * time + phase))
    across = _CROSS * lean * np.sin(np.floor(1.5 * natural) * _TURN * time + 2.0 * phase)
    # The horizontal direction the plant leans toward, in radians of lean: along the wind and across it.
    toward = np.stack([heading[0] * along - heading[1] * across, heading[1] * along + heading[0] * across], axis=1)
    return np.stack([toward[:, 1], np.zeros(len(position)), -toward[:, 0]], axis=1)


def rotation_vector(axis: Sequence[float], angle: float) -> np.ndarray:
    """The rotation vector of a turn of ``angle`` about ``axis``."""
    direction = np.asarray(axis, np.float64)
    length = float(np.linalg.norm(direction))
    return np.zeros(3) if length < 1e-12 else direction / length * angle


def rotations_about(rotations: np.ndarray, pivots: np.ndarray) -> np.ndarray:
    """The row-vector 4 by 4 matrices ``(n, 4, 4)`` of the turns ``rotations`` (``(n, 3)``, rotation vectors) about the points ``pivots`` (``(n, 3)``)."""
    rotations = np.asarray(rotations, np.float64).reshape(-1, 3)
    pivots = np.asarray(pivots, np.float64).reshape(-1, 3)
    angle = np.linalg.norm(rotations, axis=1)
    safe = np.where(angle > 1e-12, angle, 1.0)
    axis = rotations / safe[:, None]
    cross = np.zeros((len(rotations), 3, 3))
    cross[:, 0, 1], cross[:, 0, 2] = -axis[:, 2], axis[:, 1]
    cross[:, 1, 0], cross[:, 1, 2] = axis[:, 2], -axis[:, 0]
    cross[:, 2, 0], cross[:, 2, 1] = -axis[:, 1], axis[:, 0]
    turn = np.eye(3) + np.sin(angle)[:, None, None] * cross + (1.0 - np.cos(angle))[:, None, None] * (cross @ cross)
    matrices = np.zeros((len(rotations), 4, 4))
    # A column-vector turn, transposed for row vectors, about the pivot.
    matrices[:, :3, :3] = np.transpose(turn, (0, 2, 1))
    matrices[:, 3, :3] = pivots - np.einsum('ni,nij->nj', pivots, matrices[:, :3, :3])
    matrices[:, 3, 3] = 1.0
    return matrices


#: The turn of the golden ratio, which spreads the groups' turns in a period evenly however many there are.
_STAGGER = 0.6180339887498949


class _Part:
    """One group that sways: its transform, the world place its sway is worked from and the stiffness that scales it."""

    __slots__ = ('position', 'stiffness', 'transform')

    def __init__(self, transform: Any, position: Sequence[float], stiffness: float) -> None:
        self.transform = transform
        self.position = (float(position[0]), float(position[1]))
        self.stiffness = float(stiffness)


class WindSway:
    """Sways the groups it is given with the scene's wind, a rate a second.

    Each group is a ``Transform`` that stands for a part of a plant, such as a trunk's turn about its base or a crown's about the top of
    the trunk, and :meth:`add` takes its ground place (the sway is worked from where the plant is, so a gust reaches plants one after
    another) and its stiffness.  :meth:`update` sets the rotation of every group the wind has moved by more than ``threshold`` radians since
    it was set, each group about ``rate`` times a second: a group's field is set as seldom as the picture can show it.  The first call sets
    every group; after it the groups take their turns at offsets of a period, so that a frame sets about ``rate`` over the frame rate of them
    and none is a frame that sets them all.

    ``weather`` is the :class:`~OpenGLContext.scenegraph.weather.Weather` whose ``windDirection`` and ``windSpeed`` are the wind; the clock is
    the one it keeps (``clock`` holds it still).  A scene with none has still air.  ``reach`` limits the sway to the groups within that many metres of the
    ``eye`` given to :meth:`update`, the others being left as they were.
    """

    def __init__(self, weather: Any = None, rate: float = 30.0, threshold: float = 0.0005, reach: Optional[float] = None) -> None:
        self.weather = weather
        self.rate = float(rate)
        self.threshold = float(threshold)
        self.reach = reach
        self._parts: list[_Part] = []
        self._positions = np.zeros((0, 2))
        self._stiffness = np.zeros(0)
        self._set = np.zeros((0, 3))
        #: The turn of the world's rotation into each group's frame, and the clock time each group is next set at.
        self._into = np.zeros((0, 3, 3))
        self._next = np.zeros(0)
        #: The part of a period after the first set that each group is set again at.
        self._offset = np.zeros(0)
        self._last = -math.inf
        #: How many fields the last :meth:`update` set.
        self.moved = 0

    def __len__(self) -> int:
        return len(self._parts)

    def add(self, transform: Any, position: Sequence[float], stiffness: float = 1.0, *, yaw: float = 0.0, pivot: Sequence[float] = (0.0, 0.0, 0.0)) -> Any:
        """Sway ``transform`` (a ``Transform``) about ``pivot``, in its own frame, as a plant at the ground ``position`` (x, z) of ``stiffness`` does; ``transform`` is returned.

        ``yaw`` is the turn about +Y of the frame ``transform`` is in, which the world's rotation is brought into.  ``transform`` has the
        rotation and the centre of the sway and no other: a plant's own turn is that of the group it holds.
        """
        pivot = tuple(float(v) for v in pivot)
        cos, sin = math.cos(-yaw), math.sin(-yaw)
        into = np.array([[cos, 0.0, sin], [0.0, 1.0, 0.0], [-sin, 0.0, cos]])
        transform.center = pivot
        self._offset = np.append(self._offset, (len(self._parts) * _STAGGER) % 1.0)
        self._parts.append(_Part(transform, position, stiffness))
        self._positions = np.vstack([self._positions, [position[0], position[1]]])
        self._stiffness = np.append(self._stiffness, stiffness)
        self._set = np.vstack([self._set, np.zeros(3)])
        self._into = np.concatenate([self._into, into[None]])
        self._next = np.append(self._next, -math.inf)
        return transform

    def wind(self) -> tuple[float, float]:
        """The wind's velocity (x, z): the weather's, or still air."""
        return (0.0, 0.0) if self.weather is None or not getattr(self.weather, 'enabled', True) else self.weather.wind

    def clock(self, engine_time: float) -> float:
        """The wind's clock for the engine's ``engine_time``, wrapped to :data:`PERIOD`."""
        seconds = engine_time if self.weather is None else self.weather.time_at(engine_time)
        return seconds % PERIOD

    def update(self, engine_time: float, eye: Optional[Sequence[float]] = None, *, every: bool = False) -> int:
        """Set the rotations of the groups that are due at ``engine_time`` seconds and have moved, or of every group where ``every``; how many were set."""
        if not self._parts:
            return 0
        if every or engine_time < self._last:
            # Asked for, or the clock went back: every group is due again.
            self._next[:] = -math.inf
        self._last = engine_time
        due = np.flatnonzero(self._next <= engine_time)
        if not len(due):
            self.moved = 0
            return 0
        period = 1.0 / self.rate
        before = self._next[due]
        first = np.isinf(before)
        before = np.where(first, engine_time, before)
        # A group is next set a period after the turn it was due at, or, the first time, at its offset in the period after that.
        self._next[due] = np.where(first, engine_time + period * (1.0 + self._offset[due]), before + period * (np.floor((engine_time - before) / period) + 1.0))
        if self.reach is not None and eye is not None:
            due = due[np.hypot(self._positions[due, 0] - eye[0], self._positions[due, 1] - eye[2]) <= self.reach]
        rotations = sway(self._positions[due], self.clock(engine_time), self.wind(), self._stiffness[due])
        moving = np.linalg.norm(rotations - self._set[due], axis=1) > self.threshold
        chosen, rotations = due[moving], rotations[moving]
        self._set[chosen] = rotations
        # Each rotation vector in the frame of its group, as the axis and the angle a field holds.
        local = np.einsum('nij,nj->ni', self._into[chosen], rotations)
        angles = np.linalg.norm(local, axis=1)
        turning = angles >= 1e-12
        turns = np.zeros((len(chosen), 4))
        turns[:, 1] = 1.0
        turns[turning, :3] = local[turning] / angles[turning, None]
        turns[turning, 3] = angles[turning]
        write_rotations([self._parts[number].transform for number in chosen.tolist()], turns)
        self.moved = len(chosen)
        return self.moved
