"""The bind groups a pass makes for textures it is given, kept while it goes on being given them."""
from __future__ import annotations

from collections.abc import Callable, Hashable
from typing import Generic, TypeVar

__all__ = ['KEPT_USES', 'RecentGroups']

Group = TypeVar('Group')

#: How many times the groups are asked for before one that none of them asked for is let go: some frames' worth.
KEPT_USES = 32


class RecentGroups(Generic[Group]):
    """Bind groups by what they were made for.

    A bind group holds its textures, and one of the size of the window is tens of megabytes. A group is therefore let
    go once the pass has asked for groups :data:`KEPT_USES` times without asking for it, as where a scene is replaced
    and the textures of its frames are made again.
    """

    def __init__(self) -> None:
        self._groups: dict[Hashable, tuple[Group, int]] = {}
        self._uses = 0

    def get(self, key: Hashable, make: Callable[[], Group]) -> Group:
        """The group of ``key``, which ``make()`` makes where there is none."""
        self._uses += 1
        # Taken out and put back, so that the least recently used is the first.
        held = self._groups.pop(key, None)
        group = make() if held is None else held[0]
        self._groups[key] = (group, self._uses)
        while (oldest := next(iter(self._groups))) != key and self._uses - self._groups[oldest][1] >= KEPT_USES:
            del self._groups[oldest]
        return group

    def clear(self) -> None:
        """Let every group go."""
        self._groups.clear()
