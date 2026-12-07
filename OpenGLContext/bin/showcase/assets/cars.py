"""Cars: ``car(kind, *, paint, seed=0, lights_on=True, underglow=None)``.

The body is one skin lofted along the car's length through cross-sections, each a ring of 24 points that follows the beltline,
the shoulder, the tumblehome of the cabin and the roof.  Side profiles (hood, windscreen, roof, rear glass, deck), plan width and
wheel arches are curves of the position along the car, so the five kinds are five sets of numbers.  The skin is cut by quad into
paint, glass, underbody and bed liner, which share their vertices and so their normals; the edges of the glass get a rubber seal
and the cabin gets an interior seen through it.

Parts that move are children of the car: ``wheel.front.left`` and the other three turn about their local x axis.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
from PIL import Image, ImageDraw

from OpenGLContext.bin.showcase.assets import kit, materials, textures, wheels

__all__ = ['KINDS', 'CarSpec', 'car']


@dataclass(frozen=True)
class CarSpec:
    """The numbers one kind of car is built from, in metres.  Positions along the car are fractions of ``length`` from the nose."""

    length: float
    width: float
    wheelbase: float
    wheel_radius: float
    wheel_width: float
    clearance: float
    belt: float
    #: (fraction, height) points of the top surface from nose to tail: grille top, hood, cowl, windscreen, roof, rear glass, deck, tail.
    top: tuple[tuple[float, float], ...]
    #: where the glass is: windscreen, rear glass (each a fraction range), and the side windows
    windscreen: tuple[float, float]
    rear_glass: tuple[float, float]
    side_windows: tuple[tuple[float, float], ...]
    tumblehome: float = 0.17
    #: the fraction of the length that front axle is behind the nose, and the rear axle is behind the nose
    axles: tuple[float, float] = (0.19, 0.76)
    #: (start, end) of an open bed behind the cab, as fractions; None for a closed body
    bed: Optional[tuple[float, float]] = None
    bumper_height: float = 0.42
    chrome_trim: bool = False
    lamp: str = 'round'
    police: bool = False
    spoke_count: int = 5
    seats: tuple[float, ...] = (0.52, 0.66)
    ride: float = 0.0
    paint_flake: float = 0.0


KINDS: dict[str, CarSpec] = {
    # a long 1980s coupe: a long hood, a short cabin with a formal roof, a long deck, chrome bumpers, four round lamps
    'lowrider': CarSpec(5.6, 2.0, 3.15, 0.31, 0.2, 0.13, 0.93,
                        ((0.0, 0.78), (0.03, 0.9), (0.1, 0.945), (0.4, 0.98), (0.425, 0.99), (0.5, 1.31), (0.53, 1.35), (0.67, 1.35), (0.71, 1.3), (0.8, 1.04),
                         (0.86, 1.02), (0.97, 1.02), (1.0, 0.97)),
                        (0.43, 0.51), (0.71, 0.795), ((0.535, 0.615), (0.635, 0.69)), tumblehome=0.14, axles=(0.17, 0.75),
                        bumper_height=0.36, chrome_trim=True, lamp='quad', spoke_count=14, paint_flake=0.6),
    'suv': CarSpec(4.9, 2.0, 2.95, 0.37, 0.25, 0.22, 1.08,
                   ((0.0, 0.8), (0.03, 1.0), (0.1, 1.1), (0.27, 1.14), (0.3, 1.15), (0.44, 1.72), (0.5, 1.78), (0.9, 1.78), (0.93, 1.74), (0.98, 1.45), (1.0, 1.1)),
                   (0.3, 0.44), (0.92, 0.985), ((0.47, 0.6), (0.62, 0.72), (0.74, 0.88)), tumblehome=0.2, axles=(0.2, 0.8),
                   bumper_height=0.52, lamp='wrap', spoke_count=6, seats=(0.5, 0.66, 0.8), paint_flake=0.5),
    'pickup': CarSpec(5.4, 2.02, 3.3, 0.38, 0.26, 0.25, 1.1,
                      ((0.0, 0.8), (0.03, 1.0), (0.1, 1.1), (0.28, 1.15), (0.31, 1.16), (0.4, 1.78), (0.45, 1.84), (0.6, 1.84), (0.625, 1.7), (0.65, 1.16),
                       (0.97, 1.16), (1.0, 1.1)),
                      (0.31, 0.4), (0.62, 0.628), ((0.455, 0.54), (0.555, 0.61)), tumblehome=0.17, axles=(0.2, 0.8), bed=(0.65, 0.985),
                      bumper_height=0.55, lamp='wrap', spoke_count=6, seats=(0.5,), paint_flake=0.5),
    'sedan': CarSpec(4.7, 1.82, 2.8, 0.33, 0.215, 0.15, 0.95,
                     ((0.0, 0.7), (0.03, 0.86), (0.1, 0.96), (0.27, 1.0), (0.3, 1.01), (0.43, 1.4), (0.5, 1.47), (0.61, 1.46), (0.74, 1.04), (0.78, 1.0),
                      (0.96, 1.0), (1.0, 0.92)),
                     (0.3, 0.45), (0.62, 0.77), ((0.48, 0.6), (0.62, 0.71)), tumblehome=0.2, axles=(0.19, 0.78), bumper_height=0.44, lamp='wrap', spoke_count=5, paint_flake=0.5),
    'police': CarSpec(5.0, 1.92, 2.95, 0.34, 0.235, 0.17, 0.98,
                      ((0.0, 0.72), (0.03, 0.88), (0.1, 0.99), (0.27, 1.03), (0.3, 1.04), (0.43, 1.42), (0.5, 1.5), (0.62, 1.49), (0.74, 1.06), (0.78, 1.02),
                       (0.96, 1.02), (1.0, 0.95)),
                      (0.3, 0.45), (0.62, 0.77), ((0.48, 0.6), (0.62, 0.71)), tumblehome=0.2, axles=(0.19, 0.78), bumper_height=0.46, lamp='wrap', police=True,
                      spoke_count=5),
}

#: Points in half a ring: the thirteen the section is described by, with a smooth point between each pair; half-ring point 2k is described point k.
HALF = 25


# --- the body ---------------------------------------------------------------------------------------------------

def _smooth(values: np.ndarray, width: int) -> np.ndarray:
    """``values`` blurred over ``width`` samples, its ends held."""
    kernel = np.hanning(width * 2 + 1)
    kernel /= kernel.sum()
    padded = np.concatenate([np.full(width, values[0]), values, np.full(width, values[-1])])
    return np.convolve(padded, kernel, mode='valid')


class _Body:
    """The rings of a car's skin and the classification of its quads."""

    def __init__(self, spec: CarSpec, seed: int) -> None:
        self.spec = spec
        length = spec.length
        self.z_nose = -length / 2.0
        self.wheel_z = (self.z_nose + spec.axles[0] * length, self.z_nose + spec.axles[1] * length)
        self.arch_radius = spec.wheel_radius + 0.085
        self.stations = self._stations()
        self.z = self.stations
        count = len(self.z)
        fractions = (self.z - self.z_nose) / length
        keys = np.asarray(spec.top)
        # the profile is smoothed over distance on an even grid, then read at the stations, so the stations' uneven spacing cannot show in it
        grid_f = np.linspace(0.0, 1.0, 600)
        spread = max(1, int(0.012 * 600))
        grid_top = _smooth(np.interp(grid_f, keys[:, 0], keys[:, 1]), spread)
        self.top = np.interp(fractions, grid_f, grid_top)
        self.fractions = fractions
        self.belt = np.full(count, spec.belt) + 0.0 * fractions
        # the belt rises a little over the cabin and falls toward the nose and tail
        self.belt += 0.02 * np.sin(math.pi * np.clip((fractions - 0.2) / 0.7, 0, 1))
        roof = float(keys[:, 1].max())
        self.cabin = np.clip((self.top - self.belt - 0.08) / max(roof - spec.belt - 0.08, 1e-3), 0.0, 1.0)
        grid_cabin = _smooth(np.clip((grid_top - spec.belt - 0.08) / max(roof - spec.belt - 0.08, 1e-3), 0.0, 1.0), 6)
        self.cabin = np.interp(fractions, grid_f, grid_cabin)
        plan = np.interp(fractions, [0.0, 0.035, 0.08, 0.2, 0.8, 0.93, 0.97, 1.0], [0.84, 0.92, 0.97, 1.0, 1.0, 0.985, 0.95, 0.86])
        self.half_width = spec.width / 2.0 * plan
        for wz in self.wheel_z:
            offset = (self.z - wz) / self.arch_radius
            self.half_width = self.half_width + 0.035 * np.clip(1 - offset ** 2, 0, 1) ** 0.5
        approach = np.interp(fractions, [0.0, 0.05, 0.12, 0.85, 0.95, 1.0], [0.46, 0.34, spec.clearance, spec.clearance, 0.34, 0.42])
        self.floor = approach
        self.arch = np.full(count, -1.0)
        for wz in self.wheel_z:
            dz = np.abs(self.z - wz)
            inside = dz < self.arch_radius
            height = spec.wheel_radius + np.sqrt(np.maximum(self.arch_radius ** 2 - dz ** 2, 0.0))
            self.arch = np.where(inside, np.maximum(self.arch, height), self.arch)
        self.rings = np.stack([self._ring(i) for i in range(count)])
        self.bed_mix = self._bed_mix()

    def _stations(self) -> np.ndarray:
        spec = self.spec
        base = self.z_nose + np.linspace(0.0, 1.0, 70) * spec.length
        extra = []
        for wz in self.wheel_z:
            theta = np.linspace(-math.pi / 2, math.pi / 2, 21)
            extra.append(wz + self.arch_radius * np.sin(theta) * 0.9999)
        keys = np.asarray(spec.top)[:, 0] * spec.length + self.z_nose
        dense = []
        for k in keys:
            dense.append(k + np.linspace(-0.1, 0.1, 5))
        z = np.unique(np.round(np.concatenate([base, *extra, *dense]), 5))
        z = z[(z >= self.z_nose) & (z <= self.z_nose + spec.length)]
        return z

    def _bed_mix(self) -> np.ndarray:
        spec = self.spec
        if spec.bed is None:
            return np.zeros(len(self.z))
        a, b = spec.bed
        ramp = 0.012
        return np.clip((self.fractions - a) / ramp, 0, 1) * np.clip((b - self.fractions) / ramp, 0, 1)

    def _ring(self, i: int) -> np.ndarray:
        spec = self.spec
        w = self.half_width[i]
        floor = self.floor[i]
        arch = self.arch[i]
        edge = max(floor + 0.03, arch + 0.0)
        belt = self.belt[i]
        top = self.top[i]
        c = self.cabin[i]
        height = max(top - belt, 0.05)
        tumble = spec.tumblehome * c * (spec.width / 2.0)
        x_belt = w * 0.975
        roof_half = max(x_belt - tumble, 0.2)
        points = [
            (0.0, floor),                                               # 0 underside, centre
            (w * 0.72, floor + 0.015),                                  # 1 underside, outer
            (w * 0.95, edge + 0.0),                                     # 2 rocker, bottom
            (w * 0.992, edge + 0.07),                                   # 3 rocker, outside
            (w, edge + (belt - edge) * 0.42),                           # 4 widest, the doors' lower half
            (w * 0.996, edge + (belt - edge) * 0.78),                   # 5
            (x_belt, belt),                                             # 6 beltline
            (x_belt - tumble * 0.3, belt + height * 0.27),              # 7 window sill
            (x_belt - tumble * 0.7, belt + height * 0.62),              # 8 mid glass
            (x_belt - tumble * 0.98, belt + height * 0.9),              # 9 top of the glass
            (roof_half * 0.9, top - 0.006 - 0.02 * (1 - c)),            # 10 roof edge
            (roof_half * 0.55, top + 0.002),                            # 11 roof, crowned
            (0.0, top + 0.008 + 0.02 * (1 - c)),                        # 12 centre line
        ]
        ring = np.array([(x, y) for x, y in points])
        mix = self._bed_mix()[i] if self.spec.bed else 0.0
        if mix > 0.0:
            rail = belt + 0.02
            floor_y = 0.86
            notch = np.array([(x_belt - tumble * 0.0, belt + 0.01), (x_belt - 0.02, rail), (x_belt - 0.09, rail), (x_belt - 0.095, rail - 0.05),
                              (x_belt - 0.1, floor_y + 0.04), (x_belt - 0.3, floor_y + 0.008), (0.0, floor_y)])
            ring[6:] = ring[6:] * (1 - mix) + notch * mix
        right = np.array([(x, y) for x, y in ring])
        return self._full(self._refined(right), self.z[i])

    @staticmethod
    def _refined(points: np.ndarray) -> np.ndarray:
        """A smooth point between each pair of ``points`` (a cubic through four neighbours), doubling the sections' resolution so the skin curves instead of facets."""
        padded = np.vstack([2 * points[0] - points[1], points, 2 * points[-1] - points[-2]])
        middles = (-padded[:-3] + 9 * padded[1:-2] + 9 * padded[2:-1] - padded[3:]) / 16.0
        refined = np.empty((2 * len(points) - 1, points.shape[1]))
        refined[0::2] = points
        refined[1::2] = middles
        return refined

    @staticmethod
    def _full(right: np.ndarray, z: float) -> np.ndarray:
        half = np.column_stack([right[:, 0], right[:, 1], np.full(len(right), z)])
        left = half[-2:0:-1].copy()
        left[:, 0] *= -1.0
        return np.concatenate([half, left])

    # -- classification ----------------------------------------------------------------------------------------

    def masks(self) -> dict[str, np.ndarray]:
        """Boolean ``(stations - 1, ring points)`` arrays for the parts of the skin."""
        spec = self.spec
        stations = len(self.z)
        points = 2 * HALF - 2
        j = np.arange(points)
        half = np.where(j < HALF, j, points - j)           # the point's place in the half ring; the quad j joins point j and j+1
        following = (j + 1) % points
        next_half = np.where(following < HALF, following, points - following)
        low = np.minimum(half, next_half) / 2.0
        high = np.maximum(half, next_half) / 2.0
        mid_f = ((self.fractions[:-1] + self.fractions[1:]) / 2.0)[:, None]
        cab = ((self.cabin[:-1] + self.cabin[1:]) / 2.0)[:, None]
        bed = ((self.bed_mix[:-1] + self.bed_mix[1:]) / 2.0)[:, None]
        side_glass = np.zeros((stations - 1, points), bool)
        for a, b in spec.side_windows:
            side_glass |= (mid_f > a) & (mid_f < b)
        side_glass &= (low >= 6)[None, :] & (high <= 9)[None, :] & (cab > 0.6)
        screen = (mid_f > spec.windscreen[0]) & (mid_f < spec.windscreen[1]) & (low >= 9)[None, :] & (high <= 12)[None, :]
        rear = (mid_f > spec.rear_glass[0]) & (mid_f < spec.rear_glass[1]) & (low >= 9)[None, :] & (high <= 12)[None, :] & (cab > 0.3)
        glass = side_glass | screen | rear
        underbody = np.broadcast_to((high <= 2)[None, :], (stations - 1, points)).copy()
        liner = (low >= 6)[None, :] & (bed > 0.5)
        grid_shape = (stations - 1, points)
        return dict(glass=glass, underbody=underbody & ~glass, liner=liner & ~glass, shape=np.empty(grid_shape, bool), side_glass=side_glass)


