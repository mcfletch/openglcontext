.. _rendering-apis:

Choosing a Graphics API
=======================

.. rst-class:: introduction

OpenGLContext draws with one of three graphics APIs: desktop OpenGL, OpenGL ES
or WebGPU. Desktop OpenGL is the default and has every feature of the engine.
OpenGL ES and WebGPU run the same scenes through the same scenegraph and render
passes, with the limits listed below. A program picks the API with an
environment variable, a field of its context definition, or ``--api`` on the
command line, and nothing else in the program changes.

The three APIs
--------------

Desktop OpenGL (``gl``)
   OpenGL 3.3 or later, core or compatibility profile, through PyOpenGL. This is
   the API the engine was written against and the one every window system makes.
   It is the only one with the fixed-function pipeline, hardware video encode
   and movie textures.

OpenGL ES (``gles``)
   OpenGL ES 3.0, 3.1 or 3.2, always on the shader path. The engine asks for the
   highest version the driver gives. The scenegraph, the passes and the shader
   text are the desktop ones, with the shader text rewritten for GLSL ES. Choose
   it for hardware and drivers that offer ES and no desktop OpenGL, and to test
   a program against what such a device runs.

WebGPU (``webgpu``)
   WebGPU through `wgpu <https://github.com/gfx-rs/wgpu>`_, which reaches
   Vulkan, Metal and Direct3D 12. A WebGPU context has a wgpu device and no GL
   context, and its shaders are WGSL files written for the engine. Choose it for
   a platform where Vulkan, Metal or Direct3D 12 is the better driver, or for a
   program that is limited by the time Python spends issuing draw calls: a
   frame costs less CPU time on WebGPU (:ref:`rendering-apis-speed`).

Installing
----------

Desktop OpenGL and OpenGL ES need nothing beyond the core install and a window
system (:doc:`backends`). OpenGL ES needs the platform's EGL and OpenGL ES
libraries, which Mesa and GPU vendor drivers provide on Linux. WebGPU needs the
``webgpu`` extra:

.. code-block:: bash

   pip install "OpenGLContext[webgpu]"

The extra installs ``wgpu``, ``rendercanvas`` and ``glfw``. ``glfw`` is the
window a WebGPU context presents into; a WebGPU program that writes pictures to
files needs only ``wgpu``. Without the extra, ``import OpenGLContext`` and
every desktop OpenGL and OpenGL ES program work as they do with it, and making a
WebGPU context raises :py:class:`~OpenGLContext.render.device.DeviceUnavailable`
with the install command in its message. ``OpenGLContext[all]`` includes the
extra.

Selecting
---------

Three settings choose the API, and the first of them that names one is used:

1. ``api`` in a context definition, or as a keyword of the context.
2. ``--api`` on the command line of ``oglc-view``, ``oglc-x3d``,
   ``oglc-terrain``, ``oglc-mirrors`` and ``oglc-lod``, which sets
   ``OPENGLCONTEXT_API`` and the definition's ``api`` for that run.
3. ``OPENGLCONTEXT_API``, which is ``gl``, ``gles`` or ``webgpu``.

With none of them the API is ``gl``.

.. code-block:: python

   from OpenGLContext.context import Context
   from OpenGLContext.contextdefinition import ContextDefinition

   class Game(Context):
       contextDefinition = ContextDefinition(api='gles', size=(1280, 720))

   Game.ContextMainLoop()

.. code-block:: bash

   OPENGLCONTEXT_API=webgpu python game.py
   oglc-view model.glb --api gles
   oglc-view model.glb --api webgpu --capture shot.png

A command of your own adds the option from :mod:`OpenGLContext.apioption`:
``add_api_argument(parser)`` declares it, ``apply_api(options.api)`` makes it
the API of the process, and ``definition_fields(options.api)`` gives the fields
to open the window with.

The API and the window system are separate choices. The window system supplies
the surface and the API draws into it:

.. list-table::
   :header-rows: 1
   :widths: 14 30 56

   * - ``api``
     - Window systems
     - Notes
   * - ``gl``
     - every one
     - Core or compatibility profile.
   * - ``gles``
     - ``egl``, ``glfw``
     - ``egl`` makes the context on a device with no window. ``glfw`` asks EGL
       for the context through GLFW.
   * - ``webgpu``
     - ``webgpu``, ``webgpu-glfw``
     - ``webgpu`` draws offscreen and reads the frame back. ``webgpu-glfw``
       presents into a GLFW window; ``windowsystem='glfw'`` with
       ``api='webgpu'`` selects it.

