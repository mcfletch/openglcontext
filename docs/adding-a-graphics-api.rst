.. _adding-a-graphics-api:

Adding a Graphics API
=====================

.. rst-class:: introduction

A graphics API is a name that ``ContextDefinition.api`` accepts, a backend object
that answers for it, and a window system that makes the context or device it draws
into. ``gl``, ``gles`` and ``webgpu`` are the engine's own. Another API is added
by a package that registers its backend class and its window system, and the
engine is not edited. This page lists what the package contains, what each part
has to do, how it is registered, and how to hold it to the engine's conformance
cases. :doc:`rendering-apis` says how a program selects an API and
:doc:`renderapi` is the reference for the protocols.

What a backend is
-----------------

A backend is one object for each API in a process, made by
:func:`~OpenGLContext.render.api.for_api` at the first request for the name and
shared by every context and thread after that. It is the API's side of
everything the engine asks that is not a resource: the context a thread has
current, what the driver reports, the context lifecycle, and the pass that draws
a frame. The protocol is :class:`~OpenGLContext.render.backend.Backend`.

APIs come in two families, and the family decides how much a backend implements:

.. list-table::
   :header-rows: 1
   :widths: 24 38 38

   * -
     - Call-driven (``gl``, ``gles``)
     - Device-driven (``webgpu``)
   * - Draws through
     - Calls on the context current on the thread.
     - A :class:`~OpenGLContext.render.device.Device` the window system owns,
       which records a ``Frame`` of passes and submits it.
   * - ``drives_current_context``
     - ``True``
     - ``False``
   * - The backend implements
     - :class:`~OpenGLContext.render.backend.GLFamilyBackend`: the resource,
       program, draw and target protocols and the calls only the API spells.
     - :class:`~OpenGLContext.render.backend.Backend` alone. The device
       implements the resource and draw model.
   * - Render passes
     - The engine's ``FlatPass``, drawing through the ``render`` protocols.
       ``drawing_pass(context)`` answers ``None``.
     - A pass the backend supplies: ``drawing_pass(context)`` answers the
       callable that draws a frame.
   * - Shader text
     - The engine's GLSL 330 core, through ``translate_shader``.
     - The API's own language, written for each feature a pass draws.
   * - Capabilities
     - ``context.capabilities``, a ``RenderCapabilities`` read from the
       driver report.
     - Attributes of the device. ``context.capabilities`` raises
       ``DeviceUnavailable``.
   * - Base class to start from
     - :class:`~OpenGLContext.backends.common.family.FamilyBackend`
     - none

A call-driven API reuses every pass the engine has. A device-driven API draws
nothing from a scenegraph until its backend supplies a pass: the engine's
device pass is ``passes/device/devicepass.py`` and the modules
beside it, and there is no pass for an API the engine does not know.

The layers, the selection flow, the registry and a table of which module of each
backend implements which protocol are in :ref:`rendering-apis-layers`,
:ref:`the selection flow <rendering-apis-selection-flow>`,
:ref:`renderapi-registry` and :ref:`renderapi-components`.

The files
---------

A package outside the engine contains:

.. code-block:: text

   oglc_vulkan/
       pyproject.toml            entry points for the backend and the window system
       src/oglc_vulkan/
           __init__.py           exports VulkanBackend
           backend.py            the Backend object
           windowsystem.py       the WindowSystem subclass
           kits (call-driven)    the modules FamilyBackend is given, over the API's binding
           device.py (device)    the Device implementation
           passes (device)       the pass drawing_pass(context) answers
       tests/
           conftest.py           the conformance fixture
           test_conformance.py   a subclass of each class in OpenGLContext.testing.conformance

An API the engine itself ships is a package ``OpenGLContext/backends/<name>/``
and one registration line in ``OpenGLContext/__init__.py`` (:ref:`adding-in-tree`).

The backend object
------------------

A backend provides these members. The first two are attributes and the rest are
called by the context, the render protocols and the window system:

