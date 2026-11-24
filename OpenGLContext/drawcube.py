"""Low level testing function (draw a cube) (legacy)

This module provides a simple function for drawing
a cube.  It is used by various modules for low level
testing purposes (i.e. in module-level rather than
system level tests).

This version was taken from the NeHe tutorials,
to replace the original which did not include
texture coordinate information.
"""
from collections.abc import Callable
from typing import Any, Optional

from OpenGLContext.arrays import array
from OpenGLContext.render import compat as render_compat
from OpenGLContext.render import resources
from OpenGLContext.render.compat import ArrayKind, Primitive
from OpenGLContext.scenegraph import box

#: The drawing function, built on the first call to suit what the driver offers.
VBO: Optional[Callable[[], None]] = None

def drawCube() -> None:
    """Draw a cube 2,2,2 units centered around the origin"""
    # draw six faces of a cube
    global VBO 
    if VBO is None:
        compat = render_compat.current()
        if resources.array_buffers_available():
            data: Any = resources.array_buffer( array( list(box.yieldVertices( (2,2,2) )), 'f') )
            def draw() -> None:
                data.bind()
                try:
                    compat.push_client_attributes()
                    try:
                        # The arrays are client state: set_array enables each
                        # array it points, so the draw that follows reads these
                        # and not whatever was enabled before it.
                        compat.set_array( ArrayKind.VERTEX, data+20, 3, 32 )
                        compat.set_array( ArrayKind.NORMAL, data+8, None, 32 )
                        compat.set_array( ArrayKind.TEXCOORD, data, 2, 32 )
                        compat.draw_arrays( Primitive.TRIANGLES, 0, 36 )
                    finally:
                        compat.pop_client_attributes()
                finally:
                    data.unbind()
            VBO = draw 
        else:
            interleaved = array( list(box.yieldVertices( (2,2,2) )), 'f')
            def draw() -> None:
                # No unbind to pair with: this path holds a plain array rather
                # than a buffer object, and nothing was bound to release.
                compat.push_client_attributes()
                try:
                    # interleaved arrays is not 3.1 compatible,
                    # but this is the old-code path...
                    compat.interleaved_arrays( 'T2F_N3F_V3F', interleaved )
                    compat.draw_arrays( Primitive.TRIANGLES, 0, 36 )
                finally:
                    compat.pop_client_attributes()
            VBO = draw
    VBO()
