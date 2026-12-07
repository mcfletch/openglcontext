"""Wheels: tyres with sidewalls, shoulders and grooved treads, alloy rims with spokes, brake discs and calipers, spoked bicycle wheels.

Every function builds along the x axis, the axle through the origin, so a wheel is added to a part that can turn about x.
"""
from __future__ import annotations

import math

import numpy as np

from OpenGLContext.bin.showcase.assets import kit

__all__ = ['bicycle_wheel', 'brake', 'rim', 'tyre', 'wheel']

_AXLE = kit.trs(rotation=(0, 0, 1, -math.pi / 2))     # the lathe's +y axis becomes the axle along +x


def tyre(radius: float = 0.33, width: float = 0.22, rim_radius: float = 0.215, sides: int = 48, grooves: int = 3,
         bead: float = 0.012) -> tuple[kit.Geometry, kit.Geometry]:
    """A tyre as ``(tread, sidewalls)``: the tread has ``grooves`` circumferential grooves between shoulders, the sidewalls a rounded bulge from the rim to the shoulder.

    The sidewall texture coordinates run once round the tyre's circumference from 0 to 2 and across it from 0 to 1, for the
    ``tyre.sidewall`` picture.
    """
    half = width / 2.0
    shoulder = radius - 0.035 * (radius / 0.33)
    tread_half = half * 0.8
    # the tread: from one shoulder across, dipping into each groove, to the other
    xs = np.linspace(-tread_half, tread_half, 4 + 3 * grooves + 1)
    profile = [(radius - 0.02, -half * 0.93)]
    profile.append((radius - 0.006, -tread_half))
    for x in xs[1:-1]:
        phase = (x / tread_half + 1.0) / 2.0 * grooves
        in_groove = abs((phase % 1.0) - 0.5) < 0.1 if grooves else False
        profile.append((radius - (0.011 if in_groove else 0.0), float(x)))
    profile.append((radius - 0.006, tread_half))
    profile.append((radius - 0.02, half * 0.93))
    tread = kit.revolve([(r, y) for r, y in profile], sides, 0.4, sharp=[], u_repeats=max(2, int(round(2 * math.pi * radius / 0.12))))
    walls = []
    for sign in (-1, 1):
        bulge = half * 1.04
        outline = [(shoulder + 0.012, sign * half * 0.93), (shoulder - 0.02, sign * bulge), ((shoulder + rim_radius) / 2.0, sign * bulge * 1.0),
                   (rim_radius + 0.03, sign * half * 0.92), (rim_radius + bead, sign * half * 0.82), (rim_radius, sign * half * 0.72)]
        if sign < 0:
            outline = outline[::-1]
        # profile direction keeps the outside on the right: on the -y side the sidewall runs outward in r
        arc = sum(math.dist(a, b) for a, b in zip(outline, outline[1:]))
        wall = kit.revolve(outline, sides, arc, u_repeats=2)
        walls.append(wall)
    return kit.transformed(tread, _AXLE), kit.transformed(kit.combine(walls), _AXLE)


def rim(radius: float = 0.215, width: float = 0.2, spokes: int = 5, sides: int = 40, dish: float = 0.05) -> tuple[kit.Geometry, kit.Geometry]:
    """An alloy rim as ``(metal, dark)``: the barrel with its lip, ``spokes`` tapering spokes to a hub with a centre cap and five lug nuts, and the dark recess behind the spokes."""
    half = width / 2.0
    barrel = kit.revolve([(radius - 0.004, half), (radius, half * 0.96), (radius + 0.004, half * 0.88), (radius - 0.02, half * 0.5),
                          (radius - 0.025, 0.0), (radius - 0.02, -half * 0.5), (radius + 0.004, -half * 0.88), (radius, -half * 0.96), (radius - 0.004, -half)],
                         sides, 0.3, sharp=[])
    face_y = half - dish
    parts = [barrel]
    hub_r = radius * 0.3
    for k in range(spokes):
        angle = 2 * math.pi * k / spokes
        direction = np.array([math.cos(angle), 0.0, math.sin(angle)])
        start = direction * hub_r * 0.9 + (0.0, face_y - 0.012, 0.0)
        end = direction * (radius - 0.02) + (0.0, face_y + 0.018, 0.0)
        spoke = kit.beam(start, end, 0.05, 0.026, 0.008, 0.3, up=(0, 1, 0))
        parts.append(spoke)
        # a rib along the back of each spoke
        parts.append(kit.beam(start + (0, -0.012, 0), end + (0, -0.03, 0), 0.016, 0.02, 0.004, 0.3))
    parts.append(kit.revolve([(0.0, face_y + 0.034), (hub_r * 0.9, face_y + 0.03), (hub_r, face_y + 0.012), (hub_r * 1.02, face_y - 0.03)], 20, 0.3, sharp=[]))
    parts.append(kit.revolve([(0.0, face_y + 0.05), (hub_r * 0.55, face_y + 0.044), (hub_r * 0.6, face_y + 0.03), (0.0, face_y + 0.03)], 16, 0.3, sharp=[1, 2]))
    for k in range(5):
        angle = 2 * math.pi * k / 5 + math.pi / 5
        at = np.array([math.cos(angle) * hub_r * 0.72, face_y + 0.034, math.sin(angle) * hub_r * 0.72])
        parts.append(kit.transformed(kit.cylinder(0.011, 0.014, 6, 0.011), kit.trs(at)))
    metal = kit.combine(parts)
    # the dark disc under the spokes, which reads as the shadowed inside of the wheel
    dark = kit.revolve([(0.0, face_y - 0.03), (radius - 0.025, face_y - 0.03), (radius - 0.025, face_y - 0.02), (0.0, face_y - 0.02)], sides, 0.3, sharp=[1, 2])
    return kit.transformed(metal, _AXLE), kit.transformed(dark, _AXLE)


