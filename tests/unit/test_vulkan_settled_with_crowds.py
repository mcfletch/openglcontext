"""A view whose crowds are drawn from columns keeps its walk of the other shapes while nothing changes (``webgpupass._Settled``)."""
import contextlib

import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.passes.webgpustore import StaticStore  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.nodepath import NodePath  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scaling import check_scaling  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip
from tests.unit.test_webgpu_mesh_pool import triangle  # noqa: E402 after the skip

SIZE = (64, 64)


@pytest.fixture(autouse=True)
def available():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)


def statics(count, columns=8):
    """``count`` static triangles in two materials, each under a transform of its own."""
    shared = [basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.3 + 0.4 * n, 0.2), roughness=0.9, metallic=0.0)) for n in range(2)]
    return [basenodes.Transform(translation=(-3.0 + 0.4 * (n % columns), -2.5 + 0.4 * (n // columns), 0.0),
                                children=[basenodes.Shape(geometry=triangle(0.0, 0.0, 0.3), appearance=shared[n % 2])])
            for n in range(count)]


def crowd(count=12):
    """``count`` spheres of one radius, each in a place and a colour of its own: drawn as one instanced group."""
    shapes = [scenes.lit(basenodes.Sphere(radius=0.2), scenes.tint(index, count)) for index in range(count)]
    return [basenodes.Transform(translation=(index * 0.5 - 3.0, 2.0, 0.0), children=[shape]) for index, shape in enumerate(shapes)]


def settle(context, frames=6):
    """Frames enough for the store to hold the shapes, the crowd to be recorded and the walk to be kept."""
    for _ in range(frames):
        drawn_image(context)


def test_the_walk_of_a_view_that_draws_a_crowd_from_columns_is_the_one_a_frame_before_made():
    with scene_context([scenes.sun(), *statics(16), *crowd()], size=SIZE, api='vulkan', software=True, ibl='off') as context:
        settle(context)
        drawn_image(context)
        pool = webgpu_pass(context)
        assert pool._crowd_rows.groups, 'the spheres are drawn from columns'
        assert len(pool.last_view.stored) == 16
        assert pool.last_view.stored_snapshot is not None


def test_a_figure_that_leaves_the_crowd_is_drawn_by_the_frame_after_it_goes():
    places = crowd()
    with scene_context([scenes.sun(), *statics(16), *places], size=SIZE, api='vulkan', software=True, ibl='off') as context:
        settle(context)
        pool = webgpu_pass(context)
        assert len(pool._crowd_rows.members) == 12
        places[3].children[0].appearance.material.diffuseColor = (0.1, 0.9, 0.3)
        settle(context)
        assert pool.last_view.stored_snapshot is not None
        assert len(pool._crowd_rows.members) == 12
        places[5].children = []
        settle(context)
        assert len(pool._crowd_rows.members) == 11
        assert len(pool.last_view.stored) == 16


def test_the_work_of_a_still_frame_does_not_grow_with_the_shapes_that_stand_still_beside_a_crowd(monkeypatch):
    """Counted are the asks a frame makes of the store for a shape and of a path for its matrix."""
    calls = []
    find, original = StaticStore.find, NodePath.transformMatrix
    monkeypatch.setattr(StaticStore, 'find', lambda self, shape, at=None: calls.append(1) or find(self, shape, at))
    monkeypatch.setattr(NodePath, 'transformMatrix', lambda self, *given, **named: calls.append(1) or original(self, *given, **named))
    with contextlib.ExitStack() as stack:
        def prepare(n):
            context = stack.enter_context(scene_context([scenes.sun(), *statics(n), *crowd()], size=SIZE, api='vulkan', software=True, ibl='off'))
            settle(context)
            pool = webgpu_pass(context)
            assert len(pool.last_view.stored) == n and pool._crowd_rows.groups

            def run():
                calls.clear()
                drawn_image(context)
                return len(calls)
            return run

        found = check_scaling(prepare, n=16, most=1.5, measure='count')
    assert found.costs[0] >= 0
