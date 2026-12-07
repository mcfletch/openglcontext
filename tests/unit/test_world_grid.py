"""TileGrid: the names, places and neighbours of the square tiles of a streamed world."""
import math

import numpy as np
import pytest

from OpenGLContext.world.grid import TileGrid


@pytest.fixture
def grid():
    return TileGrid(100.0, origin=(10.0, -20.0), floor=-5.0, ceiling=95.0)


class TestKeysAndPlaces:

    @pytest.mark.parametrize('point, key', [((10.0, -20.0), (0, 0)), ((109.9, 79.9), (0, 0)), ((110.0, 80.0), (1, 1)),
                                            ((9.9, -20.1), (-1, -1)), ((-89.9, -120.0), (-1, -1)), ((-90.1, -120.1), (-2, -2))])
    def test_a_point_belongs_to_the_tile_whose_square_holds_it(self, grid, point, key):
        assert grid.key_of(*point) == key

    def test_a_tiles_square_runs_from_its_key_times_the_edge_from_the_origin(self, grid):
        box = grid.extent((2, -1))
        assert (box.x0, box.x1, box.z0, box.z1) == (210.0, 310.0, -120.0, -20.0)

    def test_the_local_origin_is_the_middle_of_the_square_at_ground_height(self, grid):
        assert grid.centre((2, -1)) == (260.0, -70.0)
        assert grid.origin((2, -1)) == (260.0, 0.0, -70.0)

    def test_every_point_of_a_tiles_square_is_in_its_key(self, grid):
        key = (-3, 4)
        box = grid.extent(key)
        for x in np.linspace(box.x0, box.x1 - 1e-6, 5):
            for z in np.linspace(box.z0, box.z1 - 1e-6, 5):
                assert grid.key_of(x, z) == key

    @pytest.mark.parametrize('edge', [0.0, -1.0, math.nan])
    def test_a_tile_has_a_positive_edge(self, edge):
        with pytest.raises(ValueError, match='positive edge'):
            TileGrid(edge)

    def test_the_ceiling_is_above_the_floor(self):
        with pytest.raises(ValueError, match='ceiling'):
            TileGrid(10.0, floor=5.0, ceiling=5.0)


class TestBounds:

    def test_the_bounding_volume_spans_the_square_from_floor_to_ceiling(self, grid):
        bounds = grid.bounds((1, 0))
        assert np.allclose(bounds.center, (160.0, 45.0, 30.0))
        assert bounds.distance_to((160.0, 45.0, 30.0)) == 0.0
        assert bounds.distance_to((260.0, 45.0, 30.0)) == pytest.approx(50.0)
        assert bounds.distance_to((160.0, 145.0, 30.0)) == pytest.approx(50.0)
        assert bounds.distance_to((160.0, -55.0, 30.0)) == pytest.approx(50.0)

    def test_the_enclosing_sphere_holds_the_box(self, grid):
        centre, radius = grid.bounds((0, 0)).bounding_sphere()
        assert radius == pytest.approx(math.sqrt(50.0 ** 2 + 50.0 ** 2 + 50.0 ** 2))
        assert np.allclose(centre, (60.0, 45.0, 30.0))


class TestDistance:

    def test_a_point_over_the_square_is_at_distance_zero_whatever_its_height(self, grid):
        assert grid.distance((0, 0), (60.0, 500.0, 30.0)) == 0.0

    def test_a_point_beside_the_square_is_as_far_as_its_edge(self, grid):
        assert grid.distance((0, 0), (160.0, 1.7, 30.0)) == pytest.approx(50.0)

    def test_a_point_off_a_corner_is_as_far_as_the_corner(self, grid):
        assert grid.distance((0, 0), (113.0, 0.0, 84.0)) == pytest.approx(5.0)


class TestKeysNear:

    def test_the_tile_under_the_camera_is_first(self, grid):
        assert grid.keys_near((60.0, 1.7, 30.0), 10.0) == [(0, 0)]

    def test_tiles_within_the_radius_of_their_nearest_edge_are_held_nearest_first(self, grid):
        found = grid.keys_near((105.0, 1.7, 30.0), 20.0)
        assert found[0] == (0, 0)
        assert set(found) == {(0, 0), (1, 0)}

    def test_a_radius_that_reaches_a_corner_diagonally_holds_that_tile(self, grid):
        near = grid.keys_near((108.0, 0.0, 78.0), 5.0)
        assert (1, 1) in near and len(near) == 4
        far = grid.keys_near((108.0, 0.0, 78.0), 2.0)
        assert (1, 1) not in far and set(far) == {(0, 0), (1, 0), (0, 1)}

    def test_the_distances_never_decrease(self, grid):
        point = (87.0, 0.0, 13.0)
        found = grid.keys_near(point, 300.0)
        distances = [grid.distance(key, point) for key in found]
        assert distances == sorted(distances)
        assert all(d <= 300.0 for d in distances)

    def test_a_radius_of_zero_is_the_tile_under_the_camera(self, grid):
        assert grid.keys_near((60.0, 0.0, 30.0), 0.0) == [(0, 0)]


class TestWindow:

    def test_one_tile_is_the_one_under_the_camera(self, grid):
        assert grid.window((160.0, 1.7, 30.0), 1) == [(1, 0)]

    def test_an_odd_window_is_centred_on_the_tile_holding_the_camera(self, grid):
        found = grid.window((160.0, 1.7, 30.0), 3)
        assert len(found) == 9 and found[0] == (1, 0)
        assert set(found) == {(i, j) for i in (0, 1, 2) for j in (-1, 0, 1)}

    def test_an_even_window_is_centred_on_the_nearest_corner(self, grid):
        found = grid.window((105.0, 1.7, 75.0), 2)
        assert set(found) == {(0, 0), (1, 0), (0, 1), (1, 1)}

    def test_a_window_follows_the_camera_across_a_tile_boundary(self, grid):
        before = set(grid.window((105.0, 0.0, 30.0), 3))
        after = set(grid.window((115.0, 0.0, 30.0), 3))
        assert len(before - after) == 3 and len(after - before) == 3

    def test_a_window_is_nearest_first(self, grid):
        point = (140.0, 0.0, 30.0)
        found = grid.window(point, 4)
        distances = [grid.distance(key, point) for key in found]
        assert len(found) == 16 and distances == sorted(distances)

    def test_a_window_holds_at_least_a_tile(self, grid):
        with pytest.raises(ValueError, match='at least one'):
            grid.window((0.0, 0.0, 0.0), 0)
