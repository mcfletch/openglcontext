"""Non-blocking (asynchronous) pick readback for :class:`SelectionMixin`.

A synchronous read under a pick sample stalls the CPU on the GPU. This
mixin instead has the selection buffer's target copy each sample's object-id and depth
into staging memory (:meth:`~OpenGLContext.render.targets.RenderTarget.read_points`),
and dispatches the resolved events a frame later once the read says it is ready.
:class:`SelectionMixin` inherits it, so ``self`` is the pass. The pick *policy* lives
in :mod:`selection`; this module holds the batches in flight.

Also home to :meth:`_AsyncPickMixin._dispatchPickEvent`, the one place the
``setObjectPaths``/``viewCoordinate``/matrix event-population sequence lives — the
sync MRT path, the legacy per-pick path and the async resolve path all funnel
through it so the three cannot drift.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Optional

import numpy as np

from OpenGLContext.passes.disposal import PassResources
import logging

if TYPE_CHECKING:
    from OpenGLContext.passes.selectionbuffers import SelectionBufferFBO

log = logging.getLogger(__name__)


class _AsyncPickMixin(PassResources):
    """Async PBO-fenced pick readback + the shared pick-event dispatch helper."""

    use_async_pick: bool = True
    _async_batches: Optional[list] = None
    _ASYNC_MAX_INFLIGHT = 4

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
        """Release the reads of picks in flight.

        A pick still in flight is dropped rather than delivered: its ids
        name paths of the scene the pass is being disposed of with.
        """
        batches, self._async_batches = self._async_batches or [], None
        for batch in batches:
            try:
                batch['read'].release()
            except Exception:
                log.debug('releasing a pick read failed', exc_info=True)
        super().disposeResources()

    def submitAsyncPicks(self, mode: Any, events: dict, id_map: dict) -> None:
        """Issue async reads of object-id + depth under each pick sample.

        Reads from the MRT selection FBO (which now holds this frame's render)
        into staging memory; the batch is resolved by
        drainAsyncPicks on a later frame. Must run after the selection buffer
        has been rendered this frame.
        """
        if not events:
            return
        sb = self._getSelectionBuffer()
        if sb.readyFramebuffer is None or sb.target is None:
            return

        samples, evs, inb = [], [], []
        for e in events.values():
            x, y = e.getPickPoint()
            x, y = int(x), int(y)
            samples.append((x, y))
            evs.append(e)
            inb.append(0 <= x < sb.width and 0 <= y < sb.height)
        n = len(samples)

        # The ids of attachment 1 and the depth under every sample, copied into staging
        # memory the GPU fills while the frame goes on. A sample outside the buffer reads
        # the texel at the origin and is answered as no object.
        read = sb.target.read_points(
            [s if ok else (0, 0) for s, ok in zip(samples, inb)], color=1, depth=True)
        if self._async_batches is None:
            self._async_batches = []
        self._async_batches.append({
            'events': evs, 'samples': samples, 'inb': inb, 'n': n,
            'read': read, 'id_map': id_map,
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
        """Dispatch any batches whose reads have finished (non-blocking)."""
        batches = self._async_batches
        if not batches:
            return
        remaining = []
        for b in batches:
            if b['read'].ready():
                self._resolveBatch(mode, b, block=False)
            else:
                remaining.append(b)
        self._async_batches = remaining
        if remaining:
            self._askForDelivery(mode)

    def _resolveBatch(self, mode: Any, b: dict, block: bool = False) -> None:
        """Take a batch's texels and dispatch its pick events.

        A blocking resolve waits for the GPU, and drops the batch where it does not finish.
        """
        n = b['n']
        try:
            id_texels, depth_texels = b['read'].result()
        except TimeoutError:
            # The GPU write has not landed, so the staging memory holds no ids; dispatching
            # them would report a click on nothing.
            log.warning(
                "pick read did not finish; dropping batch of %d event(s) "
                "rather than dispatch ids that were never written", n)
            return
        ids = np.ascontiguousarray(id_texels).view('<u4').reshape(n)
        dz = depth_texels[:, 0]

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
