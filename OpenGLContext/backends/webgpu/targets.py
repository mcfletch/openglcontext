"""Render passes on a WebGPU device: :func:`begin_pass` begins one in a frame.

A pass draws into the textures it is given.  Where a ``rect`` is given its viewport and scissor
rectangle count from the lower left of the target, as a GL pass's do, and the pass turns them over for
WebGPU's top-left origin.
"""
from __future__ import annotations

from collections.abc import Sequence
from contextlib import AbstractContextManager
from types import TracebackType
from typing import Optional

from OpenGLContext.render.device import TargetIncomplete
from OpenGLContext.renderapi import rhi

__all__ = ['begin_pass']

Rect = tuple[int, int, int, int]


class _InRect(AbstractContextManager[rhi.RenderPassEncoder]):
    """A render pass whose viewport and scissor are ``rect``, counted from the lower left of a target ``height`` texels high."""

    def __init__(self, manager: AbstractContextManager[rhi.RenderPassEncoder], height: int, rect: Rect) -> None:
        self._manager = manager
        self._height = height
        self._rect = rect

    def __enter__(self) -> rhi.RenderPassEncoder:
        encoder = self._manager.__enter__()
        x, y, width, height = self._rect
        encoder.set_area(x, self._height - y - height, width, height)
        return encoder

    def __exit__(self, kind: Optional[type[BaseException]], error: Optional[BaseException],
                 trace: Optional[TracebackType]) -> Optional[bool]:
        return self._manager.__exit__(kind, error, trace)


def _check(color: Optional[rhi.Texture], depth: Optional[rhi.Texture], extra_colors: Sequence[rhi.Texture],
           level: int) -> tuple[int, int]:
    """The ``(width, height)`` of the pass; ``TargetIncomplete`` where its attachments are not one size or hold the wrong kind of texel."""
    sizes = []
    if color is not None:
        sizes.append((max(color.width >> level, 1), max(color.height >> level, 1)))
    sizes.extend((extra.width, extra.height) for extra in extra_colors)
    if depth is not None:
        sizes.append((depth.width, depth.height))
    for texture in (*((color,) if color is not None else ()), *extra_colors):
        if texture.format.startswith('depth'):
            raise TargetIncomplete('a depth texture is a colour attachment', 'INCOMPLETE_ATTACHMENT')
    if depth is not None and not depth.format.startswith('depth'):
        raise TargetIncomplete('a colour texture is the depth attachment', 'INCOMPLETE_ATTACHMENT')
    if not sizes:
        raise TargetIncomplete('the pass has no attachment', 'MISSING_ATTACHMENT')
    if len(set(sizes)) > 1:
        raise TargetIncomplete('the attachments are of different sizes: %s' % (sorted(set(sizes)),), 'INCOMPLETE_DIMENSIONS')
    return sizes[0]


def begin_pass(
    frame: rhi.Frame, color: Optional[rhi.Texture], depth: Optional[rhi.Texture] = None, *,
    clear: Optional[Sequence[float]] = (0.0, 0.0, 0.0, 1.0), keep_depth: bool = False,
    extra_colors: Sequence[rhi.Texture] = (), color_layer: int = 0, color_level: int = 0, depth_layer: int = 0,
    rect: Optional[Rect] = None, depth_read_only: bool = False,
) -> AbstractContextManager[rhi.RenderPassEncoder]:
    """A render pass in ``frame`` on device textures, as a ``with`` block that yields the pass's encoder.

    ``clear`` None keeps the colour (every colour attachment starts as ``clear`` says), ``keep_depth`` keeps the depth, and
    ``rect`` is the viewport and scissor in texels from the lower left.  With ``depth_read_only`` the depth is kept, tested
    against and not written, and the draws of the pass may sample it.  ``TargetIncomplete`` where the attachments do not make
    a set a pass draws into: a depth texture as colour, a colour texture as depth, or sizes that differ.
    """
    _width, height = _check(color, depth, extra_colors, color_level if color is not None else 0)
    manager = frame.render_pass(
        color, depth, clear=clear, depth_layer=depth_layer, color_layer=color_layer, color_level=color_level,
        keep_depth=keep_depth or depth_read_only, extra_colors=extra_colors, depth_read_only=depth_read_only)
    return manager if rect is None else _InRect(manager, height, rect)
