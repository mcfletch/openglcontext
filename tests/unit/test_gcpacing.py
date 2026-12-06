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


def test_pacing_raises_the_thresholds_and_gives_back_the_ones_it_replaced():
    before = gcpacing.pace()
    try:
        assert gc.get_threshold() == gcpacing.PACED
        assert gcpacing.pace(before) == gcpacing.PACED
        assert gc.get_threshold() == before
    finally:
        gc.set_threshold(*before)


def test_a_program_freezes_and_paces_on_the_frame_it_names():
    before, frozen = gc.get_threshold(), gcpacing.frozen()
    pacing = gcpacing.Pacing(settle=3)
    try:
        assert [pacing.frame() for _ in range(5)] == [False, False, True, False, False]
        assert pacing.frozen is not None and gcpacing.frozen() >= frozen
        assert gc.get_threshold() == gcpacing.PACED
    finally:
        gc.unfreeze()
        gc.set_threshold(*before)
