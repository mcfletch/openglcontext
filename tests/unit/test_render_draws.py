"""Draws made through the backends, on desktop GL and on OpenGL ES.

Each case runs on both APIs against a real offscreen context: vertices are drawn into a 16 by 16
target through the interface alone and the picture is read back. The target is four quadrants, and
a triangle in each is a quadrant covered. The queries that check what the driver holds go through
``backend.resource_kit.api``, the binding the backend was given.
"""
import numpy as np
import pytest

from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import draws, programs
from OpenGLContext.render.device import (
    BufferHint, BufferUsage, DeviceUnavailable, IndexFormat, PrimitiveTopology, VertexAttribute,
    VertexFormat, VertexLayout, VertexStep,
)
from OpenGLContext.testing.glcontext import api_unavailable, hidden_window

SIZE = 16

VERTEX = """#version 330 core
layout(location = 0) in vec2 aPosition;
layout(location = 1) in float aShift;
void main() { gl_Position = vec4(aPosition + vec2(float(gl_InstanceID) + aShift, 0.0), 0.0, 1.0); }
"""

FRAGMENT = """#version 330 core
out vec4 colour;
void main() { colour = vec4(1.0, 0.0, 0.0, 1.0); }
"""

#: The centre of each quadrant of the target, in clip space.
CENTRES = {'lower left': (-0.5, -0.5), 'lower right': (0.5, -0.5),
           'upper left': (-0.5, 0.5), 'upper right': (0.5, 0.5)}


@pytest.fixture(params=['gl', 'gles'])
def backend(request):
    reason = api_unavailable(request.param)
    if reason:
        pytest.skip(reason)
    with hidden_window('draws', size=(SIZE, SIZE), api=request.param):
        yield render_backend.current_gl()


@pytest.fixture
def api(backend):
    return backend.resource_kit.api


@pytest.fixture
def target(backend, api):
    """A cleared target with the program every case draws with in use"""
    program = programs.build_program(vertex=VERTEX, fragment=FRAGMENT)
    api.glViewport(0, 0, SIZE, SIZE)
    api.glClearColor(0.0, 0.0, 0.0, 1.0)
    api.glClear(api.GL_COLOR_BUFFER_BIT)
    programs.use_program(program.id)
    api.glDisable(api.GL_CULL_FACE)
    # A divisor-less constant for the per-instance shift a case does not set.
    api.glVertexAttrib1f(1, 0.0)
    yield backend
    programs.use_program(0)


def corner(name, size=0.4):
    """The three vertices of a right triangle that covers most of the quadrant ``name``"""
    x, y = CENTRES[name]
    return [(x - size, y - size), (x + size, y - size), (x - size, y + size)]


def floats(rows):
    return np.asarray(rows, dtype=np.float32)


def covered(backend):
    """The names of the quadrants that have a red pixel near their centre"""
    picture = backend.read_pixels_rgb(0, 0, SIZE, SIZE)
    found = set()
    for name, (x, y) in CENTRES.items():
        column, row = int((x - 0.1 + 1.0) * SIZE / 2), int((y - 0.1 + 1.0) * SIZE / 2)
        if picture[row, column, 0] > 200:
            found.add(name)
    return found


def vertex_array(backend, rows, indices=None, index_type=np.uint32):
    """A vertex buffer of ``rows`` with a vertex array reading it at location 0, and the index buffer"""
    vertices = backend.create_buffer(BufferUsage.VERTEX, data=floats(rows))
    vao = backend.create_vertex_array()
    vao.attribute(0, vertices, VertexFormat.FLOAT32X2)
    index_buffer = None
    if indices is not None:
        index_buffer = backend.create_buffer(BufferUsage.INDEX, data=np.asarray(indices, dtype=index_type))
        vao.set_index_buffer(index_buffer)
    vao.bind()
    return vao, vertices, index_buffer


TWO = corner('lower left') + corner('upper right')
ALL = sum((corner(name) for name in CENTRES), [])


