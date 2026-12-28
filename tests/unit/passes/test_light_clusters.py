"""The grid the point and spot lights are listed by, with no GL."""
import numpy as np
import pytest

from OpenGLContext.passes import lightclusters
from OpenGLContext.passes.lightclusters import LightGrid


def scattered(count, extent=40.0, reach=(1.0, 5.0), seed=7):
    random = np.random.default_rng(seed)
    positions = random.uniform(-extent, extent, (count, 3)) * (1.0, 0.2, 1.0)
    return positions, random.uniform(*reach, count)


def reaching(positions, reaches, point):
    """The lights whose reach covers `point`, found by asking every one."""
    return set(np.nonzero(np.linalg.norm(positions - point, axis=1) <= reaches)[0].tolist())


def points_in(positions, count=2000, spread=8.0, seed=11):
    random = np.random.default_rng(seed)
    return random.uniform(positions.min(axis=0) - spread, positions.max(axis=0) + spread, (count, 3))


class TestListed:
    @pytest.mark.parametrize('count', [1, 9, 300, 1000])
    def test_every_light_that_reaches_a_point_is_listed_for_it(self, count):
        positions, reaches = scattered(count)
        grid = LightGrid.build(positions, reaches)
        near = positions[: min(count, 200)] + np.random.default_rng(3).normal(0, 1.0, (min(count, 200), 3))
        for point in np.concatenate([points_in(positions, 500), near]):
            assert reaching(positions, reaches, point) <= set(grid.lights_at(point).tolist())

    def test_a_point_is_given_a_few_of_many_lights(self):
        positions, reaches = scattered(300, extent=60.0, reach=(3.0, 6.0))
        grid = LightGrid.build(positions, reaches)
        listed = [len(grid.lights_at(point)) for point in points_in(positions, 500, spread=0.0)]
        needed = [len(reaching(positions, reaches, point)) for point in points_in(positions, 500, spread=0.0)]
        assert np.mean(listed) < 3.0 * np.mean(needed) + 4.0
        assert max(listed) < 60

    def test_a_light_is_listed_once_where_the_grid_wraps_onto_itself(self):
        """Lights too far apart for a bucket a cell: cells share buckets."""
        positions = np.array([[0.0, 0, 0], [1.0, 0, 0], [100000.0, 80000.0, 60000.0]])
        reaches = np.array([2.0, 2.0, 2.0])
        grid = LightGrid.build(positions, reaches)
        assert sum(grid.bits) <= lightclusters.MAX_GRID_BITS
        for point in positions:
            found = grid.lights_at(point).tolist()
            assert len(found) == len(set(found))
            assert reaching(positions, reaches, point) <= set(found)

    def test_a_light_with_no_reach_is_listed_everywhere(self):
        positions, reaches = scattered(20)
        reaches[4] = np.inf
        grid = LightGrid.build(positions, reaches)
        assert grid.everywhere.tolist() == [4]
        assert 4 in grid.lights_at((5000.0, 0, 0))
        assert 4 in grid.lights_at(positions[0])

    def test_a_light_covering_far_more_cells_than_the_rest_is_listed_everywhere(self):
        positions, reaches = scattered(50, reach=(0.5, 1.0))
        reaches[0] = 1000.0
        grid = LightGrid.build(positions, reaches)
        assert grid.everywhere.tolist() == [0]
        assert len(grid.entries) <= lightclusters.MAX_ENTRIES

    def test_nothing_is_listed_outside_what_the_lights_reach(self):
        positions, reaches = scattered(100)
        grid = LightGrid.build(positions, reaches)
        assert grid.lights_at((1e6, 1e6, -1e6)).size == 0

    def test_many_wide_lights_coarsen_the_grid_to_bound_the_lists(self):
        positions, reaches = scattered(1000, extent=10.0, reach=(0.05, 0.1))
        reaches[:600] = 8.0
        grid = LightGrid.build(positions, reaches)
        assert len(grid.entries) <= lightclusters.MAX_ENTRIES
        for point in points_in(positions, 100):
            assert reaching(positions, reaches, point) <= set(grid.lights_at(point).tolist())

    @pytest.mark.parametrize('positions,reaches', [
        (np.zeros((0, 3)), np.zeros(0)),
        (np.zeros((3, 3)), np.zeros(3)),
        (np.zeros((3, 3)), np.full(3, np.inf)),
        (np.zeros((3, 3)), np.full(3, 1e-6)),
        (np.full((2, 3), 1e30), np.ones(2)),
        (np.zeros((2, 3)), np.full(2, 1e30)),
    ], ids=['none', 'no reach at all', 'all unbounded', 'all tiny', 'very far', 'very wide'])
    def test_degenerate_lights_build(self, positions, reaches):
        grid = LightGrid.build(positions, reaches)
        assert len(grid.entries) <= lightclusters.MAX_ENTRIES
        assert sum(grid.bits) <= lightclusters.MAX_GRID_BITS

    def test_a_light_placed_nowhere_is_listed_nowhere(self):
        positions = np.array([[0.0, 0, 0], [np.nan, 0, 0], [np.inf, 0, 0]])
        grid = LightGrid.build(positions, np.array([1.0, 1.0, np.inf]))
        assert grid.lights_at((0, 0, 0)).tolist() == [0]


