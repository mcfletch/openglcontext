"""Judge each lighting mode of ``cornell_engine.py`` against the path-traced ``cornell_reference.py``.

``cornell_compare.py DIR`` reads the PNGs and ``reference*.npy`` in ``DIR`` and writes ``metrics.json`` and the pictures
the decision document shows (``compare-*.png``: engine, reference and the difference). The lamp's units differ between the
two renderers, so the reference is scaled by the median ratio of the engine's direct-only picture to its own over the
surfaces the lamp lights at moderate levels (0.02 to 0.3), which leaves out the ceiling beside the lamp, where the
engine's attenuation floor keeps a lamp 0.4 m away from the surface from reaching the physical singularity. What is then
compared is the indirect light.
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

from OpenGLContext import atomicfiles

#: Where the numbers are read, in the 640 by 480 picture: name -> (x, y), a patch 11 pixels across, or (x, y, radius), a disc.
SPOTS = {
    'white floor by the red wall': (180, 400),
    'white floor by the green wall': (460, 400),
    'floor in the cube\'s shadow': (227, 395),
    'cube, the face toward the camera': (296, 350),
    'back wall': (320, 240),
    'ceiling': (320, 67),
}


def to_linear(srgb):
    c = srgb.astype(np.float64) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def to_srgb(linear):
    c = np.clip(linear, 0.0, 1.0)
    return (np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055) * 255.0 + 0.5).astype(np.uint8)


def patch(image, x, y, r=5):
    return image[y - r:y + r + 1, x - r:x + r + 1].reshape(-1, 3).mean(axis=0)


def disc(image, x, y, r):
    """The mean over the disc of radius ``r`` pixels about (x, y)."""
    rows, columns = np.ogrid[:image.shape[0], :image.shape[1]]
    return image[(columns - x) ** 2 + (rows - y) ** 2 <= r * r].mean(axis=0)


def ball_spots(spec):
    """Pixel patches at the centre of each moving object, from the camera of the scene description."""
    width, height = spec['size']
    focal = (height / 2.0) / np.tan(np.radians(spec['camera']['fov_degrees'] / 2.0))
    eye = np.array(spec['camera']['position'])
    spots = {}
    for number, ball in enumerate(spec['balls']):
        offset = np.array(ball['center']) - eye
        spots['ball %d (%s)' % (number + 1, ['near the red wall', 'in the middle', 'near the green wall'][number])] = (
            int(width / 2 + focal * offset[0] / -offset[2]), int(height / 2 - focal * offset[1] / -offset[2]),
            max(4, int(0.6 * focal * ball['radius'] / -offset[2])))
    return spots


def main(directory):
    engine = {name[:-4]: to_linear(np.asarray(Image.open(os.path.join(directory, name)).convert('RGB')))
              for name in sorted(os.listdir(directory)) if name.endswith('.png') and not name.startswith(('compare', 'sheet', 'reference'))}
    reference = np.load(os.path.join(directory, 'reference.npy')).astype(np.float64)
    direct = np.load(os.path.join(directory, 'reference-direct.npy')).astype(np.float64)
    level = engine['direct'].max(axis=2)
    both = (level > 0.02) & (level < 0.3) & (direct.max(axis=2) > 0.0)
    with open(os.path.join(directory, 'scene.json')) as handle:
        spec = json.load(handle)
    lamp_lit = spec['lamp']['intensity'] > 0.0
    spots = ball_spots(spec) if spec.get('balls') else SPOTS
    if lamp_lit:
        gain = np.array([np.median(engine['direct'][..., c][both] / np.maximum(direct[..., c][both], 1e-9)) for c in range(3)])
    else:
        gain = np.ones(3)
    reference = reference * gain
    lit = (reference.max(axis=2) > 0.01) & ((level < 0.3) if lamp_lit else (level < 2.0))
    metrics = {'gain': gain.tolist(), 'modes': {}, 'spots': {}}
    for name, spot in spots.items():
        measure = (lambda image, spot=spot: disc(image, *spot)) if len(spot) == 3 else (lambda image, spot=spot: patch(image, *spot))
        metrics['spots'][name] = {'reference': measure(reference).tolist(),
                                  **{mode: measure(image).tolist() for mode, image in engine.items()}}
    for mode, image in engine.items():
        error = np.abs(image - reference)
        mse = ((image - reference) ** 2)[lit].mean()
        metrics['modes'][mode] = {'mean_abs_error': float(error[lit].mean()), 'rmse': float(np.sqrt(mse)),
                                  'mean_light': float(image[lit].mean()), 'reference_mean_light': float(reference[lit].mean())}
        panels = [to_srgb(image), to_srgb(reference), to_srgb(np.clip(error * 4.0, 0, 1))]
        labels = [mode + ' (engine)', 'path traced', 'difference x4']
        sheet = Image.new('RGB', (3 * 320, 240 + 18), (24, 24, 24))
        for i, (panel, label) in enumerate(zip(panels, labels)):
            sheet.paste(Image.fromarray(panel).resize((320, 240)), (320 * i, 18))
            ImageDraw.Draw(sheet).text((320 * i + 4, 3), label, fill=(255, 255, 255))
        sheet.save(os.path.join(directory, 'compare-%s.png' % mode))
    atomicfiles.write_text(os.path.join(directory, 'metrics.json'), json.dumps(metrics, indent=1))
    reference_image = Image.fromarray(to_srgb(reference))
    reference_image.save(os.path.join(directory, 'reference-display.png'))
    for mode, values in metrics['modes'].items():
        print('%-22s mean abs error %.4f  rmse %.4f  mean light %.3f (reference %.3f)' % (
            mode, values['mean_abs_error'], values['rmse'], values['mean_light'], values['reference_mean_light']))
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1]))
