"""What a Vulkan device's resources are and which submissions use them, kept so that a fault can name a resource.

``OPENGLCONTEXT_VULKAN_AUDIT=1`` makes a device keep a :class:`DeviceAudit`.  It records, for every buffer, texture,
bind group, pipeline and acceleration structure, where in the program it was made, the range of a memory block it holds
and the submissions that have used it, and it checks three rules:

* A resource is destroyed only after every submission and every command buffer being recorded that uses it has run or
  been abandoned.  A destruction that breaks the rule raises :class:`LifetimeError`.
* The host writes a buffer in place only where every submission that uses it has run.  A write that breaks the
  rule raises :class:`LifetimeError`.
* A submission uses only what it holds.  A command that names a resource that the frame it is recorded in does not keep alive (or that
  the uploads it is recorded in do not keep, with the staging they read) raises :class:`LifetimeError` at the submit.

When the driver reports the device lost, the audit writes the last submissions and the table of memory blocks to the log,
with the address of each block, so that the address of a GPU page fault falls in a named allocation or in a block with
nothing in it.  ``OPENGLCONTEXT_VULKAN_AUDIT=serial`` also waits for each submission before the next is made, which
reports a device lost at the submission that lost it.  ``log`` logs a violation and carries on, so that the work
that breaks a rule can be run to the fault it causes.

Nothing here runs unless the audit is on.
"""
from __future__ import annotations

import collections
import dataclasses
import json
import logging
import os
import sys
import tempfile
import weakref
from collections.abc import Callable, Iterable, Iterator, Sequence
from typing import Any, Optional

from OpenGLContext import atomicfiles, renderoptions

__all__ = ['AUDIT_VARIABLE', 'DUMP_VARIABLE', 'DeviceAudit', 'LifetimeError', 'audit_mode', 'caller', 'install_command_hooks', 'locate_in',
           'release_command_hooks', 'uninstall_command_hooks']

log = logging.getLogger(__name__)

#: ``1`` turns the audit on; ``serial`` also waits for every submission; ``log`` logs a violation where ``1`` raises.
AUDIT_VARIABLE = 'OPENGLCONTEXT_VULKAN_AUDIT'

#: Where the report of a lost device is written, ``{pid}`` standing for the process; the system temporary directory by default.
DUMP_VARIABLE = 'OPENGLCONTEXT_VULKAN_AUDIT_FILE'

#: How many submissions the journal holds, and how many released allocations the address table remembers.
JOURNAL_LENGTH = 256
RELEASED_LENGTH = 4096
#: The last submissions whose dump lists what their commands read, and how many of those each lists.
READS_ENTRIES = 16
READS_LISTED = 200

#: The source files whose frames are skipped when a resource names the place that made it.
_OWN_FILES = ('backends/vulkan/audit.py', 'backends/vulkan/device.py', 'backends/vulkan/acceleration.py',
              'backends/vulkan/submission.py', 'backends/vulkan/memory.py', 'backends/vulkan/resources.py', 'backends/vulkan/pipelines.py',
              'backends/vulkan/queries.py', 'backends/vulkan/encoders.py', 'backends/vulkan/frame.py')


class LifetimeError(RuntimeError):
    """A resource was released while a submission uses it, used after it was released, or used without being held."""


def audit_mode(value: Optional[str] = None) -> str:
    """``''`` for no audit, ``'on'``, ``'serial'`` or ``'log'``, from ``value`` or from :data:`AUDIT_VARIABLE`."""
    text = (renderoptions.env_text(AUDIT_VARIABLE) if value is None else value).strip().lower()
    if text in ('', '0', 'off', 'false', 'no'):
        return ''
    return text if text in ('serial', 'log') else 'on'


def caller() -> str:
    """The place outside the backend that is making what the backend is doing, ``file:line function``."""
    return _site(2)


def _site(skip: int = 2) -> str:
    """The first frame outside the backend's own files, ``file:line function``."""
    frame: Any = sys._getframe(skip)
    while frame is not None:
        name = frame.f_code.co_filename.replace('\\', '/')
        if not name.endswith(_OWN_FILES):
            parts = name.split('/')
            return '%s:%d %s' % ('/'.join(parts[-2:]), frame.f_lineno, frame.f_code.co_name)
        frame = frame.f_back
    return '?'


