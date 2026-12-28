"""The plan of a frame: its stages for the options asked and what the pass can do."""
import itertools

import pytest

from OpenGLContext import contextdefinition
from OpenGLContext.passes.frameplan import (
    DIRECT, FrameConditions, FrameOptions, FramePlanner, make_plan, plan_of, read_options,
)

WINDOW = (640, 480)


def conditions(**named):
    return FrameConditions(window=WINDOW, id_buffer=True)._replace(**named)


class TestStages:
    def test_with_nothing_on_the_frame_is_drawn_to_the_window_and_picks_from_the_id_buffer(self):
        plan = make_plan(FrameOptions(), conditions())
        assert not (plan.hdr or plan.gbuffer or plan.resolved or plan.glow)
        assert plan.picking == 'async'

    def test_bloom_draws_into_the_target_and_leaves_the_id_buffer(self):
        plan = make_plan(FrameOptions(bloom=True), conditions(glow=True))
        assert plan.hdr and plan.glow and not plan.gbuffer
        assert plan.picking == 'async'

    def test_screen_space_lighting_writes_the_gbuffer_and_picks_by_region(self):
        plan = make_plan(FrameOptions(reflections=True), conditions(screen_space=True))
        assert plan.hdr and plan.gbuffer and plan.screen_space
        assert plan.picking == 'region'

    def test_a_resolved_frame_picks_by_region(self):
        plan = make_plan(FrameOptions(), conditions(temporal=True, one_view=True, scene_size=(320, 240)))
        assert plan.resolved and not plan.gbuffer
        assert plan.scene_size == (320, 240)
        assert plan.picking == 'region'

    def test_a_resolved_frame_writes_the_gbuffer_for_motion(self):
        plan = make_plan(FrameOptions(), conditions(temporal=True, one_view=True, motion=True))
        assert plan.gbuffer and not plan.screen_space

    def test_a_window_of_several_views_is_not_resolved(self):
        plan = make_plan(FrameOptions(), conditions(temporal=True, motion=True))
        assert plan.hdr and not (plan.resolved or plan.gbuffer)

    @pytest.mark.parametrize('named', [dict(window=(0, 0)), dict(failed=True)])
    def test_a_target_that_cannot_be_drawn_into_is_not_planned(self, named):
        plan = make_plan(FrameOptions(bloom=True), conditions(glow=True, screen_space=True, **named))
        assert not (plan.hdr or plan.gbuffer or plan.screen_space)

    @pytest.mark.parametrize('options,id_buffer,picking', [
        (FrameOptions(pick_async=False), True, 'sync'),
        (FrameOptions(debug_selection=True), True, 'region'),
        (FrameOptions(), False, 'region'),
    ])
    def test_the_pick_route(self, options, id_buffer, picking):
        assert make_plan(options, conditions(id_buffer=id_buffer)).picking == picking


class TestChangedPlans:
    PLAN = make_plan(FrameOptions(bloom=True), conditions(
        glow=True, screen_space=True, temporal=True, one_view=True, scene_size=(320, 240)))

    def test_a_target_that_did_not_start_leaves_a_direct_frame(self):
        plan = self.PLAN.direct(True)
        assert not (plan.hdr or plan.gbuffer or plan.resolved)
        assert plan.picking == 'async'
        assert plan.options == self.PLAN.options

    def test_after_the_composite_only_the_target_is_gone(self):
        assert self.PLAN.composited() == self.PLAN._replace(hdr=False)

    def test_an_abandoned_target_takes_its_gbuffer_with_it(self):
        plan = self.PLAN.abandoned()
        assert not (plan.hdr or plan.gbuffer or plan.resolved)
        assert plan.scene_size is None

    def test_a_mode_with_no_plan_draws_direct(self):
        assert plan_of(object()) is DIRECT


class TestPlanner:
    def test_the_plan_is_kept_while_its_inputs_are_and_made_again_when_one_changes(self):
        planner = FramePlanner()
        first = planner.plan(FrameOptions(), conditions())
        assert planner.plan(FrameOptions(), conditions()) is first
        assert planner.plan(FrameOptions(bloom=True), conditions(glow=True)) is not first
        second = planner.plan(FrameOptions(bloom=True), conditions(glow=True))
        assert planner.plan(FrameOptions(bloom=True), conditions(glow=True, window=(8, 8))) is not second


#: A value of each field of the definition the options read, other than its default.
CHANGES = {
    'temporal_aa': ('quality.temporalAA', 'taa'),
    'ambient_occlusion': ('occlusion.method', 'screen'),
    'reflections': ('reflections.method', 'screen'),
    'bounce': ('gi.method', 'screen'),
    'ssr_max_roughness': ('reflections.maxRoughness', 0.125),
    'occlusion_radius': ('occlusion.radius', 3.5),
    'ibl_intensity': ('iblIntensity', 0.25),
    'studio_fill': ('iblStudioFill', 0.75),
    'debug_view': ('drawing.debugView', 'normal'),
    'debug_selection': ('debugSelection', True),
    'pick_async': ('pickAsync', False),
}


class TestReadingTheDefinition:
    @pytest.mark.parametrize('option', sorted(CHANGES))
    def test_each_field_reaches_its_option(self, option):
        field, value = CHANGES[option]
        definition = contextdefinition.ContextDefinition()
        before = getattr(read_options(definition, False), option)
        group, _, leaf = field.rpartition('.')
        setattr(getattr(definition, group) if group else definition, leaf, value)
        after = getattr(read_options(definition, False), option)
        expected = {'ambient_occlusion': 'gtao', 'reflections': True, 'bounce': True}.get(option, value)
        assert after == expected and after != before

    def test_debug_selection_needs_picking(self):
        definition = contextdefinition.ContextDefinition(debugSelection=True, pickEnabled=False)
        assert not read_options(definition, False).debug_selection

    def test_every_option_is_covered(self):
        assert set(CHANGES) | {'bloom'} == set(FrameOptions._fields)
