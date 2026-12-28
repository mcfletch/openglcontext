"""Materials shared between the glTF documents of one dataset.

A tileset is hundreds of documents that name the same few dozen materials. Each loaded alone gives every tile its own copy of the stone
and the plaster and the roof tile, so no two neighbouring shapes in a frame draw alike, and each copy is a texture of its own. A
:class:`~OpenGLContext.loaders.gltf.pool.MaterialPool` handed to each load gives them one.
"""
import threading

import pytest

from OpenGLContext.loaders import gltf
from OpenGLContext.loaders.gltf.pool import MaterialPool
from tests.helpers.scenegraphs import shapes_in
from tests.helpers.gltf_material_pool import glb


def _shape(scene):
    found = shapes_in(scene.group)
    return found[0]


def test_without_a_pool_each_document_has_its_own_material():
    first, second = (_shape(gltf.load_gltf(glb())) for _ in range(2))
    assert first.appearance is not second.appearance


def test_documents_naming_one_material_share_it():
    pool = MaterialPool()
    first, second = (_shape(gltf.load_gltf(glb(), pool=pool)) for _ in range(2))
    assert first.appearance is second.appearance
    assert first.appearance.material.textures['baseColor'] is second.appearance.material.textures['baseColor']
    assert len(pool) == 1


@pytest.mark.parametrize('other', [{'colour': (10, 200, 30, 255)}, {'roughness': 0.3}, {'plain': True}])
def test_materials_that_differ_are_not_shared(other):
    pool = MaterialPool()
    first = _shape(gltf.load_gltf(glb(), pool=pool))
    second = _shape(gltf.load_gltf(glb(**other), pool=pool))
    assert first.appearance is not second.appearance
    assert len(pool) == 2


def test_a_material_with_a_tag_for_a_hook_is_not_shared():
    """A hook makes the material something of that document's own (water, a mirror) and may change it."""
    pool = MaterialPool()
    first, second = (_shape(gltf.load_gltf(glb(hook={'kind': 'mirror'}), pool=pool)) for _ in range(2))
    assert first.appearance is not second.appearance


def test_two_pools_share_nothing():
    first = _shape(gltf.load_gltf(glb(), pool=MaterialPool()))
    second = _shape(gltf.load_gltf(glb(), pool=MaterialPool()))
    assert first.appearance is not second.appearance


def test_loads_on_several_threads_end_with_one_material():
    pool = MaterialPool()
    documents = [glb() for _ in range(8)]
    found: list = []

    def load(data):
        found.append(_shape(gltf.load_gltf(data, pool=pool)).appearance)

    threads = [threading.Thread(target=load, args=(data,)) for data in documents]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(found) == 8 and len({id(a) for a in found}) == 1 and len(pool) == 1


def test_a_tile_loader_shares_materials_between_the_tiles_of_a_dataset(tmp_path):
    from OpenGLContext.loaders.tiles3d.gltf_uploader import make_tile_loader

    class Tile:
        def __init__(self, uri):
            self.content_uris = [uri]
    for name in ('a.glb', 'b.glb'):
        (tmp_path / name).write_bytes(glb())
    load = make_tile_loader()
    first, _n = load(Tile(str(tmp_path / 'a.glb')))
    second, _m = load(Tile(str(tmp_path / 'b.glb')))
    assert _shape(first).appearance is _shape(second).appearance


def test_a_pooled_materials_textures_are_not_deleted_with_the_tile_that_released_it(monkeypatch):
    """Other resident tiles draw with the same textures, so releasing one tile leaves them."""
    import types

    from OpenGLContext import context as context_module
    from OpenGLContext.loaders.tiles3d import gltf_uploader

    deleted = []
    monkeypatch.setattr(gltf_uploader, '_dispose_material_textures', lambda material, cache: deleted.append(material))
    monkeypatch.setattr(context_module, 'getCurrentContext', lambda: types.SimpleNamespace(
        cache=types.SimpleNamespace(getData=lambda *a, **k: None, getHolder=lambda *a, **k: None)))
    pool = MaterialPool()
    pooled = _shape(gltf.load_gltf(glb(), pool=pool))
    alone = _shape(gltf.load_gltf(glb(colour=(10, 200, 10, 255))))
    drawable = types.SimpleNamespace(children=[pooled, alone])
    gltf_uploader._make_dispose(drawable, True)()
    assert deleted == [alone.appearance.material]
