"""What a render pass decides about its probe grid, with no graphics API: which grid is current, the scene grid's node,
what to capture, the frames to settle and the value the world is compared by."""
import numpy as np
import pytest

from OpenGLContext.passes import probegridstate
from OpenGLContext.passes.probegridstate import ProbeGridState
from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid


class _Path(list):
    def transformMatrix(self):
        return np.identity(4)


def node(**named):
    made = LightProbeGrid(center=(1.0, 2.0, 3.0), size=(4.0, 2.0, 2.0), resolution=(3, 2, 2), **named)
    made.set_probes(np.ones((12, 9, 3), 'f4'))
    return made


class _Request:
    settled = True
    faces = object()

    class depth:
        near, far = 0.1, 10.0

        @staticmethod
        def stacked():
            return None


@pytest.fixture
def served(monkeypatch):
    monkeypatch.setattr(probegridstate.probegrid, 'bake_capture', lambda faces, distances: (np.ones((9, 3), 'f4'), np.ones((8, 8, 2), 'f4')))
    monkeypatch.setattr(probegridstate.probegrid, 'depth_to_distance', lambda *args: None)


def test_the_declared_grids_are_the_frames_and_no_scene_grid_is_laid():
    declared = [_Path([node()])]
    state = ProbeGridState()
    assert state.paths(declared, True, 1, lambda: pytest.fail('the box is not measured')) == declared
    assert state.own_node is None


def test_a_scene_with_no_grid_is_given_one_over_its_box_and_keeps_it():
    state = ProbeGridState()
    boxes = []

    def bounds():
        boxes.append(1)
        return (0.0, 0.0, 0.0), (2.0, 2.0, 2.0)

    first = state.paths([], True, 1, bounds)
    assert first[0][-1] is state.own_node
    assert state.paths([], True, 1, bounds) is first and len(boxes) == 1
    again = state.paths([], True, 2, bounds)
    assert again[0][-1] is state.own_node and again is first and len(boxes) == 2
    assert state.paths([], False, 3, bounds) == ()


def test_only_enabled_grids_with_a_rate_are_recaptured():
    steady, fresh, off = node(), node(probesPerFrame=2), node(probesPerFrame=2, enabled=False)
    found = ProbeGridState.recaptured([_Path([n]) for n in (steady, fresh, off)])
    assert [path[-1] for path, _node in found] == [fresh]


def capture(state, grid, requested, world=0, settling=False, cost=None):
    if cost is not None:
        state.note_cost(cost)

    def request(point, faces_per_serve):
        requested.append(tuple(point))
        return _Request()

    return state.update([(_Path([grid]), grid)], np.zeros(3), [], world, settling=settling,
                        buried=lambda positions, reach: np.zeros(len(positions), bool), request=request)


def test_a_grid_is_captured_until_it_settles_and_then_wants_no_frame(served):
    state, grid, requested = ProbeGridState(), node(probesPerFrame=4), []
    wants = [capture(state, grid, requested) for _ in range(20)]
    assert wants[0] and not wants[-1]
    assert state.frames_to_settle([(None, grid)]) == 0
    assert state.capture_limit >= 1


def test_the_cost_of_a_capture_limits_only_the_grid_the_state_laid(served):
    asked = {}
    for laid in (True, False):
        state, requested = ProbeGridState(), []
        if laid:
            grid = state.paths([], True, 1, lambda: ((0.0, 0.0, 0.0), (4.0, 4.0, 4.0)))[0][-1]
        else:
            grid = node(probesPerFrame=8)
        capture(state, grid, requested)
        requested.clear()
        capture(state, grid, requested, cost=probegridstate.probegridbake.CAPTURE_BUDGET * 100)
        asked[laid] = len(requested)
    assert asked == {True: 1, False: 4}  # 12 probes, 8 of them asked for by the first frame


def test_a_grid_no_longer_found_loses_its_updater(served):
    state, grid = ProbeGridState(), node(probesPerFrame=1)
    capture(state, grid, [])
    assert state.updaters
    state.update([], None, [], 0, settling=False, buried=None, request=None)
    assert not state.updaters


def test_the_world_differs_when_a_path_moved():
    state = ProbeGridState()
    still = state.world(1, 2, False, [], 0.0)
    assert state.world(1, 2, False, [], 0.0) == still
    assert state.world(1, 2, True, [], 0.0) != still
    # A frame that left shapes out to make later lights the probes differently once it has made them.
    assert state.world(1, 2, False, [], 0.0, deferred=3) != state.world(1, 2, False, [], 0.0)


def test_clearing_lets_go_of_the_grid_the_state_laid():
    state = ProbeGridState()
    state.paths([], True, 1, lambda: ((0.0, 0.0, 0.0), (4.0, 4.0, 4.0)))
    state.clear()
    assert state.own_node is None and state.paths([], False, 1, None) == ()
