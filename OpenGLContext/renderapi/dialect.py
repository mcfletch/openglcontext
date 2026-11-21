"""Shader source for each device: one GLSL source, one dialect per target.

The engine's shaders are written once, as GLSL 330 core with ``#include`` and
define injection (:mod:`OpenGLContext.passes.shadersource`).  A
:class:`ShaderDialect` is the last step before a driver sees the text.  It is
made from a device (:class:`~OpenGLContext.renderapi.capabilities.RenderCapabilities`)
and changes only what that device's shading language spells differently:

desktop GL
    The source, unchanged.
OpenGL ES
    The ``#version`` line becomes the device's ES version (``320 es``,
    ``310 es`` or ``300 es``); the precision defaults a fragment shader has to
    declare are added; ``GL_ARB_*`` ``#extension`` lines are dropped where ES
    has the feature as core and replaced by the ``EXT`` form where it does not;
    and the extension a built-in needs (``gl_ClipDistance``, ``samplerBuffer``,
    a geometry stage) is requested where the device has it as an extension.

A shader that names something the device cannot do at all raises
:class:`ShaderDialectError` naming the feature, so the failure is the
engine's sentence about what the device lacks and not a compiler log.
"""
from __future__ import annotations

import re
from typing import Optional

from OpenGLContext.renderapi.capabilities import RenderCapabilities

__all__ = ['ShaderDialect', 'ShaderDialectError']


class ShaderDialectError(ValueError):
    """A shader uses a feature the device it is compiled for does not have."""


_VERSION = re.compile(r'^[ \t]*#version[ \t]+\d+(?:[ \t]+\w+)?[ \t]*$', re.MULTILINE)
_EXTENSION = re.compile(
    r'^[ \t]*#extension[ \t]+(GL_\w+)[ \t]*:[ \t]*(\w+)[ \t]*$', re.MULTILINE
)

#: The types ES gives no default precision to, which a shader that declares one
#: has to be told: every device has these.
_PRECISION_TYPES = (
    'float', 'int',
    'sampler2D', 'samplerCube', 'sampler3D', 'sampler2DArray',
    'sampler2DShadow', 'samplerCubeShadow', 'sampler2DArrayShadow',
    'isampler2D', 'usampler2D',
)

#: Types a device has only with the feature that provides them, and a precision
#: statement for a type the device lacks is itself an error.
_PRECISION_TYPES_BY_FEATURE = (
    ('texture_buffer', ('samplerBuffer', 'isamplerBuffer', 'usamplerBuffer')),
    ('cube_map_array', ('samplerCubeArray', 'samplerCubeArrayShadow')),
)

#: Extensions whose features every ES 3 context has as core.
_CORE_IN_ES30 = frozenset([
    'GL_ARB_explicit_attrib_location',
    'GL_ARB_uniform_buffer_object',
    'GL_ARB_draw_instanced',
])

#: Extensions that ES 3.1 and later have as core features.
_CORE_IN_ES31 = frozenset([
    'GL_ARB_compute_shader',
    'GL_ARB_shader_storage_buffer_object',
    'GL_ARB_shader_image_load_store',
    'GL_ARB_explicit_uniform_location',
])

#: Extensions whose features are core in ES 3.2.
_CORE_IN_ES32 = frozenset(['GL_ARB_gpu_shader5'])

#: Names that need an extension on ES below 3.2: the built-in, the feature
#: that gates it, the extensions that provide it (first listed that the device
#: has is requested), and the words the refusal uses.
_NEEDS_EXTENSION = (
    ('gl_ClipDistance', 'clip_distance', ('GL_EXT_clip_cull_distance',)),
    ('samplerBuffer', 'texture_buffer', ('GL_EXT_texture_buffer', 'GL_OES_texture_buffer')),
    ('samplerCubeArray', 'cube_map_array',
     ('GL_EXT_texture_cube_map_array', 'GL_OES_texture_cube_map_array')),
)

#: Built-ins ES has no form of at any version.
_NOT_ON_ES = ('gl_ViewportIndex',)

_GEOMETRY_EXTENSIONS = ('GL_EXT_geometry_shader', 'GL_OES_geometry_shader')

_CACHE: dict[tuple, 'ShaderDialect'] = {}


