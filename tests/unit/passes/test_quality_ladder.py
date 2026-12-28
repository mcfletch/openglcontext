"""The quality ladder that follows the GPU's frame time, on synthetic readings (no GPU)."""
from operator import attrgetter
import logging
import random
from types import SimpleNamespace

import pytest

from OpenGLContext import renderoptions
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.passes.dynamicresolution import DynamicResolution
from OpenGLContext.passes.qualityladder import LEVEL_DETAIL, MERGE_DISTANCE, RUNGS, SETTINGS, QualityGovernor, QualityLadder, rungs_for
from OpenGLContext.passes.device.qualitypacer import VARIABLES, QualityPacer
from OpenGLContext.ui import settings as settings_screen
from OpenGLContext.ui.metrics import FontMetrics
from OpenGLContext.rendersettings import merged

TARGET = 15.0
SHARES = {'lights.sampleShare': 2, 'reflections.rayShare': 2, 'occlusion.rayShare': 2, 'fog.haloLights': 4,
          'lights.sampleNearest': True}
#: What the traced frames' rungs change; the last rung is a frame's without traced shadows.
EVERYTHING = frozenset(SHARES) | {'quality.shadingRate'}


def run(ladder, cost, readings):
    """Feed ``readings`` readings of ``cost[rung name]`` milliseconds; the rung held after each."""
    held = []
    for _ in range(readings):
        name = ladder.rung.name
        ladder.observe(cost[name], name)
        held.append(ladder.rung.name)
    return held


def switches(held):
    """How many times the rung changed over ``held``."""
    return sum(1 for before, after in zip(held, held[1:]) if before != after)


class TestTheRungs:
    def test_full_quality_changes_no_setting(self):
        assert RUNGS[0].name == 'full'
        assert not RUNGS[0].settings

    def test_the_second_rung_shares_light_choices_reflection_and_occlusion_rays_and_fog_halos_and_takes_the_nearest_block(self):
        ladder = QualityLadder(TARGET)
        ladder.reset('shared')
        assert ladder.settings == SHARES

    def test_the_third_rung_adds_two_by_one_shading_to_the_second(self):
        ladder = QualityLadder(TARGET)
        ladder.reset('coarse')
        assert ladder.settings == {**SHARES, 'quality.shadingRate': '2x1'}

    def test_the_last_rung_merges_distant_lights_besides(self):
        ladder = QualityLadder(TARGET)
        ladder.reset('distant')
        assert RUNGS[-1].name == 'distant'
        assert ladder.settings == {**SHARES, 'quality.shadingRate': '2x1', 'lights.mergeDistance': MERGE_DISTANCE,
                                   'quality.levelDetail': LEVEL_DETAIL}

    def test_a_device_with_no_shading_rate_has_no_third_rung(self):
        assert [rung.name for rung in rungs_for(frozenset(SHARES))] == ['full', 'shared']

    def test_a_setting_that_is_not_allowed_is_in_no_rung(self):
        ladder = QualityLadder(TARGET, rungs_for(EVERYTHING - {'fog.haloLights'}))
        ladder.reset('coarse')
        assert 'fog.haloLights' not in ladder.settings
        assert ladder.settings['lights.sampleShare'] == 2

    def test_a_rung_whose_own_settings_are_all_the_applications_is_left_out(self):
        assert [rung.name for rung in rungs_for(frozenset({'quality.shadingRate'}))] == ['full', 'coarse']

    def test_with_nothing_allowed_there_is_only_full_quality(self):
        ladder = QualityLadder(TARGET, rungs_for(frozenset()))
        assert set(run(ladder, {'full': 40.0}, 200)) == {'full'}


