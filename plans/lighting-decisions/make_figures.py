"""Lay the renders of the other scripts out as the figures of LIGHTING-DECISIONS.md.

``make_figures.py DATA_DIR OUT_DIR``: ``DATA_DIR`` holds ``ld/cornell``, ``ld/glow`` and ``ld/probes`` (``cornell_engine.py``,
``cornell_reference.py`` and ``cornell_compare.py``), ``hall`` (``lab_hall.py stills`` and ``hall_compare.py``) and ``sponza``
(``sponza_compare.py``); the figures are JPEGs in ``OUT_DIR``.
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw


def read(path):
    return Image.open(path).convert('RGB')


def labelled(image, text, width):
    scale = width / image.width
    image = image.resize((width, int(image.height * scale)), Image.Resampling.LANCZOS)
    tile = Image.new('RGB', (width, image.height + 16), (24, 24, 24))
    tile.paste(image, (0, 16))
    ImageDraw.Draw(tile).text((4, 2), text, fill=(255, 255, 255))
    return tile


def grid(tiles, columns, gap=4):
    width, height = tiles[0].size
    rows = (len(tiles) + columns - 1) // columns
    sheet = Image.new('RGB', (columns * width + (columns - 1) * gap, rows * height + (rows - 1) * gap), (24, 24, 24))
    for number, tile in enumerate(tiles):
        sheet.paste(tile, ((number % columns) * (width + gap), (number // columns) * (height + gap)))
    return sheet


def save(image, out, name):
    image.save(os.path.join(out, name), quality=88)
    print('wrote', name, image.size, flush=True)


def scene_modes(data, out, scene, modes, columns):
    directory = os.path.join(data, 'ld', scene)
    metrics = json.load(open(os.path.join(directory, 'metrics.json')))['modes']
    tiles = [labelled(read(os.path.join(directory, 'reference-display.png')), 'path traced (Blender Cycles)', 400)]
    for mode, title in modes:
        error = metrics[mode]['mean_abs_error']
        tiles.append(labelled(read(os.path.join(directory, mode + '.png')), '%s: error %.4f' % (title, error), 400))
    save(grid(tiles, columns), out, '%s-modes.jpg' % scene)


def stretched(data, out):
    """The baked back wall with its contrast stretched, where the 8-bit lightmap shows as contour lines."""
    picture = np.asarray(read(os.path.join(data, 'ld', 'cornell', 'lightmap-3-bounces.png'))).astype(np.float64)
    crop = picture[130:330, 200:440]
    low, high = np.percentile(crop, 1), np.percentile(crop, 99)
    stretch = np.clip((crop - low) / (high - low), 0, 1) * 255
    left = Image.fromarray(crop.astype(np.uint8)).resize((480, 400), Image.Resampling.NEAREST)
    right = Image.fromarray(stretch.astype(np.uint8)).resize((480, 400), Image.Resampling.NEAREST)
    save(grid([labelled(left, 'the baked back wall', 480), labelled(right, 'the same, contrast stretched', 480)], 2), out, 'lightmap-banding.jpg')


def hall(data, out):
    directory = os.path.join(data, 'hall')
    for name, target in (('crop-aa-edges', 'aa-edges'), ('crop-aa-floor-far', 'aa-floor'), ('crop-ao-sphere', 'ao-sphere'),
                         ('crop-ao-column', 'ao-column'), ('crop-ssr-floor', 'ssr-floor'), ('crop-ssr-sphere', 'ssr-sphere')):
        image = read(os.path.join(directory, name + '.png'))
        if image.width > 1700:
            image = image.resize((1700, int(image.height * 1700 / image.width)), Image.Resampling.LANCZOS)
        save(image, out, target + '.jpg')
    save(grid([labelled(read(os.path.join(directory, 'off.png')), 'no options', 800),
               labelled(read(os.path.join(directory, 'ssr.png')), 'screen-space reflections', 800),
               labelled(read(os.path.join(directory, 'ao.png')), 'ambient occlusion', 800),
               labelled(read(os.path.join(directory, 'ao+ssr+ssgi.png')), 'ambient occlusion, reflections and global illumination', 800)], 2),
         out, 'hall-modes.jpg')


def sponza(data, out):
    directory = os.path.join(data, 'sponza')
    views = ['atrium', 'arcade', 'corner']
    columns = [('unbaked-at-1', 'unbaked, exposure 1'), ('unbaked', 'unbaked, exposure matched'), ('baked', 'baked')]
    tiles = [labelled(read(os.path.join(directory, '%s-%s.png' % (name, view))), '%s / %s' % (title, view), 480)
             for view in views for name, title in columns]
    save(grid(tiles, 3), out, 'sponza-views.jpg')
    tiles = [labelled(read(os.path.join(directory, '%s-%s.png' % (name, view))), '%s / %s' % (title, view), 480)
             for view in views for name, title in (('unbaked-lamp', 'unbaked + lamp'), ('baked-lamp', 'baked + lamp'))]
    save(grid(tiles, 2), out, 'sponza-lamp.jpg')


def main(data, out):
    os.makedirs(out, exist_ok=True)
    every = [('direct', 'direct light only'), ('engine-default', 'the engine as it is'), ('engine-default+ao', 'AO'),
             ('engine-default+ssgi', 'SSGI'), ('lightmap-1-bounce', 'lightmaps, 1 bounce'), ('lightmap-3-bounces', 'lightmaps, 3 bounces')]
    scene_modes(data, out, 'cornell', every, 4)
    scene_modes(data, out, 'glow', every, 4)
    scene_modes(data, out, 'probes', [('direct', 'direct light only'), ('engine-default', 'the engine as it is'), ('probe-grid', 'light probe grid')], 4)
    stretched(data, out)
    hall(data, out)
    sponza(data, out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1], sys.argv[2]))
