"""A mirror nothing of which is seen is drawn no view of the scene on a device with occlusion queries (``api='vulkan'``)."""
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


def screen(x):
    """A wall in front of the mirror, moved to ``x``."""
    return scenes.crate((x, 0.5, 4.0), (0.4, 0.4, 0.4), size=(12.0, 10.0, 0.2))


def mirror_views(context):
    return len(webgpu_pass(context).prepare(context).generated_plans)


def test_a_mirror_behind_a_wall_is_drawn_no_view_until_it_is_seen_again():
    wall = screen(0.0)
    children = [*scenes.a_mirror_on_the_wall(), wall]
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(12):
            drawn_image(context)
        assert not any(mirror_views(context) for _ in range(4))
        wall.translation = (40.0, 0.5, 4.0)
        for _ in range(12):
            shown = drawn_image(context)
        assert any(mirror_views(context) for _ in range(4))
        assert not context.windowsystem.device.messages
    with scene_context([*scenes.a_mirror_on_the_wall()], size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(12):
            alone = drawn_image(context)
    assert np.abs(shown.astype(int) - alone.astype(int)).mean() < 1.0


def test_a_mirror_in_view_keeps_its_view():
    with scene_context(scenes.a_mirror_on_the_wall(), size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(12):
            drawn_image(context)
        assert any(mirror_views(context) for _ in range(8))


@pytest.mark.parametrize('rays', ['1', '0'])
def test_a_mirror_view_traces_shadows_unless_the_setting_says_not(monkeypatch, rays):
    from OpenGLContext import renderoptions
    from OpenGLContext.passes.devicepipelines import DevicePipelines

    monkeypatch.setenv('OPENGLCONTEXT_MIRROR_RAYS', rays)
    renderoptions.reset_env_cache()
    seen = []
    original = DevicePipelines.encode

    def encode(self, device, encoder, draws, slot, reads, state, **named):
        if state.hdr and reads.atlas is not None:
            seen.append(state.traced)
        return original(self, device, encoder, draws, slot, reads, state, **named)

    monkeypatch.setattr(DevicePipelines, 'encode', encode)
    with scene_context(scenes.a_mirror_on_the_wall(), size=SIZE, api='vulkan', software=True, ibl='off', shadowing={'method': 'rays'}) as context:
        for _ in range(8):
            drawn_image(context)
        if not context.windowsystem.device.ray_queries:
            pytest.skip('no ray queries')
        assert seen and set(seen) == {rays == '1'}
        assert webgpu_pass(context).report().traced
