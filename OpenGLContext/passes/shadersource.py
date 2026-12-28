"""Shader source assembly: #include resolution, define injection, shadow budget.

Free functions, no ``self`` coupling: they read ``.glsl`` files under
:data:`SHADER_DIR`, splice ``#include`` lines, and inject the per-driver
``#define``/``#extension`` lines. This is the shader *text* pipeline;
:mod:`shaderpass` is the GL program object that consumes it. :mod:`shaderpass`
re-exports :data:`SHADER_DIR` and :func:`preprocess_shader`, both imported by
tests and sibling passes.
"""
from __future__ import annotations

import os
import re
import logging
from functools import lru_cache
from collections.abc import Iterable, Iterator
from typing import Any, NamedTuple, Optional
from OpenGLContext.render.device import DeviceUnavailable

log = logging.getLogger(__name__)

# Path to shader files
SHADER_DIR: str = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'shaders')

# Legacy marker kept for the shadow-packing source test; live shaders now pull the
# shared shadow code in with a normal `#include "_shadow_inc.glsl"` (below).
SHADOW_INCLUDE_MARKER: str = '//#pragma shadow_include'
SHADOW_INCLUDE_PATH: str = os.path.join(SHADER_DIR, '_shadow_inc.glsl')

# `#include "file.glsl"` on its own line, resolved relative to SHADER_DIR.
_INCLUDE_RE = re.compile(r'^[ \t]*#include[ \t]+"([^"]+)"[ \t]*(?://.*)?$')

# Ceiling on simultaneous shadow-casting lights; the actual count is derived per
# driver from GL_MAX_TEXTURE_IMAGE_UNITS but never exceeds this.
HARD_MAX_SHADOW_LIGHTS: int = 4

# The ceiling where the point shadows are one cube-map array: the shader reads the slots in a loop and not with an
# unrolled slot each, so the count costs uniforms and not samplers.
CUBE_ARRAY_MAX_SHADOW_LIGHTS: int = 8

#: A vertex input declaration and the word its own trailing comment leads with:
#: ``layout(location = 3) in vec4 aTangent;   // optional: zero disables ...``
_INPUT_RE = re.compile(
    r'^[ \t]*layout[ \t]*\([ \t]*location[ \t]*=[ \t]*\d+[ \t]*\)'
    r'[ \t]*in[ \t]+\w+[ \t]+(\w+)[ \t]*;'
    r'[ \t]*(?://[ \t]*(\w+))?',
    re.MULTILINE)

#: The marker that says a shader has no meaning for an input's default value.
#: Its counterpart, ``optional``, is what every other input carries: an
#: uber-shader declares more arrays than any one geometry holds, and reads each
#: of them only where a uniform says it is there.
REQUIRED_MARKER: str = 'required'


def _resolve_includes(src: str, seen: set) -> str:
    """Splice `#include "..."` directives from SHADER_DIR into ``src``.

    Includes are resolved recursively (an include may include another) and each
    file is spliced at most once per translation unit -- an include guard, so a
    shared helper (e.g. _common_inc.glsl) pulled in by several includes is not
    redefined. Anything that is not an include line passes through untouched, so
    a shader with no includes round-trips exactly.
    """
    out = []
    for line in src.split('\n'):
        m = _INCLUDE_RE.match(line)
        if not m:
            out.append(line)
            continue
        path = os.path.normpath(os.path.join(SHADER_DIR, m.group(1)))
        if path in seen:
            continue
        seen.add(path)
        with open(path, 'r') as f:
            inc = f.read()
        out.append('// --- begin include %s ---' % m.group(1))
        out.append(_resolve_includes(inc, seen))
        out.append('// --- end include %s ---' % m.group(1))
    return '\n'.join(out)


def wgsl_label(*names: str) -> str:
    """What names the module :func:`wgsl_source` joins from ``names`` in a compile error: each file and the line it
    starts at.

    A line number in a compile error is a line of the joined text, and this says which file that line is in.
    """
    at, found = 1, []
    for name in names:
        found.append('%s line %d' % (name, at))
        at += wgsl_source(name).count('\n') + 1
    return ', '.join(found)