.. list-table::
   :header-rows: 1
   :widths: 28 72

   * - Member
     - Contract
   * - ``api``
     - The registered name, lower case. A backend whose ``api`` differs from the
       name it is registered under fails ``BackendConformance``.
   * - ``drives_current_context``
     - ``True`` where the API draws through calls on the context current on the
       thread. ``False`` makes ``context.capabilities`` and
       ``render.backend.current_gl()`` raise ``DeviceUnavailable``, and makes the
       context ask ``drawing_pass`` for its pass.
   * - ``context_key()``
     - A hashable name for the API context current on the calling thread, or
       ``None`` where there is none. A device-driven API answers ``None``.
       Contexts of different APIs are told apart by ``(api, key)``, and a driver
       may hand a key out again after its context is destroyed.
   * - ``read_driver()``
     - A :class:`~OpenGLContext.render.capabilities.DriverReport`: the version
       string, the extension names, the shading-language string, the numeric
       limits by name, the vendor and the renderer. It raises where no context
       is current. An API with no such report raises ``DeviceUnavailable``.
   * - ``bind_context(handle)``
     - Called by ``Context.setCurrent`` with the handle the window system's
       ``makeCurrent()`` answered, when it answered one. A call-driven API tells
       its binding which context the thread now draws through. A device-driven
       API does nothing.
   * - ``release_current_context()``
     - Leaves the calling thread with no context and answers ``True`` where one
       was current. Called before a window system takes a thread another
       toolkit's context holds. A device-driven API answers ``False``.
   * - ``end_queries()``
     - Called before the current context is destroyed. A call-driven API ends
       the queries still running in it. A device-driven API does nothing.
   * - ``forget_context(handle)``
     - Called as a context is destroyed, while it is still current, after the
       engine's caches have been told. Drop what the backend holds for the
       handle.
   * - ``drawing_pass(context, create=True)``
     - ``None`` for a call-driven API. A device-driven API answers the callable
       that draws one frame of ``context``, made at the first ask unless
       ``create`` is ``False``, and ``None`` before that. The callable takes the
       context and answers whether the frame changed anything.
   * - ``unfit_as_default()`` (optional)
     - Asked only of an API the engine takes because nothing named one. Answers
       why it is not to be used on this machine, or ``None``.
   * - ``gpu_skeleton(mode, parents, joints_per_figure)`` (optional)
     - A device-driven backend may provide it to compose a crowd's skeletons on
       its device. Without it a crowd composes them on the processor.

A backend is made once, under the registry's lock, so its constructor makes the
kits and does nothing slow. It holds no state of one context: that belongs in
the context's ``Activation`` (:ref:`adding-lifetime`).

A call-driven backend
~~~~~~~~~~~~~~~~~~~~~

A call-driven backend subclasses
:class:`~OpenGLContext.backends.common.family.FamilyBackend`. The subclass names
its binding and the modules that import it, and the base makes the delegations.
It passes:

- ``binding``, the module the API's calls are made through. The shared kits and
  ``read_report`` call it by the GL entry-point names (``glGetString``,
  ``glGetIntegerv``), so a binding that spells them otherwise subclasses
  ``read_driver`` as well.
- ``platform``, an object with ``GetCurrentContext()`` that names the context
  current on a thread. ``FamilyBackend.context_key`` calls it.
- ``report_kind``, the name the error uses where no context is current.
- ``api_error``, the exception class the binding raises for a refused call.
- the modules ``immediate``, ``extensions``, ``shaders``, ``resources``,
  ``draws``, ``programs``, ``targets``, ``uniforms`` and ``depthprobe``. Each
  module of the API builds the matching kit of ``backends/common`` over its
  binding (``resources.KIT = ResourceKit(binding, ...)``), and
  ``backends/gl`` and ``backends/gles`` are the two complete examples.

What differs between APIs stays in the subclass: ``translate_shader``,
``read_state`` (``DeviceUnavailable`` where the API has no state tables) and
``compat``. ``compat`` is the fixed-function verbs of desktop OpenGL. An API
without them gives the attribute a property that raises ``DeviceUnavailable``,
as ``GLESBackend`` does, and registers without ``compatibility=True``.

