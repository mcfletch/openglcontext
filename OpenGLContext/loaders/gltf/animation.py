"""glTF 2.0 animation: the runtime engine and its load-time parsing.

Two halves of one concern:

* **Runtime** (pure Python/numpy, no GL, no network): :class:`Sampler` /
  :class:`Channel` / :class:`Animation` evaluate keyframe channels at a time ``t``
  (STEP / LINEAR / slerp'd rotation / CUBICSPLINE, clamped outside the key range);
  :class:`Player` writes the interpolated TRS, morph weights and
  KHR_animation_pointer values onto the scenegraph ``Transform`` nodes the loader
  built, and :class:`Skin` assembles per-joint matrices for linear-blend skinning.
  ``player.evaluate(t)`` once per frame is the whole runtime contract.

* **Parsing** (:func:`_build_animations` and friends): read ``g.animations`` and a
  document's skins / morph targets into those runtime objects at load time,
  resolving KHR_animation_pointer JSON pointers to live-scenegraph setters.

The parse half runs once at load, feeding the runtime half that runs every frame.
A loaded :class:`~OpenGLContext.loaders.gltf.scene.GLTFScene` exposes a bound
:class:`Player` via :meth:`GLTFScene.player`.
"""
from __future__ import annotations

import logging
import math
from bisect import bisect_right
from collections.abc import Callable, Collection, Iterable, Sequence
from functools import partial
from typing import TYPE_CHECKING, Any, Optional

import numpy as np

from vrml.vrml97 import transformmatrix

from vrml.x3d import nodes as x3d

from OpenGLContext.loaders.gltf.materials import (
    MATERIAL_EXTENSION_FIELDS,
    GLTF_TEXTURE_KEYS, khr_transform_matrix, khr_transform_params,
)
from OpenGLContext.scenegraph.texturemapping import channel_labels, transform_for
from OpenGLContext.loaders.resolver import Resolver
from OpenGLContext.loaders.gltf.accessors import _read_floats

if TYPE_CHECKING:
    import pygltflib

log = logging.getLogger(__name__)


# ======================================================================
# Runtime: interpolation + scenegraph binding (evaluated per frame)
# ======================================================================

# glTF stores quaternions as [x, y, z, w].
def quat_normalize(q: np.ndarray) -> np.ndarray:
    q = np.asarray(q, dtype='d')
    n = np.linalg.norm(q)
    return q / n if n else np.array([0.0, 0.0, 0.0, 1.0])


def quat_slerp(q0: np.ndarray, q1: np.ndarray, u: float) -> np.ndarray:
    """Spherical linear interpolation of two [x,y,z,w] quaternions.

    Takes the shorter arc (flips ``q1`` when the dot product is negative) and
    falls back to normalised lerp for nearly-parallel inputs, where the ``sin``
    denominator underflows.
    """
    q0 = quat_normalize(q0)
    q1 = quat_normalize(q1)
    dot = float(np.dot(q0, q1))
    if dot < 0.0:
        q1 = -q1
        dot = -dot
    if dot > 0.9995:
        return quat_normalize(q0 + u * (q1 - q0))
    theta0 = math.acos(max(-1.0, min(1.0, dot)))
    sin0 = math.sin(theta0)
    theta = theta0 * u
    s0 = math.sin(theta0 - theta) / sin0
    s1 = math.sin(theta) / sin0
    return quat_normalize(s0 * q0 + s1 * q1)


def quat_multiply(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Compose two [x,y,z,w] quaternions: the rotation ``b`` then the rotation ``a``."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array([
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ])


def vrml_to_quat_xyzw(rotation: Sequence[float]) -> np.ndarray:
    """VRML97 axis-angle (x, y, z, radians) -> glTF quaternion [x,y,z,w]."""
    x, y, z, angle = (float(v) for v in rotation)
    axis = np.array([x, y, z], dtype='d')
    length = float(np.linalg.norm(axis))
    if length < 1e-12:
        return np.array([0.0, 0.0, 0.0, 1.0])
    axis = axis / length
    half = angle / 2.0
    return np.concatenate([axis * math.sin(half), [math.cos(half)]])


def quat_xyzw_to_vrml(q: "Sequence[float] | np.ndarray") -> tuple[float, float, float, float]:
    """glTF quaternion [x,y,z,w] -> VRML97 axis-angle (x, y, z, radians).

    Written in scalar arithmetic: the player calls it for every rotation it
    writes in a frame, where building arrays costs more than the arithmetic.
    A quaternion of no length is the identity, and one that turns by nothing
    (or a whole turn) names the field's default axis.
    """
    x, y, z, w = q
    length = math.sqrt(x * x + y * y + z * z + w * w)
    if length:
        x, y, z, w = x / length, y / length, z / length, w / length
    else:
        x, y, z, w = 0.0, 0.0, 0.0, 1.0
    w = max(-1.0, min(1.0, w))
    s = math.sqrt(max(0.0, 1.0 - w * w))
    if s < 1e-8:
        return (0.0, 1.0, 0.0, 0.0)
    return (float(x / s), float(y / s), float(z / s), 2.0 * math.acos(w))


# ----------------------------------------------------------------------
# The same arithmetic over a whole skeleton at once
# ----------------------------------------------------------------------
# A pose is one rotation per joint, and a blend is the same few operations
# repeated over every one of them. These take ``(N, 4)`` and answer for all N
# rows, taking the same branches per row that the helpers above take per call,
# so the two agree row for row -- see tests/unit/scenegraph/test_quaternion_arrays.py.

#: Below this the slerp denominator underflows and a normalised lerp is used
#: instead; the same threshold the one-at-a-time slerp turns at.
_SLERP_LINEAR_ABOVE = 0.9995

#: The identity rotation, as glTF stores one.
_IDENTITY_ROTATION = np.array([0.0, 0.0, 0.0, 1.0])