class TestPacked:
    """The texels the shader reads, read back as it reads them."""

    def read(self, packed, grid, point):
        """The lights listed for `point`, read from the texels as _clusters_inc.glsl does."""
        flat = packed.texels.reshape(-1)

        def element(base, index, width):
            return flat[base * 4 + index * width: base * 4 + (index + 1) * width]

        found = [int(element(packed.everywhere, n, 1)[0]) for n in range(len(grid.everywhere))]
        cell = np.floor((np.asarray(point) - grid.origin) / grid.cell).astype(int)
        if np.all(cell >= grid.low) and np.all(cell <= grid.high):
            x, y, z = (int(cell[axis]) & ((1 << grid.bits[axis]) - 1) for axis in range(3))
            bucket = x | y << grid.bits[0] | z << (grid.bits[0] + grid.bits[1])
            first, count = (int(v) for v in element(packed.headers, bucket, 2))
            found += [int(element(packed.lists, first + n, 1)[0]) for n in range(count)]
        return found

    def test_the_texels_list_what_the_grid_lists(self):
        positions, reaches = scattered(120)
        reaches[7] = np.inf
        grid = LightGrid.build(positions, reaches)
        records = np.zeros((120, lightclusters.RECORD_TEXELS, 4), 'f')
        packed = lightclusters.pack(grid, positions, reaches, records)
        assert packed.texels.dtype == np.float32 and packed.texels.shape[1] == 4
        for point in points_in(positions, 200):
            assert self.read(packed, grid, point) == grid.lights_at(point).tolist()

    def test_a_record_holds_its_light_relative_to_the_grid(self):
        positions = np.array([[1000.25, 2.0, -3.0], [1004.0, 2.0, -3.0]])
        reaches = np.array([5.0, np.inf])
        grid = LightGrid.build(positions, reaches)
        records = np.arange(2 * lightclusters.RECORD_TEXELS * 4, dtype='f').reshape(
            2, lightclusters.RECORD_TEXELS, 4)
        packed = lightclusters.pack(grid, positions, reaches, records)
        first = packed.texels[: lightclusters.RECORD_TEXELS]
        np.testing.assert_allclose(first[0, :3], positions[0] - grid.origin, rtol=1e-6)
        assert first[0, 3] == 5.0
        np.testing.assert_array_equal(first[1:], records[0, 1:])
        # 0 is the shader's unbounded
        assert packed.texels[lightclusters.RECORD_TEXELS, 3] == 0.0

    def test_the_texels_fit_the_smallest_texel_buffer_there_is(self):
        """GL 3.3 and ES 3.2 promise a texel buffer of 65536 texels."""
        positions, reaches = scattered(1024, extent=4000.0, reach=(100.0, 400.0))
        grid = LightGrid.build(positions, reaches)
        records = np.zeros((1024, lightclusters.RECORD_TEXELS, 4), 'f')
        assert len(lightclusters.pack(grid, positions, reaches, records).texels) <= 65536
