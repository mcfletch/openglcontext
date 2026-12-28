.. _backends:

Window Systems
==============

.. rst-class:: introduction

OpenGLContext draws into a window belonging to one of six GUI toolkits, into
a pbuffer with no window at all, or through WebGPU.  With three of the toolkits
the scene fills the window; the other three put a GL view inside an interface
built from ordinary widgets, for a tool with menus and panels around the view.
Every window system that makes OpenGL contexts creates a core-profile or a
compatibility-profile one, and every one provides the :ref:`window-level methods
<backend-capabilities>` listed below.

A :py:class:`~OpenGLContext.context.Context` *holds* its window system rather
than being one: ``context.windowsystem`` is a
:py:class:`~OpenGLContext.windowsystem.WindowSystem`, and ``context.window`` is
the toolkit's own window or widget.  Which window system is a field of the
context's definition.

The window system is one choice and the graphics API is another. The
:ref:`default API <rendering-apis-default>` is Vulkan on Windows and Linux, which
opens the Vulkan window system of the toolkit chosen here (``glfw`` opens
``vulkan-glfw``). Every GL toolkit's window system makes desktop OpenGL contexts;
``egl`` and ``glfw`` also make OpenGL ES contexts (``api='gles'``), and the
``webgpu`` and ``webgpu-glfw`` window systems make WebGPU contexts
(``api='webgpu'``) and nothing else. :doc:`rendering-apis` says how to
choose the API, with ``--api`` on the command line, ``OPENGLCONTEXT_API`` or the
definition's ``api`` field.

.. _choosing-a-window-system:

Choosing a window system
------------------------

``ContextDefinition.windowsystem`` names it, by the name it is registered
under.  A program writes one context class and says where it opens:

.. code-block:: python

   from OpenGLContext.context import Context

   class Viewer(Context):
       def OnInit(self):
           self.sg = Loader.load('world.glb')

   Viewer.ContextMainLoop(windowsystem='pygame', size=(800, 600))

The field is read once, as the context is built.  Left empty -- the default --
it is settled then, in this order:

1. ``OPENGLCONTEXT_BACKEND``, where it is set (see :doc:`Environment variables
   <environment>`).  A name set there that is not usable is an error, since the
   run asked for it.
2. The user's preference, ``defaultcontext.txt`` in their application-data
   directory, which ``Context.setDefaultContextType(name)`` and ``python -m
   OpenGLContext.bin.choosecontext`` write.  A preference that is not usable is
   logged and passed over.
3. The first window system that imports, in the order ``glfw``, ``glut``,
   ``pygame``, ``qt``, ``tk``, ``wx``, then any other registered one.  The
   windowless ones are never chosen this way.

``offscreen`` names whichever window system renders with no window on this
platform: ``wgl`` on Windows and ``egl`` everywhere else.  A name that is not
registered, or whose toolkit will not import, raises
:py:class:`~OpenGLContext.windowsystem.WindowSystemUnavailable` (a
``RuntimeError``) naming what was asked for, what is registered and the import
error.  :py:func:`OpenGLContext.windowsystem.choose` is the rule.

A class that needs one window system pins it, as it pins its profile:

.. code-block:: python

   class Baker(Context):
       windowSystemName = 'offscreen'    # never open a window

``windowSystemName`` is applied over the class's own ``contextDefinition`` and
under a definition passed to the constructor that names one.  Each toolkit's
module publishes a class pinned this way -- ``glfwcontext.GLFWContext``,
``pygamecontext.PygameContext``, ``tkcontext.TkContext``,
``wxcontext.wxContext``, ``eglcontext.EGLContext`` and so on -- and its
``*interactivecontext`` and ``*vrmlcontext`` modules name the same class.

The scene fills the window
--------------------------

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Window system
     - Runs on
     - Notes
   * - ``glfw``
     - Linux (X11 and Wayland), Windows, macOS
     - The test suite and the visual-regression captures run on it. Use it
       for core-profile and PBR work. ``pip install "OpenGLContext[glfw]"``
       installs the library.  ``context.window`` is GLFW's window handle.
   * - ``glut``
     - Linux (X11; XWayland under Wayland), Windows, macOS
     - freeglut, through the C library the system provides. On Windows,
       ``pip install PyOpenGL[glut]`` supplies it. The NeHe tutorials are
       written against it. freeglut has no Wayland backend of its own.
       ``context.window`` is GLUT's window id.
   * - ``pygame``
     - Linux (X11 and Wayland), Windows, macOS
     - SDL2's window, input and audio, for an application already built on
       Pygame. ``pip install "OpenGLContext[pygame]"``.  ``context.window``
       is the display surface.

