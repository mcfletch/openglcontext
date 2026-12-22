"""Render targets and passes: what the engine draws into, and how a draw begins and ends.

A :class:`RenderTarget` is a set of attachments: colour textures or renderbuffers and one depth
attachment, each a :class:`~OpenGLContext.render.device.TextureTarget` (a level and a layer of
a texture).  A pass begins on a target with :class:`~OpenGLContext.render.device.ColorOps` and
:class:`~OpenGLContext.render.device.DepthOps`: for each attachment, what happens to its
contents at the start (clear, keep, or leave undefined) and at the end (store, or discard).
That is WebGPU's render pass.  A GL-family backend makes the same object from a framebuffer:
beginning a pass binds it, sets its viewport and clears it, and ending the pass puts the
previous binding and viewport back, so a block that draws into a target leaves the context as it
found it however it ends.

The window is a target too (:func:`window_target`); its attachments are the platform's and its
size is the viewport.

Reads come from a target: :meth:`RenderTarget.read_color` and :meth:`RenderTarget.read_depth` wait
for the GPU, :meth:`RenderTarget.read_points` copies single texels into a staging buffer and
answers a :class:`~OpenGLContext.render.device.Readback` that the caller polls on later frames.

A target makes its API objects the first time a pass begins on it and checks the attachments are
a set the API can draw into once, at that point: :class:`~OpenGLContext.render.device.TargetIncomplete`
names the status.  Attachments are changed with :meth:`RenderTarget.set_color` and
:meth:`RenderTarget.set_depth`, which change a layer, a face or a level of the same texture with
one call and make the check again only where the texture or its format changed.

The module-level functions make objects on the current backend
(:func:`OpenGLContext.render.backend.current_gl`).  This module imports no graphics API.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Optional, Protocol

import numpy as np

from OpenGLContext.render.device import (
    ColorOps, DepthOps, FilterMode, Readback, Renderbuffer, TextureFormat, TextureTarget,
)

__all__ = [
    'Fence',
    'OcclusionQuery',
    'RenderPass',
    'RenderTarget',
    'TargetBackend',
    'TimerQuery',
    'adopt_target',
    'clear',
    'create_fence',
    'create_occlusion_queries',
    'create_renderbuffer',
    'create_target',
    'create_timer_queries',
    'delete_occlusion_queries',
    'delete_timer_queries',
    'current_target',
    'occlusion_queries_available',
    'timer_queries_available',
    'window_target',
]

#: ``(x, y, width, height)`` in texels, from the lower left.
Rect = tuple[int, int, int, int]


class RenderPass(Protocol):
    """One pass drawing into a target; ends with the ``with`` block or :meth:`end`.

    A pass ended sets the context's framebuffer binding and viewport back to what they were when it
    began, and does nothing the second time it is ended.
    """

    target: RenderTarget

    def __enter__(self) -> RenderPass:
        """This pass, already begun by :meth:`RenderTarget.begin`."""

    def __exit__(self, *exc: Any) -> None:
        """End the pass, whether the block raised or not."""

    def set_viewport(self, x: int, y: int, width: int, height: int) -> None:
        """Map clip space to this rectangle of the target, in texels, origin at the lower left."""

    def set_scissor(self, x: int, y: int, width: int, height: int) -> None:
        """Discard fragments outside this rectangle, in texels, origin at the lower left."""

    def clear_scissor(self) -> None:
        """Draw to the whole target again."""

    def clear(self, color: Optional[Sequence[float]] = None, depth: Optional[float] = None,
              stencil: Optional[int] = None, attachment: Optional[int] = None) -> None:
        """Clear the attachments named, within the scissor rectangle and as a draw's masks allow.

        This is a clear in the middle of a pass, for a view's rectangle; the start of a pass is
        cleared by its ops, whole and whatever the masks are.  ``color`` is RGBA for colour
        attachment ``attachment``, or for every one where that is None.
        """

    def switch(self, target: RenderTarget, colors: Sequence[ColorOps] = (), depth: Optional[DepthOps] = None, *,
               viewport: Optional[Rect] = None) -> None:
        """Continue the pass on ``target``, with the ops of :meth:`RenderTarget.begin`.

        What the pass drew into is finished as :meth:`end` would, and the binding and viewport that
        :meth:`end` puts back are still those the pass found when it began.  A run of passes that
        each draw what the one before made (a blur's steps) switches instead of ending and
        beginning, which restores and then binds again.
        """

    def end(self) -> None:
        """Finish the pass: discard what the ops say to, then put the previous binding and viewport back."""


class RenderTarget(Protocol):
    """The attachments of a pass; see the module's description."""

    label: str
    #: The colour attachments in the order a fragment shader writes them.
    colors: tuple[TextureTarget, ...]
    depth: Optional[TextureTarget]
    #: The size of the attachments; 0 by 0 for the window, which is as large as its viewport.
    width: int
    height: int
    samples: int
    #: The API's own name for the framebuffer where it names one, 0 until a pass has begun on the target; for code
    #: that calls the API itself.
    framebuffer: int

    def set_color(self, index: int, target: TextureTarget) -> None:
        """Make ``target`` colour attachment ``index``; ``IndexError`` where there is not an attachment ``index`` or one to add."""

    def set_depth(self, target: Optional[TextureTarget]) -> None:
        """Make ``target`` the depth attachment, or give the target none."""

    def check(self) -> None:
        """Make the target's API objects and check them now; :class:`~OpenGLContext.render.device.TargetIncomplete` names what is wrong."""

    def begin(self, colors: Sequence[ColorOps] = (), depth: Optional[DepthOps] = None, *,
              viewport: Optional[Rect] = None, frame: Any = None) -> RenderPass:
        """Begin a pass on this target.

        ``colors`` has one entry for each colour attachment, or one entry that is every attachment's,
        or none, which keeps every attachment's contents.  ``depth`` None keeps the depth
        attachment's contents.  ``viewport`` is where clip space lands; None is the whole target,
        or the viewport as it was for the window.  ``frame`` is the frame a WebGPU pass is recorded
        into, which a GL-family pass has no use for.
        """

    def read_color(self, x: int, y: int, width: int, height: int, attachment: int = 0,
                   floats: bool = False) -> np.ndarray:
        """A ``(height, width, 4)`` array of RGBA, bottom row first, waiting for the GPU.

        8-bit attachments read as ``uint8`` and ``floats`` reads as ``float32`` (the byte over 255 where
        the attachment is 8-bit).
        """

    def read_depth(self, x: int, y: int, width: int = 1, height: int = 1) -> np.ndarray:
        """A ``(height, width)`` float32 array of depth in 0 to 1, bottom row first, waiting for the GPU.

        An API that cannot read depth directly reads the depth attachment when it is a texture and
        answers 1.0, the far plane, when it is not.
        """

    def read_stencil(self, x: int, y: int, width: int = 1, height: int = 1) -> np.ndarray:
        """A ``(height, width)`` uint8 array of stencil indices, bottom row first, waiting for the GPU; ``DeviceUnavailable`` where the API cannot read stencil."""

    def depth_format(self) -> Optional[TextureFormat]:
        """The format the target's depth is stored in, or None where it has none or the API does not say.

        A depth blit between two targets is valid when their formats are equal, so a copy of this target's depth
        is made in this format.
        """

    def read_points(self, points: Sequence[tuple[int, int]], *, color: Optional[int] = 0,
                    depth: bool = False, frame: Any = None) -> Readback:
        """Copy the texels at ``points``, ``(x, y)`` inside the target, without waiting for the GPU.

        The :class:`~OpenGLContext.render.device.Readback` answers the reads in order: colour
        attachment ``color`` as ``(points, 4)`` (None for no colour), then, where ``depth``, the depth
        as ``(points, 1)`` float32.  ``ValueError`` for a point outside the target.  ``frame`` is the frame a
        WebGPU read is recorded in, which then completes after the frame is submitted; without one it
        reads at once.  A GL-family read ignores it.
        """

    def blit(self, destination: RenderTarget, source: Optional[Rect] = None,
             target: Optional[Rect] = None, *, color: bool = True, depth: bool = False,
             filter: FilterMode = FilterMode.NEAREST, attachment: int = 0, frame: Any = None) -> None:
        """Copy ``source`` of this target to ``target`` of ``destination``, scaling between the rectangles.

        Both default to the whole target.  ``color`` copies colour attachment ``attachment`` to the
        destination's first, ``depth`` copies the depth.  The scissor test does not clip it.  WebGPU records
        the copy in ``frame`` and copies rectangles of one size and format only.
        """

    def copy_color(self, texture: Any, x: int, y: int, width: int, height: int, *, attachment: int = 0,
                   level: int = 0, layer: int = 0) -> None:
        """Copy ``width`` by ``height`` texels at ``(x, y)`` of colour attachment ``attachment`` into mip ``level`` and ``layer`` of ``texture``.

        The window copies the buffer holding the finished frame.  The read buffer and the bindings that
        were current are put back.
        """

    def delete(self) -> None:
        """Free the target's API objects, in the context that made them; the attachments are the caller's."""


class Fence(Protocol):
    """A mark in the command stream that the GPU reaches when it has finished what was issued before it."""

    def ready(self) -> bool:
        """Whether the GPU has reached the mark, without waiting."""

    def wait(self, timeout: float = 1.0) -> bool:
        """Wait up to ``timeout`` seconds for the mark; whether it was reached."""

    def delete(self) -> None:
        """Free the fence; calling it again does nothing."""


class TimerQuery(Protocol):
    """One measurement of the GPU time a stretch of commands takes."""

    def begin(self) -> None:
        """Start timing; everything issued until :meth:`end` is measured."""

    def end(self) -> None:
        """Stop timing; the measurement is read once :meth:`ready` says it is there."""

    def ready(self) -> bool:
        """Whether :meth:`nanoseconds` answers without waiting for the GPU."""

    def nanoseconds(self) -> int:
        """The time the bracketed commands took on the GPU."""


class OcclusionQuery(Protocol):
    """Whether any sample of the draws bracketed by one begin and end passed the depth and stencil tests."""

    def begin(self) -> None:
        """Start the query; GL allows one occlusion query at a time."""

    def end(self) -> None:
        """Stop the query; the answer is read once :meth:`ready` says it is there."""

    def ready(self) -> bool:
        """Whether :meth:`passed` answers without waiting for the GPU."""

    def passed(self) -> bool:
        """Whether any sample of the bracketed draws passed; waits for the GPU where :meth:`ready` is false."""


class TargetBackend(Protocol):
    """What a GL-family backend makes targets, fences and queries with.

    Threading and context: every method runs on the thread that has the API's context current.  The framebuffer
    bindings and the viewport a target's passes set and restore are kept in the state cache of the context's
    activation (:func:`OpenGLContext.render.backend.current_state`); a thread with no activation of its own is given a
    cache that remembers no framebuffer binding, so ``current_target`` there asks the API each time.

    Errors: an attachment set the API cannot draw into raises :class:`~OpenGLContext.render.device.TargetIncomplete` at
    the first pass or :meth:`RenderTarget.check`, with the API's status in ``status``.  A feature the API lacks raises
    :class:`~OpenGLContext.render.device.DeviceUnavailable`.  Every other refusal is
    :attr:`~OpenGLContext.render.backend.GLFamilyBackend.api_error`.

    The caller guarantees the context is current and that the textures a target names belong to it.  The backend
    guarantees a pass restores the framebuffer binding and viewport it found, however the block that holds it ends.
    """

    def create_target(self, colors: Sequence[TextureTarget] = (), depth: Optional[TextureTarget] = None,
                      label: str = '') -> RenderTarget:
        """A target of these attachments; no framebuffer is made until a pass begins on it, so a target of no attachments is made and fails at its first pass."""

    def create_renderbuffer(self, width: int, height: int, format: TextureFormat, samples: int = 1) -> Renderbuffer:
        """Storage of ``format``, ``width`` by ``height`` texels and ``samples`` samples per texel, that a pass draws into and nothing samples.

        Made at once.  Its ``delete`` frees it and a second call does nothing.
        """

    def window_target(self) -> RenderTarget:
        """The current context's window as a target: its default framebuffer, made once for the context.

        Its attachments are the platform's, so ``set_color`` and ``set_depth`` on it raise ``TypeError``.  Its
        size is the window's viewport.
        """

    def adopt_target(self, framebuffer: int, width: int = 0, height: int = 0) -> RenderTarget:
        """A target for the framebuffer of GL name ``framebuffer`` that another library made.

        ``width`` and ``height`` are its size in texels, 0 where the caller does not know.  Deleting the target
        leaves the framebuffer, and its attachments cannot be changed through the engine.
        """

    def current_target(self) -> RenderTarget:
        """A target for the framebuffer bound to draw to now, whoever bound it; where a pass that draws into a target of its own puts the result back."""

    def clear(self, color: Optional[Sequence[float]] = None, depth: Optional[float] = None,
              stencil: Optional[int] = None) -> None:
        """Clear the bound framebuffer, within the scissor rectangle and past the write masks.

        ``color`` is RGBA in 0 to 1 and clears every colour buffer the framebuffer draws to; ``depth`` is in 0 to 1;
        ``stencil`` is an integer.  What is None is left alone.  The clear values this sets stay in the context.
        """

    def create_fence(self) -> Fence:
        """A fence at the end of the commands issued so far on the current context."""

    def timer_queries_available(self) -> bool:
        """Whether the current context measures GPU time: False on OpenGL ES, which has no elapsed-time query."""

    def create_timer_queries(self, count: int) -> list[TimerQuery]:
        """``count`` timer queries on the current context; :class:`~OpenGLContext.render.device.DeviceUnavailable` where :meth:`timer_queries_available` is False.

        One query is timing at a time on a context.
        """

    def delete_timer_queries(self, queries: Sequence[TimerQuery]) -> None:
        """Delete the queries :meth:`create_timer_queries` made; an empty sequence makes no call."""

    def occlusion_queries_available(self) -> bool:
        """Whether the current context answers whether any sample of a draw passed: desktop GL 3.3 and OpenGL ES 3.0 do."""

    def create_occlusion_queries(self, count: int) -> list[OcclusionQuery]:
        """``count`` occlusion queries on the current context; :class:`~OpenGLContext.render.device.DeviceUnavailable` where :meth:`occlusion_queries_available` is False.

        One query is active at a time on a context.
        """

    def delete_occlusion_queries(self, queries: Sequence[OcclusionQuery]) -> None:
        """Delete the queries :meth:`create_occlusion_queries` made; an empty sequence makes no call."""


def _current() -> TargetBackend:
    """The current backend; its module imports this one for the protocols, so it is found at the call."""
    from OpenGLContext.render.backend import current_gl

    return current_gl()


def create_target(colors: Sequence[TextureTarget] = (), depth: Optional[TextureTarget] = None,
                  label: str = '') -> RenderTarget:
    """A target of these attachments on the current backend; nothing is made in the API until a pass begins on it."""
    return _current().create_target(colors, depth, label)


def create_renderbuffer(width: int, height: int, format: TextureFormat, samples: int = 1) -> Renderbuffer:
    """Storage of ``format`` that a pass draws into and nothing samples, on the current backend."""
    return _current().create_renderbuffer(width, height, format, samples)


def window_target() -> RenderTarget:
    """The current context's window as a target: its default framebuffer."""
    return _current().window_target()


def adopt_target(framebuffer: int, width: int = 0, height: int = 0) -> RenderTarget:
    """A target for the framebuffer of GL name ``framebuffer`` that another library made; the target does not delete it."""
    return _current().adopt_target(framebuffer, width, height)


def current_target() -> RenderTarget:
    """The target bound now, whoever bound it: where a pass that draws into a target of its own puts the result back."""
    return _current().current_target()


def clear(color: Optional[Sequence[float]] = None, depth: Optional[float] = None,
          stencil: Optional[int] = None) -> None:
    """Clear the bound target's colour, depth or stencil, within the scissor rectangle and as the masks allow."""
    _current().clear(color, depth, stencil)


def create_fence() -> Fence:
    """A fence at the end of the commands issued so far on the current context."""
    return _current().create_fence()


def timer_queries_available() -> bool:
    """Whether the current context measures GPU time."""
    return _current().timer_queries_available()


def create_timer_queries(count: int) -> list[TimerQuery]:
    """``count`` timer queries on the current context; ``DeviceUnavailable`` where it measures no time."""
    return _current().create_timer_queries(count)


def delete_timer_queries(queries: Sequence[TimerQuery]) -> None:
    """Delete the queries made by :func:`create_timer_queries`."""
    _current().delete_timer_queries(queries)


def occlusion_queries_available() -> bool:
    """Whether the current context answers whether any sample of a draw passed."""
    return _current().occlusion_queries_available()


def create_occlusion_queries(count: int) -> list[OcclusionQuery]:
    """``count`` occlusion queries on the current context; ``DeviceUnavailable`` where it has none."""
    return _current().create_occlusion_queries(count)


def delete_occlusion_queries(queries: Sequence[OcclusionQuery]) -> None:
    """Delete the queries made by :func:`create_occlusion_queries`."""
    _current().delete_occlusion_queries(queries)