def wgsl_source(*names: str) -> str:
    """The WGSL of the files ``names`` in the shader directory, joined into one module.

    WGSL has no include; a module is the text of its files, and a declaration is visible in
    the whole of it whatever its place.
    """
    parts = []
    for name in names:
        with open(os.path.join(SHADER_DIR, name), encoding='utf-8') as handle:
            parts.append(handle.read())
    return '\n'.join(parts)


_CONDITION = re.compile(r'\s*// #(if|else|endif)\b\s*(\w+)?\s*(?:==\s*(\d+))?\s*$')


def conditioned(text: str, values: dict[str, int]) -> str:
    """``text`` with the lines between ``// #if NAME`` (or ``NAME == n``) and ``// #endif`` kept where the condition
    holds in ``values``.

    A directive and a line of a branch not taken become empty lines, so a line keeps its number
    and a compile error's line number is the number in the file.
    """
    kept: list[str] = []
    live = [True]
    for line in text.split('\n'):
        found = _CONDITION.fullmatch(line)
        if found is None:
            kept.append(line if all(live) else '')
            continue
        kept.append('')
        word, name, number = found.groups()
        if word == 'if':
            held = values[name] == int(number) if number is not None else bool(values[name])
            live.append(held)
        elif word == 'else':
            live[-1] = not live[-1]
        else:
            live.pop()
    return '\n'.join(kept)


def resolve_includes(src: str) -> str:
    """``src``, a shader's text held in Python, with its ``#include`` lines spliced in"""
    return _resolve_includes(src, set())


def preprocess_shader(filename: str, defines: Optional[list] = None) -> str:
    """Read a shader, resolve its ``#include`` lines, inject ``defines`` after #version.

    ``defines`` is a list of literal preprocessor lines (``#define`` / ``#extension``)
    spliced immediately after the ``#version`` directive -- the only place
    ``#extension`` is legal -- so the same on-disk source serves every driver tier.
    Included files must NOT carry their own ``#version``; the top-level file owns it.
    """
    with open(os.path.join(SHADER_DIR, filename), 'r') as f:
        src = f.read()
    return inject_defines(_resolve_includes(src, set()), defines)


def inject_defines(source: str, defines: Optional[list] = None) -> str:
    """``source`` with ``defines`` spliced in immediately after its ``#version``."""
    if not defines:
        return source
    lines = source.split('\n')
    for i, line in enumerate(lines):
        if line.lstrip().startswith('#version'):
            lines[i + 1:i + 1] = list(defines)
            break
    return '\n'.join(lines)


def input_markers(source: str) -> dict[str, str]:
    """Each vertex input ``source`` declares, and the marker it carries.

    The marker is the first word of the comment on the declaration's own line,
    and ``''`` where there is none.
    """
    return dict(_INPUT_RE.findall(source))


@lru_cache(maxsize=None)
def required_inputs(filename: str) -> frozenset[str]:
    """The vertex arrays the shader in ``filename`` cannot be drawn without.

    Everything else it declares has a meaning at the value GL supplies when
    nothing feeds it -- a zero tangent disables normal mapping, an absent skin
    leaves the rest pose -- so a geometry that does not carry it draws correctly
    rather than silently wrongly. The engine's shaders say which is which at the
    declaration (:data:`REQUIRED_MARKER`), and that is what
    :func:`OpenGLContext.scenegraph.geometryarrays.report_missing_inputs`
    reports against.

    Includes are resolved first, so an input a shared block declares (the
    skinning weights) is described where it is declared.
    """
    return frozenset(
        name for name, marker in input_markers(preprocess_shader(filename)).items()
        if marker == REQUIRED_MARKER
    )


def shadow_defines(max_shadow_lights: int, cube_array: bool) -> list:
    """Compile-time defines that bake the driver's shadow budget into a shader."""
    defines = []
    if cube_array:
        defines.append('#extension GL_ARB_texture_cube_map_array : require')
    defines.append('#define MAX_SHADOW_LIGHTS %d' % int(max_shadow_lights))
    if cube_array:
        defines.append('#define SHADOW_CUBE_ARRAY 1')
    return defines


#: The answer, once a real context has given one. A shader compile asks for it
#: and a scene that streams new materials compiles as it goes, so asking the
#: driver each time is a measurable part of the frame.
_SHADOW_CONFIG: "Optional[tuple[int, bool]]" = None


