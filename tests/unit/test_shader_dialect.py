"""Shader source is written once, as GLSL 330 core, and each device gets its dialect.

The ES backend's :class:`ShaderDialect` is made from a device (a
:class:`~OpenGLContext.render.capabilities.RenderCapabilities`) and rewrites
the header and extension lines of a shader; the desktop backend's text step
returns the source.  These cases build devices from strings; the last class
compiles every shader in the package on a real ES context.
"""

import re

import pytest

from OpenGLContext.backends.gl import dialect as gl_dialect
from OpenGLContext.backends.gles.dialect import ShaderDialect
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.shading import ShaderDialectError


def device(version, extensions=()):
    return RenderCapabilities.from_strings(version, extensions)


FRAGMENT = """#version 330 core
#define MAX_LIGHTS 4
// the colour a surface leaves
uniform sampler2D tex;
in vec2 uv;
out vec4 colour;
void main() { colour = texture(tex, uv); }
"""


def lines(text):
    return text.split('\n')


class TestDesktop:
    def test_a_desktop_device_gets_the_source_unchanged(self):
        assert gl_dialect.translate(FRAGMENT) == FRAGMENT
        assert gl_dialect.translate(FRAGMENT, 'fragment') == FRAGMENT

    def test_a_source_with_no_version_line_is_unchanged(self):
        text = 'void main() {}\n'
        assert gl_dialect.translate(text) == text


class TestEsHeader:
    @pytest.mark.parametrize(
        ('es', 'header'),
        [
            ('OpenGL ES 3.2', '#version 320 es'),
            ('OpenGL ES 3.1', '#version 310 es'),
            ('OpenGL ES 3.0', '#version 300 es'),
        ],
    )
    def test_the_version_line_names_the_devices_es_shading_language(self, es, header):
        out = ShaderDialect.for_device(device(es)).translate(FRAGMENT)
        assert lines(out)[0] == header

    @pytest.mark.parametrize('desktop', ['330 core', '400 core', '410 core', '450 core', '330'])
    def test_every_desktop_version_line_is_replaced(self, desktop):
        text = FRAGMENT.replace('330 core', desktop)
        out = ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(text)
        assert lines(out)[0] == '#version 320 es'

    def test_a_source_already_written_for_es_is_left_alone(self):
        text = FRAGMENT.replace('#version 330 core', '#version 300 es')
        assert ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(text) == text

    def test_the_rest_of_the_source_follows_in_order(self):
        out = ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(FRAGMENT)
        body = [l for l in lines(out) if not l.startswith(('precision', '#line'))]
        assert body[1:] == lines(FRAGMENT)[1:]


def numbered(text):
    """``{line number: text}`` as a compiler counts them, following ``#line``."""
    current = 1
    found = {}
    for line in lines(text):
        if line.startswith('#line '):
            current = int(line.split()[1])
            continue
        found[current] = line
        current += 1
    return found


class TestLineNumbers:
    """A compiler's line numbers still name the author's lines."""

    SOURCE = (
        '#version 330 core\n#define A 1\n#extension GL_ARB_explicit_attrib_location : enable\n'
        '// note\nuniform sampler2D tex;\nin vec2 uv;\nout vec4 colour;\n'
        'void main() { colour = texture(tex, uv); }\n'
    )

    @pytest.mark.parametrize('es', ['OpenGL ES 3.2', 'OpenGL ES 3.1', 'OpenGL ES 3.0'])
    def test_every_source_line_keeps_its_number(self, es):
        out = numbered(ShaderDialect.for_device(device(es)).translate(self.SOURCE))
        for number, text in enumerate(lines(self.SOURCE), start=1):
            if number == 1 or text.startswith('#extension') or not text:
                continue
            assert out[number] == text, (number, text)

    def test_a_source_with_its_own_line_directives_keeps_the_numbers_it_gave(self):
        source = '#version 330 core\n#line 100\nuniform sampler2D tex;\nin vec2 uv;\nvoid main() {}\n'
        out = numbered(ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(source))
        assert out[100] == 'uniform sampler2D tex;'
        assert out[101] == 'in vec2 uv;'

    def test_a_requested_extension_does_not_move_the_lines_after_it(self):
        source = FRAGMENT.replace('void main() {', 'void main() { gl_ClipDistance[0] = 1.0;')
        out = numbered(ShaderDialect.for_device(
            device('OpenGL ES 3.2', ['GL_EXT_clip_cull_distance'])
        ).translate(source))
        for number, text in enumerate(lines(source), start=1):
            if number > 1 and text:
                assert out[number] == text