The protocols a call-driven backend answers state their contract in their class
docstrings: the thread a call runs on, the exceptions it raises, and what the
caller and the backend guarantee.

- :class:`~OpenGLContext.render.resources.ResourceBackend`
- :class:`~OpenGLContext.render.programs.ProgramBackend`
- :class:`~OpenGLContext.render.draws.DrawBackend`
- :class:`~OpenGLContext.render.targets.TargetBackend`
- :class:`~OpenGLContext.render.backend.GLFamilyBackend`
- :class:`~OpenGLContext.render.state.StateCache`, through ``make_state_cache()``
- :class:`~OpenGLContext.render.depthprobe.DepthProbe`

Every call runs on the thread that has the API's context current. A call the API
refuses raises ``api_error``. A call the API cannot make at all raises
:class:`~OpenGLContext.render.device.DeviceUnavailable`. A caller's mistake the
backend checks raises ``ValueError``. A switch the caller can do without answers
``False``, as ``set_depth_clamp`` does where the context has no depth clamp.

A device-driven backend
~~~~~~~~~~~~~~~~~~~~~~~

A device-driven backend is a small object, as ``WebGPUBackend`` is. The work is
in the device, the window system that makes it and the pass that draws with it:

- The device implements :class:`~OpenGLContext.render.device.Device`:
  ``create_buffer``, ``create_texture``, ``create_sampler``, ``create_pipeline``,
  ``create_bind_group``, ``begin_frame``, ``submit``, ``read_texture`` and
  ``close``, with ``Frame``, the pass encoders, ``Buffer``, ``Texture``,
  ``Pipeline`` and ``Readback`` beside it. The enums and frozen descriptions of
  ``render.device`` name each resource independent of any API, and the device
  maps each member to its own constant. A member the API lacks raises
  ``DeviceUnavailable`` when the resource is made.
- What only some devices have is an attribute that a caller reads first: ``ray_queries``
  with ``create_ray_scene`` (the classes are in :mod:`OpenGLContext.render.rays`),
  ``texture_table_size`` with ``update_texture_table``, ``multi_draw``,
  ``coarse_shading`` and ``generates_mipmaps``. A device leaves the attribute as it is
  where it lacks the feature, and the call raises ``DeviceUnavailable``.
- The draws a pass gives as lists (:class:`~OpenGLContext.render.batcheddraws.BatchedDraws`)
  are made with the encoder's own commands, so an encoder has them without writing them.
  One that can record a list faster overrides the method, and may keep what it made of a
  plan in the plan's ``recorded``, which no other code reads.
- The window system owns the device. It makes it in ``open``, closes it in
  ``release``, and answers ``liveDevice()`` for the pass: the open device, or a
  new one where the driver took the first away.
- The pass is ``drawing_pass(context)``. It reads the scene through the engine's
  per-frame records (``passes/drawrecords.py``, ``passes/device/framescene.py``),
  records the frame on the device and ends by calling ``context.presentFrame()``.

Registering
-----------

A distribution registers the backend class and its window system in its
``pyproject.toml``:

.. code-block:: toml
   :name: worked-example-entry-points

   [project.entry-points."openglcontext.renderapis"]
   blank = "oglc_blank:BlankBackend"

   [project.entry-points."openglcontext.windowsystems"]
   blank = "oglc_blank:BlankWindowSystem"

The engine reads the metadata the first time ``render.api.names()`` or
``windowsystem.registered()`` is called, and imports nothing until a context asks
for the name. After that ``api='blank'``, ``OPENGLCONTEXT_API=blank`` and
``--api blank`` select it. A backend whose package will not import raises
``DeviceUnavailable`` carrying the import error and the registration's ``install``
text.

An entry point carries a name and a class path. What the engine has to know
without importing the backend is four keywords of
:class:`~OpenGLContext.plugins.RenderAPI`:

