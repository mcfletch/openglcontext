"""Appearance node based on VRML 97 model"""
from typing import Any

from vrml.x3d import xite
import numpy
from OpenGLContext.arrays import array 
from OpenGLContext.render import compat as render_compat
from OpenGLContext.render import resources
from OpenGLContext.render.compat import MatrixStack, TextureFunction
from OpenGLContext.render.device import TextureKind
from OpenGLContext.scenegraph import polygonsort
from OpenGLContext.scenegraph.texturelayers import drawn_singly, transform_matrix


#: The token ``render`` hands back for a material's own base colour map, which
#: ``renderPost`` unbinds.
_MATERIAL_TEXTURE = object()
#: The token ``render`` hands back for a texture matrix it loaded itself, which
#: ``renderPost`` puts back to the identity.
_TEXTURE_MATRIX = object()


def _load_texture_matrix(transform: Any, mode: Any = None) -> Any:
    """Load the fixed-function texture matrix from an X3D transform node with no
    ``render`` of its own: a MultiTextureTransform's first entry,
    TextureTransform3D, TextureTransformMatrix3D"""
    entries = getattr(transform, 'textureTransform', None)
    if entries is not None:
        transform = next((entry for entry in entries if entry), None)
    rows = numpy.identity(4, dtype='f')
    rows[:3] = transform_matrix(transform)
    compat = render_compat.of_mode(mode)
    compat.matrix_mode(MatrixStack.TEXTURE)
    # GL reads the matrix a column at a time; these rows multiply a column.
    compat.load_matrix(numpy.ascontiguousarray(rows.T))
    compat.matrix_mode(MatrixStack.MODELVIEW)
    return _TEXTURE_MATRIX


class Appearance(xite.Appearance):
    """Specifies visual properties for geometry

    The appearance node specifies a set of appearance properties
    to be applied to some number of geometry objects. The Appearance
    node should be managed by a surrounding Shape node which binds
    the Appearance to the appropriate geometry.  Note that multiple
    Shape nodes are likely to use the same Appearance node.

    There are three attributes of note within the appearance object:

        material -- Material node specifying rendering properties
            for the surface that affect the lighting model and
            transparency of the object.  If None, an un-lit material
            (emissive color == 1.0) is used by default.
            
        texture -- (Image)Texture node specifying a 2-D texture
            to apply to the geometry.  If None, no texture is applied.

        textureTransform -- Apply a 2-D transform to texture
            coordinates before texturing.

    Reference:
        http://www.web3d.org/x3d/specifications/vrml/ISO-IEC-14772-IS-VRML97WithAmendment1/part1/nodesRef.html#Appearance
    """
    @property
    def bringsProgram(self) -> bool:
        """Whether the appearance lists X3D shaders, one of which may draw its shape"""
        return bool(self.shaders)

    def drawProgram(self, mode: Any, shape: Any) -> Any:
        """The first of `shaders` that runs, bound for `shape`; None where none does

        See :func:`OpenGLContext.scenegraph.x3dshaders.draw_program`.
        """
        from OpenGLContext.scenegraph import x3dshaders  # noqa: PLC0415 imports the passes
        return x3dshaders.draw_program(self, mode, shape)

    def releaseProgram(self, drawn: Any, mode: Any) -> None:
        """Undo what :meth:`drawProgram` bound for its shape"""
        drawn.end()

    def render (self, mode: Any = None) -> tuple[Any, ...]:
        """Render Appearance, return (lit, textured, alpha, textureToken)

        Renders the appearance node, returning 3 status flags
        and a token which can be used to disable any enabled
        textures.
        
        Should only be called during visible rendering runs
        """
        if self.material:
            lit = 1
            alpha = self.material.render (mode=mode)
        else:
            lit = 0
            alpha = 1
            render_compat.of_mode(mode).set_color( 1,1,1)
        textureToken = None
        if self.texture:
            textured = 1
            if self.texture.render( lit=lit, mode=mode ):
                if alpha==1.0:
                    alpha = .5
            if self.textureTransform:
                # only need this if we are textured
                render = getattr(self.textureTransform, 'render', None)
                textureToken = (render(mode=mode) if render is not None
                                else _load_texture_matrix(self.textureTransform, mode))
        else:
            textured = 0
            # A glTF material carries its base colour map itself rather than
            # in ``texture``; it modulates the lit colour, as in the shaders.
            legacy = getattr(self.material, 'legacyTexture', None)
            texture = legacy(mode) if legacy is not None else None
            if texture is not None:
                resources.set_fixed_function_texturing(TextureKind.TEXTURE_2D, True)
                resources.bind_texture(TextureKind.TEXTURE_2D, texture.texture)
                render_compat.of_mode(mode).set_texture_function(TextureFunction.MODULATE)
                textured = 1
                textureToken = _MATERIAL_TEXTURE
        return lit, textured, alpha, textureToken
    def renderPost( self, textureToken: Any = None, mode: Any = None ) -> None:
        """Cleanup after rendering of this node has completed"""
        if self.texture:
            if textureToken is _TEXTURE_MATRIX:
                compat = render_compat.of_mode(mode)
                compat.matrix_mode(MatrixStack.TEXTURE)
                compat.load_identity()
                compat.matrix_mode(MatrixStack.MODELVIEW)
            elif self.textureTransform:
                self.textureTransform.renderPost(textureToken,mode=mode)
            self.texture.renderPost(mode=mode)
        elif textureToken is _MATERIAL_TEXTURE:
            resources.bind_texture(TextureKind.TEXTURE_2D, 0)
            resources.set_fixed_function_texturing(TextureKind.TEXTURE_2D, False)

    def sortKey( self, mode: Any, matrix: Any ) -> tuple[Any, ...]:
        """Produce the sorting key for this shape's appearance/shaders/etc
        
        key is:
            (
                (not transparent), # opaque first, then transparent...
                distance, # front-to-back for opaque, back-to-front for transparent
                'legacy', 
                textures, # (grouping)
                material-params # (grouping)
            )
        """
        # TODO: this is now pretty expensive, should cache it...
        # The alpha mode decides: only BLEND blends. OPAQUE ignores any alpha,
        # MASK is opaque with a shader discard, and AUTO blends a transparent
        # material or a texture with alpha. Transmissive glass stays opaque
        # here; the transmission pass draws it (see appearance_alpha).
        from OpenGLContext.scenegraph.physicalmaterial import appearance_alpha
        # A BlendMode blends whatever the alpha mode says (X_ITE's reading).
        transparent = appearance_alpha(self)[0] == 'BLEND' or bool(self.blendMode)
        materialParams = None
        textureToken = []
        # A texture the pass draws is asked for as it is drawn, not as it is sorted
        if not transparent and self.texture and not drawn_singly( self.texture ):
            tex = self.texture.cached( mode )
            if tex:
                textureToken = [tex.texture]
        return (
            transparent, textureToken,
            materialParams
        )
    