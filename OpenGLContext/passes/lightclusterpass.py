"""The render pass's side of a scene with more lights than the shader has slots

Where a scene has more than :data:`~OpenGLContext.render.blocks.MAX_LIGHTS`
lights and the pass's program can read them, :class:`ClusteredLightsMixin` has
the lit shaders compiled with ``CLUSTERED_LIGHTS``, builds the grid of
:mod:`~OpenGLContext.passes.lightclusters` over the point and spot lights,
uploads it as a texel buffer on :data:`LIGHT_CLUSTER_UNIT` and says in the
``ClusterBlock`` where it is. Which lights take the slots instead is
:mod:`~OpenGLContext.passes.lightchoice`'s answer.

A light is read from its node when one of its fields is set or its transform
moves (:class:`~OpenGLContext.passes.lighttable.LightTable`), and only that
light's row of the listing is rewritten and uploaded; the grid is built again
only where a light's position or reach changed. A field's array edited in place,
with nothing assigned, is not seen.
"""
from __future__ import annotations

import logging
import operator
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Optional, cast

import numpy as np

from OpenGLContext.passes import frameblocks, lightchoice, lightclusters, lightscope
from OpenGLContext.passes.disposal import let_go
from OpenGLContext.passes.lightchoice import GROUP_SHIFT, MAX_SHADED_LIGHTS, LightRows, LightValues
from OpenGLContext.passes.lighttable import LightSet, LightTable, shading_lights
from OpenGLContext.render import blocks, resources
from OpenGLContext.passes.lightclusters import RECORD_TEXELS
from OpenGLContext.render.device import BufferHint, BufferUsage, TextureFormat, TextureKind
from OpenGLContext.scenegraph import light as light_module
from vrml.vrml97 import nodetypes

__all__ = ['LIGHT_CLUSTER_UNIT', 'ClusteredLightsMixin', 'ListedLights', 'SlotLights', 'read_light',
           'shading_lights']

log = logging.getLogger(__name__)

#: The texture unit the lit programs read the listed lights from.
LIGHT_CLUSTER_UNIT = 41

#: The most writes to the texel buffer a frame makes for the rows that changed, past which one write covers them.
_MOST_WRITES = 16

#: The bytes of an RGBA32F texel.
_TEXEL_BYTES = 16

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
                  facing: bool = False, program: Optional[int] = None) -> None:
        self.values = LightValues(
            kind=frameblocks.LIGHT_TYPES.get(light_type, lightchoice.OFF),
            position=_three(position), direction=_three(direction), color=_three(color),
            intensity=float(intensity), attenuation=_three(attenuation),
            attenuation_floor=float(attenuation_floor), light_range=float(light_range),
            radius=float(light_radius), beam_width=float(beam_width),
            cutoff_angle=float(cutoff_angle), ambient_intensity=float(ambient_intensity),
            facing=bool(facing))


def _three(value: Sequence[float]) -> tuple[float, float, float]:
    return float(value[0]), float(value[1]), float(value[2])


def read_light(node: Any, matrix: Any) -> LightValues:
    """The light `node` placed by the world `matrix`, as the shader shades it, in world units"""
    from OpenGLContext.passes.shaderpass import configure_light_from_node
    recorder = _Recorder()
    configure_light_from_node(cast(Any, recorder), 0, node, np.asarray(matrix, dtype='d'))
    return recorder.values


