"""Which size a reader of the viewport means while a frame is drawn at ``renderScale`` of the window's.

A ``taau`` frame is drawn into a scene target smaller than the window and resolved up to the window's
size (:mod:`OpenGLContext.passes.taapass`). Everything that follows the rasteriser reads the pass's
``viewport`` and gets the scene's size: the viewport and scissor, the transmission, scatter and OIT
targets, a volume's ray setup, a splat's footprint, a user shader's ``x3d_Viewport``.

A measure authored in the window's pixels reads the window's size instead, or it covers
``1 / renderScale`` times what it was authored to: a line's width and dash lengths, a point's size,
a particle's size, a screen-aligned font, a layout in pixels, and the pixel density a world-space
glyph is rasterised at (it follows the output, as the texture mip bias does). The readers ask
:func:`output_viewport` and :func:`pixel_scale`. A pass that does not draw at a scale answers
``viewport`` and 1, which is every pass but the flat one and every frame but a ``taau`` one.
"""
from __future__ import annotations

from typing import Any

__all__ = ['output_viewport', 'pixel_scale']


def output_viewport(mode: Any) -> Any:
    """``mode``'s viewport in the window's pixels: ``(x, y, width, height)``."""
    found = getattr(mode, 'outputViewport', None)
    return found() if callable(found) else mode.getViewport()


def pixel_scale(mode: Any) -> float:
    """How many of the scene's pixels one of the window's is, along the width: 1 at the window's size."""
    found = getattr(mode, 'drawingScale', None)
    return float(found()) if callable(found) else 1.0