class TestPrecision:
    def test_the_defaults_a_fragment_shader_lacks_are_declared_after_the_preprocessor_lines(self):
        out = lines(ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(FRAGMENT))
        first = next(i for i, l in enumerate(out) if l.startswith('precision'))
        assert out[first - 1].startswith('//') or out[first - 1].startswith('#')
        assert out.index('uniform sampler2D tex;') > first
        assert out.index('#define MAX_LIGHTS 4') < first

    def test_every_sampler_type_the_engine_uses_has_a_default(self):
        out = ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(FRAGMENT)
        for name in ('float', 'int', 'sampler2D', 'samplerCube', 'sampler3D',
                     'sampler2DArray', 'sampler2DShadow', 'samplerCubeShadow',
                     'sampler2DArrayShadow', 'isampler2D', 'usampler2D'):
            assert 'precision highp %s;' % name in out

    def test_a_comment_block_before_the_first_declaration_does_not_end_the_header(self):
        text = '#version 330 core\n/* a long\n   comment */\nin vec4 p;\n'
        out = lines(ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(text))
        assert out.index('in vec4 p;') > max(
            i for i, l in enumerate(out) if l.startswith('precision')
        )
        assert out.index('   comment */') < out.index('precision highp float;')

    def test_a_declaration_in_a_branch_that_is_not_taken_does_not_hold_the_defaults(self):
        text = ('#version 330 core\n#define SOLID 0\n#if SOLID\nuniform float amount;\n#endif\n'
                'in vec4 p;\n')
        out = lines(ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(text))
        assert out.index('precision highp float;') < out.index('#if SOLID')

    def test_the_numbers_after_defaults_put_before_a_branch_are_the_authors(self):
        text = '#version 330 core\n#if 0\nuniform float amount;\n#endif\nin vec4 p;\n'
        out = lines(ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(text))
        number = int(out[out.index('#if 0') - 1].split()[1])
        assert number == 2

    def test_a_branch_that_asks_for_an_extension_keeps_the_defaults_inside_it(self):
        text = ('#version 330 core\n#ifdef WITH_IT\n#extension GL_OES_foo : enable\n'
                'uniform float amount;\n#endif\n')
        out = lines(ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(text))
        assert out.index('#extension GL_OES_foo : enable') < out.index('precision highp float;')

    def test_the_defaults_come_before_a_branch_that_closes_before_the_first_declaration_too(self):
        text = '#version 330 core\n#ifndef A\n#define A 1\n#endif\nin vec4 p;\n'
        out = lines(ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(text))
        assert out.index('#endif') < out.index('precision highp float;') < out.index('in vec4 p;')

    def test_the_precision_is_chosen_by_the_dialect(self):
        dialect = ShaderDialect.for_device(device('OpenGL ES 3.2'), precision='mediump')
        assert 'precision mediump float;' in dialect.translate(FRAGMENT)


#: What ANGLE reports on a Direct3D 11 device: OpenGL ES 3.1 with texture buffers and clip distances by extension, and no
#: cube map arrays.
ANGLE = ('OpenGL ES 3.1', ('GL_EXT_texture_buffer', 'GL_EXT_clip_cull_distance'))