class TestArrays:
    def test_the_vertices_drawn_are_the_ones_counted(self, target):
        vertex_array(target, TWO)
        draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3)
        assert covered(target) == {'lower left'}

    def test_a_first_vertex_skips_the_ones_before_it(self, target):
        vertex_array(target, TWO)
        draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3, first=3)
        assert covered(target) == {'upper right'}

    def test_every_vertex_of_the_buffer_makes_every_triangle(self, target):
        vertex_array(target, ALL)
        draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 12)
        assert covered(target) == set(CENTRES)

    def test_a_triangle_fan_shares_its_first_vertex(self, target):
        vertex_array(target, [(-1, -1), (1, -1), (1, 1), (-1, 1)])
        draws.draw_arrays(PrimitiveTopology.TRIANGLE_FAN, 4)
        assert covered(target) == set(CENTRES)

    def test_a_triangle_strip_shares_two_vertices(self, target):
        vertex_array(target, [(-1, -1), (1, -1), (-1, 1), (1, 1)])
        draws.draw_arrays(PrimitiveTopology.TRIANGLE_STRIP, 4)
        assert covered(target) == set(CENTRES)

    def test_a_topology_the_api_does_not_name_is_refused(self, target):
        vertex_array(target, TWO)
        modes = target.draw_kit.modes
        held = modes.pop(PrimitiveTopology.TRIANGLE_FAN)
        try:
            with pytest.raises(DeviceUnavailable, match='triangle-fan'):
                draws.draw_arrays(PrimitiveTopology.TRIANGLE_FAN, 3)
        finally:
            modes[PrimitiveTopology.TRIANGLE_FAN] = held


class TestInstances:
    def test_each_instance_reads_its_own_instance_index(self, target):
        """The shader moves instance ``n`` by ``n`` in clip space, which is half the target"""
        vertex_array(target, corner('lower left'))
        draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3, instances=2)
        assert covered(target) == {'lower left', 'lower right'}

    def test_indexed_instances_draw_the_same_way(self, target):
        vertex_array(target, corner('lower left'), [0, 1, 2])
        draws.draw_elements(PrimitiveTopology.TRIANGLE_LIST, 3, instances=2)
        assert covered(target) == {'lower left', 'lower right'}

    def test_a_first_instance_starts_a_per_instance_input_further_in(self, target):
        if target.api != 'gl':
            pytest.skip('a first instance is desktop GL 4.2')
        vertex_array(target, corner('lower left'))
        shifts = target.create_buffer(BufferUsage.VERTEX, data=np.array([0.0, 1.0], dtype=np.float32))
        vao = target.create_vertex_array()
        vao.attribute(0, target.create_buffer(BufferUsage.VERTEX, data=floats(corner('lower left'))),
                      VertexFormat.FLOAT32X2)
        vao.attribute(1, shifts, VertexFormat.FLOAT32, divisor=1)
        vao.bind()
        draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3, first_instance=1)
        assert covered(target) == {'lower right'}

    def test_a_first_instance_is_refused_where_the_api_has_no_such_draw(self, target):
        if target.api == 'gl':
            pytest.skip('desktop GL 4.2 has it')
        vertex_array(target, TWO)
        with pytest.raises(DeviceUnavailable, match='first instance'):
            draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3, first_instance=1)


