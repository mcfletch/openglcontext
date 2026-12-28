"""Draws a tiny scene on a Vulkan context and prints what the last frame left in its depth, G-buffer normal and motion targets.

The scene is a sphere and a small box in front of a wall, seen from the front.  The box slides sideways a little each frame, so the motion pass
draws it and nothing else.  ``draw`` returns what ``OpenGLContext.passes.device.debugtargets`` reads back: the passes of the last frame, the normals
decoded from their octahedral codes, the depth the prepass wrote and the motion texture.

With ``rays`` (the default) the frame traces its shadows and occlusion; without it the frame asks for ``occlusion.method='screen'`` alone.  Either
way it has a depth prepass and a lit pass that writes the G-buffer as it shades.  With ``rays`` and ``prepass`` both off (``depthPrepass``) the
G-buffer is a pass of its own after the colour passes.

Run it: ``python docs/guide/examples/geometry_gbuffer.py`` (add ``--hardware`` for the GPU, ``--size 256 256`` for a larger frame)
"""
from __future__ import annotations

import argparse
import dataclasses
from typing import Any, Optional

import numpy as np

from OpenGLContext.debug.passlog import PassLog
from OpenGLContext.passes import normalcoding, renderpass
from OpenGLContext.passes.device import debugtargets
from OpenGLContext.scenegraph.basenodes import (
    Appearance, Box, DirectionalLight, NavigationInfo, Shape, Sphere, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context
from OpenGLContext.rendersettings import merged


class NoRayQueries(RuntimeError):
    """The device has no ray queries, which a frame with traced shadows needs."""


@dataclasses.dataclass
class Capture:
    """What the last frame of :func:`draw` left."""

    #: ``(program or recorder, size, format, colour attachments beyond the first, has depth)`` of each pass of the last frame, in order.
    passes: list[tuple[str, Optional[tuple[int, int]], str, int, bool]]
    #: The names of the debug targets the frame left.
    targets: list[str]
    #: The view-space unit normal of each pixel, ``(height, width, 3)``, decoded from the octahedral codes; zero where no lit surface was drawn.
    normals: np.ndarray
    #: The surface class of each pixel: 0 for none, 1 for a lit surface.
    surface_class: np.ndarray
    #: The depth of the scene target, 0 at the near plane and 1 at the far plane, ``(height, width)``.
    depth: np.ndarray
    #: The motion texture, ``(height, width, 4)``: the shift in normalised device coordinates, 0, and 1 where a draw wrote it; None where the frame has none.
    motion: Optional[np.ndarray]


def scene() -> tuple[list[Any], Transform]:
    """The scene's nodes and the transform of the box that moves."""
    stone = Appearance(material=PhysicalMaterial(baseColor=(0.7, 0.7, 0.7), metallic=0.0, roughness=0.8))
    red = Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.2, 0.15), metallic=0.0, roughness=0.5))
    mover = Transform(translation=(2.0, -1.5, 1.5), children=[Shape(geometry=Box(size=(0.8, 0.8, 0.8)), appearance=red)])
    nodes = [
        Viewpoint(position=(0.0, 0.0, 6.0)),
        NavigationInfo(headlight=False),
        DirectionalLight(direction=(-0.4, -0.6, -1.0), intensity=2.5),
        Transform(translation=(0.0, 0.0, -3.0), children=[Shape(geometry=Box(size=(14.0, 14.0, 0.2)), appearance=stone)]),
        Shape(geometry=Sphere(radius=1.0), appearance=stone),
        mover,
    ]
    return nodes, mover


