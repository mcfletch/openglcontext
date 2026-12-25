"""Static shapes of the device pass held as columns, a view's draws of them made over the whole column at once.

A shape whose triangles are on a shared page (:mod:`~OpenGLContext.passes.webgpumeshpool`) and whose draw is the same
in every view but for where it is seen from -- opaque or blended in any order or glass, with no state of its own -- is held by a
:class:`StaticStore`: its place in the world, the material half of its object block and its range on the page.
:meth:`StaticStore.runs` then makes the matrices, the instance records and the indirect records of every such shape of
a view with NumPy, one run for each page, set of maps and winding, so nothing is made for each shape in Python.  It
names no graphics API.
"""
from __future__ import annotations

import functools
import operator
import weakref
from collections.abc import Hashable, Iterable, Iterator, Sequence
from typing import Any, NamedTuple, Optional

import numpy as np
from vrml.vrml97 import nodetypes

from OpenGLContext import nativecore
from OpenGLContext.passes import webgpuemitters, webgpuscene
from OpenGLContext.scenegraph.skinstate import SKIN_STATE

__all__ = ['NATIVE', 'POSED_REACH', 'REST_FRAMES', 'Entry', 'Figures', 'Run', 'StaticStore', 'frustum_planes']

#: The native loop (``native/render_core``), None where it is not installed is built for another interface (:mod:`OpenGLContext.nativecore`) or ``OPENGLCONTEXT_NATIVE`` is ``off``.
NATIVE: Any = nativecore.load()

#: The floats of the material half of an object block.
TAIL_FLOATS = (webgpuscene.OBJECT_BYTES - 2 * 64) // 4
_START = 256
#: How many frames an entry that moved is kept apart from the entries that stand still after its last move.
REST_FRAMES = 120
#: How many times its mesh's bounding sphere a posed figure's is: a pose (an arm raised, a figure seated) reaches past the rest pose's bounds.
POSED_REACH = 2.0


class Entry:
    """A shape held: its column, the static and the place it was made from, and what it casts and is seen by rays as."""

    def __init__(self, slot: int, static: Any, matrix: Any, world: np.ndarray) -> None:
        self.slot = slot
        self.static = static
        #: The path's matrix object the column was made from; a new object is a new place.
        self.matrix = matrix
        self.world = world
        #: The path the shape is drawn at, as a weak reference, and what its run is keyed by.
        self.path: Any = _NO_PATH
        self.key: tuple = ()
        #: Whether the entry has moved lately, which keeps it in runs of its own, and the frame it last moved on.
        self.dynamic = False
        self.moved_at = -1
        #: What the pass keeps for the shape's shadow caster and for rays, made when first asked for.
        self.caster: Any = None
        self.seen: Any = None
        #: Whether the shape is a skinned figure, posed from a range of the joint palette whose first joint its record names; such an entry
        #: is drawn in the runs of the entries that move for as long as it is held, since its pose is new in any frame, and is not one of
        #: :meth:`StaticStore.dynamic_entries`.
        self.posed = False
        #: The record's material half as the column holds it: the first joint of a posed entry is in its last float.
        self.tail = b''
        #: What the pass last placed of the figure's pose, which it compares with the pose now.
        self.pose_version: Any = None
        #: The path :meth:`place` found, with the reference to the entry's path it was found for.
        self._place: Optional[tuple[Any, Any]] = None
        #: Counts the holds and moves that gave the entry another static or place: what was made of the entry for one count is good for as long as it is.
        self.serial = 0

    def place(self) -> Any:
        """The path that ends at the last transforming node of the entry's path, or None where the entry has no path.

        The nodes after it do not transform, so its matrix is the entry's, the same array: shapes under one transform with nothing below it that
        transforms are placed by asking one path for its matrix.  Kept while the entry is drawn at the same path.
        """
        held = self._place
        if held is not None and held[0] is self.path:
            found = held[1]()
            if found is not None:
                return found
        path = self.path()
        if path is None:
            return None
        place = path
        while len(place) and not isinstance(place[-1], nodetypes.Transforming):
            parent = place.parent
            if parent is None or len(parent) >= len(place):
                break
            place = parent
        self._place = (self.path, weakref.ref(place))
        return place


_SLOT = operator.attrgetter('slot')


