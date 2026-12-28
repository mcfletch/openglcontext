"""What the rays of a device pass's frames meet: the ray scene of a ``vulkan`` context, made from a frame's plan.

A :class:`RayScene` keeps what stays from frame to frame: the device's
:class:`~OpenGLContext.passes.device.rayrecords.FrameRays`, the key of the placements that stand still, the posed
figures, the columns of the shapes that moved and the shapes under ``RayProxy`` nodes. :meth:`RayScene.update` gives the
rays of a frame what they meet, from its plan and the :class:`RayInputs` the pass reads for it.
"""

from __future__ import annotations

import dataclasses
import functools
import itertools
import operator
import struct
from collections.abc import Callable, Hashable, Iterable, Iterator, Sequence
from typing import Any, Optional, cast

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.passes.device import rayfigures, rayrecords, framescene, jointpalette, statetable, staticstore
from OpenGLContext.passes.device.framedraws import Draw, Planned, Static, placed_worlds, tail_glows, emits
from OpenGLContext.render.device import Device, Texture
from OpenGLContext.scenegraph import rayproxy

#: Whether an entry of the static store is in the ray scene, asked of each entry of a frame in C.
_IN_RAYS = operator.attrgetter('static.rays')


@dataclasses.dataclass(frozen=True)
class RayInputs:
    """What the pass reads of a frame for its ray scene."""

    device: Device
    store: staticstore.StaticStore
    states: statetable.StateTable
    #: The emission from which a surface is made into a light (``lights.emissive``); it casts no shadow of those lights.
    threshold: float
    #: The identities of the plan's entries that a predicate is true of, under a name
    #: (:meth:`~OpenGLContext.passes.device.storedstage.DeviceStored.stored_token`).
    stored_token: Callable[[str, Callable[[Any], Any]], tuple[int, ...]]
    #: The entries of the store that moved lately, in the order of their columns.
    moving: Sequence[staticstore.Entry]
    #: The figures of the store posed in the ray scene; none where the frame's figures are in the maps.
    figures: list[staticstore.Entry]
    #: The device's joint palette, asked for where there are figures to pose.
    palette: Callable[[], jointpalette.SkinPalette]
    #: Whether the scene is loading, and whether the frame is one that is read back.
    loading: bool
    unbounded: bool
    request_redraw: Callable[[], Any]


