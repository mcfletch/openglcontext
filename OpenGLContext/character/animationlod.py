"""How often each figure of a crowd is posed: by its distance, by whether the camera sees it, and by a budget for the frame.

A figure's pose costs the same whether it is a pixel tall or the whole screen, so a crowd spends its time where nobody can see the
difference.  Three plain objects, with no GL and no scenegraph, decide it from arrays with a figure axis:

:class:`ViewCone`
    The six planes of a camera's view, and which spheres reach inside them.

:class:`AnimationLOD`
    The rate at which each figure is posed, in poses a second: every frame near the eye, less often at distance, and :data:`FROZEN`
    beyond the last band or where the view does not reach it.  A figure that is frozen keeps the pose it last had, and the pass
    that draws it finds nothing changed: no palette is written, no shadow map made again.

:class:`PoseSchedule`
    Which figures are due in a frame, from those rates: each figure at a rate is due that many times a second, the figures at one rate
    are spread over the frames rather than due together, and a ``budget`` caps the poses of a frame, nearest first, with the figures
    it leaves out owed to a later one.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext import entropy

__all__ = ['AnimationLOD', 'FROZEN', 'PoseSchedule', 'ViewCone']

#: The rate of a figure that is not posed at all.
FROZEN = -1.0


def _triple(vector: Any) -> tuple[float, float, float]:
    """The first three components of a vector, as floats."""
    return float(vector[0]), float(vector[1]), float(vector[2])


def _unit(x: float, y: float, z: float) -> tuple[float, float, float]:
    """The direction of ``(x, y, z)`` at length one."""
    length = math.sqrt(x * x + y * y + z * z)
    return x / length, y / length, z / length


class ViewCone:
    """The planes of a camera's view in the world, each keeping the points where ``dot(n, p) + d`` is not negative."""

    def __init__(self, planes: Any) -> None:
        found = np.asarray(planes, dtype='d').reshape(-1, 4)
        length = np.linalg.norm(found[:, :3], axis=1, keepdims=True)
        #: ``(P, 4)`` with unit normals.
        self.planes = found / np.where(length > 0.0, length, 1.0)

    @classmethod
    def from_planes(cls, planes: Any) -> ViewCone:
        """A view of the given ``(P, 4)`` planes, ``a, b, c, d`` with ``a x + b y + c z + d`` positive inside."""
        return cls(planes)

    @classmethod
    def from_camera(cls, eye: Any, forward: Any, up: Any, fov_y: float, aspect: float,
                    near: float = 0.1, far: float = 1000.0) -> ViewCone:
        """The view of a camera at ``eye`` looking along ``forward`` with ``up`` above it, ``fov_y`` radians from bottom to top of the picture."""
        # Plain float arithmetic: one camera's worth of three-vectors costs several times as much as NumPy calls.
        ex, ey, ez = _triple(eye)
        fx, fy, fz = _unit(*_triple(forward))
        ux, uy, uz = _triple(up)
        rx, ry, rz = _unit(fy * uz - fz * uy, fz * ux - fx * uz, fx * uy - fy * ux)
        ax, ay, az = ry * fz - rz * fy, rz * fx - rx * fz, rx * fy - ry * fx
        tan_y = math.tan(fov_y / 2.0)
        tan_x = tan_y * aspect
        along = fx * ex + fy * ey + fz * ez
        rows = [(fx, fy, fz, -(along + near)), (-fx, -fy, -fz, along + far)]
        # The side planes' inward normals are the axis tipped toward each side by the half angle: a point is inside the right edge
        # where tan_x * (v . f) - (v . right) is not negative, and so on round the picture.
        for sx, sy, sz, tan in ((rx, ry, rz, tan_x), (-rx, -ry, -rz, tan_x), (ax, ay, az, tan_y), (-ax, -ay, -az, tan_y)):
            nx, ny, nz = _unit(sx + fx * tan, sy + fy * tan, sz + fz * tan)
            rows.append((nx, ny, nz, -(nx * ex + ny * ey + nz * ez)))
        view = cls.__new__(cls)
        view.planes = np.array(rows)
        return view

    @classmethod
    def from_platform(cls, platform: Any) -> ViewCone:
        """The view of a :class:`~OpenGLContext.move.viewplatform.ViewPlatform`: its position, its orientation and its frustum."""
        fov, aspect, near, far = platform.frustum
        # The camera's up and forward are the second axis of its rotation and the third reversed.
        turned = platform.quaternion.matrix().tolist()
        up = (turned[0][1], turned[1][1], turned[2][1])
        forward = (-turned[0][2], -turned[1][2], -turned[2][2])
        # A platform's frustum holds its vertical angle in degrees.
        return cls.from_camera(platform.position, forward, up, math.radians(float(fov)), float(aspect), float(near), float(far))

    def reaches(self, centres: Any, radius: float) -> np.ndarray:
        """``(N,)`` whether each sphere of ``radius`` at ``centres`` (``(N, 3)``) is at least partly inside every plane."""
        points = np.asarray(centres, dtype='d').reshape(-1, 3)
        if not len(points):
            return np.zeros(0, dtype=bool)
        distance = points @ self.planes[:, :3].T + self.planes[:, 3]
        return np.asarray((distance >= -float(radius)).all(axis=1))


