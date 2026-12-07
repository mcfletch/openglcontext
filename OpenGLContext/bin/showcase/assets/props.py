"""Street furniture and clutter: pumps, lamps, poles and wires, shelters, machines, bicycles and the rest."""
from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

from OpenGLContext.bin.showcase.assets import kit
from OpenGLContext.bin.showcase.assets._blocky import blocky

__all__ = [
    'air_conditioner_unit', 'bench', 'bicycle', 'bollard', 'bus_shelter', 'cable_span', 'dumpster', 'fire_hydrant', 'gas_pump',
    'motorbike', 'newspaper_box', 'pallet_stack', 'pole_with_wires', 'road_sign', 'security_floodlight', 'shop_window',
    'street_lamp', 'traffic_cone', 'traffic_light', 'trash_can', 'tyre_stack', 'vending_machine',
]


def gas_pump(seed: int = 0) -> kit.Asset:
    """A fuel pump."""
    return blocky(('gas_pump', seed), (0.9, 1.9, 0.5), 'paint:#c8d0d8')


def trash_can() -> kit.Asset:
    """A street litter bin."""
    return blocky('trash_can', (0.5, 0.9, 0.5), 'steel.galvanized')


def traffic_cone() -> kit.Asset:
    """An orange traffic cone."""
    return blocky('traffic_cone', (0.36, 0.7, 0.36), 'plastic:#ff6a10')


def tyre_stack(n: int = 4) -> kit.Asset:
    """``n`` tyres stacked."""
    return blocky(('tyre_stack', int(n)), (0.65, 0.2 * n, 0.65), 'rubber')


def bollard() -> kit.Asset:
    """A steel bollard."""
    return blocky('bollard', (0.2, 0.9, 0.2), 'enamel:#d8c020')


def bench() -> kit.Asset:
    """A bench."""
    return blocky('bench', (1.8, 0.8, 0.55), 'wood.bench')


def bus_shelter() -> kit.Asset:
    """A bus shelter."""
    return blocky('bus_shelter', (3.2, 2.6, 1.4), 'glass.clear')


def vending_machine() -> kit.Asset:
    """A lit vending machine."""
    return blocky('vending_machine', (0.9, 1.9, 0.8), 'neon:#3060ff')


def newspaper_box() -> kit.Asset:
    """A newspaper box."""
    return blocky('newspaper_box', (0.5, 1.0, 0.45), 'enamel:#2050a0')


def fire_hydrant() -> kit.Asset:
    """A fire hydrant."""
    return blocky('fire_hydrant', (0.35, 0.8, 0.35), 'enamel:#c02010')


def air_conditioner_unit() -> kit.Asset:
    """A rooftop air-conditioning unit."""
    return blocky('air_conditioner_unit', (1.6, 1.1, 1.2), 'steel.galvanized')


def traffic_light(arms: int = 2) -> kit.Asset:
    """A traffic-light pole with ``arms`` signal heads."""
    return blocky(('traffic_light', int(arms)), (0.3, 5.0, 0.3), 'enamel:#303030')


def road_sign(kind: str = 'stop') -> kit.Asset:
    """A road sign of ``kind`` on a post."""
    return blocky(('road_sign', kind), (0.75, 2.5, 0.1), 'enamel:#c01818')


def cable_span(a: Sequence[float], b: Sequence[float], sag: float = 0.6) -> kit.Asset:
    """A wire hung between the points ``a`` and ``b`` with ``sag`` metres of droop at its middle."""
    start, end = np.asarray(a, 'd'), np.asarray(b, 'd')
    t = np.linspace(0.0, 1.0, 24)[:, None]
    path = start + (end - start) * t - np.array([0.0, 1.0, 0.0]) * 4.0 * sag * t * (1.0 - t)
    builder = kit.Builder('cable_span')
    builder.add('wire', kit.tube(path, 0.012, 5, 1.0))
    return builder.template().instance()


def pole_with_wires() -> kit.Asset:
    """A utility pole with crossarms and wires."""
    return blocky('pole_with_wires', (0.3, 9.0, 0.3), 'wood.bench')


def street_lamp(style: str = 'cobra', height: float = 8.5, lit: bool = True) -> kit.Asset:
    """A street lamp on a tapered pole, with a spot light under its luminaire when ``lit``."""
    def make() -> kit.Builder:
        builder = kit.Builder('street_lamp')
        builder.add('steel.galvanized', kit.revolve([(0.0, 0.0), (0.12, 0.0), (0.07, height), (0.0, height)], 10, 0.5))
        builder.add('lamp.housing', kit.box((0.7, 0.18, 0.3), 0.06), matrix=kit.trs((0.0, height + 0.1, -0.9)))
        builder.add('emit:#ffb060:5', kit.box((0.5, 0.02, 0.2), 0.0), matrix=kit.trs((0.0, height + 0.0, -0.9)))
        builder.light('SpotLight', 'luminaire', location=(0.0, height - 0.1, -0.9), direction=(0, -1, 0), color=(1.0, 0.7, 0.4),
                      intensity=120.0, cutOffAngle=1.0, beamWidth=0.6, radius=40.0)
        return builder
    asset = kit.cached(('street_lamp', style, round(height, 2)), make).instance()
    if not lit:
        for light in asset.lights:
            light.on = False
    return asset


def security_floodlight() -> kit.Asset:
    """A wall-mounted floodlight."""
    return blocky('security_floodlight', (0.4, 3.3, 0.3), 'lamp.housing')


def shop_window(width: float = 4.0, height: float = 2.6, lit: bool = True) -> kit.Asset:
    """A shop front: a window onto a lit interior."""
    return blocky(('shop_window', round(width, 2), round(height, 2), bool(lit)), (width, height, 0.2), 'glass.shop')


def bicycle() -> kit.Asset:
    """A bicycle."""
    return blocky('bicycle', (0.5, 1.0, 1.7), 'enamel:#2a6a8a')


def motorbike() -> kit.Asset:
    """A small motorbike."""
    return blocky('motorbike', (0.6, 1.1, 2.0), 'paint:#303030')


def dumpster() -> kit.Asset:
    """A skip dumpster."""
    return blocky('dumpster', (1.9, 1.5, 1.2), 'enamel:#2a5a3a')


def pallet_stack() -> kit.Asset:
    """A stack of pallets."""
    return blocky('pallet_stack', (1.2, 1.1, 0.8), 'wood.pallet')
