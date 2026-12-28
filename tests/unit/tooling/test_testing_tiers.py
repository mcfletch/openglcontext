"""Choosing the tests of a tier from what each one costs."""
import json

import pytest

from OpenGLContext.testing import tiers

#: The plugin tests run pytest on files they write.
pytest_plugins = ['pytester']


def costs(**by_file):
    """Measured seconds of ``file::test_n`` ids, from lists of seconds by file."""
    spent = {}
    for name, seconds in by_file.items():
        for index, cost in enumerate(seconds):
            spent['tests/unit/test_%s.py::test_%d' % (name, index)] = cost
    return spent


def choose(spent, collected=None, **tier):
    return tiers.choose(collected if collected is not None else spent, tiers.CostTable.measured(spent), **tier)


class TestChoosing:
    def test_every_file_is_represented_by_its_cheapest_test(self):
        spent = costs(a=[3.0, 1.0, 2.0], b=[0.5, 4.0])
        assert choose(spent, budget=1.5) == ['tests/unit/test_a.py::test_1', 'tests/unit/test_b.py::test_0']

    def test_the_cheapest_files_come_first_when_not_every_file_fits(self):
        spent = costs(a=[3.0], b=[0.5], c=[1.0])
        assert set(choose(spent, budget=1.6)) == {'tests/unit/test_b.py::test_0', 'tests/unit/test_c.py::test_0'}

    def test_tests_at_or_under_the_cheap_limit_are_all_chosen(self):
        spent = costs(a=[0.5, 0.5, 0.5, 5.0])
        assert set(choose(spent, budget=2.0, cheap=0.5)) == {'tests/unit/test_a.py::test_%d' % n for n in range(3)}

    def test_the_rest_of_the_budget_is_a_sample_that_fits(self):
        spent = costs(a=[1.0] * 50)
        chosen = choose(spent, budget=10.0)
        assert len(chosen) == 10

    def test_the_sample_is_the_same_for_the_same_seed_and_differs_for_another(self):
        spent = costs(a=[1.0] * 50)
        first = choose(spent, budget=10.0, seed=1)
        assert choose(spent, budget=10.0, seed=1) == first
        assert choose(spent, budget=10.0, seed=2) != first

    def test_the_tests_that_reach_the_most_code_come_before_the_sample(self):
        names = ['a.py::test_%d' % number for number in range(50)]
        table = tiers.CostTable(tests=dict.fromkeys(names, 1.0), reach=['gone.py::test_x', names[40], names[7], names[30]])
        assert set(tiers.choose(names, table, budget=3.0)) == {names[0], names[40], names[7]}

    def test_the_chosen_tests_keep_the_order_they_were_collected_in(self):
        spent = costs(a=[0.2, 0.2, 0.2])
        collected = list(reversed(list(spent)))
        assert choose(spent, collected, budget=1.0) == collected

    def test_a_test_dearer_than_the_tier_allows_is_not_in_its_sample(self):
        spent = costs(a=[0.1, 100.0, 1.0, 1.0])
        chosen = choose(spent, budget=1000.0, dearest=60.0)
        assert 'tests/unit/test_a.py::test_1' not in chosen
        assert len(chosen) == 3

    def test_a_file_of_only_dear_tests_is_still_represented_by_its_cheapest(self):
        spent = costs(a=[0.1], b=[200.0, 90.0])
        assert choose(spent, budget=1000.0, dearest=60.0) == ['tests/unit/test_a.py::test_0', 'tests/unit/test_b.py::test_1']

    def test_a_parametrised_test_is_costed_by_its_own_id(self):
        spent = {'tests/unit/test_a.py::test_x[one]': 1.0, 'tests/unit/test_a.py::test_x[two]': 9.0}
        assert choose(spent, budget=2.0) == ['tests/unit/test_a.py::test_x[one]']


