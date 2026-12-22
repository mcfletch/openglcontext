"""A window asked for in pixels.

A toolkit counts a window's size in logical units, and on a display scaled by 2 a window of 1920x1080 units has a
framebuffer of 3840x2160 pixels.  An application that asks for a 3840x2160 picture, a benchmark or a capture, and is given
a window of 3840x2160 units draws 7680x4320 pixels on such a display.  A definition with ``sizeInPixels`` names the framebuffer
it wants, and the window system makes the window the size that gives it: :func:`toolkit_size` for the size to ask for from
the primary monitor's scale, and :func:`fit` to correct it from the scale the window turned out to have.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any, Optional

__all__ = ['correction', 'fit', 'monitor_scale', 'toolkit_size']

#: How often :func:`fit` asks again after a resize, since a compositor tells a window its scale after it is shown.
ATTEMPTS = 3


def _usable(scale: Sequence[float]) -> bool:
    return all(math.isfinite(value) and value > 0.0 for value in scale)


def toolkit_size(pixels: Sequence[int], scale: Sequence[float]) -> tuple[int, int]:
    """The window size, in the toolkit's units, whose framebuffer is ``pixels`` on a display scaled by ``scale``.

    A scale that is not a positive number leaves the pixels as they are.
    """
    if not _usable(scale):
        scale = (1.0, 1.0)
    return (max(1, round(pixels[0] / scale[0])), max(1, round(pixels[1] / scale[1])))


def monitor_scale(glfw: Any) -> tuple[float, float]:
    """The content scale of the primary monitor, ``(1, 1)`` where there is none."""
    monitor = glfw.get_primary_monitor()
    if not monitor:
        return (1.0, 1.0)
    x, y = glfw.get_monitor_content_scale(monitor)
    return (float(x), float(y))


def correction(pixels: Sequence[int], window: Sequence[int], framebuffer: Sequence[int]) -> Optional[tuple[int, int]]:
    """The window size that gives ``pixels`` from the ratio the window has between its framebuffer and its size.

    None where the framebuffer is already ``pixels``, where the ratio is not known because the window has no size yet, and
    where the window is already that size.
    """
    if min(window) < 1 or min(framebuffer) < 1 or tuple(framebuffer) == tuple(pixels):
        return None
    wanted = toolkit_size(pixels, (framebuffer[0] / window[0], framebuffer[1] / window[1]))
    return None if wanted == tuple(window) else wanted


def fit(glfw: Any, window: Any, pixels: Sequence[int]) -> tuple[int, int]:
    """Resize ``window`` until its framebuffer is ``pixels``, or until asking again changes nothing; the framebuffer it has.

    The events are dispatched between asks, because the scale a window is on reaches it from the compositor.
    """
    for _ in range(ATTEMPTS):
        glfw.poll_events()
        wanted = correction(pixels, glfw.get_window_size(window), glfw.get_framebuffer_size(window))
        if wanted is None:
            break
        glfw.set_window_size(window, *wanted)
    framebuffer = glfw.get_framebuffer_size(window)
    return (int(framebuffer[0]), int(framebuffer[1]))