# --- paint, plates, textures -------------------------------------------------------------------------------------

def _plate_image(text: str) -> Image.Image:
    image = Image.new('RGBA', (256, 128), (232, 232, 224, 255))
    draw = ImageDraw.Draw(image)
    draw.rectangle([4, 4, 251, 123], outline=(20, 40, 110, 255), width=4)
    face = textures.font(70, True)
    width = draw.textlength(text, font=face)
    draw.text(((256 - width) / 2, 30), text, font=face, fill=(20, 40, 110, 255))
    draw.text((78, 8), 'FREEWAY', font=textures.font(16, True), fill=(20, 40, 110, 255))
    return image


materials.image_material('plate.front', _plate_image('OGL 1984'), roughness=0.35)
materials.image_material('plate.rear', _plate_image('4TH 117'), roughness=0.35)


def _leather(colour: tuple[float, float, float]) -> materials.PhysicalMaterial:
    rng = np.random.default_rng(3)
    fine = textures.fbm2(256, 90, 90, 3, 2)
    value = np.asarray(colour)[None, None, :] * (0.8 + 0.4 * fine[..., None])
    maps = textures.Maps(np.clip(value, 0, 1), 0.55 + 0.25 * fine, np.zeros((256, 256)), fine + 0.1 * rng.random((256, 256)))
    return materials._textured(maps, relief=2.0)


