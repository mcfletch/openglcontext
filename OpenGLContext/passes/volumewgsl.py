"""The WGSL of a volume's ray march, generated from the same plan as the GLSL (no GL, no wgpu)

:func:`source` answers the module of one :class:`~OpenGLContext.scenegraph.volumestyles.Plan`: ``layer_display.wgsl``
(the display and fog), then ``volume.wgsl`` with its markers filled.  The march and the lights are hand-written in
``volume.wgsl`` beside ``volume.vert`` and ``volume.frag``; what the plan decides is generated here: the uniform
block of the plan's values (:func:`block_layout`), the textures its styles read (:func:`texture_bindings`) and a
function for each of its styles, which :meth:`Plan.source <OpenGLContext.scenegraph.volumestyles.Plan.source>` writes as
GLSL.  The plan's :attr:`~OpenGLContext.scenegraph.volumestyles.Plan.signature` is equal for every plan this module
makes the same WGSL from.

The block is laid out as std140 lays it out, which WGSL's rules for a uniform buffer give for these members: a
scalar array is an array of ``vec4`` that holds one scalar in each ``x``, so a plan's values are packed by
:class:`~OpenGLContext.render.uniforms.UniformValues` as they are for GL.  After the members come the frame's display
(``LayerDisplay``), the lights' count and scope mask, and the lights as ``webgpuscene.LightRecord.pack`` writes them.
"""
from __future__ import annotations

import re
from typing import Any

from OpenGLContext.passes.shadersource import wgsl_source
from OpenGLContext.passes.volumemath import MAX_LIGHTS, block_fields
from OpenGLContext.render.device import UniformBlockLayout, UniformField, UniformType
from OpenGLContext.scenegraph.volumestyles import Step

__all__ = ['FIRST_TEXTURE_BINDING', 'LIGHT_BYTES', 'block_layout', 'defines', 'source', 'texture_bindings']

#: The binding of the first style texture; the voxels are 1 and 2 (texture and sampler), the scene's depth 3.
FIRST_TEXTURE_BINDING = 4
#: The bytes of one ``Light`` of ``volume.wgsl``.
LIGHT_BYTES = 96

#: The members the WebGPU block has before those of the GL block: the clip matrix of the vertex stage and the target's size.
_LEADING = (UniformField('uClip', UniformType.MAT4), UniformField('uTarget', UniformType.VEC4))

_SCALAR = {UniformType.FLOAT: 'f32', UniformType.INT: 'i32', UniformType.UINT: 'u32', UniformType.BOOL: 'u32'}
_VECTOR = {UniformType.VEC2: 'vec2<f32>', UniformType.VEC3: 'vec3<f32>', UniformType.VEC4: 'vec4<f32>',
           UniformType.IVEC4: 'vec4<i32>', UniformType.MAT4: 'mat4x4<f32>'}
#: What each element of an array of scalars is: a ``vec4``, as std140 strides it.
_ARRAY_ELEMENT = {UniformType.FLOAT: 'vec4<f32>', UniformType.INT: 'vec4<i32>', UniformType.UINT: 'vec4<u32>',
                  UniformType.BOOL: 'vec4<u32>'}
_WEIGHTS = {
    'CONSTANT': 'volume.s%d_weight%d', 'ALPHA1': 'c.a', 'ALPHA2': 'blend.a',
    'ONE_MINUS_ALPHA1': '(1.0 - c.a)', 'ONE_MINUS_ALPHA2': '(1.0 - blend.a)',
}
#: How a voxel's components (in its first one to four places) are read from the sampled colour, by the number of channels.
_RAW = {1: 'vec4<f32>(%s.r, 0.0, 0.0, 0.0)', 2: 'vec4<f32>(%s.r, %s.a, 0.0, 0.0)', 3: 'vec4<f32>(%s.rgb, 0.0)', 4: '%s'}
_MODES = {'composite': 0, 'projection': 1, 'isosurface': 2}


def block_layout(plan: Any) -> UniformBlockLayout:
    """The std140 layout of the members of ``plan``'s block, without the display and the lights that follow them."""
    return UniformBlockLayout.std140([*_LEADING, *block_fields(plan)])


def _member(field: UniformField) -> str:
    kind = field.type
    assert isinstance(kind, UniformType)
    if field.count > 1:
        element = _ARRAY_ELEMENT.get(kind, _VECTOR.get(kind))
        return '    %s: array<%s, %d>,' % (field.name, element, field.count)
    return '    %s: %s,' % (field.name, _SCALAR.get(kind) or _VECTOR[kind])


def block_declaration(plan: Any) -> str:
    """The ``VolumeBlock`` struct of ``plan``, and ``volume``, the binding it is read through."""
    members = '\n'.join(_member(field) for field in block_layout(plan).fields)
    return ('struct VolumeBlock {\n%s\n    display: LayerDisplay,\n    // x: the lights in use, y: the bits of the lights that do not light this volume\n'
            '    lights_info: vec4<u32>,\n    lights: array<Light, MAX_LIGHTS>,\n}\n\n'
            '@group(0) @binding(0) var<uniform> volume: VolumeBlock;\n' % (members,))


