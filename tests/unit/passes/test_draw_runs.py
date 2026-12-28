"""Runs of opaque draws made with one multi-draw: which neighbouring shapes form one, and the records the draw reads"""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from OpenGLContext.passes import drawruns


def _pool() -> SimpleNamespace:
    return SimpleNamespace(vao=object())


def _planned(*, state='s', binds=(), pool=None, solid=True, negative=False, variant=None, page='p', slot_index=0,
             first=0, count=3, base=0, own=None, sliced=True):
    """The parts of a Planned a run is formed from"""
    slot = SimpleNamespace(pool=pool or _POOL, first_index=first, index_count=count, base_vertex=base) if sliced else None
    piece = SimpleNamespace(slot=slot, solid=solid)
    return SimpleNamespace(state=state, fit=SimpleNamespace(binds=binds), piece=piece, negative=negative, variant=variant,
                           page=page, slot_index=slot_index, own=own)


_POOL = _pool()


def _runs(rows, **named):
    return drawruns.form_runs(rows, key_of=drawruns.run_key, **named)


class TestFormingRuns:
    def test_neighbours_that_set_the_program_alike_are_one_run(self):
        rows = [_planned(first=0), _planned(first=3), _planned(first=6)]
        assert _runs(rows) == [(0, 3)]

    def test_a_run_of_one_is_no_run(self):
        assert _runs([_planned()]) == []

    @pytest.mark.parametrize('change', [
        {'state': 'other'}, {'binds': ((0, 7),)}, {'solid': False}, {'negative': True}, {'variant': 'v'}, {'page': 'q'},
        {'pool': SimpleNamespace(vao=object())},
    ])
    def test_a_row_that_differs_in_what_a_run_shares_starts_another(self, change):
        rows = [_planned(), _planned(), _planned(**change), _planned(**change)]
        assert _runs(rows) == [(0, 2), (2, 4)]

    def test_materials_of_one_page_make_one_run(self):
        rows = [_planned(slot_index=0), _planned(slot_index=1), _planned(slot_index=5)]
        assert _runs(rows) == [(0, 3)]

    def test_a_row_drawn_otherwise_ends_the_run_and_starts_none(self):
        rows = [_planned(), _planned(), None, _planned(), _planned(own=object()), _planned(sliced=False), _planned(), _planned()]
        assert _runs(rows) == [(0, 2), (6, 8)]

    def test_rows_that_the_zones_reach_differently_are_apart(self):
        rows = [_planned(), _planned(), _planned(), _planned()]
        assert _runs(rows, apart=['a', 'a', 'b', 'b']) == [(0, 2), (2, 4)]

    def test_a_row_holding_its_key_is_not_asked_for_it_again(self):
        row = _planned()
        row.run = ('held',)
        assert drawruns.run_key(row) == ('held',)
        row.run = None
        assert drawruns.run_key(row) is None

    def test_the_runs_of_keys_are_those_of_the_rows_they_are_made_from(self):
        rows = [_planned(), _planned(), None, _planned(variant='v'), _planned(variant='v'), _planned(variant='v')]
        keys = drawruns.run_keys(rows, apart=['a', 'a', 'a', 'a', 'b', 'b'])
        assert keys[2] is None
        assert drawruns.runs_of(keys) == _runs(rows, apart=['a', 'a', 'a', 'a', 'b', 'b']) == [(0, 2), (4, 6)]

    def test_a_run_is_cut_at_the_most_draws_one_call_is_given(self):
        assert drawruns.runs_of(['k'] * 5, most=2) == [(0, 2), (2, 4)]

    def test_a_row_the_frame_leaves_out_of_runs_ends_one(self):
        rows = [_planned(), _planned(), _planned(), _planned()]
        assert _runs(rows, allowed=[True, True, False, True]) == [(0, 2)]

    def test_a_run_is_cut_at_the_most_draws_it_may_hold(self):
        rows = [_planned() for _ in range(10)]
        assert _runs(rows, most=4) == [(0, 4), (4, 8), (8, 10)]


class TestArguments:
    def test_the_multi_draw_reads_each_meshs_range(self):
        rows = [_planned(first=0, count=3, base=0), _planned(first=3, count=6, base=10), _planned(first=9, count=3, base=30)]
        counts, firsts, bases = drawruns.run_arguments(rows)
        assert (counts, firsts, bases) == ([3, 6, 3], [0, 3, 9], [0, 10, 30])


class TestRecords:
    def test_a_record_is_the_modelview_the_one_before_and_the_material(self):
        now = np.arange(32, dtype=np.float32).reshape(2, 4, 4)
        before = now + 100
        packed = drawruns.pack_draw_records(now, before, [4, 7])
        assert packed.shape == (2, drawruns.RECORD_TEXELS * 4)
        assert packed.dtype == np.float32
        assert np.array_equal(packed[1, :16].reshape(4, 4), now[1])
        assert np.array_equal(packed[1, 16:32].reshape(4, 4), before[1])
        assert packed[0, 32] == 4 and packed[1, 32] == 7

    def test_a_frame_without_motion_is_its_own_before(self):
        now = np.arange(16, dtype=np.float32).reshape(1, 4, 4)
        packed = drawruns.pack_draw_records(now, None, [0])
        assert np.array_equal(packed[0, 16:32], packed[0, :16])

    def test_a_material_index_survives_the_float_it_is_stored_as(self):
        now = np.zeros((1, 4, 4), np.float32)
        packed = drawruns.pack_draw_records(now, None, [(1 << 24) - 1])
        assert int(packed[0, 32]) == (1 << 24) - 1
