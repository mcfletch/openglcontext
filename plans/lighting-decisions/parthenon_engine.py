"""The Parthenon's cella lit by the sun and sky alone, drawn by the engine in each lighting mode.

``parthenon_engine.py OUT_DIR [MODE ...]`` writes one 8-bit PNG per mode in ``OUT_DIR``, linear light with no tone curve, of the
view ``--view`` names (``parthenon_scene.VIEWS``). The model's doorway lamps are not read: the sun comes in through the east
doorway, the sky through both, and what is not in the sun's patch is lit by the light the cella's own surfaces send back.
Modes are those of ``sunroom_engine.py``: ``direct``, ``engine-default``, ``ao`` (and ``ao-4m``, ``ao-12m``: the radius in metres), ``ssgi``, ``zone``, ``probe-grid`` and
``lightmap-3-bounces``. ``parthenon_compare.py`` runs them all, with the path traced reference.

Run from the repository root with the workspace virtualenv::

    env -u WAYLAND_DISPLAY -u DISPLAY EGL_PLATFORM=surfaceless PYOPENGL_PLATFORM=egl OPENGLCONTEXT_TEST_WINDOWING=offscreen \\
        PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/parthenon_engine.py /tmp/parthenon
"""
from __future__ import annotations

import json
import os
import sys
import time
from typing import Any

from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import parthenon_scene as scene  # noqa: E402 beside this file

from OpenGLContext import atomicfiles  # noqa: E402 the import path is set above
from OpenGLContext.passes import lightmapcapture  # noqa: E402 the import path is set above
from OpenGLContext.scenegraph import basenodes  # noqa: E402 the import path is set above
from OpenGLContext.scenegraph import light as lamps  # noqa: E402 the import path is set above
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 the import path is set above

SIZE = (640, 480)
SETTLE = 8
LINEAR = {'OPENGLCONTEXT_TONE_MAPPING': 'none', 'OPENGLCONTEXT_EXPOSURE': '1.0', 'OPENGLCONTEXT_SHADOW_CASCADES': '4'}
NO_ENVIRONMENT = dict(LINEAR, OPENGLCONTEXT_IBL='off')
ENGINE_ENVIRONMENT = dict(LINEAR)
ZONE_ENVIRONMENT = dict(LINEAR, OPENGLCONTEXT_IBL='full')

#: name -> (environment, bounces baked or None, probe grid bounces or None, a zone captures the cella, bake options)
MODES: dict[str, tuple[dict[str, str], Any, Any, bool, dict[str, Any]]] = {
    'direct': (NO_ENVIRONMENT, None, None, False, {}),
    'engine-default': (ENGINE_ENVIRONMENT, None, None, False, {}),
    'ao': (dict(ENGINE_ENVIRONMENT, OPENGLCONTEXT_AO='gtao'), None, None, False, {}),
    'ao-4m': (dict(ENGINE_ENVIRONMENT, OPENGLCONTEXT_AO='gtao', OPENGLCONTEXT_AO_RADIUS='4'), None, None, False, {}),
    'ao-12m': (dict(ENGINE_ENVIRONMENT, OPENGLCONTEXT_AO='gtao', OPENGLCONTEXT_AO_RADIUS='12'), None, None, False, {}),
    'ssgi': (dict(ENGINE_ENVIRONMENT, OPENGLCONTEXT_SSGI='1'), None, None, False, {}),
    'zone': (ZONE_ENVIRONMENT, None, None, True, {}),
    'zone+ao': (dict(ZONE_ENVIRONMENT, OPENGLCONTEXT_AO='gtao', OPENGLCONTEXT_AO_RADIUS='1.5'), None, None, True, {}),
    'zone+ssgi': (dict(ZONE_ENVIRONMENT, OPENGLCONTEXT_SSGI='1'), None, None, True, {}),
    'probe-grid': (ENGINE_ENVIRONMENT, None, 2, False, {}),
    'probe-grid-no-ibl': (NO_ENVIRONMENT, None, 2, False, {}),
    'probe-grid-2m': (NO_ENVIRONMENT, None, 2, False, {'spacing': 2.5}),
    'probe-grid-2m+ao': (dict(NO_ENVIRONMENT, OPENGLCONTEXT_AO='gtao', OPENGLCONTEXT_AO_RADIUS='1.5'), None, 2, False, {'spacing': 2.5}),
    'probe-grid-4-bounces': (NO_ENVIRONMENT, None, 4, False, {}),
    'lightmap-3-bounces': (NO_ENVIRONMENT, 3, None, False, {}),
}


