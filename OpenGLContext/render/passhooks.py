"""What a node asks of the pass that draws it, registered by the passes.

A node imports no render pass.  Where it needs something only a pass has, it asks here, and
:mod:`OpenGLContext.passes.renderpass`, which every context imports, registers the answer:

* the joint palette of the device that draws a context (:func:`skin_palette`);
* what a frame reads of a panorama, made ahead of the frame (:func:`prepare_panorama`).

:data:`OPEN_BATCHES` is what a node tells a pass: the compute work a device has recorded and not submitted.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Optional

#: What submits the compute passes recorded so far on a device, for a device that has a batch of them open
#: (``character.webgpuskeleton.dispatch_batch``): a skin palette that is made again waits for them, which write the buffer it replaces.
OPEN_BATCHES: dict[Any, Callable[[], None]] = {}

_skin_palette: Optional[Callable[[Any], Any]] = None
_panorama_preparer: Optional[Callable[[Any], object]] = None


def register_skin_palette(find: Callable[[Any], Any]) -> None:
    """Use ``find(context)`` as the joint palette of the device that draws a WebGPU ``context``."""
    global _skin_palette
    _skin_palette = find


def skin_palette(context: Any) -> Any:
    """The joint palette (:class:`~OpenGLContext.passes.webgpuskin.SkinPalette`) of the device that draws ``context``.

    Raises :class:`RuntimeError` where no pass has registered one.
    """
    if _skin_palette is None:
        raise RuntimeError('No render pass has registered a skin palette: import OpenGLContext.passes.renderpass')
    return _skin_palette(context)


def register_panorama_preparer(prepare: Callable[[Any], object]) -> None:
    """Call ``prepare(pixels)`` for a panorama that is made ready before the frame that installs it."""
    global _panorama_preparer
    _panorama_preparer = prepare


def prepare_panorama(pixels: Any) -> None:
    """Make what a frame reads of the panorama ``pixels``, where a pass has registered that it reads anything ahead.

    Safe on any thread.
    """
    if _panorama_preparer is not None:
        _panorama_preparer(pixels)
