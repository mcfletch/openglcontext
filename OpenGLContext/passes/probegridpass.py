"""The render pass's side of a LightProbeGrid: which grid a frame uses, its textures and its uniforms.

A frame is lit from the filled :class:`~OpenGLContext.scenegraph.lightprobegrid.LightProbeGrid` of the
scene whose box holds the camera, or is nearest it, while the context's ``probeGrid`` option is on. :func:`frame_grid` is what the shader is told
about it, with no GL; :class:`ProbeGridTextures` holds the two textures the lookup reads (the coefficients
as a 3D texture, the visibility records as a 2D atlas) and writes only the probes a node says changed;
:class:`ProbeGridMixin` is the pass's once-a-frame step. ``shaders/_probegrid_inc.glsl`` reads them.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.passes import glowlights, probegrid, probegridbake, scenegrid, shapestate
from OpenGLContext.passes.disposal import PassResources, let_go
from OpenGLContext.render import resources
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import (
    FilterMode, MipmapMode, SamplerDescription, TextureDescription, TextureDimension, TextureFormat, TextureKind,
    TextureUsage, WrapMode,
)
from OpenGLContext.render.resources import TextureObject
from OpenGLContext.scenegraph import lightprobegrid, nodepath
from OpenGLContext.scenegraph.boundingvolume import boundingBox
from vrml.vrml97 import nodetypes

log = logging.getLogger(__name__)

__all__ = ['PROBE_GRID_UNITS', 'GridFrame', 'ProbeGridMixin', 'ProbeGridTextures', 'frame_grid', 'units_available',
           'world_positions']

#: The texture units the coefficient volume and the visibility atlas are read from: past the units
#: the other optional parts of the lit program take (fog depths 36, volume scatter 37).
PROBE_GRID_UNITS = (38, 39)

_NEAREST = SamplerDescription(FilterMode.NEAREST, FilterMode.NEAREST, MipmapMode.NONE,
                              WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE)
_LINEAR = SamplerDescription(FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.NONE,
                             WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE)


def units_available() -> bool:
    """Whether the driver has texture units for the grid's two samplers."""
    combined = RenderCapabilities.detect().limit('max_combined_texture_units')
    return combined is not None and combined > PROBE_GRID_UNITS[-1]


class GridFrame(NamedTuple):
    """What the lit pass's uniforms hold for the frame's grid: the box and the blend, in the world."""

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


def world_positions(grid: lightprobegrid.LightProbeGrid, matrix: Optional[np.ndarray] = None) -> np.ndarray:
    """The probes' places in the world, ``(count, 3)``: the layout's moved as :func:`frame_grid` moves the box."""
    layout = grid.layout
    shift = np.zeros(3)
    if matrix is not None:
        shift = (np.append(layout.center, 1.0) @ np.asarray(matrix, dtype='d'))[:3] - layout.center
    return np.asarray(layout.positions() + shift)


def frame_grid(grid: lightprobegrid.LightProbeGrid, matrix: Optional[np.ndarray] = None) -> GridFrame:
    """The uniforms of ``grid`` placed by ``matrix``, the path's transform (row-vector convention).

    The box keeps its axes and size and moves to where the transform puts its centre.
    """
    layout = grid.layout
    shift = np.zeros(3)
    if matrix is not None:
        shift = (np.append(layout.center, 1.0) @ np.asarray(matrix, dtype='d'))[:3] - layout.center
    return GridFrame(
        tuple(float(c) for c in layout.counts),  # type: ignore[arg-type]  # three counts
        _triple(layout.minimum + shift), _triple(layout.spacing),
        _triple(layout.box_minimum + shift), _triple(layout.box_maximum + shift),
        float(layout.fade), float(grid.bias), float(grid.intensity),
        bool(grid.tetrahedral), grid.visibility_tiles is not None)


