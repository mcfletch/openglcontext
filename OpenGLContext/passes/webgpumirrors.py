"""Planar reflections on WebGPU: the atlas the mirror views are drawn into, and what a mirror reads of it.

:mod:`OpenGLContext.passes.reflectionpass` is the GL pass's side of :mod:`OpenGLContext.passes.reflection`; this module and the WebGPU pass
are the same for WebGPU, over the planner and the tile packer as they are (:class:`~OpenGLContext.passes.reflectionplanner.ReflectionPlanner`,
:class:`~OpenGLContext.passes.reflectiontiles.TilePacker`, which hold no GL).  The strategy is the sequential one: each mirror view is the scene
drawn through the mirror's camera into a tile of :class:`Atlas`, a pass of its own, as the GL pass draws a view that no shared draw serves.

The atlas is linear HDR (``rgba16float``) with alpha 0 wherever a mirror view drew nothing, which is where a mirror shows the environment
probe.  Its rows run as GL's do, so a tile's rectangle is GL's and the lookups the planner makes (:class:`~OpenGLContext.passes.reflectionplanner.Lookup`)
read it unchanged.  Each mirror's lookup is a :data:`MIRROR_BYTES` state of the table the shader's ``mirror_states`` is.
"""
from __future__ import annotations

from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.passes.reflectionatlas import LEVELS
from OpenGLContext.passes.reflectiontiles import GUTTER
from OpenGLContext.passes.shadersource import wgsl_source
from OpenGLContext.backends.webgpu import pipelines
from OpenGLContext.render.state import PipelineState
from OpenGLContext.renderapi import rhi
from OpenGLContext.render.device import BindingKind, BindingLayout, ShaderStages, TextureFormat, TextureUsage

__all__ = ['Atlas', 'FORMAT', 'LEVELS', 'MIRROR_BYTES', 'mirror_record', 'pack_mirror']

FORMAT = TextureFormat.RGBA16_FLOAT

#: Bytes of one mirror state, the shader's ``MirrorState``: a matrix and four vectors.
MIRROR_BYTES = 64 + 4 * 16

_SHADER: Optional[str] = None


def shader_source() -> str:
    """The WGSL of the atlas's passes, read once."""
    global _SHADER
    if _SHADER is None:
        _SHADER = wgsl_source('mirrors.wgsl')
    return _SHADER


def pack_mirror(lookup: Any, levels: float) -> bytes:
    """``lookup``, what one mirror in one view reads its reflection through, as the bytes of a ``MirrorState``.

    ``levels`` is the blurred mip levels a rough mirror may read: 0 where the atlas holds none.  The matrix is world to the mirrored
    camera's clip space as the planner makes it, in the row-vector convention, so it is read by the shader as the column-vector matrix it
    transposes to.
    """
    matrix = np.asarray(lookup.matrix, dtype=np.float32).reshape(4, 4)
    rows = np.zeros((4, 4), dtype=np.float32)
    rows[0] = lookup.transform
    rows[1] = lookup.bounds
    rows[2, :3] = lookup.normal
    rows[2, 3] = float(lookup.distortion)
    rows[3] = (1.0 if lookup.replace else 0.0, float(lookup.reflectance), float(levels), 0.0)
    return matrix.tobytes() + rows.tobytes()


class MirrorRecord(NamedTuple):
    """A mirror as the planner reads a draw: ``(sort key, model-view, world matrix, bounds, path, node)``."""

    sort: Any
    model_view: Any
    world: Any
    bounds: Any
    path: Any
    node: Any


def mirror_record(shape: Any, path: Any, world: Any, bounds: Any, camera: Any) -> tuple:
    """The draw record of the mirror ``shape`` as the planner reads one, placed by ``world`` and seen through ``camera`` (row-vector model-view)."""
    placed = np.asarray(world, dtype=np.float64)
    return (((False,),), (placed @ np.asarray(camera, dtype=np.float64)).astype(np.float32), world, bounds, path, shape)


