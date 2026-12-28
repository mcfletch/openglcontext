"""The walk of a scene's renderable paths that a frame culls and draws from.

:class:`SceneWalk` reads each path's node, world matrix and bounding volume into a
:class:`GatheredPaths` table, and keeps what it read for the frames that follow
(:class:`WalkMemo`). No graphics API is called here.
"""
from __future__ import annotations

import operator
from collections.abc import Callable, Hashable, Iterable, Sequence
from typing import Any, NamedTuple, Optional, cast

import numpy

from OpenGLContext.arrays import array, asarray, zeros
from OpenGLContext.passes import shapestate
from OpenGLContext.passes.pathanswers import PathAnswers, matrix_holder
from OpenGLContext.scenegraph import boundingvolume

__all__ = ('GatheredPaths', 'WalkedPath', 'WalkMemo', 'SceneWalk', 'LOOKS_ANSWER', 'NODE_ANSWERS')


class GatheredPaths( NamedTuple ):
    """One frame's answers about every renderable path in the scene.

    What :meth:`SceneWalk.walk` produces and everything else in the
    frame reads. Camera-independent throughout: the viewpoint enters after this,
    which is what lets the colour pass and a light's depth pass share one table.
    """

    #: Every path to a renderable node, in the order the scene declares them.
    paths: list[Any]
    #: The node each path ends at, so nothing has to walk the path again.
    nodes: list[Any]
    #: ``(N,4,4)`` world transforms stacked, for the arithmetic done at once.
    matrices: numpy.ndarray
    #: The same transforms as the scenegraph's cache handed them over -- one
    #: object per unmoved node, a fresh one once it moves. What a memo keys on.
    own: list[Any]
    #: Each node's bounding volume, or None where it draws nothing.
    volumes: list[Any]
    #: ``(N,8,4)`` bounding corners, meaningful where ``bounded`` says so.
    points: numpy.ndarray
    #: Which paths offer the eight corners a frustum test needs.
    bounded: numpy.ndarray
    #: Which paths have anything to put on screen at all.
    drawing: numpy.ndarray
    #: Which paths draw with a volume that has no extent: one that offers no corners at all.
    unbounded: numpy.ndarray
    #: Each path's sort key where it is the same every frame and nothing else is asked of the node to
    #: place it (:attr:`WalkedPath.fixed`), else None.
    fixed: list[Any]
    #: What a stage works out from the table alone, kept with it (:meth:`derive`).
    derived: dict[Hashable, Any]

    def derive( self, key: Hashable, make: Callable[[], Any] ) -> Any:
        """What ``make()`` answers for ``key``, worked out once for this table"""
        held = self.derived
        if key not in held:
            held[key] = make()
        return held[key]

    def column( self, key: Hashable, answer: Callable[[Any], bool] ) -> numpy.ndarray:
        """``answer(node)`` for the node of each path, as a boolean array worked out once for this table

        Where the walk before had the column and says which shapes' states have changed since, this is
        that array with those shapes' answers made again, so a frame in which one shape's state changes
        asks one shape rather than every shape of the scene.
        """
        held = self.derived.get( key )
        if held is None:
            stale = self.derived.pop( ('stale', key), None )
            if stale is None:
                held = numpy.array( [answer( node ) for node in self.nodes], dtype=bool )
            else:
                held = stale[0].copy()
                for at in stale[1]:
                    held[at] = answer( self.nodes[at] )
            self.derived[key] = held
        return cast( numpy.ndarray, held )


#: The keys of :meth:`GatheredPaths.derive` whose answers follow from the types of the table's nodes, which
#: no change of state makes different.
TYPE_ANSWERS = frozenset( ('neutral', 'shapes', 'columnar') )
#: The keys of :meth:`GatheredPaths.column`, whose answers are made from the table's nodes and their states.
COLUMN_ANSWERS = frozenset( ('casts', 'transmissive', 'scatters') )
#: What the table holds of what each path is drawn with (:class:`~OpenGLContext.passes.walklooks.WalkLooks`).
LOOKS_ANSWER = 'looks'
#: The keys of :meth:`GatheredPaths.derive` and :meth:`GatheredPaths.column` whose answers are made from the table's
#: nodes and their states alone.
NODE_ANSWERS = TYPE_ANSWERS | COLUMN_ANSWERS | {LOOKS_ANSWER}