A view inside an interface
--------------------------

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Window system
     - Runs on
     - Notes
   * - ``tk``
     - Linux (X11; XWayland under Wayland), Windows, macOS
     - Tkinter, through PyOpenGL's own ``OpenGL.Tk.GLFrame`` widget, so it
       imports nothing outside Python's standard library. Tcl/Tk itself is a
       system package, and several Linux distributions leave it out of a
       default Python install (``apt install python3-tk``).
       ``Context(windowsystem='tk', parent=someFrame)`` puts the view in a
       frame you built; ``context.window`` is the ``GLFrame``.
   * - ``wx``
     - Linux (X11 and Wayland, through GTK3), Windows, macOS
     - wxPython 4 (Phoenix) or newer.  ``context.window`` is a
       ``wx.glcanvas.GLCanvas``, made inside the ``parent`` given.  See
       :doc:`tutorials/legacy/wx_with_controls` and :ref:`the note on GTK3 <wx-gtk3>`.
   * - ``qt``
     - Linux (X11, and Wayland where the Qt build's platform plugin provides a
       drawable GL surface; otherwise ``QT_QPA_PLATFORM=xcb`` runs it through
       XWayland), Windows, macOS
     - Qt 6 through PySide6, from the separate :py:mod:`OpenGLContext_qt
       <OpenGLContext_qt>` distribution, which declares it in the
       ``openglcontext.windowsystems`` entry-point group.  ``context.window``
       is a ``QWindow``.  See :ref:`the notes on Qt <qt-backend>`.

Each takes the toolkit container to open inside as the context's ``parent``
keyword; a window system that makes windows of its own only refuses one.
:doc:`Embedding a view in an application <embedding>` covers what each needs.

.. rst-class:: technical

The Tk window system draws into ``OpenGL.Tk.GLFrame``, which creates a GL
context on the window Tk provides, through GLX on X11 and WGL on Windows. A Tk
window has no native handle until it is mapped, so ``OPENGLCONTEXT_HIDDEN`` is
applied by withdrawing the window once the context exists.  The window appears
briefly and then goes. Rendering and reading back are not affected, because
both use the back buffer. On a headless machine, run the X11-only window
systems under ``xvfb-run``.

.. _wx-gtk3:

wxPython, GTK3 and EGL
----------------------

wxPython on GTK3 creates its GL context through EGL rather than GLX, and on
X11 it may use either. No configuration is needed. PyOpenGL's Linux platform
loads both interfaces and checks which one owns the current context, then
routes calls to that API (:py:mod:`OpenGL.platform.linux`). Do not set
``PYOPENGL_PLATFORM`` for wxPython.

A wx canvas has no GL context to run ``OnInit`` in until the toolkit has
created its native window, which on GTK is after the constructor returns, so
the wx window system completes the context from the canvas's creation or its
first paint, whichever comes first.

``OPENGLCONTEXT_HIDDEN`` is not honoured by the wx window system on GTK. A
canvas that has not been shown there has no native window to make a context
current on, so the window is shown and a warning is logged. Use ``glfw`` for
headless capture.

.. _qt-backend:

Qt/PySide and the platform plugin
---------------------------------

The Qt window system is in the separate **OpenGLContext-qt** distribution. It
is registered under the name ``qt`` through its entry point, so once it is
installed ``windowsystem='qt'`` (or ``OPENGLCONTEXT_BACKEND=qt``) selects it.
It uses ``QWindow`` with its own ``QOpenGLContext`` rather than
``QOpenGLWidget``. Framebuffer 0 is therefore the screen, and every render path
(the bloom composite, the selection buffer's blit, the back-buffer read for a
screenshot) behaves as it does under GLUT and GLFW. Both profiles are
supported, and every ``ContextDefinition`` field that describes the window is
mapped to the Qt surface format.

.. code-block:: bash

   OPENGLCONTEXT_BACKEND=qt python your_script.py

Some Qt platform plugins return a context that is current on no drawable
surface. Every GL call then succeeds without error, and every frame is black.
The window system detects this at start-up and logs a message naming the
plugin.  Selecting another plugin usually fixes it:

.. code-block:: bash

   QT_QPA_PLATFORM=xcb OPENGLCONTEXT_BACKEND=qt python your_script.py

Limits of the Qt window system:

- ``accumulationBuffer`` does not exist in Qt 6. The window system reports it
  instead of ignoring it.

- ``OPENGLCONTEXT_HIDDEN`` is not supported. Qt's offscreen surfaces have no
  default framebuffer on the common EGL platforms, so use ``glfw`` for
  headless capture.

No window at all
----------------

A build machine, a rendering service or a batch job may need a context with no
window and no display server. Each platform provides this through its own
interface, and OpenGLContext has window systems for two of them:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Window system
     - Runs on
     - Notes
   * - ``egl``
     - Linux, and Android
     - :doc:`EGL <offscreen>` opens a GPU and renders to a pbuffer, with no
       display server, compositor or session.  On a machine with several EGL
       devices, such as a GPU and a CPU rasteriser, the application chooses
       one.
   * - ``wgl``
     - Windows
     - A pbuffer made through WGL.  It needs a driver that offers
       ``WGL_ARB_pbuffer`` and a window station with a desktop, which a
       service in session 0 has. Nothing appears on screen.
   * - —
     - macOS
     - CGL (:py:mod:`OpenGL.CGL`) can create a context with no window, but
       without a default framebuffer, so OpenGLContext has no windowless
       window system on macOS. Use a hidden window instead:
       ``OPENGLCONTEXT_HIDDEN=1`` with any of the window systems above.

``windowsystem='offscreen'`` asks for whichever of the two this platform has,
so a program that runs on several platforms names no toolkit.  On either, the
main loop draws the context's ``frameCount`` frames -- or as many as
``wantsMoreFrames()`` asks for -- and returns.  A frame drawn because
``wantsMoreFrames()`` asked for it is preceded by the work a windowed loop does
between events and the draw (the render queue, key repeats, ``OnIdle`` and the
frame hooks), so a viewer's scene loads and streams, and its camera moves, with
no window.  The first ``frameCount`` frames run none of it.  :doc:`Rendering offscreen
<offscreen>` covers choosing a device, what each needs, and what to do on a
platform with neither.

.. _es-context:

OpenGL ES
---------

``api='gles'`` asks the window system for an OpenGL ES 3 context.  The ``egl``
window system makes one on a device with no window, and ``glfw`` asks EGL for
one through GLFW's client API hints; every other window system refuses it when
the context is made, with a message naming it and the API.  The version is the
highest of 3.2, 3.1 and 3.0 the driver gives.  :doc:`renderapi` describes what an
ES context runs and what differs from desktop GL.

A process that makes ES contexts imports no desktop OpenGL module and loads no
desktop library, so it runs on a platform that has only OpenGL ES;
:ref:`renderapi-es-only` says what such a platform needs.

.. _webgpu-window-system:

WebGPU
------

``api='webgpu'`` draws with WebGPU instead of OpenGL.  The ``webgpu`` window
system makes a `wgpu <https://github.com/gfx-rs/wgpu>`_ device (through the
``wgpu`` package, which reaches Vulkan, Metal and Direct3D 12) and a colour and
a depth target of the definition's size, and there is no GL context at all.  It
renders offscreen: ``windowsystem.readFrame()`` returns the frame as a
``(height, width, 3)`` uint8 array, top row first, and the main loop draws the
context's ``frameCount`` frames and returns, as the ``egl`` window system does.

.. code-block:: python

   from OpenGLContext.context import Context

   context = Context(api='webgpu', size=(640, 360))
   context.OnDraw(force=1)
   picture = context.windowsystem.readFrame()

``OPENGLCONTEXT_API=webgpu`` makes it the default.  ``Context(api='webgpu', windowsystem='glfw')`` opens a window
instead (:ref:`webgpu-window`).  The definition takes the
core profile, since WebGPU has no other, and ``profile='compatibility'`` is an
error.  Only the ``webgpu`` and ``webgpu-glfw`` window systems make WebGPU
contexts, and they make nothing else.

wgpu's OpenGL backend uses EGL, and aborts the process on a thread that has a GLX
context current, as an X11 window has.  A device is made with that context
released for the search and current again afterwards; where the only adapter
left is the OpenGL backend's, making the device raises ``DeviceUnavailable``.  A
device of that backend made with no GLX context current has to be used with none:
install a Vulkan driver to use WebGPU beside GLX.  An EGL context, as an
offscreen window has, is likewise released for the search and current again
afterwards.

