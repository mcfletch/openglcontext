"""A run of shapes planned for drawing from records is planned once while nothing it was made from changes

``plan_run`` asks each shape of a run for its draw and works out its level of detail, program and fit. A run
of the same shapes under the same state is answered with the plan the frame before made, so a still scene
pays a comparison of its shapes and no question of any of them. Each input of the plan is edited in turn
and the next frame asks again.
"""
import numpy as np
import pytest

from OpenGLContext.passes import shapedraw
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context


def _box(x, material=None):
    return basenodes.Transform(translation=(x, 0.0, 0.0), children=[basenodes.Shape(
        geometry=basenodes.Box(size=(0.6 + 0.07 * (x % 5), 0.8, 0.8)),
        appearance=Appearance(material=material or PhysicalMaterial(baseColor=(0.6, 0.3, 0.2), metallic=0.0, roughness=0.8)))])


def _scene(count=4):
    eye = basenodes.Viewpoint(position=(0.0, 0.0, 12.0))
    light = basenodes.DirectionalLight(direction=(0.3, -0.6, -0.7), intensity=1.5)
    return [eye, light, *[_box(float(x) - count / 2.0) for x in range(count)]]


class Asked:
    """The questions ``plan_run`` puts to the shapes of a run, counted through ``draw_of``"""

    def __init__(self, monkeypatch):
        self.calls = 0
        inner = shapedraw.draw_of

        def counted(mode, shape, make):
            self.calls += 1
            return inner(mode, shape, make)
        monkeypatch.setattr(shapedraw, 'draw_of', counted)

    def frame(self, context):
        self.calls = 0
        context.OnDraw(force=1)
        return self.calls


@pytest.fixture(params=['auto', 'none'], ids=['variants', 'one-program'])
def settled(request, monkeypatch):
    with scene_context(_scene(), size=(96, 96), shaderFeatures=request.param, instancing=False) as context:
        asked = Asked(monkeypatch)
        for _ in range(4):
            context.OnDraw(force=1)
        yield context, asked


class TestAStillSceneIsPlannedOnce:
    def test_the_shapes_are_not_asked_again(self, settled):
        context, asked = settled
        assert asked.frame(context) == 0
        assert asked.frame(context) == 0

    def test_the_frame_is_the_one_drawn_with_each_shape_asked(self, settled):
        context, asked = settled
        first = np.asarray(drawn_image(context))
        again = np.asarray(drawn_image(context))
        assert np.array_equal(first, again)
        assert first.std() > 5, 'nothing is drawn'


class TestEachInputOfThePlan:
    def test_a_field_of_a_material_asks_again(self, settled):
        context, asked = settled
        shape = context.getSceneGraph().children[2].children[0]
        shape.appearance.material.roughness = 0.3
        assert asked.frame(context) > 0
        assert asked.frame(context) == 0

    def test_a_shape_added_asks_again(self, settled):
        context, asked = settled
        scene = context.getSceneGraph()
        scene.children = [*scene.children, _box(9.0)]
        assert asked.frame(context) > 0
        assert asked.frame(context) == 0

    def test_a_shape_removed_asks_again(self, settled):
        context, asked = settled
        scene = context.getSceneGraph()
        scene.children = scene.children[:-1]
        assert asked.frame(context) > 0
        assert asked.frame(context) == 0

    def test_a_placement_that_turns_the_triangles_inside_out_asks_again(self, settled):
        context, asked = settled
        transform = context.getSceneGraph().children[2]
        transform.scale = (-1.0, 1.0, 1.0)
        assert asked.frame(context) > 0
        assert asked.frame(context) == 0

    def test_a_shape_that_only_moves_is_not_asked_again(self, settled):
        context, asked = settled
        transform = context.getSceneGraph().children[2]
        transform.translation = (-3.0, 0.5, 0.0)
        assert asked.frame(context) == 0


class TestTheLevelOfDetail:
    @staticmethod
    def _sphere_scene():
        eye = basenodes.Viewpoint(position=(0.0, 0.0, 10.0))
        light = basenodes.DirectionalLight(direction=(0.3, -0.6, -0.7), intensity=1.5)
        sphere = basenodes.Transform(translation=(0.0, 0.0, 0.0), children=[basenodes.Shape(
            geometry=basenodes.Sphere(radius=1.0),
            appearance=Appearance(material=PhysicalMaterial(baseColor=(0.6, 0.3, 0.2), metallic=0.0, roughness=0.8)))])
        return [eye, light, sphere]

    def test_a_shape_that_stays_at_its_level_is_not_asked_again(self, monkeypatch):
        with scene_context(self._sphere_scene(), size=(96, 96)) as context:
            asked = Asked(monkeypatch)
            for _ in range(4):
                context.OnDraw(force=1)
            transform = context.getSceneGraph().children[2]
            transform.translation = (0.1, 0.0, 0.0)
            assert asked.frame(context) == 0

    def test_a_shape_that_changes_level_is_planned_again(self, monkeypatch):
        with scene_context(self._sphere_scene(), size=(96, 96)) as context:
            asked = Asked(monkeypatch)
            for _ in range(4):
                context.OnDraw(force=1)
            transform = context.getSceneGraph().children[2]
            transform.translation = (0.0, 0.0, -400.0)
            assert asked.frame(context) > 0
            assert asked.frame(context) == 0


def test_the_plans_are_let_go_with_the_pass(monkeypatch):
    with scene_context(_scene(), size=(96, 96)) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        from OpenGLContext.passes import renderpass
        flat = renderpass.current_pass()
        assert flat._runPlans
        flat.disposeResources()
        assert not getattr(flat, '_runPlans', None)
