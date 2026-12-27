"""Draws a small room with the traced bounce light (``gi.method='rays'``) on a Vulkan device with ray queries.

The room has a white floor, a red wall at the left that a sun lights, and a white wall at the back that the sun only grazes. The script
draws a few frames, prints how many frames the bounce light still needs (``Context.framesToConverge``), the targets the pass wrote
(``webgpudebug.names``) and the mean colour of the back wall with the bounce light off and on. The back wall receives light from
the lit floor and the lit red wall through the bounce light alone, so it takes red with the option on.

``software=False`` draws on the graphics card; ``--size`` and ``--frames`` set the window and the frames drawn. A device without ray
queries is reported and nothing is drawn.

Run it: ``python docs/guide/examples/gi_room.py``.
"""
from __future__ import annotations

import argparse
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.passes import webgpudebug, webgpurayreflections
from OpenGLContext.scenegraph.basenodes import (
    Appearance, Box, DirectionalLight, NavigationInfo, Shape, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context
from OpenGLContext.rendersettings import merged

__all__ = ['Drawn', 'draw', 'main', 'room']

WHITE = (0.8, 0.8, 0.8)
RED = (0.8, 0.05, 0.05)
#: The most frames the scene is given to be built before the frames that are measured.
BUILD_LIMIT = 300


class Drawn(NamedTuple):
    """What a drawn room holds: the frames the bounce light still needs, the targets of the pass and the picture.

    ``skipped`` says why nothing was drawn, where the device has no ray queries.
    """

    converging: int
    targets: list[str]
    picture: np.ndarray
    skipped: Optional[str] = None


def block(at: tuple[float, float, float], size: tuple[float, float, float], colour: tuple[float, float, float]) -> Transform:
    """A box of the diffuse ``colour``, ``size`` metres across, centred on ``at``."""
    material = Appearance(material=PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=0.9))
    return Transform(translation=at, children=[Shape(geometry=Box(size=size), appearance=material)])


def room() -> list[Any]:
    """The floor, the red wall, the back wall and the sun; the camera stands on the floor's open side and looks at the back wall."""
    return [
        Viewpoint(position=(0.0, 1.5, 3.0), orientation=(0.0, 1.0, 0.0, 0.0), fieldOfView=1.4),
        NavigationInfo(headlight=False),
        DirectionalLight(direction=(-1.0, -0.45, 0.0), intensity=3.0),
        block((0.0, -0.1, 0.0), (12.0, 0.2, 12.0), WHITE),
        block((-2.1, 2.0, 0.0), (0.2, 4.0, 12.0), RED),
        block((0.0, 2.0, -2.1), (12.0, 4.0, 0.2), WHITE),
    ]


def draw(size: int = 64, frames: int = 6, software: bool = True, **options: Any) -> Drawn:
    """The frames the context needs, the pass's targets and the last picture of the room drawn with ``options``.

    Frames are drawn until the context has made its shapes and the ray scene, and ``frames`` more after that.  A device without ray
    queries draws nothing and answers ``skipped`` with the reason.
    """
    with scene_context(room(), size=(size, size), api='vulkan', software=software, ibl='off', **merged({'shadowing': {'method': 'rays'}}, options)) as context:
        device = context.windowsystem.device
        if not webgpurayreflections.supported(device):
            return Drawn(0, [], np.zeros((size, size, 3), np.uint8), '%s has no ray queries and a table of enough textures' % (device.description,))
        picture = drawn_image(context)
        for _ in range(BUILD_LIMIT):
            if not context.shapesPreparing():
                break
            picture = drawn_image(context)
        for _ in range(frames):
            picture = drawn_image(context)
        return Drawn(int(context.framesToConverge()), webgpudebug.names(context), picture)


def back_wall(picture: np.ndarray) -> np.ndarray:
    """The mean colour of the middle of the back wall, above the floor, in 8-bit levels."""
    height, width = picture.shape[:2]
    return np.asarray(picture[height // 5:height // 2, width // 3:width * 2 // 3], dtype=np.float64).mean(axis=(0, 1))


def main(argv: Any = None) -> None:
    """Draw the room without and with the bounce light and print what the pass wrote."""
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--size', type=int, default=64, help='window side in pixels')
    parser.add_argument('--frames', type=int, default=6, help='frames drawn after the scene is built')
    parser.add_argument('--gpu', action='store_true', help='draw on the graphics card in place of the CPU rasteriser')
    arguments = parser.parse_args(argv)
    plain = draw(arguments.size, arguments.frames, not arguments.gpu, gi={'method': 'off'})
    traced = draw(arguments.size, arguments.frames, not arguments.gpu, gi={'method': 'rays', 'far': 0.0})
    if plain.skipped or traced.skipped:
        print('skipped:', plain.skipped or traced.skipped)
        return
    print('converging: %d frames still wanted with traced bounce light, %d without' % (traced.converging, plain.converging))
    print('targets with traced bounce light:', ' '.join(name for name in traced.targets if name.startswith('ray-gi.')))
    print('back wall, off: R %.1f G %.1f B %.1f' % tuple(back_wall(plain.picture)))
    print('back wall, on:  R %.1f G %.1f B %.1f' % tuple(back_wall(traced.picture)))


if __name__ == '__main__':
    main()