class RayScene:
    """What the rays of a pass's frames meet, kept from frame to frame on one device."""

    def __init__(self) -> None:
        #: None until a frame traces rays.
        self.made: Optional[rayrecords.FrameRays] = None
        self._proxy_shapes = rayproxy.ProxyShapes()
        #: What poses the store's figures in the ray scene.
        self._figures: Optional[rayfigures.FigureRays] = None
        #: Whether the material of each ``Mapping`` block seen lets light through.
        self._through: dict[bytes, bool] = {}
        #: The columns of the shapes that moved, by what they were made from.
        self._moving_slots: Optional[tuple[tuple, np.ndarray]] = None
        #: The key of the fixed placements that are not shapes of the store, by what they are.
        self._others: Optional[tuple[tuple, _OthersKey]] = None

    def frame_rays(self, device: Device, white: Texture) -> rayrecords.FrameRays:
        """What the rays of a frame meet, made at the first call; ``white`` is the texture of an untextured hit."""
        if self.made is None:
            alpha = renderoptions.ray_alpha_mode()
            self.made = rayrecords.FrameRays(device, white=white, alpha_tests=alpha != 'off',
                                             alpha_thinned=alpha in ('thinned', 'coarse'),
                                             joined=renderoptions.env_flag_once('OPENGLCONTEXT_RAY_JOIN', True))
        return self.made

    @property
    def pending(self) -> int:
        """How many ray structures and placements are still to be made."""
        return 0 if self.made is None else self.made.scene.pending + self.made.waiting

    @property
    def figures_failed(self) -> bool:
        """Whether posing the figures failed, which leaves them to the shadow maps."""
        return self._figures is not None and self._figures.failed

    def update(self, rays: rayrecords.FrameRays, main: Planned, inputs: RayInputs) -> bool:
        """Give ``rays`` what the frame of the main view ``main`` meets; True where structures or placements are still
        to be made.

        The casters that are not posed or waved by their vertex stage are placed for the rays of shadows
        (:func:`rays_meet`), and where the frame's reflections or occlusion are traced, the opaque surfaces for those,
        with the material each is drawn with where reflections show it.
        """
        threshold = inputs.threshold
        single: Iterable[rayrecords.Caster] = (
            (draw.mesh, world, _caster_material(draw), emits(draw) and tail_glows(draw.tail, threshold))
            for draw in main.loose_casters if rays_meet(draw) for world in placed_worlds(draw))
        stored = main.stored
        materials = bool(main.traced_reflections or main.traced_gi or main.water_draws)
        # The shapes that moved lately are placed from columns whose places the frame writes, the others by the token's
        # frames: a move changes no token. Layer nodes that cast (instanced tree meshes) stand in the ray scene as proxy
        # meshes, placed once for as long as their near set is the same, and the shapes under RayProxy nodes for as long
        # as each is drawn the same at the same place.
        proxies = [found for drawer, path in main.proxy_casters if (found := drawer.ray_proxies(path)) is not None]
        stand_ins = main.ray_proxies
        # The fixed placements are in parts: each shape of the store by itself, so that a tile that arrives or leaves is
        # the work of its own shapes.
        others = (_ProxyPlaces(stand_ins), materials, *proxies)
        if self._others is None or self._others[0] != others:
            self._others = (others, _OthersKey())
        fixed = rayrecords.Fixed.in_parts(
            (inputs.store.generation, inputs.stored_token('rays', _IN_RAYS), threshold, *others),
            functools.partial(_ray_parts, stored, proxies, stand_ins, materials, self._others[1], threshold))
        # Shapes drawn as one instanced batch are held apart, as columns of their places.
        batched = ((batch.mesh, world, None, bool(glows)) for batch in main.crowd_casters if batch.skin is None
                   for world, glows in zip(batch.worlds, batch.glows(threshold), strict=True))
        seen: Optional[Iterable[tuple[Any, np.ndarray, Optional[rayrecords.HitMaterial]]]] = None
        if materials:
            seen = _reflected(main, inputs.states, stored=False)
        elif main.traced_occlusion:
            seen = ((mesh, world, None) for mesh, world, material in _reflected(main, inputs.states, stored=False)
                    if not material.glass)
        figures, posed = self._posed(rays, inputs)
        refit = ((), ()) if posed is None else (posed.refitted, posed.rebuilt)
        rays.loading(inputs.loading, unbounded=inputs.unbounded)
        rays.update(itertools.chain(single, batched), seen, fixed,
                    self._moved(inputs, materials, seen is not None, figures, posed), refit)
        behind = bool(rays.scene.pending or rays.waiting)
        if behind:
            inputs.request_redraw()
        return behind

    def _posed(self, rays: rayrecords.FrameRays,
               inputs: RayInputs) -> tuple[list[staticstore.Entry], Optional[rayfigures.Posed]]:
        """The figures of ``inputs`` posed for the frame and their posed geometries; none where there are none, or
        posing them failed.
        """
        figures = inputs.figures
        if not figures:
            return [], None
        if self._figures is None or self._figures.scene is not rays.scene:
            self._figures = rayfigures.FigureRays(inputs.device, rays.scene)
        posed = self._figures.pose(figures, inputs.palette())
        if posed is None:
            inputs.request_redraw()
            return [], None
        return figures, posed

    def _moved(self, inputs: RayInputs, materials: bool, shown: bool, figures: Sequence[staticstore.Entry],
               posed: Optional[rayfigures.Posed]) -> Optional[rayrecords.Moved]:
        """The shapes of the static store that moved lately, as the ray scene places them: each one's mesh and material
        are the same while the set of them is, and its place is a row of the store's column.

        ``materials`` says that reflections show each with its material, ``shown`` that rays that are not shadows meet
        them at all.  The ``figures`` follow them, each a caster of its geometry of ``posed``.  A shape that glows casts
        no shadow of the lights of glowing shapes.
        """
        threshold = inputs.threshold
        moving = [entry for entry in inputs.moving if entry.static.rays]
        if not moving and posed is None:
            return None
        store = inputs.store
        geometries = () if posed is None else tuple(posed.geometries)
        token = (store.generation, tuple(map(id, moving)), tuple(map(id, figures)), geometries, materials, shown,
                 threshold)  # noqa: OGC131 the plan holds the entries
        held = self._moving_slots
        if held is None or held[0] != token:
            held = self._moving_slots = (token, staticstore.columns_of([*moving, *figures]))
        slots = held[1]

        def entries() -> list[rayrecords.MovedEntry]:
            found = []
            for entry in moving:
                static = entry.static
                if entry.seen is None and (static.cutout or (shown and materials)):
                    entry.seen = rayrecords.HitMaterial(static.tail, static.mapping, static.resources,
                                                        glass=static.glass)
                found.extend(
                    [
                        rayrecords.MovedEntry(
                            static.mesh,
                            bool(static.casts),
                            entry.seen if static.cutout else None,
                            entry.seen if materials else None,
                            glows=not static.through and tail_glows(static.tail, threshold),
                            seen=not static.through or bool(static.glass and materials),
                        )
                    ]
                    * len(entry.columns)
                )
            for entry, geometry in zip(figures, geometries, strict=True):
                static = entry.static
                if entry.seen is None and static.cutout:
                    entry.seen = rayrecords.HitMaterial(static.tail, static.mapping, static.resources,
                                                        glass=static.glass)
                found.append(rayrecords.MovedEntry(static.mesh, True, entry.seen if static.cutout else None, None,
                                                   posed=geometry))
            return found

        return rayrecords.Moved(token, entries, lambda: store.worlds_at(slots))

    def translucent(self, stored_token: Callable[[str, Callable[[Any], Any]], tuple[int, ...]],
                    draws: Iterable[Draw]) -> bool:
        """Whether a surface of a frame has diffuse transmission, which the shadow mask then traces the light's side of.

        ``stored_token`` looks at what the static store holds when its shapes change; ``draws`` are looked at each call.
        """
        stored = stored_token('through', lambda entry: self._lets_light_through(entry.static.mapping))
        return bool(stored) or any(self._lets_light_through(draw.mapping) for draw in draws)

    def _lets_light_through(self, mapping: Optional[bytes]) -> bool:
        """Whether the material of the ``Mapping`` block ``mapping`` has diffuse transmission, kept for the next time it
        is asked.
        """
        if mapping is None:
            return False
        known = self._through.get(mapping)
        if known is None:
            known = self._through[mapping] = rayrecords.transmission_word(mapping) != 0
        return known

    def proxy_statics(
        self, walked: Any, static_of: Callable[[Any], Optional[Static]]
    ) -> list[tuple[Static, np.ndarray]]:
        """The shapes under the walk's ``RayProxy`` nodes that are triangle meshes, each with what it is drawn with
        (``static_of``) and its place in the world.
        """
        found = []
        for shape, shape_path in self._proxy_shapes.of(walked.ray_proxies):
            static = static_of(shape)
            if static is not None and static.kind == 'mesh' and static.skin is None and static.wave is None:
                # The path's cached matrix, the same array until a transform above the shape is set.
                found.append((static, shape_path.transformMatrix()))
        return found


