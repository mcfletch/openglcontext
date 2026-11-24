"""Uniform buffers, block binding and loose uniforms on OpenGL ES.

See :mod:`OpenGLContext.backends.common.uniforms`, which holds the implementation over a binding.
"""
from __future__ import annotations

from typing import Any, ClassVar

from OpenGL import GLES3

from OpenGLContext.backends.common import uniforms as common

__all__ = ['KIT', 'UniformBuffer', 'bind_blocks', 'foreign_setter', 'set_foreign', 'set_sampler_units']


class UniformBuffer(common.UniformBuffer):
    """The storage of one block as a ``GL_UNIFORM_BUFFER`` over ``OpenGL.GLES3``."""

    api: ClassVar[Any] = GLES3


#: Block binding and loose uniforms over ``OpenGL.GLES3``.
KIT = common.UniformKit(GLES3)
bind_blocks = KIT.bind_blocks
set_sampler_units = KIT.set_sampler_units
foreign_setter = KIT.foreign_setter
set_foreign = KIT.set_foreign
