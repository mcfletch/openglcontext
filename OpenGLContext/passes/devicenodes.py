"""The layer nodes of a device pass (terrain, vegetation, particles): their renderers, the draws they make and the
compute work they record."""

from __future__ import annotations

import logging
import weakref
from collections.abc import Callable
from typing import Any, Optional

import numpy as np

from OpenGLContext.passes import (
    webgpupick,
    webgpunodes, webgpugbuffer)
from OpenGLContext.passes.devicedraw import (Draw)
from OpenGLContext.passes.devicepipelines import (
    HDR_FORMAT, SHADOW_FORMAT)
from OpenGLContext.passes.devicestate import FrameState
from OpenGLContext.render.device import (
    Device, Frame,
)
from OpenGLContext.passes import webgpuparticles
from OpenGLContext.passes import (webgpuwatch)
from OpenGLContext.scenegraph.particleswarm import Swarms, swarms_of
from OpenGLContext.passes.webgpupassstate import PassReads, PassState
from OpenGLContext.strictfailures import reraise_if_strict

log = logging.getLogger(__name__)



class DeviceNodes:
    """The renderers of a pass's layer nodes, kept from frame to frame on one device."""

    def __init__(self, state: FrameState, changes: webgpuwatch.Changes) -> None:
        self.state = state
        self._changes = changes
        #: The renderers of the layer nodes (terrain, vegetation, ...) by node, what they share by object, and the layer
        #: shapes of the frame being planned.
        self.drawers: 'weakref.WeakKeyDictionary[Any, webgpunodes.NodeDrawer]' = weakref.WeakKeyDictionary()
        self._shared = webgpunodes.SharedResources(self._changes)
        #: Whether the frame being planned has draws of layer nodes, which are the only ones that record compute work.
        self.layered = False
        #: The layer nodes whose renderer failed, which are drawn no more.
        self.broken: 'weakref.WeakSet[Any]' = weakref.WeakSet()
        #: The layer nodes with their emitters gathered into swarms, kept while none of the emitters was edited.
        self.swarm_hold = webgpuparticles.HeldSwarms(self._changes)

    def drawer_of(self, device: Device, geometry: Any) -> Optional[webgpunodes.NodeDrawer]:
        """The renderer of the layer node ``geometry``, made at its first draw; None for a node that has none or whose
        renderer failed."""
        found = self.drawers.get(geometry)
        if found is None and geometry not in self.broken:
            cls = webgpunodes.drawer_class(geometry)
            if cls is None:
                return None
            try:
                found = self.drawers[geometry] = cls(device, geometry, self._shared)
            except Exception:  # noqa: BLE001 one layer's failure must not take the frame with it
                self.broken_node(geometry)
        return found

    def broken_node(self, geometry: Any) -> None:
        """Inside an ``except`` block: log a layer node's failure once, and draw it no more."""
        reraise_if_strict()
        log.exception('the %s could not be drawn and is left out of the scene', type(geometry).__name__)
        self.drawers.pop(geometry, None)
        self.broken.add(geometry)

    def record_node(self, drawn: webgpunodes.NodeDraw, record: Callable[..., None], *arguments: Any) -> None:
        """Call ``record(*arguments)``, a step of recording ``drawn``, and leave its node out of the scene where it
        raises.

        The first draw into a target makes the pipeline, so a shader that does not translate raises here.  The other
        draws
        the frame has planned for the node are not recorded.
        """
        if drawn.drawer is None:
            record(*arguments)
            return
        node = drawn.drawer.node
        if node in self.broken:
            return
        try:
            record(*arguments)
        except Exception:  # noqa: BLE001 one layer's failure must not take the frame with it
            self.broken_node(node)

    def node_draws(self, device: Device, frame: webgpunodes.NodeFrame, node_shapes: list) -> list[Draw]:
        """The draws of the frame's layer nodes (terrain, vegetation, ...), each made by its renderer."""
        made: list[Draw] = []
        self.layered = True
        clips = frame.clips
        scope = clips.reaching if clips else None
        for _shape, path, node in self.swarm_hold.gather(self._node_swarms(), node_shapes, scope):
            drawer = self.drawer_of(device, node)
            if drawer is None:
                continue
            try:
                for each in drawer.draws(frame, path):
                    each.drawer = drawer
                    drawn = self.node_draw(each, False)
                    drawn.path, drawn.pickable = path, bool(getattr(node, 'pickable', True))
                    made.append(drawn)
            except Exception:  # noqa: BLE001 one layer's failure must not take the frame with it
                self.broken_node(node)
        return made

    def _node_swarms(self) -> Swarms:
        """The swarms of the layer nodes; the renderer of a swarm that is dropped is dropped with it."""
        def release(swarm: Any) -> None:
            self.drawers.pop(swarm, None)

        return swarms_of(self, changes=self._changes, release=release)

    def node_shadow_draws(self, drawer: webgpunodes.NodeDrawer, path: Any, frame: webgpunodes.NodeFrame,
                          view: np.ndarray, clip: np.ndarray, size: int) -> list[Draw]:
        """The draws of a layer node into one shadow map of ``size`` texels a side."""
        try:
            made = drawer.shadow_draws(frame, path, view, clip, size)
            for each in made:
                each.drawer = drawer
            return [self.node_draw(each, True) for each in made]
        except Exception:  # noqa: BLE001 one layer's failure must not take the frame with it
            self.broken_node(drawer.node)
            return []

    @staticmethod
    def node_draw(drawn: webgpunodes.NodeDraw, shadow: bool) -> Draw:
        """``drawn`` as an entry of a frame's list of draws, which the pass encodes by letting it record itself."""
        draw = Draw(None, b'', None, 'none', 'ccw', drawn.blended, drawn.depth, kind='node')
        draw.node, draw.shadow_node, draw.may_cast = drawn, shadow, False
        draw.reads_depth = drawn.reads_depth
        draw.pick_node = drawn.pick
        return draw

    def compute_nodes(self, frame: Frame, lists: list[list[Draw]]) -> None:
        """Record the compute work of the frame's layer node draws (a cull that fills what a draw reads) in one pass
        before the render passes."""
        work = [draw.node for each in lists for draw in each if draw.kind == 'node' and draw.node.compute is not None]
        if work:
            with frame.compute_pass() as encoder:
                for drawn in work:
                    self.record_node(drawn, drawn.compute, encoder)

    def node_target(self, draw: Draw, state: PassState, reads: PassReads) -> webgpunodes.NodeTarget:
        """The formats of the pass of ``state`` a layer node's draw is recorded into, and the depth it samples where
        ``reads`` names one."""
        from OpenGLContext.windowsystem.devicewindow import COLOR_FORMAT, DEPTH_FORMAT

        if draw.shadow_node:
            return webgpunodes.NodeTarget(None, SHADOW_FORMAT, True)
        if state.gbuffering:
            return webgpunodes.NodeTarget(webgpugbuffer.FORMATS[0], DEPTH_FORMAT,
                extra_formats=webgpugbuffer.FORMATS[1:], gbuffer=True)
        if draw.pick:
            return webgpunodes.NodeTarget(webgpupick.ID_FORMAT, webgpupick.Z_FORMAT, pick=True,
                depth=self.state.context.windowsystem.depth,
                                          extra_formats=(webgpupick.DEPTH_FORMAT,))
        return webgpunodes.NodeTarget(HDR_FORMAT if state.hdr else COLOR_FORMAT, DEPTH_FORMAT, depth=reads.depth)