A definition that names a window system which cannot make its API is refused when
the context is made, with a message that names both. ``api='gles'`` and
``api='webgpu'`` have no compatibility profile, and ``profile='compatibility'``
with either is a ``ValueError``.

What each API draws
-------------------

The scenegraph, the materials, the lights and the cameras are the same for the
three. The table lists where the APIs differ.

.. list-table::
   :header-rows: 1
   :widths: 28 24 24 24

   * - Feature
     - ``gl``
     - ``gles``
     - ``webgpu``
   * - Profiles
     - core, compatibility
     - core
     - core
   * - Fixed-function drawing (``glBegin``, matrix stack, display lists)
     - compatibility profile
     - no
     - no
   * - Shader language
     - GLSL 330 core
     - GLSL ES 3.00 to 3.20, from the same source
     - WGSL
   * - Lights, shadows, bloom, image-based light, transmission, order-independent transparency
     - yes
     - yes
     - yes
   * - Terrain, vegetation, particles, Gaussian splats, volumes, overlay UI
     - yes
     - yes
     - yes
   * - Picture against desktop OpenGL
     - reference
     - 21 parity scenes, pixel-identical on llvmpipe
     - parity scenes within 1 of 255 for most, listed in the engineering reference
   * - Movie textures and hardware video recording
     - yes
     - no
     - not tested
   * - Colour write masks and stencil state
     - yes
     - yes
     - ``DeviceUnavailable``

Limits that matter when choosing:

- OpenGL ES draws wireframe and point shading, and the ``solid=False`` look of
  the teapot, as filled surfaces.
- OpenGL ES planar reflections draw one mirror view at a time, so a still scene
  with mirrors settles a few frames after it does on desktop OpenGL.
- OpenGL ES cannot read the depth of the default framebuffer. A pick with no
  selection buffer reports depth 1.0, and a stencil read raises
  ``DeviceUnavailable``.
- OpenGL ES has no multi-view strategy that routes views with
  ``gl_ViewportIndex``, so it draws each view in turn.
- A WebGPU frame draws the shapes whose geometry offers ``meshArrays()``, lines,
  points, text and the layers that have a WGSL renderer. A layer that makes GL
  objects of its own and has no renderer yet is skipped.
- The compute skeleton (``OPENGLCONTEXT_GPU_SKELETON``) runs on desktop OpenGL
  and OpenGL ES 3.1. WebGPU poses figures from the matrices the mixer computes on
  the CPU, which are the same pose to single precision.
- WebGPU lines are one pixel wide.
- On wgpu's OpenGL backend a surface with texture layers draws as its material, soft spot
  shadows filter over a fixed radius, a volume is not stopped by opaque surfaces and a
  depth-map ``RenderedTexture`` reads as the far plane. The other WebGPU features draw as
  they do on Vulkan (:ref:`webgpu-backends`).

:doc:`renderapi` is the engineering reference. It lists each WebGPU feature
with the rule it follows, and each place OpenGL ES differs.

.. _rendering-apis-speed:

Speed
-----

The timings below are from one machine, a Radeon 8060S through Mesa, 1280 by 720.
GL and ES frames are drawn through EGL; WebGPU frames through RADV.

CPU time of one frame is the time ``OnDraw`` takes to return, which is the time
Python spends walking the scene and issuing draws. A scene of 150 spheres
and a floor, drawn with no shadows:

.. list-table::
   :header-rows: 1
   :widths: 40 20 20

   * - Scene
     - ``gl``
     - ``webgpu``
   * - 150 spheres and a floor, CPU time of a frame
     - 1.53 ms
     - 1.20 ms

Desktop OpenGL frames were 2 to 3 times cheaper on the CPU once each shape's
draw state was kept between frames and the uniforms moved into blocks: 150
spheres took 4.35 ms before and 1.53 ms after, 500 mixed shapes 15.72 ms before
and 5.34 ms after, and 1500 spheres 34.46 ms before and 10.70 ms after.

The time to finish a frame, with the GPU idle before it, for spheres of one
radius and a floor under a sun (the shadow scenes use two 2048 pixel cascades):

.. list-table::
   :header-rows: 1
   :widths: 50 16 16

   * - Scene
     - ``gl``
     - ``webgpu``
   * - 150 spheres, no shadows
     - 4.95 ms
     - 1.14 ms
   * - 150 spheres, sun shadow
     - 8.42 ms
     - 3.13 ms
   * - 1500 spheres, no shadows
     - 49.73 ms
     - 9.84 ms
   * - 1500 spheres, sun shadow
     - 65.06 ms
     - 24.96 ms

