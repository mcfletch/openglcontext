"""Static shapes of the device pass held as columns, a view's draws of them made over the whole column at once.

A shape whose triangles are on a shared page (:mod:`~OpenGLContext.passes.device.meshpools`) and whose draw is the same
in every view but for where it is seen from -- opaque or blended in any order or glass, with no state of its own -- is
held by a :class:`StaticStore`: its place in the world, the material half of its object block and its range on the page.
:meth:`StaticStore.runs` then makes the matrices, the instance records and the indirect records of every such shape of a
view with NumPy, one run for each page, set of maps and winding, so nothing is made for each shape in Python.  It names
no graphics API.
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
from OpenGLContext.passes.device import emitterlights, framescene
from OpenGLContext.scenegraph.skinstate import SKIN_STATE

__all__ = ['POSED_REACH', 'REST_FRAMES', 'Entry', 'Figures', 'Place', 'Run', 'StaticStore', 'columns_of',
           'frustum_planes']

#: The floats of the material half of an object block.
TAIL_FLOATS = (framescene.OBJECT_BYTES - 2 * 64) // 4
_START = 256
#: How many frames an entry that moved is kept apart from the entries that stand still after its last move.
REST_FRAMES = 120
#: How many times its mesh's bounding sphere a posed figure's is: a pose (an arm raised, a figure seated) reaches past
#: the rest pose's bounds.
POSED_REACH = 2.0


class Entry:
    """A shape held: its column, the static and the place it was made from, and what it casts and is seen by rays as.

    A shape that stands for placements (an ``InstancedShape``) has a column for each, and ``slot`` is the first of them.
    """

    def __init__(self, slot: int, static: Any, placing: 'Place', columns: Optional[np.ndarray] = None) -> None:
        self.slot = slot
        #: The columns of a shape's placements, and the placements as the columns were made from them, ``(n, 4, 4)``;
        #: None for a shape drawn once.
        self._columns = columns
        self.placements: Optional[np.ndarray] = None
        #: The placements as the shape said them, which are compared with what it says now: an array edited in place
        #: sets no field.
        self.said: Optional[bytes] = None
        #: The shape, as a weak reference.
        self.shape: Any = _NO_PATH
        self.static = static
        #: Where the shape is, with the others that are placed by the same path.
        self.placing = placing
        #: The path the shape is drawn at, as a weak reference, and what its run is keyed by.
        self.path: Any = _NO_PATH
        self.key: tuple = ()
        #: Whether the entry has moved lately, which keeps it in runs of its own.
        self.dynamic = False
        #: What the pass keeps for the shape's shadow caster and for rays, made when first asked for.
        self.caster: Any = None
        self.seen: Any = None
        #: Whether the shape is a skinned figure, posed from a range of the joint palette whose first joint its record
        #: names; such an entry is drawn in the runs of the entries that move for as long as it is held, since its pose
        #: is new in any frame, and is not one of :meth:`StaticStore.dynamic_entries`.
        self.posed = False
        #: The record's material half as the column holds it: the first joint of a posed entry is in its last float.
        self.tail = b''
        #: What the pass last placed of the figure's pose, which it compares with the pose now.
        self.pose_version: Any = None
        #: Counts the holds that gave the entry another static or place, and the times it started or stopped moving:
        #: what was made of an entry that stands still for one count is good for as long as it is.
        self.serial = 0

    @property
    def matrix(self) -> Any:
        """The path's matrix object the column was made from; a new object is a new place."""
        return self.placing.matrix

    @property
    def world(self) -> np.ndarray:
        """The world matrix of the shape."""
        return self.placing.world

    def current(self) -> bool:
        """Whether the shape is still drawn as it was held: by the static, and at the placements."""
        return bool(self.static.current()) and (self.said is None or self.said == placements_said(self.shape()))

    @property
    def columns(self) -> Any:
        """Every column of the entry: its one, or one for each placement."""
        return (self.slot,) if self._columns is None else self._columns

    def worlds(self) -> Any:
        """The world matrix of each thing the entry draws: the shape's, or one for each placement."""
        return (self.world,) if self.placements is None else np.matmul(self.placements, self.world)


