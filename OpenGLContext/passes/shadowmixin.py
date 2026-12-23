"""Shadow-map rendering mixin for shader-based FlatPass subclasses.

Captures each shadow-casting light's view of the scene into a depth map (a 2D map
for spot lights, a cascaded 2D-array for directional lights, a cube map for point
lights) and binds those maps + matrices so the lit shader can sample them. Mixes
into ``flatcore.FlatPass`` (or the PBR pass); a no-op unless ``use_shadows`` is on
and the scene has a supported shadow-casting light.

The depth pass reuses the existing lit pipeline driven by ``mode.matrix`` /
``mode.projection`` into a depth-only FBO, so it works across all geometry node
types (including ones that bind their own program). Shapes skip appearance setup
during the pass via the ``mode.shadow_pass`` flag.
"""
from __future__ import annotations

import dataclasses
import itertools
import logging
import operator
import weakref
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Optional, cast

import numpy as np

from OpenGLContext.render import immediate
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import CullMode, DepthState
from OpenGLContext.arrays import dot  # numpy re-export via vrml.arrays star import
from OpenGLContext import frustum as frustum_module
from OpenGLContext import renderoptions
from OpenGLContext.scenegraph import light as light_module
from OpenGLContext.passes import depthruns, shadowmath, shapestate
from OpenGLContext.passes.shadowmath import SPOT_FOV_MARGIN
from OpenGLContext.passes.shadowmath import (
    SHADOW_DEPTH_BIAS, SHADOW_MAX_RESOLUTION, SHADOW_POLYGON_OFFSET_FACTOR, SHADOW_POLYGON_OFFSET_UNITS, SHADOW_MIN_RESOLUTION, casts_shadow, light_depth_bias,
    per_light_shadow_resolution, shadow_intensity,
)
from OpenGLContext.passes.lighttable import LightSet
from OpenGLContext.passes.shadowcaps import ShadowCapabilities
from OpenGLContext.passes.shadowpool import _CascadeControllerMixin, _ShadowMapPoolMixin
from vrml.vrml97 import nodetypes

if TYPE_CHECKING:
    from OpenGLContext.passes.instancing import Batchers

log = logging.getLogger(__name__)


# Shadow depth-pass acne controls, named rather than scattered as literals.
# Polygon offset is the single *primary* control; the receiver shader adds a
# small constant depth bias plus a normal offset as secondary.  Nothing culls
# front faces on top of these: a third control pushing the same way over-biases
# into peter-panning and drops shadows from open, single-sided casters, and the
# per-geometry ``solid`` handling the nodes already do covers the same ground.
SHADOW_NORMAL_OFFSET = 0.02    # receiver normal offset, world units (shader)
#: The widest spot-light shadow frustum, in radians of full field of view,
#: drawn as one perspective map. Past it the map's texels spread too thin to
#: hold a shadow, and the spot is shadowed with a cube map as a point light is.
SPOT_PERSPECTIVE_LIMIT = light_module.SPOT_PERSPECTIVE_LIMIT


def shadow_read_order(choice: str, vendor: str) -> str:
    """``lazy`` or ``eager``: the order the lit programs read shadow maps in, for the context's ``shadowReads`` ``choice`` on a driver whose ``GL_VENDOR`` and ``GL_RENDERER`` are in ``vendor``

    ``auto`` is ``eager`` on NVIDIA and Intel drivers and ``lazy`` elsewhere. Reading every slot before the light walk is shorter than reading a light's map in the walk
    on a GTX 1650 Max-Q (fields camera of the town: 20.8 ms against 23.7 ms of GPU time; the lane camera is unchanged) and on an Intel RPL-P under Mesa (fields 30 ms
    against 80, lane 55 against 82); on a Radeon 8060S the two are equal.
    """
    if choice in ('lazy', 'eager'):
        return choice
    return 'eager' if any(name in vendor.lower() for name in ('nvidia', 'intel')) else 'lazy'


def spot_shadow_kind(cutoff: float, caps: Any) -> str:
    """'spot' for a perspective shadow map, 'point' for a cube map

    cutoff -- the spot's ``cutOffAngle``, the cone's half-angle in radians.
    A cone wider than :data:`SPOT_PERSPECTIVE_LIMIT` (X3D's default of pi/2
    among them) takes a cube map where the driver has cube shadows.
    """
    wide = 2.0 * float(cutoff) * SPOT_FOV_MARGIN > SPOT_PERSPECTIVE_LIMIT
    return 'point' if wide and caps is not None and caps.has_cube_shadow else 'spot'


def _casting_column(walked: Any) -> np.ndarray:
    """Whether the node of each path of the walk ``walked`` is drawn into the shadow maps, as a boolean array

    The walk's nodes are all shapes or neutral nodes. A shape's answer is its state's, held for the walk;
    a neutral node says for itself each time, as no state holds its answer.
    """
    casts = walked.column('casts', casts_shadow)
    loose = walked.derive('neutral', lambda: [at for at, node in enumerate(walked.nodes) if shapestate.neutral(node)])
    if loose:
        casts = casts.copy()
        for at in loose:
            casts[at] = casts_shadow(walked.nodes[at])
    return casts  # type: ignore[no-any-return]  # the walk's column is typed Any


def _local_box(volume: Any, box_visible: Any) -> Optional[tuple[Any, Any]]:
    """``(centre, half-extents)`` of a volume whose visibility is its box's; else None."""
    if type(volume).visible is not box_visible:
        return None
    points = np.asarray(volume.getPoints(), dtype='d')
    if points.shape != (8, 4):
        return None
    low, high = points[:, :3].min(axis=0), points[:, :3].max(axis=0)
    return (low + high) * 0.5, (high - low) * 0.5



class _CasterBoxes:
    """The boxes of a list of casters' volumes: which records they are, and each box's centre, half-extents and world matrix"""

    __slots__ = ('_beyond', '_boxed_at', '_placed', 'boxed', 'centres', 'halves', 'matrices', 'others')

    def __init__(self, boxed: list[int], others: list[int], centres: Any, halves: Any, matrices: Any) -> None:
        #: The positions of the records whose volume is a box.
        self.boxed = boxed
        #: The positions of the records whose volume is another kind, asked for itself.
        self.others = others
        self.centres, self.halves, self.matrices = centres, halves, matrices
        self._placed: Optional[tuple[np.ndarray, np.ndarray]] = None
        self._beyond: dict[tuple[bytes, float], np.ndarray] = {}
        self._boxed_at: Optional[np.ndarray] = None

    def subset(self, chosen: np.ndarray, count: int) -> '_CasterBoxes':
        """The boxes of the records at the ``chosen`` positions (increasing) of a list of ``count``, as a list of just those records has them"""
        member = np.zeros(count, dtype=bool)
        member[chosen] = True
        places = np.cumsum(member) - 1
        boxed_at = self.boxed_at
        taken = member[boxed_at]
        others = [int(places[at]) for at in self.others if member[at]]
        return _CasterBoxes(places[boxed_at[taken]].tolist(), others, self.centres[taken], self.halves[taken], self.matrices[taken])

    @property
    def boxed_at(self) -> np.ndarray:
        """:attr:`boxed` as an index array"""
        if self._boxed_at is None:
            self._boxed_at = np.asarray(self.boxed, dtype=np.intp)
        return self._boxed_at

    @property
    def placed(self) -> tuple[np.ndarray, np.ndarray]:
        """The boxes carried into world space, for :func:`~OpenGLContext.frustum.placed_boxes_outside`: made once, as the casters stand"""
        if self._placed is None:
            self._placed = frustum_module.place_boxes(self.centres, self.halves, self.matrices)
        return self._placed

    def beyond(self, reach: tuple[np.ndarray, float]) -> np.ndarray:
        """Which of the boxes lie wholly farther from a light's position than its radius; made once for each light

        Each box is its world axis-aligned extent: the centre moved by the matrix, the half sizes
        spread by the matrix's absolute rotation and scale.
        """
        position, radius = reach
        key = (np.asarray(position, dtype='d').tobytes(), float(radius))
        found = self._beyond.get(key)
        if found is None:
            centres, axes = self.placed
            gap = np.maximum(np.abs(centres - np.asarray(position, dtype='d')) - np.abs(axes).sum(axis=1), 0.0)
            found = self._beyond[key] = np.asarray(np.einsum('ni,ni->n', gap, gap) > radius * radius)
        return found


class _JointClaims:
    """The palette ranges a frame's figures hold, claimed from the frame's casters once however many views draw them.

    A figure with no pose to draw has no range, and a group holding one is drawn unskinned; the claim of
    the others is still taken, so a view of posed figures is not drawn in the rest pose because the crowd
    it was cut from also holds a figure that is not posed.
    """

    def __init__(self) -> None:
        self._bases: dict[Any, Optional[int]] = {}
        #: Each group's joint base for every one of its members in an array, by group; the key holds the group.
        self._members: dict[Any, Optional[np.ndarray]] = {}
        #: The bases of each group claimed from, by group; the key holds the group.
        self._claimed: dict[Any, Optional[dict[Any, int]]] = {}

    def bases_of(self, mode: Any, group: Any) -> Optional[dict[Any, int]]:
        """The joint base of each figure of ``group`` by geometry, or None if one of them has none."""
        owner = group.master if group.master is not None else group
        if owner in self._claimed:
            claimed = self._claimed[owner]
        else:
            claimed = self._claimed[owner] = self._claim(mode, owner)
        if claimed is not None or owner is group:
            return claimed
        bases: dict[Any, int] = {}
        for record in group.members:
            geometry = record[5].geometry
            base = self._bases[geometry]
            if base is None:
                return None
            bases[geometry] = base
        return bases

    def instance_bases(self, group: Any, bases: dict[Any, int]) -> np.ndarray:
        """The joint base of every instance of ``group``, in draw order, where ``bases`` is what :meth:`bases_of` answered for it.

        A group cut from another's takes its rows of the array made once for the other.
        """
        from OpenGLContext.passes.instancing import group_has_sets, instance_counts, member_joint_bases
        master = group.master
        if master is not None and group.rows is not None and not group_has_sets(master):
            if master not in self._members:
                owner_bases = self._claimed.get(master)
                self._members[master] = None if owner_bases is None else np.fromiter(
                    (owner_bases[record[5].geometry] for record in master.members), dtype=np.int64, count=len(master.members))
            held = self._members[master]
            if held is not None:
                return cast('np.ndarray', held[group.rows])
        return np.asarray(member_joint_bases(bases, group.members, instance_counts(group.members)), dtype=np.int64)

    def _claim(self, mode: Any, owner: Any) -> Optional[dict[Any, int]]:
        """Claim every figure of ``owner`` not claimed yet and write their poses into the palette in one call."""
        from OpenGLContext.scenegraph import skinning
        pending: list = []
        for record in owner.members:
            geometry = record[5].geometry
            if geometry in self._bases:
                continue
            claimed = geometry.skin_claim(mode)
            if claimed is None:
                self._bases[geometry] = None
                continue
            base, matrices = claimed
            self._bases[geometry] = base
            if matrices is not None:
                pending.append((base, matrices))
        if pending:
            palette = skinning.palette_for(mode)
            if palette is not None:
                palette.write_runs(pending)
        found: dict[Any, int] = {}
        for record in owner.members:
            geometry = record[5].geometry
            base = self._bases[geometry]
            if base is None:
                return None
            found[geometry] = base
        return found


class _ReachState:
    """What a depth map was drawn from where it follows the casters inside a volume (a point light's radius, a spot's cone, a cascade): those casters as the objects that place and bound them, and their poses.

    The objects are held, so an equal answer means the same objects and not an address a later object has been given.
    """

    __slots__ = ('extra', 'objects', 'poses', 'records')

    def __init__(self, records: list, extra: Any = None) -> None:
        #: The casters themselves, in the order of the pool they were taken from.
        self.records = records
        self.objects = tuple([item for record in records for item in (record[2], record[3], record[5])])
        self.poses = tuple([geometry.skin_version for geometry in
                            (getattr(record[5], 'geometry', None) for record in records)
                            if geometry is not None and getattr(geometry, 'skin_joints', None) is not None])
        self.extra = extra

    def __eq__(self, other: object) -> bool:
        return (other is self) or (isinstance(other, _ReachState) and len(self.objects) == len(other.objects)
                and all(map(operator.is_, self.objects, other.objects))
                and self.poses == other.poses and self.extra == other.extra)

    __hash__ = None  # type: ignore[assignment]  # compared by what it holds, never a key


