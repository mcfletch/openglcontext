"""The examples of the rendering guide's temporal chapter (``docs/guide/examples/temporal_*.py``) show what the page says they do."""
from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from OpenGLContext.passes import temporalaa, webgpurayfilter, webgputemporal
from OpenGLContext.passes.dynamicresolution import DynamicResolution
from OpenGLContext.passes.taapass import camera_motion_pixels, colour_box_sigmas, kernel_sigma
from tests.unit.guide_examples import load

SIZE = (64, 64)


# the jitter

def test_the_jitter_cycle_has_eight_distinct_offsets_inside_a_pixel() -> None:
    offsets = [temporalaa.ProjectionJitter(8).offset(number) for number in range(8)]
    assert len(set(offsets)) == 8
    assert all(-0.5 <= x < 0.5 and -0.5 <= y < 0.5 for x, y in offsets)
    assert offsets[0] == (0.0, pytest.approx(-1.0 / 6.0))
    assert offsets[1] == (-0.25, pytest.approx(1.0 / 6.0))


def test_the_edge_position_error_falls_as_the_cycle_gets_longer() -> None:
    jitter = load('temporal_jitter')
    errors = [jitter.edge_error(picture) for picture in (jitter.frame((0.0, 0.0)), jitter.accumulate(8, 8), jitter.accumulate(16, 16),
                                                          jitter.accumulate(32, 32, 32))]
    assert errors == pytest.approx([0.254, 0.083, 0.049, 0.023], abs=0.003)
    assert errors[0] > errors[1] > errors[2] > errors[3]


def test_the_pixel_error_against_the_true_coverage_falls_with_the_jitter() -> None:
    jitter = load('temporal_jitter')
    one = jitter.pixel_error(jitter.frame((0.0, 0.0)))
    eight = jitter.pixel_error(jitter.accumulate(8, 8))
    assert one == pytest.approx(0.0160, abs=0.0005)
    assert eight == pytest.approx(0.0053, abs=0.0005)
    assert eight < one / 2.5


def test_a_cycle_of_one_offset_leaves_the_edge_where_one_sample_has_it() -> None:
    jitter = load('temporal_jitter')
    still = jitter.edge_error(jitter.accumulate(16, 1))
    assert still > 0.2
    assert still > 2.0 * jitter.edge_error(jitter.accumulate(16, 16))


def test_the_first_frames_are_averaged_evenly_and_the_sixteenth_weighs_a_sixteenth() -> None:
    jitter = load('temporal_jitter')
    cycle = temporalaa.ProjectionJitter(8)
    frames = [jitter.frame(cycle.offset(number)) for number in range(16)]
    assert np.allclose(jitter.accumulate(5), np.mean(frames[:5], axis=0))
    assert np.allclose(jitter.accumulate(16), np.mean(frames, axis=0))
    after = jitter.accumulate(17)
    assert np.allclose(after, jitter.accumulate(16) * (15.0 / 16.0) + jitter.frame(cycle.offset(16)) / 16.0)


def test_the_true_coverage_of_a_pixel_on_the_edge_lies_between_0_and_1() -> None:
    jitter = load('temporal_jitter')
    truth = jitter.coverage()
    assert truth.min() == 0.0 and truth.max() == 1.0
    assert 0 < np.count_nonzero((truth > 0.0) & (truth < 1.0)) <= 2 * jitter.SIZE
    assert np.allclose(truth.sum(axis=1), jitter.edge_positions(), atol=1e-3)


def test_the_jitter_script_prints_its_table(capsys: Any) -> None:
    load('temporal_jitter').main()
    out = capsys.readouterr().out
    assert 'one sample a pixel' in out and '32 frames, 32 offsets' in out and '0.254' in out


# the clamp

def test_a_history_taken_as_it_is_leaves_a_trail_behind_a_moving_bar_and_the_clip_removes_it() -> None:
    clamp = load('temporal_clamp')
    trails = {}
    for mode in ('none', 'clip', 'motion'):
        history, current = clamp.moving_bar(40, 0.5, mode)
        trails[mode] = clamp.trail(history, current)
    assert trails['none'] == pytest.approx(3.61, abs=0.05)
    assert trails['clip'] < 0.01
    assert trails['motion'] < 0.01


def test_the_clip_keeps_the_trail_away_at_the_narrow_box_of_a_moving_camera_too() -> None:
    clamp = load('temporal_clamp')
    history, current = clamp.moving_bar(40, 0.5, 'clip', colour_box_sigmas(4.0))
    assert clamp.trail(history, current) < 0.01


def test_a_history_found_where_the_surface_was_follows_a_bar_that_moves_whole_pixels_exactly() -> None:
    clamp = load('temporal_clamp')
    history, current = clamp.moving_bar(40, 1.0, 'motion')
    assert np.allclose(history, current)
    clipped, current = clamp.moving_bar(40, 1.0, 'clip')
    assert not np.allclose(clipped, current, atol=0.05)