The adapter is chosen from ``OPENGLCONTEXT_WEBGPU_ADAPTER``, then the definition's
``webgpuAdapter`` field, and with both empty by ``LIBGL_ALWAYS_SOFTWARE``, so one
environment selects software rendering for both APIs.  The value is one or more
words joined by ``:``, each narrowing the choice:

.. list-table::
   :header-rows: 1
   :widths: 24 76

   * - Word
     - Adapters it keeps
   * - ``hardware``
     - integrated and discrete GPUs, and the GPUs of wgpu's OpenGL backend
   * - ``software``
     - CPU rasterisers: lavapipe, WARP, and llvmpipe through the OpenGL backend
   * - ``vulkan``, ``metal``, ``d3d12``
     - the adapters wgpu reaches through that backend
   * - ``opengl`` (also ``gl``, ``gles``)
     - the adapters of wgpu's OpenGL and OpenGL ES backends
   * - any other text
     - adapters whose device name contains it, in any case

``hardware:vulkan`` is the GPU through Vulkan, ``software:vulkan`` is lavapipe,
``hardware:opengl`` is the GPU through wgpu's OpenGL backend and ``vulkan:radv``
is the Vulkan adapter whose name contains ``radv``.  A backend named alone means
its hardware adapter.  With no backend named, a native backend's adapter comes
before the OpenGL backend's, so the default is the GPU through Vulkan, Metal or
Direct3D 12 where there is one.  An empty value is ``hardware``.  A machine with
no adapter that matches raises ``DeviceUnavailable`` naming what was asked for
and each adapter that exists with its type and backend.

.. code-block:: python

   Context(api='webgpu', webgpuAdapter='software:vulkan')

What the WebGPU pass draws: the triangles of every shape whose geometry offers
``meshArrays()``, lit by the engine's directional, point and spot lights and the
headlight, with metallic/roughness materials (a VRML97 ``Material`` as the GL
pass converts it), vertex colours, the base colour, metallic-roughness, normal,
occlusion, emissive and light maps of the material (:ref:`webgpu-material-maps`), and its
glTF extensions: clearcoat, sheen, specular, index of refraction, iridescence, anisotropy,
diffuse transmission, retroreflection and emissive strength (:ref:`webgpu-material-extensions`),
volume scatter (:ref:`webgpu-volume-scatter`), X3D layer stacks and several views (:ref:`webgpu-parts`), ``GeneratedCubeMapTexture`` and ``RenderedTexture`` (:ref:`webgpu-generated`), ``SpecularGlossinessMaterial``, ``MultiTexture`` and cube map and 3D texture layers, and texture projectors (:ref:`webgpu-texture-layers`),
a document's Material by X3D's lighting with the ``shading`` choices, light scope, ``TwoSidedMaterial`` and
``FillProperties`` (:ref:`webgpu-document-lighting`),
the context's exposure and tone curve, the bound ``Background`` of any kind (sky and ground
gradient, image sides, ``HDRBackground`` panorama, transparency;
:ref:`webgpu-backgrounds`) and ``Fog`` (linear and exponential, as X3D's equations are
applied to the displayed colour), ``IndexedLineSet`` (one pixel wide, per-vertex
or material colour, fogged), ``PointSet`` (squares sized as the GL pass sizes
points, from ``size`` and the attenuation of ``PointProperties``), ``Text`` in
the ``texture`` font (the GL pass's atlas of lines drawn by Pillow, in
``ScreenFontStyle`` too), blended shapes farthest first or order-independently (:ref:`webgpu-oit`), opaque shapes that draw alike as one instanced
draw (:ref:`instancing-webgpu`), glass (``transmission``, :ref:`webgpu-transmission`) and shadows.  Spot,
directional and point lights cast shadows from depth maps drawn before the
colour pass: a perspective map for a spot, ``shadowCascades`` orthographic
cascades fitted to the view for a sun (where the field is 0, one, and a second once the
frame rate holds above 90 frames a second; GL adds a third and a fourth where the device
reports the memory, which a WebGPU device does not), each with the GL pass's bias, 3 by 3 filtering,
normal offset, ``shadowIntensity``, ``shadowDistance`` fade and ``shadowsSoft``
(contact-hardening for a spot, a wider kernel for a sun); a point light, and a spot whose cone is wider than one perspective map
can hold, have a cube of six faces (:ref:`webgpu-point-shadows`); lines and points cast too, and the slots go to the lights that reach the view (:ref:`webgpu-shadow-casters`).  Up to four lights cast
at once, ``shadows`` and ``OPENGLCONTEXT_SHADOWS`` switch them off, and
``shadowMapResolution`` sets the map size (2048).  A scene's ``Viewpoint`` and
``NavigationInfo`` bind as they do for GL.  Image-based light follows GL's ``ibl``:
``off`` draws the flat ambient fill, ``analytic`` the studio sky, and ``full`` a
prefiltered probe of the scene's image-based light, a panorama, a face set or the
studio (:ref:`webgpu-environment-probe`).  ``auto`` is the probe on a hardware adapter
and the sky on a software one.  A document's own lighting draws no studio, and
``iblIntensity`` and ``iblStudioFill`` scale the light as they do on GL.  Bloom (``bloom`` and
``OPENGLCONTEXT_BLOOM``) draws the scene as linear HDR into a half-float target,
blurs what is brighter than 1 at half size (five horizontal and five vertical
passes) and composites it at strength 0.6 through the frame's tone curve and
encoding, as ``bloom.py`` does; a gradient sky and line and point colours keep
the colour they have without bloom.  The
lighting, camera, ambient fill and display settings are the GL pass's own, and
the picture matches desktop GL's to 1 of 255 for the scenes in
``tests/unit/backends/webgpu/test_webgpu_parity.py``.  A pointer event is resolved to the same shape and window depth as on GL
(:ref:`webgpu-picking`).

