"""The finished colour of the frame before on a render device, and the camera it was drawn with, for the passes that
read it.

:class:`ColorHistory` is :class:`~OpenGLContext.passes.framehistory.FrameHistory` on a device: screen-space reflections
and screen-space global illumination shade what they hit with the previous frame's picture (linear HDR, before bloom and
tone mapping, at the size the frame was shown at), taken where the hit was a frame ago.
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from OpenGLContext.passes.device import framescene
from OpenGLContext.render.device import Device, Frame, Texture, TextureFormat, TextureUsage

__all__ = ['ColorHistory']


class ColorHistory:
    """One view's previous frame."""

    def __init__(self, device: Device) -> None:
        self._device = device
        self._texture: Optional[Texture] = None
        self._projection: Optional[np.ndarray] = None

    @property
    def texture(self) -> Optional[Texture]:
        """The picture of the frame before, or None where there is none."""
        return self._texture if self._projection is not None else None

    def eye_to_previous(self, model_view: np.ndarray) -> Optional[np.ndarray]:
        """The matrix taking an eye-space point of the frame being drawn to the clip space of the frame before, or None
        where there is none.

        ``model_view`` is this frame's world-to-eye matrix; both are row-vector matrices.
        """
        if self._projection is None:
            return None
        matrix: np.ndarray = framescene.inverse_of(np.asarray(model_view, dtype=np.float64)) @ self._projection
        return matrix

    def remember(self, frame: Frame, shown: Texture, model_projection: np.ndarray) -> None:
        """Record the copy of ``shown``, the finished colour of the frame, and keep the camera's ``model_projection`` it
        was drawn with.

        ``shown`` is a copy source of a format of RGBA16F.
        """
        held = self._texture
        if held is None or (held.width, held.height) != (shown.width, shown.height):
            held = self._texture = self._device.create_texture(
                shown.width, shown.height, TextureFormat.RGBA16_FLOAT,
                TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC | TextureUsage.COPY_DST)
        frame.copy_texture(shown, held, shown.width, shown.height)
        self._projection = np.asarray(model_projection, dtype=np.float64)

    def reset(self) -> None:
        """Forget the frame before: the next frame has none."""
        self._projection = None

    def release(self) -> None:
        """Give back the texture."""
        self._projection = None
        self._texture = None