class TestAFeatureThatIsAnExtension:
    """Below ES 3.2 a type of an extension is a reserved word until the extension is asked for."""

    @pytest.mark.parametrize('es', ['OpenGL ES 3.0', 'OpenGL ES 3.1'])
    def test_no_precision_is_declared_for_a_type_the_source_has_no_extension_for(self, es):
        out = ShaderDialect.for_device(device(es, ('GL_EXT_texture_buffer', 'GL_EXT_texture_cube_map_array'))).translate(FRAGMENT)
        assert 'samplerBuffer' not in out
        assert 'samplerCubeArray' not in out

    @pytest.mark.parametrize('kind', ['samplerBuffer', 'isamplerBuffer', 'usamplerBuffer'])
    def test_each_buffer_type_asks_for_the_extension_and_declares_its_precision(self, kind):
        text = '#version 330 core\nuniform %s data;\n' % kind
        out = ShaderDialect.for_device(device(*ANGLE)).translate(text)
        assert '#extension GL_EXT_texture_buffer : require' in out
        assert 'precision highp %s;' % kind in out

    def test_a_type_named_only_in_a_comment_is_not_asked_for(self):
        text = '#version 330 core\n// one samplerCubeArrayShadow\n/* or a\n   usamplerBuffer */\nuniform sampler2D tex;\n'
        assert '#extension' not in ShaderDialect.for_device(device(*ANGLE)).translate(text)

    def test_a_type_in_a_branch_a_define_of_0_leaves_out_is_not_asked_for(self):
        text = ('#version 330 core\n#define ZONES 0\n#if ZONES\nuniform samplerCubeArray probes;\n#else\n'
                'uniform samplerCube probes;\n#endif\n')
        out = ShaderDialect.for_device(device(*ANGLE)).translate(text)
        assert 'precision highp samplerCubeArray;' not in out

    def test_a_type_in_a_branch_a_define_of_1_keeps_is_asked_for(self):
        text = '#version 330 core\n#define ZONES 1\n#if ZONES\nuniform samplerCubeArray probes;\n#endif\n'
        with pytest.raises(ShaderDialectError, match='cube_map_array'):
            ShaderDialect.for_device(device(*ANGLE)).translate(text)

    @pytest.mark.parametrize('name', ['pbr.vert', 'pbr.frag', 'shadow_depth.vert', 'shadow_depth.frag', 'vrml97_lighting.vert'])
    def test_the_scene_shaders_have_a_form_without_cube_map_arrays(self, name):
        from OpenGLContext.passes import shadersource

        stage = 'vertex' if name.endswith('vert') else 'fragment'
        out = ShaderDialect.for_device(device(*ANGLE)).translate(shadersource.preprocess_shader(name), stage=stage)
        assert out.startswith('#version 310 es') or '#version 310 es' in out


