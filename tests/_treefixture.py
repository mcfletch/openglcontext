"""Small tree species on disk, for tests that need a forest and no content pack.

The files have the shape of a real species' (an ``.npz`` of a trunk and foliage one
unit tall, a bark picture, a foliage picture and a card), made of a few triangles and
flat colours.
"""
import json
import os

import numpy as np
from OpenGLContext import atomicfiles
from PIL import Image

__all__ = ['write_species']

#: The arrays of the two parts, under the engine's default key names.
_TRUNK = ('oP', 'oN', 'oU', 'oI')
_FOLIAGE = ('bP', 'bN', 'bU', 'bI')


def _cone(radius: float, low: float, high: float, sides: int = 6):
    """A cone's side as positions, normals, texture coordinates and indices."""
    angle = np.linspace(0.0, 2.0 * np.pi, sides + 1)
    around = np.stack([np.cos(angle), np.zeros_like(angle), np.sin(angle)], axis=1)
    base = around * radius + (0.0, low, 0.0)
    tip = np.tile((0.0, high, 0.0), (len(angle), 1))
    positions = np.concatenate([base, tip]).astype('f4')
    normals = np.concatenate([around, around]).astype('f4')
    uvs = np.concatenate([np.stack([angle / (2 * np.pi), np.full_like(angle, v)], axis=1)
                          for v in (1.0, 0.0)]).astype('f4')
    n = len(angle)
    indices = [i for k in range(sides) for i in (k, n + k, k + 1, k + 1, n + k, n + k + 1)]
    return positions, normals, uvs, np.asarray(indices, 'u4')


def _picture(path: str, colour, size=(16, 16)) -> None:
    Image.new('RGBA', size, colour).save(path)


def _write_cover(directory: str) -> None:
    """Two kinds of ground cover, each a card, as a ``cover.json`` names them."""
    species = []
    for name in ('grass', 'fern'):
        _picture(os.path.join(directory, name + '_card.png'), (60, 120, 40, 255))
        species.append({'name': name, 'card': name + '_card.png', 'clump': None,
                        'density': 0.5, 'height': 0.4})
    with atomicfiles.staged_file(os.path.join(directory, 'cover.json'), 'w') as handle:
        json.dump({'species': species}, handle)


def write_species(directory: str, names=('fir', 'noel', 'maple0', 'maple2')) -> str:
    """Write the files of each species in ``names`` into ``directory``; return it."""
    os.makedirs(directory, exist_ok=True)
    maple = ('cP', 'cN', 'cU', 'cI')
    for name in names:
        arrays = {}
        trunk = _cone(0.04, 0.0, 0.7)
        leaves = _cone(0.25, 0.2, 1.0)
        if name.startswith('maple'):
            keys = (('bP', 'bN', 'bU', 'bI'), maple)
        else:
            keys = (_TRUNK, _FOLIAGE)
        for part, named in zip((trunk, leaves), keys, strict=True):
            arrays.update(zip(named, part, strict=True))
        np.savez(os.path.join(directory, name + '.npz'), **arrays)
    for bark in ('fir_bark', 'noel_bark', 'maple_bark'):
        _picture(os.path.join(directory, bark + '.png'), (90, 62, 40, 255))
    for leaf in ('fir_branch', 'noel_branch', 'maple_leaves'):
        _picture(os.path.join(directory, leaf + '.png'), (40, 110, 45, 255))
    for card in ('fir_imp', 'noel_imp', 'maple_imp0', 'maple_imp2'):
        _picture(os.path.join(directory, card + '.png'), (30, 90, 40, 255), (16, 32))
    _write_cover(directory)
    return directory
