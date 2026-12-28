"""Ray scenes of the device interface on Vulkan: traced from a raster shader by ray query, with the validation layer watching."""
import gc
import weakref

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGL import vk  # noqa: E402 after the skip

from OpenGLContext.backends.vulkan import acceleration  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.acceleration import instance_records  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.device import VulkanDevice  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.shaders import translator_found  # noqa: E402 after the skip
from OpenGLContext.render.device import (  # noqa: E402 after the skip
    BindingKind, BindingLayout, BufferUsage, DeviceUnavailable, PipelineDescription, ShaderStages, SourceProgram,
    TextureFormat, TextureTableBinding, TextureUsage, VertexAttribute, VertexFormat, VertexLayout,
)
from OpenGLContext.render.rays import (  # noqa: E402 after the skip
    AccelerationBinding, JoinedRayGeometry, PosedRayGeometry, RayBlock, RayColumns, RayGeometry, RayPlacement,
)
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip

# A ray down -z through each pixel of an 8x8 target spanning -1 to 1: red where it meets a triangle, with the
# instance's data in green.
LOOKING = """
enable wgpu_ray_query;
@group(0) @binding(0) var scene: acceleration_structure;
@vertex fn place(@location(0) position: vec3<f32>) -> @builtin(position) vec4<f32> {
    return vec4<f32>(position, 1.0);
}
@fragment fn paint(@builtin(position) at: vec4<f32>) -> @location(0) vec4<f32> {
    let origin = vec3<f32>(at.x / 4.0 - 1.0, 1.0 - at.y / 4.0, 1.0);
    var query: ray_query;
    rayQueryInitialize(&query, scene, RayDesc(0u, 0xffu, 0.001, 10.0, origin, vec3<f32>(0.0, 0.0, -1.0)));
    while (rayQueryProceed(&query)) {}
    let found = rayQueryGetCommittedIntersection(&query);
    if (found.kind == RAY_QUERY_INTERSECTION_NONE) { return vec4<f32>(0.0, 0.0, 0.0, 1.0); }
    return vec4<f32>(1.0, f32(found.instance_custom_data) / 255.0, 0.0, 1.0);
}
"""

SQUARE = RayGeometry(
    np.array([(-0.4, -0.4, 0), (0.4, -0.4, 0), (0.4, 0.4, 0), (-0.4, 0.4, 0)], np.float32),
    np.array([(0, 1, 2), (0, 2, 3)], np.uint32))
CORNERS = np.array([(-1, -1, 0.5), (1, -1, 0.5), (1, 1, 0.5), (-1, 1, 0.5)], np.float32)
INDICES = np.array([0, 1, 2, 0, 2, 3], np.uint32)


def moved(x, y):
    """A row-vector transform that moves to (x, y)."""
    matrix = np.eye(4)
    matrix[3, :2] = (x, y)
    return matrix


@pytest.fixture(scope='module')
def shared(open_vulkan_device):
    if not translator_found():
        pytest.skip('no WGSL to SPIR-V translator (naga)')
    with open_vulkan_device(prefer='', validation=True, ray_queries=True) as device:
        yield device


@pytest.fixture
def device(shared):
    before = len(shared.messages)
    yield shared
    assert not shared.messages[before:], 'the validation layer reported errors'


def looked(device, scene, looking=LOOKING):
    """The picture of ``scene`` the rays of ``looking`` see."""
    pipeline = device.create_pipeline(PipelineDescription(
        program=SourceProgram.of(looking, vertex='place', fragment='paint'),
        vertex_layouts=(VertexLayout(12, (VertexAttribute(VertexFormat.FLOAT32X3, 0, 0),)),),
        bind_groups=((BindingLayout(0, BindingKind.ACCELERATION_STRUCTURE, ShaderStages.FRAGMENT),),),
        color_formats=(TextureFormat.RGBA8_UNORM,)))
    group = device.create_bind_group(pipeline, 0, [AccelerationBinding(0, scene)])
    color = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER)
    frame = device.begin_frame()
    with frame.render_pass(color) as pass_:
        pass_.set_pipeline(pipeline)
        pass_.set_bind_group(0, group)
        pass_.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=CORNERS))
        pass_.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=INDICES))
        pass_.draw_indexed(6)
    device.submit(frame)
    return device.read_texture(color)


