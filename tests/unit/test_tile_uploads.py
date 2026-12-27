"""An uploader that has each tile's GL objects made on the context's upload thread.

``GLTileUploader.prepare`` starts the work for a mounted tile and answers its
future: the tile's static meshes get their buffers, and its image textures are
stored, mipmapped and sampled. Without a thread, with a closed one, or with one
that fails, the tile is left to the render thread, which makes them on its first
draw.
"""
import logging
import types
from concurrent.futures import Future

import numpy as np
import pytest

# desktop GL is what this module reads and counts
pytestmark = pytest.mark.usefixtures('desktop_gl')

pytest.importorskip('OpenGL.EGL', exc_type=ImportError)

from OpenGL.EGL.devices import devices

from OpenGLContext import eglcontext
from OpenGLContext.gpuupload import UploadThreadClosed
from OpenGLContext.loaders.tiles3d import gltf_uploader
from OpenGLContext.loaders.tiles3d.gltf_uploader import GLTileUploader, make_tile_loader
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from tests.unit.test_depth_prepass import _quad
from tests.unit.test_gltf_material_pool import _glb
from tests.unit.test_prepared_textures import _image_texture


class _Tile:
    def __init__(self, uri):
        self.content_uris = [uri]
        self.content_transform = np.identity(4)


@pytest.fixture
def context():
    if not devices():
        pytest.skip('no EGL device on this machine to make a context on')
    opened = eglcontext.EGLContext(size=(16, 16), drawing={'backgroundUploads': True})
    try:
        yield opened
    finally:
        opened.close()


@pytest.fixture
def mounted(tmp_path):
    """A tile loaded from a glTF file and mounted by an uploader: (uploader, tile, drawable, scene)"""
    path = tmp_path / 'a.glb'
    path.write_bytes(_glb())
    tile = _Tile(str(path))
    scene, size = make_tile_loader()(tile)
    uploader = GLTileUploader()
    drawable, _nbytes = uploader.upload(tile, (scene, size))
    return uploader, tile, drawable, scene


def _meshes(scene):
    return [shape.geometry for shape in gltf_uploader._drawable_shapes(scene.group)]


def _attach(uploader, context):
    uploader.uploads.attach(context.uploadThread())


def test_a_tile_is_prepared_by_nothing_without_an_upload_thread(mounted):
    uploader, tile, drawable, scene = mounted
    assert uploader.prepare(tile, drawable) is None
    assert all(mesh._prepared is None for mesh in _meshes(scene))


def test_a_tiles_static_meshes_are_prepared_on_the_upload_thread(mounted, context):
    uploader, tile, drawable, scene = mounted
    _attach(uploader, context)
    future = uploader.prepare(tile, drawable)
    assert future.result(timeout=10) >= 1
    meshes = _meshes(scene)
    assert meshes and all(mesh.static for mesh in meshes)
    assert all(mesh._prepared is not None for mesh in meshes)


def test_a_tiles_textures_are_left_to_the_render_thread(context):
    """Textures stored and mipmapped through the shared context stall the render thread's draws for a second or more"""
    node = _image_texture(1)
    shape = basenodes.Shape(geometry=_quad(), appearance=Appearance(material=PhysicalMaterial(baseTexture=node)))
    shape.geometry.static = True
    scene = types.SimpleNamespace(group=basenodes.Group(children=[shape]))
    uploader = GLTileUploader()
    _attach(uploader, context)
    uploader.prepare(None, types.SimpleNamespace(shared_scene=scene)).result(timeout=10)
    assert node._prepared is None
    assert shape.geometry._prepared is not None


def test_a_tile_whose_drawable_holds_no_scene_has_nothing_to_prepare(context):
    uploader = GLTileUploader()
    _attach(uploader, context)
    assert uploader.prepare(None, types.SimpleNamespace()) is None


def test_the_texture_nodes_of_a_tile_are_each_found_once():
    node = _image_texture(2)
    look = Appearance(material=PhysicalMaterial(baseTexture=node))
    shapes = [basenodes.Shape(geometry=_quad(), appearance=look), basenodes.Shape(geometry=_quad(), appearance=look)]
    scene = types.SimpleNamespace(group=basenodes.Group(children=shapes))
    assert list(gltf_uploader._texture_nodes(scene)) == [node]


def test_a_closed_thread_leaves_the_tile_to_the_render_thread_without_complaint(mounted, context, caplog):
    uploader, tile, drawable, _scene = mounted
    _attach(uploader, context)
    context.uploadThread().close()
    with caplog.at_level(logging.WARNING, logger=gltf_uploader.__name__):
        assert uploader.prepare(tile, drawable) is None
    assert not caplog.records
    assert uploader.uploads.thread is None


def test_a_thread_whose_job_fails_is_given_up_once_and_said_so(mounted, caplog):
    class Failing:
        def submit(self, job):  # noqa: ARG002 the thread's interface
            future = Future()
            future.set_exception(ValueError('the driver refused'))
            return future

    uploader, tile, drawable, _scene = mounted
    uploader.uploads.attach(Failing())
    with caplog.at_level(logging.WARNING, logger=gltf_uploader.__name__):
        uploader.prepare(tile, drawable)
        assert uploader.prepare(tile, drawable) is None
    assert [record.getMessage() for record in caplog.records] == [
        'Tiles will be uploaded on the render thread: the upload thread failed: the driver refused']


def test_a_thread_that_refuses_the_job_by_being_closed_is_let_go():
    class Closed:
        def submit(self, job):  # noqa: ARG002 the thread's interface
            raise UploadThreadClosed('closed')

    uploader = GLTileUploader()
    uploader.uploads.attach(Closed())
    assert uploader.prepare(None, types.SimpleNamespace(shared_scene=types.SimpleNamespace(
        group=basenodes.Group()))) is None
    assert uploader.uploads.thread is None


def test_detaching_stops_the_preparing(mounted, context):
    uploader, tile, drawable, _scene = mounted
    _attach(uploader, context)
    uploader.uploads.detach()
    assert uploader.prepare(tile, drawable) is None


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
        assert terrain.runtime.uploader.uploads.thread is context.uploadThread()

    def test_a_context_with_no_upload_thread_leaves_the_tiles_to_the_render_thread(self, terrain):
        terrain.use_uploads(types.SimpleNamespace(uploadThread=lambda: None))
        assert terrain.runtime.uploader.uploads.thread is None

    def test_a_context_that_knows_nothing_of_upload_threads_is_not_an_error(self, terrain):
        terrain.use_uploads(types.SimpleNamespace())
        assert terrain.runtime.uploader.uploads.thread is None

    def test_the_context_is_asked_once(self, terrain):
        asked = []

        def thread():
            asked.append(1)

        stub = types.SimpleNamespace(uploadThread=thread)
        terrain.use_uploads(stub)
        terrain.use_uploads(stub)
        assert asked == [1]
