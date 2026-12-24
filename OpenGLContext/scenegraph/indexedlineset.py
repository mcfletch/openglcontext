"""IndexedLineSet: polylines with per-vertex or per-line colour

Draws through the shader pass under the core profile, and as a display list
under the compatibility profile. An appearance's X3D `LineProperties`
widens and dashes the lines
(:func:`~OpenGLContext.scenegraph.drawproperties.line_style`): through the
pass's wide-line program, whose geometry stage draws each segment as a quad
facing the screen, or with the fixed-function line width and stipple.
"""
from collections.abc import Iterator, Sequence
from typing import Any, Optional

import functools

from OpenGLContext import displaylist, lighting
from OpenGLContext.passes.drawingsize import output_viewport
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import compat as render_compat
from OpenGLContext.render import resources
from OpenGLContext.render.compat import Feature, Primitive
from OpenGLContext.render.device import BufferHint, PrimitiveTopology, VertexFormat
from OpenGLContext.scenegraph import coordinatebounded, coordinates, drawproperties, shadergeometry
from OpenGLContext.render import draws
from OpenGLContext.scenegraph.vertexsemantics import (
    LOC_COLOR, LOC_POSITION, LOC_TEXCOORD,
)
from vrml.vrml97 import basenodes
import warnings
import numpy as np
from vrml import protofunctions
from itertools import zip_longest

#: The colour a polyline's first vertices take where nothing has set one.
WHITE = (1.0, 1.0, 1.0)


