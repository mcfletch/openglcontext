"""The engine's uniform blocks, each with the binding point every program reads it at.

The GLSL declaration of a block is in the shader that uses it and its member names and
order match the fields here; the backend checks the size of each block against the driver
when it links a program, and ``tests/unit/test_uniform_programs.py`` checks every member.
A binding point belongs to one block for every program, so a buffer bound once serves each
program that declares the block.
"""
from __future__ import annotations

from OpenGLContext.render.device import UniformField, UniformType
from OpenGLContext.render.uniforms import LOCAL_BINDINGS, BlockRegistry

__all__ = ['OVERLAY', 'REGISTRY']

#: Binding 0 and 1 are the view table and the material block, which their passes bind.
REGISTRY = BlockRegistry()


# -- local blocks: bound by their owner before each draw, at a point other local blocks share ------

#: ``ui/draw.py``: the size of the surface the overlay draws in, in pixels.
OVERLAY = REGISTRY.define('OverlayBlock', LOCAL_BINDINGS, [
    UniformField('viewport', UniformType.VEC2),
])
