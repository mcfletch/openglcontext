"""Uniform buffers, block binding and loose uniforms on desktop OpenGL.

See :mod:`OpenGLContext.backends.common.uniforms`, which holds the implementation over a binding.
"""
from __future__ import annotations

from typing import Any, ClassVar

from OpenGL import GL

from OpenGLContext.backends.common import uniforms as common

__all__ = ['KIT', 'UniformBuffer', 'bind_blocks', 'foreign_setter', 'set_foreign', 'set_sampler_units']


class UniformBuffer(common.UniformBuffer):
    """The storage of one block as a ``GL_UNIFORM_BUFFER`` over ``OpenGL.GL``."""

    api: ClassVar[Any] = GL


#: Block binding and loose uniforms over ``OpenGL.GL``.
KIT = common.UniformKit(GL)
bind_blocks = KIT.bind_blocks
set_sampler_units = KIT.set_sampler_units
foreign_setter = KIT.foreign_setter
set_foreign = KIT.set_foreign
