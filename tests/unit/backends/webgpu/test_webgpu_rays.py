"""What the rays of a frame meet (``passes/device/rayrecords.py``): hit records, hit vertices and the frame's ray scene."""
from types import MethodType, SimpleNamespace

import numpy as np
import pytest

from OpenGLContext.passes import pbrpass
from OpenGLContext.passes.device import materialextensions, rayrecords, framescene
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.texturemapping import TextureMapping, texture_mapping
from OpenGLContext.testing.glcontext import vulkan_unavailable

#: The six vectors of a record's factors and integers, then its six rows.
FACTORS, WORDS = 3, 3
#: The mask of a caster that does not glow, which the shadow rays toward every light meet, and the bits of its copy for the estimate rays.
CAST = rayrecords.CASTS | rayrecords.DARK_CASTS
THIN_CAST = rayrecords.THINNED_CASTS | rayrecords.THINNED_DARK_CASTS


def parts(record):
    assert len(record) == rayrecords.RECORD_BYTES
    factors = np.frombuffer(record, np.float32, FACTORS * 4).reshape(FACTORS, 4)
    words = np.frombuffer(record, np.uint32, WORDS * 4, FACTORS * 16).reshape(WORDS, 4)
    rows = np.frombuffer(record, np.float32, 24, (FACTORS + WORDS) * 16).reshape(6, 4)
    return factors, words, rows


def tail(maps=0, colours=False, **factors):
    found = dict(base_color=(0.5, 0.25, 0.125), emissive=(0.1, 0.2, 0.3), metallic=0.75, roughness=0.4)
    found.update(factors)
    return framescene.object_tail(found, 1.0, maps, colours)


def mapping(**factors):
    found = pbrpass._material_factors(PhysicalMaterial())
    found.update(factors)
    return framescene.mapping_bytes(texture_mapping(None, None),
                                    extension=materialextensions.pack_extension(found))


class Resources:
    """The maps of a draw, one object for the draws that read the same."""

    def __init__(self, textures):
        self.textures = textures


NO_MAPS = Resources((None,) * 6)


def material(maps=0, textures=None, block=None, **factors):
    return rayrecords.HitMaterial(tail(maps, **factors), block, NO_MAPS if textures is None else Resources(textures))


def test_a_record_holds_the_factors_and_where_the_mesh_starts():
    factors, words, rows = parts(rayrecords.hit_record(material(unlit=True), 11, 22, {}))
    assert factors[0, :3] == pytest.approx((0.5, 0.25, 0.125))
    assert factors[1] == pytest.approx((0.1, 0.2, 0.3, 0.75))
    assert factors[2, :3] == pytest.approx((0.4, 1.0, 0.0))
    assert list(words[0]) == [0, 0, 0, 0]
    assert list(words[1, :2]) == [11, 22]
    assert rows[0] == pytest.approx((1, 0, 0, 0))
    assert rows[1] == pytest.approx((0, 1, 0, 0))


def test_a_record_names_its_maps_by_their_places_in_the_table():
    _factors, words, _rows = parts(rayrecords.hit_record(material(), 0, 0, {0: 3, 2: 0}))
    assert list(words[0]) == [4, 0, 1, 0]


def test_a_map_is_read_through_its_transform_and_coordinate_set():
    codes = [0, 0, 0, 0]
    # The emissive map, channel 4: the second coordinate set through the first transform.
    codes[0] = (1 | (1 << 2)) << (5 * 4)
    transforms = np.zeros((4, 2, 3), np.float32)
    transforms[0] = [[2.0, 0.0, 0.5], [0.0, 3.0, 0.25]]
    block = framescene.mapping_bytes(TextureMapping.of(tuple(codes), transforms))
    _factors, words, rows = parts(rayrecords.hit_record(material(block=block), 0, 0, {}))
    assert list(words[2, :3]) == [0, 0, 1]
    assert rows[4] == pytest.approx((2.0, 0.0, 0.5, 0.0))
    assert rows[5] == pytest.approx((0.0, 3.0, 0.25, 0.0))


def test_specular_glossiness_is_no_metal_and_as_rough_as_it_is_not_glossy():
    factors, _words, _rows = parts(rayrecords.hit_record(
        material(block=mapping(flags=pbrpass.SPECULAR_GLOSSINESS_BIT)), 0, 0, {}))
    assert factors[1, 3] == 0.0
    assert factors[2, 0] == pytest.approx(0.6)


def test_only_the_maps_the_draw_samples_are_asked_for():
    textures = ('base', 'rough', 'normal', 'occlusion', 'glow', 'light')
    assert rayrecords.maps_of(material(maps=1 | 4 | 16, textures=textures)) == ['base', None, 'glow']
    assert rayrecords.maps_of(rayrecords.HitMaterial(tail(1), None, None)) == [None, None, None]


class Mesh:
    """What the pass's mesh gives the rays: the arrays it was made from."""

    def __init__(self, triangles=1, second=False):
        corners = np.array([(0, 0, 0), (1, 0, 0), (0, 1, 0)], np.float32)
        attributes = {'POSITION': np.tile(corners, (triangles, 1)),
                      'NORMAL': np.tile([(0, 0, 1)], (3 * triangles, 1)).astype(np.float32),
                      'TEXCOORD_0': np.tile(corners[:, :2], (triangles, 1))}
        if second:
            attributes['TEXCOORD_1'] = np.full((3 * triangles, 2), 0.5, np.float32)
        self.arrays = SimpleNamespace(attributes=attributes, indices=None)


def test_a_hit_vertex_holds_what_a_hit_interpolates():
    rows = rayrecords.hit_vertices(Mesh(second=True).arrays)
    assert rows.shape == (3, rayrecords.VERTEX_FLOATS)
    assert rows[1] == pytest.approx((1, 0, 0, 0, 0, 1, 1, 0, 1, 1, 1, 1, 0.5, 0.5))


@pytest.mark.parametrize('extras', [(), ('TEXCOORD_0',), ('COLOR_0',), ('COLOR_0', 'TEXCOORD_1'), ('TEXCOORD_0', 'COLOR_0', 'TEXCOORD_1')])
@pytest.mark.parametrize('colour_floats', [3, 4])
def test_a_hit_vertex_made_from_the_arrays_is_the_one_made_from_their_packed_vertices(extras, colour_floats):
    rng = np.random.default_rng(len(extras) * 7 + colour_floats)
    count = 12
    attributes = {'POSITION': rng.normal(size=(count, 3)).astype(np.float32), 'NORMAL': rng.normal(size=(count, 3)).astype(np.float32)}
    for name in extras:
        attributes[name] = rng.random(size=(count, colour_floats if name == 'COLOR_0' else 2)).astype(np.float32)
    arrays = SimpleNamespace(attributes=attributes, indices=None)
    packed = framescene.vertex_data(arrays)
    assert np.array_equal(rayrecords.hit_vertices(arrays), rayrecords.hit_vertices(arrays, packed))


@pytest.fixture(scope='module')
def device():
    pytest.importorskip('OpenGL.vk')
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    from OpenGLContext.backends.vulkan.device import VulkanDevice
    made = VulkanDevice.create('software', validation=True)
    if not made.ray_queries:
        made.close()
        pytest.skip('no ray queries')
    yield made
    made.close()
    assert not made.messages


def texture(device):
    from OpenGLContext.render.device import TextureFormat, TextureUsage
    return device.create_texture(1, 1, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST)


def frame_rays(device, **options):
    """Rays that make every structure in the frame that asks for it: these tests count frames, and the build budget counts milliseconds.

    The tests of the budget set :attr:`~OpenGLContext.render.rays.RayScene.build_seconds` themselves, or have :meth:`loading` set it.
    """
    made = rayrecords.FrameRays(device, **options)
    made.scene.build_seconds = None
    return made


@pytest.fixture
def rays(device):
    return frame_rays(device, white=texture(device))


def place(x):
    matrix = np.eye(4)
    matrix[3, 0] = x
    return matrix


def test_a_still_scene_is_placed_once_and_makes_no_record_again(rays, monkeypatch):
    mesh, shown = Mesh(), material()
    seen = [(mesh, place(x), shown) for x in range(3)]
    rays.update([(mesh, place(0))], seen)
    serial, records = rays.serial, rays.records
    made = []
    monkeypatch.setattr(rayrecords, 'hit_record', lambda *given: made.append(given))
    rays.update([(mesh, place(0))], list(seen))
    assert (rays.serial, rays.records, made) == (serial, records, [])


def fixed_of(token, mesh, shown, xs, calls):
    def casters():
        calls.append('casters')
        return [(mesh, place(x)) for x in xs]

    def seen():
        calls.append('seen')
        return [(mesh, place(x), shown) for x in xs]

    return rayrecords.Fixed(token, casters, seen)


def test_placements_given_as_fixed_are_made_once_while_their_token_is_the_same(rays):
    mesh, shown, calls = Mesh(), material(), []
    rays.update([], [], fixed_of(1, mesh, shown, (0, 1), calls))
    serial, version = rays.serial, rays.version
    rays.update([], [], fixed_of(1, mesh, shown, (0, 1), calls))
    assert calls == ['casters', 'seen'] and rays.serial == serial and rays.version == version
    rays.update([], [], fixed_of(2, mesh, shown, (0, 1, 2), calls))
    assert calls == ['casters', 'seen'] * 2 and rays.version > version


def test_fixed_placements_are_placed_with_what_a_frame_adds_to_them(rays):
    mesh, shown, calls = Mesh(), material(), []
    other = Mesh(triangles=2)
    rays.update([(other, place(5))], [(other, place(5), shown)], fixed_of(1, mesh, shown, (0,), calls))
    both = rays._placed
    assert sorted(mask for mask, _data in both.values()) == [CAST | rayrecords.SEEN] * 2
    rays.update([], [], fixed_of(1, mesh, shown, (0,), calls))
    assert len(rays._placed) == 1


