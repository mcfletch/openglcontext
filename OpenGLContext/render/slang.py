"""Slang shader modules, translated for the devices that draw them: WGSL for WebGPU, SPIR-V for Vulkan.

A module is ``<name>.slang`` in :data:`SLANG_DIR`, with its entry points marked
``[shader(...)]``.  What modules share is in files named ``_<name>.slang``,
which they ``#include``.  :func:`module_program` makes the program of a module for a
device.  Each module is built into :data:`COMPILED_DIR` in each variant it
declares::

    python -m OpenGLContext.render.slang

The release workflow builds them into the wheel, so an installed engine needs no
compiler.  The built files are not in version control: a source checkout builds
them with that command.

A module whose sources are newer than the built ones, or a variant that was not
built, is compiled as it is asked for where ``slangc`` is on ``PATH`` or named
by :data:`COMPILER_VARIABLE`.  A translation is kept in the user's cache
(:mod:`OpenGLContext.diskcache`) under the text of the module and of the files
it includes, so a build and a compile on demand run ``slangc`` only for the
modules a change reaches.  Every module is the output of one ``slangc``
release, :data:`COMPILER_VERSION`, which the manifest records: a ``slangc``
that reports another version is refused, by the build and by a compile on
demand, since two releases translate the same source differently.

Conventions of the engine's modules:

* Matrices are column major, and ``mul(matrix, vector)`` transforms a column
  vector by the matrix as the engine uploads it.
* Vertex and instance numbers are ``SV_VulkanVertexID`` and
  ``SV_VulkanInstanceID``, which count from the draw's base on every API.
* A texture read inside a loop says its gradients (``SampleGrad``), taken before the loop, or its level
  (``SampleLevel``).  D3D12's FXC, which compiles WebGPU's shaders on Windows, refuses a loop that takes an implicit
  derivative (error X3511).
* A cube map read at a level that depends on its neighbouring pixels says the level (``cube_level`` of
  ``_cubes.slang``, with ``SampleLevel``), never gradients: NVIDIA's Vulkan driver reads noise from a cube sampled
  with gradients computed per pixel in the lit shader.
* A constant a pipeline sets is ``[[vk::constant_id(n)]] const``, and is set by
  its name.
* A varying given a location says it twice: ``[[vk::location(n)]]``, which
  ``slangc`` reads for SPIR-V, and a semantic ending in ``n`` (``LOCATION5``),
  which it reads for WGSL.
* A module built with preprocessor definitions says each combination in a line
  ``// variants: LAYERS=0|1 BLOCKERS=0|1``, and a definition whose variants use
  what WGSL lacks, ray queries say, in ``// spirv only: RAY_SHADOWS=1``, and
  a module that uses it throughout in a line ``// spirv only``.
* A module whose vertex positions are the same, bit for bit, from every pipeline
  that draws them, for a pass that tests depth equal against another's, says
  ``// invariant: position``.  ``slangc`` has no spelling for WGSL's
  ``@invariant`` or SPIR-V's ``Invariant``, so the translated module is given them.
* SPIR-V is translated without optimization, which would inline every function
  into each entry point of a module; the driver optimizes each pipeline.

``slangc`` writes the negation of a vector in WGSL as ``vecN(0) - operand``
without parentheses about the operand, which is then not negated as a whole;
:func:`load` adds them.
"""
from __future__ import annotations

import concurrent.futures
import dataclasses
import hashlib
import itertools
import json
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from typing import Optional, Union

import numpy as np

from OpenGLContext import atomicfiles, diskcache, renderoptions
from OpenGLContext.render.device import (
    Device, DeviceUnavailable, ProgramDescription, ShaderStage, ShaderStageSource, SourceProgram,
)

__all__ = [
    'COMPILED_DIR', 'COMPILER_VARIABLE', 'COMPILER_VERSION', 'LANGUAGES', 'SLANG_DIR', 'CompiledModule', 'build',
    'compiler_found', 'compiler_version', 'current', 'digest', 'forget', 'languages_of', 'load', 'module_program', 'sources', 'stage_modules', 'variant_name', 'variants',
]

_SHADERS = pathlib.Path(__file__).resolve().parent.parent / 'shaders'

