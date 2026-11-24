"""The cascade arithmetic answers what the plain numpy statement of it answers.

:func:`look_at_matrix`, :func:`frustum_corners_world` and
:func:`_extend_near_for_casters` run for every cascade of every frame in which the
camera or a caster moves, so each is written for the fewest numpy calls. The
oracles here are the statements they were written from, one operation to a line.
"""
import numpy as np
import pytest

from OpenGLContext.passes import shadowmath


def _normalize(v):
    n = float(np.sqrt(np.dot(v, v)))
    return v if n <= 1e-12 else v / n


def _look_at(eye, forward, up=(0.0, 1.0, 0.0)):
    eye = np.asarray(eye, dtype='d')[:3]
    f = _normalize(np.asarray(forward, dtype='d')[:3])
    up = np.asarray(up, dtype='d')[:3]
    if abs(float(np.dot(f, _normalize(up)))) > 0.999:
        up = np.array([0.0, 0.0, 1.0]) if abs(f[1]) > 0.9 else np.array([0.0, 1.0, 0.0])
    s = _normalize(np.cross(f, up))
    u = np.cross(s, f)
    m = np.zeros((4, 4), dtype='d')
    m[0, 0], m[1, 0], m[2, 0] = s
    m[0, 1], m[1, 1], m[2, 1] = u
    m[0, 2], m[1, 2], m[2, 2] = -f
    m[3, 0] = -float(np.dot(s, eye))
    m[3, 1] = -float(np.dot(u, eye))
    m[3, 2] = float(np.dot(f, eye))
    m[3, 3] = 1.0
    return m.astype('f')


def _corners(view, projection, near_frac, far_frac):
    inv = np.linalg.inv(view.astype('d') @ projection.astype('d'))
    found = []
    for z in (near_frac * 2.0 - 1.0, far_frac * 2.0 - 1.0):
        for x in (-1.0, 1.0):
            for y in (-1.0, 1.0):
                world = np.array([x, y, z, 1.0]) @ inv
                found.append(world[:3] / world[3])
    return np.asarray(found, dtype='d')


def _extend_near(caster_bounds, view, mins, maxs, near):
    boxes = np.asarray(caster_bounds, dtype='d')
    if boxes.ndim != 3 or boxes.shape[0] == 0:
        return near
    k = boxes.shape[0]
    flat = boxes.reshape(-1, 3)
    h = np.concatenate([flat, np.ones((flat.shape[0], 1))], axis=1)
    local = (h @ np.asarray(view, dtype='d'))[:, :3].reshape(k, -1, 3)
    box_min = local[:, :, :2].min(axis=1)
    box_max = local[:, :, :2].max(axis=1)
    overlap = ((box_max[:, 0] >= mins[0]) & (box_min[:, 0] <= maxs[0]) &
               (box_max[:, 1] >= mins[1]) & (box_min[:, 1] <= maxs[1]))
    if not np.any(overlap):
        return near
    return min(near, float(-local[overlap][:, :, 2].max()))


DIRECTIONS = [(0, 0, -1), (0.3, 0.4, -0.5), (0, -1, 0), (0, 1, 0), (1, -1, -1), (-0.2, -0.9, 0.1), (0, -0.9995, 0.0001)]


@pytest.mark.parametrize('forward', DIRECTIONS)
def test_a_view_looks_where_the_statement_of_it_looks(forward):
    for eye in ((0, 0, 0), (1, 2, 3), (-40.5, 8, 120.25)):
        found = shadowmath.look_at_matrix(eye, forward)
        assert found.dtype == np.float32 and found.shape == (4, 4)
        np.testing.assert_allclose(found, _look_at(eye, forward), rtol=1e-6, atol=1e-6)


def test_a_view_given_an_up_turns_about_it():
    np.testing.assert_allclose(shadowmath.look_at_matrix((0, 0, 5), (0, 0, -1), (1, 0, 0)),
                               _look_at((0, 0, 5), (0, 0, -1), (1, 0, 0)), rtol=1e-6, atol=1e-6)


def test_the_corners_of_a_depth_slice_are_those_of_the_statement_of_them():
    view = shadowmath.look_at_matrix((0, 3, 12), (0.1, -0.2, -1))
    projection = shadowmath.perspective_matrix(np.pi / 3, 4 / 3, 0.5, 60.0)
    for near, far in ((0.0, 1.0), (0.1, 0.4), (0.4, 0.9)):
        found = shadowmath.frustum_corners_world(view, projection, near, far)
        assert found.shape == (8, 3)
        np.testing.assert_allclose(found, _corners(view, projection, near, far), rtol=1e-9, atol=1e-9)


def test_the_near_plane_pulled_toward_the_light_is_that_of_the_statement_of_it():
    rng = np.random.default_rng(7)
    view = _look_at((0, 30, 0), (0.2, -1, 0.1)).astype('d')
    for count in (1, 5, 151):
        centres = rng.uniform(-20, 20, (count, 3))
        halves = rng.uniform(0.1, 2, (count, 3))
        signs = np.array([(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], dtype='d')
        boxes = centres[:, None, :] + halves[:, None, :] * signs[None, :, :]
        for mins, maxs in (((-5, -5, -9), (5, 5, 4)), ((-50, -50, -9), (50, 50, 4)), ((100, 100, 0), (101, 101, 1))):
            for near in (3.0, 80.0, -2.0):
                assert shadowmath._extend_near_for_casters(boxes, view, np.array(mins, 'd'), np.array(maxs, 'd'), near) == (  # noqa: SLF001 the arithmetic is what is compared
                    pytest.approx(_extend_near(boxes, view, np.array(mins, 'd'), np.array(maxs, 'd'), near), abs=1e-9))


def test_no_casters_leave_the_near_plane_where_it_was():
    assert shadowmath._extend_near_for_casters(np.zeros((0, 8, 3)), np.eye(4), np.zeros(3), np.ones(3), 4.0) == 4.0  # noqa: SLF001 as above
