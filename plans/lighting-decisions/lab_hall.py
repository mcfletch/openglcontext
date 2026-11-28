"""The lighting lab's hall (polished marble, brick, metal spheres) drawn with each screen-space option: pictures and frame times.

``lab_hall.py stills OUT_DIR`` writes one picture per mode at 1920 by 1080 and the 4 by 4 supersampled reference they are measured
against; ``lab_hall.py timing`` prints the frame time of each mode at 3840 by 2160. Run from the repository root with the
workspace virtualenv, a real GPU and the GPU lock held (``flock``) for the timing::

    PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/lab_hall.py stills /tmp/hall
"""
from __future__ import annotations

import os
import sys
import time

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from OpenGLContext.bin.lighting_lab import LightingLab  # noqa: E402 the import path is set above
from OpenGLContext.scenegraph import basenodes  # noqa: E402 the import path is set above
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 the import path is set above

LINEAR = {}

#: name -> environment of the mode.
MODES = {
    'off': {},
    'taa': {'OPENGLCONTEXT_TAA': 'taa'},
    'taau-0.667': {'OPENGLCONTEXT_TAA': 'taau', 'OPENGLCONTEXT_RENDER_SCALE': '0.667'},
    'taau-0.5': {'OPENGLCONTEXT_TAA': 'taau', 'OPENGLCONTEXT_RENDER_SCALE': '0.5'},
    'ao': {'OPENGLCONTEXT_AO': 'gtao'},
    'ssr': {'OPENGLCONTEXT_SSR': '1'},
    'ssgi': {'OPENGLCONTEXT_SSGI': '1'},
    'ao+ssr': {'OPENGLCONTEXT_AO': 'gtao', 'OPENGLCONTEXT_SSR': '1'},
    'ao+ssr+ssgi': {'OPENGLCONTEXT_AO': 'gtao', 'OPENGLCONTEXT_SSR': '1', 'OPENGLCONTEXT_SSGI': '1'},
    'taau-0.667+ao+ssr': {'OPENGLCONTEXT_TAA': 'taau', 'OPENGLCONTEXT_RENDER_SCALE': '0.667', 'OPENGLCONTEXT_AO': 'gtao', 'OPENGLCONTEXT_SSR': '1'},
}

#: The camera the pictures are drawn from: in the hall, looking down its length at the spheres and the polished floor.
EYE = (0.0, 1.6, 9.0)

#: Frames drawn before a picture is kept, for a mode that resolves over time.
SETTLE = 14


def hall(size, environment):
    children = LightingLab().children
    children.append(basenodes.Viewpoint(position=EYE, orientation=(1.0, 0.0, 0.0, -0.08)))
    return scene_context(children, size=size, environment=environment)


def picture(size, environment, frames=SETTLE):
    with hall(size, environment) as context:
        image = None
        for _frame in range(frames):
            image = drawn_image(context)
    return np.asarray(image)


def turned(yaw, pitch):
    """The orientation (axis, angle) of a turn by ``yaw`` and ``pitch`` radians from the viewpoint's own, which the platform composes with."""
    def about(axis, angle):
        c, s = np.cos(angle), np.sin(angle)
        x, y, z = axis
        return np.array([[c + x * x * (1 - c), x * y * (1 - c) - z * s, x * z * (1 - c) + y * s],
                         [y * x * (1 - c) + z * s, c + y * y * (1 - c), y * z * (1 - c) - x * s],
                         [z * x * (1 - c) - y * s, z * y * (1 - c) + x * s, c + z * z * (1 - c)]])
    matrix = about((0, 1, 0), yaw) @ about((1, 0, 0), pitch)
    angle = float(np.arccos(np.clip((np.trace(matrix) - 1) / 2, -1, 1)))
    axis = np.array([matrix[2, 1] - matrix[1, 2], matrix[0, 2] - matrix[2, 0], matrix[1, 0] - matrix[0, 1]])
    return tuple(axis / np.linalg.norm(axis)) + (angle,)


def supersampled(size, side=4):
    """The hall at ``size`` averaged over ``side`` by ``side`` sub-pixel turns of the camera: the same texture detail as a plain frame, with the edges and thin lines supersampled."""
    per_pixel = np.radians(45.0) / size[1]
    total = np.zeros((size[1], size[0], 3))
    with hall(size, {}) as context:
        for row in range(side):
            for column in range(side):
                shift = ((column + 0.5) / side - 0.5, (row + 0.5) / side - 0.5)
                context.platform.setOrientation(turned(-shift[0] * per_pixel, shift[1] * per_pixel))
                drawn_image(context)
                total += drawn_image(context)
    return np.clip(total / (side * side) + 0.5, 0, 255).astype(np.uint8)


def stills(out):
    os.makedirs(out, exist_ok=True)
    size = (1920, 1080)
    for name, environment in MODES.items():
        Image.fromarray(picture(size, environment)).save(os.path.join(out, '%s.png' % name))
        print('rendered', name, flush=True)
    Image.fromarray(supersampled(size)).save(os.path.join(out, 'reference.png'))
    print('rendered the 4 by 4 reference', flush=True)


def timing():
    from OpenGL import GL
    size = (3840, 2160)
    print('%-22s %9s %9s' % ('mode', 'median ms', 'p90 ms'))
    for name, environment in MODES.items():
        with hall(size, environment) as context:
            for _frame in range(12):
                context.OnDraw(force=1)
            GL.glFinish()
            times = []
            for _frame in range(60):
                start = time.perf_counter()
                context.OnDraw(force=1)
                GL.glFinish()
                times.append((time.perf_counter() - start) * 1000.0)
        print('%-22s %9.2f %9.2f' % (name, float(np.median(times)), float(np.percentile(times, 90))), flush=True)


def main(argv):
    if len(argv) > 1 and argv[1] == 'timing':
        timing()
    else:
        stills(argv[2] if len(argv) > 2 else '.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
