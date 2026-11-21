"""Writing the frame's shared uniform blocks: fog, clip planes and the pass flags.

Each function writes every member of its block into the current context's shared
state and commits it, so a program that declares the block reads the values
whoever wrote them last.  ``before`` is called ahead of a change to the buffer, for
a caller that holds draws made with the old values (the shader program's draw queue).
There is no cache of the last value: a block shared by several writers holds what
the last of them wrote, and the commit compares against the buffer.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Callable, Optional

import numpy as np

from OpenGLContext.render import blocks, uniforms

__all__ = ['commit_clip_planes', 'commit_fog', 'commit_oit', 'commit_view_route']

Before = Optional[Callable[[], None]]


def commit_fog(mode: int, density: float, colour: Sequence[float], before: Before = None) -> None:
    """Set the frame's fog: ``mode`` is one of :mod:`OpenGLContext.scenegraph.fog`'s codes."""
    state = uniforms.shared_blocks().state(blocks.FOG)
    state.set('fogMode', int(mode))
    state.set('fogDensity', float(density))
    state.set('fogColor', np.asarray(tuple(colour)[:3], np.float32))
    state.commit(before)


def commit_clip_planes(planes: Any, before: Before = None) -> int:
    """Clip the draws that follow by ``planes``, ``(n, 4)``; answers how many of them clip.

    At most :data:`~OpenGLContext.render.blocks.MAX_CLIP_PLANES` are taken.  The planes are in
    the frame the caller draws in; none leaves a draw unclipped.
    """
    found = np.asarray(planes, np.float32).reshape(-1, 4)[:blocks.MAX_CLIP_PLANES]
    count = len(found)
    state = uniforms.shared_blocks().state(blocks.CLIP)
    state.set('clipPlaneCount', count)
    padded = np.zeros((blocks.MAX_CLIP_PLANES, 4), np.float32)
    padded[:count] = found
    state.set('clipPlanes', padded)
    state.commit(before)
    return count


def commit_oit(enabled: bool, before: Before = None) -> None:
    """Have the programs write the order-independent transparency targets' values, or stop."""
    state = uniforms.shared_blocks().state(blocks.PASS)
    state.set('oitPass', int(bool(enabled)))
    state.commit(before)


def commit_view_route(mask: int, strategy: str, before: Before = None) -> None:
    """Say which views the shared draws that follow reach: ``mask`` is a bit mask of view indices.

    The ``'vertex'`` strategy reads the views as a count and a list, which
    :func:`OpenGLContext.multiview.strategy.view_list` makes of the mask; any other reads the mask.
    """
    state = uniforms.shared_blocks().state(blocks.ROUTE)
    if strategy == 'vertex':
        from OpenGLContext.multiview.strategy import view_list  # noqa: PLC0415 multiview imports the passes
        count, indices = view_list(int(mask))
        state.set('viewCount', count)
        state.set('viewList', np.asarray(indices, np.int32))
    else:
        state.set('viewMask', int(mask))
    state.commit(before)
