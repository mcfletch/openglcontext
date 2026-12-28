"""The probe-grid lookup of the lit surface on WebGPU and Vulkan is the NumPy one.

``shaders/slang/_lit_probegrid.slang`` is drawn for points and normals, one a pixel of a float target, over the buffer
and block of :class:`~OpenGLContext.passes.device.probegridbuffers.GridBuffers`, and read back against
:func:`~OpenGLContext.passes.probegrid.sample_irradiance`.
"""

# ruff: noqa: F811 the device fixture is imported and each test takes it by name
import numpy as np
import pytest

from OpenGLContext.passes import probegrid
from OpenGLContext.passes.device import probegridbuffers
from OpenGLContext.passes.probegridstate import frame_grid
from OpenGLContext.render import slang
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, BufferBinding, BufferUsage, PipelineDescription, ShaderStages, TextureFormat, TextureUsage,
)
from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid
from tests.helpers.probegrid import wall_grid
from tests.helpers.slang_modules import device  # noqa: F401 the fixture, on each API's software adapter

COUNT = 64

PROBE = """
#define OGLC_PROBE_GRID_SET 0
#include "%s"
struct Query { float4 point; float4 normal; float4 probe; float4 direct; };
[[vk::binding(0, 0)]] StructuredBuffer<Query> queries;
[[vk::constant_id(0)]] const uint MODE = 0u;
[shader("vertex")] float4 place(uint vertex : SV_VulkanVertexID) : SV_Position {
    return float4(float2(float((vertex << 1u) & 2u), float(vertex & 2u)) * 2.0 - 1.0, 0.0, 1.0);
}
[shader("fragment")] float4 paint(float4 at : SV_Position) : SV_Target {
    Query q = queries[uint(at.x)];
    float3 grid = probe_grid_diffuse(q.point.xyz, q.normal.xyz);
    if (MODE == 1u) return float4(float3(probe_grid_coverage(q.point.xyz)), 1.0);
    if (MODE == 2u) return float4(probe_grid_normalisation(q.point.xyz, grid, q.probe.xyz, q.direct.xyz), 1.0);
    return float4(grid, probe_grid_present() ? 1.0 : 0.0);
}
"""


@pytest.fixture
def probe(tmp_path):
    if not slang.compiler_found():
        pytest.skip('no slangc')
    included = (slang.SLANG_DIR / '_lit_probegrid.slang').as_posix()
    (tmp_path / 'probegrid_probe.slang').write_text(PROBE % included, encoding='utf-8')
    return tmp_path


def lookup(device, directory, buffers, points, normals, probe_light=(0.0, 0.0, 0.0), direct=(0.0, 0.0, 0.0), mode=0):
    count = len(points)
    queries = np.zeros((count, 4, 4), np.float32)
    queries[:, 0, :3], queries[:, 1, :3], queries[:, 2, :3], queries[:, 3, :3] = points, normals, probe_light, direct
    program = slang.module_program(device, 'probegrid_probe', vertex='place', fragment='paint',
                                   directory=directory, compiled=directory / 'none')
    layout = (BindingLayout(0, BindingKind.STORAGE, ShaderStages.FRAGMENT), *probegridbuffers.layouts())
    pipeline = device.create_pipeline(PipelineDescription(
        program=program, bind_groups=(layout,), color_formats=(TextureFormat.RGBA32_FLOAT,), constants={'MODE': mode}))
    group = device.create_bind_group(pipeline, 0, [
        BufferBinding(0, device.create_buffer(BufferUsage.STORAGE, data=queries.tobytes())), *buffers.bindings()])
    target = device.create_texture(count, 1, TextureFormat.RGBA32_FLOAT, TextureUsage.RENDER | TextureUsage.COPY_SRC)
    frame = device.begin_frame()
    with frame.render_pass(target) as encoder:
        encoder.set_pipeline(pipeline)
        encoder.set_bind_group(0, group)
        encoder.draw(3)
    device.submit(frame)
    return np.asarray(device.read_texture(target))[0].astype('d')


def _half(values):
    return np.asarray(values, dtype='e').astype('d')


def random_grid(counts=(3, 2, 4), records=False, mode='TRILINEAR', bias=0.2, seed=7):
    """A filled grid node with random light, its probes' positions jittered nowhere, and points about it."""
    node = LightProbeGrid(center=(10.0, 1.0, -3.0), size=(4.0, 2.0, 6.0), resolution=counts, interpolation=mode, bias=bias)
    rng = np.random.default_rng(seed)
    count = node.layout.count
    stored = rng.uniform(0.0, 1.0, (count, 9, 3)) * np.array([1.0, 0.3, 0.2, 0.2, 0.1, 0.1, 0.1, 0.1, 0.1])[:, None]
    stored[:, 0] += 0.5
    stored = _half(stored)
    tiles = None
    if records:
        mean = rng.uniform(0.5, 6.0, (count, 8, 8))
        tiles = _half(np.stack([mean, mean * mean + rng.uniform(0.0, 1.0, (count, 8, 8))], axis=-1))
    node.set_probes(stored, tiles)
    points = rng.uniform(node.layout.box_minimum - 0.3, node.layout.box_maximum + 0.3, (COUNT, 3))
    normals = rng.normal(size=(COUNT, 3))
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    return node, stored, tiles, _half(points).astype('f4'), normals.astype('f4')