def test_the_clip_leaves_a_value_inside_the_box_and_puts_one_outside_on_its_edge() -> None:
    clamp = load('temporal_clamp')
    current = np.zeros(clamp.PIXELS)
    current[10] = 1.0
    mean, spread = clamp.neighbourhood(current)
    history = np.zeros(clamp.PIXELS)
    history[10] = 0.5
    history[20] = 0.5
    clipped = clamp.clip_history(history, current, 2.0)
    assert clipped[10] == history[10]
    assert clipped[20] == pytest.approx(0.0, abs=1e-3)
    history[11] = 1.0
    clipped = clamp.clip_history(history, current, 0.75)
    assert clipped[11] == pytest.approx(mean[11] + 0.75 * spread[11])


def test_a_line_thinner_than_a_pixel_at_rest_loses_most_of_its_light_to_the_clip() -> None:
    clamp = load('temporal_clamp')
    free = clamp.thin_line(0.0)
    still = clamp.thin_line(colour_box_sigmas(0.0))
    moving = clamp.thin_line(colour_box_sigmas(4.0))
    assert free == pytest.approx(0.626, abs=0.01)
    assert still == pytest.approx(0.061, abs=0.01)
    assert moving == pytest.approx(0.061, abs=0.01)


def test_the_box_is_two_deviations_wide_for_a_still_camera_and_three_quarters_for_a_fast_one() -> None:
    assert colour_box_sigmas(0.0) == 2.0
    assert colour_box_sigmas(4.0) == 0.75
    assert colour_box_sigmas(100.0) == 0.75
    assert colour_box_sigmas(2.0) == pytest.approx(1.375)


def test_an_unknown_mode_is_refused() -> None:
    clamp = load('temporal_clamp')
    with pytest.raises(ValueError, match='none, clip or motion'):
        clamp.moving_bar(4, 1.0, 'blend')


def test_the_clamp_script_prints_both_tables(capsys: Any) -> None:
    load('temporal_clamp').main()
    out = capsys.readouterr().out
    assert 'camera still: 2.00' in out and '0.75' in out and 'motion' in out and '0.061' in out


# the numbers the chapter quotes of the plan, the resolve and the controllers

def test_a_half_size_frame_is_drawn_with_32_offsets_and_a_history_of_32_frames_at_a_texture_bias_of_minus_1() -> None:
    plan = temporalaa.TemporalPlan('taau', 0.5)
    frame = plan.begin_frame((3840, 2160), 1.0, 'one', 0)
    assert frame.internal_size == (1920, 1080) and frame.output_size == (3840, 2160)
    assert (plan.jitter.phases, plan.accumulation, plan.mip_bias) == (32, 32, -1.0)
    assert not frame.history_valid and frame.reset_reason == 'first frame'


def test_the_cycle_and_the_history_for_each_preset() -> None:
    cycles = {scale: (temporalaa.TemporalPlan('taau', scale).jitter.phases, temporalaa.TemporalPlan('taau', scale).accumulation)
              for scale in (0.5, 0.588, 0.667, 0.8, 1.0)}
    assert cycles == {0.5: (32, 32), 0.588: (23, 23), 0.667: (18, 18), 0.8: (12, 16), 1.0: (8, 16)}
    taa = temporalaa.TemporalPlan('taa')
    assert (taa.jitter.phases, taa.accumulation, taa.mip_bias) == (8, 16, 0.0)


def test_a_still_camera_wants_frames_until_the_history_is_full_and_a_move_starts_the_count_again() -> None:
    plan = temporalaa.TemporalPlan('taau', 0.5)
    wanted = []
    for _ in range(32):
        plan.begin_frame((64, 64), 1.0, 'one', 0)
        wanted.append(plan.frames_to_converge())
    assert wanted == list(range(31, -1, -1))
    plan.begin_frame((64, 64), 1.0, 'one', 0, moved=True)
    assert plan.frames_to_converge() == 31


def test_the_resolve_block_of_a_still_camera_at_half_size() -> None:
    plan = temporalaa.TemporalPlan('taau', 0.5)
    plan.begin_frame((3840, 2160), 1.0, 'one', 0)
    frame = plan.begin_frame((3840, 2160), 1.0, 'one', 0)
    settings = webgputemporal.resolve_settings(frame, np.identity(4), np.identity(4), plan.accumulation)
    assert kernel_sigma(0.5) == pytest.approx(0.12)
    assert settings.clip[0] == 2.0
    assert settings.clip[1] == pytest.approx(1.0 / (2.0 * 0.12 ** 2))
    assert settings.clip[2] == pytest.approx(32 * 2.0 * np.pi * 0.12 ** 2)
    assert settings.jitter[2] == 1.0 and settings.jitter[3] == 0.5


def test_a_camera_that_moves_four_pixels_narrows_the_box_to_three_quarters_of_a_deviation() -> None:
    plan = temporalaa.TemporalPlan('taa')
    plan.begin_frame((1000, 1000), 1.0, 'one', 0)
    frame = plan.begin_frame((1000, 1000), 1.0, 'one', 0)
    shift = np.identity(4)
    shift[3, 0] = 2.0 * 4.0 / 1000.0
    assert camera_motion_pixels(shift, (1000, 1000)) == pytest.approx(4.0)
    settings = webgputemporal.resolve_settings(frame, np.identity(4), shift, plan.accumulation)
    assert settings.clip[0] == 0.75


