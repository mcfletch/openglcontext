"""Two curved mirrors in one room: a cube captured once for the room, and a cube captured at each object.

``reflection_spike.py`` shows that a cube captured at a curved mirror's middle serves it. A room has one capture point in a
zone, though, and a room can hold more than one mirror. This script adds a chrome ball to the spike's room, away from the
teapot, and compares against Cycles:

``room-probe``
    One zone over the room captures from the room's middle: what a designer places once for a room.
``at-teapot``, ``at-ball``
    The same zone captured at the teapot's middle, and at the ball's.
``per-object``
    The teapot's pixels from ``at-teapot`` and the ball's from ``at-ball``: what a cube attached to each object would draw. The engine
    attaches a capture to a zone and not to an object, so this is composed from the two pictures and not drawn in one frame.
``ssr``
    Screen-space reflections over a black environment.

Run from the repository root with the workspace virtualenv, in this order (``D`` is a scratch directory)::

    ENGINE="env -u WAYLAND_DISPLAY -u DISPLAY EGL_PLATFORM=surfaceless PYOPENGL_PLATFORM=egl OPENGLCONTEXT_TEST_WINDOWING=offscreen PYTHONPATH=openglcontext"
    $ENGINE .venv/bin/python openglcontext/plans/lighting-decisions/reflection_objects.py $D
    blender --background --python openglcontext/plans/lighting-decisions/scene_reference.py -- $D
    PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/reflection_objects.py $D --compare
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import reflection_spike as spike  # noqa: E402 beside this file

from OpenGLContext import atomicfiles  # noqa: E402 the import path is set above
from OpenGLContext.scenegraph import basenodes  # noqa: E402 the import path is set above
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 the import path is set above
from scene_spec import SceneSpec  # noqa: E402 beside this file

BALL_AT, BALL_RADIUS = (-2.6, 0.7, -2.2), 0.7
TEAPOT_MIDDLE = np.array(spike.TEAPOT_AT) + (0.0, 0.75 * spike.TEAPOT_SIZE, 0.0)
ROOM_MIDDLE = (0.0, spike.HEIGHT / 2, (spike.FAR + spike.NEAR) / 2)
#: name -> (environment, the point the zone captures from, or None for no zone)
MODES: dict[str, tuple[dict[str, str], Any]] = {
    'none': (dict(spike.LINEAR, OPENGLCONTEXT_IBL='off'), None),
    'ssr': (spike.MODES['ssr'][0], None),
    'room-probe': (spike.MODES['probe'][0], ROOM_MIDDLE),
    'at-teapot': (spike.MODES['probe'][0], tuple(TEAPOT_MIDDLE)),
    'at-ball': (spike.MODES['probe'][0], BALL_AT),
}
SHOWN = ('none', 'ssr', 'room-probe', 'per-object')


def build(directory: str, mask: bool = False) -> SceneSpec:
    """The spike's room with a chrome ball; with ``mask`` the floor is red, the teapot green and the ball blue."""
    spec = spike.build(directory, mask)
    positions, triangles, normals = spike.sphere(BALL_AT, BALL_RADIUS)
    spec.add('chrome ball', positions, triangles, normals=normals, base_color=(1.0, 1.0, 1.0) if not mask else (0, 0, 0),
             metallic=0.0 if mask else 1.0, roughness=0.03, emissive=(0.0, 0.0, 1.0) if mask else (0, 0, 0))
    spec.renders = [{'name': 'reference', 'diffuse': 0, 'glossy': 8, 'samples': 512}]
    return spec


def nodes(spec: SceneSpec, directory: str, capture: Any) -> list[Any]:
    children = spec.nodes(directory)
    if capture is not None:
        at = tuple(np.array(capture) - np.array(ROOM_MIDDLE))
        children.append(basenodes.Transform(translation=ROOM_MIDDLE, children=[basenodes.Zone(
            size=(2 * spike.HALF_X + 0.2, spike.HEIGHT + 0.2, spike.NEAR - spike.FAR + 0.2), blend=0.0,
            settings=[basenodes.ZoneEnvironment(capture=True, intensity=1.0, captureCentre=at)])]))
    return children


def render(directory: str, name: str, mask: bool = False) -> None:
    environment, capture = MODES[name if not mask else 'none']
    spec = build(directory, mask)
    with scene_context(nodes(spec, directory, None if mask else capture), size=spike.SIZE, environment=environment) as context:
        for _frame in range(spike.SETTLE):
            image = drawn_image(context)
    Image.fromarray(image).save(os.path.join(directory, 'mask.png' if mask else name + '.png'))
    print('rendered', 'mask' if mask else name, flush=True)


def compare(directory: str) -> None:
    reference = np.load(os.path.join(directory, 'reference.npy')).astype(np.float64)
    mask = np.asarray(Image.open(os.path.join(directory, 'mask.png')).convert('RGB')).astype(int)
    regions = {'floor': (mask[..., 0] > 128) & (mask[..., 1] < 64) & (mask[..., 2] < 64),
               'teapot': (mask[..., 1] > 128) & (mask[..., 0] < 64) & (mask[..., 2] < 64),
               'ball': (mask[..., 2] > 128) & (mask[..., 0] < 64) & (mask[..., 1] < 64)}
    pictures = {name: spike.to_linear(np.asarray(Image.open(os.path.join(directory, name + '.png')).convert('RGB'))) for name in MODES}
    per_object = pictures['room-probe'].copy()
    per_object[regions['teapot']] = pictures['at-teapot'][regions['teapot']]
    per_object[regions['ball']] = pictures['at-ball'][regions['ball']]
    pictures['per-object'] = per_object
    metrics: dict[str, Any] = {'pixels': {key: int(value.sum()) for key, value in regions.items()}, 'modes': {}}
    tiles = [spike.labelled(spike.to_display(reference), 'path traced (Blender Cycles)', None)]
    for name in (*MODES, 'per-object'):
        error = np.abs(pictures[name] - reference).mean(axis=-1)
        metrics['modes'][name] = {region: {'mean_abs_error': float(error[where].mean()), 'within_0.05': float((error[where] < 0.05).mean())}
                                  for region, where in regions.items()}
    for name in SHOWN:
        row = metrics['modes'][name]
        tiles.append(spike.labelled(spike.to_display(pictures[name]), '%s: teapot %.3f, ball %.3f' % (
            name, row['teapot']['mean_abs_error'], row['ball']['mean_abs_error']), None))
    atomicfiles.write_text(os.path.join(directory, 'metrics.json'), json.dumps(metrics, indent=1))
    width, height = tiles[0].size
    sheet = Image.new('RGB', (3 * width, 2 * height), (24, 24, 24))
    for number, tile in enumerate(tiles):
        sheet.paste(tile, ((number % 3) * width, (number // 3) * height))
    sheet.save(os.path.join(directory, 'sheet.png'))
    for name, row in metrics['modes'].items():
        print('%-12s floor %.3f  teapot %.3f (within 0.05: %.2f)  ball %.3f (within 0.05: %.2f)' % (
            name, row['floor']['mean_abs_error'], row['teapot']['mean_abs_error'], row['teapot']['within_0.05'],
            row['ball']['mean_abs_error'], row['ball']['within_0.05']))


def main(argv: list[str]) -> int:
    directory = argv[1]
    os.makedirs(directory, exist_ok=True)
    if '--compare' in argv:
        compare(directory)
        return 0
    build(directory).write(directory)
    for name in MODES:
        render(directory, name)
    render(directory, 'none', mask=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
