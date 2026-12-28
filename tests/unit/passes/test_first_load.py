"""Which frame of a traced view starts its histories again (:mod:`~OpenGLContext.passes.firstload`)."""
import pytest

from OpenGLContext.passes.firstload import FirstLoad
from OpenGLContext.passes.temporalaa import TemporalPlan


@pytest.mark.parametrize('frames, expected', [
    ([True, True, True], [False, False, False]),            # whole from the first frame: nothing to drop
    ([False, False, True, True], [False, False, True, False]),
    ([False, True, False, True], [False, True, False, False]),  # a tile that arrives later restarts nothing
    ([False, False, False], [False, False, False]),
], ids=['whole at once', 'loaded over frames', 'streamed afterwards', 'never whole'])
def test_the_frame_after_the_first_whole_one_of_a_load_is_the_one_that_restarts(frames, expected):
    loading = FirstLoad()
    taken = []
    for whole in frames:
        loading.drawn(whole)
        taken.append(loading.take())
    assert taken == expected
    assert not loading.due


def test_restarting_the_jitter_cycle_keeps_the_history():
    plan = TemporalPlan('taa')

    def frame():
        return plan.begin_frame((64, 64), 1.0, 'one', 'scene')

    for _ in range(5):
        frame()
    plan.restart(keep_history=True)
    after = frame()
    assert (after.index, after.accumulated, after.history_valid) == (0, 5, True)
    assert after.jitter == TemporalPlan('taa').begin_frame((64, 64), 1.0, 'one', 'scene').jitter
    assert plan.frames_to_converge() > 0


def test_restarting_without_the_history_begins_as_the_first_frame_does():
    plan = TemporalPlan('taa')
    plan.begin_frame((64, 64), 1.0, 'one', 'scene')
    plan.restart(keep_history=False)
    after = plan.begin_frame((64, 64), 1.0, 'one', 'scene')
    assert (after.index, after.accumulated, after.history_valid, after.reset_reason) == (0, 0, False, 'restarted')