@dataclasses.dataclass(eq=False)
class Record:
    """One resource: what it is, where it was made and what it holds."""

    kind: str
    site: str
    size: int
    created: int
    handle: int = 0
    #: The other Vulkan objects (image views, descriptor sets) that stand for it.
    aliases: tuple[int, ...] = ()
    address: int = 0
    #: ``(block, offset, size)`` of the memory it holds, None for what has none.
    place: Optional[tuple[Any, int, int]] = None
    #: The resources it names, which whatever uses it reads and writes with it: the buffers and images of a bind group.
    parts: tuple[Record, ...] = ()
    #: The resources it needs to live as long as it does, which using it does not read or write: what a structure was built from.
    keeps: tuple[Record, ...] = ()
    #: ``(submitted, completed)`` when it was destroyed.
    released: Optional[tuple[int, int]] = None
    #: The number of the last submission that used it.
    used: int = 0

    def __str__(self) -> str:
        where = '' if self.place is None else ' block %x+%x' % (id(self.place[0]) & 0xFFFFFF, self.place[1])
        state = 'live' if self.released is None else 'released at submission %d (%d had run)' % self.released
        return '%s %d bytes made at submission %d by %s%s, %s' % (self.kind, self.size, self.created, self.site, where, state)


@dataclasses.dataclass(eq=False)
class _Entry:
    """One submission of the journal."""

    number: int
    label: str
    counted: bool
    commands: int
    refs: frozenset[Record]
    #: The part of ``refs`` that the commands read or write.
    reads: frozenset[Record]
    held: int
    site: str


@dataclasses.dataclass(eq=False)
class _Block:
    """A block of device memory, and where the device placed it."""

    key: Any
    size: int
    address: int = 0
    probe: Any = None
    live: bool = True


