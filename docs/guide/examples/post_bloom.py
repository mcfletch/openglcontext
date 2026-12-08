"""A very bright emissive box on a dark floor, drawn by a Vulkan context with ``bloom`` on and off, with the bloom's targets read back.

The box's emissive colour times ``emissiveStrength`` is 30 in the red channel, 24 in green and 15 in blue: linear radiance far above the 1.0
of white.  With ``bloom`` on the frame is drawn as RGBA16F linear light (the chain's scene target), the bright pass and the blur make the glow
at half the output size (``bloom.glow``), and the composite adds the glow to the scene, applies the tone curve and writes the window's colour
(``output``).  With ``bloom`` off the lit shader applies the curve itself and the box clips to white at its own edge.

:func:`drawn` returns the targets of one frame.  The scene target is not among them: it is readable only for a frame drawn into the temporal
resolve's target (``temporalAA`` on, ``OPENGLCONTEXT_DEBUG_TARGETS=1``).  :func:`spill` is the share of the pixels outside the box that the glow lights.

Run it with ``python docs/guide/examples/post_bloom.py [--size 64] [--gpu]``.
"""
from __future__ import annotations

import argparse
import math
from typing import Any, Optional

import numpy as np

__all__ = ['BOX_HALF', 'EMISSIVE_STRENGTH', 'box_mask', 'drawn', 'frame_passes', 'main', 'scene', 'spill']

#: Half the box's side, in metres.  The camera is 6 m from it, so the box covers about a seventh of the view across.
BOX_HALF = 0.4
#: The multiplier on the box's emissive colour (``KHR_materials_emissive_strength``).
EMISSIVE_STRENGTH = 30.0


def scene() -> list[Any]:
    """The nodes: a camera 6 m from the box, a dark rough floor under it and the box, whose emissive colour is far above 1."""
    from OpenGLContext.scenegraph.basenodes import Appearance, Box, NavigationInfo, Shape, Transform, Viewpoint
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

    floor = Appearance(material=PhysicalMaterial(baseColor=(0.05, 0.05, 0.05), metallic=0.0, roughness=0.9))
    lamp = Appearance(material=PhysicalMaterial(baseColor=(0.0, 0.0, 0.0), metallic=0.0, roughness=1.0,
                                                emissiveColor=(1.0, 0.8, 0.5), emissiveStrength=EMISSIVE_STRENGTH))
    return [
        Viewpoint(position=(0.0, 0.0, 6.0)),
        NavigationInfo(headlight=False),
        Transform(translation=(0.0, -2.0, -1.0), children=[Shape(geometry=Box(size=(20.0, 0.2, 20.0)), appearance=floor)]),
        Transform(translation=(0.0, 0.0, 0.0), children=[Shape(geometry=Box(size=(2 * BOX_HALF,) * 3), appearance=lamp)]),
    ]


def drawn(size: int = 64, software: bool = True, frames: int = 3, **options: Any) -> dict[str, np.ndarray]:
    """The ``output`` and ``bloom.glow`` targets after ``frames`` frames of :func:`scene` on an ``api='vulkan'`` context.

    ``options`` are ``ContextDefinition`` fields (``bloom``, ``toneMapping``, ``exposure``).  ``bloom.glow`` is left out of the answer with ``bloom`` off.
    ``output`` is ``uint8``; ``bloom.glow`` is linear light as ``float32``.  ``software`` draws on the CPU rasteriser.
    """
    from OpenGLContext.passes import webgpudebug
    from OpenGLContext.testing.scenes import drawn_image, scene_context

    found: dict[str, np.ndarray] = {}
    with scene_context(scene(), size=(size, size), api='vulkan', software=software, ibl='off',
                       **options) as context:
        for _ in range(frames):
            drawn_image(context)
        for name in ('output', 'bloom.glow'):
            if name in webgpudebug.names(context):
                found[name] = np.asarray(webgpudebug.read(context, name))
    return found


def frame_passes(size: int = 64, software: bool = True, **options: Any) -> list[str]:
    """The passes of the last of three frames of :func:`scene` with ``options``, named by their program (``file:entry``) where they have one."""
    from OpenGLContext.debug.passlog import PassLog
    from OpenGLContext.testing.scenes import drawn_image, scene_context

    with scene_context(scene(), size=(size, size), api='vulkan', software=software, ibl='off', **options) as context:
        log = PassLog.attach(context.windowsystem.device)
        for _ in range(3):
            drawn_image(context)
        return [str(each.program or each.recorder) for each in log.last_frame()]


def box_mask(size: int, margin: float = 0.0) -> np.ndarray:
    """The pixels of a ``size`` square view that the box covers, grown by ``margin`` pixels each side.

    The camera is at (0, 0, 6) looking down -z with a field of view of 45 degrees, and the box's front face is 5.6 m away.
    """
    half = BOX_HALF / (5.6 * math.tan(math.radians(22.5))) * (size / 2.0)
    centre = size / 2.0
    ys, xs = np.mgrid[0:size, 0:size]
    inside = (np.abs(xs + 0.5 - centre) <= half + margin) & (np.abs(ys + 0.5 - centre) <= half + margin)
    return np.asarray(inside)


def spill(output: np.ndarray, level: int = 8, margin: float = 2.0) -> Optional[float]:
    """The share of the pixels outside the box (by ``margin`` pixels) that are brighter than ``level`` of 255 in their brightest channel."""
    size = output.shape[0]
    outside = ~box_mask(size, margin)
    if not outside.any():
        return None
    return float((output[..., :3].max(axis=-1)[outside] > level).mean())


def main(argv: Optional[list[str]] = None) -> None:
    """Draw the scene with bloom off and on, and print what the targets hold."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--size', type=int, default=64, help='the window is size by size pixels')
    parser.add_argument('--gpu', action='store_true', help='draw on the graphics card in place of the CPU rasteriser')
    options = parser.parse_args(argv)
    off = drawn(options.size, not options.gpu, bloom=False)
    on = drawn(options.size, not options.gpu, bloom=True)
    glow = on['bloom.glow']
    print('output %dx%d, bloom.glow %dx%d (%s)' % (*on['output'].shape[1::-1], *glow.shape[1::-1], glow.dtype))
    print('glow: peak %.2f, mean %.4f' % (glow[..., :3].max(), glow[..., :3].mean()))
    print('passes of the bloom frame: %s' % ', '.join(frame_passes(options.size, not options.gpu, bloom=True)))
    print('pixels outside the box above 8 of 255: %.3f with bloom off, %.3f with bloom on' % (spill(off['output']) or 0.0, spill(on['output']) or 0.0))


if __name__ == '__main__':
    main()
