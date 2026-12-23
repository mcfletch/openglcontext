"""Shader source for OpenGL ES: GLSL 330 core text made into the text an ES compiler takes.

The engine's shaders are written once, as GLSL 330 core with ``#include`` and
define injection (:mod:`OpenGLContext.passes.shadersource`).  A
:class:`ShaderDialect` is the last step before an ES driver receives the text.  It is
made from a device (:class:`~OpenGLContext.render.capabilities.RenderCapabilities`)
and changes what ES spells differently:

- the ``#version`` line becomes the device's ES version (``320 es``,
  ``310 es`` or ``300 es``);
- the precision defaults a fragment shader has to declare are added;
- ``GL_ARB_*`` ``#extension`` lines are dropped where ES has the feature as core
  and replaced by the ``EXT`` form where it does not;
- the extension a built-in needs (``gl_ClipDistance``, ``samplerBuffer``, a
  geometry stage) is requested where the device has it as an extension.

A shader that names something the device cannot do at all raises
:class:`~OpenGLContext.render.shading.ShaderDialectError` naming the feature, so
the failure is the engine's sentence about what the device lacks and not a
compiler log.  Text that already carries an ``es`` version line is returned
as it is.
"""
from __future__ import annotations

import re
from typing import Optional

from OpenGLContext.backends.common.shadertext import (
    EXTENSION,
    VERSION,
    active_text,
    directive,
    next_number,
)
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.shading import ShaderDialectError

__all__ = ['ShaderDialect']

#: The types ES gives no default precision to, which a shader that declares one
#: has to be told: every device has these.
_PRECISION_TYPES = (
    'float', 'int',
    'sampler2D', 'samplerCube', 'sampler3D', 'sampler2DArray',
    'sampler2DShadow', 'samplerCubeShadow', 'sampler2DArrayShadow',
    'isampler2D', 'usampler2D',
)