def test_a_placed_triangle_is_found_with_its_data(device):
    scene = device.create_ray_scene()
    assert scene.set([RayPlacement(SQUARE, moved(-0.5, 0.5), data=7), RayPlacement(SQUARE, moved(0.5, -0.5), data=200)])
    picture = looked(device, scene)
    assert tuple(picture[1, 1]) == (255, 7, 0, 255)
    assert tuple(picture[6, 6]) == (255, 200, 0, 255)
    assert tuple(picture[1, 6]) == (0, 0, 0, 255)


def test_a_scene_is_built_again_only_when_it_changes(device):
    scene = device.create_ray_scene()
    placements = [RayPlacement(SQUARE, moved(-0.5, 0.5))]
    assert scene.set(placements)
    version = scene.version
    assert not scene.set([RayPlacement(SQUARE, moved(-0.5, 0.5))]) and scene.version == version
    scene.set([RayPlacement(SQUARE, moved(0.5, 0.5))])
    assert scene.version == version + 1
    assert looked(device, scene)[1, 6, 0] == 255


def test_a_scene_that_changes_within_its_room_is_built_in_place_and_one_that_outgrows_it_is_another_structure(device):
    scene = device.create_ray_scene()
    assert scene.set([RayPlacement(SQUARE, moved(-0.5, 0.5), data=7)])
    structure = scene.structure
    for x in (0.5, -0.25):
        assert not scene.set([RayPlacement(SQUARE, moved(x, -0.5), data=3)])
        assert scene.structure is structure
    assert tuple(looked(device, scene)[6, 2]) == (255, 3, 0, 255)
    many = [RayPlacement(SQUARE, moved(0.01 * number, 0.5), data=number) for number in range(200)]
    assert scene.set(many) and scene.structure is not structure
    assert tuple(looked(device, scene)[1, 4])[0] == 255


def test_a_fixed_block_and_the_placements_that_move_are_one_scene(device, monkeypatch):
    block = RayBlock([RayPlacement(SQUARE, moved(-0.5, 0.5), data=7), RayPlacement(SQUARE, moved(0.5, 0.5), data=8)])
    made = []
    original = acceleration.instance_records
    monkeypatch.setattr(acceleration, 'instance_records', lambda placed: made.append(len(placed)) or original(placed))
    scene = device.create_ray_scene()
    assert scene.set([RayPlacement(SQUARE, moved(0.5, -0.5), data=200)], fixed=block)
    picture = looked(device, scene)
    assert (tuple(picture[1, 1]), tuple(picture[1, 6]), tuple(picture[6, 6])) == ((255, 7, 0, 255), (255, 8, 0, 255), (255, 200, 0, 255))
    version = scene.version
    scene.set([RayPlacement(SQUARE, moved(-0.5, -0.5), data=9)], fixed=block)
    assert scene.version == version + 1
    picture = looked(device, scene)
    assert (tuple(picture[1, 1]), tuple(picture[6, 1]), tuple(picture[6, 6])) == ((255, 7, 0, 255), (255, 9, 0, 255), (0, 0, 0, 255))
    assert not scene.set([RayPlacement(SQUARE, moved(-0.5, -0.5), data=9)], fixed=block)
    assert made == [2, 1, 1, 1], 'the block is made into records once'
    one = device.create_ray_scene()
    one.set([*block.placements, RayPlacement(SQUARE, moved(-0.5, -0.5), data=9)])
    a, b = (np.frombuffer(each._signature, acceleration.INSTANCE) for each in (one, scene))
    assert np.array_equal(a['transform'], b['transform']) and np.array_equal(a['index_mask'], b['index_mask'])


def recorded(monkeypatch):
    """The number of placements each call of ``instance_records`` was given, recorded."""
    made = []
    original = acceleration.instance_records
    monkeypatch.setattr(acceleration, 'instance_records', lambda placed: made.append(len(placed)) or original(placed))
    return made


