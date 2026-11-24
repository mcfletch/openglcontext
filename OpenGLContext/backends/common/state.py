"""Pipeline state on a GL-family API, over one binding.

Desktop OpenGL and OpenGL ES set depth, blend, cull, colour mask and stencil state by the same
calls under the same names.  :class:`GLStateCache` remembers what one context has and issues a call
for each field of a :class:`~OpenGLContext.render.state.PipelineState` that differs; the backend
passes it its own binding module (``OpenGL.GL`` or ``OpenGL.GLES3``).  A field the cache does not
know is issued whatever it is, and read from the context where a snapshot needs it.  This module
imports no graphics API.

The binding's functions are looked up at each call, so a test can record them.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.render.device import (
    BlendFactor, BlendOperation, BlendState, CompareFunction, CullMode, DepthState, FrontFace,
)
from OpenGLContext.render.state import ColorMask, PipelineState, StencilOperation, StencilState

__all__ = ['GLStateCache']

#: The binding's name for each member of the enums a state is described in.
_COMPARE = {
    CompareFunction.NEVER: 'GL_NEVER', CompareFunction.LESS: 'GL_LESS', CompareFunction.EQUAL: 'GL_EQUAL',
    CompareFunction.LESS_EQUAL: 'GL_LEQUAL', CompareFunction.GREATER: 'GL_GREATER',
    CompareFunction.NOT_EQUAL: 'GL_NOTEQUAL', CompareFunction.GREATER_EQUAL: 'GL_GEQUAL',
    CompareFunction.ALWAYS: 'GL_ALWAYS',
}
_FACTOR = {
    BlendFactor.ZERO: 'GL_ZERO', BlendFactor.ONE: 'GL_ONE', BlendFactor.SRC_COLOR: 'GL_SRC_COLOR',
    BlendFactor.ONE_MINUS_SRC_COLOR: 'GL_ONE_MINUS_SRC_COLOR', BlendFactor.SRC_ALPHA: 'GL_SRC_ALPHA',
    BlendFactor.ONE_MINUS_SRC_ALPHA: 'GL_ONE_MINUS_SRC_ALPHA', BlendFactor.DST_COLOR: 'GL_DST_COLOR',
    BlendFactor.ONE_MINUS_DST_COLOR: 'GL_ONE_MINUS_DST_COLOR', BlendFactor.DST_ALPHA: 'GL_DST_ALPHA',
    BlendFactor.ONE_MINUS_DST_ALPHA: 'GL_ONE_MINUS_DST_ALPHA', BlendFactor.SRC_ALPHA_SATURATE: 'GL_SRC_ALPHA_SATURATE',
    BlendFactor.CONSTANT_COLOR: 'GL_CONSTANT_COLOR', BlendFactor.ONE_MINUS_CONSTANT_COLOR: 'GL_ONE_MINUS_CONSTANT_COLOR',
    BlendFactor.CONSTANT_ALPHA: 'GL_CONSTANT_ALPHA', BlendFactor.ONE_MINUS_CONSTANT_ALPHA: 'GL_ONE_MINUS_CONSTANT_ALPHA',
}
_OPERATION = {
    BlendOperation.ADD: 'GL_FUNC_ADD', BlendOperation.SUBTRACT: 'GL_FUNC_SUBTRACT',
    BlendOperation.REVERSE_SUBTRACT: 'GL_FUNC_REVERSE_SUBTRACT', BlendOperation.MIN: 'GL_MIN', BlendOperation.MAX: 'GL_MAX',
}
_STENCIL = {
    StencilOperation.KEEP: 'GL_KEEP', StencilOperation.ZERO: 'GL_ZERO', StencilOperation.REPLACE: 'GL_REPLACE',
    StencilOperation.INVERT: 'GL_INVERT', StencilOperation.INCREMENT_CLAMP: 'GL_INCR',
    StencilOperation.DECREMENT_CLAMP: 'GL_DECR', StencilOperation.INCREMENT_WRAP: 'GL_INCR_WRAP',
    StencilOperation.DECREMENT_WRAP: 'GL_DECR_WRAP',
}

#: The attachments a snapshot of an unknown colour mask looks at.
_ATTACHMENTS = 8


def _channels(mask: ColorMask) -> tuple[bool, bool, bool, bool]:
    return (bool(mask & ColorMask.RED), bool(mask & ColorMask.GREEN), bool(mask & ColorMask.BLUE),
            bool(mask & ColorMask.ALPHA))


def _mask_of(flags: Any) -> ColorMask:
    mask = ColorMask.NONE
    for flag, channel in zip((ColorMask.RED, ColorMask.GREEN, ColorMask.BLUE, ColorMask.ALPHA), np.ravel(flags)):
        if channel:
            mask |= flag
    return mask


class _Scope:
    """``state`` in force for a block and the state before it put back; made by :meth:`GLStateCache.scoped`."""

    __slots__ = ('cache', 'state', 'before', 'hidden')

    def __init__(self, cache: GLStateCache, state: PipelineState) -> None:
        self.cache = cache
        self.state = state
        self.before: Optional[PipelineState] = None
        self.hidden: tuple[Any, ...] = ()

    def __enter__(self) -> None:
        cache = self.cache
        self.before = cache.snapshot()
        # The depth mask, depth function, blend function and stencil function a switched-off feature keeps are
        # not in a state; the ones the cache knows are put back too.
        self.hidden = (cache._depth_write, cache._depth_func, cache._blend_function, cache._stencil_state)
        cache.apply(self.state)

    def __exit__(self, *_exc: Any) -> None:
        assert self.before is not None
        cache = self.cache
        cache.apply(self.before)
        write, func, blend, stencil = self.hidden
        if write is not None:
            cache.set_depth_write(write)
        if func is not None:
            cache._set_depth_func(func)
        if blend is not None:
            cache._set_blend_function(blend)
        if stencil is not None:
            cache._set_stencil_function(stencil)


class _Scissor:
    """The scissor test and box for a block, and their previous values put back; made by :meth:`GLStateCache.scissor`."""

    __slots__ = ('cache', 'box', 'was', 'previous')

    def __init__(self, cache: GLStateCache, box: tuple[int, int, int, int]) -> None:
        self.cache = cache
        self.box = box
        self.was = False
        self.previous: list[int] = []

    def __enter__(self) -> None:
        api = self.cache.api
        self.was = self.cache.scissor_test()
        self.previous = [int(v) for v in np.ravel(api.glGetIntegerv(api.GL_SCISSOR_BOX))]
        self.cache.set_scissor(self.box)

    def __exit__(self, *_exc: Any) -> None:
        api = self.cache.api
        self.cache._flush()
        api.glScissor(*self.previous)
        (api.glEnable if self.was else api.glDisable)(api.GL_SCISSOR_TEST)
        self.cache._scissor_on = self.was


class GLStateCache:
    """One context's pipeline state over the binding ``api``; see :mod:`OpenGLContext.render.state`."""

    def __init__(self, api: Any) -> None:
        self.api = api
        self._compare = {name: int(getattr(api, constant)) for name, constant in _COMPARE.items()}
        self._factor = {name: int(getattr(api, constant)) for name, constant in _FACTOR.items()}
        self._operation = {name: int(getattr(api, constant)) for name, constant in _OPERATION.items()}
        self._stencil_op = {name: int(getattr(api, constant)) for name, constant in _STENCIL.items()}
        #: Called before the first call a change makes, so draws held back are made in the state they were queued in.
        self.before_change: Optional[Callable[[], None]] = None
        self.default_framebuffer = 0
        self.window: Any = None
        #: The colour buffer of the default framebuffer that holds the finished frame, once it has been asked for.
        self.presented: Optional[int] = None
        self.forget()
        self.forget_framebuffers()

    def forget(self) -> None:
        """Drop what is remembered; the next application issues every call."""
        self._applied: Optional[PipelineState] = None
        self._cull_on: Optional[bool] = None
        self._cull_face: Optional[CullMode] = None
        self._front: Optional[FrontFace] = None
        self._depth_test: Optional[bool] = None
        self._depth_write: Optional[bool] = None
        self._depth_func: Optional[CompareFunction] = None
        self._bias: Optional[tuple[float, float]] = None
        self._blend_on: Optional[bool] = None
        self._blend_function: Optional[BlendState] = None
        self._mask: Optional[ColorMask] = None
        self._overrides: Optional[dict[int, ColorMask]] = None
        self._stencil_on: Optional[bool] = None
        self._stencil_state: Optional[StencilState] = None
        self._blend_color: Optional[tuple[float, float, float, float]] = None
        self._scissor_on: Optional[bool] = None

    def forget_framebuffers(self) -> None:
        """Drop the bindings and viewport remembered; the next pass asks the context for them."""
        self._draw_fbo: Optional[int] = None
        self._read_fbo: Optional[int] = None
        self._viewport: Optional[tuple[int, int, int, int]] = None

    def _flush(self) -> None:
        hook = self.before_change
        if hook is not None:
            hook()

    # -- applying a whole state ------------------------------------------------------------------
    def apply(self, state: PipelineState) -> None:
        if state is self._applied:
            return
        self.set_cull(state.cull, state.front_face)
        self.set_depth(state.depth)
        self.set_blend(state.blend)
        self._set_masks(state.color_mask, state.attachment_masks)
        self.set_stencil(state.stencil)
        self._applied = state

    def scoped(self, state: PipelineState) -> _Scope:
        return _Scope(self, state)

    def snapshot(self) -> PipelineState:
        if self._cull_on is None or (self._cull_on and self._cull_face is None) or self._front is None:
            self._read_cull()
        if self._depth_test is None or (self._depth_test and (
                self._depth_write is None or self._depth_func is None or self._bias is None)):
            self._read_depth()
        if self._blend_on is None or (self._blend_on and self._blend_function is None):
            self._read_blend()
        if self._mask is None or self._overrides is None:
            self._read_masks()
        if self._stencil_on is None or (self._stencil_on and self._stencil_state is None):
            self._read_stencil()
        assert self._front is not None and self._mask is not None and self._overrides is not None
        depth = None
        if self._depth_test:
            assert self._depth_write is not None and self._depth_func is not None and self._bias is not None
            depth = DepthState(self._depth_write, self._depth_func, self._bias[0], self._bias[1])
        return PipelineState(
            cull=(self._cull_face or CullMode.BACK) if self._cull_on else CullMode.NONE,
            front_face=self._front, depth=depth,
            blend=self._blend_function if self._blend_on else None, color_mask=self._mask,
            attachment_masks=tuple(sorted((a, m) for a, m in self._overrides.items() if m != self._mask)),
            stencil=self._stencil_state if self._stencil_on else None)

    # -- one field at a time ---------------------------------------------------------------------
    def set_cull(self, cull: CullMode, front_face: Optional[FrontFace] = None) -> None:
        api = self.api
        if cull is CullMode.NONE:
            if self._cull_on is not False:
                self._flush()
                api.glDisable(api.GL_CULL_FACE)
                self._cull_on = False
                self._applied = None
        else:
            if self._cull_on is not True:
                self._flush()
                api.glEnable(api.GL_CULL_FACE)
                self._cull_on = True
                self._applied = None
            if cull is not self._cull_face:
                self._flush()
                api.glCullFace(api.GL_BACK if cull is CullMode.BACK else api.GL_FRONT)
                self._cull_face = cull
                self._applied = None
        if front_face is not None:
            self.set_front_face(front_face)

    def set_front_face(self, front_face: FrontFace) -> None:
        if front_face is not self._front:
            self._flush()
            self.api.glFrontFace(self.api.GL_CW if front_face is FrontFace.CW else self.api.GL_CCW)
            self._front = front_face
            self._applied = None

    def set_depth(self, depth: Optional[DepthState]) -> None:
        api = self.api
        if depth is None:
            if self._depth_test is not False:
                self._flush()
                api.glDisable(api.GL_DEPTH_TEST)
                self._depth_test = False
                self._applied = None
            self._set_bias(0, 0.0)
            return
        if self._depth_test is not True:
            self._flush()
            api.glEnable(api.GL_DEPTH_TEST)
            self._depth_test = True
            self._applied = None
        self.set_depth_write(depth.write)
        self._set_depth_func(depth.compare)
        self._set_bias(depth.bias, depth.slope_bias)

    def _set_depth_func(self, compare: CompareFunction) -> None:
        if compare is not self._depth_func:
            self._flush()
            self.api.glDepthFunc(self._compare[compare])
            self._depth_func = compare
            self._applied = None

    def set_depth_test(self, enabled: bool) -> None:
        """Switch depth testing on or off, leaving the depth mask, function and bias as they are."""
        if enabled is not self._depth_test:
            self._flush()
            (self.api.glEnable if enabled else self.api.glDisable)(self.api.GL_DEPTH_TEST)
            self._depth_test = enabled
            self._applied = None

    def set_depth_write(self, write: bool) -> None:
        if write is not self._depth_write:
            self._flush()
            self.api.glDepthMask(write)
            self._depth_write = write
            self._applied = None

    def _set_bias(self, bias: float, slope: float) -> None:
        api = self.api
        wanted = (bias, slope)
        if wanted == self._bias:
            return
        if bias == 0 and slope == 0.0:
            self._flush()
            api.glDisable(api.GL_POLYGON_OFFSET_FILL)
        else:
            self._flush()
            api.glEnable(api.GL_POLYGON_OFFSET_FILL)
            self._flush()
            api.glPolygonOffset(slope, bias)
        self._bias = wanted
        self._applied = None

    def set_blend(self, blend: Optional[BlendState]) -> None:
        api = self.api
        if blend is None:
            if self._blend_on is not False:
                self._flush()
                api.glDisable(api.GL_BLEND)
                self._blend_on = False
                self._applied = None
            return
        if self._blend_on is not True:
            self._flush()
            api.glEnable(api.GL_BLEND)
            self._blend_on = True
            self._applied = None
        self._set_blend_function(blend)

    def _set_blend_function(self, blend: BlendState) -> None:
        api = self.api
        held = self._blend_function
        if held == blend:
            return
        factors = (blend.source, blend.destination, blend.alpha_source, blend.alpha_destination)
        if held is None or factors != (held.source, held.destination, held.alpha_source, held.alpha_destination):
            self._flush()
            api.glBlendFuncSeparate(*(self._factor[factor] for factor in factors))
        if held is None or (blend.operation, blend.alpha_operation) != (held.operation, held.alpha_operation):
            self._flush()
            api.glBlendEquationSeparate(self._operation[blend.operation], self._operation[blend.alpha_operation])
        self._blend_function = blend
        self._applied = None

    def set_color_mask(self, mask: ColorMask, attachment: Optional[int] = None) -> None:
        if attachment is None:
            self._set_masks(mask, ())
            return
        api = self.api
        if self._mask is None or self._overrides is None:
            self._read_masks()
        assert self._overrides is not None
        if self._overrides.get(attachment, self._mask) is not mask:
            self._flush()
            api.glColorMaski(attachment, *_channels(mask))
            self._overrides[attachment] = mask
            self._applied = None

    def _set_masks(self, mask: ColorMask, overrides: tuple[tuple[int, ColorMask], ...]) -> None:
        api = self.api
        if mask is not self._mask or self._overrides is None:
            self._flush()
            api.glColorMask(*_channels(mask))
            self._mask = mask
            self._overrides = {}
            self._applied = None
        held = self._overrides
        wanted = dict(overrides)
        for attachment, found in wanted.items():
            if held.get(attachment, mask) is not found:
                self._flush()
                api.glColorMaski(attachment, *_channels(found))
                held[attachment] = found
                self._applied = None
        for attachment in [a for a in held if a not in wanted and held[a] is not mask]:
            self._flush()
            api.glColorMaski(attachment, *_channels(mask))
            held[attachment] = mask
            self._applied = None

    def set_stencil(self, stencil: Optional[StencilState]) -> None:
        api = self.api
        if stencil is None:
            if self._stencil_on is not False:
                self._flush()
                api.glDisable(api.GL_STENCIL_TEST)
                self._stencil_on = False
                self._applied = None
            return
        if self._stencil_on is not True:
            self._flush()
            api.glEnable(api.GL_STENCIL_TEST)
            self._stencil_on = True
            self._applied = None
        self._set_stencil_function(stencil)

    def _set_stencil_function(self, stencil: StencilState) -> None:
        api = self.api
        held = self._stencil_state
        if held == stencil:
            return
        both = api.GL_FRONT_AND_BACK
        if held is None or (stencil.compare, stencil.reference, stencil.read_mask) != (
                held.compare, held.reference, held.read_mask):
            self._flush()
            api.glStencilFuncSeparate(both, self._compare[stencil.compare], stencil.reference, stencil.read_mask)
        if held is None or (stencil.fail_operation, stencil.depth_fail_operation, stencil.pass_operation) != (
                held.fail_operation, held.depth_fail_operation, held.pass_operation):
            self._flush()
            api.glStencilOpSeparate(
                both, self._stencil_op[stencil.fail_operation], self._stencil_op[stencil.depth_fail_operation],
                self._stencil_op[stencil.pass_operation])
        if held is None or stencil.write_mask != held.write_mask:
            self._flush()
            api.glStencilMaskSeparate(both, stencil.write_mask)
        self._stencil_state = stencil
        self._applied = None

    # -- dynamic state, not remembered -----------------------------------------------------------
    def set_viewport(self, x: int, y: int, width: int, height: int) -> None:
        self._flush()
        self.api.glViewport(x, y, width, height)
        self._viewport = (x, y, width, height)

    def viewport(self) -> tuple[int, int, int, int]:
        if self._viewport is None:
            x, y, width, height = (int(v) for v in np.ravel(self.api.glGetIntegerv(self.api.GL_VIEWPORT)))
            self._viewport = (x, y, width, height)
        return self._viewport

    def set_scissor(self, box: Optional[Sequence[int]]) -> None:
        api = self.api
        if box is None:
            self._flush()
            api.glDisable(api.GL_SCISSOR_TEST)
            self._scissor_on = False
            return
        x, y, width, height = box
        self._flush()
        api.glScissor(int(x), int(y), max(0, int(width)), max(0, int(height)))
        api.glEnable(api.GL_SCISSOR_TEST)
        self._scissor_on = True

    def scissor_test(self) -> bool:
        if self._scissor_on is None:
            self._scissor_on = bool(self.api.glIsEnabled(self.api.GL_SCISSOR_TEST))
        return self._scissor_on

    def set_scissor_test(self, enabled: bool) -> None:
        api = self.api
        self._flush()
        (api.glEnable if enabled else api.glDisable)(api.GL_SCISSOR_TEST)
        self._scissor_on = enabled

    # -- framebuffers and clears -----------------------------------------------------------------
    def bind_framebuffer(self, draw: int, read: Optional[int] = None) -> None:
        read = draw if read is None else read
        api = self.api
        if read == draw:
            if self._draw_fbo != draw or self._read_fbo != draw:
                self._flush()
                api.glBindFramebuffer(api.GL_FRAMEBUFFER, draw)
                self._draw_fbo = self._read_fbo = draw
            return
        if self._draw_fbo != draw:
            self._flush()
            api.glBindFramebuffer(api.GL_DRAW_FRAMEBUFFER, draw)
            self._draw_fbo = draw
        self.bind_read_framebuffer(read)

    def bind_read_framebuffer(self, read: int) -> None:
        if self._read_fbo != read:
            self._flush()
            self.api.glBindFramebuffer(self.api.GL_READ_FRAMEBUFFER, read)
            self._read_fbo = read

    def framebuffer(self) -> int:
        if self._draw_fbo is None:
            self._draw_fbo = self._integer('GL_DRAW_FRAMEBUFFER_BINDING')
        return self._draw_fbo

    def read_framebuffer(self) -> int:
        if self._read_fbo is None:
            self._read_fbo = self._integer('GL_READ_FRAMEBUFFER_BINDING')
        return self._read_fbo

    def framebuffer_deleted(self, name: int) -> None:
        if self._draw_fbo == name:
            self._draw_fbo = 0
        if self._read_fbo == name:
            self._read_fbo = 0

    def clear(self, color: Optional[Sequence[float]] = None, depth: Optional[float] = None,
              stencil: Optional[int] = None) -> None:
        self.clear_attachments([] if color is None else [(0, color)], depth, stencil, True)

    def clear_attachments(self, colors: Sequence[tuple[int, Sequence[float]]], depth: Optional[float] = None,
                          stencil: Optional[int] = None, everything: bool = False) -> None:
        """Clear what is named, as a draw to the bound framebuffer would be written: within the scissor box and past the masks.

        ``colors`` is ``(draw buffer, rgba)`` for each colour buffer.  ``everything`` clears every draw buffer to the
        first colour with ``glClear``, which also leaves the clear values it sets in the context; otherwise each
        buffer is cleared by number and the context's clear values are left alone.
        """
        api = self.api
        self._flush()
        if everything:
            bits = 0
            if colors:
                api.glClearColor(*(float(v) for v in colors[0][1]))
                bits |= int(api.GL_COLOR_BUFFER_BIT)
            if depth is not None:
                (getattr(api, 'glClearDepthf', None) or api.glClearDepth)(float(depth))
                bits |= int(api.GL_DEPTH_BUFFER_BIT)
            if stencil is not None:
                api.glClearStencil(int(stencil))
                bits |= int(api.GL_STENCIL_BUFFER_BIT)
            if bits:
                api.glClear(bits)
            return
        for index, rgba in colors:
            api.glClearBufferfv(api.GL_COLOR, index, [float(v) for v in rgba])
        if depth is not None and stencil is not None:
            api.glClearBufferfi(api.GL_DEPTH_STENCIL, 0, float(depth), int(stencil))
        elif depth is not None:
            api.glClearBufferfv(api.GL_DEPTH, 0, [float(depth)])
        elif stencil is not None:
            api.glClearBufferiv(api.GL_STENCIL, 0, [int(stencil)])

    def clear_buffers(self, colors: Sequence[tuple[int, Sequence[float]]], depth: Optional[float] = None,
                      stencil: Optional[int] = None, everything: bool = False) -> None:
        self._flush()
        scissored = self.scissor_test()
        if scissored:
            self.set_scissor_test(False)
        mask, overrides, write = self._mask, self._overrides, self._depth_write
        masked = mask is not ColorMask.ALL or overrides != {}
        if colors and masked:
            self._set_masks(ColorMask.ALL, ())
        if (depth is not None or stencil is not None) and write is not True:
            self.set_depth_write(True)
        if stencil is not None:
            self.api.glStencilMask(0xFF)
            self._stencil_state = None
            # The state last applied no longer describes the context: its write mask is open.
            self._applied = None
        self.clear_attachments(colors, depth, stencil, everything)
        if colors and masked and mask is not None and overrides is not None:
            self._set_masks(mask, tuple(sorted(overrides.items())))
        if write is False and (depth is not None or stencil is not None):
            self.set_depth_write(False)
        if scissored:
            self.set_scissor_test(True)

    def scissor(self, x: int, y: int, width: int, height: int) -> _Scissor:
        return _Scissor(self, (x, y, width, height))

    def set_blend_color(self, red: float, green: float, blue: float, alpha: float) -> None:
        color = (red, green, blue, alpha)
        if color != self._blend_color:
            self._flush()
            self.api.glBlendColor(*color)
            self._blend_color = color

    def blend_color(self) -> tuple[float, float, float, float]:
        if self._blend_color is None:
            red, green, blue, alpha = (float(v) for v in np.ravel(self.api.glGetFloatv(self.api.GL_BLEND_COLOR)))
            self._blend_color = (red, green, blue, alpha)
        return self._blend_color

    def set_line_width(self, width: float) -> None:
        self._flush()
        self.api.glLineWidth(width)

    # -- reading what the context has ------------------------------------------------------------
    def _integer(self, name: str) -> int:
        return int(np.ravel(self.api.glGetIntegerv(getattr(self.api, name)))[0])

    def _read_cull(self) -> None:
        api = self.api
        if self._cull_on is None:
            self._cull_on = bool(api.glIsEnabled(api.GL_CULL_FACE))
        if self._cull_on and self._cull_face is None:
            self._cull_face = CullMode.FRONT if self._integer('GL_CULL_FACE_MODE') == int(api.GL_FRONT) else CullMode.BACK
        if self._front is None:
            self._front = FrontFace.CW if self._integer('GL_FRONT_FACE') == int(api.GL_CW) else FrontFace.CCW

    def _read_depth(self) -> None:
        api = self.api
        if self._depth_test is None:
            self._depth_test = bool(api.glIsEnabled(api.GL_DEPTH_TEST))
        if not self._depth_test:
            return
        if self._depth_write is None:
            self._depth_write = bool(np.ravel(api.glGetBooleanv(api.GL_DEPTH_WRITEMASK))[0])
        if self._depth_func is None:
            found = self._integer('GL_DEPTH_FUNC')
            self._depth_func = next(name for name, value in self._compare.items() if value == found)
        if self._bias is None:
            if not api.glIsEnabled(api.GL_POLYGON_OFFSET_FILL):
                self._bias = (0, 0.0)
            else:
                slope = float(np.ravel(api.glGetFloatv(api.GL_POLYGON_OFFSET_FACTOR))[0])
                units = float(np.ravel(api.glGetFloatv(api.GL_POLYGON_OFFSET_UNITS))[0])
                self._bias = (int(units), slope)

    def _read_blend(self) -> None:
        api = self.api
        if self._blend_on is None:
            self._blend_on = bool(api.glIsEnabled(api.GL_BLEND))
        if self._blend_on and self._blend_function is None:
            def factor(name: str) -> BlendFactor:
                found = self._integer(name)
                return next(key for key, value in self._factor.items() if value == found)

            def operation(name: str) -> BlendOperation:
                found = self._integer(name)
                return next(key for key, value in self._operation.items() if value == found)
            self._blend_function = BlendState(
                factor('GL_BLEND_SRC_RGB'), factor('GL_BLEND_DST_RGB'), operation('GL_BLEND_EQUATION_RGB'),
                factor('GL_BLEND_SRC_ALPHA'), factor('GL_BLEND_DST_ALPHA'), operation('GL_BLEND_EQUATION_ALPHA'))

    def _read_masks(self) -> None:
        api = self.api
        self._mask = _mask_of(api.glGetBooleanv(api.GL_COLOR_WRITEMASK))
        self._overrides = {}
        indexed = getattr(api, 'glGetBooleani_v', None)
        if indexed is not None:
            for attachment in range(1, _ATTACHMENTS):
                found = _mask_of(indexed(api.GL_COLOR_WRITEMASK, attachment))
                if found is not self._mask:
                    self._overrides[attachment] = found

    def _read_stencil(self) -> None:
        api = self.api
        if self._stencil_on is None:
            self._stencil_on = bool(api.glIsEnabled(api.GL_STENCIL_TEST))
        if self._stencil_on and self._stencil_state is None:
            def compare(name: str) -> CompareFunction:
                found = self._integer(name)
                return next(key for key, value in self._compare.items() if value == found)

            def operation(name: str) -> StencilOperation:
                found = self._integer(name)
                return next(key for key, value in self._stencil_op.items() if value == found)
            self._stencil_state = StencilState(
                compare('GL_STENCIL_FUNC'), self._integer('GL_STENCIL_REF'), self._integer('GL_STENCIL_VALUE_MASK'),
                self._integer('GL_STENCIL_WRITEMASK'), operation('GL_STENCIL_FAIL'),
                operation('GL_STENCIL_PASS_DEPTH_FAIL'), operation('GL_STENCIL_PASS_DEPTH_PASS'))
