"""Pipeline state: what a draw fixes besides its program, and the cache that applies it.

A :class:`PipelineState` is an immutable description of depth testing, blending, culling, colour
writes and stencil, in the enums of :mod:`OpenGLContext.render.device`.  Two states with the same
fields are equal and hash alike, so a state is a dictionary key and a pass compares them with ``==``.
It is the set of fields a WebGPU pipeline fixes, and :meth:`PipelineState.pipeline` makes the
:class:`~OpenGLContext.render.device.PipelineDescription` of a state for an API that has pipeline
objects.

A GL-family API keeps this state in the context, set by separate calls.  Its backend makes a
:class:`StateCache` for each context, which keeps what the context has and issues a call only
for a field that differs, so applying a state already in force is a comparison and no call.
:func:`cache` answers the calling thread's context's cache.  The viewport and scissor box are
dynamic state in every API, set at a pass and not fixed by a pipeline.  The cache issues every
viewport and scissor call and never skips one.  It keeps the last viewport only to answer
:meth:`StateCache.viewport` without a query; a frame drops it at its start
(:meth:`StateCache.forget_framebuffers`), and code that calls ``glViewport`` itself between frames
does the same.

A cache describes the context as the engine left it.  Code that changes pipeline state by calls of
its own (a compatibility-profile draw, an application's raw GL) calls :meth:`StateCache.forget`
afterwards, and the next application issues every call.  This module imports no graphics API.
"""
from __future__ import annotations

import dataclasses
import enum
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any, Optional, Protocol, cast

from OpenGLContext.render.device import (
    BlendFactor, BlendState, CompareFunction, CullMode, DepthState, FrontFace, PipelineDescription, PrimitiveTopology,
    Program, TextureFormat, VertexLayout, BindingLayout,
)

__all__ = [
    'BLEND_ADDITIVE',
    'BLEND_ALPHA',
    'BLEND_ONE',
    'ColorMask',
    'PipelineState',
    'StateCache',
    'StencilOperation',
    'StencilState',
    'cache',
    'scissor',
    'set_scissor',
    'set_viewport',
    'viewport',
]


class ColorMask(enum.Flag):
    """The colour channels a draw writes."""

    NONE = 0
    RED = 1
    GREEN = 2
    BLUE = 4
    ALPHA = 8
    ALL = 15


class StencilOperation(enum.Enum):
    """What a stencil test does to the stored value."""

    KEEP = 'keep'
    ZERO = 'zero'
    REPLACE = 'replace'
    INVERT = 'invert'
    INCREMENT_CLAMP = 'increment-clamp'
    DECREMENT_CLAMP = 'decrement-clamp'
    INCREMENT_WRAP = 'increment-wrap'
    DECREMENT_WRAP = 'decrement-wrap'


@dataclass(frozen=True, slots=True)
class StencilState:
    """Stencil testing, the same for front and back faces: the comparison, its reference and masks, and the three operations."""

    compare: CompareFunction = CompareFunction.ALWAYS
    reference: int = 0
    read_mask: int = 0xFF
    write_mask: int = 0xFF
    fail_operation: StencilOperation = StencilOperation.KEEP
    depth_fail_operation: StencilOperation = StencilOperation.KEEP
    pass_operation: StencilOperation = StencilOperation.KEEP


#: Straight alpha over what is there, in the colour and in the alpha channel (``glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)``).
BLEND_ALPHA = BlendState.same(BlendFactor.SRC_ALPHA, BlendFactor.ONE_MINUS_SRC_ALPHA)
#: The source scaled by its alpha, added to what is there.
BLEND_ADDITIVE = BlendState.same(BlendFactor.SRC_ALPHA, BlendFactor.ONE)
#: The source added to what is there.
BLEND_ONE = BlendState.same(BlendFactor.ONE, BlendFactor.ONE)

#: The changed copies :meth:`PipelineState.but` has made, by state and changes, and how many it keeps.
_BUTS: dict[tuple[Any, ...], PipelineState] = {}
_MAX_BUTS = 4096