class ProbeGridTextures:
    """The grid's data on the GPU: a 3D texture of coefficients and a 2D atlas of visibility tiles.

    One holder serves one context. :meth:`ensure` makes the textures when the node, its layout or
    its data changed, and writes only the probes the node reports changed since the last upload.
    """

    def __init__(self) -> None:
        self.coefficients: Optional[TextureObject] = None
        self.visibility: Optional[TextureObject] = None
        self._node: Any = None
        self._version = -1
        self._shape: Optional[tuple[Any, ...]] = None

    def ensure(self, node: lightprobegrid.LightProbeGrid) -> bool:
        """Have the textures hold ``node``'s data; False where the driver cannot make them."""
        shape = (node.counts, node.visibility_tiles is not None)
        if node is self._node and node.version == self._version and shape == self._shape:
            return True
        layout = node.layout
        stored = node.coefficients
        if stored is None:
            return False
        changed = None if node is not self._node or shape != self._shape else node.changes_since(self._version)
        try:
            if changed is None or self.coefficients is None:
                self._upload_all(node, layout, stored)
            else:
                self._upload_probes(node, layout, stored, changed)
        except Exception:
            log.exception('the light-probe grid textures were not made; the grid is not used')
            self.release()
            return False
        self._node, self._version, self._shape = node, node.version, shape
        return True

    def _upload_all(self, node: lightprobegrid.LightProbeGrid, layout: probegrid.ProbeLayout, stored: np.ndarray) -> None:
        nx, ny, nz = layout.counts
        self.release_textures()
        volume = resources.create_texture(TextureDescription(
            nx, ny, TextureFormat.RGB16_FLOAT, TextureUsage.SAMPLED, dimension=TextureDimension.D3, depth=9 * nz))
        volume.write(probegrid.sh_volume(layout, stored))
        volume.set_sampling(_NEAREST)
        volume.unbind()
        self.coefficients = volume
        tiles = node.visibility_tiles
        if tiles is None:
            return
        atlas = resources.create_texture(TextureDescription(
            nx * probegrid.TILE, ny * nz * probegrid.TILE, TextureFormat.RG16_FLOAT, TextureUsage.SAMPLED))
        atlas.write(probegrid.visibility_atlas(layout, tiles))
        atlas.set_sampling(_LINEAR)
        atlas.unbind()
        self.visibility = atlas

    def _upload_probes(self, node: lightprobegrid.LightProbeGrid, layout: probegrid.ProbeLayout,
                       stored: np.ndarray, changed: np.ndarray) -> None:
        nx, ny, _nz = layout.counts
        assert self.coefficients is not None
        tiles = node.visibility_tiles
        for probe in changed:
            i, j, k = int(probe) % nx, int(probe) // nx % ny, int(probe) // (nx * ny)
            texels = stored[probe].astype('e').reshape(9, 1, 1, 3)
            self.coefficients.write(texels, x=i, y=j, layer=9 * k)
            if tiles is not None and self.visibility is not None:
                self.visibility.write(tiles[probe].astype('e'), x=probegrid.TILE * i, y=probegrid.TILE * (j + ny * k))

    def bind(self) -> None:
        """Put the textures on :data:`PROBE_GRID_UNITS`; the visibility unit holds none where the grid has no records."""
        if self.coefficients is not None:
            self.coefficients.bind(PROBE_GRID_UNITS[0])
        if self.visibility is not None:
            self.visibility.bind(PROBE_GRID_UNITS[1])
        else:
            resources.bind_texture(TextureKind.TEXTURE_2D, 0, PROBE_GRID_UNITS[1])
        resources.select_texture_unit(0)

    def release_textures(self) -> None:
        """Delete the two textures."""
        for name in ('coefficients', 'visibility'):
            held = getattr(self, name)
            setattr(self, name, None)
            if held is not None:
                held.delete()

    def release(self) -> None:
        """Delete the textures; the next :meth:`ensure` makes them again."""
        try:
            self.release_textures()
        except Exception as err:     # pragma: no cover - teardown after the context
            log.debug('probe grid texture teardown: %s', err)
        self._node, self._version, self._shape = None, -1, None


