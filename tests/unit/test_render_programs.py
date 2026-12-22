"""Programs made through the backends, on desktop GL and on OpenGL ES.

Each case runs on both APIs against a real offscreen context: a program is made from stage
sources, introspected, used and deleted through the interface alone.  The queries that check
what the driver holds go through ``backend.resource_kit.api``, the binding the backend was given.
"""
import numpy as np
import pytest

from OpenGLContext import renderoptions
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import blocks, programs
from OpenGLContext.render.device import BufferUsage, ProgramDescription, ShaderStage, ShaderStageSource
from OpenGLContext.render.programs import MemoryBarrier, ProgramError
from OpenGLContext.render.shading import ShaderDialectError
from OpenGLContext.testing.glcontext import api_unavailable, hidden_window

VERTEX = """#version 330 core
layout(location = 0) in vec2 aTexCoord;
in vec3 aOther;
uniform mat4 modelViewMatrix;
uniform float weights[3];
void main() { gl_Position = modelViewMatrix * vec4(aTexCoord + aOther.xy + vec2(weights[2]), 0.0, 1.0); }
"""

FRAGMENT = """#version 330 core
out vec4 colour;
uniform vec4 tint;
uniform sampler2D picture;
void main() { colour = tint * texture(picture, vec2(0.5)); }
"""

COMPUTE = """#version 430 core
layout(local_size_x = 1) in;
layout(std430, binding = 0) buffer Out { uint data[]; };
void main() { data[gl_GlobalInvocationID.x] = 7u; }
"""


@pytest.fixture(params=['gl', 'gles'])
def backend(request):
    reason = api_unavailable(request.param)
    if reason:
        pytest.skip(reason)
    with hidden_window('programs', size=(32, 32), api=request.param):
        yield render_backend.current_gl()


@pytest.fixture
def api(backend):
    """The binding module the backend draws through."""
    return backend.resource_kit.api


def description(vertex=VERTEX, fragment=FRAGMENT):
    return ProgramDescription((
        ShaderStageSource(ShaderStage.VERTEX, vertex),
        ShaderStageSource(ShaderStage.FRAGMENT, fragment),
    ))


class TestCreating:
    def test_a_program_of_two_stages_links(self, backend, api):
        program = backend.create_program(description())
        assert api.glGetProgramiv(program.id, api.GL_LINK_STATUS)
        assert int(program) == program.id
        assert program.stages == (ShaderStage.VERTEX, ShaderStage.FRAGMENT)

    def test_the_module_function_makes_it_on_the_current_backend(self, backend):
        program = programs.create_program(description())
        assert program.id and backend.api in ('gl', 'gles')

    def test_attributes_are_bound_to_the_locations_asked_for(self, backend):
        program = backend.create_program(description(), attributes={'aOther': 5})
        assert program.attribute_location('aOther') == 5
        assert program.attribute_location('aTexCoord') == 0

    def test_a_compute_program_has_the_compute_stage_alone(self, backend, api):
        program = backend.create_program(ProgramDescription((ShaderStageSource(ShaderStage.COMPUTE, COMPUTE),)))
        assert program.stages == (ShaderStage.COMPUTE,)

    def test_a_block_the_engine_names_is_pointed_at_its_binding_point(self, backend, api):
        source = """#version 330 core
layout(std140) uniform FogBlock { int fogMode; float fogDensity; vec3 fogColor; };
out vec4 colour;
void main() { colour = vec4(fogColor * fogDensity, float(fogMode)); }
"""
        program = backend.create_program(description(fragment=source))
        index = api.glGetUniformBlockIndex(program.id, 'FogBlock')
        answer = np.zeros(1, np.int32)
        api.glGetActiveUniformBlockiv(program.id, index, api.GL_UNIFORM_BLOCK_BINDING, answer)
        assert int(answer[0]) == blocks.FOG.binding

    def test_a_block_whose_size_differs_from_its_layout_is_refused(self, backend):
        source = """#version 330 core
layout(std140) uniform FogBlock { int fogMode; float fogDensity; };
out vec4 colour;
void main() { colour = vec4(fogDensity, float(fogMode), 0.0, 1.0); }
"""
        with pytest.raises(RuntimeError, match='FogBlock'):
            backend.create_program(description(fragment=source))

    def test_a_source_the_device_cannot_have_is_refused_in_the_engines_words(self, backend):
        if backend.api == 'gl':
            pytest.skip('a desktop context takes the text as written')
        source = '#version 330 core\nout vec4 c;\nvoid main() { gl_ViewportIndex = 1; c = vec4(0.0); }\n'
        with pytest.raises(ProgramError, match='gl_ViewportIndex') as caught:
            backend.create_program(description(fragment=source))
        assert caught.value.stage == 'fragment'
        assert isinstance(caught.value.__cause__, ShaderDialectError)


