"""Draws a polished floor with a bright box standing on it on a Vulkan context, with screen-space reflections or ambient occlusion on.

The script draws a few frames and reads back the passes' own targets (``reflections.corrected``, ``reflections.traced``,
``occlusion.occlusion``, ``occlusion.corrected``) through :mod:`OpenGLContext.passes.device.debugtargets`.  The options are those of the
context: ``reflections.method`` and ``occlusion.method`` ``screen`` here, ``rays`` where the
device has ray queries.  ``software=False`` draws on the graphics card.

Run it: ``python docs/guide/examples/reflections_floor.py``.
"""
from __future__ import annotations

import argparse
import math
from typing import Any

import numpy as np

from OpenGLContext.passes.device import debugtargets
from OpenGLContext.scenegraph.basenodes import Appearance, Box, NavigationInfo, Shape, Transform, Viewpoint
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context

__all__ = ['FLOOR_ROUGHNESS', 'drawn_targets', 'main', 'scene']

#: The floor's roughness: low enough for a sharp reflection, below ``reflections.maxRoughness``' default of 0.6.
FLOOR_ROUGHNESS = 0.05


def scene(roughness: float = FLOOR_ROUGHNESS) -> list[Any]:
    """A metal floor and an orange emissive box standing on it, seen from 4 m back and 1.2 m up."""
    steel = Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.9, 0.92), metallic=1.0, roughness=roughness))
    lamp = Appearance(material=PhysicalMaterial(baseColor=(0.0, 0.0, 0.0), metallic=0.0, roughness=1.0,
                                                emissiveColor=(1.0, 0.35, 0.05), emissiveStrength=4.0))
    return [
        Viewpoint(position=(0.0, 1.2, 4.0), orientation=(1.0, 0.0, 0.0, -math.radians(14.0))),
        NavigationInfo(headlight=False),
        Transform(translation=(0.0, -0.1, -2.0), children=[Shape(geometry=Box(size=(12.0, 0.2, 12.0)), appearance=steel)]),
        Transform(translation=(0.0, 0.5, -2.5), children=[Shape(geometry=Box(size=(1.0, 1.0, 1.0)), appearance=lamp)]),
    ]


def drawn_targets(names: tuple[str, ...], size: tuple[int, int] = (64, 64), frames: int = 5, software: bool = True,
                  **options: Any) -> dict[str, np.ndarray]:
    """The targets ``names`` after ``frames`` frames of the scene on an ``api='vulkan'`` context with ``options`` on.

    A reflection trace reads the frame before, so ``frames`` is at least 2 for any screen-space reflection.  ``software`` selects the CPU rasteriser.
    Each target is a ``(height, width, channels)`` float array: 8-bit formats are scaled to 0 to 1, float formats are linear light.
    """
    roughness = float(options.pop('roughness', FLOOR_ROUGHNESS))
    found: dict[str, np.ndarray] = {}
    with scene_context(scene(roughness), size=size, api='vulkan', software=software, ibl='analytic', **options) as context:
        for _ in range(frames):
            drawn_image(context)
        for name in names:
            texels = debugtargets.read(context, name)
            found[name] = np.asarray(texels, dtype=np.float32) / (255.0 if texels.dtype == np.uint8 else 1.0)
    return found


def redness(picture: np.ndarray) -> float:
    """The mean of red minus blue over the lower half of ``picture`` (0 to 1), in levels of 255, which the lamp's reflection in the floor raises."""
    lower = picture[picture.shape[0] // 2:]
    return 255.0 * float((lower[..., 0] - lower[..., 2]).mean())


def main(argv: list[str] | None = None) -> None:
    """Draw the scene with and without screen-space reflections, then with ambient occlusion, and print what the targets hold."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--size', type=int, default=64, help='the window is size by size pixels')
    parser.add_argument('--frames', type=int, default=5, help='frames drawn before the targets are read')
    parser.add_argument('--gpu', action='store_true', help='draw on the graphics card instead of the CPU rasteriser')
    parser.add_argument('--roughness', type=float, default=FLOOR_ROUGHNESS, help='the floor\'s roughness')
    options = parser.parse_args(argv)
    size = (options.size, options.size)
    plain = drawn_targets(('output',), size, options.frames, not options.gpu, roughness=options.roughness)
    traced = drawn_targets(('output', 'reflections.corrected', 'reflections.traced'), size, options.frames, not options.gpu,
                           roughness=options.roughness, reflections={'method': 'screen'})
    print('floor redness without reflections: %.2f' % redness(plain['output']))
    print('floor redness with screen-space reflections: %.2f' % redness(traced['output']))
    coverage = traced['reflections.traced'][..., 3]
    print('share of half-size rays that hit: %.3f' % float((coverage > 0.5).mean()))
    occluded = drawn_targets(('occlusion.occlusion',), size, options.frames, not options.gpu, roughness=options.roughness, occlusion={'method': 'screen'})
    visibility = occluded['occlusion.occlusion'][..., 3]
    print('visibility of the floor, least and greatest: %.2f %.2f' % (float(visibility.min()), float(visibility.max())))


if __name__ == '__main__':
    main()
