"""Order-independent transparency: weighted blended, as X_ITE draws it

``ContextDefinition.orderIndependentTransparency``
(``OPENGLCONTEXT_ORDER_INDEPENDENT_TRANSPARENCY``, on by default) draws a
view's transparent surfaces into two targets instead of blending them over the
frame in back-to-front order:

- the first adds each fragment's colour times its opacity ``a`` and a weight
  ``w``, and keeps the product of ``1 - a`` in its alpha;
- the second adds ``a * w``.

The composite then lays ``(1 - product) * sum(c a w) / sum(a w)`` over the
opaque scene. The weight (:func:`weight`) favours nearer and more opaque
fragments; with it, two surfaces of equal opacity at nearly equal depths
are mixed evenly, whichever is drawn first. The weight and the composite are
X_ITE 16.4.3's (``OIT2`` and ``OITCompose2``, MIT licence, see
license.txt), the method McGuire and Bavoil's.

The targets take the view's own depth copy as their depth buffer
(:meth:`OpenGLContext.passes.volumepass.VolumePassMixin.opaqueDepth`), so the
opaque scene hides what is behind it. The shaders' side is
``shaders/_oit_inc.glsl``; :class:`OITTargets` holds the GL side.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

import numpy as np
from OpenGL import GL
from OpenGLContext.render import state as render_state
from OpenGLContext.render.device import BlendFactor, BlendOperation, BlendState, PrimitiveTopology
from OpenGLContext.render.state import ColorMask
from OpenGLContext.render import blocks, programs, resources, uniforms
from OpenGLContext.render.device import (
    FilterMode, MipmapMode, SamplerDescription, TextureDescription, TextureFormat, TextureUsage, WrapMode,
)
from OpenGLContext.render.resources import TextureObject, VertexArrayObject
from OpenGLContext.render import draws

log = logging.getLogger(__name__)

__all__ = ['enabled', 'weight', 'OITTargets']


def default_enabled() -> bool:
    """``OPENGLCONTEXT_ORDER_INDEPENDENT_TRANSPARENCY``, else on"""
    from OpenGLContext import renderoptions
    return renderoptions.env_flag_once('OPENGLCONTEXT_ORDER_INDEPENDENT_TRANSPARENCY', True)


def enabled(source: Any) -> bool:
    """Whether ``source``'s definition draws transparency order-independently"""
    from OpenGLContext import renderoptions
    return renderoptions.flag(source, 'orderIndependentTransparency', default_enabled())


def weight(alpha: float, depth: float) -> float:
    """The weight of a fragment of opacity ``alpha`` at window depth ``depth`` (0 to 1)"""
    found = (min(1.0, alpha * 10.0) + 0.01) ** 3 * 1e8 * (1.0 - depth * 0.9) ** 3
    return float(min(max(found, 1e-2), 3e3))


_VERTEX = """#version 330 core
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}"""

#: The composite, over the target the frame was being drawn into, blended by
#: (ONE, ONE_MINUS_SRC_ALPHA).
_COMPOSE = """#version 330 core
uniform sampler2D accumulated;   // sum(c a w), product(1 - a)
uniform sampler2D weights;       // sum(a w)
layout(std140) uniform OitComposeBlock {
    vec2 origin;                 // the view's lower left corner in the window
};
out vec4 fragColor;
void main() {
    ivec2 at = ivec2(gl_FragCoord.xy - origin);
    vec4 accum = texelFetch(accumulated, at, 0);
    if (accum.a >= 1.0) discard;
    float total = texelFetch(weights, at, 0).r;
    float covered = 1.0 - accum.a;
    fragColor = vec4(covered * accum.rgb / clamp(total, 0.001, 50000.0), covered);
}"""


