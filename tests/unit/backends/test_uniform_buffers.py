"""Uniform buffers on both OpenGL APIs: a shader reads back what the buffer was given.

A probe program declares a std140 block and writes one expression of it to each pixel of a
float target; the pixels are what the driver read from the buffer, so a layout that differs
from the driver's shows up as the wrong number.
"""

import numpy as np
import pytest
from OpenGL import GL

from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import capabilities, immediate, shading, uniforms
from OpenGLContext.render.device import UniformBlockLayout, UniformField, UniformStruct, UniformType

F = UniformType.FLOAT
V3 = UniformType.VEC3
V4 = UniformType.VEC4

VERTEX = """#version 330 core
void main() {
    vec2 corner = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(corner * 2.0 - 1.0, 0.0, 1.0);
}
"""


@pytest.fixture(params=['gl', 'gles'])
def api_context(request, gl_window, es_window):
    capabilities.reset_detected()
    if request.param == 'gl':
        return request.param, gl_window('uniforms', api='gl')
    return request.param, es_window('uniforms')


def probe(registry, name, declaration, expressions, setup, preamble='', link=None):
    """Draw ``expressions`` (GLSL ``vec4`` expressions) of a block, one to a pixel, and read them back.

    ``declaration`` is the block's members, ``preamble`` any struct they use, and ``setup()``
    binds the block's buffer before the draw.  ``link`` links the program, by default through
    the engine's compile and the registry given.
    """
    picks = ''.join('    if (i == %d) r = vec4(%s);\n' % (n, e) for n, e in enumerate(expressions))
    fragment = (
        '#version 330 core\n%slayout(std140) uniform %s {\n%s};\nout vec4 colour;\n'
        'void main() {\n    int i = int(gl_FragCoord.x);\n    vec4 r = vec4(-1.0);\n%s    colour = r;\n}\n'
        % (preamble, name, declaration, picks))
    program = shading.compileProgram(
        shading.compileShader(VERTEX, GL.GL_VERTEX_SHADER),
        shading.compileShader(fragment, GL.GL_FRAGMENT_SHADER), validate=False)
    try:
        if link is None:
            uniforms.bind_blocks(program, registry)
        else:
            link(program)
        width = len(expressions)
        texture = GL.glGenTextures(1)
        GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
        GL.glTexStorage2D(GL.GL_TEXTURE_2D, 1, GL.GL_RGBA32F, width, 1)
        framebuffer = GL.glGenFramebuffers(1)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, framebuffer)
        GL.glFramebufferTexture2D(
            GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0, GL.GL_TEXTURE_2D, texture, 0)
        assert GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER) == GL.GL_FRAMEBUFFER_COMPLETE
        GL.glViewport(0, 0, width, 1)
        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glDisable(GL.GL_CULL_FACE)
        vao = GL.glGenVertexArrays(1)
        GL.glBindVertexArray(vao)
        setup()
        GL.glUseProgram(program)
        GL.glDrawArrays(GL.GL_TRIANGLES, 0, 3)
        GL.glUseProgram(0)
        pixels = immediate.read_texture_rgba(texture, width, 1)
        GL.glBindVertexArray(0)
        GL.glDeleteVertexArrays(1, [vao])
        GL.glDeleteFramebuffers(1, [framebuffer])
        GL.glDeleteTextures([texture])
    finally:
        GL.glDeleteProgram(program)
    assert GL.glGetError() == GL.GL_NO_ERROR
    return pixels[0]


def make_registry(name, binding, fields):
    registry = uniforms.BlockRegistry()
    return registry, registry.define(name, binding, fields)


LIGHT = UniformStruct((UniformField('position', V3), UniformField('range', F), UniformField('colour', V4)))
LIGHT_GLSL = 'struct Light { vec3 position; float range; vec4 colour; };\n'


