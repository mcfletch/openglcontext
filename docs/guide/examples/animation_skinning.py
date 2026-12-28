"""Linear blend skinning with the engine's matrices. The joint palette and the weighted sum of the vertex stage are computed in NumPy and checked against a loop over vertices.

``shaders/slang/skeleton_world.slang`` composes the world matrix of each joint, ``skeleton_palette.slang`` turns the world matrices into the joint
palette, and ``skin_of`` and ``pose_of`` of ``shaders/slang/_lit_vertex.slang`` blend four palette matrices for each vertex.  This module does the
same arithmetic in NumPy with the engine's row-vector matrices (a point is a row, ``p * M``, and ``world = local * parent``).  It checks the
vectorised blend against a loop that handles one vertex at a time, and measures how far a bent joint pulls the surface in.

Run it with ``python docs/guide/examples/animation_skinning.py``.
"""
from __future__ import annotations

import math
from typing import NamedTuple

import numpy as np

__all__ = ['MIDDLE_RING', 'Skin', 'affine_inverse', 'bar', 'bend', 'main', 'palette_of', 'ring_width', 'rotation_z', 'skin_loop', 'skin_matrices',
           'skin_vectorised', 'translation', 'world_matrices']

#: Joints that influence one vertex; ``SKIN_LAYOUT`` of ``jointpalette.py`` holds four joints and four weights for each vertex.
INFLUENCES = 4

#: The ring at the middle of the 9-ring bar, whose vertices follow joints 0 and 1 with weight one half each.
MIDDLE_RING = 4


class Skin(NamedTuple):
    """A skinned mesh in its rest pose: ``(n, 3)`` positions and normals, and the ``(n, 4)`` joints and weights of each vertex."""

    positions: np.ndarray
    normals: np.ndarray
    joints: np.ndarray
    weights: np.ndarray


def translation(x: float, y: float, z: float) -> np.ndarray:
    """The row-vector matrix that moves a point by ``(x, y, z)``: the offset is in the last row."""
    matrix = np.eye(4)
    matrix[3, :3] = (x, y, z)
    return matrix


def rotation_z(angle: float) -> np.ndarray:
    """The row-vector matrix that turns a point by ``angle`` radians about the z axis."""
    cos, sin = math.cos(angle), math.sin(angle)
    matrix = np.eye(4)
    matrix[:2, :2] = ((cos, sin), (-sin, cos))
    return matrix


def world_matrices(local: np.ndarray, parent: np.ndarray) -> np.ndarray:
    """The world matrix of each joint of a skeleton, ``(joints, 4, 4)``.

    ``compose_worlds`` of ``skeleton_world.slang`` gives each joint a thread that starts from its own local matrix and multiplies in each
    ancestor's up to the root, which is ``world = local * parent * grandparent ...`` for row vectors.  ``parent`` holds each joint's parent, -1 at a root.
    """
    worlds = np.empty_like(local)
    for joint in range(len(local)):
        composed = local[joint]
        up = int(parent[joint])
        while up >= 0:
            composed = composed @ local[up]
            up = int(parent[up])
        worlds[joint] = composed
    return worlds


def affine_inverse(matrix: np.ndarray) -> np.ndarray:
    """The inverse of a world matrix built from translations, rotations and scales, from the inverse of its 3 by 3 block as ``affine_inverse`` of ``skeleton_palette.slang`` does.

    The block is inverted by the cross products of its rows, and a block with no inverse has the identity for its inverse.
    """
    block = matrix[:3, :3]
    determinant = float(np.dot(block[0], np.cross(block[1], block[2])))
    if determinant == 0.0:
        return np.eye(4)
    inverse = np.stack([np.cross(block[1], block[2]), np.cross(block[2], block[0]), np.cross(block[0], block[1])], axis=1) / determinant
    result = np.eye(4)
    result[:3, :3] = inverse
    result[3, :3] = -matrix[3, :3] @ inverse
    return result


def palette_of(world: np.ndarray, inverse_bind: np.ndarray, mesh_world: np.ndarray | None = None) -> np.ndarray:
    """The joint palette, ``(joints, 4, 4)``: ``inverse_bind * world * inverse(mesh_world)`` for each joint, as ``compose_palette`` of ``skeleton_palette.slang`` writes it.

    The inverse of the mesh node's own world matrix cancels the matrix the mesh is drawn with, so a skinned vertex stays in the space it was modelled in.
    """
    node_inverse = np.eye(4) if mesh_world is None else affine_inverse(mesh_world)
    return np.asarray(inverse_bind @ world @ node_inverse)


