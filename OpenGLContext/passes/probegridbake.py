"""Baking a LightProbeGrid from captures of the scene, and keeping a few of its probes fresh as a frame is drawn.

:func:`bake_probe_grid` mirrors :func:`~OpenGLContext.passes.zonebake.bake_zone_lights`: it stands the
camera at each probe, has the render pass capture the scene into a cube (colour and the distance to what each
texel shows), projects the cube to spherical harmonics and a visibility record
(:func:`~OpenGLContext.passes.probegrid.bake_capture`), and writes the result into the grid node. A grid is
baked ``bounces`` times; each pass after the first draws the scene lit by the grid the pass before made, which
adds the light bouncing once more off the surfaces. ::

    class Baker(Context):
        api = 'gl'
        windowSystemName = 'offscreen'
        renderer = 'pbr'
        def OnInit(self):
            self.sg = sceneGraph(children=[sky, sun, world, grid])

    with Baker(size=(256, 256)) as context:
        bake_probe_grid(context, grid)
    grid.embed()                     # or write the data to files and name them in the grid's urls

A grid whose ``probesPerFrame`` is above 0 is kept up to date by :class:`ProbeUpdater`, which the render
pass steps each frame (:meth:`~OpenGLContext.passes.probegridpass.ProbeGridMixin.updateProbeGrids`): it
asks for that many captures a frame, the probes nearest to the camera and the scene's lights first
(:class:`~OpenGLContext.passes.probegrid.ProbeSchedule`), and writes the arrivals into the node. A node
with no data yet is filled once every probe has been captured, so it never lights with a half-made grid.
"""
from __future__ import annotations

import logging
import math
from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np

from OpenGLContext.passes import probegrid
from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid

log = logging.getLogger(__name__)

__all__ = ['BOUNCES', 'FRAMES_BEFORE', 'FRAMES_PER_PROBE', 'SIZE', 'ProbeGridBake', 'ProbeUpdater',
           'bake_probe_grid', 'capture_distance']

#: Texels on a side of each face of a probe's capture.
SIZE = 64

#: How many times a grid is baked: the first lit by the environment alone, each later one by the grid before.
BOUNCES = 2

#: The frames drawn at a probe before its capture is asked for, for a world that streams in around the camera.
FRAMES_BEFORE = 2

#: The frames a capture is given before it is given up.
FRAMES_PER_PROBE = 10

Point = tuple[float, float, float]


def capture_distance(grid: LightProbeGrid) -> float:
    """The farthest distance a visibility record keeps for ``grid``: twice the box's diagonal, at least a metre.

    Sky and anything farther are held at it, which keeps the variance of a probe that sees open sky
    from being dominated by the draw distance.
    """
    return max(1.0, 2.0 * float(np.linalg.norm(grid.layout.size)))


@dataclass
class ProbeGridBake:
    """What a bake made: the probes' coefficients ``(count, 9, 3)`` and visibility tiles ``(count, 8, 8, 2)``, and
    ``buried`` ``(count,)``, the probes found inside a solid, which were not captured and hold nothing."""

    coefficients: np.ndarray
    tiles: np.ndarray
    bounces: int
    buried: np.ndarray


def bake_probe_grid(context: Any, grid: LightProbeGrid, size: int = SIZE, bounces: int = BOUNCES,
                    frames_before: int = FRAMES_BEFORE, frames_per_probe: int = FRAMES_PER_PROBE,
                    before_frame: Optional[Callable[[Point], None]] = None,
                    progress: Optional[Callable[[int, int], None]] = None) -> ProbeGridBake:
    """Capture every probe of ``grid`` from ``context``'s scene and write the result into the node.

    ``context`` is an open context (an offscreen one, usually) whose scene holds the world and the grid. ``size`` is the
    width of a capture's faces. ``before_frame(point)`` is called before each frame with the camera's position, for a
    world that streams in; ``frames_before`` frames are drawn at a probe before its capture is asked for, and at the
    grid's middle before the probes are tested for burial. ``progress(done, total)`` is called after each probe of each
    bounce. The node's data is cleared first, so the first bounce is lit by the environment and the scene's lights
    alone. ``RuntimeError`` where the context drew no render pass that captures, or a capture was not drawn within
    ``frames_per_probe`` frames. The grid keeps the last bounce's data and its visibility. A probe inside a solid
    (:func:`buried_in`) is not captured: its light and its visibility record are nought, and the probes around it light
    what it would have.
    """
    from OpenGLContext.passes import probegridpass, renderpass
    renderpass.require_gl(context)
    context.OnDraw(force=1)
    flat = renderpass.current_pass()
    if flat is None or not hasattr(flat, 'zoneStage'):
        raise RuntimeError('the context drew no render pass that captures probes')
    positions = probegridpass.world_positions(grid, _matrix_of(flat, grid))
    cap = capture_distance(grid)
    count = len(positions)
    if before_frame is not None:
        # A streamed world holds a coarse stand-in wherever the camera is far away, and a probe inside one
        # would count as buried.
        middle = positions.mean(axis=0)
        _approach(context, (float(middle[0]), float(middle[1]), float(middle[2])), frames_before, before_frame)
    buried = buried_in(context.getSceneGraph(), positions, cap)
    grid.set_probes(None)
    coefficients = np.zeros((count, 9, 3), dtype='f4')
    tiles = np.zeros((count, 8, 8, 2), dtype='f4')
    total = count * max(1, int(bounces))
    for bounce in range(max(1, int(bounces))):
        for index, centre in enumerate(positions):
            if not buried[index]:
                point = (float(centre[0]), float(centre[1]), float(centre[2]))
                faces, distances = _capture(context, flat, point, int(size), cap, frames_before, frames_per_probe,
                                            before_frame)
                coefficients[index], tiles[index] = probegrid.bake_capture(faces, distances)
            if progress is not None:
                progress(bounce * count + index + 1, total)
        grid.set_probes(coefficients.copy(), tiles.copy())
    return ProbeGridBake(coefficients, tiles, max(1, int(bounces)), buried)


