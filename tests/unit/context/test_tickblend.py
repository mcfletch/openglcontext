"""Frames drawn between the ticks of a world that steps on its own.

No world and no clock: each test says when the ticks arrive and how long the
frames are, so a tick that comes late by a known amount is a known number of
frames.
"""
from types import SimpleNamespace

import pytest

from OpenGLContext.events.framestep import TickBlend

STEP = 1.0 / 60.0
FRAME = 1.0 / 240.0


def drawn_times(arrives, frames, frame=FRAME, step=STEP):
    """The world time each of ``frames`` frames is drawn at, and each frame's blend.

    ``arrives(tick)`` is the real time tick ``tick`` is published at. Frame
    ``n`` is made at ``n * frame`` and reads the newest tick published by then.
    """
    blend = TickBlend(step)
    times, blends = [], []
    for number in range(1, frames + 1):
        now = number * frame
        tick = 0
        while arrives(tick + 1) <= now:
            tick += 1
        snapshot = SimpleNamespace(tick=tick, time=tick * step)
        blend.advance(snapshot, frame)
        older = blend.older
        times.append(snapshot.time if not blend.blending else
                     older.time * (1.0 - blend.alpha) + snapshot.time * blend.alpha)
        blends.append(blend.blending)
    return times, blends


def on_schedule(tick):
    return tick * STEP


def test_ticks_on_schedule_draw_every_frame_at_a_later_time_than_the_last():
    times, _ = drawn_times(on_schedule, 240)
    steps = [second - first for first, second in zip(times[8:], times[9:])]
    assert min(steps) > 0.0
    assert max(steps) == pytest.approx(FRAME)         # as far as the frame is long


def test_frames_are_drawn_no_later_than_the_newest_tick():
    times, _ = drawn_times(on_schedule, 240)
    for number, drawn in enumerate(times, 1):
        assert drawn <= number * FRAME + 1e-9


@pytest.mark.parametrize('late', [1, 3, 9, 30])
def test_a_tick_late_by_some_frames_repeats_the_frames_after_it_was_due(late):
    delayed = 20

    def arrives(tick):
        return tick * STEP + (late * FRAME if tick >= delayed else 0.0)

    times, _ = drawn_times(arrives, 240)
    steps = [second - first for first, second in zip(times[8:], times[9:])]
    assert min(steps) >= 0.0                          # never back
    assert max(steps) <= FRAME + 1e-9                 # never a jump
    # The frame the tick was due at still reaches the previous tick's time.
    assert sum(1 for step in steps if step == 0.0) == late - 1


def test_a_late_tick_is_not_caught_up_after():
    def arrives(tick):
        return tick * STEP + (6 * FRAME if tick >= 20 else 0.0)

    delayed, _ = drawn_times(arrives, 240)
    steady, _ = drawn_times(on_schedule, 240)
    assert delayed[-1] == pytest.approx(steady[-1] - 6 * FRAME)


def test_the_first_frames_draw_the_newest_snapshot_as_it_is():
    blend = TickBlend(STEP)
    assert blend.advance(SimpleNamespace(tick=1, time=STEP), FRAME) == 1.0
    assert not blend.blending and blend.changed and blend.older is None
    assert blend.advance(SimpleNamespace(tick=1, time=STEP), FRAME) == 1.0
    assert not blend.changed


def test_a_frame_in_the_same_tick_goes_on_from_the_last_and_keeps_the_older_snapshot():
    blend = TickBlend(STEP)
    first = SimpleNamespace(tick=1, time=STEP)
    second = SimpleNamespace(tick=2, time=2 * STEP)
    blend.advance(first, 0.0)
    alphas = []
    blend.advance(second, FRAME)
    alphas.append(blend.alpha)
    assert blend.changed and blend.older is first
    for _ in range(3):
        blend.advance(second, FRAME)
        alphas.append(blend.alpha)
        assert not blend.changed and blend.older is first
    assert alphas == pytest.approx([k * FRAME / STEP for k in range(4)])


def test_a_frame_longer_than_a_tick_draws_the_newest_snapshot():
    blend = TickBlend(STEP)
    blend.advance(SimpleNamespace(tick=1, time=STEP), 0.0)
    blend.advance(SimpleNamespace(tick=2, time=2 * STEP), 0.0)
    assert blend.advance(SimpleNamespace(tick=2, time=2 * STEP), 0.5) == 1.0
    assert blend.blending


def test_a_world_that_skipped_ticks_blends_from_the_snapshot_before():
    blend = TickBlend(STEP)
    before = SimpleNamespace(tick=1, time=STEP)
    blend.advance(before, 0.0)
    blend.advance(SimpleNamespace(tick=5, time=5 * STEP), FRAME)
    assert blend.older is before and blend.blending
    assert 0.0 <= blend.alpha <= 1.0


def test_negative_time_adds_none():
    blend = TickBlend(STEP)
    blend.advance(SimpleNamespace(tick=1, time=STEP), 0.0)
    snapshot = SimpleNamespace(tick=2, time=2 * STEP)
    blend.advance(snapshot, 0.0)
    held = blend.alpha
    blend.advance(snapshot, -1.0)
    assert blend.alpha == held


def test_forget_draws_the_next_snapshot_as_it_is():
    blend = TickBlend(STEP)
    blend.advance(SimpleNamespace(tick=1, time=STEP), 0.0)
    blend.advance(SimpleNamespace(tick=2, time=2 * STEP), FRAME)
    blend.forget()
    assert blend.older is None and not blend.blending and blend.alpha == 1.0
    assert blend.advance(SimpleNamespace(tick=3, time=3 * STEP), FRAME) == 1.0
    assert blend.changed


def test_a_step_that_is_not_above_nought_is_refused():
    with pytest.raises(ValueError, match='step'):
        TickBlend(0.0)
