"""Shader source for desktop OpenGL: the engine's GLSL 330 core text, unchanged.

The engine's shaders are written as GLSL 330 core, which a desktop driver compiles as
written.  :func:`translate` is the text step every backend has, and for desktop GL it
returns its input.
"""
from __future__ import annotations

from typing import Optional

__all__ = ['translate']


def translate(source: str, stage: Optional[str] = None) -> str:
    """``source``, which a desktop compiler takes as written; ``stage`` names the shader stage and is not needed."""
    return source
