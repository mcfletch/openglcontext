"""The screen-space error of a streamed world follows the frame rate it is asked to hold (``loaders/tiles3d/detail.py``, ``--target-fps``)."""
from types import SimpleNamespace

import pytest

from OpenGLContext.loaders.tiles3d.detail import DetailGovernor
from OpenGLContext.viewer.adapters.tiles import TilesAdapter


def frames(governor, milliseconds, count):
    for _ in range(count):
        governor.observe(milliseconds)
    return governor.factor


def test_frames_on_target_leave_the_factor_at_one():
    assert frames(DetailGovernor(16.6), 15.0, 200) == 1.0


def test_slow_frames_raise_the_factor_to_its_ceiling_and_no_further():
    governor = DetailGovernor(16.6, ceiling=2.0)
    assert frames(governor, 25.0, 30) > 1.0
    assert frames(governor, 25.0, 400) == 2.0


def test_frames_well_under_the_target_bring_the_factor_back_to_one():
    governor = DetailGovernor(16.6)
    frames(governor, 30.0, 300)
    raised = governor.factor
    assert raised > 1.5
    assert frames(governor, 8.0, 2000) == 1.0


def test_frames_between_the_target_and_its_headroom_leave_the_factor_where_it_is():
    governor = DetailGovernor(16.6)
    frames(governor, 30.0, 60)
    held = governor.factor
    assert frames(governor, 15.0, 300) == held


def test_one_slow_frame_among_fast_ones_moves_nothing():
    governor = DetailGovernor(16.6)
    for number in range(300):
        governor.observe(200.0 if number % 30 == 7 else 10.0)
    assert governor.factor == 1.0


def test_a_target_of_no_time_is_refused():
    with pytest.raises(ValueError):
        DetailGovernor(0.0)


class Runtime:
    max_sse = 16.0


def adapter(clock, fps):
    made = TilesAdapter.__new__(TilesAdapter)
    made.targetFps, made.governor, made.sse = fps, None, 16.0
    made.terrain = SimpleNamespace(runtime=Runtime())
    return made


def test_a_run_with_no_target_leaves_the_error_alone(monkeypatch):
    made = adapter(None, None)
    for _ in range(100):
        made._hold_frame_rate()
    assert made.terrain.runtime.max_sse == 16.0 and made.governor is None


def test_a_run_slower_than_its_target_selects_tiles_by_a_larger_error(monkeypatch):
    from OpenGLContext.viewer.adapters import tiles

    now = [0.0]
    monkeypatch.setattr(tiles.time, 'perf_counter', lambda: now[0])
    made = adapter(None, 60.0)
    for _ in range(200):
        now[0] += 0.025
        made._hold_frame_rate()
    assert made.terrain.runtime.max_sse > 16.0
    assert made.terrain.runtime.max_sse == pytest.approx(16.0 * made.governor.factor)
