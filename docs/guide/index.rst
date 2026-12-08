.. _guide:

Rendering guide
===============

.. rst-class:: introduction

How the Vulkan device pass draws a frame: what each pass computes, what it reads and writes, why it is built the way it is, and how
to see, measure and change it. ``api='vulkan'`` and ``api='webgpu'`` share one pass, ``WebGPUPass`` in
``OpenGLContext/passes/webgpupass.py``; the chapters describe what is merged in it.

Each chapter takes one family of passes. It states the problem the passes solve and the mathematics behind it, follows the data through
the engine's textures, buffers and shaders with excerpts of the real source, gives the reasons for the design with measurements, compares
it with the alternatives (the engine's OpenGL passes and the techniques the engine does not use), and ends with commands to try and
references. The figures of each pass are captures of the engine's own targets, read through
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
