"""The lights of a scene's glowing shapes as light nodes a desktop GL pass owns -- no GL

``lights.emissive`` lights the surroundings of a shape whose material glows. The device pass writes those lights into
its light buffer (:mod:`~OpenGLContext.passes.device.emitterlights`); the GL pass shades the light nodes its walk of the
scene finds, so here the same lights are made into nodes, under a :class:`GlowLights` group that the pass walks beside
the scene and that is not part of it. They are then listed, put in slots or clustered, shadowed and masked by zones as
the scene's own lights are. A light sits inside its own shape, so that shape is left out of the light's shadow map; the
most intense lights come first, and take the shadow maps where there are more lights than maps.

The placing of the lights is :func:`~OpenGLContext.passes.device.emitterlights.emitters_of`'s. A light that lights every
way is a :class:`~OpenGLContext.scenegraph.light.PointLight`. A part of a shape that faces one way is a
:class:`~OpenGLContext.scenegraph.light.SpotLight` along the way it faces with a cut-off of a right angle and no beam,
whose light falls off with the angle from that direction as a Lambertian panel's falls off with its cosine: the node is
marked ``_facing``, which the lit shader reads in place of the cone's squared ramp. Each node's colour is the emission's
colour scaled to a brightest channel of 1, and its intensity the brightest channel times the area the light shows a
point. Its attenuation is the square of the distance less how far the light sits inside its shape, ``(d - near)^2``,
never less than the square of twice its source's radius, and its radius is how far the light reaches.

A shape glows where its material's emissive colour times its strength has a channel of at least the threshold. Blended
shapes and geometry with no triangles give no light.
"""
from __future__ import annotations

import math
from collections.abc import Hashable, Iterable, Sequence
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.passes.device import emitterlights
from OpenGLContext.scenegraph import light as light_module
from OpenGLContext.scenegraph.basenodes import Group
from OpenGLContext.scenegraph.meshdata import geometry_arrays

__all__ = ['GlowLights', 'Glowing', 'emission_of', 'glowing_emitters', 'glowing_parts', 'lamp_threshold', 'light_nodes',
           'light_table', 'nodes_of', 'parts_emitters', 'sourced_table', 'worlds_of']

#: The cut-off of a spot light that stands for a panel: the half of the world in front of it.
PANEL_CUTOFF = math.pi / 2

#: How far before a panel its light's shadow is drawn from, as a share of the source's radius. A panel stands behind the
#: frame and glazing bars of its window, which cover little of it and all of what a point on it sees.
SHADOW_STANDOFF = 0.35


def lamp_threshold(context: Any) -> float:
    """The emissive channel from which a shape gives lights (``lights.emissive``), 0 where the option is off."""
    if not renderoptions.option_flag(context, 'lights.emissive'):
        return 0.0
    return renderoptions.option_number(context, 'lights.emissiveThreshold')


def emission_of(shape: Any) -> Optional[np.ndarray]:
    """The linear emission of `shape`'s material: its emissive colour times its strength; None for a shape that is
    blended or has none.
    """
    appearance = getattr(shape, 'appearance', None)
    material = getattr(appearance, 'material', None) if appearance is not None else None
    emissive = getattr(material, 'emissiveColor', None)
    if emissive is None or float(getattr(material, 'transparency', 0.0) or 0.0) > 0.0:
        return None
    strength = float(getattr(material, 'emissiveStrength', 1.0))
    emission: np.ndarray = np.asarray(emissive, dtype=np.float64)[:3] * strength
    if emission.shape != (3,) or not np.isfinite(emission).all():
        return None
    return emission


class Glowing(NamedTuple):
    """A shape that glows, as its path and what its lights are made from in its own frame."""
    path: Any
    centre: np.ndarray
    half: np.ndarray
    emission: np.ndarray
    surface: np.ndarray