materials.register('interior.leather', lambda: _leather((0.06, 0.035, 0.03)))
materials.register('interior.dash', lambda: materials._textured(textures.plastic_maps(256, (0.025, 0.025, 0.03), 8, 0.5), relief=1.0))


# --- assembly ---------------------------------------------------------------------------------------------------

def _front_z(body: _Body) -> float:
    return body.z_nose


def _surface_point(body: _Body, z: float, point: float) -> np.ndarray:
    """The point numbered ``point`` of the right half-ring at ``z``, interpolated between stations."""
    i = int(np.clip(np.searchsorted(body.z, z) - 1, 0, len(body.z) - 2))
    t = (z - body.z[i]) / max(body.z[i + 1] - body.z[i], 1e-9)
    index = int(round(2 * point))
    return np.asarray(body.rings[i][index] * (1 - t) + body.rings[i + 1][index] * t)


def _ring_path(body: _Body, z: float, first: int, last: int, offset: float = 0.004) -> np.ndarray:
    """Points on the right side of the body at ``z`` from half-ring point ``first`` to ``last``, pushed outward a little, for a seam line."""
    pts = np.array([_surface_point(body, z, p) for p in np.arange(first, last + 0.01, 0.5)])
    pts[:, 0] += offset
    return pts


def _side_path(body: _Body, point: int, z0: float, z1: float, count: int = 30, offset: float = 0.004) -> np.ndarray:
    zs = np.linspace(z0, z1, count)
    pts = np.array([_surface_point(body, z, point) for z in zs])
    pts[:, 0] += offset
    return pts