def test_fixed_placements_that_settled_are_not_visited_again_while_the_frame_adds_the_same(rays, monkeypatch):
    # Every placement is made by the first update: a cold device would otherwise defer some past the third.
    monkeypatch.setattr(rays.scene, 'build_seconds', 1e9)
    mesh, shown, calls = Mesh(), material(), []
    other = Mesh(triangles=2)
    extra = ([(other, place(50))], [(other, place(50), shown)])
    rays.update(*extra, fixed_of(1, mesh, shown, range(40), calls))
    rays.update(*extra, fixed_of(1, mesh, shown, range(40), calls))
    serial, records = rays.serial, rays.records
    visits = []
    slot = rayrecords._HitRecords.slot
    monkeypatch.setattr(rayrecords._HitRecords, 'slot', lambda self, entry: visits.append(entry) or slot(self, entry))
    rays.update(*extra, fixed_of(1, mesh, shown, range(40), calls))
    assert visits == [] and (rays.serial, rays.records) == (serial, records)


def test_fixed_placements_that_settled_are_placed_again_when_what_the_frame_adds_changes(rays):
    mesh, shown, calls = Mesh(), material(), []
    other = Mesh(triangles=2)
    rays.update([(other, place(50))], [(other, place(50), shown)], fixed_of(1, mesh, shown, range(4), calls))
    rays.update([(other, place(50))], [(other, place(50), shown)], fixed_of(1, mesh, shown, range(4), calls))
    version = rays.version
    rays.update([(other, place(60))], [(other, place(60), shown)], fixed_of(1, mesh, shown, range(4), calls))
    assert rays.version > version and len(rays._placed) == 5
    rays.update([], [], fixed_of(1, mesh, shown, range(4), calls))
    assert len(rays._placed) == 4


def test_a_frame_that_moves_a_few_placements_makes_only_those_placements_again(rays, monkeypatch):
    monkeypatch.setattr(rays.scene, 'build_seconds', 1e9)
    mesh, shown, calls = Mesh(), material(), []
    other = Mesh(triangles=2)
    for x in (50, 50):
        rays.update([(other, place(x))], [(other, place(x), shown)], fixed_of(1, mesh, shown, range(40), calls))
    made, handed = [], []
    real, put = rayrecords.RayPlacement, rays.scene.set
    monkeypatch.setattr(rayrecords, 'RayPlacement', lambda *given, **named: made.append(1) or real(*given, **named))
    monkeypatch.setattr(rays.scene, 'set', lambda placements, fixed=None: handed.append((len(placements), None if fixed is None else len(fixed))) or put(placements, fixed))
    serial, version, asked = rays.serial, rays.version, []
    holds = rayrecords._HitRecords.holds
    monkeypatch.setattr(rayrecords._HitRecords, 'holds', lambda self, entry: asked.append(entry) or holds(self, entry))
    for x in (60, 70, 80):
        rays.update([(other, place(x))], [(other, place(x), shown)], fixed_of(1, mesh, shown, range(40), calls))
    assert made == [1, 1, 1] and handed == [(1, 40)] * 3 and rays.version == version + 3 and rays.serial == serial
    assert len(asked) == 3, 'a record is asked for the placement of the frame alone'
    assert len(rays._placed) == 41


def test_geometry_past_the_frames_build_time_is_placed_by_the_frames_after(rays, monkeypatch):
    monkeypatch.setattr(rays.scene, 'build_seconds', 0.0)
    meshes = [Mesh() for _ in range(4)]
    seen = [(mesh, place(number), material()) for number, mesh in enumerate(meshes)]
    rays.update([], seen)
    assert rays.scene.pending == 3
    rebuilt = 0
    while rays.scene.pending and rebuilt < 6:
        rays.update([], list(seen))
        rebuilt += 1
    assert rays.scene.pending == 0 and rebuilt == 3
    serial = rays.serial
    rays.update([], list(seen))
    assert rays.serial == serial


def test_meshes_past_the_frames_new_vertices_are_shown_by_the_frames_after(rays, monkeypatch):
    monkeypatch.setattr(rayrecords, 'NEW_VERTICES', 3)
    meshes = [Mesh() for _ in range(4)]
    seen = [(mesh, place(number), material()) for number, mesh in enumerate(meshes)]
    waiting = []
    for _ in range(5):
        rays.update([], list(seen))
        waiting.append(rays.waiting)
    assert waiting == [3, 2, 1, 0, 0]
    assert len(rays._placed) == 4


def test_fixed_placements_left_out_for_want_of_room_are_asked_for_again(rays, monkeypatch):
    monkeypatch.setattr(rayrecords, 'NEW_VERTICES', 3)
    meshes, shown, calls = [Mesh() for _ in range(3)], material(), []

    def fixed():
        return rayrecords.Fixed(1, lambda: [], lambda: calls.append(1) or [(mesh, place(number), shown) for number, mesh in enumerate(meshes)])

    for _ in range(4):
        rays.update([], [], fixed())
    assert rays.waiting == 0 and len(calls) == 3 and len(rays._placed) == 3


def test_what_moves_is_placed_again(rays):
    mesh, shown = Mesh(), material()
    rays.update([], [(mesh, place(0), shown)])
    version, records = rays.version, rays.records
    rays.update([], [(mesh, place(1), shown)])
    assert rays.version > version
    assert rays.records is records


def test_only_the_record_that_is_new_is_made(rays, monkeypatch):
    mesh, first = Mesh(), material()
    rays.update([], [(mesh, place(0), first)])
    made = []
    real = rayrecords.hit_record
    monkeypatch.setattr(rayrecords, 'hit_record', lambda *given: made.append(given) or real(*given))
    second = material(metallic=0.1)
    rays.update([], [(mesh, place(0), first), (mesh, place(1), second)])
    assert [given[0] for given in made] == [second]


def held(rays, record):
    """The vertices and indices the hit record in slot ``record`` names, as the buffers hold them, and where they start."""
    words = np.frombuffer(rays.records.read(rayrecords.RECORD_BYTES, record * rayrecords.RECORD_BYTES), np.uint32, 4, 64)
    return int(words[0]), int(words[1])


def vertex_at(rays, first):
    size = rayrecords.VERTEX_FLOATS * 4
    return np.frombuffer(rays.vertices.read(size, first * size), np.float32)


def test_a_mesh_that_arrives_is_added_to_the_buffers_as_they_are(rays):
    first, second = Mesh(), Mesh(triangles=2)
    rays.update([], [(first, place(0), material())])
    vertices, indices, records = rays.vertices, rays.indices, rays.records
    rays.update([], [(first, place(0), material()), (second, place(1), material())])
    assert (rays.vertices, rays.indices, rays.records) == (vertices, indices, records)
    assert held(rays, 0) == (0, 0) and held(rays, 1) == (3, 3)
    assert np.array_equal(vertex_at(rays, 3 + 1), rayrecords.hit_vertices(second.arrays)[1])


def test_meshes_that_are_gone_give_their_room_to_those_that_arrive(rays, monkeypatch):
    import gc

    monkeypatch.setattr(rayrecords, 'VERTEX_ROOM', 9)
    monkeypatch.setattr(rayrecords, 'INDEX_ROOM', 9)
    kept = Mesh()
    rays.update([], [(kept, place(0), material())])
    vertices = rays.vertices
    for number in range(8):
        passing = Mesh()
        rays.update([], [(kept, place(0), material()), (passing, place(number + 1), material())])
        del passing
        gc.collect()
    assert rays.vertices is vertices
    assert held(rays, 0) == (0, 0)


def test_buffers_too_small_for_what_arrives_are_made_larger_and_keep_what_they_hold_where_it_is(rays, monkeypatch):
    monkeypatch.setattr(rayrecords, 'VERTEX_ROOM', 4)
    monkeypatch.setattr(rayrecords, 'RECORD_ROOM', 1)
    first, second = Mesh(), Mesh(triangles=2)
    rays.update([], [(first, place(0), material())])
    vertices, serial = rays.vertices, rays.serial
    start, index = held(rays, 0)
    rays.update([], [(second, place(1), material()), (first, place(0), material())])
    assert rays.vertices is not vertices and rays.serial > serial
    assert held(rays, 0) == (start, index)
    for record, mesh in ((0, first), (1, second)):
        at, _first_index = held(rays, record)
        assert np.array_equal(vertex_at(rays, at + 1), rayrecords.hit_vertices(mesh.arrays)[1])


def test_buffers_with_room_in_pieces_too_short_for_what_arrives_are_made_again_compact(rays, monkeypatch):
    import gc

    monkeypatch.setattr(rayrecords, 'VERTEX_ROOM', 9)
    monkeypatch.setattr(rayrecords, 'INDEX_ROOM', 9)
    a, b, c = Mesh(), Mesh(), Mesh()
    rays.update([], [(each, place(number), material()) for number, each in enumerate((a, b, c))])
    vertices, room = rays.vertices, rays._meshes._vertex_ranges.capacity
    del a, c
    gc.collect()
    big = Mesh(triangles=3)
    rays.update([], [(b, place(1), material()), (big, place(3), material())])
    assert rays.vertices is not vertices
    assert room <= rays._meshes._vertex_ranges.capacity < 2 * room
    for mesh in (b, big):
        start = rays._meshes.starts[mesh][0]
        assert np.array_equal(vertex_at(rays, start + 2), rayrecords.hit_vertices(mesh.arrays)[2])


def test_buffers_that_grow_for_one_kind_of_room_are_made_again_where_the_other_has_it_only_in_pieces(device, monkeypatch):
    import gc

    monkeypatch.setattr(rayrecords, 'VERTEX_ROOM', 9)
    monkeypatch.setattr(rayrecords, 'INDEX_ROOM', 9)
    class Sized:
        def __init__(self, vertices, indices):
            self.sizes = (vertices, indices)

    def read(mesh):
        vertices, indices = mesh.sizes
        return np.zeros((vertices, rayrecords.VERTEX_FLOATS), np.float32), np.zeros(indices, np.uint32)

    meshes = rayrecords._HitMeshes(device)
    held = [Sized(2, 4) for _ in range(4)]
    meshes.place(held, read)
    kept = [held[1], held[3]]
    del held
    gc.collect()
    # The vertices have 8 units free in all, the indices 16 in ranges no longer than 8.
    arriving = Sized(9, 9)
    meshes.place([*kept, arriving], read)
    assert arriving in meshes.starts and all(each in meshes.starts for each in kept)
    vertex, index = meshes.starts[arriving]
    assert vertex + 9 <= meshes._vertex_ranges.capacity and index + 9 <= meshes._index_ranges.capacity


