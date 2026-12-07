"""Poles and what hangs from them: street lamps, floodlights, traffic lights, utility poles and wires."""
from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
from PIL import Image, ImageDraw

from OpenGLContext.bin.showcase.assets import kit, materials, textures

__all__ = ['cable_span', 'pole_with_wires', 'security_floodlight', 'street_lamp', 'traffic_light']

#: The tint of a sodium lamp and of a white LED, linear.
SODIUM = (1.0, 0.62, 0.27)
LED_WHITE = (0.82, 0.92, 1.0)


def _lamp_number_sticker() -> Image.Image:
    image = Image.new('RGBA', (128, 64), (240, 200, 20, 255))
    draw = ImageDraw.Draw(image)
    draw.rectangle([3, 3, 124, 60], outline=(15, 15, 15, 255), width=3)
    draw.text((14, 10), 'L-4417', font=textures.font(34, True), fill=(15, 15, 15, 255))
    return image


def _hazard_sticker() -> Image.Image:
    image = Image.new('RGBA', (128, 128), (235, 190, 20, 255))
    draw = ImageDraw.Draw(image)
    draw.polygon([(64, 10), (120, 112), (8, 112)], outline=(15, 15, 15, 255), width=8)
    draw.rectangle([59, 44, 69, 82], fill=(15, 15, 15, 255))
    draw.ellipse([58, 90, 70, 102], fill=(15, 15, 15, 255))
    return image


def _led_array() -> Image.Image:
    image = Image.new('RGB', (256, 128), (60, 66, 72))
    draw = ImageDraw.Draw(image)
    for row in range(4):
        for column in range(8):
            x, y = 14 + column * 30, 14 + row * 28
            draw.rounded_rectangle([x, y, x + 22, y + 20], radius=4, fill=(235, 245, 255))
    return image


materials.image_material('sticker.lamp.number', _lamp_number_sticker(), roughness=0.35)
materials.image_material('sticker.hazard', _hazard_sticker(), roughness=0.4)
materials.image_material('led.array', _led_array(), emissive=7.0, roughness=0.2)


def _pole_profile(height: float, base_radius: float, top_radius: float) -> list[tuple[float, float]]:
    """A tapered pole's profile from y = 0.4 to ``height``, with a slip-joint collar a third of the way up and a cap."""
    third = height * 0.34
    def radius(y: float) -> float:
        return base_radius + (top_radius - base_radius) * (y - 0.4) / (height - 0.4)
    return [(radius(0.4), 0.4), (radius(third), third), (radius(third) + 0.012, third), (radius(third) + 0.012, third + 0.1),
            (radius(third + 0.1), third + 0.1), (radius(height - 0.04), height - 0.04), (top_radius * 0.5, height)]


def _cobra_head(length: float = 0.86, width: float = 0.34, rise: float = 0.15) -> kit.Geometry:
    """The housing of a cobra-head luminaire: a streamlined shell that narrows toward the arm, its underside flat, running along -z from the arm at z = 0."""
    stations = 20
    sides = 24
    rings = []
    for index in range(stations):
        t = index / (stations - 1.0)
        # a blunt nose at the far end and a neck at the arm
        half = width / 2.0 * (0.34 + 0.66 * min(1.0, t * 1.6)) * (1.0 - (max(0.0, t - 0.78) / 0.22) ** 2) ** 0.5
        top = rise * (0.45 + 0.55 * min(1.0, t * 2.0)) * (1.0 - (max(0.0, t - 0.8) / 0.2) ** 2.4) ** 0.5
        ring = []
        for k in range(sides):
            a = 2 * math.pi * k / sides
            x = half * math.cos(a)
            y = top * max(0.0, math.sin(a)) ** 0.8 - 0.035 * max(0.0, -math.sin(a)) ** 0.6
            ring.append((x, y, -length * t))
        rings.append(ring)
    return kit.loft(np.asarray(rings), closed=True, repeat=0.5, outward=True, caps='fb')


