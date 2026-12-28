"""Where the irradiance cache of traced global illumination is placed, and how long its probes and the filtered light go on averaging."""
from __future__ import annotations

import numpy as np
import pytest

from OpenGLContext.passes.device import rayfilter, raybounce


def _looking(eye: tuple[float, float, float], forward: tuple[float, float, float]) -> np.ndarray:
    """The row-vector world-to-eye matrix of a camera at ``eye`` looking along ``forward`` with +y up."""
    back = -np.asarray(forward, dtype=np.float64) / np.linalg.norm(forward)
    right = np.cross((0.0, 1.0, 0.0), back)
    right /= np.linalg.norm(right)
    up = np.cross(back, right)
    to_world = np.identity(4)
    to_world[0, :3], to_world[1, :3], to_world[2, :3], to_world[3, :3] = right, up, back, eye
    return np.linalg.inv(to_world)


def _spans(first: np.ndarray, cell: float) -> tuple[np.ndarray, np.ndarray]:
    return first * cell, (first + np.array(raybounce.CACHE_CELLS)) * cell


def test_a_room_seen_from_outside_it_is_inside_the_cache() -> None:
    # The camera stands 12 m out from the open side of an 8 m room and looks in: the far wall is 20 m ahead.
    low, high = _spans(raybounce.cache_window(_looking((16.0, 4.0, 0.0), (-1.0, 0.0, 0.0)), 1.0), 1.0)
    assert low[0] <= -4.0 and high[0] >= 16.0
    assert low[1] <= 0.0 and high[1] >= 8.0
    assert low[2] <= -4.0 and high[2] >= 4.0


@pytest.mark.parametrize('forward', [(1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.6, -0.8, 0.0), (-0.5, 0.0, 0.5)])
def test_the_cache_holds_more_of_what_is_ahead_than_behind(forward: tuple[float, float, float]) -> None:
    eye = np.array((3.0, 1.5, -2.0))
    cell = 0.5
    low, high = _spans(raybounce.cache_window(_looking(tuple(eye), forward), cell), cell)
    assert (low <= eye).all() and (high > eye).all()
    ahead = np.asarray(forward) / np.linalg.norm(forward)
    centre = 0.5 * (low + high)
    assert float(np.dot(centre - eye, ahead)) > 0.2 * raybounce.CACHE_CELLS[1] * cell


def test_the_window_is_whole_cells() -> None:
    first = raybounce.cache_window(_looking((0.37, 1.2, 5.9), (0.3, -0.1, -1.0)), 0.25)
    assert np.array_equal(first, np.floor(first))


def test_a_new_cache_averages_its_first_frames_evenly_then_follows_what_changes() -> None:
    assert [raybounce.cache_blend(age, age) for age in range(3)] == [1.0, 0.5, 1.0 / 3.0]
    assert raybounce.cache_blend(30, 0) == raybounce.CACHE_BLEND
    assert raybounce.cache_blend(500, raybounce.SETTLE_AFTER) == raybounce.CACHE_BLEND


def test_a_still_cache_goes_on_averaging_down_to_its_least_weight() -> None:
    still = raybounce.SETTLE_AFTER
    weights = [raybounce.cache_blend(1000, still + n) for n in range(1, 400)]
    assert all(later <= earlier for earlier, later in zip(weights, weights[1:]))
    assert weights[19] == pytest.approx(1.0 / 21.0)
    assert weights[-1] == raybounce.SETTLED_BLEND


def test_the_filter_settles_a_still_view_and_follows_a_moving_one() -> None:
    assert rayfilter.frame_weight(0, 0) == 1.0
    assert rayfilter.frame_weight(100, 0) == rayfilter.NEW_FRAME
    assert rayfilter.frame_weight(100, 31) == pytest.approx(1.0 / 32.0)
    assert rayfilter.frame_weight(1000, 999) == rayfilter.SETTLED_FRAME
    assert rayfilter.SETTLE == round(1.0 / rayfilter.SETTLED_FRAME)
