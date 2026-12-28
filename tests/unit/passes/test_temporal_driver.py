"""The pass's temporal anti-aliasing for one frame: whether it runs, the jitter and the resolve (no GL)."""
import types

import numpy as np
import pytest

from OpenGLContext import contextdefinition, renderoptions
from OpenGLContext.passes import shadowmath
from OpenGLContext.passes.temporaldriver import TemporalDriver

SIZE = (640, 360)


def view(part=None):
    projection = shadowmath.perspective_matrix(1.0, 640 / 360, 0.1, 100.0)
    camera = types.SimpleNamespace(frustum=(57.0, 640 / 360, 0.1, 100.0))
    return types.SimpleNamespace(camera=camera, modelproj=np.identity(4) @ projection, projection=projection, part=part)


class Resolver:
    def __init__(self):
        self.calls = []
        self.released = False

    def resolve(self, scene, depth, frame, view_projection, history_length):
        self.calls.append((scene, depth, frame, view_projection, history_length))
        return 'image'

    def release(self):
        self.released = True


@pytest.fixture
def definition():
    renderoptions.reset_env_cache()
    return contextdefinition.ContextDefinition()


def driver_for(definition, **changes):
    for name, value in changes.items():
        if isinstance(value, dict):
            for leaf, each in value.items():
                setattr(getattr(definition, name), leaf, each)
        else:
            setattr(definition, name, value)
    driver = TemporalDriver(make_resolve=Resolver)
    driver.configure(definition)
    return driver


def test_the_option_is_off_unless_the_definition_asks(definition):
    driver = driver_for(definition)
    assert not driver.wanted
    assert driver.begin_draw([view()], SIZE, object()) is False
    projection = view().projection
    assert driver.jitter(projection) is projection


def test_a_frame_of_one_view_is_jittered_while_it_is_drawn_and_not_after(definition):
    driver = driver_for(definition, quality={'temporalAA': 'taa'})
    scene = object()
    frame_view = view()
    assert driver.begin_draw([frame_view], SIZE, scene)
    moved = driver.jitter(frame_view.projection)
    assert not np.array_equal(moved, frame_view.projection)
    driver.end_draw()
    assert driver.jitter(frame_view.projection) is frame_view.projection
    assert driver.active


def test_the_jitter_changes_from_frame_to_frame_and_repeats_after_a_cycle(definition):
    driver = driver_for(definition, quality={'temporalAA': 'taa'})
    scene = object()
    projection = view().projection
    seen = []
    for _ in range(9):
        driver.begin_draw([view()], SIZE, scene)
        seen.append(driver.jitter(projection).tobytes())
        driver.end_draw()
        driver.resolve('scene', 'depth')
    assert len(set(seen[:8])) == 8
    assert seen[8] == seen[0]


def test_several_views_are_drawn_without_it_and_the_reason_is_logged_once(definition, caplog):
    driver = driver_for(definition, quality={'temporalAA': 'taa'})
    with caplog.at_level('INFO'):
        assert driver.begin_draw([view(), view()], SIZE, object()) is False
        assert driver.begin_draw([view(), view()], SIZE, object()) is False
    assert caplog.text.count('one view') == 1
    assert not driver.active


def test_a_layer_is_drawn_without_it(definition):
    driver = driver_for(definition, quality={'temporalAA': 'taa'})
    assert driver.begin_draw([view(part=object())], SIZE, object()) is False


def test_taau_keeps_its_mode_and_logs_nothing(definition, caplog):
    with caplog.at_level('INFO'):
        driver = driver_for(definition, quality={'temporalAA': 'taau', 'renderScale': 0.5})
    assert caplog.text == ''
    assert driver.wanted
    assert driver.plan.mode == 'taau'
    assert driver.plan.scale == 0.5


def test_taau_draws_at_the_render_scale_of_the_window(definition):
    driver = driver_for(definition, quality={'temporalAA': 'taau', 'renderScale': 0.5})
    frames = [view()]
    assert driver.scene_size(frames, SIZE) == (320, 180)
    driver.begin_draw(frames, SIZE, object())
    assert driver._frame.internal_size == (320, 180)  # noqa: SLF001 what the resolve is given
    assert driver._frame.output_size == SIZE  # noqa: SLF001 what the resolve is given


