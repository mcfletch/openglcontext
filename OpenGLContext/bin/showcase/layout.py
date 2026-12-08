"""Where things stand in the showcase, in metres: a plan of the station, the road and the far side.  No GL.

x runs along the road (+x to the right of the hero view), z runs from the buildings toward the road (+z toward the camera of the
hero view), y is up.  The ground of the forecourt falls 0.4 per cent toward the road and holds a few shallow dishes where water
stands; :func:`ground_height` answers its height so that everything standing on it can be set on it.
"""
from __future__ import annotations

import math

__all__ = ['APRON', 'CANOPY', 'DISHES', 'KERB_NEAR', 'KERB_FAR', 'CROWN', 'DRIVEWAYS', 'ROAD_FLOOR', 'ROAD_X', 'SLOPE', 'driveway_at', 'ground_height',
           'road_height']

#: The forecourt's concrete: x from, x to, z from, z to.
APRON = (-44.0, 44.0, -28.0, 11.5)
#: The z of the near and far kerb faces; the carriageway is between them.
KERB_NEAR, KERB_FAR = 11.5, 20.5
#: The road's x extent.
ROAD_X = (-96.0, 96.0)
#: The road surface at its edge, and the rise of its crown at the middle, relative to the forecourt at the kerb.
ROAD_FLOOR, CROWN = -0.15, 0.06
#: The forecourt's fall toward the road, metres a metre.
SLOPE = 0.004
#: Shallow dishes in the forecourt: x, z, radius, depth in metres.
DISHES = ((-6.5, 5.5, 2.6, 0.016), (9.0, 6.5, 3.0, 0.018), (-24.0, 6.0, 2.2, 0.014), (17.0, -2.0, 2.0, 0.012), (-2.0, -14.0, 3.0, 0.012))
#: The canopy: x from, x to, z from, z to, and the height of its underside at the low and the high end.
CANOPY = (-15.0, 15.0, -9.5, 1.5, 4.9, 5.9)
#: x ranges where the kerb is dropped for a driveway.
DRIVEWAYS = ((-36.0, -27.0), (27.0, 36.0))


#: Oil on the forecourt (x, z, radius): under the pumps and the parked cars.
OIL = tuple((x, z + dz, 0.45) for x, z in ((-9.8, -4.2), (-6.2, -4.2), (6.2, -4.2), (9.8, -4.2)) for dz in (-1.0, 1.0)) + tuple(
    (x + dx, z, 0.5) for x, z in ((-10.5, -1.4), (6.5, -7.0), (17.0, -8.6)) for dx in (-1.3, 1.3))
#: Tyre marks as arcs (centre x, centre z, radius, start degrees, span degrees), swept toward the pumps.
ARCS = ((-18.0, 7.5, 9.0, 300.0, 60.0), (16.0, 8.0, 8.0, 195.0, 70.0), (-2.0, 9.0, 11.0, 235.0, 50.0), (0.0, 6.0, 6.0, 200.0, 45.0))
#: Painted bays (x of the left line, z of the back line, length, bay width, count): in front of the shop and the tyre shop.
BAYS = ((-23.0, -11.4, 4.6, 2.8, 4), (8.0, -11.4, 4.6, 2.8, 5))
#: Where a drain's water has run down the forecourt (x, z from, length).
STREAKS = tuple((x, 4.5, 6.0) for x in (-14.0, -6.0, 2.0, 10.0))

#: Where people walk and ride, as lines on the ground ``(x, z)``: the far pavement, the western edge of the forecourt, the walk in front of the
#: shop, the kerb at the east and, for cyclists, the two lanes of the road.  Each keeps 0.7 m or more from every prop, lamp and tree of the scene (``test_showcase_cast``).
WALKS = {
    'far pavement': ((-66.0, 22.7), (22.0, 22.7)),
    'west forecourt': ((-62.0, 5.5), (-31.0, 5.5)),
    'shop front': ((-42.0, -9.8), (-19.0, -9.8)),
    'east kerb': ((40.0, 10.0), (57.0, 10.0)),
    'road far lane': ((-92.0, 16.3), (92.0, 16.3)),
    'road near lane': ((-92.0, 15.3), (92.0, 15.3)),
}

__all__ += ['ARCS', 'BAYS', 'OIL', 'STREAKS', 'WALKS']


def ground_height(x: float, z: float) -> float:
    """The height of the forecourt at ``(x, z)``: its fall toward the road less the dishes."""
    y = SLOPE * (KERB_NEAR - z)
    for cx, cz, radius, depth in DISHES:
        r2 = ((x - cx) ** 2 + (z - cz) ** 2) / (radius * radius)
        y -= depth * math.exp(-r2)
    return y


def road_height(z: float) -> float:
    """The carriageway's height across it: the gutter at each kerb, the crown at the middle."""
    middle = (KERB_NEAR + KERB_FAR) / 2.0
    half = (KERB_FAR - KERB_NEAR) / 2.0
    share = 1.0 - min(abs(z - middle) / half, 1.0)
    return float(ROAD_FLOOR + CROWN * share ** 1.5)


def driveway_at(x: float) -> bool:
    """Whether the kerb is dropped at ``x``."""
    return any(a <= x <= b for a, b in DRIVEWAYS)