class Atlas:
    """The texture every reflection of a frame is a tile of, its depth, and the copy the mirrors seen in mirrors read.

    Made again when the size it is asked for changes, which clears every tile.  The levels past the first are blurred copies of it for
    rough mirrors (:meth:`mipmap`).
    """

    #: What one pass of the atlas reads: a texture and a sampler.
    READS = (BindingLayout(0, BindingKind.TEXTURE, ShaderStages.FRAGMENT), BindingLayout(1, BindingKind.SAMPLER, ShaderStages.FRAGMENT))

    def __init__(self, device: rhi.Device, width: int, height: int, depth_format: TextureFormat) -> None:
        self.device = device
        self.size = (width, height)
        usage = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC
        levels = max(1, min(LEVELS, max(width, height).bit_length()))
        self.color = device.create_texture(width, height, FORMAT, usage, mip_levels=levels)
        self.depth = device.create_texture(width, height, depth_format, TextureUsage.RENDER)
        self.kept = device.create_texture(width, height, FORMAT, usage)
        self.depth_format = depth_format
        self._sampler = device.create_sampler(filter='linear', wrap='clamp')
        self._pipelines: dict[str, rhi.Pipeline] = {}
        self._groups: dict[tuple, Any] = {}
        #: Whether the blurred levels hold what level 0 holds.
        self.mipmapped = False

    def _pipeline(self, entry: str) -> rhi.Pipeline:
        if entry not in self._pipelines:
            clearing = entry == 'clear_fragment'
            self._pipelines[entry] = self.device.create_pipeline(pipelines.description(
                pipelines.OVERWRITE_DEPTH if clearing else PipelineState(), shader=shader_source(), vertex_entry='screen_vertex', fragment_entry=entry,
                bind_groups=() if clearing else (self.READS,), color_format=FORMAT,
                depth_format=self.depth_format if clearing else None))
        return self._pipelines[entry]

    def slot(self, rect: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        """``rect`` grown by the gutter each side, within the atlas."""
        x, y, width, height = rect
        x0, y0 = max(0, x - GUTTER), max(0, y - GUTTER)
        x1, y1 = min(self.size[0], x + width + GUTTER), min(self.size[1], y + height + GUTTER)
        return x0, y0, max(0, x1 - x0), max(0, y1 - y0)

    def clear(self, frame: rhi.Frame, rect: tuple[int, int, int, int]) -> None:
        """Clear one tile and its gutter to nothing: alpha 0, the far plane."""
        x, y, width, height = self.slot(rect)
        if not (width and height):
            return
        with frame.render_pass(self.color, self.depth, clear=None, keep_depth=True) as encoder:
            encoder.set_area(x, y, width, height)
            encoder.set_pipeline(self._pipeline('clear_fragment'))
            encoder.draw(3)

    def keep(self, frame: rhi.Frame) -> None:
        """Copy the atlas aside, for the mirror views about to be drawn to read: a draw may not read the texture it draws into."""
        pipeline = self._pipeline('copy_fragment')
        key = ('copy',)
        group = self._groups.get(key)
        if group is None:
            group = self._groups[key] = self.device.create_bind_group(pipeline, 0, [
                rhi.TextureBinding(0, self.color, levels=(0, 1)), rhi.SamplerBinding(1, self._sampler)])
        with frame.render_pass(self.kept, None, clear=None) as encoder:
            encoder.set_pipeline(pipeline)
            encoder.set_bind_group(0, group)
            encoder.draw(3)

    def mipmap(self, frame: rhi.Frame) -> None:
        """Make each blurred level the bilinear read of the one above it, once the frame's tiles are drawn."""
        pipeline = self._pipeline('downsample_fragment')
        for level in range(1, self.color.mip_levels):
            key = ('level', level)
            group = self._groups.get(key)
            if group is None:
                group = self._groups[key] = self.device.create_bind_group(pipeline, 0, [
                    rhi.TextureBinding(0, self.color, levels=(level - 1, 1)), rhi.SamplerBinding(1, self._sampler)])
            with frame.render_pass(self.color, None, clear=None, color_level=level) as encoder:
                encoder.set_pipeline(pipeline)
                encoder.set_bind_group(0, group)
                encoder.draw(3)
        self.mipmapped = True

    @property
    def levels(self) -> float:
        """The blurred mip levels a rough mirror may read."""
        return float(self.color.mip_levels - 1) if self.mipmapped else 0.0
