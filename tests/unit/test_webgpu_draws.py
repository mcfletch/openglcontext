"""Draws recorded into a WebGPU pass through the shared draw verbs.

The same cases as ``test_render_draws`` for the GL family, drawn into a 16 by 16 target on the
software adapter and read back: indexed and non-indexed, instanced, a base vertex and a first
instance, indirect, several draws, and meshes. A topology WebGPU does not have is refused.
"""
import numpy as np
import pytest

from OpenGLContext.backends.webgpu.draws import PassDraws
from OpenGLContext.backends.webgpu.resources import WebGPUResources
from OpenGLContext.render.device import (
    BufferUsage, DeviceUnavailable, IndexFormat, PrimitiveTopology, TextureUsage, VertexAttribute, VertexFormat,
    VertexLayout, VertexStep,
)
from OpenGLContext.renderapi import rhi

SIZE = 16

SHADER = """
struct VOut { @builtin(position) p: vec4<f32>, };
@vertex fn vs(@location(0) pos: vec2<f32>, @location(1) shift: f32, @builtin(instance_index) n: u32) -> VOut {
    var o: VOut;
    o.p = vec4<f32>(pos + vec2<f32>(f32(n) + shift, 0.0), 0.0, 1.0);
    return o;
}
@fragment fn fs(i: VOut) -> @location(0) vec4<f32> { return vec4<f32>(1.0, 0.0, 0.0, 1.0); }
"""

CENTRES = {'lower left': (-0.5, -0.5), 'lower right': (0.5, -0.5),
           'upper left': (-0.5, 0.5), 'upper right': (0.5, 0.5)}


def corner(name, size=0.4):
    x, y = CENTRES[name]
    return [(x - size, y - size), (x + size, y - size), (x - size, y + size)]


TWO = corner('lower left') + corner('upper right')
ALL = sum((corner(name) for name in CENTRES), [])

POSITION = VertexAttribute(VertexFormat.FLOAT32X2, 0, 0)
SHIFT = VertexAttribute(VertexFormat.FLOAT32, 0, 1)
POSITIONS = VertexLayout(8, (POSITION,))
SHIFTS = VertexLayout(4, (SHIFT,), VertexStep.INSTANCE)


def webgpu_unavailable():
    from OpenGLContext.renderapi.webgpu import device as webgpudevice

    try:
        webgpudevice.WebGPUDevice.create(prefer='software').close()
    except rhi.DeviceUnavailable as err:
        return str(err)
    return None


@pytest.fixture(scope='module')
def device():
    from OpenGLContext.renderapi.webgpu import device as webgpudevice

    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    made = webgpudevice.WebGPUDevice.create(prefer='software')
    yield made
    made.close()


@pytest.fixture(scope='module')
def resources(device):
    return WebGPUResources(device)


def floats(rows):
    return np.asarray(rows, dtype=np.float32)


def covered(picture):
    """The names of the quadrants with a red pixel near their centre; the picture's first row is the top"""
    found = set()
    for name, (x, y) in CENTRES.items():
        column = int((x - 0.1 + 1.0) * SIZE / 2)
        row = SIZE - 1 - int((y - 0.1 + 1.0) * SIZE / 2)
        if picture[row, column, 0] > 200:
            found.add(name)
    return found


def drawn(device, layouts, record):
    """The quadrants ``record(draws)`` covers, drawn with a pipeline reading ``layouts``"""
    pipeline = device.create_pipeline(rhi.PipelineDescription(
        shader=SHADER, vertex_entry='vs', fragment_entry='fs', vertex_layouts=layouts, color_format='rgba8unorm'))
    color = device.create_texture(SIZE, SIZE, 'rgba8unorm', TextureUsage.RENDER | TextureUsage.COPY_SRC)
    frame = device.begin_frame()
    with frame.render_pass(color, None, clear=(0.0, 0.0, 0.0, 1.0)) as pass_:
        pass_.set_pipeline(pipeline)
        record(PassDraws(pass_), pass_)
    device.submit(frame)
    return covered(device.read_texture(color))


def rhi_layouts(*layouts):
    return tuple(rhi.VertexLayout(
        layout.stride, tuple(rhi.VertexAttribute(a.format.value, a.offset, a.location) for a in layout.attributes),
        'instance' if layout.step is VertexStep.INSTANCE else 'vertex') for layout in layouts)


@pytest.fixture
def pair(resources):
    """The position buffer of ``TWO`` and the shift buffer of one entry, with the layouts a pipeline reads them by"""
    def make(rows, shifts=(0.0, 0.0, 0.0)):
        positions = resources.create_buffer(BufferUsage.VERTEX, data=floats(rows))
        shifted = resources.create_buffer(BufferUsage.VERTEX, data=floats(shifts))
        return positions, shifted
    return make