class DeviceAudit:
    """The records of one device, its journal of submissions and the address table of its memory."""

    def __init__(self, device: Any, serial: bool = False, raising: bool = True) -> None:
        self.device = device
        self.serial = serial
        #: Whether a violation raises :class:`LifetimeError`; where not it is logged and the work goes on, as it does without the audit.
        self.raising = raising
        self._objects: weakref.WeakKeyDictionary[object, Record] = weakref.WeakKeyDictionary()
        self._handles: dict[int, Record] = {}
        #: The records each command buffer being recorded uses: all it needs alive, and the part of them it reads or writes.
        self._recording: dict[int, tuple[set[Record], set[Record]]] = {}
        self._pending: collections.deque[_Entry] = collections.deque()
        self.journal: collections.deque[_Entry] = collections.deque(maxlen=JOURNAL_LENGTH)
        self.blocks: dict[Any, _Block] = {}
        #: What the next submission is called in the journal; where its frame was begun.
        self.label = ''
        self._released: collections.deque[Record] = collections.deque(maxlen=RELEASED_LENGTH)
        #: The violations found, each as the message of the error raised for it.
        self.violations: list[str] = []

    def _violation(self, message: str) -> None:
        self.violations.append(message)
        if self.raising:
            raise LifetimeError(message)
        log.error('%s', message)

    # -- what exists -------------------------------------------------------------------

    def track(self, resource: object, kind: str, *, handle: int = 0, size: int = 0, address: int = 0,
              place: Optional[tuple[Any, int, int]] = None, parts: Iterable[object] = ()) -> Record:
        """Make the record of ``resource``, which names the Vulkan object ``handle`` and holds ``parts``."""
        record = Record(kind, _site(), size, self.device.timeline.submitted, handle=int(handle), address=address, place=place,
                        parts=tuple(self._records_of(parts)))
        self._objects[resource] = record
        if handle:
            self._handles[int(handle)] = record
        return record

    def alias(self, handle: int, resource: object) -> None:
        """Say that the Vulkan object ``handle`` (an image view, say) is used as ``resource`` is."""
        record = self._objects.get(resource)
        if record is not None:
            self._handles[int(handle)] = record
            record.aliases += (int(handle),)

    def hold(self, resource: object, parts: Iterable[object], keeps: Iterable[object] = ()) -> None:
        """Say that ``resource`` names ``parts`` from now on, so that whatever uses it uses them, and needs ``keeps`` alive."""
        record = self._objects.get(resource)
        if record is not None:
            record.parts = tuple(self._records_of(parts))
            record.keeps = tuple(self._records_of(keeps))

    def _records_of(self, things: Iterable[object]) -> Iterator[Record]:
        for each in things:
            if isinstance(each, (list, tuple)):
                yield from self._records_of(each)
                continue
            if isinstance(each, Record):
                yield each
                continue
            try:
                found = self._objects.get(each)
            except TypeError:
                continue
            if found is not None:
                yield found

    def record_of(self, resource: object) -> Optional[Record]:
        """The record of ``resource``, None where it has none."""
        return self._objects.get(resource)

    @staticmethod
    def closure(records: Iterable[Record], reads: bool = False) -> set[Record]:
        """``records`` and everything they hold, and what that holds; with ``reads``, only what using them reads or writes."""
        found: set[Record] = set()
        stack = list(records)
        while stack:
            each = stack.pop()
            if each not in found:
                found.add(each)
                stack.extend(each.parts)
                if not reads:
                    stack.extend(each.keeps)
        return found

    # -- memory ------------------------------------------------------------------------

    def block_made(self, handle: Any, key: Any, size: int, probe: Any = None, address: int = 0) -> None:
        """Remember a block of device memory, and the address its first byte has where the device could say."""
        self.blocks[handle] = _Block(key, size, address, probe)

    def block_freed(self, handle: Any) -> Any:
        """Say that a block was given back to the driver; the probe buffer made at its start, which is to be destroyed first."""
        found = self.blocks.get(handle)
        if found is None:
            return None
        found.live = False
        probe, found.probe = found.probe, None
        return probe

    # -- commands ----------------------------------------------------------------------

    def begin(self, commands: Any) -> None:
        """Start the set of what the command buffer ``commands`` uses."""
        self._recording[int(commands)] = (set(), set())
        _RECORDERS[int(commands)] = self

    def uses(self, commands: Any, handles: Iterable[object]) -> None:
        """Say that ``commands`` use the Vulkan objects ``handles`` (integers among them), and what each holds."""
        found = self._recording.get(int(commands))
        if found is None:
            return
        for each in handles:
            if isinstance(each, int):
                record = self._handles.get(int(each))
                if record is not None:
                    self._reach(found, record)

    def uses_resources(self, commands: Any, resources: Iterable[object]) -> None:
        """Say that ``commands`` use ``resources``, and what each holds."""
        found = self._recording.get(int(commands))
        if found is not None:
            for record in self._records_of(resources):
                self._reach(found, record)

    def _reach(self, into: tuple[set[Record], set[Record]], record: Record) -> None:
        for each in self.closure([record]):
            if each.released is not None:
                message = 'used after it was released (through %s): %s' % (
                    ', '.join('0x%x' % (handle,) for handle in (record.handle, *record.aliases) if handle) or 'what it holds', each)
                self._violation(message)
            into[0].add(each)
        into[1].update(self.closure([record], reads=True))

    def abandon(self, commands: Any) -> None:
        """Forget the set of ``commands``, which will not be submitted."""
        self._recording.pop(int(commands), None)
        _RECORDERS.pop(int(commands), None)

    # -- submissions -------------------------------------------------------------------

    def submitted(self, number: int, groups: Sequence[tuple[Sequence[Any], Sequence[object]]], kept: Iterable[object], counted: bool,
                  waited: bool = False) -> None:
        """Record submission ``number``, which runs the command buffers of ``groups`` and holds ``kept`` until it has run.

        A group is a list of command buffers and what they hold: what a frame keeps, or what the uploads before it keep and the
        staging they read.  Raises :class:`LifetimeError` where a group's commands use a resource that neither its own holds nor what those
        hold name, unless the caller ``waited`` for the submission, which then needs nothing held.  What another group of the submission holds
        does not count: a frame that names a buffer it does not keep is refused though the uploads of the same submission keep it.
        """
        used: set[Record] = set()
        read: set[Record] = set()
        unheld: set[Record] = set()
        for commands, holds in groups:
            group_used: set[Record] = set()
            for each in commands:
                found = self._recording.pop(int(each), None)
                if found is not None:
                    group_used |= found[0]
                    read |= found[1]
                _RECORDERS.pop(int(each), None)
            used |= group_used
            if not waited:
                held = self.closure(self._records_of(holds))
                unheld.update(each for each in group_used if each not in held and each.kind not in _FREE_KINDS)
        for each in read:
            each.used = number
        entry = _Entry(number, '%s %s' % ('frame' if counted else 'uncounted', self.label), counted,
                       sum(len(each) for each, _holds in groups),
                       frozenset(used), frozenset(read), len(self.closure(self._records_of(kept))), _site())
        self._pending.append(entry)
        self.journal.append(entry)
        if unheld:
            message = 'submission %d uses what it does not hold: %s' % (
                number, '; '.join(str(each) for each in sorted(unheld, key=lambda found: found.created)[:8]))
            self._violation(message)

    def completed(self, number: int) -> None:
        """Say that submission ``number`` and every one before it have run."""
        while self._pending and self._pending[0].number <= number:
            self._pending.popleft()

    # -- release -----------------------------------------------------------------------

    def release(self, resource: object) -> None:
        """Check that nothing running or recording uses ``resource``, which is about to be destroyed."""
        record = self._objects.get(resource)
        if record is not None:
            self.released(record)

    def released(self, record: Record) -> None:
        """Check that nothing running or recording uses ``record``, which is about to be destroyed, and note its end."""
        timeline = self.device.timeline
        if self.device.closing:
            return
        # A frame collected without being submitted never runs: its commands are given up before they are asked what they use.
        self.device.reap_abandoned()
        users = [entry.number for entry in self._pending if record in entry.refs and entry.number > timeline.completed]
        recording = any(record in found[0] for found in self._recording.values())
        record.released = (timeline.submitted, timeline.completed)
        for handle in (record.handle, *record.aliases):
            if handle and self._handles.get(handle) is record:
                del self._handles[handle]
        self._released.append(record)
        if users or recording:
            message = 'released while %s uses it: %s' % (
                'submissions %s' % (users,) if users else 'a command buffer being recorded', record)
            self._violation(message)

    def host_write(self, resource: object) -> None:
        """Check that no submission that has yet to run uses ``resource``, which the host is about to write.

        Raises :class:`LifetimeError` where one does: the GPU reads the bytes while they change.
        """
        record = self._objects.get(resource)
        if record is None or not record.used:
            return
        timeline = self.device.timeline
        if not timeline.finished(record.used):
            message = 'written by the host while submission %d, which has yet to run, uses it (the buffer is marked used by %s): %s' % (
                record.used, getattr(resource, 'used', '?'), record)
            self._violation(message)

    def checked(self, resource: object, destroy: Callable[[], None]) -> Callable[[], None]:
        """``destroy`` preceded by the release check of ``resource``, which has a record from here on."""
        record = self._objects.get(resource)
        if record is None:
            record = self.track(resource, type(resource).__name__)

        def run() -> None:
            self.released(record)
            destroy()

        return run

    # -- reports -----------------------------------------------------------------------

    def locate(self, address: int) -> str:
        """What holds the device address ``address``: the block, and the allocations that have had the bytes."""
        lines = []
        for handle, block in self.blocks.items():
            if block.address and block.address <= address < block.address + block.size:
                offset = address - block.address
                lines.append('block %s at 0x%x size %d (%s, %s) offset 0x%x' % (
                    handle, block.address, block.size, block.key, 'live' if block.live else 'freed', offset))
                for record in self._everything():
                    if record.place is not None and record.place[0] == handle:
                        _block, at, size = record.place
                        if at <= offset < at + size:
                            lines.append('    %s' % (record,))
        return '\n'.join(lines) or 'no block holds 0x%x' % (address,)

    def _everything(self) -> Iterator[Record]:
        yield from self._released
        yield from set(self._objects.values())

    def dump(self, path: Optional[str] = None) -> str:
        """Write every block and every allocation made, live or released, as JSON to ``path``; the path.

        ``path`` defaults to :data:`DUMP_VARIABLE`, and then to a file of the system temporary directory.
        """
        path = path or renderoptions.env_text(DUMP_VARIABLE) or os.path.join(tempfile.gettempdir(), 'vulkan-audit-{pid}.json')
        path = path.replace('{pid}', str(os.getpid()))
        numbers = {handle: number for number, handle in enumerate(self.blocks)}
        last = self.device.timeline.submitted
        document = {
            'blocks': [{'block': numbers[handle], 'address': block.address, 'size': block.size, 'key': str(block.key), 'live': block.live}
                       for handle, block in self.blocks.items()],
            'allocations': [
                {'kind': each.kind, 'site': each.site, 'size': each.size, 'created': each.created, 'used': each.used,
                 'released': each.released, 'block': numbers.get(each.place[0], -1) if each.place else -1,
                 'offset': each.place[1] if each.place else 0}
                for each in self._everything() if each.place is not None],
            'journal': [{'number': each.number, 'label': each.label, 'counted': each.counted, 'site': each.site,
                         'reads': sorted(str(found) for found in each.reads)[:READS_LISTED] if each.number > last - READS_ENTRIES else []}
                        for each in self.journal],
        }
        return atomicfiles.write_text(path, json.dumps(document))

    def report(self, address: Optional[int] = None, dump: bool = False) -> str:
        """The last submissions, and the allocation that holds ``address`` where it is given; ``dump`` also writes :meth:`dump`."""
        lines = ['Vulkan audit: %d submitted, %d run, %d violations' % (
            self.device.timeline.submitted, self.device.timeline.completed, len(self.violations))]
        for entry in self.journal:
            lines.append('  submission %d %s %d command buffers, %d resources used, %d held, submitted by %s' % (
                entry.number, entry.label, entry.commands, len(entry.refs), entry.held, entry.site))
        lines.append('  memory blocks: %d, %d live' % (len(self.blocks), sum(1 for each in self.blocks.values() if each.live)))
        if address is not None:
            lines.append(self.locate(address))
        if dump:
            lines.append('  allocations written to %s; find a fault address in them with python -m %s FILE ADDRESS' % (self.dump(), __name__))
        return '\n'.join(lines)


