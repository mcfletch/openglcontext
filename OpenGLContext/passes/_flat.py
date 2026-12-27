"""What every flat pass does, whichever profile it draws through

The flat pass observes the scenegraph's structure and draws it once per frame
in a fixed sequence -- background, opaque, transmissive, transparent, selection
and overlay -- rather than traversing it once per rendering mode.  This module
holds the part that is the same either way: the traversal, the sorting, the
frustum culling, the pick queue and the matrix stack.

It is a base class and not something to instantiate.  The two concrete passes
are :mod:`OpenGLContext.passes.flatcore` (GLSL, core profile) and
:mod:`OpenGLContext.passes.flatcompat` (fixed function, compatibility
profile), and :mod:`OpenGLContext.passes.renderpass` chooses between them for
a context and caches the choice across frames.
"""
from __future__ import annotations

from OpenGLContext.render import compat as render_compat
from OpenGLContext.render.compat import Feature, MatrixStack
from OpenGLContext.render import immediate, resources
from OpenGLContext.render import state as render_state
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import CompareFunction, CullMode, DepthState, FrontFace, PolygonMode
from OpenGLContext.render.state import BLEND_ALPHA, ColorMask, PipelineState
import contextlib
from dataclasses import replace
import functools
import operator
import threading
import weakref
from operator import itemgetter
from types import MappingProxyType
from collections.abc import Callable, Hashable, Iterable, Iterator, Mapping, Sequence
from typing import Any, NamedTuple, Optional, TYPE_CHECKING, cast

from OpenGLContext.scenegraph import nodepath,switch,boundingvolume,lod,lightgrid,lightprobegrid,billboard,layering
from OpenGLContext.scenegraph import rendermodes
from OpenGLContext.scenegraph import zone as zonenodes
from OpenGLContext.scenegraph import bindable
from OpenGLContext.passes import frameblocks, gbuffer, glowlights, glstate, shadersource, shapestate
from OpenGLContext.render import targets as render_targets
from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight
from OpenGLContext.arrays import (
    arange, array, asarray, dot, flatnonzero, zeros,
)
import numpy

from OpenGLContext import frustum
from OpenGLContext.move import navigationinfo
from OpenGLContext import contextresources, lighting, renderoptions
from OpenGLContext.passes import ibl, levelchoice, lightchoice, lightscope, materialpool
from OpenGLContext.passes.pickids import PickIds
from OpenGLContext.passes.disposal import let_go
from OpenGLContext.passes.framestate import FrameState
from OpenGLContext.passes.pathanswers import PathAnswers, matrix_holder
from OpenGLContext.debug.logs import getTraceback
from OpenGLContext.passes.renderfailures import describe
from OpenGLContext.passes.uploadbudget import DEFAULT_MILLISECONDS
from OpenGLContext.passes.shapedraw import frame_allows, plan_run
from OpenGLContext.scenegraph.particleswarm import ADDITIVE_SWARM_MINIMUM, swarms_of
from OpenGLContext.passes.variantdraw import VariantSelection
from OpenGLContext.passes.walklooks import WalkLooks
from OpenGLContext.passes.instancing import winding_signs
from vrml.vrml97 import nodetypes
from vrml import olist
from vrml.x3d import binding
from vrml.x3d import nodes as x3dnodes
from OpenGLContext.scenegraph import shaders
from pydispatch.dispatcher import connect

if TYPE_CHECKING:
    class _MatrixUniform:
        """The 4x4-matrix uniform the pass binds each of its matrices through.

        Its class is one of the set :mod:`OpenGLContext.scenegraph.shaders`
        builds at import from the GL matrix entry points, so what the pass needs
        of one is declared here rather than imported.  ``currentValue`` is the
        base class's customisation point for a value worked out on demand, and
        the pass replaces it per instance with a function of ``(shader, mode)``.
        """

        NEED_TRANSPOSE: bool
        NEED_INVERSE: bool
        currentValue: Callable[[Any, Any], Any]

        def __init__(self, name: str = '') -> None: ...
        def render(self, shader: Any, mode: Any) -> Any: ...
else:
    _MatrixUniform = shaders.FloatUniformm4
import logging
log = logging.getLogger( __name__ )

if TYPE_CHECKING:
    from OpenGLContext.multiview.strategy import ViewFrame
    from OpenGLContext.passes.flateffects import Lighting
    from OpenGLContext.passes.instancing import Batchers, Classifier
    from OpenGLContext.passes.uploadbudget import UploadBudget
    from OpenGLContext.passes.renderfailures import RenderFailureLog
    from OpenGLContext.passes.renderstats import RenderStats
    from OpenGLContext.passes import tonemapping
    from OpenGLContext.passes.shaderpass import SceneShaderProgram

__all__ = (
    'SGObserver',
    'FlatPass',
    'get_inv_modelproj',
    'get_inv_modelview',
    'get_modelproj',
    'get_modelview',
    'get_projection',
    'opaqueDrawOrder',
)


from OpenGLContext.passes.selection import (
    SelectionMixin,
)
from OpenGLContext.passes.flateffects import _FlatEffectsMixin
from OpenGLContext.passes.layerpass import LayeringPassMixin
from OpenGLContext.passes.multiviewpass import MultiviewPassMixin
from OpenGLContext.passes.temporalpass import TemporalVisibilityMixin
from OpenGLContext.passes.volumepass import VolumePassMixin
from OpenGLContext.passes.zonepass import ZonesMixin
from OpenGLContext.passes.probegridpass import ProbeGridMixin
from OpenGLContext.passes.clippass import ClipPlanesMixin
from OpenGLContext.passes.generatedtextures import GeneratedTexturesMixin
from OpenGLContext.passes.projectorpass import ProjectorsMixin
from OpenGLContext.passes.lightclusterpass import ClusteredLightsMixin, shading_lights

# MRT draw-buffer index carrying the packed object id (attachment 1).
OBJECT_ID_ATTACHMENT = 1


def disable_object_id_blend() -> None:
    """Keep the object-id MRT attachment out of alpha blending.

    The transparent / transmissive passes enable blending for the colour
    attachment; the same enable would blend the packed object id in attachment 1,
    so a pick behind transparent geometry reads a corrupted (averaged) id. Indexed
    blend enables (core GL 3.3) switch blending off for just that attachment. A
    later ``glEnable(GL_BLEND)`` re-enables all attachments, so this must be issued
    after each pass turns blending on. Best-effort: drivers without indexed enables
    simply keep the prior (harmless in the single-attachment case) behaviour.
    """
    try:
        immediate.disable_attachment_blend(OBJECT_ID_ATTACHMENT)
    except Exception as err:
        log.debug("indexed blend disable unavailable: %s", err)


def opaqueDrawOrder(opaque: Sequence[tuple[Any, Any]],
                    program: Optional[Callable[[Any], Any]] = None) -> list[tuple[Any, Any]]:
    """``(index, record)`` pairs in the order the opaque shapes are drawn.

    Grouped by appearance, since a CAD assembly is hundreds of parts sharing a
    handful of appearances and consecutive shapes sharing one skip the
    appearance upload; nearest first within a group, so early depth rejection
    still helps.  The groups come in the order their first shape does, and
    shapes at one depth keep the order they arrived in: where two fragments
    land at the same depth the later draw is the one seen, so an order that
    changed from run to run would change the frame. A shape whose appearance
    sets its own blend or depth state comes after the others, so a DepthMode's
    test is made against the rest of the scene. Where ``program`` says which lit
    program a record is drawn with, the shapes of one program are drawn together,
    the programs in the order their first shape comes.
    """
    rank: dict[Any, int] = {}
    programs: dict[Any, int] = {}
    keyed = []
    moded = rendermodes.mode_memo()
    for item in opaque:
        record = item[1]
        appearance = getattr(record[5], 'appearance', None)
        order = rank.setdefault((getattr(appearance, 'material', None), appearance), len(rank))
        chosen = programs.setdefault(program(record), len(programs)) if program is not None else 0
        keyed.append(((moded(appearance), chosen, order, -record[1][3][2]), item))
    keyed.sort(key=itemgetter(0))
    return [item for _key, item in keyed]


#: The state a frame's opaque shapes are drawn in.
FRAME_STATE = PipelineState(
    cull=CullMode.BACK, front_face=FrontFace.CCW, depth=DepthState(True, CompareFunction.LESS))
#: Transparent shapes write no depth and pass at equal depth; the opaque state after them keeps the equal-depth function.
TRANSPARENT_DEPTH = DepthState(False, CompareFunction.LESS_EQUAL)
OPAQUE_DEPTH = DepthState(True, CompareFunction.LESS_EQUAL)


def background_matrix(view: Any, path: Any) -> Any:
    """The modelview the background at the end of ``path`` is drawn with, from ``view``, the camera's rotation alone.

    Row vectors: the background is turned as the Transforms it is in turn it, then seen by the camera.  It moves with the camera,
    wherever those Transforms put it.
    """
    return dot(path.transformMatrix(translate=0, scale=0, rotate=1), view)


class GatheredPaths( NamedTuple ):
    """One frame's answers about every renderable path in the scene.

    What :meth:`FlatPass.gatherPaths` produces and everything else in the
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
#: The keys of :meth:`GatheredPaths.derive` and :meth:`GatheredPaths.column` whose answers are made from the table's nodes and their states alone.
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
        """Whether the entry still describes its node: it is kept, and its state, volume and corners are the ones it had"""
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


#: Sets of records :meth:`FlatPass.renderSet` keeps: the views of a frame, a mirror's each. Together they keep at
#: most :data:`RECORD_MEMO_ROWS` records, so a camera moving over a large scene holds the sets of a frame or two.
RECORD_MEMOS = 6
RECORD_MEMO_ROWS = 20000


def _make_room( memos: dict[Any, Any], walk_of: Callable[[Any], Any], rows_of: Callable[[Any], int],
                gathered: GatheredPaths, incoming: int ) -> None:
    """Drop from ``memos``, oldest first, what a set of ``incoming`` records made from ``gathered`` has no room beside

    Everything made from another walk goes, and then the oldest until fewer than :data:`RECORD_MEMOS` sets are
    held and they and the incoming set hold at most :data:`RECORD_MEMO_ROWS` records.
    """
    for stale in [key for key, held in memos.items() if walk_of( held ) is not gathered]:
        del memos[stale]
    while memos and (len( memos ) >= RECORD_MEMOS
                     or sum( rows_of( held ) for held in memos.values() ) + incoming > RECORD_MEMO_ROWS):
        del memos[next( iter( memos ) )]


class _Layout( NamedTuple ):
    """What a record set is made of other than its modelviews, kept for a frame that keeps the same paths of the same walk"""

    gathered: GatheredPaths
    #: The frame's layer mask, projection and viewport, which the keys were made under.
    inputs: tuple[Any, ...]
    #: The walk's rows the frustum kept.
    keep: Any
    placed: list[int]
    keys: list[Any]
    columns: list[list[Any]]
    #: The order the records were sorted into, or None where they were in order.
    order: Optional[list[int]]
    #: The records' walk rows and whether each is blended, in record order.
    rows: Any
    blended: Any
    unbounded: bool
    seen: dict[int, Any]


class _Ordered( list ):
    """``(position, record)`` pairs of a record set in drawing order, with the positions as an array"""

    __slots__ = ('positions',)
    positions: Any


class RenderSet( list ):
    """The records :meth:`FlatPass.renderSet` answers, with what the walk knew about their volumes

    The same set is answered again while the walk, the view and the frustum are the ones it was
    made for, so what a stage works out from the records alone is kept on it (:meth:`derive`)
    and lasts exactly as long as they do.
    """

    __slots__ = ('blended', 'depths', 'derived', 'rows', 'stack', 'unbounded', 'walked')

    def __init__( self ) -> None:
        super().__init__()
        #: Whether a record's volume has no extent, so the projection cannot be trimmed to the records.
        self.unbounded = False
        self.derived: dict[Hashable, Any] = {}
        #: The walk the records were made from, and each record's row in it, whether its key says it is
        #: blended, and how far in front of the eye its origin is placed (the modelview's ``[3][2]``).
        self.walked: Optional[GatheredPaths] = None
        self.rows: Any = None
        self.blended: Any = None
        self.depths: Any = None
        #: Every record's modelview as one ``(N,4,4)`` float32 array, row ``i`` the matrix of record ``i``.
        self.stack: Any = None

    def derive( self, key: Hashable, make: Callable[[], Any] ) -> Any:
        """What ``make()`` answers for ``key``, worked out once for these records"""
        held = self.derived
        if key not in held:
            held[key] = make()
        return held[key]


class WalkMemo:
    """The walk of the scene one frame made, kept for the frames that follow

    A scene that is not being edited has the same paths in the same places
    from frame to frame. The walk is made again for a path whose matrix, volume
    or shape state is not what it was, and every other path keeps its entry
    (:class:`WalkedPath`) and its rows of the frame's arrays. The table the
    walk answers is the one before while no path changed.
    """

    __slots__ = ('entries', 'generation', 'holders', 'matrices', 'nodes', 'paths', 'points', 'positions', 'raws', 'result', 'volatile')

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


class SGObserver( object ):
    """Observer of a scenegraph that creates a flat set of paths

    Uses dispatcher watches to observe any changes to the (rendering)
    structure of a scenegraph and uses it to update an internal set
    of paths for all renderable objects in the scenegraph.
    """
    INTERESTING_TYPES: list[type] = []

    #: Counts changes to the *set* of paths rendered from, so per-path data
    #: gathered against it is rebuilt rather than read against a set it no
    #: longer describes. Declared on the class rather than set up in
    #: ``__init__`` because a pass may be built by a subclass or a test harness
    #: that never reaches this one, and a gather must work on any of them.
    _pathGeneration = 0
    #: Weakrefs to the contexts this pass draws for; none for a pass built
    #: without ``__init__``.
    contexts: Sequence[Any] = ()
    #: The ``(N,8,4)`` array :meth:`_boundingArrays` stacks corners into, kept
    #: so a frame allocates nothing for a scene whose size has not changed.
    _pointsBuffer: Optional[Any] = None
    #: The walk of the last frame, kept while its paths are the ones walked: :class:`WalkMemo`.
    _walk: Optional['WalkMemo'] = None
    #: The last few records :meth:`renderSet` made, by the view, frustum and mask they were made for: the walk
    #: they were made from, the records and the placements the frustum kept. A frame draws several views.
    _recordMemo: Optional[dict[tuple[Any, ...], tuple[GatheredPaths, 'RenderSet', dict[int, Any]]]] = None

    #: What the last record set of each view was made of besides its modelviews, by the mask, projection and viewport
    #: of the view, for the next frame whose frustum keeps the same paths of the same walk.
    _layoutMemo: Optional[dict[tuple[Any, ...], '_Layout']] = None

    #: What the last opaque orders were worked out from, besides the depths: the walk, the records' rows and blended
    #: flags, the skipped records and the program order. One for each of the last :data:`RECORD_MEMOS` record sets.
    _orderMemo: Optional[list[tuple[Any, ...]]] = None
    #: The ``(N,4,4)`` array :meth:`_worldMatrices` fills each frame, kept so a
    #: frame allocates nothing for a scene whose size has not changed.
    _matrixBuffer: Optional[Any] = None
    #: Each path whose geometry is drawn from an origin of its own: (its world
    #: matrix as the transform cache handed it over, the origin, the matrix
    #: placing the geometry). An entry goes when its path is freed.
    _placings: Optional[PathAnswers[tuple[Any, Any, Any]]] = None
    #: The frame being drawn, from :meth:`drawingFrame`; None between frames.
    frameState: Optional[FrameState] = None
    #: Which copies of each declared set this gather's frustum kept, by ``id``
    #: of the record's path. Belongs to the gather rather than to the shapes: a
    #: depth pass culling against a light must not read the camera's answer.
    visiblePlacements: Optional[dict[int, Any]] = None

    def _pathSetChanged( self ) -> None:
        """Say that the set of paths to render is not the one last gathered."""
        self._pathGeneration += 1

    def __init__( self, scene: Any, contexts: Any ) -> None:
        """Initialize the FlatPass for this scene and set of contexts

        - ``scene`` - the scenegraph to manage as a flattened hierarchy
        - ``contexts`` - weakrefs to the contexts this pass draws for. A node
          with a ``bind`` method is bound to each as it comes into the scene,
          and one with an ``unbindContext`` method unbound from each as it leaves
          (:meth:`release`)
        """
        self.scene = scene
        self.contexts = contexts
        #: Which paths lead to a node of each declared interesting type.
        self.paths: dict[type, list[Any]] = {}
        #: Each integrated node -> every live path that ends at it. Keyed by
        #: the node, which its paths hold anyway.
        self.nodePaths: dict[Any, list[Any]] = {}
        if scene:
            self.integrate( scene )
        connect(
            self.onChildAdd,
            signal = olist.OList.NEW_CHILD_EVT,
        )
        connect(
            self.onChildRemove,
            signal = olist.OList.DEL_CHILD_EVT,
        )
        connect(
            self.onSwitchChange,
            signal = switch.SWITCH_CHANGE_SIGNAL,
        )
        connect(
            self.onChildrenChange,
            signal = switch.CHILDREN_CHANGE_SIGNAL,
        )
        connect(
            self.onVisibleChange,
            signal = self.VISIBLE_SIGNAL,
        )
    def integrate( self, node: Any, parentPath: Any = None ) -> None:
        """Integrate any children of node which are of interest"""
        if parentPath is None:
            parentPath = nodepath.NodePath( [] )
        todo = [ (node,parentPath) ]
        while todo:
            next,parents = todo.pop(0)
            if isinstance( next, x3dnodes.X3DBoundedObject ) and not next.visible:
                self._hidden.setdefault( next, [] ).append( parents )
                continue
            path = parents + next
            np = self.npFor( next )
            np.append( path )
            if hasattr( next, 'bind' ):
                for context in self.contexts:
                    context = context()
                    if context is not None:
                        next.bind( context )
            _ = self.npFor(next)
            for typ in self.INTERESTING_TYPES:
                if isinstance( next, typ ):
                    self.paths.setdefault( typ, []).append( path )
                    self._pathSetChanged()
            if hasattr(next, 'renderedChildren'):
                # watch for next's changes...
                for child in next.renderedChildren( ):
                    if any( child is ancestor for ancestor in path ):
                        # A document can put a node among its own descendants
                        log.warning( '%s is inside itself; it is drawn once', child )
                        continue
                    todo.append( (child,path) )
    def release( self, nodes: Optional[Iterable[Any]] = None ) -> None:
        """Unbind ``nodes`` from this pass's contexts; every node it holds, given none.

        What :meth:`integrate` bound: a node stepped or told of events through
        a context stops when the context no longer draws it.
        """
        contexts = [ context for context in ( ref() for ref in self.contexts )
                     if context is not None ]
        for node in list( self.nodePaths if nodes is None else nodes ):
            unbind = getattr( node, 'unbindContext', None )
            if unbind is not None:
                for context in contexts:
                    unbind( context )
    def npFor( self, node: Any ) -> list[Any]:
        """The paths ending at ``node``, a record made for it if it has none."""
        current = self.nodePaths.get( node )
        if current is None:
            self.nodePaths[node] = current = []
        return current
    def onSwitchChange( self, sender: Any, value: Any ) -> None:
        """A Switch has chosen a different child, or none at all.

        `value` is None for a Switch drawing nothing -- `whichChoice` of -1,
        which is how VRML97 hides a subtree. Then there is only the old path to
        break, and nothing to walk in its place.

        A Switch may name the child it already has -- level-of-detail assigns
        its choice from the viewer's distance every frame -- so a live path to
        `value` is kept rather than walked again. Exactly one survives: walking
        it afresh each time would leave a second path to the same node, and a
        third, each holding the transforms cached against it.
        """
        for path in self.nodePaths.get( sender, () ):
            keeping = None
            for childPath in path.iterchildren():
                if ( value is not None and childPath[-1] is value
                     and not childPath.broken and keeping is None ):
                    keeping = childPath
                else:
                    childPath.invalidate()
            if value is not None and keeping is None:
                self.integrate( value, path )
        self.purge()
    #: Guards :attr:`_pendingWalks`, which any thread adds to.
    _pendingLock = threading.Lock()

    @property
    def _pendingWalks( self ) -> 'weakref.WeakSet[Any]':
        """Nodes whose rendered children were replaced since the last frame"""
        found: 'weakref.WeakSet[Any]' = self.__dict__.setdefault(
            '_pendingWalksSet', weakref.WeakSet() )
        return found

    @property
    def _hidden( self ) -> 'weakref.WeakKeyDictionary[Any, list[Any]]':
        """Each node whose X3D `visible` is false -> the parent paths it was hidden from"""
        found: 'weakref.WeakKeyDictionary[Any, list[Any]]' = self.__dict__.setdefault(
            '_hiddenNodes', weakref.WeakKeyDictionary() )
        return found

    #: Sent when any node's X3D `visible` is set: one field, declared on
    #: `X3DBoundedObject`, for every grouping node and shape.
    VISIBLE_SIGNAL = ( 'set', x3dnodes.X3DBoundedObject.visible )

    def onVisibleChange( self, sender: Any, value: Any ) -> None:
        """`sender`'s X3D `visible` has been set: drop its paths, or walk it again"""
        if value:
            for parent in self._hidden.pop( sender, () ):
                if not parent.broken:
                    self.integrate( sender, parent )
            return
        paths = [ path for path in self.nodePaths.get( sender, () ) if not path.broken ]
        if not paths:
            return
        hidden = self._hidden.setdefault( sender, [] )
        for path in paths:
            hidden.append( path.parent )
            path.invalidate()
        self.purge()
    def onChildrenChange( self, sender: Any ) -> None:
        """`sender`'s rendered children have been replaced: walk them at the next frame

        Sent from whichever thread replaced them (an Inline's from the loader
        pool), so the walk waits for :meth:`walkPending` on the render thread.

        The other handlers that change the path tables (:meth:`onChildAdd`,
        :meth:`onChildRemove`, :meth:`onSwitchChange`, :meth:`onVisibleChange`)
        run on the thread that set the field. A scene that is being drawn is
        changed on the render thread, as the render queue and the physics
        thread's updates do, and an Inline's read is the one loader that
        changes it from another thread.
        """
        with self._pendingLock:
            self._pendingWalks.add( sender )
    def walkPending( self ) -> None:
        """Walk again each node whose rendered children were replaced; once a frame"""
        with self._pendingLock:
            pending = list( self._pendingWalks )
            self._pendingWalks.clear()
        for sender in pending:
            self._walkAgain( sender )
        if pending:
            self.purge()
    #: The lights of the scene's glowing shapes (``emissiveLights``), under a group walked beside the scene; None until the option is on.
    _glowLights: Optional[glowlights.GlowLights] = None

    def placeGlowLights( self, context: Any ) -> None:
        """Have the lights of the scene's glowing shapes walked with its own lights, where ``emissiveLights`` is on; once a frame

        The lights are made again where a path was added or removed, or a shape's state or volume was cleared, since the frame
        before; the walk of their own group counts as neither.
        """
        threshold = glowlights.lamp_threshold( context )
        held = self._glowLights
        if threshold <= 0.0:
            if held is not None and held.clear():
                self._walkAgain( held.group )
                self.purge()
            return
        if held is None:
            held = self._glowLights = glowlights.GlowLights()
            self.integrate( held.group )
        budget = self.glowShadowBudget()
        if held.update( self.paths.get( nodetypes.Rendering, () ), threshold, (self._pathGeneration, shapestate.generation()), budget ):
            self._walkAgain( held.group )
            self.purge()
            held.keep( (self._pathGeneration, shapestate.generation()), threshold )

    def glowShadowBudget( self ) -> int:
        """The shadow maps left for the lights of glowing shapes once the scene's own casting lights have theirs; 0 for no limit,
        where no shadows are drawn or none is left"""
        if not getattr( self, 'use_shadows', False ):
            return 0
        own = sum( 1 for path in self.paths.get( nodetypes.Light, () )
                   if not hasattr( path[-1], '_shadow_ignores' ) and getattr( path[-1], 'shadows', True ) )
        return max( 0, shadersource.resolve_shadow_config()[0] - own )

    def _walkAgain( self, node: Any ) -> None:
        """Walk the children of ``node``, which were replaced, again under each of its paths; the caller purges the old paths"""
        for path in list( self.nodePaths.get( node, () ) ):
            for childPath in path.iterchildren():
                childPath.invalidate()
            for child in node.renderedChildren():
                self.integrate( child, path )

    def onChildAdd( self, sender: Any, value: Any ) -> None:
        """Sender has a new child named value

        Every pass is told of every node's new children, whichever scene the
        node is in; one that holds no path to `sender` leaves it alone, since
        asking it for its rendered children can build what a node of another
        scene, still being read, is not ready to answer.
        """
        paths = list( self.nodePaths.get( sender, () ) )
        if paths and hasattr( sender, 'renderedChildren' ):
            if value in sender.renderedChildren():
                for path in paths:
                    self.integrate( value, path )
    def onChildRemove( self, sender: Any, value: Any ) -> None:
        """Invalidate all paths where sender has value as its child IFF child no longer in renderedChildren

        A sender this pass holds no path to is left alone, as in :meth:`onChildAdd`.
        """
        if self.nodePaths.get( sender ) and hasattr( sender, 'renderedChildren' ):
            children = sender.renderedChildren()
            if value not in children:
                for path in self.nodePaths.get( sender, () ):
                    for childPath in path.iterchildren():
                        if childPath[-1] is value:
                            childPath.invalidate()
                self.purge()
    def purge( self ) -> None:
        """Drop every path whose subtree has left the scenegraph

        Both records have to let go. ``paths`` is the draw set a render walks;
        ``nodePaths`` is keyed by node and holds a path for every integrated
        node, including nodes this pass draws nothing for, so it cannot be
        maintained from ``paths`` alone.

        A path left in either record keeps alive every transform matrix cached
        against it, and each of those caches stays registered for the fields it
        depends on. Content streaming in and out of a world then grows the set
        of receivers every sender must notify, so the cost of a frame rises
        with how long the session has run rather than with what is on screen.
        """
        dropped = []
        gone: list[Any] = []
        for _key, values in self.paths.items():
            live = []
            for v in values:
                if v.broken:
                    dropped.append( v )
                else:
                    live.append( v )
            if len(live) != len(values):
                self._pathSetChanged()
            values[:] = live
        for node in list( self.nodePaths ):
            paths = self.nodePaths[node]
            # By identity, not equality: two distinct paths running the same
            # route compare equal, and only this one is known to be broken.
            live = [ p for p in paths if not p.broken ]
            if len(live) == len(paths):
                continue
            dropped.extend([ p for p in paths if p.broken ])
            if live:
                paths[:] = live
            else:
                del self.nodePaths[node]
                gone.append( node )
        self.release( gone )
        # Retire the removed paths' persistent picking ids: they stop being live,
        # and go on naming their paths only for the frames the id buffers that
        # hold them are in use (:class:`~OpenGLContext.passes.pickids.PickIds`).
        sel_map = getattr( self, '_sel_id_map', None )
        if sel_map is not None:
            for v in dropped:
                oid = getattr( v, '_sel_id', 0 )
                if oid:
                    sel_map.retire( oid )

