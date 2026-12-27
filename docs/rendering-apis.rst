.. _rendering-apis:

Choosing a Graphics API
=======================

.. rst-class:: introduction

OpenGLContext draws with one of four graphics APIs: Vulkan, desktop OpenGL,
OpenGL ES or WebGPU. Vulkan is the default on Windows and Linux, and desktop
OpenGL on macOS and everywhere else (:ref:`rendering-apis-default`). All four
run the same scenes through the same scenegraph. A program that calls OpenGL
itself declares ``api = 'gl'`` (:ref:`rendering-apis-declaring`). A program
picks the API with an environment variable, a field of its context definition,
or ``--api`` on the command line, and nothing else in the program changes.

The four APIs
-------------

Vulkan (``vulkan``)
   Vulkan 1.3 through :py:mod:`OpenGL.vk`, with the WebGPU raster pass or by ray
   tracing. A Vulkan context has a device and no GL context. See :doc:`vulkan`.

Desktop OpenGL (``gl``)
   OpenGL 3.3 or later, core or compatibility profile, through PyOpenGL. This is
   the API the engine was written against and the one every window system makes.
   It is the only one with the fixed-function pipeline and hardware video encode.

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

.. _rendering-apis-layers:

The layers
----------

The scenegraph and the render passes are written once. They draw through the
protocols of ``OpenGLContext.render``, which import no graphics API, and the
context's backend answers them. A backend is the code of one API: the ``gl``,
``gles`` and ``webgpu`` packages of ``OpenGLContext.backends`` each import their
own binding, and ``common`` holds the pure Python that ``gl`` and ``gles`` share.
A window system makes the surface and the device or context the API draws into.

.. mermaid::

   flowchart TB
       app["Application, demos, games"]
       sg["Scenegraph and render passes<br/>scenegraph/, passes/"]
       ctx["Context<br/>context.backend, context.windowsystem"]
       render["render/<br/>protocols, enums, RenderCapabilities,<br/>Backend, Activation, the api registry"]
       subgraph backends["backends/"]
           common["common/<br/>kits for the GL family, no API import"]
           gl["gl/<br/>imports OpenGL.GL"]
           gles["gles/<br/>imports OpenGL.GLES3"]
           wgpub["webgpu/<br/>backend object, draws, pipelines, targets"]
           windowing["windowing/<br/>EGL, GLX, WGL, CGL, GLUT, Tk"]
       end
       rapi["renderapi/webgpu/<br/>WebGPUDevice, imports wgpu"]
       ws["windowsystem/<br/>glfw, glut, pygame, tk, wx, egl, wgl,<br/>webgpu, webgpu-glfw"]
       driver["Drivers<br/>OpenGL, OpenGL ES, Vulkan, Metal, Direct3D 12"]
       app --> sg
       app --> ctx
       sg --> render
       ctx --> render
       ctx --> ws
       render -. "current(), for_api()" .-> backends
       sg -. "WebGPU pass modules" .-> wgpub
       gl --> common
       gles --> common
       gl --> driver
       gles --> driver
       ws --> windowing
       windowing --> driver
       ws --> rapi
       rapi --> driver

An API outside the engine fills the same places from its own distribution: its
backend class and its window system, registered by name
(:ref:`rendering-apis-registering`). :doc:`adding-a-graphics-api` lists what
each part contains.

Installing
----------

Vulkan needs the loader (``libvulkan1`` on Debian and Ubuntu; part of the
graphics driver on Windows), a Vulkan 1.3 driver (``mesa-vulkan-drivers`` on
Linux for AMD and Intel GPUs) and a PyOpenGL with :py:mod:`OpenGL.vk`. Without
them a context that names no API draws with desktop OpenGL.
:ref:`Requirements <vulkan-requirements>` lists what single features need.
Desktop OpenGL and OpenGL ES need nothing beyond the core install and a window
system (:doc:`backends`). OpenGL ES needs the platform's EGL and OpenGL ES
libraries, which Mesa and GPU vendor drivers provide on Linux. WebGPU needs
Python 3.11 or newer and the ``webgpu`` extra:

.. code-block:: bash

   pip install "OpenGLContext[webgpu]"