def locate_in(document: dict[str, Any], address: int) -> list[str]:
    """The block of a :meth:`DeviceAudit.dump` that holds ``address``, and the allocations that have had its bytes."""
    lines = []
    for block in document['blocks']:
        if block['address'] and block['address'] <= address < block['address'] + block['size']:
            offset = address - block['address']
            lines.append('block %d (%s, %s) at 0x%x, offset 0x%x' % (
                block['block'], block['key'], 'live' if block['live'] else 'freed', block['address'], offset))
            for each in document['allocations']:
                if each['block'] == block['block'] and each['offset'] <= offset < each['offset'] + each['size']:
                    state = 'live' if each['released'] is None else 'released at submission %d (%d had run)' % tuple(each['released'])
                    lines.append('    %s of %d bytes made at submission %d by %s, %s, last used by submission %d' % (
                        each['kind'], each['size'], each['created'], each['site'], state, each['used']))
    return lines or ['no block holds 0x%x' % (address,)]


# -- what the commands name ----------------------------------------------------------

#: The commands that name a buffer, an image, a pipeline or a descriptor set by handle.
_HANDLE_COMMANDS = (
    'vkCmdBindPipeline', 'vkCmdBindDescriptorSets', 'vkCmdBindVertexBuffers', 'vkCmdBindIndexBuffer',
    'vkCmdDrawIndirect', 'vkCmdDrawIndexedIndirect', 'vkCmdDispatchIndirect', 'vkCmdCopyBuffer', 'vkCmdCopyImage',
    'vkCmdCopyBufferToImage', 'vkCmdCopyImageToBuffer', 'vkCmdBlitImage', 'vkCmdClearColorImage',
    'vkCmdClearDepthStencilImage',
)