class ListedLights:
    """The grid and the texel buffer of a frame's listed lights, kept while they hold"""

    def __init__(self) -> None:
        self.grid: Optional[lightclusters.LightGrid] = None
        self.packed: Optional[lightclusters.PackedLights] = None
        self._made: Optional[tuple[LightRows, int, float]] = None
        self._placed: Optional[tuple[LightRows, int, float]] = None
        self._buffer: Optional[resources.BufferObject] = None
        self._texture: Optional[resources.TextureObject] = None
        self._room = 0

    def update(self, rows: LightRows, view_scale: float, before: Any) -> None:
        """Have the buffer hold `rows`, for a view of `view_scale`

        Where only the values of some lights changed, those lights' records are
        written into the texels and uploaded; the grid is built again where a
        light moved or its reach changed. `before` is called ahead of a write to the buffer, which
        draws held for the old contents are made before.
        """
        made = (rows, rows.version, view_scale)
        if made == self._made:
            return
        touched = rows.take_touched()
        placed = (rows, rows.place_version, view_scale)
        packed = self.packed
        if self.grid is None or packed is None or placed != self._placed:
            reaches = rows.reaches(view_scale)
            self.grid = lightclusters.LightGrid.build(rows.positions, reaches)
            self.packed = lightclusters.pack(self.grid, rows.positions, reaches, rows.records)
            self._placed = placed
            before()
            self._upload(self.packed.texels)
        elif touched.size:
            # The first texel of a record is the light's place, which has not changed.
            records = packed.texels[:len(rows) * RECORD_TEXELS].reshape(-1, RECORD_TEXELS, 4)
            records[touched, 1:] = rows.records[touched, 1:]
            before()
            self._upload_rows(packed.texels, touched)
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

    def _upload_rows(self, texels: np.ndarray, rows: np.ndarray) -> None:
        """Write the records of `rows` to the buffer: a write for each run of neighbouring rows, one for all where there
        are many runs
        """
        assert self._buffer is not None  # a buffer was made with the texels these rows are of
        runs = np.split(rows, np.flatnonzero(np.diff(rows) > 1) + 1)
        if len(runs) > _MOST_WRITES:
            runs = [rows[[0, -1]]]
        for run in runs:
            first, last = int(run[0]) * RECORD_TEXELS, (int(run[-1]) + 1) * RECORD_TEXELS
            self._buffer.write(texels[first:last], offset=first * _TEXEL_BYTES)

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
        self._made = self._placed = None


def _inverse(matrix: np.ndarray) -> np.ndarray:
    """The inverse of a view or grid matrix; the pseudo-inverse of one that has none (a view scaled to nothing)"""
    try:
        return np.linalg.inv(matrix)
    except np.linalg.LinAlgError:
        return np.linalg.pinv(matrix)


def _same(first: Sequence[Any], second: Sequence[Any]) -> bool:
    """Whether two sequences hold the same objects in the same order"""
    return len(first) == len(second) and all(map(operator.is_, first, second))