def brake(radius: float = 0.13, half_width: float = 0.1) -> tuple[kit.Geometry, kit.Geometry]:
    """A brake disc as ``(disc, caliper)``; the caliper is a block astride the disc's top."""
    x = half_width - 0.09
    disc = kit.revolve([(0.04, x - 0.01), (radius, x - 0.01), (radius, x + 0.008), (0.04, x + 0.008)], 36, 0.3, sharp=[1, 2])
    caliper = kit.transformed(kit.box((0.05, 0.075, 0.12), 0.012, 0.3), kit.trs((x, radius * 0.86, 0.0)))
    return kit.transformed(disc, _AXLE), caliper


def wheel(builder: kit.Builder, radius: float = 0.33, width: float = 0.22, rim_radius: float = 0.215, spokes: int = 5, sides: int = 48,
          side: int = 1) -> None:
    """Add a complete wheel (tread, sidewalls, rim, brake) to ``builder``, its outer face toward ``side`` (+1 for +x, -1 for -x)."""
    tread, walls = tyre(radius, width, rim_radius, sides)
    metal, dark = rim(rim_radius, width * 0.9, spokes, 40)
    disc, caliper = brake(rim_radius * 0.62, width * 0.45)
    mirror = kit.trs(rotation=(0, 1, 0, 0)) if side > 0 else np.diag([-1.0, 1.0, 1.0, 1.0])
    for material, geometry in (('rubber', tread), ('tyre.sidewall', walls), ('rim.alloy', metal), ('trim.black', dark), ('steel.brushed', disc),
                               ('enamel:#b01818:0.1', caliper)):
        builder.add(material, geometry, matrix=mirror)


def bicycle_wheel(radius: float = 0.34, spokes: int = 32, tyre_radius: float = 0.022) -> tuple[kit.Geometry, kit.Geometry, kit.Geometry]:
    """A bicycle wheel as ``(tyre, rim and hub, spokes)``, the axle along x: a torus tyre, a rim hoop, a hub barrel, and ``spokes`` thin crossing spokes."""
    r = radius - tyre_radius
    hoop = kit.tube([(0.0, r * math.cos(a), r * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 64, endpoint=False)] + [(0.0, r, 0.0)], tyre_radius, 8, 0.2, caps=False)
    ring = [(0.0, (r - tyre_radius - 0.012) * math.cos(a), (r - tyre_radius - 0.012) * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 64, endpoint=False)]
    rim_geo = kit.tube(ring + [ring[0]], 0.011, 6, 0.2, caps=False)
    hub = kit.cylinder(0.018, 0.1, 10, repeat=0.2, y0=-0.05)
    hub = kit.transformed(hub, _AXLE)
    flange = [kit.transformed(kit.cylinder(0.034, 0.006, 12, repeat=0.2, y0=sy * 0.04 - 0.003), _AXLE) for sy in (-1, 1)]
    spoke_parts = []
    inner = r - tyre_radius - 0.012
    for k in range(spokes):
        a = 2 * math.pi * k / spokes
        offset = 0.04 * (1 if k % 2 else -1)
        hub_point = (offset, 0.03 * math.cos(a + 0.3 * (1 if k % 4 < 2 else -1)), 0.03 * math.sin(a + 0.3 * (1 if k % 4 < 2 else -1)))
        rim_point = (0.0, inner * math.cos(a), inner * math.sin(a))
        spoke_parts.append(kit.bar(hub_point, rim_point, 0.0013, 3, 0.2, caps=False))
    return hoop, kit.combine(rim_geo, hub, flange), kit.combine(spoke_parts)