class IndexedLineSet(
    coordinatebounded.CoordinateBounded,
    basenodes.IndexedLineSet
):
    """VRML97-style Line-Set object

    The IndexedLineSet provides GL_LINE/GL_LINE_STRIP
    geometry, with support for per-vertex or whole-set
    colors.

    http://www.web3d.org/x3d/specifications/vrml/ISO-IEC-14772-IS-VRML97WithAmendment1/part1/nodesRef.html#IndexedLineSet
    
    # This code is not OpenGL 3.1 compatible
    """

    def instanceContentKey(self) -> tuple[Any, ...]:
        """Signature so identical wireframes (same points/index/colour) batch.

        Debug collision proxies share one unit box / unit sphere wireframe, so
        every box proxy collapses to a single instanced line draw, ditto spheres.
        """
        pts = np.asarray(coordinates.points(self.coord), dtype='f').tobytes() if self.coord else b''
        idx = np.asarray(self.coordIndex, dtype='i').tobytes()
        col = np.asarray(self.color.color, dtype='f').tobytes() if self.color else b''
        return ('IndexedLineSet', pts, idx, col, bool(self.colorPerVertex))

    def _expand_line_vertices(self) -> tuple[Any, Any]:
        """Expand the polylines to flat ``GL_LINES`` vertex/colour pairs (M, 3);
        empty for a set with no coordinates."""
        if not self.coord:
            return np.zeros((0, 3), 'f'), np.zeros((0, 3), 'f')
        points = np.asarray(coordinates.points(self.coord), dtype='f')
        indices = expandIndices(self.coordIndex)
        colors = (np.asarray(self.color.color, dtype='f')
                  if self.color and len(self.color.color) else None)
        cidx = (polyline_color_indices(indices, self.colorIndex, bool(self.colorPerVertex),
                                       len(colors))
                if colors is not None else None)
        verts: list[Any] = []
        cols: list[Any] = []
        for pi, poly in enumerate(indices):
            for k in range(len(poly) - 1):
                verts.append(points[poly[k]])
                verts.append(points[poly[k + 1]])
                if colors is not None and cidx is not None:
                    cols.append(colors[cidx[pi][k]][:3])
                    cols.append(colors[cidx[pi][k + 1]][:3])
        pos = np.ascontiguousarray(verts, dtype='f') if verts else np.zeros((0, 3), 'f')
        col = (np.ascontiguousarray(cols, dtype='f') if cols
               else np.ones((len(pos), 3), dtype='f'))
        return pos, col

    def drawnSingly(self, appearance: Any) -> bool:
        """Whether a shape of ``appearance`` is drawn by itself: the instanced path draws a Color node's colours at one pixel wide"""
        return not self.color or bool(getattr(appearance, 'lineProperties', None))

    def instanceGPU(self, mode: Any) -> "_LineInstanceGPU":
        """Cached ``GL_LINES`` GPU buffers for the shared instanced-line draw path."""
        gpu: Optional[_LineInstanceGPU] = mode.cache.getData(
            self, key='line_instance_gpu')
        if gpu is not None:
            return gpu
        pos, col = self._expand_line_vertices()
        gpu = _LineInstanceGPU(pos, col)
        holder = mode.cache.holder(self, gpu, key='line_instance_gpu')
        for attr in ('coord', 'coordIndex', 'color', 'colorIndex', 'colorPerVertex'):
            holder.depend(self, attr)
        for source, name in coordinates.fields(self.coord):
            holder.depend(source, name)
        if self.color:
            holder.depend(self.color, 'color')
        return gpu

    def compile( self, mode: Any = None ) -> Any:
        """Compile the IndexedLineSet into a display-list
        """
        if self.coord and len(coordinates.points(self.coord)) and len(self.coordIndex):
            dl = displaylist.DisplayList()
            holder = mode.cache.holder(self, dl)
            for field in protofunctions.getFields( self ):
                # change to any field requires a recompile
                holder.depend( self, field )
            for (n, attr) in [*coordinates.fields(self.coord), (self.color, 'color')]:
                if n:
                    holder.depend( n, protofunctions.getField(n,attr) )

            points = np.asarray(coordinates.points(self.coord))
            indices = expandIndices( self.coordIndex )
            #XXX should do sanity checks here...
            if self.color and len(self.color.color):
                colors = self.color.color
                colorIndices: Any = polyline_color_indices(
                    indices, self.colorIndex, bool(self.colorPerVertex), len(colors))
                # compile the color-friendly ILS
                compat = render_compat.of_mode(mode)
                dl.start()
                try:
                    compat.enable( Feature.COLOR_MATERIAL )
                    # A colour stays current until another is set, across polylines.
                    current: Any = None
                    for index in range(len(indices)):
                        polyline = indices[index]
                        color: Any = colorIndices[index]
                        try:
                            color = int(color)
                        except (TypeError,ValueError):
                            vertex_colors = []
                            for position in range(len(polyline)):
                                # A vertex past the end of the colours keeps the current one.
                                if position < len(color) and color[position] is not None:
                                    current = colors[color[position]]
                                vertex_colors.append(WHITE if current is None else current)
                            compat.draw_immediate(
                                Primitive.LINE_STRIP, points[polyline], colors=vertex_colors)
                        else:
                            current = colors[color]
                            compat.draw_immediate(Primitive.LINE_STRIP, points[polyline], colors=current)
                    compat.disable( Feature.COLOR_MATERIAL )
                finally:
                    dl.end()
            else:
                compat = render_compat.of_mode(mode)
                dl.start()
                try:
                    for index in range(len(indices)):
                        compat.draw_immediate(Primitive.LINE_STRIP, points[indices[index]])
                finally:
                    dl.end()
            return dl
        return None

    def render (
        self,
        visible: int = 1, # can skip normals and textures if not
        lit: int = 1, # can skip normals if not
        textured: int = 1, # can skip textureCoordinates if not
        transparent: int = 0, # need to sort triangle geometry...
        mode: Any = None, # the renderpass object for which we compile
    ) -> int:
        """Render the IndexedFaceSet's geometry for a Shape

            visible -- if false, do nothing
            lit - ignored
            textured -- ignored
            transparent -- ignored
        """
        # Check for shader mode
        if getattr(mode, 'shader_mode', False):
            return self._render_shader(mode)

        # Legacy rendering path
        if visible:
            dl = mode.cache.getData(self)
            if not dl:
                dl = self.compile(mode=mode)
            if dl is None:
                return 1
            style = drawproperties.line_style(getattr(mode, '_lineProperties', None))
            if style.plain:
                dl()
                return 1
            factor, pattern = drawproperties.stipple(style)
            compat = render_compat.of_mode(mode)
            compat.set_line_width(style.width)
            if style.pattern:
                compat.enable(Feature.LINE_STIPPLE)
                compat.set_line_stipple(factor, pattern)
            try:
                dl()
            finally:
                compat.disable(Feature.LINE_STIPPLE)
                compat.set_line_width(1.0)
        return 1

    def _render_shader(self, mode: Any) -> int:
        """Render using shader pipeline for lines with per-vertex color support.

        All polylines share one cached, version-keyed VBO (rebuilt only when
        coord/color/index change) drawn as per-polyline GL_LINE_STRIP ranges with
        a single cached VAO, instead of generating/uploading/deleting a VBO per
        polyline per frame.
        """
        if not self.coord or not len(coordinates.points(self.coord)) or not len(self.coordIndex):
            return 1

        shader_program = getattr(mode, 'shader_program', None)
        if shader_program is None:
            return 1

        has_colors = bool(self.color and len(self.color.color) > 0)
        style = drawproperties.line_style(getattr(mode, '_lineProperties', None))
        program = None
        if not style.plain:
            program = shader_program.use_wide_line()
        if program is not None:
            shader_program.set_line_style(style, output_viewport(mode), program)
            if not has_colors:
                # One colour, the constant value of the program's colour input
                resources.set_constant_attribute(LOC_COLOR, (getattr(mode, '_solid_color', None)
                                                             or (1.0, 1.0, 1.0, 1.0))[:3])
        elif has_colors:
            shader_program.use_line()
            program = shader_program.line_program
        else:
            shader_program.use(lit=False)
            program = shader_program.unlit_program
            # The colour the Shape's material asks for; white where the caller
            # gave the line neither per-vertex colours nor a material.
            shader_program.set_solid_color(
                getattr(mode, '_solid_color', None) or (1.0, 1.0, 1.0, 1.0), fogged=True)

        shader_program.set_matrices(mode.matrix, mode.projection, program=program)

        gpu = self._line_buffer(mode, has_colors)
        if not gpu.segments:
            shader_program.use(lit=True)
            return 1

        # One vertex array serves whichever program the pass chose, since both read the
        # semantics at the same locations.
        vao = self._line_vao(gpu, has_colors)
        vao.bind()
        try:
            draws.multi_draw_arrays(PrimitiveTopology.LINE_STRIP, [first for first, _count in gpu.segments],
                                    [count for _first, count in gpu.segments])
        finally:
            vao.unbind()

        shader_program.use(lit=True)
        return 1

    def _line_buffer(self, mode: Any, has_colors: bool) -> "_LineGPU":
        """The buffer and draw ranges of the polylines in the context drawing, rebuilt only on change.

        ``segments`` is a list of (first, count) draw ranges into a single
        concatenated buffer. A persistent buffer is kept for each context (in ``mode.cache``) and
        uploaded again through ``set_array`` when coord/color/index change.
        """
        gpu: Optional[_LineGPU] = mode.cache.getData(self, key='line_gpu')
        clean = mode.cache.getData(self, key='line_clean')
        if gpu is not None and clean is not None and gpu.has_colors == has_colors:
            return gpu

        points = np.asarray(coordinates.points(self.coord), dtype='f')
        indices = expandIndices(self.coordIndex)
        colors: Optional[Any] = None
        color_indices: list[Any] = []
        if has_colors:
            colors = np.asarray(self.color.color, dtype='f')
            color_indices = polyline_color_indices(
                indices, self.colorIndex, bool(self.colorPerVertex), len(colors))

        rows: list[Any] = []
        segments: list[tuple[int, int]] = []
        first = 0
        # Position, the distance along the polyline (a dash pattern's
        # coordinate), and a colour where there are colours
        width = 7 if has_colors else 4
        for poly_idx, polyline in enumerate(indices):
            if len(polyline) < 2:
                continue
            block = np.empty((len(polyline), width), dtype='f')
            block[:, 0:3] = points[polyline]
            steps = np.linalg.norm(np.diff(block[:, 0:3], axis=0), axis=1)
            block[:, 3] = np.concatenate([[0.0], np.cumsum(steps)])
            if colors is not None:
                block[:, 4:7] = colors[color_indices[poly_idx]][:, :3]
            rows.append(block)
            segments.append((first, len(polyline)))
            first += len(polyline)

        data = (np.ascontiguousarray(np.concatenate(rows)) if rows
                else np.zeros((0, width), dtype='f'))
        stride = width * 4

        if gpu is None:
            gpu = _LineGPU(resources.array_buffer(data, hint=BufferHint.DYNAMIC), stride, has_colors, segments)
            mode.cache.holder(self, gpu, key='line_gpu')
        else:
            gpu.vbo.set_array(data)
            gpu.stride = stride
            gpu.has_colors = has_colors
            gpu.segments = segments
        gpu.vbo.bind()
        gpu.vbo.unbind()

        holder = mode.cache.holder(self, True, key='line_clean')
        for attr in ('coord', 'coordIndex', 'color', 'colorIndex', 'colorPerVertex'):
            holder.depend(self, attr)
        for source, name in coordinates.fields(self.coord):
            holder.depend(source, name)
        if self.color:
            holder.depend(self.color, 'color')
        return gpu

    def _line_vao(self, gpu: "_LineGPU", has_colors: bool) -> Any:
        """The vertex array reading ``gpu``'s buffer, made once for each context and layout"""
        def build(vao: Any) -> None:
            vao.attribute(LOC_POSITION, gpu.vbo, VertexFormat.FLOAT32X3, gpu.stride, 0)
            vao.attribute(LOC_TEXCOORD, gpu.vbo, VertexFormat.FLOAT32, gpu.stride, 12)
            if has_colors:
                vao.attribute(LOC_COLOR, gpu.vbo, VertexFormat.FLOAT32X3, gpu.stride, 16)
            gpu.vbo.unbind()
        return shadergeometry.get_or_build_vao(self, 1 + int(has_colors), (gpu.vbo,), build, layout_key=1 + int(has_colors))

    def ownDraw(self, shape: Any, mode: Any, draw: Any = None) -> Any:
        """What the lit pass draws these polylines from, for ``shape``; None where the pass draws them through :meth:`render`

        The program (the wide-line one where the appearance's LineProperties widen or dash the lines,
        the line program for lines with colours, the unlit one for the rest), the colour, the vertex
        array and the ranges of the polylines.
        """
        from OpenGLContext.passes.selfdraw import NO_STATE, ArrayDraw, WideLineDraw, own_state  # noqa: PLC0415 the passes import the scenegraph
        from OpenGLContext.passes.shaderpass import appearance_solid_color  # noqa: PLC0415 as above

        shader = getattr(mode, 'shader_program', None)
        if (shader is None or not getattr(shader, 'program', None) or not self.coord
                or not len(coordinates.points(self.coord)) or not len(self.coordIndex)):
            return None
        has_colors = bool(self.color and len(self.color.color) > 0)
        appearance = shape.drawnAppearance
        style = drawproperties.line_style(getattr(appearance, 'lineProperties', None))
        solid = appearance_solid_color(appearance, lighting.x3d_lit(self))
        wide = not style.plain and bool(getattr(shader, 'wide_line_program', None))
        attribute = 'wide_line_program' if wide else ('line_program' if has_colors else 'unlit_program')
        if not getattr(shader, attribute, None):
            return None
        gpu = self._line_buffer(mode, has_colors)
        if not gpu.segments:
            return None
        vao = self._line_vao(gpu, has_colors)
        backend = render_backend.current_gl()
        if len(gpu.segments) == 1:
            first, count = gpu.segments[0]
            draw = functools.partial(backend.draw_arrays, PrimitiveTopology.LINE_STRIP, count, first)
        else:
            draw = functools.partial(backend.multi_draw_arrays, PrimitiveTopology.LINE_STRIP,
                                     np.array([first for first, _count in gpu.segments], dtype=np.int32),
                                     np.array([count for _first, count in gpu.segments], dtype=np.int32))
        if wide:
            # A line of one colour gives it as the constant value of the program's colour input
            return WideLineDraw(NO_STATE, style, vao, draw, None if has_colors else tuple(solid[:3]))
        if has_colors:
            return ArrayDraw(attribute, NO_STATE, vao, draw)
        colour = tuple(float(each) for each in solid)
        return ArrayDraw(attribute, own_state([('solidColor', colour, 'vec4'), ('fogSolid', 1, 'int')]), vao, draw)

    def yeildVertices( self ) -> Iterator[Any]:
        """Yield set of vertices to be rendered..."""
        # this is an unfinished start to getting OpenGL 3.1 operation
        if self.coord and len(coordinates.points(self.coord)) and len(self.coordIndex):
            points = coordinates.points(self.coord)
            indices = expandIndices( self.coordIndex )
            currentColor = None
            #XXX should do sanity checks here...
            if self.color and len(self.color.color):
                colors = self.color.color
                colorIndices: Any = polyline_color_indices(
                    indices, self.colorIndex, bool(self.colorPerVertex), len(colors))
                # compile the color-friendly ILS
                for index in range(len(indices)):
                    polyline = indices[index]
                    color: Any = colorIndices[index]
                    try:
                        color = int(color)
                    except (TypeError,ValueError):
                        for i,c in zip_longest(polyline, color):
                            if c is not None:
                                # numpy treats None as retrieve all??? why?
                                currentColor = colors[c]
                            yield currentColor, points[i]
                    else:
                        for i in polyline:
                            yield colors[color], points[i]
                        yield None
            else:
                for index in range(len(indices)):
                    polyline = indices[index]
                    for i in polyline:
                        yield None, points[i]
                    yield None