def reset_shadow_config() -> None:
    """Forget the resolved budget, so the next ask reaches the driver again."""
    global _SHADOW_CONFIG
    _SHADOW_CONFIG = None


def resolve_shadow_config() -> tuple[int, bool]:
    """(max_shadow_lights, use_cube_array) for the current GL context.

    Derived from the driver's real per-stage GL_MAX_TEXTURE_IMAGE_UNITS so the lit
    program never over-subscribes fragment texture units. Falls back to a
    conservative baseline if no context / detection fails.
    """
    global _SHADOW_CONFIG
    if _SHADOW_CONFIG is not None:
        return _SHADOW_CONFIG
    try:
        from OpenGLContext.passes.shadowcaps import ShadowCapabilities
        caps = ShadowCapabilities.detect(None)
        n = max(1, min(CUBE_ARRAY_MAX_SHADOW_LIGHTS if caps.has_cube_array else HARD_MAX_SHADOW_LIGHTS,
                       caps.max_shadow_lights()))
        config = (n, bool(caps.has_cube_array))
        if caps.detected:
            _SHADOW_CONFIG = config
        return config
    except DeviceUnavailable as err:
        log.warning("Shadow config detection failed (%s); using baseline", err)
        return 1, False


def load_fragment_source(filename: str, max_shadow_lights: int,
                         cube_array: bool, extra_defines: Optional[list] = None) -> str:
    """Read a lit fragment shader assembled for the current driver tier.

    Resolves its ``#include`` lines (the shared shadow / BRDF / colour code) and injects
    the shadow budget defines (``MAX_SHADOW_LIGHTS``, and ``SHADOW_CUBE_ARRAY`` plus
    the enabling ``#extension`` when cube-arrays are available), so the same source
    serves every driver tier. ``extra_defines`` appends further ``#define`` lines
    (e.g. the sampler-budget gate for extension textures)."""
    return preprocess_shader(
        filename, shadow_defines(max_shadow_lights, cube_array) + list(extra_defines or []))


# -- the geometry stage of a shared multi-view draw ---------------------------

#: A vertex output declaration, as one statement with its spacing collapsed:
#: an optional ``layout(...)``, any interpolation qualifiers, ``out``, a type
#: and one name.
_OUTPUT_RE = re.compile(
    r'^((?:layout ?\([^)]*\) ?)?(?:(?:flat|smooth|noperspective|centroid) )*)'
    r'out (\w+) (\w+)$')

#: A parenthesised group with none inside it: a parameter list or a layout.
_PARENTHESISED_RE = re.compile(r'\([^()]*\)')

#: Comments, which the scan of a shader's declarations skips.
_COMMENT_RE = re.compile(r'//[^\n]*|/\*.*?\*/', re.DOTALL)

#: The prefix a vertex output is renamed with when a geometry stage reads it.
GEOMETRY_INPUT_PREFIX = 'gs_'


class VertexOutput(NamedTuple):
    """One value the vertex stage hands on: its GLSL type, name and qualifiers.

    ``qualifiers`` is what the declaration said before ``out`` -- a
    ``layout(...)`` and any interpolation qualifiers -- which the geometry
    stage repeats on the value it reads and on the one it writes.
    """

    type: str
    name: str
    flat: bool
    qualifiers: str = ''


#: The macros a vertex shader is compiled with in a draw shared by several views.
SHARED_DRAW_DEFINES = ('MULTIVIEW_VIEWS',)

#: What the multi-view routing itself declares, which is never handed on.
_ROUTING_OUTPUTS = frozenset(('vView',))


#: What the scan of a vertex shader's outputs holds for a macro a condition it could not decide may have set.
_UNDECIDED = object()

#: What it holds for a macro the source ``#undef``s.
_UNDEFINED = object()


def _condition(directive: str, word: str, macros: dict[str, Any]) -> Optional[bool]:
    """Whether the ``#if``, ``#ifdef`` or ``#ifndef`` ``directive`` holds under ``macros``; None where that is not
    known.

    ``macros`` maps a name to its value, to :data:`_UNDEFINED` or to :data:`_UNDECIDED`; a name it has no entry for
    is one nothing has said, and a condition on it is not known.
    """
    parts = directive[1:].split(None, 1)
    argument = parts[1].strip() if len(parts) > 1 else ''
    negated = word == 'ifndef' or (word == 'if' and argument.startswith('!'))
    name = argument.lstrip('!').strip()
    value = macros.get(name, _UNDECIDED) if re.fullmatch(r'\w+', name) else _UNDECIDED
    if value is _UNDECIDED:
        return None
    if word == 'if':
        try:
            held = value is not _UNDEFINED and int(str(value)) != 0
        except ValueError:
            return None
    else:
        held = value is not _UNDEFINED
    return not held if negated else held


