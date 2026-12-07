"""A steel lattice mast: four tapering legs, horizontal rings and diagonal bracing, built from tubes.  NumPy, no GL.

:func:`lattice_mast` returns the pieces as world-space geometry by role, so a caller gives the legs, the rings and the braces
their own materials, and the :class:`Mast` that holds them says where its sections end for the signs and platforms to be fixed.
The legs are round tubes that taper from the base width to the top width; each panel between two rings is braced by a pair of
diagonals that alternate in direction up the mast, as a transmission tower's are.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from OpenGLContext.bin.showcase import build
from OpenGLContext.scenegraph.surfaces import Geometry

__all__ = ['Mast', 'lattice_mast']


@dataclass
class Mast:
    """The geometry of a lattice mast, by role, and the heights of its rings."""

    legs: list[Geometry] = field(default_factory=list)
    rings: list[Geometry] = field(default_factory=list)
    braces: list[Geometry] = field(default_factory=list)
    plates: list[Geometry] = field(default_factory=list)
    #: Height of each ring above the foot, base first.
    levels: list[float] = field(default_factory=list)
    #: Half width (centre to leg axis) at each ring.
    half_widths: list[float] = field(default_factory=list)

    def width_at(self, height: float) -> float:
        """The half width between leg axes at ``height`` metres up the mast."""
        return float(np.interp(height, self.levels, self.half_widths))

    def all(self) -> list[Geometry]:
        """Every piece."""
        return [*self.legs, *self.rings, *self.braces, *self.plates]


def lattice_mast(at: tuple[float, float, float], height: float, base: float, top: float, *, panels: int = 8, yaw: float = 0.0,
                 leg_radius: float = 0.07, brace_radius: float = 0.035, sides: int = 10) -> Mast:
    """A mast standing at ``at`` of ``height`` metres, ``base`` wide between leg axes at the foot and ``top`` at the head.

    ``panels`` rings divide it into that many panels, each braced by two crossing diagonals; ``yaw`` turns it about its own axis.
    """
    if panels < 1 or height <= 0.0 or base <= 0.0 or top <= 0.0:
        raise ValueError('a mast needs a height, widths and at least one panel')
    mast = Mast()
    cos, sin = math.cos(yaw), math.sin(yaw)
    origin = np.asarray(at, 'f8')

    def corner(level: float, half: float, sx: float, sz: float) -> np.ndarray:
        x, z = sx * half, sz * half
        return np.asarray(origin + np.array([x * cos + z * sin, level, -x * sin + z * cos]))

    # panels get shorter toward the head, as the mast narrows
    fractions = np.linspace(0.0, 1.0, panels + 1) ** 1.15
    levels = fractions * height
    halves = (base + (top - base) * fractions) / 2.0
    mast.levels = [float(v) for v in levels]
    mast.half_widths = [float(v) for v in halves]
    signs = ((-1, -1), (1, -1), (1, 1), (-1, 1))
    for sx, sz in signs:
        mast.legs.append(build.tube(corner(levels[0], halves[0], sx, sz), corner(levels[-1], halves[-1], sx, sz), leg_radius, sides))
    for level, half in zip(levels, halves):
        for (ax, az), (bx, bz) in zip(signs, signs[1:] + signs[:1]):
            mast.rings.append(build.tube(corner(level, half, ax, az), corner(level, half, bx, bz), brace_radius * 1.1, 6))
    for index in range(panels):
        low, high = levels[index], levels[index + 1]
        half_low, half_high = halves[index], halves[index + 1]
        flip = index % 2 == 0
        for (ax, az), (bx, bz) in zip(signs, signs[1:] + signs[:1]):
            first = corner(low, half_low, ax, az) if flip else corner(low, half_low, bx, bz)
            second = corner(high, half_high, bx, bz) if flip else corner(high, half_high, ax, az)
            mast.braces.append(build.tube(first, second, brace_radius, 6))
            if index % 3 == 1:
                # a second diagonal the other way across the same face
                other_first = corner(low, half_low, bx, bz) if flip else corner(low, half_low, ax, az)
                other_second = corner(high, half_high, ax, az) if flip else corner(high, half_high, bx, bz)
                mast.braces.append(build.tube(other_first, other_second, brace_radius * 0.9, 6))
    # a base plate under each leg, with its anchor gusset
    for sx, sz in signs:
        foot = corner(0.0, halves[0], sx, sz)
        plate = build.placed_at(build.bar((0, 0.0, 0), (0, 0.04, 0), 0.5, 0.5), tuple(foot), yaw)
        mast.plates.append(plate)
    return mast