def car(kind: str, *, paint: str = '#808080', seed: int = 0, lights_on: bool = True, underglow: Optional[str] = None) -> kit.Asset:
    """A car of ``kind`` in the sRGB colour ``paint`` (``'#rrggbb'``), nose toward -Z, standing on its wheels.

    The kinds are ``'lowrider'`` (a long coupe), ``'suv'``, ``'pickup'``, ``'sedan'`` and ``'police'`` (a sedan in livery with a light bar).
    ``lights_on`` switches the headlamps and lights the tail lamps; ``underglow`` (``'#rrggbb'``) adds an emissive tube under each sill and a
    ``PointLight`` named ``'underglow'`` beneath the car.  The asset has the two headlamp ``SpotLight`` nodes ``'headlamp.left'`` and
    ``'headlamp.right'`` and ``car.wheels``, the four wheel transforms ``'wheel.front.left'`` ... ``'wheel.rear.right'``, which turn about x.
    A police car has a red and a blue ``PointLight`` (``'beacon.red'``, ``'beacon.blue'``) for the scene to flash.  ``seed`` changes the
    wear on the paint and the plates.
    """
    if kind not in KINDS:
        raise ValueError('no car kind %r; the kinds are %s' % (kind, ', '.join(KINDS)))
    template = kit.cached(('car', kind, paint, int(seed), lights_on, underglow), lambda: _build(kind, paint, seed, lights_on, underglow))
    return template.instance()


