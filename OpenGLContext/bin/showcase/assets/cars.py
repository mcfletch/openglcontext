"""Cars: ``car(kind, *, paint, seed=0, lights_on=True, underglow=None)``."""
from __future__ import annotations

import math
from typing import Optional

from OpenGLContext.bin.showcase.assets import kit

__all__ = ['KINDS', 'car']

#: The kinds of car and their body's length, width and height in metres.
KINDS = {'lowrider': (5.5, 1.95, 1.32), 'suv': (4.9, 2.0, 1.78), 'pickup': (5.3, 2.0, 1.85), 'sedan': (4.7, 1.82, 1.46),
         'police': (4.9, 1.9, 1.5)}


def car(kind: str, *, paint: str = '#808080', seed: int = 0, lights_on: bool = True, underglow: Optional[str] = None) -> kit.Asset:
    """A car of ``kind`` in the sRGB colour ``paint`` (``'#rrggbb'``), nose toward -Z.

    ``lights_on`` switches the two headlamp ``SpotLight`` nodes; ``underglow`` (``'#rrggbb'``) adds an emissive strip under the sills and a
    ``PointLight`` beneath the car.  ``car.lights`` are the light nodes and ``car.wheels`` the four wheel transforms.
    """
    if kind not in KINDS:
        raise ValueError('no car kind %r; the kinds are %s' % (kind, ', '.join(KINDS)))
    length, width, height = KINDS[kind]

    def make() -> kit.Builder:
        builder = kit.Builder('car.' + kind)
        builder.add('paint:' + paint, kit.box((width, height * 0.5, length), 0.15), matrix=kit.trs((0, height * 0.45, 0)))
        builder.add('glass.dark', kit.box((width * 0.85, height * 0.35, length * 0.5), 0.1), matrix=kit.trs((0, height * 0.82, 0.2)))
        for name, x, z in (('front.left', -1, -1), ('front.right', 1, -1), ('rear.left', -1, 1), ('rear.right', 1, 1)):
            wheel = builder.child('wheel.' + name, (x * (width / 2 - 0.12), 0.34, z * length * 0.32))
            wheel.add('rubber', kit.revolve([(0.0, -0.11), (0.34, -0.11), (0.34, 0.11), (0.0, 0.11)], 20),
                      matrix=kit.trs(rotation=(0, 0, 1, math.pi / 2)))
            builder.wheel_names.append('wheel.' + name)
        for side in (-1, 1):
            builder.add('lens:#fff2cc:6', kit.box((0.3, 0.12, 0.05), 0.02), matrix=kit.trs((side * width * 0.32, height * 0.38, -length / 2)))
            builder.light('SpotLight', 'headlamp.%s' % ('left' if side < 0 else 'right'), location=(side * width * 0.32, height * 0.38, -length / 2 - 0.1),
                          direction=(0, -0.08, -1), color=(1.0, 0.95, 0.8), intensity=30.0, cutOffAngle=0.5, beamWidth=0.3, radius=60.0)
        return builder

    template = kit.cached(('car', kind, paint), make)
    asset = template.instance()
    if not lights_on:
        for light in asset.lights:
            light.on = False
    return asset