What it does not draw yet: line width and dashes (lines are one pixel wide), point textures, text in the other fonts, X3D's line and point nodes other than ``IndexedLineSet`` and ``PointSet``, the pieces of :ref:`webgpu-gaps`, and the overlay UI.  A
shape that needs one of these is drawn without it.  The screenshot key (F2), ``OnSaveImage``, the auto-exit capture
(``OPENGLCONTEXT_AUTO_EXIT_FRAMES`` with ``_CAPTURE_DIR`` and ``_CAPTURE_NAME``) and
the settle capture write the frame the window system reads back
(``readFrame()``), through :func:`OpenGLContext.capture.read_back_buffer`'s
``context`` argument.  A bounded run draws its frames in the window system's
loop and captures the last.

.. _backend-capabilities:

What every window system offers
-------------------------------

The same window-level methods are available on every context, whichever window
system it holds, so the choice of toolkit does not limit which engine features
an application can use.  Each is answered by the window system, and returns
``True`` if it took effect and ``False`` if the platform could not do it, so the
application can offer the user an alternative.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Method
     - What it does
     - Returns False on
   * - ``setPointerCapture(on)``
     - Hides the pointer and reports unbounded motion, which mouse-look needs.
     - A window system that does not give a client the pointer, such as Qt's
       Wayland plugin. Turning is then limited to the window.
   * - ``setPointerShape(name)``
     - Shows the pointer named in ``OpenGLContext.context.CURSORS``;
       ``''`` is the ordinary pointer. The overlay asks for the shape the
       control under the pointer wants; see :ref:`pointer-feedback`.
     - A shape the platform or its cursor theme has no picture for, which is
       left as it was; the offscreen window systems, which have no pointer;
       and, on GLUT, Tk, wxPython and Qt, any shape while mouse-look holds the
       pointer hidden. The overlay asks for none then.
   * - ``setFullscreen(on)``
     - Switches a live window to full screen and back, keeping its GL context.
     - A machine with no monitor attached, or a session with no window
       manager to handle the request.
   * - ``applyVSync()``
     - Turns waiting for the display's refresh on or off, following
       ``ContextDefinition.vsync``.
     - Qt and Pygame, where the swap interval is part of the surface format
       set when the context is created. The change is logged and takes effect
       in the next window. GLUT, Tk and wxPython use the platform's
       swap-control extension, and return False where there is none.
   * - ``pumpWindowEvents()``
     - Delivers the window system's queued events, for a program that runs
       its own loop instead of calling ``MainLoop``.
     - The offscreen window systems, which have none.
   * - ``releaseWindow()``
     - Releases the window and the GL objects in it.
     - Returns nothing.

To uncap the frame rate, call ``context.setVSync(False)``. It writes the field
and applies it. A headless capture needs this: a forced redraw blocks on a
buffer swap that nothing presents, so without it the capture draws one frame
and then waits indefinitely.

``getViewPort()`` returns the window's width and height as soon as the context
exists, before any events have been processed. A program that draws its first
frame before entering a loop gets a projection matrix, overlay scale and
picking ray of the right size: the window system reports the size of what is
drawn into (``drawableSize()``) as the context completes, in the pixels the
viewport counts, which on a scaled display are not the window's logical ones.

