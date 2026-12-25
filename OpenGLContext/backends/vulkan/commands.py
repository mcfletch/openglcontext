"""How a frame records its commands: as calls of ``OpenGL.vk``, or as a tape one native call plays.

A frame's encoders record through one object, which has a method for each command a frame makes:

- :class:`DirectCommands` makes each call as it is asked for.  A device with an audit records by it, since the audit watches the calls, and
  so does one with no native recorder.
- :class:`TapedCommands` writes each command as a few 64-bit words.  :meth:`TapedCommands.flush` gives the words to ``record_tape``
  (``native/render_core/src/tape.rs``), which makes the calls in order with the GIL released.  The frame flushes the tape before anything
  else records into its command buffer, and before it is submitted.

A structure a command takes (an image barrier, a rendering info) is on the tape by its address, and the tape holds the structure until it is flushed.

:class:`KeptPasses` holds the words of the passes of the last few frames.  Most passes of a frame are the same commands with the same resources as
a frame before, and are played by copying their words.
"""
from __future__ import annotations

from array import array
from collections.abc import Hashable, Sequence
from ctypes import addressof
from typing import Any, NamedTuple, Optional
from weakref import ref

import numpy as np
from OpenGL import vk

__all__ = ['DirectCommands', 'KeptPass', 'KeptPasses', 'TapedCommands', 'memory_barrier']

#: The words that begin each command on a tape; ``tape.rs`` has the same numbers.
(BIND_PIPELINE, BIND_GROUP, VIEWPORT, SCISSOR, SHADING_RATE, VERTEX_BUFFER, INDEX_BUFFER, DRAW, DRAW_INDEXED, DRAW_INDIRECT, DISPATCH, BARRIER,
 BEGIN_RENDERING, END_RENDERING, RESET_QUERIES, TIMESTAMP, BEGIN_QUERY, END_QUERY) = range(1, 19)

#: What a negative number is masked with to be a word: ``tape.rs`` reads the low 32 bits as a signed number.
_LOW = 0xffffffff

_EVERY_STAGE = vk.VK_PIPELINE_STAGE_ALL_COMMANDS_BIT
#: The global memory barrier, made when first needed.
_MEMORY_BARRIER: Optional[list[Any]] = None
#: The viewports, scissor rectangles and fragment sizes made, by what they say; the few sizes a program draws at.
_AREAS: dict[tuple[Any, ...], list[Any]] = {}
#: The combiners of :meth:`DirectCommands.shading_rate`: the rate of the command is the whole of it, whatever a primitive or an attachment names.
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


class DirectCommands:
    """The commands of a frame, each made as a call of ``OpenGL.vk`` on the command buffer ``buffer``."""

    __slots__ = ('buffer',)

    def __init__(self, buffer: Any) -> None:
        self.buffer = buffer

    def flush(self) -> None:
        """Nothing waits to be made."""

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


