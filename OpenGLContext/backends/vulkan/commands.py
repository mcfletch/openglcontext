"""The commands a frame makes, each a call of ``OpenGL.vk`` on its command buffer.

A frame's encoders record through one :class:`FrameCommands`, which makes the structures the calls take and keeps those that come again.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Optional

from OpenGL import vk

__all__ = ['FrameCommands', 'memory_barrier']

_EVERY_STAGE = vk.VK_PIPELINE_STAGE_ALL_COMMANDS_BIT
#: The global memory barrier, made when first needed.
_MEMORY_BARRIER: Optional[list[Any]] = None
#: The viewports, scissor rectangles and fragment sizes made, by what they say; the few sizes a program draws at.
_AREAS: dict[tuple[Any, ...], list[Any]] = {}
#: The combiners of :meth:`FrameCommands.shading_rate`: the rate of the command is the whole of it, whatever a primitive or an attachment names.
_KEEP_PIPELINE_RATE = [vk.VK_FRAGMENT_SHADING_RATE_COMBINER_OP_KEEP_KHR] * 2


def memory_barrier() -> list[Any]:
    """The barrier that makes every earlier write visible to every later command, in the list a call takes."""
    global _MEMORY_BARRIER
    if _MEMORY_BARRIER is None:
        _MEMORY_BARRIER = [vk.VkMemoryBarrier(
            srcAccessMask=vk.VK_ACCESS_MEMORY_WRITE_BIT,
            dstAccessMask=vk.VK_ACCESS_MEMORY_READ_BIT | vk.VK_ACCESS_MEMORY_WRITE_BIT)]
    return _MEMORY_BARRIER


def _remember(key: tuple[Any, ...], made: list[Any]) -> list[Any]:
    """Keep ``made`` as the answer for ``key``, and the table small where sizes keep changing."""
    if len(_AREAS) > 512:
        _AREAS.clear()
    _AREAS[key] = made
    return made


class FrameCommands:
    """The commands of a frame, each made as a call of ``OpenGL.vk`` on the command buffer ``buffer``."""

    __slots__ = ('buffer',)

    def __init__(self, buffer: Any) -> None:
        self.buffer = buffer

    def bind_pipeline(self, point: int, pipeline: Any) -> None:
        vk.vkCmdBindPipeline(self.buffer, point, pipeline)

    def bind_group(self, point: int, layout: Any, index: int, group: Any, offsets: Sequence[int]) -> None:
        vk.vkCmdBindDescriptorSets(self.buffer, point, layout, index, 1, [group], len(offsets), list(offsets) or None)

    def viewport(self, x: int, y: int, width: int, height: int) -> None:
        """Draw to the rectangle; its height is given to Vulkan as a negative one, which puts clip space's y up, as the interface draws it."""
        key = ('viewport', x, y, width, height)
        found = _AREAS.get(key)
        if found is None:
            found = _remember(key, [vk.VkViewport(x, y + height, width, -height, 0.0, 1.0)])
        vk.vkCmdSetViewport(self.buffer, 0, 1, found)

    def scissor(self, x: int, y: int, width: int, height: int) -> None:
        key = ('scissor', x, y, width, height)
        found = _AREAS.get(key)
        if found is None:
            found = _remember(key, [vk.VkRect2D(vk.VkOffset2D(x, y), vk.VkExtent2D(width, height))])
        vk.vkCmdSetScissor(self.buffer, 0, 1, found)

    def shading_rate(self, width: int, height: int) -> None:
        key = ('rate', width, height)
        found = _AREAS.get(key)
        if found is None:
            found = _remember(key, [vk.VkExtent2D(width, height)])
        vk.vkCmdSetFragmentShadingRateKHR(self.buffer, found[0], _KEEP_PIPELINE_RATE)

    def vertex_buffer(self, slot: int, buffer: Any) -> None:
        vk.vkCmdBindVertexBuffers(self.buffer, slot, 1, [buffer], [0])

    def index_buffer(self, buffer: Any, kind: int) -> None:
        vk.vkCmdBindIndexBuffer(self.buffer, buffer, 0, kind)

    def draw(self, vertices: int, instances: int, first_vertex: int, first_instance: int) -> None:
        vk.vkCmdDraw(self.buffer, vertices, instances, first_vertex, first_instance)

    def draw_indexed(self, indices: int, instances: int, first_index: int, base_vertex: int, first_instance: int) -> None:
        vk.vkCmdDrawIndexed(self.buffer, indices, instances, first_index, base_vertex, first_instance)

    def draw_indirect(self, buffer: Any, offset: int, count: int, indexed: bool) -> None:
        draw = vk.vkCmdDrawIndexedIndirect if indexed else vk.vkCmdDrawIndirect
        draw(self.buffer, buffer, offset, count, 20 if indexed else 16)

    def dispatch(self, x: int, y: int, z: int) -> None:
        vk.vkCmdDispatch(self.buffer, x, y, z)

    def barrier(self, images: list[Any], memory: bool) -> None:
        """One barrier that makes each layout change of ``images`` and, where ``memory``, every earlier write visible to every later command."""
        vk.vkCmdPipelineBarrier(
            self.buffer, _EVERY_STAGE, _EVERY_STAGE, 0,
            1 if memory else 0, memory_barrier() if memory else None, 0, None, len(images), images or None)

    def begin_rendering(self, info: Any) -> None:
        vk.vkCmdBeginRendering(self.buffer, info)

    def end_rendering(self) -> None:
        vk.vkCmdEndRendering(self.buffer)

    def reset_queries(self, pool: Any, first: int, count: int) -> None:
        vk.vkCmdResetQueryPool(self.buffer, pool, first, count)

    def timestamp(self, pool: Any, index: int) -> None:
        vk.vkCmdWriteTimestamp(self.buffer, vk.VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, pool, index)

    def begin_query(self, pool: Any, index: int) -> None:
        vk.vkCmdBeginQuery(self.buffer, pool, index, 0)

    def end_query(self, pool: Any, index: int) -> None:
        vk.vkCmdEndQuery(self.buffer, pool, index)