The extra installs ``wgpu``, ``rendercanvas`` and ``glfw``. ``glfw`` is the
window a WebGPU context presents into; a WebGPU program that writes pictures to
files needs only ``wgpu``. Without the extra, ``import OpenGLContext`` and
every desktop OpenGL and OpenGL ES program work as they do with it, and making a
WebGPU context raises :py:class:`~OpenGLContext.render.device.DeviceUnavailable`
with the install command in its message. ``OpenGLContext[all]`` includes the
extra. On Python 3.10, which ``wgpu`` does not support, both extras install
without it and a WebGPU context raises the same exception.

Selecting
---------

Three settings choose the API, and the first of them that names one is used:

1. ``api`` in a context definition, or as a keyword of the context.
2. ``--api`` on the command line of ``oglc-view``, ``oglc-x3d``,
   ``oglc-terrain``, ``oglc-mirrors`` and ``oglc-lod``, which sets
   ``OPENGLCONTEXT_API`` and the definition's ``api`` for that run.
3. ``OPENGLCONTEXT_API``, which is the name of a registered API: ``gl``, ``gles``,
   ``webgpu``, or one a package registers (:ref:`rendering-apis-registering`).

A context class can narrow the choice; see :ref:`rendering-apis-declaring`.

With none of them the API is the platform's default. A name is lower case in the registry and
either case is accepted, in the field and in the variable. A name that is
not registered is a ``ValueError`` in the field, listing the registered names.
In the variable it is logged once, as a warning that names
``OPENGLCONTEXT_API`` and the registered names, and the API is the default.

The variable is read the first time anything asks for the default API, by one
function, :func:`OpenGLContext.render.api.default_api`: the definition's default,
a thread that builds objects before any context exists and a command line all
get the same answer. A later edit of ``os.environ`` is not read.
``renderoptions.set_env('OPENGLCONTEXT_API', 'gles')`` sets the variable and
makes the next ask read it again; ``apply_api`` calls it.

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

.. _rendering-apis-selection-flow:

From the settings to a context, in the order the engine takes them:

.. mermaid::

   flowchart TD
       cli["--api on a command line:<br/>apply_api() sets OPENGLCONTEXT_API,<br/>definition_fields() sets api"]
       start["Context(definition)"] --> field{"definition.api given?"}
       cli -.-> field
       field -->|yes| name["api name"]
       field -->|no| env{"OPENGLCONTEXT_API names<br/>a registered API?"}
       env -->|yes| name
       env -->|no| dflt["the default: vulkan on Windows and Linux, else gl;<br/>gl where Vulkan is unusable"]
       dflt --> name
       name --> settle["settle(): the name is in the registry,<br/>core profile unless the API has a compatibility profile"]
       settle -->|"not registered"| verr["ValueError"]
       settle --> backend["for_api(name): import the backend package"]
       backend -->|"will not import"| dun["DeviceUnavailable<br/>with the install text"]
       backend --> act["Activation(backend).enter()"]
       act --> choose["chooseWindowSystem(): definition.windowsystem,<br/>OPENGLCONTEXT_BACKEND, the API's own window system,<br/>defaultcontext.txt, else the first that<br/>imports and lists the API"]
       choose --> serves{"window system lists<br/>the API in apis?"}
       serves -->|no| wun["WindowSystemUnavailable"]
       serves -->|yes| open["WindowSystem.open(definition)"]
       open -->|"no context or device"| aun["APIUnavailable"]
       open -->|opened| ready["context.backend, context.windowsystem"]
       dun --> fb{"apiFallback<br/>has another?"}
       wun --> fb
       aun --> fb
       fb -->|yes| nextname["definition.api = the next name"]
       nextname --> settle
       fb -->|no| fail["the error raised, or one APIUnavailable<br/>giving each reason where apiFallback is set"]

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

A window system lists the APIs it makes contexts for in its ``apis`` attribute, and
the table is what the engine's own window systems declare. A definition that names a
window system which cannot make its API is refused when the context is made, with
a message that names both and lists the window systems that can. With no
window system named, the choice skips the ones that do not serve the API, so
``api='gles'`` with GLFW missing is an error that says so, and never a GLUT window
that cannot make an ES context. ``api='gles'`` and ``api='webgpu'`` have no
compatibility profile, and ``profile='compatibility'`` with either is a
``ValueError``.

