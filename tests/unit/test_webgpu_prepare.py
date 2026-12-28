"""What the device pass reads of a streamed shape is read when the shape is primed, off the frame that draws it (``passes/webgpuprepare.py``)."""
import threading

import numpy as np
import pytest
from PIL import Image

from OpenGLContext.passes import priming, webgpuprepare, webgpuscene
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import api_unavailable, vulkan_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context, settled_image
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

    def test_the_alpha_of_a_picture_is_counted_when_it_is_made_ready(self):
        from OpenGLContext.passes import webgpurays

        _group, shape, solid = tile()
        webgpuprepare.prepare(shape)
        assert webgpuprepare.take_picture(solid).alpha.counts is None, 'an opaque picture has no counts'
        cutout = ImageDataTexture(image=Image.new('RGBA', (8, 8), (200, 40, 40, 128)))
        _group, shape, cutout = tile(texture=cutout)
        webgpuprepare.prepare(shape)
        read = webgpuprepare.take_picture(cutout)
        assert read.alpha.counts[128] == 64 and read.alpha.counts.sum() == 64
        assert np.array_equal(read.alpha.counts, webgpurays.count_alpha(read.texels).counts)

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

    @pytest.mark.tolerates_failures
    def test_a_preparer_that_fails_leaves_the_priming_to_finish(self, monkeypatch, caplog):
        monkeypatch.setattr(priming, '_PREPARERS', [])

        def broken(shape):
            raise ValueError('broken')

        priming.also_prepare(broken)
        group, _shape, _texture = tile()
        assert priming.prime(group) == 1
        assert 'broken' in caplog.text


def held_up(monkeypatch, held):
    """Have reading the picture of the texture node ``held`` wait for the event returned."""
    release = threading.Event()
    inner = webgpuscene.texture_texels

    def waiting(node):
        found = inner(node)
        if node is held:
            assert release.wait(30), 'the picture was never released'
        return found

    monkeypatch.setattr(webgpuscene, 'texture_texels', waiting)
    return release


def hand_over_everything(monkeypatch):
    """Have :class:`~OpenGLContext.passes.webgpuprepare.Ahead` read meshes and pictures however small."""
    monkeypatch.setattr(webgpuprepare, 'LARGE_MESH', 0)
    monkeypatch.setattr(webgpuprepare, 'LARGE_PICTURE', 0)


@pytest.fixture
def ahead(monkeypatch):
    hand_over_everything(monkeypatch)
    made = webgpuprepare.Ahead()
    yield made
    made.close()


