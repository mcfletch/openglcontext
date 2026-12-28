"""What the device pass makes of a frame before it records it: meshes, shapes' statics, draws, kept walks, budgets and
plans.

:mod:`~OpenGLContext.passes.device.devicepass` makes these for a ``webgpu`` or ``vulkan`` context and records them.  A
:class:`Static` is what a shape draws with from frame to frame, over its :class:`Mesh` and :class:`Resources`; a
:class:`Draw` is one shape, or one run of shapes, ready to draw; a :class:`Planned` holds a view's draws in order with
its blocks and shadow maps; a :class:`Settled` is the walk of a view's shapes kept while nothing they are drawn from
changes; and a :class:`BuildBudget` is the time a frame may spend making statics.
"""

from __future__ import annotations

import collections
import itertools
import math
import operator
from collections.abc import Callable, Iterable, Iterator, Sequence
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.passes.device import (
    castercolumns, emitterlights, fogpasses, environmentprobe, lighttiles, meshpools, motionbuffers, nodedrawers,
    frameparts, readahead, framescene, shadowlayers, staticstore,
)
from OpenGLContext.render.device import Buffer, BufferUsage, Device, Texture
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.skinstate import SKIN_STATE


class Mesh:
    """A geometry's vertices on the device, with the arrays they were made from."""

    #: Where the mesh is on a shared page (:mod:`~OpenGLContext.passes.device.meshpools`), None for a mesh with buffers of
    #: its own.
    pooled: Optional[meshpools.Range] = None
    #: What is added to each index of a draw, and the first index drawn: the mesh's place on its page.
    base_vertex = first_index = 0
    #: The numbers of the meshes made, one each: a shadow map's draw names its mesh by it, which holds no reference to
    #: the mesh.
    _TOKENS = itertools.count(1)
    #: The ``deform_version`` of a mesh whose vertices are written in place, as of the upload; None for a mesh that does
    #: not deform.
    written: Optional[int] = None
    #: The vertices as a ray hit reads them, made ahead of the frame, which the ray scene takes once.
    hit_rows: Optional[np.ndarray] = None
    #: Whether the vertices are the points or the line segments of a ``PBRMesh``, drawn from the buffers as they come
    #: and shaded as triangles are.
    shaded_stream = False

    def __init__(self, device: Device, arrays: Any, packed: Optional[tuple] = None, skin: Optional[bytes] = None,
                 fog: Optional[np.ndarray] = None, estimate: bool = True,
                     pooled: Optional[meshpools.Range] = None) -> None:
        self.arrays = arrays
        self.token = next(Mesh._TOKENS)
        #: Whether a mesh with no tangents is given estimated ones, as GL's procedural meshes are; a ``PBRMesh`` is not.
        self.estimate = estimate
        #: A FogCoordinate's depth for each vertex, which is part of the second vertex buffer; None for a mesh with
        #: none.
        self.fog = fog
        #: The joints and weights of every vertex (``jointpalette.skin_vertex_data``), the mesh's third vertex buffer;
        #: None for a mesh that is not posed.
        self.skin_data = skin
        self._skin_buffer: Optional[Buffer] = None
        data, self.vertex_count, self.indices = packed or framescene.vertex_data(arrays)
        self.index_count = 0 if self.indices is None else len(self.indices)
        self._own: Optional[tuple[Buffer, Buffer]] = None
        if pooled is None:
            # The triangles are also read as storage by a draw of lines or points.
            self.vertices = device.create_buffer(BufferUsage.VERTEX | BufferUsage.STORAGE, data=data)
            self.index_buffer = (None if self.indices is None else device.create_buffer(
                BufferUsage.INDEX | BufferUsage.STORAGE, data=self.indices))
        else:
            self.pooled, self.base_vertex, self.first_index = pooled, pooled.base_vertex, pooled.first_index
            self.vertices, self.index_buffer = pooled.page.vertices, pooled.page.indices
        self._device = device
        self._extras: Optional[Buffer] = None
        #: The second buffer's bytes where they were made ready, until the buffer is made of them.
        self._extras_data: Optional[bytes] = None
        self._corners: Optional[np.ndarray] = None
        self._sphere: Optional[tuple[float, float, float, float]] = None
        self._box: Optional[tuple[float, float, float, float, float, float]] = None
        self._surface: Optional[np.ndarray] = None
        #: The positions of a mesh of lines, points or a background's quads, which has no arrays to take them from:
        #: the first three floats of each vertex of the packed data.
        self._positions = (None if arrays is not None or packed is None
                           else np.frombuffer(packed[0], dtype=np.float32).reshape(self.vertex_count, -1)[:, :3])

    def sphere(self, volume: Any = None) -> tuple[float, float, float, float]:
        """The centre and radius of a sphere that holds the mesh's vertices; a radius too large to leave the mesh out of
        any view where it has none to measure.

        ``volume`` is a bounding volume of the mesh's geometry where one is kept (the loader makes it), which is read in
        place of the vertices.
        """
        found = self._sphere
        if found is None and volume is not None:
            try:
                corners = np.asarray(volume.getPoints(), dtype=np.float64).reshape(-1, 4)[:, :3]
            except (AttributeError, ValueError):
                corners = None
            if corners is not None and len(corners):
                low, high = corners.min(axis=0), corners.max(axis=0)
                centre = (low + high) / 2.0
                radius = float(np.linalg.norm(high - low) / 2.0)
                if np.isfinite(centre).all() and np.isfinite(radius):
                    found = self._sphere = (float(centre[0]), float(centre[1]), float(centre[2]), radius)
                    self._box = _box_of(centre, (high - low) / 2.0)
        if found is None:
            positions = None if self.arrays is None else self.arrays.attributes.get('POSITION')
            found = (0.0, 0.0, 0.0, 1e30)
            if positions is not None and len(positions):
                points = np.asarray(positions, dtype=np.float64).reshape(-1, 3)
                low, high = points.min(axis=0), points.max(axis=0)
                centre = (low + high) / 2.0
                radius = float(np.linalg.norm(high - low) / 2.0)
                if np.isfinite(centre).all() and np.isfinite(radius):
                    found = (float(centre[0]), float(centre[1]), float(centre[2]), radius)
                    self._box = _box_of(centre, (high - low) / 2.0)
            self._sphere = found
        return found

    def box(self, volume: Any = None) -> tuple[float, float, float, float, float, float]:
        """The centre and then the half-extents of the box that holds the mesh's vertices, from the same bounds as
        :meth:`sphere`; zeros where there are none."""
        self.sphere(volume)
        return self._box or (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    def surface(self) -> np.ndarray:
        """The area of the mesh's triangles and the sum of their area vectors
        (:func:`~OpenGLContext.passes.device.emitterlights.surface_of`); zeros for a
        mesh with no triangles to read, which a glowing shape then lights as its box does."""
        if self._surface is None:
            positions = None if self.arrays is None else self.arrays.attributes.get('POSITION')
            self._surface = np.zeros(4) if positions is None else emitterlights.surface_of(positions,
                self.arrays.indices)
        return self._surface

    @classmethod
    def of(cls, device: Device, ready: 'readahead.Triangles') -> 'Mesh':
        """The mesh of a ``PBRMesh``'s triangles made ready before the frame."""
        made = cls(device, ready.arrays, ready.packed, estimate=False)
        made._extras_data, made._corners, made.hit_rows = ready.extras, ready.corners, ready.hit
        return made

    @classmethod
    def in_pool(cls, device: Device, pool: meshpools.DeviceMeshPool, arrays: Any,
                ready: 'Optional[readahead.Triangles]', skin: Optional[bytes] = None,
                    estimate: bool = False) -> 'Mesh':
        """The mesh of a static ``PBRMesh``'s ``arrays``, or of a skinned mesh with the joints and weights ``skin``, on
        a page of ``pool``, or with
        buffers of its own where no page holds it."""
        packed = ready.packed if ready is not None else framescene.vertex_data(arrays)
        extras = ready.extras if ready is not None else framescene.vertex_extras(arrays, None, estimate)
        found = None if packed[2] is None else pool.add(packed[0], extras, packed[2], skin)
        made = cls(device, arrays, packed, skin=skin, estimate=estimate, pooled=found)
        if found is None:
            made._extras_data = extras
        else:
            made._extras = found.page.extras
            made._skin_buffer = found.page.skin
        if ready is not None:
            made._corners, made.hit_rows = ready.corners, ready.hit
        return made

    def line_buffers(self) -> tuple[Buffer, Buffer]:
        """The vertex and index buffers a draw of the triangles' edges or corners reads as storage, from their first."""
        if self.pooled is None:
            assert self.index_buffer is not None
            return self.vertices, self.index_buffer
        if self._own is None:
            data, _count, indices = framescene.vertex_data(self.arrays)
            self._own = (self._device.create_buffer(BufferUsage.STORAGE, data=data),
                         self._device.create_buffer(BufferUsage.STORAGE, data=indices))
        return self._own

    def corners(self) -> Optional[np.ndarray]:
        """The eight corners of the box that holds the vertices, ``(8, 3)``; None for a mesh with neither arrays nor
        positions."""
        if self._corners is None:
            if self.arrays is not None:
                self._corners = framescene.box_corners(self.arrays.attributes['POSITION'])
            elif self._positions is not None:
                self._corners = framescene.box_corners(self._positions)
        return self._corners

    def extras(self) -> Buffer:
        """The tangents and second coordinate set, made when a draw first reads them."""
        if self._extras is None:
            data, self._extras_data = self._extras_data, None
            self._extras = self._device.create_buffer(
                BufferUsage.VERTEX, data=data or framescene.vertex_extras(self.arrays, self.fog, self.estimate))
        return self._extras

    def skin_buffer(self) -> Buffer:
        """The joints and weights of every vertex, made when a draw first reads them."""
        if self._skin_buffer is None:
            self._skin_buffer = self._device.create_buffer(
                BufferUsage.VERTEX | BufferUsage.STORAGE, data=self.skin_data)
        return self._skin_buffer

    def matches(self, arrays: Any, fog: Optional[np.ndarray] = None, estimate: bool = True,
        skin: Optional[bytes] = None) -> bool:
        """Whether ``arrays``, the fog depths ``fog``, the joints and weights ``skin`` and the tangent rule are the ones
        this was made from: every attribute and every index."""
        if estimate != self.estimate or skin != self.skin_data:
            return False
        if self.fog is None or fog is None:
            if self.fog is not fog:
                return False
        elif not np.array_equal(self.fog, fog):
            return False
        held = self.arrays
        if held.attributes.keys() != arrays.attributes.keys():
            return False
        if any(not np.array_equal(held.attributes[k], arrays.attributes[k]) for k in held.attributes):
            return False
        if (held.indices is None) != (arrays.indices is None):
            return False
        return held.indices is None or bool(np.array_equal(held.indices, arrays.indices))


class Layers(NamedTuple):
    """The textures of a draw's texture layers: a 2D texture and sampler for each place in the chain, a cube map and a
    3D texture."""

    textures: tuple
    samplers: tuple
    cube: Texture
    volume: Texture


class Resources:
    """The textures and samplers of a lit draw's maps, one object for a bind group to be cached by.

    One is made for each set of textures and samplers
    (:meth:`~OpenGLContext.passes.device.texturestage.DeviceTextures.resources_for`), so two
    shapes that read the same ones share a bind group.
    """

    #: Whether the object is the shell of tabled draws: samplers, extension maps and layers, with no textures of its own
    #: because the table holds them (:class:`~OpenGLContext.passes.device.maptables.MapTable`).
    tabled = False

    def __init__(self, textures: tuple, samplers: tuple, extension: tuple, layers: Layers) -> None:
        self.textures = textures
        self.samplers = samplers
        #: The array of extension maps and the sampler that reads it.
        self.extension = extension
        #: The textures of the draw's texture layers.
        self.layers = layers


class Draw:
    """One shape ready to draw this frame."""

    #: Whether the draw is one of the surfaces a view's prepass drew, which the shadow mask is traced for.
    prepassed = False
    #: The shape of a mirror's surface, whose visibility the colour pass counts; None for any other draw.
    reflecting: Any = None
    #: For a run of the static store: what its draws share (its key and winding), which its :class:`RunPlan` is made
    #: for.
    run_key: Optional[tuple] = None
    #: Whether the draw is what a shape of the static store casts, which the ray scene takes from the store's entries.
    stored_caster = False
    #: The column of the static store's entry a stored caster is the draw of; -1 for any other draw.
    slot = -1
    #: The :attr:`Static.token` of the static a draw of a shape is made from, or the token of the mesh a shadow map's
    #: draw draws, which its
    #: :class:`~OpenGLContext.render.batcheddraws.MeshPlan` is kept by; None for a draw with neither.
    #: A token and not the static: a draw kept by a pass does not keep the shape's mesh alive.
    token: Optional[int] = None
    #: Whether the draw is of a shape that is in the shadow maps and out of the frame: it is a caster and nothing else.
    shadow_only = False
    #: Whether the draw's shape is in the ray scene (``Shape.visibleToRays``).
    rays = True
    #: Whether the draw is what a figure of the static store casts, which a frame whose figures are in the ray scene
    #: poses there.
    posed_rays = False
    #: Whether a ``RayProxy`` casts the draw's shadow where shadows are traced (``Shape.shadowByProxy``): the shape is
    #: then in no map of such a frame.
    proxied = False
    #: For a run of the static store: whether its shapes are alpha-masked, which keeps them out of a depth pass.
    cutout = False
    #: Whether the draw reads its maps from the table of textures
    #: (:class:`~OpenGLContext.passes.device.maptables.MapTable`).
    tabled = False

    @property
    def lit_stream(self) -> bool:
        """Whether the draw is a ``PBRMesh``'s lines or points shaded with their material: it binds what a mesh's draw
        binds."""
        return self.kind in ('line', 'point') and self.resources is not None

    #: For a run of pooled meshes drawn in one call: its indirect records, ``(n, 5)`` words, and where they and the
    #: same records last first are in the frame's indirect buffer.  None for a draw of one mesh.
    parts: Optional[np.ndarray] = None
    parts_at = parts_back_at = 0
    #: Whether the draw is glass, drawn after the opaque draws and over their picture, and whether a blended
    #: draw goes through the targets of order-independent transparency, as against blending in order.
    glass = False
    weighted = False
    #: Whether the draw samples the depth buffer, so that it is drawn in a pass that holds the depth read-only (a
    #: volume's ray march).
    reads_depth = False
    #: The (blending, depth state) of the appearance's BlendMode and DepthMode (``rendermodes.device_modes``), which the
    #: colour pass draws
    #: with; None for a draw of an appearance that has neither.
    modes: Any = None
    #: The path of the shape, set where the frame has pointer events; whether a pick can find it; and whether the
    #: draw is one into the pick target.
    path: Any = None
    pickable = True
    pick = False
    #: ``line`` or ``point`` where the draw is the triangles' edges or corners (the ``wireframe`` and ``point``
    #: shadings).
    wire: Optional[str] = None
    #: ``line`` or ``point`` for a shadow draw of a line set's or point set's vertices.
    stream: Optional[str] = None
    #: Whether the material scatters light beneath its surface, so that the draw is one into the scatter buffer too.
    scatters = False
    #: The skinned geometry the draw poses by the joint palette, None for a draw of a mesh that is not skinned.
    skin: Any = None
    #: Whether ClipPlanes clip the draw, which a shadow map's draw of the shape then is too.
    clipped = False
    #: Whether a fragment of the draw may be discarded (an alpha mask, an unfilled fill or a clip plane), so that its
    #: depth is not its
    #: triangles' and a pass that wants its depth or its motion runs the fragment stage of the lit surface to find out.
    #: A draw made from
    #: shapes whose materials say they discard nothing has it False.
    discards = True
    #: Whether the draw is of a mirror, which reads a reflection of the atlas.
    mirror = False
    #: Whether the draw is water, which its vertex stage moves by the wave of its state, a shadow map's draw of it as
    #: well.
    waved = False
    #: The geometry of a draw of water: its ``waveStyle`` and ``wave_time``, which the traced water of
    #: :mod:`~OpenGLContext.passes.device.tracedwater` reads.
    wave: Any = None
    #: How far the wave moves a draw of water above and below its sheet (``statetable.wave_reach``), which a shadow
    #: map's culling box allows for.
    reach = 0.0
    #: What its fragment stage reads of the state it carries (``statetable.shader_features``), which its pipeline is
    #: compiled for.
    features = 0
    #: For a draw of a layer node (``kind`` ``node``): what records it, whether it is a shadow map's draw, and what
    #: records it into the pick pass.
    node: Any = None
    shadow_node = False
    pick_node: Any = None
    #: What stands for the path of a shape's draw from frame to frame, which the motion of its place is kept by (it
    #: holds neither the path nor the shape).
    motion_token: Optional[object] = None
    #: For an instanced draw: the shapes it stands for, which the motion pass finds the instances' motion by; None for a
    #: draw that has none to find.
    movers: Optional[motionbuffers.Movers] = None
    #: Whether an instanced draw stands for this shape's draw, which the motion pass then draws as part of the instanced
    #: draw.
    grouped = False
    #: For a run of the static store: whether its shapes moved lately, and where they are in the entries of the view, in
    #: the order of its records.
    dynamic = False
    members: Optional[np.ndarray] = None
    #: For a draw of the motion pass that draws an instanced draw again: that draw, whose records and first instance it
    #: shares, and the model-view
    #: each instance had a frame ago.
    source: Optional['Draw'] = None
    before = b''

    def __init__(self, mesh: Optional[Mesh], block: bytes, resources: Optional[Resources],
                 cull: str, front_face: str, blended: bool, depth: float,
                 background: bool = False, kind: str = 'mesh', mapping: Optional[bytes] = None,
                 extras: bool = False) -> None:
        #: ``mesh``, ``background``, ``line`` or ``point``.
        self.kind = 'background' if background else kind
        self.background = background
        #: The triangles it draws; None for a line, point or text draw, which draw from the node.
        self.mesh: Any = mesh
        #: What the instancing module's groups name as their geometry.
        self.geometry: Any = mesh
        self.block = block
        #: The maps of a lit draw, and its ``Mapping`` block; None for a draw that has none.
        self.resources = resources
        self.mapping = mapping
        #: Whether the mesh's tangents and second coordinate set are bound beside its vertices.
        self.extras = extras
        self.cull = cull
        self.front_face = front_face
        self.blended = blended
        self.depth = depth
        #: Whether the shape is drawn into the shadow maps, and its world transform.
        self.caster = False
        #: False for a draw that is never a caster, text's quads, whatever its shape says.
        self.may_cast = True
        self.world: Optional[np.ndarray] = None
        #: The byte offsets of its object block and its mapping block, given as the frame is uploaded.
        self.offset = 0
        self.mapping_offset = 0
        #: What it was made from, for a draw of a shape: the material half of its block, its model-view,
        #: the placements of an InstancedShape, and the key shapes that draw alike share.
        self.tail = b''
        #: For lit points, what follows the matrices in the block a shadow map's or a pick's pass draws them with, which
        #: holds their size
        #: (:func:`~OpenGLContext.passes.device.framescene.point_tail`); ``tail`` holds the material in its place.
        self.square_tail: Optional[bytes] = None
        self.model_view: Optional[np.ndarray] = None
        self.placements: Optional[np.ndarray] = None
        self.group_key: Any = None
        #: An instanced draw: ``instances`` records, the first of them at ``first_instance`` of the
        #: table the frame uploads, and the bytes of those records, which it has in place of a block.
        self.instanced = False
        self.instances = 1
        self.first_instance = 0
        self.instance_blocks = b''
        #: For the instanced draw of a crowd: the world matrix of each of its figures.
        self.ray_worlds: Optional[np.ndarray] = None

    def instancePlacements(self) -> Optional[np.ndarray]:
        """The placements the shape stands for, or None for a shape of one draw: what the instancing module counts
        by."""
        return self.placements

    def again(self) -> 'Draw':
        """A draw with every field of this one, for a pass that draws it again with a few of them changed.

        What ``copy.copy`` returns, at a tenth of its cost: a frame asks this of each run of the shapes that moved.
        """
        made = object.__new__(type(self))
        made.__dict__.update(self.__dict__)
        return made


#: The seconds a frame spends making the statics of shapes it has not drawn before, once it has made :data:`STATIC_FREE`
#: of them: the shapes of
#: a tile that arrives are drawn over the frames that follow, not in one.  The free ones are made while the frame has
#: spent less than
#: :data:`STATIC_FREE_SECONDS`, so shapes that cost a frame milliseconds each are not made sixteen to a frame.
STATIC_SECONDS = 0.004
STATIC_FREE = 16
STATIC_FREE_SECONDS = 0.008
#: The seconds a frame spends on the statics of new shapes, after the first it makes, where it has other work for what
#: arrived: it takes the
#: shapes made since the last such frame into the static store (:data:`HOLD_EVERY`), or the ray scene has meshes it has
#: not taken in.
STATIC_BUSY_SECONDS = 0.0
#: The same for the frames before the pass has drawn all of the shapes it was first given, when no frame time is kept
#: for what is already
#: on screen: a loading phase builds in slices of at least this many seconds, and holds what it has built in each frame.
#: Where the rest of a
#: frame takes longer than that, a slice is as long as the rest, up to :data:`LOADING_STRETCH` times this, so that a
#: scene which takes long
#: to draw spends half of its load building (:class:`LoadingPace`).
LOADING_SECONDS = 0.05
LOADING_STRETCH = 5
LOADING_FREE = 1
#: A shape new to a store that holds some is held on every this-many frames, so that what is made of the whole set (the
#: shape walk, the ray
#: block, the shadow casters) is made again once for a tile's shapes and not for each one as its static is made.
HOLD_EVERY = 8


class LoadingPace:
    """The seconds each frame of a loading phase builds for: as long as the rest of the frame before took, within
    :data:`LOADING_SECONDS` and :data:`LOADING_STRETCH` times that."""

    def __init__(self) -> None:
        self._began: Optional[float] = None
        self._built = 0.0

    def seconds(self, now: float) -> float:
        """The slice of a frame whose walk starts at ``now``, in the seconds of :func:`time.perf_counter`."""
        rest = 0.0 if self._began is None else now - self._began - self._built
        self._began, self._built = now, 0.0
        return max(LOADING_SECONDS, min(rest, LOADING_STRETCH * LOADING_SECONDS))

    def built(self, seconds: float) -> None:
        """Say how long the frame has spent building, which is not part of the rest of it."""
        self._built = seconds


def budget_of_a_frame(frame: int, stored: int, rays_behind: bool) -> 'BuildBudget':
    """The budget of frame number ``frame`` after the loading phase, with ``stored`` shapes in the static store and
    ``rays_behind`` saying the
    ray scene left meshes of the last frame to be taken in."""
    if stored and (rays_behind or not frame % HOLD_EVERY):
        return BuildBudget(STATIC_SECONDS, STATIC_FREE, busy=True)
    return BuildBudget(STATIC_SECONDS, STATIC_FREE)


class BuildBudget:
    """The time a frame may spend making statics: what is spent, and how many shapes were left for a later frame.

    Half of it is for the shapes that have a static to remake (a field of them was set) and half for the shapes that
    have none, so that a
    scene whose fields are set each frame does not spend all of it on the shapes it asks about first.
    """

    def __init__(self, seconds: float, free: int, busy: bool = False) -> None:
        self.seconds, self.free = seconds, free
        #: Whether new shapes have :data:`STATIC_BUSY_SECONDS` after the first.
        self.busy = busy
        self.built = [0, 0]
        self.spent = [0.0, 0.0]
        self.deferred = 0
        #: How many of the deferred shapes have no static at all, so are not in the frame.
        self.unbuilt = 0

    def another_view(self) -> 'BuildBudget':
        """The budget of another view of the same frame, a mirror's: what this one has spent is spent for both, and each
        counts the shapes
        it leaves."""
        other = BuildBudget(self.seconds, self.free, self.busy)
        other.built, other.spent = self.built, self.spent
        return other

    def patience(self, remake: bool = False) -> Optional[float]:
        """The seconds the frame may wait for a shape's pictures and triangles: all it takes for the first static it
        makes of a kind, so that
        a frame makes progress, and what is left of its slice after."""
        part = 1 if remake else 0
        if self.built[part] < 1 or math.isinf(self.seconds):
            return None
        return max(0.0, self.seconds * (0.5 if remake else 1.0) - self.spent[part])

    def waited(self, seconds: float, remake: bool = False) -> None:
        """Count ``seconds`` spent waiting for a shape that was then left for a later frame."""
        self.spent[1 if remake else 0] += seconds
        self.deferred += 1
        if not remake:
            self.unbuilt += 1

    def allows(self, remake: bool = False) -> bool:
        """Whether another static may be made now, a new shape's or a remade one's; counts the shape left for a later
        frame where not.

        The first of each kind is always made, so that a frame makes progress; the free ones after it are made while the
        time spent is under
        :data:`STATIC_FREE_SECONDS`, and any more while it is under the budget.
        """
        part = 1 if remake else 0
        share = 0.5 if remake else 1.0
        built, spent = self.built[part], self.spent[part]
        if self.busy and not remake:
            within = spent < STATIC_BUSY_SECONDS
        else:
            within = (built < self.free * share and spent < STATIC_FREE_SECONDS * share) or spent < self.seconds * share
        if built < 1 or within:
            return True
        self.deferred += 1
        if not remake:
            self.unbuilt += 1
        return False

    def spend(self, seconds: float, remake: bool = False) -> None:
        part = 1 if remake else 0
        self.built[part] += 1
        self.spent[part] += seconds


class FrameBuild:
    """What the views of one frame left to be made, counted together so that the frame is decided about once."""

    def __init__(self) -> None:
        self.shapes = False
        self.deferred = 0
        self.unbuilt = 0
        #: The seconds spent, which the budgets of a frame's views share.
        self.spent: Sequence[float] = ()

    def view(self, shaped: bool, budget: BuildBudget) -> None:
        """Count a view, ``shaped`` where it walked any shape, that made statics within ``budget``."""
        self.shapes = self.shapes or shaped
        self.deferred += budget.deferred
        self.unbuilt += budget.unbuilt
        self.spent = budget.spent


def same_pairs(shapes: Sequence[Any], pairs: Sequence[Any], flat: tuple[Any, ...]) -> bool:
    """Whether ``shapes``, ``(shape, path)`` pairs as many as ``pairs``, name the same shapes at the same paths in the
    same order, by identity.

    ``flat`` is the shapes and paths of ``pairs`` end to end.  A walk that is kept gives its frames the same pair
    objects, which are compared
    without being opened; pairs made again are compared by what they hold.
    """
    return all(map(operator.is_, shapes, pairs)) or all(map(operator.is_, itertools.chain.from_iterable(shapes), flat))


class Settled:
    """What a walk of a view's shapes found while nothing the store's shapes are drawn from changed.

    A later frame over the same shapes, with the same shapes hidden and drawn from the crowds' columns, in the same
    structure and with the count of
    changes where this left it, has the same entries: ``stored`` are the store's, ``known`` by shape, and ``rest`` the
    shapes the walk must still ask each frame.  What is not a field being
    set (a picture that arrives in a texture node, a morph target's weights, a source a cube map is read from) is looked
    at each frame in the
    statics of its entries that ``watching`` names, and every :attr:`REASK` frames the shapes are asked again whatever
    the frames showed.
    """

    def __init__(self, shapes: list, hidden: Any, changed: int, structure: tuple[int, int], stored: list, known: dict,
        rest: list,
                 worlds: list, bounded: bool, watching: Callable[[], Iterable[Any]], drawn: frozenset = frozenset(),
                 shared: frozenset = frozenset()) -> None:
        self.shapes, self.hidden, self.changed, self.structure = shapes, hidden, changed, structure
        #: The shapes of ``shapes`` at more than one path, which the store does not hold.
        self.shared = shared
        #: The shapes drawn from the crowds' columns, which the walk leaves out of ``stored`` and ``rest``.
        self.drawn = drawn
        #: The shapes and their paths, each pair's two end to end, which a frame's own are compared with by identity.
        self.flat = tuple(itertools.chain.from_iterable(shapes))
        self.stored, self.known, self.rest, self.worlds, self.bounded = stored, known, rest, worlds, bounded
        self.watching = watching
        #: How many frames this answered.
        self.age = 0
        #: What the entries of ``stored`` cast, made when first asked for.
        self.casters: Optional[list[Any]] = None
        #: What the frames over this walk ask of every entry, kept so that they ask once: the store's generation and the
        #: answer for each question
        #: (:meth:`token`), the entries of a kind (:meth:`among`, with the entries as a set) and their columns
        #: (:meth:`slots`).
        self._among: dict[str, tuple[int, list[Any]]] = {}
        self._tokens: dict[str, tuple[int, tuple[int, ...]]] = {}
        self._members: Optional[frozenset[Any]] = None
        self._waiting: Optional[list[Any]] = None
        self._slots: Optional[np.ndarray] = None

    def waiting(self) -> list[Any]:
        """The entries of the walk that ``watching`` names, found once: an entry that comes to be watched is one held
        anew, by a walk that is kept in place of this one.

        What the store holds of shapes the walk does not draw, a streamed tile's out of view, is not asked."""
        if self._waiting is None:
            members = self._members = frozenset(self.stored) if self._members is None else self._members
            self._waiting = [entry for entry in self.watching() if entry in members]
        return self._waiting

    def token(self, name: str, generation: int, wanted: Callable[[Any], Any]) -> tuple[int, ...]:
        """The identities of the entries ``wanted`` is true of, which stand for the set they are: asked of the entries
        once for each ``generation`` of the store, as the walk is kept."""
        held = self._tokens.get(name)
        if held is None or held[0] != generation:
            held = self._tokens[name] = (generation, tuple(itertools.compress(map(id, self.stored),  # noqa: OGC131 the entries are held by the walk
                map(wanted, self.stored))))
        return held[1]

    def among(self, name: str, generation: int, found: Callable[[], Iterable[Any]]) -> list[Any]:
        """The entries ``found()`` gives, the store's of the kind ``name``, that this walk holds, in its order: asked
        once for each
        ``generation`` of the store.  The list is the walk's, which a caller does not change."""
        held = self._among.get(name)
        if held is None or held[0] != generation:
            members = self._members
            if members is None:
                members = self._members = frozenset(self.stored)
            held = self._among[name] = (generation, [entry for entry in found() if entry in members])
        return held[1]

    def slots(self) -> np.ndarray:
        """The columns of the entries of the walk, in its order."""
        found = self._slots
        if found is None:
            found = self._slots = staticstore.columns_of(self.stored)
        return found

    REASK = 600
    #: The share of a walk's shapes that may differ from this walk's for :meth:`patched` to answer, and how many more
    #: matrices than shapes it keeps.
    PATCHED = 0.25
    MATRICES = 2

    def holds(self, shapes: list, hidden: Any, changed: int, structure: tuple[int, int],
        drawn: frozenset = frozenset()) -> bool:
        """Whether the walk of ``shapes`` now is what this one walked, with ``drawn`` the shapes the crowds' columns
        drew."""
        if (changed != self.changed or structure != self.structure or len(shapes) != len(self.shapes)
            or hidden != self.hidden
                or not (drawn is self.drawn or drawn == self.drawn)
                or self.age >= self.REASK or not all(entry.current() for entry in self.waiting())):
            return False
        if same_pairs(shapes, self.shapes, self.flat):
            self.age += 1
            return True
        return False

    def patched(self, shapes: list, hidden: Any, changed: int, drawn: frozenset = frozenset()) -> Optional['Patch']:
        """What the walk of ``shapes`` shares with this one where a few of its shapes differ (a LOD node changed its
        level), or None.

        The shapes this walk had that ``shapes`` has not, or has at another path, leave the entries; those ``shapes``
        has that this walk had not are
        the ``walk`` the frame still asks.  Nothing is answered for a walk that differs in more than :attr:`PATCHED` of
        its shapes, one the store
        was made from something else for, or one that keeps more than :attr:`MATRICES` matrices a shape.
        """
        if (changed != self.changed or hidden != self.hidden or drawn != self.drawn or self.age >= self.REASK
            or len(self.worlds) > self.MATRICES * len(shapes) + 16
                or not all(entry.current() for entry in self.waiting())):
            return None
        arrived = _missing_from(shapes, self.shapes)
        left = _missing_from(self.shapes, shapes)
        if len(left) + len(arrived) > self.PATCHED * len(shapes):
            return None
        leaving = _paths_by_shape(left)
        known = dict(self.known)
        gone = set()
        for shape, paths in leaving.items():
            for path in paths if shape in self.shared else (None,):
                if (entry := known.pop(shape if path is None else (shape, id(path)), None)) is not None:  # noqa: OGC131 the walk holds the path
                    gone.add(entry)
        rest = [each for each in self.rest if each[0] not in leaving or not _is_in(each, leaving)]
        return Patch(list(itertools.filterfalse(gone.__contains__, self.stored)), known, rest, list(self.worlds),
            arrived, self.bounded,
                      self.shared)


_SHAPE, _PATH = operator.itemgetter(0), operator.itemgetter(1)


def shared_shapes(pairs: Sequence[tuple[Any, Any]]) -> frozenset:
    """The shapes ``pairs``, ``(shape, path)``, have at more than one path."""
    return frozenset(shape for shape, count in collections.Counter(map(_SHAPE, pairs)).items() if count > 1)


def _contents(pairs: Sequence[tuple[Any, Any]]) -> Iterator[tuple[int, int]]:
    """The identities of the shape and the path of each of ``pairs``."""
    return zip(map(id, map(_SHAPE, pairs)), map(id, map(_PATH, pairs)), strict=True)


def _missing_from(pairs: Sequence[tuple[Any, Any]], others: Sequence[tuple[Any, Any]]) -> list[tuple[Any, Any]]:
    """Those of ``pairs`` whose shape ``others`` have not got at that path, in their order; shapes and paths are
    compared by identity.

    A kept walk gives its frames the same pair objects, which are set aside without being opened; only a pair that is
    not among
    ``others`` is looked for by what it holds.
    """
    held = set(map(id, others))
    unlike = list(itertools.compress(pairs, map(operator.not_, map(held.__contains__, map(id, pairs)))))
    if not unlike:
        return unlike
    same = set(_contents(unlike)).intersection(_contents(others))
    return [each for each in unlike if (id(each[0]), id(each[1])) not in same]  # noqa: OGC131 pairs and others hold the objects


def _paths_by_shape(pairs: Iterable[tuple[Any, Any]]) -> dict[Any, list[Any]]:
    """The paths a walk's shapes are at, by shape: a shape used under several parents is at several."""
    found: dict[Any, list[Any]] = {}
    for shape, path in pairs:
        found.setdefault(shape, []).append(path)
    return found


def _is_in(pair: tuple[Any, Any], paths: dict[Any, list[Any]]) -> bool:
    """Whether the shape of ``pair`` is at its path in ``paths``."""
    return any(path is pair[1] for path in paths.get(pair[0], ()))


class Patch(NamedTuple):
    """What a walk keeps of the one before it: the entries it still has, by shape and in a list, the shapes it must
    still ask each frame, the matrices
    held for the paths, the shapes to ask now, and whether every shape it kept has bounds."""

    stored: list
    known: dict
    rest: list
    worlds: list
    walk: list
    bounded: bool
    shared: frozenset


class Static:
    """What a shape draws with that does not change from frame to frame, kept until a field it was made from does.

    ``kind`` is ``mesh``, ``line``, ``point``, ``text`` (drawn from the node each frame) or ``none``
    for a shape that draws nothing on a render device.  ``tail`` is the material half of the object block.
    """

    #: The numbers of the statics made, one each: a draw names its static by it, which holds no reference to the static.
    _TOKENS = itertools.count(1)

    def __init__(self, device: Device, kind: str) -> None:
        self.device = device
        self.kind = kind
        #: Whether the static store has held the shape as this: the walks kept from frame to frame then know its entry.
        self.held = False
        #: Whether the text it draws could not be made: the shape is left out until a field set on it makes another static.
        self.failed = False
        self.token = next(Static._TOKENS)
        #: The points of the shape's bounding volume as the shadow plan reads them (``shadowlayers.entry_arrays``): None
        #: until asked, False where it offers none.
        self.caster_points: Any = None
        self.mesh: Optional[Mesh] = None
        self.tail = b''
        #: As :attr:`Draw.square_tail`.
        self.square_tail: Optional[bytes] = None
        self.resources: Optional[Resources] = None
        #: Where a run of the static store reads its maps from the table: the resources it binds in place of
        #: ``resources``, and the
        #: static's row of the table, which ``tail`` names.  None for a static that is not tabled.
        self.shell: Optional[Resources] = None
        self.mapping: Optional[bytes] = None
        self.extras = False
        #: What two shapes share when one instanced draw can draw them both, or None for a shape that draws alone.
        self.group_key: Any = None
        self.cull = 'none'
        self.front_face = 'ccw'
        self.blended = False
        #: As :attr:`Draw.modes`.
        self.modes: Any = None
        self.glass = False
        self.weighted = False
        #: The draw of the back faces with the appearance's back material, where it has one and the geometry is not
        #: solid.
        self.back: Optional[Static] = None
        #: Whether the material is alpha-masked: its fragments are discarded below a cut-off, so that its depth is not
        #: its triangles'.
        self.cutout = False
        #: Whether a fragment may be discarded: an alpha mask, or a fill that is not filled.
        self.discards = False
        #: Whether the geometry's arrays are relative to a point of its own (``PBRMesh.origin``), which places the
        #: shape.
        self.placed = False
        #: A mesh whose vertices are written while it lives (not ``PBRMesh.is_static``) and the
        #: :attr:`~OpenGLContext.scenegraph.pbrmesh.PBRMesh.deform_version` this was made at; None for any other shape.
        self.deformed: Optional[tuple[PBRMesh, int]] = None
        #: The shape's bounding volume where it has one with points, and whether it has, which lets the frame's
        #: projection be trimmed.
        self.volume: Any = None
        #: Whether the shape has a bounding volume, which lets the frame's projection be trimmed.
        self.bounded = False
        #: Whether the shape is drawn into the shadow maps (``shadowmath.casts_shadow``), which a field of it or of its
        #: material changes.
        self.casts = True
        #: The tail the static store holds for the shape where its draws read their maps from the table of textures:
        #: ``tail`` with the
        #: shape's row of the table (:func:`~OpenGLContext.passes.device.maptables.with_row`) in its state slot.  A draw
        #: of one shape reads
        #: ``tail``, whose state slot is the table of states'.
        self.stored_tail: Optional[bytes] = None
        #: Whether the shape is in the shadow maps and out of the frame (``Shape.shadowOnly``): it is no colour,
        #: G-buffer, pick or ray-hit draw.
        self.shadow_only = False
        #: Whether the shape is in the ray scene (``Shape.visibleToRays``).
        self.rays = True
        #: Whether the shape is a skinned mesh that is in the ray scene where the frame poses figures there
        #: (``shadowing.figures``).
        self.posed_rays = False
        #: Whether a ``RayProxy`` casts the shape's shadow where shadows are traced (``Shape.shadowByProxy``): it is
        #: then in no map of such a frame.
        self.proxied = False
        #: The geometry, where it is water: its ``waveStyle`` and ``wave_time`` move it in the vertex stage.
        self.wave: Any = None
        #: The vector that draws the shape as an octahedral impostor's card (``statetable.card_row``), None for a shape
        #: that is not one.
        self.card: Optional[np.ndarray] = None
        #: Whether its material scatters light beneath its surface (KHR_materials_volume_scatter).
        self.scatters = False
        #: Each texture node of the shape's maps with the picture it was made from: a new picture is a texture that has
        #: loaded or changed.
        self.pictures: list[tuple[Any, Any]] = []
        #: What a cube map or a 3D texture layer was made from: the call that gives its faces or its volume, and what it
        #: answered.
        self.sources: list[tuple[Callable[[], Any], Any]] = []
        #: The generated textures (``GeneratedCubeMapTexture``, ``RenderedTexture``) the shape wears.
        self.generated: list[Any] = []
        #: The geometry, where its mesh is skinned and the vertex stage poses it.
        self.skin: Any = None
        #: Whether the geometry has a FogCoordinate, whose depths are in the second vertex buffer.
        self.fog_depths = False
        #: Whether the material transmits light, and where it does the static that draws the shape as a generated
        #: texture's drawing
        #: has it: with no transmission, since GL draws glass into a generated texture as an opaque surface.
        self.transmissive = False
        self.captured: Optional[Static] = None
        #: Whether the shape's material carries a reflector (or the shape is water), so that the surface mirrors the
        #: scene.
        self.mirror = False
        #: The box of the posed geometry and the ``skin_version`` of the pose it holds, made by
        #: :meth:`~OpenGLContext.passes.device.crowddraws.DeviceCrowds.crowd_batch`.
        self.posed: Optional[tuple[int, np.ndarray]] = None
        #: What shapes share when a crowd of them is drawn from a table with no draw of its own for each
        #: (:meth:`~OpenGLContext.passes.device.crowddraws.DeviceCrowds.crowd_batch`);
        #: None for a shape that needs a draw of its own.
        self.crowd_key: Any = None

    def waits(self) -> bool:
        """Whether the static is made of something that can arrive or change with no field being set: a picture a
        texture node has not yet, a mesh that deforms, a source read each frame."""
        return self.deformed is not None or bool(self.sources) or any(image is None for _node, image in self.pictures)

    @property
    def through(self) -> bool:
        """Whether the surface is seen through, blended or glass: rays that are not shadows pass it by, and it gives no
        light."""
        return self.blended or self.glass

    def current(self) -> bool:
        """Whether every texture is the picture it was made with, and a deforming mesh is as deformed as it was."""
        if self.deformed is not None and self.deformed[0].deform_version != self.deformed[1]:
            return False
        for node, image in self.pictures:
            if image is not getattr(node, 'image', None):
                return False
        for read, held in self.sources:
            if read() is not held:
                return False
        return True


class CastFigures:
    """The casters of the static store's posed figures among ``casters`` and the others, each in their order, with the
    columns of the figures
    and the slots of their meshes: made once for as long as the list ``casters`` is the same one, which the walk keeps
    while it answers frames."""

    def __init__(self, casters: list[Draw]) -> None:
        self.casters = casters
        self.figures = [each for each in casters if each.stored_caster and each.skin is not None]
        self.others = casters if not self.figures else [each for each in casters
            if not (each.stored_caster and each.skin is not None)]
        self.slots = np.fromiter((each.slot for each in self.figures), np.int64, len(self.figures))
        self.skin_slots = SKIN_STATE.slots([each.skin for each in self.figures])


class Step(NamedTuple):
    """One step of a frame's colour passes.

    ``colour`` draws into the frame's target, which keeps what it holds after the first step; ``backdrop``
    copies the target for the glass that follows; ``weighted`` draws into the targets of order-independent
    transparency and lays them over the frame; ``sampled`` draws as ``colour`` does with the depth held read-only,
    for the draws that sample it.  ``through`` marks the steps that draw what lets light through, which a frame
    with screen-space corrections draws after them.
    """

    kind: str
    draws: list[Any]
    through: bool = False


class CasterBatch(NamedTuple):
    """The figures of one crowd that cast shadows: their mesh, worlds, first joints and boxes, as arrays.

    ``joints`` is each figure's scope value (``jointpalette.joint_scope``) and ``local`` makes the box of each, ``(n, 8,
    3)``, in its own
    space, when a frame plans shadows; ``joints`` is None and ``skin`` None for figures that are not posed.
    """

    mesh: Mesh
    worlds: np.ndarray
    joints: Optional[np.ndarray]
    local: Callable[[], np.ndarray]
    skin: Any
    #: The ``skin_version`` of each figure's pose, which a shadow map drawn from the poses is kept while it is the same;
    #: None for figures that are not posed.
    poses: Optional[tuple[int, ...]] = None
    #: Each figure's emissive colour, ``(n, 3)``, which says the figures that glow (``lights.emissive``); None for
    #: figures none of which glows.
    emissive: Optional[np.ndarray] = None

    def glows(self, threshold: float) -> np.ndarray:
        """Which figures glow at ``threshold`` (:func:`~OpenGLContext.passes.device.emitterlights.glowing`)."""
        if self.emissive is None:
            return np.zeros(len(self.worlds), dtype=bool)
        return emitterlights.glowing(self.emissive, threshold)


def _box_of(centre: np.ndarray, half: np.ndarray) -> tuple[float, float, float, float, float, float]:
    """A box's centre and half-extents as the six floats :meth:`Mesh.box` answers."""
    return (float(centre[0]), float(centre[1]), float(centre[2]), float(half[0]), float(half[1]), float(half[2]))


class Planned:
    """A frame ready to encode: its draws and uniform blocks, and the draws of each shadow map."""

    def __init__(self, draws: list[Draw], frame_block: bytes) -> None:
        self.draws = draws
        self.frame_block = frame_block
        #: Whether the frame is drawn as linear HDR and bloomed, and the tone curve and encoding it ends in.
        self.bloom = False
        #: The environment probe made for the part, None where it has none.
        self.probe: Optional[environmentprobe.Probe] = None
        #: Whether the composite adds the glow (the ``bloom`` option); a frame drawn as linear HDR for the temporal
        #: resolve alone does not.
        self.glow = True
        #: The size the frame's colour passes draw at where the frame is resolved over time, else None.
        self.scene_size: Optional[tuple[int, int]] = None
        self.tone = 0
        self.linear = False
        self.shadows: Optional[shadowlayers.ShadowPlan] = None
        self.shadow_block = bytes(shadowlayers.SHADOWS_BYTES)
        #: The view's lights as the light buffer and the tile buffer hold them.
        self.view_lights = lighttiles.ViewLights(lighttiles.rows_of([]))
        #: For each map: the ``Frame`` block its pass reads and its casters.
        self.layer_blocks: list[bytes] = []
        self.layer_draws: list[list[Draw]] = []
        #: For each map, whether it holds what its draws would draw, so that its pass is left out; and what the memory
        #: records once the frame is submitted.
        self.layer_kept: list[bool] = []
        self.shadow_pending: Optional[tuple] = None
        #: The lights the maps are planned from.
        self.lamps: list = []
        #: The maps the frame's probe captures read, which follow the view's own in ``layer_draws``: the index of the
        #: first,
        #: the depth array, how many layers of it they are, and the depth array of cubes.
        self.capture_maps: list[tuple[int, Texture, int, Texture]] = []
        #: The lamps of glowing shapes that shadow maps may be made for, as the view's lights hold them, and the index
        #: of the
        #: first of them in its light buffer; None where the frame draws no maps for them.
        self.lamp_lights: Optional[emitterlights.Emitters] = None
        self.lamp_base = 0
        self._lamp_table: Optional[np.ndarray] = None
        #: For a drawing of a probe capture: the depth arrays its surfaces read, in place of the frame's.
        self.own_maps: Optional[tuple[Texture, Texture]] = None
        #: The draws that cast shadows, whether or not the colour pass draws them instanced, other than what the static
        #: store's shapes cast, which is listed apart.
        self.loose_casters: list[Draw] = []
        self.stored_casters: list[Draw] = []
        #: The crowds drawn from a table of figures, which have no draws of their own, and the casters among them.
        self.crowd_casters: list[CasterBatch] = []
        #: The casters and crowd casters the shadow maps are drawn from: all of them, or where rays trace the rest,
        #: those rays do not meet.
        self.map_casters: list[Draw] = []
        #: ``map_casters`` split into the static store's posed figures and the rest (:class:`CastFigures`), where the
        #: maps are planned.
        self.cast_figures: Optional[CastFigures] = None
        self.cast_others: list[Draw] = []
        self.map_crowd_casters: list[CasterBatch] = []
        #: The instanced draw of each of those crowds.
        self.crowd_draws: list[Draw] = []
        #: Whether the view's reflections and its ambient occlusion are traced by ray query.
        self.traced_reflections = False
        self.traced_occlusion = False
        #: The draws of water the view shades by ray query after its opaque surfaces are lit (``water.traced``), which
        #: none of its steps draws.
        self.water_draws: list[Draw] = []
        #: Whether its diffuse bounce light is traced by ray query too.
        self.traced_gi = False
        self.crowd_shapes: set[Any] = set()
        #: The part's frame as the layer nodes are given it, and the renderers and paths of those that cast shadows.
        self.node_frame: Any = None
        self.node_casters: list[tuple[nodedrawers.NodeDrawer, Any]] = []
        #: The layer nodes among the casters whose proxy meshes are in the ray scene.
        self.proxy_casters: list[tuple[nodedrawers.NodeDrawer, Any]] = []
        self.layer_casters: list[tuple[Any, Any]] = []
        #: The colour the target starts as: transparent black under a Background that is not opaque.
        self.clear = (0.0, 0.0, 0.0, 1.0)
        #: The colour passes of the frame in order, which together draw ``draws``.
        self.steps: list[Step] = []
        #: Where a frame has pointer events: the events, the pick target's draws and the path each id of it names.
        self.pick_events: list[Any] = []
        self.pick_draws: list[Draw] = []
        self.pick_paths: list[Any] = []
        #: The opaque and glass draws whose material scatters light beneath its surface: the draws of the scatter
        #: buffer.
        self.scatter_draws: list[Draw] = []
        #: The part of the frame this plan draws (None for a frame of one), the shapes' draws before they were collapsed
        #: into groups, whether the part reads the shadow maps, and for the plan navigation drives, the plans of every
        #: part of the frame.
        self.part: Optional[frameparts.Part] = None
        #: Whether the part's view is cleared to a colour of its own before the part is drawn.
        self.fill = False
        self.model_view: np.ndarray = np.identity(4)
        self.projection: np.ndarray = np.identity(4)
        self.frame_slot = 0
        self.shadow_slot = 0
        #: Whether a generated texture's drawing is of the frame's own scene, so that the frame's shadow maps fall on
        #: it.
        self.of_frame = False
        self.draws_of_shapes: list[Draw] = []
        #: The shapes drawn from the static store, which have no draws of their own, and the kept walk they are the
        #: entries of where they are.
        self.stored: list[staticstore.Entry] = []
        self.stored_walk: Optional[Settled] = None
        #: The statics of the shapes under the scene's ``RayProxy`` nodes, each with its place in the world: in the ray
        #: scene and not drawn.
        self.ray_proxies: list[tuple[Static, np.ndarray]] = []
        #: The store's entry of each shape it holds this frame, by the shape.
        self.stored_by_shape: dict[Any, staticstore.Entry] = {}
        self.reads_shadows = True
        self.stack: list[Planned] = []
        #: The plans that draw the generated textures due this frame, on the plan navigation drives; for one of those,
        #: the node, its target and the face of a cube it draws (None for a picture).
        self.generated_plans: list[Planned] = []
        self.capture: Optional[tuple[Any, Any, Optional[int]]] = None
        #: For a drawing of a zone's probe: whether it is drawn as linear HDR, and the layer its cube is convolved into
        #: once its last face is drawn.
        self.hdr = False
        self.convolve: Optional[int] = None
        #: For a drawing of a mirror view: the tile of the atlas it is drawn into, and whether the mirrors seen in it
        #: read the copy of
        #: the atlas the frame began with, as against the atlas.
        self.tile: Optional[tuple[int, int, int, int]] = None
        self.reads_kept = False
        #: For the first mirror view of a frame, whether the atlas is copied aside before any is drawn, and for the
        #: last, whether the blurred
        #: levels are made after.
        self.keep_atlas = False
        self.mipmap_atlas = False
        #: Whether the plan reads a reflection (its draws are mirrors), and so binds the atlas.
        self.reflects = False
        #: Whether the frame writes the G-buffer for the screen-space passes, and the opaque lit draws it writes it
        #: with.
        self.screen_space = False
        #: Which of ``occlusion.method``, ``reflections.method`` and ``gi.method`` the frame applies.
        self.screen_space_options = (False, False, False)
        self.gbuffer_draws: list[Draw] = []
        #: The opaque lit draws that moved on their own since the frame before, each drawn alone in the motion pass, and
        #: the table of the matrices they read.
        self.motion_draws: list[Draw] = []
        self.motion_table = b''
        #: The projection the frame's draws were made with, the jitter of a frame resolved over time included.
        self.clip_projection: np.ndarray = np.identity(4)
        #: The volumetric fog of the frame (:func:`~OpenGLContext.passes.device.fogpasses.plan_for`), None where it has none.
        self.fog: Optional[fogpasses.FogPlan] = None

    def lamp_index(self, key: bytes) -> Optional[int]:
        """The index in this view's light buffer of the lamp that ``key`` names
        (:meth:`~OpenGLContext.passes.device.shadowlayers.LampShadows.key`); None where the view has not got it."""
        lamps = self.lamp_lights
        if lamps is None:
            return None
        if self._lamp_table is None:
            self._lamp_table = np.concatenate([lamps.position, lamps.facings()], axis=1)
        found = np.flatnonzero(np.all(self._lamp_table == np.frombuffer(key, dtype=np.float64), axis=1))
        return None if not len(found) else self.lamp_base + int(found[0])

    @property
    def casters(self) -> list[Draw]:
        """Every draw that casts a shadow."""
        return self.loose_casters + self.stored_casters

    def kept_walk(self) -> Optional[Settled]:
        """The kept walk whose entries ``stored`` are, None where the frame added entries to it or has no walk kept."""
        walk = self.stored_walk
        return walk if walk is not None and len(walk.stored) == len(self.stored) else None

    @property
    def traces_surfaces(self) -> bool:
        """Whether rays meet the view's surfaces, for its reflections, its occlusion, its water or its bounce light."""
        return self.traced_reflections or self.traced_occlusion or self.traced_gi or bool(self.water_draws)

    def map_draws(self) -> list[list[Draw]]:
        """The draws of each shadow map with a map's single casters one draw each, as a device that records no set of
        them draws."""
        return [[draw for each in layer for draw in (each.expanded() if isinstance(each, CasterRun) else (each,))]
            for layer in self.layer_draws]


class CasterRun(Draw):
    """A shadow map's draws of the single casters it sees, as one draw: each caster's mesh drawn once, with the object
    block of its own.

    ``rows`` are the casters of ``columns`` the map sees, ``members`` the template each is drawn as, and ``blocks``
    their object blocks,
    ``stride`` bytes each, which the frame's upload puts in the buffer at :attr:`offset`.
    """

    def __init__(self, columns: castercolumns.CasterColumns, seen: castercolumns.Seen, stride: int) -> None:
        super().__init__(None, b'', None, 'none', 'ccw', False, 0.0, kind='shadow_set')
        self.columns = columns
        self.rows = seen.rows
        #: The template of ``columns`` each caster is drawn as.
        self.templates = seen.members
        self.blocks = seen.blocks
        self.stride = stride

    def __len__(self) -> int:
        return len(self.rows)

    def expanded(self) -> list[Draw]:
        """The draws of the casters one at a time, each with its place in the buffer: what a device that records no set
        draws."""
        made = []
        for position, member in enumerate(self.templates.tolist()):
            template = self.columns.templates[member]
            at = position * self.stride
            draw = Draw(template.mesh, self.blocks[at:at + framescene.OBJECT_BYTES], None, 'none', 'ccw', False, 0.0,
                kind='shadow')
            draw.token, draw.skin, draw.clipped, draw.waved = template.token, template.skin, template.clipped, template.waved
            draw.offset = self.offset + at
            made.append(draw)
        return made


def placed_worlds(draw: Draw) -> Iterable[np.ndarray]:
    """The world matrix of each instance a draw stands for: its own, or one for each placement."""
    world = world_of(draw)
    if draw.placements is None:
        return (world,)
    return list(np.matmul(np.asarray(draw.placements, dtype=np.float64).reshape(-1, 4, 4), world))


def world_of(draw: Draw) -> np.ndarray:
    """The world matrix a draw was placed with this frame."""
    world = draw.world
    assert world is not None
    return world


def tail_glows(tail: bytes, threshold: float) -> bool:
    """Whether the material block ``tail`` glows at ``threshold``
    (:func:`~OpenGLContext.passes.device.emitterlights.glowing`): its emissive colour, the
    second vector of the block."""
    return len(tail) >= 28 and bool(emitterlights.glowing(np.frombuffer(tail, np.float32, 3, 16), threshold)[0])


def emits(draw: 'Draw') -> bool:
    """Whether ``draw`` is one ``lights.emissive`` makes lights of where its material glows: an opaque triangle mesh,
    drawn, not posed or waved."""
    return draw.kind == 'mesh' and not (draw.blended or draw.glass or draw.skin is not None or draw.waved
        or draw.world is None or draw.shadow_only)


def oit_enabled(context: Any) -> bool:
    """Whether blended surfaces are drawn order-independently: the definition's ``orderIndependentTransparency``."""
    from OpenGLContext.passes import oit  # noqa: PLC0415 the GL pass's module imports GL

    return oit.enabled(context)


def lets_through(draw: 'Draw') -> bool:
    """Whether the surface ``draw`` draws lets light through: blended or transmissive."""
    return bool(draw.glass or draw.blended)
