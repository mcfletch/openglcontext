"""A population of the roster's figures drawn: two frames of an animated figure differ, a frozen one does not, and a still scene's frames make nothing.

The Vulkan tests draw on whichever device the machine has (a software one is enough); the still-frame test counts GL calls.
"""
import math

import numpy as np
import pytest

from OpenGLContext.bin.showcase.assets import figures
from OpenGLContext.character import CharacterModel
from OpenGLContext.character.animationlod import AnimationLOD, PoseSchedule, ViewCone
from OpenGLContext.character.population import Population
from OpenGLContext.loaders.gltf import load_gltf, parse_gltf
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import vulkan_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from OpenGLContext.testing.stillframe import check_still_frame

pytestmark = pytest.mark.skipif(not figures.present(), reason='the roster of figures is not generated')

EYE = (0.0, 1.5, 3.0)
SIZE = (160, 120)


def _two_figures(near_x=-1.0, far_x=1.0):
    """A figure 4 m from the eye and another 14 m from it, each in its own transform, under a sun."""
    name = figures.present()[0].name
    document = parse_gltf(figures.figure_path(name))
    nodes, models = [], []
    for x, z in ((near_x, -1.0), (far_x, -11.0)):
        model = CharacterModel(load_gltf(document=document))
        node = basenodes.Transform(translation=(x, 0.0, z), rotation=(0.0, 1.0, 0.0, math.pi), children=[model.group])
        nodes.append(node)
        models.append(model)
    floor = basenodes.Shape(geometry=basenodes.Box(size=(40.0, 0.1, 40.0)), appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(0.6, 0.6, 0.6))))
    children = [basenodes.DirectionalLight(direction=(-0.3, -1.0, -0.4), intensity=3.0), floor, basenodes.Viewpoint(position=EYE, orientation=(0.0, 1.0, 0.0, 0.0), fieldOfView=0.9), *nodes]
    return children, nodes, models


def _population(nodes, models, bands):
    population = Population(lod=AnimationLOD(bands=bands, margin=0.0), schedule=PoseSchedule(seed=1))
    for model, node in zip(models, nodes, strict=True):
        population.add_idle(model, node, 'Idle_Loop')
    return population


@pytest.fixture
def available():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)


def _columns(picture):
    """The share of each half of the picture, near figure at the left and far at the right, as two crops."""
    width = picture.shape[1]
    return picture[:, :width // 2].astype('f8'), picture[:, width // 2:].astype('f8')


def test_an_animated_figure_is_drawn_differently_two_frames_on_and_a_frozen_one_is_drawn_the_same(available):
    children, nodes, models = _two_figures()
    population = _population(nodes, models, bands=((8.0, 0.0),))
    view = ViewCone.from_camera(EYE, (0.0, 0.0, -1.0), (0.0, 1.0, 0.0), 0.9, SIZE[0] / SIZE[1])
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', temporalAA='off') as context:
        for _ in range(3):
            population.update(0.0, EYE, view, mode=context)
            drawn_image(context)
        first = drawn_image(context)
        assert population.update(0.4, EYE, view, mode=context) == 1, 'only the near figure is posed'
        second = drawn_image(context)
        near_a, far_a = _columns(first)
        near_b, far_b = _columns(second)
        assert np.abs(near_a - near_b).max() > 30.0, 'the near figure moved'
        assert np.array_equal(far_a, far_b), 'the frozen figure did not change a pixel'
        assert not context.windowsystem.device.messages


def test_a_frozen_figure_is_posed_again_when_the_eye_comes_near(available):
    children, nodes, models = _two_figures()
    population = _population(nodes, models, bands=((8.0, 0.0),))
    view = ViewCone.from_camera(EYE, (0.0, 0.0, -1.0), (0.0, 1.0, 0.0), 0.9, SIZE[0] / SIZE[1])
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', temporalAA='off') as context:
        for _ in range(3):
            population.update(0.0, EYE, view, mode=context)
            drawn_image(context)
        before = _columns(drawn_image(context))[1]
        near = (0.0, 1.5, -6.0)
        population.update(0.5, near, view, mode=context)
        after = _columns(drawn_image(context))[1]
        assert np.abs(before - after).max() > 30.0


def _gl_context_of(population_parts):
    children, nodes, models = population_parts
    return scene_context(children, size=SIZE, ibl='off')


def test_a_population_none_of_whose_figures_is_due_makes_nothing_in_a_still_frame():
    children, nodes, models = _two_figures()
    population = _population(nodes, models, bands=((1.0, 0.0),))
    view = ViewCone.from_camera(EYE, (0.0, 0.0, -1.0), (0.0, 1.0, 0.0), 0.9, SIZE[0] / SIZE[1])
    with scene_context(children, size=SIZE, ibl='off') as context:
        population.update(0.0, EYE, view, mode=context)

        def frame():
            population.update(1 / 60.0, EYE, view, mode=context)
            context.OnDraw(force=1)
        work = check_still_frame(frame, warmup=4)
    assert work.allocations == work.uploads == work.compiles == 0


def test_an_animated_population_makes_no_object_and_compiles_nothing_in_a_frame_and_fills_only_poses():
    children, nodes, models = _two_figures()
    population = _population(nodes, models, bands=((20.0, 0.0),))
    view = ViewCone.from_camera(EYE, (0.0, 0.0, -1.0), (0.0, 1.0, 0.0), 0.9, SIZE[0] / SIZE[1])
    meshes = sum(len(skin.meshes) for model in models for skin, *_ in model.mixer._skin_plans)
    with scene_context(children, size=SIZE, ibl='off') as context:
        population.update(0.0, EYE, view, mode=context)

        def frame():
            population.update(1 / 60.0, EYE, view, mode=context)
            context.OnDraw(force=1)
        work = check_still_frame(frame, warmup=4, uploads=meshes * 2)
    assert work.allocations == 0 and work.compiles == 0
