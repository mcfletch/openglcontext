"""Which level of detail each LOD node of a frame draws, from the cameras the frame is drawn through.

A :class:`~OpenGLContext.scenegraph.lod.LOD` or :class:`~OpenGLContext.scenegraph.lod.ScreenCoverageLOD` draws one of
its levels, which a render pass chooses once a frame before it gathers what to draw: a level that changes replaces a
subtree.  :class:`LevelChoice` is that choice with no GL.  The GL passes and the WebGPU pass each hold one, and give it
the paths of the frame's LOD nodes, the viewers of the frame's cameras and a count that moves when the scene's paths do.
 A frame drawn through several cameras draws the finest level any of them asks for.

A pass makes what a level draws (its meshes' objects on the device) the first frame the level is drawn, and a level that
arrives later than the frame that asked for it leaves a hole where its node is.  With ``warm`` a node shows each of its
levels once, in turn, as the pass says what the level drew has been made, before the node chooses by distance, so that
every later change of level draws something made already.  Only the nodes of the first choice are shown so: a node that
arrives after it (a tile of a streamed world) chooses by distance from its first frame, and its levels are made when
first drawn.
"""
from __future__ import annotations

import logging
import operator
import weakref
from collections.abc import Hashable, Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext import nativecore
from OpenGLContext.scenegraph import lod
from OpenGLContext.strictfailures import reraise_if_strict

__all__ = ['WARM_PATIENCE', 'LevelChoice']

log = logging.getLogger(__name__)

#: The calls of :meth:`LevelChoice.choose` a warming level is shown for with the pass saying its meshes are not made,
#: before the next level is shown.
WARM_PATIENCE = 300