def test_the_render_scale_steps_down_after_three_slow_frames_to_the_step_that_fits() -> None:
    steps = DynamicResolution(15.0)
    assert steps.steps == (0.5, 0.588, 0.667, 0.8, 1.0)
    for _ in range(3):
        steps.observe(22.0, 1.0)
    assert steps.scale == 0.8
    heavy = DynamicResolution(15.0)
    for _ in range(3):
        heavy.observe(30.0, 1.0)
    assert heavy.scale == 0.667


def test_the_render_scale_steps_up_after_thirty_frames_that_leave_room() -> None:
    steps = DynamicResolution(15.0)
    steps.reset(0.5)
    for _ in range(29):
        steps.observe(6.0, steps.scale)
    assert steps.scale == 0.5
    steps.observe(6.0, steps.scale)
    assert steps.scale == 0.588


def test_the_ray_filter_averages_12_frames_evenly_and_then_weighs_a_frame_0_08_while_the_view_moves() -> None:
    assert webgpurayfilter.NEW_FRAME == 0.08 and webgpurayfilter.SETTLE == 64
    weights = [webgpurayfilter.frame_weight(age, 0) for age in range(14)]
    assert weights[:12] == [1.0 / (age + 1) for age in range(12)]
    assert weights[12:] == [0.08, 0.08]


def test_a_still_view_averages_up_to_64_frames_of_the_ray_filter() -> None:
    weights = [webgpurayfilter.frame_weight(age, age) for age in range(80)]
    assert weights[:64] == [1.0 / (age + 1) for age in range(64)]
    assert weights[64:] == [webgpurayfilter.SETTLED_FRAME] * 16


# the engine script

def _drawn(**options: Any) -> Any:
    from OpenGLContext.testing.glcontext import vulkan_unavailable

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    return load('temporal_upscale').draw(SIZE, software=True, **options)


@pytest.fixture(scope='module')
def half() -> Any:
    return _drawn(scale=0.5)


def test_a_half_scale_frame_draws_the_scene_at_half_the_window_and_resolves_to_the_window(half: Any) -> None:
    assert half.output_size == SIZE
    assert half.scene_size == (32, 32)
    assert half.history_size == SIZE
    assert half.image.shape == (64, 64, 3)
    assert 'scene' in half.targets and 'temporal.history' in half.targets and 'scene-depth' in half.targets


def test_a_still_camera_asks_for_31_more_frames_after_the_first_and_none_after_the_32nd(half: Any) -> None:
    assert half.wanted == list(range(31, -1, -1))


def test_the_history_holds_a_picture_where_the_scene_was_drawn(half: Any) -> None:
    assert half.history.shape == (64, 64, 4)
    lit = half.history[..., :3].mean(axis=2)
    assert lit.max() > 0.2 and lit.std() > 0.02


def test_a_scale_of_one_draws_and_resolves_at_the_window_size() -> None:
    full = _drawn(scale=1.0)
    assert full.scene_size == full.history_size == SIZE
    assert full.wanted[0] == 15 and full.wanted[-1] == 0


def test_the_upscale_script_main_prints_the_sizes(half: Any, capsys: Any, monkeypatch: Any) -> None:
    script = load('temporal_upscale')
    monkeypatch.setattr(script, 'draw', lambda *args, **named: half)
    script.main([])
    out = capsys.readouterr().out
    assert 'window 64x64, scene target 32x32, history 64x64' in out
    assert 'jitter cycle 32 offsets, history of 32 frames, texture mip bias -1.00' in out


def test_a_camera_move_over_an_unchanged_world_keeps_most_of_the_ray_filters_history() -> None:
    weight = webgpurayfilter.view_weight
    assert weight(500, unchanged=500, still=0, moved=True) == webgpurayfilter.MOVED_FRAME
    assert webgpurayfilter.SETTLED_FRAME < webgpurayfilter.MOVED_FRAME < webgpurayfilter.NEW_FRAME
    # stopping does not raise the weight, and the average goes on down
    assert weight(500, unchanged=500, still=1, moved=False) == webgpurayfilter.MOVED_FRAME
    assert weight(500, unchanged=500, still=200, moved=False) == webgpurayfilter.SETTLED_FRAME


def test_a_change_of_the_world_weighs_a_new_frame_of_the_ray_filter_0_08_whether_the_camera_moves() -> None:
    for moved in (True, False):
        assert webgpurayfilter.view_weight(500, unchanged=0, still=0, moved=moved) == webgpurayfilter.NEW_FRAME


def test_the_first_frames_of_the_ray_filter_are_averaged_evenly_while_the_camera_moves() -> None:
    assert [webgpurayfilter.view_weight(age, unchanged=age, still=0, moved=True) for age in range(4)] == [1.0, 0.5, 1 / 3, 0.25]