LAYOUTS = rhi_layouts(POSITIONS, SHIFTS)


def bound(pass_, positions, shifted, indices=None, format='uint32'):
    pass_.set_vertex_buffer(0, positions.native)
    pass_.set_vertex_buffer(1, shifted.native)
    if indices is not None:
        pass_.set_index_buffer(indices.native, format)


class TestArrays:
    def test_the_vertices_drawn_are_the_ones_counted(self, device, pair):
        positions, shifted = pair(TWO)

        def record(draws, pass_):
            bound(pass_, positions, shifted)
            draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3)
        assert drawn(device, LAYOUTS, record) == {'lower left'}

    def test_a_first_vertex_skips_the_ones_before_it(self, device, pair):
        positions, shifted = pair(TWO)

        def record(draws, pass_):
            bound(pass_, positions, shifted)
            draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3, first=3)
        assert drawn(device, LAYOUTS, record) == {'upper right'}

    def test_each_instance_reads_its_own_instance_index(self, device, pair):
        positions, shifted = pair(corner('lower left'))

        def record(draws, pass_):
            bound(pass_, positions, shifted)
            draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3, instances=2)
        assert drawn(device, LAYOUTS, record) == {'lower left', 'lower right'}

    def test_a_first_instance_starts_the_instance_index_further_in(self, device, pair):
        positions, shifted = pair(corner('lower left'))

        def record(draws, pass_):
            bound(pass_, positions, shifted)
            draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3, first_instance=1)
        assert drawn(device, LAYOUTS, record) == {'lower right'}

    @pytest.mark.parametrize('topology', [PrimitiveTopology.LINE_LOOP, PrimitiveTopology.TRIANGLE_FAN,
                                          PrimitiveTopology.PATCH_LIST])
    def test_a_topology_webgpu_does_not_have_is_refused(self, device, pair, topology):
        positions, shifted = pair(TWO)

        def record(draws, pass_):
            bound(pass_, positions, shifted)
            with pytest.raises(DeviceUnavailable, match=topology.value):
                draws.draw_arrays(topology, 3)
        assert drawn(device, LAYOUTS, record) == set()


class TestElements:
    def test_indices_choose_the_vertices(self, device, pair, resources):
        positions, shifted = pair(TWO)
        indices = resources.create_buffer(BufferUsage.INDEX, data=np.array([3, 4, 5], dtype=np.uint32))

        def record(draws, pass_):
            bound(pass_, positions, shifted, indices)
            draws.draw_elements(PrimitiveTopology.TRIANGLE_LIST, 3)
        assert drawn(device, LAYOUTS, record) == {'upper right'}

    def test_a_first_index_skips_the_indices_before_it(self, device, pair, resources):
        positions, shifted = pair(TWO)
        indices = resources.create_buffer(BufferUsage.INDEX, data=np.arange(6, dtype=np.uint32))

        def record(draws, pass_):
            bound(pass_, positions, shifted, indices)
            draws.draw_elements(PrimitiveTopology.TRIANGLE_LIST, 3, first_index=3)
        assert drawn(device, LAYOUTS, record) == {'upper right'}

    def test_a_base_vertex_is_added_to_every_index(self, device, pair, resources):
        positions, shifted = pair(TWO)
        indices = resources.create_buffer(BufferUsage.INDEX, data=np.array([0, 1, 2], dtype=np.uint32))

        def record(draws, pass_):
            bound(pass_, positions, shifted, indices)
            draws.draw_elements(PrimitiveTopology.TRIANGLE_LIST, 3, base_vertex=3)
        assert drawn(device, LAYOUTS, record) == {'upper right'}


class TestSeveralDraws:
    def test_arrays_draws_each_range(self, device, pair):
        positions, shifted = pair(ALL)

        def record(draws, pass_):
            bound(pass_, positions, shifted)
            draws.multi_draw_arrays(PrimitiveTopology.TRIANGLE_LIST, [0, 6], [3, 6])
        assert drawn(device, LAYOUTS, record) == {'lower left', 'upper left', 'upper right'}

    def test_each_range_has_its_own_base_vertex(self, device, pair, resources):
        positions, shifted = pair(ALL)
        indices = resources.create_buffer(BufferUsage.INDEX, data=np.array([0, 1, 2], dtype=np.uint32))

        def record(draws, pass_):
            bound(pass_, positions, shifted, indices)
            draws.multi_draw_elements(PrimitiveTopology.TRIANGLE_LIST, [3, 3], [0, 0], base_vertices=[3, 9])
        assert drawn(device, LAYOUTS, record) == {'lower right', 'upper right'}

    def test_ranges_that_do_not_pair_up_are_refused(self, device, pair):
        positions, shifted = pair(ALL)

        def record(draws, pass_):
            bound(pass_, positions, shifted)
            with pytest.raises(ValueError, match='firsts'):
                draws.multi_draw_arrays(PrimitiveTopology.TRIANGLE_LIST, [0, 3], [3])
        assert drawn(device, LAYOUTS, record) == set()


