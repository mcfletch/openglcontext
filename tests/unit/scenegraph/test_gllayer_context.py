"""A GLLayer's GL objects are deleted when their context is lost, and never answered to a context that reuses its handle."""
import gc

import pytest

from OpenGLContext import contextresources
from OpenGLContext.scenegraph.instancedgl import GLLayer


class _Layer(GLLayer):
    def __init__(self):
        self.made = 0
        self.disposed = 0

    def _init_gl(self):
        self.made += 1
        self._gl = object()

    def dispose(self):
        self.disposed += 1
        self._gl = None


@pytest.fixture
def current(monkeypatch):
    """The key ``context_key`` answers, set by ``current.handle = ...``"""
    class Current:
        handle = 1
    holder = Current()
    monkeypatch.setattr(contextresources, '_current_key',
                        lambda: contextresources.key_for(holder.handle) if holder.handle is not None else None)
    return holder


def test_a_layer_is_made_once_for_the_context_it_draws_in(current):
    layer = _Layer()
    assert layer.ensure_gl() and layer.ensure_gl()
    assert layer.made == 1


def test_a_layer_deletes_its_objects_when_its_context_is_lost(current):
    layer = _Layer()
    layer.ensure_gl()
    contextresources.context_lost()
    assert layer.disposed == 1
    assert layer._gl is None


def test_a_layer_made_again_by_a_context_at_the_lost_one_s_address_is_made_afresh(current):
    layer = _Layer()
    layer.ensure_gl()
    contextresources.context_lost()
    layer.ensure_gl()
    assert layer.made == 2


def test_a_lost_context_that_is_not_current_has_its_objects_dropped_not_deleted(current):
    layer = _Layer()
    layer.ensure_gl()
    current.handle = 2
    contextresources.context_lost(contextresources.key_for(1))
    assert layer.disposed == 0
    assert layer._gl is None
    assert layer.ensure_gl()
    assert layer.made == 2


def test_the_loss_of_another_context_leaves_a_layer_alone(current):
    layer = _Layer()
    layer.ensure_gl()
    contextresources.context_lost(contextresources.key_for(7))
    assert layer.disposed == 0
    assert layer._gl is not None


def test_a_collected_layer_is_not_held_by_the_registry(current):
    import weakref
    layer = _Layer()
    layer.ensure_gl()
    ref = weakref.ref(layer)
    del layer
    gc.collect()
    assert ref() is None
