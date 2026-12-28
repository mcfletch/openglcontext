"""Static shapes the frames before showed nothing of are left undrawn, and come back when they are seen"""
import numpy as np
import pytest

from OpenGLContext.passes import renderpass
from OpenGLContext.passes.temporalvisibility import (
    QueryRing, ShapeVisibility, VisibilityPolicy, VisibilityTracker, camera_moved, near_spheres,
)
from OpenGLContext.render import targets
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.layers import check_failing_layer
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_depth_prepass import _quad
from OpenGLContext.rendersettings import merged

ENVIRONMENT = {'OPENGLCONTEXT_RENDERER': 'pbr', 'OPENGLCONTEXT_DEPTH_PREPASS': '0',
               'OPENGLCONTEXT_INSTANCING': '0', 'OPENGLCONTEXT_SHADOW_CASCADES': '2'}


# --- the rule ------------------------------------------------------------------

def _state(hidden=False, known=True, eligible=True, phase=0):
    state = ShapeVisibility(eligible, phase)
    state.hidden, state.known = hidden, known
    return state


def test_a_shape_that_cannot_be_left_out_is_drawn_and_never_queried():
    assert VisibilityPolicy().decide(_state(eligible=False), 7, False) == (True, False)


def test_a_shape_with_no_answer_yet_is_drawn_inside_a_query():
    assert VisibilityPolicy().decide(_state(known=False), 7, False) == (True, True)


def test_a_hidden_shape_is_left_out_except_in_the_frame_it_is_due():
    policy = VisibilityPolicy(period=6)
    state = _state(hidden=True, phase=2)
    answers = [policy.decide(state, frame, False) for frame in range(12)]
    assert [frame for frame, (draw, _test) in enumerate(answers) if draw] == [4, 10]
    assert all(test for draw, test in answers if draw)


def test_hidden_shapes_of_different_phases_are_drawn_in_different_frames():
    policy = VisibilityPolicy(period=4)
    states = [_state(hidden=True, phase=phase) for phase in range(4)]
    drawn_per_frame = [sum(policy.decide(state, frame, False)[0] for state in states) for frame in range(8)]
    assert drawn_per_frame == [1] * 8


def test_a_hidden_shape_is_drawn_and_queried_where_it_must_always_be_drawn():
    assert VisibilityPolicy().decide(_state(hidden=True), 1, True) == (True, True)


def test_a_seen_shape_is_drawn_in_every_frame_and_queried_in_the_frames_it_is_due():
    policy = VisibilityPolicy(retest=3)
    state = _state(phase=1)
    answers = [policy.decide(state, frame, False) for frame in range(6)]
    assert all(draw for draw, _test in answers)
    assert [frame for frame, (_draw, test) in enumerate(answers) if test] == [2, 5]


def test_a_camera_that_has_not_been_seen_before_has_moved_without_limit():
    assert camera_moved(None, np.zeros(3), np.array([0.0, 0.0, -1.0])) == (float('inf'), float('inf'))


def test_the_camera_move_is_a_distance_and_an_angle():
    before = (np.zeros(3), np.array([0.0, 0.0, -1.0]))
    moved, turned = camera_moved(before, np.array([0.0, 3.0, 4.0]), np.array([1.0, 0.0, 0.0]))
    assert moved == pytest.approx(5.0)
    assert turned == pytest.approx(np.pi / 2)


def test_the_camera_is_near_a_box_within_the_margin_of_its_bounding_sphere():
    corners = np.array([[(x, y, z) for x in (0, 2) for y in (0, 2) for z in (0, 2)]], 'd')
    radius = np.sqrt(3.0)
    assert near_spheres(corners, np.array([1.0 + radius + 4.0, 1.0, 1.0]), 5.0)[0]
    assert not near_spheres(corners, np.array([1.0 + radius + 6.0, 1.0, 1.0]), 5.0)[0]


# --- the tracker ---------------------------------------------------------------

EYE, AHEAD = np.zeros(3), np.array([0.0, 0.0, -1.0])


def test_the_first_frame_draws_every_shape_and_a_still_camera_stops_doing_so_after_the_hold():
    tracker, policy = VisibilityTracker(), VisibilityPolicy(hold=3)
    held = [tracker.begin_frame(policy, EYE, AHEAD) for _ in range(6)]
    assert held == [True, True, True, False, False, False]


