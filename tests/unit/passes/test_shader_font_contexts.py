"""A bitmap font's atlas texture is made in each context that draws it, and a font that cannot be read is reported once."""
import logging
from types import SimpleNamespace

import pytest

from OpenGLContext import contextresources
from OpenGLContext.render import compat as render_compat
from OpenGLContext.render import resources
from OpenGLContext.scenegraph.text import fonts, shaderfont


class _Texture:
    def __init__(self):
        self.bound = 0
        self.deleted = 0

    def specify(self, *args, **named):
        pass

    def set_sampling(self, *args):
        pass

    def bind(self):
        self.bound += 1

    def unbind(self):
        pass

    def delete(self):
        self.deleted += 1


@pytest.fixture
def current(monkeypatch):
    """The handle ``context_key`` answers, set by ``current.handle = ...``; each texture made is kept in ``current.made``"""
    state = SimpleNamespace(handle=1, made=[])
    monkeypatch.setattr(contextresources, '_current_key', lambda: contextresources.key_for(state.handle))

    def new_texture(*args):
        state.made.append(_Texture())
        return state.made[-1]

    monkeypatch.setattr(resources, 'new_texture', new_texture)
    monkeypatch.setattr(resources, 'set_fixed_function_texturing', lambda *args: None)
    monkeypatch.setattr(render_compat, 'of_mode', lambda mode: SimpleNamespace(
        **{name: (lambda *a, **k: None) for name in (
            'enable', 'disable', 'set_blend_function', 'set_texture_function', 'push_matrix', 'pop_matrix',
            'translate')}))
    return state


def _draw(font):
    font._render_legacy([], None, SimpleNamespace(shader_mode=False))


def test_a_second_context_draws_with_its_own_atlas(current):
    font = shaderfont.ShaderBitmapFont(size=16)
    assert font._ensure_initialized()
    _draw(font)
    current.handle = 2
    _draw(font)
    first, second = current.made
    assert (first.bound, second.bound) == (1, 1)


def test_one_context_makes_the_atlas_once(current):
    font = shaderfont.ShaderBitmapFont(size=16)
    font._ensure_initialized()
    _draw(font)
    _draw(font)
    assert len(current.made) == 1
    assert current.made[0].bound == 2


def test_the_atlas_is_deleted_with_its_context(current):
    font = shaderfont.ShaderBitmapFont(size=16)
    font._ensure_initialized()
    _draw(font)
    contextresources.context_lost()
    assert current.made[0].deleted == 1


def test_a_font_with_no_atlas_is_reported_once(monkeypatch, caplog):
    monkeypatch.setattr(fonts, 'get_closest_atlas', lambda size: (size, None))
    font = shaderfont.ShaderBitmapFont(size=16)
    with caplog.at_level(logging.ERROR, logger=shaderfont.log.name):
        assert [font._ensure_initialized() for _ in range(3)] == [False, False, False]
    assert len([record for record in caplog.records if record.levelno == logging.ERROR]) == 1