@dataclass(frozen=True, slots=True)
class PipelineState:
    """Everything a draw fixes besides its program, vertex inputs and targets.

    ``depth`` None switches depth testing off, and with it depth writes and the depth bias.  ``blend``
    None switches blending off.  ``color_mask`` is the channels written on every attachment and
    ``attachment_masks`` is ``(attachment, mask)`` for each attachment that differs, sorted by
    attachment.  ``stencil`` None switches stencil testing off.  ``topology`` is the primitive a
    pipeline object draws; a GL-family API takes the primitive at each draw and ignores it.
    """

    topology: PrimitiveTopology = PrimitiveTopology.TRIANGLE_LIST
    cull: CullMode = CullMode.NONE
    front_face: FrontFace = FrontFace.CCW
    depth: Optional[DepthState] = None
    blend: Optional[BlendState] = None
    color_mask: ColorMask = ColorMask.ALL
    attachment_masks: tuple[tuple[int, ColorMask], ...] = ()
    stencil: Optional[StencilState] = None

    def __post_init__(self) -> None:
        attachments = [attachment for attachment, _mask in self.attachment_masks]
        if attachments != sorted(set(attachments)):
            raise ValueError('attachment_masks name each attachment once, in order: %r' % (self.attachment_masks,))

    def but(self, **changes: Any) -> PipelineState:
        """This state with ``changes`` (field names and values); the same call gives the same object.

        ``TypeError`` for a name that is not a field.
        """
        try:
            key = (self, *sorted(changes.items()))
            found = _BUTS.get(key)
        except TypeError:
            key, found = None, None
        if found is None:
            found = dataclasses.replace(self, **changes)
            if key is not None:
                if len(_BUTS) >= _MAX_BUTS:
                    _BUTS.clear()
                _BUTS[key] = found
        return found

    def pipeline(
        self, program: Program, vertex_layouts: Sequence[VertexLayout] = (),
        bind_groups: Sequence[Sequence[BindingLayout]] = (),
        color_formats: tuple[TextureFormat, ...] = (TextureFormat.RGBA8_UNORM,),
        depth_format: Optional[TextureFormat] = None, samples: int = 1,
    ) -> PipelineDescription:
        """The :class:`~OpenGLContext.render.device.PipelineDescription` that draws with this state and ``program`` into the formats given."""
        return PipelineDescription(
            program, vertex_layouts, bind_groups, self.topology, self.cull, self.front_face, self.blend,
            self.depth, color_formats, depth_format, samples)