class TestErrors:
    def test_a_compile_error_names_the_stage_and_keeps_the_source_lines(self, backend):
        source = '#version 330 core\nout vec4 colour;\nvoid main() {\n    colour = vec4(missing);\n}\n'
        with pytest.raises(ProgramError) as caught:
            backend.create_program(description(fragment=source))
        error = caught.value
        assert error.stage == 'fragment'
        assert 'missing' in error.log
        assert any('colour = vec4(missing);' in text for _number, text in error.lines)
        assert 'colour = vec4(missing);' in str(error)
        assert isinstance(error, RuntimeError)

    def test_the_numbers_of_the_lines_the_log_names_are_the_sources(self, backend):
        source = '#version 330 core\nout vec4 colour;\nvoid main() {\n    colour = vec4(missing);\n}\n'
        with pytest.raises(ProgramError) as caught:
            backend.create_program(description(fragment=source))
        numbers = dict(caught.value.lines)
        assert 'missing' in numbers[4]

    def test_a_link_error_is_a_link_error(self, backend, api):
        # A function declared and never defined compiles, and every driver refuses it at the link
        fragment = '#version 330 core\nfloat missing();\nout vec4 colour;\nvoid main() { colour = vec4(missing()); }\n'
        with pytest.raises(ProgramError) as caught:
            backend.create_program(description(fragment=fragment))
        assert caught.value.stage == 'link'
        assert caught.value.log

    def test_a_stage_the_driver_refuses_leaves_no_error_behind(self, backend, api, monkeypatch):
        # Compiled, not linked from a program binary an earlier test kept.
        monkeypatch.setenv('OPENGLCONTEXT_PROGRAM_CACHE', '0')
        renderoptions.reset_env_cache()
        pending = [0x0500, 0x0500, 0]
        real = (api.glCreateShader, api.glGetError)
        api.glCreateShader = lambda kind: 0
        api.glGetError = lambda: pending.pop(0)
        try:
            with pytest.raises(ProgramError, match='no vertex stage'):
                backend.create_program(description())
        finally:
            api.glCreateShader, api.glGetError = real
        assert pending == []

    def test_a_failed_program_leaves_no_program_behind(self, backend, api):
        source = '#version 330 core\nvoid main() { nothing(); }\n'
        made = []
        real = api.glCreateProgram

        def spy():
            made.append(int(real()))
            return made[-1]

        api_name = backend.resource_kit.api
        api_name.glCreateProgram = spy
        try:
            with pytest.raises(ProgramError):
                backend.create_program(description(fragment=source))
        finally:
            api_name.glCreateProgram = real
        assert all(not api.glIsProgram(name) for name in made)


class TestIntrospection:
    def test_uniforms_are_listed_with_their_types_sizes_and_locations(self, backend):
        program = backend.create_program(description())
        found = program.uniforms()
        assert found['tint'].kind == 'vec4' and found['tint'].size == 1
        assert found['modelViewMatrix'].kind == 'mat4'
        assert found['picture'].kind == 'sampler2D'
        assert found['weights'].kind == 'float' and found['weights'].size == 3
        assert found['tint'].location == program.uniform_location('tint')

    def test_an_array_is_listed_under_its_name_without_the_index(self, backend):
        found = backend.create_program(description()).uniforms()
        assert 'weights' in found and 'weights[0]' not in found
        assert found['weights'].array and not found['tint'].array

    def test_an_array_of_one_element_is_still_an_array(self, backend):
        fragment = '#version 330 core\nout vec4 colour;\nuniform vec4 tints[1];\nvoid main() { colour = tints[0]; }\n'
        found = backend.create_program(description(fragment=fragment)).uniforms()
        assert found['tints'].array and found['tints'].size == 1

    def test_attributes_are_listed_with_their_types_and_locations(self, backend):
        program = backend.create_program(description(), attributes={'aOther': 4})
        found = program.attributes()
        assert found['aTexCoord'].kind == 'vec2' and found['aTexCoord'].location == 0
        assert found['aOther'].kind == 'vec3' and found['aOther'].location == 4

    def test_a_uniform_the_program_lacks_has_location_minus_one(self, backend):
        program = backend.create_program(description())
        assert program.uniform_location('nothing') == -1
        assert program.attribute_location('nothing') == -1

    def test_the_location_of_a_uniform_is_asked_of_the_driver_once(self, backend, api):
        program = backend.create_program(description())
        real = api.glGetUniformLocation
        calls = []

        def spy(name, uniform):
            calls.append(uniform)
            return real(name, uniform)

        api.glGetUniformLocation = spy
        try:
            first = program.uniform_location('tint')
            second = program.uniform_location('tint')
        finally:
            api.glGetUniformLocation = real
        assert first == second and len(calls) == 1


