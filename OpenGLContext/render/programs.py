"""Shader programs: what the engine asks of the current backend.

A program is made from a :class:`~OpenGLContext.render.device.ProgramDescription`, the source
text of each stage.  The backend runs its text step over each stage, compiles, binds the
vertex attribute locations the caller names, links, and points the program's uniform blocks at
the engine's binding points (:mod:`OpenGLContext.render.blocks`), once, at the link.  A stage
the compiler or the linker refuses raises :class:`ProgramError`, which keeps the driver's log
and the source lines the log names.

:class:`ProgramObject` is what the call answers.  Code that holds many programs by name (a
pass's lit, unlit and depth programs, the multiview sets) keeps the name, ``program.id``, and
uses the module-level functions below, which take a name or an object.

The module-level functions answer through :func:`OpenGLContext.render.backend.current_gl`.  Code
that holds a context asks ``context.backend`` and calls the same methods, or resolves the
backend once per frame and keeps the method.  This module imports no graphics API.
"""
from __future__ import annotations

import enum
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Optional, Protocol

from OpenGLContext.render.device import ProgramDescription, ShaderStage, ShaderStageSource

__all__ = [
    'MemoryBarrier',
    'ProgramAttribute',
    'ProgramBackend',
    'ProgramError',
    'ProgramObject',
    'ProgramUniform',
    'attribute_location',
    'attribute_names',
    'build_program',
    'create_program',
    'current_program',
    'delete_program',
    'dispatch_compute',
    'info_log',
    'memory_barrier',
    'stage_description',
    'uniform_location',
    'uniform_offsets',
    'use_program',
]

#: How many of the lines a driver's log names are kept with their text.
_KEPT_LINES = 4

#: The line of a driver's log that names a source line: ``0:12(4)`` (Mesa), ``0(12)`` (NVIDIA)
#: and ``ERROR: 0:12`` (AMD and Intel) all start the line with the source string and the line.
_LOG_LINE = re.compile(r'^\s*(?:ERROR:|WARNING:)?\s*\d+[:(](\d+)[:)(]', re.MULTILINE)


class ProgramError(RuntimeError):
    """The compiler or the linker refused a program.

    ``stage`` is the name of the stage that did not compile (``'vertex'``, ``'fragment'``,
    ``'geometry'``, ``'tess_control'``, ``'tess_evaluation'``, ``'compute'``), ``'link'`` or
    ``'validate'``.  ``log`` is the driver's message and ``source`` the stage's text as the
    caller wrote it.  ``lines`` holds ``(number, text)`` for each line of ``source`` the log
    names, numbered from 1, and the message shows them under the log.
    """

    def __init__(self, stage: str, log: str, source: str = '', label: str = '') -> None:
        self.stage = stage
        self.log = log
        self.source = source
        self.label = label
        self.lines = tuple(_named_lines(log, source))
        super().__init__(self._describe())

    def _describe(self) -> str:
        what = '%s stage' % (self.stage,) if self.stage not in ('link', 'validate') else self.stage
        head = '%s%s: %s' % ('%s ' % (self.label,) if self.label else '', what, self.log.strip())
        shown = ''.join('\n%5d | %s' % (number, text) for number, text in self.lines)
        return head + shown


def _named_lines(log: str, source: str) -> list[tuple[int, str]]:
    """The ``(number, text)`` of the lines of ``source`` that ``log`` names, in the order it names them."""
    if not source:
        return []
    text = source.split('\n')
    found: list[tuple[int, str]] = []
    for match in _LOG_LINE.finditer(log):
        number = int(match.group(1))
        if 1 <= number <= len(text) and number not in (n for n, _ in found):
            found.append((number, text[number - 1]))
            if len(found) == _KEPT_LINES:
                break
    return found


class MemoryBarrier(enum.Flag):
    """What a compute dispatch wrote that a later command reads: the barrier between them names it."""

    VERTEX_ATTRIBUTES = enum.auto()
    COMMAND = enum.auto()
    BUFFER_UPDATE = enum.auto()
    STORAGE_BUFFER = enum.auto()
    UNIFORM_BUFFER = enum.auto()


@dataclass(frozen=True)
class ProgramUniform:
    """One active uniform: its GLSL ``kind`` (``'vec3'``, ``'sampler2D'``), its ``size`` (the length of an array, else 1), and its ``location``.

    ``array`` is True for a uniform declared as an array, of one element or more.
    """

    name: str
    kind: str
    size: int
    location: int
    array: bool = False


@dataclass(frozen=True)
class ProgramAttribute:
    """One active vertex input: its GLSL ``kind``, the ``size`` of an array of it, and the ``location`` it reads at."""

    name: str
    kind: str
    size: int
    location: int


