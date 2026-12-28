"""The render pass's side of a LightProbeGrid: which grid a frame uses, its textures and its uniforms.

A frame is lit from the filled :class:`~OpenGLContext.scenegraph.lightprobegrid.LightProbeGrid` of the scene whose box
holds the camera, or is nearest it, while the context's ``gi.probeGrid`` option is on. What is chosen, and what the
shader is told about it, is :mod:`~OpenGLContext.passes.probegridstate`'s, with no GL; :class:`ProbeGridTextures` holds
the two textures the lookup reads (the coefficients as a 3D texture, the visibility records as a 2D atlas) and writes
only the probes a node says changed; :class:`ProbeGridMixin` is the pass's once-a-frame step.
``shaders/_probegrid_inc.glsl`` reads them.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.passes import glowlights, probegrid, probegridbake, shapestate
from OpenGLContext.passes.probegridstate import GridFrame, ProbeGridState, frame_grid, light_positions, world_positions
from OpenGLContext.passes.disposal import PassResources, let_go
from OpenGLContext.render import resources
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import (
    FilterMode, MipmapMode, SamplerDescription, TextureDescription, TextureDimension, TextureFormat, TextureKind,
    TextureUsage, WrapMode,
)
from OpenGLContext.render.resources import TextureObject
from OpenGLContext.scenegraph import lightprobegrid
from OpenGLContext.scenegraph.boundingvolume import boundingBox
from OpenGLContext.passes.layerguard import LayerGuard
from OpenGLContext.strictfailures import release_or_log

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
        #: Switches the grid off where the driver will not take its textures.
        self._guard = LayerGuard('light-probe grid', off=self.release, logger=log)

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
        self._guard.run(self._upload, node, layout, stored, changed)
        if self._guard.failed:
            return False
        self._node, self._version, self._shape = node, node.version, shape
        return True

    def _upload(self, node: lightprobegrid.LightProbeGrid, layout: probegrid.ProbeLayout,
                stored: np.ndarray, changed: Optional[np.ndarray]) -> None:
        """Make the textures, or write into them the probes ``changed`` names."""
        if changed is None or self.coefficients is None:
            self._upload_all(node, layout, stored)
        else:
            self._upload_probes(node, layout, stored, changed)

    def _upload_all(self, node: lightprobegrid.LightProbeGrid, layout: probegrid.ProbeLayout,
                    stored: np.ndarray) -> None:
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
        """Put the textures on :data:`PROBE_GRID_UNITS`; the visibility unit holds none where the grid has no records.
        """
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
        release_or_log('the probe grid textures', self.release_textures)
        self._node, self._version, self._shape = None, -1, None


class ProbeGridMixin(PassResources):
    """A pass's once-a-frame choice of its probe grid, and the handing of it to the lit program.

    What is chosen and captured is :class:`~OpenGLContext.passes.probegridstate.ProbeGridState`'s; the mixin gives it
    what it asks of the pass and makes the textures.
    """

    #: What the pass the mixin is part of provides: the scene, its paths by node class, and the lit program.
    scene: Any
    paths: Any
    shader_program: Any
    zoneStage: Any
    captureBatch: int
    captureNear: Optional[float]
    frameAnswer: Any
    _probeGridTextures: Optional[ProbeGridTextures] = None
    #: Whether the frame has a grid the program is told about: the lit program parts a frame needs.
    _probeGridActive = False
    _probeGrids: Optional[ProbeGridState] = None
    #: The seconds a capture took in the last frame that drew some, until the grids take it.
    _probeServeCost: Optional[float] = None

    @property
    def probeGrids(self) -> ProbeGridState:
        """The grids this pass keeps from frame to frame."""
        if self._probeGrids is None:
            self._probeGrids = ProbeGridState()
        return self._probeGrids

    def disposeResources(self) -> None:
        """Release the grid's textures."""
        let_go(self, '_probeGridTextures')
        if self._probeGrids is not None:
            self._probeGrids.clear()
        super().disposeResources()

    def probeGridPaths(self) -> Sequence[Any]:
        """The paths of the grids the frame may be lit from (:meth:`ProbeGridState.paths
        <OpenGLContext.passes.probegridstate.ProbeGridState.paths>`)."""
        declared = self.probeGrids.declared_paths(self.paths)
        if declared:
            return declared
        lay = self.frameAnswer('sceneProbeGrid', lambda: renderoptions.option_flag(self, 'gi.sceneProbeGrid'))
        return self.probeGrids.paths(declared, lay, getattr(self, '_pathGeneration', None), self._sceneBounds)

    def _sceneBounds(self) -> Any:
        """The box of the scene's children, or None without a scene."""
        scene = self.scene
        return None if scene is None else boundingBox(getattr(scene, 'children', None) or ())

    def currentProbeGrid(self) -> Optional[tuple[Any, lightprobegrid.LightProbeGrid]]:
        """The ``(path, node)`` of the grid this frame is lit from, or None.

        None where the context's ``gi.probeGrid`` option is off.
        """
        if not renderoptions.option_flag(self, 'gi.probeGrid'):
            return None
        eye = None
        platform = getattr(self, 'viewPlatform', None)
        if platform is not None and getattr(platform, 'position', None) is not None:
            eye = platform.position
        return self.probeGrids.current(self.probeGridPaths(), eye)

    def probeGridCaptureLimit(self) -> int:
        """How many probe captures a frame may serve: one, or as many as a recaptured grid or a bake asks for a frame.
        """
        return max(self.probeGrids.capture_limit, int(self.captureBatch))

    def updateProbeGrids(self, frames: Sequence[Any]) -> None:
        """Take the captures of last frame into the grids that are kept fresh, and ask for this frame's.

        A grid with ``probesPerFrame`` above 0 has that many probes captured a frame, nearest to the camera
        and the scene's point and spot lights first. The captures are served by this frame's
        :meth:`~OpenGLContext.passes.zonepass.ZonesMixin.renderZoneProbes`, so a probe is lit as the
        frame before this one left the grid; asking again for the next frame keeps the draw going.
        """
        found = self.recapturedGrids()
        grids = self.probeGrids
        if not found and not grids.updaters:
            return
        cost, self._probeServeCost = self._probeServeCost, None
        if cost is not None:
            grids.note_cost(cost)
        camera = self.zoneStage.frameCamera(frames)
        # A settled capture waits for the grid, and the frame rate it waits at is no one's to keep.
        settling = bool(getattr(getattr(self, 'context', None), 'settlingCapture', False))
        cutoff = self.probeGlowCutoff()
        wants = grids.update(
            found, camera, self.lightPositions() if camera is not None else (),
            None if camera is None else self.probeWorld(), settling=settling,
            buried=lambda positions, reach: probegridbake.buried_in(self.scene, positions, reach),
            request=lambda point, faces: self.zoneStage.requestMirrorProbe(
                point, probegridbake.SIZE, depth=True, faces_per_serve=faces, glow_cutoff=cutoff))
        if wants:
            self.zoneStage.askForFrame()

    def probeWorld(self) -> tuple[Any, ...]:
        """What the probes light, as a value that differs when it may have changed (:meth:`ProbeGridState.world
        <OpenGLContext.passes.probegridstate.ProbeGridState.world>`)."""
        walker = getattr(self, '_sceneWalk', None)
        walk = None if walker is None else walker.memo
        uploads = getattr(self, '_uploads', None)
        return self.probeGrids.world(getattr(self, '_pathGeneration', None), shapestate.generation(),
                                     walk is None or walk.moved(), self.lightPositions(), self.probeGlowCutoff(),
                                     0 if uploads is None else uploads.deferred)

    def probeGlowCutoff(self) -> float:
        """The glow a probe grid's captures leave out: the ``lights.emissive`` threshold, whose shapes have lights of
        their own that light their surroundings directly; 0 with the option off."""
        return glowlights.lamp_threshold(getattr(self, 'context', None))

    def probeGridFramesToSettle(self) -> int:
        """The most frames any grid kept fresh by captures wants before its light has settled; 0 with none."""
        return self.probeGrids.frames_to_settle(self.recapturedGrids())

    def recapturedGrids(self) -> list[tuple[Any, lightprobegrid.LightProbeGrid]]:
        """The ``(path, node)`` of each grid kept fresh by captures: ``probesPerFrame`` above 0, with the option on."""
        if not renderoptions.option_flag(self, 'gi.probeGrid'):
            return []
        return self.probeGrids.recaptured(self.probeGridPaths())

    def lightPositions(self) -> list[Any]:
        """Where the scene's point and spot lights are in the world, for the probes nearest them to be captured first.
        """
        return light_positions(self.probeGrids.declared_lights(self.paths))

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