def _NO_PATH() -> None:
    """The path of an entry held with none."""
    return None


class Run(NamedTuple):
    """One run of a view: its shapes' common key, the first of its entries, and their instance records and indirect records ``(n, 5)``.

    ``dynamic`` says the run's entries are ones that have moved lately, and ``members`` where they are in the entries the view was asked about,
    in the order of the run's records.
    """

    key: tuple
    first: Entry
    blocks: bytes
    parts: np.ndarray
    dynamic: bool = False
    members: Optional[np.ndarray] = None


def frustum_planes(model_view: np.ndarray, projection: np.ndarray, pad: float = 0.25) -> np.ndarray:
    """The six world-space planes of the volume that ``model_view`` and ``projection`` (row-vector, GL clip space) show, as ``(6, 4)``
    ``a, b, c, d`` with ``a x + b y + c z + d`` positive inside, each moved out by ``pad`` so that a pixel's jitter does not drop a shape."""
    clip = np.asarray(model_view, dtype=np.float64) @ np.asarray(projection, dtype=np.float64)
    planes = np.stack([clip[:, 3] + clip[:, 0], clip[:, 3] - clip[:, 0], clip[:, 3] + clip[:, 1], clip[:, 3] - clip[:, 1],
                       clip[:, 3] + clip[:, 2], clip[:, 3] - clip[:, 2]])
    length = np.linalg.norm(planes[:, :3], axis=1, keepdims=True)
    return np.ascontiguousarray(planes / np.where(length > 0.0, length, 1.0) + np.array([0.0, 0.0, 0.0, pad]))


class Figures:
    """The skinned entries of a store as arrays, in the order of their columns, for as long as the set of them is the same.

    ``slots`` are the entries' columns and ``skin_slots`` the slots of their meshes in
    :data:`~OpenGLContext.scenegraph.skinstate.SKIN_STATE`, so that a frame reads every figure's pose count and compute flag with
    one indexing each (:meth:`versions`, :meth:`computed`) and finds the entries that need looking at.  ``posed_at`` is the
    pose count each entry's record was last made for.  The entries are held weakly: a figure that goes away ends the
    table at the store's next change of generation.
    """

    def __init__(self, entries: Sequence[Entry], generation: int) -> None:
        self.generation = generation
        self.slots = np.fromiter((entry.slot for entry in entries), np.int64, len(entries))
        self.skin_slots = SKIN_STATE.slots([entry.static.skin for entry in entries])
        self.posed_at = np.fromiter((-1 if entry.pose_version is None else entry.pose_version for entry in entries), np.int64, len(entries))
        self._entries = [weakref.ref(entry) for entry in entries]

    def __len__(self) -> int:
        return len(self.slots)

    def entry(self, index: int) -> Entry:
        """The entry at ``index``."""
        found = self._entries[index]()
        assert found is not None, 'a figure table is made again when an entry is let go'
        return found

    def versions(self) -> np.ndarray:
        """The ``skin_version`` of each figure's mesh."""
        found: np.ndarray = SKIN_STATE.versions[self.skin_slots]
        return found

    def computed(self) -> np.ndarray:
        """Whether a compute shader poses each figure's mesh."""
        found: np.ndarray = SKIN_STATE.computed[self.skin_slots]
        return found


def _release(store: 'weakref.ref[StaticStore]', slot: int) -> None:
    """Give back the column ``slot`` of a collected entry."""
    held = store()
    if held is not None:
        held._leave(slot)
        held._free.append(slot)


def _path_gone(store: 'weakref.ref[StaticStore]', shape: 'weakref.ref[Any]', number: int, _gone: Any) -> None:
    """Let go of the entry of a shape at a path that was collected: nothing finds it again, since a path made again is a path of its own."""
    held, owner = store(), shape()
    if held is None or owner is None:
        return
    entries = held._at.get(owner)
    found = None if entries is None else entries.get(number)
    if entries is not None and found is not None and found.path() is None:
        del entries[number]
        held._let_go(found)