class LevelChoice:
    """The level of each LOD node, chosen from the viewers of a frame, and what the last choice was made from.

    A set of :class:`~OpenGLContext.scenegraph.lod.LOD` and :class:`~OpenGLContext.scenegraph.lod.ScreenCoverageLOD`
    nodes is chosen for in one pass (``native/render_core``, or array expressions) over columns of what the nodes say
    (:class:`LevelColumns`), made again where a field that decides a level was set.  ``columns`` False asks each node
    alone, which a set holding a node of another kind is.
    """

    def __init__(self, warm: bool = False) -> None:
        self.warm = warm
        self.columns = True
        self._columns: Optional[LevelColumns] = None
        self._choice: Optional[tuple[tuple[Hashable, int], list[Any], bytes]] = None
        #: The motion the last choice was made at, which a call that gives the same one takes the choice to stand for.
        self._motion: Optional[Hashable] = None
        self._failed: Optional['weakref.WeakSet[Any]'] = None
        #: The level each node is showing in its warm-up, by node, and how many further calls the longest warm-up takes.
        self._warming: 'weakref.WeakKeyDictionary[Any, int]' = weakref.WeakKeyDictionary()
        self._rounds = 0
        self._waited = 0
        #: The generation the nodes were last looked at for ones new to the warm-up, and the nodes of the first choice,
        #: the only ones warmed.
        self._seen_generation: Optional[Hashable] = None
        self._scope: 'Optional[weakref.WeakSet[Any]]' = None

    @property
    def warming(self) -> int:
        """The calls of :meth:`choose` that the levels still to be shown take, 0 once every node has shown each of its
        levels.
        """
        return self._rounds

    def choose(self, paths: Sequence[Any], viewers: Sequence['lod.Viewer'], generation: Hashable, ready: bool = True,
               motion: Optional[Hashable] = None) -> bool:
        """Let every LOD node at ``paths`` draw the finest level any of ``viewers`` asks for; whether any node changed
        level.

        ``generation`` changes when ``paths`` are other ones, as a count of changes to the scene's paths does.  Each
        viewer costs one product of the stacked world matrices and two array expressions, as a single camera does.  A
        frame whose matrices, cameras and level fields are those of the last choice makes none. ``ready`` says the pass
        has made what the last frame drew, which a warming node waits for before it shows its next level. ``motion`` is
        a value that stays the same while no node above a path moves (a
        :class:`~OpenGLContext.passes.device.changewatch.Stamp`'s count): a call that gives the motion of the last
        choice, with the same paths, cameras and level fields, takes that choice to stand and asks no path for its
        matrix.
        """
        if not paths or not viewers:
            return False
        camera = self._camera_of(viewers)
        if motion is not None and self._standing(motion, generation, camera):
            return False
        placed = []
        for path in paths:
            try:
                placed.append((path[-1], path.transformMatrix()))
            except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                reraise_if_strict()
                self._failed_to_place(path[-1], err)
        if not placed:
            return False
        own = [world for _node, world in placed]
        parts = [(node, world) for node, world in placed if isinstance(node, lod.Partitioned)]
        if parts:
            placed = [(node, world) for node, world in placed if not isinstance(node, lod.Partitioned)]
        warmed: list[Any] = []
        if self.warm and (self._rounds or generation != self._seen_generation):
            warmed = self._warm([node for node, _world in placed], ready)
            self._seen_generation = generation
        if self._already_chosen(camera, own, generation) and not warmed:
            self._motion = motion
            return False
        self._motion = None if warmed else motion
        shared = self._partition(parts, viewers)
        if not placed:
            return shared
        if warmed:
            # a node showing a level of its warm-up has not chosen: the first call after it does
            self._choice = None
        worlds = np.asarray([world for _node, world in placed], 'd')
        if self.columns and not warmed:
            found = self._whole_set([node for node, _world in placed])
            if found is not None:
                return found.choose(worlds, viewers) or shared
        centres = [node.distanceCentre() for node, _world in placed]
        answers: list[list[tuple[float, float, float]]] = [[] for _ in placed]
        for viewer in viewers:
            modelviews = worlds @ np.asarray(viewer.modelview, 'd')
            distances = lod.viewer_distances(centres, modelviews)
            scales = lod.uniform_scales(modelviews)
            tangents = viewer.tangents(distances)
            for index, (distance, scale, tangent) in enumerate(zip(distances, scales, tangents)):
                answers[index].append((float(distance), float(scale), float(tangent)))
        changed = shared
        for (node, _world), asked in zip(placed, answers):
            try:
                if node in warmed:
                    changed = node.show(self._warming[node]) or changed
                elif len(asked) == 1:
                    changed = node.selectAt(*asked[0]) or changed
                else:
                    changed = node.show(lod.finest([node.levelAt(*numbers) for numbers in asked])) or changed
            except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                reraise_if_strict()
                self._failed_to_place(node, err)
        return changed

    def _partition(self, parts: list[tuple[Any, Any]], viewers: Sequence['lod.Viewer']) -> bool:
        """Have each node of ``parts`` share itself out between its levels; whether any share changed."""
        changed = False
        for node, world in parts:
            try:
                changed = node.partition(world, viewers) or changed
            except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                reraise_if_strict()
                self._failed_to_place(node, err)
        return changed

    def _whole_set(self, nodes: list[Any]) -> Optional['LevelColumns']:
        """The columns of ``nodes``, made again where a field that decides a level was set or the nodes are others; None
        where a node is not of an ordinary kind.
        """
        held = self._columns
        if held is not None and held.holds(nodes, lod.level_generation()):
            return held
        self._columns = made = LevelColumns.of(nodes, lod.level_generation())
        return made

    def _warm(self, nodes: Sequence[Any], ready: bool) -> list[Any]:
        """The nodes that show a level of their warm-up this call, each at the level in :attr:`_warming`.

        A node new to the choice shows its first level; one whose last level was made (``ready``, or
        :data:`WARM_PATIENCE` calls waited) shows the next; a node past its last level chooses by distance.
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
        """Report a node that could not choose its level, once for that node: it is asked again every frame and fails
        the same way.
        """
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

    @staticmethod
    def _camera_of(viewers: Sequence['lod.Viewer']) -> bytes:
        """What the cameras of the frame say, as bytes to compare."""
        return b''.join(
            np.asarray(viewer.modelview, 'f').tobytes()
            + np.array((viewer.tangent, float(viewer.orthographic)), 'd').tobytes()
            for viewer in viewers)

    def _standing(self, motion: Hashable, generation: Hashable, camera: bytes) -> bool:
        """Whether the last choice was made at this ``motion``, these paths, these cameras and the level fields as they
        are, with no node warming.
        """
        previous = self._choice
        return (previous is not None and self._motion == motion and not self._rounds
                and previous[0] == (generation, lod.level_generation()) and previous[2] == camera
                and (not self.warm or generation == self._seen_generation))

    def _already_chosen(self, camera: bytes, own: list[Any], generation: Hashable) -> bool:
        """Whether this frame's levels are the ones already chosen.

        Nothing moved, no camera did either and no field deciding a level was set
        (:func:`~OpenGLContext.scenegraph.lod.level_generation`), so every node would work out the coverage it worked
        out last frame and announce no change.  The scenegraph's transform cache hands back the same matrix object while
        a node is unmoved, so asking costs one identity comparison per node.  The matrices themselves are kept rather
        than their ``id()`` values: a freed matrix's address can be handed to the one that replaced it, and a comparison
        against an address nothing holds would read a move as a stillness.
        """
        previous = self._choice
        generations = (generation, lod.level_generation())
        if (previous is not None
                and previous[0] == generations
                and previous[2] == camera
                and len(previous[1]) == len(own)
                and all(a is b for a, b in zip(previous[1], own, strict=True))):
            return True
        self._choice = (generations, own, camera)
        return False


def _ordinary(node: Any) -> Optional[str]:
    """``'distance'`` for a node that chooses as :class:`~OpenGLContext.scenegraph.lod.LOD` does, ``'coverage'`` for one
    that chooses as :class:`~OpenGLContext.scenegraph.lod.ScreenCoverageLOD` does, None for any other."""
    kind = type(node)
    if (
        kind.selectAt is not lod.Levelled.selectAt
        or kind.held is not lod.Levelled.held
        or kind.band is not lod.Levelled.band
    ):
        return None
    if (
        kind.levelAt is lod.Levelled.levelAt
        and kind.levelNear is lod.Levelled.levelNear
        and kind.levelFor is lod.Levelled.levelFor
        and kind.distanceCentre is lod.LOD.distanceCentre
        and kind.thresholds is lod.LOD.thresholds
    ):
        return 'distance'
    if (kind.levelAt is lod.ScreenCoverageLOD.levelAt
        and kind.levelForCoverage is lod.ScreenCoverageLOD.levelForCoverage
            and kind.coverageRadius is lod.ScreenCoverageLOD.coverageRadius
            and kind.distanceCentre is lod.ScreenCoverageLOD.distanceCentre):
        return 'coverage'
    return None


def _padded(rows: Sequence[Any], fill: float) -> np.ndarray:
    """``rows`` of different lengths as an ``(n, widest)`` array, the short ones filled out with ``fill``."""
    widest = max((len(row) for row in rows), default=0)
    made = np.full((len(rows), max(widest, 1)), fill, dtype='d')
    for at, row in enumerate(rows):
        made[at, :len(row)] = row
    return made


class LevelColumns:
    """What a set of ordinary LOD nodes say about their levels, as arrays: the centre each distance is measured to, each
    node's radius, thresholds, band and number of levels.

    The columns hold what the nodes' fields said when they were made, which is what
    :func:`~OpenGLContext.scenegraph.lod.level_generation` counts the changes of.  :meth:`choose` is what
    :meth:`~OpenGLContext.scenegraph.lod.Levelled.selectAt` is for every node at once: the nodes whose level the frame
    changes are shown that level, and no others are asked anything.
    """

    def __init__(self, nodes: list[Any], kinds: list[str], generation: int) -> None:
        self.nodes = list(nodes)
        self.generation = generation
        count = len(nodes)
        self.centres = np.array([np.asarray(node.distanceCentre(), dtype='d')[:3] for node in nodes],
                                dtype='d').reshape(count, 3)
        self.coverage = np.array([kind == 'coverage' for kind in kinds], dtype=bool)
        self.levels = np.array([len(node.levelNodes()) for node in nodes], dtype=np.int64)
        self.band = np.array([node.band() for node in nodes], dtype='d')
        self.radius = np.array([node.coverageRadius() if kind == 'coverage' else 0.0
                                for node, kind in zip(nodes, kinds, strict=True)], dtype='d')
        rows = [list(map(float, (node.screenCoverage if node.screenCoverage is not None else ()) if kind == 'coverage'
                         else node.thresholds()))
                for node, kind in zip(nodes, kinds, strict=True)]
        #: A coverage is below a threshold that is -inf never, and a distance is past an edge that is inf never.
        self.empty = np.array([not len(row) or not levels
                               for row, levels in zip(rows, self.levels.tolist(), strict=True)], dtype=bool)
        self.thresholds = np.where(self.coverage[:, None], _padded(rows, -np.inf), _padded(rows, np.inf))

    @classmethod
    def of(cls, nodes: list[Any], generation: int) -> Optional['LevelColumns']:
        """The columns of ``nodes``, None where one is not of an ordinary kind or says something that cannot be read."""
        kinds = [_ordinary(node) for node in nodes]
        if not nodes or any(kind is None for kind in kinds):
            return None
        try:
            return cls(nodes, [kind for kind in kinds if kind is not None], generation)
        except Exception as err:  # noqa: BLE001 a node that says what a column cannot hold is chosen for alone
            reraise_if_strict()
            log.warning('the levels of LOD nodes are chosen for one at a time: %s', err)
            return None

    def holds(self, nodes: list[Any], generation: int) -> bool:
        """Whether the columns are of ``nodes`` and of what their fields say at ``generation``."""
        return (generation == self.generation and len(nodes) == len(self.nodes)
                and all(map(operator.is_, nodes, self.nodes)))

    def _rank(self, level: np.ndarray) -> np.ndarray:
        """How coarse each level is: its index, :data:`~OpenGLContext.scenegraph.lod.CULLED` past the last."""
        return np.where(level == lod.CULLED, self.levels, level)

    def _by_coverage(self, coverage: np.ndarray) -> np.ndarray:
        """``levelForCoverage`` of each node at its ``coverage``."""
        chosen = (coverage[:, None] < self.thresholds).sum(axis=1)
        level = np.where(chosen >= self.levels, lod.CULLED, chosen)
        return np.where(self.empty, 0, level)

    def _by_distance(self, distance: np.ndarray) -> np.ndarray:
        """``levelFor`` of each node at its ``distance``."""
        chosen = np.cumprod(distance[:, None] >= self.thresholds, axis=1).sum(axis=1)
        level = np.minimum(chosen, self.levels - 1)
        return np.where(self.empty, 0, level)

    def _held(self, plain: np.ndarray, eased: np.ndarray, current: np.ndarray, shown: np.ndarray) -> np.ndarray:
        """The level each node draws, given its plain answer and the answer a band's width toward the finer side:
        ``Levelled.held`` of each.
        """
        coarser = self._rank(plain) > self._rank(current)
        kept = np.where(self._rank(current) >= self._rank(eased), current, eased)
        return np.where(shown & coarser, kept, plain)

    def levels_for(self, distance: np.ndarray, scale: np.ndarray, tangent: np.ndarray, current: np.ndarray,
                   shown: np.ndarray) -> np.ndarray:
        """The level each node would draw for a viewer at ``distance`` from it, through ``tangent``, with its
        transform's ``scale``: ``levelAt`` of each.
        """
        reach = self.radius * scale
        ratio = reach / np.maximum(distance * tangent, lod._TINY)  # noqa: SLF001 the same floor the single node's arithmetic has
        covered = np.where(distance <= reach, 1.0, np.minimum(1.0, ratio))
        by_coverage = self._held(self._by_coverage(covered), self._by_coverage(covered / (1.0 - self.band)), current,
                                 shown)
        by_coverage = np.where(reach <= 0, current, by_coverage)
        by_distance = self._held(self._by_distance(distance), self._by_distance(distance / (1.0 + self.band)), current,
                                 shown)
        return np.where(self.coverage, by_coverage, by_distance)

    def levels_seen(self, worlds: np.ndarray, viewer: 'lod.Viewer', current: np.ndarray,
                    shown: np.ndarray) -> np.ndarray:
        """The level each node would draw for ``viewer``, as ``worlds`` place the nodes (:meth:`levels_for` at the
        distances and scales they are seen at).
        """
        view = np.ascontiguousarray(viewer.modelview, 'd')
        core = nativecore.load()
        if core is not None:
            found: np.ndarray = core.lod_levels(np.ascontiguousarray(worlds, 'd'), view, float(viewer.tangent),
                                                bool(viewer.orthographic), self.centres,
                                       self.coverage, self.levels, self.band, self.radius, self.thresholds, self.empty,
                                       current, shown)
            return found
        modelviews = worlds @ view
        distances = lod.viewer_distances(self.centres, modelviews)
        return self.levels_for(distances, lod.uniform_scales(modelviews), viewer.tangents(distances), current, shown)

    def choose(self, worlds: np.ndarray, viewers: Sequence['lod.Viewer']) -> bool:
        """Show each node the finest level any of ``viewers`` asks for, as ``worlds`` place the nodes; whether any node
        changed level.
        """
        current = np.fromiter(map(_WHICH, self.nodes), dtype=np.int64, count=len(self.nodes))
        shown = np.fromiter(map(_SHOWN, self.nodes), dtype=bool, count=len(self.nodes))
        answers = [self.levels_seen(worlds, viewer, current, shown) for viewer in viewers]
        levels = answers[0]
        for later in answers[1:]:
            drawn = np.where(levels == lod.CULLED, later,
                             np.where(later == lod.CULLED, levels, np.minimum(levels, later)))
            levels = drawn
        changed = False
        for at in np.flatnonzero((levels != current) | ~shown).tolist():
            changed = self.nodes[at].show(int(levels[at])) or changed
        return changed


_WHICH = operator.attrgetter('whichLevel')
_SHOWN = operator.attrgetter('_shown')