``OPENGLCONTEXT_BACKEND`` names a window system, not an API; ``OPENGLCONTEXT_BACKEND=gles``
is refused with a message that points at ``OPENGLCONTEXT_API``. For ``webgpu`` the
variable and the definition's ``windowsystem`` name a GL toolkit and the context
opens the WebGPU window system for it: ``glfw`` opens ``webgpu-glfw``. With
neither set a WebGPU context draws offscreen.

.. _rendering-apis-default:

The default
-----------

Where no definition, command line or environment variable names an API, a
context draws with Vulkan on Windows and Linux and with desktop OpenGL on every
other platform. Such a context opens a window as a desktop OpenGL one does, on
the same toolkit (``OPENGLCONTEXT_BACKEND``, the saved preference, else the
first that imports).

It takes ``gl`` instead, and logs one warning naming the reason, where:

* there is no Vulkan loader, no :py:mod:`OpenGL.vk`, or no Vulkan 1.3 device;
* every Vulkan device is a CPU rasteriser, or ``LIBGL_ALWAYS_SOFTWARE`` is set.
  ``OPENGLCONTEXT_VULKAN_ADAPTER=software`` keeps Vulkan on its rasteriser;
* the window system in use makes no Vulkan contexts (GLUT, and a toolkit with no
  Vulkan window system installed), or the device or surface cannot be made.

It also takes ``gl``, without a warning, where the definition has
``profile='compatibility'`` (``OPENGLCONTEXT_PROFILE=compatibility`` included)
or ``renderer='vrml97'`` in the definition or environment. A context class that
overrides ``Render``, which only the OpenGL passes call, takes ``gl``. A class
that declares no API is warned to declare ``api = 'gl'``.

A program that records itself to video reads the frame through OpenGL, and
declares ``api = 'gl'`` too (:doc:`recording`).

A **named** API is never replaced: ``api='vulkan'``, ``--api vulkan`` or
``OPENGLCONTEXT_API=vulkan`` raise where Vulkan cannot open. A named
``api='vulkan'`` with no window system named draws offscreen.

Calls to OpenGL on a Vulkan context reach no GL context. PyOpenGL reports no
error for most of them: a function that makes an object answers ``0``. A program
that calls OpenGL declares ``api = 'gl'``. An exception raised from ``OnInit``
on a Vulkan context carries a note saying so.

.. _rendering-apis-fallback:

Requiring an API and preferring one
-----------------------------------

A named ``api`` requires: where the API cannot run, the context raises. Every such error
derives from :py:class:`~OpenGLContext.render.device.APIUnavailable`, which is a
``RuntimeError``: the binding or package will not import
(:py:class:`~OpenGLContext.render.device.DeviceUnavailable`, with the install
command in its message), no adapter or driver gives a device
(``DeviceUnavailable``), or no installed window system makes the API's contexts
(:py:class:`~OpenGLContext.windowsystem.WindowSystemUnavailable`). A program that
catches ``APIUnavailable`` catches all of them.

``apiFallback`` prefers. It is a list of APIs to try, in order, where ``api`` is
unavailable:

.. code-block:: python

   ContextDefinition(api='gles', apiFallback=['gl'], size=(1280, 720))

The context opens with the first API that works, and ``context.contextDefinition.api``
names it; the window system named by the definition is tried for each. Only
``APIUnavailable`` moves on to the next API; any other error is raised. Where every API
fails, the error is an ``APIUnavailable`` whose message gives each API's reason.
With an empty list, the default, a named ``api`` is a requirement and the platform's default falls back as above. Each name in the list is checked when the
definition is resolved, as ``api`` is.

.. _rendering-apis-declaring:

Declaring what a program draws with
-----------------------------------

A program that runs on some APIs and not others says so on its context class:

.. code-block:: python

   class MyContext(BaseContext):
       api = 'gl'                        # calls desktop OpenGL itself

   class ShadedContext(BaseContext):
       supportedAPIs = ('gl', 'gles')    # draws with GLSL shader nodes

``api`` is needed by a program that calls ``OpenGL.GL``, ``OpenGL.GLU`` or
``OpenGL.GLUT``, or that uses the compatibility profile. ``supportedAPIs`` is for
a program that runs on more than one API and not on all of them, such as one
with GLSL shader nodes. Both apply whichever
definition the context is made from, one passed to the constructor included, and
``api`` outranks ``supportedAPIs``.