class TestExtensions:
    def with_extension(self, name):
        return FRAGMENT.replace('#define', '#extension %s : require\n#define' % name, 1)

    @pytest.mark.parametrize(
        'name',
        [
            'GL_ARB_compute_shader',
            'GL_ARB_shader_storage_buffer_object',
            'GL_ARB_shader_image_load_store',
            'GL_ARB_gpu_shader5',
        ],
    )
    def test_extensions_that_es_31_and_32_have_as_core_are_dropped(self, name):
        out = ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(
            self.with_extension(name)
        )
        assert '#extension' not in out

    @pytest.mark.parametrize(
        'name',
        [
            'GL_ARB_explicit_attrib_location',
            'GL_ARB_uniform_buffer_object',
            'GL_ARB_draw_instanced',
        ],
    )
    def test_extensions_that_es_30_has_as_core_are_dropped_on_every_es_device(self, name):
        for es in ('OpenGL ES 3.0', 'OpenGL ES 3.1', 'OpenGL ES 3.2'):
            out = ShaderDialect.for_device(device(es)).translate(self.with_extension(name))
            assert '#extension' not in out

    def test_explicit_uniform_locations_are_core_from_es_31(self):
        text = self.with_extension('GL_ARB_explicit_uniform_location')
        assert '#extension' not in ShaderDialect.for_device(device('OpenGL ES 3.1')).translate(text)
        with pytest.raises(ShaderDialectError, match='GL_ARB_explicit_uniform_location'):
            ShaderDialect.for_device(device('OpenGL ES 3.0')).translate(text)

    def test_cube_map_arrays_are_core_in_es_32_and_an_extension_before(self):
        text = self.with_extension('GL_ARB_texture_cube_map_array')
        core = ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(text)
        assert '#extension' not in core
        older = ShaderDialect.for_device(
            device('OpenGL ES 3.1', ['GL_EXT_texture_cube_map_array'])
        ).translate(text)
        assert '#extension GL_EXT_texture_cube_map_array : require' in older
        assert 'GL_ARB' not in older

    @pytest.mark.parametrize('provided', ['GL_EXT_shader_viewport_index_layer', 'GL_NV_viewport_array2'])
    def test_a_layer_from_the_vertex_stage_asks_for_the_es_extension_that_has_it(self, provided):
        text = self.with_extension('GL_ARB_shader_viewport_layer_array')
        out = ShaderDialect.for_device(device('OpenGL ES 3.2', [provided])).translate(text)
        assert '#extension %s : require' % provided in out
        assert 'GL_ARB' not in out

    def test_a_layer_from_the_vertex_stage_is_refused_where_no_es_extension_has_it(self):
        with pytest.raises(ShaderDialectError, match='GL_ARB_shader_viewport_layer_array'):
            ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(
                self.with_extension('GL_ARB_shader_viewport_layer_array'))

    def test_an_arb_extension_with_no_es_equivalent_is_refused_by_name(self):
        with pytest.raises(ShaderDialectError, match='GL_ARB_viewport_array'):
            ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(
                self.with_extension('GL_ARB_viewport_array')
            )

    def test_vendor_extensions_pass_through(self):
        out = ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(
            self.with_extension('GL_EXT_shader_framebuffer_fetch')
        )
        assert '#extension GL_EXT_shader_framebuffer_fetch : require' in out

    def test_clip_distance_asks_for_its_extension_straight_after_the_version(self):
        text = FRAGMENT.replace('void main() {', 'void main() { gl_ClipDistance[0] = 1.0;')
        out = lines(ShaderDialect.for_device(
            device('OpenGL ES 3.2', ['GL_EXT_clip_cull_distance'])
        ).translate(text))
        assert out[1] == '#extension GL_EXT_clip_cull_distance : require'

    def test_clip_distance_on_a_device_without_it_is_refused_by_name(self):
        text = FRAGMENT.replace('void main() {', 'void main() { gl_ClipDistance[0] = 1.0;')
        with pytest.raises(ShaderDialectError, match='gl_ClipDistance'):
            ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(text)

    def test_a_buffer_texture_below_es_32_asks_for_its_extension(self):
        text = FRAGMENT.replace('uniform sampler2D tex;', 'uniform samplerBuffer tex;')
        out = ShaderDialect.for_device(
            device('OpenGL ES 3.1', ['GL_EXT_texture_buffer'])
        ).translate(text)
        assert '#extension GL_EXT_texture_buffer : require' in out
        core = ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(text)
        assert '#extension' not in core

    def test_a_buffer_texture_with_no_support_is_refused_by_name(self):
        text = FRAGMENT.replace('uniform sampler2D tex;', 'uniform samplerBuffer tex;')
        with pytest.raises(ShaderDialectError, match='samplerBuffer'):
            ShaderDialect.for_device(device('OpenGL ES 3.1')).translate(text)

    def test_a_viewport_index_has_no_es_form(self):
        text = FRAGMENT.replace('void main() {', 'void main() { gl_ViewportIndex = 1;')
        with pytest.raises(ShaderDialectError, match='gl_ViewportIndex'):
            ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(text)

    def test_a_name_in_an_inactive_branch_is_not_the_shaders(self):
        text = FRAGMENT.replace(
            'void main() {',
            '#ifdef MULTIVIEW_VERTEX\nvoid pick() { gl_ViewportIndex = 1; }\n#endif\nvoid main() {',
        )
        out = ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(text)
        assert 'gl_ViewportIndex' in out

    def test_the_same_branch_defined_is_refused(self):
        text = FRAGMENT.replace(
            'void main() {',
            '#ifdef MULTIVIEW_VERTEX\nvoid pick() { gl_ViewportIndex = 1; }\n#endif\nvoid main() {',
        ).replace('#define MAX_LIGHTS 4', '#define MAX_LIGHTS 4\n#define MULTIVIEW_VERTEX')
        with pytest.raises(ShaderDialectError, match='gl_ViewportIndex'):
            ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(text)

    def test_an_else_branch_counts_where_the_condition_is_not_defined(self):
        text = FRAGMENT.replace(
            'void main() {',
            '#ifdef OFFSCREEN\nvoid a() {}\n#else\nvoid pick() { gl_ViewportIndex = 1; }\n#endif\nvoid main() {',
        )
        with pytest.raises(ShaderDialectError, match='gl_ViewportIndex'):
            ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(text)

    def test_ifndef_and_defined_forms_are_read(self):
        text = FRAGMENT.replace(
            'void main() {',
            '#if defined(FOO) && !defined(BAR)\nvoid p() { gl_ViewportIndex = 1; }\n#endif\nvoid main() {',
        )
        # An expression this scan does not evaluate counts as taken.
        with pytest.raises(ShaderDialectError, match='gl_ViewportIndex'):
            ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(text)
        guarded = FRAGMENT.replace(
            'void main() {',
            '#ifndef QUIET\nvoid p() {}\n#else\nvoid q() { gl_ViewportIndex = 1; }\n#endif\nvoid main() {',
        )
        assert 'gl_ViewportIndex' in ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(guarded)

    def test_geometry_shaders_below_es_32_ask_for_the_extension(self):
        text = '#version 410 core\nlayout(triangles) in;\nlayout(triangle_strip, max_vertices=3) out;\nvoid main() {}\n'
        out = ShaderDialect.for_device(
            device('OpenGL ES 3.1', ['GL_EXT_geometry_shader'])
        ).translate(text, stage='geometry')
        assert '#extension GL_EXT_geometry_shader : require' in out
        core = ShaderDialect.for_device(device('OpenGL ES 3.2')).translate(text, stage='geometry')
        assert '#extension' not in core

    def test_a_geometry_shader_with_no_support_is_refused(self):
        text = '#version 410 core\nlayout(triangles) in;\nvoid main() {}\n'
        with pytest.raises(ShaderDialectError, match='geometry'):
            ShaderDialect.for_device(device('OpenGL ES 3.0')).translate(text, stage='geometry')


