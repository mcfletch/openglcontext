"""GridTiles: a grid and an author as the generator of a streamed world."""
import pickle

import numpy as np
import pytest

from OpenGLContext.loaders.tiles3d.generated import GeneratedTileset
from OpenGLContext.scenegraph.surfaces import block
from OpenGLContext.world.grid import TileGrid
from OpenGLContext.world.tiles import GridTiles, TileContent, static_shape


class Author:
    """An author whose tiles are one node each, recording what it was asked to make."""

    def __init__(self):
        self.made, self.assembled = [], []

    def make(self, key):
        self.made.append(key)
        return {'key': key, 'bytes': 1000 * (abs(key[0]) + 1)}

    def assemble(self, key, payload):
        self.assembled.append(key)
        return TileContent(('group', key), 1, 12), payload['bytes']


@pytest.fixture
def generator():
    return GridTiles(TileGrid(100.0), Author(), window=3)


class TestTheGenerator:

    def test_generate_makes_then_assembles_the_tile(self, generator):
        scene, nbytes = generator.generate((2, -1))
        assert scene.group == ('group', (2, -1))
        assert nbytes == 3000
        assert generator.author.made == [(2, -1)] == generator.author.assembled

    def test_a_tile_made_in_a_child_process_is_assembled_from_its_payload_alone(self, generator):
        payload = pickle.loads(pickle.dumps(generator.author.make((1, 1))))
        generator.author.made.clear()
        scene, nbytes = generator.assemble((1, 1), payload)
        assert nbytes == 2000 and scene.shapes == 1
        assert generator.author.made == []

    def test_the_tiles_made_are_kept_by_key_for_the_run_that_reports_them(self, generator):
        generator.generate((0, 0))
        generator.generate((1, 0))
        assert set(generator.made) == {(0, 0), (1, 0)}
        assert generator.made[(1, 0)].triangles == 12

    def test_origin_and_bounds_are_the_grids(self, generator):
        assert generator.origin((1, 2)) == (150.0, 0.0, 250.0)
        assert generator.bounds((1, 2)).center[0] == 150.0

    def test_a_window_holds_that_many_tiles_whatever_the_radius(self, generator):
        assert len(list(generator.keys_near(np.array([50.0, 0.0, 50.0]), 1.0))) == 9
        assert len(list(generator.keys_near(np.array([50.0, 0.0, 50.0]), 1000.0))) == 9

    def test_without_a_window_the_radius_decides(self):
        radial = GridTiles(TileGrid(100.0), Author())
        assert list(radial.keys_near(np.array([50.0, 0.0, 50.0]), 1.0)) == [(0, 0)]
        assert len(list(radial.keys_near(np.array([50.0, 0.0, 50.0]), 99.0))) == 9


class TestInAGeneratedTileset:

    def test_the_tileset_holds_the_window_and_places_each_tile_at_its_origin(self, generator):
        tileset = GeneratedTileset(generator, reach=300.0)
        changes = tileset.ensure(np.array([50.0, 1.7, 50.0]))
        assert len(changes.created) == 9 and not changes.retired
        placed = {tile.content_key: tile.world_transform[:3, 3].copy() for tile in changes.created}
        assert np.allclose(placed[(1, 1)], (150.0, 0.0, 150.0))
        assert np.allclose(placed[(-1, -1)], (-50.0, 0.0, -50.0))

    def test_crossing_a_boundary_drops_a_row_and_makes_a_row(self, generator):
        tileset = GeneratedTileset(generator, reach=300.0)
        tileset.ensure(np.array([95.0, 1.7, 50.0]))
        changes = tileset.ensure(np.array([105.0, 1.7, 50.0]))
        assert sorted(tile.content_key for tile in changes.created) == [(2, -1), (2, 0), (2, 1)]
        assert sorted(tile.content_key for tile in changes.retired) == [(-1, -1), (-1, 0), (-1, 1)]

    def test_standing_still_makes_and_drops_nothing(self, generator):
        tileset = GeneratedTileset(generator, reach=300.0)
        tileset.ensure(np.array([50.0, 1.7, 50.0]))
        changes = tileset.ensure(np.array([51.0, 1.7, 50.0]))
        assert not changes.created and not changes.retired

    def test_a_tile_is_loaded_through_the_generator(self, generator):
        tileset = GeneratedTileset(generator, reach=300.0)
        tile = tileset.ensure(np.array([50.0, 1.7, 50.0])).created[0]
        scene, nbytes = tileset.loader(tile)
        assert scene.group == ('group', tile.content_key) and nbytes > 0


class TestStaticShape:

    def test_a_shape_wears_the_geometry_as_a_static_mesh_the_pass_pools(self):
        geometry = block((2.0, 1.0, 3.0))
        shape = static_shape(geometry, None)
        mesh = shape.geometry
        assert mesh.static and mesh.unique
        assert len(mesh.indices) == len(geometry.indices)
        assert np.array_equal(mesh.positions, geometry.positions)

    def test_a_shape_may_cast_no_shadow(self):
        assert static_shape(block((1, 1, 1)), None, cast_shadow=False).castShadow is False
        assert static_shape(block((1, 1, 1)), None).castShadow is True
