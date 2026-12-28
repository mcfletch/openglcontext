"""Shader programs on a GL-family API, over one binding.

Desktop OpenGL and OpenGL ES compile, link and introspect programs with the same calls under
the same names.  :class:`ProgramKit` holds those calls for one API: the backend passes it its
own binding module (``OpenGL.GL`` or ``OpenGL.GLES3``), its text step and its block binder, so
the logic is written once and neither backend imports the other.  This module imports no
graphics API.

:meth:`ProgramKit.use_program`, :meth:`~ProgramKit.delete_program`,
:meth:`~ProgramKit.uniform_location` and :meth:`~ProgramKit.attribute_location` are the
binding's own calls, so the name-taking functions a draw loop uses add nothing to them.
The protocols are in :mod:`OpenGLContext.render.programs`.
"""
from __future__ import annotations

import functools
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.backends.common import programbinaries
from OpenGLContext.backends.common.programbinaries import ProgramBinaries
from OpenGLContext.render.device import ProgramDescription, ShaderStage, ShaderStageSource
from OpenGLContext.render.programs import MemoryBarrier, ProgramAttribute, ProgramError, ProgramUniform

__all__ = ['Program', 'ProgramKit']

#: The binding's name for the type of each stage's shader object.
_STAGE_CONSTANTS = {
    ShaderStage.VERTEX: 'GL_VERTEX_SHADER',
    ShaderStage.FRAGMENT: 'GL_FRAGMENT_SHADER',
    ShaderStage.GEOMETRY: 'GL_GEOMETRY_SHADER',
    ShaderStage.TESS_CONTROL: 'GL_TESS_CONTROL_SHADER',
    ShaderStage.TESS_EVALUATION: 'GL_TESS_EVALUATION_SHADER',
    ShaderStage.COMPUTE: 'GL_COMPUTE_SHADER',
}

#: GLSL's name for each type a program reports, by the binding's name for its enum.
_TYPE_NAMES = {
    'GL_FLOAT': 'float', 'GL_FLOAT_VEC2': 'vec2', 'GL_FLOAT_VEC3': 'vec3', 'GL_FLOAT_VEC4': 'vec4',
    'GL_INT': 'int', 'GL_INT_VEC2': 'ivec2', 'GL_INT_VEC3': 'ivec3', 'GL_INT_VEC4': 'ivec4',
    'GL_UNSIGNED_INT': 'uint', 'GL_UNSIGNED_INT_VEC2': 'uvec2', 'GL_UNSIGNED_INT_VEC3': 'uvec3',
    'GL_UNSIGNED_INT_VEC4': 'uvec4',
    'GL_BOOL': 'bool', 'GL_BOOL_VEC2': 'bvec2', 'GL_BOOL_VEC3': 'bvec3', 'GL_BOOL_VEC4': 'bvec4',
    'GL_FLOAT_MAT2': 'mat2', 'GL_FLOAT_MAT3': 'mat3', 'GL_FLOAT_MAT4': 'mat4',
    'GL_FLOAT_MAT2x3': 'mat2x3', 'GL_FLOAT_MAT2x4': 'mat2x4', 'GL_FLOAT_MAT3x2': 'mat3x2',
    'GL_FLOAT_MAT3x4': 'mat3x4', 'GL_FLOAT_MAT4x2': 'mat4x2', 'GL_FLOAT_MAT4x3': 'mat4x3',
    'GL_SAMPLER_2D': 'sampler2D', 'GL_SAMPLER_3D': 'sampler3D', 'GL_SAMPLER_CUBE': 'samplerCube',
    'GL_SAMPLER_2D_SHADOW': 'sampler2DShadow', 'GL_SAMPLER_2D_ARRAY': 'sampler2DArray',
    'GL_SAMPLER_2D_ARRAY_SHADOW': 'sampler2DArrayShadow', 'GL_SAMPLER_CUBE_SHADOW': 'samplerCubeShadow',
    'GL_SAMPLER_CUBE_MAP_ARRAY': 'samplerCubeArray', 'GL_SAMPLER_CUBE_MAP_ARRAY_SHADOW': 'samplerCubeArrayShadow',
    'GL_SAMPLER_BUFFER': 'samplerBuffer', 'GL_SAMPLER_2D_MULTISAMPLE': 'sampler2DMS',
    'GL_SAMPLER_1D': 'sampler1D', 'GL_SAMPLER_1D_SHADOW': 'sampler1DShadow',
    'GL_INT_SAMPLER_2D': 'isampler2D', 'GL_INT_SAMPLER_3D': 'isampler3D',
    'GL_INT_SAMPLER_CUBE': 'isamplerCube', 'GL_INT_SAMPLER_2D_ARRAY': 'isampler2DArray',
    'GL_UNSIGNED_INT_SAMPLER_2D': 'usampler2D', 'GL_UNSIGNED_INT_SAMPLER_3D': 'usampler3D',
    'GL_UNSIGNED_INT_SAMPLER_CUBE': 'usamplerCube', 'GL_UNSIGNED_INT_SAMPLER_2D_ARRAY': 'usampler2DArray',
    'GL_IMAGE_2D': 'image2D', 'GL_IMAGE_3D': 'image3D', 'GL_IMAGE_CUBE': 'imageCube',
    'GL_IMAGE_2D_ARRAY': 'image2DArray', 'GL_INT_IMAGE_2D': 'iimage2D', 'GL_UNSIGNED_INT_IMAGE_2D': 'uimage2D',
}