class TestIndirect:
    def test_the_arguments_come_from_the_buffer(self, device, pair, resources):
        positions, shifted = pair(TWO)
        command = resources.create_buffer(BufferUsage.INDIRECT, data=np.array([3, 1, 3, 0], dtype=np.uint32))

        def record(draws, pass_):
            bound(pass_, positions, shifted)
            draws.draw_indirect(PrimitiveTopology.TRIANGLE_LIST, buffer=command)
        assert drawn(device, LAYOUTS, record) == {'upper right'}

    def test_an_indexed_command_has_a_first_index_and_a_base_vertex(self, device, pair, resources):
        positions, shifted = pair(TWO)
        indices = resources.create_buffer(BufferUsage.INDEX, data=np.array([0, 1, 2], dtype=np.uint32))
        command = resources.create_buffer(BufferUsage.INDIRECT, data=np.array([3, 1, 0, 3, 0], dtype=np.uint32))

        def record(draws, pass_):
            bound(pass_, positions, shifted, indices)
            draws.draw_indirect(PrimitiveTopology.TRIANGLE_LIST, indexed=IndexFormat.UINT32, buffer=command)
        assert drawn(device, LAYOUTS, record) == {'upper right'}

    def test_an_indirect_draw_names_its_buffer(self, device, pair):
        positions, shifted = pair(TWO)

        def record(draws, pass_):
            bound(pass_, positions, shifted)
            with pytest.raises(ValueError, match='buffer'):
                draws.draw_indirect(PrimitiveTopology.TRIANGLE_LIST)
        assert drawn(device, LAYOUTS, record) == set()


class TestMeshes:
    def test_a_mesh_draws_all_its_vertices_and_gives_its_pipeline_its_layouts(self, device, resources):
        positions = resources.create_buffer(BufferUsage.VERTEX, data=floats(ALL))
        shifts = resources.create_buffer(BufferUsage.VERTEX, data=floats([0.0, 0.0, 0.0]))

        def record(draws, pass_):
            mesh = draws.create_mesh(PrimitiveTopology.TRIANGLE_LIST,
                                     [(positions, POSITIONS), (shifts, SHIFTS)], len(ALL))
            assert mesh.layouts() == LAYOUTS
            mesh.draw()
        assert drawn(device, LAYOUTS, record) == set(CENTRES)

    def test_an_indexed_mesh_draws_a_range_of_sixteen_bit_indices(self, device, resources):
        positions = resources.create_buffer(BufferUsage.VERTEX, data=floats(TWO))
        shifts = resources.create_buffer(BufferUsage.VERTEX, data=floats([0.0, 0.0, 0.0]))
        indices = resources.create_buffer(BufferUsage.INDEX, data=np.arange(6, dtype=np.uint16))

        def record(draws, pass_):
            mesh = draws.create_mesh(PrimitiveTopology.TRIANGLE_LIST, [(positions, POSITIONS), (shifts, SHIFTS)],
                                     6, indices, IndexFormat.UINT16)
            mesh.draw(first=3, count=3)
        assert drawn(device, LAYOUTS, record) == {'upper right'}

    def test_a_mesh_draws_instances_with_a_base_vertex(self, device, resources):
        positions = resources.create_buffer(BufferUsage.VERTEX, data=floats(TWO))
        shifts = resources.create_buffer(BufferUsage.VERTEX, data=floats([0.0, 0.0, 0.0]))
        indices = resources.create_buffer(BufferUsage.INDEX, data=np.array([0, 1, 2], dtype=np.uint32))

        def record(draws, pass_):
            mesh = draws.create_mesh(PrimitiveTopology.TRIANGLE_LIST, [(positions, POSITIONS), (shifts, SHIFTS)],
                                     3, indices)
            mesh.draw(instances=2, base_vertex=3)
        assert drawn(device, LAYOUTS, record) == {'upper right'}

    def test_a_mesh_of_a_topology_webgpu_does_not_have_is_refused(self, device, resources):
        positions = resources.create_buffer(BufferUsage.VERTEX, data=floats(TWO))

        def record(draws, pass_):
            with pytest.raises(DeviceUnavailable, match='triangle-fan'):
                draws.create_mesh(PrimitiveTopology.TRIANGLE_FAN, [(positions, POSITIONS)], 3)
        assert drawn(device, LAYOUTS, record) == set()
