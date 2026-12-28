"""The set of a scene's lights a pass keeps from frame to frame -- no GL

A scene of a thousand lights is asked the same questions every frame: which of
them shade, which cast shadows, which are texture projectors, what each reads.
:class:`LightTable` answers with the same :class:`LightSet` for as long as no
light has been added, removed, switched on or off or had a field set that
changes what the set is made of, so a question about the lights is worked out
once for each set (:meth:`LightSet.derived`) and a frame that changes none of
them does no work per light.

A set also holds the values each light shades with (:attr:`LightSet.values`),
read by the function the table is given. A light whose fields in
:data:`VALUE_FIELDS` are set, or whose world matrix is cleared, has only its own
row read again: the set is the same one with a higher :attr:`LightSet.revision`,
and :meth:`LightSet.changes_since` names the rows that changed, so a scene whose
lamps flicker costs in proportion to the lamps that flickered. A field set on a
light or on a node its fields hold that is not one of those, a light added or
removed, or the lights in another order, replaces the set.

A light is edited when a field of its node, or of a node its fields hold, is set
(:func:`~OpenGLContext.passes.shapestate.watch`), which includes the glTF range
an animation writes through :mod:`OpenGLContext.loaders.gltf.animation`; it
is moved when the world matrix of its path is cleared in vrml's cache.
"""
from __future__ import annotations

import operator
import weakref
from collections.abc import Callable, Collection, Hashable, Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext.passes import shapestate
from OpenGLContext.passes.pathanswers import matrix_holder
from OpenGLContext.scenegraph.textureprojector import is_projector
from vrml import cache
from vrml.x3d import nodes as x3dnodes

__all__ = ['VALUE_FIELDS', 'LightSet', 'LightTable', 'shades', 'shading_lights']

#: The fields of a light that only change the values it shades with: setting one rereads the
#: light's row and leaves the set as it is.
VALUE_FIELDS = frozenset({
    'ambientIntensity', 'attenuation', 'beamWidth', 'color', 'cutOffAngle', 'direction',
    'intensity', 'location', 'radius'})

#: How many revisions of a set :meth:`LightSet.changes_since` can name the rows of.
_LOG_LENGTH = 256


def shades(node: Any) -> bool:
    """Whether the light `node` is on and shades surfaces from a place or a direction

    Image-based lights and texture projectors are drawn by other means.
    """
    return bool(getattr(node, 'on', False)
                and not isinstance(node, x3dnodes.EnvironmentLight) and not is_projector(node))


def shading_lights(paths: Sequence[Any]) -> list[Any]:
    """The paths among `paths` whose light is on and shades surfaces from a place or a direction"""
    return [path for path in paths if shades(path[-1])]