def _cobra(builder: kit.Builder, height: float, direction: float, tint: tuple[float, float, float], intensity: float,
           name: str, led: bool) -> None:
    """One arm and its luminaire, reaching toward ``direction`` (+1 for -z, -1 for +z), added to ``builder``."""
    sign = -direction
    arm = kit.bezier([(0, height - 0.55, 0), (0, height + 0.35, sign * 0.25), (0, height + 0.55, sign * 1.0), (0, height + 0.42, sign * 1.7)], 20)
    builder.add('steel.galvanized', kit.tube(arm, np.linspace(0.05, 0.036, len(arm)), 10, 0.5))
    hold = arm[13]
    brace = kit.bezier([(0, height - 1.25, 0), (0, height - 0.55, sign * 0.55), tuple(hold)], 12)
    builder.add('steel.galvanized', kit.tube(brace, 0.02, 8, 0.5))
    end = np.array([0.0, height + 0.42, sign * 1.7])
    # the luminaire hangs from the arm's end, its flat underside level; seen from the arm it points along the arm
    face = 1.0 if direction > 0 else -1.0
    head = _cobra_head() if not led else kit.box((0.78, 0.075, 0.36), 0.03, 0.5, faces='xXyYzZ')
    turn = (0, 1, 0, 0.0 if face > 0 else math.pi)
    lower = np.array([0.0, -0.08, 0.0])
    if led:
        shift = end + lower + np.array([0.0, 0.0, sign * 0.3])
        builder.add('lamp.housing', head, matrix=kit.trs(shift, turn))
        builder.add('led.array', kit.quad(0.62, 0.28), matrix=kit.trs(shift + np.array([0, -0.04, 0]), turn) @ kit.trs(rotation=(1, 0, 0, -math.pi / 2)))
        lens_at = shift + np.array([0.0, -0.045, 0.0])
        # a visor ring round the LED panel and a mounting boss
        builder.add('trim.black', kit.box((0.2, 0.06, 0.1), 0.02), matrix=kit.trs(end + np.array([0, -0.03, sign * 0.05]), turn))
    else:
        base = end + lower + np.array([0.0, 0.0, sign * 0.0])
        builder.add('lamp.housing', head, matrix=kit.trs(base + np.array([0.0, 0.0, -sign * 0.0]), turn))
        centre = base + np.array([0.0, -0.0, sign * 0.43])
        builder.add('trim.black', kit.sphere((0.255, 0.03, 0.2), 20), matrix=kit.trs(centre + np.array([0, -0.032, 0]), turn))
        builder.add('lens:#ff9a3c:4', kit.sphere((0.235, 0.05, 0.178), 20), matrix=kit.trs(centre + np.array([0, -0.052, 0]), turn))
        builder.add('chrome', kit.cylinder(0.02, 0.04, 10), matrix=kit.trs(base + np.array([0.0, 0.1, sign * 0.15]), turn))
        # the hinged cover's seam and the latch
        builder.add('trim.black', kit.box((0.3, 0.004, 0.012), 0.0), matrix=kit.trs(base + np.array([0.0, 0.092, sign * 0.5]), turn))
        builder.add('steel.brushed', kit.box((0.05, 0.02, 0.03), 0.008), matrix=kit.trs(base + np.array([0.0, 0.082, sign * 0.72]), turn))
        lens_at = centre + np.array([0, -0.08, 0])
    builder.light('SpotLight', name, location=tuple(float(v) for v in lens_at), direction=(0.0, -1.0, 0.0), color=tint,
                  intensity=intensity, cutOffAngle=1.2, beamWidth=0.7, radius=45.0, attenuation=(0.0, 0.0, 1.0))