def small_device(rays, monkeypatch, vertices):
    """Have the device of ``rays`` take buffers of ``vertices`` hit vertices at most; its buffers are made for 3 at first."""
    monkeypatch.setattr(rayrecords, 'VERTEX_ROOM', 3)
    monkeypatch.setattr(rayrecords, 'INDEX_ROOM', 3)
    monkeypatch.setattr(rays.device, 'storage_limit', vertices * 4 * rayrecords.VERTEX_FLOATS + 8)


def test_buffers_are_made_no_larger_than_the_device_takes(rays, monkeypatch, caplog):
    small_device(rays, monkeypatch, 7)
    meshes = [Mesh() for _ in range(3)]
    for count in (1, 2, 3, 3):
        rays.update([], [(each, place(number), material()) for number, each in enumerate(meshes[:count])])
        assert rays.vertices.size <= rays.device.storage_limit
    assert [each in rays._meshes.starts for each in meshes] == [True, True, False]
    assert not rays.waiting
    assert caplog.text.count('7 vertices') == 1
    monkeypatch.setattr(rayrecords, 'STALE', 0)
    for _ in range(3):
        rays.update([], [(meshes[2], place(2), material())])
    assert meshes[2] in rays._meshes.starts


def test_meshes_not_placed_for_a_while_give_their_room_before_the_buffers_grow(rays, monkeypatch):
    monkeypatch.setattr(rayrecords, 'VERTEX_ROOM', 9)
    monkeypatch.setattr(rayrecords, 'INDEX_ROOM', 9)
    monkeypatch.setattr(rayrecords, 'STALE', 0)
    first = [Mesh() for _ in range(3)]
    rays.update([], [(each, place(number), material()) for number, each in enumerate(first)])
    vertices = rays.vertices
    arriving = [Mesh() for _ in range(2)]
    rays.update([], [(each, place(number), material()) for number, each in enumerate(arriving)])
    assert rays.vertices is vertices
    assert not any(each in rays._meshes.starts for each in first)
    assert not any(rays._held.holds((each, *material())) for each in first)
    for each in arriving:
        start, _index = rays._meshes.starts[each]
        assert np.array_equal(vertex_at(rays, start + 1), rayrecords.hit_vertices(each.arrays)[1])
    assert all(each not in rays._vertices for each in first)


def test_a_mesh_whose_room_was_taken_counts_as_arriving_when_it_is_placed_again(rays, monkeypatch):
    monkeypatch.setattr(rayrecords, 'VERTEX_ROOM', 9)
    monkeypatch.setattr(rayrecords, 'INDEX_ROOM', 9)
    monkeypatch.setattr(rayrecords, 'STALE', 0)
    first = [Mesh() for _ in range(3)]
    rays.update([], [(each, place(number), material()) for number, each in enumerate(first)])
    assert all(each in rays._arrivals for each in first)
    arriving = [Mesh() for _ in range(2)]
    rays.update([], [(each, place(number), material()) for number, each in enumerate(arriving)])
    assert not any(each in rays._meshes.starts for each in first)
    assert not any(each in rays._arrivals for each in first)


def count_hit_vertices(monkeypatch):
    """The arrays :func:`rayrecords.hit_vertices` is called with from here on."""
    made = []
    inner = rayrecords.hit_vertices

    def counted(arrays, *more):
        made.append(arrays)
        return inner(arrays, *more)

    monkeypatch.setattr(rayrecords, 'hit_vertices', counted)
    return made


def test_a_mesh_whose_room_was_taken_is_written_again_without_its_vertices_being_made_again(rays, monkeypatch):
    monkeypatch.setattr(rayrecords, 'VERTEX_ROOM', 9)
    monkeypatch.setattr(rayrecords, 'INDEX_ROOM', 9)
    monkeypatch.setattr(rayrecords, 'STALE', 0)
    first = [Mesh() for _ in range(3)]
    shown = [(each, place(number), material()) for number, each in enumerate(first)]
    rays.update([], shown)
    rays.update([], [(Mesh(), place(number), material()) for number in range(2)])
    assert not any(each in rays._meshes.starts for each in first)
    made = count_hit_vertices(monkeypatch)
    rays.update([], shown)
    assert not made
    for each in first:
        start, _index = rays._meshes.starts[each]
        assert np.array_equal(vertex_at(rays, start + 1), rayrecords.hit_vertices(each.arrays)[1])


def test_the_vertices_kept_of_meshes_whose_room_was_taken_are_bounded(rays, monkeypatch):
    monkeypatch.setattr(rayrecords, 'VERTEX_ROOM', 9)
    monkeypatch.setattr(rayrecords, 'INDEX_ROOM', 9)
    monkeypatch.setattr(rayrecords, 'STALE', 0)
    of_one_mesh = 3 * 4 * rayrecords.VERTEX_FLOATS
    monkeypatch.setattr(rayrecords, 'SPARE_BYTES', of_one_mesh)
    first = [Mesh() for _ in range(3)]
    shown = [(each, place(number), material()) for number, each in enumerate(first)]
    rays.update([], shown)
    rays.update([], [(Mesh(), place(number), material()) for number in range(2)])
    assert rays._spare.bytes == of_one_mesh
    made = count_hit_vertices(monkeypatch)
    rays.update([], shown)
    assert len(made) == 2


def test_the_vertices_kept_of_a_mesh_go_with_the_mesh():
    import gc

    spare = rayrecords._SpareRows()
    kept, gone = Mesh(), Mesh()
    spare.keep(kept, np.zeros(4, np.float32))
    spare.keep(gone, np.zeros(8, np.float32))
    assert spare.bytes == 48
    del gone
    gc.collect()
    assert spare.bytes == 16
    assert spare.take(kept) is not None
    assert spare.take(kept) is None
    assert spare.bytes == 0


def test_meshes_placed_in_the_frame_are_not_given_up_for_those_that_arrive(rays, monkeypatch):
    monkeypatch.setattr(rayrecords, 'VERTEX_ROOM', 9)
    monkeypatch.setattr(rayrecords, 'INDEX_ROOM', 9)
    monkeypatch.setattr(rayrecords, 'STALE', 0)
    kept = [Mesh() for _ in range(3)]
    rays.update([], [(each, place(number), material()) for number, each in enumerate(kept)])
    arriving = [Mesh() for _ in range(3)]
    rays.update([], [(each, place(number), material()) for number, each in enumerate([*kept, *arriving])])
    assert all(each in rays._meshes.starts for each in [*kept, *arriving])


def test_the_same_placements_in_another_order_build_nothing(rays):
    one, other = Mesh(), Mesh(triangles=2)
    seen = [(one, place(0), material()), (other, place(1), material())]
    rays.update([(one, seen[0][1])], seen)
    serial = rays.serial
    rays.update([(one, seen[0][1])], seen[::-1])
    assert rays.serial == serial


def test_casters_alone_make_no_records(rays):
    rays.update([(Mesh(), place(0))])
    assert rays.serial == 1 and rays.records is None


def test_a_mesh_with_no_triangles_is_not_placed(rays):
    empty = type('Empty', (), {'arrays': None})()
    rays.update([(empty, place(0))], [(empty, place(0), material())])
    assert rays.geometry(empty) is None


def test_maps_beyond_what_the_table_holds_are_left_out(device, rays, monkeypatch, caplog):
    monkeypatch.setattr(rayrecords, 'HIT_TEXTURES', 2)
    mesh = Mesh()
    one = material(maps=1, textures=(texture(device),) + (None,) * 5)
    two = material(maps=1, textures=(texture(device),) + (None,) * 5, metallic=0.1)
    rays.update([], [(mesh, place(0), one), (mesh, place(1), two)])
    assert len(rays.textures) == 2 and rays.overflowed
    assert 'beyond' in caplog.text


def test_records_past_their_room_are_written_again_in_a_larger_buffer(rays, monkeypatch):
    monkeypatch.setattr(rayrecords, 'RECORD_ROOM', 1)
    mesh = Mesh()
    rays.update([], [(mesh, place(0), material())])
    records = rays.records
    rays.update([], [(mesh, place(x), material(metallic=0.1 * x)) for x in range(4)])
    assert rays.records is not records and rays.records.size == 8 * rayrecords.RECORD_BYTES
    for record in range(4):
        factors = np.frombuffer(rays.records.read(16, record * rayrecords.RECORD_BYTES + 16), np.float32)
        assert factors[3] == pytest.approx(0.1 * record)


def masked(cutoff=0.5, maps=1, textures=('base',) + (None,) * 5, alpha=1.0, vertex_colours=False):
    """A material whose base colour map is cut out at ``cutoff``, its base colour factor's alpha ``alpha``."""
    found = dict(base_color=(1.0, 1.0, 1.0), emissive=(0.0, 0.0, 0.0), metallic=0.0, roughness=0.5)
    return rayrecords.HitMaterial(framescene.object_tail(found, alpha, maps, vertex_colours, alpha_cutoff=cutoff), None, Resources(textures))


def test_a_masked_material_names_its_cutoff_in_its_record():
    _factors, words, _rows = parts(rayrecords.hit_record(masked(0.5), 0, 0, {0: 1}))
    assert words[2, 3] == 1 + 127
    _factors, words, _rows = parts(rayrecords.hit_record(masked(1.0), 0, 0, {0: 1}))
    assert words[2, 3] == 255


def test_a_material_that_is_not_masked_names_no_cutoff():
    _factors, words, _rows = parts(rayrecords.hit_record(material(maps=1, textures=('base',) + (None,) * 5), 0, 0, {0: 1}))
    assert words[2, 3] == 0


def test_a_cutoff_with_no_base_colour_map_is_opaque():
    assert rayrecords.cutoff_of(masked(0.5, maps=0)) == 0.0
    _factors, words, _rows = parts(rayrecords.hit_record(masked(0.5, maps=0), 0, 0, {}))
    assert words[2, 3] == 0
    assert rayrecords.cutoff_of(masked(0.5)) == pytest.approx(0.5)


def test_the_cutoff_a_ray_applies_is_the_materials_over_the_alpha_factor():
    assert rayrecords.cutoff_of(masked(0.5, alpha=0.8)) == pytest.approx(0.625)
    _factors, words, _rows = parts(rayrecords.hit_record(masked(0.5, alpha=0.8), 0, 0, {0: 1}))
    assert words[2, 3] == 1 + int(round(0.625 * 254.0))


