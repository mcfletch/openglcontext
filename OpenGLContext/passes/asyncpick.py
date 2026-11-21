"""Non-blocking (asynchronous) pick readback for :class:`SelectionMixin`.

A synchronous ``glReadPixels`` under a pick sample stalls the CPU on the GPU. This
mixin instead reads each sample's object-id and depth into a pooled Pixel Pack
Buffer, fences it, and dispatches the resolved events a frame later once the fence
has signalled. :class:`SelectionMixin` inherits it, so ``self`` is the pass. The
pick *policy* lives in :mod:`selection`; this module holds the PBO/fence plumbing.

Also home to :meth:`_AsyncPickMixin._dispatchPickEvent`, the one place the
``setObjectPaths``/``viewCoordinate``/matrix event-population sequence lives — the
sync MRT path, the legacy per-pick path and the async resolve path all funnel
through it so the three cannot drift.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Optional

import ctypes

import numpy as np

from OpenGL.GL import (
    GL_ALREADY_SIGNALED, GL_COLOR_ATTACHMENT0, GL_COLOR_ATTACHMENT1, GL_CONDITION_SATISFIED,
    GL_DEPTH_COMPONENT, GL_FLOAT, GL_MAP_READ_BIT, GL_PIXEL_PACK_BUFFER,
    GL_READ_FRAMEBUFFER, GL_READ_FRAMEBUFFER_BINDING, GL_RGBA, GL_STREAM_READ,
    GL_SYNC_FLUSH_COMMANDS_BIT, GL_SYNC_GPU_COMMANDS_COMPLETE, GL_TIMEOUT_EXPIRED,
    GL_UNSIGNED_BYTE,
    glBindBuffer, glBindFramebuffer, glBufferData, glClientWaitSync, glDeleteBuffers,
    glDeleteSync, glFenceSync, glGenBuffers, glGetIntegerv, glMapBufferRange, glReadBuffer,
    glReadPixels, glUnmapBuffer,
)
from OpenGLContext.render.depthprobe import decode_depth
from OpenGLContext.arrays import frombuffer
from OpenGLContext.passes.disposal import PassResources
import logging

if TYPE_CHECKING:
    from OpenGLContext.passes.selectionbuffers import SelectionBufferFBO

log = logging.getLogger(__name__)


class _AsyncPickMixin(PassResources):
    """Async PBO-fenced pick readback + the shared pick-event dispatch helper."""

    use_async_pick: bool = True
    _async_batches: Optional[list] = None
    _pbo_free: Optional[list] = None
    _ASYNC_MAX_INFLIGHT = 4
    #: A blocking resolve waits for a pick's fence in slices of this many
    #: nanoseconds, up to this many slices, before it drops the pick.
    _FENCE_WAIT_SLICE_NS = 1_000_000_000
    _FENCE_WAIT_SLICES = 30

    if TYPE_CHECKING:
        matrix: Any
        modelView: Any
        projection: Any
        viewport: Any

        def _getSelectionBuffer(self) -> "SelectionBufferFBO": ...

    @staticmethod
    def _dispatchPickEvent(mode: Any, event: Any, object_paths: list,
                           x: float, y: float, depth: float,
                           matrix: Any, projection: Any, viewport: Any,
                           layer: Any = None) -> None:
        """Populate a pick event and hand it to the context.

        ``object_paths`` is the already-formed list passed to
        ``event.setObjectPaths`` (the callers differ on how they wrap a hit path,
        so they form it and this only sets it), keeping the three pick paths in
        lock-step for every other field. ``layer`` is the X3D layer the event
        was resolved through, None for layer 0 and a scene without layers.
        """
        event.setObjectPaths(object_paths)
        event.viewCoordinate = x, y, depth
        event.modelViewMatrix = matrix
        event.projectionMatrix = projection
        event.viewport = viewport
        event.layer = layer
        if hasattr(mode.context, 'ProcessEvent'):
            mode.context.ProcessEvent(event)

    def _pickCamera(self, event: Any) -> tuple[Any, Any, Any]:
        """``(modelview, projection, viewport)`` of the view ``event`` is resolved through.

        The camera's own matrices rather than ``self.matrix``, which the
        traversal rewrites for every node it visits: by dispatch time it holds
        whatever was drawn last, and every picked point would come back in that
        node's local space. With several views on screen it is the camera of
        the view the event was made in, so an unprojected point lands where
        that view shows it.
        """
        frame_for = getattr(self, 'frameForEvent', None)
        frame = frame_for(event) if frame_for is not None else None
        if frame is None:
            return self.modelView, self.projection, self.viewport
        return frame.modelView, frame.projection, frame.rect

    def _pickResolver(self, event: Any) -> Callable[[Any, float, float, float],
                                                    tuple[float, tuple[Any, Any, Any], Any]]:
        """How a pick of ``event`` is resolved, from the frame as it is now

        A callable of (path, x, y, depth) answering (depth, (modelview,
        projection, viewport), layer). In a scene drawn as layers it is the
        layer that drew the path's
        (:meth:`~OpenGLContext.passes.layerpass.LayeringPassMixin.layerPickResolver`);
        otherwise the view's camera (:meth:`_pickCamera`) with the depth read.
        """
        layered = getattr(self, 'layerPickResolver', None)
        found = layered(event) if layered is not None else None
        if found is not None:
            resolver: Callable[[Any, float, float, float],
                               tuple[float, tuple[Any, Any, Any], Any]] = found
            return resolver
        camera = self._pickCamera(event)

        def resolve(_path: Any, _x: float, _y: float,
                    depth: float) -> tuple[float, tuple[Any, Any, Any], Any]:
            return depth, camera, None

        return resolve

    def disposeResources(self) -> None:
        """Delete the pooled pack buffers and the fences of picks in flight.

        A pick still in flight is dropped rather than delivered: its ids
        name paths of the scene the pass is being disposed of with.
        """
        batches, self._async_batches = self._async_batches or [], None
        pool, self._pbo_free = self._pbo_free or [], None
        buffers = [pid for pid, _capacity in pool]
        for batch in batches:
            buffers.extend((batch['id_pid'], batch['dz_pid']))
            try:
                glDeleteSync(batch['fence'])
            except Exception:
                log.debug('deleting a pick fence failed', exc_info=True)
        if buffers:
            try:
                glDeleteBuffers(len(buffers), buffers)
            except Exception:
                log.debug('deleting the pick buffers failed', exc_info=True)
        super().disposeResources()

    def _acquirePBO(self, nbytes: int) -> tuple[int, int]:
        """Get a pooled Pixel Pack Buffer of at least nbytes (id, capacity)."""
        pool = self._pbo_free
        if pool is None:
            pool = self._pbo_free = []
        for i, (pid, cap) in enumerate(pool):
            if cap >= nbytes:
                pool.pop(i)
                return pid, cap
        pid = int(glGenBuffers(1))
        cap = max(nbytes, 256)
        glBindBuffer(GL_PIXEL_PACK_BUFFER, pid)
        glBufferData(GL_PIXEL_PACK_BUFFER, cap, None, GL_STREAM_READ)
        glBindBuffer(GL_PIXEL_PACK_BUFFER, 0)
        return pid, cap

    def _releasePBO(self, pid: int, cap: int) -> None:
        if self._pbo_free is None:
            self._pbo_free = []
        self._pbo_free.append((pid, cap))

    def submitAsyncPicks(self, mode: Any, events: dict, id_map: dict) -> None:
        """Issue async reads of object-id + depth under each pick sample.

        Reads from the MRT selection FBO (which now holds this frame's render)
        into pooled PBOs and records a fence; the batch is resolved by
        drainAsyncPicks on a later frame. Must run after the selection buffer
        has been rendered this frame.
        """
        if not events:
            return
        sb = self._getSelectionBuffer()
        ready = sb.readyFramebuffer
        if ready is None:
            return

        samples, evs, inb = [], [], []
        for e in events.values():
            x, y = e.getPickPoint()
            x, y = int(x), int(y)
            samples.append((x, y))
            evs.append(e)
            inb.append(0 <= x < sb.width and 0 <= y < sb.height)
        n = len(samples)

        id_pid, id_cap = self._acquirePBO(n * 4)
        dz_pid, dz_cap = self._acquirePBO(n * 4)

        prev = int(glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING))
        glBindFramebuffer(GL_READ_FRAMEBUFFER, ready)
        try:
            glReadBuffer(GL_COLOR_ATTACHMENT1)
            glBindBuffer(GL_PIXEL_PACK_BUFFER, id_pid)
            for i, (x, y) in enumerate(samples):
                if inb[i]:
                    glReadPixels(x, y, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE,
                                 ctypes.c_void_p(i * 4))
            depth_texture = sb.depth_texture
            depth_packed = depth_texture is not None
            if depth_texture is not None:
                # ES cannot read depth: one probe draw puts every sample's depth
                # in a row of RGBA8 pixels, which is read into the PBO as colour.
                count = sb.depth_probe().draw(
                    depth_texture, [s if ok else (0, 0) for s, ok in zip(samples, inb)])
                glBindBuffer(GL_PIXEL_PACK_BUFFER, dz_pid)
                glReadBuffer(GL_COLOR_ATTACHMENT0)
                glReadPixels(0, 0, count, 1, GL_RGBA, GL_UNSIGNED_BYTE, ctypes.c_void_p(0))
            else:
                glBindBuffer(GL_PIXEL_PACK_BUFFER, dz_pid)
                for i, (x, y) in enumerate(samples):
                    if inb[i]:
                        glReadPixels(x, y, 1, 1, GL_DEPTH_COMPONENT, GL_FLOAT,
                                     ctypes.c_void_p(i * 4))
            glBindBuffer(GL_PIXEL_PACK_BUFFER, 0)
        finally:
            glBindFramebuffer(GL_READ_FRAMEBUFFER, prev)

        fence = glFenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0)
        if self._async_batches is None:
            self._async_batches = []
        self._async_batches.append({
            'events': evs, 'samples': samples, 'inb': inb, 'n': n,
            'id_pid': id_pid, 'id_cap': id_cap,
            'dz_pid': dz_pid, 'dz_cap': dz_cap, 'depth_packed': depth_packed,
            'fence': fence, 'id_map': id_map,
            # Each event's cameras as they were when this frame was drawn, not
            # as they are when the batch resolves a frame or more later.
            'resolvers': [self._pickResolver(e) for e in evs],
        })
        # Keep the in-flight queue bounded: if the GPU falls behind, block on the
        # oldest so events still get delivered and PBOs are recycled.
        while len(self._async_batches) > self._ASYNC_MAX_INFLIGHT:
            self._resolveBatch(mode, self._async_batches.pop(0), block=True)
        if self._async_batches:
            self._askForDelivery(mode)

    def _askForDelivery(self, mode: Any) -> None:
        """Ask the context for another frame, because a batch is waiting on one.

        A batch is dispatched by :meth:`drainAsyncPicks`, which runs inside a
        render. An application that renders only when something changed has
        nothing to change while the pick is in flight, so without this the click
        waits for whatever unrelated event next asks for a frame -- and arrives
        when the pointer happens to move, seconds after the button went down.
        The request stops as soon as the queue empties, so a loop with no picks
        outstanding still goes quiet.
        """
        context = getattr(mode, 'context', None)
        trigger = getattr(context, 'triggerRedraw', None)
        if trigger is not None:
            trigger(0)

    def flushAsyncPicks(self, mode: Any = None) -> int:
        """Deliver every pick still in flight, waiting for the GPU, and say how many.

        :meth:`drainAsyncPicks` delivers only what the GPU has already
        finished, which is what keeps a frame from stalling on a readback.  A
        caller that has to act on a pick before it goes on -- a click that
        chooses what to do next, a test asserting the click arrived -- cannot
        wait an unknown number of frames for that, because how many it takes is
        a property of the machine's load rather than of the program.

        Call it with the context current, after the frame that took the click.

        ``mode`` is the render mode the events are dispatched through, and
        defaults to this pass.
        """
        batches = self._async_batches or []
        self._async_batches = []
        for batch in batches:
            self._resolveBatch(mode if mode is not None else self, batch,
                               block=True)
        return len(batches)

    def drainAsyncPicks(self, mode: Any) -> None:
        """Dispatch any batches whose fence has signalled (non-blocking)."""
        batches = self._async_batches
        if not batches:
            return
        remaining = []
        for b in batches:
            status = glClientWaitSync(b['fence'], GL_SYNC_FLUSH_COMMANDS_BIT, 0)
            if status in (GL_ALREADY_SIGNALED, GL_CONDITION_SATISFIED):
                self._resolveBatch(mode, b, block=False)
            else:
                remaining.append(b)
        self._async_batches = remaining
        if remaining:
            self._askForDelivery(mode)

    def _readPBO(self, pid: int, n: int) -> np.ndarray:
        """Copy n*4 bytes out of a Pixel Pack Buffer as a uint8 array."""
        glBindBuffer(GL_PIXEL_PACK_BUFFER, pid)
        ptr = glMapBufferRange(GL_PIXEL_PACK_BUFFER, 0, n * 4, GL_MAP_READ_BIT)
        try:
            if ptr is None:                  # the driver would not map the buffer
                return frombuffer(bytes(n * 4), dtype='B').copy()
            raw = (ctypes.c_ubyte * (n * 4)).from_address(int(ptr))
            data = frombuffer(bytes(raw), dtype='B').copy()
        finally:
            glUnmapBuffer(GL_PIXEL_PACK_BUFFER)
            glBindBuffer(GL_PIXEL_PACK_BUFFER, 0)
        return data

    def _waitForFence(self, fence: Any) -> bool:
        """Whether ``fence`` signalled, waiting for it in one-second slices.

        A slice that expires means the GPU is still busy, which on a loaded
        machine can last several seconds, so the wait goes on for up to
        ``_FENCE_WAIT_SLICES`` of them. ``GL_WAIT_FAILED`` ends it at once.
        """
        for _slice in range(self._FENCE_WAIT_SLICES):
            status = glClientWaitSync(fence, GL_SYNC_FLUSH_COMMANDS_BIT,
                                      self._FENCE_WAIT_SLICE_NS)
            if status in (GL_ALREADY_SIGNALED, GL_CONDITION_SATISFIED):
                return True
            if status != GL_TIMEOUT_EXPIRED:
                return False
        return False

    def _resolveBatch(self, mode: Any, b: dict, block: bool = False) -> None:
        """Read a batch's PBOs back to the CPU and dispatch its pick events."""
        if block and not self._waitForFence(b['fence']):
            # The GPU write has not landed, so the PBO holds no ids; dispatching
            # them would report a click on nothing.
            log.warning(
                "pick fence did not signal; dropping batch of %d event(s) "
                "rather than dispatch ids that were never written", b['n'])
            return
        n = b['n']
        # Read the PBOs by mapping them; glGetBufferSubData returns zeroes with
        # this PyOpenGL build, whereas glMapBufferRange gives the real bytes.
        ids = self._readPBO(b['id_pid'], n).view('<u4')
        raw_depth = self._readPBO(b['dz_pid'], n)
        if b.get('depth_packed'):
            dz = decode_depth(bytes(raw_depth), count=n)
        else:
            dz = raw_depth.view('<f4')

        id_map = b['id_map'] or {}
        for i, event in enumerate(b['events']):
            if b['inb'][i]:
                obj_id = int(ids[i])       # RGBA8 little-endian == 32-bit id
                depth = float(dz[i])
            else:
                obj_id, depth = 0, 1.0
            path = id_map.get(obj_id, [])
            x, y = b['samples'][i]
            depth, (modelview, projection, viewport), layer = b['resolvers'][i](
                path, x, y, depth)
            self._dispatchPickEvent(
                mode, event, [path] if path else [[]], x, y, depth,
                modelview, projection, viewport, layer=layer)

        glDeleteSync(b['fence'])
        self._releasePBO(b['id_pid'], b['id_cap'])
        self._releasePBO(b['dz_pid'], b['dz_cap'])