.. list-table::
   :header-rows: 1
   :widths: 24 76

   * - Keyword
     - Meaning
   * - ``install``
     - The sentence appended to the error where the backend's package, or one it
       imports, will not import.
   * - ``compatibility``
     - ``True`` for an API with a fixed-function profile. Every other API gets the
       core profile, and ``profile='compatibility'`` with it is a ``ValueError``.
   * - ``windowsystem``
     - The window system opened where the definition and
       ``OPENGLCONTEXT_BACKEND`` name none.
   * - ``windowsystems``
     - The window system opened in place of one the definition names, as
       ``{'glfw': 'vulkan-glfw'}``.

A package that needs the keywords registers in code, in a module the application
imports before it makes a context:

.. code-block:: python
   :name: worked-example-registration

   from OpenGLContext.plugins import RenderAPI, WindowSystem

   RenderAPI(
       'blank', 'oglc_blank.BlankBackend',
       install='pip install openglcontext-blank',
       windowsystem='blank',
   )
   WindowSystem('blank', 'oglc_blank.BlankWindowSystem')

A name registered twice keeps the first registration. Code that registers before
the first ``names()`` call therefore decides what the entry point of the same name
carries. An API registered by entry point alone has no ``install`` text and no
default window system. Its window system is then found by the default search,
which takes the first window system that imports, is not offscreen and lists the
API in ``apis``, or the definition names it.

A worked example
----------------

``oglc_blank`` is a complete device-driven API that draws nothing. The module
below is the whole package. A context of ``api='blank'`` opens, draws frames
through its pass and releases:

.. code-block:: python
   :name: worked-example-module

   """A graphics API that draws nothing: the smallest backend a context accepts."""
   from __future__ import annotations

   import weakref
   from collections.abc import Hashable
   from typing import Any

   from OpenGLContext.render.device import DeviceUnavailable
   from OpenGLContext.windowsystem.base import WindowSystem


   class BlankPass:
       """What draws one frame of a blank context."""

       def __init__(self) -> None:
           self.frames = 0

       def __call__(self, context: Any) -> bool:
           self.frames += 1
           context.presentFrame()
           return True


   class BlankBackend:
       """The backend of api='blank': no context is current, and a pass is held for each context."""

       api = 'blank'
       drives_current_context = False

       def __init__(self) -> None:
           self.passes: weakref.WeakKeyDictionary[Any, BlankPass] = weakref.WeakKeyDictionary()

       def context_key(self) -> Hashable | None:
           return None

       def read_driver(self) -> Any:
           raise DeviceUnavailable('the blank backend has no driver report')

       def bind_context(self, handle: Hashable) -> None:
           pass

       def end_queries(self) -> None:
           pass

       def release_current_context(self) -> bool:
           return False

       def forget_context(self, handle: Hashable) -> None:
           pass

       def drawing_pass(self, context: Any, create: bool = True) -> BlankPass | None:
           held = self.passes.get(context)
           if held is None and create:
               held = self.passes[context] = BlankPass()
           return held


   class BlankWindowSystem(WindowSystem):
       """A surface that is not there: it opens at once, draws into nothing and has a fixed size."""

       name = 'blank'
       apis = frozenset({'blank'})
       drawsWithGL = False

       def open(self, definition: Any, parent: Any = None) -> bool:
           self.window = object()
           return True

       def release(self) -> None:
           self.window = None

       def makeCurrent(self) -> Hashable | None:
           return None

       def swap(self) -> None:
           pass

       def drawableSize(self) -> tuple[int, int]:
           return (16, 16)

With the entry points installed:

.. code-block:: python
   :name: worked-example-use

   from OpenGLContext.context import Context
   from OpenGLContext.contextdefinition import ContextDefinition

   context = Context(definition=ContextDefinition(api='blank', size=(16, 16)))
   context.OnDraw()
   frames = context.drawingPass().frames      # 1
   context.releaseWindow()

``tests/unit/backends/test_adding_a_graphics_api_guide.py`` extracts these blocks from
this page and runs them against the registry, so the page and the code agree.
The example has no event loop. A window system that is to run
``ContextMainLoop`` also provides ``pump``, ``running`` and ``mainLoop``
(:ref:`writing-a-window-system`).

The window system
-----------------

The window system makes the surface and the context or device the API draws
into. It is a subclass of :class:`~OpenGLContext.windowsystem.WindowSystem`, and
:ref:`writing-a-window-system` lists every method. What an API adds:

