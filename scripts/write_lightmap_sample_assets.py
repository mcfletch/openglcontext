#! /usr/bin/env python
"""Write the images ``docs/samples/nodes/Lightmap.x3d`` names, to ``docs/samples/nodes/assets``.

Brick maps from :mod:`OpenGLContext.scenegraph.surfaces`, and a directional lightmap of a pool of
warm light on the upper left of the wall: ambient light everywhere, and a dominant light that
falls away from the pool's centre and comes from the upper left, in front of the wall.

    python scripts/write_lightmap_sample_assets.py
"""
import os

import numpy as np
from PIL import Image

from OpenGLContext.passes import lightmapcoding
from OpenGLContext.scenegraph import surfaces

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      'docs', 'samples', 'nodes', 'assets')

#: Texels on a side of the lightmap images.
SIDE = 64


def lightmap(side=SIDE):
    """The ambient and direction images of the sample's pool of light, row 0 at the top."""
    rows, columns = np.mgrid[0:side, 0:side]
    across = (columns + 0.5) / side
    down = (rows + 0.5) / side
    distance = np.hypot(across - 0.28, down - 0.30)
    pool = np.exp(-(distance / 0.34) ** 2)
    ambient = np.ones((side, side, 3)) * np.array([0.10, 0.11, 0.14]) * (0.6 + 0.4 * (1.0 - down))[..., None]
    directional = pool[..., None] * np.array([1.6, 1.25, 0.85])
    heading = np.stack([-0.55 + 0.4 * (across - 0.28), 0.55 + 0.4 * (0.30 - down), np.full_like(across, 0.62)], axis=-1)
    first, second = lightmapcoding.encode(ambient, heading, directional)
    return first, second


def main():
    os.makedirs(ASSETS, exist_ok=True)
    base, _packed, normal = surfaces.images(surfaces.brick(256), relief=3.0)
    first, second = lightmap()
    for name, pixels, mode in (('lightmap-brick.png', base, 'RGB'), ('lightmap-brick-normal.png', normal, 'RGB'),
                               ('lightmap-ambient.png', first, 'RGBA'), ('lightmap-direction.png', second, 'RGBA')):
        Image.fromarray(pixels, mode).save(os.path.join(ASSETS, name), optimize=True)


if __name__ == '__main__':
    main()