class TestBuffer:
    def test_a_float_after_a_vec3_and_a_matrix_are_read_where_std140_puts_them(self, api_context):
        registry, block = make_registry('Probe', 5, [
            UniformField('a', V3), UniformField('b', F), UniformField('m', UniformType.MAT3)])
        values = block.new_values()
        values.set('a', (1, 2, 3))
        values.set('b', 4)
        values.set('m', np.arange(9, dtype=np.float32) + 10)
        buffer = uniforms.make_buffer(block.layout)
        try:
            buffer.update(values)
            pixels = probe(registry, 'Probe', '    vec3 a;\n    float b;\n    mat3 m;\n', [
                'a, b', 'm[0], 0.0', 'm[1], 0.0', 'm[2], 0.0'], lambda: buffer.bind(block.binding))
        finally:
            buffer.delete()
        assert pixels.tolist() == [[1, 2, 3, 4], [10, 11, 12, 0], [13, 14, 15, 0], [16, 17, 18, 0]]

    def test_arrays_and_structs_are_read_where_std140_puts_them(self, api_context):
        registry, block = make_registry('Lit', 6, [
            UniformField('weights', F, count=3), UniformField('lights', LIGHT, count=2),
            UniformField('tail', F)])
        values = block.new_values()
        values.set('weights', [1, 2, 3])
        values.set('lights[0].position', (1, 2, 3))
        values.set('lights[0].range', 4)
        values.set('lights[1].colour', (5, 6, 7, 8))
        values.set('tail', 9)
        buffer = uniforms.make_buffer(block.layout)
        try:
            buffer.update(values)
            pixels = probe(
                registry, 'Lit', '    float weights[3];\n    Light lights[2];\n    float tail;\n',
                ['weights[0], weights[1], weights[2], tail', 'lights[0].position, lights[0].range',
                 'lights[1].colour'], lambda: buffer.bind(block.binding), preamble=LIGHT_GLSL)
        finally:
            buffer.delete()
        assert pixels.tolist() == [[1, 2, 3, 9], [1, 2, 3, 4], [5, 6, 7, 8]]

    def test_an_update_of_the_same_values_writes_nothing_and_a_change_writes(self, api_context):
        _registry, block = make_registry('Probe', 5, [UniformField('a', V3)])
        values = block.new_values()
        values.set('a', (1, 2, 3))
        buffer = uniforms.make_buffer(block.layout)
        try:
            assert buffer.update(values) is True
            assert buffer.update(values) is False
            values.set('a', (1, 2, 4))
            assert buffer.update(values) is True
        finally:
            buffer.delete()

    def test_a_ring_gives_each_push_its_own_record_and_wraps(self, api_context):
        registry, block = make_registry('Ring', 7, [UniformField('v', V4)])
        values = block.new_values()
        buffer = uniforms.make_buffer(block.layout, records=3)
        seen = []
        try:
            for n in range(5):
                values.set('v', (n, n + 0.5, 0, 1))
                index = buffer.push(values, block.binding)
                seen.append(index)
                pixels = probe(registry, 'Ring', '    vec4 v;\n', ['v'], lambda: None)
                assert pixels.tolist() == [[n, n + 0.5, 0, 1]]
        finally:
            buffer.delete()
        assert seen == [0, 1, 2, 0, 1]

    def test_the_same_content_pushed_again_is_bound_from_its_record(self, api_context):
        registry, block = make_registry('Ring', 7, [UniformField('v', V4)])
        values = block.new_values()
        buffer = uniforms.make_buffer(block.layout, records=4)
        try:
            indexes = []
            for n in (1, 2, 1, 2, 3):
                values.set('v', (n, 0, 0, 0))
                indexes.append(buffer.push(values, block.binding))
            pixels = probe(registry, 'Ring', '    vec4 v;\n', ['v'], lambda: None)
            writes = buffer.writes
        finally:
            buffer.delete()
        assert indexes == [0, 1, 0, 1, 2]
        assert writes == 3
        assert pixels.tolist() == [[3, 0, 0, 0]]

    def test_a_record_bound_by_index_is_the_one_read(self, api_context):
        registry, block = make_registry('Ring', 7, [UniformField('v', V4)])
        values = block.new_values()
        buffer = uniforms.make_buffer(block.layout, records=2)
        try:
            for n in range(2):
                values.set('v', (n + 1, 0, 0, 0))
                buffer.push(values, block.binding)
            buffer.bind(block.binding, 0)
            pixels = probe(registry, 'Ring', '    vec4 v;\n', ['v'], lambda: None)
        finally:
            buffer.delete()
        assert pixels.tolist() == [[1, 0, 0, 0]]


