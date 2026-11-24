"""Colour, materials, lights and user clip planes; see :mod:`OpenGLContext.render.compat`."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Optional

import numpy as np
from OpenGL import GL

from OpenGLContext.render.compat import Face, Light, MaterialComponent

__all__ = [
    'color_material',
    'light_model',
    'max_clip_planes',
    'set_clip_plane',
    'set_clip_plane_enabled',
    'set_color',
    'set_color_bytes',
    'set_light_attenuation',
    'set_light_color',
    'set_light_enabled',
    'set_light_position',
    'set_light_spot',
    'set_material',
    'set_normal',
]

_FACES = {Face.FRONT: GL.GL_FRONT, Face.BACK: GL.GL_BACK, Face.FRONT_AND_BACK: GL.GL_FRONT_AND_BACK}
_COMPONENTS = {
    MaterialComponent.AMBIENT: GL.GL_AMBIENT,
    MaterialComponent.DIFFUSE: GL.GL_DIFFUSE,
    MaterialComponent.AMBIENT_AND_DIFFUSE: GL.GL_AMBIENT_AND_DIFFUSE,
}
_LIGHT_COLORS = {Light.AMBIENT: GL.GL_AMBIENT, Light.DIFFUSE: GL.GL_DIFFUSE, Light.SPECULAR: GL.GL_SPECULAR}
_MATERIAL_VECTORS = (
    ('ambient', GL.GL_AMBIENT), ('diffuse', GL.GL_DIFFUSE),
    ('specular', GL.GL_SPECULAR), ('emission', GL.GL_EMISSION),
)
def _light(index: int) -> int:
    """The API's number for light ``index``: 0 is the first light, and ``GL_LIGHT0 + n`` is read as light ``n``"""
    return index if index >= GL.GL_LIGHT0 else GL.GL_LIGHT0 + index


_COLOR: dict[int, Callable[..., None]] = {3: GL.glColor3f, 4: GL.glColor4f}


def set_color(*components: float) -> None:
    _COLOR[len(components)](*components)


def set_color_bytes(rgba: Any) -> None:
    GL.glColor4ubv(rgba)


def set_normal(x: float, y: float, z: float) -> None:
    GL.glNormal3f(x, y, z)


def set_material(
    face: Face, *, ambient: Any = None, diffuse: Any = None, specular: Any = None,
    emission: Any = None, shininess: Optional[float] = None,
) -> None:
    side = _FACES[face]
    given = {'ambient': ambient, 'diffuse': diffuse, 'specular': specular, 'emission': emission}
    for name, pname in _MATERIAL_VECTORS:
        value = given[name]
        if value is not None:
            GL.glMaterialfv(side, pname, np.asarray(value, dtype='f'))
    if shininess is not None:
        GL.glMaterialf(side, GL.GL_SHININESS, float(shininess))


def color_material(component: MaterialComponent) -> None:
    GL.glColorMaterial(GL.GL_FRONT_AND_BACK, _COMPONENTS[component])


def light_model(*, two_sided: Optional[bool] = None, local_viewer: Optional[bool] = None) -> None:
    if two_sided is not None:
        GL.glLightModeli(GL.GL_LIGHT_MODEL_TWO_SIDE, int(two_sided))
    if local_viewer is not None:
        GL.glLightModeli(GL.GL_LIGHT_MODEL_LOCAL_VIEWER, int(local_viewer))


def set_light_enabled(index: int, enabled: bool) -> None:
    (GL.glEnable if enabled else GL.glDisable)(_light(index))


def set_light_color(index: int, which: Light, rgba: Any) -> None:
    GL.glLightfv(_light(index), _LIGHT_COLORS[which], np.asarray(rgba, dtype='f'))


def set_light_position(index: int, position: Any) -> None:
    GL.glLightfv(_light(index), GL.GL_POSITION, np.asarray(position, dtype='f'))


def set_light_attenuation(index: int, constant: float, linear: float, quadratic: float) -> None:
    light = _light(index)
    GL.glLightf(light, GL.GL_CONSTANT_ATTENUATION, constant)
    GL.glLightf(light, GL.GL_LINEAR_ATTENUATION, linear)
    GL.glLightf(light, GL.GL_QUADRATIC_ATTENUATION, quadratic)


def set_light_spot(index: int, direction: Any, cutoff_degrees: float, exponent: Optional[float] = None) -> None:
    light = _light(index)
    GL.glLightfv(light, GL.GL_SPOT_DIRECTION, np.asarray(direction, dtype='f'))
    GL.glLightf(light, GL.GL_SPOT_CUTOFF, cutoff_degrees)
    if exponent is not None:
        GL.glLightf(light, GL.GL_SPOT_EXPONENT, exponent)


def set_clip_plane(index: int, plane: Any, enabled: bool = True) -> None:
    GL.glClipPlane(GL.GL_CLIP_PLANE0 + index, np.asarray(plane, dtype=np.float64))
    if enabled:
        GL.glEnable(GL.GL_CLIP_PLANE0 + index)


def set_clip_plane_enabled(index: int, enabled: bool) -> None:
    (GL.glEnable if enabled else GL.glDisable)(GL.GL_CLIP_PLANE0 + index)


def max_clip_planes() -> int:
    return int(GL.glGetIntegerv(GL.GL_MAX_CLIP_PLANES))
