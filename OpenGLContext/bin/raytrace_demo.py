"""oglc-raytrace: a scene drawn by Vulkan ray tracing, written to a picture.

With no file it draws a floor with a gold sphere, a polished steel sphere, a
copper cube and a red cylinder under a sun and a warm lamp: traced shadows, and
mirror reflections on the metals.  Given a glTF, GLB, VRML97 or X3D file it
draws that instead, from the file's viewpoint, or one fitted to the model.

    oglc-raytrace -o metals.png
    oglc-raytrace model.glb --size 1920x1080 -o model.png

It needs a Vulkan 1.3 device with ray tracing; lavapipe has it, as do current
AMD, Intel and NVIDIA drivers.  See docs/vulkan.rst.
"""
from __future__ import annotations

import argparse
import math
import sys
import time
from typing import Any, Optional

from PIL import Image

from OpenGLContext.context import Context
from OpenGLContext.render.device import APIUnavailable
from OpenGLContext.scenegraph.basenodes import (
    Appearance, Background, Box, Cylinder, DirectionalLight, NavigationInfo, PointLight, Shape, Sphere, Transform,
    Viewpoint, sceneGraph,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.windowsystem.vulkan import VulkanWindowSystem

__all__ = ['framed', 'main', 'showcase']


def _surface(base: tuple[float, float, float], metallic: float, roughness: float) -> Any:
    return Appearance(material=PhysicalMaterial(baseColor=base, metallic=metallic, roughness=roughness))


def _placed(position: tuple[float, float, float], geometry: Any, appearance: Any,
            rotation: tuple[float, float, float, float] = (0.0, 1.0, 0.0, 0.0)) -> Any:
    return Transform(translation=position, rotation=rotation,
                     children=[Shape(geometry=geometry, appearance=appearance)])


def showcase() -> Any:
    """The demonstration scene: metals and a dielectric on a floor, under a sun and a lamp."""
    tilt = -math.atan2(2.6, 8.0)
    return sceneGraph(children=[
        Viewpoint(position=(0.0, 2.6, 8.0), orientation=(1.0, 0.0, 0.0, tilt), fieldOfView=0.75),
        NavigationInfo(headlight=False),
        Background(skyColor=[(0.35, 0.5, 0.75)]),
        DirectionalLight(direction=(-0.5, -1.0, -0.35), color=(1.0, 0.96, 0.9), intensity=2.2),
        PointLight(location=(-3.0, 2.5, 2.0), color=(1.0, 0.6, 0.3), intensity=9.0, attenuation=(0.0, 0.0, 1.0),
                   radius=40.0),
        _placed((0.0, -0.25, 0.0), Box(size=(16.0, 0.5, 12.0)), _surface((0.22, 0.2, 0.19), 0.6, 0.25)),
        _placed((-2.2, 1.0, -0.4), Sphere(radius=1.0), _surface((1.0, 0.71, 0.29), 1.0, 0.12)),
        _placed((0.2, 1.0, -1.6), Sphere(radius=1.0), _surface((0.75, 0.77, 0.8), 1.0, 0.02)),
        _placed((2.4, 0.75, 0.0), Box(size=(1.5, 1.5, 1.5)), _surface((0.95, 0.48, 0.33), 1.0, 0.3),
                rotation=(0.0, 1.0, 0.0, 0.6)),
        _placed((0.4, 0.55, 1.2), Cylinder(radius=0.45, height=1.1), _surface((0.5, 0.03, 0.02), 0.0, 0.35)),
    ])


def framed(loaded: Any) -> Any:
    """The scenegraph of a load result, with a viewpoint fitted to it where it is a model with a known extent."""
    graph = getattr(loaded, 'sceneGraph', loaded)
    radius = getattr(loaded, 'radius', None)
    if radius is None or getattr(loaded, 'cameras', None):
        return graph
    centre = [float(value) for value in loaded.center]
    distance = float(radius) / math.sin(0.75 / 2.0)
    return sceneGraph(children=[
        Viewpoint(position=(centre[0], centre[1], centre[2] + distance), fieldOfView=0.75),
        NavigationInfo(headlight=False),
        Background(skyColor=[(0.35, 0.5, 0.75)]),
        DirectionalLight(direction=(-0.4, -0.8, -0.6), intensity=2.5),
        DirectionalLight(direction=(0.7, -0.2, -0.5), intensity=0.8),
        graph,
    ])


def _size(text: str) -> tuple[int, int]:
    try:
        width, height = [int(part) for part in text.lower().split('x')]
    except ValueError:
        raise argparse.ArgumentTypeError('a size is WIDTHxHEIGHT, not %r' % (text,)) from None
    if width < 1 or height < 1:
        raise argparse.ArgumentTypeError('a size is 1x1 or more, not %r' % (text,))
    return width, height


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog='oglc-raytrace', description=(__doc__ or '').split('\n')[0],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('source', nargs='?', help='a glTF, GLB, VRML97 or X3D file; the demonstration scene without')
    parser.add_argument('-o', '--output', default='raytrace.png', help='the picture written (default %(default)s)')
    parser.add_argument('--size', type=_size, default=(1280, 720), help='WIDTHxHEIGHT (default 1280x720)')
    parser.add_argument('--bounces', type=int, default=3, help='mirror reflections followed (default %(default)s)')
    options = parser.parse_args(argv)
    if options.bounces < 0:
        parser.error('--bounces is 0 or more')
    try:
        context = Context(api='vulkan', size=options.size, rayTracing=True)
    except APIUnavailable as err:
        print('oglc-raytrace: %s' % (err,), file=sys.stderr)
        return 1
    try:
        if options.source:
            context.sg = framed(context.sceneLoader.load_now(options.source).result)
        else:
            context.sg = showcase()
        drawing = context.backend.drawing_pass(context)
        assert drawing is not None, 'a Vulkan context has a pass'
        drawing.bounces = options.bounces
        started = time.perf_counter()
        context.OnDraw(force=1)
        first = time.perf_counter() - started
        started = time.perf_counter()
        context.OnDraw(force=1)
        repeat = time.perf_counter() - started
        system = context.windowsystem
        assert isinstance(system, VulkanWindowSystem), "api='vulkan' opens the Vulkan window system"
        picture = system.readFrame()
        device = system.liveDevice()
        triangles = sum(len(each.mesh.indices) for each in drawing.instances)
        print('%s: %d instances, %d triangles, %d lights' % (
            device.description if device else 'no device', len(drawing.instances), triangles, len(drawing.lights)))
        print('first frame %.0f ms (building the scene), the next %.0f ms' % (first * 1000, repeat * 1000))
    except APIUnavailable as err:
        print('oglc-raytrace: %s' % (err,), file=sys.stderr)
        return 1
    finally:
        context.releaseWindow()
    Image.fromarray(picture).save(options.output)
    print('wrote %s' % (options.output,))
    return 0


if __name__ == '__main__':
    sys.exit(main())