class _LineInstanceGPU(object):
    """GL_LINES vertex buffers for the shared instanced-draw path.

    Exposes the same surface ``draw_instanced_mesh`` reads on a PBRMesh
    ``_MeshGPU`` -- ``attr_layout`` (position and colour at the engine's
    ``LOC_POSITION`` and ``LOC_COLOR``), ``count``,
    ``draw_mode`` (GL_LINES), ``indexed`` (False) and an ``_instance_vao`` slot --
    so lines flow through the identical instancing machinery as meshes.
    """
    def __init__(self, positions: Any, colors: Any) -> None:
        self._pos_vbo = resources.array_buffer(np.ascontiguousarray(positions, dtype='f'))
        self._col_vbo = resources.array_buffer(np.ascontiguousarray(colors, dtype='f'))
        self.attr_layout = [(self._pos_vbo, LOC_POSITION, 3),
                            (self._col_vbo, LOC_COLOR, 3)]
        self.idx_vbo = None
        self.indexed = False
        self.count = len(positions)
        self.draw_mode = Primitive.LINES.value
        self._instance_vao = None
        self._instance_vbo = None

    def release(self) -> None:
        """Delete the instanced VAO (only safe with the owning context current)."""
        vao = self._instance_vao
        if vao is not None:
            try:
                if hasattr(vao, 'delete'):
                    vao.delete()
                else:
                    resources.delete_vertex_arrays([vao])
            except Exception:
                pass
            self._instance_vao = None


