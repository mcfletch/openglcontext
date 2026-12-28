"""The shapes a device pass draws from its static store: which it may hold, the draws of their runs and what they cast.

The store itself is :class:`~OpenGLContext.passes.device.staticstore.StaticStore`; :class:`DeviceStored` keeps what the walk of
the shapes remembers
of it from frame to frame.
"""

from __future__ import annotations

import itertools
import logging
import operator
import weakref
from collections.abc import Callable
from typing import Any, Optional, cast

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.passes.device import framescene, statetable
from OpenGLContext.passes.device.framedraws import (Planned, Draw, Settled, Static, oit_enabled)
from OpenGLContext.passes.device.rayscene import traced_figure
from OpenGLContext.passes.device.sharedstate import FrameState
from OpenGLContext.passes.device.viewvalues import ShapeView, ViewShapes
from OpenGLContext.passes.device import storedgridlight
from OpenGLContext.render.device import (
    Device,
)
from OpenGLContext.passes.device import staticstore, changewatch

log = logging.getLogger(__name__)



#: How many frames an ``InstancedShape`` and its placements stand still for before the static store holds them.
PLACED_STILL = 30


class DeviceStored:
    """What a pass decides about the shapes its static store holds, kept from frame to frame on one device."""

    def __init__(self, state: FrameState, store: staticstore.StaticStore, changes: changewatch.Changes,
                 grid_lights: storedgridlight.StoredGridLights) -> None:
        self.state = state
        self._store = store
        self._changes = changes
        self._grid_lights = grid_lights
        #: What each ``InstancedShape`` the store may come to hold was last seen at: its path's matrix, its placements,
        #: and the frame they were first seen
        #: (:meth:`still_placements`).
        self._placed_shapes: weakref.WeakKeyDictionary[Any, tuple[Any, Optional[bytes],
            int]] = weakref.WeakKeyDictionary()
        #: Whether the frame draws blended surfaces in any order, and so whether the static store holds them
        #: (:meth:`storable`).
        self.any_order = False
        self.settled: list[Settled] = []
        #: The frame number, the store's entry of each shape found for it and the matrices asked, which the views of the
        #: frame share.
        self.frame_entries: Optional[tuple[int, dict[Any, staticstore.Entry], list[Any]]] = None

    def place_moved(self, nodes: list[Any]) -> None:
        """Place the shapes the static store holds under the transforming ``nodes`` that were moved where their paths
        put them now.

        The path to each node is asked for its matrix, once for all the shapes under it
        (:meth:`~OpenGLContext.passes.device.staticstore.StaticStore.place_under`).
        """
        if nodes:
            self._store.place_under(nodes, self.state.frames)

    def stores(self, device: Device, view: ShapeView) -> bool:
        """Whether ``view`` draws its static pooled shapes from the store: on a device that makes
        multi-draws, a view in which none of them has a state of its own but the light of the grid the frame's other
        views have, and that no pick reads."""
        sources = view.sources
        plain = sources is None or (not sources[0] and not sources[1] and not sources[3])
        plain = plain and self._grid_lights.serves(None if sources is None else sources[2], self.state.frames)
        return (device.multi_draw and plain and not self.state.picking and view.wire is None
                and not view.scopes and not view.environment_scope and self.state.instancing_enabled())

    def still_placements(self, static: Static, shape: Any, matrix: Any) -> Optional[np.ndarray]:
        """The placements of ``shape``, an ``InstancedShape`` drawn by ``static`` at ``matrix``, where the store may
        hold them: the same, at the same place, for :data:`PLACED_STILL` frames.  None where it may not.

        Placements that change are made into one instanced draw each frame, which costs less than holding them anew.  So
        are those one draw treats as one: a skinned shape,
        blended or glass, a shape the light of a grid is read for in the middle of all its placements, and one with a
        placement turned inside out, which one draw winds as the others.
        """
        placements = shape.instancePlacements()
        if (placements is None or static.skin is not None or static.through or static.modes is not None
                or self._grid_lights.grid is not None):
            return None
        said = staticstore.placements_said(shape)
        was = self._placed_shapes.get(shape)
        if was is None or was[0] is not matrix or was[1] != said:
            self._placed_shapes[shape] = (matrix, said, self.state.frames)
            return None
        if self.state.frames - was[2] < PLACED_STILL or framescene.mirrored(np.asarray(placements,
            dtype=np.float64)).any():
            return None
        return cast(np.ndarray, placements)

    def storable(self, static: Static) -> bool:
        """Whether every view that stores draws a shape of ``static`` alike but for where it is seen from.

        A blended shape is where it may be drawn in any order (order-independent transparency), and is then in runs of
        its own.
        Glass is where it refracts the picture behind it: it writes its depth and blends with nothing, so the nearest
        shows in whatever order it is drawn.

        A skinned figure is, its pose being the palette's: its record names the first joint of its range, which the
        frame keeps
        (:meth:`pose_stored`).  The store's skinned runs are recorded natively where the native loop binds their joints
        and weights.
        """
        return (static.kind == 'mesh' and static.mesh is not None and static.mesh.pooled is not None
                and static.group_key is not None and not (static.scatters
                or (static.blended and (static.glass or not (static.weighted and self.any_order))) or static.mirror
                    or static.fog_depths)
                and static.back is None and static.wave is None and static.card is None and not static.placed
                and (static.skin is None or self.stores_figures())
                and not static.shadow_only and not static.generated)

    def solid_stored(self, shapes: ViewShapes) -> list[tuple[Any, Static, Any, Any]]:
        """The store's shapes that a capture draws otherwise than the frame does (glass, as a solid), taken out of what
        the view draws from the store,
        as the ``(shape, static, matrix, path)`` of a shape drawn by itself."""
        found = []
        for entry in shapes.stored:
            path = entry.path() if entry.static.captured is not None else None
            if path is not None:
                found.append((path[-1], entry.static, entry.matrix, path))
        shapes.stored = [entry for entry in shapes.stored if entry.static.captured is None]
        shapes.stored_snapshot = None
        return found

    def order_changed(self) -> None:
        """Let the static store's blended shapes go, or be asked for, where the frame draws them in another order than
        the frame before did."""
        any_order = oit_enabled(self.state.context)
        if any_order == self.any_order:
            return
        self.any_order = any_order
        for entry in [entry for entry in self._store.entries() if entry.static.blended]:
            path = entry.path()
            if path is not None:
                self._store.drop(path[-1])
        # The walks kept from frame to frame hold the entries that were let go.
        self.settled.clear()
        self.frame_entries = None
        self._changes.bump()

    def grid_changed(self, sources: Optional[tuple[Any, Any, Any, bool]]) -> None:
        """Light the static store by the view's light grid, and let its shapes go, to be asked for again, where there is
        a grid and there was none, or the other way."""
        if not self._grid_lights.follow(None if sources is None else sources[2], self.state.frames):
            return
        for entry in list(self._store.entries()):
            path = entry.path()
            if path is not None:
                self._store.drop(path[-1])
        self.settled.clear()
        self.frame_entries = None
        self._changes.bump()

    def stored_through(self, runs: list[Draw], stored_slots: np.ndarray, blended: list[Draw],
        camera: np.ndarray) -> list[Draw]:
        """The blended ``runs`` of the store as draws to sort among ``blended``, the frame's other blended draws.

        The shapes of a run may be drawn in any order among themselves and not across a draw that blends in order, so a
        run is split
        where such a draw is between two of its shapes: each piece has the depth of the farthest of its shapes.
        """
        if not runs:
            return []
        cuts = np.array(sorted(each.depth for each in blended if not each.weighted), dtype=np.float64)
        found: list[Draw] = []
        for run in runs:
            assert run.members is not None and run.parts is not None and run.instance_blocks is not None
            depths = self._store.origin_depths(stored_slots[np.asarray(run.members, dtype=np.intp)], camera)
            piece = np.searchsorted(cuts, depths, side='right')
            pieces = np.unique(piece)
            if len(pieces) == 1:
                run.depth = float(depths.min())
                found.append(run)
                continue
            records = np.frombuffer(run.instance_blocks, np.uint8).reshape(len(depths), -1)
            for number in pieces:
                chosen = np.flatnonzero(piece == number)
                made = run.again()
                made.members, made.instances = run.members[chosen], len(chosen)
                made.instance_blocks = records[chosen].tobytes()
                made.parts = run.parts[chosen]
                made.parts[:, 4] = np.arange(len(chosen))
                made.depth = float(depths[chosen].min())
                found.append(made)
        return found

    @staticmethod
    def stores_figures() -> bool:
        """Whether the static store holds skinned figures: ``OPENGLCONTEXT_STORED_FIGURES``, on by default."""
        return renderoptions.env_flag_once('OPENGLCONTEXT_STORED_FIGURES', True)

    def stored_draw(self, run: staticstore.Run, turned: bool) -> Draw:
        """The multi-draw of one run of the store."""
        _page, resources, mapping, extras, cull, front_face, cutout, blended, glass, lit = run.key
        draw = Draw(run.first.static.mesh, b'', resources, cull, framescene.turned_front_face(front_face, turned),
            blended, 0.0,
                     kind='mesh', mapping=mapping, extras=extras)
        draw.instanced, draw.instances, draw.instance_blocks, draw.parts = True, len(run.parts), run.blocks, run.parts
        draw.run_key = (*run.key, turned)
        draw.tabled = resources.tabled
        draw.cutout = draw.discards = cutout
        draw.weighted, draw.glass = blended, glass
        draw.features = statetable.READS_STATE if lit else 0
        draw.dynamic, draw.members = run.dynamic, run.members
        # The figures of a run of skinned meshes are posed from the palette, each from the first joint its record names.
        draw.skin = run.first.static.skin
        return draw

    def stored_casters(self, shapes: ViewShapes) -> list[Draw]:
        """What the store's entries among ``shapes`` cast into a shadow map, kept with the walk the entries were found
        by while it answers frames."""
        snapshot, stored = shapes.stored_snapshot, shapes.stored
        if snapshot is not None and snapshot.casters is not None and len(snapshot.stored) == len(stored):
            return snapshot.casters
        made = [self.stored_caster(entry) for entry in stored if entry.static.casts]
        if snapshot is not None and len(snapshot.stored) == len(stored):
            snapshot.casters = made
        return made

    def stored_caster(self, entry: staticstore.Entry) -> Draw:
        """What a stored shape casts into a shadow map, made once for its entry."""
        if entry.caster is None:
            static = entry.static
            turned = bool(np.linalg.det(entry.world[:3, :3]) < 0.0)
            made = Draw(static.mesh, b'', static.resources, static.cull,
                framescene.turned_front_face(static.front_face, turned),
                         False, 0.0, kind='mesh', mapping=static.mapping, extras=static.extras)
            made.world, made.caster, made.stored_caster, made.rays = entry.world, True, True, static.rays
            made.slot, made.blended, made.glass = entry.slot, static.blended, static.glass
            made.placements = entry.placements
            made.proxied = static.proxied
            if entry.posed:
                # A figure casts in its pose, from the first joint its record names.
                made.skin, made.tail = static.skin, entry.tail
                made.posed_rays = traced_figure(entry)
            entry.caster = made
        return cast(Draw, entry.caster)

    def stored_token(self, plan: 'Planned', name: str, wanted: Callable[[Any], Any]) -> tuple[int, ...]:
        """The identities of the entries of ``plan`` that ``wanted`` is true of: kept with the walk the entries were
        found by while it answers frames, else made."""
        walk = plan.kept_walk()
        if walk is not None:
            return walk.token(name, self._store.generation, wanted)
        stored = plan.stored
        return tuple(itertools.compress(map(id, stored), map(wanted, stored)))  # noqa: OGC131 the plan holds them

    def moving_entries(self, plan: 'Planned') -> list[staticstore.Entry]:
        """The entries of ``plan`` that moved lately, in the order of their columns."""
        walk = plan.kept_walk()
        if walk is not None:
            return walk.among('moving', self._store.generation, self._store.dynamic_entries)
        return sorted((entry for entry in plan.stored if entry.dynamic), key=operator.attrgetter('slot'))

    def posed_entries(self, plan: 'Planned') -> list[staticstore.Entry]:
        """The entries of ``plan`` that are skinned figures (:attr:`~OpenGLContext.passes.device.staticstore.Entry.posed`)."""
        walk = plan.kept_walk()
        if walk is not None:
            return walk.among('posed', self._store.generation, self._store.posed_entries)
        return [entry for entry in plan.stored if entry.posed]

    def ray_figures(self, plan: 'Planned') -> list[staticstore.Entry]:
        """The figures of ``plan`` that are posed in its ray scene (:func:`traced_figure`)."""
        walk = plan.kept_walk()
        if walk is not None:
            store = self._store
            return walk.among('traced', store.generation, lambda: filter(traced_figure, store.posed_entries()))
        return [entry for entry in plan.stored if traced_figure(entry)]
