"""The shadow maps of a WebGPU frame: which lights make them, where each is drawn from, and the block the shader reads

A spot light is one perspective map and a directional light is a stack of
cascades fitted to the camera's view, both drawn from the matrices of
:mod:`OpenGLContext.passes.shadowmath` that the GL pass uses, with the same
bias in shadow texels.  :func:`plan_shadows` works out each map's view and
projection and :func:`pack_shadows` writes the ``Shadows`` block of
``shaders/pbr_lit.wgsl``.  Nothing here touches a device.

A point light, and a spot whose cone is too wide for one perspective map, are
shadowed by a cube map, as on GL: six faces from the light's position under a
90 degree perspective, drawn at half the resolution of the other maps.  The faces
are layers of a texture of cubes, indexed by the order of the cube lights.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np

from OpenGLContext.passes import shadowmath, webgpuscene, webgpustate
from OpenGLContext.scenegraph import light as light_module

__all__ = [
    'DEFAULT_CASCADES', 'DEFAULT_RESOLUTION', 'KIND_DIRECTIONAL', 'KIND_POINT', 'KIND_SPOT', 'MAX_CASCADES',
    'MAX_SHADOW_LIGHTS', 'NORMAL_OFFSET', 'SHADOWS_BYTES', 'ShadowLayer', 'ShadowPlan', 'ShadowSlot',
    'caster_records', 'inside_frustum', 'light_reaches_view', 'pack_shadows', 'plan_shadows', 'unshadowed',
]

#: Lights that cast shadows in one frame, and the cascades of a directional one.
MAX_SHADOW_LIGHTS = 4
MAX_CASCADES = 4

#: Cascades a directional light has where none are asked for; GL adapts the count to the frame rate.
DEFAULT_CASCADES = 2

#: The side of a shadow map in texels, as the GL pass's default.
DEFAULT_RESOLUTION = 2048

#: How far a receiver is moved along its normal before it is looked up, in world units.
NORMAL_OFFSET = 0.02

#: The layers of the depth array: a slot's cascades in turn.
MAX_LAYERS = MAX_SHADOW_LIGHTS * MAX_CASCADES

#: Size of the ``Shadows`` block: a row of parameters, per-slot rows, a matrix and a bias row per layer, and
#: two rows (the position and near plane, the far plane and bias) per cube.
SHADOWS_BYTES = 16 + 16 * MAX_SHADOW_LIGHTS * 3 + 64 * MAX_LAYERS + 16 * MAX_LAYERS + 32 * MAX_SHADOW_LIGHTS

KIND_SPOT = 0
KIND_DIRECTIONAL = 1
KIND_POINT = 2

#: The faces of a cube, in the order of a cube map's layers.
CUBE_FACES = 6


@dataclass
class ShadowLayer:
    """One map: the light's view and projection (as the GL pass has them), and its bias."""

    slot: int
    cascade: int
    view: np.ndarray
    projection: np.ndarray
    #: ``shadowmath.depth_bias_terms``: scale, reference and constant.
    bias: tuple[float, float, float]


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
    @property
    def cubes(self) -> int:
        """How many point lights have a cube."""
        return len(self.faces) // CUBE_FACES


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
            reach = webgpustate.wave_reach(getattr(shape, 'geometry', None))
            records.append((None, None, np.asarray(path.transformMatrix(), dtype='d'),
                            _Raised(volume, reach) if reach else volume, path, shape))
    return records


class _Raised:
    """The bounding volume of water: the sheet's, with the height the wave moves it to above and below, so that the shadow maps are fitted to the crests."""

    def __init__(self, volume: Any, reach: float) -> None:
        self.volume = volume
        self.reach = reach

    def getPoints(self) -> Optional[np.ndarray]:
        points = self.volume.getPoints()
        if points is None or not len(points):
            return None
        return webgpustate.raised(np.asarray(points, dtype=np.float64).reshape(-1, 4), self.reach)


def inside_frustum(corners: Any, view: Any, projection: Any) -> np.ndarray:
    """Which of the ``(n, 8, 3)`` world-space boxes (their corners) are in view of a ``view`` and ``projection``.

    Both are row-vector matrices, as :class:`ShadowLayer` holds them.  A box is out when all its corners
    are beyond the same side of the frustum (left, right, below or above, and behind the eye for a perspective
    one); the near and far planes are not tested, since a shadow map's depth range is fitted to its casters.
    A box that straddles the frustum, or is outside it with no one side that holds every corner, is kept.
    """
    boxes = np.asarray(corners, dtype=np.float64).reshape(-1, 8, 3)
    homogeneous = np.concatenate([boxes, np.ones((len(boxes), 8, 1))], axis=2)
    clip = homogeneous @ (np.asarray(view, dtype=np.float64) @ np.asarray(projection, dtype=np.float64))
    x, y, w = clip[..., 0], clip[..., 1], clip[..., 3]
    out = (np.all(x < -w, axis=1) | np.all(x > w, axis=1) | np.all(y < -w, axis=1) | np.all(y > w, axis=1)
           | np.all(w <= 0.0, axis=1))
    return np.asarray(~out)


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
    try:
        radius = None if ranged is None else ranged()
    except Exception:  # noqa: BLE001 a light that cannot say how far it reaches is kept
        radius = None
    if radius is None:
        return True
    return shadowmath.sphere_reaches_frustum(position, radius, planes)