class LightSet:
    """The lights of a scene as they were while none of them was added, removed or switched

    A set is replaced when what it is made of changes: a frame that holds the set it was given
    last frame knows the lights are the same ones. :attr:`paths` are the paths to every light, in
    the scene's order. :attr:`values` is what each shading light is read as, in the same order, None
    for a light that does not shade or where the table was given nothing to read with; a row is read
    again when a field in :data:`VALUE_FIELDS` of its light is set or its matrix is cleared, and the
    set's :attr:`revision` is then one higher. :attr:`places` and :attr:`strengths` are the same
    rows as arrays.
    """

    __slots__ = ('_derived', '_log', 'paths', 'places', 'revision', 'strengths', 'values')

    def __init__(self, paths: Sequence[Any], values: Optional[list[Any]] = None) -> None:
        self.paths = tuple(paths)
        self.values: list[Any] = [None] * len(self.paths) if values is None else values
        #: Where each light is (NaN for one that shades nothing) and how strongly it shines, for choosing among
        #: lights by an expression over the arrays.
        self.places = np.full((len(self.paths), 3), np.nan)
        self.strengths = np.zeros(len(self.paths))
        for n, value in enumerate(self.values):
            self._place(n, value)
        self.revision = 0
        self._log: list[tuple[int, tuple[int, ...]]] = []
        self._derived: dict[Hashable, Any] = {}

    @property
    def shading(self) -> list[Any]:
        """The paths of the lights that are on and shade surfaces (:func:`shading_lights`)"""
        return self.derived('shading', lambda: shading_lights(self.paths))  # type: ignore[no-any-return]  # the memo is typed Any

    @property
    def shading_rows(self) -> np.ndarray:
        """The index in :attr:`paths` of each of :attr:`shading`"""
        return self.derived(  # type: ignore[no-any-return]  # the memo is typed Any
            'shading rows', lambda: np.array(
                [n for n, path in enumerate(self.paths) if shades(path[-1])], dtype=np.intp))

    @property
    def projectors(self) -> list[Any]:
        """The paths of the texture projectors among the lights"""
        return self.derived('projectors', lambda: [path for path in self.paths if is_projector(path[-1])])  # type: ignore[no-any-return]  # as above

    def derived(self, key: Hashable, make: Callable[[], Any]) -> Any:
        """What ``make()`` answers for ``key``, worked out once for this set

        `make` reads the lights of the set and nothing else that changes
        between frames: what it answers is kept for as long as the set is.
        """
        held = self._derived
        if key not in held:
            held[key] = make()
        return held[key]

    def changes_since(self, revision: int) -> Optional[Collection[int]]:
        """The rows read again since `revision` of this set, None where that is no longer known"""
        if revision == self.revision:
            return ()
        log = self._log
        if revision > self.revision or not log or log[0][0] > revision + 1:
            return None
        rows: set[int] = set()
        for number, changed in log:
            if number > revision:
                rows.update(changed)
        return rows

    def _place(self, row: int, value: Any) -> None:
        if value is None:
            self.places[row] = np.nan
            self.strengths[row] = 0.0
        else:
            self.places[row] = value.position
            self.strengths[row] = value.intensity * max(value.color)

    def _revised(self, rows: Collection[int]) -> None:
        """Record that `rows` of :attr:`values` have been read again"""
        self.revision += 1
        log = self._log
        log.append((self.revision, tuple(rows)))
        if len(log) > _LOG_LENGTH:
            del log[:len(log) - _LOG_LENGTH]


class _Changes:
    """What fields were set on the lights of a table since it last looked"""

    __slots__ = ('edited', 'structural')

    def __init__(self) -> None:
        #: The rows a field was set on, of any kind.
        self.edited: set[int] = set()
        #: Whether a field outside :data:`VALUE_FIELDS` was set on a light or a node it holds.
        self.structural = True


class _Row:
    """The holder of one light, cleared when a field of the light or of a node it holds is set"""

    __slots__ = ('__weakref__', 'changes', 'index', 'node')

    def __init__(self, changes: _Changes, index: int, node: Any) -> None:
        self.changes = changes
        self.index = index
        self.node = node

    def clear(self, signal: Any = None, sender: Any = None) -> None:
        changes = self.changes
        changes.edited.add(self.index)
        if not (sender is self.node and type(signal) is tuple and len(signal) == 2
                and getattr(signal[1], 'name', None) in VALUE_FIELDS):
            changes.structural = True


class _Stand:
    """What the table's holder of moved lights is made for, so the cache keeps it as long as the table does"""

    __slots__ = ('__weakref__',)


