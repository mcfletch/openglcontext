"""The motion of the shapes that move on their own, on WebGPU.

A frame resolved over time (``temporalAA``) moves each pixel's history by the camera's motion. A shape that moves on its own
needs its own: where its surface point projected in the frame before, less where it projects now. The G-buffer has no room for it
(its six attachments take the 32 bytes a sample a device guarantees, and a seventh makes 36), so the motion is a pass of its own,
drawn after the colour passes:

- :class:`ShapeHistory` keeps each shape's world transform from one resolved frame to the next, by a token on the shape's path,
  with the camera's model-view and projection of the frame before. A shape whose transform changed has moved; the rest are carried
  by the camera, which the resolve's own reprojection already follows.
- The pass draws only the opaque lit draws that moved, each on its own, into a texture of the scene's size (:class:`MotionTexture`),
  against the depth the colour passes left held read-only and tested for equality. The fragment entry ``fragment_motion`` of
  ``shaders/pbr_lit.wgsl`` writes the shift in normalised device coordinates in red and green and 1 in alpha, from a table
  (:func:`table`) of this frame's projection, the frame before's, and the model-view each moved draw had.
- ``shaders/taa_resolve.wgsl`` reads the texture at the nearest depth of each pixel's neighbourhood; where its alpha is 1 the history is
  found by that motion in place of the camera's.

A draw with no motion of its own is left out: an instanced group, a crowd, an octahedral impostor, water and a draw of the triangles'
edges or corners are moved by the camera. A skinned draw moves by its model-view; the pose it changed to is not carried.
"""
from __future__ import annotations

from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.passes import webgpugbuffer, webgpuscene
from OpenGLContext.render.device import BindingKind, BindingLayout, Device, ShaderStages, Texture, TextureFormat, TextureUsage

__all__ = ['FORMAT', 'ENTRY', 'CONSTANTS', 'DEPTH', 'FRAME_BINDING', 'MotionTexture', 'Moved', 'ShapeHistory', 'table', 'token_of',
           'unsupported_reason']

#: The format of the motion texture: the shift in x and y, 0, and 1 where a draw wrote it.
FORMAT = TextureFormat.RGBA16_FLOAT

#: The fragment entry of ``pbr_lit.wgsl`` the pass draws with, and the override that skips the lights in its pipelines.
ENTRY = 'fragment_motion'
CONSTANTS = dict(webgpugbuffer.CONSTANTS)

#: The pass's depth state: equal to what the colour passes left.
DEPTH = webgpugbuffer.DEPTH

#: Where the pass's pipelines read the table, in the frame's bind group.
FRAME_BINDING = BindingLayout(1, BindingKind.STORAGE, ShaderStages.FRAGMENT)


def unsupported_reason(device: Device) -> Optional[str]:
    """Why ``device`` cannot draw the motion pass, or None where it can."""
    if not device.can_render_to(FORMAT):
        return 'the device cannot render to %s' % (FORMAT.value,)
    return None


def table(clip: Any, clip_before: Any, model_views: Any) -> bytes:
    """The bytes ``motion_table`` of ``pbr_lit.wgsl`` reads: this frame's projection and the frame before's, in WebGPU's clip space, then each moved draw's previous model-view."""
    return (webgpuscene.matrix_bytes(clip) + webgpuscene.matrix_bytes(clip_before)
            + b''.join(webgpuscene.matrix_bytes(each) for each in model_views))


class MotionTexture:
    """The texture the motion pass draws into, ``size`` pixels across and high."""

    def __init__(self, device: Device, size: tuple[int, int]) -> None:
        self.size = size
        self.texture: Texture = device.create_texture(*size, FORMAT, TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC)


def token_of(path: Any) -> object:
    """The object that stands for ``path`` from one frame to the next, made at the first call.

    A path is a list, which cannot key a table, and a frame's paths are those of the scene, kept as long as the scene is.
    """
    token = getattr(path, '_motion_token', None)
    if token is None:
        token = object()
        path._motion_token = token
    return token


class Moved(NamedTuple):
    """The draws of a frame that moved on their own since the frame before."""

    #: The places of those draws in the list the frame was asked about.
    rows: list[int]
    #: The model-view each had in the frame before, ``(n, 4, 4)``.
    model_views: np.ndarray
    #: The unjittered projection of the frame before.
    projection: np.ndarray


class ShapeHistory:
    """Each shape's world transform and the camera of the frame before the one being planned."""

    def __init__(self) -> None:
        self._tokens: list[object] = []
        self._worlds: np.ndarray = np.zeros((0, 4, 4))
        self._camera: Optional[tuple[np.ndarray, np.ndarray]] = None

    def forget(self) -> None:
        """Drop what the frame before held: the next frame has nothing to compare with."""
        self._tokens = []
        self._worlds = np.zeros((0, 4, 4))
        self._camera = None

    def step(self, tokens: list[object], worlds: list[Any], model_view: Any, projection: Any) -> Moved:
        """The draws whose ``worlds`` differ from the ones their ``tokens`` had a frame ago, and what the frame is kept as for the next.

        ``model_view`` and ``projection`` are the camera's of this frame, the projection without a jitter. A token not seen in the frame
        before has not moved; nor has any draw in the first frame.
        """
        current = np.asarray(worlds, dtype=np.float64).reshape(-1, 4, 4)
        camera, before, held = self._camera, self._tokens, self._worlds
        self._tokens, self._worlds = list(tokens), current
        self._camera = (np.asarray(model_view, dtype=np.float64), np.asarray(projection, dtype=np.float64))
        none = Moved([], np.zeros((0, 4, 4)), np.identity(4))
        if camera is None or not len(current) or not before:
            return none
        found = self._previous_of(tokens, before, held)
        if found is None:
            return none
        rows, then = found
        differs = np.any(then != current[rows], axis=(1, 2))
        return Moved([int(row) for row in rows[differs]], np.matmul(then[differs], camera[0]), camera[1])

    @staticmethod
    def _previous_of(tokens: list[object], before: list[object], held: np.ndarray) -> Optional[tuple[np.ndarray, np.ndarray]]:
        """The rows of this frame's draws that were drawn in the frame before, and the transform each had then; None where none were."""
        if len(before) == len(tokens) and all(a is b for a, b in zip(before, tokens, strict=True)):
            return np.arange(len(tokens)), held
        index = {token: row for row, token in enumerate(before)}
        pairs = [(row, index[token]) for row, token in enumerate(tokens) if token in index]
        if not pairs:
            return None
        now = np.array([each[0] for each in pairs])
        then = np.array([each[1] for each in pairs])
        return now, held[then]
