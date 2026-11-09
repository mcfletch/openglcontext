"""A tile loader that makes its tiles' GL objects on the context's upload thread.

Each tile's static meshes and textures are prepared on the loading thread's
behalf by the upload thread, so the render thread gets a tile whose buffers
and textures are made. Without a thread, with a closed one, or with one that
fails, the tile loads as it always has and the render thread makes them.
"""
import logging
import types

import pytest

pytest.importorskip('OpenGL.EGL', exc_type=ImportError)

from OpenGL.EGL.devices import devices

from OpenGLContext import eglcontext
from OpenGLContext.loaders.tiles3d import gltf_uploader
from OpenGLContext.loaders.tiles3d.gltf_uploader import TileUploads, make_tile_loader
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from tests.unit.test_depth_prepass import _quad
from tests.unit.test_gltf_material_pool import _glb
from tests.unit.test_prepared_textures import _image_texture


class _Tile:
    def __init__(self, uri):
        self.content_uris = [uri]


@pytest.fixture
def context():
    if not devices():
        pytest.skip('no EGL device on this machine to make a context on')
    opened = eglcontext.EGLContext(size=(16, 16), backgroundUploads=True)
    try:
        yield opened
    finally:
        opened.close()


@pytest.fixture
def glb(tmp_path):
    names = []
    for name in ('a.glb', 'b.glb'):
        (tmp_path / name).write_bytes(_glb())
        names.append(str(tmp_path / name))
    return names


def _meshes(scene):
    return [shape.geometry for shape in gltf_uploader._drawable_shapes(scene.group)]


def _attached(context):
    uploads = TileUploads()
    uploads.attach(context.uploadThread(), context.textureCache)
    return uploads


def test_a_loader_with_no_upload_thread_prepares_nothing(glb):
    scene, _size = make_tile_loader(uploads=TileUploads())(_Tile(glb[0]))
    assert all(mesh._prepared is None for mesh in _meshes(scene))


def test_a_loader_prepares_the_static_meshes_of_each_tile(context, glb):
    load = make_tile_loader(uploads=_attached(context))
    scene, _size = load(_Tile(glb[0]))
    meshes = _meshes(scene)
    assert meshes and all(mesh.static for mesh in meshes)
    assert all(mesh._prepared is not None for mesh in meshes)


def test_a_loader_prepares_the_textures_of_each_tile(context):
    node = _image_texture(1)
    shape = basenodes.Shape(geometry=_quad(), appearance=Appearance(material=PhysicalMaterial(baseTexture=node)))
    scene = types.SimpleNamespace(group=basenodes.Group(children=[shape]))
    gltf_uploader._prepare_gl(scene, _attached(context))
    assert node._prepared is not None


def test_a_texture_of_a_kind_that_cannot_be_prepared_is_left_alone(context):
    """A multitexture is a set of textures and no image of its own: there is nothing to prepare"""
    other = basenodes.MultiTexture()
    shape = basenodes.Shape(geometry=_quad(), appearance=Appearance(texture=other))
    scene = types.SimpleNamespace(group=basenodes.Group(children=[shape]))
    assert list(gltf_uploader._texture_nodes(scene)) == [other]
    gltf_uploader._prepare_gl(scene, _attached(context))
    assert not hasattr(other, '_prepared')


def test_a_closed_thread_leaves_the_tile_to_the_render_thread_without_complaint(context, glb, caplog):
    uploads = _attached(context)
    context.uploadThread().close()
    with caplog.at_level(logging.WARNING, logger=gltf_uploader.__name__):
        scene, _size = make_tile_loader(uploads=uploads)(_Tile(glb[0]))
    assert all(mesh._prepared is None for mesh in _meshes(scene))
    assert not caplog.records
    assert uploads.thread is None


def test_a_thread_that_fails_is_given_up_once_and_said_so(glb, caplog):
    class Failing:
        calls = 0

        def run(self, job):
            self.calls += 1
            raise ValueError('the driver refused')

    thread = Failing()
    uploads = TileUploads()
    uploads.attach(thread, object())
    load = make_tile_loader(uploads=uploads)
    with caplog.at_level(logging.WARNING, logger=gltf_uploader.__name__):
        first, _size = load(_Tile(glb[0]))
        second, _size = load(_Tile(glb[1]))
    assert thread.calls == 1
    assert all(mesh._prepared is None for mesh in _meshes(first) + _meshes(second))
    assert [record.getMessage() for record in caplog.records] == [
        'Tiles will be uploaded on the render thread: the upload thread failed: the driver refused']


def test_the_uploads_a_loader_was_given_are_the_ones_it_answers(glb):
    uploads = TileUploads()
    assert make_tile_loader(uploads=uploads).uploads is uploads
    assert make_tile_loader().uploads is not None


def test_detaching_stops_the_preparing(context, glb):
    uploads = _attached(context)
    uploads.detach()
    scene, _size = make_tile_loader(uploads=uploads)(_Tile(glb[0]))
    assert all(mesh._prepared is None for mesh in _meshes(scene))


class TestAttachingToATerrain:
    """A terrain's tiles are made on the thread of the context that draws them"""

    @pytest.fixture
    def terrain(self, tmp_path):
        from OpenGLContext.loaders.tiles3d.sample import build_sample_tileset
        from OpenGLContext.scenegraph.tilesterrain import TilesTerrain

        made = TilesTerrain(build_sample_tileset(str(tmp_path)), workers=1)
        try:
            yield made
        finally:
            made.shutdown()

    def test_the_tiles_are_made_on_the_contexts_upload_thread(self, terrain, context):
        terrain.use_uploads(context)
        assert terrain.tile_loader.uploads.thread is context.uploadThread()
        assert terrain.tile_loader.uploads.cache is context.textureCache

    def test_a_context_with_no_upload_thread_leaves_the_tiles_to_the_render_thread(self, terrain):
        terrain.use_uploads(types.SimpleNamespace(uploadThread=lambda: None))
        assert terrain.tile_loader.uploads.thread is None

    def test_a_context_that_knows_nothing_of_upload_threads_is_not_an_error(self, terrain):
        terrain.use_uploads(types.SimpleNamespace())
        assert terrain.tile_loader.uploads.thread is None

    def test_the_context_is_asked_once(self, terrain):
        asked = []

        def thread():
            asked.append(1)

        stub = types.SimpleNamespace(uploadThread=thread)
        terrain.use_uploads(stub)
        terrain.use_uploads(stub)
        assert asked == [1]

    def test_the_runtimes_loader_is_the_one_that_was_attached(self, terrain):
        assert terrain.runtime.loadmgr.loader_fn is terrain.tile_loader
