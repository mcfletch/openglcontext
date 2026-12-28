"""``colorSet`` compounds a Background's sky and ground stops into one set
(:mod:`OpenGLContext.scenegraph.spherebackground`).

The set is what ``buildSphere`` lays vertices along, so it has to come back
sorted by angle and bounded by the sphere: every angle in ``[0, pi]``, the
last one at ``pi``.  VRML97 puts no ceiling on ``skyAngle``, so a scene may
name stops past the south pole; those are past the far side of the sphere and
the visible sky ends at ``pi``, with the colour there interpolated between the
stops either side of it.

``tests/unit/passes/test_background_uniform_sky.py`` covers the single-colour case.
A single ``groundColor`` with no ``groundAngle`` covers the lower hemisphere.
"""
from math import pi

import pytest

from OpenGLContext.scenegraph.background import Background

BLUE = (0.0, 0.0, 1.0)
CYAN = (0.0, 1.0, 1.0)
WHITE = (1.0, 1.0, 1.0)


def _angles(background):
    found = background.colorSet()
    assert len(found), "colorSet gave nothing"
    return [float(stop[0]) for stop in found]


def _assert_spans_the_sphere(angles):
    assert angles == sorted(angles), angles
    assert angles[0] >= 0.0, angles
    assert abs(angles[-1] - pi) < 1e-5, angles
    assert max(angles) <= pi + 1e-5, angles


class TestSkyStopsWithinTheSphere:
    """The ordinary case: the last sky angle is short of the south pole."""

    def test_the_set_spans_the_sphere(self):
        _assert_spans_the_sphere(_angles(Background(
            skyColor=[BLUE, CYAN, WHITE], skyAngle=[1.0, 2.0],
        )))


class TestSkyStopsAtTheSouthPole:
    """A final stop at exactly ``pi`` names the whole sphere itself."""

    def test_the_set_spans_the_sphere(self):
        _assert_spans_the_sphere(_angles(Background(
            skyColor=[BLUE, CYAN], skyAngle=[pi],
        )))


class TestSkyStopsPastTheSouthPole:
    """An angle greater than ``pi`` is past the far side of the sphere.

    The set is cut at ``pi``, so nothing is left for ``buildSphere`` to lay a
    vertex beyond the pole at.
    """

    @pytest.mark.parametrize('angles', [
        [1.0, 4.0],
        [4.0, 5.0],
        [0.5, 3.0, 6.0],
    ])
    def test_the_set_stops_at_pi(self, angles):
        colours = [BLUE, CYAN, WHITE, (1.0, 0.0, 0.0)][:len(angles) + 1]
        _assert_spans_the_sphere(_angles(Background(
            skyColor=colours, skyAngle=angles,
        )))

    def test_the_colour_at_the_pole_lies_between_its_neighbours(self):
        """Cutting at ``pi`` interpolates rather than taking a stop's colour."""
        found = Background(skyColor=[BLUE, CYAN, WHITE], skyAngle=[1.0, 4.0]).colorSet()
        red = float(found[-1][1])
        assert 0.0 < red < 1.0, red


