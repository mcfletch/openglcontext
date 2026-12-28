"""scripts/coverage_pass.py measures a command and the Python processes it starts, and reports by package"""
import datetime
import importlib.util
import json
import os
import sys

import pytest

from OpenGLContext.testing.paths import tests_root
from OpenGLContext.testing.subprocess_runner import build_command
from tests.helpers import script_suite

coverage = pytest.importorskip('coverage')

SCRIPT = tests_root(__file__).parent / 'scripts' / 'coverage_pass.py'
spec = importlib.util.spec_from_file_location('coverage_pass', SCRIPT)
coverage_pass = importlib.util.module_from_spec(spec)
spec.loader.exec_module(coverage_pass)

MODULE = '''
def in_the_parent():
    return 1

def in_the_child():
    return 2

def in_neither():
    return 3
'''
PARENT = '''
import subprocess, sys
import measured_example.part as part
part.in_the_parent()
subprocess.run([sys.executable, '-c', 'import measured_example.part as part; part.in_the_child()'], check=True)
'''


@pytest.fixture
def example(tmp_path, monkeypatch):
    package = tmp_path / 'measured_example'
    package.mkdir()
    (package / '__init__.py').write_text('')
    (package / 'part.py').write_text(MODULE)
    monkeypatch.setenv('PYTHONPATH', str(tmp_path))
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_a_function_only_a_child_process_runs_is_covered(example):
    directory = coverage_pass.new_directory('try', datetime.datetime(2026, 1, 2, 3, 4, 5), example / 'reports')
    assert directory.name == '20260102-030405-try'
    assert coverage_pass.measure(directory, [sys.executable, '-c', PARENT], package='measured_example') == 0
    coverage_pass.write_reports(directory)
    files = json.loads((directory / 'coverage.json').read_text())['files']
    (found,) = [each for path, each in files.items() if path.endswith('part.py')]
    ran = {name for name, each in found['functions'].items() if name and each['summary']['covered_lines']}
    assert ran == {'in_the_parent', 'in_the_child'}
    assert (directory / 'html' / 'index.html').is_file() and (directory / 'coverage.xml').is_file()


def test_two_runs_are_reported_as_one(example):
    runs = []
    for name in ('in_the_parent', 'in_the_child'):
        runs.append(coverage_pass.new_directory(name, datetime.datetime(2026, 1, 2, 3, 4, 5), example / 'reports'))
        command = [sys.executable, '-c', 'import measured_example.part as part; part.%s()' % name]
        assert coverage_pass.measure(runs[-1], command, package='measured_example') == 0
        coverage_pass.write_reports(runs[-1])
    assert coverage_pass.main(['--label', 'both', '--reports', str(example / 'reports'), '--combine', *map(str, runs)]) == 0
    (both,) = (example / 'reports').glob('*-both')
    files = json.loads((both / 'coverage.json').read_text())['files']
    (found,) = [each for path, each in files.items() if path.endswith('part.py')]
    ran = {name for name, each in found['functions'].items() if name and each['summary']['covered_lines']}
    assert ran == {'in_the_parent', 'in_the_child'}
    assert all((run / 'coverage.dat').is_file() for run in runs)


TESTS = """
import subprocess, sys
import measured_example.part as part

def test_here():
    part.in_the_parent()

def test_there():
    subprocess.run([sys.executable, '-c', 'import measured_example.part as part; part.in_the_child()'], check=True)
"""


def test_each_line_is_recorded_with_the_test_that_ran_it(example, monkeypatch):
    (example / 'test_them.py').write_text(TESTS)
    monkeypatch.setenv('PYTHONPATH', os.pathsep.join([str(example), str(SCRIPT.parent), str(SCRIPT.parents[1])]))
    directory = coverage_pass.new_directory('by-test', datetime.datetime(2026, 1, 2), example / 'reports')
    command = [sys.executable, '-m', 'pytest', '-p', 'coverage_by_test', '-p', 'no:cacheprovider', 'test_them.py']
    assert coverage_pass.measure(directory, command, package='measured_example', by_test=True) == 0
    coverage_pass.write_reports(directory)
    data = coverage.CoverageData(str(directory / 'coverage.dat'))
    data.read()
    (part,) = [path for path in data.measured_files() if path.endswith('part.py')]
    lines = data.contexts_by_lineno(part)
    assert lines[3] == ['test_them.py::test_here'] and lines[6] == ['test_them.py::test_there'] and 9 not in lines


