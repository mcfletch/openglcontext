"""The render pass's side of a probe grid with no GL: the frame's uniforms, and the once-a-frame step."""
import numpy as np
import pytest

from OpenGLContext.passes import probegridpass
from OpenGLContext.passes.probegridpass import ProbeGridMixin, frame_grid
from vrml.vrml97 import nodetypes
from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid


def node(**named):
    node = LightProbeGrid(center=(1.0, 2.0, 3.0), size=(4.0, 2.0, 2.0), resolution=(3, 2, 2), **named)
    node.set_probes(np.ones((12, 9, 3), 'f4'))
    return node


def test_the_frame_holds_the_grids_box_and_blend():
    frame = frame_grid(node(bias=0.5, intensity=2.0, interpolation='TETRAHEDRAL'))
    assert frame.counts == (3.0, 2.0, 2.0)
    assert frame.minimum == pytest.approx((-1.0, 1.0, 2.0))
    assert frame.spacing == pytest.approx((2.0, 2.0, 2.0))
    assert frame.box_minimum == pytest.approx((-1.0, 1.0, 2.0)) and frame.box_maximum == pytest.approx((3.0, 3.0, 4.0))
    assert frame.fade == pytest.approx(2.0)
    assert (frame.bias, frame.intensity, frame.tetrahedral, frame.visibility) == (0.5, 2.0, True, False)


def test_the_path_matrix_moves_the_box_without_turning_it():
    matrix = np.identity(4)
    matrix[3, :3] = (10.0, -1.0, 0.0)
    frame = frame_grid(node(), matrix)
    assert frame.minimum == pytest.approx((9.0, 0.0, 2.0))
    assert frame.box_maximum == pytest.approx((13.0, 2.0, 4.0))
    assert frame.counts == (3.0, 2.0, 2.0)


def test_the_frame_says_where_visibility_records_exist():
    grid = node()
    grid.set_probes(np.ones((12, 9, 3), 'f4'), np.ones((12, 8, 8, 2), 'f4'))
    assert frame_grid(grid).visibility is True


class _Path(list):
    def transformMatrix(self):
        return np.identity(4)


class _Shader:
    def __init__(self):
        self.calls = []

    def set_probe_grid(self, frame):
        self.calls.append(frame)


class _Pass(ProbeGridMixin):
    def __init__(self, nodes, shader=None):
        self.paths = {LightProbeGrid: [_Path([grid]) for grid in nodes]}
        self.shader_program = shader if shader is not None else _Shader()
        self.contextDefinition = None

    def frameAnswer(self, key, work):  # noqa: ARG002 a pass keeps the answer for the frame under this key; a double asks every time
        return work()


@pytest.fixture
def units(monkeypatch):
    monkeypatch.setattr(probegridpass, 'units_available', lambda: True)


def test_the_first_filled_grid_is_the_frames(units):
    empty, full = LightProbeGrid(), node()
    assert _Pass([empty, full]).currentProbeGrid()[1] is full
    assert _Pass([empty]).currentProbeGrid() is None


def test_a_pass_whose_program_cannot_take_a_grid_does_nothing(units):
    flat = _Pass([node()], shader=object())
    flat.setupProbeGrid()
    assert flat._probeGridActive is False


def test_without_units_the_program_is_told_there_is_no_grid(monkeypatch):
    monkeypatch.setattr(probegridpass, 'units_available', lambda: False)
    flat = _Pass([node()])
    flat.setupProbeGrid()
    assert flat.shader_program.calls == [None] and flat._probeGridActive is False


def test_only_enabled_grids_with_a_rate_are_kept_fresh(units):
    steady, fresh, off = node(), node(probesPerFrame=2), node(probesPerFrame=2, enabled=False)
    found = _Pass([steady, fresh, off]).recapturedGrids()
    assert [grid for _path, grid in found] == [fresh]


def test_the_option_off_keeps_no_grid_fresh_and_lights_nothing(units):
    from OpenGLContext.contextdefinition import ContextDefinition
    flat = _Pass([node(probesPerFrame=1)])
    flat.contextDefinition = ContextDefinition(gi={'probeGrid': False})
    flat.context = type('Context', (), {'contextDefinition': flat.contextDefinition})()
    assert flat.recapturedGrids() == [] and flat.currentProbeGrid() is None


def test_a_scene_with_no_grid_asks_nothing(units):
    flat = _Pass([])
    assert flat.recapturedGrids() == [] and flat.currentProbeGrid() is None
    flat.updateProbeGrids([])
    assert flat.probeGrids.updaters is None


