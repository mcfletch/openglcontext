"""A view whose crowds are drawn from columns keeps its walk of the other shapes while nothing changes (``framedraws.Settled``)."""
import contextlib

import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.renderpass import device_pass  # noqa: E402 after the skip
from OpenGLContext.passes.device.staticstore import StaticStore  # noqa: E402 after the skip
from OpenGLContext.scenegraph.nodepath import NodePath  # noqa: E402 after the skip
from OpenGLContext.testing.scaling import check_scaling  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.helpers import scenes  # noqa: E402 after the skip
from tests.helpers.vulkan_settled_with_crowds import crowd, statics  # noqa: E402 after the skip

pytestmark = pytest.mark.needs_api('vulkan', prefer='software')

SIZE = (64, 64)


def settle(context, frames=6):
    """Frames enough for the store to hold the shapes, the crowd to be recorded and the walk to be kept."""
    for _ in range(frames):
        drawn_image(context)


def test_the_walk_of_a_view_that_draws_a_crowd_from_columns_is_the_one_a_frame_before_made():
    with scene_context([scenes.sun(), *statics(16), *crowd()], size=SIZE, api='vulkan', software=True, ibl='off') as context:
        settle(context)
        drawn_image(context)
        pool = device_pass(context)
        assert pool.report().crowd_groups, 'the spheres are drawn from columns'
        assert len(pool.last_view.stored) == 16
        assert pool.last_view.stored_snapshot is not None


def test_a_figure_that_leaves_the_crowd_is_drawn_by_the_frame_after_it_goes():
    places = crowd()
    with scene_context([scenes.sun(), *statics(16), *places], size=SIZE, api='vulkan', software=True, ibl='off') as context:
        settle(context)
        pool = device_pass(context)
        assert pool.report().crowd_members == 12
        places[3].children[0].appearance.material.diffuseColor = (0.1, 0.9, 0.3)
        settle(context)
        assert pool.last_view.stored_snapshot is not None
        assert pool.report().crowd_members == 12
        places[5].children = []
        settle(context)
        assert pool.report().crowd_members == 11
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
            pool = device_pass(context)
            assert len(pool.last_view.stored) == n and pool.report().crowd_groups

            def run():
                calls.clear()
                drawn_image(context)
                return len(calls)
            return run

        found = check_scaling(prepare, n=16, most=1.5, measure='count')
    assert found.costs[0] >= 0
