"""Triangle-mesh geometry for PBR / glTF assets.

Holds raw vertex attribute arrays (position, normal, texcoord, optional tangent)
and an optional index buffer, and renders them through the bound shader program
at the attribute locations :mod:`OpenGLContext.scenegraph.vertexsemantics`
declares. Because those locations are the same in every conforming program, the
one VAO built here serves the lit pass, the unlit pass and the shadow depth pass
alike.

The pass binds the program and sets matrices before calling ``render``; this node
only sets up the VAO and issues the draw.
"""
from __future__ import annotations

from OpenGLContext.render import compat as render_compat
from OpenGLContext.render import immediate, resources
from OpenGLContext.render.compat import ArrayKind, Feature, MaterialComponent, Primitive
from OpenGLContext.render.device import BufferUsage, FrontFace, IndexFormat, PrimitiveTopology
import logging
import weakref
from collections.abc import Callable
from dataclasses import dataclass, field as dataclass_field
from typing import Any, Optional, cast

import numpy as np
from pydispatch import dispatcher
from vrml import node, field
from vrml.x3d import nodes as x3d
from OpenGLContext import renderoptions
from OpenGLContext.scenegraph import boundingvolume
from OpenGLContext.scenegraph import vertexsemantics
from OpenGLContext.scenegraph.skinstate import SKIN_STATE
from OpenGLContext.multiview.strategy import draw_arrays, draw_elements, drawn_primitive
from OpenGLContext.passes.instancing import reset_cull_state, set_cull_state
from OpenGLContext.scenegraph.geometryarrays import (
    FLOAT_ROWS, GeometryArrays, NamedArray, VertexArray, bind_named, report_missing_inputs,
)
from OpenGLContext.scenegraph.winding import front_face


log = logging.getLogger(__name__)

#: The primitive modes a mesh names its geometry by, and the index width it is drawn with: glTF's numbers.
TRIANGLES = PrimitiveTopology.TRIANGLE_LIST.mode
TRIANGLE_STRIP = PrimitiveTopology.TRIANGLE_STRIP.mode
TRIANGLE_FAN = PrimitiveTopology.TRIANGLE_FAN.mode
POINTS = PrimitiveTopology.POINT_LIST.mode
LINES = PrimitiveTopology.LINE_LIST.mode
LINE_LOOP = PrimitiveTopology.LINE_LOOP.mode
LINE_STRIP = PrimitiveTopology.LINE_STRIP.mode
UINT32 = IndexFormat.UINT32.component_type


@dataclass(eq=False)
class _Buffers:
    """The buffers of a mesh: its index buffer, one for each attribute it has, and those a shader reads by name

    Made without GL (:func:`_make_buffers`): an array buffer makes its GL buffer and fills it the first time it is
    bound, on whichever thread binds it, so a mesh's buffers can be bound once on an upload thread and
    again, with nothing to copy, on the render thread.
    """

    index: Any
    #: (array name on the mesh, vertex semantic, components, the buffer)
    attributes: list[tuple[str, str, int, Any]] = dataclass_field(default_factory=list)
    named: tuple[NamedArray, ...] = ()

    def upload(self) -> None:
        """Make the buffers and fill them, with a context current"""
        buffers = [buf for _name, _semantic, _size, buf in self.attributes]
        buffers.extend(named.buffer for named in self.named)
        if self.index is not None:
            buffers.append(self.index)
        for buf in buffers:
            buf.bind()
            buf.unbind()


@dataclass(eq=False)
class _Prepared:
    """A mesh's buffers as an upload thread made them, and the context group they are in"""

    buffers: _Buffers
    identity: Any


def _make_buffers(mesh: Any) -> _Buffers:
    """The buffers ``mesh`` is drawn from, with none made in the GL yet"""
    indexed = mesh.indices is not None
    buffers = _Buffers(resources.array_buffer(mesh.indices, BufferUsage.INDEX) if indexed else None)
    for name, semantic, size in _MeshGPU._ATTRS:
        # Optional attributes (e.g. a second UV set) may be absent on simpler
        # mesh types such as the quadric/IFS _ArrayMesh; treat missing as None.
        data = getattr(mesh, name, None)
        if data is not None:
            buffers.attributes.append((name, semantic, size, resources.array_buffer(data)))
    #: The vertex attributes a shader reads by name, each in a buffer of its own.
    buffers.named = tuple(
        NamedArray(name, resources.array_buffer(values), values.shape[1], locations)
        for name, values, locations in getattr(mesh, 'vertex_attributes', ()))
    return buffers


