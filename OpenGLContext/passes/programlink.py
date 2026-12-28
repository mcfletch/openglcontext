"""Linking the engine's programs, and the record of those with a geometry stage.

:func:`link_program` compiles preprocessed sources, adding what a draw shared between several views needs.  Which
programs of a context have a geometry stage is recorded, for :func:`release_geometry_stage_hold`.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Optional

from OpenGLContext import contextresources
from OpenGLContext.passes.shadersource import (
    geometry_input_defines, geometry_stage_source, inject_defines, vertex_routing_source,
)
from OpenGLContext.render import blocks, programs
from OpenGLContext.render.device import ShaderStage

__all__ = [
    'forget_geometry_stage', 'has_geometry_stage', 'link_program', 'record_geometry_stage',
    'release_geometry_stage_hold',
]


#: The programs with a geometry stage, by GL name, for each context that linked one.
_GEOMETRY_STAGE: dict[Optional[contextresources.ContextKey], set[int]] = {}


def record_geometry_stage(program: int) -> None:
    """Record that ``program`` of the current context has a geometry stage."""
    _GEOMETRY_STAGE.setdefault(contextresources.context_key(), set()).add(int(program))


def has_geometry_stage(program: int) -> bool:
    """Whether ``program`` of the current context was recorded as having a geometry stage."""
    return int(program) in _GEOMETRY_STAGE.get(contextresources.context_key(), ())


def forget_geometry_stage(program: int) -> None:
    """Drop the record of ``program`` of the current context, as it is deleted."""
    _GEOMETRY_STAGE.get(contextresources.context_key(), set()).discard(int(program))


@contextresources.on_context_lost
def _forget_geometry_stages() -> None:
    """Drop the dying context's names, which the next context issues again."""
    _GEOMETRY_STAGE.pop(contextresources.context_key(), None)


def release_geometry_stage_hold(names: Iterable[Optional[int]]) -> None:
    """Bind each of `names` that has a geometry stage, then none

    Mesa keeps the program bound after one with a geometry stage alive,
    deleted or not, until a program with a geometry stage is bound again; a
    pass deleting its programs binds those first, so every one it deletes
    goes.
    """
    staged = [int(name) for name in names if name and has_geometry_stage(name)]
    for name in staged:
        programs.use_program(name)
    if staged:
        programs.use_program(0)


def link_program(vert_source: str, frag_source: str, validate: bool = True,
                 views: int = 0, strategy: str = 'geometry',
                 position: str = 'vPosition',
                 geometry_source: Optional[str] = None) -> int:
    """The name of a program compiled and linked from preprocessed sources.

    ``views`` of two or more compiles it for a shared draw of that many views,
    the fragment stage told ``MULTIVIEW_VIEWS`` and the ``ViewBlock`` pointed
    at its binding. ``position`` is the vertex stage's eye-space position,
    which a geometry stage projects to each view. ``strategy`` says how a
    draw reaches them: ``'geometry'``
    adds a geometry stage generated from the vertex shader, which sends each
    triangle to the views in ``viewMask`` (see
    :func:`OpenGLContext.passes.shadersource.geometry_stage_source`);
    ``'vertex'`` compiles the vertex stage to route each instanced copy to a
    view in ``viewList`` (see
    :func:`OpenGLContext.passes.shadersource.vertex_routing_source`).
    ``geometry_source`` is a program's own geometry stage, for a program not
    compiled for several views.
    """
    stages: list[tuple[ShaderStage, str]] = []
    if geometry_source is not None and not views:
        stages.append((ShaderStage.GEOMETRY, geometry_source))
    if views:
        from OpenGLContext.multiview.strategy import MultiviewCapabilities
        capabilities = MultiviewCapabilities.detect()
        if strategy == 'vertex':
            vert_source = vertex_routing_source(
                vert_source, views, capabilities.vertex_extension or '')
        else:
            geometry = geometry_stage_source(vert_source, views, capabilities.gl_version,
                                             position=position)
            vert_source = inject_defines(
                vert_source, geometry_input_defines(vert_source))
            stages.append((ShaderStage.GEOMETRY, geometry))
        frag_source = inject_defines(frag_source, ['#define MULTIVIEW_VIEWS %d' % views])
    stages.insert(0, (ShaderStage.VERTEX, vert_source))
    stages.append((ShaderStage.FRAGMENT, frag_source))
    program = programs.create_program(
        programs.stage_description(*stages),
        blocks=blocks.view_block_registry(views) if views else None, validate=validate).id
    if views or geometry_source is not None:
        record_geometry_stage(program)
    return program
