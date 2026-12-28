"""Two worlds drawing the same tile files.

A tile file is parsed once for the process, so two
:class:`~OpenGLContext.loaders.tiles3d.gltf_uploader.GLTileUploader` mount the
same nodes. Each draws its own ground, and releasing one's tile leaves the
other's GL objects in place.
"""
import numpy as np
import pytest
from vrml.cache import Cache

import OpenGLContext.context as ctxmod
from OpenGLContext.loaders.tiles3d.gltf_uploader import (
    GLTileUploader,
    _drawable_shapes,
    make_tile_loader,
)
from OpenGLContext.loaders.gltf.writer import SceneNode, write_glb
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.terrain.ground import (
    GROUND_MATERIAL,
    GroundPatch,
    GroundShading,
)

pytestmark = pytest.mark.usefixtures('no_installed_content')


def _mesh(name, lift, colour):
    return PBRMesh(
        positions=np.array([[0, lift, 0], [4, lift, 0], [0, lift, 4]], 'f'),
        normals=np.tile([0, 1, 0], (3, 1)).astype('f'),
        indices=np.array([0, 1, 2], np.uint32),
        appearance=Appearance(material=PhysicalMaterial(baseColor=colour, DEF=name)))


class _Window:
    """Stands for a context: its cache, and weakly referenced as a context is"""

    def __init__(self):
        self.cache = Cache()


class _Tile:
    def __init__(self, uri, east=0.0):
        self.content_uris = [uri]
        self.content_transform = np.identity(4)
        self.content_transform[0, 3] = east


@pytest.fixture
def tile_file(tmp_path):
    """A tile with a piece of ground and a rock on it"""
    path = tmp_path / 'tile.glb'
    path.write_bytes(write_glb([
        SceneNode(mesh=_mesh(GROUND_MATERIAL, 0.0, (1.0, 1.0, 1.0)), name='terrain'),
        SceneNode(mesh=_mesh('rock', 1.0, (0.3, 0.2, 0.1)), name='rock')]))
    return str(path)


def _world(load, tile):
    """An uploader with a ground of its own, and the tile it has mounted"""
    uploader = GLTileUploader()
    uploader.ground = GroundShading(
        extent=100.0, layers=['floor'], control='control.png',
        material_fn=lambda *_args, **_named: {}, shading=np.ones((8, 8), 'f'))
    drawable, _ = uploader.upload(tile, load(tile))
    return uploader, drawable


def _geometries(drawable, kind):
    return [shape.geometry for shape in _drawable_shapes(drawable)
            if isinstance(shape.geometry, kind)]


@pytest.fixture
def context(monkeypatch):
    holder = [_Window()]
    monkeypatch.setattr(ctxmod, 'getCurrentContext', lambda: holder[0])
    return holder


class _GPU:
    released = False

    def release(self):
        self.released = True


def _uploaded(context, mesh):
    """Give ``mesh`` GL objects in the context's cache, as drawing it does"""
    gpu = _GPU()
    context.cache.holder(mesh, gpu, key=PBRMesh._GPU_CACHE_KEY)
    return gpu


def test_each_world_draws_its_own_ground(tile_file, context):
    load = make_tile_loader()
    near, far = _Tile(tile_file), _Tile(tile_file, east=40.0)
    first, one = _world(load, near)
    second, two = _world(load, far)

    (patch_one,), (patch_two,) = (_geometries(one, GroundPatch), _geometries(two, GroundPatch))
    assert patch_one.shading is first.ground and patch_two.shading is second.ground
    assert patch_one.model[3, 0] == 0.0 and patch_two.model[3, 0] == 40.0


def test_the_parsed_scene_is_left_as_it_was_read(tile_file, context):
    load = make_tile_loader()
    tile = _Tile(tile_file)
    _world(load, tile)
    scene, _ = load(tile)
    assert not _geometries(scene.group, GroundPatch)
    assert len(_geometries(scene.group, PBRMesh)) == 2


def test_the_first_world_to_finish_leaves_the_others_objects(tile_file, context, monkeypatch):
    freed = []
    monkeypatch.setattr(GroundPatch, 'dispose', lambda self: freed.append(self))
    load = make_tile_loader()
    tile = _Tile(tile_file)
    first, one = _world(load, tile)
    second, two = _world(load, tile)
    (rock,) = _geometries(two, PBRMesh)
    gpu = _uploaded(context[0], rock)

    first.release(one)
    assert not gpu.released
    assert freed == _geometries(one, GroundPatch)

    second.release(two)
    assert gpu.released
    assert freed == _geometries(one, GroundPatch) + _geometries(two, GroundPatch)


def test_each_context_frees_its_own_objects(tile_file, context):
    load = make_tile_loader()
    tile = _Tile(tile_file)
    here = context[0]
    first, one = _world(load, tile)
    (rock,) = _geometries(one, PBRMesh)
    here_gpu = _uploaded(here, rock)

    there = context[0] = _Window()
    second, two = _world(load, tile)
    there_gpu = _uploaded(there, rock)

    context[0] = here
    first.release(one)
    assert here_gpu.released and not there_gpu.released