class TestCosting:
    @pytest.mark.parametrize('collected, bare', [
        ('a.py::test_x', 'a.py::test_x'), ('a.py::test_x@slow', 'a.py::test_x'), ('a.py::test_x[b@c]', 'a.py::test_x[b@c]'),
        ('a.py::test_x[box]@parity: box', 'a.py::test_x[box]')])
    def test_the_group_of_a_loadgroup_run_is_no_part_of_a_test_s_id(self, collected, bare):
        assert tiers.bare_id(collected) == bare
        table = tiers.CostTable.measured({collected: 3.0})
        assert table.cost(collected) == table.cost(bare) == 3.0
        table.reach = [bare]
        assert tiers.choose(['a.py::test_a', collected], table, budget=10.0) == ['a.py::test_a', collected]

    def test_a_test_of_a_tenth_of_a_second_or_more_has_its_own_entry(self):
        table = tiers.CostTable.measured(costs(a=[2.0, 0.01, 0.03]))
        assert table.tests == {'tests/unit/test_a.py::test_0': 2.0}
        assert table.cost('tests/unit/test_a.py::test_0') == 2.0

    def test_the_cheap_tests_of_a_file_cost_their_mean(self):
        table = tiers.CostTable.measured(costs(a=[2.0, 0.01, 0.03]))
        assert table.cost('tests/unit/test_a.py::test_1') == pytest.approx(0.02)
        assert table.cost('tests/unit/test_a.py::test_new') == pytest.approx(0.02)

    def test_a_new_test_of_a_file_with_only_dear_tests_costs_their_mean(self):
        table = tiers.CostTable.measured(costs(a=[2.0, 4.0]))
        assert table.cost('tests/unit/test_a.py::test_new') == pytest.approx(3.0)

    def test_a_test_of_a_file_the_table_does_not_know_costs_the_default(self):
        assert tiers.CostTable().cost('tests/unit/test_new.py::test_it') == tiers.UNKNOWN_COST

    def test_an_update_replaces_what_it_measured_and_keeps_the_rest(self):
        table = tiers.CostTable.measured(costs(a=[2.0, 3.0, 0.01], b=[0.02]))
        later = table.updated({'tests/unit/test_a.py::test_0': 5.0, 'tests/unit/test_a.py::test_2': 0.05})
        assert later.cost('tests/unit/test_a.py::test_0') == 5.0
        assert later.cost('tests/unit/test_a.py::test_1') == 3.0
        assert later.cost('tests/unit/test_a.py::test_2') == pytest.approx(0.05)
        assert later.cost('tests/unit/test_b.py::test_0') == pytest.approx(0.02)

    def test_a_test_that_got_cheaper_loses_its_entry(self):
        table = tiers.CostTable.measured(costs(a=[2.0, 0.01]))
        later = table.updated({'tests/unit/test_a.py::test_0': 0.03})
        assert 'tests/unit/test_a.py::test_0' not in later.tests


class TestASharedSetup:
    def test_the_setup_a_file_s_tests_share_is_its_overhead(self):
        phases = {
            'tests/unit/test_a.py::test_0': {'setup': 30.0, 'call': 1.0, 'teardown': 0.0},
            'tests/unit/test_a.py::test_1': {'setup': 0.01, 'call': 1.0, 'teardown': 0.0},
            'tests/unit/test_a.py::test_2': {'setup': 0.01, 'call': 2.0, 'teardown': 0.0},
        }
        spent, overheads = tiers.split_setup(phases)
        assert overheads == {'tests/unit/test_a.py': pytest.approx(29.99)}
        assert spent == {'tests/unit/test_a.py::test_0': pytest.approx(1.01), 'tests/unit/test_a.py::test_1': pytest.approx(1.01),
                         'tests/unit/test_a.py::test_2': pytest.approx(2.01)}

    def test_a_file_whose_tests_each_set_up_alike_has_no_overhead(self):
        phases = {'tests/unit/test_a.py::test_%d' % n: {'setup': 0.5, 'call': 1.0, 'teardown': 0.1} for n in range(3)}
        spent, overheads = tiers.split_setup(phases)
        assert overheads == {}
        assert list(spent.values()) == [pytest.approx(1.6)] * 3

    def test_choosing_a_file_s_first_test_pays_its_overhead(self):
        table = tiers.CostTable.measured(costs(a=[1.0, 1.0], b=[1.0]), {'tests/unit/test_a.py': 30.0})
        assert tiers.choose([*costs(a=[1.0, 1.0], b=[1.0])], table, budget=5.0) == ['tests/unit/test_b.py::test_0']
        assert len(tiers.choose([*costs(a=[1.0, 1.0], b=[1.0])], table, budget=33.0)) == 3

    def test_an_overhead_is_kept_through_the_file(self, tmp_path):
        path = tmp_path / 'costs.json'
        tiers.write_costs(path, {'tests/unit/test_a.py::test_0': 1.0}, overheads={'tests/unit/test_a.py': 30.0})
        assert tiers.read_costs(path).overheads == {'tests/unit/test_a.py': 30.0}

    def test_recording_keeps_a_module_fixture_apart(self, pytester):
        pytester.makepyfile(test_some="""
            import time, pytest
            @pytest.fixture(scope='module')
            def shared():
                time.sleep(0.4)
            def test_first(shared): pass
            def test_second(shared): pass
            def test_third(shared): pass
        """)
        path = pytester.path / 'costs.json'
        pytester.runpytest('-p', 'OpenGLContext.testing.plugin', '-p', 'no:randomly', '--record-costs', str(path)).assert_outcomes(passed=3)
        table = tiers.read_costs(path)
        assert table.overheads['test_some.py'] >= 0.35
        assert table.cost('test_some.py::test_first') < 0.1


