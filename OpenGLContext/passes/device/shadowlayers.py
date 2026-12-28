"""The shadow maps of a device frame: which lights make them, where each is drawn from, and the block the shader reads

A spot light is one perspective map and a directional light is a stack of
cascades fitted to the camera's view, both drawn from the matrices of
:mod:`OpenGLContext.passes.shadowmath` that the GL pass uses, with the same
bias in shadow texels.  :func:`plan_shadows` works out each map's view and
projection and :func:`pack_shadows` writes the ``Shadows`` block of
``shaders/slang/pbr_lit.slang``.  Nothing here touches a device.

A point light, and a spot whose cone is too wide for one perspective map, are
shadowed by a cube map, as on GL: six faces from the light's position under a
90 degree perspective, drawn at half the resolution of the other maps.  The faces
are layers of a texture of cubes, indexed by the order of the cube lights.
"""
from __future__ import annotations

import math

import operator
import weakref
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, NamedTuple, Optional

import numpy as np
from vrml import cache

from OpenGLContext.passes import glowlights, shadowmath, shapestate
from OpenGLContext.passes.device import framescene, statetable
from OpenGLContext.scenegraph import light as light_module
from OpenGLContext.scenegraph.boundingvolume import UnboundedObject

__all__ = [
    'DEFAULT_CASCADES', 'DEFAULT_RESOLUTION', 'KIND_DIRECTIONAL', 'KIND_POINT', 'KIND_SPOT', 'MAX_CASCADES',
    'MAX_SHADOW_LIGHTS', 'NORMAL_OFFSET', 'SHADOWS_BYTES', 'CasterRows', 'CasterSet', 'KeptShadows', 'MapInputs',
    'ShadowLayer', 'ShadowMemory', 'ShadowPlan', 'ShadowSlot',
    'EMPTY', 'MapPolicy', 'LampShadows', 'NO_LIGHT', 'lamp_shadows', 'plan_lamps', 'box_arrays', 'boxes_in_reach',
    'holds_maps', 'caster_records', 'entry_arrays', 'inside_frusta', 'inside_frustum', 'points_of',
    'light_reaches_casters', 'light_reaches_view', 'light_token', 'lights_generation',
    'map_keys', 'map_policy', 'pack_shadows', 'plan_shadows', 'snap_planes', 'unshadowed', 'watch_light',
]

#: Lights that cast shadows in one frame, and the cascades of a directional one.
MAX_SHADOW_LIGHTS = 8
MAX_CASCADES = 4

#: The most cascades the frame rate gives a directional light (:mod:`~OpenGLContext.passes.shadowcascades`); a device
#: that reports no video memory gets this many on GL as well.
DEFAULT_CASCADES = 2

#: The side of a shadow map in texels, as the GL pass's default.
DEFAULT_RESOLUTION = 2048

#: How far a receiver is moved along its normal before it is looked up, in world units.
NORMAL_OFFSET = 0.02

#: The layers of the depth array: a slot's cascades in turn.
MAX_LAYERS = MAX_SHADOW_LIGHTS * MAX_CASCADES

#: Size of the ``Shadows`` block: a row of parameters, per-slot rows, a matrix and a bias row per layer, and
#: three rows (the position and near plane, the far plane and bias, the source and its reads) per cube.
SHADOWS_BYTES = 16 + 16 * MAX_SHADOW_LIGHTS * 3 + 64 * MAX_LAYERS + 16 * MAX_LAYERS + 48 * MAX_SHADOW_LIGHTS

#: The light index of a slot whose lamp the view that reads the block has not got.
NO_LIGHT = 0xFFFF

KIND_SPOT = 0
KIND_DIRECTIONAL = 1
KIND_POINT = 2

#: The faces of a cube, in the order of a cube map's layers.
CUBE_FACES = 6

#: What a map that holds no caster is kept by: every such map of a size is the same cleared depth, whatever light and
#: view it is drawn from.
EMPTY = ('empty',)


@dataclass
class ShadowLayer:
    """One map: the light's view and projection (as the GL pass has them), and its bias."""

    slot: int
    cascade: int
    view: np.ndarray
    projection: np.ndarray
    #: ``shadowmath.depth_bias_terms``: scale, reference and constant.
    bias: tuple[float, float, float]
    #: Whether no caster the maps hold is in the light's frustum (decided only where :func:`plan_shadows` is given the
    #: casters' boxes): the map is cleared and holds nothing.
    empty: bool = False
    #: For a face of a lamp's cube (:class:`LampShadows`), the world matrix and the world box corners of the shape the
    #: lamp was made from, which is left out of the map with every shape that lets light through.
    home: Optional[tuple[np.ndarray, np.ndarray]] = None


@dataclass
class ShadowSlot:
    """A light that casts a shadow: which, of what kind, and where its layers start.

    ``first_layer`` is the first layer of the 2D array a spot or a directional light's maps start at, and the
    index of its cube for a point light.
    """

    kind: int
    light_index: int
    intensity: float
    first_layer: int
    cascades: int = 1
    #: The eye depth each cascade ends at.
    splits: list[float] = field(default_factory=list)
    #: Eye depths between which the shadow fades to none, or ``None``.
    fade: Optional[tuple[float, float]] = None
    #: A cube's centre in world space, its near and far planes, and the bias terms of
    #: ``shadowmath.depth_bias_terms`` for its faces.
    position: tuple[float, float, float] = (0.0, 0.0, 0.0)
    near: float = 0.0
    far: float = 0.0
    bias: tuple[float, float, float] = (0.0, 0.0, 0.0)
    #: For a lamp of a glowing shape, what finds its light in a view's buffer (:meth:`LampShadows.key`), in place of
    #: ``light_index``.
    lamp: Optional[bytes] = None
    #: The radius of a lamp's source in world units, which its shadow is read across to soften it; 0 for one read.
    source: float = 0.0


