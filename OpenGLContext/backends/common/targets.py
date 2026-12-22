"""Render targets, fences and timer queries on a GL-family API, over one binding.

Desktop OpenGL and OpenGL ES make framebuffers, renderbuffers, fences and queries with the
same calls under the same names.  :class:`TargetKit` holds those calls for one API: the backend
passes it its own binding module (``OpenGL.GL`` or ``OpenGL.GLES3``) and the few things the two
differ in, so the logic is written once and neither backend imports the other.  This module
imports no graphics API.  The protocols are in :mod:`OpenGLContext.render.targets`.

A :class:`Target` is a framebuffer made the first time a pass begins on it.  Beginning a pass
binds it, sets the viewport, attaches what changed since the last pass, checks completeness when
the textures or formats changed and clears what the ops say to.  The previous framebuffer binding
and viewport are kept by the context's :class:`~OpenGLContext.backends.common.state.GLStateCache`,
so beginning and ending a pass ask the driver nothing once a frame has asked for them.
"""
from __future__ import annotations

import contextlib
import ctypes
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.backends.common.immediate import draw_buffers
from OpenGLContext.backends.common.resources import ResourceKit, Texture
from OpenGLContext.backends.common.state import GLStateCache
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render.depthprobe import decode_depth
from OpenGLContext.render.device import (
    ALL_LAYERS, BufferHint, BufferUsage, ColorOps, DeviceUnavailable, DepthOps, FilterMode, LoadOp, Readback, StoreOp,
    TargetIncomplete, TextureFormat, TextureKind, TextureTarget,
)

__all__ = ['Fence', 'OcclusionQuery', 'Renderbuffer', 'RenderPass', 'Target', 'TargetKit', 'TimerQuery']

#: Names of the statuses ``glCheckFramebufferStatus`` answers, resolved in the binding where it has them.
_STATUS_NAMES = (
    'FRAMEBUFFER_UNDEFINED', 'FRAMEBUFFER_INCOMPLETE_ATTACHMENT', 'FRAMEBUFFER_INCOMPLETE_MISSING_ATTACHMENT',
    'FRAMEBUFFER_INCOMPLETE_DRAW_BUFFER', 'FRAMEBUFFER_INCOMPLETE_READ_BUFFER', 'FRAMEBUFFER_UNSUPPORTED',
    'FRAMEBUFFER_INCOMPLETE_MULTISAMPLE', 'FRAMEBUFFER_INCOMPLETE_LAYER_TARGETS',
    'FRAMEBUFFER_INCOMPLETE_DIMENSIONS',
)

#: How many staging buffers a target keeps for its point reads.
_POOL = 4

#: A wait for a read that has not landed times out after this many seconds.
_READ_TIMEOUT = 30.0

#: Formats a point read takes as floats; the rest are read as bytes.
_FLOAT_FORMATS = frozenset(fmt for fmt in TextureFormat if fmt.value.endswith(('float', 'uint')) and not fmt.is_depth)


#: The depth formats by (depth bits, stencil bits, floating point), as :meth:`Target.depth_format` reads them from an attachment.
_DEPTH_FORMATS = {
    (16, 0, False): TextureFormat.DEPTH16,
    (24, 0, False): TextureFormat.DEPTH24,
    (24, 8, False): TextureFormat.DEPTH24_STENCIL8,
    (32, 0, True): TextureFormat.DEPTH32_FLOAT,
}


class Renderbuffer:
    """GL renderbuffer storage: a target of a pass that no shader samples."""

    __slots__ = ('_kit', 'id', 'width', 'height', 'format', 'samples', 'layers', 'mip_levels', 'cube', 'depth')

    def __init__(self, kit: TargetKit, width: int, height: int, format: TextureFormat, samples: int = 1) -> None:
        api = kit.api
        internal = kit.resources.formats.get(format)
        if internal is None:
            raise DeviceUnavailable('this API has no %s renderbuffer' % (format.value,))
        self._kit = kit
        self.width, self.height, self.format, self.samples = int(width), int(height), format, int(samples)
        self.layers, self.mip_levels, self.cube, self.depth = 0, 1, False, 1
        self.id = int(api.glGenRenderbuffers(1))
        api.glBindRenderbuffer(api.GL_RENDERBUFFER, self.id)
        if self.samples > 1:
            api.glRenderbufferStorageMultisample(api.GL_RENDERBUFFER, self.samples, internal[0], self.width, self.height)
        else:
            api.glRenderbufferStorage(api.GL_RENDERBUFFER, internal[0], self.width, self.height)
        api.glBindRenderbuffer(api.GL_RENDERBUFFER, 0)

    def __repr__(self) -> str:
        return '<Renderbuffer %d %dx%d %s>' % (self.id, self.width, self.height, self.format.value)

    def delete(self) -> None:
        """Delete the storage; calling it again does nothing."""
        if self.id:
            api = self._kit.api
            api.glDeleteRenderbuffers(1, np.array([self.id], dtype=np.uint32))
            self.id = 0


