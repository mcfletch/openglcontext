"""Emissive surfaces as lights: a shape whose material glows above a threshold lights what is around it.

``lights.emissive`` makes each shape whose emissive colour (the material's factor times its strength, in linear
radiance) has a channel of at least ``lights.emissiveThreshold`` into point lights placed over its bounding box, in the
light buffer of the frame (:mod:`~OpenGLContext.passes.device.lighttiles`) beside the scene's own lights.  The lights
are sampled lights: with ray queries each casts a traced shadow toward a point of its source, so a long strip or a wide
sign lights with a soft shadow.  The shape itself is drawn and reflected as it was.

Where a frame is to shade fewer lights, the lights farther from the eye than a distance become one for each cell of a
grid over the world (:meth:`Emitters.merged_beyond`): the light of the members together, at the centre of it, reaching
no farther than they did, so that the tiles that listed several list one.

A shape lights by its mesh's surface (:func:`surface_of`): its area ``A`` and ``N``, the sum of its triangles' areas
each along the way the triangle faces, both in world units after the shape's place.  ``|N|`` of the area faces one way,
as a panel does, and lights only the side it faces: a light of intensity ``|N|`` facing along ``N``, whose light falls
off with the cosine to that direction (a Lambertian panel's ``L |N| cos``).  The rest, ``A - |N|``, lights every way as
a convex body of radiance ``L`` does, which shows a point ``(A - |N|) / 4`` of its area on average over directions: a
light of that intensity.  A flat one-sided panel is all of the first and a closed body all of the second.  A part under
:data:`LEAST_SHARE` of the shape's light is left out.  A shape whose mesh has no surface to measure is taken as the body
of its box: a box of extents ``a``, ``b`` and ``c`` has ``A = 2(ab + bc + ca)`` and ``N = 0``.  The light's colour is
``L``, so a point at distance ``d`` before a panel is lit by ``L |N| cos / d^2``.  A shape much longer than it is wide
is split along its length into up to :data:`MAX_PARTS` lights of an equal share each, so that a strip is lit along its
length.  Each light's source radius, which a sampled shadow ray is aimed within, is half the larger of a part's length
and the shape's greatest cross-section; the attenuation floor is the square of twice that radius, so a point nearer a
light than its part is long is lit as if it were that far off, which keeps the lights of a strip from showing as spots
on a surface beside it.  A point is lit from the distance ``d`` less :data:`NEAR` of the shape's smallest extent (the
attenuation is ``1 / (d - r)^2``), because a body is nearer a point that faces it than its centre is.

Everything here is arithmetic over columns and names no device.  The lights are placed by ``native/render_core`` where
it is installed, and in NumPy otherwise.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any, Optional

import numpy as np

from OpenGLContext import nativecore
from OpenGLContext.passes.device.lighttiles import (
    AMBIENT, ATTENUATION, COLOUR, DIRECTION, FACES, FLAGS, FLOOR, GLOWS, INTENSITY, KIND, POSITION, RADIUS, RANGE,
    ROW_FLOATS)

__all__ = ['CUTOFF', 'LEAST_SHARE', 'MAX_PARTS', 'MERGE_CELL', 'NEAR', 'RANGE_RATIO', 'THRESHOLD', 'Emitters',
           'emitters_of', 'glowing', 'joined',
           'surface_of']

#: The emissive channel, in linear radiance, at which a shape lights its surroundings unless the definition's
#: ``lights.emissiveThreshold`` says otherwise.
THRESHOLD = 1.0
#: The lights a shape is split into along its longest side at most.
MAX_PARTS = 16
#: The share of a shape's area under which its facing part or its every-way part makes no light: a flat mesh measures a
#: sliver of area that faces no way, and a closed one a sliver that faces one.
LEAST_SHARE = 0.01
#: How far a lamp is taken to sit inside its shape's surface, as a share of the shape's smallest extent: a point that
#: faces a body is lit from nearer than its centre.  The share is the one at which the lamps of a block a metre from a
#: wall light it as the traced bounce light of the block does (0.89 of it in
#: ``tests/unit/backends/vulkan/test_vulkan_ray_gi.py``).
NEAR = 0.75
#: The side of the cells far lights are merged by, as a share of the distance they are merged beyond.
MERGE_CELL = 0.2
#: The columns of a row that are not in lighttiles' names. The radiance, in the units of a light's intensity, under
#: which an emissive light is taken to reach nothing: a light of a large shape would otherwise list itself in every tile
#: of a view that shows it, however far off, and a scene of hundreds of glowing shapes shades each pixel by all of them.
#: A level of 8-bit colour is 1/255 of a unit of radiance.
CUTOFF = 1.0 / 128.0
#: A light's range, which fades its radiance to nothing at that distance and is how far the tiles list it, as a multiple
#: of the distance at which the radiance falls to :data:`CUTOFF`: the fade (``1 - (d / range) ** 4``) then leaves a
#: light within 3 per cent of its radiance at half that distance.
RANGE_RATIO = 1.25
_SPOT = slice(20, 24)
_POINT = 2.0


@dataclass
class Emitters:
    """The lights of the emissive shapes of a frame, in world space: one row of arrays each."""

    position: np.ndarray
    colour: np.ndarray
    #: The area a light shows a point, in square world units.
    intensity: np.ndarray
    #: The radius of each light's source in world units.
    source: np.ndarray
    #: How far the light sits inside its shape's surface toward a point that faces it, in world units: :data:`NEAR` of
    #: the shape's smallest extent.
    near: Optional[np.ndarray] = None
    #: The farthest each light reaches, in world units, where that is nearer than its intensity would take it; None, or
    #: infinity, where it is not.
    bound: Optional[np.ndarray] = None
    #: The way each light faces, a unit vector in world space, for a light that lights only that side; zeros, or None
    #: for all, where it lights every way.
    facing: Optional[np.ndarray] = None
    #: The place of the shape each light was made from, ``(n, 4, 4)`` row vectors, and NaN for a light made from several
    #: (:meth:`merged_beyond`), which no shape is left out of the shadows of; None where no light has one.
    home: Optional[np.ndarray] = None
    #: The centre and half-extents of that shape's box in its own space, ``(n, 6)``.
    home_box: Optional[np.ndarray] = None
    #: The parts that shape was split into along its longest side; 1 where None.
    split: Optional[np.ndarray] = None

    def __len__(self) -> int:
        return len(self.intensity)

    def facings(self) -> np.ndarray:
        """:attr:`facing`, with zeros where it is None."""
        return np.zeros((len(self), 3)) if self.facing is None else np.asarray(self.facing, dtype=np.float64)

    def homes(self) -> tuple[np.ndarray, np.ndarray]:
        """:attr:`home` and :attr:`home_box`, NaN where they are None."""
        if self.home is None or self.home_box is None:
            return np.full((len(self), 4, 4), np.nan), np.full((len(self), 6), np.nan)
        return self.home, self.home_box

    def splits(self) -> np.ndarray:
        """:attr:`split`, with ones where it is None."""
        return np.ones(len(self), dtype=np.int64) if self.split is None else self.split

    def take(self, chosen: Any) -> 'Emitters':
        """The lights ``chosen`` (indices or a mask), in that order."""
        def each(values: Optional[np.ndarray]) -> Optional[np.ndarray]:
            return None if values is None else values[chosen]
        return Emitters(self.position[chosen], self.colour[chosen], self.intensity[chosen], self.source[chosen],
                        each(self.near),
                        each(self.bound), each(self.facing), each(self.home), each(self.home_box), each(self.split))

    def brightest_first(self) -> 'Emitters':
        """These lights in order of the brightest channel of colour times intensity, the order shadow maps are given to
        them in; equal ones as they are.
        """
        if len(self) < 2:
            return self
        return self.take(np.argsort(-np.max(self.colour, axis=1) * self.intensity, kind='stable'))

    def split_within(self, budget: int, most: int) -> int:
        """The most parts a shape may be split into for these lights, made with at most ``most``, to number no more than
        ``budget``; ``most`` where they do already, where ``budget`` is 0 (no limit), or where even whole shapes are
        more than it."""
        if budget <= 0 or len(self) <= budget:
            return most
        split = self.splits()
        for parts in range(most - 1, 0, -1):
            if round(float((np.minimum(split, parts) / split).sum())) <= budget:
                return parts
        return most

    def reaches(self) -> np.ndarray:
        """How far each light reaches in world units: :data:`RANGE_RATIO` of the distance its radiance falls to
        :data:`CUTOFF`, or its ``bound``.

        That distance is the one from the surface the light is measured to plus the distance to that surface.
        """
        near = np.zeros(len(self)) if self.near is None else np.asarray(self.near, dtype=np.float64)
        found: np.ndarray = RANGE_RATIO * (near + np.sqrt(np.maximum(np.max(self.colour, axis=1) * self.intensity,
                                                                     0.0) / CUTOFF))
        if self.bound is not None:
            found = np.minimum(found, self.bound)
        return found

    def merged_beyond(self, eye: np.ndarray, distance: float) -> 'Emitters':
        """These lights with those farther than ``distance`` from ``eye`` (world space) made one for each cell; itself
        where that joins none.

        The cells are :data:`MERGE_CELL` of ``distance`` on a side and fixed to the world, and one is merged where the
        whole of it is farther than ``distance``.  A merged light has its members' summed intensity, the colour that
        keeps the sum of their colours, their centre weighted by what each gives, a source that takes theirs in, and a
        ``bound`` at the farthest any of them reached.  A merged light lights every way, and a facing member gives it a
        quarter of its intensity, which sends out the light the member sent: ``pi f`` for a panel of intensity ``f``.
        """
        if distance <= 0.0 or len(self) < 2:
            return self
        side = distance * MERGE_CELL
        cells = np.floor(self.position / side)
        closest = np.clip(eye, cells * side, (cells + 1.0) * side)
        far = np.flatnonzero(np.linalg.norm(closest - eye, axis=1) > distance)
        _, found, counts = np.unique(cells[far], axis=0, return_inverse=True, return_counts=True)
        found = found.reshape(-1)
        company = counts[found] >= 2
        if not company.any():
            return self
        members = far[company]
        _, group = np.unique(found[company], return_inverse=True)
        group = group.reshape(-1)
        size = int(group.max()) + 1

        def summed(values: np.ndarray) -> np.ndarray:
            total = np.zeros((size,) + values.shape[1:])
            np.add.at(total, group, values)
            return total

        def largest(values: np.ndarray) -> np.ndarray:
            most = np.zeros(size)
            np.maximum.at(most, group, values)
            return most

        facing = self.facings()
        intensity = self.intensity[members] * np.where(np.any(facing[members] != 0.0, axis=1), 0.25, 1.0)
        colour = self.colour[members]
        given = np.maximum(intensity * np.max(colour, axis=1), 1e-30)
        weight = given / summed(given)[group]
        centre = summed(self.position[members] * weight[:, None])
        offset = np.linalg.norm(self.position[members] - centre[group], axis=1)
        near = np.zeros(len(self)) if self.near is None else np.asarray(self.near, dtype=np.float64)
        total = summed(intensity)
        kept = np.ones(len(self), dtype=bool)
        kept[members] = False
        bound = np.full(len(self), np.inf) if self.bound is None else self.bound
        merged = joined(
            replace(self, near=near, bound=bound, facing=facing).take(kept),
            Emitters(centre, summed(colour * intensity[:, None]) / total[:, None], total,
                     largest(offset + self.source[members]),
                     summed(near[members] * weight), largest(self.reaches()[members] + offset)))
        assert merged is not None
        return merged

    def rows(self, model_view: np.ndarray, sampled: bool = True) -> np.ndarray:
        """The lights as rows of the light buffer in the eye space of the row-vector ``model_view``; ``sampled`` says
        they cast traced shadows.

        Each row has the :data:`~OpenGLContext.passes.device.lighttiles.GLOWS` flag, and
        :data:`~OpenGLContext.passes.device.lighttiles.FACES` where the light faces one way.
        """
        rows = np.zeros((len(self), ROW_FLOATS), dtype=np.float32)
        if not len(self):
            return rows
        view = np.asarray(model_view, dtype=np.float64)
        scale = float(np.linalg.norm(view[:3, :3], axis=1).max())
        rows[:, KIND] = _POINT
        rows[:, INTENSITY] = self.intensity * scale * scale
        rows[:, RADIUS] = 0.0
        rows[:, FLOOR] = (2.0 * self.source * scale) ** 2
        rows[:, COLOUR] = self.colour
        rows[:, AMBIENT] = 0.0
        rows[:, POSITION] = (np.concatenate([self.position, np.ones((len(self), 1))], axis=1) @ view)[:, :3]
        facing = self.facings()
        faces = np.any(facing != 0.0, axis=1)
        rows[:, FLAGS] = GLOWS + FACES * faces
        rows[:, DIRECTION] = (0.0, 0.0, -1.0)
        if faces.any():
            turned = facing[faces] @ view[:3, :3]
            rows[faces, DIRECTION] = turned / np.maximum(np.linalg.norm(turned, axis=1, keepdims=True), 1e-30)
        # The distance a point is lit from is that to the shape's surface and not to its middle, a body being nearer
        # than its centre: (d - r)^2.
        near = np.zeros(len(self)) if self.near is None else np.asarray(self.near, dtype=np.float64) * scale
        rows[:, ATTENUATION] = np.column_stack([near * near, -2.0 * near, np.ones(len(self))])
        rows[:, RANGE] = self.reaches() * scale
        rows[:, _SPOT] = np.column_stack([np.full(len(self), 1.57), np.full(len(self), 0.785),
                                          np.full(len(self), 1.0 if sampled else 0.0),
                                          self.source * scale])
        return rows


def joined(*parts: Optional[Emitters]) -> Optional[Emitters]:
    """The lights of every part that has any, in one; None where none has."""
    held = [each for each in parts if each is not None and len(each)]
    if not held:
        return None
    if len(held) == 1:
        return held[0]
    bound = None
    if any(each.bound is not None for each in held):
        bound = np.concatenate([np.full(len(each), np.inf) if each.bound is None else each.bound for each in held])
    facing = None if all(each.facing is None for each in held) else np.concatenate([each.facings() for each in held])
    home = home_box = split = None
    if any(each.home is not None for each in held):
        home, home_box = (np.concatenate(found) for found in zip(*(each.homes() for each in held), strict=True))
    if any(each.split is not None for each in held):
        split = np.concatenate([each.splits() for each in held])
    return Emitters(np.concatenate([each.position for each in held]), np.concatenate([each.colour for each in held]),
                    np.concatenate([each.intensity for each in held]), np.concatenate([each.source for each in held]),
                    np.concatenate([np.zeros(len(each)) if each.near is None else each.near for each in held]), bound,
                    facing,
                    home, home_box, split)


def surface_of(positions: Any, indices: Any) -> np.ndarray:
    """``(area, Nx, Ny, Nz)`` of the triangles of ``positions`` (``(n, 3)``) by ``indices``, or by the positions three
    at a time where that is None.

    ``N`` is the sum of the triangles' areas each along the way it faces by its winding (counter-clockwise seen from the
    front): as long as the area for a flat mesh facing one way, and nothing for a closed one.  Zeros where there is no
    triangle.
    """
    points = np.asarray(positions, dtype=np.float64).reshape(-1, 3)
    corners = points[np.asarray(indices, dtype=np.int64).reshape(-1)] if indices is not None else points
    count = len(corners) // 3
    if not count:
        return np.zeros(4)
    triangles = corners[:3 * count].reshape(count, 3, 3)
    halved = 0.5 * np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    found = np.zeros(4)
    found[0] = float(np.linalg.norm(halved, axis=1).sum())
    found[1:] = halved.sum(axis=0)
    return found if np.isfinite(found).all() else np.zeros(4)


def glowing(emissive: Any, threshold: float) -> np.ndarray:
    """Which of the ``(n, 3)`` emissive colours ``emissive`` (linear radiance) glow at ``threshold``: those that are
    finite and have a channel of at least it.

    None glows where ``threshold`` is not a positive finite number, which is how ``lights.emissive`` off is given.
    """
    colours = np.asarray(emissive, dtype=np.float64).reshape(-1, 3)
    if threshold <= 0.0 or not math.isfinite(threshold):
        return np.zeros(len(colours), dtype=bool)
    found: np.ndarray = np.isfinite(colours).all(axis=1) & (colours.max(axis=1, initial=-np.inf) >= threshold)
    return found


def emitters_of(worlds: np.ndarray, centres: np.ndarray, halves: np.ndarray, emissive: np.ndarray,
                threshold: float = THRESHOLD, surfaces: Optional[np.ndarray] = None,
                max_parts: int = MAX_PARTS) -> Optional[Emitters]:
    """The lights of the shapes among ``worlds`` that glow, or None where none does.

    ``worlds`` are ``(n, 4, 4)`` row-vector places, ``centres`` and ``halves`` the centre and half-extents of each
    shape's box in its own space, and ``emissive`` the ``(n, 3)`` emissive colours in linear radiance.  A shape glows
    where its brightest channel is at least ``threshold``.  ``surfaces`` are each shape's :func:`surface_of` in its own
    space; a shape without one, or with an area of 0, lights as its box does.  A shape is at most ``max_parts`` parts
    along its length.  Each part of a shape gives its facing light, then its every-way light, where it has each.
    """
    if not len(worlds):
        return None
    lit = np.flatnonzero(glowing(emissive, threshold))
    if not len(lit):
        return None
    worlds = np.ascontiguousarray(np.asarray(worlds, dtype=np.float64)[lit])
    colour = np.ascontiguousarray(np.asarray(emissive, dtype=np.float64)[lit])
    centres = np.ascontiguousarray(np.asarray(centres, dtype=np.float64)[lit])
    halves = np.ascontiguousarray(np.asarray(halves, dtype=np.float64)[lit])
    measured = (np.zeros((len(lit), 4)) if surfaces is None
                else np.ascontiguousarray(np.asarray(surfaces, dtype=np.float64).reshape(-1, 4)[lit]))
    boxes = np.concatenate([centres, halves], axis=1)

    def made(position: np.ndarray, intensity: np.ndarray, source: np.ndarray, near: np.ndarray, facing: np.ndarray,
             owner: np.ndarray) -> Emitters:
        """The lights, each with what is its shape's (``owner``): colour, place, box and how far it was split."""
        sides = np.bincount(owner, minlength=len(worlds))
        kinds = np.ones(len(worlds))
        turned = np.any(facing != 0.0, axis=1)
        kinds[
            (np.bincount(owner[turned], minlength=len(worlds)) > 0)
            & (np.bincount(owner[~turned], minlength=len(worlds)) > 0)
        ] = 2
        parts = np.rint(sides / kinds).astype(np.int64)
        return Emitters(position, colour[owner], intensity, source, near, None, facing, worlds[owner], boxes[owner],
                        parts[owner])

    core = nativecore.load()
    if core is not None:
        # The core copies each shape's colour onto its lights, so it is given the shape's number there.
        numbered = np.zeros_like(colour)
        numbered[:, 0] = np.arange(len(colour))
        position, numbers, intensity, source, near, facing = core.emitter_lights(
            worlds, centres, halves, numbered, measured, max_parts, NEAR, LEAST_SHARE
        )
        return made(position, intensity, source, near, facing, np.rint(numbers[:, 0]).astype(np.int64))
    scale = np.linalg.norm(worlds[:, :3, :3], axis=2)
    axes = worlds[:, :3, :3] / np.maximum(scale[:, :, None], 1e-12)
    full = 2.0 * halves * scale
    place = np.einsum('ni,nij->nj', np.concatenate([centres, np.ones((len(lit), 1))], axis=1), worlds)[:, :3]
    order = np.argsort(full, axis=1)
    longest, middle = order[:, 2], order[:, 1]
    rows = np.arange(len(lit))
    length = full[rows, longest]
    cross = full[rows, middle]
    # What faces one way and what every way, in world units: the box's surface where the mesh gave none.  An area vector
    # goes as a normal does, times the determinant: |det W| W^-1 N for the row-vector place W.
    box_area = 2.0 * (full[:, 0] * full[:, 1] + full[:, 1] * full[:, 2] + full[:, 2] * full[:, 0])
    has_surface = measured[:, 0] > 0.0
    own_facing = np.linalg.norm(measured[:, 1:], axis=1)
    linear = worlds[:, :3, :3]
    turned = np.einsum('nij,nj->ni', np.linalg.pinv(linear), measured[:, 1:]) * np.abs(np.linalg.det(linear))[:, None]
    facing = np.where(has_surface[:, None], turned, 0.0)
    pairs = (scale[:, 0] * scale[:, 1] + scale[:, 1] * scale[:, 2] + scale[:, 2] * scale[:, 0]) / 3.0
    every_way = np.where(has_surface, np.maximum(measured[:, 0] - own_facing, 0.0) * pairs, box_area)
    facing_area = np.linalg.norm(facing, axis=1)
    total = facing_area + every_way
    faces = facing_area > LEAST_SHARE * total
    spreads = (every_way > LEAST_SHARE * total) | ~faces
    parts = np.clip(np.ceil(length / np.maximum(cross, 1e-3)), 1, max_parts).astype(np.int64)
    shape_of = np.repeat(rows, parts)
    first = np.cumsum(parts) - parts
    which = np.arange(parts.sum()) - np.repeat(first, parts)
    along = (2.0 * which + 1.0) / np.repeat(parts, parts) - 1.0
    direction = axes[rows, longest]
    position = place[shape_of] + direction[shape_of] * (0.5 * length[shape_of] * along)[:, None]
    source = np.maximum(0.5 * np.maximum(length[shape_of] / parts[shape_of], cross[shape_of]), 1e-3)
    near = NEAR * full.min(axis=1)[shape_of]
    kinds = np.stack([faces[shape_of], spreads[shape_of]], axis=1).reshape(-1)
    part = np.repeat(np.arange(len(shape_of)), 2)[kinds]
    is_facing = np.tile([True, False], len(shape_of))[kinds]
    owner = shape_of[part]
    unit = facing[owner] / np.maximum(facing_area[owner], 1e-30)[:, None]
    intensity = np.where(is_facing, facing_area[owner], every_way[owner] / 4.0) / parts[owner]
    return made(position[part], intensity, source[part], near[part], np.where(is_facing[:, None], unit, 0.0), owner)
