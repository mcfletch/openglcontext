"""Freezing what is loaded keeps it out of the collector's work."""
import gc
import sys

import pytest

from OpenGLContext import gcpacing


class _Cycle:
    def __init__(self):
        self.me = self


def test_freezing_puts_the_live_objects_out_of_the_collectors_reach():
    held = [_Cycle() for _ in range(50)]
    # A collection can free frozen objects and freezes the immortal ones it meets, so it is made before the count is read.
    gc.collect()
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
    first = gcpacing.switch_often()
    try:
        assert sys.getswitchinterval() == pytest.approx(gcpacing.SWITCH_SECONDS)
        assert gcpacing.switch_often(first) == pytest.approx(gcpacing.SWITCH_SECONDS)
        assert sys.getswitchinterval() == pytest.approx(first)
    finally:
        sys.setswitchinterval(first)


def test_a_program_freezes_and_paces_on_the_frame_it_names():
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


def test_a_world_put_away_is_collected_where_the_next_one_is_made():
    import weakref

    before, interval = gc.get_threshold(), sys.getswitchinterval()
    pacing = gcpacing.Pacing(settle=2, between_frames=False)
    try:
        world = _Cycle()
        gone = weakref.ref(world)
        pacing.loaded()
        assert pacing.frame() is False
        assert pacing.frame() is True
        del world
        gc.collect()
        assert gone() is not None
        pacing.unloaded()
        assert pacing.loaded_objects is None and pacing.frozen is None
        pacing.loaded()
        assert gone() is None
        assert [pacing.frame(), pacing.frame()] == [False, True]
    finally:
        gc.unfreeze()
        gc.set_threshold(*before)
        sys.setswitchinterval(interval)


def test_a_world_made_in_a_loading_block_has_no_collection_in_it_and_is_frozen_after_it():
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


def test_a_program_that_collects_between_frames_has_none_but_those_and_the_older_generation_after_every_few_young_ones(monkeypatch):
    interval = sys.getswitchinterval()
    before = gc.get_threshold()
    collected = []
    real = gc.collect
    monkeypatch.setattr(gc, 'collect', lambda generation=2: collected.append(generation) or real(generation))
    pacing = gcpacing.Pacing(settle=1, between_frames=True, young=2, older=3)
    try:
        assert gcpacing.collect_between_frames() == 0.0 and collected == [], 'nothing is collected before the program has paced'
        pacing.frame()
        collected.clear()
        assert gc.get_threshold() == gcpacing.BETWEEN_FRAMES
        spent = [gcpacing.collect_between_frames() for _ in range(12)]
        assert collected == [0, 0, 1, 0, 0, 1], 'a young collection every second frame, an older after every third young one: %r' % (collected,)
        assert [bool(each) for each in spent] == [False, True] * 6
    finally:
        gcpacing.Pacing(settle=1, between_frames=False).frame()
        gc.unfreeze()
        gc.set_threshold(*before)
        sys.setswitchinterval(interval)
    assert gcpacing.collect_between_frames() == 0.0, 'a program that paces without it collects no more at the boundaries'


def test_the_boundary_collection_is_off_unless_the_environment_asks(monkeypatch):
    from OpenGLContext import renderoptions

    monkeypatch.delenv('OPENGLCONTEXT_GC_BETWEEN_FRAMES', raising=False)
    renderoptions.reset_env_cache()
    assert gcpacing.Pacing().between_frames is False
    monkeypatch.setenv('OPENGLCONTEXT_GC_BETWEEN_FRAMES', '1')
    renderoptions.reset_env_cache()
    assert gcpacing.Pacing().between_frames is True
    monkeypatch.delenv('OPENGLCONTEXT_GC_BETWEEN_FRAMES')
    renderoptions.reset_env_cache()


class TestSettling:
    @pytest.fixture(autouse=True)
    def thresholds(self):
        before = gc.get_threshold()
        yield
        gc.set_threshold(*before)
        gc.unfreeze()

    def test_the_collector_is_paced_from_the_first_update_whether_or_not_the_world_has_arrived(self):
        settling = gcpacing.Settling(3)
        assert settling.update(False, lambda: True) is None
        assert gc.get_threshold() == gcpacing.PACED

    def test_nothing_is_frozen_until_the_source_has_stayed_settled(self):
        settling = gcpacing.Settling(3)
        answers = iter([True, True, False, True, True, True])
        results = [settling.update(True, lambda: next(answers)) for _ in range(6)]
        assert results[:5] == [None] * 5, 'a source that stopped being settled starts the count over'
        assert isinstance(results[5], int) and settling.frozen == results[5]

    def test_a_world_that_has_not_arrived_is_not_asked_whether_it_settled(self):
        settling = gcpacing.Settling(1)

        def asked():
            raise AssertionError('asked')

        assert settling.update(False, asked) is None

    def test_once_frozen_it_does_nothing_more(self):
        settling = gcpacing.Settling(1)
        assert settling.update(True, lambda: True) is not None
        assert settling.update(True, lambda: True) is None