def _build(kind: str, paint: str, seed: int, lights_on: bool, underglow: Optional[str]) -> kit.Builder:
    spec = KINDS[kind]
    body = _Body(spec, seed)
    builder = kit.Builder('car.' + kind)
    grid = kit.Grid(body.rings, closed=True, repeat=0.9)
    masks = body.masks()
    glass, underbody, liner = masks['glass'], masks['underbody'], masks['liner']
    paint_mask = ~(glass | underbody | liner)
    paint_name = 'paint:%s:%s' % (paint, spec.paint_flake) if spec.paint_flake else 'paint:' + paint
    if spec.police:
        white = _police_white(body)
        builder.add(paint_name, grid.select(paint_mask & ~white))
        builder.add('paint:#e9ebed', grid.select(paint_mask & white))
    else:
        builder.add(paint_name, grid.select(paint_mask))
    builder.add('trim.black', grid.select(underbody), grid.select(liner))
    builder.add('glass.dark', grid.select(glass, -0.012))
    # rubber seals round the glass
    for start, end in grid.edge_between(glass):
        builder.add('rubber.seal', kit.bar(start, end, 0.013 if spec.belt > 1.05 else 0.009, 4, 0.2, caps=False))
    # the ends of the skin: a fan over the first and last rings, as the grille panel behind the nose parts and the tail panel
    for end_index, name in ((0, 'front'), (len(body.z) - 1, 'rear')):
        ring = body.rings[end_index]
        builder.add(paint_name, kit.fan(ring, (0.0, 0.0, -1.0 if name == 'front' else 1.0), 0.9))
    _interior(builder, spec, body)
    _wheel_wells(builder, spec, body)
    _front_end(builder, spec, body, lights_on)
    _rear_end(builder, spec, body, seed, lights_on)
    _sides(builder, spec, body, seed)
    _wheels(builder, spec, body)
    if spec.police:
        _light_bar(builder, spec, body)
    if underglow:
        _underglow(builder, spec, body, underglow)
    _lights(builder, spec, body, lights_on)
    return builder


def _police_white(body: _Body) -> np.ndarray:
    """The quads of a police car painted white: the doors and the front quarter, between the sills and the beltline."""
    stations = len(body.z)
    points = 2 * HALF - 2
    j = np.arange(points)
    half = np.where(j < HALF, j, points - j) / 2.0
    mid_f = ((body.fractions[:-1] + body.fractions[1:]) / 2.0)[:, None]
    return (mid_f > 0.34) & (mid_f < 0.7) & (half >= 3)[None, :] & (half <= 5)[None, :] & np.ones((stations - 1, points), bool)


def _interior(builder: kit.Builder, spec: CarSpec, body: _Body) -> None:
    """Dashboard, steering wheel, seats and the rear shelf, seen through the glass."""
    z_front = body.z_nose + spec.windscreen[1] * spec.length
    z_back = body.z_nose + spec.rear_glass[0] * spec.length
    seat_y = spec.belt - 0.4
    width = spec.width * 0.5 - 0.22
    floor = spec.clearance + 0.05
    builder.add('interior.dash', kit.box((width * 2 - 0.1, 0.12, 0.24), 0.04, 0.5), matrix=kit.trs((0.0, spec.belt - 0.04, z_front - 0.08)))
    builder.add('interior.dash', kit.box((width * 2 - 0.1, 0.36, 0.34), 0.05, 0.5), matrix=kit.trs((0.0, spec.belt - 0.2, z_front - 0.1)))
    builder.add('interior.dash', kit.box((width * 2, 0.04, z_back - z_front), 0.0, 0.5), matrix=kit.trs((0.0, floor, (z_front + z_back) / 2.0)))
    ring = [(0.18 * math.cos(a), 0.18 * math.sin(a), 0.0) for a in np.linspace(0, 2 * math.pi, 18)]
    builder.add('interior.dash', kit.tube(ring, 0.014, 6, 0.1), matrix=kit.trs((-width * 0.5, spec.belt + 0.02, z_front + 0.38), (1, 0, 0, 1.15)))
    builder.add('interior.dash', kit.bar((-width * 0.5, spec.belt - 0.14, z_front + 0.12), (-width * 0.5, spec.belt + 0.0, z_front + 0.32), 0.022, 6))
    for index, fraction in enumerate(spec.seats):
        z = body.z_nose + fraction * spec.length
        for side in ((-1, 1) if index == 0 else (0,)):
            x = side * width * 0.5 if index == 0 else 0.0
            span = width * 0.44 if index == 0 else width * 1.7
            builder.add('interior.leather', kit.box((span, 0.16, 0.5), 0.06, 0.4), matrix=kit.trs((x, seat_y, z)))
            builder.add('interior.leather', kit.box((span, 0.5, 0.14), 0.06, 0.4), matrix=kit.trs((x, seat_y + 0.3, z + 0.26), (1, 0, 0, -0.2)))
            if index == 0:
                builder.add('interior.leather', kit.box((0.28, 0.18, 0.12), 0.05, 0.4), matrix=kit.trs((x, seat_y + 0.64, z + 0.3)))