def held_instances(scene):
    """The instance records of ``scene`` as it was last set but for the structures they name, which are each scene's own, sorted."""
    records = np.frombuffer(scene._signature, acceleration.INSTANCE)
    return sorted((record['transform'].tobytes(), int(record['index_mask']), int(record['binding_flags'])) for record in records)


def test_an_extended_block_holds_its_parents_placements_but_those_removed_and_then_those_added():
    first, second, third = (RayPlacement(SQUARE, moved(x, 0.0)) for x in (0.0, 0.5, -0.5))
    parent = RayBlock([first, second])
    grown = parent.extended([third], [first])
    assert grown.placements == (second, third) and grown.parent() is parent
    assert (grown.added, grown.removed) == ((third,), (first,))
    assert RayBlock([first]).parent is None
    with pytest.raises(ValueError):
        parent.extended([], [third])


def test_an_extended_block_does_not_keep_its_parent():
    parent = RayBlock([RayPlacement(SQUARE, moved(0.0, 0.0))])
    grown = parent.extended([], parent.placements)
    del parent
    gc.collect()
    assert grown.parent() is None and grown.placements == ()


@pytest.mark.parametrize('count', [100, 1000])
def test_a_block_extended_from_the_one_a_scene_holds_is_placed_by_its_difference(device, monkeypatch, count):
    block = RayBlock([RayPlacement(SQUARE, moved(0.001 * number, 0.5), data=number) for number in range(count)])
    scene = device.create_ray_scene()
    scene.set([], fixed=block)
    made = recorded(monkeypatch)
    added = [RayPlacement(SQUARE, moved(-0.5, -0.5), data=count + 1), RayPlacement(SQUARE, moved(0.5, -0.5), data=count + 2)]
    grown = block.extended(added, block.placements[:3])
    scene.set([], fixed=grown)
    assert made == [2, 0], 'the two that arrived are made into records, and the frame has none of its own'
    whole = device.create_ray_scene()
    whole.set(grown.placements)
    assert held_instances(scene) == held_instances(whole)
    assert np.array_equal(looked(device, scene), looked(device, whole))


def test_a_block_extended_from_one_the_scene_does_not_hold_is_placed_whole(device, monkeypatch):
    first = RayBlock([RayPlacement(SQUARE, moved(-0.5, 0.5), data=1)])
    other = RayBlock([RayPlacement(SQUARE, moved(0.5, 0.5), data=2)])
    scene = device.create_ray_scene()
    scene.set([], fixed=other)
    made = recorded(monkeypatch)
    scene.set([], fixed=first.extended([RayPlacement(SQUARE, moved(0.5, -0.5), data=3)], ()))
    assert made == [2, 0]


def test_the_placements_of_a_block_left_for_want_of_time_are_the_only_ones_placed_again(device, monkeypatch):
    shapes = [RayGeometry(SQUARE.positions.copy(), SQUARE.indices.copy()) for _ in range(4)]
    block = RayBlock([RayPlacement(shape, moved(0.0, 0.0), data=number) for number, shape in enumerate(shapes)])
    scene = device.create_ray_scene()
    scene.build_seconds = 0.0
    scene.set([], fixed=block)
    assert scene.pending == 3
    made = recorded(monkeypatch)
    scene.set([], fixed=block)
    assert scene.pending == 2 and made == [1, 0]
    late = RayGeometry(SQUARE.positions.copy(), SQUARE.indices.copy())
    grown = block.extended([RayPlacement(late, moved(0.5, 0.5), data=9)], block.placements[3:])
    made.clear()
    scene.set([], fixed=grown)
    assert scene.pending == 1 and made == [1, 0], 'one of the two left and the one that arrived is made; the one that left is not'
    scene.build_seconds = None
    scene.set([], fixed=grown)
    assert scene.pending == 0
    whole = device.create_ray_scene()
    whole.set(grown.placements)
    assert held_instances(scene) == held_instances(whole)


