"""A closed room lit through one window by the sun and the sky, drawn by the engine in each lighting mode.

``sunroom_engine.py OUT_DIR [MODE ...]`` writes one 8-bit PNG per mode in ``OUT_DIR``. The room is 6 m by 7 m by 3 m with walls
a quarter of a metre thick, a red wall on the left, white walls, a light floor and two blocks of furniture. The right wall holds
one window; the sun shines through it low across the floor to the red wall, and nothing else lights the room: what is not
in the sun's patch is lit by the sky through the window and by the light the room's own surfaces send back.

The pictures are linear light with no tone curve (``OPENGLCONTEXT_TONE_MAPPING=none``), so a pixel is the light a surface sends
to the camera and the engine's picture can be compared with ``sunroom_compare.py``'s path traced one. ``scene.json`` and the
Blender side are ``scene_spec.py`` and ``scene_reference.py``.

Run from the repository root with the workspace virtualenv::

    env -u WAYLAND_DISPLAY -u DISPLAY EGL_PLATFORM=surfaceless PYOPENGL_PLATFORM=egl OPENGLCONTEXT_TEST_WINDOWING=offscreen \\
        PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/sunroom_engine.py /tmp/sunroom

The modes are ``direct`` (the sun alone), ``engine-default`` (the engine's own environment light as well), ``ao`` and ``ssgi``
(that, with ambient occlusion or screen-space bounce light), ``zone`` (a ``Zone`` that captures the room's own light from its
middle), ``probe-grid`` (a baked light probe grid) and ``lightmap-1-bounce`` and ``lightmap-3-bounces`` (the room baked, the sun
off). ``sunroom_compare.py`` runs them all, with the reference.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from OpenGLContext import atomicfiles  # noqa: E402 the import path is set above
from OpenGLContext.passes import lightmapcapture  # noqa: E402 the import path is set above
from OpenGLContext.scenegraph import basenodes  # noqa: E402 the import path is set above
from OpenGLContext.scenegraph import light as lamps  # noqa: E402 the import path is set above
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 the import path is set above
from scene_spec import SceneSpec, quad  # noqa: E402 beside this file

SIZE = (640, 480)
#: Frames drawn before a picture is kept: the screen-space passes read the frame before.
SETTLE = 8
LINEAR = {'OPENGLCONTEXT_TONE_MAPPING': 'none', 'OPENGLCONTEXT_EXPOSURE': '1.0', 'OPENGLCONTEXT_SHADOW_CASCADES': '2'}
NO_ENVIRONMENT = dict(LINEAR, OPENGLCONTEXT_IBL='off')
ENGINE_ENVIRONMENT = dict(LINEAR)
ZONE_ENVIRONMENT = dict(LINEAR, OPENGLCONTEXT_IBL='full')

#: The sun: the way its light travels, its colour and the intensity the engine gives it.
SUN_DIRECTION = (-0.82, -0.3, 0.12)
SUN_COLOR = (1.0, 0.93, 0.8)
SUN_INTENSITY = 3.0
#: The sky seen through the window, as the engine draws it, and the room's surfaces.
SKY = (0.45, 0.65, 0.95)
FLOOR = (0.7, 0.62, 0.5)
WHITE = (0.75, 0.75, 0.73)
RED = (0.7, 0.08, 0.06)
WOOD = (0.4, 0.22, 0.1)
BLUE = (0.1, 0.2, 0.5)

#: The room's inside, metres: x from the red wall to the window wall, y up, z from the back wall to the front.
X0, X1, Y0, Y1, Z0, Z1 = -3.0, 3.0, 0.0, 3.0, -4.0, 3.0
THICK = 0.25
#: The window in the right wall: z and y.
WINDOW_Z = (-2.6, -0.6)
WINDOW_Y = (0.9, 2.3)

#: How far inside its chart a rim texel is captured from in the ``inset`` modes, metres.
RIM_INSET = 0.02

#: name -> (environment, bounces baked or None, probe grid bounces or None, a zone captures the room, bake options)
MODES: dict[str, tuple[dict[str, str], Any, Any, bool, dict[str, Any]]] = {
    'direct': (NO_ENVIRONMENT, None, None, False, {}),
    'engine-default': (ENGINE_ENVIRONMENT, None, None, False, {}),
    'ao': (dict(ENGINE_ENVIRONMENT, OPENGLCONTEXT_AO='gtao'), None, None, False, {}),
    'ssgi': (dict(ENGINE_ENVIRONMENT, OPENGLCONTEXT_SSGI='1'), None, None, False, {}),
    'zone': (ZONE_ENVIRONMENT, None, None, True, {}),
    'probe-grid': (ENGINE_ENVIRONMENT, None, 2, False, {}),
    'probe-grid-no-ibl': (NO_ENVIRONMENT, None, 2, False, {}),
    'probe-grid-1-bounce': (NO_ENVIRONMENT, None, 1, False, {}),
    'lightmap-1-bounce': (NO_ENVIRONMENT, 1, None, False, {}),
    'lightmap-3-bounces': (NO_ENVIRONMENT, 3, None, False, {}),
    'lightmap-3-inset': (NO_ENVIRONMENT, 3, None, False, {'inset': True}),
    'lightmap-3-inset-cube32': (NO_ENVIRONMENT, 3, None, False, {'inset': True, 'cube_size': 32}),
}


def box(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, skip: tuple[int, ...] = ()) -> tuple[np.ndarray, np.ndarray]:
    """``(positions, triangles)`` of a box, its faces wound outward and each face its own four vertices; ``skip`` names faces left out.

    The faces are +z, -z, +x, -x, +y and -y, numbered from 0.
    """
    positions, triangles = [], []
    corners = np.array([[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0], [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]])
    for number, face in enumerate(((4, 5, 6, 7), (1, 0, 3, 2), (5, 1, 2, 6), (0, 4, 7, 3), (3, 7, 6, 2), (0, 1, 5, 4))):
        if number in skip:
            continue
        base = len(positions)
        positions.extend(corners[list(face)])
        triangles.extend([[base, base + 1, base + 2], [base, base + 2, base + 3]])
    return np.array(positions), np.array(triangles)


#: A shell stands this far behind the surfaces it backs, so that no two surfaces share a plane.
GAP = 0.001


def build() -> SceneSpec:
    """The room's meshes, the sun and the camera.

    The room is its surfaces, each an exact quad facing in (the ones a bake lights, ``receiver``), and a black shell of boxes a
    millimetre behind them that stops the sun and the sky everywhere but at the window. Nothing is baked that cannot be seen and
    no two surfaces share a plane. The furniture is two boxes.
    """
    spec = SceneSpec(SIZE, fov_degrees=65.0)
    spec.look((0.8, 1.4, 2.9), (0.0, 1.0, -3.0))
    t, g = THICK, GAP
    middle = ((X0 + X1) / 2.0, (Y0 + Y1) / 2.0, (Z0 + Z1) / 2.0)
    wz0, wz1 = WINDOW_Z
    wy0, wy1 = WINDOW_Y

    def surface(name: str, origin: Any, u: Any, v: Any, colour: Any, toward: Any = middle) -> None:
        positions, triangles, normals, uv = quad(origin, u, v, toward)
        spec.add(name, positions, triangles, normals=normals, uv=uv, base_color=colour, roughness=1.0, receiver=True)

    surface('floor', (X0, Y0, Z0), (X1 - X0, 0, 0), (0, 0, Z1 - Z0), FLOOR)
    surface('ceiling', (X0, Y1, Z0), (X1 - X0, 0, 0), (0, 0, Z1 - Z0), WHITE)
    surface('back wall', (X0, Y0, Z0), (X1 - X0, 0, 0), (0, Y1 - Y0, 0), WHITE)
    surface('front wall', (X0, Y0, Z1), (X1 - X0, 0, 0), (0, Y1 - Y0, 0), WHITE)
    surface('red wall', (X0, Y0, Z0), (0, 0, Z1 - Z0), (0, Y1 - Y0, 0), RED)
    surface('window wall, back', (X1, Y0, Z0), (0, 0, wz0 - Z0), (0, Y1 - Y0, 0), WHITE)
    surface('window wall, front', (X1, Y0, wz1), (0, 0, Z1 - wz1), (0, Y1 - Y0, 0), WHITE)
    surface('window wall, above', (X1, wy1, wz0), (0, 0, wz1 - wz0), (0, Y1 - wy1, 0), WHITE)
    surface('window wall, below', (X1, Y0, wz0), (0, 0, wz1 - wz0), (0, wy0 - Y0, 0), WHITE)
    window = (X1 + t / 2.0, (wy0 + wy1) / 2.0, (wz0 + wz1) / 2.0)
    surface('window sill', (X1, wy0, wz0 + g), (t, 0, 0), (0, 0, wz1 - wz0 - 2 * g), WHITE, window)
    surface('window head', (X1, wy1, wz0 + g), (t, 0, 0), (0, 0, wz1 - wz0 - 2 * g), WHITE, window)
    surface('window jamb, back', (X1, wy0 + g, wz0), (t, 0, 0), (0, wy1 - wy0 - 2 * g, 0), WHITE, window)
    surface('window jamb, front', (X1, wy0 + g, wz1), (t, 0, 0), (0, wy1 - wy0 - 2 * g, 0), WHITE, window)

    shell = [box(X0 - t, X1 + t, Y0 - t, Y0 - g, Z0 - t, Z1 + t), box(X0 - t, X1 + t, Y1 + g, Y1 + t, Z0 - t, Z1 + t),
             box(X0 - t, X1 + t, Y0 - t, Y1 + t, Z0 - t, Z0 - g), box(X0 - t, X1 + t, Y0 - t, Y1 + t, Z1 + g, Z1 + t),
             box(X0 - t, X0 - g, Y0 - t, Y1 + t, Z0 - t, Z1 + t),
             box(X1 + g, X1 + t, Y0 - t, Y1 + t, Z0 - t, wz0 - g), box(X1 + g, X1 + t, Y0 - t, Y1 + t, wz1 + g, Z1 + t),
             box(X1 + g, X1 + t, wy1 + g, Y1 + t, wz0 - g, wz1 + g), box(X1 + g, X1 + t, Y0 - t, wy0 - g, wz0 - g, wz1 + g)]
    # the shell around the window is cut a gap back from the reveals, which stand on the opening's edge
    for number, (positions, triangles) in enumerate(shell):
        spec.add('shell %d' % number, positions, triangles, base_color=(0.0, 0.0, 0.0), roughness=1.0)
    for name, bounds, colour in (('sideboard', (-1.8, -0.6, 0.0, 0.85, -2.6, -1.6), WOOD), ('chest', (0.3, 1.3, 0.0, 0.5, -1.6, -0.8), BLUE)):
        positions, triangles = box(*bounds, skip=(5,))
        spec.add(name, positions, triangles, base_color=colour, roughness=1.0, receiver=True)
    spec.add_sun(SUN_DIRECTION, SUN_COLOR, SUN_INTENSITY, angle_degrees=0.5)
    return spec


def room(directory: str = '.') -> tuple[list[Any], list[Any], Any]:
    """``(children, receivers, sun)``: the room's nodes, its shapes to bake and the sun."""
    spec = build()
    children = spec.nodes(directory)
    shapes = [node for node in children if isinstance(node, basenodes.Shape)]
    receivers = [shape for shape, mesh in zip(shapes, spec.meshes) if mesh.get('receiver')]
    sun = next(node for node in children if isinstance(node, lamps.DirectionalLight))
    children.append(basenodes.Background(skyColor=[SKY], groundColor=[SKY]))
    return children, receivers, sun