class Fence:
    """A GL sync object at the end of the commands issued when it was made."""

    __slots__ = ('_api', '_sync')

    def __init__(self, api: Any) -> None:
        self._api = api
        self._sync: Any = api.glFenceSync(api.GL_SYNC_GPU_COMMANDS_COMPLETE, 0)

    def ready(self) -> bool:
        """Whether the GPU has reached the fence; flushes the commands so it will."""
        if self._sync is None:
            return True
        api = self._api
        status = api.glClientWaitSync(self._sync, api.GL_SYNC_FLUSH_COMMANDS_BIT, 0)
        return status in (api.GL_ALREADY_SIGNALED, api.GL_CONDITION_SATISFIED)

    def wait(self, timeout: float = 1.0) -> bool:
        """Wait up to ``timeout`` seconds, in slices of one second, for the GPU to reach the fence."""
        if self._sync is None:
            return True
        api = self._api
        deadline = time.monotonic() + timeout
        while True:
            remaining = max(0.0, deadline - time.monotonic())
            slice_ns = int(min(remaining, 1.0) * 1e9)
            status = api.glClientWaitSync(self._sync, api.GL_SYNC_FLUSH_COMMANDS_BIT, slice_ns)
            if status in (api.GL_ALREADY_SIGNALED, api.GL_CONDITION_SATISFIED):
                return True
            if status != api.GL_TIMEOUT_EXPIRED or remaining <= 0.0:
                return False

    def delete(self) -> None:
        """Delete the sync object; calling it again does nothing."""
        sync, self._sync = self._sync, None
        if sync is not None:
            self._api.glDeleteSync(sync)


class TimerQuery:
    """One ``GL_TIME_ELAPSED`` query."""

    __slots__ = ('_api', '_target', 'id')

    def __init__(self, api: Any, target: int, name: int) -> None:
        self._api = api
        self._target = target
        self.id = name

    def begin(self) -> None:
        """Start timing; GL allows one timer query at a time."""
        self._api.glBeginQuery(self._target, self.id)

    def end(self) -> None:
        """Stop timing."""
        self._api.glEndQuery(self._target)

    def ready(self) -> bool:
        """Whether the GPU has finished what was bracketed."""
        return bool(int(self._api.glGetQueryObjectuiv(self.id, self._api.GL_QUERY_RESULT_AVAILABLE)))

    def nanoseconds(self) -> int:
        """The time the bracketed commands took on the GPU; waits for it where it is not ready."""
        return int(self._api.glGetQueryObjectui64v(self.id, self._api.GL_QUERY_RESULT))


class OcclusionQuery:
    """One ``GL_ANY_SAMPLES_PASSED`` query."""

    __slots__ = ('_api', '_target', 'id')

    def __init__(self, api: Any, target: int, name: int) -> None:
        self._api = api
        self._target = target
        self.id = name

    def begin(self) -> None:
        """Start the query; GL allows one occlusion query at a time."""
        self._api.glBeginQuery(self._target, self.id)

    def end(self) -> None:
        """Stop the query."""
        self._api.glEndQuery(self._target)

    def ready(self) -> bool:
        """Whether the GPU has finished what was bracketed."""
        return bool(int(self._api.glGetQueryObjectuiv(self.id, self._api.GL_QUERY_RESULT_AVAILABLE)))

    def passed(self) -> bool:
        """Whether any sample of the bracketed draws passed; waits for the GPU where it is not ready."""
        return bool(int(self._api.glGetQueryObjectuiv(self.id, self._api.GL_QUERY_RESULT)))