class TestStepsDown:
    def test_it_starts_at_full_quality(self):
        assert QualityLadder(TARGET).rung.name == 'full'

    def test_a_run_of_frames_over_the_target_takes_a_step(self):
        ladder = QualityLadder(TARGET, drop_after=4)
        held = run(ladder, {'full': 17.0}, 3)
        assert held[-1] == 'full'
        assert run(ladder, {'full': 17.0}, 1) == ['shared']

    def test_a_slow_frame_now_and_then_changes_nothing(self):
        ladder = QualityLadder(TARGET, drop_after=4)
        for reading in [12.0, 40.0, 40.0, 40.0, 12.0] * 20:
            ladder.observe(reading, ladder.rung.name)
        assert ladder.rung.name == 'full'

    def test_it_goes_on_down_while_the_frame_is_over(self):
        ladder = QualityLadder(TARGET)
        run(ladder, {'full': 19.0, 'shared': 16.0, 'coarse': 14.0, 'distant': 12.0}, 100)
        assert ladder.rung.name == 'coarse'

    def test_a_frame_far_over_the_target_goes_to_the_bottom_at_once(self):
        ladder = QualityLadder(TARGET, drop_after=2)
        run(ladder, {'full': 40.0}, 2)
        assert ladder.rung.name == 'distant'

    def test_a_reading_of_another_rung_is_left_out(self):
        ladder = QualityLadder(TARGET, drop_after=1)
        ladder.observe(17.0, 'full')
        assert ladder.rung.name == 'shared'
        ladder.observe(17.0, 'full')
        assert ladder.rung.name == 'shared'


class TestStepsUp:
    def test_it_is_slower_to_step_up_than_down(self):
        ladder = QualityLadder(TARGET)
        down = next(count for count in range(1, 1000) if run(ladder, {'full': 17.0}, 1) != ['full'])
        up = next(count for count in range(1, 10000) if run(ladder, {'shared': 6.0}, 1) != ['shared'])
        assert up >= 10 * down

    def test_it_climbs_back_to_full_when_the_load_goes(self):
        ladder = QualityLadder(TARGET)
        run(ladder, {'full': 25.0, 'shared': 20.0, 'coarse': 17.0, 'distant': 15.5}, 100)
        run(ladder, {'full': 8.0, 'shared': 7.0, 'coarse': 6.0, 'distant': 5.0}, 600)
        assert ladder.rung.name == 'full'

    def test_it_does_not_climb_to_a_rung_predicted_to_miss(self):
        ladder = QualityLadder(TARGET)
        assert run(ladder, {'full': 17.0}, 6)[-1] == 'shared'
        assert set(run(ladder, {'shared': 13.5}, 1000)) == {'shared'}


class TestNoOscillation:
    @pytest.mark.parametrize('full', [15.2, 16.0, 17.0, 18.0])
    def test_a_scene_at_the_boundary_settles_and_stays(self, full):
        ladder = QualityLadder(TARGET)
        cost = {'full': full, 'shared': full * 0.82, 'coarse': full * 0.74, 'distant': full * 0.65}
        held = run(ladder, cost, 3000)
        assert switches(held[-2000:]) == 0
        assert cost[held[-1]] <= TARGET

    def test_noise_about_the_target_does_not_flap(self):
        generator = random.Random(7)
        ladder = QualityLadder(TARGET)
        held = []
        for _ in range(5000):
            name = ladder.rung.name
            middle = {'full': 15.3, 'shared': 12.6, 'coarse': 11.4, 'distant': 10.0}[name]
            ladder.observe(middle + generator.uniform(-0.8, 0.8), name)
            held.append(ladder.rung.name)
        assert switches(held) <= 2

    def test_a_rung_that_saves_more_than_predicted_is_tried_less_and_less_often(self):
        """The prediction says full quality will fit and it does not: each failed climb waits longer for the next."""
        ladder = QualityLadder(TARGET)
        held = run(ladder, {'full': 16.5, 'shared': 8.0, 'coarse': 7.0, 'distant': 6.0}, 20000)
        changes = [index for index in range(1, len(held)) if held[index - 1] == 'shared' and held[index] == 'full']
        gaps = [after - before for before, after in zip(changes, changes[1:])]
        assert gaps[1] >= 1.8 * gaps[0]
        assert len(changes) <= 12
        assert held.count('full') < len(held) // 50

    def test_a_climb_that_holds_ends_the_waiting(self):
        ladder = QualityLadder(TARGET, drop_after=2, raise_after=10)
        run(ladder, {'full': 16.5, 'shared': 8.0}, 500)
        run(ladder, {'full': 8.0, 'shared': 7.0, 'coarse': 6.0, 'distant': 5.0}, 2000)
        assert ladder.rung.name == 'full'
        run(ladder, {'full': 17.0}, 2)
        assert ladder.rung.name == 'shared'
        held = run(ladder, {'shared': 6.0}, 10)
        assert held[-1] == 'full'


