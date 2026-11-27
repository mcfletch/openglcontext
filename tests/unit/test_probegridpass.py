"""The render pass's side of a probe grid with no GL: the frame's uniforms, and the once-a-frame step."""
import numpy as np
import pytest

from OpenGLContext.passes import probegridpass
from OpenGLContext.passes.probegridpass import ProbeGridMixin, frame_grid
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
    flat.contextDefinition = ContextDefinition(probeGrid=False)
    flat.context = type('Context', (), {'contextDefinition': flat.contextDefinition})()
    assert flat.recapturedGrids() == [] and flat.currentProbeGrid() is None


def test_a_scene_with_no_grid_asks_nothing(units):
    flat = _Pass([])
    assert flat.recapturedGrids() == [] and flat.currentProbeGrid() is None
    flat.updateProbeGrids([])
    assert flat._probeUpdaters is None


def test_the_lights_of_the_scene_are_where_their_paths_put_them(units):
    from OpenGLContext.scenegraph.light import PointLight, SpotLight
    flat = _Pass([])
    matrix = np.identity(4)
    matrix[3, :3] = (1.0, 2.0, 3.0)

    class Path(_Path):
        def transformMatrix(self):
            return matrix

    flat.paths = {PointLight: [Path([PointLight(location=(1, 0, 0))])], SpotLight: [Path([SpotLight(location=(0, 1, 0))])]}
    found = flat.lightPositions()
    assert [tuple(float(v) for v in where) for where in found] == [(2.0, 2.0, 3.0), (1.0, 3.0, 3.0)]
