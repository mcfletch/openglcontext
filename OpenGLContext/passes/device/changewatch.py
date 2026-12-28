"""A count of the changes to what the static store's shapes are drawn from, so that a frame in which none was made asks
nothing of them.

A shape the store holds is drawn from its place (the transforms above it), its
:class:`~OpenGLContext.passes.device.framedraws.Static` (its geometry, appearance and the nodes those hold) and the
textures' pictures.  :class:`Changes` counts a signal from any of the nodes of a held shape's path or pictures, and a
:class:`StaticHolder` counts the clearing of a static; a frame whose count is the one the last answered for, over the
same shapes, finds the entries it found.

A node that chooses which of its children is drawn (a ``Switch``, a LOD node) and chooses another changes which shapes
the walk has and nothing the shapes it keeps are drawn from: it is not counted either, and a walk that differs from the
last in the shapes under it is patched (:meth:`~OpenGLContext.passes.device.framedraws.Settled.patched`).

A transform of a path that has one of its own fields set has moved the shapes under it and changed nothing they are
drawn from: :class:`Changes` names it in :meth:`~Changes.take_moved` and does not count it, so that a frame in which
some shapes moved asks for the places of the shapes under those transforms and nothing of the rest.  The module names no
graphics API.
"""
from __future__ import annotations

import weakref
from collections.abc import Callable, Iterable
from typing import Any

from pydispatch import dispatcher
from vrml import cache
from vrml.vrml97 import nodetypes

from OpenGLContext.scenegraph.switch import SWITCH_CHANGE_SIGNAL

__all__ = ['Changes', 'StaticHolder', 'Stamp', 'SPARE_IDS']

#: The ids :class:`Changes` holds over twice those of its last rebuild before it is :meth:`~Changes.overgrown`.
SPARE_IDS = 256


def _sets_a_value(signal: Any) -> bool:
    """Whether ``signal`` is a field that holds no nodes being set, deleted or routed to, which is how a transform is
    moved.
    """
    return (
        isinstance(signal, tuple)
        and len(signal) == 2
        and signal[0] in _VALUE_SIGNALS
        and not getattr(signal[1], 'nodes', 0)
    )


_VALUE_SIGNALS = frozenset({'set', 'del', 'route'})


class Stamp:
    """A count that rises where the nodes of the paths it watches have sent a signal since it was last read.

    Work that is made from where some nodes stand and what their fields say (the levels of the LOD nodes of a scene, the
    zones' places) is the same while the count is.  A signal of any kind counts, as a transform's field set and a zone's
    do, but for a node that chose another child (``SWITCH_CHANGE_SIGNAL``), which changes no place and no field.  A
    stamp is made by :meth:`Changes.stamp`, which keeps the senders of the signals until a stamp is read or watches
    something else, so that a signal costs the same however many stamps there are.
    """

    def __init__(self, changes: Changes) -> None:
        self._changes = changes
        self._count = 0
        # Ids, as in Changes: a node that has gone leaves its id, which a node made later may take, and a signal from
        # that one is then counted for nothing.
        self._ids: set[int] = set()

    @property
    def count(self) -> int:
        """The count now."""
        self._changes.settle()
        return self._count

    def heard(self, senders: set[int]) -> None:
        """Count once where any of ``senders``, the ids of nodes, is watched."""
        if not self._ids.isdisjoint(senders):
            self._count += 1

    def watch_path(self, path: Iterable[Any]) -> None:
        """Count the signals the nodes of ``path`` send from now on, the last among them."""
        self._changes.settle()
        self._ids.update(id(node) for node in path)

    def watch(self, nodes: Iterable[Any]) -> None:
        """Count the signals ``nodes`` send from now on."""
        self._changes.settle()
        self._ids.update(id(node) for node in nodes)

    def forget(self) -> None:
        """Count the signals of no node; the paths are watched again by :meth:`watch_path`."""
        self._changes.settle()
        self._ids.clear()


