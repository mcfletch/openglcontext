"""Display lists, the raster position, bitmaps, pixels and the toolkit's bitmap fonts; see :mod:`OpenGLContext.render.compat`."""
from __future__ import annotations

import functools
from typing import Any

import numpy as np
from OpenGL import GL

__all__ = [
    'begin_list',
    'bitmap_font_width',
    'call_list',
    'call_lists',
    'create_list',
    'delete_list',
    'draw_bitmap',
    'draw_bitmap_font_character',
    'draw_pixels',
    'draw_solid_teapot',
    'draw_wire_teapot',
    'glut_teapot_available',
    'end_list',
    'move_raster',
    'set_pixel_alignment',
    'set_raster_position',
]

_PIXEL_FORMATS = {2: GL.GL_LUMINANCE_ALPHA, 3: GL.GL_RGB, 4: GL.GL_RGBA}


def create_list() -> int:
    name = int(GL.glGenLists(1))
    if name == 0:
        raise RuntimeError('Unable to generate a new display-list, context may not support display lists')
    return name


def delete_list(name: int) -> None:
    GL.glDeleteLists(name, 1)


def begin_list(name: int, execute: bool = False) -> None:
    GL.glNewList(name, GL.GL_COMPILE_AND_EXECUTE if execute else GL.GL_COMPILE)


def end_list() -> None:
    GL.glEndList()


def call_list(name: int) -> None:
    GL.glCallList(name)


def call_lists(names: Any) -> None:
    GL.glCallLists(names)


def set_raster_position(x: float, y: float, z: float) -> None:
    GL.glRasterPos3f(x, y, z)


def move_raster(dx: float, dy: float) -> None:
    GL.glBitmap(0, 0, 0, 0, dx, dy, None)


def draw_bitmap(width: int, height: int, origin: tuple[float, float], advance: tuple[float, float], bits: Any) -> None:
    GL.glBitmap(width, height, origin[0], origin[1], advance[0], advance[1], bits)


def draw_pixels(width: int, height: int, channels: int, data: Any) -> None:
    try:
        pixel_format = _PIXEL_FORMATS[channels]
    except KeyError:
        raise ValueError('pixels of %s values are not drawn: 2, 3 or 4 are' % (channels,)) from None
    GL.glDrawPixels(width, height, pixel_format, GL.GL_UNSIGNED_BYTE, np.ascontiguousarray(data))


def set_pixel_alignment(alignment: int) -> None:
    GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, alignment)
    GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, alignment)


def bitmap_font_width(font: Any, character: int) -> int:
    from OpenGL import GLUT  # noqa: PLC0415 GLUT is imported where a GLUT font is asked for

    return int(GLUT.glutBitmapWidth(font, character))


def draw_bitmap_font_character(font: Any, character: int) -> None:
    from OpenGL import GLUT  # noqa: PLC0415 GLUT is imported where a GLUT font is asked for

    GLUT.glutBitmapCharacter(font, character)


@functools.cache
def glut_teapot_available() -> bool:
    try:
        from OpenGL.GLUT import glutSolidTeapot  # noqa: F401, PLC0415 asked for the answer; GLUT is imported where a teapot is
    except ImportError:
        return False
    return True


def draw_solid_teapot(size: float) -> None:
    from OpenGL.GLUT import glutSolidTeapot  # noqa: PLC0415 GLUT is imported where a teapot is asked for

    glutSolidTeapot(size)


def draw_wire_teapot(size: float) -> None:
    from OpenGL.GLUT import glutWireTeapot  # noqa: PLC0415 GLUT is imported where a teapot is asked for

    glutWireTeapot(size)
