"""Which casters' boxes are in view of each shadow map (``shadowlayers.inside_frusta``)."""
import numpy as np
import pytest

from OpenGLContext.passes import shadowmath
from OpenGLContext.passes.device import shadowlayers

CORNERS = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], dtype=np.float64)


def boxes_about(centres, halves):
    return np.asarray(centres)[:, None, :] + CORNERS[None, :, :] * np.asarray(halves)[:, None, None]


def clip_test(corners, view, projection):
    """The test corner by corner: a box is out where all its corners are beyond one side of the frustum, or behind the eye."""
    matrix = np.asarray(view, dtype=np.float64) @ np.asarray(projection, dtype=np.float64)
    seen = []
    for box in corners:
        clip = np.concatenate([box, np.ones((8, 1))], axis=1) @ matrix
        x, y, w = clip[:, 0], clip[:, 1], clip[:, 3]
        out = (x < -w).all() or (x > w).all() or (y < -w).all() or (y > w).all() or (w <= 0.0).all()
        seen.append(not out)
    return np.asarray(seen)


def views():
    result = []
    for angle in (0.0, 0.7, 2.1):
        view = np.identity(4)
        view[0, 0], view[0, 2], view[2, 0], view[2, 2] = np.cos(angle), np.sin(angle), -np.sin(angle), np.cos(angle)
        view[3, 2] = -12.0
        result.append(view)
    return result


@pytest.mark.parametrize('count', [1, 3])
def test_each_map_sees_the_boxes_the_corner_by_corner_test_finds(count):
    rng = np.random.default_rng(7)
    boxes = boxes_about(rng.uniform(-60, 60, (400, 3)), rng.uniform(0.2, 4.0, 400))
    perspective = np.asarray(shadowmath.perspective_matrix(0.9, 1.0, 0.1, 80.0), dtype=np.float64)
    maps = views()[:count]
    found = shadowlayers.inside_frusta(boxes, maps, [perspective] * count)
    assert found.shape == (count, 400)
    for row, view in zip(found, maps, strict=True):
        assert np.array_equal(row, clip_test(boxes, view, perspective))
    assert 0 < found.sum() < found.size


def test_no_boxes_are_seen_by_no_one():
    perspective = np.asarray(shadowmath.perspective_matrix(0.9, 1.0, 0.1, 80.0), dtype=np.float64)
    assert shadowlayers.inside_frusta(np.zeros((0, 8, 3)), views(), [perspective] * 3).shape == (3, 0)