Every window system also:

- reports pointer motion to the movement sampler as it happens
  (``recordPointerMotion``);

- lets the context generate key-repeat where the platform delivers none;

- releases every held key when its window loses focus. No platform sends a
  key-up for a key that was down when focus moved elsewhere, and without the
  release the camera would keep moving. ``events.eventhandlermixin.HeldKeyMixin``
  implements this, and the window system builds the release as its own
  toolkit's event (``emitKey``).

See :doc:`Movement Modes & Navigation <navigation>`.

Each main loop has the same order: take the window system's queued events, run
the animation hook (``OnIdle``), then render once for the iteration, however
many events arrived. A burst of input therefore produces a single frame rather
than a render per event.  ``WindowSystem.loopIteration`` is that pass;
:ref:`looptrace <hud-loop>` times its phases, and the telemetry and stall
journals are closed when the loop ends.  The GLUT loop uses
``glutMainLoopEvent``; with a GLUT that lacks it, GLUT runs the loop itself.
Tk and Qt drive the pass from a toolkit timer, and wxPython from its idle
event.

An application that already has a main loop keeps it: the view goes into a
widget in the rest of the interface, and the host's loop drives the frames,
calling ``context.loopIteration()`` where its toolkit does not.
:doc:`Embedding a view in an application <embedding>` covers what Tk, Qt and wx
each need, with a sample program for each.

.. _fullscreen:

Filling the screen
------------------

Set ``ContextDefinition.fullscreen`` to open the window filling the screen. Its
default comes from ``OPENGLCONTEXT_FULLSCREEN``, and the settings screen offers
it under *Interface*.

.. code-block:: python

   from OpenGLContext.contextdefinition import ContextDefinition
   MyGame.ContextMainLoop(definition=ContextDefinition(fullscreen=True))

The window opens at the display's current resolution, so the video mode does
not change. A mode change is slow and rearranges the icons on every desktop
that display shows. To render at a different resolution, set the definition's
``size``.

``OPENGLCONTEXT_HIDDEN`` takes precedence. The platforms treat a full-screen
request as a request to show the window, so a hidden capture subprocess that
also went full screen would cover the display of whoever started the run.

``context.setFullscreen(True/False)`` switches a window that already exists,
keeping the GL context and everything loaded into it, and returns whether the
window system could do it. Every windowed one can. The settings screen's toggle
calls it, so a player can leave a full-screen game without restarting.

.. _top-level:

The context class
-----------------

:py:class:`OpenGLContext.context.Context` is the one context class.  It is
composed of mix-ins, each in its own module:

- :py:class:`~OpenGLContext.events.eventhandlermixin.EventHandlerMixin` -- the
  keyboard, mouse and timer event managers (see :ref:`Events and selection
  <events-and-selection>`);
- :py:class:`~OpenGLContext.move.viewplatformmixin.ViewPlatformMixin` -- the
  camera and the default navigation;
- :py:class:`~OpenGLContext.vrmlcontext.VRMLSceneMixin` -- ``load()`` and the
  font providers ``Text`` nodes draw with, loaded the first time one is drawn;
- :py:class:`~OpenGLContext.context.ContextCore` -- the definition, the window
  system, redraw scheduling, the render passes, picking and the frame loop.

An application subclasses ``Context`` and overrides ``OnInit``, ``Render``,
``OnIdle``, ``setupCallbacks`` and the other customisation points; none of the
toolkit's own methods are in its namespace.
:py:mod:`testingcontext <OpenGLContext.testingcontext>`'s ``getInteractive()``
answers ``Context`` for the tutorials, and ``getInteractive(name)`` the class
pinned to that window system.

.. _writing-a-window-system:

Writing a window system
~~~~~~~~~~~~~~~~~~~~~~~

