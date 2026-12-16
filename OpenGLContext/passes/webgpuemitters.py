"""Emissive surfaces as lights: a shape whose material glows above a threshold lights what is around it.

``emissiveLights`` makes each shape whose emissive colour (the material's factor times its strength, in linear radiance) has a
channel of at least ``emissiveLightThreshold`` into point lights placed over its bounding box, in the light buffer of the frame
(:mod:`~OpenGLContext.passes.webgpulights`) beside the scene's own lights.  The lights are sampled lights: with ray queries each
casts a traced shadow toward a point of its source, so a long strip or a wide sign lights with a soft shadow.  The shape itself is
drawn and reflected as it was.

Where a frame is to shade fewer lights, the lights farther from the eye than a distance become one for each cell of a grid over the
world (:meth:`Emitters.merged_beyond`): the light of the members together, at the centre of it, reaching no farther than they did, so
that the tiles that listed several list one.

A shape of extents ``a``, ``b`` and ``c`` (world units, after its place's scale) emits like a convex body of radiance ``L`` over its
surface area ``S = 2(ab + bc + ca)``: the area it shows a point is ``S / 4`` on average over directions.  The light's colour is ``L``
and its intensity that area, so a point at distance ``d`` facing the shape is lit by ``L S / (4 d^2)``, which is the shape's
irradiance there with the cosine terms averaged.  A shape much longer than it is wide is split along its length into up to
:data:`MAX_PARTS` lights of an equal share each, so that a strip is lit along its length.  Each light's source radius, which a
sampled shadow ray is aimed within, is half the larger of a part's length and the shape's greatest cross-section; the attenuation
floor is the square of twice that radius, so a point nearer a light than its part is long is lit as if it were that far off, which keeps
the lights of a strip from showing as spots on a surface beside it.  A point is lit from the distance ``d`` less :data:`NEAR` of the shape's smallest
extent (the attenuation is ``1 / (d - r)^2``), because a body is nearer a point that faces it than its centre is.

Everything here is arithmetic over columns and names no device.  The lights are placed by ``native/render_core`` where it is
installed, and in NumPy otherwise.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.passes.webgpulights import (
    AMBIENT, ATTENUATION, COLOUR, FLOOR, INTENSITY, KIND, POSITION, RADIUS, RANGE, ROW_FLOATS)

try:
    import opengl_render_core as _native
except ImportError:
    _native = None
#: The native loop (``native/render_core``), None where it is not installed or ``OPENGLCONTEXT_NATIVE`` is ``off``; one built before ``emitter_lights`` places no lights.
NATIVE: Any = None if renderoptions.env_text('OPENGLCONTEXT_NATIVE').strip().lower() == 'off' else _native

__all__ = ['CUTOFF', 'MAX_PARTS', 'MERGE_CELL', 'NEAR', 'RANGE_RATIO', 'THRESHOLD', 'Emitters', 'emitters_of', 'joined']

#: The emissive channel, in linear radiance, at which a shape lights its surroundings unless the definition's ``emissiveLightThreshold`` says otherwise.
THRESHOLD = 1.0
#: The lights a shape is split into along its longest side at most.
MAX_PARTS = 16
#: How far a lamp is taken to sit inside its shape's surface, as a share of the shape's smallest extent: a point that faces a body is lit
#: from nearer than its centre.  The share is the one at which the lamps of a block a metre from a wall light it as the traced bounce light
#: of the block does (0.89 of it in ``tests/unit/test_vulkan_ray_gi.py``).
NEAR = 0.75
#: The side of the cells far lights are merged by, as a share of the distance they are merged beyond.
MERGE_CELL = 0.2
#: The columns of a row that are not in webgpulights' names.
#: The radiance, in the units of a light's intensity, under which an emissive light is taken to reach nothing: a light of a large
#: shape would otherwise list itself in every tile of a view that shows it, however far off, and a scene of hundreds of glowing shapes
#: shades each pixel by all of them.  A level of 8-bit colour is 1/255 of a unit of radiance.
CUTOFF = 1.0 / 128.0
#: A light's range, which fades its radiance to nothing at that distance and is how far the tiles list it, as a multiple of the distance at which
#: the radiance falls to :data:`CUTOFF`: the fade (``1 - (d / range) ** 4``) then leaves a light within 3 per cent of its radiance at half that distance.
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
    #: How far the light sits inside its shape's surface toward a point that faces it, in world units: :data:`NEAR` of the shape's smallest extent.
    near: Optional[np.ndarray] = None
    #: The farthest each light reaches, in world units, where that is nearer than its intensity would take it; None, or infinity, where it is not.
    bound: Optional[np.ndarray] = None

    def __len__(self) -> int:
        return len(self.intensity)

    def reaches(self) -> np.ndarray:
        """How far each light reaches in world units: :data:`RANGE_RATIO` of the distance its radiance falls to :data:`CUTOFF`, or its ``bound``.

        That distance is the one from the surface the light is measured to plus the distance to that surface.
        """
        near = np.zeros(len(self)) if self.near is None else np.asarray(self.near, dtype=np.float64)
        found: np.ndarray = RANGE_RATIO * (near + np.sqrt(np.maximum(np.max(self.colour, axis=1) * self.intensity, 0.0) / CUTOFF))
        if self.bound is not None:
            found = np.minimum(found, self.bound)
        return found

    def merged_beyond(self, eye: np.ndarray, distance: float) -> 'Emitters':
        """These lights with those farther than ``distance`` from ``eye`` (world space) made one for each cell; itself where that joins none.

        The cells are :data:`MERGE_CELL` of ``distance`` on a side and fixed to the world, and one is merged where the whole of it is
        farther than ``distance``.  A merged light has its members' summed intensity, the colour that keeps the sum of their colours, their
        centre weighted by what each gives, a source that takes theirs in, and a ``bound`` at the farthest any of them reached.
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

        intensity, colour = self.intensity[members], self.colour[members]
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
            Emitters(self.position[kept], self.colour[kept], self.intensity[kept], self.source[kept], near[kept], bound[kept]),
            Emitters(centre, summed(colour * intensity[:, None]) / total[:, None], total, largest(offset + self.source[members]),
                     summed(near[members] * weight), largest(self.reaches()[members] + offset)))
        assert merged is not None
        return merged

    def rows(self, model_view: np.ndarray, sampled: bool = True) -> np.ndarray:
        """The lights as rows of the light buffer in the eye space of the row-vector ``model_view``; ``sampled`` says they cast traced shadows."""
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
        rows[:, 12:15] = (0.0, 0.0, -1.0)
        # The distance a point is lit from is that to the shape's surface and not to its middle, a body being nearer than its centre: (d - r)^2.
        near = np.zeros(len(self)) if self.near is None else np.asarray(self.near, dtype=np.float64) * scale
        rows[:, ATTENUATION] = np.column_stack([near * near, -2.0 * near, np.ones(len(self))])
        rows[:, RANGE] = self.reaches() * scale
        rows[:, _SPOT] = np.column_stack([np.full(len(self), 1.57), np.full(len(self), 0.785), np.full(len(self), 1.0 if sampled else 0.0),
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
    return Emitters(np.concatenate([each.position for each in held]), np.concatenate([each.colour for each in held]),
                    np.concatenate([each.intensity for each in held]), np.concatenate([each.source for each in held]),
                    np.concatenate([np.zeros(len(each)) if each.near is None else each.near for each in held]), bound)


def emitters_of(worlds: np.ndarray, centres: np.ndarray, halves: np.ndarray, emissive: np.ndarray,
                threshold: float = THRESHOLD) -> Optional[Emitters]:
    """The lights of the shapes among ``worlds`` that glow, or None where none does.

    ``worlds`` are ``(n, 4, 4)`` row-vector places, ``centres`` and ``halves`` the centre and half-extents of each shape's box in its own
    space, and ``emissive`` the ``(n, 3)`` emissive colours in linear radiance.  A shape glows where its brightest channel is at least
    ``threshold``.
    """
    if not len(worlds) or threshold <= 0.0 or not math.isfinite(threshold):
        return None
    glowing = np.nonzero(np.isfinite(emissive).all(axis=1) & (emissive.max(axis=1) >= threshold))[0]
    if not len(glowing):
        return None
    worlds = np.ascontiguousarray(np.asarray(worlds, dtype=np.float64)[glowing])
    colour = np.ascontiguousarray(np.asarray(emissive, dtype=np.float64)[glowing])
    centres = np.ascontiguousarray(np.asarray(centres, dtype=np.float64)[glowing])
    halves = np.ascontiguousarray(np.asarray(halves, dtype=np.float64)[glowing])
    placed = getattr(NATIVE, 'emitter_lights', None)
    if placed is not None:
        return Emitters(*placed(worlds, centres, halves, colour, MAX_PARTS, NEAR))
    scale = np.linalg.norm(worlds[:, :3, :3], axis=2)
    axes = worlds[:, :3, :3] / np.maximum(scale[:, :, None], 1e-12)
    full = 2.0 * halves * scale
    place = np.einsum('ni,nij->nj', np.concatenate([centres, np.ones((len(glowing), 1))], axis=1), worlds)[:, :3]
    order = np.argsort(full, axis=1)
    longest, middle = order[:, 2], order[:, 1]
    rows = np.arange(len(glowing))
    length = full[rows, longest]
    cross = full[rows, middle]
    area = 2.0 * (full[:, 0] * full[:, 1] + full[:, 1] * full[:, 2] + full[:, 2] * full[:, 0])
    parts = np.clip(np.ceil(length / np.maximum(cross, 1e-3)), 1, MAX_PARTS).astype(np.int64)
    shape_of = np.repeat(rows, parts)
    first = np.cumsum(parts) - parts
    which = np.arange(parts.sum()) - np.repeat(first, parts)
    along = (2.0 * which + 1.0) / np.repeat(parts, parts) - 1.0
    direction = axes[rows, longest]
    position = place[shape_of] + direction[shape_of] * (0.5 * length[shape_of] * along)[:, None]
    source = 0.5 * np.maximum(length[shape_of] / parts[shape_of], cross[shape_of])
    near = NEAR * full.min(axis=1)
    return Emitters(position, colour[shape_of], area[shape_of] / (4.0 * parts[shape_of]), np.maximum(source, 1e-3), near[shape_of])