#: Where the engine's Slang sources are.
SLANG_DIR = _SHADERS / 'slang'
#: Where their WGSL and SPIR-V are built to.
COMPILED_DIR = _SHADERS / 'compiled'

#: Names the ``slangc`` that compiles, where it is not on ``PATH``.
COMPILER_VARIABLE = 'OPENGLCONTEXT_SLANGC'
#: The ``slangc`` release every module is built with, as ``slangc -v`` reports it.  2026.24.2 writes WGSL that passes a uniform
#: block to a function by pointer, which WebGPU refuses.
COMPILER_VERSION = '2026.24'

#: The language a device takes, and the suffix of the file it is built into.
LANGUAGES = {'wgsl': 'wgsl', 'spirv': 'spv'}

_MANIFEST = 'manifest.json'
_CONSTANT = re.compile(r'\[\[vk::constant_id\((\d+)\)\]\]\s*(?:static\s+)?const\s+(\w+)\s+(\w+)')
_VARIANTS = re.compile(r'^//\s*variants:\s*(.+)$', re.MULTILINE)
_SPIRV_ONLY = re.compile(r'^//\s*spirv only:\s*(.+)$', re.MULTILINE)
_SPIRV_MODULE = re.compile(r'^//\s*spirv only\s*$', re.MULTILINE)
_INCLUDE = re.compile(r'^\s*#include\s+"([^"]+)"', re.MULTILINE)
_INVARIANT = re.compile(r'^//\s*invariant:\s*position\s*$', re.MULTILINE)
#: SPIR-V's opcodes and decorations that make a position invariant.
_OP_DECORATE, _OP_MEMBER_DECORATE = 71, 72
_BUILT_IN, _POSITION, _INVARIANT_DECORATION = 11, 0, 18
_NEGATED_VECTOR = re.compile(r'vec[234]<\w+>\(0\) - ')

_loaded: dict[tuple[str, str, str, str], CompiledModule] = {}
_digests: dict[str, str] = {}
_versions: dict[tuple[str, int, int], str] = {}


@dataclasses.dataclass(frozen=True)
class CompiledModule:
    """A module in one language: WGSL text or SPIR-V bytes, and its constants as ``(name, id, type)``."""

    code: Union[str, bytes]
    constants: tuple[tuple[str, int, str], ...]


def _compiler_on_path() -> Optional[str]:
    named = renderoptions.env_text(COMPILER_VARIABLE).strip()
    return shutil.which(named or 'slangc')


def compiler_version(compiler: str) -> str:
    """The release the ``slangc`` at ``compiler`` reports, as ``slangc -v`` prints it."""
    status = os.stat(compiler)
    key = (os.path.realpath(compiler), status.st_mtime_ns, status.st_size)
    found = _versions.get(key)
    if found is None:
        done = subprocess.run([compiler, '-v'], capture_output=True, text=True, timeout=60)
        words = (done.stdout + done.stderr).split()
        found = _versions[key] = words[0] if words else ''
    return found


def compiler_found() -> Optional[str]:
    """The ``slangc`` of :data:`COMPILER_VERSION` on ``PATH`` or named by :data:`COMPILER_VARIABLE`, or None where there is none."""
    compiler = _compiler_on_path()
    if compiler is None or compiler_version(compiler) != COMPILER_VERSION:
        return None
    return compiler


def _no_compiler() -> str:
    """Why there is no compiler: none found, or one of another release."""
    compiler = _compiler_on_path()
    if compiler is None:
        return 'there is no slangc (on PATH, or named by %s)' % (COMPILER_VARIABLE,)
    return 'the slangc at %s is release %s, and the modules are built with %s' % (
        compiler, compiler_version(compiler) or 'unknown', COMPILER_VERSION)


def forget() -> None:
    """Drop what has been loaded, for a process that has changed a source."""
    _loaded.clear()
    _digests.clear()


def sources(directory: pathlib.Path) -> list[pathlib.Path]:
    """The Slang files of ``directory``, by name."""
    return sorted(pathlib.Path(directory).glob('*.slang'))


def digest(directory: pathlib.Path) -> str:
    """What the sources of ``directory`` are, as the hash a built set is checked against."""
    key = str(directory)
    found = _digests.get(key)
    if found is None:
        hashed = hashlib.sha256()
        for path in sources(directory):
            hashed.update(path.name.encode('utf-8') + b'\0')
            hashed.update(path.read_bytes().replace(b'\r\n', b'\n') + b'\0')
        found = _digests[key] = hashed.hexdigest()
    return found