def polyline_color_indices(polylines: Sequence[Sequence[int]], color_index: Any,
                           per_vertex: bool, color_count: int) -> list[list[int]]:
    """The index into `color_count` colours of each vertex of each polyline

    Per vertex, `color_index` is read as ``coordIndex`` is, polyline by
    polyline, and without one the polylines' own indices are used; a
    polyline given fewer entries than vertices carries its last entry on.
    Per polyline, polyline i takes entry i, or i itself where there is no
    entry; entries past the polylines are not read. An index past the
    colours takes the last colour.
    """
    last = max(color_count - 1, 0)
    given = [int(value) for value in color_index]
    chosen: list[list[int]] = []
    if per_vertex:
        by_polyline = expandIndices(given) if given else [list(poly) for poly in polylines]
        for number, polyline in enumerate(polylines):
            entries = (by_polyline[number] if number < len(by_polyline) and by_polyline[number]
                       else list(polyline))
            entries = entries + [entries[-1]] * (len(polyline) - len(entries))
            chosen.append([min(max(entry, 0), last) for entry in entries[:len(polyline)]])
    else:
        for number, polyline in enumerate(polylines):
            entry = given[number] if number < len(given) else number
            chosen.append([min(max(entry, 0), last)] * len(polyline))
    return chosen


def expandIndices( indices: Any ) -> list[list[int]]:
    """Create a set of poly-line definitions"""
    items: list[list[int]] = []
    current: list[int] = []
    for i in indices:
        if i == -1:
            if len(current)<2:
                # should warn the user
                warnings.warn( """IndexedLineSet Polyline of length < 2""", stacklevel=2)
            else:
                items.append( current )
            current = []
        else:
            current.append( i )
    if current:
        items.append( current )
    return items


class _LineGPU:
    """The buffer a line set's polylines are drawn from in one context

    ``segments`` are the ``(first, count)`` ranges of the polylines in the buffer, ``stride`` the bytes
    between vertices.
    """

    __slots__ = ('has_colors', 'segments', 'stride', 'vbo')

    def __init__(self, vbo: Any, stride: int, has_colors: bool, segments: list[tuple[int, int]]) -> None:
        self.vbo = vbo
        self.stride = stride
        self.has_colors = has_colors
        self.segments = segments
