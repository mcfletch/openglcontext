"""No glTF baseline is a black or blown-out picture: a baseline of one would let a broken render pass as a match."""
import glob
import os

import numpy as np
import pytest
from PIL import Image

ROOT = os.path.join(os.path.dirname(__file__), '..', 'reference_images', 'gltf_baseline')

#: Views whose baseline is dark or bright, with the reason: a light test is dark by design, and a view marked as a defect is a picture
#: still to be fixed, which the entry keeps from being blessed unnoticed.
WAIVED: dict[str, str] = {
    'gl/DirectionalLight': 'a light test: the lit disc and the light marker on a dark ground',
    'vulkan/DirectionalLight': 'a light test: the lit disc and the light marker on a dark ground',
    'gl/PlaysetLightTest': 'a light test: the lit toys on a dark ground',
    'vulkan/PlaysetLightTest': 'a light test: the lit toys on a dark ground',
    'gl/ResearchVeachBidir__cam00': 'defect: the desktop GL picture is black; the scene is lit by bounce light only',
    'vulkan/ResearchVeachAjar__cam00': 'defect: lit by bounce light from lamps behind a wall, which the raster path has no way to draw (the ray-traced picture is lit)',
}


def _baselines():
    found = []
    for folder in ('', 'vulkan', 'vulkan_rays'):
        for path in sorted(glob.glob(os.path.join(ROOT, folder, '*.png'))):
            if path.endswith(('_diff.png', '_upstream.png')):
                continue
            found.append(pytest.param(path, id=os.path.join(folder or 'gl', os.path.basename(path)[:-4])))
    return found


def _verdict(path):
    luma = np.asarray(Image.open(path).convert('RGB'), dtype=float) @ [0.299, 0.587, 0.114]
    black, white = float((luma < 8).mean()), float((luma > 247).mean())
    if black > 0.9 or luma.mean() < 10:
        return 'black: %.0f%% of pixels under 8, mean %.1f' % (black * 100, luma.mean())
    if white > 0.5 or luma.mean() > 235:
        return 'blown out: %.0f%% of pixels over 247, mean %.1f' % (white * 100, luma.mean())
    return ''


@pytest.mark.parametrize('path', _baselines())
def test_a_baseline_is_neither_black_nor_blown_out(path):
    relative = os.path.relpath(path, ROOT)[:-4]
    relative = relative if os.sep in relative else 'gl' + os.sep + relative
    if relative.replace(os.sep, '/') in WAIVED:
        pytest.skip(WAIVED[relative.replace(os.sep, '/')])
    assert not _verdict(path), '%s is %s' % (relative, _verdict(path))
