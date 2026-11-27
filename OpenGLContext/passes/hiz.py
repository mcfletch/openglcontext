"""The nearest-depth pyramid a screen-space trace steps through.

Level 0 holds the least depth of each 2 x 2 texels of the scene's depth, which a trace reads itself; each level above
holds the least depth in the texels of the level below it that it covers, so a ray whose depth is nearer than a texel's can cross everything that texel covers in
one step (Uludag, "Hi-Z Screen-Space Cone-Traced Reflections", GPU Pro 5). One R32F texture with a full mip
chain holds it, drawn a level at a time by ``shaders/hiz.frag``.
"""
from __future__ import annotations

import logging
from typing import Optional

from OpenGLContext.passes.shadersource import preprocess_shader
from OpenGLContext.render import blocks, draws, programs, resources, targets, uniforms
from OpenGLContext.render import state as render_state
from OpenGLContext.render.device import (
    ColorOps, DepthState, FilterMode, MipmapMode, PrimitiveTopology, SamplerDescription, TextureDescription,
    TextureFormat, TextureTarget, TextureUsage, WrapMode,
)
from OpenGLContext.render.resources import TextureObject, VertexArrayObject
from OpenGLContext.render.targets import RenderTarget

log = logging.getLogger(__name__)

__all__ = ['HiZ', 'level_count']


def level_count(width: int, height: int) -> int:
    """The levels of a pyramid over a ``width`` by ``height`` depth: from half its size down to one texel."""
    width, height = max(1, width // 2), max(1, height // 2)
    count = 1
    while max(width, height) > 1:
        width, height = max(1, width // 2), max(1, height // 2)
        count += 1
    return count


class HiZ:
    """The pyramid of one view's depth, rebuilt each frame."""

    def __init__(self) -> None:
        self._program: Optional[int] = None
        self._vao: Optional[VertexArrayObject] = None
        self._texture: Optional[TextureObject] = None
        self._targets: list[RenderTarget] = []
        self._size: Optional[tuple[int, int]] = None
        self._block = uniforms.BlockState(blocks.HIZ, records=32)

    @property
    def levels(self) -> int:
        """The levels the pyramid has, or 0 before it is built."""
        return self._texture.mip_levels if self._texture is not None else 0

    def _ensure(self, size: tuple[int, int]) -> None:
        if self._program is None:
            self._program = programs.build_program(
                vertex=preprocess_shader('fullscreen.vert'), fragment=preprocess_shader('hiz.frag'),
                label='hierarchical depth').id
            uniforms.set_sampler_units(self._program, {'depthSource': 0, 'pyramid': 1})
            self._vao = resources.create_vertex_array()
        if self._size == size:
            return
        self._release_texture()
        width, height = max(1, size[0] // 2), max(1, size[1] // 2)
        count = level_count(*size)
        self._texture = resources.create_texture(TextureDescription(
            width, height, TextureFormat.R32_FLOAT, TextureUsage.SAMPLED | TextureUsage.RENDER, mip_levels=count))
        self._texture.set_sampling(SamplerDescription(
            FilterMode.NEAREST, FilterMode.NEAREST, MipmapMode.NEAREST, WrapMode.CLAMP_TO_EDGE,
            WrapMode.CLAMP_TO_EDGE))
        self._texture.unbind()
        self._targets = [targets.create_target([TextureTarget(self._texture, level=level)], None, 'hierarchical depth')
                         for level in range(count)]
        self._size = size

    def build(self, depth: TextureObject, size: tuple[int, int]) -> TextureObject:
        """The pyramid of ``depth``, a ``size`` texture; valid until the next call."""
        self._ensure(size)
        assert self._program is not None and self._vao is not None and self._texture is not None
        pipeline = render_state.cache()
        before = pipeline.snapshot()
        pipeline.apply(before.but(depth=None, blend=None))
        self._vao.bind()
        programs.use_program(self._program)
        for level, target in enumerate(self._targets):
            width, height = max(1, (size[0] // 2) >> level), max(1, (size[1] // 2) >> level)
            with target.begin([ColorOps(clear=(1.0, 0.0, 0.0, 1.0))], viewport=(0, 0, width, height)):
                programs.use_program(self._program)
                self._block.set('level', level)
                self._block.commit()
                depth.bind(0)
                self._texture.bind(1)
                draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3)
        resources.unbind_vertex_array()
        programs.use_program(0)
        resources.select_texture_unit(0)
        pipeline.apply(before.but(depth=before.depth or DepthState()))
        return self._texture

    def release(self) -> None:
        """Give back every GL object; the next :meth:`build` makes them again."""
        self._release_texture()
        self._block.release()
        program, self._program = self._program, None
        if program is not None:
            try:
                programs.delete_program(program)
            except Exception:
                log.debug('deleting the hierarchical depth program failed', exc_info=True)
        vao, self._vao = self._vao, None
        if vao is not None:
            try:
                vao.delete()
            except Exception:
                log.debug('deleting the hierarchical depth vertex array failed', exc_info=True)

    def _release_texture(self) -> None:
        held, self._targets = self._targets, []
        texture, self._texture = self._texture, None
        self._size = None
        for each in (*held, texture):
            if each is not None:
                try:
                    each.delete()
                except Exception:
                    log.debug('deleting a hierarchical depth object failed', exc_info=True)
