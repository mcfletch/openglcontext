"""One shape put down many times, as a single node.

A baked forest is one tree mesh placed a few dozen times per tile. Modelled as a
few dozen nodes it is a few dozen of everything the render pass does per object
-- a world matrix, a bounding volume, a frustum test, a batch key, a caster
record -- before the instancing batcher collapses them into the one draw the
card was always going to do. :class:`InstancedShape` is those placements as one
object: the pass does its per-object work once, and the draw is the same draw.

``placements`` is an ``(N,4,4)`` array of local matrices in the row-vector
convention the rest of the scenegraph uses, so a point lands at
``p @ placement @ pathMatrix`` -- a placement is exactly the matrix a
:class:`~OpenGLContext.scenegraph.transform.Transform` around the shape would
have contributed. :func:`placement_matrices` builds them from the translation /
rotation / scale triples a scatter or a glTF ``EXT_mesh_gpu_instancing`` node
gives.

The node is a :class:`~OpenGLContext.scenegraph.shape.Shape`, so everything that
reads a shape's geometry, appearance, material or pick flag reads this one
unchanged; what differs is that it draws once per placement and bounds all of
them. A set with no placements draws nothing.

It is also X_ITE's `InstancedShape` (`vrml.x3d.xite`): where ``placements``
is empty, instance i is placed as a Transform with the i-th of
``translations``, ``rotations``, ``scales``, ``scaleOrientations`` and
``centers``, a shorter list giving its last entry to the instances past its
end (:func:`transform_placements`). ``placements``, set from code, takes the
place of those fields where it is not empty.
"""
from __future__ import annotations

from typing import Any, Optional

import numpy as np
from vrml import cache, field

from vrml.vrml97 import nodetypes
from vrml.x3d import xite

from OpenGLContext.scenegraph import boundingvolume, lod
from OpenGLContext.scenegraph.group import Group
from OpenGLContext.scenegraph.shape import Shape

__all__ = ['InstancedShape', 'InstancedLOD', 'InstancedModel', 'placement_matrices',
           'model_parts', 'transform_placements']

#: The X3D fields an InstancedShape is placed by.
X3D_PLACEMENT_FIELDS = ('translations', 'rotations', 'scales', 'scaleOrientations',
                        'centers')


def placement_matrices(translations: Any = None, rotations: Any = None,
                       scales: Any = None) -> np.ndarray:
    """``(N,4,4)`` placements from per-instance translation/rotation/scale.

    Each is optional and any that is given fixes the count; a missing one is the
    identity for every instance. ``rotations`` are ``(x,y,z,w)`` quaternions,
    which is the order glTF's ``EXT_mesh_gpu_instancing`` and the OMI physics
    model both use. Scale applies first, then rotation, then translation --
    the order a Transform composes them in.
    """
    count = 0
    for values in (translations, rotations, scales):
        if values is not None:
            count = max(count, len(values))
    matrices = np.zeros((count, 4, 4), dtype='f')
    matrices[:, 0, 0] = matrices[:, 1, 1] = matrices[:, 2, 2] = 1.0
    matrices[:, 3, 3] = 1.0
    if not count:
        return matrices
    if scales is not None:
        scale = np.asarray(scales, dtype='f').reshape(-1, 3)
        matrices[:, 0, 0] = scale[:, 0]
        matrices[:, 1, 1] = scale[:, 1]
        matrices[:, 2, 2] = scale[:, 2]
    if rotations is not None:
        matrices[:, :3, :3] = np.matmul(
            matrices[:, :3, :3], _rotation_matrices(rotations))
    if translations is not None:
        matrices[:, 3, :3] = np.asarray(translations, dtype='f').reshape(-1, 3)
    return matrices