def variant_name(module: str, defines: Mapping[str, int]) -> str:
    """The name a variant is built under: the module, then each definition."""
    return module + ''.join('+%s=%d' % (name, value) for name, value in sorted(defines.items()))


def variants(directory: pathlib.Path) -> dict[str, list[dict[str, int]]]:
    """Each module of ``directory``, a file with entry points whose name does not start ``_``, and the definitions of each variant it declares."""
    found: dict[str, list[dict[str, int]]] = {}
    for path in sources(directory):
        text = path.read_text(encoding='utf-8')
        if path.name.startswith('_') or '[shader(' not in text:
            continue
        asked = _VARIANTS.search(text)
        choices = [[(name, int(value)) for value in values.split('|')]
                   for name, values in (word.split('=') for word in (asked.group(1).split() if asked else ()))]
        found[path.stem] = [dict(combination) for combination in itertools.product(*choices)]
    return found


def languages_of(path: pathlib.Path, defines: Mapping[str, int]) -> list[str]:
    """The languages the variant of the module at ``path`` with ``defines`` is translated to."""
    text = path.read_text(encoding='utf-8')
    if _SPIRV_MODULE.search(text):
        return ['spirv']
    asked = _SPIRV_ONLY.search(text)
    held = {(name, int(value)) for name, value in (word.split('=') for word in (asked.group(1).split() if asked else ()))}
    if held & set(defines.items()):
        return ['spirv']
    return sorted(LANGUAGES)


def _texts(path: pathlib.Path) -> dict[pathlib.Path, str]:
    """The text of the module at ``path`` and of each file it includes, directly or through another."""
    found: dict[pathlib.Path, str] = {}
    pending = [path]
    while pending:
        each = pending.pop(0)
        if each in found or not each.is_file():
            continue
        text = found[each] = each.read_text(encoding='utf-8')
        pending.extend(each.parent / included for included in _INCLUDE.findall(text))
    return found


def _constants(path: pathlib.Path) -> tuple[tuple[str, int, str], ...]:
    """The constants the module at ``path`` and the files it includes declare."""
    found = [(name, int(number), kind) for text in _texts(path).values()
             for number, kind, name in _CONSTANT.findall(re.sub(r'//[^\n]*', '', text))]
    return tuple(sorted(found, key=lambda constant: constant[1]))


