"""The picks of a device pass: the ids drawn under the pointer, the reads of them in flight and the delivery of their
events.

:class:`DevicePicks` keeps the pick target and the batches the GPU has not finished.
"""

from __future__ import annotations

import functools
import logging
from collections.abc import Callable, Sequence
from typing import Any, NamedTuple, Optional, cast

import numpy as np

from OpenGLContext.passes.device import nodedrawers, frameparts, picktargets, framescene
from OpenGLContext.passes.device.framedraws import Draw, Planned
from OpenGLContext.passes.device.sharedstate import FrameState
from OpenGLContext.render.device import Device, RenderPassEncoder

log = logging.getLogger(__name__)


class _PickBatch(NamedTuple):
    """The pointer events of one frame and the texels under them, which the GPU is still reading.

    The camera is the frame's, not the one a later frame has when the batch is delivered.
    """

    events: list[Any]
    read: picktargets.PickRead
    points: list[tuple[int, int]]
    paths: list[Any]
    model_view: np.ndarray
    projection: np.ndarray
    viewport: tuple[int, int, int, int]
    #: For a frame of several parts, each part with its camera's model-view and projection, bottom first.
    parts: Sequence[tuple[frameparts.Part, np.ndarray, np.ndarray]] = ()


def _pick_record(pick: Callable[[RenderPassEncoder, nodedrawers.NodeTarget, int], None], ident: int,
                 encoder: RenderPassEncoder, target: nodedrawers.NodeTarget) -> None:
    """Record a layer node's draw into the pick pass, writing ``ident``, its place in the frame's table of paths."""
    pick(encoder, target, ident)


