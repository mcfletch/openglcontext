"""How many cascades a directional light's shadows have in a frame, from the frame rate.

A cascade is another depth pass over the casters, so the count is a cost the frame rate pays for: one cascade, then a second
once the frame rate has been above :data:`FPS_UP` for :data:`UP_FRAMES` frames, and one fewer as soon as it falls to
:data:`FPS_DOWN`, with no climbing again for :data:`COOLDOWN` frames.  The GL pass's controller
(``shadowpool._CascadeControllerMixin``) takes its thresholds from here, and the WebGPU pass counts with a :class:`CascadeCount`.
A count a definition pins (``shadowCascades``, ``OPENGLCONTEXT_SHADOW_CASCADES``) bypasses all of it.  Nothing here touches a graphics API.
"""
from __future__ import annotations

__all__ = ['COOLDOWN', 'CascadeCount', 'FPS_DOWN', 'FPS_UP', 'UP_FRAMES']

#: The frame rate a cascade is added above, once it has held for :data:`UP_FRAMES` frames.
FPS_UP = 90.0
#: The frame rate a cascade is shed at.
FPS_DOWN = 60.0
#: Frames the frame rate has to stay above :data:`FPS_UP` before a cascade is added.
UP_FRAMES = 45
#: Frames after a cascade is shed before one is added again.
COOLDOWN = 600


class CascadeCount:
    """The count a frame draws, which the frame rate moves one cascade at a time."""

    def __init__(self) -> None:
        #: The cascades of the last frame.
        self.count = 1
        self._streak = 0
        self._cooldown = 0

    def next(self, fps: float, ceiling: int) -> int:
        """The cascades of a frame drawn after ``fps`` frames a second (0 where it is not known), at most ``ceiling``."""
        current = max(1, min(self.count, ceiling))
        if self._cooldown > 0:
            self._cooldown -= 1
        if fps and fps < FPS_DOWN and current > 1:
            current -= 1
            self._streak = 0
            self._cooldown = COOLDOWN
        elif fps > FPS_UP and current < ceiling and self._cooldown == 0:
            self._streak += 1
            if self._streak >= UP_FRAMES:
                current += 1
                self._streak = 0
        else:
            self._streak = 0
        self.count = current
        return current
