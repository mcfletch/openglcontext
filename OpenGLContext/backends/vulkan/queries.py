"""A Vulkan device's read-backs, GPU timers and occlusion queries."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

import numpy as np
from OpenGL import vk

from OpenGLContext.backends.vulkan.resources import VulkanBuffer, _destroyer
from OpenGLContext.backends.vulkan.submission import noting_loss
from OpenGLContext.render.device import GpuTimer, OcclusionQueries, Readback

if TYPE_CHECKING:
    from OpenGLContext.backends.vulkan.device import VulkanDevice

__all__ = ['timestamp_ticks']


def timestamp_ticks(begin: int, end: int, valid_bits: int) -> Optional[int]:
    """The ticks from the timestamp ``begin`` to the later ``end``; ``None`` where they are no interval.

    A queue family writes ``valid_bits`` of the 64 bits of a result (``timestampValidBits``) and the bits above them are undefined, so
    both are masked to the valid bits and the counter wraps at that width: ``end`` below ``begin`` is a wrap, and the difference is
    taken modulo it.  A counter of 64 bits does not wrap in any run, so there an ``end`` below ``begin`` is no interval, and a queue
    family of no valid bits writes no timestamps.
    """
    if not 0 < valid_bits <= 64:
        return None
    mask = (1 << valid_bits) - 1
    begin, end = int(begin) & mask, int(end) & mask
    if valid_bits == 64 and end < begin:
        return None
    return (end - begin) & mask


class _VulkanReadback(Readback):
    def __init__(self, device: VulkanDevice, parts: list[tuple[VulkanBuffer, int, type, int]]) -> None:
        self.device = device
        self.parts: Optional[list[tuple[VulkanBuffer, int, type, int]]] = parts
        #: The number of the submission that copies the texels, None until the frame is submitted.
        self.number: Optional[int] = None

    def ready(self) -> bool:
        return self.parts is None or (self.number is not None and self.device.timeline.finished(self.number))

    def result(self) -> list[np.ndarray]:
        self.device.alive()
        if self.parts is None or self.number is None:
            raise RuntimeError('the readback has no texels: it was read or released, or its frame was not submitted')
        self.device.timeline.wait_for(self.number)
        found = []
        for buffer, count, kind, channels in self.parts:
            values: np.ndarray = np.frombuffer(buffer.read(count * 4), dtype=kind).reshape(count, channels).copy()
            found.append(values.astype(np.float32) if kind is np.float16 else values)
        self.release()
        return found

    def release(self) -> None:
        self.parts = None


class _VulkanTimer(GpuTimer):
    """Two timestamps in a query pool."""

    def __init__(self, device: VulkanDevice) -> None:
        self.device = device
        self.queries = vk.vkCreateQueryPool(device.handle, vk.VkQueryPoolCreateInfo(
            queryType=vk.VK_QUERY_TYPE_TIMESTAMP, queryCount=2))
        device.own(self, _destroyer(vk.vkDestroyQueryPool, device.handle, self.queries))
        self._outstanding = False
        #: The submission that measures, None while there is none.
        self._number: Optional[int] = None
        self._tag: Any = None

    @property
    def idle(self) -> bool:
        return not self._outstanding

    def record(self, tag: Any) -> None:
        """The frame being recorded measures this timer, with ``tag``."""
        self._outstanding, self._number, self._tag = True, None, tag

    def cancel(self) -> None:
        """The frame that measures this timer was not run."""
        self._outstanding = False

    def submitted(self, number: int) -> None:
        """The frame that measures this timer is submission ``number``."""
        self._number = number

    def poll(self) -> None:
        self.device.alive()
        if self._number is not None and self.device.timeline.finished(self._number):
            self._collect()

    def wait(self) -> None:
        self.device.alive()
        if self._number is not None:
            self.device.timeline.wait_for(self._number)
            self._collect()

    def _collect(self) -> None:
        stamps = np.zeros(2, np.uint64)
        with noting_loss(self.device):
            found = vk.vkGetQueryPoolResults(
                self.device.handle, self.queries, 0, 2, stamps.nbytes, stamps, 8,
                vk.VK_QUERY_RESULT_64_BIT | vk.VK_QUERY_RESULT_WAIT_BIT)
        if found != vk.VK_SUCCESS:
            return
        self._outstanding, self._number = False, None
        ticks = timestamp_ticks(int(stamps[0]), int(stamps[1]), self.device.timestamp_bits)
        if ticks is not None:
            self.milliseconds = float(ticks) * self.device.timestamp_period * 1e-6
            self.reading += 1
            self.tag = self._tag


class _VulkanOcclusion(OcclusionQueries):
    """Occlusion queries in a query pool."""

    def __init__(self, device: VulkanDevice, count: int) -> None:
        self.device = device
        self.count = count
        self.queries = vk.vkCreateQueryPool(device.handle, vk.VkQueryPoolCreateInfo(
            queryType=vk.VK_QUERY_TYPE_OCCLUSION, queryCount=count))
        device.own(self, _destroyer(vk.vkDestroyQueryPool, device.handle, self.queries))
        self._outstanding = False
        self._number: Optional[int] = None
        self._used = 0
        self._tag: Any = None

    @property
    def idle(self) -> bool:
        return not self._outstanding

    def record(self, used: int, tag: Any) -> None:
        """The frame being recorded measures the first ``used`` queries, with ``tag``."""
        if not 0 <= used <= self.count:
            raise ValueError('%d queries of %d were measured' % (used, self.count))
        self._outstanding, self._number, self._used, self._tag = True, None, used, tag

    def cancel(self) -> None:
        self._outstanding = False

    def submitted(self, number: int) -> None:
        self._number = number

    def poll(self) -> None:
        self.device.alive()
        if self._number is not None and self.device.timeline.finished(self._number):
            self._collect()

    def wait(self) -> None:
        self.device.alive()
        if self._number is not None:
            self.device.timeline.wait_for(self._number)
            self._collect()

    def _collect(self) -> None:
        counts = np.zeros(max(self._used, 1), np.uint64)
        if self._used:
            # The submission has run, so every query it began is available.  One it did not begin never is, and is left at the zero it was given.
            with noting_loss(self.device):
                found = vk.vkGetQueryPoolResults(
                    self.device.handle, self.queries, 0, self._used, counts.nbytes, counts, 8, vk.VK_QUERY_RESULT_64_BIT)
            if found not in (vk.VK_SUCCESS, vk.VK_NOT_READY):
                return
        self._outstanding, self._number = False, None
        self.seen = tuple(bool(count) for count in counts[:self._used])
        self.reading += 1
        self.tag = self._tag
