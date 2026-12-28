"""How much a frame of one-ray-a-pixel reflections weighs against the frames before it, on every backend."""
from __future__ import annotations

from typing import Hashable, Optional

import numpy as np

__all__ = ['CHANGING_FRAME', 'NEW_FRAME', 'SETTLED_FRAME', 'TRACED_MOVING_FRAME', 'ReflectionSettling']

#: The share of the filtered result a new frame has once there is a history, while the camera moves.
NEW_FRAME = 0.3

#: The least a new frame of the reflections weighs against the frames before it, in a view whose camera and ray scene
#: stay as they are.
SETTLED_FRAME = 1.0 / 32.0

#: What a new frame of traced reflections weighs while the camera moves: a ray is one sample of a lobe, and a weight of
#: 0.3 leaves the grain of a rough metal or a wet road visible as confetti.
TRACED_MOVING_FRAME = 1.0 / 12.0

#: The least a new frame of traced reflections weighs where the camera stays and the ray scene or the lights change, as
#: they do under a car that drives past: the reflections of what does not move go on averaging while those of what does
#: are held to the rays about them.
CHANGING_FRAME = 1.0 / 16.0


class ReflectionSettling:
    """How much a frame of the reflections weighs against the frames before it, and the frames a still view still wants.

    The first frames of a traced view are averaged evenly, a new one weighing ``1 / (n + 1)`` after ``n`` frames, as far
    as the weights below allow.  Three views of a traced frame are then told apart:

    * A camera that moves weighs a new frame ``traced_moving``, enough to follow what the reflections slide over.
    * A camera that stays over a ray scene or lights that change weighs it ``1 / (n + 1)`` after ``n`` frames of the
      camera staying, down to ``changing``; the history is held to the rays about the pixel, which keeps the reflection
      of what moves from trailing.
    * A camera, ray scene and lights that all stay average their frames evenly, a new one weighing ``1 / (n + 1)`` after
      ``n`` still frames, down to ``least``: the rays of a rough lobe that now and then find something bright average
      out only over that many frames.  The history is then taken as it is.

    A frame with no ray scene, whose version is None, is never still: what moves on its screen is not counted.  While
    its camera stays it averages as a changing view does, with the history held to the rays about the pixel; while it
    moves it weighs :data:`~OpenGLContext.passes.screenspacereflections.NEW_FRAME` (``moving``).  Those are a mirror's
    weights; a rough surface's is :attr:`lobe_weight`, and its history is kept as it is.
    """

    def __init__(self, moving: float = NEW_FRAME, least: float = SETTLED_FRAME,
                 traced_moving: float = TRACED_MOVING_FRAME,
                 changing: float = CHANGING_FRAME) -> None:
        self.moving = moving
        self.least = least
        self.traced_moving = traced_moving
        self.changing = changing
        self._camera: Optional[np.ndarray] = None
        self._version: Optional[Hashable] = None
        self._still = 0
        self._camera_still = 0
        self._anchored = False
        #: What the last frame's rays weigh on a rough surface where they were walked on the screen: such a ray is one
        #: sample of the lobe, as a traced one is, and a mirror's is not.
        self.lobe_weight = 1.0
        #: The frames counted since the view was made or reset.
        self._age = 0
        self._counted = False

    def frame(self, camera: np.ndarray, version: Optional[Hashable]) -> float:
        """Count a frame drawn with the row-vector world-to-clip ``camera`` and traced against ``version``; the weight
        of its rays.

        ``version`` is equal from frame to frame while what the rays meet and are lit by stays as it is
        (:func:`~OpenGLContext.passes.device.rayreflections.lit_by`), and None for a frame whose rays are traced in the
        screen's depth, where what moves on the screen is not counted.
        """
        camera = np.asarray(camera, dtype=np.float64)
        moved = (
            self._camera is None
            or self._camera.shape != camera.shape
            or not bool((np.abs(camera - self._camera) <= 1e-7).all())
        )
        self._counted = version is not None
        self._camera_still = 0 if moved else self._camera_still + 1
        age, self._age = self._age, self._age + 1
        self._still = 0 if moved or version is None or version != self._version else self._still + 1
        self._anchored = moved and self._camera is not None and version is not None and version == self._version
        self._camera, self._version = camera, version
        self.lobe_weight = max(
            min(self.traced_moving, max(self.changing, 1.0 / (self._camera_still + 1))), 1.0 / (age + 1))
        if version is None:
            if moved:
                return self.moving
            return max(min(self.moving, max(self.changing, 1.0 / (self._camera_still + 1))), 1.0 / (age + 1))
        if self._still:
            weight = min(self.traced_moving, max(self.least, 1.0 / (self._still + 1)))
        elif moved:
            weight = self.traced_moving
        else:
            weight = min(self.traced_moving, max(self.changing, 1.0 / (self._camera_still + 1)))
        return max(weight, 1.0 / (age + 1))

    def reset(self) -> None:
        """Forget the view, as releasing the pass does."""
        self._camera = self._version = None
        self._still = self._camera_still = self._age = 0
        self.lobe_weight = 1.0
        self._counted = self._anchored = False

    @property
    def still(self) -> bool:
        """Whether the last frame's camera and ray scene were the frame before's."""
        return self._still > 0

    @property
    def anchored(self) -> bool:
        """Whether the camera moved in the last frame and the ray scene did not change."""
        return self._anchored

    @property
    def wanted(self) -> int:
        """The frames a view that stays as it is still wants before a new frame weighs ``least``; for frames with no ray
        scene, what a still camera wants.
        """
        if self._counted:
            return max(0, round(1.0 / self.least) - 1 - self._still)
        return max(0, round(1.0 / self.changing) - 1 - self._camera_still) if self._camera is not None else 0
