"""Shadow casters in a mesh pool drawn with one multi-draw call, reading their light-space modelviews from records"""
from __future__ import annotations

import numpy as np
import pytest

from OpenGLContext.passes import depthruns
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.basenodes import DirectionalLight
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_depth_prepass import _quad
from tests.unit.test_draw_runs_gl import drawruns_available, same_picture

#: The lit pass alone, one directional cascade, and no pre-pass or batching of repeats.
ENVIRONMENT = {'OPENGLCONTEXT_RENDERER': 'pbr', 'OPENGLCONTEXT_DEPTH_PREPASS': '0', 'OPENGLCONTEXT_INSTANCING': '0',
               'OPENGLCONTEXT_SHADOWS': '1', 'OPENGLCONTEXT_SHADOW_CASCADES': '1', 'OPENGLCONTEXT_IBL': 'off'}


@pytest.fixture
def core():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)
    if not drawruns_available():
        pytest.skip('the driver has no gl_DrawID')


def _scene(count=24):
    """Static meshes at distinct places over a ground they cast shadows on, lit by a directional light"""
    looks = [Appearance(material=PhysicalMaterial(baseColor=colour, roughness=0.6))
             for colour in ((0.8, 0.3, 0.2), (0.2, 0.7, 0.3), (0.3, 0.4, 0.9))]
    children = []
    for index in range(count):
        mesh = _quad(half=0.3)
        mesh.static = True
        children.append(basenodes.Transform(
            translation=(-3.0 + 0.7 * (index % 9), -1.4 + 1.0 * (index // 9), -0.3 * (index % 3)),
            scale=(1.0 + 0.05 * index, 1.0, 1.0),
            children=[basenodes.Shape(geometry=mesh, appearance=looks[index % 3])]))
    ground = _quad(half=8.0)
    ground.static = True
    children.append(basenodes.Transform(translation=(0.0, 0.0, -2.0), children=[
        basenodes.Shape(geometry=ground, appearance=Appearance(material=PhysicalMaterial(baseColor=(0.7, 0.7, 0.7), roughness=0.9)))]))
    children.append(DirectionalLight(direction=(0.3, -0.2, -1.0), intensity=2.0))
    return children


def _frame(monkeypatch, runs, count=24):
    """The image of the scene and the casters drawn from records in each shadow pass of its frames"""
    drawn = []
    real = depthruns.draw_depth_runs

    def counting(owner, shader, program, casters, modelviews):
        left = real(owner, shader, program, casters, modelviews)
        drawn.append(len(casters) - len(left))
        return left

    with monkeypatch.context() as patched:
        patched.setattr(depthruns, 'draw_depth_runs', counting)
        with scene_context(_scene(count), size=(96, 96), drawing={'meshPool': True, 'materialPool': True, 'drawRuns': runs},
                           environment=ENVIRONMENT) as context:
            for _ in range(3):
                context.OnDraw(force=1)
            image = drawn_image(context)
    return image, list(drawn)


def test_casters_in_a_pool_are_drawn_from_records_in_a_shadow_pass(core, monkeypatch):
    _image, drawn = _frame(monkeypatch, runs=True)
    assert max(drawn, default=0) >= 16


def test_a_scene_with_its_shadows_drawn_from_records_is_the_scene_drawn_a_caster_at_a_time(core, monkeypatch):
    singly, none = _frame(monkeypatch, runs=False)
    runs, drawn = _frame(monkeypatch, runs=True)
    assert max(none, default=0) == 0
    assert drawn
    assert (singly.max(axis=2) < 40).sum() > 20, 'the scene has no shadow, so the frames show nothing of the depth pass'
    assert same_picture(runs, singly)


def test_the_casters_not_in_a_pool_are_drawn_as_they_are_alone(core, monkeypatch):
    singly, _ = _frame(monkeypatch, runs=False, count=2)
    runs, drawn = _frame(monkeypatch, runs=True, count=2)
    assert max(drawn, default=0) == 0
    assert same_picture(runs, singly)
