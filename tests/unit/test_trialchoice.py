"""TrialChoice: the arm of a frame setting that costs least on this machine, found by drawing each in turn."""
import pytest

from OpenGLContext.passes.trialchoice import TrialChoice

ARMS = ('off', 'opaque', 'cutouts')


def _run(choice, costs, frames, gpu_lag=2):
    """Draw ``frames`` frames; each arm costs ``costs[arm]`` ms of CPU and GPU, the GPU's reading arriving ``gpu_lag`` frames late"""
    pending = []
    drawn = []
    for _ in range(frames):
        draw = choice.next_frame()
        drawn.append(draw)
        pending.append(draw)
        cpu = costs[draw.arm]
        choice.record_cpu(draw, cpu)
        if len(pending) > gpu_lag:
            late = pending.pop(0)
            choice.record_gpu(late, costs[late.arm])
    return drawn


class TestTheTrial:
    def test_each_arm_is_drawn_in_blocks_a_round_at_a_time(self):
        choice = TrialChoice(ARMS, block=4, rounds=2, settle=1)
        drawn = _run(choice, dict.fromkeys(ARMS, 5.0), 24)
        assert [draw.arm for draw in drawn] == ['off'] * 4 + ['opaque'] * 4 + ['cutouts'] * 4 + ['off'] * 4 + ['opaque'] * 4 + ['cutouts'] * 4

    def test_the_frames_after_a_switch_are_not_counted(self):
        choice = TrialChoice(ARMS, block=4, rounds=1, settle=2)
        drawn = _run(choice, dict.fromkeys(ARMS, 5.0), 12)
        assert [draw.counted for draw in drawn] == [False, False, True, True] * 3

    def test_the_cheapest_arm_is_drawn_once_the_trial_ends(self):
        choice = TrialChoice(ARMS, block=4, rounds=2, settle=1, hold=50)
        _run(choice, {'off': 10.0, 'opaque': 7.0, 'cutouts': 8.0}, 60)
        assert choice.chosen == 'opaque'
        assert not choice.trialling
        assert {draw.arm for draw in _run(choice, {'off': 10.0, 'opaque': 7.0, 'cutouts': 8.0}, 10)} == {'opaque'}

    def test_a_gain_under_the_margin_leaves_the_first_arm(self):
        choice = TrialChoice(ARMS, block=4, rounds=2, settle=1, margin=0.05)
        _run(choice, {'off': 10.0, 'opaque': 9.7, 'cutouts': 9.8}, 60)
        assert choice.chosen == 'off'

    def test_a_frame_is_as_slow_as_its_slower_side(self):
        """The prepass costs the CPU a second set of draws; a frame bound by the CPU gains nothing from the GPU's saving"""
        choice = TrialChoice(ARMS, block=4, rounds=2, settle=1)
        pending = []
        for _ in range(60):
            draw = choice.next_frame()
            pending.append(draw)
            choice.record_cpu(draw, {'off': 12.0, 'opaque': 14.0, 'cutouts': 14.0}[draw.arm])
            if len(pending) > 2:
                late = pending.pop(0)
                choice.record_gpu(late, {'off': 12.0, 'opaque': 6.0, 'cutouts': 6.0}[late.arm])
        assert choice.chosen == 'off'

    def test_without_gpu_readings_the_cpu_time_decides(self):
        choice = TrialChoice(ARMS, block=4, rounds=2, settle=1, patience=10)
        costs = {'off': 10.0, 'opaque': 6.0, 'cutouts': 8.0}
        for _ in range(80):
            draw = choice.next_frame()
            choice.record_cpu(draw, costs[draw.arm])
        assert choice.chosen == 'opaque'

    def test_readings_of_frames_the_trial_did_not_count_are_dropped(self):
        choice = TrialChoice(ARMS, block=4, rounds=1, settle=2)
        draw = choice.next_frame()
        assert not draw.counted
        choice.record_cpu(draw, 1000.0)
        choice.record_gpu(draw, 1000.0)
        assert choice.samples('off') == ([], [])


class TestTheHold:
    def test_the_trial_is_run_again_after_the_frames_it_holds_for(self):
        choice = TrialChoice(ARMS, block=2, rounds=1, settle=0, hold=10, patience=4)
        costs = {'off': 10.0, 'opaque': 6.0, 'cutouts': 8.0}
        _run(choice, costs, 14)
        assert choice.chosen == 'opaque' and not choice.trialling
        _run(choice, {'off': 4.0, 'opaque': 6.0, 'cutouts': 8.0}, 40)
        assert choice.chosen == 'off'

    def test_a_restart_begins_a_trial_at_once(self):
        choice = TrialChoice(ARMS, block=2, rounds=1, settle=0, hold=1000, patience=4)
        _run(choice, dict.fromkeys(ARMS, 5.0), 20)
        assert not choice.trialling
        choice.restart()
        assert choice.trialling
        assert choice.next_frame().arm == 'off'

    def test_one_arm_is_chosen_without_a_trial(self):
        choice = TrialChoice(('only',))
        assert not choice.trialling
        assert choice.next_frame().arm == 'only'


class TestTheArguments:
    @pytest.mark.parametrize('arguments', [{'block': 0}, {'rounds': 0}, {'settle': -1}, {'hold': 0}, {'margin': -0.1}])
    def test_a_schedule_with_no_frames_in_it_is_refused(self, arguments):
        with pytest.raises(ValueError):
            TrialChoice(ARMS, **arguments)

    def test_settle_must_leave_a_frame_in_each_block(self):
        with pytest.raises(ValueError):
            TrialChoice(ARMS, block=3, settle=3)

    def test_no_arms_are_refused(self):
        with pytest.raises(ValueError):
            TrialChoice(())


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))
