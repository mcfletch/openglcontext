"""Which contexts hold drawables of a parsed tile scene, and a context that closed holding one."""
import gc
import weakref

from OpenGLContext.loaders.tiles3d.gltf_uploader import _Holders
from OpenGLContext.scenegraph.group import Group


class _Window:
    """Stands for a context."""


def test_the_last_drawable_of_a_context_is_the_last_there():
    holders, group, first, second = _Holders(), Group(), _Window(), _Window()
    assert holders.hold(group, first)
    assert not holders.hold(group, first)
    assert not holders.hold(group, second)
    assert not holders.let_go(group, first)
    assert holders.let_go(group, first)
    assert holders.let_go(group, second)


def test_a_closed_context_is_let_go_of():
    holders, group, window = _Holders(), Group(), _Window()
    holders.hold(group, window)
    gone = weakref.ref(window)
    del window
    gc.collect()
    assert gone() is None
    assert holders.hold(group, _Window()), 'the closed context still counts as a holder'


def test_a_scene_is_held_with_no_context_current():
    holders, group = _Holders(), Group()
    assert holders.hold(group, None)
    assert holders.let_go(group, None)
