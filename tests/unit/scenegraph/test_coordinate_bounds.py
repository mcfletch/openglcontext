"""The bounding volume of a Coordinate node."""
import numpy as np
import pytest

from OpenGLContext.scenegraph.coordinate import Coordinate


def corners(node):
    points = np.asarray(node.boundingVolume(None).getPoints())[:, :3]
    return points.min(axis=0), points.max(axis=0)


def test_it_holds_the_points_and_follows_them():
    node = Coordinate(point=[(0, 0, 0), (1, 2, 3), (-1, 0, 1)])
    low, high = corners(node)
    assert low == pytest.approx((-1, 0, 0)) and high == pytest.approx((1, 2, 3))
    assert node.boundingVolume(None) is node.boundingVolume(None)
    node.point = [(5, 5, 5), (6, 7, 8)]
    low, high = corners(node)
    assert low == pytest.approx((5, 5, 5)) and high == pytest.approx((6, 7, 8))