_LINE = re.compile(r'^\s*#\s*line\s+(\d+)')
_DEFINE = re.compile(r'^\s*#\s*define\s+(\w+)')
_UNDEF = re.compile(r'^\s*#\s*undef\s+(\w+)')
_IFDEF = re.compile(r'^\s*#\s*ifdef\s+(\w+)')
_IFNDEF = re.compile(r'^\s*#\s*ifndef\s+(\w+)')
_IF = re.compile(r'^\s*#\s*if\b(.*)$')
_ELIF = re.compile(r'^\s*#\s*elif\b')
_ELSE = re.compile(r'^\s*#\s*else\b')
_ENDIF = re.compile(r'^\s*#\s*endif\b')
_SIMPLE_IF = re.compile(r'^\s*(!?)\s*defined\s*\(?\s*(\w+)\s*\)?\s*$')


def active_text(source: str) -> str:
    """The lines of ``source`` the preprocessor keeps, by the ``#define`` lines in it.

    Follows ``#ifdef``, ``#ifndef``, ``#else``, ``#endif`` and a lone
    ``defined(NAME)`` or ``!defined(NAME)``.  A condition it does not evaluate
    (``#if A && B``, an ``#elif``) counts as taken, so a name inside one is
    reported: the scan errs towards refusing a shader over compiling one the
    device would reject.
    """
    defined: set[str] = set()
    #: One entry per open conditional: (this branch is kept, an earlier one was).
    stack: list[list[bool]] = []
    kept: list[str] = []

    def live() -> bool:
        return all(branch[0] for branch in stack)

    for line in source.split('\n'):
        if (m := _IFDEF.match(line)):
            stack.append([m.group(1) in defined, m.group(1) in defined])
            continue
        if (m := _IFNDEF.match(line)):
            stack.append([m.group(1) not in defined, m.group(1) not in defined])
            continue
        if (m := _IF.match(line)):
            simple = _SIMPLE_IF.match(m.group(1))
            if simple:
                taken = (simple.group(2) in defined) != bool(simple.group(1))
            elif m.group(1).strip() == '0':
                taken = False
            else:
                taken = True
            stack.append([taken, taken])
            continue
        if _ELIF.match(line) and stack:
            stack[-1] = [True, stack[-1][1] or True]
            continue
        if _ELSE.match(line) and stack:
            stack[-1] = [not stack[-1][1], True]
            continue
        if _ENDIF.match(line) and stack:
            stack.pop()
            continue
        if not live():
            continue
        if (m := _DEFINE.match(line)):
            defined.add(m.group(1))
        elif (m := _UNDEF.match(line)):
            defined.discard(m.group(1))
        kept.append(line)
    return '\n'.join(kept)


def _next_number(lines: list[str], start: int) -> int:
    """The number the compiler gives the line after ``lines``, whose first is numbered ``start``.

    A ``#line N`` in the text makes the line after it number ``N``, so a count
    of physical lines is wrong for text that carries its own.
    """
    current = start
    for line in lines:
        match = _LINE.match(line)
        current = int(match.group(1)) if match else current + 1
    return current


def _directive(name: str) -> str:
    return '#extension %s : require' % (name,)


