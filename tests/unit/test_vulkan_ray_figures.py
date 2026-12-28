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


@pytest.mark.tolerates_failures
def test_a_device_that_cannot_pose_the_figures_leaves_them_to_the_maps_from_then_on(device, monkeypatch, caplog):
    rays = webgpurayfigures.FigureRays(device, device.create_ray_scene())
    palette = webgpuskin.SkinPalette(device)
    monkeypatch.setattr(webgpurayfigures.FigureRays, '_dispatch', lambda self, palette: 1 / 0)
    assert rays.pose([Entry(figure(), 0)], palette) is None
    assert rays.failed and 'drawn into maps' in caplog.text
    assert rays.pose([Entry(figure(), 0)], palette) is None



class Refitted:
    """A schedule that builds nothing anew: every geometry held is refitted."""

    def frame(self, held):
        return list(held), []


def test_only_the_figures_whose_poses_were_written_since_the_last_frame_are_refitted(device):
    scene = device.create_ray_scene()
    palette = webgpuskin.SkinPalette(device)
    still, moving = Owner(), Owner()
    still_base = palette.place(still, np.stack([moved(1, 0), moved(1, 0)]), 1)
    moving_base = palette.place(moving, np.stack([moved(0, 1), moved(0, 1)]), 1)
    palette.flush()
    entries = [Entry(figure(), still_base + 1), Entry(figure(), moving_base + 1), Entry(figure(), 0)]
    rays = webgpurayfigures.FigureRays(device, scene)
    rays.schedule = Refitted()
    first = rays.pose(entries, palette)
    from OpenGLContext.render.device import RayPlacement  # noqa: PLC0415 the device module is imported by the fixture's skip
    scene.set([RayPlacement(geometry, np.eye(4, dtype=np.float32)) for geometry in first.geometries])
    assert not rays.pose(entries, palette).refitted, 'no pose was written'
    palette.place(moving, np.stack([moved(0, 3), moved(0, 3)]), 2)
    palette.flush()
    again = rays.pose(entries, palette)
    assert again.refitted == [first.geometries[1]]
    assert np.allclose(read_posed(device, again.geometries[1]), np.asarray(TRIANGLE) + (0, 3, 0))
    palette.note_written(np.array([still_base]))
    assert rays.pose(entries, palette).refitted == [first.geometries[0]], 'a compute pass that writes a range says so'


class Rebuilt:
    """A schedule that builds every geometry anew in every frame."""

    def frame(self, held):
        return [], list(held)


def test_a_figure_whose_pose_is_not_written_is_not_built_anew(device):
    scene = device.create_ray_scene()
    palette = webgpuskin.SkinPalette(device)
    still, moving = Owner(), Owner()
    still_base = palette.place(still, np.stack([moved(1, 0), moved(1, 0)]), 1)
    moving_base = palette.place(moving, np.stack([moved(0, 1), moved(0, 1)]), 1)
    palette.flush()
    entries = [Entry(figure(), still_base + 1), Entry(figure(), moving_base + 1)]
    rays = webgpurayfigures.FigureRays(device, scene)
    rays.schedule = Rebuilt()
    first = rays.pose(entries, palette)
    from OpenGLContext.render.device import RayPlacement  # noqa: PLC0415 the device module is imported by the fixture's skip
    scene.set([RayPlacement(geometry, np.eye(4, dtype=np.float32)) for geometry in first.geometries])
    assert not rays.pose(entries, palette).rebuilt, 'a still scene builds nothing, so it settles'
    palette.place(moving, np.stack([moved(0, 3), moved(0, 3)]), 2)
    palette.flush()
    assert rays.pose(entries, palette).rebuilt == [first.geometries[1]]
    assert not rays.pose(entries, palette).rebuilt, 'built over the pose it has'
    rays.schedule = Refitted()
    palette.place(moving, np.stack([moved(0, 2), moved(0, 2)]), 3)
    palette.flush()
    assert rays.pose(entries, palette).refitted == [first.geometries[1]]
    rays.schedule = Rebuilt()
    assert rays.pose(entries, palette).rebuilt == [first.geometries[1]], 'a refitted structure is built anew over its pose in its turn'


# -- in the frames of the pass -------------------------------------------------------------------------------------------------------

def _bars_on_a_floor():
    """Two skinned bars of their own in two poses, casting onto a floor under a sun whose map is fine enough to draw their shadows' edges."""
    from OpenGLContext.scenegraph import basenodes
    from tests.unit import webgpu_scenes as scenes

    bars = []
    for index, angle in enumerate((0.9, -0.6)):
        bar = scenes.skinned_bar([np.eye(4), scenes.bend(angle)])
        bar.castShadow = True
        bars.append(basenodes.Transform(translation=(-1.5 + 3.0 * index, -0.5, 0.0), scale=(0.5, 0.5, 0.5), children=[bar]))
    light = basenodes.DirectionalLight(direction=(0.4, -1, 0.2), intensity=1.5, shadowMapResolution=2048)
    return scenes.shadow_ground(*bars, light=light), bars


def _bar_shadows(traced_figures, bend_to=None, frames=4):
    """The pictures of the bars' shadows with figures in the ray scene or in maps, the second after the left bar is bent to ``bend_to``; the pass."""
    from OpenGLContext import renderoptions
    from OpenGLContext.passes.renderpass import webgpu_pass
    from OpenGLContext.testing.glcontext import vulkan_unavailable
    from OpenGLContext.testing.scenes import drawn_image, scene_context
    from tests.unit import webgpu_scenes as scenes

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    renderoptions.set_env('OPENGLCONTEXT_STORED_FIGURES', '1')
    children, bars = _bars_on_a_floor()
    pictures = []
    with scene_context(children, size=(160, 120), api='vulkan', software=True, ibl='off', shadowing={'method': 'rays', 'figures': traced_figures}, quality={'temporalAA': 'off'}) as context:
        if not context.windowsystem.device.ray_queries:
            pytest.skip('no ray queries')
        for _ in range(frames):
            picture = drawn_image(context)
        pictures.append(picture.astype(int))
        if bend_to is not None:
            bars[0].children[0].geometry.set_skin_matrices([np.eye(4), scenes.bend(bend_to)])
            for _ in range(frames):
                picture = drawn_image(context)
            pictures.append(picture.astype(int))
        passed = webgpu_pass(context)
        planned = passed.prepare(context)
        assert not context.windowsystem.device.messages
        return pictures, planned, passed


def test_figures_in_the_ray_scene_are_in_no_shadow_map_and_cast_where_their_pose_puts_them():
    traced, planned, passed = _bar_shadows(True, bend_to=-1.2)
    assert len(passed._store.posed_entries()) == 2
    assert not [each for each in planned.map_casters if each.skin is not None], 'the figures are traced, not drawn into maps'
    assert passed._ray_scene._figures is not None and not passed._ray_scene.figures_failed
    mapped, planned, _passed = _bar_shadows(False, bend_to=-1.2)
    assert len([each for each in planned.map_casters if each.skin is not None]) == 2
    for ray, cast in zip(traced, mapped, strict=True):
        assert (np.abs(ray - cast).max(axis=2) > 40).mean() < 0.003, 'a figure cast at rest is about 0.008 apart'
    assert (np.abs(traced[0] - traced[1]).max(axis=2) > 40).mean() > 0.01, 'the bar and its shadow moved'
