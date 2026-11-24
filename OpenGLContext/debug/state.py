"""Store and report differences in OpenGL engine state

The idea of this module is to allow you to watch for
unexpected changes across complex code hierarchies.

It is particularly useful if you have a single pass
of your renderer operating correctly, but all
subsequent passes fail.  Instantiating a State
object on the first pass, then using its diff
method on a State instantiated during the second
pass will return a dictionary with the changed
OpenGL state values mapped to the original and
new values.

Usage example::

    s = state.State ()
    if self.context.lastState:
        print( self.context.lastState.diff( s ) )
    self.context.lastState = s

What is captured is the state the desktop GL backend's tables name
(:mod:`OpenGLContext.backends.gl.statereport`), which is fixed-function state: a
core-profile context answers none of it, and an OpenGL ES backend raises
:class:`~OpenGLContext.render.device.DeviceUnavailable`.
"""
from typing import Any

from OpenGLContext.render import backend as render_backend


def _differs( old: Any, new: Any ) -> bool:
    """Whether two captured values differ

    A `glGet` answers an array for the multi-valued state -- the clear colour,
    the viewport -- and comparing two of those with `!=` yields an array of
    per-element answers rather than one truth value.
    """
    if hasattr( old, 'tobytes' ) and hasattr( new, 'tobytes' ):
        return bool( old.shape != new.shape or old.tobytes() != new.tobytes() )
    return bool( old != new )


class State( dict ):
    """Object for holding a current OpenGL state"""
    def __init__( self ) -> None:
        super( State, self).__init__( render_backend.current_gl().read_state() )
    def diff( self, other: dict[str, Any] ) -> dict[str, tuple[Any, Any]]:
        """Create a difference-state from other (assume other is earlier)

        Returns dict of {state-name:(old,new)}
        """
        diffs = {}
        for lkey,lvalue in self.items():
            if _differs( other[lkey], lvalue ):
                diffs[lkey] = (other[lkey],lvalue)
        return diffs