def test_a_camera_that_moves_faster_than_the_policy_holds_every_shape_again():
    tracker, policy = VisibilityTracker(), VisibilityPolicy(hold=2, move=0.25)
    for _ in range(5):
        tracker.begin_frame(policy, EYE, AHEAD)
    assert not tracker.begin_frame(policy, EYE, AHEAD)
    assert tracker.begin_frame(policy, EYE + [1.0, 0, 0], AHEAD)
    assert tracker.begin_frame(policy, EYE + [1.0, 0, 0], AHEAD)
    assert not tracker.begin_frame(policy, EYE + [1.0, 0, 0], AHEAD)


def test_a_turn_faster_than_the_policy_holds_every_shape():
    tracker, policy = VisibilityTracker(), VisibilityPolicy(hold=2, turn=0.01)
    for _ in range(5):
        tracker.begin_frame(policy, EYE, AHEAD)
    assert tracker.begin_frame(policy, EYE, np.array([0.1, 0.0, -1.0]) / np.linalg.norm([0.1, 0.0, -1.0]))


def test_each_new_shape_has_a_phase_of_its_own():
    tracker = VisibilityTracker()
    assert [tracker.new_state(True).phase for _ in range(4)] == [0, 1, 2, 3]


def test_the_plan_marks_the_hidden_shapes_it_leaves_out_and_the_shapes_it_queries():
    tracker, policy = VisibilityTracker(), VisibilityPolicy(period=4)
    states = [tracker.new_state(True) for _ in range(4)]
    for state in states:
        state.hidden = state.known = True
    states[1].hidden = False
    tracker.begin_frame(policy, EYE, AHEAD)
    for _ in range(policy.hold + 1):
        tracker.begin_frame(policy, EYE, AHEAD)
    left, tested = tracker.plan(policy, states, False, None)
    marked = [state.left_out == tracker.frame for state in states]
    queried = [state.testing == tracker.frame for state in states]
    assert (left, sum(marked)) == (sum(marked), sum(marked))
    assert not marked[1] and left >= 2
    assert tested == sum(queried)


def test_the_plan_draws_a_hidden_shape_the_camera_is_near():
    tracker, policy = VisibilityTracker(), VisibilityPolicy(period=1000)
    states = [tracker.new_state(True) for _ in range(2)]
    for state in states:
        state.hidden = state.known = True
    tracker.frame = 1
    left, _tested = tracker.plan(policy, states, False, np.array([True, False]))
    assert left == 1 and states[1].left_out == 1 and states[0].left_out != 1


# --- the queries ---------------------------------------------------------------

class _Query:
    """A query that is ready once it has an answer"""

    def __init__(self):
        self.answer = None
        self.state = 'new'

    def begin(self):
        assert self.state != 'active', 'one query is active at a time'
        self.state = 'active'

    def end(self):
        assert self.state == 'active'
        self.state = 'issued'

    def ready(self):
        return self.answer is not None

    def passed(self):
        assert self.ready(), 'an answer is read only when it is ready'
        return self.answer


@pytest.fixture
def fake_queries(monkeypatch):
    made = []

    def create(count):
        queries = [_Query() for _ in range(count)]
        made.extend(queries)
        return queries

    deleted = []
    monkeypatch.setattr(targets, 'create_occlusion_queries', create)
    monkeypatch.setattr(targets, 'delete_occlusion_queries', deleted.extend)
    return made, deleted


def test_answers_are_passed_on_oldest_first_and_reading_stops_at_the_first_not_ready(fake_queries):
    made, _deleted = fake_queries
    ring, got = QueryRing(), []
    for owner in 'abc':
        assert ring.begin(owner)
        ring.end()
    made[0].answer = True
    made[2].answer = False
    assert ring.poll(lambda owner, passed: got.append((owner, passed))) == 1
    assert got == [('a', True)]
    made[1].answer = False
    assert ring.poll(lambda owner, passed: got.append((owner, passed))) == 2
    assert got == [('a', True), ('b', False), ('c', False)]


def test_a_read_query_is_used_again_and_a_discarded_one_is_not_read(fake_queries):
    made, _deleted = fake_queries
    ring = QueryRing()
    ring.begin('a')
    ring.end(keep=False)
    assert not ring.pending
    ring.begin('b')
    ring.end()
    assert len(made) == 1
    made[0].answer = True
    ring.poll(lambda owner, passed: None)
    ring.begin('c')
    ring.end()
    assert len(made) == 1


def test_the_ring_keeps_the_newest_answers_where_the_gpu_falls_behind(fake_queries):
    ring = QueryRing()
    ring.LIMIT = 3
    for owner in range(5):
        ring.begin(owner)
        ring.end()
    assert [owner for _query, owner in ring.pending] == [2, 3, 4]