def _file_scope_statements(source: str, defined: Iterable[str] = ()) -> Iterator[tuple[str, bool]]:
    """Each statement of ``source`` at file scope, and whether it is conditional.

    Comments are skipped, and so is everything inside a function body, a
    parameter list or a block. A statement is conditional where a ``#if``,
    ``#ifdef`` or ``#ifndef`` encloses it that the source's own ``#define`` and
    ``#undef`` lines and the names in ``defined`` do not decide; a statement
    in a branch they decide against is not one at all. A block (an interface
    block, a struct) is answered as its header, ending at the brace.
    """
    macros: dict[str, Any] = {name: '1' for name in defined}
    levels: list[Optional[bool]] = []
    braces = parens = 0
    current: list[str] = []
    for line in _COMMENT_RE.sub(' ', source).split('\n'):
        directive = line.strip()
        if directive.startswith('#'):
            words = directive[1:].split()
            word = words[0] if words else ''
            if word in ('if', 'ifdef', 'ifndef'):
                levels.append(_condition(directive, word, macros))
            elif word == 'else' and levels:
                levels[-1] = None if levels[-1] is None else not levels[-1]
            elif word == 'elif' and levels:
                levels[-1] = None
            elif word == 'endif':
                if levels:
                    levels.pop()
            elif word in ('define', 'undef') and len(words) > 1 and False not in levels:
                name = words[1].split('(')[0]
                if None in levels:
                    macros[name] = _UNDECIDED
                elif word == 'undef':
                    macros[name] = _UNDEFINED
                else:
                    macros[name] = ' '.join(words[2:]) or '1'
            continue
        if False in levels:
            continue
        conditional = None in levels
        for character in line + '\n':
            if braces == 0 and parens == 0 and character in ';{':
                yield ''.join(current), conditional
                current = []
            elif braces == 0:
                current.append(character)
            if character == '{':
                braces += 1
            elif character == '}':
                braces = max(0, braces - 1)
            elif character == '(':
                parens += 1
            elif character == ')':
                parens = max(0, parens - 1)
            if braces == 0 and character == '}':
                current = []


def vertex_outputs(source: str, defined: Iterable[str] = ()) -> list[VertexOutput]:
    """Every ``out`` the vertex shader ``source`` hands on to be shaded, in order.

    ``vView``, which the vertex strategy's routing declares for itself, is not
    among them: a geometry stage writes its own. ``defined`` names the macros
    the vertex shader is compiled with, which decide the conditions on them.

    A declaration is read as it is written: ``[layout(...)] [interpolation
    qualifiers] out type name;``. Any other form -- an array, several names in
    one declaration, an interface block -- or an output inside a preprocessor
    conditional that the source and ``defined`` do not decide raises
    ``ValueError`` naming it, since the geometry stage made from this would
    declare an input the vertex stage does not write.
    """
    found = []
    for statement, conditional in _file_scope_statements(source, defined):
        # A function's ``out`` parameters are inside its parentheses.
        if 'out' not in _PARENTHESISED_RE.sub(' ', statement).split():
            continue
        declaration = ' '.join(statement.split()).replace('( ', '(').replace(' )', ')')
        match = _OUTPUT_RE.match(declaration)
        if match is None:
            raise ValueError('a shared multi-view draw reads vertex outputs declared '
                             'as "[qualifiers] out type name;", not %r' % (declaration,))
        qualifiers, kind, name = match.groups()
        if name in _ROUTING_OUTPUTS:
            continue
        if conditional:
            raise ValueError('a shared multi-view draw reads vertex outputs declared '
                             'unconditionally; %r is inside a preprocessor '
                             'conditional' % (declaration,))
        qualifiers = qualifiers.strip()
        found.append(VertexOutput(kind, name, 'flat' in qualifiers.split(), qualifiers))
    return found


