"""Models in archives, read by the loaders as a loose file is.

``Loader.load`` and ``SceneLoader.load`` take a ``.zip``, ``.tar`` or
``.tar.gz`` as they take a model: the archive is unpacked whole (a model names
its material library, textures and buffers relative to itself), and the model
inside is read from the unpacked directory. ``#member`` names one where the
archive holds several. No GL here.
"""
from __future__ import annotations

import json
import tarfile
import zipfile
from pathlib import Path
from typing import Any, ClassVar

import numpy as np
import pytest
from PIL import Image

from OpenGLContext.contentpacks.archive import UnsafeArchive
from OpenGLContext.loaders import archives
from OpenGLContext.loaders.gltf.writer import _pack_glb
from OpenGLContext.loaders.formats import UnknownSourceType, adapter_for, known_sources
from OpenGLContext.loaders.loader import Loader
from OpenGLContext.loaders.readers import SceneReader
from OpenGLContext.loaders.sceneloader import SceneLoader
from OpenGLContext.viewer import source as viewersource

QUAD = 'mtllib model.mtl\nv 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nvt 0 0\nvt 1 0\nvt 1 1\nvt 0 1\nusemtl m\nf 1/1 2/2 3/3 4/4\n'
MTL = 'newmtl m\nmap_Kd brick.png\n'
X3D = b'<X3D version="4.0"><Scene><Shape><Box/></Shape></Scene></X3D>'


@pytest.fixture
def cache(tmp_path: Path, monkeypatch: Any) -> Path:
    where = tmp_path / 'unpacked'
    monkeypatch.setattr(archives, 'archive_cache_dir', lambda: str(where))
    return where


def png_bytes(tmp_path: Path) -> bytes:
    Image.new('RGB', (4, 4), (200, 60, 30)).save(tmp_path / 'brick.png')
    return (tmp_path / 'brick.png').read_bytes()


def make_zip(path: Path, members: dict[str, bytes | str]) -> str:
    with zipfile.ZipFile(path, 'w') as handle:
        for name, content in members.items():
            handle.writestr(name, content)
    return str(path)


def make_tar(path: Path, members: dict[str, bytes | str]) -> str:
    staged = path.parent / (path.name + '.staged')
    staged.mkdir()
    with tarfile.open(path, 'w:gz') as handle:
        for name, content in members.items():
            target = staged / Path(name).name
            target.write_bytes(content.encode() if isinstance(content, str) else content)
            handle.add(target, arcname=name)
    return str(path)


class RecordingReader(SceneReader):
    """A reader of ``.rec`` files that notes the options it is configured with"""

    name = 'recording'
    configured: ClassVar[list[Any]] = []

    def configure(self, options: Any) -> None:
        self.configured.append(options)

    def read(self, source: str) -> str:
        return source


def triangle_gltf(external: bool) -> tuple[dict[str, Any], bytes]:
    """The document and buffer of one triangle; the buffer named by uri where ``external``"""
    blob = np.array([0, 0, 0, 1, 0, 0, 0, 1, 0], np.float32).tobytes()
    document: dict[str, Any] = {
        'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}], 'nodes': [{'mesh': 0}],
        'meshes': [{'primitives': [{'attributes': {'POSITION': 0}}]}],
        'accessors': [{'bufferView': 0, 'componentType': 5126, 'type': 'VEC3', 'count': 3,
                       'min': [0, 0, 0], 'max': [1, 1, 0]}],
        'bufferViews': [{'buffer': 0, 'byteOffset': 0, 'byteLength': len(blob)}],
        'buffers': [{'byteLength': len(blob), **({'uri': 'tri.bin'} if external else {})}],
    }
    return document, blob


def first_shape(scene: Any) -> Any:
    return scene.children[0].children[0]


class TestLoader:
    def test_an_obj_with_its_material_library_and_texture(self, tmp_path: Path, cache: Path) -> None:
        path = make_zip(tmp_path / 'couch.zip', {'model.obj': QUAD, 'model.mtl': MTL,
                                                 'brick.png': png_bytes(tmp_path)})
        shape = first_shape(Loader.load(path))
        url = shape.appearance.material.baseTexture.url[0]
        assert url.startswith(str(cache)) and url.endswith('/brick.png')

    def test_a_member_in_a_subdirectory_reads_its_sidecars_beside_it(self, tmp_path: Path, cache: Path) -> None:
        path = make_zip(tmp_path / 'couch.zip', {'models/model.obj': QUAD, 'models/model.mtl': MTL,
                                                 'models/brick.png': png_bytes(tmp_path)})
        assert first_shape(Loader.load(path)).appearance.material.baseTexture is not None

    def test_a_named_member_of_several(self, tmp_path: Path, cache: Path) -> None:
        path = make_zip(tmp_path / 'two.zip', {'a.obj': QUAD.replace('mtllib model.mtl\n', ''),
                                               'b.obj': 'v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n'})
        scene = Loader.load(path + '#b.obj')
        assert len(first_shape(scene).geometry.positions) == 3

    def test_a_tar_gz(self, tmp_path: Path, cache: Path) -> None:
        path = make_tar(tmp_path / 'world.tar.gz', {'world.x3d': X3D.decode()})
        assert Loader.load(path) is not None

    def test_a_choice_of_scenes_lists_them(self, tmp_path: Path, cache: Path) -> None:
        path = make_zip(tmp_path / 'two.zip', {'a.obj': 'v 0 0 0\n', 'b.obj': 'v 0 0 0\n'})
        with pytest.raises(archives.UnknownMember, match=r'a\.obj.*b\.obj|b\.obj.*a\.obj'):
            Loader.load(path)

    def test_a_member_that_is_not_there_lists_what_is(self, tmp_path: Path, cache: Path) -> None:
        path = make_zip(tmp_path / 'one.zip', {'a.obj': 'v 0 0 0\n'})
        with pytest.raises(archives.UnknownMember, match=r"absent\.obj.*a\.obj"):
            Loader.load(path + '#absent.obj')

    def test_a_member_climbing_out_of_the_archive_is_refused(self, tmp_path: Path, cache: Path) -> None:
        path = make_zip(tmp_path / 'bad.zip', {'../escape.obj': 'v 0 0 0\n'})
        with pytest.raises(UnsafeArchive):
            Loader.load(path)
        assert not (tmp_path / 'escape.obj').exists()

    def test_an_archive_inside_an_archive_is_not_a_scene(self, tmp_path: Path, cache: Path) -> None:
        inner = make_zip(tmp_path / 'inner.zip', {'a.obj': 'v 0 0 0\n'})
        outer = make_zip(tmp_path / 'outer.zip', {'inner.zip': Path(inner).read_bytes()})
        with pytest.raises(archives.UnknownMember, match='nothing'):
            Loader.load(outer)