.. list-table::
   :header-rows: 1
   :widths: 40 30 30

   * - What names an API
     - ``api = 'gl'``
     - ``supportedAPIs = ('gl', 'gles')``
   * - Nothing (the default is used)
     - ``gl``
     - the default if listed, else ``gl``; ``gl`` where the default is Vulkan and it is unusable
   * - ``OPENGLCONTEXT_API`` naming a declared API
     - that API
     - that API
   * - ``OPENGLCONTEXT_API`` naming another
     - ``gl``, with a warning
     - ``gl`` (the first listed), with a warning
   * - A definition or ``--api`` naming another
     - ``ValueError``
     - ``ValueError``

.. _rendering-apis-registering:

Registering an API
------------------

``gl``, ``gles`` and ``webgpu`` are registered by the engine; a distribution adds
another in the ``openglcontext.renderapis`` entry-point group, as a window
system is added in ``openglcontext.windowsystems``:

.. code-block:: toml

   [project.entry-points."openglcontext.renderapis"]
   vulkan = "oglc_vulkan:VulkanBackend"

The value names the backend class, a :class:`~OpenGLContext.render.backend.Backend`.
Nothing is imported until a context asks for the name; ``api='vulkan'``,
``OPENGLCONTEXT_API=vulkan`` and ``--api vulkan`` then select it. A backend whose
package will not import raises ``DeviceUnavailable`` carrying the import error.

What the engine must know without importing the backend is given as keywords
where the package registers in code at import, which an entry point cannot carry:

.. code-block:: python

   from OpenGLContext.plugins import RenderAPI

   RenderAPI(
       'vulkan', 'oglc_vulkan.VulkanBackend',
       install='pip install openglcontext-vulkan',
       windowsystem='vulkan',                 # opened where nothing else is named
       windowsystems={'glfw': 'vulkan-glfw'}, # opened for a GL toolkit the definition names
   )

``install`` is appended to the error for an API that will not import.
``compatibility=True`` marks an API with a fixed-function profile; every other API
takes the core profile. The window systems the API opens are registered
(``plugins.WindowSystem``) with ``apis = frozenset({'vulkan'})`` on the class.
The backend itself provides ``api``, ``drives_current_context`` (True where the API
draws through calls on the context current on the thread, as OpenGL does; False for
a device-driven API), the four context lifecycle calls (``context_key``,
``bind_context``, ``release_current_context``, ``forget_context``), ``read_driver``
and ``drawing_pass(context)``, the pass that draws a frame of a device-driven
context. :doc:`renderapi` has the reference, and :doc:`adding-a-graphics-api`
walks through a complete example.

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
   * - Temporal anti-aliasing and ``quality.renderScale`` (:ref:`temporal-aa`)
     - yes
     - yes where the context renders to RGBA16F
     - yes where the device reads depth texels
   * - Ambient occlusion and screen-space reflections (:ref:`ambient-occlusion`)
     - yes
     - yes with 8 draw buffers
     - no, drawn as off
   * - Mirror probes (:ref:`mirror-probes`)
     - yes
     - yes
     - drawn a view of the scene
   * - Movie textures (:ref:`x3d-movies`)
     - yes
     - no
     - yes, through host memory
   * - Hardware video recording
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
- A mirror that names a probe of its surroundings reflects the probe on desktop
  OpenGL and OpenGL ES. A WebGPU frame draws that mirror a view of the scene as
  it does any mirror and logs one warning.
- OpenGL ES cannot read the depth of the default framebuffer. A pick with no
  selection buffer reports depth 1.0, and a stencil read raises
  ``DeviceUnavailable``.
- OpenGL ES has no multi-view strategy that routes views with
  ``gl_ViewportIndex``, so it draws each view in turn.
- A WebGPU frame draws the shapes whose geometry offers ``meshArrays()``, lines,
  points, text and the layers that have a WGSL renderer. A layer that makes GL
  objects of its own and has no renderer yet is skipped.
- The compute skeleton (``OPENGLCONTEXT_GPU_SKELETON``) runs on desktop OpenGL,
  OpenGL ES 3.1 and WebGPU. On WebGPU it is three WGSL compute dispatches
  (``character/webgpuskeleton.py``) that write the joint palettes into the
  device's storage buffer. A device that allows fewer than ten storage buffers
  to a compute stage blends clips on the CPU and composes on the device.
