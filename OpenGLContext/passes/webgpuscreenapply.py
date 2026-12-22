"""Reflections and ambient occlusion applied to the lit colour in one draw, on WebGPU.

:class:`~OpenGLContext.passes.webgpureflections.WebGPUReflections` and
:class:`~OpenGLContext.passes.webgpuambientocclusion.WebGPUAmbientOcclusion` each end in a draw over the whole frame that reads the G-buffer and
the depth about every pixel and weighs the four nearest texels of a half-size signal by how alike their surface is.  Where both are on and no
bounce light is added between them, ``shaders/slang/screen_apply.slang`` does both over one weighing, and the colour the reflections leave and
the image-based specular light they leave uncovered pass to the occlusion as values and not through textures.  The picture is the one the two
draws make, to the rounding of the half-float texture between them.
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from OpenGLContext.passes import webgpuscene
from OpenGLContext.passes.webgpugbuffer import GBufferTextures
from OpenGLContext.passes.webgpuscreenpass import COLOUR, DEPTH, ScreenPass
from OpenGLContext.render.device import Device, Frame, Texture, TextureFormat, TextureUsage

__all__ = ['BLOCK_BYTES', 'FUSE', 'WebGPUScreenApply', 'block', 'can_fuse']

#: The bytes of the uniform block: the inverse projection and two vectors.
BLOCK_BYTES = 64 + 2 * 16

#: Whether a frame with reflections and occlusion on and no bounce light draws them in one pass; off, it draws the two passes.
FUSE = True

_USAGE = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC


def block(projection: np.ndarray, size: tuple[int, int], max_roughness: float, traced: bool, intensity: float) -> bytes:
    """The uniform block of a frame ``size`` pixels across and high drawn with ``projection``, the row-vector matrix the frame was drawn with.

    ``max_roughness`` is the roughness above which there is no reflection, ``traced`` that the rays are traced by ray query, and ``intensity``
    the power the visibility is raised to.
    """
    matrix = np.asarray(projection, dtype=np.float64)
    return webgpuscene.matrix_bytes(webgpuscene.inverse_of(matrix)) + np.array([
        (max_roughness, 1.0 if traced else 0.0, intensity, 0.0),
        (1.0 / size[0], 1.0 / size[1], 0.0, 0.0)], dtype=np.float32).tobytes()


def can_fuse(reflection: Texture, occlusion: Texture) -> bool:
    """Whether the filtered reflections and the occlusion are of one size, which the shared weighing of the four texels nearest a pixel needs."""
    return (reflection.width, reflection.height) == (occlusion.width, occlusion.height)


class WebGPUScreenApply:
    """The draw that applies the reflections and the occlusion of one view's frames together."""

    def __init__(self, device: Device) -> None:
        self._device = device
        self._pass = ScreenPass(device, 'screen_apply', 'apply_fragment', (TextureFormat.RGBA16_FLOAT,),
                                (COLOUR, COLOUR, COLOUR, COLOUR, COLOUR, DEPTH, COLOUR, COLOUR, COLOUR), BLOCK_BYTES)
        self._corrected: Optional[Texture] = None

    def apply(self, frame: Frame, scene: Texture, depth: Texture, gbuffer: GBufferTextures, projection: np.ndarray, max_roughness: float,
              traced: bool, intensity: float, reflection: Texture, occlusion: Texture) -> Texture:
        """Record the draw: ``scene`` with the filtered ``reflection`` and the ``occlusion`` applied, valid until the next call.

        ``reflection`` is the filtered rays of :meth:`~OpenGLContext.passes.webgpureflections.WebGPUReflections.trace` and ``occlusion`` the
        search of :meth:`~OpenGLContext.passes.webgpuambientocclusion.WebGPUAmbientOcclusion.search`; the image-based light they scale is the
        G-buffer's.
        """
        size = gbuffer.size
        if self._corrected is None or (self._corrected.width, self._corrected.height) != tuple(size):
            self._corrected = self._device.create_texture(size[0], size[1], TextureFormat.RGBA16_FLOAT, _USAGE)
        self._pass.run(
            frame, (self._corrected,), block(projection, size, max_roughness, traced, intensity),
            (scene, gbuffer.surface, gbuffer.ambient_specular, gbuffer.specular_weight, reflection, depth, gbuffer.normal,
             gbuffer.ambient_diffuse, occlusion))
        return self._corrected

    def debug_textures(self) -> dict[str, Texture]:
        """The corrected colour by name, for :mod:`~OpenGLContext.passes.webgpudebug`; empty before a frame is drawn."""
        return {} if self._corrected is None else {'corrected': self._corrected}

    def release(self) -> None:
        """Give back the target; the next call makes it again."""
        self._pass.release()
        self._corrected = None