class TestASkyColourWithNoAngle:
    """One ``skyColor`` and no ``skyAngle`` is a plain sky of that colour.

    VRML97 gives ``skyAngle`` one fewer value than ``skyColor``, so a single
    colour has no angle at all and is the whole sky -- the first thing anyone
    writes who wants a background that is not black.  A ground under it does
    not take the sky away; it covers the bottom of the same sphere.
    """

    def test_the_sky_survives_a_ground(self):
        found = Background(
            skyColor=[BLUE],
            groundColor=[(0.2, 0.4, 0.1), (0.2, 0.4, 0.1)],
            groundAngle=[pi / 2.0],
        ).colorSet()
        angles = [float(stop[0]) for stop in found]
        _assert_spans_the_sphere(angles)
        assert angles[0] == 0.0, angles
        assert tuple(round(float(v), 5) for v in found[0][1:]) == BLUE, found[0]

    def test_the_ground_is_still_there(self):
        found = Background(
            skyColor=[BLUE],
            groundColor=[(0.2, 0.4, 0.1), (0.2, 0.4, 0.1)],
            groundAngle=[pi / 2.0],
        ).colorSet()
        assert tuple(round(float(v), 5) for v in found[-1][1:]) == (0.2, 0.4, 0.1)

    def test_a_ground_colour_with_no_angle_is_the_ground_hemisphere(self):
        """One ``groundColor`` and no ``groundAngle`` is a ground of that colour
        from the nadir to the horizon, as one ``skyColor`` is a sky all over"""
        import numpy as np  # noqa: PLC0415 kept with its use
        found = np.asarray(Background(skyColor=[BLUE], groundColor=[(0.2, 0.4, 0.1)]).colorSet(), float)
        _assert_spans_the_sphere([float(stop[0]) for stop in found])
        for angle in (pi / 2 + 0.01, 2.0, pi):
            colour = [float(np.interp(angle, found[:, 0], found[:, c])) for c in (1, 2, 3)]
            assert colour == pytest.approx([0.2, 0.4, 0.1]), angle
        sky = [float(np.interp(0.5, found[:, 0], found[:, c])) for c in (1, 2, 3)]
        assert sky == pytest.approx(list(BLUE))


class TestSkyAndGroundPastTheSouthPole:
    """Ground stops cap the sky, and the cut at ``pi`` happens first."""

    def test_the_set_spans_the_sphere(self):
        _assert_spans_the_sphere(_angles(Background(
            skyColor=[BLUE, CYAN, WHITE], skyAngle=[1.0, 4.0],
            groundColor=[(0.2, 0.1, 0.0), (0.4, 0.2, 0.0)], groundAngle=[0.5],
        )))


class TestCountsTheSpecificationDoesNotGive:
    """X3D asks for one more colour than angles. With fewer, X_ITE draws no
    sky (or no ground) at all; with more, the extra colours are not used.
    Basic/StudentProjects/FishingLure has two sky angles and one colour."""

    def test_too_few_sky_colours_draw_no_sky(self):
        found = Background(skyColor=[BLUE], skyAngle=[1.3, 1.57],
                           groundColor=[CYAN], groundAngle=[1.3, 1.57]).colorSet()
        assert len(found) == 0

    def test_too_few_sky_colours_leave_the_ground(self):
        found = Background(skyColor=[BLUE], skyAngle=[1.3, 1.57],
                           groundColor=[CYAN, WHITE], groundAngle=[1.0]).colorSet()
        angles = [float(stop[0]) for stop in found]
        assert min(angles) >= pi / 2 - 1e-5, angles
        assert all(tuple(stop[1:]) in (CYAN, WHITE) for stop in found)

    def test_too_few_ground_colours_leave_the_sky(self):
        found = Background(skyColor=[BLUE, CYAN], skyAngle=[1.0],
                           groundColor=[WHITE], groundAngle=[0.5, 1.0]).colorSet()
        assert all(tuple(stop[1:]) != WHITE for stop in found)
        assert abs(float(found[-1][0]) - pi) < 1e-5

    def test_extra_sky_colours_are_not_used(self):
        given = Background(skyColor=[BLUE, CYAN, WHITE, WHITE], skyAngle=[1.0, 2.0])
        expected = Background(skyColor=[BLUE, CYAN, WHITE], skyAngle=[1.0, 2.0])
        assert given.colorSet().tolist() == expected.colorSet().tolist()

    def test_extra_ground_colours_are_not_used(self):
        given = Background(skyColor=[BLUE], groundColor=[CYAN, WHITE, BLUE],
                           groundAngle=[1.0])
        expected = Background(skyColor=[BLUE], groundColor=[CYAN, WHITE], groundAngle=[1.0])
        assert given.colorSet().tolist() == expected.colorSet().tolist()