class ProgramObject(Protocol):
    """A linked program of a GL-family backend.

    Every method runs on the thread that has the program's context current.  Programs are shared between
    contexts of a group like buffers and textures.  The queries answer from what the driver reported at the link,
    which a program does not change afterwards.
    """

    #: The program's name; 0 once deleted.
    id: int
    #: The stages the program was linked from, in the order they were given.
    stages: tuple[ShaderStage, ...]

    def __int__(self) -> int:
        """The program's name, so an object is accepted where the name-taking calls want an ``int``."""

    def use(self) -> None:
        """Make this the program draws and dispatches run.  After :meth:`delete` it makes none."""

    def delete(self) -> None:
        """Delete the program; a second call does nothing, and :attr:`id` is 0 afterwards."""

    def validate(self) -> None:
        """Check the program against the state in force; :class:`ProgramError` of stage ``'validate'`` where it cannot run."""

    def uniform_location(self, name: str) -> int:
        """The location of the uniform ``name``, or -1 where the program has no such active uniform; asked of the driver once."""

    def attribute_location(self, name: str) -> int:
        """The location the vertex input ``name`` reads at, or -1."""

    def uniforms(self) -> Mapping[str, ProgramUniform]:
        """The active uniforms by name, an array under its name without ``[0]``; blocks' members are not listed."""

    def attributes(self) -> Mapping[str, ProgramAttribute]:
        """The active vertex inputs by name; the built-in ``gl_`` inputs are not listed."""


class ProgramBackend(Protocol):
    """The calls on programs that a GL-family backend answers; see :class:`~OpenGLContext.render.backend.GLFamilyBackend`.

    Threading and context: every method runs on the thread that has the API's context current.  A program is
    named by an ``int``; a name the context does not know raises
    :attr:`~OpenGLContext.render.backend.GLFamilyBackend.api_error` from the name-taking calls, and 0 is no program.

    Errors: a stage or a link the compiler refuses raises :class:`ProgramError`.  Every other refusal is the API's own error.

    The caller guarantees the context is current and passes names of its own programs.  The backend guarantees
    that a failed :meth:`create_program` leaves no program or shader object behind.
    """

    def create_program(
        self, description: ProgramDescription, attributes: Optional[Mapping[str, int]] = None,
        blocks: object = None, validate: bool = False, outputs: Sequence[str] = (),
    ) -> ProgramObject:
        """Compile and link ``description``, the source text of each stage.

        The text of each stage goes through the backend's text step (``translate_shader``) first, so a
        desktop backend compiles it as written and an ES backend compiles its translation, with the author's line numbers kept.
        ``attributes`` gives the location of each named vertex input, which a ``layout(location = n)`` in the source outranks.
        The blocks of the engine's registry are pointed at their binding points at the link, and ``blocks``
        is a further :class:`~OpenGLContext.render.uniforms.BlockRegistry` pointed the same way.  ``validate``
        validates the linked program against the current state.  ``outputs`` names fragment outputs bound to colour 0, and is
        ignored by an API that has no binding by name (ES binds by ``layout(location)``).

        :class:`ProgramError` carries the stage that failed (``'vertex'``, ``'fragment'``, ``'link'``, ``'validate'`` and the
        rest), the driver's log, the source and the source lines the log names, including a stage whose text names something
        the device lacks (the :class:`~OpenGLContext.render.shading.ShaderDialectError` is its ``__cause__``).  ``RuntimeError``
        where a block's size is not its layout's.
        """

    def use_program(self, program: int) -> None:
        """Make the program named ``program`` the one draws and dispatches run; 0 is none."""

    def current_program(self) -> int:
        """The name of the program in use, 0 for none."""

    def delete_program(self, program: int) -> None:
        """Delete the program named ``program``; 0 is ignored.  The driver keeps one that is in use until it is not."""

    def uniform_location(self, program: int, name: str) -> int:
        """The location of the uniform ``name`` in the program named ``program``, or -1 where it has no such active uniform."""

    def attribute_location(self, program: int, name: str) -> int:
        """The location of the vertex input ``name`` in the program named ``program``, or -1."""

    def dispatch_compute(self, x: int, y: int = 1, z: int = 1) -> None:
        """Run the compute program in use over ``x`` by ``y`` by ``z`` work groups.

        Needs the ``compute`` capability.  The caller issues a :meth:`memory_barrier` before anything reads what the groups wrote.
        """

    def memory_barrier(self, barriers: MemoryBarrier) -> None:
        """Make what compute programs wrote visible to the commands ``barriers`` names; the flags may be combined."""

    def info_log(self, program: int) -> str:
        """The driver's log of the program named ``program``, empty where it has none."""

    def attribute_names(self, program: int) -> list[str]:
        """The names of the vertex inputs the program named ``program`` reads, in the driver's order."""

    def uniform_offsets(self, program: int, names: Sequence[str]) -> dict[str, int]:
        """The byte offset the driver gave each of ``names`` in its uniform block, in the program named ``program``.

        A name the program has no active member for is left out, so the answer is empty where none has one; ``name[0]`` names an
        array's first element.
        """


