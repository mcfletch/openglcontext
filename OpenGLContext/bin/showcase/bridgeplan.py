"""Where things stand in the bridge scene, in metres: the street, the canal, the highway's piers and the sun.  No GL.

x runs along the street, z across it from the buildings (-z) toward the canal (+z), y is up and 0 is the street's surface.  The
highway runs along z over everything, on a row of piers at each of :attr:`Viaduct.bents`.  :func:`ground_height` answers the
height of the ground at a z, the same at every x: kerb, street, promenade, grass bank, canal bed and quay wall.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

__all__ = ['BENCH_SEAT_TOP', 'Bench', 'SIT_HIP', 'SIT_PELVIS_SHARE', 'PATH_NAMES', 'BANK_TOP', 'BED', 'NORTH_FRONT', 'PROMENADE', 'QUAY', 'QUAY_EDGE', 'SOUTH_FRONT', 'STREET', 'VIADUCT', 'WATER_LEVEL', 'Viaduct', 'bed_height',
           'benches', 'ground_height', 'seated_origin', 'sun_toward']

#: The camera paths of the scene, in the order of the keys that play them.
PATH_NAMES = ('underpass', 'quay', 'rise', 'canal', 'lawn')
#: The z of the street's two kerb faces.
STREET = (-24.0, -13.0)
#: The promenade between the street and the grass: z from, z to.
PROMENADE = (-13.0, -6.4)
#: The z where the grass bank begins and where it meets the water.
BANK_TOP = (-6.4, 1.2)
#: The surface of the canal.
WATER_LEVEL = -2.8
#: The canal bed's height, and the z range of the water.
BED = -7.0
#: The quay wall's z, and the paved quay from the wall to ``SOUTH_FRONT``.
QUAY_EDGE = 15.0
QUAY = (15.0, 22.0)
#: The z of the building fronts north and south of the street and canal.
NORTH_FRONT, SOUTH_FRONT = -30.0, 26.0

#: Height of the pavement above the street.
KERB = 0.15

#: (z, y) of the ground's surface where it changes slope; a kerb or a wall is two knots a hand apart.
_SECTION = np.array([
    (-80.0, KERB), (-24.0, KERB), (-23.92, 0.0), (-13.08, 0.0), (-13.0, KERB), (-6.4, KERB),
    (-6.0, 0.0), (-3.5, -0.5), (-1.0, -1.7), (1.2, WATER_LEVEL), (3.0, BED), (14.9, BED), (15.0, KERB), (90.0, KERB)])


def ground_height(z: float) -> float:
    """The height of the ground at ``z``, the same along the whole street."""
    return float(np.interp(z, _SECTION[:, 0], _SECTION[:, 1]))


def bed_height() -> float:
    """The canal bed's height."""
    return BED


def sun_toward(azimuth: float, elevation: float) -> np.ndarray:
    """The unit vector from the ground toward the sun at ``azimuth`` degrees from -z toward +x and ``elevation`` degrees above the horizon, as the sky's panorama places it."""
    az, el = math.radians(azimuth), math.radians(elevation)
    return np.array([math.sin(az) * math.cos(el), math.sin(el), -math.cos(az) * math.cos(el)])


@dataclass(frozen=True)
class Viaduct:
    """A highway on piers: two carriageways with a slot between them, their underside ``soffit`` and surface ``top`` above the street,
    across the z range ``length``, carried by piers at the z of each of ``bents``."""

    carriageways: tuple[tuple[float, float], tuple[float, float]]
    soffit: float
    top: float
    length: tuple[float, float]
    bents: tuple[float, ...]
    wing: float = 2.4
    tip: float = 0.7
    column_radius: float = 0.85

    @property
    def slot(self) -> float:
        """The width of the gap between the carriageways."""
        return self.carriageways[1][0] - self.carriageways[0][1]

    @property
    def width(self) -> float:
        """The width of the whole highway, slot included."""
        return self.carriageways[1][1] - self.carriageways[0][0]


VIADUCT = Viaduct(carriageways=((-11.5, -1.0), (1.0, 11.5)), soffit=5.6, top=7.6, length=(-64.0, 74.0), bents=(-35.0, -9.5, 18.5, 44.0))


#: The height of a park bench's seat (``assets.furniture.bench``): the top of its slats.
BENCH_SEAT_TOP = 0.4575
#: Where a bench's seat is in the bench's own frame, along z (the slats run from -0.24 to 0.14, and a person faces -z).
BENCH_SEAT_Z = -0.05
#: The hip joint of a seated figure in the figure's own frame (the sit clip of ``assets.people``; a figure's own is ``model.humanoid.position('hips')`` with z turned
#: about, since the figure is turned half a turn in its holder), and the share of its height that the pelvis reaches under the joint.
SIT_HIP = (0.0, 0.488, -0.025)
SIT_PELVIS_SHARE = 0.18


@dataclass(frozen=True)
class Bench:
    """A park bench standing at ``x``, ``z`` on the ground at ``y`` and turned ``yaw`` radians about the vertical, with its seat toward the way it faces."""

    x: float
    y: float
    z: float
    yaw: float


def benches() -> list[Bench]:
    """The park benches of the scene: five on the promenade facing the canal and five on the quay facing it, the quay's nine metres along from the promenade's."""
    promenade = [Bench(x, KERB, PROMENADE[1] - 0.6, 0.0) for x in (-30.0, -8.0, 14.0, 36.0, 60.0)]
    quay = [Bench(x + 9.0, KERB, QUAY[0] + 1.0, math.pi) for x in (-30.0, -8.0, 14.0, 36.0, 60.0)]
    return promenade + quay


def seated_origin(bench: Bench, hips: tuple[float, float, float] = SIT_HIP) -> tuple[float, float, float]:
    """Where the origin of a seated figure whose hip joint is at ``hips`` (in its own frame, as placed) goes (x, y, z) for its hips to rest on ``bench``'s seat:
    the hip joint over the seat's middle and the pelvis, a share :data:`SIT_PELVIS_SHARE` of the joint's height under it, on the slats."""
    lz = BENCH_SEAT_Z - hips[2]
    rise = BENCH_SEAT_TOP - hips[1] * (1.0 - SIT_PELVIS_SHARE)
    return (bench.x + lz * math.sin(bench.yaw), bench.y + rise, bench.z + lz * math.cos(bench.yaw))
