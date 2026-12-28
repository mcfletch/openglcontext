"""The picture of a traced scene does not depend on how many frames its shapes and ray structures took to arrive.

The pass makes shapes and ray structures in slices of wall-clock time, so the frame a shape arrives in follows the speed of the machine.  These tests
force the arrival order and compare the settled pictures.
"""
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.device.shapestage import DeviceShapes  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan import acceleration  # noqa: E402 after the skip
from OpenGLContext.passes.device import framedraws, devicepass  # noqa: E402 after the skip
from OpenGLContext.passes.renderpass import device_pass  # noqa: E402 after the skip
from OpenGLContext.passes.temporalaa import TemporalPlan  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Box, DirectionalLight, Fog, NavigationInfo, Shape, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.scenegraph.water import STILL, water_surface  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context, settled_image  # noqa: E402 after the skip

SIZE = (96, 96)
RAYS = dict(reflections={'method': 'rays'}, gi={'method': 'rays'}, occlusion={'method': 'rays'}, shadowing={'method': 'rays'}, quality={'temporalAA': 'taau', 'renderScale': 0.5}, ibl='off')
#: The same with a medium in the air and water on the floor, which hold histories of their own.
WET = dict(RAYS, water={'traced': True}, fog={'enabled': True})


def material(**named):
    return Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.6, 0.4), roughness=0.4, **named))


def box(at, size, **named):
    return Transform(translation=at, children=[Shape(geometry=Box(size=size), appearance=material(**named))])


def scene():
    """A metal floor under a sun, with an opaque box, a box that transmits, a blended box and a second opaque one."""
    return [
        Viewpoint(position=(0, 4, 8), orientation=(1, 0, 0, -math.radians(20))),
        NavigationInfo(headlight=False),
        DirectionalLight(direction=(-1, -1, -0.5), intensity=2.0),
        box((0, -0.1, 0), (12, 0.2, 12), metallic=1.0),
        box((0, 1, 0), (2, 2, 2)),
        box((2, 1, 1), (1, 1, 1), transmission=0.9),
        box((-2, 1, 1), (1, 1, 1), transparency=0.5),
        box((-3, 0.5, -2), (1, 1, 1)),
    ]


@pytest.fixture(autouse=True)
def validating(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)


def wet_scene():
    mesh = water_surface(-6, 6, -6, 6, level=0.2, resolution=17, style=STILL, on_gpu=True)
    return [Fog(color=(0.5, 0.6, 0.7), visibilityRange=40.0), *scene(), Shape(geometry=mesh, appearance=mesh.appearance)]


def opened(wet=False):
    return scene_context(wet_scene() if wet else scene(), size=SIZE, api='vulkan', software=True, **(WET if wet else RAYS))


def needs_rays(context):
    if not context.windowsystem.device.ray_queries:
        pytest.skip('no ray queries')


def one_shape_a_frame(monkeypatch):
    monkeypatch.setattr(DeviceShapes, 'build_budget', lambda self, loading: framedraws.BuildBudget(0.0, 1))


def one_structure_a_frame(monkeypatch):
    monkeypatch.setattr(acceleration.VulkanRayScene, '_out_of_time', lambda self: self._built > 0)


def settled(monkeypatch, *slowed, wet=False):
    """The settled picture of the scene, with the loading ``slowed`` by those given."""
    with monkeypatch.context() as patched:
        for slow in slowed:
            slow(patched)
        with opened(wet) as context:
            needs_rays(context)
            picture = settled_image(context, limit=2000).astype(int)
            assert not list(context.windowsystem.device.messages)
    return picture


@pytest.mark.parametrize('slowed', [(one_shape_a_frame,), (one_structure_a_frame,), (one_shape_a_frame, one_structure_a_frame)],
                         ids=['shapes', 'structures', 'both'])
def test_the_settled_picture_does_not_depend_on_the_order_things_arrive_in(monkeypatch, built_at_once, slowed):
    reference = settled(monkeypatch)
    late = settled(monkeypatch, *slowed)
    assert np.abs(late - reference).max() == 0, 'largest difference %d of 255' % np.abs(late - reference).max()


def test_water_and_a_medium_settle_to_the_same_picture_whatever_arrived_last(monkeypatch, built_at_once):
    reference = settled(monkeypatch, wet=True)
    late = settled(monkeypatch, one_shape_a_frame, one_structure_a_frame, wet=True)
    assert np.abs(late - reference).max() == 0, 'largest difference %d of 255' % np.abs(late - reference).max()


def test_a_frame_that_is_read_back_has_every_ray_structure(monkeypatch):
    """A capture's first frame has all its shapes in the ray scene however long their structures take to make."""
    from OpenGLContext.passes.device import rayrecords

    monkeypatch.setattr(rayrecords, 'BUILD_SECONDS', 0.0)
    monkeypatch.setattr(rayrecords, 'LOADING_BUILD_SECONDS', 0.0)
    with opened() as context:
        needs_rays(context)
        context.captureRun.capturing = True
        drawn_image(context)
        renderer = device_pass(context)
        assert renderer.unmade() == 0
        assert renderer.scene_rays(context.windowsystem.device).scene.pending == 0


def test_a_window_keeps_the_resolve_history_when_the_histories_start_again(monkeypatch):
    one_structure_a_frame(monkeypatch)
    planned = []
    begin = TemporalPlan.begin_frame
    monkeypatch.setattr(TemporalPlan, 'begin_frame', lambda self, *args, **named: planned.append(begin(self, *args, **named)) or planned[-1])
    with opened() as context:
        needs_rays(context)
        monkeypatch.setattr(context.windowsystem, 'offscreen', False, raising=False)
        for _ in range(12):
            drawn_image(context)
    restarted = [plan for plan in planned[1:] if plan.index == 0]
    assert len(restarted) == 1, [plan.index for plan in planned]
    assert restarted[0].history_valid and restarted[0].accumulated > 0
