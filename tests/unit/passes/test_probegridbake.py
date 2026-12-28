"""Baking and updating a probe grid: the parts with no GL."""
import numpy as np
import pytest

from OpenGLContext.passes import probegridbake, probegridpass
from OpenGLContext.passes.probegridbake import ProbeUpdater, capture_distance
from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid


def grid(counts=(3, 1, 1), size=(4.0, 0.0, 0.0)):
    return LightProbeGrid(center=(0.0, 0.0, 0.0), size=size, resolution=counts)


def captured(value):
    return np.full((9, 3), value, 'f4'), np.full((8, 8, 2), value, 'f4')


def updater(node, per_frame=1, **named):
    return ProbeUpdater(node, per_frame, node.layout.positions(), **named)


def test_the_distance_kept_is_twice_the_diagonal_and_at_least_a_metre():
    assert capture_distance(grid(size=(3.0, 4.0, 0.0))) == pytest.approx(10.0)
    assert capture_distance(grid(size=(0.0, 0.0, 0.0))) == pytest.approx(1.0)


def test_the_probes_are_asked_for_nearest_the_camera_first_and_a_few_a_frame():
    plan = updater(grid(), per_frame=2)
    assert plan.wanted((2.0, 0.0, 0.0)) == [2, 1]
    assert plan.wanted((2.0, 0.0, 0.0)) == [0]


def test_a_node_with_no_data_is_filled_only_once_every_probe_has_arrived():
    node = grid()
    plan = updater(node)
    plan.arrived(0, *captured(1.0))
    plan.arrived(2, *captured(3.0))
    assert plan.commit() and not node.filled
    plan.arrived(1, *captured(2.0))
    plan.commit()
    assert node.filled
    assert node.coefficients[:, 0, 0] == pytest.approx([1.0, 2.0, 3.0])
    assert node.visibility_tiles[1] == pytest.approx(2.0)


def test_a_filled_node_is_updated_a_frames_arrivals_at_a_time():
    node = grid()
    node.set_probes(np.zeros((3, 9, 3), 'f4'), np.ones((3, 8, 8, 2), 'f4'))
    version = node.version
    plan = updater(node)
    plan.arrived(1, *captured(5.0))
    assert plan.commit() and node.version == version + 1
    assert node.coefficients[1, 0, 0] == pytest.approx(5.0) and node.coefficients[0, 0, 0] == 0.0
    assert list(node.changes_since(version)) == [1]


def test_commit_with_nothing_arrived_changes_nothing():
    node = grid()
    node.set_probes(np.zeros((3, 9, 3), 'f4'))
    version = node.version
    assert not updater(node).commit() and node.version == version


def test_every_probe_comes_round_again_after_a_sweep():
    plan = updater(grid(), per_frame=1)
    first = [plan.wanted((0.0, 0.0, 0.0))[0] for _ in range(3)]
    assert sorted(first) == [0, 1, 2]
    assert plan.wanted((0.0, 0.0, 0.0)) == [first[0]]


def test_an_updater_knows_when_the_grid_it_was_made_for_has_changed():
    node = grid()
    plan = updater(node)
    assert plan.matches(node, 1, node.layout.positions())
    assert not plan.matches(node, 2, node.layout.positions())
    assert not plan.matches(node, 1, node.layout.positions() + 1.0)
    node.resolution = (4, 1, 1)
    assert not plan.matches(node, 1, node.layout.positions())


def test_the_world_positions_are_the_layouts_moved_by_the_path():
    node = LightProbeGrid(center=(1.0, 2.0, 3.0), size=(2.0, 0.0, 0.0), resolution=(2, 1, 1))
    matrix = np.identity(4)
    matrix[3, :3] = (10.0, 0.0, -1.0)
    found = probegridpass.world_positions(node, matrix)
    assert found == pytest.approx(np.array([[10.0, 2.0, 2.0], [12.0, 2.0, 2.0]]))
    assert probegridpass.world_positions(node, None) == pytest.approx(np.array([[0.0, 2.0, 3.0], [2.0, 2.0, 3.0]]))
    assert probegridbake.BOUNCES >= 2


def test_a_buried_probe_is_never_asked_for_and_holds_no_visibility():
    node = grid()
    plan = ProbeUpdater(node, 3, node.layout.positions(), buried=np.array([False, True, False]))
    assert sorted(plan.wanted((0.0, 0.0, 0.0))) == [0, 2]
    plan.arrived(0, *captured(1.0))
    plan.arrived(2, *captured(3.0))
    plan.commit()
    assert node.filled
    assert node.visibility_tiles[1] == pytest.approx(0.0)
    assert node.coefficients[1] == pytest.approx(0.0)


