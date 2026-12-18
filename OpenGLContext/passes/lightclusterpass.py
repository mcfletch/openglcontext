"""The render pass's side of a scene with more lights than the shader has slots

Where a scene has more than :data:`~OpenGLContext.render.blocks.MAX_LIGHTS`
lights and the pass's program can read them, :class:`ClusteredLightsMixin` has
the lit shaders compiled with ``CLUSTERED_LIGHTS``, builds the grid of
:mod:`~OpenGLContext.passes.lightclusters` over the point and spot lights,
uploads it as a texel buffer on :data:`LIGHT_CLUSTER_UNIT` and says in the
``ClusterBlock`` where it is. Which lights take the slots instead is
:mod:`~OpenGLContext.passes.lightchoice`'s answer.

A light is read from its node when one of its fields is set or its transform
moves, and the grid is built again only where a light's position or reach
changed. A field's array edited in place, with nothing assigned, is not seen.
"""
from __future__ import annotations

import logging
import operator
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Optional, cast

import numpy as np

from OpenGLContext.passes import frameblocks, lightchoice, lightclusters, lightscope, shapestate
from OpenGLContext.passes.disposal import let_go
from OpenGLContext.passes.lightchoice import GROUP_SHIFT, MAX_SHADED_LIGHTS, LightValues
from OpenGLContext.passes.lighttable import LightSet, LightTable, shading_lights
from OpenGLContext.passes.pathanswers import PathAnswers
from OpenGLContext.render import blocks, resources
from OpenGLContext.render.device import BufferHint, BufferUsage, TextureFormat, TextureKind
from OpenGLContext.scenegraph import light as light_module
from vrml.vrml97 import nodetypes

__all__ = ['LIGHT_CLUSTER_UNIT', 'ClusteredLightsMixin', 'ListedLights', 'SlotLights', 'read_light',
           'shading_lights']

log = logging.getLogger(__name__)

#: The texture unit the lit programs read the listed lights from.
LIGHT_CLUSTER_UNIT = 41

#: The lights zones name, where there are no zones.
_NOTHING_CONTROLLED: Mapping[Any, Any] = MappingProxyType({})


class _Recorder:
    """Stands where a shader program stands for ``configure_light_from_node``, and keeps the light"""

    values: LightValues

    def set_light(self, index: int, light_type: str = 'directional',
                  color: Sequence[float] = (1.0, 1.0, 1.0),
                  position: Sequence[float] = (0.0, 0.0, 0.0, 1.0),
                  direction: Sequence[float] = (0.0, 0.0, -1.0),
                  attenuation: Sequence[float] = (1.0, 0.0, 0.0), intensity: float = 1.0,
                  beam_width: float = 1.57, cutoff_angle: float = 0.785,
                  light_range: float = 0.0, light_radius: float = 0.0,
                  attenuation_floor: float = 1.0, ambient_intensity: float = 0.0,
                  program: Optional[int] = None) -> None:
        self.values = LightValues(
            kind=frameblocks.LIGHT_TYPES.get(light_type, lightchoice.OFF),
            position=_three(position), direction=_three(direction), color=_three(color),
            intensity=float(intensity), attenuation=_three(attenuation),
            attenuation_floor=float(attenuation_floor), light_range=float(light_range),
            radius=float(light_radius), beam_width=float(beam_width),
            cutoff_angle=float(cutoff_angle), ambient_intensity=float(ambient_intensity))


def _three(value: Sequence[float]) -> tuple[float, float, float]:
    return float(value[0]), float(value[1]), float(value[2])


def read_light(node: Any, matrix: Any) -> LightValues:
    """The light `node` placed by the world `matrix`, as the shader shades it, in world units"""
    from OpenGLContext.passes.shaderpass import configure_light_from_node
    recorder = _Recorder()
    configure_light_from_node(cast(Any, recorder), 0, node, np.asarray(matrix, dtype='d'))
    return recorder.values


class _Reading:
    """A light's values, and what they were read from

    Stale once a field of the node is set, which the node's watch says
    (:func:`~OpenGLContext.passes.shapestate.watch`).
    """

    __slots__ = ('__weakref__', 'matrix', 'range', 'stale', 'values')

    values: LightValues

    def __init__(self) -> None:
        self.matrix: Any = None
        self.range: Any = None
        self.stale = True

    def clear(self, signal: Any = None, sender: Any = None) -> None:
        self.stale = True

    def of(self, path: Any) -> LightValues:
        """The values of the light at `path`, read again where something they come from changed"""
        node = path[-1]
        matrix = path.transformMatrix()
        # A glTF animation writes a light's range as a plain attribute.
        reach = getattr(node, '_gltf_range', None)
        if self.stale or matrix is not self.matrix or reach != self.range:
            self.stale = False
            self.matrix, self.range = matrix, reach
            self.values = read_light(node, matrix)
        return self.values