def plan_shadows(lamps: Sequence[tuple[Any, Any, Any]], casters: Sequence[tuple],
                 camera_view: np.ndarray, camera_projection: np.ndarray,
                 resolution: int = DEFAULT_RESOLUTION, cascades: int = 1, soft: bool = False,
                 distance: float = 0.0, view_planes: Any = None, bounded: Sequence[np.ndarray] = ()) -> ShadowPlan:
    """The maps of a frame: ``lamps`` are ``(node, path, matrix)`` as :func:`~webgpuscene.light_records` takes them.

    ``casters`` are :func:`caster_records`, and ``bounded`` the world-space boxes (``(n, 8, 3)`` corners, one array for each
    crowd) of casters that have no record.  ``cascades`` is how many a
    directional light has and ``distance`` how far from the camera its shadows
    are made (0 for as far as the farthest caster).  Spot and directional lights
    whose ``shadows`` field is set are given maps, up to
    :data:`MAX_SHADOW_LIGHTS`, in the lights' own order; there are none where no
    caster has a bounding volume.  A point light, and a spot wider than one
    perspective map, have a cube.  A spot or point light whose range does not reach into the view, the planes
    of whose frustum are ``view_planes``, is given none (:func:`light_reaches_view`), so that a light which can
    light nothing in view does not take one of the :data:`MAX_SHADOW_LIGHTS` slots.
    """
    plan = ShadowPlan(resolution=resolution, soft=soft,
                      cube_resolution=max(shadowmath.SHADOW_MIN_RESOLUTION, resolution // 2))
    found = shadowmath.caster_geometry_batch(list(casters))
    points = [each[0] for each in found if each is not None]
    corners = [each[1] for each in found if each is not None]
    for crowd in bounded:
        if len(crowd):
            points.extend(np.asarray(crowd, dtype='d'))
            corners.extend(np.asarray(crowd, dtype='d'))
    if not points:
        return plan
    boxes = np.asarray(corners, dtype='d')
    occluders = np.concatenate(points, axis=0)
    camera_view = np.asarray(camera_view, dtype='d')
    for index, (node, path, _matrix) in enumerate(lamps):
        if len(plan.slots) >= MAX_SHADOW_LIGHTS or not _casts(node):
            continue
        tmatrix = np.asarray(path.transformMatrix(), dtype='d')
        intensity = shadowmath.shadow_intensity(node)
        if isinstance(node, (light_module.SpotLight, light_module.PointLight)) and not light_reaches_view(
                node, shadowmath.world_point(node.location, tmatrix), view_planes):
            continue
        if isinstance(node, light_module.SpotLight):
            cutoff = float(getattr(node, 'cutOffAngle', 0.785))
            position = shadowmath.world_point(node.location, tmatrix)
            if 2.0 * cutoff * shadowmath.SPOT_FOV_MARGIN > light_module.SPOT_PERSPECTIVE_LIMIT:
                _cube(plan, node, index, position, intensity, occluders)
                continue
            direction = shadowmath.world_dir(node.direction, tmatrix)
            if direction is None:
                continue
            view, projection = shadowmath.fitted_spot_view_projection(
                position, direction, cutoff, occluders)
            slot = ShadowSlot(KIND_SPOT, index, intensity, len(plan.layers))
            plan.layers.append(ShadowLayer(
                len(plan.slots), 0, view, projection,
                shadowmath.depth_bias_terms(projection, shadowmath.light_depth_bias(node), resolution)))
            plan.slots.append(slot)
        elif isinstance(node, light_module.DirectionalLight):
            direction = shadowmath.world_dir(node.direction, tmatrix)
            if direction is None:
                continue
            _directional(plan, node, index, direction, intensity, camera_view,
                         np.asarray(camera_projection, dtype='d'), occluders, boxes, cascades, distance)
        elif isinstance(node, light_module.PointLight):
            _cube(plan, node, index, shadowmath.world_point(node.location, tmatrix), intensity, occluders)
    return plan


def _cube(plan: ShadowPlan, node: Any, index: int, position: np.ndarray, intensity: float,
          occluders: np.ndarray) -> None:
    """Give ``node``, at ``position``, a cube: the planes fitted to the casters' distances, as the GL pass fits them."""
    distances = np.linalg.norm(occluders - position, axis=1)
    near = max(0.05, float(distances.min()) * 0.5)
    far = max(near + 0.1, float(distances.max()) * 1.1)
    projection = shadowmath.cube_projection(near, far)
    bias = shadowmath.depth_bias_terms(projection, shadowmath.light_depth_bias(node), plan.cube_resolution)
    slot = ShadowSlot(KIND_POINT, index, intensity, plan.cubes,
                      position=(float(position[0]), float(position[1]), float(position[2])),
                      near=near, far=far, bias=bias)
    for face in range(CUBE_FACES):
        plan.faces.append(ShadowLayer(
            len(plan.slots), face, shadowmath.cube_face_view(position, face), projection, bias))
    plan.slots.append(slot)


def _directional(plan: ShadowPlan, node: Any, index: int, direction: np.ndarray, intensity: float,
                 camera_view: np.ndarray, camera_projection: np.ndarray, occluders: np.ndarray,
                 boxes: np.ndarray, cascades: int, distance: float) -> None:
    near, far = shadowmath.scene_depth_range(camera_view, occluders)
    fade = shadowmath.shadow_fade(distance)
    if fade is not None:
        far = max(near + 1.0, min(far, distance))
    count = max(1, min(int(cascades), MAX_CASCADES))
    splits = shadowmath.cascade_splits(near, far, count)
    slot = ShadowSlot(KIND_DIRECTIONAL, index, intensity, len(plan.layers), count, splits, fade)
    previous = near
    for cascade, end in enumerate(splits):
        corners = shadowmath.frustum_corners_world(
            camera_view, camera_projection,
            shadowmath.depth01(camera_projection, previous), shadowmath.depth01(camera_projection, end))
        view, projection = shadowmath.directional_cascade(
            direction, corners, texel_snap=plan.resolution, caster_bounds=boxes)
        plan.layers.append(ShadowLayer(
            len(plan.slots), cascade, view, projection,
            shadowmath.depth_bias_terms(projection, shadowmath.light_depth_bias(node), plan.resolution)))
        previous = end
    plan.slots.append(slot)


def pack_shadows(plan: ShadowPlan, camera_view: np.ndarray, normal_offset: float = NORMAL_OFFSET) -> bytes:
    """The ``Shadows`` block for ``plan`` seen from the camera ``camera_view``.

    Each layer's matrix takes an eye-space position to the light's clip space,
    as the GL pass's ``shadowMatrix`` does.  Rows: ``params`` (slots, normal
    offset, texel size, soft), then for each slot its light index, kind,
    intensity and cascade count, its fade range and first layer (the cube of a
    point light), and its splits; then each layer's matrix and its bias terms, then
    each cube's centre and near plane, and its far plane and bias terms.
    """
    camera_view = np.asarray(camera_view, dtype='d')
    params = np.array([[len(plan.slots), normal_offset, 1.0 / max(1, plan.resolution),
                        1.0 if plan.soft else 0.0]], dtype=np.float32)
    info = np.zeros((MAX_SHADOW_LIGHTS, 4), dtype=np.float32)
    fades = np.zeros((MAX_SHADOW_LIGHTS, 4), dtype=np.float32)
    splits = np.zeros((MAX_SHADOW_LIGHTS, 4), dtype=np.float32)
    for at, slot in enumerate(plan.slots):
        info[at] = (slot.light_index, slot.kind, slot.intensity, slot.cascades)
        start, end = slot.fade if slot.fade is not None else (0.0, 0.0)
        fades[at] = (start, end, slot.first_layer, 0.0)
        splits[at, :len(slot.splits)] = slot.splits
    matrices = bytearray(64 * MAX_LAYERS)
    biases = np.zeros((MAX_LAYERS, 4), dtype=np.float32)
    for at, layer in enumerate(plan.layers):
        eye_to_clip = shadowmath.shadow_matrix_eye(camera_view, layer.view, layer.projection)
        matrices[64 * at:64 * (at + 1)] = webgpuscene.matrix_bytes(eye_to_clip)
        biases[at, :3] = layer.bias
    cubes = np.zeros((2 * MAX_SHADOW_LIGHTS, 4), dtype=np.float32)
    for slot in plan.slots:
        if slot.kind == KIND_POINT:
            cubes[slot.first_layer] = (*slot.position, slot.near)
            cubes[MAX_SHADOW_LIGHTS + slot.first_layer] = (slot.far, *slot.bias)
    block = (params.tobytes() + info.tobytes() + fades.tobytes() + splits.tobytes() + bytes(matrices)
             + biases.tobytes() + cubes.tobytes())
    assert len(block) == SHADOWS_BYTES, (len(block), SHADOWS_BYTES)
    return block
