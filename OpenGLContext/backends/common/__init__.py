"""Pure Python the backends share.

Nothing here imports a graphics API.  A backend may import its own API binding
and this package, and never another backend, so the GL and GLES backends share
logic through these modules and stay independent of each other.

It holds the draws recorded into a render pass of the device interface,
shader text parsing, draw-buffer and pixel arithmetic, depth probe shaders,
the driver's limit names, uniform ring arithmetic, and, over a binding the
backend hands in, the buffer, texture, sampler, vertex array and program
objects, draw verbs and meshes, render targets, fences, timer queries and
the pipeline state cache. ``family.FamilyBackend`` is what the ``gl`` and
``gles`` backend objects subclass, and ``programbinaries`` keeps linked
programs as the driver's binaries (docs/diskcache.rst).
"""