def test_a_scene_is_built_ahead_of_the_next_frame_and_waits_for_nothing(device):
    device.wait_idle()
    submitted = device.timeline.submitted
    scene = device.create_ray_scene()
    scene.set([RayPlacement(SQUARE, moved(-0.5, 0.5))])
    scene.set([RayPlacement(SQUARE, moved(0.5, -0.5), data=3)])
    assert device.timeline.submitted == submitted
    assert tuple(looked(device, scene)[6, 6]) == (255, 3, 0, 255)


def test_an_instance_record_is_laid_out_as_vulkan_declares_it(device):
    transform = np.arange(16, dtype=np.float32).reshape(4, 4)
    placed = [(1234, transform, 0x123456, 0x2a), (99, np.eye(4), 0, 0xff)]
    expected = bytearray()
    for address, matrix, data, mask in placed:
        expected += bytes(memoryview(vk.VkAccelerationStructureInstanceKHR(
            transform=vk.VkTransformMatrixKHR(matrix=np.asarray(matrix, np.float32).T[:3]), instanceCustomIndex=data, mask=mask,
            flags=vk.VK_GEOMETRY_INSTANCE_TRIANGLE_FACING_CULL_DISABLE_BIT_KHR, accelerationStructureReference=address)))
    assert instance_records(placed).tobytes() == bytes(expected)


def test_an_empty_scene_has_nothing_to_find(device):
    scene = device.create_ray_scene()
    scene.set([])
    assert (looked(device, scene)[..., 0] == 0).all()


def test_a_device_with_ray_queries_off_makes_no_scene():
    reason = vulkan_unavailable()
    if reason:
        pytest.skip(reason)
    device = VulkanDevice.create(ray_tracing=False)
    try:
        assert not device.ray_queries
        with pytest.raises(DeviceUnavailable, match='traces no rays'):
            device.create_ray_scene()
    finally:
        device.close()


def test_a_scene_is_bound_after_it_is_set(device):
    scene = device.create_ray_scene()
    with pytest.raises(ValueError, match='after set'):
        looked(device, scene)


def test_columns_of_placements_are_one_scene_with_the_rest_and_move_by_writing_their_places(device):
    columns = RayColumns([SQUARE, SQUARE], masks=[0xff, 0xff], data=[7, 8])
    columns.place(np.stack([moved(-0.5, 0.5), moved(0.5, 0.5)]))
    scene = device.create_ray_scene()
    assert scene.set([RayPlacement(SQUARE, moved(0.5, -0.5), data=200)], moving=columns)
    picture = looked(device, scene)
    assert (tuple(picture[1, 1]), tuple(picture[1, 6]), tuple(picture[6, 6])) == ((255, 7, 0, 255), (255, 8, 0, 255), (255, 200, 0, 255))
    version = scene.version
    assert not scene.set([RayPlacement(SQUARE, moved(0.5, -0.5), data=200)], moving=columns) and scene.version == version
    assert columns.place(np.stack([moved(-0.5, -0.5), moved(0.5, 0.5)]))
    assert not scene.set([RayPlacement(SQUARE, moved(0.5, -0.5), data=200)], moving=columns), 'a move within the room is built in place'
    assert scene.version == version + 1
    picture = looked(device, scene)
    assert (tuple(picture[1, 1]), tuple(picture[6, 1]), tuple(picture[1, 6])) == ((0, 0, 0, 255), (255, 7, 0, 255), (255, 8, 0, 255))


def test_a_scene_set_from_columns_is_the_scene_set_from_the_placements_they_stand_for(device):
    placements = [RayPlacement(SQUARE, moved(0.1 * number, -0.2 * number), data=number, mask=1 + number % 3, masked=bool(number % 2)) for number in range(5)]
    columns = RayColumns([each.geometry for each in placements], [each.mask for each in placements], [each.data for each in placements],
                         [each.masked for each in placements])
    columns.place(np.stack([each.transform for each in placements]))
    one, other = device.create_ray_scene(), device.create_ray_scene()
    one.set(placements)
    other.set([], moving=columns)
    a, b = (np.frombuffer(each._signature, acceleration.INSTANCE) for each in (one, other))
    assert np.array_equal(a['transform'], b['transform']) and np.array_equal(a['index_mask'], b['index_mask'])
    assert np.array_equal(a['binding_flags'], b['binding_flags'])


