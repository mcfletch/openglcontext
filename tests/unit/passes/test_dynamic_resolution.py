"""The render scale that follows the GPU's frame time (no GL)."""
import pytest

from OpenGLContext.passes.dynamicresolution import PRESETS, DynamicResolution

TARGET = 16.0


def run(controller, cost, frames):
    """Feed ``frames`` readings of ``cost(scale)`` milliseconds; the scales the controller chose, one a frame."""
    chosen = []
    for _ in range(frames):
        controller.observe(cost(controller.scale), controller.scale)
        chosen.append(controller.scale)
    return chosen


def quadratic(fixed, variable):
    """A frame that costs ``fixed`` plus ``variable`` for each pixel it draws, in milliseconds at full size."""
    return lambda scale: fixed + variable * scale * scale


class TestThePresets:
    def test_they_are_the_documented_steps_from_a_quarter_size_to_full(self):
        assert PRESETS == (0.25, 0.35, 0.5, 0.588, 0.667, 0.8, 1.0)

    def test_the_floor_is_half_size_unless_one_is_given(self):
        assert DynamicResolution(TARGET).steps == (0.5, 0.588, 0.667, 0.8, 1.0)

    def test_a_floor_of_a_quarter_adds_the_two_steps_below_half_size(self):
        assert DynamicResolution(TARGET, floor=0.25).steps == PRESETS

    def test_it_starts_at_the_largest(self):
        assert DynamicResolution(TARGET).scale == 1.0

    def test_a_ceiling_between_presets_is_a_step_of_its_own(self):
        controller = DynamicResolution(TARGET, ceiling=0.7)
        assert controller.scale == 0.7
        assert controller.steps == (0.5, 0.588, 0.667, 0.7)

    def test_a_floor_removes_the_smaller_steps(self):
        assert DynamicResolution(TARGET, floor=0.667).steps == (0.667, 0.8, 1.0)

    def test_a_ceiling_below_the_floor_is_refused(self):
        with pytest.raises(ValueError, match='ceiling'):
            DynamicResolution(TARGET, ceiling=0.4)

    def test_a_target_of_nothing_is_refused(self):
        with pytest.raises(ValueError, match='target'):
            DynamicResolution(0.0)


class TestStepsDown:
    def test_a_frame_over_the_target_for_a_few_readings_in_a_row_takes_a_step(self):
        controller = DynamicResolution(TARGET, drop_after=3)
        for _ in range(2):
            controller.observe(20.0, 1.0)
        assert controller.scale == 1.0
        controller.observe(20.0, 1.0)
        assert controller.scale == 0.8

    def test_a_single_slow_frame_between_good_ones_changes_nothing(self):
        controller = DynamicResolution(TARGET, drop_after=3)
        for ms in (12.0, 12.0, 30.0, 12.0, 12.0, 30.0, 12.0):
            controller.observe(ms, 1.0)
        assert controller.scale == 1.0

    def test_a_frame_far_over_the_target_takes_as_many_steps_as_bring_it_under(self):
        controller = DynamicResolution(TARGET, drop_after=1)
        controller.observe(32.0, 1.0)
        assert controller.scale in (0.667, 0.588, 0.5)
        assert 32.0 * (controller.scale / 1.0) ** 2 <= TARGET * 1.05

    def test_it_stops_at_the_smallest(self):
        controller = DynamicResolution(TARGET, drop_after=1)
        for _ in range(20):
            controller.observe(100.0, controller.scale)
        assert controller.scale == 0.5

    def test_readings_taken_at_another_scale_than_the_current_are_left_out(self):
        """A reading is a frame or two late: it describes the scale before the last step."""
        controller = DynamicResolution(TARGET, drop_after=1)
        controller.observe(20.0, 1.0)
        assert controller.scale == 0.8
        controller.observe(20.0, 1.0)
        assert controller.scale == 0.8