def street_lamp(style: str = 'cobra', height: float = 8.5, lit: bool = True, tint: Sequence[float] | None = None,
                intensity: float = 70.0) -> kit.Asset:
    """A street lamp ``height`` metres to its arm, lighting the ground under it with a ``SpotLight`` named ``'luminaire'``.

    ``style`` is ``'cobra'`` (a curved arm and a cobra-head luminaire, sodium orange unless ``tint`` says), ``'led'``
    (a flat LED panel on the same arm, cool white), ``'double'`` (a cobra head each way along z) or ``'post'`` (a
    decorative lantern on a shorter fluted pole).  The pole is tapered with a base plate, bolts, a shroud and a service
    hatch with a number plate.  ``intensity`` is the spot's, inverse-square from its lens.  The arm reaches toward -z.
    """
    if style not in ('cobra', 'led', 'double', 'post'):
        raise ValueError('no street lamp style %r; the styles are cobra, led, double and post' % (style,))
    key = ('street_lamp', style, round(height, 2), tuple(tint) if tint else None, round(intensity, 2))

    def make() -> kit.Builder:
        builder = kit.Builder('street_lamp')
        base_r, top_r = (0.12, 0.05) if style != 'post' else (0.12, 0.07)
        # base plate, bolts and the shroud
        builder.add('steel.galvanized', kit.box((0.44, 0.035, 0.44), 0.008, 0.5), matrix=kit.trs((0, 0.0175, 0)))
        for sx in (-1, 1):
            for sz in (-1, 1):
                builder.add('steel.brushed', kit.cylinder(0.016, 0.07, 6), matrix=kit.trs((sx * 0.17, 0.035, sz * 0.17)))
        builder.add('steel.galvanized.dirty', kit.cylinder(0.215, 0.42, 12, 0.145, 0.5, True, y0=0.035, bevel=0.012))
        builder.add('steel.galvanized', kit.revolve(_pole_profile(height, base_r, top_r), 12 if style != 'post' else 16, 0.5))
        builder.add('steel.galvanized', kit.cylinder(0.14, 0.07, 12, 0.118, 0.5, True, y0=0.42))
        # the service hatch on +x: the door, its seam, hinge and handle
        door = kit.box((0.028, 0.5, 0.2), 0.012, 0.5)
        builder.add('enamel:#6b7075:0.4', door, matrix=kit.trs((0.118, 1.0, 0.0), (0, 1, 0, 0.0)))
        for dy in (-0.255, 0.255):
            builder.add('trim.black', kit.box((0.004, 0.006, 0.215), 0.0), matrix=kit.trs((0.123, 1.0 + dy, 0.0)))
        for dz in (-0.105, 0.105):
            builder.add('trim.black', kit.box((0.004, 0.52, 0.006), 0.0), matrix=kit.trs((0.123, 1.0, dz)))
        builder.add('steel.brushed', kit.box((0.03, 0.09, 0.025), 0.008), matrix=kit.trs((0.14, 1.0, 0.05)))
        builder.add('sticker.lamp.number', kit.box((0.004, 0.1, 0.2), 0.0, 0.2), matrix=kit.trs((0.1, 2.4, 0.0)))
        colour = tuple(tint) if tint is not None else (LED_WHITE if style == 'led' else SODIUM)
        if style == 'post':
            _post_lantern(builder, height, colour, intensity)
        else:
            _cobra(builder, height, 1.0, colour, intensity, 'luminaire', style == 'led')
            if style == 'double':
                _cobra(builder, height, -1.0, colour, intensity, 'luminaire.back', False)
        return builder

    asset = kit.cached(key, make).instance()
    if not lit:
        for light in asset.lights:
            light.on = False
    return asset


def _post_lantern(builder: kit.Builder, height: float, colour: tuple[float, float, float], intensity: float) -> None:
    """A decorative lantern on top of the pole: a cap, a glass lamp and a finial; the pole's fluted collar."""
    profile = [(0.0, height - 0.04), (0.1, height - 0.04), (0.085, height + 0.03), (0.04, height + 0.05)]
    builder.add('steel.galvanized', kit.revolve(profile, 16, 0.5, sharp=[1]))
    glass = [(0.0, height + 0.03), (0.15, height + 0.1), (0.2, height + 0.3), (0.17, height + 0.5), (0.0, height + 0.55)]
    builder.add('lens:#ffc27a:5', kit.revolve(glass, 20, 0.5))
    for k in range(8):
        a = 2 * math.pi * k / 8
        builder.add('steel.galvanized', kit.bar((0.17 * math.cos(a), height + 0.1, 0.17 * math.sin(a)),
                                                (0.17 * math.cos(a), height + 0.52, 0.17 * math.sin(a)), 0.008, 5))
    builder.add('steel.galvanized', kit.revolve([(0.0, height + 0.52), (0.23, height + 0.52), (0.2, height + 0.6), (0.06, height + 0.76),
                                                 (0.0, height + 0.8)], 16, 0.5, sharp=[1]))
    builder.add('chrome', kit.sphere(0.035, 10), matrix=kit.trs((0, height + 0.82, 0)))
    builder.light('SpotLight', 'luminaire', location=(0.0, height + 0.25, 0.0), direction=(0.0, -1.0, 0.0), color=colour,
                  intensity=intensity * 0.6, cutOffAngle=1.4, beamWidth=0.9, radius=35.0, attenuation=(0.0, 0.0, 1.0))


