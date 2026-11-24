"""Perform python function within MODELVIEW child matrix

XXX Should add versions for perspective and/or texture
    matrices (use a parameterized base function and
    provide top-level convenience functions to call it).
"""
from collections.abc import Callable
from typing import Any

from OpenGLContext.render import compat as render_compat
from OpenGLContext.render.compat import MatrixStack

def doInChildMatrix( function: Callable[..., Any], *args: Any, **named: Any ) -> Any:
    """Do the function in a "child" matrix

    This method allows you to perform the given function
    within a dependent model-view matrix, with stack-
    overflow protected restoration of the model-view matrix
    after completion (regardless of whether an error
    occurs).  The matrix stack is the fixed-function one,
    which only the compatibility profile has.
    """
    compat = render_compat.current()
    compat.matrix_mode( MatrixStack.MODELVIEW )
    # A full stack saves the matrix in the token, and pop_matrix reloads it.
    token = compat.push_matrix()
    try:
        return function( *args, **named )
    finally:
        compat.matrix_mode( MatrixStack.MODELVIEW )
        compat.pop_matrix( token )