def _wheel_wells(builder: kit.Builder, spec: CarSpec, body: _Body) -> None:
    """A dark half-cylinder round each wheel inside the arch, so the arch opens onto a well and not the inside of the skin."""
    radius = body.arch_radius - 0.004
    shell = kit.revolve([(radius, 0.0), (radius, 0.4), (radius - 0.01, 0.4), (radius - 0.01, 0.0)], 28, 0.4, arc=math.pi, sharp=[1, 2])
    # the shell's axis is y and its arc faces +z; the well has its axle along x and its arc facing up: new x, y, z from old y, z, x
    turn = np.eye(4)
    turn[:3, :3] = [[0, 1, 0], [0, 0, 1], [1, 0, 0]]
    geometry = kit.transformed(shell, turn)
    track = spec.width / 2.0 - 0.18
    for wz in body.wheel_z:
        for side in (-1, 1):
            builder.add('trim.black', geometry, matrix=kit.trs((side * track - 0.2, spec.wheel_radius, wz)))


def _bumper(builder: kit.Builder, spec: CarSpec, body: _Body, front: bool) -> None:
    sign = -1.0 if front else 1.0
    z_end = body.z_nose if front else body.z_nose + spec.length
    material = 'chrome' if spec.chrome_trim else ('paint:#1c1f22' if not spec.police else 'trim.black')
    y = spec.bumper_height
    half = spec.width / 2.0 * (0.84 if front else 0.86) + 0.02
    plan = [(-half * 0.97, y, z_end - sign * 0.55), (-half, y, z_end - sign * 0.25), (-half * 0.85, y, z_end + sign * 0.1), (-half * 0.4, y, z_end + sign * 0.16),
            (half * 0.4, y, z_end + sign * 0.16), (half * 0.85, y, z_end + sign * 0.1), (half, y, z_end - sign * 0.25), (half * 0.97, y, z_end - sign * 0.55)]
    smooth = kit.bezier(plan, 40)
    radius = 0.075 if spec.chrome_trim else 0.065
    builder.add(material, kit.tube(smooth, radius, 12, 0.3))
    # the plate seat
    return None


def _front_end(builder: kit.Builder, spec: CarSpec, body: _Body, lights_on: bool) -> None:
    z = body.z_nose
    # grille: a dark panel with horizontal chrome slats between the lamps
    grille_y = spec.bumper_height + 0.16
    builder.add('trim.black', kit.box((spec.width * 0.4, 0.2, 0.05), 0.012, 0.4), matrix=kit.trs((0.0, grille_y, z - 0.02)))
    for k in range(7):
        builder.add('chrome', kit.box((spec.width * 0.39, 0.012, 0.03), 0.004, 0.4), matrix=kit.trs((0.0, grille_y - 0.08 + k * 0.027, z - 0.048)))
    for k in range(-5, 6):
        builder.add('chrome', kit.box((0.01, 0.2, 0.026), 0.003, 0.4), matrix=kit.trs((k * spec.width * 0.036, grille_y, z - 0.05)))
    builder.add('chrome', kit.box((spec.width * 0.42, 0.018, 0.045), 0.006, 0.4), matrix=kit.trs((0.0, grille_y + 0.11, z - 0.03)))
    builder.add('chrome', kit.box((spec.width * 0.42, 0.018, 0.045), 0.006, 0.4), matrix=kit.trs((0.0, grille_y - 0.11, z - 0.03)))
    _bumper(builder, spec, body, True)
    lens = 'lens:#fff3d0:%s' % ('4' if lights_on else '0.0')
    lamp_y = grille_y + 0.02
    for side in (-1, 1):
        if spec.lamp == 'quad':
            for dy, r in ((0.06, 0.075), (-0.075, 0.062)):
                at = (side * (spec.width * 0.4), lamp_y + dy, z - 0.015)
                builder.add('chrome', kit.cylinder(r + 0.018, 0.05, 20, repeat=0.3, bevel=0.006), matrix=kit.trs(at, (1, 0, 0, -math.pi / 2)))
                builder.add(lens, kit.sphere((r, r, 0.03), 20), matrix=kit.trs((at[0], at[1], at[2] - 0.045)))
        else:
            at = (side * (spec.width * 0.36), lamp_y + 0.01, z - 0.01)
            builder.add('chrome', kit.box((0.36, 0.13, 0.05), 0.02, 0.3), matrix=kit.trs(at))
            builder.add(lens, kit.box((0.32, 0.1, 0.03), 0.04, 0.3), matrix=kit.trs((at[0], at[1], at[2] - 0.03)))
            builder.add('trim.black', kit.box((0.34, 0.015, 0.02), 0.0), matrix=kit.trs((at[0], at[1] + 0.03, at[2] - 0.05)))
        # amber marker and fog lamp under the bumper
        builder.add('lens:#ffa010:1.5', kit.box((0.1, 0.045, 0.02), 0.01), matrix=kit.trs((side * spec.width * 0.465, lamp_y - 0.05, z + 0.25)))
    builder.add('plate.front', kit.quad(0.36, 0.18), matrix=kit.trs((0.0, spec.bumper_height + 0.04, z - 0.12 - 0.075)) if spec.chrome_trim else kit.trs((0.0, spec.bumper_height + 0.01, z - 0.2)))


