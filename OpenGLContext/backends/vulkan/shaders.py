"""WGSL and GLSL translated to the SPIR-V a Vulkan device loads.

The raster passes are written in WGSL (``OpenGLContext/shaders/*.wgsl``), and
a device translates each source as it makes a pipeline, with ``naga``, the
translator wgpu uses (``cargo install naga-cli``).  The ``naga`` on ``PATH``
is run, or the file :data:`TRANSLATOR_VARIABLE` names.

The ray tracing shaders are Vulkan GLSL in ``OpenGLContext/shaders/vulkan``,
each with its compiled ``.spv`` beside it.  A program made from other GLSL text
is compiled with ``glslangValidator`` (Debian: ``glslang-tools``; or the Vulkan
SDK).  ``python -m OpenGLContext.backends.vulkan.shaders`` recompiles the
engine's.

Each translation is kept for the process.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from typing import Optional

from OpenGLContext import renderoptions
from OpenGLContext.render.device import DeviceUnavailable, ShaderStage

__all__ = [
    'DIRECTORY', 'STAGE_SUFFIXES', 'TRANSLATOR_VARIABLE', 'build_engine_shaders', 'compile_glsl', 'compile_wgsl', 'compiler',
    'engine_shader', 'engine_sources', 'is_glsl', 'translator_found',
]

#: Names the naga executable that translates WGSL, where it is not on ``PATH``.
TRANSLATOR_VARIABLE = 'OPENGLCONTEXT_NAGA'

DIRECTORY = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                         'shaders', 'vulkan')

#: The file suffix glslang reads each stage by.
STAGE_SUFFIXES = {
    ShaderStage.VERTEX: 'vert',
    ShaderStage.FRAGMENT: 'frag',
    ShaderStage.GEOMETRY: 'geom',
    ShaderStage.TESS_CONTROL: 'tesc',
    ShaderStage.TESS_EVALUATION: 'tese',
    ShaderStage.COMPUTE: 'comp',
}

_SUFFIXES = tuple(STAGE_SUFFIXES.values()) + ('rgen', 'rmiss', 'rchit', 'rahit', 'rint', 'rcall')

_compiled: dict[str, bytes] = {}


def compiler() -> str:
    """The path of the GLSL to SPIR-V compiler; :class:`DeviceUnavailable` where none is installed."""
    found = shutil.which('glslangValidator') or shutil.which('glslang')
    if found is None:
        raise DeviceUnavailable(
            'compiling GLSL for Vulkan needs glslangValidator (Debian and Ubuntu: glslang-tools; '
            'or the Vulkan SDK)')
    return found


def translator_found() -> Optional[str]:
    """The naga executable that translates WGSL, or None where there is none."""
    named = renderoptions.env_text(TRANSLATOR_VARIABLE).strip()
    return shutil.which(named or 'naga')


def is_glsl(text: str) -> bool:
    """Whether a stage's source is GLSL, which declares its ``#version``; the rest is WGSL."""
    return re.search(r'^\s*#version\b', text, re.MULTILINE) is not None


def _translated(key: str, suffix: str, text: str, command: Sequence[str], failure: str) -> bytes:
    """The output of ``command`` run on ``text``: ``command`` is followed by the source and target paths."""
    found = _compiled.get(key)
    if found is None:
        with tempfile.TemporaryDirectory(prefix='oglc-spirv-') as directory:
            source = os.path.join(directory, 'shader.' + suffix)
            target = os.path.join(directory, 'shader.spv')
            with open(source, 'w', encoding='utf-8') as handle:
                handle.write(text)
            done = subprocess.run(
                [part.replace('{source}', source).replace('{target}', target) for part in command],
                capture_output=True, text=True, timeout=120)
            if done.returncode:
                raise ValueError('%s:\n%s' % (failure, done.stdout + done.stderr))
            with open(target, 'rb') as handle:
                found = _compiled[key] = handle.read()
    return found


def compile_wgsl(text: str, constants: Optional[Mapping[str, float]] = None, label: str = '') -> bytes:
    """The SPIR-V module of every entry point of the WGSL ``text``, with its ``override`` constants set.

    Clip space is left as WGSL has it, which a viewport of negative height draws.  ``ValueError``
    carrying naga's report where the source does not translate, ``label`` naming it;
    :class:`~OpenGLContext.render.device.DeviceUnavailable` where there is no naga.
    """
    translator = translator_found()
    if translator is None:
        raise DeviceUnavailable(
            'translating WGSL for Vulkan needs naga (cargo install naga-cli), on PATH or named by %s'
            % (TRANSLATOR_VARIABLE,))
    values = ','.join(
        '%s=%s' % (name, int(value) if float(value).is_integer() else repr(float(value)))
        for name, value in sorted((constants or {}).items()))
    command = [translator, '--input-kind', 'wgsl', '--keep-coordinate-space']
    if values:
        command += ['--override', values]
    command += ['{source}', '{target}']
    key = hashlib.sha256(('wgsl\n%s\n%s' % (values, text)).encode('utf-8')).hexdigest()
    return _translated(key, 'wgsl', text, command,
                       'the WGSL%s does not translate' % (' of ' + label if label else ''))


def compile_glsl(text: str, suffix: str) -> bytes:
    """The SPIR-V of the GLSL ``text`` of the stage glslang names ``suffix`` (``vert``, ``rgen``, ...).

    ``ValueError`` carrying the compiler's report where it does not compile.
    """
    if suffix not in _SUFFIXES:
        raise ValueError('%r is not a shader stage glslang names' % (suffix,))
    key = hashlib.sha256(('%s\n%s' % (suffix, text)).encode('utf-8')).hexdigest()
    found = _compiled.get(key)
    if found is not None:
        return found
    command = [compiler(), '-V', '--target-env', 'vulkan1.2', '-o', '{target}', '{source}']
    return _translated(key, suffix, text, command, 'the %s shader does not compile' % (suffix,))


def engine_sources() -> list[str]:
    """The file names of the engine's Vulkan shader sources."""
    return sorted(name for name in os.listdir(DIRECTORY) if name.rsplit('.', 1)[-1] in _SUFFIXES)


def engine_shader(name: str) -> bytes:
    """The compiled SPIR-V of the engine shader ``name``, for example ``'trace.rgen'``."""
    with open(os.path.join(DIRECTORY, name + '.spv'), 'rb') as handle:
        return handle.read()


def build_engine_shaders(directory: str = DIRECTORY) -> list[str]:
    """Compile every engine source into the ``.spv`` of the same name in ``directory``; the names compiled."""
    names = engine_sources()
    for name in names:
        with open(os.path.join(DIRECTORY, name), encoding='utf-8') as handle:
            code = compile_glsl(handle.read(), name.rsplit('.', 1)[-1])
        target = os.path.join(directory, name + '.spv')
        with open(target + '.partial', 'wb') as handle:
            handle.write(code)
        os.replace(target + '.partial', target)
    return names


if __name__ == '__main__':
    print('\n'.join(build_engine_shaders()))
    sys.exit(0)
