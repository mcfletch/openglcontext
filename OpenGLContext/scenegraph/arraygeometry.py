"""Vertex-array-based geometry node for faces, lines and points"""
from typing import Any

from ..arrays import *
from . import polygonsort
from .. import triangleutilities
from .winding import apply_winding_cull
from ..render import compat as render_compat
from ..render import resources
from ..render.compat import ArrayKind, Feature, MaterialComponent, Primitive
import logging


log = logging.getLogger( __name__ )

FORCE_CONTIGUOUS = 1


class ArrayGeometry(object):
    """Vertex-array-based geometry node for faces, lines and points

    The ArrayGeometry class allows for rendering various
    types of geometry using the vertex-array extensions of
    OpenGL 1.1 and above.
    
    The ArrayGeometry is a non-node-object used by the
    IndexedFaceSet for rendering an array of triangle
    vertices.  Originally it also handled the PointSet
    and IndexedLineSet.  The ArrayGeometry object is
    cached using the cache module, and regenerated if
    the holding object changes field values or is
    deleted.
    """
    def __init__ (
        self,
        vertexArray: Any,# array of vertex coordinates to draw
        colorArray: Any = None, # optional array of vertex colors
        normalArray: Any = None, # optional array of normals
        textureCoordinateArray: Any = None, # optional array of texture coordinates
        objectType: int = Primitive.TRIANGLES.value, # type of primitive: a render.compat.Primitive or its number
        startIndex: int = 0, # the index from which to draw, see glDrawArrays
        count: int = -1, # by default, render the whole array (len(vertexArray)), see glDrawArrays
        ccw: int = 1, # determines winding direction
        solid: int = 1, # whether backspace culling may be enabled
        tangentArray: Any = None, # optional (x, y, z, w) tangents, for a normal map
        vertexAttributes: Any = (), # (name, one row a vertex, locations) a shader reads by name
    ) -> None:
        """Initialize the ArrayGeometry

        vertexArray -- array of vertex coordinates to draw
        colorArray = None -- optional array of vertex colors
        normalArray = None -- optional array of normals
        textureCoordinateArray = None -- optional array of
            texture coordinates
        objectType = Primitive.TRIANGLES -- type of primitive, a
            :class:`~OpenGLContext.render.compat.Primitive` or its number
            (glTF's mode numbers: 0 points, 1 lines, 2 line loop, 3 line
            strip, 4 triangles, 5 triangle strip, 6 triangle fan, 7 quads,
            8 quad strip, 9 polygon), though few of those save points,
            lines and triangles have actually been tested.  Only triangles
            is currently used.
        startIndex = 0 -- the index of the first vertex to draw
        count = -1 -- by default, render the whole array
            (len(vertexArray))
        ccw = 1 -- determines winding direction
        solid = 1 -- whether backspace culling should be enabled
        tangentArray = None -- optional tangents, xyz and the bitangent's
            sign, which a material's normal map is read along; the shader
            path only
        vertexAttributes = () -- X3D's `attrib` vertex attributes, as
            (name, one row a vertex, locations it takes), for a shader that
            reads them by name; the shader path only
        """
        log.debug( 'New array geometry node' )
        if FORCE_CONTIGUOUS:
            if vertexArray is not None and len(vertexArray):
                vertexArray = ascontiguousarray( vertexArray )
            if colorArray  is not None and len(colorArray):
                colorArray = ascontiguousarray( colorArray )
            if normalArray is not None and len(normalArray):
                normalArray = ascontiguousarray( normalArray )
            if textureCoordinateArray is not None and len(textureCoordinateArray):
                textureCoordinateArray = ascontiguousarray( textureCoordinateArray )
        # How many components each vertex has in each array. Read from the
        # arrays while they are still arrays: the pointer calls below need it,
        # and a buffer object no longer carries the shape it was built from.
        self.componentCounts = tuple(
            (a.shape[-1] if a is not None and len(a) else 0)
            for a in (vertexArray, colorArray, normalArray, textureCoordinateArray)
        )
        if resources.array_buffers_available():
            log.debug( "VBO implementation available" )
            if vertexArray is not None and len(vertexArray):
                vertexArray = resources.array_buffer( vertexArray )
            if colorArray is not None and len(colorArray):
                colorArray = resources.array_buffer( colorArray )
            if normalArray is not None and len(normalArray):
                normalArray = resources.array_buffer( normalArray )
            if textureCoordinateArray is not None and len(textureCoordinateArray):
                textureCoordinateArray = resources.array_buffer( textureCoordinateArray )
            if tangentArray is not None and len(tangentArray):
                tangentArray = resources.array_buffer( ascontiguousarray( tangentArray, 'f' ) )
        from .geometryarrays import NamedArray
        self.named = tuple(
            NamedArray(name, resources.array_buffer(ascontiguousarray(values, 'f')), values.shape[1], locations)
            for name, values, locations in vertexAttributes)
        if count < 0:
            count = len (vertexArray)
        self.vertices = vertexArray
        self.colours = colorArray
        self.normals = normalArray
        self.textures = textureCoordinateArray
        self.tangents = tangentArray
        self.arguments = (objectType.value if isinstance(objectType, Primitive) else objectType, startIndex,count)
        log.debug( '  array geometry: %s, %s', self.arguments, len(self.vertices) )
        self.ccw = bool(ccw)
        self.solid = solid
    def callBound( self, function: Any, array: Any ) -> Any:
        """Call ``function(array)`` with the array bound if it is a buffer object"""
        if hasattr( array, 'bind' ):
            array.bind()
            try:
                return function(array)
            finally:
                array.unbind()
        else:
            return function(array)
    def render (
            self,
            visible: int = 1, # can skip normals and textures if not
            lit: int = 1, # can skip normals if not
            textured: int = 1, # can skip textureCoordinates if not
            transparent: int = 0, # need to sort triangle geometry...
            mode: Any = None, # the renderpass object for which we compile
        ) -> int:
        """Render the ArrayGeometry object

        called by IndexedFaceSet.render to do the actual
        rendering of the node.
        """
        if not len(self.vertices):
            return 1 # we are already finished

        # Check for shader mode
        if getattr(mode, 'shader_mode', False):
            return int(self._render_shader(mode))

        # Legacy rendering path
        # glNormalPointer takes no size: a normal is always three components.
        vertexSize, colourSize, _normalSize, textureSize = self.componentCounts
        compat = render_compat.of_mode(mode)
        compat.push_client_attributes()
        compat.push_attributes()
        try:
            self.callBound(
                lambda a: compat.set_array( ArrayKind.VERTEX, a, vertexSize ),
                self.vertices,
            )
            if visible and self.colours is not None:
                # make the color field alter the diffuse color, should instead be aware of current material/lighting...
                compat.color_material( MaterialComponent.DIFFUSE )
                compat.enable( Feature.COLOR_MATERIAL )
                self.callBound(
                    lambda a: compat.set_array( ArrayKind.COLOR, a, colourSize ),
                    self.colours,
                )
            if lit and self.normals is not None:
                self.callBound(
                    lambda a: compat.set_array( ArrayKind.NORMAL, a ),
                    self.normals,
                )
            else:
                compat.disable( Feature.LIGHTING )

            if visible and textured and self.textures is not None:
                self.callBound(
                    lambda a: compat.set_array( ArrayKind.TEXCOORD, a, textureSize ),
                    self.textures,
                )
            apply_winding_cull( mode, self.ccw, bool(self.solid) )
            # do the actual rendering
            if visible and transparent:
                self.drawTransparent( mode = mode )
            else:
                self.draw( mode )
            # cleanup the environment
        finally:
            compat.pop_attributes()
            compat.pop_client_attributes()
        return 1

    def _render_shader(self, mode: Any) -> Any:
        """Render using shader pipeline with separate attribute arrays.

        The colours, where there are any, replace the material's diffuse
        colour; the shader is told so for this draw, as it is for every mesh.
        """
        from OpenGLContext.scenegraph.geometryarrays import (
            GeometryArrays, VertexArray, render_geometry,
        )

        objectType, startIndex, count = self.arguments
        colours = None
        if self.colours is not None and len(self.colours):
            colours = VertexArray(self.colours, self.componentCounts[1])
        set_vertex_color = getattr(getattr(mode, 'shader_program', None),
                                   'set_vertex_color', None)
        if set_vertex_color is not None and not getattr(mode, 'shadow_pass', False):
            set_vertex_color(colours is not None)
        return render_geometry(mode, GeometryArrays.separate(
            count=count,
            draw_mode=objectType,
            positions=self.vertices,
            normals=self.normals,
            texcoords=self.textures,
            tangents=self.tangents,
            colors=colours,
            named=self.named,
        ), owner=self, where='ArrayGeometry', ccw=self.ccw,
            solid=bool(self.solid))
    def draw( self, mode: Any = None ) -> None:
        """Does the actual rendering after the arrays are set up: one draw of the arguments from the arrays"""
        objectType, startIndex, count = self.arguments
        render_compat.of_mode(mode).draw_arrays( Primitive.of(objectType), startIndex, count )
    def drawTransparent( self, mode: Any ) -> None:
        """Same as draw, but called when a transparent render is required

        This uses triangleutilities and polygonsort to render
        the polygons in view-depth-sorted order (back to front).

        It does not provide for automatically tesselating
        intersecting transparent polygons, so there will
        be potential rendering artifacts.
        """
        if not hasattr( self, 'centers'):
            self.centers = triangleutilities.centers( self.vertices )
        indices = polygonsort.indices(
            polygonsort.distances(
                self.centers, 
                modelView = mode.getModelView(),
                projection = mode.getProjection(),
                viewport = mode.getViewport(),
            )
        ).astype( 'I' )
        objectType = self.arguments[0]
        assert Primitive.of(objectType) is Primitive.TRIANGLES, """Only triangles are sortable, a non-triangle mesh was told to be transparent!"""
        render_compat.of_mode(mode).draw_elements( Primitive.TRIANGLES, indices )

