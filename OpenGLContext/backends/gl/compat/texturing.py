"""The fixed-function texture unit's environment and coordinate generation; see :mod:`OpenGLContext.render.compat`."""
from __future__ import annotations

from typing import Any

import numpy as np
from OpenGL import GL

from OpenGLContext.render.compat import TextureGeneration, TextureCombine, TextureFunction, TextureSource

__all__ = [
    'max_texture_units',
    'reset_texture_environment',
    'set_texture_combiners',
    'set_texture_clamp',
    'set_texture_function',
    'set_texture_generation',
]

#: The functions the environment mode takes directly; the others go through the combiner.
_DIRECT = {
    TextureFunction.MODULATE: GL.GL_MODULATE,
    TextureFunction.REPLACE: GL.GL_REPLACE,
    TextureFunction.DECAL: GL.GL_DECAL,
    TextureFunction.ADD: GL.GL_ADD,
}
_COMBINED = {TextureFunction.ADD_SIGNED: GL.GL_ADD_SIGNED, TextureFunction.SUBTRACT: GL.GL_SUBTRACT}
_COMBINE_FUNCTIONS = {
    TextureFunction.MODULATE: GL.GL_MODULATE, TextureFunction.REPLACE: GL.GL_REPLACE,
    TextureFunction.ADD: GL.GL_ADD, **_COMBINED,
}
_SOURCES = {
    TextureSource.TEXTURE: GL.GL_TEXTURE,
    TextureSource.PRIMARY_COLOR: GL.GL_PRIMARY_COLOR,
    TextureSource.PREVIOUS: GL.GL_PREVIOUS,
}
_AXES = {
    's': (GL.GL_S, (1.0, 0.0, 0.0, 0.0)), 't': (GL.GL_T, (0.0, 1.0, 0.0, 0.0)),
    'r': (GL.GL_R, (0.0, 0.0, 1.0, 0.0)), 'q': (GL.GL_Q, (0.0, 0.0, 0.0, 1.0)),
}
_GENERATORS = {
    TextureGeneration.OBJECT_LINEAR: GL.GL_OBJECT_LINEAR,
    TextureGeneration.EYE_LINEAR: GL.GL_EYE_LINEAR,
    TextureGeneration.REFLECTION_MAP: GL.GL_REFLECTION_MAP,
    TextureGeneration.NORMAL_MAP: GL.GL_NORMAL_MAP,
    TextureGeneration.SPHERE_MAP: GL.GL_SPHERE_MAP,
}

#: What the environment holds before anything sets it, which :func:`reset_texture_environment` restores.
_INITIAL = (
    (GL.GL_TEXTURE_ENV_MODE, GL.GL_MODULATE),
    (GL.GL_COMBINE_RGB, GL.GL_MODULATE), (GL.GL_SRC0_RGB, GL.GL_TEXTURE), (GL.GL_SRC1_RGB, GL.GL_PREVIOUS),
    (GL.GL_COMBINE_ALPHA, GL.GL_MODULATE), (GL.GL_SRC0_ALPHA, GL.GL_TEXTURE), (GL.GL_SRC1_ALPHA, GL.GL_PREVIOUS),
)


def _env(name: int, value: int) -> None:
    GL.glTexEnvi(GL.GL_TEXTURE_ENV, name, value)


def set_texture_function(function: TextureFunction) -> None:
    direct = _DIRECT.get(function)
    if direct is not None:
        _env(GL.GL_TEXTURE_ENV_MODE, direct)
        return
    _env(GL.GL_TEXTURE_ENV_MODE, GL.GL_COMBINE)
    _env(GL.GL_COMBINE_RGB, _COMBINED[function])


def set_texture_combiners(rgb: TextureCombine, alpha: TextureCombine) -> None:
    _env(GL.GL_TEXTURE_ENV_MODE, GL.GL_COMBINE)
    _env(GL.GL_COMBINE_RGB, _COMBINE_FUNCTIONS[rgb.function])
    _env(GL.GL_COMBINE_ALPHA, _COMBINE_FUNCTIONS[alpha.function])
    for names, combine in (((GL.GL_SRC0_RGB, GL.GL_SRC1_RGB), rgb), ((GL.GL_SRC0_ALPHA, GL.GL_SRC1_ALPHA), alpha)):
        for name, source in zip(names, combine.sources):
            _env(name, _SOURCES[source])


def reset_texture_environment() -> None:
    for name, value in _INITIAL:
        _env(name, value)


def set_texture_generation(axis: str, mode: TextureGeneration, plane: Any = None) -> None:
    coordinate, default = _AXES[axis]
    GL.glTexGeni(coordinate, GL.GL_TEXTURE_GEN_MODE, _GENERATORS[mode])
    if plane is None:
        plane = default
    if mode is TextureGeneration.OBJECT_LINEAR:
        GL.glTexGenfv(coordinate, GL.GL_OBJECT_PLANE, np.asarray(plane, dtype='f'))
    elif mode is TextureGeneration.EYE_LINEAR:
        # The plane is transformed by the model-view matrix as it is given, so give it in the eye frame.
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glPushMatrix()
        try:
            GL.glLoadIdentity()
            GL.glTexGenfv(coordinate, GL.GL_EYE_PLANE, np.asarray(plane, dtype='f'))
        finally:
            GL.glPopMatrix()


def max_texture_units() -> int:
    return int(GL.glGetIntegerv(GL.GL_MAX_TEXTURE_UNITS))


def set_texture_clamp(clamp_s: bool, clamp_t: bool) -> None:
    if clamp_s:
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP)
    if clamp_t:
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP)