class TestElements:
    def test_indices_choose_the_vertices(self, target):
        vertex_array(target, TWO, [3, 4, 5])
        draws.draw_elements(PrimitiveTopology.TRIANGLE_LIST, 3)
        assert covered(target) == {'upper right'}

    def test_a_first_index_skips_the_indices_before_it(self, target):
        vertex_array(target, TWO, [0, 1, 2, 3, 4, 5])
        draws.draw_elements(PrimitiveTopology.TRIANGLE_LIST, 3, first_index=3)
        assert covered(target) == {'upper right'}

    def test_sixteen_bit_indices_are_read_as_sixteen_bits(self, target):
        vertex_array(target, TWO, [0, 1, 2, 3, 4, 5], index_type=np.uint16)
        draws.draw_elements(PrimitiveTopology.TRIANGLE_LIST, 3, IndexFormat.UINT16, first_index=3)
        assert covered(target) == {'upper right'}

    def test_a_base_vertex_is_added_to_every_index(self, target):
        vertex_array(target, TWO, [0, 1, 2])
        draws.draw_elements(PrimitiveTopology.TRIANGLE_LIST, 3, base_vertex=3)
        assert covered(target) == {'upper right'}

    def test_a_base_vertex_with_instances(self, target):
        vertex_array(target, TWO, [0, 1, 2])
        draws.draw_elements(PrimitiveTopology.TRIANGLE_LIST, 3, instances=2, base_vertex=3)
        assert covered(target) == {'upper right'}     # the second instance is off the target

    def test_a_base_vertex_is_refused_where_the_api_lacks_it(self, target, monkeypatch):
        vertex_array(target, TWO, [0, 1, 2])
        monkeypatch.setitem(render_backend.memo(target.draw_kit), 'glDrawElementsBaseVertex', False)
        with pytest.raises(DeviceUnavailable, match='base_vertex'):
            draws.draw_elements(PrimitiveTopology.TRIANGLE_LIST, 3, base_vertex=3)

    def test_indices_in_client_memory_are_the_compatibility_profiles(self, target):
        vertex_array(target, TWO)
        if target.api == 'gl':
            draws.draw_elements_from(PrimitiveTopology.TRIANGLE_LIST, np.array([3, 4, 5]))
            assert covered(target) == {'upper right'}
        else:
            with pytest.raises(DeviceUnavailable, match='client memory'):
                draws.draw_elements_from(PrimitiveTopology.TRIANGLE_LIST, np.array([3, 4, 5]))


@pytest.fixture(params=['native', 'looped'])
def multi(request, backend):
    """Whether a multi-draw is one call or several is the backend's; the picture is the same"""
    if request.param == 'looped':
        for name in ('glMultiDrawArrays', 'glMultiDrawElements', 'glMultiDrawElementsBaseVertex'):
            render_backend.memo(backend.draw_kit)[name] = False
    yield request.param
    render_backend.memo(backend.draw_kit).clear()


class TestSeveralDraws:
    def test_arrays_draws_each_range(self, target, multi):
        vertex_array(target, ALL)
        draws.multi_draw_arrays(PrimitiveTopology.TRIANGLE_LIST, [0, 6], [3, 6])
        assert covered(target) == {'lower left', 'upper left', 'upper right'}

    def test_elements_draws_each_range(self, target, multi):
        vertex_array(target, ALL, list(range(12)))
        draws.multi_draw_elements(PrimitiveTopology.TRIANGLE_LIST, [3, 3], [3, 9])
        assert covered(target) == {'lower right', 'upper right'}

    def test_each_range_has_its_own_base_vertex(self, target, multi):
        vertex_array(target, ALL, [0, 1, 2])
        draws.multi_draw_elements(PrimitiveTopology.TRIANGLE_LIST, [3, 3], [0, 0], base_vertices=[3, 9])
        assert covered(target) == {'lower right', 'upper right'}

    def test_one_draw_is_a_plain_draw(self, target, multi):
        vertex_array(target, ALL)
        draws.multi_draw_arrays(PrimitiveTopology.TRIANGLE_LIST, [9], [3])
        assert covered(target) == {'upper right'}

    def test_ranges_that_do_not_pair_up_are_refused(self, target, multi):
        vertex_array(target, ALL)
        with pytest.raises(ValueError, match='firsts'):
            draws.multi_draw_arrays(PrimitiveTopology.TRIANGLE_LIST, [0, 3], [3])
        with pytest.raises(ValueError, match='counts'):
            draws.multi_draw_elements(PrimitiveTopology.TRIANGLE_LIST, [3, 3], [0])


