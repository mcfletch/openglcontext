"""Indexed data array geometry type"""

from typing import Any, Optional

from vrml.vrml97 import nodetypes
from vrml import node, field, protofunctions
from OpenGLContext.scenegraph import coordinatebounded, coordinates, meshdata
from OpenGLContext import triangleutilities
from OpenGLContext.scenegraph import polygonsort
from OpenGLContext.scenegraph.winding import apply_winding_cull
from OpenGLContext.render import compat as render_compat
from OpenGLContext.render import resources
from OpenGLContext.render.compat import ArrayKind, Feature, MaterialComponent, Primitive
from OpenGLContext.render.device import BufferUsage, IndexFormat

from OpenGLContext.arrays import *
import logging




log = logging.getLogger(__name__)

def triangulate_index(index: Any, polygonSides: int) -> Any:
    """``index`` rewritten as triangles, for whatever ``polygonSides`` names.

    ``polygonSides`` is a vertex count (3 or 4) or 8, the number of a quad
    strip (:attr:`~OpenGLContext.render.compat.Primitive.QUAD_STRIP`), the
    same three values :meth:`IndexedPolygons.render` accepts.  Quads and quad
    strips are fixed-function primitives that a core profile does not draw, and
    the geometry they describe is perfectly ordinary: a quad is two triangles
    and a quad strip is a triangle strip with its vertices in a different order.
    Rewriting the indices is what lets a node that names either one draw under
    both profiles.

    A two-dimensional ``index`` is one primitive per row, which is what the
    shape of such an array says and what keeps two strips from being joined by a
    sliver spanning the gap between them.  Vertices that do not complete a
    primitive are dropped, as GL drops them.

    Returns ``index`` itself when it already describes triangles.
    """
    if polygonSides == 3:
        return index
    index = asarray(index)
    if index.ndim > 1:
        rows = [triangulate_index(row, polygonSides) for row in index]
        return (concatenate(rows) if rows
                else index.reshape((0,)).astype(index.dtype))
    if polygonSides == 4:
        quads = index[: (len(index) // 4) * 4].reshape((-1, 4))
        triangles = quads[:, (0, 1, 2, 0, 2, 3)]
    elif polygonSides == Primitive.QUAD_STRIP.value:
        # A quad strip's nth quad is (v[2n], v[2n+1], v[2n+3], v[2n+2]) -- the
        # far edge is given before the near one, which is why this is not simply
        # a triangle strip.
        pairs = index[: (len(index) // 2) * 2].reshape((-1, 2))
        if len(pairs) < 2:
            return index[:0]
        near, far = pairs[:-1], pairs[1:]
        triangles = concatenate(
            [near[:, (0, 1)], far[:, 1:2], near[:, 0:1], far[:, (1, 0)]], axis=1)
    else:
        raise ValueError(
            """%s is not a polygonSides value that can be drawn as triangles"""
            % (polygonSides,))
    return triangles.reshape((-1,))


class Holder(object):
    """Holds the four vertex arrays as plain client-memory arrays"""

    coord: Any = None
    normal: Any = None
    color: Any = None
    texCoord: Any = None
    #: Tangents a normal map is read along, made from the texture coordinates
    tangent: Any = None

    def _enableColors(self, node: Any, compat: Any) -> int:
        """Enable the colour array if possible"""
        color = self.color
        if color is not None:
            # make the color field alter the diffuse color
            compat.color_material(MaterialComponent.DIFFUSE)
            compat.enable(Feature.COLOR_MATERIAL)
            compat.set_array(ArrayKind.COLOR, color, 3)
            return 1
        else:
            return 0

    def _enableNormals(self, node: Any, compat: Any) -> int:
        """Enable the normal array if possible"""
        normal = self.normal
        if normal is not None:
            compat.set_array(ArrayKind.NORMAL, normal)
            return 1
        else:
            compat.disable(Feature.LIGHTING)
            log.warning(
                """%s does not define normals, but is being rendered as lit geometry! This is likely an error in your content""",
                node,
            )
            return 0

    def _enableTextures(self, node: Any, compat: Any) -> int:
        """Enable the texture-coordinate array if possible"""
        tex = self.texCoord
        if tex is not None:
            compat.set_array(ArrayKind.TEXCOORD, tex, 2)
            return 1
        else:
            return 0

    def _enableCoords(self, node: Any, compat: Any) -> int:
        """Enable the point array if possible"""
        coord = self.coord
        if coord is not None:
            compat.set_array(ArrayKind.VERTEX, coord, 3)
            return 1
        else:
            return 0


class VBOHolder(Holder):
    """Holds the four vertex arrays as buffer objects on the card"""

    @staticmethod
    def _point(compat: Any, kind: ArrayKind, buffer: Any, components: Optional[int] = None) -> None:
        """Read ``kind`` from ``buffer``, bound while the array is pointed at it"""
        buffer.bind()
        try:
            compat.set_array(kind, buffer, components)
        finally:
            buffer.unbind()

    def _enableColors(self, node: Any, compat: Any) -> int:
        """Enable the colour array if possible"""
        color = self.color
        if color is not None:
            # make the color field alter the diffuse color
            compat.color_material(MaterialComponent.DIFFUSE)
            compat.enable(Feature.COLOR_MATERIAL)
            self._point(compat, ArrayKind.COLOR, color, 3)
            return 1
        else:
            return 0

    def _enableNormals(self, node: Any, compat: Any) -> int:
        """Enable the normal array if possible"""
        normal = self.normal
        if normal is not None:
            self._point(compat, ArrayKind.NORMAL, normal)
            return 1
        else:
            compat.disable(Feature.LIGHTING)
            log.warning(
                """%s does not define normals, but is being rendered as lit geometry! This is likely an error in your content""",
                node,
            )
            return 0

    def _enableTextures(self, node: Any, compat: Any) -> int:
        """Enable the texture-coordinate array if possible"""
        tex = self.texCoord
        if tex is not None:
            self._point(compat, ArrayKind.TEXCOORD, tex, 2)
            return 1
        else:
            return 0

    def _enableCoords(self, node: Any, compat: Any) -> int:
        """Enable the point array if possible"""
        coord = self.coord
        if coord is not None:
            self._point(compat, ArrayKind.VERTEX, coord, 3)
            return 1
        else:
            return 0


class IndexedPolygons(
    coordinatebounded.CoordinateBounded, nodetypes.Geometry, node.Node
):
    """Simplified indexed polygon geometry type

    IndexedPolygons provide a simpler mechanism than
    the IndexedFaceSet objects for rendering common
    geometric data sets such as those generated by
    common 3-D modelers.

    IndexedPolygons are basically a set of vertices
    which are compiled so that the individual vertices
    are available as equally-indexed arrays of data
    values, i.e. vertex No. 24 would be represented by:

        coord.point[23]
        color.color[23] # optional
        normal.vector[23] # optional
        texCoord.point[23] # optional

    Note that there is no normal generation available
    also note that only 3 or 4-vertex polygons are
    allowed.

    Basically, the IndexedPolygons node consists of
    a set of data arrays which are enabled or disabled
    by their presence in the node.  Rendering is
    accomplished using the glDrawElements function,
    which draws the indexed arrays using the indices
    given.  This allows for very efficient updating
    of the data arrays, since the data arrays are not
    pre-processed by the node at all before rendering.
    """

    # Fields
    polygonSides = field.newField("polygonSides", "SFInt32", 0, 3)
    index = field.newField("index", "MFUInt32", 0, list)
    normal = field.newField("normal", "SFNode", 1, node.NULL)
    solid = field.newField("solid", "SFBool", 0, 1)
    ccw = field.newField("ccw", "SFBool", 0, 1)
    texCoord = field.newField("texCoord", "SFNode", 1, node.NULL)
    color = field.newField("color", "SFNode", 1, node.NULL)
    coord = field.newField("coord", "SFNode", 1, node.NULL)

    def render(
        self,
        visible: int = 1,  # can skip normals and textures if not
        lit: int = 1,  # can skip normals if not
        textured: int = 1,  # can skip textureCoordinates if not
        transparent: int = 0,  # need to sort triangle geometry...
        mode: Any = None,  # the renderpass object for which we compile
    ) -> int:
        """Render the IndexedPolygons

        visible -- can skip normals and textures if not
        lit - can skip normals if not
        textured -- can skip textureCoordinates if not
        transparent -- need to sort triangle geometry...
        """
        if not len(self.index):
            return 1

        if getattr(mode, 'shader_mode', False):
            return self._render_shader(mode, visible=visible, lit=lit,
                                       textured=textured, transparent=transparent)

        compat = render_compat.of_mode(mode)
        compat.push_client_attributes()
        compat.push_attributes()
        try:
            vbos = self.get_vbos(mode)
            if not vbos._enableCoords(self, compat):
                return 1
            if visible:
                # potentially enable colour and texture arrays
                # do we have a colour-array to enable
                vbos._enableColors(self, compat)
            if textured:
                vbos._enableTextures(self, compat)
            if lit:
                vbos._enableNormals(self, compat)

            # the primitive for the number of sides
            if self.polygonSides == 3:
                primitive = Primitive.TRIANGLES
            elif self.polygonSides == 4:
                primitive = Primitive.QUADS
            elif self.polygonSides == Primitive.QUAD_STRIP.value:
                primitive = Primitive.QUAD_STRIP
            else:
                raise ValueError(
                    """%s node has unsupported polygonSides value %s (3 or 4 expected)"""
                    % (str(self), self.polygonSides)
                )
            apply_winding_cull(mode, bool(self.ccw), self.solid)

            # do the actual rendering
            if visible and transparent:
                self.drawTransparent(primitive, mode=mode)
            else:
                index = ascontiguousarray(self.index, "I")
                compat.draw_elements(primitive, index)
        finally:
            compat.pop_attributes()
            compat.pop_client_attributes()
        return 1

    def meshArrays(self) -> Any:
        """The polygons as triangle arrays; None where there are none

        A node with no ``normal`` has its normals averaged over the triangles
        that share each vertex.  ``ccw`` false reverses the winding.
        """
        if not len(self.index) or not self.coord or not len(self.coord.point):
            return None
        corners = asarray(triangulate_index(self.index, self.polygonSides), 'I').reshape((-1, 3))
        if not len(corners):
            return None
        if not self.ccw:
            corners = corners[:, (0, 2, 1)]
        points = self.coord.point
        colors = self.color.color if self.color else None
        return meshdata.arrays(
            points,
            self.normal.vector if self.normal else None,
            texcoords=self.texCoord.point if self.texCoord else None,
            colors=colors if colors is not None and len(colors) == len(points) else None,
            indices=corners.reshape(-1),
        )

    def _triangle_index(self, mode: Any) -> Any:
        """This node's index as triangles, cached against index and polygonSides.

        A quad or a quad strip is rewritten by :func:`triangulate_index`; a node
        that already names triangles gets its own array back untouched.
        """
        index = mode.cache.getData(self, key="triangle_index")
        if index is None:
            index = triangulate_index(self.index, self.polygonSides)
            holder = mode.cache.holder(self, index, key="triangle_index")
            for name in ("index", "polygonSides"):
                holder.depend(self, name)
        return index

    def _get_index_vbo(self, mode: Any) -> Any:
        """Element-array VBO of the triangle index, cached and index-versioned."""
        ivbo = mode.cache.getData(self, key="shader_index")
        if ivbo is None:
            ivbo = resources.array_buffer(
                ascontiguousarray(self._triangle_index(mode), "I"), BufferUsage.INDEX)
            holder = mode.cache.holder(self, ivbo, key="shader_index")
            for name in ("index", "polygonSides"):
                holder.depend(self, name)
        return ivbo

    def _render_shader(
        self,
        mode: Any,
        visible: int = 1,
        lit: int = 1,
        textured: int = 1,
        transparent: int = 0,
    ) -> int:
        """Core-profile shader rendering path (mirrors ArrayGeometry/Quadric).

        Draws the equal-indexed position/normal/texcoord arrays with the VRML97
        shader program via a cached VAO.  Core GL draws only triangles, so a
        node naming quads or a quad strip has its index rewritten into triangles
        once and cached; see :func:`triangulate_index`.
        """
        shader_program = getattr(mode, "shader_program", None)
        if shader_program is None or shader_program.program is None:
            return 1

        vbos = self.get_vbos(mode)
        if vbos.coord is None:
            return 1
        index_vbo = self._get_index_vbo(mode)

        from OpenGLContext.scenegraph.geometryarrays import (
            GeometryArrays, render_geometry,
        )
        render_geometry(mode, GeometryArrays.separate(
            count=len(self._triangle_index(mode)),
            indices=index_vbo,
            index_type=IndexFormat.UINT32.component_type,
            positions=vbos.coord,
            normals=vbos.normal if lit else None,
            texcoords=vbos.texCoord if textured else None,
            tangents=vbos.tangent if textured else None,
        ), owner=self, where='IndexedPolygons', ccw=bool(self.ccw),
            solid=bool(self.solid))
        return 1

    def drawTransparent(self, primitive: Primitive, mode: Any = None) -> None:
        """Draw the polygons back to front, which is the order blending needs

        The polygon centres are in the node's own coordinates, so they are
        cached and only their projection is redone each pass.
        """
        centers = mode.cache.getData(self, key="centers")
        if centers is None:
            ## cache centers for future rendering passes...
            ordered_points = take(self._values("coord", "point"), self.index.astype("i"), 0)
            centers = triangleutilities.centers(
                ordered_points,
                vertexCount=self.polygonSides,
                components=3,
            )
            holder = mode.cache.holder(self, key="centers", data=centers)
            for name in ("polygonSides", "index", "coord"):
                holder.depend(self, protofunctions.getField(self, name))
            for n, attr in coordinates.fields(self.coord):
                holder.depend(n, protofunctions.getField(n, attr))
        assert centers is not None

        # get distances to the viewer
        distances = polygonsort.distances(
            centers,
            modelView=mode.getModelView(),
            projection=mode.getProjection(),
            viewport=mode.getViewport(),
        )
        assert len(distances) == len(self.index) // self.polygonSides
        sortedIndices = ascontiguousarray(
            polygonsort.sortIndex(self.index, distances, self.polygonSides), "I")
        render_compat.of_mode(mode).draw_elements(primitive, sortedIndices)

    NODE_FIELDS = [
        ("coord", "point"),
        ("normal", "vector"),
        ("color", "color"),
        ("texCoord", "point"),
    ]

    def _values(self, fieldName: str, attr: str) -> Any:
        """The array `attr` of the node in `fieldName`; the points in the scene's coordinates"""
        if fieldName == 'coord':
            points = coordinates.points(self.coord)
            return None if points is None else asarray(points, 'f')
        return getattr(getattr(self, fieldName), attr, None)

    def get_vbos(self, mode: Any) -> Holder:
        """The holder carrying this node's vertex arrays for the pointer calls

        A driver with buffer objects gets a :class:`VBOHolder`, uploaded once
        and cached against the fields it was built from.  Without them the
        pointer calls have to be handed client memory, so the arrays go into a
        plain :class:`Holder` as they are.
        """
        if not resources.array_buffers_available():
            vbos = Holder()
            for fieldName, attr in self.NODE_FIELDS:
                value = self._values(fieldName, attr)
                if value is not None:
                    setattr(vbos, fieldName, value)
            return vbos
        vbos = mode.cache.getData(self, key="vbos")
        if vbos is None:
            vbos = VBOHolder()
            # compile our data to a set of vbos
            holder = mode.cache.holder(self, key="vbos", data=vbos)
            for fieldName, attr in self.NODE_FIELDS:
                fieldNode = getattr(self, fieldName)
                value = self._values(fieldName, attr)
                if value is not None:
                    setattr(vbos, fieldName, resources.array_buffer(value))
                    # TODO: this is *way* too general, as it will
                    # cause the *entire* set of VBOs to be discarded
                    # and recreated whenever *anything* changes!
                    sources = (coordinates.fields(fieldNode) if fieldName == 'coord'
                               else [(fieldNode, attr)])
                    for source, name in sources:
                        holder.depend(source, name)
                    holder.depend(self, fieldName)
            holder.depend(self, "index")
            holder.depend(self, "polygonSides")
            from OpenGLContext.scenegraph.ifscompiler import surface_tangents  # noqa: PLC0415 ifscompiler imports this module
            tangents = surface_tangents(
                self._values('coord', 'point'), getattr(self.normal, 'vector', None),
                getattr(self.texCoord, 'point', None), self._triangle_index(mode))
            if tangents is not None:
                vbos.tangent = resources.array_buffer(tangents)
        return vbos