@dataclass
class ShadowPlan:
    """The maps of a frame."""

    slots: list[ShadowSlot] = field(default_factory=list)
    layers: list[ShadowLayer] = field(default_factory=list)
    #: The faces of the cubes, six to a cube in the order of the cubes, and the side of each in texels.
    faces: list[ShadowLayer] = field(default_factory=list)
    cube_resolution: int = DEFAULT_RESOLUTION // 2
    resolution: int = DEFAULT_RESOLUTION
    soft: bool = False
    #: The reads of a lamp's map across its source (``shadowing.sourceReads``).
    source_reads: int = 32
    #: The view matrix the directional cascades were fitted to, and None for cascades no camera fitted (those of
    #: captures).
    fitted_view: Optional[np.ndarray] = field(default=None, compare=False)

    @property
    def cubes(self) -> int:
        """How many point lights have a cube."""
        return len(self.faces) // CUBE_FACES


#: Where a light's watch is held in vrml's cache.
_LIGHT_WATCH = 'webgpu.shadow.light'


_lights_changed = 0


class _LightWatch(cache.CacheHolder):
    """A holder that moves :func:`lights_generation` as it is cleared or dropped."""

    def clear(self, signal: Any = None, sender: Any = None) -> None:
        global _lights_changed
        _lights_changed += 1
        super().clear(signal, sender)

    def __call__(self, signal: Any = None, sender: Any = None) -> Optional[int]:
        global _lights_changed
        _lights_changed += 1
        return super().__call__(signal, sender)


def lights_generation() -> int:
    """A count that moves when a field of a light watched by :func:`watch_light` is set."""
    return _lights_changed


def watch_light(node: Any) -> None:
    """Move :func:`lights_generation` when any field of the light ``node`` is set.

    A light's view and projection, its bias and its intensity are made from fields of the node; a frame that
    finds the count as it was has the light it had.  The watch is made once and made again after a field is set.
    """
    light_token(node)


def light_token(node: Any) -> object:
    """An object that stays the same until a field of the light ``node`` is set, and is another after; the node is
    watched (:func:`watch_light`).
    """
    token = cache.CACHE.getData(node, _LIGHT_WATCH)
    if token is None:
        token = object()
        shapestate.watch(_LightWatch(node, token, _LIGHT_WATCH, cache.CACHE), node)
    return token


_UNSET: Any = object()


class MapInputs:
    """What a set of shadow maps is made from, to be compared with what an earlier frame's were made from.

    ``objects`` are compared by identity (a transform's matrix is the same object while the transform has not
    moved, a mesh the same object while the geometry has not changed) and ``values`` by value.  Inputs that
    ``dynamic`` marks (a pose a compute pass writes, a wave, clip planes that move) are the same as nothing.
    """

    __slots__ = ('dynamic', 'objects', 'values')

    def __init__(self, objects: list[Any], values: list[Any], dynamic: bool = False) -> None:
        self.objects = objects
        self.values = values
        self.dynamic = dynamic

    def same(self, other: Optional['MapInputs']) -> bool:
        """Whether ``other`` was made from these inputs."""
        if other is None or self.dynamic or other.dynamic:
            return False
        return (self.values == other.values and len(self.objects) == len(other.objects)
                and all(map(operator.is_, self.objects, other.objects)))


class CasterSet:
    """The casters of a frame, held while the inputs they were made from are as they were.

    Each map keeps the set it was drawn from: a map is drawn again where the set is another object.  What is worked out
    from the casters alone (the world points and boxes that fit the maps, and the instanced groups and boxes that cull
    them) is kept here, so a camera that moves over casters that do not fits and culls from arrays made once.
    """

    __slots__ = ('arrays', 'drawn', 'inputs')

    def __init__(self, inputs: MapInputs) -> None:
        self.inputs = inputs
        #: ``(world points, per-caster boxes)`` of :func:`caster_arrays`, or None where there are no casters with a
        #: volume; unset until asked.
        self.arrays: Any = _UNSET
        #: What the pass makes of the casters for its depth draws; unset until asked.
        self.drawn: Any = _UNSET


class KeptShadows(NamedTuple):
    """The plan of the frame the maps were last drawn in, with what it was made from."""

    lamps: MapInputs
    casters: MapInputs
    plan: 'ShadowPlan'
    block: bytes
    layer_blocks: list[bytes]
    keys: list[tuple]


class ShadowMemory:
    """What the shadow maps of a pass hold and what they were drawn from.

    A map is a function of its light's view and projection, the casters, and the map's size: a layer whose key (made
    of those) is the one it was last drawn from is not drawn again.  A frame whose lights, casters, camera and settings
    are the ones of the frame before keeps the plan too (:attr:`last`), and fits and culls nothing.
    ``reuse`` false draws every map every frame, which a test compares the kept pictures with.  What the maps were
    drawn from is the scene's meshes, matrices and drawers, so :meth:`unshadowed` lets go of all of it after
    :attr:`IDLE_FRAMES` frames with no shadow maps.
    """

    #: Frames with no shadow maps after which the memory of the last ones is let go.
    IDLE_FRAMES = 30

    def __init__(self) -> None:
        self._idle = 0
        self.reuse = True
        self.last: Optional[KeptShadows] = None
        self.casters: Optional[CasterSet] = None
        #: The keys each depth array was drawn from, with the texture they are in: ``maps`` and ``cubes``.
        self._drawn: dict[str, tuple[Any, list[tuple]]] = {}

    def kept(self, name: str, texture: Any, keys: Sequence[tuple]) -> list[bool]:
        """For each of ``keys``, the keys of the layers of ``texture``, whether that layer holds what the key says."""
        held = self._drawn.get(name)
        if not self.reuse or held is None or held[0] is not texture:
            return [False] * len(keys)
        found = held[1]
        return [at < len(found) and found[at] == key for at, key in enumerate(keys)]

    def commit(self, name: str, texture: Any, keys: list[tuple]) -> None:
        """Record that the layers of ``texture`` hold what ``keys`` say, as a frame that drew them was submitted."""
        self._drawn[name] = (texture, keys)

    def shadowed(self) -> None:
        """Record that the frame has shadow maps."""
        self._idle = 0

    def unshadowed(self) -> None:
        """Record a frame with no shadow maps; the memory is let go once :attr:`IDLE_FRAMES` frames in a row have had
        none.
        """
        self._idle += 1
        if self._idle == self.IDLE_FRAMES + 1:
            self.forget()

    def forget(self) -> None:
        """Let go of everything held, as the maps are lost."""
        self.last = None
        self.casters = None
        self._drawn.clear()


