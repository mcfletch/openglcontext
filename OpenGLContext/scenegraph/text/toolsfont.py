"""Filled and extruded 3D glyphs from TrueType outlines
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from OpenGLContext.arrays import *
from OpenGLContext.scenegraph import polygontessellator, vertex
from OpenGLContext.scenegraph.vertexsemantics import (
    LOC_NORMAL, LOC_POSITION,
)
from OpenGLContext import contextresources
from OpenGLContext.render import compat as render_compat
from OpenGLContext.render import resources
from OpenGLContext.render.compat import ArrayKind, Feature, Primitive
from OpenGLContext.render.device import BufferUsage, PrimitiveTopology, VertexFormat
from OpenGLContext.scenegraph.text import _toolsfont, font, fontprovider
from OpenGLContext.render import draws
import logging
log = logging.getLogger( __name__ )

#: Each solid font's glyph geometry in each GL context it is drawn in: the
#: buffer holding it and the vertex array reading it, as ``(object, version)``,
#: where the version is the font's :attr:`ToolsSolidFont._shader_version` the
#: buffer was filled from.  A font is shared by every context in the process,
#: and a GL name means something only in the one that made it.
_GLYPH_BUFFERS = contextresources.ContextNames(
    '_shaderGlyphBuffers',
    lambda name: resources.delete_buffers([name]),
    names=lambda entry: (entry[0].id,),
    shared=True,
)
_VERTEX_ARRAYS = contextresources.ContextNames(
    '_shaderVertexArrays',
    lambda name: resources.delete_vertex_arrays([name]),
    names=lambda entry: (entry[0].id,),
)
import numpy as np

if TYPE_CHECKING:
    class _ToolsHost:
        """What ``ToolsFontMixIn`` needs of the ``Font`` beside it.

        The mix-in is always declared before ``font.Font`` in a concrete
        font's bases, so these resolve along the MRO at run time; aliasing
        this to ``object`` keeps that MRO as it was.  ``fontClass`` and
        ``fontProvider`` are what the concrete class and its provider fill in.
        """
        fontClass: type[_toolsfont.Font]
        fontProvider: Any
        fontStyle: Any
        def normalise( self, value: bytes | str ) -> str: ...
        def toLines( self, value: bytes | str, mode: Any = None ) -> list[font.Line]: ...
        def getChar( self, char: str, mode: Any = None ) -> tuple[Any, font.CharacterMetrics]: ...
        def renderGlyph( self, glyph: Any, mode: Any = None ) -> None: ...
else:
    _ToolsHost = object

#: What ``buildShaderGeometry`` hands back: the vertex rows, how many
#: vertices are in them, and how far the pen moves after the glyph.
ShaderGeometry = dict[str, Any]

### Now the OpenGL-specific stuff...
class OutlineGlyph( _toolsfont.Glyph ):
    """Glyph that can render to outlines, contours and control-points"""
    DEBUG_RENDER_CONTOUR_HULLS = 0
    DEBUG_RENDER_CONTROL_POINTS = 0
    def renderOutlines( self, scale: float = 400.0 ) -> None:
        """Simplistic rendering of the compiled outlines
        """
        compat = render_compat.current()
        try:
            ## NOTE: with lighting enabled the line-loop can crash OpenGL when
            ## entered into a display-list!!! Darned if I can see how/why, but
            ## for now, no lighting is allowed!
            compat.disable( Feature.LIGHTING )
            try:
                for contour in self.outlines:
                    compat.set_array( ArrayKind.VERTEX, asarray(contour,'d')/scale, 2, double=True )
                    compat.draw_arrays( Primitive.LINE_LOOP, 0, len(contour) )
            finally:
                compat.enable( Feature.LIGHTING )
        finally:
            compat.disable_arrays( ArrayKind.VERTEX )
    def renderAdvance( self, scale: float = 400.0) -> None:
        """Advance the rendering position by our advance width"""
        render_compat.current().translate( self.width/scale, 0,0 )
    def renderContours(self, scale: float = 400.0) -> None:
        """Render the contour "hulls" which control the outline"""
        positions: list[tuple[float, float, float]] = []
        colours: list[tuple[float, float, float]] = []
        def contourPoint( record: Any ) -> None:
            ((x,y),f) = record
            colours.append( (.3,.5,0) if f else (1,1,0) )
            positions.append( (x/scale, y/scale, 0.0) )
        for contour in self.contours:
            if contour:
                contourPoint( contour[0] )
            for item in contour[1:-1]:
                contourPoint( item )
                contourPoint( item )
            if len(contour) >=2:
                contourPoint( contour[-1] )
        render_compat.current().draw_immediate( Primitive.LINES, positions, colors=colours )
    def renderControlPoints (self, scale: float = 400.0) -> None:
        """Render the contour control points as dots

        The blue channel ramps from 0 at the start of each contour to 1 at its
        end, so the winding order is visible, and red marks the off-curve
        control points.
        """
        positions: list[tuple[float, float, float]] = []
        colours: list[tuple[float, float, float]] = []
        for contour in self.contours:
            if not len(contour):
                continue
            # index runs to len-1, so the ramp stays inside [0, 1)
            delta = 1.0/len(contour)
            for index, ((x,y),f) in enumerate( contour ):
                c = index*delta
                colours.append( (0,0,c) if f else (1,0,c) )
                positions.append( (x/scale, y/scale, 0.0) )
        compat = render_compat.current()
        compat.set_point_size( 4 )
        compat.draw_immediate( Primitive.POINTS, positions, colors=colours )

class SolidGlyph( OutlineGlyph ):
    """Glyph composed of triangle geometry"""
    tess = polygontessellator.PolygonTessellator()
    DEBUG_RENDER_EXTRUSION_NORMALS = 0
    DEBUG_RENDER_OUTLINES = 0
    def renderExtrusion( self, scale: float = 400.0, distance: float = 1.0) -> list[tuple[Any, Any]]:
        """Render the extrusion of the font backward by distance (using GLE)

        This is pretty simple, save that there's no good
        way to specify the normals for the edge properly :( ,
        basically anything we do is going to look weird because
        we can only specify one normal for each vertex on
        the outline.
        """
        compat = render_compat.current()
        ## TTF defines everything in clockwise order, GLE assumes CCW,
        ## so need to reverse the rendering mode...
        compat.set_front_face( True )
        try:
            data = self._calculateExtrusionData( scale )
            for points, normals in data:
                compat.extrude_contour(
                    points, normals,
                    array((0,1,0),'d'), # up
                    array([(0,0,1),(0,0,0),(0,0,-distance),(0,0,-distance-1.0)],'d'), # spine
                )
                if __debug__:
                    if self.DEBUG_RENDER_EXTRUSION_NORMALS:
                        ends = []
                        for ((x,y), (dx,dy)) in zip( points, normals ):
                            ends.append( (x,y) )
                            ends.append( (x+dx,y+dy) )
                        compat.draw_immediate(
                            Primitive.LINES, ends, colors=[(0,1,0),(1,0,0)]*len(points) )
        finally:
            compat.set_front_face( False )
        return data
    def _calculateExtrusionData( self, scale: float = 400.0 ) -> list[tuple[Any, Any]]:
        """Calculate extrusion points + normals for the glyph"""
        def calculateNormal(first: Any, second: Any, third: Any) -> tuple[float, float] | None:
            """Calculate an approximate 2D normal for a 3-point set"""
            (x1,y1) = first
            (x2,y2) = second
            (x3,y3) = third
            x,y = -(y3-y1),(x3-x1)
            l = sqrt(x*x+y*y)
            if l == 0:
                # a null 3-point set, we'll skip this point & normal
                return None
            return x/l,y/l
        result = []
        for contour in self.outlines:
            contour = asarray( contour, 'd' )/scale
            points = []
            clen = len(contour)
            normals = []
            for i in range( clen):
                last = contour[((i-1)+clen)%clen]
                current = contour[i]
                next = contour[((i+1)+clen)%clen]
                normal = calculateNormal(last, current, next)
                if normal:
                    normals.append( normal )
                    points.append( current )
            result.append( (asarray(points,'d'), asarray(normals,'d')) )
        return result

    def renderCap( self, scale: float = 400.0, front: int = 1) -> list[tuple[int, Any]]:
        """The cap is generated with GLU tessellation routines...
        """
        if self.DEBUG_RENDER_CONTOUR_HULLS:
            self.renderContours( scale )
        if self.DEBUG_RENDER_CONTROL_POINTS:
            self.renderControlPoints( scale )
        contours = self._calculateCapData( scale )
        compat = render_compat.current()
        if front:
            compat.set_normal( 0,0,1 )
            compat.set_front_face( False )
        else:
            compat.set_normal( 0,0,-1)
            compat.set_front_face( True )
        try:
            try:
                for type, vertices in contours:
                    compat.set_array( ArrayKind.VERTEX, vertices, 3, double=True )
                    compat.draw_arrays( Primitive.of(type), 0, len(vertices) )
            finally:
                compat.disable_arrays( ArrayKind.VERTEX )
        finally:
            compat.set_front_face( False )
        return contours

    def _calculateCapData(self, scale: float = 400.0 ) -> list[tuple[int, Any]]:
        """Calculate the tessellated data-sets for this glyph"""
        vertices = [
            [vertex.Vertex( point=(x/scale,y/scale,0.0) ) for (x,y) in outline]
            for outline in self.outlines
        ]
        contours = self.tess.tessContours( vertices, forceTriangles=0, normal=(0, 0, 1.0) )
        return [
            (t, asarray([ v.point for v in vertices ],'d'))
            for t, vertices in contours
        ]

    # Shader-compatible geometry building methods
    _shader_geometry_cache = None

    def buildShaderGeometry(self, scale: float = 400.0, thickness: float = 0.0,
                            renderFront: bool = True, renderBack: bool = True,
                            renderSides: bool = True) -> ShaderGeometry:
        """Build the triangles of the glyph for shader rendering, with no GL object.

        Returns a dict with:
            'vertices': an array of rows of a normal(3) and a position(3), or None
            'vertex_count': number of vertices
            'advance': x advance for this glyph
        """
        if not self.outlines or not self.contours:
            return {
                'vertices': None,
                'vertex_count': 0,
                'advance': self.width / scale
            }

        all_vertices = []

        # Build front cap
        if renderFront:
            front_verts = self._buildCapGeometry(scale, front=True, z_offset=0.0)
            all_vertices.extend(front_verts)

        # Build back cap
        if renderBack and thickness > 0.0:
            back_verts = self._buildCapGeometry(scale, front=False, z_offset=-thickness)
            all_vertices.extend(back_verts)

        # Build sides (extrusion)
        if renderSides and thickness > 0.0:
            side_verts = self._buildExtrusionGeometry(scale, thickness)
            all_vertices.extend(side_verts)

        if not all_vertices:
            return {
                'vertices': None,
                'vertex_count': 0,
                'advance': self.width / scale
            }

        # Convert to numpy array: each vertex is [nx, ny, nz, px, py, pz]
        return {
            'vertices': np.array(all_vertices, dtype='f'),
            'vertex_count': len(all_vertices),
            'advance': self.width / scale
        }

    def _buildCapGeometry(self, scale: float, front: bool = True,
                          z_offset: float = 0.0) -> list[list[float]]:
        """Build triangle geometry for front or back cap.

        Returns list of [nx, ny, nz, px, py, pz] vertex data.
        """
        vertices = [
            [vertex.Vertex(point=(x/scale, y/scale, z_offset)) for (x, y) in outline]
            for outline in self.outlines
        ]
        contours = self.tess.tessContours(
            vertices, forceTriangles=True, normal=(0, 0, 1.0 if front else -1.0))

        normal = [0.0, 0.0, 1.0] if front else [0.0, 0.0, -1.0]
        result = []

        for v in contours:
            px, py, pz = v.point
            result.append([normal[0], normal[1], normal[2], px, py, pz])

        return result

    def _buildExtrusionGeometry(self, scale: float, thickness: float) -> list[list[float]]:
        """Build triangle geometry for glyph sides (extrusion).

        Creates quad strips along each contour from z=0 to z=-thickness,
        converted to triangles.

        Returns list of [nx, ny, nz, px, py, pz] vertex data.
        """
        result = []
        extrusion_data = self._calculateExtrusionData(scale)

        for points, normals in extrusion_data:
            n_points = len(points)
            if n_points < 2:
                continue

            # Create quad strip along the contour
            for i in range(n_points):
                next_i = (i + 1) % n_points

                # Current and next positions
                p0 = points[i]
                p1 = points[next_i]

                # Normals (2D, extend to 3D with z=0)
                n0 = normals[i]
                n1 = normals[next_i]

                # Four corners of the quad:
                # v0: p0 at z=0
                # v1: p1 at z=0
                # v2: p0 at z=-thickness
                # v3: p1 at z=-thickness

                v0 = [p0[0], p0[1], 0.0]
                v1 = [p1[0], p1[1], 0.0]
                v2 = [p0[0], p0[1], -thickness]
                v3 = [p1[0], p1[1], -thickness]

                n0_3d = [n0[0], n0[1], 0.0]
                n1_3d = [n1[0], n1[1], 0.0]

                # The contour normal is the tangent turned a quarter-turn, so
                # v0 -> v1 -> v2 is the order that winds towards it.
                # Triangle 1: v0, v1, v2 (CCW from outside)
                result.append([n0_3d[0], n0_3d[1], n0_3d[2], v0[0], v0[1], v0[2]])
                result.append([n1_3d[0], n1_3d[1], n1_3d[2], v1[0], v1[1], v1[2]])
                result.append([n0_3d[0], n0_3d[1], n0_3d[2], v2[0], v2[1], v2[2]])

                # Triangle 2: v1, v3, v2 (CCW from outside)
                result.append([n1_3d[0], n1_3d[1], n1_3d[2], v1[0], v1[1], v1[2]])
                result.append([n1_3d[0], n1_3d[1], n1_3d[2], v3[0], v3[1], v3[2]])
                result.append([n0_3d[0], n0_3d[1], n0_3d[2], v2[0], v2[1], v2[2]])

        return result


class _SolidFont(_toolsfont.Font):
    """Solid-Glyph specialisation of a fonttools-based font"""
    defaultGlyphClass = SolidGlyph
class _OutlineFont(_toolsfont.Font):
    """Outline-Glyph specialisation of a fonttools-based font"""
    defaultGlyphClass = OutlineGlyph

class ToolsFontMixIn( _ToolsHost ):
    """Mixin providing ToolsFont common operations"""
    scale = None
    def __init__(
        self,
        fontStyle: Any = None,
        font: str | None = None,
    ) -> None:
        """Initialise the 3D-font object

        fontStyle -- fontStyle node for this font, normally
            should be a FontStyle3D node to provide extra
            information regarding extrusion, capping and the
            like.  Otherwise uses defaults for just about
            everything.
        """
        self.fontStyle = fontStyle or None
        if font is None:
            font,weight,italics = self.fontProvider.match( fontStyle )
        quality = 3
        if fontStyle and hasattr( fontStyle, 'quality' ):
            quality = fontStyle.quality
        self.font = self.fontClass( font, quality = quality )
    def toLines( self, value: bytes | str, mode: Any = None ) -> list[font.Line]:
        """Convert value to a set of expanded lines

        Overridden to do entire compilation of the string
        in one go instead of having each line open the file
        for each character it finds is missing from the cache.
        """
        self.font.ensureGlyphs(
            self.normalise( value).replace('\n','').replace('\t',''),
        )
        return super( ToolsFontMixIn, self ).toLines( value, mode )
        
    def getScale( self ) -> float:
        """Calculate scaling from font units to fontStyle size"""
        if not self.scale:
            height = self.font.charHeight
            if self.fontStyle and hasattr( self.fontStyle, 'size'):
                target = self.fontStyle.size
            else:
                target = 1.0
            self.scale = float(height)/target
        return float( self.scale )
    def lists( self, value: str, mode: Any = None ) -> list[int]:
        """Get a sequence of display-list integers for value

        Basically, this does a bit of trickery to do
        as-required compilation of display-lists, so
        that only those characters actually required
        by the displayed text are compiled.

        NOTE: Must be called from within the rendering
        thread and within the rendering pass!
        """
        if __debug__:
            log.info( """lists %s(%s)""", self, repr(value))
        lists = []
        for char in value:
            list, metrics = self.getChar( char, mode=mode )
            if list is not None:
                lists.append( list )
        if __debug__:
            log.info( """lists %s(%s)->%s""", self, repr(value), lists)
        return lists
    def lineHeight(self, mode: Any = None ) -> float:
        """The distance between baselines before spacing: the fontStyle's
        size, as VRML97 and X3D give it, whatever line gap the font keeps"""
        return float( self.font.charHeight/self.getScale() )

    def createChar( self, char: str, mode: Any = None ) -> tuple[Any, font.CharacterMetrics]:
        """Create the single-character display list and metrics

        In shader mode there is no display list: the glyph is drawn from a
        vertex buffer, and display lists do not exist in a core profile.  The
        metrics are still wanted, since they are what a line is measured and
        justified by.
        """
        glyph = self.font.getGlyph( char )
        if glyph:
            metrics = font.CharacterMetrics(
                char,
                glyph.width/self.getScale(),
                glyph.height/self.getScale(),
            )
            if getattr( mode, 'shader_mode', False ):
                return None, metrics
            compat = render_compat.of_mode( mode )
            list = compat.create_list()
            compat.begin_list( list )
            try:
                try:
                    if glyph.outlines and glyph.contours:
                        self.renderGlyph( glyph, mode=mode )
                    else:
                        glyph.renderAdvance( self.getScale())
                except Exception:
                    compat.delete_list( list )
                    raise
            finally:
                compat.end_list()
            return list, metrics
        else:
            # nothing in the file for this character; it takes up no room
            return None, font.CharacterMetrics( char, 0, 0 )

class ToolsSolidFont( ToolsFontMixIn, font.PolygonalFontMixIn, font.Font ):
    """A FontTools-provided Solid (polygonal) Font"""
    format = "solid"
    fontClass = _SolidFont
    shader_compatible = True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super(ToolsSolidFont, self).__init__(*args, **kwargs)
        # Shader rendering cache: {char: {'start': int, 'count': int, 'advance': float}}
        self._shader_glyph_index: dict[str, dict[str, Any]] = {}
        #: The glyph geometry every context's buffer is filled from, or None
        #: before any is built.
        self._shader_vertices: Any = None
        #: Bumped each time the geometry is rebuilt, so a context holding an
        #: older copy fills its buffer again.
        self._shader_version = 0
        self._shader_vbo_chars: set[str] = set()  # Characters the geometry holds

    def render(self, lines: Any, fontStyle: Any = None, mode: Any = None) -> Any:
        """Render text, drawing from vertex buffers when in shader mode."""
        if mode is not None and getattr(mode, 'shader_mode', False):
            if isinstance(lines, (bytes, str)):
                lines = self.toLines(lines, mode=mode)
            if fontStyle is None:
                fontStyle = self.fontStyle
            return self._renderShaderJustified(lines, fontStyle, mode)

        return super(ToolsSolidFont, self).render(lines, fontStyle, mode)

    def _renderShaderJustified(self, lines: Any, fontStyle: Any, mode: Any) -> Any:
        """Draw each line at the place the fontStyle justifies it to

        The fixed-function path reaches the same positions by translating the
        matrix stack between display-list calls; here each line gets its own
        copy of the pass's matrix, since there is no stack to walk.
        """
        base_matrix = mode.matrix.copy()
        for line, x, y in self.layout(lines, fontStyle, mode=mode):
            if not line.base:
                continue
            mode.matrix = self._translated(base_matrix, x, y)
            try:
                self.renderShader(line.base, mode)
            finally:
                mode.matrix = base_matrix
        return lines

    @staticmethod
    def _translated(matrix: Any, x: float, y: float) -> Any:
        """A copy of matrix moved (x,y) in the frame the matrix describes"""
        result = matrix.copy()
        result[3, :3] += x * matrix[0, :3] + y * matrix[1, :3]
        return result

    def renderGlyph( self, glyph: Any, mode: Any = None ) -> None:
        """Render a single glyph

        This method can render a significant number of
        sub-components:
            front-cap
            rear-cap
            sides
            outlines
            outline-normals
            contours
            control-points
        """
        compat = render_compat.of_mode( mode )
        scale = self.getScale()
        renderFront, renderBack, renderSides, thickness = 1,1,1, 0.0
        if self.fontStyle and hasattr( self.fontStyle, 'renderFront') and not self.fontStyle.renderFront:
            renderFront = 0
        if self.fontStyle and hasattr( self.fontStyle, 'renderBack') and not self.fontStyle.renderBack:
            renderBack = 0
        if self.fontStyle and hasattr( self.fontStyle, 'renderSides') and not self.fontStyle.renderSides:
            renderSides = 0
        if self.fontStyle and hasattr( self.fontStyle, 'thickness'):
            thickness = self.fontStyle.thickness

        if renderFront:
            if (not thickness) and renderBack:
                compat.disable( Feature.CULL_FACE )
                try:
                    glyph.renderCap( scale )
                finally:
                    compat.enable( Feature.CULL_FACE )
                renderBack = 0
            else:
                glyph.renderCap( scale )
        if renderBack:
            compat.translate( 0,0, -thickness)
            glyph.renderCap( scale, front = 0)
            compat.translate( 0,0, thickness)
        if renderSides and thickness > 0.0:
            # Hmm :( there is something about
            # gleExtrusion that makes this call
            # create a memory fault if it's before
            # the second cap rendering... :(
            glyph.renderExtrusion( scale, distance = thickness )
        glyph.renderAdvance( scale )

    def _getShaderParams(self) -> tuple[float, bool, bool, bool, float]:
        """Get rendering parameters from fontStyle."""
        scale = self.getScale()
        renderFront, renderBack, renderSides, thickness = True, True, True, 0.0
        if self.fontStyle:
            if hasattr(self.fontStyle, 'renderFront') and not self.fontStyle.renderFront:
                renderFront = False
            if hasattr(self.fontStyle, 'renderBack') and not self.fontStyle.renderBack:
                renderBack = False
            if hasattr(self.fontStyle, 'renderSides') and not self.fontStyle.renderSides:
                renderSides = False
            if hasattr(self.fontStyle, 'thickness'):
                thickness = self.fontStyle.thickness
        return scale, renderFront, renderBack, renderSides, thickness

    def _ensureShaderVBO(self, text: str) -> None:
        """Ensure VBO contains geometry for all characters in text.

        Rebuilds the VBO if new characters are needed.
        """
        unique_chars = set(text.replace('\n', '').replace('\t', ''))
        new_chars = unique_chars - self._shader_vbo_chars

        if not new_chars and self._shader_vertices is not None:
            return  # the geometry already has all needed characters

        # Rebuild VBO with all characters (existing + new)
        all_chars = self._shader_vbo_chars | unique_chars

        scale, renderFront, renderBack, renderSides, thickness = self._getShaderParams()

        all_vertices: list[list[float]] = []
        glyph_index: dict[str, dict[str, Any]] = {}

        for char in sorted(all_chars):
            glyph = self.font.getGlyph(char)
            if glyph and glyph.outlines and glyph.contours:
                geom = glyph.buildShaderGeometry(
                    scale=scale,
                    thickness=thickness,
                    renderFront=renderFront,
                    renderBack=renderBack,
                    renderSides=renderSides
                )

                if geom['vertices'] is not None and geom['vertex_count'] > 0:
                    start_index = len(all_vertices)
                    # Rows to join with the other glyphs
                    all_vertices.extend(geom['vertices'].tolist())
                    glyph_index[char] = {
                        'start': start_index,
                        'count': geom['vertex_count'],
                        'advance': geom['advance']
                    }
                else:
                    # Empty glyph (space, etc.)
                    glyph_index[char] = {
                        'start': 0,
                        'count': 0,
                        'advance': glyph.width / scale if glyph else 0.0
                    }
            elif glyph:
                # Glyph exists but has no geometry (e.g., space)
                glyph_index[char] = {
                    'start': 0,
                    'count': 0,
                    'advance': glyph.width / scale
                }

        self._shader_vertices = (
            np.array(all_vertices, dtype='f') if all_vertices else None)
        self._shader_version += 1

        self._shader_glyph_index = glyph_index
        self._shader_vbo_chars = all_chars

    def prepare(self, lines: Any) -> int:
        """Build the geometry of every character of ``lines`` the font has not built; the geometry's version

        The version changes whenever a character is added, so what was made from the geometry is made again.
        """
        text = ''.join(line.base for line in lines)
        self.font.ensureGlyphs(text.replace('\n', '').replace('\t', ''))
        self._ensureShaderVBO(text)
        return self._shader_version

    def placed_vertices(self, lines: Any, fontStyle: Any = None, mode: Any = None) -> np.ndarray:
        """The triangles of ``lines`` where the font lays them out, as rows of a normal and a position, ``(n, 6)``

        Each line starts at the place its justification gives (:meth:`layout`), and each glyph follows the
        last by its advance, as :meth:`renderShader` draws them.  A character with no outline
        takes up its advance and adds no triangle; one the font has no glyph for takes nothing.
        """
        self.prepare(lines)
        vertices = self._shader_vertices
        placed: list[np.ndarray] = []
        if vertices is not None:
            for line, x, y in self.layout(lines, fontStyle if fontStyle is not None else self.fontStyle, mode=mode):
                cursor = x
                for char in line.base:
                    found = self._shader_glyph_index.get(char)
                    if char in '\n\t' or found is None:
                        continue
                    if found['count'] > 0:
                        rows = vertices[found['start']:found['start'] + found['count']].copy()
                        rows[:, 3] += cursor
                        rows[:, 4] += y
                        placed.append(rows)
                    cursor += found['advance']
        return np.concatenate(placed) if placed else np.zeros((0, 6), np.float32)

    def renderShader(self, text: str, mode: Any) -> None:
        """Render text using shader pipeline.

        Args:
            text: String to render
            mode: Render mode with shader_program
        """
        if not text:
            return

        # Ensure glyphs are loaded
        self.font.ensureGlyphs(text.replace('\n', '').replace('\t', ''))

        # Build/update VBO
        self._ensureShaderVBO(text)

        if self._shader_vertices is None:
            return

        shader_program = getattr(mode, 'shader_program', None)
        if shader_program is None or shader_program.program is None:
            return

        # The glyphs are counter-clockwise solids, so a mirroring transform
        # turns them inside out unless the front face follows it.
        from OpenGLContext.scenegraph.winding import apply_winding_cull
        apply_winding_cull(mode, True, True)
        vertexArray = self._shaderVertexArray()
        vertexArray.bind()
        try:
            # Render each character with its transform
            x_offset = 0.0
            base_matrix = mode.matrix.copy()

            for char in text:
                if char == '\n' or char == '\t':
                    continue

                glyph_info = self._shader_glyph_index.get(char)
                if glyph_info is None:
                    continue

                if glyph_info['count'] > 0:
                    shader_program.set_matrices(
                        self._translated(base_matrix, x_offset, 0.0),
                        mode.getProjection(),
                        shader_program.program
                    )

                    draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, glyph_info['count'], glyph_info['start'])

                x_offset += glyph_info['advance']

            # Restore original matrix
            shader_program.set_matrices(
                base_matrix,
                mode.getProjection(),
                shader_program.program
            )
        finally:
            vertexArray.unbind()

    def _shaderVertexArray(self) -> resources.VertexArrayObject:
        """This context's vertex array over its copy of the glyph geometry.

        Made once per context and kept; the buffer behind it is filled again
        when the geometry has been rebuilt for characters it did not hold.  A
        text node drawn every frame then allocates nothing after its first.
        """
        vertices = self._shader_vertices
        version = self._shader_version
        arrays = _VERTEX_ARRAYS.entries(self)
        buffers = _GLYPH_BUFFERS.entries(self)
        assert arrays is not None and buffers is not None, 'a font holds names'
        held = arrays.get('glyphs')
        if held is not None and held[1] == version:
            return held[0]  # type: ignore[no-any-return]  # the entries are held as (object, version)
        buffer = buffers.get('glyphs')
        glyphs = buffer[0] if buffer is not None else resources.create_buffer(BufferUsage.VERTEX)
        glyphs.replace(vertices)
        if held is not None:
            vertexArray = held[0]
        else:
            vertexArray = resources.create_vertex_array()
            # normal(3) + position(3) = 6 floats = 24 bytes a vertex
            vertexArray.attribute(LOC_POSITION, glyphs, VertexFormat.FLOAT32X3, 24, 12)
            vertexArray.attribute(LOC_NORMAL, glyphs, VertexFormat.FLOAT32X3, 24, 0)
            vertexArray.unbind()
            glyphs.unbind()
        buffers['glyphs'] = (glyphs, version)
        arrays['glyphs'] = (vertexArray, version)
        return vertexArray  # type: ignore[no-any-return]  # the entries are held as (object, version)

class ToolsOutlineFont( ToolsFontMixIn, font.PolygonalFontMixIn, font.Font ):
    """A FontTools-provided Outline (line-set) Font

    XXX should make the debug rendering modes accessible
    """
    format = "outline"
    fontClass = _OutlineFont
    def renderGlyph( self, glyph: Any, mode: Any = None ) -> None:
        """Render a single glyph"""
        glyph.renderOutlines( self.getScale() )
        glyph.renderAdvance( self.getScale())

class _ToolsFontProvider( fontprovider.TTFFontProvider):
    """Singleton for creating new ToolsFont fonts
    """
    format = "" # outline or solid
    def __init__( self, fontClass: type[Any] ) -> None:
        super( _ToolsFontProvider, self).__init__()
        # map specifier: _toolsfont.Font sub-class
        self.fontClass = fontClass
        self.format = self.fontClass.format
        # Whether a core-profile pass can use us is a property of the font that
        # does the drawing, not of this shared provider class.
        self.shader_compatible = fontClass.shader_compatible
        fontClass.fontProvider = self

    def key( self, fontStyle: Any = None ) -> Any:
        """Calculate the key for the fontStyle"""
        if not fontStyle:
            return None
        attributes = ('family','size','style','quality','renderFront','renderBack','renderSides')
        result = []
        for a in attributes:
            if hasattr( fontStyle, a):
                item = getattr( fontStyle, a)
                if isinstance( item, list ):
                    item = tuple( item )
                result.append( item )
            else:
                result.append( None )
        return tuple( result )
        
    def create( self, fontStyle: Any, mode: Any = None ) -> Any:
        """Create a new font for the given fontStyle and mode"""
        file, weight, italics = key = self.matchFile(fontStyle, mode)
        # do we already have this filename + size established?
        bitmapFont = self.fontClass( fontStyle, font = file )
        self.addFont( fontStyle, bitmapFont )
        self.fonts[ key ] = bitmapFont
        return bitmapFont


ToolsSolidFontProvider = _ToolsFontProvider(ToolsSolidFont)
ToolsSolidFontProvider.registerProvider( ToolsSolidFontProvider )

ToolsOutlineFontProvider = _ToolsFontProvider(ToolsOutlineFont)
ToolsOutlineFontProvider.registerProvider( ToolsOutlineFontProvider )
