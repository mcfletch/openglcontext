"""Teapot node for use in geometry attribute of Shapes

The Utah Teapot (a.k.a. the Newell teapot) is the standard reference object
of computer graphics, modelled by Martin Newell in 1975 at the University of
Utah.  See https://graphics.cs.utah.edu/teapot/ for its history.

The geometry is generated from the Newell teapot's 32 bicubic Bezier patches by
tessellating each patch with the GLU NURBS tessellators (see
:mod:`OpenGLContext.scenegraph.teapot_nurbs`), which works in both the legacy
and the shader/core pipelines.  GLU is a practical hard dependency, so there is
no static-mesh fallback; the legacy ``glutSolidTeapot`` endpoint remains only as
an explicit ``useGlut`` comparison option.

Tessellation is distance-LOD aware: the mesh is built (and cached) at a coarser
GLU sampling step the further the camera is, so a teapot that is a small part of
the frame costs far fewer triangles.  A scene that wants a particular density --
a coarse mesh whose facets are meant to be seen, or one sized to match a
technique's tolerances -- sets the ``steps`` field and takes distance out of it.
"""
from OpenGLContext.render import compat as render_compat
from OpenGLContext.render import immediate, resources
from OpenGLContext.render.compat import ArrayKind, Face, Feature, Primitive, StateGroup
from OpenGLContext.render.device import BufferUsage, FrontFace, PolygonMode, PrimitiveTopology, VertexFormat
from collections.abc import Callable
from typing import Any, Optional

from vrml.vrml97 import nodetypes
from vrml import node, field
from vrml.x3d import components
import numpy as np

import logging

from OpenGLContext import contextresources
from OpenGLContext.scenegraph import tessellationlod
from OpenGLContext.scenegraph.winding import apply_winding_cull
from OpenGLContext.render import draws
from OpenGLContext.scenegraph.vertexsemantics import (
    LOC_TEXCOORD, LOC_NORMAL, LOC_POSITION, LOC_TANGENT,
)

log = logging.getLogger(__name__)

#: Whether GLUT's teapot can be drawn, for the explicit legacy-comparison path.  None
#: asks the backend's fixed-function verbs; a program or a test may set it.
HAS_GLUT_TEAPOT: Optional[bool] = None


def _glut_teapot_available(mode: Any) -> bool:
    """Whether GLUT's teapot can be drawn: :data:`HAS_GLUT_TEAPOT`, or the backend's answer where that is None."""
    if HAS_GLUT_TEAPOT is not None:
        return HAS_GLUT_TEAPOT
    return bool(render_compat.of_mode(mode).glut_teapot_available())