def capturing_zone() -> Any:
    """A zone over the room that captures its light from the middle of it."""
    middle = ((X0 + X1) / 2.0, (Y0 + Y1) / 2.0, (Z0 + Z1) / 2.0)
    return basenodes.Transform(translation=middle, children=[basenodes.Zone(
        size=(X1 - X0 + 0.1, Y1 - Y0 + 0.1, Z1 - Z0 + 0.1), blend=0.0,
        settings=[basenodes.ZoneEnvironment(capture=True, intensity=1.0)])])


def probe_grid() -> Any:
    from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid
    return LightProbeGrid(center=((X0 + X1) / 2.0, 1.5, (Z0 + Z1) / 2.0), size=(X1 - X0 - 0.4, 2.6, Z1 - Z0 - 0.4), resolution=(7, 4, 8))


def inset_rim(texels: Any, amount: float) -> Any:
    """``texels`` with every texel moved ``amount`` inside the flat, axis-aligned face it lies on.

    A texel at the rim of a chart sits on the chart's edge, which is on the plane of the wall beside it: half of a cube captured
    there looks out through that wall, past a near plane that clips the shell behind it, at the sky. The faces are found by their
    normal and plane, and each in-plane coordinate is held at least ``amount`` inside the face's extent.
    """
    position = texels.position
    keys = np.round(np.concatenate([texels.normal, (texels.normal * position).sum(axis=1, keepdims=True)], axis=1), 4)
    for key in np.unique(keys, axis=0):
        members = np.nonzero((keys == key).all(axis=1))[0]
        for axis in range(3):
            low, high = position[members, axis].min(), position[members, axis].max()
            if high - low > 4 * amount:
                position[members, axis] = np.clip(position[members, axis], low + amount, high - amount)
    return texels