def security_floodlight(height: float = 4.2, tint: Sequence[float] = LED_WHITE, intensity: float = 90.0) -> kit.Asset:
    """A pole-mounted LED floodlight: a finned housing in a yoke under a visor, with a ``SpotLight`` named ``'flood'`` aimed down and toward -z."""
    def make() -> kit.Builder:
        builder = kit.Builder('security_floodlight')
        builder.add('steel.galvanized', kit.box((0.3, 0.03, 0.3), 0.006, 0.5), matrix=kit.trs((0, 0.015, 0)))
        builder.add('steel.galvanized.dirty', kit.revolve([(0.0, 0.03), (0.1, 0.03), (0.07, height), (0.0, height)], 10, 0.5, sharp=[1]))
        head_at = np.array([0.0, height + 0.05, -0.38])
        builder.add('steel.galvanized', kit.beam((0, height - 0.15, 0.0), tuple(head_at + (0, 0.0, 0.1)), 0.07, 0.06, 0.012))
        tilt = (1, 0, 0, 0.55)           # nose down
        body = kit.box((0.5, 0.06, 0.36), 0.02, 0.5)
        builder.add('lamp.housing', body, matrix=kit.trs(head_at + np.array([0, 0.03, 0]), tilt))
        for fin in range(9):
            x = -0.22 + fin * 0.055
            builder.add('lamp.housing', kit.box((0.012, 0.07, 0.34), 0.0, 0.5), matrix=kit.trs(head_at + np.array([x, 0.09, 0.0]), tilt))
        builder.add('emit:#e6f0ff:8', kit.quad(0.44, 0.3),
                    matrix=kit.trs(head_at + np.array([0, 0.0, -0.01]), tilt) @ kit.trs(rotation=(1, 0, 0, -math.pi / 2)))
        builder.add('trim.black', kit.box((0.5, 0.008, 0.06), 0.0, 0.5), matrix=kit.trs(head_at + np.array([0, -0.06, -0.2]), tilt))
        for sx in (-1, 1):
            builder.add('steel.galvanized', kit.beam(tuple(head_at + (sx * 0.27, 0.12, 0.0)), tuple(head_at + (sx * 0.27, -0.12, 0.0)), 0.03, 0.02))
        builder.light('SpotLight', 'flood', location=tuple(float(v) for v in head_at + (0, -0.1, -0.12)), direction=(0.0, -0.8, -0.6), color=tuple(tint),
                      intensity=intensity, cutOffAngle=0.95, beamWidth=0.55, radius=35.0, attenuation=(0.0, 0.0, 1.0))
        return builder
    return kit.cached(('security_floodlight', round(height, 2), tuple(tint), round(intensity, 2)), make).instance()


def _signal_head(builder: kit.Builder, at: Sequence[float], lit: str) -> None:
    """A vertical three-lamp signal head at ``at`` facing -z: black housing, three visors and the lens of the lit lamp glowing."""
    x, y, z = at
    builder.add('plastic:#101112', kit.box((0.36, 1.08, 0.3), 0.03, 0.5), matrix=kit.trs((x, y, z)))
    for index, (name, colour) in enumerate((('red', '#ff1a10'), ('amber', '#ffb000'), ('green', '#18ff60'))):
        yy = y + 0.34 - 0.34 * index
        on = name == lit
        lens = 'lens:%s:%s' % (colour, '9' if on else '0.0')
        builder.add(lens, kit.sphere((0.14, 0.14, 0.05), 16), matrix=kit.trs((x, yy, z - 0.145)))
        shell = kit.revolve([(0.2, 0.0), (0.2, 0.21), (0.17, 0.21), (0.17, 0.0)], 16, 0.5, arc=math.pi, sharp=[1, 2])
        builder.add('plastic:#101112', shell, matrix=kit.trs((x, yy, z - 0.12), (1, 0, 0, -math.pi / 2)))
    if lit:
        colour = {'red': (1.0, 0.1, 0.05), 'amber': (1.0, 0.65, 0.0), 'green': (0.1, 1.0, 0.3)}[lit]
        yy = y + 0.34 - 0.34 * ('red', 'amber', 'green').index(lit)
        builder.light('PointLight', 'signal.' + lit, location=(x, yy, z - 0.4), color=colour, intensity=3.0, radius=9.0,
                      attenuation=(0.0, 0.0, 1.0))