class AnimationLOD:
    """The rate each figure is posed at, from its distance to the eye and whether the view reaches it.

    ``bands`` is ``((metres, poses a second), ...)`` at rising distances: a figure nearer than the first distance is posed at the first
    rate, one nearer than the second at the second, and one beyond the last is :data:`FROZEN`.  A rate of 0 is every frame.
    ``radius`` is the size of the sphere a figure is tested against the view with and ``margin`` the metres it is let out of the view by
    before it is frozen, so a figure walking into the picture is already moving when it arrives.
    """

    #: Poses a second at metres from the eye: every frame to 12 m, 30 a second to 30 m, 15 to 60 m, 7.5 to 110 m, none beyond.
    DEFAULT_BANDS = ((12.0, 0.0), (30.0, 30.0), (60.0, 15.0), (110.0, 7.5))

    def __init__(self, bands: Sequence[tuple[float, float]] = DEFAULT_BANDS, *, radius: float = 1.2, margin: float = 3.0) -> None:
        found = [(float(distance), float(rate)) for distance, rate in bands]
        if any(later[0] <= earlier[0] for earlier, later in zip(found, found[1:])):
            raise ValueError('the bands of a level of detail rise in distance: %r' % (list(bands),))
        self.bands = tuple(found)
        self.radius = float(radius)
        self.margin = float(margin)
        self._limits = np.array([distance for distance, _rate in found])
        self._rates = np.array([rate for _distance, rate in found] + [FROZEN])

    def rates(self, eye: Any, places: Any, view: Optional[ViewCone] = None) -> np.ndarray:
        """``(N,)`` poses a second for figures at ``places``, ``(N, 3)`` or ``(N, 2)`` of x and z on the ground, as the eye at ``eye`` sees them."""
        found = np.asarray(places, dtype='d')
        if found.ndim != 2 or not len(found):
            return np.zeros(0)
        if found.shape[1] == 2:
            found = np.stack([found[:, 0], np.zeros(len(found)), found[:, 1]], axis=1)
        distance = np.linalg.norm(found - np.asarray(eye, dtype='d'), axis=1)
        rates = self._rates[np.searchsorted(self._limits, distance, side='right')]
        if view is not None:
            rates = np.where(view.reaches(found + (0.0, 0.9, 0.0), self.radius + self.margin), rates, FROZEN)
        return np.asarray(rates)


