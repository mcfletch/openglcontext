"""The triangles a loaded glTF/scenegraph collides with.

Walks a scenegraph and pulls the world-space triangles out of every mesh: the
physics service's scenery, its proxies and the walking avatar
(:func:`scene_bounds`) are made from them. A node that carries an OMI physics
body (:mod:`OpenGLContext.physics.omigltf`) is met as itself.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any, NamedTuple, Optional
import numpy as np
from vrml.x3d import nodes as x3d

from OpenGLContext.scenegraph import coordinates, lod


def _local_matrix(node: Any) -> np.ndarray:
    """The node's local 4x4 transform (identity if it has no pose or one cannot be built)."""
    from OpenGLContext.loaders.gltf.transforms import _local_matrix_rv
    if hasattr(node, 'translation') or hasattr(node, 'rotation') or \
            getattr(node, '_forward', None) is not None:
        try:
            return np.asarray(_local_matrix_rv(node), dtype='d')
        except Exception:
            return np.eye(4)
    return np.eye(4)


def _mesh_positions_indices(geom: Any) -> Optional[tuple[np.ndarray, np.ndarray]]:
    """Return ``(positions, triangle_indices)`` for a scenegraph geometry, or None if it has none.

    ``geom`` is a scenegraph geometry node; positions come from its ``positions``
    or its ``coord`` node's points in the scene and faces from ``indices`` or a fan-triangulated
    ``coordIndex``. A geometry with neither, such as a ``Box`` or a ``Sphere``, gives
    the triangles it draws (``meshArrays``). Triangle indices are an ``(M, 3)`` array.
    """
    pos = getattr(geom, 'positions', None)
    if pos is None:
        pos = coordinates.points(getattr(geom, 'coord', None))
    if pos is None or not len(pos):
        return _drawn_triangles(geom)
    pos = np.asarray(pos, dtype='d')
    idx = getattr(geom, 'indices', None)
    if idx is None:
        # try IndexedFaceSet coordIndex (with -1 face separators)
        ci = getattr(geom, 'coordIndex', None)
        if ci is not None and len(ci):
            idx = _fan_triangulate(np.asarray(ci))
        else:
            idx = np.arange(len(pos), dtype='i')
    idx = np.asarray(idx).ravel()
    tri = idx[:len(idx) - (len(idx) % 3)].reshape(-1, 3)
    return pos, tri


def _drawn_triangles(geom: Any) -> Optional[tuple[np.ndarray, np.ndarray]]:
    """The triangles a geometry node draws as ``(positions, (M, 3) indices)``, or None where it draws none."""
    from OpenGLContext.scenegraph.meshdata import geometry_arrays  # noqa: PLC0415 imports the scenegraph

    found = geometry_arrays(geom)
    if found is None:
        return None
    pos = np.asarray(found.attributes['POSITION'], dtype='d')
    idx = np.arange(len(pos)) if found.indices is None else np.asarray(found.indices).ravel()
    idx = idx[:len(idx) - (len(idx) % 3)]
    return (pos, idx.reshape(-1, 3)) if len(idx) else None


def _fan_triangulate(coord_index: np.ndarray) -> np.ndarray:
    """Fan-triangulate a VRML ``coordIndex`` (``-1``-separated faces) to a flat triangle index array."""
    tris = []
    face: list[int] = []
    for v in coord_index:
        if v < 0:
            for k in range(1, len(face) - 1):
                tris.append((face[0], face[k], face[k + 1]))
            face = []
        else:
            face.append(int(v))
    if len(face) >= 3:
        for k in range(1, len(face) - 1):
            tris.append((face[0], face[k], face[k + 1]))
    return np.array(tris, dtype='i').ravel() if tris else np.zeros(0, dtype='i')


# unit-cube box triangles (indices into 8 AABB corners ordered by (ix,iy,iz) bits:
# corner index = ix*4 + iy*2 + iz). Two triangles per face, outward-ish winding.
_BOX_TRIS = np.array([
    (0, 1, 3), (0, 3, 2),   # -X
    (4, 6, 7), (4, 7, 5),   # +X
    (0, 4, 5), (0, 5, 1),   # -Y
    (2, 3, 7), (2, 7, 6),   # +Y
    (0, 2, 6), (0, 6, 4),   # -Z
    (1, 5, 7), (1, 7, 3),   # +Z
], dtype='i')


