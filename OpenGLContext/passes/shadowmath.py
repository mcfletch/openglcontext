"""Matrix math for shadow mapping (no OpenGL dependency).

All matrices use the row-vector convention used throughout OpenGLContext and
pyvrml97: a point ``p`` (a row vector) is transformed as ``p' = p @ M``. This
matches ``transformmatrix.perspectiveMatrix`` and the way ``FlatPass`` composes
modelview/projection matrices, so the matrices produced here can be uploaded to
GLSL with ``transpose=GL_FALSE`` exactly like the existing matrices.

Keeping this module free of OpenGL imports lets the matrix logic be unit-tested
without a GL context.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any, Optional, Union, cast

import numpy as np
from vrml.vrml97 import transformmatrix

from OpenGLContext import nativecore
from OpenGLContext.passes import shapestate

#: The native fit of cascades (``native/render_core``, ``shadow.rs``), None where it is not installed or is built for another interface (:mod:`OpenGLContext.nativecore`) or ``OPENGLCONTEXT_NATIVE`` is ``off``.
NATIVE: Any = nativecore.load()

Vec3 = Sequence[float] | np.ndarray
Matrix4 = np.ndarray


def _normalize(v: np.ndarray) -> np.ndarray:
    n = float(np.sqrt(np.dot(v, v)))
    if n <= 1e-12:
        return v
    return cast('np.ndarray', v / n)


def look_at_matrix(eye: Vec3, forward: Vec3, up: Vec3 = (0.0, 1.0, 0.0)) -> Matrix4:
    """World->eye view matrix for a camera at ``eye`` looking along ``forward``.

    Row-vector convention: ``eye_space = world @ look_at_matrix(...)``. The
    resulting space is right-handed with the view direction along -Z, matching
    OpenGL / gluLookAt, so it composes correctly with
    ``transformmatrix.perspectiveMatrix``.

    Worked out in Python floats: three-component vectors cost a numpy call each
    and a cascade is fitted at every frame the camera moves.
    """
    ex, ey, ez = (float(v) for v in tuple(eye)[:3])
    fx, fy, fz = (float(v) for v in tuple(forward)[:3])
    ux, uy, uz = (float(v) for v in tuple(up)[:3])
    f_length = math.sqrt(fx * fx + fy * fy + fz * fz)
    if f_length > 1e-12:
        fx, fy, fz = fx / f_length, fy / f_length, fz / f_length
    u_length = math.sqrt(ux * ux + uy * uy + uz * uz)
    unit_up = (ux / u_length, uy / u_length, uz / u_length) if u_length > 1e-12 else (ux, uy, uz)
    # Guard against forward parallel to up
    if abs(fx * unit_up[0] + fy * unit_up[1] + fz * unit_up[2]) > 0.999:
        ux, uy, uz = (0.0, 0.0, 1.0) if abs(fy) > 0.9 else (0.0, 1.0, 0.0)
    # right = normalize(forward x up), true up = right x forward
    sx, sy, sz = fy * uz - fz * uy, fz * ux - fx * uz, fx * uy - fy * ux
    s_length = math.sqrt(sx * sx + sy * sy + sz * sz)
    if s_length > 1e-12:
        sx, sy, sz = sx / s_length, sy / s_length, sz / s_length
    tx, ty, tz = sy * fz - sz * fy, sz * fx - sx * fz, sx * fy - sy * fx
    return np.array([
        [sx, tx, -fx, 0.0],
        [sy, ty, -fy, 0.0],
        [sz, tz, -fz, 0.0],
        [-(sx * ex + sy * ey + sz * ez), -(tx * ex + ty * ey + tz * ez), fx * ex + fy * ey + fz * ez, 1.0],
    ], dtype='f')


def perspective_matrix(fovy: float, aspect: float, near: float, far: float) -> Matrix4:
    """Row-vector perspective projection (delegates to pyvrml97)."""
    matrix: Matrix4 = transformmatrix.perspectiveMatrix(fovy, aspect, near, far)
    return matrix.astype('f')


#: Which end of each axis each of the eight corners of a box takes, x outermost
#: and z innermost. Indexing a ``(K,1,3)`` low and high against this gives every
#: box's corners in one expression.
_CORNER_ENDS = np.array([[bool(i & 4), bool(i & 2), bool(i & 1)]
                         for i in range(8)])


def world_bounds(points: np.ndarray, matrices: np.ndarray
                 ) -> tuple[np.ndarray, np.ndarray]:
    """Place ``K`` sets of points by their own matrices, and box each set.

    points -- ``(K,n,3)`` or ``(K,n,4)`` local points, ``n`` the same for all
    matrices -- ``(K,4,4)`` row-vector world transforms, one per set

    Returns ``(world, corners)``: the placed points as ``(K,n,3)``, and each
    set's axis-aligned bounding box as its eight ``(K,8,3)`` corners.

    For the whole set at once because a caster's bounding volume is eight rows
    and a scene's is several hundred such: at that size a numpy call costs more
    than the arithmetic it performs, so the number of calls is what the frame
    pays. :func:`caster_geometry_batch`
    is what groups a scene's volumes into the uniform ``n`` this wants.
    """
    points = np.asarray(points, dtype='d')
    if points.shape[-1] == 3:
        points = np.concatenate(
            [points, np.ones(points.shape[:-1] + (1,))], axis=-1)
    world = (points @ np.asarray(matrices, dtype='d'))[..., :3]
    low = world.min(axis=1)[:, None, :]
    high = world.max(axis=1)[:, None, :]
    return world, np.where(_CORNER_ENDS, high, low)


def near_far_from_points(
    view_matrix: Matrix4,
    points: np.ndarray,
    min_near: float = 0.05,
    margin: float = 1.05,
) -> tuple[float, float]:
    """Fit near/far planes around ``points`` as seen from a light view matrix.

    points -- (N,3) or (N,4) array of world-space points (e.g. occluder bbox
              corners). Returns (near, far) with the view direction along -Z, so
              eye-space depth is ``-z``.
    """
    pts = np.asarray(points, dtype='d')
    if pts.ndim != 2 or pts.shape[0] == 0:
        return min_near, max(min_near * 2.0, 1.0)
    if pts.shape[1] == 3:
        pts = np.concatenate([pts, np.ones((pts.shape[0], 1))], axis=1)
    eye = pts @ view_matrix.astype('d')
    depths = -eye[:, 2]                    # distance in front of the light
    near = float(np.min(depths))
    far = float(np.max(depths))
    if far <= 0:
        # everything behind the light; nothing sensible to fit
        return min_near, max(min_near * 2.0, 1.0)
    near = max(min_near, near / margin)
    far = max(near + min_near, far * margin)
    return near, far


#: How much wider than the spot's cone its shadow frustum is drawn.
SPOT_FOV_MARGIN = 1.1


def spot_light_view_projection(
    position: Vec3,
    direction: Vec3,
    cutoff_angle: float,
    near: float,
    far: float,
    fov_margin: float = SPOT_FOV_MARGIN,
    max_fov: float = np.pi * 0.95,
) -> tuple[Matrix4, Matrix4]:
    """View and projection matrices for a spot light's shadow map.

    cutoff_angle -- VRML97 spotlight half-angle (radians). The shadow frustum
                    uses the full cone (2*cutoff) with a small margin.
    Returns (view, projection), each row-vector form.
    """
    view = look_at_matrix(position, direction)
    fovy = min(max(cutoff_angle * 2.0 * fov_margin, 1e-3), max_fov)
    proj = perspective_matrix(fovy, 1.0, near, far)
    return view, proj


def ortho_matrix(left: float, right: float, bottom: float, top: float,
                 near: float, far: float) -> Matrix4:
    """Row-vector orthographic projection (transpose of glOrtho).

    ``eye @ ortho_matrix`` yields clip coordinates, consistent with the rest of
    the pipeline. The same form as pyvrml97's ``transformmatrix.orthoMatrix``;
    this one is kept for the guard on a degenerate extent, which a cascade fit
    can produce and which pyvrml97's answers as an infinity.
    """
    rl = float(right - left) or 1e-6
    tb = float(top - bottom) or 1e-6
    fn = float(far - near) or 1e-6
    m = np.zeros((4, 4), dtype='d')
    m[0, 0] = 2.0 / rl
    m[1, 1] = 2.0 / tb
    m[2, 2] = -2.0 / fn
    m[3, 0] = -(right + left) / rl
    m[3, 1] = -(top + bottom) / tb
    m[3, 2] = -(far + near) / fn
    m[3, 3] = 1.0
    return m.astype('f')


#: The corners of the clip cube in the order :func:`frustum_corners_world` answers them: near plane then far,
#: x from -1 to 1 and y from -1 to 1 within each. The depth column is filled in per call.
_CLIP_CORNERS = np.array([[x, y, z, 1.0] for z in (0.0, 1.0) for x in (-1.0, 1.0) for y in (-1.0, 1.0)])


def frustum_corners_world(camera_view: Matrix4, camera_projection: Matrix4,
                          near_frac: float = 0.0, far_frac: float = 1.0) -> np.ndarray:
    """World-space corners of (a depth slice of) the camera frustum.

    near_frac/far_frac select a sub-range along the NDC depth [-1, 1]. Returns an
    (8, 3) array. Used to fit cascade shadow frusta tightly to what the camera
    sees.
    """
    if NATIVE is not None:
        found = NATIVE.frustum_corners_world(
            np.ascontiguousarray(camera_view, dtype='d'), np.ascontiguousarray(camera_projection, dtype='d'), float(near_frac), float(far_frac))
        if found is not None:
            return np.asarray(found)
    inv = np.linalg.inv((camera_view.astype('d') @ camera_projection.astype('d')))
    clip = _CLIP_CORNERS.copy()
    clip[:4, 2] = near_frac * 2.0 - 1.0
    clip[4:, 2] = far_frac * 2.0 - 1.0
    world = clip @ inv
    return np.asarray(world[:, :3] / world[:, 3:4], dtype='d')


#: The share of a shadow distance, at its far end, over which shadows fade out.
SHADOW_FADE = 0.2


def shadow_fade(distance: float) -> Optional[tuple[float, float]]:
    """The eye depths between which a shadow fades from full to nothing for a shadow
    ``distance``, or None where there is no limit (zero, negative or not finite)."""
    if not (math.isfinite(distance) and distance > 0.0):
        return None
    return distance * (1.0 - SHADOW_FADE), float(distance)


#: The corners of the cube of half side 1 about the origin, which a capture's nested cascades are sized from.
CUBE_CORNERS = np.array([[x, y, z] for x in (-1.0, 1.0) for y in (-1.0, 1.0) for z in (-1.0, 1.0)])


def capture_depth_range(casters: np.ndarray, middle: np.ndarray, radius: float) -> tuple[float, float]:
    """The near and far a capture's cascades are split over: out to the farthest of the ``casters`` points from any
    capture point within ``radius`` of ``middle``.

    A capture looks every way from its point, so its cascades are nested cubes about ``middle``
    (:data:`CUBE_CORNERS` times each split) where a camera's are slices of its frustum.
    """
    points = np.asarray(casters, dtype='d').reshape(-1, 3)
    far = max(1.0, float(np.linalg.norm(points - middle, axis=1).max()) + radius)
    return max(0.1, 0.05 * far), far


def cascade_splits(near: float, far: float, count: int, blend: float = 0.5) -> list:
    """Practical split scheme: blend of logarithmic and uniform partitioning.

    Returns ``count`` far-distances (the end of each cascade), in world units.
    """
    splits = []
    for i in range(1, count + 1):
        frac = i / float(count)
        log_d = near * (far / near) ** frac
        uni_d = near + (far - near) * frac
        splits.append(blend * log_d + (1.0 - blend) * uni_d)
    return splits


#: Steps per doubling that a snapped cascade's radius is rounded up to: its texels keep their size while a slice grows
#: or shrinks by less than one step (9 per cent), which the slices do as the farthest caster's distance changes.
RADIUS_STEPS = 8


#: Where a snapped cascade's texel centres stand in the world, as a share of a texel past the grid's whole multiples. Not a
#: simple fraction: geometry at the world's origin or on a plane through it (a clip plane at x = 0) then lies neither on a
#: texel's centre nor on its edge, where a rasteriser's coverage and clipping rules break a tie one way or the other.
GRID_PHASE = 0.382


def stable_radius(radius: float) -> float:
    """``radius`` rounded up to the next of :data:`RADIUS_STEPS` steps a doubling."""
    if not (math.isfinite(radius) and radius > 0.0):
        return radius
    return float(2.0 ** (math.ceil(math.log2(radius) * RADIUS_STEPS - 1e-9) / RADIUS_STEPS))


def enclosing_sphere(corners_world: np.ndarray) -> tuple[np.ndarray, float]:
    """``(centre, radius)`` of a sphere holding every one of ``corners_world`` ``(N, 3)``.

    Eight corners in the order :func:`frustum_corners_world` answers them, the near face's four then the far face's, are a
    slice of a view: each face is a rectangle about the view's axis, and the smallest sphere holding both has its centre on
    that axis, near the far face where the far face is the wider. The radius depends only on the slice's shape, so it is
    the same while the camera walks and turns. Otherwise, and where it is smaller, the sphere is about the corners' mean.
    """
    corners = np.asarray(corners_world, dtype='d').reshape(-1, 3)
    centre = corners.mean(axis=0)
    radius = float(np.max(np.linalg.norm(corners - centre, axis=1)))
    if len(corners) == 8:
        near_middle, far_middle = corners[:4].mean(axis=0), corners[4:].mean(axis=0)
        axis = far_middle - near_middle
        length = float(np.linalg.norm(axis))
        if length > 0.0:
            near_half = float(np.max(np.linalg.norm(corners[:4] - near_middle, axis=1)))
            far_half = float(np.max(np.linalg.norm(corners[4:] - far_middle, axis=1)))
            along = min(max((length * length + far_half * far_half - near_half * near_half) / (2.0 * length), 0.0), length)
            axial = near_middle + axis * (along / length)
            reach = float(np.max(np.linalg.norm(corners - axial, axis=1)))
            if reach < radius:
                centre, radius = axial, reach
    return centre, radius


def directional_cascade(light_dir: Vec3, corners_world: np.ndarray,
                        texel_snap: int = 0,
                        caster_bounds: Optional[np.ndarray] = None) -> tuple[Matrix4, Matrix4]:
    """Light view + ortho projection fitting a directional light to frustum corners.

    light_dir -- direction the light travels (world space).
    corners_world -- (N,3) world points the cascade must cover.
    texel_snap -- the map's width in texels. Where it is given the cascade is a square about the corners' smallest
                  sphere (:func:`enclosing_sphere`), its radius rounded up by :func:`stable_radius`, and its centre moved to a whole texel of a
                  grid fixed in the world: a texel then covers the same patch of ground from frame to frame while the
                  camera walks and turns, and a shadow's edge does not move with the camera. Without it the cascade
                  is the tightest box about the corners, which the caster cull uses.
    caster_bounds -- optional (K,8,3) array of per-caster world-space AABB
                  corners. The frustum corners bound only the *receivers* (what
                  the camera sees), so the ortho near plane would clip any caster
                  that sits between the light and the cascade -- its shadow then
                  vanishes. When supplied, the near plane is pushed toward the
                  light far enough to keep such casters (see
                  :func:`_extend_near_for_casters`).
    Returns (view, ortho_projection), row-vector form.
    """
    corners = np.asarray(corners_world, dtype='d')
    snapped = bool(texel_snap and texel_snap > 0)
    if NATIVE is not None and corners.shape == (8, 3) and (caster_bounds is None or np.ndim(caster_bounds) == 3):
        boxes = None if caster_bounds is None else np.ascontiguousarray(caster_bounds, dtype='d')
        made = NATIVE.directional_cascade(np.ascontiguousarray(corners), tuple(float(v) for v in tuple(light_dir)[:3]),
                                          float(texel_snap) if snapped else 0.0, boxes)
        return made[0], made[1]
    if snapped:
        center, radius = enclosing_sphere(corners)
    else:
        center = corners.mean(axis=0)
        radius = float(np.max(np.linalg.norm(corners - center, axis=1)))
    f = _normalize(np.asarray(light_dir, dtype='d')[:3])
    if snapped and radius > 0.0:
        # the light's turn alone, so that a point's light-space x and y are fixed in the world
        turn = look_at_matrix((0.0, 0.0, 0.0), f).astype('d')[:3, :3]
        half = stable_radius(radius) * texel_snap / max(texel_snap - 2.0, 1.0)
        texel = 2.0 * half / float(texel_snap)
        across = center @ turn
        across[:2] = (np.floor(across[:2] / texel) + GRID_PHASE) * texel
        center = across @ turn.T
    eye = center - f * (radius * 2.0)
    view = look_at_matrix(eye, f).astype('d')
    local = np.concatenate([corners, np.ones((corners.shape[0], 1))], axis=1) @ view
    mins = local[:, :3].min(axis=0)
    maxs = local[:, :3].max(axis=0)
    if snapped and radius > 0.0:
        mins[:2] = -half
        maxs[:2] = half
    # eye looks down -Z; near/far span the local z range (negated)
    near = -maxs[2] - radius
    far = -mins[2] + radius
    if caster_bounds is not None:
        near = _extend_near_for_casters(caster_bounds, view, mins, maxs, near)
    proj = ortho_matrix(mins[0], maxs[0], mins[1], maxs[1], near, far)
    return view.astype('f'), proj.astype('f')


def padded_corners(corners_world: np.ndarray, scale: float) -> np.ndarray:
    """``corners_world`` grown about their centre to ``scale`` times their size.

    A cascade fitted to them reaches that much further than the slice it serves, so it keeps
    serving the slice for as long as the slice moves less than the room made.
    """
    corners = np.asarray(corners_world, dtype='d')
    if scale == 1.0:
        return corners
    centre = corners.mean(axis=0)
    return cast('np.ndarray', centre + (corners - centre) * float(scale))


def cascade_covers(view: Matrix4, proj: Matrix4, corners_world: np.ndarray,
                   tolerance: float = 0.01) -> bool:
    """Whether a cascade's light view and orthographic projection contain ``corners_world``.

    A cascade is a box; a receiver in the slice is shadowed from it only where the box holds it,
    sideways and in depth. ``tolerance`` is a share of the box's half width, which the fit's
    snapping to texels takes from the edges.
    """
    corners = np.asarray(corners_world, dtype='d')
    homogeneous = np.concatenate([corners, np.ones((corners.shape[0], 1))], axis=1)
    clip = homogeneous @ np.asarray(view, dtype='d') @ np.asarray(proj, dtype='d')
    ndc = clip[:, :3] / clip[:, 3:4]
    return bool(np.all(np.abs(ndc) <= 1.0 + tolerance))


def _extend_near_for_casters(caster_bounds: np.ndarray, view: Matrix4,
                             mins: np.ndarray, maxs: np.ndarray,
                             near: float) -> float:
    """Pull a cascade's ortho near plane toward the light to keep up-sun casters.

    ``near`` fits the receiver frustum; a caster between the light and that
    frustum would fall in front of the near plane and be clipped out of the depth
    pass. A caster only shadows this cascade if its light-space XY *box* overlaps
    the cascade footprint (a directional light projects along -Z, so a shadow
    keeps the caster's XY). For every caster that overlaps, extend ``near`` to its
    most up-sun corner; casters elsewhere in the scene cost this cascade no depth
    precision.

    caster_bounds is (K,8,3): the 8 world-space AABB corners of each of K casters.
    Testing whole boxes (not individual corners) is what makes a caster straddling
    the footprint edge count -- its up-sun corners commonly fall outside the
    footprint XY even though the box overlaps and it does shadow the cascade.
    """
    boxes = np.asarray(caster_bounds, dtype='d')
    if boxes.ndim != 3 or boxes.shape[0] == 0:
        return near
    view = np.asarray(view, dtype='d')
    # The corners as the leading axis, which numpy reduces a row at a time where a short trailing one is slow.
    local = np.ascontiguousarray((boxes.reshape(-1, 3) @ view[:3, :3] + view[3, :3])
                                 .reshape(boxes.shape).transpose(1, 0, 2))
    box_min = np.minimum.reduce(local[:, :, :2])
    box_max = np.maximum.reduce(local[:, :, :2])
    overlap = ((box_max[:, 0] >= mins[0]) & (box_min[:, 0] <= maxs[0]) &
               (box_max[:, 1] >= mins[1]) & (box_min[:, 1] <= maxs[1]))
    if not overlap.any():
        return near
    # near is a distance in front of the eye (-z); an up-sun caster has a smaller
    # (possibly negative) distance, so take the closest-to-light overlapping box.
    return min(near, float(-local[:, overlap, 2].max()))


# Cube-map face directions and up vectors (standard GL cubemap conventions).
# The GL cube map is left-handed while look_at_matrix builds a right-handed,
# -Z-forward view; the up flips below (+X/-X/+Z/-Z use -Y, +Y/-Y use ±Z) are what
# reconcile the two so the depth comparison samples the correct face. Verified per
# face in tests/test_cube_face_handedness.py (forward -> view -Z, up -> +Y).
CUBE_FACES = [
    ((1.0, 0.0, 0.0), (0.0, -1.0, 0.0)),   # +X
    ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0)),  # -X
    ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),    # +Y
    ((0.0, -1.0, 0.0), (0.0, 0.0, -1.0)),  # -Y
    ((0.0, 0.0, 1.0), (0.0, -1.0, 0.0)),   # +Z
    ((0.0, 0.0, -1.0), (0.0, -1.0, 0.0)),  # -Z
]


def cube_face_view(position: Vec3, face: int) -> Matrix4:
    """View matrix for one cube-map face of a point light at ``position``."""
    forward, up = CUBE_FACES[face]
    return look_at_matrix(position, forward, up).astype('f')


def cube_projection(near: float, far: float) -> Matrix4:
    """90-degree perspective projection for cube-map shadow faces."""
    return perspective_matrix(np.pi / 2.0, 1.0, near, far).astype('f')


#: Slack a receiver leaves itself before deciding it is in shadow, in shadow-map
#: texels -- the scale of what it has to clear, since the map holds one depth per
#: texel and a surface departs from the stored value by about a texel's width
#: across one. Measured against a wall a shadow map's texels cover coarsely:
#: acne goes at 2 texels and is unchanged by 16, while the shadow's grip on the
#: object casting it never loosens (the offset scales with the same texel the
#: shadow edge is quantised to). 3 sits past the knee with room for surfaces at
#: a more grazing angle to the light than that, since there is no slope-scaled
#: term. A light overrides it with its own ``shadowBias`` field.
SHADOW_DEPTH_BIAS = 3.0

#: The depth pass's polygon offset, the primary control against acne: the slope factor and the constant units.
SHADOW_POLYGON_OFFSET_FACTOR = 2.0
SHADOW_POLYGON_OFFSET_UNITS = 4.0

#: Below this, a depth range is a light whose casters collapsed to one distance
#: rather than a light with a shallow view, and any bias it produced would be
#: worth more than the whole range.
_MIN_DEPTH_SPAN = 1e-4
_EPS = 1e-12


def _usable_span(span: float) -> bool:
    """Whether a near-to-far range is one a bias can be expressed against."""
    return bool(np.isfinite(span)) and span > _MIN_DEPTH_SPAN


def depth_bias_terms(
    projection: Matrix4,
    texel_bias: float,
    resolution: int,
) -> tuple[float, float, float]:
    """Coefficients turning a bias in shadow texels into ``projection``'s depth.

    A receiver nudges its own depth toward the light before comparing it with the
    map. What it has to clear is the map's own quantisation: the caster's depth
    was sampled at texel centres, so across one texel a surface departs from the
    stored value by about the width of that texel in the world. The bias is
    therefore measured in texels -- a dimensionless slack that means the same
    thing for a room and for a landscape, and does not have to be retuned when a
    light moves or a map is given more resolution.

    Two conversions stand between that and what the shader subtracts. A texel is
    a fixed width in an orthographic cascade and grows with distance in a spot or
    cube map; and depth is linear in the cascade and 1/z in the others. Returns
    ``(scale, reference, constant)``, which the shader reads as::

        offset = scale * (reference - depth) + constant

    for a window depth in 0..1. For a perspective map the two conversions cancel
    to something linear in depth: a texel is ``t * k`` wide at distance ``t`` for
    ``k = 2*tan(fov/2)/resolution``, depth is ``d = B - A/t`` for
    ``A = far*near/(far-near)`` and ``B = far/(far-near)``, so ``dd/dt`` is
    ``(B-d)**2/A`` and the product is ``k * (B - d)``. For an orthographic one
    both are constant, and the whole offset is.

    A degenerate range (a light whose casters collapsed to one distance) yields a
    zero offset rather than an infinity: no bias is a shadow with acne, an
    infinity is a scene with no shadows at all.
    """
    p = np.asarray(projection, dtype='d')
    bias = float(texel_bias)
    c, d = float(p[2][2]), float(p[3][2])
    width = float(p[0][0])
    if not width or not np.isfinite(width):
        return (0.0, 0.0, 0.0)
    # Perspective m[0][0] is cot(fov/2) over a square map, orthographic m[0][0]
    # is 2/(right-left): either way this is the texel, per unit distance for the
    # first and outright for the second.
    texel = 2.0 / (width * max(1, int(resolution)))
    if p[2][3] == 0.0:                                  # orthographic
        span = -2.0 / c if c else 0.0                   # ortho_matrix: m[2][2] = -2/(far-near)
        if not _usable_span(span):
            return (0.0, 0.0, 0.0)
        return (0.0, 0.0, bias * texel / span)
    if abs(c - 1.0) < _EPS or abs(c + 1.0) < _EPS:      # perspective
        return (0.0, 0.0, 0.0)
    near, far = d / (c - 1.0), d / (c + 1.0)
    span = far - near
    if near <= 0.0 or not _usable_span(span):
        return (0.0, 0.0, 0.0)
    return (bias * texel, far / span, 0.0)


def shadow_matrix_eye(
    camera_view: Matrix4,
    light_view: Matrix4,
    light_projection: Matrix4,
    camera_inverse: Optional[Matrix4] = None,
) -> Matrix4:
    """Compose an eye-space -> light-clip matrix.

    Lets the lit shader reuse its existing eye-space fragment position to look
    up the shadow map without needing a separate world-space output:

        light_clip = eye_position @ shadow_matrix_eye

    where ``shadow_matrix_eye = inv(camera_view) @ light_view @ light_projection``.  ``camera_inverse`` is
    the inverse of ``camera_view`` where the caller has it, as it does for the layers of one camera.
    """
    inv_cam = np.linalg.inv(camera_view.astype('d')) if camera_inverse is None else camera_inverse
    m: Matrix4 = inv_cam @ light_view.astype('d') @ light_projection.astype('d')
    return m.astype('f')


def sphere_reaches_frustum(centre: Vec3, radius: float, planes: Any) -> bool:
    """Whether the sphere about ``centre`` of ``radius`` is in front of every plane of ``planes``, or touches the frustum.

    ``planes`` are a frustum's normalised plane equations (``(6, 4)``, :class:`OpenGLContext.frustum.Frustum`'s
    ``planes``), each facing in.  A sphere wholly behind any one is outside the frustum.  This is the test
    that gives a light's shadow map to a light that reaches a view and not to one that cannot light
    anything in it.
    """
    point = np.array([centre[0], centre[1], centre[2], 1.0], dtype='d')
    return all(float(np.dot(np.asarray(plane, dtype='d'), point)) >= -radius for plane in planes)


def casts_shadow(node: Any) -> bool:
    """Whether a renderable node is drawn into the shadow maps.

    Not where it says it does not (``castShadow = False``), and not where its
    material is an octahedral impostor: the card turns to face the camera in
    the lit pass only, and drawn from a light it would be a fixed rectangle.
    A shape's answer is read from its state (:mod:`OpenGLContext.passes.shapestate`).
    """
    if shapestate.has_state(node):
        return shapestate.state_of(node).casts
    return casts_shadow_afresh(node)


def casts_shadow_afresh(node: Any) -> bool:
    """:func:`casts_shadow`, worked out from the node's fields now"""
    if not getattr(node, 'castShadow', True):
        return False
    material = getattr(getattr(node, 'appearance', None), 'material', None)
    return not getattr(material, 'octahedralViews', 0)


