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
    'current_device_context',
    'draw_solid_teapot',
    'draw_wire_teapot',
    'glut_teapot_available',
    'make_bitmap_glyph',
    'make_outline_glyph',
    'end_list',
    'extrude_contour',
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
    if isinstance(data, (bytes, bytearray, memoryview)):
        # ascontiguousarray would make one string of these, not a value per byte.
        data = np.frombuffer(data, np.uint8)
    GL.glDrawPixels(width, height, pixel_format, GL.GL_UNSIGNED_BYTE, np.ascontiguousarray(data))


def set_pixel_alignment(alignment: int) -> None:
    GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, alignment)
    GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, alignment)


def current_device_context() -> Any:
    from OpenGL import WGL  # noqa: PLC0415 WGL exists on Windows only

    return WGL.wglGetCurrentDC()


def make_outline_glyph(device_context: Any, character: str, list_name: int, deviation: float, extrusion: float) -> tuple[float, float]:
    from OpenGL import WGL  # noqa: PLC0415 WGL exists on Windows only

    metrics = WGL.GLYPHMETRICSFLOAT()
    WGL.wglUseFontOutlinesW(
        device_context, ord(character), 1, list_name, deviation, extrusion, WGL.WGL_FONT_POLYGONS, metrics)
    return float(metrics.gmfCellIncX), float(metrics.gmfptGlyphOrigin.y + metrics.gmfBlackBoxY)


def make_bitmap_glyph(device_context: Any, character: str, list_name: int) -> None:
    from OpenGL import WGL  # noqa: PLC0415 WGL exists on Windows only

    WGL.wglUseFontBitmapsW(device_context, ord(character), 1, list_name)


def extrude_contour(points: Any, normals: Any, up: Any, spine: Any) -> None:
    from OpenGL import GLE  # noqa: PLC0415 GLE is imported where an extrusion is asked for

    GLE.gleSetJoinStyle(GLE.TUBE_CONTOUR_CLOSED | GLE.TUBE_JN_RAW)
    GLE.gleExtrusion(points, normals, up, spine, None)


def bitmap_font_width(font: str, character: int) -> int:
    from OpenGL import GLUT  # noqa: PLC0415 GLUT is imported where a GLUT font is asked for

    return int(GLUT.glutBitmapWidth(getattr(GLUT, 'GLUT_BITMAP_' + font), character))


def draw_bitmap_font_character(font: str, character: int) -> None:
    from OpenGL import GLUT  # noqa: PLC0415 GLUT is imported where a GLUT font is asked for

    GLUT.glutBitmapCharacter(getattr(GLUT, 'GLUT_BITMAP_' + font), character)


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