def test_a_cutoff_over_the_alpha_factor_of_a_material_with_no_map_keeps_nothing():
    assert rayrecords.cutoff_of(masked(0.5, maps=0, alpha=0.3)) > 1.0
    _factors, words, _rows = parts(rayrecords.hit_record(masked(0.5, maps=0, alpha=0.3), 0, 0, {}))
    assert words[2, 3] == 256
    assert rayrecords.cutoff_of(masked(0.5, alpha=0.0)) > 1.0


def test_a_material_with_vertex_colours_and_no_map_is_tested_by_their_alpha():
    assert rayrecords.cutoff_of(masked(0.5, maps=0, vertex_colours=True)) == pytest.approx(0.5)
    _factors, words, _rows = parts(rayrecords.hit_record(masked(0.5, maps=0, vertex_colours=True), 0, 0, {}))
    assert words[2, 3] == 128


def test_a_map_the_table_has_no_room_for_is_read_as_opaque_where_the_rest_of_the_alpha_is():
    assert rayrecords.cutoff_of(masked(0.5), mapped=False) == 0.0
    assert rayrecords.cutoff_of(masked(0.5, alpha=0.3), mapped=False) > 1.0


def test_a_map_the_table_has_no_room_for_leaves_the_material_opaque():
    _factors, words, _rows = parts(rayrecords.hit_record(masked(0.5), 0, 0, {}))
    assert words[2, 3] == 0


def test_a_caster_that_is_masked_is_placed_with_a_record_and_tested(rays, device):
    mesh = Mesh()
    rays.update([(mesh, place(0), masked(0.5, textures=(texture(device),) + (None,) * 5)), (mesh, place(1))])
    assert sorted(mask for mask, _data in rays._placed.values()) == [CAST, CAST | rayrecords.TESTED]
    assert rays.records is not None and rays.textures[1:] and [each.masked for each in rays._placements.values() if each.mask & rayrecords.TESTED] == [True]


def test_a_caster_that_is_opaque_to_rays_has_no_record(rays):
    mesh = Mesh()
    rays.update([(mesh, place(0), material())])
    assert [mask for mask, _data in rays._placed.values()] == [CAST] and rays.records is None


def test_a_glowing_caster_is_met_by_the_rays_toward_every_light_but_those_of_glowing_shapes(rays):
    glowing, plain = Mesh(), Mesh(triangles=2)
    rays.update([(glowing, place(0), None, True), (plain, place(1), None, False)])
    assert masks_of(rays) == sorted([(rayrecords.CASTS | rayrecords.THINNED_CASTS, False, 1), (CAST | THIN_CAST, False, 2)])


def test_a_glowing_caster_that_moves_is_met_by_the_rays_toward_every_light_but_those_of_glowing_shapes(rays):
    glowing, plain = Mesh(), Mesh(triangles=2)
    entries = [rayrecords.MovedEntry(glowing, True, None, None, glows=True), rayrecords.MovedEntry(plain, True, None, None)]
    rays.update([], None, moving=rayrecords.Moved(1, lambda: entries, lambda: np.stack([place(0), place(1)])))
    columns = rays._moved.columns
    found = sorted(zip((int(mask) for mask in columns.masks), (len(each.indices) for each in columns.geometries), strict=True))
    assert found == [(rayrecords.CASTS | rayrecords.THINNED_CASTS, 1), (CAST | THIN_CAST, 2)]


def test_a_glowing_caster_is_not_joined_with_those_that_do_not_glow(rays):
    meshes = [Mesh(triangles=number + 1) for number in range(3)]
    fixed = rayrecords.Fixed(1, lambda: [(mesh, place(0), None, number == 0) for number, mesh in enumerate(meshes)], lambda: [])
    for _ in range(4):
        rays.update([], [], fixed)
    found = sorted((int(each['index_mask']) >> 24, len(getattr(placement.geometry, 'parts', ())))
                   for each, placement in zip(instances(rays), rays._placed_block.placements, strict=True))
    assert found == [(rayrecords.CASTS | rayrecords.THINNED_CASTS, 0), (CAST | THIN_CAST, 2)]


def test_a_masked_caster_that_reflections_show_is_placed_once_with_the_record_of_what_is_seen(rays, device):
    mesh = Mesh()
    shown = masked(0.5, textures=(texture(device),) + (None,) * 5)
    rays.update([(mesh, place(0), shown)], [(mesh, place(0), shown)])
    assert [mask for mask, _data in rays._placed.values()] == [CAST | rayrecords.TESTED | rayrecords.SEEN]
    assert len(rays._held._slots) == 1


def test_an_instance_of_a_layer_is_placed_as_its_shader_places_it():
    """``instance_place`` of vegetation.slang: scaled, turned about +Y by the yaw, moved to the base point; then the node's own matrix."""
    from OpenGLContext.passes.device import vegetationdrawer

    rows = np.array([(1.0, 0.0, 2.0, np.pi / 2, 2.0, 1.0), (0.0, 3.0, 0.0, 0.0, 1.5, 0.0)], np.float32)
    path = np.eye(4)
    path[3, 0] = 10.0
    worlds = vegetationdrawer.instance_worlds(rows, path)
    corner = np.array([1.0, 0.0, 0.0, 1.0])
    assert corner @ worlds[0] == pytest.approx((11.0, 0.0, 0.0, 1.0), abs=1e-5)
    assert np.array([0.0, 2.0, 0.0, 1.0]) @ worlds[1] == pytest.approx((10.0, 6.0, 0.0, 1.0), abs=1e-5)


def test_a_masked_caster_is_placed_as_opaque_where_the_alpha_test_is_off(device):
    rays = frame_rays(device, white=texture(device), alpha_tests=False)
    mesh = Mesh()
    shown = masked(0.5, textures=(texture(device),) + (None,) * 5)
    rays.update([(mesh, place(0), shown)], [(mesh, place(1), shown)])
    assert sorted(mask for mask, _data in rays._placed.values()) == sorted([CAST, rayrecords.SEEN])
    assert not any(each.masked for each in rays._placements.values())


def card_mesh(cards):
    """A mesh of ``cards`` squares of two triangles each, side by side."""
    triangles = []
    corners = np.zeros((4 * cards, 3), np.float32)
    for card in range(cards):
        corners[4 * card:4 * card + 4] = [(card, 0, 0), (card + 0.5, 0, 0), (card + 0.5, 1, 0), (card, 1, 0)]
        triangles += [(4 * card, 4 * card + 1, 4 * card + 2), (4 * card, 4 * card + 2, 4 * card + 3)]
    return rayrecords.RayGeometry(corners, np.array(triangles, np.uint32))


def test_a_thinned_geometry_keeps_a_share_of_its_cards_and_numbers_its_triangles_as_before():
    geometry = card_mesh(2000)
    thin = rayrecords.thinned(geometry, 0.25)
    assert len(thin.indices) == len(geometry.indices)
    alive = thin.indices[:, 0] != thin.indices[:, 1]
    assert alive.mean() == pytest.approx(0.25, abs=0.03)
    # both triangles of a card are kept or dropped together, and a kept one is as it was
    assert (alive[0::2] == alive[1::2]).all()
    assert (thin.indices[alive] == geometry.indices[alive]).all()
    assert (thin.indices[~alive][:, 1] == thin.indices[~alive][:, 0]).all() and (thin.indices[~alive][:, 2] == thin.indices[~alive][:, 0]).all()


def test_the_cards_a_smaller_share_keeps_are_among_those_a_larger_one_keeps():
    geometry = card_mesh(500)
    small = rayrecords.thinned(geometry, 0.2).indices[:, 0] != rayrecords.thinned(geometry, 0.2).indices[:, 1]
    large = rayrecords.thinned(geometry, 0.6).indices[:, 0] != rayrecords.thinned(geometry, 0.6).indices[:, 1]
    assert (small <= large).all()


def alpha_picture(opaque_share, size=32):
    """RGBA texels, the first rows of the picture opaque for the share, the rest clear."""
    rows = np.zeros((size, size, 4), np.uint8)
    rows[: int(round(size * opaque_share)), :, 3] = 255
    return rows


def test_the_coverage_of_a_masked_material_is_the_share_of_its_texels_its_cutoff_keeps(device):
    from OpenGLContext.passes.device.texturestage import picture_texture

    kept = picture_texture(device, [alpha_picture(0.25)], False)
    soft = alpha_picture(0.0)
    soft[..., 3] = 100
    dim = picture_texture(device, [soft], False)
    assert rayrecords.coverage_of(masked(0.5, textures=(kept,) + (None,) * 5)) == pytest.approx(0.25)
    assert rayrecords.coverage_of(masked(0.2, textures=(dim,) + (None,) * 5)) == pytest.approx(1.0)
    assert rayrecords.coverage_of(masked(0.5, textures=(dim,) + (None,) * 5)) == pytest.approx(0.0)


def test_the_coverage_of_a_picture_that_is_opaque_everywhere_is_not_counted(device):
    from OpenGLContext.passes.device.texturestage import picture_texture

    solid = picture_texture(device, [alpha_picture(1.0)], False)
    assert rayrecords.coverage_of(masked(0.5, textures=(solid,) + (None,) * 5)) is None


@pytest.fixture
def thinning(device):
    return frame_rays(device, white=texture(device), alpha_thinned=True)


def masks_of(rays):
    return sorted((each.mask, each.masked, len(each.geometry.indices)) for each in rays._placements.values())


def test_a_masked_caster_is_placed_beside_a_thinned_copy_that_the_estimate_rays_meet(thinning, device):
    from OpenGLContext.passes.device.texturestage import picture_texture

    leaf = picture_texture(device, [alpha_picture(0.5)], False)
    cards = card_mesh(40)
    mesh = Mesh()
    mesh.arrays = SimpleNamespace(attributes={'POSITION': cards.positions, 'NORMAL': np.zeros_like(cards.positions), 'TEXCOORD_0': cards.positions[:, :2]},
                                  indices=cards.indices)
    thinning.update([(mesh, place(0), masked(0.5, textures=(leaf,) + (None,) * 5)), (Mesh(), place(1))])
    found = masks_of(thinning)
    assert found == sorted([
        (CAST | rayrecords.TESTED, True, 80), (THIN_CAST, False, 80),
        (CAST | THIN_CAST, False, 1)]), found


