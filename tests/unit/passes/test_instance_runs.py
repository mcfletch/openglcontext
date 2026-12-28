"""Neighbouring instanced groups drawn with one call: which groups run together, and what the call is given (OpenGLContext.passes.instanceruns)."""
from types import SimpleNamespace

import numpy as np

from OpenGLContext.passes import instanceruns


class TestWhichGroupsRunTogether:
    def test_neighbours_with_one_key_are_a_run(self):
        assert instanceruns.run_bounds(['a', 'a', 'a'], [1, 1, 1], 73) == [(0, 3)]

    def test_a_change_of_key_ends_a_run(self):
        assert instanceruns.run_bounds(['a', 'a', 'b', 'b', 'a'], [1] * 5, 73) == [(0, 2), (2, 4), (4, 5)]

    def test_a_group_with_no_key_is_drawn_alone_between_runs(self):
        assert instanceruns.run_bounds(['a', 'a', None, 'a', 'a'], [1] * 5, 73) == [(0, 2), (2, 3), (3, 5)]

    def test_a_run_ends_where_its_materials_would_overflow_the_array(self):
        assert instanceruns.run_bounds(['a'] * 5, [30, 30, 30, 30, 30], 73) == [(0, 2), (2, 4), (4, 5)]

    def test_a_group_with_more_materials_than_the_array_holds_is_drawn_alone(self):
        assert instanceruns.run_bounds(['a', 'a', 'a'], [1, 100, 1], 73) == [(0, 1), (1, 2), (2, 3)]

    def test_no_groups_make_no_runs(self):
        assert instanceruns.run_bounds([], [], 73) == []

    def test_every_group_is_in_one_run(self):
        keys = ['a', None, 'b', 'b', 'b', 'a', 'a']
        runs = instanceruns.run_bounds(keys, [10] * 7, 25)
        assert [at for start, stop in runs for at in range(start, stop)] == list(range(7))


class TestTheMaterialsOfARun:
    def test_the_tables_of_the_groups_follow_one_another(self):
        materials, indices = instanceruns.merge_tables([(['a', 'b'], [0, 1, 1]), (['c'], [0, 0]), (['d', 'e'], [1, 0])])
        assert materials == ['a', 'b', 'c', 'd', 'e']
        assert [list(each) for each in indices] == [[0, 1, 1], [2, 2], [4, 3]]

    def test_one_table_is_its_own(self):
        materials, indices = instanceruns.merge_tables([(['a'], [0, 0])])
        assert materials == ['a'] and [list(each) for each in indices] == [[0, 0]]


class TestTheCommandsOfARun:
    def slot(self, count, first, base):
        return SimpleNamespace(index_count=count, first_index=first, base_vertex=base)

    def test_a_command_is_a_mesh_drawn_for_its_group_s_instances(self):
        found = instanceruns.commands([self.slot(36, 100, 7), self.slot(12, 400, 90)], [5, 9])
        assert found.dtype == np.uint32 and found.shape == (2, 5)
        assert found.tolist() == [[36, 5, 100, 7, 0], [12, 9, 400, 90, 5]]

    def test_the_first_instance_of_each_is_where_the_ones_before_it_end(self):
        found = instanceruns.commands([self.slot(3, 0, 0)] * 4, [2, 3, 4, 5])
        assert found[:, 4].tolist() == [0, 2, 5, 9]
