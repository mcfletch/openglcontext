"""The finished colour of the frame before, and the camera it was drawn with, for the passes that read it.

Screen-space reflections and screen-space global illumination shade what they hit with the previous
frame's picture, taken where the hit was a frame ago. :class:`FrameHistory` keeps that picture (linear
HDR, before bloom and tone mapping, at the size the frame was shown at) and the unjittered world-to-clip
matrix of its camera. A window resize, or a frame that was not kept, leaves no history.
"""
from __future__ import annotations

import logging
from typing import Optional

import numpy as np

from OpenGLContext.passes.shadersource import preprocess_shader
from OpenGLContext.render import draws, programs, resources, targets, uniforms
from OpenGLContext.render import state as render_state
from OpenGLContext.render.device import (
    ColorOps, DepthState, FilterMode, MipmapMode, PrimitiveTopology, SamplerDescription, TextureDescription,
    TextureFormat, TextureTarget, TextureUsage, WrapMode,
)
from OpenGLContext.render.resources import TextureObject, VertexArrayObject
from OpenGLContext.render.targets import RenderTarget

log = logging.getLogger(__name__)

__all__ = ['FrameHistory']


class FrameHistory:
    """One view's previous frame."""

    def __init__(self) -> None:
        self._program: Optional[int] = None
        self._vao: Optional[VertexArrayObject] = None
        self._texture: Optional[TextureObject] = None
        self._target: Optional[RenderTarget] = None
        self._projection: Optional[np.ndarray] = None

    @property
    def texture(self) -> Optional[TextureObject]:
        """The picture of the frame before, or None where there is none."""
        return self._texture if self._projection is not None else None

    @property
    def previous_projection(self) -> Optional[np.ndarray]:
        """The unjittered world-to-clip matrix of the frame before, in the row-vector convention."""
        return self._projection

    def eye_to_previous(self, model_view: np.ndarray) -> Optional[np.ndarray]:
        """The matrix taking an eye-space point of the frame being drawn to the clip space of the frame before.

        ``model_view`` is this frame's world-to-eye matrix; None where there is no frame before.
        """
        if self._projection is None:
            return None
        matrix: np.ndarray = np.linalg.inv(np.asarray(model_view, dtype='d')) @ self._projection
        return matrix

    def remember(self, shown: TextureObject, model_projection: np.ndarray) -> None:
        """Keep ``shown``, the finished colour of the frame, and the camera's ``model_projection`` it was drawn with."""
        if self._program is None:
            self._program = programs.build_program(
                vertex=preprocess_shader('fullscreen.vert'), fragment=preprocess_shader('copy.frag'),
                label='frame history').id
            uniforms.set_sampler_units(self._program, {'source': 0})
            self._vao = resources.create_vertex_array()
        held = self._texture
        if held is None or (held.width, held.height) != (shown.width, shown.height):
            self._delete_texture()
            held = self._texture = resources.create_texture(TextureDescription(
                shown.width, shown.height, TextureFormat.RGBA16_FLOAT, TextureUsage.SAMPLED | TextureUsage.RENDER))
            held.set_sampling(SamplerDescription(
                FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.NONE, WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
            held.unbind()
            self._target = targets.create_target([TextureTarget(held)], None, 'frame history')
        assert self._target is not None and self._vao is not None and self._program is not None
        pipeline = render_state.cache()
        before = pipeline.snapshot()
        pipeline.apply(before.but(depth=None, blend=None))
        self._vao.bind()
        with self._target.begin([ColorOps(clear=(0.0, 0.0, 0.0, 0.0))], viewport=(0, 0, held.width, held.height)):
            programs.use_program(self._program)
            shown.bind(0)
            draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3)
        resources.unbind_vertex_array()
        programs.use_program(0)
        resources.select_texture_unit(0)
        pipeline.apply(before.but(depth=before.depth or DepthState()))
        self._projection = np.asarray(model_projection, dtype='d')

    def reset(self) -> None:
        """Forget the frame before: the next frame has none."""
        self._projection = None

    def release(self) -> None:
        """Give back every GL object."""
        self._projection = None
        self._delete_texture()
        program, self._program = self._program, None
        if program is not None:
            try:
                programs.delete_program(program)
            except Exception:
                log.debug('deleting the frame history program failed', exc_info=True)
        vao, self._vao = self._vao, None
        if vao is not None:
            try:
                vao.delete()
            except Exception:
                log.debug('deleting the frame history vertex array failed', exc_info=True)

    def _delete_texture(self) -> None:
        target, self._target = self._target, None
        texture, self._texture = self._texture, None
        if target is not None:
            target.delete()
        if texture is not None:
            texture.delete()
