"""What a render pass decides about its light-probe grid, with no graphics API.

A pass holds one :class:`ProbeGridState`. It says which grids a frame may be lit from, the scene's own or the one laid
over its box (:mod:`~OpenGLContext.passes.scenegrid`), keeps each grid with ``probesPerFrame`` above 0 fresh
(:class:`~OpenGLContext.passes.probegridbake.ProbeUpdater`), and says how many frames a grid wants before it has
settled. :func:`frame_grid` is what the lit surface is told about the grid it reads. The desktop GL pass
(:mod:`~OpenGLContext.passes.probegridpass`) and the WebGPU pass, which Vulkan shares, both use it.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.passes import probegrid, probegridbake, scenegrid
from OpenGLContext.scenegraph import lightprobegrid, nodepath
from vrml.vrml97 import nodetypes

__all__ = ['GridFrame', 'ProbeGridState', 'frame_grid', 'light_positions', 'world_positions']


class GridFrame(NamedTuple):
    """What the lit surface's uniforms hold for the frame's grid: the box and the blend, in the world."""

    counts: tuple[float, float, float]
    minimum: tuple[float, float, float]
    spacing: tuple[float, float, float]
    box_minimum: tuple[float, float, float]
    box_maximum: tuple[float, float, float]
    fade: float
    bias: float
    intensity: float
    tetrahedral: bool
    visibility: bool


def _triple(values: Any) -> tuple[float, float, float]:
    return (float(values[0]), float(values[1]), float(values[2]))


def _shift(layout: probegrid.ProbeLayout, matrix: Optional[np.ndarray]) -> np.ndarray:
    """How far ``matrix``, a path's transform (row-vector convention), moves the centre of ``layout``'s box."""
    if matrix is None:
        return np.zeros(3)
    return np.asarray((np.append(layout.center, 1.0) @ np.asarray(matrix, dtype='d'))[:3] - layout.center)


def world_positions(grid: lightprobegrid.LightProbeGrid, matrix: Optional[np.ndarray] = None) -> np.ndarray:
    """The probes' places in the world, ``(count, 3)``: the layout's moved as :func:`frame_grid` moves the box."""
    layout = grid.layout
    return np.asarray(layout.positions() + _shift(layout, matrix))


def frame_grid(grid: lightprobegrid.LightProbeGrid, matrix: Optional[np.ndarray] = None) -> GridFrame:
    """The uniforms of ``grid`` placed by ``matrix``, the path's transform (row-vector convention).

    The box keeps its axes and size and moves to where the transform puts its centre.
    """
    layout = grid.layout
    shift = _shift(layout, matrix)
    return GridFrame(
        tuple(float(c) for c in layout.counts),  # type: ignore[arg-type]  # three counts
        _triple(layout.minimum + shift), _triple(layout.spacing),
        _triple(layout.box_minimum + shift), _triple(layout.box_maximum + shift),
        float(layout.fade), float(grid.bias), float(grid.intensity),
        bool(grid.tetrahedral), grid.visibility_tiles is not None)


def light_positions(paths: Sequence[Any]) -> list[Any]:
    """Where the point and spot lights at the end of ``paths`` are in the world, for the probes nearest them to be
    captured first.
    """
    from OpenGLContext.scenegraph.light import PointLight, SpotLight
    found = []
    for path in paths:
        if getattr(path, 'broken', False) or not isinstance(path[-1], (PointLight, SpotLight)):
            continue
        location = getattr(path[-1], 'location', None)
        if location is not None:
            found.append((np.append(np.asarray(location, dtype='d')[:3],
                                    1.0) @ np.asarray(path.transformMatrix(), dtype='d'))[:3])
    return found


class ProbeGridState:
    """A pass's probe grids from frame to frame: the grid laid over the scene, and the grids kept fresh by captures."""

    def __init__(self) -> None:
        self._scene_grid: Optional[scenegrid.SceneGrid] = None
        #: The path generation and the path the scene grid was found for.
        self._scene_path: Optional[tuple[Any, Sequence[Any]]] = None
        #: Each recaptured grid's updater and the captures it is waiting for.
        self.updaters: Optional[dict[Any, tuple[probegridbake.ProbeUpdater, list[tuple[int, Any]]]]] = None
        #: The most captures a frame serves for the grids kept fresh.
        self.capture_limit = 1
        #: The seconds a capture took in the last frame that drew some, until a grid's updater takes it.
        self._cost: Optional[float] = None
        self._moves = 0

    def clear(self) -> None:
        """Let go of the grid laid over the scene and of the updaters."""
        self._scene_grid = self._scene_path = None
        self.updaters = None
        self.capture_limit = 1
        self._cost = None

    @property
    def own_node(self) -> Optional[lightprobegrid.LightProbeGrid]:
        """The grid laid over the scene (``gi.sceneProbeGrid``), whose captures
        :data:`~OpenGLContext.passes.probegridbake.CAPTURE_BUDGET` limits; None without one.
        """
        held = self._scene_grid
        return None if held is None else held.node

    def paths(self, declared: Sequence[Any], lay_scene_grid: bool, generation: Any,
              bounds: Callable[[], Optional[scenegrid.Box]]) -> Sequence[Any]:
        """The paths of the grids a frame may be lit from: ``declared``, the scene's, or, where it has none and
        ``lay_scene_grid``, the grid over the box ``bounds()`` answers, measured again where ``generation`` (the count
        of the nodes added and removed) differs."""
        if declared or not lay_scene_grid:
            return declared or ()
        held = self._scene_path
        if held is not None and held[0] == generation:
            return held[1]
        if self._scene_grid is None:
            self._scene_grid = scenegrid.SceneGrid()
        node = self._scene_grid.grid_for(bounds())
        found: Sequence[Any] = () if node is None else [nodepath.NodePath((node,))]
        if held is not None and node is not None and held[1] and held[1][0][-1] is node:
            found = held[1]
        self._scene_path = (generation, found)
        return found

    @staticmethod
    def recaptured(paths: Sequence[Any]) -> list[tuple[Any, lightprobegrid.LightProbeGrid]]:
        """The ``(path, node)`` of each grid of ``paths`` kept fresh by captures: enabled, with ``probesPerFrame`` above
        0.
        """
        return [(path, path[-1]) for path in paths
                if not getattr(path, 'broken', False) and path[-1].enabled and int(path[-1].probesPerFrame) > 0]

    def world(self, generation: Any, shape_states: Any, moved: bool, lights: Sequence[Any], glow_cutoff: float,
              deferred: int = 0) -> tuple[Any, ...]:
        """What the probes light, as a value that differs when it may have changed: the paths drawn, the states of the
        shapes, whether any path moved since the frame before, the lights' places, the glow the captures leave out and
        ``deferred``, the pass's count of the shapes it has left out of a frame to make later. A light's colour or a
        mesh deformed in place is not in it."""
        if moved:
            self._moves += 1
        return (generation, shape_states, self._moves, tuple(tuple(map(float, where)) for where in lights), glow_cutoff,
                deferred)

    def note_cost(self, seconds: float) -> None:
        """Take the seconds one whole capture took, which the next :meth:`update` gives the grids' updaters."""
        self._cost = float(seconds)

    def update(self, found: Sequence[tuple[Any, lightprobegrid.LightProbeGrid]], camera: Optional[Sequence[float]],
               lights: Sequence[Any], world: Any, *, settling: bool,
               buried: Optional[Callable[[np.ndarray, float], np.ndarray]],
               request: Optional[Callable[[Any, int], Any]]) -> bool:
        """Take the captures that have arrived into the grids ``found`` (:meth:`recaptured`) and ask for this frame's;
        whether another frame is wanted.

        A grid has ``probesPerFrame`` probes captured a frame, nearest to ``camera`` and ``lights`` first.
        ``buried(positions, reach)`` says which probes stand in a solid; ``request(point, faces_per_frame)`` asks the
        pass for a capture from ``point`` and returns an object with ``settled``, ``faces`` and ``depth``. ``settling``
        is a capture waiting for the grid, which the capture budget does not limit. A None ``camera`` asks for nothing.
        """
        updaters = self.updaters
        if not found and not updaters:
            return False
        if updaters is None:
            updaters = self.updaters = {}
        current = {node for _path, node in found}
        for stale in [node for node in updaters if node not in current]:
            del updaters[stale]
        self.capture_limit = 1
        if camera is None:
            return False
        cost, self._cost = self._cost, None
        wants = False
        for path, node in found:
            per_frame = int(node.probesPerFrame)
            positions = world_positions(node, path.transformMatrix())
            held = updaters.get(node)
            if held is None or not held[0].matches(node, per_frame, positions):
                assert buried is not None
                held = updaters[node] = (probegridbake.ProbeUpdater(
                    node, per_frame, positions, buried(positions, probegridbake.capture_distance(node))), [])
            updater, waiting = held
            updater.budgeted = node is self.own_node and not settling
            updater.observe(world)
            if cost is not None:
                updater.note_cost(cost)
            for index, asked in [entry for entry in waiting if entry[1].settled]:
                waiting.remove((index, asked))
                if asked.faces is not None and asked.depth is not None:
                    coefficients, tile = probegrid.bake_capture(
                        asked.faces, probegrid.depth_to_distance(
                            asked.depth.stacked(), asked.depth.near, asked.depth.far,
                            probegridbake.capture_distance(node)))
                    updater.arrived(index, coefficients, tile)
            updater.commit()
            if not waiting:
                assert request is not None
                for index in updater.wanted(camera, lights):
                    waiting.append((index, request(positions[index], updater.faces_per_frame)))
                self.capture_limit = max(self.capture_limit, len(waiting))
            wants = wants or not updater.holding
        return wants

    def frames_to_settle(self, found: Sequence[tuple[Any, lightprobegrid.LightProbeGrid]]) -> int:
        """The most frames any grid of ``found`` wants before its light has settled
        (:meth:`ProbeUpdater.frames_to_settle <OpenGLContext.passes.probegridbake.ProbeUpdater.frames_to_settle>`), 1
        for a grid none has been asked of yet; 0 with none."""
        updaters = self.updaters or {}
        wanted = 0
        for _path, node in found:
            held = updaters.get(node)
            wanted = max(wanted, held[0].frames_to_settle() if held is not None else 1)
        return wanted

    @staticmethod
    def current(paths: Sequence[Any], eye: Any) -> Optional[tuple[Any, lightprobegrid.LightProbeGrid]]:
        """The ``(path, node)`` of the grid of ``paths`` that lights a frame seen from ``eye``, or None."""
        return lightprobegrid.bound_grid(paths, eye) if paths else None

    @staticmethod
    def declared_paths(paths: Any) -> Sequence[Any]:
        """The scene's own grids among a pass's paths by node class."""
        return paths.get(lightprobegrid.LightProbeGrid) or ()

    @staticmethod
    def declared_lights(paths: Any) -> Sequence[Any]:
        """The scene's lights among a pass's paths by node class."""
        return paths.get(nodetypes.Light) or ()
