"""GLSL for Vulkan, compiled to the SPIR-V a device loads.

The engine's own Vulkan shaders are in ``OpenGLContext/shaders/vulkan``, each
with its compiled ``.spv`` beside it, so drawing needs no compiler.  A program
made from other GLSL text is compiled with ``glslangValidator`` (Debian:
``glslang-tools``; or the Vulkan SDK), and the result kept for the process.
``python -m OpenGLContext.backends.vulkan.shaders`` recompiles the engine's.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

from OpenGLContext.render.device import DeviceUnavailable, ShaderStage

__all__ = ['DIRECTORY', 'STAGE_SUFFIXES', 'compile_glsl', 'engine_shader', 'engine_sources', 'build_engine_shaders']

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


def _compiler() -> str:
    found = shutil.which('glslangValidator') or shutil.which('glslang')
    if found is None:
        raise DeviceUnavailable(
            'compiling GLSL for Vulkan needs glslangValidator (Debian and Ubuntu: glslang-tools; '
            'or the Vulkan SDK)')
    return found


def compile_glsl(text: str, suffix: str) -> bytes:
    """The SPIR-V of the GLSL ``text`` of the stage glslang names ``suffix`` (``vert``, ``rgen``, ...).

    ``ValueError`` carrying the compiler's report where it does not compile.
    """
    if suffix not in _SUFFIXES:
        raise ValueError('%r is not a shader stage glslang names' % (suffix,))
    key = hashlib.sha256(('%s\n%s' % (suffix, text)).encode('utf-8')).hexdigest()
    found = _compiled.get(key)
    if found is None:
        with tempfile.TemporaryDirectory(prefix='oglc-spirv-') as directory:
            source = os.path.join(directory, 'shader.' + suffix)
            target = source + '.spv'
            with open(source, 'w', encoding='utf-8') as handle:
                handle.write(text)
            done = subprocess.run(
                [_compiler(), '-V', '--target-env', 'vulkan1.2', '-o', target, source],
                capture_output=True, text=True, timeout=120)
            if done.returncode:
                raise ValueError('the %s shader does not compile:\n%s' % (suffix, done.stdout + done.stderr))
            with open(target, 'rb') as handle:
                found = _compiled[key] = handle.read()
    return found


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
