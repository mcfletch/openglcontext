"""A light-probe grid on a render device: the block and textures the lit surface reads it from.

:class:`GridTextures` holds the coefficients as a 3D texture, the visibility records as a 2D atlas and the block that says
where the grid is, the three bindings of :func:`layouts` that ``shaders/slang/_lit_probegrid.slang`` declares. It makes the
textures where the node or its counts change and writes only the probes a node says changed, as
:class:`~OpenGLContext.passes.probegridpass.ProbeGridTextures` does for GL.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

import numpy as np

from OpenGLContext.passes import probegrid
from OpenGLContext.passes.probegridstate import GridFrame
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, Device, ShaderStages, Texture, TextureBinding,
    TextureFormat, TextureUsage,
)
from OpenGLContext.scenegraph import lightprobegrid

log = logging.getLogger(__name__)

__all__ = ['BINDINGS', 'GRID_BYTES', 'GridTextures', 'grid_block', 'layouts']

#: The binding numbers of the block, the coefficient volume and the visibility atlas.
BINDINGS = (9, 10, 11)
#: The bytes of the shader's ``ProbeGrid``: five ``float4``.
GRID_BYTES = 80

#: WebGPU has no three-channel formats, so a coefficient is a texel of four.
VOLUME_FORMAT = TextureFormat.RGBA16_FLOAT
ATLAS_FORMAT = TextureFormat.RG16_FLOAT
_USAGE = TextureUsage.SAMPLED | TextureUsage.COPY_DST


def layouts() -> tuple[BindingLayout, BindingLayout, BindingLayout]:
    """The bind group layout entries of the grid, in the group the lit surface reads its environment from."""
    block, volume, atlas = BINDINGS
    return (BindingLayout(block, BindingKind.UNIFORM, ShaderStages.FRAGMENT),
            BindingLayout(volume, BindingKind.TEXTURE_3D, ShaderStages.FRAGMENT),
            BindingLayout(atlas, BindingKind.TEXTURE, ShaderStages.FRAGMENT))


def grid_block(frame: Optional[GridFrame]) -> bytes:
    """The shader's ``ProbeGrid`` for ``frame``; None is a frame with no grid."""
    rows = np.zeros((5, 4), np.float32)
    if frame is not None:
        rows[0] = (*frame.counts, float(frame.tetrahedral))
        rows[1] = (*frame.minimum, float(frame.visibility))
        rows[2] = (*frame.spacing, frame.fade)
        rows[3] = (*frame.box_minimum, frame.bias)
        rows[4] = (*frame.box_maximum, frame.intensity)
    return rows.tobytes()


class GridTextures:
    """The grid's data on one device.

    :attr:`generation` moves where a texture was made or released, which is when a bind group holding
    :meth:`bindings` has to be made again.
    """

    def __init__(self, device: Device) -> None:
        self.device = device
        self.volume: Optional[Texture] = None
        self.visibility: Optional[Texture] = None
        self.generation = 0
        self._block: Optional[Buffer] = None
        self._placed = b''
        self._blank: Optional[tuple[Texture, Texture]] = None
        self._node: Any = None
        self._version = -1
        self._shape: Optional[tuple[Any, ...]] = None

    def ensure(self, node: lightprobegrid.LightProbeGrid) -> bool:
        """Have the textures hold ``node``'s data; False where it has none or the device cannot make them."""
        shape = (node.counts, node.visibility_tiles is not None)
        if node is self._node and node.version == self._version and shape == self._shape:
            return True
        stored = node.coefficients
        if stored is None:
            return False
        layout = node.layout
        changed = None if node is not self._node or shape != self._shape else node.changes_since(self._version)
        try:
            if changed is None or self.volume is None:
                self._upload_all(node, layout, stored)
            else:
                self._upload_probes(node, layout, stored, changed)
        except Exception:  # noqa: BLE001 textures that cannot be made leave the frame lit by the environment
            log.exception('the light-probe grid textures were not made; the grid is not used')
            self.release()
            return False
        self._node, self._version, self._shape = node, node.version, shape
        return True

    def _upload_all(self, node: lightprobegrid.LightProbeGrid, layout: probegrid.ProbeLayout, stored: np.ndarray) -> None:
        nx, ny, nz = layout.counts
        self.release_textures()
        slices = _four(probegrid.sh_volume(layout, stored))
        volume = self.device.create_texture(nx, ny, VOLUME_FORMAT, _USAGE, depth=9 * nz)
        for index, texels in enumerate(slices):
            volume.write(texels, layer=index)
        self.volume = volume
        tiles = node.visibility_tiles
        if tiles is None:
            return
        atlas = self.device.create_texture(nx * probegrid.TILE, ny * nz * probegrid.TILE, ATLAS_FORMAT, _USAGE)
        atlas.write(probegrid.visibility_atlas(layout, tiles))
        self.visibility = atlas

    def _upload_probes(self, node: lightprobegrid.LightProbeGrid, layout: probegrid.ProbeLayout,
                       stored: np.ndarray, changed: np.ndarray) -> None:
        nx, ny, _nz = layout.counts
        assert self.volume is not None
        tiles = node.visibility_tiles
        for probe in changed:
            i, j, k = int(probe) % nx, int(probe) // nx % ny, int(probe) // (nx * ny)
            texels = _four(stored[probe].astype('e').reshape(9, 1, 1, 3))
            for n in range(9):
                self.volume.write(texels[n], x=i, y=j, layer=9 * k + n)
            if tiles is not None and self.visibility is not None:
                self.visibility.write(tiles[probe].astype('e'), x=probegrid.TILE * i, y=probegrid.TILE * (j + ny * k))

    def place(self, frame: Optional[GridFrame]) -> None:
        """Write the block: where the frame's grid is, or that there is none."""
        data = grid_block(frame)
        if self._block is None:
            self._block = self.device.create_buffer(BufferUsage.UNIFORM, data=data)
            self.generation += 1
        elif data != self._placed:
            self._block.write(data)
        self._placed = data

    def bindings(self) -> list[Any]:
        """The bindings of :func:`layouts`: the block, and the textures or one-texel stand-ins where there are none."""
        if self._block is None:
            self.place(None)
        if self._blank is None:
            volume = self.device.create_texture(1, 1, VOLUME_FORMAT, _USAGE, depth=1)
            atlas = self.device.create_texture(1, 1, ATLAS_FORMAT, _USAGE)
            self._blank = (volume, atlas)
        block, volume_at, atlas_at = BINDINGS
        assert self._block is not None
        return [BufferBinding(block, self._block),
                TextureBinding(volume_at, self.volume or self._blank[0]),
                TextureBinding(atlas_at, self.visibility or self._blank[1])]

    def release_textures(self) -> None:
        """Let go of the two textures."""
        if self.volume is not None or self.visibility is not None:
            self.generation += 1
        self.volume = self.visibility = None

    def release(self) -> None:
        """Let go of the textures; the next :meth:`ensure` makes them again."""
        self.release_textures()
        self._node, self._version, self._shape = None, -1, None


def _four(values: np.ndarray) -> np.ndarray:
    """``values`` of three channels as four, the last nought."""
    made = np.zeros(values.shape[:-1] + (4,), values.dtype)
    made[..., :3] = values
    return made
