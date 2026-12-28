"""The filter and accumulation of traced samples, for the passes that trace a few rays a pixel at half resolution.

:class:`RayFilter` runs ``shaders/slang/ao_resolve.slang`` (or another module with its bindings, given as ``module``)
over a texture of samples (one pixel for each 2 x 2 of the frame): each pixel takes its neighbours weighted by their
distance, depth and normal, and the result is blended with the frame before, found where the surface was, within the
range of the samples around it.  The first frames of a view are averaged evenly, later ones weigh :data:`NEW_FRAME`, and
in a view whose camera and scene stay as they are the frames go on being averaged evenly, down to :data:`SETTLED_FRAME`
a frame (:func:`frame_weight`).  The history is a half float, whose step is larger than what a frame at that weight
moves it once it is close to what the rays find; it is stored rounded up or down at random so that it moves by the
weight on average (``shaders/slang/_half_rounding.slang``), and a still view settles on the mean of its frames.  Traced
occlusion (:mod:`~OpenGLContext.passes.device.rayocclusion`) and traced global illumination
(:mod:`~OpenGLContext.passes.device.raybounce`) are filtered by it.  It names no graphics API.
"""
from __future__ import annotations

import weakref
from collections.abc import Callable, Hashable
from typing import NamedTuple, Optional

import numpy as np

from OpenGLContext.passes.device import framescene
from OpenGLContext.passes.device.gbuffertargets import GBufferTextures
from OpenGLContext.passes.device.fullscreenpass import COLOUR, DEPTH, SAMPLED, ScreenPass
from OpenGLContext.render.device import Device, Frame, Texture, TextureFormat, TextureUsage

__all__ = ['FRAME_NUMBERS', 'NEW_FRAME', 'RESOLVE_BYTES', 'SETTLE', 'SETTLED_FRAME', 'Guides', 'MOVED_FRAME',
           'RayFilter', 'RayGuide', 'frame_weight', 'guide_of', 'resolve_block',
           'view_weight']

#: The bytes of the filter's uniform block: two matrices and two vectors.
RESOLVE_BYTES = 2 * 64 + 2 * 16
#: The least a new frame weighs against the frames before it while the scene changes.
NEW_FRAME = 0.08
#: The least a new frame weighs while the camera moves over a scene that stays as it is: the light a surface receives is
#: what it was.
MOVED_FRAME = 1.0 / 32.0
#: The least a new frame weighs in a view whose camera and scene stay as they are: the light of a room lit by its
#: bounces alone is grain that averages out over this many frames.
SETTLED_FRAME = 1.0 / 64.0
#: The frames drawn with the camera and the scene where they are before the grain is gone, which a still view asks for.
SETTLE = 64


def frame_weight(age: int, still: int) -> float:
    """What a new frame weighs against the ``age`` frames before it, of which the last ``still`` had the camera and the
    scene it has.

    The first frames are averaged evenly, and later ones weigh :data:`NEW_FRAME`, enough to follow what changes; the
    frames of a still view go on being averaged evenly, down to :data:`SETTLED_FRAME`.
    """
    least = min(NEW_FRAME, max(SETTLED_FRAME, 1.0 / (still + 1)))
    return max(least, 1.0 / (age + 1))


def view_weight(age: int, unchanged: int, still: int, moved: bool) -> float:
    """What a new frame weighs where the last ``unchanged`` of the ``age`` frames before had the scene it has, and
    ``still`` the camera too.

    :func:`frame_weight` of the scene, which a camera that moves does not raise past :data:`MOVED_FRAME`; a camera that
    stops goes on at that weight until its own frames average below it.
    """
    floor = MOVED_FRAME if moved else min(MOVED_FRAME, max(SETTLED_FRAME, 1.0 / (still + 1)))
    return max(frame_weight(age, unchanged), floor)


_USAGE = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC


#: The frame numbers the rounding of the history is drawn from, which a float holds exactly.
FRAME_NUMBERS = 1 << 24


def resolve_block(drawn: np.ndarray, eye_to_previous: Optional[np.ndarray], size: tuple[int, int], weight: float,
                  stride: int = 1, accumulate: bool = True, number: int = 0) -> bytes:
    """The filter's uniform block for a frame ``size`` pixels, drawn with the row-vector projection ``drawn``.

    ``eye_to_previous`` takes the eye of this frame to the clip of the frame before, None where there is none, and
    ``weight`` is what this frame weighs against it.  ``stride`` is the pixels between the neighbours a draw takes and
    ``accumulate`` whether it blends its result with the frame before, for the modules that take them.  ``number`` is
    the frame's number, from which the shader draws the rounding of the history it stores
    (``shaders/slang/_half_rounding.slang``), taken modulo :data:`FRAME_NUMBERS`.
    """
    previous = np.identity(4) if eye_to_previous is None else eye_to_previous
    return (framescene.matrix_bytes(framescene.inverse_of(np.asarray(drawn, dtype=np.float64)))
            + framescene.matrix_bytes(previous)
            + np.array([(1.0 / size[0], 1.0 / size[1], float(int(number) % FRAME_NUMBERS), 0.0),
                        (0.0 if eye_to_previous is None else 1.0, weight, float(stride), 1.0 if accumulate else 0.0)],
                        dtype=np.float32).tobytes())


