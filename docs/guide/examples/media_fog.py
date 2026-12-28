"""Draws a wall behind volumetric fog, reads ``fog.corrected`` back and compares it with the transfer equation.

The scene is a wall across the view, ``distance`` metres from the eye, in a ``Fog`` of constant extinction (``fog.enabled``).  Two walls
are drawn.  One gives its own light of 1 and reflects none, so what reaches the eye is the wall's light times the transmittance
``exp(-extinction * d)``.  The other gives and reflects none and the medium scatters an even light of ``ambient`` (the Fog's
``ambientIntensity``, with a white ``color``), so what reaches the eye is the medium's light ``ambient * (1 - exp(-extinction * d))``.  The
script draws a few frames, reads the middle of the target (linear light, before the tone curve), and prints both next to the closed form.

``software=False`` draws on the graphics card; ``--size`` and ``--frames`` set the window and the frames drawn.  A device that cannot run the fog
passes (``fogpasses.supported``) is reported and nothing is drawn.

Run it: ``python docs/guide/examples/media_fog.py``.
"""
from __future__ import annotations

import argparse
import math
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.debug.passlog import PassLog
from OpenGLContext.passes.device import debugtargets, fogpasses
from OpenGLContext.scenegraph.basenodes import Appearance, Box, NavigationInfo, Shape, Transform, Viewpoint
from OpenGLContext.scenegraph.fog import Fog
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context
from OpenGLContext.rendersettings import merged

__all__ = ['Seen', 'main', 'scene', 'seen', 'wall']

#: The wall is a box this thick, so its face is half of this nearer than its centre.
WALL_THICKNESS = 0.2


class Seen(NamedTuple):
    """What a wall shows through the medium: the light read from ``fog.corrected``, the closed form, the passes of the last frame and the targets.

    ``skipped`` says why nothing was drawn, where the device cannot run the fog.
    """

    measured: float
    expected: float
    passes: list[str]
    targets: list[str]
    skipped: Optional[str] = None


def wall(distance: float, emissive: tuple[float, float, float]) -> Transform:
    """A wall across the view whose centre is ``distance`` metres in front of the eye, giving the ``emissive`` light and reflecting none."""
    material = PhysicalMaterial(baseColor=(0.0, 0.0, 0.0), emissiveColor=emissive, metallic=0.0, roughness=1.0)
    return Transform(translation=(0.0, 0.0, -distance), children=[
        Shape(geometry=Box(size=(80.0, 80.0, WALL_THICKNESS)), appearance=Appearance(material=material))])


def scene(distance: float, extinction: float, ambient: float, lit_wall: bool) -> list[Any]:
    """The camera, a white medium of ``extinction`` (1/m) scattering an even light of ``ambient``, and a wall that gives light or is black."""
    medium = Fog(extinction=extinction, ambientIntensity=ambient, color=(1.0, 1.0, 1.0))
    return [Viewpoint(position=(0.0, 0.0, 0.0)), NavigationInfo(headlight=False), medium, wall(distance, (1.0, 1.0, 1.0) if lit_wall else (0.0, 0.0, 0.0))]


def seen(distance: float = 20.0, extinction: float = 0.05, ambient: float = 0.5, lit_wall: bool = True, size: int = 64, frames: int = 12,
         software: bool = True, **options: Any) -> Seen:
    """The middle of the ``fog.corrected`` target after ``frames`` frames, the closed form for it, and the frame's passes and targets.

    The closed form is ``exp(-extinction d)`` for a wall that gives light of 1 and ``ambient (1 - exp(-extinction d))`` for a black one,
    ``d`` being the distance to the wall's face.  The grid's history needs frames to settle: the cells weigh a frame 0.1 against the history.
    """
    nodes = scene(distance, extinction, 0.0 if lit_wall else ambient, lit_wall)
    with scene_context(nodes, size=(size, size), api='vulkan', software=software, ibl='off', toneMapping='none', colorSpace='linear', **merged({'fog': {'enabled': True}}, options)) as context:
        device = context.windowsystem.device
        reason = fogpasses.unsupported_reason(device)
        if reason is not None:
            return Seen(0.0, 0.0, [], [], reason)
        for _ in range(frames - 1):
            drawn_image(context)
        log = PassLog.attach(device)
        drawn_image(context)
        texels = np.asarray(debugtargets.read(context, 'fog.corrected'), dtype=np.float64)
        middle = texels[size * 7 // 16:size * 9 // 16, size * 7 // 16:size * 9 // 16, :3].mean()
        face = distance - WALL_THICKNESS / 2.0
        kept = math.exp(-extinction * face)
        expected = kept if lit_wall else ambient * (1.0 - kept)
        passes = [' '.join(str(part) for part in (record.kind, record.name, record.format) if part) for record in log.last_frame()]
        return Seen(float(middle), expected, passes, debugtargets.names(context))


def main(argv: Any = None) -> None:
    """Print the measured and the closed-form light of walls at three distances, and the passes of the last frame."""
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--size', type=int, default=64, help='window side in pixels')
    parser.add_argument('--frames', type=int, default=12, help='frames drawn before the target is read')
    parser.add_argument('--extinction', type=float, default=0.05, help='the medium\'s extinction in 1/m')
    parser.add_argument('--gpu', action='store_true', help='draw on the graphics card in place of the CPU rasteriser')
    arguments = parser.parse_args(argv)
    for lit_wall in (True, False):
        print('a wall that gives light of 1:' if lit_wall else 'a black wall in a medium that scatters an even light of 0.5:')
        for distance in (5.0, 10.0, 20.0):
            found = seen(distance, arguments.extinction, 0.5, lit_wall, arguments.size, arguments.frames, not arguments.gpu)
            if found.skipped:
                print('skipped:', found.skipped)
                return
            print('  %4.0f m: read %.4f, closed form %.4f' % (distance, found.measured, found.expected))
    print('targets:', ' '.join(found.targets))
    print('passes of the last frame:')
    for name in found.passes:
        print('  ' + name)


if __name__ == '__main__':
    main()
