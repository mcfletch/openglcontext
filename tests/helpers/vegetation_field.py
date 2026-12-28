"""What more than one test module takes from ``tests/unit/world/test_vegetation_field.py``."""

import numpy as np

from OpenGLContext.scenegraph.vegetation.field import TreeSpecies, VegetationField


def _species(name='fir'):
    return TreeSpecies(name=name, mesh='%s.npz' % name,
                       solid=('oP', 'oN', 'oU', 'oI'), solidTexture='bark.png',
                       foliage=('bP', 'bN', 'bU', 'bI'),
                       foliageTexture='branch.png', impostor='%s_imp.png' % name)


def _forest(count=400, spread=800.0, kinds=1, seed=3):
    rng = np.random.default_rng(seed)
    positions = np.stack([rng.uniform(-spread, spread, count),
                          np.zeros(count),
                          rng.uniform(-spread, spread, count)], axis=-1)
    yaws = rng.uniform(0.0, 2 * np.pi, count)
    heights = rng.uniform(9.0, 18.0, count)
    kind = rng.integers(0, kinds, count)
    return positions, yaws, heights, kind


def _field(count=400, kinds=1, spread=800.0, **named):
    positions, yaws, heights, kind = _forest(count, spread=spread, kinds=kinds)
    species = [_species('kind%d' % i) for i in range(kinds)]
    return VegetationField(positions, yaws, heights, species,
                           species_id=kind, **named)
