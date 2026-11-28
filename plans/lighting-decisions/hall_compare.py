"""Measure and lay out the pictures ``lab_hall.py stills`` wrote.

``hall_compare.py DIR`` prints PSNR and SSIM of each anti-aliasing mode against the 4 by 4 supersampled reference, and writes
the crops the decision document shows (``crop-*.png``) beside the pictures.
"""
from __future__ import annotations

import os
import sys

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

#: name -> (left, top, right, bottom) in the 1920 by 1080 picture.
CROPS = {
    'edges': (1030, 410, 1150, 500),
    'floor-far': (700, 640, 1000, 720),
    'sphere-contact': (160, 900, 460, 990),
    'column-foot': (120, 640, 280, 720),
    'floor-reflections': (420, 720, 1260, 960),
}


def load(directory, name):
    return Image.open(os.path.join(directory, name + '.png')).convert('RGB')


def ssim(a, b):
    a, b = a.astype(np.float64), b.astype(np.float64)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    f = lambda x: ndimage.uniform_filter(x, size=(7, 7, 1))  # noqa: E731 reads best as a filter
    ma, mb = f(a), f(b)
    va, vb, cov = f(a * a) - ma * ma, f(b * b) - mb * mb, f(a * b) - ma * mb
    return float((((2 * ma * mb + c1) * (2 * cov + c2)) / ((ma * ma + mb * mb + c1) * (va + vb + c2))).mean())


def psnr(a, b):
    mse = ((a.astype(np.float64) - b.astype(np.float64)) ** 2).mean()
    return 99.0 if mse == 0 else float(10.0 * np.log10(255.0 ** 2 / mse))


def strip(directory, names, box, scale, labels=None, out=None):
    tiles = []
    for name in names:
        tile = load(directory, name).crop(box)
        tiles.append(tile.resize((tile.width * scale, tile.height * scale), Image.Resampling.NEAREST))
    width, height = tiles[0].size
    sheet = Image.new('RGB', (width * len(tiles) + 6 * (len(tiles) - 1), height + 18), (24, 24, 24))
    for number, (tile, name) in enumerate(zip(tiles, labels or names)):
        sheet.paste(tile, (number * (width + 6), 18))
        ImageDraw.Draw(sheet).text((number * (width + 6) + 4, 3), name, fill=(255, 255, 255))
    if out:
        sheet.save(os.path.join(directory, out))
    return sheet


def main(directory):
    reference = np.asarray(load(directory, 'reference'))
    print('%-22s %8s %7s' % ('mode (1080p, 4x4 reference)', 'PSNR dB', 'SSIM'))
    for name in ('off', 'taa', 'taau-0.667', 'taau-0.5'):
        picture = np.asarray(load(directory, name))
        print('%-22s %8.2f %7.4f' % (name, psnr(picture, reference), ssim(picture, reference)))
    for name, box in CROPS.items():
        if name in ('edges', 'floor-far', 'sphere-contact'):
            strip(directory, ['off', 'taa', 'taau-0.667', 'taau-0.5', 'reference'], box, 3 if name != 'edges' else 4,
                  ['no AA', 'taa', 'taau 0.667', 'taau 0.5', '4x4 reference'], 'crop-aa-%s.png' % name)
    strip(directory, ['off', 'ao'], CROPS['column-foot'], 5, ['no AO', 'ambient occlusion'], 'crop-ao-column.png')
    strip(directory, ['off', 'ao'], CROPS['sphere-contact'], 3, ['no AO', 'ambient occlusion'], 'crop-ao-sphere.png')
    strip(directory, ['off', 'ssr'], CROPS['floor-reflections'], 1, ['no reflections', 'screen-space reflections'], 'crop-ssr-floor.png')
    strip(directory, ['off', 'ssr'], (1480, 680, 1900, 960), 2, ['no reflections', 'screen-space reflections'], 'crop-ssr-sphere.png')
    difference = np.abs(np.asarray(load(directory, 'ao'), dtype=np.int16) - np.asarray(load(directory, 'off'), dtype=np.int16)).max(axis=2)
    Image.fromarray(np.clip(difference * 8, 0, 255).astype(np.uint8)).save(os.path.join(directory, 'ao-difference-x8.png'))
    print('AO changes %.2f %% of the pixels by more than 2 levels (largest change %d)' % (100.0 * (difference > 2).mean(), difference.max()))
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1]))
