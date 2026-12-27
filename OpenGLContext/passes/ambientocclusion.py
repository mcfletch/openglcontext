"""Ambient occlusion computed from the frame's depth and normals, and applied to the lit colour.

:class:`AmbientOcclusion` runs after the lit pass on the G-buffer it wrote (:mod:`OpenGLContext.passes.gbuffer`):

1. ``shaders/gtao.frag`` finds the visible fraction of the hemisphere above each pixel and its mean
   direction (the bent normal), at half the scene's resolution (Jimenez et al. 2016).
2. ``shaders/ao_denoise.frag`` averages those over the neighbouring texels of the same surface.
3. ``shaders/ao_apply.frag`` upsamples that to the scene's resolution with a joint bilateral filter
   guided by depth and normal, and takes out of the colour the part of the image-based diffuse and
   specular light the occlusion hides. Diffuse is scaled by the visibility with a multi-bounce
   approximation; specular by the overlap of the visibility cone and the specular lobe.

Direct light is not occluded. A pixel no PBR draw wrote (surface class 0) is left as it was. The pass
needs the projection the frame was drawn with, which is the jittered one for a frame resolved over time.

See ``docs/lighting-pipeline.rst#ambient-occlusion``.
"""
from __future__ import annotations

import logging
from typing import Optional

import numpy as np

from OpenGLContext.passes.gbuffer import GBufferTextures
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

__all__ = ['AmbientOcclusion', 'DEFAULT_RADIUS', 'FALLOFF']

#: The distance in metres within which a surface occludes another, where the definition names none.
DEFAULT_RADIUS = 0.6

#: How much of the radius the occlusion fades out over, towards its edge.
FALLOFF = 0.6