def quat_normalize_rows(q: np.ndarray) -> np.ndarray:
    """``(N, 4)`` quaternions scaled to unit length; a zero row becomes identity.

    The length is taken from the dot product rather than ``linalg.norm``, and
    the zero-row case is filled in afterwards rather than by pre-building an
    array of identities to divide into: on the few dozen rows a skeleton has,
    what a call costs is almost entirely what it sets up.
    """
    q = np.asarray(q, dtype='d').reshape(-1, 4)
    lengths = np.sqrt((q * q).sum(axis=1))
    empty = lengths == 0.0
    if empty.any():
        lengths = np.where(empty, 1.0, lengths)
        out = q / lengths[:, None]
        out[empty] = _IDENTITY_ROTATION
        return np.asarray(out)
    return np.asarray(q / lengths[:, None])


def quat_slerp_rows(q0: np.ndarray, q1: np.ndarray,
                    u: Any) -> np.ndarray:
    """Spherical linear interpolation row by row.

    ``u`` is one fraction for every row or a fraction per row -- a cross-fade
    weights each joint by whatever drove it, so both are wanted.
    """
    fraction = np.atleast_1d(np.asarray(u, dtype='d'))
    # A cross-fade spends nearly all of its life at one end or the other, and
    # at the start of it there is nothing to interpolate.
    if fraction.size == 1 and fraction[0] == 0.0:
        return quat_normalize_rows(q0)
    a = quat_normalize_rows(q0)
    b = quat_normalize_rows(q1)
    dot = np.sum(a * b, axis=1)
    # The shorter arc: a quaternion and its negation are one rotation.
    b = np.where((dot < 0.0)[:, None], -b, b)
    dot = np.abs(dot)
    theta0 = np.arccos(np.clip(dot, -1.0, 1.0))
    sin0 = np.sin(theta0)
    near = dot > _SLERP_LINEAR_ABOVE
    safe = np.where(near, 1.0, sin0)          # keep the unused branch finite
    theta = theta0 * fraction
    s0 = (np.sin(theta0 - theta) / safe)[:, None]
    s1 = (np.sin(theta) / safe)[:, None]
    fraction_column = np.broadcast_to(fraction, dot.shape)[:, None]
    return quat_normalize_rows(np.where(
        near[:, None], a + fraction_column * (b - a), s0 * a + s1 * b))