class ProbeGridMixin(PassResources):
    """A pass's once-a-frame choice of its probe grid, and the handing of it to the lit program."""

    #: What the pass the mixin is part of provides: the scene, its paths by node class, and the lit program.
    scene: Any
    paths: Any
    shader_program: Any
    _frameCamera: Any
    requestMirrorProbe: Any
    captureBatch: int
    captureNear: Optional[float]
    _askForFrame: Any
    frameAnswer: Any
    _probeGridTextures: Optional[ProbeGridTextures] = None
    #: Whether the frame has a grid the program is told about: the lit program parts a frame needs.
    _probeGridActive = False

    def disposeResources(self) -> None:
        """Release the grid's textures."""
        let_go(self, '_probeGridTextures')
        self._sceneGrid = self._sceneGridPath = None
        super().disposeResources()

    #: The grid laid over the scene where it has none of its own, and the path generation and path it was found for.
    _sceneGrid: Optional[scenegrid.SceneGrid] = None
    _sceneGridPath: Optional[tuple[Any, Sequence[Any]]] = None

    def probeGridPaths(self) -> Sequence[Any]:
        """The paths of the grids the frame may be lit from: the scene's, or, where it has none and ``sceneProbeGrid`` is on, the grid
        the pass lays over the scene's box (:mod:`~OpenGLContext.passes.scenegrid`), whose box is measured again when a node is
        added or removed."""
        paths = self.paths.get(lightprobegrid.LightProbeGrid)
        if paths or not self.frameAnswer('sceneProbeGrid', lambda: renderoptions.option_flag(self, 'sceneProbeGrid')):
            return paths or ()
        generation = getattr(self, '_pathGeneration', None)
        held = self._sceneGridPath
        if held is not None and held[0] == generation:
            return held[1]
        if self._sceneGrid is None:
            self._sceneGrid = scenegrid.SceneGrid()
        scene = self.scene
        node = self._sceneGrid.grid_for(boundingBox(getattr(scene, 'children', None) or ()) if scene is not None else None)
        found: Sequence[Any] = () if node is None else [nodepath.NodePath((node,))]
        if held is not None and node is not None and held[1] and held[1][0][-1] is node:
            found = held[1]
        self._sceneGridPath = (generation, found)
        return found

    def currentProbeGrid(self) -> Optional[tuple[Any, lightprobegrid.LightProbeGrid]]:
        """The ``(path, node)`` of the grid this frame is lit from, or None.

        None where the context's ``probeGrid`` option is off.
        """
        if not renderoptions.option_flag(self, 'probeGrid'):
            return None
        paths = self.probeGridPaths()
        if not paths:
            return None
        eye = None
        platform = getattr(self, 'viewPlatform', None)
        if platform is not None and getattr(platform, 'position', None) is not None:
            eye = platform.position
        return lightprobegrid.bound_grid(paths, eye)

    #: Each recaptured grid's updater and the captures it is waiting for.
    _probeUpdaters: Optional[dict[Any, tuple[probegridbake.ProbeUpdater, list[tuple[int, Any]]]]] = None
    #: The most captures a frame serves for the grids it keeps fresh.
    _probeGridLimit = 1

    def probeGridCaptureLimit(self) -> int:
        """How many probe captures a frame may serve: one, or as many as a recaptured grid or a bake asks for a frame."""
        return max(self._probeGridLimit, int(self.captureBatch))

    def updateProbeGrids(self, frames: Sequence[Any]) -> None:
        """Take the captures of last frame into the grids that are kept fresh, and ask for this frame's.

        A grid with ``probesPerFrame`` above 0 has that many probes captured a frame, nearest to the camera
        and the scene's point and spot lights first. The captures are served by this frame's
        :meth:`~OpenGLContext.passes.zonepass.ZonesMixin.renderZoneProbes`, so a probe is lit as the
        frame before this one left the grid; asking again for the next frame keeps the draw going.
        """
        found = self.recapturedGrids()
        updaters = self._probeUpdaters
        if not found and not updaters:
            return
        if updaters is None:
            updaters = self._probeUpdaters = {}
        for stale in [node for node in updaters if node not in {entry[1] for entry in found}]:
            del updaters[stale]
        self._probeGridLimit = 1
        camera = self._frameCamera(frames)
        if camera is None:
            return
        lights = self.lightPositions()
        world = self.probeWorld()
        cost, self._probeServeCost = self._probeServeCost, None
        # A settled capture waits for the grid, and the frame rate it waits at is no one's to keep.
        settling = bool(getattr(getattr(self, 'context', None), 'settlingCapture', False))
        for path, node in found:
            per_frame = int(node.probesPerFrame)
            positions = world_positions(node, path.transformMatrix())
            held = updaters.get(node)
            if held is None or not held[0].matches(node, per_frame, positions):
                buried = probegridbake.buried_in(self.scene, positions, probegridbake.capture_distance(node))
                held = updaters[node] = (probegridbake.ProbeUpdater(node, per_frame, positions, buried), [])
            updater, waiting = held
            updater.budgeted = node is self._ownGridNode() and not settling
            updater.observe(world)
            if cost is not None:
                updater.note_cost(cost)
            for index, request in [entry for entry in waiting if entry[1].settled]:
                waiting.remove((index, request))
                if request.faces is not None and request.depth is not None:
                    coefficients, tile = probegrid.bake_capture(
                        request.faces, probegrid.depth_to_distance(
                            request.depth.stacked(), request.depth.near, request.depth.far,
                            probegridbake.capture_distance(node)))
                    updater.arrived(index, coefficients, tile)
            updater.commit()
            if not waiting:
                for index in updater.wanted(camera, lights):
                    point = positions[index]
                    waiting.append((index, self.requestMirrorProbe(point, probegridbake.SIZE, depth=True, faces_per_serve=updater.faces_per_frame,
                                                                   glow_cutoff=self.probeGlowCutoff())))
                self._probeGridLimit = max(self._probeGridLimit, len(waiting))
            if not updater.holding:
                self._askForFrame()

    def _ownGridNode(self) -> Any:
        """The grid the pass lays over the scene itself (``sceneProbeGrid``), whose captures :data:`~OpenGLContext.passes.probegridbake.CAPTURE_BUDGET` limits; None without one"""
        held = self._sceneGrid
        return None if held is None else held.node

    _probeWorldMoves = 0
    #: The seconds a capture took in the last frame that drew some, until a grid's updater takes it.
    _probeServeCost: Optional[float] = None

    def probeWorld(self) -> tuple[Any, ...]:
        """What the probes light, as a value that differs when it may have changed: the paths drawn, the states of the shapes, the lights'
        places, the glow the captures leave out and whether any path moved since the walk of the last frame. A light's colour or a mesh
        deformed in place is not in it."""
        walk = getattr(self, '_walk', None)
        if walk is None or walk.moved():
            self._probeWorldMoves += 1
        return (getattr(self, '_pathGeneration', None), shapestate.generation(), self._probeWorldMoves,
                tuple(tuple(map(float, where)) for where in self.lightPositions()), self.probeGlowCutoff())

    def probeGlowCutoff(self) -> float:
        """The glow a probe grid's captures leave out: the ``emissiveLights`` threshold, whose shapes have lights of their own that light
        their surroundings directly; 0 with the option off."""
        return glowlights.lamp_threshold(getattr(self, 'context', None))

    def probeGridFramesToSettle(self) -> int:
        """The most frames any grid kept fresh by captures wants before its light has settled (:meth:`ProbeUpdater.frames_to_settle
        <OpenGLContext.passes.probegridbake.ProbeUpdater.frames_to_settle>`), 1 for a grid none has been asked of yet; 0 with none."""
        updaters = self._probeUpdaters or {}
        wanted = 0
        for _path, node in self.recapturedGrids():
            held = updaters.get(node)
            wanted = max(wanted, held[0].frames_to_settle() if held is not None else 1)
        return wanted

    def recapturedGrids(self) -> list[tuple[Any, lightprobegrid.LightProbeGrid]]:
        """The ``(path, node)`` of each grid kept fresh by captures: ``probesPerFrame`` above 0, with the option on."""
        if not renderoptions.option_flag(self, 'probeGrid'):
            return []
        return [(path, path[-1]) for path in self.probeGridPaths()
                if not getattr(path, 'broken', False) and path[-1].enabled and int(path[-1].probesPerFrame) > 0]

    def lightPositions(self) -> list[Any]:
        """Where the scene's point and spot lights are in the world, for the probes nearest them to be captured first."""
        from OpenGLContext.scenegraph.light import PointLight, SpotLight
        found = []
        for path in self.paths.get(nodetypes.Light, ()):
            if getattr(path, 'broken', False) or not isinstance(path[-1], (PointLight, SpotLight)):
                continue
            location = getattr(path[-1], 'location', None)
            if location is not None:
                found.append((np.append(np.asarray(location, dtype='d')[:3], 1.0) @ np.asarray(path.transformMatrix(), dtype='d'))[:3])
        return found

    def setupProbeGrid(self) -> None:
        """Choose the frame's grid, put its textures on their units and tell the lit program about it."""
        apply = getattr(self.shader_program, 'set_probe_grid', None)
        if apply is None:
            return
        found = self.currentProbeGrid()
        if found is not None and not units_available():
            found = None
        textures = self._probeGridTextures
        if found is not None:
            if textures is None:
                textures = self._probeGridTextures = ProbeGridTextures()
            if not textures.ensure(found[1]):
                found = None
        self._probeGridActive = found is not None
        if found is None or textures is None:
            apply(None)
            return
        textures.bind()
        apply(frame_grid(found[1], found[0].transformMatrix()))
