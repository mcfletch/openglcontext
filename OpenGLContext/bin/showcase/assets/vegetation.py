"""Vegetation: palms, a broad-leaved tree, shrubs, a clipped hedge and the grass of pavement cracks.

Trunks and limbs are tapered tubes (:func:`~OpenGLContext.bin.showcase.assets.kit.tube`).  Fronds and leaves are cards cut out by their
alpha (``foliage.frond``, ``foliage.leaf``, ``foliage.grass``), bent along arcs so a frond arches and droops and folds along its midrib.
The crown of a palm is three child transforms (``crown.outer``, ``crown.mid``, ``crown.inner``) that pivot at the top of the trunk, so
a scene can sway the fronds with a rotation of each, a few transforms per palm in place of one per frond.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

import numpy as np

from PIL import Image

from OpenGLContext.bin.showcase import gardenmap
from OpenGLContext.bin.showcase.assets import kit, materials, textures
from OpenGLContext.scenegraph import surfaces
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

__all__ = ['flower_bed', 'grass_edge', 'grass_patch', 'hedge', 'palm', 'shrub', 'tree']

GOLDEN = math.pi * (3.0 - math.sqrt(5.0))


def _coconut() -> Any:
    value = textures.fbm2(256, 10, 10, 6, 4)
    fibre = textures.fbm2(256, 80, 6, 7, 3)
    base = np.stack([0.22 + 0.12 * value, 0.2 + 0.12 * value, 0.07 + 0.04 * value], axis=-1) * (0.7 + 0.5 * fibre[..., None])
    return materials._textured(surfaces.Maps(np.clip(base, 0, 1), np.full((256, 256), 0.8), np.zeros((256, 256)), fibre), relief=3.0)


materials.register('coconut', _coconut)


def _foliage(picture: Callable[[], Image.Image], tint: tuple[float, float, float], transmission: float = 0.5, roughness: float = 0.55) -> Any:
    """A material for alpha-cut foliage: ``picture()`` as base colour, and light through the leaf (``diffuseTransmission``) in ``tint``."""
    def make() -> PhysicalMaterial:
        material = PhysicalMaterial(baseTexture=ImageDataTexture(image=picture()), baseColor=(1.0, 1.0, 1.0), metallic=0.0, roughness=roughness)
        material.diffuseTransmission = transmission
        material.diffuseTransmissionColor = tint
        return material
    return make


#: The crown foliage of broad-leaved trees: sprays of leaves with veins, each of its own tone; the three are mixed on a tree.
CANOPY = ('foliage.canopy.a', 'foliage.canopy.b', 'foliage.canopy.c')
materials.register(CANOPY[0], _foliage(lambda: gardenmap.leaf_spray(512, 11, 26, (58, 118, 40), 0), (0.5, 0.9, 0.24)), 'MASK', 0.45, solid=False)
materials.register(CANOPY[1], _foliage(lambda: gardenmap.leaf_spray(512, 12, 26, (74, 124, 36), 9), (0.6, 0.9, 0.22)), 'MASK', 0.45, solid=False)
materials.register(CANOPY[2], _foliage(lambda: gardenmap.leaf_spray(512, 13, 24, (46, 104, 44), 0), (0.42, 0.85, 0.3)), 'MASK', 0.45, solid=False)
materials.register('foliage.broad', _foliage(lambda: gardenmap.single_leaf(256, 5, (60, 116, 40)), (0.4, 0.78, 0.2)), 'MASK', 0.45, solid=False)
FLOWERS = {'pink': (236, 92, 132), 'white': (240, 236, 224), 'yellow': (244, 200, 52), 'red': (214, 48, 44), 'violet': (150, 98, 204)}


def _flowers(name: str, colour: tuple[int, int, int]) -> None:
    materials.register('foliage.flower.' + name, _foliage(lambda: gardenmap.flower_spray(512, 20 + len(name), colour), (0.8, 0.6, 0.5), 0.2), 'MASK', 0.45, solid=False)


for _name, _colour in FLOWERS.items():
    _flowers(_name, _colour)


def _noise3(points: np.ndarray, seed: int, frequency: float) -> np.ndarray:
    """Smooth pseudo-random values 0 to 1 at 3D ``points``, a sum of sines of random directions."""
    rng = np.random.default_rng(seed)
    total = np.zeros(len(points))
    for _ in range(6):
        direction = rng.normal(size=3)
        direction /= np.linalg.norm(direction)
        total += np.sin(points @ direction * frequency * (0.6 + rng.random()) + rng.random() * 6.28)
    return 0.5 + total / 12.0


def _frond_path(origin: np.ndarray, azimuth: float, elevation: float, length: float, droop: float, steps: int = 14) -> np.ndarray:
    """An arching frond: it leaves ``origin`` at ``elevation`` radians above the horizontal toward ``azimuth`` and bends down by ``droop`` along its length."""
    horizontal = np.array([math.cos(azimuth), 0.0, math.sin(azimuth)])
    up = np.array([0.0, 1.0, 0.0])
    points = [origin.copy()]
    for step in range(steps):
        s = (step + 0.5) / steps
        angle = elevation - droop * s ** 1.4
        points.append(points[-1] + (horizontal * math.cos(angle) + up * math.sin(angle)) * (length / steps))
    return np.asarray(points)


def palm(seed: int, height: float = 9.0) -> kit.Asset:
    """A palm ``height`` metres tall: a ringed trunk with a slight lean, a crown of about 36 arching fronds and some dead ones hanging, a cluster of coconuts.

    The fronds are alpha-cut cards with leaflets painted on them, two-sided.  ``crown.outer``, ``crown.mid`` and ``crown.inner`` are the
    transforms of the three rings of fronds, pivoting at the top of the trunk, for swaying.  The same ``seed`` gives the same palm.
    """
    def make() -> kit.Builder:
        rng = np.random.default_rng(1000 + seed)
        builder = kit.Builder('palm')
        scale = (height / 9.0) ** 0.4
        trunk_height = height - 2.1 * scale
        lean = rng.normal(size=2)
        lean = lean / max(np.linalg.norm(lean), 1e-6) * trunk_height * (0.04 + 0.08 * rng.random())
        controls = [(0, 0, 0), (lean[0] * 0.08, trunk_height * 0.33, lean[1] * 0.08), (lean[0] * 0.5, trunk_height * 0.72, lean[1] * 0.5), (lean[0], trunk_height, lean[1])]
        path = kit.bezier(controls, 34)
        t = np.linspace(0.0, 1.0, len(path))
        radius = 0.15 * (height / 9.0) ** 0.5 * (1.0 + 1.1 * (1 - t) ** 6 + 0.35 * np.exp(-((t - 0.98) / 0.05) ** 2) - 0.12 * t)
        builder.add('bark.palm', kit.tube(path, radius, 14, 1.1))
        top = path[-1]
        axis = path[-1] - path[-3]
        axis /= np.linalg.norm(axis)
        # the crown shaft where the fronds join, and a ring of old frond bases
        builder.add('foliage.hedge', kit.cylinder(radius[-1] * 1.15, 0.5, 12, radius[-1] * 0.85, 0.5, True, y0=0.0), matrix=kit.trs(top - (0, 0.28, 0)))
        count = 38
        groups: dict[str, list[tuple[kit.Geometry, str]]] = {'crown.outer': [], 'crown.mid': [], 'crown.inner': []}
        for k in range(count):
            u = k / (count - 1.0)                       # 0 youngest and upright, 1 oldest and drooping
            azimuth = k * GOLDEN + rng.normal() * 0.12
            elevation = math.radians(78 - 92 * u ** 0.9 + rng.normal() * 4)
            length = (2.3 + 2.0 * math.sin(math.pi * min(1.0, 0.25 + 0.75 * u))) * scale * (0.9 + 0.2 * rng.random())
            droop = 0.35 + 1.5 * u ** 1.2 + 0.15 * rng.normal()
            path_f = _frond_path(np.array([0.0, 0.1, 0.0]) + np.array([math.cos(azimuth), 0, math.sin(azimuth)]) * 0.08, azimuth, elevation, length, droop)
            width = (0.95 + 0.4 * rng.random()) * length / 3.4
            name = 'crown.inner' if u < 0.3 else ('crown.mid' if u < 0.66 else 'crown.outer')
            card = kit.card_strip(path_f, np.full(len(path_f), width), (0.0, 1.0, 0.0), across=2, curve=0.32)
            groups[name].append((card, 'foliage.frond' if k % 2 else 'foliage.frond.b'))
            # a second, crossed card gives a thin frond some body from the side
            if u > 0.15:
                crossed = kit.card_strip(path_f, np.full(len(path_f), width * 0.75), (math.cos(azimuth + 1.57) * 0.6, 0.8, math.sin(azimuth + 1.57) * 0.6), across=1, curve=0.4)
                groups[name].append((crossed, 'foliage.frond.b' if k % 2 else 'foliage.frond'))
            # the leaf stalk
            builder_stalk = kit.tube(path_f[:4], np.linspace(0.026, 0.018, 4), 5, 0.4)
            groups[name].append((builder_stalk, 'bark.palm'))
        for name, members in groups.items():
            part = builder.child(name, tuple(float(v) for v in top))
            for geometry, material in members:
                part.add(material, geometry)
        crown = builder.child('crown.dead', tuple(float(v) for v in top))
        for k in range(7):
            azimuth = k * GOLDEN * 2.0 + 0.4
            dead = _frond_path(np.array([math.cos(azimuth) * 0.1, -0.05, math.sin(azimuth) * 0.1]), azimuth, math.radians(-12 - 22 * rng.random()), 2.2 * scale, 1.2)
            crown.add('foliage.frond.dry', kit.card_strip(dead, np.full(len(dead), 0.9), (0.0, 1.0, 0.0), across=2, curve=0.5))
        # coconuts clustered under the crown
        for _ in range(9):
            a = rng.random() * 6.28
            r = 0.14 + 0.05 * rng.random()
            at = top + (math.cos(a) * r, -0.45 - 0.12 * rng.random(), math.sin(a) * r)
            builder.add('coconut', kit.sphere((0.09, 0.12, 0.09), 10), matrix=kit.trs(at, (0, 1, 0, a)))
        return builder

    return kit.cached(('palm', int(seed), round(float(height), 2)), make).instance()


# --- the broad-leaved tree ----------------------------------------------------------------------------------------

def _branch(rng: np.random.Generator, start: np.ndarray, direction: np.ndarray, length: float, radius: float, depth: int,
            limbs: list[tuple[np.ndarray, np.ndarray]], tips: list[tuple[np.ndarray, float]]) -> None:
    """Grow a limb from ``start`` along ``direction``, forking into two or three at its end, down to leaf clusters at the tips."""
    controls = np.array([start, start + direction * length * 0.35 + (0, 0.05 * length, 0), start + direction * length * 0.7 + rng.normal(size=3) * 0.05 * length,
                         start + direction * length])
    path = kit.bezier(controls, 8 + 2 * depth)
    radii = np.linspace(radius, radius * 0.55, len(path))
    limbs.append((path, radii))
    end = path[-1]
    if depth >= 3 or length < 0.7:
        tips.append((end, radius))
        return
    forks = 2 + int(rng.random() < 0.55)
    for _ in range(forks):
        spread = rng.normal(size=3) * 0.55
        child = direction * 0.8 + spread
        child[1] = abs(child[1]) * 0.8 + 0.1
        child /= np.linalg.norm(child)
        _branch(rng, end, child, length * (0.62 + 0.15 * rng.random()), radius * 0.62, depth + 1, limbs, tips)


def tree(seed: int, height: float = 7.5, leaves: tuple[str, ...] = ('foliage.leaf',)) -> kit.Asset:
    """A broad-leaved tree about ``height`` metres tall with a spreading crown: a forked trunk and limbs of tubes under clusters of alpha-cut leaf cards, dark enough to stand against a dusk sky.

    ``leaves`` names the materials of the cards, one of them to each card; ``CANOPY`` has leaf pictures with veins.  Its crown is the child
    transform ``crown`` (pivoting at the first fork) for swaying.
    """
    def make() -> kit.Builder:
        rng = np.random.default_rng(2000 + seed)
        builder = kit.Builder('tree')
        trunk_height = height * 0.36
        sway = rng.normal(size=2) * 0.18
        trunk = kit.bezier([(0, 0, 0), (sway[0] * 0.3, trunk_height * 0.4, sway[1] * 0.3), (sway[0], trunk_height * 0.8, sway[1]), (sway[0] * 1.2, trunk_height, sway[1] * 1.2)], 14)
        t = np.linspace(0, 1, len(trunk))
        girth = 0.2 * (height / 7.5)
        builder.add('bark.tree', kit.tube(trunk, girth * (1.0 + 1.0 * (1 - t) ** 5 - 0.25 * t), 14, 0.9))
        crown = builder.child('crown', tuple(float(v) for v in trunk[-1]))
        limbs: list[tuple[np.ndarray, np.ndarray]] = []
        tips: list[tuple[np.ndarray, float]] = []
        majors = 5 + int(rng.integers(0, 3))
        for k in range(majors):
            azimuth = k * GOLDEN * 1.7 + rng.normal() * 0.3
            elevation = 0.75 + 0.5 * rng.random()
            direction = np.array([math.cos(azimuth) * math.cos(elevation), math.sin(elevation), math.sin(azimuth) * math.cos(elevation)])
            _branch(rng, np.zeros(3), direction, height * 0.3, girth * 0.62, 0, limbs, tips)
        for path, radii in limbs:
            crown.add('bark.tree', kit.tube(path, radii, 6, 0.7, caps=True))
        # leaf clusters at the tips, and a dark mass inside so the crown is not see-through
        radius_crown = max(float(np.linalg.norm(tip[[0, 2]])) for tip, _ in tips) if tips else height * 0.3
        for tip, _ in tips:
            for _ in range(14 if leaves == ("foliage.leaf",) else 9):
                size = (1.0 + 0.9 * rng.random()) * (height / 7.5)
                around = tip + rng.normal(size=3) * 0.6 * size
                around[1] = max(around[1], tip[1] - 0.5 * size)
                turn = rng.random() * math.pi * 2
                tilt = (rng.random() - 0.3) * 1.2
                card = kit.quad(size, size)
                crown.add(leaves[int(rng.integers(0, len(leaves)))], card, matrix=kit.trs(around, (0, 1, 0, turn)) @ kit.trs(rotation=(1, 0, 0, tilt)))
        if tips and leaves == ('foliage.leaf',):
            tip_y = np.array([t[0][1] for t in tips])
            mass_y = float(tip_y.mean()) - 0.1 * height
            mass_h = max(0.25 * height, 0.35 * float(tip_y.max() - tip_y.min()) + 0.4)
            crown.add('foliage.dark', kit.sphere((radius_crown * 0.34, mass_h * 0.8, radius_crown * 0.34), 12), matrix=kit.trs((0.0, mass_y, 0.0)))
        return builder

    return kit.cached(('tree', int(seed), round(float(height), 2), leaves), make).instance()


# --- low growth --------------------------------------------------------------------------------------------------

def shrub(seed: int, radius: float = 1.0, leaves: tuple[str, ...] = ('foliage.leaf',), dense: bool = False) -> kit.Asset:
    """A rounded shrub about ``radius`` metres across: lumpy foliage masses under a skin of leaf cards, each wearing one of the materials ``leaves`` names.

    A ``dense`` shrub has small masses and 3.7 times the cards, which cover it where a sparse one shows its masses."""
    def make() -> kit.Builder:
        rng = np.random.default_rng(3000 + seed)
        builder = kit.Builder('shrub')
        blobs = 6
        for _ in range(blobs):
            at = rng.normal(size=3) * radius * 0.28
            at[1] = abs(at[1]) * 0.6 + radius * 0.4
            size = radius * ((0.18 + 0.12 * rng.random()) if dense else (0.4 + 0.25 * rng.random()))
            blob = kit.sphere((size, size * 0.8, size), 14, 0.4)
            displace = _noise3(blob.positions, int(rng.integers(0, 9999)), 2.5 / max(radius, 0.3)) - 0.5
            blob = blob._replace(positions=(blob.positions + blob.normals * displace[:, None] * size * 0.3).astype('f'))
            builder.add('foliage.dark', blob, matrix=kit.trs(at))
        for _ in range(int((260 if dense else 70) * radius)):
            direction = rng.normal(size=3)
            direction[1] = abs(direction[1]) * 0.6 + 0.2
            direction /= np.linalg.norm(direction)
            at = direction * radius * ((0.5 + 0.4 * rng.random()) if dense else (0.45 + 0.35 * rng.random())) + (0.0, radius * 0.45, 0.0)
            size = (0.36 if dense else 0.34) * radius + (0.14 if dense else 0.12)
            builder.add(leaves[int(rng.integers(0, len(leaves)))], kit.quad(size, size),
                        matrix=kit.trs(at, (0, 1, 0, rng.random() * 6.28)) @ kit.trs(rotation=(1, 0, 0, (rng.random() - 0.5) * 1.5)))
        return builder
    return kit.cached(('shrub', int(seed), round(float(radius), 2), leaves, dense), make).instance()


def hedge(length: float = 4.0, height: float = 1.1, width: float = 0.7, seed: int = 0) -> kit.Asset:
    """A clipped hedge ``length`` metres long along x: a rounded cross-section whose surface is lumpy with leaves."""
    def make() -> kit.Builder:
        builder = kit.Builder('hedge')
        stations = max(3, int(length / 0.08))
        sides = 28
        rings = []
        angles = np.linspace(0.0, 2 * math.pi, sides, endpoint=False)
        for i in range(stations):
            x = -length / 2.0 + length * i / (stations - 1.0)
            c, s = np.cos(angles), np.sin(angles)
            ring_z = width / 2.0 * np.sign(c) * np.abs(c) ** 0.4
            ring_y = height / 2.0 * np.sign(s) * np.abs(s) ** 0.4 + height / 2.0
            ring = np.stack([np.full(sides, x), ring_y, ring_z], axis=1)
            rings.append(ring)
        grid = np.asarray(rings)
        flat = grid.reshape(-1, 3)
        lump = _noise3(flat, 17 + seed, 9.0) * 0.7 + _noise3(flat, 33 + seed, 24.0) * 0.3
        centre = np.array([0.0, height / 2.0, 0.0])
        outward = flat - centre
        outward /= np.maximum(np.linalg.norm(outward, axis=1, keepdims=True), 1e-9)
        shaped = (flat + outward * (lump[:, None] - 0.5) * 0.12).reshape(grid.shape)
        shaped[:, :, 1] = np.maximum(shaped[:, :, 1], 0.0)
        builder.add('foliage.hedge', kit.loft(shaped, True, 0.5, True, caps='fb'))
        builder.add('soil', kit.box((length * 0.98, 0.06, width * 0.9), 0.02, 0.5), matrix=kit.trs((0.0, 0.03, 0.0)))
        return builder
    return kit.cached(('hedge', round(float(length), 2), round(float(height), 2), round(float(width), 2), int(seed)), make).instance()


def grass_edge(length: float = 3.0, seed: int = 0) -> kit.Asset:
    """A strip of grass tufts ``length`` metres long along x, tufts of crossed alpha-cut cards of varied size and lean, for a pavement crack or a kerb."""
    def make() -> kit.Builder:
        rng = np.random.default_rng(4000 + seed)
        builder = kit.Builder('grass_edge')
        count = max(2, int(length / 0.16))
        for _ in range(count):
            x = (rng.random() - 0.5) * length
            z = (rng.random() - 0.5) * 0.18
            size = 0.22 + 0.32 * rng.random()
            lean = (rng.random() - 0.5) * 0.4
            turn = rng.random() * math.pi
            for card in range(3):
                angle = turn + card * math.pi / 3.0
                geometry = kit.quad(size * 1.1, size)
                builder.add('foliage.grass', geometry,
                            matrix=kit.trs((x, size * 0.5 - 0.01, z), (0, 1, 0, angle)) @ kit.trs(rotation=(0, 0, 1, lean)))
        return builder
    return kit.cached(('grass_edge', round(float(length), 2), int(seed)), make).instance()


def flower_bed(length: float = 4.0, width: float = 1.0, seed: int = 0, colours: tuple[str, ...] = ('pink', 'white', 'yellow')) -> kit.Asset:
    """A bed ``length`` metres along x and ``width`` across, of mulch with flowers on stalks over broad leaves: clumps of crossed cards, each clump of one of ``colours`` (names of ``FLOWERS``)."""
    def make() -> kit.Builder:
        rng = np.random.default_rng(5000 + seed)
        builder = kit.Builder('flower_bed')
        builder.add('soil', kit.box((length, 0.1, width), 0.03, 0.5), matrix=kit.trs((0.0, 0.05, 0.0)))
        clumps = max(3, int(length * width * 2.4))
        for _ in range(clumps):
            x, z = (rng.random() - 0.5) * (length - 0.3), (rng.random() - 0.5) * (width - 0.2)
            size = 0.55 + 0.5 * rng.random()
            name = 'foliage.flower.' + colours[int(rng.integers(0, len(colours)))]
            turn = rng.random() * math.pi
            for card in range(3):
                builder.add(name, kit.quad(size, size), matrix=kit.trs((x, 0.07 + size * 0.5, z), (0, 1, 0, turn + card * math.pi / 3.0)))
        for _ in range(int(length * width * 1.5)):
            x, z = (rng.random() - 0.5) * length, (rng.random() - 0.5) * width
            size = 0.3 + 0.25 * rng.random()
            builder.add('foliage.broad', kit.quad(size, size), matrix=kit.trs((x, 0.07 + size * 0.5, z), (0, 1, 0, rng.random() * math.pi)))
        return builder
    return kit.cached(('flower_bed', round(float(length), 2), round(float(width), 2), int(seed), colours), make).instance()


def grass_patch(radius: float = 1.5, seed: int = 0, density: float = 38.0) -> kit.Asset:
    """A patch of long grass ``radius`` metres across: ``density`` tufts of crossed alpha-cut cards to a square metre, of varied size and lean."""
    def make() -> kit.Builder:
        rng = np.random.default_rng(6000 + seed)
        builder = kit.Builder('grass_patch')
        for _ in range(max(3, int(math.pi * radius * radius * density))):
            at = rng.normal(size=2) * radius * 0.45
            size = 0.28 + 0.42 * rng.random()
            lean = (rng.random() - 0.5) * 0.35
            turn = rng.random() * math.pi
            for card in range(2):
                builder.add('foliage.grass', kit.quad(size * 1.2, size),
                            matrix=kit.trs((float(at[0]), size * 0.5 - 0.01, float(at[1])), (0, 1, 0, turn + card * math.pi / 2.0)) @ kit.trs(rotation=(0, 0, 1, lean)))
        return builder
    return kit.cached(('grass_patch', round(float(radius), 2), int(seed), round(float(density), 1)), make).instance()