class _MeshGPU(object):
    """Per-context GPU resources for a :class:`PBRMesh` (built once, reused).

    Builds the array buffers and a vertex array that records the attribute
    pointers and (for indexed meshes) the element-buffer binding, so drawing a
    frame is just binding the vertex array and a draw call. Held by the scenegraph
    cache; the buffers are released by their own finalisers when this object is
    collected, and the VAO id is freed in ``release``.
    """

    # Deform counter of the arrays last uploaded to the dynamic VBOs; the cache in
    # PBRMesh._gpu re-uploads when it lags the node's :attr:`PBRMesh.deform_version`.
    _uploaded_morph_version: int = 0

    #: (array name on the mesh, vertex semantic, components). The location each
    #: semantic is read at comes from the table, so this says only what the mesh
    #: has and what it means.
    _ATTRS = (
        ('positions', 'POSITION', 3),
        ('normals', 'NORMAL', 3),
        ('texcoords', 'TEXCOORD_0', 2),
        ('tangents', 'TANGENT', 4),
        ('colors', 'COLOR_0', 4),
        ('texcoords1', 'TEXCOORD_1', 2),
        ('texcoords3d', 'TEXCOORD_3D', 4),
        ('skin_joint_floats', 'JOINTS_0', 4),
        ('skin_weights', 'WEIGHTS_0', 4),
    )

    def __init__(self, mesh: Any, pending_deletes: Optional[list[Any]] = None, pools: Any = None) -> None:
        # Shared per-context list the finalizer hands its VAO id to; deleted at a
        # safe point by PBRMesh.flush_pending_deletes. A list, not
        # the context, so this GPU object never keeps a context alive.
        self._pending_deletes = pending_deletes
        #: The VAO's name, or 0 -- which is what GL itself means by "none", and
        #: what this holds once the object has been released.
        self.vao: int = 0
        #: The vertex array object whose name :attr:`vao` is; None for a pooled mesh and once released.
        self.vertex_array: Optional[resources.VertexArrayObject] = None
        # Persistent instanced-draw resources, built lazily by the instancing
        # module's draw path and reused across frames (no per-frame VAO/VBO churn).
        # The instance VBO is a self-finalizing vbo.VBO; the VAO id is reclaimed
        # here, like ``self.vao``.
        self._instance_vao = None
        self._instance_vbo = None
        self.indexed = mesh.indices is not None
        self.count = len(mesh.indices) if self.indexed else len(mesh.positions)
        self.draw_mode = int(getattr(mesh, 'draw_mode', TRIANGLES))
        self.idx_vbo = None
        #: Where the mesh is in a shared pool, when it is drawn from one; None for a mesh with buffers of its own.
        self.slot: Any = None
        #: Whether :meth:`PBRMesh.render` has drawn the mesh, which checks its arrays against the program.
        self.drawn = False
        self.attr_layout: list[tuple[Any, int, int]] = []  # (vbo, location, size) recorded into the VAO
        # name -> VBO for the attributes a morph deform re-uploads in place. The
        # VAO records the attribute *binding* (buffer id + pointer), so updating
        # the buffer's contents keeps the VAO valid -- no re-specification needed.
        self.dyn: dict[str, Any] = {}
        #: semantic -> VertexArray, for anything that needs to know what this
        #: mesh can feed a shader (see ``geometryarrays.report_missing_inputs``).
        self.arrays: dict[str, Any] = {}
        self.named: tuple[NamedArray, ...] = ()
        if pools is not None and self._pooled(mesh, pools):
            return
        buffers = self._buffers_of(mesh)
        self.idx_vbo = buffers.index
        for name, semantic, size, buf in buffers.attributes:
            loc = vertexsemantics.location(semantic)
            self.attr_layout.append((buf, loc, size))
            self.arrays[semantic] = VertexArray(buf, size)
            if name in ('positions', 'normals', 'tangents'):
                if getattr(mesh, 'deforms_vertices', False):
                    self.dyn[name] = buf
            elif name == 'texcoords' and getattr(mesh, 'deforms_texcoords', False):
                # Only where the mesh says its UVs move: a skinned character's
                # never do, and re-uploading them every frame is pure waste.
                self.dyn[name] = buf

        self.named = buffers.named

        vertex_array = self.vertex_array = resources.create_vertex_array()
        self.vao = vertex_array.id
        self._bind_attributes(vertex_array)
        if self.idx_vbo is not None:
            vertex_array.set_index_buffer(self.idx_vbo)  # recorded in the VAO's element-buffer binding
        vertex_array.unbind()
        for buf, _loc, _size in self.attr_layout:
            buf.unbind()
        if self.idx_vbo is not None:
            self.idx_vbo.unbind()

    @staticmethod
    def _buffers_of(mesh: Any) -> _Buffers:
        """The buffers an upload thread made for ``mesh`` when they are in this context's group; else new ones

        A prepared set is used once: the GPU object owns it from here.
        """
        prepared = getattr(mesh, '_prepared', None)
        if prepared is not None:
            mesh._prepared = None
            if prepared.identity is resources.context_identity():
                found: _Buffers = prepared.buffers
                return found
        return _make_buffers(mesh)

    def _pooled(self, mesh: Any, pools: Any) -> bool:
        """Put the mesh's vertices in a shared pool; whether they went in

        Only a static, indexed triangle mesh with no skin, no morph and no attributes of its own to name is.
        """
        if (not getattr(mesh, 'static', False) or not self.indexed or self.draw_mode != TRIANGLES
                or getattr(mesh, 'deforms_vertices', False) or getattr(mesh, 'deforms_texcoords', False)
                or getattr(mesh, 'skin_joints', None) is not None or getattr(mesh, 'vertex_attributes', ())
                or getattr(mesh, 'is_deformable', False)):
            return False
        layout = []
        arrays = {}
        for name, semantic, size in self._ATTRS:
            if name in ('skin_joint_floats', 'skin_weights'):
                continue
            data = getattr(mesh, name, None)
            if data is None:
                continue
            layout.append((name, vertexsemantics.location(semantic), size))
            arrays[name] = data
        slot = pools.add(tuple(layout), arrays, mesh.indices)
        if slot is None:
            return False
        self.slot = slot
        self.arrays = {semantic: VertexArray(None, size) for name, semantic, size in self._ATTRS if name in arrays}
        return True

    def unchecked(self, program: int, owner: Any) -> bool:
        """Whether these arrays have not yet been checked against ``program``; now they have.

        :func:`~OpenGLContext.scenegraph.geometryarrays.report_missing_inputs`
        is asked once per program rather than on every draw. ``owner`` is the
        set of programs ``program`` belongs to (the pass's shader program),
        held weakly: GL gives a deleted program's name to the next one made,
        and a pass built again checks its own programs afresh.
        """
        checked = self.__dict__.get('_checked')
        if checked is None:
            checked = self.__dict__['_checked'] = weakref.WeakKeyDictionary()
        seen = checked.setdefault(owner, set())
        if program in seen:
            return False
        seen.add(program)
        return True

    def vertexArrays(self) -> Any:
        """What this mesh offers a shader, in the engine's common description."""
        return GeometryArrays(
            self.arrays, self.count, self.draw_mode,
            indices=self.idx_vbo if self.indexed else None,
            index_type=UINT32,
        )

    def _bind_attributes(self, vertex_array: resources.VertexArrayObject) -> None:
        for buf, loc, size in self.attr_layout:
            vertex_array.attribute(loc, buf, FLOAT_ROWS[size])
        bind_named(self.named, vertex_array)

    def _draw_elements(self, mode: Any = None) -> None:
        if self.indexed:
            draw_elements(mode, self.draw_mode, self.count, UINT32, None)
        else:
            draw_arrays(mode, self.draw_mode, 0, self.count)

    def update_dynamic(self, mesh: Any) -> None:
        """Re-upload the deformed vertex buffers in place.

        Which buffers those are was decided when they were built: positions,
        normals and tangents always, texture coordinates only for a mesh whose
        UVs move.
        """
        for name, buf in self.dyn.items():
            data = getattr(mesh, name)
            if data is None:
                continue
            array = np.ascontiguousarray(data, dtype=np.float32)
            # The same size as the store the buffer has is written into it, not made again.
            buf.update(array)
            buf.unbind()

    def draw(self, mode: Any = None) -> None:
        """Draw the mesh; ``mode`` says whether a shared multi-view draw is in progress.

        A mesh in a pool is held, while the pass is queueing draws, to be made with the ones beside it.
        """
        slot = getattr(self, 'slot', None)
        queue = getattr(getattr(mode, 'shader_program', None), 'drawQueue', None)
        if slot is not None:
            primitive = drawn_primitive(mode, self.draw_mode)
            if queue is not None and not getattr(mode, 'viewCopies', 0):
                queue.add(slot, primitive)
            else:
                if queue is not None:
                    queue.flush()
                slot.pool.draw([slot], primitive, int(getattr(mode, 'viewCopies', 0) or 0))
            return
        if queue is not None and queue.slots:
            queue.flush()
        vertex_array = self.vertex_array
        assert vertex_array is not None, 'a mesh with buffers of its own has a vertex array'
        vertex_array.bind()
        if self.draw_mode == POINTS:
            # let the vertex shader's gl_PointSize take effect (core profile)
            immediate.set_program_point_size(True)
            self._draw_elements(mode)
            immediate.set_program_point_size(False)
        else:
            self._draw_elements(mode)
        vertex_array.unbind()

    def release(self) -> None:
        """Delete the VAOs now, and give back the pool ranges. Only safe when the owning context is current."""
        slot = getattr(self, 'slot', None)
        if slot is not None:
            slot.release()
            self.slot = None
        for attr, empty in (('vao', 0), ('_instance_vao', None)):
            vao = getattr(self, attr, None)
            if vao:
                try:
                    resources.delete_vertex_arrays([vao])
                except Exception as err:
                    log.debug('Deleting vertex array %s failed: %s', vao, err)
                setattr(self, attr, empty)
        self.vertex_array = None

    def __del__(self) -> None:
        # Never call GL from a finalizer: GC can run this with no current context
        # (leaking the VAO) or with a *different* context current (deleting an
        # unrelated live VAO that happens to reuse this id). Hand the id to the
        # per-context queue instead; the pass deletes it next frame while the
        # right context is current.
        # getattr defaults: a _MeshGPU built via __new__ (tests) never ran __init__,
        # so the instance-VAO slot may be absent -- a finalizer must not raise.
        slot = getattr(self, 'slot', None)
        if slot is not None:
            self.slot = None
            slot.release()
        vao = getattr(self, 'vao', 0)
        ivao = getattr(self, '_instance_vao', None)
        self.vao = 0
        self._instance_vao = None
        pending = getattr(self, '_pending_deletes', None)
        if pending is not None:
            for v in (vao, ivao):
                if v:
                    try:
                        pending.append(v)
                    except Exception:
                        pass


#: Sent from a :class:`PBRMesh` when its own :attr:`~PBRMesh.appearance` is
#: set, with the new appearance as ``value``.
APPEARANCE_CHANGE_SIGNAL = 'PBRMesh.appearance'

#: Sent from a mesh the first time its vertices are written, which ends its being :attr:`PBRMesh.is_static`.
VERTICES_CHANGE_SIGNAL = 'PBRMesh.vertices'


