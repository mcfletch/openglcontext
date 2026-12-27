"""The Morton order that puts instances near each other in space beside each other in a list."""
import numpy as np

from OpenGLContext.passes.instancing import morton_order


class TestMortonOrder:
    def test_preserves_all_indices(self):
        pts = np.random.RandomState(0).rand(50, 3)
        order = morton_order(pts)
        assert sorted(order) == list(range(50))

    def test_neighbours_are_spatially_close(self):
        # A line of points along x: Morton order keeps consecutive points adjacent.
        pts = np.array([(x, 0.0, 0.0) for x in range(20)], 'f')
        order = morton_order(pts)
        # Adjacent in Morton order => adjacent in x (monotone along a single axis).
        xs = pts[order][:, 0]
        assert np.all(np.diff(xs) > 0) or np.all(np.diff(xs) < 0)

    def test_single_point(self):
        assert list(morton_order(np.array([(1.0, 2.0, 3.0)], 'f'))) == [0]
