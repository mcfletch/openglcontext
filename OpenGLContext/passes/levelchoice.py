"""Which level of detail each LOD node of a frame draws, from the cameras the frame is drawn through.

A :class:`~OpenGLContext.scenegraph.lod.LOD` or :class:`~OpenGLContext.scenegraph.lod.ScreenCoverageLOD` draws one of its levels, which a render pass
chooses once a frame before it gathers what to draw: a level that changes replaces a subtree.  :class:`LevelChoice` is that choice with no GL.  The GL
passes and the WebGPU pass each hold one, and give it the paths of the frame's LOD nodes, the viewers of the frame's cameras and a count that moves
when the scene's paths do.  A frame drawn through several cameras draws the finest level any of them asks for.
"""
from __future__ import annotations

import logging
import weakref
from collections.abc import Hashable, Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.scenegraph import lod

__all__ = ['LevelChoice']

log = logging.getLogger(__name__)


class LevelChoice:
    """The level of each LOD node, chosen from the viewers of a frame, and what the last choice was made from."""

    def __init__(self) -> None:
        self._choice: Optional[tuple[tuple[Hashable, int], list[Any], bytes]] = None
        self._failed: Optional['weakref.WeakSet[Any]'] = None

    def choose(self, paths: Sequence[Any], viewers: Sequence['lod.Viewer'], generation: Hashable) -> bool:
        """Let every LOD node at ``paths`` draw the finest level any of ``viewers`` asks for; whether any node changed level.

        ``generation`` changes when ``paths`` are other ones, as a count of changes to the scene's paths does.  Each viewer costs one product of the stacked world matrices and two array
        expressions, as a single camera does.  A frame whose matrices, cameras and level fields are those of the last choice makes none.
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
        if self._already_chosen(viewers, own, generation):
            return False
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
                if len(asked) == 1:
                    changed = node.selectAt(*asked[0]) or changed
                else:
                    changed = node.show(lod.finest([node.levelAt(*numbers) for numbers in asked])) or changed
            except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                self._failed_to_place(node, err)
        return changed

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

    def _already_chosen(self, viewers: Sequence['lod.Viewer'], own: list[Any], generation: Hashable) -> bool:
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