def _line_index(mode: int, corners: np.ndarray) -> list[int]:
    """An IndexedLineSet's `coordIndex` for GL line `corners` drawn in `mode`"""
    if mode == LINES:
        pairs = corners[:len(corners) // 2 * 2].reshape(-1, 2)
        return cast('list[int]', np.concatenate([pairs, np.full((len(pairs), 1), -1)], axis=1).ravel().tolist())
    run = corners.tolist()
    if mode == LINE_LOOP and run:
        run.append(run[0])
    return run + [-1] if len(run) >= 2 else []


class PBRMesh(x3d.X3DGeometryNode):
    """Indexed triangle mesh with PBR vertex attributes."""
    PROTO = 'PBRMesh'

    #: Whether the application says the mesh never changes after it is made, so its vertices may be kept in a pool
    #: shared with other static meshes and drawn with the ones beside it in one call
    #: (:mod:`OpenGLContext.scenegraph.meshpool`). A world loaded in tiles sets it on each tile's meshes. None, the
    #: default, says nothing: the Vulkan and WebGPU pass then takes the mesh as static until its vertices are written
    #: (:attr:`is_static`). False keeps the mesh in buffers of its own from its first draw.
    static: Optional[bool] = None

    #: The buffers an upload thread made for this mesh (:meth:`prepare`), until its first draw takes them.
    _prepared: Optional[_Prepared] = None

    #: :meth:`depthDraw` writes the surface :meth:`render` draws, so the depth
    #: pre-pass may draw this mesh (:mod:`OpenGLContext.passes.depthprepass`).
    depthMatchesDraw: bool = True

    solid = field.newField('solid', 'SFBool', 1, True)
    #: What moves this mesh's surface on the card, for a mesh that is water: a
    #: :class:`~OpenGLContext.scenegraph.water.surface.WaterStyle`. ``Shape``
    #: reads it and :attr:`wave_time` off the geometry and hands them to the
    #: shader; a mesh with no style is not water and pays nothing.
    waveStyle = field.newField('waveStyle', 'SFNode', 1, node.NULL)

    #: The undeformed arrays, captured the first time anything wants to deform
    #: this mesh -- by morph targets, by skinning, or by a material's own
    #: surface deformer. None until then, which is also how a static mesh is
    #: told apart from a posed one.
    _base_positions: Any = None
    #: Whether a simulation writes this mesh's vertices (:meth:`set_vertices`).
    _simulated: bool = False
    _base_normals: Any = None
    _base_tangents: Any = None
    _base_texcoords: Any = None

    #: Whether the vertex shader skins this mesh rather than the CPU. Settled
    #: on the first draw, from what the renderer is configured for and what the
    #: driver can do; until then it is what the engine would prefer, so a mesh
    #: posed before it is ever drawn keeps the rest pose in its buffers rather
    #: than deforming arrays the shader is about to skin again.
    skin_on_gpu: bool = True
    _skin_path_settled: bool = False
    _skin_version: int = 0
    _uploaded_skin_version: int = 0
    _joint_bound_cache: Any = None
    #: Whether a compute shader owns this mesh's palette range.
    _skin_from_gpu: bool = False
    #: The mesh's slot in :data:`~OpenGLContext.scenegraph.skinstate.SKIN_STATE`, claimed by :attr:`skin_slot`; -1 before.
    _skin_slot: int = -1
    #: A mesh whose joint palette this one shares -- a figure's coarse level
    #: reading the range its fine level holds, since both are posed alike.
    _palette_peer: Any = None
    _palette_base: Optional[int] = None

    #: The point :attr:`positions` are relative to, double precision, where
    #: they were made from double-precision coordinates; None for none. The
    #: render pass places the mesh by it (:meth:`meshOrigin`).
    origin: Optional[np.ndarray] = None
    #: An X3D FogCoordinate's depth for each vertex, which fogs it in place of
    #: its distance (:mod:`~OpenGLContext.scenegraph.fogcoordinate`); None for none.
    fog_depths: Optional[np.ndarray] = None

    #: The glTF material variants this mesh's primitive maps, as a
    #: :class:`~OpenGLContext.loaders.gltf.variants.PrimitiveVariants`; None for
    #: none. ``GLTFScene.select_variant`` dresses the mesh from it, and the glTF
    #: writer writes it back as ``KHR_materials_variants`` mappings.
    materialVariants: Any = None

    #: The time, in seconds, :attr:`waveStyle` is evaluated at. A clock the
    #: frame advances rather than something authored, so it is an attribute
    #: and not a field.
    wave_time: float = 0.0

    #: The metres between the vertices of the mesh that carries :attr:`waveStyle`'s swell, which the wave is drawn to the limit of: a wave
    #: with fewer than four vertices to a wavelength fades out, and one with fewer than two is not drawn
    #: (:func:`~OpenGLContext.scenegraph.water.spectrum.carried`). 0 draws every wave.
    wave_spacing: float = 0.0

    @property
    def appearance(self) -> Any:
        """The mesh's own appearance, drawn with where its shape has none

        A mesh placed without a shape's appearance (water, a mesh drawn on its
        own, a mesh written to glTF) carries its material and alpha here, and
        ``sortKey`` classifies transparency from it. Setting it sends
        :data:`APPEARANCE_CHANGE_SIGNAL` from the mesh, so a memo of which
        shapes are mirrors sees the change.
        """
        return self._appearance

    @appearance.setter
    def appearance(self, value: Any) -> None:
        self._appearance = value
        dispatcher.send(signal=APPEARANCE_CHANGE_SIGNAL, sender=self, value=value)

    @property
    def material(self) -> Any:
        """Not an attribute of a mesh: its material is its appearance's"""
        raise AttributeError(
            'A PBRMesh has no material of its own; it is mesh.appearance.material')

    @material.setter
    def material(self, value: Any) -> None:
        raise AttributeError(
            'A PBRMesh has no material of its own; set mesh.appearance = '
            'Appearance(material=...)')

    @property
    def multiviewShared(self) -> bool:
        """Whether one draw of this mesh can serve every view that sees it.

        Triangles can: they draw with the pass's lit programs, whose geometry
        stage sends a triangle to several views. Points and lines are drawn
        once per view.
        """
        return self.draw_mode in (TRIANGLES, TRIANGLE_STRIP, TRIANGLE_FAN)

    def __init__(self, positions: Any = None, normals: Any = None, texcoords: Any = None,
                 tangents: Any = None, colors: Any = None, indices: Any = None,
                 solid: bool = True,
                 appearance: Any = None, morph_targets: Any = None,
                 skin_joints: Any = None, skin_weights: Any = None, texcoords1: Any = None,
                 texcoords3d: Any = None, draw_mode: int = TRIANGLES,
                 vertex_attributes: Any = (), unique: bool = False, **named: Any) -> None:
        super(PBRMesh, self).__init__(solid=solid, **named)
        #: Whether no other node repeats this mesh. The pass looks for meshes with the
        #: same arrays to draw as one instanced group, which means hashing every array of
        #: each mesh the first time it is drawn; a mesh that says it is unique is keyed by
        #: its node and not hashed. Terrain and streamed tiles are large, are made as the
        #: camera nears them and match nothing.
        self.unique = bool(unique)
        #: Vertex attributes a shader reads by name -- X3D's `attrib` nodes --
        #: as (name, one row a vertex, locations it takes) each.
        self.vertex_attributes: tuple[tuple[str, np.ndarray, int], ...] = tuple(
            (str(name), np.ascontiguousarray(values, dtype=np.float32), int(locations))
            for name, values, locations in vertex_attributes)
        # GL primitive mode (glTF primitive.mode == the GL enum): TRIANGLES for the
        # common case, or POINTS/LINES/LINE_LOOP/LINE_STRIP.
        self.draw_mode = int(draw_mode)
        # Set without the signal: nothing has remembered a mesh being made.
        self._appearance = appearance
        self.positions = self._farray(positions, 3)
        self.normals = self._farray(normals, 3)
        if (self.normals is None and self.positions is not None
                and self.draw_mode in (POINTS, LINES, LINE_LOOP, LINE_STRIP)):
            # A line or a point has no surface to face, and the shader will not
            # draw without a normal; +Z is what glTF's loader gives them too.
            self.normals = np.tile(np.array([0.0, 0.0, 1.0], np.float32), (len(self.positions), 1))
        self.texcoords = self._farray(texcoords, 2)
        self.texcoords1 = self._farray(texcoords1, 2)
        #: A 3D texture's coordinates (s, t, r, q), or None.
        self.texcoords3d = self._farray(texcoords3d, 4)
        self.tangents = self._farray(tangents, 4)
        self.colors = self._rgba(colors)
        self.indices = None if indices is None else np.asarray(indices, dtype=np.uint32).ravel()
        self._volume: Any = None
        self._init_deform(morph_targets, skin_joints, skin_weights)

    @staticmethod
    def _farray(a: Any, width: int) -> Optional[np.ndarray]:
        if a is None:
            return None
        a = np.asarray(a, dtype=np.float32)
        if a.ndim == 1:
            a = a.reshape(-1, width)
        return np.ascontiguousarray(a, dtype=np.float32)

    @classmethod
    def _rgba(cls, colors: Any) -> Optional[np.ndarray]:
        """Vertex colours as RGBA, widening RGB to it.

        glTF's COLOR_0 is VEC3 or VEC4, and a mesher with no transparency to
        express writes three. The attribute the shader reads is four wide
        either way, so a three-wide array is given an opaque alpha rather than
        handed over to be read past the end of.
        """
        widened = cls._farray(colors, 4)
        if widened is None or widened.shape[-1] == 4:
            return widened
        opaque = np.ones((len(widened), 4), dtype=np.float32)
        opaque[:, :widened.shape[-1]] = widened
        return opaque

    # -- deformation (morph targets + linear-blend skinning) ----------------
    def _init_deform(self, morph_targets: Any, skin_joints: Any, skin_weights: Any) -> None:
        """Store rest-pose base arrays and set up morph / skin state.

        A deformable mesh keeps immutable ``_base_*`` rest arrays; every frame the
        active weights (:meth:`set_morph_weights`) and joint matrices
        (:meth:`set_skin_matrices`) recompute ``positions``/``normals``/
        ``tangents`` as morph-then-skin (the glTF-defined order). :attr:`deform_version`
        moves on each change so each per-context GPU re-uploads when stale.
        """
        self.morph_targets: list[dict[str, Any]] = []
        self.morph_weights: Optional[np.ndarray] = None
        self.skin_joints: Any = None
        self.skin_joint_floats: Any = None
        self.skin_weights: Any = None
        self._skin_matrices: Any = None
        self._deform_version = 0
        self._skin_version = 0
        self._uploaded_skin_version = 0
        self._skin_path_settled = False
        self._skin_from_gpu = False
        self._joint_bound_cache = None
        #: A material's claim on this surface's shape -- see
        #: :meth:`set_surface_deformer`.  Distinct from morph and skin, which
        #: are the *mesh's* own animation; this is movement the thing painted
        #: on the mesh asks for, and it runs last.
        self._surface_deformer: Any = None
        skinned = skin_joints is not None and skin_weights is not None
        if not morph_targets and not skinned:
            return
        self._capture_rest_pose()
        for tgt in (morph_targets or []):
            entry: dict[str, Any] = {}
            for key, width in (('positions', 3), ('normals', 3), ('tangents', 3)):
                arr = tgt.get(key) if tgt else None
                if arr is not None:
                    entry[key] = self._farray(arr, width)
            self.morph_targets.append(entry)
        if self.morph_targets:
            self.morph_weights = np.zeros(len(self.morph_targets), dtype=np.float32)
        if skinned:
            j = np.asarray(skin_joints, dtype=np.uint32)
            w = np.asarray(skin_weights, dtype=np.float32)
            self.skin_joints = np.ascontiguousarray(j.reshape(-1, 4))
            # The same indices as floats, because that is what a GL 3.3 vertex
            # attribute carries without an integer-attribute pointer, and a
            # joint index is far inside what a float names exactly.
            self.skin_joint_floats = np.ascontiguousarray(
                self.skin_joints, dtype=np.float32)
            w = w.reshape(-1, 4)
            wsum = w.sum(axis=1, keepdims=True)
            wsum[wsum == 0] = 1.0
            self.skin_weights = np.ascontiguousarray(w / wsum, dtype=np.float32)

    def _capture_rest_pose(self) -> None:
        """Keep the undeformed arrays, so every frame deforms the *rest* pose.

        Deforming the last frame's result compounds: a one-unit wave walks the
        surface away over a few seconds.  Copies rather than references, so a
        deformer that writes in place cannot corrupt what it is handed next
        frame.
        """
        if self._base_positions is not None:
            return
        self._base_positions = None if self.positions is None else self.positions.copy()
        self._base_normals = None if self.normals is None else self.normals.copy()
        self._base_tangents = None if self.tangents is None else self.tangents.copy()
        self._base_texcoords = None if self.texcoords is None else self.texcoords.copy()

    def set_surface_deformer(self, deformer: Any) -> None:
        """Set what a *material* does to this surface's vertices, or None.

        ``deformer(positions, normals, texcoords)`` returns the three arrays
        moved, and is called afresh whenever :meth:`refresh_surface` is -- so a
        deformer that reads a clock is re-read rather than remembered.  It is
        always handed the rest pose (after any morph and skin), never its own
        last output.

        This is how a Quake `.shader`'s ``deformVertexes`` and ``tcMod turb``
        reach the geometry: the movement belongs to what is painted on the
        surface rather than to the mesh, so it is set by whoever built the
        material and runs after the mesh's own animation.

        Set it **before** the mesh is first drawn: whether the texture-coordinate
        buffer is uploaded as dynamic is decided when the GPU buffers are built
        (:attr:`deforms_texcoords`).
        """
        was_static = self.is_static
        self._capture_rest_pose()
        self._surface_deformer = deformer
        self._apply_deform(was_static)

    def refresh_surface(self) -> None:
        """Re-run the deform chain, picking up whatever the deformer now says."""
        if self._surface_deformer is not None:
            self._apply_deform()

    @property
    def deforms_texcoords(self) -> bool:
        """Whether this mesh's UVs move and so want a dynamic vertex buffer.

        Morphing and skinning never move UVs, so a skinned character does not
        pay to re-upload them; a surface with a ``tcMod turb`` on it does.
        """
        return self._surface_deformer is not None and self.texcoords is not None

    @property
    def deform_version(self) -> int:
        """A count that moves each time the mesh's vertex arrays are deformed.

        Morph weights, a pose skinned on the CPU and a material's surface
        deformer each move it; the GPU buffers are re-uploaded when it has
        moved since their last upload.
        """
        return self._deform_version

    @property
    def skin_matrices(self) -> Any:
        """The per-joint skin matrices last given to :meth:`set_skin_matrices`.

        A read-only (J, 4, 4) row-vector array, or None before the first pose
        or on a mesh with no skin.
        """
        if self._skin_matrices is None:
            return None
        view = self._skin_matrices.view()
        view.flags.writeable = False
        return view

    def skin_pose(self) -> Optional[tuple[Any, int]]:
        """The joint matrices last given to :meth:`set_skin_matrices` and their :attr:`skin_version`; None before the first pose.

        The array is the mesh's own, which a caller reads and does not write: :attr:`skin_matrices` is a read-only view of it, made
        on each read, and a renderer that asks for every figure of a crowd every frame takes this instead.
        """
        if self._skin_matrices is None:
            return None
        return self._skin_matrices, self._skin_version

    @property
    def skin_version(self) -> int:
        """A count that moves each time :meth:`set_skin_matrices` is given a pose.

        A renderer that keeps the matrices on the device writes them again when this has moved.
        """
        return self._skin_version

    @property
    def is_deformable(self) -> bool:
        """True when the mesh has morph targets or skin joints (per-frame CPU
        deform + dynamic VBO re-upload); a plain static mesh returns False."""
        return (bool(self.morph_targets) or self.skin_joints is not None
                or self._surface_deformer is not None or self._simulated)

    @property
    def is_static(self) -> bool:
        """Whether the mesh's vertices stay as they are: what :attr:`static` says, or where it is None whether nothing has written them.

        A mesh with morph targets, a skin or a surface deformer is not static, nor is one whose vertices have been
        written once. The first write of a mesh that was static sends :data:`VERTICES_CHANGE_SIGNAL` from it.
        """
        if self.static is not None:
            return self.static
        return self._deform_version == 0 and not self.is_deformable

    def _written(self, was_static: bool) -> None:
        """Count a write of the vertex arrays, and send the signal where it is the first of a mesh that ``was_static``"""
        self._volume = None
        self._deform_version += 1
        if was_static and not self.is_static:
            dispatcher.send(signal=VERTICES_CHANGE_SIGNAL, sender=self)

    @property
    def deforms_vertices(self) -> bool:
        """Whether this mesh's vertex arrays change and so want dynamic buffers.

        A skinned mesh drawn through the vertex shader's skinning does not: its
        buffers hold the rest pose for the life of the context, and the pose is
        a palette of matrices instead. Morph targets and a material's surface
        deformer both still move the vertices themselves.
        """
        if bool(self.morph_targets) or self._surface_deformer is not None or self._simulated:
            return True
        return self.skin_joints is not None and not self.skin_on_gpu

    def set_vertices(self, positions: Any, normals: Any = None, origin: Any = None,
                     tangents: Any = None) -> None:
        """Write vertex positions (V, 3), normals and tangents (V, 4) that a simulation moved, into the arrays.

        The arrays are written in place and keep their size, so the vertex
        buffers are written into rather than made again. The first write of a
        mesh that :attr:`is_static` is into copies, since a renderer may hold the
        arrays it has as those of other meshes too. ``origin`` is the
        point the positions are relative to (:attr:`origin`), None to leave
        it. Called before the mesh is first drawn, it is what makes the
        position, normal and tangent buffers ones that are written each change.
        """
        if self.positions is None:
            raise ValueError('a mesh with no positions has no vertices to move')
        was_static = self.is_static
        if was_static and self.static is None:
            self.positions = self.positions.copy()
            self.normals = None if self.normals is None else self.normals.copy()
            self.tangents = None if self.tangents is None else self.tangents.copy()
        self.positions[...] = np.asarray(positions, dtype=np.float32).reshape(self.positions.shape)
        if normals is not None:
            if self.normals is None:
                self.normals = np.zeros_like(self.positions)
            self.normals[...] = np.asarray(normals, dtype=np.float32).reshape(self.normals.shape)
        if tangents is not None:
            if self.tangents is None:
                self.tangents = np.zeros((len(self.positions), 4), dtype=np.float32)
            self.tangents[...] = np.asarray(tangents, dtype=np.float32).reshape(self.tangents.shape)
        if origin is not None:
            self.origin = np.asarray(origin, dtype='d').reshape(3)
        self._simulated = True
        self._written(was_static)

    def set_morph_weights(self, weights: Any) -> None:
        """Set morph-target weights and recompute the deformed mesh (CPU)."""
        if not self.morph_targets:
            return
        w = np.zeros(len(self.morph_targets), dtype=np.float32)
        src = np.asarray(weights, dtype=np.float32).ravel()
        w[:len(src)] = src[:len(w)]
        self.morph_weights = w
        self._apply_deform()

    def set_skin_matrices(self, matrices: Any) -> None:
        """Set the per-joint skin matrices (J,4,4 row-vector) for this frame.

        Where the vertex shader does the skinning, this is the whole of what a
        posed frame costs the mesh: the matrices are handed to the GPU as they
        are, and the vertex buffers -- which still hold the rest pose -- are
        left alone. Where it does not, the mesh is deformed here instead, and
        the deformed arrays are re-uploaded before the next draw.
        """
        if self.skin_joints is None:
            return
        self._skin_matrices = np.ascontiguousarray(matrices, dtype=np.float64)
        self._skin_version += 1
        SKIN_STATE.posed(self, self._skin_slot, self._skin_version)
        if self.skin_on_gpu:
            self._volume = None
            return
        self._apply_deform()

    def _apply_deform(self, was_static: bool = False) -> None:
        """Recompute positions/normals/tangents = skin(morph(base)); ``was_static`` says the mesh was :attr:`is_static` before the call that asks.

        A mesh the vertex shader skins keeps the morphed rest pose in its
        arrays, which the shader then poses.
        """
        pos, nrm, tan, uvs = self._deformed(skin=not self.skin_on_gpu)
        self.positions = None if pos is None else np.ascontiguousarray(pos, dtype=np.float32)
        self.normals = None if nrm is None else np.ascontiguousarray(nrm, dtype=np.float32)
        self.tangents = tan
        if uvs is not None:
            self.texcoords = np.ascontiguousarray(uvs, dtype=np.float32)
        self._written(was_static)

    def posed_positions(self) -> Any:
        """Where this mesh's vertices are in the pose it was last given.

        The vertex arrays of a mesh the shader skins hold the rest pose for the
        life of the context, which is the point of skinning there -- so a caller
        that wants the *posed* vertices rather than a picture of them, to
        measure a reach or to test a pose, asks for them here and is given a
        fresh array. Under the CPU deform this is what ``positions`` already
        holds.
        """
        if not self.is_deformable:
            return self.positions
        return self._deformed()[0]

    def _deformed(self, skin: bool = True) -> tuple:
        """(positions, normals, tangents, texcoords) = surface(skin(morph(base))).

        ``skin`` false leaves the skin out: what the shader is handed to pose.
        """
        pos = None if self._base_positions is None else self._base_positions.astype(np.float64)
        nrm = None if self._base_normals is None else self._base_normals.astype(np.float64)
        tan = None if self._base_tangents is None else self._base_tangents.copy()
        # 1) morph: base + sum_i weight_i * target_i
        if self.morph_weights is not None:
            for wi, tgt in zip(self.morph_weights, self.morph_targets, strict=True):
                if wi == 0.0:
                    continue
                if pos is not None and 'positions' in tgt:
                    pos += wi * tgt['positions']
                if nrm is not None and 'normals' in tgt:
                    nrm += wi * tgt['normals']
                if tan is not None and 'tangents' in tgt:
                    tan[:, :3] += wi * tgt['tangents']
        # 2) skin: linear blend of the per-vertex weighted joint matrices
        if (skin and self._skin_matrices is not None and self.skin_joints is not None
                and pos is not None):
            mats = self._skin_matrices                      # (J,4,4) row-vector
            per_vertex = np.einsum(
                'nk,nkij->nij', self.skin_weights, mats[self.skin_joints])  # (N,4,4)
            ph = np.concatenate([pos, np.ones((len(pos), 1))], axis=1)      # (N,4)
            pos = np.einsum('ni,nij->nj', ph, per_vertex)[:, :3]
            if nrm is not None:
                nrm = np.einsum('ni,nij->nj', nrm, per_vertex[:, :3, :3])
            if tan is not None:
                tan[:, :3] = np.einsum('ni,nij->nj', tan[:, :3].astype(np.float64),
                                       per_vertex[:, :3, :3]).astype(np.float32)
        # 3) the material's own claim on the surface, last, on the posed mesh.
        uvs = None if self._base_texcoords is None else self._base_texcoords.copy()
        if self._surface_deformer is not None:
            moved = self._surface_deformer(
                None if pos is None else pos.copy(),
                None if nrm is None else nrm.copy(), uvs)
            if moved is not None:
                # A deformer that returns nothing usable costs its effect, not
                # the surface: content is not always well formed.
                pos, nrm, uvs = moved
        if nrm is not None:
            lens = np.linalg.norm(nrm, axis=1, keepdims=True)
            lens[lens == 0] = 1.0
            nrm = nrm / lens
        return pos, nrm, tan, uvs

    def meshOrigin(self) -> Optional[np.ndarray]:
        """:attr:`origin`: the point the positions are relative to, or None"""
        return self.origin

    def meshVolume(self, mode: Any = None) -> Any:
        """The bounds of the positions as they are, relative to :attr:`origin`"""
        return self.boundingVolume(mode)

    # -- X3D -----------------------------------------------------------------
    def x3dEquivalent(self) -> Any:
        """The standard X3D geometry the X3D writers write in this mesh's place

        Triangles (of any of the three triangle modes) are an
        ``IndexedTriangleSet`` with a ``Coordinate``, and a ``Normal``,
        ``Tangent``, ``Color`` (``ColorRGBA`` where an alpha is not 1) and
        texture coordinates where the mesh has them: a ``TextureCoordinate``,
        or a ``MultiTextureCoordinate`` whose entries' ``mapping`` labels are
        ``TEXCOORD_0``, ``TEXCOORD_1`` and, for 3D coordinates, a
        ``TextureCoordinate4D``. A shader's vertex attributes are
        ``FloatVertexAttribute`` nodes in ``attrib``. Points are a
        ``PointSet`` and lines an ``IndexedLineSet``. A deformed mesh is
        written in its rest pose; morph targets and skin weights are not
        written.
        """
        positions = self._rest(self.positions, '_base_positions')
        coord = x3d.Coordinate(point=np.zeros((0, 3), np.float32) if positions is None
                               else positions)
        colors = None
        if self.colors is not None:
            colors = (x3d.Color(color=self.colors[:, :3]) if np.all(self.colors[:, 3] == 1.0)
                      else x3d.ColorRGBA(color=self.colors))
        count = 0 if positions is None else len(positions)
        corners = (np.arange(count, dtype=np.int64) if self.indices is None
                   else self.indices.astype(np.int64))
        if self.draw_mode == POINTS:
            return x3d.PointSet(coord=coord, color=colors)
        if self.draw_mode in (LINES, LINE_STRIP, LINE_LOOP):
            return x3d.IndexedLineSet(coord=coord, color=colors, colorPerVertex=True,
                                      coordIndex=_line_index(self.draw_mode, corners))
        from OpenGLContext.scenegraph import composedgeometry  # noqa: PLC0415 beside meshArrays
        if self.draw_mode == TRIANGLE_STRIP:
            corners = corners[composedgeometry.strips([len(corners)])]
        elif self.draw_mode == TRIANGLE_FAN:
            corners = corners[composedgeometry.fans([len(corners)])]
        normals = self._rest(self.normals, '_base_normals')
        tangents = self._rest(self.tangents, '_base_tangents')
        return x3d.IndexedTriangleSet(
            coord=coord, index=corners.ravel(), solid=bool(self.solid), ccw=True,
            normalPerVertex=True, colorPerVertex=True, color=colors,
            normal=x3d.Normal(vector=normals) if normals is not None else None,
            tangent=x3d.Tangent(vector=tangents) if tangents is not None else None,
            texCoord=self._x3dCoordinates(),
            attrib=[x3d.FloatVertexAttribute(name=name, numComponents=values.shape[1],
                                             value=values.ravel())
                    for name, values, _locations in self.vertex_attributes])

    def _rest(self, current: Any, base: str) -> Any:
        """The rest-pose copy of an array where the mesh has been deformed, else the array"""
        rest = getattr(self, base, None)
        return current if rest is None else rest

    def _x3dCoordinates(self) -> Any:
        """The texture coordinate node of :meth:`x3dEquivalent`, or None"""
        texcoords = self._rest(self.texcoords, '_base_texcoords')
        sets = [values for values in (texcoords, self.texcoords1) if values is not None]
        if self.texcoords3d is None and len(sets) <= 1:
            return x3d.TextureCoordinate(point=sets[0]) if sets else None
        entries: list[Any] = [x3d.TextureCoordinate(point=values, mapping='TEXCOORD_%d' % number)
                              for number, values in enumerate(sets)]
        if self.texcoords3d is not None:
            entries.append(x3d.TextureCoordinate4D(point=self.texcoords3d))
        return x3d.MultiTextureCoordinate(texCoord=entries)

    # -- bounding volume (frustum culling + shadow occluder points) ---------
    def meshArrays(self) -> Any:
        """The mesh's triangles as they stand; None for a mesh of lines or points"""
        from OpenGLContext.scenegraph import meshdata  # noqa: PLC0415 meshdata reads the node path module
        from OpenGLContext.scenegraph import composedgeometry  # noqa: PLC0415 beside meshdata
        if (self.draw_mode not in (TRIANGLES, TRIANGLE_STRIP, TRIANGLE_FAN)
                or self.positions is None):
            return None
        corners = (np.arange(len(self.positions), dtype=np.int64) if self.indices is None
                   else self.indices.astype(np.int64))
        if self.draw_mode == TRIANGLE_STRIP:
            corners = corners[composedgeometry.strips([len(corners)])]
        elif self.draw_mode == TRIANGLE_FAN:
            corners = corners[composedgeometry.fans([len(corners)])]
        return meshdata.arrays(self.positions, self.normals, self.texcoords, self.colors,
                               indices=corners, texcoords1=self.texcoords1, tangents=self.tangents,
                               texcoords3d=self.texcoords3d)

    def boundingVolume(self, mode: Any = None) -> Any:
        if self._volume is None:
            if self.positions is None or not len(self.positions):
                self._volume = boundingvolume.BoundingVolume()
            elif self.skin_on_gpu and self._skin_matrices is not None:
                self._volume = (self._posed_volume() if self.bounded_by_joints()
                                else boundingvolume.AABoundingBox.fromPoints(self.posed_positions()))
            else:
                self._volume = boundingvolume.AABoundingBox.fromPoints(self.positions)
        return self._volume

    def adopt_bounding_volume(self, positions: Any, volume: Any) -> None:
        """Keep ``volume``, measured from ``positions`` on another thread, as the mesh's bounds where it has none and its positions are still those."""
        if self._volume is None and self.positions is positions:
            self._volume = volume

    def bounded_by_joints(self) -> bool:
        """Whether the joints alone place the vertices (no morph, surface deformer or simulation moves them as well), so that the pose bounds the mesh (:meth:`posed_extent`)."""
        return not (self.morph_targets or self._surface_deformer is not None or self._simulated)

    def posed_extent(self) -> Optional[tuple[Any, Any]]:
        """The low and high corners of a box that holds the mesh in the pose it was last given, from its joints alone.

        Every vertex the pose moves is moved by a joint that reaches it, so the sphere around **that joint's own**
        rest-pose vertices, carried by the joint's matrix, contains it. The union over the joints is therefore a bound
        on the posed mesh, and a close one: a joint reaches a hand or a shin, not the whole body. It costs one small
        matrix product a frame rather than skinning the mesh a second time. None where the mesh has no pose or is
        placed by more than its joints (:meth:`bounded_by_joints`).

        The vertex arrays of a mesh the shader poses hold the rest pose, so bounding *them* would put a figure's
        bounds where it was modelled rather than where it is, which culls a body its animation has carried out of the
        box and misleads everything else that reads a scene's extent, the image-based lighting included.
        """
        matrices = self._skin_matrices
        if matrices is None or self.skin_joints is None or not self.bounded_by_joints():
            return None
        centres, radii, used = self.joint_reach()
        count = min(len(matrices), len(centres))
        if not count or not used[:count].any():
            rest = np.asarray(self.positions, dtype=np.float64)
            return rest.min(axis=0), rest.max(axis=0)
        live = np.flatnonzero(used[:count])
        homogeneous = np.concatenate([centres[live], np.ones((len(live), 1))], axis=1)
        moved = np.einsum('ji,jik->jk', homogeneous, matrices[live])[:, :3]
        reach = radii[live][:, None]
        return (moved - reach).min(axis=0), (moved + reach).max(axis=0)

    def _posed_volume(self) -> Any:
        """Bounds for a mesh whose vertices the shader poses, not the CPU (:meth:`posed_extent`)."""
        low, high = self.posed_extent() or (None, None)
        return boundingvolume.AABoundingBox.fromPoints(np.array([low, high]))

    def joint_reach(self) -> tuple[Any, Any, Any]:
        """Per joint: the centre and radius of the rest vertices it reaches, and whether it reaches any.

        Worked out once from the bind pose, which is all it depends on.  The box a joint's matrix carries about its centre,
        by its radius, holds those vertices in any pose (:meth:`posed_extent`).
        """
        if self._joint_bound_cache is None:
            base = (self._base_positions if self._base_positions is not None
                    else self.positions)
            rest = np.asarray(base).astype('d')
            count = int(self.skin_joints.max()) + 1 if len(self.skin_joints) else 0
            low = np.full((count, 3), np.inf)
            high = np.full((count, 3), -np.inf)
            for column in range(self.skin_joints.shape[1]):
                reached = self.skin_weights[:, column] > 0
                if not reached.any():
                    continue
                index = self.skin_joints[reached, column]
                np.minimum.at(low, index, rest[reached])
                np.maximum.at(high, index, rest[reached])
            used = np.isfinite(low).all(axis=1)
            centres = np.zeros((count, 3))
            radii = np.zeros(count)
            centres[used] = (low[used] + high[used]) / 2.0
            radii[used] = np.linalg.norm(high[used] - low[used], axis=1) / 2.0
            self._joint_bound_cache = (centres, radii, used)
        centres, radii, used = self._joint_bound_cache
        return centres, radii, used

    # -- rendering ----------------------------------------------------------
    # Cache key under which the per-context VAO+VBOs hang off ``mode.cache``.
    _GPU_CACHE_KEY = 'pbrmesh_gpu'

    def instanceGPU(self, mode: Any) -> "_MeshGPU":
        """The cached mesh-GPU used by the instanced draw path (its own VAO)."""
        return self._gpu(mode, pooled=False)

    @staticmethod
    def _pool_set(mode: Any) -> Any:
        """The context's pools of static meshes, made when first asked for"""
        from OpenGLContext.scenegraph.meshpool import PoolSet
        target = getattr(mode, 'context', None) or mode
        pools = getattr(target, '_pbr_mesh_pools', None)
        if pools is None:
            pools = PoolSet()
            try:
                target._pbr_mesh_pools = pools
            except Exception:
                return None
        return pools

    def needsGPU(self, mode: Any) -> bool:
        """Whether drawing the mesh in ``mode`` would make its GL buffers: they are not made yet"""
        return mode.cache.getData(self, key=self._GPU_CACHE_KEY) is None

    @classmethod
    def prepare_job(cls, meshes: Any) -> Callable[[], int]:
        """The work of making the buffers of the static ``meshes``, for an upload thread to run; it answers how many it made

        The first draw of a prepared mesh makes its vertex array and binds buffers that are filled, which is
        the part of it a render thread cannot give to another. A mesh that is not static, that a skin or a
        morph moves, or that was prepared already is left as it is. All of ``meshes`` are made in one job,
        so the GL is waited on once.
        """
        todo = [mesh for mesh in meshes
                if mesh.static and mesh._prepared is None and mesh.skin_joints is None and not mesh.is_deformable]

        def upload() -> int:
            made = [(mesh, _make_buffers(mesh)) for mesh in todo]
            for _mesh, buffers in made:
                buffers.upload()
            identity = resources.context_identity()
            for mesh, buffers in made:
                mesh._prepared = _Prepared(buffers, identity)
            return len(made)

        return upload

    @classmethod
    def prepare(cls, meshes: Any, uploads: Any) -> int:
        """Make the buffers of the static ``meshes`` on the upload thread ``uploads``, and wait; how many were made"""
        return int(uploads.run(cls.prepare_job(meshes)))

    def _gpu(self, mode: Any, pooled: bool = True) -> "_MeshGPU":
        """Return the cached ``_MeshGPU`` (VAO + VBOs) for this context.

        The VAO records the vertex-attribute and element-buffer bindings once,
        so per-frame rendering is a single ``glBindVertexArray`` + draw instead
        of re-uploading pointers (and churning a VAO) every frame for every
        primitive. Resources hang off the context ``mode.cache`` keyed on this
        node, so they are dropped when the node is collected.
        """
        key = self._GPU_CACHE_KEY if (pooled or not self.static) else self._GPU_CACHE_KEY + '-own'
        gpu = mode.cache.getData(self, key=key)
        if gpu is None:
            pooling = pooled and self.static and renderoptions.flag(
                mode, 'meshPool', renderoptions.env_flag('OPENGLCONTEXT_MESH_POOL', False))
            uploads = getattr(mode, 'uploads', None)
            started = uploads.start() if uploads is not None else 0.0
            if pooling:
                gpu = _MeshGPU(self, pending_deletes=self._pending_delete_queue(mode), pools=self._pool_set(mode))
            else:
                gpu = _MeshGPU(self, pending_deletes=self._pending_delete_queue(mode))
            mode.cache.holder(self, gpu, key=key)
            if uploads is not None:
                uploads.charge(started)
            if self.is_deformable:
                # Freshly built from the current (already-deformed) arrays.
                gpu._uploaded_morph_version = self._deform_version
        elif self.is_deformable and \
                getattr(gpu, '_uploaded_morph_version', 0) != self._deform_version:
            gpu.update_dynamic(self)
            gpu._uploaded_morph_version = self._deform_version
        built: _MeshGPU = gpu
        return built

    # Per-context queue of VAO ids whose owning mesh has been collected. The
    # finalizer can't touch GL, so it appends here and the pass
    # drains it via flush_pending_deletes with the context current.
    _PENDING_DELETE_ATTR = '_pbr_pending_vao_deletes'

    @classmethod
    def _pending_delete_queue(cls, mode: Any) -> list[Any]:
        target = getattr(mode, 'context', None) or mode
        q = getattr(target, cls._PENDING_DELETE_ATTR, None)
        if q is None:
            q = []
            try:
                setattr(target, cls._PENDING_DELETE_ATTR, q)
            except Exception:
                return []   # can't stash the queue; deletes fall to context teardown
        return q

    @classmethod
    def flush_pending_deletes(cls, mode: Any) -> None:
        """Delete VAOs orphaned by collected meshes.

        Called once per pass with the context current, so the ids -- which are
        only meaningful in their owning context -- are deleted safely. Idempotent
        and a no-op when nothing was collected.
        """
        target = getattr(mode, 'context', None) or mode
        q = getattr(target, cls._PENDING_DELETE_ATTR, None)
        if not q:
            return
        ids, q[:] = q[:], []
        for vao in ids:
            try:
                resources.delete_vertex_arrays([vao])
            except Exception as err:
                log.debug('Deleting orphaned vertex array %s failed: %s', vao, err)

    def render(self, visible: int = 1, lit: int = 1, textured: int = 1,
               transparent: int = 0, mode: Any = None) -> int:
        if self.positions is None or not len(self.positions):
            return 1
        if not getattr(mode, 'shader_mode', False):
            return self._render_legacy(mode, textured=bool(textured))

        sp = getattr(mode, 'shader_program', None)
        if self.skin_joints is not None:
            self._resolve_skin_path(mode, sp)
        gpu = self._gpu(mode)      # re-uploads morph-deformed buffers if stale
        self._apply_draw_state(mode)
        shadow = getattr(mode, 'shadow_pass', False)
        # A run of unskinned meshes without fog depths finds the program holding the state
        # the three setters below would give it, which one question answers.
        holds = getattr(sp, 'holdsPlainMeshState', None)
        if (holds is None or shadow or self.fog_depths is not None
                or (self.skin_on_gpu and (self._skin_matrices is not None or self._skin_from_gpu))
                or not holds(self.colors is not None)):
            if sp is not None and hasattr(sp, 'set_skinning'):
                # Every mesh says whether it is skinned, not only the skinned ones:
                # the uniform outlives the draw that set it, and an unskinned shape
                # after a figure would otherwise be posed by the figure's joints.
                sp.set_skinning(self._skin_palette_base(mode))

            # Tell the shader whether this mesh carries per-vertex colors. Skipped in
            # the shadow depth pass: the depth program has no such uniform (and is the
            # bound program), so setting it would target the wrong program.
            if not shadow:
                if sp is not None and hasattr(sp, 'set_vertex_color'):
                    sp.set_vertex_color(self.colors is not None)
                if sp is not None and hasattr(sp, 'set_fog_depths'):
                    sp.set_fog_depths(self, self.fog_depths)

        self.checkInputs(gpu, sp, mode)
        gpu.draw(mode)
        gpu.drawn = True
        return 1

    def checkInputs(self, gpu: Any, sp: Any, mode: Any) -> None:
        """Report, once for each program, the inputs of the program bound that this mesh does not feed

        An input nothing feeds reads one default value for every vertex, which draws the mesh flat
        or at the origin and raises nothing. The check is against the program now bound: the depth
        pass draws these same arrays and asks for less than the lit program does.
        """
        if sp is not None and getattr(sp, 'program', None):
            bound = sp.bound_program() or sp.program
            if gpu.unchecked(bound, sp):
                report_missing_inputs(
                    bound, gpu.vertexArrays(), sp.required_inputs(bound),
                    mode=mode, node=self, where='PBRMesh')

    def meshDraw(self, mode: Any) -> Optional[tuple[Any, Optional[float]]]:  # noqa: ARG002 geometries answer alike
        """How a shader draw of this geometry is one draw of a mesh: ``(mesh_at_level, lod_radius)``

        The mesh is this one at every level, and has no radius to choose a level by. A subclass that
        draws in its own way, or a mesh that has a generator of texture coordinates or a wave, is not
        one draw of a mesh.
        """
        if (type(self).render is not PBRMesh.render or getattr(self, 'texGen', None) is not None
                or getattr(self, 'waveStyle', None)):
            return None
        return (lambda _level: self), None

    def queueDraw(self, mode: Any) -> bool:
        """Hold the draw of a mesh that is in a pool for the run it joins; False where :meth:`render` must draw it

        What :meth:`render` does for a mesh drawn before, in the state the shape before it left: the cull state, the
        vertex-colour and skinning switches, and the draw. A mesh that has not been drawn by :meth:`render` yet, that
        is not in a pool or that fogs by vertex goes through :meth:`render`.
        """
        sp = getattr(mode, 'shader_program', None)
        queue = getattr(sp, 'drawQueue', None)
        if (sp is None or queue is None or not self.static or self.fog_depths is not None
                or int(getattr(mode, 'viewCopies', 0) or 0)):
            return False
        gpu = mode.cache.getData(self, key=self._GPU_CACHE_KEY)
        if gpu is None or getattr(gpu, 'slot', None) is None or not gpu.drawn:
            return False
        self._apply_draw_state(mode)
        sp.set_skinning(None)
        sp.set_vertex_color(self.colors is not None)
        queue.add(gpu.slot, drawn_primitive(mode, gpu.draw_mode))
        return True

    def drawSignature(self) -> Optional[tuple[Any, ...]]:
        """What of this mesh, besides its shape's appearance, sets the state it is drawn in

        A shape draws a mesh with the state of the mesh before it, and without
        setting its material, texture mapping and fill again, where the
        appearance is the same and this answers an equal value. None where
        the mesh sets more than that: a generated texture coordinate, a wave,
        or coordinate sets and texture coordinate nodes a mapping reads. What
        :meth:`render` sets for itself -- vertex colours, skinning, fog depths --
        is not part of it.
        """
        if (getattr(self, 'texGen', None) is not None or self.waveStyle
                or getattr(self, 'textureCoordinateSet', None) is not None
                or getattr(self, 'texCoord', None)):
            return None
        return (type(self), self._appearance)

    def depthDraw(self, mode: Any) -> bool:
        """Draw the mesh's positions into a depth map; False where it needs :meth:`render`.

        What a shadow pass needs of a mesh is its positions, where the pass has
        put it, and which of its faces are culled: the vertex array, the cull
        state and the draw, where :meth:`render` also answers for materials,
        vertex colours and the colour pass's diagnostics. A mesh posed by a
        skeleton reads its joints through the whole draw.
        """
        if self.skin_joints is not None:
            return False
        if self.positions is None or not len(self.positions):
            return True
        gpu = self._gpu(mode)      # re-uploads morph-deformed buffers if stale
        self._apply_draw_state(mode)
        sp = getattr(mode, 'shader_program', None)
        if sp is not None and hasattr(sp, 'set_skinning'):
            # The uniform outlives the draw that set it: a skinned caster
            # before this one would otherwise pose it. A program
            # that skins nothing has no such uniform.
            sp.set_skinning(None)
        gpu.draw(mode)
        return True

    def instance_slot(self, mode: Any) -> Any:
        """Where this mesh is in a mesh pool when an instanced run can draw it from there with others' instances; None where it needs :meth:`instanceGPU`

        Only a static mesh in a context that has ``meshPool`` on, with nothing that is told of it at each draw:
        no skin, wave, generated texture coordinates or fog depths.
        """
        if (not self.static or self.skin_joints is not None or self.waveStyle or self.fog_depths is not None
                or getattr(self, 'texGen', None) is not None or self.positions is None or not len(self.positions)
                or not renderoptions.flag(mode, 'meshPool', renderoptions.env_flag('OPENGLCONTEXT_MESH_POOL', False))):
            return None
        slot = getattr(self._gpu(mode), 'slot', None)
        return slot if slot is not None and slot.pool.vao is not None else None

    def depth_slot(self, mode: Any) -> Any:
        """Where this mesh is in a mesh pool when a shadow pass can draw it from there with others; None where it needs :meth:`depthDraw`

        A mesh posed by a skeleton or moved as water is not drawn from a pool.
        """
        if self.skin_joints is not None or getattr(self, 'waveStyle', None) or self.positions is None or not len(self.positions):
            return None
        slot = getattr(self._gpu(mode), 'slot', None)
        return slot if slot is not None and slot.pool.vao is not None else None

    def _render_legacy(self, mode: Any, textured: bool = False) -> int:
        """Draw through the fixed-function pipeline, from client-side arrays.

        The compatibility profile's pass. Positions and normals are the posed
        ones, deformed on the CPU; vertex colours are drawn through
        ``GL_COLOR_MATERIAL``; ``textured`` says a base colour map is bound,
        and the first set of texture coordinates is supplied for it. Culling
        and the front face go through the pass's record of them
        (:meth:`_apply_draw_state`), as in the core profile, so a mirrored
        mesh is wound the right way round and a double-sided one leaves
        culling as the record says.
        """
        compat = render_compat.of_mode(mode)
        positions, normals = self.positions, self.normals
        assert positions is not None, 'render draws nothing without positions'
        if self.is_deformable:
            posed, posed_normals = self._deformed()[:2]
            if posed is not None:
                positions = np.ascontiguousarray(posed, dtype=np.float32)
            if posed_normals is not None:
                normals = np.ascontiguousarray(posed_normals, dtype=np.float32)
        resources.unbind_buffer(BufferUsage.VERTEX)
        resources.unbind_buffer(BufferUsage.INDEX)
        arrays = [ArrayKind.VERTEX]
        compat.set_array(ArrayKind.VERTEX, positions, 3)
        if normals is not None:
            arrays.append(ArrayKind.NORMAL)
            compat.set_array(ArrayKind.NORMAL, normals)
        if textured and self.texcoords is not None:
            arrays.append(ArrayKind.TEXCOORD)
            compat.set_array(ArrayKind.TEXCOORD, self.texcoords, 2)
        if self.colors is not None:
            arrays.append(ArrayKind.COLOR)
            compat.set_array(ArrayKind.COLOR, self.colors, 4)
            compat.color_material(MaterialComponent.AMBIENT_AND_DIFFUSE)
            compat.enable(Feature.COLOR_MATERIAL)
        self._apply_draw_state(mode)
        two_sided = not self._wants_cull(mode)
        if two_sided:
            compat.light_model(two_sided=True)
        try:
            primitive = Primitive.of(self.draw_mode)
            if self.indices is not None:
                compat.draw_elements(primitive, self.indices)
            else:
                compat.draw_arrays(primitive, 0, len(positions))
        finally:
            compat.disable_arrays(*arrays)
            if self.colors is not None:
                compat.disable(Feature.COLOR_MATERIAL)
            if two_sided:
                compat.light_model(two_sided=False)
        return 1

    # -- skinning -----------------------------------------------------------
    def _resolve_skin_path(self, mode: Any, program: Any) -> None:
        """Settle, once, whether the vertex shader skins this mesh or the CPU does.

        Before the first draw the mesh assumes the shader will, so a pose set
        while the scene is still loading leaves the rest pose in the vertex
        buffers rather than deforming arrays the shader is about to skin again.
        Here is where that assumption meets the renderer that is actually
        running -- a driver with no texture unit to spare for the palette, a
        pass with no skinning in its program, or an application that has asked
        for the CPU deform -- and where it is put right if it was wrong.
        """
        if self._skin_path_settled:
            return
        self._skin_path_settled = True
        from OpenGLContext.scenegraph.skinning import (
            gpu_skinning_is_enabled, palette_for,
        )
        wanted = (gpu_skinning_is_enabled(getattr(mode, 'context', None) or mode)
                  and bool(getattr(program, 'skinning_supported', False))
                  and palette_for(mode) is not None)
        if wanted:
            return
        self.skin_on_gpu = False
        if self._skin_matrices is not None:
            self._apply_deform()

    def _skin_palette_base(self, mode: Any) -> Optional[int]:
        """This mesh's place in the joint palette, its matrices written there.

        ``None`` where the mesh is not skinned on the GPU or has not been posed
        yet, which draws the rest pose -- the same thing an unposed figure has
        always drawn.
        """
        claimed = self.skin_claim(mode)
        if claimed is None:
            return None
        base, matrices = claimed
        if matrices is not None:
            from OpenGLContext.scenegraph.skinning import palette_for
            palette = palette_for(mode)
            if palette is not None:
                palette.write(base, matrices)
        return int(base)

    def skin_from_gpu(self, mode: Any, joints: int, palette: Any = None) -> Optional[int]:
        """Reserve this mesh's palette range for a compute shader to fill.

        The joint matrices then live only on the GPU: nothing is uploaded for
        this mesh and nothing is read back. Returns where its range starts, or
        None where there is no palette to reserve from. ``mode`` is the context
        or a render mode of it, on any API; ``palette`` is its palette
        (:func:`~OpenGLContext.scenegraph.skinning.ranges_for`) where the caller has
        asked for it once for many meshes.
        """
        if not self.skin_on_gpu:
            return None
        if palette is None:
            from OpenGLContext.scenegraph.skinning import ranges_for
            palette = ranges_for(mode)
            if palette is None:
                return None
        self._skin_from_gpu = True
        SKIN_STATE.computing(self, self._skin_slot, True)
        return int(palette.reserve(self, joints))

    @property
    def skin_slot(self) -> int:
        """The mesh's slot in :data:`~OpenGLContext.scenegraph.skinstate.SKIN_STATE`, which holds its :attr:`skin_version` and :attr:`skin_is_computed` as arrays; claimed at the first ask."""
        if not SKIN_STATE.owns(self._skin_slot, self):
            self._skin_slot = SKIN_STATE.claim(self)
        return self._skin_slot

    @property
    def skin_is_computed(self) -> bool:
        """Whether a compute shader fills this mesh's range of the joint palette (:meth:`skin_from_gpu`)."""
        return self._skin_from_gpu

    def release_skin_palette(self) -> None:
        """End a compute shader's claim on this mesh's palette range.

        From the next frame the mesh draws the matrices :meth:`set_skin_matrices`
        gives it, as a figure posed on its own does.
        """
        self._skin_from_gpu = False
        SKIN_STATE.computing(self, self._skin_slot, False)
        self._uploaded_skin_version = -1

    def skin_claim(self, mode: Any) -> Optional[tuple]:
        """``(base, matrices)`` for this mesh, or None if it is not skinned here.

        ``matrices`` is None where what is in the palette is already this pose.
        Separate from writing them so a caller drawing a whole crowd can gather
        every figure's range and upload the lot in one go, which is one call
        rather than one a body.
        """
        if not self.skin_on_gpu or (self._skin_matrices is None and not self._skin_from_gpu):
            return None
        from OpenGLContext.scenegraph.skinning import palette_for
        palette = palette_for(mode)
        if palette is None:
            return None
        if self._skin_from_gpu:
            # A compute shader filled the range this frame; the matrices never
            # existed on this side to send.
            reserved = palette.reserved_base(self)
            return None if reserved is None else (reserved, None)
        if self._skin_matrices is None:
            return None
        base = palette.reserve(self, len(self._skin_matrices))
        if self._uploaded_skin_version == self._skin_version:
            return base, None
        self._uploaded_skin_version = self._skin_version
        return base, self._skin_matrices

    def _wants_cull(self, mode: Any) -> bool:
        """Whether back-face culling should be on for this mesh in this pass.

        Off during the shadow depth pass (all casters write depth), and for a
        mesh that is not ``solid``.
        """
        if getattr(mode, 'shadow_pass', False):
            return False
        return bool(self.solid)

    def _apply_draw_state(self, mode: Any) -> None:
        """Set winding + cull state, skipping redundant GL calls.

        A negative-determinant modelview flips triangle winding, so the front-face
        must follow it for culling to stay correct. Both the winding and the cull
        enable are tracked on ``mode`` and only re-issued when they actually
        change -- an assembly draws hundreds of same-state shapes in a row. The
        pass restores the GL defaults once at the end via :meth:`reset_draw_state`,
        so no CW winding or disabled-cull state leaks past the geometry loop.
        """
        set_cull_state(mode, self._wants_cull(mode),
                       self._front_face(getattr(mode, 'matrix', None),
                                        bool(getattr(mode, 'mirroredDraw', False))))

    @staticmethod
    def reset_draw_state(mode: Any) -> None:
        """Restore GL winding/cull defaults after the geometry loop.

        Called once per pass, not per draw, so a mesh's CW winding or disabled
        culling never leaks into the next pass/frame. Idempotent and safe to call
        even if no PBR mesh drew.
        """
        reset_cull_state(mode)

    def _front_face(self, mv: Any, mirrored: bool = False) -> FrontFace:
        """The front face for this mesh's counter-clockwise triangles under ``mv``.

        See :func:`OpenGLContext.scenegraph.winding.front_face`.
        """
        return front_face(True, mv, mirrored)

    def sortKey(self, mode: Any, matrix: Any) -> tuple[Any, ...]:
        # Report transparency from the mesh's own appearance so a mesh placed
        # without a Shape still sorts into the transparent pass. The common path
        # renders through a Shape, where Appearance.sortKey decides instead.
        from OpenGLContext.scenegraph.physicalmaterial import appearance_is_transparent
        return (appearance_is_transparent(self.appearance), [], None)

