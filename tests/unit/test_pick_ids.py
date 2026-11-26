"""The object ids of the id buffers keep naming a path after it has left the scene.

An id buffer is read a frame after it is drawn, and a pick in flight is read
later still, while the scene's walk drops a path the moment its node stops
being drawn. A path dropped in between must still answer the ids already
drawn, or a pointer resting on a shape that has just been switched out reads as
resting on nothing.
"""
import pytest

from OpenGLContext.passes._flat import FlatPass, SGObserver
from OpenGLContext.passes.pickids import PickIds


class Path:
    def __init__(self):
        self.broken = False


def test_a_live_id_names_its_path():
    ids, path = PickIds(), Path()
    ids[1] = path
    assert ids.get(1) is path and ids.get(2) is None and ids.get(2, []) == []


def test_a_retired_id_names_its_path_for_a_few_frames():
    ids, path = PickIds(), Path()
    ids[1] = path
    ids.retire(1)
    assert 1 not in ids
    for _ in range(PickIds.RETAIN_FRAMES - 1):
        ids.next_frame()
        assert ids.get(1) is path
    ids.next_frame()
    assert ids.get(1, []) == []


def test_retiring_an_id_not_held_is_passed_over():
    ids = PickIds()
    ids.retire(7)
    assert ids.get(7) is None


def test_an_id_is_retired_from_the_frame_it_was_dropped_in():
    ids, early, late = PickIds(), Path(), Path()
    ids[1], ids[2] = early, late
    ids.retire(1)
    ids.next_frame()
    ids.retire(2)
    for _ in range(PickIds.RETAIN_FRAMES - 1):
        ids.next_frame()
    assert ids.get(1) is None and ids.get(2) is late


def test_a_pass_keeps_a_purged_path_pickable_for_the_frames_in_flight():
    fp = FlatPass.__new__(FlatPass)
    fp._sel_id_map, fp._sel_next = None, 1
    keep, gone = Path(), Path()
    ik, ig = fp._objectIdFor(keep), fp._objectIdFor(gone)
    fp.paths = {'T': [keep, gone]}
    fp.nodePaths = {id(keep): [keep], id(gone): [gone]}
    gone.broken = True
    SGObserver.purge(fp)
    ids = fp._selectionIdMap()
    assert ids.get(ig) is gone and ids.get(ik) is keep
    for _ in range(PickIds.RETAIN_FRAMES):
        fp._selectionIdMap().next_frame()
    assert ids.get(ig) is None and ids.get(ik) is keep


def test_the_retention_covers_the_picks_a_pass_leaves_in_flight():
    from OpenGLContext.passes.asyncpick import _AsyncPickMixin
    assert PickIds.RETAIN_FRAMES > _AsyncPickMixin._ASYNC_MAX_INFLIGHT


@pytest.mark.parametrize('frames', [0, 1])
def test_a_new_id_is_never_a_retired_one(frames):
    fp = FlatPass.__new__(FlatPass)
    fp._sel_id_map, fp._sel_next = None, 1
    first = Path()
    old = fp._objectIdFor(first)
    fp._selectionIdMap().retire(old)
    for _ in range(frames):
        fp._selectionIdMap().next_frame()
    assert fp._objectIdFor(Path()) != old