def get_modelview( shader: Any, mode: Any ) -> Any:
    return mode.matrix 
def get_projection( shader: Any, mode: Any ) -> Any:
    return mode.projection 
def get_modelproj( shader: Any, mode: Any ) -> Any:
    return dot( mode.matrix, mode.projection )

def get_inv_modelview( shader: Any, mode: Any ) -> Any:
    return dot( mode.viewPlatform.modelMatrix(inverse=True), mode.renderPath.transformMatrix( inverse=True ) )
def get_inv_projection( shader: Any, mode: Any ) -> Any:
    # The projection being drawn with, which in a tile of several views is
    # not what the camera would compute for the whole window.
    return numpy.linalg.inv( asarray( mode.projection, 'd' ) )
def get_inv_modelproj( shader: Any, mode: Any ) -> Any:
    mv = get_inv_modelview( shader, mode )
    proj = get_inv_projection( shader, mode )
    return dot( proj, mv )

def _color_select_render(pass_obj: 'FlatPass', mode: Any, toRender: Sequence[Any],
                         events: dict[Any, Any], *,
                         id_shift: int, read_alpha: bool,
                         setup_fixed_function: bool,
                         require_pick_enabled: bool,
                         missed: Optional[list[Any]] = None) -> None:
    """Shared legacy colour-buffer pick.

    ``missed``, where given, takes the events that hit nothing rather than
    their being dispatched, for a layer beneath to resolve; an event that
    hits is dispatched with the layer being drawn.

    Draws every renderable path in a unique colour-encoded id, reads back the id
    under each pick point and resolves it to a path. The compatibility and
    core-fallback passes differ only in how the id is packed and read and whether
    the fixed-function lighting state is toggled -- passed in here so the ~90-line
    body lives in one place rather than in a copy each. This is the legacy
    fallback; the modern path is ``SelectionMixin`` (MRT).
    """
    self = pass_obj
    compat = self.compat
    render_targets.clear(color=(0, 0, 0, 0), depth=1.0)
    if setup_fixed_function:
        compat.disable(Feature.LIGHTING)
        compat.enable(Feature.COLOR_MATERIAL)

    self.visible = False
    self.transparent = False
    self.lighting = False
    self.textured = False

    matrix = self.matrix
    drawing = getattr(self, 'drawingLayer', None)
    layer = drawing() if drawing is not None and getattr(self, 'layered', False) else None
    id_map: dict[int, Any] = {}

    pick_points: dict[tuple[int, int], list[Any]] = {}
    min_x, min_y = self.getViewport()[2:]
    max_x, max_y = 0, 0
    offset = 1   # half of the 2px pick square
    for event in events.values():
        x, y = key = tuple(event.getPickPoint())
        pick_points.setdefault(key, []).append(event)
        min_x = min((x - offset, min_x))
        max_x = max((x + offset, max_x))
        min_y = min((y - offset, min_y))
        max_y = max((y + offset, max_y))
    min_x = int(max((0, min_x)))
    min_y = int(max((0, min_y)))
    if max_x < min_x or max_y < min_y:
        return   # no pick points

    cd = mode.context.contextDefinition
    debug_selection = cd.debugSelection and (cd.pickEnabled or not require_pick_enabled)
    if not debug_selection:
        render_state.set_scissor((min_x, min_y, int(max_x) - min_x, int(max_y) - min_y))

    compat.matrix_mode(MatrixStack.MODELVIEW)
    try:
        id_holder = array([0, 0, 0, 0], 'B')
        id_setter = id_holder.view('<I')
        for index, (_key, mvmatrix, _tmatrix, _bvolume, path, node) in enumerate(toRender):
            color_id = (index + 1) << id_shift
            id_setter[0] = color_id
            compat.set_color_bytes(id_holder)
            self.matrix = mvmatrix
            self.renderPath = path
            compat.load_matrix(mvmatrix)
            node.Render(mode=self)
            id_map[color_id] = path
        depth_pixel = array([[0]], 'f')
        for point, event_set in pick_points.items():
            px, py = int(point[0]), int(point[1])
            texel = render_targets.window_target().read_color(px, py, 1, 1)
            # A pick drawn without alpha has no fourth byte: it is not what the id packed.
            lpixel = int(numpy.ascontiguousarray(texel).view('<u4')[0, 0, 0]) & (0xFFFFFFFF if read_alpha else 0xFFFFFF)
            paths = id_map.get(lpixel, [])
            depth_pixel[0][0] = render_targets.window_target().read_depth(px, py)[0, 0]
            for event in event_set:
                if missed is not None and not paths:
                    missed.append(event)
                    continue
                self._dispatchPickEvent(
                    mode, event, [paths], point[0], point[1], depth_pixel[0][0],
                    matrix, self.projection, self.viewport, layer=layer)
    finally:
        compat.set_color(1.0, 1.0, 1.0, 1.0)
        compat.disable(Feature.COLOR_MATERIAL)
        compat.enable(Feature.LIGHTING)
        render_state.set_scissor(None)


def presentFrame( context: Any ) -> Any:
    """Hand the finished frame to ``context`` to put on the screen.

    Not ``SwapBuffers``: presenting the frame is the context's own step, and it
    is the last moment the frame can be read -- the screenshot key and the
    capture machinery both read it there.  See
    :meth:`OpenGLContext.context.Context.presentFrame`.  A context that predates
    that method, or that is not one of ours, is simply swapped.
    """
    present = getattr( context, 'presentFrame', None )
    if present is not None:
        return present()
    return context.SwapBuffers()


