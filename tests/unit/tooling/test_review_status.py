"""scripts/review_status.py reads the resolution of each finding of a review document"""
import importlib.util
import sys
from pathlib import Path

import pytest
from OpenGLContext.testing.paths import tests_root

SCRIPT = tests_root(__file__).parent / 'scripts' / 'review_status.py'
spec = importlib.util.spec_from_file_location('review_status', SCRIPT)
review_status = importlib.util.module_from_spec(spec)
sys.modules['review_status'] = review_status  # a dataclass looks its module up by name
spec.loader.exec_module(review_status)

DOCUMENT = '''# A review

<!-- status-board:start -->
<!-- status-board:end -->

V-01. Device. Correctness bug.
- Resolution: fixed 1a2b3c4d (branch fixes)
- Evidence: a line.

V-02. Pools. Likely bug.
- Resolution: open
- Fix: another.

V-03. Memory. Efficiency.
- Resolution: deferred until the shaders merge
'''


def test_each_finding_has_the_status_of_its_resolution_line():
    found = review_status.findings(DOCUMENT)
    assert [(item.id, item.status) for item in found] == [('V-01', 'fixed'), ('V-02', 'open'), ('V-03', 'deferred')]
    assert found[0].note == '1a2b3c4d (branch fixes)'


def test_a_finding_without_a_resolution_line_is_a_problem_and_counts_as_open():
    found = review_status.findings('V-01. Device. Bug.\n- Evidence: x\n\nV-02. Pools. Bug.\n- Resolution: open\n')
    assert review_status.problems(found) == ['V-01 (line 1) has no "- Resolution:" line']
    assert review_status.counts(found)['open'] == 2


def test_a_status_outside_the_vocabulary_is_a_problem():
    found = review_status.findings('V-01. Device. Bug.\n- Resolution: done\n')
    assert review_status.problems(found) == ["V-01 (line 1) has the status 'done'"]


def test_the_board_counts_the_statuses_and_names_the_findings_still_to_do():
    table = review_status.board(review_status.findings(DOCUMENT))
    assert '| fixed | 1 |' in table
    assert '| open | 1 |' in table
    assert '| total | 3 |' in table
    assert 'Not yet fixed or settled: V-02.' in table


def test_the_board_is_written_between_its_markers_and_nothing_else_changes():
    table = review_status.board(review_status.findings(DOCUMENT))
    written = review_status.with_board(DOCUMENT, table)
    assert table in written
    assert written.startswith('# A review\n\n<!-- status-board:start -->\n| status')
    assert written.endswith(DOCUMENT[DOCUMENT.index('V-01. Device'):])


def test_a_document_without_board_markers_is_refused():
    with pytest.raises(ValueError, match='status-board'):
        review_status.with_board('V-01. Device. Bug.\n', 'table')


def test_the_command_writes_the_board_into_the_file_and_check_passes(tmp_path, capsys):
    document = tmp_path / 'review.md'
    document.write_text(DOCUMENT, encoding='utf-8')
    assert review_status.main([str(document), 'board', '--write']) == 0
    assert '| fixed | 1 |' in document.read_text(encoding='utf-8')
    assert review_status.main([str(document), 'check']) == 0
    assert review_status.main([str(document), 'list', '--status', 'open']) == 0
    assert 'V-02' in capsys.readouterr().out
