"""Frames that differ, by walk or turn, in a file written by ``scripts/temporal_pop.py``: ``python temporal_pop_summary.py file.json``"""
import collections
import json
import sys

with open(sys.argv[1]) as written:
    results = json.load(written)
by_label = collections.OrderedDict()
for result in results:
    by_label.setdefault(result['label'], []).append(result)
for label, rows in by_label.items():
    stable = [row for row in rows if row['stable']]
    differing = [row for row in stable if row['differing'] > 0]
    runs, current = [], 0
    for row in stable:
        if row['differing'] > 0:
            current += 1
        elif current:
            runs.append(current)
            current = 0
    if current:
        runs.append(current)
    print('%-16s frames %5d (stable %5d) differing %4d (%.1f%%) max px %6d total px %8d runs %d longest %d  skipped mean %.0f' % (
        label, len(rows), len(stable), len(differing), 100 * len(differing) / max(1, len(stable)),
        max([row['differing'] for row in stable] or [0]), sum(row['differing'] for row in stable),
        len(runs), max(runs or [0]), sum(row['skipped'] for row in rows) / len(rows)))
