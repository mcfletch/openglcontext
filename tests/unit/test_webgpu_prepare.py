"""What the device pass reads of a streamed shape is read when the shape is primed, off the frame that draws it (``passes/webgpuprepare.py``)."""
import numpy as np
import pytest
from PIL import Image

from OpenGLContext.passes import priming, webgpuprepare, webgpuscene
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes


def picture(colour=(200, 40, 40)):
    return Image.new('RGBA', (8, 8), (*colour, 255))


def tile(x=0.0, texture=None, static=True):
    """A square facing the camera as a loader leaves it: a static mesh with a map."""
    positions = np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], np.float32)
    mesh = PBRMesh(positions=positions, normals=np.tile((0.0, 0.0, 1.0), (4, 1)).astype(np.float32),
                   texcoords=positions[:, :2], indices=np.array((0, 1, 2, 0, 2, 3), np.uint32), unique=True)
    mesh.static = static
    texture = texture if texture is not None else ImageDataTexture(image=picture())
    material = PhysicalMaterial(baseTexture=texture)
    shape = basenodes.Shape(geometry=mesh, appearance=basenodes.Appearance(material=material))
    return basenodes.Transform(translation=(x, 0.0, 0.0), children=[shape]), shape, texture


def forbid_reading(monkeypatch):
    def refuse(*args, **named):
        raise AssertionError('read in the frame')

    monkeypatch.setattr(webgpuscene, 'texture_texels', refuse)
    monkeypatch.setattr(webgpuscene, 'vertex_data', refuse)


class TestWithNoDevice:
    def test_a_static_mesh_and_its_picture_are_made_ready_once(self):
        _group, shape, texture = tile()
        webgpuprepare.prepare(shape)
        found = webgpuprepare.take_triangles(shape.geometry)
        assert found.packed[1] == 4 and found.corners.shape == (8, 3)
        assert webgpuprepare.take_triangles(shape.geometry) is None
        read = webgpuprepare.take_picture(texture)
        assert read.texels.shape == (8, 8, 4) and read.digest == webgpuprepare.digest_of(read.texels)
        assert webgpuprepare.take_picture(texture) is None

    def test_the_vertices_a_ray_hit_reads_are_made_ready_where_the_pass_traces(self, monkeypatch):
        from OpenGLContext.passes import webgpurays

        _group, shape, _texture = tile()
        monkeypatch.setattr(webgpuprepare, 'hit_rows_wanted', False)
        webgpuprepare.prepare(shape)
        assert webgpuprepare.take_triangles(shape.geometry).hit is None
        _group, shape, _texture = tile()
        monkeypatch.setattr(webgpuprepare, 'hit_rows_wanted', True)
        webgpuprepare.prepare(shape)
        found = webgpuprepare.take_triangles(shape.geometry)
        assert np.array_equal(found.hit, webgpurays.hit_vertices(found.arrays))

    def test_a_mesh_that_may_change_is_left_for_the_frame(self):
        _group, shape, _texture = tile(static=False)
        webgpuprepare.prepare(shape)
        assert webgpuprepare.take_triangles(shape.geometry) is None

    def test_a_picture_set_after_it_was_made_ready_is_read_again(self):
        _group, shape, texture = tile()
        webgpuprepare.prepare(shape)
        texture.image = picture((0, 255, 0))
        assert webgpuprepare.take_picture(texture) is None

    def test_a_picture_the_pass_has_read_is_not_made_ready_again(self):
        _group, shape, texture = tile()
        webgpuprepare.read(texture)
        webgpuprepare.prepare(shape)
        assert webgpuprepare.take_picture(texture) is None
        texture.image = picture((0, 255, 0))
        webgpuprepare.prepare(shape)
        assert webgpuprepare.take_picture(texture) is not None

    def test_priming_a_subtree_hands_each_shape_to_what_was_named(self, monkeypatch):
        monkeypatch.setattr(priming, '_PREPARERS', [])
        seen = []
        priming.also_prepare(seen.append)
        priming.also_prepare(seen.append)
        group, shape, _texture = tile()
        priming.prime(group)
        assert seen == [shape]

    def test_a_preparer_that_fails_leaves_the_priming_to_finish(self, monkeypatch, caplog):
        monkeypatch.setattr(priming, '_PREPARERS', [])

        def broken(shape):
            raise ValueError('broken')

        priming.also_prepare(broken)
        group, _shape, _texture = tile()
        assert priming.prime(group) == 1
        assert 'broken' in caplog.text


class TestInTheFrame:
    @pytest.fixture(autouse=True)
    def available(self):
        reason = api_unavailable('webgpu')
        if reason:
            pytest.skip(reason)

    def test_a_tile_primed_before_it_is_mounted_is_drawn_with_nothing_read_in_the_frame(self, monkeypatch):
        with scene_context([scenes.sun()], size=(32, 32), api='webgpu', ibl='off') as context:
            drawn_image(context)
            group, _shape, _texture = tile()
            priming.prime(group)
            forbid_reading(monkeypatch)
            scene = context.getSceneGraph()
            scene.children = [*scene.children, group]
            found = drawn_image(context)
            assert found[16, 16, 0] > 40 and found[16, 16, 0] > 2 * found[16, 16, 1]


class TestTheDigestOfAPicture:
    def test_a_small_picture_is_named_by_one_hash_of_its_bytes(self):
        import hashlib

        texels = np.arange(64 * 64 * 4, dtype=np.uint32).astype(np.uint8).reshape(64, 64, 4)
        assert webgpuprepare.digest_of(texels) == hashlib.blake2b(texels.tobytes(), digest_size=16).digest()

    @pytest.mark.parametrize('at', [0, 1, (4 << 20) // 8, (4 << 20) // 2 + 3, (4 << 20) + 5, -1])
    def test_a_large_picture_named_in_parts_changes_name_where_any_byte_does(self, at):
        texels = np.zeros((1024, 1100, 4), dtype=np.uint8)
        assert texels.nbytes >= webgpuprepare.PARALLEL_BYTES
        before = webgpuprepare.digest_of(texels)
        assert webgpuprepare.digest_of(texels.copy()) == before
        texels.reshape(-1)[at] = 1
        assert webgpuprepare.digest_of(texels) != before

    def test_the_parts_of_a_picture_are_hashed_on_threads_of_their_own(self, monkeypatch):
        import threading

        names = set()
        real = webgpuprepare.hashlib.blake2b

        def noting(*given, **named):
            names.add(threading.current_thread().name)
            return real(*given, **named)

        monkeypatch.setattr(webgpuprepare.hashlib, 'blake2b', noting)
        webgpuprepare.digest_of(np.ones((1024, 1100, 4), dtype=np.uint8))
        assert any(name.startswith('texel-digest') for name in names)
