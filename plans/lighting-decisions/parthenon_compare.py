"""Judge each lighting mode of ``parthenon_engine.py`` against the cella path traced by Cycles.

Run from the repository root, in this order, with the workspace virtualenv (Blender is ``blender`` on the path)::

    ENGINE="env -u WAYLAND_DISPLAY -u DISPLAY EGL_PLATFORM=surfaceless PYOPENGL_PLATFORM=egl OPENGLCONTEXT_TEST_WINDOWING=offscreen PYTHONPATH=openglcontext"
    $ENGINE .venv/bin/python openglcontext/plans/lighting-decisions/parthenon_engine.py /tmp/parthenon
    PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/parthenon_compare.py calibrate /tmp/parthenon
    PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/parthenon_compare.py reference /tmp/parthenon
    PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/parthenon_compare.py compare /tmp/parthenon

``calibrate`` makes the two renderers' light the same. The sun's units differ between them, so Cycles draws the room with the
sun alone and no sky and the engine's ``direct`` picture is divided by it over the surfaces the sun lights (a gain for each
colour channel, which goes into the sun's colour and strength). The sky is the radiance the engine draws in the window, so a
ray that leaves through the window finds the same light in both. ``reference`` then draws the room with every bounce.
``compare`` writes ``metrics.json`` and ``reference-display.png``, and a sheet for each mode: the engine, the reference and
the difference.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

import parthenon_engine as room  # noqa: E402 beside this file
import parthenon_scene as scene  # noqa: E402 beside this file

from OpenGLContext import atomicfiles  # noqa: E402 the import path is set above

HERE = os.path.dirname(os.path.abspath(__file__))
REFERENCE_SAMPLES = 2048
VIEW = 'naos-floor'
#: Where the numbers are read, in the 640 by 480 picture: name -> (x, y), a patch 11 pixels across.
SPOTS = {
    'floor in the sun': (130, 352),
    'floor in the sideboard\'s shadow': (240, 342),
    'floor by the red wall, in the sun': (30, 345),
    'floor in front, in the shade': (320, 450),
    'red wall': (60, 200),
    'back wall': (500, 190),
    'ceiling': (330, 60),
    'blue chest, the face toward the camera': (370, 330),
    'sideboard, the face toward the camera': (215, 292),
    'window wall': (600, 90),
}


def to_linear(srgb):
    c = srgb.astype(np.float64) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def to_srgb(linear):
    c = np.clip(linear, 0.0, 1.0)
    return (np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055) * 255.0 + 0.5).astype(np.uint8)


def patch(image, x, y, r=5):
    return image[y - r:y + r + 1, x - r:x + r + 1].reshape(-1, 3).mean(axis=0)


def read(directory, name):
    return to_linear(np.asarray(Image.open(os.path.join(directory, name + '.png')).convert('RGB')))


def window_mask(direct):
    """The pixels of the window's sky in the engine's ``direct`` picture: blue well above red and above the rest of the dark room."""
    return (direct[..., 2] > 0.2) & (direct[..., 2] > 1.4 * direct[..., 0])


def blender(directory, *names):
    subprocess.run(['blender', '--background', '--python', os.path.join(HERE, 'scene_reference.py'), '--', directory, *names],
                   check=True, stdout=subprocess.DEVNULL)


def write_scene(directory, sun_strength, sun_color, sky, renders):
    spec = scene.build(VIEW, room.SIZE)
    spec.lights = []
    spec.add_sun(scene.SUN_DIRECTION, sun_color, sun_strength, angle_degrees=0.5)
    spec.sky = {'color': [float(c) for c in sky], 'strength': 1.0}
    spec.renders = renders
    spec.write(directory)


def calibrate(directory):
    direct = read(directory, 'direct')
    sky = np.median(direct[window_mask(direct)], axis=0) if window_mask(direct).any() else np.array(scene.SKY)
    folder = os.path.join(directory, 'calibration')
    write_scene(folder, 1.0, scene.SUN_COLOR, (0.0, 0.0, 0.0), [{'name': 'direct', 'diffuse': 0, 'glossy': 0, 'samples': 64}])
    blender(folder)
    traced = np.load(os.path.join(folder, 'direct.npy')).astype(np.float64)
    lit = (traced.max(axis=2) > 0.01) & (direct.max(axis=2) > 0.02) & ~window_mask(direct)
    gain = np.array([np.median(direct[..., c][lit] / traced[..., c][lit]) for c in range(3)])
    strength = float(gain.mean())
    colour = [float(scene.SUN_COLOR[c] * gain[c] / strength) for c in range(3)]
    atomicfiles.write_text(os.path.join(directory, 'calibration.json'), json.dumps(
        {'gain': gain.tolist(), 'sun_strength': strength, 'sun_color': colour, 'sky': sky.tolist(), 'lit_pixels': int(lit.sum())}, indent=1))
    print('gain', gain.round(3), 'sun strength', round(strength, 3), 'sky', sky.round(3), 'over', int(lit.sum()), 'pixels')


def reference(directory):
    with open(os.path.join(directory, 'calibration.json')) as handle:
        found = json.load(handle)
    write_scene(directory, found['sun_strength'], found['sun_color'], found['sky'],
                [{'name': 'reference', 'diffuse': 12, 'glossy': 0, 'samples': REFERENCE_SAMPLES},
                 {'name': 'reference-direct', 'diffuse': 0, 'glossy': 0, 'samples': 128}])
    blender(directory)


def compare(directory):
    engine = {mode: read(directory, mode) for mode in room.MODES if os.path.exists(os.path.join(directory, mode + '.png'))}
    traced = np.load(os.path.join(directory, 'reference.npy')).astype(np.float64)
    inside = ~window_mask(engine['direct'])
    for_each = Image.fromarray(to_srgb(traced))
    for_each.save(os.path.join(directory, 'reference-display.png'))
    metrics = {'modes': {}, 'spots': {}, 'reference_mean_light': float(traced[inside].mean())}
    for name, spot in SPOTS.items():
        metrics['spots'][name] = {'reference': patch(traced, *spot).tolist(), **{mode: patch(image, *spot).tolist() for mode, image in engine.items()}}
    for mode, image in engine.items():
        error = np.abs(image - traced)
        metrics['modes'][mode] = {'mean_abs_error': float(error[inside].mean()), 'rmse': float(np.sqrt(((image - traced) ** 2)[inside].mean())),
                                  'mean_light': float(image[inside].mean()), 'relative_error': float(error[inside].mean() / traced[inside].mean())}
        panels = [to_srgb(image), to_srgb(traced), to_srgb(np.clip(error * 4.0, 0, 1))]
        labels = [mode + ' (engine)', 'path traced', 'difference x4']
        sheet = Image.new('RGB', (3 * 320, 240 + 18), (24, 24, 24))
        for i, (panel, label) in enumerate(zip(panels, labels)):
            sheet.paste(Image.fromarray(panel).resize((320, 240)), (320 * i, 18))
            ImageDraw.Draw(sheet).text((320 * i + 4, 3), label, fill=(255, 255, 255))
        sheet.save(os.path.join(directory, 'compare-%s.png' % mode))
    atomicfiles.write_text(os.path.join(directory, 'metrics.json'), json.dumps(metrics, indent=1))
    for mode, values in metrics['modes'].items():
        print('%-20s mean abs error %.4f (%.0f %% of the light)  rmse %.4f  mean light %.3f (reference %.3f)' % (
            mode, values['mean_abs_error'], 100 * values['relative_error'], values['rmse'], values['mean_light'], metrics['reference_mean_light']))


def main(argv):
    global VIEW
    command, directory = argv[1], argv[2]
    for argument in argv[3:]:
        if argument.startswith('--view='):
            VIEW = argument.split('=', 1)[1]
    {'calibrate': calibrate, 'reference': reference, 'compare': compare}[command](directory)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