def traffic_light(arms: int = 2, lit: str = 'red', height: float = 5.6, reach: float = 4.5) -> kit.Asset:
    """A signal pole with a head at eye level toward -z and, for ``arms`` of 1 or more, mast arms ``reach`` metres long toward -x carrying heads over the road; ``lit`` is the lamp that glows (``'red'``, ``'amber'``, ``'green'`` or ``''``).

    Each lit lamp has a short-range ``PointLight`` named ``'signal.<colour>'``.
    """
    if lit not in ('red', 'amber', 'green', ''):
        raise ValueError('the lit lamp is red, amber or green, not %r' % (lit,))

    def make() -> kit.Builder:
        builder = kit.Builder('traffic_light')
        builder.add('enamel:#2c3034:0.5', kit.box((0.34, 0.03, 0.34), 0.006, 0.5), matrix=kit.trs((0, 0.015, 0)))
        builder.add('enamel:#2c3034:0.5', kit.revolve([(0.0, 0.03), (0.15, 0.03), (0.11, 0.5), (0.095, height), (0.0, height + 0.02)], 14, 0.5, sharp=[1]))
        builder.add('enamel:#2c3034:0.5', kit.cylinder(0.13, 0.4, 14, 0.12, 0.5, True, y0=0.03, bevel=0.01))
        _signal_head(builder, (0.0, 2.6, -0.3), lit)
        builder.add('plastic:#101112', kit.box((0.3, 0.03, 0.03), 0.0), matrix=kit.trs((0, 2.6, -0.14)))
        # pedestrian push-button box
        builder.add('enamel:#e0b020:0.3', kit.box((0.12, 0.22, 0.08), 0.015), matrix=kit.trs((0.0, 1.1, -0.15)))
        builder.add('steel.brushed', kit.cylinder(0.025, 0.02, 12), matrix=kit.trs((0.0, 1.12, -0.19), (1, 0, 0, -math.pi / 2)))
        for index in range(max(0, arms)):
            y = height - 0.3 - index * 0.55
            arm = kit.bezier([(0, y, 0), (-reach * 0.4, y + 0.2, 0), (-reach * 0.8, y + 0.28, 0), (-reach, y + 0.2, 0)], 14)
            builder.add('enamel:#2c3034:0.5', kit.tube(arm, np.linspace(0.075, 0.04, len(arm)), 10, 0.5))
            for fraction in ((0.55, 1.0) if index == 0 else (0.8,)):
                x = -reach * fraction
                builder.add('enamel:#2c3034:0.5', kit.bar((x, y + 0.2, 0.0), (x, y - 0.04, 0.0), 0.02, 6))
                _signal_head(builder, (x, y - 0.52, -0.02), lit)
        return builder

    return kit.cached(('traffic_light', int(arms), lit, round(height, 2), round(reach, 2)), make).instance()


# --- utility poles -------------------------------------------------------------------------------------------

def _insulator(builder: kit.Builder, at: Sequence[float]) -> None:
    x, y, z = at
    profile = [(0.0, 0.0), (0.03, 0.0), (0.03, 0.03), (0.065, 0.04), (0.065, 0.055), (0.035, 0.065), (0.035, 0.08), (0.07, 0.09), (0.07, 0.105),
               (0.04, 0.115), (0.04, 0.14), (0.02, 0.15), (0.0, 0.15)]
    builder.add('ceramic', kit.revolve(profile, 12, 0.3, sharp=[1]), matrix=kit.trs((x, y, z)))
    builder.add('steel.galvanized', kit.cylinder(0.008, 0.1, 6), matrix=kit.trs((x, y - 0.08, z)))


