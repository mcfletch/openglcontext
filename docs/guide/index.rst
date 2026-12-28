.. _guide:

Rendering guide
===============

.. rst-class:: introduction

This guide describes how the engine draws a frame with ``api='vulkan'``. ``api='webgpu'`` draws with the same pass,
``DevicePass`` in ``OpenGLContext/passes/device/devicepass.py``.

Each chapter covers one family of passes: the problem they solve and the mathematics behind it, the textures, buffers and shaders they
use, with excerpts from the source, the measured cost, the alternatives (the engine's OpenGL passes and techniques the engine does not
use), commands to try, and references. The figures are captures of the engine's own targets, read through
:doc:`the debug targets <performance>`.

.. toctree::
   :maxdepth: 2
   :caption: Chapters

   frame
   geometry
   lighting
   reflections
   global-illumination
   media
   ray-scene
   temporal
   post
   animation
   performance

.. toctree::
   :maxdepth: 2
   :caption: Working on the passes

   new-pass
   simplifications
   glossary
   bibliography