class StateCache(Protocol):
    """One context's pipeline state, kept, and applied by the calls that differ.

    ``before_change`` is called before the first call a change makes, so a pass that holds draws
    back (the mesh pool's queue) makes them in the state they were queued in.  A pass sets it for the
    frame and clears it after.
    """

    before_change: Optional[Callable[[], None]]

    def apply(self, state: PipelineState) -> None:
        """Make ``state`` the context's: a call for each field that differs from what the cache keeps."""

    def snapshot(self) -> PipelineState:
        """The state the context has; a field the cache holds no value for is read from the context."""

    def scoped(self, state: PipelineState) -> AbstractContextManager[None]:
        """``state`` applied for the block, and the state that was in force applied again after it, however it ends."""

    def forget(self) -> None:
        """Drop what the cache keeps, after something else changed the context's state."""

    def set_cull(self, cull: CullMode, front_face: Optional[FrontFace] = None) -> None:
        """Cull ``cull``, and wind ``front_face`` front where one is given."""

    def set_depth(self, depth: Optional[DepthState]) -> None:
        """Make ``depth`` the depth state: testing, writes, comparison and bias; None switches testing off, and with it writes and bias."""

    def set_depth_test(self, enabled: bool) -> None:
        """Switch depth testing on or off, leaving the depth mask, function and bias as they are."""

    def set_depth_write(self, write: bool) -> None:
        """Let draws write depth, or stop them, leaving the test, comparison and bias as they are."""

    def set_blend(self, blend: Optional[BlendState]) -> None:
        """Make ``blend`` the blend state; None switches blending off."""

    def set_color_mask(self, mask: ColorMask, attachment: Optional[int] = None) -> None:
        """Write ``mask`` on every attachment, or on ``attachment`` alone."""

    def set_stencil(self, stencil: Optional[StencilState]) -> None:
        """Make ``stencil`` the stencil state; None switches stencil testing off."""

    def set_viewport(self, x: int, y: int, width: int, height: int) -> None:
        """Map clip space to this rectangle of the framebuffer, in pixels from the lower left.  The call is made every time."""

    def viewport(self) -> tuple[int, int, int, int]:
        """The ``(x, y, width, height)`` of the viewport, from what the cache kept or from the context where it kept none."""
    def set_scissor(self, box: Optional[Sequence[int]]) -> None:
        """Clip draws to ``(x, y, width, height)``, or switch the scissor test off for None."""

    def scissor_test(self) -> bool:
        """Whether the scissor test is on."""

    def set_scissor_test(self, enabled: bool) -> None:
        """Switch the scissor test on or off, leaving the box as it is."""

    def scissor(self, x: int, y: int, width: int, height: int) -> AbstractContextManager[None]:
        """Draws clipped to the rectangle for the block; the test and box put back after it."""

    def set_blend_color(self, red: float, green: float, blue: float, alpha: float) -> None:
        """Set the constant colour the constant blend factors read, RGBA in 0 to 1."""

    def blend_color(self) -> tuple[float, float, float, float]:
        """The constant blend colour, as RGBA."""

    def set_line_width(self, width: float) -> None:
        """Set the width of lines in pixels, as ``glLineWidth`` does; the call is made every time and a width the context refuses raises the API's error."""

    def set_front_face(self, front_face: FrontFace) -> None:
        """Wind ``front_face`` front, leaving the cull mode as it is."""

    #: The framebuffer the window is drawn into: 0 unless the toolkit gives the context one of its own.
    default_framebuffer: int
    #: The window's :class:`~OpenGLContext.render.targets.RenderTarget`, made the first time it is asked for.
    window: Any
    #: The colour buffer of the default framebuffer that holds the finished frame, None until it has been asked for.
    presented: Optional[int]

    def bind_framebuffer(self, draw: int, read: Optional[int] = None) -> None:
        """Bind framebuffer ``draw`` to draw into and ``read`` (``draw`` where None) to read from; a call only for a binding that differs."""

    def bind_read_framebuffer(self, read: int) -> None:
        """Bind framebuffer ``read`` to read from."""

    def framebuffer(self) -> int:
        """The framebuffer drawn into, from what the cache keeps and from the context where it does not."""

    def read_framebuffer(self) -> int:
        """The framebuffer read from, as :meth:`framebuffer`."""

    def forget_framebuffers(self) -> None:
        """Drop the kept bindings and viewport, after a call of the API's own changed them."""

    def framebuffer_deleted(self, name: int) -> None:
        """Record that framebuffer ``name`` was deleted, which binds the default framebuffer in its place."""

    def clear(self, color: Optional[Sequence[float]] = None, depth: Optional[float] = None,
              stencil: Optional[int] = None) -> None:
        """Clear the bound framebuffer's colour, depth or stencil as ``glClear`` does; the scissor test and the masks apply."""

    def clear_attachments(self, colors: Sequence[tuple[int, Sequence[float]]], depth: Optional[float] = None,
                          stencil: Optional[int] = None, everything: bool = False) -> None:
        """Clear draw buffer ``index`` to RGBA for each ``(index, rgba)``, and depth and stencil, within the scissor box and past the masks.

        ``everything`` clears every draw buffer to the first colour and leaves the clear values it sets in the
        context; otherwise the context's clear values are left alone.
        """

    def clear_buffers(self, colors: Sequence[tuple[int, Sequence[float]]], depth: Optional[float] = None,
                      stencil: Optional[int] = None, everything: bool = False) -> None:
        """Clear draw buffer ``index`` to RGBA for each ``(index, rgba)``, and depth and stencil, whatever the masks and the scissor test say.

        ``everything`` clears every draw buffer to the first colour, as ``glClear`` does, which is how the default
        framebuffer is cleared.
        """


def cache() -> StateCache:
    """The pipeline state cache of the context the calling thread draws with.

    A thread with no open activation (see :mod:`OpenGLContext.render.backend`) is given a cache that
    keeps nothing, so it issues every call it is asked for.
    """
    from OpenGLContext.render.backend import current_state
    return cast(StateCache, current_state())



def set_viewport(x: int, y: int, width: int, height: int) -> None:
    """Set the viewport of the current context to the rectangle, in pixels from the lower left."""
    cache().set_viewport(x, y, width, height)


def viewport() -> tuple[int, int, int, int]:
    """The current context's viewport, ``(x, y, width, height)``."""
    return cache().viewport()


def set_scissor(box: Optional[Sequence[int]]) -> None:
    """Clip draws to ``(x, y, width, height)``, or switch the scissor test off for None."""
    cache().set_scissor(box)


def scissor(x: int, y: int, width: int, height: int) -> AbstractContextManager[None]:
    """Draws clipped to the rectangle for the block; the test and box are put back after it."""
    return cache().scissor(x, y, width, height)