def _rear_end(builder: kit.Builder, spec: CarSpec, body: _Body, seed: int, lights_on: bool) -> None:
    z = body.z_nose + spec.length
    _bumper(builder, spec, body, False)
    brake = 'lens:#ff1a12:%s' % ('2.6' if lights_on else '0.6')
    y = float(np.interp(1.0, [f for f, _ in spec.top], [h for _, h in spec.top])) - 0.1
    for side in (-1, 1):
        if spec.lamp == 'quad':
            builder.add(brake, kit.box((0.62, 0.13, 0.03), 0.015, 0.3), matrix=kit.trs((side * spec.width * 0.28, y, z + 0.005)))
            builder.add('chrome', kit.box((0.66, 0.02, 0.04), 0.008, 0.3), matrix=kit.trs((side * spec.width * 0.28, y + 0.075, z + 0.01)))
            builder.add('chrome', kit.box((0.66, 0.02, 0.04), 0.008, 0.3), matrix=kit.trs((side * spec.width * 0.28, y - 0.075, z + 0.01)))
        else:
            builder.add(brake, kit.box((0.4, 0.2, 0.03), 0.02, 0.3), matrix=kit.trs((side * spec.width * 0.38, y - 0.0, z + 0.005)))
            builder.add('lens:#ffffff:0.3', kit.box((0.12, 0.05, 0.03), 0.01), matrix=kit.trs((side * spec.width * 0.38, y - 0.14, z + 0.005)))
        # exhaust tip
        builder.add('chrome', kit.bar((side * spec.width * 0.3, 0.26, z - 0.2), (side * spec.width * 0.3, 0.26, z + 0.17), 0.04, 14, 0.2))
        builder.add('trim.black', kit.bar((side * spec.width * 0.3, 0.26, z + 0.169), (side * spec.width * 0.3, 0.26, z + 0.171), 0.03, 12, 0.2))
    builder.add('plate.rear', kit.quad(0.36, 0.18), matrix=kit.trs((0.0, spec.bumper_height + 0.1, z + 0.06), (0, 1, 0, math.pi)))
    builder.add('chrome' if spec.chrome_trim else 'trim.black', kit.box((0.44, 0.04, 0.04), 0.01), matrix=kit.trs((0.0, spec.bumper_height + 0.23, z + 0.02)))


def _sides(builder: kit.Builder, spec: CarSpec, body: _Body, seed: int) -> None:
    """Door seams, handles, mirrors, side markers, wipers and the antenna."""
    seam = 'trim.black'
    door_fronts = [spec.side_windows[0][0] - 0.01]
    door_backs = [spec.side_windows[0][1] + 0.012]
    if len(spec.side_windows) > 1:
        door_backs.append(spec.side_windows[1][1] + 0.012)
        door_fronts.append(spec.side_windows[1][0] - 0.01)
    lines = sorted(set(door_fronts + door_backs))
    for side in (-1, 1):
        for fraction in lines:
            z = body.z_nose + fraction * spec.length
            path = _ring_path(body, z, 3, 6, 0.0025)
            path[:, 0] *= side
            builder.add(seam, kit.tube(path, 0.0045, 4, 0.2, caps=False))
        # the shut line along the bottom of the doors and the beltline moulding
        z0 = body.z_nose + (lines[0] - 0.015) * spec.length
        z1 = body.z_nose + (lines[-1] + 0.01) * spec.length
        path = _side_path(body, 3, z0, z1, 24, 0.002)
        path[:, 0] *= side
        builder.add(seam, kit.tube(path, 0.004, 4, 0.2, caps=False))
        belt = _side_path(body, 6, z0, z1, 24, 0.005)
        belt[:, 0] *= side
        builder.add('chrome' if spec.chrome_trim else 'trim.black', kit.tube(belt, 0.009, 6, 0.2, caps=False))
        # a door handle on each door, and a mirror
        for fraction in door_backs[:2]:
            z = body.z_nose + (fraction - 0.03) * spec.length
            p = _surface_point(body, z, 6)
            builder.add('chrome', kit.box((0.012, 0.03, 0.13), 0.006, 0.2), matrix=kit.trs((side * (p[0] + 0.006), p[1] - 0.07, z)))
        z = body.z_nose + (spec.side_windows[0][0] - 0.005) * spec.length
        p = _surface_point(body, z, 6)
        stalk = kit.bar((side * (p[0] - 0.02), p[1] + 0.06, z), (side * (p[0] + 0.14), p[1] + 0.12, z - 0.04), 0.014, 6)
        builder.add('paint:#101214', stalk)
        builder.add('paint:#101214', kit.box((0.05, 0.1, 0.15), 0.02, 0.2), matrix=kit.trs((side * (p[0] + 0.16), p[1] + 0.12, z - 0.06)))
        # side marker lamps
        builder.add('lens:#ffa010:1.2', kit.box((0.012, 0.04, 0.1), 0.004), matrix=kit.trs((side * (_surface_point(body, body.z_nose + 0.05 * spec.length, 4)[0] + 0.004), spec.belt - 0.15, body.z_nose + 0.05 * spec.length)))
    # roof antenna
    builder.add('steel.brushed', kit.bar((0.7, spec.belt + 0.05, body.z_nose + 0.9 * spec.length), (0.7, spec.belt + 0.15, body.z_nose + 0.9 * spec.length), 0.006, 4))


