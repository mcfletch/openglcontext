"""VRML97-like Text node"""
from __future__ import annotations

import contextlib
from collections.abc import Iterator
from typing import Any

import numpy

from vrml.vrml97 import basenodes
from OpenGLContext import lighting
from OpenGLContext.passes.drawingsize import output_viewport
from OpenGLContext.render import compat as render_compat
from OpenGLContext.scenegraph.text import fontprovider
from vrml import cache
from vrml import protofunctions

# Imported to register their providers: Pillow's texture text, and the
# pre-drawn bitmap atlas
from OpenGLContext.scenegraph.text import pillowfont  # noqa: F401 registers the texture provider
try:
    from OpenGLContext.scenegraph.text import shaderfont
except ImportError:
    pass  # Font atlas not available

class Text( basenodes.Text ):
    """VRML97-like Text node for displaying text

    Note that the OpenGLContext Text node provides a number
    of enhancements to the VRML97 text node, the most
    pronounced of which is the ability to specify different
    "geometry formats" as attributes of the fontStyle node.

    Each text node acquires a pointer to a "font" object from
    an appropriate fontprovider, as determined by the
    fontprovider.FontProvider class's getProviderFont method.

    XXX Do not currently support right-to-left fonts
    XXX Do not currently support vertically-ordered fonts
    """
    #: Text is drawn with anti-aliased edges, so its shape is blended
    #: (:meth:`OpenGLContext.scenegraph.shape.Shape.sortKey`).
    softEdges = True
    #: Text draws with its own program and blend state, so it is blended in
    #: order rather than weighted (:meth:`OpenGLContext.scenegraph.shape.Shape.drawsWeighted`).
    blendsInOrder = True

    def effectiveFontStyle( self ) -> Any:
        """The FontStyle the text is drawn with: its own; else, in a VRML97 or
        X3D document, one with FontStyle's defaults (family SERIF); else
        None, the engine's default face"""
        if self.fontStyle:
            return self.fontStyle
        if lighting.in_document( self ):
            return _document_style()
        return None

    def render(
        self,
        visible: int = 1, # can skip normals and textures if not
        lit: int = 1, # can skip normals if not
        textured: int = 1, # can skip textureCoordinates if not
        mode: Any = None, # the renderpass object
        transparent: int = 0, # drawn in the blended pass, as text is
    ) -> Any:
        """Render a text-node

        Depending on the geometry format of the text,
        the resulting text may be bitmaps blitted directly
        to the screen, polygonal text rendered in 3-D,
        or line-set text outlines rendered in 3-D.
        """
        dataSet = mode.context.cache.getData(self)
        if not dataSet:
            dataSet = self.compile( mode=mode )
        provider, font, lines = dataSet
        if not ( provider and font and lines ):
            return 0
        style = self.effectiveFontStyle()
        if getattr( style, 'screen', False ):
            with screen_space( mode ):
                return font.render( lines, fontStyle=style, mode=mode )
        return font.render( lines, fontStyle=style, mode=mode )
    def ownDraw( self, shape: Any, mode: Any, draw: Any ) -> Any:
        """What the lit pass draws this text from, for `shape` with the record `draw`; None where it draws the text through :meth:`render`

        See :mod:`OpenGLContext.passes.textdraw`.
        """
        from OpenGLContext.passes import textdraw  # noqa: PLC0415 the passes import the scenegraph
        return textdraw.text_draw( self, shape, mode, draw )

    def compile( self, mode: Any = None ) -> tuple[Any, Any, Any]:
        """Compile the text node to provider, font, lines-set"""
        value = '\n'.join( self.string )
        ensure = getattr( getattr( mode, 'context', None ), 'ensureFontProviders', None )
        if ensure is not None:
            ensure()
        provider, font = fontprovider.FontProvider.getProviderFont(
            self.effectiveFontStyle(),
            mode=mode
        )
        dataSet: tuple[Any, Any, Any]
        if (not provider) or (not font):
            dataSet = (None,None,None)
        else:
            lines = font.toLines( value, mode=mode )
            dataSet = (provider,font,lines)
        holder = mode.context.cache.holder( self, dataSet )
        holder.depend( self )
        holder.depend( self, 'fontStyle' )
        holder.depend( self, 'string' )
        # A FontLibrary's font arriving, or changing, makes the text again
        from OpenGLContext.scenegraph.text import fontlibrary
        fonts = fontlibrary.document_fonts( self.effectiveFontStyle() or self )
        if fonts is not None:
            holder.depend( fonts, 'generation' )
        if self.fontStyle:
            declared = { field.name for field in protofunctions.getFields( self.fontStyle ) }
            for field in [
                'style','family','size','pointSize','format',
                'quality','renderFront','renderBack','renderSides',
                'thickness'
            ]:
                if field in declared:
                    holder.depend( self.fontStyle, field )
        return dataSet


@contextlib.contextmanager
def screen_space( mode: Any ) -> Iterator[None]:
    """Within the block, `mode` draws in pixels facing the screen at the
    origin of the node it is drawing

    The ScreenFontStyle's coordinates
    (:func:`OpenGLContext.scenegraph.layout.screen_modelview`): the pass's
    modelview and the bound program's (or the fixed-function stack's) are
    those, and are put back as the block ends.
    """
    from OpenGLContext.scenegraph.layout import screen_modelview  # noqa: PLC0415 kept with its use
    held = getattr( mode, 'matrix', None )
    viewport = output_viewport( mode ) if getattr( mode, 'viewport', None ) is not None else None
    projection = getattr( mode, 'projection', None )
    if held is None or viewport is None or projection is None:
        yield
        return
    placed = screen_modelview( held, projection, ( viewport[2], viewport[3] ) )
    shader = getattr( mode, 'shader_program', None ) if getattr( mode, 'shader_mode', False ) else None
    mode.matrix = placed
    _load( mode, shader, placed, projection )
    try:
        yield
    finally:
        mode.matrix = held
        _load( mode, shader, held, projection )


def _load( mode: Any, shader: Any, modelview: Any, projection: Any ) -> None:
    if shader is not None:
        shader.set_matrices( numpy.asarray( modelview, 'f' ), projection )
    else:
        render_compat.of_mode(mode).load_matrix( modelview )


_DOCUMENT_STYLE: list[Any] = []


def _document_style() -> Any:
    """The FontStyle a document's Text without one is drawn with, made once"""
    if not _DOCUMENT_STYLE:
        from OpenGLContext.scenegraph.basenodes import FontStyle  # noqa: PLC0415 basenodes imports this module
        _DOCUMENT_STYLE.append( FontStyle() )
    return _DOCUMENT_STYLE[0]