class TargetKit:
    """Makes the target objects of one GL-family binding.

    ``api`` is the binding module and ``resources`` its :class:`~OpenGLContext.backends.common.resources.ResourceKit`.
    ``es`` says the API is OpenGL ES, which reads no depth with ``glReadPixels`` (a depth texture is read through
    ``depth_probe``, the backend's probe factory) and which a pass invalidates a discarded attachment on, for
    tiled GPUs.  ``read_depth`` reads the depth of the bound framebuffer where the API can.
    """

    def __init__(self, api: Any, resources: ResourceKit, *, es: bool = False,
                 depth_probe: Optional[Callable[[], Any]] = None) -> None:
        self.api = api
        self.resources = resources
        self.es = es
        self.depth_probe = depth_probe
        self.statuses = {int(getattr(api, 'GL_' + name)): name for name in _STATUS_NAMES if hasattr(api, 'GL_' + name)}
        self.timer_target: Optional[int] = getattr(api, 'GL_TIME_ELAPSED', None)
        self.occlusion_target: Optional[int] = getattr(api, 'GL_ANY_SAMPLES_PASSED', None)
        #: The cache each thread uses where its own context is not this API's.
        self._scratch = threading.local()

    # -- the context's state ----------------------------------------------------------------------

    def cache(self) -> GLStateCache:
        """The calling thread's context's state cache where it is this API's; a cache of the kit's own, remembering nothing, otherwise."""
        found = render_backend.current_state()
        if getattr(found, 'api', None) is self.api:
            return found  # type: ignore[no-any-return]  # the thread's cache is the one the backend made
        own = getattr(self._scratch, 'cache', None)
        if own is None:
            own = self._scratch.cache = GLStateCache(self.api)
        own.forget_framebuffers()
        return own

    def presented_buffer(self, cache: GLStateCache) -> int:
        """The colour buffer of the default framebuffer that holds the finished frame: ``GL_BACK``, or ``GL_FRONT`` where there is no back buffer.

        The default framebuffer is asked which buffers it has and not whether it is double buffered: an EGL window
        surface reports ``GL_DOUBLEBUFFER`` false and still keeps its colour buffer in ``GL_BACK``, and naming a
        buffer that is not there is ``GL_INVALID_OPERATION``.  OpenGL ES names its one colour buffer ``GL_BACK`` and
        has no ``GL_FRONT``.  Asked once for a context.
        """
        api = self.api
        found = cache.presented
        if found is None:
            if self.es:
                found = int(api.GL_BACK)
            else:
                cache.bind_read_framebuffer(0)
                attachment = api.glGetFramebufferAttachmentParameteriv(
                    api.GL_READ_FRAMEBUFFER, api.GL_BACK_LEFT, api.GL_FRAMEBUFFER_ATTACHMENT_OBJECT_TYPE)
                found = int(api.GL_FRONT if int(attachment) == int(api.GL_NONE) else api.GL_BACK)
            cache.presented = found
        return found

    # -- making -----------------------------------------------------------------------------------

    def create_target(self, colors: Sequence[TextureTarget] = (), depth: Optional[TextureTarget] = None,
                      label: str = '') -> Target:
        """A target of these attachments; no GL object is made until a pass begins on it."""
        return Target(self, colors, depth, label)

    def create_renderbuffer(self, width: int, height: int, format: TextureFormat, samples: int = 1) -> Renderbuffer:
        """Renderbuffer storage of ``format``."""
        return Renderbuffer(self, width, height, format, samples)

    def window_target(self) -> Target:
        """The window's framebuffer as a target, made once for the context."""
        cache = self.cache()
        if cache.window is None or cache.window._kit is not self:
            cache.window = ExternalTarget(self, None, label='window')
        return cache.window  # type: ignore[no-any-return]  # the cache's slot holds what is put there

    def adopt_target(self, framebuffer: int, width: int = 0, height: int = 0) -> Target:
        """A target for framebuffer ``framebuffer``, made by another library; deleting the target leaves it."""
        return ExternalTarget(self, int(framebuffer), width, height, label='framebuffer %d' % (framebuffer,))

    def current_target(self) -> Target:
        """A target for the framebuffer bound to draw to now."""
        return self.adopt_target(self.cache().framebuffer())

    def clear(self, color: Optional[Sequence[float]] = None, depth: Optional[float] = None,
              stencil: Optional[int] = None) -> None:
        """Clear the bound framebuffer; the scissor test and the masks apply."""
        self.cache().clear(color, depth, stencil)

    def create_fence(self) -> Fence:
        """A fence at the end of the commands issued so far."""
        return Fence(self.api)

    def timer_queries_available(self) -> bool:
        """Whether this context has the entry points of a GPU time measurement."""
        api = self.api
        if self.timer_target is None:
            return False
        return all(bool(getattr(api, name, None)) for name in (
            'glGenQueries', 'glBeginQuery', 'glEndQuery', 'glGetQueryObjectuiv', 'glGetQueryObjectui64v', 'glDeleteQueries'))

    def create_timer_queries(self, count: int) -> list[TimerQuery]:
        """``count`` timer queries; ``DeviceUnavailable`` where the API cannot time the GPU."""
        if not self.timer_queries_available():
            raise DeviceUnavailable('this API measures no GPU time')
        assert self.timer_target is not None
        names = self.api.glGenQueries(count)
        names = [int(names)] if np.ndim(names) == 0 else [int(name) for name in names]
        return [TimerQuery(self.api, self.timer_target, name) for name in names]

    def delete_timer_queries(self, queries: Sequence[TimerQuery]) -> None:
        """Delete the queries."""
        if queries:
            self.api.glDeleteQueries(len(queries), np.array([query.id for query in queries], dtype=np.uint32))


    def occlusion_queries_available(self) -> bool:
        """Whether this context has the entry points of an any-samples-passed query."""
        api = self.api
        if self.occlusion_target is None:
            return False
        return all(bool(getattr(api, name, None)) for name in (
            'glGenQueries', 'glBeginQuery', 'glEndQuery', 'glGetQueryObjectuiv', 'glDeleteQueries'))

    def create_occlusion_queries(self, count: int) -> list[OcclusionQuery]:
        """``count`` occlusion queries; ``DeviceUnavailable`` where the API has none."""
        if not self.occlusion_queries_available():
            raise DeviceUnavailable('this API has no occlusion queries')
        assert self.occlusion_target is not None
        names = self.api.glGenQueries(count)
        names = [int(names)] if np.ndim(names) == 0 else [int(name) for name in names]
        return [OcclusionQuery(self.api, self.occlusion_target, name) for name in names]

    def delete_occlusion_queries(self, queries: Sequence[OcclusionQuery]) -> None:
        """Delete the queries."""
        if queries:
            self.api.glDeleteQueries(len(queries), np.array([query.id for query in queries], dtype=np.uint32))


def _operations(colors: Sequence[ColorOps], count: int) -> Sequence[ColorOps]:
    """One op for each of ``count`` colour attachments: ``colors`` as given, one entry repeated, or none."""
    if not colors or count == 0:
        return ()
    if len(colors) == count:
        return colors
    if len(colors) == 1:
        return tuple(colors) * count
    raise ValueError('a pass on %d colour attachments has %d colour ops: give one for each, or one for all' % (count, len(colors)))