class Place:
    """Where the entries under one transforming path are: they have one matrix, and move together.

    An entry's place is the path that ends at the last transforming node of its own path. The nodes after it do not
    transform, so its matrix is the entry's, the same array, and shapes under one transform are placed by asking one
    path for its matrix. An entry held with no path has a place to itself.
    """

    def __init__(self, path: Any, matrix: Any) -> None:
        self._path = _NO_PATH if path is None else weakref.ref(path)
        self.matrix = matrix
        self.world: np.ndarray = np.asarray(matrix, dtype=np.float64)
        #: The matrix of the node above that the place was last placed under (:meth:`StaticStore.place_under`).
        self.base: Any = None
        #: The frame the place last moved on.
        self.moved_at = -1
        #: Whether an entry came to the place, or began to stand still, since it last moved: such an entry is not in the
        #: runs of those that move.
        self.fresh = True
        #: The entries by their columns, held weakly, and the columns as an array made when it is asked for.
        self._members: dict[int, weakref.ref[Entry]] = {}
        self._slots: Optional[np.ndarray] = None
        #: Where the place is under the node above it that moved last (:meth:`below`).
        self._below: Optional[_Below] = None

    def __len__(self) -> int:
        return len(self._members)

    def below(self, node: Any) -> Optional['_Below']:
        """The place as it hangs from ``node``, a transforming node of its path, and the same one while no other node of
        its path moves; None where the path is gone.
        """
        held = self._below
        if held is not None and held.node() is node and held.above() is not None:
            return held
        path = self.path()
        if path is None:
            return None
        above, local = path, None
        while above[-1] is not node:
            parent = above.parent
            if parent is None or len(parent) >= len(above) or not any(each is node for each in parent):
                return None
            for each in reversed(above[len(parent):]):
                if isinstance(each, nodetypes.Transforming):
                    own = each.localMatrices().data[0]
                    if own is not None:  # a transform with nothing set has no matrix
                        local = (
                            np.asarray(own, dtype=np.float64)
                            if local is None
                            else local @ np.asarray(own, dtype=np.float64)
                        )
            above = parent
        self._below = _Below(weakref.ref(node), weakref.ref(above), local)
        return self._below

    def moves_by_itself(self) -> None:
        """Say that a node of the path below the one :meth:`below` was last asked of has moved."""
        self._below = None

    def path(self) -> Any:
        """The path that ends at the transforming node, or None where the entry has none or the path is gone."""
        return self._path()

    def entries(self) -> list[Entry]:
        """The entries at the place."""
        return list(dict.fromkeys(entry for held in self._members.values() if (entry := held()) is not None))

    def at(self, slot: int) -> Optional[Entry]:
        """The entry whose column ``slot`` is, or None where it is not at the place."""
        held = self._members.get(slot)
        return None if held is None else held()

    def slots(self) -> np.ndarray:
        """The columns of the entries at the place."""
        if self._slots is None:
            self._slots = np.fromiter(self._members, np.int64, len(self._members))
        return self._slots

    def join(self, entry: Entry) -> None:
        """Take ``entry`` among the entries at the place."""
        held = weakref.ref(entry)
        for slot in entry.columns:
            self._members[int(slot)] = held
        self._slots, self.fresh, entry.placing = None, True, self

    def leave(self, slot: int) -> None:
        """Let go of the entry of the column ``slot``."""
        self._members.pop(slot, None)
        self._slots = None

    def put(self, matrix: Any) -> None:
        """Say that the place is where ``matrix`` puts it."""
        self.matrix, self.world = matrix, np.asarray(matrix, dtype=np.float64)


class _Below(NamedTuple):
    """How a place hangs from a transforming node: the node and the path that ends at it, held weakly, and the transform
    from the place to it, None where the place is the node's own.
    """

    node: Any
    above: Any
    local: Optional[np.ndarray]


def _place_of(path: Any) -> Any:
    """The path that ends at the last transforming node of ``path``, or the first of its paths where it has none."""
    place = path
    while len(place) and not isinstance(place[-1], nodetypes.Transforming):
        parent = place.parent
        if parent is None or len(parent) >= len(place):
            break
        place = parent
    return place


def placements_said(shape: Any) -> Optional[bytes]:
    """What the placements of ``shape`` hold now, as bytes; None for a shape that is drawn once, or not at all."""
    found = getattr(shape, 'instancePlacements', _NO_PATH)()
    return None if found is None else np.asarray(found, dtype=np.float32).tobytes()


_SLOT = operator.attrgetter('slot')
_SEVERAL = operator.attrgetter('placements')


def columns_of(entries: Sequence[Entry]) -> np.ndarray:
    """The columns of ``entries``, in their order: one each, and one for each placement of a shape that has placements.
    """
    if all(held is None for held in map(_SEVERAL, entries)):
        return np.fromiter(map(_SLOT, entries), np.int64, len(entries))
    return np.concatenate([np.asarray(entry.columns, dtype=np.int64) for entry in entries])


