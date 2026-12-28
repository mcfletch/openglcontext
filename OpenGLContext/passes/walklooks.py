"""What each path of a walk is drawn with, asked of the shapes a frame draws

The order of a frame's opaque shapes groups them by the material and appearance they
are drawn with, by the parts of the lit program they need and by whether their
appearance sets its own blend or depth state. A level holds hundreds of paths and a
view draws a tenth of them, so :class:`WalkLooks` holds the answers as columns of the
walk and works out a path's the first time a frame draws it. A frame that draws the
paths it drew before reads the columns and asks no shape.

The answers follow from a shape's state, so the walk's next table carries the columns
(:meth:`WalkLooks.forgetting`) with the entries of the shapes whose states changed
marked unknown, and starts from none where a change names no shape. No GL.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Optional

import numpy

from OpenGLContext.scenegraph import rendermodes

__all__ = ('WalkLooks',)

#: The ceiling on the distinct appearance groups a table keeps, as a multiple of its paths, beyond which a table
#: carried to the next walk starts afresh so that appearances nothing draws are not held.
GROUP_ROOM = 2


class WalkLooks:
    """Each path's appearance group, blend or depth state and lit program parts, asked for as the paths are drawn

    ``groups`` numbers the distinct ``(material, appearance)`` pairs and ``needs`` the distinct sets of lit
    program parts (None for a geometry drawn by a program of its own); a path's columns hold those numbers.
    """

    __slots__ = ('_groups', '_group_at', '_known', '_moded_at', '_needs', '_needs_at', '_needs_list')

    def __init__(self, count: int) -> None:
        self._groups: dict[Any, int] = {}
        self._needs: dict[Optional[frozenset[str]], int] = {}
        self._needs_list: list[Optional[frozenset[str]]] = []
        self._known = numpy.zeros(count, dtype=bool)
        self._group_at = numpy.zeros(count, dtype=int)
        self._moded_at = numpy.zeros(count, dtype=bool)
        self._needs_at = numpy.zeros(count, dtype=int)

    def known(self, index: int) -> bool:
        """Whether the path at ``index`` has been asked and not forgotten"""
        return bool(self._known[index])

    def forgetting(self, indices: Sequence[int]) -> WalkLooks:
        """These columns with the paths at ``indices`` marked unknown, for the table of the next walk"""
        if len(self._groups) > GROUP_ROOM * len(self._known) + 16:
            return WalkLooks(len(self._known))
        carried = WalkLooks.__new__(WalkLooks)
        carried._groups, carried._needs, carried._needs_list = self._groups, self._needs, self._needs_list
        carried._known = self._known.copy()
        carried._group_at, carried._moded_at, carried._needs_at = (
            self._group_at.copy(), self._moded_at.copy(), self._needs_at.copy())
        carried._known[list(indices)] = False
        return carried

    def of(self, rows: Any, nodes: Sequence[Any]) -> tuple[Any, Any, Any, list[Optional[frozenset[str]]]]:
        """The group, whether the appearance has modes, and the program parts of the paths ``rows``, whose nodes are
        ``nodes``

        The program parts are numbers into the list this answers last, which is shared by every answer of the table.
        """
        from OpenGLContext.passes.shaderfeatures import shape_needs  # noqa: PLC0415 shaderfeatures reads the scenegraph this module is imported from
        for row in rows[~self._known[rows]].tolist():
            node = nodes[row]
            appearance = getattr(node, 'appearance', None)
            own = getattr(getattr(node, 'geometry', None), 'drawsOwnProgram', False)
            group = self._groups.setdefault((getattr(appearance, 'material', None), appearance), len(self._groups))
            needs = None if own else shape_needs(node)
            if needs not in self._needs:
                self._needs[needs] = len(self._needs_list)
                self._needs_list.append(needs)
            self._group_at[row] = group
            self._moded_at[row] = bool(rendermodes.has_modes(appearance))
            self._needs_at[row] = self._needs[needs]
            self._known[row] = True
        return self._group_at[rows], self._moded_at[rows], self._needs_at[rows], self._needs_list
