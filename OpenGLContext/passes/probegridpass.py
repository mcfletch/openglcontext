"""The render pass's side of a LightProbeGrid: which grid a frame uses, its textures and its uniforms.

A frame is lit from the first filled :class:`~OpenGLContext.scenegraph.lightprobegrid.LightProbeGrid` in
the scene while the context's ``probeGrid`` option is on. :func:`frame_grid` is what the shader is told
about it, with no GL; :class:`ProbeGridTextures` holds the two textures the lookup reads (the coefficients
as a 3D texture, the visibility records as a 2D atlas) and writes only the probes a node says changed;
:class:`ProbeGridMixin` is the pass's once-a-frame step. ``shaders/_probegrid_inc.glsl`` reads them.
"""
from __future__ import annotations

import logging
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.passes import probegrid
from OpenGLContext.passes.disposal import PassResources, let_go
from OpenGLContext.render import resources
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import (
    FilterMode, MipmapMode, SamplerDescription, TextureDescription, TextureDimension, TextureFormat, TextureKind,
    TextureUsage, WrapMode,
)
from OpenGLContext.render.resources import TextureObject
from OpenGLContext.scenegraph import lightprobegrid

log = logging.getLogger(__name__)

__all__ = ['PROBE_GRID_UNITS', 'GridFrame', 'ProbeGridMixin', 'ProbeGridTextures', 'frame_grid', 'units_available']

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

    #: What the pass the mixin is part of provides: the scene's paths by node class, and the lit program.
    paths: Any
    shader_program: Any
    _probeGridTextures: Optional[ProbeGridTextures] = None
    #: Whether the frame has a grid the program is told about: the lit program parts a frame needs.
    _probeGridActive = False

    def disposeResources(self) -> None:
        """Release the grid's textures."""
        let_go(self, '_probeGridTextures')
        super().disposeResources()

    def currentProbeGrid(self) -> Optional[tuple[Any, lightprobegrid.LightProbeGrid]]:
        """The ``(path, node)`` of the grid this frame is lit from, or None.

        None where the context's ``probeGrid`` option is off.
        """
        if not renderoptions.flag(self, 'probeGrid', renderoptions.env_flag_once('OPENGLCONTEXT_PROBE_GRID', True)):
            return None
        return lightprobegrid.bound_grid(self.paths.get(lightprobegrid.LightProbeGrid, ()))

    def setupProbeGrid(self) -> None:
        """Choose the frame's grid, put its textures on their units and tell the lit program about it."""
        apply = getattr(self.shader_program, 'set_probe_grid', None)
        if apply is None:
            return
        found = self.currentProbeGrid() if units_available() else None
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