class TestOnlyTheGPUCounts:
    def test_a_frame_the_cpu_makes_slow_keeps_full_quality(self):
        governor = QualityGovernor(QualityLadder(TARGET))
        for _ in range(200):
            governor.observe(18.0, 30.0, governor.ladder.rung.name, 1.0)
        assert governor.ladder.rung.name == 'full'

    def test_a_frame_the_gpu_makes_slow_steps_down(self):
        governor = QualityGovernor(QualityLadder(TARGET))
        for _ in range(20):
            governor.observe(18.0, 8.0, governor.ladder.rung.name, 1.0)
        assert governor.ladder.rung.name != 'full'

    def test_a_gpu_under_the_target_is_not_over_whatever_the_cpu_takes(self):
        governor = QualityGovernor(QualityLadder(TARGET))
        for _ in range(200):
            governor.observe(9.0, 40.0, governor.ladder.rung.name, 1.0)
        assert governor.ladder.rung.name == 'full'

    def test_with_no_measurement_of_the_cpu_the_gpu_decides(self):
        governor = QualityGovernor(QualityLadder(TARGET))
        for _ in range(20):
            governor.observe(18.0, None, governor.ladder.rung.name, 1.0)
        assert governor.ladder.rung.name != 'full'


class TestWithDynamicResolution:
    """One reading moves one of them: quality gives way first, and resolution comes back first."""

    def run(self, governor, resolution, cost, readings):
        held = []
        for _ in range(readings):
            rung, scale = governor.ladder.rung.name, resolution.scale
            governor.observe(cost(rung, scale), 4.0, rung, scale, resolution)
            held.append((governor.ladder.rung.name, resolution.scale))
        return held

    @staticmethod
    def cost(variable):
        factor = {'full': 1.0, 'shared': 0.82, 'coarse': 0.74, 'distant': 0.65}
        return lambda rung, scale: 2.0 + variable * scale * scale * factor[rung]

    def test_quality_gives_way_before_resolution(self):
        governor, resolution = QualityGovernor(QualityLadder(TARGET)), DynamicResolution(TARGET)
        held = self.run(governor, resolution, self.cost(30.0), 400)
        first_smaller = next(index for index, (_rung, scale) in enumerate(held) if scale < 1.0)
        assert held[first_smaller][0] == 'distant'
        assert held[-1][0] == 'distant'
        assert self.cost(30.0)(*held[-1]) <= TARGET

    def test_resolution_comes_back_before_quality(self):
        governor, resolution = QualityGovernor(QualityLadder(TARGET)), DynamicResolution(TARGET)
        self.run(governor, resolution, self.cost(30.0), 400)
        held = self.run(governor, resolution, self.cost(6.0), 2000)
        first_better = next(index for index, (rung, _scale) in enumerate(held) if rung != 'distant')
        assert held[first_better - 1][1] == 1.0
        assert held[-1] == ('full', 1.0)

    def test_a_load_quality_can_take_leaves_resolution_alone(self):
        governor, resolution = QualityGovernor(QualityLadder(TARGET)), DynamicResolution(TARGET)
        held = self.run(governor, resolution, self.cost(15.0), 1000)
        assert {scale for _rung, scale in held} == {1.0}
        assert held[-1][0] == 'shared'

    def test_it_settles_at_the_boundary(self):
        governor, resolution = QualityGovernor(QualityLadder(TARGET)), DynamicResolution(TARGET)
        held = self.run(governor, resolution, self.cost(30.0), 4000)
        assert len(set(held[-2000:])) == 1

    def test_a_reading_of_another_scale_is_left_out(self):
        governor, resolution = QualityGovernor(QualityLadder(TARGET, drop_after=1)), DynamicResolution(TARGET)
        governor.observe(30.0, 4.0, 'full', 0.5, resolution)
        assert governor.ladder.rung.name == 'full'


