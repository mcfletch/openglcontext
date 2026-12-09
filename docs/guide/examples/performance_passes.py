"""Lists the passes of one frame of a small scene with a ``PassLog`` attached to a Vulkan device.

The scene is a floor and a plate under a directional light, seen from above.  The context draws it with traced shadows, traced
ambient occlusion, ``temporalAA='taau'`` at half the render scale and ``bloom``, so the frame records the prepass, the shadow mask, the
lit pass, the occlusion passes, the temporal resolve and the bloom, in the order the pass records them.

:func:`frame_passes` returns the log's records of the last frame that drew the view, and :func:`table` formats them one to a line:
the index, the kind, the program or recorder name, the size and format of the first target and its attachments.

Run it with ``python docs/guide/examples/performance_passes.py [--size 64] [--gpu]``.
"""
from __future__ import annotations

import argparse
import math
from typing import Any, Optional

__all__ = ['OPTIONS', 'frame_passes', 'main', 'scene', 'table']

#: The ``ContextDefinition`` fields that give the small scene a shadow mask, a temporal resolve, an occlusion pass and a bloom.
OPTIONS: dict[str, Any] = {
    'ibl': 'off', 'rayTracedShadows': True, 'rayTracedOcclusion': True, 'ambientOcclusion': 'gtao',
    'temporalAA': 'taau', 'renderScale': 0.5, 'bloom': True,
}


def scene() -> list[Any]:
    """The nodes: a camera 8 m above a floor, a sun at a slant and a plate 2 m over the floor that shades part of it."""
    from OpenGLContext.scenegraph.basenodes import Appearance, Box, DirectionalLight, NavigationInfo, Shape, Transform, Viewpoint
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

    material = Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.9))
    return [
        Viewpoint(position=(0.0, 8.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)),
        NavigationInfo(headlight=False),
        DirectionalLight(direction=(-1.0, -1.0, 0.0), intensity=2.0),
        Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(12.0, 0.2, 12.0)), appearance=material)]),
        Transform(translation=(0.0, 2.0, 0.0), children=[Shape(geometry=Box(size=(2.0, 0.2, 2.0)), appearance=material)]),
    ]


def frame_passes(size: int = 64, software: bool = True, frames: int = 4, **options: Any) -> Optional[list[Any]]:
    """The :class:`~OpenGLContext.debug.passlog.PassRecord` of each pass of the last of ``frames`` frames of :func:`scene`.

    ``options`` are ``ContextDefinition`` fields that replace those of :data:`OPTIONS`.  ``software`` draws on the CPU rasteriser.
    The answer is None where the device offers no ray queries, which the traced options need.
    """
    from OpenGLContext.debug.passlog import PassLog
    from OpenGLContext.testing.scenes import drawn_image, scene_context

    with scene_context(scene(), size=(size, size), api='vulkan', software=software, **{**OPTIONS, **options}) as context:
        device = context.windowsystem.device
        if not device.ray_queries:
            return None
        log = PassLog.attach(device)
        for _ in range(frames):
            drawn_image(context)
        return log.frame_with(5)


def table(records: list[Any]) -> list[str]:
    """One line for each record: its place in the frame, its kind, its name, and the size and format of its first target."""
    lines = []
    for index, each in enumerate(records):
        target = '%dx%d %s' % (*each.size, each.format) if each.size else '-'
        extra = ' +%d' % each.extra_colors if each.extra_colors else ''
        lines.append('%2d %-7s %-40s %s%s%s%s' % (index, each.kind, each.name, target, extra, ' depth' if each.depth else '',
                                                  ' clear' if each.clears else ''))
    return lines


def main(argv: Optional[list[str]] = None) -> None:
    """Draw the scene and print the passes of its frame."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--size', type=int, default=64, help='the window is size by size pixels')
    parser.add_argument('--gpu', action='store_true', help='draw on the graphics card in place of the CPU rasteriser')
    options = parser.parse_args(argv)
    records = frame_passes(options.size, not options.gpu)
    if records is None:
        print('this device offers no ray queries')
        return
    print('\n'.join(table(records)))
    print('%d passes' % len(records))


if __name__ == '__main__':
    main()
