"""Planar reflections of a device pass: the mirror views of a frame, the atlas they are drawn into, and what each mirror
reads.

A :class:`DeviceMirrors` keeps what stays from frame to frame: the planner, the atlas, the lookups of this frame and the
last, the mirrors among the shapes, the GPU timer of the views and the occlusion queries that say which mirrors showed.
 The pass (its ``host``) plans and encodes the scene a mirror's camera sees; this decides which views there are and
which tile each mirror reads.
"""

from __future__ import annotations

import contextlib
import dataclasses
import itertools
import logging
import weakref
from collections.abc import Sequence
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, Optional

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.backends.common.renderpasses import begin_pass
from OpenGLContext.passes.device import generatedtargets, mirroratlas, frameparts, shadowlayers, framezones
from OpenGLContext.passes.device.framedraws import Planned, Step, same_pairs
from OpenGLContext.render.device import Device, Frame, GpuTimer, OcclusionQueries, RenderPassEncoder, Texture

if TYPE_CHECKING:
    from OpenGLContext.passes.device.devicepass import DevicePass

log = logging.getLogger(__name__)

#: The most mirror surfaces a frame counts the visibility of.
SIGHT_QUERIES = 16


@dataclasses.dataclass(frozen=True)
class MirrorFrame:
    """What the mirror views of a frame are planned from."""

    context: Any
    device: Device
    #: The pass's zones, which may switch a mirror off.
    zones: Any
    #: Whether the frame traces its shadows, its water and its reflections.
    traced: bool
    water_traced: bool
    mirrors_traced: bool


