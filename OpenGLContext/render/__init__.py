"""What the engine calls to draw: the render device interface and the data it is described with.

Nothing in this package imports a graphics API.  :mod:`~OpenGLContext.render.device` holds
the device protocols and the enums and descriptions they take,
:mod:`~OpenGLContext.render.capabilities` what a device can do, and
:mod:`~OpenGLContext.render.backend` the object that stands for one API.  The
code that names an API's own calls and constants is in ``OpenGLContext.backends``.
See ``plans/RENDERING-BACKENDS.md``.
"""
