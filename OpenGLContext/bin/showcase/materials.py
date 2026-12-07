"""The showcase's materials, made on first use and shared: one node for each look, so the pass draws its users together."""
from __future__ import annotations

import math
from typing import Any, Callable

import numpy as np

from OpenGLContext.bin.showcase import textures
from OpenGLContext.scenegraph import surfaces
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.surfaces import Maps

__all__ = ['LIGHT_THRESHOLD', 'Materials', 'corrugated', 'emissive', 'paint']

#: The emissive colour, in linear radiance, at which a shape lights its surroundings (``emissiveLightThreshold``).
LIGHT_THRESHOLD = 3.0


def _supports_wettable() -> bool:
    try:
        PhysicalMaterial(wettable=False)
    except AttributeError:
        return False
    return True


#: The fields every glowing material is given so the weather leaves it dry, where the engine has the weather.
DRY: dict[str, Any] = {'wettable': False} if _supports_wettable() else {}


def paint(colour: tuple[float, float, float], roughness: float = 0.5, metallic: float = 0.0, **fields: Any) -> PhysicalMaterial:
    """A plain painted material."""
    return PhysicalMaterial(baseColor=colour, metallic=metallic, roughness=roughness, **fields)


def emissive(colour: tuple[float, float, float], strength: float, base: tuple[float, float, float] = (0.02, 0.02, 0.02),
             roughness: float = 0.4, **fields: Any) -> PhysicalMaterial:
    """A glowing material the weather leaves dry: neon, a lit panel, a lamp."""
    return PhysicalMaterial(baseColor=base, metallic=0.0, roughness=roughness, emissiveColor=colour, emissiveStrength=strength,
                            **DRY, **fields)


def corrugated(size: int = 256, count: int = 16, colour: tuple[float, float, float] = (0.45, 0.46, 0.48), vertical: bool = True) -> Maps:
    """Corrugated sheet: ridges ``count`` to a repeat, in the direction a roll-up door's slats or a wall's profile run."""
    axis = np.linspace(0.0, 1.0, size, endpoint=False)
    wave = 0.5 + 0.5 * np.sin(2.0 * math.pi * count * axis)
    height = np.tile(wave[None, :] if vertical else wave[:, None], (size, 1) if vertical else (1, size))
    grain = surfaces.fbm(size, 30, 5, octaves=3)
    base = np.asarray(colour)[None, None, :] * (0.8 + 0.25 * height[..., None] + 0.12 * grain[..., None])
    return Maps(np.clip(base, 0.0, 1.0), np.clip(0.45 + 0.2 * (1.0 - height) + 0.1 * grain, 0.0, 1.0), np.full((size, size), 0.9), height)


