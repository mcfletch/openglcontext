"""Which shadow maps a frame draws: the casting lights, their casters and the maps to redraw.

:class:`ShadowPlanner` holds what one pass keeps between frames about its shadows and
calls no graphics API. A renderer (:class:`~OpenGLContext.passes.glshadows.Shadows`)
asks it which lights cast, which casters each map takes, where each light's cameras go
and whether the map in a depth slot is still what would be drawn there; it then draws
and tells the planner what it drew (:meth:`ShadowPlanner.markDepthRendered`). A depth
slot is named by any hashable key the renderer chooses, its texture and layer for one.
"""
from __future__ import annotations

import operator
import weakref
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, NamedTuple, Optional, Union, cast

import numpy as np

from OpenGLContext.arrays import dot  # numpy re-export via vrml.arrays star import
from OpenGLContext import frustum as frustum_module
from OpenGLContext import renderoptions
from OpenGLContext.scenegraph import light as light_module
from OpenGLContext.passes import shadowcascades, shadowmath, shapestate
from OpenGLContext.passes.shadowmath import SPOT_FOV_MARGIN, casts_shadow, light_depth_bias, per_light_shadow_resolution
from vrml.vrml97 import nodetypes
from OpenGLContext.strictfailures import reraise_if_strict

if TYPE_CHECKING:
    from OpenGLContext.passes.shadowcaps import ShadowCapabilities

#: The widest spot-light shadow frustum, in radians of full field of view,
#: drawn as one perspective map. Past it the map's texels spread too thin to
#: hold a shadow, and the spot is shadowed with a cube map as a point light is.
SPOT_PERSPECTIVE_LIMIT = light_module.SPOT_PERSPECTIVE_LIMIT

#: The most lights whose reach answers are kept for one caster set.
_MOST_REACHES = 64

#: The most caster lists whose boxes are kept: the frame's pool, what the camera sees and what each light and view keep
#: of them.
_MOST_BOX_LISTS = 16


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


class CasterBoxes:
    """The boxes of a list of casters' volumes: which records they are, and each box's centre, half-extents and world
    matrix
    """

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

    def subset(self, chosen: np.ndarray, count: int) -> 'CasterBoxes':
        """The boxes of the records at the ``chosen`` positions (increasing) of a list of ``count``, as a list of just
        those records has them
        """
        member = np.zeros(count, dtype=bool)
        member[chosen] = True
        places = np.cumsum(member) - 1
        boxed_at = self.boxed_at
        taken = member[boxed_at]
        others = [int(places[at]) for at in self.others if member[at]]
        return CasterBoxes(places[boxed_at[taken]].tolist(), others, self.centres[taken], self.halves[taken],
                           self.matrices[taken])

    @property
    def boxed_at(self) -> np.ndarray:
        """:attr:`boxed` as an index array"""
        if self._boxed_at is None:
            self._boxed_at = np.asarray(self.boxed, dtype=np.intp)
        return self._boxed_at

    @property
    def placed(self) -> tuple[np.ndarray, np.ndarray]:
        """The boxes carried into world space, for :func:`~OpenGLContext.frustum.placed_boxes_outside`: made once, as
        the casters stand
        """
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


class ReachState:
    """What a depth map was drawn from where it follows the casters inside a volume (a point light's radius, a spot's
    cone, a cascade): those casters as the objects that place and bound them, and their poses.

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
        return (other is self) or (isinstance(other, ReachState) and len(self.objects) == len(other.objects)
                and all(map(operator.is_, self.objects, other.objects))
                and self.poses == other.poses and self.extra == other.extra)

    __hash__ = None  # type: ignore[assignment]  # compared by what it holds, never a key


class SpotPlan(NamedTuple):
    """One spot light's perspective map."""

    view: np.ndarray
    proj: np.ndarray
    #: The casters inside the cone and the light's radius.
    casters: list
    #: What the map is drawn from, beside its casters.
    drawn_from: tuple
    state: 'ReachState'


class PointPlan(NamedTuple):
    """One light's cube map."""

    #: Where the cube is drawn from.
    pos: np.ndarray
    near: float
    far: float
    #: The light's position and radius, where it has one.
    reach: Optional[tuple[np.ndarray, float]]
    drawn_from: tuple
    #: The casters inside the radius; None where the light reaches without limit.
    state: Optional['ReachState']


class CascadeJob(NamedTuple):
    """One layer of a directional light's cascades to draw."""

    cascade: int
    view: np.ndarray
    proj: np.ndarray
    casters: list
    drawn_from: tuple
    state: 'ReachState'


class DirectionalPlan(NamedTuple):
    """One directional light's cascades and the layers of them to draw."""

    #: Each cascade's (view, projection, far distance, whether an earlier one is used again).
    cascades: list
    #: The casters of every cascade together.
    occluders: list
    #: The layers to draw; a cascade with none holds what it would be drawn with.
    jobs: list
    #: The way the light shines, in world space.
    direction: np.ndarray
    #: Where the far cascades of shadows drawn in turn are fitted no more than every few frames.
    interval: int
    #: Where the shadows end, as :func:`~OpenGLContext.passes.shadowmath.shadow_fade` gives it.
    fade: Any
    #: What the whole set of layers is drawn from, or None where it is not to be remembered.
    memo_key: Optional[tuple]