class WalkedPath( NamedTuple ):
    """What the walk of the scene keeps of one path between frames."""

    node: Any
    #: The path's matrix as the transform cache handed it over: the path has not moved while it is the same object.
    matrix: Any
    #: The matrix the node is placed with: ``matrix``, or that placed from the node's own origin.
    own: Any
    volume: Any
    bounded: bool
    drawing: bool
    #: Whether the entry is read again from the matrix and the volume alone. A neutral node has no state, and its
    #: entry is kept while its volume is the one it had.
    kept: bool
    #: The corners ``volume`` answered, which it answers as the same object until its extent changes.
    corners: Any
    #: The node's state (:mod:`OpenGLContext.passes.shapestate`) the entry was made from.
    state: Any
    #: The sort key a state holds for the node, where its sort key is that and it has no set of placements;
    #: :data:`shapestate.BY_VIEW` where the key is made from the node's fields and the view alone; else None.
    fixed: Any = None

    def unchanged( self ) -> bool:
        """Whether the entry still describes its node: it is kept, and its state, volume and corners are the ones it had
        """
        if not self.kept or (self.state is not None and shapestate.state_of( self.node ) is not self.state):
            return False
        volume = boundingvolume.getCachedVolume( self.node )
        if volume is not self.volume:
            return False
        if volume is None:
            return True
        try:
            return bool( volume.getPoints() is self.corners )
        except (AttributeError, boundingvolume.UnboundedObject):
            return False


class WalkMemo:
    """The walk of the scene one frame made, kept for the frames that follow

    A scene that is not being edited has the same paths in the same places
    from frame to frame. The walk is made again for a path whose matrix, volume
    or shape state is not what it was, and every other path keeps its entry
    (:class:`WalkedPath`) and its rows of the frame's arrays. The table the
    walk answers is the one before while no path changed.
    """

    __slots__ = ('entries', 'generation', 'holders', 'matrices', 'nodes', 'paths', 'points', 'positions', 'raws',
                 'result', 'volatile')

    def __init__( self, paths: Sequence[Any], points: Any, matrices: Any ) -> None:
        self.paths = list( paths )
        self.nodes = [path[-1] for path in paths]
        self.entries: list[Optional[WalkedPath]] = [None] * len( self.paths )
        self.points = points
        self.matrices = matrices
        self.result: Optional[GatheredPaths] = None
        #: :func:`shapestate.generation` before the walk that made :attr:`result`: while it is the
        #: same, no shape's state or volume has been cleared since.
        self.generation = -1
        #: Each path's matrix holder, and the matrix the entry was made from, so that a path
        #: that has not moved is told by an identity comparison of two lists.
        self.holders: list[Any] = [None] * len( self.paths )
        self.raws: list[Any] = [None] * len( self.paths )
        #: The paths whose entry is made again every frame (:attr:`WalkedPath.kept` is false).
        self.volatile: list[int] = list( range( len( self.paths ) ) )
        #: The paths that end at each node, made when a change of state names a node.
        self.positions: Optional[dict[Any, list[int]]] = None

    def positionsOf( self, nodes: Iterable[Any] ) -> list[int]:
        """The paths that end at any of ``nodes``, in the walk's order"""
        found = self.positions
        if found is None:
            found = self.positions = {}
            for index, node in enumerate( self.nodes ):
                found.setdefault( node, [] ).append( index )
        return sorted( {index for node in nodes for index in found.get( node, () )} )

    def moved( self ) -> list[int]:
        """The paths whose matrix is not the one their entry was made from"""
        return [index for index, (holder, raw) in enumerate( zip( self.holders, self.raws ) )
                if holder is None or holder.data is not raw]

    def fits( self, paths: Sequence[Any], points: Any, matrices: Any ) -> bool:
        """Whether the walk was made over these paths, into these arrays"""
        held = self.paths
        return (self.points is points and self.matrices is matrices and len( held ) == len( paths )
                and all( map( operator.is_, held, paths ) ))