class RenderPass:
    """A pass on a :class:`Target`; ends with the ``with`` block or :meth:`end`."""

    __slots__ = ('target', '_cache', '_before', '_discard', '_live')

    def __init__(self, target: Target, cache: GLStateCache, before: tuple[int, int, tuple[int, int, int, int]],
                 discard: tuple[int, ...]) -> None:
        self.target = target
        self._cache = cache
        self._before = before
        self._discard = discard
        self._live = True

    def __enter__(self) -> RenderPass:
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.end()

    def set_viewport(self, x: int, y: int, width: int, height: int) -> None:
        """Map clip space to this rectangle of the target."""
        self._cache.set_viewport(x, y, width, height)

    def set_scissor(self, x: int, y: int, width: int, height: int) -> None:
        """Discard fragments outside this rectangle."""
        self._cache.set_scissor((x, y, width, height))

    def clear_scissor(self) -> None:
        """Draw to the whole target again."""
        self._cache.set_scissor(None)

    def clear(self, color: Optional[Sequence[float]] = None, depth: Optional[float] = None,
              stencil: Optional[int] = None, attachment: Optional[int] = None) -> None:
        """Clear the attachments named, within the scissor rectangle and as the masks allow."""
        target = self.target
        if color is None:
            colors: list[tuple[int, Sequence[float]]] = []
        elif attachment is None:
            colors = [(index, color) for index in range(target._colour_count())]
        else:
            colors = [(attachment, color)]
        self._cache.clear_attachments(colors, depth, stencil, target._external)

    def _invalidate(self) -> None:
        """Invalidate the attachments the ops discard, where that helps, while their framebuffer is bound."""
        if self._discard:
            cache = self._cache
            api = cache.api
            cache._flush()
            api.glInvalidateFramebuffer(api.GL_FRAMEBUFFER, len(self._discard), list(self._discard))
            self._discard = ()

    def switch(self, target: Target, colors: Sequence[ColorOps] = (), depth: Optional[DepthOps] = None, *,
               viewport: Optional[tuple[int, int, int, int]] = None) -> None:
        """Continue the pass on ``target`` with ``colors`` and ``depth`` as the ops of ``begin`` say, with no restore between.

        What the pass drew into is finished as :meth:`end` would, and the binding and viewport the pass
        puts back at its end are still those it found when it began.
        """
        if not self._live:
            raise RuntimeError('the pass has ended')
        self._invalidate()
        discard = target._start(self._cache, colors, depth, viewport)
        self.target = target
        self._discard = discard

    def end(self) -> None:
        """Invalidate the attachments the ops discard, where that helps, and put the previous binding and viewport back."""
        if not self._live:
            return
        self._live = False
        cache = self._cache
        self._invalidate()
        draw, read, viewport = self._before
        cache.bind_framebuffer(draw, read)
        cache.set_viewport(*viewport)