def test_releasing_the_ring_deletes_every_query(fake_queries):
    made, deleted = fake_queries
    ring = QueryRing()
    for owner in range(3):
        ring.begin(owner)
        ring.end()
    ring.begin('open')
    ring.release()
    assert len(made) == 4 and len(deleted) == 4 and {*deleted} == {*made}
    ring.release()
    assert len(deleted) == 4


def test_a_refused_query_is_recorded_and_the_ring_issues_no_more(monkeypatch):
    def refuse(count):
        raise RuntimeError('no queries here')

    monkeypatch.setattr(targets, 'create_occlusion_queries', refuse)
    ring = QueryRing()
    assert not ring.begin('a')
    assert str(ring.failure) == 'no queries here'
    assert not ring.begin('b')


# --- in the pass ---------------------------------------------------------------

def _shape(mesh, colour, static=True):
    mesh.static = static
    return basenodes.Shape(geometry=mesh, appearance=Appearance(material=PhysicalMaterial(baseColor=colour)))


def _scene(static=True):
    """A wall six metres across and, behind it, four quads it covers and one it does not"""
    wall = _shape(_quad(half=3.0), (0.8, 0.2, 0.2), static)
    behind = [_shape(_quad(x=x, y=y, z=-5.0, half=0.25), (0.2, 0.8, 0.2), static)
              for x, y in ((-0.8, -0.8), (0.8, -0.8), (-0.8, 0.8), (0.8, 0.8))]
    beside = _shape(_quad(x=6.0, z=-5.0, half=0.6), (0.2, 0.2, 0.8), static)
    return [basenodes.Viewpoint(position=(0, 0, 8)), wall, *behind, beside]


def _drawn_until_left_out(context, skipped, frames=14, limit=400, before=lambda: None):
    """Draw ``frames`` frames, then more until ``skipped`` shapes were left out, at most ``limit`` in all.

    The answers of the occlusion queries reach the pass when the GPU has finished them, which on a GPU another
    process is using takes more frames than a fixed count allows for.
    """
    for frame in range(limit):
        before()
        context.OnDraw(force=1)
        if frame + 1 >= frames and renderpass.FLAT.stats.skipped >= skipped:
            break


def _frames(temporal, scene=None, static=True, frames=14, environment=ENVIRONMENT, left_out=0, **definition):
    with scene_context(scene if scene is not None else _scene(static), size=(128, 96),
                       environment=environment, **merged({'drawing': {'temporalVisibility': temporal}}, definition)) as context:
        _drawn_until_left_out(context, left_out, frames)
        image = drawn_image(context)
        stats = renderpass.FLAT.stats
        _frames.tested = stats.tested
        return image, stats.opaque, stats.skipped


@pytest.mark.needs_api('gl')
def test_what_a_wall_hid_in_the_frames_before_is_left_undrawn_and_the_frame_is_the_same():
    culled, opaque, skipped = _frames(True, left_out=3)
    plain, plain_opaque, plain_skipped = _frames(False)
    assert plain_opaque == 6 and plain_skipped == 0
    assert skipped >= 3 and opaque + skipped == 6
    assert np.array_equal(culled, plain)


@pytest.mark.needs_api('gl')
def test_the_same_wall_is_left_undrawn_where_every_shape_is_a_record_and_where_none_is():
    plain, _opaque, _skipped = _frames(False)
    for records in ('1', '0'):
        environment = {**ENVIRONMENT, 'OPENGLCONTEXT_SHAPE_RECORDS': records}
        image, opaque, skipped = _frames(True, environment=environment, left_out=3)
        assert skipped >= 3 and opaque + skipped == 6, records
        assert np.array_equal(image, plain), records


@pytest.mark.needs_api('gl')
def test_shapes_drawn_in_an_instanced_group_are_drawn_and_not_counted_as_left_out():
    shared = _quad(z=-5.0, half=0.25)
    shared.static = True
    look = Appearance(material=PhysicalMaterial(baseColor=(0.2, 0.8, 0.2)))
    group = [basenodes.Transform(translation=(x * 0.6 - 2.0, 0, 0), children=[
        basenodes.Shape(geometry=shared, appearance=look)]) for x in range(8)]
    wall = _shape(_quad(half=3.0), (0.8, 0.2, 0.2))
    environment = {**ENVIRONMENT, 'OPENGLCONTEXT_INSTANCING': '1'}
    with scene_context([basenodes.Viewpoint(position=(0, 0, 8)), wall, *group], size=(128, 96), environment=environment,
                       drawing={'temporalVisibility': True}) as context:
        _drawn_until_left_out(context, 1)
        stats = renderpass.FLAT.stats
        assert stats.instances == 8
        assert stats.skipped + stats.opaque == 1 and stats.skipped <= 1