class FlatPass( ClusteredLightsMixin, _FlatEffectsMixin, VolumePassMixin, TemporalVisibilityMixin, LayeringPassMixin, MultiviewPassMixin,
                ProbeGridMixin, ZonesMixin, ClipPlanesMixin,
                GeneratedTexturesMixin, ProjectorsMixin, SelectionMixin, SGObserver ):
    """Flat rendering pass with a single function to render scenegraph

    Uses structural scenegraph observations to allow the actual
    rendering pass be a simple iteration over the paths known
    to be active in the scenegraph.

    Rendering Attributes:

        visible -- whether we are currently rendering a visible pass
        transparent -- whether we are currently doing a transparent pass
        lighting -- whether we currently are rendering a lit pass
        context -- context for which we are rendering
        cache -- cache of the context for which we are rendering
        projection -- projection matrix of current view platform
        modelView -- model-view matrix of current view platform
        viewport -- 4-component viewport definition for current context
        frustum -- viewing-frustum definition for current view platform
        MAX_LIGHTS -- queried maximum number of lights

        use_shaders -- whether to use shader-based rendering (core-profile compatible)
        shader_mode -- indicates shader mode is active (for geometry nodes to check)
        shader_program -- the SceneShaderProgram instance when use_shaders is True
        passCount -- not used, always set to 0 for code that expects a
        passCount to be available.
        transform -- ignored, legacy code only
    """
    passCount = 0
    #: Whether this pass writes its frame through a tone curve and exposure
    #: (:meth:`frameDisplay`).
    toneMapped = False
    visible = True
    transparent = False
    transform = True
    lighting = True
    lightingAmbient = True
    lightingDiffuse = True

    # this are now obsolete...
    selectNames = False
    selectForced = False

    cache = None

    #: What the frame being drawn cost, in shapes and draw calls.  Read
    #: through the developer overlay; see OpenGLContext.passes.renderstats.
    _stats: Optional['RenderStats'] = None

    #: What could not draw, for the life of this pass rather than of a frame.
    #: See OpenGLContext.passes.renderfailures.
    _failures: Optional['RenderFailureLog'] = None

    _pipeline: Any = None

    @property
    def pipeline(self) -> Any:
        """The pipeline state cache of the context this pass draws in; see :mod:`OpenGLContext.render.state`."""
        held = self._pipeline
        return held if held is not None else render_state.cache()

    @pipeline.setter
    def pipeline(self, cache: Any) -> None:
        self._pipeline = cache

    @property
    def stats(self) -> 'RenderStats':
        """This pass's frame counts, made on first use and then reused.

        One object for the life of the pass rather than one per frame, so a
        context that took a reference to it keeps reading live numbers.
        """
        if self._stats is None:
            from OpenGLContext.passes.renderstats import RenderStats
            self._stats = RenderStats()
        return self._stats

    _uploads: Optional['UploadBudget'] = None

    @property
    def uploads(self) -> 'UploadBudget':
        """The time this frame has spent making GL objects, against what it may spend (:mod:`OpenGLContext.passes.uploadbudget`)"""
        if self._uploads is None:
            from OpenGLContext.passes.uploadbudget import UploadBudget
            self._uploads = UploadBudget()
        return self._uploads

    @property
    def failures(self) -> 'RenderFailureLog':
        """The causes of failure this pass has seen, made on first use."""
        if self._failures is None:
            from OpenGLContext.passes.renderfailures import RenderFailureLog
            self._failures = RenderFailureLog()
        return self._failures

    def renderFailed(self, where: str, node: Any, err: BaseException) -> None:
        """Note that ``node`` did not draw as it should have, and say so once.

        Catching what a node raises is what keeps one bad node from taking the
        frame with it; counting it is what keeps the resulting black window from
        being silent. The explanation goes out for the first occurrence of each
        cause and the rest are tallied for the summary at teardown.
        """
        if self.failures.record(where, node, err):
            log.error('Failure in %s render: %s', where, describe(err))

    def recoverFromFailedDraw(self, shader: Any) -> None:
        """Put the pass's lit program back after a draw that raised.

        A geometry binds a program of its own and its vertex array, and puts
        the pass's program back when it has drawn; one that raised in between
        leaves them bound, and the next shape's matrices would be set at the
        lit program's uniform locations on the wrong program.
        """
        resources.unbind_vertex_array()
        shader.use(lit=True)

    def reportFailures(self) -> None:
        """Say what this pass could not draw, if anything failed at all.

        Through ``_failures`` rather than :attr:`failures` so a pass that had
        nothing go wrong does not make a log to report an empty one.
        """
        if self._failures is not None:
            self._failures.report()

    # Shader-based rendering support
    use_shaders: bool = False
    shader_mode: bool = False  # Set True during shader render passes
    shader_program: Optional['SceneShaderProgram'] = None
    _shader_program_instance: Optional['SceneShaderProgram'] = None

    # Shadow-mapping support (provided by ShadowMapMixin; no-ops on the base pass)
    use_shadows: bool = False
    shadow_pass: bool = False

    # IBL / transmission / bloom / cull phases live in _FlatEffectsMixin; the
    # first-frame block sets _gl_renderer, which those phases read.
    _gl_renderer: str = ''

    def prepareShadowReads(self, shader: Any) -> None:  # noqa: ARG002 the shadow mixin says how the program reads shadow maps
        """Have the lit program read shadow maps in the order the context names (mixin override); the base pass has no shadows"""

    def renderShadowMaps(self, toRender: list[Any]) -> None:
        """Render shadow depth maps before the lit passes (mixin override)."""
        return None   # base pass has no shadows; ShadowMapMixin overrides this

    def prepareGroupMotion(self, groups: Sequence[Any]) -> None:  # noqa: ARG002 passes that draw motion say where groups stood
        """Work out together where the members of ``groups`` stood a frame ago; the base pass draws none"""

    def _beginDepthFrame(self) -> None:
        """Forget what the frame before kept of its figures' joint ranges (mixin override)."""
        return None   # base pass has no joint claims; ShadowMapMixin overrides this

    def renderFrameShadows(self, frames: Sequence['ViewFrame'],
                           active: 'ViewFrame') -> None:
        """Render the shadow maps once, for every view of the frame to read.

        Spot and point maps do not depend on the camera. The directional
        cascades are fitted to one view -- the active one, or, where it draws
        nothing that casts a shadow, the first view that does -- and that view
        is marked ``fitted``; every other view picks each fragment's cascade by
        which map holds it.
        """
        from OpenGLContext.passes.shadowmixin import casts_shadow

        def casts(frame: 'ViewFrame') -> bool:
            return any(casts_shadow(record[5]) for record in frame.toRender)

        fit = next((frame for frame in [active, *frames] if casts(frame)), active)
        for frame in frames:
            frame.fitted = frame is fit
        if fit is active:
            self.renderShadowMaps(active.toRender)
            return
        self.applyViewFrame(fit, gl=False)
        try:
            self.renderShadowMaps(fit.toRender)
        finally:
            self.applyViewFrame(active, gl=False)

    def bindShadowUniforms(self, fitted: bool = True) -> None:
        """Bind shadow maps onto the lit program after lights (mixin override)."""
        return None   # base pass has no shadows; ShadowMapMixin overrides this

    def bindNoShadows(self) -> None:
        """Have the lit programs read no shadow maps (mixin override)."""
        return None   # base pass has no shadows; ShadowMapMixin overrides this

    # The selection framebuffers, picking methods and use_mrt_selection flag live
    # in SelectionMixin.
    # Frames for which to keep reading back the MRT id/depth buffers. Reading the
    # whole id+depth buffer every frame is a CPU cost and a GPU pipeline stall;
    # since the readback only feeds pick lookups, we do it only while picking is
    # active (events seen) and for a couple of frames after, then stop.
    _pick_warm_frames: int = 0
    _PICK_WARM_RESET: int = 3

    _UNIFORM_NAMES = '''mat_modelview inv_modelview tps_modelview itp_modelview 
        mat_projection inv_projection tps_projection itp_projection
        mat_modelproj inv_modelproj tps_modelproj itp_modelproj'''.split()

    #: The twelve matrix uniforms :attr:`uniforms` builds, one for each name in
    #: ``_UNIFORM_NAMES``.  Each is also kept in the list, which is what
    #: :meth:`applyUniforms` walks; the attributes are how the lazy calculators
    #: below are attached to the right one.
    uniform_mat_modelview: '_MatrixUniform'
    uniform_inv_modelview: '_MatrixUniform'
    uniform_tps_modelview: '_MatrixUniform'
    uniform_itp_modelview: '_MatrixUniform'
    uniform_mat_projection: '_MatrixUniform'
    uniform_inv_projection: '_MatrixUniform'
    uniform_tps_projection: '_MatrixUniform'
    uniform_itp_projection: '_MatrixUniform'
    uniform_mat_modelproj: '_MatrixUniform'
    uniform_inv_modelproj: '_MatrixUniform'
    uniform_tps_modelproj: '_MatrixUniform'
    uniform_itp_modelproj: '_MatrixUniform'

    _uniforms: Optional[list['_MatrixUniform']] = None
    @property 
    def uniforms( self ) -> list['_MatrixUniform']:
        if self._uniforms is None:
            self._uniforms = []
            for name in self._UNIFORM_NAMES:
                attr = 'uniform_%s'%(name,)
                uniform = _MatrixUniform( name=name )
                self._uniforms.append( uniform )
                setattr( self, attr, uniform )
                if name.startswith( 'tps_' ) or name.startswith( 'itp_' ):
                    uniform.NEED_TRANSPOSE = True 
                else:
                    uniform.NEED_TRANSPOSE = False
                if name.startswith( 'inv_' ) or name.startswith( 'itp_' ):
                    uniform.NEED_INVERSE = True 
                else:
                    uniform.NEED_INVERSE = False 
            # now set up the lazy calculation operations 
            self.uniform_mat_modelview.currentValue = get_modelview
            self.uniform_mat_projection.currentValue = get_projection
            self.uniform_mat_modelproj.currentValue = get_modelproj
            self.uniform_tps_modelview.currentValue = get_modelview
            self.uniform_tps_projection.currentValue = get_projection
            self.uniform_tps_modelproj.currentValue = get_modelproj
            
            self.uniform_inv_modelview.currentValue = get_inv_modelview
            self.uniform_inv_projection.currentValue = get_inv_projection
            self.uniform_inv_modelproj.currentValue = get_inv_modelproj
            self.uniform_itp_modelview.currentValue = get_inv_modelview
            self.uniform_itp_projection.currentValue = get_inv_projection
            self.uniform_itp_modelproj.currentValue = get_inv_modelproj
            
        return self._uniforms
    
    def applyUniforms( self, shader: Any ) -> None:
        """Apply our uniforms to the shader as appropriate"""
        for uniform in self.uniforms:
            uniform.render( shader, self )

    def getShaderProgram(self) -> 'SceneShaderProgram':
        """Get or create the shader program for this render pass.

        Returns:
            SceneShaderProgram instance
        """
        if self._shader_program_instance is None:
            from OpenGLContext.passes.pbrpass import PBRShaderProgram  # noqa: PLC0415 pbrpass imports this module
            self._shader_program_instance = PBRShaderProgram()
        return self._shader_program_instance

    def current_program(self) -> int:
        """The GL program this pass currently expects bound during its geometry loop.

        A raw-GL geometry node (vegetation, terrain, particles) that binds its own
        program to draw restores to this afterwards, so the pass's meshes keep the
        program the pass bound for them -- without a ``glGetIntegerv(GL_CURRENT_PROGRAM)``
        round-trip per node. The live program is tracked on the pass's
        ``shader_program``."""
        sp = self._shader_program_instance
        if sp is None:
            return 0
        return int(getattr(sp, '_active_program', 0) or getattr(sp, 'program', 0) or 0)

    def setupShaderLights(self, matrix: Any) -> None:
        """Set up lights for shader-based rendering.

        Args:
            matrix: Base modelview matrix (camera view matrix)
        """
        from OpenGLContext.passes.shaderpass import configure_light_from_node

        shader = self.shader_program
        assert shader is not None, 'shader lights are only set up in shader mode'
        shader.use(lit=True)  # Ensure shader is bound before setting uniforms
        ceiling = self.maxLights(shader.MAX_LIGHTS)
        # More lights than slots are listed by cell (lightclusterpass), and
        # the slots hold what a list cannot.
        listed = self.listLights(shader, matrix)
        lamps = self.sceneLamps(matrix, ceiling) if listed is None else listed.lamps
        light_count = len(lamps)
        # Which light went into which slot, for the zones' per-draw light mask.
        bound = [light_node for light_node, _path, _matrix in lamps]
        bound_paths = [path for _node, path, _matrix in lamps]
        lit = [(light_node, light_matrix) for light_node, _path, light_matrix in lamps]
        self.boundLights = bound
        self.boundPaths = bound_paths
        self.setupProjectors(self.lightSet().projectors)
        self.lightScopes = self.lightScopes.following(
            lightscope.scoped_lights(bound_paths) + (() if listed is None else listed.scopes)
            + self.projectorScopes() + self.environmentScopes())
        # What a shape drawn by an X3D shader sets its lights from
        # (scenegraph.x3dshaders): each light with its eye-space matrix, in
        # slot order, whether the headlight follows them, and the view.
        self.shaderLights = lit
        self.shaderViewMatrix = matrix
        self.shaderHeadlight = (self.hasHeadlight(light_count) and light_count < ceiling
                                if listed is None else listed.headlight)

        # The slots are written to the values together and the block is committed once.
        with frameblocks.writing_lights(shader.flushDraws):
            for slot, (light_node, _path, light_matrix) in enumerate(lamps):
                configure_light_from_node(shader, slot, light_node, light_matrix)
            if self.shaderHeadlight:
                # Directional along the view, given in eye space.
                shader.set_light(light_count, light_type='directional',
                                 color=(1.0, 1.0, 1.0), direction=(0.0, 0.0, -1.0),
                                 intensity=1.0)
                light_count += 1
            shader.set_num_lights(light_count)

    #: The view, the lights and the ceiling the last :meth:`sceneLamps` chose among more lights than the ceiling for, and the indices of what it chose.
    _nearestLamps: Optional[tuple[tuple[Any, ...], Any]] = None

    def sceneLamps(self, matrix: Any, ceiling: int) -> list[tuple[Any, Any, Any]]:
        """The scene's lights a frame binds, in slot order: ``(node, path, matrix)`` each

        ``matrix`` is the light's modelview under the view ``matrix``, which
        takes its position and direction to eye space as ``glLightfv`` does.
        At most ``ceiling``; lights that are off, image-based lights and
        texture projectors are left out. Of more lights than that, the
        directional ones bind first and then the nearest to the camera. A
        program that lists lights by cell is given every light another way
        (:meth:`~OpenGLContext.passes.lightclusterpass.ClusteredLightsMixin.listLights`);
        this is what a program without that binds.
        """
        lights = self.lightSet() if hasattr(self, 'lightSet') else None
        paths = shading_lights(self.layerPaths(nodetypes.Light)) if lights is None else lights.shading
        if len(paths) <= ceiling:
            return [(path[-1], path, dot(path.transformMatrix(), matrix)) for path in paths]
        # The frame asks several times with the same view and the same lights: the nearest are worked out once.
        stamp = (id(lights), None if lights is None else lights.revision, ceiling, numpy.asarray(matrix, dtype='d').tobytes())
        held = getattr(self, '_nearestLamps', None)
        if lights is not None and held is not None and held[0] == stamp:
            chosen = held[1]
        else:
            chosen = lightchoice.nearest_lamps(
                [getattr(path[-1], 'location', None) for path in paths],
                numpy.array([path.transformMatrix() for path in paths], dtype='d'), matrix, ceiling)
            self._nearestLamps = (stamp, chosen)
        return [(paths[at][-1], paths[at], dot(paths[at].transformMatrix(), matrix)) for at in chosen]

    def maxLights(self, ceiling: int) -> int:
        """Lights to bind this frame.  The base pass uses all the shader has."""
        return int(ceiling)

    def shaderBackgroundRender(self, vp: Any, matrix: Any) -> None:
        """Render background for shader mode.

        Uses the shader-based RenderShader method on background nodes
        when available, falling back to legacy rendering for backgrounds
        that don't support shader rendering (e.g. CubeBackground already
        has its own shader implementation).

        Args:
            vp: View platform
            matrix: Base matrix
        """
        # A clear or a draw of the background is no surface: it leaves the G-buffer's attachments as they were cleared.
        if self._gbuffer_active:
            gbuffer.set_writing(self.pipeline, False)
        bPath = self.currentBackground()
        ibl.follow_background(None if bPath is None else bPath[-1],
                              gradients=self.x3dLighting())
        if bPath is not None:
            # Set up matrix for background rendering
            self.matrix = background_matrix(vp.quaternion.matrix(dtype='f'), bPath)
            background = bPath[-1]
            # Check if background has shader rendering capability
            if hasattr(background, 'RenderShader'):
                background.RenderShader(mode=self, clear=True)
            else:
                # For CubeBackground or other backgrounds with their own shader
                background.Render(mode=self, clear=True)
        else:
            # Default VRML background is black
            render_targets.clear(color=(0.0, 0.0, 0.0, 1.0), depth=1.0)

    def classifier(self) -> Classifier:
        """The function that answers a shape's ``(key, instanceable)`` for an instance grouping.

        The answer is the pass's own :meth:`_instanceKey` and :meth:`_instanceable`, kept on the
        shape's state (:mod:`OpenGLContext.passes.shapestate`) under this class of pass and the
        content-collapse setting it was asked with, so a shape no field has touched is asked once.
        """
        from OpenGLContext.passes.instancing import instance_collapse_is_enabled  # noqa: PLC0415 kept with its use
        kind: Any = (type(self), instance_collapse_is_enabled())

        def compute(shape: Any) -> tuple[Any, bool]:
            key = self._instanceKey(shape)
            return key, key is not None and bool(self._instanceable(shape))

        def classify(shape: Any) -> tuple[Any, bool]:
            if shapestate.has_state(shape):
                return shapestate.state_of(shape).batched(kind, shape, compute)
            return compute(shape)
        return classify

    def batchers(self) -> Batchers:
        """The ``(key, instanceable)`` functions of :meth:`classifier`, for a grouping made from two"""
        classify = self.classifier()
        return (lambda shape: classify(shape)[0]), (lambda shape: classify(shape)[1])

    def batchingFunctions(self) -> Batchers:
        """The ``(key, instanceable)`` functions an instance grouping is made with"""
        return self.batchers()

    def renderDepthPrepass(self, records: Sequence[Any]) -> int:
        """Write the depth of the opaque records ahead of the lit draws; the count drawn

        This pass draws none. A pass whose lit program computes its position as
        the depth program does takes
        :class:`~OpenGLContext.passes.depthprepass.DepthPrepassMixin`.
        """
        return 0

    def beginPrepassTrial(self) -> Any:
        """Start timing the opaque draws of this frame, for a pass that chooses its depth pre-pass by timing; this pass has none"""
        return None

    def endPrepassTrial(self, stretch: Any) -> None:
        """Stop what :meth:`beginPrepassTrial` started"""

    def shaderRenderOpaque(self, toRender: list, id_map: Optional[dict] = None,
                           skip: Optional[set] = None) -> None:
        """Render opaque geometry using shaders, with the G-buffer attachments writable while they draw.

        See :meth:`_shaderRenderOpaque`.
        """
        stretch = self.beginPrepassTrial()
        try:
            if not self._gbuffer_active:
                self._shaderRenderOpaque(toRender, id_map, skip)
                return
            self._gbuffer_writing = self.gbufferWriting()
            gbuffer.set_writing(self.pipeline, self._gbuffer_writing)
            try:
                self._shaderRenderOpaque(toRender, id_map, skip)
            finally:
                gbuffer.set_writing(self.pipeline, False)
        finally:
            self.endPrepassTrial(stretch)

    @staticmethod
    def _arranged(arranging: Optional[tuple[Any, ...]], selection: Any, groups: list, single_recs: list) -> tuple[list, list]:
        """The instanced ``groups`` and the ``(None, record)`` pairs of ``single_recs`` in the order they are drawn in

        Batching puts what it leaves alone first; a shape with its own blend or depth state is still drawn after
        the others, and with a selection the draws of one program are together. ``arranging`` is the grouping's memo
        and the key its order was made under, where the grouping is held: the order is then kept with it and made
        again only when the shapes, their states or the variants are not what it was made from.
        """
        memo, key = arranging if arranging is not None else (None, None)
        held = None if memo is None else memo.arranged(key)
        if held is not None:
            if selection is not None:
                selection.note(held[0])
            return [groups[i] for i in held[1]], [(None, single_recs[i]) for i in held[2]]
        moded = rendermodes.mode_memo()
        singles = sorted(((None, rec) for rec in single_recs),
                         key=lambda item: moded(getattr(item[1][5], 'appearance', None)))
        found = list(groups)
        if selection is not None:
            groups = selection.grouped(groups)
            singles = selection.ordered(singles)
        if memo is not None:
            where = {id(group): at for at, group in enumerate(found)}
            place = {id(record): at for at, record in enumerate(single_recs)}
            memo.arrange(key, None if selection is None else selection.needs_seen(),
                         [where[id(group)] for group in groups], [place[id(pair[1])] for pair in singles])
        return groups, singles

    def _shaderRenderOpaque(self, toRender: list, id_map: Optional[dict] = None,
                            skip: Optional[set] = None) -> None:
        """Render opaque geometry using shaders.

        - ``toRender`` - list of (sortKey, mvmatrix, tmatrix, bvolume, path,
          node) tuples
        - ``id_map`` - optional dict to populate with {object_id: path} for MRT
          selection; where given, object IDs are set for each rendered object
        - ``skip`` - optional set of toRender indices to omit (transmissive
          shapes, which draw in shaderRenderTransmissive after the backdrop
          capture)
        """
        self.transparent = False
        debugFrustum = self.context.contextDefinition.debugBBox
        # The plan is for the view whose draw this is; a draw begun by another stage (a mirror, a zone) has none.
        temporal, self._tv_plan = self._tv_plan, None

        shader = self.shader_program
        assert shader is not None  # shader passes only run with a program bound
        shader._pick_active = id_map is not None
        shader.use(lit=True)
        # New frame: forget the last material so per-frame edits are re-uploaded.
        reset = getattr(shader, 'reset_appearance_cache', None)
        if reset is not None:
            reset()

        # Draw opaque geometry front-to-back so the GPU's early depth test can
        # reject occluded fragments before the (expensive) PBR fragment shader
        # runs -- this cuts overdraw cost, which dominates at high resolution.
        # The original toRender index is kept as the stable picking object id.
        selection = VariantSelection.for_pass(self, shader, id_map is not None)
        instancing = bool(getattr(self, 'instancing_enabled', False))
        # An instanced group is drawn by the program its members need together, so
        # the shapes batching leaves alone are ordered by program once it is done.
        program = selection.program_key if selection and not instancing else None

        def ordering() -> tuple[list[tuple[Optional[int], Any]], list[tuple], Any]:
            # The original toRender index is kept as the stable picking object id.
            pairs = None
            if program is None or selection is not None:
                pairs = self._orderedByColumns( toRender, skip, None if program is None else selection )
            if pairs is None:
                pairs = opaqueDrawOrder(
                    [(i, rec) for i, rec in enumerate(toRender) if not rec[0][0] and not (skip and i in skip)],
                    program)
            records = [rec for _i, rec in pairs]
            if not instancing:
                return pairs, records, None
            stack = toRender.stack if isinstance(toRender, RenderSet) else None
            if stack is not None:
                found = getattr( pairs, 'positions', None )
                stack = stack[[at for at, _rec in pairs] if found is None else found]
            return pairs, records, ([rec[5] for rec in records],
                                    winding_signs(stack if stack is not None else [rec[1] for rec in records]),
                                    stack)
        if program is None:
            # The same records are ordered and grouped the same way: what orders them is their
            # states, and what groups them is their shapes and the winding of their matrices.
            opaque, opaque_records, prepared = shapestate.derived(
                toRender, ('opaque', frozenset(skip) if skip else None), ordering)
        else:
            # What orders them is as above and the lit program each is drawn with.
            assert selection is not None  # a program key comes from the selection
            opaque, opaque_records, prepared, seen = shapestate.derived(
                toRender, ('opaque-by-program', frozenset(skip) if skip else None, selection.order_key()),
                lambda: (*ordering(), selection.needs_seen()))
            selection.note(seen)

        prog = shader.program

        # Instanced fast path: collapse groups of shapes that share one geometry
        # (and a compatible appearance) into single instanced draws, cutting the
        # O(N) per-object draw cost that dominates large duplicated-geometry
        # scenes. Off in the base pass; PBRPass enables it when the driver and
        # program support the per-instance attributes. Everything not grouped
        # (unique geometry, sub-threshold batches) falls through to the loop.
        singles: list[tuple[Optional[int], Any]] = opaque
        prepassed = 0
        # An instanced group is never a mirror (see PBRPass._instanceable),
        # so it draws reading no reflection.
        self.clearPlanarReflection()
        if getattr(self, 'instancing_enabled', False):
            from OpenGLContext.passes.instancing import GroupingBackoff, GroupMemo, build_instance_groups
            backoff = self.__dict__.get('_groupingBackoff')
            if backoff is None:
                backoff = self.__dict__['_groupingBackoff'] = GroupingBackoff()
            memo = self.__dict__.get('_groupMemo')
            if memo is None:
                memo = self.__dict__['_groupMemo'] = GroupMemo()
            if backoff.due():
                # One draw has one light mask, so records the zones or the scoped
                # lights give different lamps are batched apart, and a clipped
                # record is drawn by itself.
                groups, single_recs = build_instance_groups(
                    opaque_records,
                    min_instances=self.instanceMinimum(),
                    classify=self.classifier(),
                    apart=self.groupApart(opaque_records),
                    memo=memo,
                    prepared=prepared,
                )
                backoff.found(bool(groups))
                arranging: Optional[tuple[Any, ...]] = (memo, () if selection is None else selection.order_key())
            else:
                groups, single_recs = [], list(opaque_records)
                arranging = None
            groups, singles = self._arranged(arranging, selection, groups, single_recs)
            if temporal is not None:
                singles = self._leaveOut(temporal, singles)
            prepassed = self.renderDepthPrepass([rec for _i, rec in singles])
            if prepassed:
                shader.use(lit=True)
            if selection is not None:
                selection.begin()
            self.prepareGroupMotion(groups)
            try:
                for run in self.instanceRuns(groups, selection, shader, id_map):
                    self._drawInstanced(run, selection, shader, prog, id_map)
                if selection is not None:
                    prog = shader.program
            finally:
                self.prepareGroupMotion(())

        if not getattr(self, 'instancing_enabled', False):
            if temporal is not None:
                singles = self._leaveOut(temporal, singles)
            prepassed = self.renderDepthPrepass([rec for _i, rec in singles])
            if prepassed:
                shader.use(lit=True)
        self.stats.opaque += len(singles)
        self.stats.draws += len(singles)
        # Whatever moved since it was last drawn is classified against the
        # zones together, before the draws ask one at a time.
        self.refreshZones([record for _obj_index, record in singles])
        if selection is not None:
            selection.begin()
        # Draws of pooled meshes are held while the state they share lasts, and made together
        begin = getattr(shader, 'beginDrawQueue', None)
        if begin is not None:
            begin()
        # The shapes' matrices are worked out together, and each draw reads its row.
        install = getattr(shader, 'set_draw_records', None)
        if install is not None:
            matrices = [record[1] for _obj_index, record in singles]
            previous = self.previousMatrices([record for _obj_index, record in singles], matrices)
            if previous is None:
                install(matrices)
            else:
                install(matrices, previous)
        records = getattr(shader, '_draw_records', None) if install is not None else None
        batched = (records is not None and temporal is None and self.drawRunsOn(shader, id_map)
                   and frame_allows(self, shader, id_map))
        planned = (plan_run(self, shader, singles, selection, records, pooled=batched)
                   if records is not None and frame_allows(self, shader, id_map) else None)
        # Neighbouring meshes of a pool that are set up alike are drawn with one call, from this frame's records.
        run_ends = self.formDrawRuns(planned, singles, records) if batched and planned is not None else {}
        covered = 0
        # The first shape drawn by each program is set up as any shape is, which leaves the program holding what a
        # frame with nothing to say per shape needs of it; the shapes after it are drawn from their records.
        settled: set[Any] = set()
        replaying = False
        planner: Any = shader      # a program with records to draw from has the ShapeDrawMixin
        mirrored = bool(getattr(self, 'mirroredDraw', False))
        reflecting = self.mirrorsRead()
        zoned = bool(self._zones)
        ring = temporal.ring if temporal is not None else None
        idle = self.shapeStateIdle(picking=id_map is not None)
        try:
            for index, (_obj_index, record) in enumerate(singles):
                if index < covered:
                    continue
                _key, mvmatrix, tmatrix, bvolume, path, node = record
                self.matrix = mvmatrix
                self.renderPath = path
                # A draw whose answer is wanted is made inside a query. A shape left for a later frame for want
                # of its objects draws nothing, and its answer is not kept.
                queried = temporal.queried(record) if temporal is not None else None
                if queried is not None and ring is not None and not ring.begin(queried):
                    queried = None
                if queried is not None:
                    self.stats.tested += 1
                    waiting = self.uploads.deferred
                if planned is not None and (found := planned[index]) is not None:
                    try:
                        if selection is not None:
                            prog = selection.select(found.variant)
                        if prog not in settled:
                            settled.add(prog)
                            shader.set_matrices(mvmatrix, self.projection, program=prog)
                            self.applyLightGrid(shader, node, tmatrix, bvolume, prog)
                            self.applyZones(shader, path, tmatrix, bvolume, prog)
                            self.applyPlanarReflection(shader, record, prog)
                        else:
                            if zoned:
                                # Each shape is handed the zones that reach it, which the run before it may not have been.
                                self.applyZones(shader, path, tmatrix, bvolume, prog)
                            if reflecting:
                                # A mirror drawn since left its reflection set, which a shape that is not one reads none of.
                                self.applyPlanarReflection(shader, record, prog)
                        stop = run_ends.get(index)
                        if stop is None:
                            planner.draw_planned(found, index, mirrored, self)
                        else:
                            planner.draw_run(planned[index:stop], index + self.recordsBase, mirrored, self)
                            covered = stop
                            self.stats.draws -= stop - index - 1
                        replaying = True
                    except Exception as err:
                        planner.end_planned()
                        replaying = False
                        self.renderFailed('opaque', node, err)
                        self.recoverFromFailedDraw(shader)
                    finally:
                        if queried is not None and ring is not None:
                            ring.end(keep=self.uploads.deferred == waiting)
                    continue
                if replaying:
                    planner.end_planned()
                    replaying = False
                if selection is not None:
                    prog = selection.select(selection.variant_of(node))

                # A geometry that draws with a program of its own reads none of what is set
                # here for this one: it is drawn where `self.matrix` says.
                own = getattr(getattr(node, 'geometry', None), 'drawsOwnProgram', False)

                # Set matrices for this object (pass the program to avoid a per-draw
                # glGetIntegerv(GL_CURRENT_PROGRAM) round-trip).
                if not own:
                    shader.set_matrices(mvmatrix, self.projection, program=prog)

                # Set object ID for MRT selection buffer (stable per-path id; the
                # persistent map is maintained by _objectIdFor, not rebuilt here).
                # A non-pickable shape masks the id attachment instead, reading
                # through to whatever is behind it.
                masked = self._writeShapeId(shader, path, node, prog, id_map) if id_map is not None else False
                if not own and not idle:
                    self.applyLightGrid(shader, node, tmatrix, bvolume, prog)
                    self.applyZones(shader, path, tmatrix, bvolume, prog)
                    self.applyPlanarReflection(shader, record, prog)

                # What draws with a program of its own writes no G-buffer unless its geometry says it does
                # (``writesGBuffer``: the layer's program is then compiled to).
                writes = getattr(getattr(node, 'geometry', None), 'writesGBuffer', False)
                unwritten = own and not writes and self._gbuffer_active
                if unwritten:
                    gbuffer.set_writing(self.pipeline, False)
                try:
                    node.Render(mode=self)
                    if debugFrustum and bvolume:
                        bvolume.debugRender()
                except Exception as err:
                    self.renderFailed('opaque', node, err)
                    self.recoverFromFailedDraw(shader)
                finally:
                    if unwritten:
                        gbuffer.set_writing(self.pipeline, self._gbuffer_writing)
                    if queried is not None and ring is not None:
                        ring.end(keep=self.uploads.deferred == waiting)
                    if masked:
                        self._restoreShapeId(masked)
        finally:
            if replaying:
                planner.end_planned()
            end_queue = getattr(shader, 'endDrawQueue', None)
            if end_queue is not None:
                end_queue()
            if install is not None:
                shader.clear_draw_records()
            if selection is not None:
                selection.finish()

        shader.unuse()

    def drawRunsOn(self, shader: Any, id_map: Optional[dict]) -> bool:  # noqa: ARG002 passes that draw runs ask the shader and the pick
        """Whether the opaque loop draws neighbouring meshes of a pool with one call (:mod:`~OpenGLContext.passes.drawruns`); this pass does not"""
        return False

    def formDrawRuns(self, planned: list, singles: list, records: Any) -> dict[int, int]:  # noqa: ARG002 passes that draw runs use them
        """The place in ``singles`` where each run of draws begins, and where it ends"""
        return {}

    #: Where in the record buffer the records of the opaque pass's runs begin.
    recordsBase = 0

    def depthRunsOn(self, shader: Any, depth_program: Optional[int]) -> bool:  # noqa: ARG002 passes that draw runs ask the shader
        """Whether a shadow depth pass draws the casters in a pool with one call each; this pass does not"""
        return False

    def appendDrawRecords(self, packed: Any) -> Optional[int]:  # noqa: ARG002 passes that draw runs keep the records
        """Put draw records where the next call reads them: the place of the first, None where they cannot be kept; this pass keeps none"""
        return None

    def shaderRenderTransparent(self, toRender: list, id_map: Optional[dict] = None) -> None:
        """Render transparent geometry using shaders.

        - ``toRender`` - list of (sortKey, mvmatrix, tmatrix, bvolume, path,
          node) tuples
        - ``id_map`` - optional dict to populate with {object_id: path} for MRT
          selection; where given, object IDs are set for each rendered object
        """
        # Blended surfaces (glTF alphaMode=BLEND, or VRML97 transparency>0) draw
        # after all opaque geometry, back-to-front, with depth writes disabled so
        # overlapping translucent layers accumulate in the correct order. The
        # original toRender index is preserved as the picking object id.
        transparent = [(i, rec) for i, rec in enumerate(toRender) if rec[0][0]]
        if id_map is None:
            # asked for a frame with nothing blended as well, which is how a swarm that is gone ages out
            transparent = swarms_of(self, ADDITIVE_SWARM_MINIMUM).gather(
                transparent, self.clipPlanes.reaching if self.clipPlanes else None)
        if not transparent:
            return
        self.forgetOpaqueDepth()
        self.stats.transparent += len(transparent)
        self.stats.draws += len(transparent)
        # Eye looks down -z, so farthest-first is ascending eye-space origin z.
        transparent.sort(key=lambda ir: ir[1][1][3][2])

        self.transparent = True
        debugFrustum = self.context.contextDefinition.debugBBox

        shader = self.shader_program
        assert shader is not None  # shader passes only run with a program bound
        shader._pick_active = id_map is not None
        shader.use(lit=True)
        pipeline = self.pipeline
        pipeline.set_blend(BLEND_ALPHA)
        if id_map is not None:
            disable_object_id_blend()   # don't blend the picking id
        # Straight (non-premultiplied) alpha src-over: src*srcA + dst*(1-srcA).
        # The fragment shaders emit alpha as opacity, as the fixed-function
        # Material does (renderTransparent below uses the same factors).
        # tests/unit/test_transparent_blend.py holds both profiles to it.
        pipeline.set_depth(TRANSPARENT_DEPTH)
        prog = shader.program

        self.refreshZones([record for _obj_index, record in transparent])
        # Each blended shape is drawn by the lit program holding the parts it needs, in the order the sort gave: a switch of
        # program keeps the order and a shape's parts are the ones its material asks for.
        selection = VariantSelection.for_pass(self, shader, id_map is not None)
        if selection is not None:
            for _obj_index, record in transparent:
                selection.variant_of(record[5])
            selection.begin()

        def draw_all(records: list, ids: Optional[dict]) -> None:
            # The run's matrices are worked out together and each draw reads its row.
            install = getattr(shader, 'set_draw_records', None)
            if install is not None:
                install([record[1] for _obj_index, record in records])
            try:
                draw_each(records, ids)
            finally:
                if install is not None:
                    shader.clear_draw_records()

        def draw_each(records: list, ids: Optional[dict]) -> None:
            # Shapes whose geometry draws itself are drawn from their records where the frame allows it.
            nonlocal prog
            drawn = getattr(shader, '_draw_records', None)
            planned = (plan_run(self, shader, records, selection, drawn, own_only=True)
                       if drawn is not None and frame_allows(self, shader, ids) else None)
            replaying = False
            planner: Any = shader      # a program with records to draw from has the ShapeDrawMixin
            try:
                for index, (_obj_index, record) in enumerate(records):
                    _key, mvmatrix, tmatrix, bvolume, path, node = record
                    self.matrix = mvmatrix
                    self.renderPath = path
                    if planned is not None and (found := planned[index]) is not None:
                        try:
                            if selection is not None:
                                prog = selection.select(found.variant)
                            if self._zones:
                                self.applyZones(shader, path, tmatrix, bvolume, prog)
                            planner.draw_planned(found, index, bool(getattr(self, 'mirroredDraw', False)), self)
                            replaying = True
                        except Exception as err:
                            planner.end_planned()
                            replaying = False
                            self.renderFailed('transparent', node, err)
                            self.recoverFromFailedDraw(shader)
                        continue
                    if replaying:
                        planner.end_planned()
                        replaying = False
                    draw_one(record, ids)
            finally:
                if replaying:
                    planner.end_planned()

        def draw_one(record: Any, ids: Optional[dict]) -> None:
            nonlocal prog
            _key, mvmatrix, tmatrix, bvolume, path, node = record
            if selection is not None:
                prog = selection.select(selection.variant_of(node))

            # Set matrices for this object (pass program to avoid a
            # per-draw glGetIntegerv round-trip).
            shader.set_matrices(mvmatrix, self.projection, program=prog)

            # Set object ID for MRT selection buffer (stable per-path id),
            # or mask it for a non-pickable shape.
            masked = self._writeShapeId(shader, path, node, prog, ids)
            self.applyLightGrid(shader, node, tmatrix, bvolume, prog)
            self.applyZones(shader, path, tmatrix, bvolume, prog)
            self.applyPlanarReflection(shader, record, prog)

            try:
                node.RenderTransparent(mode=self)
                if debugFrustum and bvolume:
                    bvolume.debugRender()
            except Exception as err:
                self.renderFailed('transparent', node, err)
                self.recoverFromFailedDraw(shader)
            finally:
                self._restoreShapeId(masked)
        try:
            for weighted, records in self._weightingRuns(transparent):
                targets = self._beginOrderIndependent(shader) if weighted else None
                if targets is None:
                    # The colours alone: the ids are drawn below, nearest first
                    if id_map is not None:
                        pipeline.set_color_mask(ColorMask.NONE, OBJECT_ID_ATTACHMENT)
                    try:
                        draw_all(records, None)
                    finally:
                        if id_map is not None:
                            pipeline.set_color_mask(ColorMask.ALL, OBJECT_ID_ATTACHMENT)
                else:
                    try:
                        draw_all(records, None)
                    finally:
                        self._endOrderIndependent(shader, targets)
            if id_map is not None:
                # The picking ids and depth of the nearest transparent surface,
                # which a pick reads its shape and its point from: drawn again
                # with the colour attachment masked and depth written.
                disable_object_id_blend()
                pipeline.set_color_mask(ColorMask.NONE, 0)
                pipeline.set_depth_write(True)
                try:
                    draw_all(transparent, id_map)
                finally:
                    pipeline.set_color_mask(ColorMask.ALL, 0)
                    pipeline.set_depth_write(False)
        finally:
            self.transparent = False
            if selection is not None:
                selection.finish()
            shader.unuse()
            pipeline.set_blend(None)
            pipeline.set_depth(OPAQUE_DEPTH)

    INTERESTING_TYPES = [
        nodetypes.Rendering,
        nodetypes.Bindable,
        nodetypes.Light,
        nodetypes.Traversable,
        nodetypes.Background,
        nodetypes.TimeDependent,
        nodetypes.Fog,
        nodetypes.Viewpoint,
        nodetypes.NavigationInfo,
        nodetypes.Auditory,
        # Not a nodetype but a node class: an LOD or GeoLOD has to be found
        # again each frame so it can be told where the viewer is, and the same
        # path bookkeeping that finds the lights will find it.
        lod.Levelled,
        # And each Billboard, turned toward the camera once a frame.
        billboard.Billboard,
        # Likewise: the baked irradiance grid is looked up once a frame and
        # then sampled per object, so it is found the same way a light is.
        lightgrid.LightGrid,
        # The light-probe grid is found the same way and handed to the lit program once a frame.
        lightprobegrid.LightProbeGrid,
        # And the zones, which are placed once a frame and then decide the
        # environment and lights of each object drawn, and a scene's own
        # image-based light, which fills the scene's layer of the probe.
        zonenodes.Zone,
        ImageBasedLight,
        # The environmental sensors, told each frame what they sense.
        x3dnodes.X3DEnvironmentalSensorNode,
        # And the pick sensors, told each frame what they pick.
        x3dnodes.X3DPickSensorNode,
        # The fogs scoped to their groups, chosen per draw.
        x3dnodes.LocalFog,
        # The clip planes scoped to their groups, chosen per draw.
        x3dnodes.ClipPlane,
        # X3D's image-based light, the scene's when it has no ImageBasedLight.
        x3dnodes.EnvironmentLight,
        # The layer stack a scene is drawn as, and the groups placed on the
        # screen once a frame (passes.layerpass).
        x3dnodes.LayerSet,
        layering.Placed,
        x3dnodes.X3DViewportNode,
    ]

    #: The grid this frame's objects are lit from, or None where the scene
    #: carries none.  Settled once per frame by :meth:`setupLightGrid`, since
    #: every object without a lightmap asks for it.
    _lightGrid: Any = None

    def currentLightGrid(self) -> Optional[Any]:
        """The baked irradiance grid the scene carries, or None."""
        return lightgrid.bound_grid(self.paths.get(lightgrid.LightGrid, ()))

    def setupLightGrid(self) -> None:
        """Settle which grid this frame lights its objects from.

        With no grid the shader is told so once, here, rather than once per
        object: a scene that has none is the normal case and should cost
        nothing per draw.
        """
        self._lightGrid = self.currentLightGrid()
        apply = getattr(self.shader_program, 'set_light_grid', None)
        if apply is not None and self._lightGrid is None:
            apply()

    def shapeStateIdle(self, picking: bool = False) -> bool:
        """Whether the draws that follow set no state of their own for each shape.

        The light grid, the zones, the scoped lights, the clip planes, the local fog,
        the planar reflections and the mirror probes each hand a draw what reaches that shape. With none
        of them in the frame, and the program holding the state a draw with none of
        them leaves, a draw has nothing to hand over and the loop does not ask.
        ``picking`` is a pass writing object ids, which every draw sets.
        """
        return not (
            picking or self._lightGrid is not None or self._zones or self.lightScopes
            or self.clipPlanes or self._clipApplied
            or self.localFogs or self._localFogApplied is not None
            or self.mirrorsRead() or self._reflection_applied is not None or self._probe_applied is not None
            or self._lightsOffApplied != 0)

    def applyLightGrid(self, shader: Any, node: Any, tmatrix: Any,
                       bvolume: Any, program: Any = None) -> None:
        """Light the object about to be drawn from where it stands.

        A no-op unless the scene carries a grid, so the per-object lookup is
        paid for only where there is baked light to look up -- and skipped
        again for a surface that brought its own lightmap, which is most of a
        baked world by count.  The shader would ignore the sample for those
        anyway; taking it would still cost a lookup per surface per frame, and the grid
        light of the surface before is cleared from the program.
        """
        grid = self._lightGrid
        if grid is None:
            return
        apply = getattr(shader, 'set_light_grid', None)
        if apply is None:
            return
        live = self.__dict__.setdefault('_gridLive', set())
        if self._carriesLightmap(node):
            if program in live:
                # The sample of the draw before is still set, and a lightmap with no picture yet is not bound for the shader to prefer.
                apply(program=program)
                live.discard(program)
            return
        apply(*grid.sample(self.objectCentre(tmatrix, bvolume)), program=program)
        live.add(program)

    @staticmethod
    def _carriesLightmap(shape: Any) -> bool:
        """Whether this shape's material brings baked light of its own."""
        appearance = getattr(shape, 'appearance', None)
        material = getattr(appearance, 'material', None)
        textures = getattr(material, 'textures', None)
        return textures is not None and textures.get('lightmap') is not None

    def objectCentre(self, tmatrix: Any, bvolume: Any) -> Any:
        """Where in the world the object being drawn is, for a light lookup.

        The middle of what is drawn rather than the origin it hangs from: a
        figure's origin is between its feet, which in a grid of samples metres
        apart is as likely to be in the floor as in the room.
        """
        centre = getattr(bvolume, 'center', None)
        local = (0.0, 0.0, 0.0) if centre is None else tuple(
            float(value) for value in centre)
        return dot(array(local + (1.0,), 'd'), tmatrix)[:3]

    def currentBackground( self ) -> Any:
        """The bound Background's path, or None.

        The background on top of the scene's stack that a drawn path reaches;
        with none, the first drawn whose ``bound`` is set, else the first drawn
        (:func:`OpenGLContext.scenegraph.bindable.current_path`).
        """
        return bindable.current_path( list( self.layerPaths( nodetypes.Background ) ) )

    def currentFog( self ) -> Any:
        """The bound Fog node's path, or None.

        Bound as the background is: the stack's topmost fog a drawn path
        reaches, or with none the first drawn.
        """
        from OpenGLContext.scenegraph.fog import bound_fog
        return bound_fog( self.layerPaths( nodetypes.Fog ) )

    def currentNavigation( self ) -> Any:
        """The bound NavigationInfo node, or None.

        Bound as the background is: the stack's topmost NavigationInfo a
        drawn path reaches, or with none the first drawn.
        """
        path = binding.current_path( list( self.layerPaths( nodetypes.NavigationInfo ) ) )
        return None if path is None else path[-1]

    def frameDisplay( self ) -> 'tonemapping.Display':
        """The tone curve, colour space and exposure this pass writes its scene with

        :func:`OpenGLContext.passes.tonemapping.display` for the definition
        and the scene being drawn, where the pass tone-maps
        (:attr:`toneMapped`); otherwise ``tonemapping.ENGINE``, which the
        layers drawing their own programs (terrain, vegetation, an HDR sky)
        read and the pass's own programs do not.
        """
        from OpenGLContext.passes import tonemapping  # noqa: PLC0415 contextdefinition imports it first
        # A capture of light (ZonesMixin.capturingLight) holds linear radiance, as a bloomed frame does.
        hdr = bool( getattr( self, '_bloom_active', False ) or getattr( self, 'capturingLight', False ) )
        if not self.toneMapped:
            return self._displayedAs( tonemapping.ENGINE, hdr )
        state = self.frameState
        if state is not None and state.display is not None:
            held: 'tonemapping.Display' = state.display
            return self._displayedAs( held, hdr )
        shown = tonemapping.display( self, getattr( self, 'scene', None ) )
        if state is not None:
            state.display = shown
        return self._displayedAs( shown, hdr )

    @staticmethod
    def _displayedAs( shown: 'tonemapping.Display', hdr: bool ) -> 'tonemapping.Display':
        """``shown``, or a copy of it that says whether the frame is written as linear HDR"""
        return shown if shown.hdr == hdr else replace( shown, hdr=hdr )

    def frameFog( self ) -> Any:
        """The ``(mode, density, colour)`` the bound Fog fogs the frame's layers by, or None where
        the scene binds none.

        Worked out once for each layer drawn in a frame, since every layer that draws with its
        own program asks and each is told the same.
        """
        state = self.frameState
        layer = self.drawingLayer() if hasattr( self, 'drawingLayer' ) else None
        if state is not None and layer in state.fogs:
            return state.fogs[layer]
        path = self.currentFog()
        found = None if path is None else path[-1].fogParameters( path.transformMatrix() )
        if state is not None:
            state.fogs[layer] = found
        return found

    def _weightingRuns( self, transparent: list ) -> list[tuple[bool, list]]:
        """``transparent``, farthest first, as runs of ``(weighted, records)``

        A run is weighted where order-independent transparency is on and its
        records are drawn by the pass's own programs
        (:meth:`~OpenGLContext.scenegraph.shape.Shape.drawsWeighted`); the
        records between two such runs are blended in order, so a particle
        system behind a window is still drawn behind it.
        """
        from OpenGLContext.passes import oit  # noqa: PLC0415 GL module, imported where used
        if not oit.enabled( self ):
            return [(False, transparent)]
        runs: list[tuple[bool, list]] = []
        for entry in transparent:
            asks = getattr( entry[1][5], 'drawsWeighted', None )
            weighted = bool( asks and asks() )
            if runs and runs[-1][0] == weighted:
                runs[-1][1].append( entry )
            else:
                runs.append( (weighted, [entry]) )
        return runs

    def _beginOrderIndependent( self, shader: Any ) -> Optional[Any]:
        """The view's OIT targets, bound for its transparent surfaces, or None

        None where :func:`OpenGLContext.passes.oit.enabled` is false, where the
        pass's programs cannot draw into them, or where the view's depth
        could not be copied; the surfaces are then blended in order.
        """
        from OpenGLContext.passes import oit  # noqa: PLC0415 GL module, imported where used
        if not ( oit.enabled( self ) and hasattr( shader, 'set_oit' ) ):
            return None
        depth = self.opaqueDepth()
        if not depth:
            return None
        if getattr( self, '_oit_targets', None ) is None:
            self._oit_targets = oit.OITTargets()
        targets = self._oit_targets
        if not targets.begin( self.viewport, depth ):
            return None
        shader.set_oit(True)
        shader.use(lit=True)
        return targets

    def _endOrderIndependent( self, shader: Any, targets: Any ) -> None:
        """Compose ``targets`` over the view and blend in order from then on"""
        shader.set_oit(False)
        targets.compose()
        shader.use(lit=True)
        self.pipeline.set_blend(BLEND_ALPHA)

    def frameShading( self ) -> str:
        """The shading this pass draws its scene with

        :func:`OpenGLContext.passes.shading.frame_shading` for the
        definition and the scene being drawn.
        """
        from OpenGLContext.passes import shading  # noqa: PLC0415 contextdefinition imports it first
        return shading.frame_shading( self, getattr( self, 'scene', None ) )

    def polygonMode( self, frame: 'ViewFrame' ) -> Optional[PolygonMode]:
        """``GL_POINT`` or ``GL_LINE`` where ``frame``'s geometry is drawn as points or lines

        A view styled wireframe (:class:`OpenGLContext.multiview.views.ViewStyle`)
        is drawn as lines; otherwise the frame's shading decides
        (:meth:`frameShading`). None draws filled polygons.
        """
        from OpenGLContext.passes import shading  # noqa: PLC0415 contextdefinition imports it first
        if frame.view.style.wireframe:
            return PolygonMode.LINE
        return shading.polygon_mode( self.frameShading() )

    def x3dLighting( self ) -> bool:
        """Whether the scene is lit by X3D's rules rather than the engine's

        ``ContextDefinition.lighting`` (:mod:`OpenGLContext.lighting`): with
        ``auto``, a scene read from a VRML97 or X3D document is. Also tells
        the material views which rules this pass is drawing with.
        """
        scene = getattr( self, 'scene', None )

        def work() -> bool:
            chosen = renderoptions.choice( self, 'lighting', renderoptions.default_lighting() )
            lighting.use( chosen )
            return lighting.scene_x3d_lit( scene, chosen )
        return cast('bool', self.frameAnswer( ('x3dLighting', scene), work ))

    def hasHeadlight( self, lights: int ) -> bool:
        """Whether a frame with ``lights`` of the scene's own lights adds the headlight

        A scene read from a document has X3D's default NavigationInfo where it
        binds none (:func:`OpenGLContext.move.navigationinfo.headlight`).
        """
        return cast('bool', self.frameAnswer( ('headlight', lights), lambda: navigationinfo.headlight(
            self.currentNavigation(), lights, self.x3dLighting(),
            renderoptions.choice( self.context, 'headlight', 'auto' ) ) ))

    def frameAnswer( self, key: Any, work: Callable[[], Any] ) -> Any:
        """What ``work()`` answers, asked once for ``key`` in the frame being drawn

        The answer is the frame's: the options, the scene and the navigation it is made from do not change
        while a frame is drawn. Outside a frame (a stage driven on its own, a test) every asking works it out.
        """
        state = self.frameState
        if state is None:
            return work()
        answers = state.answers
        if key in answers:
            return answers[key]
        found = answers[key] = work()
        return found

    # Persistent object-id <-> path map for MRT picking. Stable per-path ids
    # (stashed on the NodePath) mean the {id: path} map is only mutated when the
    # scene structure changes, not rebuilt every warm frame -- the O(N) build
    # dominated pick cost on 10^5-part scenes. See purge() for invalidation.
    #: Whether materials are pooled in the frame being drawn, asked once as it begins; None between frames.
    poolingNow: Optional[bool] = None
    _sel_id_map: Optional[PickIds] = None
    _sel_next = 1

    # Instanced-geometry hooks. The base pass never instances; PBRPass overrides
    # instancing_enabled + the two methods below.
    @property
    def instancing_enabled( self ) -> bool:
        """Whether shapes sharing one geometry are drawn as one instanced draw."""
        return False

    def instanceMinimum( self ) -> int:
        """Smallest group worth collapsing into one instanced draw.

        Instancing has a fixed per-batch setup cost, so a pair of shapes is
        cheaper drawn as a pair. The shader passes override this to read
        OPENGLCONTEXT_INSTANCE_MIN.
        """
        return 8

    def _instanceable( self, shape: Any ) -> bool:
        """Whether this shape's geometry can be drawn instanced (base: never)."""
        return False

    def _instanceKey( self, shape: Any ) -> Any:
        """Batch key for a shape. Base: geometry + material + texture identity, so a
        group is a set of visually identical shapes. PBRPass widens this to
        geometry + texture set (materials vary per instance via a material array)."""
        from OpenGLContext.passes.instancing import geometry_instance_key
        return geometry_instance_key( shape )

    def instanceRuns(self, groups: list, selection: Any, shader: Any, id_map: Optional[dict]) -> list[list]:  # noqa: ARG002 passes that draw runs of groups use the arguments
        """``groups`` in order, cut into the runs drawn with one call each; here each group is a run of itself"""
        return [[group] for group in groups]

    def _drawInstanced(self, run: list, selection: Any, shader: Any, prog: Any, id_map: Optional[dict]) -> None:
        """Draw the groups of ``run`` with one call where the pass can, each by itself otherwise; a draw that fails is reported and the frame goes on"""
        if selection is not None:
            prog = selection.select(selection.variant_of_group(run[0]))
        if len(run) > 1:
            try:
                drawn = self._drawInstanceRun(run, shader, prog)
            except Exception as err:
                self.renderFailed('instanced run', run[0], err)
                self.recoverFromFailedDraw(shader)
                self._group_runs_failed = True
                drawn = False
            if drawn:
                self.stats.instanceGroups += len(run)
                self.stats.instances += sum(len(group) for group in run)
                self.stats.draws += 1
                return
        for group in run:
            try:
                self._drawInstanceGroup(group, shader, prog, id_map)
            except Exception as err:
                self.renderFailed('instanced', group, err)
                self.recoverFromFailedDraw(shader)
            else:
                self.stats.instanceGroups += 1
                self.stats.instances += len(group)
                self.stats.draws += 1

    def _drawInstanceRun(self, groups: list, shader: Any, prog: Any) -> bool:
        raise NotImplementedError(
            "instanceRuns made a run of several groups but _drawInstanceRun is not implemented"
        )

    def _drawInstanceGroup( self, group: Any, shader: Any, prog: Any,
                            id_map: Optional[dict[int, Any]] ) -> None:
        """Draw one InstanceGroup in a single instanced call (subclass override)."""
        raise NotImplementedError(
            "instancing_enabled is True but _drawInstanceGroup is not implemented"
        )

    def _shapePickable( self, node: Any ) -> bool:
        """Whether this rendered node accepts picks (the default).

        The ``pickable`` flag is opt-out: only a Shape explicitly marked
        ``pickable=False`` is skipped; any node without the field (non-Shape
        renderables) stays pickable.
        """
        return bool( getattr( node, 'pickable', True ) )

    def _writeShapeId( self, shader: Any, path: Any, node: Any, prog: Any,
                       id_map: Optional[dict[int, Any]] ) -> bool:
        """Set this shape's object id, or mask the id attachment if non-pickable.

        Returns True when the id attachment (MRT draw buffer OBJECT_ID_ATTACHMENT)
        was masked off; the caller must restore it with ``_restoreShapeId`` once
        the shape has drawn. A masked shape is never allocated an id, so it can
        neither be resolved from the id map nor overwrite the id of geometry
        behind it -- the pick reads straight through.
        """
        if id_map is None:
            return False
        if self._shapePickable( node ):
            shader.set_object_id( self._objectIdFor( path ), program=prog )
            return False
        self.pipeline.set_color_mask(ColorMask.NONE, OBJECT_ID_ATTACHMENT)
        return True

    def _restoreShapeId( self, masked: bool ) -> None:
        """Re-enable writes to the id attachment after a masked (non-pickable) draw."""
        if masked:
            self.pipeline.set_color_mask(ColorMask.ALL, OBJECT_ID_ATTACHMENT)

    def _objectIdFor( self, path: Any ) -> int:
        """Return this path's stable object-id, allocating on first sight.

        The id is independent of draw/sort order (transparent shapes reorder with
        the camera), so the persistent map stays valid across frames.
        """
        oid = getattr( path, '_sel_id', 0 )
        if not oid:
            oid = self._sel_next
            self._sel_next += 1
            path._sel_id = oid
            self._selectionIdMap()[oid] = path
        return oid

    def _selectionIdMap( self ) -> PickIds:
        """The persistent {object_id: path} map (created lazily)."""
        if self._sel_id_map is None:
            self._sel_id_map = PickIds()
        return self._sel_id_map

    def renderAudio( self, context: Any ) -> int:
        """Keep the scene's sounds in step with the camera, for this frame.

        Delegates to :func:`OpenGLContext.audio.scene.update`; everything the
        engine needs -- the listener pose, the emitters' world positions, which
        voices start and stop -- is worked out there.  Returns how many nodes
        were driven, which is what the developer overlay reports.

        **A scene with nothing audible in it costs nothing**: no device is
        opened and no audio thread starts until a frame is drawn containing an
        ``Auditory`` node.  And a failure here is a warning, never a lost
        frame: a sound card that disappears mid-session must not take the
        window with it.
        """
        paths = self.paths.get( nodetypes.Auditory, () )
        if not paths:
            return 0
        try:
            from OpenGLContext.audio import scene as audioscene
            surfaces = audioscene.acoustic_paths( self.paths.get( nodetypes.Rendering, () ) )
            return audioscene.update( context, paths, zones=self.zones,
                                      table=self.zoneTable, surfaces=surfaces )
        except Exception as err:
            log.warning(
                "Failure updating scene audio: %s", getTraceback( err ),
            )
            return 0

    def renderPhysics( self, context: Any ) -> None:
        """Tell the context's physics, where it has any, when the scene's shapes changed.

        The physics service makes static bodies of the shapes no body claims.
        A scene whose paths are as they were costs a comparison, and a context
        that never asked for physics costs a lookup.
        """
        service = getattr( getattr( context, 'services', None ), 'physics', None )
        if service is None:
            return
        try:
            service.scenery_changed( self.scene, self._pathGeneration )
            service.zones_changed( self.zones )
        except Exception as err:
            log.warning( "Failure making the scene's colliders: %s", getTraceback( err ) )

    def selectLevels( self, matrix: Any ) -> None:
        """Let every LOD node choose its level for one viewer at ``matrix``.

        For a caller choosing levels from one camera of its own; a frame
        chooses them for all of its views at once, through
        :meth:`chooseLevels` from :meth:`prepareViews`.

        Before the render set is gathered, not during it: a level that changes
        replaces a subtree, and the flattened scenegraph the pass renders from
        has to be told about the new one before it walks it.

        Each node is given the matrix that places it and the lens it is seen
        through, since a node switching on screen coverage is answering a
        question about the projection as much as about the distance -- the same
        object through a narrower field of view covers more of the window.

        Only from the camera. A shadow pass draws the same scene from a light,
        and choosing detail by how far a *lamp* is from a figure would swap
        levels as the sun moved.

        The placing is done to the whole set at once -- one product of the
        stacked world matrices against the camera, then one distance and one
        scale per node out of two array expressions -- because at four-by-four
        a numpy call costs more than the arithmetic in it, and a scene has as
        many of these as it has models. What is left per node is the part that
        is that node's own: which of its thresholds the answer falls in, and
        whether that is a change the flattened scenegraph has to be told about.
        """
        if self.paths.get( lod.Levelled ):
            self.chooseLevels( [
                lod.Viewer( matrix, lod.viewer_tangent( self.fieldOfView() ) ) ] )

    def chooseLevels( self, viewers: Sequence['lod.Viewer'], hidden: frozenset[Any] = frozenset() ) -> None:
        """Let every LOD node draw the finest level any of ``viewers`` asks for.

        :meth:`selectLevels` is the one-camera case. A frame drawn through
        several views draws one level per node, because choosing a level
        replaces a subtree of the scene; the finest of the views' answers is
        drawn, so the closest view gets the detail it needs.

        Each viewer costs one product of the stacked world matrices and two
        array expressions, as a single camera does. A node under one of
        ``hidden``, the nodes a zone hides from every view, keeps the level it has.
        """
        paths = self.zoneShownLevels( self.paths.get( lod.Levelled, () ), hidden, self._pathGeneration )
        if not paths:
            return
        scale = self.levelScale()
        self.levels.choose( paths, [ lod.at_scale( viewer, scale ) for viewer in viewers ], (self._pathGeneration, hidden) )

    def faceBillboards( self, modelview: Any ) -> None:
        """Turn every Billboard toward the camera whose modelview is ``modelview``

        Before the render set is gathered, as :meth:`chooseLevels` is: a
        Billboard that turns moves the paths through it. Paths come outermost
        first, so a Billboard inside another is turned in its parent's new
        coordinates.
        """
        paths = self.paths.get( billboard.Billboard, () )
        if paths:
            if self._facing is None:
                self._facing = billboard.Facing()
            self._facing.face( paths, modelview )

    #: What turns the Billboards, holding what each was last turned for.
    _facing: Optional[billboard.Facing] = None

    #: What chooses the level of each LOD node of a frame, made when the first is chosen.
    _levels: Optional[levelchoice.LevelChoice] = None

    @property
    def levels( self ) -> levelchoice.LevelChoice:
        """The pass's level choice, which holds what the last frame's was made from."""
        if self._levels is None:
            self._levels = levelchoice.LevelChoice()
        return self._levels

    def fieldOfView( self ) -> Optional[float]:
        """The viewer's vertical field of view in degrees, where it has one.

        None from anything that cannot be asked -- a pass rendering to a
        surface with no view platform behind it -- which a level of detail
        takes as the ordinary lens rather than failing the frame over it.
        """
        platform = getattr( self.context, 'getViewPlatform', None )
        if platform is None:
            return None
        return float( platform().frustum[0] )

    def _orderedByColumns( self, toRender: Any, skip: Optional[set],
                           selection: Any = None ) -> Optional[list[tuple[Optional[int], Any]]]:
        """:func:`opaqueDrawOrder` of the opaque records of ``toRender``, from the columns of the walk, or None where they cannot say

        A record set holds each record's row in the walk and its depth, and the walk's looks
        (:class:`~OpenGLContext.passes.walklooks.WalkLooks`) hold each shape's appearance group, the parts of the
        lit program it needs and whether its appearance sets its own blend or depth state, asked of the shapes
        a frame draws and not of those the scene has.
        The order is the one :func:`opaqueDrawOrder` makes: the shapes with no state of their own first,
        with a ``selection`` the shapes of one lit program together in the order their first shape comes, a
        group where its first shape comes, nearest first within a group, and shapes at one depth as they arrived.
        """
        walked = getattr( toRender, 'walked', None )
        if walked is None or not shapestate.all_columnar( toRender ):
            return None
        # A selection that does not say what its variants were made under is asked again.
        keyed = selection is None or hasattr( selection, 'order_key' )
        stamp = (None if not skip else frozenset( skip ), None if selection is None else selection.order_key()) if keyed else None
        held = None
        if keyed and self._orderMemo is not None:
            held = next( (each for each in self._orderMemo if each[0] is walked and each[1] is toRender.rows
                          and each[2] is toRender.blended and each[3] == stamp), None )
        if held is not None:
            positions, ranks = held[4], held[5]
        else:
            mask = ~toRender.blended
            if skip:
                mask[list( skip )] = False
            positions = flatnonzero( mask )
            rows = toRender.rows[positions]
            group, moded, needs_id, needs_list = walked.derive(
                LOOKS_ANSWER, lambda: WalkLooks( len( walked.nodes ) ) ).of( rows, walked.nodes )
            ranks = [self._firstSeenRank( group )]
            if selection is not None:
                table = numpy.zeros( len( needs_list ), dtype=int )
                variants: dict[Any, int] = {}
                for each in numpy.unique( needs_id ).tolist():
                    needs = needs_list[each]
                    table[each] = variants.setdefault(
                        None if needs is None else selection.variant_for_needs( needs ), len( variants ) )
                ranks.append( self._firstSeenRank( table[needs_id] ) )
            ranks.append( moded )
            if keyed:
                orders = self._orderMemo = [each for each in self._orderMemo or () if each[0] is walked][-(RECORD_MEMOS - 1):]
                orders.append( (walked, toRender.rows, toRender.blended, stamp, positions, ranks) )
        keys = [-toRender.depths[positions], *ranks]
        wanted = positions[numpy.lexsort( keys )]
        listed = wanted.tolist()
        ordered = _Ordered( zip( listed, map( toRender.__getitem__, listed ) ) )
        ordered.positions = wanted
        return ordered

    @staticmethod
    def _firstSeenRank( labels: Any ) -> Any:
        """The rank of each of ``labels`` among the distinct ones, in the order each first appears"""
        _unique, first, inverse = numpy.unique( labels, return_index=True, return_inverse=True )
        rank = numpy.empty( len( first ), dtype=int )
        rank[numpy.argsort( first, kind='stable' )] = numpy.arange( len( first ) )
        found: Any = rank[inverse.reshape( -1 )]
        return found

    def renderSet( self, matrix: Any,
                   gathered: Optional[GatheredPaths] = None,
                   among: Optional[numpy.ndarray] = None ) -> list[Any]:
        """The scene's shapes, culled to the frustum and ordered for drawing.

        Every path is asked for its world matrix, because a matrix is what the
        scenegraph may have changed since the last frame and the path is what
        knows.  Everything after that is done to the whole scene at once: the
        camera transform is one matrix product over a stacked array rather than
        one per shape, and the frustum test is one product against the clipping
        planes rather than eight points and six planes per shape.

        Culling *before* the sort key rather than after is what makes the rest
        of the frame proportional to what is on screen: a key is only worked out
        for a shape that survives, and in a level most shapes do not.  The keys
        of shapes nobody can see were never read.

        A record is ``(sortKey, mvmatrix, tmatrix, bvolume, path, node)``, and
        ``node`` is the one at the end of ``path``. It is carried rather than
        looked up because almost everything that reads a record wants it -- to
        key an instanced batch on, to ask whether it casts a shadow, to sort its
        material, to draw it -- and `path[-1]` is a Python call, made several
        times per record by those readers where the record did not carry it.

        ``gathered`` is the walk of the scene to cull; left out, it is the
        frame's (:meth:`frameGather`). ``among`` is a boolean per path of the
        walk, and leaves out before the cull every path it marks False.
        """
        if gathered is None:
            gathered = self.frameGather()
        paths, volumes, matrices, own = (gathered.paths, gathered.volumes,
                                         gathered.matrices, gathered.own)
        if not paths:
            return []
        projection, viewport = getattr( self, 'projection', None ), getattr( self, 'viewport', None )
        inputs = (asarray( matrix, 'd' ).tobytes(), asarray( self.frustum.planes, 'd' ).tobytes(),
                  None if among is None else asarray( among ).tobytes(),
                  None if projection is None else asarray( projection, 'd' ).tobytes(),
                  None if viewport is None else tuple( viewport ),
                  self._zoneHidden)
        memos = self._recordMemo
        held = None if memos is None else memos.get( inputs )
        if memos is not None and held is not None and held[0] is gathered:
            self.visiblePlacements = held[2]
            memos[inputs] = memos.pop( inputs )
            return held[1]
        drawing = gathered.drawing if among is None else gathered.drawing & among
        shown = self.zoneShown( gathered )
        if shown is not None:
            drawing = drawing & shown
        extents = gathered.derive( 'extents', functools.partial( self._extentsOf, gathered.points ) )
        keep = self._frustumSurvivors( matrices, gathered.points, gathered.bounded, drawing, extents,
                                       gathered.derive( 'placed', lambda: frustum.place_boxes( extents[0], extents[1], matrices ) ) )
        if not len(keep):
            return []
        kept = matrices[keep]
        # One product for the whole surviving set. `matrix` is the camera's, so
        # this is the only place the frame's viewpoint enters the gather. Both
        # are double precision and only the product, relative to the camera,
        # is single, so a scene far from the origin keeps its millimetres.
        modelviews = ( kept @ asarray( matrix, 'd' ) ).astype( 'f' )
        toRender = RenderSet()
        layouts = self._layoutMemo
        layout = None if layouts is None else layouts.get( inputs[2:] )
        if (layouts is not None and layout is not None and layout.gathered is gathered
                and layout.inputs == inputs[2:] and numpy.array_equal( layout.keep, keep )):
            # The frustum keeps the paths it kept, and every key is one a state holds: what the
            # records are made of other than their modelviews is what the frame before made.
            self.visiblePlacements = layout.seen
            # The layouts that go first are those of views no frame has drawn lately.
            layouts[inputs[2:]] = layouts.pop( inputs[2:] )
            stack = modelviews[layout.placed]
            toRender.extend( zip( layout.keys, list( stack ), *layout.columns ) )
            toRender.unbounded = layout.unbounded
            if layout.order is not None:
                toRender[:] = [toRender[at] for at in layout.order]
                stack = stack[layout.order]
            toRender.walked = gathered
            toRender.stack = stack
            toRender.rows = layout.rows
            toRender.blended = layout.blended
            toRender.depths = stack[:, 3, 2]
            self._keepRecords( inputs, gathered, toRender, layout.seen )
            return toRender
        unbounded = gathered.unbounded[keep]
        seen = self.visiblePlacements = {}
        fixed = gathered.fixed
        nodes = gathered.nodes
        plain = shapestate.PLAIN_SORT_KEY
        byView = shapestate.BY_VIEW
        dynamic = False
        # A key made from a shape's fields and the view is the window depth of its origin, from its world
        # matrix and the projection: neither moves with the camera, so the walk keeps the keys it has made.
        viewKeys = gathered.derive( ( 'viewKeys', inputs[3], inputs[4] ), dict )
        # The surviving paths, by position in `keep`.
        indices: list[int] = keep.tolist()
        placed: list[int] = list( range( len( indices ) ) )
        keys = [fixed[index] for index in indices]
        dropped: set[int] = set()
        for at in [at for at, key in enumerate( keys ) if key is None or key is byView]:
            index = indices[at]
            path = paths[index]
            node = nodes[index]
            tmatrix = own[index]
            key = keys[at]
            if key is None:
                dynamic = True
            # A declared set is one object to the test above, so its whole box
            # survived if any of it did. Ask it which of its copies this frustum
            # actually keeps, and drop the record if the answer is none.
            within = getattr( node, 'visibleRows', None )
            if within is not None:
                rows = within( self.frustum, tmatrix, mode=self )
                if rows is not None:
                    if not len(rows):
                        dropped.add( at )
                        continue
                    every = node.instancePlacements()
                    # The entry holds the path, the placements kept and which rows of the set they are.
                    seen[id(path)] = (path, every if len(rows) == len(every) else every[rows], rows)  # noqa: OGC131 the entry holds the path
            if key is byView and within is None:
                key = viewKeys.get( index )
                if key is None:
                    key = viewKeys[index] = node.sortKey( self, tmatrix )
            else:
                key = node.sortKey( self, tmatrix )
            keys[at] = key
        if dropped:
            left = [at for at in range( len( indices ) ) if at not in dropped]
            placed = [placed[at] for at in left]
            indices = [indices[at] for at in left]
            keys = [keys[at] for at in left]
        columns = [[column[index] for index in indices] for column in (own, volumes, paths, nodes)]
        stack = modelviews[placed]
        toRender.extend( zip( keys, list( stack ), *columns ) )
        rows = keep[placed]
        blended = numpy.array( [bool( key[0] ) for key in keys], dtype=bool )
        depths = stack[:, 3, 2]
        if bool( unbounded.any() ) and unbounded[placed].any():
            toRender.unbounded = True
        order = None
        if not all( key is plain for key in keys ):
            # The columns follow the records through the sort.
            order = sorted( range( len( keys ) ), key = keys.__getitem__ )
            toRender[:] = [toRender[at] for at in order]
            rows, blended, depths, stack = rows[order], blended[order], depths[order], stack[order]
        toRender.walked = gathered
        toRender.stack = stack
        toRender.rows = rows
        toRender.blended = blended
        toRender.depths = depths
        if not dynamic:
            # Every key is one a state holds and nothing is asked of a node, so these records are
            # what the same walk, view, frustum and hidden set make again.
            self._keepRecords( inputs, gathered, toRender, seen )
            if not seen and not dropped:
                self._keepLayout( _Layout( gathered, inputs[2:], keep, placed, keys, columns, order, rows, blended,
                                           toRender.unbounded, seen ) )
            elif self._layoutMemo is not None:
                # What this view's frustum keeps has a placement set a frame with the same paths would not have.
                self._layoutMemo.pop( inputs[2:], None )
        return toRender

    def _keepRecords( self, inputs: tuple[Any, ...], gathered: GatheredPaths, records: 'RenderSet', seen: dict[int, Any] ) -> None:
        """Keep ``records``, made for ``inputs``, for the frame that asks for the same view

        At most :data:`RECORD_MEMOS` sets are kept and :data:`RECORD_MEMO_ROWS` records between them, the oldest
        going first, and none made from a walk other than ``gathered``.
        """
        memos = self._recordMemo
        if memos is None:
            memos = self._recordMemo = {}
        memos.pop( inputs, None )
        _make_room( memos, lambda held: held[0], lambda held: len( held[1] ), gathered, len( records ) )
        memos[inputs] = (gathered, records, seen)

    def _keepLayout( self, layout: '_Layout' ) -> None:
        """Keep ``layout`` for the next frame of its view, which is the one with the same mask, projection and viewport

        The layouts of the last :data:`RECORD_MEMOS` views are kept, :data:`RECORD_MEMO_ROWS` records between them.
        """
        layouts = self._layoutMemo
        if layouts is None:
            layouts = self._layoutMemo = {}
        layouts.pop( layout.inputs, None )
        _make_room( layouts, lambda held: held.gathered, lambda held: len( held.keep ), layout.gathered, len( layout.keep ) )
        layouts[layout.inputs] = layout

    @contextlib.contextmanager
    def drawingFrame( self ) -> Iterator[FrameState]:
        """Hold one frame's :class:`~OpenGLContext.passes.framestate.FrameState`.

        :attr:`frameState` is the new state inside the block and what it was
        before once the block ends, however it ends: a walk of the scene
        describes the frame that made it, and the next frame must not read it.
        """
        previous, self.frameState = self.frameState, FrameState()
        try:
            yield self.frameState
        finally:
            self.frameState = previous

    def gatherPaths( self ) -> GatheredPaths:
        """Walk the scene, and keep the walk for the rest of the frame being drawn.

        :meth:`frameGather` is how the rest of the frame reads it. See
        :meth:`_walkPaths` for what the table holds.
        """
        gathered = self._walkPaths()
        if self.frameState is not None:
            self.frameState.gathered = gathered
        return gathered

    def frameGather( self ) -> GatheredPaths:
        """This frame's walk of the scene, walked now if the frame has none.

        Outside a frame -- a depth pass driven on its own, a test -- every
        asking walks the scene, since there is no frame the answer belongs to.
        """
        state = self.frameState
        if state is not None and state.gathered is not None:
            return state.gathered
        return self.gatherPaths()

    def _walkPaths( self, fresh: bool = False ) -> GatheredPaths:
        """Everything this frame needs to know about every renderable path.

        One walk of the scene, because everything in it is asked for more than
        once a frame and every asking gets the same answer: the gather culls and
        sorts against it, the shadow pass's caster pool is drawn from it, and
        the draw reads it again. Walking a path is not free -- the node at the
        end of it, its world matrix and its bounding volume each come through
        the scenegraph's own caches, and a scene has as many of them as it has
        shapes -- so the frame pays for one walk rather than three.

        The table stands for the frame that built it, and :meth:`gatherPaths`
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

        ``fresh`` walks into arrays of its own rather than the frame's, for a
        walk of paths other than the frame's (a RenderedTexture's scene).
        """
        paths = self.paths.get( nodetypes.Rendering, ())
        count = len(paths)
        points = None if fresh else self._pointsBuffer
        if points is None or len(points) != count:
            points = zeros( (count, 8, 4), 'f' )
            if not fresh:
                self._pointsBuffer = points
        matrices = None if fresh else self._matrixBuffer
        if matrices is None or len(matrices) != count:
            matrices = zeros( (count, 4, 4), 'd' )
            if not fresh:
                self._matrixBuffer = matrices
        walk = None if fresh else self._walk
        if walk is not None and not walk.fits( paths, points, matrices ):
            walk = None
        if walk is None:
            walk = WalkMemo( paths, points, matrices )
            if not fresh:
                self._walk = walk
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
            entry = walked[index] = self._walkPath( index, path, points, matrices )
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
            self._carried( previous, unmoved, touched ),
        )
        walk.result = result
        return result

    @staticmethod
    def _carried( previous: Optional[GatheredPaths], unmoved: bool, touched: list[int] ) -> dict[Hashable, Any]:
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

    def _walkPath( self, index: int, path: Any, points: Any, matrices: Any ) -> 'WalkedPath':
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
            matrix = self.placedMatrix( path, matrix, origin )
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
            volume = node.meshVolume( self )
        else:
            volume = node.boundingVolume( self ) if hasattr(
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

    def placedMatrix( self, path: Any, matrix: Any, origin: Any ) -> Any:
        """`matrix` with the geometry's `origin` moved to first, in double precision

        A shape whose geometry is drawn relative to an origin of its own
        (``Shape.meshOrigin()``) is drawn, culled and lit through this
        matrix, with the geometry's own bounds (``Shape.meshVolume()``). The
        same matrix object is answered while the path's matrix and the origin
        are, so a memo keyed on a record's matrix reads "unmoved" off it.
        """
        placings = self._placings
        if placings is None:
            placings = self._placings = PathAnswers()
        held = placings.get( path )
        if held is not None and held[0] is matrix and numpy.array_equal( held[1], origin ):
            return held[2]
        moved = numpy.identity( 4 )
        moved[3, :3] = origin
        placed = moved @ asarray( matrix, 'd' )
        placings.set( path, (matrix, numpy.array( origin, 'd' ), placed) )
        return placed

    @staticmethod
    def _extentsOf( points: Any ) -> tuple[Any, Any]:
        """The centre and half-extents of each path's box, from its ``(N,8,4)`` corners"""
        # Reduced over the corners as the leading axis: numpy reduces a short
        # trailing axis one row at a time.
        corners = numpy.ascontiguousarray( points[:, :, :3].transpose( 1, 0, 2 ) )
        low = corners.min( axis=0 )
        high = corners.max( axis=0 )
        return (low + high) * 0.5, (high - low) * 0.5

    def _frustumSurvivors( self, matrices: Any, points: Any, bounded: Any,
                           drawing: Any, extents: Optional[tuple[Any, Any]] = None,
                           placed: Optional[tuple[Any, Any]] = None ) -> Any:
        """Indices of the paths the frustum does not reject.

        A shape is rejected when some clipping plane has all eight of its
        corners behind it, which is the same decision
        :meth:`OpenGLContext.scenegraph.boundingvolume.BoundingBox.visible`
        makes one shape at a time, made for the whole scene by
        :func:`OpenGLContext.frustum.boxes_outside`. ``extents`` is
        :meth:`_extentsOf` of ``points``, where the caller holds it, and ``placed``
        the boxes carried into world space (:func:`~OpenGLContext.frustum.place_boxes`).
        """
        planes = asarray( self.frustum.planes, 'd' )
        if not len(planes):
            return flatnonzero( drawing )
        if placed is not None:
            outside = frustum.placed_boxes_outside( placed, planes ) & bounded
            return flatnonzero( drawing & ~outside )
        centres, halves = extents if extents is not None else self._extentsOf( points )
        outside = frustum.boxes_outside( centres, halves, matrices, planes ) & bounded
        return flatnonzero( drawing & ~outside )

    def greatestDepth( self, toRender: Sequence[Any] ) -> float:
        """How far back the projection may be trimmed to, for this frame.

        Zero means "do not trim": one record of unknown extent could reach any
        distance, so the scan asks every bounding volume whether it has an
        extent at all and answers zero the moment one does not.

        Everything else answers the constant below, which is the floor that
        keeps the hundred-unit background inside the frustum.  A depth measured
        from the shapes would be an eye-space z in front of the camera and so
        never positive, and the floor is the larger of the two whatever the
        scene contains; measuring one would mean projecting every corner of
        every shape to reach a number that is never chosen.  Trimming to the
        shapes therefore means changing that floor as well, which changes the
        projection every scene is drawn with.
        """
        if isinstance( toRender, RenderSet ):
            return 0 if toRender.unbounded else self.TRIMMED_DEPTH
        for (_key,_mv,_tm,bv,_path,_node) in toRender:
            try:
                bv.getPoints()
            except (AttributeError,boundingvolume.UnboundedObject):
                return 0
        return self.TRIMMED_DEPTH

    #: Enough to keep the 100-unit background inside the frustum.
    TRIMMED_DEPTH = -(101*1.01)

    _render_mode_logged = False

    def Render( self, context: Any, mode: Any ) -> None:
        """Render the geometry attached to this flat-renderer's scenegraph"""
        self.uploads.begin_frame(renderoptions.number(self, 'uploadMilliseconds', renderoptions.env_number(
            'OPENGLCONTEXT_UPLOAD_MS', DEFAULT_MILLISECONDS)))
        # Log render mode once on first frame
        if not self._render_mode_logged:
            self._render_mode_logged = True
            profile = getattr(context.contextDefinition, 'profile', 'unknown')
            render_mode = 'SHADER' if self.use_shaders else 'LEGACY'
            mrt_mode = 'MRT' if (self.use_shaders and self.use_mrt_selection) else 'LEGACY'
            log.info(f"Render mode: {render_mode}, Profile: {profile}, Selection: {mrt_mode}")
            # Report the actual GL driver. A `llvmpipe`/`softpipe`/`swrast`
            # renderer here means GL fell back to CPU software rendering (e.g. a
            # misconfigured container) -- warn loudly, since it silently caps
            # performance ~100x below the real GPU.
            try:
                device = RenderCapabilities.detect()
                renderer = device.renderer or '?'
                self._gl_renderer = renderer
                log.info("GL vendor=%s renderer=%s version=%s", device.vendor or '?', renderer,
                         '%d.%d' % device.version)
                if any(s in renderer.lower() for s in ('llvmpipe', 'softpipe', 'swrast', 'software')):
                    log.warning(
                        "GL is running on a SOFTWARE rasteriser (%s) -- the GPU "
                        "is not being used; rendering will be very slow.", renderer)
            except Exception as err:
                log.debug("Could not query GL driver strings: %s", err)

            # Colour is written already sRGB-encoded: the PBR shaders end
            # with an explicit linearToSRGB() and the legacy path outputs
            # display-referred colour directly, so the framebuffer must NOT
            # re-encode. GL_FRAMEBUFFER_SRGB defaults off, but a backend that
            # requests an sRGB-capable default framebuffer can hand it to us
            # enabled -- which would double-encode and wash the frame out. No
            # pass here enables it, so disabling it once on the first frame with
            # the context current is enough; a pass that turns it on owns
            # restoring it.
            try:
                immediate.set_srgb_framebuffer(False)
            except Exception as err:
                log.debug("sRGB framebuffer conversion not available to disable: %s", err)

        if self._sel_id_map is not None:
            self._sel_id_map.next_frame()
        # Reset per-frame caches
        self.stats.reset()
        context.renderStats = self.stats
        # The tessellation and texture filters a mesh or texture made in this
        # frame reads (OpenGLContext.passes.quality)
        from OpenGLContext.passes import quality  # noqa: PLC0415 contextdefinition imports it first
        quality.use( *quality.chosen( self ) )
        self._has_mousemove_handlers = None
        # Deferred runtime-transparent shapes are collected fresh each frame
        #; drained by renderTransparent.
        self._deferredTransparent: list[Any] = []

        # clear the projection matrix set up by legacy sg
        matrix = self.getModelView()
        self.matrix = matrix

        # Before the scene is walked, not after: sorting a shape asks its
        # appearance for a texture, which compiles one, and how a texture is
        # compiled depends on which pipeline will sample it.
        if self.use_shaders:
            self.shader_program = self.getShaderProgram()
            # Each of these changes how the programs are compiled, and the listing of lights
            # compiles them to see whether they do: it comes last, so they are compiled once.
            self.prepareShadowReads(self.shader_program)
            self.prepareDebugViews(self.shader_program)
            self.prepareToneCurve(self.shader_program)
            # A scene with more lights than the slots has programs of its own.
            self.prepareLightClusters(self.shader_program)
            self.shader_program.compile()
            # Reset the per-frame program-bind cache so a skip can
            # never be based on a program another pass/frame left bound.
            self.shader_program.begin_frame()
            self.shader_mode = True
        else:
            self.shader_mode = False
            self.shader_program = None
        #: The state cache of the context this frame draws in.
        self.pipeline = render_state.cache()
        # What the window system or the application bound since the last frame is asked of the
        # context by the first pass of this one.
        self.pipeline.forget_framebuffers()
        if self.shader_program is not None:
            self.shader_program.pipeline = self.pipeline
            self.pipeline.before_change = self.shader_program.flushDraws
        else:
            self.pipeline.before_change = None

        frames = self.prepareViews()
        self.clearUncovered( context, frames )
        active = self.activeFrame if self.activeFrame is not None else frames[0]
        matrix = active.modelView
        self.stats.shapes = sum( len( frame.toRender ) for frame in frames )

        # Get pick events
        events = context.getPickEvents()
        # pickEnabled=False suppresses the whole selection subsystem; events are
        # already empty (gated in addPickEvent), so only debugSelection remains.
        debugSelection = (mode.context.contextDefinition.debugSelection
                          and mode.context.contextDefinition.pickEnabled)

        # Optimize events: filter mouse-move if no handlers, de-duplicate by pixel
        if events:
            events = self._optimizePickEvents(context, events)

        # Keep the id/depth readback warm only while picking is active.
        if events:
            self._pick_warm_frames = self._PICK_WARM_RESET

        # Log pick event count for debugging
        if events:
            log.debug("Render: processing %d pick events", len(events))

        # MRT selection path: resolve picks from the object-id buffer.
        # An id buffer drawn into a jittered frame names the neighbouring object at a silhouette, so a
        # frame that is resolved over time picks by the region render, with the camera's own projection.
        # A frame writing the G-buffer has no id buffer to draw into, and picks by the region render too.
        use_mrt = (self.use_shaders and self.use_mrt_selection and not debugSelection
                   and not self._temporal_frame and not self._gbuffer_active)
        self.use_async_pick = (use_mrt and
                               getattr(context.contextDefinition, 'pickAsync', True))
        # Deferred events submitted on earlier frames are dispatched here as soon
        # as their fence signals; this frame's events are submitted after the
        # selection buffer is rendered (see below), so they resolve next frame.
        if self.use_async_pick:
            self.drainAsyncPicks(mode)
        elif use_mrt and events:
            # Synchronous readback of the PREVIOUS frame's buffer (one-frame
            # latency, but a GPU stall per pick).
            self.processPickEventsFromBuffer(mode, events)
            context.pickEvents.clear()
        elif events or debugSelection:
            # Legacy selection path, a view at a time: each event is drawn
            # through the camera of the view it was made in.
            with self.atWindowSize():
                self.selectRenderViews(mode, events, debugSelection)
            context.pickEvents.clear()

        # Load the root
        if not debugSelection:
            self.matrix = matrix
            self.visible = True
            self.transparent = False
            self.lighting = True
            self.textured = True

            # Set up generic "geometric" rendering parameters
            self.pipeline.forget()
            self.pipeline.apply(FRAME_STATE)

            if self.use_shaders:
                shader_program = self.shader_program
                assert shader_program is not None, (
                    'the frame set one where it settled use_shaders')
                # Asked once, before any view confines drawing to its rectangle:
                # building the environment probe renders offscreen.
                lighting = self.iblPrepare()
                # The zone probes this frame's share of captures is for, drawn
                # before anything is drawn that reads them, and before the frame's
                # own shadow maps: a capture draws the maps fitted about it, and the
                # frame's are drawn once, after it, rather than drawn and put back.
                self._frameShadowsPending = True
                try:
                    self.renderZoneProbes(frames, lighting)
                finally:
                    self._frameShadowsPending = False
                # Render shadow maps before binding the MRT selection FBO; the
                # shadow pass binds/unbinds its own depth FBOs and restores state.
                if self.use_shadows:
                    shader_program.use(lit=True)
                    self.renderFrameShadows(self.shadowFrames(frames), active)

                # Render into the MRT selection FBO only while picking is active.
                # Otherwise render straight to the screen: no second render
                # target, no full-buffer readback (a GPU stall), and no blit --
                # all of which are wasted when nothing is querying object IDs.
                selection_buffer = None
                id_map = None
                vp_size = context.getViewPort()

                if use_mrt and self._pick_warm_frames > 0:
                    selection_buffer = self._getSelectionBuffer()
                    if selection_buffer.ensure_size(int(vp_size[0]), int(vp_size[1])):
                        id_map = self._selectionIdMap()
                        selection_buffer.bind()
                        selection_buffer.clear()
                    else:
                        selection_buffer = None

                # The generated cube maps and rendered textures the last
                # frame's shapes wore, before anything reads them.
                self.renderGeneratedTextures(frames, lighting)
                # Every mirror's reflection, for every view, before any view
                # is drawn: they are views of their own, drawn into the
                # reflection atlas, and a view reads them as it shades.
                self.renderReflections(frames, lighting)
                shared: Optional[dict[int, Any]] = None
                self.beginTemporalDraw( frames )
                self.beginMotion( frames )
                try:
                    if self.sharesViews( frames ):
                        for frame in frames:
                            self.applyViewFrame(frame)
                            self._drawBackground(frame)
                        shared = self.renderShared(frames, id_map, lighting)
                    for frame in frames:
                        joined = (shared if shared is not None
                                  and self.polygonMode( frame ) is None else {})
                        self.renderViewShader(frame, id_map, lighting,
                                              background=shared is None,
                                              shared=joined)
                finally:
                    self.endTemporalDraw()
                    self.finishViews()

                try:
                    from OpenGLContext.scenegraph.pbrmesh import PBRMesh
                    # Delete VAOs whose meshes were GC'd since last frame, now
                    # that this context is current.
                    PBRMesh.flush_pending_deletes(self)
                except Exception:
                    log.debug('deleting collected meshes\' vertex arrays failed',
                              exc_info=True)

                # Finalize MRT selection buffer: keep the id->path map for next
                # frame's per-pixel pick lookups (read on demand from the FBO --
                # no full-framebuffer readback), then present.
                if selection_buffer is not None and id_map is not None:
                    self._pick_warm_frames -= 1
                    selection_buffer.set_id_map(id_map)
                    selection_buffer.blit_to_screen(int(vp_size[0]), int(vp_size[1]))

                # Async pick: submit this frame's samples now that the id buffer
                # holds this frame's render; they resolve on a later frame with no
                # GPU stall. Always clear the queue so events aren't resubmitted.
                if self.use_async_pick and events:
                    if selection_buffer is not None and id_map is not None:
                        self.submitAsyncPicks(mode, events, id_map)
                    context.pickEvents.clear()

            else:
                # Legacy fixed-function rendering path
                try:
                    for frame in frames:
                        self.renderViewLegacy(frame)
                finally:
                    self.finishViews()
            self.applyViewFrame(active, gl=False)
            # The glow goes on before anything is drawn over the views, and
            # before the frame is presented, so what is on screen is finished.
            if self._bloom_active:
                self._end_bloom()

            # The HUD, the developer overlay and any screen that is open, drawn
            # over the finished frame rather than into the MRT buffer.  Outside
            # the branch above because it belongs to the *frame* and not to
            # either way of filling one: the overlay renderer builds its own
            # program and does not care which path drew the world, and a
            # compatibility-profile context whose menu could not be seen would
            # be a program nobody can use.  See OpenGLContext.ui.screen.
            overlay = getattr(context, 'renderShaderOverlay', None)
            if overlay is not None:
                overlay(self)

        presentFrame( context )
        self.matrix = matrix
        self.shader_mode = False  # Reset after render

    def _beginView( self, frame: 'ViewFrame', background: bool = True ) -> None:
        """Look through ``frame``'s view, clearing its rectangle if ``background``."""
        self.applyViewFrame( frame )
        self.visible = True
        self.transparent = False
        self.lighting = True
        self.textured = True
        self._deferredTransparent = []
        if background:
            self._drawBackground( frame )
        self.matrix = frame.modelView
        polygons = self.polygonMode( frame )
        if polygons is not None:
            immediate.polygon_mode( polygons )

    def _drawBackground( self, frame: 'ViewFrame' ) -> None:
        """Clear the view the pass is looking through to its background.

        A view with a flat background clears to it; any other draws the
        scene's bound ``Background``, which clears as it draws. A layer above
        the bottom of a stack clears the depth buffer within its rectangle,
        and draws its own bound ``Background`` where it binds one; the rest
        of a layer's parts clear nothing.
        """
        part = frame.part
        if part is not None and not part.bottom:
            if not part.first:
                return
            if self.currentBackground() is None:
                render_targets.clear(depth=1.0)
                return
            if self.use_shaders:
                self.shaderBackgroundRender( frame.camera, frame.modelView )
            else:
                self.legacyBackgroundRender( frame.camera, frame.modelView )
            return
        colour = frame.view.style.clear_colour()
        if colour is not None:
            render_targets.clear(color=tuple(colour), depth=1.0)
        elif self.use_shaders:
            self.shaderBackgroundRender( frame.camera, frame.modelView )
        else:
            self.legacyBackgroundRender( frame.camera, frame.modelView )

    def resetMeshDrawState( self ) -> None:
        """Put back the winding and culling a PBR mesh may have changed.

        After each view's geometry, so a mesh's clockwise winding or disabled
        culling never reaches the next view or the next frame. Nothing to do
        for a scene of VRML97 geometry alone.
        """
        try:
            from OpenGLContext.scenegraph.pbrmesh import PBRMesh
            PBRMesh.reset_draw_state( self )
        except Exception:
            log.debug( 'resetting the mesh draw state failed', exc_info=True )

    def _endView( self, frame: 'ViewFrame' ) -> None:
        """Undo what :meth:`_beginView` set that the next view must not inherit."""
        if self.polygonMode( frame ) is not None:
            immediate.polygon_mode( PolygonMode.FILL )

    def setupViewLighting( self, matrix: Any, lighting: Optional['Lighting'],
                           fitted: bool = False ) -> None:
        """Put the frame's lights, shadows and environment in ``matrix``'s eye space.

        ``lighting`` is the frame's :meth:`iblPrepare`; ``fitted`` marks the
        view the directional shadow cascades were fitted to.
        """
        shader_program = self.shader_program
        assert shader_program is not None, 'lighting is set up on a program'
        self.setupShaderLights(matrix)
        if self.use_shadows:
            # The maps are made for the layer navigation drives
            if self.drawsShadows():
                self.bindShadowUniforms(fitted=fitted)
            else:
                self.bindNoShadows()
        self.iblSetup(matrix, lighting)
        self.fogSetup()
        shader_program.set_default_material()
        shader_program.set_scene_ambient(self.sceneAmbient())
        self.setupLightGrid()
        self.setupProbeGrid()
        self.setupZones(matrix)

    #: The fill a context that says nothing gets: VRML97's stand-in for the
    #: light a scene with no lamps still shows.
    DEFAULT_AMBIENT: tuple[float, float, float] = (0.2, 0.2, 0.2)
    #: The ``gltf_scene_ambient`` values already reported as unusable.
    _ambientWarned: Any = None

    def sceneAmbient( self ) -> tuple[float, float, float]:
        """The flat fill light the shader adds to everything.

        None in a VRML97 or X3D document, whose ambient light is each light's
        ``ambientIntensity``. A glTF scene is lit by its image-based and
        punctual lights alone, and a flat fill lightens every shadow of a
        scene lit that way, so a glTF
        viewer sets ``context.gltf_scene_ambient`` low or to zero. It is one
        grey level or an RGB colour (extra components are ignored); anything
        else is reported once and :attr:`DEFAULT_AMBIENT` stands.
        """
        if self.x3dLighting():
            # X3D's ambient light is each light's ambientIntensity alone
            return (0.0, 0.0, 0.0)
        amb = getattr(getattr(self, 'context', None), 'gltf_scene_ambient', None)
        if amb is None:
            return self.DEFAULT_AMBIENT
        try:
            values = numpy.asarray(amb, dtype='d').ravel()
        except (TypeError, ValueError):
            values = numpy.zeros(0)
        if len(values) == 1 or len(values) >= 3:
            colour = values[:1].repeat(3) if len(values) == 1 else values[:3]
            if numpy.all(numpy.isfinite(colour)):
                return (float(colour[0]), float(colour[1]), float(colour[2]))
        if self._ambientWarned != repr(amb):
            self._ambientWarned = repr(amb)
            log.warning('context.gltf_scene_ambient is %r, which is neither a grey '
                        'level nor an RGB colour; the default fill is used', amb)
        return self.DEFAULT_AMBIENT

    def renderViewShader( self, frame: 'ViewFrame', id_map: Optional[dict[int, Any]],
                          lighting: Optional['Lighting'] = None, background: bool = True,
                          shared: Mapping[int, Any] = MappingProxyType({}) ) -> None:
        """Draw one view of the frame through the shader passes.

        Everything here is per view because it depends on the camera: the
        background is drawn from it, the lights are put in its eye space, the
        shadow maps are read through it and the shapes are the ones its frustum
        kept. ``lighting`` is the frame's :meth:`iblPrepare`. ``shared`` holds
        each path :meth:`renderShared` has already drawn for every view, by its
        ``id``, which this view leaves out; ``background`` is False where
        the background was drawn before them.
        """
        shader_program = self.shader_program
        assert shader_program is not None, 'shader views are drawn with a program'
        matrix = frame.modelView
        # A layer that is not picked writes no ids: a pick reads through it
        masked = id_map is not None and not self.pickable( frame )
        if masked:
            id_map = None
            self.maskObjectIds( True )
        self._beginView( frame, background )
        try:
            self.setupViewLighting(matrix, lighting, fitted=frame.fitted)
            toRender = ( [ record for record in frame.toRender
                           if shared.get( id( record[4] ) ) is not record[4] ]
                         if shared else frame.toRender )
            # Transmissive (glass) shapes are opaque-alpha but must draw after
            # the opaque scene so they can sample it as a backdrop; split them
            # out of the opaque pass unless transmission is disabled.
            transmissive = (self.transmissiveRecords(toRender)
                            if self.transmissionMode() != 'off' else set())
            scattering = self.shaderRenderScatter(self.scatterRecords(toRender))
            try:
                self._tv_plan = (self.temporalPlan(frame, toRender, self.frameGather(), id_map, shared)
                                 if self.temporalVisibility() else None)
                self.shaderRenderOpaque(toRender, id_map, skip=transmissive)
                self.correctOpaque(toRender, transmissive)
                self.shaderRenderTransmissive(toRender, transmissive, id_map)
            finally:
                self._tv_plan = None
                if scattering:
                    self.endScatter()
            self.shaderRenderTransparent(toRender, id_map)

            self.resetMeshDrawState()
        finally:
            self.clearPlanarReflection()
            self._endView( frame )
            if masked:
                self.maskObjectIds( False )

    def disposeResources( self ) -> None:
        """Release the programs, then what every mixin holds.

        See :mod:`OpenGLContext.passes.disposal`.
        """
        let_go( self, '_shader_program_instance' )
        let_go( self, '_oit_targets' )
        self.__dict__.pop( '_runPlans', None )
        self.shader_program = None
        super().disposeResources()

    def renderViewLegacy( self, frame: 'ViewFrame' ) -> None:
        """Draw one view of the frame through the fixed-function passes."""
        self._beginView( frame )
        try:
            self.legacyLightRender( frame.modelView )
            self.renderOpaque( frame.toRender )
            self.renderTransparent( frame.toRender )
        finally:
            self._endView( frame )

    def legacyBackgroundRender( self, vp: Any, matrix: Any ) -> None:
        """Do legacy background rendering"""
        bPath = self.currentBackground( )
        if bPath is not None:
            # legacy...
            self.matrix = background_matrix(vp.quaternion.matrix(dtype='f'), bPath)
            bPath[-1].Render( mode=self, clear=True )
        else:
            ### default VRML background is black
            render_targets.clear(color=(0.0, 0.0, 0.0, 1.0), depth=1.0)

    def legacyLightRender( self, matrix: Any ) -> None:
        """Do legacy light-rendering operation"""
        id = 0
        for path in self.layerPaths( nodetypes.Light ):
            tmatrix = path.transformMatrix()

            localMatrix = dot(tmatrix,matrix)
            self.matrix = localMatrix
            self.renderPath = path
            #glLoadMatrixf( localMatrix )

            #path[-1].Light( GL_LIGHT0+id, mode=self )
            id += 1
            if id >= (self.MAX_LIGHTS-1):
                break
        if not id:
            # default VRML lighting...
            from OpenGLContext.scenegraph import light
            light.DirectionalLight( direction = (0,0,-1.0))
#            glLoadMatrixf( matrix )
#            l.Light( GL_LIGHT0, mode = self )
        self.matrix = matrix
    
    def applyLegacyLights( self, path: Any, tmatrix: Any, bvolume: Any ) -> None:
        """Switch off the fixed-function lights leaving out the draw of `path`; none here

        The compatibility pass's lights are scoped and bounded per draw
        (:meth:`OpenGLContext.passes.flatcompat.FlatPass.applyLegacyLights`).
        """

    def renderGeometry( self, mvmatrix: Any ) -> None:
        """Draw everything visible from ``mvmatrix``, and nothing else

        A whole frame is more than its geometry -- a background, lights, the
        selection buffer, the overlay.  A caller that wants only the geometry,
        drawn from a matrix of its own choosing, asks for it here: rendering the
        scene from a light's point of view to fill a depth map is what this is
        for.  The ``shadow_1`` tutorial (``tests/tutorials/shadows/shadow_1.py``) walks through it.
        """
        toRender = self.renderSet( mvmatrix )
        self.renderOpaque( toRender )
        self.renderTransparent( toRender )

    def renderOpaque( self, toRender: Sequence[Any] ) -> None:
        """Render the opaque geometry from toRender (in reverse order)"""
        self.transparent = False
        debugFrustum = self.context.contextDefinition.debugBBox
        for key,mvmatrix,_tmatrix,bvolume,path,node in toRender:
            if not key[0]:
                self.matrix = mvmatrix
                self.renderPath = path
#                glMatrixMode(GL_MODELVIEW)
#                glLoadMatrixf( mvmatrix )
                try:
                    node.Render( mode = self )
                    if debugFrustum:
                        bvolume.debugRender( )
                except Exception as err:
                    self.renderFailed( 'opaque', node, err )
    def renderTransparent( self, toRender: Sequence[Any] ) -> None:
        """Render the transparent geometry from toRender (in forward order)"""
        self.transparent = True
        self.forgetOpaqueDepth()
        setup = False
        debugFrustum = self.context.contextDefinition.debugBBox
        try:
            for key,mvmatrix,_tmatrix,bvolume,path,node in toRender:
                if key[0]:
                    if not setup:
                        setup = True
                        self.pipeline.set_blend(BLEND_ALPHA)
                        self.pipeline.set_depth(TRANSPARENT_DEPTH)

                    self.matrix = mvmatrix
                    self.renderPath = path
                    self.compat.load_matrix( mvmatrix )
                    self.applyFixedClipPlanes( path, _tmatrix )
                    self.applyLegacyLights( path, _tmatrix, bvolume )
                    try:
                        node.RenderTransparent( mode = self )
                        if debugFrustum:
                            bvolume.debugRender( )
                    except Exception as err:
                        self.renderFailed( 'transparent', node, err )
        finally:
            self.transparent = False
            self.endFixedClipPlanes()
            if setup:
                self.pipeline.set_blend(None)
                self.pipeline.set_depth(OPAQUE_DEPTH)
        # Draw shapes deferred from the opaque pass.
        self._renderDeferredTransparent()
    def addTransparent( self, other: Any ) -> None:
        """Defer a shape found transparent during the opaque pass.

        `Shape.Render` calls this and returns without drawing when a shape
        statically classed opaque turns out transparent at render time. Record it
        (with the current modelview matrix and path) so `renderTransparent` can
        replay it, instead of silently dropping it for the frame.
        """
        if getattr( self, '_deferredTransparent', None ) is None:
            self._deferredTransparent = []
        self._deferredTransparent.append(
            ( self.matrix, self.renderPath, other ) )

    def _renderDeferredTransparent( self ) -> None:
        """Draw shapes deferred via addTransparent, then clear the queue.

        Self-contained blend setup/teardown so it renders correctly whether or
        not the main transparent loop already ran.
        """
        deferred = getattr( self, '_deferredTransparent', None )
        if not deferred:
            return
        self.transparent = True
        self.pipeline.set_blend(BLEND_ALPHA)
        self.pipeline.set_depth(TRANSPARENT_DEPTH)
        try:
            for matrix, path, shape in deferred:
                self.matrix = matrix
                self.renderPath = path
                self.compat.load_matrix( matrix )
                try:
                    shape.RenderTransparent( mode = self )
                except Exception as err:
                    self.renderFailed( 'deferred transparent', shape, err )
        finally:
            self._deferredTransparent = []
            self.pipeline.set_blend(None)
            self.pipeline.set_depth(OPAQUE_DEPTH)
            self.transparent = False

    def selectRender( self, mode: Any, toRender: Sequence[Any],
                      events: dict[Any, Any], missed: Optional[list[Any]] = None ) -> None:
        """Legacy colour-buffer pick fallback for the core/shader FlatPass.

        Packs the id shifted 12 bits into RGBA (no fixed-function lighting).
        Shared body in :func:`_color_select_render`; ``missed`` as there.
        """
        _color_select_render(
            self, mode, toRender, events,
            id_shift=12, read_alpha=True,
            setup_fixed_function=False, require_pick_enabled=False, missed=missed)

    MAX_LIGHTS = -1

    @functools.cached_property
    def compat(self) -> Any:
        """The fixed-function verbs of the context's backend, found once; see :mod:`OpenGLContext.render.compat`.

        A pass with no context or a context that names no backend (a stand-in for one) answers the backend the thread draws with.
        Raises :class:`~OpenGLContext.render.device.DeviceUnavailable` on a backend with no fixed-function pipeline.
        """
        backend = getattr(getattr(self, 'context', None), 'backend', None)
        return render_compat.current() if backend is None else render_compat.of(backend)

    def __call__( self, context: Any ) -> bool:
        """Draw one frame of ``context``'s scene; see :meth:`drawingFrame`.

        The pipeline cache's ``before_change`` hook is the program's ``flushDraws``, set for the frame
        and cleared when it ends, however it ends: the cache outlives the frame and the hook holds the program.
        """
        try:
            with contextresources.frame_key(), self.drawingFrame():
                self.poolingNow = materialpool.pooling( self )
                return self._drawFrame( context )
        finally:
            self.poolingNow = None
            held = self._pipeline
            if held is not None:
                held.before_change = None

    def _drawFrame( self, context: Any ) -> bool:
        """Everything a frame does, from placing the views to presenting it."""
        # These values are temporarily stored locally, we are
        # in the context lock, so we're not causing conflicts
        if self.MAX_LIGHTS == -1:
            self.MAX_LIGHTS = 8 #glGetIntegerv( GL_MAX_LIGHTS )
        self.context = context
        self.cache = context.cache
        self._beginDepthFrame()
        self.walkPending()
        self.placeGlowLights( context )
        self.layoutViews( context )

        # Anything the application pins to the camera -- a first-person weapon,
        # a held tool -- is placed here, in the one window where the view
        # platform is settled and no geometry has been gathered yet. Written
        # any earlier (an idle callback, an event handler) it is posed from the
        # *previous* frame's camera, and the pinned object visibly lags and
        # then catches up as the player moves.
        attach = getattr( context, 'placeViewAttachments', None )
        if attach is not None:
            attach( self )

        # The zones, placed once for the frame: the audio below hears them,
        # and every draw and capture after it is lit by them.
        self.placeZones()

        # Here rather than in Render(): every concrete pass overrides Render()
        # and one of them would eventually forget, leaving a default install
        # silent while a sound played directly through the engine still worked.
        self.renderAudio( context )
        self.renderPhysics( context )

        if self._begin_bloom():
            try:
                self.Render( context, self )
            finally:
                # A frame that stopped short of compositing still has to give
                # the framebuffer back.
                if self._bloom_active:
                    self._end_bloom()
        else:
            self.Render( context, self )
        return True # flip yes, for now we always flip...


    def calculateFrustum( self ) -> Any:
        """Construct our Frustum instance (currently by extracting from mv matrix)"""
        # TODO: calculate from view platform instead
        self.frustum = frustum.Frustum.fromViewingMatrix(
            self.modelproj,
            normalize = 1
        )
        return self.frustum
    
    def getProjection( self ) -> Any:
        """Retrieve the projection matrix for the rendering pass"""
        return self.projection
    def getViewport( self ) -> Any:
        """Retrieve the viewport parameters for the rendering pass"""
        return self.viewport
    def getModelView( self ) -> Any:
        """Retrieve the base model-view matrix for the rendering pass"""
        return self.modelView
    
    def setViewPlatform( self, vp: Any ) -> None:
        """Set our view platform"""
        self.viewPlatform = vp
        self.projection = vp.viewMatrix().astype('f')
        self.modelView = vp.modelMatrix().astype('d')
        self.modelproj = dot( self.modelView, self.projection )
        self.matrix = None