class SceneWalk:
    """The walk of one pass's scene, with what it keeps between frames."""

    def __init__( self ) -> None:
        #: The walk of the last frame, kept while its paths are the ones walked.
        self.memo: Optional[WalkMemo] = None
        #: The ``(N,8,4)`` corners and ``(N,4,4)`` world matrices each walk fills, kept so a
        #: frame allocates nothing for a scene whose size has not changed.
        self.points: Optional[Any] = None
        self.matrices: Optional[Any] = None
        #: Each path whose geometry is drawn from an origin of its own: (its world
        #: matrix as the transform cache handed it over, the origin, the matrix
        #: placing the geometry). An entry goes when its path is freed.
        self.placings: Optional[PathAnswers[tuple[Any, Any, Any]]] = None

    def walk( self, paths: Sequence[Any], mode: Any, fresh: bool = False ) -> GatheredPaths:
        """Everything this frame needs to know about every renderable path.

        One walk of the scene, because everything in it is asked for more than
        once a frame and every asking gets the same answer: the gather culls and
        sorts against it, the shadow pass's caster pool is drawn from it, and
        the draw reads it again. Walking a path is not free -- the node at the
        end of it, its world matrix and its bounding volume each come through
        the scenegraph's own caches, and a scene has as many of them as it has
        shapes -- so the frame pays for one walk rather than three.

        The table stands for the frame that built it, and :meth:`~OpenGLContext.passes._flat.FlatPass.gatherPaths`
        keeps it in the frame's state for the rest of that frame. It says nothing
        about *where* anything is seen from: the camera enters afterwards, which
        is what lets one table serve the colour pass and a light's depth pass
        alike.

        ``volumes`` is asked of every node every frame rather than remembered,
        because a volume is not a property of the shape alone: an
        :class:`~OpenGLContext.scenegraph.instancedshape.InstancedShape` bounds
        all of its placements, so its extent changes whenever they do, and a set
        of corners kept from an earlier frame would cull this frame's copies
        against where the last frame's were. The node's own volume cache is
        where that question is already answered correctly; this only stacks the
        answers so the test can be done to the whole scene at once.

        ``bounded`` marks the paths whose volume offers the eight corners the
        test needs. A volume that offers none is *unbounded* -- of unknown
        extent -- and is never culled: not knowing where a thing is has to mean
        drawing it.

        ``drawing`` is the separate question of whether the node has anything to
        put on screen at all, which it answers itself through
        :meth:`~OpenGLContext.scenegraph.shape.Shape.drawsNothing`. A node that
        says no is left out: it is not culled for being outside the frustum, it
        simply is not there this frame.

        ``matrices`` and ``own`` are the same transforms twice over, and both
        are wanted. The stack is for the arithmetic the whole scene is put
        through at once -- the camera product and the frustum test. The
        *objects* are for everything that remembers a per-object answer between
        frames: the transform cache hands back one matrix object while a node is
        unmoved and a fresh one once it moves, so a memo can read "this has not
        moved" straight off the identity. A row of the stack carries the same
        numbers but is a new object every frame, and every such memo keyed on it
        would miss every time.

        ``paths`` are the paths of the scene's renderable nodes, and ``mode`` the pass
        each node's volume is asked of.

        ``fresh`` walks into arrays of its own rather than the frame's, for a
        walk of paths other than the frame's (a RenderedTexture's scene).
        """
        count = len(paths)
        points = None if fresh else self.points
        if points is None or len(points) != count:
            points = zeros( (count, 8, 4), 'f' )
            if not fresh:
                self.points = points
        matrices = None if fresh else self.matrices
        if matrices is None or len(matrices) != count:
            matrices = zeros( (count, 4, 4), 'd' )
            if not fresh:
                self.matrices = matrices
        walk = None if fresh else self.memo
        if walk is not None and not walk.fits( paths, points, matrices ):
            walk = None
        if walk is None:
            walk = WalkMemo( paths, points, matrices )
            if not fresh:
                self.memo = walk
        walked = walk.entries
        changed = False
        generation = shapestate.generation()
        # The shapes whose states have changed since the walk, where that is known: None says any path may differ.
        named: Optional[set[Any]] = None
        if walk.result is not None:
            named = set() if walk.generation == generation else shapestate.changed_since( walk.generation )
        previous = walk.result if named is not None else None
        unmoved = walk.generation == generation
        touched: list[int] = []
        if named is None:
            candidates: Iterable[int] = range( len( paths ) )
        else:
            # Only a path whose matrix moved, one whose entry is made afresh every frame and one whose
            # shape's state changed can differ from its entry.
            touched = walk.positionsOf( named )
            candidates = sorted( {*walk.moved(), *walk.volatile, *touched} )
        for index in candidates:
            path = paths[index]
            held = walked[index]
            # A shape no field has touched is where it was while its matrix is the one it had, and
            # its volume is the one it had with the corners it had.
            if held is not None and path.transformMatrix() is held.matrix and held.unchanged():
                continue
            entry = walked[index] = self.walk_path( index, path, points, matrices, mode )
            walk.holders[index] = matrix_holder( path )
            walk.raws[index] = entry.matrix
            changed = True
        if changed:
            walk.volatile = [index for index, entry in enumerate( walked ) if entry is not None and not entry.kept]
        walk.generation = generation
        if not changed and walk.result is not None:
            return walk.result
        entries = cast( 'list[WalkedPath]', walked )
        result = GatheredPaths(
            list(paths), walk.nodes, matrices, [entry.own for entry in entries],
            [entry.volume for entry in entries], points,
            array( [entry.bounded for entry in entries], dtype=bool ),
            array( [entry.drawing for entry in entries], dtype=bool ),
            array( [entry.corners is None for entry in entries], dtype=bool ),
            [entry.fixed for entry in entries],
            self.carried( previous, unmoved, touched ),
        )
        walk.result = result
        return result

    @staticmethod
    def carried( previous: Optional[GatheredPaths], unmoved: bool, touched: list[int] ) -> dict[Hashable, Any]:
        """What the table before made from its nodes that a table made now starts with

        While no state has changed that is every :data:`NODE_ANSWERS` answer, though a path whose entry is made
        again each frame (an emitter whose volume covers its living particles) makes a new table. Where some
        have, which have named the shapes of the paths ``touched``, it is the answers of the types of the nodes,
        the columns of states with those paths to be asked again (:meth:`GatheredPaths.column`) and what is known
        of what the other paths are drawn with.
        """
        if previous is None:
            return {}
        held = previous.derived
        if unmoved:
            return {key: value for key, value in held.items() if key in NODE_ANSWERS}
        carried: dict[Hashable, Any] = {key: value for key, value in held.items() if key in TYPE_ANSWERS}
        if LOOKS_ANSWER in held:
            carried[LOOKS_ANSWER] = held[LOOKS_ANSWER].forgetting( touched )
        for key in COLUMN_ANSWERS:
            if key in held:
                carried[('stale', key)] = (held[key], touched)
        return carried

    def walk_path( self, index: int, path: Any, points: Any, matrices: Any, mode: Any ) -> 'WalkedPath':
        """What the walk keeps of one path: its matrices, volume and corners, written into row ``index``"""
        node = path[-1]
        raw = matrix = path.transformMatrix()
        stateful = shapestate.stateful( node )
        state = None
        if stateful:
            state = shapestate.state_of( node )
            origin = state.origin
            nothing = not state.drawing
        else:
            placing = getattr( node, 'meshOrigin', None )
            origin = placing() if placing is not None else None
            drawsNothing = getattr( node, 'drawsNothing', None )
            nothing = drawsNothing is not None and drawsNothing()
        if origin is not None:
            matrix = self.placed_matrix( path, matrix, origin )
        matrices[index] = matrix
        fixed = None
        if state is not None and shapestate.sorts_by_state( node ):
            fixed = state.sort_fixed if state.sort_fixed is not None else (
                shapestate.BY_VIEW if state.by_view else None )
        elif shapestate.neutral( node ):
            fixed = getattr( node, 'fixedSortKey', None )
        if nothing:
            return WalkedPath( node, raw, matrix, None, False, False, False, None, state, fixed )
        if origin is not None:
            volume = node.meshVolume( mode )
        else:
            volume = node.boundingVolume( mode ) if hasattr(
                node, 'boundingVolume' ) else None
        corners = None
        found = None
        if volume is not None:
            try:
                found = volume.getPoints()
                corners = asarray( found, 'f' )
            except (AttributeError, boundingvolume.UnboundedObject):
                corners = None
        has_corners = corners is not None and corners.shape == (8, 4)
        if has_corners:
            points[index] = corners
        # Only a shape drawn from its own coordinates with a volume it holds is read again from its
        # matrix: a volume that is asked for each frame answers for the frame.
        kept = ((stateful or shapestate.neutral( node )) and origin is None and not nothing
                and boundingvolume.getCachedVolume( node ) is volume)
        return WalkedPath( node, raw, matrix, volume, has_corners, True, kept, found, state, fixed )

    def placed_matrix( self, path: Any, matrix: Any, origin: Any ) -> Any:
        """`matrix` with the geometry's `origin` moved to first, in double precision

        A shape whose geometry is drawn relative to an origin of its own
        (``Shape.meshOrigin()``) is drawn, culled and lit through this
        matrix, with the geometry's own bounds (``Shape.meshVolume()``). The
        same matrix object is answered while the path's matrix and the origin
        are, so a memo keyed on a record's matrix reads "unmoved" off it.
        """
        placings = self.placings
        if placings is None:
            placings = self.placings = PathAnswers()
        held = placings.get( path )
        if held is not None and held[0] is matrix and numpy.array_equal( held[1], origin ):
            return held[2]
        moved = numpy.identity( 4 )
        moved[3, :3] = origin
        placed = moved @ asarray( matrix, 'd' )
        placings.set( path, (matrix, numpy.array( origin, 'd' ), placed) )
        return placed