class StaticStore:
    """The static shapes of one device, each in a column of its own for as long as its entry lives."""

    def __init__(self) -> None:
        self._entries: weakref.WeakKeyDictionary[Any, Entry] = weakref.WeakKeyDictionary()
        #: The entries of the shapes the scene has at more than one path, each shape's by the identity of the path it is drawn at; a shape is in
        #: this or in ``_entries``.  The entry holds its path weakly, which is what makes the identity the entry's own.
        self._at: weakref.WeakKeyDictionary[Any, dict[int, Entry]] = weakref.WeakKeyDictionary()
        self._free: list[int] = []
        self._used = 0
        #: The run of each key in use, the keys of the runs, how many columns each has, and the runs not in use.
        self._groups: dict[tuple[Any, bool], int] = {}
        self._keys: list[Any] = []
        self._members: list[int] = []
        self._spare: list[int] = []
        #: Whether each run is of entries that moved lately.
        self._moving_runs: list[bool] = []
        #: Whether each column is in a run.
        self._joined: set[int] = set()
        #: Counts the shapes held, held anew or let go, and the entries that begin or end moving, so that what was made from the set of
        #: entries is made again when it changes.
        self.generation = 0
        #: Counts the calls that placed entries, so that what was made from their places is made again.
        self.placed = 0
        self._moving: weakref.WeakSet[Entry] = weakref.WeakSet()
        #: The entries of skinned figures (:attr:`Entry.posed`), and the arrays of them made for a generation.
        self._posed: weakref.WeakSet[Entry] = weakref.WeakSet()
        self._figures: Optional[Figures] = None
        #: The entries whose statics are made of something that can arrive with no field being set, which a frame looks at (:meth:`watching`).
        self._watched: weakref.WeakSet[Entry] = weakref.WeakSet()
        #: The entries under each transforming node of their paths.
        self._under: weakref.WeakKeyDictionary[Any, weakref.WeakSet[Entry]] = weakref.WeakKeyDictionary()
        #: The lights of the glowing shapes, with the generation and threshold they were made for.
        #: For each splitting asked for: the key, the lights of the shapes that stand still, the entries that moved lately, and
        #: the placing and lights of those.
        self._emitters: dict[int, list[Any]] = {}
        self._grow(_START)

    def __len__(self) -> int:
        return self._used - len(self._free)

    def _grow(self, capacity: int) -> None:
        def larger(held: Any, shape: tuple, kind: Any) -> np.ndarray:
            made = np.zeros((capacity, *shape), kind)
            if held is not None:
                made[:len(held)] = held
            return made

        self._worlds = larger(getattr(self, '_worlds', None), (4, 4), np.float64)
        #: Where each column was a frame ago, for the entries that moved lately.
        self._before = larger(getattr(self, '_before', None), (4, 4), np.float64)
        self._tails = larger(getattr(self, '_tails', None), (TAIL_FLOATS,), np.float32)
        self._ranges = larger(getattr(self, '_ranges', None), (3,), np.uint32)
        self._spheres = larger(getattr(self, '_spheres', None), (4,), np.float64)
        #: Each shape's box in its own space: the centre, then the half-extents.
        self._boxes = larger(getattr(self, '_boxes', None), (6,), np.float64)
        #: Each column's mesh's area and summed area vector (webgpuemitters.surface_of), which its emissive light is made from.
        self._surfaces = larger(getattr(self, '_surfaces', None), (4,), np.float64)
        self._group = larger(getattr(self, '_group', None), (), np.int64)
        self._turned = larger(getattr(self, '_turned', None), (), np.bool_)

    def find(self, shape: Any, at: Any = None) -> Any:
        """The entry of ``shape``, or None where it is not held; with ``at``, a path, the entry of ``shape`` drawn at that path."""
        return self._found(shape, at)

    def _found(self, shape: Any, at: Any) -> Optional[Entry]:
        if at is None:
            return self._entries.get(shape)
        found = self._at.get(shape)
        if found is None:
            return None
        entry = found.get(id(at))  # noqa: OGC131 the entry holds its path weakly and the lookup checks it is this one
        return entry if entry is not None and entry.path() is at else None

    def entries(self) -> Iterator[Entry]:
        """Every entry held, those of the shapes at one path and those of the shapes at several."""
        yield from self._entries.values()
        for held in self._at.values():
            yield from held.values()

    def hold(self, shape: Any, static: Any, matrix: Any, key: tuple, path: Any = None, tail: Optional[bytes] = None,
             posed: bool = False, at: Any = None) -> Entry:
        """``shape`` drawn by ``static`` placed by the path matrix ``matrix``, in the run of ``key``.

        ``static`` has a pooled mesh; ``key`` names what a run shares, the mesh's page first.  A shape held already is
        held anew.  ``path`` is the path ``matrix`` is the transform of: the entries under a transforming node of it are
        found by :meth:`under`, and :meth:`move` is given the matrices of the paths they are placed by.  ``tail`` is the
        material half of the shape's record where it is not the static's, and ``posed`` says the shape is a skinned figure:
        it is then drawn in the runs of the entries that move while it is held (:attr:`Entry.posed`), and its bounding sphere is
        :data:`POSED_REACH` times its mesh's, so a pose that reaches past the rest pose is not left out of a view.

        ``at`` is the path of a shape the scene has at more than one path: the entry is that path's (:meth:`find`), and the shape's entry of
        the one path it had before, if it had one, is let go.  A shape held with no ``at`` lets go of the entries it had by path.
        """
        self.generation += 1
        entry = self._found(shape, at)
        if at is not None:
            self._let_go(self._entries.pop(shape, None))
            held = self._at.setdefault(shape, {})
            if entry is None:
                # What a path that was made again left, with a path that is gone.
                for number in [number for number, other in held.items() if other.path() is None]:
                    self._let_go(held.pop(number))
        else:
            for other in self._at.pop(shape, {}).values():
                self._let_go(other)
            entry = self._entries.get(shape)
        if entry is None:
            if self._free:
                slot = self._free.pop()
            else:
                slot, self._used = self._used, self._used + 1
                if slot >= len(self._worlds):
                    self._grow(2 * len(self._worlds))
            entry = Entry(slot, static, matrix, np.asarray(matrix, dtype=np.float64))
            if at is None:
                self._entries[shape] = entry
            else:
                held[id(at)] = entry  # noqa: OGC131 the entry holds its path weakly and find checks it is this one
            weakref.finalize(entry, _release, weakref.ref(self), slot)
        else:
            entry.static, entry.matrix, entry.world = static, matrix, np.asarray(matrix, dtype=np.float64)
            entry.caster = entry.seen = None
            entry.serial += 1
            self._leave(entry.slot)
        entry.key = key
        if path is not None:
            self.attach(entry, path)
        if at is not None:
            entry.path = weakref.ref(at, functools.partial(_path_gone, weakref.ref(self), weakref.ref(shape), id(at)))  # noqa: OGC131 the callback checks the entry's path is gone
        slot, mesh = entry.slot, static.mesh
        self._worlds[slot] = self._before[slot] = entry.world
        entry.tail = (static.tail if static.stored_tail is None else static.stored_tail) if tail is None else tail
        self._tails[slot] = np.frombuffer(entry.tail, np.float32)
        self._ranges[slot] = (mesh.index_count, mesh.first_index, mesh.base_vertex)
        sphere = mesh.sphere(static.volume)
        self._spheres[slot] = (*sphere[:3], sphere[3] * POSED_REACH) if posed else sphere
        self._boxes[slot] = mesh.box(static.volume)
        self._surfaces[slot] = mesh.surface()
        if posed:
            # Drawn in the runs of the entries that move, and kept apart from the entries that moved lately, which come to rest.
            self._posed.add(entry)
            self._moving.discard(entry)
            entry.dynamic = True
        elif entry.posed:
            self._posed.discard(entry)
            entry.dynamic = False
        entry.posed, entry.pose_version = posed, None
        self._join(slot, key, entry.dynamic)
        self._turned[slot] = np.linalg.det(entry.world[:3, :3]) < 0.0
        return entry

    def _join(self, slot: int, key: tuple, dynamic: bool) -> None:
        """Put the column ``slot`` in the run of ``key``, of the entries that moved lately where ``dynamic``."""
        group = self._groups.get((key, dynamic))
        if group is None:
            if self._spare:
                group = self._spare.pop()
                self._keys[group], self._moving_runs[group] = key, dynamic
            else:
                group = len(self._keys)
                self._keys.append(key)
                self._members.append(0)
                self._moving_runs.append(dynamic)
            self._groups[(key, dynamic)] = group
        self._members[group] += 1
        self._joined.add(slot)
        self._group[slot] = group

    def watch(self, entry: Entry, waiting: bool) -> None:
        """Say whether the static of ``entry`` waits for something that arrives with no field being set: a picture, a morph, a source."""
        if waiting:
            self._watched.add(entry)
        else:
            self._watched.discard(entry)

    def watching(self) -> list[Entry]:
        """The entries that :meth:`watch` named as waiting."""
        return list(self._watched)

    def attach(self, entry: Entry, path: Any) -> None:
        """Say that ``entry`` is drawn at ``path``, so that :meth:`under` finds it by the transforming nodes of the path."""
        entry.path = weakref.ref(path)
        for node in path:
            if isinstance(node, nodetypes.Transforming):
                held = self._under.get(node)
                if held is None:
                    held = self._under[node] = weakref.WeakSet()
                held.add(entry)

    def under(self, nodes: Iterable[Any]) -> list[Entry]:
        """The entries whose paths hold one of the transforming ``nodes``."""
        found: dict[int, Entry] = {}
        for node in nodes:
            held = self._under.get(node)
            if held is None:
                continue
            if not held:
                del self._under[node]
                continue
            for entry in held:
                found[entry.slot] = entry
        return list(found.values())

    def move(self, entries: Sequence[Entry], matrices: Sequence[Any], frame: int = 0) -> None:
        """Place ``entries`` by ``matrices``, the matrices of the paths they are drawn at now: one write of the columns for all of them.

        An entry that moves is kept in runs of its own (:attr:`Entry.dynamic`) until it has stood still for :data:`REST_FRAMES`
        frames (:meth:`rest`), so that what is made once for the entries that stand still is not made again for each move.
        """
        count = len(entries)
        if not count:
            return
        worlds = np.asarray(matrices, dtype=np.float64).reshape(count, 4, 4)
        slots = np.fromiter((entry.slot for entry in entries), np.int64, count)
        turned = webgpuscene.mirrored(worlds)
        changed = turned != self._turned[slots]
        first = np.fromiter((entry.moved_at != frame for entry in entries), np.bool_, count)
        self._before[slots[first]] = self._worlds[slots[first]]
        self._worlds[slots] = worlds
        self._turned[slots] = turned
        self.placed += 1
        for number, (entry, matrix) in enumerate(zip(entries, matrices, strict=True)):
            entry.matrix, entry.world, entry.moved_at = matrix, np.asarray(matrix, dtype=np.float64), frame
            entry.serial += 1
            drawn = entry.caster
            if drawn is not None:
                if changed[number]:
                    entry.caster = None
                else:
                    drawn.world = entry.world
            if not entry.dynamic:
                self._regroup(entry, True)

    def _regroup(self, entry: Entry, dynamic: bool) -> None:
        """Move ``entry`` between the runs of the entries that stand still and the runs of those that moved lately."""
        self._leave(entry.slot)
        entry.dynamic = dynamic
        if dynamic:
            self._moving.add(entry)
        else:
            self._moving.discard(entry)
        self._join(entry.slot, entry.key, dynamic)

    def begin_frame(self) -> None:
        """Say that the frame about to be planned begins: the entries that moved lately and the posed ones are where they were a frame ago until :meth:`move` moves them."""
        figures = self.figures().slots
        if self._moving:
            moving = np.fromiter(map(_SLOT, self._moving), np.int64, len(self._moving))
            self._before[moving] = self._worlds[moving]
        if len(figures):
            self._before[figures] = self._worlds[figures]

    def figures(self) -> Figures:
        """The skinned entries as arrays (:class:`Figures`), made again where an entry was held or let go."""
        held = self._figures
        if held is None or held.generation != self.generation:
            held = self._figures = Figures(self.posed_entries(), self.generation)
        return held

    def worlds_at(self, slots: np.ndarray) -> np.ndarray:
        """The places of the columns ``slots`` now, ``(n, 4, 4)``."""
        places: np.ndarray = self._worlds[slots]
        return places

    def before(self, slots: np.ndarray) -> np.ndarray:
        """The places the columns ``slots`` had a frame ago, ``(n, 4, 4)``."""
        places: np.ndarray = self._before[slots]
        return places

    def dynamic_entries(self) -> list[Entry]:
        """The entries that moved lately, in the order of their columns."""
        return sorted(self._moving, key=_SLOT)

    def posed_entries(self, ordered: bool = True) -> list[Entry]:
        """The entries of skinned figures, in the order of their columns where ``ordered``."""
        found = list(self._posed)
        if ordered:
            found.sort(key=_SLOT)
        return found

    def retail(self, entry: Entry, tail: bytes) -> None:
        """Give ``entry``'s record the material half ``tail``: a posed entry's when the first joint of its range is another."""
        entry.tail = tail
        self._tails[entry.slot] = np.frombuffer(tail, np.float32)
        if entry.caster is not None:
            entry.caster.tail = tail

    def rest(self, frame: int) -> int:
        """Return the entries that have not moved for :data:`REST_FRAMES` frames to the runs of the entries that stand still; how many."""
        tired = [entry for entry in self._moving if frame - entry.moved_at > REST_FRAMES]
        for entry in tired:
            self._regroup(entry, False)
        return len(tired)

    def emitters(self, threshold: float, live: Optional[Sequence[Entry]] = None, token: Hashable = None,
                 max_parts: int = webgpuemitters.MAX_PARTS) -> Optional[webgpuemitters.Emitters]:
        """The lights of the held shapes whose emissive colour has a channel of at least ``threshold`` (:func:`~OpenGLContext.passes.webgpuemitters.emitters_of`).

        ``live`` are the entries the frame draws, and a held shape that is not among them (one level of a LOD node that is not the level drawn)
        gives no light; with None every held shape does.  ``token`` names the set ``live`` is, which the caller knows without looking at each entry: the lights
        are made again where it, the number of entries or the set of held shapes changes.  The lights of the shapes that stand still are made again only
        then or when one's material changes, those of the shapes that moved lately when any of them is placed again.  A shape is split into at most ``max_parts`` lights
        along its length.
        """
        key = (self.generation, float(threshold), None if live is None else (len(live), token))
        held = self._emitters.get(max_parts)
        if held is None or held[0] != key:
            # A surface that is seen through gives no light, whether the store holds it or not.
            entries = [entry for entry in (self.entries() if live is None else live) if not entry.static.through]
            still = self._emitters_of([entry for entry in entries if not entry.dynamic], threshold, max_parts)
            # An entry starts or stops being one that moved lately with a new generation, so which they are is found once for the key.
            movers = [entry for entry in entries if entry.dynamic]
            held = self._emitters[max_parts] = [key, still, movers, None, None]
        if held[3] != self.placed:
            held[3], held[4] = self.placed, self._emitters_of(held[2], threshold, max_parts)
        return webgpuemitters.joined(held[1], held[4])

    def _emitters_of(self, entries: Sequence[Entry], threshold: float, max_parts: int) -> Optional[webgpuemitters.Emitters]:
        if not entries:
            return None
        slots = np.fromiter((entry.slot for entry in entries), np.int64, len(entries))
        boxes = self._boxes[slots]
        return webgpuemitters.emitters_of(self._worlds[slots], boxes[:, :3], boxes[:, 3:], self._tails[slots, 4:7], threshold,
                                          surfaces=self._surfaces[slots], max_parts=max_parts)

    def drop(self, shape: Any) -> None:
        """Let go of ``shape``."""
        self.generation += 1
        self._entries.pop(shape, None)
        self._at.pop(shape, None)

    def _let_go(self, entry: Optional[Entry]) -> None:
        """Take the column of an entry the store no longer finds out of its run; the column is given back when the entry is collected."""
        if entry is not None:
            self._leave(entry.slot)

    def _leave(self, slot: int) -> None:
        """Take the column ``slot`` out of its run, forgetting the run's key where it held the last of its columns."""
        if slot not in self._joined:
            return
        self.generation += 1
        self._joined.discard(slot)
        group = int(self._group[slot])
        self._members[group] -= 1
        if not self._members[group]:
            del self._groups[(self._keys[group], self._moving_runs[group])]
            self._keys[group] = None
            self._spare.append(group)

    def origin_depths(self, slots: np.ndarray, view: np.ndarray) -> np.ndarray:
        """The eye-space z of the origin of each of the columns ``slots`` through the row-vector ``view``, which blended draws are ordered by."""
        eye = np.asarray(view, dtype=np.float64)
        found: np.ndarray = self._worlds[slots][:, 3, :] @ eye[:, 2]
        return found

    def runs(self, entries: Sequence[Entry], view: np.ndarray, flipped: bool,
             planes: Optional[np.ndarray] = None, slots: Optional[np.ndarray] = None) -> list[tuple[Run, bool]]:
        """The runs of ``entries`` seen through the row-vector ``view``, with whether each run's triangles are wound the
        other way from their meshes.  A shape's place, a ``view`` that mirrors (a mirror view's camera) and ``flipped``
        (a target drawn upside down) each reverse the winding.  A run's records are in order of their distance from the
        eye, the nearest first.

        ``planes`` are the ``(n, 4)`` world-space planes of the view's frustum, ``a, b, c, d`` with ``a x + b y + c z + d`` positive
        inside; a shape whose bounding sphere is wholly outside one is left out.

        ``slots`` are the columns of ``entries`` where the caller holds them.  The runs are in the order their keys were first held.  The native
        loop makes them where it is installed (:data:`NATIVE`), and NumPy where it is not.
        """
        if not entries:
            return []
        if slots is None:
            slots = np.fromiter((entry.slot for entry in entries), np.int64, len(entries))
        make = self.runs_native if NATIVE is not None else self.runs_numpy
        flipped = flipped != bool(webgpuscene.mirrored(view)[0])
        return [(Run(self._keys[kind >> 1], entries[int(members[0])], blocks, parts, self._moving_runs[kind >> 1], members), bool(kind & 1))
                for kind, members, blocks, parts in make(
                    slots, view, flipped, np.empty((0, 4)) if planes is None else np.ascontiguousarray(planes, dtype=np.float64))]

    def runs_native(self, slots: np.ndarray, view: np.ndarray, flipped: bool,
                    planes: np.ndarray) -> list[tuple[int, np.ndarray, bytes, np.ndarray]]:
        """:meth:`runs_numpy`, made by the native loop."""
        assert NATIVE is not None
        found: list[tuple[int, np.ndarray, bytes, np.ndarray]] = NATIVE.view_runs(
            self._worlds, self._tails, self._ranges, self._group, self._turned, slots,
            np.ascontiguousarray(view, dtype=np.float64), flipped, self._spheres, planes)
        return found

    def runs_numpy(self, slots: np.ndarray, view: np.ndarray, flipped: bool,
                   planes: np.ndarray) -> list[tuple[int, np.ndarray, bytes, np.ndarray]]:
        """For each run of the columns ``slots``, in the order of its key: the key's number, where its members are in ``slots``, their instance
        records as bytes and their indirect records."""
        positions = np.arange(len(slots), dtype=np.uint32)
        worlds = self._worlds[slots]
        spheres = self._spheres[slots]
        centres = np.einsum('ni,nij->nj', np.concatenate([spheres[:, :3], np.ones((len(slots), 1))], axis=1), worlds)[:, :3]
        if len(planes):
            reach = spheres[:, 3] * np.linalg.norm(worlds[:, :3, :3], axis=2).max(axis=1)
            seen = np.all(centres @ planes[:, :3].T + planes[:, 3] >= -reach[:, None], axis=1)
            slots, positions, centres = slots[seen], positions[seen], centres[seen]
            if not len(slots):
                return []
        eye = np.asarray(view, dtype=np.float64)
        distance = -(centres @ eye[:3, 2] + eye[3, 2])
        nearest = np.argsort(distance, kind='stable')
        slots, positions = slots[nearest], positions[nearest]
        stack = np.matmul(self._worlds[slots], np.asarray(view, dtype=np.float64))
        blocks = np.concatenate([webgpuscene.object_head_rows(stack).astype(np.float32), self._tails[slots]], axis=1)
        kinds = 2 * self._group[slots] + (self._turned[slots] != flipped)
        order = np.argsort(kinds, kind='stable')
        found, starts = np.unique(kinds[order], return_index=True)
        made = []
        for kind, members in zip(found.tolist(), np.split(order, starts[1:]), strict=True):
            ranges = self._ranges[slots[members]]
            parts = np.empty((len(members), 5), np.uint32)
            parts[:, 0] = ranges[:, 0]
            parts[:, 1] = 1
            parts[:, 2] = ranges[:, 1]
            parts[:, 3] = ranges[:, 2]
            parts[:, 4] = np.arange(len(members))
            made.append((kind, positions[members], blocks[members].tobytes(), parts))
        return made