def posed(scene, count=8, first=4):
    """A square whose positions a buffer of the scene holds from position ``first``, and the buffer."""
    buffer = scene.posed_buffer(count)
    return PosedRayGeometry(SQUARE.positions, SQUARE.indices, vertices=buffer, first=first), buffer


def pose(geometry, x, y):
    """Write the positions of the posed square ``geometry`` moved to (x, y), as a compute pass would."""
    geometry.vertices.write((SQUARE.positions + np.float32((x, y, 0))).astype(np.float32).tobytes(), geometry.first * 12)


def test_posed_geometry_is_met_where_its_buffer_puts_it_and_follows_the_buffer_when_refitted(device):
    scene = device.create_ray_scene()
    square, _buffer = posed(scene)
    pose(square, -0.5, 0.5)
    assert scene.set([RayPlacement(square, np.eye(4), data=5)])
    assert tuple(looked(device, scene)[1, 1]) == (255, 5, 0, 255)
    pose(square, 0.5, -0.5)
    scene.refit([square])
    version = scene.version
    assert not scene.set([RayPlacement(square, np.eye(4), data=5)]), 'a refit is built in place'
    assert scene.version == version + 1, 'the same placements over a refitted geometry are built again'
    picture = looked(device, scene)
    assert (tuple(picture[1, 1]), tuple(picture[6, 6])) == ((0, 0, 0, 255), (255, 5, 0, 255))
    pose(square, -0.5, -0.5)
    scene.refit([], rebuild=[square])
    scene.set([RayPlacement(square, moved(1.0, 0.0), data=6)])
    assert tuple(looked(device, scene)[6, 6]) == (255, 6, 0, 255), 'a rebuilt geometry is placed by its instance as any other'


def test_two_posed_geometries_share_a_buffer_and_are_refitted_together(device):
    scene = device.create_ray_scene()
    buffer = scene.posed_buffer(8)
    one = PosedRayGeometry(SQUARE.positions, SQUARE.indices, vertices=buffer, first=0)
    other = PosedRayGeometry(SQUARE.positions, SQUARE.indices, vertices=buffer, first=4)
    pose(one, -0.5, 0.5)
    pose(other, 0.5, 0.5)
    scene.set([RayPlacement(one, np.eye(4), data=1), RayPlacement(other, np.eye(4), data=2)])
    pose(one, -0.5, -0.5)
    pose(other, 0.5, -0.5)
    scene.refit([one, other])
    scene.set([RayPlacement(one, np.eye(4), data=1), RayPlacement(other, np.eye(4), data=2)])
    picture = looked(device, scene)
    assert (tuple(picture[6, 1]), tuple(picture[6, 6]), tuple(picture[1, 1])) == ((255, 1, 0, 255), (255, 2, 0, 255), (0, 0, 0, 255))


def test_a_posed_geometry_the_scene_has_not_placed_is_built_by_the_set_that_places_it(device):
    scene = device.create_ray_scene()
    square, _buffer = posed(scene)
    scene.refit([square])
    pose(square, 0.5, 0.5)
    scene.set([RayPlacement(square, np.eye(4), data=3)])
    assert tuple(looked(device, scene)[1, 6]) == (255, 3, 0, 255)


def test_a_posed_geometry_names_positions_its_buffer_holds(device):
    buffer = device.create_ray_scene().posed_buffer(5)
    with pytest.raises(ValueError, match='holds 5 positions'):
        PosedRayGeometry(SQUARE.positions, SQUARE.indices, vertices=buffer, first=2)
    with pytest.raises(ValueError, match='first position'):
        PosedRayGeometry(SQUARE.positions, SQUARE.indices, vertices=buffer, first=-1)


