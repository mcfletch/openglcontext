"""Skinned figures in the ray scene: their posed positions written by the compute pass as the vertex stage poses them, and the refits of their structures."""
import struct

import numpy as np
import pytest

from OpenGLContext.passes import webgpurayfigures, webgpuskin
from OpenGLContext.passes.webgpurayfigures import NOTHING, RefitSchedule, rest_of, sources_of


class Arrays:
    def __init__(self, positions, indices=None):
        self.attributes = {'POSITION': np.asarray(positions, np.float32)}
        self.indices = indices


class Mesh:
    """The pass's mesh of a skinned shape: its arrays."""

    def __init__(self, positions, indices=None):
        self.arrays = Arrays(positions, indices)


class Skin:
    """The skinned geometry: each vertex's four joints and weights."""

    def __init__(self, joints, weights):
        self.skin_joint_floats = np.asarray(joints, np.float32)
        self.skin_weights = np.asarray(weights, np.float32)


class Static:
    def __init__(self, mesh, skin, kind='mesh'):
        self.mesh, self.skin, self.kind = mesh, skin, kind


class Entry:
    """A figure the static store holds: its static and the record's tail, whose last float names its first joint plus one."""

    def __init__(self, static, joint):
        self.static = static
        self.tail = b'\0' * 60 + struct.pack('<f', float(joint))


TRIANGLE = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)]


class Owner:
    """What holds a range of the palette (a skinned mesh)."""


def figure(positions=TRIANGLE, joints=None, weights=None, indices=None):
    count = len(positions)
    joints = [(0, 1, 0, 0)] * count if joints is None else joints
    weights = [(0.5, 0.5, 0.0, 0.0)] * count if weights is None else weights
    return Static(Mesh(positions, indices), Skin(joints, weights))


def test_each_geometry_is_built_anew_once_in_the_frames_of_the_schedule_and_refitted_in_the_others():
    schedule = RefitSchedule(4)
    held = list(range(10))
    rebuilt = []
    for _frame in range(4):
        refitted, anew = schedule.frame(held)
        assert sorted(refitted + anew) == held
        assert len(anew) == 3
        rebuilt += anew
    assert set(rebuilt) == set(held)
    assert schedule.frame([]) == ([], [])
    with pytest.raises(ValueError, match='every frame at most'):
        RefitSchedule(0)


def test_a_schedule_of_one_frame_builds_every_geometry_anew():
    assert RefitSchedule(1).frame(['a', 'b']) == ([], ['a', 'b'])


def test_the_sources_name_each_positions_vertex_at_rest_and_joint_and_nothing_for_a_position_no_figure_holds():
    table = sources_of([(0, 2, 10, 5.0), (4, 3, 0, 0.0)], 8)
    assert table.dtype == np.uint32 and table.shape == (8, 2)
    assert table[:, 0].tolist() == [10, 11, 0, 0, 0, 1, 2, 0]
    assert table[:, 1].tolist() == [5, 5, NOTHING, NOTHING, 0, 0, 0, NOTHING]


def test_what_a_figure_is_posed_from_is_its_meshs_positions_and_triangles_and_its_skins_joints_and_weights():
    static = figure(indices=np.array([2, 1, 0], np.uint32))
    rest = rest_of(static)
    assert rest is not None
    assert np.array_equal(rest.positions, np.asarray(TRIANGLE, np.float32))
    assert rest.indices.tolist() == [[2, 1, 0]]
    assert rest.skin == webgpuskin.skin_vertex_data(static.skin)
    assert rest_of(static) is rest, 'kept with the mesh'
    assert rest_of(figure()).indices.tolist() == [[0, 1, 2]], 'a mesh without indices is its positions in threes'


def test_a_figure_whose_skin_does_not_name_every_vertex_or_that_is_not_a_mesh_of_triangles_is_not_posed():
    assert rest_of(figure(joints=[(0, 0, 0, 0)] * 2, weights=[(1, 0, 0, 0)] * 2)) is None
    assert rest_of(Static(Mesh(TRIANGLE), Skin([(0, 0, 0, 0)] * 3, [(1, 0, 0, 0)] * 3), kind='line')) is None
    assert rest_of(Static(Mesh(TRIANGLE), None)) is None
    assert rest_of(Static(Mesh(TRIANGLE[:2]), Skin([(0, 0, 0, 0)] * 2, [(1, 0, 0, 0)] * 2))) is None


# -- on a device ---------------------------------------------------------------------------------------------------------------------

@pytest.fixture(scope='module')
def shared():
    pytest.importorskip('OpenGL.vk')
    from OpenGLContext.backends.vulkan.device import VulkanDevice  # noqa: PLC0415 after the skip
    from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: PLC0415 after the skip
    reason = vulkan_unavailable()
    if reason:
        pytest.skip(reason)
    device = VulkanDevice.create(validation=True)
    if not device.ray_queries:
        device.close()
        pytest.skip('%s offers no ray queries' % (device.description,))
    yield device
    device.close()
    assert not device.messages


@pytest.fixture
def device(shared):
    before = len(shared.messages)
    yield shared
    assert not shared.messages[before:], 'the validation layer reported errors'


def moved(x, y, z=0.0):
    """A joint matrix of the palette that moves a vertex by (x, y, z): a row-vector matrix, as the palette holds them."""
    matrix = np.eye(4, dtype=np.float32)
    matrix[3, :3] = (x, y, z)
    return matrix


