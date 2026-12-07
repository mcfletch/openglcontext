"""Two-wheelers: a bicycle and a small motorbike, each with wheels that turn about x as children named ``wheel.front`` and ``wheel.rear``."""
from __future__ import annotations

import math

import numpy as np

from OpenGLContext.bin.showcase.assets import kit, wheels

__all__ = ['bicycle', 'motorbike']


def _tubes(builder: kit.Builder, material: str, radius: float, *paths: list[tuple[float, float, float]], sides: int = 8) -> None:
    for path in paths:
        builder.add(material, kit.tube(np.asarray(path), radius, sides, 0.3))


def bicycle(colour: str = '#2a6a8a') -> kit.Asset:
    """A city bicycle 1.7 m long: a diamond frame of enamelled tubes, a fork, handlebars with grips and a brake lever, a saddle, cranks and pedals with a chain ring and a chain, mudguards, a lamp and a rear reflector, on two spoked wheels.

    ``named['wheel.front']`` and ``named['wheel.rear']`` are the wheel transforms, in ``wheels``; the front lamp is a small ``SpotLight`` ``'lamp'``.
    """
    def make() -> kit.Builder:
        builder = kit.Builder('bicycle')
        frame = 'enamel:%s:0.5' % colour
        bb = (0.0, 0.3, 0.15)
        seat = (0.0, 0.88, 0.25)
        top_h = (0.0, 0.86, -0.38)
        head_b = (0.0, 0.72, -0.43)
        _tubes(builder, frame, 0.018, [bb, seat], [seat, top_h], [bb, head_b], [head_b, top_h], sides=10)
        for sx in (-1, 1):
            _tubes(builder, frame, 0.01, [(sx * 0.055, 0.34, 0.53), (sx * 0.04, 0.84, 0.25)], [(sx * 0.055, 0.34, 0.53), (sx * 0.03, 0.3, 0.17)])
            builder.add('steel.brushed', kit.tube(np.array([(sx * 0.045, 0.34, -0.53), (sx * 0.045, 0.5, -0.5), (sx * 0.02, 0.76, -0.44)]), 0.011, 7, 0.3))
        # steering: head tube, stem, bars with grips and brake levers
        builder.add(frame, kit.bar(head_b, (0.0, 0.92, -0.395), 0.022, 8, 0.3))
        builder.add('steel.brushed', kit.bar((0.0, 0.9, -0.4), (0.0, 1.05, -0.37), 0.012, 6, 0.3))
        bars = kit.bezier([(-0.29, 1.0, -0.33), (-0.32, 1.09, -0.37), (-0.14, 1.07, -0.38), (0.0, 1.06, -0.38), (0.14, 1.07, -0.38), (0.32, 1.09, -0.37), (0.29, 1.0, -0.33)], 24)
        builder.add('steel.brushed', kit.tube(bars, 0.0105, 7, 0.3))
        for sx in (-1, 1):
            builder.add('rubber', kit.bar((sx * 0.29, 1.0, -0.33), (sx * 0.295, 1.01, -0.4), 0.017, 8, 0.2))
            builder.add('steel.brushed', kit.bar((sx * 0.29, 1.03, -0.4), (sx * 0.3, 1.0, -0.45), 0.004, 4, 0.2))
        # saddle on its post
        builder.add('steel.brushed', kit.bar(seat, (0.0, 1.0, 0.27), 0.013, 8, 0.3))
        builder.add('plastic:#161618', kit.box((0.17, 0.055, 0.26), 0.026, 0.3), matrix=kit.trs((0.0, 1.03, 0.29), (1, 0, 0, 0.06)))
        builder.add('plastic:#161618', kit.box((0.05, 0.04, 0.12), 0.018, 0.3), matrix=kit.trs((0.0, 1.03, 0.14), (1, 0, 0, 0.06)))
        # crank, chain ring, pedals and chain
        builder.add('steel.brushed', kit.cylinder(0.085, 0.006, 24, repeat=0.2), matrix=kit.trs((0.045, 0.3, 0.15), (0, 0, 1, math.pi / 2)))
        for sx, ang in ((-1, 0.7), (1, 0.7 + math.pi)):
            end = (sx * 0.1, 0.3 + 0.17 * math.sin(ang), 0.15 + 0.17 * math.cos(ang))
            builder.add('steel.brushed', kit.bar((sx * 0.06, 0.3, 0.15), end, 0.011, 6, 0.2))
            builder.add('plastic:#161618', kit.box((0.09, 0.02, 0.1), 0.005, 0.2), matrix=kit.trs((sx * 0.14, end[1], end[2])))
        builder.add('steel.galvanized.dirty', kit.tube(np.array([(0.05, 0.385, 0.15), (0.05, 0.38, 0.53)]), 0.004, 4, 0.2))
        builder.add('steel.galvanized.dirty', kit.tube(np.array([(0.05, 0.215, 0.15), (0.05, 0.3, 0.53)]), 0.004, 4, 0.2))
        # lamp and reflector, and a rear mudguard
        builder.add('plastic:#161618', kit.cylinder(0.035, 0.06, 12, repeat=0.2), matrix=kit.trs((0.0, 0.96, -0.42), (1, 0, 0, -math.pi / 2)))
        builder.add('lens:#fff4d0:5', kit.sphere((0.03, 0.03, 0.01), 10), matrix=kit.trs((0.0, 0.96, -0.485)))
        builder.add('lens:#ff1010:1.2', kit.box((0.04, 0.03, 0.01), 0.005, 0.2), matrix=kit.trs((0.0, 0.78, 0.7)))
        rear_guard = [(0.0, 0.34 + 0.38 * math.sin(a), 0.53 + 0.38 * math.cos(a)) for a in np.linspace(-0.2, 2.5, 14)]
        builder.add('steel.brushed', kit.tube(np.array(rear_guard), 0.006, 4, 0.3))
        # kickstand
        builder.add('steel.brushed', kit.bar((0.04, 0.3, 0.4), (0.12, 0.0, 0.34), 0.008, 5, 0.2))
        for name, z in (('wheel.front', -0.53), ('wheel.rear', 0.53)):
            part = builder.child(name, (0.0, 0.34, z))
            hoop, rim, spokes = wheels.bicycle_wheel(0.34, 32, 0.024)
            part.add('rubber', hoop)
            part.add('steel.brushed', rim)
            part.add('steel.brushed', spokes)
            builder.wheel_names.append(name)
        builder.light('SpotLight', 'lamp', location=(0.0, 0.96, -0.5), direction=(0.0, -0.1, -1.0), color=(1.0, 0.96, 0.85), intensity=1.2, cutOffAngle=0.5,
                      beamWidth=0.25, radius=18.0, attenuation=(0.0, 0.0, 1.0))
        return builder
    return kit.cached(('bicycle', colour), make).instance()