def pole_with_wires(height: float = 10.0, span: float = 22.0, sag: float = 0.55) -> kit.Asset:
    """A wooden utility pole with a crossarm of three insulators, a transformer can, a telephone cable bracket and the wires that run from it ``span`` metres along +x to the next pole of the same kind.

    The wires are tubes hanging ``sag`` metres below the chord at midspan; with ``span`` of 0 the pole has none.
    The crossarm is along x at the top; the pole's foot is the origin.
    """
    def make() -> kit.Builder:
        builder = kit.Builder('pole_with_wires')
        builder.add('wood.pallet', kit.revolve([(0.0, 0.0), (0.19, 0.0), (0.18, 1.0), (0.12, height), (0.0, height)], 12, 0.6, sharp=[1]))
        builder.add('steel.galvanized.dirty', kit.cylinder(0.185, 0.12, 12, repeat=0.5, y0=1.3))
        arm_y = height - 0.55
        builder.add('wood.pallet', kit.box((2.4, 0.11, 0.12), 0.01, 0.6), matrix=kit.trs((0, arm_y, 0.0)))
        for sx in (-1, 1):
            builder.add('steel.galvanized', kit.beam((sx * 0.1, arm_y - 0.55, 0.0), (sx * 0.85, arm_y - 0.04, 0.0), 0.035, 0.012, 0.0))
            builder.add('steel.galvanized', kit.box((0.04, 0.06, 0.2), 0.004), matrix=kit.trs((sx * 0.85, arm_y, 0.0)))
        spots = [(-1.0, arm_y + 0.06), (0.0, arm_y + 0.06 + 0.0), (1.0, arm_y + 0.06)]
        spots[1] = (0.0, height + 0.02)
        for x, y in spots:
            _insulator(builder, (x, y, 0.0))
        # the transformer can, strapped to the pole below the crossarm on the road side
        can_y = arm_y - 1.35
        builder.add('enamel:#707a78:0.7', kit.cylinder(0.27, 0.85, 14, 0.27, 0.6, True, y0=can_y - 0.42, bevel=0.02), matrix=kit.trs((0.0, 0.0, -0.4)))
        builder.add('enamel:#707a78:0.7', kit.sphere((0.27, 0.1, 0.27), 14), matrix=kit.trs((0.0, can_y + 0.43, -0.4)))
        builder.add('ceramic', kit.cylinder(0.04, 0.12, 8, 0.05, 0.3, True, y0=can_y + 0.45), matrix=kit.trs((0.12, 0.0, -0.4)))
        builder.add('steel.galvanized', kit.beam((0.0, can_y + 0.2, -0.13), (0.0, can_y + 0.2, -0.25), 0.4, 0.04))
        # telephone bracket, a service drop clamp and climbing steps
        builder.add('steel.galvanized', kit.beam((-0.5, arm_y - 2.3, 0.0), (0.5, arm_y - 2.3, 0.0), 0.05, 0.05))
        for k in range(6):
            side = 1 if k % 2 else -1
            builder.add('steel.galvanized', kit.bar((side * 0.1, 2.6 + k * 0.45, 0.1), (side * 0.2, 2.6 + k * 0.45, 0.28), 0.012, 5))
        if span > 0.0:
            reach = span
            for x, y in spots:
                path = kit.catenary((x, y + 0.14, 0.0), (x + reach, y + 0.14, 0.0), sag)
                builder.add('wire', kit.tube(path, 0.013, 5, 1.0))
            low = [(-0.5, arm_y - 2.3 + 0.03), (0.5, arm_y - 2.3 + 0.03)]
            for x, y in low:
                builder.add('wire', kit.tube(kit.catenary((x, y, 0.0), (x + reach, y, 0.0), sag * 0.6), 0.011, 5, 1.0))
        return builder
    return kit.cached(('pole_with_wires', round(height, 2), round(span, 2), round(sag, 2)), make).instance()


def cable_span(a: Sequence[float], b: Sequence[float], sag: float = 0.6, radius: float = 0.012, strands: int = 1) -> kit.Asset:
    """A wire hung from the point ``a`` to the point ``b`` that droops ``sag`` metres below the chord at its middle, as a thin tube; ``strands`` above 1 runs that many wires side by side.

    The asset's origin is the point under ``a`` on the ground, so ``a`` and ``b`` are in the asset's own space.
    """
    key = ('cable_span', tuple(round(float(v), 3) for v in a), tuple(round(float(v), 3) for v in b), round(sag, 3), round(radius, 4), strands)

    def make() -> kit.Builder:
        builder = kit.Builder('cable_span')
        for strand in range(strands):
            offset = np.array([0.0, 0.0, (strand - (strands - 1) / 2.0) * radius * 3.2])
            path = kit.catenary(np.asarray(a, 'd') + offset, np.asarray(b, 'd') + offset, sag, 28)
            builder.add('wire', kit.tube(path, radius, 5, 1.0))
        return builder
    return kit.cached(key, make).instance()
