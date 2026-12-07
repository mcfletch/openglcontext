"""Contact sheets of the showcase assets: one asset or a family on a neutral ground under a dusk sky, from three cameras.

.. code-block:: console

   $ python -m OpenGLContext.bin.showcase.assets.sheet "cars.car('lowrider', paint='#9c1c2a')" -o car.png
   $ python -m OpenGLContext.bin.showcase.assets.sheet --family props -o props.png

The expression is evaluated with the asset modules (``cars``, ``vegetation``, ``people``, ``props``, ``signs``) in scope and
answers an asset, or a list of assets that are set side by side.  The three cameras are a close three-quarter view
at 3 m, a view square on to the front, and a distant view at 25 m with a narrow lens, which is what a viewer of
the scene sees a prop as from across the forecourt.  Each is 1280 by 720 on the software Vulkan device with traced
shadows, reflections and occlusion; the sheet is the three one under another.
"""
from __future__ import annotations

import argparse
import math
import os
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np

__all__ = ['Shot', 'parse_view', 'camera_orientation', 'dusk_panorama', 'family_expression', 'layout', 'main', 'render_sheet', 'shots_for']

SHOT_SIZE = (1280, 720)


@dataclass(frozen=True)
class Shot:
    """One camera of a sheet: where it is, what it looks at and its vertical field of view in radians."""

    name: str
    eye: tuple[float, float, float]
    target: tuple[float, float, float]
    fov: float