def cube_near(position: np.ndarray, low: np.ndarray, high: np.ndarray) -> float:
    """The near plane of a point light's cube at ``position`` over casters whose boxes run from ``low`` to ``high``, ``(N, 3)`` each:
    half the distance to the nearest box, and at least 0.05.

    The distance is to the box and not to its corners: a wide face can pass close to a light whose corners are all far from it.
    """
    gap = np.maximum(np.maximum(np.asarray(low, dtype='d') - position, position - np.asarray(high, dtype='d')), 0.0)
    if not len(gap):
        return 0.05
    return max(0.05, math.sqrt(float(np.einsum('ni,ni->n', gap, gap).min())) * 0.5)


def lets_light_through(node: Any) -> bool:
    """Whether a shape's material lets light through it: a transmission or a transparency above 0."""
    material = getattr(getattr(node, 'appearance', None), 'material', None)
    try:
        return float(getattr(material, 'transmission', 0.0) or 0.0) > 0.0 or float(getattr(material, 'transparency', 0.0) or 0.0) > 0.0
    except (TypeError, ValueError):
        return False


def light_depth_bias(light: Any) -> float:
    """The depth bias ``light`` asks its receivers to use, in shadow texels."""
    bias = getattr(light, 'shadowBias', None)
    return SHADOW_DEPTH_BIAS if bias is None else float(bias)