def glowing_parts(paths: Iterable[Any], threshold: float) -> list[Glowing]:
    """The shapes at the ends of `paths` that glow at `threshold`, with their boxes, emissions and surfaces."""
    if threshold <= 0.0 or not math.isfinite(threshold):
        return []
    found_parts: list[Glowing] = []
    for path in paths:
        emission = emission_of(path[-1])
        if emission is None or emission.max() < threshold:
            continue
        found = geometry_arrays(getattr(path[-1], 'geometry', None))
        if found is None or not len(found.attributes.get('POSITION', ())):
            continue
        positions = np.asarray(found.attributes['POSITION'], dtype=np.float64).reshape(-1, 3)
        indices = np.arange(len(positions) // 3 * 3) if found.indices is None else np.asarray(found.indices).ravel()
        low, high = positions.min(axis=0), positions.max(axis=0)
        found_parts.append(Glowing(path, 0.5 * (low + high), 0.5 * (high - low), emission,
                                   emitterlights.surface_of(positions, indices)))
    return found_parts


def worlds_of(parts: Sequence[Glowing]) -> np.ndarray:
    """The world matrices (row vectors) of `parts`' paths, ``(N, 4, 4)``."""
    if not parts:
        return np.zeros((0, 4, 4))
    return np.stack([np.asarray(part.path.transformMatrix(), dtype=np.float64) for part in parts])


def parts_emitters(parts: Sequence[Glowing], worlds: np.ndarray, threshold: float,
                   max_parts: int = emitterlights.MAX_PARTS) -> Optional[emitterlights.Emitters]:
    """The lights of `parts` placed by `worlds`; None where there are no parts."""
    if not parts:
        return None
    return emitterlights.emitters_of(worlds, np.stack([part.centre for part in parts]),
                                     np.stack([part.half for part in parts]),
                                     np.stack([part.emission for part in parts]), threshold,
                                     surfaces=np.stack([part.surface for part in parts]), max_parts=max_parts)


def glowing_emitters(paths: Iterable[Any], threshold: float) -> Optional[emitterlights.Emitters]:
    """The lights of the shapes at the ends of `paths` that glow at `threshold`; None where none does."""
    parts = glowing_parts(paths, threshold)
    return parts_emitters(parts, worlds_of(parts), threshold)


#: What a row of :func:`light_table` holds, in order: whether the light faces one way, its location, the way it faces,
#: its colour, its intensity, its attenuation, its radius, and the least its attenuation divides by.
COLUMNS = ('spot', 'x', 'y', 'z', 'dx', 'dy', 'dz', 'r', 'g', 'b', 'intensity', 'a0', 'a1', 'a2', 'radius', 'floor')


def light_table(emitters: Optional[emitterlights.Emitters]) -> np.ndarray:
    """The light nodes `emitters` are made into, one row each of :data:`COLUMNS`, ``(N, 16)``."""
    if emitters is None or not len(emitters):
        return np.zeros((0, len(COLUMNS)))
    facing = emitters.facings()
    near = np.zeros(len(emitters)) if emitters.near is None else np.asarray(emitters.near, dtype=np.float64)
    colour = np.asarray(emitters.colour, dtype=np.float64)
    brightest = colour.max(axis=1)
    return np.column_stack([
        np.any(facing != 0.0, axis=1), emitters.position, facing, colour / brightest[:, None],
        brightest * np.asarray(emitters.intensity, dtype=np.float64), near ** 2, -2.0 * near, np.ones(len(emitters)),
        emitters.reaches(), (2.0 * np.asarray(emitters.source, dtype=np.float64)) ** 2,
    ]).astype(np.float64)


def nodes_of(table: np.ndarray, sources: Sequence[Any] = ()) -> list[Any]:
    """The light nodes of the rows of a :func:`light_table`, in world coordinates; ``sources`` names the shape each row
    is the light of.

    A light casts a shadow, and the shape it is the light of is left out of its shadow map (``_shadow_ignores``): the
    light sits inside it.
    """
    nodes: list[Any] = []
    for at, row in enumerate(table):
        node: Any
        if row[0]:
            node = light_module.SpotLight()
            node.direction = tuple(float(v) for v in row[4:7])
            node.cutOffAngle = PANEL_CUTOFF
            node.beamWidth = 0.0
            # Lit by the cosine to the way the panel faces (shaderpass.configure_light_from_node), not the cone's
            # squared ramp.
            node._facing = True
        else:
            node = light_module.PointLight()
        node.location = tuple(float(v) for v in row[1:4])
        node.color = tuple(float(v) for v in row[7:10])
        node.intensity = float(row[10])
        node.attenuation = tuple(float(v) for v in row[11:14])
        node.radius = float(row[14])
        node.shadows = True
        node._shadow_ignores = frozenset((sources[at],)) if at < len(sources) else frozenset()
        # Glass lets the light through, as the rays of the Vulkan pass pass through it.
        node._shadow_through_glass = True
        # The least the attenuation divides by (shaderpass._attenuation_floor): the square of twice the source's radius.
        node._attenuation_floor = float(row[15])
        # The source's radius, which softens the light's shadow (shaderpass_shadow.bind_cube_slot).
        node._source_radius = 0.5 * math.sqrt(max(float(row[15]), 0.0))
        node._shadow_standoff = SHADOW_STANDOFF * node._source_radius if row[0] else 0.0
        nodes.append(node)
    return nodes


def sourced_table(parts: Sequence[Glowing], worlds: np.ndarray, threshold: float,
                  budget: int = 0) -> tuple[np.ndarray, list[Any]]:
    """The :func:`light_table` of `parts` placed by `worlds`, the most intense light first, and the shape each row is
    the light of.

    The most intense lights come first in the scene's list of lights, so they are the ones the shadow maps go to where
    there are more lights than maps.

    A long shape is lit by several lights along it. With a ``budget`` of shadow maps, it is split only as far as leaves
    every light a map; where even whole shapes are more than the maps, the splitting is as with no budget.
    """
    def split(max_parts: int) -> list[np.ndarray]:
        return [light_table(parts_emitters([part], worlds[at:at + 1], threshold, max_parts))
                for at, part in enumerate(parts)]

    tables = split(emitterlights.MAX_PARTS)
    if budget > 0 and sum(map(len, tables)) > budget:
        for max_parts in range(emitterlights.MAX_PARTS - 1, 0, -1):
            coarser = split(max_parts)
            if sum(map(len, coarser)) <= budget:
                tables = coarser
                break
    sources = [part.path[-1] for part, rows in zip(parts, tables, strict=True) for _ in range(len(rows))]
    if not tables:
        return np.zeros((0, len(COLUMNS))), []
    table = np.concatenate(tables)
    order = np.argsort(-table[:, 10], kind='stable')
    return table[order], [sources[at] for at in order]


def light_nodes(emitters: Optional[emitterlights.Emitters]) -> list[Any]:
    """`emitters` as light nodes in world coordinates: a spot light for each that faces one way and a point light for
    each other.
    """
    return nodes_of(light_table(emitters))


class GlowLights:
    """The light nodes of a scene's glowing shapes, under :attr:`group`, made again when a shape that glows moves or
    when what they are made from may have changed."""

    def __init__(self) -> None:
        #: The group the pass walks beside the scene; its children are the lights.
        self.group = Group()
        self._key: Optional[Hashable] = None
        self._parts: list[Glowing] = []
        self._worlds = np.zeros((0, 4, 4))
        self._table = np.zeros((0, len(COLUMNS)))
        self._budget = 0

    def update(self, paths: Sequence[Any], threshold: float, key: Hashable, budget: int = 0) -> bool:
        """Have :attr:`group` hold the lights of the shapes at the ends of `paths` at `threshold`, within a `budget` of
        shadow maps (:func:`sourced_table`); whether they changed.

        `key` changes whenever a shape's geometry or material, or the set of paths, may have changed; while it and the
        threshold are as they were, the shapes that glow are kept and only their world matrices are read again, so a
        frame's cost grows with the shapes that glow and not with the scene.
        """
        made = (key, float(threshold))
        if made != self._key:
            self._key = made
            self._parts = glowing_parts(paths, threshold)
            self._worlds = worlds_of(self._parts)
        else:
            worlds = worlds_of(self._parts)
            if np.array_equal(worlds, self._worlds) and budget == self._budget:
                return False
            self._worlds = worlds
        self._budget = budget
        table, sources = sourced_table(self._parts, self._worlds, threshold, budget)
        if np.array_equal(table, self._table):
            return False
        self._table = table
        self.group.children = nodes_of(table, sources)
        return True

    def keep(self, key: Hashable, threshold: float) -> None:
        """Count the lights as made for `key` at `threshold`: what the walk of :attr:`group` itself changed is no reason
        to make them again.
        """
        self._key = (key, float(threshold))

    def clear(self) -> bool:
        """Hold no lights; whether there were any."""
        self._key = None
        self._parts = []
        self._worlds = np.zeros((0, 4, 4))
        self._table = np.zeros((0, len(COLUMNS)))
        had = bool(self.group.children)
        if had:
            self.group.children = []
        return had
