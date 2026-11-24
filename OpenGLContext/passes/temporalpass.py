"""The pass's side of temporal visibility: which static shapes of a view are left undrawn, and the queries that say

See :mod:`OpenGLContext.passes.temporalvisibility` for the rule. The pass asks :meth:`temporalPlan` once for each
view's opaque draw, which marks the shapes to leave out and the shapes to draw inside a query and answers a
:class:`TemporalPlan`; the opaque loop leaves out what the plan says and brackets each queried draw with the
plan's ring. The answers come back in a later frame.

Only a frame with one view and no layers, no picking and no shared draw is planned, and only where draws are made
one at a time: a pooled mesh's draw is held until the state it shares changes, and its query would close before it.
Shapes drawn in an instanced group are drawn in every frame.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, NamedTuple, Optional

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.passes.disposal import PassResources, let_go
from OpenGLContext.passes.layerguard import LayerGuard
from OpenGLContext.passes.temporalvisibility import (
    QueryRing, ShapeVisibility, VisibilityPolicy, VisibilityTracker, near_spheres,
)
from OpenGLContext.render import targets

__all__ = ['TemporalPlan', 'TemporalVisibilityMixin']

log = logging.getLogger(__name__)

#: The state a path keeps of what the frames before showed of it.
_KEY = '_tv'


class TemporalPlan(NamedTuple):
    """What one view's opaque draw does about temporal visibility"""

    frame: int
    ring: QueryRing
    #: How many of the view's shapes the plan marks as left out; those drawn in an instanced group are drawn all the same
    left_out: int

    def leaves_out(self, record: Any) -> bool:
        """Whether the plan leaves the shape of `record` undrawn"""
        state = record[4].__dict__.get(_KEY)
        return state is not None and state.left_out == self.frame

    def keep(self, singles: list) -> list:
        """The ``(index, record)`` pairs of `singles` the plan draws"""
        if not self.left_out:
            return singles
        return [item for item in singles if not self.leaves_out(item[1])]

    def queried(self, record: Any) -> Optional[ShapeVisibility]:
        """The state to answer if the shape of `record` is drawn inside a query this frame, else None"""
        state: Optional[ShapeVisibility] = record[4].__dict__.get(_KEY)
        if state is not None and state.testing == self.frame:
            return state
        return None