def _NO_PATH() -> None:
    """The path of an entry held with none."""
    return None


class Run(NamedTuple):
    """One run of a view: its shapes' common key, the first of its entries, and their instance records and indirect
    records ``(n, 5)``.

    ``dynamic`` says the run's entries are ones that have moved lately, and ``members`` where they are in the entries
    the view was asked about, in the order of the run's records.
    """

    key: tuple
    first: Entry
    blocks: bytes
    parts: np.ndarray
    dynamic: bool = False
    members: Optional[np.ndarray] = None


def frustum_planes(model_view: np.ndarray, projection: np.ndarray, pad: float = 0.25) -> np.ndarray:
    """The six world-space planes of the volume that ``model_view`` and ``projection`` (row-vector, GL clip space) show,
    as ``(6, 4)`` ``a, b, c, d`` with ``a x + b y + c z + d`` positive inside, each moved out by ``pad`` so that a
    pixel's jitter does not drop a shape."""
    clip = np.asarray(model_view, dtype=np.float64) @ np.asarray(projection, dtype=np.float64)
    planes = np.stack([clip[:, 3] + clip[:, 0], clip[:, 3] - clip[:, 0], clip[:, 3] + clip[:, 1],
                       clip[:, 3] - clip[:, 1],
                       clip[:, 3] + clip[:, 2], clip[:, 3] - clip[:, 2]])
    length = np.linalg.norm(planes[:, :3], axis=1, keepdims=True)
    return np.ascontiguousarray(planes / np.where(length > 0.0, length, 1.0) + np.array([0.0, 0.0, 0.0, pad]))


class Figures:
    """The skinned entries of a store as arrays, in the order of their columns, for as long as the set of them is the
    same.

    ``slots`` are the entries' columns and ``skin_slots`` the slots of their meshes in
    :data:`~OpenGLContext.scenegraph.skinstate.SKIN_STATE`, so that a frame reads every figure's pose count and compute
    flag with one indexing each (:meth:`versions`, :meth:`computed`) and finds the entries that need looking at.
     ``posed_at`` is the pose count each entry's record was last made for.  The entries are held weakly: a figure that
    goes away ends the table at the store's next change of generation.
    """

    def __init__(self, entries: Sequence[Entry], generation: int) -> None:
        self.generation = generation
        self.slots = np.fromiter((entry.slot for entry in entries), np.int64, len(entries))
        self.skin_slots = SKIN_STATE.slots([entry.static.skin for entry in entries])
        self.posed_at = np.fromiter((-1 if entry.pose_version is None else entry.pose_version for entry in entries),
                                    np.int64, len(entries))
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


def _release(store: 'weakref.ref[StaticStore]', slots: tuple[int, ...]) -> None:
    """Give back the columns ``slots`` of a collected entry."""
    held = store()
    if held is not None:
        held._leave(slots)
        held._depart(slots)
        held._placed[list(slots)] = False
        held._free.extend(slots)