class TestBlockState:
    def test_a_commit_makes_the_values_the_ones_the_program_reads(self, api_context):
        registry, block = make_registry('State', 17, [UniformField('v', V4)])
        state = uniforms.BlockState(block)
        try:
            state.set('v', (1, 2, 3, 4))
            state.commit()
            first = probe(registry, 'State', '    vec4 v;\n', ['v'], lambda: None)
            state.set('v', (5, 6, 7, 8))
            state.commit()
            second = probe(registry, 'State', '    vec4 v;\n', ['v'], lambda: None)
        finally:
            state.release()
        assert first.tolist() == [[1, 2, 3, 4]]
        assert second.tolist() == [[5, 6, 7, 8]]

    def test_a_ring_state_takes_a_new_record_at_each_commit(self, api_context):
        registry, block = make_registry('State', 17, [UniformField('v', V4)])
        state = uniforms.BlockState(block, records=4)
        try:
            seen = []
            for n in range(6):
                state.set('v', (n, 0, 0, 0))
                state.commit()
                seen.append(probe(registry, 'State', '    vec4 v;\n', ['v'], lambda: None)[0][0])
        finally:
            state.release()
        assert seen == [0, 1, 2, 3, 4, 5]

    def test_a_released_state_makes_its_buffer_again_at_the_next_commit(self, api_context):
        _registry, block = make_registry('State', 17, [UniformField('v', V4)])
        state = uniforms.BlockState(block)
        state.commit()
        state.release()
        assert state.buffer is None
        state.commit()
        assert state.buffer is not None
        state.release()


class TestCommit:
    def test_before_runs_ahead_of_a_write_and_not_ahead_of_a_skipped_one(self, api_context):
        _registry, block = make_registry('State', 17, [UniformField('v', V4)])
        state = uniforms.BlockState(block)
        calls = []
        try:
            state.set('v', (1, 2, 3, 4))
            assert state.commit(before=lambda: calls.append('first')) is True
            assert state.commit(before=lambda: calls.append('again')) is False
            state.set('v', (5, 6, 7, 8))
            assert state.commit(before=lambda: calls.append('changed')) is True
        finally:
            state.release()
        assert calls == ['first', 'changed']

    def test_a_ring_writes_a_new_content_and_binds_one_it_holds(self, api_context):
        _registry, block = make_registry('State', 10, [UniformField('v', V4)])
        state = uniforms.BlockState(block, records=4)
        calls = []
        try:
            state.set('v', (1, 0, 0, 0))
            assert state.commit(before=lambda: calls.append(1)) is True
            state.set('v', (2, 0, 0, 0))
            assert state.commit(before=lambda: calls.append(2)) is True
            state.set('v', (1, 0, 0, 0))
            assert state.commit(before=lambda: calls.append(3)) is False
            assert state.commit(before=lambda: calls.append(4)) is False
        finally:
            state.release()
        assert calls == [1, 2, 3]

    def test_a_shared_block_is_bound_once(self, api_context):
        registry, block = make_registry('Shared', 3, [UniformField('v', V4)])
        state = uniforms.BlockState(block)
        try:
            state.set('v', (1, 2, 3, 4))
            state.commit()
            state.set('v', (5, 6, 7, 8))
            state.commit()
            pixels = probe(registry, 'Shared', '    vec4 v;\n', ['v'], lambda: None)
        finally:
            state.release()
        assert pixels.tolist() == [[5, 6, 7, 8]]


class TestLinking:
    def test_the_engine_link_points_a_registered_block_at_its_binding(self, api_context, monkeypatch):
        from OpenGLContext.render import blocks
        registry, block = make_registry('Engine', 9, [UniformField('v', V4)])
        monkeypatch.setattr(blocks, 'REGISTRY', registry)
        values = block.new_values()
        values.set('v', (1, 2, 3, 4))
        buffer = uniforms.make_buffer(block.layout)
        try:
            buffer.update(values)
            pixels = probe(registry, 'Engine', '    vec4 v;\n', ['v'], lambda: buffer.bind(block.binding),
                           link=lambda program: None)
        finally:
            buffer.delete()
        assert pixels.tolist() == [[1, 2, 3, 4]]

    def test_a_block_whose_declaration_is_not_its_layout_fails_at_the_link(self, api_context):
        registry, _block = make_registry('Wrong', 8, [UniformField('v', V4), UniformField('w', F)])
        with pytest.raises(RuntimeError, match='Wrong is 16 bytes in the driver and 32 in its layout'):
            probe(registry, 'Wrong', '    vec4 v;\n', ['v'], lambda: None)

    def test_a_block_the_registry_lacks_is_left_alone(self, api_context):
        registry = uniforms.BlockRegistry()
        pixels = probe(registry, 'Unknown', '    vec4 v;\n', ['v'], lambda: None)
        assert pixels.shape == (1, 4)


def read_int(program, location):
    answer = np.zeros(1, np.int32)
    GL.glGetUniformiv(program, location, answer)
    return int(answer[0])


def read_floats(program, name, count):
    answer = np.zeros(count, np.float32)
    GL.glGetUniformfv(program, GL.glGetUniformLocation(program, name), answer)
    return answer.tolist()


