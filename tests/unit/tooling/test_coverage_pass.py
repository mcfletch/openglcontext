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
    monkeypatch.setenv('PYTHONPATH', os.pathsep.join([str(example), str(SCRIPT.parent)]))
    directory = coverage_pass.new_directory('by-test', datetime.datetime(2026, 1, 2), example / 'reports')
    command = [sys.executable, '-m', 'pytest', '-p', 'coverage_by_test', '-p', 'no:cacheprovider', 'test_them.py']
    assert coverage_pass.measure(directory, command, package='measured_example', by_test=True) == 0
    coverage_pass.write_reports(directory)
    data = coverage.CoverageData(str(directory / 'coverage.dat'))
    data.read()
    (part,) = [path for path in data.measured_files() if path.endswith('part.py')]
    lines = data.contexts_by_lineno(part)
    assert lines[3] == ['test_them.py::test_here'] and lines[6] == ['test_them.py::test_there'] and 9 not in lines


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