class Guides(NamedTuple):
    """The textures of :class:`RayGuide`, each half the frame's size."""

    #: The shading normal in xyz and the distance in front of the eye in w, 0 where the pixel is not a surface the rays
    #: are traced for.
    shading: Texture
    #: The roughness in x and the surface class in y, 0 where the shading guide is.
    surface: Texture


class RayGuide:
    """What the filters of a frame weigh neighbours by, read once for a target half the frame's size.

    ``shaders/slang/rt_gi_guide.slang`` writes the :class:`Guides`, so that a pass reads one texel of them for each
    neighbour where it would read the depth, the normal and the surface class of the G-buffer and rebuild the position.
     The passes of a view that ask for the guides of a frame share one drawing of them: :func:`guide_of` answers the
    view's :class:`RayGuide`.  The guides of the drawing before are kept (:attr:`previous`), which a filter checks the
    frame before against.
    """

    def __init__(self, device: Device) -> None:
        self._device = device
        formats = (TextureFormat.RGBA16_FLOAT,) * 2
        self._pass = ScreenPass(device, 'rt_gi_guide', 'guides_fragment', formats, (DEPTH, COLOUR, COLOUR),
                                RESOLVE_BYTES)
        self._sets: list[Guides] = []
        self._turn = 0
        self._drawings = 0
        self._drawn: tuple[Callable[[], Optional[Frame]], Optional[Texture], int] = (_NO_FRAME, None, -1)

    @property
    def previous(self) -> Optional[Guides]:
        """The guides of the drawing before the last, None where there was none at this size."""
        return self._sets[1 - self._turn] if self._drawings > 1 else None

    def run(self, frame: Frame, depth: Texture, gbuffer: GBufferTextures, drawn: np.ndarray) -> Guides:
        """Record the pass over the frame's ``depth`` and ``gbuffer``, drawn with the row-vector projection ``drawn``,
        unless it is recorded in ``frame`` already.
        """
        half = (max(1, (depth.width + 1) // 2), max(1, (depth.height + 1) // 2))
        if not self._sets or (self._sets[0].shading.width, self._sets[0].shading.height) != half:
            self._sets = [Guides(*(self._device.create_texture(*half, TextureFormat.RGBA16_FLOAT, _USAGE)
                                   for _ in range(2))) for _ in range(2)]
            self._pass.release()
            self._drawn = (_NO_FRAME, None, -1)
            self._drawings = 0
        if self._drawn[0]() is frame and self._drawn[1] is depth and self._drawn[2] == gbuffer.written:
            return self._sets[self._turn]
        self._turn = 1 - self._turn
        self._drawings += 1
        current = self._sets[self._turn]
        self._pass.run(frame, tuple(current), resolve_block(drawn, None, (depth.width, depth.height), 1.0),
                       (depth, gbuffer.normal, gbuffer.surface), clear=(0.0,) * 4)
        self._drawn = (weakref.ref(frame), depth, gbuffer.written)
        return current

    def debug_textures(self) -> dict[str, Texture]:
        """The shading guide of the last drawing as ``guide``, for :mod:`~OpenGLContext.passes.device.debugtargets`;
        empty before a drawing.
        """
        return {'guide': self._sets[self._turn].shading} if self._drawings else {}

    def release(self) -> None:
        """Give back the targets; the next call makes them again."""
        self._pass.release()
        self._sets = []
        self._drawings = 0
        self._drawn = (_NO_FRAME, None, -1)


def _NO_FRAME() -> None:
    """The frame of a guide that has not been drawn."""
    return None


_GUIDES: weakref.WeakKeyDictionary[GBufferTextures, RayGuide] = weakref.WeakKeyDictionary()


def guide_of(device: Device, gbuffer: GBufferTextures) -> RayGuide:
    """The guides of the view whose G-buffer is ``gbuffer``, which its passes share."""
    found = _GUIDES.get(gbuffer)
    if found is None:
        found = _GUIDES[gbuffer] = RayGuide(device)
    return found


class RayFilter:
    """One view's samples filtered, and what has accumulated of them."""

    def __init__(self, device: Device, module: str = 'ao_resolve', strides: tuple[int, ...] = (1,),
                 guided: bool = True) -> None:
        self._device = device
        self._strides = strides
        self._guided = guided
        #: The module reads a texture of normals and distances (``run``'s ``guide``) in place of the G-buffer where it
        #: is guided.
        inputs = (COLOUR, COLOUR, SAMPLED, COLOUR) if guided else (DEPTH, COLOUR, COLOUR, COLOUR, SAMPLED)
        #: A pass writes one uniform block for the draws of a frame, so each draw of the frame (one for each stride) is
        #: a pass of its own.
        self._resolves = [ScreenPass(device, module, 'resolve_fragment', (TextureFormat.RGBA16_FLOAT,), inputs,
                                     RESOLVE_BYTES, filter='linear')
                          for _ in strides]
        self._textures: Optional[tuple[Texture, Texture]] = None
        #: Where the draws before the last leave their result, which the next takes in place of the samples: each draw
        #: writes the other of the two from the one it reads.
        self._between: tuple[Texture, ...] = ()
        self._write = 0
        #: The model-view and projection of the frame before, and how many frames have accumulated.
        self._camera: Optional[np.ndarray] = None
        self._age = 0
        self._serial: Hashable = 0
        self._still = 0
        self._unchanged = 0

    @property
    def converging(self) -> int:
        """The frames still wanted of a view that stays as it is before its grain is gone."""
        return max(0, SETTLE - self._still)

    def debug_textures(self) -> dict[str, Texture]:
        """The texture the last :meth:`run` wrote, as ``filtered``, for
        :mod:`~OpenGLContext.passes.device.debugtargets`.
        """
        if self._textures is None or self._age == 0:
            return {}
        return {'filtered': self._textures[1 - self._write]}

    def fit(self, samples: Texture) -> None:
        """Make the targets the size of ``samples``, forgetting what had accumulated where that is another size."""
        size = (samples.width, samples.height)
        if self._textures is None or (self._textures[0].width, self._textures[0].height) != size:
            self._textures = (self._device.create_texture(*size, TextureFormat.RGBA16_FLOAT, _USAGE),
                              self._device.create_texture(*size, TextureFormat.RGBA16_FLOAT, _USAGE))
            self._between = tuple(self._device.create_texture(*size, TextureFormat.RGBA16_FLOAT, _USAGE)
                                  for _ in range(min(len(self._strides) - 1, 2)))
            for each in self._resolves:
                each.release()
            self._camera, self._age, self._write, self._unchanged = None, 0, 0, 0

    def run(self, frame: Frame, depth: Texture, gbuffer: GBufferTextures, samples: Texture, drawn: np.ndarray,
            model_view: np.ndarray,
            projection: np.ndarray, serial: Hashable, guide: Optional[Texture] = None,
            previous_guide: Optional[Texture] = None) -> Texture:
        """Record the filter over ``samples``; the filtered and accumulated texture, valid until the next call.

        ``drawn`` is the row-vector projection the frame was drawn with, ``model_view`` and ``projection`` the camera's
        without jitter, and ``serial`` is equal from frame to frame while nothing the samples depend on changes (the
        scene they were traced against, and the lights where they are lit).  A guided filter reads ``guide`` (the size
        of ``samples``) in place of ``depth`` and the G-buffer, and takes the frame before only where
        ``previous_guide``, the guide of that frame, says the surface is where it was: a pixel whose distance there
        differs from its own has been uncovered, and starts again.
        """
        self.fit(samples)
        assert self._textures is not None
        written, previous = self._textures[self._write], self._textures[1 - self._write]
        model_view = np.asarray(model_view, dtype=np.float64)
        eye_to_world = framescene.inverse_of(model_view)
        camera = model_view @ np.asarray(projection, dtype=np.float64)
        moved = self._camera is None or not bool((np.abs(camera - self._camera) <= 1e-7).all())
        changed = self._serial != serial
        self._still = 0 if moved or changed else self._still + 1
        self._unchanged = 0 if changed else self._unchanged + 1
        eye_to_previous = None if self._camera is None else eye_to_world @ self._camera
        weight = view_weight(self._age, self._unchanged, self._still, moved)
        size = (depth.width, depth.height)
        source = samples
        for number, stride in enumerate(self._strides):
            last = number == len(self._strides) - 1
            target = written if last else self._between[number % len(self._between)]
            # A draw before the last leaves the pixels' own light to the frame before, which only the last reads.
            inputs = (
                (guide, source, previous, previous_guide if previous_guide is not None else guide)
                if self._guided and guide is not None
                else (depth, gbuffer.normal, gbuffer.surface, source, previous)
            )
            self._resolves[number].run(frame, (target,), resolve_block(drawn, eye_to_previous, size, weight, stride,
                                                                       last, self._age),
                                         inputs)
            source = target
        self._camera, self._serial = camera, serial
        self._age += 1
        self._write = 1 - self._write
        return written

    def release(self) -> None:
        """Give back the targets; the next call makes them again, with no frame before."""
        for each in self._resolves:
            each.release()
        self._textures = self._camera = None
        self._between = ()
        self._age = self._still = self._unchanged = self._write = 0