class TapedCommands:
    """The commands of a frame as words, which ``native.record_tape`` makes on the command buffer ``buffer`` at :meth:`flush`."""

    __slots__ = ('alive', 'buffer', 'device', 'flushes', 'instance', 'native', 'words')

    def __init__(self, native: Any, instance: Any, device: Any, buffer: Any) -> None:
        self.native, self.instance, self.device, self.buffer = native, int(instance), int(device), buffer
        self.words = array('Q')
        #: What the words name by address, held until they are played.
        self.alive: list[Any] = []
        #: How often the tape has been played.
        self.flushes = 0

    def flush(self) -> None:
        """Make the commands taped since the last flush."""
        words = self.words
        if not words:
            return
        self.words = array('Q')
        alive, self.alive = self.alive, []
        self.flushes += 1
        self.native.record_tape(self.instance, self.device, int(self.buffer), np.frombuffer(words, np.uint64))
        del alive

    def bind_pipeline(self, point: int, pipeline: Any) -> None:
        self.words.extend((BIND_PIPELINE, point, int(pipeline)))

    def bind_group(self, point: int, layout: Any, index: int, group: Any, offsets: Sequence[int]) -> None:
        self.words.extend((BIND_GROUP, point, int(layout), index, int(group), len(offsets), *offsets))

    def viewport(self, x: int, y: int, width: int, height: int) -> None:
        self.words.extend((VIEWPORT, x & _LOW, y & _LOW, width, height))

    def scissor(self, x: int, y: int, width: int, height: int) -> None:
        self.words.extend((SCISSOR, x & _LOW, y & _LOW, width, height))

    def shading_rate(self, width: int, height: int) -> None:
        self.words.extend((SHADING_RATE, width, height))

    def vertex_buffer(self, slot: int, buffer: Any) -> None:
        self.words.extend((VERTEX_BUFFER, slot, int(buffer)))

    def index_buffer(self, buffer: Any, kind: int) -> None:
        self.words.extend((INDEX_BUFFER, int(buffer), kind))

    def draw(self, vertices: int, instances: int, first_vertex: int, first_instance: int) -> None:
        self.words.extend((DRAW, vertices, instances, first_vertex, first_instance))

    def draw_indexed(self, indices: int, instances: int, first_index: int, base_vertex: int, first_instance: int) -> None:
        self.words.extend((DRAW_INDEXED, indices, instances, first_index, base_vertex & _LOW, first_instance))

    def draw_indirect(self, buffer: Any, offset: int, count: int, indexed: bool) -> None:
        self.words.extend((DRAW_INDIRECT, int(buffer), offset, count, 1 if indexed else 0))

    def dispatch(self, x: int, y: int, z: int) -> None:
        self.words.extend((DISPATCH, x, y, z))

    def barrier(self, images: list[Any], memory: bool) -> None:
        self.alive += images
        self.words.extend((BARRIER, 1 if memory else 0, len(images), *map(addressof, images)))

    def begin_rendering(self, info: Any) -> None:
        self.alive.append(info)
        self.words.extend((BEGIN_RENDERING, addressof(info)))

    def end_rendering(self) -> None:
        self.words.append(END_RENDERING)

    def reset_queries(self, pool: Any, first: int, count: int) -> None:
        self.words.extend((RESET_QUERIES, int(pool), first, count))

    def timestamp(self, pool: Any, index: int) -> None:
        self.words.extend((TIMESTAMP, int(pool), index))

    def begin_query(self, pool: Any, index: int) -> None:
        self.words.extend((BEGIN_QUERY, int(pool), index))

    def end_query(self, pool: Any, index: int) -> None:
        self.words.extend((END_QUERY, int(pool), index))


class KeptPass(NamedTuple):
    """One pass as it was recorded, from after the barrier ahead of it to its end.  It keeps none of its resources alive."""

    #: The words of the pass, and the structures they name by address.
    words: array[int]
    alive: tuple[Any, ...]
    #: A weak reference to each resource the pass uses, which a frame that plays it keeps until it has run.
    resources: tuple[ref[Any], ...]
    #: Of a render pass, each attachment as ``(weak reference to the texture, layout, level, layer)``, the size of its area and what the
    #: driver's quirks ask of it; a compute pass has none of them.
    wanted: tuple[tuple[ref[Any], int, int, int], ...]
    area: tuple[int, int]
    signature: Any


class _Same(ref[Any]):
    """A weak reference equal to the object it names, and to nothing once that is gone; it has the object's hash."""

    __slots__ = ()
    __hash__ = ref.__hash__

    def __eq__(self, other: object) -> bool:
        return self() is other

    def __ne__(self, other: object) -> bool:
        return self() is not other


#: What a stored key holds as it is.
_PLAIN = (int, float, str, type(None))


def _stored(key: Any) -> Any:
    """``key`` with each resource in it named weakly: a table finds it by the key it was made from."""
    if isinstance(key, tuple):
        return tuple([_stored(each) for each in key])
    return key if isinstance(key, _PLAIN) else _Same(key)


class KeptPasses:
    """The passes of the last :data:`FRAMES` frames, by what each was recorded from (:meth:`FramePass.key <OpenGLContext.render.framelist.FramePass.key>`).

    The table keeps none of the resources of a key alive.
    """

    #: The frames a pass is kept for after the last that played it.  A pass whose groups take turns with the frames in flight (three) and
    #: with the two halves of a history comes round again after six.
    FRAMES = 12

    def __init__(self) -> None:
        #: Each pass with the frame that last played it.
        self._held: dict[Hashable, list[Any]] = {}
        self._frame = 0
        #: How many passes have been played from their words.
        self.reused = 0

    def __len__(self) -> int:
        return len(self._held)

    def begin_frame(self) -> None:
        """A frame's passes are about to be played; every :data:`FRAMES` frames, let go of those not played since the last time."""
        self._frame += 1
        if self._frame % self.FRAMES == 0:
            oldest = self._frame - self.FRAMES
            self._held = {key: held for key, held in self._held.items() if held[0] >= oldest}

    def get(self, key: Hashable) -> Any:
        """The pass recorded from ``key``, None where there is none."""
        found = self._held.get(key)
        if found is None:
            return None
        found[0] = self._frame
        self.reused += 1
        return found[1]

    def put(self, key: Hashable, kept: Any) -> None:
        self._held[_stored(key)] = [self._frame, kept]

    def clear(self) -> None:
        self._held.clear()
