"""The materials of the showcase assets, by name.

:func:`appearance` answers one shared :class:`Appearance` for a name, made the first time it is asked for, so
every asset that wears ``'steel.galvanized'`` shares one material and its textures and the renderer batches
the shapes that wear it.  :func:`names` lists what is registered.

A name says what a surface is, so the scene can mark some of them wet and others not: ``neon.*``, ``emit.*``
and ``lamp.*`` are light sources and are not wettable, ``glass.*`` is glass, ``paint.*`` and ``car.paint.*`` are
clear-coated enamel.  A colour is part of the name where it varies: ``paint:#c8102e`` is enamel of that sRGB
colour, ``neon:#ff2030`` an emissive tube of that colour, ``plastic:#3050a0`` moulded plastic.  :func:`register`
adds a material of one's own, for a picture baked for a sign, say.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Optional

import numpy as np
from PIL import Image

from OpenGLContext.bin.showcase.assets import textures
from OpenGLContext.scenegraph import basenodes, surfaces
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial, srgb_to_linear

__all__ = ['appearance', 'hex_colour', 'is_blended', 'is_solid', 'material', 'names', 'register', 'image_material']

#: Metals' linear reflectance, for materials that are bare metal.
ALUMINIUM = (0.91, 0.92, 0.92)
CHROME = (0.78, 0.78, 0.80)
BRASS = (0.88, 0.68, 0.33)


class _Entry:
    """How one name is made: the factory, and how its appearance is drawn."""

    def __init__(self, make: Callable[[], PhysicalMaterial], alpha: str = 'OPAQUE', cutoff: float = 0.5, solid: bool = True) -> None:
        self.make = make
        self.alpha = alpha
        self.cutoff = cutoff
        self.solid = solid
        self.material: Optional[PhysicalMaterial] = None
        self.appearance: Optional[Any] = None


_ENTRIES: dict[str, _Entry] = {}


def hex_colour(text: str) -> tuple[float, float, float]:
    """The linear RGB of an sRGB colour written ``#rrggbb``."""
    digits = text.lstrip('#')
    srgb = tuple(int(digits[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return srgb_to_linear(srgb)


def register(name: str, make: Callable[[], PhysicalMaterial], alpha: str = 'OPAQUE', cutoff: float = 0.5,
             solid: bool = True) -> None:
    """Register ``make``, called once the first time ``name`` is wanted, as the material ``name``.

    ``alpha`` is the appearance's ``alphaMode`` (``'OPAQUE'``, ``'MASK'`` or ``'BLEND'``); ``solid`` false makes a
    mesh wearing it two-sided.
    """
    _ENTRIES[name] = _Entry(make, alpha, cutoff, solid)


def image_material(name: str, picture: Image.Image, *, alpha: str = 'OPAQUE', cutoff: float = 0.5, solid: bool = True,
                   roughness: float = 0.6, metallic: float = 0.0, emissive: float = 0.0, normal: Optional[np.ndarray] = None,
                   **factors: Any) -> None:
    """Register ``name`` as a material whose base colour is ``picture``; with ``emissive`` above 0 the picture also glows at that strength."""
    def make() -> PhysicalMaterial:
        rgba = picture.convert('RGBA')
        settings: dict[str, Any] = dict(baseColor=(1.0, 1.0, 1.0), metallic=metallic, roughness=roughness)
        settings.update(factors)
        material = PhysicalMaterial(baseTexture=ImageDataTexture(image=rgba), **settings)
        if emissive > 0.0:
            material.emissiveTexture = ImageDataTexture(image=rgba.convert('RGB'))
            material.emissiveColor = (1.0, 1.0, 1.0)
            material.emissiveStrength = emissive
        if normal is not None:
            material.normalTexture = ImageDataTexture(image=Image.fromarray(normal, 'RGB'))
        return material
    register(name, make, alpha, cutoff, solid)


def _entry(name: str) -> _Entry:
    entry = _ENTRIES.get(name)
    if entry is None:
        entry = _dynamic(name)
        if entry is None:
            raise KeyError('no showcase material called %r; the registered names are %s' % (name, ', '.join(sorted(_ENTRIES))))
        _ENTRIES[name] = entry
    return entry


def material(name: str) -> PhysicalMaterial:
    """The shared material called ``name``."""
    entry = _entry(name)
    if entry.material is None:
        entry.material = entry.make()
        entry.material.DEF = name
    return entry.material


def appearance(name: str) -> Any:
    """The shared appearance wearing the material called ``name``."""
    entry = _entry(name)
    if entry.appearance is None:
        look = basenodes.Appearance(material=material(name))
        look.alphaMode = entry.alpha
        if entry.alpha == 'MASK':
            look.alphaCutoff = entry.cutoff
        entry.appearance = look
    return entry.appearance


def is_solid(name: str) -> bool:
    """Whether meshes wearing ``name`` are drawn one-sided."""
    return _entry(name).solid


def is_blended(name: str) -> bool:
    """Whether ``name`` is drawn in the blended pass, which a static store does not hold."""
    return _entry(name).alpha == 'BLEND'


def names() -> list[str]:
    """The registered names, sorted; names with a colour in them (``paint:#rrggbb``) are made when asked for."""
    return sorted(_ENTRIES)


# --- names with parameters -------------------------------------------------------------------------------------

def _dynamic(name: str) -> Optional[_Entry]:
    kind, _, rest = name.partition(':')
    if kind == 'paint':
        return _Entry(lambda: car_paint(hex_colour(rest.split(':')[0]), flake=float(rest.split(':')[1]) if ':' in rest else 0.0))
    if kind == 'enamel':
        return _Entry(lambda: enamel(hex_colour(rest.split(':')[0]), wear=float(rest.split(':')[1]) if ':' in rest else 0.5))
    if kind == 'neon':
        return _Entry(lambda: neon(hex_colour(rest.split(':')[0]), float(rest.split(':')[1]) if ':' in rest else 14.0))
    if kind == 'emit':
        return _Entry(lambda: neon(hex_colour(rest.split(':')[0]), float(rest.split(':')[1]) if ':' in rest else 6.0))
    if kind == 'plastic':
        return _Entry(lambda: plastic(hex_colour(rest.split(':')[0])))
    if kind == 'lens':
        return _Entry(lambda: lens(hex_colour(rest.split(':')[0]), float(rest.split(':')[1]) if ':' in rest else 5.0), 'OPAQUE')
    return None


def _textured(maps: surfaces.Maps, relief: float = 1.5, **factors: Any) -> PhysicalMaterial:
    material = surfaces.pbr_material(maps, relief=relief, **factors)
    assert isinstance(material, PhysicalMaterial)
    return material


def car_paint(colour: tuple[float, float, float], flake: float = 0.0) -> PhysicalMaterial:
    """Clear-coated automotive enamel of a linear ``colour``; ``flake`` above 0 adds metallic flake."""
    seed = int(sum(colour) * 1000) % 1000
    maps = textures.orange_peel_maps(256, colour, flake, seed)
    return _textured(maps, relief=0.2, metallic=0.0, clearcoat=1.0, clearcoatRoughness=0.04)


def enamel(colour: tuple[float, float, float], wear: float = 0.5) -> PhysicalMaterial:
    """Enamel on steel left outdoors: streaked with grime, chipped and rusting at the chips."""
    seed = int(sum(colour) * 1000) % 1000
    return _textured(textures.painted_metal_maps(512, colour, wear, 0.55, seed), relief=2.0)


def neon(colour: tuple[float, float, float], strength: float = 14.0) -> PhysicalMaterial:
    """A glowing tube or panel of ``colour``: an emissive surface with a smooth glass skin."""
    peak = max(colour) or 1.0
    tint = tuple(float(c) / peak for c in colour)
    return PhysicalMaterial(baseColor=tuple(0.15 * c for c in tint), metallic=0.0, roughness=0.15, emissiveColor=tint,
                            emissiveStrength=strength)


def lens(colour: tuple[float, float, float], strength: float = 5.0) -> PhysicalMaterial:
    """A lamp lens: a coloured glossy moulding that glows from within."""
    peak = max(colour) or 1.0
    tint = tuple(float(c) / peak for c in colour)
    return PhysicalMaterial(baseColor=tuple(0.4 * c for c in tint), metallic=0.0, roughness=0.12, emissiveColor=tint,
                            emissiveStrength=strength)


def plastic(colour: tuple[float, float, float]) -> PhysicalMaterial:
    """Moulded plastic of ``colour``."""
    seed = int(sum(colour) * 977) % 1000
    return _textured(textures.plastic_maps(256, colour, seed), relief=1.2)


# --- fixed names -----------------------------------------------------------------------------------------------

def _chrome() -> PhysicalMaterial:
    maps = surfaces.Maps(np.full((8, 8, 3), CHROME), np.full((8, 8), 0.06), np.ones((8, 8)), np.zeros((8, 8)))
    return _textured(maps, roughness=1.0)


def _steel_brushed() -> PhysicalMaterial:
    return _textured(surfaces.brushed_metal(256, (0.62, 0.63, 0.64), 0.32), relief=1.0)


def _aluminium() -> PhysicalMaterial:
    return _textured(surfaces.brushed_metal(256, ALUMINIUM, 0.22), relief=0.8)


def _galvanized() -> PhysicalMaterial:
    return _textured(textures.galvanized_maps(512, 3), relief=1.6)


def _galvanized_dirty() -> PhysicalMaterial:
    return _textured(textures.galvanized_maps(512, 11, grime=0.9), relief=1.6)


def _rubber() -> PhysicalMaterial:
    return _textured(textures.rubber_maps(256, 2), relief=1.5)


def _tyre_sidewall() -> PhysicalMaterial:
    picture = _sidewall_picture()
    return _textured(picture, relief=3.0)


def _sidewall_picture() -> surfaces.Maps:
    """Rubber with raised lettering and a pale ring, 1024 by 128: u goes round the tyre and v across its side."""
    from PIL import ImageDraw
    rows, columns = 128, 1024
    rubber = textures.rubber_maps(columns, 5, 0.04)
    height = rubber.height[:rows, :columns].copy()
    base = rubber.base[:rows, :columns].copy()
    rough = rubber.roughness[:rows, :columns].copy()
    letters = Image.new('L', (columns, rows), 0)
    draw = ImageDraw.Draw(letters)
    face = textures.font(22)
    marks = '   ROADHOLD   Radial Tubeless   P215/55R17 94V   MAX PRESS 51 PSI   TREADWEAR 420   '
    draw.text((6, 40), marks * 2, font=face, fill=255)
    draw.line([(0, 8), (columns, 8)], fill=170, width=3)
    draw.line([(0, 118), (columns, 118)], fill=140, width=2)
    ink = np.asarray(letters, 'f') / 255.0
    base = base + ink[..., None] * 0.06
    return surfaces.Maps(textures.clamp01(base), textures.clamp01(rough - 0.1 * ink), np.zeros((rows, columns)), height + 1.2 * ink)


def _rim_alloy() -> PhysicalMaterial:
    return _textured(surfaces.brushed_metal(256, (0.76, 0.77, 0.79), 0.2), relief=1.0)


def _glass_dark() -> PhysicalMaterial:
    return PhysicalMaterial(baseColor=(0.012, 0.018, 0.024), metallic=0.0, roughness=0.03, transparency=0.62)


def _glass_clear() -> PhysicalMaterial:
    return PhysicalMaterial(baseColor=(0.6, 0.72, 0.75), metallic=0.0, roughness=0.02, transparency=0.88)


def _glass_shop() -> PhysicalMaterial:
    return PhysicalMaterial(baseColor=(0.45, 0.55, 0.56), metallic=0.0, roughness=0.03, transparency=0.82)


def _lamp_housing() -> PhysicalMaterial:
    return _textured(textures.painted_metal_maps(256, (0.35, 0.37, 0.38), 0.2, 0.5, 21, gloss=0.4), relief=1.2)


def _concrete() -> PhysicalMaterial:
    return _textured(textures.concrete_maps(512, 4), relief=2.2)


def _concrete_dark() -> PhysicalMaterial:
    return _textured(textures.concrete_maps(512, 8, tone=0.3, stain=0.9), relief=2.2)


def _ground_neutral() -> PhysicalMaterial:
    value = 0.2 + 0.05 * textures.fbm2(256, 6, 6, 3, 4) + 0.02 * textures.fbm2(256, 64, 64, 4, 2)
    image = np.stack([value, value * 0.98, value * 0.95], axis=-1)
    return _textured(surfaces.Maps(image, np.full((256, 256), 0.7), np.zeros((256, 256)), textures.fbm2(256, 64, 64, 4, 2)), relief=0.08)


def _asphalt() -> PhysicalMaterial:
    return _textured(textures.asphalt_maps(512, 2), relief=2.5)


def _wood_pallet() -> PhysicalMaterial:
    maps = surfaces.wood(256, (0.55, 0.42, 0.27), rings=6)
    grey = 0.55 + 0.35 * textures.fbm2(256, 3, 3, 4)
    faded = surfaces.Maps(maps.base * grey[..., None] ** 1.5, np.clip(maps.roughness + 0.25, 0, 1), maps.metallic, maps.height)
    return _textured(faded, relief=2.0)


def _wood_bench() -> PhysicalMaterial:
    maps = surfaces.wood(256, (0.40, 0.24, 0.12), rings=8)
    return _textured(maps, relief=1.5)


def _bark_palm() -> PhysicalMaterial:
    return _textured(textures.bark_rings_maps(512, 2), relief=3.0)


def _bark_tree() -> PhysicalMaterial:
    base = textures.fbm2(512, 20, 3, 5, 4)
    ridges = textures.fbm2(512, 36, 4, 6, 3)
    value = 0.12 + 0.12 * base
    image = np.stack([value * 1.2, value, value * 0.8], axis=-1) * (0.7 + 0.5 * ridges[..., None])
    maps = surfaces.Maps(np.clip(image, 0, 1), np.full((512, 512), 0.9), np.zeros((512, 512)), ridges + 0.5 * base)
    return _textured(maps, relief=4.0)


def _frond(dry: float = 0.0, seed: int = 0) -> Callable[[], PhysicalMaterial]:
    def make() -> PhysicalMaterial:
        material = PhysicalMaterial(baseTexture=ImageDataTexture(image=textures.frond_image(seed=seed, dry=dry)),
                                    baseColor=(1.0, 1.0, 1.0), metallic=0.0, roughness=0.55)
        material.diffuseTransmission = 0.25
        material.diffuseTransmissionColor = (0.45, 0.8, 0.25)
        return material
    return make


def _leaf_broad() -> PhysicalMaterial:
    material = PhysicalMaterial(baseTexture=ImageDataTexture(image=textures.leaf_cluster_image(512, 3)),
                                baseColor=(1.0, 1.0, 1.0), metallic=0.0, roughness=0.6)
    material.diffuseTransmission = 0.25
    material.diffuseTransmissionColor = (0.35, 0.7, 0.2)
    return material


def _grass() -> PhysicalMaterial:
    return PhysicalMaterial(baseTexture=ImageDataTexture(image=textures.grass_image(256, 1)), baseColor=(1.0, 1.0, 1.0),
                            metallic=0.0, roughness=0.7)


def _hedge(gain: float = 1.0) -> PhysicalMaterial:
    value = textures.fbm2(256, 12, 12, 7, 5)
    leaf, _ = textures.voronoi(256, 40, 3)
    green = np.stack([0.04 + 0.05 * value, 0.1 + 0.12 * value, 0.03 + 0.03 * value], axis=-1) * (0.5 + 0.9 * leaf[..., None]) * gain
    maps = surfaces.Maps(np.clip(green, 0, 1), np.full((256, 256), 0.75), np.zeros((256, 256)), leaf)
    return _textured(maps, relief=3.0)


def _soil() -> PhysicalMaterial:
    value = textures.fbm2(256, 8, 8, 2, 5)
    image = np.stack([0.12 + 0.1 * value, 0.08 + 0.07 * value, 0.05 + 0.04 * value], axis=-1)
    return _textured(surfaces.Maps(image, np.full((256, 256), 0.95), np.zeros((256, 256)), value), relief=3.0)


def _rust() -> PhysicalMaterial:
    value = textures.fbm2(256, 6, 6, 3, 5)
    image = np.stack([0.28 + 0.18 * value, 0.1 + 0.07 * value, 0.04 + 0.03 * value], axis=-1)
    return _textured(surfaces.Maps(image, 0.7 + 0.25 * value, np.zeros((256, 256)), value), relief=3.0)


def _black_trim() -> PhysicalMaterial:
    return _textured(textures.plastic_maps(256, (0.012, 0.012, 0.014), 4, 0.55), relief=1.0)


def _rubber_seal() -> PhysicalMaterial:
    return _textured(textures.rubber_maps(128, 7, 0.02), relief=1.0)


def _wire() -> PhysicalMaterial:
    return PhysicalMaterial(baseColor=(0.02, 0.02, 0.022), metallic=0.0, roughness=0.55)


def _ceramic() -> PhysicalMaterial:
    return PhysicalMaterial(baseColor=(0.12, 0.2, 0.22), metallic=0.0, roughness=0.12, clearcoat=0.8)


def _plate() -> PhysicalMaterial:
    return PhysicalMaterial(baseColor=(0.85, 0.85, 0.8), metallic=0.0, roughness=0.35)


register('chrome', _chrome)
register('steel.brushed', _steel_brushed)
register('aluminium', _aluminium)
register('steel.galvanized', _galvanized)
register('steel.galvanized.dirty', _galvanized_dirty)
register('rubber', _rubber)
register('tyre.sidewall', _tyre_sidewall)
register('rim.alloy', _rim_alloy)
register('glass.dark', _glass_dark, 'BLEND')
register('glass.clear', _glass_clear, 'BLEND')
register('glass.shop', _glass_shop, 'BLEND')
register('lamp.housing', _lamp_housing)
register('concrete', _concrete)
register('concrete.dark', _concrete_dark)
register('asphalt', _asphalt)
register('ground.neutral', _ground_neutral)
register('wood.pallet', _wood_pallet)
register('wood.bench', _wood_bench)
register('bark.palm', _bark_palm)
register('bark.tree', _bark_tree)
register('foliage.frond', _frond(0.0, 0), 'MASK', 0.45, solid=False)
register('foliage.frond.b', _frond(0.0, 5), 'MASK', 0.45, solid=False)
register('foliage.frond.dry', _frond(0.85, 9), 'MASK', 0.45, solid=False)
register('foliage.leaf', _leaf_broad, 'MASK', 0.45, solid=False)
register('foliage.grass', _grass, 'MASK', 0.5, solid=False)
register('foliage.hedge', _hedge)
register('foliage.dark', lambda: _hedge(0.3))
register('soil', _soil)
register('rust', _rust)
register('trim.black', _black_trim)
register('rubber.seal', _rubber_seal)
register('wire', _wire)
register('ceramic', _ceramic)
register('plate', _plate)
