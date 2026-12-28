"""A ``--dist loadgroup`` run carries on past a worker that dies."""
import textwrap

import pytest

pytest.importorskip('xdist')

from OpenGLContext.testing import groups  # noqa: E402 - only with xdist installed

#: The end-to-end case runs pytest on a file it writes.
pytest_plugins = ['pytester']


class Worker:
    """What the scheduler sees of a worker: an id, the tests sent and a shutdown."""

    def __init__(self, name):
        self.gateway = type('Gateway', (), {'id': name})()
        self.sent = []
        self.shutting_down = False

    def send_runtest_some(self, indices):
        self.sent.extend(indices)

    def shutdown(self):
        self.shutting_down = True

    def __repr__(self):
        return '<Worker %s>' % self.gateway.id


class Config:
    """The two settings the scheduler reads."""

    option = type('Option', (), {'loadscopereorder': True})()

    def __init__(self, workers, dist='loadgroup'):
        self._values = {'tx': ['%d*popen' % workers], 'dist': dist}

    def getvalue(self, name):
        return self._values[name]


COLLECTION = [
    'test_h.py::test_%d@h' % index for index in range(5)
] + ['test_g.py::test_a@g', 'test_g.py::test_b@g'] + [
    'test_k.py::test_%d' % index for index in range(4)
]


def started(*names):
    """A scheduler whose workers have collected COLLECTION and been given work."""
    scheduler = groups.GroupScheduling(Config(len(names)))
    workers = [Worker(name) for name in names]
    for worker in workers:
        scheduler.add_node(worker)
        scheduler.add_node_collection(worker, COLLECTION)
    scheduler.schedule()
    return scheduler, workers


def pending(scheduler, worker):
    return scheduler._pending_of(scheduler.assigned_work[worker])


def can_run(scheduler, worker):
    """A worker runs a test only once it has the next one, or has been told to stop."""
    return worker.shutting_down or pending(scheduler, worker) >= 2


def finish(scheduler, worker, nodeid):
    scheduler.mark_test_complete(worker, COLLECTION.index(nodeid))


def replace(scheduler):
    replacement = Worker('gw9')
    scheduler.add_node(replacement)
    scheduler.add_node_collection(replacement, COLLECTION)
    scheduler.schedule()
    return replacement


class TestAWorkerThatDies:
    def test_the_test_it_died_in_is_not_run_again(self):
        scheduler, (first, second) = started('gw0', 'gw1')
        dying = 'test_g.py::test_a@g'
        assert COLLECTION.index(dying) in second.sent
        assert scheduler.remove_node(second) == dying
        replacement = replace(scheduler)
        assert COLLECTION.index(dying) not in first.sent + replacement.sent
        rest = 'test_g.py::test_b@g'
        assert COLLECTION.index(rest) in first.sent + replacement.sent or scheduler.workqueue['g'][rest] is False

    def test_a_replacement_given_one_test_can_run_it(self):
        scheduler, (first, second) = started('gw0', 'gw1')
        finish(scheduler, second, 'test_g.py::test_a@g')
        scheduler.remove_node(second)
        replacement = replace(scheduler)
        assert all(can_run(scheduler, worker) for worker in (first, replacement))

    def test_a_group_whose_every_test_has_run_is_not_given_out_again(self):
        scheduler, (first, second) = started('gw0', 'gw1')
        finish(scheduler, second, 'test_g.py::test_a@g')
        scheduler.remove_node(second)
        assert 'g' not in scheduler.workqueue

    def test_a_second_death_while_the_replacement_collects_is_survived(self):
        scheduler, (first, second) = started('gw0', 'gw1')
        scheduler.remove_node(second)
        replacement = Worker('gw9')
        scheduler.add_node(replacement)
        scheduler.remove_node(first)
        scheduler.add_node_collection(replacement, COLLECTION)
        scheduler.schedule()
        assert can_run(scheduler, replacement)
        assert replacement.sent

    def test_a_worker_that_finished_its_work_is_removed_quietly(self):
        scheduler, (first, second) = started('gw0', 'gw1')
        while pending(scheduler, second):
            unit = next(unit for unit in scheduler.assigned_work[second].values() if not all(unit.values()))
            finish(scheduler, second, next(nodeid for nodeid, done in unit.items() if not done))
        assert scheduler.remove_node(second) is None