def test_the_reach_is_what_adds_the_most_lines_a_second_given_what_is_covered():
    lines = {'': 0, 'wide': (1 << 100) - 1, 'half': (1 << 50) - 1, 'other': ((1 << 30) - 1) << 200, 'small': 0b111 << 300,
             'dear': ((1 << 900) - 1) << 400}
    costs = {'wide': 1.0, 'half': 0.1, 'other': 0.1, 'small': 0.01, 'dear': 60.0}
    assert coverage_pass.choose_reach(lines, costs, 0, 10.0) == [('half', 50), ('other', 30), ('wide', 50)]
    assert coverage_pass.choose_reach(lines, costs, (1 << 100) - 1, 10.0) == [('other', 30)]
    assert coverage_pass.choose_reach(lines, costs, 0, 0.15) == [('half', 50)]


def test_the_reach_of_a_run_is_written_to_the_cost_table(example, monkeypatch):
    (example / 'test_them.py').write_text(TESTS)
    monkeypatch.setenv('PYTHONPATH', os.pathsep.join([str(example), str(SCRIPT.parent), str(SCRIPT.parents[1])]))
    directory = coverage_pass.new_directory('by-test', datetime.datetime(2026, 1, 2), example / 'reports')
    command = [sys.executable, '-m', 'pytest', '-p', 'coverage_by_test', '-p', 'no:cacheprovider', 'test_them.py']
    coverage_pass.measure(directory, command, package='measured_example', by_test=True)
    coverage_pass.write_reports(directory)
    monkeypatch.setattr(coverage_pass, 'ROOT', example)
    lines = coverage_pass.lines_by_test(directory)
    assert {test: ran.bit_count() for test, ran in lines.items() if ran} == {
        'test_them.py::test_here': 1, 'test_them.py::test_there': 1}
    table = example / 'costs.json'
    table.write_text(json.dumps({'tests': {'test_them.py::test_there': 0.5}, 'files': {'test_them.py': 0.01}}))
    monkeypatch.setattr(coverage_pass, 'choose_reach', lambda lines, costs, covered, seconds: [('test_them.py::test_there', 1)])
    assert coverage_pass.write_reach(directory, table, 5.0, 1.0).endswith(
        "1 tests, 0.5 s: 1 lines of functions after each file's cheapest test, 2 with these, 2 in the whole run")
    assert json.loads(table.read_text())['reach'] == ['test_them.py::test_there']


def test_the_status_of_the_command_is_the_answer(example):
    directory = coverage_pass.new_directory('fails', datetime.datetime(2026, 1, 2), example / 'reports')
    assert coverage_pass.measure(directory, [sys.executable, '-c', 'print("said"); raise SystemExit(3)']) == 3
    assert 'said' in (directory / 'pytest.log').read_text()


def measured(covered, statements, functions):
    return {'summary': {'covered_lines': covered, 'num_statements': statements, 'missing_lines': statements - covered,
                        'percent_covered': 100.0 * covered / statements},
            'functions': {name: {'summary': {'covered_lines': ran, 'num_statements': 2}} for name, ran in functions.items()}}


def test_the_summary_names_the_packages_and_the_modules_no_function_of_which_ran():
    text = coverage_pass.summary({
        'totals': {'percent_covered': 50.0, 'num_statements': 30},
        'files': {
            'OpenGLContext/passes/one.py': measured(9, 10, {'': 1, 'run': 2}),
            'OpenGLContext/passes/device/two.py': measured(1, 10, {'': 1, 'never': 0, 'either': 0}),
            'OpenGLContext/context.py': measured(5, 10, {'draw': 1}),
        }})
    assert 'total 50.0% of 30 statements in 3 files' in text
    assert ' 50.0%           20       10  OpenGLContext/passes' in text
    idle = text.split('modules no function of which ran: ')[1].split('\n\n')[0]
    assert idle.splitlines() == ['1', '      9  OpenGLContext/passes/device/two.py']


@pytest.mark.parametrize('command', [
    lambda: build_command('a.py', ['--fast']),
    lambda: script_suite._build_coverage_command('a.py', ['--fast']),
], ids=['subprocess runner', 'script suite'])
def test_a_script_that_measures_itself_is_not_started_under_a_second_measurement(monkeypatch, command):
    monkeypatch.setenv('COVERAGE_PROCESS_START', '/tmp/coverage.rc')
    assert command() == [sys.executable, 'a.py', '--fast']


def test_a_file_of_a_report_is_found_in_the_data_of_another_checkout():
    named = coverage_pass.measured_as(['/work/other/engine/a/part.py', '/work/other/engine/part.py', '/tmp/loose.py'])
    assert named('engine/part.py') == '/work/other/engine/part.py'
    assert named('engine/a/part.py') == '/work/other/engine/a/part.py'
    assert named('/tmp/loose.py') == '/tmp/loose.py'
    assert named('engine/gone.py') == 'engine/gone.py'
