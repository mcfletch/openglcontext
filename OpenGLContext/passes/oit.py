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

See ``docs/x3d.rst#x3d-browser-options``.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from OpenGLContext.render import state as render_state
from OpenGLContext.render.device import BlendFactor, BlendOperation, BlendState, PrimitiveTopology
from OpenGLContext.render.state import ColorMask
from OpenGLContext.render import blocks, programs, resources, targets, uniforms
from OpenGLContext.render.device import (
    ColorOps, FilterMode, MipmapMode, SamplerDescription, TargetIncomplete, TextureDescription, TextureFormat,
    TextureTarget, TextureUsage, WrapMode,
)
from OpenGLContext.render.resources import TextureObject, VertexArrayObject
from OpenGLContext.render import draws
from OpenGLContext.render.targets import RenderPass, RenderTarget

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
        self.target: Optional[RenderTarget] = None
        self.textures: tuple[TextureObject, ...] = ()
        self.program = 0
        self.vertex_array: Optional[VertexArrayObject] = None
        self._block = uniforms.BlockState(blocks.OIT_COMPOSE)
        self._pass: Optional[RenderPass] = None
        self._viewport: tuple[int, int, int, int] = (0, 0, 0, 0)

    def _ensure(self, width: int, height: int) -> None:
        if self.size != (width, height):
            self._release_targets()
            self.textures = (_texture(width, height, TextureFormat.RGBA16_FLOAT),
                             _texture(width, height, TextureFormat.R16_FLOAT))
            self.target = targets.create_target(
                [TextureTarget(texture) for texture in self.textures], None, 'oit')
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
        self._ensure(max(1, width), max(1, height))
        assert self.target is not None
        self.target.set_depth(TextureTarget(resources.adopt_texture(depth)))
        try:
            self._pass = self.target.begin([ColorOps(clear=(0.0, 0.0, 0.0, 1.0))], None, viewport=(0, 0, width, height))
        except TargetIncomplete:
            return False
        self._viewport = (x, y, width, height)
        render_state.cache().set_blend(ACCUMULATE)
        return True

    def compose(self) -> None:
        """Lay the targets over the view in the framebuffer :meth:`begin` found bound"""
        from OpenGLContext.passes._flat import OBJECT_ID_ATTACHMENT  # noqa: PLC0415 the pass imports this module
        x, y, width, height = self._viewport
        drawing, self._pass = self._pass, None
        if drawing is not None:
            drawing.end()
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
        if self._pass is not None:
            self._pass.end()
            self._pass = None
        if self.target is not None:
            self.target.delete()
        for texture in self.textures:
            texture.delete()
        self.target, self.textures, self.size = None, (), None

    def release(self) -> None:
        """Delete the targets, the composite program and its vertex array"""
        self._release_targets()
        self._block.release()
        if self.program:
            programs.delete_program(self.program)
            if self.vertex_array is not None:
                self.vertex_array.delete()
        self.program, self.vertex_array = 0, None
