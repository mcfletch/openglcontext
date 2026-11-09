"""TilesetRuntime: the per-frame streaming tick.

Ties traversal, residency, background loading, and GL upload into one `update(camera,
viewport_height)` call that returns the drawables to render this frame. The steps are:

1. traverse -> render set (ideal) and want set (render + prefetch margin);
2. mark the want set recently-wanted and enqueue any not-yet-loaded tiles by priority;
3. drain finished loads and, throttled to a per-frame cap, upload them to GL;
4. evict least-recently-wanted resident tiles past the memory budget, releasing GL
   resources, while pinning tiles currently used as a coarse fallback;
5. build the draw list, substituting the nearest resident ancestor for any wanted
   tile whose finer content has not arrived yet, so the world sharpens in rather than
   holing.

GL work is delegated to an `uploader` (`upload(tile, payload) -> (drawable, nbytes)`
and `release(drawable)`), so the orchestration is testable without a GL context.

An uploader may also offer `prepare(tile, drawable)`, which starts making a mounted
tile's GL objects elsewhere and answers a future for them (or None where there is
nothing to wait for). The runtime asks the first time the tile is selected for
drawing, and draws the tile's nearest prepared ancestor until the future is done, so
a tile appears when its objects are made and the render thread never waits for them.
Tiles that are resident but not selected (prefetched, around the camera, held as
fallbacks) are not prepared.
"""
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any, Optional, Protocol

import collections
import weakref
from concurrent.futures import Future

import numpy as np

from OpenGLContext.loaders.tiles3d.traversal import select_tiles
from OpenGLContext.loaders.tiles3d.residency import Residency
from OpenGLContext.loaders.tiles3d.loadmanager import LoadManager
from OpenGLContext.loaders.tiles3d.frustum import Frustum

if TYPE_CHECKING:
    from OpenGLContext.loaders.tiles3d.tileset import RuntimeTile, RuntimeTileset


#: The fraction of the memory budget that must be unused before coarser fallback
#: tiles are loaded.
FALLBACK_HEADROOM = 0.8


class Uploader(Protocol):
    """GL-facing sink: turns a loaded payload into a drawable and frees it later."""

    #: The world's ground shading, for a world whose ground is drawn by the
    #: tiles rather than by a field
    #: (:class:`~OpenGLContext.scenegraph.terrain.ground.GroundShading`). Set
    #: by whoever knows both where the ground is and what stands on it, which
    #: is later than the uploader is built; None for a world that carries no
    #: ground of its own.
    ground: Any

    def upload(self, tile: "RuntimeTile", payload: Any) -> tuple[Any, int]: ...

    def release(self, drawable: Any) -> None: ...


