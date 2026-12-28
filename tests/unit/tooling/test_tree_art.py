"""Where the engine's trees come from, and what a machine without them is told."""
import io
import os
import sys

import numpy as np
import pytest

from OpenGLContext.contentpacks.application import NotInstalled
from OpenGLContext.contentpacks.store import CONTENT_OVERRIDE
from OpenGLContext.scenegraph.vegetation import treeart, treemesh
from tests._treefixture import write_species


@pytest.fixture
def no_art(tmp_path, monkeypatch):
    """A machine with an empty content store and no forest demo installed."""
    monkeypatch.setitem(sys.modules, 'openglcontext_forest_demo', None)
    monkeypatch.delenv(CONTENT_OVERRIDE, raising=False)
    monkeypatch.setattr('OpenGLContext.userpaths.appdatadirectory',
                        lambda: str(tmp_path / 'appdata'))
    return tmp_path


class TestTheSpecies:
    def test_the_conifers_are_the_fir_and_the_noel_pine(self) -> None:
        assert [one.name for one in treeart.shipped_conifers()] == ['fir', 'noel']

    def test_each_call_makes_its_own(self) -> None:
        treeart.shipped_conifers()[0].cardWidth = 2.0
        assert treeart.shipped_conifers()[0].cardWidth == 0.50

    def test_files_are_resolved_against_a_directory(self, tmp_path) -> None:
        where = write_species(str(tmp_path))
        fir = treeart.conifer_species(where)[0]
        assert os.path.isfile(fir.mesh) and os.path.isfile(fir.impostor)

    def test_a_missing_file_is_named(self, tmp_path) -> None:
        where = write_species(str(tmp_path))
        os.remove(os.path.join(where, 'noel_bark.png'))
        with pytest.raises(LookupError, match='noel_bark.png'):
            treeart.conifer_species(where)


class TestWithoutThePack:
    def test_the_message_names_the_command_that_fetches_it(self, no_art) -> None:
        with pytest.raises(NotInstalled, match='python -m %s' % treeart.__name__):
            treeart.tree_directory()

    def test_the_registry_offers_the_pack(self, no_art) -> None:
        offered = treeart.forest_art().needed_to_start()
        assert [pack.key for pack in offered] == [treeart.PACK]
        assert 'CC-BY 4.0' in offered[0].copyright

    def test_declining_runs_without_trees_and_says_so(self, no_art) -> None:
        said = io.StringIO()
        asked = []
        found = treeart.offer_conifers(consent=lambda packs: asked.append(packs) or False,
                                       stream=said)
        assert found is None and len(asked) == 1
        assert 'without trees' in said.getvalue()

    def test_a_failed_download_runs_without_trees_and_says_why(self, no_art, monkeypatch) -> None:
        def fail(*args, **named):
            raise OSError('no network here')
        monkeypatch.setattr('OpenGLContext.contentpacks.fetch.fetch_pack', fail)
        said = io.StringIO()
        assert treeart.offer_conifers(consent=lambda packs: True, stream=said) is None
        assert 'no network here' in said.getvalue()

    def test_an_installed_copy_is_not_asked_about(self, no_art, monkeypatch) -> None:
        where = write_species(str(no_art / 'art'))
        monkeypatch.setattr(treeart, 'tree_directory', lambda: where)
        found = treeart.offer_conifers(consent=pytest.fail, stream=io.StringIO())
        assert [one.name for one in found] == ['fir', 'noel']


class TestTheMeshes:
    def test_the_near_tree_is_a_trunk_and_cut_out_foliage(self, tmp_path) -> None:
        fir = treeart.conifer_species(write_species(str(tmp_path)))[0]
        trunk, foliage = treemesh.near_meshes(fir, height=12.0)
        assert max(np.max(m.positions[:, 1]) for m in (trunk, foliage)) == pytest.approx(12.0)
        assert trunk.appearance.alphaMode == 'OPAQUE'
        assert foliage.appearance.alphaMode == 'MASK' and not foliage.solid
        assert foliage.appearance.material.baseTexture is not None

    def test_the_card_is_four_triangles_of_the_species_width(self, tmp_path) -> None:
        fir = treeart.conifer_species(write_species(str(tmp_path)))[0]
        card = treemesh.card_mesh(fir, height=10.0)
        assert len(card.indices) == 12
        assert np.ptp(card.positions[:, 1]) == pytest.approx(10.0)
        assert np.ptp(card.positions[:, 0]) == pytest.approx(10.0 * fir.cardWidth)
        assert card.appearance.alphaMode == 'MASK'

    def test_the_top_of_the_card_is_the_top_of_its_picture(self, tmp_path) -> None:
        fir = treeart.conifer_species(write_species(str(tmp_path)))[0]
        card = treemesh.card_mesh(fir, height=10.0)
        top = card.positions[:, 1] > 9.0
        assert np.allclose(card.texcoords[top, 1], 0.0)

    def test_a_referenced_picture_is_written_by_name_and_not_read(self, tmp_path, caplog) -> None:
        import json
        from OpenGLContext.loaders.gltf.writer import GLTFWriter, ReferencedImage, SceneNode
        fir = treeart.conifer_species(write_species(str(tmp_path)))[0]
        card = treemesh.card_mesh(fir, texture=lambda path: ReferencedImage('nowhere/card.png'))
        writer = GLTFWriter()
        writer.add_node(SceneNode(mesh=card))
        document = writer.document()
        assert document['images'] == [{'uri': 'nowhere/card.png'}]
        assert 'nowhere' not in caplog.text and json.dumps(document)