class LightTable:
    """Answers the :class:`LightSet` of the lights a frame is given, the same one while nothing about them changed

    A frame that changes nothing costs a few reads however many lights there are: the
    path generation the caller names, a flag a field set on any light raises, and a holder
    built on every light's matrix holder that vrml's cache clears when any of them is.

    `read` makes the values a light shades with from its node and world matrix; without it the
    set's values are None.
    """

    def __init__(self, read: Optional[Callable[[Any, Any], Any]] = None) -> None:
        self._read = read
        self._set: LightSet | None = None
        self._changes = _Changes()
        self._stand = _Stand()
        #: Cleared by vrml's cache when the matrix of any light's path is
        #: (:meth:`~vrml.cache.CacheHolder.depend_holder`).
        self._placed = cache.CACHE.holder(self._stand, True, 'light table')
        self._source: Any = None
        self._generation: Any = None
        self._rows: list[_Row] = []
        self._holders: list[Any] = []
        self._matrices: list[Any] = []
        self._tracked = True
        self._depended: weakref.WeakSet[Any] = weakref.WeakSet()

    def sync(self, paths: Sequence[Any], generation: Hashable = None) -> LightSet:
        """The set of the lights at `paths`, which is the one answered before where none has been added, removed or
        switched since

        `generation` is anything that is the same from one frame to the next while the paths
        are the same ones in the same order, a pass's count of the changes to its paths; with
        it, the paths are not compared one by one. A light whose values changed has its row of
        the set read again, and the set's revision is one higher.
        """
        held = self._set
        if held is not None and self._holds(paths, generation):
            if self._changes.edited or self._placed.data is None:
                self._reread(held)
            return held
        return self._make(paths, generation)

    def _holds(self, paths: Sequence[Any], generation: Hashable) -> bool:
        held = self._set
        assert held is not None  # sync asks once a set was made
        if self._changes.structural or not self._tracked:
            return False
        if generation is not None and paths is self._source and generation == self._generation:
            return True
        kept = held.paths
        return len(paths) == len(kept) and all(map(operator.is_, paths, kept))

    def _reread(self, held: LightSet) -> None:
        """Read again the rows of the lights a value of was set on or that moved"""
        changes = self._changes
        rows = set(changes.edited)
        changes.edited.clear()
        if self._placed.data is None:
            # A light has moved where the matrix its holder holds is not the one it was read with.
            rows.update(n for n, moved in enumerate(map(operator.is_not, (each.data for each in self._holders),
                                                        self._matrices))
                        if moved)
            self._placed.data = True
        if not rows:
            return
        paths = held.paths
        for n in sorted(rows):
            self._matrices[n] = paths[n].transformMatrix()
            held.values[n] = self._value(paths[n], self._matrices[n])
            held._place(n, held.values[n])  # noqa: SLF001 the table is the set's writer
        held._revised(rows)  # noqa: SLF001 the table is the set's writer

    def _value(self, path: Any, matrix: Any) -> Any:
        node = path[-1]
        return self._read(node, matrix) if self._read is not None and shades(node) else None

    def _make(self, paths: Sequence[Any], generation: Hashable) -> LightSet:
        """A set for `paths`, with what a later frame is compared with and every node watched"""
        before = self._set
        changes = self._changes
        # A row nothing was set on and that has not moved is read as it was.
        same = (before is not None and len(paths) == len(before.paths)
                and all(map(operator.is_, paths, before.paths)))
        edited = changes.edited
        changes.edited = set()
        changes.structural = False
        rows = [_Row(changes, n, path[-1]) for n, path in enumerate(paths)]
        for row in rows:
            shapestate.watch(row, row.node)  # type: ignore[arg-type]  # a holder is anything with clear()
        matrices = [path.transformMatrix() for path in paths]
        holders = [matrix_holder(path) for path in paths]
        if before is not None and same:
            values = [kept if n not in edited and matrix is was else self._value(path, matrix)
                      for n, (path, matrix, kept, was) in enumerate(
                          zip(paths, matrices, before.values, self._matrices, strict=True))]
        else:
            values = [self._value(path, matrix) for path, matrix in zip(paths, matrices, strict=True)]
        self._rows, self._holders, self._matrices = rows, holders, matrices
        # A path whose matrix is not held cannot be told from one that moved, so its set is made again.
        self._tracked = None not in holders
        self._placed.data = True
        for holder in holders:
            if holder is not None and holder not in self._depended:
                self._depended.add(holder)
                self._placed.depend_holder(holder)
        self._source, self._generation = paths, generation
        self._set = LightSet(paths, values)
        return self._set
