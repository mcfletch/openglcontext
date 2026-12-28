"""Shadow casters in a mesh pool drawn with one multi-draw call for each pool

A shadow depth pass writes the depth of every caster through the position-only program, so it needs of a mesh its
positions and the light-space modelview it is placed with. The meshes of one pool share a vertex array, and a
caster's modelview goes to the draw records (:mod:`OpenGLContext.passes.drawruns`), which the depth program reads by
``gl_DrawID``: the casters of a pool are one call, in place of a draw and three uniform writes for each. Casters that
are not in a pool are left to the caller.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from OpenGLContext.passes import drawruns
from OpenGLContext.passes.instancing import set_cull_state
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render.device import FrontFace, IndexFormat, PrimitiveTopology

__all__ = ['MINIMUM', 'draw_depth_runs']

#: The fewest casters in pools that are drawn from records: below it each is drawn alone.
MINIMUM = 4


def _slot_of(node: Any, owner: Any) -> Any:
    """Where the geometry of the shape ``node`` is in a mesh pool, None for a shape the depth pass draws through
    ``Shape.Render``
    """
    geometry = getattr(node, 'geometry', None)
    find = getattr(geometry, 'depth_slot', None)
    return None if find is None else find(owner)


def draw_depth_runs(owner: Any, shader: Any, depth_program: int, casters: Sequence[Any],
                    modelviews: np.ndarray) -> list[int]:
    """Draw the casters that are in a mesh pool with the records of their light-space modelviews; the indices of
    ``casters`` not drawn

    ``casters`` are render records whose shape is ``record[5]``, and ``modelviews`` the ``(n, 4, 4)`` modelview of each.
    The depth program is bound and has its projection set.
    """
    everyone = list(range(len(casters)))
    if len(casters) < MINIMUM or not owner.depthRunsOn(shader, depth_program):
        return everyone
    uploads = getattr(owner, 'uploads', None)
    if uploads is not None and uploads.over:
        return everyone
    pools: dict[int, tuple[Any, list[int], list[Any]]] = {}
    left: list[int] = []
    for index, record in enumerate(casters):
        slot = _slot_of(record[5], owner)
        if slot is None:
            left.append(index)
            continue
        held = pools.get(id(slot.pool))
        if held is None:
            held = pools[id(slot.pool)] = (slot.pool, [], [])
        held[1].append(index)
        held[2].append(slot)
    drawn = sum(len(held[1]) for held in pools.values())
    if drawn < MINIMUM:
        return everyone
    order = [index for held in pools.values() for index in held[1]]
    packed = drawruns.pack_draw_records(np.asarray(modelviews)[order], None, [0] * len(order))
    base = owner.appendDrawRecords(packed)
    if base is None:
        return everyone
    # What Shape.Render does before a caster, once: the program's switches name no skin, no water and no queued draw.
    if hasattr(shader, 'repeatState'):
        shader.repeatState = None
    forget = getattr(shader, 'forget_draw_state', None)
    if forget is not None:
        forget()
    flush = getattr(shader, 'flushDraws', None)
    if flush is not None:
        flush()
    if hasattr(shader, 'set_wave'):
        shader.set_wave(None, 0.0, spacing=0.0)
    if hasattr(shader, 'set_skinning'):
        shader.set_skinning(None)
    # A group drawn before this left its own program bound; the projection is the light's and the modelview comes from
    # the records.
    shader.use_depth()
    shader.set_matrices(np.asarray(modelviews)[order[0]], owner.projection, program=depth_program)
    # A shadow pass culls no face (PBRMesh._wants_cull), whichever way a caster is wound.
    set_cull_state(owner, False, FrontFace.CCW)
    backend = render_backend.current_gl()
    first = base
    bound = None
    try:
        for pool, indices, slots in pools.values():
            bound = pool.vao
            bound.bind()
            shader.set_record_draws(first, depth_program)
            counts, firsts, bases = drawruns.slot_arguments(slots)
            backend.multi_draw_elements(PrimitiveTopology.TRIANGLE_LIST, counts, firsts, IndexFormat.UINT32, bases)
            first += len(indices)
    finally:
        shader.set_record_draws(None, depth_program)
        if bound is not None:
            bound.unbind()
            # A vertex array the program's draws from records believe is bound is not.
            if hasattr(shader, '_replay_vao'):
                shader._replay_vao = None
    return left