def bar(rings: int = 9, height: float = 4.0, half: float = 0.6) -> Skin:
    """A square bar standing on the y axis from ``-height / 2`` to ``height / 2``, bound to joint 0 below the middle and joint 1 above it.

    The rings between the lower and upper thirds blend the two joints.  Four vertices form each ring, each with the outward normal of its side.
    """
    positions, normals, joints, weights = [], [], [], []
    sides = ((-half, -half, 0.0, -1.0), (half, -half, 1.0, 0.0), (half, half, 0.0, 1.0), (-half, half, -1.0, 0.0))
    for ring in range(rings):
        along = ring / (rings - 1)
        blend = float(np.clip((along - 0.35) / 0.3, 0.0, 1.0))
        for x, z, nx, nz in sides:
            positions.append((x, (along - 0.5) * height, z))
            normals.append((nx, 0.0, nz))
            joints.append((0, 1, 0, 0))
            weights.append((1.0 - blend, blend, 0.0, 0.0))
    return Skin(np.array(positions), np.array(normals), np.array(joints), np.array(weights))


def skin_matrices(palette: np.ndarray, joints: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """The matrix of each vertex, ``(n, 4, 4)``: the weights times the four palette matrices its joints name (``skin_of`` of ``_lit_vertex.slang``)."""
    return np.asarray(np.einsum('nk,nkab->nab', weights, palette[joints]))


def skin_vectorised(skin: Skin, palette: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The posed positions and unit normals of every vertex at once (``pose_of`` of ``_lit_vertex.slang``).

    The normal is turned by the upper 3 by 3 block of the blended matrix and normalised.  The block is not inverted and transposed, so a joint that scales unevenly skews it.
    """
    blended = skin_matrices(palette, skin.joints, skin.weights)
    homogeneous = np.concatenate([skin.positions, np.ones((len(skin.positions), 1))], axis=1)
    posed = np.einsum('na,nab->nb', homogeneous, blended)[:, :3]
    turned = np.einsum('na,nab->nb', skin.normals, blended[:, :3, :3])
    return posed, turned / np.linalg.norm(turned, axis=1, keepdims=True)


def skin_loop(skin: Skin, palette: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The same posed positions and normals as :func:`skin_vectorised`, one vertex and one influence at a time."""
    positions = np.zeros_like(skin.positions)
    normals = np.zeros_like(skin.normals)
    for vertex in range(len(skin.positions)):
        blended = np.zeros((4, 4))
        for slot in range(INFLUENCES):
            blended += skin.weights[vertex, slot] * palette[skin.joints[vertex, slot]]
        positions[vertex] = (np.append(skin.positions[vertex], 1.0) @ blended)[:3]
        normal = skin.normals[vertex] @ blended[:3, :3]
        normals[vertex] = normal / np.linalg.norm(normal)
    return positions, normals


def bend(angle: float) -> np.ndarray:
    """The palette of a two-joint bar whose upper joint turns by ``angle`` radians about the z axis through the middle of the bar.

    Joint 0 is the root at the foot of the bar, 2 m below the middle.  Joint 1 is its child, 2 m above it, at the middle.  The bind pose has
    the identity for a palette, which the example's test checks.
    """
    local = np.stack([translation(0.0, -2.0, 0.0), rotation_z(angle) @ translation(0.0, 2.0, 0.0)])
    bind = np.stack([translation(0.0, -2.0, 0.0), translation(0.0, 2.0, 0.0) @ translation(0.0, -2.0, 0.0)])
    inverse_bind = np.stack([np.linalg.inv(matrix) for matrix in bind])
    return palette_of(world_matrices(local, np.array([-1, 0])), inverse_bind)


def ring_width(skin: Skin, positions: np.ndarray, ring: int) -> float:
    """The distance along x between the first two vertices of ring ``ring``, the two on the bar's back face (``z = -half``)."""
    first = ring * 4
    return float(np.linalg.norm(positions[first + 1] - positions[first]))


def main() -> None:
    """Pose the bar at 0, 30, 60 and 90 degrees, check the vectorised blend against the loop and print the width of the middle ring."""
    skin = bar()
    middle = MIDDLE_RING
    rest = ring_width(skin, skin.positions, middle)
    print('width of the middle ring at rest: %.4f' % rest)
    for degrees in (0, 30, 60, 90):
        palette = bend(math.radians(degrees))
        fast, fast_normals = skin_vectorised(skin, palette)
        slow, slow_normals = skin_loop(skin, palette)
        worst = max(float(np.abs(fast - slow).max()), float(np.abs(fast_normals - slow_normals).max()))
        print('bend %2d degrees: the middle ring keeps %.4f of its width (cos(angle / 2) = %.4f), loop and vectorised differ by %.1e'
              % (degrees, ring_width(skin, fast, middle) / rest, math.cos(math.radians(degrees) / 2.0), worst))


if __name__ == '__main__':
    main()
