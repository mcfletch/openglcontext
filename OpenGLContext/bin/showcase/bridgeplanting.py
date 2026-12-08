"""Where the bridge scene's plants stand: hedges, drifts of shrubs and the tufts of the lawn.  No GL.

:func:`plant` fills a :class:`~OpenGLContext.bin.showcase.bridgeflora.Flora` for the plan of :mod:`~OpenGLContext.bin.showcase.bridgeplan`.  Tufts are only
made where a camera path comes near (:func:`eye_samples`, :func:`tuft_points`), thinning to none with distance, since farther off the lawn's map is the grass.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence

import numpy as np

from OpenGLContext.bin.showcase import bridgeplan, viaduct
from OpenGLContext.bin.showcase.bridgeflora import Flora

__all__ = ['HEDGES', 'DRIFTS', 'eye_samples', 'plant', 'shade_lift', 'shade_span', 'tuft_points']

#: Clipped hedges on the bank, as ``(x from, x to, z)``.
HEDGES: tuple[tuple[float, float, float], ...] = ((-68.0, -52.0, -5.6), (-43.0, -31.0, -5.6), (-24.0, -14.0, -5.6), (15.0, 29.0, -5.6), (41.0, 60.0, -5.6))
#: The x of each drift of shrubs on the bank, and the species the drift is chiefly of.
DRIFTS: tuple[tuple[float, str], ...] = (
    (-64.0, 'hydrangea'), (-56.0, 'laurel'), (-47.0, 'white'), (-37.0, 'olive'), (-28.0, 'hydrangea'), (-19.0, 'laurel'), (-12.5, 'white'),
    (13.0, 'olive'), (22.0, 'hydrangea'), (33.0, 'laurel'), (45.0, 'white'), (55.0, 'hydrangea'), (66.0, 'olive'))


def eye_samples(names: Iterable[str], count: int = 41) -> np.ndarray:
    """The eye of each camera path in ``names`` at ``count`` times along it, as an ``(N, 3)`` array."""
    from OpenGLContext.bin.showcase.main import path_file  # noqa: PLC0415 the path files are the command's
    from OpenGLContext.viewer.camerapath import CameraPath  # noqa: PLC0415 only the samples need it

    eyes = []
    for name in names:
        path = CameraPath.read(path_file(name))
        eyes += [path.eye_at(float(t)) for t in np.linspace(0.0, path.duration, count)]
    return np.asarray(eyes, 'f8').reshape(-1, 3)


def tuft_points(rng: np.random.Generator, eyes: np.ndarray, x_range: tuple[float, float], z_range: tuple[float, float], *, spacing: float = 0.19,
                near: float = 4.0, far: float = 11.0, avoid: Sequence[tuple[float, float, float]] = ()) -> tuple[np.ndarray, np.ndarray]:
    """Points ``spacing`` apart (jittered) over the ground between ``x_range`` and ``z_range``, kept with a chance that falls from 1 at ``near`` metres from
    the nearest of ``eyes`` to 0 at ``far``; ``avoid`` are discs ``(x, z, radius)`` kept clear.  The points are ``(x, y, z)`` with y the ground's height, and the distance of each
    to the nearest eye follows them."""
    xs = np.arange(x_range[0], x_range[1], spacing)
    zs = np.arange(z_range[0], z_range[1], spacing)
    gx, gz = np.meshgrid(xs, zs, indexing='ij')
    gx = gx.ravel() + rng.uniform(-0.5, 0.5, gx.size) * spacing
    gz = gz.ravel() + rng.uniform(-0.5, 0.5, gz.size) * spacing
    flat = np.stack([gx, gz], axis=1)
    reach = np.full(len(flat), np.inf)
    for start in range(0, len(flat), 4096):
        chunk = flat[start:start + 4096]
        d = np.sqrt(((chunk[:, None, 0] - eyes[None, :, 0]) ** 2 + (chunk[:, None, 1] - eyes[None, :, 2]) ** 2) + 1.0)
        reach[start:start + 4096] = d.min(axis=1)
    keep = rng.random(len(flat)) < np.clip((far - reach) / (far - near), 0.0, 1.0)
    for x, z, radius in avoid:
        keep &= (gx - x) ** 2 + (gz - z) ** 2 > radius ** 2
    gx, gz, reach = gx[keep], gz[keep], reach[keep]
    heights = np.interp(gz, [z for z, _ in _profile()], [y for _, y in _profile()])
    return np.stack([gx, heights, gz], axis=1), reach


def shade_span(elevation: float = 54.0, azimuth: float = 250.0, z: float = -3.0) -> tuple[float, float]:
    """The x range, in metres, that the deck's shade covers on the bank at ``z`` with the sun ``elevation`` degrees up at ``azimuth``."""
    toward = tuple(float(v) for v in bridgeplan.sun_toward(azimuth, elevation))
    xs = np.arange(-60.0, 60.0, 0.25)
    inside = [x for x in xs if viaduct.in_deck_shadow((x, bridgeplan.ground_height(z), z), toward, bridgeplan.VIADUCT)]
    return (min(inside), max(inside)) if inside else (0.0, 0.0)


def shade_lift(x: np.ndarray, span: tuple[float, float], lift: float = 2.2, feather: float = 1.5) -> np.ndarray:
    """The (n, 3) linear factors that the lawn's colour is multiplied by at the x positions ``x``: ``lift`` on the green channel and a little less on red and blue
    inside ``span``, easing to 1 over ``feather`` metres outside it. Grass that grows in a deck's shade is a lusher, deeper green than the sunlit turf,
    and the lift keeps it from reading as black when only skylight and bounce reach it."""
    x = np.asarray(x, dtype=float)
    inside = np.clip(np.minimum(x - span[0], span[1] - x) / max(feather, 1e-6) + 0.5, 0.0, 1.0)
    inside = inside * inside * (3.0 - 2.0 * inside)
    gain = np.array([0.75, 1.0, 0.75]) * lift
    return 1.0 + inside[:, None] * (gain[None, :] - 1.0)