class TestNamesAndOffsets:
    BLOCK_FRAGMENT = (
        '#version 330 core\nout vec4 colour;\n'
        'layout(std140) uniform Pair { vec4 first; float second; float third[2]; };\n'
        'void main() { colour = first + vec4(second + third[1]); }\n')

    def test_the_active_attribute_names_are_the_ones_the_program_reads(self, backend):
        program = backend.create_program(description(), attributes={'aOther': 4})
        assert sorted(programs.attribute_names(program.id)) == ['aOther', 'aTexCoord']

    def test_block_member_offsets_follow_std140_and_a_missing_name_is_left_out(self, backend):
        program = backend.create_program(description(fragment=self.BLOCK_FRAGMENT))
        found = programs.uniform_offsets(program.id, ['first', 'second', 'third[0]', 'missing'])
        assert found == {'first': 0, 'second': 16, 'third[0]': 32}

    def test_a_program_with_none_of_the_names_answers_nothing(self, backend):
        program = backend.create_program(description())
        assert programs.uniform_offsets(program.id, ['nothing']) == {}


class TestValidating:
    def test_a_program_valid_against_the_state_validates(self, backend, api):
        program = backend.create_program(description())
        program.validate()
        assert api.glGetProgramiv(program.id, api.GL_VALIDATE_STATUS)

    @pytest.fixture
    def refusing(self, api, monkeypatch):
        """A driver that answers every validation with a refusal; which states one refuses is its own choice."""
        real = api.glGetProgramiv

        def answer(program, name, *args):
            return 0 if name == api.GL_VALIDATE_STATUS else real(program, name, *args)

        monkeypatch.setattr(api, 'glGetProgramiv', answer)

    def test_a_program_the_driver_refuses_fails_validation(self, backend, refusing):
        program = backend.create_program(description())
        program.use()
        with pytest.raises(ProgramError) as caught:
            program.validate()
        assert caught.value.stage == 'validate'

    def test_validate_at_creation_raises_the_same_error(self, backend, refusing):
        with pytest.raises(ProgramError, match='validate'):
            backend.create_program(description(), validate=True)


class TestUsing:
    def test_use_makes_it_the_current_program(self, backend, api):
        program = backend.create_program(description())
        program.use()
        assert int(api.glGetIntegerv(api.GL_CURRENT_PROGRAM)) == program.id
        assert backend.current_program() == program.id

    def test_use_program_takes_a_name(self, backend):
        program = backend.create_program(description())
        backend.use_program(program.id)
        assert backend.current_program() == program.id
        backend.use_program(0)
        assert backend.current_program() == 0

    def test_delete_removes_the_program(self, backend, api):
        program = backend.create_program(description())
        name = program.id
        program.delete()
        backend.use_program(0)
        assert not api.glIsProgram(name)
        assert program.id == 0

    def test_a_name_is_deleted_by_the_backend(self, backend, api):
        program = backend.create_program(description())
        backend.delete_program(program.id)
        assert not api.glIsProgram(program.id)

    def test_the_location_of_a_name_is_asked_through_the_backend(self, backend):
        program = backend.create_program(description())
        assert backend.uniform_location(program.id, 'tint') == program.uniform_location('tint')
        assert backend.attribute_location(program.id, 'aTexCoord') == 0


class TestCompute:
    def run(self, backend):
        program = backend.create_program(ProgramDescription((ShaderStageSource(ShaderStage.COMPUTE, COMPUTE),)))
        buffer = backend.create_buffer(BufferUsage.STORAGE, data=np.zeros(4, dtype=np.uint32))
        buffer.bind_base(0)
        program.use()
        backend.dispatch_compute(4, 1, 1)
        backend.memory_barrier(MemoryBarrier.STORAGE_BUFFER)
        backend.use_program(0)
        return np.frombuffer(buffer.read(), dtype=np.uint32)

    def test_a_dispatch_runs_one_group_per_item_and_its_writes_are_read_after_the_barrier(self, backend):
        assert self.run(backend).tolist() == [7, 7, 7, 7]

    def test_the_groups_in_y_and_z_default_to_one(self, backend):
        program = backend.create_program(ProgramDescription((ShaderStageSource(ShaderStage.COMPUTE, COMPUTE),)))
        buffer = backend.create_buffer(BufferUsage.STORAGE, data=np.zeros(4, dtype=np.uint32))
        buffer.bind_base(0)
        program.use()
        backend.dispatch_compute(4)
        backend.memory_barrier(MemoryBarrier.STORAGE_BUFFER)
        backend.use_program(0)
        assert np.frombuffer(buffer.read(), dtype=np.uint32).tolist() == [7, 7, 7, 7]

    def test_barriers_combine(self, backend):
        backend.memory_barrier(MemoryBarrier.VERTEX_ATTRIBUTES | MemoryBarrier.COMMAND | MemoryBarrier.BUFFER_UPDATE)
        assert backend.api in ('gl', 'gles')
