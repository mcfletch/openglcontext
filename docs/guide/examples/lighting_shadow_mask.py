"""Traces the shadow of one directional light on a plate over a floor and reads it back from the ``shadow-mask`` target.

The camera looks straight down.  A square plate hangs 2 m over a floor and the sun shines along (-1, -1, 0), so the plate's
shadow falls on the floor to the left of the plate in the picture.  The frame is drawn with ``shadowing.method='rays'`` on a Vulkan
device with ray queries; the mask holds, for each pixel of the view, the share of the sun's light that reaches the surface the
pixel shows, in its red channel (the sun is the first light that casts).

A second function draws the same scene with a ring of point lights and lists the passes of the last frame in the order they were recorded, which shows the
tile lists, the prepass, the mask, the light selection, the sampled shadows with their four filter steps, and the lit pass.

Run it with ``python docs/guide/examples/lighting_shadow_mask.py [--size 128] [--lamps 12] [--hardware]``.
"""
from __future__ import annotations

import argparse
import math
from typing import Any, Optional

import numpy as np

SUN_DIRECTION = (-1.0, -1.0, 0.0)
PLATE_HEIGHT = 2.0
CAMERA_HEIGHT = 8.0


def ring_of_lamps(count: int, radius: float = 3.0, height: float = 3.0) -> list:
    """``count`` point lights that cast shadows, evenly spaced on a circle above the floor, each reaching 6 m."""
    from OpenGLContext.scenegraph.basenodes import PointLight

    turns = [2.0 * math.pi * number / count for number in range(count)]
    return [PointLight(location=(radius * math.cos(turn), height, radius * math.sin(turn)), intensity=0.5, shadows=True, radius=6.0) for turn in turns]


def scene() -> list:
    """The scene's nodes: the overhead camera, the sun, the floor and the plate."""
    from OpenGLContext.scenegraph.basenodes import Appearance, Box, DirectionalLight, NavigationInfo, Shape, Transform, Viewpoint
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

    material = Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.9))
    return [
        Viewpoint(position=(0.0, CAMERA_HEIGHT, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)),
        NavigationInfo(headlight=False),
        DirectionalLight(direction=SUN_DIRECTION, intensity=2.0),
        Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(12.0, 0.2, 12.0)), appearance=material)]),
        Transform(translation=(0.0, PLATE_HEIGHT, 0.0), children=[Shape(geometry=Box(size=(2.0, 0.2, 2.0)), appearance=material)]),
    ]


def trace_mask(size: int = 64, software: bool = True, frames: int = 3) -> Optional[tuple[np.ndarray, np.ndarray]]:
    """The frame's ``shadow-mask`` as a ``(size, size, 4)`` uint8 array and the picture, or None where the device has no ray queries."""
    from OpenGLContext.passes.device import debugtargets
    from OpenGLContext.testing.scenes import drawn_image, scene_context

    with scene_context(scene(), size=(size, size), api='vulkan', software=software, ibl='off', shadowing={'method': 'rays'}) as context:
        if not context.windowsystem.device.ray_queries:
            return None
        picture = drawn_image(context)
        for _ in range(frames - 1):
            picture = drawn_image(context)
        return np.asarray(debugtargets.read(context, 'shadow-mask')), picture


def pass_name(record: Any) -> str:
    """A line naming the pass ``record`` (:class:`~OpenGLContext.debug.passlog.PassRecord`)."""
    if record.program:
        return str(record.program)
    if record.kind == 'compute':
        return str(record.recorder)
    return 'render %s %dx%d, %d extra colour attachments' % (record.format, record.size[0], record.size[1], record.extra_colors)


def frame_passes(size: int = 64, software: bool = True, lamps: int = 12) -> Optional[list[str]]:
    """The passes of the last frame of the scene with ``lamps`` point lights added, or None without ray queries.

    A pass is named by its program (``file:entry``) where it has one.  Otherwise a render pass is named by its format, size and
    extra colour attachments, and a compute pass by the Python function that recorded it.
    """
    from OpenGLContext.debug.passlog import PassLog
    from OpenGLContext.testing.scenes import drawn_image, scene_context

    with scene_context(scene() + ring_of_lamps(lamps), size=(size, size), api='vulkan', software=software, ibl='off', shadowing={'method': 'rays'}) as context:
        device = context.windowsystem.device
        if not device.ray_queries:
            return None
        log = PassLog.attach(device)
        for _ in range(3):
            drawn_image(context)
        return [pass_name(each) for each in log.last_frame()]


def shadowed_share(mask: np.ndarray, channel: int = 0) -> float:
    """The share of the view's pixels the light of ``channel`` does not reach."""
    return float((mask[..., channel] < 128).mean())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--size', type=int, default=64, help='the side of the view in pixels')
    parser.add_argument('--lamps', type=int, default=12, help='the point lights of the second frame, whose passes are listed')
    parser.add_argument('--hardware', action='store_true', help='draw on the machine\'s GPU in place of the software rasteriser')
    options = parser.parse_args()
    found = trace_mask(options.size, software=not options.hardware)
    if found is None:
        print('this device has no ray queries')
        return
    mask, _picture = found
    columns = np.nonzero((mask[..., 0] < 128).any(axis=0))[0]
    print('shadow mask %dx%d, shadowed share of the view %.3f' % (mask.shape[1], mask.shape[0], shadowed_share(mask)))
    print('shadowed columns %d to %d of %d' % (columns.min(), columns.max(), mask.shape[1] - 1))
    print('passes of a frame with %d point lights:' % options.lamps)
    for name in frame_passes(options.size, not options.hardware, options.lamps) or []:
        print('  ' + name)


if __name__ == '__main__':
    main()
