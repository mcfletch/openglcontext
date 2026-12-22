#!/usr/bin/env python3
"""Draw a set of glTF views in several modes and report which are black or blown out, with a contact sheet.

    scripts/quality_cycle.py TAG [VIEW ...]            # the default problem views, Vulkan raster, rays and GL
    MODES=vk scripts/quality_cycle.py TAG ResearchKitchen

Modes (``MODES``, comma separated): ``vk`` is Vulkan raster, ``rays`` is Vulkan with ray queries, ``gl`` is desktop GL.
Each view is drawn by ``oglc-gltf-regression`` in its own process on the EGL backend, so no window opens.  A raster view takes
about two seconds; a ray-traced or probe-grid GL view takes about a minute.  The renders and ``sheet.jpg`` go to
``$QUALITY_OUT/TAG`` (default ``./quality-cycle/TAG``); each line printed is the view's mean luma, the share of black and
of white pixels, and ``BLACK`` or ``WHITE`` where the picture is mostly one of them.
"""
from __future__ import annotations

import glob
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VIEWS = ['ResearchVeachAjar', 'ResearchStaircase', 'ResearchModernHall', 'ResearchLivingRoom', 'ResearchKitchen',
         'ResearchBathroom', 'ResearchBathroom2', 'ResearchCrown']
FLAGS = {'vk': ['--api', 'vulkan'], 'rays': ['--api', 'vulkan', '--rays'], 'gl': ['--api', 'gl']}
CELL = (320, 240)
SIDE_FILES = ('_baseline.png', '_upstream.png', '_desktop_gl.png', '_diff.png')


def judge(image: Image.Image) -> tuple[float, float, float, str]:
    """Mean luma, percent of pixels under 8 and over 247, and the verdict: BLACK, WHITE or empty."""
    luma = np.asarray(image.convert('RGB'), dtype=float) @ [0.299, 0.587, 0.114]
    black, white = float((luma < 8).mean() * 100), float((luma > 247).mean() * 100)
    verdict = 'BLACK' if black > 90 or luma.mean() < 10 else 'WHITE' if white > 25 or luma.mean() > 235 else ''
    return float(luma.mean()), black, white, verdict


def draw(mode: str, view: str, out: str) -> None:
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [ROOT, os.environ.get('PYTHONPATH', '')])))
    env.pop('WAYLAND_DISPLAY', None)
    command = [sys.executable, '-m', 'OpenGLContext.bin.gltf_regression', '--only', view, '--backend', 'egl',
               '--out-dir', out, '--report', os.path.join(out, 'report.html'), *FLAGS[mode]]
    if os.path.exists('/tmp/gpu.lock'):
        command = ['flock', '/tmp/gpu.lock', *command]
    subprocess.run(command, cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=900, check=False)


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    tag, views = argv[0], argv[1:] or VIEWS
    modes = os.environ.get('MODES', 'vk,rays,gl').split(',')
    out = os.path.join(os.environ.get('QUALITY_OUT', 'quality-cycle'), tag)
    for mode in modes:
        for view in views:
            draw(mode, view, os.path.join(out, mode))
    print('%-26s %s' % ('view', ' '.join('%-24s' % mode for mode in modes)))
    rows, failed = [], 0
    for view in views:
        cells, line = [], []
        for mode in modes:
            found = sorted(name for name in glob.glob(os.path.join(out, mode, view + '__cam*.png')) if not name.endswith(SIDE_FILES))
            if not found:
                cells.append(Image.new('RGB', CELL, (60, 0, 60)))
                line.append('%-24s' % 'MISSING')
                failed += 1
                continue
            image = Image.open(found[0]).convert('RGB')
            mean, black, white, verdict = judge(image)
            failed += bool(verdict)
            line.append('%-24s' % ('%3.0f b%-3.0f w%-3.0f %s' % (mean, black, white, verdict)))
            image.thumbnail(CELL)
            cell = Image.new('RGB', CELL)
            cell.paste(image)
            ImageDraw.Draw(cell).text((4, 4), '%s %s' % (view, mode), fill=(255, 255, 0))
            cells.append(cell)
        print('%-26s %s' % (view, ' '.join(line)))
        rows.append(cells)
    sheet = Image.new('RGB', (CELL[0] * len(modes), CELL[1] * len(rows)))
    for r, cells in enumerate(rows):
        for c, cell in enumerate(cells):
            sheet.paste(cell, (c * CELL[0], r * CELL[1]))
    sheet.save(os.path.join(out, 'sheet.jpg'), quality=85)
    print('sheet:', os.path.join(out, 'sheet.jpg'))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