def test_the_lights_of_the_scene_are_where_their_paths_put_them(units):
    from OpenGLContext.scenegraph.light import PointLight, SpotLight
    flat = _Pass([])
    matrix = np.identity(4)
    matrix[3, :3] = (1.0, 2.0, 3.0)

    class Path(_Path):
        def transformMatrix(self):
            return matrix

    flat.paths = {nodetypes.Light: [Path([PointLight(location=(1, 0, 0))]), Path([SpotLight(location=(0, 1, 0))])]}
    found = flat.lightPositions()
    assert [tuple(float(v) for v in where) for where in found] == [(2.0, 2.0, 3.0), (1.0, 3.0, 3.0)]


class _Request:
    settled = True
    faces = object()

    class depth:
        near, far = 0.1, 10.0

        @staticmethod
        def stacked():
            return None


class _Recapturing(_Pass):
    """A pass that serves every capture at once, with the world as the test sets it."""

    def __init__(self, nodes):
        super().__init__(nodes)
        #: The fake answers for the zones' stage too.
        self.zoneStage = self
        self.scene = None
        self.requested = []
        self.cutoffs = []
        self.frames_asked = 0
        self.world = 0
        self._pathGeneration = 1

    def frameCamera(self, frames):
        return np.zeros(3)

    def requestMirrorProbe(self, point, size, depth=False, faces_per_serve=6, glow_cutoff=0.0):
        self.requested.append(tuple(point))
        self.cutoffs.append(glow_cutoff)
        return _Request()

    def askForFrame(self):
        self.frames_asked += 1

    def probeWorld(self):
        return self.world


@pytest.fixture
def served(monkeypatch):
    monkeypatch.setattr(probegridpass.probegridbake, 'buried_in', lambda scene, positions, reach: np.zeros(len(positions), bool))
    monkeypatch.setattr(probegridpass.probegrid, 'bake_capture', lambda faces, distances: (np.ones((9, 3), 'f4'), np.ones((8, 8, 2), 'f4')))
    monkeypatch.setattr(probegridpass.probegrid, 'depth_to_distance', lambda *args: None)


def frames_of(flat, count):
    """The captures asked for and the frames asked of the context in each of ``count`` frames."""
    seen = []
    for _frame in range(count):
        before, asked = len(flat.requested), flat.frames_asked
        flat.updateProbeGrids([])
        seen.append((len(flat.requested) - before, flat.frames_asked - asked))
    return seen


def test_a_settled_grid_in_a_still_world_captures_a_probe_in_a_few_frames_and_asks_for_no_frame(units, served):
    flat = _Recapturing([node(probesPerFrame=4)])
    settle = max(probegridpass.probegridbake.SETTLE_SWEEPS * 12 // 4 + 4, 1)
    frames_of(flat, settle + 2)
    assert flat.probeGridFramesToSettle() == 0
    later = frames_of(flat, probegridpass.probegridbake.REFRESH_FRAMES * 4)
    assert sum(captures for captures, _frames in later) <= 4
    assert sum(asked for _captures, asked in later) == 0


def test_a_change_in_the_world_captures_at_the_full_rate_again(units, served):
    flat = _Recapturing([node(probesPerFrame=4)])
    frames_of(flat, 20)
    assert flat.probeGridFramesToSettle() == 0
    flat.world += 1
    after = frames_of(flat, 3)
    assert [captures for captures, _frames in after] == [4, 4, 4]
    assert all(asked for _captures, asked in after)
    assert flat.probeGridFramesToSettle() > 0


def test_the_seconds_a_capture_took_set_how_many_the_next_frame_asks_for_of_the_grid_the_pass_lays_out(units, served):
    class Laid:
        node = None

    asked = {}
    for laid in (True, False):
        grid = node(probesPerFrame=8)
        flat = _Recapturing([grid])
        if laid:
            Laid.node = grid
            flat.probeGrids._scene_grid = Laid()
        flat.updateProbeGrids([])
        assert len(flat.requested) == 8
        flat.requested.clear()
        flat._probeServeCost = probegridpass.probegridbake.CAPTURE_BUDGET * 4
        flat.updateProbeGrids([])
        asked[laid] = len(flat.requested)
    assert asked == {True: 1, False: 4}


def test_a_context_waiting_on_a_settled_capture_has_the_grid_the_pass_lays_out_captured_at_its_full_rate(units, served):
    class Laid:
        node = None

    class Waiting:
        settlingCapture = True

    asked = {}
    for settling in (True, False):
        Waiting.settlingCapture = settling
        grid = Laid.node = node(probesPerFrame=8)
        flat = _Recapturing([grid])
        flat.probeGrids._scene_grid = Laid()
        flat.context = Waiting()
        flat._probeServeCost = probegridpass.probegridbake.CAPTURE_BUDGET * 4
        flat.updateProbeGrids([])
        asked[settling] = len(flat.requested)
    assert asked == {True: 8, False: 1}
