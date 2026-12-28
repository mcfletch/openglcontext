"""Ambient occlusion on a render device: the search and the correction of one view's frames, from the G-buffer of
:mod:`OpenGLContext.passes.device.gbuffertargets`.

The draws of :class:`~OpenGLContext.passes.ambientocclusion.AmbientOcclusion`, in Slang: ``shaders/slang/gtao.slang``
finds the visibility and the bent normal of each pixel at half the scene's size, ``shaders/slang/ao_denoise.slang``
averages them over the neighbouring texels of the same surface, and ``shaders/slang/ao_apply.slang`` upsamples that with
a joint bilateral filter and takes the occluded share of the image-based light out of the lit colour. Direct light is
not occluded, and a pixel no lit draw wrote (surface class 0) is left as it was. The projection is the one the frame was
drawn with, the jittered one for a frame resolved over time. Where occlusion is traced by ray query, the search is
:class:`~OpenGLContext.passes.device.rayocclusion.RayOcclusion` and the correction is the same.
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from OpenGLContext.passes.device import framescene
from OpenGLContext.passes.ambientocclusion import DEFAULT_RADIUS, FALLOFF
from OpenGLContext.passes.device.gbuffertargets import GBufferTextures
from OpenGLContext.passes.device.rayocclusion import RayOcclusion, TracedOcclusion
from OpenGLContext.passes.device.fullscreenpass import COLOUR, DEPTH, ScreenPass
from OpenGLContext.render.device import Device, Frame, Texture, TextureFormat, TextureUsage

__all__ = ['BLOCK_BYTES', 'DEFAULT_RADIUS', 'ScreenOcclusion', 'block']

#: The bytes of the uniform block both draws read: the inverse projection and three vectors.
BLOCK_BYTES = 64 + 3 * 16

_USAGE = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC


def block(projection: np.ndarray, size: tuple[int, int], half: tuple[int, int], radius: float, intensity: float,
          frame: int) -> bytes:
    """The uniform block of a frame ``size`` pixels across and high, whose occlusion target is ``half`` of it.

    ``projection`` is the row-vector matrix the frame was drawn with, in the depth range of OpenGL's -1 to 1.
    """
    matrix = np.asarray(projection, dtype=np.float64)
    width, height = size
    return framescene.matrix_bytes(framescene.inverse_of(matrix)) + np.array([
        (radius, FALLOFF, float(frame % 64), intensity),
        (1.0 / width, 1.0 / height, 1.0 / half[0], 1.0 / half[1]),
        (matrix[0][0], matrix[1][1], 0.0, 0.0)], dtype=np.float32).tobytes()


class ScreenOcclusion:
    """The search and the correction of one view's frames, recorded into the frame being encoded."""

    def __init__(self, device: Device) -> None:
        self._device = device
        self._search = ScreenPass(
            device, 'gtao', 'search_fragment', (TextureFormat.RGBA8_UNORM,), (DEPTH, COLOUR, COLOUR), BLOCK_BYTES)
        self._denoise = ScreenPass(
            device, 'ao_denoise', 'denoise_fragment', (TextureFormat.RGBA8_UNORM,), (COLOUR, DEPTH, COLOUR, COLOUR),
            BLOCK_BYTES)
        self._correct = ScreenPass(
            device, 'ao_apply', 'apply_fragment', (TextureFormat.RGBA16_FLOAT,),
            (COLOUR, DEPTH, COLOUR, COLOUR, COLOUR, COLOUR, COLOUR), BLOCK_BYTES)
        #: The rays traced by ray query, made when a frame first asks for them.
        self._rays: Optional[RayOcclusion] = None
        self._size: Optional[tuple[int, int]] = None
        #: What the search writes, before its filter.
        self._searched: Optional[Texture] = None
        self._occlusion: Optional[Texture] = None
        self._corrected: Optional[Texture] = None
        #: The occlusion the last frame's correction read: the search's, or the traced rays' once filtered.
        self._found: Optional[Texture] = None

    def _fit(self, size: tuple[int, int]) -> Texture:
        """The occlusion target for a frame ``size`` pixels across and high; the corrected colour is made where the
        correction is drawn.
        """
        if self._size != size or self._occlusion is None:
            width, height = size
            self._search.release()
            self._denoise.release()
            self._correct.release()
            half = (max(1, (width + 1) // 2), max(1, (height + 1) // 2))
            self._searched = self._device.create_texture(*half, TextureFormat.RGBA8_UNORM, _USAGE)
            self._occlusion = self._device.create_texture(*half, TextureFormat.RGBA8_UNORM, _USAGE)
            self._corrected = None
            self._size = size
        return self._occlusion

    @property
    def converging(self) -> int:
        """The frames a view that stays as it is still wants for traced occlusion to settle; 0 where it is searched on
        screen.
        """
        return 0 if self._rays is None else self._rays.converging

    def search(self, frame: Frame, depth: Texture, gbuffer: GBufferTextures, projection: np.ndarray, radius: float,
               number: int = 0, traced: Optional[TracedOcclusion] = None, share: int = 1) -> Texture:
        """Record the search; the visibility (alpha) and bent normal (rgb) of the frame at half its size, valid until
        the next call.

        ``traced`` is what the occlusion is traced with by ray query, None for the search in the depth buffer; with
        ``share`` 2 half its pixels trace a frame.
        """
        occlusion = self._fit(gbuffer.size)
        packed = block(projection, gbuffer.size, (occlusion.width, occlusion.height), radius, 1.0, number)
        if traced is None:
            if self._rays is not None:
                self._rays.release()
                self._rays = None
            assert self._searched is not None
            self._search.run(frame, (self._searched,), packed, (depth, gbuffer.normal, gbuffer.surface))
            self._denoise.run(frame, (occlusion,), packed, (self._searched, depth, gbuffer.normal, gbuffer.surface))
            found = occlusion
        else:
            if self._rays is None:
                self._rays = RayOcclusion(self._device, BLOCK_BYTES)
            found = self._rays.search(frame, depth, gbuffer, packed, projection, traced, share)
        self._found = found
        return found

    def apply(self, frame: Frame, scene: Texture, depth: Texture, gbuffer: GBufferTextures, projection: np.ndarray,
              radius: float = DEFAULT_RADIUS, intensity: float = 1.0, number: int = 0,
              ambient_specular: Optional[Texture] = None,
              ambient_diffuse: Optional[Texture] = None, traced: Optional[TracedOcclusion] = None,
              share: int = 1) -> Texture:
        """Record the search and the correction; ``scene`` with the occlusion taken out of its image-based light, valid
        until the next call.

        ``ambient_specular`` and ``ambient_diffuse`` are the image-based light to scale where it is not the G-buffer's:
        what is left of it once reflections and bounce light have replaced part.  ``share`` is :meth:`search`'s.
        """
        occlusion = self.search(frame, depth, gbuffer, projection, radius, number, traced, share)
        return self.correct(frame, scene, depth, gbuffer, projection, occlusion, radius, intensity, number,
                            ambient_specular, ambient_diffuse)

    def correct(self, frame: Frame, scene: Texture, depth: Texture, gbuffer: GBufferTextures, projection: np.ndarray,
                occlusion: Texture,
                radius: float = DEFAULT_RADIUS, intensity: float = 1.0, number: int = 0,
                ambient_specular: Optional[Texture] = None,
                ambient_diffuse: Optional[Texture] = None) -> Texture:
        """Record the correction of ``scene`` by the ``occlusion`` that :meth:`search` answered; the arguments are
        :meth:`apply`'s.
        """
        if self._corrected is None:
            self._corrected = self._device.create_texture(*gbuffer.size, TextureFormat.RGBA16_FLOAT, _USAGE)
        corrected = self._corrected
        self._correct.run(
            frame, (corrected,), block(projection, gbuffer.size, (occlusion.width, occlusion.height), radius, intensity,
                                       number),
            (scene, depth, gbuffer.normal, gbuffer.surface,
             ambient_diffuse if ambient_diffuse is not None else gbuffer.ambient_diffuse,
             ambient_specular if ambient_specular is not None else gbuffer.ambient_specular, occlusion))
        return corrected

    def debug_textures(self) -> dict[str, Texture]:
        """The occlusion the last frame read, the corrected colour and, where the rays are traced, their samples, by
        name.

        For :mod:`~OpenGLContext.passes.device.debugtargets`.
        """
        if self._found is None:
            return {}
        found = {'occlusion': self._found}
        if self._corrected is not None:
            found['corrected'] = self._corrected
        if self._rays is not None and 'rays' in self._rays.debug_textures():
            found['rays'] = self._rays.debug_textures()['rays']
        return found

    def release(self) -> None:
        """Give back the targets; the next call makes them again."""
        self._search.release()
        self._denoise.release()
        self._correct.release()
        if self._rays is not None:
            self._rays.release()
            self._rays = None
        self._searched = self._occlusion = self._corrected = self._found = None
        self._size = None
