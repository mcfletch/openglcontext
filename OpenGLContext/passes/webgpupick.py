"""Picking on WebGPU: the id and depth targets, and the pointer's texels read from them.

A frame with pointer events draws its pickable surfaces once more into two targets, an ``r32uint``
target holding the id of the surface at each pixel and an ``r32float`` target holding its window
depth, with the nearest surface winning, as it does in the GL pass's selection buffer
(:mod:`OpenGLContext.passes.selectionbuffers`), by a depth buffer of its own.  The depth is a colour
target because a depth texture can be copied only whole.  An id is a place in the frame's table of
paths, from 1, and 0 is nothing.  The shader's side is ``fragment_pick`` of ``shaders/pbr_lit.wgsl`` and the pass's is
:meth:`~OpenGLContext.passes.webgpupass.WebGPUPass.pick`.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, NamedTuple, Optional

from OpenGLContext.renderapi import rhi

__all__ = ['DEPTH_FORMAT', 'ID_FORMAT', 'NOTHING', 'Pick', 'Targets', 'Z_FORMAT', 'pick_point', 'resolve', 'row_of']

ID_FORMAT = 'r32uint'
#: The window depth of each pixel's surface, and the depth buffer that chooses the nearest.
DEPTH_FORMAT = 'r32float'
Z_FORMAT = 'depth32float'
#: The id of no surface, which is what the id target is cleared to; the depth target is cleared to 0, which no
#: surface has, and a pixel with that depth is one nothing was drawn at.  A surface that cannot be picked is drawn
#: with the id 0, so that it hides what is behind it.
NOTHING = 0
FAR = 1.0
#: Events up to this many are read texel by texel; more are read from the whole targets at once.
TEXEL_READS = 4


class Pick(NamedTuple):
    """What one pointer event found: the path of the surface under it (empty over nothing) and the window depth."""

    path: Any
    depth: float


def pick_point(event: Any) -> tuple[int, int]:
    """The pixel of ``event`` in window coordinates, whose origin is the bottom left of the view."""
    x, y = event.getPickPoint()
    return int(x), int(y)


def row_of(y: int, height: int) -> int:
    """The row of a target, whose first row is the top, for a window ``y`` counted up from the bottom."""
    return height - 1 - y


class Targets:
    """The id and depth targets of a frame's size, and the depth buffer the pass tests against."""

    def __init__(self, device: rhi.Device, width: int, height: int) -> None:
        usage = rhi.TextureUsage.RENDER | rhi.TextureUsage.COPY_SRC
        self.device = device
        self.size = (width, height)
        self.ids = device.create_texture(width, height, ID_FORMAT, usage)
        self.depth = device.create_texture(width, height, DEPTH_FORMAT, usage)
        self.z = device.create_texture(width, height, Z_FORMAT, rhi.TextureUsage.RENDER)

    def read(self, points: Sequence[tuple[int, int]]) -> list[tuple[int, float]]:
        """``(id, depth)`` under each of ``points``, window coordinates; ``(0, 1)`` for one outside the targets."""
        width, height = self.size
        inside = [0 <= x < width and 0 <= y < height for x, y in points]
        if sum(inside) > TEXEL_READS:
            ids, depths = self.device.read_texture(self.ids), self.device.read_texture(self.depth)
            return [(int(ids[row_of(y, height), x, 0]), float(depths[row_of(y, height), x, 0])) if ok
                    else (NOTHING, FAR) for (x, y), ok in zip(points, inside)]
        found = []
        for (x, y), ok in zip(points, inside):
            if not ok:
                found.append((NOTHING, FAR))
                continue
            region = (x, row_of(y, height), 1, 1)
            found.append((int(self.device.read_texture(self.ids, region=region)[0, 0, 0]),
                          float(self.device.read_texture(self.depth, region=region)[0, 0, 0])))
        return found


def resolve(events: Sequence[Any], read: list[tuple[int, float]], paths: Sequence[Any]) -> list[Pick]:
    """What each of ``events`` found, from what was ``read`` under its pixel and the frame's table of ``paths``.

    An id past the table, as a stale read would give, finds nothing.  The depth is that of the nearest
    surface drawn at the pixel, a surface that cannot be picked included, and 1 where none was drawn.
    """
    found = []
    for _event, (ident, depth) in zip(events, read):
        path = paths[ident - 1] if 0 < ident <= len(paths) else []
        found.append(Pick(path, depth if depth > 0.0 else FAR))
    return found