def _path_gone(store: 'weakref.ref[StaticStore]', shape: 'weakref.ref[Any]', number: int, _gone: Any) -> None:
    """Let go of the entry of a shape at a path that was collected: nothing finds it again, since a path made again is a
    path of its own.
    """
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
        #: The entries of the shapes the scene has at more than one path, each shape's by the identity of the path it is
        #: drawn at; a shape is in this or in ``_entries``.  The entry holds its path weakly, which is what makes the
        #: identity the entry's own.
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
        #: Counts the shapes held, held anew or let go, and the entries that begin or end moving, so that what was made
        #: from the set of entries is made again when it changes.
        self.generation = 0
        #: Counts the calls that placed entries, so that what was made from their places is made again.
        self.placed = 0
        self._moving: weakref.WeakSet[Entry] = weakref.WeakSet()
        #: The entries of skinned figures (:attr:`Entry.posed`), and the arrays of them made for a generation.
        self._posed: weakref.WeakSet[Entry] = weakref.WeakSet()
        self._figures: Optional[Figures] = None
        #: The entries whose statics are made of something that can arrive with no field being set, which a frame looks
        #: at (:meth:`watching`).
        self._watched: weakref.WeakSet[Entry] = weakref.WeakSet()
        self._moving_slots: tuple[int, np.ndarray] = (-1, np.zeros(0, np.int64))
        #: The place of each column's entry, the places by the identity of their paths, those under each transforming
        #: node of their paths, and those that moved lately.
        self._place_at: dict[int, Place] = {}
        self._places: dict[int, Place] = {}
        self._under: weakref.WeakKeyDictionary[Any, weakref.WeakSet[Place]] = weakref.WeakKeyDictionary()
        self._moving_places: set[Place] = set()
        #: The columns placed since :meth:`take_placed` was last called, an array for each call that placed some.
        self._placed_slots: list[np.ndarray] = []
        #: The frame last said by :meth:`rest` or a move.
        self._now = 0
        #: The lights of the glowing shapes, with the generation and threshold they were made for. For each splitting
        #: asked for: the key, the lights of the shapes that stand still, the entries that moved lately, and the placing
        #: and lights of those.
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
        #: Each column's mesh's area and summed area vector (emitterlights.surface_of), which its emissive light is made
        #: from.
        self._surfaces = larger(getattr(self, '_surfaces', None), (4,), np.float64)
        self._group = larger(getattr(self, '_group', None), (), np.int64)
        self._turned = larger(getattr(self, '_turned', None), (), np.bool_)
        #: Whether each column is one placement of its entry, and where that is from the entry's place.
        self._placed = larger(getattr(self, '_placed', None), (), np.bool_)
        self._local = larger(getattr(self, '_local', None), (4, 4), np.float64)

    def find(self, shape: Any, at: Any = None) -> Any:
        """The entry of ``shape``, or None where it is not held; with ``at``, a path, the entry of ``shape`` drawn at
        that path.
        """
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
             posed: bool = False, at: Any = None, placements: Optional[np.ndarray] = None) -> Entry:
        """``shape`` drawn by ``static`` placed by the path matrix ``matrix``, in the run of ``key``.

        ``static`` has a pooled mesh; ``key`` names what a run shares, the mesh's page first.  A shape held already is
        held anew.  ``path`` is the path ``matrix`` is the transform of: the entries under a transforming node of it are
        found by :meth:`under`, and :meth:`move` is given the matrices of the paths they are placed by.  ``tail`` is the
        material half of the shape's record where it is not the static's, and ``posed`` says the shape is a skinned
        figure: it is then drawn in the runs of the entries that move while it is held (:attr:`Entry.posed`), and its
        bounding sphere is :data:`POSED_REACH` times its mesh's, so a pose that reaches past the rest pose is not left
        out of a view.

        ``at`` is the path of a shape the scene has at more than one path: the entry is that path's (:meth:`find`), and
        the shape's entry of the one path it had before, if it had one, is let go.  A shape held with no ``at`` lets go
        of the entries it had by path.

        ``placements`` are the ``(n, 4, 4)`` local matrices of a shape drawn at several, which has a column for each;
        they are copied.  Such a shape has no ``at`` and is not posed.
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
            if entry is not None and (len(entry.columns) != (1 if placements is None else len(placements))
                                      or (entry.placements is None) != (placements is None)):
                # Its columns are given back as the entry is collected, and the shape has others.
                self._let_go(self._entries.pop(shape))
                entry = None
        if entry is None:
            slots = self._take(1 if placements is None else len(placements))
            entry = Entry(slots[0], static, Place(None, matrix),
                          None if placements is None else np.array(slots, dtype=np.int64))
            self._arrive(entry, entry.placing)
            if at is None:
                self._entries[shape] = entry
            else:
                held[id(at)] = entry  # noqa: OGC131 the entry holds its path weakly and find checks it is this one
            weakref.finalize(entry, _release, weakref.ref(self), slots)
        else:
            entry.static = static
            entry.caster = entry.seen = None
            entry.serial += 1
            self._leave(entry.columns)
        entry.key, entry.shape = key, weakref.ref(shape)
        columns: Any = entry.slot if placements is None else entry.columns
        self._placed[columns] = placements is not None
        if placements is not None:
            entry.placements = self._local[columns] = np.array(placements, dtype=np.float64)
            entry.said = np.asarray(placements, dtype=np.float32).tobytes()
        if path is not None:
            self.attach(entry, path)
        if at is not None:
            entry.path = weakref.ref(at, functools.partial(_path_gone, weakref.ref(self), weakref.ref(shape), id(at)))  # noqa: OGC131 the callback checks the entry's path is gone
        if entry.matrix is not matrix:
            if len(entry.placing) > 1:
                self.place([entry.placing], self._now, [matrix])
            else:
                entry.placing.put(matrix)
        mesh = static.mesh
        self._worlds[columns] = self._before[columns] = entry.world if placements is None else entry.worlds()
        entry.tail = (static.tail if static.stored_tail is None else static.stored_tail) if tail is None else tail
        self._tails[columns] = np.frombuffer(entry.tail, np.float32)
        self._ranges[columns] = (mesh.index_count, mesh.first_index, mesh.base_vertex)
        # The volume of a shape of placements is around them all, and the mesh's is wanted.
        volume = static.volume if placements is None else None
        sphere = mesh.sphere(volume)
        self._spheres[columns] = (*sphere[:3], sphere[3] * POSED_REACH) if posed else sphere
        self._boxes[columns] = mesh.box(volume)
        self._surfaces[columns] = mesh.surface()
        if posed:
            # Drawn in the runs of the entries that move, and kept apart from the entries that moved lately, which come
            # to rest.
            self._posed.add(entry)
            self._moving.discard(entry)
            entry.dynamic = True
        elif entry.posed:
            self._posed.discard(entry)
            entry.dynamic = False
        entry.posed, entry.pose_version, entry.placing.fresh = posed, None, True
        self._join(entry.columns, key, entry.dynamic)
        self._turned[columns] = (
            np.linalg.det(entry.world[:3, :3]) < 0.0
            if placements is None
            else framescene.mirrored(self._worlds[columns])
        )
        return entry

    def _take(self, count: int) -> tuple[int, ...]:
        """``count`` columns for an entry, those given back before new ones."""
        slots = [self._free.pop() for _ in range(min(count, len(self._free)))]
        more = count - len(slots)
        slots.extend(range(self._used, self._used + more))
        self._used += more
        if self._used > len(self._worlds):
            self._grow(max(2 * len(self._worlds), self._used))
        return tuple(slots)

    def _join(self, slots: Any, key: tuple, dynamic: bool) -> None:
        """Put the columns ``slots`` of an entry in the run of ``key``, of the entries that moved lately where
        ``dynamic``.
        """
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
        self._members[group] += len(slots)
        self._joined.update(map(int, slots))
        self._group[np.asarray(slots, dtype=np.int64)] = group

    def watch(self, entry: Entry, waiting: bool) -> None:
        """Say whether the static of ``entry`` waits for something that arrives with no field being set: a picture, a
        morph, a source.
        """
        if waiting:
            self._watched.add(entry)
        else:
            self._watched.discard(entry)

    def watching(self) -> list[Entry]:
        """The entries that :meth:`watch` named as waiting."""
        return list(self._watched)

    def attach(self, entry: Entry, path: Any) -> None:
        """Say that ``entry`` is drawn at ``path``: it is at the place of the path (:class:`Place`), which :meth:`under`
        finds by its transforming nodes.

        The column stays where it is until the entry is moved, or takes the matrix of the entries that are at the place
        already.
        """
        entry.path = weakref.ref(path)
        at = _place_of(path)
        place = self._places.get(id(at))  # noqa: OGC131 the place holds its path weakly and is asked for it here
        if place is None or place.path() is not at:
            place = self._places[id(at)] = Place(at, entry.matrix)  # noqa: OGC131 the place holds its path weakly
            for node in at:
                if isinstance(node, nodetypes.Transforming):
                    self._under.setdefault(node, weakref.WeakSet()).add(place)
        if place is entry.placing:
            return
        before = entry.placing
        self._depart(entry.columns)
        self._arrive(entry, place)
        if entry.dynamic and not entry.posed:
            place.moved_at = max(place.moved_at, before.moved_at)
            self._moving_places.add(place)
        if place.matrix is not before.matrix:
            self._write(entry.columns, np.repeat(place.world[None], len(entry.columns), axis=0))

    def _arrive(self, entry: Entry, place: Place) -> None:
        """Put ``entry`` among the entries at ``place``."""
        self._place_at.update(dict.fromkeys(map(int, entry.columns), place))
        place.join(entry)

    def _depart(self, slots: Any) -> None:
        """Take the entry of the columns ``slots`` from its place, and let go of a place that has none left."""
        place = None
        for slot in map(int, slots):
            found = self._place_at.pop(slot, None)
            if found is not None:
                place = found
                place.leave(slot)
        if place is None:
            return
        if not len(place):
            self._moving_places.discard(place)
            for number in [number for number, held in self._places.items() if held is place]:
                del self._places[number]

    def under(self, nodes: Iterable[Any]) -> list[Place]:
        """The places whose paths hold one of the transforming ``nodes``, each once."""
        found: dict[Place, None] = {}
        for node in nodes:
            held = self._under.get(node)
            if held is not None:
                found.update(dict.fromkeys(place for place in held if len(place)))
        return list(found)

    def move(self, entries: Sequence[Entry], matrices: Sequence[Any], frame: int = 0) -> None:
        """Place ``entries`` by ``matrices``, the matrices of the paths they are drawn at now, and the others at their
        places with them.
        """
        moved = {entry.placing: matrix for entry, matrix in zip(entries, matrices, strict=True)}
        self.place(list(moved), frame, list(moved.values()))

    def place(self, places: Sequence[Place], frame: int, matrices: Optional[Sequence[Any]] = None) -> None:
        """Put ``places`` where their paths put them now, or where ``matrices`` do: one write of the columns for all the
        entries at them.

        A place whose path answers the matrix it has is left as it is.  An entry that moves is kept in runs of its own
        (:attr:`Entry.dynamic`) until it has stood still for :data:`REST_FRAMES` frames (:meth:`rest`), so that what is
        made once for the entries that stand still is not made again for each move.
        """
        self._now = frame
        if matrices is None:
            for place in places:
                place.moves_by_itself()
            asked = [(place, None if (path := place.path()) is None else path.transformMatrix()) for place in places]
            moved = [(place, matrix) for place, matrix in asked if matrix is not None and matrix is not place.matrix]
        else:
            moved = list(zip(places, matrices, strict=True))
        self._put(moved, frame)

    def place_under(self, nodes: Iterable[Any], frame: int) -> None:
        """Put the places under the transforming ``nodes``, which moved, where their paths put them now.

        The places under one of the nodes keep how they hang from it, so its path is asked for a matrix once for all of
        them and theirs are made in one product: a body of many parts that moves whole costs the scene one matrix.  A
        place under two of the nodes asks its own path.
        """
        over: dict[Place, Any] = {}
        for node in nodes:
            for place in self._under.get(node) or ():
                if len(place):
                    over[place] = None if place in over else node
        alone, moved = [], []
        bases: dict[Any, Any] = {}
        rows: list[tuple[Place, np.ndarray, Any]] = []
        for place, node in over.items():
            held = None if node is None else place.below(node)
            if held is None:
                alone.append(place)
                continue
            matrix = bases.get(node)
            if matrix is None:
                matrix = bases[node] = held.above().transformMatrix()
            if place.base is matrix:
                continue
            place.base = matrix
            if held.local is not None:
                rows.append((place, held.local, matrix))
            elif matrix is not place.matrix:
                moved.append((place, matrix))
        if rows:
            made = np.matmul(np.array([local for _place, local, _base in rows]),
                             np.array([base for _place, _local, base in rows], dtype=np.float64))
            moved.extend((place, matrix) for (place, _local, _base), matrix in zip(rows, made, strict=True))
        self._put(moved, frame)
        if alone:
            self.place(alone, frame)

    def _put(self, moved: list[tuple[Place, Any]], frame: int) -> None:
        """Write the columns of the entries at each of the places of ``moved`` with its matrix."""
        self._now = frame
        if not moved:
            return
        columns = [place.slots() for place, _matrix in moved]
        counts = [len(each) for each in columns]
        slots = np.concatenate(columns)
        first = np.repeat([place.moved_at != frame for place, _matrix in moved], counts)
        self._before[slots[first]] = self._worlds[slots[first]]
        for place, matrix in moved:
            place.put(matrix)
            place.moved_at = frame
        turned = self._write(slots, np.repeat(np.asarray([place.world for place, _matrix in moved]), counts, axis=0))
        self.placed += 1
        self._placed_slots.append(slots)
        for place, _matrix in moved:
            for entry in place.entries():
                drawn = entry.caster
                if drawn is not None:
                    drawn.world = place.world
                if place.fresh and not entry.dynamic:
                    self._regroup(entry, True)
            if place.fresh:
                place.fresh = False
                self._moving_places.add(place)
        for slot in turned.tolist():
            # What an entry casts is wound as the entry is, so it is made again where that changed.
            held = self._place_at[slot].at(slot)
            if held is not None:
                held.caster = None

    def take_placed(self) -> list[np.ndarray]:
        """The columns placed since the last call, an array for each call that placed some; an entry held or held anew
        is not among them.
        """
        placed, self._placed_slots = self._placed_slots, []
        return placed

    def _write(self, slots: Any, worlds: np.ndarray) -> np.ndarray:
        """Put the columns ``slots`` at ``worlds``, the places of their entries; the slots of those whose triangles are
        wound the other way from before.
        """
        columns = np.asarray(slots, dtype=np.int64)
        several = self._placed[columns]
        if several.any():
            worlds = np.array(worlds, dtype=np.float64)
            worlds[several] = np.matmul(self._local[columns[several]], worlds[several])
        turned = framescene.mirrored(worlds)
        changed: np.ndarray = columns[turned != self._turned[columns]]
        self._worlds[columns] = worlds
        self._turned[columns] = turned
        return changed

    def _regroup(self, entry: Entry, dynamic: bool) -> None:
        """Move ``entry`` between the runs of the entries that stand still and the runs of those that moved lately."""
        self._leave(entry.columns)
        entry.serial += 1
        entry.dynamic = dynamic
        if dynamic:
            self._moving.add(entry)
        else:
            self._moving.discard(entry)
        self._join(entry.columns, entry.key, dynamic)

    def begin_frame(self) -> None:
        """Say that the frame about to be planned begins: the entries that moved lately and the posed ones are where
        they were a frame ago until :meth:`move` moves them.
        """
        figures = self.figures().slots
        if self._moving:
            if self._moving_slots[0] != self.generation:
                self._moving_slots = (self.generation, columns_of(list(self._moving)))
            moving = self._moving_slots[1]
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
        """Give ``entry``'s record the material half ``tail``: a posed entry's when the first joint of its range is
        another.
        """
        entry.tail = tail
        self._tails[np.asarray(entry.columns, dtype=np.int64)] = np.frombuffer(tail, np.float32)
        if entry.caster is not None:
            entry.caster.tail = tail

    def rest(self, frame: int) -> int:
        """Return the entries that have not moved for :data:`REST_FRAMES` frames to the runs of the entries that stand
        still; how many.
        """
        self._now = frame
        tired = [place for place in self._moving_places if frame - place.moved_at > REST_FRAMES]
        count = 0
        for place in tired:
            self._moving_places.discard(place)
            place.fresh = True
            for entry in place.entries():
                if entry.dynamic and not entry.posed:
                    self._regroup(entry, False)
                    count += 1
        return count

    def emitters(self, threshold: float, live: Optional[Sequence[Entry]] = None, token: Hashable = None,
                 max_parts: int = emitterlights.MAX_PARTS) -> Optional[emitterlights.Emitters]:
        """The lights of the held shapes whose emissive colour has a channel of at least ``threshold``
        (:func:`~OpenGLContext.passes.device.emitterlights.emitters_of`).

        ``live`` are the entries the frame draws, and a held shape that is not among them (one level of a LOD node that
        is not the level drawn) gives no light; with None every held shape does.  ``token`` names the set ``live`` is,
        which the caller knows without looking at each entry: the lights are made again where it, the number of entries
        or the set of held shapes changes.  The lights of the shapes that stand still are made again only then or when
        one's material changes, those of the shapes that moved lately when any of them is placed again.  A shape is
        split into at most ``max_parts`` lights along its length.
        """
        key = (self.generation, float(threshold), None if live is None else (len(live), token))
        held = self._emitters.get(max_parts)
        if held is None or held[0] != key:
            # A surface that is seen through gives no light, whether the store holds it or not.
            entries = [entry for entry in (self.entries() if live is None else live) if not entry.static.through]
            still = self._emitters_of([entry for entry in entries if not entry.dynamic], threshold, max_parts)
            # An entry starts or stops being one that moved lately with a new generation, so which they are is found
            # once for the key.
            movers = [entry for entry in entries if entry.dynamic]
            held = self._emitters[max_parts] = [key, still, movers, None, None]
        if held[3] != self.placed:
            held[3], held[4] = self.placed, self._emitters_of(held[2], threshold, max_parts)
        return emitterlights.joined(held[1], held[4])

    def _emitters_of(self, entries: Sequence[Entry], threshold: float,
                     max_parts: int) -> Optional[emitterlights.Emitters]:
        if not entries:
            return None
        slots = columns_of(entries)
        boxes = self._boxes[slots]
        return emitterlights.emitters_of(self._worlds[slots], boxes[:, :3], boxes[:, 3:], self._tails[slots, 4:7],
                                         threshold,
                                         surfaces=self._surfaces[slots], max_parts=max_parts)

    def drop(self, shape: Any) -> None:
        """Let go of ``shape``."""
        self.generation += 1
        self._entries.pop(shape, None)
        self._at.pop(shape, None)

    def _let_go(self, entry: Optional[Entry]) -> None:
        """Take the columns of an entry the store no longer finds out of their run; they are given back when the entry
        is collected.
        """
        if entry is not None:
            self._leave(entry.columns)

    def _leave(self, slots: Any) -> None:
        """Take the columns ``slots`` of an entry out of their run, forgetting the run's key where it held the last of
        its columns.
        """
        if int(slots[0]) not in self._joined:
            return
        self.generation += 1
        self._joined.difference_update(map(int, slots))
        group = int(self._group[slots[0]])
        self._members[group] -= len(slots)
        if not self._members[group]:
            del self._groups[(self._keys[group], self._moving_runs[group])]
            self._keys[group] = None
            self._spare.append(group)

    def origin_depths(self, slots: np.ndarray, view: np.ndarray) -> np.ndarray:
        """The eye-space z of the origin of each of the columns ``slots`` through the row-vector ``view``, which blended
        draws are ordered by.
        """
        eye = np.asarray(view, dtype=np.float64)
        found: np.ndarray = self._worlds[slots][:, 3, :] @ eye[:, 2]
        return found

    def runs(self, entries: Sequence[Entry], view: np.ndarray, flipped: bool,
             planes: Optional[np.ndarray] = None, slots: Optional[np.ndarray] = None) -> list[tuple[Run, bool]]:
        """The runs of ``entries`` seen through the row-vector ``view``, with whether each run's triangles are wound the
        other way from their meshes.  A shape's place, a ``view`` that mirrors (a mirror view's camera) and ``flipped``
        (a target drawn upside down) each reverse the winding.  A run's records are in order of their distance from the
        eye, the nearest first.

        ``planes`` are the ``(n, 4)`` world-space planes of the view's frustum, ``a, b, c, d`` with ``a x + b y + c z +
        d`` positive inside; a shape whose bounding sphere is wholly outside one is left out.

        ``slots`` are the columns of ``entries`` (:func:`columns_of`) where the caller holds them, which a run's
        ``members`` index.  The runs are in the order their keys were first held.  The native loop makes them where
        :func:`~OpenGLContext.nativecore.load` has it, and NumPy where it is not.
        """
        if not entries:
            return []
        if slots is None:
            slots = columns_of(entries)
        make = self.runs_native if nativecore.load() is not None else self.runs_numpy
        flipped = flipped != bool(framescene.mirrored(view)[0])
        return [(Run(self._keys[kind >> 1], self._entry_at(int(slots[members[0]])), blocks, parts,
                     self._moving_runs[kind >> 1], members), bool(kind & 1))
                for kind, members, blocks, parts in make(
                    slots, view, flipped, np.empty((0, 4)) if planes is None
                    else np.ascontiguousarray(planes, dtype=np.float64))]

    def _entry_at(self, slot: int) -> Entry:
        """The entry whose column ``slot`` is."""
        found = self._place_at[slot].at(slot)
        assert found is not None, 'the caller holds the entries it asks the runs of'
        return found

    def runs_native(self, slots: np.ndarray, view: np.ndarray, flipped: bool,
                    planes: np.ndarray) -> list[tuple[int, np.ndarray, bytes, np.ndarray]]:
        """:meth:`runs_numpy`, made by the native loop."""
        core = nativecore.load()
        assert core is not None
        found: list[tuple[int, np.ndarray, bytes, np.ndarray]] = core.view_runs(
            self._worlds, self._tails, self._ranges, self._group, self._turned, slots,
            np.ascontiguousarray(view, dtype=np.float64), flipped, self._spheres, planes)
        return found

    def runs_numpy(self, slots: np.ndarray, view: np.ndarray, flipped: bool,
                   planes: np.ndarray) -> list[tuple[int, np.ndarray, bytes, np.ndarray]]:
        """For each run of the columns ``slots``, in the order of its key: the key's number, where its members are in
        ``slots``, their instance records as bytes and their indirect records."""
        positions = np.arange(len(slots), dtype=np.uint32)
        worlds = self._worlds[slots]
        spheres = self._spheres[slots]
        centres = np.einsum('ni,nij->nj', np.concatenate([spheres[:, :3], np.ones((len(slots), 1))], axis=1),
                            worlds)[:, :3]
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
        blocks = np.concatenate([framescene.object_head_rows(stack).astype(np.float32), self._tails[slots]], axis=1)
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