def baked_room(bounces: int = 3, cube_size: int = 32, inset: bool = True) -> tuple[list[Any], list[Any], Any, float]:
    """``(children, receivers, sun, seconds)``: the room with its lightmaps installed and the sun off, baked in a context of its own.

    ``inset`` moves the rim texels :data:`RIM_INSET` inside their faces before the bake (see :func:`inset_rim`).
    """
    import time
    from OpenGLContext.passes import lightmapbake
    children, receivers, sun = room()
    original = lightmapbake.texel_samples
    if inset:
        lightmapbake.texel_samples = lambda *a, **k: inset_rim(original(*a, **k), RIM_INSET)
    try:
        with scene_context(children, size=(64, 64), environment=NO_ENVIRONMENT) as context:
            started = time.time()
            for baked in lightmapcapture.bake_lightmaps(context, receivers, bounces=bounces, texels_per_unit=24, sample_step=2,
                                                        cube_size=cube_size):
                baked.install()
            spent = time.time() - started
    finally:
        lightmapbake.texel_samples = original
    sun.on = False
    return children, receivers, sun, spent


def render(name: str, out: str) -> float:
    """Draw ``name`` into ``out`` and answer the seconds its bake took (0 where it has none)."""
    import time
    environment, bounces, probes, zone, options = MODES[name]
    children, receivers, sun = room()
    if zone:
        children.append(capturing_zone())
    grid = None
    if probes is not None:
        from OpenGLContext.passes import probegridbake
        grid = probe_grid()
        with scene_context(room()[0] + [grid], size=(64, 64), environment=NO_ENVIRONMENT) as baking:
            started = time.time()
            probegridbake.bake_probe_grid(baking, grid, size=24, bounces=probes, frames_before=0)
            spent = time.time() - started
        children.append(grid)
    else:
        spent = 0.0
    with scene_context(children, size=SIZE, environment=environment) as context:
        if bounces is not None:
            started = time.time()
            if options.get('inset'):
                from OpenGLContext.passes import lightmapbake
                original = lightmapbake.texel_samples
                lightmapbake.texel_samples = lambda *a, **k: inset_rim(original(*a, **k), RIM_INSET)
            try:
                for baked in lightmapcapture.bake_lightmaps(context, receivers, bounces=bounces, texels_per_unit=24, sample_step=2,
                                                            cube_size=options.get('cube_size', 16)):
                    baked.install()
            finally:
                if options.get('inset'):
                    lightmapbake.texel_samples = original
            spent = time.time() - started
            sun.on = False
        for _frame in range(SETTLE):
            image = drawn_image(context)
    Image.fromarray(image).save(os.path.join(out, '%s.png' % name))
    return spent


def main(argv: list[str]) -> int:
    out = argv[1]
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, 'bake-seconds.json')
    seconds = json.load(open(path)) if os.path.exists(path) else {}
    for name in MODES:
        if len(argv) == 2 or name in argv[2:]:
            seconds[name] = render(name, out)
            print('rendered %s (bake %.1f s)' % (name, seconds[name]), flush=True)
            atomicfiles.write_text(path, json.dumps(seconds, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
