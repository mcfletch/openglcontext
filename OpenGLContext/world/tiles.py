"""A tile generator over a :class:`~OpenGLContext.world.grid.TileGrid`: what :class:`~OpenGLContext.scenegraph.generatedtiles.GeneratedTiles` asks of the code that makes its tiles.

:class:`GridTiles` answers the generator protocol of :mod:`OpenGLContext.loaders.tiles3d.generated` (``keys_near``, ``bounds``,
``origin``, ``generate``) for a grid, and leaves the content of a tile to an *author*: any object whose ``make(key)`` returns a tile's
plain arrays and whose ``assemble(key, payload)`` turns them into nodes.  The two halves are the ones
:class:`~OpenGLContext.loaders.tiles3d.tileprocess.TileProcesses` separates, so the same author runs on a worker thread of the process
(``generate``) or in child processes (``GeneratedTiles(maker=...)``).

A tile is a few large static shapes, one for each material, whatever it holds: the render pass spends CPU in proportion to the shapes of
a frame, and the device pass makes a shape's statics on the render thread, so a tile of a hundred buildings as twelve shapes costs a
twelfth of the same tile as a hundred and twenty.  :func:`static_shape` is the shape such a tile is made of.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any, NamedTuple, Optional, Protocol

import numpy as np

from OpenGLContext.loaders.tiles3d.boundingvolume import BoxBV
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.surfaces import Geometry
from OpenGLContext.world.grid import TileGrid, TileKey

__all__ = ['GridTiles', 'TileAuthor', 'TileContent', 'static_shape']


class TileContent(NamedTuple):
    """A tile as nodes: the ``group`` to draw (what ``GeneratedTiles`` reads), and what it holds."""

    group: Any
    shapes: int
    triangles: int


class TileAuthor(Protocol):
    """What :class:`GridTiles` asks of the code that fills a tile: its plain data, and the nodes made from it."""

    def make(self, key: TileKey) -> Any:
        """The tile's content as arrays and other plain data; no node and no GL call, so a child process can make it."""

    def assemble(self, key: TileKey, payload: Any) -> tuple[TileContent, int]:
        """The tile's nodes from ``payload``, and the bytes the tile counts against the memory budget."""


def static_shape(geometry: Geometry, material: Any, *, cast_shadow: bool = True) -> Any:
    """A ``Shape`` of ``geometry`` in ``material`` that the device pass pools: a static mesh nothing else repeats, which the pass keys by node
    and does not hash."""
    from OpenGLContext.scenegraph.pbrmesh import PBRMesh  # noqa: PLC0415 kept with its use

    look = basenodes.Appearance(material=material)
    mesh = PBRMesh(positions=geometry.positions, normals=geometry.normals, texcoords=geometry.texcoords, tangents=geometry.tangents,
                   indices=geometry.indices, appearance=look, unique=True)
    mesh.static = True
    shape = basenodes.Shape(geometry=mesh, appearance=look)
    if not cast_shadow:
        shape.castShadow = False
    return shape


class GridTiles:
    """The generator of a grid of tiles.

    ``window`` is None to make the tiles within the node's ``reach`` of the camera, and a count to make that many tiles square around the
    camera whatever ``reach`` is (the tiles of a run that measures the cost of 1, 4, 9 or 16 of them).  ``author`` fills each tile.
    """

    def __init__(self, grid: TileGrid, author: TileAuthor, window: Optional[int] = None) -> None:
        self.grid = grid
        self.author = author
        self.window = window
        #: Tiles made so far and the shapes and triangles each held, by key, for a run that reports them.
        self.made: dict[TileKey, TileContent] = {}

    def keys_near(self, point: np.ndarray, radius: float) -> Iterable[TileKey]:
        """The tiles to hold for a camera at ``point``: the window of tiles around it, or those within ``radius`` metres."""
        if self.window is not None:
            return self.grid.window(point, self.window)
        return self.grid.keys_near(point, radius)

    def bounds(self, key: TileKey) -> BoxBV:
        """The tile's bounding volume in world coordinates."""
        return self.grid.bounds(key)

    def origin(self, key: TileKey) -> tuple[float, float, float]:
        """The world position the tile's geometry is built around."""
        return self.grid.origin(key)

    def generate(self, key: TileKey) -> tuple[Any, int]:
        """The tile's ``(scene, nbytes)``, on a worker thread of this process."""
        return self.assemble(key, self.author.make(key))

    def assemble(self, key: TileKey, payload: Any) -> tuple[Any, int]:
        """The tile's ``(scene, nbytes)`` from what a child process made of it."""
        content, nbytes = self.author.assemble(key, payload)
        self.made[key] = content
        return content, nbytes