class Changes:
    """The count of changes to the nodes watched; every signal any node sends is looked at, and counted where its sender
    is one of them.

    A transforming node watched as part of a path (:meth:`watch_path`) that has a field other than its children set is
    not counted: it is named in :meth:`take_moved`.
    """

    def __init__(self) -> None:
        self.generation = 0
        # Ids, not nodes: a node that has gone leaves its id, which a node made later may take, and a signal from that
        # one is then counted for nothing.
        self._ids: set[int] = set()
        self._placing: set[int] = set()
        #: How many ids the last :meth:`rebuild` left.
        self._kept = 0
        self._moved: weakref.WeakSet[Any] = weakref.WeakSet()
        self._stamps: weakref.WeakSet[Stamp] = weakref.WeakSet()
        #: The ids of the senders of the signals no stamp has been told of.
        self._sent: set[int] = set()
        # A tap is called with the signal and the sender and no argument matching, which a receiver of every signal pays
        # on each one; a pydispatcher without taps connects it.
        tap = getattr(dispatcher, 'tap', None)
        if tap is not None:
            tap(self._signal)
        else:
            dispatcher.connect(self._signal, signal=dispatcher.Any, sender=dispatcher.Any)

    def stamp(self) -> Stamp:
        """A new :class:`Stamp`, which counts the signals of the paths it is told to watch for as long as the caller
        holds it.
        """
        self.settle()
        made = Stamp(self)
        self._stamps.add(made)
        return made

    def settle(self) -> None:
        """Tell the stamps of the signals sent since the last call."""
        if self._sent:
            sent, self._sent = self._sent, set()
            for stamp in self._stamps:
                stamp.heard(sent)

    def watch(self, nodes: Iterable[Any]) -> None:
        """Count the signals ``nodes`` send."""
        self._ids.update(id(node) for node in nodes)

    def watch_path(self, path: Iterable[Any]) -> None:
        """Watch the nodes of ``path``, the transforming ones as places: a value set on one is a move and not a change.
        """
        for node in path:
            ident = id(node)
            self._ids.add(ident)
            if isinstance(node, nodetypes.Transforming):
                self._placing.add(ident)

    def __len__(self) -> int:
        """How many nodes' ids are watched."""
        return len(self._ids)

    def overgrown(self) -> bool:
        """Whether enough ids have been added since the last :meth:`rebuild` to be worth dropping those of nodes that
        are gone.
        """
        return len(self._ids) > 2 * self._kept + SPARE_IDS

    def rebuild(self, watch: Callable[[], None]) -> None:
        """Watch no node, then those ``watch()`` watches, which are all that are still drawn from.

        An id stays after its node has gone, so a scene whose nodes come and go is rebuilt as it grows.
        """
        self._ids.clear()
        self._placing.clear()
        watch()
        self._kept = len(self._ids)

    def take_moved(self) -> list[Any]:
        """The transforming nodes watched that were moved since the last call."""
        moved, self._moved = list(self._moved), weakref.WeakSet()
        return moved

    def bump(self) -> None:
        """Count a change."""
        self.generation += 1

    def _signal(self, signal: Any = None, sender: Any = None, **_named: Any) -> None:
        if signal == SWITCH_CHANGE_SIGNAL:
            return
        ident = id(sender)
        self._sent.add(ident)
        if ident not in self._ids:
            return
        if ident in self._placing and _sets_a_value(signal):
            self._moved.add(sender)
        else:
            self.generation += 1


class StaticHolder(cache.CacheHolder):
    """The holder of a shape's static, which counts the static being cleared where the static store has held the shape
    as it.

    A shape the store does not hold is asked again in every frame, so its static being made again changes nothing a kept
    walk has.
    """

    def __init__(self, client: Any, data: Any, key: Any, changes: Changes, held: Any) -> None:
        super().__init__(client, data, key, held)
        self.changes = changes

    def _count(self) -> None:
        # A holder cleared already has no data, and was counted then.
        if getattr(self.data, 'held', False):
            self.changes.generation += 1

    def clear(self, signal: Any = None, sender: Any = None) -> None:
        self._count()
        super().clear(signal, sender)

    def __call__(self, signal: Any = None, sender: Any = None) -> Any:
        self._count()
        return super().__call__(signal, sender)