class TestWhatThePacerSays:
    """The pacer logs each move of the ladder and the render scale, and says once when it can go no lower."""

    @staticmethod
    def pacer(caplog, coarse=True):
        """A pacer on a device that can shade coarsely unless ``coarse`` is false, a temporal driver with dynamic resolution, and a timer fed by ``give``."""
        timer = SimpleNamespace(poll=lambda: None, reading=0, milliseconds=None, idle=True, tag=None)
        device = SimpleNamespace(coarse_shading=coarse, create_timer=lambda: timer)
        driver = SimpleNamespace(governed=False, target_milliseconds=TARGET, dynamic=DynamicResolution(TARGET))
        pacer = QualityPacer()
        context = SimpleNamespace(contextDefinition=ContextDefinition(quality={'adapt': 'ladder'}))

        def give(gpu, cpu=4.0, frames=1, loading=False):
            for _ in range(frames):
                timer.reading += 1
                timer.milliseconds = gpu
                timer.tag = (cpu, pacer.rung, driver.dynamic.scale)
                pacer.begin(context, device, driver, loading=loading)

        caplog.set_level(logging.INFO, logger='OpenGLContext.passes.device.qualitypacer')
        pacer.begin(context, device, driver)
        return pacer, driver, give

    @staticmethod
    def said(caplog, text):
        return [each.getMessage() for each in caplog.records if text in each.getMessage()]

    def test_no_rung_sets_a_shading_rate_the_device_lacks(self, caplog, unpinned):
        pacer, _driver, _give = self.pacer(caplog, coarse=False)
        assert [rung.name for rung in pacer.governor.ladder.rungs] == ['full', 'shared', 'distant']

    def test_each_change_of_render_scale_is_logged_with_the_time_that_moved_it(self, caplog, unpinned):
        pacer, driver, give = self.pacer(caplog)
        give(98.2, frames=20)
        assert driver.dynamic.scale == 0.5
        found = self.said(caplog, 'quality ladder: render scale')
        assert len(found) == 1, found
        assert found[0] == 'quality ladder: render scale 1.00 to 0.50 (the GPU took 98.2 ms, the target is 15.0 ms)'

    def test_a_climb_of_the_render_scale_is_logged(self, caplog, unpinned):
        pacer, driver, give = self.pacer(caplog)
        give(98.2, frames=20)
        give(2.0, frames=200)
        assert [each.split(' (')[0] for each in self.said(caplog, 'quality ladder: render scale')][1:2] == ['quality ladder: render scale 0.50 to 0.59']

    def test_the_lowest_settings_over_the_target_are_said_once_with_both_times(self, caplog, unpinned):
        pacer, driver, give = self.pacer(caplog)
        give(98.2, frames=20)
        give(40.0, cpu=12.0, frames=30)
        found = self.said(caplog, 'lowest')
        assert found == ['quality ladder: at its lowest settings and render scale 0.50 the GPU takes 98.2 ms, over the target of 15.0 ms (the CPU took 4.0 ms)']

    def test_the_lowest_settings_are_said_again_after_a_time_under_the_target(self, caplog, unpinned):
        pacer, driver, give = self.pacer(caplog)
        give(98.2, frames=20)
        give(40.0, frames=10)
        give(14.0, frames=3)
        give(40.0, frames=10)
        assert len(self.said(caplog, 'lowest')) == 2

    def test_a_frame_the_cpu_holds_up_is_said_once(self, caplog, unpinned):
        pacer, driver, give = self.pacer(caplog)
        give(98.2, frames=20)
        give(30.0, cpu=50.0, frames=30)
        found = self.said(caplog, 'the CPU')
        assert any('holds' in each and '50.0 ms' in each for each in found), found
        assert len([each for each in found if 'holds' in each]) == 1

    def test_readings_taken_while_shapes_are_being_made_are_said_once_and_move_nothing(self, caplog, unpinned):
        pacer, driver, give = self.pacer(caplog)
        give(98.2, frames=40, loading=True)
        assert driver.dynamic.scale == 1.0 and pacer.rung == 'full'
        assert len(self.said(caplog, 'still making shapes')) == 1

    def test_nothing_is_said_while_the_frame_is_under_the_target(self, caplog, unpinned):
        pacer, driver, give = self.pacer(caplog)
        give(9.0, frames=50)
        assert not [each for each in caplog.records if each.name.endswith('qualitypacer') and each.levelno >= logging.INFO]


