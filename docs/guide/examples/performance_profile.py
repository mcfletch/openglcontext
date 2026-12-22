"""Reads a report of ``scripts/gpu_pass_profile.py`` of openglcontext-raytrace-demo as a table of the passes by time, each one's share of the frame and the shading rate.

The report is the JSON the script writes.  Its ``passes`` map a pass's name (``caller | first pipeline and target``) to the milliseconds
of a frame that draws the view and the passes of that name each frame; ``gpu_ms`` is the time from the first timestamp of the frame to
the last, so it is longer than the sum of the passes by the gaps between them; ``counts`` holds, for each pass the script counted,
the assembled vertices, vertex shader invocations, clipped primitives and fragment shader invocations of a frame.

:func:`ranked` sorts the passes with NumPy and gives each its share of ``gpu_ms`` and the running share of the passes before it.
:func:`by_recorder` adds the passes of one recording function (the name before the ``|``).  :func:`shading_rate` divides a pass's fragment
shader invocations by the pixels of its target.

Run it with ``python docs/guide/examples/performance_profile.py REPORT.json [--top 12]``.
"""
from __future__ import annotations

import argparse
import json
import pathlib
from typing import Any, Optional

import numpy as np

__all__ = ['by_recorder', 'main', 'ranked', 'shading_rate', 'unattributed']


def ranked(report: dict[str, Any]) -> list[tuple[str, float, float, float]]:
    """``(name, milliseconds, share, running share)`` for each pass of ``report``, the slowest first.

    The share is of the report's ``gpu_ms``.  The running share is that of the pass and every slower pass together.
    """
    names = list(report['passes'])
    milliseconds = np.array([report['passes'][name][0] for name in names], np.float64)
    order = np.argsort(-milliseconds, kind='stable')
    share = milliseconds[order] / float(report['gpu_ms'])
    running = np.cumsum(share)
    return [(names[at], float(milliseconds[at]), float(each), float(total)) for at, each, total in zip(order, share, running, strict=True)]


def by_recorder(report: dict[str, Any]) -> dict[str, float]:
    """The milliseconds of each recording function (``webgpupass.encode_lit_gbuffer``): the passes whose names start with it, added."""
    found: dict[str, float] = {}
    for name, (milliseconds, _count) in report['passes'].items():
        recorder = name.split(' | ', 1)[0]
        found[recorder] = found.get(recorder, 0.0) + float(milliseconds)
    return dict(sorted(found.items(), key=lambda each: -each[1]))


def unattributed(report: dict[str, Any]) -> float:
    """The milliseconds of ``gpu_ms`` that no listed pass accounts for: the gaps between passes, and passes the report left out."""
    return float(report['gpu_ms']) - float(sum(each[0] for each in report['passes'].values()))


def shading_rate(report: dict[str, Any], name: str, width: int, height: int) -> Optional[float]:
    """The fragment shader invocations of the counted pass ``name`` for each pixel of a ``width`` by ``height`` target, or None if not counted.

    A rate above 1 is overdraw: fragments the pass shaded that another fragment covered, or the extra lanes of triangles smaller than a 2 by 2 quad.
    """
    counts = report.get('counts', {}).get(name)
    if counts is None:
        return None
    return float(counts[3]) / float(width * height)


def main(argv: Optional[list[str]] = None) -> None:
    """Print the slowest passes of a report with their shares, then the recording functions."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('report', type=pathlib.Path, help='the JSON written by scripts/gpu_pass_profile.py')
    parser.add_argument('--top', type=int, default=12, help='how many passes to print')
    options = parser.parse_args(argv)
    report = json.loads(options.report.read_text(encoding='utf-8'))
    print('frame %.2f ms of GPU time over %d frames' % (report['gpu_ms'], report['frames']))
    for name, milliseconds, share, running in ranked(report)[:options.top]:
        print('%7.3f ms %5.1f%% %5.1f%%  %s' % (milliseconds, 100 * share, 100 * running, name))
    print('%7.3f ms %5.1f%%  between the passes and in the passes left out' % (unattributed(report), 100 * unattributed(report) / report['gpu_ms']))
    for recorder, milliseconds in list(by_recorder(report).items())[:options.top]:
        print('%7.3f ms  %s' % (milliseconds, recorder))


if __name__ == '__main__':
    main()
