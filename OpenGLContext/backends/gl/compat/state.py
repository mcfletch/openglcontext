"""Attribute stacks, capabilities and the plain state the fixed-function draws set; see :mod:`OpenGLContext.render.compat`."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from OpenGL import GL
from OpenGL.GL import glDisable, glEnable
from OpenGL.extensions import alternate, available
from OpenGL.GL.ARB.point_parameters import glPointParameterfARB, glPointParameterfvARB
from OpenGL.GL.EXT.point_parameters import glPointParameterfEXT, glPointParameterfvEXT

from OpenGLContext.render.compat import Face, Feature, StateGroup

__all__ = [
    'depth_mask',
    'disable',
    'enable',
    'is_enabled',
    'pop_attributes',
    'pop_client_attributes',
    'push_attributes',
    'push_client_attributes',
    'set_blend_function',
    'set_cull_face',
    'set_depth_function',
    'set_depth_mask',
    'set_front_face',
    'set_line_stipple',
    'set_line_width',
    'set_point_attenuation',
    'set_point_size',
    'set_point_sprite',
    'set_polygon_mode',
    'set_polygon_stipple',
    'set_shade_model',
]

_FEATURES = {
    Feature.LIGHTING: GL.GL_LIGHTING,
    Feature.COLOR_MATERIAL: GL.GL_COLOR_MATERIAL,
    Feature.NORMALIZE: GL.GL_NORMALIZE,
    Feature.POLYGON_STIPPLE: GL.GL_POLYGON_STIPPLE,
    Feature.LINE_STIPPLE: GL.GL_LINE_STIPPLE,
    Feature.POINT_SPRITE: GL.GL_POINT_SPRITE,
    Feature.FOG: GL.GL_FOG,
    Feature.TEXTURE_GEN_S: GL.GL_TEXTURE_GEN_S,
    Feature.TEXTURE_GEN_T: GL.GL_TEXTURE_GEN_T,
    Feature.TEXTURE_GEN_R: GL.GL_TEXTURE_GEN_R,
    Feature.TEXTURE_GEN_Q: GL.GL_TEXTURE_GEN_Q,
    Feature.DEPTH_TEST: GL.GL_DEPTH_TEST,
    Feature.DEPTH_CLAMP: GL.GL_DEPTH_CLAMP,
    Feature.CULL_FACE: GL.GL_CULL_FACE,
    Feature.BLEND: GL.GL_BLEND,
}
_GROUPS = (
    (StateGroup.ENABLE, GL.GL_ENABLE_BIT),
    (StateGroup.LIGHTING, GL.GL_LIGHTING_BIT),
    (StateGroup.CURRENT, GL.GL_CURRENT_BIT),
    (StateGroup.DEPTH, GL.GL_DEPTH_BUFFER_BIT),
    (StateGroup.POLYGON, GL.GL_POLYGON_BIT),
    (StateGroup.POLYGON_STIPPLE, GL.GL_POLYGON_STIPPLE_BIT),
)
_FACES = {Face.FRONT: GL.GL_FRONT, Face.BACK: GL.GL_BACK, Face.FRONT_AND_BACK: GL.GL_FRONT_AND_BACK}
_DEPTH_FUNCTIONS = {'less': GL.GL_LESS, 'lequal': GL.GL_LEQUAL, 'always': GL.GL_ALWAYS}
_BLEND_FACTORS = {
    'src-alpha': GL.GL_SRC_ALPHA, 'one-minus-src-alpha': GL.GL_ONE_MINUS_SRC_ALPHA,
    'one': GL.GL_ONE, 'zero': GL.GL_ZERO,
}

#: The API's bits for each combination of groups a caller has pushed, made at the first push of it.
_BITS: dict[StateGroup, int] = {StateGroup.ALL: int(GL.GL_ALL_ATTRIB_BITS)}


def push_attributes(groups: StateGroup = StateGroup.ALL) -> None:
    bits = _BITS.get(groups)
    if bits is None:
        bits = _BITS[groups] = sum(int(bit) for group, bit in _GROUPS if group & groups)
    GL.glPushAttrib(bits)


def pop_attributes() -> None:
    GL.glPopAttrib()


def push_client_attributes() -> None:
    GL.glPushClientAttrib(GL.GL_CLIENT_ALL_ATTRIB_BITS)


def pop_client_attributes() -> None:
    GL.glPopClientAttrib()


def enable(feature: Feature) -> None:
    glEnable(_FEATURES[feature])


def disable(feature: Feature) -> None:
    glDisable(_FEATURES[feature])


def is_enabled(feature: Feature) -> bool:
    return bool(GL.glIsEnabled(_FEATURES[feature]))


def set_front_face(clockwise: bool) -> None:
    GL.glFrontFace(GL.GL_CW if clockwise else GL.GL_CCW)


def set_cull_face(face: Face) -> None:
    GL.glCullFace(_FACES[face])


def set_depth_function(function: str) -> None:
    GL.glDepthFunc(_DEPTH_FUNCTIONS[function])


def set_depth_mask(write: bool) -> None:
    GL.glDepthMask(GL.GL_TRUE if write else GL.GL_FALSE)


def depth_mask() -> bool:
    return bool(GL.glGetBooleanv(GL.GL_DEPTH_WRITEMASK))


def set_blend_function(source: str, destination: str) -> None:
    GL.glBlendFunc(_BLEND_FACTORS[source], _BLEND_FACTORS[destination])


def set_polygon_mode(line: bool) -> None:
    GL.glPolygonMode(GL.GL_FRONT_AND_BACK, GL.GL_LINE if line else GL.GL_FILL)


def set_shade_model(smooth: bool) -> None:
    GL.glShadeModel(GL.GL_SMOOTH if smooth else GL.GL_FLAT)


def set_point_size(size: float) -> None:
    GL.glPointSize(size)


def set_line_width(width: float) -> None:
    GL.glLineWidth(width)


def set_line_stipple(factor: int, pattern: int) -> None:
    GL.glLineStipple(factor, pattern)


def set_polygon_stipple(pattern: Any) -> None:
    GL.glPolygonStipple(pattern)


#: Point parameters are core from 1.4; older drivers offer them as an ARB or EXT extension.
_POINT_PARAMETER = alternate(GL.glPointParameterf, glPointParameterfARB, glPointParameterfEXT)
_POINT_PARAMETER_V = alternate(GL.glPointParameterfv, glPointParameterfvARB, glPointParameterfvEXT)


def set_point_attenuation(minimum: float, maximum: float, distance: Any) -> None:
    if not available(_POINT_PARAMETER):
        return
    _POINT_PARAMETER(GL.GL_POINT_SIZE_MIN, minimum)
    _POINT_PARAMETER(GL.GL_POINT_SIZE_MAX, maximum)
    _POINT_PARAMETER_V(GL.GL_POINT_DISTANCE_ATTENUATION, distance)


def set_point_sprite(enabled: bool) -> None:
    if enabled:
        GL.glEnable(GL.GL_POINT_SPRITE)
        GL.glTexEnvi(GL.GL_POINT_SPRITE, GL.GL_COORD_REPLACE, GL.GL_TRUE)
    else:
        GL.glDisable(GL.GL_POINT_SPRITE)
