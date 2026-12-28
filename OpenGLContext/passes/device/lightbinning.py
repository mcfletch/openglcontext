"""Tile lists made on the device: the lights of a view binned into the tiles they reach by a compute pass, in place of
by :func:`~OpenGLContext.passes.device.lighttiles.bin_rows`.

A view whose lights are binned here is a :class:`~OpenGLContext.passes.device.lighttiles.ViewLights` with ``on_device``
set: its rows carry each light's reach, and its place in the tile buffer
(:class:`~OpenGLContext.passes.device.lightbuffers.LightStore`) is reserved and left empty. :class:`LightBin` records
two dispatches of ``shaders/slang/light_bin.slang`` for each such view, one that clears the view's counter and one with
a work group for each tile, whose 64 lanes test 64 lights at a time, count the lights that reach it, take that many
words of the lists from the counter and write them.  The host's cost is the lights' reaches, which is the number of
lights, and not their number times the number of tiles.  A light is listed in the tiles of the rectangle its eye-space
box covers, as the host's lists have it, and the lights of a tile are in the order of the light buffer.

A view whose opaque depth is drawn before its lights are binned (:meth:`LightBin.run` with ``depth``) has the farthest
surface of each tile found first, by a work group for each tile, and a light whose sphere of reach is wholly behind it
is left out of the tile's list: nothing the tile shows is within its reach.  The lengths then hold, in their high 16
bits, the lights the rectangles alone list, which the choice of whether a pixel's lights are selected is made by.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Optional

import numpy as np

from OpenGLContext.passes.device import framescene
from OpenGLContext.passes.device.lighttiles import DeviceTiles
from OpenGLContext.render import slang
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, ComputePipelineDescription, Device,
    Frame, Pipeline, ShaderStages,
    Texture, TextureBinding,
)

__all__ = ['BLOCK_BYTES', 'LightBin', 'block_of', 'supported']

#: The bytes of the shader's ``BinView`` block: six vectors.
BLOCK_BYTES = 6 * 16
_COMPUTE = ShaderStages.COMPUTE
_GROUP = (BindingLayout(0, BindingKind.UNIFORM, _COMPUTE), BindingLayout(1, BindingKind.STORAGE, _COMPUTE),
          BindingLayout(2, BindingKind.STORAGE_READ_WRITE, _COMPUTE),
          BindingLayout(3, BindingKind.STORAGE_READ_WRITE, _COMPUTE))
_DEPTH_GROUP = (BindingLayout(0, BindingKind.DEPTH_TEXTURE, _COMPUTE),)


def supported(device: Device) -> bool:
    """Whether ``device`` bins lights on itself: its shaders are SPIR-V compute shaders."""
    return device.shader_language == 'spirv'


def block_of(first: int, lights: int, tiles: DeviceTiles, base: int, deep: bool = False) -> bytes:
    """The shader's ``BinView`` block of a view whose ``lights`` start at light ``first`` and whose words start at
    ``base`` of the tile buffer.

    ``deep`` says the farthest depth of each tile has been found, and the lights behind it are left out.
    """
    return (np.array([first, lights, tiles.grid[0], tiles.grid[1]], np.uint32).tobytes()
            + np.array(tiles.area, np.float32).tobytes()
            + np.array(tiles.clip[:4], np.float32).tobytes()
            + np.array([*tiles.clip[4:6], tiles.clip[6], tiles.capacity], np.float32).tobytes()
            + np.array([base, int(deep), 0, 0], np.uint32).tobytes()
            + np.array([*tiles.depth_terms, 0.0, 0.0], np.float32).tobytes())


class LightBin:
    """The compute passes that make the tile lists of a frame's views."""

    def __init__(self, device: Device) -> None:
        self._device = device
        self._pipelines: Optional[tuple[Pipeline, Pipeline, Pipeline]] = None
        #: The blocks of the views binned at the start of a frame, a view each, and of the view binned after its depth,
        #: which has a block of its own: the writes of a frame are made before any of its passes runs.
        self._blocks: list[Buffer] = []
        self._deep_block: Optional[Buffer] = None
        self._groups: dict[tuple[object, ...], BindGroup] = {}
        self._depth_groups: dict[tuple[object, ...], tuple[BindGroup, BindGroup]] = {}
        #: The farthest depth of each tile of a view binned with its depth, a word a tile.
        self._far: Optional[Buffer] = None

    def _compiled(self) -> tuple[Pipeline, Pipeline, Pipeline]:
        if self._pipelines is None:
            made = [self._device.create_compute_pipeline(ComputePipelineDescription(
                slang.module_program(self._device, 'light_bin', compute=entry), groups))
                for entry, groups in (('clear_counter', (_GROUP,)), ('bin_lights', (_GROUP,)),
                                      ('tile_depths', (_GROUP, _DEPTH_GROUP)))]
            self._pipelines = (made[0], made[1], made[2])
        return self._pipelines

    def _far_words(self, tiles: int) -> Buffer:
        if self._far is None or self._far.size < 4 * tiles:
            self._far = self._device.create_buffer(BufferUsage.STORAGE, size=4 * max(tiles, 64))
            self._groups.clear()
            self._depth_groups.clear()
        return self._far

    def run(self, frame: Frame, views: Sequence[tuple[DeviceTiles, int, int, int]], lights: Buffer, tiles: Buffer,
            depth: Optional[Texture] = None) -> None:
        """Record the passes for ``views``, each ``(tiles, first light, lights, first word)``: the view's lists in the
        tile buffer ``tiles``, made from the light buffer ``lights``.

        With ``depth``, the opaque depth of the one view of ``views``, the lights behind each tile's farthest surface
        are left out of its list.
        """
        if not views:
            return
        assert depth is None or len(views) == 1, 'a depth is the depth of one view'
        clear, bin_lights, depths = self._compiled()
        if depth is not None:
            if self._deep_block is None:
                self._deep_block = self._device.create_buffer(BufferUsage.UNIFORM, BLOCK_BYTES)
            blocks = [self._deep_block]
        else:
            while len(self._blocks) < len(views):
                self._blocks.append(self._device.create_buffer(BufferUsage.UNIFORM, BLOCK_BYTES))
            blocks = self._blocks
        far = self._far_words(max(shape.tiles for shape, _first, _count, _base in views))
        for number, (shape, first, count, base) in enumerate(views):
            block = blocks[number]
            block.write(block_of(first, count, shape, base, deep=depth is not None))
            key = (block, lights, tiles, far)
            group = self._groups.get(key)
            if group is None:
                if len(self._groups) > 16:
                    self._groups.clear()
                group = self._groups[key] = self._device.create_bind_group(bin_lights, 0, [
                    BufferBinding(0, block, size=BLOCK_BYTES), BufferBinding(1, lights), BufferBinding(2, tiles),
                    BufferBinding(3, far)])
            if depth is not None:
                deep_key = (block, lights, tiles, far, depth)
                found = self._depth_groups.get(deep_key)
                if found is None:
                    if len(self._depth_groups) > 16:
                        self._depth_groups.clear()
                    found = self._depth_groups[deep_key] = (
                        self._device.create_bind_group(depths, 0, [
                            BufferBinding(0, block, size=BLOCK_BYTES), BufferBinding(1, lights),
                            BufferBinding(2, tiles), BufferBinding(3, far)]),
                        self._device.create_bind_group(depths, 1, [TextureBinding(0, depth)]))
                with frame.compute_pass() as encoder:
                    encoder.set_pipeline(depths)
                    encoder.set_bind_group(0, found[0])
                    encoder.set_bind_group(1, found[1])
                    encoder.dispatch(shape.grid[0], shape.grid[1], 1)
            with frame.compute_pass() as encoder:
                encoder.set_pipeline(clear)
                encoder.set_bind_group(0, group)
                encoder.dispatch(1, 1, 1)
            with frame.compute_pass() as encoder:
                encoder.set_pipeline(bin_lights)
                encoder.set_bind_group(0, group)
                encoder.dispatch(shape.grid[0], shape.grid[1], 1)

    def release(self) -> None:
        """Forget the bind groups, which hold the buffers they were made for."""
        self._groups.clear()
        self._depth_groups.clear()