def shadow_intensity(light: Any) -> float:
    """How dark `light`'s shadow is: X3D's `shadowIntensity`, held to 0 (none) to 1 (full)

    A light without the field, or with a value that is not a number, casts
    full shadows.
    """
    value = float(getattr(light, 'shadowIntensity', 1.0))
    if value != value:
        return 1.0
    return min(max(value, 0.0), 1.0)


def world_point(local: Any, tmatrix: np.ndarray) -> np.ndarray:
    """``local``, a point in a node's own frame, placed by its row-vector world transform."""
    p = np.array([local[0], local[1], local[2], 1.0])
    world: np.ndarray = p @ tmatrix
    return world[:3]


def world_dir(local: Any, tmatrix: np.ndarray) -> Optional[np.ndarray]:
    """``local``, a direction in a node's own frame, turned by its world transform; None where it has none."""
    d: np.ndarray = np.array([local[0], local[1], local[2]]) @ tmatrix[:3, :3]
    if float(np.dot(d, d)) < 1e-12:
        return None
    return d


def depth01(camera_proj: np.ndarray, distance: float) -> float:
    """Window depth (0..1) of an eye-space point ``distance`` in front."""
    # The point (0, 0, -distance, 1) placed by the row-vector projection: only its z and w columns are read.
    depth = -float(distance)
    z = depth * float(camera_proj[2][2]) + float(camera_proj[3][2])
    w = depth * float(camera_proj[2][3]) + float(camera_proj[3][3])
    if abs(w) < 1e-9:
        return 0.0
    return min(max(0.5 * (z / w) + 0.5, 0.0), 1.0)


