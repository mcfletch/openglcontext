"""A pass over the targets an earlier pass drew to is begun with that pass's ``VkRenderingInfo``."""
import gc
import weakref

import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan.device import VulkanDevice  # noqa: E402 after the skip
from OpenGLContext.render.device import TextureFormat, TextureUsage  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import software_unavailable  # noqa: E402 after the skip


@pytest.fixture
def device():
    reason = software_unavailable('vulkan')
    if reason:
        pytest.skip(reason)
    made = VulkanDevice.create('software', validation=True)
    yield made
    made.close()
    assert not made.messages


def target(device, format=TextureFormat.RGBA8_UNORM):
    return device.create_texture(16, 16, format, TextureUsage.RENDER | TextureUsage.SAMPLED)


def begun(device, *given, **named):
    """The info the pass over ``given`` began with, found by asking the device what it makes of the same targets."""
    frame = device.begin_frame()
    before = dict(device._rendering_infos)
    with frame.render_pass(*given, **named):
        pass
    device.submit(frame)
    return [info for key, info in device._rendering_infos.items() if before.get(key) is not info]


def test_a_pass_over_the_same_targets_is_begun_with_the_same_info(device):
    colour, depth = target(device), target(device, TextureFormat.DEPTH32_FLOAT)
    first = begun(device, colour, depth)
    assert len(first) == 1
    assert begun(device, colour, depth) == []
    assert len(device._rendering_infos) == 1


def test_a_pass_that_clears_otherwise_or_draws_to_another_target_has_an_info_of_its_own(device):
    colour, other, depth = target(device), target(device), target(device, TextureFormat.DEPTH32_FLOAT)
    begun(device, colour, depth, clear=(0.0, 0.0, 0.0, 1.0))
    assert len(begun(device, colour, depth, clear=(1.0, 0.0, 0.0, 1.0))) == 1
    assert len(begun(device, colour, depth, clear=(0.0, 0.0, 0.0, 1.0), keep_depth=True)) == 1
    assert len(begun(device, other, depth, clear=(0.0, 0.0, 0.0, 1.0))) == 1
    assert len(begun(device, colour, None, clear=(0.0, 0.0, 0.0, 1.0))) == 1
    assert len(device._rendering_infos) == 5


def test_the_infos_do_not_keep_a_texture_the_program_has_let_go_of(device):
    colour = target(device)
    begun(device, colour)
    held = weakref.ref(colour)
    del colour
    device.wait_idle()
    device.timeline.wait_for_frames(0)
    gc.collect()
    assert held() is None
