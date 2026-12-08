"""A bounding volume hierarchy in NumPy: what an acceleration structure is, built by median split and queried by closest hit and any hit.

The structure is a binary tree whose nodes hold an axis-aligned box.  A leaf names a few primitives (here triangles) and an inner node
names two children whose boxes lie inside its own.  A ray that misses a box cannot meet anything below it, so a query visits the boxes the
ray crosses and tests the triangles of the leaves it reaches.  The cost of a query is counted in those two tests.

Four things are shown, each as a function:

* :func:`closest_hit` and :func:`any_hit` against brute force over every triangle, with the box and triangle tests counted;
* :func:`refit`, which keeps the tree's shape and recomputes the boxes after the triangles move, against :func:`build` again;
* :class:`TwoLevel`, a bottom level tree shared by many instances and a top level tree over the instances' boxes, as
  ``VK_KHR_acceleration_structure`` has them: moving an instance rebuilds the top level only;
* :func:`moller_trumbore`, the ray-triangle test of the leaves, which the hardware does in its fixed function.

Run it with ``python docs/guide/examples/rays_bvh.py [--triangles 2000] [--rays 100]``.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

__all__ = [
    'Bvh', 'Counts', 'TwoLevel', 'Triangles', 'any_hit', 'brute_force', 'build', 'closest_hit', 'compare', 'instance_field', 'main', 'make_rays', 'make_triangles',
    'moller_trumbore', 'refit', 'refit_against_rebuild', 'two_level_compare',
]

#: A ray direction component smaller than this is taken to be this, so that the slab test divides by something.
TINY = 1e-12


@dataclass
class Counts:
    """The work of queries: ray-box tests and ray-triangle tests."""

    boxes: int = 0
    triangles: int = 0

    def __iadd__(self, other: Counts) -> Counts:
        self.boxes += other.boxes
        self.triangles += other.triangles
        return self


@dataclass
class Triangles:
    """Triangles as a corner and two edges each, which is what :func:`moller_trumbore` reads."""

    corner: np.ndarray
    edge1: np.ndarray
    edge2: np.ndarray

    def __len__(self) -> int:
        return len(self.corner)

    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        """The lower and upper corners of each triangle's box, ``(n, 3)`` each."""
        second, third = self.corner + self.edge1, self.corner + self.edge2
        return np.minimum(np.minimum(self.corner, second), third), np.maximum(np.maximum(self.corner, second), third)

    def moved(self, offsets: np.ndarray) -> Triangles:
        """The same triangles with each moved by its row of ``offsets``."""
        return Triangles(self.corner + offsets, self.edge1, self.edge2)


@dataclass
class Bvh:
    """The nodes of a tree as arrays.  Node 0 is the root and a child's number is greater than its parent's.

    ``first`` and ``count`` name the slice of ``order`` (primitive numbers) that each node covers; ``left`` is -1 for a leaf.
    """

    lo: np.ndarray
    hi: np.ndarray
    left: np.ndarray
    right: np.ndarray
    first: np.ndarray
    count: np.ndarray
    order: np.ndarray
    leaf_size: int = 4
    #: How many primitives were sorted by the build that made the tree, which is its cost.
    sorted: int = field(default=0)

    def depth(self) -> int:
        """The number of nodes on the longest path from the root."""
        deep = np.ones(len(self.left), int)
        for node in range(len(self.left)):
            if self.left[node] >= 0:
                deep[self.left[node]] = deep[self.right[node]] = deep[node] + 1
        return int(deep.max())