class TilesetRuntime:
    def __init__(
        self,
        tileset: "RuntimeTileset",
        loader_fn: "Callable[[RuntimeTile], Any]",
        uploader: Uploader,
        memory_budget: float,
        fovy: float,
        max_sse: float = 16.0,
        prefetch_factor: float = 2.0,
        max_uploads_per_update: int = 4,
        max_releases_per_update: int = 1,
        workers: int = 2,
        hysteresis: float = 0.0,
        surround: float = 0.0,
        on_renderable: "Optional[Callable[[RuntimeTile, Any], None]]" = None,
        on_evicted: "Optional[Callable[[RuntimeTile, Any], None]]" = None,
        on_drawn: "Optional[Callable[[list], None]]" = None,
    ) -> None:
        self.tileset = tileset
        self.uploader = uploader
        self.hysteresis = hysteresis
        #: Metres around the camera within which tiles are loaded whether or not they are in view.
        self.surround = surround
        self._refined_state: "dict[RuntimeTile, bool]" = {}
        # Fired when a tile's content becomes drawable / is evicted, so consumers
        # (e.g. physics colliders) can track the resident set. Both take (tile, drawable).
        self.on_renderable = on_renderable
        self.on_evicted = on_evicted
        #: Called once per update with the ``(tile, drawable)`` pairs about to
        #: be drawn. What a consumer wanting the *visible* set rather than the
        #: resident one hangs off -- physics colliders, most of all.
        self.on_drawn = on_drawn
        self.residency = Residency(memory_budget)
        self.loadmgr = LoadManager(loader_fn, workers=workers)
        self.fovy = fovy
        self.max_sse = max_sse
        self.prefetch_factor = prefetch_factor
        self.max_uploads_per_update = max_uploads_per_update
        #: How many evicted tiles have their GL objects deleted in one update.  Deleting a tile's buffers and textures is
        #: work for the frame it happens in, so a budget that falls under many tiles at once is paid for over the frames after.
        self.max_releases_per_update = max_releases_per_update
        self._releasing: "collections.deque[tuple[RuntimeTile, Any]]" = collections.deque()
        #: Each renderable tile's drawable.
        self._drawables: "dict[RuntimeTile, Any]" = {}
        #: The tiles whose GL objects are made (:meth:`_ready`), and those still being made, by the future the uploader gave.
        self._prepared: "set[RuntimeTile]" = set()
        self._preparing: "dict[RuntimeTile, Future[Any]]" = {}
        #: Each loaded tile's payload, awaiting upload, in the order it arrived.
        self._ready_payloads: "dict[RuntimeTile, Any]" = {}
        #: Tiles :meth:`discard` has dropped, so a load still in flight for one
        #: is thrown away when it arrives instead of being uploaded.
        self._discarded: "weakref.WeakSet[RuntimeTile]" = weakref.WeakSet()
        #: What the last update decided to draw, as (tile, drawable) pairs.
        self._drawn: "list[tuple[RuntimeTile, Any]]" = []

    def update(
        self,
        camera: np.ndarray,
        viewport_height: float,
        max_sse: Optional[float] = None,
        visible: "Optional[Callable[[RuntimeTile], bool]]" = None,
        view_projection: Optional[np.ndarray] = None,
    ) -> "list[Any]":
        max_sse = self.max_sse if max_sse is None else max_sse
        if visible is None and view_projection is not None:
            frustum = Frustum.from_matrix(view_projection)

            def visible(tile: "RuntimeTile") -> bool:
                center, radius = tile.bounding_volume.bounding_sphere()
                return frustum.contains_sphere(center, radius)
        selection = select_tiles(
            self.tileset, camera, viewport_height, self.fovy, max_sse,
            prefetch_factor=self.prefetch_factor, visible=visible,
            hysteresis=self.hysteresis, refined_state=self._refined_state,
            fallbacks=True, surround=self.surround,
        )
        # Fallbacks first, so the tiles wanted are the more recently wanted when
        # eviction picks a victim; and only while there is room for them, since
        # evicting one to load it again next frame is all a full budget gets.
        if self.residency.resident_bytes < self.residency.memory_budget * FALLBACK_HEADROOM:
            held = selection.fallbacks + self._coarsest()
            self.residency.note_wanted(held)
            self._request_loads(held, camera)
        self.residency.note_wanted(selection.want)
        self._request_loads(selection.want, camera)
        self._collect_ready()
        self._upload_ready()
        draw, pinned = self._build_draw_list(selection.render)
        self._evict(selection.want, pinned)
        # After eviction, so a consumer is never handed a tile that is about to
        # be released out from under it.
        if self.on_drawn is not None:
            self.on_drawn(list(self._drawn))
        return draw

    def _coarsest(self) -> "list[RuntimeTile]":
        """The first tile with content on every branch of the tree, in or out of view.

        These are the coarsest picture of the whole dataset and the smallest part of it, so they stay resident
        and a camera that turns to ground it has not looked at finds them under the tiles still arriving.
        """
        found: "list[RuntimeTile]" = []
        pending = [self.tileset.root]
        while pending:
            tile = pending.pop()
            if tile.has_content:
                found.append(tile)
            else:
                pending.extend(tile.children)
        return found

    def wait_for_loads(self, timeout: float = 5.0) -> bool:
        return self.loadmgr.wait_idle(timeout=timeout)

    @property
    def pending_uploads(self) -> int:
        """How many loaded tiles wait for an update to upload them to the GPU."""
        return len(self._ready_payloads)

    def settled(self) -> bool:
        """Whether every tile asked for has been loaded and uploaded"""
        return self.residency.loading() == 0 and self.pending_uploads == 0

    def discard(self, tile: "RuntimeTile") -> None:
        """Forget a tile that has left the tree, and release what it drew.

        A tileset that removes tiles (see
        :class:`~OpenGLContext.loaders.tiles3d.generated.GeneratedTileset`)
        calls this for each one, with the GL context current, since nothing the
        traversal reaches will ever name the tile again to evict it.
        """
        self._discarded.add(tile)
        self.loadmgr.cancel(tile)
        self._ready_payloads.pop(tile, None)
        self._forget_preparation(tile)
        self._refined_state.pop(tile, None)
        self.residency.evict(tile)
        drawable = self._drawables.pop(tile, None)
        if drawable is not None:
            self.uploader.release(drawable)
            if self.on_evicted is not None:
                self.on_evicted(tile, drawable)

    def shutdown(self) -> None:
        self.loadmgr.shutdown()
        self._release(len(self._releasing))

    def _request_loads(self, want: "Iterable[RuntimeTile]", camera: np.ndarray) -> None:
        for tile in self.residency.wanted_to_load(want):
            self.residency.begin_load(tile)
            priority = tile.bounding_volume.distance_to(camera)
            self.loadmgr.request(tile, priority)

    def _collect_ready(self) -> None:
        for tile, payload in self.loadmgr.poll_ready():
            if tile in self._discarded:
                continue
            if isinstance(payload, Exception):
                # Failed load: drop back to unloaded so it can be retried later.
                self.residency.evict(tile)
                continue
            self.residency.set_ready(tile)
            self._ready_payloads[tile] = payload

    def _upload_ready(self) -> None:
        uploaded = 0
        for tile in list(self._ready_payloads):
            if uploaded >= self.max_uploads_per_update:
                break
            payload = self._ready_payloads.pop(tile)
            drawable, nbytes = self.uploader.upload(tile, payload)
            self.residency.set_renderable(tile, nbytes)
            self._drawables[tile] = drawable
            uploaded += 1
            if self.on_renderable is not None:
                self.on_renderable(tile, drawable)

    def _ready(self, tile: "RuntimeTile") -> bool:
        """Whether ``tile`` is mounted and its GL objects are made, asking the uploader to make them the first time

        The uploader's ``prepare`` is optional. A preparation that failed leaves the tile ready: the render thread
        makes the objects on its first draw, as it does for an uploader with no ``prepare``.
        """
        drawable = self._drawables.get(tile)
        if drawable is None:
            return False
        if tile in self._prepared:
            return True
        pending = self._preparing.get(tile)
        if pending is None:
            prepare = getattr(self.uploader, 'prepare', None)
            pending = prepare(tile, drawable) if prepare is not None else None
            if pending is None:
                self._prepared.add(tile)
                return True
            self._preparing[tile] = pending
        if not pending.done():
            return False
        del self._preparing[tile]
        self._prepared.add(tile)
        return True

    def _forget_preparation(self, tile: "RuntimeTile") -> None:
        """Drop what is known of ``tile``'s preparation, as it leaves the resident set"""
        self._prepared.discard(tile)
        pending = self._preparing.pop(tile, None)
        if pending is not None:
            pending.cancel()

    def _renderable_or_ancestor(self, tile: "RuntimeTile") -> "Optional[RuntimeTile]":
        if self._ready(tile):
            return tile
        for ancestor in tile.ancestors():
            if self._ready(ancestor):
                return ancestor
        return None

    def _build_draw_list(
        self, render: "Iterable[RuntimeTile]"
    ) -> "tuple[list[Any], list[RuntimeTile]]":
        draw: "list[Any]" = []
        pinned: "list[RuntimeTile]" = []
        self._drawn = []
        seen: "set[RuntimeTile]" = set()
        for tile in render:
            resolved = self._renderable_or_ancestor(tile)
            if resolved is None or resolved in seen:
                continue
            seen.add(resolved)
            drawable = self._drawables[resolved]
            draw.append(drawable)
            self._drawn.append((resolved, drawable))
            if resolved is not tile:
                pinned.append(resolved)
        return draw, pinned

    def _evict(
        self, want: "Iterable[RuntimeTile]", pinned: "list[RuntimeTile]"
    ) -> None:
        for tile in self.residency.enforce_budget(keep=list(want) + pinned):
            drawable = self._drawables.pop(tile, None)
            self._forget_preparation(tile)
            if drawable is not None:
                self._releasing.append((tile, drawable))
        self._release(self.max_releases_per_update)

    def _release(self, count: int) -> None:
        """Release up to ``count`` of the evicted tiles' drawables, oldest first."""
        for _ in range(min(count, len(self._releasing))):
            tile, drawable = self._releasing.popleft()
            self.uploader.release(drawable)
            if self.on_evicted is not None:
                self.on_evicted(tile, drawable)