def _invariant_spirv(code: bytes) -> bytes:
    """``code`` with every variable and member that is the Position built-in decorated ``Invariant``."""
    words = struct.unpack('<%dI' % (len(code) // 4), code)
    made = list(words[:5])
    at = 5
    while at < len(words):
        count, opcode = words[at] >> 16, words[at] & 0xffff
        instruction = words[at:at + count]
        made.extend(instruction)
        if opcode == _OP_DECORATE and instruction[2:4] == (_BUILT_IN, _POSITION):
            made.extend(((3 << 16) | _OP_DECORATE, instruction[1], _INVARIANT_DECORATION))
        elif opcode == _OP_MEMBER_DECORATE and instruction[3:5] == (_BUILT_IN, _POSITION):
            made.extend(((4 << 16) | _OP_MEMBER_DECORATE, instruction[1], instruction[2], _INVARIANT_DECORATION))
        at += count
    return struct.pack('<%dI' % len(made), *made)


def _translated(path: pathlib.Path, language: str, defines: Mapping[str, int]) -> Union[str, bytes]:
    """The module at ``path`` in ``language``: from the user's cache where the same text was translated before, else compiled."""
    cache = diskcache.default('slang')
    if not cache.enabled:
        return _compile(path, language, defines)
    key = cache.key(COMPILER_VERSION, diskcache.fingerprint('OpenGLContext.render.slang'), language, dict(defines),
                    [(each.name, text) for each, text in _texts(path).items()])

    def compiled() -> diskcache.Entry:
        code = _compile(path, language, defines)
        return diskcache.Entry({'code': np.frombuffer(code.encode('utf-8') if isinstance(code, str) else code, np.uint8)})

    found = cache.fetch(key, compiled).arrays['code'].tobytes()
    return found.decode('utf-8') if language == 'wgsl' else found


def _compile(path: pathlib.Path, language: str, defines: Mapping[str, int]) -> Union[str, bytes]:
    compiler = compiler_found()
    assert compiler is not None, 'compiling follows finding a compiler'
    with tempfile.TemporaryDirectory(prefix='oglc-slang-') as scratch:
        target = os.path.join(scratch, 'module.' + LANGUAGES[language])
        command = [compiler, str(path), '-target', language, '-matrix-layout-column-major',
                   '-I', str(path.parent), '-o', target]
        if language == 'spirv':
            command += ['-fvk-use-entrypoint-name', '-O0']
        for name, value in sorted(defines.items()):
            command.append('-D%s=%d' % (name, value))
        done = subprocess.run(command, capture_output=True, text=True, timeout=600)
        if done.returncode:
            raise ValueError('%s does not compile to %s:\n%s' % (path.name, language, done.stdout + done.stderr))
        with open(target, 'rb') as handle:
            code = handle.read()
    invariant = _INVARIANT.search(path.read_text(encoding='utf-8')) is not None
    if language == 'spirv':
        return _invariant_spirv(code) if invariant else code
    text = _whole_negations(code.decode('utf-8'))
    return text.replace('@builtin(position)', '@invariant @builtin(position)') if invariant else text


def _whole_negations(code: str) -> str:
    """The WGSL ``code`` with the operand of each negated vector in parentheses.

    The operand runs to the end of the expression the negation is written in: the parenthesis or bracket
    that closes about it, or the ``,`` or ``;`` that ends it.
    """
    # From the last, so that what is inserted moves no place still to be read.
    for found in reversed(list(_NEGATED_VECTOR.finditer(code))):
        at, depth = found.end(), 0
        while at < len(code):
            character = code[at]
            if character in '([':
                depth += 1
            elif character in ')]':
                if not depth:
                    break
                depth -= 1
            elif character in ',;' and not depth:
                break
            at += 1
        code = '%s(%s)%s' % (code[:found.end()], code[found.end():at], code[at:])
    return code


def _manifest(compiled: pathlib.Path) -> dict:
    try:
        with open(pathlib.Path(compiled) / _MANIFEST, encoding='utf-8') as handle:
            found = json.load(handle)
    except FileNotFoundError:
        return {}
    return found if isinstance(found, dict) else {}


def current(directory: pathlib.Path = SLANG_DIR, compiled: pathlib.Path = COMPILED_DIR) -> bool:
    """Whether what is built in ``compiled`` was built from the sources ``directory`` holds now."""
    return _manifest(compiled).get('digest') == digest(directory)


def load(module: str, language: str, defines: Optional[Mapping[str, int]] = None,
         directory: pathlib.Path = SLANG_DIR, compiled: pathlib.Path = COMPILED_DIR) -> CompiledModule:
    """``module`` in ``language`` (``wgsl`` or ``spirv``) with ``defines``: as built, or compiled now.

    ``FileNotFoundError`` where there is no such module, ``ValueError`` where it does not compile,
    and :class:`~OpenGLContext.render.device.DeviceUnavailable` where it needs compiling and there
    is no ``slangc``.
    """
    if language not in LANGUAGES:
        raise ValueError('a module is translated to %s, not %r' % (' or '.join(sorted(LANGUAGES)), language))
    directory, compiled = pathlib.Path(directory), pathlib.Path(compiled)
    path = directory / (module + '.slang')
    if not path.is_file():
        raise FileNotFoundError('there is no Slang module %s' % (path,))
    if language not in languages_of(path, defines or {}):
        raise ValueError('%s with %s is not translated to %s' % (module, defines, language))
    name = variant_name(module, defines or {})
    key = (str(directory), str(compiled), name, language)
    found = _loaded.get(key)
    if found is not None:
        return found
    manifest = _manifest(compiled)
    entry = manifest.get('modules', {}).get(name)
    if entry is not None and current(directory, compiled):
        built = compiled / ('%s.%s' % (name, LANGUAGES[language]))
        code: Union[str, bytes] = built.read_bytes()
        if language == 'wgsl':
            code = bytes(code).decode('utf-8')  # type: ignore[arg-type]  # read as bytes above
        constants = tuple((str(a), int(b), str(c)) for a, b, c in entry['constants'])
    elif compiler_found():
        code = _translated(path, language, defines or {})
        constants = _constants(path)
    else:
        raise DeviceUnavailable('the Slang module %s is not built for these sources, and %s' % (name, _no_compiler()))
    found = _loaded[key] = CompiledModule(code, constants)
    return found


def build(directory: pathlib.Path = SLANG_DIR, compiled: pathlib.Path = COMPILED_DIR,
          asked: Optional[Mapping[str, Sequence[Mapping[str, int]]]] = None) -> list[str]:
    """Compile every variant of each module (or of ``asked``) into ``compiled``, in each language; the names built.

    Files of variants that are no longer asked for are removed.  Compilers run side by side, one a processor.
    """
    directory, compiled = pathlib.Path(directory), pathlib.Path(compiled)
    if not compiler_found():
        raise DeviceUnavailable('building the Slang modules needs slangc %s: %s' % (COMPILER_VERSION, _no_compiler()))
    forget()
    compiled.mkdir(parents=True, exist_ok=True)
    modules: dict[str, dict] = {}
    wanted: list[tuple[str, pathlib.Path, str, Mapping[str, int]]] = []
    for module, choices in sorted((variants(directory) if asked is None else asked).items()):
        path = directory / (module + '.slang')
        for defines in choices:
            name = variant_name(module, defines)
            files = {language: '%s.%s' % (name, LANGUAGES[language]) for language in languages_of(path, defines)}
            wanted.extend((file, path, language, defines) for language, file in files.items())
            modules[name] = {'constants': [list(each) for each in _constants(path)], 'files': sorted(files.values())}

    def write(file: str, path: pathlib.Path, language: str, defines: Mapping[str, int]) -> None:
        code = _translated(path, language, defines)
        atomicfiles.write_bytes(str(compiled / file), code.encode('utf-8') if isinstance(code, str) else code)

    with concurrent.futures.ThreadPoolExecutor(os.cpu_count() or 1) as pool:
        for done in [pool.submit(write, *each) for each in wanted]:
            done.result()
    kept = {file for file, *_rest in wanted}
    for stale in compiled.iterdir():
        if stale.name not in kept and stale.suffix in ('.wgsl', '.spv'):
            stale.unlink()
    atomicfiles.write_text(
        str(compiled / _MANIFEST),
        json.dumps({'compiler': COMPILER_VERSION, 'digest': digest(directory), 'modules': modules},
                   indent=1, sort_keys=True) + '\n')
    return sorted(modules)


def module_program(device: Device, module: str, vertex: Optional[str] = None, fragment: Optional[str] = None,
                   compute: Optional[str] = None, defines: Optional[Mapping[str, int]] = None,
                   directory: pathlib.Path = SLANG_DIR, compiled: pathlib.Path = COMPILED_DIR) -> SourceProgram:
    """The program of ``module`` for ``device``, with the named entry points as its stages."""
    found = load(module, device.shader_language, defines, directory, compiled)
    return SourceProgram.of(found.code, vertex=vertex, fragment=fragment, compute=compute, label=module,
                            constant_ids=found.constants)


def stage_modules(device: Device, vertex: tuple[str, str], fragment: tuple[str, str],
                  directory: pathlib.Path = SLANG_DIR, compiled: pathlib.Path = COMPILED_DIR) -> SourceProgram:
    """The program of a draw whose stages are in different modules: ``vertex`` and ``fragment`` are each a module's name and the entry point in it.

    A module is one SPIR-V, so a stage that must not carry what another uses (the operations of a 2 x 2 quad are the fragment stage's) is a module
    of its own.  The constants of the program are those of the fragment module.
    """
    first = load(vertex[0], device.shader_language, None, directory, compiled)
    second = load(fragment[0], device.shader_language, None, directory, compiled)
    stages = tuple(
        ShaderStageSource(stage, '', entry, found.code) if isinstance(found.code, bytes) else ShaderStageSource(stage, found.code, entry)
        for stage, entry, found in ((ShaderStage.VERTEX, vertex[1], first), (ShaderStage.FRAGMENT, fragment[1], second)))
    return SourceProgram(ProgramDescription(stages, '%s+%s' % (vertex[0], fragment[0]), second.constants))


if __name__ == '__main__':
    print('\n'.join(build()))
    sys.exit(0)
