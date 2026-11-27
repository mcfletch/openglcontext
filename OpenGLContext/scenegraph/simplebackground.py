"""Solid-color background node"""
from typing import Any

from vrml import field, node
from vrml.vrml97 import nodetypes
from vrml.x3d import binding
from OpenGLContext.scenegraph import bindable

from OpenGLContext.render import targets as render_targets
from OpenGLContext.passes import tonemapping

class SimpleBackground(binding.Bindable, nodetypes.Background, nodetypes.Children, node.Node ):
    """Solid-color Background node

    This Background node provides the simplest rendering
    algorithm, merely clearing the color buffer to the node's
    "color" value.

    It also clears the depth buffer.

    Attributes of note within the Box object:

        color -- r,g,b giving the clear color
        set_bind, isBound, bindTime -- X3D's binding (:mod:`vrml.x3d.binding`):
            the background on top of its scene's stack is the one drawn

    See:
        :func:`OpenGLContext.render.targets.clear`
    """
    color = field.newField( 'color', 'SFColor', 1, [0.0, 0.0, 0.0])
    bound = bindable.bound_field()
    def Render (self, mode: Any = None, clear: bool = True) -> None:
        # should only do this on visible passes...
        if mode.passCount == 0:
            if binding.bound(self) is self and clear:
                r,g,b = self.color
                display = tonemapping.frame_display(mode)
                if display.hdr:
                    r, g, b = (float(v) for v in tonemapping.displayed_to_hdr((r, g, b), display))
                render_targets.clear(color=(r, g, b, 1.0), depth=1.0)