def test_columns_that_are_not_placed_yet_hold_every_placement_at_the_origin():
    columns = RayColumns([SQUARE], masks=[1], data=[2])
    assert np.array_equal(columns.transforms, np.eye(4, dtype=np.float32)[None])
    assert len(columns) == 1 and columns.version == 0
    assert not columns.place(np.eye(4)[None]), 'the places written are the places held'
    assert columns.place(moved(1, 2)[None]) and columns.version == 1


def test_the_data_and_mask_of_a_column_are_as_wide_as_a_placement_allows():
    with pytest.raises(ValueError, match='24 bits'):
        RayColumns([SQUARE], masks=[1], data=[1 << 24])
    with pytest.raises(ValueError, match='8 bits'):
        RayColumns([SQUARE], masks=[0x100], data=[0])
    with pytest.raises(ValueError, match='one mask, one datum'):
        RayColumns([SQUARE, SQUARE], masks=[1], data=[0, 0])


@pytest.mark.parametrize(('data', 'mask'), [(1 << 24, 255), (-1, 255), (0, 256), (0, -1)])
def test_an_instance_whose_index_or_mask_does_not_fit_its_bits_is_refused(data, mask):
    with pytest.raises(ValueError, match='24 bits'):
        instance_records([(0x1000, np.eye(4), data, mask)])


def test_the_largest_index_and_mask_are_kept_apart():
    records = instance_records([(0x1000, np.eye(4), (1 << 24) - 1, 255)])
    assert int(records['index_mask'][0]) == 0xFFFFFFFF
    assert int(instance_records([(0x1000, np.eye(4), 0, 1)])['index_mask'][0]) == 1 << 24



class _Clock:
    """A clock that moves only where the test moves it."""

    def __init__(self):
        self.now = 0.0

    def perf_counter(self):
        return self.now


class _LookupsTakeTime(weakref.WeakKeyDictionary):
    """The structures a scene holds, a lookup of which costs ``cost`` seconds on ``clock``: the Python work of placing a geometry that has its structure."""

    def __init__(self, clock, cost, held):
        super().__init__(held)
        self.clock, self.cost = clock, cost

    def get(self, key, default=None):
        self.clock.now += self.cost
        return super().get(key, default)


def test_the_time_to_build_structures_is_counted_from_the_first_one_built(device, monkeypatch):
    """The time that placing geometry already built takes does not use up the time allowed for building the rest."""
    clock = _Clock()
    monkeypatch.setattr(acceleration, 'time', clock)
    scene = device.create_ray_scene()
    scene.build_seconds = 0.003
    shapes = [RayGeometry(SQUARE.positions.copy(), SQUARE.indices.copy()) for _ in range(13)]
    scene.set([RayPlacement(shape, moved(0.0, 0.0)) for shape in shapes[:10]])
    assert scene.pending == 0
    scene._below = _LookupsTakeTime(clock, 0.001, scene._below)
    scene.set([RayPlacement(shape, moved(0.0, 0.0)) for shape in shapes])
    assert scene.pending == 0, 'the ten placements already built are 10 ms of work before the first structure is built, and 3 ms of building follow it'


# As LOOKING, with the index of the geometry of the structure met in blue.
LOOKING_AT_PARTS = LOOKING.replace('return vec4<f32>(1.0, f32(found.instance_custom_data) / 255.0, 0.0, 1.0);',
                                   'return vec4<f32>(1.0, f32(found.instance_custom_data) / 255.0, f32(found.geometry_index) / 255.0, 1.0);')


def square_at(x, y):
    """The square of SQUARE moved to (x, y) in its own frame."""
    return RayGeometry(SQUARE.positions + np.array((x, y, 0), np.float32), SQUARE.indices)