def texture_bindings(plan: Any) -> list[tuple[str, int, int]]:
    """``(name, texture binding, sampler binding)`` of each texture ``plan`` samples, in the order of ``plan.textures``."""
    return [(slot.name, FIRST_TEXTURE_BINDING + 2 * index, FIRST_TEXTURE_BINDING + 2 * index + 1)
            for index, slot in enumerate(plan.textures)]


def _texture_declarations(plan: Any) -> str:
    lines = []
    for name, texture, sampler in texture_bindings(plan):
        lines.append('@group(0) @binding(%d) var %s: texture_3d<f32>;' % (texture, name))
        lines.append('@group(0) @binding(%d) var %s_smp: sampler;' % (sampler, name))
    return '\n'.join(lines)


def defines(plan: Any) -> dict[str, int]:
    """The values the conditional lines of ``volume.wgsl`` read for ``plan``."""
    return {
        'VOLUME_MODE': _MODES[plan.mode],
        'VOLUME_GRADIENT': int(plan.gradient and plan.mode != 'projection'),
        'VOLUME_SEGMENTED': int(plan.segmented),
        'VOLUME_SKIP_CLEAR': int(plan.clearStaysClear),
        'VOLUME_GRADIENT_TEXTURE': int(any(slot.name == 'gradients' for slot in plan.textures)),
    }


_CONDITION = re.compile(r'\s*// #(if|else|endif)\b\s*(\w+)?\s*(?:==\s*(\d+))?\s*$')


def conditioned(text: str, values: dict[str, int]) -> str:
    """``text`` with the lines between ``// #if NAME`` (or ``NAME == n``) and ``// #endif`` kept where the condition holds in ``values``."""
    kept: list[str] = []
    live = [True]
    for line in text.split('\n'):
        found = _CONDITION.fullmatch(line)
        if found is None:
            if all(live):
                kept.append(line)
            continue
        word, name, number = found.groups()
        if word == 'if':
            held = values[name] == int(number) if number is not None else bool(values[name])
            live.append(held)
        elif word == 'else':
            live[-1] = not live[-1]
        else:
            live.pop()
    return '\n'.join(kept)


def _raw(name: str, channels: int) -> str:
    return _RAW.get(channels, '%s').replace('%s', name)


def _prefix(index: int) -> str:
    return 'volume.s%d_' % (index,)


def _normal(step: Step, index: int) -> str:
    if 'normals' in step.textures:
        name = 's%d_normals' % (index,)
        return '    let n = texture_normal(%s, %s_smp, s.tc);' % (name, name)
    return '    let n = s.normal;'


def _function(plan: Any, index: int) -> str:
    step = plan.steps[index]
    kind = step.kind
    p = _prefix(index)
    body: list[str]
    if kind in ('default', 'surface'):
        body = ['    return c;']
    elif kind == 'opacity':
        raw = _raw('s.voxel', step.channels)
        table = 's%d_table' % (index,)
        if 'table' not in step.textures:
            body = ['    return vec4<f32>(s.voxel.rgb, %s.x);' % (raw,)]
        elif any(slot.name == step.textures['table'] and slot.kind == 'table3d' for slot in plan.textures):
            body = ['    return textureSampleLevel(%s, %s_smp, %s.xyz, 0.0);' % (table, table, raw)]
        else:
            body = ['    return textureSampleLevel(%s, %s_smp, vec3<f32>(%s.xy, 0.5), 0.0);' % (table, table, raw)]
    elif kind == 'boundary':
        body = ['    return vec4<f32>(c.rgb, c.a * (%sretained + %sboundary * pow(max(s.gradient, 1e-6), %sexponent)));' % (p, p, p)]
    elif kind == 'cartoon':
        body = [_normal(step, index),
                '    let facing = dot(n, s.V);',
                '    if (facing < 0.0) { return vec4<f32>(c.rgb, 0.0); }',
                '    let angle = acos(min(facing, 1.0));',
                '    let bin = min(i32(angle / (0.5 * PI) * f32(%ssteps)), %ssteps - 1);' % (p, p),
                '    let colour = %spalette[bin];' % (p,),
                '    return vec4<f32>(colour.rgb, c.a * colour.a);']
    elif kind == 'composed':
        body = ['    var g = c;']
        body += ['    g = style%d(g, s);' % (child,) for child in step.children]
        body.append('    return g;')
    elif kind == 'edge':
        body = [_normal(step, index),
                '    let facing = abs(dot(n, s.V));',
                '    if (facing >= %sthreshold) { return c; }' % (p,),
                '    return vec4<f32>(c.rgb * facing + %scolor * (1.0 - facing), c.a);' % (p,)]
    elif kind == 'silhouette':
        body = [_normal(step, index),
                '    let facing = abs(dot(n, s.V));',
                '    return vec4<f32>(c.rgb, c.a * (%sretained + %sboundary * pow(max(1.0 - facing, 1e-6), %ssharpness)));' % (p, p, p)]
    elif kind == 'tone':
        body = [_normal(step, index),
                '    return vec4<f32>(tone_mapped(n, s.position, %swarm, %scool), c.a);' % (p, p)]
    elif kind == 'shaded':
        has_material, lit = step.shape
        diffuse = p + 'diffuse' if has_material else 'c.rgb'
        body = ['    let opacity = c.a * %sopacity;' % (p,)]
        if not lit:
            body.append('    return vec4<f32>(%s, opacity);' % (diffuse,))
        else:
            body += [_normal(step, index),
                     '    let lit = shaded_lights(n, s, %s, %sambient * %s, %sspecular, %sshininess);' % (diffuse, p, diffuse, p, p),
                     '    return vec4<f32>(clamp(%semissive + lit, vec3<f32>(0.0), vec3<f32>(1.0)), opacity);' % (p,)]
    elif kind == 'blended':
        body = _blended(plan, step, index)
    else:  # pragma: no cover - every kind the plan makes has WGSL
        raise ValueError(kind)
    return 'fn style%d(c: vec4<f32>, s: VSample) -> vec4<f32> {\n%s\n}' % (index, '\n'.join(body))


