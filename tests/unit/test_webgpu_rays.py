"""What the rays of a frame meet (``passes/webgpurays.py``): hit records, hit vertices and the frame's ray scene."""
from types import SimpleNamespace

import numpy as np
import pytest

from OpenGLContext.passes import pbrpass, webgpumaterial, webgpurays, webgpuscene
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.texturemapping import TextureMapping, texture_mapping
from OpenGLContext.testing.glcontext import vulkan_unavailable

#: The six vectors of a record's factors and integers, then its six rows.
FACTORS, WORDS = 3, 3


def parts(record):
    assert len(record) == webgpurays.RECORD_BYTES
    factors = np.frombuffer(record, np.float32, FACTORS * 4).reshape(FACTORS, 4)
    words = np.frombuffer(record, np.uint32, WORDS * 4, FACTORS * 16).reshape(WORDS, 4)
    rows = np.frombuffer(record, np.float32, 24, (FACTORS + WORDS) * 16).reshape(6, 4)
    return factors, words, rows


def tail(maps=0, colours=False, **factors):
    found = dict(base_color=(0.5, 0.25, 0.125), emissive=(0.1, 0.2, 0.3), metallic=0.75, roughness=0.4)
    found.update(factors)
    return webgpuscene.object_tail(found, 1.0, maps, colours)


def mapping(**factors):
    found = pbrpass._material_factors(PhysicalMaterial())
    found.update(factors)
    return webgpuscene.mapping_bytes(texture_mapping(None, None),
                                     extension=webgpumaterial.pack_extension(found))


class Resources:
    """The maps of a draw, one object for the draws that read the same."""

    def __init__(self, textures):
        self.textures = textures


NO_MAPS = Resources((None,) * 6)


def material(maps=0, textures=None, block=None, **factors):
    return webgpurays.HitMaterial(tail(maps, **factors), block, NO_MAPS if textures is None else Resources(textures))


def test_a_record_holds_the_factors_and_where_the_mesh_starts():
    factors, words, rows = parts(webgpurays.hit_record(material(unlit=True), 11, 22, {}))
    assert factors[0, :3] == pytest.approx((0.5, 0.25, 0.125))
    assert factors[1] == pytest.approx((0.1, 0.2, 0.3, 0.75))
    assert factors[2, :3] == pytest.approx((0.4, 1.0, 0.0))
    assert list(words[0]) == [0, 0, 0, 0]
    assert list(words[1, :2]) == [11, 22]
    assert rows[0] == pytest.approx((1, 0, 0, 0))
    assert rows[1] == pytest.approx((0, 1, 0, 0))


def test_a_record_names_its_maps_by_their_places_in_the_table():
    _factors, words, _rows = parts(webgpurays.hit_record(material(), 0, 0, {0: 3, 2: 0}))
    assert list(words[0]) == [4, 0, 1, 0]


def test_a_map_is_read_through_its_transform_and_coordinate_set():
    codes = [0, 0, 0, 0]
    # The emissive map, channel 4: the second coordinate set through the first transform.
    codes[0] = (1 | (1 << 2)) << (5 * 4)
    transforms = np.zeros((4, 2, 3), np.float32)
    transforms[0] = [[2.0, 0.0, 0.5], [0.0, 3.0, 0.25]]
    block = webgpuscene.mapping_bytes(TextureMapping.of(tuple(codes), transforms))
    _factors, words, rows = parts(webgpurays.hit_record(material(block=block), 0, 0, {}))
    assert list(words[2, :3]) == [0, 0, 1]
    assert rows[4] == pytest.approx((2.0, 0.0, 0.5, 0.0))
    assert rows[5] == pytest.approx((0.0, 3.0, 0.25, 0.0))


def test_specular_glossiness_is_no_metal_and_as_rough_as_it_is_not_glossy():
    factors, _words, _rows = parts(webgpurays.hit_record(
        material(block=mapping(flags=pbrpass.SPECULAR_GLOSSINESS_BIT)), 0, 0, {}))
    assert factors[1, 3] == 0.0
    assert factors[2, 0] == pytest.approx(0.6)


def test_only_the_maps_the_draw_samples_are_asked_for():
    textures = ('base', 'rough', 'normal', 'occlusion', 'glow', 'light')
    assert webgpurays.maps_of(material(maps=1 | 4 | 16, textures=textures)) == ['base', None, 'glow']
    assert webgpurays.maps_of(webgpurays.HitMaterial(tail(1), None, None)) == [None, None, None]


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
    rows = webgpurays.hit_vertices(Mesh(second=True).arrays)
    assert rows.shape == (3, webgpurays.VERTEX_FLOATS)
    assert rows[1] == pytest.approx((1, 0, 0, 0, 0, 1, 1, 0, 1, 1, 1, 1, 0.5, 0.5))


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


@pytest.fixture
def rays(device):
    return webgpurays.FrameRays(device, white=texture(device))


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
    monkeypatch.setattr(webgpurays, 'hit_record', lambda *given: made.append(given))
    rays.update([(mesh, place(0))], list(seen))
    assert (rays.serial, rays.records, made) == (serial, records, [])


def test_what_moves_is_placed_again(rays):
    mesh, shown = Mesh(), material()
    rays.update([], [(mesh, place(0), shown)])
    serial, records = rays.serial, rays.records
    rays.update([], [(mesh, place(1), shown)])
    assert rays.serial > serial
    assert rays.records is records


def test_only_the_record_that_is_new_is_made(rays, monkeypatch):
    mesh, first = Mesh(), material()
    rays.update([], [(mesh, place(0), first)])
    made = []
    real = webgpurays.hit_record
    monkeypatch.setattr(webgpurays, 'hit_record', lambda *given: made.append(given) or real(*given))
    second = material(metallic=0.1)
    rays.update([], [(mesh, place(0), first), (mesh, place(1), second)])
    assert [given[0] for given in made] == [second]


def test_a_mesh_that_arrives_joins_the_buffers(rays):
    first, second = Mesh(), Mesh(triangles=2)
    rays.update([], [(first, place(0), material())])
    rays.update([], [(first, place(0), material()), (second, place(1), material())])
    assert rays.vertices.size == (3 + 6) * webgpurays.VERTEX_FLOATS * 4
    assert rays.indices.size == (3 + 6) * 4


def test_casters_alone_make_no_records(rays):
    rays.update([(Mesh(), place(0))])
    assert rays.serial == 1 and rays.records is None


def test_a_mesh_with_no_triangles_is_not_placed(rays):
    empty = type('Empty', (), {'arrays': None})()
    rays.update([(empty, place(0))], [(empty, place(0), material())])
    assert rays.geometry(empty) is None


def test_maps_beyond_what_the_table_holds_are_left_out(device, rays, monkeypatch, caplog):
    monkeypatch.setattr(webgpurays, 'HIT_TEXTURES', 2)
    mesh = Mesh()
    one = material(maps=1, textures=(texture(device),) + (None,) * 5)
    two = material(maps=1, textures=(texture(device),) + (None,) * 5, metallic=0.1)
    rays.update([], [(mesh, place(0), one), (mesh, place(1), two)])
    assert len(rays.textures) == 2 and rays.overflowed
    assert 'beyond' in caplog.text