- WebGPU lines are one pixel wide.
- The options of :ref:`lighting-backends` that a context cannot run are drawn as off, and the log says once which and why.
- ``drawing.temporalVisibility`` (:ref:`temporal-visibility`) leaves static shapes undrawn on desktop OpenGL and OpenGL ES,
  which have occlusion queries; a WebGPU frame draws every shape and the setting changes nothing.
- On wgpu's OpenGL backend a surface with texture layers draws as its material, soft spot
  shadows filter over a fixed radius, a volume is not stopped by opaque surfaces and a
  depth-map ``RenderedTexture`` reads as the far plane. The other WebGPU features draw as
  they do on Vulkan (:ref:`webgpu-backends`).

:doc:`renderapi` is the engineering reference. It lists each WebGPU feature
with the rule it follows, and each place OpenGL ES differs.

.. _rendering-apis-speed:

Speed
-----

The timings below are from one machine, a Radeon 8060S through Mesa, at 1280 by
720. GL frames are drawn through offscreen EGL and WebGPU frames through RADV
(Vulkan). The runs alternate between the APIs under a lock, with the GPU idle
before each.

CPU time of one frame is the time ``OnDraw`` takes to return, which is the time
Python spends walking the scene and issuing draws. The wait is the rest of the
frame until the GPU is done. The scene is 150 spheres and a floor with a still
camera:

.. list-table::
   :header-rows: 1
   :widths: 40 30 30

   * - Scene (CPU ms, then GPU wait ms)
     - ``gl``
     - ``webgpu`` on Vulkan (RADV)
   * - no shadows
     - 0.65, 0.18
     - 0.76 to 0.82, 0.14 to 0.17
   * - sun shadow
     - 0.86 to 0.88, 0.26 to 0.55
     - 1.56 to 1.58, 0.55 to 1.35
   * - points, lines, text
     - 0.89 to 1.26, 0.26 to 0.46
     - 1.07 to 1.08, 0.17
   * - bloom
     - 0.80 to 0.86, 0.32 to 0.54
     - 1.13 to 1.14, 0.35 to 0.50

With a moving camera the sun shadow scene waits 1.85 ms for the GPU on WebGPU
against 0.70 ms on ``gl``, and the points, lines and text scene costs 1.29 ms of
CPU on ``gl`` against 1.07 ms.

Frame time to the end of the GPU's work, for other scenes with a still camera
(the median frame in ms over five alternating runs; the figure for the figures
is the update and the draw together):

.. list-table::
   :header-rows: 1
   :widths: 50 16 16 18

   * - Scene
     - ``gl``
     - ``webgpu``
     - ``gl`` over ``webgpu``
   * - terrain, 4 layers
     - 0.71
     - 0.57
     - 1.25
   * - terrain, 4 layers, sun shadow
     - 0.89
     - 1.18
     - 0.76
   * - vegetation, 3,000 trees
     - 0.79
     - 0.81
     - 0.97
   * - vegetation, 3,000 trees, sun shadow
     - 1.01
     - 1.62
     - 0.62
   * - volume, maximum projection
     - 1.53
     - 0.93
     - 1.65
   * - water, river
     - 3.39
     - 1.53
     - 2.22
   * - water, lake to the horizon
     - 4.71
     - 1.64
     - 2.87
   * - splats, 200,000
     - 40.23
     - 35.92
     - 1.12
   * - 1000 skinned figures, GPU skeleton
     - 15.2
     - 30.7
     - 0.49

In the scenes measured, WebGPU is slower than ``gl`` under a sun shadow and for
crowds of skinned figures, and about as fast for vegetation and the overlay. It
is faster for terrain without shadows, volumes, water and splats.

Speed depends on the driver, the scene and the machine, and these tables are
numbers for one of each. The ``CAPTURE_STATS`` line of ``oglc-view --capture``
reports the frame rate of your own scene on each API.

Platforms
---------

Linux is the platform this has been run on.

- ``gl`` is the established path on Linux, Windows and macOS. The tables on this
  page are from Linux with Mesa (RADV and radeonsi).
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
