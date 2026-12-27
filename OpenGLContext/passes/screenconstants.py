"""The numbers the screen-space passes' GLSL and Slang shaders both use.

Each is defined here and written into ``shaders/_screen_constants_inc.glsl`` and
``shaders/slang/_screen_constants.slang``, which the two sets of shaders include.  After changing one::

    python -m OpenGLContext.passes.screenconstants

``tests/unit/test_screen_constants.py`` holds the two files to what is written here.
"""
from __future__ import annotations

import pathlib

from OpenGLContext import atomicfiles

__all__ = ['CONSTANTS', 'glsl_text', 'paths', 'slang_text', 'write']

#: The value a colour is clamped to before it is blended or filtered: inside the range of a half float (65504).
FINITE_LIMIT = 65000.0

#: The most light from behind a translucent surface the diffuse G-buffer holds, as a share of the light in front.
MOST_BEHIND = 2.0

#: Each constant by the name the shaders read it by.
CONSTANTS: dict[str, float] = {
    'FINITE_LIMIT': FINITE_LIMIT,
    'MOST_BEHIND': MOST_BEHIND,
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
