"""Which lights of a scene with many take the shader's slots, and the rest -- no GL

The lit shaders hold :data:`~OpenGLContext.render.blocks.MAX_LIGHTS` slots in
the ``LightBlock``. A scene with more lights than that has its point and spot
lights listed by cell (:mod:`~OpenGLContext.passes.lightclusters`), and the
slots hold what a list cannot: directional lights, which reach everywhere, and
lights with a shadow map, which the shader finds by slot.

Neither choice depends on where the camera is. The slots left over are given to
the listed lights nearest the camera, for the programs that read only the slots
(particles, volumes, X3D shaders); the programs that read the lists skip them.

A zone or a light's scope switches lights off for a draw. For listed lights it
does so by group: the lights under the same rule share one bit of the draw's
mask, from bit :data:`GROUP_SHIFT` up.
"""
from __future__ import annotations

import math
from collections.abc import Hashable, Iterable, Sequence
from dataclasses import dataclass
from typing import Optional

import numpy as np

from OpenGLContext.passes.lightclusters import RECORD_TEXELS

__all__ = ['DIRECTIONAL', 'GROUP_SHIFT', 'MAX_GROUPS', 'MAX_SHADED_LIGHTS', 'OFF', 'POINT', 'SPOT',
           'Groups', 'LightRows', 'LightValues', 'SlotPlan', 'group_lights', 'importance', 'kept', 'nearest',
           'nearest_lamps', 'plan_slots', 'records']

#: The shader's light types (_lights_inc.glsl).
OFF, DIRECTIONAL, POINT, SPOT = 0, 1, 2, 3

#: The most lights a scene is shaded by, and ``maximumLights``' default.
MAX_SHADED_LIGHTS = 1024

#: The bit of a draw's light mask that is group 0's; the bits below are the slots'.
GROUP_SHIFT = 32

#: How many groups the mask has bits for (``localLightsOff`` in ``ClusterBlock``).
MAX_GROUPS = 128


def kept(directional: Sequence[bool], shadowed: Sequence[bool], limit: int,
         importance: Optional[np.ndarray] = None) -> list[int]:
    """The lights shaded of a scene with more than `limit`, in scene order

    The directional ones are kept first, then those casting shadows, then the
    rest: as the scene lists them, or, where `importance` gives each light's, the
    most important, chosen by one partition of the array.
    """
    room = max(0, limit)
    fixed = [n for n in range(len(directional)) if directional[n]]
    fixed += [n for n in range(len(directional)) if shadowed[n] and not directional[n]]
    fixed = fixed[:room]
    rest = np.ones(len(directional), dtype=bool)
    rest[fixed] = False
    rest_rows = np.flatnonzero(rest)
    room -= len(fixed)
    if len(rest_rows) > room:
        if importance is None:
            rest_rows = rest_rows[:room]
        elif room <= 0:
            rest_rows = rest_rows[:0]
        else:
            rest_rows = rest_rows[np.argpartition(-np.asarray(importance)[rest_rows], room - 1)[:room]]
    return sorted([*fixed, *map(int, rest_rows)])


def importance(places: np.ndarray, strengths: np.ndarray, camera: np.ndarray) -> np.ndarray:
    """How much each light of `places` matters to a camera at `camera`: its strength over its squared distance

    The distance is kept off zero so a light at the camera is the most important rather than not a number.
    """
    offset = np.asarray(places, dtype=np.float64) - np.asarray(camera, dtype=np.float64)
    found: np.ndarray = np.asarray(strengths, dtype=np.float64) / np.maximum((offset * offset).sum(axis=1), 1e-6)
    return found


@dataclass(frozen=True)
class SlotPlan:
    """Where each light of a frame goes, by its index among the frame's lights

    `fixed` take the first slots and every program shades them from there.
    `listed` are shaded from the lists. `room` is how many slots are left,
    which :func:`nearest` fills with listed lights for the programs that read
    only the slots.
    """

    fixed: tuple[int, ...]
    listed: tuple[int, ...]
    room: int


def plan_slots(directional: Sequence[bool], shadowed: Sequence[bool], slots: int) -> SlotPlan:
    """The :class:`SlotPlan` for lights with `slots` slots to share

    A light with a shadow map that finds no slot is listed, and is shaded
    without its shadow.
    """
    count = len(directional)
    wanted = [n for n in range(count) if directional[n]]
    wanted += [n for n in range(count) if shadowed[n] and not directional[n]]
    fixed = tuple(wanted[:max(0, slots)])
    held = set(fixed)
    listed = tuple(n for n in range(count) if not directional[n] and n not in held)
    return SlotPlan(fixed, listed, max(0, slots - len(fixed)))


def nearest(distances: np.ndarray, room: int) -> np.ndarray:
    """The indices of the `room` least of `distances`, nearest first"""
    return np.argsort(distances, kind='stable')[:max(0, room)]


def nearest_lamps(locations: Sequence[Optional[Sequence[float]]], matrices: np.ndarray, view: np.ndarray,
                  room: int) -> np.ndarray:
    """The indices of the `room` lights nearest the camera, nearest first, as one expression over all of them

    `locations` is each light's own position, None for a light with no place (a directional one), which comes before any
    other; `matrices` the ``(n, 4, 4)`` transforms that carry the lights to the world and `view` the matrix after them,
    both in the row-vector convention, so a light's place in eye space is ``(location, 1) @ matrix @ view``.
    """
    if room <= 0 or not len(locations):
        return np.zeros(0, dtype=np.intp)
    placed = np.fromiter((place is not None for place in locations), dtype=bool, count=len(locations))
    homogeneous = np.ones((len(locations), 4))
    homogeneous[placed, :3] = [np.asarray(place, dtype='d')[:3] for place in locations if place is not None]
    eye = np.einsum('ni,nij->nj', homogeneous, np.asarray(matrices, dtype='d')) @ np.asarray(view, dtype='d')
    scale = np.where(eye[:, 3] == 0.0, 1.0, eye[:, 3])
    distances = np.linalg.norm(eye[:, :3] / scale[:, None], axis=1)
    distances[~placed] = -1.0
    return nearest(distances, room)


