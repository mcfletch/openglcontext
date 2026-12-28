"""The one colour an appearance gives to geometry that carries none of its own."""
from __future__ import annotations

from typing import Any

__all__ = ['appearance_solid_color']


def appearance_solid_color(appearance: Any, x3d: bool = False) -> tuple[float, float, float, float]:
    """The one colour an appearance draws geometry that carries no colour of
    its own -- a line, an unlit point cloud.

    Under X3D's rules (`x3d`) the material's emissive colour, as 19775-1
    gives it for lines and points. Under the engine's, a material that emits
    takes its emissive colour, because that is what an unlit surface of it
    looks like, and anything else its base/diffuse colour. White where there
    is no material at all, which is what a caller who gave the geometry no
    appearance is asking for.
    """
    material = getattr(appearance, 'material', None) if appearance else None
    if material is None:
        return (1.0, 1.0, 1.0, 1.0)
    alpha = 1.0 - float(getattr(material, 'transparency', 0.0) or 0.0)
    emissive = getattr(material, 'emissiveColor', None)
    if emissive is not None and (x3d or any(float(part) > 0.0 for part in emissive)):
        return (float(emissive[0]), float(emissive[1]), float(emissive[2]),
                alpha)
    base = getattr(material, 'baseColor', None)
    if base is None:
        base = getattr(material, 'diffuseColor', None)
    if base is None:
        return (1.0, 1.0, 1.0, alpha)
    return (float(base[0]), float(base[1]), float(base[2]), alpha)