def _wheels(builder: kit.Builder, spec: CarSpec, body: _Body) -> None:
    track = spec.width / 2.0 - 0.18
    for name_z, wz in (('front', body.wheel_z[0]), ('rear', body.wheel_z[1])):
        for name_x, sign in (('left', -1), ('right', 1)):
            name = 'wheel.%s.%s' % (name_z, name_x)
            part = builder.child(name, (sign * track, spec.wheel_radius, wz))
            wheels.wheel(part, spec.wheel_radius, spec.wheel_width, spec.wheel_radius * 0.66, spec.spoke_count, 36, side=sign)
            builder.wheel_names.append(name)


def _underglow(builder: kit.Builder, spec: CarSpec, body: _Body, colour: str) -> None:
    glow = 'neon:%s:4' % colour
    for side in (-1, 1):
        z0, z1 = body.z_nose + 0.1 * spec.length, body.z_nose + 0.9 * spec.length
        path = np.array([[side * (spec.width / 2.0 * 0.88), spec.clearance - 0.02, z] for z in np.linspace(z0, z1, 12)])
        builder.add(glow, kit.tube(path, 0.014, 6, 0.2))
    for z in (body.z_nose + 0.1 * spec.length, body.z_nose + 0.9 * spec.length):
        path = np.array([[x, spec.clearance - 0.02, z] for x in np.linspace(-spec.width * 0.44, spec.width * 0.44, 8)])
        builder.add(glow, kit.tube(path, 0.014, 6, 0.2))
    tint = materials.hex_colour(colour)
    builder.light('PointLight', 'underglow', location=(0.0, 0.1, body.z_nose + spec.length / 2.0), color=tint, intensity=5.0, radius=6.0,
                  attenuation=(0.0, 0.0, 1.0))


def _light_bar(builder: kit.Builder, spec: CarSpec, body: _Body) -> None:
    roof = float(max(h for _, h in spec.top)) + 0.01
    z = body.z_nose + 0.52 * spec.length
    builder.add('plastic:#16181b', kit.box((1.1, 0.045, 0.3), 0.015, 0.3), matrix=kit.trs((0.0, roof + 0.022, z)))
    for side, name in ((-1, 'lens:#ff1810:5'), (1, 'lens:#1830ff:5')):
        for step in range(2):
            builder.add(name, kit.box((0.24, 0.07, 0.26), 0.03, 0.3), matrix=kit.trs((side * (0.15 + step * 0.26), roof + 0.075, z)))
    builder.add('lens:#fff8ee:1.5', kit.box((0.2, 0.04, 0.26), 0.02, 0.3), matrix=kit.trs((0.0, roof + 0.07, z)))
    builder.light('PointLight', 'beacon.red', location=(-0.4, roof + 0.4, z), color=(1.0, 0.08, 0.04), intensity=12.0, radius=14.0, attenuation=(0.0, 0.0, 1.0))
    builder.light('PointLight', 'beacon.blue', location=(0.4, roof + 0.4, z), color=(0.1, 0.2, 1.0), intensity=12.0, radius=14.0, attenuation=(0.0, 0.0, 1.0))


def _lights(builder: kit.Builder, spec: CarSpec, body: _Body, lights_on: bool) -> None:
    z = body.z_nose
    grille_y = spec.bumper_height + 0.18
    for side, name in ((-1, 'headlamp.left'), (1, 'headlamp.right')):
        x = side * spec.width * (0.4 if spec.lamp == 'quad' else 0.36)
        builder.light('SpotLight', name, location=(x, grille_y, z - 0.1), direction=(0.0, -0.07, -1.0), color=(1.0, 0.95, 0.82), intensity=9.0,
                      cutOffAngle=0.62, beamWidth=0.3, radius=45.0, attenuation=(0.0, 0.0, 1.0), on=lights_on)
