"""The timeline's failure paths, over a stand-in device: no Vulkan device is needed."""

import pytest

pytest.importorskip('OpenGL.vk')

from OpenGL import vk  # noqa: E402 after the skip

from OpenGLContext.backends.vulkan import submission  # noqa: E402 after the skip


class Device:
    software = False
    handle, queue, command_pool, audit = 'device', 'queue', 'pool', None

    def __init__(self):
        self.lost = None

    def note_lost(self, reason):
        self.lost = reason

    def take_retired(self):
        return []


def gone(*arguments):
    raise vk.error_class(vk.VK_ERROR_DEVICE_LOST)(vk.VK_ERROR_DEVICE_LOST, 'a stand-in call')


def pending():
    """A timeline of a stand-in device with one submission not yet seen to run."""
    timeline = submission.Timeline(Device())
    timeline.submitted = 1
    timeline._pending.append(submission._Submission(1, 'fence', [], [], [], [], False))
    return timeline


class TestALossIsNoted:
    def test_by_a_poll_of_a_fence(self, monkeypatch):
        timeline = pending()
        monkeypatch.setattr(vk, 'vkGetFenceStatus', gone)
        with pytest.raises(vk.VkErrorDeviceLost):
            timeline.finished(1)
        assert timeline.device.lost

    def test_by_a_wait_for_a_fence(self, monkeypatch):
        timeline = pending()
        monkeypatch.setattr(vk, 'vkWaitForFences', gone)
        with pytest.raises(vk.VkErrorDeviceLost):
            timeline.wait_for(1)
        assert timeline.device.lost

    def test_by_the_wait_that_settles_which_then_has_nothing_to_wait_for(self, monkeypatch):
        timeline = pending()
        monkeypatch.setattr(vk, 'vkWaitForFences', gone)
        assert timeline.settle()
        assert timeline.device.lost

    def test_by_a_submission(self, monkeypatch):
        timeline = submission.Timeline(Device())
        timeline._fences.append('fence')
        monkeypatch.setattr(vk, 'vkQueueSubmit', gone)
        with pytest.raises(vk.VkErrorDeviceLost):
            timeline.submit([])
        assert timeline.device.lost