A window system is a subclass of
:py:class:`OpenGLContext.windowsystem.WindowSystem`.  It is made with the
context it draws for, as ``self.context``, and provides:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Method
     - What it does
   * - ``open(definition, parent)``
     - Makes the window and its GL context from the resolved definition,
       current on this thread; answers whether ``OnInit`` can run now.  One
       that cannot calls ``context.completeInit()`` itself once it can.
   * - ``makeCurrent()``
     - Makes the GL context current and answers its handle
       (``self.glHandle()``), or None where there is no window.
   * - ``swap()``
     - Presents the finished frame.
   * - ``drawableSize()``
     - The size of what is drawn into, in pixels.
   * - ``release()``
     - Calls ``context.releaseContextResources(handle)`` with the GL context
       current, then destroys the window.  Twice is once.
   * - ``abandon()``
     - Destroys whatever ``open()`` made, without telling any cache.  The
       context calls it when ``open()`` or a later step of its construction
       raises, so it must cope with ``open()`` having stopped part-way.
       ``release()`` is usually the cache call followed by this.  The base
       class's does nothing, for a window system that makes no window.
   * - ``bindCallbacks()``
     - Connects the toolkit's input to methods of its own, which build the
       events in :py:mod:`OpenGLContext.events` with ``self.context`` and
       hand them to ``context.ProcessEvent`` or ``context.addPickEvent``.
   * - ``pump()``, ``running()``, ``mainLoop()``, ``run(contextClass, ...)``
     - The loop.  The defaults poll with ``pump()`` and render once per pass;
       a toolkit whose dispatcher owns the loop sets ``pollsEvents = False``
       and calls ``loopIteration()`` from a timer.  ``run`` makes an
       application object first where the toolkit needs one.

A program that opens GLFW windows of its own beside the engine's destroys them with
``OpenGLContext.windowsystem.glfwdestroy.destroy_window(glfw, window)``, which is what the
engine does with its own.  Under Wayland, GLFW 3.4 can crash in a later call when a message
from the compositor arrives for a window already destroyed; the function hides the window
and waits for those messages first.

