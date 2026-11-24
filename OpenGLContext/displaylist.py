"""Holder for a single display-list (legacy OpenGL 1.x API)"""
from typing import Optional
from OpenGLContext import contextresources
from OpenGLContext.render import compat as render_compat

#: Every display list's name, by the context that made it: a collected
#: holder's list is deleted the next time that context makes a list, and a
#: context that is torn down takes its lists with it.
_LISTS = contextresources.ContextNames(
    '_contextLists', lambda name: render_compat.current().delete_list(name))


class DisplayList( object ):
    """Holder for an OpenGL compiled display list

    This object holds onto a display list until the object is collected.  It
    provides start and end methods for the list-definition phase and a default
    call method for execution.

    The list is a name in the context current when the holder is made, and is
    deleted there: once the holder is collected, the next time that context
    makes a list, or when the context is torn down.

    Displaylists are deprecated functionality, you shouldn't use them in new
    code, as they will generally be far slower than using Shaders and array
    based datatypes.
    """
    __slots__ = ('list', '_compat', '_contextLists', '__weakref__')

    #: The list's GL name, or None once it has been released.
    list: Optional[int]

    def __init__( self ) -> None:
        """Initialize the display list

        ``RuntimeError`` where the context has no display lists to give.
        """
        lists = _LISTS.entries(self)
        self._compat = render_compat.current()
        self.list = self._compat.create_list()
        if lists is not None:
            lists['list'] = self.list
    def start( self, execute: bool = False ) -> None:
        """Start defining the display-list

        What is drawn until :meth:`end` is recorded, and drawn as well where
        ``execute`` is true.
        """
        if self.list is None:
            raise RuntimeError( """Display list has already been released""" )
        self._compat.begin_list( self.list, execute )
    def end( self ) -> None:
        """Finish defining the display-list"""
        self._compat.end_list()
    def __call__( self ) -> None:
        """Call (execute) the display-list"""
        if self.list is None:
            raise RuntimeError( """Display list has already been released""" )
        self._compat.call_list( self.list )
