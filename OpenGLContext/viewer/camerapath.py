"""A timed camera path read from a file: positions, optionally with what the camera looks at. No GL.

The file is JSON in the form of a walk route (:mod:`OpenGLContext.viewer.walkroute`)::

    {"name": "hero", "duration": 20.0, "loop": false,
     "points": [[x, y, z], ...], "look": [[x, y, z], ...]}

``points`` are eye positions spread evenly over ``duration`` seconds, or at the seconds ``times`` gives, and the camera moves
along the curve through them (Catmull-Rom, so it passes through each).  ``look`` are the points the camera faces, in the same
timing; without it the camera faces along its way of travel.  :meth:`CameraPath.pose_at` answers the eye, the yaw and the pitch
at a time, and :meth:`CameraPath.quaternion_at` the rotation a view platform takes.
"""
from __future__ import annotations

import json
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

__all__ = ['CameraPath']


def _spline(points: np.ndarray, times: np.ndarray, t: float) -> np.ndarray:
    """The Catmull-Rom curve through ``points`` at the times ``times``, evaluated at ``t``."""
    t = min(max(t, float(times[0])), float(times[-1]))
    index = int(np.clip(np.searchsorted(times, t, side='right') - 1, 0, len(points) - 2))
    p0 = points[max(index - 1, 0)]
    p1, p2 = points[index], points[index + 1]
    p3 = points[min(index + 2, len(points) - 1)]
    span = float(times[index + 1] - times[index])
    u = (t - float(times[index])) / span if span > 0.0 else 0.0
    return np.asarray(0.5 * ((2.0 * p1) + (-p0 + p2) * u + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * u * u
                             + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * u ** 3))


class CameraPath:
    """Where a camera is, and where it faces, at each second of a path."""

    def __init__(self, points: Sequence[Sequence[float]], duration: float, *, look: Sequence[Sequence[float]] | None = None,
                 times: Sequence[float] | None = None, loop: bool = False, name: str = '') -> None:
        found = np.asarray(points, 'f8').reshape(-1, 3)
        if len(found) < 2:
            raise ValueError('a camera path needs at least two points')
        if not duration > 0.0:
            raise ValueError('a camera path needs a positive duration, not %r' % (duration,))
        self.points = found
        self.duration = float(duration)
        self.loop = bool(loop)
        self.name = str(name)
        self.times = np.linspace(0.0, self.duration, len(found)) if times is None else np.asarray(times, 'f8')
        if len(self.times) != len(found) or np.any(np.diff(self.times) <= 0.0):
            raise ValueError('a camera path needs one increasing time for each point')
        if look is None:
            self.look: np.ndarray | None = None
            self.look_times = self.times
        else:
            self.look = np.asarray(look, 'f8').reshape(-1, 3)
            if len(self.look) < 2:
                raise ValueError('a camera path needs at least two look points')
            self.look_times = np.linspace(self.times[0], self.times[-1], len(self.look))

    @classmethod
    def read(cls, path: str | Path) -> CameraPath:
        """The path in the JSON file at ``path``."""
        data: dict[str, Any] = json.loads(Path(path).read_text())
        return cls(data['points'], float(data.get('duration', 20.0)), look=data.get('look'), times=data.get('times'),
                   loop=bool(data.get('loop', False)), name=str(data.get('name', '')))

    def to_json(self) -> str:
        """The path as the file form ``read`` takes."""
        body: dict[str, Any] = {'name': self.name, 'duration': self.duration, 'loop': self.loop,
                                'points': [[round(float(v), 3) for v in p] for p in self.points]}
        if not np.allclose(self.times, np.linspace(0.0, self.duration, len(self.times))):
            body['times'] = [round(float(t), 3) for t in self.times]
        if self.look is not None:
            body['look'] = [[round(float(v), 3) for v in p] for p in self.look]
        return json.dumps(body)

    def _clock(self, seconds: float) -> float:
        if self.loop:
            return float(seconds) % self.duration
        return min(max(float(seconds), 0.0), self.duration)

    def eye_at(self, seconds: float) -> np.ndarray:
        """The camera's position ``seconds`` into the path."""
        return _spline(self.points, self.times, self._clock(seconds))

    def target_at(self, seconds: float) -> np.ndarray:
        """The point the camera faces: the look curve, or a point ahead on the path where there is none."""
        t = self._clock(seconds)
        if self.look is not None:
            return _spline(self.look, self.look_times, t)
        here = _spline(self.points, self.times, t)
        ahead = _spline(self.points, self.times, min(t + 0.5, self.duration))
        if np.linalg.norm(ahead - here) < 1e-9:
            ahead = here - (_spline(self.points, self.times, max(t - 0.5, 0.0)) - here)
        return np.asarray(here + (ahead - here) * 8.0)

    def pose_at(self, seconds: float) -> tuple[np.ndarray, float, float]:
        """``(eye, yaw, pitch)`` at ``seconds``: the yaw is the VRML97 rotation about +y that turns -z toward the target and the
        pitch is the angle above the horizon, in radians."""
        eye = self.eye_at(seconds)
        d = self.target_at(seconds) - eye
        flat = math.hypot(d[0], d[2])
        return eye, math.atan2(-d[0], -d[2]), math.atan2(float(d[1]), flat)

    def quaternion_at(self, seconds: float) -> Any:
        """The orientation a view platform takes to face the target: the inverse of yaw about +y then pitch about x, which is the
        convention of :meth:`~OpenGLContext.viewer.walkroute.WalkRoute.heading_at` (the platform holds the world-to-view rotation)."""
        from OpenGLContext import quaternion

        _, yaw, pitch = self.pose_at(seconds)
        return quaternion.fromXYZR(1, 0, 0, -pitch) * quaternion.fromXYZR(0, 1, 0, -yaw)