class TestIndirect:
    def command(self, target, *words):
        return target.create_buffer(BufferUsage.INDIRECT, data=np.asarray(words, dtype=np.uint32))

    def test_the_arguments_come_from_the_buffer(self, target):
        if not target.draw_kit.has('glDrawArraysIndirect'):
            pytest.skip('this context has no indirect draws')
        vertex_array(target, TWO)
        draws.draw_indirect(PrimitiveTopology.TRIANGLE_LIST, buffer=self.command(target, 3, 1, 3, 0))
        assert covered(target) == {'upper right'}

    def test_an_offset_picks_the_command(self, target):
        if not target.draw_kit.has('glDrawArraysIndirect'):
            pytest.skip('this context has no indirect draws')
        vertex_array(target, TWO)
        buffer = self.command(target, 3, 1, 3, 0, 3, 1, 0, 0)
        draws.draw_indirect(PrimitiveTopology.TRIANGLE_LIST, offset=16, buffer=buffer)
        assert covered(target) == {'lower left'}

    def test_an_indexed_command_has_a_first_index_and_a_base_vertex(self, target):
        if not target.draw_kit.has('glDrawArraysIndirect'):
            pytest.skip('this context has no indirect draws')
        vertex_array(target, TWO, [0, 1, 2])
        buffer = self.command(target, 3, 1, 0, 3, 0)
        draws.draw_indirect(PrimitiveTopology.TRIANGLE_LIST, indexed=IndexFormat.UINT32, buffer=buffer)
        assert covered(target) == {'upper right'}

    def test_an_indirect_draw_is_refused_where_the_api_lacks_it(self, target, monkeypatch):
        vertex_array(target, TWO)
        monkeypatch.setitem(render_backend.memo(target.draw_kit), 'glDrawArraysIndirect', False)
        with pytest.raises(DeviceUnavailable, match='indirect_draw'):
            draws.draw_indirect(PrimitiveTopology.TRIANGLE_LIST)


class TestMultiIndirect:
    def commands(self, target, *rows):
        return target.create_buffer(BufferUsage.INDIRECT, data=np.asarray(rows, dtype=np.uint32).reshape(-1))

    @pytest.fixture
    def indirect(self, target):
        if not target.draw_kit.has('glDrawArraysIndirect'):
            pytest.skip('this context has no indirect draws')

    def test_each_command_of_the_buffer_is_a_draw(self, target, indirect):
        vertex_array(target, ALL, list(range(12)))
        buffer = self.commands(target, (3, 1, 0, 0, 0), (3, 1, 9, 0, 0))
        draws.multi_draw_indirect(PrimitiveTopology.TRIANGLE_LIST, 2, indexed=IndexFormat.UINT32, buffer=buffer)
        assert covered(target) == {'lower left', 'upper right'}

    def test_a_command_of_arrays_has_a_count_instances_a_first_vertex_and_a_first_instance(self, target, indirect):
        vertex_array(target, ALL)
        buffer = self.commands(target, (3, 1, 3, 0), (3, 1, 6, 0))
        draws.multi_draw_indirect(PrimitiveTopology.TRIANGLE_LIST, 2, buffer=buffer)
        assert covered(target) == {'lower right', 'upper left'}

    def test_a_base_vertex_places_the_indices_of_a_command(self, target, indirect):
        vertex_array(target, ALL, [0, 1, 2])
        buffer = self.commands(target, (3, 1, 0, 3, 0), (3, 1, 0, 9, 0))
        draws.multi_draw_indirect(PrimitiveTopology.TRIANGLE_LIST, 2, indexed=IndexFormat.UINT32, buffer=buffer)
        assert covered(target) == {'lower right', 'upper right'}

    def test_a_stride_steps_over_what_lies_between_commands(self, target, indirect):
        vertex_array(target, ALL, list(range(12)))
        buffer = self.commands(target, (3, 1, 0, 0, 0, 7, 7, 7), (3, 1, 6, 0, 0, 7, 7, 7))
        draws.multi_draw_indirect(PrimitiveTopology.TRIANGLE_LIST, 2, indexed=IndexFormat.UINT32, buffer=buffer, stride=32)
        assert covered(target) == {'lower left', 'upper left'}

    def test_an_offset_picks_the_first_command(self, target, indirect):
        vertex_array(target, ALL, list(range(12)))
        buffer = self.commands(target, (3, 1, 0, 0, 0), (3, 1, 3, 0, 0), (3, 1, 6, 0, 0))
        draws.multi_draw_indirect(PrimitiveTopology.TRIANGLE_LIST, 2, offset=20, indexed=IndexFormat.UINT32, buffer=buffer)
        assert covered(target) == {'lower right', 'upper left'}

    def test_no_commands_draw_nothing(self, target, indirect):
        vertex_array(target, ALL, list(range(12)))
        draws.multi_draw_indirect(PrimitiveTopology.TRIANGLE_LIST, 0, indexed=IndexFormat.UINT32,
                                  buffer=self.commands(target, (3, 1, 0, 0, 0)))
        assert covered(target) == set()

    def test_a_context_with_no_multi_draw_call_draws_each_command(self, target, indirect, monkeypatch):
        vertex_array(target, ALL, list(range(12)))
        monkeypatch.setitem(render_backend.memo(target.draw_kit), 'glMultiDrawElementsIndirect', False)
        monkeypatch.setitem(render_backend.memo(target.draw_kit), 'glMultiDrawArraysIndirect', False)
        buffer = self.commands(target, (3, 1, 0, 0, 0), (3, 1, 9, 0, 0))
        draws.multi_draw_indirect(PrimitiveTopology.TRIANGLE_LIST, 2, indexed=IndexFormat.UINT32, buffer=buffer)
        assert covered(target) == {'lower left', 'upper right'}

    def test_a_multi_draw_is_refused_where_the_api_lacks_indirect_draws(self, target, monkeypatch):
        vertex_array(target, TWO)
        monkeypatch.setitem(render_backend.memo(target.draw_kit), 'glDrawArraysIndirect', False)
        with pytest.raises(DeviceUnavailable, match='indirect_draw'):
            draws.multi_draw_indirect(PrimitiveTopology.TRIANGLE_LIST, 2)


