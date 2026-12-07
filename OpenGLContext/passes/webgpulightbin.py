"""Tile lists made on the device: the lights of a view binned into the tiles they reach by a compute pass, in place of by :func:`~OpenGLContext.passes.webgpulights.bin_rows`.

A view whose lights are binned here is a :class:`~OpenGLContext.passes.webgpulights.ViewLights` with ``on_device`` set: its rows carry each
light's reach, and its place in the tile buffer (:class:`~OpenGLContext.passes.webgpulightstore.LightStore`) is reserved and left empty.
:class:`LightBin` records two dispatches of ``shaders/slang/light_bin.slang`` for each such view, one that clears the view's counter and one
with a thread for each tile, which counts the lights that reach it, takes that many words of the lists from the counter and writes them.  The
host's cost is the lights' reaches, which is the number of lights, and not their number times the number of tiles.  A light is listed in the tiles of
the rectangle its eye-space box covers, as the host's lists have it, and the lights of a tile are in the order of the light buffer.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Optional

import numpy as np

from OpenGLContext.passes import webgpuscene
from OpenGLContext.passes.webgpulights import DeviceTiles
from OpenGLContext.render import slang
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, ComputePipelineDescription, Device, Frame, Pipeline, ShaderStages,
)

__all__ = ['BLOCK_BYTES', 'GROUP_SIZE', 'LightBin', 'block_of', 'supported']

#: The bytes of the shader's ``BinView`` block: five vectors.
BLOCK_BYTES = 5 * 16
#: The tiles across and down a work group covers.
GROUP_SIZE = 8
_COMPUTE = ShaderStages.COMPUTE
_GROUP = (BindingLayout(0, BindingKind.UNIFORM, _COMPUTE), BindingLayout(1, BindingKind.STORAGE, _COMPUTE),
          BindingLayout(2, BindingKind.STORAGE_READ_WRITE, _COMPUTE))


def supported(device: Device) -> bool:
    """Whether ``device`` bins lights on itself: its shaders are SPIR-V compute shaders."""
    return device.shader_language == 'spirv'


def block_of(first: int, lights: int, tiles: DeviceTiles, base: int) -> bytes:
    """The shader's ``BinView`` block of a view whose ``lights`` start at light ``first`` and whose words start at ``base`` of the tile buffer."""
    return (np.array([first, lights, tiles.grid[0], tiles.grid[1]], np.uint32).tobytes()
            + np.array(tiles.area, np.float32).tobytes()
            + np.array(tiles.clip[:4], np.float32).tobytes()
            + np.array([*tiles.clip[4:6], tiles.clip[6], tiles.capacity], np.float32).tobytes()
            + np.array([base, 0, 0, 0], np.uint32).tobytes())


class LightBin:
    """The compute passes that make the tile lists of a frame's views."""

    def __init__(self, device: Device) -> None:
        self._device = device
        self._pipelines: Optional[tuple[Pipeline, Pipeline]] = None
        self._blocks: list[Buffer] = []
        self._groups: dict[tuple[object, ...], BindGroup] = {}

    def _compiled(self) -> tuple[Pipeline, Pipeline]:
        if self._pipelines is None:
            program = slang.module_program
            self._pipelines = tuple(  # type: ignore[assignment]  # a pair
                self._device.create_compute_pipeline(ComputePipelineDescription(program(self._device, 'light_bin', compute=entry), (_GROUP,)))
                for entry in ('clear_counter', 'bin_lights'))
        return self._pipelines

    def run(self, frame: Frame, views: Sequence[tuple[DeviceTiles, int, int, int]], lights: Buffer, tiles: Buffer) -> None:
        """Record the passes for ``views``, each ``(tiles, first light, lights, first word)``: the view's lists in the tile buffer ``tiles``, made from the light buffer ``lights``."""
        if not views:
            return
        clear, bin_lights = self._compiled()
        while len(self._blocks) < len(views):
            self._blocks.append(self._device.create_buffer(BufferUsage.UNIFORM, BLOCK_BYTES))
        for number, (shape, first, count, base) in enumerate(views):
            block = self._blocks[number]
            block.write(block_of(first, count, shape, base))
            key = (block, lights, tiles)
            group = self._groups.get(key)
            if group is None:
                if len(self._groups) > 16:
                    self._groups.clear()
                group = self._groups[key] = self._device.create_bind_group(bin_lights, 0, [
                    BufferBinding(0, block, size=BLOCK_BYTES), BufferBinding(1, lights), BufferBinding(2, tiles)])
            with frame.compute_pass() as encoder:
                encoder.set_pipeline(clear)
                encoder.set_bind_group(0, group)
                encoder.dispatch(1, 1, 1)
            with frame.compute_pass() as encoder:
                encoder.set_pipeline(bin_lights)
                encoder.set_bind_group(0, group)
                encoder.dispatch((shape.grid[0] + GROUP_SIZE - 1) // GROUP_SIZE, (shape.grid[1] + GROUP_SIZE - 1) // GROUP_SIZE, 1)

    def release(self) -> None:
        """Forget the bind groups, which hold the buffers they were made for."""
        self._groups.clear()