def build(lo: np.ndarray, hi: np.ndarray, leaf_size: int = 4) -> Bvh:
    """The tree over primitives whose boxes are ``lo`` and ``hi`` (``(n, 3)``), split at the median of the centres along the longest axis.

    A node with ``leaf_size`` primitives or fewer is a leaf.  Each split sorts the node's slice by the centre's coordinate on the axis
    that the centres spread over most, and gives the first half to the left child.
    """
    centres = 0.5 * (lo + hi)
    order = np.arange(len(lo))
    nodes: list[list] = []
    work = [(0, len(lo), -1, False)]
    sorted_total = 0
    while work:
        first, count, parent, is_right = work.pop()
        node = len(nodes)
        nodes.append([lo[order[first:first + count]].min(axis=0), hi[order[first:first + count]].max(axis=0), -1, -1, first, count])
        if parent >= 0:
            nodes[parent][3 if is_right else 2] = node
        if count <= leaf_size:
            continue
        span = np.ptp(centres[order[first:first + count]], axis=0)
        axis = int(np.argmax(span))
        order[first:first + count] = order[first:first + count][np.argsort(centres[order[first:first + count], axis], kind='stable')]
        sorted_total += count
        half = count // 2
        work.append((first + half, count - half, node, True))
        work.append((first, half, node, False))
    return Bvh(
        np.array([each[0] for each in nodes]), np.array([each[1] for each in nodes]), np.array([each[2] for each in nodes]),
        np.array([each[3] for each in nodes]), np.array([each[4] for each in nodes]), np.array([each[5] for each in nodes]), order, leaf_size, sorted_total)


def refit(tree: Bvh, lo: np.ndarray, hi: np.ndarray) -> None:
    """Recompute every box of ``tree`` from the primitives' new boxes, keeping which primitives each node covers.

    A child's number is greater than its parent's, so one pass from the last node to the first sets the children before the parents.
    """
    for node in range(len(tree.left) - 1, -1, -1):
        if tree.left[node] < 0:
            covered = tree.order[tree.first[node]:tree.first[node] + tree.count[node]]
            tree.lo[node], tree.hi[node] = lo[covered].min(axis=0), hi[covered].max(axis=0)
        else:
            tree.lo[node] = np.minimum(tree.lo[tree.left[node]], tree.lo[tree.right[node]])
            tree.hi[node] = np.maximum(tree.hi[tree.left[node]], tree.hi[tree.right[node]])


def moller_trumbore(origin: np.ndarray, direction: np.ndarray, triangles: Triangles, reach: float = np.inf) -> np.ndarray:
    """The distance along the ray to each triangle (Moeller and Trumbore, 1997), ``inf`` where it misses or lies beyond ``reach``.

    The triangle is the corner plus ``u`` times the first edge plus ``v`` times the second, with ``u, v >= 0`` and ``u + v <= 1``.  Setting
    that equal to ``origin + t * direction`` is three equations in ``t, u, v``, which Cramer's rule solves with two cross products.
    Both faces count, as the engine's instances do (``TRIANGLE_FACING_CULL_DISABLE``).
    """
    cross = np.cross(direction, triangles.edge2)
    determinant = np.einsum('ij,ij->i', triangles.edge1, cross)
    parallel = np.abs(determinant) < 1e-14
    inverse = 1.0 / np.where(parallel, 1.0, determinant)
    to_origin = origin - triangles.corner
    u = np.einsum('ij,ij->i', to_origin, cross) * inverse
    around = np.cross(to_origin, triangles.edge1)
    v = (around @ direction) * inverse
    t = np.einsum('ij,ij->i', triangles.edge2, around) * inverse
    hit = ~parallel & (u >= 0.0) & (v >= 0.0) & (u + v <= 1.0) & (t > 0.0) & (t < reach)
    return np.where(hit, t, np.inf)