def buried_in(root: Any, positions: np.ndarray, reach: float) -> np.ndarray:
    """Which of the probes at ``positions`` stand inside a solid of the scene under ``root``
    (:func:`probegrid.buried_probes`).

    Where more than half of them would, the grid is in a room whose normals point out of it: a surface drawn from both
    sides (a geometry that is not ``solid``) then buries no probe.
    """
    from OpenGLContext.passes import lightmapcapture
    shapes = lightmapcapture.scene_shapes(root)
    triangles, facing = lightmapcapture.scene_solids(shapes)
    buried = probegrid.buried_probes(positions, triangles, facing, reach)
    if 2 * np.count_nonzero(buried) > len(buried):
        triangles, facing = lightmapcapture.scene_solids(shapes, two_sided_backs=False)
        buried = probegrid.buried_probes(positions, triangles, facing, reach)
    return buried


def _matrix_of(flat: Any, grid: LightProbeGrid) -> Optional[np.ndarray]:
    """The matrix of ``grid``'s path in ``flat``'s scene, or None where the pass has not found it."""
    for path in flat.paths.get(LightProbeGrid, ()):
        if path[-1] is grid:
            return np.asarray(path.transformMatrix(), dtype='d')
    return None


def _approach(context: Any, point: Point, frames: int, before_frame: Optional[Callable[[Point], None]]) -> None:
    """Move the camera to ``point`` and draw ``frames`` frames there, and one at least for a world that streams in."""
    context.platform.setPosition(point)
    for _ in range(max(int(frames), 0 if before_frame is None else 1)):
        if before_frame is not None:
            before_frame(point)
        context.OnDraw(force=1)


def _capture(context: Any, flat: Any, point: Point, size: int, cap: float, frames_before: int,
             frames_per_probe: int, before_frame: Optional[Callable[[Point], None]]) -> tuple[np.ndarray, np.ndarray]:
    """Draw the scene into a cube at ``point``: the radiance faces and the distance faces, each ``(6, size, size)``
    deep.
    """
    _approach(context, point, frames_before, before_frame)
    request = flat.zoneStage.requestMirrorProbe(point, size, depth=True)
    for _ in range(max(1, int(frames_per_probe))):
        if before_frame is not None:
            before_frame(point)
        context.OnDraw(force=1)
        if request.settled:
            break
    if request.faces is None or request.depth is None:
        raise RuntimeError('the probe at %r was not captured' % (point,))
    distances = probegrid.depth_to_distance(request.depth.stacked(), request.depth.near, request.depth.far, cap)
    return request.faces, distances


#: The sweeps over a grid after which its light has settled: the first capture of a probe sees the light the surfaces
#: about it give with no bounce from the grid, and each sweep after it adds one bounce more.
SETTLE_SWEEPS = 3

#: The most sweeps a grid is asked to go on for while its probes still move between sweeps, and what moving is: a probe
#: has moved where a coefficient of its light differs from its last capture's by more than :data:`MOVED_ABSOLUTE` in
#: linear radiance and :data:`MOVED_RELATIVE` of the larger of the two.
MOST_SWEEPS = 8
#: The share of a grid's probes that may still be moving between captures when it counts as settled.
MOVING_ALLOWED = 0.02
MOVED_ABSOLUTE = 2e-4
MOVED_RELATIVE = 0.02