class Materials:
    """Looks by name: ``materials['kerb']`` answers the same node every time."""

    def __init__(self) -> None:
        self._made: dict[str, Any] = {}
        self._makers: dict[str, Callable[[], Any]] = {
            'kerb': lambda: surfaces.pbr_material(textures.concrete_plain(512, 4, (0.38, 0.375, 0.36)), roughness=1.0, metallic=0.0),
            'kerb_paint': lambda: surfaces.pbr_material(textures.kerb_painted(), roughness=1.0, metallic=0.0),
            'ceramic': lambda: paint((0.55, 0.55, 0.5), 0.3),
            'footing': lambda: surfaces.pbr_material(textures.concrete_plain(512, 6, (0.3, 0.3, 0.29)), roughness=1.0, metallic=0.0),
            'void': lambda: paint((0.012, 0.012, 0.014), 0.9),
            'ground': lambda: surfaces.pbr_material(textures.asphalt_road(16.0, 16.0, 32.0, 90, lanes=1), roughness=1.0, metallic=0.0, **DRY),
            'steel_grey': lambda: surfaces.pbr_material(surfaces.brushed_metal(256, (0.42, 0.44, 0.47), 0.45), roughness=1.0, metallic=1.0),
            'steel_dark': lambda: paint((0.045, 0.047, 0.052), 0.45, 0.85),
            'galvanised': lambda: surfaces.pbr_material(surfaces.brushed_metal(256, (0.55, 0.57, 0.58), 0.55), roughness=1.0, metallic=1.0),
            'alu': lambda: PhysicalMaterial(baseColor=(0.82, 0.83, 0.85), metallic=1.0, roughness=0.32),
            'chrome': lambda: PhysicalMaterial(baseColor=(0.95, 0.95, 0.96), metallic=1.0, roughness=0.08),
            'rubber': lambda: paint((0.022, 0.022, 0.024), 0.82),
            'canopy_white': lambda: surfaces.pbr_material(textures.grimy_wall((0.62, 0.62, 0.6), 512, 31), roughness=1.0, metallic=0.0),
            'canopy_roof': lambda: surfaces.pbr_material(textures.grimy_wall((0.16, 0.165, 0.17), 512, 32), roughness=1.0, metallic=0.0),
            'canopy_soffit': lambda: paint((0.42, 0.43, 0.46), 0.55, 0.0),
            'red_paint': lambda: paint((0.55, 0.035, 0.03), 0.4, 0.2, clearcoat=0.5, clearcoatRoughness=0.2),
            'paint_white': lambda: paint((0.55, 0.55, 0.5), 0.55),
            'soil': lambda: paint((0.07, 0.045, 0.03), 0.95),
            'flower_pink': lambda: paint((0.7, 0.12, 0.3), 0.6),
            'flower_yellow': lambda: paint((0.8, 0.6, 0.05), 0.6),
            'flower_white': lambda: paint((0.75, 0.75, 0.7), 0.6),
            'umbrella_red': lambda: paint((0.6, 0.04, 0.05), 0.5),
            'umbrella_blue': lambda: paint((0.04, 0.12, 0.5), 0.5),
            'umbrella_yellow': lambda: paint((0.75, 0.55, 0.04), 0.5),
            'umbrella_black': lambda: paint((0.03, 0.03, 0.035), 0.5),
            'leaf_brown': lambda: paint((0.16, 0.09, 0.03), 0.8),
            'leaf_green': lambda: paint((0.07, 0.14, 0.03), 0.7),
            'butt': lambda: paint((0.5, 0.4, 0.3), 0.9),
            'yellow_paint': lambda: paint((0.8, 0.55, 0.04), 0.45),
            'wall_cream': lambda: surfaces.pbr_material(textures.grimy_wall((0.62, 0.55, 0.42), 512, 21), roughness=1.0, metallic=0.0),
            'wall_teal': lambda: surfaces.pbr_material(textures.grimy_wall((0.12, 0.32, 0.32), 512, 22, courses=14), roughness=1.0, metallic=0.0),
            'wall_dark': lambda: surfaces.pbr_material(textures.grimy_wall((0.17, 0.16, 0.17), 512, 23), roughness=1.0, metallic=0.0),
            'brick': lambda: surfaces.pbr_material(surfaces.brick(256, courses=8, bricks=4, colour=(0.33, 0.11, 0.06)), roughness=1.0, metallic=0.0),
            'brick_dark': lambda: surfaces.pbr_material(surfaces.brick(256, courses=8, bricks=4, colour=(0.2, 0.085, 0.06)), roughness=1.0, metallic=0.0),
            'concrete_wall': lambda: surfaces.pbr_material(textures.concrete_plain(512, 7, (0.3, 0.295, 0.285)), roughness=1.0, metallic=0.0),
            'render_warm': lambda: surfaces.pbr_material(textures.grimy_wall((0.4, 0.36, 0.3), 512, 24), roughness=1.0, metallic=0.0),
            'spandrel_glass': lambda: PhysicalMaterial(baseColor=(0.035, 0.045, 0.055), metallic=0.3, roughness=0.14, **DRY),
            'facade_glass': lambda: PhysicalMaterial(baseColor=(0.03, 0.04, 0.055), metallic=0.0, roughness=0.04, **DRY),
            'roof': lambda: surfaces.pbr_material(surfaces.sandstone(256, colour=(0.2, 0.19, 0.18)), roughness=1.0, metallic=0.0),
            'rolldoor': lambda: surfaces.pbr_material(corrugated(256, 12, (0.32, 0.33, 0.34)), roughness=1.0, metallic=1.0),
            'corrugated': lambda: surfaces.pbr_material(corrugated(256, 20, (0.55, 0.57, 0.58), vertical=False), roughness=1.0, metallic=1.0),
            'glass_dark': lambda: PhysicalMaterial(baseColor=(0.02, 0.028, 0.035), metallic=0.0, roughness=0.04),
            'wood': lambda: surfaces.pbr_material(surfaces.wood(256, colour=(0.36, 0.2, 0.09)), roughness=1.0, metallic=0.0),
            'neon_red': lambda: emissive((1.0, 0.035, 0.025), 12.0),
            'neon_amber': lambda: emissive((1.0, 0.32, 0.04), 10.0),
            'neon_cyan': lambda: emissive((0.05, 0.75, 1.0), 8.0),
            'neon_amber_dim': lambda: emissive((1.0, 0.32, 0.04), 2.8),
            'neon_red_dim': lambda: emissive((1.0, 0.035, 0.025), 2.8),
            'neon_magenta': lambda: emissive((1.0, 0.06, 0.55), 14.0),
            'halo_orange': lambda: emissive((1.0, 0.38, 0.06), 12.0),
            'panel': lambda: emissive((1.0, 0.86, 0.66), 5.0, (0.6, 0.6, 0.6)),
            'panel_cool': lambda: emissive((0.8, 0.9, 1.0), 5.0, (0.6, 0.6, 0.6)),
            'window_warm': lambda: emissive((1.0, 0.7, 0.4), 4.0, (0.1, 0.1, 0.1)),
            'sodium': lambda: emissive((1.0, 0.52, 0.16), 10.0),
            'led_cool': lambda: emissive((0.75, 0.9, 1.0), 10.0),
            'beacon_red': lambda: emissive((1.0, 0.02, 0.02), 12.0),
            'headlamp': lambda: emissive((1.0, 0.92, 0.75), 9.0, (0.8, 0.8, 0.8)),
        }

    def __getitem__(self, name: str) -> Any:
        if name not in self._made:
            try:
                self._made[name] = self._makers[name]()
            except KeyError:
                raise KeyError('no material named %r; the names are %s' % (name, ', '.join(sorted(self._makers)))) from None
        return self._made[name]

    def add(self, name: str, material: Any) -> Any:
        """Register a material made elsewhere (a sign's, a per-tower one) under ``name``."""
        self._made[name] = material
        return material

    def names(self) -> list[str]:
        """The names of the looks that can be asked for."""
        return sorted(set(self._makers) | set(self._made))
