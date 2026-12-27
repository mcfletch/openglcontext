"""OpenGL ES 3.0 to 3.2, on the shader path.

Imports ``OpenGL.GLES3`` and no desktop binding.

It gives ``ShaderDialect``, the ES compile and the ES form of each call the
``gl`` backend makes.
"""
from OpenGLContext.backends.gles.backend import GLESBackend

__all__ = ['GLESBackend']