class TemporalVisibilityMixin(PassResources):
    """Leaves out of a view's colour draw the static shapes that the frames before showed nothing of"""

    if TYPE_CHECKING:
        viewFrames: Any
        stats: Any

    _tv_ring: Optional[QueryRing] = None
    _tv_guard: Optional[LayerGuard] = None
    #: Whether the context has no occlusion queries, which is not a failure
    _tv_unavailable = False
    _tv_tracker: Optional[VisibilityTracker] = None
    #: The plan the opaque draw now begun applies; the opaque pass takes it and sets it back to None.
    _tv_plan: Optional[TemporalPlan] = None

    def temporalVisibility(self) -> bool:
        """Whether static shapes the frames before showed nothing of are left undrawn

        ``ContextDefinition.temporalVisibility`` (``OPENGLCONTEXT_TEMPORAL_VISIBILITY``). The option is off where the
        graphics API has no occlusion queries.
        """
        return (not self._tv_unavailable and not self._tvGuard().failed and renderoptions.flag(
            self, 'temporalVisibility', renderoptions.env_flag('OPENGLCONTEXT_TEMPORAL_VISIBILITY', False)))

    def _tvGuard(self) -> LayerGuard:
        """The guard that switches the option off at its first failure, and deletes the queries"""
        if self._tv_guard is None:
            self._tv_guard = LayerGuard('temporal visibility', off=lambda: let_go(self, '_tv_ring'), logger=log)
        return self._tv_guard

    def visibilityPolicy(self) -> VisibilityPolicy:
        """The rule, with the period ``ContextDefinition.temporalVisibilityFrames`` gives"""
        period = int(renderoptions.number(
            self, 'temporalVisibilityFrames',
            renderoptions.env_number('OPENGLCONTEXT_TEMPORAL_FRAMES', 6, integer=True)))
        return VisibilityPolicy(period=max(2, period), retest=max(2, period))

    def _leaveOut(self, plan: TemporalPlan, singles: list) -> list:
        """The ``(index, record)`` pairs of `singles` the plan draws, with those it leaves out counted"""
        kept = plan.keep(singles)
        self.stats.skipped += len(singles) - len(kept)
        return kept

    def _tvSelectable(self, frame: Any, toRender: Any, id_map: Any, shared: Any) -> bool:
        return (id_map is None and not shared and frame.part is None
                and getattr(toRender, 'rows', None) is not None
                and len(self.viewFrames) == 1
                and not getattr(getattr(frame.view, 'style', None), 'grid', False)
                and not renderoptions.flag(
                    self, 'meshPool', renderoptions.env_flag('OPENGLCONTEXT_MESH_POOL', False)))

    @staticmethod
    def _tvMayBeSkipped(node: Any) -> bool:
        geometry = getattr(node, 'geometry', None)
        return (geometry is not None and bool(getattr(geometry, 'static', False))
                and not getattr(geometry, 'drawsOwnProgram', False)
                and not getattr(node, 'shadowOnly', False))

    @staticmethod
    def _tvConsume(state: ShapeVisibility, passed: bool) -> None:
        state.hidden = not passed
        state.known = True

    def temporalPlan(self, frame: Any, toRender: Any, gathered: Any, id_map: Any = None,
                     shared: Any = ()) -> Optional[TemporalPlan]:
        """The shapes of `toRender` to leave undrawn and to draw inside a query, or None where the frame is not planned"""
        if not self._tvSelectable(frame, toRender, id_map, shared):
            return None
        if self._tv_ring is None:
            if not targets.occlusion_queries_available():
                self._tv_unavailable = True
                log.info('Temporal visibility is off: this context has no occlusion queries')
                return None
            self._tv_ring = QueryRing()
            self._tv_tracker = VisibilityTracker()
        ring, tracker = self._tv_ring, self._tv_tracker
        assert tracker is not None
        ring.poll(self._tvConsume)
        if ring.failure is not None:
            self._tvGuard().fail(ring.failure)
            return None
        policy = self.visibilityPolicy()
        turned = np.linalg.inv(np.asarray(frame.modelView, 'd'))
        eye, forward = turned[3, :3].copy(), -turned[2, :3] / max(np.linalg.norm(turned[2, :3]), 1e-12)
        everything = tracker.begin_frame(policy, eye, forward)
        states: list[ShapeVisibility] = []
        places: list[int] = []
        for position, record in enumerate(toRender):
            if record[0][0]:
                continue
            path = record[4]
            state = path.__dict__.get(_KEY)
            if state is None:
                state = path.__dict__[_KEY] = tracker.new_state(self._tvMayBeSkipped(record[5]))
            if state.eligible:
                states.append(state)
                places.append(position)
        near = self._tvNear(toRender.rows, gathered, states, places, eye, policy) if states and not everything else None
        left, _tested = tracker.plan(policy, states, everything, near)
        return TemporalPlan(tracker.frame, ring, left)

    @staticmethod
    def _tvNear(rows: Any, gathered: Any, states: list[ShapeVisibility], places: list[int], eye: np.ndarray,
                policy: VisibilityPolicy) -> np.ndarray:
        """Which of `states` are hidden shapes the camera is within the policy's distance of"""
        near = np.zeros(len(states), bool)
        hidden = [at for at, state in enumerate(states) if state.hidden]
        if not hidden:
            return near
        chosen = np.asarray(rows, np.int64)[[places[at] for at in hidden]]
        corners = (gathered.points[chosen].astype('d') @ gathered.matrices[chosen])[..., :3]
        near[hidden] = near_spheres(corners, eye, policy.near)
        return near

    def disposeResources(self) -> None:
        """Delete the queries"""
        let_go(self, '_tv_ring')
        self._tv_tracker = None
        super().disposeResources()
