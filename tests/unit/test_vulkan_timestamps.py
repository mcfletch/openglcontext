"""Timestamps of a queue family that keeps ``timestampValidBits`` of the 64 a query returns.

The bits above the valid ones are undefined, and the counter wraps at the valid width, so the ticks between two
stamps are the difference of the valid bits taken modulo the width.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan import queries as vulkan_queries  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan import device as vulkan_device  # noqa: E402 after the skip

JUNK = 0xDEAD << 48


class TestTheTicksBetweenTwoStamps:
    def test_a_device_that_keeps_all_64_bits_gives_the_difference(self):
        assert vulkan_queries.timestamp_ticks(1_000, 5_000, 64) == 4_000

    def test_undefined_bits_above_the_valid_ones_are_ignored(self):
        assert vulkan_queries.timestamp_ticks(JUNK | 1_000, (JUNK >> 3) | 5_000, 36) == 4_000

    def test_a_wrap_of_the_valid_bits_is_taken_into_account(self):
        near_the_top = (1 << 36) - 100
        assert vulkan_queries.timestamp_ticks(near_the_top, 250, 36) == 350

    def test_a_wrap_is_found_through_undefined_bits_too(self):
        assert vulkan_queries.timestamp_ticks(JUNK | ((1 << 36) - 10), 90, 36) == 100

    def test_a_counter_of_64_bits_does_not_wrap_so_a_stamp_before_the_first_is_no_reading(self):
        assert vulkan_queries.timestamp_ticks(5_000, 1_000, 64) is None

    def test_a_queue_with_no_valid_bits_has_no_reading(self):
        assert vulkan_queries.timestamp_ticks(0, 0, 0) is None


class FakeDevice:
    handle = 0
    timestamp_period = 2.0
    timestamp_bits = 36

    def alive(self):
        pass


def timer_after(monkeypatch, begin, end, bits=36):
    """A timer that read the stamps ``begin`` and ``end`` out of its query pool."""
    timer = object.__new__(vulkan_queries._VulkanTimer)
    device = FakeDevice()
    device.timestamp_bits = bits
    timer.device = device
    timer.queries = 'queries'
    timer._outstanding, timer._number, timer._tag = True, 7, 'tag'
    timer.milliseconds, timer.reading, timer.tag = 0.0, 0, None

    def results(handle, pool, first, count, size, data, stride, flags):
        data[:] = np.array([begin, end], np.uint64)
        return vulkan_device.vk.VK_SUCCESS

    monkeypatch.setattr(vulkan_device.vk, 'vkGetQueryPoolResults', results)
    timer._collect()
    return timer


class TestTheTimer:
    def test_a_device_with_36_valid_bits_is_read_through_its_undefined_upper_bits(self, monkeypatch):
        timer = timer_after(monkeypatch, JUNK | 1_000_000, (JUNK >> 5) | 3_000_000)
        assert timer.milliseconds == pytest.approx(2_000_000 * 2.0 * 1e-6)
        assert timer.reading == 1 and timer.tag == 'tag'

    def test_a_reading_across_a_wrap_is_the_time_that_passed(self, monkeypatch):
        timer = timer_after(monkeypatch, (1 << 36) - 500_000, 1_500_000)
        assert timer.milliseconds == pytest.approx(2_000_000 * 2.0 * 1e-6)
        assert timer.reading == 1

    def test_a_64_bit_counter_that_runs_backwards_is_no_reading(self, monkeypatch):
        timer = timer_after(monkeypatch, 3_000_000, 1_000_000, bits=64)
        assert timer.reading == 0
        assert not timer._outstanding