class MapPolicy(NamedTuple):
    """Which maps a frame draws, from what the frame traces and what its maps hold.

    ``reach_only`` is true where the maps hold only what rays do not meet and every caster of theirs has a box
    (:func:`map_policy`): a light then takes a slot only where a caster is within its reach, and a map whose frustum
    holds no caster is cleared once and not drawn again (:data:`EMPTY`).  Where it is false every light that casts and
    reaches the view has its maps, drawn from all the casters, as the frame without traced shadows draws them.
    """

    reach_only: bool


def map_policy(*, traced: bool, node_casters: bool, shadows: bool = True) -> MapPolicy:
    """The policy of a frame: ``traced`` says its shadows are traced, ``node_casters`` that layer nodes (terrain,
    vegetation) cast into the maps.

    A traced frame's maps hold the shapes rays do not meet: posed figures, water, lines and points, and shapes not in
    the ray scene.  A layer node's casters have no box to test a light's reach and a frustum against, so a frame that
    has them keeps every map of every light.
    """
    return MapPolicy(reach_only=bool(shadows and traced and not node_casters))


def map_keys(plan: ShadowPlan, casters: Any, size: Any, steady: Any = None,
             moving: Optional[np.ndarray] = None) -> list[tuple]:
    """What each map of ``plan`` (its layers, then its cube faces) is drawn from: two maps with one key hold one
    picture.

    A map of the frame's ``casters`` (:class:`CasterSet`) is drawn again where the set is another object.  Where the
    frame's casters are in two parts, the ``steady`` one (an object that stays the same while the casters in it do) and
    the ``moving`` boxes (``(n, 8, 3)`` corners: every caster that is not steady), a map that sees none of the moving
    boxes is drawn from the steady part alone and is not drawn again for a figure that moves out of its frustum.  A map
    that holds nothing is :data:`EMPTY`, whatever its view.  ``size`` is the size of the frame's target.
    """
    every = [(faces, layer) for faces, layers in ((False, plan.layers), (True, plan.faces)) for layer in layers]
    drawn = [at for at, (_faces, layer) in enumerate(every) if not layer.empty]
    sees = np.zeros(len(every), dtype=bool)
    if steady is not None and moving is not None and len(moving) and drawn:
        sees[drawn] = inside_frusta(moving, [every[at][1].view for at in drawn],
                                    [every[at][1].projection for at in drawn]).any(axis=1)
    keys: list[tuple] = []
    for (faces, layer), moves in zip(every, sees, strict=True):
        resolution = plan.cube_resolution if faces else plan.resolution
        if layer.empty:
            keys.append((EMPTY, faces, resolution))
            continue
        held = casters if moves or steady is None or moving is None else steady
        home = None if layer.home is None else layer.home[0].tobytes() + layer.home[1].tobytes()
        keys.append((held, np.asarray(layer.view, dtype=np.float64).tobytes(),
                     np.asarray(layer.projection, dtype=np.float64).tobytes(), size, faces, resolution, home))
    return keys


def box_arrays(boxes: Sequence[np.ndarray]) -> Optional[tuple[np.ndarray, np.ndarray]]:
    """The :func:`caster_arrays` of casters that are given by their world boxes (each ``(n, 8, 3)`` corners): the
    corners as points, and the boxes; None where there are none.
    """
    held = [np.asarray(each, dtype=np.float64).reshape(-1, 8, 3) for each in boxes if len(each)]
    if not held:
        return None
    joined = np.concatenate(held, axis=0)
    return joined.reshape(-1, 3), joined


def boxes_in_reach(light: Any, position: Any, boxes: Any) -> np.ndarray:
    """The world ``boxes`` (``(n, 8, 3)`` corners) that ``light``, at the world ``position``, can be shadowed by.

    A point or spot light with an ``effectiveRange`` is shadowed by what the sphere of that radius touches: a caster
    farther from the light than the range blocks no light that reaches a receiver, since a receiver is no farther than
    the range itself.  A light with no range is shadowed by all of them.
    """
    ranged = getattr(light, 'effectiveRange', None)
    radius = None if ranged is None else ranged()
    corners = np.asarray(boxes, dtype=np.float64).reshape(-1, 8, 3)
    if radius is None or not len(corners):
        return corners
    low, high = corners.min(axis=1), corners.max(axis=1)
    here = np.asarray(position, dtype=np.float64)
    gap = np.maximum(low - here, 0.0) + np.maximum(here - high, 0.0)
    return np.asarray(corners[np.einsum('ij,ij->i', gap, gap) <= float(radius) * float(radius)])


def light_reaches_casters(light: Any, position: Any, boxes: Any) -> bool:
    """Whether any of the world ``boxes`` can shadow what ``light``, at the world ``position``, lights
    (:func:`boxes_in_reach`).
    """
    return bool(len(boxes_in_reach(light, position, boxes)))


def unshadowed() -> ShadowPlan:
    """A plan with no maps."""
    return ShadowPlan()


def caster_records(shapes: Sequence[tuple[Any, Any]], mode: Any) -> list[tuple]:
    """``(None, None, world transform, bounding volume, path, shape)`` for each shape that casts a shadow.

    The records are the shape the GL pass's caster pool has, which
    :func:`~OpenGLContext.passes.shadowmath.caster_geometry_batch` reads.
    """
    records = []
    for shape, path in shapes:
        if shadowmath.casts_shadow(shape):
            volume = shape.boundingVolume(mode)
            reach = statetable.wave_reach(getattr(shape, 'geometry', None))
            records.append((None, None, np.asarray(path.transformMatrix(), dtype='d'),
                            _Raised(volume, reach) if reach else points_of(shape, volume), path, shape))
    return records


def _held(value: Any) -> Callable[[], Any]:
    """A call that answers ``value`` while it is alive: a weak reference, or for a tuple or list, which has none, the
    value.
    """
    try:
        return weakref.ref(value)
    except TypeError:
        return lambda: value


