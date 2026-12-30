"""A light-probe grid over the whole scene, laid and kept fresh by the render pass -- no GL.

``gi.sceneProbeGrid`` gives a scene with no :class:`~OpenGLContext.scenegraph.lightprobegrid.LightProbeGrid` of its own
one the pass holds: a grid over the scene's bounding box, captured :data:`PER_FRAME` probes a frame as any grid with
``probesPerFrame`` is (:mod:`OpenGLContext.passes.probegridbake`). A capture draws the scene as the frame does, so a
glowing surface lights what is about it through the probes, the walls of a room stand between its surfaces and the sky,
and each sweep of the grid adds the light of one more bounce. That is the diffuse light a device frame's traced
irradiance cache gives, at the probes' resolution and without the cache's rays.

:func:`grid_layout` places the probes: :data:`SPACING` apart, or farther where the box would take more than
:data:`MOST_PROBES`, and half a spacing in from each face of the box so that none stands in the walls of a room whose
box it is; the grid's ``margin`` is that half spacing, so it lights the walls fully. :class:`SceneGrid` holds the node
from frame to frame and makes another where the box changes.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple, Optional

import numpy as np

from OpenGLContext.passes import probegrid
from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid

__all__ = ['MOST_PROBES', 'PER_FRAME', 'SPACING', 'GridLayout', 'SceneGrid', 'bias_for', 'grid_layout']

#: The distance between probes in metres where the scene's box allows it.
SPACING = 0.5
#: The most probes the grid has: a larger box spaces them farther apart.
MOST_PROBES = 1024
#: The probes captured a frame, each six draws of the scene into a cube of 64 texels a face.
PER_FRAME = 8

#: A corner of the box is the same one within this share of its size.
_SAME_BOX = 1e-6

Box = tuple[Sequence[float], Sequence[float]]


class GridLayout(NamedTuple):
    """Where a :class:`LightProbeGrid` over a box puts its probes: its ``center`` and ``size`` in metres and its
    ``resolution``, and the ``margin`` from the outermost probes to the box's faces, which the grid lights fully."""

    center: tuple[float, float, float]
    size: tuple[float, float, float]
    resolution: tuple[int, int, int]
    margin: float


def grid_layout(minimum: Sequence[float], maximum: Sequence[float], spacing: float = SPACING,
                most: int = MOST_PROBES) -> Optional[GridLayout]:
    """The probes of a grid over the box from ``minimum`` to ``maximum`` (world metres), or None for a box with no room
    in it.

    The probes are ``spacing`` apart, or farther apart by one factor on every axis where there would be more than
    ``most``, and half a spacing in from each face of the box.  An axis shorter than a spacing has one probe at its
    middle; on a box with no height it is half a spacing above the box.
    """
    low = np.asarray(minimum, dtype=np.float64).reshape(3)
    high = np.asarray(maximum, dtype=np.float64).reshape(3)
    if not (np.isfinite(low).all() and np.isfinite(high).all()) or (high < low).any():
        return None
    extent = high - low
    if not (extent > 0.0).any() or spacing <= 0.0 or most < 1:
        return None
    step = float(spacing)
    while True:
        inside = np.maximum(extent - step, 0.0)
        counts = np.rint(inside / step).astype(np.int64) + 1
        if int(np.prod(counts)) <= most:
            break
        step *= max(1.01, (float(np.prod(counts)) / most) ** (1.0 / max(1, int((counts > 1).sum()))))
    centre = (low + high) / 2.0
    centre = np.where(extent > 0.0, centre, centre + step / 2.0)
    return GridLayout(
        (float(centre[0]), float(centre[1]), float(centre[2])),
        (float(inside[0]), float(inside[1]), float(inside[2])),
        (int(counts[0]), int(counts[1]), int(counts[2])), step / 2.0)


def bias_for(spacing: float) -> float:
    """The distance in metres a receiver is moved along its normal before a lookup in a grid of probes ``spacing``
    apart.

    :data:`~OpenGLContext.passes.probegrid.DEFAULT_BIAS` at :data:`SPACING`, and the same share of the spacing at any
    other: a receiver near a wall, against probes spread farther apart, is otherwise lit by the probes behind the wall.
    """
    return probegrid.DEFAULT_BIAS * max(float(spacing), SPACING) / SPACING


class SceneGrid:
    """The grid the pass holds for a scene: the same node while the scene keeps its box, so its probes keep their light.
    """

    def __init__(self) -> None:
        self._box: Optional[np.ndarray] = None
        self._node: Optional[LightProbeGrid] = None

    @property
    def node(self) -> Optional[LightProbeGrid]:
        """The grid last laid out, or None."""
        return self._node

    def grid_for(self, box: Optional[Box]) -> Optional[LightProbeGrid]:
        """The grid over ``box``, ``(minimum, maximum)`` in world metres, or None where there is no box or no room in
        it.
        """
        if box is None:
            self._box = self._node = None
            return None
        corners = np.asarray(box, dtype=np.float64).reshape(2, 3)
        held = self._box
        if held is not None and self._node is not None:
            reach = max(float(np.abs(held).max()), 1.0)
            if np.allclose(corners, held, rtol=0.0, atol=_SAME_BOX * reach):
                return self._node
        layout = grid_layout(corners[0].tolist(), corners[1].tolist(), SPACING, MOST_PROBES)
        self._box = corners
        self._node = None if layout is None else LightProbeGrid(
            center=list(layout.center), size=list(layout.size), resolution=[float(n) for n in layout.resolution],
            margin=layout.margin, probesPerFrame=PER_FRAME, bias=bias_for(2.0 * layout.margin))
        return self._node