def motorbike(colour: str = '#a82020') -> kit.Asset:
    """A small motorbike 1.9 m long: a tubular frame, tank, seat, engine with cooling fins, chrome forks and exhaust, round headlamp with a ``SpotLight`` ``'headlamp'``, tail lamp, mirrors, fenders, on two wheels with disc brakes.

    ``named['wheel.front']`` and ``named['wheel.rear']`` are the wheel transforms.
    """
    def make() -> kit.Builder:
        builder = kit.Builder('motorbike')
        paint = 'paint:' + colour
        r = 0.28
        wheelbase = 1.2
        # frame, engine and seat
        builder.add('enamel:#1e2124:0.6', kit.tube(np.array([(0.0, 0.62, -0.38), (0.0, 0.62, 0.1), (0.0, 0.5, 0.45)]), 0.022, 8, 0.3))
        builder.add('enamel:#1e2124:0.6', kit.tube(np.array([(0.0, 0.62, -0.38), (0.0, 0.3, -0.1), (0.0, 0.3, 0.35), (0.0, 0.5, 0.45)]), 0.022, 8, 0.3))
        builder.add('steel.galvanized.dirty', kit.box((0.2, 0.28, 0.34), 0.03, 0.3), matrix=kit.trs((0.0, 0.38, 0.05)))
        for k in range(5):
            builder.add('steel.galvanized.dirty', kit.box((0.26, 0.012, 0.3), 0.004, 0.3), matrix=kit.trs((0.0, 0.5 + k * 0.03, 0.05)))
        builder.add('steel.brushed', kit.cylinder(0.065, 0.2, 14, repeat=0.2), matrix=kit.trs((0.0, 0.36, 0.28), (0, 0, 1, math.pi / 2)) @ kit.trs((0.0, -0.1, 0.0)))
        builder.add(paint, kit.sphere((0.14, 0.12, 0.26), 16), matrix=kit.trs((0.0, 0.76, -0.2)))
        builder.add('interior.leather', kit.box((0.3, 0.09, 0.62), 0.04, 0.3), matrix=kit.trs((0.0, 0.79, 0.34), (1, 0, 0, 0.05)))
        builder.add(paint, kit.box((0.22, 0.05, 0.3), 0.02, 0.3), matrix=kit.trs((0.0, 0.72, 0.72), (1, 0, 0, -0.2)))
        builder.add('lens:#ff1010:2', kit.box((0.12, 0.05, 0.03), 0.01, 0.2), matrix=kit.trs((0.0, 0.72, 0.87)))
        # forks, bars, headlamp
        for sx in (-1, 1):
            builder.add('chrome', kit.tube(np.array([(sx * 0.09, r, -wheelbase / 2), (sx * 0.09, 0.62, -0.42), (sx * 0.085, 0.95, -0.39)]), 0.016, 8, 0.3))
        builder.add('enamel:#1e2124:0.6', kit.box((0.26, 0.05, 0.06), 0.015, 0.3), matrix=kit.trs((0.0, 0.93, -0.4)))
        builder.add('steel.brushed', kit.tube(kit.bezier([(-0.38, 1.04, -0.32), (-0.32, 1.06, -0.4), (0.0, 1.03, -0.4), (0.32, 1.06, -0.4), (0.38, 1.04, -0.32)], 16), 0.012, 7, 0.3))
        for sx in (-1, 1):
            builder.add('rubber', kit.bar((sx * 0.38, 1.04, -0.31), (sx * 0.4, 1.04, -0.2), 0.018, 8, 0.2))
            builder.add('chrome', kit.bar((sx * 0.3, 1.05, -0.4), (sx * 0.32, 1.22, -0.36), 0.006, 5, 0.2))
            builder.add('chrome', kit.sphere((0.04, 0.03, 0.015), 8), matrix=kit.trs((sx * 0.32, 1.24, -0.36)))
        builder.add('chrome', kit.cylinder(0.11, 0.1, 20, 0.1, 0.3, True, y0=0.0, bevel=0.012), matrix=kit.trs((0.0, 0.95, -0.46), (1, 0, 0, -math.pi / 2)))
        builder.add('lens:#fff4d2:2.5', kit.sphere((0.085, 0.085, 0.03), 16), matrix=kit.trs((0.0, 0.95, -0.572)))
        # fenders, exhaust and rear suspension
        builder.add(paint, kit.box((0.14, 0.012, 0.42), 0.005, 0.3), matrix=kit.trs((0.0, 0.42, -0.6), (1, 0, 0, -0.35)))
        builder.add('chrome', kit.tube(np.array([(0.12, 0.28, 0.22), (0.14, 0.2, 0.4), (0.15, 0.24, 0.8)]), 0.028, 10, 0.3))
        builder.add('chrome', kit.bar((0.15, 0.24, 0.55), (0.15, 0.27, 0.95), 0.045, 12, 0.3, end_radius=0.04))
        builder.add('steel.galvanized.dirty', kit.bar((0.1, 0.55, 0.45), (0.1, 0.34, 0.45 + 0.02), 0.018, 6, 0.2))
        builder.add('chrome', kit.tube(np.array([(0.0, 0.3, 0.35), (0.0, 0.3, wheelbase / 2)]), 0.02, 6, 0.3))
        for name, z in (('wheel.front', -wheelbase / 2), ('wheel.rear', wheelbase / 2)):
            part = builder.child(name, (0.0, r, z))
            tread, walls = wheels.tyre(r, 0.12, r * 0.66, 36, grooves=2)
            part.add('rubber', tread)
            part.add('tyre.sidewall', walls)
            metal, dark = wheels.rim(r * 0.66, 0.1, 6, 32, dish=0.01)
            part.add('rim.alloy', metal)
            part.add('trim.black', dark)
            disc, _ = wheels.brake(r * 0.5, 0.08)
            part.add('steel.brushed', disc)
            builder.wheel_names.append(name)
        builder.light('SpotLight', 'headlamp', location=(0.0, 0.95, -0.6), direction=(0.0, -0.06, -1.0), color=(1.0, 0.96, 0.85), intensity=6.0,
                      cutOffAngle=0.55, beamWidth=0.28, radius=40.0, attenuation=(0.0, 0.0, 1.0))
        return builder
    return kit.cached(('motorbike', colour), make).instance()