#: Types a device has only with the feature that provides them.  A precision
#: statement for a type the device lacks is an error, and below ES 3.2 so is one for
#: a type whose extension the shader does not ask for.
_PRECISION_TYPES_BY_FEATURE = (
    ('texture_buffer', ('samplerBuffer', 'isamplerBuffer', 'usamplerBuffer'),
     ('GL_EXT_texture_buffer', 'GL_OES_texture_buffer')),
    ('cube_map_array', ('samplerCubeArray', 'samplerCubeArrayShadow'),
     ('GL_EXT_texture_cube_map_array', 'GL_OES_texture_cube_map_array')),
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

#: Names that need an extension on ES below 3.2: the built-ins, the feature
#: that gates them, the extensions that provide it (first listed that the device
#: has is requested), and the word the refusal uses.
_NEEDS_EXTENSION = (
    ('gl_ClipDistance', ('gl_ClipDistance',), 'clip_distance', ('GL_EXT_clip_cull_distance',)),
    ('samplerBuffer', ('samplerBuffer', 'isamplerBuffer', 'usamplerBuffer'), 'texture_buffer',
     ('GL_EXT_texture_buffer', 'GL_OES_texture_buffer')),
    ('samplerCubeArray', ('samplerCubeArray', 'samplerCubeArrayShadow'), 'cube_map_array',
     ('GL_EXT_texture_cube_map_array', 'GL_OES_texture_cube_map_array')),
)

#: Extensions a source asks for only where it is there and uses them behind ``#ifdef`` of their own macro; ES has
#: no form of them, so the line is dropped and the macro stays undefined.
_OPTIONAL_ON_DESKTOP = frozenset(['GL_ARB_shader_draw_parameters'])

#: Built-ins ES has no form of at any version.
_NOT_ON_ES = ('gl_ViewportIndex',)

#: The ES extensions under which a vertex shader writes ``gl_Layer``.
_VERTEX_LAYER_EXTENSIONS = ('GL_EXT_shader_viewport_index_layer', 'GL_NV_viewport_array2')

_GEOMETRY_EXTENSIONS = ('GL_EXT_geometry_shader', 'GL_OES_geometry_shader')

#: A comment of either form, which names nothing the compiler looks up.
_COMMENT = re.compile(r'//[^\n]*|/\*.*?\*/', re.DOTALL)

_CACHE: dict[tuple, 'ShaderDialect'] = {}


class ShaderDialect:
    """The text changes an OpenGL ES device needs, made by :meth:`translate`."""

    def __init__(self, device: RenderCapabilities, precision: str = 'highp') -> None:
        self.device = device
        #: ``highp``, ``mediump`` or ``lowp``: the default for floats and ints
        #: in ES fragment shaders and for the sampler types.
        self.precision = precision

    @classmethod
    def for_device(
        cls, device: RenderCapabilities, precision: str = 'highp'
    ) -> 'ShaderDialect':
        """The dialect for an ES device, made once for each (device, precision)."""
        key = (device, precision)
        dialect = _CACHE.get(key)
        if dialect is None:
            dialect = _CACHE[key] = cls(device, precision)
        return dialect

    # -- translation -------------------------------------------------------
    def translate(self, source: str, stage: Optional[str] = None) -> str:
        """``source`` as this device's compiler takes it.

        ``stage`` is ``'vertex'``, ``'fragment'``, ``'geometry'`` or
        ``'compute'``; a geometry stage on ES below 3.2 asks for its extension.
        """
        match = VERSION.search(source)
        if match is None or match.group(0).rstrip().endswith(' es'):
            return source
        head, tail = source[:match.start()], source[match.end():]
        number = min(max(self.device.glsl_version, 300), 320)
        added = self._requested_extensions(source, stage)
        tail = self._rewrite_extensions(tail)
        after_version = next_number(head.split('\n')[:-1] + ['#version'], 1)
        text = '%s#version %d es' % (head, number)
        for name in added:
            text += '\n' + directive(name)
        if added:
            # What follows is the author's text: keep the compiler's line numbers theirs.
            text += '\n#line %d' % (after_version,)
        return text + self._with_precision(tail, added, after_version)

    def _requested_extensions(self, source: str, stage: Optional[str]) -> list[str]:
        """The extensions this source needs on this device, or a refusal."""
        device = self.device
        asked: list[str] = []
        source = _COMMENT.sub(' ', active_text(source))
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
        for word, names, feature, extensions in _NEEDS_EXTENSION:
            if not re.search(r'\b(?:%s)\b' % '|'.join(names), source):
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
            if name in _OPTIONAL_ON_DESKTOP:
                return ''
            if name == 'GL_ARB_texture_cube_map_array':
                if device.version >= (3, 2):
                    return ''
                for candidate in (
                    'GL_EXT_texture_cube_map_array', 'GL_OES_texture_cube_map_array'
                ):
                    if device.has_extension(candidate):
                        return directive(candidate)
                return ''
            if name == 'GL_ARB_shader_viewport_layer_array':
                for candidate in _VERTEX_LAYER_EXTENSIONS:
                    if device.has_extension(candidate):
                        return directive(candidate)
            if name.startswith('GL_ARB_') or name in _CORE_IN_ES31 or name in _CORE_IN_ES32:
                raise ShaderDialectError(
                    '%s has no OpenGL ES %d.%d form: the shader cannot be compiled '
                    'for this device' % ((name,) + device.version))
            return match.group(0)

        return EXTENSION.sub(replace, text)

    def _with_precision(self, tail: str, added: list[str], first_number: int = 2) -> str:
        """``tail`` with the precision defaults after its leading preprocessor lines.

        ``added`` is the extensions the header asks for, which below ES 3.2 are the
        ones whose types a default can name.

        The defaults go before the first declaration and after every
        ``#extension`` and ``#define`` that precede it, since an extension
        directive is refused once a declaration has been seen. A first
        declaration inside a ``#if`` block puts them before the block, so a
        program whose branch is not taken has them too; a block that asks for
        an extension keeps them inside it, after that directive.
        """
        names = list(_PRECISION_TYPES)
        for feature, extra, extensions in _PRECISION_TYPES_BY_FEATURE:
            if self.device.has(feature) and (self.device.version >= (3, 2) or set(extensions) & set(added)):
                names.extend(extra)
        block = ''.join('\nprecision %s %s;' % (self.precision, name) for name in names)
        out = tail.split('\n')
        in_comment = False
        depth = 0
        outermost = 0
        extension_in_block = False
        for index, line in enumerate(out):
            stripped = line.strip()
            if in_comment:
                in_comment = '*/' not in stripped
                continue
            if stripped.startswith('/*') and '*/' not in stripped:
                in_comment = True
                continue
            if stripped.startswith('#'):
                word = stripped[1:].lstrip().split(None, 1)[0] if stripped[1:].strip() else ''
                if word in ('if', 'ifdef', 'ifndef'):
                    if depth == 0:
                        outermost = index
                        extension_in_block = False
                    depth += 1
                elif word == 'endif':
                    depth = max(depth - 1, 0)
                elif word == 'extension' and depth:
                    extension_in_block = True
                continue
            if not stripped or stripped.startswith('//') or (
                stripped.startswith('/*') and stripped.endswith('*/')
            ):
                continue
            if depth and not extension_in_block:
                index = outermost
            # The block adds lines; `#line` puts the compiler back on the author's.
            return ('\n'.join(out[:index]) + block
                    + '\n#line %d\n' % next_number(out[1:index], first_number)
                    + '\n'.join(out[index:]))
        return tail + block + '\n'