def test_the_frames_until_a_grid_settles_are_its_live_probes_over_the_sweeps_a_few_a_frame():
    """Each sweep over the grid adds a bounce of light: a grid has settled once every probe it captures has arrived SETTLE_SWEEPS times."""
    sweeps = probegridbake.SETTLE_SWEEPS
    plan = updater(grid(), per_frame=2)
    assert plan.frames_to_settle() == -(-3 * sweeps // 2)
    for sweep in range(sweeps):
        for index in range(3):
            plan.arrived(index, *captured(1.0))
        plan.commit()
        assert plan.frames_to_settle() == -(-3 * (sweeps - sweep - 1) // 2)
    assert plan.frames_to_settle() == 0


def test_a_buried_probe_is_not_waited_for():
    node = grid()
    plan = ProbeUpdater(node, 1, node.layout.positions(), buried=np.array([False, True, False]))
    assert plan.frames_to_settle() == 2 * probegridbake.SETTLE_SWEEPS


def settled_updater(node, per_frame=3):
    plan = updater(node, per_frame)
    while not plan.holding:
        for index in plan.wanted((0.0, 0.0, 0.0)):
            plan.arrived(index, *captured(1.0))
        plan.commit()
    return plan


def test_an_updater_holds_once_every_probe_has_settled_and_asks_for_none_but_a_trickle():
    plan = settled_updater(grid())
    assert plan.holding
    asked = [plan.wanted((0.0, 0.0, 0.0)) for _frame in range(probegridbake.REFRESH_FRAMES * 3)]
    assert [len(batch) for batch in asked] == [1 if frame % probegridbake.REFRESH_FRAMES == probegridbake.REFRESH_FRAMES - 1 else 0
                                               for frame in range(len(asked))]


def test_an_updater_does_not_hold_while_probes_are_still_to_settle():
    plan = updater(grid(), per_frame=3)
    assert not plan.holding
    assert len(plan.wanted((0.0, 0.0, 0.0))) == 3


def test_a_change_in_the_world_resumes_the_full_rate():
    plan = settled_updater(grid())
    assert plan.observe(('world', 1)) is False
    assert plan.holding
    assert plan.observe(('world', 1)) is False
    assert plan.observe(('world', 2)) is True
    assert not plan.holding
    assert len(plan.wanted((0.0, 0.0, 0.0))) == 3
    assert plan.frames_to_settle() == 3 * probegridbake.SETTLE_SWEEPS // 3


def test_the_trickle_cycles_through_every_probe():
    plan = settled_updater(grid(counts=(9, 1, 1)))
    seen = set()
    for _frame in range(probegridbake.REFRESH_FRAMES * 9):
        seen.update(plan.wanted((0.0, 0.0, 0.0)))
    assert seen == set(range(9))


def test_a_grid_whose_probes_still_move_between_sweeps_has_not_settled():
    plan = updater(grid(), per_frame=3)
    for sweep in range(probegridbake.SETTLE_SWEEPS + 2):
        for index in range(3):
            plan.arrived(index, *captured(2.0 ** -sweep))
        plan.commit()
    assert plan.frames_to_settle() > 0 and not plan.holding
    for _sweep in range(2):
        for index in range(3):
            plan.arrived(index, *captured(2.0 ** -(probegridbake.SETTLE_SWEEPS + 1)))
        plan.commit()
    assert plan.frames_to_settle() == 0 and plan.holding


def test_the_frames_to_settle_of_a_grid_that_goes_on_moving_fall_to_its_last_sweep():
    """Every probe is captured in each sweep, however few of them move."""
    plan = updater(grid(), per_frame=3)
    counts = []
    for sweep in range(probegridbake.MOST_SWEEPS):
        for index in range(3):
            plan.arrived(index, *captured(1.0 + sweep if index == 1 else 1.0))
        plan.commit()
        counts.append(plan.frames_to_settle())
    assert counts[probegridbake.SETTLE_SWEEPS - 1:] == [5, 4, 3, 2, 1, 0]


def test_a_probe_that_goes_on_moving_is_not_waited_for_past_the_most_sweeps():
    plan = updater(grid(), per_frame=3)
    for sweep in range(probegridbake.MOST_SWEEPS):
        for index in range(3):
            plan.arrived(index, *captured(1.0 + sweep))
        plan.commit()
    assert plan.holding


def test_a_probe_of_the_trickle_that_has_moved_has_every_probe_captured_once_more():
    plan = settled_updater(grid())
    asked = []
    while not asked:
        asked = plan.wanted((0.0, 0.0, 0.0))
    plan.arrived(asked[0], *captured(4.0))
    plan.commit()
    assert not plan.holding
    assert plan.frames_to_settle() == probegridbake.MOST_SWEEPS - probegridbake.SETTLE_SWEEPS
    assert len(plan.wanted((0.0, 0.0, 0.0))) == 3
    for index in range(3):
        plan.arrived(index, *captured(4.0 if index == 1 else 1.0))
    plan.commit()
    assert plan.holding


def test_a_probe_of_the_trickle_that_has_not_moved_leaves_the_grid_holding():
    plan = settled_updater(grid())
    asked = []
    while not asked:
        asked = plan.wanted((0.0, 0.0, 0.0))
    plan.arrived(asked[0], *captured(1.0))
    plan.commit()
    assert plan.holding


def test_a_frame_asks_for_as_many_probes_as_the_budget_holds_at_the_cost_of_a_capture():
    plan = updater(grid(counts=(30, 1, 1)), per_frame=8, budgeted=True)
    assert len(plan.wanted((0.0, 0.0, 0.0))) == 8
    plan.note_cost(probegridbake.CAPTURE_BUDGET / 2)
    assert plan.rate == 2
    plan.note_cost(probegridbake.CAPTURE_BUDGET * 4)
    for _ in range(40):
        plan.note_cost(probegridbake.CAPTURE_BUDGET * 4)
    assert plan.rate == 1
    assert len(plan.wanted((0.0, 0.0, 0.0))) == 1
    for _ in range(80):
        plan.note_cost(probegridbake.CAPTURE_BUDGET / 100)
    assert plan.rate == 8


def test_the_frames_to_settle_are_counted_at_the_rate_the_budget_allows():
    plan = updater(grid(), per_frame=3, budgeted=True)
    plan.note_cost(probegridbake.CAPTURE_BUDGET * 2)
    assert plan.rate == 1
    assert plan.frames_to_settle() == 3 * probegridbake.SETTLE_SWEEPS


def test_a_grid_asked_for_fewer_probes_than_it_ages_into_wanting_still_captures_every_probe():
    plan = updater(grid(counts=(40, 1, 1)), per_frame=8, budgeted=True)
    plan.note_cost(probegridbake.CAPTURE_BUDGET * 3)
    assert plan.rate == 1
    captured_count = np.zeros(40, dtype=int)
    for _ in range(40 * 4):
        for index in plan.wanted((0.0, 0.0, 0.0)):
            captured_count[index] += 1
    assert captured_count.min() >= 3, captured_count


def test_a_few_probes_that_go_on_moving_do_not_hold_the_grid_from_settling():
    node = grid(counts=(100, 1, 1), size=(99.0, 0.0, 0.0))
    plan = updater(node, per_frame=100)
    for sweep in range(probegridbake.SETTLE_SWEEPS + 2):
        for index in range(100):
            plan.arrived(index, *captured(1.0 + (sweep if index < 2 else 0)))
        plan.commit()
    assert plan.holding
    for sweep in range(2):
        for index in range(100):
            plan.arrived(index, *captured(10.0 + sweep if index < 5 else 1.0))
        plan.commit()
    assert not plan.holding


def test_a_grid_the_scene_declares_is_asked_for_at_the_rate_the_scene_names_whatever_a_capture_costs():
    plan = updater(grid(counts=(30, 1, 1)), per_frame=8)
    plan.note_cost(probegridbake.CAPTURE_BUDGET * 50)
    assert plan.rate == 8 and len(plan.wanted((0.0, 0.0, 0.0))) == 8


def held(plan):
    for _sweep in range(probegridbake.SETTLE_SWEEPS):
        for index in range(len(plan.positions)):
            plan.arrived(index, *captured(1.0))
        plan.commit()
    assert plan.holding
    return plan


def test_a_held_grid_draws_a_capture_that_costs_more_than_the_budget_a_share_of_its_faces_a_frame():
    for cost, faces in ((0.5, 6), (1.0, 6), (2.0, 3), (3.0, 2), (6.0, 1), (60.0, 1)):
        plan = held(updater(grid(), per_frame=3, budgeted=True))
        plan.note_cost(probegridbake.CAPTURE_BUDGET * cost)
        assert plan.faces_per_frame == faces
    assert held(updater(grid(), per_frame=3)).faces_per_frame == 6


def test_a_grid_that_is_filling_draws_every_face_of_a_capture_in_a_frame():
    plan = updater(grid(), per_frame=3, budgeted=True)
    plan.note_cost(probegridbake.CAPTURE_BUDGET * 6)
    assert not plan.holding and plan.faces_per_frame == 6


def test_a_grid_the_scene_declares_is_captured_whole_whatever_a_capture_costs():
    plan = updater(grid(), per_frame=2)
    plan.note_cost(probegridbake.CAPTURE_BUDGET * 50)
    assert plan.faces_per_frame == 6
