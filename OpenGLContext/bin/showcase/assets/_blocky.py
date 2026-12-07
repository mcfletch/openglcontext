"""Stand-in geometry: a box or two with an honest material, so a function of the API has a node to return."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from OpenGLContext.bin.showcase.assets import kit

__all__ = ['blocky']


def blocky(key: Any, size: Sequence[float], material: str = 'paint:#808080', lift: float = 0.0, radius: float = 0.03) -> kit.Asset:
    """An asset that is a rounded box of ``size`` standing on the ground, its front toward -Z."""
    def make() -> kit.Builder:
        builder = kit.Builder(str(key))
        builder.add(material, kit.box(size, radius, 1.0), matrix=kit.trs((0.0, size[1] / 2.0 + lift, 0.0)))
        return builder
    return kit.cached(('blocky', key), make).instance()
