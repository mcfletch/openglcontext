"""Whether materials are pooled is read once for a frame, not once for each draw."""
from types import SimpleNamespace

from OpenGLContext.passes import materialpool


def test_a_source_that_holds_the_answer_is_not_asked_again(monkeypatch):
    asked = []
    monkeypatch.setattr(materialpool, 'pooling', lambda source: asked.append(source) or True)
    source = SimpleNamespace(poolingNow=False)
    assert materialpool.pooled_now(source) is False
    assert asked == []


def test_a_source_that_holds_none_is_asked(monkeypatch):
    monkeypatch.setattr(materialpool, 'pooling', lambda source: True)
    assert materialpool.pooled_now(SimpleNamespace(poolingNow=None)) is True
    assert materialpool.pooled_now(SimpleNamespace()) is True


def test_the_pass_holds_the_answer_for_a_frame_and_lets_go_of_it():
    from OpenGLContext.passes._flat import FlatPass
    assert FlatPass.poolingNow is None
