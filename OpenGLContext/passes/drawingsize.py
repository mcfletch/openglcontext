"""Which size a reader of the viewport means while a frame is drawn at ``quality.renderScale`` of the window's.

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

__all__ = ['configured_scale', 'current_scale', 'output_viewport', 'pixel_scale']


def output_viewport(mode: Any) -> Any:
    """``mode``'s viewport in the window's pixels: ``(x, y, width, height)``."""
    found = getattr(mode, 'outputViewport', None)
    return found() if callable(found) else mode.getViewport()


def configured_scale(context: Any) -> float:
    """The share of the window's size along each axis that ``context``'s frames are drawn at: its
    ``quality.renderScale`` where ``quality.temporalAA`` is ``taau``, else 1.

    Unlike :func:`pixel_scale` this is the setting, which an idle loop reads between frames, when no frame is being
    drawn.
    """
    from OpenGLContext import renderoptions  # noqa: PLC0415 kept with its use

    if renderoptions.option_choice(context, 'quality.temporalAA') != 'taau':
        return 1.0
    return min(1.0, max(0.1, renderoptions.option_number(context, 'quality.renderScale')))


def current_scale(context: Any) -> float:
    """The share of the window's size along each axis that the last frame of ``context`` was drawn at: the scale
    ``quality.adapt`` or the quality ladder has reached, and :func:`configured_scale` where the context has no frame's
    counts yet."""
    stats = getattr(context, 'renderStats', None)
    found = getattr(stats, 'renderScale', None)
    if isinstance(found, float) and 0.0 < found <= 1.0 and stats is not None:
        return found
    return configured_scale(context)


def pixel_scale(mode: Any) -> float:
    """How many of the scene's pixels one of the window's is, along the width: 1 at the window's size."""
    found = getattr(mode, 'drawingScale', None)
    return float(found()) if callable(found) else 1.0