def test_the_internal_size_is_rounded_and_never_zero(definition):
    driver = driver_for(definition, quality={'temporalAA': 'taau', 'renderScale': 0.588})
    assert driver.scene_size([view()], (1921, 1081)) == (1130, 636)
    assert driver.scene_size([view()], (1, 1)) == (1, 1)


def test_the_jitter_of_a_taau_frame_is_in_scene_pixels(definition):
    driver = driver_for(definition, quality={'temporalAA': 'taau', 'renderScale': 0.5})
    projection = view().projection
    driver.begin_draw([view()], SIZE, object())
    moved = driver.jitter(projection)
    offset = driver.plan.jitter.offset(0)
    assert (moved[3, 0] - projection[3, 0]) == pytest.approx(2.0 * offset[0] / 320, abs=1e-6)


def test_taa_and_off_draw_at_the_windows_size(definition):
    assert driver_for(definition, quality={'temporalAA': 'taa', 'renderScale': 0.5}).scene_size([view()], SIZE) == SIZE
    assert driver_for(definition, quality={'temporalAA': 'off', 'renderScale': 0.5}).scene_size([view()], SIZE) == SIZE


def test_a_window_that_is_not_resolved_is_drawn_at_its_own_size(definition):
    driver = driver_for(definition, quality={'temporalAA': 'taau', 'renderScale': 0.5})
    assert driver.scene_size([view(), view()], SIZE) == SIZE
    assert driver.scene_size([view(part=object())], SIZE) == SIZE


def test_a_change_of_render_scale_drops_the_history(definition):
    driver = driver_for(definition, quality={'temporalAA': 'taau', 'renderScale': 0.5})
    scene = object()
    for _ in range(2):
        driver.begin_draw([view()], SIZE, scene)
        driver.resolve('s', 'd')
    assert driver._frame is None  # noqa: SLF001 resolved
    definition.quality.renderScale = 0.667
    driver.configure(definition)
    driver.begin_draw([view()], SIZE, scene)
    assert driver._frame.reset_reason == 'settings change'  # noqa: SLF001 what the resolve is given
    assert driver._frame.internal_size == (427, 240)  # noqa: SLF001 what the resolve is given


def test_the_mip_bias_of_a_taau_frame_is_log2_of_the_scale_and_the_sharpening(definition):
    driver = driver_for(definition, quality={'temporalAA': 'taau', 'renderScale': 0.5, 'textureLodBias': (-0.25)})
    assert driver.mip_bias == pytest.approx(-1.25)


def test_the_resolve_is_given_the_frame_and_the_unjittered_matrix(definition):
    driver = driver_for(definition, quality={'temporalAA': 'taa'})
    frame_view = view()
    driver.begin_draw([frame_view], SIZE, object())
    assert driver.resolve('scene', 'depth') == 'image'
    scene, depth, frame, view_projection, history = driver._resolver.calls[0]  # noqa: SLF001 the fake records them
    assert (scene, depth) == ('scene', 'depth')
    assert not frame.history_valid
    assert np.array_equal(view_projection, frame_view.modelproj)
    assert history == driver.plan.accumulation
    assert not driver.active


def test_a_frame_not_drawn_jittered_is_not_resolved(definition):
    driver = driver_for(definition, quality={'temporalAA': 'taa'})
    assert driver.resolve('scene', 'depth') is None


@pytest.mark.tolerates_failures
def test_a_failed_resolve_switches_the_option_off_and_drops_the_history(definition, caplog):
    class Broken(Resolver):
        def resolve(self, *args):
            raise RuntimeError('driver says no')
    driver = TemporalDriver(make_resolve=Broken)
    driver.configure(definition)
    definition.quality.temporalAA = 'taa'
    driver.configure(definition)
    driver.begin_draw([view()], SIZE, object())
    with caplog.at_level('ERROR'):
        assert driver.resolve('scene', 'depth') is None
    assert not driver.wanted
    assert driver.begin_draw([view()], SIZE, object()) is False


def test_a_new_scene_resets_the_history(definition):
    driver = driver_for(definition, quality={'temporalAA': 'taa'})
    first, second = types.SimpleNamespace(), types.SimpleNamespace()
    driver.begin_draw([view()], SIZE, first)
    driver.resolve('s', 'd')
    driver.begin_draw([view()], SIZE, first)
    assert driver._frame.history_valid  # noqa: SLF001 what the next resolve is given
    driver.resolve('s', 'd')
    driver.begin_draw([view()], SIZE, second)
    assert driver._frame.reset_reason == 'scene change'  # noqa: SLF001 the frame the next resolve is given


