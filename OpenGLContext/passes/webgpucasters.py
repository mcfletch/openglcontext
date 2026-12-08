"""The single casters of a frame's shadow maps as columns, and what each map draws of them made over the whole column at once.

A caster that is not drawn instanced with others is one draw in every shadow map that sees it.  The pass holds the casters of
a frame as :class:`CasterColumns`: each one's world matrix, its box, the last words of its object block and which template draw
(its mesh, whether it is posed, clipped or waved) it is drawn as.  A map's draws are then the casters whose boxes are inside the
light's frustum, their model-views in the light's view made with one matrix product, and the object blocks written as one
array: :meth:`CasterColumns.seen` makes them in a few array operations whatever the number of casters.  It names no graphics API.
"""
from __future__ import annotations

from collections.abc import Hashable, Sequence
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.passes import webgpuscene, webgpushadow

__all__ = ['TAIL_BYTES', 'CasterColumns', 'Seen', 'object_stride']

#: The last bytes of an object block that a posed, clipped or waved caster keeps from its own block: the first joint, or the index of its state.
TAIL_BYTES = 12


def object_stride(uniform_alignment: int) -> int:
    """The bytes between two object blocks of a buffer a draw binds at a dynamic offset, for a device that aligns offsets to ``uniform_alignment``."""
    return -(-webgpuscene.OBJECT_BYTES // max(1, uniform_alignment)) * max(1, uniform_alignment)


class Seen(NamedTuple):
    """The casters of a set that one map sees: their rows in the set, the template draw of each, and their object blocks, ``stride`` bytes each."""

    rows: np.ndarray
    members: np.ndarray
    blocks: bytes


class CasterColumns:
    """The single casters of one frame's shadow maps, in the order they are drawn.

    ``templates`` are the distinct draws the casters are made from, in the order of their first caster; ``template_of[i]`` is the one
    row ``i`` is drawn as.  ``worlds`` are the ``(n, 4, 4)`` world matrices, ``boxes`` the ``(n, 8, 3)`` world-space corners of each caster's
    box, and ``tails`` the ``(n, 12)`` bytes a posed, clipped or waved caster's block ends in (zeros for another).
    """

    __slots__ = ('boxes', 'resolved', 'template_of', 'templates', 'tails', 'worlds')

    def __init__(self, templates: Sequence[Any], template_of: np.ndarray, worlds: np.ndarray, boxes: np.ndarray, tails: np.ndarray) -> None:
        self.templates = list(templates)
        self.template_of = np.ascontiguousarray(template_of, dtype=np.uint32)
        self.worlds = np.ascontiguousarray(worlds, dtype=np.float64).reshape(-1, 4, 4)
        self.boxes = np.ascontiguousarray(boxes, dtype=np.float64).reshape(-1, 8, 3)
        self.tails = np.ascontiguousarray(tails, dtype=np.uint8).reshape(-1, TAIL_BYTES)
        if not (len(self.template_of) == len(self.worlds) == len(self.boxes) == len(self.tails)):
            raise ValueError('every caster has a world, a box, a tail and a template')
        #: What the pass made of the templates for the state it last drew in, which it keeps here while that state holds.
        self.resolved: Any = None

    @classmethod
    def of(cls, casters: Sequence[tuple[Any, Hashable, np.ndarray, np.ndarray, bytes]]) -> 'CasterColumns':
        """The columns of ``(template, key, world, box corners, tail)`` for each caster, in order.

        ``template`` is the draw the caster is made from, taken as the template of every caster that has the same ``key``; ``tail`` is
        the last bytes of its object block, empty for a caster that keeps none of its own.
        """
        templates: list[Any] = []
        known: dict[Hashable, int] = {}
        template_of = np.empty(len(casters), dtype=np.uint32)
        tails = np.zeros((len(casters), TAIL_BYTES), dtype=np.uint8)
        for row, (template, key, _world, _box, tail) in enumerate(casters):
            at = known.get(key)
            if at is None:
                at = known[key] = len(templates)
                templates.append(template)
            template_of[row] = at
            if tail:
                tails[row] = np.frombuffer(tail[-TAIL_BYTES:], dtype=np.uint8)
        worlds = np.asarray([each[2] for each in casters], dtype=np.float64).reshape(-1, 4, 4)
        boxes = np.asarray([each[3] for each in casters], dtype=np.float64).reshape(-1, 8, 3)
        return cls(templates, template_of, worlds, boxes, tails)

    def __len__(self) -> int:
        return len(self.worlds)

    def seen(self, view: Any, projection: Any, stride: int) -> Optional[Seen]:
        """The casters whose boxes are in the frustum of ``view`` and ``projection`` (both row-vector), with their object blocks of ``stride`` bytes: the model-view in the light's view, and the tail.

        None where the map sees none.
        """
        if not len(self.worlds):
            return None
        rows = np.flatnonzero(webgpushadow.inside_frustum(self.boxes, view, projection))
        if not len(rows):
            return None
        blocks = np.zeros((len(rows), stride), dtype=np.uint8)
        matrices = np.matmul(self.worlds[rows], np.asarray(view, dtype=np.float64)).astype(np.float32)
        blocks[:, :64] = matrices.reshape(len(rows), 16).view(np.uint8)
        end = webgpuscene.OBJECT_BYTES
        blocks[:, end - TAIL_BYTES:end] = self.tails[rows]
        return Seen(rows, self.template_of[rows], blocks.tobytes())