def _rotation_matrices(quaternions: Any) -> np.ndarray:
    """``(N,3,3)`` row-vector rotation matrices from ``(x,y,z,w)`` quaternions.

    Row-vector means the transpose of the column-vector form found in most
    references: a point multiplies the matrix from the left.
    """
    q = np.asarray(quaternions, dtype='f').reshape(-1, 4)
    norms = np.linalg.norm(q, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    x, y, z, w = (q / norms).T
    out = np.empty((len(q), 3, 3), dtype='f')
    out[:, 0, 0] = 1 - 2 * (y * y + z * z)
    out[:, 1, 0] = 2 * (x * y - z * w)
    out[:, 2, 0] = 2 * (x * z + y * w)
    out[:, 0, 1] = 2 * (x * y + z * w)
    out[:, 1, 1] = 1 - 2 * (x * x + z * z)
    out[:, 2, 1] = 2 * (y * z - x * w)
    out[:, 0, 2] = 2 * (x * z - y * w)
    out[:, 1, 2] = 2 * (y * z + x * w)
    out[:, 2, 2] = 1 - 2 * (x * x + y * y)
    return out


def _axis_angles(rotations: Any) -> np.ndarray:
    """``(N,3,3)`` row-vector matrices of X3D ``(x, y, z, angle)`` rotations"""
    values = np.asarray(rotations, dtype='d').reshape(-1, 4)
    axes = values[:, :3]
    lengths = np.linalg.norm(axes, axis=1, keepdims=True)
    axes = np.where(lengths > 0, axes / np.where(lengths > 0, lengths, 1.0), (0.0, 0.0, 1.0))
    half = values[:, 3] / 2.0
    quaternions = np.concatenate([axes * np.sin(half)[:, None], np.cos(half)[:, None]], axis=1)
    return _rotation_matrices(quaternions).astype('d')


def _rows(values: Any, width: int, count: int, default: "tuple[float, ...]") -> np.ndarray:
    """`count` rows of `values`, the last repeated past its end; `default` for none"""
    array = np.asarray(values, dtype='d').reshape(-1, width)
    if not len(array):
        return np.tile(np.asarray(default, 'd'), (count, 1))
    return array[np.minimum(np.arange(count), len(array) - 1)]


def transform_placements(translations: Any, rotations: Any, scales: Any,
                         scaleOrientations: Any, centers: Any) -> np.ndarray:
    """``(N,4,4)`` row-vector placements, each a Transform of the lists' i-th entries

    N is the longest list's length; a shorter list gives its last entry to
    the instances past its end, and an empty one its Transform field's
    default. Each placement is ``T C R SR S -SR -C`` (ISO/IEC 19775-1,
    10.4.4), transposed for the row-vector convention.
    """
    count = max(len(np.asarray(values).reshape(-1)) // width
                for values, width in ((translations, 3), (rotations, 4), (scales, 3),
                                      (scaleOrientations, 4), (centers, 3)))
    matrices = np.zeros((count, 4, 4), 'd')
    if not count:
        return matrices.astype('f')
    translation = _rows(translations, 3, count, (0.0, 0.0, 0.0))
    rotation = _axis_angles(_rows(rotations, 4, count, (0.0, 0.0, 1.0, 0.0)))
    scale = _rows(scales, 3, count, (1.0, 1.0, 1.0))
    orientation = _axis_angles(_rows(scaleOrientations, 4, count, (0.0, 0.0, 1.0, 0.0)))
    center = _rows(centers, 3, count, (0.0, 0.0, 0.0))
    # Row vectors: p @ (-C) @ (-SR) @ S @ SR @ R @ C @ T.
    linear = (np.transpose(orientation, (0, 2, 1)) * scale[:, None, :]) @ orientation @ rotation
    matrices[:, :3, :3] = linear
    offset = -np.einsum('ni,nij->nj', center, linear) + center + translation
    matrices[:, 3, :3] = offset
    matrices[:, 3, 3] = 1.0
    return matrices.astype('f')


#: The key the placements the X3D fields make are kept under in vrml's cache.
_FIELD_PLACEMENTS_KEY = 'instanced-shape-placements'


class InstancedShape(Shape, xite.InstancedShape):
    """A shape and the set of local matrices to draw it at."""

    PROTO = 'InstancedShape'
    placements = field.newField('placements', 'SFArray32', 1, list)
    #: What an X3D document carries the engine's ``placements`` in.
    x3dExtension = 'OpenGLContext'

    def instancePlacements(self) -> Optional[np.ndarray]:
        """The placements to draw at, or ``None`` when there are none.

        ``placements`` where it is set, else those the X3D fields make,
        kept in vrml's cache until one of them is set. ``None`` rather than
        an empty array is what the render pass reads to mean "one draw, at
        the record's own matrix", so a shape with nothing placed and a plain
        shape stay distinguishable.
        """
        placements = self.placements
        if placements is not None and len(placements):
            return np.asarray(placements, dtype='f').reshape(-1, 4, 4)
        found = self._fieldPlacements()
        return found if len(found) else None

    def _fieldPlacements(self) -> np.ndarray:
        held = cache.CACHE.getData(self, _FIELD_PLACEMENTS_KEY)
        if held is None:
            held = transform_placements(*(getattr(self, name) for name in X3D_PLACEMENT_FIELDS))
            holder = cache.CACHE.holder(self, held, _FIELD_PLACEMENTS_KEY)
            for name in X3D_PLACEMENT_FIELDS:
                holder.depend(self, name)
        found: np.ndarray = held
        return found

    def drawsNothing(self) -> bool:
        """True when nothing is placed, so there is nothing to draw.

        A set with no placements is the ordinary resting state of a pool --
        every rocket landed, every pickup taken -- and it has to cost nothing
        and show nothing. The render pass reads a placement array of ``None`` as
        *one* draw at the record's own matrix, which is right for a plain shape
        and would put a stray copy of this one at the set's origin.
        """
        return self.instancePlacements() is None

    def boundingVolume(self, mode: Any = None) -> Any:
        """A box around every placement of the geometry.

        The whole set is culled or drawn together, so one volume covering all of
        it is what the frustum test and the shadow fit need. Cached against the
        geometry and the placements, so it follows a change in either.
        """
        current = boundingvolume.getCachedVolume(self)
        if current is not None:
            return current
        volume = self._placedVolume(mode)
        return boundingvolume.cacheVolume(
            self, volume,
            ((self, 'geometry'), (self, 'placements'),
             *((self, name) for name in X3D_PLACEMENT_FIELDS), (volume, None)),
        )

    def visiblePlacements(self, frustum: Any, matrix: Any,
                          mode: Any = None) -> Optional[np.ndarray]:
        """The placements ``frustum`` keeps, given the shape's world ``matrix``.

        Being one object costs the per-copy culling: the set's bounding box
        covers every placement, so a set spread through a level is never outside
        the frustum and every copy is drawn. This is that culling given back,
        without giving up the single draw -- the geometry's eight corners are
        carried through every placement at once and tested against the clipping
        planes, and what comes back is the subset to draw.

        ``None`` means "no answer": no placements, no frustum, or geometry whose
        extent is not known. A caller that gets it draws the whole set, which is
        what not knowing has to mean.

        The frustum is the caller's, never the node's own: a shadow pass culls
        against a light and the colour pass against the camera, and a set that
        remembered one answer would drop the casters standing behind the viewer.
        """
        rows = self.visibleRows(frustum, matrix, mode)
        if rows is None:
            return None
        placements = self.instancePlacements()
        if placements is None:
            return None
        return placements if len(rows) == len(placements) else np.asarray(placements[rows])

    def visibleRows(self, frustum: Any, matrix: Any,
                    mode: Any = None) -> Optional[np.ndarray]:
        """The indices of the placements ``frustum`` keeps, given the shape's world ``matrix``.

        The same answer as :meth:`visiblePlacements`, as the rows of
        :meth:`instancePlacements` it keeps: what ties a kept placement to the
        one it was in the frame before, whichever of them the view keeps.
        ``None`` is "no answer", as there.
        """
        placements = self.instancePlacements()
        if placements is None or frustum is None:
            return None
        planes = np.asarray(getattr(frustum, 'planes', ()), dtype='f')
        if not len(planes):
            return None
        geometry = self.geometry
        if not geometry or not hasattr(geometry, 'boundingVolume'):
            return None
        try:
            corners = np.asarray(geometry.boundingVolume(mode).getPoints(),
                                 dtype='f')
        except (AttributeError, boundingvolume.UnboundedObject):
            return None
        if corners.shape != (8, 4):
            return None
        # The planes carried into the set's own space, and the geometry's
        # corners under every placement side by side: two two-dimensional
        # products, where a product per placement is a stack of small ones
        # numpy makes one at a time.
        own = np.asarray(matrix, dtype='f') @ planes.T
        count = len(placements)
        placed = corners @ placements.transpose(1, 0, 2).reshape(4, -1)
        distances = (placed.reshape(-1, 4) @ own).reshape(8, count, -1)
        rejected = (distances < 0).all(axis=0).any(axis=1)
        return np.flatnonzero(~rejected)

    def _placedVolume(self, mode: Any) -> Any:
        placements = self.instancePlacements()
        geometry = self.geometry
        if placements is None or not geometry:
            return boundingvolume.BoundingVolume()
        if not hasattr(geometry, 'boundingVolume'):
            return boundingvolume.UnboundedVolume()
        try:
            points = np.asarray(geometry.boundingVolume(mode).getPoints(),
                                dtype='f')
        except boundingvolume.UnboundedObject:
            return boundingvolume.UnboundedVolume()
        if not len(points):
            return boundingvolume.BoundingVolume()
        if points.shape[1] == 3:
            points = np.concatenate(
                [points, np.ones((len(points), 1), 'f')], axis=1)
        placed = np.matmul(points[None, :, :], placements).reshape(-1, 4)
        return boundingvolume.AABoundingBox.fromPoints(placed[:, :3])

    def _renderPlacements(self, draw: Any, mode: Any) -> None:
        """Call ``draw`` once per placement, at the modelview it belongs at.

        The pass's own matrix is put back as it was afterwards: that one belongs
        to the record rather than to any one placement.
        """
        placements = self.instancePlacements()
        if placements is None:
            return None
        base = mode.matrix
        shader = getattr(mode, 'shader_program', None)
        set_matrices = getattr(shader, 'set_matrices', None)
        try:
            for placement in placements:
                mode.matrix = np.matmul(placement, base)
                if set_matrices is not None:
                    set_matrices(mode.matrix, mode.projection)
                draw(mode=mode)
        finally:
            mode.matrix = base
            if set_matrices is not None:
                set_matrices(base, mode.projection)
        return None

    def Render(self, mode: Any = None) -> Any:
        """Draw the geometry once per placement.

        This is the path taken when the pass is not batching -- instancing
        switched off, or a set too small to be worth a batch.
        """
        return self._renderPlacements(super(InstancedShape, self).Render, mode)

    def RenderTransparent(self, mode: Any = None) -> Any:
        """Draw a blended set once per placement, like an opaque one.

        The transparent pass draws record by record rather than in batches, so
        this is the only route a translucent set has: without it the whole set
        draws once, at the record's own matrix, and every copy but the one at
        the set's origin is missing.
        """
        return self._renderPlacements(
            super(InstancedShape, self).RenderTransparent, mode)


def model_parts(node: Any) -> list:
    """``(shape, matrix)`` for every shape in ``node``, flattened.

    ``matrix`` carries the shape from its own coordinates to ``node``'s, so the
    transforms between them have been composed away and the hierarchy is gone.
    That is what makes a model placeable as a set: a copy of it is one matrix,
    and each part's matrix within the copy never changes.

    Row-vector convention throughout, so a point lands at
    ``p @ matrix @ copyMatrix``.
    """
    found: list = []
    todo = [(node, np.identity(4, dtype='f'))]
    while todo:
        current, matrix = todo.pop(0)
        if isinstance(current, nodetypes.Transforming):
            # A transform that moves nothing offers no matrix rather than an
            # identity, so the shape of what comes back is checked rather than
            # assumed: composing is only meaningful for a 4x4.
            try:
                local = np.asarray(current.localMatrices().data[0], dtype='f')
            except (AttributeError, IndexError, TypeError, ValueError):
                local = None
            if local is not None and local.shape == (4, 4):
                matrix = np.matmul(local, matrix)
        if getattr(current, 'geometry', None) is not None:
            found.append((current, matrix))
        for child in getattr(current, 'children', None) or ():
            todo.append((child, matrix))
    return found


class InstancedLOD(lod.Partitioned, Group):
    """Many placements of an object modelled at several levels of detail, each drawn at its own.

    ``levels`` is one list of :class:`InstancedShape` per level, finest first.
    ``screenCoverage``, ``radius`` and ``center`` are
    :class:`~OpenGLContext.scenegraph.lod.ScreenCoverageLOD`'s, read for every
    placement: level ``i`` draws those whose sphere spans at least
    ``screenCoverage[i]`` of the window's height and less than the one before,
    and one under the last figure is not drawn. Each level is still one
    instanced draw a shape, so a forest costs a few draws however its trees are
    divided between the levels.

    Until a camera is asked (:meth:`partition`) every placement is at the finest
    level. With several cameras a placement takes the finest any of them asks
    for, and shadows are cast by what each level draws.
    """

    PROTO = 'InstancedLOD'
    placements = field.newField('placements', 'SFArray32', 1, list)
    screenCoverage = field.newField('screenCoverage', 'MFFloat', 1, list)
    radius = field.newField('radius', 'SFFloat', 1, 1.0)
    center = field.newField('center', 'SFVec3f', 1, (0.0, 0.0, 0.0))
    #: What an X3D document carries this node in.
    x3dExtension = 'OpenGLContext'

    #: How far a camera moves, as a share of the nearest switching distance,
    #: before the placements are shared out again.
    SETTLE = 0.05

    def __init__(self, levels: Any = (), **named: Any) -> None:
        if levels:
            named['children'] = [Group(children=list(shapes)) for shapes in levels]
        super().__init__(**named)
        #: The level of each placement, -1 for one not drawn.
        self._level = np.zeros(0, dtype='i4')
        self._placed: "Optional[tuple]" = None
        self._asked: "Optional[tuple[np.ndarray, float]]" = None
        self._share(np.zeros(len(self._all()), dtype='i4'))

    def levelNodes(self) -> Any:
        """The levels, finest first"""
        return self.children

    def fullDetail(self) -> "list[InstancedShape]":
        """Every placement as the finest level draws it, whichever level each is at now.

        For a reader of the geometry, such as a collision or merge pass; the
        shapes are new ones, and the node is left as it is.
        """
        return [InstancedShape(geometry=shape.geometry, appearance=shape.appearance,
                               placements=self._all())
                for group in self.children[:1] for shape in group.children]

    def levelFields(self) -> list:
        """(node, field name) for each field the levels are chosen by"""
        return [(self, 'screenCoverage'), (self, 'placements')]

    def _all(self) -> np.ndarray:
        return np.asarray(self.placements, dtype='f').reshape(-1, 4, 4)

    def _share(self, level: np.ndarray) -> bool:
        """Give each level the placements ``level`` names for it; whether any level's changed."""
        before = self._level
        same_count = len(before) == len(level)
        if same_count and np.array_equal(before, level) and len(level):
            return False
        placements = self._all()
        for index, group in enumerate(self.children):
            mine = level == index
            if same_count and np.array_equal(before == index, mine):
                continue
            share = placements[mine]
            for shape in group.children:
                shape.placements = share
        self._level = level
        return True

    def partition(self, world: Any, viewers: Any) -> bool:
        """Share the placements between the levels for these viewers; whether any moved.

        ``world`` is the node's world matrix (row-vector).
        """
        placements = self._all()
        coverage = np.asarray(self.screenCoverage, dtype='d').reshape(-1)
        if not len(placements) or not len(coverage):
            return False
        centres, sizes, low, high, smallest, largest = self._standing(np.asarray(world, 'd'))
        eyes = np.array([np.linalg.inv(np.asarray(viewer.modelview, 'd'))[3, :3] for viewer in viewers])
        tangent = max(float(viewer.tangent) for viewer in viewers)
        nearest = smallest / max(coverage.max() * tangent, 1e-9)
        held = self._asked
        if (held is not None and held[0].shape == eyes.shape and held[1] == tangent
                and np.linalg.norm(eyes - held[0], axis=1).max() < self.SETTLE * nearest):
            return False
        uniform = self._all_at(viewers, coverage, low, high, smallest, largest)
        if uniform is not None:
            self._asked = (eyes, tangent)
            return self._share(np.full(len(placements), uniform, dtype='i4'))
        fraction = np.zeros(len(placements))
        for viewer in viewers:
            modelview = np.asarray(viewer.modelview, 'd')
            distances = np.linalg.norm((centres @ modelview)[:, :3], axis=1)
            tangents = np.broadcast_to(viewer.tangents(distances), distances.shape)
            seen = np.where(distances <= sizes, 1.0,
                            sizes / np.maximum(distances * tangents, 1e-9))
            fraction = np.maximum(fraction, np.minimum(seen, 1.0))
        level = self._levels_for(fraction, coverage)
        if held is not None:
            # coarser only once the coverage is past the threshold by the band
            eased = self._levels_for(fraction / (1.0 - self.band()), coverage)
            current = np.where(self._level < 0, len(self.children), self._level)
            wanted = np.where(level < 0, len(self.children), level)
            kept = np.where(wanted > current, np.maximum(current, np.where(eased < 0, len(self.children), eased)), wanted)
            level = np.where(kept >= len(self.children), -1, kept).astype('i4')
        self._asked = (eyes, tangent)
        return self._share(level)

    def _standing(self, world: np.ndarray) -> tuple:
        """Where the placements stand in the world: centres, radii and their extremes.

        Kept while the world matrix and the placements are the ones it was made from.
        """
        key = (world.tobytes(), self.placements, float(self.radius), tuple(self.center))
        held = self._placed
        if held is not None and held[0][0] == key[0] and held[0][1] is key[1] and held[0][2:] == key[2:]:
            return held[1]     # type: ignore[no-any-return]  # the tuple this method made
        placements = self._all().astype('d')
        centre = np.append(np.asarray(self.center, 'd')[:3], 1.0)
        centres = (centre @ placements) @ world
        sizes = np.linalg.norm(placements[:, 0, :3], axis=1) * float(self.radius) * lod.uniform_scale(world)
        made = (centres, sizes, centres[:, :3].min(axis=0), centres[:, :3].max(axis=0),
                float(sizes.min()), float(sizes.max()))
        self._placed = (key, made)
        return made

    def _all_at(self, viewers: Any, coverage: np.ndarray, low: np.ndarray, high: np.ndarray,
                smallest: float, largest: float) -> "Optional[int]":
        """The one level every placement is at, told from the box they stand in; None where they may differ.

        Most of a forest is far enough away to be at one level, and this spares
        working out each tree's own distance there. One perspective camera only.
        """
        if len(viewers) != 1 or viewers[0].orthographic:
            return None
        eye = np.linalg.inv(np.asarray(viewers[0].modelview, 'd'))[3, :3]
        near = float(np.linalg.norm(np.maximum(np.maximum(low - eye, eye - high), 0.0)))
        far = float(np.linalg.norm(np.maximum(np.abs(eye - low), np.abs(eye - high))))
        tangent = float(viewers[0].tangent)
        most = 1.0 if near <= largest else min(1.0, largest / (near * tangent))
        least = 1.0 if far <= smallest else min(1.0, smallest / (far * tangent))
        # a threshold moved by the band counts too, so no placement the band holds is moved early
        bounds = self._levels_for(np.array([most, least / (1.0 - self.band())]), coverage)
        return int(bounds[0]) if bounds[0] == bounds[1] else None

    def _levels_for(self, fraction: np.ndarray, coverage: np.ndarray) -> np.ndarray:
        level = (fraction[:, None] < coverage[None, :]).sum(axis=1).astype('i4')
        level[level >= len(self.children)] = -1
        return level

    def boundingVolume(self, mode: Any = None) -> Any:
        """A box around every placement at the finest level's size, whichever level draws it."""
        current = boundingvolume.getCachedVolume(self)
        if current is not None:
            return current
        placements = self._all()
        if not len(placements):
            volume: Any = boundingvolume.BoundingVolume()
        else:
            centre = np.append(np.asarray(self.center, 'd')[:3], 1.0)
            centres = (centre @ placements.astype('d'))[:, :3]
            reach = np.linalg.norm(placements[:, 0, :3], axis=1, keepdims=True) * float(self.radius)
            volume = boundingvolume.AABoundingBox.fromPoints(
                np.concatenate([centres - reach, centres + reach]))
        return boundingvolume.cacheVolume(
            self, volume, ((self, 'placements'), (self, 'center'), (self, 'radius'), (volume, None)))


class InstancedModel(Group):
    """A whole model drawn many times, one node per part rather than per copy.

    A model with parts placed by hand is one subtree per copy, and the render
    pass then does its per-object work -- a world matrix, a bounding volume, a
    frustum test, a sort key, a draw -- once for every part of every copy. The
    scene grows with the number of copies whether or not any of them can be
    seen, and a set parked out of the way costs exactly what a set on screen
    does.

    This is the same model as one :class:`InstancedShape` per *part*, each
    carrying every copy's matrix. The pass sees as many objects as the model has
    parts, however many copies there are, and each part draws in one batch.

    Build it from a loaded model and drive it with :meth:`place`::

        pool = InstancedModel(model=art.load('weapons/rocket.glb'))
        pool.place(matrices)        # (N,4,4), one per copy

    ``place`` with nothing draws nothing, which is what an empty set has to
    look like.
    """

    def __init__(self, model: Any = None, parts: Any = None,
                 **named: Any) -> None:
        super(InstancedModel, self).__init__(**named)
        self._parts = list(parts) if parts is not None else (
            model_parts(model) if model is not None else [])
        #: One instanced shape per part, in the order the model built them, and
        #: the part's own matrix alongside so `place` need not walk anything.
        self._locals = np.stack([matrix for _shape, matrix in self._parts]) \
            if self._parts else np.zeros((0, 4, 4), 'f')
        self._shapes = [
            InstancedShape(geometry=shape.geometry,
                           appearance=getattr(shape, 'appearance', None))
            for shape, _matrix in self._parts
        ]
        self.children = list(self._shapes)

    def __len__(self) -> int:
        """How many parts the model was flattened into."""
        return len(self._shapes)

    def place(self, copies: Any) -> None:
        """Draw the model once at each of ``copies``, an ``(N,4,4)`` array.

        Each part is placed at its own matrix within the model, composed with
        the copy's -- one array operation per part, rather than a field written
        on a transform per part per copy.
        """
        if copies is None or not len(copies):
            for shape in self._shapes:
                if len(shape.placements):
                    shape.placements = []
            return
        copies = np.asarray(copies, dtype='f').reshape(-1, 4, 4)
        for index, shape in enumerate(self._shapes):
            shape.placements = np.matmul(self._locals[index], copies)
