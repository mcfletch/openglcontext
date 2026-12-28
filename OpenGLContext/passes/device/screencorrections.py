"""The corrections of the screen-space options applied to the lit colour in one draw, on WebGPU and Vulkan.

:class:`~OpenGLContext.passes.device.screenreflections.ScreenReflections`, the bounce light
(:class:`~OpenGLContext.passes.device.screenbounce.ScreenBounce` or
:class:`~OpenGLContext.passes.device.raybounce.RayBounce`) and
:class:`~OpenGLContext.passes.device.screenocclusion.ScreenOcclusion` each end in a draw over the whole frame that reads
the G-buffer and the depth about every pixel and weighs the four nearest texels of a half-size signal by how alike their
surface is.  Where the reflections and the occlusion are both on, ``shaders/slang/_screen_apply.slang`` does them in one
draw, with the bounce light between them where the frame has it: the colour each leaves and the image-based light it
leaves uncovered pass to the next as values and not through textures.  The picture is the one the draws make apart, to
the rounding of the half-float textures between them.
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from OpenGLContext.passes.device import framescene
from OpenGLContext.passes.device.gbuffertargets import GBufferTextures
from OpenGLContext.passes.device.fullscreenpass import COLOUR, DEPTH, ScreenPass
from OpenGLContext.render.device import Device, Frame, Texture, TextureFormat, TextureUsage

__all__ = ['BLOCK_BYTES', 'FUSE', 'ScreenCorrections', 'block', 'can_fuse']

#: The bytes of the uniform block: the inverse projection and two vectors.
BLOCK_BYTES = 64 + 2 * 16

#: Whether a frame with reflections and occlusion on applies them, and the bounce light it has, in one draw; off, each
#: has its own.
FUSE = True

_USAGE = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC


def block(projection: np.ndarray, size: tuple[int, int], max_roughness: float, traced: bool, intensity: float,
          traced_bounce: bool = False) -> bytes:
    """The uniform block of a frame ``size`` pixels across and high drawn with ``projection``, the row-vector matrix the
    frame was drawn with.

    ``max_roughness`` is the roughness above which there is no reflection, ``traced`` that the rays are traced by ray
    query, and ``intensity`` the power the visibility is raised to.  ``traced_bounce`` says the bounce light is traced,
    and scales the image-based specular light.
    """
    matrix = np.asarray(projection, dtype=np.float64)
    return framescene.matrix_bytes(framescene.inverse_of(matrix)) + np.array([
        (max_roughness, 1.0 if traced else 0.0, intensity, 1.0 if traced_bounce else 0.0),
        (1.0 / size[0], 1.0 / size[1], 0.0, 0.0)], dtype=np.float32).tobytes()


def can_fuse(*signals: Texture) -> bool:
    """Whether the filtered signals are of one size, which one choice of the four texels nearest a pixel needs."""
    return len({(each.width, each.height) for each in signals}) == 1


class ScreenCorrections:
    """The draw that applies the reflections, the bounce light where there is some and the occlusion of one view's
    frames together.
    """

    def __init__(self, device: Device) -> None:
        self._device = device
        #: The draw without the bounce light and with it, each made when a frame first asks for it.
        self._passes: dict[bool, ScreenPass] = {}
        self._corrected: Optional[Texture] = None

    def _pass(self, bounced: bool) -> ScreenPass:
        made = self._passes.get(bounced)
        if made is None:
            inputs = (COLOUR, COLOUR, COLOUR, COLOUR, COLOUR, DEPTH, COLOUR, COLOUR, COLOUR,
                      *((COLOUR, COLOUR) if bounced else ()))
            made = self._passes[bounced] = ScreenPass(self._device, 'screen_apply_bounced' if bounced
                                                      else 'screen_apply', 'apply_fragment',
                                                      (TextureFormat.RGBA16_FLOAT,), inputs, BLOCK_BYTES)
        return made

    def apply(self, frame: Frame, scene: Texture, depth: Texture, gbuffer: GBufferTextures, projection: np.ndarray,
              max_roughness: float,
              traced: bool, intensity: float, reflection: Texture, occlusion: Texture,
              bounce: Optional[Texture] = None, traced_bounce: bool = False) -> Texture:
        """Record the draw: ``scene`` with the filtered ``reflection`` and the ``occlusion`` applied, valid until the
        next call.

        ``reflection`` is the filtered rays of
        :meth:`~OpenGLContext.passes.device.screenreflections.ScreenReflections.trace` and ``occlusion`` the search of
        :meth:`~OpenGLContext.passes.device.screenocclusion.ScreenOcclusion.search`; the image-based light they scale is
        the G-buffer's.  ``bounce`` is the filtered light of the bounce light's ``trace``, None where the frame has
        none, and ``traced_bounce`` says it is traced by ray query.
        """
        size = gbuffer.size
        if self._corrected is None or (self._corrected.width, self._corrected.height) != tuple(size):
            self._corrected = self._device.create_texture(size[0], size[1], TextureFormat.RGBA16_FLOAT, _USAGE)
        self._pass(bounce is not None).run(
            frame, (self._corrected,), block(projection, size, max_roughness, traced, intensity, traced_bounce),
            (scene, gbuffer.surface, gbuffer.ambient_specular, gbuffer.specular_weight, reflection, depth,
             gbuffer.normal,
             gbuffer.ambient_diffuse, occlusion, *((bounce, gbuffer.diffuse_colour) if bounce is not None else ())))
        return self._corrected

    def debug_textures(self) -> dict[str, Texture]:
        """The corrected colour by name, for :mod:`~OpenGLContext.passes.device.debugtargets`; empty before a frame is
        drawn.
        """
        return {} if self._corrected is None else {'corrected': self._corrected}

    def release(self) -> None:
        """Give back the target; the next call makes it again."""
        for each in self._passes.values():
            each.release()
        self._corrected = None