def _texture(width: int, height: int, format: TextureFormat, filter: FilterMode) -> TextureObject:
    texture = resources.create_texture(TextureDescription(
        width, height, format, TextureUsage.SAMPLED | TextureUsage.RENDER))
    texture.set_sampling(SamplerDescription(
        filter, filter, MipmapMode.NONE, WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
    texture.unbind()
    return texture


class AmbientOcclusion:
    """The search and the correction of one view's frames."""

    def __init__(self) -> None:
        self._search: Optional[int] = None
        self._denoise: Optional[int] = None
        self._correct: Optional[int] = None
        self._vao: Optional[VertexArrayObject] = None
        self._block = uniforms.BlockState(blocks.AO, records=2)
        self._size: Optional[tuple[int, int]] = None
        #: What the search writes, before its filter.
        self._searched: Optional[TextureObject] = None
        self._searched_target: Optional[RenderTarget] = None
        self._occlusion: Optional[TextureObject] = None
        self._occlusion_target: Optional[RenderTarget] = None
        self._corrected: Optional[TextureObject] = None
        self._corrected_target: Optional[RenderTarget] = None

    def _ensure(self, size: tuple[int, int]) -> None:
        if self._search is None:
            self._search = programs.build_program(
                vertex=preprocess_shader('fullscreen.vert'), fragment=preprocess_shader('gtao.frag'),
                label='ambient occlusion search').id
            uniforms.set_sampler_units(self._search, {'sceneDepth': 0, 'gNormal': 1, 'gSurface': 2})
            self._denoise = programs.build_program(
                vertex=preprocess_shader('fullscreen.vert'), fragment=preprocess_shader('ao_denoise.frag'),
                label='ambient occlusion filter').id
            uniforms.set_sampler_units(self._denoise, {'searched': 0, 'sceneDepth': 1, 'gNormal': 2, 'gSurface': 3})
            self._correct = programs.build_program(
                vertex=preprocess_shader('fullscreen.vert'), fragment=preprocess_shader('ao_apply.frag'),
                label='ambient occlusion correction').id
            uniforms.set_sampler_units(self._correct, {
                'scene': 0, 'sceneDepth': 1, 'gNormal': 2, 'gSurface': 3, 'gAmbientDiffuse': 4,
                'gAmbientSpecular': 5, 'occlusion': 6})
            self._vao = resources.create_vertex_array()
        if self._size == size:
            return
        self._release_targets()
        width, height = size
        half = (max(1, (width + 1) // 2), max(1, (height + 1) // 2))
        self._searched = _texture(half[0], half[1], TextureFormat.RGBA8_UNORM, FilterMode.NEAREST)
        self._searched_target = targets.create_target([TextureTarget(self._searched)], None, 'searched occlusion')
        self._occlusion = _texture(half[0], half[1], TextureFormat.RGBA8_UNORM, FilterMode.NEAREST)
        self._occlusion_target = targets.create_target([TextureTarget(self._occlusion)], None, 'occlusion')
        self._corrected = _texture(width, height, TextureFormat.RGBA16_FLOAT, FilterMode.NEAREST)
        self._corrected_target = targets.create_target([TextureTarget(self._corrected)], None, 'occluded colour')
        self._size = size

    def _record(self, size: tuple[int, int], projection: np.ndarray, radius: float, intensity: float,
                frame: int) -> None:
        """Write the block's record for a draw: the projection of the frame and the settings."""
        assert self._occlusion is not None
        width, height = size
        block = self._block
        block.set('invProjection', np.linalg.inv(np.asarray(projection, dtype='d')))
        block.set('params', (radius, FALLOFF, float(frame % 64), intensity))
        block.set('sizes', (1.0 / width, 1.0 / height, 1.0 / self._occlusion.width, 1.0 / self._occlusion.height))
        block.set('projection', (float(projection[0][0]), float(projection[1][1]), 0.0, 0.0))

    def search(self, depth: TextureObject, gbuffer: GBufferTextures, projection: np.ndarray, radius: float,
               frame: int = 0) -> TextureObject:
        """The visibility (alpha) and bent normal (rgb) of the frame, at half its size; valid until the next call."""
        self._ensure(gbuffer.size)
        self._record(gbuffer.size, projection, radius, 1.0, frame)
        self._run(self._search, self._searched_target, self._searched,
                  [depth, gbuffer.normal, gbuffer.surface])
        assert self._searched is not None
        self._run(self._denoise, self._occlusion_target, self._occlusion,
                  [self._searched, depth, gbuffer.normal, gbuffer.surface])
        assert self._occlusion is not None
        return self._occlusion

    def apply(self, scene: TextureObject, depth: TextureObject, gbuffer: GBufferTextures, projection: np.ndarray,
              radius: float = DEFAULT_RADIUS, intensity: float = 1.0, frame: int = 0,
              ambient_specular: Optional[TextureObject] = None,
              ambient_diffuse: Optional[TextureObject] = None) -> TextureObject:
        """``scene`` with the occlusion taken out of its image-based light; valid until the next call.

        ``ambient_specular`` and ``ambient_diffuse`` are the image-based light to scale where it is not the G-buffer's:
        what is left of it once reflections and bounce light have replaced part.
        """
        occlusion = self.search(depth, gbuffer, projection, radius, frame)
        self._record(gbuffer.size, projection, radius, intensity, frame)
        self._run(self._correct, self._corrected_target, self._corrected,
                  [scene, depth, gbuffer.normal, gbuffer.surface,
                   ambient_diffuse if ambient_diffuse is not None else gbuffer.ambient_diffuse,
                   ambient_specular if ambient_specular is not None else gbuffer.ambient_specular, occlusion])
        assert self._corrected is not None
        return self._corrected

    def _run(self, program: Optional[int], target: Optional[RenderTarget], output: Optional[TextureObject],
             inputs: list[TextureObject]) -> None:
        assert program is not None and target is not None and output is not None and self._vao is not None
        pipeline = render_state.cache()
        before = pipeline.snapshot()
        pipeline.apply(before.but(depth=None, blend=None))
        self._vao.bind()
        with target.begin([ColorOps(clear=(0.0, 0.0, 0.0, 1.0))], viewport=(0, 0, output.width, output.height)):
            programs.use_program(program)
            for unit, texture in enumerate(inputs):
                texture.bind(unit)
            self._block.commit()
            draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3)
        resources.unbind_vertex_array()
        programs.use_program(0)
        resources.select_texture_unit(0)
        pipeline.apply(before.but(depth=before.depth or DepthState()))

    def release(self) -> None:
        """Give back every GL object; the next call makes them again."""
        self._release_targets()
        self._block.release()
        for name in ('_search', '_denoise', '_correct'):
            program = getattr(self, name)
            setattr(self, name, None)
            if program is not None:
                try:
                    programs.delete_program(program)
                except Exception:
                    log.debug('deleting an ambient occlusion program failed', exc_info=True)
        vao, self._vao = self._vao, None
        if vao is not None:
            try:
                vao.delete()
            except Exception:
                log.debug('deleting the ambient occlusion vertex array failed', exc_info=True)

    def _release_targets(self) -> None:
        for name in ('_searched_target', '_searched', '_occlusion_target', '_occlusion', '_corrected_target', '_corrected'):
            held = getattr(self, name)
            setattr(self, name, None)
            if held is not None:
                try:
                    held.delete()
                except Exception:
                    log.debug('deleting an ambient occlusion target failed', exc_info=True)
        self._size = None
