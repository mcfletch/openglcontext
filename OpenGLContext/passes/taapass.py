"""The GL side of temporal anti-aliasing: the history textures and the resolve draw.

:class:`TemporalResolve` takes a frame drawn with a jittered projection (its colour and its depth)
and the plan the frame was drawn under (:class:`~OpenGLContext.passes.temporalaa.FramePlan`), blends it
into the history of the frames before it with ``shaders/taa_resolve.frag``, and answers the texture
that holds the result. The result is also the history the next frame reads, so it is linear HDR.

The history is carried from one frame to the next by reprojecting each pixel with the camera's
matrices of the two frames, which is exact for a surface that does not move. What moves of its own
accord is rejected by the colour box the history is clipped to, and leaves a short trail until the
box has cut it away.

See ``docs/lighting-pipeline.rst``.
"""
from __future__ import annotations

import logging
import math
from typing import Any, Optional

import numpy as np

from OpenGLContext.passes import temporalaa
from OpenGLContext.passes.glscreenpass import ScreenPass
from OpenGLContext.render import blocks, resources, targets, uniforms
from OpenGLContext.render.device import (
    FilterMode, MipmapMode, SamplerDescription, TextureDescription, TextureFormat, TextureTarget, TextureUsage, WrapMode,
)
from OpenGLContext.render.resources import TextureObject
from OpenGLContext.render.targets import RenderTarget

log = logging.getLogger(__name__)

__all__ = ['TemporalResolve', 'KERNEL_SIGMA', 'camera_motion_pixels', 'kernel_sigma', 'colour_box_sigmas']

#: The colour box's half-width in standard deviations for a camera that is still, and for one that
#: has moved ``_FAST`` pixels or more since the frame before. A wide box keeps converged detail
#: that a narrow one clips; a narrow one cuts the history of a moving image away sooner.
_BOX_AT_REST = 2.0
_BOX_IN_MOTION = 0.75
_FAST = 4.0

#: The standard deviation of the Gaussian that weights the scene's samples around an output pixel, in
#: output pixels. The scene's pixel is ``1 / scale`` of one, so in scene pixels the deviation is this
#: times the scale: a narrower kernel gives a sharper edge and takes longer to fill with samples.
KERNEL_SIGMA = 0.24


def kernel_sigma(scale: float) -> float:
    """The deviation, in scene pixels, of the gather's Gaussian for a scene drawn at ``scale`` of the window."""
    return KERNEL_SIGMA * scale


def camera_motion_pixels(reproject: np.ndarray, size: tuple[int, int]) -> float:
    """The most a point on screen moves between two frames of a camera, in pixels.

    ``reproject`` takes a point in the current frame's normalised device coordinates to its place
    in the previous frame's (row-vector convention). Five points are tried: the centre and the four
    corners, at the middle of the depth range.
    """
    probes = np.array([[0, 0, 0, 1], [-1, -1, 0, 1], [1, -1, 0, 1], [-1, 1, 0, 1], [1, 1, 0, 1]], dtype='d')
    moved = probes @ np.asarray(reproject, dtype='d')
    moved = moved[:, :2] / moved[:, 3:4]
    delta = (moved - probes[:, :2]) * 0.5 * np.array(size, dtype='d')
    return float(np.abs(delta).max())


def colour_box_sigmas(motion_pixels: float) -> float:
    """The half-width of the history's colour box for a camera that moved ``motion_pixels``."""
    fraction = min(1.0, max(0.0, motion_pixels / _FAST))
    return _BOX_AT_REST + (_BOX_IN_MOTION - _BOX_AT_REST) * fraction


