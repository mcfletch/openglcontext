"""The curve of ``oglc-lorentz``."""
import numpy as np
import pytest

from OpenGLContext.bin import lorentz


def test_a_shorter_curve_is_the_beginning_of_a_longer_one():
    assert np.array_equal(lorentz.lorentz(50), lorentz.lorentz(200)[:50])


def test_it_steps_by_the_equations_from_its_start():
    assert lorentz.lorentz(1, start=(1, 2, 3))[0] == pytest.approx((1.1, 2 + 0.01 * (28 - 3 - 2), 3 + 0.01 * (2 - 8)))


def test_it_stays_on_the_attractor():
    points = np.asarray(lorentz.lorentz(5000))
    assert points.shape == (5000, 3) and np.isfinite(points).all()
    assert np.abs(points[:, :2]).max() < 35 and 0 < points[1000:, 2].min() and points[:, 2].max() < 60
