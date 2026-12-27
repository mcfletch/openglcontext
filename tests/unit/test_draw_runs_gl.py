"""Meshes in a pool drawn with one multi-draw call a run, reading their matrices from records"""
from __future__ import annotations

import numpy as np
import pytest

from OpenGLContext.passes import drawruns
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.basenodes import PointLight, Zone, ZoneLights
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_depth_prepass import _quad
from OpenGLContext.rendersettings import merged

#: What every frame of the scene is drawn with: the lit pass alone, and no pre-pass or batching of repeats.
ENVIRONMENT = {'OPENGLCONTEXT_RENDERER': 'pbr', 'OPENGLCONTEXT_DEPTH_PREPASS': '0', 'OPENGLCONTEXT_INSTANCING': '0',
               'OPENGLCONTEXT_SHADOWS': '0', 'OPENGLCONTEXT_IBL': 'off'}


@pytest.fixture
def core():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)
    if not drawruns_available():
        pytest.skip('the driver has no gl_DrawID')


def drawruns_available() -> bool:
    from OpenGLContext.testing.glcontext import hidden_window
    try:
        with hidden_window('draw-runs-caps', size=(32, 32)):
            return drawruns.draw_runs_supported()
    except Exception:  # noqa: BLE001 a machine with no context cannot draw runs; the fixture skips on it
        return False


def _scene(count=24, mirrored=(7,), zoned=False):
    """Static meshes, each its own, placed by transforms that differ, of three materials; the ``mirrored`` ones are turned inside out"""
    looks = [Appearance(material=PhysicalMaterial(baseColor=colour, roughness=rough))
             for colour, rough in (((0.8, 0.3, 0.2), 0.4), ((0.2, 0.7, 0.3), 0.7), ((0.3, 0.4, 0.9), 0.2))]
    children = []
    for index in range(count):
        mesh = _quad(half=0.4)
        mesh.static = True
        shape = basenodes.Shape(geometry=mesh, appearance=looks[index // 4 % 3])
        flip = -1.0 if index in mirrored else 1.0
        children.append(basenodes.Transform(
            translation=(-3.2 + 0.8 * (index % 9), -1.6 + 1.0 * (index // 9), -0.3 * (index % 3)),
            scale=(flip * (1.0 + 0.05 * index), 1.0, 1.0), children=[shape]))
    if zoned:
        # A lamp that only a zone over the right half of the quads names
        lamp = PointLight(location=(1.0, 0.0, 2.0), color=(1.0, 0.2, 0.2), intensity=40.0, radius=30.0, on=True)
        children += [lamp, basenodes.Transform(translation=(2.0, 0.0, 0.0), children=[
            Zone(size=(4.0, 20.0, 20.0), settings=[ZoneLights(lights=[lamp])])])]
    return children


def _frame(monkeypatch, runs, count=24, definition=None, zoned=False):
    """The image of the scene and the sizes of the runs it was drawn in"""
    formed = []
    real = drawruns.run_arguments

    def counting(rows):
        formed.append(len(rows))
        return real(rows)

    with monkeypatch.context() as patched:
        patched.setattr(drawruns, 'run_arguments', counting)
        with scene_context(_scene(count, zoned=zoned), size=(96, 96),
                           environment=ENVIRONMENT, **merged({'drawing': {'meshPool': True, 'materialPool': True, 'drawRuns': runs}}, definition or {})) as context:
            for _ in range(3):
                context.OnDraw(force=1)
            formed.clear()
            image = drawn_image(context)
            sizes = list(formed)
            context.OnDraw(force=1)
    return image, sizes


def same_picture(runs, singly):
    """Whether two frames differ by no more than the rounding of a normal matrix made in the vertex shader rather than in NumPy"""
    return bool(np.abs(runs.astype(int) - singly.astype(int)).max() <= 1)


def test_neighbouring_meshes_of_a_pool_are_drawn_in_one_call_a_run(core, monkeypatch):
    _image, sizes = _frame(monkeypatch, runs=True)
    assert sum(sizes) >= 16
    assert len(sizes) < sum(sizes)


def test_a_frame_drawn_in_runs_is_the_frame_drawn_one_draw_at_a_time(core, monkeypatch):
    singly, none = _frame(monkeypatch, runs=False)
    runs, sizes = _frame(monkeypatch, runs=True)
    assert none == []
    assert sizes
    assert singly.any()
    assert same_picture(runs, singly)


def test_a_mesh_placed_inside_out_is_drawn_the_way_round_it_is_drawn_alone(core, monkeypatch):
    singly, _ = _frame(monkeypatch, runs=False, count=12)
    runs, sizes = _frame(monkeypatch, runs=True, count=12)
    assert sizes
    assert same_picture(runs, singly)


def test_runs_do_not_span_the_edge_of_a_zone(core, monkeypatch):
    singly, _ = _frame(monkeypatch, runs=False, zoned=True)
    runs, sizes = _frame(monkeypatch, runs=True, zoned=True)
    plain, _ = _frame(monkeypatch, runs=True)
    assert sizes
    assert not np.array_equal(singly, plain), 'the zone changed nothing, so the test shows nothing'
    assert same_picture(runs, singly)


def test_a_frame_that_changes_nothing_plans_its_shapes_from_what_it_planned_before(core, monkeypatch):
    from OpenGLContext.passes import shapedraw
    states = []
    real = shapedraw.state_of

    def counting(*args):
        states.append(args)
        return real(*args)

    with scene_context(_scene(), size=(96, 96), drawing={'meshPool': True, 'materialPool': True, 'drawRuns': True},
                       environment=ENVIRONMENT) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        monkeypatch.setattr(shapedraw, 'state_of', counting)
        for _ in range(3):
            context.OnDraw(force=1)
    assert states == []


def test_a_frame_that_changes_nothing_forms_its_runs_from_the_keys_it_held(core, monkeypatch):
    keyed = []
    real = drawruns.make_run_key
    with scene_context(_scene(), size=(96, 96), drawing={'meshPool': True, 'materialPool': True, 'drawRuns': True},
                       environment=ENVIRONMENT) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        monkeypatch.setattr(drawruns, 'make_run_key', lambda row: keyed.append(row) or real(row))
        context.OnDraw(force=1)
    assert keyed == []


def test_a_frame_with_the_keys_of_the_frame_before_forms_the_runs_it_formed_then(core, monkeypatch):
    formed = []
    real = drawruns.runs_of
    scene = _scene()
    with scene_context(scene, size=(96, 96), drawing={'meshPool': True, 'materialPool': True, 'drawRuns': True},
                       environment=ENVIRONMENT) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        monkeypatch.setattr(drawruns, 'runs_of', lambda *args, **named: formed.append(args) or real(*args, **named))
        context.OnDraw(force=1)
        assert formed == []
        scene[1].children[0].geometry = _quad(half=0.4)     # not in a pool: it is drawn alone, between two that were run with it
        context.OnDraw(force=1)
        assert len(formed) == 1


def test_a_material_changed_between_frames_is_drawn_changed_from_the_plan_held(core):
    scene = _scene()
    with scene_context(scene, size=(96, 96), drawing={'meshPool': True, 'materialPool': True, 'drawRuns': True}, environment=ENVIRONMENT) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        before = drawn_image(context)
        shape = scene[0].children[0]
        shape.appearance.material.baseColor = (0.1, 0.1, 0.1)
        for _ in range(2):
            context.OnDraw(force=1)
        after = drawn_image(context)
    assert not np.array_equal(before, after)