class TestSceneLoader:
    def test_a_zip_is_read_on_a_worker_and_delivered(self, tmp_path: Path, cache: Path) -> None:
        path = make_zip(tmp_path / 'couch.zip', {'model.obj': QUAD, 'model.mtl': MTL,
                                                 'brick.png': png_bytes(tmp_path)})
        loader = SceneLoader()
        request = loader.load(path)
        assert request.wait(20.0)
        loader.poll()
        assert request.error is None
        assert request.reader.name == 'archive'
        assert first_shape(request.result).appearance.material.baseTexture is not None

    def test_the_nodes_a_reader_mounts_are_the_inner_formats(self, tmp_path: Path, cache: Path) -> None:
        path = make_zip(tmp_path / 'world.zip', {'world.x3d': X3D})
        loader = SceneLoader()
        request = loader.load_now(path)
        assert request.reader.nodes(request.result)

    def test_a_named_member(self, tmp_path: Path, cache: Path) -> None:
        path = make_zip(tmp_path / 'two.zip', {'a.x3d': X3D, 'b.obj': 'v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n'})
        request = SceneLoader().load_now(path + '#b.obj')
        assert first_shape(request.result).geometry.draw_mode == 4

    def test_a_failure_reaches_the_request_with_the_listing(self, tmp_path: Path, cache: Path) -> None:
        path = make_zip(tmp_path / 'two.zip', {'a.obj': 'v 0 0 0\n', 'b.obj': 'v 0 0 0\n'})
        loader = SceneLoader()
        request = loader.load(path)
        assert request.wait(20.0)
        assert isinstance(request.error, archives.UnknownMember)
        assert 'b.obj' in str(request.error)

    def test_the_options_a_caller_gives_reach_the_reader_of_the_member(self, tmp_path: Path, cache: Path) -> None:
        from OpenGLContext import plugins
        RecordingReader.configured.clear()
        entry = plugins.Adapter('test-rec', '%s.RecordingReader' % __name__, ['.rec'])
        try:
            path = make_zip(tmp_path / 'r.zip', {'x.rec': 'data'})
            request = SceneLoader().load_now(path, options={'detail': 3})
        finally:
            plugins.Adapter.registry.remove(entry)
        assert RecordingReader.configured == [{'detail': 3}]
        assert request.result.endswith('x.rec')

    def test_a_glb_in_a_zip(self, tmp_path: Path, cache: Path) -> None:
        document, blob = triangle_gltf(external=False)
        path = make_zip(tmp_path / 'tri.zip', {'tri.glb': _pack_glb(document, blob)})
        request = SceneLoader().load_now(path)
        assert request.reader.name == 'archive'
        assert request.reader.nodes(request.result) == [request.result.group]

    def test_a_gltf_finds_its_buffer_beside_it_in_the_archive(self, tmp_path: Path, cache: Path) -> None:
        document, blob = triangle_gltf(external=True)
        path = make_zip(tmp_path / 'tri.zip', {'model/tri.gltf': json.dumps(document), 'model/tri.bin': blob})
        request = SceneLoader().load_now(path)
        meshes = []
        pending = [request.result.group]
        while pending:
            node = pending.pop()
            if getattr(node, 'geometry', None) is not None:
                meshes.append(node.geometry)
            pending.extend(getattr(node, 'children', None) or [])
        assert [len(mesh.positions) for mesh in meshes] == [3]

    def test_bytes_of_an_archive_are_not_read(self) -> None:
        with pytest.raises(UnknownSourceType, match='memory'):
            SceneLoader().load(b'PK\x03\x04', name='x.zip')


class TestRegistration:
    @pytest.mark.parametrize('name', ['a.zip', 'a.tar', 'a.tar.gz', 'a.tgz', 'a.zip#model.obj',
                                      'https://example.com/a.zip'])
    def test_an_archive_name_chooses_the_archive_reader(self, name: str) -> None:
        assert adapter_for(name).name == 'archive'

    def test_a_gzipped_model_is_still_a_model(self) -> None:
        assert adapter_for('model.obj.gz').name == 'obj'

    def test_the_known_sources_include_archives(self) -> None:
        assert {'.zip', '.tar.gz'} <= set(known_sources())

    def test_the_viewer_uses_the_same_functions(self) -> None:
        assert viewersource.open_archive is archives.open_archive
        assert viewersource.split_member is archives.split_member
        assert viewersource.is_archive is archives.is_archive
        assert viewersource.UnknownMember is archives.UnknownMember