class TestTheDialectIsCached:
    def test_the_same_device_gives_the_same_dialect(self):
        assert ShaderDialect.for_device(device('OpenGL ES 3.2')) is ShaderDialect.for_device(
            device('OpenGL ES 3.2')
        )

    def test_a_different_device_gives_a_different_one(self):
        assert ShaderDialect.for_device(device('OpenGL ES 3.2')) is not ShaderDialect.for_device(
            device('OpenGL ES 3.1')
        )


def _shader_files():
    import os

    from OpenGLContext.passes import shadersource

    stages = {'.vert': 'vertex', '.frag': 'fragment', '.comp': 'compute', '.geom': 'geometry'}
    return sorted(
        (name, stages[os.path.splitext(name)[1]])
        for name in os.listdir(shadersource.SHADER_DIR)
        if os.path.splitext(name)[1] in stages
    )


@pytest.mark.parametrize(('name', 'stage'), _shader_files())
def test_every_shader_in_the_package_translates(name, stage):
    """No shader names something the dialect has no form for on an ES 3.2 device."""
    from OpenGLContext.passes import shadersource

    dialect = ShaderDialect.for_device(
        device(
            'OpenGL ES 3.2',
            ['GL_EXT_clip_cull_distance', 'GL_EXT_texture_cube_map_array'],
        )
    )
    out = dialect.translate(shadersource.preprocess_shader(name), stage=stage)
    assert re.match(r'#version 320 es\b', out)
    assert 'GL_ARB_' not in out