def stage_description(*stages: tuple[ShaderStage, str], label: str = '') -> ProgramDescription:
    """A :class:`~OpenGLContext.render.device.ProgramDescription` of ``(stage, text)`` pairs."""
    return ProgramDescription(tuple(ShaderStageSource(stage, text) for stage, text in stages), label)


def _backend() -> ProgramBackend:
    from OpenGLContext.render.backend import current_gl
    return current_gl()


def create_program(
    description: ProgramDescription, attributes: Optional[Mapping[str, int]] = None,
    blocks: object = None, validate: bool = False, outputs: Sequence[str] = (),
) -> ProgramObject:
    """Compile and link ``description`` on the current backend.

    ``attributes`` gives the location of each named vertex input; a ``layout(location = n)`` in
    the source outranks it.  The blocks of the engine's registry are pointed at their binding
    points; ``blocks`` is a further :class:`~OpenGLContext.render.uniforms.BlockRegistry` whose
    blocks are pointed at theirs as well, as the multiview programs' view block is.  ``validate``
    validates the linked program against the current state, which a program with samplers of
    several kinds on one unit fails.  ``outputs`` names fragment outputs bound to colour 0
    on an API that binds them by name.  Raises :class:`ProgramError` where a stage or the link
    is refused, including a stage whose source names something the device lacks (the
    :class:`~OpenGLContext.render.shading.ShaderDialectError` is its ``__cause__``), and
    ``RuntimeError`` where a block's size is not its layout's.
    """
    return _backend().create_program(description, attributes, blocks, validate, outputs)


def build_program(
    *, vertex: Optional[str] = None, fragment: Optional[str] = None, geometry: Optional[str] = None,
    compute: Optional[str] = None, attributes: Optional[Mapping[str, int]] = None, blocks: object = None,
    validate: bool = False, outputs: Sequence[str] = (), label: str = '',
) -> ProgramObject:
    """:func:`create_program` for the stages named as keywords: vertex with fragment and optional geometry, or compute alone."""
    stages = [(kind, text) for kind, text in (
        (ShaderStage.VERTEX, vertex), (ShaderStage.GEOMETRY, geometry),
        (ShaderStage.FRAGMENT, fragment), (ShaderStage.COMPUTE, compute)) if text is not None]
    return create_program(stage_description(*stages, label=label), attributes, blocks, validate, outputs)


def use_program(program: int) -> None:
    """Make the program named ``program`` the one draws run; 0 is none."""
    _backend().use_program(program)


def current_program() -> int:
    """The name of the program in use, 0 for none."""
    return _backend().current_program()


def delete_program(program: int) -> None:
    """Delete the program named ``program``."""
    _backend().delete_program(program)


def uniform_location(program: int, name: str) -> int:
    """The location of the uniform ``name`` in the program named ``program``, or -1."""
    return _backend().uniform_location(program, name)


def attribute_location(program: int, name: str) -> int:
    """The location of the vertex input ``name`` in the program named ``program``, or -1."""
    return _backend().attribute_location(program, name)


def attribute_names(program: int) -> list[str]:
    """The names of the vertex inputs the program named ``program`` reads, built-in ones included."""
    return _backend().attribute_names(program)


def uniform_offsets(program: int, names: Sequence[str]) -> dict[str, int]:
    """The byte offset the driver gave each of ``names`` in its uniform block, in the program named ``program``.

    A name the program has no active member for is left out; ``name[0]`` names an array's first element.
    """
    return _backend().uniform_offsets(program, names)


def info_log(program: int) -> str:
    """The driver's log of the program named ``program``."""
    return _backend().info_log(program)


def dispatch_compute(x: int, y: int = 1, z: int = 1) -> None:
    """Run the compute program in use over ``x`` by ``y`` by ``z`` work groups."""
    _backend().dispatch_compute(x, y, z)


def memory_barrier(barriers: MemoryBarrier) -> None:
    """Make what compute programs wrote visible to the commands ``barriers`` names."""
    _backend().memory_barrier(barriers)