def test_a_masked_caster_whose_picture_is_nearly_all_opaque_is_placed_again_whole_and_opaque(thinning, device):
    from OpenGLContext.passes.device.texturestage import picture_texture

    leaf = picture_texture(device, [alpha_picture(63 / 64, size=64)], False)
    thinning.update([(Mesh(), place(0), masked(0.5, textures=(leaf,) + (None,) * 5))])
    again = sorted((each.mask, each.masked) for each in thinning._placements.values())
    assert again == sorted([(CAST | rayrecords.TESTED, True), (THIN_CAST, False)])
    assert len({id(each.geometry) for each in thinning._placements.values()}) == 1


def test_a_masked_caster_whose_picture_is_nearly_all_clear_has_no_copy_for_the_estimate_rays(thinning, device):
    from OpenGLContext.passes.device.texturestage import picture_texture

    leaf = picture_texture(device, [alpha_picture(0.0)], False)
    thinning.update([(Mesh(), place(0), masked(0.5, textures=(leaf,) + (None,) * 5))])
    assert masks_of(thinning) == [(CAST | rayrecords.TESTED, True, 1)]


def test_masked_placements_are_not_thinned_where_the_mode_is_exact(rays, device):
    from OpenGLContext.passes.device.texturestage import picture_texture

    leaf = picture_texture(device, [alpha_picture(0.5)], False)
    rays.update([(Mesh(), place(0), masked(0.5, textures=(leaf,) + (None,) * 5))])
    assert masks_of(rays) == [(CAST | rayrecords.TESTED | THIN_CAST, True, 1)]


def kept_cards(rays):
    """The triangles of the thinned copy the scene places that still have area, in ``rays``'s placements."""
    copies = [each for each in rays._placements.values() if not each.masked and each.mask == THIN_CAST]
    assert len(copies) == 1
    indices = copies[0].geometry.indices
    return int((indices[:, 0] != indices[:, 1]).sum())


def test_the_copy_of_a_masked_mesh_follows_its_material_texture_and_cutoff(thinning, device):
    from OpenGLContext.passes.device.texturestage import picture_texture

    cards = card_mesh(400)
    mesh = Mesh()
    mesh.arrays = SimpleNamespace(attributes={'POSITION': cards.positions, 'NORMAL': np.zeros_like(cards.positions), 'TEXCOORD_0': cards.positions[:, :2]},
                                  indices=cards.indices)
    half = picture_texture(device, [alpha_picture(0.5)], False)
    quarter = picture_texture(device, [alpha_picture(0.25)], False)
    thinning.update([(mesh, place(0), masked(0.5, textures=(half,) + (None,) * 5))])
    wide = kept_cards(thinning)
    assert wide == pytest.approx(0.5 * 800, abs=60)
    thinning.update([(mesh, place(0), masked(0.5, textures=(quarter,) + (None,) * 5))])
    assert kept_cards(thinning) == pytest.approx(0.25 * 800, abs=60)


def moved_of(token, entries, spots, calls=None):
    """``entries`` are ``(mesh, casts, cast material, seen material)``, ``spots`` their x now; the places are asked of ``spots``."""
    def made():
        if calls is not None:
            calls.append('entries')
        return [rayrecords.MovedEntry(*each) for each in entries]

    def where():
        if calls is not None:
            calls.append('places')
        return np.stack([place(x) for x in spots])

    return rayrecords.Moved(token, made, where)


def instances(rays):
    return np.frombuffer(rays.scene._signature, webgpurays_instance())


def webgpurays_instance():
    from OpenGLContext.backends.vulkan import acceleration
    return acceleration.INSTANCE


def test_placements_that_move_are_placed_from_columns_and_make_the_scene_the_placements_they_stand_for_make(rays, monkeypatch):
    monkeypatch.setattr(rays.scene, 'build_seconds', 1e9)
    mesh, other, shown = Mesh(), Mesh(triangles=2), material()
    entries = [(mesh, True, None, shown), (other, True, None, shown), (mesh, False, None, shown)]
    spots = [1.0, 2.0, 3.0]
    rays.update([], [], moving=moved_of(1, entries, spots))
    rays.update([], [], moving=moved_of(1, entries, spots))
    columns = instances(rays)
    assert len(columns) == 3
    assert [float(each[3]) for each in columns['transform'][:, 0]] == spots
    alone = frame_rays(rays.device, white=texture(rays.device))
    alone.scene.build_seconds = 1e9
    wanted = [(mesh, place(1.0)), (other, place(2.0))]
    seen = [(mesh, place(1.0), shown), (other, place(2.0), shown), (mesh, place(3.0), shown)]
    alone.update(wanted, seen)
    alone.update(wanted, seen)
    flat = instances(alone)
    assert sorted(flat['index_mask'] >> 24) == sorted(columns['index_mask'] >> 24), 'the masks are the placements\''
    assert sorted(float(each[3]) for each in flat['transform'][:, 0]) == spots


def test_a_frame_whose_moving_set_is_the_same_asks_for_its_entries_once_and_for_its_places_each_frame(rays, monkeypatch):
    monkeypatch.setattr(rays.scene, 'build_seconds', 1e9)
    mesh, shown, calls = Mesh(), material(), []
    entries = [(mesh, True, None, shown)] * 4
    for step in range(5):
        rays.update([], [], moving=moved_of(7, entries, [step + each for each in range(4)], calls))
    assert calls.count('entries') == 1 and calls.count('places') == 5
    assert [float(each[3]) for each in instances(rays)['transform'][:, 0]] == [4.0, 5.0, 6.0, 7.0]
    rays.update([], [], moving=moved_of(8, entries[:2], [0.0, 1.0], calls))
    assert calls.count('entries') == 2 and len(instances(rays)) == 2


def test_a_frame_that_moves_placements_of_columns_makes_no_object_for_any_of_them(rays, monkeypatch):
    monkeypatch.setattr(rays.scene, 'build_seconds', 1e9)
    mesh, shown = Mesh(), material()
    entries = [(mesh, True, None, shown)] * 40
    rays.update([], [], moving=moved_of(1, entries, range(40)))
    rays.update([], [], moving=moved_of(1, entries, range(40)))
    made, looked = [], []
    real = rayrecords.RayPlacement
    monkeypatch.setattr(rayrecords, 'RayPlacement', lambda *given, **named: made.append(1) or real(*given, **named))
    geometry = rays.geometry
    monkeypatch.setattr(rays, 'geometry', lambda each: looked.append(each) or geometry(each))
    version = rays.version
    for step in range(1, 4):
        rays.update([], [], moving=moved_of(1, entries, [x + 0.5 * step for x in range(40)]))
    assert made == [] and looked == [], 'each frame writes the places from an array'
    assert rays.version == version + 3


def test_columns_of_moving_placements_are_not_made_again_while_nothing_moves(rays, monkeypatch):
    monkeypatch.setattr(rays.scene, 'build_seconds', 1e9)
    mesh, shown = Mesh(), material()
    entries = [(mesh, True, None, shown)] * 4
    rays.update([], [], moving=moved_of(1, entries, range(4)))
    version, serial = rays.version, rays.serial
    rays.update([], [], moving=moved_of(1, entries, range(4)))
    assert (rays.version, rays.serial) == (version, serial)


def test_the_moving_set_that_loses_its_last_entry_leaves_the_scene(rays, monkeypatch):
    monkeypatch.setattr(rays.scene, 'build_seconds', 1e9)
    mesh, shown = Mesh(), material()
    rays.update([], [], moving=moved_of(1, [(mesh, True, None, shown)], [0.0]))
    assert len(instances(rays)) == 1
    rays.update([], [], moving=None)
    assert len(instances(rays)) == 0


def test_one_mesh_with_two_masked_materials_has_a_thinned_copy_for_each(thinning, device):
    """The share a thinned copy keeps is that of the material of its own placement, not of the material noted last for the mesh."""
    from OpenGLContext.passes.device.texturestage import picture_texture

    cards = card_mesh(400)
    mesh = Mesh()
    mesh.arrays = SimpleNamespace(attributes={'POSITION': cards.positions, 'NORMAL': np.zeros_like(cards.positions), 'TEXCOORD_0': cards.positions[:, :2]},
                                  indices=cards.indices)
    half = picture_texture(device, [alpha_picture(0.5)], False)
    quarter = picture_texture(device, [alpha_picture(0.25)], False)
    thinning.update([(mesh, place(0), masked(0.5, textures=(half,) + (None,) * 5)), (mesh, place(1), masked(0.5, textures=(quarter,) + (None,) * 5))])
    copies = [each for each in thinning._placements.values() if not each.masked and each.mask == THIN_CAST]
    kept = sorted(int((each.geometry.indices[:, 0] != each.geometry.indices[:, 1]).sum()) for each in copies)
    assert len(copies) == 2
    assert kept == [pytest.approx(0.25 * 800, abs=60), pytest.approx(0.5 * 800, abs=60)]


def test_the_vertices_a_ray_hit_reads_are_made_ready_once_a_frame_wants_records(device, monkeypatch):
    """A frame that traces shadows alone reads no hit vertices, so a mesh made ready for it carries none."""
    from OpenGLContext.passes.device import readahead

    monkeypatch.setattr(readahead, 'hit_rows_wanted', False)
    alone = frame_rays(device, white=texture(device))
    alone.update([(Mesh(), place(0))])
    assert readahead.hit_rows_wanted is False
    alone.update([], [(Mesh(), place(1), material())])
    assert readahead.hit_rows_wanted is True


def posed_of(rays, mesh):
    """A posed geometry of ``mesh``'s triangles in a buffer of the scene, its positions those at rest."""
    from OpenGLContext.render.rays import PosedRayGeometry
    geometry = rays.geometry(mesh)
    buffer = rays.scene.posed_buffer(len(geometry.positions))
    buffer.write(geometry.positions.tobytes())
    return PosedRayGeometry(geometry.positions, geometry.indices, vertices=buffer)


def test_a_posed_figure_is_placed_as_a_caster_of_its_posed_geometry_that_reflections_do_not_show(rays, monkeypatch):
    monkeypatch.setattr(rays.scene, 'build_seconds', 1e9)
    mesh, figure, shown = Mesh(), Mesh(), material()
    posed = posed_of(rays, figure)
    entries = [(mesh, True, None, shown), (figure, True, None, shown, posed)]
    rays.update([], [], moving=moved_of(1, entries, [1.0, 2.0]))
    found = instances(rays)
    assert len(found) == 2
    masks = (found['index_mask'] >> 24).tolist()
    assert masks[1] == CAST | THIN_CAST
    assert masks[0] & rayrecords.SEEN
    assert posed in rays.scene._below and rays.geometry(figure) not in rays.scene._below, 'the posed triangles are placed in place of those at rest'


