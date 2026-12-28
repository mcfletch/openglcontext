"""The bind groups a pass keeps for the textures it is given (``RecentGroups``), and that the glass passes let old ones go."""
import gc
import weakref

import pytest

from OpenGLContext.passes.device.recentgroups import KEPT_USES, RecentGroups


class Held:
    """What a group is made for and holds, as a bind group holds its textures."""


def test_a_group_asked_for_again_is_the_one_made():
    groups, made = RecentGroups(), []
    for _ in range(100):
        for key in ('first', 'second'):
            groups.get(key, lambda key=key: made.append(key) or key)
    assert made == ['first', 'second']


def test_a_group_no_longer_asked_for_is_let_go():
    groups, old, new = RecentGroups(), Held(), Held()
    gone = weakref.ref(old)
    groups.get(old, lambda held=old: held)
    del old
    for _ in range(KEPT_USES + 1):
        groups.get(new, lambda: new)
    gc.collect()
    assert gone() is None


def test_clear_lets_every_group_go():
    groups, made = RecentGroups(), []
    groups.get('key', lambda: made.append(1) or 1)
    groups.clear()
    groups.get('key', lambda: made.append(1) or 1)
    assert len(made) == 2


@pytest.mark.parametrize('call', ['copy_to', 'record'])
def test_a_backdrop_holds_no_picture_it_was_given_long_ago(open_vulkan_device, call):
    """A viewer that goes from scene to scene makes the pictures of its passes again: 67 MB each at 3840 by 2160."""
    pytest.importorskip('OpenGL.vk')
    from OpenGLContext.passes.device.glassdraws import Backdrop
    from OpenGLContext.render.device import TextureFormat, TextureUsage

    usage = TextureUsage.RENDER | TextureUsage.SAMPLED
    with open_vulkan_device() as device:
        backdrop = Backdrop(device, 16, 16, TextureFormat.RGBA16_FLOAT)
        target = device.create_texture(16, 16, TextureFormat.RGBA16_FLOAT, usage)
        pictures = []
        for _scene in range(12):
            picture = device.create_texture(16, 16, TextureFormat.RGBA16_FLOAT, usage)
            pictures.append(weakref.ref(picture))
            for _ in range(KEPT_USES + 1):
                frame = device.begin_frame()
                if call == 'copy_to':
                    backdrop.copy_to(frame, picture, target)
                else:
                    backdrop.record(frame, picture)
                device.submit(frame)
        del picture, frame
        device.wait_idle()
        gc.collect()
        assert sum(each() is not None for each in pictures) == 1
