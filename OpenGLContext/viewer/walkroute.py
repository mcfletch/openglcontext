"""A route for the camera to walk, read from a file.

A town baked for walking comes with the streets a person would take: a list of
eye positions along them. The viewer plays the route back at a walking speed,
so a session of it is a repeatable walk through the world that the engine's
session telemetry records frame by frame.

The file is JSON::

    {"speed": 3.0, "points": [[x, y, z], ...]}

``points`` are eye positions in the world's coordinates, ``speed`` is metres a
second, and the camera faces along the route.

Nothing here touches GL or the scenegraph.

See ``docs/viewer.rst#viewer-walk-route``.
"""
from __future__ import annotations

import json
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

__all__ = ['DEFAULT_SPEED', 'LOOK_AHEAD', 'WalkRoute']

#: Metres a second a route is walked at where it names none: a brisk walk.
DEFAULT_SPEED = 3.0

#: How far ahead of the camera the route is looked along, metres. A turn in the
#: route is then a gradual turn of the head rather than a snap.
LOOK_AHEAD = 4.0


class WalkRoute:
    """Eye positions along a path, and where the camera is a distance along them"""

    def __init__(self, points: Sequence[Sequence[float]], speed: float = DEFAULT_SPEED) -> None:
        found = np.asarray(points, dtype='f8').reshape(-1, 3)
        if len(found) < 2:
            raise ValueError('a walk route needs at least two points')
        if not speed > 0.0:
            raise ValueError('a walk route needs a positive speed, not %r' % (speed,))
        self.points = found
        self.speed = float(speed)
        legs = np.linalg.norm(np.diff(found, axis=0), axis=1)
        #: Distance along the route to each point
        self.distances = np.concatenate([[0.0], np.cumsum(legs)])
        self.length = float(self.distances[-1])

    @classmethod
    def read(cls, path: str | Path, speed: float | None = None) -> WalkRoute:
        """The route in the JSON file at ``path``; ``speed`` replaces the file's"""
        data: dict[str, Any] = json.loads(Path(path).read_text())
        return cls(data['points'], speed if speed is not None else float(data.get('speed', DEFAULT_SPEED)))

    def position_at(self, distance: float) -> np.ndarray:
        """The eye ``distance`` metres along the route; the last point past its end"""
        d = min(max(float(distance), 0.0), self.length)
        return np.array([np.interp(d, self.distances, self.points[:, axis]) for axis in range(3)])

    def heading_at(self, distance: float) -> float:
        """The yaw, radians, of the way to face ``distance`` metres along: toward the point :data:`LOOK_AHEAD` on

        Yaw is the VRML97 rotation about +y that turns the direction -z to the way of travel.
        """
        here = self.position_at(distance)
        ahead = self.position_at(distance + LOOK_AHEAD)
        dx, dz = ahead[0] - here[0], ahead[2] - here[2]
        if dx * dx + dz * dz < 1e-12:
            # at the end: the way it came
            behind = self.position_at(distance - LOOK_AHEAD)
            dx, dz = here[0] - behind[0], here[2] - behind[2]
            if dx * dx + dz * dz < 1e-12:
                return 0.0
        return math.atan2(-dx, -dz)

    def duration(self) -> float:
        """Seconds the whole route takes at its speed"""
        return self.length / self.speed