#: The device that is recording each command buffer.
_RECORDERS: dict[int, DeviceAudit] = {}

_ORIGINALS: dict[str, Any] = {}
#: How many audited devices are open, which the hooks stay installed for.
_HOOKED = [0]


def ints_of(*things: Any) -> Iterator[int]:
    """The integers in ``things``, each a number or lists and tuples of them, at any depth."""
    for thing in things:
        if isinstance(thing, int):
            yield int(thing)
        elif isinstance(thing, (list, tuple)):
            yield from ints_of(*thing)


def _watching(command: Any) -> Callable[..., Any]:
    def watched(commands: Any, *arguments: Any, **keywords: Any) -> Any:
        recorder = _RECORDERS.get(int(commands))
        if recorder is not None:
            recorder.uses(commands, [number for each in arguments for number in ints_of(each)])
        return command(commands, *arguments, **keywords)

    return watched


def install_command_hooks() -> None:
    """Make the commands that name resources by handle tell the audit of the device recording them; made once for the process and
    taken off by :func:`release_command_hooks` when the last audited device has closed."""
    from OpenGL import vk  # noqa: PLC0415 only an audited device needs the commands
    _HOOKED[0] += 1
    if _ORIGINALS:
        return
    for name in _HANDLE_COMMANDS:
        original = getattr(vk, name)
        _ORIGINALS[name] = original
        setattr(vk, name, _watching(original))


def release_command_hooks() -> None:
    """An audited device has closed; the commands are put back as they were where it was the last."""
    _HOOKED[0] = max(0, _HOOKED[0] - 1)
    if not _HOOKED[0]:
        uninstall_command_hooks()


def uninstall_command_hooks() -> None:
    """Put the commands back as they were."""
    from OpenGL import vk  # noqa: PLC0415 as the install
    for name, original in _ORIGINALS.items():
        setattr(vk, name, original)
    _ORIGINALS.clear()
    _HOOKED[0] = 0


def main(arguments: Sequence[str]) -> int:
    """``python -m OpenGLContext.backends.vulkan.audit FILE ADDRESS...``: what held each address of a fault, from the file a lost device wrote."""
    if len(arguments) < 2:
        print(main.__doc__)
        return 2
    with open(arguments[0], encoding='utf-8') as source:
        document = json.load(source)
    for text in arguments[1:]:
        print('0x%x' % int(text, 0))
        for line in locate_in(document, int(text, 0)):
            print(line)
    return 0


#: Kinds the commands name that no submission needs to hold: a pipeline layout is part of its pipeline.
_FREE_KINDS = frozenset({'layout'})


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
