"""Vegetation: palms, trees, shrubs, hedges and the grass of pavement cracks."""
from __future__ import annotations

from OpenGLContext.bin.showcase.assets import kit

__all__ = ['grass_edge', 'hedge', 'palm', 'shrub', 'tree']


def palm(seed: int, height: float = 9.0) -> kit.Asset:
    """A palm ``height`` metres tall: a ringed trunk and a crown."""
    def make() -> kit.Builder:
        builder = kit.Builder('palm')
        builder.add('bark.palm', kit.revolve([(0.0, 0.0), (0.3, 0.0), (0.2, height), (0.0, height)], 12, 0.6))
        builder.add('foliage.hedge', kit.sphere((2.2, 0.8, 2.2), 10), matrix=kit.trs((0, height, 0)))
        return builder
    return kit.cached(('palm', seed, round(height, 2)), make).instance()


def shrub(seed: int, radius: float) -> kit.Asset:
    """A shrub about ``radius`` metres across."""
    def make() -> kit.Builder:
        return kit.Builder('shrub').add('foliage.hedge', kit.sphere(radius, 10), matrix=kit.trs((0, radius, 0)))
    return kit.cached(('shrub', seed, round(radius, 2)), make).instance()


def hedge(length: float) -> kit.Asset:
    """A clipped hedge ``length`` metres long along x."""
    def make() -> kit.Builder:
        return kit.Builder('hedge').add('foliage.hedge', kit.box((length, 1.1, 0.7), 0.15, 0.5), matrix=kit.trs((0, 0.55, 0)))
    return kit.cached(('hedge', round(length, 2)), make).instance()


def grass_edge(length: float) -> kit.Asset:
    """A strip of grass tufts ``length`` metres long along x."""
    def make() -> kit.Builder:
        return kit.Builder('grass_edge').add('foliage.hedge', kit.box((length, 0.2, 0.25), 0.06), matrix=kit.trs((0, 0.1, 0)))
    return kit.cached(('grass_edge', round(length, 2)), make).instance()


def tree(seed: int) -> kit.Asset:
    """A broad-leaved tree."""
    def make() -> kit.Builder:
        builder = kit.Builder('tree')
        builder.add('bark.tree', kit.revolve([(0.0, 0.0), (0.35, 0.0), (0.2, 4.0), (0.0, 4.0)], 12, 0.8))
        builder.add('foliage.hedge', kit.sphere((3.2, 2.4, 3.2), 12), matrix=kit.trs((0, 6.0, 0)))
        return builder
    return kit.cached(('tree', seed), make).instance()
