"""Geometry type for "point-arrays" w/ colour support"""

from OpenGLContext.render import compat as render_compat
from OpenGLContext import lighting
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import immediate, programs, resources, uniforms
from OpenGLContext.render.compat import ArrayKind, Feature, MaterialComponent, Primitive
from OpenGLContext.render import state as render_state
from OpenGLContext.render.state import BLEND_ALPHA
from OpenGLContext.render.device import BufferHint, PrimitiveTopology, TextureKind, VertexFormat
from typing import Any, Optional
from vrml import field
from vrml.vrml97 import basenodes
from OpenGLContext.scenegraph import coordinatebounded, coordinates, drawproperties, shadergeometry
from OpenGLContext.scenegraph.vertexsemantics import (
    LOC_POSITION, LOC_COLOR,
)
from OpenGLContext.arrays import array
from OpenGLContext.render import draws
import functools
import numpy as np
import logging

_INT = uniforms.foreign_setter('int')


log = logging.getLogger(__name__)

#: The distance attenuation that leaves a point's size as it is set.
RESET_ATTENUATION = array([1, 0, 0], "f")

# MRT draw-buffer index carrying the packed object id (mirrors _flat.py).
_OBJECT_ID_ATTACHMENT = 1


class PointSet(coordinatebounded.CoordinateBounded, basenodes.PointSet):
    """VRML97-style Point-Set object

    http://www.web3d.org/x3d/specifications/vrml/ISO-IEC-14772-IS-VRML97WithAmendment1/part1/nodesRef.html#PointSet

    `size`, `minSize`, `maxSize` and `attenuation` are the engine's own: the
    point size in pixels, its bounds, and the distance attenuation
    coefficients (constant, linear, quadratic) the fixed-function pipeline
    applies to it. In the shader paths the points are `size` pixels across
    (at least `minSize`); an appearance's X3D `PointProperties` replaces
    them there (:func:`~OpenGLContext.scenegraph.drawproperties.point_size`).
    """

    size = field.newField('size', 'SFFloat', 1, 1.0)
    minSize = field.newField('minSize', 'SFFloat', 1, 0.0)
    maxSize = field.newField('maxSize', 'SFFloat', 1, 1.0)
    attenuation = field.newField('attenuation', 'SFVec3f', 1, [1.0, 0.0, 0.0])

    def pointSize(self, properties: Any = None) -> drawproperties.PointSize:
        """The size points are drawn at: the appearance's `PointProperties`
        where it has one, else this node's own `size`, at least `minSize`"""
        if properties:
            return drawproperties.point_size(properties)
        size = float(max(self.size, self.minSize))
        return drawproperties.PointSize(size, size, size)

    def pointColours(self) -> Any:
        """One colour per point, `(n, 3)`, or None

        The first of the Color node's values where it holds as many as there
        are points or more (X3D 19775-1, 11.4.11); None where there is no
        Color node, or it holds fewer, which is reported once.
        """
        if not self.hasPointColours():
            return None
        count = len(coordinates.points(self.coord))
        return np.asarray(self.color.color, dtype='f').reshape(-1, 3)[:count]

    def hasPointColours(self) -> bool:
        """Whether each point has a colour (:meth:`pointColours`), without
        building the array"""
        if not self.color or not self.coord:
            return False
        count, colours = len(coordinates.points(self.coord)), len(self.color.color)
        if colours < count:
            if not self.__dict__.get('_fewerReported'):
                self.__dict__['_fewerReported'] = True
                log.warning('PointSet %s has fewer colours (%s) than points (%s); '
                            'drawn in its appearance\'s colour', self, colours, count)
            return False
        return True

    def render(
        self,
        visible: int = 1,  # can skip normals and textures if not
        lit: int = 1,  # can skip normals if not
        textured: int = 1,  # can skip textureCoordinates if not
        transparent: int = 0,  # need to sort triangle geometry...
        mode: Any = None,  # the renderpass object
    ) -> int:
        """Render the point-set, requires coord attribute be present

        Each point is drawn in its colour (:meth:`pointColours`) where there
        are colours enough, otherwise in the current colour.
        """
        if not self.coord:
            # can't render nothing
            return 1
        points = np.asarray(coordinates.points(self.coord), dtype='f')
        if not len(points):
            # can't render nothing
            return 1

        # Check for shader mode
        if getattr(mode, 'shader_mode', False):
            return self._render_shader(mode, points, textured=textured)

        # Legacy rendering path. The fields are MFVec3f and MFColor, so both
        # arrays are three components wide.
        compat = render_compat.of_mode(mode)
        compat.set_array(ArrayKind.VERTEX, points, 3)

        colors = self.pointColours() if visible else None
        if colors is not None:
            compat.color_material(MaterialComponent.DIFFUSE)
            compat.enable(Feature.COLOR_MATERIAL)
            compat.set_array(ArrayKind.COLOR, colors, 3)
        compat.disable(Feature.LIGHTING)
        if textured:
            # point-sprites instead of regular points...
            compat.set_point_sprite(True)
        compat.set_point_size(self.size)
        compat.set_point_attenuation(self.minSize, self.maxSize, self.attenuation)
        compat.draw_arrays(Primitive.POINTS, 0, len(points))
        compat.disable_arrays(ArrayKind.VERTEX)
        compat.disable(Feature.COLOR_MATERIAL)
        if textured:
            compat.set_point_sprite(False)
        compat.set_point_attenuation(0.0, 1.0, RESET_ATTENUATION)
        compat.set_point_size(1.0)
        compat.disable_arrays(ArrayKind.COLOR)
        return 1

    def _render_shader(self, mode: Any, points: Any,
                       textured: int = 1) -> int:
        """Render using shader pipeline."""
        shader_program = getattr(mode, 'shader_program', None)
        if shader_program is None:
            return 1

        # Use point shader for colored points, unlit for simple points
        has_colors = self.hasPointColours()

        if has_colors:
            shader_program.use_point()
            program = shader_program.point_program
        else:
            shader_program.use(lit=False)
            program = shader_program.unlit_program
            # The colour the Shape's material asks for; white where the caller
            # gave the points neither per-vertex colours nor a material.
            shader_program.set_solid_color(
                getattr(mode, '_solid_color', None) or (1.0, 1.0, 1.0, 1.0), fogged=True)

        shader_program.set_matrices(mode.matrix, mode.projection, program=program)

        size = self.pointSize(getattr(mode, '_pointProperties', None))
        shader_program.set_point_size(size, program)

        # Check if a texture is bound (from Shape/Appearance) for point sprites
        # The texture ID is stored in the mode by Shape._render_shader
        bound_texture = getattr(mode, '_bound_texture_id', None)
        has_texture_loc = programs.uniform_location(program, 'hasTexture')
        if has_texture_loc != -1:
            if bound_texture and textured:
                _INT(has_texture_loc, 1)
                # Bind the texture and set sampler uniform
                resources.bind_texture(TextureKind.TEXTURE_2D, bound_texture, 0)
                tex_loc = programs.uniform_location(program, 'pointTexture')
                if tex_loc != -1:
                    _INT(tex_loc, 0)
            else:
                _INT(has_texture_loc, 0)
                # Unbind any texture
                resources.bind_texture(TextureKind.TEXTURE_2D, 0, 0)

        # One buffer and one vertex array serve whichever program the pass chose, since both read the
        # semantics at the same locations. The data is uploaded again, into the same buffer, only when
        # coord or color change.
        vao = self._point_vao(self._point_buffer(mode, points, has_colors), has_colors)

        immediate.set_program_point_size(True)

        # Blend for particle effects; the transparent phase has set the blending
        # it draws with, which this leaves as it is
        pass_blends = bool(getattr(mode, 'transparent', False))
        pipeline = render_state.cache()
        try:
            if not pass_blends:
                pipeline.set_blend(BLEND_ALPHA)
                # Keep the packed object-id MRT attachment out of the blend (finding
                # 4.6): blending it uses the id's own alpha byte as the factor, which
                # is 0 for most ids, so the id would be multiplied to zero and the
                # point would be unpickable. Drivers without indexed blend enables (or
                # a single-attachment target) skip it. The transparent phase has done
                # this for the targets it draws into.
                try:
                    immediate.disable_attachment_blend(_OBJECT_ID_ATTACHMENT)
                except Exception as err:
                    log.debug('the object id attachment keeps its blend: %s', err)

            vao.bind()
            try:
                draws.draw_arrays(PrimitiveTopology.POINT_LIST, len(points))
            finally:
                vao.unbind()
        finally:
            if not pass_blends:
                pipeline.set_blend(None)
            immediate.set_program_point_size(False)
            # Restore the lit shader
            shader_program.use(lit=True)
        return 1

    def _point_buffer(self, mode: Any, points: Any, has_colors: bool) -> "_PointGPU":
        """The buffer of the point data in the context drawing, uploaded again only on change

        A persistent buffer is kept for each context (in ``mode.cache``); when coord or color change
        (tracked through field dependencies) the interleaved data is rebuilt and uploaded into the same
        buffer through ``set_array``.
        """
        gpu: Optional[_PointGPU] = mode.cache.getData(self, key='point_gpu')
        clean = mode.cache.getData(self, key='point_clean')
        if gpu is not None and clean is not None and gpu.has_colors == has_colors:
            return gpu

        points_array = np.asarray(points, dtype='f')
        if has_colors:
            interleaved = np.empty((len(points), 6), dtype='f')
            interleaved[:, 0:3] = points_array
            interleaved[:, 3:6] = self.pointColours()
            interleaved = np.ascontiguousarray(interleaved)
            stride = 6 * 4
        else:
            interleaved = np.ascontiguousarray(points_array)
            stride = 0

        if gpu is None:
            gpu = _PointGPU(resources.array_buffer(interleaved, hint=BufferHint.DYNAMIC), stride, has_colors)
            mode.cache.holder(self, gpu, key='point_gpu')
        else:
            gpu.vbo.set_array(interleaved)
            gpu.stride = stride
            gpu.has_colors = has_colors
        # Force the (re-)upload now so the buffer is populated before draw.
        gpu.vbo.bind()
        gpu.vbo.unbind()

        holder = mode.cache.holder(self, True, key='point_clean')
        holder.depend(self, 'coord')
        holder.depend(self, 'color')
        for source, name in coordinates.fields(self.coord):
            holder.depend(source, name)
        if self.color:
            holder.depend(self.color, 'color')
        return gpu

    def _point_vao(self, gpu: "_PointGPU", has_colors: bool) -> Any:
        """The vertex array reading ``gpu``'s buffer, made once for each context and layout"""
        def build(vao: Any) -> None:
            vao.attribute(LOC_POSITION, gpu.vbo, VertexFormat.FLOAT32X3, gpu.stride, 0)
            if has_colors:
                vao.attribute(LOC_COLOR, gpu.vbo, VertexFormat.FLOAT32X3, gpu.stride, 12)
            gpu.vbo.unbind()
        return shadergeometry.get_or_build_vao(self, 1 + int(has_colors), (gpu.vbo,), build, layout_key=1 + int(has_colors))

    def ownDraw(self, shape: Any, mode: Any, draw: Any = None) -> Any:
        """What the lit pass draws this point set from, for ``shape``; None where the pass draws it through :meth:`render`

        The program (the point program for points with colours, the unlit one for the rest), the
        uniforms of the point size and colour, the vertex array and the draw.
        """
        from OpenGLContext.passes.selfdraw import POINTS, ArrayDraw, own_state  # noqa: PLC0415 the passes import the scenegraph
        from OpenGLContext.passes.shaderpass import appearance_solid_color  # noqa: PLC0415 as above

        shader = getattr(mode, 'shader_program', None)
        if shader is None or not getattr(shader, 'program', None) or not self.coord:
            return None
        points = np.asarray(coordinates.points(self.coord), dtype='f')
        if not len(points):
            return None
        has_colors = self.hasPointColours()
        attribute = 'point_program' if has_colors else 'unlit_program'
        if not getattr(shader, attribute, None):
            return None
        appearance = shape.drawnAppearance
        size = self.pointSize(getattr(appearance, 'pointProperties', None))
        uniforms = [
            ('pointSizeScale', float(size.scale), 'float'),
            ('pointSizeMinimum', float(size.minimum), 'float'),
            ('pointSizeMaximum', float(size.maximum), 'float'),
            ('pointSizeAttenuation', tuple(float(each) for each in size.attenuation), 'vec3'),
            ('hasTexture', 0, 'int'),
        ]
        if not has_colors:
            # The colour the Shape's material asks for; white where there is no material.
            uniforms.append(('solidColor', tuple(float(each) for each in appearance_solid_color(
                appearance, lighting.x3d_lit(self))), 'vec4'))
            uniforms.append(('fogSolid', 1, 'int'))
        vao = self._point_vao(self._point_buffer(mode, points, has_colors), has_colors)
        draw = functools.partial(render_backend.current_gl().draw_arrays, PrimitiveTopology.POINT_LIST, len(points))
        return ArrayDraw(attribute, own_state(uniforms), vao, draw, POINTS)

    def boundingVolume(self, mode: Any = None) -> Any:
        """Create a bounding-volume object for this node"""
        from OpenGLContext.scenegraph import boundingvolume

        return boundingvolume.volumeFromCoordinate(
            self.coord,
        )


class _PointGPU:
    """The buffer a point set's points are drawn from in one context: the interleaved positions and colours, and how far apart a point's are"""

    __slots__ = ('has_colors', 'stride', 'vbo')

    def __init__(self, vbo: Any, stride: int, has_colors: bool) -> None:
        self.vbo = vbo
        self.stride = stride
        self.has_colors = has_colors
