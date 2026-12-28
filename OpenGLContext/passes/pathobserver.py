"""The paths to the renderable nodes of a scenegraph, kept as the scene changes.

:class:`SGObserver` watches the scenegraph's structure and holds the path to every
node a pass draws from. No graphics API is called here.
"""
from __future__ import annotations

import logging
import threading
import weakref
from collections.abc import Iterable, Sequence
from typing import Any, Optional

from pydispatch.dispatcher import connect
from vrml import olist
from vrml.x3d import nodes as x3dnodes

from OpenGLContext.scenegraph import nodepath, switch

__all__ = ('SGObserver',)

log = logging.getLogger( __name__ )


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

    def _pathSetChanged( self ) -> None:
        """Say that the set of paths to render is not the one last gathered."""
        self._pathGeneration += 1

    def __init__( self, scene: Any, contexts: Any ) -> None:
        """Watch ``scene`` for the contexts that draw it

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

    def _walkAgain( self, node: Any ) -> None:
        """Walk the children of ``node``, which were replaced, again under each of its paths; the caller purges the old
        paths
        """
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