class ShadowPlanner:
    """What one pass's shadows are drawn from, kept between frames."""

    #: The casters of the frame: each a record ``(None, None, transform, volume, path, node)``.
    casters: Optional[list] = None
    #: The casters' world points, or those of what the camera sees where no caster has bounds.
    points: Optional[np.ndarray] = None
    #: What the driver can do with shadow maps, set by the renderer before it plans.
    caps: Optional['ShadowCapabilities'] = None
    _caster_signature: Optional[tuple] = None
    #: Counts the values :attr:`_caster_sig` has been given. Two ``id()`` signatures can be equal with
    #: casters moved between them, since a freed matrix leaves its address to a later one, so what a map
    #: was drawn for is recorded as this number.
    _caster_version = 0
    #: The matrices and volumes :attr:`_caster_sig` names, held so no new one has the address of one it names.
    _caster_held: tuple = ()
    #: The ``skin_version`` of each caster whose mesh a joint palette poses, in the pool's order: what a depth map of
    #: posed casters was drawn from besides ``_caster_version``.
    _caster_poses: tuple = ()
    _caster_posed: Optional[tuple[list, list]] = None
    #: The caster pool the last walk made, with the layer mask it was made for: ``(walk, mask, records)``.
    _caster_pool: Optional[tuple[Any, tuple[Optional[bytes], frozenset[Any]], list]] = None
    #: The candidate lights the casting ones were found among, whether cube maps were available, and the casting ones.
    _caster_lights: Optional[tuple[Any, bool, list[tuple[int, Any]]]] = None
    _caster_points_raw: Optional[np.ndarray] = None
    _caster_aabb: Optional[np.ndarray] = None
    #: Each box volume's own centre and half-extents, by ``id``, with the
    #: volume held so a reused address is not mistaken for it. A volume is
    #: the same object while its shape is unchanged, so this is worked out
    #: once per shape rather than once per light per frame.
    _local_boxes: Optional[dict[int, tuple[Any, Any]]] = None
    #: What :meth:`castersInReach` last answered, by light: ``(pool, _caster_version, _caster_poses, answers)``.
    #: The last item is the frame it was last read in, in a list so a read can set it.
    _reach_held: Optional[tuple[list, int, tuple, dict[tuple[Any, ...], Any], list[int]]] = None
    #: The caster lists :meth:`casterBoxes` last made arrays for, each with them and the frame it was last read in.
    _caster_boxes: list[tuple[list, CasterBoxes, list[int]]] = []
    #: Counts the frames whose shadow pass has begun; what a held answer's last read is compared with by
    #: :meth:`ageMemos`.
    _shadow_frames = 0
    #: The occluder list :meth:`_casterCorners` last made corners for, with them.
    _caster_corners: Optional[tuple[list, tuple[list[int], list[int], Optional[np.ndarray]]]] = None
    #: What each individual caster's geometry came out as, so that one thing
    #: moving does not re-derive the rest. Two frames' worth, turned over by
    #: :meth:`_turnOverCasterGeometry`. See :meth:`_casterWorldGeometry`.
    _caster_geometry_cache: Optional[dict[tuple, tuple]] = None
    _caster_geometry_previous: Optional[dict[tuple, tuple]] = None
    #: What each depth slot's map was last drawn from, by the slot's key: the light, the view and
    #: projection and the caster set. A spot or point map does not depend on the camera, so an
    #: unchanged entry means the depth drawn last is still the light's.
    _depth_map_cache: Optional[dict] = None
    #: What each directional light's last cascades drew, by depth layer: ``(key, binding)``, where the key is
    #: everything the layers were drawn from. The same key finds the layers as they were and the binding is
    #: answered again.
    _directional_held: Optional[dict[tuple[Any, int], tuple[tuple[Any, ...], dict]]] = None

    def __init__(self, owner: Any) -> None:
        #: The pass whose scene, views and options are read.
        self.owner = owner
        #: Each directional light's last cascades, by slot: what ``shadowFarInterval`` draws from again.
        self._cascadeMemo: dict[int, tuple[Any, ...]] = {}
        #: The cascade count the frame rate gives.
        self._cascade_count = shadowcascades.CascadeCount()

    @property
    def casterVersion(self) -> int:
        """Counts the caster sets taken: what a depth map of all of them was drawn from."""
        return self._caster_version

    def forget(self, texture: Any = None) -> None:
        """Forget what the depth maps hold: every map's, or those of the slots whose key starts with ``texture``."""
        if texture is None:
            self._depth_map_cache = self._directional_held = None
            return
        for cache in (self._depth_map_cache, self._directional_held):
            if cache:
                for key in [key for key in cache if key[0] == texture]:
                    del cache[key]

    def forgetLayer(self, key: tuple[Any, int]) -> None:
        """Forget what a directional light drew into the slot ``key``, which another light is drawing over."""
        self._directional_memo.pop(key, None)

    # -- how many cascades ---------------------------------------------------
    def _vramCascadeCap(self, most: int) -> int:
        """Max cascades the GPU's VRAM budget allows (cascades are a premium)."""
        caps = self.caps
        vram = getattr(caps, 'total_vram_mb', 0) if caps else 0
        budget = int(max(1, min(self.owner.shadow_cascades, most)))
        if not vram:
            return min(budget, 2)      # unknown VRAM: stay conservative
        if vram < 3000:
            return 1                   # <3 GB: single cascade only
        if vram < 6000:
            return min(budget, 2)
        return budget                  # >=6 GB ("lots of VRAM"): full budget

    def cascadeCeiling(self, most: int) -> int:
        """The most cascades :meth:`effectiveCascades` can answer of ``most``: the pinned count, else what the VRAM
        budget allows
        """
        forced = renderoptions.option_integer(self.owner, 'shadowCascades')
        return int(max(1, min(forced or self._vramCascadeCap(most), most)))

    def effectiveCascades(self, most: int) -> int:
        """The cascades of this frame, of the ``most`` the program reads: VRAM and frame-rate headroom allow them

        One, and a second once the frame rate has held well above 60
        (:class:`~OpenGLContext.passes.shadowcascades.CascadeCount`), which keeps shadows from dragging a scene below 60
        while the extra quality is used where the GPU affords it.

        ``ContextDefinition.shadowCascades`` (or ``OPENGLCONTEXT_SHADOW_CASCADES``)
        pins the count to a fixed value and bypasses the frame rate, which makes shadow output
        the same from frame to frame for reference images.
        """
        forced = renderoptions.option_integer(self.owner, 'shadowCascades')
        if forced:
            return int(max(1, min(forced, most)))
        cap = self._vramCascadeCap(most)
        if not self.owner.shadow_cascades_adaptive:
            return int(max(1, min(self.owner.shadow_cascades, cap, most)))
        counter = getattr(getattr(self.owner, 'context', None), 'frameCounter', None)
        return self._cascade_count.next(counter.recentFps() if counter is not None else 0.0, cap)

    @property
    def _caster_sig(self) -> Optional[tuple]:
        """The caster set's signature: what :meth:`_casterSignature` made of the casters' matrices and volumes"""
        return self._caster_signature

    @_caster_sig.setter
    def _caster_sig(self, value: Optional[tuple]) -> None:
        self._caster_signature = value
        self._caster_version += 1

    @property
    def _directional_memo(self) -> dict[tuple[Any, int], tuple[tuple[Any, ...], dict]]:
        """What each depth layer was last drawn from, made on first use"""
        if self._directional_held is None:
            self._directional_held = {}
        return self._directional_held

    @staticmethod
    def castingRecords(toRender: list) -> list:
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

    def shadowCasters(self) -> list[tuple[int, Any]]:
        """Each candidate light that casts a shadow, as ``(its index among the candidates, its path)``

        Made again only for another list of candidates, which a scene that lists its lights by cell
        answers as the same list while none of its lights changes.
        """
        caps = self.caps
        assert caps is not None
        candidates = self.owner.shadowCandidates()
        held = self._caster_lights
        if held is not None and held[0] is candidates and held[1] == caps.has_cube_shadow:
            return held[2]
        found = [(index, path) for index, path in enumerate(candidates) if self.castsShadow(path[-1], caps)]
        self._caster_lights = (candidates, caps.has_cube_shadow, found)
        return found

    def arrayUse(self, max_slots: int, most: int) -> tuple[int, int]:
        """The layers of the shared depth array the lights that cast a shadow use, and how many lights use it

        Slot ``s`` of a directional light uses the layers ``s * most`` up to its cascades, which are
        at most :meth:`cascadeCeiling`, and that of a spot light the layer ``s * most``. Every light
        that could take a slot is counted, which is the most the frame can use.
        """
        ceiling = self.cascadeCeiling(most)
        needed = 0
        lights = 0
        slot = 0
        for _light_index, path in self.shadowCasters():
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
            needed = max(needed, slot * most + used)
            slot += 1
        return needed, lights

    def visibleCasters(self, toRender: list) -> tuple[list, Optional[np.ndarray]]:
        """The camera-visible records that cast a shadow, and their world points for fitting the cascades

        Held with a set of records that is held (:class:`~OpenGLContext.passes.renderset.RenderSet`)
        while every record is a shape, whose answer is its state's; a neutral node says each time
        whether it casts a shadow.
        """
        def work() -> tuple[list, Optional[np.ndarray]]:
            casting = self.castingRecords(toRender)
            return casting, (self._occluderPoints(casting) if casting else None)
        found: tuple[list, Optional[np.ndarray]] = shapestate.derived(toRender, 'shadow casters', work,
                                                                      neutral_nodes=False)
        return found

    def cascadeDue(self, cascade: int, interval: int) -> bool:
        """Whether ``cascade``, beyond the nearest, is drawn in this frame's turn.

        Each is drawn once in ``interval`` frames, in turn, so the frames cost about the same.
        Outside a frame every cascade is due.
        """
        state = self.owner.frameState
        return state is None or (state.number + cascade) % interval == 0

    def cascadesKept(self, slot: int, direction: np.ndarray, count: int,
                      texture: Any) -> dict[int, tuple[np.ndarray, np.ndarray]]:
        """The cascades of a directional light's last draw that may be used again.

        None of them where the light turned, the cascades are of another number or size, or the
        shadow map was made again, since what they drew is then not what a map holds.
        """
        memo = self._cascadeMemo.get(slot)
        if memo is None:
            return {}
        held_direction, held_count, held_resolution, held_texture, cascades = memo
        if (held_count != count or held_resolution != self.owner.shadow_resolution
                or held_texture != texture
                or not np.allclose(held_direction, direction, atol=1e-6)):
            return {}
        kept: dict[int, tuple[np.ndarray, np.ndarray]] = cascades
        return kept

    def keepCascades(self, slot: int, direction: np.ndarray, texture: Any,
                      cascades: Sequence[tuple[Any, Any, Any, bool]]) -> None:
        """Keep a directional light's cascades, for :meth:`cascadesKept`."""
        self._cascadeMemo[slot] = (np.array(direction, 'd'), len(cascades),
                                   self.owner.shadow_resolution, texture,
                                   {c: (view, proj) for c, (view, proj, _far, _reused)
                                    in enumerate(cascades)})

    def shadowOrigin(self, light_node: Any, pos: np.ndarray, tmatrix: np.ndarray) -> np.ndarray:
        """Where the cube of the point-kind light at ``pos`` is drawn from: ``pos``, or for a light with a
        ``_shadow_standoff`` that far along the way it faces (:func:`~OpenGLContext.passes.glowlights.nodes_of`)."""
        standoff = float(getattr(light_node, '_shadow_standoff', 0.0))
        direction = shadowmath.world_dir(light_node.direction, tmatrix) if standoff > 0.0 else None
        if direction is None:
            return pos
        return np.asarray(pos + standoff * direction)

    def cubeNear(self, pos: np.ndarray, casters: Optional[list]) -> float:
        """The near plane of a cube at ``pos`` over the boxed ``casters``
        (:func:`~OpenGLContext.passes.shadowmath.cube_near`); 1 where none is boxed
        """
        boxes = self.casterBoxes(casters) if casters else None
        if boxes is None or not boxes.boxed:
            return 1.0
        centres, axes = boxes.placed
        half = np.abs(axes).sum(axis=1)
        return shadowmath.cube_near(pos, centres - half, centres + half)

    @staticmethod
    def lightReach(light_node: Any, pos: np.ndarray, tmatrix: np.ndarray) -> Optional[tuple[np.ndarray, float]]:
        """The light's position and how far it lights in the world, None where it lights without limit.

        The radius is in the light's own coordinates, so a scaled transform scales it.
        """
        radius = float(getattr(light_node, 'radius', 0.0) or 0.0)
        if not 0.0 < radius < float('inf'):
            return None
        scale = float(np.linalg.norm(np.asarray(tmatrix, dtype='d')[:3, :3], axis=1).max())
        return pos, radius * scale

    def castersInReach(self, reach: tuple[np.ndarray, float]) -> Optional[tuple[Optional[np.ndarray], ReachState]]:
        """The world points and the state of the casters not wholly past a light's radius; None where there is no pool.

        A caster with no box is inside: nothing says where it is.
        """
        pool = self.casters
        if pool is None:
            return None
        answers = self._heldReaches(pool)
        key = (np.asarray(reach[0], dtype='d').tobytes(), float(reach[1]))
        found: Optional[tuple[Optional[np.ndarray], ReachState]] = answers.get(key)
        if found is not None:
            return found
        boxes = self.casterBoxes(pool)
        inside = np.ones(len(pool), dtype=bool)
        if boxes.boxed:
            inside[np.asarray(boxes.boxed)[self._beyondReach(boxes, reach)]] = False
        chosen = np.flatnonzero(inside)
        records = [pool[index] for index in chosen.tolist()]
        self.keepBoxes(records, boxes.subset(chosen, len(pool)))
        found = self._casterWorldGeometry(records)[0], ReachState(records, self.reachExtra())
        if len(answers) >= _MOST_REACHES:
            answers.clear()
        answers[key] = found
        return found

    def _heldReaches(self, pool: list) -> dict[tuple[Any, ...], Any]:
        """The answers kept for the caster list ``pool``, by light; dropped when the casters or their poses are not the
        ones they were made for.

        What a light's volume holds is the casters', the poses' and the light's alone, so an answer stands for as long
        as they are the same.
        """
        held = self._reach_held
        if held is None or held[0] is not pool or held[1] != self._caster_version or held[2] != self._caster_poses:
            held = self._reach_held = (pool, self._caster_version, self._caster_poses, {}, [0])
        held[4][0] = self._shadow_frames
        return held[3]

    def castersInCone(self, pos: np.ndarray, direction: np.ndarray, cutoff: float,
                      reach: Optional[tuple[np.ndarray, float]],
                       pool: list, caster_points: np.ndarray) -> tuple[np.ndarray, np.ndarray, list, ReachState]:
        """A spot light's view and projection, the casters inside its cone and radius, and the state a map drawn from
        them is held against.

        The cone is found with the view fitted to every caster, whose side planes are the same whatever near and far are
        fitted; the view is then fitted again to the casters inside. The answer depends on the light and the casters
        alone, so it is kept for as long as both are as they were, and the state it holds is the same object in each
        frame that finds it again.
        """
        answers = self._heldReaches(pool)
        key = ('spot', pos.tobytes(), np.asarray(direction, dtype='d').tobytes(), cutoff,
               None if reach is None else (np.asarray(reach[0], dtype='d').tobytes(), float(reach[1])))
        held: Optional[tuple[np.ndarray, np.ndarray, list, ReachState]] = answers.get(key)
        if held is not None:
            return held
        view, proj = self._spotViewProjection(pos, direction, cutoff, caster_points)
        inside = self.castersWithin(pool, view, proj, reach)
        if inside is not pool and inside:
            points = self._casterWorldGeometry(inside)[0]
            if points is not None:
                view, proj = self._spotViewProjection(pos, direction, cutoff, points)
        found = (view, proj, inside, ReachState(inside, self.reachExtra()))
        if len(answers) >= _MOST_REACHES:
            answers.clear()
        answers[key] = found
        return found

    def reachExtra(self) -> Any:
        """What besides the casters a depth map drawn from the casters inside a volume shows: the ClipPlanes and where
        they are
        """
        planes = getattr(self.owner, 'clipPlanes', None)
        return (planes, planes.world.tobytes()) if planes else None

    @staticmethod
    def casts(record: Any, ignores: frozenset[Any], through_glass: bool) -> bool:
        """Whether the caster ``record`` is drawn into a cube that leaves out ``ignores``, and with ``through_glass``
        the shapes light passes through
        """
        return record[5] not in ignores and not (through_glass and shadowmath.lets_light_through(record[5]))

    def castingOnly(self, pool: list, ignores: frozenset[Any], through_glass: bool) -> list:
        """``pool`` without the casters :meth:`casts` leaves out; ``pool`` itself where none is, so its boxes stay held
        """
        chosen = [index for index, record in enumerate(pool) if self.casts(record, ignores, through_glass)]
        if len(chosen) == len(pool):
            return pool
        kept = [pool[index] for index in chosen]
        self.keepBoxes(kept, self.casterBoxes(pool).subset(np.asarray(chosen, dtype=np.intp), len(pool)))
        return kept

    def lightInView(self, world_pos: np.ndarray, light_node: Any) -> bool:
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
            rng = light_node.effectiveRange()
        if rng is None:
            return True
        frusta = self.shadowFrusta()
        if frusta is None:
            return True
        for frust in frusta:
            planes = getattr(frust, 'planes', None)
            if planes is None:
                return True
            if shadowmath.sphere_reaches_frustum(world_pos, rng, planes):
                return True   # the sphere reaches into this view
        return False

    def shadowFrusta(self) -> Optional[list[Any]]:
        """Every view's frustum this frame, or None where every light is to be kept.

        None where the frame may draw reflections (``reflectsScene``): the
        mirror views are planned after the shadow maps are drawn, and a light
        out of every view may be seen in one.
        """
        reflects = getattr(self.owner, 'reflectsScene', None)
        if reflects is not None and reflects():
            return None
        frames = getattr(self.owner, 'viewFrames', None) or ()
        return [frame.frustum for frame in frames] or [getattr(self.owner, 'frustum', None)]

    def cullOccluders(self, toRender: list, light_view: np.ndarray,
                       light_proj: np.ndarray,
                       reach: Optional[tuple[np.ndarray, float]] = None) -> list:
        """Keep only occluders whose bounds intersect the light's frustum.

        Shrinks the depth pass: an occluder outside the light frustum cannot cast
        into this shadow map. Falls back to the full list if anything is unsure,
        or if no occluder is inside.

        ``reach`` is a light's position and radius, as for :meth:`castersWithin`.
        """
        kept = self.castersWithin(toRender, light_view, light_proj, reach)
        return toRender if not kept else kept

    def castersWithin(self, toRender: list, light_view: np.ndarray, light_proj: np.ndarray,
                       reach: Optional[tuple[np.ndarray, float]] = None) -> list:
        """The occluders whose bounds intersect the light's frustum, none of them where none does; all of them where it
        cannot tell.

        A box's decision is its own ``visible`` answer, made for every box at
        once by :func:`OpenGLContext.frustum.boxes_outside`; any other kind of
        volume is asked itself. A record with no volume is kept.

        ``reach`` is a light's position and radius. Nothing past the radius is lit, and a
        caster has to lie between the light and a lit surface to shadow it, so a box wholly past
        the radius is dropped.
        """
        mp = dot(np.asarray(light_view, dtype='d'), np.asarray(light_proj, dtype='d'))
        frust = frustum_module.Frustum.fromViewingMatrix(mp.astype('f'), normalize=1)
        boxes = self.casterBoxes(toRender)
        keep = np.ones(len(toRender), dtype=bool)
        for index in boxes.others:
            record = toRender[index]
            try:
                keep[index] = bool(record[3].visible(frust, record[2].astype('f')))
            except Exception:  # noqa: BLE001 a volume's own answer: one that fails is kept as a caster
                reraise_if_strict()
                keep[index] = True
        if boxes.boxed:
            gone = np.asarray(frustum_module.placed_boxes_outside(boxes.placed, np.asarray(frust.planes, dtype='d')),
                              dtype=bool)
            if reach is not None:
                gone = gone | self._beyondReach(boxes, reach)
            keep[boxes.boxed_at] = ~gone
        if keep.all():
            return toRender
        return [toRender[index] for index in np.flatnonzero(keep).tolist()]

    @staticmethod
    def _beyondReach(boxes: 'CasterBoxes', reach: tuple[np.ndarray, float]) -> np.ndarray:
        """Which of the boxes lie wholly farther from the light than its radius"""
        return boxes.beyond(reach)

    def keepBoxes(self, records: list, boxes: 'CasterBoxes') -> None:
        """Hold ``boxes`` as the boxes of the list ``records``, for :meth:`casterBoxes` to find"""
        self._caster_boxes = [*self._caster_boxes[-(_MOST_BOX_LISTS - 1):], (records, boxes, [self._shadow_frames])]

    def casterBoxes(self, toRender: list) -> 'CasterBoxes':
        """The boxes of ``toRender``'s volumes as the arrays a frustum test takes, kept for a list that is held

        A list of casters is the same object while the casters are (:meth:`casterRecords`), so every cull of it in a
        frame, and in the frames after, reads the arrays made once. A record with no volume is in neither group and is
        always kept.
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
        made = CasterBoxes(boxed, others, np.asarray(centres), np.asarray(halves),
                            np.asarray(matrices, dtype='d'))
        self._caster_boxes = [*self._caster_boxes[-(_MOST_BOX_LISTS - 1):], (toRender, made, [self._shadow_frames])]
        return made

    def castsShadow(self, light_node: Any, caps: ShadowCapabilities) -> bool:
        if not getattr(light_node, 'shadows', True):
            return False
        if isinstance(light_node, light_module.SpotLight):
            return True
        if isinstance(light_node, light_module.DirectionalLight):
            return True
        if isinstance(light_node, light_module.PointLight):
            return bool(caps.has_cube_shadow)
        return False

    def _scene_depth_range(self, camera_view: np.ndarray,
                           occluder_points: np.ndarray) -> tuple[float, float]:
        """Eye-space near/far distances spanning the occluders (for CSM)."""
        return shadowmath.scene_depth_range(camera_view, occluder_points)

    def casterRecords(self) -> list:
        """Renderable shadow-caster nodes, WITHOUT camera-frustum culling.

        A shadow caster behind the camera still casts into the visible scene, so
        the caster pool must be the whole scene, not the camera-visible render set.
        Geometry that opts out with ``node.castShadow = False`` (e.g. dense alpha
        foliage), and an impostor (:func:`casts_shadow`), is excluded here, so it
        is drawn into no depth map -- this is the pool the per-light depth pass
        actually culls from. Each record mirrors the
        render-set tuple shape ``(sortKey, mvmatrix, tmatrix, bvolume, path, node)``; the
        depth pass and :meth:`cullOccluders` use only ``tmatrix`` (world transform),
        ``bvolume``, ``path`` and ``node``, so the first two slots are unused
        placeholders.

        Every question here -- the node at the end of a path, where it is, what
        bounds it -- the frame's gather has already asked and answered, so the
        pool reads that table
        (:meth:`~OpenGLContext.passes._flat.FlatPass.frameGather`) rather than
        walking the scene a second time. A depth pass driven outside a frame
        walks the scene itself.
        """
        gathered = self.owner.frameGather()
        # A layered scene's casters are those of the layer the maps are made for
        among = self.owner.layerMask(gathered)
        # A node a zone hides from the camera casts no shadow, as it is not drawn
        hidden = getattr(self.owner, '_zoneHidden', None) or frozenset()
        inputs = (None if among is None else np.asarray(among).tobytes(), hidden)
        held = self._caster_pool
        if held is not None and held[0] is gathered and held[1] == inputs:
            return held[2]
        shown = self.owner.zonePlanner.shown(gathered, hidden) if hidden else None
        derive = getattr(gathered, 'derive', None)
        if derive is not None and derive('columnar', lambda: all(shapestate.has_state(node) or shapestate.neutral(node)
                                                                 for node in gathered.nodes)):
            # The walk holds what each node answers, so a frame whose casters are the same asks no node.
            wanted = _casting_column(gathered)
            for narrowing in (among, shown):
                if narrowing is not None:
                    wanted = wanted & np.asarray(narrowing, dtype=bool)
            paths, nodes, own, volumes = gathered.paths, gathered.nodes, gathered.own, gathered.volumes
            records = [(None, None, own[at], volumes[at], paths[at], nodes[at])
                       for at in np.flatnonzero(wanted).tolist()]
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

    def refresh(self) -> list:
        """Rebuild the caster records and (re)derive their camera-independent
        world geometry, reusing the previous frame's world points / AABB corners
        when no caster has moved.

        Sets ``casters`` (the caster pool for per-light culling),
        ``_caster_points_raw`` (world points, or None) and ``_caster_aabb``
        (per-caster world AABB corners) for the rest of the shadow pass.
        """
        records = self.casterRecords()
        # Reuse hinges on _casterSignature's identity contract: an unmoved caster
        # yields the same signature (skip the rebuild), a moved one a fresh
        # signature (rebuild). See _casterSignature for what breaks it. The
        # signature still gates the *depth maps*, which are per caster set; the
        # world geometry is kept per caster, so one thing moving costs one
        # thing's work rather than the scene's.
        # The ClipPlanes are part of what a depth map shows: one that moves
        # or turns makes the maps again.
        planes = getattr(self.owner, 'clipPlanes', None)
        self._caster_poses = self._casterPoses(records)
        sig = self._casterSignature(records) + (
            (planes, planes.world.tobytes()) if planes else ())
        if sig != self._caster_sig:
            self._turnOverCasterGeometry()
            self._caster_held = tuple((record[2], record[3]) for record in records)
            self._caster_sig = sig
            self._caster_points_raw, self._caster_aabb = \
                self._casterWorldGeometry(records)
        self.casters = records
        # Spot and point near-far fitting reads :attr:`points`, the cached
        # value each frame (the renderer applies the camera-visible fallback
        # if the scene has no bounding volumes at all).
        self.points = self._caster_points_raw
        return records

    def depthMapFresh(self, light_node: Any, drawn_from: Any,
                       array_key: Any, state: Optional[ReachState] = None) -> bool:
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
        :meth:`markDepthRendered` *after* a successful render, so a bind/render
        failure leaves the slot unmarked and the next frame re-renders it rather than
        trusting a map that was never drawn.

        ``state`` is what a light with a radius was drawn from in place of the whole caster set: the
        casters inside the radius (:class:`ReachState`).
        """
        if self._depth_map_cache is None:
            self._depth_map_cache = {}
        owner = self._depth_map_cache.get(array_key)
        if owner is None or owner[0]() is not light_node or owner[1] != drawn_from:
            return False
        if state is not None:
            return bool(owner[2] == state)
        return bool(owner[2] == self._caster_version and owner[3] == self._caster_poses)

    def markDepthRendered(self, light_node: Any, drawn_from: Any,
                           array_key: Any, state: Optional[ReachState] = None) -> None:
        """Record that ``array_key``'s depth slot now holds ``light_node``'s map, drawn from ``drawn_from``.

        Call only after the depth pass for the slot completed, so a failed render is
        never mistaken for a fresh map (see :meth:`depthMapFresh`). The light is held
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
        self.casters = toRender
        return self._casterWorldGeometry(toRender)[0]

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
        tile it has ever held. :meth:`refresh` turns the frame over.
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
        """Each record's ``(transform, volume, world points, AABB corners)`` from the per-caster memo, or ``None`` where
        it has no volume.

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

    def cascadeCasters(self, occluders: list, views: Sequence[tuple[np.ndarray, np.ndarray]]) -> list[list]:
        """For each ``(light view, light projection)``, the occluders whose world boxes reach its volume, in the
        occluders' order.

        A box outside any one face of the volume, with all eight corners, cannot shadow what the volume holds. A caster
        with no box is kept for every volume. The boxes are the memo's, so this costs one product and a comparison for
        the lot.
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
        """The positions of the occluders that have a box, of those that have none, and the boxes' corners as
        ``(B,8,4)``

        Kept for an occluder list that is held, as :meth:`casterBoxes` keeps its arrays.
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

    def ageMemos(self) -> None:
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

    _casterGeometryBatch = staticmethod(shadowmath.caster_geometry_batch)
    _spotViewProjection = staticmethod(shadowmath.fitted_spot_view_projection)

    def mapResolution(self, resolution: int) -> Optional[int]:
        """The shadow-map resolution the casting lights ask for, or None where no light casts; ``resolution`` is what
        they are asked against
        """
        caps = self.caps
        assert caps is not None
        casters = self.owner.lightSet().derived(('casting lights', caps.has_cube_shadow), lambda: [
            p[-1] for p in self.owner.layerPaths(nodetypes.Light)
            if getattr(p[-1], 'on', True) and self.castsShadow(p[-1], caps)])
        return per_light_shadow_resolution(casters, resolution) if casters else None

    def spotPlan(self, path: Any, light_node: Any) -> Optional[SpotPlan]:
        """The map of the spot light at ``path``, or None where it is to have none this frame."""
        tmatrix = np.asarray(path.transformMatrix(), dtype='d')
        pos = shadowmath.world_point(light_node.location, tmatrix)
        if not self.lightInView(pos, light_node):
            return None
        direction = shadowmath.world_dir(light_node.direction, tmatrix)
        if direction is None:
            return None
        cutoff = float(getattr(light_node, 'cutOffAngle', 0.785))
        # The map follows the casters inside the cone and the light's radius: its depth range is fitted
        # to them, and it is drawn again when one of them changes and not when another caster does. The cone is
        # found with the view fitted to every caster, whose side planes are the same whatever near and far
        # are fitted. Nothing here reads the camera, so the shadow does not move with it.
        points = self.points
        pool = self.casters
        if points is None or pool is None:
            return None
        reach = self.lightReach(light_node, pos, tmatrix)
        view, proj, inside, state = self.castersInCone(pos, direction, cutoff, reach, pool, points)
        return SpotPlan(view, proj, inside, (view.tobytes(), proj.tobytes(), self.owner.shadow_resolution), state)

    def pointPlan(self, path: Any, light_node: Any) -> Optional[PointPlan]:
        """The cube map of the light at ``path``, or None where it is to have none this frame."""
        tmatrix = np.asarray(path.transformMatrix(), dtype='d')
        pos = shadowmath.world_point(light_node.location, tmatrix)
        if not self.lightInView(pos, light_node):
            return None
        # Distances to the caster pool, not the camera-visible
        # occluders: a caster off-camera still casts into view, and fitting near/far
        # to only the visible subset made its shadow pop as the camera moved.
        reach = self.lightReach(light_node, pos, tmatrix)
        within = self.castersInReach(reach) if reach is not None else None
        pos = self.shadowOrigin(light_node, pos, tmatrix)
        points = self.points if within is None else within[0]
        if points is None or not len(points):
            if within is None or reach is None:
                return None
            near, far = 0.05, max(0.15, float(reach[1]) * 1.1)
        else:
            d = np.linalg.norm(points - pos, axis=1)
            near = min(max(0.05, float(d.min()) * 0.5),
                       self.cubeNear(pos, self.casters if within is None else within[1].records))
            far = max(near + 0.1, float(d.max()) * 1.1)
        # The whole cube is camera-independent -- every face is used again when the
        # light and its casters are unchanged. A light with a radius follows only the casters
        # inside it: a figure walking at the far end of the street leaves the cube as it is.
        drawn_from = (pos.tobytes(), near, far, self.owner.shadow_cube_resolution)
        return PointPlan(pos, near, far, reach, drawn_from, None if within is None else within[1])

    def directionalPlan(self, path: Any, light_node: Any, slot: int, camera_view: np.ndarray,
                        camera_proj: np.ndarray, occluder_points: np.ndarray, texture: Any,
                        most: int, layers: int) -> Union[DirectionalPlan, dict, None]:
        """The cascades of the directional light at ``path``

        ``slot`` is its place among the shadow maps, whose layers of ``texture`` start at ``slot * most``;
        ``layers`` is the number the texture has. The answer is the binding of the frame before where the
        layers still hold what this frame would draw, None where the light has no direction.
        """
        tmatrix = np.asarray(path.transformMatrix(), dtype='d')
        direction = shadowmath.world_dir(light_node.direction, tmatrix)
        if direction is None:
            return None
        resolution = self.owner.shadow_resolution
        # Fit cascades over the visible depth range bounded by the occluders.
        fit = self.owner._shadow_fit
        if fit is None:
            near, far = shadowmath.scene_depth_range(camera_view, occluder_points)
        else:
            # a capture looks every way from its point: the cascades are nested cubes about it, out to the farthest
            # caster
            near, far = shadowmath.capture_depth_range(self._caster_points_raw if self._caster_points_raw is not None
                                                       else occluder_points, *fit)
        distance = renderoptions.option_number(self.owner, 'shadowDistance')
        fade = shadowmath.shadow_fade(distance)
        if fade is not None:
            far = max(near + 1.0, min(far, distance))
        count = max(1, min(self.effectiveCascades(most), most))
        splits = shadowmath.cascade_splits(near, far, count)
        base_layer = slot * most
        interval = max(1, renderoptions.option_integer(self.owner, 'shadowFarInterval'))
        # The cascades are fitted to the camera and the casters, so the layers a light drew last
        # frame hold what this frame would draw while those, the light and the layers are as they were.
        memo_key = None
        if interval == 1:
            memo_key = (light_node, direction.tobytes(), camera_view.tobytes(), camera_proj.tobytes(),
                        None if fit is None else (fit[0].tobytes(), fit[1]),
                        occluder_points.tobytes(), self._caster_version, self._caster_poses, count, near, far, distance,
                        resolution, layers, light_depth_bias(light_node))
            remembered = self._directional_memo.get((texture, base_layer))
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
        kept = self.cascadesKept(slot, direction, count, texture) if interval > 1 else None
        cascades = []
        all_corners = []
        prev = near
        for c in range(count):
            far_d = splits[c]
            if fit is None:
                near_frac = shadowmath.depth01(camera_proj, prev)
                far_frac = shadowmath.depth01(camera_proj, far_d)
                corners = shadowmath.frustum_corners_world(
                    camera_view, camera_proj, near_frac, far_frac)
            else:
                corners = fit[0] + far_d * shadowmath.CUBE_CORNERS
            reused = False
            if interval > 1 and c > 0:
                held = kept.get(c) if kept is not None else None
                if held is not None and not self.cascadeDue(c, interval) \
                        and shadowmath.cascade_covers(held[0], held[1], corners):
                    view, proj = held
                    reused = True
                else:
                    view, proj = shadowmath.directional_cascade(
                        direction, shadowmath.padded_corners(corners, 1.0 + 0.05 * interval),
                        texel_snap=resolution, caster_bounds=caster_bounds)
            else:
                view, proj = shadowmath.directional_cascade(
                    direction, corners, texel_snap=resolution,
                    caster_bounds=caster_bounds)
            cascades.append((view, proj, far_d, reused))
            all_corners.append(corners)
            prev = far_d
        # The caster pool is culled ONCE per light instead of once per cascade. An
        # ortho fitted to the union of every cascade's receiver corners bounds all
        # of them (each cascade's volume is a subset), so any caster that shadows
        # any cascade survives this single cull.
        cull_view, cull_proj = shadowmath.directional_cascade(
            direction, np.concatenate(all_corners, axis=0),
            texel_snap=0, caster_bounds=caster_bounds)
        assert self.casters is not None
        occluders = self.cullOccluders(self.casters, cull_view, cull_proj)
        # Then each cascade is drawn with the casters that reach its own volume: the near cascade of a streamed world is
        # a few tiles, and drawing the whole union into it leaves the GPU to clip what the frame already paid to submit
        reach_iter = iter(self.cascadeCasters(occluders, [(view, proj) for view, proj, _far, reused in cascades
                                                          if not reused]))
        # A layer holds what it was drawn from while its own volume and the casters reaching it are as they were, so a
        # caster moving in one cascade's volume leaves the others as they are.
        extra = self.reachExtra()
        jobs = []
        for c, (view, proj, _far, reused) in enumerate(cascades):
            if reused:
                continue
            reaching = next(reach_iter)
            drawn_from = (view.tobytes(), proj.tobytes(), resolution)
            state = ReachState(reaching, extra)
            if not self.depthMapFresh(light_node, drawn_from, (texture, base_layer + c), state):
                jobs.append(CascadeJob(c, view, proj, reaching, drawn_from, state))
        return DirectionalPlan(cascades, occluders, jobs, direction, interval, fade, memo_key)

    def remember(self, key: tuple[Any, int], memo_key: tuple, binding: dict) -> None:
        """Hold ``binding`` as what the layers from the slot ``key`` were drawn to answer, from ``memo_key``."""
        self._directional_memo[key] = (memo_key, binding)