class TestWhereTheFrameStaysOverTheTarget:
    """A frame of a scene whose cost is mostly per pixel, on a device with no ray queries: the rungs save little and the scale saves the rest."""

    def run(self, governor, resolution, cost, readings, cpu=4.0):
        held = []
        for _ in range(readings):
            rung, scale = governor.ladder.rung.name, resolution.scale
            governor.observe(cost(rung, scale), cpu, rung, scale, resolution)
            held.append((governor.ladder.rung.name, resolution.scale))
        return held

    @staticmethod
    def hero(rung, scale):
        """98 ms at full quality and full scale, 12 ms of it not following the scale."""
        return 12.0 + 86.0 * scale * scale * {'full': 1.0, 'shared': 0.95, 'coarse': 0.9, 'distant': 0.85}[rung]

    def test_a_frame_far_over_the_target_reaches_the_lowest_scale_in_nine_readings(self):
        governor, resolution = QualityGovernor(QualityLadder(TARGET)), DynamicResolution(TARGET)
        held = self.run(governor, resolution, self.hero, 40)
        assert held[8] == ('distant', 0.5)
        assert held[7] != ('distant', 0.5)
        assert set(held[8:]) == {('distant', 0.5)}

    def test_a_frame_the_cpu_makes_in_fifty_milliseconds_stays_at_the_lowest_scale_and_takes_fifty(self):
        governor, resolution = QualityGovernor(QualityLadder(TARGET)), DynamicResolution(TARGET)
        held = self.run(governor, resolution, self.hero, 60, cpu=50.0)
        assert held[-1] == ('distant', 0.5)
        assert self.hero(*held[-1]) < 50.0

    def test_a_frame_time_that_falls_raises_the_scale_one_step_at_a_time_and_holds_it(self):
        """The depth prepass makes the lit pass cheaper: the scale comes back as far as the new cost allows and then stays."""
        governor, resolution = QualityGovernor(QualityLadder(TARGET)), DynamicResolution(TARGET)
        self.run(governor, resolution, self.hero, 40)
        assert resolution.scale == 0.5

        def cheaper(rung, scale):
            return 3.0 + 24.0 * scale * scale * {'full': 1.0, 'shared': 0.95, 'coarse': 0.9, 'distant': 0.85}[rung]

        held = self.run(governor, resolution, cheaper, 600)
        scales = [scale for _rung, scale in held]
        assert scales[-1] > 0.5
        assert cheaper(*held[-1]) <= TARGET
        moves = [index for index in range(1, len(scales)) if scales[index] != scales[index - 1]]
        assert all(scales[index] > scales[index - 1] for index in moves)
        assert all(later - earlier >= 30 for earlier, later in zip(moves, moves[1:]))
        assert set(scales[moves[-1]:]) == {scales[-1]}