class Target:
    """A set of attachments drawn into through one GL framebuffer; see :mod:`OpenGLContext.render.targets`."""

    def __init__(self, kit: TargetKit, colors: Sequence[TextureTarget], depth: Optional[TextureTarget],
                 label: str = '') -> None:
        self._kit = kit
        self.label = label
        self.colors: tuple[TextureTarget, ...] = tuple(colors)
        self.depth = depth
        self.width = self.height = 0
        self.samples = 1
        self._measure()
        #: The framebuffer's GL name; 0 until the first pass.
        self._fbo = 0
        #: ``{attachment point: what is attached}``, to attach only what changed.  The object is part of it: a name
        #: the driver hands out again names another image.
        self._attached: dict[int, tuple[Any, ...]] = {}
        self._dirty = True
        #: Draw buffers in use, and the colour attachment read from (-1 for none); a new framebuffer has one of each.
        self._draw_count = 1
        self._read_slot = 0
        #: What the last completeness check covered; a different set is checked again.
        self._checked: Optional[tuple[Any, ...]] = None
        self._probe: Any = None
        self._pool: list[Any] = []
        #: Whether the framebuffer is not the engine's own, and is cleared as its draw buffers say.
        self._external = False

    def __repr__(self) -> str:
        return '<Target %r %d colours %dx%d>' % (self.label, len(self.colors), self.width, self.height)

    @property
    def framebuffer(self) -> int:
        """The framebuffer's GL name, 0 until a pass has begun on the target."""
        return self._fbo

    # -- attachments ------------------------------------------------------------------------------

    def _measure(self) -> None:
        first = self.colors[0] if self.colors else self.depth
        if first is not None:
            self.width, self.height = first.size
            self.samples = max(1, int(getattr(first.texture, 'samples', 1)))

    def set_color(self, index: int, target: TextureTarget) -> None:
        """Make ``target`` colour attachment ``index``."""
        if not 0 <= index <= len(self.colors):
            raise IndexError('colour attachment %d: the target has %d' % (index, len(self.colors)))
        found = list(self.colors)
        found[index:index + 1] = [target]
        self.colors = tuple(found)
        self._measure()
        self._dirty = True

    def set_depth(self, target: Optional[TextureTarget]) -> None:
        """Make ``target`` the depth attachment, or give the target none."""
        self.depth = target
        self._measure()
        self._dirty = True

    def _point(self, target: TextureTarget) -> int:
        api = self._kit.api
        format = getattr(target.texture, 'format', None)
        return int(api.GL_DEPTH_STENCIL_ATTACHMENT if format is not None and format.has_stencil else api.GL_DEPTH_ATTACHMENT)

    def _attach_one(self, point: int, target: Optional[TextureTarget]) -> None:
        api = self._kit.api
        attached = self._attached
        if target is None:
            if point in attached:
                api.glFramebufferRenderbuffer(api.GL_FRAMEBUFFER, point, api.GL_RENDERBUFFER, 0)
                del attached[point]
            return
        texture = target.texture
        if isinstance(texture, Renderbuffer):
            found: tuple[Any, ...] = ('renderbuffer', texture.id, texture)
            if attached.get(point) != found:
                api.glFramebufferRenderbuffer(api.GL_FRAMEBUFFER, point, api.GL_RENDERBUFFER, texture.id)
        else:
            if not isinstance(texture, Texture):
                raise TypeError('%r is not a texture of this backend' % (texture,))
            kind, name, level, layer = texture.kind, texture.id, target.level, target.layer
            found = (kind, name, level, layer, texture)
            if attached.get(point) != found:
                if layer == ALL_LAYERS:
                    if not getattr(api, 'glFramebufferTexture', None):
                        raise DeviceUnavailable('this API cannot attach every layer of a texture to a target')
                    api.glFramebufferTexture(api.GL_FRAMEBUFFER, point, name, level)
                elif kind is TextureKind.CUBE:
                    api.glFramebufferTexture2D(api.GL_FRAMEBUFFER, point, api.GL_TEXTURE_CUBE_MAP_POSITIVE_X + layer, name, level)
                elif kind in (TextureKind.TEXTURE_2D_ARRAY, TextureKind.CUBE_ARRAY, TextureKind.TEXTURE_3D):
                    api.glFramebufferTextureLayer(api.GL_FRAMEBUFFER, point, name, level, layer)
                elif kind is TextureKind.MULTISAMPLE_2D:
                    api.glFramebufferTexture2D(api.GL_FRAMEBUFFER, point, api.GL_TEXTURE_2D_MULTISAMPLE, name, level)
                else:
                    api.glFramebufferTexture2D(api.GL_FRAMEBUFFER, point, api.GL_TEXTURE_2D, name, level)
        attached[point] = found

    def _attach(self) -> None:
        """Attach what changed to the bound framebuffer, set its buffers, and check it where the set of textures changed."""
        api = self._kit.api
        colour0 = int(api.GL_COLOR_ATTACHMENT0)
        wanted = {colour0 + index for index in range(len(self.colors))}
        for index, target in enumerate(self.colors):
            self._attach_one(colour0 + index, target)
        for point in [p for p in self._attached if colour0 <= p < colour0 + 32 and p not in wanted]:
            self._attach_one(point, None)
        depth_point = self._point(self.depth) if self.depth is not None else None
        for point in (int(api.GL_DEPTH_ATTACHMENT), int(api.GL_DEPTH_STENCIL_ATTACHMENT)):
            if point != depth_point:
                self._attach_one(point, None)
        if self.depth is not None:
            assert depth_point is not None
            self._attach_one(depth_point, self.depth)
        count = len(self.colors)
        if count != self._draw_count:
            if count == 0:
                api.glDrawBuffers(1, draw_buffers([api.GL_NONE]))
                api.glReadBuffer(api.GL_NONE)
                self._read_slot = -1
            else:
                api.glDrawBuffers(count, draw_buffers([colour0 + index for index in range(count)]))
                if self._read_slot == -1:
                    api.glReadBuffer(api.GL_COLOR_ATTACHMENT0)
                    self._read_slot = 0
            self._draw_count = count
        shape = tuple((point, found[0], found[1]) for point, found in sorted(self._attached.items()))
        formats = tuple(getattr(t.texture, 'format', None) for t in (*self.colors, *((self.depth,) if self.depth else ())))
        key = (shape, formats)
        if key != self._checked:
            status = int(api.glCheckFramebufferStatus(api.GL_FRAMEBUFFER))
            if status != int(api.GL_FRAMEBUFFER_COMPLETE):
                name = self._kit.statuses.get(status, '0x%x' % status)
                raise TargetIncomplete(
                    'the target %r is incomplete (%s): %d colour attachments%s'
                    % (self.label, name, len(self.colors), ' and a depth attachment' if self.depth else ''), name)
            self._checked = key
        self._dirty = False

    def _colour_count(self) -> int:
        return len(self.colors)

    def _name(self, cache: GLStateCache) -> int:
        """The framebuffer, made and with its attachments current, and bound to draw and read."""
        fbo = self._fbo
        if not fbo:
            fbo = self._fbo = int(self._kit.api.glGenFramebuffers(1))
        cache.bind_framebuffer(fbo)
        if self._dirty:
            self._attach()
        return fbo

    def check(self) -> None:
        """Make the framebuffer and check it now; the binding that was current is put back."""
        cache = self._kit.cache()
        before = (cache.framebuffer(), cache.read_framebuffer())
        try:
            self._name(cache)
        finally:
            cache.bind_framebuffer(*before)

    # -- passes -----------------------------------------------------------------------------------

    def begin(self, colors: Sequence[ColorOps] = (), depth: Optional[DepthOps] = None, *,
              viewport: Optional[tuple[int, int, int, int]] = None, frame: Any = None) -> RenderPass:
        """Begin a pass; see :meth:`OpenGLContext.render.targets.RenderTarget.begin`."""
        cache = self._kit.cache()
        before = (cache.framebuffer(), cache.read_framebuffer(), cache.viewport())
        try:
            discard = self._start(cache, colors, depth, viewport)
        except BaseException:
            cache.bind_framebuffer(before[0], before[1])
            raise
        return RenderPass(self, cache, before, discard)

    def _start(self, cache: GLStateCache, colors: Sequence[ColorOps], depth: Optional[DepthOps],
               viewport: Optional[tuple[int, int, int, int]]) -> tuple[int, ...]:
        """Bind the framebuffer, attach what changed, set the viewport and clear; the attachments the ops discard, on ES."""
        ops = _operations(colors, self._colour_count())
        self._name(cache)
        if viewport is None and self.width:
            viewport = (0, 0, self.width, self.height)
        if viewport is not None:
            cache.set_viewport(*viewport)
        self._clear(cache, ops, depth)
        return self._discards(ops, depth) if self._kit.es else ()

    def _clear(self, cache: GLStateCache, ops: Sequence[ColorOps], depth: Optional[DepthOps]) -> None:
        clears = [(index, op.clear) for index, op in enumerate(ops) if op.load is LoadOp.CLEAR]
        depth_value = stencil_value = None
        if depth is not None and depth.load is LoadOp.CLEAR:
            depth_value = depth.clear
            stencil_value = depth.stencil_clear
        if clears or depth_value is not None or stencil_value is not None:
            cache.clear_buffers(clears, depth_value, stencil_value, self._external)

    def _discards(self, ops: Sequence[ColorOps], depth: Optional[DepthOps]) -> tuple[int, ...]:
        api = self._kit.api
        points = [int(api.GL_COLOR_ATTACHMENT0) + index for index, op in enumerate(ops) if op.store is StoreOp.DISCARD]
        if depth is not None and depth.store is StoreOp.DISCARD and self.depth is not None:
            points.append(self._point(self.depth))
        return tuple(points)

    # -- reading ----------------------------------------------------------------------------------

    def _select_read(self, attachment: int) -> None:
        api = self._kit.api
        if self._read_slot != attachment:
            api.glReadBuffer(api.GL_COLOR_ATTACHMENT0 + attachment)
            self._read_slot = attachment

    def _reading(self, cache: GLStateCache, attachment: Optional[int]) -> int:
        """Bind the framebuffer, with colour attachment ``attachment`` the one read; the framebuffer's name."""
        name = self._name(cache)
        if attachment is not None:
            if not 0 <= attachment < max(len(self.colors), 1):
                raise IndexError('colour attachment %d: the target has %d' % (attachment, len(self.colors)))
            self._select_read(attachment)
        return name

    @contextlib.contextmanager
    def _read_scope(self, cache: GLStateCache, attachment: Optional[int]) -> Iterator[int]:
        """The framebuffer bound to read from, with ``attachment`` read, and the bindings before it put back after."""
        before = (cache.framebuffer(), cache.read_framebuffer())
        try:
            yield self._reading(cache, attachment)
        finally:
            cache.bind_framebuffer(*before)

    def copy_color(self, texture: Texture, x: int, y: int, width: int, height: int, *, attachment: int = 0,
                   level: int = 0, layer: int = 0) -> None:
        """Copy ``width`` by ``height`` texels at ``(x, y)`` of colour attachment ``attachment`` into mip ``level`` of ``texture``."""
        with self._read_scope(self._kit.cache(), attachment if self.colors or self._colour_count() else None):
            texture.copy_from_framebuffer(x, y, width, height, level=level, layer=layer)

    def read_color(self, x: int, y: int, width: int, height: int, attachment: int = 0,
                   floats: bool = False) -> np.ndarray:
        """RGBA of a rectangle, bottom row first; see :meth:`OpenGLContext.render.targets.RenderTarget.read_color`."""
        api = self._kit.api
        format = getattr(self.colors[attachment].texture, 'format', None) if self.colors else None
        as_float = format in _FLOAT_FORMATS
        with self._read_scope(self._kit.cache(), attachment if self.colors else None):
            raw = api.glReadPixels(x, y, width, height, api.GL_RGBA, api.GL_FLOAT if as_float else api.GL_UNSIGNED_BYTE)
        pixels = np.frombuffer(raw, dtype=np.float32 if as_float else np.uint8).reshape(height, width, 4)
        if floats and not as_float:
            return pixels.astype(np.float32) / 255.0
        return pixels.copy()

    def _probe_for(self) -> Any:
        if self._probe is None:
            if self._kit.depth_probe is None:
                raise DeviceUnavailable('this API has no depth probe')
            self._probe = self._kit.depth_probe()
        return self._probe

    def _readable_depth_texture(self) -> Optional[int]:
        """The GL name of the depth texture on an API that reads depth only from one, None where there is none."""
        depth = self.depth
        if depth is None or not isinstance(depth.texture, Texture):
            return None
        return int(depth.texture.id)

    def read_depth(self, x: int, y: int, width: int = 1, height: int = 1) -> np.ndarray:
        """Depth of a rectangle, bottom row first; see :meth:`OpenGLContext.render.targets.RenderTarget.read_depth`."""
        api = self._kit.api
        cache = self._kit.cache()
        before = (cache.framebuffer(), cache.read_framebuffer())
        try:
            self._reading(cache, None)
            if not self._kit.es:
                raw = api.glReadPixels(x, y, width, height, api.GL_DEPTH_COMPONENT, api.GL_FLOAT)
                return np.frombuffer(raw, dtype=np.float32).reshape(height, width).copy()
            texture = self._readable_depth_texture()
            if texture is None:
                return np.ones((height, width), dtype=np.float32)
            points = [(x + column, y + row) for row in range(height) for column in range(width)]
            values = self._probe_for().read(texture, points)
            cache.forget_framebuffers()
            return np.asarray(values, dtype=np.float32).reshape(height, width)
        finally:
            cache.bind_framebuffer(*before)

    def read_stencil(self, x: int, y: int, width: int = 1, height: int = 1) -> np.ndarray:
        """Stencil indices of a rectangle, bottom row first; ``DeviceUnavailable`` on an API that cannot read stencil."""
        api = self._kit.api
        if self._kit.es:
            raise DeviceUnavailable('OpenGL ES cannot read the stencil buffer back')
        with self._read_scope(self._kit.cache(), None):
            raw = api.glReadPixels(x, y, width, height, api.GL_STENCIL_INDEX, api.GL_UNSIGNED_BYTE)
        return np.frombuffer(raw, dtype=np.uint8).reshape(height, width).copy()

    def depth_format(self) -> Optional[TextureFormat]:
        """The format of the depth the target reads, from its attachment; None where the API cannot say or it is none of the sized depth formats."""
        api = self._kit.api
        with self._read_scope(self._kit.cache(), None) as name:
            attachment = api.GL_DEPTH if name == 0 else api.GL_DEPTH_ATTACHMENT

            def parameter(which: int) -> int:
                return int(np.ravel(api.glGetFramebufferAttachmentParameteriv(
                    api.GL_READ_FRAMEBUFFER, attachment, which))[0])
            depth = parameter(api.GL_FRAMEBUFFER_ATTACHMENT_DEPTH_SIZE)
            stencil = parameter(api.GL_FRAMEBUFFER_ATTACHMENT_STENCIL_SIZE)
            floating = parameter(api.GL_FRAMEBUFFER_ATTACHMENT_COMPONENT_TYPE) == int(api.GL_FLOAT)
        return _DEPTH_FORMATS.get((depth, stencil, floating))

    def _take_buffer(self, nbytes: int) -> Any:
        for index, held in enumerate(self._pool):
            if held.size >= nbytes:
                return self._pool.pop(index)
        return self._kit.resources.create_buffer(BufferUsage.PIXEL_PACK, size=max(nbytes, 256), hint=BufferHint.READBACK)

    def _give_buffer(self, buffer: Any) -> None:
        if len(self._pool) < _POOL:
            self._pool.append(buffer)
        else:
            buffer.delete()

    def read_points(self, points: Sequence[tuple[int, int]], *, color: Optional[int] = 0,
                    depth: bool = False, frame: Any = None) -> Readback:
        """Copy single texels into staging buffers; see :meth:`OpenGLContext.render.targets.RenderTarget.read_points`."""
        api = self._kit.api
        spots = [(int(x), int(y)) for x, y in points]
        if self.width and any(not (0 <= x < self.width and 0 <= y < self.height) for x, y in spots):
            raise ValueError('a point is outside the %dx%d target: %s' % (self.width, self.height, spots))
        count = len(spots)
        cache = self._kit.cache()
        before = (cache.framebuffer(), cache.read_framebuffer())
        reads: list[tuple[Any, str, int]] = []
        try:
            self._reading(cache, color)
            if color is not None:
                format = getattr(self.colors[color].texture, 'format', None) if self.colors else None
                as_float = format in _FLOAT_FORMATS
                each = 16 if as_float else 4
                buffer = self._take_buffer(count * each)
                buffer.bind()
                for index, (x, y) in enumerate(spots):
                    api.glReadPixels(x, y, 1, 1, api.GL_RGBA, api.GL_FLOAT if as_float else api.GL_UNSIGNED_BYTE,
                                     ctypes.c_void_p(index * each))
                buffer.unbind()
                reads.append((buffer, 'float' if as_float else 'byte', count))
            if depth:
                reads.append(self._read_depth_points(cache, spots))
        except BaseException:
            for buffer, _kind, _count in reads:
                if buffer is not None:
                    self._give_buffer(buffer)
            raise
        finally:
            cache.bind_framebuffer(*before)
        return PointRead(self, self._kit.create_fence(), reads)

    def _read_depth_points(self, cache: GLStateCache, spots: list[tuple[int, int]]) -> tuple[Any, str, int]:
        api = self._kit.api
        count = len(spots)
        if not self._kit.es:
            buffer = self._take_buffer(count * 4)
            buffer.bind()
            for index, (x, y) in enumerate(spots):
                api.glReadPixels(x, y, 1, 1, api.GL_DEPTH_COMPONENT, api.GL_FLOAT, ctypes.c_void_p(index * 4))
            buffer.unbind()
            return buffer, 'depth', count
        texture = self._readable_depth_texture()
        if texture is None:
            return None, 'far', count
        # One probe draw puts every sample's depth in a row of RGBA8 pixels, which is read as colour.
        found = self._probe_for().draw(texture, spots)
        cache.forget_framebuffers()
        buffer = self._take_buffer(found * 4)
        buffer.bind()
        api.glReadBuffer(api.GL_COLOR_ATTACHMENT0)
        api.glReadPixels(0, 0, found, 1, api.GL_RGBA, api.GL_UNSIGNED_BYTE, ctypes.c_void_p(0))
        buffer.unbind()
        return buffer, 'packed', count

    # -- copying ----------------------------------------------------------------------------------

    def blit(self, destination: Target, source: Optional[tuple[int, int, int, int]] = None,
             target: Optional[tuple[int, int, int, int]] = None, *, color: bool = True, depth: bool = False,
             filter: FilterMode = FilterMode.NEAREST, attachment: int = 0, frame: Any = None) -> None:
        """Copy a rectangle to ``destination``; see :meth:`OpenGLContext.render.targets.RenderTarget.blit`."""
        api = self._kit.api
        cache = self._kit.cache()
        before = (cache.framebuffer(), cache.read_framebuffer())
        sx, sy, sw, sh = source if source is not None else (0, 0, self.width, self.height)
        if target is not None:
            dx, dy, dw, dh = target
        else:
            dw, dh = (destination.width, destination.height) if destination.width else (sw, sh)
            dx = dy = 0
        mask = 0
        if color:
            mask |= int(api.GL_COLOR_BUFFER_BIT)
        if depth:
            mask |= int(api.GL_DEPTH_BUFFER_BIT)
        scissored = cache.scissor_test()
        try:
            source_name = self._reading(cache, attachment if color and self.colors else None)
            cache.bind_framebuffer(destination._name(cache), source_name)
            if scissored:
                cache.set_scissor_test(False)
            cache._flush()
            api.glBlitFramebuffer(
                sx, sy, sx + sw, sy + sh, dx, dy, dx + dw, dy + dh, mask,
                api.GL_LINEAR if filter is FilterMode.LINEAR else api.GL_NEAREST)
        finally:
            if scissored:
                cache.set_scissor_test(True)
            cache.bind_framebuffer(*before)

    # -- lifetime ---------------------------------------------------------------------------------

    def delete(self) -> None:
        """Delete the framebuffer, the probe and the staging buffers; the attachments are the caller's."""
        fbo, self._fbo = self._fbo, 0
        if fbo:
            cache = self._kit.cache()
            cache.framebuffer_deleted(fbo)
            self._kit.api.glDeleteFramebuffers(1, np.array([fbo], dtype=np.uint32))
        self._attached.clear()
        self._dirty = True
        self._checked = None
        self._draw_count, self._read_slot = 1, 0
        probe, self._probe = self._probe, None
        if probe is not None:
            probe.release()
        pool, self._pool = self._pool, []
        for buffer in pool:
            buffer.delete()


