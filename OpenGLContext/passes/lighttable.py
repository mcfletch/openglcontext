"""The set of a scene's lights a pass keeps from frame to frame -- no GL

A scene of a thousand lights is asked the same questions every frame: which of
them shade, which cast shadows, which are texture projectors, what each reads.
:class:`LightTable` answers with the same :class:`LightSet` for as long as no
light has been added, removed, switched, edited or moved, so a question about the
lights is worked out once for each set (:meth:`LightSet.derived`) and a frame
that changes none of them does no work per light.

A light is edited when a field of its node, or of a node its fields hold, is set
(:func:`~OpenGLContext.passes.shapestate.watch`), which includes the glTF range
an animation writes through :mod:`OpenGLContext.loaders.gltf.animation`; it
is moved when the world matrix of its path is cleared in vrml's cache.
"""
from __future__ import annotations

import operator
import weakref
from collections.abc import Callable, Hashable, Sequence
from typing import Any

from OpenGLContext.passes import shapestate
from OpenGLContext.passes.pathanswers import matrix_holder
from OpenGLContext.scenegraph.textureprojector import is_projector
from vrml import cache
from vrml.x3d import nodes as x3dnodes

__all__ = ['LightSet', 'LightTable', 'shades', 'shading_lights']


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
    """The lights of a scene as they were while none of them changed

    A set is replaced, not edited: a frame that holds the set it was given
    last frame knows nothing about the lights has changed. :attr:`paths` are the
    paths to every light, in the scene's order.
    """

    __slots__ = ('_derived', 'paths')

    def __init__(self, paths: Sequence[Any]) -> None:
        self.paths = tuple(paths)
        self._derived: dict[Hashable, Any] = {}

    @property
    def shading(self) -> list[Any]:
        """The paths of the lights that are on and shade surfaces (:func:`shading_lights`)"""
        return self.derived('shading', lambda: shading_lights(self.paths))  # type: ignore[no-any-return]  # the memo is typed Any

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


class _Edited:
    """The holder cleared by a field set on any light of the table"""

    __slots__ = ('__weakref__', 'edited')

    def __init__(self) -> None:
        self.edited = True

    def clear(self, signal: Any = None, sender: Any = None) -> None:
        self.edited = True


class _Stand:
    """What the table's holder of moved lights is made for, so the cache keeps it as long as the table does"""

    __slots__ = ('__weakref__',)


class LightTable:
    """Answers the :class:`LightSet` of the lights a frame is given, the same one while nothing about them changed

    A frame that changes nothing costs a few reads however many lights there are: the
    path generation the caller names, a flag a field set on any light raises, and a holder
    built on every light's matrix holder that vrml's cache clears when any of them is.
    """

    def __init__(self) -> None:
        self._set: LightSet | None = None
        self._watch = _Edited()
        self._stand = _Stand()
        #: Cleared by vrml's cache when the matrix of any light's path is (:meth:`~vrml.cache.CacheHolder.depend_holder`).
        self._placed = cache.CACHE.holder(self._stand, True, 'light table')
        self._source: Any = None
        self._generation: Any = None
        self._holders: list[Any] = []
        self._matrices: list[Any] = []
        self._nodes: list[Any] = []
        self._tracked = True
        self._depended: weakref.WeakSet[Any] = weakref.WeakSet()

    def sync(self, paths: Sequence[Any], generation: Hashable = None) -> LightSet:
        """The set of the lights at `paths`, which is the one answered before where none has changed since

        `generation` is anything that is the same from one frame to the next while the paths
        are the same ones in the same order, a pass's count of the changes to its paths; with
        it, the paths are not compared one by one.
        """
        held = self._set
        if held is not None and self._holds(paths, generation):
            return held
        return self._make(paths, generation)

    def _holds(self, paths: Sequence[Any], generation: Hashable) -> bool:
        held = self._set
        assert held is not None  # sync asks once a set was made
        if self._watch.edited or self._placed.data is None or not self._tracked:
            return False
        if generation is not None and paths is self._source and generation == self._generation:
            return True
        kept = held.paths
        return len(paths) == len(kept) and all(map(operator.is_, paths, kept))

    def _make(self, paths: Sequence[Any], generation: Hashable) -> LightSet:
        """A set for `paths`, with what a later frame is compared with and every node watched"""
        self._watch.edited = False
        self._nodes = [path[-1] for path in paths]
        for node in self._nodes:
            shapestate.watch(self._watch, node)  # type: ignore[arg-type]  # a holder is anything with clear()
        self._matrices = [path.transformMatrix() for path in paths]
        self._holders = [matrix_holder(path) for path in paths]
        # A path whose matrix is not held cannot be told from one that moved, so its set is made again.
        self._tracked = None not in self._holders
        self._placed.data = True
        for holder in self._holders:
            if holder is not None and holder not in self._depended:
                self._depended.add(holder)
                self._placed.depend_holder(holder)
        self._source, self._generation = paths, generation
        self._set = LightSet(paths)
        return self._set
