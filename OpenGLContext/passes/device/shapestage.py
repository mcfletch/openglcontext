"""The draws of a view's shapes on a device pass: the walk of the shapes, each one's draw, and the instanced draws that
stand for many.

:class:`DeviceShapes` asks the other parts of the pass for what a shape is drawn with
(:mod:`~OpenGLContext.passes.device.shapestatics`),
whether the static store holds it (:mod:`~OpenGLContext.passes.device.storedstage`) and whether it is drawn with a crowd
(:mod:`~OpenGLContext.passes.device.crowddraws`), and shares what a frame spends making statics among its views.
"""

from __future__ import annotations

import time
import math
import sys
import functools
import operator
import logging
import collections
from typing import Any, Optional

import numpy as np

from OpenGLContext.passes import clipscope, levelchoice, localfog, shapestate
from OpenGLContext.passes.device import (
    materialextensions, framescene, jointpalette, statetable, framezones, mirroratlas, motionbuffers,
)
from OpenGLContext.passes.device import qualitypacer
from OpenGLContext.passes.device import framedraws, mirrorstage
from OpenGLContext.passes.device.framedraws import (BuildBudget, Draw, FrameBuild, LoadingPace, Mesh, Settled, Static,
    budget_of_a_frame, shared_shapes)
from OpenGLContext.passes.device.crowddraws import DeviceCrowds
from OpenGLContext.passes.device.sharedstate import FrameState
from OpenGLContext.passes.device.viewvalues import ShapeView, TextMode, ViewShapes, placed_at
from OpenGLContext.passes.device.storedstage import DeviceStored
from OpenGLContext.passes.device.nodestage import DeviceNodes
from OpenGLContext.passes.device.skinstage import DeviceSkin
from OpenGLContext.passes.device.texturestage import DeviceTextures, Map
from OpenGLContext.passes.device.shapestatics import STATIC_KEY, DeviceStatics
from OpenGLContext.passes.device import storedgridlight
from OpenGLContext.render.device import (
    Device,
)
from OpenGLContext.passes.device import textpages
from OpenGLContext.passes.device import staticstore, changewatch
from OpenGLContext.passes.renderstats import RenderStats
from OpenGLContext.scenegraph import texturemapping
from OpenGLContext.strictfailures import reraise_if_strict

log = logging.getLogger(__name__)