class TestStepsUp:
    def test_it_waits_for_a_run_of_frames_that_would_fit_at_the_next_step(self):
        controller = DynamicResolution(TARGET, ceiling=1.0, raise_after=5)
        controller.observe(40.0, 1.0)
        controller.observe(40.0, 1.0)
        controller.observe(40.0, 1.0)
        assert controller.scale < 1.0
        scale = controller.scale
        for _ in range(4):
            controller.observe(4.0, controller.scale)
        assert controller.scale == scale
        controller.observe(4.0, controller.scale)
        assert controller.scale > scale

    def test_it_does_not_step_up_to_a_size_that_would_miss_the_target(self):
        controller = DynamicResolution(TARGET, raise_after=3, drop_after=1)
        controller.observe(20.0, 1.0)
        assert controller.scale == 0.8
        for _ in range(50):
            controller.observe(15.5, 0.8)
        assert controller.scale == 0.8

    def test_it_stops_at_the_ceiling(self):
        controller = DynamicResolution(TARGET, ceiling=0.8, raise_after=1)
        for _ in range(20):
            controller.observe(1.0, controller.scale)
        assert controller.scale == 0.8


class TestAFrameCostThatDoesNotMove:
    @pytest.mark.parametrize('fixed, variable', [(2.0, 30.0), (3.0, 22.0), (5.0, 14.0), (1.0, 60.0)])
    def test_it_settles_under_the_target_and_stays(self, fixed, variable):
        cost = quadratic(fixed, variable)
        controller = DynamicResolution(TARGET)
        chosen = run(controller, cost, 400)
        settled = chosen[-300:]
        assert len(set(settled)) == 1, set(settled)
        assert cost(settled[-1]) <= TARGET or settled[-1] == 0.5

    def test_a_scene_that_fits_at_full_size_stays_there(self):
        assert set(run(DynamicResolution(TARGET), quadratic(2.0, 8.0), 200)) == {1.0}

    def test_the_scale_that_fits_is_the_largest_that_does(self):
        cost = quadratic(2.0, 30.0)
        chosen = run(DynamicResolution(TARGET), cost, 400)[-1]
        larger = [step for step in PRESETS if step > chosen]
        assert all(cost(step) > TARGET * 0.85 for step in larger[:1])

    def test_a_scene_that_gets_cheaper_climbs_back(self):
        controller = DynamicResolution(TARGET)
        run(controller, quadratic(2.0, 40.0), 200)
        low = controller.scale
        run(controller, quadratic(2.0, 8.0), 400)
        assert controller.scale > low


class TestAStepThatCostsMoreThanItIsPredictedTo:
    """The prediction scales a reading by the ratio of the scales squared; a scene whose cost jumps at one scale makes every climb to it a miss."""

    @staticmethod
    def cliff(scale):
        return {0.5: 6.0, 0.588: 7.0, 0.667: 8.0, 0.8: 22.0, 1.0: 30.0}.get(scale, 5.0)

    def moves(self, chosen):
        return [index for index in range(1, len(chosen)) if chosen[index] != chosen[index - 1]]

    def test_the_climb_into_the_miss_is_tried_less_and_less_often(self):
        chosen = run(DynamicResolution(TARGET), self.cliff, 20000)
        into = [index for index in self.moves(chosen) if chosen[index] == 0.8]
        gaps = [after - before for before, after in zip(into, into[1:])]
        assert len(into) <= 30
        assert gaps[1] >= 1.8 * gaps[0] and gaps[-1] >= 12 * gaps[0]
        assert chosen.count(0.8) < len(chosen) // 20

    def test_a_climb_that_holds_ends_the_waiting(self):
        controller = DynamicResolution(TARGET, drop_after=2, raise_after=10)
        run(controller, self.cliff, 400)
        run(controller, quadratic(2.0, 8.0), 3000)
        assert controller.scale == 1.0
        run(controller, lambda scale: 20.0, 2)
        assert controller.scale < 1.0
        held = run(controller, lambda scale: 6.0, 10)
        assert held[-1] > held[0]


class TestTheReport:
    def test_a_change_of_step_is_reported_once(self):
        controller = DynamicResolution(TARGET, drop_after=1)
        controller.observe(20.0, 1.0)
        assert controller.changed()
        assert not controller.changed()

    def test_reset_puts_it_at_a_scale_and_forgets_the_run(self):
        controller = DynamicResolution(TARGET, drop_after=2)
        controller.observe(20.0, 1.0)
        controller.reset(1.0)
        controller.observe(20.0, 1.0)
        assert controller.scale == 1.0

    def test_a_target_change_applies_to_the_next_readings(self):
        controller = DynamicResolution(TARGET, drop_after=1)
        controller.target = 40.0
        controller.observe(20.0, 1.0)
        assert controller.scale == 1.0
