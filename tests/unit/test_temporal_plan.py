"""Jitter and the temporal plan: what a frame is drawn offset by, and whether its history is usable."""
import numpy as np
import pytest

from OpenGLContext.passes import shadowmath, temporalaa
from OpenGLContext.passes.temporalaa import ProjectionJitter, TemporalPlan, halton, phase_count


def test_halton_base_two_is_the_van_der_corput_sequence():
    assert [halton(i, 2) for i in range(1, 8)] == [0.5, 0.25, 0.75, 0.125, 0.625, 0.375, 0.875]


def test_halton_base_three_is_the_radical_inverse_in_three():
    values = [halton(i, 3) for i in range(1, 5)]
    assert values == pytest.approx([1 / 3, 2 / 3, 1 / 9, 4 / 9])


def test_halton_refuses_index_zero_because_every_base_answers_zero_for_it():
    with pytest.raises(ValueError):
        halton(0, 2)


@pytest.mark.parametrize(('scale', 'phases'), [(1.0, 8), (0.667, 18), (0.588, 23), (0.5, 32), (0.25, 32)])
def test_phase_count_grows_with_the_square_of_the_upscale_ratio_to_a_ceiling_of_32(scale, phases):
    assert phase_count(scale) == phases


def test_the_offsets_cover_the_pixel_without_repeating_inside_one_cycle():
    jitter = ProjectionJitter(8)
    offsets = [jitter.offset(frame) for frame in range(8)]
    assert len(set(offsets)) == 8
    assert all(-0.5 <= x < 0.5 and -0.5 <= y < 0.5 for x, y in offsets)
    assert jitter.offset(8) == jitter.offset(0)


def test_the_offsets_have_zero_mean_over_a_cycle_so_the_resolved_image_does_not_drift():
    jitter = ProjectionJitter(16)
    mean = np.mean([jitter.offset(f) for f in range(16)], axis=0)
    assert abs(mean[0]) < 0.05 and abs(mean[1]) < 0.05


def _project(matrix, eye_point):
    clip = np.append(np.asarray(eye_point, 'd'), 1.0) @ np.asarray(matrix, 'd')
    return clip[:3] / clip[3]


@pytest.mark.parametrize('point', [(0.3, -0.2, -5.0), (-1.0, 0.5, -20.0), (0.0, 0.0, -1.0)])
def test_the_jittered_projection_moves_a_point_by_the_offset_in_pixels_at_any_depth(point):
    size = (640, 360)
    projection = shadowmath.perspective_matrix(1.0, 640 / 360, 0.1, 100.0)
    jitter = ProjectionJitter(8)
    for frame in range(8):
        dx, dy = jitter.offset(frame)
        moved = _project(jitter.jittered(projection, frame, size), point)
        plain = _project(projection, point)
        assert (moved[0] - plain[0]) * size[0] / 2 == pytest.approx(dx, abs=1e-4)
        assert (moved[1] - plain[1]) * size[1] / 2 == pytest.approx(dy, abs=1e-4)
        assert moved[2] == pytest.approx(plain[2], abs=1e-5)


def test_an_orthographic_projection_jitters_the_same_way():
    from vrml.vrml97 import transformmatrix
    size = (100, 100)
    projection = transformmatrix.orthoMatrix(-1, 1, -1, 1, 0.1, 10.0)
    jitter = ProjectionJitter(8)
    dx, dy = jitter.offset(3)
    moved = _project(jitter.jittered(projection, 3, size), (0.2, 0.1, -3.0))
    plain = _project(projection, (0.2, 0.1, -3.0))
    assert (moved[0] - plain[0]) * 50 == pytest.approx(dx, abs=1e-4)
    assert (moved[1] - plain[1]) * 50 == pytest.approx(dy, abs=1e-4)


def test_jittering_leaves_the_matrix_it_was_given_alone():
    projection = shadowmath.perspective_matrix(1.0, 1.0, 0.1, 10.0)
    before = projection.copy()
    ProjectionJitter(8).jittered(projection, 2, (64, 64))
    assert np.array_equal(projection, before)


class TestWhatDecidesWhetherHistoryIsUsable:
    @staticmethod
    def plan(**kw):
        return TemporalPlan(**kw)

    @staticmethod
    def frame(plan, **kw):
        arguments = dict(size=(1280, 720), fov=1.0, layout='one', scene=1)
        arguments.update(kw)
        return plan.begin_frame(**arguments)

    def test_the_first_frame_has_no_history(self):
        frame = self.frame(self.plan(mode='taa'))
        assert not frame.history_valid
        assert frame.reset_reason == 'first frame'

    def test_the_next_frame_with_nothing_changed_has_history(self):
        plan = self.plan(mode='taa')
        self.frame(plan)
        frame = self.frame(plan)
        assert frame.history_valid
        assert frame.reset_reason is None
        assert frame.index == 1

    @pytest.mark.parametrize(('change', 'reason'), [
        ({'size': (1920, 1080)}, 'resize'),
        ({'fov': 1.2}, 'field of view'),
        ({'layout': 'quad'}, 'view layout'),
        ({'scene': 2}, 'scene change'),
        ({'cut': True}, 'camera cut'),
    ])
    def test_a_change_the_history_does_not_describe_resets_it(self, change, reason):
        plan = self.plan(mode='taa')
        self.frame(plan)
        self.frame(plan)
        frame = self.frame(plan, **change)
        assert not frame.history_valid
        assert frame.reset_reason == reason
        assert frame.index == 0

    def test_a_frame_after_a_failed_one_has_no_history(self):
        plan = self.plan(mode='taa')
        self.frame(plan)
        plan.failed()
        frame = self.frame(plan)
        assert frame.reset_reason == 'failed frame'

    def test_a_field_of_view_within_rounding_keeps_the_history(self):
        plan = self.plan(mode='taa')
        self.frame(plan)
        assert self.frame(plan, fov=1.0 + 1e-9).history_valid

    def test_a_changed_scale_or_mode_resets_it(self):
        plan = self.plan(mode='taau', scale=0.5)
        self.frame(plan)
        assert self.frame(plan).history_valid
        plan.configure(mode='taau', scale=0.667)
        assert self.frame(plan).reset_reason == 'settings change'
        plan.configure(mode='taa', scale=0.667)
        assert self.frame(plan).reset_reason == 'settings change'

    def test_configuring_with_the_same_settings_keeps_it(self):
        plan = self.plan(mode='taau', scale=0.5)
        self.frame(plan)
        plan.configure(mode='taau', scale=0.5)
        assert self.frame(plan).history_valid

    def test_the_jitter_follows_the_frame_since_the_reset(self):
        plan = self.plan(mode='taa')
        offsets = [self.frame(plan).jitter for _ in range(3)]
        assert offsets == [ProjectionJitter(8).offset(i) for i in range(3)]
        reset = self.frame(plan, scene=9)
        assert reset.jitter == ProjectionJitter(8).offset(0)


