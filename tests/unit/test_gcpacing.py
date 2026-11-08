"""Freezing what is loaded keeps it out of the collector's work."""
import gc

from OpenGLContext import gcpacing


class _Cycle:
    def __init__(self):
        self.me = self


def test_freezing_puts_the_live_objects_out_of_the_collectors_reach():
    held = [_Cycle() for _ in range(50)]
    before = gcpacing.frozen()
    try:
        frozen = gcpacing.freeze_loaded()
        assert frozen >= 50
        assert gcpacing.frozen() == before + frozen
    finally:
        gc.unfreeze()
    assert held


def test_garbage_made_before_the_freeze_is_collected_by_it():
    import weakref
    garbage = weakref.ref(_Cycle())
    try:
        gcpacing.freeze_loaded()
        assert garbage() is None
    finally:
        gc.unfreeze()