- ``apis`` is the set of API names the window system makes contexts for. The
  default is ``{'gl'}``. A window system whose ``apis`` omits the context's API
  is refused when the context is made, with a message that names both and lists
  the window systems that serve the API
  (:func:`~OpenGLContext.windowsystem.require_serves`).
- ``offscreen`` is ``True`` where nothing is on screen. The default search never
  falls back to an offscreen window system, so a windowless one is reached by
  name or through the API's ``windowsystem`` keyword.
- ``drawsWithGL`` is ``False`` where the context has no GL context. The context
  then skips the GL flush after a frame and the GL viewport call, and captures,
  ``scene_context`` and the test harness read frames through ``readFrame()``.
- ``readFrame()`` answers the frame just drawn as a ``(height, width, 3)``
  ``uint8`` array, top row first, for a window system whose ``drawsWithGL`` is
  ``False``.
- ``makeCurrent()`` answers the handle ``bind_context`` receives, and ``None``
  where there is none.
- ``release()`` calls ``context.releaseContextResources(handle)`` with a GL
  context current, where there is one, and then destroys the surface. Twice is
  once.
- ``abandon()`` gives back whatever ``open`` made, for the case where ``open`` or
  a later step of the context's construction raised.

The engine's own GLFW and EGL window systems make contexts for ``gl`` and
``gles``, and they branch on those two names to ask the platform for the right
kind. A new call-driven API needs a window system of its own, or a subclass of
one of these that asks for its context.

Where the API cannot run on the machine, the window system raises
:class:`~OpenGLContext.render.device.APIUnavailable` or a subclass:
``DeviceUnavailable`` where no driver or adapter gives a device and
``WindowSystemUnavailable`` where no window system serves the API. A definition
with ``apiFallback`` tries the next API on exactly those errors and no other
(:ref:`rendering-apis-fallback`).

Reporting capabilities
----------------------

A call-driven backend reports through ``read_driver``. The engine builds a
:class:`~OpenGLContext.render.capabilities.RenderCapabilities` from the report:
the version string gives ``api``, ``version`` and ``glsl_version``, and the rules
in ``render/capabilities.py`` turn the version and the extension names into the
named features. Two limits follow:

- ``RenderCapabilities.api`` is ``'gl'`` or ``'gles'``, read from the version
  string: a string that starts with ``OpenGL ES`` is an ES context and any other
  is desktop. The rule table has a column for each of those two, so a GL-family
  API reports a version string of one form, and a feature is present where that
  API's column says it is.
- A feature is a name of ``capabilities.FEATURES``. ``caps.has(name)`` answers a
  bool and raises ``KeyError`` for a name that is not one. A pass asks for the
  feature and never compares a version number.

The numeric limits are the names of ``backends/common/driver.py``: ``LIMITS``
holds the ones read from every context, and a report adds ``max_viewports`` and
``video_memory_kb`` where the context has them.

A device-driven API reports through its device. ``Device`` carries
``uniform_alignment``, ``storage_limit``, ``storage_stage_limit``,
``texture_stage_limit``, ``depth_texel_reads``, ``software``, ``lost``,
``can_render_to(format)`` and ``create_timer()``, and a pass reads them to choose
between shader variants and fall back. A feature the device lacks raises
``DeviceUnavailable`` where the pass asks for it.

Shader text
-----------

The engine's shaders are written once, as GLSL 330 core with ``#include`` and
define injection (``passes/shadersource.py``). A call-driven backend's
``translate_shader(source, stage)`` is the last step before its compiler takes
the text:

- ``backends/gl/dialect.py`` returns the text as written.
- ``backends/gles/dialect.py`` rewrites the ``#version`` line, adds the precision
  defaults and maps the extension lines. A source that names something the
  context cannot do raises :class:`~OpenGLContext.render.shading.ShaderDialectError`
  naming the feature.

``backends/common/shadertext.py`` holds the text handling both share.