#: The binding's name for the bit of each barrier.
_BARRIER_BITS = {
    MemoryBarrier.VERTEX_ATTRIBUTES: 'GL_VERTEX_ATTRIB_ARRAY_BARRIER_BIT',
    MemoryBarrier.COMMAND: 'GL_COMMAND_BARRIER_BIT',
    MemoryBarrier.BUFFER_UPDATE: 'GL_BUFFER_UPDATE_BARRIER_BIT',
    MemoryBarrier.STORAGE_BUFFER: 'GL_SHADER_STORAGE_BARRIER_BIT',
    MemoryBarrier.UNIFORM_BUFFER: 'GL_UNIFORM_BARRIER_BIT',
}

#: More error flags than an implementation keeps (one per kind of error, at most).
_ERROR_FLAGS = 16


def _text(message: Any) -> str:
    return message.decode('utf-8', 'replace') if isinstance(message, bytes) else str(message)


class Program:
    """A linked program: its name, the stages it was made from, and what the driver reports of it.

    The name is ``id``, which is 0 once the program is deleted.  Where the name is all a caller
    holds, the kit's :meth:`~ProgramKit.use_program` and the other name-taking calls serve it.
    """

    __slots__ = ('id', 'stages', 'label', 'kit', '_locations', '_uniforms', '_attributes', 'use')

    def __init__(self, kit: ProgramKit, name: int, stages: tuple[ShaderStage, ...], label: str = '') -> None:
        self.kit = kit
        self.id = int(name)
        self.stages = stages
        self.label = label
        self._locations: dict[str, int] = {}
        self._uniforms: Optional[dict[str, ProgramUniform]] = None
        self._attributes: Optional[dict[str, ProgramAttribute]] = None
        self.use: Callable[[], None] = functools.partial(kit.api.glUseProgram, self.id)

    def __int__(self) -> int:
        return self.id

    def __index__(self) -> int:
        return self.id

    def __repr__(self) -> str:
        return '<Program %d %s>' % (self.id, self.label or '/'.join(stage.value for stage in self.stages))

    def delete(self) -> None:
        if self.id:
            self.kit.api.glDeleteProgram(self.id)
            self.id = 0
            self.use = functools.partial(self.kit.api.glUseProgram, 0)
            self._locations.clear()

    def validate(self) -> None:
        self.kit.validate(self.id, self.label)

    def uniform_location(self, name: str) -> int:
        found = self._locations.get(name)
        if found is None:
            found = self._locations[name] = int(self.kit.api.glGetUniformLocation(self.id, name))
        return found

    def attribute_location(self, name: str) -> int:
        return int(self.kit.api.glGetAttribLocation(self.id, name))

    def uniforms(self) -> Mapping[str, ProgramUniform]:
        if self._uniforms is None:
            self._uniforms = self.kit.read_uniforms(self)
        return self._uniforms

    def attributes(self) -> Mapping[str, ProgramAttribute]:
        if self._attributes is None:
            self._attributes = self.kit.read_attributes(self)
        return self._attributes


