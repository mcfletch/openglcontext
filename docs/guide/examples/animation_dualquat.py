"""Linear blend skinning pinches a twisted tube into a candy wrapper. This module twists the same tube with dual-quaternion skinning.

A tube of radius 1 m stands on the y axis between y = -1 and y = 1.  Joint 0 holds the lower end still and joint 1 turns the upper end about the
tube's own axis.  A vertex at height ``y`` follows both joints with the weight ``(y + 1) / 2`` on joint 1.  Linear blend skinning averages the two
matrices of a vertex, and the average of two rotations about one axis is a rotation that also shrinks the plane it turns in: the middle of the tube
narrows to a point at a twist of 180 degrees.  Dual-quaternion skinning (Kavan et al., 2007) averages the rigid motions instead and keeps the radius.

The engine's palette holds matrices and its vertex stage is linear blend skinning (``skin_of`` of ``shaders/slang/_lit_vertex.slang``); this module is the
comparison the guide's skinning section draws.  It does not run on the device.

Run it with ``python docs/guide/examples/animation_dualquat.py``.
"""
from __future__ import annotations

import math

import numpy as np

__all__ = ['bend_rotation', 'blend_dual_quaternions', 'dual_quaternion_skin', 'linear_skin', 'main', 'ring_radii', 'tube', 'twist_rotation']

#: Points on each ring of the tube.
SIDES = 16