def layout(*attributes, stride=8, step=VertexStep.VERTEX):
    return VertexLayout(stride, tuple(attributes), step)


POSITION = VertexAttribute(VertexFormat.FLOAT32X2, 0, 0)


class TestMeshes:
    def mesh(self, backend, rows, indices=None, index_format=IndexFormat.UINT32, topology=PrimitiveTopology.TRIANGLE_LIST):
        vertices = backend.create_buffer(BufferUsage.VERTEX, data=floats(rows))
        indexed = None if indices is None else backend.create_buffer(
            BufferUsage.INDEX, data=np.asarray(indices, dtype=np.uint16 if index_format is IndexFormat.UINT16 else np.uint32))
        count = len(rows) if indices is None else len(indices)
        return draws.create_mesh(topology, [(vertices, layout(POSITION))], count, indexed, index_format)

    def test_a_mesh_draws_all_its_vertices(self, target):
        mesh = self.mesh(target, ALL)
        mesh.draw()
        assert covered(target) == set(CENTRES)

    def test_a_mesh_draws_a_range(self, target):
        mesh = self.mesh(target, ALL)
        mesh.draw(first=3, count=3)
        assert covered(target) == {'lower right'}

    def test_an_indexed_mesh_draws_its_indices(self, target):
        mesh = self.mesh(target, TWO, [3, 4, 5])
        mesh.draw()
        assert covered(target) == {'upper right'}

    def test_a_mesh_of_sixteen_bit_indices(self, target):
        mesh = self.mesh(target, TWO, [0, 1, 2, 3, 4, 5], IndexFormat.UINT16)
        mesh.draw(first=3, count=3)
        assert covered(target) == {'upper right'}

    def test_a_mesh_draws_instances(self, target):
        mesh = self.mesh(target, corner('lower left'))
        mesh.draw(instances=2)
        assert covered(target) == {'lower left', 'lower right'}

    def test_a_mesh_binds_no_vertex_array_after_its_draw(self, target, api):
        mesh = self.mesh(target, TWO)
        mesh.draw()
        assert int(api.glGetIntegerv(api.GL_VERTEX_ARRAY_BINDING)) == 0

    def test_a_mesh_can_be_left_bound(self, target, api):
        mesh = self.mesh(target, TWO)
        mesh.draw(keep_bound=True)
        assert int(api.glGetIntegerv(api.GL_VERTEX_ARRAY_BINDING)) == mesh.id
        mesh.unbind()

    def test_a_base_vertex_draws_the_later_vertices(self, target):
        mesh = self.mesh(target, TWO, [0, 1, 2])
        mesh.draw(base_vertex=3)
        assert covered(target) == {'upper right'}

    def test_a_base_vertex_where_the_api_has_no_such_draw_moves_the_inputs(self, target, api, monkeypatch):
        mesh = self.mesh(target, TWO, [0, 1, 2])
        monkeypatch.setitem(render_backend.memo(target.draw_kit), 'glDrawElementsBaseVertex', False)
        mesh.draw(base_vertex=3)
        assert covered(target) == {'upper right'}
        # The inputs are put back: the next draw reads from the start of the buffer again.
        api.glClear(api.GL_COLOR_BUFFER_BIT)
        mesh.draw()
        assert covered(target) == {'lower left'}

    def test_two_buffers_feed_one_mesh(self, target):
        positions = target.create_buffer(BufferUsage.VERTEX, data=floats(corner('lower left')))
        shifts = target.create_buffer(BufferUsage.VERTEX, data=np.array([1.0], dtype=np.float32))
        mesh = draws.create_mesh(PrimitiveTopology.TRIANGLE_LIST, [
            (positions, layout(POSITION)),
            (shifts, layout(VertexAttribute(VertexFormat.FLOAT32, 0, 1), stride=4, step=VertexStep.INSTANCE)),
        ], 3)
        mesh.draw()
        assert covered(target) == {'lower right'}

    def test_a_divisor_has_each_per_instance_input_serve_several_instances(self, target):
        positions = target.create_buffer(BufferUsage.VERTEX, data=floats(corner('lower left')))
        shifts = target.create_buffer(BufferUsage.VERTEX, data=np.array([0.0, 5.0], dtype=np.float32))
        mesh = draws.create_mesh(PrimitiveTopology.TRIANGLE_LIST, [
            (positions, layout(POSITION)),
            (shifts, layout(VertexAttribute(VertexFormat.FLOAT32, 0, 1), stride=4, step=VertexStep.INSTANCE)),
        ], 3)
        mesh.draw(instances=2)
        assert covered(target) == {'lower left'}      # the second instance reads the shift 5.0, off the target
        mesh.set_instance_divisor(2)
        mesh.draw(instances=2)
        assert covered(target) == {'lower left', 'lower right'}

    def test_a_mesh_is_deleted_once(self, target, api):
        mesh = self.mesh(target, TWO)
        name = mesh.id
        mesh.delete()
        mesh.delete()
        assert not api.glIsVertexArray(name)

    def test_a_mesh_of_a_topology_the_api_does_not_name_is_refused(self, target):
        modes = target.draw_kit.modes
        held = modes.pop(PrimitiveTopology.LINE_LOOP)
        try:
            with pytest.raises(DeviceUnavailable, match='line-loop'):
                self.mesh(target, TWO, topology=PrimitiveTopology.LINE_LOOP)
        finally:
            modes[PrimitiveTopology.LINE_LOOP] = held


