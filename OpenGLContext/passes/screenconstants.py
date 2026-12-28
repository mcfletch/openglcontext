"""The numbers the screen-space passes' GLSL and Slang shaders both use.

Each is defined here and written into ``shaders/_screen_constants_inc.glsl`` and
``shaders/slang/_screen_constants.slang``, which the two sets of shaders include.  After changing one::

    python -m OpenGLContext.passes.screenconstants

``tests/unit/passes/test_screen_constants.py`` holds the two files to what is written here.
"""
from __future__ import annotations

import pathlib

from OpenGLContext import atomicfiles

__all__ = ['CONSTANTS', 'glsl_text', 'paths', 'slang_text', 'write']

#: The value a colour is clamped to before it is blended or filtered: inside the range of a half float (65504).
FINITE_LIMIT = 65000.0

#: The most light from behind a translucent surface the diffuse G-buffer holds, as a share of the light in front.
MOST_BEHIND = 2.0

#: The spacing of a 32-bit depth buffer's values at its far end, which bounds the error of a position found from them.
DEPTH_STEP = 5.9604645e-8

#: The joint bilateral upsample of a half-size signal: how far off a pixel's plane a texel may be, as a share of the
#: pixel's distance and as metres beside it, and the power of the cosine between the two triangles' normals.
UPSAMPLE_PLANE_SHARE = 0.01
UPSAMPLE_PLANE_METRES = 0.01
UPSAMPLE_NORMAL_POWER = 8.0

#: How fast the weight of a neighbouring reflection ray falls as its surface's roughness differs.
SSR_ROUGHNESS_FALLOFF = 8.0

#: The reflection filter's standard deviation, in rays, on a mirror and on the roughest surface that reflects.
SSR_SIGMA_MIRROR = 0.6
SSR_SIGMA_ROUGH = 2.2
#: The shares of the roughest reflecting roughness below which the filter reaches 1 ray, and above which 3 in place of
#: 2.
SSR_NARROW_ROUGHNESS = 0.25
SSR_WIDE_ROUGHNESS = 0.35

#: How many standard deviations of the 3 x 3 rays about a pixel the frame before may stray from their mean.
SSR_HISTORY_SIGMAS = 1.5
#: The rays taken to have met nothing, and as many taken to have met what the others did, beside those about a pixel of
#: a rough surface.
SSR_UNSEEN_RAYS = 2.0
#: The roughness below which a surface is a mirror, and above which its rays are samples of a lobe.
SSR_MIRROR_ROUGHNESS = 0.08
SSR_LOBE_ROUGHNESS = 0.2

#: How far a distance of the frame before may be from the one expected and still be the same surface: a share of the
#: distance, metres beside it, and what so many texels of the surface at its slant add, the slant no steeper than the
#: last.
HISTORY_SHARE = 0.005
HISTORY_METRES = 0.02
HISTORY_SLANT = 1.5
HISTORY_STEEPEST = 6.0

#: Each constant by the name the shaders read it by.
CONSTANTS: dict[str, float] = {
    'FINITE_LIMIT': FINITE_LIMIT,
    'MOST_BEHIND': MOST_BEHIND,
    'DEPTH_STEP': DEPTH_STEP,
    'UPSAMPLE_PLANE_SHARE': UPSAMPLE_PLANE_SHARE,
    'UPSAMPLE_PLANE_METRES': UPSAMPLE_PLANE_METRES,
    'UPSAMPLE_NORMAL_POWER': UPSAMPLE_NORMAL_POWER,
    'SSR_ROUGHNESS_FALLOFF': SSR_ROUGHNESS_FALLOFF,
    'SSR_SIGMA_MIRROR': SSR_SIGMA_MIRROR,
    'SSR_SIGMA_ROUGH': SSR_SIGMA_ROUGH,
    'SSR_NARROW_ROUGHNESS': SSR_NARROW_ROUGHNESS,
    'SSR_WIDE_ROUGHNESS': SSR_WIDE_ROUGHNESS,
    'SSR_HISTORY_SIGMAS': SSR_HISTORY_SIGMAS,
    'SSR_UNSEEN_RAYS': SSR_UNSEEN_RAYS,
    'SSR_MIRROR_ROUGHNESS': SSR_MIRROR_ROUGHNESS,
    'SSR_LOBE_ROUGHNESS': SSR_LOBE_ROUGHNESS,
    'HISTORY_SHARE': HISTORY_SHARE,
    'HISTORY_METRES': HISTORY_METRES,
    'HISTORY_SLANT': HISTORY_SLANT,
    'HISTORY_STEEPEST': HISTORY_STEEPEST,
}

_HEADER = '// Written by OpenGLContext/passes/screenconstants.py; change the numbers there.\n'

_SHADERS = pathlib.Path(__file__).resolve().parent.parent / 'shaders'


def glsl_text() -> str:
    """The text of the GLSL include."""
    return _HEADER + ''.join('const float %s = %r;\n' % each for each in CONSTANTS.items())


def slang_text() -> str:
    """The text of the Slang include."""
    lines = ''.join('static const float %s = %r;\n' % each for each in CONSTANTS.items())
    return '%s#ifndef OGLC_SCREEN_CONSTANTS\n#define OGLC_SCREEN_CONSTANTS\n%s#endif\n' % (_HEADER, lines)


def paths() -> tuple[pathlib.Path, pathlib.Path]:
    """Where the GLSL and the Slang includes are."""
    return _SHADERS / '_screen_constants_inc.glsl', _SHADERS / 'slang' / '_screen_constants.slang'


def write() -> None:
    """Write both includes."""
    for path, text in zip(paths(), (glsl_text(), slang_text())):
        atomicfiles.write_text(str(path), text)


if __name__ == '__main__':
    write()