def test_a_frame_that_refits_posed_figures_builds_the_scene_again_where_nothing_moved(rays, monkeypatch):
    monkeypatch.setattr(rays.scene, 'build_seconds', 1e9)
    figure = Mesh()
    posed = posed_of(rays, figure)
    entries = [(figure, True, None, None, posed)]
    rays.update([], None, moving=moved_of(1, entries, [1.0]))
    version = rays.version
    rays.update([], None, moving=moved_of(1, entries, [1.0]))
    assert rays.version == version, 'nothing refitted, nothing built'
    refits = []
    real = rays.scene.refit
    monkeypatch.setattr(rays.scene, 'refit', lambda *given: refits.append(given) or real(*given))
    rays.update([], None, moving=moved_of(1, entries, [1.0]), refit=([posed], []))
    assert refits == [([posed], [])]
    assert rays.version == version + 1


def test_a_masked_posed_figure_is_tested_by_the_record_of_its_mesh_and_has_no_thinned_copy(thinning, device):
    thinning.scene.build_seconds = 1e9
    figure = Mesh()
    posed = posed_of(thinning, figure)
    cutout = masked(0.5, textures=(texture(device),) + (None,) * 5)
    thinning.update([], None, moving=moved_of(1, [(figure, True, cutout, None, posed)], [0.0]))
    found = instances(thinning)
    assert len(found) == 1, 'no thinned copy'
    assert (int(found['index_mask'][0]) >> 24) & rayrecords.TESTED
    assert thinning._held.holds((figure, *cutout))


class _Context:
    """What a pass tells a context at the end of a frame."""

    preparing = None

    def noteConvergence(self, frames):
        self.converging = frames

    def notePreparing(self, shapes):
        self.preparing = shapes

    def triggerRedraw(self, delay):
        self.redraws = getattr(self, 'redraws', 0) + 1


def _frame_ends(unbuilt, pending, waiting=0):
    """What a context is told as a frame ends with ``unbuilt`` shapes left over, ``pending`` structures of the ray scene (None: no ray scene) not made
    and ``waiting`` meshes it has not taken in."""
    from OpenGLContext.passes.device.rayscene import RayScene
    from OpenGLContext.passes.firstload import FirstLoad
    from OpenGLContext.passes.device.devicepass import DevicePass
    scene = RayScene()
    if pending is not None:
        scene.made = SimpleNamespace(scene=SimpleNamespace(pending=pending), waiting=waiting)
    stand_in = SimpleNamespace(screen=SimpleNamespace(converging=lambda: 0), shapes=SimpleNamespace(unbuilt=unbuilt), _levels=SimpleNamespace(warming=0), _ray_scene=scene, environment=SimpleNamespace(grid=None), _first_load=FirstLoad())
    stand_in.unmade = MethodType(DevicePass.unmade, stand_in)
    context = _Context()
    DevicePass.ask_for_convergence(stand_in, context)
    return context


@pytest.mark.parametrize('unbuilt, pending, waiting, preparing', [(0, 0, 0, 0), (0, 12, 0, 12), (3, 0, 0, 3), (3, 12, 0, 15), (0, None, 0, 0), (0, 0, 5, 5)])
def test_a_frame_whose_ray_scene_still_has_structures_to_build_is_still_preparing(unbuilt, pending, waiting, preparing):
    context = _frame_ends(unbuilt, pending, waiting)
    assert context.preparing == preparing
    assert getattr(context, 'redraws', 0) == (1 if pending or waiting else 0), 'the frame that builds the rest is drawn'


def test_the_ray_scene_builds_in_longer_slices_while_the_pass_is_loading(rays):
    """The frames before the pass has drawn what it was given spend the loading slice on structures, as they do on statics."""
    rays.drained = True
    rays.loading(False)
    assert rays.scene.build_seconds == rayrecords.BUILD_SECONDS
    rays.loading(True)
    assert rays.scene.build_seconds == rayrecords.LOADING_BUILD_SECONDS > rayrecords.BUILD_SECONDS


def test_the_loading_slice_lasts_until_every_structure_has_been_made_once_and_not_for_a_world_that_streams_in(rays):
    """Tiles that keep arriving each frame are built in ordinary slices after the first load has drained."""
    rays.loading(False)
    assert rays.scene.build_seconds == rayrecords.LOADING_BUILD_SECONDS, 'the first load, before anything has been made'
    rays.update([(Mesh(), place(1))])
    assert rays.drained and not rays.scene.pending
    for tile in range(3):
        rays.loading(False)
        assert rays.scene.build_seconds == rayrecords.BUILD_SECONDS
        rays.update([(Mesh(), place(1)), *[(Mesh(), place(2 + number)) for number in range(tile + 1)]])
        assert rays.drained


# -- placements joined into one structure -------------------------------------


def records_of(rays, placement):
    """``(first vertex, first index)`` that the record of each part of the joined ``placement`` names."""
    return [held(rays, placement.data + number) for number in range(len(placement.geometry.parts))]


def starts_of(rays, meshes, placement):
    """Where the buffers hold the mesh of each part of the joined ``placement``."""
    by_geometry = {rays.geometry(mesh): mesh for mesh in meshes}
    return [rays._meshes.starts[by_geometry[part]] for part in placement.geometry.parts]


def meshes_at_one_place(count=3):
    return [Mesh(triangles=number + 1) for number in range(count)], [material(metallic=0.1 * number) for number in range(count)]


def still(token, meshes, shown, at=0):
    return rayrecords.Fixed(token, lambda: [(mesh, place(at)) for mesh in meshes],
                            lambda: [(mesh, place(at), each) for mesh, each in zip(meshes, shown)])


def test_fixed_placements_at_one_transform_are_traced_as_one_structure_a_frame_after_they_are_placed(rays):
    meshes, shown = meshes_at_one_place()
    rays.update([], [], still(1, meshes, shown))
    assert len(instances(rays)) == 3
    for _ in range(3):
        rays.update([], [], still(1, meshes, shown))
    assert len(instances(rays)) == 1
    [placement] = rays._placed_block.placements
    assert records_of(rays, placement) == starts_of(rays, meshes, placement)
    metallic = [np.frombuffer(rays.records.read(16, (placement.data + number) * rayrecords.RECORD_BYTES + 16), np.float32)[3] for number in range(3)]
    order = [[rays.geometry(mesh) for mesh in meshes].index(part) for part in placement.geometry.parts]
    assert metallic == pytest.approx([0.1 * number for number in order])


def test_a_frame_after_the_join_builds_nothing(rays):
    meshes, shown = meshes_at_one_place()
    for _ in range(4):
        rays.update([], [], still(1, meshes, shown))
    serial, version = rays.serial, rays.version
    for _ in range(3):
        rays.update([], [], still(1, meshes, shown))
    assert (rays.serial, rays.version) == (serial, version)


def test_rays_told_not_to_join_trace_each_placement(device):
    rays = frame_rays(device, white=texture(device), joined=False)
    meshes, shown = meshes_at_one_place()
    for _ in range(4):
        rays.update([], [], still(1, meshes, shown))
    assert len(instances(rays)) == 3


def test_what_a_frame_adds_of_its_own_is_placed_by_itself(rays):
    meshes, shown = meshes_at_one_place()
    added = Mesh(triangles=5)
    for _ in range(4):
        rays.update([], [(added, place(0), material())], still(1, meshes, shown))
    assert len(instances(rays)) == 2


def test_a_fixed_set_that_gains_a_mesh_keeps_every_mesh_traced_while_the_new_structure_is_made(rays):
    meshes, shown = meshes_at_one_place()
    for _ in range(4):
        rays.update([], [], still(1, meshes, shown))
    more, with_more = [*meshes, Mesh(triangles=7)], [*shown, material(metallic=0.9)]
    rays.update([], [], still(2, more, with_more))
    assert len(instances(rays)) == 4 and rays.scene.pending == 0
    for _ in range(4):
        rays.update([], [], still(2, more, with_more))
    [placement] = rays._placed_block.placements
    assert len(placement.geometry.parts) == 4 and records_of(rays, placement) == starts_of(rays, more, placement)


def test_a_join_whose_records_have_no_room_waits_for_a_larger_buffer(rays, monkeypatch):
    monkeypatch.setattr(rayrecords, 'RECORD_ROOM', 1)
    monkeypatch.setattr(rayrecords, 'RECORD_SPARE', 1)
    meshes, shown = meshes_at_one_place()
    for _ in range(8):
        rays.update([], [], still(1, meshes, shown))
    [placement] = rays._placed_block.placements
    assert records_of(rays, placement) == starts_of(rays, meshes, placement)
    assert rays.records.size >= 6 * rayrecords.RECORD_BYTES


