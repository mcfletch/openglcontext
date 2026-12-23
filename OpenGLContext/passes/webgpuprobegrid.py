"""A light-probe grid on a render device: the block and buffer the lit surface reads it from.

:class:`GridBuffers` holds the block that says where the grid is and one storage buffer of the probes, the two bindings of
:func:`layouts` that ``shaders/slang/_lit_probegrid.slang`` declares.  A storage buffer takes no sampled texture of a
stage, which the lit surface has few of to spare on a device that binds 16.  The buffer is made where the node or its
counts change, and only the probes a node says changed are written, as
:class:`~OpenGLContext.passes.probegridpass.ProbeGridTextures` does for GL.

A probe is :data:`PROBE_ROWS` rows of four floats: its nine coefficients, then its visibility tile row by row, two texels
a row.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.passes import probegrid
from OpenGLContext.passes.probegridstate import GridFrame, ProbeGridState, frame_grid
from OpenGLContext.render.device import BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, Device, ShaderStages
from OpenGLContext.scenegraph import lightprobegrid
from OpenGLContext.scenegraph.boundingvolume import boundingBox

log = logging.getLogger(__name__)

__all__ = ['BINDINGS', 'GRID_BYTES', 'PROBE_ROWS', 'DeviceProbeGrid', 'GridBuffers', 'grid_block', 'layouts', 'probe_rows']

#: The binding numbers of the block and the probes.
BINDINGS = (9, 10)
#: The bytes of the shader's ``ProbeGrid``: five ``float4``.
GRID_BYTES = 80
#: The rows of one probe: the coefficients, and the visibility tile's 64 texels two to a row.
PROBE_ROWS = 9 + probegrid.TILE * probegrid.TILE // 2
_STRIDE = PROBE_ROWS * 16


def layouts() -> tuple[BindingLayout, BindingLayout]:
    """The bind group layout entries of the grid, in the group the lit surface reads its environment from."""
    block, probes = BINDINGS
    return (BindingLayout(block, BindingKind.UNIFORM, ShaderStages.FRAGMENT),
            BindingLayout(probes, BindingKind.STORAGE, ShaderStages.FRAGMENT))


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


def probe_rows(coefficients: np.ndarray, tiles: Optional[np.ndarray]) -> np.ndarray:
    """The buffer's rows of the probes of ``coefficients`` ``(n, 9, 3)`` and, where given, ``tiles`` ``(n, 8, 8, 2)``."""
    count = len(coefficients)
    rows = np.zeros((count, PROBE_ROWS, 4), np.float32)
    rows[:, :9, :3] = coefficients
    if tiles is not None:
        rows[:, 9:] = np.asarray(tiles, np.float32).reshape(count, PROBE_ROWS - 9, 4)
    return rows


class DeviceProbeGrid:
    """A device pass's light-probe grid from frame to frame: which grid lights the frame, and its data on the device."""

    def __init__(self, device: Device) -> None:
        self.state = ProbeGridState()
        self.buffers = GridBuffers(device)

    def place(self, context: Any, scene: Any, declared: Sequence[Any], generation: Any, *, off: bool) -> None:
        """Choose the frame's grid and write it for the lit surface to read.

        ``declared`` are the paths of the scene's own grids and ``generation`` what counts the changes to the scene's structure.
        The grid is the scene's, or the one ``sceneProbeGrid`` lays over its box.  ``off`` is a frame whose bounce light is
        found another way; it, like the ``probeGrid`` option switched off, places no grid.
        """
        found = None
        if not off and renderoptions.option_flag(context, 'probeGrid'):
            paths = self.state.paths(
                declared, not declared and renderoptions.option_flag(context, 'sceneProbeGrid'), generation,
                lambda: None if scene is None else boundingBox(getattr(scene, 'children', None) or ()))
            platform = context.getViewPlatform()
            found = self.state.current(paths, getattr(platform, 'position', None))
        if found is not None and not self.buffers.ensure(found[1]):
            found = None
        self.buffers.place(None if found is None else frame_grid(found[1], found[0].transformMatrix()))


class GridBuffers:
    """The grid's data on one device.

    :attr:`generation` moves where a buffer was made or released, which is when a bind group holding :meth:`bindings`
    has to be made again.
    """

    def __init__(self, device: Device) -> None:
        self.device = device
        self.probes: Optional[Buffer] = None
        self.generation = 0
        self._block: Optional[Buffer] = None
        self._placed = b''
        self._blank: Optional[Buffer] = None
        self._node: Any = None
        self._version = -1
        self._shape: Optional[tuple[Any, ...]] = None

    def ensure(self, node: lightprobegrid.LightProbeGrid) -> bool:
        """Have the buffer hold ``node``'s data; False where it has none or the device cannot make it."""
        shape = (node.counts, node.visibility_tiles is not None)
        if node is self._node and node.version == self._version and shape == self._shape:
            return True
        stored = node.coefficients
        if stored is None:
            return False
        changed = None if node is not self._node or shape != self._shape else node.changes_since(self._version)
        tiles = node.visibility_tiles
        try:
            if changed is None or self.probes is None:
                self.release_buffers()
                self.probes = self.device.create_buffer(BufferUsage.STORAGE | BufferUsage.COPY_DST,
                                                        data=probe_rows(stored, tiles).tobytes())
                self.generation += 1
            else:
                for probe in changed:
                    rows = probe_rows(stored[probe:probe + 1], None if tiles is None else tiles[probe:probe + 1])
                    self.probes.write(rows.tobytes(), offset=int(probe) * _STRIDE)
        except Exception:  # noqa: BLE001 a buffer that cannot be made leaves the frame lit by the environment
            log.exception('the light-probe grid buffer was not made; the grid is not used')
            self.release()
            return False
        self._node, self._version, self._shape = node, node.version, shape
        return True

    def place(self, frame: Optional[GridFrame]) -> None:
        """Write the block: where the frame's grid is, or that there is none."""
        data = grid_block(frame)
        if self._block is None:
            self._block = self.device.create_buffer(BufferUsage.UNIFORM | BufferUsage.COPY_DST, data=data)
            self.generation += 1
        elif data != self._placed:
            self._block.write(data)
        self._placed = data

    def bindings(self) -> list[Any]:
        """The bindings of :func:`layouts`: the block, and the probes or a stand-in of one probe where there are none."""
        if self._block is None:
            self.place(None)
        if self._blank is None:
            self._blank = self.device.create_buffer(BufferUsage.STORAGE, size=_STRIDE)
        block, probes = BINDINGS
        assert self._block is not None
        return [BufferBinding(block, self._block), BufferBinding(probes, self.probes or self._blank)]

    def release_buffers(self) -> None:
        """Let go of the probes' buffer."""
        if self.probes is not None:
            self.probes = None
            self.generation += 1

    def release(self) -> None:
        """Let go of the probes; the next :meth:`ensure` uploads them again."""
        self.release_buffers()
        self._node, self._version, self._shape = None, -1, None
