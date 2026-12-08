"""Freezing what is loaded keeps it out of the collector's work."""
import gc

import pytest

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


def test_the_interpreter_is_handed_between_threads_more_often_and_the_old_interval_given_back():
    import sys

    first = gcpacing.switch_often()
    try:
        assert sys.getswitchinterval() == pytest.approx(gcpacing.SWITCH_SECONDS)
        assert gcpacing.switch_often(first) == pytest.approx(gcpacing.SWITCH_SECONDS)
        assert sys.getswitchinterval() == pytest.approx(first)
    finally:
        sys.setswitchinterval(first)


def test_a_program_freezes_and_paces_on_the_frame_it_names():
    import sys

    interval = sys.getswitchinterval()
    before, frozen = gc.get_threshold(), gcpacing.frozen()
    pacing = gcpacing.Pacing(settle=3)
    try:
        assert [pacing.frame() for _ in range(5)] == [False, False, True, False, False]
        assert pacing.frozen is not None and gcpacing.frozen() >= frozen
        assert gc.get_threshold() == gcpacing.PACED
        assert sys.getswitchinterval() == pytest.approx(gcpacing.SWITCH_SECONDS)
    finally:
        gc.unfreeze()
        gc.set_threshold(*before)
        sys.setswitchinterval(interval)


def test_a_program_freezes_what_it_holds_where_its_world_is_made_and_again_after_frames_that_were_ready():
    import sys

    interval = sys.getswitchinterval()
    before = gc.get_threshold()
    pacing = gcpacing.Pacing(settle=3)
    try:
        made = [object() for _ in range(5)] and [[n] for n in range(500)]
        assert pacing.loaded() > 0 and pacing.loaded_objects is not None and gcpacing.frozen() > 0
        assert gc.get_threshold() == gcpacing.PACED
        assert made and pacing.frozen is None
        assert [pacing.frame(ready) for ready in (True, True, False, True, True, True)] == [False, False, False, False, False, True]
        assert pacing.frozen is not None
    finally:
        gc.unfreeze()
        gc.set_threshold(*before)
        sys.setswitchinterval(interval)


def test_a_world_made_in_a_loading_block_has_no_collection_in_it_and_is_frozen_after_it():
    import sys

    interval = sys.getswitchinterval()
    before = gc.get_threshold()
    pacing = gcpacing.Pacing()
    seen = []
    gc.callbacks.append(lambda phase, info: seen.append(phase) if phase == 'start' else None)
    try:
        with pacing.loading():
            assert not gc.isenabled()
            seen.clear()
            made = [[n] for n in range(5000)]
            assert seen == []
        assert gc.isenabled() and pacing.loaded_objects is not None and made
        with pytest.raises(RuntimeError), pacing.loading():
            raise RuntimeError('the world did not load')
        assert gc.isenabled()
    finally:
        gc.callbacks.pop()
        gc.unfreeze()
        gc.set_threshold(*before)
        sys.setswitchinterval(interval)


def test_a_frame_that_freezes_what_the_first_frames_made_collects_the_young_generations_only(monkeypatch):
    """A full collection scans every object made since the world was frozen, which the first frames' statics and pictures are, and takes
    a second in a frame; the freeze on the settled frame leaves the older generations' garbage in what it freezes."""
    import sys

    asked = []
    collect = gc.collect
    monkeypatch.setattr(gcpacing.gc, 'collect', lambda generation=2: asked.append(generation) or collect(generation))
    interval = sys.getswitchinterval()
    before = gc.get_threshold()
    pacing = gcpacing.Pacing(settle=3)
    try:
        pacing.loaded()
        assert asked == [2], 'the world is collected whole where it is made'
        asked.clear()
        assert [pacing.frame() for _ in range(3)] == [False, False, True]
        assert asked and max(asked) <= 1
        assert pacing.frozen is not None
    finally:
        gc.unfreeze()
        gc.set_threshold(*before)
        sys.setswitchinterval(interval)


def test_what_the_young_collection_leaves_is_frozen_with_what_survives_it():
    held = [_Cycle() for _ in range(50)]
    before = gcpacing.frozen()
    try:
        frozen = gcpacing.freeze_settled()
        assert frozen >= 50
        assert gcpacing.frozen() == before + frozen
    finally:
        gc.unfreeze()
    assert held