def _texture(width: int, height: int, format: TextureFormat) -> TextureObject:
    """A float colour target of ``format``, read without filtering and clamped at its edges."""
    texture = resources.create_texture(TextureDescription(
        width, height, format, TextureUsage.SAMPLED | TextureUsage.RENDER))
    texture.set_sampling(SamplerDescription(
        FilterMode.NEAREST, FilterMode.NEAREST, MipmapMode.NONE,
        WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
    texture.unbind()
    return texture


#: Weighted blended accumulation: colour and weight added, alpha product kept in the second target.
ACCUMULATE = BlendState(BlendFactor.ONE, BlendFactor.ONE, BlendOperation.ADD, BlendFactor.ZERO, BlendFactor.ONE_MINUS_SRC_ALPHA)
#: The composite over the view: premultiplied colour over what is there.
COMPOSE = BlendState.same(BlendFactor.ONE, BlendFactor.ONE_MINUS_SRC_ALPHA)


class OITTargets:
    """The two targets one view's transparent surfaces are drawn into, and the composite

    Made at the view's size and remade when it changes; :meth:`release`
    deletes them in the context that made them.
    """

    def __init__(self) -> None:
        self.size: Optional[tuple[int, int]] = None
        self.framebuffer = 0
        self.textures: tuple[TextureObject, ...] = ()
        self.program = 0
        self.vertex_array: Optional[VertexArrayObject] = None
        self._block = uniforms.BlockState(blocks.OIT_COMPOSE)
        self._previous = 0
        self._viewport: tuple[int, int, int, int] = (0, 0, 0, 0)

    def _ensure(self, width: int, height: int) -> None:
        if self.size != (width, height):
            self._release_targets()
            self.textures = (_texture(width, height, TextureFormat.RGBA16_FLOAT),
                             _texture(width, height, TextureFormat.R16_FLOAT))
            self.framebuffer = int(GL.glGenFramebuffers(1))
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, self.framebuffer)
            for attachment, texture in zip((GL.GL_COLOR_ATTACHMENT0, GL.GL_COLOR_ATTACHMENT1),
                                           self.textures):
                GL.glFramebufferTexture2D(GL.GL_FRAMEBUFFER, attachment, GL.GL_TEXTURE_2D,
                                          texture.id, 0)
            GL.glDrawBuffers(2, np.array([GL.GL_COLOR_ATTACHMENT0, GL.GL_COLOR_ATTACHMENT1],
                                         np.uint32))
            self.size = (width, height)
        if not self.program:
            self.program = programs.build_program(vertex=_VERTEX, fragment=_COMPOSE, label='oit composite').id
            uniforms.set_sampler_units(self.program, {'accumulated': 0, 'weights': 1})
            self.vertex_array = resources.create_vertex_array()

    def begin(self, viewport: tuple[int, int, int, int], depth: int) -> bool:
        """Draw what follows into the targets, depth-tested against the texture ``depth``

        ``viewport`` is the view's rectangle in the window; the targets are its
        size. Answers whether the targets are ready; where not, nothing is
        changed and the caller blends in order.
        """
        x, y, width, height = (int(value) for value in viewport)
        self._previous = int(GL.glGetIntegerv(GL.GL_DRAW_FRAMEBUFFER_BINDING))
        self._ensure(max(1, width), max(1, height))
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, self.framebuffer)
        GL.glFramebufferTexture2D(GL.GL_FRAMEBUFFER, GL.GL_DEPTH_ATTACHMENT, GL.GL_TEXTURE_2D,
                                  depth, 0)
        if GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER) != GL.GL_FRAMEBUFFER_COMPLETE:
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, self._previous)
            return False
        self._viewport = (x, y, width, height)
        render_state.set_viewport(0, 0, width, height)
        pipeline = render_state.cache()
        scissored = pipeline.scissor_test()
        pipeline.set_scissor_test(False)
        GL.glClearColor(0.0, 0.0, 0.0, 1.0)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT)
        if scissored:
            pipeline.set_scissor_test(True)
        pipeline.set_blend(ACCUMULATE)
        return True

    def compose(self) -> None:
        """Lay the targets over the view in the framebuffer :meth:`begin` found bound"""
        from OpenGLContext.passes._flat import OBJECT_ID_ATTACHMENT  # noqa: PLC0415 the pass imports this module
        x, y, width, height = self._viewport
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, self._previous)
        render_state.set_viewport(x, y, width, height)
        programs.use_program(self.program)
        for unit, texture in enumerate(self.textures):
            texture.bind(unit)
        self._block.set('origin', (x, y))
        self._block.commit()
        vertex_array = self.vertex_array
        if vertex_array is not None:
            vertex_array.bind()
        # The composite writes the colour only. A frame that picks draws into
        # a second buffer of object ids, which a program with no output for it
        # leaves undefined, so it is masked off for this draw.
        pipeline = render_state.cache()
        before = pipeline.snapshot()
        masks = dict(before.attachment_masks)
        masks[OBJECT_ID_ATTACHMENT] = ColorMask.NONE
        composing = before.but(depth=None, blend=COMPOSE, attachment_masks=tuple(sorted(masks.items())))
        try:
            with pipeline.scoped(composing):
                draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3)
        finally:
            resources.unbind_vertex_array()
            for unit in (1, 0):
                self.textures[unit].unbind(unit)
            programs.use_program(0)

    def _release_targets(self) -> None:
        if self.framebuffer:
            GL.glDeleteFramebuffers(1, np.array([self.framebuffer], np.uint32))
        for texture in self.textures:
            texture.delete()
        self.framebuffer, self.textures, self.size = 0, (), None

    def release(self) -> None:
        """Delete the targets, the composite program and its vertex array"""
        self._release_targets()
        self._block.release()
        if self.program:
            programs.delete_program(self.program)
            if self.vertex_array is not None:
                self.vertex_array.delete()
        self.program, self.vertex_array = 0, None