def _profile() -> list[tuple[float, float]]:
    return [(z, bridgeplan.ground_height(z)) for z in np.linspace(-6.4, 1.2, 40)]


def plant(flora: Flora, eyes: np.ndarray, seed: int = 1, ground: Callable[[np.ndarray, np.ndarray], np.ndarray] | None = None) -> list[tuple[float, float, float]]:
    """Plant the bank, the quay and the lawn's tufts into ``flora``; the discs (x, z, radius) of the plants, which are ground that tufts avoid.

    ``ground(x, z)`` answers the lawn's linear colour at each of the points, which the blades of grass take their colour from."""
    rng = np.random.default_rng(seed)
    lawn = ground if ground is not None else (lambda x, z: np.tile(np.array([0.085, 0.16, 0.04]), (len(x), 1)))
    discs: list[tuple[float, float, float]] = []
    for k, (x0, x1, z) in enumerate(HEDGES):
        y = bridgeplan.ground_height(z)
        flora.plant_hedge((x0, y, z), (x1, y, z), height=0.8 + 0.25 * float(rng.random()), width=0.7, seed=k)
        discs += [(x, z, 0.8) for x in np.arange(x0, x1, 0.8)]
    species = ('hydrangea', 'laurel', 'white', 'olive', 'lavender')
    count = 0
    for x, chief in DRIFTS:
        for k in range(int(rng.integers(3, 6))):
            kind = chief if k < 2 or rng.random() < 0.5 else species[int(rng.integers(len(species)))]
            sx = x + float(rng.normal(0.0, 1.8))
            sz = float(rng.uniform(-5.0, -4.3)) if rng.random() < 0.6 else float(rng.uniform(-1.6, -0.9))
            radius = float(rng.uniform(0.55, 1.1)) * (0.55 if kind == 'lavender' else 1.0)
            if float(np.min(np.hypot(eyes[:, 0] - sx, eyes[:, 2] - sz))) < radius + 0.95:
                continue
            flora.plant_shrub(kind, (sx, bridgeplan.ground_height(sz), sz), radius=radius, height=radius * (0.75 if kind == 'lavender' else 1.15), seed=count)
            discs.append((sx, sz, radius * 0.75))
            count += 1
    for x0, x1 in ((-84.0, -46.0), (50.0, 90.0)):
        y = bridgeplan.ground_height(bridgeplan.QUAY[0] + 6.5)
        flora.plant_hedge((x0, y, bridgeplan.QUAY[0] + 6.5), (x1, y, bridgeplan.QUAY[0] + 6.5), height=1.15, width=0.8, seed=11 + int(x0))
    shade = shade_span()
    near, far = 4.0, 11.0
    # tufts of nine blades, fewer and shorter where the deck's shade is, and shrinking toward the lawn's own colour as the camera paths fall away
    points, reach = tuft_points(rng, eyes, (-72.0, 72.0), (-5.9, 0.15), spacing=0.27, near=near, far=far, avoid=discs)
    shaded = (points[:, 0] > shade[0]) & (points[:, 0] < shade[1])
    keep = ~shaded | (rng.random(len(points)) < 0.6)
    points, reach, shaded = points[keep], reach[keep], shaded[keep]
    fade = np.clip((reach - near) / (far - near), 0.0, 1.0)
    scale = (1.0 - 0.5 * fade) * np.where(shaded, 0.6, 1.0)
    colours = lawn(points[:, 0], points[:, 2])
    close = reach <= 6.5
    # a blade of two quads and a tip near the camera, of one triangle and broader farther off, where it is a streak
    flora.plant_blades(points[close], rng, colours[close], count=11, height=(0.1, 0.25), spread=0.12, width=(0.008, 0.015), scale=scale[close], fade=fade[close])
    far_off = ~close
    flora.plant_blades(points[far_off], rng, colours[far_off], count=8, height=(0.1, 0.25), spread=0.12, width=(0.012, 0.022), scale=scale[far_off], fade=fade[far_off], segments=1)
    # short growth that fills the ground where the camera comes close
    filler, reach = tuft_points(rng, eyes, (-72.0, 72.0), (-5.9, 0.15), spacing=0.13, near=2.5, far=5.0, avoid=discs)
    outside = (filler[:, 0] < shade[0]) | (filler[:, 0] > shade[1])
    filler, reach = filler[outside], reach[outside]
    flora.plant_blades(filler, rng, lawn(filler[:, 0], filler[:, 2]), count=6, height=(0.04, 0.1), spread=0.06, width=(0.006, 0.011), segments=1,
                       fade=np.clip((reach - 2.5) / 2.5, 0.0, 1.0))
    # a fringe of longer growth along the cut edge of the promenade
    edge = np.arange(-72.0, 72.0, 0.2)
    fringe = np.stack([edge + rng.uniform(-0.1, 0.1, len(edge)), np.full(len(edge), bridgeplan.KERB - 0.02), np.full(len(edge), bridgeplan.PROMENADE[1] + 0.32)], axis=1)
    near_path = np.array([float(np.min(np.hypot(eyes[:, 0] - p[0], eyes[:, 2] - p[2]))) < 14.0 for p in fringe])
    fringe = fringe[near_path]
    flora.plant_blades(fringe, rng, lawn(fringe[:, 0], fringe[:, 2]), count=8, height=(0.2, 0.45), spread=0.1, width=(0.007, 0.013))
    return discs