class DevicePicks:
    """The pointer events of a pass's frames, held until the GPU has read what is under them."""

    #: The picks in flight past which the oldest is waited for, so that events are delivered and staging buffers return.
    MAX_PICKS_IN_FLIGHT = 4

    def __init__(self, state: FrameState) -> None:
        self.state = state
        self.target: Optional[picktargets.Targets] = None
        #: The picks the GPU has not finished, oldest first.
        self.batches: list[_PickBatch] = []

    def pick_targets(self, device: Device, width: int, height: int) -> picktargets.Targets:
        """The pick target for a frame of this size, made again when it changes."""
        if self.target is None or self.target.size != (width, height):
            self.target = picktargets.Targets(device, width, height)
        return self.target

    def queue_picks(self, read: picktargets.PickRead, planned: Planned, size: tuple[int, int],
                    model_view: np.ndarray, projection: np.ndarray) -> None:
        """Hold the texels under this frame's pointer events until the GPU has finished with them.

        The events are delivered by :meth:`deliver_ready_picks` on a frame that follows, as the GL pass's
        events are by its fenced readback, so a frame that takes a pick does not wait for the GPU.  The batch
        keeps the camera of the frame it was drawn in.
        """
        parts = [(each.part, each.model_view, each.projection) for each in planned.stack if each.part is not None]
        self.batches.append(_PickBatch(
            planned.pick_events, read, [picktargets.pick_point(event) for event in planned.pick_events],
            planned.pick_paths, model_view, projection, (0, 0, size[0], size[1]), parts))
        while len(self.batches) > self.MAX_PICKS_IN_FLIGHT:
            self.deliver_batch(self.batches.pop(0))

    def deliver_ready_picks(self, context: Any) -> int:
        """Deliver the batches the GPU has finished, oldest first, without waiting; the number delivered.

        While one is still being read the context is asked for another frame, so that an application
        which draws only on change does not hold a click until the next unrelated event.
        """
        delivered = 0
        while self.batches and self.batches[0].read.ready():
            self.deliver_batch(self.batches.pop(0))
            delivered += 1
        if self.batches:
            ask = getattr(context, 'triggerRedraw', None)
            if ask is not None:
                ask(0)
        return delivered

    def flush(self) -> int:
        """Deliver every pick in flight, waiting for the GPU; the number of batches."""
        batches, self.batches = self.batches, []
        for batch in batches:
            self.deliver_batch(batch)
        return len(batches)

    def deliver_batch(self, batch: _PickBatch) -> None:
        """Hand the events of ``batch`` to the context, as the GL pass does.

        The events carry the path of the nearest pickable surface, or an empty one over nothing, and
        their view coordinate holds the pointer's pixel and the surface's window depth, with the
        camera's matrices and the view's rectangle.
        """
        from OpenGLContext.passes.asyncpick import _AsyncPickMixin  # noqa: PLC0415 the GL pass's module imports GL

        found = picktargets.resolve(batch.events, batch.read.result(), batch.paths)
        for event, (x, y), (path, depth) in zip(batch.events, batch.points, found):
            matrices, layer = (batch.model_view, batch.projection, batch.viewport), None
            if batch.parts:
                depth, matrices, layer = self.resolve_pick(batch.parts, (x, y), path, depth)
            _AsyncPickMixin._dispatchPickEvent(  # noqa: SLF001 the one place a pick event is filled in
                self.state, event, [path] if path else [[]], x, y, depth, *matrices, layer)

    @staticmethod
    def resolve_pick(parts: Sequence[tuple[frameparts.Part, np.ndarray, np.ndarray]], point: tuple[int, int],
        path: Any,
                     depth: float) -> tuple[float, tuple[Any, Any, Any], Any]:
        """``(depth, (model-view, projection, rectangle), layer)`` a pick at ``point`` is resolved through.

        The parts are those of the view the point is in.  In a layer stack the pick is resolved through the layer that
        drew the path
        it hit, and where a layer drawn after it cleared the depth there the depth is measured on the shape
        (:func:`~OpenGLContext.multiview.layers.resolve_pick`); a hit on nothing goes through the part navigation
        drives.  In a
        frame of views the pick is the view's camera with the depth read.
        """
        from OpenGLContext.multiview import layers  # noqa: PLC0415 kept with its use

        mine = [each for each in parts if each[0].view.contains(*point)] or parts
        if all(each[0].layer is not None for each in mine):
            picked = [layers.PickedPart(cast(layers.LayerPart, each[0].layer), each[1], each[2], each[0].rect)
                      for each in mine]
            navigated = next((index for index, each in enumerate(mine) if each[0].navigated), 0)
            index, found = layers.resolve_pick(picked, navigated, path, point, depth)
            chosen = picked[index]
            return found, (chosen.modelview, chosen.projection, chosen.rect), chosen.part.plan.node
        part, model_view, projection = mine[0]
        return depth, (model_view, projection, part.rect), None

    def answer_without_texels(self) -> None:
        """Deliver the pick batches in flight as finding no surface, and give back their staging memory without waiting
        for the GPU."""
        batches, self.batches = self.batches, []
        for batch in batches:
            batch.read.release()
            self.deliver_batch(batch._replace(read=picktargets.PickRead(None, [False] * len(batch.events))))

    @staticmethod
    def pick_events(context: Any) -> list[Any]:
        """The pointer events to resolve this frame: the context's, without the moves no handler would see and with one
        for each pixel."""
        events = context.getPickEvents()
        if not events:
            return []
        # The GL pass's module imports GL.
        from OpenGLContext.passes.selection import optimized_pick_events  # noqa: PLC0415 kept with its use

        kept = list(optimized_pick_events(events, context.hasMouseMoveHandlers()).values())
        events.clear()
        return kept

    @staticmethod
    def pick_draws(draws: list[Draw], offset: int = 0) -> tuple[list[Draw], list[Any]]:
        """The draws of the pick target and the table of paths their ids name, from the frame's shape draws and its
        layer nodes' draws.

        A layer node that can be picked (:attr:`~OpenGLContext.passes.device.nodedrawers.NodeDraw.pick`) draws itself with its
        place in the table as its id.
        Each mesh is drawn on its own, not as part of an instanced group, with its place in the
        table (from 1, after the ``offset`` paths of the parts drawn before it) as its first instance, which the shader
        writes as its id.  A shape of placements is
        drawn at each, all under its one id.  A shape that cannot be picked is drawn with the id 0, and
        hides what is behind it.
        """
        picks: list[Draw] = []
        paths: list[Any] = []
        for draw in draws:
            if draw.kind == 'node':
                if draw.pick_node is not None and draw.pickable and not draw.shadow_node:
                    paths.append(draw.path)
                    picked = Draw(None, b'', None, 'none', 'ccw', False, draw.depth, kind='node')
                    picked.node = nodedrawers.NodeDraw(functools.partial(_pick_record, draw.pick_node, offset
                        + len(paths)), draw.depth)
                    picked.node.drawer = draw.node.drawer
                    picked.pick = True
                    picks.append(picked)
                continue
            if draw.kind not in ('mesh', 'line', 'point') or draw.path is None:
                continue
            if draw.pickable:
                paths.append(draw.path)
            if draw.kind != 'mesh':
                # Lines and points: the id goes in the block, since a point's instance index is its place in the set.
                ident = offset + len(paths) if draw.pickable else picktargets.NOTHING
                block = (draw.block if draw.square_tail is None
                         else draw.block[:-len(draw.square_tail)] + draw.square_tail)
                made = Draw(draw.mesh, framescene.with_pick_id(block, ident), None, 'none', 'ccw', False,
                             draw.depth, kind=draw.kind)
                made.pick = True
                picks.append(made)
                continue
            if draw.placements is None:
                blocks = [draw.block]
            else:
                assert draw.model_view is not None
                joined = framescene.placed_blocks(draw.model_view, draw.placements, draw.tail)
                blocks = [joined[at:at + framescene.OBJECT_BYTES]
                    for at in range(0, len(joined), framescene.OBJECT_BYTES)]
            for block in blocks:
                made = Draw(draw.mesh, block, draw.resources, draw.cull, draw.front_face, False, draw.depth,
                             kind='mesh', mapping=draw.mapping, extras=draw.extras)
                made.skin = draw.skin
                made.features = draw.features
                made.pick, made.first_instance = True, offset + len(paths) if draw.pickable else picktargets.NOTHING
                picks.append(made)
        return picks, paths