class PoseSchedule:
    """Which figures are due for a pose in a frame, from the rate each asks for.

    A figure at a rate is due that many times a second.  A figure that is live in the first frame it is asked about begins at a phase
    drawn from the seeded stream ``stream``.  One that was frozen and is not now begins at once and is due again a quarter of a period to a period on, by its phase,
    so that the figures that come into view in one frame are not posed together from then on.  A figure
    a long frame has left behind is due again a quarter of a period to a period on, by its phase, so a long frame does not bring the figures into step.  With a
    ``budget`` a frame poses at most that many figures: those nearest the eye among the due, and each figure that is left out is
    nearer to being chosen in every frame after.
    """

    #: Metres of distance a frame of waiting is worth when a budget chooses among the figures that are due.
    OWED = 4.0

    def __init__(self, seed: Optional[int] = None, budget: Optional[int] = None, stream: str = 'pose-schedule') -> None:
        self._rng = np.random.default_rng(seed) if seed is not None else entropy.generator(stream)
        self.budget = budget
        self._phase = np.zeros(0)
        self._next = np.zeros(0)
        self._new = np.zeros(0, dtype=bool)
        self._armed = np.zeros(0, dtype=bool)
        self._owed = np.zeros(0)
        self._begun = np.zeros(0, dtype=bool)

    def __len__(self) -> int:
        return len(self._phase)

    def grow(self, count: int) -> None:
        """Make room for ``count`` more figures, each with a phase of its own."""
        count = int(count)
        self._phase = np.concatenate([self._phase, self._rng.uniform(0.0, 1.0, count)])
        self._next = np.concatenate([self._next, np.zeros(count)])
        self._new = np.concatenate([self._new, np.ones(count, dtype=bool)])
        self._armed = np.concatenate([self._armed, np.zeros(count, dtype=bool)])
        self._owed = np.concatenate([self._owed, np.zeros(count)])
        self._begun = np.concatenate([self._begun, np.zeros(count, dtype=bool)])

    def due(self, clock: float, rates: np.ndarray, distance: Optional[np.ndarray] = None) -> np.ndarray:
        """``(N,)`` whether each figure is posed in the frame at ``clock`` seconds, given the ``rates`` the level of detail chose.

        ``distance`` is each figure's distance from the eye, which a budget chooses by.
        """
        rates = np.asarray(rates, dtype='d')
        live = rates >= 0.0
        fresh = live & ~self._armed
        if fresh.any():
            staggered = self._new & fresh & (rates > 0.0)
            period = 1.0 / np.where(rates > 0.0, rates, 1.0)
            self._next = np.where(fresh, clock + np.where(staggered, self._phase * period, 0.0), self._next)
            # A figure that begins at once is posed at once; the pose after it is spread by its phase.
            self._begun = np.where(fresh, ~staggered, self._begun)
        self._new[:] = False
        self._armed = live
        due = live & (clock >= self._next - 1e-9)
        if self.budget is not None and int(due.sum()) > self.budget:
            rows = np.flatnonzero(due)
            score = (distance[rows] if distance is not None else np.zeros(len(rows))) - self.OWED * self._owed[rows]
            chosen = rows[np.argsort(score, kind='stable')[:self.budget]]
            left = np.zeros(len(due), dtype=bool)
            left[rows] = True
            left[chosen] = False
            self._owed = np.where(left, self._owed + 1.0, 0.0)
            due = np.zeros(len(due), dtype=bool)
            due[chosen] = True
        else:
            self._owed[:] = 0.0
        stepped = due & (rates > 0.0)
        period = 1.0 / np.where(rates > 0.0, rates, 1.0)
        # A figure that a long frame left behind is due again between a quarter of a period and a period on, at its own phase of that, so that
        # the figures a long frame left behind are not all due in the one frame after it, and in every frame that is a period after that one.
        later = clock + (0.25 + 0.75 * self._phase) * period
        self._next = np.where(stepped, np.where(self._begun, later, np.maximum(self._next + period, later)), self._next)
        self._begun = self._begun & ~stepped
        return np.asarray(due)