@pytest.mark.needs_api('gl')
def test_shapes_of_geometry_that_is_not_static_are_all_drawn():
    image, opaque, skipped = _frames(True, static=False)
    plain, _, _ = _frames(False, static=False)
    assert skipped == 0 and opaque == 6
    assert np.array_equal(image, plain)


@pytest.mark.needs_api('gl')
def test_a_shape_whose_cover_is_taken_away_is_drawn_again_within_the_period():
    scene = _scene()
    wall = scene[1]
    period = 4
    with scene_context(scene, size=(128, 96), environment=ENVIRONMENT, drawing={'temporalVisibility': True, 'temporalVisibilityFrames': period}) as context:
        skipped = []
        for _ in range(400):
            context.OnDraw(force=1)
            skipped.append(renderpass.FLAT.stats.skipped)
            if len(skipped) >= 16 and min(skipped[-period:]) >= 3:
                break
        assert min(skipped[-period:]) >= 3
        away = _quad(x=60.0, half=3.0)
        away.static = True
        wall.geometry = away
        taken = 0
        while taken < period + 4:
            image = drawn_image(context)
            taken += 1
            if renderpass.FLAT.stats.skipped == 0:
                break
        assert renderpass.FLAT.stats.skipped == 0
        assert taken <= period + 3
    moved = _scene()
    moved[1].geometry = _quad(x=60.0, half=3.0)
    moved[1].geometry.static = True
    plain, _, _ = _frames(False, scene=moved)
    assert np.array_equal(image, plain)


@pytest.mark.needs_api('gl')
def test_every_shape_is_drawn_in_a_frame_the_camera_moved_far_in():
    with scene_context(_scene()[1:], size=(128, 96), environment=ENVIRONMENT, drawing={'temporalVisibility': True}) as context:
        _drawn_until_left_out(context, 3, before=lambda: context.platform.setPosition((0.0, 0.0, 8.0)))
        assert renderpass.FLAT.stats.skipped >= 3
        context.platform.setPosition((3.0, 0.0, 8.0))
        context.OnDraw(force=1)
        assert renderpass.FLAT.stats.skipped == 0


@pytest.mark.needs_api('gl')
def test_nothing_is_left_out_or_queried_while_the_option_is_off():
    _image, opaque, skipped = _frames(False)
    assert skipped == 0 and opaque == 6
    assert _frames.tested == 0


@pytest.mark.needs_api('gl')
def test_the_environment_switch_turns_the_option_on():
    environment = {**ENVIRONMENT, 'OPENGLCONTEXT_TEMPORAL_VISIBILITY': '1'}
    with scene_context(_scene(), size=(128, 96), environment=environment) as context:
        _drawn_until_left_out(context, 3)
        assert renderpass.FLAT.stats.skipped >= 3 and context.contextDefinition.drawing.temporalVisibility


@pytest.mark.needs_api('gl')
def test_the_queries_are_deleted_with_the_pass():
    with scene_context(_scene(), size=(128, 96), environment=ENVIRONMENT, drawing={'temporalVisibility': True}) as context:
        for _ in range(8):
            context.OnDraw(force=1)
        passing = renderpass.FLAT
        assert passing._tv_ring is not None
        passing.disposeResources()
        assert passing._tv_ring is None


@pytest.mark.needs_api('gl')
def test_queries_that_fail_are_switched_off_once_and_the_frames_are_drawn():
    with scene_context(_scene(), size=(128, 96), environment=ENVIRONMENT, drawing={'temporalVisibility': True}) as context:
        run = check_failing_layer(lambda: context.OnDraw(force=1), targets, 'create_occlusion_queries', context=context)
        assert run.attempts == 1
        assert not renderpass.FLAT.temporalVisibility()
        assert renderpass.FLAT.stats.opaque == 6


def test_the_option_changes_nothing_on_an_api_that_draws_without_the_flat_pass():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)
    images = []
    for temporal in (True, False):
        with scene_context(_scene(), size=(64, 48), api='webgpu', ibl='off', drawing={'temporalVisibility': temporal}) as context:
            for _ in range(10):
                context.OnDraw(force=1)
            images.append(drawn_image(context))
    assert images[0].any()
    assert np.array_equal(images[0], images[1])