@dataclass(frozen=True)
class Groups:
    """The listed lights sorted into groups that are switched off together

    `of` is each light's group and `first` the index of a light of each group,
    which stands for it. `overflowed` says there were more rules than groups,
    and the lights past the last share its.
    """

    of: tuple[int, ...]
    first: tuple[int, ...]
    overflowed: bool


def group_lights(rules: Iterable[Hashable]) -> Groups:
    """Group lights by the rule each is switched off under: equal rules, one group"""
    numbers: dict[Hashable, int] = {}
    of: list[int] = []
    first: list[int] = []
    overflowed = False
    for index, rule in enumerate(rules):
        number = numbers.get(rule)
        if number is None:
            if len(first) < MAX_GROUPS:
                number = len(first)
                first.append(index)
            else:
                number = MAX_GROUPS - 1
                overflowed = True
            numbers[rule] = number
        of.append(number)
    return Groups(tuple(of), tuple(first), overflowed)


@dataclass(frozen=True)
class LightValues:
    """One light in world coordinates, with the values the shader shades it by"""

    kind: int
    position: tuple[float, float, float]
    direction: tuple[float, float, float]
    color: tuple[float, float, float]
    intensity: float
    attenuation: tuple[float, float, float]
    attenuation_floor: float
    #: glTF's range, 0 for none.
    light_range: float
    #: VRML97's and X3D's radius in world units, 0 for none.
    radius: float
    beam_width: float
    cutoff_angle: float
    ambient_intensity: float
    #: A spot light that falls off with the cosine of the angle from its direction, as a glowing panel does.
    facing: bool = False

    def reach(self, view_scale: float) -> float:
        """The distance in world units past which this light lights nothing

        `view_scale` is the length a world unit has in eye space: the shader
        measures the radius scaled by it and the range as it stands.
        """
        reach = self.radius if self.radius > 0.0 else math.inf
        if self.light_range > 0.0 and 0.0 < view_scale < math.inf:
            reach = min(reach, self.light_range / view_scale)
        return reach


def _record(light: LightValues, group: int) -> tuple[tuple[float, ...], ...]:
    """One light's record as _clusters_inc.glsl reads it; the first texel is the grid's to write"""
    return ((0.0, 0.0, 0.0, 0.0),
            (*light.color, light.intensity),
            (*light.attenuation, light.attenuation_floor),
            (*light.direction, light.kind + 4 * group),
            (light.light_range, light.radius, light.beam_width, light.cutoff_angle),
            (light.ambient_intensity, 1.0 if light.facing else 0.0, 0.0, 0.0))


def records(lights: Sequence[LightValues], groups: Sequence[int]) -> np.ndarray:
    """The lights' records, (N, RECORD_TEXELS, 4), as _clusters_inc.glsl reads them

    The first texel, the position and reach, is
    :func:`~OpenGLContext.passes.lightclusters.pack`'s to write.
    """
    rows = [_record(light, group) for light, group in zip(lights, groups, strict=True)]
    return np.array(rows, dtype=np.float32).reshape(-1, RECORD_TEXELS, 4)


class LightRows:
    """The listed lights as arrays, a row each, which a light's new values are written into

    `positions`, `records` and the `radii` and `ranges` the reach is made from are
    kept as they were made. :meth:`rewrite` replaces the rows of the lights whose values changed
    and counts :attr:`version` up, and :attr:`place_version` too where a light moved or
    its reach changed, which is what a grid of the lights is built from. :meth:`take_touched`
    names the rows whose records have been written since it was last asked.
    """

    def __init__(self, lights: Sequence[LightValues], groups: Sequence[int]) -> None:
        self.lights = list(lights)
        self.groups = tuple(groups)
        self.positions = np.array([light.position for light in lights], dtype=np.float64).reshape(-1, 3)
        self.radii = np.array([light.radius for light in lights], dtype=np.float64)
        self.ranges = np.array([light.light_range for light in lights], dtype=np.float64)
        self.records = records(lights, groups)
        self.version = 0
        self.place_version = 0
        self._touched: set[int] = set()

    def __len__(self) -> int:
        return len(self.lights)

    def rewrite(self, rows: Sequence[int], lights: Sequence[LightValues]) -> None:
        """Replace the rows `rows` with `lights`"""
        placed = False
        for row, light in zip(rows, lights, strict=True):
            was = self.lights[row]
            self.lights[row] = light
            self.records[row] = _record(light, self.groups[row])
            if (light.position != was.position or light.radius != was.radius
                    or light.light_range != was.light_range):
                self.positions[row] = light.position
                self.radii[row] = light.radius
                self.ranges[row] = light.light_range
                placed = True
        self._touched.update(rows)
        self.version += 1
        if placed:
            self.place_version += 1

    def take_touched(self) -> np.ndarray:
        """The rows written since this was last called, in order"""
        touched = np.array(sorted(self._touched), dtype=np.intp)
        self._touched.clear()
        return touched

    def reaches(self, view_scale: float) -> np.ndarray:
        """Each light's :meth:`LightValues.reach` for a view of `view_scale`, in one expression"""
        reach = np.where(self.radii > 0.0, self.radii, math.inf)
        if 0.0 < view_scale < math.inf:
            reach = np.where(self.ranges > 0.0, np.minimum(reach, self.ranges / view_scale), reach)
        return reach
