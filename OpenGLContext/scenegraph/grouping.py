"""Common implementation for grouping-type nodes"""
from typing import TYPE_CHECKING, Any, Optional

from vrml.vrml97 import nodetypes
from vrml import node, field
from OpenGLContext.scenegraph import boundingvolume
from pydispatch.dispatcher import connect 
import weakref

class ChildrenSensitiveField( node.MFNode ):
    """Field sub-class/mix-in for checking children for sensitivity"""
    fieldType = "MFNode"
    if TYPE_CHECKING:
        # The descriptor protocol MFNode provides, stated for a checker that
        # cannot see through pyvrml97's field classes: reading a node's
        # ``children`` gives its list, and a list of nodes is what is set.
        def __get__( self, client: Any, cls: Any = None ) -> Any: ...
        def __set__( self, client: Any, value: Any ) -> None: ...
    def checkSensitive( self, client: Any, value: Any ) -> Any:
        """Check value to see if there are any sensor children"""
        client.sensitive = 0
        for child in value:
            if isinstance( child, nodetypes.PointingSensor ):
                client.sensitive = 1
                break
        return value
    def fset( self, client: Any, value: Any, notify: int = 1 ) -> Any:
        """On set, do regular set, then check for sensitivity"""
        value = super( ChildrenSensitiveField, self).fset( client, value, notify )
        return self.checkSensitive(client,value)
    def fdel( self, client: Any, notify: int = 1) -> Any:
        """On del, do regular del, then check for sensitivity"""
        value = super( ChildrenSensitiveField, self).fdel( client, notify )
        client.sensitive = 0
        return value

def of_types( child: Any, types: Any ) -> bool:
    """Whether ``child`` is one of ``types``, an instance of a prototype by its body

    A prototype instance's class derives from ``PrototypedNode`` alone; it
    stands for the first node of its body, whose class its prototype records
    as ``nodeType``. An instance of a prototype whose body is not yet known
    (an EXTERNPROTO not read) is none of them.
    """
    if isinstance( child, types ):
        return True
    if isinstance( child, node.PrototypedNode ):
        stands = getattr( type(child), 'nodeType', None )
        return isinstance( stands, type ) and issubclass( stands, types )
    return False

def _cacheClear( signal: Any, sender: Any, subsignal: Any = None,
                 subvalue: Any = None ) -> None:
    """Drop the typed views of ``field``, so the next reader rebuilds them.

    The views are filtered copies of the field, and the field is the only thing
    that knows what it holds. Editing a copy from the notification alone reads
    one more meaning into the notification than it carries: an ``OList`` keeps
    the node it was set on as the sender of its changes, and goes on sending as
    that node after the node's field has moved to a different list -- which is
    what a loader building one node's children a second time leaves behind. Those
    notifications then arrive announcing children the field already holds, and a
    copy that appends them names each of those children twice.

    Rebuilding from the field cannot say anything the field does not say, and the
    rebuild is one pass over the children when a reader next asks, rather than
    one per notification.
    """
    (typ,field) = signal
    _typed_cache(sender, field).clear()

class ChildrenTypedField( ChildrenSensitiveField ):
    """Field sub-class/mix-in for iterating over children by node-types"""
    fieldType = "MFNode"
    def getCache( self, client: Any ) -> dict:
        return _typed_cache(client, self)
    def byType( self, client: Any, types: Any ) -> list:
        return typed_children(client, self, types)


def _typed_cache(client: Any, field: Any) -> dict:
    """The typed views of ``client``'s node field ``field``, by types, dropped when the field is set or deleted."""
    cache_key = '__typed_children_%s__'%(field.name,)
    cache = getattr( client, cache_key, None )
    if cache is None:
        cache = {}
        setattr( client, cache_key, cache )
        # Both signals: a deleted field is as much a change to what the
        # views hold as a written one.
        for signal in ('set', 'del'):
            connect(
                _cacheClear,
                signal = (signal, field),
                sender = client,
                weak = False,
            )
    return cache


def typed_children(client: Any, field: Any, types: Any) -> list:
    """The nodes of ``client``'s node field ``field`` that are of ``types``, kept until the field changes.

    The list is shared by every caller asking for the same types, and is not to be changed.
    """
    cache = _typed_cache(client, field)
    new = cache.get( types )
    if new is None:
        new = [
            x for x in field.fget( client )
            if of_types( x, types )
        ]
        cache[ types ] = new
    return new

class Grouping(object):
    """Light-weight grouping object based on VRML 97 Group Node

    Attributes of note within Grouping objects:

        children -- list of renderable objects with
            ChildrenSensitiveField implementation that
            sets the parent to sensitive if there is
            a PointingSensor child

    Note that this is a Mix-in class for Node classes
    """
    #: Whether the children of this group are subtrees that come and go while the others stay as they are, as the tiles
    #: of a streamed world do.  A kept walk of the scene (``passes.device.framescene.SceneWalk``) walks such a group's
    #: children one at a time and keeps those it has walked, while nothing inside any of them changes.
    walksByChild = False
    sensitive = field.newField( " sensitive", "SFBool", 0, 0)
    children = ChildrenTypedField( 'children', 1, [])
    def renderedChildren(
        self, types: Any = (nodetypes.Children, nodetypes.Rendering,)
    ) -> list[Any]:
        """List all children which are instances of given types"""
        children: ChildrenTypedField = self.__class__.children
        return children.byType( self, types )
    def inFrustum( self, frustum: Any = None, matrix: Any = None,
                   occlusion: int = 0, mode: Any = None ) -> Any:
        """Check whether this grouping node intersects frustum

        frustum -- the bounding volume frustum with a planes
            attribute which defines the plane equations for
            each active clipping plane
        matrix -- the active OpenGL transformation matrix for
            this node, used to determine the transforms for
            the grouping-node's bounding volumes.  Is calculated
            from current OpenGL state if not provided.
        """
        
        return self.boundingVolume(mode).visible( frustum, matrix, occlusion=occlusion, mode=mode )

    def boundingVolume( self, mode: Any ) -> Any:
        """Calculate the bounding volume for this node

        The bounding volume for a grouping node is
        the union of it's children's nodes, and is
        dependent on the children of the node's
        bounding nodes, as well as the children field
        of the node.
        """
        current = boundingvolume.getCachedVolume( self )
        if current is not None:
            return current
        # need to create a new volume and make it depend
        # on the appropriate fields...
        volumes: list[Any] = []
        dependencies: list[tuple[Any, Optional[str]]] = [(self,'children')]
        unbounded = 0
        for child in self.children:
            try:
                if hasattr(child, 'boundingVolume'):
                    volume = child.boundingVolume(mode)
                    volumes.append( volume )
                    dependencies.append( (volume, None) )
                else:
                    unbounded = 1
                    break
            except boundingvolume.UnboundedObject:
                unbounded = 1
        try:
            volume = boundingvolume.BoundingBox.union( volumes, None )
        except boundingvolume.UnboundedObject:
            unbounded = 1
        if unbounded:
            volume = boundingvolume.UnboundedVolume()
        return boundingvolume.cacheVolume( self, volume, dependencies )
    