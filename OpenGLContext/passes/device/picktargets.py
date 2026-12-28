"""Picking on a render device: the id and depth targets, and the pointer's texels read from them.

A frame with pointer events draws its pickable surfaces once more into two targets, an ``r32uint`` target holding the id
of the surface at each pixel and an ``r32float`` target holding its window depth, with the nearest surface winning, as
it does in the GL pass's selection buffer (:mod:`OpenGLContext.passes.selectionbuffers`), by a depth buffer of its own.
 The depth is a colour target because a depth texture can be copied only whole.  An id is a place in the frame's table
of paths, from 1, and 0 is nothing.  The shader's side is ``fragment_pick`` of ``shaders/slang/pbr_lit.slang`` and the
pass's is :meth:`~OpenGLContext.passes.device.pickstage.DevicePicks.queue_picks`.

The texel under each pointer event is copied into a staging buffer by the frame that drew the targets
(:meth:`Targets.copy_out`) and read on a frame that follows, once the GPU has finished: a frame with a
pick does not wait for it.

See ``docs/renderapi.rst#webgpu-picking``.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, NamedTuple, Optional

from OpenGLContext.render.device import Device, Frame, Readback, TextureFormat, TextureUsage

__all__ = ['DEPTH_FORMAT', 'ID_FORMAT', 'NOTHING', 'Pick', 'PickRead', 'Targets', 'Z_FORMAT', 'pick_point', 'resolve',
           'row_of']

ID_FORMAT = TextureFormat.R32_UINT
#: The window depth of each pixel's surface, and the depth buffer that chooses the nearest.
DEPTH_FORMAT = TextureFormat.R32_FLOAT
Z_FORMAT = TextureFormat.DEPTH32_FLOAT
#: The id of no surface, which is what the id target is cleared to; the depth target is cleared to 0, which no
#: surface has, and a pixel with that depth is one nothing was drawn at.  A surface that cannot be picked is drawn
#: with the id 0, so that it hides what is behind it.
NOTHING = 0
FAR = 1.0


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


class PickRead:
    """The texels under a frame's pointer events, copied out by the frame and read once the GPU has finished it.

    Made by :meth:`Targets.copy_out`.  :meth:`ready` says whether :meth:`result` returns at once, and
    :meth:`result` is the ``(id, depth)`` under each point, ``(0, 1)`` for a point outside the targets.
    """

    def __init__(self, readback: Optional[Readback], inside: list[bool]) -> None:
        self._readback = readback
        self._inside = inside

    def ready(self) -> bool:
        return self._readback is None or self._readback.ready()

    def result(self) -> list[tuple[int, float]]:
        found: list[tuple[int, float]] = []
        if self._readback is None:
            return [(NOTHING, FAR) for _ in self._inside]
        ids, depths = self._readback.result()
        taken = 0
        for ok in self._inside:
            if not ok:
                found.append((NOTHING, FAR))
                continue
            found.append((int(ids[taken, 0]), float(depths[taken, 0])))
            taken += 1
        return found

    def release(self) -> None:
        if self._readback is not None:
            self._readback.release()


class Targets:
    """The id and depth targets of a frame's size, and the depth buffer the pass tests against."""

    def __init__(self, device: Device, width: int, height: int) -> None:
        usage = TextureUsage.RENDER | TextureUsage.COPY_SRC
        self.device = device
        self.size = (width, height)
        self.ids = device.create_texture(width, height, ID_FORMAT, usage)
        self.depth = device.create_texture(width, height, DEPTH_FORMAT, usage)
        self.z = device.create_texture(width, height, Z_FORMAT, TextureUsage.RENDER)

    def copy_out(self, frame: Frame, points: Sequence[tuple[int, int]]) -> PickRead:
        """Record the copies of the id and depth under each of ``points`` (window coordinates) into ``frame``.

        The copies run when the frame does, and nothing waits for them: the :class:`PickRead` is read on a
        later frame.  A point outside the targets reads as nothing, at the far depth.
        """
        width, height = self.size
        inside = [0 <= x < width and 0 <= y < height for x, y in points]
        texels = [(x, row_of(y, height)) for (x, y), ok in zip(points, inside) if ok]
        if not texels:
            return PickRead(None, inside)
        return PickRead(frame.read_texels([(self.ids, texels), (self.depth, texels)]), inside)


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
