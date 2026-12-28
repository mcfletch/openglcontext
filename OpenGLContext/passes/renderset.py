"""The record sets a frame draws: the walk's shapes, culled for a view and ordered.

:class:`RecordSets` makes the :class:`RenderSet` of a view from a walk of the scene
(:mod:`OpenGLContext.passes.scenewalk`) and keeps what the frames that follow can
use again. No graphics API is called here.
"""
from __future__ import annotations

import functools
from collections.abc import Callable, Hashable, Sequence
from operator import itemgetter
from typing import Any, NamedTuple, Optional

import numpy

from OpenGLContext import frustum
from OpenGLContext.arrays import asarray, flatnonzero
from OpenGLContext.passes import shapestate
from OpenGLContext.passes.scenewalk import LOOKS_ANSWER, GatheredPaths
from OpenGLContext.passes.walklooks import WalkLooks
from OpenGLContext.scenegraph import rendermodes

__all__ = ('RenderSet', 'RecordSets', 'RECORD_MEMOS', 'RECORD_MEMO_ROWS',
           'opaqueDrawOrder', 'extents_of', 'first_seen_rank', 'frustum_survivors')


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


#: Sets of records :class:`RecordSets` keeps: the views of a frame, a mirror's each. Together they keep at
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
    """What a record set is made of other than its modelviews, kept for a frame that keeps the same paths of the same
    walk
    """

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
    """The records :class:`RecordSets` makes, with what the walk knew about their volumes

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


def first_seen_rank( labels: Any ) -> Any:
    """The rank of each of ``labels`` among the distinct ones, in the order each first appears"""
    _unique, first, inverse = numpy.unique( labels, return_index=True, return_inverse=True )
    rank = numpy.empty( len( first ), dtype=int )
    rank[numpy.argsort( first, kind='stable' )] = numpy.arange( len( first ) )
    found: Any = rank[inverse.reshape( -1 )]
    return found


def extents_of( points: Any ) -> tuple[Any, Any]:
    """The centre and half-extents of each path's box, from its ``(N,8,4)`` corners"""
    # Reduced over the corners as the leading axis: numpy reduces a short
    # trailing axis one row at a time.
    corners = numpy.ascontiguousarray( points[:, :, :3].transpose( 1, 0, 2 ) )
    low = corners.min( axis=0 )
    high = corners.max( axis=0 )
    return (low + high) * 0.5, (high - low) * 0.5


def frustum_survivors( planes: Any, matrices: Any, points: Any, bounded: Any,
                       drawing: Any, extents: Optional[tuple[Any, Any]] = None,
                       placed: Optional[tuple[Any, Any]] = None ) -> Any:
    """Indices of the paths the frustum does not reject.

    A shape is rejected when some clipping plane has all eight of its
    corners behind it, which is the same decision
    :meth:`OpenGLContext.scenegraph.boundingvolume.BoundingBox.visible`
    makes one shape at a time, made for the whole scene by
    :func:`OpenGLContext.frustum.boxes_outside`. ``extents`` is
    :func:`extents_of` of ``points``, where the caller holds it, and ``placed``
    the boxes carried into world space (:func:`~OpenGLContext.frustum.place_boxes`).
    """
    planes = asarray( planes, 'd' )
    if not len(planes):
        return flatnonzero( drawing )
    if placed is not None:
        outside = frustum.placed_boxes_outside( placed, planes ) & bounded
        return flatnonzero( drawing & ~outside )
    centres, halves = extents if extents is not None else extents_of( points )
    outside = frustum.boxes_outside( centres, halves, matrices, planes ) & bounded
    return flatnonzero( drawing & ~outside )