class TestSizes:
    def test_taa_renders_at_the_windows_size_whatever_the_scale(self):
        frame = TemporalPlan(mode='taa', scale=0.5).begin_frame(size=(1920, 1080), fov=1.0, layout='one', scene=1)
        assert frame.internal_size == (1920, 1080)
        assert frame.output_size == (1920, 1080)

    def test_taau_renders_at_the_scaled_size_and_resolves_to_the_windows(self):
        frame = TemporalPlan(mode='taau', scale=0.5).begin_frame(size=(3840, 2160), fov=1.0, layout='one', scene=1)
        assert frame.internal_size == (1920, 1080)
        assert frame.output_size == (3840, 2160)

    def test_an_odd_scaled_size_rounds_and_is_never_zero(self):
        frame = TemporalPlan(mode='taau', scale=0.667).begin_frame(size=(1001, 3), fov=1.0, layout='one', scene=1)
        assert frame.internal_size == (668, 2)

    def test_the_jitter_cycle_is_longer_when_upscaling(self):
        taa = TemporalPlan(mode='taa')
        taau = TemporalPlan(mode='taau', scale=0.5)
        assert taa.jitter.phases == 8
        assert taau.jitter.phases == 32

    def test_the_mip_bias_is_log2_of_the_scale_plus_the_authored_bias(self):
        plan = TemporalPlan(mode='taau', scale=0.5, lod_bias=-0.25)
        assert plan.mip_bias == pytest.approx(-1.25)
        assert TemporalPlan(mode='taa', scale=0.5, lod_bias=0.0).mip_bias == 0.0


class TestSettling:
    def test_a_still_camera_wants_frames_until_the_history_is_as_long_as_it_will_be(self):
        plan = TemporalPlan(mode='taa', history_length=4)
        wanted = []
        for _ in range(6):
            frame = plan.begin_frame(size=(64, 64), fov=1.0, layout='one', scene=1)
            wanted.append(plan.frames_to_converge())
        assert wanted == [3, 2, 1, 0, 0, 0]
        assert frame.index == 5

    def test_an_upscaling_history_covers_the_whole_jitter_cycle(self):
        plan = TemporalPlan(mode='taau', scale=0.5, history_length=16)
        assert plan.accumulation == 32
        assert TemporalPlan(mode='taau', scale=0.5, history_length=48).accumulation == 48
        assert TemporalPlan(mode='taa', history_length=16).accumulation == 16

    def test_an_upscaling_camera_that_stops_wants_the_frames_of_a_whole_jitter_cycle(self):
        plan = TemporalPlan(mode='taau', scale=0.5, history_length=16)
        plan.begin_frame(size=(64, 64), fov=1.0, layout='one', scene=1)
        assert plan.frames_to_converge() == 31

    def test_a_camera_that_moves_starts_the_count_again_though_the_history_is_kept(self):
        plan = TemporalPlan(mode='taa', history_length=4)
        for _ in range(5):
            plan.begin_frame(size=(64, 64), fov=1.0, layout='one', scene=1)
        assert plan.frames_to_converge() == 0
        frame = plan.begin_frame(size=(64, 64), fov=1.0, layout='one', scene=1, moved=True)
        assert frame.history_valid
        assert plan.frames_to_converge() == 3
        wanted = []
        for _ in range(4):
            plan.begin_frame(size=(64, 64), fov=1.0, layout='one', scene=1)
            wanted.append(plan.frames_to_converge())
        assert wanted == [2, 1, 0, 0]

    def test_a_reset_starts_the_count_again(self):
        plan = TemporalPlan(mode='taa', history_length=4)
        for _ in range(6):
            plan.begin_frame(size=(64, 64), fov=1.0, layout='one', scene=1)
        plan.begin_frame(size=(32, 32), fov=1.0, layout='one', scene=1)
        assert plan.frames_to_converge() == 3

    def test_a_plan_that_is_off_wants_none(self):
        plan = TemporalPlan(mode='off')
        assert plan.frames_to_converge() == 0
        assert not plan.active


def test_off_is_the_default_mode_and_makes_no_frames_for_the_pipeline():
    assert not TemporalPlan().active
    assert temporalaa.MODES == ('off', 'taa', 'taau')