#: Once a grid has settled and the world it lights is as it was, one probe is captured every this many frames,
#: so a change nothing reports (a light's colour, a deforming mesh) is still taken up.
REFRESH_FRAMES = 8


#: The seconds of a frame that the captures of a grid the engine lays out itself
#: (:mod:`~OpenGLContext.passes.scenegrid`) are meant to take: a frame asks for as many probes as this holds at what a
#: capture has cost, and for one where one costs more.  A grid the scene declares is captured at the ``probesPerFrame``
#: the scene names.
CAPTURE_BUDGET = 0.004
#: The share of the latest cost a capture's cost moves by.
COST_BLEND = 0.25

_UNSEEN: Any = object()


class ProbeUpdater:
    """The recapture of a grid's probes a few a frame, with no GL.

    ``grid`` is the node; ``per_frame`` how many probes are asked for in a frame; ``positions`` the probes' places in
    the world. :meth:`wanted` answers the probes to capture now; :meth:`arrived` takes a capture of one of them;
    :meth:`commit` writes what arrived into the node. A node without data is filled in one write once every probe has
    arrived, and updated a frame's arrivals at a time after that. ``buried`` marks the probes inside a solid, which are
    never asked for and hold nought. :meth:`frames_to_settle` counts the frames until every other probe has arrived
    :data:`SETTLE_SWEEPS` times.
    """

    def __init__(self, grid: LightProbeGrid, per_frame: int, positions: np.ndarray,
                 buried: Optional[np.ndarray] = None, budgeted: bool = False) -> None:
        self.grid = grid
        #: Whether :data:`CAPTURE_BUDGET` limits the probes asked for in a frame.
        self.budgeted = bool(budgeted)
        self.counts = grid.counts
        self.positions = np.asarray(positions, dtype='d')
        hidden = np.zeros(len(self.positions), dtype=bool) if buried is None else np.asarray(buried, dtype=bool)
        #: The probes that are captured, by index: every probe but those ``buried`` inside a solid.
        self._live = np.flatnonzero(~hidden)
        live = self.positions[self._live]
        self.schedule = probegrid.ProbeSchedule(
            live, per_frame, max_age=max(1, math.ceil(len(live) / max(1, int(per_frame)))))
        self._coefficients = np.zeros((len(self.positions), 9, 3), dtype='f4')
        self._tiles = np.zeros((len(self.positions), 8, 8, 2), dtype='f4')
        self._seen = hidden.copy()
        self._arrivals = np.zeros(len(self.positions), dtype=np.int64)
        #: The probes whose last capture differs from the one before it, or that have been captured once.
        self._moving = np.ones(len(self.positions), dtype=bool)
        self._arrived: dict[int, tuple[np.ndarray, np.ndarray]] = {}
        self._world: Hashable = _UNSEEN
        self._held_frames = 0
        self._cost: Optional[float] = None
        #: The probes asked for while holding, which start the sweeps again if they have moved.
        self._refreshing: set[int] = set()

    @property
    def per_frame(self) -> int:
        """The most probes asked for in a frame."""
        return self.schedule.per_frame

    @property
    def rate(self) -> int:
        """How many probes are asked for in a frame: :attr:`per_frame`, or where the updater is :attr:`budgeted` the
        number :data:`CAPTURE_BUDGET` holds at the cost of a capture, one at least, and :attr:`per_frame` until a cost
        is known."""
        if not self.budgeted or self._cost is None:
            return self.per_frame
        return max(1, min(self.per_frame, int(CAPTURE_BUDGET / max(self._cost, 1e-6))))

    @property
    def faces_per_frame(self) -> int:
        """How many of a capture's six faces are drawn in a frame: all of them while the grid fills, and where the
        updater is :attr:`budgeted`, :attr:`holding` and a capture costs more than :data:`CAPTURE_BUDGET`, the share of
        the six that the budget holds, one at least; so the refresh of a held grid adds the same few milliseconds to a
        run of frames and not a frame of its own."""
        if not self.budgeted or self._cost is None or self._cost <= CAPTURE_BUDGET or not self.holding:
            return 6
        return max(1, int(6 * CAPTURE_BUDGET / self._cost))

    def note_cost(self, seconds: float) -> None:
        """Take the seconds one whole capture took, which sets :attr:`rate` and :attr:`faces_per_frame`."""
        seconds = max(float(seconds), 0.0)
        self._cost = seconds if self._cost is None else self._cost + COST_BLEND * (seconds - self._cost)
        self.schedule.max_age = max(1, math.ceil(len(self._live) / self.rate))

    def matches(self, grid: LightProbeGrid, per_frame: int, positions: np.ndarray) -> bool:
        """Whether this updater still describes ``grid`` as it is: its counts, its rate and where its probes are."""
        return (grid.counts == self.counts and int(per_frame) == self.per_frame
                and positions.shape == self.positions.shape
                and bool(np.allclose(positions, self.positions)))

    @property
    def holding(self) -> bool:
        """Whether the probes have settled: every probe captured has arrived :data:`SETTLE_SWEEPS` times and none has
        moved between its last two captures.

        No frame is asked for, and :meth:`wanted` answers one probe every :data:`REFRESH_FRAMES` frames; a probe of
        those that has moved has every probe captured once more.
        """
        return not self._arrived and self.frames_to_settle() == 0

    def observe(self, world: Hashable) -> bool:
        """Take ``world``, a value that differs whenever what the probes light may have changed; whether it differs from
        the last.

        A change starts the sweeps again: every probe is wanted and none counts as settled. The first value
        taken is not a change.
        """
        before, self._world = self._world, world
        if before is _UNSEEN or before == world:
            return False
        self._resettle()
        return True

    def _resweep(self) -> None:
        """Capture every probe once more, and count the grid as settled again once none has moved."""
        self._moving[:] = True
        self._held_frames = 0
        self._refreshing.clear()
        self.schedule.request()

    def _resettle(self) -> None:
        """Start the sweeps again: every probe is wanted and none counts as settled."""
        self._arrivals[:] = 0
        self._moving[:] = True
        self._held_frames = 0
        self._refreshing.clear()
        self.schedule.request()

    def wanted(self, camera: Sequence[float], lights: Sequence[Sequence[float]] = ()) -> list[int]:
        """The probes to capture this frame, nearest to ``camera`` and ``lights`` first.

        While :attr:`holding`, none but on every :data:`REFRESH_FRAMES`-th frame, and then one.
        """
        if not self.holding:
            return [int(self._live[index]) for index in self.schedule.batch(camera, lights, self.rate)]
        self._held_frames += 1
        if self._held_frames % REFRESH_FRAMES or not len(self._live):
            return []
        refreshed = self._held_frames // REFRESH_FRAMES % len(self._live)
        self.schedule.captured([refreshed])
        self._refreshing.add(int(self._live[refreshed]))
        return [int(self._live[refreshed])]

    def arrived(self, index: int, coefficients: np.ndarray, tile: np.ndarray) -> None:
        """Take the capture of probe ``index``."""
        self._arrived[int(index)] = (np.asarray(coefficients, dtype='f4'), np.asarray(tile, dtype='f4'))

    def frames_to_settle(self) -> int:
        """The frames, at :attr:`rate` probes a frame, until every probe captured has arrived :data:`SETTLE_SWEEPS`
        times and none of those has moved between its last two captures; where more than :data:`MOVING_ALLOWED` of the
        probes have, each of them counts for one more arrival, up to :data:`MOST_SWEEPS`."""
        arrivals = self._arrivals[self._live]
        remaining = int(np.maximum(SETTLE_SWEEPS - arrivals, 0).sum())
        moving = int(
            np.count_nonzero(self._moving[self._live] & (arrivals >= SETTLE_SWEEPS) & (arrivals < MOST_SWEEPS))
        )
        if moving > len(self._live) * MOVING_ALLOWED:
            remaining += moving
        return -(-remaining // self.rate)

    def commit(self) -> bool:
        """Write the arrivals into the node; whether it changed."""
        if not self._arrived:
            return False
        rows = np.array(sorted(self._arrived), dtype=np.intp)
        for index in rows:
            before = self._coefficients[index].copy()
            self._coefficients[index], self._tiles[index] = self._arrived[int(index)]
            if self._arrivals[index]:
                moved = np.abs(self._coefficients[index] - before)
                self._moving[index] = bool(
                    np.any(
                        moved
                        > MOVED_ABSOLUTE
                        + MOVED_RELATIVE * np.maximum(np.abs(before), np.abs(self._coefficients[index]))
                    )
                )
        self._seen[rows] = True
        self._arrivals[rows] += 1
        self._arrived.clear()
        if any(self._moving[index] for index in rows if int(index) in self._refreshing):
            self._resweep()
        self._refreshing.difference_update(int(index) for index in rows)
        grid = self.grid
        if grid.filled and grid.counts == self.counts:
            grid.update_probes(rows, self._coefficients[rows], self._tiles[rows])
        elif bool(self._seen.all()):
            grid.set_probes(self._coefficients.copy(), self._tiles.copy())
        return True