def quat_multiply_rows(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Compose row by row: the rotation ``b`` then the rotation ``a``."""
    a = np.asarray(a, dtype='d').reshape(-1, 4)
    b = np.asarray(b, dtype='d').reshape(-1, 4)
    ax, ay, az, aw = a[:, 0], a[:, 1], a[:, 2], a[:, 3]
    bx, by, bz, bw = b[:, 0], b[:, 1], b[:, 2], b[:, 3]
    return np.stack([
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ], axis=1)


def quat_conjugate_rows(q: np.ndarray) -> np.ndarray:
    """The inverse of each unit ``[x, y, z, w]`` row."""
    out = quat_normalize_rows(q)
    out[:, :3] *= -1.0
    return out


def quat_xyzw_to_vrml_rows(q: np.ndarray) -> np.ndarray:
    """``(N, 4)`` quaternions -> ``(N, 4)`` VRML97 axis-angle (x, y, z, radians)."""
    unit = quat_normalize_rows(q)
    w = np.clip(unit[:, 3], -1.0, 1.0)
    angle = 2.0 * np.arccos(w)
    s = np.sqrt(np.maximum(0.0, 1.0 - w * w))
    # Where the axis terms vanish -- no rotation, or a full turn -- any axis
    # names the same rotation, so the field's own default is written.
    vanished = s < 1e-8
    safe = np.where(vanished, 1.0, s)
    out = np.empty((len(unit), 4), dtype='d')
    out[:, :3] = unit[:, :3] / safe[:, None]
    out[:, 3] = angle
    out[vanished] = (0.0, 1.0, 0.0, 0.0)
    return out


_INTERP = ('STEP', 'LINEAR', 'CUBICSPLINE')


def _unit(row: Sequence[float]) -> list[float]:
    """``row`` scaled to unit length; a zero row is the identity rotation."""
    length = math.sqrt(sum(v * v for v in row))
    return [v / length for v in row] if length else [0.0, 0.0, 0.0, 1.0]


def _slerp(a: Sequence[float], b: Sequence[float], u: float) -> tuple[float, float, float, float]:
    """:func:`quat_slerp` of two unit quaternions in scalar arithmetic."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    dot = ax * bx + ay * by + az * bz + aw * bw
    if dot < 0.0:
        bx, by, bz, bw, dot = -bx, -by, -bz, -bw, -dot
    if dot > 0.9995:
        s0, s1 = 1.0 - u, u
    else:
        theta0 = math.acos(max(-1.0, min(1.0, dot)))
        theta = theta0 * u
        sin0 = math.sin(theta0)
        s0 = math.sin(theta0 - theta) / sin0
        s1 = math.sin(theta) / sin0
    x, y, z, w = s0 * ax + s1 * bx, s0 * ay + s1 * by, s0 * az + s1 * bz, s0 * aw + s1 * bw
    length = math.sqrt(x * x + y * y + z * z + w * w)
    if not length:
        return (0.0, 0.0, 0.0, 1.0)
    return (x / length, y / length, z / length, w / length)


class Sampler(object):
    """One animation sampler: keyframe times + output values + interpolation.

    ``values`` is ``(N, C)`` for STEP/LINEAR and ``(3N, C)`` for CUBICSPLINE
    (each key is ``[inTangent, value, outTangent]``). ``is_rotation`` selects
    quaternion-aware interpolation (slerp / renormalise).
    """

    def __init__(self, times: np.ndarray, values: np.ndarray,
                 interpolation: str = 'LINEAR', is_rotation: bool = False) -> None:
        self.times = np.ascontiguousarray(times, dtype='d').ravel()
        self.values = np.ascontiguousarray(values, dtype='d')
        if self.values.ndim == 1:
            self.values = self.values.reshape(-1, 1)
        if interpolation not in _INTERP:
            interpolation = 'LINEAR'
        self.interpolation = interpolation
        self.is_rotation = is_rotation
        #: The keys as plain numbers, made the first time :meth:`sample` is asked.
        self._plain: Optional[tuple[list[float], list[tuple[float, ...]]]] = None

    @property
    def duration(self) -> float:
        return float(self.times[-1]) if len(self.times) else 0.0

    def sample(self, t: float) -> Sequence[float]:
        """The value at ``t``, as a sequence of floats that is not to be changed.

        The value :meth:`evaluate` answers, found in scalar arithmetic over the
        keys held as plain numbers: a frame of a few hundred channels spends
        most of its time in what an array costs to make, not in the
        interpolation. A cubic spline is answered by :meth:`evaluate`.
        """
        if self.interpolation == 'CUBICSPLINE' or not len(self.times):
            return list(self.evaluate(t).tolist())
        plain = self._plain
        if plain is None:
            plain = self._plain = self._plain_keys()
        times, keys = plain
        if t <= times[0] or len(times) == 1:
            return keys[0]
        if t >= times[-1]:
            return keys[-1]
        i = bisect_right(times, t) - 1
        span = times[i + 1] - times[i]
        u = (t - times[i]) / span if span > 0 else 0.0
        if u == 0.0 or self.interpolation == 'STEP':
            return keys[i]
        a, b = keys[i], keys[i + 1]
        if self.is_rotation:
            return _slerp(a, b, u)
        return tuple([p + (q - p) * u for p, q in zip(a, b)])

    def _plain_keys(self) -> tuple[list[float], list[tuple[float, ...]]]:
        """The key times and the key values as plain numbers; rotations are made unit length."""
        rows = self.values.tolist()
        if self.is_rotation:
            rows = [_unit(row) for row in rows]
        return self.times.tolist(), [tuple(row) for row in rows]

    def _segment(self, t: float) -> tuple[int, float]:
        """Return (i, u): the segment start index i and the [0,1] fraction u."""
        times = self.times
        n = len(times)
        if t <= times[0]:
            return 0, 0.0
        if t >= times[-1]:
            return n - 1, 0.0
        i = int(np.searchsorted(times, t, side='right')) - 1
        i = max(0, min(i, n - 2))
        dt = times[i + 1] - times[i]
        u = (t - times[i]) / dt if dt > 0 else 0.0
        return i, u

    def evaluate(self, t: float) -> np.ndarray:
        """Interpolated value at time ``t`` as a 1-D float array of length C."""
        n = len(self.times)
        if n == 0:
            return np.zeros(self.values.shape[1])
        i, u = self._segment(t)
        if self.interpolation == 'CUBICSPLINE':
            return self._eval_cubic(i, u, t)
        return np.array(self.sample(t))

    # -- helpers ----------------------------------------------------------
    def _key(self, i: int) -> np.ndarray:
        """Value of keyframe i (accounts for the CUBICSPLINE 3-per-key layout)."""
        if self.interpolation == 'CUBICSPLINE':
            return np.asarray(self.values[3 * i + 1])
        return np.asarray(self.values[i])

    def _eval_cubic(self, i: int, u: float, t: float) -> np.ndarray:
        n = len(self.times)
        if n == 1:
            return np.array(self.values[1])           # the sole key's value
        if t <= self.times[0]:
            return np.array(self.values[1])
        if t >= self.times[-1]:
            return np.array(self.values[3 * (n - 1) + 1])
        dt = self.times[i + 1] - self.times[i]
        v0 = self.values[3 * i + 1]
        b0 = self.values[3 * i + 2]                   # out-tangent of key i
        v1 = self.values[3 * (i + 1) + 1]
        a1 = self.values[3 * (i + 1)]                 # in-tangent of key i+1
        u2 = u * u
        u3 = u2 * u
        h00 = 2 * u3 - 3 * u2 + 1
        h10 = u3 - 2 * u2 + u
        h01 = -2 * u3 + 3 * u2
        h11 = u3 - u2
        out = h00 * v0 + h10 * dt * b0 + h01 * v1 + h11 * dt * a1
        if self.is_rotation:
            out = quat_normalize(out)
        return np.asarray(out)


class Channel(object):
    """Binds a sampler to a target node's TRS path or morph ``weights``."""

    def __init__(self, node_index: int, path: str, sampler: "Sampler") -> None:
        self.node_index = node_index
        self.path = path              # 'translation'|'rotation'|'scale'|'weights'
        self.sampler = sampler


class PointerChannel(object):
    """A KHR_animation_pointer channel: a sampler driving an arbitrary property via
    a resolved ``setter(value)`` (built by the loader against the live scenegraph --
    a material factor, texture transform, node visibility or light property)."""

    def __init__(self, sampler: "Sampler", setter: Callable[..., Any],
                 pointer: Optional[str] = '') -> None:
        self.sampler = sampler
        self.setter = setter
        self.pointer = pointer


class Animation(object):
    """A named set of channels; ``duration`` is the longest sampler."""

    def __init__(self, name: Optional[str], channels: Iterable["Channel"],
                 pointer_channels: Optional[Iterable["PointerChannel"]] = None) -> None:
        self.name = name or ''
        self.channels: list = list(channels)
        self.pointer_channels: list = list(pointer_channels or [])
        self._duration: Optional[float] = None

    @property
    def duration(self) -> float:
        """How long the clip runs: the longest of its samplers.

        Worked out on first asking and kept, because a playing track reads it
        every frame and a character clip carries a couple of hundred channels.
        A clip given more channels afterwards is re-measured by clearing
        ``_duration``.
        """
        if self._duration is None:
            self._duration = max(
                (c.sampler.duration
                 for c in self.channels + self.pointer_channels), default=0.0)
        return self._duration

    def evaluate(self, t: float) -> dict:
        """Map ``node_index -> {path: value}`` at time ``t`` (value is an array).

        ``rotation`` values are the raw glTF [x,y,z,w] quaternion; ``translation``
        and ``scale`` are 3-vectors; ``weights`` is the morph-weight vector.
        """
        out: dict = {}
        for ch in self.channels:
            out.setdefault(ch.node_index, {})[ch.path] = ch.sampler.evaluate(t)
        return out


def _node_local_rv(transform_node: Any) -> np.ndarray:
    """Row-vector local matrix of a Transform/MatrixTransform (current field values)."""
    baked = getattr(transform_node, '_forward', None)
    if baked is not None:
        return np.asarray(baked, dtype='d')
    m = np.asarray(transformmatrix.transformMatrix(
        translation=transform_node.translation,
        rotation=transform_node.rotation,
        scale=transform_node.scale,
    ), dtype='d')
    return m if m.shape == (4, 4) else np.eye(4)


def compute_world_matrices(roots: Iterable[int], children: dict,
                           node_transforms: dict) -> dict:
    """Row-vector world matrix per node, from the current Transform field values.

    A top-down pass composing ``world = local @ parent`` (row-vector, matching how
    the renderer builds its modelview), so skin joint matrices use exactly the same
    world space as the mesh's modelview. Recomputed each frame because animated
    joint transforms change.
    """
    worlds: dict = {}

    def walk(idx: int, parent_world: np.ndarray) -> None:
        xform = node_transforms.get(idx)
        local = _node_local_rv(xform) if xform is not None else np.eye(4)
        w = local @ parent_world
        worlds[idx] = w
        for c in children.get(idx, ()):
            walk(c, w)

    for r in roots:
        walk(r, np.eye(4))
    return worlds


def world_matrix(roots: Iterable[int], children: dict,
                 node_transforms: dict, index: int) -> Optional[np.ndarray]:
    """Row-vector world matrix of the node ``index``, from the Transforms above it and its own.

    The same matrix :func:`compute_world_matrices` gives that node, made from the
    nodes between it and its root instead of every node of the tree. None where
    ``index`` is not in the tree.
    """
    parents = {child: parent for parent, kids in children.items() for child in kids}
    chain = [index]
    while chain[-1] in parents:
        chain.append(parents[chain[-1]])
        if len(chain) > len(parents) + 1:
            return None  # a cycle: no root above it
    if chain[-1] not in set(roots):
        return None
    world = np.eye(4)
    for node in reversed(chain):
        xform = node_transforms.get(node)
        world = (_node_local_rv(xform) if xform is not None else np.eye(4)) @ world
    return world


class Skin(object):
    """Linear-blend skin: assembles per-joint matrices and drives its meshes.

    ``inverse_bind`` is the (J,4,4) row-vector inverse-bind stack (glTF's
    column-major MAT4 reshaped without transpose). ``apply(worlds)`` computes, for
    each joint j, ``inverseBind[j] @ world[joint_j] @ inverse(world[meshNode])`` --
    the row-vector form of the Khronos joint matrix, whose ``inverse(meshNode)``
    term cancels the mesh node's own modelview so the skin lives in world space --
    and pushes the stack into each bound mesh.
    """

    def __init__(self, joints: Iterable[int], inverse_bind: np.ndarray,
                 mesh_node: int, meshes: Iterable) -> None:
        self.joints = list(joints)
        self.inverse_bind = np.asarray(inverse_bind, dtype='d')
        self.mesh_node = mesh_node
        self.meshes = list(meshes)

    def apply(self, worlds: dict) -> None:
        node_world = worlds.get(self.mesh_node)
        node_inv = np.linalg.inv(node_world) if node_world is not None else np.eye(4)
        mats = np.empty((len(self.joints), 4, 4), dtype='d')
        for k, j in enumerate(self.joints):
            jw = worlds.get(j, np.eye(4))
            ib = self.inverse_bind[k] if k < len(self.inverse_bind) else np.eye(4)
            mats[k] = ib @ jw @ node_inv
        for mesh in self.meshes:
            mesh.set_skin_matrices(mats)


def _transform_writer(xform: Any, path: str) -> Optional[Callable[[Sequence[float]], None]]:
    """The call that puts a sampled translation, rotation or scale on ``xform``, or None for another path.

    The value is handed over as a single-precision array, which the field
    takes as it is; a tuple would be converted element by element.
    """
    if path == 'translation':
        def write_translation(value: Sequence[float]) -> None:
            xform.translation = np.array(value, 'f')
        return write_translation
    if path == 'scale':
        def write_scale(value: Sequence[float]) -> None:
            xform.scale = np.array(value, 'f')
        return write_scale
    if path == 'rotation':
        def write_rotation(value: Sequence[float]) -> None:
            xform.rotation = np.array(quat_xyzw_to_vrml(value), 'f')
        return write_rotation
    return None


class Player(object):
    """Applies an :class:`Animation` onto bound scenegraph nodes each frame.

    ``node_transforms`` maps a glTF node index to the ``Transform`` the loader
    built for it; ``node_morph`` maps a node index to a list of morph-weight
    setters (one per primitive of the node's mesh). ``loop`` wraps ``t`` by the
    animation duration so playback repeats.
    """

    def __init__(self, animation: "Animation", node_transforms: Optional[dict],
                 node_morph: Optional[dict] = None, loop: bool = True,
                 skins: Optional[Iterable] = None,
                 compute_worlds: Optional[Callable[[], dict]] = None) -> None:
        self.animation = animation
        self.node_transforms = node_transforms or {}
        self.node_morph = node_morph or {}
        self.loop = loop
        # skins re-evaluate after the joint transforms are written; compute_worlds
        # is a no-arg callable returning the current node world-matrix dict.
        self.skins: list = list(skins) if skins else []
        self.compute_worlds = compute_worlds
        #: Pointer channels whose setter raised; held, so each is skipped.
        self._failed_pointers: set[PointerChannel] = set()
        #: What :meth:`evaluate` calls each frame, and the channel counts it was made for.
        self._compiled: Optional[tuple[tuple[int, int], list[tuple[Callable[[float], Sequence[float]], Callable[[Sequence[float]], None]]]]] = None

    @property
    def duration(self) -> float:
        return self.animation.duration

    def time(self, t: float) -> float:
        d = self.duration
        if self.loop and d > 0:
            return float(t) % d
        return float(t)

    def evaluate(self, t: float) -> None:
        """Sample at ``t`` (looped), write bound nodes, then re-skin."""
        tt = self.time(t)
        compiled = self._compiled
        if compiled is None or compiled[0] != self._shape():
            compiled = self._compile()
        for sample, write in compiled[1]:
            write(sample(tt))
        # KHR_animation_pointer: drive arbitrary properties through resolved
        # setters. A setter that raises is reported once and not driven again:
        # it names a fixed property, so it would fail the same way every frame,
        # and the other channels keep playing.
        failed = self._failed_pointers
        for pc in self.animation.pointer_channels:
            if pc in failed:
                continue
            try:
                pc.setter(pc.sampler.sample(tt))
            except Exception:
                failed.add(pc)
                log.exception(
                    'animation %r: pointer %s cannot be set; it is no longer '
                    'animated', self.animation.name, pc.pointer)
        self.update_skins()

    def _shape(self) -> tuple[int, int]:
        return len(self.animation.channels), len(self.animation.pointer_channels)

    def _compile(self) -> tuple[tuple[int, int], list[tuple[Callable[[float], Sequence[float]], Callable[[Sequence[float]], None]]]]:
        """Pair each channel's sampler with the write that puts its value on its node.

        Done once, on the first frame and again when the animation gains or
        loses a channel, so a frame is one call of each pair: the node, its
        field and the kind of value are settled here, not looked up per frame.
        A channel for a node the scene did not build is left out.
        """
        pairs: list[tuple[Callable[[float], Sequence[float]], Callable[[Sequence[float]], None]]] = []
        for channel in self.animation.channels:
            if channel.path == 'weights':
                pairs.append((channel.sampler.sample, partial(self._apply_weights, channel.node_index)))
                continue
            xform = self.node_transforms.get(channel.node_index)
            write = None if xform is None else _transform_writer(xform, channel.path)
            if write is not None:
                pairs.append((channel.sampler.sample, write))
        self._compiled = (self._shape(), pairs)
        return self._compiled

    def update_skins(self) -> None:
        """Recompute joint matrices from the current joint transforms and apply."""
        if not self.skins or self.compute_worlds is None:
            return
        worlds = self.compute_worlds()
        for skin in self.skins:
            skin.apply(worlds)

    def _apply_weights(self, node_index: int, value: Sequence[float]) -> None:
        for setter in self.node_morph.get(node_index, ()):
            setter(np.asarray(value, dtype='f'))


# ======================================================================
# Parsing: read g.animations / skins / morph targets into the objects above
# ======================================================================

_TRS_PATHS = ('translation', 'rotation', 'scale')


def _trs_animated_nodes(g: "pygltflib.GLTF2") -> set:
    """Set of node indices targeted by a translation/rotation/scale channel."""
    out = set()
    for anim in (getattr(g, 'animations', None) or []):
        for ch in (getattr(anim, 'channels', None) or []):
            tgt = getattr(ch, 'target', None)
            if tgt is not None and getattr(tgt, 'node', None) is not None \
                    and getattr(tgt, 'path', None) in _TRS_PATHS:
                out.add(tgt.node)
            elif tgt is not None and getattr(tgt, 'path', None) == 'pointer':
                pointer = ((getattr(tgt, 'extensions', None) or {})
                           .get('KHR_animation_pointer') or {}).get('pointer')
                node = _pointer_node_trs(pointer)
                if node is not None:
                    out.add(node)
    return out


def _sampler_values(g: "pygltflib.GLTF2", samp: "pygltflib.AnimationSampler",
                    times_len: int, interp: str, resolver: Resolver) -> np.ndarray:
    """Read a sampler's output accessor as ``(keys, per_key)`` float64.

    One row per keyframe (or three per keyframe for CUBICSPLINE: in-tangent,
    value, out-tangent). ``per_key`` is 3 for translation/scale, 4 for rotation,
    or the morph-target count for a ``weights`` channel -- all recovered from the
    total component count so a single reshape handles every path uniformly.
    """
    raw = _read_floats(g, samp.output, resolver, precise=True)
    total = int(np.asarray(raw).size)
    divisor = (3 * times_len) if interp == 'CUBICSPLINE' else times_len
    if divisor <= 0 or total % divisor:
        raise ValueError(
            "glTF animation sampler output (%d values) is not divisible into %d "
            "keyframe rows" % (total, divisor))
    return np.ascontiguousarray(raw, dtype='d').reshape(divisor, total // divisor)


def own_texture_transform(appearance: Any, channel: str) -> Optional[Any]:
    """The ``TextureTransformMatrix3D`` that moves ``channel``'s texture and
    no other, or None where the channel has no texture or another kind of
    transform.

    A texture with no transform is given one, of the identity, through the
    coordinate set it reads; one sharing a transform with another channel (the
    loader makes one per distinct transform) is given a copy of its own. Each
    is a new entry of the appearance's ``MultiTextureTransform`` under a new
    mapping label, which the channel's ``...TextureMapping`` field is set to.
    """
    material = getattr(appearance, 'material', None)
    labels = channel_labels(material)
    label = labels.get(channel)
    fields = getattr(material, 'CHANNELS', None)
    if label is None or not fields or channel not in fields:
        return None
    transform = transform_for(appearance, label) if label else None
    if transform is not None and not isinstance(transform, x3d.TextureTransformMatrix3D):
        return None
    shared = any(other != channel and found == label for other, found in labels.items())
    if transform is not None and not shared:
        return transform
    current = getattr(appearance, 'textureTransform', None)
    if current and not isinstance(current, x3d.MultiTextureTransform):
        return None
    entries = list(current.textureTransform) if current else []
    taken = {str(getattr(entry, 'mapping', '')) for entry in entries}
    coordinates = label.split(':')[0] or 'TEXCOORD_0'
    index = len(entries)
    while '%s:%d' % (coordinates, index) in taken:
        index += 1
    mapping = '%s:%d' % (coordinates, index)
    matrix = (np.array(transform.matrix, 'f') if transform is not None
              else khr_transform_matrix())
    own = x3d.TextureTransformMatrix3D(mapping=mapping, matrix=matrix)
    appearance.textureTransform = x3d.MultiTextureTransform(textureTransform=entries + [own])
    setattr(material, fields[channel] + 'Mapping', mapping)
    return own


#: Each glTF textureInfo key's channel.
_TEXTURE_KEY_CHANNEL = {key: channel for channel, key in GLTF_TEXTURE_KEYS.items()}


def _texture_transform_setter(appearance: Any, texture_key: str,
                              component: str) -> "Optional[Callable[..., None]]":
    """A setter for one component of a texture's KHR_texture_transform, or None

    The transform is the channel's own ``TextureTransformMatrix3D``
    (:func:`own_texture_transform`), made where the texture declared none.
    Setting one component keeps the others, which are read back from the
    matrix.
    """
    channel = _TEXTURE_KEY_CHANNEL.get(texture_key)
    if channel is None or component not in ('offset', 'rotation', 'scale'):
        return None
    transform = own_texture_transform(appearance, channel)
    if transform is None:
        return None

    def set_transform(value: Any) -> None:
        params = khr_transform_params(transform.matrix)
        given = np.ravel(np.asarray(value, dtype='d'))
        params[component] = float(given[0]) if component == 'rotation' else [
            float(given[0]), float(given[1])]
        transform.matrix = khr_transform_matrix(
            offset=tuple(params['offset']), rotation=params['rotation'],
            scale=tuple(params['scale']))
    return set_transform


#: The core material properties a pointer may drive: the JSON path under
#: ``/materials/{}`` -> (what holds it, its field).
_MATERIAL_POINTERS: dict[tuple[str, ...], tuple[str, str]] = {
    ('alphaCutoff',): ('appearance', 'alphaCutoff'),
    ('emissiveFactor',): ('material', 'emissiveColor'),
    ('normalTexture', 'scale'): ('material', 'normalScale'),
    ('extensions', 'KHR_materials_clearcoat', 'clearcoatNormalTexture', 'scale'):
        ('material', 'clearcoatNormalScale'),
    ('occlusionTexture', 'strength'): ('material', 'occlusionStrength'),
    ('pbrMetallicRoughness', 'metallicFactor'): ('material', 'metallic'),
    ('pbrMetallicRoughness', 'roughnessFactor'): ('material', 'roughness'),
}
_MATERIAL_POINTERS.update({
    ('extensions', extension, key): ('material', name)
    for extension, fields in MATERIAL_EXTENSION_FIELDS
    for key, (name, _default) in fields.items()})

#: KHR_lights_punctual properties -> the light node's field.
_LIGHT_POINTERS: dict[tuple[str, ...], str] = {('color',): 'color', ('intensity',): 'intensity',
                   ('range',): 'radius', ('spot', 'innerConeAngle'): 'beamWidth',
                   ('spot', 'outerConeAngle'): 'cutOffAngle'}

#: Camera properties -> the viewpoint's field or the value beside it.
_CAMERA_POINTERS: dict[tuple[str, ...], str] = {
    ('perspective', 'yfov'): 'fieldOfView', ('perspective', 'znear'): 'near',
    ('perspective', 'zfar'): 'far', ('perspective', 'aspectRatio'): 'aspectRatio',
    ('orthographic', 'znear'): 'nearDistance', ('orthographic', 'zfar'): 'farDistance'}

#: An orthographic camera's magnifications -> their place in the window
#: ``(-xmag, -ymag, xmag, ymag)``.
_MAGNIFICATIONS: dict[tuple[str, ...], int] = {('orthographic', 'xmag'): 0, ('orthographic', 'ymag'): 1}

_NODE_TRS = ('translation', 'rotation', 'scale')
_VISIBILITY = ('extensions', 'KHR_node_visibility', 'visible')


def _values(value: Any) -> np.ndarray:
    return np.ravel(np.asarray(value, dtype='d'))


def _assign(holder: Any, field: str) -> Callable[[Any], None]:
    """A setter writing a sampled value to ``holder.field``, as wide as the field is."""
    width = int(np.size(getattr(holder, field)))

    def assign(value: Any) -> None:
        given = _values(value)
        setattr(holder, field, float(given[0]) if width == 1 else
                tuple(float(v) for v in given[:width]))
    return assign


class PointerTargets:
    """What a KHR_animation_pointer may drive in one built scene, by glTF index.

    The scene builder fills it as it builds: each node's transform and morph
    setters, each punctual light's nodes (one per node that carries it), each
    camera's viewpoints, each material's appearance, and the document's
    image-based lights. :meth:`setter` resolves a
    pointer against it.
    """

    def __init__(self, g: "pygltflib.GLTF2", node_transforms: Optional[dict] = None,
                 node_morph: Optional[dict] = None, appearances: Optional[dict] = None,
                 lights: Optional[dict] = None, viewpoints: Optional[dict] = None,
                 image_lights: Any = None) -> None:
        self.g = g
        self.node_transforms = node_transforms if node_transforms is not None else {}
        self.node_morph = node_morph if node_morph is not None else {}
        self.appearances = appearances if appearances is not None else {}
        #: light index -> the light nodes built for it
        self.lights: dict[int, list] = lights if lights is not None else {}
        #: camera index -> the Viewpoints built for it
        self.viewpoints: dict[int, list] = viewpoints if viewpoints is not None else {}
        #: The document's EXT_lights_image_based lights, read by index
        #: (``imagebased.ImageLights``), or None
        self.image_lights = image_lights

    def setter(self, pointer: str) -> Optional[Callable[[Any], None]]:
        """A ``setter(value)`` for the property ``pointer`` names, or None where
        this engine has nothing that property drives."""
        tokens = [token for token in pointer.split('/') if token]
        try:
            if len(tokens) >= 3 and tokens[0] == 'nodes':
                return self._node(int(tokens[1]), tuple(tokens[2:]))
            if len(tokens) >= 3 and tokens[0] == 'materials':
                return self._material(int(tokens[1]), tuple(tokens[2:]))
            if len(tokens) >= 3 and tokens[0] == 'cameras':
                return self._camera(int(tokens[1]), tuple(tokens[2:]))
            if tokens[:3] == ['extensions', 'KHR_lights_punctual', 'lights'] and len(tokens) >= 5:
                return self._light(int(tokens[3]), tuple(tokens[4:]))
            if tokens[:3] == ['extensions', 'EXT_lights_image_based', 'lights'] \
                    and len(tokens) == 5:
                return self._image_light(int(tokens[3]), tokens[4])
        except (ValueError, IndexError, TypeError, AttributeError):
            return None
        return None

    def _node(self, index: int, path: tuple[str, ...]) -> Optional[Callable[[Any], None]]:
        transform = self.node_transforms.get(index)
        if path == _VISIBILITY and transform is not None:
            def set_visible(value: Any, transform: Any = transform) -> None:
                visible = bool(_values(value)[0] >= 0.5)
                if bool(transform.visible) != visible:
                    transform.visible = visible
            return set_visible
        if path in (('translation',), ('scale',)) and transform is not None:
            return _assign(transform, path[0])
        if path == ('rotation',) and transform is not None:
            def set_rotation(value: Any, transform: Any = transform) -> None:
                transform.rotation = quat_xyzw_to_vrml(_values(value)[:4])
            return set_rotation
        setters = self.node_morph.get(index)
        if setters and path[0] == 'weights':
            weights = np.array(self._initial_weights(index), dtype='d')
            if len(path) == 1:
                def set_weights(value: Any, setters: list = setters) -> None:
                    given = np.asarray(_values(value), dtype='f')
                    for setter in setters:
                        setter(given)
                return set_weights
            if len(path) == 2:
                target = int(path[1])
                if not 0 <= target < len(weights):
                    return None

                def set_weight(value: Any, setters: list = setters,
                               weights: np.ndarray = weights, target: int = target) -> None:
                    weights[target] = _values(value)[0]
                    for setter in setters:
                        setter(np.asarray(weights, dtype='f'))
                return set_weight
        return None

    def _initial_weights(self, index: int) -> list:
        node = self.g.nodes[index]
        weights = getattr(node, 'weights', None)
        mesh = self.g.meshes[node.mesh] if node.mesh is not None else None
        if weights is None and mesh is not None:
            weights = getattr(mesh, 'weights', None)
        if weights is None and mesh is not None:
            targets = max((len(getattr(p, 'targets', None) or []) for p in mesh.primitives),
                          default=0)
            weights = [0.0] * targets
        return list(weights or [])

    def _material(self, index: int, path: tuple[str, ...]) -> Optional[Callable[[Any], None]]:
        appearance = self.appearances.get(index)
        if appearance is None:
            return None
        material = appearance.material
        if len(path) >= 4 and path[-2] == 'KHR_texture_transform':
            return _texture_transform_setter(appearance, path[-4], path[-1])
        if path == ('pbrMetallicRoughness', 'baseColorFactor'):
            colour = 'baseColor' if hasattr(material, 'baseColor') else 'emissiveColor'

            def set_base(value: Any, material: Any = material,
                         appearance: Any = appearance, colour: str = colour) -> None:
                given = _values(value)
                setattr(material, colour, tuple(float(v) for v in given[:3]))
                if len(given) > 3 and getattr(appearance, 'alphaMode', 'OPAQUE') != 'OPAQUE':
                    material.transparency = float(1.0 - given[3])
            return set_base
        found = _MATERIAL_POINTERS.get(path)
        if found is None:
            return None
        holder = appearance if found[0] == 'appearance' else material
        if found[1] == 'attenuationDistance':
            def set_distance(value: Any, material: Any = material) -> None:
                distance = float(_values(value)[0])
                material.attenuationDistance = distance if math.isfinite(distance) else 0.0
            return set_distance
        if not hasattr(holder, found[1]):
            return None
        return _assign(holder, found[1])

    def _light(self, index: int, path: tuple[str, ...]) -> Optional[Callable[[Any], None]]:
        field = _LIGHT_POINTERS.get(path)
        lights = [light for light in self.lights.get(index, ()) if hasattr(light, field or '')]
        if field is None or not lights:
            return None
        if field == 'radius':
            def set_range(value: Any, lights: list = lights) -> None:
                reach = float(_values(value)[0])
                for light in lights:
                    # The range is read when a field of the light is set, which the radius is.
                    light._gltf_range = reach
                    light.radius = reach if reach > 0 else float('inf')
            return set_range
        assigners = [_assign(light, field) for light in lights]

        def set_lights(value: Any, assigners: list = assigners) -> None:
            for assign in assigners:
                assign(value)
        return set_lights

    def _image_light(self, index: int, name: str) -> Optional[Callable[[Any], None]]:
        light = self.image_lights.light(index) if self.image_lights is not None else None
        if light is None or name not in ('intensity', 'rotation'):
            return None
        return _assign(light, name)

    def _camera(self, index: int, path: tuple[str, ...]) -> Optional[Callable[[Any], None]]:
        viewpoints = self.viewpoints.get(index, [])
        axis = _MAGNIFICATIONS.get(path)
        if axis is not None and viewpoints:
            def set_magnification(value: Any, viewpoints: list = viewpoints,
                                  axis: int = axis) -> None:
                magnification = float(_values(value)[0])
                for viewpoint in viewpoints:
                    window = [float(v) for v in viewpoint.fieldOfView]
                    if len(window) >= 4:
                        window[axis], window[axis + 2] = -magnification, magnification
                        viewpoint.fieldOfView = window
            return set_magnification
        field = _CAMERA_POINTERS.get(path)
        if field is None or not viewpoints:
            return None

        def set_camera(value: Any, viewpoints: list = viewpoints, field: str = field) -> None:
            for viewpoint in viewpoints:
                setattr(viewpoint, field, float(_values(value)[0]))
        return set_camera


def pointer_is_rotation(pointer: str) -> bool:
    """Whether a pointer names a quaternion, which is interpolated as one: a
    node's rotation or an image-based light's."""
    tokens = [token for token in pointer.split('/') if token]
    if len(tokens) == 3 and tokens[0] == 'nodes':
        return tokens[2] == 'rotation'
    return (len(tokens) == 5 and tokens[:3] == ['extensions', 'EXT_lights_image_based', 'lights']
            and tokens[4] == 'rotation')


def _pointer_node_trs(pointer: Any) -> Optional[int]:
    """The node a pointer moves by translation, rotation or scale, or None."""
    if not isinstance(pointer, str):
        return None
    tokens = [token for token in pointer.split('/') if token]
    if len(tokens) == 3 and tokens[0] == 'nodes' and tokens[2] in _NODE_TRS:
        try:
            return int(tokens[1])
        except ValueError:
            return None
    return None


def _build_animations(g: "pygltflib.GLTF2", resolver: Resolver,
                      targets: Optional[PointerTargets] = None,
                      clips: Optional[Collection[str]] = None) -> list:
    """Parse ``g.animations`` into :class:`Animation` objects: TRS and weights
    channels, and the KHR_animation_pointer channels ``targets`` resolves.

    ``clips`` limits the result to the animations of those names; the keyframes
    of the others are not read.

    A pointer naming a property this engine does not drive is reported once
    and its channel left out; the clip's other channels play.
    """
    targets = targets if targets is not None else PointerTargets(g)
    unresolved: set[str] = set()
    out: list = []
    for anim in (getattr(g, 'animations', None) or []):
        if clips is not None and getattr(anim, 'name', None) not in clips:
            continue
        channels: list = []
        pointer_channels: list = []
        samplers = getattr(anim, 'samplers', None) or []
        for ch in (getattr(anim, 'channels', None) or []):
            tgt = getattr(ch, 'target', None)
            if tgt is None:
                continue
            path = getattr(tgt, 'path', None)
            si = getattr(ch, 'sampler', None)
            if si is None or not (0 <= si < len(samplers)):
                continue
            samp = samplers[si]
            interp = getattr(samp, 'interpolation', None) or 'LINEAR'
            try:
                times = _read_floats(g, samp.input, resolver, precise=True).ravel()
                values = _sampler_values(g, samp, len(times), interp, resolver)
            except (ValueError, KeyError, IndexError) as err:
                log.warning("glTF: skipping animation channel: %s", err)
                continue
            if path == 'pointer':
                ptr = str(((getattr(tgt, 'extensions', None) or {})
                           .get('KHR_animation_pointer', {}) or {}).get('pointer') or '')
                setter = targets.setter(ptr)
                if setter is not None:
                    pointer_channels.append(PointerChannel(
                        Sampler(times, values, interp,
                                is_rotation=pointer_is_rotation(ptr)), setter, ptr))
                elif ptr not in unresolved:
                    unresolved.add(ptr)
                    log.warning("glTF KHR_animation_pointer %r names a property "
                                "that is not animated here; its channel is left out", ptr)
                continue
            if path not in ('translation', 'rotation', 'scale', 'weights'):
                continue
            if getattr(tgt, 'node', None) is None:
                continue
            channels.append(Channel(
                tgt.node, path,
                Sampler(times, values, interp, is_rotation=(path == 'rotation'))))
        if channels or pointer_channels:
            out.append(Animation(getattr(anim, 'name', None), channels,
                                  pointer_channels))
    return out


def _resolve_json_pointer(g: "pygltflib.GLTF2",
                          tokens: list) -> Optional[tuple[Any, str, str]]:
    """Resolve a JSON pointer against a parsed glTF document.

    Walk ``g`` (a pygltflib object tree mixing attributes, lists and extension
    dicts) down ``tokens`` and return (parent, last_token, container_kind), or None
    if any step is missing. ``container_kind`` is 'dict' | 'list' | 'attr'.
    """
    cur = g
    for tok in tokens[:-1]:
        try:
            if isinstance(cur, dict):
                cur = cur[tok]
            elif isinstance(cur, (list, tuple)):
                cur = cur[int(tok)]
            else:
                cur = getattr(cur, tok)
        except (KeyError, IndexError, AttributeError, ValueError, TypeError):
            return None
        if cur is None:
            return None
    last = tokens[-1]
    if isinstance(cur, dict):
        return cur, last, 'dict'
    if isinstance(cur, (list, tuple)):
        return cur, last, 'list'
    return cur, last, 'attr'


def _register_morph(node: Any, node_index: int, shapes: list, g: "pygltflib.GLTF2",
                    node_morph: dict) -> None:
    """Register a node's morph-weight setters and apply its default weights.

    A node's ``weights`` override its mesh's ``weights`` (glTF spec); either
    supplies the initial morph pose. The setters (one per morphable primitive)
    are stored so the animation Player's ``weights`` channel can drive them.
    """
    # A material hook may have put something with no geometry of its own in a
    # primitive's place; what has no morph targets has no setter either way.
    setters = [s.geometry.set_morph_weights for s, _ in shapes
               if getattr(getattr(s, 'geometry', None), 'morph_targets', None)]
    if not setters:
        return
    node_morph[node_index] = setters
    weights = getattr(node, 'weights', None)
    if weights is None:
        weights = getattr(g.meshes[node.mesh], 'weights', None)
    if weights:
        for setter in setters:
            setter(weights)


def _read_inverse_bind(g: "pygltflib.GLTF2", skin_def: "pygltflib.Skin", njoints: int,
                       resolver: Resolver) -> np.ndarray:
    """(J,4,4) row-vector inverse-bind stack for a skin (identity if unspecified).

    glTF stores each inverse-bind as a column-major MAT4; ``reshape(-1,4,4)`` of
    the flat column-major floats yields the row-vector matrix directly (the same
    no-transpose convention as node ``matrix``).
    """
    ibm_idx = getattr(skin_def, 'inverseBindMatrices', None)
    if ibm_idx is None:
        return np.stack([np.eye(4)] * max(njoints, 1))
    flat = _read_floats(g, ibm_idx, resolver)
    return np.ascontiguousarray(flat, dtype='d').reshape(-1, 4, 4)


def _register_skin(node: Any, node_index: int, shapes: list, g: "pygltflib.GLTF2",
                   resolver: Resolver, skins: list) -> None:
    """Build a Skin for a node that references one (its meshes + joint matrices)."""
    if getattr(node, 'skin', None) is None or not getattr(g, 'skins', None):
        return
    if not (0 <= node.skin < len(g.skins)):
        return
    skin_meshes = [s.geometry for s, _ in shapes
                   if getattr(getattr(s, 'geometry', None),
                              'skin_joints', None) is not None]
    if not skin_meshes:
        return
    sd = g.skins[node.skin]
    joints = list(getattr(sd, 'joints', None) or [])
    inv_bind = _read_inverse_bind(g, sd, len(joints), resolver)
    skins.append(Skin(joints=joints, inverse_bind=inv_bind,
                      mesh_node=node_index, meshes=skin_meshes))
