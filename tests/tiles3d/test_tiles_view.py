"""Framing a streamed dataset, and what ``oglc-tiles`` is now.

The framing helpers belong to the 3D-Tiles *adapter*, since which tile to aim at
is a fact about the format rather than about a command: descending an
external/grouping tree to the first tile that carries content.  ``oglc-tiles``
itself is a deprecation alias for ``oglc-view``, which opens every format, so
what is left to check of it is that it says so and delegates.

The GL render path is exercised by the tiles3d runtime tests and manual captures.
"""
import numpy as np
import pytest

from OpenGLContext.loaders.tiles3d.tileset import RuntimeTile
from OpenGLContext.loaders.tiles3d.boundingvolume import SphereBV
from OpenGLContext.viewer.adapters import tiles as tilesadapter

_IDENTITY = np.identity(4, dtype="d")


def _tile(content_uri, children=()):
    return RuntimeTile(
        bounding_volume=SphereBV((0, 0, 0), 1.0),
        geometric_error=0.0, refine="REPLACE",
        content_uris=[content_uri] if content_uri else [],
        world_transform=_IDENTITY, children=list(children),
    )


def test_leaf_tile_returns_self_when_it_has_content():
    t = _tile("model.b3dm")
    assert tilesadapter.leaf_tile(t) is t


def test_leaf_tile_descends_past_contentless_grouping_tiles():
    leaf = _tile("detail.b3dm")
    mid = _tile(None, children=[leaf])
    root = _tile(None, children=[mid])   # e.g. root -> external tileset -> content
    assert tilesadapter.leaf_tile(root) is leaf


if __name__ == '__main__':
    import sys
    sys.exit(pytest.main([__file__, '-v']))
