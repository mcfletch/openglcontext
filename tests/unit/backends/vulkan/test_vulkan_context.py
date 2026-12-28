"""An ``api='vulkan'`` context: the window system it opens, the pass that draws it and the frame it reads back.

Runs with the validation layer watching, on lavapipe or a GPU as
``OPENGLCONTEXT_VULKAN_ADAPTER`` and ``LIBGL_ALWAYS_SOFTWARE`` choose; skipped
where there is no Vulkan device or no ``OpenGL.vk``.
"""

import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext import renderoptions  # noqa: E402 after the skip
from OpenGLContext.context import Context  # noqa: E402 after the skip
from OpenGLContext.passes.device.devicepass import DevicePass  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Background, Box, DirectionalLight, Material, NavigationInfo, Shape, Transform, Viewpoint,
    sceneGraph,
)
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip

SIZE = 64


def scene():
    return sceneGraph(children=[
        Viewpoint(position=(0.0, 0.0, 6.0)),
        NavigationInfo(headlight=False),
        Background(skyColor=[(0.0, 0.0, 1.0)]),
        DirectionalLight(direction=(0.0, 0.0, -1.0)),
        Transform(children=[Shape(
            geometry=Box(size=(2.0, 2.0, 2.0)),
            appearance=Appearance(material=Material(diffuseColor=(1.0, 0.0, 0.0))))]),
    ])


@pytest.fixture
def context(monkeypatch):
    reason = vulkan_unavailable()
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')
    renderoptions.reset_env_cache()
    made = Context(api='vulkan', windowsystem='vulkan', size=(SIZE, SIZE))
    yield made
    messages = made.windowsystem.device.messages
    made.releaseWindow()
    renderoptions.reset_env_cache()
    assert not messages


def test_it_opens_the_vulkan_window_system_with_no_gl(context):
    assert context.windowsystem.name == 'vulkan'
    assert context.contextDefinition.api == 'vulkan'
    assert context.contextDefinition.profile == 'core'
    assert context.windowsystem.drawsWithGL is False


def test_a_scenegraph_is_drawn_by_the_device_pass(context):
    context.sg = scene()
    context.OnDraw(force=1)
    context.OnDraw(force=1)
    picture = context.windowsystem.readFrame().astype(int)
    red, green, blue = picture[SIZE // 2, SIZE // 2]
    assert red > 120 and green < 80 and blue < 80
    assert tuple(picture[2, 2]) == (0, 0, 255)
    assert type(context.backend.drawing_pass(context)) is DevicePass


def test_a_context_that_has_drawn_nothing_has_no_pass_until_one_is_asked_for(context):
    assert context.backend.drawing_pass(context, create=False) is None
    made = context.backend.drawing_pass(context)
    assert context.backend.drawing_pass(context, create=False) is made


def test_each_frame_is_presented(context):
    presented = []
    present = context.presentFrame
    context.presentFrame = lambda *args, **kwargs: (presented.append(1), present(*args, **kwargs))[1]
    context.sg = scene()
    context.OnDraw(force=1)
    assert presented == [1]


def test_a_scene_with_no_light_gets_a_headlight(context):
    context.sg = sceneGraph(children=[
        Viewpoint(position=(0.0, 0.0, 6.0)),
        Shape(geometry=Box(), appearance=Appearance(material=Material(diffuseColor=(0.0, 1.0, 0.0))))])
    context.OnDraw(force=1)
    assert context.windowsystem.readFrame()[SIZE // 2, SIZE // 2, 1] > 100


def test_a_resize_draws_at_the_new_size(context):
    context.sg = scene()
    context.OnResize(40, 20)
    context.OnDraw(force=1)
    assert context.windowsystem.readFrame().shape == (20, 40, 3)