class TestTheTiers:
    def test_the_canary_and_commit_tiers_have_budgets_and_full_has_none(self):
        assert tiers.TIERS['canary'].budget < tiers.TIERS['commit'].budget
        assert tiers.TIERS['full'] is None

    def test_the_commit_tier_samples_no_test_of_more_than_a_minute(self):
        assert tiers.TIERS['commit'].dearest == 60.0

    def test_an_unknown_tier_is_refused_by_name(self):
        with pytest.raises(ValueError, match='nightly'):
            tiers.tier('nightly')


class TestTheFile:
    def test_a_table_written_is_read_back_rounded(self, tmp_path):
        path = tmp_path / 'costs.json'
        tiers.write_costs(path, {'tests/unit/test_a.py::test_x': 0.012345, 'tests/unit/test_a.py::test_y': 12.3456})
        table = tiers.read_costs(path)
        assert table.tests == {'tests/unit/test_a.py::test_y': 12.35}
        assert table.files == {'tests/unit/test_a.py': 0.012}

    def test_recording_costs_again_keeps_the_reach_in_its_order(self, tmp_path):
        path = tmp_path / 'costs.json'
        tiers.write_table(path, tiers.CostTable(tests={'a.py::one': 1.0}, reach=['b.py::two', 'a.py::one']))
        tiers.write_costs(path, {'a.py::one': 2.0}, merge=True)
        assert tiers.read_costs(path) == tiers.CostTable(tests={'a.py::one': 2.0}, reach=['b.py::two', 'a.py::one'])

    def test_merging_keeps_the_costs_of_tests_this_run_did_not_measure(self, tmp_path):
        path = tmp_path / 'costs.json'
        tiers.write_costs(path, {'tests/unit/test_a.py::test_x': 1.0})
        tiers.write_costs(path, {'tests/unit/test_b.py::test_y': 2.0}, merge=True)
        assert tiers.read_costs(path).tests == {'tests/unit/test_a.py::test_x': 1.0, 'tests/unit/test_b.py::test_y': 2.0}

    def test_the_file_is_sorted_one_entry_a_line(self, tmp_path):
        path = tmp_path / 'costs.json'
        tiers.write_costs(path, {'b::y': 1.0, 'a::x': 2.0})
        text = path.read_text(encoding='utf-8')
        assert text.index('a::x') < text.index('b::y')
        assert json.loads(text)['tests'] == {'a::x': 2.0, 'b::y': 1.0}
        assert len(text.splitlines()) > 4

    def test_a_missing_table_reads_as_empty(self, tmp_path):
        assert tiers.read_costs(tmp_path / 'none.json') == tiers.CostTable()


