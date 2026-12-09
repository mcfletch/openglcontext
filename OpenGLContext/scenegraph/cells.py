"""Meshes gathered by cell of the ground and by level of detail: each cell a :class:`~OpenGLContext.scenegraph.lod.ScreenCoverageLOD` of its levels.  No GL.

A built-up area made as one mesh for each material is drawn whole whatever the camera sees of it.  :class:`CellLevels` takes the same geometry
in pieces, each added to the square of the ground it stands in and to the level of detail it is, and :meth:`CellLevels.nodes` makes the pieces
of a cell one shape for each key (a material, a role) at each level, and the levels of the cell one chain.  A render pass then culls the shapes
of cells outside the view and draws each cell at the level its distance asks for (docs/lod.rst, "Cells of a built-up area").

A level is chosen by how much of the window the cell covers, so it follows the lens: a camera that zooms keeps a finer level on screen, as the
cell takes more pixels.  The distances the caller states are the distances at which a cell hands over to the next level for a lens of
``field_of_view``, which is how window pitch and sill depth are reasoned about, measured to the cell's nearest point or to its middle;
:meth:`CellLevels.nodes` turns each into the coverage the chain's node is given.
"""
from __future__ import annotations

from collections.abc import Callable, Hashable, Sequence
from typing import Any

import numpy as np

from OpenGLContext.scenegraph import basenodes, lod, rayproxy
from OpenGLContext.scenegraph.surfaces import Geometry, merge

__all__ = ['CellLevels']


class CellLevels:
    """Geometry gathered into ``size`` metre squares of the ground (x, z) and ``levels`` levels of detail, finest first."""

    def __init__(self, size: float, levels: int) -> None:
        if size <= 0.0 or levels < 1:
            raise ValueError('a grid needs a positive cell size and at least one level, not %r and %r' % (size, levels))
        self.size = float(size)
        self.levels = int(levels)
        self._held: dict[tuple[int, int], list[dict[Hashable, list[Geometry]]]] = {}

    def cell_of(self, x: float, z: float) -> tuple[int, int]:
        """The cell the ground point ``x, z`` is in."""
        return int(np.floor(x / self.size)), int(np.floor(z / self.size))

    def add(self, cell: tuple[int, int], level: int, key: Hashable, geometry: Geometry) -> None:
        """Add ``geometry`` to ``cell`` at ``level`` as part of the shape ``key`` names; geometry in world coordinates."""
        if not 0 <= level < self.levels:
            raise ValueError('level %d is not one of the %d levels of the chain' % (level, self.levels))
        held = self._held.setdefault(cell, [{} for _ in range(self.levels)])
        held[level].setdefault(key, []).append(geometry)

    @property
    def occupied(self) -> list[tuple[int, int]]:
        """The cells that hold geometry, in the order each was first added to."""
        return list(self._held)

    def geometry(self, cell: tuple[int, int], level: int, key: Hashable) -> Geometry | None:
        """What was added to ``cell`` at ``level`` under ``key``, merged; None where nothing was."""
        parts = self._held.get(cell, [{}] * self.levels)[level].get(key)
        return merge(parts) if parts else None

    def triangles(self) -> list[int]:
        """The triangles at each level, summed over every cell."""
        counts = [0] * self.levels
        for held in self._held.values():
            for level, parts in enumerate(held):
                counts[level] += sum(len(g.indices) // 3 for geometries in parts.values() for g in geometries)
        return counts

    def nodes(self, make_shape: Callable[[Hashable, Geometry], Any], handover: Sequence[float], *, cull: float | None = None,
              field_of_view: float | None = None, in_rays: bool = True, from_centre: bool = False) -> list[Any]:
        """One :class:`~OpenGLContext.scenegraph.lod.ScreenCoverageLOD` for each cell that holds geometry, in the order each cell was first added to.

        ``make_shape(key, geometry)`` makes the shape of a level's merged ``geometry`` of ``key``.  ``handover`` are the distances in metres, one fewer
        than there are levels and rising, at which the nearest point of a cell (its middle where ``from_centre``) stops being drawn at one level and is
        drawn at the next; ``cull`` is the distance beyond which the last level is not drawn, None to draw it however far.  ``field_of_view`` is the vertical angle in degrees the
        distances are for (the engine's default where None).  ``in_rays`` False sets ``visibleToRays`` false and ``shadowByProxy`` true on every shape, for a ray scene that holds
        :meth:`ray_proxy` in place of the chains.
        """
        if len(handover) != self.levels - 1:
            raise ValueError('%d levels hand over %d times, not %d' % (self.levels, self.levels - 1, len(handover)))
        distances = [float(d) for d in handover] + ([] if cull is None else [float(cull)])
        if any(d <= 0.0 for d in distances) or any(b <= a for a, b in zip(distances, distances[1:])):
            raise ValueError('distances must be positive and rise: %r' % (distances,))
        tangent = lod.viewer_tangent(field_of_view)
        made = []
        for held in self._held.values():
            centre, radius = self._sphere(held)
            coverage = [lod.screen_fraction(radius, d if from_centre else d + radius, tangent) for d in distances]
            coverage += [0.0] * (self.levels - len(coverage))
            groups = [basenodes.Group(children=[self._shape(make_shape, key, geometries, in_rays) for key, geometries in parts.items()]) for parts in held]
            made.append(lod.ScreenCoverageLOD(level=groups, screenCoverage=coverage, center=tuple(float(v) for v in centre), radius=float(radius)))
        return made

    def ray_proxy(self, make_shape: Callable[[Hashable, Geometry], Any], level: int | None = None) -> Any:
        """A :class:`~OpenGLContext.scenegraph.rayproxy.RayProxy` of one shape for each key of ``level`` (the last by default), the geometry of every cell merged.

        A pass with ray queries places the proxy in its ray scene whichever level each cell is drawn at, so the scene is the same from every
        camera; the chains then say ``in_rays=False``.  The proxy's shapes do not collide: the chains' shapes do.
        """
        level = self.levels - 1 if level is None else level
        if not 0 <= level < self.levels:
            raise ValueError('level %d is not one of the %d levels of the chain' % (level, self.levels))
        merged: dict[Hashable, list[Geometry]] = {}
        for held in self._held.values():
            for key, geometries in held[level].items():
                merged.setdefault(key, []).extend(geometries)
        shapes = [make_shape(key, merge(geometries)) for key, geometries in merged.items()]
        for shape in shapes:
            shape.collides = False      # the chains' shapes are what physics meets
        return rayproxy.RayProxy(children=shapes)

    @staticmethod
    def _shape(make_shape: Callable[[Hashable, Geometry], Any], key: Hashable, geometries: list[Geometry], in_rays: bool) -> Any:
        shape = make_shape(key, merge(geometries))
        if not in_rays:
            shape.visibleToRays = False
            shape.shadowByProxy = True
        return shape

    @staticmethod
    def _sphere(held: list[dict[Hashable, list[Geometry]]]) -> tuple[np.ndarray, float]:
        """The centre of the box round everything in a cell and the radius about it that holds every vertex."""
        points = np.concatenate([g.positions for parts in held for geometries in parts.values() for g in geometries]).astype('f8')
        centre = (points.min(axis=0) + points.max(axis=0)) / 2.0
        return centre, float(np.linalg.norm(points - centre, axis=1).max())