def room(view: str) -> tuple[list[Any], list[Any], Any]:
    """``(children, receivers, sun)``: the model's nodes, its shapes to bake and the sun."""
    spec = scene.build(view, SIZE)
    children = spec.nodes('.')
    shapes = [node for node in children if isinstance(node, basenodes.Shape)]
    receivers = [shape for shape, mesh in zip(shapes, spec.meshes) if mesh.get('receiver')]
    sun = next(node for node in children if isinstance(node, lamps.DirectionalLight))
    children.append(basenodes.Background(skyColor=[scene.SKY], groundColor=[scene.SKY]))
    return children, receivers, sun


def capturing_zone() -> Any:
    """A zone over each room of the cella that captures its light from the room's middle; the box is the room's walls."""
    zones = []
    for (x0, y0, z0), (x1, y1, z1) in scene.ROOMS.values():
        middle = ((x0 + x1) / 2.0, (y0 + y1) / 2.0, (z0 + z1) / 2.0)
        zones.append(basenodes.Transform(translation=middle, children=[basenodes.Zone(
            size=(x1 - x0, y1 - y0, z1 - z0), blend=0.0, settings=[basenodes.ZoneEnvironment(capture=True, intensity=1.0)])]))
    return basenodes.Group(children=zones)


#: How far inside the walls, floor and ceiling the outermost probes stand, metres.
GRID_MARGIN = 0.4


def probe_grid(spacing: float = 4.0) -> Any:
    """A grid over both rooms with probes about ``spacing`` apart; those inside the wall between the rooms are found buried by the bake."""
    from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid
    (x0, y0, z0), (x1, y1, z1) = scene.CELLA
    size = (x1 - x0 - 2 * GRID_MARGIN, y1 - y0 - 2 * GRID_MARGIN, z1 - z0 - 2 * GRID_MARGIN)
    return LightProbeGrid(center=((x0 + x1) / 2.0, (y0 + y1) / 2.0, (z0 + z1) / 2.0), size=size,
                          resolution=tuple(max(2, round(s / spacing) + 1) for s in size))


def render(name: str, out: str, view: str, texels: float = 3.0) -> float:
    """Draw ``name`` into ``out`` and answer the seconds its bake took (0 where it has none)."""
    environment, bounces, probes, zone, options = MODES[name]
    children, receivers, sun = room(view)
    if zone:
        children.append(capturing_zone())
    spent = 0.0
    if probes is not None:
        from OpenGLContext.passes import probegridbake
        grid = probe_grid(options.get('spacing', 4.0))
        with scene_context(room(view)[0] + [grid], size=(64, 64), environment=NO_ENVIRONMENT) as baking:
            started = time.time()
            probegridbake.bake_probe_grid(baking, grid, size=24, bounces=probes, frames_before=0)
            spent = time.time() - started
        children.append(grid)
    with scene_context(children, size=SIZE, environment=environment) as context:
        if bounces is not None:
            started = time.time()
            for baked in lightmapcapture.bake_lightmaps(context, receivers, bounces=bounces, texels_per_unit=texels, sample_step=2,
                                                        cube_size=options.get('cube_size', 16)):
                baked.install()
            spent = time.time() - started
            sun.on = False
        for _frame in range(SETTLE):
            image = drawn_image(context)
    Image.fromarray(image).save(os.path.join(out, '%s.png' % name))
    return spent


def main(argv: list[str]) -> int:
    view = 'naos-floor'
    arguments = [a for a in argv[1:] if not a.startswith('--view=')]
    for a in argv[1:]:
        if a.startswith('--view='):
            view = a.split('=', 1)[1]
    out = arguments[0]
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, 'bake-seconds.json')
    seconds = json.load(open(path)) if os.path.exists(path) else {}
    for name in MODES:
        if len(arguments) == 1 or name in arguments[1:]:
            seconds[name] = render(name, out, view)
            print('rendered %s (bake %.1f s)' % (name, seconds[name]), flush=True)
            atomicfiles.write_text(path, json.dumps(seconds, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