class ExternalTarget(Target):
    """A framebuffer another library made, or the window's: its attachments are not the engine's to change."""

    def __init__(self, kit: TargetKit, framebuffer: Optional[int], width: int = 0, height: int = 0,
                 label: str = '') -> None:
        super().__init__(kit, (), None, label)
        self._external = True
        self._named = framebuffer
        self.width, self.height = int(width), int(height)

    def _colour_count(self) -> int:
        return 1

    @property
    def framebuffer(self) -> int:
        """The GL name of the framebuffer, 0 for the window."""
        return 0 if self._named is None else self._named

    def set_color(self, index: int, target: TextureTarget) -> None:
        raise TypeError('the attachments of %s are not changed through the engine' % (self.label,))

    def set_depth(self, target: Optional[TextureTarget]) -> None:
        raise TypeError('the attachments of %s are not changed through the engine' % (self.label,))

    def _name(self, cache: GLStateCache) -> int:
        fbo = cache.default_framebuffer if self._named is None else self._named
        cache.bind_framebuffer(fbo)
        return fbo

    def _select(self, name: int, cache: GLStateCache, attachment: Optional[int]) -> None:
        """Read the buffer holding the finished frame of the default framebuffer, or a colour attachment of another.

        The framebuffer's attachments are not the engine's, so what it reads is set each time.
        """
        api = self._kit.api
        api.glReadBuffer(self._kit.presented_buffer(cache) if name == 0 else api.GL_COLOR_ATTACHMENT0 + (attachment or 0))

    def _reading(self, cache: GLStateCache, attachment: Optional[int]) -> int:
        name = self._name(cache)
        self._select(name, cache, attachment)
        return name

    @contextlib.contextmanager
    def _read_scope(self, cache: GLStateCache, attachment: Optional[int]) -> Iterator[int]:
        api = self._kit.api
        before = (cache.framebuffer(), cache.read_framebuffer())
        try:
            name = self._name(cache)
            kept = int(np.ravel(api.glGetIntegerv(api.GL_READ_BUFFER))[0])
            self._select(name, cache, attachment)
            try:
                yield name
            finally:
                api.glReadBuffer(kept)
        finally:
            cache.bind_framebuffer(*before)

    def delete(self) -> None:
        """Release the probe and staging buffers; the framebuffer is not the target's."""
        self._fbo = 0
        super().delete()

    def _discards(self, ops: Sequence[ColorOps], depth: Optional[DepthOps]) -> tuple[int, ...]:
        api = self._kit.api
        points = [int(api.GL_COLOR)] if ops and ops[0].store is StoreOp.DISCARD else []
        if depth is not None and depth.store is StoreOp.DISCARD:
            points.append(int(api.GL_DEPTH))
        return tuple(points)

    def _readable_depth_texture(self) -> Optional[int]:
        return None