def _slab(lo: np.ndarray, hi: np.ndarray, origin: np.ndarray, inverse: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The distances along a ray at which it enters and leaves each box of ``lo`` and ``hi`` (``(k, 3)``), by the slab test.

    The box is three pairs of parallel planes.  The ray is inside the slab of an axis between the two distances at which it crosses that
    axis' planes, and inside the box between the latest entry and the earliest exit.  It misses where the entry is after the exit.
    """
    first, second = (lo - origin) * inverse, (hi - origin) * inverse
    return np.minimum(first, second).max(axis=1), np.maximum(first, second).min(axis=1)


Leaf = Callable[[np.ndarray, float, Counts], float]


def traverse(tree: Bvh, origin: np.ndarray, direction: np.ndarray, reach: float, leaf: Leaf, counts: Counts, stop_at_first: bool = False) -> float:
    """The nearest distance ``leaf`` finds below the boxes the ray crosses, ``inf`` for none.

    ``leaf(primitives, reach, counts)`` gives the distance to the nearest of the leaf's ``primitives`` closer than ``reach``.  The nearer child
    is visited first, so that ``reach`` shrinks early and farther boxes are skipped.  With ``stop_at_first`` the walk ends at the first distance found,
    which answers whether anything is in the way and not what is nearest.
    """
    direction = np.where(np.abs(direction) < TINY, TINY, direction)
    inverse = 1.0 / direction
    entry, exit_ = _slab(tree.lo[:1], tree.hi[:1], origin, inverse)
    counts.boxes += 1
    if exit_[0] < max(entry[0], 0.0) or entry[0] >= reach:
        return np.inf
    best = np.inf
    stack = [(0, max(float(entry[0]), 0.0))]
    while stack:
        node, near = stack.pop()
        if near >= reach:
            continue
        if tree.left[node] < 0:
            found = leaf(tree.order[tree.first[node]:tree.first[node] + tree.count[node]], reach, counts)
            if found < reach:
                reach = best = found
                if stop_at_first:
                    return best
            continue
        children = np.array([tree.left[node], tree.right[node]])
        entry, exit_ = _slab(tree.lo[children], tree.hi[children], origin, inverse)
        counts.boxes += 2
        crossed = [(float(max(entry[side], 0.0)), int(children[side])) for side in (0, 1) if exit_[side] >= max(entry[side], 0.0) and entry[side] < reach]
        for near_child, child in sorted(crossed, reverse=True):
            stack.append((child, near_child))
    return best


def _triangle_leaf(triangles: Triangles, origin: np.ndarray, direction: np.ndarray) -> Leaf:
    """The leaf test of a ray: Moeller-Trumbore against the leaf's triangles, counted."""
    def leaf(primitives: np.ndarray, reach: float, counts: Counts) -> float:
        counts.triangles += len(primitives)
        chosen = Triangles(triangles.corner[primitives], triangles.edge1[primitives], triangles.edge2[primitives])
        return float(moller_trumbore(origin, direction, chosen, reach).min())
    return leaf


def closest_hit(tree: Bvh, triangles: Triangles, origin: np.ndarray, direction: np.ndarray, counts: Counts, reach: float = np.inf) -> float:
    """The distance to the nearest triangle along the ray, ``inf`` for none: what a reflection ray asks (``RayQuery`` run to its end)."""
    return traverse(tree, origin, direction, reach, _triangle_leaf(triangles, origin, direction), counts)


def any_hit(tree: Bvh, triangles: Triangles, origin: np.ndarray, direction: np.ndarray, counts: Counts, reach: float) -> bool:
    """Whether any triangle lies within ``reach`` along the ray: what a shadow ray asks (``RAY_FLAG_ACCEPT_FIRST_HIT_AND_END_SEARCH``)."""
    return bool(np.isfinite(traverse(tree, origin, direction, reach, _triangle_leaf(triangles, origin, direction), counts, stop_at_first=True)))


def brute_force(triangles: Triangles, origin: np.ndarray, direction: np.ndarray, counts: Counts, reach: float = np.inf) -> float:
    """The nearest distance by testing every triangle, which the tree's answers must equal."""
    counts.triangles += len(triangles)
    return float(moller_trumbore(origin, direction, triangles, reach).min())


class TwoLevel:
    """One bottom level tree of a mesh, instanced by translations, and a top level tree over the instances' boxes.

    The bottom level is built once.  An instance's box is the bottom level's root box moved by the instance's offset, and a ray enters an
    instance by subtracting the offset from its origin, which is the inverse of the instance's transform.
    """

    def __init__(self, mesh: Triangles, offsets: np.ndarray, leaf_size: int = 4) -> None:
        self.mesh = mesh
        self.bottom = build(*mesh.bounds(), leaf_size)
        self.offsets = np.asarray(offsets, float)
        self.top = self._top()

    def _top(self) -> Bvh:
        return build(self.bottom.lo[0] + self.offsets, self.bottom.hi[0] + self.offsets, 1)

    def move(self, instance: int, offset: np.ndarray) -> int:
        """Place ``instance`` at ``offset`` and build the top level again; the number of primitives that build sorted."""
        self.offsets[instance] = offset
        self.top = self._top()
        return self.top.sorted

    def closest_hit(self, origin: np.ndarray, direction: np.ndarray, counts: Counts) -> float:
        """The nearest distance over every instance: the top level's leaves enter the bottom level one instance at a time."""
        def leaf(instances: np.ndarray, reach: float, counts: Counts) -> float:
            best = np.inf
            for instance in instances:
                found = closest_hit(self.bottom, self.mesh, origin - self.offsets[instance], direction, counts, min(reach, best))
                best = min(best, found)
            return best
        return traverse(self.top, origin, direction, np.inf, leaf, counts)

    def flat(self) -> Triangles:
        """Every instance's triangles in the world, for the brute force and for a single tree over them."""
        corners = np.concatenate([self.mesh.corner + offset for offset in self.offsets])
        return Triangles(corners, np.tile(self.mesh.edge1, (len(self.offsets), 1)), np.tile(self.mesh.edge2, (len(self.offsets), 1)))


def instance_field(instances: int = 25, mesh_triangles: int = 200, seed: int = 11) -> TwoLevel:
    """A mesh of ``mesh_triangles`` in the unit cube, instanced ``instances`` times on a grid 3 apart in x and z."""
    side = int(np.ceil(np.sqrt(instances)))
    offsets = np.array([(3.0 * x, 0.0, 3.0 * z) for x in range(side) for z in range(side)])[:instances]
    return TwoLevel(make_triangles(mesh_triangles, seed), offsets)


def two_level_compare(field: TwoLevel, rays: int = 60, seed: int = 7) -> dict[str, float]:
    """Closest-hit rays through ``field`` against brute force over every instance's triangles: the largest difference, the share that hit, and the tests a ray costs."""
    flat = field.flat()
    origins, directions, _distances = make_rays(rays, seed)
    around = field.offsets[np.random.default_rng(seed).integers(0, len(field.offsets), rays)]
    counts, brute = Counts(), Counts()
    error, hits = 0.0, 0
    for origin, direction in zip(origins + around, directions, strict=True):
        expected = brute_force(flat, origin, direction, brute)
        found = field.closest_hit(origin, direction, counts)
        hits += bool(np.isfinite(found))
        if np.isfinite(expected) or np.isfinite(found):
            error = max(error, abs(expected - found))
    return {'error': error, 'hit_share': hits / rays, 'boxes': counts.boxes / rays, 'triangles': counts.triangles / rays, 'brute_triangles': brute.triangles / rays}


def make_triangles(count: int, seed: int = 3, size: float = 0.05) -> Triangles:
    """``count`` random triangles with corners within ``size`` of a centre placed uniformly in the unit cube."""
    random = np.random.default_rng(seed)
    centres = random.random((count, 3))
    corners = centres[:, None, :] + size * random.normal(size=(count, 3, 3))
    return Triangles(corners[:, 0], corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])


