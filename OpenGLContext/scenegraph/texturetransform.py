"""VRML97-style TextureTransform node"""
from typing import Any, Optional

from vrml.vrml97 import basenodes

from OpenGLContext.render import compat as render_compat
from OpenGLContext.render.compat import MatrixStack

from OpenGLContext.arrays import array, any, allclose
from math import pi
RADTODEG = 180/pi
NULLSCALE = array([1,1],'d')

class TextureTransform(basenodes.TextureTransform):
    """Texture-transformation node based on the VRML node

    A texture transform should be applied within a block
    that switches to texture-transform mode first, applies
    the change, then switches back.  You should then pop
    the texture-transform stack when you're done.

    http://www.web3d.org/x3d/specifications/vrml/ISO-IEC-14772-IS-VRML97WithAmendment1/part1/nodesRef.html#TextureTransform
    """
    def transform( self, mode: Any = None, translate: int = 1,
                   scale: int = 1, rotate: int = 1 ) -> None:
        """Multiply the current matrix by X3D's Tc' = -C x S x R x C x T x Tc

        The matrix is the one :func:`texturemapping.texture_transform_matrix`
        gives the shader passes.
        """
        compat = render_compat.of_mode(mode)
        centred = (rotate or scale) and any(self.center)
        if centred:
            cx,cy = self.center
            compat.translate(-cx,-cy,0)
        if scale and not allclose(self.scale, NULLSCALE):
            sx,sy = self.scale
            compat.scale( sx,sy,1.0 )
        if rotate and self.rotation:
            compat.rotate( self.rotation * RADTODEG, 0,0,1)
        if centred:
            compat.translate( cx,cy,0)
        if translate and any(self.translation):
            x,y = self.translation
            compat.translate(x,y,0)
    def render(
        self,
        mode: Any = None, # the renderpass object
    ) -> Optional[Any]:
        """Render the texture transform

        returns None or the matrix to be restored
        after rendering
        """
        compat = render_compat.of_mode(mode)
        compat.matrix_mode( MatrixStack.TEXTURE )
        try:
            # A full stack answers the matrix to reload instead of a pop.
            token = compat.push_matrix()
            self.transform( mode )
            return token
        finally:
            compat.matrix_mode( MatrixStack.MODELVIEW )
    def renderPost( self, token: Any, mode: Any = None ) -> None:
        """Restore the texture-transform matrix"""
        compat = render_compat.of_mode(mode)
        compat.matrix_mode( MatrixStack.TEXTURE )
        try:
            compat.pop_matrix( token )
        finally:
            compat.matrix_mode( MatrixStack.MODELVIEW )
