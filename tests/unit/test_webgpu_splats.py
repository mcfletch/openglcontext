"""Gaussian splats on WebGPU: the order they are drawn in, the buffers a draw of each view has, and what a set that is empty or switched off does."""
import numpy as np
import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_layer_scenes as scenes

SIZE = (64, 64)


@pytest.fixture(autouse=True)
def webgpu_is_available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def drawer_of(context, node):
    return context.drawingPass().layer_nodes.drawers[node]


def indices(device, order, count):
    return np.frombuffer(bytes(device.wgpu.queue.read_buffer(order.buffer.wgpu, 0, 4 * count)), np.uint32)


def cloud_scene(cloud):
    return [scenes.splat_view(), cloud]


class TestTheOrder:
    def test_the_splats_are_drawn_farthest_first(self):
        cloud = scenes.splat_cloud(count=60)
        with scene_context(cloud_scene(cloud), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            drawer = drawer_of(context, cloud)
            order = indices(context.windowsystem.device, drawer._orders[0], 60)
        camera = np.array([0.0, 0.5, 7.0])
        distance = np.linalg.norm(cloud.positions - camera, axis=1)[order]
        assert (np.diff(distance) <= 1e-4).all()

    def test_a_view_that_has_not_moved_keeps_its_order_buffer(self):
        cloud = scenes.splat_cloud(count=60)
        with scene_context(cloud_scene(cloud), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            drawer = drawer_of(context, cloud)
            first = list(drawer._orders)
            for _ in range(3):
                drawn_image(context)
        assert drawer._orders == first and len(first) == 1
        assert drawer._orders[0].keeper.sorts == 1

    def test_two_views_of_one_frame_have_buffers_of_their_own(self):
        cloud = scenes.splat_cloud(count=60)
        with scene_context(cloud_scene(cloud), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            drawer = drawer_of(context, cloud)
            packed = cloud.splats()
            frame = type('Frame', (), {'serial': 10_000})()
            near = drawer.order(packed, np.eye(4), True, frame)
            moved = np.eye(4)
            moved[3, 0] = 30.0
            far = drawer.order(packed, moved, True, frame)
        assert near is not far

    def test_moving_the_camera_a_long_way_sorts_again(self):
        cloud = scenes.splat_cloud(count=60)
        with scene_context(cloud_scene(cloud), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            drawer = drawer_of(context, cloud)
            sorts = drawer._orders[0].keeper.sorts
            context.getViewPlatform().position = (4.0, 0.5, -7.0)
            drawn_image(context)
        assert sum(held.keeper.sorts for held in drawer._orders) > sorts

    def test_new_splats_make_new_buffers(self):
        cloud = scenes.splat_cloud(count=60)
        with scene_context(cloud_scene(cloud), size=SIZE, api='webgpu', ibl='off') as context:
            first = drawn_image(context)
            drawer = drawer_of(context, cloud)
            before = drawer._geometry
            cloud.opacities = cloud.opacities * 0.2
            second = drawn_image(context)
        assert drawer._geometry is not before
        assert (first != second).any()


class TestAnUnusualSet:
    def test_a_set_with_no_splats_draws_nothing(self):
        from OpenGLContext.scenegraph.gaussiansplats import GaussianSplats

        bare = cloud_scene(basenodes.Shape())
        with scene_context(cloud_scene(GaussianSplats()), size=SIZE, api='webgpu', ibl='off') as context:
            empty = drawn_image(context)
        with scene_context(bare, size=SIZE, api='webgpu', ibl='off') as context:
            assert (empty == drawn_image(context)).all()

    def test_a_node_that_is_switched_off_draws_nothing(self):
        cloud = scenes.splat_cloud(count=60)
        cloud.drawn = False
        with scene_context(cloud_scene(cloud), size=SIZE, api='webgpu', ibl='off') as context:
            off = drawn_image(context)
        with scene_context(cloud_scene(basenodes.Shape()), size=SIZE, api='webgpu', ibl='off') as context:
            assert (off == drawn_image(context)).all()

    def test_a_device_that_holds_fewer_splats_draws_the_first_of_them(self):
        cloud = scenes.splat_cloud(count=60)
        with scene_context(cloud_scene(cloud), size=SIZE, api='webgpu', ibl='off') as context:
            device = context.windowsystem.device
            device.storage_limit = 16 * 3 * 10
            drawn_image(context)
            assert drawer_of(context, cloud)._count == 10

    def test_splats_behind_a_box_are_hidden_by_it(self):
        cloud = scenes.splat_cloud(count=40, spread=0.3)
        box = scenes.lit(basenodes.Box(size=(4, 4, 0.2)), (0.2, 0.2, 0.9))
        front = basenodes.Transform(translation=(0, 0, 2), children=[box])
        behind = basenodes.Transform(translation=(0, 0, -2), children=[cloud])
        with scene_context([scenes.splat_view(), scenes.sun(), front, behind], size=SIZE, api='webgpu', ibl='off') as context:
            hidden = drawn_image(context)
        with scene_context([scenes.splat_view(), scenes.sun(), front], size=SIZE, api='webgpu', ibl='off') as context:
            assert (hidden == drawn_image(context)).all()


class TestPicking:
    """A cloud with ``pointerEvents`` is picked on its cores, as GL picks it."""

    POINTS = [(x, y) for y in (30, 40, 48, 56, 66) for x in (30, 40, 48, 56, 66)]

    def scene(self, **named):
        return [scenes.splat_view(), scenes.splat_cloud(count=400, **named)]

    def test_the_picks_match_desktop_gl(self):
        from OpenGLContext.testing.glcontext import api_unavailable as unavailable
        from tests.unit.webgpu_picks import picked

        if unavailable('gl'):
            pytest.skip('no desktop GL')
        desktop = picked('gl', self.scene(pointerEvents=True), self.POINTS)
        webgpu = picked('webgpu', self.scene(pointerEvents=True), self.POINTS)
        assert any(index is not None for index, _depth in desktop.values()), 'the cloud has cores to pick'
        for point in self.POINTS:
            assert webgpu[point][0] == desktop[point][0], 'the node at %s' % (point,)
            assert webgpu[point][1] == pytest.approx(desktop[point][1], abs=1e-4), 'the depth at %s' % (point,)

    def test_a_cloud_without_pointer_events_is_passed_through(self):
        from tests.unit.webgpu_picks import picked

        found = picked('webgpu', self.scene(pointerEvents=False), self.POINTS)
        assert all(index is None for index, _depth in found.values())

    def test_a_box_in_front_of_the_cloud_is_picked(self):
        from OpenGLContext.scenegraph import basenodes
        from tests.unit.webgpu_picks import picked

        box = scenes.lit(basenodes.Box(size=(8.0, 8.0, 0.2)), (0.6, 0.6, 0.3))
        front = basenodes.Transform(translation=(0, 0, 4.0), children=[box])
        children = [scenes.splat_view(), scenes.sun(), scenes.splat_cloud(count=400, pointerEvents=True), front]
        found = picked('webgpu', children, [(48, 48)])
        assert found[(48, 48)][0] is not None and found[(48, 48)][0] != 2
