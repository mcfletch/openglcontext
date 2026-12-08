"""Which level of detail each LOD node of a frame draws, from the cameras the frame is drawn through.

A :class:`~OpenGLContext.scenegraph.lod.LOD` or :class:`~OpenGLContext.scenegraph.lod.ScreenCoverageLOD` draws one of its levels, which a render pass
chooses once a frame before it gathers what to draw: a level that changes replaces a subtree.  :class:`LevelChoice` is that choice with no GL.  The GL
passes and the WebGPU pass each hold one, and give it the paths of the frame's LOD nodes, the viewers of the frame's cameras and a count that moves
when the scene's paths do.  A frame drawn through several cameras draws the finest level any of them asks for.

A pass makes what a level draws (its meshes' objects on the device) the first frame the level is drawn, and a level that arrives later than the
frame that asked for it leaves a hole where its node is.  With ``warm`` a node shows each of its levels once, in turn, as the pass says what the level
drew has been made, before the node chooses by distance, so that every later change of level draws something made already.  Only the nodes of the
first choice are shown so: a node that arrives after it (a tile of a streamed world) chooses by distance from its first frame, and its levels are made
when first drawn.
"""
from __future__ import annotations

import logging
import weakref
from collections.abc import Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.scenegraph import lod

__all__ = ['WARM_PATIENCE', 'LevelChoice']

log = logging.getLogger(__name__)

#: The calls of :meth:`LevelChoice.choose` a warming level is shown for with the pass saying its meshes are not made, before the next level is shown.
WARM_PATIENCE = 300


class LevelChoice:
    """The level of each LOD node, chosen from the viewers of a frame, and what the last choice was made from."""

    def __init__(self, warm: bool = False) -> None:
        self.warm = warm
        self._choice: Optional[tuple[tuple[int, int], list[Any], bytes]] = None
        self._failed: Optional['weakref.WeakSet[Any]'] = None
        #: The level each node is showing in its warm-up, by node, and how many further calls the longest warm-up takes.
        self._warming: 'weakref.WeakKeyDictionary[Any, int]' = weakref.WeakKeyDictionary()
        self._rounds = 0
        self._waited = 0
        #: The generation the nodes were last looked at for ones new to the warm-up, and the nodes of the first choice, the only ones warmed.
        self._seen_generation: Optional[int] = None
        self._scope: 'Optional[weakref.WeakSet[Any]]' = None

    @property
    def warming(self) -> int:
        """The calls of :meth:`choose` that the levels still to be shown take, 0 once every node has shown each of its levels."""
        return self._rounds

    def choose(self, paths: Sequence[Any], viewers: Sequence['lod.Viewer'], generation: int, ready: bool = True) -> bool:
        """Let every LOD node at ``paths`` draw the finest level any of ``viewers`` asks for; whether any node changed level.

        ``generation`` is a count that moves when the scene's paths do.  Each viewer costs one product of the stacked world matrices and two array
        expressions, as a single camera does.  A frame whose matrices, cameras and level fields are those of the last choice makes none.
        ``ready`` says the pass has made what the last frame drew, which a warming node waits for before it shows its next level.
        """
        if not paths or not viewers:
            return False
        placed = []
        for path in paths:
            try:
                placed.append((path[-1], path.transformMatrix()))
            except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                self._failed_to_place(path[-1], err)
        if not placed:
            return False
        own = [world for _node, world in placed]
        warmed: list[Any] = []
        if self.warm and (self._rounds or generation != self._seen_generation):
            warmed = self._warm([node for node, _world in placed], ready)
            self._seen_generation = generation
        if self._already_chosen(viewers, own, generation) and not warmed:
            return False
        if warmed:
            # a node showing a level of its warm-up has not chosen: the first call after it does
            self._choice = None
        worlds = np.asarray(own, 'd')
        centres = [node.distanceCentre() for node, _world in placed]
        answers: list[list[tuple[float, float, float]]] = [[] for _ in placed]
        for viewer in viewers:
            modelviews = worlds @ np.asarray(viewer.modelview, 'd')
            distances = lod.viewer_distances(centres, modelviews)
            scales = lod.uniform_scales(modelviews)
            tangents = viewer.tangents(distances)
            for index, (distance, scale, tangent) in enumerate(zip(distances, scales, tangents)):
                answers[index].append((float(distance), float(scale), float(tangent)))
        changed = False
        for (node, _world), asked in zip(placed, answers):
            try:
                if node in warmed:
                    changed = node.show(self._warming[node]) or changed
                elif len(asked) == 1:
                    changed = node.selectAt(*asked[0]) or changed
                else:
                    changed = node.show(lod.finest([node.levelAt(*numbers) for numbers in asked])) or changed
            except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                self._failed_to_place(node, err)
        return changed

    def _warm(self, nodes: Sequence[Any], ready: bool) -> list[Any]:
        """The nodes that show a level of their warm-up this call, each at the level in :attr:`_warming`.

        A node new to the choice shows its first level; one whose last level was made (``ready``, or :data:`WARM_PATIENCE` calls waited) shows the next;
        a node past its last level chooses by distance.
        """
        if self._scope is None:
            self._scope = weakref.WeakSet(nodes)
        showing = []
        rounds = 0
        self._waited = 0 if ready else self._waited + 1
        if self._waited > WARM_PATIENCE:
            ready, self._waited = True, 0
        for node in nodes:
            levels = len(node.levelNodes())
            step = self._warming.get(node)
            if step is None:
                step = 0 if node in self._scope else levels
            elif ready:
                step += 1
            if step >= levels:
                step = levels
            else:
                showing.append(node)
                rounds = max(rounds, levels - step)
            self._warming[node] = step
        self._rounds = rounds
        return showing

    def _failed_to_place(self, node: Any, err: Exception) -> None:
        """Report a node that could not choose its level, once for that node: it is asked again every frame and fails the same way."""
        failed = self._failed
        if failed is None:
            failed = self._failed = weakref.WeakSet()
        try:
            if node in failed:
                return
            failed.add(node)
        except TypeError:
            pass                    # a node that cannot be referred to weakly
        log.warning('could not place an LOD node: %s', err)

    def _already_chosen(self, viewers: Sequence['lod.Viewer'], own: list[Any], generation: int) -> bool:
        """Whether this frame's levels are the ones already chosen.

        Nothing moved, no camera did either and no field deciding a level was set (:func:`~OpenGLContext.scenegraph.lod.level_generation`), so every
        node would work out the coverage it worked out last frame and announce no change.  The scenegraph's transform cache hands back the same
        matrix object while a node is unmoved, so asking costs one identity comparison per node.  The matrices themselves are kept rather than their
        ``id()`` values: a freed matrix's address can be handed to the one that replaced it, and a comparison against an address nothing holds
        would read a move as a stillness.
        """
        previous = self._choice
        generations = (generation, lod.level_generation())
        camera = b''.join(
            np.asarray(viewer.modelview, 'f').tobytes()
            + np.array((viewer.tangent, float(viewer.orthographic)), 'd').tobytes()
            for viewer in viewers)
        if (previous is not None
                and previous[0] == generations
                and previous[2] == camera
                and len(previous[1]) == len(own)
                and all(a is b for a, b in zip(previous[1], own, strict=True))):
            return True
        self._choice = (generations, own, camera)
        return False