class TestAhead:
    def test_the_picture_and_triangles_of_a_shape_are_made_on_another_thread(self, ahead, monkeypatch):
        from OpenGLContext.scenegraph import boundingvolume

        threads = []
        inner = webgpuscene.texture_texels
        monkeypatch.setattr(webgpuscene, 'texture_texels', lambda node: threads.append(threading.current_thread()) or inner(node))
        _group, shape, texture = tile()
        ahead.start([shape])
        assert ahead.ready(shape, None)
        assert threads and threading.current_thread() not in threads
        monkeypatch.setattr(boundingvolume.AABoundingBox, 'fromPoints', None)
        assert shape.geometry.boundingVolume().getPoints() is not None
        assert webgpuprepare.take_picture(texture).texels.shape == (8, 8, 4)
        assert webgpuprepare.take_triangles(shape.geometry).packed[1] == 4

    def test_the_alpha_of_a_picture_is_counted_on_another_thread(self, ahead, monkeypatch):
        from OpenGLContext.passes import webgpurays

        threads = []
        inner = webgpurays.count_alpha
        monkeypatch.setattr(webgpurays, 'count_alpha', lambda texels: threads.append(threading.current_thread()) or inner(texels))
        _group, shape, texture = tile()
        ahead.start([shape])
        assert ahead.ready(shape, None)
        assert threads and threading.current_thread() not in threads
        monkeypatch.setattr(webgpurays, 'count_alpha', None)
        assert webgpuprepare.take_picture(texture).alpha is not None

    def test_a_shape_whose_picture_is_still_being_read_is_not_ready(self, ahead, monkeypatch):
        _group, shape, texture = tile()
        release = held_up(monkeypatch, texture)
        ahead.start([shape])
        assert not ahead.ready(shape, 0.0)
        release.set()
        assert ahead.ready(shape, None)
        assert webgpuprepare.take_picture(texture) is not None

    def test_a_picture_set_while_the_one_before_it_was_being_read_is_not_taken(self, ahead, monkeypatch):
        _group, shape, texture = tile()
        reading = threading.Event()
        release = threading.Event()
        inner = webgpuscene.texture_texels

        def waiting(node):
            found = inner(node)
            reading.set()
            assert release.wait(30)
            return found

        monkeypatch.setattr(webgpuscene, 'texture_texels', waiting)
        ahead.start([shape])
        assert reading.wait(30)
        texture.image = picture((0, 255, 0))
        release.set()
        assert ahead.ready(shape, None)
        assert webgpuprepare.take_picture(texture) is None

    def test_shapes_that_share_a_picture_have_it_read_once(self, ahead, monkeypatch):
        read = []
        inner = webgpuscene.texture_texels
        monkeypatch.setattr(webgpuscene, 'texture_texels', lambda node: read.append(node) or inner(node))
        _group, first, texture = tile()
        _group, second, _same = tile(texture=texture)
        ahead.start([first, second])
        ahead.start([first, second])
        assert ahead.ready(first, None) and ahead.ready(second, None)
        assert read == [texture]

    @pytest.mark.tolerates_failures
    def test_a_picture_that_cannot_be_read_leaves_the_shape_to_the_frame(self, ahead, monkeypatch, caplog):
        def broken(node):
            raise ValueError('broken picture')

        monkeypatch.setattr(webgpuscene, 'texture_texels', broken)
        _group, shape, texture = tile()
        ahead.start([shape])
        assert ahead.ready(shape, None)
        assert webgpuprepare.take_picture(texture) is None
        assert 'broken picture' in caplog.text

    def test_a_shape_that_was_not_started_is_ready(self, ahead):
        _group, shape, _texture = tile()
        assert ahead.ready(shape, 0.0)

    def test_a_small_mesh_and_a_small_picture_are_left_for_the_frame(self, ahead, monkeypatch):
        """Handing one over takes the drawing thread as long as reading it, and the workers hold the interpreter's lock while it draws."""
        monkeypatch.undo()
        _group, shape, texture = tile()
        ahead.start([shape])
        assert ahead.ready(shape, None)
        assert webgpuprepare.take_picture(texture) is None
        assert webgpuprepare.take_triangles(shape.geometry) is None

    def test_a_mesh_and_a_picture_of_the_size_worth_handing_over_are_read(self, ahead, monkeypatch):
        monkeypatch.undo()
        positions = np.random.default_rng(1).random((webgpuprepare.LARGE_MESH, 3)).astype(np.float32)
        mesh = PBRMesh(positions=positions, indices=np.arange(len(positions) // 3 * 3, dtype=np.uint32), unique=True)
        mesh.static = True
        side = int(np.ceil(np.sqrt(webgpuprepare.LARGE_PICTURE)))
        texture = ImageDataTexture(image=Image.new('RGBA', (side, side), (200, 40, 40, 255)))
        shape = basenodes.Shape(geometry=mesh, appearance=basenodes.Appearance(material=PhysicalMaterial(baseTexture=texture)))
        ahead.start([shape])
        assert ahead.ready(shape, None)
        assert webgpuprepare.take_picture(texture) is not None
        assert webgpuprepare.take_triangles(mesh) is not None

    @pytest.mark.parametrize('side', [1, 128], ids=['small', 'large'])
    def test_a_picture_held_as_an_sfimage_is_measured_by_its_pixels(self, ahead, monkeypatch, side):
        monkeypatch.undo()
        texture = basenodes.PixelTexture(image=[side, side, 3] + [0xff0000] * (side * side))
        _group, shape, _texture = tile(texture=texture)
        ahead.start([shape])
        assert ahead.ready(shape, None)
        assert (webgpuprepare.take_picture(texture) is not None) == (side == 128)

    def test_a_start_that_has_no_time_goes_one_shape_further_each_call(self, ahead):
        """Asking a shape what it reads for the first time takes a fraction of a millisecond, so a scene of ten thousand is not asked in one frame."""
        made = [tile() for _ in range(3)]
        shapes = [shape for _group, shape, _texture in made]

        def read():
            assert all(ahead.ready(shape, None) for shape in shapes)
            return [webgpuprepare.take_picture(texture) is not None for _group, _shape, texture in made]

        ahead.start(shapes, seconds=0.0)
        assert read() == [True, False, False]
        ahead.start(shapes, seconds=0.0)
        assert read() == [False, True, False]
        ahead.start(shapes)
        assert read() == [False, False, True]

    def test_a_shape_primed_already_has_nothing_to_wait_for(self, ahead, monkeypatch):
        _group, shape, texture = tile()
        webgpuprepare.prepare(shape)
        forbid_reading(monkeypatch)
        ahead.start([shape])
        assert ahead.ready(shape, 0.0)
        assert webgpuprepare.take_picture(texture) is not None


class TestWhileAViewLoads:
    @pytest.fixture(autouse=True)
    def available(self, monkeypatch):
        reason = vulkan_unavailable(prefer='software')
        if reason:
            pytest.skip(reason)
        monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')

    def test_a_frame_is_drawn_without_the_shape_whose_picture_is_still_being_read(self, monkeypatch):
        hand_over_everything(monkeypatch)
        near, _shape, _texture = tile(-1.2)
        far, _shape, slow = tile(1.2, texture=ImageDataTexture(image=picture((40, 200, 40))))
        release = held_up(monkeypatch, slow)
        with scene_context([scenes.sun(), near, far], size=(64, 64), api='vulkan', software=True, ibl='off') as context:
            found = drawn_image(context)
            assert context.shapesPreparing() == 1
            assert found[..., 0].max() > 40 and not (found[..., 1] > found[..., 0] + 40).any()
            release.set()
            found = settled_image(context)
            assert (found[..., 1] > found[..., 0] + 40).any()
            assert not context.windowsystem.device.messages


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


class TestMaterialFactors:
    """The factors of a PhysicalMaterial are made once for the node and again where a field of it or of an extension it holds is set."""

    @pytest.fixture
    def counted(self, monkeypatch):
        from OpenGLContext.passes import pbrpass

        made = []
        real = pbrpass._material_factors
        monkeypatch.setattr(pbrpass, '_material_factors', lambda material: made.append(material) or real(material))
        return made

    def test_the_shapes_of_one_material_share_its_factors(self, counted):
        material = PhysicalMaterial(metallic=0.25)
        first = webgpuprepare.factors_of(material)
        assert webgpuprepare.factors_of(material) is first
        assert len(counted) == 1 and first['metallic'] == 0.25

    def test_a_field_that_was_set_makes_them_again(self, counted):
        material = PhysicalMaterial(metallic=0.25)
        webgpuprepare.factors_of(material)
        material.metallic = 0.75
        assert webgpuprepare.factors_of(material)['metallic'] == 0.75
        assert len(counted) == 2

    def test_a_field_of_an_extension_that_was_set_makes_them_again(self, counted):
        material = PhysicalMaterial(clearcoat=0.5)
        webgpuprepare.factors_of(material)
        material.clearcoatRoughness = 0.6
        assert webgpuprepare.factors_of(material)['clearcoat_roughness'] == pytest.approx(0.6)
        assert len(counted) == 2

    def test_a_material_that_is_not_physical_is_made_each_time(self, counted):
        material = basenodes.Material(diffuseColor=(1.0, 0.0, 0.0))
        webgpuprepare.factors_of(material)
        webgpuprepare.factors_of(material)
        assert len(counted) == 2

    def test_prepare_makes_them_ahead_of_the_frame(self, counted):
        _transform, shape, _texture = tile()
        webgpuprepare.prepare(shape)
        material = shape.appearance.material
        made = len(counted)
        assert made and webgpuprepare.factors_of(material) is webgpuprepare.factors_of(material)
        assert len(counted) == made