class Teapot(nodetypes.Geometry, node.Node):
    """Utah Teapot geometry node.

    The geometry is generated from the Newell teapot's Bezier control points by
    tessellating each patch with the GLU NURBS tessellators (see
    :mod:`OpenGLContext.scenegraph.teapot_nurbs`); tessellation happens once per
    LOD level, lazily, on the first render at that level within a GL context.

    Fields:

    - ``size`` - scale factor for the teapot (default 1.0). Matches the sizing
      of ``glutSolidTeapot(size)``.
    - ``solid`` - if True, render filled polygons; if False, render wireframe.
    - ``lid`` - if True (default), render the teapot lid; if False, omit the
      entire lid (the eight lid patches).
    - ``useGlut`` - if True, render with the legacy ``glutSolidTeapot``
      endpoint (when GLUT is available and not in shader mode), kept for
      comparison. Default False: use the NURBS-tessellated mesh.
    - ``steps`` - GLU domain-distance sampling for the tessellation; larger is
      finer. 0.0 (the default) picks the sampling from the camera distance
      instead. Around 4.0 gives facet sizes close to ``glutSolidTeapot``'s.
    """
    PROTO = 'Teapot'
    COMPONENT = ('OpenGLContext', 1)
    SINCE = '3.0'
    size = field.newField('size', 'SFFloat', 1, 1.0)
    solid = field.newField('solid', 'SFBool', 1, True)
    lid = field.newField('lid', 'SFBool', 1, True)
    useGlut = field.newField('useGlut', 'SFBool', 1, False)
    steps = field.newField('steps', 'SFFloat', 1, 0.0)

    # Approximate local bounding sphere of the unit (size=1) y-up teapot, used
    # only to pick a distance-LOD level; precision is not needed, and using an
    # estimate avoids forcing a tessellation just to measure the mesh.
    _UNIT_CENTER = (0.0, 0.0, 0.0)
    _UNIT_RADIUS = 1.9   # ~half-diagonal of the ~3.0 x 1.6 x 2.0 extent

    # Tessellated T2F_N3F_V3F arrays per sampling: {steps: (base, lid)}. Shared
    # across instances (the geometry is context-independent).
    _arrays: dict[float, tuple] = {}
    # Retry budget per sampling: the first render at a sampling can fail
    # for transient reasons (no current GL context); latching it off disabled the
    # teapot. Retry up to this many times before giving up on that sampling.
    _tessellate_attempts: dict[float, int] = {}
    _MAX_TESSELLATE_ATTEMPTS = 3

    # Shader-path GL resources per GL context and sampling:
    # {(gl context, steps): {'base_vao','base_count','lid_vao','lid_count'}}.
    #
    # Keyed by context as well as sampling because these are GL *names*, and a
    # name means something only in the context that issued it.  Keyed by
    # sampling alone, a second window drew through the first one's VAO -- which
    # is GL_INVALID_OPERATION at glBindVertexArray, and a teapot that never
    # appears.  The tessellated arrays (``_arrays``) are ordinary memory and
    # stay shared: it is only the upload that belongs to a context.
    _buffers: dict[tuple, dict] = {}

    # -- tessellation ------------------------------------------------------
    @classmethod
    def _ensure_tessellated(cls, steps: float) -> bool:
        """Tessellate the Bezier patches into vertex arrays at ``steps`` once."""
        entry = cls._arrays.get(steps)
        if entry is not None:
            return entry[0] is not None
        try:
            from OpenGLContext.scenegraph.teapot_nurbs import tessellate_teapot
            base, lid = tessellate_teapot(steps=steps)
            cls._arrays[steps] = (base, lid)
            return True
        except Exception as e:
            attempts = cls._tessellate_attempts.get(steps, 0) + 1
            cls._tessellate_attempts[steps] = attempts
            # Only give up permanently after repeated failures; a single failure
            # may be transient (no current GL context on the first frame), so let
            # a later render retry instead of disabling the sampling.
            if attempts >= cls._MAX_TESSELLATE_ATTEMPTS:
                log.error("Failed to tessellate teapot (steps %s) after %d attempts: %s",
                          steps, attempts, e)
                cls._arrays[steps] = (None, None)
            else:
                log.warning("Teapot tessellation (steps %s) attempt %d failed (will retry): %s",
                            steps, attempts, e)
            return False

    def _lod_level(self, mode: Any) -> int:
        """Distance-LOD level for this teapot, size-normalized (0 = finest)."""
        center = tuple(c * self.size for c in self._UNIT_CENTER)
        radius = self._UNIT_RADIUS * self.size
        return tessellationlod.lod_level(mode, center, radius)

    def _tessellation_steps(self, mode: Any = None) -> float:
        """GLU sampling this teapot's mesh is built at.

        The ``steps`` field when it is set, otherwise the sampling the distance
        LOD asks for.  Everything that builds or caches a mesh goes through
        here, so a node with ``steps`` set has one mesh at every distance.
        """
        if self.steps > 0:
            return float(self.steps)
        from OpenGLContext.scenegraph.teapot_nurbs import steps_for_level
        return steps_for_level(self._lod_level(mode))

    # -- instancing --------------------------------------------------------
    # Many shapes sharing one Teapot node (or the same size/lid) collapse into a
    # single instanced draw. The instanced mesh bakes one tessellation, so
    # instances give up the distance-LOD that the per-object path applies: a
    # field of instanced teapots pays the same vertex detail at every distance,
    # trading that for one draw call. The quadrics make the same trade; see
    # plans/INSTANCED-GEOMETRY.md.
    def instanceContentKey(self) -> tuple[Any, ...]:
        """Teapots of the same size/lid/solid/steps share one mesh -> one draw.

        ``size`` is folded into the instance mesh (the per-instance modelview
        carries only the scene transform); ``lid``/``solid`` change the mesh or
        its polygon mode, and ``steps`` changes its density, so each splits the
        batch.
        """
        return ('Teapot', round(float(self.size), 6),
                bool(self.lid), bool(self.solid),
                round(self._instance_steps(), 6))

    def _instance_steps(self) -> float:
        """Sampling the baked instance mesh (and the bounding volume) is built at.

        Instancing and bounding both need a mesh with no camera to ask, so a node
        with no ``steps`` of its own takes the finest sampling the LOD table
        offers.
        """
        if self.steps > 0:
            return float(self.steps)
        from OpenGLContext.scenegraph.teapot_nurbs import steps_for_level
        return steps_for_level(0)

    def _instanceArrays(self) -> Optional[tuple[Any, Any, Any]]:
        """Baked (positions, normals, texcoords) for the instanced mesh, or None.

        The mesh at :meth:`_instance_steps` with ``size`` folded into the
        positions, de-interleaved from the T2F_N3F_V3F arrays into the shader's
        separate-attribute layout. Returns None when tessellation is unavailable
        (no GLU / no context yet), matching the render path's own guard.
        """
        from OpenGLContext.scenegraph.teapot_nurbs import FLOATS_PER_VERTEX
        steps = self._instance_steps()
        if not self._ensure_tessellated(steps):
            return None
        base_array, lid_array = self._arrays[steps]
        chunks = [base_array]
        if self.lid and lid_array is not None:
            chunks.append(lid_array)
        chunks = [np.asarray(a, dtype='f') for a in chunks
                  if a is not None and len(a)]
        if not chunks:
            return None
        v = np.concatenate(chunks).reshape(-1, FLOATS_PER_VERTEX)
        positions = np.ascontiguousarray(v[:, 5:8] * self.size, dtype='f')
        normals = np.ascontiguousarray(v[:, 2:5], dtype='f')
        texcoords = np.ascontiguousarray(v[:, 0:2], dtype='f')
        return positions, normals, texcoords

    #: Fields the baked instance mesh is built from, so the cache is dropped
    #: when one of them moves.  Named here rather than inline so a test can ask
    #: what the mesh depends on instead of restating it.
    instanceGPU_depend_fields = ('size', 'lid', 'steps')

    def meshArrays(self) -> Any:
        """The teapot's triangles at its instanced tessellation; None where it cannot be made"""
        from OpenGLContext.scenegraph import meshdata  # noqa: PLC0415 meshdata reads the node path module
        found = self._instanceArrays()
        return None if found is None else meshdata.arrays(*found)

    def instanceGPU(self, mode: Any) -> Any:
        """Cached separate-VBO mesh-GPU (position/normal/texcoord) for instancing."""
        from OpenGLContext.passes.instancing import build_mesh_gpu
        arrays = self._instanceArrays()
        if arrays is None:
            return None
        positions, normals, texcoords = arrays
        return build_mesh_gpu(
            mode, self, positions=positions, normals=normals,
            texcoords=texcoords, indices=None, cache_key='instance_gpu',
            depend_fields=self.instanceGPU_depend_fields)

    def _apply_draw_state(self, mode: Any) -> None:
        """Cull backfaces for the instanced draw, as the single-draw path does.

        The tessellated mesh carries reversed interior faces coincident with the
        shell; culling backfaces keeps the exterior clean and shows the interior
        only through the mouth. The pass culls by default, but an earlier
        instanced group (a double-sided PBR mesh) may have disabled it, so the
        state is asked for explicitly rather than assumed.
        """
        from OpenGLContext.passes.instancing import set_cull_state
        set_cull_state(mode, True, FrontFace.CCW)

    # -- render dispatch ---------------------------------------------------
    def render(self, visible: int = 1, lit: int = 1, textured: int = 1,
               transparent: int = 0, mode: Any = None) -> None:
        """Render the Teapot.

        Uses the NURBS-tessellated mesh at :meth:`_tessellation_steps`.  The
        legacy GLUT endpoint is used only when useGlut is set, GLUT is available,
        and we are not in shader mode (GLUT's fixed-function teapot cannot render
        in a core profile).
        """
        shader_mode = mode is not None and getattr(mode, 'shader_mode', False)

        if self.useGlut and not shader_mode and _glut_teapot_available(mode):
            self._render_glut()
            return

        steps = self._tessellation_steps(mode)
        if not self._ensure_tessellated(steps):
            # Tessellation unavailable (e.g. no GLU / no current context yet).
            if not shader_mode and _glut_teapot_available(mode):
                self._render_glut()
            else:
                log.warning("Cannot render teapot: NURBS tessellation unavailable")
            return

        if shader_mode:
            self._render_shader(mode, steps)
        else:
            self._render_legacy(steps)

    def _render_glut(self) -> None:
        """Explicit legacy GLUT-based rendering (useGlut comparison option)."""
        compat = render_compat.current()
        compat.set_front_face(True)
        try:
            if not self.solid:
                compat.draw_wire_teapot(self.size)
            else:
                compat.draw_solid_teapot(self.size)
        finally:
            compat.set_front_face(False)

    # -- legacy fixed-function path ----------------------------------------
    def _render_legacy(self, steps: float) -> None:
        """Fixed-function rendering of the interleaved T2F_N3F_V3F arrays."""
        compat = render_compat.current()
        base_array, lid_array = self._arrays[steps]
        compat.push_attributes(StateGroup.ENABLE | StateGroup.POLYGON)
        # Exterior faces are CCW/outward; interior faces are the reversed copies.
        # Cull backfaces so each surface point shows its exterior from outside and
        # its interior (through the mouth) from inside, with no coincident-face
        # z-fighting.
        compat.enable(Feature.CULL_FACE)
        compat.set_cull_face(Face.BACK)
        compat.set_front_face(False)
        if not self.solid:
            compat.set_polygon_mode(True)
        try:
            if self.size != 1.0:
                compat.push_matrix()
                compat.scale(self.size, self.size, self.size)
            try:
                try:
                    self._draw_legacy_array(compat, base_array)
                    if self.lid:
                        self._draw_legacy_array(compat, lid_array)
                finally:
                    compat.disable_arrays(ArrayKind.VERTEX, ArrayKind.NORMAL)
            finally:
                if self.size != 1.0:
                    compat.pop_matrix()
        finally:
            compat.pop_attributes()

    @staticmethod
    def _draw_legacy_array(compat: Any, array: Any) -> None:
        from OpenGLContext.scenegraph.teapot_nurbs import FLOATS_PER_VERTEX
        if array is None or len(array) == 0:
            return
        compat.interleaved_arrays('T2F_N3F_V3F', array)
        compat.draw_arrays(Primitive.TRIANGLES, 0, len(array) // FLOATS_PER_VERTEX)

    # -- shader / core-profile path ----------------------------------------
    @classmethod
    def drop_buffers(cls) -> None:
        """Forget the vertex arrays belonging to the context now current.

        Their names die with it, and the next context the driver hands the same
        address would otherwise be given them to draw through.
        """
        context = cls._gl_context()
        for key in [key for key in cls._buffers if key[0] == context]:
            del cls._buffers[key]

    #: The identifier the buffers are keyed by; one implementation, in the
    #: module that owns the subject.
    _gl_context = staticmethod(contextresources.context_key)

    @classmethod
    def _initialize_buffers(cls, steps: float) -> bool:
        """Build VAOs/VBOs for the tessellated arrays at ``steps`` (shader path)."""
        key = (cls._gl_context(), steps)
        entry = cls._buffers.get(key)
        if entry is not None:
            return entry['base_vao'] is not None
        if not cls._ensure_tessellated(steps):
            return False
        base_array, lid_array = cls._arrays[steps]
        try:
            from OpenGLContext.scenegraph.teapot_nurbs import (
                FLOATS_PER_VERTEX, compute_tangents,
            )
            stride = FLOATS_PER_VERTEX * 4

            def make(array: Any) -> tuple[Any, int]:
                count = len(array) // FLOATS_PER_VERTEX
                if count == 0:
                    return None, 0
                vao = resources.create_vertex_array()
                buf = resources.create_buffer(BufferUsage.VERTEX, data=array)
                # Interleaved T2F_N3F_V3F: texcoord@0, normal@8, position@20 bytes.
                vao.attribute(LOC_TEXCOORD, buf, VertexFormat.FLOAT32X2, stride, 0)
                vao.attribute(LOC_NORMAL, buf, VertexFormat.FLOAT32X3, stride, 8)
                vao.attribute(LOC_POSITION, buf, VertexFormat.FLOAT32X3, stride, 20)
                # Tangents in their own VBO, for PBR normal/bump mapping; the lit
                # shader does not declare the input and ignores it.
                tbuf = resources.create_buffer(BufferUsage.VERTEX, data=compute_tangents(array))
                vao.attribute(LOC_TANGENT, tbuf, VertexFormat.FLOAT32X4)
                vao.unbind()
                buf.unbind()
                return vao, count

            base_vao, base_count = make(base_array)
            lid_vao, lid_count = make(lid_array)
            # One record shape from both branches: the failure record below
            # writes the same keys, so nothing reading one has to know which
            # branch wrote it.  The buffers are not kept; their names die with the
            # context, and storing a name nothing manages invites the belief
            # that something does.
            cls._buffers[key] = {
                'base_vao': base_vao, 'base_count': base_count,
                'lid_vao': lid_vao, 'lid_count': lid_count,
            }
            log.debug("Teapot buffers (steps %s) initialized: %d base, %d lid vertices",
                      steps, base_count, lid_count)
            return base_vao is not None
        except Exception as e:
            log.error("Failed to initialize teapot buffers (steps %s): %s", steps, e)
            cls._buffers[key] = {'base_vao': None, 'base_count': 0,
                                 'lid_vao': None, 'lid_count': 0}
            return False

    def _render_shader(self, mode: Any, steps: float) -> None:
        """Shader-based rendering using the tessellated mesh at ``steps``."""
        if not self._initialize_buffers(steps):
            log.warning("Cannot render teapot: buffers not initialized")
            return

        shader_program = getattr(mode, 'shader_program', None)
        if shader_program is None or shader_program.program is None:
            log.warning("Cannot render teapot: no shader program")
            return

        bufs = self._buffers[(self._gl_context(), steps)]

        def draw() -> None:
            # Interior faces are the reversed copies of the shell; cull backfaces
            # so exterior shows from outside and interior through the mouth,
            # without coincident-face z-fighting. Through the pass's record of
            # the cull state, which turns the front face over under a mirror.
            apply_winding_cull(mode, True, True)
            if not self.solid:
                immediate.polygon_mode(PolygonMode.LINE)
            self._draw_shader_array(bufs['base_vao'], bufs['base_count'])
            if self.lid:
                self._draw_shader_array(bufs['lid_vao'], bufs['lid_count'])
            if not self.solid:
                immediate.polygon_mode(PolygonMode.FILL)

        self._with_scaled_matrix(mode, shader_program, draw)

    def _with_scaled_matrix(self, mode: Any, shader_program: Any,
                            draw: Callable[[], None]) -> None:
        """Run ``draw`` with ``size`` folded into the modelview, then restore it.

        ``size`` matches glutSolidTeapot's scale argument and is applied here
        rather than baked into the mesh, so every ``size`` shares one cached
        tessellation.

        The scale goes on the model side of the modelview -- these are
        row-vector matrices, so a point reaches it first -- which is what makes
        it scale the pot. On the other side it would scale eye space instead,
        where a perspective divide cancels it in x and y and leaves only the
        depth changed: the pot would look right and cast the shadow of a pot
        standing somewhere else.
        """
        if self.size == 1.0:
            draw()
            return
        base_mv = mode.matrix.copy()
        scale = np.array([
            [self.size, 0, 0, 0],
            [0, self.size, 0, 0],
            [0, 0, self.size, 0],
            [0, 0, 0, 1],
        ], dtype=np.float32)
        shader_program.set_matrices(np.dot(scale, base_mv), mode.projection)
        try:
            draw()
        finally:
            shader_program.set_matrices(base_mv, mode.projection)

    @staticmethod
    def _draw_shader_array(vao: Any, count: int) -> None:
        if vao is None or count == 0:
            return
        vao.bind()
        draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, count)
        vao.unbind()

    # -- bounding volume ---------------------------------------------------
    def _mesh_aabb(self) -> Optional[tuple[Any, Any]]:
        """(min, max) corner of the tessellated unit teapot, or None.

        Computed from the T2F_N3F_V3F vertex arrays already in memory rather than
        eyeballed extents that risk frustum-culling the visible teapot.  Returns
        None when tessellation is unavailable.
        """
        steps = self._instance_steps()
        if not self._ensure_tessellated(steps):
            return None
        base_array, lid_array = self._arrays[steps]
        chunks = []
        from OpenGLContext.scenegraph.teapot_nurbs import FLOATS_PER_VERTEX
        for arr in (base_array, lid_array):
            if arr is None:
                continue
            # T2F_N3F_V3F -> position is the last 3 of each 8-float vertex.
            v = np.asarray(arr, dtype='f').reshape(-1, FLOATS_PER_VERTEX)[:, 5:8]
            if len(v):
                chunks.append(v)
        if not chunks:
            return None
        allv = np.concatenate(chunks, axis=0)
        return allv.min(axis=0), allv.max(axis=0)

    def boundingVolume(self, mode: Any) -> Any:
        """Create a bounding-volume object for this node."""
        from OpenGLContext.scenegraph import boundingvolume
        current = boundingvolume.getCachedVolume(self)
        if current:
            return current
        aabb = self._mesh_aabb()
        if aabb is not None:
            lo, hi = aabb
            box = boundingvolume.AABoundingBox(
                size=[float((hi[i] - lo[i]) * self.size) for i in range(3)],
                center=[float((hi[i] + lo[i]) * 0.5 * self.size) for i in range(3)],
            )
        else:
            # Fallback when tessellation isn't available yet: eyeballed extents of
            # the unit y-up teapot (spout+handle span ~x3.0, ~y1.6, ~z2.0), scaled.
            box = boundingvolume.AABoundingBox(
                size=[self.size * 3.0, self.size * 1.6, self.size * 2.0])
        return boundingvolume.cacheVolume(
            self, box, ((self, 'size'), (self, 'steps')))


contextresources.on_context_lost(Teapot.drop_buffers)
components.register(Teapot)