class RecordSets:
    """The record sets of one pass's views, with what is kept of them between frames."""

    def __init__( self ) -> None:
        #: The last few record sets made, by the view, frustum and mask they were made for: the walk
        #: they were made from, the records and the placements the frustum kept. A frame draws several views.
        self.memo: Optional[dict[tuple[Any, ...], tuple[GatheredPaths, RenderSet, dict[int, Any]]]] = None
        #: What the last record set of each view was made of besides its modelviews, by the mask, projection and
        #: viewport of the view, for the next frame whose frustum keeps the same paths of the same walk.
        self.layouts: Optional[dict[tuple[Any, ...], _Layout]] = None
        #: What the last opaque orders were worked out from, besides the depths: the walk, the records' rows and blended
        #: flags, the skipped records and the program order. One for each of the last :data:`RECORD_MEMOS` record sets.
        self.orders: Optional[list[tuple[Any, ...]]] = None

    def records( self, mode: Any, matrix: Any, gathered: GatheredPaths,
                 among: Optional[numpy.ndarray] = None ) -> list[Any]:
        """:meth:`FlatPass.renderSet <OpenGLContext.passes._flat.FlatPass.renderSet>` of ``gathered`` for ``mode``, the
        pass drawing
        """
        paths, volumes, matrices, own = (gathered.paths, gathered.volumes,
                                         gathered.matrices, gathered.own)
        if not paths:
            return []
        projection, viewport = getattr( mode, 'projection', None ), getattr( mode, 'viewport', None )
        inputs = (asarray( matrix, 'd' ).tobytes(), asarray( mode.frustum.planes, 'd' ).tobytes(),
                  None if among is None else asarray( among ).tobytes(),
                  None if projection is None else asarray( projection, 'd' ).tobytes(),
                  None if viewport is None else tuple( viewport ),
                  mode._zoneHidden)
        memos = self.memo
        held = None if memos is None else memos.get( inputs )
        if memos is not None and held is not None and held[0] is gathered:
            mode.visiblePlacements = held[2]
            memos[inputs] = memos.pop( inputs )
            return held[1]
        drawing = gathered.drawing if among is None else gathered.drawing & among
        shown = mode.zonePlanner.shown( gathered, mode._zoneHidden )
        if shown is not None:
            drawing = drawing & shown
        extents = gathered.derive( 'extents', functools.partial( extents_of, gathered.points ) )
        keep = mode._frustumSurvivors(
            matrices,
            gathered.points,
            gathered.bounded,
            drawing,
            extents,
            gathered.derive('placed', lambda: frustum.place_boxes(extents[0], extents[1], matrices)),
        )
        if not len(keep):
            return []
        kept = matrices[keep]
        # One product for the whole surviving set. `matrix` is the camera's, so
        # this is the only place the frame's viewpoint enters the gather. Both
        # are double precision and only the product, relative to the camera,
        # is single, so a scene far from the origin keeps its millimetres.
        modelviews = ( kept @ asarray( matrix, 'd' ) ).astype( 'f' )
        toRender = RenderSet()
        layouts = self.layouts
        layout = None if layouts is None else layouts.get( inputs[2:] )
        if (layouts is not None and layout is not None and layout.gathered is gathered
                and layout.inputs == inputs[2:] and numpy.array_equal( layout.keep, keep )):
            # The frustum keeps the paths it kept, and every key is one a state holds: what the
            # records are made of other than their modelviews is what the frame before made.
            mode.visiblePlacements = layout.seen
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
            self._keep_records( inputs, gathered, toRender, layout.seen )
            return toRender
        unbounded = gathered.unbounded[keep]
        seen = mode.visiblePlacements = {}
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
                rows = within( mode.frustum, tmatrix, mode=mode )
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
                    key = viewKeys[index] = node.sortKey( mode, tmatrix )
            else:
                key = node.sortKey( mode, tmatrix )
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
            self._keep_records( inputs, gathered, toRender, seen )
            if not seen and not dropped:
                self._keep_layout( _Layout( gathered, inputs[2:], keep, placed, keys, columns, order, rows, blended,
                                           toRender.unbounded, seen ) )
            elif self.layouts is not None:
                # What this view's frustum keeps has a placement set a frame with the same paths would not have.
                self.layouts.pop( inputs[2:], None )
        return toRender

    def _keep_records( self, inputs: tuple[Any, ...], gathered: GatheredPaths, records: 'RenderSet',
                      seen: dict[int, Any] ) -> None:
        """Keep ``records``, made for ``inputs``, for the frame that asks for the same view

        At most :data:`RECORD_MEMOS` sets are kept and :data:`RECORD_MEMO_ROWS` records between them, the oldest
        going first, and none made from a walk other than ``gathered``.
        """
        memos = self.memo
        if memos is None:
            memos = self.memo = {}
        memos.pop( inputs, None )
        _make_room( memos, lambda held: held[0], lambda held: len( held[1] ), gathered, len( records ) )
        memos[inputs] = (gathered, records, seen)

    def _keep_layout( self, layout: '_Layout' ) -> None:
        """Keep ``layout`` for the next frame of its view, which is the one with the same mask, projection and viewport

        The layouts of the last :data:`RECORD_MEMOS` views are kept, :data:`RECORD_MEMO_ROWS` records between them.
        """
        layouts = self.layouts
        if layouts is None:
            layouts = self.layouts = {}
        layouts.pop( layout.inputs, None )
        _make_room( layouts, lambda held: held.gathered, lambda held: len( held.keep ), layout.gathered,
                   len( layout.keep ) )
        layouts[layout.inputs] = layout

    def ordered( self, toRender: Any, skip: Optional[set],
                 selection: Any = None ) -> Optional[list[tuple[Optional[int], Any]]]:
        """:func:`opaqueDrawOrder` of the opaque records of ``toRender``, from the columns of the walk, or None where
        they cannot say

        A record set holds each record's row in the walk and its depth, and the walk's looks
        (:class:`~OpenGLContext.passes.walklooks.WalkLooks`) hold each shape's appearance group, the parts of the lit
        program it needs and whether its appearance sets its own blend or depth state, asked of the shapes a frame draws
        and not of those the scene has. The order is the one :func:`opaqueDrawOrder` makes: the shapes with no state of
        their own first, with a ``selection`` the shapes of one lit program together in the order their first shape
        comes, a group where its first shape comes, nearest first within a group, and shapes at one depth as they
        arrived.
        """
        walked = getattr( toRender, 'walked', None )
        if walked is None or not shapestate.all_columnar( toRender ):
            return None
        # A selection that does not say what its variants were made under is asked again.
        keyed = selection is None or hasattr( selection, 'order_key' )
        stamp = (None if not skip else frozenset( skip ),
                 None if selection is None else selection.order_key()) if keyed else None
        held = None
        if keyed and self.orders is not None:
            held = next( (each for each in self.orders if each[0] is walked and each[1] is toRender.rows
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
            ranks = [first_seen_rank( group )]
            if selection is not None:
                table = numpy.zeros( len( needs_list ), dtype=int )
                variants: dict[Any, int] = {}
                for each in numpy.unique( needs_id ).tolist():
                    needs = needs_list[each]
                    table[each] = variants.setdefault(
                        None if needs is None else selection.variant_for_needs( needs ), len( variants ) )
                ranks.append( first_seen_rank( table[needs_id] ) )
            ranks.append( moded )
            if keyed:
                orders = self.orders = [each for each in self.orders or () if each[0] is walked][-(RECORD_MEMOS - 1):]
                orders.append( (walked, toRender.rows, toRender.blended, stamp, positions, ranks) )
        keys = [-toRender.depths[positions], *ranks]
        wanted = positions[numpy.lexsort( keys )]
        listed = wanted.tolist()
        ordered = _Ordered( zip( listed, map( toRender.__getitem__, listed ) ) )
        ordered.positions = wanted
        return ordered