def posed_on_the_cpu(static, joint_matrices):
    """The positions the skinned vertex stage puts the vertices of ``static`` at."""
    positions = np.asarray(static.mesh.arrays.attributes['POSITION'], np.float64)
    joints = static.skin.skin_joint_floats.astype(int)
    weights = static.skin.skin_weights
    found = []
    for position, four, weight in zip(positions, joints, weights, strict=True):
        blend = sum(w * joint_matrices[j] for j, w in zip(four, weight, strict=True))
        found.append((np.append(position, 1.0) @ blend)[:3])
    return np.asarray(found)


def read_posed(device, geometry):
    device.wait_idle()
    data = geometry.vertices.read(12 * len(geometry.positions), 12 * geometry.first)
    return np.frombuffer(data, np.float32).reshape(-1, 3)


def test_the_compute_pass_poses_each_figure_as_the_vertex_stage_does_from_its_own_range_of_the_palette(device):
    scene = device.create_ray_scene()
    palette = webgpuskin.SkinPalette(device)
    one_owner, other_owner = Owner(), Owner()
    one_pose = np.stack([moved(1, 0), moved(0, 2), moved(0, 0, 3)])
    other_pose = np.stack([moved(-1, 0), moved(0, -2), moved(5, 5)])
    one_base = palette.place(one_owner, one_pose, 1)
    other_base = palette.place(other_owner, other_pose, 1)
    palette.flush()
    shared_static = figure(joints=[(0, 1, 2, 0), (1, 1, 0, 0), (2, 0, 0, 0)], weights=[(0.25, 0.25, 0.5, 0.0), (1, 0, 0, 0), (1, 0, 0, 0)])
    entries = [Entry(shared_static, one_base + 1), Entry(shared_static, other_base + 1), Entry(figure(), 0)]
    rays = webgpurayfigures.FigureRays(device, scene)
    posed = rays.pose(entries, palette)
    assert posed is not None and len(posed.geometries) == 3
    assert posed.geometries[0].vertices is posed.geometries[1].vertices
    assert posed.geometries[0].first != posed.geometries[1].first, 'two entries of one mesh are posed apart'
    assert np.allclose(read_posed(device, posed.geometries[0]), posed_on_the_cpu(shared_static, one_pose), atol=1e-5)
    assert np.allclose(read_posed(device, posed.geometries[1]), posed_on_the_cpu(shared_static, other_pose), atol=1e-5)
    assert np.allclose(read_posed(device, posed.geometries[2]), np.asarray(TRIANGLE)), 'a figure with no pose yet is at rest'


def test_a_new_pose_and_a_new_first_joint_are_written_by_the_next_frame_and_the_geometries_stay(device):
    scene = device.create_ray_scene()
    palette = webgpuskin.SkinPalette(device)
    owner = Owner()
    base = palette.place(owner, np.stack([moved(1, 0), moved(1, 0)]), 1)
    palette.flush()
    static = figure()
    entry = Entry(static, base + 1)
    rays = webgpurayfigures.FigureRays(device, scene)
    first = rays.pose([entry], palette)
    palette.place(owner, np.stack([moved(0, 4), moved(0, 4)]), 2)
    palette.flush()
    again = rays.pose([entry], palette)
    assert again.geometries[0] is first.geometries[0]
    assert np.allclose(read_posed(device, again.geometries[0]), np.asarray(TRIANGLE) + (0, 4, 0))
    other = Owner()
    moved_base = palette.place(other, np.stack([moved(0, 0, 7), moved(0, 0, 7)]), 1)
    palette.flush()
    entry.tail = entry.tail[:-4] + struct.pack('<f', float(moved_base + 1))
    assert np.allclose(read_posed(device, rays.pose([entry], palette).geometries[0]), np.asarray(TRIANGLE) + (0, 0, 7))


def test_figures_past_the_room_of_the_buffers_are_posed_in_larger_ones(device, monkeypatch):
    monkeypatch.setattr(webgpurayfigures, 'POSITION_ROOM', 4)
    scene = device.create_ray_scene()
    palette = webgpuskin.SkinPalette(device)
    owner = Owner()
    base = palette.place(owner, np.stack([moved(0, 1), moved(0, 1)]), 1)
    palette.flush()
    statics = [figure(positions=np.asarray(TRIANGLE) + (index, 0, 0)) for index in range(5)]
    rays = webgpurayfigures.FigureRays(device, scene)
    entries = [Entry(static, base + 1) for static in statics]
    posed = rays.pose(entries[:1], palette)
    posed = rays.pose(entries, palette)
    assert len({geometry.vertices for geometry in posed.geometries}) == 1, 'every figure is in the buffer the frame grew'
    for index, geometry in enumerate(posed.geometries):
        assert np.allclose(read_posed(device, geometry), np.asarray(TRIANGLE) + (index, 1, 0))


def test_a_device_that_cannot_pose_the_figures_leaves_them_to_the_maps_from_then_on(device, monkeypatch, caplog):
    rays = webgpurayfigures.FigureRays(device, device.create_ray_scene())
    palette = webgpuskin.SkinPalette(device)
    monkeypatch.setattr(webgpurayfigures.FigureRays, '_dispatch', lambda self, palette: 1 / 0)
    assert rays.pose([Entry(figure(), 0)], palette) is None
    assert rays.failed and 'drawn into maps' in caplog.text
    assert rays.pose([Entry(figure(), 0)], palette) is None

