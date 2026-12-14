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

import numpy as np

from OpenGLContext.passes.lightclusters import RECORD_TEXELS

__all__ = ['DIRECTIONAL', 'GROUP_SHIFT', 'MAX_GROUPS', 'MAX_SHADED_LIGHTS', 'OFF', 'POINT', 'SPOT',
           'Groups', 'LightValues', 'SlotPlan', 'group_lights', 'kept', 'nearest', 'plan_slots', 'records']

#: The shader's light types (_lights_inc.glsl).
OFF, DIRECTIONAL, POINT, SPOT = 0, 1, 2, 3

#: The most lights a scene is shaded by, and ``maximumLights``' default.
MAX_SHADED_LIGHTS = 1024

#: The bit of a draw's light mask that is group 0's; the bits below are the slots'.
GROUP_SHIFT = 32

#: How many groups the mask has bits for (``localLightsOff`` in ``ClusterBlock``).
MAX_GROUPS = 128


def kept(directional: Sequence[bool], shadowed: Sequence[bool], limit: int) -> list[int]:
    """The lights shaded of a scene with more than `limit`, in scene order

    The directional ones are kept first, then those casting shadows, then the
    rest as the scene lists them.
    """
    order = sorted(range(len(directional)),
                   key=lambda n: (not directional[n], not shadowed[n], n))
    return sorted(order[:max(0, limit)])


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

    def reach(self, view_scale: float) -> float:
        """The distance in world units past which this light lights nothing

        `view_scale` is the length a world unit has in eye space: the shader
        measures the radius scaled by it and the range as it stands.
        """
        reach = self.radius if self.radius > 0.0 else math.inf
        if self.light_range > 0.0 and 0.0 < view_scale < math.inf:
            reach = min(reach, self.light_range / view_scale)
        return reach


def records(lights: Sequence[LightValues], groups: Sequence[int]) -> np.ndarray:
    """The lights' records, (N, RECORD_TEXELS, 4), as _clusters_inc.glsl reads them

    The first texel, the position and reach, is
    :func:`~OpenGLContext.passes.lightclusters.pack`'s to write.
    """
    rows = [((0.0, 0.0, 0.0, 0.0),
             (*light.color, light.intensity),
             (*light.attenuation, light.attenuation_floor),
             (*light.direction, light.kind + 4 * group),
             (light.light_range, light.radius, light.beam_width, light.cutoff_angle),
             (light.ambient_intensity, 0.0, 0.0, 0.0))
            for light, group in zip(lights, groups, strict=True)]
    return np.array(rows, dtype=np.float32).reshape(-1, RECORD_TEXELS, 4)
