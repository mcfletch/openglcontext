"""Desktop OpenGL: the core profile, and the compatibility profile's fixed-function pipeline.

Imports ``OpenGL.GL``.

It reads the driver, runs the text step, compiles, makes the immediate
calls, the depth probe, uniform buffers and block binding, lists extensions,
and holds the fixed-function state tables of ``debug/state.py``.
"""
from OpenGLContext.backends.gl.backend import GLBackend

__all__ = ['GLBackend']
