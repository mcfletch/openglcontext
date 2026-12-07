"""Where the bridge scene's plants stand: hedges, drifts of shrubs and the tufts of the lawn.  No GL.

:func:`plant` fills a :class:`~OpenGLContext.bin.showcase.bridgeflora.Flora` for the plan of :mod:`~OpenGLContext.bin.showcase.bridgeplan`.  Tufts are only
made where a camera path comes near (:func:`eye_samples`, :func:`tuft_points`), thinning to none with distance, since farther off the lawn's map is the grass.
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

import numpy as np

from OpenGLContext.bin.showcase import bridgeplan, viaduct
from OpenGLContext.bin.showcase.bridgeflora import Flora

__all__ = ['HEDGES', 'DRIFTS', 'eye_samples', 'plant', 'shade_span', 'tuft_points']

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
                near: float = 4.0, far: float = 11.0, avoid: Sequence[tuple[float, float, float]] = ()) -> np.ndarray:
    """Points ``spacing`` apart (jittered) over the ground between ``x_range`` and ``z_range``, kept with a chance that falls from 1 at ``near`` metres from
    the nearest of ``eyes`` to 0 at ``far``; ``avoid`` are discs ``(x, z, radius)`` kept clear.  Each is ``(x, y, z)`` with y the ground's height."""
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
    gx, gz = gx[keep], gz[keep]
    heights = np.interp(gz, [z for z, _ in _profile()], [y for _, y in _profile()])
    return np.stack([gx, heights, gz], axis=1)


def shade_span(elevation: float = 54.0, azimuth: float = 250.0, z: float = -3.0) -> tuple[float, float]:
    """The x range, in metres, that the deck's shade covers on the bank at ``z`` with the sun ``elevation`` degrees up at ``azimuth``."""
    toward = tuple(float(v) for v in bridgeplan.sun_toward(azimuth, elevation))
    xs = np.arange(-60.0, 60.0, 0.25)
    inside = [x for x in xs if viaduct.in_deck_shadow((x, bridgeplan.ground_height(z), z), toward, bridgeplan.VIADUCT)]
    return (min(inside), max(inside)) if inside else (0.0, 0.0)


def _profile() -> list[tuple[float, float]]:
    return [(z, bridgeplan.ground_height(z)) for z in np.linspace(-6.4, 1.2, 40)]


def plant(flora: Flora, eyes: np.ndarray, seed: int = 1) -> list[tuple[float, float, float]]:
    """Plant the bank, the quay and the lawn's tufts into ``flora``; the discs (x, z, radius) of the plants, which are ground that tufts avoid."""
    rng = np.random.default_rng(seed)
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
    # under the deck the cards occlude each other's light and the lawn goes black, so the tufts there are fewer and shorter
    shade = shade_span()
    points = tuft_points(rng, eyes, (-72.0, 72.0), (-5.9, 0.15), avoid=discs)
    shaded = (points[:, 0] > shade[0]) & (points[:, 0] < shade[1])
    keep = ~shaded | (rng.random(len(points)) < 0.35)
    flora.plant_tufts(points[keep & ~shaded], rng, crossed=2)
    flora.plant_tufts(points[keep & shaded], rng, height=(0.05, 0.12), crossed=2)
    # short growth that fills the ground where the camera comes close
    filler = tuft_points(rng, eyes, (-72.0, 72.0), (-5.9, 0.15), spacing=0.12, near=2.5, far=5.0, avoid=discs)
    filler = filler[(filler[:, 0] < shade[0]) | (filler[:, 0] > shade[1])]
    flora.plant_tufts(filler, rng, height=(0.04, 0.09), crossed=2)
    # a fringe of longer growth along the cut edge of the promenade
    edge = np.arange(-72.0, 72.0, 0.22)
    fringe = np.stack([edge + rng.uniform(-0.1, 0.1, len(edge)), np.full(len(edge), bridgeplan.KERB - 0.02), np.full(len(edge), bridgeplan.PROMENADE[1] + 0.32)], axis=1)
    fringe = fringe[np.array([float(np.min(np.hypot(eyes[:, 0] - p[0], eyes[:, 2] - p[2]))) < 14.0 for p in fringe])] if len(fringe) else fringe
    flora.plant_tufts(fringe, rng, height=(0.2, 0.42), dry=0.2)
    return discs