def rays_meet(draw: Draw) -> bool:
    """Whether rays meet the caster ``draw``: triangles where its arrays put them, not posed or waved by their vertex
    stage, of a shape that is in the ray scene.
    """
    return draw.kind == 'mesh' and draw.skin is None and not draw.waved and draw.rays


class _ProxyPlaces:
    """The ray proxies of a frame as part of the token of its fixed placements: equal where each is drawn with the same
    materials at the same matrix.
    """

    __slots__ = ('placed',)
    __hash__ = None  # type: ignore[assignment]  # compared as part of a token, never a key

    def __init__(self, proxies: Sequence[tuple[Static, np.ndarray]]) -> None:
        self.placed = tuple(part for static, world in proxies
                            for part in (static, static.tail, static.mapping, static.resources, world))

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, _ProxyPlaces)
            and len(other.placed) == len(self.placed)
            and all(map(operator.is_, other.placed, self.placed))
        )


class _OthersKey:
    """The key of the part of a frame's fixed ray placements that is not a shape of the static store: its ray proxies
    and the proxies of layer nodes.
    """

    __slots__ = ()


def _ray_parts(stored: Sequence[staticstore.Entry], proxies: Sequence[Any],
               stand_ins: Sequence[tuple[Static, np.ndarray]], materials: bool,
               others: _OthersKey, threshold: float = 0.0) -> rayrecords.FixedParts:
    """The fixed placements of a frame's ray scene as parts: each shape of the store that stands still, keyed by its
    entry, the entry's :attr:`~OpenGLContext.passes.device.staticstore.Entry.serial` and ``threshold``, and the ray
    proxies of layer nodes (``proxies``) and of ``RayProxy`` nodes (``stand_ins``) as one part keyed by ``others``.
     Reflections show the stand-ins with their materials where ``materials``.  A shape of the store that glows at
    ``threshold`` (``lights.emissive``) is a caster that does not shadow the lights of glowing shapes."""
    keys: list[Hashable] = [(entry, entry.serial, threshold) for entry in stored if entry.static.rays
                            and not entry.dynamic]
    keys.append(others)

    def casters(key: Hashable) -> Iterable[rayrecords.Caster]:
        if key is others:
            return itertools.chain((item for found in proxies for item in found.items()),
                                   ((static.mesh, world, None) for static, world in stand_ins if static.casts))
        entry = cast(tuple, key)[0]
        return _stored_casts(entry, threshold) if entry.static.casts else ()

    def seen(key: Hashable) -> Iterable[rayrecords.Shown]:
        if key is others:
            return itertools.chain((item for found in proxies for item in found.items()),
                                   _proxy_placements(stand_ins, materials))
        entry = cast(tuple, key)[0]
        if entry.static.through and not (entry.static.glass and materials):
            return ()
        if entry.seen is None:
            entry.seen = rayrecords.HitMaterial(entry.static.tail, entry.static.mapping, entry.static.resources,
                                                glass=entry.static.glass)
        return tuple((entry.static.mesh, world, entry.seen) for world in entry.worlds())

    return rayrecords.FixedParts(keys, casters, seen)


