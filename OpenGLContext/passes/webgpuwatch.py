"""A count of the changes to what the static store's shapes are drawn from, so that a frame in which none was made asks nothing of them.

A shape the store holds is drawn from its place (the transforms above it), its :class:`~OpenGLContext.passes.webgpupass._Static`
(its geometry, appearance and the nodes those hold) and the textures' pictures.  :class:`Changes` counts a signal from any of the
nodes of a held shape's path or pictures, and a :class:`StaticHolder` counts the clearing of a static; a frame whose count is
the one the last answered for, over the same shapes, finds the entries it found.  The module names no graphics API.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from pydispatch import dispatcher
from vrml import cache

__all__ = ['Changes', 'StaticHolder']


class Changes:
    """The count of changes to the nodes watched; every signal any node sends is looked at, and counted where its sender is one of them."""

    def __init__(self) -> None:
        self.generation = 0
        # Ids, not nodes: a node that has gone leaves its id, which a node made later may take, and a signal from that one is then counted for nothing.
        self._ids: set[int] = set()
        dispatcher.connect(self._signal, signal=dispatcher.Any, sender=dispatcher.Any)

    def watch(self, nodes: Iterable[Any]) -> None:
        """Count the signals ``nodes`` send."""
        self._ids.update(id(node) for node in nodes)

    def bump(self) -> None:
        """Count a change."""
        self.generation += 1

    def _signal(self, signal: Any = None, sender: Any = None, **_named: Any) -> None:
        if id(sender) in self._ids:
            self.generation += 1


class StaticHolder(cache.CacheHolder):
    """The holder of a shape's static, which counts the shape's static being cleared."""

    def __init__(self, client: Any, data: Any, key: Any, changes: Changes, held: Any) -> None:
        super().__init__(client, data, key, held)
        self.changes = changes

    def clear(self, signal: Any = None, sender: Any = None) -> None:
        self.changes.generation += 1
        super().clear(signal, sender)

    def __call__(self, signal: Any = None, sender: Any = None) -> Any:
        self.changes.generation += 1
        return super().__call__(signal, sender)