def test_texture_sharpening_is_the_definitions(definition):
    driver = driver_for(definition, quality={'temporalAA': 'taa', 'textureLodBias': (-0.5)})
    assert driver.mip_bias == -0.5


def test_releasing_gives_the_history_back(definition):
    driver = driver_for(definition, quality={'temporalAA': 'taa'})
    driver.begin_draw([view()], SIZE, object())
    driver.resolve('s', 'd')
    resolver = driver._resolver  # noqa: SLF001 the fake whose release is checked
    driver.release()
    assert resolver.released
    driver.release()


class TestDynamicResolution:
    def test_it_is_off_unless_the_definition_asks(self, definition):
        driver = driver_for(definition, quality={'temporalAA': 'taau', 'renderScale': 0.8})
        assert driver.dynamic is None
        assert driver.plan.scale == 0.8

    def test_render_scale_is_the_largest_scale_it_uses(self, definition):
        driver = driver_for(definition, quality={'adapt': 'resolution', 'temporalAA': 'taau', 'renderScale': 0.8})
        assert driver.dynamic.scale == 0.8
        assert driver.dynamic.steps == (0.25, 0.35, 0.5, 0.588, 0.667, 0.8)
        assert driver.plan.scale == 0.8

    def test_the_quality_ladder_moves_the_scale_where_the_pass_has_no_ladder_of_settings(self, definition):
        driver = TemporalDriver(make_resolve=Resolver)
        definition.quality.temporalAA, definition.quality.renderScale, definition.quality.adapt = 'taau', 0.8, 'ladder'
        driver.configure(definition, read_back=False)
        assert driver.dynamic is not None and driver.dynamic.scale == 0.8

    def test_a_frame_read_back_is_drawn_at_the_scale_named(self, definition):
        driver = TemporalDriver(make_resolve=Resolver)
        definition.quality.temporalAA, definition.quality.renderScale, definition.quality.adapt = 'taau', 0.8, 'ladder'
        driver.configure(definition, read_back=True)
        assert driver.dynamic is None

    def test_the_ladder_of_settings_alone_leaves_the_scale(self, definition):
        driver = TemporalDriver(make_resolve=Resolver)
        definition.quality.temporalAA, definition.quality.renderScale, definition.quality.adapt = 'taau', 0.8, 'settings'
        driver.configure(definition, read_back=False)
        assert driver.dynamic is None

    def test_the_target_the_application_named_is_the_time_aimed_at(self, definition):
        driver = TemporalDriver(make_resolve=Resolver)
        definition.quality.temporalAA, definition.quality.adapt, definition.quality.target = 'taau', 'ladder', 9.0
        driver.configure(definition, read_back=False)
        assert driver.dynamic.target == 9.0

    def test_a_render_scale_below_half_is_held(self, definition):
        driver = driver_for(definition, quality={'adapt': 'resolution', 'temporalAA': 'taau', 'renderScale': 0.25})
        assert driver.dynamic.steps == (0.25,)
        assert driver.plan.scale == 0.25

    def test_a_frame_far_over_the_target_goes_below_half_size(self, definition):
        driver = driver_for(definition, quality={'adapt': 'resolution', 'temporalAA': 'taau'})
        for _ in range(3):
            driver.observe_gpu(driver.target_milliseconds * 12.0, driver.dynamic.scale)
        assert driver.dynamic.scale == 0.25

    def test_a_reading_over_the_target_lowers_the_scale_the_next_frame_is_drawn_at(self, definition):
        driver = driver_for(definition, quality={'adapt': 'resolution', 'temporalAA': 'taau'})
        for _ in range(3):
            driver.observe_gpu(driver.target_milliseconds * 1.5, driver.plan.scale)
        assert driver.plan.scale == 1.0
        driver.configure(definition)
        assert driver.plan.scale < 1.0
        assert driver.scene_size([view()], SIZE)[0] < SIZE[0]

    def test_a_new_scale_drops_the_history(self, definition):
        driver = driver_for(definition, quality={'adapt': 'resolution', 'temporalAA': 'taau'})
        for _ in range(3):
            driver.begin_draw([view()], SIZE, 'scene')
            driver.resolve('s', 'd')
        for _ in range(3):
            driver.observe_gpu(driver.target_milliseconds * 1.5, driver.plan.scale)
        driver.configure(definition)
        driver.begin_draw([view()], SIZE, 'scene')
        assert driver._frame.reset_reason == 'settings change'  # noqa: SLF001 what the resolve is given

    def test_it_does_nothing_for_a_frame_that_is_not_upscaled(self, definition):
        driver = driver_for(definition, quality={'adapt': 'resolution', 'temporalAA': 'taa'})
        assert driver.dynamic is None
        assert driver.plan.effective_scale == 1.0

    def test_the_target_is_the_applications_to_set(self, definition):
        driver = driver_for(definition, quality={'adapt': 'resolution', 'temporalAA': 'taau'})
        driver.target_milliseconds = 8.0
        driver.configure(definition)
        assert driver.dynamic.target == 8.0

    def test_switching_it_off_puts_the_scale_back_to_the_definitions(self, definition):
        driver = driver_for(definition, quality={'adapt': 'resolution', 'temporalAA': 'taau', 'renderScale': 0.8})
        for _ in range(3):
            driver.observe_gpu(driver.target_milliseconds * 1.5, 0.8)
        driver.configure(definition)
        assert driver.plan.scale < 0.8
        definition.quality.adapt = 'off'
        driver.configure(definition)
        assert driver.plan.scale == 0.8
        assert driver.dynamic is None

    def test_a_reading_with_no_controller_is_ignored(self, definition):
        driver = driver_for(definition, quality={'temporalAA': 'taau'})
        driver.observe_gpu(100.0, 1.0)
        assert driver.plan.scale == 1.0