def _proxy_placements(proxies: Sequence[tuple[Static, np.ndarray]],
                      materials: bool) -> Iterator[tuple[Any, np.ndarray, Optional[rayrecords.HitMaterial]]]:
    """What reflections show of the ray proxies, each with its material where ``materials``, or what occlusion alone
    meets.
    """
    for static, world in proxies:
        yield static.mesh, world, rayrecords.HitMaterial(static.tail, static.mapping,
                                                         static.resources) if materials else None


def _caster_material(draw: Draw) -> Optional[rayrecords.HitMaterial]:
    """The material of the caster ``draw`` where it is alpha-masked, for the alpha test of the rays that meet it; None
    where it is opaque.
    """
    if draw.resources is None or len(draw.tail) < 64 or struct.unpack_from('f', draw.tail, 60)[0] <= 0.0:
        return None
    return rayrecords.HitMaterial(draw.tail, draw.mapping, draw.resources)


def _stored_casts(entry: staticstore.Entry,
                  threshold: float = 0.0) -> Sequence[tuple[Any, np.ndarray, Optional[rayrecords.HitMaterial], bool]]:
    """``(mesh, world, material, glows)`` of a shape of the static store that casts, for each place it is drawn at: the
    material where it is alpha-masked, and whether it glows at ``threshold`` (:func:`tail_glows`)."""
    glows = not entry.static.through and tail_glows(entry.static.tail, threshold)
    if entry.static.cutout and entry.seen is None:
        entry.seen = rayrecords.HitMaterial(entry.static.tail, entry.static.mapping, entry.static.resources,
                                            glass=entry.static.glass)
    material = entry.seen if entry.static.cutout else None
    return [(entry.static.mesh, world, material, glows) for world in entry.worlds()]


def traced_figure(entry: staticstore.Entry) -> bool:
    """Whether the figure ``entry`` of the static store is posed in the ray scene of a frame whose figures are there: a
    skinned mesh of triangles (:func:`~OpenGLContext.passes.device.rayfigures.rest_of`) that casts and is in the ray
    scene."""
    static = entry.static
    return bool(entry.posed and static.casts and static.posed_rays and rayfigures.rest_of(static) is not None)


def _stored_seen(plan: Planned) -> Iterable[tuple[Any, np.ndarray, rayrecords.HitMaterial]]:
    """What rays that are not shadows meet of the shapes the static store holds in the view ``plan``, each with its
    material: the opaque ones and the glass.
    """
    for entry in plan.stored:
        if not entry.static.rays or (entry.static.through and not entry.static.glass):
            continue
        if entry.seen is None:
            entry.seen = rayrecords.HitMaterial(entry.static.tail, entry.static.mapping, entry.static.resources,
                                                glass=entry.static.glass)
        for world in entry.worlds():
            yield entry.static.mesh, world, entry.seen


def _reflected(plan: Planned, states: statetable.StateTable,
               stored: bool = True) -> Iterable[tuple[Any, np.ndarray, rayrecords.HitMaterial]]:
    """What reflections of the view ``plan`` show, and the glass light is followed through
    (:data:`~OpenGLContext.passes.device.rayrecords.GLASS`): each opaque or glass triangle mesh that is not posed or
    waved by its vertex stage, placed, with its material.

    The shapes the static store holds are left out where ``stored`` is false."""
    for draw in plan.draws_of_shapes:
        if (
            draw.kind != 'mesh'
            or draw.blended
            or draw.skin is not None
            or draw.waved
            or draw.world is None
            or not draw.rays
        ):
            continue
        material = rayrecords.HitMaterial(draw.tail, draw.mapping, draw.resources, states.zone_of(draw.tail),
                                          glass=draw.glass)
        for world in placed_worlds(draw):
            yield draw.mesh, world, material
    if stored:
        yield from _stored_seen(plan)
    for draw in plan.crowd_draws:
        if draw.skin is not None:
            continue
        assert draw.ray_worlds is not None
        # Each figure's record is its two matrices and then its material.
        tail = framescene.OBJECT_BYTES - 2 * 64
        for number, world in enumerate(draw.ray_worlds):
            at = number * framescene.OBJECT_BYTES + 2 * 64
            yield draw.mesh, world, rayrecords.HitMaterial(draw.instance_blocks[at:at + tail], draw.mapping,
                                                           draw.resources)
