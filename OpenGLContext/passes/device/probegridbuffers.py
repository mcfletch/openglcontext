"""A light-probe grid on a render device: the block and buffer the lit surface reads it from.

:class:`GridBuffers` holds the block that says where the grid is and one storage buffer of the probes, the two bindings
of :func:`layouts` that ``shaders/slang/_lit_probegrid.slang`` declares.  A storage buffer takes no sampled texture of a
stage, which the lit surface has few of to spare on a device that binds 16.  The buffer is made where the node or its
counts change, and only the probes a node says changed are written, as
:class:`~OpenGLContext.passes.probegridpass.ProbeGridTextures` does for GL.

A probe is :data:`PROBE_ROWS` rows of four floats: its nine coefficients, then its visibility tile row by row, two
texels a row.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.passes import probegrid, probegridbake
from OpenGLContext.passes.device import probecaptures
from OpenGLContext.passes.probegridstate import GridFrame, ProbeGridState, frame_grid, light_positions
from OpenGLContext.render.device import (
    BindingKind,
    BindingLayout,
    Buffer,
    BufferBinding,
    BufferUsage,
    Device,
    ShaderStages,
)
from OpenGLContext.scenegraph import lightprobegrid
from OpenGLContext.scenegraph.boundingvolume import boundingBox
from OpenGLContext.passes.layerguard import LayerGuard

log = logging.getLogger(__name__)

__all__ = ['BINDINGS', 'GRID_BYTES', 'PROBE_ROWS', 'DeviceProbeGrid', 'GridBuffers', 'grid_block', 'layouts',
           'probe_rows']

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
    """The buffer's rows of the probes of ``coefficients`` ``(n, 9, 3)`` and, where given, ``tiles`` ``(n, 8, 8, 2)``.
    """
    count = len(coefficients)
    rows = np.zeros((count, PROBE_ROWS, 4), np.float32)
    rows[:, :9, :3] = coefficients
    if tiles is not None:
        rows[:, 9:] = np.asarray(tiles, np.float32).reshape(count, PROBE_ROWS - 9, 4)
    return rows


class DeviceProbeGrid:
    """A device pass's light-probe grid from frame to frame: which grid lights the frame, its data on the device, and
    the captures that keep it fresh.

    Each frame the pass asks :meth:`paths` for the grids it may be lit from, :meth:`update` to keep the captured ones
    fresh and :meth:`place` to choose the frame's and write it; then it draws the faces :attr:`captures` has due.
    """

    def __init__(self, device: Device) -> None:
        self.device = device
        self.state = ProbeGridState()
        self.buffers = GridBuffers(device)
        self.captures = probecaptures.ProbeCaptures(device)

    def paths(self, context: Any, scene: Any, declared: Sequence[Any], generation: Any, *,
              traced: bool) -> Sequence[Any]:
        """The paths of the grids this frame may be lit from: ``declared``, the scene's own, or the one
        ``gi.sceneProbeGrid`` lays over its box, measured again where ``generation`` (what counts the changes to the
        scene's structure) differs.

        None at all with the ``gi.probeGrid`` option off.  A frame whose bounce light is ``traced`` keeps the scene's
        own grids, which its author stored light in, and has none laid over it.
        """
        if not renderoptions.option_flag(context, 'gi.probeGrid'):
            return ()
        laid = not declared and not traced and renderoptions.option_flag(context, 'gi.sceneProbeGrid')
        return self.state.paths(
            declared, laid, generation,
            lambda: None if scene is None else boundingBox(getattr(scene, 'children', None) or ()))

    def update(self, context: Any, scene: Any, paths: Sequence[Any], *, generation: Any, shape_states: Any, moved: bool,
               lights: Sequence[Any], glow_cutoff: float, deferred: int) -> bool:
        """Take the captures that have been read into the grids of ``paths`` kept fresh, and ask for this frame's;
        whether another frame is wanted.

        ``generation``, ``shape_states``, ``moved``, ``lights`` (their paths), ``glow_cutoff`` and ``deferred`` are what
        the probes light (:meth:`ProbeGridState.world <OpenGLContext.passes.probegridstate.ProbeGridState.world>`).
        """
        state = self.state
        found = state.recaptured(paths)
        if found and not probecaptures.supported(self.device):
            found = []
        for done in self.captures.collect():
            state.note_cost(done.seconds)
        if not found and not state.updaters:
            return False
        platform = context.getViewPlatform()
        position = getattr(platform, 'position', None)
        where = light_positions(lights)
        wants = state.update(
            found, None if position is None else position[:3], where,
            state.world(generation, shape_states, moved, where, glow_cutoff, deferred),
            settling=bool(getattr(context, 'settlingCapture', False)),
            buried=lambda positions, reach: probegridbake.buried_in(scene, positions, reach),
            request=lambda point, faces: self.captures.request(point, faces, glow_cutoff))
        return wants or bool(self.captures.waiting)

    def place(self, context: Any, paths: Sequence[Any]) -> None:
        """Choose the grid of ``paths`` that lights the frame and write it for the lit surface to read."""
        platform = context.getViewPlatform()
        found = self.state.current(paths, getattr(platform, 'position', None))
        if found is not None and not self.buffers.ensure(found[1]):
            found = None
        self.buffers.place(None if found is None else frame_grid(found[1], found[0].transformMatrix()))

    def frames_to_settle(self, paths: Sequence[Any]) -> int:
        """The most frames any grid of ``paths`` kept fresh wants before its light has settled; 0 with none."""
        if not probecaptures.supported(self.device):
            return 0
        return self.state.frames_to_settle(self.state.recaptured(paths))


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
        #: Switches the grid off where the device will not take its buffer.
        self._guard = LayerGuard('light-probe grid', off=self.release, logger=log)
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
        self._guard.run(self._write_probes, stored, tiles, changed)
        if self._guard.failed:
            return False
        self._node, self._version, self._shape = node, node.version, shape
        return True

    def _write_probes(self, stored: np.ndarray, tiles: Optional[np.ndarray], changed: Optional[np.ndarray]) -> None:
        """Make the buffer of ``stored``, or write into it the probes ``changed`` names."""
        if changed is None or self.probes is None:
            self.release_buffers()
            self.probes = self.device.create_buffer(BufferUsage.STORAGE | BufferUsage.COPY_DST,
                                                    data=probe_rows(stored, tiles).tobytes())
            self.generation += 1
        else:
            for probe in changed:
                rows = probe_rows(stored[probe:probe + 1], None if tiles is None else tiles[probe:probe + 1])
                self.probes.write(rows.tobytes(), offset=int(probe) * _STRIDE)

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
        """The bindings of :func:`layouts`: the block, and the probes or a stand-in of one probe where there are none.
        """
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