class TestTheBackendsAgree:
    def test_a_draw_makes_the_calls_of_its_binding(self, target, api):
        """The module function and the backend's own method are one call"""
        vertex_array(target, TWO)
        draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3)
        first = covered(target)
        api.glClear(api.GL_COLOR_BUFFER_BIT)
        target.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3)
        assert covered(target) == first == {'lower left'}

    def test_the_streamed_buffer_hint_does_not_change_what_is_drawn(self, target):
        buffer = target.create_buffer(BufferUsage.VERTEX, data=floats(TWO), hint=BufferHint.STREAM)
        vao = target.create_vertex_array()
        vao.attribute(0, buffer, VertexFormat.FLOAT32X2)
        vao.bind()
        draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 6)
        assert covered(target) == {'lower left', 'upper right'}


class TestTheFramesBackend:
    def test_a_programs_frame_holds_the_backend_its_geometry_draws_through(self, target):
        from OpenGLContext.passes.shaderpass import VRML97ShaderProgram
        program = VRML97ShaderProgram()
        assert program.draw_backend is None
        program.begin_frame()
        assert program.draw_backend is target

    def test_a_shared_multi_view_draw_goes_through_the_frames_backend(self, target):
        """The geometry's draw is made once for every view, as an instanced draw, by the backend the program holds"""
        from OpenGLContext.multiview import strategy
        from OpenGLContext.passes.shaderpass import VRML97ShaderProgram
        program = VRML97ShaderProgram()
        program.begin_frame()
        mode = type('Mode', (), {'shader_program': program, 'viewCopies': 2})()
        vertex_array(target, corner('lower left'))
        strategy.draw_arrays(mode, 4, 0, 3)
        assert covered(target) == {'lower left', 'lower right'}
