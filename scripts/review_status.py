#!/usr/bin/env python
"""Status of the findings of a numbered review document.

Each finding of a review under ``plans/`` opens with a line ``V-12. Area. Kind.`` and carries a
``- Resolution:`` line whose first word is its status::

    - Resolution: open
    - Resolution: fixed 1a2b3c4d (branch vk-review-fixes)
    - Resolution: in-progress vk-gpu3
    - Resolution: deferred until vk-gpu3 merges
    - Resolution: not-reproduced, the call is never made with a closed device
    - Resolution: declined, the cost is in the driver

``summary`` counts the findings by status, ``list`` names them, ``board`` prints the table that sits
between the ``status-board`` markers of the document and ``board --write`` rewrites it, and ``check`` exits
non-zero when a finding has no resolution line or a status the vocabulary does not have.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from OpenGLContext.atomicfiles import staged_file

STATUSES = ('open', 'in-progress', 'fixed', 'deferred', 'not-reproduced', 'declined')
HEADING = re.compile(r'^(?P<id>[A-Z]+-\d+)\. (?P<title>.*)$')
RESOLUTION = re.compile(r'^- Resolution: (?P<status>[a-z-]+)\b(?P<rest>.*)$')
BOARD_START = '<!-- status-board:start -->'
BOARD_END = '<!-- status-board:end -->'


@dataclass
class Finding:
    """One finding of a review: its id, its heading, and the resolution line it carries, if any."""

    id: str
    title: str
    line: int
    status: Optional[str] = None
    note: str = ''


def findings(text: str) -> list[Finding]:
    """The findings of a review document in order, each with the first resolution line under its heading."""
    found: list[Finding] = []
    for number, line in enumerate(text.splitlines(), 1):
        heading = HEADING.match(line)
        if heading:
            found.append(Finding(heading['id'], heading['title'], number))
            continue
        resolution = RESOLUTION.match(line)
        if resolution and found and found[-1].status is None:
            found[-1].status = resolution['status']
            found[-1].note = resolution['rest'].strip(' ,')
    return found


def problems(items: Iterable[Finding]) -> list[str]:
    """What is wrong with the resolution lines: a missing one, or a status outside STATUSES."""
    wrong = []
    for item in items:
        if item.status is None:
            wrong.append('%s (line %d) has no "- Resolution:" line' % (item.id, item.line))
        elif item.status not in STATUSES:
            wrong.append('%s (line %d) has the status %r' % (item.id, item.line, item.status))
    return wrong


def counts(items: Iterable[Finding]) -> Counter[str]:
    """How many findings have each status; a finding with no resolution line counts as 'open'."""
    return Counter((item.status or 'open') for item in items)


def board(items: Sequence[Finding]) -> str:
    """The table of counts and the ids that are not yet fixed, as Markdown."""
    tally = counts(items)
    rows = ['| status | findings |', '|---|---|']
    rows += ['| %s | %d |' % (status, tally.get(status, 0)) for status in STATUSES]
    rows.append('| total | %d |' % len(items))
    unfinished = [item.id for item in items if (item.status or 'open') in ('open', 'in-progress')]
    rows += ['', 'Not yet fixed or settled: %s.' % (', '.join(unfinished) or 'none')]
    return '\n'.join(rows)


def with_board(text: str, table: str) -> str:
    """``text`` with the lines between the board markers replaced by ``table``; ValueError without markers."""
    start, end = text.find(BOARD_START), text.find(BOARD_END)
    if start < 0 or end < start:
        raise ValueError('the document has no %s ... %s markers' % (BOARD_START, BOARD_END))
    return text[: start + len(BOARD_START)] + '\n' + table + '\n' + text[end:]


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('document', type=Path, help='the review document')
    parser.add_argument('command', nargs='?', default='summary', choices=('summary', 'list', 'board', 'check'))
    parser.add_argument('--status', choices=STATUSES, help='list: only the findings with this status')
    parser.add_argument('--write', action='store_true', help='board: rewrite the table in the document')
    args = parser.parse_args(argv)
    text = args.document.read_text(encoding='utf-8')
    items = findings(text)
    if args.command == 'check':
        wrong = problems(items)
        print('\n'.join(wrong) if wrong else '%d findings, every one has a resolution' % len(items))
        return 1 if wrong else 0
    if args.command == 'list':
        for item in items:
            status = item.status or 'open'
            if args.status in (None, status):
                print('%-6s %-14s %s' % (item.id, status, item.title))
        return 0
    if args.command == 'board':
        table = board(items)
        if args.write:
            with staged_file(str(args.document), 'w', encoding='utf-8') as staged:
                staged.write(with_board(text, table))
        else:
            print(table)
        return 0
    tally = counts(items)
    print(', '.join('%s %d' % (status, tally[status]) for status in STATUSES if tally[status]) + ' of %d' % len(items))
    return 0


if __name__ == '__main__':
    sys.exit(main())
