"""Framebuffer bindings, the program in use and the scissor box, put back however a block ends.

A draw that binds its own framebuffer, uses a program of its own or narrows the scissor
has to put each back whether it finishes or raises part way: left behind, scissoring clips
the next view and the offscreen framebuffer takes the next frame. Each manager here sets the
state on entry and restores what was there before on exit, in a ``finally``::

    from OpenGLContext.passes import glstate

    with glstate.program(name), glstate.bound_framebuffer(target):
        draw()

What was there before is asked of GL on entry (``glGetIntegerv``), unless the caller
already knows it and passes ``restore=``, which a draw issued once per node does to keep the
query off its path.

Depth, blending, culling, colour mask and stencil are pipeline state, set and scoped through
:mod:`OpenGLContext.render.state`: ``cache().scoped(state)`` applies a
:class:`~OpenGLContext.render.state.PipelineState` for a block and puts the previous one back
from what the cache remembers, with no query.

The OGC151 rule of ``openglcontext-checks`` reports a raw state change in draw code that no
``try/finally`` or manager restores (see ``docs/checks.rst``).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from typing import Optional

import numpy as np
from OpenGL.GL import (
    GL_DRAW_FRAMEBUFFER,
    GL_DRAW_FRAMEBUFFER_BINDING,
    GL_FRAMEBUFFER,
    GL_READ_FRAMEBUFFER,
    GL_READ_FRAMEBUFFER_BINDING,
    glBindFramebuffer,
    glGetIntegerv,
    glLoadMatrixd,
    glLoadMatrixf,
    glMultMatrixd,
    glMultMatrixf,
)

from OpenGLContext.render import programs as render_programs
from OpenGLContext.render import state as render_state

__all__ = [
    'bound_framebuffer',
    'load_matrix',
    'multiply_matrix',
    'program',
    'scissor',
]

def load_matrix(matrix: object) -> None:
    """Make `matrix` the current fixed-function matrix, in its own precision

    A path's and the compatibility pass's matrices are float64 and the core
    pass's camera-relative ones float32; each goes to the entry point of its
    own type (glLoadMatrixd or glLoadMatrixf), so neither is copied, and
    neither trips PyOpenGL's ERROR_ON_COPY.
    """
    found = np.asarray(matrix)
    if found.dtype == np.float32:
        glLoadMatrixf(found)
    else:
        glLoadMatrixd(np.asarray(found, dtype=np.float64))


def multiply_matrix(matrix: object) -> None:
    """Multiply the current fixed-function matrix by `matrix`, in its own precision"""
    found = np.asarray(matrix)
    if found.dtype == np.float32:
        glMultMatrixf(found)
    else:
        glMultMatrixd(np.asarray(found, dtype=np.float64))


#: The binding query of each framebuffer target.
_BINDINGS = {
    GL_DRAW_FRAMEBUFFER: GL_DRAW_FRAMEBUFFER_BINDING,
    GL_READ_FRAMEBUFFER: GL_READ_FRAMEBUFFER_BINDING,
}


def _integers(name: int) -> list[int]:
    """The integers ``glGetIntegerv(name)`` answers."""
    return [int(value) for value in np.asarray(glGetIntegerv(name)).ravel()]


@contextmanager
def bound_framebuffer(framebuffer: int, target: int = GL_FRAMEBUFFER,
                      restore: Optional[int] = None) -> Iterator[None]:
    """``framebuffer`` bound to ``target`` for the block, the previous binding after.

    ``GL_FRAMEBUFFER`` binds both the draw and the read target, and both are
    put back as they were, which may be two different framebuffers.
    ``restore`` names the framebuffer to bind afterwards instead of asking.
    """
    targets = ((GL_DRAW_FRAMEBUFFER, GL_READ_FRAMEBUFFER)
               if target == GL_FRAMEBUFFER else (target,))
    if restore is None:
        before = [(one, _integers(_BINDINGS[one])[0]) for one in targets]
    else:
        before = [(one, int(restore)) for one in targets]
    glBindFramebuffer(target, framebuffer)
    try:
        yield
    finally:
        for one, previous in before:
            glBindFramebuffer(one, previous)


@contextmanager
def program(name: int, restore: Optional[int] = None) -> Iterator[None]:
    """Program ``name`` in use for the block, the previous one after it.

    ``restore`` names the program to use afterwards instead of asking, as a
    node does with the pass's own record of the program it has bound.
    """
    previous = render_programs.current_program() if restore is None else int(restore)
    render_programs.use_program(name)
    try:
        yield
    finally:
        render_programs.use_program(previous)


def scissor(x: int, y: int, width: int, height: int) -> AbstractContextManager[None]:
    """Drawing clipped to a rectangle for the block; the test and box put back after it."""
    return render_state.scissor(x, y, width, height)