class TestSettling:
    def moved_view(self, shift):
        found = view()
        found.modelproj = found.modelproj.copy()
        found.modelproj[3, 0] += shift
        return found

    def test_a_still_camera_wants_frames_until_the_history_is_as_long_as_it_will_be(self, definition):
        driver = driver_for(definition, quality={'temporalAA': 'taa'})
        wanted = []
        for _ in range(driver.plan.accumulation + 2):
            driver.begin_draw([view()], SIZE, 'scene')
            driver.resolve('s', 'd')
            wanted.append(driver.frames_to_converge())
        assert wanted[0] == driver.plan.accumulation - 1
        assert wanted.index(0) == driver.plan.accumulation - 1
        assert wanted[-3:] == [0, 0, 0]
        assert wanted == sorted(wanted, reverse=True)

    def test_a_camera_that_moves_asks_again_though_its_history_is_kept(self, definition):
        driver = driver_for(definition, quality={'temporalAA': 'taa'})
        for _ in range(driver.plan.accumulation + 2):
            driver.begin_draw([view()], SIZE, 'scene')
            driver.resolve('s', 'd')
        assert driver.frames_to_converge() == 0
        driver.begin_draw([self.moved_view(0.01)], SIZE, 'scene')
        assert driver._frame.history_valid  # noqa: SLF001 what the resolve is given
        assert driver.frames_to_converge() == driver.plan.accumulation - 1

    def test_an_upscaling_camera_that_stops_wants_the_frames_of_the_jitter_cycle(self, definition):
        driver = driver_for(definition, quality={'temporalAA': 'taau', 'renderScale': 0.5})
        driver.begin_draw([view()], SIZE, 'scene')
        assert driver.frames_to_converge() == 31

    def test_a_driver_that_is_off_wants_none(self, definition):
        driver = driver_for(definition)
        driver.begin_draw([view()], SIZE, 'scene')
        assert driver.frames_to_converge() == 0

    def test_a_window_that_is_not_resolved_wants_none(self, definition):
        driver = driver_for(definition, quality={'temporalAA': 'taa'})
        driver.begin_draw([view(), view()], SIZE, 'scene')
        assert driver.frames_to_converge() == 0


def test_the_dither_phase_moves_by_the_golden_ratio_each_jittered_frame_and_is_zero_otherwise(definition):
    driver = driver_for(definition, quality={'temporalAA': 'taa'})
    assert driver.dither_shift == 0.0
    shifts = []
    scene = object()
    for _ in range(4):
        driver.begin_draw([view()], SIZE, scene)
        shifts.append(driver.dither_shift)
        driver.end_draw()
        assert driver.dither_shift == 0.0
        driver.resolve('scene', 'depth')
    assert shifts[0] == 0.0
    assert shifts[1] == pytest.approx(0.6180339887)
    assert len(set(round(each, 6) for each in shifts)) == 4