def test_a_joined_geometry_is_one_placement_whose_hits_say_which_part_they_met(device):
    joined = JoinedRayGeometry([square_at(-0.5, 0.5), square_at(0.5, 0.5), square_at(0.5, -0.5)])
    scene = device.create_ray_scene()
    scene.set([RayPlacement(joined, np.eye(4), data=7), RayPlacement(SQUARE, moved(-0.5, -0.5), data=200)])
    assert len(np.frombuffer(scene._signature, acceleration.INSTANCE)) == 2
    picture = looked(device, scene, LOOKING_AT_PARTS)
    assert [tuple(picture[at]) for at in ((1, 1), (1, 6), (6, 6), (6, 1))] == [(255, 7, 0, 255), (255, 7, 1, 255), (255, 7, 2, 255), (255, 200, 0, 255)]


def test_a_joined_geometry_is_placed_by_its_transform(device):
    joined = JoinedRayGeometry([square_at(-0.5, 0.0), square_at(0.5, 0.0)])
    columns = RayColumns([joined], masks=[0xff], data=[3])
    columns.place(np.stack([moved(0.0, 0.5)]))
    scene = device.create_ray_scene()
    scene.set([], moving=columns)
    picture = looked(device, scene, LOOKING_AT_PARTS)
    assert [tuple(picture[at]) for at in ((1, 1), (1, 6), (6, 1))] == [(255, 3, 0, 255), (255, 3, 1, 255), (0, 0, 0, 255)]


def test_the_structure_of_a_joined_geometry_is_made_ahead_of_placing_it(device):
    joined = JoinedRayGeometry([square_at(-0.5, 0.5), square_at(0.5, 0.5)])
    scene = device.create_ray_scene()
    assert not scene.built(joined)
    assert scene.prepare([joined]) == 0
    assert scene.built(joined)
    scene.set([RayPlacement(joined, np.eye(4))])
    assert looked(device, scene)[1, 6, 0] == 255


def test_structures_past_the_time_a_call_has_are_left_to_the_next(device):
    some = [JoinedRayGeometry([square_at(-0.5, 0.5), square_at(0.5, 0.5)]) for _ in range(3)]
    scene = device.create_ray_scene()
    scene.build_seconds = 0.0
    assert scene.prepare(some) == 2
    assert [scene.built(each) for each in some] == [True, False, False]
    assert scene.prepare(some) == 1


def grid(across=40, side=0.8):
    """A square of ``across`` by ``across`` quads centred on the origin: triangles enough for its structure to have room to give up."""
    line = np.linspace(-side / 2, side / 2, across + 1, dtype=np.float32)
    x, y = np.meshgrid(line, line)
    positions = np.stack([x, y, np.zeros_like(x)], -1).reshape(-1, 3)
    low = (np.arange(across)[:, None] * (across + 1) + np.arange(across)[None, :]).ravel()
    indices = np.concatenate([np.stack([low, low + 1, low + across + 2], 1), np.stack([low, low + across + 2, low + across + 1], 1)])
    return RayGeometry(positions, indices.astype(np.uint32))


def compacted(device, scene):
    """Ask for the sizes of what has been built, run what is waiting, and move the structures; how many moved."""
    assert scene.compact() == 0, 'no sizes have come back'
    device.wait_idle()
    return scene.compact()


def test_a_structure_is_moved_into_the_room_it_needs_once_its_build_has_run(device):
    mesh = grid()
    scene = device.create_ray_scene()
    scene.set([RayPlacement(mesh, moved(-0.5, 0.5), data=7)])
    built = scene._below[mesh].storage.size
    before, version, top = looked(device, scene), scene.version, scene.structure
    scene.compact()
    asked = scene._asked[0]
    device.wait_idle()
    wanted = int(asked.sizes()[0])
    assert 0 < wanted <= built
    assert scene.compact() == 1
    copy = scene._below[mesh]
    assert copy.storage.size == wanted
    assert scene._top.below == [copy]
    assert scene.version == version and scene.structure is top, 'the scene holds what it held'
    gc.collect()
    device.wait_idle()
    assert np.array_equal(looked(device, scene), before)
    assert compacted(device, scene) == 0, 'a structure is moved once'