@dataclass(eq=False)
class _Listing:
    """What of a view's listing is the same from any camera, and what it was made from"""

    #: The paths of the lights that are on, and the paths of the lights with shadow maps.
    made_from: tuple[Sequence[Any], ...]
    #: The light limit, whether there is a headlight, and the lights zones name.
    settings: tuple[int, bool, Mapping[Any, Any]]
    #: The paths of the lights that take the first slots.
    fixed: list[Any]
    #: The paths of the listed lights and their values as arrays.
    listed: list[Any]
    rows: LightRows
    #: How many slots are left for the listed lights nearest the camera.
    room: int
    #: Each listed light's group, and the light node standing for each group.
    groups: tuple[int, ...]
    group_nodes: tuple[Any, ...]
    scopes: lightscope.Scoped
    #: The light set the rows were read from and its revision, where each listed light is in the
    #: set's paths (row by row, and by path), and the lights that were chosen to be listed but shade nothing.
    lightset: LightSet
    revision: int
    pis: list[int]
    row_of: dict[int, int]
    shading_nothing: frozenset[int]
    #: Where the camera was when a scene with more lights than the limit had its lights chosen for it,
    #: and how far it may move before they are chosen again; None where every light was kept.
    camera: Optional[np.ndarray] = None
    hold: float = 0.0

    def holds_settings(self, settings: tuple[int, bool, Mapping[Any, Any]]) -> bool:
        """Whether this was made under `settings`"""
        limit, headlight, controlled = settings
        return (limit == self.settings[0] and headlight == self.settings[1]
                and controlled is self.settings[2])

    def holds_view(self, camera: Optional[np.ndarray]) -> bool:
        """Whether the lights chosen for the camera it was made for are those for `camera`"""
        if self.camera is None or camera is None:
            return True
        return bool(np.linalg.norm(camera - self.camera) <= self.hold)

    def holds_lights(self, lightset: LightSet) -> bool:
        """Whether every listed light is read in `lightset` as it is listed"""
        values = lightset.values
        return all(map(operator.is_, map(values.__getitem__, self.pis), self.rows.lights))

    def catch_up(self, lightset: LightSet) -> bool:
        """Rewrite the rows of the lights `lightset` has read again since, False where that cannot be done

        It cannot where the set does not know what changed, or a light that shaded nothing now does.
        """
        if self.revision == lightset.revision:
            return True
        changed = lightset.changes_since(self.revision)
        if changed is None:
            return False
        values = lightset.values
        rows = []
        for n in changed:
            row = self.row_of.get(n)
            if row is not None:
                rows.append(row)
            elif n in self.shading_nothing and values[n].kind != lightchoice.OFF:
                return False
        if rows:
            self.rows.rewrite(rows, [values[n] for n in map(self.pis.__getitem__, rows)])
        self.revision = lightset.revision
        return True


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

    _lightSets: Optional[LightTable] = None
    _listedLights: Optional[ListedLights] = None
    _listing: Optional[_Listing] = None
    #: Set where the driver or the shader cannot list lights, once it is said.
    _listingRefused = False
    _groupsWarned = False

    def disposeResources(self) -> None:
        """Release the listed lights' buffer, and forget what was read of them"""
        let_go(self, '_listedLights')
        self._listing = None
        super().disposeResources()  # type: ignore[misc]  # the pass's chain of mixins ends in one

    def lightSet(self) -> LightSet:
        """The lights of the layer being drawn, the same set while none has been added, removed, edited or moved"""
        table = self._lightSets
        if table is None:
            table = self._lightSets = LightTable(read_light)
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
        count = len(self.lightSet().shading)
        # The headlight is one more light at most, so a scene with a slot to spare is asked nothing else.
        if count < blocks.MAX_LIGHTS or count + bool(host.hasHeadlight(count)) <= blocks.MAX_LIGHTS:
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
        lightset = self.lightSet()
        eligible = lightset.shading
        limit = host.maxLights(MAX_SHADED_LIGHTS)
        headlight = bool(host.hasHeadlight(min(len(eligible), limit)))
        if limit <= blocks.MAX_LIGHTS or len(eligible) + headlight <= blocks.MAX_LIGHTS:
            frameblocks.set_no_clusters(before=shader.flushDraws)
            return None
        headlight = headlight and len(eligible) < limit
        view = np.asarray(matrix, dtype='d')
        camera = _inverse(view)[3, :3]
        listing = self._listingOf(lightset, limit, headlight, camera)
        self.lightGroups = listing.group_nodes
        near = lightchoice.nearest(
            np.linalg.norm(listing.rows.positions - camera, axis=1), listing.room)
        slots = listing.fixed + [listing.listed[n] for n in near]
        self._commitListed(shader, view, listing.rows,
                           fixed=len(listing.fixed), headlight=len(slots) if headlight else -1)
        lamps = [(path[-1], path, np.dot(path.transformMatrix(), matrix)) for path in slots]
        self.listingLights = True
        return SlotLights(lamps, headlight, listing.scopes)

    def _listingOf(self, lightset: LightSet, limit: int, headlight: bool,
                   camera: Optional[np.ndarray] = None) -> _Listing:
        """The part of the listing that is the same from any camera

        Kept until a light comes or goes, the zones naming lights are placed again, or other
        lights have the shadow maps. A light read again has its row rewritten. Where there are
        more lights than `limit`, the lights kept are the most important to `camera` (the
        strongest for their distance) and are chosen again once the camera has moved a quarter of
        the way to the nearest light left out.
        """
        host = cast(Any, self)
        eligible = lightset.shading
        mapped = [binding.get('path') for binding in getattr(host, 'shadowBindings', ())]
        planner = getattr(self, 'zonePlanner', None)
        controlled = (
            planner.controlledLights if planner is not None and planner.controlledLights else _NOTHING_CONTROLLED
        )
        settings = (limit, headlight, controlled)
        held = self._listing
        if (held is not None and held.holds_settings(settings) and held.holds_view(camera)
                and _same(mapped, held.made_from[1])):
            if held.lightset is lightset:
                if held.catch_up(lightset):
                    return held
            elif _same(eligible, held.made_from[0]) and held.holds_lights(lightset):
                # The same lights read alike from another set: the next frame finds this listing by that set.
                held.lightset, held.revision = lightset, lightset.revision
                return held
        shading = lightset.shading_rows
        values = [lightset.values[n] for n in shading]
        directional = [isinstance(path[-1], light_module.DirectionalLight) for path in eligible]
        shadowed = [any(path is each for each in mapped) for path in eligible]
        shading_places = lightset.places[shading]
        strength = None
        if camera is not None and len(eligible) > limit - headlight:
            strength = lightchoice.importance(shading_places, lightset.strengths[shading], camera)
        chosen = lightchoice.kept(directional, shadowed, limit - headlight, strength)
        hold = 0.0
        if strength is not None:
            left_out = np.ones(len(eligible), dtype=bool)
            left_out[chosen] = False
            hold = 0.25 * float(np.linalg.norm(shading_places[left_out] - camera, axis=1).min())
        plan = lightchoice.plan_slots([directional[n] for n in chosen],
                                      [shadowed[n] for n in chosen],
                                      blocks.MAX_LIGHTS - headlight)
        listed = [chosen[n] for n in plan.listed if values[chosen[n]].kind != lightchoice.OFF]
        paths = [eligible[n] for n in listed]
        lights = [values[n] for n in listed]
        groups = self._groupLights(paths, controlled)
        scopes: lightscope.Scoped = ()
        for number, n in enumerate(groups.first):
            scopes += lightscope.scoped_lights([paths[n]], first=GROUP_SHIFT + number)
        pis = [int(shading[n]) for n in listed]
        held = self._listing = _Listing(
            (eligible, mapped), settings,
            fixed=[eligible[chosen[n]] for n in plan.fixed],
            listed=paths, rows=LightRows(lights, groups.of), room=plan.room,
            groups=groups.of, group_nodes=tuple(paths[n][-1] for n in groups.first),
            scopes=scopes, lightset=lightset, revision=lightset.revision, pis=pis,
            row_of={n: row for row, n in enumerate(pis)},
            shading_nothing=frozenset(int(shading[n]) for n in chosen if values[n].kind == lightchoice.OFF),
            camera=None if strength is None else np.array(camera, dtype=np.float64), hold=hold)
        return held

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

    def _commitListed(self, shader: Any, view: np.ndarray, rows: LightRows,
                      fixed: int, headlight: int) -> None:
        """Upload `rows` and say in the ClusterBlock where the view's draws find them"""
        # The length of a world unit in eye space, as _eye_radius measures it.
        scale = round(float(np.linalg.norm(view[:3, :3], axis=1).max()), 6)
        held = self._listedLights
        if held is None:
            held = self._listedLights = ListedLights()
        held.update(rows, scale, shader.flushDraws)
        held.bind()
        grid, packed = held.grid, held.packed
        assert grid is not None and packed is not None  # update made them
        shift = np.identity(4)
        shift[3, :3] = grid.origin
        eye_from_grid = shift @ view
        frameblocks.set_clusters(
            _inverse(eye_from_grid), eye_from_grid, grid.low, grid.high, grid.bits,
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
