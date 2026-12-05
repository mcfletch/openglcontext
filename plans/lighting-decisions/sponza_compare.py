"""Sponza lit by the engine at run time and by its baked lightmaps, under the same sun, and each with a lamp added.

``sponza_compare.py SPONZA_DIR BAKED_DIR OUT_DIR`` runs ``oglc-view --capture`` on ``SPONZA_DIR/Sponza.gltf`` (the model as
downloaded, given a sun as a glTF directional light in a copy) and on ``BAKED_DIR/Sponza.gltf`` (the same model after
``oglc-bake-lightmaps`` with that sun, which writes the tile's exposure and its no-headlight flag into the document), from
three views at 1920 by 1080. The unbaked model is shown at the viewer's exposure and at the exposure that gives its pictures the
baked ones' mean light, so the pictures differ in how the light falls and not in how much of it there is. A second pair adds
a warm point lamp (``--point-light``) to each, to show a dynamic light on a baked world. Views are given in the viewer's frame
(``oglc-view --eye``).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

import numpy as np
from PIL import Image

from OpenGLContext import atomicfiles, renderoptions

#: The direction the sun's light travels.
SUN = (-0.12, -0.97, -0.10)
SUN_COLOR = (1.0, 0.9, 0.72)
SUN_LUX = 3.6
VIEWS = {
    'atrium': ('0,-3.5,0', '12,-1,0'),
    'arcade': ('0,-3.5,0', '0,-1,10'),
    'corner': ('11,-3.5,1.5', '-13,1,-5'),
}
#: A warm lamp in the arcade, in the viewer's frame, and its candela.
LAMP = '3.0,-2.2,3.5,60'
VIEW = os.path.join(os.path.dirname(sys.executable), 'oglc-view')


def look_along(direction):
    """The quaternion (x, y, z, w) that turns glTF's light axis, -Z, to ``direction``."""
    d = np.array(direction, dtype=float)
    d /= np.linalg.norm(d)
    axis = np.cross([0.0, 0.0, -1.0], d)
    length = np.linalg.norm(axis)
    if length < 1e-9:
        return (0.0, 0.0, 0.0, 1.0)
    angle = float(np.arctan2(length, d @ [0.0, 0.0, -1.0]))
    x, y, z = axis / length * np.sin(angle / 2.0)
    return (float(x), float(y), float(z), float(np.cos(angle / 2.0)))


def with_sun(source, target):
    """``target``: a copy of the model in ``source`` (its files copied; the loader refuses a link that leaves the directory) whose scene also holds a directional light."""
    os.makedirs(target, exist_ok=True)
    for name in os.listdir(source):
        if name != 'Sponza.gltf' and not os.path.exists(os.path.join(target, name)):
            with open(os.path.join(source, name), 'rb') as original, \
                    atomicfiles.staged_file(os.path.join(target, name)) as copy:
                shutil.copyfileobj(original, copy)
    with open(os.path.join(source, 'Sponza.gltf')) as handle:
        document = json.load(handle)
    document.setdefault('extensionsUsed', []).append('KHR_lights_punctual')
    document.setdefault('extensions', {})['KHR_lights_punctual'] = {
        'lights': [{'type': 'directional', 'color': list(SUN_COLOR), 'intensity': SUN_LUX}]}
    document['nodes'].append({'name': 'sun', 'rotation': list(look_along(SUN)),
                              'extensions': {'KHR_lights_punctual': {'light': 0}}})
    document['scenes'][document.get('scene', 0)]['nodes'].append(len(document['nodes']) - 1)
    atomicfiles.write_text(os.path.join(target, 'Sponza.gltf'), json.dumps(document))
    return target


def shoot(model, out, label, exposure=None, lights_off=False, lamp=False):
    environment = dict(renderoptions.environment(), EGL_PLATFORM='surfaceless', PYOPENGL_PLATFORM='egl', OPENGLCONTEXT_BACKEND='egl',
                       OPENGLCONTEXT_HIDDEN='1', OPENGLCONTEXT_LOAD_WAIT='120', OPENGLCONTEXT_SEED='1')
    for name in ('WAYLAND_DISPLAY', 'DISPLAY'):
        environment.pop(name, None)
    if exposure is not None:
        environment['OPENGLCONTEXT_EXPOSURE'] = '%.4f' % exposure
    for name, (eye, look) in VIEWS.items():
        path = os.path.join(out, '%s-%s.png' % (label, name))
        arguments = [VIEW, os.path.join(model, 'Sponza.gltf'), '--eye', eye, '--look-at', look, '--size', '1920x1080',
                     '--capture-delay', '5', '--capture', path]
        if lights_off:
            arguments += ['--lights', 'off']
        if lamp:
            arguments += ['--point-light', LAMP]
        subprocess.run(arguments, env=environment, capture_output=True, timeout=300, check=True)
        print('rendered', label, name, flush=True)


def linear_mean(path):
    c = np.asarray(Image.open(path).convert('RGB')).astype(np.float64) / 255.0
    return float(np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4).mean())


def main(argv):
    plain, baked, out = argv[1], argv[2], argv[3]
    os.makedirs(out, exist_ok=True)
    lit = with_sun(plain, os.path.join(out, 'model-with-sun'))
    shoot(baked, out, 'baked', lights_off=True)
    shoot(lit, out, 'unbaked-at-1')
    baked_level = np.mean([linear_mean(os.path.join(out, 'baked-%s.png' % name)) for name in VIEWS])
    plain_level = np.mean([linear_mean(os.path.join(out, 'unbaked-at-1-%s.png' % name)) for name in VIEWS])
    matched = float(np.clip(baked_level / plain_level, 0.25, 32.0))
    shoot(lit, out, 'unbaked', exposure=matched)
    shoot(lit, out, 'unbaked-lamp', exposure=matched, lamp=True)
    shoot(baked, out, 'baked-lamp', lights_off=True, lamp=True)
    print('the unbaked model is shown at exposure 1.00 and at %.2f, which gives it the baked views\' mean light' % matched)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