def test_a_block_and_columns_placed_before_their_structures_moved_are_placed_at_the_new_ones(device):
    held, columned, joined = grid(), grid(), JoinedRayGeometry([square_at(0.5, -0.5), square_at(-0.5, -0.5)])
    block = RayBlock([RayPlacement(held, moved(-0.5, 0.5), data=7)])
    columns = RayColumns([columned], masks=[0xff], data=[8])
    columns.place(moved(0.5, 0.5)[None])
    own = [RayPlacement(joined, np.eye(4), data=3)]
    scene = device.create_ray_scene()
    scene.set(own, fixed=block, moving=columns)
    before, version = looked(device, scene), scene.version
    assert compacted(device, scene) == 3
    gc.collect()
    device.wait_idle()
    assert np.array_equal(looked(device, scene), before)
    assert not scene.set(own, fixed=block, moving=columns) and scene.version == version, 'what was kept of the block and the columns names the copies'
    columns.place(moved(0.5, 0.1)[None])
    scene.set(own, fixed=block, moving=columns)
    assert scene.version == version + 1
    assert looked(device, scene)[3, 6, 1] == 8


def test_posed_geometry_and_geometry_gone_before_its_size_came_back_are_left_where_they_are(device):
    scene = device.create_ray_scene()
    figure, buffer = posed(scene)
    pose(figure, -0.5, 0.5)
    passing = grid()
    scene.set([RayPlacement(figure, np.eye(4)), RayPlacement(passing, moved(0.5, 0.5))])
    assert scene.compact() == 0
    scene.set([RayPlacement(figure, np.eye(4))])
    del passing
    gc.collect()
    device.wait_idle()
    kept = scene._below[figure]
    assert scene.compact() == 0 and scene._below[figure] is kept


def test_what_names_a_structure_the_scene_outgrew_keeps_the_geometry_it_was_built_over(device):
    """A bind group made before the scene grew names the first structure, whose instances name the geometry by its address."""
    scene = device.create_ray_scene()
    passing = grid()
    scene.set([RayPlacement(passing, moved(0.5, 0.5))])
    looked(device, scene)
    scene._fresh.clear()  # the bottom levels to be compacted, which the scene lets go of once their sizes are known
    named, geometry = scene.structure, weakref.ref(scene._below[passing])
    scene.set([RayPlacement(SQUARE, moved(0.01 * number, 0.5), data=number) for number in range(200)])
    assert scene.structure is not named
    del passing
    looked(device, scene)
    device.wait_idle()
    gc.collect()
    assert geometry() is not None
    del named
    gc.collect()
    assert geometry() is None


def test_a_copy_of_a_group_made_for_its_texture_table_keeps_the_structure_it_names_when_the_scene_outgrows_it(device):
    if not device.texture_table_size:
        pytest.skip('%s indexes no table of textures' % (device.description,))
    scene = device.create_ray_scene()
    scene.set([RayPlacement(SQUARE, moved(0.5, 0.5))])
    pipeline = device.create_pipeline(PipelineDescription(
        program=SourceProgram.of(LOOKING, vertex='place', fragment='paint'),
        vertex_layouts=(VertexLayout(12, (VertexAttribute(VertexFormat.FLOAT32X3, 0, 0),)),),
        bind_groups=((BindingLayout(0, BindingKind.ACCELERATION_STRUCTURE, ShaderStages.FRAGMENT),
                      BindingLayout(1, BindingKind.TEXTURE_TABLE, ShaderStages.FRAGMENT, count=4)),),
        color_formats=(TextureFormat.RGBA8_UNORM,)))
    first, second = (device.create_texture(1, 1, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
                     for _ in range(2))
    group = device.create_bind_group(pipeline, 0, [AccelerationBinding(0, scene), TextureTableBinding(1, (first,))])
    frame = device.begin_frame()
    frame.hold(group)
    copy = device.update_texture_table(group, 1, {0: second})
    assert copy is not group
    device.submit(frame)
    structure = weakref.ref(scene.structure)
    scene.set([RayPlacement(SQUARE, moved(0.01 * number, 0.5)) for number in range(200)])
    del group, frame
    device.wait_idle()
    gc.collect()
    assert structure() is not None
    del copy
    gc.collect()
    assert structure() is None