#: The most lights whose reach answers are kept for one caster set.
_MOST_REACHES = 64

#: The most caster lists whose boxes are kept: the frame's pool, what the camera sees and what each light and view keep of them.
_MOST_BOX_LISTS = 16

#: The eight corners of the cube of half-side 1 about the origin.
_CUBE_CORNERS = np.array([[x, y, z] for x in (-1.0, 1.0) for y in (-1.0, 1.0) for z in (-1.0, 1.0)])


class ShadowMapMixin(_CascadeControllerMixin, _ShadowMapPoolMixin):
    """Adds shadow-map depth pre-pass + uniform binding to a FlatPass."""

    if TYPE_CHECKING:
        pipeline: Any

    def prepareShadowReads(self, shader: Any) -> None:
        """Have the lit programs read shadow maps in the order the context's ``shadowReads`` names, and hold the code of soft shadows while the context asks for them

        Both change how the programs are compiled. Called before the frame's programs are compiled.
        """
        soft = getattr(shader, 'set_soft_shadows', None)
        if soft is not None:
            soft(self.shadow_soft)
        ask = getattr(shader, 'set_shadow_reads', None)
        if ask is None:
            return
        choice = renderoptions.option_choice(self, 'shadowReads')
        device = RenderCapabilities.detect() if choice == 'auto' else None
        ask(shadow_read_order(choice, '%s %s' % (device.vendor, device.renderer) if device is not None else ''))

    def instanceMinimum(self) -> int:
        """Smallest caster group worth one instanced depth draw.

        The host FlatPass overrides this with the environment-settled figure;
        the fallback here is what lets the depth-grouping logic be exercised
        without standing up a whole pass and a GL context.
        """
        return 8

    if TYPE_CHECKING:
        # Attributes/methods the host FlatPass supplies; declared for the type
        # checker so the mixin can reference them on ``self``.
        paths: Any
        matrix: np.ndarray
        projection: np.ndarray
        _caster_points: Optional[np.ndarray]
        frameState: Any
        _zoneHidden: Any

        def zoneShown(self, gathered: Any) -> Optional[np.ndarray]: ...
        def getModelView(self) -> np.ndarray: ...
        def frameGather(self) -> Any: ...
        def renderFailed(self, where: str, node: Any, err: BaseException) -> None: ...
        def batchingFunctions(self) -> Batchers: ...
        def layerPaths(self, kind: type, layer: Any = ...) -> Sequence[Any]: ...
        def shadowCandidates(self) -> Sequence[Any]: ...
        def lightSet(self) -> LightSet: ...
        def layerMask(self, gathered: Any, frame: Any = None) -> Optional[np.ndarray]: ...

    use_shadows: bool = False
    shadow_pass: bool = False
    shadow_resolution: int = 2048
    shadow_cube_resolution: int = 1024
    # Directional-shadow cascade budget. Each extra cascade re-renders + clears a
    # full-resolution depth layer every frame, so cascades are treated as a
    # *premium* feature: the effective count is scaled down from this ceiling by
    # available VRAM and measured frame rate (see _effectiveCascades). Set
    # shadow_cascades_adaptive=False to pin the count at shadow_cascades.
    shadow_cascades: int = 4
    shadow_cascades_adaptive: bool = True
    shadow_soft: bool = False

    # Cascade-count control (fps-adaptive) lives in _CascadeControllerMixin; the
    # depth-array / cube-array / cube-map pools, _shadow_caps and
    # _shadow_bindings in _ShadowMapPoolMixin.

    # Camera-independent caster geometry, cached across frames. The world
    # points and per-caster AABB corners depend only on the casters' transforms
    # and bounding volumes, so they are recomputed only when a caster moves
    # (detected via _casterSignature), not on every camera move.
    _caster_signature: Optional[tuple] = None
    #: Counts the values :attr:`_caster_sig` has been given. Two ``id()`` signatures can be equal with
    #: casters moved between them, since a freed matrix leaves its address to a later one, so what a map
    #: was drawn for is recorded as this number.
    _caster_version = 0
    #: The matrices and volumes :attr:`_caster_sig` names, held so no new one has the address of one it names.
    _caster_held: tuple = ()
    #: The ``skin_version`` of each caster whose mesh a joint palette poses, in the pool's order: what a depth map of posed casters was drawn from besides ``_caster_version``.
    _caster_poses: tuple = ()
    _caster_posed: Optional[tuple[list, list]] = None
    #: The caster pool the last walk made, with the layer mask it was made for: ``(walk, mask, records)``.
    _caster_pool: Optional[tuple[Any, tuple[Optional[bytes], frozenset[Any]], list]] = None
    #: The candidate lights the casting ones were found among, whether cube maps were available, and the casting ones.
    _caster_lights: Optional[tuple[Any, bool, list[tuple[int, Any]]]] = None
    _caster_points_raw: Optional[np.ndarray] = None
    _caster_aabb: Optional[np.ndarray] = None
    #: Each directional light's last cascades, by slot, made on first use: what
    #: ``shadowFarInterval`` draws from again.
    _cascadeMemo: dict[int, tuple[Any, ...]]
    #: Each box volume's own centre and half-extents, by ``id``, with the
    #: volume held so a reused address is not mistaken for it. A volume is
    #: the same object while its shape is unchanged, so this is worked out
    #: once per shape rather than once per light per frame.
    _local_boxes: Optional[dict[int, tuple[Any, Any]]] = None
    #: What :meth:`_castersInReach` last answered, by light: ``(pool, _caster_version, _caster_poses, answers)``.
    #: The last item is the frame it was last read in, in a list so a read can set it.
    _reach_held: Optional[tuple[list, int, tuple, dict[tuple[Any, ...], Any], list[int]]] = None
    #: The caster lists :meth:`_casterBoxes` last made arrays for, each with them and the frame it was last read in.
    _caster_boxes: list[tuple[list, _CasterBoxes, list[int]]] = []
    #: Counts the frames whose shadow pass has begun; what a held answer's last read is compared with by :meth:`_ageCasterMemos`.
    _shadow_frames = 0
    #: The occluder list :meth:`_casterCorners` last made corners for, with them.
    _caster_corners: Optional[tuple[list, tuple[list[int], list[int], Optional[np.ndarray]]]] = None
    #: What each individual caster's geometry came out as, so that one thing
    #: moving does not re-derive the rest. Two frames' worth, turned over by
    #: :meth:`_turnOverCasterGeometry`. See :meth:`_casterWorldGeometry`.
    _caster_geometry_cache: Optional[dict[tuple, tuple]] = None
    _caster_geometry_previous: Optional[dict[tuple, tuple]] = None

    # Per-light depth-map reuse. Maps a depth slot (texture and layer) -> what the
    # slot's depth map was last rendered from: the light, the view and projection
    # it was drawn with and the caster set. A spot/point map is camera-independent,
    # so an unchanged entry means last frame's depth is still valid and the depth
    # pass can be skipped. Directional maps re-fit to the camera every frame and
    # are never entered here.
    _depth_map_cache: Optional[dict] = None  # type: ignore[assignment]  # base infers None (assigned in disposeShadowMaps); precise type here
    #: What each directional light's last cascades drew, by depth layer: ``(key, binding)``, where the key is
    #: everything the layers were drawn from. The same key finds the layers as they were and the binding is
    #: answered again. Dropped with the maps; a layer another light draws into is dropped from it.
    _directional_held: Optional[dict[tuple[Any, int], tuple[tuple[Any, ...], dict]]] = None

    #: How many casting lights draw into the shared depth array this frame at most; set by the shadow pass.
    _array_lights: int = 0

    @property
    def _caster_sig(self) -> Optional[tuple]:
        """The caster set's signature: what :meth:`_casterSignature` made of the casters' matrices and volumes"""
        return self._caster_signature

    @_caster_sig.setter
    def _caster_sig(self, value: Optional[tuple]) -> None:
        self._caster_signature = value
        self._caster_version += 1

    #: The point a cube capture is drawn around and the distance its probes spread over, while a capture's shadows are drawn
    #: (:meth:`shadowsAround`); None for a frame's own, whose cascades are fitted to the view.
    _shadow_fit: Optional[tuple[np.ndarray, float]] = None

    @property
    def _directional_memo(self) -> dict[tuple[Any, int], tuple[tuple[Any, ...], dict]]:
        """What each depth layer was last drawn from, made on first use"""
        if self._directional_held is None:
            self._directional_held = {}
        return self._directional_held

    # Depth-pass instance grouping, cached across frames + lights. The
    # group/single partition depends only on the caster set (geometry keys), so a
    # static scene reuses it every frame, and two directional lights that cull to
    # the same occluder set share one build. Keyed on the caster signature (a moved
    # caster invalidates) and the occluder set's path identities (a change in which
    # casters a light sees invalidates). Bounded to a handful of entries.
    _depth_grouping_cache: Optional[dict] = None  # type: ignore[assignment]  # base infers None (assigned in disposeShadowMaps); precise type here
    #: The grouping of the frame's casters, kept while the shapes and their states are the same.
    _depth_group_memo: Optional[Any] = None
    #: The frame's casters, what their grouping was made for, the grouping's groups and where each record is in them.
    _depth_pool_index: Optional[tuple[list, tuple, list, dict[int, tuple[int, int]]]] = None
    #: The palette ranges the frame's figures were claimed into: see :meth:`_jointBases` and :meth:`jointClaims`.
    _depth_bases: Optional['_JointClaims'] = None

    #: Whether a point light's instanced casters are drawn into the six faces of its cube at once; None until asked.
    _layered_cubes: Optional[bool] = None

    # -- public hooks ------------------------------------------------------
    def renderShadowMaps(self, toRender: list) -> None:
        """Render depth maps for all shadow-casting lights this frame.

        ``toRender`` is the active view's draw list, which the directional
        cascades are fitted to. Whether there is anything to cast is a question
        about the whole scene, not about that view: a view looking at the sky
        still leaves every other view its shadows, and a caster behind the
        camera still casts into it. Where the active view holds no caster the
        cascades are fitted to the whole caster pool.
        """
        self._shadow_bindings = []
        self._beginDepthFrame()
        self._ageCasterMemos()
        if not self.use_shadows:
            return
        shader = self.shader_program
        if shader is None or shader.program is None:
            return
        # Let geometry opt out of casting shadows (``node.castShadow = False``) — dense
        # alpha foliage (grass) is expensive to render into every cascade for little
        # visual gain. This keeps the opted-out geometry out of the cascade fit /
        # camera-visible occluder set; the depth-pass caster pool excludes it in
        # _shadowCasterRecords, so it is skipped there too.
        toRender, occluder_points = self._visibleCasters(toRender)

        caps = self._ensureShadowCaps()
        self._applyPerLightShadowSettings(caps)
        shader.use(lit=True)
        # Assign the shadow samplers to distinct units up front: even unused they
        # are active samplers, and leaving the 2D-array/cube samplers aliasing
        # unit 0 (a 2D target) is an illegal draw in the depth pass.
        shader.init_shadow_samplers()
        shader.set_shadow_count(0)  # don't sample stale maps during the depth pass

        camera_view = np.asarray(self.getModelView(), dtype='d')
        camera_proj = np.asarray(self.projection, dtype='d')
        # The cascades are fitted to the camera-visible geometry (resolution follows what
        # you can see)...
        # ...but the caster POOL must not be limited to the camera frustum: an
        # object behind the camera can still cast a shadow onto visible geometry
        # (walk forward past a column and its shadow must not pop out). Refresh the
        # full renderable set + its camera-independent world geometry (reusing last
        # frame's when nothing moved); per-light _cullOccluders then keeps only the
        # casters in each light's frustum.
        self._refreshCasterData()
        if occluder_points is None:
            occluder_points = self._caster_points_raw
        if occluder_points is None:
            return      # nothing in the scene offers a bound to cast from
        # Spot/point near-far must bound the whole caster pool, not the
        # camera-visible subset: fitting them to occluder_points let a caster
        # outside the camera frustum fall past the near/far planes, so its shadow
        # popped as the camera moved. Fall back to the camera-visible points only
        # if the scene has no bounding volumes at all.
        if self._caster_points is None:
            self._caster_points = occluder_points

        max_slots = min(caps.max_shadow_lights(), shader.MAX_SHADOW_LIGHTS)
        needed, self._array_lights = self._arrayUse(caps, max_slots)
        self._reserveLayers(needed)
        # A light zones confine to their shapes has no shadow to draw while
        # none of those shapes is in view.
        zoned = getattr(self, 'zoneLightSeen', None)
        frusta = self._shadowFrusta() if zoned is not None else None
        slot = 0
        # Each map's pass puts the framebuffer and viewport it found back from the
        # state cache's memo, so the batch asks the driver for nothing per cascade
        # or cube face.
        for light_index, path in self._shadowCasters(caps):
            light_node = path[-1]
            if slot >= max_slots:
                break
            if frusta is not None and zoned is not None \
                    and not zoned(light_node, frusta):
                continue
            binding = self._renderLight(
                path, light_node, slot, light_index,
                camera_view, camera_proj, occluder_points, caps,
            )
            if binding is not None:
                binding['path'] = path
                binding['intensity'] = shadow_intensity(light_node)
                self._shadow_bindings.append(binding)
                slot += 1

    @staticmethod
    def _castingRecords(toRender: list) -> list:
        """The records of ``toRender`` whose shape is drawn into the shadow maps, in their order

        The walk holds whether each path's shape casts, so a record set made from it asks no shape.
        """
        walked = getattr(toRender, 'walked', None)
        if walked is None or not shapestate.all_columnar(toRender):
            return [r for r in toRender if casts_shadow(r[5])]
        casts = _casting_column(walked)
        if casts.all():
            return list(toRender)
        rows = cast(Any, toRender).rows      # a record set that has a walk has its rows in it
        return [toRender[at] for at in np.flatnonzero(casts[rows]).tolist()]

    def _shadowCasters(self, caps: ShadowCapabilities) -> list[tuple[int, Any]]:
        """Each candidate light that casts a shadow, as ``(its index among the candidates, its path)``

        Made again only for another list of candidates, which a scene that lists its lights by cell
        answers as the same list while none of its lights changes.
        """
        candidates = self.shadowCandidates()
        held = self._caster_lights
        if held is not None and held[0] is candidates and held[1] == caps.has_cube_shadow:
            return held[2]
        found = [(index, path) for index, path in enumerate(candidates) if self._castsShadow(path[-1], caps)]
        self._caster_lights = (candidates, caps.has_cube_shadow, found)
        return found

    def _arrayUse(self, caps: ShadowCapabilities, max_slots: int) -> tuple[int, int]:
        """The layers of the shared depth array the lights that cast a shadow use, and how many lights use it

        Slot ``s`` of a directional light uses the layers ``s * MAX_CASCADES`` up to its cascades, which are
        at most :meth:`_cascadeCeiling`, and that of a spot light the layer ``s * MAX_CASCADES``. Every light
        that could take a slot is counted, which is the most the frame can use.
        """
        shader = self.shader_program
        assert shader is not None  # a pass that draws shadows has its program
        ceiling = self._cascadeCeiling()
        needed = 0
        lights = 0
        slot = 0
        for _light_index, path in self._shadowCasters(caps):
            light_node = path[-1]
            if slot >= max_slots:
                break
            if isinstance(light_node, light_module.DirectionalLight):
                used = ceiling
            elif isinstance(light_node, light_module.SpotLight):
                used = 1
            else:
                used = 0
            lights += 1 if used else 0
            needed = max(needed, slot * shader.MAX_CASCADES + used)
            slot += 1
        return needed, lights

    def _shadowLightSlots(self, bindings: Sequence[dict]) -> list[tuple[int, bool]]:
        """For each shadow map, the light slot the view bound its light to, and whether it did

        A view binds its lights in its own order, so a map's light is found by
        its path. A map whose light the view bound no slot for is given a slot
        no other map's light has, to be drawn with no strength.
        """
        bound = getattr(self, 'boundPaths', None)
        if not bound:
            return [(b['light_index'], True) for b in bindings]
        found: list[Optional[int]] = []
        for b in bindings:
            path = b.get('path')
            found.append(next((n for n, each in enumerate(bound) if each is path), None))
        taken = {n for n in found if n is not None}
        spare = (n for n in itertools.count() if n not in taken)
        return [(n, True) if n is not None else (next(spare), False) for n in found]

    def _visibleCasters(self, toRender: list) -> tuple[list, Optional[np.ndarray]]:
        """The camera-visible records that cast a shadow, and their world points for fitting the cascades

        Held with a set of records that is held (:class:`~OpenGLContext.passes._flat.RenderSet`)
        while every record is a shape, whose answer is its state's; a neutral node says each time
        whether it casts a shadow.
        """
        def work() -> tuple[list, Optional[np.ndarray]]:
            casting = self._castingRecords(toRender)
            return casting, (self._occluderPoints(casting) if casting else None)
        found: tuple[list, Optional[np.ndarray]] = shapestate.derived(toRender, 'shadow casters', work, neutral_nodes=False)
        return found

    def bindShadowUniforms(self, fitted: bool = True) -> None:
        """Bind rendered shadow maps onto every shadow-receiving program.

        Call after the lights are set, once per view drawn. The maps are the
        same for every view; what is set per view is how the view's eye space
        reaches each light's clip space, composed here from the camera the pass
        is looking through. ``fitted`` says whether that camera is the one the
        directional cascades were fitted to: a view that is not chooses each
        fragment's cascade by which map holds it, since the split distances are
        measured along the fitted camera.

        The lit program *and* the vertex-colour program both sample shadows,
        so their uniforms are set in turn; the depth textures are shared GL
        state and bind only once.
        """
        shader = self.shader_program
        if shader is None or shader.program is None:
            return
        bindings = self._shadow_bindings or []
        caps = self._shadow_caps
        camera_view = np.asarray(self.getModelView(), dtype='d')
        eye_to_world = np.linalg.inv(camera_view).astype('f')
        # Shared depth array (spot + CSM) and, when packed, the point cube-array
        # are GL texture state -> bind once for the whole frame.
        if self._shared_array is not None:
            shader.bind_shadow_array(self._shared_array.texture)
        if shader.shadow_cube_array and self._shared_cube_array is not None:
            shader.bind_cube_array(self._shared_cube_array.texture)
        soft = self.shadow_soft
        source_reads = int(renderoptions.number(
            self, 'shadowSourceReads',
            renderoptions.env_number_once('OPENGLCONTEXT_SHADOW_SOURCE_READS', 32, integer=True))) if bindings else 0
        for prog in shader.shadow_receiver_programs():
            shader._shadow_program = prog
            shader._bind_program(prog)
            shader.init_shadow_samplers()
            if not bindings:
                shader.set_shadow_count(0)
                continue
            shader.set_shadow_params(
                resolution=self.shadow_resolution,
                normal_offset=self._normalOffset(),
                soft=soft,
                gather=bool(caps and caps.has_texture_gather),
                light_size=self._lightSize(),
                source_reads=source_reads,
                eye_to_world=eye_to_world,
                cascade_by_fit=not fitted,
            )
            for b, (light_slot, lit) in zip(bindings, self._shadowLightSlots(bindings), strict=True):
                shader.set_shadow_intensity(b['slot'], b.get('intensity', 1.0) if lit else 0.0)
                if b['kind'] == 'spot':
                    shader.bind_spot_slot(
                        b['slot'], light_slot,
                        shadowmath.shadow_matrix_eye(camera_view, *b['light']),
                        b['bias'])
                elif b['kind'] == 'directional':
                    shader.bind_csm_slot(
                        b['slot'], light_slot,
                        [shadowmath.shadow_matrix_eye(camera_view, view, proj)
                         for view, proj in b['lights']],
                        b['splits'], b['biases'], b.get('fade'))
                elif b['kind'] == 'point':
                    shader.bind_cube_slot(b['slot'], light_slot, b['texture'],
                                          b['light_pos'], b['near'], b['far'],
                                          b['bias'], b.get('source', 0.0))
            shader.set_shadow_count(len(bindings))
        shader._shadow_program = None
        shader._bind_program(shader.program)

    def bindNoShadows(self) -> None:
        """Have every shadow-receiving program read no shadow map

        For a layer of a stack other than the one the maps were made for
        (:mod:`OpenGLContext.passes.layerpass`), whose lights are not the ones
        the maps' slots name.
        """
        shader = self.shader_program
        if shader is None or shader.program is None:
            return
        for prog in shader.shadow_receiver_programs():
            shader._shadow_program = prog
            shader._bind_program(prog)
            shader.init_shadow_samplers()
            shader.set_shadow_count(0)
        shader._shadow_program = None
        shader._bind_program(shader.program)

    # -- light dispatch ----------------------------------------------------
    def _renderLight(self, path: Any, light_node: Any, slot: int, light_index: int,
                     camera_view: np.ndarray, camera_proj: np.ndarray,
                     occluder_points: np.ndarray,
                     caps: ShadowCapabilities) -> Optional[dict]:
        # Spot/point fit their near-far to the full caster pool (self._caster_points);
        # only the directional cascades still follow the camera-visible
        # occluder_points.
        if isinstance(light_node, light_module.SpotLight):
            cutoff = float(getattr(light_node, 'cutOffAngle', 0.785))
            if spot_shadow_kind(cutoff, caps) == 'point':
                return self._renderPoint(path, light_node, slot, light_index, caps)
            return self._renderSpot(path, light_node, slot, light_index)
        if isinstance(light_node, light_module.DirectionalLight):
            return self._renderDirectional(path, light_node, slot, light_index,
                                           camera_view, camera_proj, occluder_points)
        if isinstance(light_node, light_module.PointLight):
            return self._renderPoint(path, light_node, slot, light_index, caps)
        return None

    def _renderSpot(self, path: Any, light_node: Any, slot: int,
                    light_index: int) -> Optional[dict]:
        tmatrix = np.asarray(path.transformMatrix(), dtype='d')
        pos = self._world_point(light_node.location, tmatrix)
        if not self._lightInView(pos, light_node):
            return None
        direction = self._world_dir(light_node.direction, tmatrix)
        if direction is None:
            return None
        cutoff = float(getattr(light_node, 'cutOffAngle', 0.785))
        # The map follows the casters inside the cone and the light's radius: its depth range is fitted
        # to them, and it is drawn again when one of them changes and not when another caster does. The cone is
        # found with the view fitted to every caster, whose side planes are the same whatever near and far
        # are fitted. Nothing here reads the camera, so the shadow does not move with it.
        caster_points = self._caster_points
        pool = self._toRender_cache
        if caster_points is None or pool is None:
            return None
        reach = self._lightReach(light_node, pos, tmatrix)
        view, proj, inside, state = self._castersInCone(pos, direction, cutoff, reach, pool, caster_points)
        smap = self._shared_map()
        layer = slot * self.shader_program.MAX_CASCADES
        # R2: the spot depth map is camera-independent, so skip the depth pass when
        # the light + casters are unchanged and the texture layer is intact. The
        # binding keeps the light's own matrices, and bindShadowUniforms folds in
        # the camera of each view it is drawn for.
        drawn_from = (view.tobytes(), proj.tobytes(), self.shadow_resolution)
        if not self._depthMapFresh(light_node, drawn_from, (smap.texture, layer), state):
            # What a directional light left in the layer is gone.
            self._directional_memo.pop((smap.texture, layer), None)
            whole = self._clearsWholeArray(smap)
            bind = smap.keep_layer if whole else smap.bind_layer
            if not bind(layer, self.shadow_resolution, self._array_layers()):
                return None
            try:
                if inside:
                    self._renderDepth(inside, view.astype('f'), proj.astype('f'))
            finally:
                smap.unbind()
            self._markDepthRendered(light_node, drawn_from, (smap.texture, layer), state)
        return {'kind': 'spot', 'slot': slot, 'light_index': light_index,
                'light': (view, proj),
                'bias': shadowmath.depth_bias_terms(
                    proj, light_depth_bias(light_node), self.shadow_resolution)}

    def _renderDirectional(self, path: Any, light_node: Any, slot: int,
                           light_index: int, camera_view: np.ndarray,
                           camera_proj: np.ndarray,
                           occluder_points: np.ndarray) -> Optional[dict]:
        tmatrix = np.asarray(path.transformMatrix(), dtype='d')
        direction = self._world_dir(light_node.direction, tmatrix)
        if direction is None:
            return None
        # Fit cascades over the visible depth range bounded by the occluders.
        fit = self._shadow_fit
        if fit is None:
            near, far = self._scene_depth_range(camera_view, occluder_points)
        else:
            # a capture looks every way from its point: the cascades are nested cubes about it, out to the farthest caster
            pool = self._caster_points_raw if self._caster_points_raw is not None else occluder_points
            far = max(1.0, float(np.linalg.norm(np.asarray(pool, dtype='d').reshape(-1, 3) - fit[0], axis=1).max()) + fit[1])
            near = max(0.1, 0.05 * far)
        distance = float(renderoptions.number(self, 'shadowDistance', 0.0))
        fade = shadowmath.shadow_fade(distance)
        if fade is not None:
            far = max(near + 1.0, min(far, distance))
        count = max(1, min(self._effectiveCascades(), self.shader_program.MAX_CASCADES))
        splits = shadowmath.cascade_splits(near, far, count)
        smap = self._shared_map()
        base_layer = slot * self.shader_program.MAX_CASCADES
        interval = max(1, int(renderoptions.number(
            self, 'shadowFarInterval',
            renderoptions.env_number('OPENGLCONTEXT_SHADOW_FAR_INTERVAL', 1, integer=True))))
        # The cascades are fitted to the camera and the casters, so the layers a light drew last
        # frame hold what this frame would draw while those, the light and the layers are as they were.
        memo_key = None
        if interval == 1:
            memo_key = (light_node, direction.tobytes(), camera_view.tobytes(), camera_proj.tobytes(),
                        None if fit is None else (fit[0].tobytes(), fit[1]),
                        occluder_points.tobytes(), self._caster_version, self._caster_poses, count, near, far, distance,
                        self.shadow_resolution, self._array_layers(), light_depth_bias(light_node))
            remembered = self._directional_memo.get((smap.texture, base_layer))
            if remembered is not None and remembered[0] == memo_key:
                return remembered[1]
        # Per-caster AABBs of the whole caster pool (not just the camera-visible
        # occluders): each cascade's ortho is fitted to the receiver frustum, so an
        # up-sun caster would be clipped by the near plane and its shadow vanish.
        # Cached across frames + shared by both directional lights; recomputed
        # only when a caster moves.
        caster_bounds = self._caster_aabb
        # Build every cascade's (view, proj) up front, collecting the receiver
        # corners of all cascades.
        kept = self._cascadesKept(slot, direction, count, smap) if interval > 1 else None
        cascades = []
        all_corners = []
        prev = near
        for c in range(count):
            far_d = splits[c]
            if fit is None:
                near_frac = self._depth01(camera_proj, prev)
                far_frac = self._depth01(camera_proj, far_d)
                corners = shadowmath.frustum_corners_world(
                    camera_view, camera_proj, near_frac, far_frac)
            else:
                corners = fit[0] + far_d * _CUBE_CORNERS
            reused = False
            if interval > 1 and c > 0:
                held = kept.get(c) if kept is not None else None
                if held is not None and not self._cascadeDue(c, interval) \
                        and shadowmath.cascade_covers(held[0], held[1], corners):
                    view, proj = held
                    reused = True
                else:
                    view, proj = shadowmath.directional_cascade(
                        direction, shadowmath.padded_corners(corners, 1.0 + 0.05 * interval),
                        texel_snap=self.shadow_resolution, caster_bounds=caster_bounds)
            else:
                view, proj = shadowmath.directional_cascade(
                    direction, corners, texel_snap=self.shadow_resolution,
                    caster_bounds=caster_bounds)
            cascades.append((view, proj, far_d, reused))
            all_corners.append(corners)
            prev = far_d
        # R3: cull the caster pool ONCE per light instead of once per cascade. An
        # ortho fitted to the union of every cascade's receiver corners bounds all
        # of them (each cascade's volume is a subset), so any caster that shadows
        # any cascade survives this single cull; the survivors are then drawn into
        # each cascade layer (a caster outside a given cascade is clipped by that
        # cascade's own projection, exactly as before -- just without re-scanning
        # all N casters per cascade).
        cull_view, cull_proj = shadowmath.directional_cascade(
            direction, np.concatenate(all_corners, axis=0),
            texel_snap=0, caster_bounds=caster_bounds)
        occluders = self._cullOccluders(self._toRender_cache, cull_view, cull_proj)
        # R4: partition the shared occluder set into instanced groups + singles
        # once, and reuse it for every cascade (each cascade still packs its own
        # light-space modelviews, but the group membership is identical). It is
        # made when a cascade draws it.
        grouping = None
        # R6: then each cascade is drawn with the casters that reach its own volume: the near cascade of a streamed world is a few
        # tiles, and drawing the whole union into it leaves the GPU to clip what the frame already paid to submit
        reach_iter = iter(self._cascadeCasters(occluders, [(view, proj) for view, proj, _far, reused in cascades if not reused]))
        # A layer holds what it was drawn from while its own volume and the casters reaching it are as they were, so a
        # caster moving in one cascade's volume leaves the others as they are.
        extra = self._reachExtra()
        plan: list[Optional[tuple[list, Any, _ReachState, tuple[Any, int], bool]]] = []
        for c, (view, proj, _far, reused) in enumerate(cascades):
            if reused:
                plan.append(None)
                continue
            reaching = next(reach_iter)
            key = (smap.texture, base_layer + c)
            drawn_from = (view.tobytes(), proj.tobytes(), self.shadow_resolution)
            state = _ReachState(reaching, extra)
            plan.append((reaching, drawn_from, state, key, self._depthMapFresh(light_node, drawn_from, key, state)))
        lights = []
        cascade_splits = []
        biases = []
        texel_bias = light_depth_bias(light_node)
        try:
            whole = all(entry is not None and not entry[4] for entry in plan) and self._clearsWholeArray(smap)
            for c, (view, proj, far_d, _reused) in enumerate(cascades):
                entry = plan[c]
                if entry is not None and not entry[4]:
                    reaching, drawn_from, state, key, _fresh = entry
                    bind = smap.keep_layer if whole else smap.bind_layer
                    if not bind(base_layer + c, self.shadow_resolution, self._array_layers()):
                        return None
                    if len(reaching) == len(occluders):
                        if grouping is None:
                            grouping = self._depthGrouping(occluders)
                        cascade_occluders, cascade_grouping = occluders, grouping
                    else:
                        cascade_occluders, cascade_grouping = reaching, self._depthGrouping(reaching)
                    self._renderDepth(cascade_occluders, view, proj, grouping=cascade_grouping)
                    self._markDepthRendered(light_node, drawn_from, key, state)
                lights.append((view, proj))
                cascade_splits.append(far_d)
                # Each cascade fits its own box, so a world bias is a different share
                # of each one's depth range.
                biases.append(shadowmath.depth_bias_terms(
                    proj, texel_bias, self.shadow_resolution))
        finally:
            smap.unbind()
        if interval > 1:
            self._keepCascades(slot, direction, smap, cascades)
        binding = {'kind': 'directional', 'slot': slot, 'light_index': light_index,
                   'lights': lights, 'splits': cascade_splits, 'biases': biases, 'fade': fade}
        if memo_key is not None:
            self._directional_memo[(smap.texture, base_layer)] = (memo_key, binding)
        return binding

    def _clearsWholeArray(self, smap: Any) -> bool:
        """Whether the light about to draw owns the whole depth array and has cleared it in one call

        The only light drawing into the array has every layer it holds to draw, so the layers clear together.
        What other lights or earlier frames left in the array is gone, and the caches that say otherwise are
        dropped. False where another light shares the array or the driver clears one layer at a time; the
        caller then clears each layer as it draws it.
        """
        caps = self._shadow_caps
        if self._array_lights != 1 or caps is None or not caps.has_layered_clear:
            return False
        if not smap.clear_all(self.shadow_resolution, self._array_layers()):
            return False
        for cache in (self._depth_map_cache, self._directional_held):
            if cache:
                for key in [key for key in cache if key[0] == smap.texture]:
                    del cache[key]
        return True

    def _cascadeDue(self, cascade: int, interval: int) -> bool:
        """Whether ``cascade``, beyond the nearest, is drawn in this frame's turn.

        Each is drawn once in ``interval`` frames, in turn, so the frames cost about the same.
        Outside a frame every cascade is due.
        """
        state = self.frameState
        return state is None or (state.number + cascade) % interval == 0

    def _cascadesKept(self, slot: int, direction: np.ndarray, count: int,
                      smap: Any) -> dict[int, tuple[np.ndarray, np.ndarray]]:
        """The cascades of a directional light's last draw that may be used again.

        None of them where the light turned, the cascades are of another number or size, or the
        shadow map was made again, since what they drew is then not what a map holds.
        """
        memo = self.__dict__.get('_cascadeMemo', {}).get(slot)
        if memo is None:
            return {}
        held_direction, held_count, held_resolution, held_texture, cascades = memo
        if (held_count != count or held_resolution != self.shadow_resolution
                or held_texture != smap.texture
                or not np.allclose(held_direction, direction, atol=1e-6)):
            return {}
        kept: dict[int, tuple[np.ndarray, np.ndarray]] = cascades
        return kept

    def _keepCascades(self, slot: int, direction: np.ndarray, smap: Any,
                      cascades: Sequence[tuple[Any, Any, Any, bool]]) -> None:
        """Keep a directional light's cascades, for :meth:`_cascadesKept`."""
        self.__dict__.setdefault('_cascadeMemo', {})[slot] = (np.array(direction, 'd'), len(cascades),
                                   self.shadow_resolution, smap.texture,
                                   {c: (view, proj) for c, (view, proj, _far, _reused)
                                    in enumerate(cascades)})

    def _renderPoint(self, path: Any, light_node: Any, slot: int, light_index: int,
                     caps: ShadowCapabilities) -> Optional[dict]:
        if not (caps and caps.has_cube_shadow):
            return None
        tmatrix = np.asarray(path.transformMatrix(), dtype='d')
        pos = self._world_point(light_node.location, tmatrix)
        if not self._lightInView(pos, light_node):
            return None
        # Distances to the caster pool, not the camera-visible
        # occluders: a caster off-camera still casts into view, and fitting near/far
        # to only the visible subset made its shadow pop as the camera moved.
        reach = self._lightReach(light_node, pos, tmatrix)
        within = self._castersInReach(reach) if reach is not None else None
        pos = self._shadowOrigin(light_node, pos, tmatrix)
        points = self._caster_points if within is None else within[0]
        if points is None or not len(points):
            if within is None or reach is None:
                return None
            near, far = 0.05, max(0.15, float(reach[1]) * 1.1)
        else:
            d = np.linalg.norm(points - pos, axis=1)
            near = min(max(0.05, float(d.min()) * 0.5), self._cubeNear(pos, self._toRender_cache if within is None else within[1].records))
            far = max(near + 0.1, float(d.max()) * 1.1)
        cube_array = bool(self.shader_program.shadow_cube_array)
        smap = self._cube_array_map() if cube_array else self._map_cube(slot)
        proj = shadowmath.cube_projection(near, far)
        # R2: the whole cube is camera-independent -- reuse every face when the
        # light + casters are unchanged. A cache hit means no caster left any
        # face's frustum, so the "clear every face" invariant still holds from the
        # frame that rendered it. A light with a radius follows only the casters
        # inside it: a figure walking at the far end of the street leaves the
        # cube as it is.
        drawn_from = (pos.tobytes(), near, far, self.shadow_cube_resolution)
        state = None if within is None else within[1]
        if not self._depthMapFresh(light_node, drawn_from, (smap.texture, slot), state):
            if self._renderCubeFaces(smap, pos, proj, slot, cube_array, reach, None if state is None else state.records,
                                     ignores=getattr(light_node, '_shadow_ignores', frozenset()),
                                     through_glass=bool(getattr(light_node, '_shadow_through_glass', False))) is None:
                return None
            self._markDepthRendered(light_node, drawn_from, (smap.texture, slot), state)
        # Cube-array slots share one texture (bound once in bindShadowUniforms);
        # the fallback binds this slot's own cube map.
        return {'kind': 'point', 'slot': slot, 'light_index': light_index,
                'texture': None if cube_array else smap.texture,
                'light_pos': tuple(float(x) for x in pos),
                'near': near, 'far': far,
                'source': float(getattr(light_node, '_source_radius', 0.0)),
                'bias': shadowmath.depth_bias_terms(
                    proj, light_depth_bias(light_node), self.shadow_cube_resolution)}

    def _shadowOrigin(self, light_node: Any, pos: np.ndarray, tmatrix: np.ndarray) -> np.ndarray:
        """Where the cube of the point-kind light at ``pos`` is drawn from: ``pos``, or for a light with a ``_shadow_standoff`` that far
        along the way it faces (:func:`~OpenGLContext.passes.glowlights.nodes_of`)."""
        standoff = float(getattr(light_node, '_shadow_standoff', 0.0))
        direction = self._world_dir(light_node.direction, tmatrix) if standoff > 0.0 else None
        if direction is None:
            return pos
        return np.asarray(pos + standoff * direction)

    def _cubeNear(self, pos: np.ndarray, casters: Optional[list]) -> float:
        """The near plane of a cube at ``pos`` over the boxed ``casters`` (:func:`~OpenGLContext.passes.shadowmath.cube_near`); 1 where none is boxed"""
        boxes = self._casterBoxes(casters) if casters else None
        if boxes is None or not boxes.boxed:
            return 1.0
        centres, axes = boxes.placed
        half = np.abs(axes).sum(axis=1)
        return shadowmath.cube_near(pos, centres - half, centres + half)

    @staticmethod
    def _lightReach(light_node: Any, pos: np.ndarray, tmatrix: np.ndarray) -> Optional[tuple[np.ndarray, float]]:
        """The light's position and how far it lights in the world, None where it lights without limit.

        The radius is in the light's own coordinates, so a scaled transform scales it.
        """
        radius = float(getattr(light_node, 'radius', 0.0) or 0.0)
        if not 0.0 < radius < float('inf'):
            return None
        scale = float(np.linalg.norm(np.asarray(tmatrix, dtype='d')[:3, :3], axis=1).max())
        return pos, radius * scale

    def _castersInReach(self, reach: tuple[np.ndarray, float]) -> Optional[tuple[Optional[np.ndarray], _ReachState]]:
        """The world points and the state of the casters not wholly past a light's radius; None where there is no pool.

        A caster with no box is inside: nothing says where it is.
        """
        pool = getattr(self, '_toRender_cache', None)
        if pool is None:
            return None
        answers = self._heldReaches(pool)
        key = (np.asarray(reach[0], dtype='d').tobytes(), float(reach[1]))
        found: Optional[tuple[Optional[np.ndarray], _ReachState]] = answers.get(key)
        if found is not None:
            return found
        boxes = self._casterBoxes(pool)
        inside = np.ones(len(pool), dtype=bool)
        if boxes.boxed:
            inside[np.asarray(boxes.boxed)[self._beyondReach(boxes, reach)]] = False
        chosen = np.flatnonzero(inside)
        records = [pool[index] for index in chosen.tolist()]
        self._keepBoxes(records, boxes.subset(chosen, len(pool)))
        found = self._casterWorldGeometry(records)[0], _ReachState(records, self._reachExtra())
        if len(answers) >= _MOST_REACHES:
            answers.clear()
        answers[key] = found
        return found

    def _heldReaches(self, pool: list) -> dict[tuple[Any, ...], Any]:
        """The answers kept for the caster list ``pool``, by light; dropped when the casters or their poses are not the ones they were made for.

        What a light's volume holds is the casters', the poses' and the light's alone, so an answer stands for as long as they are the same.
        """
        held = self._reach_held
        if held is None or held[0] is not pool or held[1] != self._caster_version or held[2] != self._caster_poses:
            held = self._reach_held = (pool, self._caster_version, self._caster_poses, {}, [0])
        held[4][0] = self._shadow_frames
        return held[3]

    def _castersInCone(self, pos: np.ndarray, direction: np.ndarray, cutoff: float, reach: Optional[tuple[np.ndarray, float]],
                       pool: list, caster_points: np.ndarray) -> tuple[np.ndarray, np.ndarray, list, _ReachState]:
        """A spot light's view and projection, the casters inside its cone and radius, and the state a map drawn from them is held against.

        The cone is found with the view fitted to every caster, whose side planes are the same whatever near and far are fitted; the
        view is then fitted again to the casters inside. The answer depends on the light and the casters alone, so it is kept
        for as long as both are as they were, and the state it holds is the same object in each frame that finds it again.
        """
        answers = self._heldReaches(pool)
        key = ('spot', pos.tobytes(), np.asarray(direction, dtype='d').tobytes(), cutoff,
               None if reach is None else (np.asarray(reach[0], dtype='d').tobytes(), float(reach[1])))
        held: Optional[tuple[np.ndarray, np.ndarray, list, _ReachState]] = answers.get(key)
        if held is not None:
            return held
        view, proj = self._spotViewProjection(pos, direction, cutoff, caster_points)
        inside = self._castersWithin(pool, view, proj, reach)
        if inside is not pool and inside:
            points = self._casterWorldGeometry(inside)[0]
            if points is not None:
                view, proj = self._spotViewProjection(pos, direction, cutoff, points)
        found = (view, proj, inside, _ReachState(inside, self._reachExtra()))
        if len(answers) >= _MOST_REACHES:
            answers.clear()
        answers[key] = found
        return found

    def _reachExtra(self) -> Any:
        """What besides the casters a depth map drawn from the casters inside a volume shows: the ClipPlanes and where they are"""
        planes = getattr(self, 'clipPlanes', None)
        return (planes, planes.world.tobytes()) if planes else None

    def _renderCubeFaces(self, smap: Any, pos: np.ndarray, proj: np.ndarray,
                         slot: int, cube_array: bool,
                         reach: Optional[tuple[np.ndarray, float]] = None,
                         pool: Optional[list] = None,
                         ignores: frozenset[Any] = frozenset(),
                         through_glass: bool = False) -> Optional[bool]:
        """Render (and clear) all six faces of a point light's cube depth map.

        ``reach`` is the light's position and radius where it has one: a caster wholly past the
        radius shadows nothing the light reaches and is left out of every face. ``pool`` is the
        casters inside it where they have been taken already, which each face is cut from; the frame's
        casters otherwise. ``ignores`` are shapes left out of every face: the glowing shape a light of
        ``emissiveLights`` sits inside (:mod:`~OpenGLContext.passes.glowlights`). With ``through_glass``
        a shape that lets light through (:func:`~OpenGLContext.passes.shadowmath.lets_light_through`) is
        left out too: a window's glass between a glowing panel and the room.

        Where the driver writes a layer from the vertex stage, the instanced casters of ``pool`` are drawn
        into all six faces at once (:meth:`_renderLayeredCube`); every other caster, and every caster where
        it does not, is drawn into each face that sees it.

        Returns True on success, None if a face bind failed (the caller then skips
        the light this frame).
        """
        if pool is not None and (ignores or through_glass):
            pool = self._castingOnly(pool, ignores, through_glass)
        if pool is not None and self._layeredCubes():
            done = self._renderLayeredCube(smap, pos, proj, slot, cube_array, pool)
            if done is not False:
                return done
            self._layered_cubes = False   # the driver would not attach every face to one pass
        return self._renderEachFace(smap, pos, proj, slot, cube_array, reach, pool, ignores, through_glass)

    def _renderEachFace(self, smap: Any, pos: np.ndarray, proj: np.ndarray, slot: int, cube_array: bool,
                        reach: Optional[tuple[np.ndarray, float]], pool: Optional[list],
                        ignores: frozenset[Any] = frozenset(), through_glass: bool = False) -> Optional[bool]:
        """Clear each face of a cube map and draw into it the casters whose bounds meet its frustum; None where a face would not bind"""
        try:
            for face in range(6):
                view = shadowmath.cube_face_view(pos, face)
                if not self._clearFace(smap, slot, face, cube_array):
                    return None
                if pool is not None:
                    occluders = self._castersWithin(pool, view, proj)
                else:
                    occluders = self._castersWithin(self._toRender_cache, view, proj, reach)
                    if ignores or through_glass:
                        occluders = [record for record in occluders if self._casts(record, ignores, through_glass)]
                if not occluders:
                    continue   # face cleared above; nothing to render into it
                self._renderDepth(occluders, view, proj)
        finally:
            smap.unbind()
        return True

    @staticmethod
    def _casts(record: Any, ignores: frozenset[Any], through_glass: bool) -> bool:
        """Whether the caster ``record`` is drawn into a cube that leaves out ``ignores``, and with ``through_glass`` the shapes light passes through"""
        return record[5] not in ignores and not (through_glass and shadowmath.lets_light_through(record[5]))

    def _castingOnly(self, pool: list, ignores: frozenset[Any], through_glass: bool) -> list:
        """``pool`` without the casters :meth:`_casts` leaves out; ``pool`` itself where none is, so its boxes stay held"""
        chosen = [index for index, record in enumerate(pool) if self._casts(record, ignores, through_glass)]
        if len(chosen) == len(pool):
            return pool
        kept = [pool[index] for index in chosen]
        self._keepBoxes(kept, self._casterBoxes(pool).subset(np.asarray(chosen, dtype=np.intp), len(pool)))
        return kept

    def _clearFace(self, smap: Any, slot: int, face: int, cube_array: bool) -> bool:
        """Begin the pass on one face of a cube map, which clears it; False where it will not bind.

        Every face is cleared to depth 1.0 each time the cube is drawn, even when no caster lies in its
        90-degree frustum. A receiver samples the cube by the light-to-fragment direction, which can land
        on any face, so a face left holding undefined depth (first frame, from glTexStorage with no write)
        or last frame's depth (a caster that has since left its frustum) gives phantom shadows that never clear.
        """
        if cube_array:
            return bool(smap.bind_face(slot, face, self.shadow_cube_resolution))
        return bool(smap.bind_face(face, self.shadow_cube_resolution))

    def _layeredCubes(self) -> bool:
        """Whether a point light's instanced casters are drawn into all six faces of its cube at once.

        Needs a vertex stage that writes the layer, and a depth program built for it. The ``layeredCubeShadows``
        option, or ``OPENGLCONTEXT_LAYERED_CUBE_SHADOWS``, turns it off.
        """
        if not renderoptions.flag(self, 'layeredCubeShadows', renderoptions.env_flag_once('OPENGLCONTEXT_LAYERED_CUBE_SHADOWS', True)):
            return False
        caps = self._shadow_caps
        if self._layered_cubes is None:
            make = getattr(self.shader_program, 'use_layered_depth', None)
            self._layered_cubes = bool(caps is not None and caps.has_vertex_layer and make is not None and make() is not None)
        return self._layered_cubes

    def _renderLayeredCube(self, smap: Any, pos: np.ndarray, proj: np.ndarray, slot: int, cube_array: bool,
                           pool: list) -> Optional[bool]:
        """Draw ``pool`` into a cube map: the casters that cannot be instanced into each face that sees them, then every group once for all six.

        False where the driver would not attach all six faces to one pass (the cube is cleared again by the
        caller's per-face render), None where a face would not bind.
        """
        groups, singles = self._depthGrouping(pool)
        if singles:
            # The singles' boxes are the pool's, cut to them.
            held = set(map(id, singles))
            chosen = np.flatnonzero(np.fromiter((id(record) in held for record in pool), dtype=bool, count=len(pool)))  # noqa: OGC131 pool holds the records while their ids are compared
            self._keepBoxes(singles, self._casterBoxes(pool).subset(chosen, len(pool)))
        views = np.stack([shadowmath.cube_face_view(pos, face) for face in range(6)])
        try:
            for face in range(6):
                if not self._clearFace(smap, slot, face, cube_array):
                    return None
                if singles:
                    occluders = self._castersWithin(singles, views[face], proj)
                    if occluders:
                        self._renderDepth(occluders, views[face], proj, grouping=([], occluders))
            if not groups:
                return True
            if not smap.keep_layers(self.shadow_cube_resolution):
                return False
            self._renderDepth([], np.eye(4, dtype='f'), proj, grouping=(groups, []), layers=(views, slot * 6 if cube_array else 0))
        finally:
            smap.unbind()
        return True

    # -- teardown ----------------------------------------------------------
    # -- internals ---------------------------------------------------------

    def _lightInView(self, world_pos: np.ndarray, light_node: Any) -> bool:
        """Is the light's sphere of influence inside any view's frustum?

        Directional lights (unbounded range) and lights whose range can't be
        computed are always considered relevant. A light whose influence sphere
        is entirely outside every view's frustum contributes nothing visible and
        is skipped, freeing a shadow slot for a light that matters. Where the
        frame may draw reflections (``reflectsScene``) every light is kept: the
        mirror views are planned after the shadow maps are drawn, and a light
        behind the camera may be seen in one.
        """
        rng = None
        if hasattr(light_node, 'effectiveRange'):
            try:
                rng = light_node.effectiveRange()
            except Exception:
                rng = None
        if rng is None:
            return True
        frusta = self._shadowFrusta()
        if frusta is None:
            return True
        for frust in frusta:
            planes = getattr(frust, 'planes', None)
            if planes is None:
                return True
            if shadowmath.sphere_reaches_frustum(world_pos, rng, planes):
                return True   # the sphere reaches into this view
        return False

    def _shadowFrusta(self) -> Optional[list[Any]]:
        """Every view's frustum this frame, or None where every light is to be kept.

        None where the frame may draw reflections (``reflectsScene``): the
        mirror views are planned after the shadow maps are drawn, and a light
        out of every view may be seen in one.
        """
        reflects = getattr(self, 'reflectsScene', None)
        if reflects is not None and reflects():
            return None
        frames = getattr(self, 'viewFrames', None) or ()
        return [frame.frustum for frame in frames] or [getattr(self, 'frustum', None)]

    def _cullOccluders(self, toRender: list, light_view: np.ndarray,
                       light_proj: np.ndarray,
                       reach: Optional[tuple[np.ndarray, float]] = None) -> list:
        """Keep only occluders whose bounds intersect the light's frustum.

        Shrinks the depth pass: an occluder outside the light frustum cannot cast
        into this shadow map. Falls back to the full list if anything is unsure,
        or if no occluder is inside.

        ``reach`` is a light's position and radius, as for :meth:`_castersWithin`.
        """
        kept = self._castersWithin(toRender, light_view, light_proj, reach)
        return toRender if not kept else kept

    def _castersWithin(self, toRender: list, light_view: np.ndarray, light_proj: np.ndarray,
                       reach: Optional[tuple[np.ndarray, float]] = None) -> list:
        """The occluders whose bounds intersect the light's frustum, none of them where none does; all of them where it cannot tell.

        A box's decision is its own ``visible`` answer, made for every box at
        once by :func:`OpenGLContext.frustum.boxes_outside`; any other kind of
        volume is asked itself. A record with no volume is kept.

        ``reach`` is a light's position and radius. Nothing past the radius is lit, and a
        caster has to lie between the light and a lit surface to shadow it, so a box wholly past
        the radius is dropped.
        """
        try:
            mp = dot(np.asarray(light_view, dtype='d'), np.asarray(light_proj, dtype='d'))
            frust = frustum_module.Frustum.fromViewingMatrix(mp.astype('f'), normalize=1)
        except Exception:
            return toRender
        boxes = self._casterBoxes(toRender)
        keep = np.ones(len(toRender), dtype=bool)
        for index in boxes.others:
            record = toRender[index]
            try:
                keep[index] = bool(record[3].visible(frust, record[2].astype('f')))
            except Exception:
                keep[index] = True
        if boxes.boxed:
            gone = np.asarray(frustum_module.placed_boxes_outside(boxes.placed, np.asarray(frust.planes, dtype='d')), dtype=bool)
            if reach is not None:
                gone = gone | self._beyondReach(boxes, reach)
            keep[boxes.boxed_at] = ~gone
        if keep.all():
            return toRender
        return [toRender[index] for index in np.flatnonzero(keep).tolist()]

    @staticmethod
    def _beyondReach(boxes: '_CasterBoxes', reach: tuple[np.ndarray, float]) -> np.ndarray:
        """Which of the boxes lie wholly farther from the light than its radius"""
        return boxes.beyond(reach)

    def _keepBoxes(self, records: list, boxes: '_CasterBoxes') -> None:
        """Hold ``boxes`` as the boxes of the list ``records``, for :meth:`_casterBoxes` to find"""
        self._caster_boxes = [*self._caster_boxes[-(_MOST_BOX_LISTS - 1):], (records, boxes, [self._shadow_frames])]

    def _casterBoxes(self, toRender: list) -> '_CasterBoxes':
        """The boxes of ``toRender``'s volumes as the arrays a frustum test takes, kept for a list that is held

        A list of casters is the same object while the casters are
        (:meth:`_shadowCasterRecords`), so every cull of it in a frame, and in the frames after,
        reads the arrays made once. A record with no volume is in neither group and is always kept.
        """
        for held in self._caster_boxes:
            if held[0] is toRender:
                held[2][0] = self._shadow_frames
                return held[1]
        from OpenGLContext.scenegraph.boundingvolume import BoundingBox  # noqa: PLC0415 beside its use
        box_visible = BoundingBox.visible
        known = self._local_boxes
        if known is None or len(known) > 4 * len(toRender) + 64:
            known = self._local_boxes = {}
        boxed: list[int] = []
        others: list[int] = []
        centres: list[Any] = []
        halves: list[Any] = []
        matrices: list[Any] = []
        for index, record in enumerate(toRender):
            bvolume = record[3]
            if bvolume is None:
                continue
            try:
                entry = known.get(id(bvolume))
                if entry is None or entry[0] is not bvolume:
                    entry = known[id(bvolume)] = (bvolume, _local_box(bvolume, box_visible))
                box = entry[1]
                if box is None:
                    others.append(index)
                    continue
                boxed.append(index)
                centres.append(box[0])
                halves.append(box[1])
                matrices.append(record[2])
            except Exception:
                continue
        made = _CasterBoxes(boxed, others, np.asarray(centres), np.asarray(halves),
                            np.asarray(matrices, dtype='d'))
        self._caster_boxes = [*self._caster_boxes[-(_MOST_BOX_LISTS - 1):], (toRender, made, [self._shadow_frames])]
        return made

    def _castsShadow(self, light_node: Any, caps: ShadowCapabilities) -> bool:
        if not getattr(light_node, 'shadows', True):
            return False
        if isinstance(light_node, light_module.SpotLight):
            return True
        if isinstance(light_node, light_module.DirectionalLight):
            return True
        if isinstance(light_node, light_module.PointLight):
            return bool(caps.has_cube_shadow)
        return False

    def _applyPerLightShadowSettings(self, caps: ShadowCapabilities) -> None:
        """Read the shadow-map resolution the casting lights ask for.

        Applied only before the maps are first allocated, so honouring the field
        never triggers a mid-frame texture realloc; a later resolution change is
        ignored until the pools are disposed. Each light's ``shadowBias`` is read
        where its own map is built instead, since it converts against that map's
        projection.
        """
        casters = self.lightSet().derived(('casting lights', caps.has_cube_shadow), lambda: [
            p[-1] for p in self.layerPaths(nodetypes.Light)
            if getattr(p[-1], 'on', True) and self._castsShadow(p[-1], caps)])
        resolution = per_light_shadow_resolution(casters, self.shadow_resolution)
        maps_unallocated = (self._shared_array is None and self._capture_array is None and self._frame_array is None
                            and self._shared_cube_array is None
                            and not self._maps_cube)
        if casters and maps_unallocated:
            self.shadow_resolution = resolution
            self.shadow_cube_resolution = max(SHADOW_MIN_RESOLUTION, resolution // 2)

    def _normalOffset(self) -> float:
        # A few shadow-map texels in world units; scales with scene size loosely.
        return SHADOW_NORMAL_OFFSET

    def _lightSize(self) -> float:
        # PCSS penumbra scale (relative light size); larger -> softer shadows.
        return 0.02

    _world_point = staticmethod(shadowmath.world_point)
    _world_dir = staticmethod(shadowmath.world_dir)
    _depth01 = staticmethod(shadowmath.depth01)
    _spotViewProjection = staticmethod(shadowmath.fitted_spot_view_projection)
    _casterLocalPoints = staticmethod(shadowmath.caster_local_points)
    _casterGeometryBatch = classmethod(lambda cls, records: shadowmath.caster_geometry_batch(records))

    def _scene_depth_range(self, camera_view: np.ndarray,
                           occluder_points: np.ndarray) -> tuple[float, float]:
        """Eye-space near/far distances spanning the occluders (for CSM)."""
        return shadowmath.scene_depth_range(camera_view, occluder_points)

    def _shadowCasterRecords(self) -> list:
        """Renderable shadow-caster nodes, WITHOUT camera-frustum culling.

        A shadow caster behind the camera still casts into the visible scene, so
        the caster pool must be the whole scene, not the camera-visible render set.
        Geometry that opts out with ``node.castShadow = False`` (e.g. dense alpha
        foliage), and an impostor (:func:`casts_shadow`), is excluded here, so it
        is drawn into no depth map -- this is the pool the per-light depth pass
        actually culls from. Each record mirrors the
        render-set tuple shape ``(sortKey, mvmatrix, tmatrix, bvolume, path, node)``; the
        depth pass and :meth:`_cullOccluders` use only ``tmatrix`` (world transform),
        ``bvolume``, ``path`` and ``node``, so the first two slots are unused
        placeholders.

        Every question here -- the node at the end of a path, where it is, what
        bounds it -- the frame's gather has already asked and answered, so the
        pool reads that table
        (:meth:`~OpenGLContext.passes._flat.FlatPass.frameGather`) rather than
        walking the scene a second time. A depth pass driven outside a frame
        walks the scene itself.
        """
        gathered = self.frameGather()
        # A layered scene's casters are those of the layer the maps are made for
        among = self.layerMask(gathered)
        # A node a zone hides from the camera casts no shadow, as it is not drawn
        hidden = getattr(self, '_zoneHidden', None) or frozenset()
        inputs = (None if among is None else np.asarray(among).tobytes(), hidden)
        held = self._caster_pool
        if held is not None and held[0] is gathered and held[1] == inputs:
            return held[2]
        shown = self.zoneShown(gathered) if hidden else None
        derive = getattr(gathered, 'derive', None)
        if derive is not None and derive('columnar', lambda: all(shapestate.has_state(node) or shapestate.neutral(node)
                                                                 for node in gathered.nodes)):
            # The walk holds what each node answers, so a frame whose casters are the same asks no node.
            wanted = _casting_column(gathered)
            for narrowing in (among, shown):
                if narrowing is not None:
                    wanted = wanted & np.asarray(narrowing, dtype=bool)
            paths, nodes, own, volumes = gathered.paths, gathered.nodes, gathered.own, gathered.volumes
            records = [(None, None, own[at], volumes[at], paths[at], nodes[at]) for at in np.flatnonzero(wanted).tolist()]
        else:
            records = []
            for index, (path, node, tmatrix, bvolume) in enumerate(zip(
                    gathered.paths, gathered.nodes, gathered.own, gathered.volumes)):
                if casts_shadow(node) and (among is None or among[index]) and (shown is None or shown[index]):
                    records.append((None, None, tmatrix, bvolume, path, node))
        self._caster_pool = (gathered, inputs, records)
        return records

    @staticmethod
    def _casterSignature(records: list) -> tuple:
        """A cheap change-detector for the caster set.

        ``transformMatrix()`` and ``boundingVolume()`` are dependency-cached, so
        an unmoved caster hands back the *same* matrix and volume objects frame
        after frame. Keying on their identities (plus the caster count) detects a
        moved / added / removed caster without touching the point data, so a
        static scene under a moving camera reuses last frame's world geometry.

        Load-bearing contract: this ``id()`` keying is correct ONLY because
        ``path.transformMatrix()`` and ``node.boundingVolume(mode)`` return the
        SAME object while a node is unmoved and a FRESH object once its transform
        or bound changes (the dependency cache in ``vrml/vrml97/nodepath.py``).
        Two silent failure modes if those methods are ever optimized to break
        it: reuse a matrix/volume buffer IN PLACE on change and the signature
        never moves, so the shadow maps freeze on stale geometry; hand back a
        fresh wrapper on EVERY call and the signature never repeats, so the
        caches never hit and the depth pass re-runs each frame. Neither surfaces
        as an error, only as a wrong or slow shadow.

        A signature is compared only with the one before it, whose objects the
        pass holds (``_caster_held``), so an equal ``id()`` is the same object.
        Every cache that outlives a frame compares ``_caster_version``, which
        counts the signatures the pass has taken, because an entry can be older
        than the signature before it and a freed address is reused.
        """
        return tuple((id(r[2]), id(r[3])) for r in records)

    def _casterPoses(self, records: list) -> tuple:
        """The ``skin_version`` of the pose each caster's mesh holds, for the casters a joint palette poses.

        A pose changes what a depth map shows with no transform or bounding volume moving, so the maps follow it. The
        casters with a pose are found once for each pool of records.
        """
        held = self._caster_posed
        if held is None or held[0] is not records:
            posed = [geometry for geometry in (getattr(record[5], 'geometry', None) for record in records)
                     if getattr(geometry, 'skin_joints', None) is not None]
            held = self._caster_posed = (records, posed)
        return tuple([geometry.skin_version for geometry in held[1]])

    def _refreshCasterData(self) -> list:
        """Rebuild the caster records and (re)derive their camera-independent
        world geometry, reusing the previous frame's world points / AABB corners
        when no caster has moved.

        Sets ``_toRender_cache`` (the caster pool for per-light culling),
        ``_caster_points_raw`` (world points, or None) and ``_caster_aabb``
        (per-caster world AABB corners) for the rest of the shadow pass.
        """
        records = self._shadowCasterRecords()
        # Reuse hinges on _casterSignature's identity contract: an unmoved caster
        # yields the same signature (skip the rebuild), a moved one a fresh
        # signature (rebuild). See _casterSignature for what breaks it. The
        # signature still gates the *depth maps*, which are per caster set; the
        # world geometry is kept per caster, so one thing moving costs one
        # thing's work rather than the scene's.
        # The ClipPlanes are part of what a depth map shows: one that moves
        # or turns makes the maps again.
        planes = getattr(self, 'clipPlanes', None)
        self._caster_poses = self._casterPoses(records)
        sig = self._casterSignature(records) + (
            (planes, planes.world.tobytes()) if planes else ())
        if sig != self._caster_sig:
            self._turnOverCasterGeometry()
            self._caster_held = tuple((record[2], record[3]) for record in records)
            self._caster_sig = sig
            self._caster_points_raw, self._caster_aabb = \
                self._casterWorldGeometry(records)
        self._toRender_cache = records
        # Spot/point near-far fitting reads _caster_points; expose the cached
        # value each frame (renderShadowMaps applies the camera-visible fallback
        # if the scene has no bounding volumes at all).
        self._caster_points = self._caster_points_raw
        return records

    def _depthMapFresh(self, light_node: Any, drawn_from: Any,
                       array_key: Any, state: Optional[_ReachState] = None) -> bool:
        """Whether the depth map already stored at ``array_key`` is this light's, drawn from ``drawn_from``.

        A spot / point shadow map depends only on the view and projection it is drawn
        with (``drawn_from``: the light's world placement, direction and cone, taken
        from the values it was fitted with) and the caster set, none of which is the
        camera's, so an unchanged light over an unchanged caster set can reuse the map
        it last rendered. The cache is keyed
        by the PHYSICAL depth slot (``array_key`` = its texture + layer/slot), not by
        the light: slots are handed out positionally each frame, so a light that
        leaves and re-enters the view can reclaim a layer another light rendered into
        meanwhile. The slot's record names its owner (the light, by identity), what
        it was drawn from and the caster set (:attr:`_caster_version`), so such a
        reclaim misses and re-renders instead of sampling the other light's depth.

        Query only -- it never mutates. The owner is recorded by
        :meth:`_markDepthRendered` *after* a successful render, so a bind/render
        failure leaves the slot unmarked and the next frame re-renders it rather than
        trusting a map that was never drawn.

        ``state`` is what a light with a radius was drawn from in place of the whole caster set: the
        casters inside the radius (:class:`_ReachState`).
        """
        if self._depth_map_cache is None:
            self._depth_map_cache = {}
        owner = self._depth_map_cache.get(array_key)
        if owner is None or owner[0]() is not light_node or owner[1] != drawn_from:
            return False
        if state is not None:
            return bool(owner[2] == state)
        return bool(owner[2] == self._caster_version and owner[3] == self._caster_poses)

    def _markDepthRendered(self, light_node: Any, drawn_from: Any,
                           array_key: Any, state: Optional[_ReachState] = None) -> None:
        """Record that ``array_key``'s depth slot now holds ``light_node``'s map, drawn from ``drawn_from``.

        Call only after the depth pass for the slot completed, so a failed render is
        never mistaken for a fresh map (see :meth:`_depthMapFresh`). The light is held
        weakly: a light that leaves the scene is not kept by the slot it drew in."""
        if self._depth_map_cache is None:
            self._depth_map_cache = {}
        if state is not None:
            self._depth_map_cache[array_key] = (weakref.ref(light_node), drawn_from, state, None)
            return
        self._depth_map_cache[array_key] = (weakref.ref(light_node), drawn_from,
                                            self._caster_version, self._caster_poses)

    def _occluderPoints(self, toRender: list) -> Optional[np.ndarray]:
        """World points of the camera-visible set, for fitting the cascades.

        Shares the frame's per-caster memo with :meth:`_casterWorldGeometry`:
        this set is a subset of the caster pool, so deriving it separately would
        derive most of the scene twice a frame.
        """
        self._toRender_cache = toRender
        return self._casterWorldGeometry(toRender)[0]

    @classmethod
    def _casterGeometry(cls, tmatrix: Any, bvolume: Any
                        ) -> Optional[tuple[np.ndarray, np.ndarray]]:
        """One caster's world points and the eight corners of their AABB.

        Returns ``None`` for a caster that has no bounding volume, or whose
        volume yields no points -- it contributes nothing to a shadow fit. The
        answer is :meth:`_casterGeometryBatch`'s, so the one-caster form and the
        scene-at-once form can never drift apart.
        """
        return cls._casterGeometryBatch(
            [(None, None, tmatrix, bvolume, None, None)])[0]

    @classmethod
    def _worldPointsFromRecords(cls, records: list) -> Optional[np.ndarray]:
        """World-space bounding points of a set of render/caster records.

        Each record is a ``(sortKey, mvmatrix, tmatrix, bvolume, path, node)`` tuple;
        only ``tmatrix`` and ``bvolume`` are read here.
        """
        chunks = [found[0] for found in cls._casterGeometryBatch(records)
                  if found is not None]
        if not chunks:
            return None
        return np.concatenate(chunks, axis=0)

    @classmethod
    def _casterWorldAABBCorners(cls, records: list) -> Optional[np.ndarray]:
        """Per-caster world-space AABB corners as a (K,8,3) array.

        One axis-aligned box per caster (not a merged point cloud) so
        :func:`shadowmath._extend_near_for_casters` can test each caster's box
        against a cascade footprint independently.
        """
        boxes = [found[1] for found in cls._casterGeometryBatch(records)
                 if found is not None]
        if not boxes:
            return None
        return np.asarray(boxes, dtype='d')

    def _casterWorldGeometry(self, records: list
                             ) -> tuple[Optional[np.ndarray], Optional[np.ndarray]]:
        """``(world points, per-caster AABB corners)``, computed once per caster.

        A caster's world geometry depends on its bounding volume and its world
        transform and on nothing else, and the scenegraph hands both back as the
        *same objects* while that caster is unmoved (the identity contract
        :meth:`_casterSignature` describes). So the answer is kept per caster
        rather than per caster *set*: a game has one car moving through several
        hundred still trees, and re-deriving the trees because the car moved is
        the whole cost of the pass.

        What is kept is this frame's casters and the frame before's -- each entry
        holds the transform and volume it was derived from, so nothing is reused
        for an object that has since been collected and had its address handed to
        another, and a world paging tiles in and out does not accumulate every
        tile it has ever held. :meth:`_refreshCasterData` turns the frame over.
        """
        entries = self._casterEntries(records)
        points: list[np.ndarray] = []
        boxes: list[np.ndarray] = []
        for entry in entries:
            if entry is None:
                continue
            points.append(entry[2])
            boxes.append(entry[3])
        return (np.concatenate(points, axis=0) if points else None,
                np.asarray(boxes, dtype='d') if boxes else None)

    def _casterEntries(self, records: list) -> list[Optional[tuple]]:
        """Each record's ``(transform, volume, world points, AABB corners)`` from the per-caster memo, or ``None`` where it has no volume.

        One entry per record, in the records' own order; what the memo does not hold is derived together.
        """
        current = self._caster_geometry_cache
        if current is None:
            current = self._caster_geometry_cache = {}
        previous = self._caster_geometry_previous or {}
        missing = []
        entries: list[Optional[tuple]] = []
        for record in records:
            key = (id(record[2]), id(record[3]))
            entry = current.get(key)
            if entry is None:
                # Carried forward from the frame before, or worked out below.
                entry = previous.get(key)
                if entry is None:
                    missing.append((len(entries), record, key))
                else:
                    current[key] = entry
            entries.append(entry)
        # Everything this frame has still to work out, in one pass: the misses
        # are what the derivation costs, and asking for them together is what
        # keeps a scene arriving all at once from costing one numpy call per
        # object per array operation.
        for (at, record, key), found in zip(
                missing, self._casterGeometryBatch([m[1] for m in missing])):
            if found is None:
                continue
            entries[at] = current[key] = (record[2], record[3],
                                          found[0], found[1])
        return entries

    def _cascadeCasters(self, occluders: list, views: Sequence[tuple[np.ndarray, np.ndarray]]) -> list[list]:
        """For each ``(light view, light projection)``, the occluders whose world boxes reach its volume, in the occluders' order.

        A box outside any one face of the volume, with all eight corners, cannot shadow what the volume holds. A caster with no
        box is kept for every volume. The boxes are the memo's, so this costs one product and a comparison for the lot.
        """
        boxed, unboxed, corners = self._casterCorners(occluders)
        if not boxed:
            return [list(occluders) for _view in views]
        result: list[list] = []
        for view, proj in views:
            clip = corners @ (np.asarray(view, dtype='d') @ np.asarray(proj, dtype='d'))
            w = clip[:, :, 3:4]
            outside = ((clip[:, :, :3] < -w).all(axis=1) | (clip[:, :, :3] > w).all(axis=1)).any(axis=1)
            keep = sorted([boxed[k] for k in np.nonzero(~outside)[0]] + unboxed)
            result.append([occluders[index] for index in keep])
        return result

    def _casterCorners(self, occluders: list) -> tuple[list[int], list[int], Optional[np.ndarray]]:
        """The positions of the occluders that have a box, of those that have none, and the boxes' corners as ``(B,8,4)``

        Kept for an occluder list that is held, as :meth:`_casterBoxes` keeps its arrays.
        """
        held = self._caster_corners
        if held is not None and held[0] is occluders:
            return held[1]
        entries = self._casterEntries(occluders)
        boxed = [index for index, entry in enumerate(entries) if entry is not None]
        corners = None
        if boxed:
            corners = np.ones((len(boxed), 8, 4))
            corners[:, :, :3] = [boxes[3] for boxes in (entries[index] for index in boxed) if boxes is not None]
        found = (boxed, [index for index, entry in enumerate(entries) if entry is None], corners)
        self._caster_corners = (occluders, found)
        return found

    def _turnOverCasterGeometry(self) -> None:
        """Start a fresh frame's memo, keeping the last one as the fallback.

        Two frames' worth is what makes the memo a cache rather than a leak: a
        caster that is still here is copied forward as it is asked for, and one
        that has gone is dropped a frame later.
        """
        self._caster_geometry_previous = self._caster_geometry_cache
        self._caster_geometry_cache = {}

    @staticmethod
    def _lightSpaceModelviews(members: list, light_view: np.ndarray) -> np.ndarray:
        """Per-instance light-space modelviews (tmatrix * light_view), (N,4,4) f32.

        One batched matmul instead of a Python loop of per-member dots, which
        dominated the instanced depth pass on large groups. A member standing for
        a whole placement set contributes one matrix per placement.
        """
        from OpenGLContext.passes.instancing import instance_matrices
        return instance_matrices(members, index=2, after=light_view)

    def _renderDepthGroups(self, groups: list, shader: Any, depth_prog: Any, light_view: np.ndarray,
                           layers: Optional[tuple[np.ndarray, int]] = None) -> None:
        """Write each of ``groups`` into the shadow map, one instanced draw apiece.

        With ``layers`` (the six face views of a cube and its first layer) each instance is drawn six times,
        once into each face, by the program that writes the layer.

        The depth program's instancing, wave, skinning and matrix uniforms are set once for the run, and
        skinning again only where one group is skinned and the next is not. The draws leave the program
        with instancing and skinning off, which the singles that follow read.
        """
        if not groups:
            return
        clip = getattr(self, 'applyClipPlanes', None)
        skinning = getattr(shader, 'set_skinning', None)
        waving = getattr(shader, 'set_wave', None)
        from OpenGLContext.passes.instancing import draw_instanced_mesh
        skinned: Optional[bool] = None
        armed = False
        try:
            for group in groups:
                try:
                    if not armed:
                        if layers is None:
                            shader.use_depth()
                        else:
                            shader.use_layered_depth()
                        if clip is not None:
                            clip(shader, None, None)
                        # projectionMatrix is the light's; the modelview is each instance's own, read from its attributes.
                        shader.set_matrices(light_view, self.projection, program=depth_prog)
                        if layers is not None:
                            shader.set_shadow_views(layers[0], layers[1], program=depth_prog)
                        shader.set_instancing(True, program=depth_prog)
                        if waving is not None:
                            # A batch is never water, and the wave of the last caster of the frame before is still set on the program.
                            waving(None, program=depth_prog)
                        armed, skinned = True, None
                    placed = self._placeDepthGroup(group, light_view)
                    if placed is None:
                        continue
                    wants = placed[2] is not None
                    if skinning is not None and wants != skinned:
                        skinning(0 if wants else None, program=depth_prog, instanced=True)
                        skinned = wants
                    draw_instanced_mesh(*placed[:2], [0] * len(placed[1]), joint_bases=placed[2],
                                        copies=0 if layers is None else 6)
                except Exception as err:
                    # What the failed draw left on the program is not known, so the next group sets it all again.
                    armed = False
                    self.renderFailed('instanced shadow depth', group, err)
        finally:
            if armed:
                shader.set_instancing(False, program=depth_prog)
            if skinning is not None and skinned:
                # The uniform outlives the draws that set it, and the caster after them -- a batch of crates,
                # a single ground quad -- reads a per-instance joint base nothing has bound.
                skinning(None, program=depth_prog)

    def _placeDepthGroup(self, group: Any, light_view: np.ndarray) -> Optional[tuple[Any, np.ndarray, Optional[np.ndarray]]]:
        """What drawing a whole InstanceGroup into the shadow map takes: its mesh, the members' modelviews and joint bases.

        The per-instance modelview is in LIGHT space (tmatrix * light_view), so the
        depth shader's instanced branch places each caster correctly. Ids and materials
        are irrelevant to a depth pass, so they pack 0.

        A skinned batch also carries the place each figure's joints start in the
        palette, and the depth program skins from it exactly as the colour one
        does: the shadow is of the pose the body is in, not of the pose it was
        built in. The joint bases are None for a group drawn unskinned, and the
        whole answer is None for a group of no instances.
        """
        from OpenGLContext.passes.instancing import group_world
        # The members' world matrices are stacked once for the group, which lasts while the casters stand still.
        modelviews = np.matmul(group_world(group), np.asarray(light_view, dtype='f'))
        if not len(modelviews):
            return None
        bases = self._jointBases(group)
        return (group.geometry.instanceGPU(self), modelviews,
                None if bases is None else self.jointClaims().instance_bases(group, bases))

    def _ageCasterMemos(self) -> None:
        """Let go of the caster lists that the frame before did not read, and what was worked out from them.

        A held list keeps its records, and the records their shapes and the shapes' GL objects, so a scene that
        has been replaced is not kept past the frame after it was last drawn.
        """
        self._shadow_frames += 1
        oldest = self._shadow_frames - 1
        if any(held[2][0] < oldest for held in self._caster_boxes):
            self._caster_boxes = [held for held in self._caster_boxes if held[2][0] >= oldest]
        if self._reach_held is not None and self._reach_held[4][0] < oldest:
            self._reach_held = None

    def _beginDepthFrame(self) -> None:
        """Forget where the frame's figures read their joints: the next frame poses them again."""
        self._depth_bases = None

    def _jointBases(self, group: Any) -> Optional[dict[Any, int]]:
        """Where each member of a depth group reads its joints, or None where the group is drawn unskinned.

        Every view of a frame draws some of the same figures, so the palette ranges of all the casters a
        group was cut from are claimed and written once, and each view's group reads them. A figure that
        has no pose to draw makes only the groups it is a member of unskinned.
        """
        if getattr(group.geometry, 'skin_joints', None) is None:
            return None
        return self.jointClaims().bases_of(self, group)

    def jointClaims(self) -> _JointClaims:
        """The palette ranges the frame's figures hold, claimed once for the colour pass and every shadow view"""
        claims = self._depth_bases
        if claims is None:
            claims = self._depth_bases = _JointClaims()
        return claims

    def _depthGrouping(self, toRender: list) -> tuple[list, list]:
        """Partition depth casters into instanced groups + singles.

        Returns ``(groups, singles)``; with instancing disabled every caster is a
        single. The partition depends only on the caster set (geometry keys), not
        the light or cascade, so a directional light's cascades -- which all draw
        the same occluder set -- build it once and share it rather than rebuilding
        it inside each cascade's depth pass.
        """
        if not getattr(self, 'instancing_enabled', False):
            return [], toRender
        # Reuse a previous frame's / other light's partition when the caster set
        # and this light's visible subset are both unchanged. Building the
        # key is O(N) id reads, cheaper than build_instance_groups' per-record
        # geometry/material key + winding computation.
        key = (self._caster_version, tuple(id(rec[4]) for rec in toRender),
               getattr(self, "clipPlanes", None))
        cache = self._depth_grouping_cache
        if cache is None:
            cache = self._depth_grouping_cache = {}
        hit: Optional[tuple[list, list]] = cache.get(key)
        if hit is not None:
            return hit
        result = self._subsetGrouping(toRender)
        if result is None:
            from OpenGLContext.passes.instancing import build_instance_groups
            batch_key, instanceable = self.batchingFunctions()
            clip_apart = getattr(self, 'clipApart', None)
            # The frame's casters are the same shapes in the same order from frame to frame with new matrices, so
            # their grouping is kept while nothing it was made from changes.
            memo = None
            if toRender is getattr(self, '_toRender_cache', None):
                memo = self._depth_group_memo
                if memo is None:
                    from OpenGLContext.passes.instancing import GroupMemo
                    memo = self._depth_group_memo = GroupMemo()
            result = build_instance_groups(
                list(toRender), min_instances=self.instanceMinimum(),
                key=batch_key, instanceable=instanceable,
                apart=clip_apart if getattr(self, 'clipPlanes', None) else None, memo=memo)
        # Only a few distinct caster sets exist per frame (one per shadow-casting
        # light); clear rather than grow unbounded if the scene churns.
        if len(cache) >= 8:
            cache.clear()
        cache[key] = result
        return result

    def _subsetGrouping(self, toRender: list) -> Optional[tuple[list, list]]:
        """The grouping of some of the frame's casters, cut from the grouping of all of them.

        A cube face or a cascade draws the casters that reach it, a few of the frame's thousands. Grouping
        them again for each view repeats work that the frame's own grouping holds: a member's group is the
        one it was in, and its world matrix and joint base are the ones already made. None where ``toRender``
        is the frame's casters, or holds a record that is not one of them.
        """
        pool = getattr(self, '_toRender_cache', None)
        if not pool or toRender is pool:
            return None
        stamp = (self._caster_version, getattr(self, 'clipPlanes', None))
        held = self._depth_pool_index
        if held is None or held[0] is not pool or held[1] != stamp:
            groups, singles = self._depthGrouping(pool)
            places: dict[int, tuple[int, int]] = {}
            for number, group in enumerate(groups):
                for row, record in enumerate(group.members):
                    places[id(record)] = (number, row)  # noqa: OGC131 the pool held beside it holds every record
            for record in singles:
                places[id(record)] = (-1, 0)  # noqa: OGC131 the pool held beside it holds every record
            held = self._depth_pool_index = (pool, stamp, groups, places)
        groups, places = held[2], held[3]
        rows: dict[int, list[int]] = {}
        loose = []
        for record in toRender:
            place = places.get(id(record))  # noqa: OGC131 the pool held beside it holds every record
            if place is None:
                return None
            if place[0] < 0:
                loose.append(record)
            else:
                rows.setdefault(place[0], []).append(place[1])
        return [groups[number].subset(chosen) for number, chosen in sorted(rows.items())], loose

    def _renderDepth(self, toRender: list, light_view: np.ndarray,
                     light_proj: np.ndarray,
                     grouping: Optional[tuple[list, list]] = None,
                     layers: Optional[tuple[np.ndarray, int]] = None) -> None:
        """Write ``toRender`` into the depth map the pass is on, as seen through ``light_view`` and ``light_proj``.

        ``layers`` is the six face views of a cube and the layer of the first, for a draw of instanced groups
        into every face at once: ``light_view`` is then the identity and the groups alone are drawn.
        """
        shader = self.shader_program
        # Position-only program: a shadow pass is just a vertex transform + depth
        # write, not the full PBR fragment shader (which ran ~22x per frame here).
        depth_prog = shader.use_depth() if layers is None else shader.use_layered_depth()
        saved = (self.matrix, self.projection, self.shadow_pass)
        self.shadow_pass = True
        self.projection = np.asarray(light_proj, dtype='f')
        light_view = np.asarray(light_view, dtype='f')

        caps = self._shadow_caps
        depth_clamp = bool(caps and caps.has_depth_clamp)
        # Don't force front-face culling here: it dropped
        # shadows from open / single-sided casters (a ground quad, a leaf card)
        # and over-stacked with the polygon + normal offsets into peter-panning.
        # Disable culling so every caster writes depth; the geometry nodes still
        # honour their own ``solid`` flag. The caller's state is put back by the scope.
        pipeline = self.pipeline
        before = pipeline.snapshot()
        casting = before.but(
            cull=CullMode.NONE,
            depth=dataclasses.replace(
                before.depth or DepthState(), bias=int(SHADOW_POLYGON_OFFSET_UNITS),
                slope_bias=SHADOW_POLYGON_OFFSET_FACTOR))
        if depth_clamp:
            immediate.set_depth_clamp(True)
        try:
            with pipeline.scoped(casting):
                # Instance the depth pass too: without this an instanced scene draws
                # its color pass in one call but re-draws every caster per-shape into
                # each shadow map (N casters * cascades), which dominates the frame.
                # The group/single partition is caster-set-only, so callers that render
                # the same set into several layers (directional cascades) pass a
                # precomputed grouping; otherwise build it here.
                if grouping is None:
                    grouping = self._depthGrouping(toRender)
                groups, casters = grouping
                clip = getattr(self, 'applyClipPlanes', None)
                self._renderDepthGroups(groups, shader, depth_prog, light_view, layers)
                # Every caster's light-space modelview in one product of the
                # stacked world matrices.
                modelviews = (np.asarray([record[2] for record in casters], dtype='f')
                              .reshape(-1, 4) @ light_view).reshape(-1, 4, 4) if casters else np.zeros((0, 4, 4), dtype='f')
                left = (depthruns.draw_depth_runs(self, shader, depth_prog, casters, modelviews) if casters
                        else [])
                for at in left:
                    record, modelview = casters[at], modelviews[at]
                    self.matrix = modelview
                    # A caster binds whatever program it draws through (a line set
                    # draws through the unlit one and leaves it bound), so the depth
                    # program is bound here rather than assumed to have survived the
                    # caster before. A uniform location resolved against one program
                    # and uploaded into another writes into whatever sits at that
                    # location, and raises where nothing does.
                    shader.use_depth()
                    shader.set_matrices(self.matrix, self.projection, program=depth_prog)
                    if clip is not None:
                        clip(shader, record[4], record[2])
                    try:
                        record[5].Render(mode=self)
                    except Exception as err:
                        self.renderFailed('shadow depth', record[5], err)
        finally:
            end_clip = getattr(self, 'endClipPlanes', None)
            if end_clip is not None:
                end_clip(shader)
            if depth_clamp:
                immediate.set_depth_clamp(False)
            self.matrix, self.projection, self.shadow_pass = saved