def draw(size: tuple[int, int] = (64, 64), software: bool = True, rays: bool = True, prepass: bool = True, frames: int = 5,
         step: float = 0.15) -> Capture:
    """Draw ``frames`` frames of :func:`scene` at ``size`` on a Vulkan context and read the last frame's targets.

    The frame is drawn at half ``size`` and resolved up to it (``temporalAA='taau'``, which the scene-depth and motion targets need).  The box
    moves ``step`` metres along x before each frame.  ``software`` asks for the CPU rasteriser; ``rays`` turns on traced shadows and occlusion;
    ``prepass`` is the context's ``depthPrepass``, which a traced frame draws whatever it says.
    """
    nodes, mover = scene()
    options: dict[str, Any] = dict(occlusion={'method': 'rays'}, shadowing={'method': 'rays'}) if rays else dict(occlusion={'method': 'screen'})
    options['drawing'] = {'depthPrepass': 'cutouts' if prepass else 'off'}
    with scene_context(nodes, size=size, api='vulkan', software=software, ibl='off',
                       environment={'OPENGLCONTEXT_DEBUG_TARGETS': '1'}, **merged({'quality': {'temporalAA': 'taau', 'renderScale': 0.5}}, options)) as context:
        device = context.windowsystem.device
        if rays and not device.ray_queries:
            raise NoRayQueries('%s offers no ray queries; run with --no-rays' % (device.description,))
        log = PassLog.attach(device)
        x = mover.translation[0]
        for _ in range(frames):
            x -= step
            mover.translation = (x, -1.5, 1.5)
            drawn_image(context)
        found = debugtargets.names(context)
        codes = debugtargets.read(context, 'gbuffer.normal')[..., :2].astype(np.float64)
        shape = codes.shape[:2]
        normals = normalcoding.decode(codes.reshape(-1, 2)).reshape(shape + (3,))
        surface_class = np.rint(debugtargets.read(context, 'gbuffer.surface')[..., 2] * 255.0).astype(np.int64)
        normals[surface_class == 0] = 0.0
        return Capture(
            passes=[(each.name, each.size, each.format, each.extra_colors, each.depth) for each in log.last_frame()],
            targets=found, normals=normals, surface_class=surface_class,
            depth=debugtargets.read(context, 'scene-depth')[..., 0],
            motion=debugtargets.read(context, 'motion') if 'motion' in found else None)


def draw_counts(count: int = 64, instanced: bool = True, size: tuple[int, int] = (64, 64), software: bool = True) -> dict[str, int]:
    """The shapes, draws and instance groups the pass counts for a grid of ``count`` boxes of one size, with instancing on or off.

    The boxes share a mesh and a material, so with instancing on the pass collapses them into one instanced draw; with it off each is a draw.
    """
    material = Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.9))
    side = int(np.ceil(np.sqrt(count)))
    boxes = [Transform(translation=(-0.5 * side + i % side, -0.5 * side + i // side, 0.0),
                       children=[Shape(geometry=Box(size=(0.5, 0.5, 0.5)), appearance=material)]) for i in range(count)]
    nodes = [Viewpoint(position=(0.0, 0.0, 1.5 * side)), NavigationInfo(headlight=False),
             DirectionalLight(direction=(-0.4, -0.6, -1.0), intensity=2.0), *boxes]
    with scene_context(nodes, size=size, api='vulkan', software=software, instancing=instanced) as context:
        for _ in range(8):
            drawn_image(context)
        stats = renderpass.device_pass(context).stats
        return {'shapes': stats.shapes, 'draws': stats.draws, 'instance groups': stats.instanceGroups, 'instances': stats.instances}


def main(argv: Optional[list[str]] = None) -> None:
    """Draw the scene and print the passes and what the targets hold."""
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--size', type=int, nargs=2, default=(64, 64), metavar=('WIDTH', 'HEIGHT'))
    parser.add_argument('--hardware', action='store_true', help='draw on the GPU in place of the CPU rasteriser')
    parser.add_argument('--no-rays', action='store_true', help='draw without traced shadows, with ambient occlusion from the screen')
    parser.add_argument('--no-prepass', action='store_true', help='with --no-rays, draw no depth prepass: the G-buffer is a pass of its own')
    parser.add_argument('--counts', action='store_true', help='print the draws of a grid of boxes with instancing on and off, and stop')
    arguments = parser.parse_args(argv)
    if arguments.counts:
        for instanced in (True, False):
            print('instancing %-5s %s' % (instanced, draw_counts(instanced=instanced, software=not arguments.hardware)))
        return
    result = draw(tuple(arguments.size), software=not arguments.hardware, rays=not arguments.no_rays, prepass=not arguments.no_prepass)
    for number, (name, size, format, extra, depth) in enumerate(result.passes, 1):
        print('%2d %-34s %-12s %-14s extra colours %d%s' % (number, name, size, format, extra, ', depth' if depth else ''))
    height, width = result.depth.shape
    centre = (height // 2, width // 2)
    corner = (2, 2)
    print('depth: sphere centre %.5f, wall %.5f' % (result.depth[centre], result.depth[corner]))
    print('normal at the sphere centre: %s' % np.round(result.normals[centre], 3))
    left = (centre[0], centre[1] - max(2, width // 6))
    print('normal left of the centre: %s' % np.round(result.normals[left], 3))
    if result.motion is not None:
        print('pixels the motion pass wrote: %d' % int((result.motion[..., 3] > 0.5).sum()))


if __name__ == '__main__':
    main()