def make_rays(count: int, seed: int = 5, centre: float = 0.5, radius: float = 3.0, lo: float = 0.0, hi: float = 1.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``count`` rays from points on a sphere of ``radius`` about the cube's centre toward points in the cube ``lo`` to ``hi``.

    The answer is the origins, the unit directions and the distances to the points aimed at, which a shadow ray stops at.
    """
    random = np.random.default_rng(seed)
    away = random.normal(size=(count, 3))
    origins = centre + radius * away / np.linalg.norm(away, axis=1)[:, None]
    targets = lo + (hi - lo) * random.random((count, 3))
    directions = targets - origins
    distances = np.linalg.norm(directions, axis=1)
    return origins, directions / distances[:, None], distances


def compare(triangles: Triangles, origins: np.ndarray, directions: np.ndarray, distances: np.ndarray, leaf_size: int = 4) -> dict[str, float]:
    """Run closest-hit and any-hit queries against the tree and against brute force; the numbers the page quotes.

    The any-hit rays are shadow rays: each stops at the point it was aimed at, so it is blocked where a triangle lies between.
    """
    tree = build(*triangles.bounds(), leaf_size)
    closest, shadow, brute = Counts(), Counts(), Counts()
    nearest_error, disagreements, hits, blocked = 0.0, 0, 0, 0
    for origin, direction, reach in zip(origins, directions, distances, strict=True):
        expected = brute_force(triangles, origin, direction, brute)
        found = closest_hit(tree, triangles, origin, direction, closest)
        if np.isfinite(expected) or np.isfinite(found):
            nearest_error = max(nearest_error, abs(expected - found))
        hits += bool(np.isfinite(found))
        blocked_here = any_hit(tree, triangles, origin, direction, shadow, reach)
        blocked += blocked_here
        disagreements += blocked_here != bool(brute_force(triangles, origin, direction, Counts(), reach) < reach)
    rays = len(origins)
    return {
        'nodes': float(len(tree.left)), 'depth': float(tree.depth()), 'rays': float(rays), 'hit_share': hits / rays, 'blocked_share': blocked / rays,
        'nearest_error': nearest_error, 'disagreements': float(disagreements),
        'closest_boxes': closest.boxes / rays, 'closest_triangles': closest.triangles / rays,
        'any_boxes': shadow.boxes / rays, 'any_triangles': shadow.triangles / rays, 'brute_triangles': brute.triangles / rays,
    }


def refit_against_rebuild(count: int = 2000, rays: int = 100, spread: float = 0.5, seed: int = 3) -> dict[str, float]:
    """Mean tests a closest-hit ray costs on a tree built over the triangles, refitted after each moved by up to ``spread``, and built again after.

    A refit keeps the tree's shape, so a triangle that moved to the other side of the cube is still under the node it was under, and the
    boxes that cover it grow to hold it.  Boxes that overlap are crossed by more rays.
    """
    triangles = make_triangles(count, seed)
    origins, directions, _distances = make_rays(rays)
    tree = build(*triangles.bounds())
    moved = triangles.moved((np.random.default_rng(seed + 1).random((count, 3)) - 0.5) * 2.0 * spread)
    before, after_refit, after_build = Counts(), Counts(), Counts()
    for origin, direction in zip(origins, directions, strict=True):
        closest_hit(tree, triangles, origin, direction, before)
    refit(tree, *moved.bounds())
    for origin, direction in zip(origins, directions, strict=True):
        closest_hit(tree, moved, origin, direction, after_refit)
    rebuilt = build(*moved.bounds())
    for origin, direction in zip(origins, directions, strict=True):
        closest_hit(rebuilt, moved, origin, direction, after_build)
    return {
        'before_boxes': before.boxes / rays, 'refit_boxes': after_refit.boxes / rays, 'rebuild_boxes': after_build.boxes / rays,
        'before_triangles': before.triangles / rays, 'refit_triangles': after_refit.triangles / rays, 'rebuild_triangles': after_build.triangles / rays,
        'rebuild_sorted': float(rebuilt.sorted), 'nodes': float(len(tree.left)),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--triangles', type=int, default=2000, help='the triangles of the soup')
    parser.add_argument('--rays', type=int, default=100, help='the rays of each query')
    options = parser.parse_args()
    triangles = make_triangles(options.triangles)
    origins, directions, distances = make_rays(options.rays)
    found = compare(triangles, origins, directions, distances)
    print('tree over %d triangles: %d nodes, %d deep' % (options.triangles, found['nodes'], found['depth']))
    print('closest hit: %.1f boxes and %.1f triangles a ray (brute force %.0f triangles); largest difference in distance %.1e'
          % (found['closest_boxes'], found['closest_triangles'], found['brute_triangles'], found['nearest_error']))
    print('any hit:     %.1f boxes and %.1f triangles a ray; %.0f%% of the rays blocked; %d disagree with brute force'
          % (found['any_boxes'], found['any_triangles'], 100.0 * found['blocked_share'], found['disagreements']))
    for spread in (0.02, 0.1, 0.5):
        moved = refit_against_rebuild(options.triangles, options.rays, spread)
        print('every triangle moved by up to %.2f: a closest-hit ray costs %.1f boxes before, %.1f on the refitted tree, %.1f on a tree built again'
              % (spread, moved['before_boxes'], moved['refit_boxes'], moved['rebuild_boxes']))
    field = instance_field()
    layered = two_level_compare(field)
    sorted_top = field.move(3, field.offsets[3] + (0.0, 0.2, 0.0))
    print('%d instances of %d triangles: a closest-hit ray costs %.1f boxes and %.1f triangles (brute force %.0f), largest difference %.1e'
          % (len(field.offsets), len(field.mesh), layered['boxes'], layered['triangles'], layered['brute_triangles'], layered['error']))
    print('moving one instance builds the top level again, which sorts %d primitives; a tree over all %d triangles sorts %d'
          % (sorted_top, len(field.flat()), build(*field.flat().bounds()).sorted))


if __name__ == '__main__':
    main()
