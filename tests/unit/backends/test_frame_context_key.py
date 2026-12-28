"""The GL context's key is asked of the driver once for a frame, not once for each draw.

A draw looks a context's entries up by the key of the context that is current,
and the key is a call into the driver's platform library.  A frame draws on one
context, so the pass asks once as the frame begins.
"""
import pytest

from OpenGLContext import contextresources
from OpenGLContext.render import backend as render_backend


class Counting:
    """A backend that names one context and counts the times it is asked"""

    def __init__(self):
        self.asked = 0
        self.handle = 0x1234

    def context_key(self):
        self.asked += 1
        return self.handle


def with_backend(monkeypatch):
    backend = Counting()
    monkeypatch.setattr(render_backend, 'current', lambda: backend)
    return backend


def test_a_frame_asks_the_driver_once(monkeypatch):
    backend = with_backend(monkeypatch)
    with contextresources.frame_key():
        keys = [contextresources.context_key() for _ in range(50)]
    assert backend.asked == 1
    assert all(key == keys[0] for key in keys) and keys[0].handle == 0x1234


def test_outside_a_frame_every_ask_reaches_the_driver(monkeypatch):
    backend = with_backend(monkeypatch)
    for _ in range(3):
        contextresources.context_key()
    assert backend.asked == 3


def test_a_frame_ends_with_the_block_even_when_it_fails(monkeypatch):
    backend = with_backend(monkeypatch)
    with pytest.raises(RuntimeError):
        with contextresources.frame_key():
            raise RuntimeError
    backend.handle = 0x5678
    assert contextresources.context_key().handle == 0x5678


def test_a_context_being_announced_as_lost_is_still_named(monkeypatch):
    with_backend(monkeypatch)
    lost = contextresources.key_for(0x9999)
    seen = []
    contextresources.on_context_lost(lambda: seen.append(contextresources.context_key()))
    try:
        with contextresources.frame_key():
            contextresources.context_lost(lost)
    finally:
        contextresources._callbacks.pop()
    assert seen == [lost]


def test_a_frame_with_no_context_remembers_none(monkeypatch):
    monkeypatch.setattr(render_backend, 'current', lambda: type('B', (), {'context_key': lambda self: None})())
    with contextresources.frame_key():
        assert contextresources.context_key() is None