def _colour_texture(width: int, height: int) -> TextureObject:
    texture = resources.create_texture(TextureDescription(
        width, height, TextureFormat.RGBA16_FLOAT, TextureUsage.SAMPLED | TextureUsage.RENDER))
    texture.set_sampling(SamplerDescription(
        FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.NONE, WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
    texture.unbind()
    return texture


class TemporalResolve:
    """The resolve of one view: its history, and the program that blends a frame into it."""

    def __init__(self) -> None:
        self._pass: Optional[ScreenPass] = None
        self._block = uniforms.BlockState(blocks.TAA, records=1)
        self._history: list[tuple[TextureObject, RenderTarget]] = []
        self._size: Optional[tuple[int, int]] = None
        #: Which history texture the next resolve writes; the other is the last one's result.
        self._write = 0
        self._previous: Optional[np.ndarray] = None

    @property
    def size(self) -> Optional[tuple[int, int]]:
        """What the history is sized for, or None while there is none."""
        return self._size

    def _ensure(self, size: tuple[int, int]) -> bool:
        """The program and the history for ``size``; True where the history was made new."""
        if self._pass is None:
            self._pass = ScreenPass('taa_resolve.frag', ('scene', 'sceneDepth', 'history', 'gMotion', 'gSurface'),
                                    self._block, 'temporal resolve', vertex='taa_resolve.vert')
        if self._size == size:
            return False
        self._release_history()
        width, height = size
        for _ in range(2):
            texture = _colour_texture(width, height)
            self._history.append((texture, targets.create_target([TextureTarget(texture)], None, 'temporal history')))
        self._size = size
        self._write = 0
        return True

    def resolve(self, scene: TextureObject, depth: TextureObject, frame: temporalaa.FramePlan,
                view_projection: np.ndarray, history_length: int = temporalaa.HISTORY_LENGTH,
                motion: Optional[TextureObject] = None, surface: Optional[TextureObject] = None) -> TextureObject:
        """Blend the frame into the history; answers the texture holding the result.

        ``scene`` and ``depth`` are the frame as drawn with ``frame.jitter``, ``frame.internal_size``
        pixels across and high. The texture answered is ``frame.output_size``: it and the history
        are the window's size, and each of their pixels gathers the scene's samples around it.
        ``view_projection`` is the camera's world-to-clip matrix without the jitter, in the
        row-vector convention. ``motion`` and ``surface`` are the G-buffer's attachments of the frame
        (the scene's size): where given, a surface the lit pass drew is reprojected by its own motion,
        which holds what moved of its own accord as well as the camera. The texture answered is valid
        until the next call.
        """
        width, height = frame.output_size
        fresh = self._ensure((width, height))
        usable = frame.history_valid and not fresh and self._previous is not None
        current = np.asarray(view_projection, dtype='d')
        reproject = np.identity(4)
        if usable:
            assert self._previous is not None
            reproject = np.linalg.inv(current) @ self._previous
        speed = camera_motion_pixels(reproject, (width, height)) if usable else 0.0
        weight = 1.0 / min(max(frame.accumulated, 0) + 1, max(1, history_length))

        inside_width, inside_height = frame.internal_size
        sigma = kernel_sigma(inside_width / width)
        # with no motion of its own the shader reads neither of the G-buffer's textures, and the scene stands in
        own_motion = motion is not None and surface is not None
        values: dict[str, Any] = {
            'reproject': reproject,
            'jitter': (2.0 * frame.jitter[0] / inside_width, 2.0 * frame.jitter[1] / inside_height,
                       1.0 if usable else 0.0, weight),
            'texel': (1.0 / width, 1.0 / height, 1.0 / inside_width, 1.0 / inside_height),
            'clip': (colour_box_sigmas(speed), 1.0 / (2.0 * sigma * sigma),
                     max(1, history_length) * 2.0 * math.pi * sigma * sigma, 1.0 if own_motion else 0.0),
        }

        read_texture = self._history[1 - self._write][0]
        write_texture, write_target = self._history[self._write]
        assert self._pass is not None
        own = (motion, surface) if motion is not None and surface is not None else (scene, scene)
        self._pass.run(write_target, values, (scene, depth, read_texture, *own))

        self._previous = current
        self._write = 1 - self._write
        return write_texture

    def release(self) -> None:
        """Give back every GL object; the next :meth:`resolve` makes them again."""
        self._release_history()
        self._block.release()
        held, self._pass = self._pass, None
        if held is not None:
            held.release()

    def _release_history(self) -> None:
        held, self._history = self._history, []
        self._size = None
        self._previous = None
        for texture, target in held:
            for object_ in (target, texture):
                try:
                    object_.delete()
                except Exception:
                    log.debug('deleting a temporal history object failed', exc_info=True)