class TestTheGivingOut:
    def test_every_worker_can_run_once_the_work_is_given_out(self):
        scheduler, workers = started('gw0', 'gw1', 'gw2')
        assert all(can_run(scheduler, worker) for worker in workers)

    def test_every_worker_can_run_as_the_queue_empties(self):
        scheduler, workers = started('gw0', 'gw1')
        while scheduler.workqueue or any(pending(scheduler, worker) for worker in workers):
            worker = next(worker for worker in workers if pending(scheduler, worker))
            unit = next(unit for unit in scheduler.assigned_work[worker].values() if not all(unit.values()))
            finish(scheduler, worker, next(nodeid for nodeid, done in unit.items() if not done))
            assert all(can_run(scheduler, each) or not pending(scheduler, each) for each in workers)
        assert all(worker.shutting_down for worker in workers)


class TestThePlugin:
    def test_loadgroup_is_scheduled_by_the_group_scheduler(self):
        assert type(groups.scheduler_for(Config(2), None)) is groups.GroupScheduling
        assert groups.scheduler_for(Config(2, dist='load'), None) is None

    def test_a_run_whose_worker_dies_on_the_last_test_of_a_group_finishes(self, pytester):
        pytester.makepyfile(test_dying=textwrap.dedent("""
            import os
            import time
            import pytest

            @pytest.mark.xdist_group('slow')
            @pytest.mark.parametrize('n', range(5))
            def test_slow(n):
                time.sleep(1.0)

            @pytest.mark.xdist_group('dying')
            def test_lives():
                pass

            @pytest.mark.xdist_group('dying')
            def test_dies():
                os._exit(1)
        """))
        result = pytester.runpytest_subprocess(
            '-p', 'OpenGLContext.testing.plugin', '-p', 'no:randomly', '-p', 'no:cacheprovider',
            '-n', '2', '--dist', 'loadgroup', timeout=120)
        result.assert_outcomes(passed=6, failed=1)

    def test_a_run_says_what_the_worker_that_died_wrote_to_standard_error(self, pytester):
        pytester.makepyfile(test_dying=textwrap.dedent("""
            import os

            def test_speaks():
                os.write(2, b'the words of a test that passed')

            def test_dies():
                os.write(2, b'Buffer has been destroyed, aborting')
                os.abort()
        """))
        result = pytester.runpytest_subprocess(
            '-p', 'OpenGLContext.testing.plugin', '-p', 'no:randomly', '-p', 'no:cacheprovider',
            '-n', '1', '--dist', 'loadgroup', timeout=120)
        result.assert_outcomes(passed=1, failed=1)
        result.stdout.fnmatch_lines(['*what gw0 wrote to standard error in the test it died in*',
                                     'Buffer has been destroyed, aborting*'])
        result.stdout.no_fnmatch_line('*the words of a test that passed*')

    def test_a_run_with_no_descriptor_capture_goes_on_without_the_words(self, pytester):
        pytester.makepyfile(test_dying='import os\n\ndef test_dies():\n    os.abort()\n\ndef test_lives():\n    pass\n')
        result = pytester.runpytest_subprocess(
            '-p', 'OpenGLContext.testing.plugin', '-p', 'no:randomly', '-p', 'no:cacheprovider', '--capture=sys',
            '-n', '1', '--dist', 'loadgroup', timeout=120)
        result.assert_outcomes(passed=1, failed=1)
        result.stdout.no_fnmatch_line('*wrote to standard error*')

    def test_a_driver_gone_in_a_worker_stops_the_run_and_says_so(self, pytester):
        pytester.makepyfile(test_gone=textwrap.dedent("""
            import pytest
            from OpenGLContext.testing import plugin
            from OpenGLContext.testing.glcontext import DriverGone

            @pytest.mark.parametrize('n', range(40))
            def test_draws(n):
                if n == 3:
                    plugin.unavailable(DriverGone('the display server has gone away'))
        """))
        result = pytester.runpytest_subprocess(
            '-p', 'xdist', '-p', 'OpenGLContext.testing.plugin', '-n', '2', '--dist', 'loadgroup', timeout=60)
        text = result.stdout.str() + result.stderr.str()
        assert 'INTERNALERROR' not in text
        assert 'the display server has gone away' in text
        assert result.ret == pytest.ExitCode.INTERRUPTED