class _Points:
    """A bounding volume's points as the caster arrays read them, made once for the volume and the array its points
    were.
    """

    __slots__ = ('points', 'source', 'volume', '__weakref__')

    def __init__(self, volume: Any, source: Any) -> None:
        # Neither is held: a volume that is let go ends what its node cached of it, which happens when the volume is
        # another's.
        self.volume = _held(volume)
        self.source = _held(source)
        self.points = shadowmath.caster_local_points(volume)

    def getPoints(self) -> Optional[np.ndarray]:
        """The points of the volume, as double precision rows."""
        return self.points


_POINTS: 'weakref.WeakKeyDictionary[Any, _Points]' = weakref.WeakKeyDictionary()


def points_of(owner: Any, volume: Any) -> Any:
    """``volume``, the bounding volume of ``owner``, as something the caster arrays read the points of at the cost of a
    lookup.

    The points are converted to double precision where ``volume`` is another object than the one they were made from, or
    its points are another array: a volume whose size changes makes a new array.
    """
    try:
        source = volume.getPoints()
    except UnboundedObject:  # an unbounded volume contributes no points, as in caster_local_points
        return volume
    held = _POINTS.get(owner)
    if held is None or held.volume() is not volume or held.source() is not source:
        held = _POINTS[owner] = _Points(volume, source)
    return held


class _Raised:
    """The bounding volume of water: the sheet's, with the height the wave moves it to above and below, so that the
    shadow maps are fitted to the crests.
    """

    def __init__(self, volume: Any, reach: float) -> None:
        self.volume = volume
        self.reach = reach

    def getPoints(self) -> Optional[np.ndarray]:
        points = self.volume.getPoints()
        if points is None or not len(points):
            return None
        return statetable.raised(np.asarray(points, dtype=np.float64).reshape(-1, 4), self.reach)


def inside_frustum(corners: Any, view: Any, projection: Any) -> np.ndarray:
    """Which of the ``(n, 8, 3)`` world-space boxes (their corners) are in view of a ``view`` and ``projection``.

    Both are row-vector matrices, as :class:`ShadowLayer` holds them.  A box is out when all its corners
    are beyond the same side of the frustum (left, right, below or above, and behind the eye for a perspective
    one); the near and far planes are not tested, since a shadow map's depth range is fitted to its casters.
    A box that straddles the frustum, or is outside it with no one side that holds every corner, is kept.
    """
    return np.asarray(inside_frusta(corners, [view], [projection])[0])


#: Takes clip-space ``(x, y, z, w)`` to the five margins by which a corner is inside a frustum: ``w + x``, ``w - x``,
#: ``w + y``, ``w - y`` and ``w``.
_MARGINS = np.array([[1, -1, 0, 0, 0], [0, 0, 1, -1, 0], [0, 0, 0, 0, 0], [1, 1, 1, 1, 1]], dtype=np.float64)


def inside_frusta(corners: Any, views: Sequence[Any], projections: Sequence[Any]) -> np.ndarray:
    """:func:`inside_frustum` for each of several maps at once: an ``(m, n)`` array, a row for each ``view`` and
    ``projection`` pair.

    A box is out of a side when the greatest margin of its corners is negative, so each map is one product of the
    corners with its matrix and one maximum over them; the maximum is taken as eight element-wise ones, one for each
    corner of every box, which a reduction over the corner axis of the whole array is several times slower than.
    """
    boxes = np.asarray(corners, dtype=np.float64).reshape(-1, 8, 3)
    count = len(views)
    matrices = np.stack([np.asarray(view, dtype=np.float64) @ np.asarray(projection, dtype=np.float64) @ _MARGINS
                         for view, projection in zip(views, projections, strict=True)]).reshape(count, 4, 5)
    linear = np.transpose(matrices[:, :3, :], (1, 0, 2)).reshape(3, count * 5)
    margins = boxes[:, 0, :] @ linear
    for corner in range(1, 8):
        np.maximum(margins, boxes[:, corner, :] @ linear, out=margins)
    margins = (margins + matrices[:, 3, :].reshape(count * 5)).reshape(-1, count, 5)
    out = (margins[..., :4] < 0.0).any(axis=2) | (margins[..., 4] <= 0.0)
    return np.asarray(~out.T)


def _casts(light: Any) -> bool:
    return bool(getattr(light, 'shadows', True))


def light_reaches_view(light: Any, position: Any, planes: Any) -> bool:
    """Whether ``light``, at the world ``position``, can light anything inside the view whose frustum has ``planes``.

    A light with an ``effectiveRange`` (a point or spot light that attenuates) reaches the view where the sphere of
    that radius about it touches the frustum.  A light with no range, or no frustum to test against
    (``planes`` None), reaches it.
    """
    if planes is None:
        return True
    ranged = getattr(light, 'effectiveRange', None)
    radius = None if ranged is None else ranged()
    if radius is None:
        return True
    return shadowmath.sphere_reaches_frustum(position, radius, planes)


class CasterRows:
    """The world points and the box of each caster, kept for as long as its place and its bounding volume are the ones
    they were made from.

    A caster is a record of :func:`caster_records`, whose last item is the node or entry it belongs to.  The rows of the
    casters that were there for the last frame are answered as they were, and :meth:`batch` works out only the others,
    so a frame that takes a few casters in makes a few rows and not one for each caster of the scene.  A place is the
    record's matrix, which is another object where the caster moved, and a volume is the object the record names.
     :attr:`made` counts the rows worked out.
    """

    #: How many rows an owner keeps: a node drawn at several paths has a row for each place.
    PER_OWNER = 4

    def __init__(self) -> None:
        self._rows: weakref.WeakKeyDictionary[Any, list[tuple[Any, Any, np.ndarray, np.ndarray]]] = (
            weakref.WeakKeyDictionary()
        )
        self.made = 0

    def batch(self, records: Sequence[tuple]) -> list[Optional[tuple[np.ndarray, np.ndarray]]]:
        """:func:`~OpenGLContext.passes.shadowmath.caster_geometry_batch` of ``records``, working out the rows that are
        not held.
        """
        found: list[Optional[tuple[np.ndarray, np.ndarray]]] = [None] * len(records)
        missing: list[int] = []
        rows = self._rows
        for index, record in enumerate(records):
            owner = record[5]
            held = None if owner is None else rows.get(owner)
            if held is not None:
                for place, volume, points, corners in held:
                    if place is record[2] and volume is record[3]:
                        found[index] = (points, corners)
                        break
                else:
                    missing.append(index)
            else:
                missing.append(index)
        if missing:
            worked = shadowmath.caster_geometry_batch([records[index] for index in missing])
            self.made += len(missing)
            for index, answer in zip(missing, worked, strict=True):
                if answer is None:
                    continue
                found[index] = answer
                owner = records[index][5]
                if owner is None:
                    continue
                points, corners = np.array(answer[0]), np.array(answer[1])
                kept = [each for each in rows.get(owner, ()) if each[0] is not records[index][2]]
                rows[owner] = [(records[index][2], records[index][3], points, corners), *kept[:self.PER_OWNER - 1]]
        return found