@pytest.fixture
def unpinned(monkeypatch):
    """No variable of the shell names a setting the ladder changes."""
    for name in VARIABLES.values():
        monkeypatch.delenv(name, raising=False)
    renderoptions.reset_env_cache()


def moved(definition):
    """The settings the ladder changes on its last rung, drawing for ``definition`` on a device that can shade coarsely."""
    timer = SimpleNamespace(poll=lambda: None, reading=0, milliseconds=None, idle=True)
    device = SimpleNamespace(coarse_shading=True, create_timer=lambda: timer)
    pacer = QualityPacer()
    pacer.begin(SimpleNamespace(contextDefinition=definition), device, None)
    ladder = pacer.governor.ladder
    ladder.reset(ladder.rungs[-1].name)
    return set(pacer.settings)


def default_of(name):
    return attrgetter(name)(ContextDefinition())


def opened_settings(definition):
    """The settings screen of a context with ``definition``, laid out."""
    context = SimpleNamespace(contextDefinition=definition, triggerRedraw=lambda force=0: None,
                              overlays=SimpleNamespace(invalidate=lambda: None))
    panel = settings_screen.settings_panel(context)
    panel.layout((1024, 768), FontMetrics(8, 16, 2))
    return panel


@pytest.mark.usefixtures('unpinned')
class TestWhichSettingsAreTheLaddersToChange:
    def test_every_setting_of_a_definition_that_names_none(self):
        assert moved(ContextDefinition(quality={'adapt': 'ladder'})) == SETTINGS

    @pytest.mark.parametrize('name', sorted(SETTINGS))
    def test_one_that_has_only_been_read(self, name):
        definition = ContextDefinition(quality={'adapt': 'ladder'})
        assert attrgetter(name)(definition) == default_of(name)
        assert name in moved(definition)

    def test_all_of_them_with_the_settings_screen_open(self):
        definition = ContextDefinition(quality={'adapt': 'ladder'})
        opened_settings(definition)
        assert moved(definition) == SETTINGS

    def test_all_of_them_after_the_screen_applies_a_change_to_something_else(self):
        definition = ContextDefinition(quality={'adapt': 'ladder'})
        panel = opened_settings(definition)
        panel.find('bloom').activate()
        panel.find('apply').activate()
        assert moved(definition) == SETTINGS

    @pytest.mark.parametrize('name', sorted(SETTINGS))
    def test_not_one_assigned_its_default(self, name):
        definition = ContextDefinition(quality={'adapt': 'ladder'})
        group, leaf = name.split('.')
        setattr(getattr(definition, group), leaf, default_of(name))
        assert moved(definition) == SETTINGS - {name}

    @pytest.mark.parametrize('name', sorted(SETTINGS))
    def test_not_one_the_constructor_is_given(self, name):
        group, leaf = name.split('.')
        assert moved(ContextDefinition(**merged({'quality': {'adapt': 'ladder'}}, {group: {leaf: default_of(name)}}))) == SETTINGS - {name}

    @pytest.mark.parametrize('name', sorted(SETTINGS))
    def test_not_one_the_shell_names_even_after_a_read(self, name, monkeypatch):
        monkeypatch.setenv(VARIABLES[name], str(default_of(name)))
        renderoptions.reset_env_cache()
        definition = ContextDefinition(quality={'adapt': 'ladder'})
        attrgetter(name)(definition)
        assert moved(definition) == SETTINGS - {name}

    def test_one_whose_value_is_deleted_again(self):
        definition = ContextDefinition(quality={'adapt': 'ladder'}, lights={'sampleShare': 1})
        del definition.lights.sampleShare
        assert moved(definition) == SETTINGS

    def test_a_copy_of_the_definition_names_what_the_original_does(self):
        definition = ContextDefinition(quality={'adapt': 'ladder'}, lights={'sampleShare': 1})
        assert definition.quality.shadingRate == '1x1'
        assert moved(definition.copy()) == SETTINGS - {'lights.sampleShare'}