class TestARecording:
    class Report:
        def __init__(self, nodeid, when, duration):
            self.nodeid, self.when, self.duration = nodeid, when, duration

    def recorder(self, tmp_path, now):
        from OpenGLContext.testing.plugin import CostRecorder

        return CostRecorder(str(tmp_path / 'costs.json'), every=60.0, clock=lambda: now[0])

    def report_a_test(self, recorder, nodeid, seconds):
        for when, duration in (('setup', 0.0), ('call', seconds), ('teardown', 0.0)):
            recorder.pytest_runtest_logreport(self.Report(nodeid, when, duration))

    def test_a_run_that_never_ends_keeps_what_it_measured(self, tmp_path):
        now = [0.0]
        recorder = self.recorder(tmp_path, now)
        self.report_a_test(recorder, 'test_a.py::test_one', 0.5)
        now[0] = 61.0
        self.report_a_test(recorder, 'test_a.py::test_two', 0.25)
        assert tiers.read_costs(tmp_path / 'costs.json').tests == {'test_a.py::test_one': 0.5, 'test_a.py::test_two': 0.25}

    def test_the_table_is_written_once_a_minute_while_the_run_goes(self, tmp_path):
        now = [0.0]
        recorder = self.recorder(tmp_path, now)
        self.report_a_test(recorder, 'test_a.py::test_one', 0.5)
        now[0] = 59.0
        self.report_a_test(recorder, 'test_a.py::test_two', 0.25)
        assert not (tmp_path / 'costs.json').exists()

    def test_the_end_of_the_run_writes_every_test(self, tmp_path):
        now = [0.0]
        recorder = self.recorder(tmp_path, now)
        self.report_a_test(recorder, 'test_a.py::test_one', 0.5)
        recorder.pytest_sessionfinish(None)
        assert tiers.read_costs(tmp_path / 'costs.json').tests == {'test_a.py::test_one': 0.5}


class TestThePlugin:
    def test_a_tier_run_deselects_what_the_tier_leaves_out(self, pytester):
        pytester.makepyfile(test_some="""
            def test_cheap(): pass
            def test_dear(): pass
        """)
        path = pytester.path / 'costs.json'
        tiers.write_costs(path, {'test_some.py::test_cheap': 0.01, 'test_some.py::test_dear': 500.0})
        result = pytester.runpytest('-p', 'OpenGLContext.testing.plugin', '--tier', 'canary', '--tier-costs', str(path))
        result.assert_outcomes(passed=1, deselected=1)

    def test_a_tier_chooses_from_what_marks_left(self, pytester):
        pytester.makepyfile(test_some="""
            import pytest
            def test_cheap(): pass
            @pytest.mark.skipme
            def test_marked(): pass
        """)
        pytester.makeini('[pytest]\nmarkers = skipme: a mark the run deselects\n')
        path = pytester.path / 'costs.json'
        tiers.write_costs(path, {'test_some.py::test_cheap': 0.01, 'test_some.py::test_marked': 0.01})
        result = pytester.runpytest('-p', 'OpenGLContext.testing.plugin', '--tier', 'canary', '--tier-costs', str(path),
                                    '-m', 'not skipme')
        result.assert_outcomes(passed=1, deselected=1)

    def test_the_full_tier_runs_everything(self, pytester):
        pytester.makepyfile(test_some="""
            def test_dear(): pass
        """)
        path = pytester.path / 'costs.json'
        tiers.write_costs(path, {'test_some.py::test_dear': 500.0})
        result = pytester.runpytest('-p', 'OpenGLContext.testing.plugin', '--tier-costs', str(path))
        result.assert_outcomes(passed=1)

    def test_recording_writes_what_each_test_cost(self, pytester):
        pytester.makepyfile(test_some="""
            import time
            def test_cheap(): pass
            def test_dear(): time.sleep(0.15)
        """)
        path = pytester.path / 'costs.json'
        result = pytester.runpytest('-p', 'OpenGLContext.testing.plugin', '--record-costs', str(path))
        result.assert_outcomes(passed=2)
        table = tiers.read_costs(path)
        assert set(table.tests) == {'test_some.py::test_dear'}
        assert set(table.files) == {'test_some.py'}
