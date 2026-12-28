"""A text atlas deletes its page textures only in the context that made them."""
import pytest

from OpenGLContext import contextresources
from OpenGLContext.scenegraph.text import pillowfont


class _Page:
    def __init__(self):
        self.deleted = 0

    def delete(self):
        self.deleted += 1


@pytest.fixture
def atlas(monkeypatch):
    """An atlas of two fake pages held for context 1, which is the one current unless a test says otherwise"""
    current = {'handle': 1}
    monkeypatch.setattr(contextresources, '_current_key', lambda: contextresources.key_for(current['handle']))
    monkeypatch.setattr(pillowfont, '_ATLASES', {})
    held = pillowfont.text_atlas()
    held.textures = [_Page(), _Page()]
    held.current = current
    return held


def test_the_atlas_of_the_context_being_closed_deletes_its_pages(atlas):
    pages = list(atlas.textures)
    contextresources.context_lost()
    assert [page.deleted for page in pages] == [1, 1]
    assert pillowfont._ATLASES == {}


def test_the_atlas_of_a_context_that_is_not_current_is_dropped_without_deleting_a_name(atlas):
    pages = list(atlas.textures)
    atlas.current['handle'] = 2
    contextresources.context_lost(contextresources.key_for(1))
    assert [page.deleted for page in pages] == [0, 0]
    assert pillowfont._ATLASES == {}
    assert atlas.textures == []


def test_the_loss_of_another_context_leaves_the_atlas_alone(atlas):
    contextresources.context_lost(contextresources.key_for(5))
    assert len(pillowfont._ATLASES) == 1
    assert all(page.deleted == 0 for page in atlas.textures)
