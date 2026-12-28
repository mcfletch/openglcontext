"""The shadow maps of a device pass: which maps a frame has, what casts into each, the draws that fill them and the
depth arrays they are drawn into.

:class:`DeviceShadows` keeps what stays from frame to frame: what each map was last drawn from, the casters as columns
and the depth arrays.
"""

from __future__ import annotations

import itertools
import struct
import operator
import logging
from collections.abc import Callable
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext import frustum, renderoptions
from OpenGLContext.passes import lightscope, shadowmath, shapestate, shadowcascades
from OpenGLContext.passes.device import (
    rayshadows, framescene, shadowlayers, jointpalette, statetable, lighttiles, castercolumns,
)
from OpenGLContext.passes.device.framedraws import (CastFigures, CasterBatch, CasterRun, Draw, lets_through, Mesh, Planned,
    placed_worlds, world_of)
from OpenGLContext.passes.device.drawpipelines import (
    SHADOW_FORMAT)
from OpenGLContext.passes.device.rayscene import rays_meet
from OpenGLContext.passes.device.sharedstate import FrameState
from OpenGLContext.passes.device.viewvalues import TextMode
from OpenGLContext.passes.device.storedstage import DeviceStored
from OpenGLContext.passes.device.nodestage import DeviceNodes
from OpenGLContext.passes.device.skinstage import DeviceSkin
from OpenGLContext.scenegraph.skinstate import SKIN_STATE
from OpenGLContext.render.device import (
    Device, Texture, TextureUsage,
)
from OpenGLContext.passes.device import staticstore

log = logging.getLogger(__name__)


#: Read of each caster or entry of a frame in C.
_MESH = operator.attrgetter('mesh')
_WORLD = operator.attrgetter('world')
_CASTS = operator.attrgetter('static.casts')


#: The frames a shadow caster stands still before it is one of the steady columns again.
STILL_FRAMES = 30


class _PosedCasting:
    """The skinned entries among ``entries`` that cast, as the columns of the store and the slots of their meshes, with
    the box of each one's pose in its own space
    and the pose count it was made for (:meth:`DeviceShadows.stored_caster_arrays`)."""

    def __init__(self, entries: list[staticstore.Entry]) -> None:
        casting = [entry for entry in entries if entry.static.casts]
        self.entries = entries
        self.skins = [entry.static.skin for entry in casting]
        self.slots = np.fromiter((entry.slot for entry in casting), np.int64, len(casting))
        self.skin_slots = SKIN_STATE.slots(self.skins)
        self.versions = np.full(len(casting), -1, dtype=np.int64)
        self.local = np.zeros((len(casting), 8, 3))


class _LampFacts(NamedTuple):
    """What a frame works out of its lamps that their nodes' fields and the rows' slots decide: the slots that cast a
    ray of their own, the scoped
    lights by slot with the ancestors they light under, and the light node bound to each of the first slots."""

    key: tuple[int, int]
    dedicated: int
    scoped: tuple[tuple[int, Any], ...]
    slot_lights: tuple[Any, ...]
    #: The lights that cast a shadow and the side of the maps they ask for.
    casting: tuple[Any, ...]
    resolution: int
    #: The position in the lamps of each light that casts a shadow.
    casting_at: tuple[int, ...] = ()


class _FigureCasters(NamedTuple):
    """The shadow casters of the static store's posed figures as one set of columns (:meth:`DeviceShadows.figure_casters`).

    ``casters`` are the draws the columns were made from and ``stamp`` the palette stamp their first joints are of;
    ``versions`` are the
    ``skin_version`` of each figure's pose its box ``local`` (``(n, 8, 3)``, in its own space) was made for.
    """

    casters: list[Any]
    stamp: int
    columns: castercolumns.CasterColumns
    versions: np.ndarray
    local: np.ndarray


def _shadow_draw(caster: Draw, block: bytes) -> Draw:
    """``caster`` as a shadow map's pass draws it: its mesh, placed in the light's view.

    A skinned caster keeps the first joint of its range and a clipped one the index of its state, which are in the scope
    row of
    its own block, and is posed and clipped as it is drawn.
    """
    if caster.skin is not None or caster.clipped or caster.waved:
        block = block[:-12] + caster.tail[-12:]
    draw = Draw(caster.mesh, block, None, 'none', 'ccw', False, 0.0, kind='shadow')
    draw.token = caster.mesh.token
    draw.skin = caster.skin
    draw.clipped = caster.clipped
    draw.waved = caster.waved
    return draw


def _stream_shadow_draw(caster: 'Draw', model_view: np.ndarray) -> 'Draw':
    """``caster``, a draw of lines or points, as a shadow map's pass draws it: placed in the light's view.

    The block has the point size rows a point's quads are sized by, from the caster's own tail or from its
    ``square_tail``.
    """
    block = framescene.matrix_bytes(model_view) + bytes(64) + (caster.square_tail or caster.tail)
    draw = Draw(caster.mesh, block, None, 'none', 'ccw', False, 0.0, kind='shadow')
    draw.stream = caster.kind
    return draw


def _shadow_instances(mesh: Mesh, records: bytes, count: int, skin: Any = None) -> Draw:
    """A shadow map's one draw of ``count`` casters of ``mesh``, whose records (matrix in the light's view, first joint)
    are ``records``.

    ``skin`` is a geometry of the mesh where its casters are posed by the joint palette.
    """
    draw = Draw(mesh, b'', None, 'none', 'ccw', False, 0.0, kind='shadow')
    draw.token = mesh.token
    draw.instanced, draw.instances, draw.instance_blocks = True, count, records
    draw.skin = skin
    return draw


