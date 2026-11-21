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

__all__ = ['DISPLAY', 'OVERLAY', 'REGISTRY', 'SKY']

#: Binding 1 is the material block and 2 the multiview table, which their passes bind and
#: declare in GLSL; binding 0 is not used.  The blocks below from 3 up are shared: every program
#: that declares one reads the buffer bound at its point, whichever module wrote it.
REGISTRY = BlockRegistry()

_F = UniformType.FLOAT
_I = UniformType.INT

#: The frame's display, read by every program that includes ``_tonemap_inc.glsl``:
#: ``passes.tonemapping.commit_display`` writes it.
DISPLAY = REGISTRY.define('DisplayBlock', 3, [
    UniformField('toneMapping', _I),
    UniformField('colorSpace', _I),
    UniformField('documentDisplay', _I),
    UniformField('exposure', _F),
])


# -- local blocks: bound by their owner before each draw, at a point other local blocks share ------

#: ``ui/draw.py``: the size of the surface the overlay draws in, in pixels.
OVERLAY = REGISTRY.define('OverlayBlock', LOCAL_BINDINGS, [
    UniformField('viewport', UniformType.VEC2),
])

#: ``scenegraph/hdrbackground.py``: the panorama sky's matrix and exposure.
SKY = REGISTRY.define('SkyBlock', LOCAL_BINDINGS, [
    UniformField('mvpMatrix', UniformType.MAT4),
    UniformField('skyExposure', _F),
    UniformField('hdrOutput', _I),
])