def _blended(plan: Any, step: Step, index: int) -> list[str]:
    functions, channels, normals = step.shape
    voxels = 's%d_voxels' % (index,)
    raw = _raw('b.voxel', channels)
    body = ['    var b = s;',
            '    b.voxel = textureSampleLevel(%s, %s_smp, s.tc, 0.0);' % (voxels, voxels)]
    if normals:
        body.append('    b = gradient_of(b, %s, %s_smp);' % (voxels, voxels))
    body.append('    var blend = vec4<f32>(b.voxel.rgb, %s.x);' % (raw,))
    if step.second >= 0:
        body.append('    blend = style%d(blend, b);' % (step.second,))
    for which, function in enumerate(functions, 1):
        if function == 'TABLE':
            table = 's%d_weightTable%d' % (index, which)
            weight = 'textureSampleLevel(%s, %s_smp, vec3<f32>(c.a, blend.a, 0.5), 0.0).r' % (table, table)
        else:
            weight = _WEIGHTS[function]
            if '%d' in weight:
                weight = weight % (index, which)
        body.append('    let w%d = %s;' % (which, weight))
    body.append('    return clamp(c * w1 + blend * w2, vec4<f32>(0.0), vec4<f32>(1.0));')
    return body


def _top(plan: Any) -> str:
    if plan.mode == 'isosurface':
        body = ['    let c = vec4<f32>(s.voxel.rgb, 1.0);']
        for index, root in enumerate(plan.roots):
            body.append('    if (s.surface == %d) { return style%d(c, s); }' % (index, root))
    else:
        body = ['    let c = vec4<f32>(s.voxel.rgb, %s.x);' % (_raw('s.voxel', plan.channels),)]
        if plan.segmented:
            body.append('    if ((volume.segmentsOff[s.segment >> 5].x & (1u << u32(s.segment & 31))) != 0u) { return vec4<f32>(0.0); }')
        for index, root in enumerate(plan.roots):
            if root >= 0:
                body.append('    if (s.segment == %d) { return style%d(c, s); }' % (index, root))
    body.append('    return c;')
    return 'fn volume_style(s: VSample) -> vec4<f32> {\n%s\n}' % ('\n'.join(body),)


def styles(plan: Any) -> str:
    """The WGSL of a plan's styles: a ``style<n>(c, s)`` for each step, and ``volume_style(s)``, one sample's colour and opacity."""
    lines = [_function(plan, index) for index in range(len(plan.steps) - 1, -1, -1)]
    lines.append(_top(plan))
    return '\n'.join(lines) + '\n'


def _fill(text: str, marker: str, replacement: str) -> str:
    """``text`` with the line that is only ``// <marker>`` replaced by ``replacement``."""
    lines = text.split('\n')
    at = lines.index('// ' + marker)
    lines[at] = replacement
    return '\n'.join(lines)


def source(plan: Any) -> str:
    """The WGSL module that draws ``plan``: the vertex entry ``volume_vertex`` and the fragment entry ``volume_fragment``."""
    text = conditioned(wgsl_source('volume.wgsl'), defines(plan))
    text = _fill(text, '@VOLUME_CONSTANTS@', 'const MAX_LIGHTS = %d;' % (MAX_LIGHTS,))
    text = _fill(text, '@VOLUME_BLOCK@', block_declaration(plan))
    text = _fill(text, '@VOLUME_TEXTURES@', _texture_declarations(plan))
    text = _fill(text, '@VOLUME_STYLES@', styles(plan))
    return wgsl_source('layer_display.wgsl') + '\n' + text