class ShaderDialect:
    """The text changes a device needs, made by :meth:`translate`."""

    def __init__(self, device: RenderCapabilities, precision: str = 'highp') -> None:
        self.device = device
        #: ``highp``, ``mediump`` or ``lowp``: the default for floats and ints
        #: in ES fragment shaders and for the sampler types.
        self.precision = precision

    @classmethod
    def for_device(
        cls, device: RenderCapabilities, precision: str = 'highp'
    ) -> 'ShaderDialect':
        """The dialect for a device, made once for each (device, precision)."""
        key = (device, precision)
        dialect = _CACHE.get(key)
        if dialect is None:
            dialect = _CACHE[key] = cls(device, precision)
        return dialect

    @classmethod
    def current(cls) -> 'ShaderDialect':
        """The dialect of the GL context that is current."""
        return cls.for_device(RenderCapabilities.detect())

    # -- translation -------------------------------------------------------
    def translate(self, source: str, stage: Optional[str] = None) -> str:
        """``source`` as this device's compiler takes it.

        ``stage`` is ``'vertex'``, ``'fragment'``, ``'geometry'`` or
        ``'compute'``; a geometry stage on ES below 3.2 asks for its extension.
        """
        if self.device.api != 'gles':
            return source
        match = _VERSION.search(source)
        if match is None or match.group(0).rstrip().endswith(' es'):
            return source
        head, tail = source[:match.start()], source[match.end():]
        number = min(max(self.device.glsl_version, 300), 320)
        added = self._requested_extensions(source, stage)
        tail = self._rewrite_extensions(tail)
        after_version = _next_number(head.split('\n')[:-1] + ['#version'], 1)
        text = '%s#version %d es' % (head, number)
        for name in added:
            text += '\n' + _directive(name)
        if added:
            # What follows is the author's text: keep the compiler's line numbers theirs.
            text += '\n#line %d' % (after_version,)
        return text + self._with_precision(tail, after_version)

    def _requested_extensions(self, source: str, stage: Optional[str]) -> list[str]:
        """The extensions this source needs on this device, or a refusal."""
        device = self.device
        asked: list[str] = []
        source = active_text(source)
        for name in _NOT_ON_ES:
            if re.search(r'\b%s\b' % name, source):
                raise ShaderDialectError(
                    '%s has no OpenGL ES form: the shader cannot be compiled '
                    'for an ES context' % (name,))
        if stage == 'geometry' and device.version < (3, 2):
            provided = [e for e in _GEOMETRY_EXTENSIONS if device.has_extension(e)]
            if not provided:
                raise ShaderDialectError(
                    'a geometry stage needs OpenGL ES 3.2 or GL_EXT_geometry_shader; '
                    'this is ES %d.%d' % device.version)
            asked.append(provided[0])
        for word, feature, extensions in _NEEDS_EXTENSION:
            if not re.search(r'\b%s\b' % word, source):
                continue
            if not device.has(feature):
                raise ShaderDialectError(
                    '%s needs %s, which this OpenGL ES %d.%d device does not have'
                    % ((word, feature) + device.version))
            if feature in ('clip_distance',) or device.version < (3, 2):
                provided = [e for e in extensions if device.has_extension(e)]
                if provided:
                    asked.append(provided[0])
        return list(dict.fromkeys(asked))

    def _rewrite_extensions(self, text: str) -> str:
        """The ``#extension`` lines of a source, in ES terms."""
        device = self.device

        def replace(match: 're.Match[str]') -> str:
            name = match.group(1)
            if name in _CORE_IN_ES30 and device.version >= (3, 0):
                return ''
            if name in _CORE_IN_ES31 and device.version >= (3, 1):
                return ''
            if name in _CORE_IN_ES32 and device.version >= (3, 2):
                return ''
            if name == 'GL_ARB_texture_cube_map_array':
                if device.version >= (3, 2):
                    return ''
                for candidate in (
                    'GL_EXT_texture_cube_map_array', 'GL_OES_texture_cube_map_array'
                ):
                    if device.has_extension(candidate):
                        return _directive(candidate)
                return ''
            if name.startswith('GL_ARB_') or name in _CORE_IN_ES31 or name in _CORE_IN_ES32:
                raise ShaderDialectError(
                    '%s has no OpenGL ES %d.%d form: the shader cannot be compiled '
                    'for this device' % ((name,) + device.version))
            return match.group(0)

        return _EXTENSION.sub(replace, text)

    def _with_precision(self, tail: str, first_number: int = 2) -> str:
        """``tail`` with the precision defaults after its leading preprocessor lines.

        The defaults go before the first declaration and after every
        ``#extension`` and ``#define`` that precede it, since an extension
        directive is refused once a declaration has been seen.
        """
        names = list(_PRECISION_TYPES)
        for feature, extra in _PRECISION_TYPES_BY_FEATURE:
            if self.device.has(feature):
                names.extend(extra)
        block = ''.join('\nprecision %s %s;' % (self.precision, name) for name in names)
        out = tail.split('\n')
        in_comment = False
        for index, line in enumerate(out):
            stripped = line.strip()
            if in_comment:
                in_comment = '*/' not in stripped
                continue
            if stripped.startswith('/*') and '*/' not in stripped:
                in_comment = True
                continue
            if not stripped or stripped.startswith('//') or stripped.startswith('#') or (
                stripped.startswith('/*') and stripped.endswith('*/')
            ):
                continue
            # The block adds lines; `#line` puts the compiler back on the author's.
            return ('\n'.join(out[:index]) + block
                    + '\n#line %d\n' % _next_number(out[1:index], first_number)
                    + '\n'.join(out[index:]))
        return tail + block + '\n'