and optionally ``setFullscreen``, ``setPointerCapture``, ``setPointerShape``,
``applyVSync``, ``resize`` (for a surface of fixed size), ``emitKey``,
``sharedContext`` and ``quit`` (answering False for a view inside somebody else's application).
``sharedContext()`` answers a second GL context that shares the window's buffers and
textures, for :py:class:`~OpenGLContext.gpuupload.UploadThread` to upload through on a
thread of its own; the base class answers None, and GLFW and EGL make one.  It is made on
the thread that owns the window, and destroyed by ``release()`` before the window's
context.
``OpenGLContext/windowsystem/glfw.py`` is the shortest complete one. A toolkit
with no relative-motion mode mixes in ``WarpedPointer`` from the same module
for mouse-look: it supplies ``pointerMiddle`` and ``warpPointer``, calls
``grabPointer`` from ``setPointerCapture`` and ``pointerMoved`` from its
pointer-motion handler, and the mixin keeps the pointer in the middle of the
window and drops the movement each warp causes.

It is registered under a name, by its dotted path, either in the running
process:

.. code-block:: python

   from OpenGLContext.plugins import WindowSystem

   WindowSystem('mytoolkit', 'mypackage.windowing.MyWindowSystem')

or, so that installing the package is enough, in its distribution's metadata:

.. code-block:: toml

   [project.entry-points."openglcontext.windowsystems"]
   mytoolkit = "mypackage.windowing:MyWindowSystem"

Nothing is imported until a context asks for it.  ``windowsystem='mytoolkit'``
or ``OPENGLCONTEXT_BACKEND=mytoolkit`` then selects it.  Loaders, viewer
adapters and scenegraph nodes are registered the same way, through
``plugins.Loader``, ``plugins.Adapter`` (see :ref:`Adding a format
<adapters>`) and ``plugins.Node``.

.. _context-resources:

When a context goes away
------------------------

A GL object is identified by a *name*, and the name is valid only in the
context that created it. The engine's caches of GL objects (the render pass,
the lit shader programs, the text renderers, the teapot's vertex arrays)
are therefore keyed by the GL context as well as by the entry's own key.

The key is the context's handle, which is a memory address, and a driver can
give the same address to the next context it creates. A cache keyed on the
address that is not told when the old context is destroyed returns the old
context's names to the new one. PyOpenGL's own dispatch tables are keyed the
same way: a reused handle would bring the destroyed context's function
pointers with it.

So there are two calls, both on ``Context``.  ``setCurrent`` makes the first
with the handle the window system's ``makeCurrent`` answers, and a window system
makes the second as it destroys its window:

.. code-block:: python

   context.bindContextResources( handle )      # in Context.setCurrent
   context.releaseContextResources( handle )   # in WindowSystem.release

``releaseContextResources`` notifies the engine's caches so that they
*delete* their GL objects instead of only dropping them, and retires
PyOpenGL's dispatch table for that context. It must be called **while the
context is still current and its window still exists**, because only then
can GL objects be deleted. Every window system makes this call. A window
system that could not make its context current again passes ``None``; the
caches are then told the context by its key and forget its objects without
deleting any, since a name deleted then would be deleted in whichever context
is current.

Application code that caches its own GL objects can register for the same
notification. The callback takes no arguments.
``contextresources.context_key()`` identifies the context going away, and
``contextresources.deletable()`` says whether it is current, so its GL objects
can be deleted as well as dropped:

.. code-block:: python

   from OpenGLContext import contextresources

   @contextresources.on_context_lost
   def drop_my_cached_objects():
       held = _mine.pop(contextresources.context_key(), None)
       if held is not None and contextresources.deletable():
           held.delete()

Registering the same callable twice registers it once, and an exception in
one callback does not stop the others from running. The registry holds a
strong reference for the life of the process, which suits a module-level cache
registered at import. To unregister a callback bound to a shorter-lived
object, call ``contextresources.forget_context_lost( callback )``.

A cache holds **one entry per context**, not one entry in total. Two windows
draw in turn, so a single slot would hold whichever context drew last. Every
frame of every context would miss, rebuild what the other context displaced,
and leave the displaced GL objects in a live context with no way to delete
them. ``renderpass._passes``, ``shaderpass._shader_programs``,
``Teapot._buffers`` and ``shadertext._renderers`` are all mappings for this
reason, and so are the GL names an object holds of its own: the vertex array
objects each geometry node keeps (``scenegraph.shadergeometry.get_or_build_vao``)
the display lists a font compiles for its characters
(``scenegraph.text.font.Font``), and the list a ``displaylist.DisplayList``
holds. Those are kept one set per context the object is drawn in (a
``DisplayList``'s, in the context current when it is made), and deleted in that
context when the object is collected or the context is torn down.

An object's names cannot be deleted from its ``__del__``: a finaliser runs on
whichever thread the collector does, with whatever context is current there,
or none. ``contextresources.ContextNames`` is the mechanism the engine uses for
them, and application code holding GL names of its own can use it too. It is
made once, at module level, naming the attribute it keeps an owner's names in
and how one name is deleted; ``entries(owner)`` answers the owner's entries for
the current context, made on first use, or ``None`` for an object that cannot
take an attribute:

.. code-block:: python

   from OpenGL.GL import glDeleteBuffers
   from OpenGLContext import contextresources

   _BUFFERS = contextresources.ContextNames(
       '_buffers', lambda name: glDeleteBuffers(1, [name]))

   def buffer_for(owner):
       buffers = _BUFFERS.entries(owner)
       if 'vertices' not in buffers:
           buffers['vertices'] = make_buffer(owner)
       return buffers['vertices']

When an owner is collected its names are queued by context and deleted the
next time ``entries`` or ``collect()`` runs with that context current; a torn
down context has every owner's names for it deleted and forgotten. By default
an entry is a name; ``names=`` takes a function listing the names an entry
holds, where an entry carries more than one or something besides.

A context made to share another's objects, such as the background upload
thread's (:ref:`background-uploads`), is destroyed while the objects it made
live on. ``shared=True`` says a ``ContextNames`` holds objects that sharing
contexts have in common (textures and buffers; not vertex arrays or
framebuffers), and ``contextresources.hand_over(gone, heir)``, called as the
sharing context ends, makes those ``heir``'s to delete and forgets the rest.
The upload thread calls it before it releases its context.

The test fixtures also send the notification. A test suite opens and closes
several hundred windows in one process, which is when a driver is most likely
to reuse an address.

Known driver defects
--------------------

.. _radeonsi-back-faces:

Back faces drawn on radeonsi
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

On Mesa's radeonsi driver, on AMD GFX10 and later GPUs, a back face with a
vertex exactly on the plane through the eye (clip w = 0) is drawn when it
should be culled. A solid shape seen from inside, centred on the viewpoint,
fills the view instead of drawing nothing. It was measured on Mesa 25.2.8
with a Radeon 8060S (gfx1151). The driver's vertex-stage culling (NGG
culling) causes it, from a shader's first draw of more than 128 vertices
onward.

Set ``AMD_DEBUG=nonggc`` in the application's environment before it starts.
The driver then culls those faces in the rasterizer. The engine does not set
it for an application; it sets it only for its own test sessions
(:ref:`ngg-culling`). The report for Mesa, with a C program that shows the
fault without the engine, is ``plans/MESA-NGG-CULLING-W0.md`` in the
OpenGLContext repository.