def tube(rings: int = 21, radius: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """The points of the tube, ``(rings * SIDES, 3)``, and the weight of joint 1 at each, ``(rings * SIDES,)``: 0 at y = -1 and 1 at y = 1."""
    heights = np.linspace(-1.0, 1.0, rings)
    angles = np.linspace(0.0, 2.0 * math.pi, SIDES, endpoint=False)
    points = np.array([(radius * math.cos(a), y, radius * math.sin(a)) for y in heights for a in angles])
    return points, (points[:, 1] + 1.0) / 2.0


def twist_rotation(angle: float) -> np.ndarray:
    """The 3 by 3 rotation of ``angle`` radians about the y axis, for a column vector."""
    cos, sin = math.cos(angle), math.sin(angle)
    return np.array([[cos, 0.0, sin], [0.0, 1.0, 0.0], [-sin, 0.0, cos]])


def bend_rotation(angle: float) -> np.ndarray:
    """The 3 by 3 rotation of ``angle`` radians about the z axis, for a column vector."""
    cos, sin = math.cos(angle), math.sin(angle)
    return np.array([[cos, -sin, 0.0], [sin, cos, 0.0], [0.0, 0.0, 1.0]])


def linear_skin(points: np.ndarray, weight: np.ndarray, rotation: np.ndarray) -> np.ndarray:
    """The points under linear blend skinning: joint 0 is the identity, joint 1 turns by ``rotation`` about the origin.

    The blended transform of a point is ``(1 - w) * I + w * R``, which is what a palette of two matrices and two weights gives.
    """
    turned = points @ rotation.T
    return np.asarray((1.0 - weight)[:, None] * points + weight[:, None] * turned)


def rotation_to_quaternion(rotation: np.ndarray) -> np.ndarray:
    """The unit quaternion ``(x, y, z, w)`` of a rotation about an axis through the origin, by the axis and the angle of the matrix."""
    angle = math.acos(max(-1.0, min(1.0, (np.trace(rotation) - 1.0) / 2.0)))
    if angle < 1e-12:
        return np.array([0.0, 0.0, 0.0, 1.0])
    axis = np.array([rotation[2, 1] - rotation[1, 2], rotation[0, 2] - rotation[2, 0], rotation[1, 0] - rotation[0, 1]])
    norm = float(np.linalg.norm(axis))
    if norm < 1e-12:
        # A half turn has a symmetric matrix: the axis is the column of R + I that is not zero.
        column = (rotation + np.eye(3))[:, int(np.argmax(np.diag(rotation)))]
        axis = column / np.linalg.norm(column)
        return np.array([*(axis * math.sin(angle / 2.0)), math.cos(angle / 2.0)])
    return np.array([*(axis / norm * math.sin(angle / 2.0)), math.cos(angle / 2.0)])


def multiply(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The Hamilton product of quaternions ``(..., 4)`` in ``(x, y, z, w)`` order."""
    ax, ay, az, aw = np.moveaxis(a, -1, 0)
    bx, by, bz, bw = np.moveaxis(b, -1, 0)
    return np.stack([aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw,
                     aw * bw - ax * bx - ay * by - az * bz], axis=-1)


def conjugate(q: np.ndarray) -> np.ndarray:
    """The conjugate of quaternions ``(..., 4)``."""
    return np.asarray(q * np.array([-1.0, -1.0, -1.0, 1.0]))


def dual_quaternion(rotation: np.ndarray, shift: np.ndarray) -> np.ndarray:
    """The dual quaternion ``(real, dual)``, ``(2, 4)``, of the rigid motion ``p -> rotation @ p + shift``.

    The real part is the rotation's quaternion ``q``.  The dual part is ``0.5 * t * q`` with ``t`` the shift as a quaternion with no real part.
    """
    real = rotation_to_quaternion(rotation)
    return np.stack([real, 0.5 * multiply(np.array([*shift, 0.0]), real)])


def blend_dual_quaternions(motions: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """The normalised weighted sum of dual quaternions, ``(n, 2, 4)``, for ``motions`` ``(n, k, 2, 4)`` and ``weights`` ``(n, k)``.

    Each real part is flipped to the hemisphere of the first, since ``q`` and ``-q`` are one rotation and a sum of the two would cancel.
    The sum is divided by the length of its real part, which makes it a rigid motion again.
    """
    sign = np.where(np.einsum('nkc,nc->nk', motions[:, :, 0], motions[:, 0, 0]) < 0.0, -1.0, 1.0)
    blended = np.einsum('nk,nkdc->ndc', weights * sign, motions)
    return np.asarray(blended / np.linalg.norm(blended[:, 0], axis=1)[:, None, None])


def dual_quaternion_skin(points: np.ndarray, weight: np.ndarray, rotation: np.ndarray, shift: np.ndarray | None = None) -> np.ndarray:
    """The points under dual-quaternion skinning of the same two joints :func:`linear_skin` blends (joint 1 is ``rotation`` and then ``shift``)."""
    still = dual_quaternion(np.eye(3), np.zeros(3))
    moved = dual_quaternion(rotation, np.zeros(3) if shift is None else shift)
    motions = np.broadcast_to(np.stack([still, moved]), (len(points), 2, 2, 4))
    blended = blend_dual_quaternions(motions, np.stack([1.0 - weight, weight], axis=1))
    real, dual = blended[:, 0], blended[:, 1]
    # The rotation is the real part's; the translation is the vector part of 2 * dual * conjugate(real).
    vector = np.concatenate([points, np.zeros((len(points), 1))], axis=1)
    turned = multiply(multiply(real, vector), conjugate(real))[:, :3]
    return np.asarray(turned + 2.0 * multiply(dual, conjugate(real))[:, :3])


def ring_radii(points: np.ndarray, rings: int = 21) -> np.ndarray:
    """The mean distance from the y axis of each ring of the tube."""
    flat = np.hypot(points[:, 0], points[:, 2]).reshape(rings, SIDES)
    return np.asarray(flat.mean(axis=1))


def main() -> None:
    """Twist the tube by 90 and 180 degrees under both skinning methods and print the narrowest ring; then bend it by 90 degrees."""
    points, weight = tube()
    for degrees in (90, 180):
        rotation = twist_rotation(math.radians(degrees))
        linear = ring_radii(linear_skin(points, weight, rotation)).min()
        dual = ring_radii(dual_quaternion_skin(points, weight, rotation)).min()
        print('twist %3d degrees: narrowest ring %.4f m with linear blending (cos(angle / 2) = %.4f), %.4f m with dual quaternions'
              % (degrees, linear, math.cos(math.radians(degrees) / 2.0), dual))
    bent = bend_rotation(math.radians(90.0))
    middle = np.arange(len(points))[np.abs(points[:, 1]) < 1e-9]
    across = (middle[0], middle[SIDES // 2])
    for name, posed in (('linear blending', linear_skin(points, weight, bent)), ('dual quaternions', dual_quaternion_skin(points, weight, bent))):
        print('bend 90 degrees, %s: the middle ring is %.4f m across' % (name, np.linalg.norm(posed[across[0]] - posed[across[1]])))


if __name__ == '__main__':
    main()
