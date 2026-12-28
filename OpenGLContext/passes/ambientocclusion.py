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
from typing import Any, Optional

import numpy as np

from OpenGLContext.passes.gbuffer import GBufferTextures
from OpenGLContext.passes.glscreenpass import ScreenPass
from OpenGLContext.render import blocks, resources, targets, uniforms
from OpenGLContext.render.device import (
    FilterMode, MipmapMode, SamplerDescription, TextureDescription, TextureFormat, TextureTarget, TextureUsage,
    WrapMode,
)
from OpenGLContext.render.resources import TextureObject
from OpenGLContext.render.targets import RenderTarget
from OpenGLContext.strictfailures import release_or_log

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
        self._search: Optional[ScreenPass] = None
        self._denoise: Optional[ScreenPass] = None
        self._correct: Optional[ScreenPass] = None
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
            self._search = ScreenPass('gtao.frag', ('sceneDepth', 'gNormal', 'gSurface'), self._block,
                                      'ambient occlusion search')
            self._denoise = ScreenPass('ao_denoise.frag', ('searched', 'sceneDepth', 'gNormal', 'gSurface'),
                                       self._block,
                                       'ambient occlusion filter')
            self._correct = ScreenPass('ao_apply.frag', ('scene', 'sceneDepth', 'gNormal', 'gSurface',
                                                         'gAmbientDiffuse',
                                                         'gAmbientSpecular', 'occlusion'), self._block,
                                       'ambient occlusion correction')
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

    def _values(self, size: tuple[int, int], projection: np.ndarray, radius: float, intensity: float,
                frame: int) -> dict[str, Any]:
        """The block's members for a draw: the projection of the frame and the settings."""
        assert self._occlusion is not None
        width, height = size
        return {
            'invProjection': np.linalg.inv(np.asarray(projection, dtype='d')),
            'params': (radius, FALLOFF, float(frame % 64), intensity),
            'sizes': (1.0 / width, 1.0 / height, 1.0 / self._occlusion.width, 1.0 / self._occlusion.height),
            'projection': (float(projection[0][0]), float(projection[1][1]), 0.0, 0.0),
        }

    def search(self, depth: TextureObject, gbuffer: GBufferTextures, projection: np.ndarray, radius: float,
               frame: int = 0) -> TextureObject:
        """The visibility (alpha) and bent normal (rgb) of the frame, at half its size; valid until the next call."""
        self._ensure(gbuffer.size)
        values = self._values(gbuffer.size, projection, radius, 1.0, frame)
        assert self._search is not None and self._denoise is not None
        assert self._searched is not None and self._searched_target is not None
        assert self._occlusion is not None and self._occlusion_target is not None
        self._search.run(self._searched_target, values, (depth, gbuffer.normal, gbuffer.surface))
        self._denoise.run(self._occlusion_target, values, (self._searched, depth, gbuffer.normal, gbuffer.surface))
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
        assert self._correct is not None and self._corrected is not None and self._corrected_target is not None
        self._correct.run(
            self._corrected_target, self._values(gbuffer.size, projection, radius, intensity, frame),
            (scene, depth, gbuffer.normal, gbuffer.surface,
             ambient_diffuse if ambient_diffuse is not None else gbuffer.ambient_diffuse,
             ambient_specular if ambient_specular is not None else gbuffer.ambient_specular, occlusion))
        return self._corrected

    def release(self) -> None:
        """Give back every GL object; the next call makes them again."""
        self._release_targets()
        self._block.release()
        for name in ('_search', '_denoise', '_correct'):
            held = getattr(self, name)
            setattr(self, name, None)
            if held is not None:
                held.release()

    def _release_targets(self) -> None:
        for name in ('_searched_target', '_searched', '_occlusion_target', '_occlusion', '_corrected_target',
                     '_corrected'):
            held = getattr(self, name)
            setattr(self, name, None)
            if held is not None:
                release_or_log('an ambient occlusion target', held.delete)
        self._size = None