class DeviceShadows:
    """The shadows of a pass's frames, kept from frame to frame on one device."""

    def __init__(self, state: FrameState, store: staticstore.StaticStore, storing: DeviceStored, skin: DeviceSkin,
        layer_nodes: DeviceNodes,
                 lamp_table: framescene.LampTable, cascade_count: shadowcascades.CascadeCount,
                     forget_bindings: Callable[[], None]) -> None:
        self.state = state
        self._store = store
        self._storing = storing
        self._skin = skin
        self._layer_nodes = layer_nodes
        self._lamp_table = lamp_table
        #: The count of cascades the frame rate allows, which the pass keeps between devices.
        self._cascade_count = cascade_count
        #: Lets go the bind groups made with a texture that is made again.
        self._forget_bindings = forget_bindings
        self.memory = shadowlayers.ShadowMemory()
        #: The shadow maps' depth array, a one-texel one for a frame with none, and the ``Shadows`` block.
        self.maps: Optional[Texture] = None
        #: The meshes, worlds and columns of the shadow casters that stand still, what the columns were made under, and
        #: for each caster how many frames it has stood
        #: still (up to :data:`STILL_FRAMES`) and whether it is in the columns, whether it lets light through, and the
        #: bytes of its placements.
        self._steady_casters: Optional[tuple[tuple[bool, int], list[Any], list[Any], castercolumns.CasterColumns,
            np.ndarray, np.ndarray, list[bool],
                                             list[Optional[bytes]]]] = None
        #: The casters of the static store's figures as columns, with the casters and the palette stamp they were made
        #: from, and each figure's pose version and box.
        self._figure_casters: Optional[_FigureCasters] = None
        #: The store's casters a traced frame's maps hold, with the list of casters they were chosen from
        #: (:meth:`stored_map_casters`).
        self._stored_map_casters: Optional[tuple[list[Draw], bool, list[Draw]]] = None
        #: The figures of a plan among the entries of the store that cast, with the boxes of their poses
        #: (:meth:`stored_caster_arrays`).
        self._posed_casting: Optional[_PosedCasting] = None
        #: The store's casters split into figures and the rest, with the list they were split from
        #: (:meth:`cast_figures`).
        self._cast_figures: Optional[CastFigures] = None
        self._no_maps: Optional[Texture] = None
        #: The point lights' cube depth array, and a one-texel one for a frame with none.
        self.cubes: Optional[Texture] = None
        self._no_cubes: Optional[Texture] = None
        #: The depth arrays of the maps the probe captures read (:meth:`plan_capture_shadows`).
        self._capture_textures: dict[str, tuple[Optional[Texture], Optional[Texture]]] = {}
        self.facts: Optional[_LampFacts] = None
        self._lamp_objects: Optional[tuple[tuple[int, int], list[Any]]] = None
        #: What the static store's shapes cast, as arrays: the token of the set of entries it was made for, and the
        #: arrays.
        self._stored_arrays: Optional[tuple[Any, Optional[tuple[np.ndarray, np.ndarray]]]] = None
        #: The world points and box of each shadow caster, kept while the caster stays where it is
        #: (:class:`~OpenGLContext.passes.device.shadowlayers.CasterRows`).
        self._caster_rows = shadowlayers.CasterRows()

    def remember_shadows(self, planned: 'Planned') -> None:
        """Record what the shadow maps of the frame just submitted hold."""
        pending = planned.shadow_pending
        if pending is None:
            return
        lit_by, made_of, made, plan, block, blocks, keys, maps, cubes = pending
        memory = self.memory
        memory.shadowed()
        mapped = len(plan.layers)
        if plan.layers:
            memory.commit('maps', maps, keys[:mapped])
        if plan.faces:
            memory.commit('cubes', cubes, keys[mapped:])
        memory.last = shadowlayers.KeptShadows(lit_by, made_of, plan, block, blocks, keys)
        memory.casters = made

    def lamp_facts(self, lamps: list, slots: dict[int, int]) -> _LampFacts:
        """The facts of ``lamps`` that no camera moves (:class:`_LampFacts`), made again where the lamp table made its
        rows again or a light's field was set."""
        key = (self._lamp_table.epoch, shadowlayers.lights_generation())
        held = self.facts
        if held is not None and held.key == key:
            return held
        limit = lighttiles.SCOPED_LIGHTS
        slot_lights: list[Any] = [None] * limit
        for lamp, slot in slots.items():
            if slot < limit:
                slot_lights[slot] = lamps[lamp][0]
        scoped = tuple((slots[slot], ancestors) for slot, ancestors in lightscope.scoped_lights([path for _node, path,
            _matrix in lamps])
                       if slots.get(slot, limit) < limit)
        casting_at = tuple(at for at, (node, _path, _matrix) in enumerate(lamps) if getattr(node, 'shadows', True))
        casting = tuple(lamps[at][0] for at in casting_at)
        resolution = shadowmath.per_light_shadow_resolution(list(casting), shadowlayers.DEFAULT_RESOLUTION)
        held = self.facts = _LampFacts(key, rayshadows.casting_mask(lamps, slots), scoped, tuple(slot_lights),
            casting, resolution, casting_at)
        return held

    def plan_shadows(self, planned: 'Planned', context: Any, walked: Any, lamps: list,
                     projection: np.ndarray, model_view: np.ndarray, size: tuple[int, int]) -> None:
        """Work out the shadow maps of the frame and the draws that fill them; none where shadows are off.

        A map whose light, casters and size are those it was last drawn from is not drawn again
        (:class:`~OpenGLContext.passes.device.shadowlayers.ShadowMemory`),
        and a frame whose lights, casters, camera and settings are those of the frame before fits and culls nothing.
        """
        memory = self.memory
        if not renderoptions.option_flag(context, 'shadows'):
            memory.unshadowed()
            return
        planned.lamps = lamps
        planned.map_casters = planned.loose_casters + planned.stored_casters
        planned.map_crowd_casters = planned.crowd_casters
        stored_cast = planned.stored_casters
        loose_cast = planned.loose_casters
        if self.state.traced:
            # Surfaces trace the casters rays meet, and read maps of the rest; no layer node's draw samples a map.  The
            # shapes the
            # static store holds are triangles where their arrays put them, which rays meet unless they say they are not
            # in the ray scene.
            loose_cast = [draw for draw in planned.loose_casters if not rays_meet(draw) and not draw.proxied]
            stored_cast = self.stored_map_casters(planned.stored_casters, self.state.traced_figures)
            planned.map_casters = loose_cast + stored_cast
            planned.map_crowd_casters = [batch for batch in planned.crowd_casters if batch.skin is not None]
        planned.cast_figures = self.cast_figures(stored_cast)
        planned.cast_others = loose_cast + planned.cast_figures.others
        facts = self.facts
        assert facts is not None, 'the lamps are asked of before the shadows are planned'
        casting = facts.casting
        lamps_lit = shadowlayers.lamp_shadows(planned.lamp_lights)
        if not (casting or lamps_lit is not None) or not (planned.map_casters or planned.node_casters
            or planned.map_crowd_casters):
            memory.unshadowed()
            return
        resolution = facts.resolution
        cascades = self.shadow_cascades(context)
        soft = renderoptions.option_flag(context, 'shadowsSoft')
        distance = renderoptions.option_number(context, 'shadowDistance')
        reads = self.source_reads(context)
        settings = (resolution, cascades, soft, distance, self.state.instancing_enabled(),
            self.state.instance_minimum(), reads)
        lit_by = self.shadow_lamps(lamps, model_view, projection, settings)
        if lamps_lit is not None:
            lit_by.values.append((planned.lamp_base, lamps_lit.position.tobytes(), lamps_lit.facing.tobytes(),
                lamps_lit.source.tobytes(),
                                  lamps_lit.reach.tobytes(), lamps_lit.world.tobytes()))
        made_of = self.shadow_casters(planned)
        kept = memory.last
        unchanged = kept is not None and memory.casters is not None and made_of.same(kept.casters)
        if memory.reuse and kept is not None and unchanged and lit_by.same(kept.lamps):
            plan, planned.shadow_block, keys = kept.plan, kept.block, kept.keys
            planned.shadows = plan
            planned.layer_kept = [True] * len(keys)
            planned.layer_draws = [[] for _ in keys]
            planned.layer_blocks = list(kept.layer_blocks)
            planned.shadow_pending = (lit_by, made_of, memory.casters, plan, kept.block, kept.layer_blocks, keys,
                *self.shadow_textures(plan))
            return
        made = memory.casters if unchanged and memory.casters is not None else shadowlayers.CasterSet(made_of)
        boxes: list[list[np.ndarray]] = []

        def crowd_boxes() -> list[np.ndarray]:
            """The world boxes of the crowds' casters, made once and only where the maps are fitted or drawn."""
            if not boxes:
                boxes.append(framescene.world_corners_of([(each.local(), each.worlds)
                    for each in planned.map_crowd_casters]))
            return boxes[0]

        policy = shadowlayers.map_policy(traced=self.state.traced, node_casters=bool(planned.node_casters))
        self.make_caster_arrays(context, walked, planned, made, crowd_boxes, policy)
        def view_planes() -> Any:
            return frustum.Frustum.fromViewingMatrix(np.dot(model_view, projection).astype('f'), normalize=1).planes

        plan = shadowlayers.plan_shadows(
            lamps, (), model_view, projection, arrays=made.arrays, needed=made.arrays[1] if policy.reach_only
                and made.arrays is not None else None,
            previous=None if kept is None else kept.plan, candidates=facts.casting_at,
            resolution=resolution, cascades=settings[1], soft=soft, distance=distance, view_planes=view_planes)
        if lamps_lit is not None and made.arrays is not None:
            plan.source_reads = reads
            shadowlayers.plan_lamps(plan, lamps_lit, made.arrays[1], view_planes())
        if not plan.layers and not plan.faces:
            memory.unshadowed()
            return
        planned.shadows = plan
        planned.shadow_block = shadowlayers.pack_shadows(plan, model_view, lamp_index=planned.lamp_index)
        maps, cubes = self.shadow_textures(plan)
        steady = moving = None
        if policy.reach_only or not planned.node_casters:
            # The first set of columns is the casters that are one draw each of a mesh at a place; the others, and the
            # lines and points, are what moves.
            # A frame whose maps are all of the shapes in the columns (no layer node casts) keeps a map that sees none
            # of what moves.
            if made.drawn is shadowlayers._UNSET:
                made.drawn = self.shadow_casting(planned, crowd_boxes())
            steady, streams = made.drawn[1][0], made.drawn[2]
            moving = np.concatenate([*(each.boxes for each in made.drawn[1][1:]), streams])
        keys = shadowlayers.map_keys(plan, made, size, steady, moving)
        mapped = len(plan.layers)
        planned.layer_kept = memory.kept('maps', maps, keys[:mapped]) + memory.kept('cubes', cubes, keys[mapped:])
        self.shadow_layer_draws(planned, plan, crowd_boxes, made)
        planned.shadow_pending = (lit_by, made_of, made, plan, planned.shadow_block, planned.layer_blocks, keys, maps,
            cubes)

    def cast_figures(self, stored: list[Draw]) -> CastFigures:
        """``stored``, the draws of what the static store's shapes cast, split into the posed figures and the rest; kept
        while the list is the one a kept walk holds."""
        held = self._cast_figures
        if held is None or held.casters is not stored:
            held = self._cast_figures = CastFigures(stored)
        return held

    def stored_map_casters(self, casters: list[Draw], figures: bool) -> list[Draw]:
        """The casters of the static store, ``casters``, that rays do not meet and no proxy stands for: what a traced
        frame's maps hold of them.
        Where ``figures`` is true the figures posed in the ray scene (:attr:`Draw.posed_rays`) are met by rays as well.

        A caster's ``rays``, ``posed_rays`` and ``proxied`` are those of its entry, so the answer is kept while the list
        is the one a kept walk holds.
        """
        held = self._stored_map_casters
        if held is None or held[0] is not casters or held[1] != figures:
            held = self._stored_map_casters = (
                casters, figures, [draw for draw in casters if not draw.rays and not draw.proxied
                    and not (figures and draw.posed_rays)])
        return held[2]

    def stored_caster_arrays(self, plan: 'Planned') -> Optional[tuple[np.ndarray, np.ndarray]]:
        """The world points and boxes of what the shapes of the static store cast.

        The entries that stand still are made again only where the set of entries changes, the entries that moved lately
        each time.
        """
        stored = plan.stored
        token = (self._store.generation, self._storing.stored_token(plan, 'casts', _CASTS))
        held = self._stored_arrays
        if held is None or held[0] != token:
            records = [(None, None, entry.world, entry.static.volume, None, entry)
                       for entry in stored if not entry.dynamic and entry.static.casts
                           and entry.static.volume is not None]
            held = self._stored_arrays = (token, shadowlayers.caster_arrays(records, rows=self._caster_rows))
        plain = [entry for entry in self._storing.moving_entries(plan) if entry.static.casts
            and entry.static.volume is not None]
        # A figure casts from the box of its pose.
        entries = self._storing.posed_entries(plan)
        held_figures = self._posed_casting
        if held_figures is None or held_figures.entries is not entries:
            held_figures = self._posed_casting = _PosedCasting(entries)
        figures = None
        if len(held_figures.slots):
            versions = SKIN_STATE.versions[held_figures.skin_slots]
            stale = np.flatnonzero(versions != held_figures.versions)
            if len(stale):
                held_figures.local[stale] = np.asarray(self._skin.posed_boxes([held_figures.skins[row]
                    for row in stale.tolist()]))
                held_figures.versions[stale] = versions[stale]
            figures = shadowlayers.box_arrays([framescene.world_corners(held_figures.local,
                self._store.worlds_at(held_figures.slots))])
        return shadowlayers.join_arrays(held[1], shadowlayers.entry_arrays(plain) if plain else None, figures)

    def make_caster_arrays(self, context: Any, walked: Any, planned: 'Planned', made: shadowlayers.CasterSet,
                           crowd_boxes: Callable[[], list[np.ndarray]], policy: shadowlayers.MapPolicy) -> None:
        """Give ``made`` the world points and boxes the maps of ``planned`` are fitted to, where it has none."""
        if made.arrays is shadowlayers._UNSET:
            if policy.reach_only:
                # The maps hold these casters and no others, so they are what the maps are fitted to and what a light's
                # reach is tested against.
                if made.drawn is shadowlayers._UNSET:
                    made.drawn = self.shadow_casting(planned, crowd_boxes())
                made.arrays = shadowlayers.box_arrays([made.drawn[2], *(columns.boxes for columns in made.drawn[1])])
            else:
                known = planned.stored_by_shape
                loose = [each for each in walked.shapes if each[0] not in planned.crowd_shapes and each[0] not in known
                         and (each[0], id(each[1])) not in known]  # noqa: OGC131 the walk holds the path
                made.arrays = shadowlayers.join_arrays(
                    self.stored_caster_arrays(planned),
                    shadowlayers.caster_arrays(shadowlayers.caster_records([*loose, *planned.layer_casters],
                        TextMode(context)), crowd_boxes(),
                                               rows=self._caster_rows))

    def plan_capture_shadows(self, context: Any, walked: Any, planned: 'Planned', zones: list['Planned'],
        probes: list['Planned']) -> None:
        """The shadow maps the captures of the frame read, those of a zone's cube (``zones``) and of the light-probe
        grid
        (``probes``), and the draws that fill them.

        The view's cascades are fitted to the camera, and a cube capture looks every way from its point, so each of the
        two has
        maps of its own: cascades that are cubes about the middle of the points captured from, and a map for every light
        that casts, in view or not.  ``planned`` is the plan navigation drives, whose casters they are drawn from and
        whose
        ``layer_draws`` they are added to.
        """
        planned.capture_maps = []
        facts = self.facts
        if (facts is None or not (facts.casting or planned.lamp_lights is not None)
                or not renderoptions.option_flag(context, 'shadows')
                or not (planned.map_casters or planned.node_casters or planned.map_crowd_casters)):
            return
        for name, captures in (('zones', zones), ('probes', probes)):
            if captures:
                self.plan_capture_maps(context, walked, planned, facts, name, captures)

    def plan_capture_maps(self, context: Any, walked: Any, planned: 'Planned', facts: '_LampFacts', name: str,
        captures: list['Planned']) -> None:
        """The maps the ``captures`` of one kind (``name``) read (:meth:`plan_capture_shadows`)."""
        device = self.state.device
        assert device is not None
        boxes: list[list[np.ndarray]] = []

        def crowd_boxes() -> list[np.ndarray]:
            if not boxes:
                boxes.append(framescene.world_corners_of([(each.local(), each.worlds)
                    for each in planned.map_crowd_casters]))
            return boxes[0]

        made = (planned.shadow_pending[2] if planned.shadow_pending is not None
                else shadowlayers.CasterSet(self.shadow_casters(planned)))
        policy = shadowlayers.map_policy(traced=self.state.traced, node_casters=bool(planned.node_casters))
        self.make_caster_arrays(context, walked, planned, made, crowd_boxes, policy)
        centres = np.array([self.capture_centre(each) for each in captures], dtype=np.float64)
        middle = centres.mean(axis=0)
        plan = shadowlayers.plan_shadows(
            planned.lamps, (), np.identity(4), np.identity(4), arrays=made.arrays,
            needed=made.arrays[1] if policy.reach_only and made.arrays is not None else None,
                candidates=facts.casting_at,
            resolution=facts.resolution, cascades=self.shadow_cascades(context),
            soft=renderoptions.option_flag(context, 'shadowsSoft'),
            distance=renderoptions.option_number(context, 'shadowDistance'),
                around=(middle, float(np.linalg.norm(centres - middle, axis=1).max())))
        lamps_lit = shadowlayers.lamp_shadows(planned.lamp_lights)
        if lamps_lit is not None and made.arrays is not None:
            plan.source_reads = self.source_reads(context)
            shadowlayers.plan_lamps(plan, lamps_lit, made.arrays[1])
        if not plan.layers and not plan.faces:
            return
        held_maps, held_cubes = self._capture_textures.get(name, (None, None))
        if plan.layers:
            held_maps = self.depth_array(device, held_maps, plan.resolution, len(plan.layers))
        if plan.faces:
            held_cubes = self.depth_array(device, held_cubes, plan.cube_resolution, len(plan.faces), cube=True)
        self._capture_textures[name] = (held_maps, held_cubes)
        maps = held_maps if plan.layers and held_maps is not None else self.shadow_maps(device, None)
        cubes = held_cubes if plan.faces and held_cubes is not None else self.shadow_cubes(device, None)
        added = len(plan.layers) + len(plan.faces)
        blocks, draws, kept = planned.layer_blocks, planned.layer_draws, planned.layer_kept
        planned.layer_blocks, planned.layer_kept = [], [False] * added
        self.shadow_layer_draws(planned, plan, crowd_boxes, made)
        planned.capture_maps.append((len(draws), maps, len(plan.layers), cubes))
        planned.layer_blocks = [*blocks, *planned.layer_blocks]
        planned.layer_draws = [*draws, *planned.layer_draws]
        planned.layer_kept = [*(kept or [False] * len(draws)), *([False] * added)]
        for each in captures:
            each.reads_shadows, each.own_maps = True, (maps, cubes)
            each.shadow_block = shadowlayers.pack_shadows(plan, each.model_view, lamp_index=each.lamp_index)

    @staticmethod
    def capture_centre(plan: 'Planned') -> np.ndarray:
        """The point in the world a capture's plan looks from."""
        assert plan.model_view is not None
        return np.asarray(np.linalg.inv(np.asarray(plan.model_view, dtype=np.float64))[3, :3])

    @staticmethod
    def source_reads(context: Any) -> int:
        """The reads of a lamp's map across its source (``shadowing.sourceReads``)."""
        return renderoptions.option_integer(context, 'shadowing.sourceReads')

    def shadow_cascades(self, context: Any) -> int:
        """The cascades of a directional light this frame: the definition's ``shadowCascades`` where it names a count,
        else the frame rate's (:class:`~OpenGLContext.passes.shadowcascades.CascadeCount`).

        The frame rate may add a second cascade; the GL pass adds a third and a fourth where the device says it has the
        memory, which a WebGPU device does not say.
        """
        pinned = renderoptions.option_integer(context, 'shadowCascades', renderoptions.Drawing(device=True))
        if pinned:
            return max(1, min(pinned, shadowlayers.MAX_CASCADES))
        counter = getattr(context, 'frameCounter', None)
        return self._cascade_count.next(counter.recentFps() if counter is not None else 0.0,
            shadowlayers.DEFAULT_CASCADES)

    def shadow_textures(self, plan: shadowlayers.ShadowPlan) -> tuple[Texture, Texture]:
        """The depth array of the plan's maps and the one of its cubes, made where they are not there."""
        device = self.state.device
        assert device is not None
        return self.shadow_maps(device, plan), self.shadow_cubes(device, plan)

    def shadow_lamps(self, lamps: list, model_view: np.ndarray, projection: np.ndarray,
        settings: tuple) -> shadowlayers.MapInputs:
        """What the frame's shadow plan is made from besides its casters: the lamps, the camera that cascades are fitted
        to, and the settings.

        The lamps' nodes and the matrices of the places of those that cast are made again where the lamp table's rows or
        places were.
        """
        key = (self._lamp_table.epoch, self._lamp_table.placed_version)
        held = self._lamp_objects
        if held is not None and held[0] == key:
            objects = held[1]
        else:
            objects = []
            for node, path, _matrix in lamps:
                objects.append(node)
                if getattr(node, 'shadows', True):
                    shadowlayers.watch_light(node)
                    objects.append(path.transformMatrix())
            self._lamp_objects = (key, objects)
        return shadowlayers.MapInputs(objects, [shadowlayers.lights_generation(), settings, model_view.tobytes(),
            projection.tobytes()])

    def shadow_casters(self, planned: 'Planned') -> shadowlayers.MapInputs:
        """What the frame's shadows are cast from: each caster's mesh, world and pose, the crowds, and each layer node's
        own key."""
        objects: list[Any] = []
        values: list[Any] = [shapestate.generation(), self.state.instancing_enabled(), self.state.instance_minimum(),
            self.state.traced]
        dynamic = False
        split = planned.cast_figures
        assert split is not None, 'the maps are planned after the casters are split'
        if split.figures:
            # The store's figures by the world each one's column holds and the count of each pose.
            values += (self._skin.posed_stamp, self._store.worlds_at(split.slots).tobytes(),
                SKIN_STATE.versions[split.skin_slots].tobytes())
        for draw in planned.cast_others:
            objects += (draw.mesh, draw.world)
            if draw.skin is not None:
                objects.append(draw.skin)
                values.append(draw.skin.skin_version)
            if draw.clipped or draw.waved:
                dynamic = True
            if draw.placements is not None:
                values.append(np.asarray(draw.placements, dtype=np.float64).tobytes())
        for batch in planned.map_crowd_casters:
            objects.append(batch.mesh)
            values += (batch.worlds.tobytes(), None if batch.joints is None else batch.joints.tobytes(), batch.poses)
        for drawer, path in planned.node_casters:
            found = drawer.shadow_key(path)
            if found is None:
                dynamic = True
                continue
            objects.append(drawer)
            objects.extend(found[0])
            values.append(found[1])
        return shadowlayers.MapInputs(objects, values, dynamic)

    @staticmethod
    def shadow_layer_list(plan: shadowlayers.ShadowPlan) -> list[tuple[bool, shadowlayers.ShadowLayer, np.ndarray]]:
        """Each of the plan's maps, the layers of the depth array and then the faces of the cubes: whether it is a face,
        the layer, and its projection in WebGPU's clip space."""
        return [(faces, layer, framescene.cube_face_clip(layer.projection) if faces
            else framescene.device_clip(layer.projection))
                for faces, layers in ((False, plan.layers), (True, plan.faces)) for layer in layers]

    def shadow_layer_draws(self, planned: 'Planned', plan: shadowlayers.ShadowPlan,
        crowd_boxes: Callable[[], list[np.ndarray]],
                           made: shadowlayers.CasterSet) -> None:
        """The draws of each of the plan's maps that is to be drawn, and the block each map's draws read."""
        maps = self.shadow_layer_list(plan)
        # A map that holds no caster has no draws: it is the clear of its depth.
        kept = [holds or layer.empty for holds, (_faces, layer, _clip) in zip(planned.layer_kept, maps, strict=True)]
        for faces, _layer, clip in maps:
            planned.layer_blocks.append(framescene.pack_layer_frame(clip, plan.cube_resolution if faces
                else plan.resolution))
        planned.layer_draws = [[] for _ in maps]
        if all(kept):
            return
        if made.drawn is shadowlayers._UNSET:
            made.drawn = self.shadow_casting(planned, crowd_boxes())
        streams, column_sets, stream_boxes = made.drawn
        device = self.state.device
        stride = castercolumns.object_stride(device.uniform_alignment if device is not None else 1)
        left: dict[int, list[np.ndarray]] = {}
        for (faces, layer, clip), drawn, holds in zip(maps, planned.layer_draws, kept, strict=True):
            if holds:
                continue
            view = np.asarray(layer.view, dtype=np.float64)
            leave: Optional[list[np.ndarray]] = None
            if layer.home is not None:
                # A lamp's maps leave out the shape it was made from and every shape that lets light through; once for
                # its six faces.
                leave = left.get(layer.slot)
                if leave is None:
                    leave = left[layer.slot] = [columns.clear | columns.at_place(*layer.home, shadowlayers.SAME_PLACE)
                        for columns in column_sets]
            for number, columns in enumerate(column_sets):
                found = columns.seen(view, layer.projection, stride, None if leave is None else leave[number])
                if found is not None:
                    drawn.extend(_shadow_instances(mesh, records, count, skin) for mesh, skin, count,
                        records in found.batches)
                    if len(found.rows):
                        drawn.append(CasterRun(columns, found, stride))
            if streams:
                drawn += [_stream_shadow_draw(d, np.dot(world_of(d), view)) for d, seen in zip(
                    streams, shadowlayers.inside_frustum(stream_boxes, view, layer.projection)) if seen]
            for drawer, path in planned.node_casters:
                drawn += self._layer_nodes.node_shadow_draws(drawer, path, planned.node_frame, view, clip,
                    plan.cube_resolution if faces else plan.resolution)

    def shadow_casting(self, planned: 'Planned', crowd_boxes: list[np.ndarray]) -> tuple:
        """What the casters of a frame are drawn into every map from: the line and point casters, the casters drawn
        singly and at each placement and
        the instanced batches (mesh, worlds, first joints, boxes and the geometry that poses them) as columns
        (:class:`~OpenGLContext.passes.device.castercolumns.CasterColumns`), and the line and point casters' boxes."""
        # Lines and points cast too, as vertices drawn singly; triangles may be drawn instanced.
        assert planned.cast_figures is not None, 'the maps are planned after the casters are split'
        figures, cast_by_others = planned.cast_figures, planned.cast_others
        streams = [d for d in cast_by_others if d.kind != 'mesh']
        casters = [d for d in cast_by_others if d.kind == 'mesh']
        # A clipped caster reads its planes and a waved one its wave, so each is drawn alone.
        alone = [d for d in casters if d.clipped or d.waved]
        casters = [d for d in casters if not d.clipped and not d.waved]
        # What stands still, a mesh at a place or at each of its placements, is made into columns once for as long as
        # the same meshes are at the same places; the rest is made each frame.
        steady, moved = self.steady_casters([d for d in casters if d.skin is None])
        casters = [*(d for d in casters if d.skin is not None), *moved]
        groups: list[tuple[Any, list[Draw]]] = []
        if self.state.instancing_enabled():
            groups, casters = framescene.caster_groups(casters, self.state.instance_minimum())
        # A caster that draws alone is drawn at each of its placements, a skinned or clipped or waved shape of an
        # InstancedShape included.
        casters = [*casters, *alone]
        placed = [(each, world) for each in casters for world in placed_worlds(each)]
        # Each batch of instanced casters: its mesh, the worlds, first joints and world boxes of its instances, and a
        # geometry that poses it.
        batches: list[tuple[Mesh, np.ndarray, Optional[np.ndarray], np.ndarray, Any]] = []
        clear_batches: list[np.ndarray] = []
        for mesh, members in groups:
            each_worlds = [np.asarray(placed_worlds(d)).reshape(-1, 4, 4) for d in members]
            clear_batches.append(np.repeat([lets_through(d) for d in members], [len(each) for each in each_worlds]))
            worlds = np.concatenate(each_worlds)
            if members[0].skin is None:
                batches.append((mesh, worlds, None, framescene.world_corners(mesh.corners(), worlds), None))
                continue
            # Figures of one build are posed from ranges of their own: each instance carries its figure's first joint
            # and box.
            counts = [len(each) for each in each_worlds]
            batches.append((mesh, worlds, np.repeat([jointpalette.scope_joint(d.tail) for d in members], counts),
                            framescene.world_corners(np.repeat(self._skin.posed_boxes([d.skin for d in members]),
                                counts, axis=0), worlds),
                            members[0].skin))
        # A posed figure that is a crowd of one is a single caster: one draw of a map's set of them records it with the
        # others, where a batch is a draw of its own.
        lone: list[tuple[CasterBatch, np.ndarray]] = []
        for each, box in zip(planned.map_crowd_casters, crowd_boxes, strict=True):
            if each.skin is not None and each.joints is not None and len(each.worlds) == 1:
                lone.append((each, box[0]))
            else:
                batches.append((each.mesh, each.worlds, each.joints, box, each.skin))
                clear_batches.append(np.zeros(len(each.worlds), dtype=bool))
        single_worlds = np.asarray([world for _each, world in placed]).reshape(-1, 4, 4)
        single_boxes = framescene.world_corners(
            np.asarray([statetable.raised(d.mesh.corners(), d.reach) if d.reach else d.mesh.corners() if d.skin is None
                        else self._skin.posed_box(d.skin) for d, _world in placed]).reshape(-1, 8, 3), single_worlds)
        stream_boxes = framescene.world_corners(
            np.asarray([d.mesh.corners() for d in streams]).reshape(-1, 8, 3),
            np.asarray([world_of(d) for d in streams]).reshape(-1, 4, 4))
        # What a map draws of a caster is its mesh in the light's view, which a posed, clipped or waved one reads the
        # rest of its block from: the draws
        # that differ in nothing else are one template.
        templates: dict[tuple, Draw] = {}
        rows = []
        for (d, world), box in zip(placed, single_boxes, strict=True):
            key = (d.mesh, d.skin is not None, d.clipped, d.waved)
            template = templates.get(key)
            if template is None:
                template = templates[key] = _shadow_draw(d, b'')
            rows.append((template, key, world, box, d.tail if d.skin is not None or d.clipped or d.waved else b''))
        for each, box in lone:
            key = (each.mesh, True, False, False)
            assert each.joints is not None, 'a lone figure is made of a batch that has its first joint'
            tail = bytes(castercolumns.TAIL_BYTES - 4) + struct.pack('<f', float(each.joints[0]))
            template = templates.get(key)
            if template is None:
                posed = Draw(each.mesh, b'', None, 'none', 'ccw', False, 0.0, kind='mesh')
                posed.skin = each.skin
                template = templates[key] = _shadow_draw(posed, b'')
            rows.append((template, key, each.worlds[0], box, tail))
        others = castercolumns.CasterColumns.of(rows, batches)
        others.clear = np.concatenate([np.array([lets_through(d) for d, _world in placed] + [False] * len(lone),
            dtype=bool), *clear_batches])
        column_sets = [steady, others]
        if figures.figures:
            column_sets.append(self.figure_casters(figures))
        return streams, column_sets, stream_boxes

    def figure_casters(self, split: CastFigures) -> castercolumns.CasterColumns:
        """The casters of the static store's posed figures (``split.figures``) as columns: one template for each mesh,
        the first joint of each figure's range, its world and the box of
        its pose.

        The columns are made again where the figures or the palette's ranges change (:meth:`pose_stored` gives each
        caster its first joint then), and a frame
        writes their worlds and boxes into them in place, the worlds from the store's columns: the box of a figure in
        its own space is made again where its pose's ``skin_version`` changed.
        """
        held = self._figure_casters
        figures = split.figures
        if held is None or held.stamp != self._skin.posed_stamp or held.casters is not figures:
            templates: dict[Any, Draw] = {}
            rows = []
            for d in figures:
                key = (d.mesh, True, False, False)
                template = templates.get(key)
                if template is None:
                    template = templates[key] = _shadow_draw(d, b'')
                rows.append((template, key, world_of(d), np.zeros((8, 3)), d.tail))
            held = _FigureCasters(figures, self._skin.posed_stamp, castercolumns.CasterColumns.of(rows),
                np.full(len(figures), -1, dtype=np.int64),
                                  np.zeros((len(figures), 8, 3)))
        columns = held.columns
        columns.clear = np.array([lets_through(d) for d in figures], dtype=bool)
        worlds = self._store.worlds_at(split.slots)
        versions = SKIN_STATE.versions[split.skin_slots]
        stale = np.flatnonzero(versions != held.versions)
        if len(stale):
            held.local[stale] = jointpalette.posed_corners_of([figures[row].skin for row in stale.tolist()])
            held.versions[stale] = versions[stale]
        columns.worlds[:] = worlds
        columns.boxes[:] = framescene.world_corners(held.local, worlds)
        self._figure_casters = held
        return columns

    def steady_casters(self, plain: list[Draw]) -> tuple[castercolumns.CasterColumns, list[Draw]]:
        """The columns of those of the casters ``plain`` (a mesh at a place, or at each of its placements) that have
        stood still for :data:`STILL_FRAMES` frames, and the others.

        The columns are kept while the same meshes are at the same places and instancing is as it was.  A caster placed
        again has another world array (a path's matrix is the
        same object until it changes), and from then on is one of the casters answered second, made into columns with
        the frame's moving casters, until it has stood still
        for the frames again.  Placements are compared by what they hold, since the array of a shape's may be another
        each frame or be edited in place.  The columns are made again where a caster joins or leaves them, so a car that
        drives past does not make them again each frame.
        """
        settings = (self.state.instancing_enabled(), self.state.instance_minimum())
        meshes = list(map(_MESH, plain))
        worlds = list(map(_WORLD, plain))
        clear = list(map(lets_through, plain))
        spots = [None if d.placements is None else np.asarray(d.placements).tobytes() for d in plain]
        held = self._steady_casters
        count = len(plain)
        quiet = np.full(count, STILL_FRAMES, dtype=np.int32)
        if held is not None and held[0] == settings and len(held[1]) == count and all(map(operator.is_, held[1],
            meshes)) and held[6] == clear:
            moved = np.fromiter(map(operator.is_not, held[2], worlds), dtype=bool, count=count)
            if spots != held[7]:
                moved |= np.fromiter(map(operator.ne, held[7], spots), dtype=bool, count=count)
            quiet = np.minimum(np.where(moved, 0, held[4] + 1), STILL_FRAMES).astype(np.int32)
            still = quiet >= STILL_FRAMES
            if np.array_equal(still, held[5]):
                self._steady_casters = (settings, meshes, worlds, held[3], quiet, still, clear, spots)
                return held[3], list(itertools.compress(plain, ~still))
        still = quiet >= STILL_FRAMES
        made = self.steady_columns(list(itertools.compress(plain, still)), settings)
        self._steady_casters = (settings, meshes, worlds, made, quiet, still, clear, spots)
        return made, list(itertools.compress(plain, ~still))

    def steady_columns(self, steady: list[Draw], settings: tuple[bool, int]) -> castercolumns.CasterColumns:
        """The shadow columns of the casters ``steady``: those of a mesh that at least ``settings[1]`` share are batches
        where instancing is on, the rest one row each.

        A caster of placements is a row for each.
        """
        groups: list[tuple[Any, list[Draw]]] = []
        singles = steady
        if settings[0]:
            groups, singles = framescene.caster_groups(steady, settings[1])
        batches = []
        clear: list[bool] = []
        for mesh, members in groups:
            each_worlds = [np.asarray(placed_worlds(d)).reshape(-1, 4, 4) for d in members]
            stacked = np.concatenate(each_worlds)
            batches.append((mesh, stacked, None, framescene.world_corners(mesh.corners(), stacked), None))
            for d, worlds in zip(members, each_worlds, strict=True):
                clear.extend([lets_through(d)] * len(worlds))
        placed = [(d, world) for d in singles for world in placed_worlds(d)]
        boxes = framescene.world_corners(np.asarray([d.mesh.corners() for d, _world in placed]).reshape(-1, 8, 3),
                                         np.asarray([world for _d, world in placed]).reshape(-1, 4, 4))
        templates: dict[Any, Draw] = {}
        rows = []
        for (d, world), box in zip(placed, boxes, strict=True):
            template = templates.get(d.mesh)
            if template is None:
                template = templates[d.mesh] = _shadow_draw(d, b'')
            rows.append((template, (d.mesh, False, False, False), world, box, b''))
        columns = castercolumns.CasterColumns.of(rows, batches)
        columns.clear = np.array([*(lets_through(d) for d, _world in placed), *clear], dtype=bool)
        return columns

    def shadow_maps(self, device: Device, plan: Optional[shadowlayers.ShadowPlan]) -> Texture:
        """The depth array the frame's shadow maps are drawn into, or a one-texel one where it has none.

        An array holds the layers of the largest frame at its resolution, so a light that leaves the view and comes back
        does not make it
        again and every map with it.
        """
        usage = TextureUsage.RENDER | TextureUsage.SAMPLED
        if self.state.keeps_targets:
            usage |= TextureUsage.COPY_SRC
        if plan is None or not plan.layers:
            if self._no_maps is None:
                self._no_maps = device.create_texture(1, 1, SHADOW_FORMAT, usage, layers=1)
                self._forget_bindings()
            return self._no_maps
        held = self.maps
        if held is None or held.width != plan.resolution or held.layers < len(plan.layers):
            self.maps = device.create_texture(
                plan.resolution, plan.resolution, SHADOW_FORMAT, usage, layers=len(plan.layers))
            self._forget_bindings()
        assert self.maps is not None
        return self.maps

    def shadow_cubes(self, device: Device, plan: Optional[shadowlayers.ShadowPlan]) -> Texture:
        """The depth array of cubes the point lights' faces are drawn into, or a one-cube one where there are none; kept
        as :meth:`shadow_maps` keeps its array."""
        usage = TextureUsage.RENDER | TextureUsage.SAMPLED
        if plan is None or not plan.faces:
            if self._no_cubes is None:
                self._no_cubes = device.create_texture(
                    1, 1, SHADOW_FORMAT, usage, layers=shadowlayers.CUBE_FACES, cube=True)
                self._forget_bindings()
            return self._no_cubes
        held = self.cubes
        if held is None or held.width != plan.cube_resolution or held.layers < len(plan.faces):
            self.cubes = device.create_texture(
                plan.cube_resolution, plan.cube_resolution, SHADOW_FORMAT, usage, layers=len(plan.faces), cube=True)
            self._forget_bindings()
        assert self.cubes is not None
        return self.cubes

    def depth_array(self, device: Device, held: Optional[Texture], resolution: int, layers: int,
        cube: bool = False) -> Texture:
        """``held`` where it has ``layers`` layers of ``resolution``, else a new depth array that has."""
        if held is not None and held.width == resolution and held.layers >= layers:
            return held
        self._forget_bindings()
        return device.create_texture(resolution, resolution, SHADOW_FORMAT, TextureUsage.RENDER | TextureUsage.SAMPLED,
            layers=layers, cube=cube)