A device-driven backend uses the API's own language, which
``Device.shader_language`` names. The lit surface and the bloom of the WebGPU
pass are Slang modules in ``OpenGLContext/shaders/slang``, which
``OpenGLContext.render.slang`` translates to WGSL or SPIR-V
(:ref:`Slang modules <webgpu-slang>`). Its other shaders are
``OpenGLContext/shaders/*.wgsl``, joined by ``shadersource.wgsl_source(*names)``
(WGSL has no include) and conditioned by ``shadersource.conditioned``. An API
with another language writes a shader for each feature its pass draws, or adds
that language to ``render.slang.LANGUAGES``.


.. _adding-lifetime:

The threading and lifetime rules
--------------------------------

- The backend object is shared by every context and thread. Per-context state is
  kept in the context's :class:`~OpenGLContext.render.backend.Activation`:
  ``Activation.memo(owner)`` is a table for what a long-lived kit reads from the
  context (which entry points it has, a buffer alignment) and
  ``Activation.state()`` is the pipeline state cache. ``render.backend.memo(kit)``
  answers the calling thread's table, or ``None`` on a thread with no activation,
  where the caller works the answer out each time.
- A context makes an activation and enters it on every thread that makes the
  context current. ``Activation.close()`` ends it from any thread, and no thread
  answers the backend through a closed activation.
- A thread with no activation, such as a loader thread, builds objects on the
  backend of the activation entered most recently in the process. A process that
  draws with contexts of two APIs at once gives such a thread the API of the one
  entered last.
- A thread with a GL context of its own, such as the upload thread, enters
  ``activation.derive()``. It has a state cache of its own and closes with the
  context's activation.
- A driver reuses the handle of a destroyed context. A cache that keys on a
  handle keys on ``(api, handle)`` and registers with
  ``contextresources.on_context_lost`` to drop the entry
  (:ref:`context-resources`).
- ``forget_context`` runs with the context still current, so a call-driven
  backend can delete names there.
- A device-driven API owns its device in the window system. A lost device
  raises ``DeviceClosed`` on every call, ``liveDevice()`` makes another, and the
  pass starts its resources again.

The diagrams are in :ref:`renderapi-lifetime`.

The boundary rules
------------------

A graphics API's binding is imported in the backend package and nowhere else:

- ``render/`` and ``backends/common`` import no graphics API.
- A backend imports its own binding, ``backends/common`` and
  ``backends/windowing``, and never another backend. ``backends/gles`` imports no desktop binding.
- Code outside ``backends/`` reaches a backend through ``context.backend``,
  ``render.backend.current()`` and ``render.api.for_api``, and imports no backend
  package of one API.

``oglc-check`` rule OGC171 and ``tests/unit/backends/test_backend_boundary.py`` hold the
engine to this (:ref:`renderapi`). The rule names the packages ``OpenGL`` and
``wgpu``. A distribution outside the engine selects the rule for its own
backend package in ``[tool.openglcontext-checks]`` with ``boundary`` and
``per-file-ignores`` (:doc:`checks`). A binding of another API is kept in its
package by a test of the distribution's own, since the rule does not name it.

.. _adding-in-tree:

Adding the API to the engine
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

An API the engine ships is a package under ``OpenGLContext/backends/`` and is
registered in ``OpenGLContext/__init__.py`` beside the other three. The modules
that still name the three APIs are:

- ``tools/gl_surface.py``: ``API_BACKENDS`` and, for a pass that imports a backend
  package, ``BACKEND_IMPORTERS``.
- ``testing/glcontext.py``: ``api_unavailable`` and ``hidden_window``.
- ``testing/conformance.py``: ``open_target``.
- ``render/capabilities.py``: the rule table's columns, for a call-driven API
  that is neither desktop OpenGL nor OpenGL ES.
- ``pyproject.toml``: an extra for the binding, as ``webgpu`` is.

Conformance
-----------

:mod:`OpenGLContext.testing.conformance` holds the cases a backend has to
pass, one class for each protocol. A case takes the ``conformance`` fixture, a
:class:`~OpenGLContext.testing.conformance.ConformanceTarget` that holds the
API's backend with a context current, and its device where the API makes one.
The fixture of :mod:`OpenGLContext.testing.plugin` opens a target for ``gl``,
``gles`` and ``webgpu``. For another API the project supplies a fixture of the
same name, which overrides it, and subclasses each class:

.. code-block:: python
   :name: worked-example-conformance

   import pytest

   from OpenGLContext.render import api as render_api
   from OpenGLContext.testing import conformance as checks


   @pytest.fixture
   def conformance():
       yield checks.ConformanceTarget('blank', render_api.for_api('blank'))


   class TestBackend(checks.BackendConformance): pass
   class TestResources(checks.ResourceConformance): pass
   class TestPrograms(checks.ProgramConformance): pass
   class TestTargets(checks.TargetConformance): pass
   class TestDraws(checks.DrawConformance): pass
   class TestState(checks.StateConformance): pass
   class TestErrors(checks.ErrorConformance): pass
   class TestDevice(checks.DeviceConformance): pass

The API has to be registered before the run, in the project's ``conftest.py`` or
by its installed entry point. ``pytest`` then reports a skip, with the reason, for
every case the API's family does not run.

The target is built to suit the family:

- A call-driven API makes a context of its own, enters
  ``render.backend.use(backend)`` and yields
  ``ConformanceTarget('name', backend)`` with the context current.
- A device-driven API yields ``ConformanceTarget('name', backend, device,
  new_device)``, where ``new_device`` makes another device as a context manager
  for the case that closes one. An entry of ``DeviceConformance.shaders``, keyed
  by the API name, gives the device a shader with a vertex entry ``vs`` and a
  fragment entry ``fs`` in its own language that draws the covering triangle in
  red. Without one the draw case skips.

``open_target`` in the module opens a hidden window for ``gl`` and ``gles`` and
the software device for ``webgpu``. For another registered name it calls the
backend's ``create_device()`` where the backend is device-driven and has one,
and skips the case, with the reason, where it has not. A call-driven API
supplies a fixture of the project's own.

.. list-table::
   :header-rows: 1
   :widths: 24 16 60

   * - Class
     - Family
     - What it checks
   * - ``BackendConformance``
     - both
     - ``api`` is a registered name, ``context_key()`` is stable and names the
       current context (``None`` for a device), ``read_driver()`` answers a
       report or raises ``DeviceUnavailable``, the capability report answers a
       bool for every feature and positive integer limits, and every method of
       the GL-family protocols is present with the protocol's argument names.
   * - ``ResourceConformance``
     - call-driven
     - Buffers, textures, samplers and vertex arrays are made, written, read
       back and deleted twice without error; a write that does not fit raises
       ``ValueError``.
   * - ``ProgramConformance``
     - call-driven
     - A program links and lists its inputs and block offsets; a refused stage
       or link raises ``ProgramError`` naming the stage, the log and the line.
   * - ``TargetConformance``
     - call-driven
     - A pass clears and puts back the framebuffer and viewport it found; the
       first row read is the bottom row; an empty target is ``TargetIncomplete``;
       fences and timer queries answer or raise ``DeviceUnavailable``.
   * - ``DrawConformance``
     - call-driven
     - A triangle that covers the target reads back red through each draw verb;
       every topology draws or raises ``DeviceUnavailable`` naming it.
   * - ``StateConformance``
     - call-driven
     - A state applied is the state reported; applying it twice changes the
       context once; ``forget()`` makes the next apply reach the context.
   * - ``ErrorConformance``
     - call-driven
     - ``api_error`` is what the binding raises; a missing feature is
       ``DeviceUnavailable`` and a caller's mistake is ``ValueError``.
   * - ``DeviceConformance``
     - device-driven
     - The device's limits, a texture round trip, a triangle drawn and read
       back, and a closed device raising ``DeviceClosed``.

A case that needs an optional feature carries ``@requires('compute')``, with any
name of ``capabilities.FEATURES``, and skips on a context without it.
:ref:`renderapi-conformance` lists the cases of each class. The engine's own run
is ``tests/unit/backends/test_backend_conformance.py``, which also runs each case against
a backend with one behaviour changed to show the case fails.

Before a release the project also runs:

- A parity scene drawn on the new API and on ``gl`` with a stated tolerance for
  each scene. ``tests/helpers/scenes/`` and ``tests/unit/backends/webgpu/test_webgpu_parity.py``
  are the model.
- ``tests/unit/backends/test_backend_boundary.py`` for an API inside the engine.
- ``python tools/gl_surface.py``, which reports the API calls left outside the
  backends.
- ``oglc-check`` with OGC171 selected, and ``tools/preflight.py openglcontext``.

Performance
-----------

A frame of an unchanged scene finds every buffer, texture, program and vertex
array made and filled. The rules a backend keeps:

- A frame after the first few makes no allocation, upload or compile.
  ``check_still_frame`` holds a scene to that.
- A frame asks the context no question. The engine's still frame of 150 shapes
  makes no ``glGetError`` and no ``glGetIntegerv`` call, and a backend answers
  from what it holds.
- Pipeline state goes through the state cache, which makes no call for a field
  already in force.
- A verb makes one call where the API has one. A verb the API cannot make in one
  call is made from several draws with the same result, which ``DrawBackend``
  guarantees.
- What a context can do is read once for the context and kept in the activation's
  memo table, not asked of the driver in a draw.
- A device-driven pass keeps pipelines, bind groups and buffers between frames and
  writes into them. A frame that creates one for each shape is the cost the
  device-driven APIs exist to remove.

To measure a backend:

- Count calls. ``OpenGLContext.testing.stillframe.counting_gl(names)`` counts the
  calls of the entry points it is given through every binding the made backends
  declare, and ``check_still_frame(draw, allocations=, uploads=, compiles=)``
  fails where a still frame is over its floors.
  ``tests/unit/tooling/test_frame_cost_calls.py`` is the model: a still frame of 150
  spheres and a floor is held to 40 calls without shadows, 50 with two cascades
  of sun shadow and 140 with bloom.
- Time a frame. ``tests/helpers/_layer_frame_harness.py API SCENE [FRAMES]`` prints the
  frame median, the CPU time of ``OnDraw`` and the wait for the GPU as one JSON
  line. ``BENCH_MOVE=1`` moves the camera each frame, and ``BENCH_SIZE`` sets the
  size. The harness waits with ``glFinish`` for every API but ``webgpu``, so a
  device-driven API adds its own wait to ``synchroniser``. Run each cell in a
  process of its own, alternate the APIs and keep other GPU work off the machine.
- Compare with the tables in :ref:`frame-cost`: 150 spheres and a floor with no
  shadows cost 0.65 ms of CPU on ``gl`` and 0.76 to 0.82 ms on ``webgpu``.
- ``oglc-view --capture shot.png --api name`` prints a ``CAPTURE_STATS`` line with
  the frame rate and the API that drew.

A test that measures time carries the ``performance`` and ``serial`` markers
(:doc:`testing`), and one that counts work does not need them.

Checklist
---------

.. list-table::
   :header-rows: 1
   :widths: 44 56

   * - Item
     - Where
   * - Backend object with the eight members
     - the backend module; ``BackendConformance`` checks it
   * - Registration and install text
     - entry point, or ``RenderAPI(...)`` in code
   * - Window system with ``apis``, ``drawsWithGL`` and ``readFrame``
     - ``openglcontext.windowsystems`` entry point
   * - Unavailable cases raise ``APIUnavailable`` or a subclass
     - the backend import, the window system's ``open``
   * - Driver report, or the device's limits
     - ``read_driver``, or the device
   * - Shader text for the API
     - ``translate_shader``, or the API's shader directory
   * - Per-context state in the activation
     - ``Activation.memo``, ``Activation.state``
   * - Binding imported in the backend package only
     - OGC171 and the distribution's own boundary test
   * - Conformance subclasses and a conformance fixture
     - ``tests/``
   * - Parity scenes against ``gl``
     - ``tests/``
   * - Still-frame call counts
     - ``check_still_frame``
   * - Support matrix and feature table
     - :doc:`rendering-apis`, :doc:`renderapi`
