"""A pass over every texel of a target on OpenGL and OpenGL ES: the building block of the screen-space passes.

A :class:`ScreenPass` is one fragment shader that reads a list of textures and a uniform block and writes the colour
attachments of a render target. It has the shape of :class:`~OpenGLContext.passes.webgpuscreenpass.ScreenPass`, which draws
the same effects on a device: a program, inputs in a fixed order, a block and a run that draws one triangle over the targets.
"""
from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from typing import Any, Optional

from OpenGLContext.passes.shadersource import preprocess_shader
from OpenGLContext.render import draws, programs, resources, uniforms
from OpenGLContext.render import state as render_state
from OpenGLContext.render.device import ColorOps, DepthState, PrimitiveTopology
from OpenGLContext.render.resources import TextureObject, VertexArrayObject
from OpenGLContext.render.targets import RenderTarget

log = logging.getLogger(__name__)

__all__ = ['ScreenPass']


class ScreenPass:
    """One full-screen draw: the fragment shader ``fragment`` over the textures ``inputs`` names.

    ``inputs`` are the shader's sampler uniforms; :meth:`run` binds its textures to units 0 on in that order. ``block`` is
    the uniform block the shader declares, which passes of one effect may share and which the owner releases. ``label``
    names the program in errors. The program is built here, with the context current.
    """

    def __init__(self, fragment: str, inputs: Sequence[str], block: uniforms.BlockState, label: str,
                 vertex: str = 'fullscreen.vert') -> None:
        self._block = block
        self._program: Optional[int] = programs.build_program(
            vertex=preprocess_shader(vertex), fragment=preprocess_shader(fragment), label=label).id
        uniforms.set_sampler_units(self._program, {name: unit for unit, name in enumerate(inputs)})
        self._vao: Optional[VertexArrayObject] = resources.create_vertex_array()

    def run(self, target: RenderTarget, values: Mapping[str, Any], inputs: Sequence[TextureObject],
            clear: Sequence[float] = (0.0, 0.0, 0.0, 1.0)) -> None:
        """Draw into ``target``, each of its attachments cleared to ``clear`` first.

        ``values`` are the block's members by name, and ``inputs`` the textures in the order the samplers were named. The
        pipeline state is left as it was found, with depth testing on where there was none.
        """
        assert self._program is not None and self._vao is not None
        for name, value in values.items():
            self._block.set(name, value)
        pipeline = render_state.cache()
        before = pipeline.snapshot()
        pipeline.apply(before.but(depth=None, blend=None))
        self._vao.bind()
        clears = [ColorOps(clear=(clear[0], clear[1], clear[2], clear[3]))] * len(target.colors)
        with target.begin(clears, viewport=(0, 0, target.width, target.height)):
            programs.use_program(self._program)
            for unit, texture in enumerate(inputs):
                texture.bind(unit)
            self._block.commit()
            draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3)
        resources.unbind_vertex_array()
        programs.use_program(0)
        resources.select_texture_unit(0)
        pipeline.apply(before.but(depth=before.depth or DepthState()))

    def release(self) -> None:
        """Delete the program and the vertex array, with the context they were made in current."""
        program, self._program = self._program, None
        if program is not None:
            try:
                programs.delete_program(program)
            except Exception:
                log.debug('deleting a screen pass program failed', exc_info=True)
        vao, self._vao = self._vao, None
        if vao is not None:
            try:
                vao.delete()
            except Exception:
                log.debug('deleting a screen pass vertex array failed', exc_info=True)