def scene_depth_range(camera_view: np.ndarray, occluder_points: np.ndarray) -> tuple[float, float]:
    """Eye-space near/far distances spanning the occluders (for CSM)."""
    h = np.concatenate([occluder_points, np.ones((occluder_points.shape[0], 1))], axis=1)
    eye = h @ camera_view
    depths = -eye[:, 2]
    near = max(0.1, float(depths.min()))
    far = max(near + 1.0, float(depths.max()))
    return near, far


def fitted_spot_view_projection(pos: np.ndarray, direction: np.ndarray, cutoff: float,
                                occluder_points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Spot light shadow (view, projection), fitting near/far to occluders."""
    view = look_at_matrix(pos, direction)
    near, far = near_far_from_points(view, occluder_points)
    return spot_light_view_projection(pos, direction, cutoff, near, far)


def caster_local_points(bvolume: Any) -> Optional[np.ndarray]:
    """A caster's own bounding points, or ``None`` if it offers none.

    A caster with no bounding volume, an unbounded one, or one whose volume
    yields an empty set contributes nothing to a shadow fit and is left out
    rather than made to stand for the whole world.
    """
    if bvolume is None:
        return None
    try:
        pts = bvolume.getPoints()
    except Exception:
        return None
    if pts is None or len(pts) == 0:
        return None
    return np.asarray(pts, dtype='d')


def caster_geometry_batch(records: list) -> list[Optional[tuple[np.ndarray, np.ndarray]]]:
    """Every caster's world points and AABB corners, derived together.

    Each record is ``(sortKey, mvmatrix, tmatrix, bvolume, path, node)``, of
    which the world transform and the bounding volume are read.  One entry per
    record, in the records' own order: ``(world points, eight AABB corners)``,
    or ``None`` where the caster offers no bounding points.

    The arithmetic is a matrix product, a minimum and a maximum over eight
    rows, so small that numpy's per-call cost dominates it, and a
    scene of several hundred casters pays that cost several hundred times if
    it is asked one at a time. Volumes are gathered by how many points they
    carry, since that is what lets a group become one array, and each group
    is placed and boxed in a single pass (:func:`world_bounds`). A scene of
    boxes is one group.
    """
    grouped: dict[int, list[tuple[int, np.ndarray]]] = {}
    for index, record in enumerate(records):
        points = caster_local_points(record[3])
        if points is not None:
            grouped.setdefault(len(points), []).append((index, points))
    found: list[Optional[tuple[np.ndarray, np.ndarray]]] = [None] * len(records)
    for members in grouped.values():
        world, corners = world_bounds(
            np.stack([points for _index, points in members]),
            np.stack([np.asarray(records[index][2], dtype='d')
                      for index, _points in members]),
        )
        for at, (index, _points) in enumerate(members):
            found[index] = (world[at], corners[at])
    return found


# Bounds for a per-light requested shadow-map resolution.
SHADOW_MIN_RESOLUTION = 256
SHADOW_MAX_RESOLUTION = 8192


def per_light_shadow_resolution(lights: list[Any], default_resolution: int) -> int:
    """Resolution for the shadow maps, from the casting lights.

    They share one physical depth array, so one resolution serves every slot:
    the largest any light asks for, which keeps detail for the pickiest of them,
    clamped to a range a driver will allocate. A light leaving the field unset
    asks for nothing.

    Bias is not settled here. It is a count of shadow texels, converted into each
    map's own depth units where that map is built (``shadowmath.depth_bias_terms``),
    so every light's ``shadowBias`` reaches its own shadow rather than the largest
    of them reaching all.
    """
    resolutions = [int(r) for r in (getattr(light, 'shadowMapResolution', None)
                                    for light in lights) if r]
    resolution = max(resolutions) if resolutions else default_resolution
    return int(max(SHADOW_MIN_RESOLUTION, min(resolution, SHADOW_MAX_RESOLUTION)))
