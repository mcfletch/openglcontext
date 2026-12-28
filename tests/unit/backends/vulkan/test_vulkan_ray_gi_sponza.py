"""The traced bounce light of the Khronos Sponza under a sun, against the reference trace.

The atrium is lit by a sun and the sky above its courtyard, and the arcades and walls are lit by what the courtyard's floor and walls send
them.  The reference (``gi.reference``) follows 16 rays a pixel through 6 surface hits each, with no cache and no frame before, so the
light the cache and the filter of the bounce light as it is drawn lose or add shows as the difference of region means.  The model is the sample
the viewer's library caches (``OPENGLCONTEXT_SPONZA`` names its directory); a machine without it, or without a Vulkan device with ray
tracing, skips.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

pytest.importorskip('OpenGL.vk')

from OpenGLContext import renderoptions  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.paths import tests_root

PROJECT_ROOT = tests_root(__file__).parent

#: Where the sun is, and where each view stands and looks.
SUN = (-0.35, -0.9, -0.25)
VIEWS = {
    'atrium': ((0.0, -3.5, 0.0), (12.0, -1.0, 0.0)),
    'arcade': ((0.0, -3.5, 0.0), (0.0, -1.0, 10.0)),
    'corner': ((11.0, -3.5, 1.5), (-13.0, 1.0, -5.0)),
}
#: The regions of each view that are measured, as fractions of the picture: top, bottom, left, right.
REGIONS = {
    'atrium': {'lion wall': (0.35, 0.55, 0.75, 0.95), 'courtyard floor': (0.9, 1.0, 0.7, 1.0), 'arcade wall': (0.2, 0.5, 0.05, 0.3)},
    'arcade': {'arcade wall': (0.2, 0.5, 0.05, 0.3), 'arcade floor': (0.9, 1.0, 0.7, 1.0)},
    'corner': {'courtyard wall': (0.35, 0.55, 0.75, 0.95), 'arcade floor': (0.9, 1.0, 0.7, 1.0)},
}
SIZE = (640, 360)
#: The longest one picture may take to draw: a GPU other work shares takes minutes over the reference's rays.
DRAWING_SECONDS = 600


def look_along(direction):
    """The glTF rotation, a quaternion, that turns a light's -z axis along ``direction``."""
    d = np.array(direction, dtype=float)
    d /= np.linalg.norm(d)
    axis = np.cross([0.0, 0.0, -1.0], d)
    length = np.linalg.norm(axis)
    angle = float(np.arctan2(length, d @ [0.0, 0.0, -1.0]))
    x, y, z = axis / length * np.sin(angle / 2.0)
    return [float(x), float(y), float(z), float(np.cos(angle / 2.0))]


def sponza_directory():
    """Where the Sponza sample is: ``OPENGLCONTEXT_SPONZA``, or the viewer's library."""
    return Path(os.environ.get('OPENGLCONTEXT_SPONZA', str(Path.home() / 'oglc-demos' / 'sponza' / 'base')))


@pytest.fixture(scope='module')
def sponza_with_a_sun(tmp_path_factory):
    """Sponza's .gltf beside copies of its other files, with a directional light added."""
    sample = sponza_directory()
    if not (sample / 'Sponza.gltf').is_file():
        pytest.skip('no Sponza sample at %s' % sample)
    reason = vulkan_unavailable(ray_tracing=True, prefer='hardware')
    if reason:
        pytest.skip(reason)
    here = tmp_path_factory.mktemp('sponza')
    for each in sample.iterdir():
        if each.name != 'Sponza.gltf':
            shutil.copyfile(each, here / each.name)
    document = json.loads((sample / 'Sponza.gltf').read_text())
    document.setdefault('extensionsUsed', []).append('KHR_lights_punctual')
    document.setdefault('extensions', {})['KHR_lights_punctual'] = {'lights': [{'type': 'directional', 'color': [1.0, 0.9, 0.72], 'intensity': 3.6}]}
    document['nodes'].append({'name': 'sun', 'rotation': look_along(SUN), 'extensions': {'KHR_lights_punctual': {'light': 0}}})
    document['scenes'][document.get('scene', 0)]['nodes'].append(len(document['nodes']) - 1)
    (here / 'Sponza.gltf').write_text(json.dumps(document))
    return here / 'Sponza.gltf'


def drawn(model, view, directory, name, **settings):
    """The picture of ``view`` of ``model`` after 220 frames, a float array of its levels, drawn at two thirds of 640 x 360 with the traced shadows on."""
    eye, look = VIEWS[view]
    out = directory / ('%s_%s.png' % (view, name))
    environment = renderoptions.clean_environment({key: value for key, value in os.environ.items() if key not in ('DISPLAY', 'WAYLAND_DISPLAY')},
                                                  EGL_PLATFORM='surfaceless', OPENGLCONTEXT_API='vulkan', OPENGLCONTEXT_BACKEND='vulkan',
                                                  OPENGLCONTEXT_VULKAN_ADAPTER='hardware', OPENGLCONTEXT_SHADOW_METHOD='rays', OPENGLCONTEXT_TAA='taau',
                                                  OPENGLCONTEXT_RENDER_SCALE='0.667', OPENGLCONTEXT_DISABLE_FPS_DISPLAY='1', **settings)
    command = [sys.executable, '-m', 'OpenGLContext.bin.view', str(model), '--capture', str(out), '--eye=%s' % ','.join(map(str, eye)),
               '--look-at=%s' % ','.join(map(str, look)), '--size', '%dx%d' % SIZE, '--frames', '220']
    done = subprocess.run(command, env=environment, cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=DRAWING_SECONDS)
    assert done.returncode == 0 and out.is_file(), done.stderr[-2000:]
    return np.asarray(Image.open(out).convert('RGB'), dtype=float)


def region_means(picture, view):
    height, width = picture.shape[:2]
    return {name: picture[int(top * height):int(bottom * height), int(left * width):int(right * width)].mean()
            for name, (top, bottom, left, right) in REGIONS[view].items()}


@pytest.mark.timeout(2 * DRAWING_SECONDS + 60)
@pytest.mark.parametrize('view', sorted(VIEWS))
def test_the_bounce_light_of_sponza_is_the_light_the_reference_trace_finds(sponza_with_a_sun, tmp_path, view):
    drawn_by_default = region_means(drawn(sponza_with_a_sun, view, tmp_path, 'default', OPENGLCONTEXT_GI='rays'), view)
    reference = region_means(drawn(sponza_with_a_sun, view, tmp_path, 'reference', OPENGLCONTEXT_GI='rays', OPENGLCONTEXT_RAY_GI_RAYS='16',
                                   OPENGLCONTEXT_RAY_GI_RANGE='1000', OPENGLCONTEXT_RAY_GI_REFERENCE='6'), view)
    for name, level in reference.items():
        assert 0.85 * level - 0.5 < drawn_by_default[name] < 1.15 * level + 0.5, (view, name, drawn_by_default[name], level)