class TestEveryShaderCompilesOnEs:
    """Each of the package's shaders compiled by a real ES driver."""

    @pytest.mark.parametrize(('name', 'stage'), _shader_files())
    def test_it_compiles(self, es_context, name, stage):
        from OpenGL import GL

        from OpenGLContext.passes import shadersource
        from OpenGLContext.render import capabilities

        # The volume shaders are templates: the volume pass declares the block of the plan's values,
        # defines its modes and splices in the style function of the plan, so they are built with a
        # stand-in.
        capabilities.reset_detected()
        from types import SimpleNamespace

        from OpenGLContext.passes import volumepass
        from OpenGLContext.render import uniforms
        from OpenGLContext.render.device import UniformBlockLayout
        declaration = uniforms.glsl_block('VolumeBlock', UniformBlockLayout.std140(
            volumepass.block_fields(SimpleNamespace(uniforms={}))))
        if name == 'volume.frag':
            source = shadersource.preprocess_shader(name, [
                '#define MAX_LIGHTS 4', '#define VOLUME_MODE 0', '#define VOLUME_GRADIENT 1',
                '#define VOLUME_SEGMENTED 0', '#define VOLUME_SKIP_CLEAR 0',
                '#define VOLUME_GRADIENT_TEXTURE 0',
            ]).replace('// @VOLUME_STYLES@', 'vec4 volumeStyle(VSample s) { return vec4(1.0); }').replace(
                '// @VOLUME_BLOCK@', declaration)
        elif name == 'volume.vert':
            source = shadersource.preprocess_shader(name).replace('// @VOLUME_BLOCK@', declaration)
        else:
            source = shadersource.preprocess_shader(name)
        caps = RenderCapabilities.detect()
        translated = ShaderDialect.for_device(caps).translate(source, stage=stage)
        kind = {
            'vertex': GL.GL_VERTEX_SHADER,
            'fragment': GL.GL_FRAGMENT_SHADER,
            'compute': GL.GL_COMPUTE_SHADER,
            'geometry': GL.GL_GEOMETRY_SHADER,
        }[stage]
        shader = GL.glCreateShader(kind)
        GL.glShaderSource(shader, translated)
        GL.glCompileShader(shader)
        log = GL.glGetShaderInfoLog(shader)
        assert GL.glGetShaderiv(shader, GL.GL_COMPILE_STATUS), log

    @pytest.mark.parametrize(('name', 'stage'), [
        (name, stage) for name, stage in _shader_files()
        if name in ('pbr.vert', 'pbr.frag', 'shadow_depth.vert', 'shadow_depth.frag', 'vrml97_lighting.vert',
                    'vrml97_unlit.vert', 'vrml97_line.vert', 'vrml97_point.vert', 'vrml97_vertex_color.vert')])
    def test_the_text_made_for_an_es_31_device_compiles(self, es_context, name, stage):
        """The driver here is asked for ``#version 310 es``, in which an extension's type is reserved until it is asked for."""
        from OpenGL import GL

        from OpenGLContext.passes import shadersource

        translated = ShaderDialect.for_device(device(*ANGLE)).translate(shadersource.preprocess_shader(name), stage=stage)
        shader = GL.glCreateShader({'vertex': GL.GL_VERTEX_SHADER, 'fragment': GL.GL_FRAGMENT_SHADER}[stage])
        GL.glShaderSource(shader, translated)
        GL.glCompileShader(shader)
        assert GL.glGetShaderiv(shader, GL.GL_COMPILE_STATUS), GL.glGetShaderInfoLog(shader)
