"""The engine's shader compile entry point gives each context its dialect."""

import pytest
from OpenGL import GL
from OpenGL.GL import shaders as pyopengl_shaders

from OpenGLContext.backends.gl import shaders as gl_shaders
from OpenGLContext.backends.gles import shaders as gles_shaders
from OpenGLContext.render import shading as shaders
from OpenGLContext.render.shading import ShaderDialectError

DESKTOP_FRAGMENT = """#version 330 core
out vec4 colour;
uniform vec4 tint;
void main() { colour = tint; }
"""

COMPUTE = """#version 430 core
layout(local_size_x = 1) in;
layout(std430, binding = 0) buffer Out { uint data[]; };
void main() { data[gl_GlobalInvocationID.x] = 7u; }
"""


class TestOnEs:
    def test_the_driver_is_sent_es_source_for_a_desktop_shader(self, es_context, monkeypatch):
        """What reaches the driver is checked, not what the driver refuses: Mesa's
        on-disk shader cache is keyed by the source text, so an ES context can be
        handed a desktop compile of the same string and accept it."""
        sent = []
        real = gles_shaders.GLES3.glShaderSource

        def spy(shader, parts):
            sent.extend(part.decode() for part in parts)
            return real(shader, parts)

        monkeypatch.setattr(gles_shaders.GLES3, 'glShaderSource', spy)
        shader = shaders.compileShader(DESKTOP_FRAGMENT, GL.GL_FRAGMENT_SHADER)
        assert GL.glGetShaderiv(shader, GL.GL_COMPILE_STATUS)
        assert [text.split('\n')[0] for text in sent] == ['#version 320 es']
        assert 'precision highp float;' in sent[0]

    def test_a_program_links_from_translated_shaders(self, es_context):
        vertex = shaders.compileShader(
            '#version 330 core\nlayout(location = 0) in vec2 p;\n'
            'void main() { gl_Position = vec4(p, 0.0, 1.0); }\n',
            GL.GL_VERTEX_SHADER,
        )
        fragment = shaders.compileShader(DESKTOP_FRAGMENT, GL.GL_FRAGMENT_SHADER)
        program = shaders.compileProgram(vertex, fragment, validate=False)
        assert GL.glGetProgramiv(program, GL.GL_LINK_STATUS)
        assert GL.glGetUniformLocation(program, 'tint') >= 0

    def test_the_stage_comes_from_the_shader_type(self, es_context):
        shader = shaders.compileShader(COMPUTE, GL.GL_COMPUTE_SHADER)
        assert GL.glGetShaderiv(shader, GL.GL_COMPILE_STATUS)

    def test_a_shader_the_device_cannot_have_is_refused_in_the_engines_words(self, es_context):
        source = '#version 330 core\nvoid main() { gl_ViewportIndex = 1; }\n'
        with pytest.raises(ShaderDialectError, match='gl_ViewportIndex'):
            shaders.compileShader(source, GL.GL_VERTEX_SHADER)

    def test_bytes_are_translated_as_text(self, es_context):
        shader = shaders.compileShader(DESKTOP_FRAGMENT.encode(), GL.GL_FRAGMENT_SHADER)
        assert GL.glGetShaderiv(shader, GL.GL_COMPILE_STATUS)

    def test_a_list_of_source_strings_is_translated_as_one_shader(self, es_context):
        """A VRML97 ``GLSLShader`` hands over its source as a list of byte strings."""
        parts = [b'#version 330 core\n', b'out vec4 colour;\n',
                 b'void main() { colour = vec4(1.0); }\n']
        shader = shaders.compileShader(parts, GL.GL_FRAGMENT_SHADER)
        assert GL.glGetShaderiv(shader, GL.GL_COMPILE_STATUS)

    def test_a_refused_shader_raises_with_the_driver_log(self, es_context):
        source = '#version 330 core\nout vec4 colour;\nvoid main() { nonsense }\n'
        with pytest.raises(gles_shaders.ShaderCompilationError, match='compile failure'):
            shaders.compileShader(source, GL.GL_FRAGMENT_SHADER)

    def test_a_program_that_does_not_link_raises(self, es_context):
        fragment = shaders.compileShader(DESKTOP_FRAGMENT, GL.GL_FRAGMENT_SHADER)
        with pytest.raises(gles_shaders.ShaderLinkError, match='Link failure'):
            shaders.compileProgram(fragment, validate=False)

    def test_a_program_that_does_not_link_is_deleted_with_its_shaders(self, es_context, monkeypatch):
        made = []
        real = gles_shaders.GLES3.glCreateProgram

        def spy():
            made.append(int(real()))
            return made[-1]

        monkeypatch.setattr(gles_shaders.GLES3, 'glCreateProgram', spy)
        fragment = shaders.compileShader(DESKTOP_FRAGMENT, GL.GL_FRAGMENT_SHADER)
        with pytest.raises(gles_shaders.ShaderLinkError):
            shaders.compileProgram(fragment, validate=False)
        assert len(made) == 1
        assert not gles_shaders.GLES3.glIsProgram(made[0])
        assert not gles_shaders.GLES3.glIsShader(fragment)

    def test_the_program_is_a_with_block_that_has_it_in_use(self, es_context):
        vertex = shaders.compileShader(
            '#version 330 core\nlayout(location = 0) in vec2 p;\n'
            'void main() { gl_Position = vec4(p, 0.0, 1.0); }\n', GL.GL_VERTEX_SHADER)
        fragment = shaders.compileShader(DESKTOP_FRAGMENT, GL.GL_FRAGMENT_SHADER)
        program = shaders.compileProgram(vertex, fragment)
        with program:
            assert int(GL.glGetIntegerv(GL.GL_CURRENT_PROGRAM)) == int(program)
        assert int(GL.glGetIntegerv(GL.GL_CURRENT_PROGRAM)) == 0


class TestOnDesktop:
    def test_the_source_reaches_the_driver_as_written(self, gl_window, monkeypatch):
        gl_window('desktop_context', api='gl')
        seen = []
        real = pyopengl_shaders.compileShader

        def spy(source, kind):
            seen.append(source)
            return real(source, kind)

        monkeypatch.setattr(gl_shaders, '_compile', spy)
        shaders.compileShader(DESKTOP_FRAGMENT, GL.GL_FRAGMENT_SHADER)
        assert seen == [DESKTOP_FRAGMENT]
