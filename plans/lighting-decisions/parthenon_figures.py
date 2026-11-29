"""Lay the Parthenon cella's pictures out as the figures of LIGHTING-DECISIONS.md.

``parthenon_figures.py DATA_DIR OUT_DIR``: ``DATA_DIR`` holds the pictures of ``parthenon_engine.py`` and the ``reference-display.png``
and ``metrics.json`` of ``parthenon_compare.py``; the figure is a JPEG in ``OUT_DIR``. The cella is lit by a slot of sun and the
sky through two doors, and its pictures hold a few per cent of the light a lit room does, so each is shown at four times the exposure
that the numbers are measured at::

    PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/parthenon_figures.py /tmp/parthenon openglcontext/plans/lighting-decisions/img
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from make_figures import grid, labelled, save  # noqa: E402 beside this file

EXPOSURE = 4.0
MODES = [('engine-default', 'the engine as it is'), ('ao-12m', 'AO, 12 m radius'), ('ssgi', 'SSGI'), ('zone', 'zone capture'),
         ('probe-grid', 'probe grid, 4 m apart'), ('probe-grid-2m', 'probe grid, 2.5 m apart'), ('lightmap-3-bounces', 'lightmaps, 3 bounces')]


def exposed(image: Image.Image) -> Image.Image:
    c = np.asarray(image).astype(np.float64) / 255.0
    linear = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4) * EXPOSURE
    c = np.clip(linear, 0.0, 1.0)
    return Image.fromarray((np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055) * 255.0 + 0.5).astype(np.uint8))


def read(directory: str, name: str) -> Image.Image:
    return exposed(Image.open(os.path.join(directory, name + '.png')).convert('RGB'))


def modes(data: str, out: str, name: str, available: list[tuple[str, str]]) -> None:
    metrics = json.load(open(os.path.join(data, 'metrics.json')))['modes']
    tiles = [labelled(read(data, 'reference-display'), 'path traced (Blender Cycles)', 400)]
    for mode, title in available:
        tiles.append(labelled(read(data, mode), '%s: error %.4f' % (title, metrics[mode]['mean_abs_error']), 400))
    save(grid(tiles, 4), out, name)


def main(data: str, out: str) -> int:
    os.makedirs(out, exist_ok=True)
    modes(data, out, 'parthenon-modes.jpg', MODES)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1], sys.argv[2]))
