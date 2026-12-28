"""Draws a tiny scene at half size on a Vulkan context, resolves it to the window's size and prints the sizes of what the frame left.

The scene is a sphere and a box on a wall, lit by one directional light.  With ``temporalAA='taau'`` and ``renderScale=0.5`` the colour
and depth passes draw at half the window's width and height, into the target the debug target ``scene`` reads, and the resolve writes the
window's size, which is the target ``temporal.history``.  ``draw`` draws until the context needs no more frames
(``Context.framesToConverge``), which is the number of frames the history takes to fill, and returns the sizes, the count of wanted
frames after each frame, and the picture.

``scene`` and ``scene-depth`` are read only where ``OPENGLCONTEXT_DEBUG_TARGETS=1``; ``draw`` sets it for its context.

Run it: ``python docs/guide/examples/temporal_upscale.py`` (add ``--hardware`` for the GPU, ``--size 256 256`` for a larger window,
``--scale 0.667`` for another render scale)
"""
from __future__ import annotations

import argparse
import dataclasses
from typing import Any, Optional

import numpy as np

from OpenGLContext.passes import temporalaa
from OpenGLContext.passes.device import debugtargets
from OpenGLContext.scenegraph.basenodes import (
    Appearance, Box, DirectionalLight, NavigationInfo, Shape, Sphere, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context


@dataclasses.dataclass
class Capture:
    """What the last frame of :func:`draw` left."""

    #: The window's size, ``(width, height)``.
    output_size: tuple[int, int]
    #: The size of the debug target ``scene``: what the colour passes drew at.
    scene_size: tuple[int, int]
    #: The size of the debug target ``temporal.history``: what the resolve wrote.
    history_size: tuple[int, int]
    #: ``Context.framesToConverge()`` after each frame drawn.
    wanted: list[int]
    #: The names of the debug targets of the last frame.
    targets: list[str]
    #: The window's picture of the last frame, ``(height, width, 3)`` uint8.
    image: np.ndarray
    #: The history of the last frame, ``(height, width, 4)`` float.
    history: np.ndarray


def scene() -> list[Any]:
    """The scene's nodes: a sphere and a box in front of a wall."""
    stone = Appearance(material=PhysicalMaterial(baseColor=(0.7, 0.7, 0.7), metallic=0.0, roughness=0.8))
    red = Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.2, 0.15), metallic=0.0, roughness=0.5))
    return [
        Viewpoint(position=(0.0, 0.0, 6.0)),
        NavigationInfo(headlight=False),
        DirectionalLight(direction=(-0.4, -0.6, -1.0), intensity=2.5),
        Transform(translation=(0.0, 0.0, -3.0), children=[Shape(geometry=Box(size=(14.0, 14.0, 0.2)), appearance=stone)]),
        Shape(geometry=Sphere(radius=1.0), appearance=stone),
        Transform(translation=(2.0, -1.5, 1.5), children=[Shape(geometry=Box(size=(0.8, 0.8, 0.8)), appearance=red)]),
    ]


def draw(size: tuple[int, int] = (64, 64), software: bool = True, scale: float = 0.5, limit: int = 80) -> Capture:
    """Draw :func:`scene` at ``size`` with ``temporalAA='taau'`` and ``renderScale=scale`` until the context needs no more frames.

    Raises :class:`AssertionError` where ``limit`` frames did not settle it.  ``software`` asks for the CPU rasteriser.
    """
    with scene_context(scene(), size=size, api='vulkan', software=software, ibl='off', quality={'temporalAA': 'taau', 'renderScale': scale},
                       environment={'OPENGLCONTEXT_DEBUG_TARGETS': '1'}) as context:
        wanted: list[int] = []
        image: Optional[np.ndarray] = None
        for _ in range(limit):
            image = drawn_image(context)
            wanted.append(int(context.framesToConverge()))
            if wanted[-1] == 0:
                break
        else:
            raise AssertionError('the context still wanted %d frames after %d' % (wanted[-1], limit))
        assert image is not None
        found = debugtargets.names(context)
        scene_target = debugtargets.read(context, 'scene')
        history = debugtargets.read(context, 'temporal.history')
        return Capture(
            output_size=(size[0], size[1]), scene_size=(scene_target.shape[1], scene_target.shape[0]),
            history_size=(history.shape[1], history.shape[0]), wanted=wanted, targets=found, image=image, history=history)


def main(argv: Optional[list[str]] = None) -> None:
    """Draw the scene and print the sizes of the window, the scene target and the history."""
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--size', type=int, nargs=2, default=(64, 64), metavar=('WIDTH', 'HEIGHT'))
    parser.add_argument('--scale', type=float, default=0.5, help='renderScale, from %.1f to 1.0' % temporalaa.MIN_SCALE)
    parser.add_argument('--hardware', action='store_true', help='draw on the GPU in place of the CPU rasteriser')
    arguments = parser.parse_args(argv)
    result = draw(tuple(arguments.size), software=not arguments.hardware, scale=arguments.scale)
    plan = temporalaa.TemporalPlan('taau', arguments.scale)
    print('window %dx%d, scene target %dx%d, history %dx%d' % (*result.output_size, *result.scene_size, *result.history_size))
    print('frames drawn: %d; frames still wanted after the first: %d' % (len(result.wanted), result.wanted[0]))
    print('jitter cycle %d offsets, history of %d frames, texture mip bias %.2f' % (plan.jitter.phases, plan.accumulation, plan.mip_bias))
    print('targets: %s' % ', '.join(result.targets))


if __name__ == '__main__':
    main()