def moving_pairs(meshes, shown, places, token=1):
    """Each of ``places`` holds an entry of every mesh: ``places`` is a list of x, one for each entry."""
    entries = [rayrecords.MovedEntry(mesh, True, None, each) for _ in range(len(places) // len(meshes)) for mesh, each in zip(meshes, shown)]
    return rayrecords.Moved(token, lambda: entries, lambda: np.stack([place(x) for x in places]))


def test_moving_placements_that_move_together_are_one_instance_each(rays):
    meshes, shown = meshes_at_one_place()
    for _ in range(4):
        rays.update([], [], moving=moving_pairs(meshes, shown, [1, 1, 1, 5, 5, 5]))
    found = instances(rays)
    assert len(found) == 2
    rays.update([], [], moving=moving_pairs(meshes, shown, [2, 2, 2, 6, 6, 6]))
    found = instances(rays)
    assert len(found) == 2 and sorted(found['transform'][:, 0, 3].tolist()) == [2.0, 6.0]
    columns = rays._moved.columns
    for data, joined in zip(columns.data, columns.geometries):
        placement = rayrecords.RayPlacement(joined, np.eye(4), data=int(data))
        assert records_of(rays, placement) == starts_of(rays, meshes, placement)


def test_moving_placements_that_part_are_traced_where_each_of_them_is(rays):
    meshes, shown = meshes_at_one_place()
    for _ in range(4):
        rays.update([], [], moving=moving_pairs(meshes, shown, [1, 1, 1]))
    assert len(instances(rays)) == 1
    rays.update([], [], moving=moving_pairs(meshes, shown, [1, 1, 3]))
    found = instances(rays)
    assert sorted(found['transform'][:, 0, 3].tolist()) == [1.0, 1.0, 3.0]
    for _ in range(4):
        rays.update([], [], moving=moving_pairs(meshes, shown, [1, 1, 3]))
    # the two that stayed together are joined again; the one that left is not joined with them when it comes back
    assert len(instances(rays)) == 2
    for _ in range(4):
        rays.update([], [], moving=moving_pairs(meshes, shown, [1, 1, 1]))
    assert len(instances(rays)) == 2


def gathers_in(rays, monkeypatch):
    """The calls of ``rays._gather``, recorded."""
    calls = []
    inner = rays._gather

    def counted(*arguments, **keywords):
        calls.append(1)
        return inner(*arguments, **keywords)

    monkeypatch.setattr(rays, '_gather', counted)
    return calls


def settled_places(rays, moving):
    """The x of each instance of ``rays`` after four frames of ``moving``."""
    for _ in range(4):
        rays.update([], [], moving=moving)
    return sorted(instances(rays)['transform'][:, 0, 3].tolist())


def test_a_moving_set_made_again_asks_only_the_entries_it_has_not_seen(rays, monkeypatch):
    meshes, shown = meshes_at_one_place()
    for _ in range(4):
        rays.update([], [], moving=moving_pairs(meshes, shown, [1, 1, 1, 5, 5, 5]))
    calls = gathers_in(rays, monkeypatch)
    # Each update asks once for the frame's own placements.
    rays.update([], [], moving=moving_pairs(meshes, shown, [1, 1, 1, 5, 5, 5], token=2))
    assert len(calls) == 1
    extra = rayrecords.MovedEntry(Mesh(triangles=9), True, None, material(metallic=0.7))
    entries = [*moving_pairs(meshes, shown, [1, 1, 1, 5, 5, 5]).entries(), extra]
    places = [1, 1, 1, 5, 5, 5, 9]
    calls.clear()
    rays.update([], [], moving=rayrecords.Moved(3, lambda: entries, lambda: np.stack([place(x) for x in places])))
    assert len(calls) == 2


def test_a_moving_set_made_again_places_what_a_set_made_at_once_places(rays):
    meshes, shown = meshes_at_one_place()
    settled_places(rays, moving_pairs(meshes, shown, [1, 1, 1, 5, 5, 5], token=1))
    again = settled_places(rays, moving_pairs(meshes, shown, [2, 2, 2, 6, 6, 6, 7, 7, 7], token=2))
    alone = frame_rays(rays.device, white=texture(rays.device))
    alone.scene.build_seconds = 1e9
    assert again == settled_places(alone, moving_pairs(meshes, shown, [2, 2, 2, 6, 6, 6, 7, 7, 7], token=2))
    assert again == [2.0, 6.0, 7.0]


def test_a_moving_set_made_again_makes_the_placements_of_the_entries_it_has_made(rays, monkeypatch):
    meshes, shown = meshes_at_one_place()
    for _ in range(4):
        rays.update([], [], moving=moving_pairs(meshes, shown, [1, 1, 1, 5, 5, 5], token=1))
    made = []
    inner = rays._placements_at
    monkeypatch.setattr(rays, '_placements_at', lambda *given, **named: made.append(given[0]) or inner(*given, **named))
    rays.update([], [], moving=moving_pairs(meshes, shown, [1, 1, 1, 5, 5, 5], token=2))
    assert made == []
    entries = [*moving_pairs(meshes, shown, [1, 1, 1, 5, 5, 5]).entries(), rayrecords.MovedEntry(Mesh(triangles=9), True, None, material(metallic=0.7))]
    places = [1, 1, 1, 5, 5, 5, 9]
    rays.update([], [], moving=rayrecords.Moved(3, lambda: entries, lambda: np.stack([place(x) for x in places])))
    assert len(made) == 1


def test_a_moving_set_made_again_thins_a_masked_mesh_once_its_picture_is_counted(device):
    rays = frame_rays(device, white=texture(device), alpha_thinned=True)
    rays.scene.build_seconds = 1e9
    maps = (texture(device),) + (None,) * 5
    shown = masked(0.5, textures=maps)
    entries = [rayrecords.MovedEntry(Mesh(triangles=2), True, shown, shown)]

    def moving(token):
        return rayrecords.Moved(token, lambda: entries, lambda: np.stack([place(1)]))

    for _ in range(4):
        rays.update([], [], moving=moving(1))
    assert len(rays._moved.columns) == 1
    picture = np.full((2, 2, 4), 255, np.uint8)
    picture[0, 0, 3] = 0
    rayrecords.note_alpha(maps[0], picture)
    for _ in range(4):
        rays.update([], [], moving=moving(2))
    assert len(rays._moved.columns) == 2


def test_masked_meshes_are_joined_apart_from_their_thinned_copies(device):
    rays = frame_rays(device, white=texture(device), alpha_thinned=True)
    maps = (texture(device),) + (None,) * 5
    picture = np.full((2, 2, 4), 255, np.uint8)
    picture[0, 0, 3] = 0
    rayrecords.note_alpha(maps[0], picture)
    meshes = [Mesh(), Mesh(triangles=2)]
    shown = [masked(0.5, textures=maps), masked(0.25, textures=maps)]
    for _ in range(4):
        rays.update([], [], still(1, meshes, shown))
    assert sorted((each.masked, len(each.geometry.parts)) for each in rays._placed_block.placements) == [(False, 2), (True, 2)]


def test_the_copies_of_records_go_with_any_record_they_copy(rays):
    meshes, shown = meshes_at_one_place()
    for _ in range(4):
        rays.update([], [], still(1, meshes, shown))
    held_records = rays._held
    [(slots, first)] = held_records._runs.items()
    held_records.forget_mesh(meshes[0])
    assert not held_records._runs and set(range(first, first + len(slots))) <= set(held_records._free_slots)


def test_meshes_that_no_frame_places_any_longer_are_not_kept_for_their_joins(rays):
    meshes, shown = meshes_at_one_place()
    for _ in range(4):
        rays.update([], [], still(1, meshes, shown))
    for _ in range(2):
        rays.update([], [], moving=moving_pairs(meshes, shown, [1, 1, 1]))
    assert list(rays._joins._sets) == ['moving']
    for _ in range(2):
        rays.update([])
    assert not rays._joins._sets


# -- fixed placements given in parts ------------------------------------------


def parted(token, layout, asked=None, shown=True):
    """Fixed placements in parts: ``layout`` maps each part's key to the ``(mesh, x, material)`` it places, a caster and seen; ``asked``
    records the keys of the parts asked for."""
    def casters(key):
        if asked is not None:
            asked.append(key)
        return [(mesh, place(x)) for mesh, x, _material in layout[key]]

    def seen(key):
        return [(mesh, place(x), each) for mesh, x, each in layout[key]] if shown else []

    return rayrecords.Fixed.in_parts(token, lambda: rayrecords.FixedParts(list(layout), casters, seen))


def settle(rays, fixed, frames=4):
    for _ in range(frames):
        rays.update([], [], fixed)


def hits(rays, meshes):
    """What the rays of ``rays`` meet: the mesh, place, mask, opacity and record of each part of each placement, sorted by mesh, place and mask."""
    by_geometry = {rays.geometry(mesh): number for number, mesh in enumerate(meshes)}
    held = rays._held
    entries = {slot: (key[0](), *key[1:]) for key, slot in held._slots.items()}
    runs = {first: slots for slots, first in held._runs.items()}
    found = []
    for each in rays._placed_block.placements:
        joined = getattr(each.geometry, 'parts', None)
        for number, geometry in enumerate(joined or (each.geometry,)):
            slot = each.data if joined is None else runs[each.data][number]
            found.append((by_geometry[geometry], each.transform.tobytes(), each.mask, each.masked, entries.get(slot)))
    return sorted(found, key=lambda row: row[:4])


def settled_alone(device, layout, meshes):
    """What a scene made at once of the parts of ``layout`` meets."""
    alone = frame_rays(device, white=texture(device))
    alone.scene.build_seconds = 1e9
    settle(alone, parted(1, layout))
    return hits(alone, meshes)


def arrival_counts(device, monkeypatch, count):
    """What an arrival of three parts and a departure of two among ``count`` parts asks for and makes."""
    rays = frame_rays(device, white=texture(device))
    rays.scene.build_seconds = 1e9
    mesh, shown = Mesh(), material()
    layout = {number: [(mesh, number, shown)] for number in range(count)}
    settle(rays, parted(1, layout))
    made, geometries, placed = [], [], []
    inner_at, inner_geometry = rays._placements_at, rays.geometry
    monkeypatch.setattr(rays, '_placements_at', lambda *given, **named: made.append(given[0]) or inner_at(*given, **named))
    monkeypatch.setattr(rays, 'geometry', lambda found: geometries.append(found) or inner_geometry(found))
    from OpenGLContext.backends.vulkan import acceleration
    records = acceleration.instance_records
    monkeypatch.setattr(acceleration, 'instance_records', lambda given: placed.append(len(given)) or records(given))
    for number in range(3):
        layout[count + number] = [(mesh, count + number, shown)]
    del layout[0], layout[1]
    asked = []
    rays.update([], [], parted(2, layout, asked))
    assert len(rays._placed) == count + 1
    return sorted(asked), len(made), len(geometries), sum(placed)


def test_an_arrival_of_parts_asks_for_and_places_what_arrived_however_many_parts_are_held(device, monkeypatch):
    small, large = (arrival_counts(device, monkeypatch, count) for count in (100, 1000))
    assert small[1:] == large[1:] == (3, 6, 3)
    assert small[0] == [100, 101, 102] and large[0] == [1000, 1001, 1002]


def test_parts_that_arrived_and_left_place_what_the_parts_made_at_once_place(rays):
    meshes, shown = meshes_at_one_place(4)
    first = {number: [(mesh, number, each) for mesh, each in zip(meshes[:3], shown)] for number in range(4)}
    settle(rays, parted(1, first))
    later = {key: value for key, value in first.items() if key != 1}
    later['near'] = [(meshes[3], 0, shown[3])]
    later['far'] = [(meshes[3], 9, shown[3]), (meshes[0], 9, shown[0])]
    settle(rays, parted(2, later))
    assert hits(rays, meshes) == settled_alone(rays.device, later, meshes)


def test_parts_at_one_place_that_arrive_together_are_joined_without_the_others_being_asked_for(rays, monkeypatch):
    meshes, shown = meshes_at_one_place(3)
    layout = {'a': [(mesh, 0, each) for mesh, each in zip(meshes, shown)]}
    settle(rays, parted(1, layout))
    assert len(instances(rays)) == 1
    rows = []
    inner = rayrecords.rayjoin.groups_of
    monkeypatch.setattr(rayrecords.rayjoin, 'groups_of', lambda geometries, keys: rows.append(len(geometries)) or inner(geometries, keys))
    layout['b'] = [(mesh, 5, each) for mesh, each in zip(meshes, shown)]
    asked = []
    settle(rays, parted(2, layout, asked))
    assert asked == ['b'] and len(instances(rays)) == 2
    assert rows and set(rows) == {3}, 'only the rows that arrived are joined'
    assert hits(rays, meshes) == settled_alone(rays.device, layout, meshes)


def test_a_part_that_leaves_a_joined_structure_leaves_the_others_traced_one_by_one(rays):
    meshes, shown = meshes_at_one_place(3)
    layout = {'a': [(mesh, 0, each) for mesh, each in zip(meshes[:2], shown)], 'b': [(meshes[2], 0, shown[2])]}
    settle(rays, parted(1, layout))
    assert len(instances(rays)) == 1
    asked = []
    del layout['b']
    rays.update([], [], parted(2, layout, asked))
    assert asked == [] and len(instances(rays)) == 2
    assert hits(rays, meshes) == settled_alone(rays.device, layout, meshes)


def test_parts_that_place_one_mesh_at_one_place_are_gathered_together_in_the_order_of_their_keys(rays):
    mesh, shown = Mesh(), material()
    layout = {'a': [(mesh, 0, shown)], 'b': [(mesh, 1, None)]}
    settle(rays, parted(1, layout))
    asked = []
    layout['c'] = [(mesh, 1, shown), (mesh, 2, shown)]
    rays.update([], [], parted(2, layout, asked))
    assert asked == ['c', 'b', 'c'], 'the part that arrived, then the two that place the mesh at 1'
    settle(rays, parted(2, layout))
    assert hits(rays, [mesh]) == settled_alone(rays.device, layout, [mesh])
    asked.clear()
    del layout['b']
    rays.update([], [], parted(3, layout, asked))
    assert asked == []
    settle(rays, parted(3, layout))
    assert hits(rays, [mesh]) == settled_alone(rays.device, layout, [mesh])


def test_records_made_again_have_the_parts_placed_again_with_them(rays, monkeypatch):
    monkeypatch.setattr(rayrecords, 'RECORD_ROOM', 1)
    monkeypatch.setattr(rayrecords, 'RECORD_SPARE', 1)
    mesh = Mesh()
    layout = {number: [(mesh, number, material(metallic=0.01 * number))] for number in range(6)}
    settle(rays, parted(1, layout))
    made = []
    inner = rays._placements_at
    monkeypatch.setattr(rays, '_placements_at', lambda *given, **named: made.append(given[0]) or inner(*given, **named))
    asked = []
    layout[6] = [(mesh, 6, material(metallic=0.06))]
    rays.update([], [], parted(2, layout, asked))
    assert asked == [6] and len(made) == 7, 'one part is asked for and every placement is made against the new records'
    assert hits(rays, [mesh]) == settled_alone(rays.device, layout, [mesh])


def test_parts_left_out_for_want_of_room_are_asked_for_again(rays, monkeypatch):
    monkeypatch.setattr(rayrecords, 'NEW_VERTICES', 3)
    meshes, shown = [Mesh() for _ in range(3)], material()
    layout = {number: [(mesh, number, shown)] for number, mesh in enumerate(meshes)}
    asked = []
    for number in range(4):
        rays.update([], [], parted(1, layout, asked))
        assert len(asked) == (3, 2, 1, 0)[number]
        asked.clear()
    assert rays.waiting == 0 and len(rays._placed) == 3
    assert hits(rays, meshes) == settled_alone(rays.device, layout, meshes)


def test_parts_placed_for_shadows_alone_make_no_records(rays):
    mesh = Mesh()
    layout = {number: [(mesh, number, None)] for number in range(3)}
    for token in (1, 2):
        rays.update([], None, parted(token, layout, shown=False))
        layout[3] = [(mesh, 3, None)]
    assert len(rays._placed) == 4 and rays.records is None


def test_fixed_placements_in_parts_make_every_part_as_one():
    mesh, shown = Mesh(), material()
    fixed = parted(1, {'a': [(mesh, 0, shown)], 'b': [(mesh, 1, shown), (mesh, 2, shown)]})
    assert [world[3, 0] for _mesh, world in fixed.casters()] == [0, 1, 2]
    assert [(world[3, 0], each) for _mesh, world, each in fixed.seen()] == [(0, shown), (1, shown), (2, shown)]


def test_parts_that_all_leave_take_the_joins_of_their_batch_with_them(rays):
    meshes, shown = meshes_at_one_place(2)
    layout = {'a': [(meshes[0], 0, shown[0])]}
    settle(rays, parted(1, layout))
    layout['b'] = [(mesh, 5, each) for mesh, each in zip(meshes, shown)]
    settle(rays, parted(2, layout))
    assert len(rays._joins._sets) == 2
    del layout['b']
    settle(rays, parted(3, layout))
    assert len(rays._joins._sets) == 1 and len(instances(rays)) == 1
    rays.update([])
    assert not rays._joins._sets


def test_parts_are_placed_one_by_one_where_rays_are_told_not_to_join(device):
    rays = frame_rays(device, white=texture(device), joined=False)
    meshes, shown = meshes_at_one_place(3)
    layout = {'a': [(mesh, 0, each) for mesh, each in zip(meshes, shown)]}
    settle(rays, parted(1, layout))
    layout['b'] = [(meshes[0], 1, shown[0])]
    settle(rays, parted(2, layout))
    assert len(instances(rays)) == 4


def test_a_batch_whose_groups_are_made_at_different_times_is_joined_again_once_they_all_are(rays):
    meshes, shown = meshes_at_one_place(4)
    layout = {'there': [(mesh, 5, each) for mesh, each in zip(meshes[:2], shown)]}
    settle(rays, parted(1, layout))
    # The first two meshes are joined already, at 5: their joined geometry is found at once at 0, the other two wait for theirs.
    layout['here'] = [(mesh, 0, each) for mesh, each in zip(meshes[:2], shown)]
    layout['beside'] = [(mesh, 1, each) for mesh, each in zip(meshes[2:], shown[2:])]
    rays.update([], [], parted(2, layout))
    assert len(instances(rays)) == 4
    settle(rays, parted(2, layout))
    assert len(instances(rays)) == 3
    assert hits(rays, meshes) == settled_alone(rays.device, layout, meshes)


def test_parts_left_out_for_want_of_room_are_gathered_again_until_the_room_of_a_frame_is_taken(rays, monkeypatch):
    monkeypatch.setattr(rayrecords, 'NEW_VERTICES', 3)
    meshes, shown = [Mesh() for _ in range(5)], material()
    layout = {number: [(mesh, number, shown)] for number, mesh in enumerate(meshes)}
    asked, made = [], []
    inner = rays._placements_at
    monkeypatch.setattr(rays, '_placements_at', lambda *given, **named: made.append(given[0]) or inner(*given, **named))
    counts = []
    for _ in range(6):
        rays.update([], [], parted(1, layout, asked))
        counts.append((len(asked), len(made)))
        asked.clear()
        made.clear()
    assert counts == [(5, 5), (2, 1), (2, 1), (2, 1), (1, 1), (0, 0)], 'a part gathered again as it was is not placed again'
    assert rays.waiting == 0
    monkeypatch.undo()
    assert hits(rays, meshes) == settled_alone(rays.device, layout, meshes)


def glass_block(ior, attenuation, distance, thickness=0.5):
    extension = materialextensions.pack_extension(pbrpass._material_factors(PhysicalMaterial()))
    glass = np.array((1.0, ior, thickness, 0.0, *attenuation, distance), np.float32).tobytes()
    return framescene.mapping_bytes(texture_mapping(None, None), glass=glass, extension=extension)


def test_a_record_of_glass_holds_what_it_absorbs_and_its_index_of_refraction():
    block = glass_block(1.33, (0.5, 1.0, 0.25), 2.0)
    held = rayrecords.HitMaterial(tail(1), block, NO_MAPS, glass=True)
    _factors, words, rows = parts(rayrecords.hit_record(held, 0, 0, {0: 3, 2: 4}))
    assert rows[4] == pytest.approx((np.log(2.0) / 2.0, 0.0, np.log(4.0) / 2.0, 1.33))
    assert rows[5, 3] == 1.0
    assert words[0, 0] == 4 and words[0, 2] == 0, 'the emissive map gives its rows to the glass'


def test_a_record_that_is_not_of_glass_does_not_say_it_is():
    _factors, _words, rows = parts(rayrecords.hit_record(material(block=glass_block(1.33, (0.5, 1.0, 0.25), 2.0)), 0, 0, {}))
    assert rows[5, 3] == 0.0


@pytest.mark.parametrize('block, absorbed, ior', [
    (glass_block(1.5, (0.5, 0.5, 0.5), 0.0), (0.0, 0.0, 0.0), 1.5),
    (glass_block(0.0, (0.0, 1.0, 1.0), 1.0), (-np.log(1e-4), 0.0, 0.0), 1.0),
])
def test_glass_with_no_absorption_distance_absorbs_nothing_and_a_black_one_a_finite_amount(block, absorbed, ior):
    rows = rayrecords.glass_rows(block)
    assert rows[0, :3] == pytest.approx(absorbed)
    assert rows[0, 3] == pytest.approx(ior)
    assert rows[1, 3] == 1.0


@pytest.mark.parametrize('block', [None, glass_block(1.5, (0.5, 0.5, 0.5), 2.0, thickness=0.0)])
def test_glass_with_no_thickness_is_a_thin_wall_that_absorbs_nothing(block):
    rows = rayrecords.glass_rows(block)
    assert list(rows[0, :3]) == [0.0, 0.0, 0.0]
    assert rows[1, 3] == 2.0
