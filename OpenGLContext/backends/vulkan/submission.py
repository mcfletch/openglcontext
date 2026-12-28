"""The order of a Vulkan device's work: what is submitted, what has run, and what waits to.

:class:`Timeline` numbers each submission to the device's queue and tells when
one has run.  What the host writes while the GPU may still be reading goes into
a command buffer of *uploads*, which runs ahead of the next submission; staging
memory for it is taken from buffers used again once their submission has run.
A frame that the next submission reads is run in that submission, between the
uploads made before it and those made after (:meth:`Timeline.follow`).
A resource let go is destroyed after the next submission has run, by which time
every frame that could have used it has too.
"""
from __future__ import annotations

import collections
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from typing import Any, Optional

from OpenGL import vk

from OpenGLContext.render.device import BufferUsage

__all__ = ['MOST_WAITING', 'STAGING_SIZE', 'Timeline', 'noting_loss']

#: The size of a staging buffer; a larger upload has one of its size.
STAGING_SIZE = 4 * 1024 * 1024

#: The most frames that wait for the next submission to run in; one more and they are submitted at once.
MOST_WAITING = 8

#: How long a wait for a submission lasts, in nanoseconds, before the device counts as lost; :meth:`Timeline.settle` waits as long again.
_WAIT = 30 * 10 ** 9
#: The same on a CPU rasteriser, which compiles a pipeline's shader variants in the submission that first draws with it: the ray
#: traced lit shader takes over 30 seconds on two loaded cores.
_SOFTWARE_WAIT = 120 * 10 ** 9


@contextmanager
def noting_loss(device: Any) -> Iterator[None]:
    """Note ``device`` lost where a call in the block reports ``VK_ERROR_DEVICE_LOST``, which is raised on.

    Every call on a fence or a queue, every acquire, present and wait for idle, and every read of a query is made in one.
    """
    try:
        yield
    except vk.VkErrorDeviceLost as err:
        device.note_lost(str(err))
        raise


class _Submission:
    def __init__(self, number: int, fence: Any, commands: list[Any], kept: list[object],
                 retired: list[Callable[[], None]], staging: list[Any], frame: bool) -> None:
        self.number = number
        self.fence = fence
        self.commands = commands
        self.kept = kept
        self.retired = retired
        self.staging = staging
        self.frame = frame