def caster_arrays(casters: Sequence[tuple], bounded: Sequence[np.ndarray] = (), rows: Optional[CasterRows] = None
                  ) -> Optional[tuple[np.ndarray, np.ndarray]]:
    """The world points of ``casters`` (:func:`caster_records`) and of the boxes in ``bounded``, ``(n, 3)``, and the box
    of each caster, ``(k, 8, 3)``; None where none has a volume.

    ``rows`` keeps the rows of casters that stand where they stood (:class:`CasterRows`).
    """
    if not len(casters):
        found: list[Optional[tuple[np.ndarray, np.ndarray]]] = []
    elif rows is None:
        found = shadowmath.caster_geometry_batch(list(casters))
    else:
        found = rows.batch(casters)
    points = [each[0] for each in found if each is not None]
    corners = [np.asarray(each[1], dtype='d').reshape(-1, 8, 3) for each in found if each is not None]
    for crowd in bounded:
        if len(crowd):
            boxes = np.asarray(crowd, dtype='d').reshape(-1, 8, 3)
            points.append(boxes.reshape(-1, 3))
            corners.append(boxes)
    if not points:
        return None
    return np.concatenate(points, axis=0), np.concatenate(corners, axis=0)


def entry_arrays(entries: Sequence[Any]) -> Optional[tuple[np.ndarray, np.ndarray]]:
    """:func:`caster_arrays` of the static store's ``entries``: each one's world points and box, from the volume of its
    static and its ``world``.

    The points of a static's volume are made double precision once and kept on the static (``caster_points``), and the
    entries whose volumes have as many points are placed together, so the cost of a call in Python is a few array
    operations and one attribute read for each entry.  The arrays hold the entries grouped by the number of their
    volume's points, as :func:`~OpenGLContext.passes.shadowmath.caster_geometry_batch` makes them.
    """
    groups: dict[int, list[tuple[np.ndarray, Any]]] = {}
    for entry in entries:
        static = entry.static
        points = static.caster_points
        if points is None:
            found = shadowmath.caster_local_points(static.volume)
            points = static.caster_points = False if found is None else found
        if points is not False:
            groups.setdefault(len(points), []).append((points, entry.world))
    if not groups:
        return None
    world_points = []
    boxes = []
    for members in groups.values():
        world, corners = shadowmath.world_bounds(np.stack([points for points, _world in members]),
                                                 np.stack([np.asarray(world, dtype='d') for _points, world in members]))
        world_points.append(world.reshape(-1, 3))
        boxes.append(np.asarray(corners, dtype='d').reshape(-1, 8, 3))
    return np.concatenate(world_points, axis=0), np.concatenate(boxes, axis=0)


def join_arrays(*parts: Optional[tuple[np.ndarray, np.ndarray]]) -> Optional[tuple[np.ndarray, np.ndarray]]:
    """The :func:`caster_arrays` of several sets of casters as one: their points and boxes end to end; None where none
    has a volume.
    """
    held = [each for each in parts if each is not None]
    if not held:
        return None
    if len(held) == 1:
        return held[0]
    return np.concatenate([each[0] for each in held], axis=0), np.concatenate([each[1] for each in held], axis=0)