def _aabb_box(lo: np.ndarray, hi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The 8 corner points (and 12 triangles) of the AABB [lo, hi]."""
    corners = np.array([[hi[0] if ix else lo[0],
                         hi[1] if iy else lo[1],
                         hi[2] if iz else lo[2]]
                        for ix in (0, 1) for iy in (0, 1) for iz in (0, 1)],
                       dtype='d')
    return corners, _BOX_TRIS


def _placed_worlds(node: Any, world: np.ndarray) -> list[np.ndarray]:
    """The world matrices a node's mesh is drawn at: one, or one per placement.

    An empty placement set draws nothing, so it collides with nothing.
    """
    placements = getattr(node, 'instancePlacements', None)
    if placements is None:
        return [world]
    found = placements()
    if found is None:
        return []
    return [placement @ world for placement in found]


class _Bucket:
    """One collision mesh being collected: its points and triangles, re-based"""

    def __init__(self) -> None:
        self.points: list[np.ndarray] = []
        self.tris: list[np.ndarray] = []
        self.state: dict[str, int] = {'n': 0}

    def arrays(self) -> Optional[tuple[np.ndarray, np.ndarray]]:
        """(points, indices), or None for a bucket that collected no points"""
        if not self.points:
            return None
        return (np.vstack(self.points),
                np.vstack(self.tris) if self.tris else np.zeros((0, 3), dtype='i'))


def _append_mesh(world_points: np.ndarray, tri: Any, points: list[np.ndarray],
                 tris: list[np.ndarray], state: dict[str, int],
                 min_hull_size: float) -> None:
    """Add one placed mesh's world verts/tris, re-basing its indices."""
    wp = world_points[:, :3]
    # A small static sub-component contributes its AABB box (12 tris) rather
    # than its full triangle mesh: cheaper to extract and to test against, and
    # imperceptible to a walking character. Off by default (min_hull_size == 0
    # keeps exact geometry).
    if min_hull_size > 0 and len(wp):
        lo, hi = wp.min(axis=0), wp.max(axis=0)
        if float(np.linalg.norm(hi - lo)) <= min_hull_size:
            wp, tri = _aabb_box(lo, hi)
    # Running vertex offset (state['n']); summing len() over every prior array
    # per mesh made extraction O(meshes^2) -- seconds on big CAD assemblies with
    # thousands of sub-meshes.
    base = state['n']
    points.append(wp)
    state['n'] += len(wp)
    if len(tri):
        tris.append(np.asarray(tri) + base)


class MeshSite(NamedTuple):
    """A node that draws a mesh, where it stands in the tree.

    ``groups`` are the enabled X3D ``Collision`` groups it is inside, innermost
    first; ``world`` is its world matrix; ``geometry`` is what it draws.
    """
    node: Any
    groups: tuple[Any, ...]
    world: np.ndarray
    geometry: Any
    #: What the node is tagged with when it carries a physics body of its own
    #: (``iter_meshes(tagged=True)``); the geometry is then None.
    tag: Any = None


def iter_meshes(node: Any, world_matrix: Optional[np.ndarray] = None,
                groups: tuple[Any, ...] = (), ancestry: tuple[Any, ...] = (),
                skip: Optional[Callable[[Any], bool]] = None,
                tagged: bool = False) -> Iterator[MeshSite]:
    """Each node at or under ``node`` that draws a mesh, with its world matrix.

    A disabled X3D ``Collision`` group's subtree is left out and an enabled
    one's proxy stands in for its children. A level-of-detail node is met as its
    finest level, whichever level is being drawn. ``skip(node)`` true leaves that
    node's whole subtree out without reading it. Instanced geometry reached by
    several transforms is met once per instance, and a node inside itself is
    met once; a shape whose ``collides`` is false (foliage cards, anything the
    player walks through) is drawn but not met; cycles are detected on the current path, not globally. With
    ``tagged``, a node that carries an ``omiPhysics`` tag is met once, with the
    tag, and what is under it is left out: its body stands for it.
    """
    if world_matrix is None:
        world_matrix = np.eye(4)
    if any(above is node for above in ancestry):
        return
    if skip is not None and skip(node):
        return
    ancestry = ancestry + (node,)
    world = _local_matrix(node) @ world_matrix
    if tagged:
        tag = getattr(node, 'omiPhysics', None)
        if tag is not None:
            yield MeshSite(node, groups, world, None, tag)
            return
    if isinstance(node, x3d.Collision):
        # X3D's Collision: a disabled one's children are walked through, and a
        # proxy collides in their place.
        if not node.enabled:
            return
        groups = (node,) + groups
        if node.proxy:
            yield from iter_meshes(node.proxy, world, groups, ancestry, skip, tagged)
            return
    geom = getattr(node, 'geometry', None)
    if geom is not None and getattr(node, 'collides', True):
        yield MeshSite(node, groups, world, geom)
    full = getattr(node, 'fullDetail', None)
    if full is not None:
        children = full()
    elif isinstance(node, lod.Levelled):
        children = node.levelNodes()[:1]
    else:
        children = getattr(node, 'children', None) or ()
    for child in children:
        yield from iter_meshes(child, world, groups, ancestry, skip, tagged)


def site_mesh(site: MeshSite, min_hull_size: float = 0.0,
              mesh: Optional[tuple[np.ndarray, np.ndarray]] = None
              ) -> Optional[tuple[np.ndarray, np.ndarray]]:
    """The world-space ``(points, triangles)`` a mesh site draws, or None where it draws none.

    A node holding a set of placements is that mesh once per placement.
    ``mesh`` is the geometry's own ``(positions, triangles)`` where the caller
    has them already.
    """
    mi = mesh if mesh is not None else _mesh_positions_indices(site.geometry)
    if mi is None:
        return None
    pos, tri = mi
    homog = np.column_stack([pos, np.ones(len(pos))])
    points: list[np.ndarray] = []
    tris: list[np.ndarray] = []
    state: dict[str, int] = {'n': 0}
    for placed in _placed_worlds(site.node, site.world):
        _append_mesh(homog @ placed, tri, points, tris, state, min_hull_size)
    if not points:
        return None
    return np.vstack(points), (np.vstack(tris) if tris else np.zeros((0, 3), dtype='i'))


def _collect(node: Any, world_matrix: np.ndarray, buckets: dict[tuple[Any, ...], _Bucket],
             groups: tuple[Any, ...], ancestry: tuple[Any, ...],
             min_hull_size: float) -> None:
    """Walk ``node`` and append each mesh's world-space verts/tris to its bucket.

    ``buckets`` holds one :class:`_Bucket` per tuple of the enabled X3D
    ``Collision`` groups a mesh is inside, innermost first.
    """
    for site in iter_meshes(node, world_matrix, groups, ancestry):
        mi = _mesh_positions_indices(site.geometry)
        if mi is None:
            continue
        pos, tri = mi
        homog = np.column_stack([pos, np.ones(len(pos))])
        bucket = buckets.setdefault(site.groups, _Bucket())
        for placed in _placed_worlds(site.node, site.world):
            _append_mesh(homog @ placed, tri, bucket.points, bucket.tris, bucket.state,
                         min_hull_size)


def _buckets(group: Any, min_hull_size: float) -> dict[tuple[Any, ...], _Bucket]:
    buckets: dict[tuple[Any, ...], _Bucket] = {}
    _collect(group, np.eye(4), buckets, (), (), min_hull_size)
    return buckets


def extract_trimesh(group: Any,
                    min_hull_size: float = 0.0) -> Optional[tuple[np.ndarray, np.ndarray]]:
    """Return ``(points, indices)`` of the whole scene's world-space triangles.

    ``group`` is the root scenegraph node. Returns None if it has no extractable
    triangles.

    ``min_hull_size`` (world units): any leaf mesh whose world-space AABB diagonal
    is at or below this is replaced by that AABB's box (8 verts, 12 triangles),
    trading exact collision shape for a much smaller trimesh. ``0`` (default) keeps
    every triangle.
    """
    return _merged(_buckets(group, min_hull_size))


def _merged(buckets: dict[tuple[Any, ...], _Bucket]) -> Optional[tuple[np.ndarray, np.ndarray]]:
    """Every bucket's points and triangles as one mesh, or None for none"""
    whole = _Bucket()
    for bucket in buckets.values():
        found = bucket.arrays()
        if found is not None:
            _append_mesh(found[0], found[1], whole.points, whole.tris, whole.state, 0.0)
    return whole.arrays()


def scene_bounds(group: Any) -> Optional[tuple[np.ndarray, np.ndarray]]:
    """The corners ``(low, high)`` of the triangles ``group`` collides with, or None for none.

    The triangles are the ones the scenery is made of: every mesh under
    ``group`` placed in the world, a disabled X3D ``Collision`` group's left
    out and an enabled one's proxy in place of its children.
    """
    lows, highs = [], []
    for bucket in _buckets(group, 0.0).values():
        found = bucket.arrays()
        if found is None or not len(found[1]):
            continue
        lows.append(found[0].min(axis=0))
        highs.append(found[0].max(axis=0))
    if not lows:
        return None
    return np.min(lows, axis=0), np.max(highs, axis=0)



def node_mesh(node: Any) -> Optional[tuple[np.ndarray, np.ndarray]]:
    """Return ``(points, indices)`` of the triangles a node draws, in its own frame.

    What a physics body bound to ``node`` collides with: the geometry of the
    node's descendants, placed by their own transforms but not by ``node``'s,
    since the body's pose is the node's.  The node's ``scale`` is applied.  A
    node that is itself a shape is its geometry.  Returns None where the node
    draws no triangles.
    """
    buckets: dict[tuple[Any, ...], _Bucket] = {}
    if getattr(node, 'geometry', None) is not None:
        _collect(node, np.eye(4), buckets, (), (), 0.0)
    for child in getattr(node, 'children', None) or ():
        _collect(child, np.eye(4), buckets, (), (node,), 0.0)
    merged = _merged(buckets)
    if merged is None:
        return None
    found, tris = merged
    scale = getattr(node, 'scale', None)
    if scale is not None:
        found = found * np.asarray(scale, dtype='d')
    return found, tris