class Timeline:
    """The submissions of one device's queue, in order."""

    def __init__(self, device: Any) -> None:
        self.device = device
        #: The length of one wait for a submission, in nanoseconds.
        self.limit = _SOFTWARE_WAIT if device.software else _WAIT
        #: The number of the last submission made, and of the last that has run.
        self.submitted = 0
        self.completed = 0
        self._pending: collections.deque[_Submission] = collections.deque()
        self._fences: list[Any] = []
        self._uploads: Any = None
        self._upload_kept: list[object] = []
        #: The command buffers the next submission runs ahead of the uploads being recorded, in their order, each with what it holds
        #: (what a frame keeps, what the uploads before it keep and the staging they use), and how many are frames.
        self._ahead: list[tuple[Any, list[object]]] = []
        self._following = 0
        #: Semaphores the next submission waits for, and what to call once it has run.
        self._waits: list[tuple[Any, Callable[[], None]]] = []
        #: The staging buffers of the uploads being recorded, the last of them filled up to ``_offset``.
        self._staging: list[Any] = []
        self._offset = 0
        self._free: list[Any] = []
        #: The buffers the uploads being recorded copy into since their last barrier.
        self._written: set[object] = set()

    @property
    def frames_pending(self) -> int:
        """How many submitted frames have not been seen to run."""
        return sum(1 for each in self._pending if each.frame)

    @property
    def next_number(self) -> int:
        """The number the next submission has, which the uploads being recorded run in."""
        return self.submitted + 1

    def uploads(self) -> Any:
        """The command buffer that runs ahead of the next submission, with every copy made so far visible to what is recorded next."""
        commands = self._commands()
        if self._written:
            self.device.barrier(commands)
            self._written.clear()
        return commands

    def uploads_for(self, buffer: object) -> Any:
        """The command buffer a copy into ``buffer`` is recorded in.

        Copies into different buffers need no barrier between them, which :meth:`written` leaves to the next
        copy into one of them, or to whatever else is recorded (:meth:`uploads`).
        """
        commands = self._commands()
        if buffer in self._written:
            self.device.barrier(commands)
            self._written.clear()
        return commands

    def written(self, buffer: object) -> None:
        """Say that the copy just recorded wrote ``buffer``."""
        self._written.add(buffer)

    def _commands(self) -> Any:
        if self._uploads is None:
            self._uploads = self.device.begin_commands()
            # After everything submitted before: an upload overwrites what those frames read.
            self.device.barrier(self._uploads)
        return self._uploads

    def follow(self, commands: Any, kept: list[object]) -> None:
        """Run ``commands`` in the next submission, after the uploads recorded so far and before anything recorded later.

        ``kept`` is held until they have run.  Where :data:`MOST_WAITING` wait already, they are all submitted now.
        """
        self._close_uploads()
        vk.vkEndCommandBuffer(commands)
        self._ahead.append((commands, list(kept)))
        self._following += 1
        if self._following > MOST_WAITING:
            self.submit([])

    def _close_uploads(self) -> None:
        """End the command buffer of uploads being recorded, where there is one, and queue it for the next submission."""
        if self._uploads is not None:
            self.device.barrier(self._uploads)
            self._written.clear()
            vk.vkEndCommandBuffer(self._uploads)
            self._ahead.append((self._uploads, [*self._upload_kept, *self._staging]))
            self._upload_kept = []
            self._uploads = None

    def keep(self, resource: object) -> None:
        """Hold ``resource`` until the uploads being recorded have run, which use it: a write to it waits for them."""
        self._upload_kept.append(resource)
        self.device.mark_used(resource, self.next_number)

    def stage(self, data: memoryview, alignment: int = 16) -> tuple[Any, int]:
        """``(buffer, offset)`` of staging memory holding ``data``, for the uploads being recorded."""
        size = len(data)
        offset = (self._offset + alignment - 1) // alignment * alignment
        if not self._staging or offset + size > self._staging[-1].size:
            found = next((each for each in self._free if each.size >= size), None)
            if found is None:
                found = self.device.create_buffer(BufferUsage.COPY_SRC, max(size, STAGING_SIZE), clear=False)
            else:
                self._free.remove(found)
            self._staging.append(found)
            offset = 0
        buffer = self._staging[-1]
        buffer.fill(data, offset)
        self._offset = offset + size
        return buffer, offset

    def wait_on(self, semaphore: Any, release: Callable[[], None]) -> None:
        """Make the next submission wait for ``semaphore``, and call ``release`` once it has run."""
        self._waits.append((semaphore, release))

    def submit(self, commands: Sequence[Any], kept: Optional[list[object]] = None, frame: bool = False,
               signal: Sequence[Any] = (), waited: bool = False) -> int:
        """Submit what waits to run (the uploads, and the frames that :meth:`follow` was given) and then ``commands``; the submission's number.

        ``kept`` is held until it has run, ``frame`` counts it among :attr:`frames_pending`, and the
        semaphores of ``signal`` are signalled by it.  ``waited`` says that the caller waits for it at once, so that it holds nothing.
        """
        device = self.device
        self._close_uploads()
        for each in commands:
            vk.vkEndCommandBuffer(each)
        ahead = self._ahead
        batch = [*(each for each, _held in ahead), *commands]
        held = [*(resource for _each, resources in ahead for resource in resources), *self._upload_kept, *(kept or [])]
        audit = device.audit
        if audit is not None:
            audit.submitted(self.submitted + 1, [*(([each], resources) for each, resources in ahead), *(([each], kept or []) for each in commands)],
                            held, frame, waited)
        fence = self._fences.pop() if self._fences else vk.vkCreateFence(device.handle, vk.VkFenceCreateInfo())
        waits, self._waits = self._waits, []
        info = vk.VkSubmitInfo(pCommandBuffers=batch)
        if waits:
            info.pWaitSemaphores = [semaphore for semaphore, _release in waits]
            info.pWaitDstStageMask = [vk.VK_PIPELINE_STAGE_ALL_COMMANDS_BIT] * len(waits)
        if signal:
            info.pSignalSemaphores = list(signal)
        with noting_loss(device):
            vk.vkQueueSubmit(device.queue, 1, [info], fence)
        self.submitted += 1
        self._pending.append(_Submission(
            self.submitted, fence, batch, held,
            device.take_retired() + [release for _semaphore, release in waits], self._staging, frame))
        self._upload_kept, self._staging, self._offset = [], [], 0
        self._ahead, self._following = [], 0
        if audit is not None and audit.serial:
            self.wait_for(self.submitted)
        return self.submitted

    def finished(self, number: int) -> bool:
        """Whether submission ``number`` has run, without waiting."""
        while self.completed < number and self._pending:
            oldest = self._pending[0]
            with noting_loss(self.device):
                status = vk.vkGetFenceStatus(self.device.handle, oldest.fence)
            if status != vk.VK_SUCCESS:
                break
            self._retire()
        return self.completed >= number

    def wait_for(self, number: int) -> None:
        """Wait until submission ``number`` has run, submitting the uploads first where they are what ``number`` is."""
        if number > self.submitted:
            self.submit([])
        while self.completed < number and self._pending:
            with noting_loss(self.device):
                found = vk.vkWaitForFences(self.device.handle, 1, [self._pending[0].fence], True, self.limit)
                if found == vk.VK_TIMEOUT:
                    # A submission that has not finished in this long is a hung device, which cannot be told from a lost one.
                    self.device.note_lost('submission %d did not finish in %d s' % (self._pending[0].number, self.limit // 10 ** 9))
                if found != vk.VK_SUCCESS:
                    raise vk.VkError(found, 'vkWaitForFences')
            self._retire()

    def settle(self, timeout: Optional[int] = None) -> bool:
        """Wait up to ``timeout`` nanoseconds in all, the length of one wait for a submission by default, for every pending submission to finish.

        True where each has, or where the driver reports the device gone, which ends the work it held; False where one is
        still running at the deadline, or the wait failed for another reason.  Nothing is retired: :meth:`close` does that.
        """
        deadline = time.monotonic_ns() + (self.limit if timeout is None else timeout)
        for each in self._pending:
            try:
                found = vk.vkWaitForFences(self.device.handle, 1, [each.fence], True, max(0, deadline - time.monotonic_ns()))
            except vk.VkErrorDeviceLost as err:
                self.device.note_lost(str(err))
                return True
            except vk.VkError:
                return False
            if found != vk.VK_SUCCESS:
                return False
        return True

    def wait_for_frames(self, allowed: int) -> None:
        """Wait until no more than ``allowed`` frames pend."""
        while self.frames_pending > allowed:
            self.wait_for(next(each.number for each in self._pending if each.frame))

    def wait_all(self) -> None:
        """Wait until everything submitted, and every upload recorded, has run."""
        self.wait_for(self.next_number if self._uploads is not None or self._ahead else self.submitted)

    def _retire(self) -> None:
        device = self.device
        done = self._pending.popleft()
        self.completed = done.number
        if self.device.audit is not None:
            self.device.audit.completed(done.number)
        vk.vkResetFences(device.handle, 1, [done.fence])
        self._fences.append(done.fence)
        if done.commands:
            vk.vkFreeCommandBuffers(device.handle, device.command_pool, len(done.commands), done.commands)
        self._free.extend(done.staging)
        done.kept.clear()
        failed: Optional[BaseException] = None
        for destroy in done.retired:
            try:
                destroy()
            except Exception as err:  # noqa: BLE001 every destroyer runs, or the ones after it leak; the first failure is raised after them
                failed = failed or err
        if failed is not None:
            raise failed

    def close(self) -> None:
        """Forget what is pending and destroy the fences; the caller has waited for the device."""
        while self._pending:
            done = self._pending.popleft()
            for destroy in done.retired:
                destroy()
            self._fences.append(done.fence)
        for fence in self._fences:
            vk.vkDestroyFence(self.device.handle, fence)
        self._fences, self._staging, self._free, self._upload_kept = [], [], [], []
        self._uploads, self._ahead, self._following = None, [], 0