def vertex_routing_source(vertex_source: str, views: int, extension: str) -> str:
    """``vertex_source`` compiled to route each instanced copy to its view.

    GLSL 4.10 with the extension that gives the vertex stage
    ``gl_ViewportIndex``, and ``MULTIVIEW_VERTEX`` switching on the
    ``routeToView`` call each lit vertex shader ends with.
    """
    lines = vertex_source.split('\n')
    for index, line in enumerate(lines):
        if line.lstrip().startswith('#version'):
            lines[index] = '#version 410 core'
            break
    return inject_defines('\n'.join(lines), [
        '#extension %s : require' % extension,
        '#define MULTIVIEW_VIEWS %d' % int(views),
        '#define MULTIVIEW_VERTEX 1',
    ])


def geometry_input_defines(source: str) -> list[str]:
    """``#define`` lines renaming each vertex output for a geometry stage to read.

    Spliced into the vertex shader after its ``#version``, they rename the
    declaration and every write to it, so the geometry stage can read
    ``gs_vNormal`` and write ``vNormal`` -- the name the fragment shader reads.
    """
    return ['#define %s %s%s' % (output.name, GEOMETRY_INPUT_PREFIX, output.name)
            for output in vertex_outputs(source, SHARED_DRAW_DEFINES)]


def geometry_stage_source(vertex_source: str, views: int,
                          gl_version: tuple[int, int],
                          position: str = 'vPosition') -> str:
    """A geometry shader sending each triangle to the views in ``viewMask``.

    Generated from the vertex shader it follows, so the two agree about what
    passes between them. It is invoked once per view; an invocation whose view
    is not in the draw's mask emits nothing, and one whose view is emits the
    triangle with its ``gl_ViewportIndex`` and with ``gl_Position`` taken from
    ``position`` -- an eye-space position in the reference camera's space --
    through that view's ``refToClip``. ``vView`` tells the fragment shader
    which view it is shading.

    ``gl_version`` picks the header: GLSL 4.10 has both the invocations and the
    viewport index; 4.00 asks for viewport arrays; 3.30 asks for both.
    """
    from OpenGLContext.multiview.strategy import MAX_VIEWS
    if not 2 <= int(views) <= MAX_VIEWS:
        raise ValueError('a shared draw reaches 2 to %d views, not %r'
                         % (MAX_VIEWS, views))
    if tuple(gl_version) >= (4, 1):
        header = ['#version 410 core']
    elif tuple(gl_version) >= (4, 0):
        header = ['#version 400 core',
                  '#extension GL_ARB_viewport_array : require']
    else:
        header = ['#version 330 core',
                  '#extension GL_ARB_gpu_shader5 : require',
                  '#extension GL_ARB_viewport_array : require']
    outputs = vertex_outputs(vertex_source, SHARED_DRAW_DEFINES)
    if not any(output.name == position for output in outputs):
        raise ValueError('the vertex stage declares no %r to project' % (position,))
    lines = header + [
        '#define MULTIVIEW_VIEWS %d' % int(views),
        '#include "_multiview_inc.glsl"',
        'layout(triangles, invocations = %d) in;' % int(views),
        'layout(triangle_strip, max_vertices = 3) out;',
    ]
    for output in outputs:
        qualifiers = output.qualifiers + ' ' if output.qualifiers else ''
        lines.append('%sin %s %s%s[];' % (
            qualifiers, output.type, GEOMETRY_INPUT_PREFIX, output.name))
        lines.append('%sout %s %s;' % (qualifiers, output.type, output.name))
    lines += [
        'flat out int vView;',
        'void main() {',
        '    int view = gl_InvocationID;',
        '    if (((viewMask >> uint(view)) & 1u) == 0u) return;',
        '    for (int i = 0; i < 3; ++i) {',
    ]
    for output in outputs:
        lines.append('        %s = %s%s[i];' % (
            output.name, GEOMETRY_INPUT_PREFIX, output.name))
    lines += [
        '        vView = view;',
        '        gl_ViewportIndex = view;',
        '        gl_Position = views[view].refToClip * vec4(%s%s[i], 1.0);'
        % (GEOMETRY_INPUT_PREFIX, position),
        '        EmitVertex();',
        '    }',
        '    EndPrimitive();',
        '}',
    ]
    return _resolve_includes('\n'.join(lines), set())