def plan_shadows(lamps: Sequence[tuple[Any, Any, Any]], casters: Sequence[tuple],
                 camera_view: np.ndarray, camera_projection: np.ndarray,
                 resolution: int = DEFAULT_RESOLUTION, cascades: int = 1, soft: bool = False,
                 distance: float = 0.0, view_planes: Any = None, bounded: Sequence[np.ndarray] = (),
                 arrays: Any = _UNSET, needed: Optional[np.ndarray] = None, previous: Optional[ShadowPlan] = None,
                 candidates: Optional[Sequence[int]] = None,
                 around: Optional[tuple[np.ndarray, float]] = None) -> ShadowPlan:
    """The maps of a frame: ``lamps`` are ``(node, path, matrix)`` as :func:`~framescene.light_records` takes them.

    ``casters`` are :func:`caster_records`, and ``bounded`` the world-space boxes (``(n, 8, 3)`` corners, one array for
    each crowd) of casters that have no record.  ``cascades`` is how many a directional light has and ``distance`` how
    far from the camera its shadows are made (0 for as far as the farthest caster).  Spot and directional lights whose
    ``shadows`` field is set are given maps, up to :data:`MAX_SHADOW_LIGHTS`, in the lights' own order; there are none
    where no caster has a bounding volume.  ``view_planes`` may be a function that makes the planes, which is called
    once and only where a spot or point light is among the lamps.  A point light, and a spot wider than one perspective
    map, have a cube.  A spot or point light whose range does not reach into the view, the planes of whose frustum are
    ``view_planes``, is given none (:func:`light_reaches_view`), so that a light which can light nothing in view does
    not take one of the :data:`MAX_SHADOW_LIGHTS` slots.

    ``needed`` are the world boxes (``(n, 8, 3)`` corners) of the casters the maps must hold, where those are fewer than
    everything that casts (a frame whose shadows are traced: :func:`map_policy`).  A point or spot light is shadowed by
    the ones within its range (:func:`boxes_in_reach`), and its planes are fitted to those.  A light that has none, and
    one none of whose maps has one in its frustum, takes no slot, so that the next light that casts has it; a map of a
    light that has others sets :attr:`ShadowLayer.empty` where its frustum holds none.  A light's planes are snapped to
    steps (:func:`snap_planes`) where ``needed`` is given, and kept as they were in ``previous``, the plan of the frame
    before, while they enclose its casters.

    ``candidates`` are the positions in ``lamps`` of the lights whose ``shadows`` is set, for a caller that knows them;
    the others are not asked.

    ``around`` is ``(middle, radius)`` for the maps that captures read, taken from points within ``radius`` of
    ``middle``: a directional light's cascades are then cubes about it
    (:func:`~OpenGLContext.passes.shadowmath.capture_depth_range`) and ``camera_projection`` is not read.
    """
    plan = ShadowPlan(resolution=resolution, soft=soft,
                      cube_resolution=max(shadowmath.SHADOW_MIN_RESOLUTION, resolution // 2))
    if arrays is _UNSET:
        arrays = caster_arrays(casters, bounded)
    if arrays is None:
        return plan
    occluders, casting = arrays
    if around is None:
        plan.fitted_view = np.array(camera_view, dtype='d')
    planes_of = view_planes if callable(view_planes) else None
    planes_held: list[Any] = []
    camera_view = np.asarray(camera_view, dtype='d')
    before_slots = {} if previous is None else {(slot.light_index, slot.kind): slot for slot in previous.slots
                                                if slot.far > 0.0}
    before_planes = {key: (slot.near, slot.far) for key, slot in before_slots.items()}
    for index in range(len(lamps)) if candidates is None else candidates:
        if len(plan.slots) >= MAX_SHADOW_LIGHTS:
            break
        node, path, _matrix = lamps[index]
        if candidates is None and not _casts(node):
            continue
        tmatrix = np.asarray(path.transformMatrix(), dtype='d')
        intensity = shadowmath.shadow_intensity(node)
        before = (len(plan.slots), len(plan.layers), len(plan.faces))
        boxes, fitted = casting if needed is None else needed, occluders
        if isinstance(node, (light_module.SpotLight, light_module.PointLight)):
            if planes_of is not None and not planes_held:
                planes_held.append(planes_of())
            at = shadowmath.world_point(node.location, tmatrix)
            if not light_reaches_view(node, at, planes_held[0] if planes_held else view_planes):
                continue
            if needed is not None:
                boxes = boxes_in_reach(node, at, needed)
                if not len(boxes):
                    continue
                fitted = boxes.reshape(-1, 3)
        if isinstance(node, light_module.SpotLight):
            cutoff = float(getattr(node, 'cutOffAngle', 0.785))
            position = shadowmath.world_point(node.location, tmatrix)
            if 2.0 * cutoff * shadowmath.SPOT_FOV_MARGIN > light_module.SPOT_PERSPECTIVE_LIMIT:
                _cube(plan, node, index, position, intensity, fitted, needed is not None,
                      before_planes.get((index, KIND_POINT)), previous)
            else:
                direction = shadowmath.world_dir(node.direction, tmatrix)
                if direction is None:
                    continue
                near = far = 0.0
                if needed is None:
                    view, projection = shadowmath.fitted_spot_view_projection(position, direction, cutoff, fitted)
                else:
                    view = shadowmath.look_at_matrix(position, direction)
                    near, far = snap_planes(*shadowmath.near_far_from_points(view, fitted),
                                            before_planes.get((index, KIND_SPOT)))
                    projection = shadowmath.spot_light_view_projection(position, direction, cutoff, near, far)[1]
                slot = ShadowSlot(KIND_SPOT, index, intensity, len(plan.layers), near=near, far=far)
                plan.layers.append(ShadowLayer(
                    len(plan.slots), 0, view, projection,
                    shadowmath.depth_bias_terms(projection, shadowmath.light_depth_bias(node), resolution)))
                plan.slots.append(slot)
        elif isinstance(node, light_module.DirectionalLight):
            direction = shadowmath.world_dir(node.direction, tmatrix)
            if direction is None:
                continue
            _directional(plan, node, index, direction, intensity, camera_view,
                         np.asarray(camera_projection, dtype='d'), occluders, boxes, cascades, distance, around)
        elif isinstance(node, light_module.PointLight):
            _cube(plan, node, index, shadowmath.world_point(node.location, tmatrix), intensity, fitted,
                  needed is not None,
                  before_planes.get((index, KIND_POINT)), previous)
        if needed is not None:
            _drop_empty(plan, before, boxes)
    return plan


#: How far before a facing lamp its shadow is drawn from, as a share of its source's radius.
SHADOW_STANDOFF = glowlights.SHADOW_STANDOFF

#: How near two boxes or places are, in world units, for one to be the other's.
SAME_PLACE = 1.0e-4


@dataclass
class LampShadows:
    """The lamps of glowing shapes that a shadow map may be made for, brightest first: what each is drawn from and what
    it leaves out.
    """

    #: Where each lamp is in the world, ``(n, 3)``, and the way it faces (zeros for one that lights every way).
    position: np.ndarray
    facing: np.ndarray
    #: The radius of each lamp's source and how far it reaches, in world units.
    source: np.ndarray
    reach: np.ndarray
    #: The world matrix of each lamp's shape, ``(n, 4, 4)``, and the corners of that shape's box, ``(n, 8, 3)``.
    world: np.ndarray
    corners: np.ndarray

    def __len__(self) -> int:
        return len(self.position)

    def key(self, at: int) -> bytes:
        """What finds lamp ``at`` among the lamps of another view: where it is and the way it faces."""
        return np.concatenate([self.position[at], self.facing[at]]).astype(np.float64).tobytes()


def lamp_shadows(emitters: Any) -> Optional[LampShadows]:
    """The lamps of ``emitters`` (:class:`~OpenGLContext.passes.device.emitterlights.Emitters`, brightest first) that
    are each one shape's; None where there are none.
    """
    if emitters is None or emitters.home is None:
        return None
    world, box = emitters.homes()
    chosen = np.flatnonzero(~np.isnan(world[:, 3, 3]))
    if not len(chosen):
        return None
    signs = np.array([[x, y, z] for x in (-1.0, 1.0) for y in (-1.0, 1.0) for z in (-1.0, 1.0)])
    local = box[chosen, None, :3] + signs[None] * box[chosen, None, 3:]
    return LampShadows(emitters.position[chosen], emitters.facings()[chosen], emitters.source[chosen],
                       emitters.reaches()[chosen],
                       world[chosen], framescene.world_corners(local, world[chosen]))


def plan_lamps(plan: ShadowPlan, lamps: LampShadows, boxes: np.ndarray, view_planes: Any = None) -> None:
    """Give the lamps of glowing shapes the cubes the frame's lights have left, the brightest first.

    ``boxes`` are the world boxes of the casters (``(n, 8, 3)`` corners) and ``view_planes`` the planes of the view's
    frustum, or None for maps read from anywhere.  A lamp takes none where its reach is out of view, or where no caster
    but its own shape is within its reach.
    """
    casters = np.asarray(boxes, dtype=np.float64).reshape(-1, 8, 3)
    low, high = casters.min(axis=1), casters.max(axis=1)
    bias_texels = shadowmath.SHADOW_DEPTH_BIAS
    in_view = np.arange(len(lamps))
    if view_planes is not None:
        # shadowmath.sphere_reaches_frustum of every lamp at once.
        planes = np.asarray(view_planes, dtype=np.float64)
        in_view = np.flatnonzero(np.all(lamps.position @ planes[:, :3].T + planes[:, 3] >= -lamps.reach[:, None],
                                        axis=1))
    for at in in_view.tolist():
        if len(plan.slots) >= MAX_SHADOW_LIGHTS:
            break
        position = lamps.position[at]
        radius = float(lamps.reach[at])
        facing = lamps.facing[at]
        if facing.any():
            # A panel stands behind the frame and glazing bars of its window, so its shadow is drawn from a point before
            # it.
            position = position + SHADOW_STANDOFF * lamps.source[at] * facing
        gap = np.maximum(low - position, 0.0) + np.maximum(position - high, 0.0)
        within = np.einsum('ij,ij->i', gap, gap) <= radius * radius
        home = (lamps.world[at], lamps.corners[at])
        within &= ~(np.all(np.isclose(low, home[1].min(axis=0), rtol=0.0, atol=SAME_PLACE), axis=1)
                    & np.all(np.isclose(high, home[1].max(axis=0), rtol=0.0, atol=SAME_PLACE), axis=1))
        if not within.any():
            continue
        near = shadowmath.cube_near(position, low[within], high[within])
        far = max(near + 0.1, math.sqrt(float(np.einsum('ij,ij->i', casters[within].reshape(-1, 3) - position,
                                                          casters[within].reshape(-1, 3) - position).max())) * 1.1)
        projection = shadowmath.cube_projection(near, far)
        bias = shadowmath.depth_bias_terms(projection, bias_texels, plan.cube_resolution)
        here = (float(position[0]), float(position[1]), float(position[2]))
        before = (len(plan.slots), len(plan.layers), len(plan.faces))
        plan.slots.append(ShadowSlot(KIND_POINT, NO_LIGHT, 1.0, plan.cubes, position=here, near=near, far=far,
                                     bias=bias,
                                     lamp=lamps.key(at), source=float(lamps.source[at])))
        plan.faces.extend(ShadowLayer(before[0], face, shadowmath.cube_face_view(position, face), projection, bias,
                                      home=home)
                          for face in range(CUBE_FACES))
        _drop_empty(plan, before, casters[within])


def _drop_empty(plan: ShadowPlan, before: tuple[int, int, int], needed: np.ndarray) -> None:
    """Mark the maps a light added since ``before`` (its slots, layers and faces) whose frustum holds none of the boxes
    ``needed``, and take the light back out where every one is.
    """
    added = plan.layers[before[1]:] + plan.faces[before[2]:]
    if added:
        seen = inside_frusta(needed, [layer.view for layer in added], [layer.projection for layer in added]).any(axis=1)
        for layer, sees in zip(added, seen, strict=True):
            layer.empty = not bool(sees)
    if added and all(layer.empty for layer in added):
        del plan.slots[before[0]:], plan.layers[before[1]:], plan.faces[before[2]:]


#: The steps in an octave of the sizes the planes of a traced frame's maps are snapped to.
SNAP_STEPS = 4


def snap_planes(near: float, far: float, held: Optional[tuple[float, float]] = None) -> tuple[float, float]:
    """``near`` and ``far`` moved out to the next of :data:`SNAP_STEPS` steps an octave, or ``held`` where those planes
    enclose them and waste no more than two steps.

    The depth range of a map is fitted to its casters, and a figure walking changes the nearest and the farthest
    distance a little in every frame, which would make every map of the light that holds it another picture.  The planes
    a light had are kept while the casters stay between them.
    """
    scale = float(SNAP_STEPS)
    snapped = (2.0 ** (math.floor(math.log2(max(near, 1e-6)) * scale) / scale),
               2.0 ** (math.ceil(math.log2(max(far, 1e-6)) * scale) / scale))
    if held is not None:
        waste = 2.0 ** (2.0 / scale)
        if held[0] <= near <= held[0] * waste and far <= held[1] <= far * waste:
            return held
    return snapped


def _cube(plan: ShadowPlan, node: Any, index: int, position: np.ndarray, intensity: float,
          occluders: np.ndarray, snap: bool = False, held: Optional[tuple[float, float]] = None,
          previous: Optional[ShadowPlan] = None) -> None:
    """Give ``node``, at ``position``, a cube: the planes fitted to the casters' distances, as the GL pass fits them;
    ``snap`` moves them to :func:`snap_planes`'s steps.

    The views of the faces of the cube the ``previous`` plan had for the light are the views of this one where the light
    has not moved.
    """
    between = occluders - position
    squared = np.einsum('ij,ij->i', between, between)
    boxes = occluders.reshape(-1, 8, 3)      # the casters' boxes, a corner a row
    near = shadowmath.cube_near(position, boxes.min(axis=1), boxes.max(axis=1))
    far = max(near + 0.1, math.sqrt(float(squared.max())) * 1.1)
    if snap:
        near, far = snap_planes(near, far, held)
    here = (float(position[0]), float(position[1]), float(position[2]))
    projection = shadowmath.cube_projection(near, far)
    bias = shadowmath.depth_bias_terms(projection, shadowmath.light_depth_bias(node), plan.cube_resolution)
    views = None
    if previous is not None:
        for old in previous.slots:
            if old.kind == KIND_POINT and old.light_index == index and old.position == here:
                views = [
                    face.view
                    for face in previous.faces[old.first_layer * CUBE_FACES : (old.first_layer + 1) * CUBE_FACES]
                ]
                break
    if views is None or len(views) != CUBE_FACES:
        views = [shadowmath.cube_face_view(position, face) for face in range(CUBE_FACES)]
    plan.slots.append(ShadowSlot(KIND_POINT, index, intensity, plan.cubes, position=here, near=near, far=far,
                                 bias=bias))
    plan.faces.extend(ShadowLayer(len(plan.slots) - 1, face, view, projection, bias) for face, view in enumerate(views))


def _directional(plan: ShadowPlan, node: Any, index: int, direction: np.ndarray, intensity: float,
                 camera_view: np.ndarray, camera_projection: np.ndarray, occluders: np.ndarray,
                 boxes: np.ndarray, cascades: int, distance: float,
                 around: Optional[tuple[np.ndarray, float]] = None) -> None:
    near, far = (shadowmath.scene_depth_range(camera_view, occluders) if around is None
                 else shadowmath.capture_depth_range(occluders, *around))
    fade = shadowmath.shadow_fade(distance)
    if fade is not None:
        far = max(near + 1.0, min(far, distance))
    count = max(1, min(int(cascades), MAX_CASCADES))
    splits = shadowmath.cascade_splits(near, far, count)
    slot = ShadowSlot(KIND_DIRECTIONAL, index, intensity, len(plan.layers), count, splits, fade)
    previous = near
    for cascade, end in enumerate(splits):
        corners = around[0] + end * shadowmath.CUBE_CORNERS if around is not None else shadowmath.frustum_corners_world(
            camera_view, camera_projection,
            shadowmath.depth01(camera_projection, previous), shadowmath.depth01(camera_projection, end))
        view, projection = shadowmath.directional_cascade(
            direction, corners, texel_snap=plan.resolution, caster_bounds=boxes)
        plan.layers.append(ShadowLayer(
            len(plan.slots), cascade, view, projection,
            shadowmath.depth_bias_terms(projection, shadowmath.light_depth_bias(node), plan.resolution)))
        previous = end
    plan.slots.append(slot)


def holds_maps(block: bytes) -> bool:
    """Whether the ``Shadows`` block ``block`` (:func:`pack_shadows`, or zeros) names any light's shadow map."""
    return bool(np.frombuffer(block, np.float32, 1)[0] > 0.5)


def pack_shadows(plan: ShadowPlan, camera_view: np.ndarray, normal_offset: float = NORMAL_OFFSET,
                 lamp_index: Optional[Callable[[bytes], Optional[int]]] = None) -> bytes:
    """The ``Shadows`` block for ``plan`` seen from the camera ``camera_view``.

    Each layer's matrix takes an eye-space position to the light's clip space, as the GL pass's ``shadowMatrix`` does.
     Rows: ``params`` (slots, normal offset, texel size, soft), then for each slot its light index, kind, intensity and
    cascade count, its fade range, first layer (the cube of a point light) and 1 where ``camera_view`` is not the view
    the cascades were fitted to (the shader then takes the first cascade whose map holds a point, as desktop GL does),
    and its splits; then each layer's matrix and its bias terms, then each cube's centre and near plane, its far plane
    and bias terms, and the radius of its light's source and the reads across it. ``lamp_index`` gives the light a
    lamp's slot is for in the view's light buffer, None where the view has not got it.
    """
    camera_view = np.asarray(camera_view, dtype='d')
    params = np.array([[len(plan.slots), normal_offset, 1.0 / max(1, plan.resolution),
                        1.0 if plan.soft else 0.0]], dtype=np.float32)
    info = np.zeros((MAX_SHADOW_LIGHTS, 4), dtype=np.float32)
    fades = np.zeros((MAX_SHADOW_LIGHTS, 4), dtype=np.float32)
    splits = np.zeros((MAX_SHADOW_LIGHTS, 4), dtype=np.float32)
    by_fit = plan.fitted_view is None or not np.allclose(plan.fitted_view, camera_view, atol=1e-6)
    for at, slot in enumerate(plan.slots):
        index: Optional[int] = slot.light_index
        if slot.lamp is not None:
            index = None if lamp_index is None else lamp_index(slot.lamp)
        info[at] = (NO_LIGHT if index is None else index, slot.kind, slot.intensity, slot.cascades)
        start, end = slot.fade if slot.fade is not None else (0.0, 0.0)
        fades[at] = (start, end, slot.first_layer, float(by_fit))
        splits[at, :len(slot.splits)] = slot.splits
    matrices = bytearray(64 * MAX_LAYERS)
    biases = np.zeros((MAX_LAYERS, 4), dtype=np.float32)
    camera_inverse = np.linalg.inv(camera_view) if plan.layers else None
    for at, layer in enumerate(plan.layers):
        eye_to_clip = shadowmath.shadow_matrix_eye(camera_view, layer.view, layer.projection, camera_inverse)
        matrices[64 * at:64 * (at + 1)] = framescene.matrix_bytes(eye_to_clip)
        biases[at, :3] = layer.bias
    cubes = np.zeros((3 * MAX_SHADOW_LIGHTS, 4), dtype=np.float32)
    for slot in plan.slots:
        if slot.kind == KIND_POINT:
            cubes[slot.first_layer] = (*slot.position, slot.near)
            cubes[MAX_SHADOW_LIGHTS + slot.first_layer] = (slot.far, *slot.bias)
            cubes[2 * MAX_SHADOW_LIGHTS + slot.first_layer] = (slot.source, plan.source_reads, 0.0, 0.0)
    block = (params.tobytes() + info.tobytes() + fades.tobytes() + splits.tobytes() + bytes(matrices)
             + biases.tobytes() + cubes.tobytes())
    assert len(block) == SHADOWS_BYTES, (len(block), SHADOWS_BYTES)
    return block