class PointRead(Readback):
    """Texels copied into staging buffers, readable once a fence says the GPU has finished the copy."""

    def __init__(self, target: Target, fence: Fence, reads: list[tuple[Any, str, int]]) -> None:
        self._target = target
        self._fence: Optional[Fence] = fence
        self._reads = reads

    def ready(self) -> bool:
        """Whether :meth:`result` returns without waiting for the GPU."""
        return self._fence is None or self._fence.ready()

    def result(self) -> list[np.ndarray]:
        """The reads in order, waiting for the GPU where it has not finished; ``TimeoutError`` where it does not finish."""
        fence = self._fence
        if fence is None:
            raise RuntimeError('the readback was released or already read')
        if not fence.wait(_READ_TIMEOUT):
            self.release()
            raise TimeoutError('the GPU did not finish copying the texels within %g seconds' % (_READ_TIMEOUT,))
        found: list[np.ndarray] = []
        for buffer, kind, count in self._reads:
            if kind == 'far':
                found.append(np.ones((count, 1), dtype=np.float32))
            elif kind == 'byte':
                found.append(np.frombuffer(buffer.read(0, count * 4), dtype=np.uint8).reshape(count, 4).copy())
            elif kind == 'float':
                found.append(np.frombuffer(buffer.read(0, count * 16), dtype=np.float32).reshape(count, 4).copy())
            elif kind == 'depth':
                found.append(np.frombuffer(buffer.read(0, count * 4), dtype=np.float32).reshape(count, 1).copy())
            else:
                values = decode_depth(buffer.read(0, count * 4), count=count)
                found.append(np.asarray(values, dtype=np.float32).reshape(count, 1))
        self.release()
        return found

    def release(self) -> None:
        """Give the staging buffers back without reading them; safe after :meth:`result`."""
        fence, self._fence = self._fence, None
        if fence is not None:
            fence.delete()
        reads, self._reads = self._reads, []
        for buffer, _kind, _count in reads:
            if buffer is not None:
                self._target._give_buffer(buffer)
