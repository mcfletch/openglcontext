"""The frustum test of a record set is made from the boxes placed in world space once."""
import numpy as np
import pytest

from OpenGLContext import frustum
from OpenGLContext.testing.memo import check_memo_inputs


# -- the box test from world space --------------------------------------------------------

def _boxes(count, seed=0):
    rng = np.random.default_rng(seed)
    centres = rng.uniform(-1, 1, (count, 3))
    halves = rng.uniform(0.1, 1.5, (count, 3))
    matrices = np.tile(np.eye(4), (count, 1, 1))
    for matrix in matrices:
        angle = rng.uniform(0, 6.28)
        c, s = np.cos(angle), np.sin(angle)
        matrix[:3, :3] = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]) * rng.uniform(0.3, 2.0, 3)[:, None]
        matrix[3, :3] = rng.uniform(-12, 12, 3)
    return centres, halves, matrices


def _planes(seed=1):
    rng = np.random.default_rng(seed)
    normals = rng.normal(size=(6, 3))
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    return np.concatenate([normals, rng.uniform(-4, 4, (6, 1))], axis=1)


def _corners_outside(centres, halves, matrices, planes):
    """The eight-corner test, one box at a time"""
    found = []
    for centre, half, matrix in zip(centres, halves, matrices, strict=True):
        corners = np.array([[x, y, z, 1.0] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)])
        corners[:, :3] = centre + corners[:, :3] * half
        world = corners @ matrix
        found.append(any(bool(np.all(world @ plane < 0)) for plane in planes))
    return np.array(found)


@pytest.mark.parametrize('seed', range(6))
def test_boxes_placed_once_are_outside_where_their_corners_are(seed):
    centres, halves, matrices = _boxes(80, seed)
    planes = _planes(seed + 10)
    placed = frustum.place_boxes(centres, halves, matrices)
    assert np.array_equal(frustum.placed_boxes_outside(placed, planes), _corners_outside(centres, halves, matrices, planes))
    assert np.array_equal(frustum.placed_boxes_outside(placed, planes), frustum.boxes_outside(centres, halves, matrices, planes))


def test_the_placed_test_follows_the_planes_and_the_matrices():
    centres, halves, matrices = _boxes(30)
    planes = np.array([[1, 0, 0, 12], [-1, 0, 0, 12], [0, 1, 0, 12], [0, -1, 0, 12], [0, 0, 1, 12], [0, 0, -1, 12]], 'd')
    state = {'planes': planes, 'matrices': matrices}

    def ask():
        return tuple(frustum.placed_boxes_outside(frustum.place_boxes(centres, halves, state['matrices']), state['planes']))

    def moved():
        state['matrices'] = matrices.copy()
        state['matrices'][:, 3, 0] += 9.0

    def shifted():
        state['planes'] = planes.copy()
        state['planes'][:, 3] -= 6.0

    check_memo_inputs(ask, [('planes', shifted), ('matrices', moved)],
                      fresh=lambda: tuple(_corners_outside(centres, halves, state['matrices'], state['planes'])))
