"""Street furniture and clutter: pumps, lamps, poles and wires, shelters, machines, bicycles and the rest."""
from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

from OpenGLContext.bin.showcase.assets import kit
from OpenGLContext.bin.showcase.assets._blocky import blocky
from OpenGLContext.bin.showcase.assets.pumps import gas_pump, newspaper_box, vending_machine
from OpenGLContext.bin.showcase.assets.lamps import cable_span, pole_with_wires, security_floodlight, street_lamp, traffic_light

__all__ = [
    'air_conditioner_unit', 'bench', 'bicycle', 'bollard', 'bus_shelter', 'cable_span', 'dumpster', 'fire_hydrant', 'gas_pump',
    'motorbike', 'newspaper_box', 'pallet_stack', 'pole_with_wires', 'road_sign', 'security_floodlight', 'shop_window',
    'street_lamp', 'traffic_cone', 'traffic_light', 'trash_can', 'tyre_stack', 'vending_machine',
]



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




def fire_hydrant() -> kit.Asset:
    """A fire hydrant."""
    return blocky('fire_hydrant', (0.35, 0.8, 0.35), 'enamel:#c02010')


def air_conditioner_unit() -> kit.Asset:
    """A rooftop air-conditioning unit."""
    return blocky('air_conditioner_unit', (1.6, 1.1, 1.2), 'steel.galvanized')



def road_sign(kind: str = 'stop') -> kit.Asset:
    """A road sign of ``kind`` on a post."""
    return blocky(('road_sign', kind), (0.75, 2.5, 0.1), 'enamel:#c01818')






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