class DeviceShapes:
    """The shape draws of a pass, with what one view leaves for the next."""

    def __init__(self, state: FrameState, textures: DeviceTextures, statics: DeviceStatics, skin: DeviceSkin,
        layer_nodes: DeviceNodes,
                 storing: DeviceStored, crowds: DeviceCrowds, store: staticstore.StaticStore,
                     changes: changewatch.Changes,
                 grid_lights: storedgridlight.StoredGridLights, states: statetable.StateTable,
                     zones: framezones.FrameZones,
                 zone_states: statetable.StateTable, mirrors: mirrorstage.DeviceMirrors,
                     mirror_states: statetable.StateTable,
                 scene_walk: framescene.SceneWalk, levels: levelchoice.LevelChoice, stats: RenderStats) -> None:
        self.state = state
        self._textures = textures
        self._statics = statics
        self._skin = skin
        self._layer_nodes = layer_nodes
        self._storing = storing
        self._crowds = crowds
        self._store = store
        self._changes = changes
        self._grid_lights = grid_lights
        self._states = states
        self._zones = zones
        self._zone_states = zone_states
        self._mirrors = mirrors
        self._mirror_states = mirror_states
        self._scene_walk = scene_walk
        self._levels = levels
        self._stats = stats
        #: The atlas of drawn lines, and the quads of texts already laid out.
        self._pages: Optional[textpages.TextPages] = None
        self._layouts: 'collections.OrderedDict[tuple, list[tuple[int, Mesh]]]' = collections.OrderedDict()
        #: The LOD nodes at those paths, which a shape of one of their levels is drawn alone under until the store holds
        #: it.
        self.level_nodes: frozenset[Any] = frozenset()
        #: How many shapes the last frame left unbuilt, which the levels' warm-up waits on.
        self.unbuilt = 0
        #: What the views of the frame being planned have left to be made.
        self._building = FrameBuild()
        #: The shapes left out of a walk to be made in a later frame, counted over the life of the pass.
        self.deferred_shapes = 0
        self.held_worlds: list = []
        #: The threads that read ahead of the pass while its first frames load, and the time it spends on each.
        self._loading_pace = LoadingPace()
        #: The number of the last frame that made statics and what it may spend on them (:meth:`build_budget`).
        self._frame_budget: Optional[tuple[int, BuildBudget]] = None
        #: The number of the last frame whose ray scene left meshes for a later one.
        self.rays_behind: Optional[int] = None
        #: The frame the store was last told began, and the settled walk the last view's entries were found by.
        self._store_frame = -1
        #: The bitmap font's glyph quads of the frame, and the size of the part being planned.
        self._bitmap_text: Optional[textpages.BitmapText] = None
        #: The walk of the scene and the shapes it has at more than one path (:meth:`find_shared`).
        self._scene_shared: tuple[Optional[list], frozenset] = (None, frozenset())

    def new_frame(self) -> None:
        """Begin counting what the views of a frame leave to be made."""
        self._building = FrameBuild()

    def find_shared(self, shapes: list) -> None:
        """Note which shapes of ``shapes``, the frame's walk of the scene, are at more than one path; kept while the
        list is the same."""
        if self._scene_shared[0] is not shapes:
            self._scene_shared = (shapes, shared_shapes(shapes))

    def shape_draws(self, device: Device, shapes: list, view: ShapeView) -> ViewShapes:
        """The draws of every shape of ``view``.

        Each shape's transform is asked of its path, and every model-view and normal matrix is
        worked out for the frame together.  What a shape draws with is :class:`Static`'s.
        """
        entries = []
        worlds = []
        hidden, camera = view.hidden, view.camera
        made_of = ViewShapes(view)
        holding = self._storing.stores(device, view)
        self._storing.order_changed()
        if holding:
            self._storing.grid_changed(view.sources)
        drawn = self._crowds.crowds_from_columns(device, shapes, made_of)
        bounded = self._crowds.rows.bounded if drawn else True
        # Each shape of the frame is asked of the store: whether it holds an entry made for this place and for the
        # static the shape has now.
        stored, find, static_of = made_of.stored, self._store.find, self.state.context.cache.getData
        loading = self.state.loading
        budget = self.build_budget(loading)
        if loading:
            # Up to half of the slice goes to telling the workers what the shapes read, until all of them have been
            # asked.
            began = time.perf_counter()
            self._statics.read_ahead(shapes, budget.seconds / 2)
            budget.spent[0] += time.perf_counter() - began
        holds_some = len(self._store) > 0
        # The entries a frame's first view found are the entries of its other views (a mirror's): a shape is asked once
        # a frame.
        structure = self._scene_walk.generation
        started = self._changes.generation
        settled = None
        if holding:
            settled = next((each for each in self._storing.settled
                if each.holds(shapes, hidden, started, structure, drawn)), None)
        rest: list[tuple[Any, Any]] = []
        recording = holding
        #: The matrices of the shapes the store comes to hold in this walk.
        arrivals: list[Any] = []
        movers: list[staticstore.Entry] = []
        places: list[Any] = []
        if holding:
            if self._store_frame != self.state.frames:
                self._store_frame = self.state.frames
                self._store.begin_frame()
                self._store.rest(self.state.frames)
            # Shapes under a transform that was moved are placed where their paths put them now, which asks nothing of
            # the rest.
            self._storing.place_moved(self._changes.take_moved())
        made_of.stored_snapshot = settled
        kept = None
        first_view = self._storing.frame_entries is None or self._storing.frame_entries[0] != self.state.frames
        if holding and settled is None and first_view:
            # A frame that changed a few shapes (a LOD node's level) asks those and keeps the entries of the rest; its
            # other views (a mirror's) read the entries of its first.
            kept = next((found for each in self._storing.settled
                if (found := each.patched(shapes, hidden, started, drawn)) is not None), None)
        # The store holds a shape in one place, so a shape at several paths (a mesh two nodes name) is drawn from its
        # paths.
        # The paths are counted over the whole scene as well as this view's: a mirror or a face of a capture may see one
        # of them alone.
        shared = settled.shared if settled is not None else (shared_shapes(shapes)
            | self._scene_shared[1]) if holding else frozenset()
        if kept is not None and kept.shared != shared:
            # a shape has come to a second path, or is left at one: the whole walk finds the entries it has now
            kept = None
        asked: Optional[tuple[int, dict[Any, Any], list[Any]]]
        if settled is not None:
            stored.extend(settled.stored)
            asked = self._storing.frame_entries = (self.state.frames, settled.known, list(settled.worlds))
            bounded = bounded and settled.bounded
            walk: Any = settled.rest
        elif kept is not None:
            stored.extend(kept.stored)
            asked = self._storing.frame_entries = (self.state.frames, kept.known, kept.worlds)
            bounded = bounded and kept.bounded
            walk = [*kept.rest, *kept.walk]
        else:
            asked = self._storing.frame_entries
            if asked is None or asked[0] != self.state.frames or not holding:
                asked = self._storing.frame_entries = (self.state.frames, {}, [])
            walk = shapes
        known = asked[1]
        worlds = asked[2]
        for shape, path in walk:
            if drawn and shape in drawn:
                continue
            if hidden and any(node in hidden for node in path):
                worlds.append(path.transformMatrix())
                continue
            held_here = holding
            # A shape at several paths has an entry for each, named by the path's identity (the walk keeps its paths
            # while it is kept).
            at = path if shape in shared else None
            # The walk holds the path and the entry checks it.
            held_as: Any = shape if at is None else (shape, id(path))  # noqa: OGC131 the walk holds it
            if held_here:
                entry = known.get(held_as)
                if entry is not None:
                    stored.append(entry)
                    if not entry.static.bounded:
                        bounded = False
                    continue
            matrix = path.transformMatrix()
            worlds.append(matrix)
            if held_here:
                entry = find(shape, at)
                if entry is not None:
                    held = entry.static
                    if static_of(shape, STATIC_KEY) is held and entry.current():
                        if entry.matrix is not matrix:
                            # A path made again has a matrix of its own, so the path is looked at where the matrix is
                            # another.
                            if entry.path() is not path:
                                self._store.attach(entry, path)
                                self._changes.watch_path(path)
                            movers.append(entry)
                            places.append(matrix)
                        known[held_as] = entry
                        stored.append(entry)
                        if not held.bounded:
                            bounded = False
                        continue
            if recording:
                rest.append((shape, path))
            static = self._statics.static_for(device, shape, budget)
            if static is None:
                continue
            if static.placed:
                matrix = placed_at(matrix, shape.meshOrigin())
            if static.kind == 'node':
                if not self.draws_nothing(shape):
                    made_of.node_shapes.append((shape, path, shape.geometry))
                    bounded = bounded and self._statics.has_bounds(shape)
            elif static.kind != 'none' and not self.draws_nothing(shape):
                placements = None
                if held_here and self._statics.restless(shape):
                    if entry is not None:
                        # The kept walks of the other views hold the entry that is let go.
                        self._store.drop(shape)
                        self._changes.bump()
                elif held_here and self._storing.storable(static) and (
                        not hasattr(shape, 'instancePlacements')
                            or (placements := self._storing.still_placements(static, shape, matrix)) is not None):
                    if entry is None and holds_some and not loading and self.state.frames % framedraws.HOLD_EVERY:
                        if (static.skin is not None or static.through or placements is not None
                            or getattr(shape.geometry, 'static', None) is not True
                                or (self.level_nodes and any(node in self.level_nodes for node in path))):
                            # A level that came into view (a figure's, or any shape under a LOD node), a shape seen
                            # through, or a mesh the application has not
                            # declared static (an object of a game, where a streamed tile's meshes are declared) is
                            # drawn alone until the frame that holds it.
                            entries.append((shape, static, matrix, path))
                            bounded = bounded and static.bounded
                            continue
                        budget.deferred += 1
                        budget.unbuilt += 1
                        continue
                    assert static.mesh is not None and static.mesh.pooled is not None, 'storable() holds a pooled mesh'
                    lit = self._grid_lights.grid is not None and not statetable.carries_lightmap(shape)
                    bound = self._statics.run_resources(device, static)
                    key = (static.mesh.pooled.page, bound, static.mapping, static.extras, static.cull,
                           static.front_face, static.cutout, static.blended, static.glass, lit)
                    tail = None
                    if static.skin is not None:
                        base = self._skin.joint_base(static.skin)
                        if base is None:
                            # A figure not posed yet is drawn at rest, alone, until it is.
                            entries.append((shape, static, matrix, path))
                            bounded = bounded and static.bounded
                            continue
                        tail = jointpalette.joint_scope(static.tail if static.stored_tail is None
                            else static.stored_tail, base)
                    if entry is not None:
                        # An entry held anew changes what another view's kept walk made of it, which that count tells
                        # it.  A shape the store
                        # had none of changes nothing a kept walk holds: the walk has it among the shapes it asks again.
                        self._changes.bump()
                    static.held = True
                    entry = self._store.hold(shape, static, matrix, key, path, tail=tail,
                        posed=static.skin is not None, at=at, placements=placements)
                    if lit:
                        self._grid_lights.hold(entry, self._statics.bounds_of(shape), bound.tabled)
                    else:
                        self._grid_lights.leave(entry)
                    if static.skin is not None:
                        entry.pose_version = self._skin.pose_stamp(static.skin)
                    known[held_as] = entry
                    made_of.stored.append(entry)
                    self._store.watch(entry, static.waits() or placements is not None)
                    if recording:
                        rest.pop()
                    self._changes.watch_path(path)
                    self._changes.watch(node for node, _image in static.pictures)
                    arrivals.append(matrix)
                    bounded = bounded and static.bounded
                    continue
                entries.append((shape, static, matrix, path))
                bounded = bounded and static.bounded
                for node in static.generated:
                    if self._textures.generated_schedule().request(node, path):
                        self.state.request_redraw()
        self._store.move(movers, places, self.state.frames)
        if holding:
            self._skin.pose_stored()
            self._grid_lights.light()
        self._building.view(bool(shapes), budget)
        # The walk is kept with the shapes it left for a later frame among those it asks again, so the frames that make
        # a tile's shapes ask
        # for those and not for the whole scene.  A kept walk is made again where it came to hold more.
        if holding and self._changes.generation == started and (settled is None
            or len(made_of.stored) != len(settled.stored)):
            latest = Settled(list(shapes), frozenset(hidden), started, structure, list(made_of.stored), known, rest,
                              worlds if settled is None else [*settled.worlds, *arrivals], bounded,
                                  self._store.watching, drawn, shared)
            latest.age = 0 if settled is None else settled.age
            # A view with the same shapes hidden has its answer replaced, so that shapes it no longer walks are let go.
            self._storing.settled = [latest, *[each for each in self._storing.settled
                if each.hidden != latest.hidden][:1]]
        if view.request.capturing and any(entry.static.captured is not None for entry in made_of.stored):
            entries.extend(self._storing.solid_stored(made_of))
        # The scenegraph answers a path's transform from the matrix object it gave last, which
        # it holds weakly: keeping this frame's is what lets the next frame's ask hit.
        self.held_worlds = worlds
        made_of.bounded = bounded
        walk = settled if settled is not None and len(settled.stored) == len(made_of.stored) else None
        made_of.stored_slots = staticstore.columns_of(made_of.stored) if walk is None else walk.slots()
        made_of.stored_runs = [self._storing.stored_draw(run, turned) for run, turned in
                               self._store.runs(made_of.stored, camera, view.flip_winding, view.planes,
                                   made_of.stored_slots)]
        if not entries:
            return made_of
        if view.sources is not None and view.sources[3]:
            # The objects that moved are classified against the zones together, before each draw asks for its answer.
            self._zones.refresh([(path, np.asarray(matrix, dtype=np.float64), self._statics.bounds_of(shape))
                for shape, _static, matrix, path in entries])
        stack = np.matmul(np.asarray([e[2] for e in entries], dtype=np.float64), camera)
        heads = framescene.object_heads(stack)
        depths = stack[:, 3, 2]     # the eye-space z of each shape's origin, which the GL pass orders blended shapes by
        mirrors = framescene.mirrored(stack)
        draws = made_of.draws
        taken = self._crowds.crowd_batches(entries, heads, mirrors, made_of)
        if made_of.made_crowds is not None and not drawn and not budget.deferred:
            self._crowds.record_crowds(device, shapes, made_of)
        for index, (shape, static, matrix, path) in enumerate(entries):
            if index in taken:
                continue
            world = np.asarray(matrix, dtype=np.float64)
            if static.kind == 'text':
                if static.failed:
                    continue
                try:
                    made = self.text_draws(device, view, shape, stack[index], heads[index], static, path, world)
                except Exception:  # noqa: BLE001 one shape's failure must not take the frame with it
                    reraise_if_strict()
                    static.failed = True
                    log.exception('the shape %r could not be prepared for %s and is left out until a field of it is set',
                        shape, device.api)
                    continue
            else:
                made = [self.mesh_draw(view, static, heads[index], stack[index], depths[index], bool(mirrors[index]),
                    shape, path, world)]
                if static.back is not None:
                    made.append(self.mesh_draw(
                        view, static.back, heads[index], stack[index], depths[index], bool(mirrors[index]), shape,
                            path, world))
            for each in made:
                each.world = world
                if static.kind == 'text':
                    each.depth = float(depths[index])
                each.motion_token = motionbuffers.token_of(path)
                if self.state.picking:
                    each.path = path
                    each.pickable = bool(getattr(shape, 'pickable', True))
                each.caster = each.may_cast and each.kind in ('mesh', 'line', 'point') and static.casts
                draws.append(each)
        return made_of

    def finish_build(self) -> None:
        """Decide from what every view of the frame left unbuilt whether the pass is still loading, and ask for the next
        frame where one is due."""
        built = self._building
        if self.state.loading:
            self._loading_pace.built(sum(built.spent))
            if built.shapes and not built.deferred and not self._levels.warming:
                self.state.loading = False
                self._statics.stop_reading_ahead()
        self.unbuilt = built.unbuilt
        self.deferred_shapes += built.deferred
        notice = getattr(self.state.context, 'notePreparing', None)
        if notice is not None:
            notice(built.unbuilt + self._levels.warming)
        if built.deferred or self._levels.warming:
            self.state.request_redraw()

    def build_budget(self, loading: bool) -> 'BuildBudget':
        """What a view of this frame may spend making statics, which its views share.

        A captured run (``Context.renderingForCapture``) or a recording reads back its frames, so each of them makes
        every static it
        is asked for, as desktop GL does.
        """
        if self._frame_budget is not None and self._frame_budget[0] == self.state.frames:
            return self._frame_budget[1].another_view()
        if qualitypacer.read_back(self.state.context):
            budget = BuildBudget(math.inf, sys.maxsize)
        elif loading:
            budget = BuildBudget(self._loading_pace.seconds(time.perf_counter()), framedraws.LOADING_FREE)
        else:
            budget = budget_of_a_frame(self.state.frames, len(self._store), self.rays_behind == self.state.frames - 1)
        self._frame_budget = (self.state.frames, budget)
        return budget

    @staticmethod
    def draws_nothing(shape: Any) -> bool:
        """Whether ``shape`` puts nothing on screen: its state's answer, or the shape's own where it settles that for
        itself."""
        if shapestate.stateful(shape):
            return not shapestate.state_of(shape).drawing
        return bool(getattr(shape, 'drawsNothing', lambda: False)())

    def mesh_draw(self, view: ShapeView, static: Static, head: bytes, model_view: np.ndarray, depth: float,
        mirrored: bool,
                  shape: Any, path: Any, world: Optional[np.ndarray] = None) -> Draw:
        """The draw in ``view`` of a shape's triangles placed by ``model_view`` (and ``world``, its object's place in
        the world), whose matrices are ``head``."""
        if view.request.capturing and static.captured is not None:
            static = static.captured
        zone = None
        if view.sources is not None and view.sources[3] and path is not None:
            zone = self._zones.answer(path, world if world is not None else path.transformMatrix(),
                self._statics.bounds_of(shape), view.zone_layer)
        mirror = 0
        if static.mirror and path is not None and self._mirrors.reading:
            found = self._mirrors.lookup(path, view.request.seen_in)
            if found is not None:
                mirror = self._mirror_states.add(mirroratlas.pack_mirror(found, self._mirrors.levels))
        tail = framescene.scoped_tail(
            static.tail, (view.scopes.mask(path) | (0 if zone is None else zone.mask)) if path is not None else 0,
            bool(view.environment_scope.mask(path)) if path is not None else False)
        if static.skin is not None:
            tail = jointpalette.joint_scope(tail, self._skin.joint_base(static.skin))
        planes = None
        features = 0
        if (view.sources or static.wave is not None or static.card is not None) and path is not None:
            tail, planes, features = self.stated_tail(view, tail, static, shape, path, world, None if zone is None
                else zone.pack, mirror)
        elif static.fog_depths:
            tail = statetable.state_scope(tail, self._states.add(statetable.pack_state(fog_depths=True)))
            features = statetable.READS_STATE
        made = Draw(static.mesh, head + tail, static.resources, static.cull,
                     framescene.turned_front_face(static.front_face, mirrored != view.flip_winding),
                     static.blended, float(depth), kind=static.kind,
                     mapping=static.mapping, extras=static.extras)
        made.token = static.token
        made.tail = tail
        made.modes = static.modes
        made.square_tail = static.square_tail
        made.model_view = model_view
        made.shadow_only = static.shadow_only
        made.rays = static.rays
        made.proxied = static.proxied
        made.skin = static.skin
        made.clipped = planes is not None and len(planes) > 0
        made.discards = static.discards or made.clipped
        made.mirror = mirror > 0
        if static.mirror:
            made.reflecting = shape
        made.features = features
        made.waved = static.wave is not None
        made.wave = static.wave
        made.reach = statetable.wave_reach(static.wave)
        made.group_key = None if static.mirror else static.group_key
        made.scatters = static.scatters
        if static.glass:
            made.glass = True
        elif static.weighted and static.blended:
            made.weighted = True
        placements = getattr(shape, 'instancePlacements', None)
        made.placements = None if placements is None else placements()
        if view.wire is not None and static.kind == 'mesh':
            # The triangles' edges or corners, from the mesh's own storage: not instanced, and with no tangents.
            made.wire = view.wire
            made.group_key = None
            made.extras = False
        return made

    def stated_tail(self, view: ShapeView, tail: bytes, static: Static, shape: Any, path: Any,
        world: Optional[np.ndarray],
                    zone_pack: Optional[Any] = None, mirror: int = 0) -> tuple[bytes, Optional[np.ndarray], int]:
        """``tail`` with the state a draw has when the frame has a LocalFog, ClipPlanes, a light grid or zones, the
        planes that clip it and the ``FEATURES`` its fragments read.

        The fog is the deepest LocalFog whose group the path is in; the planes are those that reach the path, in the
        shape's own
        space; the grid's light is the grid's at the middle of the shape, for a shape that has no lightmap of its own;
        the zones are
        the layers of environment that reach the shape (``zone_pack``); the wave is the water geometry's, at its
        ``wave_time``.
        """
        fogs, clips, grid, _zones = view.sources or (None, None, None, False)
        fog = None
        found = localfog.fog_for(fogs, path) if fogs else None
        if found is not None:
            fog = found[-1].fogParameters(found.transformMatrix())
        planes = None
        if clips and clipscope.clipped_by_pass(shape):
            planes = clips.object_planes(path, world if world is not None else path.transformMatrix())
        light = None
        if grid is not None and not statetable.carries_lightmap(shape):
            light = statetable.grid_light(grid, world if world is not None else path.transformMatrix(),
                self._statics.bounds_of(shape))
        wave = statetable.wave_rows(static.wave)
        card = static.card
        if (fog is None and not static.fog_depths and (planes is None or not len(planes)) and light is None
            and zone_pack is None and not mirror
                and wave is None and card is None):
            return tail, planes, 0
        zone = 0 if zone_pack is None else self._zone_states.add(framezones.pack_zone_state(zone_pack))
        block = statetable.pack_state(fog=fog, fog_depths=static.fog_depths, planes=planes, grid=light, zone=zone,
            mirror=mirror, wave=wave, card=card)
        index = self._states.add(block)
        features = statetable.shader_features(index, clipped=planes is not None and len(planes) > 0, zoned=zone > 0,
            mirrored=mirror > 0,
                                              waved=wave is not None, carded=card is not None)
        return statetable.state_scope(tail, index), planes, features

    def collapse(self, device: Device, draws: list[Draw], used: int = 0) -> list[Draw]:
        """``draws`` with the opaque shapes that draw alike collapsed into instanced draws, as the GL pass collapses
        them.

        Shapes share one draw where they have the same mesh, textures and mapping, the same culling and
        winding once placed, and are not blended; their placements and material factors differ.  The
        groups come first, then what is left, in scene order.  A group has at least
        ``OPENGLCONTEXT_INSTANCE_MIN`` instances (4 by default), and a shape of placements is
        a group of its own whatever its count.  The records of a frame are kept to the device's
        storage binding size, and the groups past that are left as single draws; ``used`` records are already taken.
        """
        if not draws or not self.state.instancing_enabled():
            return draws
        from OpenGLContext.passes import instancing  # noqa: PLC0415 the instancing module imports GL

        records = [(None, d.model_view, d.world, None, None, d) for d in draws]
        groups, left = instancing.build_instance_groups(
            records, min_instances=self.state.instance_minimum(), key=lambda d: d.group_key,
            instanceable=lambda d: d.group_key is not None and d.kind == 'mesh')
        singles = [record[5] for record in left]
        # A shape that stands for placements draws them all or nothing: a group of its own where it is alone.
        for record in [r for r in left if r[5].placements is not None]:
            singles.remove(record[5])
            groups.append(instancing.InstanceGroup(record[5].group_key, record[5].mesh, None, [record]))
        capacity = max(1, device.storage_limit // framescene.OBJECT_BYTES)
        made: list[Draw] = []
        placed = [record[5] for group in groups for record in group.members if record[5].placements is not None]
        blocks = dict(zip(placed, framescene.placed_block_runs(
            [d.model_view for d in placed], [d.placements for d in placed], [d.tail for d in placed]), strict=True))
        for group in groups:
            members = [record[5] for record in group.members]
            count = len(group)
            if used + count > capacity:
                singles.extend(members)
                continue
            used += count
            made.append(self.instanced_draw(members, count, blocks))
            for member in members:
                member.grouped = True
            self._stats.instanceGroups += 1
            self._stats.instances += count
        order = {draw: index for index, draw in enumerate(draws)}
        singles.sort(key=order.__getitem__)
        return made + self.pooled_runs(singles, capacity - used)

    def pooled_runs(self, draws: list[Draw], room: int) -> list[Draw]:
        """``draws`` with the runs of pooled meshes on one page that bind the same maps made one multi-draw each, in
        the place of the first.  ``room`` is how many more instance records the frame holds.  A skinned mesh, which
        reads its
        joints and weights beside the page, is drawn by itself."""
        runs: dict[tuple, list[Draw]] = {}
        for each in draws:
            if (each.kind == 'mesh' and each.mesh.pooled is not None and each.group_key is not None
                and each.skin is None
                    and each.placements is None and not each.instanced and not each.blended and not each.glass
                    and not each.scatters and not each.mirror and each.wire is None):
                runs.setdefault((each.mesh.pooled.page, each.resources, each.mapping, each.extras, each.cull,
                    each.front_face),
                                []).append(each)
        replaced: dict[Draw, Optional[Draw]] = {}
        for members in runs.values():
            if len(members) < 2 or len(members) > room:
                continue
            room -= len(members)
            replaced[members[0]] = self.pooled_draw(members)
            replaced.update(dict.fromkeys(members[1:]))
        if not replaced:
            return draws
        found = [replaced.get(each, each) for each in draws]
        return [each for each in found if each is not None]

    def pooled_draw(self, members: list[Draw]) -> Draw:
        """One draw of the pooled meshes of ``members``, a record each of an indirect multi-draw."""
        head = members[0]
        draw = Draw(head.mesh, b'', head.resources, head.cull, head.front_face, False, head.depth,
                     kind='mesh', mapping=head.mapping, extras=head.extras)
        draw.instanced, draw.instances = True, len(members)
        draw.features = functools.reduce(operator.or_, (member.features for member in members), 0)
        draw.discards = any(member.discards for member in members)
        draw.instance_blocks = b''.join(member.block for member in members)
        parts = np.zeros((len(members), 5), np.uint32)
        parts[:, 0] = [member.mesh.index_count for member in members]
        parts[:, 1] = 1
        parts[:, 2] = [member.mesh.first_index for member in members]
        parts[:, 3] = [member.mesh.base_vertex for member in members]
        parts[:, 4] = np.arange(len(members))
        draw.parts = parts
        return draw

    def instanced_draw(self, members: list[Draw], count: int, blocks: dict[Draw, bytes]) -> Draw:
        """One draw of ``members``, ``count`` instances counting each placement, in place of a draw each.

        ``blocks`` holds the object blocks of each member that stands for placements.
        """
        head = members[0]
        draw = Draw(head.mesh, b'', head.resources, head.cull, head.front_face, False, head.depth,
                     kind='mesh', mapping=head.mapping, extras=head.extras)
        draw.instanced, draw.instances = True, count
        draw.token = head.token
        draw.modes = head.modes
        draw.blended = head.blended
        draw.scatters = head.scatters
        draw.skin = head.skin
        draw.features = functools.reduce(operator.or_, (member.features for member in members), 0)
        draw.discards = any(member.discards for member in members)
        draw.instance_blocks = b''.join(
            member.block if member.placements is None else blocks[member] for member in members)
        if all(member.motion_token is not None and member.world is not None for member in members):
            draw.movers = motionbuffers.Movers(
                [member.motion_token for member in members],
                    np.asarray([member.world for member in members], dtype=np.float64),
                [self._skin.pose_stamp(member.skin) for member in members],
                None if all(member.placements is None for member in members)
                    else [member.placements for member in members])
        return draw

    def text_draws(self, device: Device, view: ShapeView, shape: Any, model_view: np.ndarray,
        head: Optional[bytes] = None,
                   static: Optional[Static] = None, path: Any = None, world: Optional[np.ndarray] = None) -> list[Draw]:
        """A Text node's draws: one for each atlas page of the texture font's lines, the solid font's triangles as one
        lit mesh and the bitmap font's glyphs as one draw; none where it has no ink.

        ``head`` is the matrices of ``model_view`` as the frame's batch made them, which a screen-space text replaces
        with its own.
        The draws carry the state of the frame's LocalFog and ClipPlanes that reach ``path``, as a lit shape's do.  The
        fonts of the
        outline and polygon formats are not drawn by a core-profile GL pass either, and the font providers give a text
        of those formats
        the texture font here as they do there.
        """
        from OpenGLContext.passes import pbrpass
        from OpenGLContext.scenegraph import layout
        from OpenGLContext.scenegraph.text import pillowfont, pillowtext

        geometry = shape.geometry
        mode = TextMode(self.state.context)
        cached = self.state.context.cache.getData(geometry)
        provider, font, lines = cached or geometry.compile(mode=mode)
        if not (provider and font and lines):
            return []
        style = geometry.effectiveFontStyle()
        width, height = self.state.context.windowsystem.drawableSize()
        if getattr(style, 'screen', False):
            model_view = layout.screen_modelview(model_view, view.projection, (width, height))
            head = None
        if provider.format == 'solid' and hasattr(font, 'placed_vertices'):
            return self.solid_text_draws(device, view, shape, font, lines, style, model_view, head, static, path,
                world, mode)
        if provider.format == 'bitmap' and hasattr(font, 'cell'):
            return self.bitmap_text_draws(device, view, font, lines, model_view)
        if not isinstance(font, pillowfont.PillowTextFont):
            self.state.note('font:%s' % provider.format,
                      'the %r font is not drawn on a render device' % provider.format)
            return []
        if self._pages is None:
            self._pages = textpages.TextPages(device)
        pages = self._pages
        pages.begin(self.state.frames)
        em = pillowtext.em_pixels(
            pillowtext.pixels_per_unit(model_view, view.projection, height) * font.size)
        placed = []
        for line, x, y in font.layout(lines, style, mode=mode):
            found = pages.snippet(font.face, line.base, em)
            if found is not None:
                placed.append((found[0], found[1], x, y))
        if not placed:
            return []
        key = (font.size,) + tuple((where, x, y) for where, _box, x, y in placed)
        quads = self._layouts.get(key)
        if quads is None:
            quads = [(page, Mesh(device, arrays)) for page, arrays in
                     textpages.layout_quads(placed, font.size, pages.page_size).items()]
            self._layouts[key] = quads
            while len(self._layouts) > textpages.KEPT_LAYOUTS:
                self._layouts.popitem(last=False)
        else:
            self._layouts.move_to_end(key)
        appearance = shape.appearance or None
        factors = pbrpass._material_factors(pbrpass.drawn_material(appearance, geometry))
        opacity = self._statics.opacity(appearance)
        tail = framescene.object_tail(factors, opacity, framescene.MAP_BITS['baseColor'], False)
        features = 0
        if view.sources and path is not None and static is not None:
            tail, _planes, features = self.stated_tail(view, tail, static, shape, path, world)
        block = (framescene.matrix_bytes(model_view) + framescene.normal_matrix_bytes(model_view) if head is None
            else head) + tail
        assert len(block) == framescene.OBJECT_BYTES
        depth = float((np.array((0.0, 0.0, 0.0, 1.0)) @ model_view)[2])
        plain = self._textures.sampler_for(device, None)
        mapping = self.text_mapping(factors)
        draws = [Draw(mesh, block,
                       self._textures.resources_for(device, {'baseColor': Map(pages.texture(page), plain)}),
                       'none', 'ccw', True, depth, mapping=mapping)
                 for page, mesh in quads]
        for each in draws:
            each.may_cast = False
            each.features = features
        return draws

    @staticmethod
    def text_mapping(factors: dict) -> bytes:
        """The ``Mapping`` block of text drawn with the material of ``factors``, whose flags say how a document's
        Material is lit."""
        return framescene.mapping_bytes(texturemapping.IDENTITY, extension=materialextensions.pack_extension(factors))

    def solid_text_draws(self, device: Device, view: ShapeView, shape: Any, font: Any, lines: Any, style: Any,
        model_view: np.ndarray, head: Optional[bytes],
                         static: Optional[Static], path: Any, world: Optional[np.ndarray], mode: Any) -> list[Draw]:
        """The solid font's text as one lit mesh of its glyphs' triangles, drawn with the shape's material, back faces
        culled as the GL pass culls them."""
        from OpenGLContext.passes import pbrpass

        geometry = shape.geometry
        key = ('solid', font, font.prepare(lines), tuple((line.base, x, y) for line, x,
            y in font.layout(lines, style, mode=mode)))
        found = self._layouts.get(key)
        if found is None:
            arrays = textpages.solid_arrays(font.placed_vertices(lines, style, mode=mode))
            found = self._layouts[key] = [] if arrays is None else [(0, Mesh(device, arrays))]
            while len(self._layouts) > textpages.KEPT_LAYOUTS:
                self._layouts.popitem(last=False)
        else:
            self._layouts.move_to_end(key)
        if not found:
            return []
        appearance = shape.appearance or None
        factors = pbrpass._material_factors(pbrpass.drawn_material(appearance, geometry))
        tail = framescene.object_tail(factors, self._statics.opacity(appearance), 0, False)
        features = 0
        if view.sources and path is not None and static is not None:
            tail, _planes, features = self.stated_tail(view, tail, static, shape, path, world)
        block = (framescene.matrix_bytes(model_view) + framescene.normal_matrix_bytes(model_view) if head is None
            else head) + tail
        assert len(block) == framescene.OBJECT_BYTES
        mirrored = bool(np.linalg.det(np.asarray(model_view, dtype=np.float64)[:3, :3]) < 0.0)
        draw = Draw(found[0][1], block, self._textures.resources_for(device, {}), 'back',
            framescene.turned_front_face('ccw', mirrored != view.flip_winding),
                     True, float((np.array((0.0, 0.0, 0.0, 1.0)) @ model_view)[2]), mapping=self.text_mapping(factors))
        draw.may_cast = False
        draw.features = features
        return [draw]

    def bitmap_text_draws(self, device: Device, view: ShapeView, font: Any, lines: Any,
        model_view: np.ndarray) -> list[Draw]:
        """The bitmap font's text as white glyph quads at the pixel the node's origin projects to, drawn with no depth
        test (the GL renderer's own layout)."""
        if self._bitmap_text is None:
            self._bitmap_text = textpages.BitmapText(device)
        width, height = view.size
        anchor = textpages.anchor_of(model_view, view.projection, width, height)
        if anchor is None:
            return []
        depth = float((np.array((0.0, 0.0, 0.0, 1.0)) @ model_view)[2])
        drawn = self._bitmap_text.draw(self.state.frames, font, '\n'.join(line.base for line in lines), anchor,
            (width, height), depth)
        return [] if drawn is None else [self._layer_nodes.node_draw(drawn, False)]