class TestSamplersAndForeignUniforms:
    PROGRAM = (
        '#version 330 core\nuniform sampler2D first;\nuniform sampler2D second;\n'
        'uniform float strength;\nuniform vec3 tint;\nuniform mat3 spin;\nuniform int count[2];\n'
        'out vec4 colour;\nvoid main() {\n'
        '    colour = vec4(strength) + vec4(tint, 0.0) + vec4(spin[1], 0.0)\n'
        '        + vec4(float(count[0] + count[1])) + texture(first, vec2(0.5)) + texture(second, vec2(0.5));\n}\n')

    def make(self):
        return shading.compileProgram(
            shading.compileShader(VERTEX, GL.GL_VERTEX_SHADER),
            shading.compileShader(self.PROGRAM, GL.GL_FRAGMENT_SHADER), validate=False)

    def test_sampler_units_are_set_on_the_program_and_it_is_not_left_in_use(self, api_context):
        program = self.make()
        try:
            GL.glUseProgram(0)
            uniforms.set_sampler_units(program, {'first': 3, 'second': 5, 'absent': 1})
            assert int(GL.glGetIntegerv(GL.GL_CURRENT_PROGRAM)) == 0
            first = GL.glGetUniformLocation(program, 'first')
            second = GL.glGetUniformLocation(program, 'second')
            assert read_int(program, first) == 3
            assert read_int(program, second) == 5
        finally:
            GL.glDeleteProgram(program)

    def test_foreign_uniforms_are_set_by_name_and_type(self, api_context):
        program = self.make()
        try:
            GL.glUseProgram(program)
            uniforms.set_foreign(program, 'strength', 'float', 0.25)
            uniforms.set_foreign(program, 'tint', 'vec3', (1, 2, 3))
            uniforms.set_foreign(program, 'spin', 'mat3', np.arange(9))
            uniforms.set_foreign(program, 'count', 'int', [4, 5])
            uniforms.set_foreign(program, 'absent', 'float', 1.0)
            assert read_floats(program, 'strength', 1) == [0.25]
            assert read_floats(program, 'tint', 3) == [1, 2, 3]
            assert read_floats(program, 'spin', 9) == list(range(9))
            assert read_int(program, GL.glGetUniformLocation(program, 'count[1]')) == 5
        finally:
            GL.glUseProgram(0)
            GL.glDeleteProgram(program)


class TestLooseSetters:
    PROGRAM = (
        '#version 330 core\nuniform mat2x3 wide;\nuniform mat3 spin;\nuniform uvec2 pair;\n'
        'uniform ivec3 triple;\nout vec4 colour;\nvoid main() {\n'
        '    colour = vec4(wide[1], 0.0) + vec4(spin[2], 0.0) + vec4(vec2(pair), 0.0, 0.0)\n'
        '        + vec4(vec3(triple), 0.0);\n}\n')

    def made(self):
        program = shading.compileProgram(
            shading.compileShader(VERTEX, GL.GL_VERTEX_SHADER),
            shading.compileShader(self.PROGRAM, GL.GL_FRAGMENT_SHADER), validate=False)
        GL.glUseProgram(program)
        return program

    def test_a_matrix_is_set_by_columns_or_by_rows(self, api_context):
        program = self.made()
        try:
            spin = uniforms.foreign_setter('mat3')
            location = GL.glGetUniformLocation(program, 'spin')
            spin(location, np.arange(9))
            assert read_floats(program, 'spin', 9) == list(range(9))
            spin(location, np.arange(9), transpose=True)
            assert read_floats(program, 'spin', 9) == [0, 3, 6, 1, 4, 7, 2, 5, 8]
        finally:
            GL.glUseProgram(0)
            GL.glDeleteProgram(program)

    def test_a_matrix_that_is_not_square_and_unsigned_and_signed_vectors_are_set(self, api_context):
        program = self.made()
        try:
            uniforms.foreign_setter('mat2x3')(GL.glGetUniformLocation(program, 'wide'), np.arange(6))
            uniforms.foreign_setter('uvec2')(GL.glGetUniformLocation(program, 'pair'), (7, 8))
            uniforms.foreign_setter('ivec3')(GL.glGetUniformLocation(program, 'triple'), (-1, 2, -3))
            assert read_floats(program, 'wide', 6) == list(range(6))
            pair = np.zeros(2, np.uint32)
            GL.glGetUniformuiv(program, GL.glGetUniformLocation(program, 'pair'), pair)
            assert pair.tolist() == [7, 8]
            triple = np.zeros(3, np.int32)
            GL.glGetUniformiv(program, GL.glGetUniformLocation(program, 'triple'), triple)
            assert triple.tolist() == [-1, 2, -3]
        finally:
            GL.glUseProgram(0)
            GL.glDeleteProgram(program)