def expected(node, stored, tiles, points, normals):
    return probegrid.sample_irradiance(node.layout, stored, tiles, points, normals,
                                       mode='tetrahedral' if node.tetrahedral else 'trilinear', bias=float(node.bias))


def ready(device, node):
    buffers = probegridbuffers.GridBuffers(device)
    assert buffers.ensure(node)
    buffers.place(frame_grid(node))
    return buffers


@pytest.mark.parametrize('records', [False, True], ids=['positions', 'records'])
@pytest.mark.parametrize('mode', ['TRILINEAR', 'TETRAHEDRAL'])
@pytest.mark.parametrize('counts', [(3, 2, 4), (4, 1, 1)], ids=['box', 'line'])
def test_the_shader_reads_the_grid_as_numpy_does(device, probe, counts, mode, records):
    node, stored, tiles, points, normals = random_grid(counts, records, mode)
    drawn = lookup(device, probe, ready(device, node), points, normals)
    np.testing.assert_allclose(drawn[:, :3], expected(node, stored, tiles, points, normals), atol=4e-3)
    assert (drawn[:, 3] == 1.0).all()


def test_a_wall_between_two_probes_is_read(device, probe):
    layout, stored, tiles = wall_grid()
    node = LightProbeGrid(center=layout.center, size=layout.size, resolution=layout.counts, bias=0.0)
    node.set_probes(_half(stored), _half(tiles))
    points, normals = np.array([[-0.3, 0.0, 0.0]], 'f4'), np.array([[-1.0, 0.0, 0.0]], 'f4')
    drawn = lookup(device, probe, ready(device, node), points, normals)
    np.testing.assert_allclose(drawn[:, :3], expected(node, _half(stored), _half(tiles), points, normals), atol=4e-3)


def test_coverage_and_the_reflection_scale_are_numpys(device, probe):
    node, stored, tiles, points, normals = random_grid()
    buffers = ready(device, node)
    coverage = lookup(device, probe, buffers, points, normals, mode=1)[:, 0]
    np.testing.assert_allclose(coverage, node.layout.coverage(points), atol=1e-4)
    light, direct = np.full(3, 1.5, 'f4'), np.full(3, 0.1, 'f4')
    scale = lookup(device, probe, buffers, points, normals, light, direct, mode=2)[:, :3]
    wanted = probegrid.specular_normalisation(expected(node, stored, tiles, points, normals), np.tile(light, (COUNT, 1)),
                                              node.layout.coverage(points), np.tile(direct, (COUNT, 1)))
    np.testing.assert_allclose(scale, wanted, atol=4e-3)


def test_probes_changed_are_written_alone_and_read(device, probe):
    node, stored, tiles, points, normals = random_grid(records=True)
    buffers = ready(device, node)
    probes = buffers.probes
    rows = np.array([0, 5, 11])
    stored, tiles = stored.copy(), tiles.copy()
    stored[rows, 0] += 1.0
    tiles[rows] *= 0.5
    node.update_probes(rows, stored[rows], tiles[rows])
    assert buffers.ensure(node)
    assert buffers.probes is probes, 'the buffer is written, not made again'
    drawn = lookup(device, probe, buffers, points, normals)
    np.testing.assert_allclose(drawn[:, :3], expected(node, stored, tiles, points, normals), atol=4e-3)


def test_without_a_grid_the_block_says_there_is_none(device, probe):
    buffers = probegridbuffers.GridBuffers(device)
    buffers.place(None)
    drawn = lookup(device, probe, buffers, np.zeros((2, 3), 'f4'), np.tile(np.array([0, 1, 0], 'f4'), (2, 1)))
    assert (drawn[:, 3] == 0.0).all()


def test_a_node_with_no_data_is_not_uploaded(device):
    buffers = probegridbuffers.GridBuffers(device)
    assert not buffers.ensure(LightProbeGrid(resolution=(2, 2, 2)))
    assert buffers.probes is None


def test_the_buffer_is_made_again_for_a_grid_of_other_counts(device):
    buffers = probegridbuffers.GridBuffers(device)
    first, *_ = random_grid()
    assert buffers.ensure(first)
    made = buffers.generation
    assert buffers.ensure(first) and buffers.generation == made, 'the same data is not written again'
    second, *_ = random_grid((2, 2, 2))
    assert buffers.ensure(second) and buffers.generation > made


def test_the_grid_takes_no_sampled_texture_of_a_stage():
    """A device may bind 16 sampled textures to a stage, which the lit surface has without the grid."""
    assert [each.kind for each in probegridbuffers.layouts()] == [BindingKind.UNIFORM, BindingKind.STORAGE]