Those frame times were taken before desktop OpenGL's per-shape cache and
uniform blocks, so the ``gl`` column is the older figure. OpenGL ES and desktop
OpenGL match on the same scene: 150 spheres with shadows took 12.3 ms on both.

WebGPU reaches the GPU through Vulkan or through wgpu's own OpenGL backend, and the two cost about the same on the CPU. The
CPU time of ``OnDraw`` and the wait for the GPU after it, for 150 spheres and a floor under a sun at 1280 by 720, on the
Radeon 8060S (the median of three alternating runs, each taken with the GPU idle):

.. list-table::
   :header-rows: 1
   :widths: 34 22 22 22

   * - Scene (CPU ms, then GPU wait ms)
     - ``gl``
     - ``webgpu`` on Vulkan (RADV)
     - ``webgpu`` on the OpenGL backend (radeonsi)
   * - no shadows
     - 1.59, 0.41
     - 0.80, 0.16
     - 0.91, 0.17
   * - sun shadow, two 2048 pixel cascades
     - 4.33, 2.38
     - 1.76, 0.66
     - 2.15, 1.73
   * - 3000 points, 200 lines and five texts
     - 3.28, 1.03
     - 1.08, 0.19
     - 1.22, 0.41
   * - bloom
     - 2.49, 1.31
     - 1.14, 0.38
     - 1.31, 0.34

On the CPU the OpenGL backend is 13 to 22% above Vulkan and desktop GL is 2.0 to 3.0 times Vulkan, so the difference between ``gl``
and ``webgpu`` is in the passes and not in the API under them. The GPU wait is within 0.25 ms of Vulkan's in three scenes and
2.6 times it with shadows.

Speed depends on the driver, the scene and the machine, and these tables are
numbers for one of each. The ``CAPTURE_STATS`` line of ``oglc-view --capture``
reports the frame rate of your own scene on each API.

Platforms
---------

Linux is the platform this has been run on.

- ``gl`` is the established path on Linux, Windows and macOS. The tables on this
  page are from Linux with Mesa (llvmpipe and radeonsi).
- ``gles`` has been run on Linux through EGL on Mesa, with llvmpipe and a
  Radeon, offscreen and in a GLFW window on Wayland. A platform whose only GL library is OpenGL ES, such as ANGLE on
  Windows, has not been run.
- ``webgpu`` has been run on Linux through wgpu with RADV (Vulkan on the Radeon)
  and lavapipe (Mesa's software Vulkan), and through wgpu's OpenGL backend on the
  Radeon. The adapter is chosen from ``OPENGLCONTEXT_WEBGPU_ADAPTER`` or the
  definition's ``webgpuAdapter``: ``hardware`` or ``software``, a backend
  (``vulkan``, ``opengl``, ``metal``, ``d3d12``) or part of an adapter's name,
  joined by ``:`` as in ``hardware:vulkan``. With neither set,
  ``LIBGL_ALWAYS_SOFTWARE`` selects software. Metal and Direct3D 12 have not been
  run.
- The path through a real GLFW window and wgpu's native surface has run on
  Wayland with a Radeon, and against wgpu's offscreen canvas. X11, resizing by
  hand, a scaled display and input events through it have not been run.
  Pictures written to files do not use it.

Windows and macOS follow from wgpu's own backends: Direct3D 12 or Vulkan on
Windows and Metal on macOS. Neither has been run. A program that fails or draws
differently there is reported at
`github.com/mcfletch/openglcontext <https://github.com/mcfletch/openglcontext>`_
with the output of ``oglc-view --api webgpu --capture shot.png`` on the model,
the adapter wgpu chose (it is logged at start-up) and the operating system.

Testing a program on each API
-----------------------------

``tests/unit/test_es_parity.py`` and ``tests/unit/test_webgpu_parity.py`` draw
scenes on desktop OpenGL and on the other API and compare the pictures.
``OPENGLCONTEXT_API=gles pytest`` runs the rendering tests of a suite on OpenGL
ES contexts, and :doc:`renderapi` describes the fixtures that make a context of
each API. ``oglc-view --capture`` with ``--api`` draws one frame through each,
and the ``CAPTURE_STATS`` line it prints ends with the API that drew it.
