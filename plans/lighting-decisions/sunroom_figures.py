"""Lay the sunroom's pictures out as the figures of LIGHTING-DECISIONS.md.

``sunroom_figures.py DATA_DIR OUT_DIR``: ``DATA_DIR`` holds the pictures of ``sunroom_engine.py`` and the ``reference-display.png``,
``compare-*`` and ``metrics.json`` of ``sunroom_compare.py``; the figures are JPEGs in ``OUT_DIR``::

    PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/sunroom_figures.py /tmp/sunroom openglcontext/plans/lighting-decisions/img
"""
from __future__ import annotations

import json
import os
import sys

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from make_figures import grid, labelled, save  # noqa: E402 beside this file

MODES = [('direct', 'sun only'), ('engine-default', 'the engine as it is'), ('ao', 'AO'), ('ssgi', 'SSGI'), ('zone', 'zone capture'),
         ('probe-grid', 'light probe grid, 2 bounces'), ('lightmap-3-bounces', 'lightmaps, 3 bounces'),
         ('lightmap-3-inset-cube32', 'lightmaps, rim texels inset, 32 texel cubes')]


def read(directory, name):
    return Image.open(os.path.join(directory, name + '.png')).convert('RGB')


def modes(data, out):
    metrics = json.load(open(os.path.join(data, 'metrics.json')))['modes']
    tiles = [labelled(read(data, 'reference-display'), 'path traced (Blender Cycles)', 400)]
    for mode, title in MODES:
        tiles.append(labelled(read(data, mode), '%s: error %.4f' % (title, metrics[mode]['mean_abs_error']), 400))
    save(grid(tiles, 3), out, 'sunroom-modes.jpg')


def seams(data, out):
    """The far corner of the room, where the stock bake draws a bright line along every edge."""
    box = (250, 30, 640, 330)
    tiles = [labelled(read(data, name).crop(box), title, 390)
             for name, title in (('reference-display', 'path traced'), ('lightmap-3-bounces', 'lightmaps as baked'),
                                 ('lightmap-3-inset', 'rim texels moved 2 cm inside'))]
    save(grid(tiles, 3), out, 'sunroom-seams.jpg')


def main(data, out):
    os.makedirs(out, exist_ok=True)
    modes(data, out)
    seams(data, out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1], sys.argv[2]))
