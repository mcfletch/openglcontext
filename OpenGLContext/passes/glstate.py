"""The program in use and the scissor box, put back however a block ends, and the fixed-function matrices.

A draw that uses a program of its own or narrows the scissor has to put each back whether it
finishes or raises part way: left behind, scissoring clips the next view. Each manager here
sets the state on entry and restores what was there before on exit, in a ``finally``::

    from OpenGLContext.passes import glstate

    with glstate.program(name), glstate.scissor(x, y, width, height):
        draw()

The program that was in use is asked of the current backend on entry, unless the caller
already knows it and passes ``restore=``, which a draw issued once per node does to keep the
query off its path. A draw into a render target of its own begins a pass on the target
(:mod:`OpenGLContext.render.targets`), which puts the framebuffer and viewport back as it ends.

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
    glLoadMatrixd,
    glLoadMatrixf,
    glMultMatrixd,
    glMultMatrixf,
)

from OpenGLContext.render import programs as render_programs
from OpenGLContext.render import state as render_state

__all__ = [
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