class ListedLights:
    """The grid and the texel buffer of a frame's listed lights, kept while they hold"""

    def __init__(self) -> None:
        self.grid: Optional[lightclusters.LightGrid] = None
        self.packed: Optional[lightclusters.PackedLights] = None
        self._made: Optional[tuple[tuple[LightValues, ...], tuple[int, ...], float]] = None
        self._places: Optional[tuple[np.ndarray, np.ndarray]] = None
        self._buffer: Optional[resources.BufferObject] = None
        self._texture: Optional[resources.TextureObject] = None
        self._room = 0

    def update(self, lights: tuple[LightValues, ...], groups: tuple[int, ...], view_scale: float,
               before: Any) -> None:
        """Have the buffer hold `lights`, each in its group, for a view of `view_scale`

        `before` is called ahead of a write to the buffer, which draws held
        for the old contents are made before.
        """
        made = (lights, groups, view_scale)
        if made == self._made:
            return
        positions = np.array([light.position for light in lights], dtype=np.float64).reshape(-1, 3)
        reaches = np.array([light.reach(view_scale) for light in lights], dtype=np.float64)
        places = self._places
        if (self.grid is None or places is None or not np.array_equal(places[0], positions)
                or not np.array_equal(places[1], reaches)):
            self.grid = lightclusters.LightGrid.build(positions, reaches)
            self._places = (positions, reaches)
        self.packed = lightclusters.pack(
            self.grid, positions, reaches, lightchoice.records(lights, groups))
        before()
        self._upload(self.packed.texels)
        self._made = made

    def _upload(self, texels: np.ndarray) -> None:
        if self._buffer is None or texels.nbytes > self._room:
            self._free()
            self._room = max(texels.nbytes * 3 // 2, 4096) // 16 * 16
            self._buffer = resources.create_buffer(
                BufferUsage.TEXEL, self._room, hint=BufferHint.DYNAMIC)
            self._texture = resources.new_texture(TextureKind.TEXEL_BUFFER)
            self._texture.attach_buffer(self._buffer, TextureFormat.RGBA32_FLOAT)
        if texels.nbytes:
            self._buffer.write(texels)

    def bind(self) -> None:
        """Put the texels on :data:`LIGHT_CLUSTER_UNIT`"""
        if self._texture is not None:
            self._texture.bind(LIGHT_CLUSTER_UNIT)
            resources.select_texture_unit(0)

    def _free(self) -> None:
        texture, self._texture = self._texture, None
        buffer, self._buffer = self._buffer, None
        if texture is not None:
            texture.delete()
        if buffer is not None:
            buffer.delete()

    def release(self) -> None:
        """Delete the buffer and its texture, with their context current"""
        self._free()
        self._made = None


def _same(first: Sequence[Any], second: Sequence[Any]) -> bool:
    """Whether two sequences hold the same objects in the same order"""
    return len(first) == len(second) and all(map(operator.is_, first, second))


@dataclass(frozen=True, eq=False)
class _Listing:
    """What of a view's listing is the same from any camera, and what it was made from"""

    #: The paths of the lights that are on, the values read from each, and
    #: the paths of the lights with shadow maps.
    made_from: tuple[Sequence[Any], ...]
    #: The light limit, whether there is a headlight, and the lights zones name.
    settings: tuple[int, bool, Mapping[Any, Any]]
    #: The paths of the lights that take the first slots.
    fixed: list[Any]
    #: The paths of the listed lights, their values and their positions.
    listed: list[Any]
    lights: tuple[LightValues, ...]
    positions: np.ndarray
    #: How many slots are left for the listed lights nearest the camera.
    room: int
    #: Each listed light's group, and the light node standing for each group.
    groups: tuple[int, ...]
    group_nodes: tuple[Any, ...]
    scopes: lightscope.Scoped

    def holds(self, made_from: tuple[Sequence[Any], ...],
              settings: tuple[int, bool, Mapping[Any, Any]]) -> bool:
        """Whether this is still the listing of lights read as `made_from`, under `settings`"""
        return self.holds_settings(settings) and all(map(_same, made_from, self.made_from))

    def holds_settings(self, settings: tuple[int, bool, Mapping[Any, Any]]) -> bool:
        """Whether this was made under `settings`"""
        limit, headlight, controlled = settings
        return (limit == self.settings[0] and headlight == self.settings[1]
                and controlled is self.settings[2])


@dataclass(frozen=True)
class SlotLights:
    """What a view that lists its lights puts in the slots, and the scopes of the listed groups"""

    #: ``(node, path, eye-space matrix)`` for each slot, in slot order.
    lamps: list[tuple[Any, Any, Any]]
    headlight: bool
    scopes: lightscope.Scoped


class ClusteredLightsMixin:
    """The flat pass's lights, where there are more than the shader has slots for"""

    #: The light node standing for each group of listed lights, which a zone's
    #: mask is made for from bit GROUP_SHIFT up.
    lightGroups: Sequence[Any] = ()
    #: The paths of the lights in the slots, in slot order.
    boundPaths: Sequence[Any] = ()
    #: Whether the view being drawn reads lights listed by cell, so that its
    #: slots are not to be written over.
    listingLights = False

    _lightReadings: Optional[PathAnswers[_Reading]] = None
    _lightSets: Optional[LightTable] = None
    _listedLights: Optional[ListedLights] = None
    _listing: Optional[_Listing] = None
    #: The list of the lights that are on the listing was made for, which a light set answers as the
    #: same list while none of its lights changes.
    _listedFrom: Optional[Sequence[Any]] = None
    #: Set where the driver or the shader cannot list lights, once it is said.
    _listingRefused = False
    _groupsWarned = False

    def disposeResources(self) -> None:
        """Release the listed lights' buffer, and forget what was read of them"""
        let_go(self, '_listedLights')
        self._listing = self._lightReadings = None
        super().disposeResources()  # type: ignore[misc]  # the pass's chain of mixins ends in one

    def lightSet(self) -> LightSet:
        """The lights of the layer being drawn, the same set while none has been added, removed, edited or moved"""
        table = self._lightSets
        if table is None:
            table = self._lightSets = LightTable()
        host = cast(Any, self)
        return table.sync(host.layerPaths(nodetypes.Light), getattr(host, "_pathGeneration", None))

    def prepareLightClusters(self, shader: Any) -> None:
        """Have the lit programs read listed lights, where the scene has more than the slots

        Called before the frame's programs are compiled. They stay compiled
        that way while the pass has them.
        """
        ask = getattr(shader, 'set_clustered', None)
        if ask is None or shader.clustered or self._listingRefused:
            return
        host = cast(Any, self)
        if host.maxLights(MAX_SHADED_LIGHTS) <= blocks.MAX_LIGHTS:
            return
        count = len(shading_lights(host.paths.get(nodetypes.Light, ())))
        if count + bool(host.hasHeadlight(count)) <= blocks.MAX_LIGHTS:
            return
        if not shader.clusters_supported():
            self._refuseListing('the fragment stage has no texture unit left for them')
            return
        ask(True)
        if not shader.compile():
            ask(False)
            self._refuseListing('the shaders that read them did not compile')

    def _refuseListing(self, reason: str) -> None:
        self._listingRefused = True
        log.warning('This scene has more than %d lights and only the %d nearest the camera '
                    'light it: %s', blocks.MAX_LIGHTS, blocks.MAX_LIGHTS, reason)

    def listLights(self, shader: Any, matrix: Any) -> Optional[SlotLights]:
        """List the view's point and spot lights by cell, and say what goes in the slots

        None where the view's lights all go in slots. `matrix` is the view's.
        """
        self.lightGroups = ()
        self.listingLights = False
        if not getattr(shader, 'clustered', False):
            return None
        host = cast(Any, self)
        eligible = self.lightSet().shading
        limit = host.maxLights(MAX_SHADED_LIGHTS)
        headlight = bool(host.hasHeadlight(min(len(eligible), limit)))
        if limit <= blocks.MAX_LIGHTS or len(eligible) + headlight <= blocks.MAX_LIGHTS:
            frameblocks.set_no_clusters(before=shader.flushDraws)
            return None
        headlight = headlight and len(eligible) < limit
        listing = self._listingOf(eligible, limit, headlight)
        self.lightGroups = listing.group_nodes
        view = np.asarray(matrix, dtype='d')
        camera = np.linalg.pinv(view)[3, :3]
        near = lightchoice.nearest(
            np.linalg.norm(listing.positions - camera, axis=1), listing.room)
        slots = listing.fixed + [listing.listed[n] for n in near]
        self._commitListed(shader, view, listing.lights, listing.groups,
                           fixed=len(listing.fixed), headlight=len(slots) if headlight else -1)
        lamps = [(path[-1], path, np.dot(path.transformMatrix(), matrix)) for path in slots]
        self.listingLights = True
        return SlotLights(lamps, headlight, listing.scopes)

    def _listingOf(self, eligible: list[Any], limit: int, headlight: bool) -> _Listing:
        """The part of the listing that is the same from any camera

        Kept until a light is read again, a light comes or goes, the zones
        naming lights are placed again, or other lights have the shadow maps.
        """
        host = cast(Any, self)
        mapped = [binding.get('path') for binding in getattr(host, '_shadow_bindings', None) or ()]
        controlled = getattr(self, '_controlledLights', None) or _NOTHING_CONTROLLED
        settings = (limit, headlight, controlled)
        held = self._listing
        # The light set's list is the same list while no light changed, which no light need be asked.
        if (held is not None and self._listedFrom is eligible and held.holds_settings(settings)
                and _same(mapped, held.made_from[2])):
            return held
        values = [self._lightValues(path) for path in eligible]
        made_from = (eligible, values, mapped)
        if held is not None and held.holds(made_from, settings):
            # The same lights read from another set: the next frame finds this listing by the list it is given.
            self._listedFrom = eligible
            return held

        directional = [isinstance(path[-1], light_module.DirectionalLight) for path in eligible]
        shadowed = [any(path is each for each in mapped) for path in eligible]
        chosen = lightchoice.kept(directional, shadowed, limit - headlight)
        plan = lightchoice.plan_slots([directional[n] for n in chosen],
                                      [shadowed[n] for n in chosen],
                                      blocks.MAX_LIGHTS - headlight)
        listed = [chosen[n] for n in plan.listed if values[chosen[n]].kind != lightchoice.OFF]
        paths = [eligible[n] for n in listed]
        lights = tuple(values[n] for n in listed)
        groups = self._groupLights(paths, controlled)
        scopes: lightscope.Scoped = ()
        for number, n in enumerate(groups.first):
            scopes += lightscope.scoped_lights([paths[n]], first=GROUP_SHIFT + number)
        self._listedFrom = eligible
        held = self._listing = _Listing(
            made_from, settings,
            fixed=[eligible[chosen[n]] for n in plan.fixed],
            listed=paths, lights=lights, room=plan.room,
            positions=np.array([light.position for light in lights], dtype='d').reshape(-1, 3),
            groups=groups.of, group_nodes=tuple(paths[n][-1] for n in groups.first),
            scopes=scopes)
        return held

    def _lightValues(self, path: Any) -> LightValues:
        readings = self._lightReadings
        if readings is None:
            readings = self._lightReadings = PathAnswers()
        found = readings.get(path)
        if found is None:
            found = _Reading()
            shapestate.watch(cast(Any, found), path[-1])
            readings.set(path, found)
        return found.of(path)

    def _groupLights(self, paths: Sequence[Any],
                     controlled: Mapping[Any, Any]) -> lightchoice.Groups:
        """Group the lights at `paths` by the zones that name each and the group each is scoped to"""
        groups = lightchoice.group_lights(
            (frozenset(controlled.get(path[-1], ())),
             None if lightscope.is_global(path[-1]) else tuple(map(id, path[:-1])))
            for path in paths)
        if groups.overflowed and not self._groupsWarned:
            self._groupsWarned = True
            log.warning('The lights are switched by zones and scopes in more than %d different '
                        'ways; those past that are switched as the last is',
                        lightchoice.MAX_GROUPS)
        return groups

    def _commitListed(self, shader: Any, view: np.ndarray, lights: tuple[LightValues, ...],
                      groups: tuple[int, ...], fixed: int, headlight: int) -> None:
        """Upload `lights` and say in the ClusterBlock where the view's draws find them"""
        # The length of a world unit in eye space, as _eye_radius measures it.
        scale = round(float(np.linalg.norm(view[:3, :3], axis=1).max()), 6)
        held = self._listedLights
        if held is None:
            held = self._listedLights = ListedLights()
        held.update(lights, groups, scale, shader.flushDraws)
        held.bind()
        grid, packed = held.grid, held.packed
        assert grid is not None and packed is not None  # update made them
        shift = np.identity(4)
        shift[3, :3] = grid.origin
        eye_from_grid = shift @ view
        frameblocks.set_clusters(
            np.linalg.pinv(eye_from_grid), eye_from_grid, grid.low, grid.high, grid.bits,
            (0, packed.everywhere, packed.headers, packed.lists), 1.0 / grid.cell, scale,
            slots=fixed, everywhere=len(grid.everywhere), headlight=headlight,
            before=shader.flushDraws)

    def shadowCandidates(self) -> Sequence[Any]:
        """The paths of the lights the frame's shadow maps are given to, in the order they are given

        Where the lights are listed by cell, every light of the scene,
        directional ones first. Otherwise the lights the view binds.
        """
        host = cast(Any, self)
        shader = host.shader_program
        if getattr(shader, 'clustered', False):
            limit = host.maxLights(MAX_SHADED_LIGHTS)
            if limit > blocks.MAX_LIGHTS:
                lights = self.lightSet()
                candidates: Sequence[Any] = lights.derived(('shadow candidates', limit), lambda: sorted(
                    lights.shading,
                    key=lambda path: not isinstance(path[-1], light_module.DirectionalLight))[:limit])
                return candidates
        lamps = host.sceneLamps(host.getModelView(), host.maxLights(shader.MAX_LIGHTS))
        return [path for _node, path, _matrix in lamps]
