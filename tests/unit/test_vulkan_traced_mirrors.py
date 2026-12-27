"""A mirror on a device that traces its reflections (``reflections.method='rays'``) is reflected by the trace, and drawn no view of the scene."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_mirror_scenes as scenes  # noqa: E402 after the skip

SIZE = (96, 96)


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def drawn(frames=8, **definition):
    """The last picture of ``frames`` of the mirror on the wall, and the mirror views each of the frames after it plans."""
    with scene_context(scenes.a_mirror_on_the_wall(), size=SIZE, api='vulkan', software=True, ibl='off', **definition) as context:
        if definition.get('reflections', {}).get('method') == 'rays' and not context.windowsystem.device.ray_queries:
            pytest.skip('no ray queries')
        for _ in range(frames):
            image = drawn_image(context)
        views = [len(webgpu_pass(context).prepare(context).generated_plans) for _ in range(4)]
        assert not context.windowsystem.device.messages
    return image.astype(int), views


def test_a_mirror_whose_reflection_is_traced_is_drawn_no_view():
    _image, views = drawn(reflections={'method': 'rays'})
    assert not any(views)


def test_a_mirror_whose_reflection_is_traced_shows_the_reflection():
    traced, _views = drawn(reflections={'method': 'rays'})
    without, _views = drawn(planarReflections=False)
    assert np.abs(traced - without).max() > 40


def test_a_mirror_on_a_device_that_traces_nothing_keeps_its_view():
    _image, views = drawn()
    assert any(views)


def test_a_mirror_is_given_its_view_again_once_reflections_are_no_longer_traced():
    with scene_context(scenes.a_mirror_on_the_wall(), size=SIZE, api='vulkan', software=True, ibl='off', reflections={'method': 'rays'}) as context:
        if not context.windowsystem.device.ray_queries:
            pytest.skip('no ray queries')
        for _ in range(4):
            drawn_image(context)
        assert not any(len(webgpu_pass(context).prepare(context).generated_plans) for _ in range(2))
        context.contextDefinition.reflections.method = 'off'
        for _ in range(4):
            drawn_image(context)
        assert any(len(webgpu_pass(context).prepare(context).generated_plans) for _ in range(4))
