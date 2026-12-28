"""Screen-space bounce light on a render device: the search, the filter and the correction of one view's frames.

The draws of :class:`~OpenGLContext.passes.screenspacegi.ScreenSpaceGI`, in Slang, on the G-buffer of
:mod:`OpenGLContext.passes.device.gbuffertargets` and the colour of the frame before
(:class:`~OpenGLContext.passes.device.colorhistory.ColorHistory`):

1. ``shaders/slang/ssgi_trace.slang`` searches two screen-space slices through each pixel at half the scene's size, and
   gathers the colour the surfaces it sees had a frame ago.
2. ``shaders/slang/ssgi_resolve.slang`` filters the estimates, radiance and coverage together, and blends them with the
   frame before.
3. ``shaders/slang/ssgi_apply.slang`` replaces the covered share of the image-based diffuse light by the seen colour
   times the surface's diffuse colour, and leaves the rest for ambient occlusion to scale.

A frame with no frame before it gathers nothing. A pixel no lit draw wrote (surface class 0) is left as it was.

A view that stays as it is is wanted for :data:`SETTLE_FRAMES` frames more (:attr:`ScreenBounce.converging`), which is
what a window that draws on demand keeps drawing until.
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from OpenGLContext.passes.device import framescene
from OpenGLContext.passes.screenspacegi import DEFAULT_RADIUS, NEW_FRAME
from OpenGLContext.passes.device.colorhistory import ColorHistory
from OpenGLContext.passes.device.gbuffertargets import GBufferTextures
from OpenGLContext.passes.device.fullscreenpass import COLOUR, DEPTH, SAMPLED, ScreenPass
from OpenGLContext.render.device import Device, Frame, Texture, TextureFormat, TextureUsage

__all__ = ['BLOCK_BYTES', 'DEFAULT_RADIUS', 'SETTLE_FRAMES', 'ScreenBounce', 'block']

#: The bytes of the uniform block the draws read: two matrices and three vectors.
BLOCK_BYTES = 2 * 64 + 3 * 16

#: The frames of a view that stays as it is that are wanted after the one that changed it: the filter keeps 1 -
#: :data:`NEW_FRAME` of its history, so after 16 frames 1% of the first estimate is left in it.
SETTLE_FRAMES = 16

_USAGE = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC | TextureUsage.COPY_DST


def block(projection: np.ndarray, eye_to_previous: np.ndarray, size: tuple[int, int], traced: tuple[int, int],
          radius: float,
          number: int, usable: bool, scales_specular: bool = False) -> bytes:
    """The uniform block of a frame ``size`` pixels across and high whose estimates are ``traced`` of it.

    ``projection`` is the row-vector matrix the frame was drawn with, ``eye_to_previous`` takes the eye of this frame to
    the clip of the frame before, and ``usable`` says that there is one.  ``scales_specular`` says the estimates are
    traced, and scale the image-based specular light by the diffuse light they found over the environment's.
    """
    matrix = np.asarray(projection, dtype=np.float64)
    return (framescene.matrix_bytes(framescene.inverse_of(matrix)) + framescene.matrix_bytes(eye_to_previous)
            + np.array([
        (radius, float(number % 64), 1.0 if usable else 0.0, NEW_FRAME),
        (1.0 / size[0], 1.0 / size[1], 1.0 / traced[0], 1.0 / traced[1]),
        (matrix[0][0], matrix[1][1], 1.0 if scales_specular else 0.0, 0.0)], dtype=np.float32).tobytes())


class ScreenBounce:
    """The search, the filter and the correction of one view's frames."""

    def __init__(self, device: Device, history: ColorHistory) -> None:
        self._device = device
        self.history = history
        rgba = TextureFormat.RGBA16_FLOAT
        self._trace = ScreenPass(device, 'ssgi_trace', 'trace_fragment', (rgba,), (DEPTH, COLOUR, COLOUR, SAMPLED),
                                 BLOCK_BYTES,
                                 filter='linear')
        self._resolve = ScreenPass(device, 'ssgi_resolve', 'resolve_fragment', (rgba,),
                                   (DEPTH, COLOUR, COLOUR, COLOUR, SAMPLED),
                                   BLOCK_BYTES, filter='linear')
        self._apply = ScreenPass(device, 'ssgi_apply', 'apply_fragment', (rgba, rgba, rgba),
                                 (COLOUR, DEPTH, COLOUR, COLOUR, COLOUR, COLOUR, COLOUR, COLOUR), BLOCK_BYTES)
        self._size: Optional[tuple[int, int]] = None
        self._textures: dict[str, Texture] = {}
        self._write = 0
        #: What the last traced frame saw, and how many frames in a row have seen the same since the one that changed
        #: it.
        self._seen: Optional[bytes] = None
        self._still = 0

    @property
    def converging(self) -> int:
        """The frames a view that stays as it is still wants for the filter to settle; 0 where nothing has been traced.
        """
        return 0 if self._seen is None else max(0, SETTLE_FRAMES - self._still)

    def _fit(self, size: tuple[int, int]) -> None:
        if self._size == size:
            return
        width, height = size
        half = (max(1, (width + 1) // 2), max(1, (height + 1) // 2))
        sizes = {'traced': half, 'filtered0': half, 'filtered1': half}
        self._textures = {name: self._device.create_texture(*extent, TextureFormat.RGBA16_FLOAT, _USAGE)
                          for name, extent in sizes.items()}
        for each in (self._trace, self._resolve, self._apply):
            each.release()
        self._size = size
        self._write = 0

    def apply(self, frame: Frame, scene: Texture, depth: Texture, gbuffer: GBufferTextures, projection: np.ndarray,
              model_view: np.ndarray, radius: float = DEFAULT_RADIUS, number: int = 0,
              ambient_diffuse: Optional[Texture] = None,
              ambient_specular: Optional[Texture] = None) -> tuple[Texture, Texture, Texture]:
        """Record the bounce light: ``scene`` with it gathered, and the image-based diffuse and specular light it leaves
        uncovered.

        This is :meth:`trace` and :meth:`correct` after it.
        """
        found = self.trace(frame, scene, depth, gbuffer, projection, model_view, radius, number)
        return self.correct(frame, scene, depth, gbuffer, projection, found, radius, number, ambient_diffuse,
                            ambient_specular)

    def correct(self, frame: Frame, scene: Texture, depth: Texture, gbuffer: GBufferTextures, projection: np.ndarray,
                found: Texture,
                radius: float = DEFAULT_RADIUS, number: int = 0, ambient_diffuse: Optional[Texture] = None,
                ambient_specular: Optional[Texture] = None) -> tuple[Texture, Texture, Texture]:
        """Record the light ``found`` by :meth:`trace` applied to ``scene``, and the image-based diffuse and specular
        light it leaves uncovered.

        ``ambient_diffuse`` and ``ambient_specular`` are the image-based light where it is not the G-buffer's;
        the specular light is passed on as it is. The textures answered are valid until the next call.
        """
        size = gbuffer.size
        targets = tuple(self._textures.get(name) or self._full(name, size)
                        for name in ('corrected', 'diffuse', 'specular'))
        probe = ambient_diffuse if ambient_diffuse is not None else gbuffer.ambient_diffuse
        reflected = ambient_specular if ambient_specular is not None else gbuffer.ambient_specular
        packed = block(projection, np.identity(4), size, (found.width, found.height), radius, number, False)
        self._apply.run(frame, targets, packed,
                        (scene, depth, gbuffer.normal, gbuffer.surface, probe, gbuffer.diffuse_colour, found,
                         reflected), clear=(0.0,) * 4)
        return targets[0], targets[1], targets[2]

    def _full(self, name: str, size: tuple[int, int]) -> Texture:
        """The target ``name`` of the frame's size, which a frame that applies the light with the reflections and the
        occlusion has none of.
        """
        made = self._textures[name] = self._device.create_texture(*size, TextureFormat.RGBA16_FLOAT, _USAGE)
        return made

    def trace(self, frame: Frame, scene: Texture, depth: Texture, gbuffer: GBufferTextures, projection: np.ndarray,
              model_view: np.ndarray, radius: float = DEFAULT_RADIUS, number: int = 0,
              seen: Optional[bytes] = None) -> Texture:
        """Record the search and its filter: the light seen from each pixel, at half the frame's size, valid until the
        next call.

        ``projection`` is what the frame was drawn with and ``model_view`` the camera's world-to-eye matrix, in the
        row-vector convention, without jitter. ``scene`` is the frame's lit colour, bound where there is no frame before
        to read. ``seen`` is equal from frame to frame while the view and its lights stay as they are
        (:attr:`converging`), and is the two matrices where none is given.
        """
        size = gbuffer.size
        self._fit(size)
        found = self.history.eye_to_previous(model_view)
        previous_colour = self.history.texture
        usable = found is not None and previous_colour is not None
        if seen is None:
            seen = np.asarray(projection).tobytes() + np.asarray(model_view).tobytes()
        self._still = self._still + 1 if usable and seen == self._seen else 0
        self._seen = seen
        traced = self._textures['traced']
        previous = self._textures['filtered%d' % (1 - self._write)]
        written = self._textures['filtered%d' % self._write]
        packed = block(projection, found if found is not None else np.identity(4), size, (traced.width, traced.height),
                       radius, number, usable)
        self._trace.run(frame, (traced,), packed, (depth, gbuffer.normal, gbuffer.surface,
                                                   previous_colour if previous_colour is not None else scene),
                                                   clear=(0.0,) * 4)
        self._resolve.run(frame, (written,), packed, (depth, gbuffer.normal, gbuffer.surface, traced, previous),
                          clear=(0.0,) * 4)
        self._write = 1 - self._write
        return written

    def debug_textures(self) -> dict[str, Texture]:
        """The trace, the filtered result, the corrected colour and the diffuse light left uncovered, by name, for
        :mod:`~OpenGLContext.passes.device.debugtargets`.
        """
        if not self._textures:
            return {}
        found: dict[str, Texture] = {name: self._textures[name] for name in ('traced', 'corrected', 'diffuse')
                                     if name in self._textures}
        return {**found, 'filtered': self._textures['filtered%d' % (1 - self._write)]}

    def release(self) -> None:
        """Give back the targets; the next call makes them again."""
        for each in (self._trace, self._resolve, self._apply):
            each.release()
        self._textures = {}
        self._size = None
        self._seen, self._still = None, 0