class ProgramKit:
    """The program calls of one API, over its binding module ``api``.

    ``translate(text, stage)`` is the backend's text step, where ``stage`` is the stage's name;
    ``bind_blocks(program, registry)`` points the program's uniform blocks at their binding
    points; ``api_error`` is the binding's error class, which a driver without a stage raises
    for the shader object of it.
    """

    def __init__(
        self, api: Any, translate: Callable[[str, str], str],
        bind_blocks: Callable[[int, Any], None], api_error: type[Exception] = Exception,
    ) -> None:
        self.api = api
        self._translate = translate
        self._bind_blocks = bind_blocks
        self._api_error = api_error
        self._types = {int(getattr(api, name)): kind for name, kind in _TYPE_NAMES.items() if hasattr(api, name)}
        self.use_program = api.glUseProgram
        self.delete_program = api.glDeleteProgram
        self.uniform_location = api.glGetUniformLocation
        self.attribute_location = api.glGetAttribLocation
        self._masks: dict[MemoryBarrier, int] = {}
        self._binaries: dict[Optional[str], Optional[ProgramBinaries]] = {}

    def binaries(self) -> Optional[ProgramBinaries]:
        """The kept program binaries (:mod:`~OpenGLContext.backends.common.programbinaries`), or None where they are off."""
        where = programbinaries.directory()
        if where not in self._binaries:
            self._binaries[where] = ProgramBinaries.for_api(self.api, self._api_error, where or 'off')
        return self._binaries[where]

    def info_log(self, program: int) -> str:
        """The driver's log of the program named ``program``."""
        return _text(self.api.glGetProgramInfoLog(program))

    def attribute_names(self, program: int) -> list[str]:
        """The names of the vertex inputs the program named ``program`` reads."""
        api = self.api
        names = []
        for index in range(int(api.glGetProgramiv(program, api.GL_ACTIVE_ATTRIBUTES) or 0)):
            names.append(_text(api.glGetActiveAttrib(program, index)[0]))
        return names

    def uniform_offsets(self, program: int, names: Sequence[str]) -> dict[str, int]:
        """The byte offset of each of ``names`` in its uniform block; a name with no active member is left out."""
        api = self.api
        indices = np.zeros(len(names), np.uint32)
        api.glGetUniformIndices(program, len(names), list(names), indices)
        present = [(name, int(index)) for name, index in zip(names, indices) if int(index) != int(api.GL_INVALID_INDEX)]
        if not present:
            return {}
        offsets = np.zeros(len(present), np.int32)
        api.glGetActiveUniformsiv(
            program, len(present), np.array([index for _name, index in present], np.uint32), api.GL_UNIFORM_OFFSET, offsets)
        return {name: int(offset) for (name, _index), offset in zip(present, offsets)}

    def dispatch_compute(self, x: int, y: int = 1, z: int = 1) -> None:
        """Run the compute program in use over ``x`` by ``y`` by ``z`` work groups."""
        self.api.glDispatchCompute(x, y, z)

    def memory_barrier(self, barriers: MemoryBarrier) -> None:
        """Make what compute programs wrote visible to the commands ``barriers`` names."""
        mask = self._masks.get(barriers)
        if mask is None:
            mask = self._masks[barriers] = sum(
                int(getattr(self.api, name)) for barrier, name in _BARRIER_BITS.items() if barrier in barriers)
        self.api.glMemoryBarrier(mask)

    def current_program(self) -> int:
        """The name of the program in use."""
        return int(self.api.glGetIntegerv(self.api.GL_CURRENT_PROGRAM))

    def create_program(
        self, description: ProgramDescription, attributes: Optional[Mapping[str, int]] = None,
        blocks: Any = None, validate: bool = False, outputs: Sequence[str] = (),
    ) -> Program:
        """Compile, link and make ready the program ``description`` names; see :func:`OpenGLContext.render.programs.create_program`."""
        api = self.api
        label = description.label
        texts: list[tuple[ShaderStageSource, str]] = []
        for stage in description.stages:
            try:
                texts.append((stage, self._translate(stage.text, stage.stage.value)))
            except ValueError as err:
                raise ProgramError(stage.stage.value, str(err), stage.text, label) from err
        binaries = self.binaries()
        key = None if binaries is None else binaries.key(
            [(stage.stage.value, text) for stage, text in texts], attributes or {}, outputs)
        shaders: list[int] = []
        program = int(api.glCreateProgram())
        try:
            if binaries is None or key is None or not binaries.load(program, key):
                for stage, text in texts:
                    shaders.append(self._compile(stage.stage, stage.text, text, label))
                for shader in shaders:
                    api.glAttachShader(program, shader)
                for name, location in (attributes or {}).items():
                    api.glBindAttribLocation(program, location, name)
                bind_output = getattr(api, 'glBindFragDataLocation', None)
                if bind_output is not None:
                    for name in outputs:
                        bind_output(program, 0, name)
                if binaries is not None:
                    binaries.retrievable(program)
                api.glLinkProgram(program)
                if not int(api.glGetProgramiv(program, api.GL_LINK_STATUS)):
                    raise ProgramError('link', _text(api.glGetProgramInfoLog(program)), label=label)
                if binaries is not None and key is not None:
                    binaries.store(program, key)
            if validate:
                self.validate(program, label)
            self._bind_blocks(program, None)
            if blocks is not None:
                self._bind_blocks(program, blocks)
        except BaseException:
            api.glDeleteProgram(program)
            raise
        finally:
            for shader in shaders:
                api.glDeleteShader(shader)
        return Program(self, program, tuple(stage.stage for stage in description.stages), label)

    def validate(self, program: int, label: str = '') -> None:
        """Validate the program named ``program`` against the state in force; :class:`ProgramError` where it cannot run."""
        api = self.api
        api.glValidateProgram(program)
        if not int(api.glGetProgramiv(program, api.GL_VALIDATE_STATUS)):
            raise ProgramError('validate', _text(api.glGetProgramInfoLog(program)), label=label)

    def _compile(self, stage: ShaderStage, source: str, text: str, label: str) -> int:
        """The shader object of ``text`` for ``stage``; ``source`` is what the caller wrote, which an error keeps."""
        api = self.api
        kind = getattr(api, _STAGE_CONSTANTS[stage], None)
        try:
            shader = api.glCreateShader(kind) if kind is not None else 0
        except self._api_error:
            shader = 0
        if not shader:
            # Without error checking the refusal is a pending GL_INVALID_ENUM, which the next
            # checked call would report as its own.
            for _flag in range(_ERROR_FLAGS):
                if api.glGetError() == api.GL_NO_ERROR:
                    break
            raise ProgramError(stage.value, 'this context has no %s stage' % (stage.value,), source, label)
        api.glShaderSource(shader, text)
        api.glCompileShader(shader)
        if not int(api.glGetShaderiv(shader, api.GL_COMPILE_STATUS)):
            log = _text(api.glGetShaderInfoLog(shader))
            api.glDeleteShader(shader)
            raise ProgramError(stage.value, log, source, label)
        return int(shader)

    def read_uniforms(self, program: Program) -> dict[str, ProgramUniform]:
        """The active uniforms of ``program`` that are not members of a block, in the driver's order."""
        api = self.api
        found: dict[str, ProgramUniform] = {}
        for index in range(int(api.glGetProgramiv(program.id, api.GL_ACTIVE_UNIFORMS) or 0)):
            name, size, kind = api.glGetActiveUniform(program.id, index)
            name = _text(name)
            base = name[:-3] if name.endswith('[0]') else name
            location = program.uniform_location(name)
            if location == -1:
                continue
            found[base] = ProgramUniform(
                base, self._types.get(int(kind), 'type 0x%x' % int(kind)), int(size), location, base != name)
        return found

    def read_attributes(self, program: Program) -> dict[str, ProgramAttribute]:
        """The active vertex inputs of ``program``, in the driver's order; the built-in ``gl_`` ones are not listed."""
        api = self.api
        found: dict[str, ProgramAttribute] = {}
        for index in range(int(api.glGetProgramiv(program.id, api.GL_ACTIVE_ATTRIBUTES) or 0)):
            name, size, kind = api.glGetActiveAttrib(program.id, index)
            name = _text(name)
            if name.startswith('gl_'):
                continue
            found[name] = ProgramAttribute(
                name, self._types.get(int(kind), 'type 0x%x' % int(kind)), int(size), program.attribute_location(name))
        return found
