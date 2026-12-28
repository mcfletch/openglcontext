"""The swapchain's failure paths, over a stand-in device: no Vulkan device is needed."""

import pytest

pytest.importorskip('OpenGL.vk')

from OpenGL import vk  # noqa: E402 after the skip

from OpenGLContext.backends.vulkan.surface import VulkanSurface  # noqa: E402 after the skip
from OpenGLContext.render.device import TextureFormat  # noqa: E402 after the skip

DESTROYERS = ('vkDestroySemaphore', 'vkDestroySwapchainKHR', 'vkDestroySurfaceKHR')


class Timeline:
    def __init__(self, settles=True):
        self.settles = settles
        self.settled = 0

    def settle(self):
        self.settled += 1
        return self.settles


class Device:
    handle, instance, queue = 'device', 'instance', 'queue'

    def __init__(self, lost=None, settles=True):
        self.lost = lost
        self.timeline = Timeline(settles)
        self.left = []

    def wait_idle(self):
        pass

    def after_settling(self, destroy):
        self.left.append(destroy)

    def alive(self):
        pass

    def note_lost(self, reason):
        self.lost = reason


def gone(*arguments):
    raise vk.error_class(vk.VK_ERROR_DEVICE_LOST)(vk.VK_ERROR_DEVICE_LOST, 'a stand-in call')


@pytest.fixture
def calls(monkeypatch):
    """The names of the Vulkan calls made, each of them doing nothing."""
    made = []

    def noting(name):
        return lambda *arguments: made.append(name)

    for name in (*DESTROYERS, 'vkQueueWaitIdle'):
        monkeypatch.setattr(vk, name, noting(name))
    return made


def surface_on(device):
    """A configured surface of ``device``, without the window it would be made from."""
    surface = VulkanSurface.__new__(VulkanSurface)
    surface.device = device
    surface.handle, surface._chain = 'surface', 'chain'
    surface._images, surface._present_semaphores, surface._free = [], ['drawn'], ['ready']
    surface._closed = False
    return surface


class TestClosing:
    def test_a_usable_device_is_waited_for_and_the_swapchain_destroyed(self, calls):
        surface_on(Device()).close()
        assert calls[0] == 'vkQueueWaitIdle'
        assert [name for name in calls if name in DESTROYERS] == [
            'vkDestroySemaphore', 'vkDestroySemaphore', 'vkDestroySwapchainKHR', 'vkDestroySurfaceKHR']

    def test_a_lost_device_with_a_submission_still_running_keeps_its_objects(self, calls):
        device = Device(lost='submission 1 did not finish in 30 s', settles=False)
        surface_on(device).close()
        assert device.timeline.settled == 1
        assert not calls
        # The device destroys them if its own wait, later, succeeds.
        [destroy] = device.left
        destroy()
        assert 'vkDestroySwapchainKHR' in calls and calls[-1] == 'vkDestroySurfaceKHR'

    def test_a_lost_device_that_settles_has_its_objects_destroyed(self, calls):
        device = Device(lost='VK_ERROR_DEVICE_LOST')
        surface_on(device).close()
        assert device.timeline.settled == 1
        assert not device.left
        assert calls[-1] == 'vkDestroySurfaceKHR'

    def test_a_wait_that_runs_out_while_closing_settles_too(self, calls):
        device = Device(settles=False)

        def wait_idle():
            device.lost = 'submission 1 did not finish in 30 s'
            raise vk.VkError(vk.VK_TIMEOUT, 'vkWaitForFences')

        device.wait_idle = wait_idle
        surface_on(device).close()
        assert device.timeline.settled == 1
        assert not calls and len(device.left) == 1


class TestALossIsNoted:
    def test_by_an_acquire(self, monkeypatch):
        device = Device()
        surface = surface_on(device)
        surface._stale = False
        monkeypatch.setattr(vk, 'vkAcquireNextImageKHR', gone)
        with pytest.raises(vk.VkErrorDeviceLost):
            surface.acquire()
        assert device.lost

    def test_by_a_present(self, monkeypatch):
        device = Device()
        device.timeline.submit = lambda commands, signal=(): 1
        surface = surface_on(device)
        surface._acquired = 0
        # The present info takes handles, which are numbers.
        surface._chain, surface._present_semaphores = 1, [2]
        monkeypatch.setattr(vk, 'vkQueuePresentKHR', gone)
        with pytest.raises(vk.VkErrorDeviceLost):
            surface.present()
        assert device.lost

    def test_by_the_wait_for_the_queue_of_a_configuration(self, monkeypatch):
        device = Device()
        monkeypatch.setattr(vk, 'vkQueueWaitIdle', gone)
        with pytest.raises(vk.VkErrorDeviceLost):
            surface_on(device).configure(TextureFormat.BGRA8_UNORM, (8, 8), 'fifo')
        assert device.lost

    def test_by_the_wait_for_the_queue_of_a_close_which_then_completes(self, calls, monkeypatch):
        device = Device()
        monkeypatch.setattr(vk, 'vkQueueWaitIdle', gone)
        surface_on(device).close()
        assert device.lost
        assert calls[-1] == 'vkDestroySurfaceKHR'


class Limits:
    """What ``vkGetPhysicalDeviceSurfaceCapabilitiesKHR`` says of a surface's size and turn."""

    def __init__(self, width, height, transform=1):
        self.currentExtent = vk.VkExtent2D(width, height)
        self.currentTransform = transform


class TestASuboptimalSwapchain:
    """A platform can report a swapchain suboptimal for as long as it presents; it is made again only where the surface has changed."""

    @staticmethod
    def presented(monkeypatch, now):
        device = Device()
        device.physical = 'physical'
        device.timeline.submit = lambda commands, signal=(): 1
        surface = surface_on(device)
        surface._acquired, surface._chain, surface._present_semaphores = 0, 1, [2]
        surface._made_for = (64, 32, 1)
        monkeypatch.setattr(vk, 'vkQueuePresentKHR', lambda *arguments: vk.VK_SUBOPTIMAL_KHR)
        monkeypatch.setattr(vk, 'vkGetPhysicalDeviceSurfaceCapabilitiesKHR', lambda *arguments: now)
        surface.present()
        return surface._stale

    def test_is_kept_where_the_surface_is_as_it_was_made_for(self, monkeypatch):
        assert not self.presented(monkeypatch, Limits(64, 32))

    @pytest.mark.parametrize('now', [Limits(128, 32), Limits(64, 64), Limits(64, 32, 2)], ids=['width', 'height', 'transform'])
    def test_is_made_again_where_the_surface_has_changed(self, monkeypatch, now):
        assert self.presented(monkeypatch, now)