def camera_orientation(eye: Sequence[float], target: Sequence[float]) -> tuple[float, float, float, float]:
    """The axis and angle of a camera at ``eye`` looking at ``target`` with y up (VRML97's -z view axis turned there)."""
    eye_v, target_v = np.asarray(eye, 'd'), np.asarray(target, 'd')
    forward = target_v - eye_v
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, (0.0, 1.0, 0.0))
    if np.linalg.norm(right) < 1e-9:
        right = np.array([1.0, 0.0, 0.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, forward)
    m = np.stack([right, up, -forward], axis=1)
    angle = math.acos(max(-1.0, min(1.0, (np.trace(m) - 1.0) / 2.0)))
    if angle < 1e-6:
        return (0.0, 1.0, 0.0, 0.0)
    axis = np.array([m[2, 1] - m[1, 2], m[0, 2] - m[2, 0], m[1, 0] - m[0, 1]])
    length = np.linalg.norm(axis)
    if length < 1e-9:
        # a half turn: the axis is the one the matrix leaves unchanged
        axis = np.sqrt(np.maximum((np.diag(m) + 1.0) / 2.0, 0.0))
        return (float(axis[0]), float(axis[1]), float(axis[2]), math.pi)
    axis /= length
    return (float(axis[0]), float(axis[1]), float(axis[2]), angle)


def shots_for(low: np.ndarray, high: np.ndarray) -> list[Shot]:
    """The three cameras for something whose box is ``low`` to ``high``: close three-quarter, front, and distant."""
    centre = (low + high) / 2.0
    size = high - low
    radius = float(np.linalg.norm(size)) / 2.0
    aim = (float(centre[0]), float(low[1] + size[1] * 0.45), float(centre[2]))
    near = max(3.0, radius * 1.9)
    close_eye = (aim[0] + near * 0.72, float(low[1] + size[1] * 0.55 + near * 0.18), aim[2] - near * 0.7)
    front_dist = max(4.0, radius * 3.0)
    front_eye = (aim[0], float(low[1] + min(1.6, size[1] * 0.6)), aim[2] - front_dist)
    far_eye = (aim[0] - 14.0, 1.7, aim[2] - 21.0)
    return [Shot('close', close_eye, aim, 0.85), Shot('front', front_eye, aim, 0.75), Shot('far', far_eye, aim, 0.5)]


def dusk_panorama(height: int = 64, width: int = 256, strength: float = 1.0) -> np.ndarray:
    """A linear-radiance equirectangular sky: a deep violet zenith, a hot pink-orange glow at the horizon, a dark ground."""
    rows = np.linspace(0.0, 1.0, height)
    zenith = np.array([0.03, 0.025, 0.12])
    mid = np.array([0.35, 0.12, 0.3])
    horizon = np.array([1.1, 0.42, 0.5])
    ground = np.array([0.03, 0.025, 0.035])
    colours = np.empty((height, 3))
    for index, v in enumerate(rows):
        if v < 0.5:
            t = v / 0.5
            colours[index] = zenith + (mid - zenith) * min(1.0, t * 1.6) + (horizon - mid) * max(0.0, t * 1.6 - 0.6) ** 2.0
        else:
            colours[index] = ground
    return np.repeat(colours[:, None, :], width, axis=1) * strength


def family_expression(name: str) -> str:
    """The expression a ``--family`` stands for, a list of one of everything in it."""
    families = {
        'cars': "[cars.car(kind, paint=colour) for kind, colour in (('lowrider', '#a3123f'), ('suv', '#1f4f9a'), ('pickup', '#d97a1c'), ('sedan', '#0f6b5a'), ('police', '#16181d'))]",
        'vegetation': "[vegetation.palm(1), vegetation.palm(2, 7.0), vegetation.tree(3), vegetation.shrub(4, 1.2), vegetation.hedge(4.0), vegetation.grass_edge(3.0)]",
        'people': "[people.pedestrian(i, pose) for i, pose in enumerate(('stand', 'walk', 'sit', 'wait', 'phone'))] + [people.dog(1), people.cyclist(), people.rider()]",
        'props': "[props.gas_pump(1), props.trash_can(), props.traffic_cone(), props.tyre_stack(4), props.bollard(), props.bench(), props.vending_machine(), props.newspaper_box(), props.fire_hydrant()]",
        'street': "[props.street_lamp(), props.traffic_light(2), props.road_sign('stop'), props.pole_with_wires(), props.security_floodlight()]",
        'urban': "[props.bus_shelter(), props.shop_window(4.0, 2.6), props.dumpster(), props.pallet_stack(), props.air_conditioner_unit(), props.bicycle(), props.motorbike()]",
        'signs': "[signs.tyre_sign(), signs.price_sign(), signs.lattice_mast()]",
    }
    return families[name]


def layout(assets: Sequence[Any], gap: float = 2.5) -> tuple[list[tuple[float, float]], np.ndarray, np.ndarray]:
    """Where to put assets side by side along x so their boxes do not meet: the x of each, and the box round all of them."""
    positions: list[tuple[float, float]] = []
    cursor = 0.0
    lows, highs = [], []
    for asset in assets:
        low, high = asset.bounds
        cursor += -low[0] if positions else 0.0
        positions.append((cursor, 0.0))
        lows.append(low + np.array([cursor, 0.0, 0.0]))
        highs.append(high + np.array([cursor, 0.0, 0.0]))
        cursor += high[0] + gap
    return positions, np.min(lows, axis=0), np.max(highs, axis=0)


def _wanted_assets(expression: str) -> list[Any]:
    from OpenGLContext.bin.showcase.assets import cars, people, props, signs, vegetation
    scope = dict(cars=cars, vegetation=vegetation, people=people, props=props, signs=signs, np=np, math=math)
    result = eval(expression, scope)  # noqa: S307 a developer's own command line, as `python -c` is
    return list(result) if isinstance(result, (list, tuple)) else [result]


def render_sheet(assets: Sequence[Any], output: str, *, shot_size: tuple[int, int] = SHOT_SIZE, sky: float = 0.3,
                 software: bool = True, settle: int = 8, ground: str = 'ground.neutral', repeat: float = 2.0,
                 sun: float = 1.0, only: Optional[str] = None, views: Sequence[Shot] = (),
                 focus: Optional[int] = None, foci: Sequence[int] = (), rays: bool = True, arrange: bool = True) -> list[str]:
    """Render ``assets`` side by side from the three cameras into the PNG ``output``; the names of the shots, in order."""
    from PIL import Image

    from OpenGLContext.bin.showcase.assets import materials
    from OpenGLContext.scenegraph import basenodes
    from OpenGLContext.scenegraph.hdrbackground import HDRBackground
    from OpenGLContext.testing.scenes import drawn_image, scene_context

    offsets, low, high = layout(assets)
    if not arrange:
        offsets = [(0.0, 0.0)] * len(assets)
    placed = []
    for asset, (x, z) in zip(assets, offsets):
        asset.translation = (x + float(asset.translation[0]), float(asset.translation[1]), z + float(asset.translation[2]))
        placed.append(asset)
    if focus is not None:
        low, high = assets[focus].bounds[0] + np.asarray(assets[focus].translation, 'd'), assets[focus].bounds[1] + np.asarray(assets[focus].translation, 'd')
    if foci:
        shots = []
        for index in foci:
            at = np.asarray(assets[index].translation, 'd')
            shots.append(shots_for(assets[index].bounds[0] + at, assets[index].bounds[1] + at)[0])
            shots[-1] = Shot('asset%d' % index, shots[-1].eye, shots[-1].target, shots[-1].fov)
    else:
        shots = list(views) if views else shots_for(low, high)
    if only:
        shots = [s for s in shots if s.name == only]
    # the ground is a big flat quad on the asphalt material
    from OpenGLContext.scenegraph.pbrmesh import PBRMesh
    half = 300.0
    ground_mesh = PBRMesh(
        positions=np.array([[-half, 0, -half], [half, 0, -half], [half, 0, half], [-half, 0, half]], 'f'),
        normals=np.tile(np.array([0, 1, 0], 'f'), (4, 1)),
        texcoords=np.array([[-half, -half], [half, -half], [half, half], [-half, half]], 'f') / repeat,
        tangents=np.tile(np.array([1, 0, 0, 1], 'f'), (4, 1)), indices=np.array([0, 2, 1, 0, 3, 2], np.uint32))
    ground_mesh.static = True
    floor = basenodes.Shape(geometry=ground_mesh, appearance=materials.appearance(ground))
    camera = basenodes.Viewpoint(position=shots[0].eye, orientation=camera_orientation(shots[0].eye, shots[0].target), fieldOfView=shots[0].fov)
    children: list[Any] = [
        HDRBackground(image=dusk_panorama(strength=sky)),
        camera,
        basenodes.DirectionalLight(direction=(-0.5, -0.45, 0.75), intensity=sun, color=(1.0, 0.72, 0.55)),
        basenodes.DirectionalLight(direction=(0.6, -0.5, -0.5), intensity=sun * 0.25, color=(0.55, 0.62, 1.0)),
        floor, *placed,
    ]
    pictures = []
    began = time.time()
    for shot in shots:
        camera.position = shot.eye
        camera.orientation = camera_orientation(shot.eye, shot.target)
        camera.fieldOfView = shot.fov
        with scene_context(children, size=shot_size, api='vulkan', windowsystem='vulkan', software=software, ibl='full', rayTracedShadows=rays,
                           rayTracedReflections=rays, rayTracedOcclusion=rays, temporalAA='off') as context:
            for _ in range(settle):
                picture = drawn_image(context)
        pictures.append(picture)
    stacked = np.concatenate(pictures, axis=0)
    Image.fromarray(stacked).save(output)
    print('%s: %d shots, %.1f s' % (output, len(shots), time.time() - began))
    return [shot.name for shot in shots]


def parse_view(text: str, number: int = 0) -> Shot:
    """A :class:`Shot` from ``'ex,ey,ez:tx,ty,tz'`` with an optional ``':fov'`` in radians."""
    parts = text.split(':')
    eye = tuple(float(v) for v in parts[0].split(','))
    target = tuple(float(v) for v in parts[1].split(','))
    return Shot('view%d' % number, eye, target, float(parts[2]) if len(parts) > 2 else 0.8)  # type: ignore[arg-type]  # three floats


def main(argv: Optional[Sequence[str]] = None) -> int:
    # A sheet is drawn offscreen on the software device; with no display named, no toolkit can open a window.
    for name in ('WAYLAND_DISPLAY', 'DISPLAY'):
        os.environ.pop(name, None)  # noqa: TID251 the command's own process, before any context is made
    os.environ.setdefault('EGL_PLATFORM', 'surfaceless')  # noqa: TID251 the command's own process, before any context is made
    parser = argparse.ArgumentParser(prog='showcase-sheet', description=__doc__.split('\n\n')[0] if __doc__ else None)
    parser.add_argument('expression', nargs='?', help='a Python expression giving an asset or a list of them')
    parser.add_argument('--family', choices=('cars', 'vegetation', 'people', 'props', 'street', 'urban', 'signs'))
    parser.add_argument('-o', '--output', default='sheet.png')
    parser.add_argument('--sky', type=float, default=0.3, help='the sky panorama\'s strength')
    parser.add_argument('--sun', type=float, default=1.0, help='the directional light\'s intensity')
    parser.add_argument('--only', choices=('close', 'front', 'far'), help='render one camera')
    parser.add_argument('--size', default='1280x720')
    parser.add_argument('--view', action='append', default=[], metavar='EX,EY,EZ:TX,TY,TZ[:FOV]',
                        help='a camera of your own, in place of the three; give it again for more')
    parser.add_argument('--foci', default='', help='comma-separated indices of a list: one close view of each')
    parser.add_argument('--focus', type=int, help='aim the cameras at this asset of a list, the others stay in the scene')
    parser.add_argument('--no-rays', action='store_true', help='raster shadows and no traced reflections or occlusion')
    parser.add_argument('--settle', type=int, default=8, help='frames drawn before each shot is kept')
    args = parser.parse_args(argv)
    expression = family_expression(args.family) if args.family else args.expression
    if not expression:
        parser.error('give an expression or --family')
    width, height = (int(v) for v in args.size.split('x'))
    render_sheet(_wanted_assets(expression), args.output, shot_size=(width, height), sky=args.sky, sun=args.sun, only=args.only, views=[parse_view(text, n) for n, text in enumerate(args.view)],
                 settle=args.settle, focus=args.focus, rays=not args.no_rays, foci=[int(v) for v in args.foci.split(',') if v])
    return 0


if __name__ == '__main__':
    sys.exit(main())