class DeviceMirrors:
    """The mirror views of a pass and what its mirrors read, kept from frame to frame on one device."""

    def __init__(self, host: DevicePass) -> None:
        self._host = host
        #: None until a frame has a mirror view to plan.
        self.planner: Optional[Any] = None
        self.atlas: Optional[mirroratlas.Atlas] = None
        #: What the frame's mirrors read, what the last frame's did (which the mirrors seen in mirror views read), and
        #: what the draws of the plan being made read.
        self.lookups: dict[Any, Any] = {}
        self.previous_lookups: dict[Any, Any] = {}
        self.reading: dict[Any, Any] = {}
        #: The mip levels the draws of the plan being made may blur to.
        self.levels = 0.0
        #: The GPU timer of the mirror views, and the planner's time scale when the frame was planned.
        self.timer: Optional[GpuTimer] = None
        self.timer_tag = 1.0
        self._guard: Optional[Any] = None
        #: The view of the frames that have no parts.
        self._base_view: Any = None
        self._incomplete: set[Any] = set()
        #: Whether each shape is a mirror, under the generation that decides it, and the mirrors of the last frame with
        #: what they were found from.
        self._cache: Optional[tuple[int, 'weakref.WeakKeyDictionary[Any, bool]']] = None
        self._found: Optional[tuple[Any, tuple[bool, bool], list[Any], tuple[Any, ...], tuple[Any, ...]]] = None
        self._probes_noted = False
        #: The occlusion queries of the mirror surfaces, how many of their answers have been read, and what they found:
        #: whether anything of each shape showed.
        self._sight: Optional[OcclusionQueries] = None
        self._sight_read = 0
        self._sighted: 'weakref.WeakKeyDictionary[Any, bool]' = weakref.WeakKeyDictionary()
        #: The shapes the frame being encoded counts, None while none are.
        self._counting: Optional[list[Any]] = None
        #: The camera and places of the last frame that asked for one more to hear of a hidden mirror.
        self._sight_asked: Optional[tuple[bytes, list]] = None

    @property
    def failed(self) -> bool:
        """Whether a drawing of the reflections failed, which switches them off."""
        return self._guard is not None and self._guard.failed

    def enabled(self, context: Any) -> bool:
        """Whether mirrors and water reflect the scene this frame: the definition's ``planarReflections``, until a
        drawing of them fails.
        """
        if self.failed:
            return False
        return renderoptions.option_flag(context, 'planarReflections')

    def scene_mirrors(self, walked: Any, water_traced: bool = False,
                      mirrors_traced: bool = False) -> list[tuple[Any, Any]]:
        """``(shape, path)`` of each shape of the frame that is a mirror, kept while the scene's shapes and what
        determines which are mirrors stay as they were.
        """
        from OpenGLContext.passes import reflection  # noqa: PLC0415 kept with its use

        shapes = walked.shapes
        generation = reflection.mirror_generation()
        held = self._cache
        if held is None or held[0] != generation:
            held = self._cache = (generation, weakref.WeakKeyDictionary())
        # The shapes and paths of a frame that are the objects of the frame before it, and the water's state, have its
        # mirrors.
        asked = self._found
        traced = (water_traced, mirrors_traced)
        if (asked is not None and asked[0] is held and asked[1] == traced and len(asked[2]) == len(shapes)
                and same_pairs(shapes, asked[2], asked[4])):
            return list(asked[3])
        known = held[1]
        mirrors = []
        for pair in shapes:
            flag = known.get(pair[0])
            if flag is None:
                flag = known[pair[0]] = reflection.shape_reflector(pair[0]) is not None
            if flag:
                mirrors.append(pair)
        if water_traced:
            # Water shaded by ray query reflects the ray scene: it is no mirror view.
            mirrors = [pair for pair in mirrors if not getattr(getattr(pair[0], 'geometry', None), 'waveStyle', None)]
        if mirrors_traced:
            # A frame that traces its reflections reflects its mirrors with the trace; water is reflected by the trace
            # only where it is traced itself.
            mirrors = [pair for pair in mirrors if getattr(getattr(pair[0], 'geometry', None), 'waveStyle', None)]
        self._found = (held, traced, list(shapes), tuple(mirrors), tuple(itertools.chain.from_iterable(shapes)))
        return mirrors

    def plan_views(self, of: MirrorFrame, scene: Any, walked: Any, parts: Optional[list[frameparts.Part]],
                          window: tuple[int, int]) -> list['Planned']:
        """The mirror views of this frame: the scene drawn through each mirror's camera into a tile of the atlas, one
        pass each.

        The planner (:class:`~OpenGLContext.passes.reflectionplanner.ReflectionPlanner`, the GL pass's own) is told each
        view's mirrors and says which reflections to draw this frame, within the definition's budget, and which tile
        each mirror reads.  A failure is logged once and switches planar reflections off, every mirror reflecting the
        probe from then on (:class:`~OpenGLContext.passes.layerguard.LayerGuard`).
        """
        from OpenGLContext.passes.layerguard import LayerGuard  # noqa: PLC0415 kept with its use

        if self._guard is None:
            self._guard = LayerGuard('planar reflection', off=self.off, logger=log)
        found = self._guard.run(self._plan, of, scene, walked, parts, window)
        return found or []

    def off(self) -> None:
        """Leave nothing a mirror would read: each reflects the probe."""
        self.lookups, self.previous_lookups, self.reading = {}, {}, {}
        self._incomplete = set()

    def read_sight(self) -> None:
        """Take in what an earlier frame found of the mirror surfaces' visibility, where its answer has arrived."""
        queries = self._sight
        if queries is None:
            return
        queries.poll()
        if queries.reading == self._sight_read or queries.seen is None:
            return
        self._sight_read = queries.reading
        found: dict[Any, bool] = {}
        for shape, shown in zip(queries.tag, queries.seen, strict=True):
            found[shape] = found.get(shape, False) or shown
        self._sighted.update(found)

    def _hidden(self, record: Any) -> bool:
        """Whether nothing of the mirror surface of ``record`` showed when it was last counted."""
        return self._sighted.get(record[5]) is False

    def begin_sight(self, device: Device, frame: Frame, plans: list['Planned']) -> None:
        """Ready the frame to count what shows of the mirror surfaces the views of ``plans`` draw, where the device can.
        """
        self._counting = None
        if not any(each.reflecting is not None for plan in plans for each in plan.draws):
            return
        if self._sight is None:
            self._sight = device.create_occlusion_queries(SIGHT_QUERIES)
        if self._sight is not None and self._sight.idle:
            frame.reset_occlusion(self._sight)
            self._counting = []

    def encode_sight(self, device: Device, frame: Frame, stack: list['Planned'], target: Texture, depth: Texture,
                     maps: Texture, cubes: Texture) -> None:
        """Count what shows of the mirror surfaces of the views ``stack``: each drawn again against the finished depth,
        writing nothing.
        """
        if self._counting is None:
            return
        for plan in stack:
            surfaces = [each for each in plan.draws if each.reflecting is not None and each.wire is None]
            surfaces = surfaces[:SIGHT_QUERIES - len(self._counting)]
            if not surfaces:
                continue
            with begin_pass(frame, None, depth, depth_read_only=True,
                            rect=self._host.part_rect(plan, target)) as encoder:
                self._host.recorder.encode(device, encoder, surfaces, plan.frame_slot,
                                           self._host.pass_reads(None, maps, cubes),
                                           self._host.pass_state(sighting=True))

    def begin_count(self, encoder: RenderPassEncoder, shape: Any) -> int:
        """Start counting what shows of the mirror surface ``shape``, whose draw follows; the number of its query."""
        assert self._sight is not None and self._counting is not None
        counted = len(self._counting)
        self._counting.append(shape)
        encoder.begin_occlusion(self._sight, counted)
        return counted

    def end_count(self, encoder: RenderPassEncoder, counted: int) -> None:
        """Finish the count :meth:`begin_count` answered ``counted`` for."""
        assert self._sight is not None
        encoder.end_occlusion(self._sight, counted)

    def end_sight(self, frame: Frame, planned: 'Planned', worlds: Sequence[Any]) -> None:
        """Make an answer of what the frame counted, and ask for one more frame where a hidden mirror was counted and
        the view or the shapes have changed since the last such, so that a mirror come into sight is drawn."""
        counted, self._counting = self._counting, None
        if counted is None or self._sight is None:
            return
        frame.resolve_occlusion(self._sight, len(counted), tag=tuple(counted))
        if not any(self._sighted.get(shape) is False for shape in counted):
            return
        view = np.asarray(planned.model_view, dtype=np.float64).tobytes()
        asked = self._sight_asked
        if (asked is None or asked[0] != view or len(asked[1]) != len(worlds)
                or any(was is not now for was, now in zip(asked[1], worlds, strict=True))):
            self._sight_asked = (view, list(worlds))
            self._host.frame_state.request_redraw()

    def _measure(self, context: Any, device: Device, planner: Any) -> None:
        """Move the planner's time scale by what the mirror views of an earlier frame cost, where the definition sets a
        ``reflectionMilliseconds``.

        The views are timed on the GPU (:class:`~OpenGLContext.render.device.GpuTimer`) and the answer arrives a frame
        or two after the views were drawn; the planner is told each reading once, with the time scale its frame was
        planned at.  A device with no timestamp queries measures nothing and the scale stays at 1.
        """
        target = renderoptions.option_number(context, 'reflectionMilliseconds')
        if target <= 0.0:
            self._host.stats.mirrorMilliseconds = None
            return
        if self.timer is None:
            self.timer = device.create_timer()
        timer = self.timer
        if timer is None:
            return
        timer.poll()
        self._host.stats.mirrorMilliseconds = timer.milliseconds
        self.timer_tag = planner.schedule.time_scale
        if timer.milliseconds is not None:
            planner.schedule.measured(timer.milliseconds, target, scale=timer.tag, reading=(timer, timer.reading))

    def _budget(self, context: Any, traced: bool, window: tuple[int, int]) -> Any:
        """The most this frame's reflections may cost, from the definition: ``reflectionViews`` mirror views (where
        unset, 2, since each is a draw of the scene, and 16 in a captured run) in an atlas of ``reflectionAtlas`` of the
        size the frame is drawn at.
        """
        from OpenGLContext.passes.reflectionatlas import FILL, atlas_size  # noqa: PLC0415 the GL pass's module
        from OpenGLContext.passes.reflectiontiles import Budget, default_views  # noqa: PLC0415 kept with its use

        views = renderoptions.option_integer(context, 'reflectionViews')
        # A frame that traces draws each mirror view with rays per fragment, which costs by the pixel: a quarter of the
        # frame's, unless set.
        share = max(0.05, renderoptions.option_number(context, 'reflectionAtlas',
                                                      renderoptions.Drawing(device=True, traced=traced)))
        drawn = self._host.rendered_size(window)
        width, height = atlas_size(int(drawn[0]), int(drawn[1]), share)
        separate = renderoptions.option_integer(context, 'reflectionSeparateViews')
        return (width, height), Budget(views=views if views > 0
                                       else default_views(None, bool(getattr(context, 'renderingForCapture', False))),
                                       separate_views=separate, texels=int(width * height * FILL))

    def _note_probes(self, mirrors: list[Any], device: Device) -> None:
        """Log once that a mirror naming a probe is drawn a view of the scene, which is all a device frame does for it.

        The planner's ``probes`` stays off, so a probed mirror is planned a view like any other.
        """
        from OpenGLContext.passes import mirrorprobe  # noqa: PLC0415 kept with its use
        from OpenGLContext.passes.reflection import shape_reflector  # noqa: PLC0415 kept with its use

        if self._probes_noted or not mirrorprobe.PROBES:
            return
        if any(mirrorprobe.is_probed(shape_reflector(shape)) for shape, _path in mirrors):
            self._probes_noted = True
            log.warning(
                'a mirror names a probe of its surroundings, which a %s frame does not read; the mirror is drawn a '
                'view of the scene',
                device.api,
            )

    def _plan(self, of: MirrorFrame, scene: Any, walked: Any, parts: Optional[list[frameparts.Part]],
                     window: tuple[int, int]) -> list['Planned']:
        from OpenGLContext.multiview.strategy import ViewFrame  # noqa: PLC0415 the GL pass's module
        from OpenGLContext.multiview.views import View  # noqa: PLC0415 kept with its use
        from OpenGLContext.passes.reflectionplanner import ReflectionPlanner  # noqa: PLC0415 kept with its use

        context, device, zones = of.context, of.device, of.zones
        self.previous_lookups = {}
        previous, self.lookups = self.lookups, {}
        self.reading = self.lookups
        self._incomplete = set()
        mirrors = self.scene_mirrors(walked, of.water_traced, of.mirrors_traced) if self.enabled(context) else []
        self._note_probes(mirrors, device)
        if self.planner is None:
            self.planner = ReflectionPlanner()
        planner = self.planner
        if not mirrors:
            planner.reset()
            return []
        self._measure(context, device, planner)
        self.read_sight()
        planner.hidden = self._hidden
        size, budget = self._budget(context, of.traced, window)
        records = [mirroratlas.mirror_record(shape, path, path.transformMatrix(), self._host.statics.bounds_of(shape),
                                             np.identity(4)) for shape, path in mirrors]
        if self._base_view is None:
            self._base_view = View()
        frames = []
        for part in (parts if parts is not None else [None]):
            with (contextlib.nullcontext() if part is None else frameparts.camera_context(part, window)):
                projection, model_view = self._host.camera(context, None, None if part is None else part.camera)
            rect = (
                (0, 0, int(window[0]), int(window[1]))
                if part is None
                else (int(part.rect[0]), int(part.rect[1]), int(part.rect[2]), int(part.rect[3]))
            )
            frame = ViewFrame(self._base_view if part is None else part.view, None if part is None else part.camera,
                              rect, model_view,
                              projection, np.dot(model_view, projection), None)
            frame.toRender = [
                (
                    sort,
                    (np.asarray(world, dtype=np.float64) @ np.asarray(model_view, dtype=np.float64)).astype(np.float32),
                    world,
                    bounds,
                    path,
                    shape,
                )
                for sort, _mv, world, bounds, path, shape in records
            ]
            frames.append(frame)
        planner.allowed = zones.mirror_allowed if zones.mirrors_zoned() else None
        bounces = renderoptions.option_integer(context, 'reflectionBounces')
        mirror_paths = [path for _shape, path in mirrors]

        def mirrors_in(frame: Any) -> list[Any]:
            return self._seen_through(frame, records)

        plan = planner.plan(frames, size, budget, inside=mirrors_in, bounces=bounces,
                            shown=lambda frame: [record for record in frame.toRender
                                                 if any(record[4] is path for path in mirror_paths)])
        if not plan.lookups:
            if plan.unfinished:
                self._host.frame_state.request_redraw()
            return []
        atlas = self.atlas
        if atlas is None or atlas.size != size:
            from OpenGLContext.windowsystem.devicewindow import DEPTH_FORMAT  # noqa: PLC0415 kept with its use

            atlas = self.atlas = mirroratlas.Atlas(device, size[0], size[1], DEPTH_FORMAT)
            self._host.forget_bindings()
            previous = {}
            drawn = {draw.key for draw in plan.draws}
            planner.keep_only(drawn)
            plan.lookups = {key: lookup for key, lookup in plan.lookups.items() if plan.canonical(key) in drawn}
            if not plan.lookups:
                return []
        self.lookups = plan.lookups
        # Only what was drawn once the pass settled is passed on to another mirror.
        self.previous_lookups = {key: lookup for key, lookup in previous.items() if not lookup.provisional}
        atlas.mipmapped = plan.rough
        plans: list[Planned] = []
        bounce = False
        try:
            for draw in plan.draws:
                self.reading = self.previous_lookups
                self.levels = 0.0
                made = self._plan_view(of, scene, walked, draw, plan, planner, atlas, window, records, mirrors_in)
                bounce = bounce or made.reflects
                plans.append(made)
        finally:
            self.reading = self.lookups
            self.levels = atlas.levels
        if self._incomplete:
            planner.redo(self._incomplete)
        for made in plans:
            made.reads_kept = True
        if plans:
            plans[0].keep_atlas = bounce
        if plans:
            plans[-1].mipmap_atlas = plan.rough
        if plan.unfinished or self._incomplete:
            self._host.frame_state.request_redraw()
        return plans

    @staticmethod
    def shade(primary: 'Planned', views: list['Planned']) -> None:
        """Let the mirror views, the drawings of generated textures of the frame's own scene and the captures of zones'
        probes read the shadow maps the frame's ``primary`` plan made, through their own cameras, as the GL pass's do.
        """
        if primary.shadows is None:
            return
        for view in views:
            view.reads_shadows = True
            view.shadow_block = shadowlayers.pack_shadows(primary.shadows, view.model_view, lamp_index=view.lamp_index)

    def _seen_through(self, frame: Any, records: list[tuple]) -> list[Any]:
        """The scene's mirrors inside the frustum of a mirror view's ``frame``, as draw records."""
        if not records:
            return []
        world = np.asarray([np.asarray(record[2], dtype=np.float64) for record in records]).reshape(-1, 4, 4)
        boxes = np.asarray([framezones.world_box(record[2], record[3]) for record in records])
        corners = np.stack([np.array([(x, y, z) for x in (low[0], high[0]) for y in (low[1], high[1])
                                      for z in (low[2], high[2])])
                            for low, high in boxes])
        seen = shadowlayers.inside_frustum(corners, np.identity(4), frame.modelproj)
        modelview = np.asarray(frame.modelView, dtype=np.float64)
        return [(record[0], (world[index] @ modelview).astype(np.float32), record[2], record[3], record[4], record[5])
                for index, (record, kept) in enumerate(zip(records, seen, strict=True)) if kept]

    def _plan_view(self, of: MirrorFrame, scene: Any, walked: Any, draw: Any, plan: Any, planner: Any,
                   atlas: mirroratlas.Atlas,
                         window: tuple[int, int], records: list[tuple], mirrors_in: Any) -> 'Planned':
        """The plan of one mirror view: the opaque shapes in its camera's view, drawn as linear HDR into its tile of the
        atlas.

        The mirror's own surface is left out, and so is a mirror in the view whose reflection for it is drawn this frame
        for the first time (the view is drawn again the next frame, when that reflection is there to read).
        """

        mirror = draw.mirror
        camera = generatedtargets.FixedCamera(mirror.modelView, mirror.projection)
        frame = SimpleNamespace(view=draw.view, modelView=mirror.modelView, modelproj=mirror.modelproj,
                                projection=mirror.projection)
        inside = mirrors_in(frame)
        kept, left_out = planner.contents(plan, draw, inside, self.previous_lookups)
        if left_out:
            self._incomplete.add(draw.key)
        kept_paths = [record[4] for record in kept]
        left = [record[4] for record in inside if not any(record[4] is path for path in kept_paths)]
        own = set(draw.paths)
        part = frameparts.Part(draw.view, camera, draw.tile.rect)
        part.clip = 'flipped'
        # The planner names a view's own mirrors by the id of their paths, which the walk holds.
        part.shape_mask = [id(path) not in own and not any(path is gone for gone in left)  # noqa: OGC131 live paths
                           for _shape, path in walked.shapes]
        made = self._host.prepare_reflected(of.context, scene, walked, part, (atlas.size[0], atlas.size[1]), draw.view)
        made.steps = [Step('colour', mirroratlas.view_draws(made.draws, of.zones.own_probes))]
        made.hdr = True
        made.tile = tuple(int(v) for v in draw.tile.rect)  # type: ignore[assignment]  # four ints
        made.capture = (None, atlas, None)
        made.reflects = any(d.mirror for d in made.draws)
        return made

    def lookup(self, path: Any, seen_in: Any) -> Optional[Any]:
        """What the mirror at ``path`` reads in the view ``seen_in`` (None for the viewer's): the lookup for the view,
        or for the view it is seen from, and so on to the viewer's.
        """
        from OpenGLContext.passes.reflectionplanner import ReflectedView, lookup_key  # noqa: PLC0415 kept with its use

        lookups = self.reading
        if not lookups:
            return None
        view = seen_in if seen_in is not None else self._base_view
        found = lookups.get(lookup_key(view, path))
        while found is None and isinstance(view, ReflectedView):
            view = view.source
            found = lookups.get(lookup_key(view, path))
        return found
