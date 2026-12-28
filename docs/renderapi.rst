.. _renderapi:

Rendering APIs: OpenGL, OpenGL ES and WebGPU
============================================

.. rst-class:: introduction

A context draws with one graphics API, named by the definition's ``api``
field: ``'gl'`` for desktop OpenGL, ``'gles'`` for OpenGL ES 3, ``'webgpu'``
for WebGPU and ``'vulkan'`` for Vulkan (:ref:`rendering-apis-default` says which
one a context takes where nothing names one). The scenegraph, the render passes and the shaders
are the same source for the OpenGL APIs. A device description says what the
driver can do, a shader dialect rewrites the shader text for the driver that
compiles it, and a few helpers make the calls that desktop GL and ES spell
differently. This page is the engineering reference; :doc:`rendering-apis`
says when to choose which API, how to install and select it, and how fast each is,
and :doc:`adding-a-graphics-api` is the guide to writing a backend for another.

Choosing an API
---------------

.. code-block:: python

   from OpenGLContext.contextdefinition import ContextDefinition

   definition = ContextDefinition(api='gles', size=(1280, 720))

``OPENGLCONTEXT_API`` names the default for a run, and the field outranks it.
Where neither names one, the API is ``render.api.platform_default()``
(:ref:`rendering-apis-default`).
Both name an API in the registry (:ref:`renderapi-registry`). The window system and
the API are separate choices on one definition: the window system supplies the
surface and the API draws into it.

.. list-table::
   :header-rows: 1
   :widths: 14 40 46

   * - ``api``
     - What it is
     - Window systems that make it
   * - ``gl``
     - Desktop OpenGL, core or compatibility profile.
     - every one that does not list another API in its ``apis``
   * - ``gles``
     - OpenGL ES 3.0, 3.1 or 3.2, on the shader path.
     - ``egl`` and ``glfw``
   * - ``webgpu``
     - WebGPU through wgpu, with no GL context. See :ref:`webgpu-window-system`.
     - ``webgpu`` (offscreen) and ``webgpu-glfw`` (a GLFW window)

A window system class lists the APIs it makes contexts for in ``apis``
(``frozenset({'gl'})`` unless it says otherwise; ``glfw`` and ``egl`` add
``'gles'``, ``webgpu`` and ``webgpu-glfw`` are ``{'webgpu'}``). A definition that names a
window system which does not list its API is refused when the context is made,
with a message naming both and the window systems that can. With no window
system named, ``windowsystem.choose(..., api=api, systems=windowsystem.load)``
tries the windowed systems in the platform order and skips those that do not list
the API, and never falls back to a windowless one (``offscreen = True``).

.. _renderapi-registry:

The API registry
~~~~~~~~~~~~~~~~

:mod:`OpenGLContext.render.api` holds the registered APIs. Each is a
:class:`~OpenGLContext.plugins.RenderAPI`: a name and the dotted path of a
:class:`~OpenGLContext.render.backend.Backend` class, with these keywords for what
must be known before the class is imported:

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - Keyword
     - Meaning
   * - ``install``
     - The instruction appended to the error where the backend's package, or a
       package it imports, will not import.
   * - ``compatibility``
     - True for an API with a fixed-function profile (``gl``). ``settle`` puts every
       other API on the core profile and refuses ``profile='compatibility'`` for it.
   * - ``windowsystem``
     - The window system opened for this API where the definition and
       ``OPENGLCONTEXT_BACKEND`` name none (``webgpu`` for ``webgpu``); ``''`` for an API
       that GL toolkits serve, where the platform order decides.
   * - ``windowsystems``
     - The window system opened in place of one the definition or the environment
       names: ``{'glfw': 'webgpu-glfw', 'egl': 'webgpu', ...}``.

The functions: ``names()`` (registered names, entry points read once without
importing), ``registration(name)`` (the ``RenderAPI``, or ``ValueError`` listing the
names), ``canonical(name)``, ``for_api(name)`` (the one backend object of an API,
imported and made at the first ask; ``DeviceUnavailable`` carrying ``install`` where
the import fails), ``made()``, ``platform_default()``, ``default_api()`` and ``environment_api()`` (the one
reader of ``OPENGLCONTEXT_API``, read once), and ``forget(name)``. ``render.backend.current()``
and ``context.backend`` answer a backend from it; ``backends.for_api`` is the same function.

.. mermaid::

   flowchart LR
       init["import OpenGLContext<br/>OpenGLContext/__init__.py"] -->|"RenderAPI(name, path, keywords)"| reg[("plugins.RenderAPI.registry")]
       pkg["a package the application imports,<br/>which calls RenderAPI(...)"] -->|"RenderAPI(name, path, keywords)"| reg
       eps["installed distributions' metadata:<br/>group openglcontext.renderapis,<br/>name = package.module:Class"] -->|"first call of names():<br/>plugins.discover(), no import"| reg
       reg --> names["render.api.names()"]
       names --> uses["ContextDefinition.api, OPENGLCONTEXT_API,<br/>--api choices, settle()"]
       reg --> forapi["render.api.for_api(name)"]
       forapi -->|"first ask: importByName(path), then the class called"| backend["the one Backend object<br/>kept in render.api._BACKENDS"]
       forapi -->|"ImportError"| dun["DeviceUnavailable<br/>with RenderAPI.install"]

A name registered twice keeps its first registration, so a package that registers in code
before the first ``names()`` call decides what the entry point of the same name carries.

A backend object provides ``api``, ``drives_current_context``, ``context_key()``,
``read_driver()``, ``bind_context(handle)``, ``release_current_context()``,
``forget_context(handle)`` and ``drawing_pass(context, create=True)``. The three
lifecycle calls are what a context makes when it binds, releases and forgets its
handle; a device-driven API makes them no-ops, and ``context_key()`` answers None.
``drives_current_context`` is True for ``gl`` and ``gles`` and False for ``webgpu``:
where it is False, ``context.capabilities`` and ``render.backend.current_gl()`` raise
``DeviceUnavailable``, and the context is drawn by ``backend.drawing_pass(context)``
rather than the engine's GL pass cache. A device-driven backend may also provide
``gpu_skeleton(mode, parents, joints)``; without it a crowd composes its skeletons on the
processor. A third party registers an API with the ``openglcontext.renderapis``
entry-point group, or by constructing ``plugins.RenderAPI`` at import
(:ref:`rendering-apis-registering`); ``tests/helpers/fake_render_api.py`` registers a
fourth API this way and makes a context with it, with no GPU.

Errors where an API cannot run derive from ``render.device.APIUnavailable``
(``DeviceUnavailable`` and ``WindowSystemUnavailable``). ``ContextDefinition.apiFallback``
lists the APIs a context tries, in order, where ``api`` raises one
(:ref:`rendering-apis-fallback`).  A WebGPU adapter that wgpu lists and cannot make a
device on raises ``DeviceUnavailable`` naming it: wgpu's OpenGL backend is one where the
driver gives it a context with no compute shaders.

OpenGL ES
~~~~~~~~~

ES has no fixed-function pipeline, so ``api='gles'`` takes the core profile and
``profile='compatibility'`` with it is a ``ValueError`` naming both fields. The
engine asks for the highest ES version from 3.2 down to 3.0 that the driver
gives, and ``version`` lowers the ceiling: ``version=(3, 1)`` tries 3.1 and then
3.0. Compute shaders, storage buffers and indirect draws need 3.1. Geometry
shaders, buffer textures, cube map arrays and base-vertex draws need 3.2 or the
matching extension.
A device with neither 3.2 nor ``GL_EXT_texture_buffer`` or
``GL_OES_texture_buffer`` has no buffer textures: a shader that reads one is
refused with ``ShaderDialectError``, and ``tex_buffer`` raises
``DeviceUnavailable``.

An ES context is made on a device through EGL. ``egl`` makes one with no window
(``windowsystem='egl'``, or ``'offscreen'`` on Linux). ``glfw`` asks EGL for the
context through GLFW's client API hints, and falls back down the versions as the
``egl`` window system does.

.. code-block:: python

   class Example(Context):
       contextDefinition = ContextDefinition(api='gles', windowsystem='egl')

.. _renderapi-es-only:

Platforms that have only OpenGL ES
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A machine with desktop OpenGL does not need the ES backend; ``api='gl'`` is the
way to draw there. ``api='gles'`` is for a platform with no desktop OpenGL
library: ANGLE on Windows, Android, an embedded Linux without libGL. On those
the engine runs with no desktop binding loaded:

- The ``gles`` backend and everything that draws through it call
  ``OpenGL.GLES3`` and nothing else. No engine module that an ES process imports
  imports ``OpenGL.GL``, ``OpenGL.GLU`` or ``OpenGL.GLUT``, and a call that is
  desktop-only is not made on ES.
- An image node's ``minFilter`` and ``magFilter`` fields hold the numbers
  ``GL_NEAREST`` and the other filter constants have
  (:class:`~OpenGLContext.scenegraph.sampler.LegacyFilter`); the node translates
  them to a sampler description.
- PyOpenGL does the same on its side: importing ``OpenGL.GLES3``, ``OpenGL.EGL``
  and the array and image support loads none of the desktop tables, an ES
  context is checked with ``glGetError`` and not offered ``GL_KHR_debug`` through
  desktop entry points, ES image transfers send no desktop pixel-store state, and
  a ``glGet`` sized by another query and the ``glInit...`` extension queries ask the ES
  library. The engine's ES backend
  names its context to PyOpenGL with ``dispatch.make_current(handle, api='GLES3')``.
  These need a PyOpenGL 4.0 build and a ``PyOpenGL_accelerate`` built from the
  same source.
- ``PYOPENGL_PLATFORM=egl`` on Linux, or ``angle`` on Windows, selects the
  library the entry points load from. The ``angle`` platform has no desktop
  library, so ``OpenGL.GL.glClear`` raises ``NullFunctionError`` there and an ES
  process must not call it. ``PYOPENGL_ANGLE_PATH`` names the directory
  holding ``libEGL.dll`` and ``libGLESv2.dll``.

The guard in :mod:`OpenGLContext.testing.desktopgl` shows that a process is clean:
:ref:`testing-es-only` describes ``run_without_desktop_gl``, ``forbid_desktop_gl``
and the ``no_desktop_gl`` marker. On Linux with Mesa, ``PYOPENGL_PLATFORM=egl`` and
the guard give a process that maps no ``libGL.so`` and no ``libOpenGL.so``: it maps
``libEGL``, ``libGLESv2`` and ``libGLdispatch``, and ``libGLX``, the X11
window-system library that PyOpenGL's Linux platform maps when it asks whether a
GLX context is current.

The checks that need the platform itself have not been run: an ES context on
ANGLE's Direct3D 11 backend on Windows, and one on Android. The plan
(``plans/RENDERING-BACKENDS.md``, "A GLES-only backend") lists them with the steps
that settle each.

What the device can do
----------------------

Code that needs a feature asks the device for it by name and never compares a
version number. :class:`~OpenGLContext.render.capabilities.RenderCapabilities`
is made from the strings the driver reports (``GL_VERSION``, the shading
language version and the extension names) and a dictionary of numeric limits:

.. code-block:: python

   from OpenGLContext.render.capabilities import RenderCapabilities

   device = RenderCapabilities.detect()          # the current context
   device.api, device.version, device.glsl_version
   device.has('compute')
   device.limit('max_texture_units')

``detect()`` answers once for each GL context. A device can also be built from
literal strings with ``RenderCapabilities.from_strings('OpenGL ES 3.1',
extensions)``, which needs no GL and is how the tests describe an ES 3.0, 3.1 or
3.2 device.

A feature is present when the API's version reaches the release that made it
core, or when an extension that provides it is listed. The table below lists
the 32 features; ``RenderCapabilities.has`` raises ``KeyError`` for any other name.

.. list-table::
   :header-rows: 1
   :widths: 26 37 37

   * - Feature
     - Desktop GL
     - OpenGL ES
   * - ``compute``, ``storage_buffers``, ``image_load_store``
     - 4.3, 4.3, 4.2 or the ARB extension
     - 3.1
   * - ``geometry_stage``
     - 3.2
     - 3.2, ``EXT_geometry_shader``, ``OES_geometry_shader``
   * - ``vertex_layer``
     - 4.6, ``ARB_shader_viewport_layer_array`` or ``AMD_vertex_shader_layer``
     - extension only: ``EXT_shader_viewport_index_layer``, ``NV_viewport_array2``
   * - ``texture_gather``
     - 4.0 or ``ARB_texture_gather``
     - 3.1
   * - ``indirect_draw``
     - 4.0 or ``ARB_draw_indirect``
     - 3.1
   * - ``multi_draw_indirect``
     - 4.3 or ``ARB_multi_draw_indirect``
     - extension only: ``EXT_multi_draw_indirect``
   * - ``tessellation``
     - 4.0
     - 3.2 or the ``EXT`` or ``OES`` extension
   * - ``cube_map_array``, ``texture_buffer``
     - 4.0, 3.1
     - 3.2 or the ``EXT`` or ``OES`` extension
   * - ``base_vertex``, ``multi_draw``
     - 3.2, 1.4
     - 3.2 or ``EXT_draw_elements_base_vertex`` (``multi_draw`` by extension only)
   * - ``immutable_storage``
     - 4.2
     - 3.0
   * - ``buffer_map_range``
     - 3.0 or ``ARB_map_buffer_range``
     - 3.0
   * - ``srgb_framebuffer_toggle``
     - 3.0 or ``ARB_framebuffer_sRGB``, ``EXT_framebuffer_sRGB``
     - extension only: ``EXT_sRGB_write_control``
   * - ``anisotropic_filtering``
     - 4.6 or ``ARB_texture_filter_anisotropic``, ``EXT_texture_filter_anisotropic``
     - extension only: ``EXT_texture_filter_anisotropic``
   * - ``framebuffer_texture``
     - 3.2
     - 3.2
   * - ``float_render_target``
     - 3.0
     - 3.2 or ``EXT_color_buffer_float``
   * - ``border_clamp``
     - 1.3
     - 3.2 or ``EXT_texture_border_clamp``
   * - ``depth_clamp``, ``clip_distance``, ``timer_query``
     - 3.2, 3.0, 3.3
     - extension only: ``EXT_depth_clamp``, ``EXT_clip_cull_distance``,
       ``EXT_disjoint_timer_query``
   * - ``npot_textures``
     - 2.0 or ``GL_ARB_texture_non_power_of_two``
     - 3.0
   * - ``polygon_mode``, ``get_tex_image``, ``get_buffer_sub_data``,
       ``draw_buffer``, ``point_size_state``, ``read_depth``
     - present
     - never present
   * - ``program_point_size``, ``frag_data_location``, ``seamless_cube_toggle``
     - 3.2, 3.0, 3.2 or ``ARB_seamless_cube_map``
     - never present

The render package and the backends
-----------------------------------

``OpenGLContext.render`` imports no graphics API. It holds what the engine
calls: :mod:`~OpenGLContext.render.capabilities` (the device description above),
:mod:`~OpenGLContext.render.backend` (the object that stands for one API),
:mod:`~OpenGLContext.render.shading` (the shader text step),
:mod:`~OpenGLContext.render.programs` (programs: compile, link, introspection, use),
:mod:`~OpenGLContext.render.draws` (draws and meshes),
:mod:`~OpenGLContext.render.state` (pipeline state and the per-context cache that applies it),
:mod:`~OpenGLContext.render.targets` (render targets, passes, read-backs, fences and timer queries),
:mod:`~OpenGLContext.render.immediate` (the calls the APIs spell differently),
:mod:`~OpenGLContext.render.compat` (the fixed-function pipeline, desktop OpenGL only),
:mod:`~OpenGLContext.render.depthprobe` and
:mod:`~OpenGLContext.render.device` (the device interface) and :mod:`~OpenGLContext.render.api` (the registry of APIs).
``OpenGLContext.backends`` holds the code that names an API's own calls and
constants, one package for each API: ``gl`` imports ``OpenGL.GL``, ``gles``
imports ``OpenGL.GLES3`` and loads no desktop binding, ``webgpu`` makes the WebGPU
device, and ``common`` is pure Python that the OpenGL backends use. A backend imports its own binding and ``common`` and never
another backend, so the two OpenGL backends share logic only through ``common``.
``backends.windowing`` holds the windowing libraries PyOpenGL binds (EGL, GLX, WGL, CGL,
GLUT and Tk), one module each: the window systems and the swap control import them from
there and name no ``OpenGL`` package of their own. GLFW, pygame, wxPython and Qt are
imported by their window systems directly.

A GL-family backend object is a subclass of
:class:`~OpenGLContext.backends.common.family.FamilyBackend`, which makes the delegations
to the API's kits from the modules the subclass names: ``immediate``, ``extensions``,
``shaders``, ``resources``, ``draws``, ``programs``, ``targets``, ``uniforms`` and
``depthprobe``.  The subclass sets ``api`` and supplies what differs between APIs
(``translate_shader``, ``read_state`` and ``compat`` in ``gl`` and ``gles``).

Every method of the GL-family protocols carries its contract in its docstring:
:class:`~OpenGLContext.render.resources.ResourceBackend`,
:class:`~OpenGLContext.render.programs.ProgramBackend`,
:class:`~OpenGLContext.render.targets.TargetBackend`,
:class:`~OpenGLContext.render.draws.DrawBackend` and
:class:`~OpenGLContext.render.backend.GLFamilyBackend` each open with the thread and
context a call runs in, the exceptions it raises and what the caller and the backend
guarantee.  A method says where ``gl`` and ``gles`` differ: ``texture_level_size`` on a name
that is no texture raises on desktop OpenGL and answers ``(0, 0)`` on ES; ``read_depth_pixel``
answers 1.0 on ES; ``polygon_mode`` answers False for line and point on ES;
``create_timer_queries``, ``set_viewport_array``, ``set_fixed_function_texturing`` and
``draw_elements_from`` raise ``DeviceUnavailable`` on ES.

What a context reports and does outside a draw goes through the backend as well.
:class:`~OpenGLContext.render.capabilities.RenderCapabilities` carries ``vendor``,
``renderer`` and ``version_text`` (the driver's strings), and the limits ``max_viewports``
(desktop GL 4.1 or ``ARB_viewport_array``) and ``video_memory_kb`` (where the driver
reports its memory; llvmpipe and softpipe report none). :mod:`~OpenGLContext.render.immediate` adds ``disable_attachment_blend``,
``set_viewport_array``, ``set_clip_distances``, ``set_srgb_framebuffer`` and
``compatibility_context``; ``polygon_mode`` takes a
:class:`~OpenGLContext.render.device.PolygonMode`. A backend names its binding's exception as
``api_error``, lists extensions as ``list_extensions``, reads its debug state tables as
``read_state`` (desktop GL only), and binds, releases and forgets contexts with
``bind_context``, ``release_current_context`` and ``forget_context``.
:func:`~OpenGLContext.render.programs.attribute_names` and
:func:`~OpenGLContext.render.programs.uniform_offsets` answer what a linked program reads.
``PrimitiveTopology.mode`` and ``IndexFormat.component_type`` are the numbers a geometry
names its primitive and index width by (glTF's, which the GL family shares), and the
winding and cull state a geometry sets is a ``FrontFace`` and a ``CullMode``.

The ``oglc-check`` rule OGC171 (openglcontext-checks) refuses ``OpenGL`` and ``wgpu``
imports in ``OpenGLContext/`` outside ``backends/``. It reports an ``import`` or ``from``
statement, and a call of ``importlib.import_module``, ``import_module`` or ``__import__``
whose argument is a string literal naming either package; a statement or call that imports
several of them is one finding naming each. It does not report a module name held in a
variable, an import function reached through another name, an API read from another
module's namespace, or ``OpenGL_accelerate``. ``pyproject.toml`` puts the engine
in the rule's ``boundary`` scope, exempts ``backends/**``, and lists the modules that
still import one as ``per-file-ignores`` lines between the ``graphics-api imports``
markers, one path to a line. The list holds ``testing/esreadback.py``, the test helper that makes ``glReadPixels``
answer RGB reads for the suite's desktop-GL tests on an OpenGL ES run. The fixed-function
pipeline (the matrix stack, client arrays, lights and materials, texture environments and
generation, display lists, bitmap and pixel fonts, the clip planes) is in
``backends/gl/compat``. Ruff's banned-api list names no
graphics API, so its checks on ``os.environ``, ``urllib`` and the rest run on every module.
``python tools/gl_surface.py`` reports the calls those modules still make, by package,
and ``--ignores`` writes the lines. ``tests/unit/backends/test_backend_boundary.py`` fails when
a module off the list imports an API or a module on it no longer does, when the OGC171
configuration stops covering a new module, when ``render/`` or ``backends/common``
imports an API, when a backend imports another backend, when a module outside
``backends/gl/compat`` calls a fixed-function entry point, when ``backends/gles``
imports a desktop binding, and when a module outside ``backends/`` imports a backend
package of one API (``backends.gl``, ``backends.gles``, ``backends.webgpu``). Code
outside ``backends/`` reaches a backend through ``render.backend.current`` and the
``render/`` protocols; ``backends.common`` and ``backends.windowing`` are open to every
module. The only importers of a backend package are the window systems that make a
WebGPU or Vulkan device and ``testing/glcontext.py``; they are listed in
``BACKEND_IMPORTERS`` in ``tools/gl_surface.py``, each with its reason. Tests and tutorials that are about desktop OpenGL keep
importing ``OpenGL.GL``; the rule covers the engine's package only.

The same test fails when a module of ``scenegraph/`` or ``character/`` imports a render
pass (a ``*pass`` module of ``passes/``, or one of ``passes/device/``) outside ``if TYPE_CHECKING:``. A node
gets what only a pass has through :mod:`OpenGLContext.render.passhooks`, where
``passes.renderpass`` registers it: the joint palette of a WebGPU device, a panorama made
ahead of its frame, the frame's lights, the box of a geometry and the draw of a volume. What
both sides need and no API is named by is in a module of its own: the bits of a material
block's flags word (:mod:`OpenGLContext.render.materialflags`), the normal matrix
(:mod:`OpenGLContext.render.matrices`), the colour an appearance gives geometry that has
none (:mod:`OpenGLContext.scenegraph.appearancecolor`) and the stand-in for the pass's
programs while an appearance's own one draws (:mod:`OpenGLContext.render.appearanceprogram`).
A node that compiles a program links it with
:func:`OpenGLContext.passes.programlink.link_program`.

:func:`OpenGLContext.render.backend.current` answers the backend the calling
thread draws with. A context owns its backend, ``context.backend``, and code that
holds a context asks it. ``current()`` is GL's own "current context" model: the
context makes an :class:`~OpenGLContext.render.backend.Activation` when it is made,
enters it on each thread that makes the context current (``setCurrent``) and closes
it when it is destroyed, on whichever thread destroys it. A closed activation answers
nothing. A thread with no open activation of its own (a loader thread) takes the backend of
the activation a context entered most recently in the process and has not closed, so the
buffers and textures it builds are made on the binding that context draws with; where no
activation is open, it takes the backend ``OPENGLCONTEXT_API`` names (read once; see
``render.api.environment_api``), and ``gl`` where it names none. A process drawing
with contexts of two APIs at once gives such a thread the API of the one entered last.
A thread that draws through a context made elsewhere enters that context's activation
first. The upload thread has a GL context of its own and enters ``activation.derive()``,
an activation of the same backend with a state cache of its own that closes with the
context's. ``context.capabilities`` is the
:class:`~OpenGLContext.render.capabilities.RenderCapabilities` of the context's
driver, read at the first ask while the context is current; a context of an API with
``drives_current_context`` False (WebGPU) raises ``DeviceUnavailable``, since it has no
driver report to read.
``context.drawingPass()`` is the pass that draws the context. A device-driven context's
pass is kept by its backend (``backend.drawing_pass(context)``), since there is no GL
context to key one on.
``render.backend.use(backend)`` activates one for the body of a ``with`` block.
``render.backend.current_gl()`` answers the current backend as one driven by
calls on the current context (``gl`` and ``gles``), and raises for ``webgpu``,
whose device is a ``WebGPUDevice`` (``backends.webgpu.device``), made by its window system.
``RenderCapabilities.detect()``, ``render.shading`` and ``render.immediate`` act
through the current backend. A context made outside ``Context`` (the test
fixtures ``gl_window``, ``es_window`` and ``hidden_window`` make them) names its
API the same way, and a program that makes its own context calls
``render.backend.activate(backends.for_api('gles'))`` for an ES one, and closes the
activation it returns when it destroys the context. A backend's kit that reads something
from a context, such as which entry points that context has or the uniform buffer offset
alignment, keeps it in ``render.backend.memo(kit)``, a table of the calling thread's
activation, so each context is asked once and two contexts of one API keep separate answers;
a thread with no activation of its own has no table and the answer is worked out at each ask.

:mod:`OpenGLContext.render.device` is the device interface, and the only one: no other
module defines a class of the same name (``tests/unit/backends/test_device_interface_duplicates.py``
holds that). A ``Device`` makes buffers, textures, samplers and pipelines, records a ``Frame`` of
render and compute passes, and submits it. Placed geometry for ray queries is in
:mod:`OpenGLContext.render.rays`, and the lists of draws a pass gives in one call are in
:mod:`OpenGLContext.render.batcheddraws`. The module holds:

- enums for what every API names differently: ``TextureFormat``,
  ``VertexFormat``, ``FilterMode``, ``MipmapMode``, ``WrapMode``,
  ``CompareFunction``, ``BlendFactor``, ``BlendOperation``,
  ``PrimitiveTopology``, ``CullMode``, ``FrontFace``, ``IndexFormat``,
  ``BindingKind``, ``LoadOp``, ``StoreOp`` and ``ShaderStage``, and the flags
  ``BufferUsage``, ``TextureUsage`` and ``ShaderStages``. A backend maps each member to its
  API's constant, and no description holds an API constant. A member's string value is WebGPU's
  spelling, which is what ``WebGPUDevice`` hands to wgpu;
- frozen descriptions that check themselves when they are made:
  ``TextureDescription``, ``SamplerDescription``, ``ProgramDescription`` (and
  ``SourceProgram``, the program of a device that compiles when it makes a pipeline),
  ``PipelineDescription`` (with ``VertexLayout``, ``VertexAttribute``, ``BlendState``,
  ``DepthState`` and ``BindingLayout``), ``ComputePipelineDescription`` and
  ``RenderPassDescription`` (with ``ColorAttachment`` and ``DepthAttachment``);
- ``UniformBlockLayout.std140``, the byte offset, array stride and size of each
  field of a uniform block under the std140 rules;
- the classes a device-driven backend implements: ``Device``, ``Frame``,
  ``RenderPassEncoder``, ``ComputePassEncoder``, ``Buffer``, ``Texture``, ``Sampler``,
  ``Pipeline``, ``BindGroup``, ``Readback``, ``GpuTimer`` and ``Surface``, with the
  ``BufferBinding``, ``TextureBinding`` and ``SamplerBinding`` a bind group is made from.
  ``BindGroup.textures()`` answers the textures a group shows, and ``Frame.hold(group)`` counts a
  group as in use before a command names it.

``FrameList`` (``OpenGLContext.render.framelist``) is a ``Frame`` that keeps the passes opened on it as a
list and records them into a device's frame when it is played (:ref:`guide-frame-list`).

``WebGPUDevice`` (``OpenGLContext.backends.webgpu``) implements ``Device``. Its calls take
plain arguments where a frame makes many of them (``create_buffer``, ``create_texture``,
``create_bind_group``, ``Frame.render_pass``) and a description where a pipeline is made once
(``create_pipeline(PipelineDescription)``). A ``BlendState`` has an operation for the colour
channels and one for alpha, and a ``DepthState`` offsets depth by ``bias`` steps of the format, which
WebGPU takes as a whole number: a fractional bias raises ``DeviceUnavailable``, as do a blend factor, a
topology, a texture format, a shader stage or a sample count WebGPU does not have. A
``TextureUsage`` or ``BufferUsage`` flag with no WebGPU counterpart (``PIXEL_PACK``, ``TEXEL``,
``STORAGE`` on a texture) raises ``DeviceUnavailable`` when the resource is made.

The GL and ES render passes draw through the ``render`` protocols for programs, draws,
state and targets, which take this module's enums and descriptions and which the ``gl`` and ``gles``
backends implement; they do not implement ``Device``, whose frame-and-encoder model is the
explicit APIs'.

.. _renderapi-frame-flow:

A frame on each API
~~~~~~~~~~~~~~~~~~~

``Context.OnDraw`` runs the event cascade, makes the context current and calls
``context.renderPasses(context)``. For a GL-family API that is the engine's
``FlatPass``, cached under the current GL context; the pass draws through the
``render`` protocols, which reach the backend through ``current_gl()``. For a
device-driven API it is the pass the backend holds, ``backend.drawing_pass(context)``,
which records a frame on the window system's device. Both passes end by calling
``context.presentFrame()``, which takes a pending screenshot and calls the window
system's ``swap()``.

.. mermaid::

   sequenceDiagram
       participant L as Main loop
       participant C as Context
       participant W as WindowSystem
       participant P as FlatPass (passes/)
       participant R as render.* protocols
       participant B as GLBackend or GLESBackend
       L->>C: OnDraw(force)
       C->>C: DoEventCascade()
       C->>W: setCurrent(): makeCurrent()
       W-->>C: the context handle
       C->>C: activation.enter()
       C->>B: bind_context(handle)
       C->>P: renderPasses(context), the pass cached under the GL context key
       P->>R: draws, state, targets, programs, uniforms
       R->>B: current_gl() answers the backend
       B->>B: calls on the current context through its binding
       P->>C: presentFrame()
       C->>W: SwapBuffers() calls swap()
       C->>C: unsetCurrent()

A GL-family frame, as ``gl`` and ``gles`` draw it.

.. mermaid::

   sequenceDiagram
       participant L as Main loop
       participant C as Context
       participant B as WebGPUBackend
       participant P as DevicePass (passes/device/devicepass.py)
       participant W as WebGPUWindowSystem
       participant D as WebGPUDevice
       L->>C: OnDraw(force)
       C->>C: DoEventCascade(), setCurrent()
       C->>B: drawing_pass(context)
       B-->>C: the DevicePass held on the context
       C->>P: pass(context)
       P->>W: liveDevice()
       W-->>P: the device, a new one after a loss
       P->>P: prepare(context), upload(device, planned)
       P->>D: begin_frame()
       P->>D: begin_pass(frame, ...) for shadow maps, mirrors, views, picks, bloom, overlay
       P->>D: submit(frame)
       P->>C: presentFrame()
       C->>W: SwapBuffers() calls swap(), which presents to the window or leaves the frame for readFrame()

A WebGPU frame. The passes are listed, recorded into one ``Frame`` of the device, and ``submit`` runs it.

.. _renderapi-lifetime:

Context and resource lifetime
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A backend object is made once for the process and shared by every context and thread.
What belongs to one context lives in the context's ``Activation``: its memo tables
(``Activation.memo(owner)``) and its pipeline state cache (``Activation.state()``). A
thread that has no activation of its own, such as a loader thread, builds objects on
the backend of the activation entered most recently in the process and has no memo
table. The upload thread enters ``activation.derive()``, which has a state cache of
its own. A context ends by telling the caches while its GL context is still current,
then the backend, then destroying the window; the activation closes last, from any
thread.

.. mermaid::

   sequenceDiagram
       participant Ctx as Context
       participant Act as Activation
       participant B as Backend
       participant T as Render thread
       participant L as Loader thread
       participant U as UploadThread
       participant WS as WindowSystem
       Ctx->>B: render.api.for_api(name), one object for the process
       Ctx->>Act: Activation(backend), enter()
       Ctx->>WS: open(definition)
       T->>Act: enter() in each setCurrent()
       Ctx->>B: bind_context(handle) in each setCurrent()
       L->>B: render.backend.current(): no activation here, so the newest one open in the process
       U->>Act: derive(), then enter() on the upload thread
       Ctx->>WS: releaseWindow(): release()
       WS->>Ctx: releaseContextResources(handle), the context still current
       Ctx->>Ctx: contextresources.context_lost(): the caches delete their names
       Ctx->>B: forget_context(handle)
       WS->>WS: destroy the window and its context
       Ctx->>Act: close() from any thread, and derived activations close with it
       Act-->>T: current() no longer answers this backend

A device-driven API has no GL context to lose. Its window system owns the device and
closes it in ``release()``. A device the driver took away reports ``lost``, every call
on it raises ``DeviceClosed``, and the window system's ``liveDevice()`` makes another
and the pass starts its resources again (:ref:`device loss <webgpu-device-loss>`).

.. _renderapi-components:

What each backend provides
~~~~~~~~~~~~~~~~~~~~~~~~~~

Paths are relative to ``OpenGLContext/backends/`` unless they name another package.

.. list-table::
   :header-rows: 1
   :widths: 18 20 20 24 18

   * - Role (protocol)
     - ``gl/``
     - ``gles/``
     - ``webgpu/``
     - Shared, ``common/``
   * - Backend object (``render.backend.Backend``)
     - ``backend.py``: ``GLBackend``
     - ``backend.py``: ``GLESBackend``
     - ``__init__.py``: ``WebGPUBackend``
     - ``family.py``: ``FamilyBackend``, the base of ``gl`` and ``gles``
   * - Driver report (``read_driver``, ``DriverReport``)
     - ``FamilyBackend.read_driver``
     - ``FamilyBackend.read_driver``
     - raises ``DeviceUnavailable``
     - ``driver.py``: ``read_report``
   * - Resources (``ResourceBackend``)
     - ``resources.py``: ``KIT``
     - ``resources.py``: ``KIT``
     - ``WebGPUDevice.create_buffer``, ``create_texture``, ``create_sampler``
     - ``resources.py``: ``ResourceKit``
   * - Programs (``ProgramBackend``)
     - ``programs.py``, ``shaders.py``
     - ``programs.py``, ``shaders.py``
     - ``backends/common/pipelines.py``: a ``PipelineDescription`` from a ``PipelineState``; ``Device.create_pipeline``
     - ``programs.py``: ``ProgramKit``
   * - Draws (``DrawBackend``)
     - ``draws.py``: ``KIT``
     - ``draws.py``: ``KIT``
     - ``backends/common/passdraws.py``: ``PassDraws``, which records into a render pass
     - ``draws.py``: ``DrawKit``
   * - Targets (``TargetBackend``)
     - ``targets.py``: ``KIT``
     - ``targets.py``: ``KIT``
     - ``backends/common/renderpasses.py``: ``begin_pass``; ``Frame.render_pass``
     - ``targets.py``: ``TargetKit``
   * - Pipeline state (``StateCache``)
     - ``make_state_cache()``
     - ``make_state_cache()``
     - none: state is part of the pipeline description
     - ``state.py``: ``GLStateCache``
   * - Uniform blocks (``render.uniforms``)
     - ``uniforms.py``
     - ``uniforms.py``
     - none: a block is a device buffer the pass writes
     - ``uniforms.py``: ``UniformKit``
   * - Calls that differ (``render.immediate``)
     - ``immediate.py``
     - ``immediate.py``
     - none
     - ``immediate.py``
   * - Shader text (``render.shading``)
     - ``dialect.py``: the text as written
     - ``dialect.py``: ``ShaderDialect``
     - Slang in ``shaders/slang`` (``render/slang.py``) and WGSL in ``shaders/*.wgsl``, joined by ``passes/shadersource.py``
     - ``shadertext.py``
   * - Depth probe (``DepthProbe``)
     - ``depthprobe.py``
     - ``depthprobe.py``
     - none
     - ``depthprobe.py``
   * - Extension lists, state tables
     - ``extensions.py``, ``statereport.py``
     - ``extensions.py``; ``read_state`` raises
     - none
     -
   * - Fixed-function pipeline (``Compat``)
     - ``compat/``
     - ``compat`` raises ``DeviceUnavailable``
     - absent
     -
   * - Device (``render.device.Device``)
     - none
     - none
     - ``backends/webgpu/device.py``: ``WebGPUDevice``
     -
   * - Surface (``render.device.Surface``)
     - none
     - none
     - ``backends/webgpu/surface.py``: ``WgpuSurface``
     -
   * - Render pass
     - ``FlatPass`` of ``passes/``
     - ``FlatPass`` of ``passes/``
     - ``passes/device/devicepass.py``: ``DevicePass``
     -
   * - Window systems (``WindowSystem.apis``)
     - every one that lists ``gl``
     - ``egl``, ``glfw``
     - ``windowsystem/webgpu.py``, ``windowsystem/webgpuwindow.py``
     -

.. mermaid::

   classDiagram
       class Backend {
           <<Protocol>>
           api
           drives_current_context
           context_key()
           read_driver()
           bind_context()
           release_current_context()
           forget_context()
           drawing_pass()
       }
       class GLFamilyBackend {
           <<Protocol>>
           ResourceBackend
           ProgramBackend
           DrawBackend
           TargetBackend
           api_error
           translate_shader()
           make_state_cache()
       }
       class FamilyBackend {
           kits of backends/common
       }
       class GLBackend {
           compat
       }
       class GLESBackend
       class WebGPUBackend {
           draws()
           gpu_skeleton()
       }
       class Device {
           <<abstract>>
           create_buffer()
           create_texture()
           create_pipeline()
           begin_frame()
           submit()
       }
       class WebGPUDevice
       class WindowSystem {
           <<abstract>>
           apis
           open()
           makeCurrent()
           swap()
       }
       class WebGPUWindowSystem
       Backend <|-- GLFamilyBackend
       GLFamilyBackend <|.. FamilyBackend
       FamilyBackend <|-- GLBackend
       FamilyBackend <|-- GLESBackend
       Backend <|.. WebGPUBackend
       Device <|-- WebGPUDevice
       WindowSystem <|-- WebGPUWindowSystem
       WebGPUWindowSystem ..> WebGPUDevice : makes

Uniform blocks
~~~~~~~~~~~~~~

The engine's programs read their uniforms from std140 blocks that a buffer holds.
:mod:`OpenGLContext.render.blocks`
registers each block by its GLSL name, with one binding point for every program, so a
buffer bound once at a binding serves every program that declares the block. A program is
pointed at the binding points once, when ``render.shading.compileProgram`` links it, and the
backend checks each block's size against the driver then: a GLSL declaration whose members or
order differ from the ``UniformField`` list raises ``RuntimeError`` at the link. A driver
may report a block's size as the end of its last member; a size less than 16 bytes under the
layout's, which std140 rounds up to 16, is accepted. A ``UniformField`` with ``count`` above 1
is an array; ``count=1`` is a single value, and ``count=1, array=True`` is a GLSL array of one
element (``float x[1]``), whose elements lie 16 bytes apart and are named ``x[0]``.

``UniformValues`` is one record of a block in memory. ``values.set('lights[1].position', p)``
writes a member by name; a matrix is written in the order ``glUniformMatrix*`` takes with no
transpose, ``transpose=True`` reads it as rows, and an array takes a sequence no longer than its
count. ``UniformBlockLayout.std140`` gives each member its byte offset: a ``vec3`` takes 16 bytes
unless a float follows it, an array element or a matrix column takes 16, and a ``UniformStruct``
aligns to 16. ``render.uniforms.make_buffer(layout, records)`` makes the GPU buffer on the
current backend. A buffer of one record takes ``update(values)``, which writes only when the bytes
differ from what it holds, then ``bind(binding)``. A buffer of several records is a ring for values
that change every draw: ``push(values, binding)`` writes the next record, binds it and answers its
index, and the ring starts over with fresh storage after the last record while draws already
issued keep reading theirs. The GL backend uses ``glBindBufferRange`` for both; the ES backend
makes the same calls through ``OpenGL.GLES3`` in a module of its own.

.. list-table::
   :header-rows: 1
   :widths: 22 10 68

   * - Block
     - Binding
     - Read by
   * - ``DisplayBlock``
     - 3
     - Every program that includes ``_tonemap_inc.glsl``: the tone curve, colour space, document flag
       and exposure of the frame. ``passes.tonemapping.commit_display`` writes it.
   * - ``FogBlock``
     - 4
     - Every program that includes ``_x3d_fog_inc.glsl``: the fog mode, density and colour.
       ``passes.frameblocks.commit_fog`` writes it.
   * - ``ClipBlock``
     - 5
     - Every program that includes ``_clipplane_inc.glsl``: the count and the eight planes of
       X3D's ClipPlane. ``frameblocks.commit_clip_planes`` writes it.
   * - ``PassBlock``
     - 6
     - Every program that includes ``_oit_inc.glsl``: whether the draw writes the
       order-independent transparency targets. ``frameblocks.commit_oit`` writes it.
   * - ``MaterialBlock``
     - 1
     - The PBR program's per-material factors (``pbr.frag``): 73 structs of 224 bytes. The pass fills
       and binds the buffers; the backend points each program at the binding when it links it and
       checks the block's size.
   * - ``ViewBlock``
     - 2
     - The table of views a shared draw reaches. A program compiled for a number of views has a block of
       that length (``render.blocks.view_block_registry``).
   * - ``LightBlock``
     - 8
     - Every program that includes ``_lights_inc.glsl``: the frame's eight light slots, the
       scene ambient and the ``lightsOff`` mask. ``frameblocks.set_light``, ``set_num_lights``,
       ``set_scene_ambient`` and ``set_lights_off`` write it, and a node that draws with a program
       of its own lights it the same way (``frameblocks.SharedLights``).
   * - ``RouteBlock``
     - 7
     - Every program compiled for a shared draw of several views (``_multiview_inc.glsl``): the view
       mask of the geometry strategy and the count and list of the vertex strategy.
       ``frameblocks.commit_view_route`` writes it.
   * - ``OverlayBlock``
     - 16
     - The UI overlay program: the surface size.
   * - ``SkyBlock``
     - 16
     - The panorama sky program: its matrix, exposure and the HDR output flag.
   * - ``GroundBlock``
     - 16
     - The terrain splat program: matrices, sun, ambient and constants, one ring record for each patch.
   * - ``VegBlock``
     - 16
     - The instanced vegetation programs (mesh, clump and card): matrices, sun, ambient, fades and
       the LOD window, one ring record for each draw.
   * - ``SplatBlock``
     - 16
     - The Gaussian splat program: matrices, viewport and flags, one ring record for each draw.
   * - ``ParticleBlock``
     - 16
     - The particle programs: the look, matrices and material of one system, one ring record for
       each system.
   * - ``CullBlock``
     - 16
     - The vegetation culling compute program: planes, disc and counts, one ring record for each dispatch.
   * - ``BackdropBlock``, ``FacesBlock``
     - 16
     - The sky sphere's matrices and the cube background's matrix.
   * - ``VolumeBlock``
     - 16
     - A volume program: the matrices, sizes and flags every volume has and the values of its
       styles. The block is declared from the plan (``volumepass.block_fields``), so its layout
       belongs to the program and is bound with ``bind_blocks`` and a registry of its own.
   * - ``BloomBlock``
     - 16
     - The bloom chain's three programs: the tile, the clamp, the blur step and the pass's own value,
       written whole before each draw into a ring.
   * - ``OitComposeBlock``
     - 16
     - The order-independent transparency composite: the view's origin in the window.
   * - ``SkeletonBlock``
     - 16
     - The skeleton compute programs (``character/gpuskeleton.py``): joints per figure, figures,
       mask stride, target count and joints per target, one record for each dispatch.
   * - ``IblBlock``
     - 16
     - The image-based-light convolutions: the environment's turn and scale, the face, the
       roughness and the levels, one ring record for each face drawn.

A block from binding 16 up is local to its owner, who commits it before each draw that reads it,
so local blocks of different owners share the point. A block below 16 is shared: its binding point
is its own, one buffer per context serves every program, and
``render.uniforms.shared_blocks().state(block)`` is where the owners write it.

The scene programs (lit, vertex-colour, unlit, point, line, wide-line, depth and the PBR variants)
read their display, fog, clip planes, lights, multiview route and material factors from blocks.
Their other uniforms (the per-draw matrices, the per-draw material of the vertex-colour program, shadows, texture
layers, projectors, zones, wave, skinning, texture generation, fill style, point size, dashes and the
sampler units) are set one at a time through ``render.uniforms.foreign_setter``, which calls the
current backend, so no pass calls ``glUniform*``. ``SceneShaderProgram._set_uniform`` caches each
value and flushes the draw queue before a change; the blocks move these into buffers when there is
a place before each draw to write a record once.

A sampler is not a member of a block, and the ``layout(binding = n)`` qualifier is not in
desktop GL 3.3 or ES 3.0. ``render.uniforms.set_sampler_units(program, {'name': unit})`` gives a
program's samplers their units. A program someone else wrote, an X3D ``ComposedShader``, has
uniforms its author named, and ``render.uniforms.set_foreign`` sets those by name and GLSL type.

Buffers, textures, samplers and vertex arrays
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

:mod:`OpenGLContext.render.resources` is the engine's way to make and change GPU memory. Every
backend answers ``create_buffer(usage, size, data, hint)``, ``create_texture(description)`` and
``create_sampler(description)``, and each object has ``write`` (a sub-upload), ``read`` and
``delete``. A texture is described by a ``TextureDescription`` (width, height,
``TextureFormat``, ``TextureUsage``, mip levels, layers, ``cube``, ``array``, depth, samples),
whose ``kind`` is the sampler type it makes: 2D, 2D array, cube, cube array, 3D or multisampled.
Formats, filters, wrap modes and usages are the enums of ``render.device``; each backend maps them
to its own values, so no engine module names an API constant for them.

A GL-family backend (``gl`` and ``gles``) is driven by calls on the current context, so its objects
also carry the verbs a draw loop uses:

- ``Buffer.bind()``, ``bind_base(index)``, ``replace(data)`` (new storage, which orphans the old),
  ``unbind()``, and ``write`` and ``read``, which go through ``GL_COPY_WRITE_BUFFER`` and
  ``GL_COPY_READ_BUFFER`` and never change the vertex array that is bound. ``copy_from(source, size,
  source_offset, offset)`` copies a range from another buffer on the device and raises ``ValueError`` where
  either range leaves its buffer. ``BufferHint`` is
  ``STATIC``, ``DYNAMIC``, ``STREAM`` or ``READBACK``.
- ``Texture.bind(unit)`` and ``unbind``, ``specify`` (define a level of a texture with no
  immutable storage), ``specify_compressed``, ``write``, ``write_compressed``,
  ``generate_mipmaps`` and ``try_generate_mipmaps`` (False where the format has no chain to make),
  ``copy_from_framebuffer`` (a texture with alpha copied from a framebuffer without it gets
  an alpha of one, on ES through a blit), ``copy_to`` (image to image where the context has it), ``read``,
  ``set_sampling(SamplerDescription)``, ``set_swizzle``, ``set_mip_range`` and ``attach_buffer``
  (a texel buffer).
- ``Sampler.bind(unit)``.
- ``VertexArray.attribute(location, buffer, VertexFormat, stride, offset, divisor)``, ``layout``
  (every attribute of a ``VertexLayout``), ``set_divisor``, ``set_index_buffer``, ``disable``,
  ``bind`` and ``unbind``.

``Buffer.bind`` and ``VertexArray.bind`` are ready-made ``functools.partial`` objects, so a bind
in a draw loop is the binding's own call. A texture given pixels from an array takes the
format's channel count, so a ``(height, width, 3)`` array does not go into an RGBA texture, and an
array of ``float32`` is a ``FLOAT`` upload on every API. A new texture has no sampling parameters
set: ``set_sampling`` or a bound sampler object gives them. A compressed upload on ES passes the
byte count of the data, as ES's call takes it.

Code that holds only a GL name (a cache of ids, a texture another module made) uses the
module-level calls: ``delete_buffers``, ``delete_textures`` and ``delete_vertex_arrays``;
``adopt_texture(name, kind)`` (an object over a name, which ``copy_to`` and ``read`` take);
``bind_texture(kind, name, unit)``, ``bound_texture(kind)``, ``select_texture_unit`` and
``active_texture_unit``; ``bind_buffer_base(usage, index, name)``; ``unbind_buffer``;
``point_attribute`` (a vertex attribute of the bound buffer, for a client or constant array),
``disable_attribute``, ``set_bound_attribute_divisor`` and ``set_constant_attribute``;
``texture_level_size``; ``texture_deleter(name)``, the callback a weak reference calls to delete a
texture its owner dropped; ``finish``; and ``context_identity``, ``share_context`` and
``forget_context``, which say which contexts share objects. ``array_buffer(data, usage)`` is a
buffer that holds a NumPy array and re-uploads it when it changes (``update``), for code that
keeps an array beside its buffer.

The GL and GLES backends share one implementation, ``backends/common/resources.py``, which takes
its binding module (``OpenGL.GL`` or ``OpenGL.GLES3``) from the backend that builds it; the ES
backend imports no desktop binding. A WebGPU device makes its buffers, textures and samplers through
``Device.create_buffer``, ``create_texture`` and ``create_sampler``, which are not these calls. WebGPU has no
3-channel formats, clamp-to-border, or buffer usages for pixel transfers and texel views; a device call that
needs one raises ``DeviceUnavailable``. The Vulkan device refuses the 3-channel formats the same way.

``OpenGLContext.texture`` keeps one backend texture in ``Texture.gpu`` (``Texture.texture`` is its
GL name, ``Texture.kind`` its ``TextureKind``) and describes a source image as an ``ImageLayout``
(``RGB``, ``RGBA``, ``LUMINANCE``, ``LUMINANCE_ALPHA``). A one or two channel image is stored as
a one or two channel texture with a swizzle that makes a sample ``(L, L, L, 1)`` or
``(L, L, L, A)``. ``scenegraph.sampler.apply_sampler(texture, sampler)`` sets a sampler, as
``sampler_of`` reads it from a node, on any object with a ``gpu`` texture.

What stays outside the interface: the legacy ``ImageTexture`` node's integer ``minFilter`` and
``magFilter`` fields and the pixel-store calls of the read-back paths. The fixed-function
pipeline's texturing (the texture environment, coordinate generation, client arrays,
``DrawPixels``) is :ref:`render.compat <render-compat>`.

Shader source
-------------

Shaders are written once, as GLSL 330 core with ``#include`` and define
injection. The backend whose context is current makes the text its compiler takes.
The desktop backend (``OpenGLContext.backends.gl.dialect``) returns the source as
written. The ES backend's
:class:`~OpenGLContext.backends.gles.dialect.ShaderDialect` gives an ES device:

- the ``#version`` line of its own shading language (``320 es``, ``310 es`` or
  ``300 es``);
- the precision defaults an ES shader has to declare, ``highp`` throughout, placed before the first declaration; where that declaration is inside a ``#if`` block they go before the block, so a program whose branch is not compiled in has them;
- ``GL_ARB_*`` ``#extension`` lines dropped where ES has the feature as core
  (``explicit_attrib_location``, ``uniform_buffer_object`` and
  ``draw_instanced`` from 3.0, the compute, storage buffer and image extensions
  and ``explicit_uniform_location`` from 3.1, ``gpu_shader5`` from 3.2), and
  cube map arrays requested by their ``EXT`` form below 3.2;
- the extension a built-in needs, requested where the device has it:
  ``gl_ClipDistance``, ``samplerBuffer`` (and its integer forms),
  ``samplerCubeArray`` (and ``samplerCubeArrayShadow``) and a geometry stage
  below 3.2.  A precision default names one of those types only where the shader
  asks for its extension.  A type named in a comment, or under an ``#ifdef`` or
  an ``#if`` of one integer that leaves the lines out, asks for nothing.

``#line`` directives keep the compiler's line numbers the author's after the
lines the dialect inserts. A shader that names something the device cannot do at
all raises :class:`~OpenGLContext.render.shading.ShaderDialectError` naming it: ``gl_ViewportIndex`` has no ES
form, and ``gl_ClipDistance`` on a device without ``clip_distance`` is refused
before the driver receives it.

Every program the engine makes goes through
:func:`OpenGLContext.render.programs.create_program` (see `Programs`_ below).
``OpenGLContext.render.shading.translate(source, stage)`` is the text step alone,
for a shader that something other than the engine compiles.
:func:`~OpenGLContext.render.shading.compileShader` and ``compileProgram`` take what
``OpenGL.GL.shaders`` takes and ask the current backend, for a program built on the engine
that compiles shader objects itself; ``compileProgram`` takes ``validate=False`` to skip
validation against the current state. The ES backend raises ``RuntimeError`` subclasses
named ``ShaderLinkError``, ``ShaderCompilationError`` and ``ShaderValidationError`` from
those two.

Programs
~~~~~~~~

:mod:`OpenGLContext.render.programs` makes a program from a
:class:`~OpenGLContext.render.device.ProgramDescription`, the source text of each stage
(vertex, tessellation control and evaluation, geometry, fragment, or compute alone).
``create_program(description, attributes, blocks, validate, outputs)`` runs the backend's
text step over each stage, compiles, binds the vertex input locations ``attributes`` names
(``scenegraph.vertexsemantics`` fixes the engine's), binds fragment outputs by name on an API
that does so, links, and points the program's uniform blocks at the engine's binding points
(``blocks`` adds a registry of the caller's own). ``build_program(vertex=..., fragment=...,
geometry=..., compute=..., label=...)`` is the same call with the stages as keywords.

A stage the compiler or the linker refuses raises :class:`~OpenGLContext.render.programs.ProgramError`,
a ``RuntimeError`` that holds the stage (``'vertex'``, ``'fragment'``, ``'link'`` and so on), the
driver's log, the source as written and ``lines``, the ``(number, text)`` of each source line the
log names. Its message shows those lines under the log. A stage the device cannot have, such as a
tessellation stage on ES below 3.2 or a source that names ``gl_ViewportIndex`` on ES, raises the same
error. No program is left behind by a failure.

The result is a ``ProgramObject``: ``id`` (the program's name; 0 once deleted), ``use()``,
``delete()``, ``validate()`` (:class:`ProgramError` of stage ``'validate'`` where the program cannot
run against the state in force), ``uniform_location(name)`` (asked of the driver once),
``attribute_location(name)`` and the introspection ``uniforms()`` and ``attributes()``: each active
uniform as a ``ProgramUniform`` of ``name``, GLSL ``kind`` (``'vec3'``, ``'sampler2D'``), ``size``,
``location`` and ``array``, and each vertex input as a ``ProgramAttribute``. A uniform that is a member
of a block is not listed.

Code that holds the name only calls the module-level ``use_program(name)``, ``current_program()``,
``delete_program(name)``, ``uniform_location(name, uniform)``, ``attribute_location(name, input)``
and ``info_log(name)``, which are the binding's own calls on the current backend. A hot path resolves the
backend once, ``context.backend.use_program``, and keeps the method. Compute programs are run with
``dispatch_compute(x, y, z)`` and ``memory_barrier(MemoryBarrier)``, which names what the dispatch wrote
(``STORAGE_BUFFER``, ``VERTEX_ATTRIBUTES``, ``COMMAND``, ``BUFFER_UPDATE``, ``UNIFORM_BUFFER``). The
tessellation patch size is ``render.immediate.set_patch_vertices``, which answers False where the
device has no tessellation.

The GL and GLES backends share one implementation, ``backends/common/programs.py``, over their own
binding. A program is deleted with the context that made it current; ``VRML97``, X3D and the engine's
own programs go through the same calls.


.. _draws:

Draws and meshes
~~~~~~~~~~~~~~~~

:mod:`OpenGLContext.render.draws` is how the engine puts primitives on the target. The verbs are those of
:class:`~OpenGLContext.render.device.RenderPassEncoder`, in the GL family's order of arguments, and take the
topology (:class:`~OpenGLContext.render.device.PrimitiveTopology`) at each draw:

.. list-table::
   :header-rows: 1
   :widths: 38 62

   * - Function
     - What it draws
   * - ``draw_arrays(topology, count, first=0, instances=1, first_instance=0)``
     - ``count`` vertices of the bound vertex inputs from ``first``.
   * - ``draw_elements(topology, count, format=UINT32, first_index=0, instances=1, base_vertex=0, first_instance=0)``
     - ``count`` indices of the bound index buffer from index ``first_index``; ``base_vertex`` is added to each index.
   * - ``draw_elements_from(topology, indices, instances=1)``
     - Indices held in client memory; the compatibility profile's form, which only desktop GL has.
   * - ``multi_draw_arrays(topology, firsts, counts)``, ``multi_draw_elements(topology, counts, first_indices, format, base_vertices)``
     - Several ranges of one topology in one call where the API has such a call, and in a loop where it has not.
   * - ``draw_indirect(topology, offset=0, indexed=None, buffer=None)``
     - The arguments held in the indirect buffer at ``offset``; ``indexed`` is the index format of an indexed draw.
   * - ``multi_draw_indirect(topology, count, offset=0, indexed=None, buffer=None, stride=0)``
     - ``count`` draws from the commands held in the indirect buffer from ``offset``, ``stride`` bytes apart (0 for commands that
       follow each other); one ``glMultiDraw*Indirect`` call where the API has it and a ``draw_indirect`` each where it has not.
       A command of an indexed draw is five 32-bit words (index count, instance count, first index, base vertex, first
       instance) and of an arrays draw four.

``PrimitiveTopology.from_mode(n)`` and ``IndexFormat.from_component_type(n)`` read the numbers glTF gives
primitive modes (0 points to 6 triangle fan, 14 patches) and index types (5123, 5125), which the geometry
nodes carry. ``LINE_LOOP``, ``TRIANGLE_FAN`` and ``PATCH_LIST`` are the GL family's; WebGPU raises
:class:`~OpenGLContext.render.device.DeviceUnavailable` for them.

An argument the API cannot honour raises ``DeviceUnavailable``: a base vertex without the ``base_vertex``
capability (ES before 3.2), an indirect draw without ``indirect_draw`` (ES before 3.1, GL before 4.0) and a
``first_instance`` on ES, which has no such draw. The multi-draw calls of desktop GL
(``glMultiDrawArrays``, ``glMultiDrawElements`` and ``glMultiDrawElementsBaseVertex``) are one call there; ES
3 has none, and its multi-draw is a loop that draws the same picture.

``create_mesh(topology, vertex_buffers, count, index_buffer=None, index_format=UINT32)`` makes a mesh: a
vertex array on a GL-family backend that feeds the shader inputs of each ``(buffer, layout)`` pair and takes
indices from the index buffer, bound once when the mesh is made. ``mesh.draw(instances=1, first=0, count=None,
base_vertex=0, first_instance=0, keep_bound=False)`` binds it, draws and binds none, and is one call for the
caller. A mesh whose API has no base-vertex draw points its per-vertex inputs ``base_vertex`` entries further
into their buffers for the draw and back after it. ``mesh.set_instance_divisor(n)`` has each per-instance input
serve ``n`` instances, which a shared draw of several views uses.

On WebGPU ``backends.for_api('webgpu').draws(encoder)`` makes the same verbs over a render pass
(``OpenGLContext.backends.common.passdraws.PassDraws``), and its meshes hold their vertex buffers and index
buffer and bind them to the pass at each draw; ``mesh.layouts()`` is what the pipeline that draws it is
made with. Base vertex and first instance are core WebGPU, and an indirect draw reads a buffer made with the
``INDIRECT`` usage.

The GL and GLES backends share one implementation, ``backends/common/draws.py``, over their own binding.

A geometry's draw during a frame (``OpenGLContext.multiview.strategy.draw_arrays`` and ``draw_elements``,
which draw once for every view a shared draw serves) calls the verbs of the frame's backend, which the
shader program holds as ``draw_backend`` from ``begin_frame``. Outside a frame the module functions find the
current backend at each call.

.. _pipeline-state:

Pipeline state
~~~~~~~~~~~~~~

:class:`OpenGLContext.render.state.PipelineState` describes what a draw fixes besides its
program: ``cull`` and ``front_face``, ``depth`` (a ``DepthState`` of write, comparison and bias,
or None for no depth test), ``blend`` (a ``BlendState``, or None), ``color_mask`` and
``attachment_masks`` (``ColorMask`` flags, for every attachment and for the ones that differ),
``stencil`` (a ``StencilState`` or None) and ``topology``. It is a frozen dataclass: equal
descriptions are equal and hash alike, ``state.but(depth=None)`` is a changed copy (the same call
answers the same object), and ``state.pipeline(program, ...)`` is the ``PipelineDescription`` of
the state for an API that has pipeline objects. ``BlendState.same(source, destination)`` sets the
alpha factors as ``glBlendFunc`` does, and ``BLEND_ALPHA``, ``BLEND_ADDITIVE`` and ``BLEND_ONE`` name
the common ones. A ``DepthState``'s ``slope_bias`` and ``bias`` are ``glPolygonOffset``'s factor and units.

A GL-family context keeps this state in the context. ``render.state.cache()`` answers the calling
thread's context's ``StateCache``, made by its backend and owned by the context's activation. The cache
keeps what the context has and issues a call for a field that differs, so ``apply(state)`` of a state
already in force is a comparison and no call. The cache also takes one field at a time:
``set_cull``, ``set_front_face``, ``set_depth``, ``set_depth_test``, ``set_depth_write``, ``set_blend``,
``set_color_mask(mask, attachment)``, ``set_stencil``. ``scoped(state)`` applies a state for a block and
applies the previous state after it, however the block ends; the previous state comes from what the cache
keeps and costs no query, and a field it holds no value for is read from the context once.
The depth mask, depth function, blend function and stencil function that a switched-off feature keeps
are put back by a scope as well.

``set_viewport``, ``set_scissor`` (a box, or None to switch the test off), ``scissor(x, y, w, h)`` (a scoped
box) and ``set_blend_color`` are dynamic state: they are issued at every call and never skipped, because a window
system changes the viewport on its own. The cache keeps the last viewport, the scissor test and the
framebuffer bindings to answer a read without asking the driver; ``forget_framebuffers()`` drops them, and a frame
does at its start. ``before_change`` is a hook the cache calls before the first call of a change,
which the shader pass points at its draw queue so that queued draws are made in the state they were queued in.

A pass applies ``FRAME_STATE`` after ``forget()`` at the start of a frame, so nothing an earlier frame or an
application's own GL calls left behind is assumed. Code that changes pipeline state by calls of its own (a
compatibility-profile draw, an application's raw GL) calls ``forget()`` afterwards. A thread that has no open
activation of its own is given a cache of its own that keeps nothing and issues every call. The cache is that of the
GL context current on one thread: the upload thread enters an activation derived from its owner's, with a cache
of its own.

The GL and GLES backends share one implementation, ``backends/common/state.py``, over their own binding.

.. _render-targets:

Render targets and passes
~~~~~~~~~~~~~~~~~~~~~~~~~

:mod:`OpenGLContext.render.targets` is what the engine draws into. A ``RenderTarget`` is a set of
attachments: colour textures or renderbuffers in the order a fragment shader writes them, and one depth
attachment. Each attachment is a ``TextureTarget`` of ``render.device``, a level and a layer (or a cube face) of
a texture or renderbuffer; a layer of ``ALL_LAYERS`` (-1) attaches every layer of an array, which a clear takes in one operation
(the ``framebuffer_texture`` feature; a backend without it raises ``DeviceUnavailable``). ``render.targets.create_target(colors, depth, label)`` makes one on the current backend,
``create_renderbuffer(width, height, format, samples)`` makes storage that a pass draws into and no shader samples,
and ``window_target()`` is the context's window.

A pass begins on a target with the ops that WebGPU's render pass has:

.. code-block:: python

    from OpenGLContext.render import targets
    from OpenGLContext.render.device import ColorOps, DepthOps, LoadOp, StoreOp

    with target.begin([ColorOps(clear=(0, 0, 0, 1))], DepthOps(), viewport=(0, 0, 512, 512)) as render:
        ...draw...

``ColorOps`` and ``DepthOps`` say, for an attachment, what happens to its contents at the start (``LoadOp.CLEAR``
writes the clear value, ``LOAD`` keeps them, ``DONT_CARE`` leaves them undefined) and at the end (``StoreOp.STORE``,
or ``DISCARD``). ``colors`` has an entry for each colour attachment, one entry for all of them, or none, which keeps
every attachment; ``depth`` None keeps the depth. A pass clears the whole attachment, whatever the colour mask,
depth mask and scissor test are. Ending a pass, at the end of the ``with`` block or by ``end()``, puts the framebuffer
binding and viewport that were in force back, however the block ends; passes nest. On OpenGL ES a ``DISCARD`` store
invalidates the attachment, which saves a copy on a tiled GPU, and desktop OpenGL ignores it.
``render.set_viewport``, ``set_scissor`` and ``clear_scissor`` on the pass set a viewport and scissor rectangle in
texels from the lower left, and ``render.clear(color, depth, stencil)`` clears within the scissor rectangle in the
middle of a pass, for a view's rectangle.

A GL-family target makes its framebuffer the first time a pass begins on it, attaches what changed since the last
pass and checks completeness when a texture or format changed: ``TargetIncomplete`` names the status
(``FRAMEBUFFER_INCOMPLETE_MISSING_ATTACHMENT``, ``FRAMEBUFFER_UNSUPPORTED`` and so on). ``set_color(index, target)``
and ``set_depth(target)`` retarget a layer, face or level of the same texture with one attach call and no new check,
which is how a cube map or a shadow-map array is drawn a face or a layer at a time. A pass begin and end ask the driver
nothing once a frame has asked for the binding and viewport it will restore, and add no work to a draw.
``target.delete()`` frees the framebuffer in the context that made it, and the attachments are the caller's.

A target reads back what a pass drew. ``read_color(x, y, width, height, attachment, floats)`` and
``read_depth(x, y, width, height)`` wait for the GPU and answer arrays from the bottom row up.
``read_points(points, color=1, depth=True)`` copies single texels into pooled staging buffers and answers a
``Readback``: ``ready()`` polls a fence, ``result()`` waits and answers the texels, ``release()`` gives the buffers
back. OpenGL ES cannot read depth, so a depth texture is read through the backend's depth probe, and a depth
renderbuffer reads as 1.0. ``blit(destination, source, target, color=, depth=, filter=)`` copies and scales between
rectangles of two targets, ``window_target()`` being a valid destination, and is not clipped by the scissor test.
``render.targets.create_fence()`` answers a ``Fence`` (``ready()``, ``wait(seconds)``, ``delete()``), and
``create_timer_queries(count)`` answers ``TimerQuery`` objects (``begin()``, ``end()``, ``ready()``,
``nanoseconds()``) where ``timer_queries_available()`` is true, which is desktop OpenGL.
``create_occlusion_queries(count)`` answers ``OcclusionQuery`` objects (``begin()``, ``end()``, ``ready()``,
``passed()``) where ``occlusion_queries_available()`` is true, which is desktop OpenGL and OpenGL ES 3: ``passed()`` says
whether any sample of the draws between ``begin()`` and ``end()`` passed the depth and stencil tests, and waits for the
GPU where ``ready()`` is false. One occlusion query is active at a time on a context. Both kinds are deleted with
``delete_timer_queries`` and ``delete_occlusion_queries``; the WebGPU backend has neither.
``render.resources.flush()`` sends the issued commands to the GPU and ``finish()`` waits for them.

``adopt_target(framebuffer, width, height)`` wraps a framebuffer that another library made, and
``current_target()`` the one bound to draw to now, so a pass that draws into a target of its own can come back to
whatever was bound. The window target draws into the default framebuffer, or into
``render.state.cache().default_framebuffer`` where the toolkit gives the context one of its own.

The WebGPU backend answers the same protocol (``backends/common/renderpasses.py``): ``begin(..., frame=frame)`` records the
pass in a frame and the pass's ``encoder`` draws, viewports and scissors count from the lower left and are turned
over for WebGPU, ``read_points(..., frame=frame)`` records its copies in the frame, and ``blit`` is a texture copy
of equal rectangles. It has no clear in the middle of a pass (begin another pass with a ``CLEAR`` load), no
read-back of a 24-bit depth format, and ignores ``DISCARD``. The GL and GLES implementation is
``backends/common/targets.py``, over each backend's binding.

``RenderPass.switch(target, colors, depth, viewport=)`` continues a pass on another target with the ops of
``begin`` and no restore between: a run of passes that each draw what the one before made (the bloom blur's
ten steps, the six faces of a shadow cube, a zone probe's faces) is one pass that puts the framebuffer and
viewport back once. On WebGPU it ends the render pass and begins the next in the same frame.

``RenderPass.clear(color, depth, stencil, attachment)`` clears colour attachment ``attachment``, or every
one, without changing the clear values the context holds. ``render.targets.clear(color, depth, stencil)`` is
``glClear`` on whatever is bound, which the backgrounds use. ``target.copy_color(texture, x, y, width, height)``
copies a rectangle of a colour attachment into a texture, for a backdrop; ``target.read_stencil`` reads
stencil on desktop OpenGL. ``target.framebuffer`` is the GL name of the framebuffer for code that makes raw
calls, 0 until a pass has begun. The window reads the buffer that holds the finished frame, back where
there is one and front where there is not (the default framebuffer is asked which it has, once for a
context).

What each part of the engine draws into goes through these targets: the shadow maps (a pass for each cascade
layer, cube face or cube-array face), the planar-reflection atlas, the bloom scene and blur targets, the
order-independent transparency targets, the volume-scatter buffer, the image-based-lighting probe and the
zone probe captures, generated and rendered textures, the texture projectors' picture copies, the selection
buffers, transmission backdrops and the screenshot and video captures. A pick reads the selection buffer's
ids and depth with ``read_points``: the staging buffers are pooled by the target, the fence is polled on later
frames, and a blocking resolve waits up to 30 seconds before it drops the batch.

Per-draw matrices
~~~~~~~~~~~~~~~~~

:class:`OpenGLContext.passes.drawrecords.DrawRecords` holds the matrices of a run of draws: ``modelview``,
an ``(n, 4, 4)`` float32 array, and ``normal``, an ``(n, 3, 3)`` float32 array, each made for every draw in a
few NumPy calls. A row of ``normal`` is the matrix ``render.matrices.normal_matrix`` answers for the same modelview
(the cofactors over the determinant of the upper 3 by 3, and the 3 by 3 itself where the determinant is
below 1e-12). ``row_of(matrix)`` finds the row made from a matrix object, and ``projection_bytes(projection)``
converts the projection once for the draws that share it. The records hold arrays and no API object, so a GL,
GLES or WebGPU backend reads them the same way.

The flat pass installs the records of the shapes it is about to draw one at a time
(``shader_program.set_draw_records(matrices)``) and clears them after the loop. ``set_matrices`` given one of
those matrix objects reads its rows, and makes none of the NumPy conversion or the Python solve it makes for a
matrix with no record; the upload is the program's own call with the row. A frame whose shapes are drawn by
instanced groups makes no per-shape ``set_matrices`` call and builds no records.

A draw of a point set, a line set or a text of the lit pass (:ref:`shape-records`) writes the model-view row of the
run's ``DrawRecords`` with the program's own matrix call and makes no ``set_matrices`` call. The multi-draw verb
``draws.multi_draw_arrays(topology, firsts, counts)`` takes sequences or arrays of integers; a record keeps its ranges
as ``int32`` arrays, which the GL backend passes to ``glMultiDrawArrays`` as they are.

The programs' per-draw uniforms are set one at a time through the setters of the frame's backend,
``program.setters.int``, ``.float``, ``.vec2`` to ``.vec4`` and ``.mat3``, ``.mat4``, which ``begin_frame``
takes from the backend once; before a frame begins they find the backend at each call.

.. _render-compat:

The fixed-function pipeline
---------------------------

The compatibility profile exists to keep desktop OpenGL's fixed-function drawing working.
The engine draws through shaders on every API and never asks for it; a program asks for it
with ``profile = 'compatibility'`` (:doc:`profiles`). The legacy branch of a node (the
one taken where ``mode.shader_mode`` is false), the compatibility render pass and the
developer aids that draw with the matrix stack state what they want in
:mod:`OpenGLContext.render.compat`, in terms of what it does: a matrix stack operation, a
lit material, a polygon sent as immediate-mode vertices, arrays drawn from client memory,
a display list, a bitmap font drawn at the raster position. No name in the module is an API
constant. The verbs are implemented in ``OpenGLContext.backends.gl.compat``, the one place
in the engine that calls a fixed-function entry point.

Only the ``gl`` backend has them. ``backends.for_api('gl').compat`` is the object that
holds them, and ``render.compat.of(backend)`` answers it, or raises
:class:`~OpenGLContext.render.device.DeviceUnavailable` naming the reason for a backend that
has none: ``gles`` raises from its own ``compat`` property, and ``webgpu`` has no such
attribute. Nothing in ``backends/gles`` or ``backends/webgpu`` reaches the ``compat``
package.

A render pass finds its backend's verbs once: ``mode.compat`` is a property of ``FlatPass``
that keeps them, so a legacy draw reaches them with one attribute read.
``render.compat.of_mode(mode)`` answers ``mode.compat``, or the current backend's verbs
where ``mode`` is None or has none, and ``render.compat.current()`` asks the backend the
calling thread draws with. A node's shader branch never touches them.

Each verb is one call on the API, except where the legacy path would have made a Python
call for each vertex: ``draw_immediate(primitive, positions, normals=None, colors=None,
texcoords=None)`` takes the vertices as arrays and loops inside the backend.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Group
     - Verbs
   * - Matrix stacks
     - ``matrix_mode(MatrixStack)``, ``load_identity``, ``load_matrix`` and ``mult_matrix``
       (single or double precision as the array's dtype says), ``push_matrix`` and
       ``pop_matrix`` (a full stack answers a token that ``pop_matrix`` reloads),
       ``get_matrix``, ``translate``, ``rotate`` (degrees), ``scale``, ``orthographic``
   * - Attribute stacks and state
     - ``push_attributes(StateGroup)`` and ``pop_attributes``, ``push_client_attributes``
       and ``pop_client_attributes``, ``enable``, ``disable`` and ``is_enabled`` of a
       ``Feature``, ``set_front_face``, ``set_cull_face``, ``set_depth_function``,
       ``set_depth_mask``, ``set_blend_function``, ``set_polygon_mode``,
       ``set_shade_model``, ``set_point_size``, ``set_point_attenuation``,
       ``set_point_sprite``, ``set_line_width``, ``set_line_stipple``,
       ``set_polygon_stipple``
   * - Colour, materials and lights
     - ``set_color``, ``set_color_bytes``, ``set_normal``, ``set_material`` (a ``Face`` and
       the ambient, diffuse, specular and emission colours and the shininess that are given),
       ``color_material``, ``light_model``, ``set_light_enabled``, ``set_light_color``,
       ``set_light_position``, ``set_light_attenuation``, ``set_light_spot``,
       ``set_clip_plane``, ``set_clip_plane_enabled``, ``max_clip_planes``
   * - Texture environment
     - ``set_texture_function(TextureFunction)``, ``set_texture_combiners``,
       ``reset_texture_environment``, ``set_texture_generation(axis, TextureGeneration,
       plane)`` (an eye plane is set in the eye frame whatever the model-view matrix is),
       ``max_texture_units``. Switching the unit's texturing on is
       ``resources.set_fixed_function_texturing(kind, enabled)``.
   * - Vertices and arrays
     - ``draw_immediate``, ``set_array(ArrayKind, data, components, stride, double)`` (points
       and enables the array), ``disable_arrays``, ``draw_arrays``, ``draw_elements``,
       ``interleaved_arrays``
   * - Display lists
     - ``create_list``, ``delete_list``, ``begin_list`` and ``end_list``, ``call_list``,
       ``call_lists``
   * - Raster text
     - ``set_raster_position``, ``move_raster``, ``draw_bitmap``, ``draw_pixels``,
       ``set_pixel_alignment``
   * - Toolkit and platform
     - ``bitmap_font_width`` and ``draw_bitmap_font_character`` (GLUT's bitmap fonts, named
       ``'8_BY_13'`` or ``'TIMES_ROMAN_24'``), ``glut_teapot_available``,
       ``draw_solid_teapot``, ``draw_wire_teapot``, ``extrude_contour`` (GLE),
       ``current_device_context``, ``make_outline_glyph`` and ``make_bitmap_glyph`` (WGL)

``Primitive`` names the primitives the pipeline draws, including quads, quad strips and
polygons; its values are the numbers glTF and the ``polygonSides`` field of
``IndexedPolygons`` use. ``Face`` is the side a material applies to, and
``Shape`` keeps the side it culls while it draws the other in ``mode.culledFaces``, a ``CullMode``. The state verbs act on
the context directly and are not kept by the pipeline state cache: an attribute push
restores state behind the cache, so the legacy paths that push set what they change
through the verbs.

Calls that differ
-----------------

:mod:`OpenGLContext.render.immediate` has one function for each job that
desktop GL and ES do by different calls. Each is made on the current context, and
the backend whose context it is does it by the call its API has
(``OpenGLContext.backends.gl.immediate`` and ``OpenGLContext.backends.gles.immediate``).
The engine uses them where it needs the job done:

.. list-table::
   :header-rows: 1
   :widths: 38 62

   * - Function
     - What it does on each API
   * - ``depth_range(near, far)``
     - ``glDepthRangef`` on ES, ``glDepthRange`` on desktop.
   * - ``select_no_colour()``, ``draw_to_attachments(*indices)``
     - ``glDrawBuffers`` lists with each entry at its own position, which both
       APIs accept; ES has no ``glDrawBuffer``.
   * - ``read_pixels_rgb(x, y, w, h)``
     - An RGBA read with the alpha dropped, since ES guarantees only RGBA.
   * - ``read_buffer(target, offset, nbytes)``
     - A mapped read of the buffer, since ES has no ``glGetBufferSubData``.
   * - ``read_texture_rgba(texture, w, h, level=, target=, layer=)``
     - The level through a framebuffer of its own, since ES has no
       ``glGetTexImage``. The texture's format must be one that can be drawn to.
   * - ``read_depth_pixel(x, y)``
     - The depth of one pixel on desktop; 1.0 on ES, which cannot read depth.
   * - ``polygon_mode(mode)``
     - ``glPolygonMode`` on desktop. ES draws filled surfaces only, so
       ``GL_LINE`` and ``GL_POINT`` answer ``False`` after a warning.
   * - ``set_program_point_size(on)``, ``set_seamless_cube_maps(on)``,
       ``set_depth_clamp(on)``
     - The switch where the API has one. ES always reads ``gl_PointSize`` and
       always filters across cube edges; depth clamping is an extension.

:class:`~OpenGLContext.render.depthprobe.DepthProbe` reads depth where there
is no read-back: it samples a depth texture in a draw of one point for each
sample and reads the result as colour. ``render.backend.current().depth_probe()``
makes the backend's probe, and ``encode_depth`` and ``decode_depth`` in
:mod:`OpenGLContext.render.depthprobe` are the byte encoding. Picking uses it
on ES, where the selection buffer's depth attachment is a texture.

What differs on ES
------------------

- Wireframe and point shading, and the ``solid=False`` look of the teapot, draw
  filled surfaces.
- Picking resolves an object and its depth through the selection buffer. A pick
  taken with no selection buffer reports depth 1.0, because the default
  framebuffer's depth cannot be read.
- Multi-view strategies that route views with ``gl_ViewportIndex`` are
  desktop-only. ES draws each view in turn, so planar reflections draw two
  mirror views a frame and a still scene settles a few frames later than on
  desktop.
- Movie textures and hardware video recording are not offered: ``pyopengl_video``'s
  conversion pass is GLSL 330 core, so its decoders and encoders list no backend
  while an ES context is current.
- Depth and stencil read-back (``glReadPixels`` of either) is not available;
  ``RenderTarget.read_depth`` of a target with a depth texture goes through the depth
  probe, a depth renderbuffer or the window reads as 1.0, and ``read_stencil`` raises
  ``DeviceUnavailable``.
- The compatibility profile and everything that needs it (``glBegin``, the
  matrix stack, display lists) are desktop GL's: ``backend.compat`` raises
  ``DeviceUnavailable`` on ES (:ref:`render-compat`).

Testing on each API
-------------------

The ``es_context`` and ``es_window`` fixtures of
:mod:`OpenGLContext.testing.plugin` make ES contexts on the EGL device and skip
where the machine has none. ``hidden_window(api='gles')`` and
``scene_context(children, api='gles')`` do the same outside pytest. A run with
``OPENGLCONTEXT_API=gles`` makes ES contexts of every fixture, and a test that
asks for the compatibility profile is skipped there; the ``desktop_gl`` fixture
makes desktop GL the API of one test or module that is about a desktop context or a
compatibility definition, and ``api_unnamed`` leaves nothing naming the API for a test of
what a window or command line carries by default. Such a run reads RGB pixels
through :mod:`OpenGLContext.testing.esreadback`, which answers the suite's own
``GL_RGB`` reads as the RGBA reads ES allows.

``tests/unit/backends/test_es_parity.py`` draws each of its scenes on desktop GL and on
ES and compares the pictures; an error the engine logs during either render
fails it.

.. _renderapi-conformance:

The conformance suite
~~~~~~~~~~~~~~~~~~~~~

:mod:`OpenGLContext.testing.conformance` holds the cases an API's backend has to
pass: one class for each protocol, run against a real context.
``tests/unit/backends/test_backend_conformance.py`` subclasses each class, and the
``conformance`` fixture of :mod:`OpenGLContext.testing.plugin` runs every case once
for each name in ``OpenGLContext.render.api.names()`` (``gl``, ``gles`` and ``webgpu``).
An API the machine cannot make a context or device of skips, saying why, and a case
that belongs to the other kind of API skips with a sentence naming it.

.. list-table::
   :header-rows: 1

   * - Class
     - What it holds the backend to
   * - ``BackendConformance``
     - ``api`` is a registered name, ``context_key()`` names the current context (None for a
       device), ``read_driver()`` answers a report or raises ``DeviceUnavailable``, the capability
       report answers a bool for every feature and positive integer limits, and every method of
       the GL-family protocols is present with the protocol's argument names.
   * - ``ResourceConformance``
     - Buffers, textures and samplers are made, written, read back and deleted twice without error;
       ``replace`` keeps the name; a write that does not fit raises ``ValueError``.
   * - ``ProgramConformance``
     - A program links and lists its inputs; a refused stage and a refused link raise
       ``ProgramError`` naming the stage, the log and the source line; compute writes a
       storage buffer.
   * - ``TargetConformance``
     - A pass clears and restores the framebuffer and viewport it found; the first row read is the
       bottom row; an empty target is ``TargetIncomplete``; fences and timer queries answer or
       raise ``DeviceUnavailable``.
   * - ``DrawConformance``
     - A triangle covering the target reads back red through ``draw_arrays``, an indexed mesh, a
       multi-draw and an indirect draw; every topology draws or raises ``DeviceUnavailable``
       naming it.
   * - ``StateConformance``
     - A state applied is the state reported; applying it twice changes the context once;
       ``forget()`` makes the next ``apply`` reach the context.
   * - ``ErrorConformance``
     - ``api_error`` is what the binding raises; a missing feature is ``DeviceUnavailable`` and
       a caller's mistake is ``ValueError``.
   * - ``DeviceConformance``
     - For an API driven through a device: its limits, a texture round trip, a triangle drawn
       and read back, a closed device raising ``DeviceClosed``.

A case that needs an optional feature carries ``@requires('compute')`` (any name of
``capabilities.FEATURES``) and skips on a context without it.

To hold a new backend to the same cases, register it (:ref:`rendering-apis-registering`), give
the test module a ``conformance`` fixture that yields a ``ConformanceTarget`` for it, and
subclass the classes in the module (:doc:`adding-a-graphics-api` has the complete fixture; for an
API inside the engine, or a device-driven backend with a ``create_device()`` call,
``open_target`` in :mod:`~OpenGLContext.testing.conformance` opens its context or device instead):

.. code-block:: python

   from OpenGLContext.testing import conformance

   class TestResources(conformance.ResourceConformance): pass
   class TestPrograms(conformance.ProgramConformance): pass

A backend of the GL family passes the protocol cases as they stand.  A backend driven
through a device passes ``BackendConformance`` and ``DeviceConformance``, and adds to
``DeviceConformance.shaders``, under its API name, a shader with a vertex entry ``vs`` and a
fragment entry ``fs`` in its own shading language that draws the covering triangle in red.

WebGPU tests take a device from the ``webgpu_device`` fixture, a new device on the software
adapter for each test, or ``webgpu_device_shared``, one for each module for tests that only
read from it.  ``OPENGLCONTEXT_WEBGPU_ADAPTER`` names another adapter.  Both skip where the
machine has none.

``tests/unit/backends/webgpu/test_webgpu_glfw_real_window.py`` opens a real GLFW window and presents to it
through wgpu's surface.  It runs with ``OPENGLCONTEXT_REAL_WINDOW=1`` on a machine with a display
server and a Vulkan driver that presents to it; the module's docstring lists the needs.

``tests/unit/backends/test_gles_without_desktop_gl.py`` draws and picks in an ES process
that refuses every import of desktop OpenGL, and ``@pytest.mark.no_desktop_gl``
refuses them for one test (:ref:`testing-es-only`).

WebGPU
------

``api='webgpu'`` is described with the window systems, in
:ref:`webgpu-window-system`, which lists what the WebGPU pass draws.  The
sections below give the rules it follows where a feature takes a decision.

The WebGPU pass shares its per-frame state with the GL passes.  Its pipelines are made from a
:class:`~OpenGLContext.render.state.PipelineState` (topology, culling, winding, depth, blend), which
``backends/common/pipelines.py`` turns into the device's pipeline description with the shader entries, vertex layouts and
attachment formats; a colour write mask or a stencil state raises ``DeviceUnavailable``, since the device has neither.  Each draw's
model-view and normal matrices are the rows of a :class:`~OpenGLContext.passes.drawrecords.DrawRecords` (``DrawRecords.of_stack``), so a
singular matrix has the normal matrix the GL passes give it, its upper 3 by 3 itself.  Whether a shape draws and casts a shadow is the
shape state's (``passes/shapestate.py``).  The colour, scatter, weighted, pick and shadow depth passes begin through
``backends/common/renderpasses.begin_pass``, which begins a render pass in the frame on the device's textures and yields its
encoder, with the viewport and scissor of its ``rect`` counted from the lower left and a ``TargetIncomplete`` for attachments of different sizes
or of the wrong kind of texel; mesh draws record through
:class:`~OpenGLContext.backends.common.passdraws.PassDraws`.  What stays in the WebGPU pass is the device's own resources: mesh
buffers, textures, bind groups and the uniform bytes.

Shader modules: ``WebGPUDevice.shader_module(code)`` makes the module of a WGSL source once and answers the same module to every
pipeline of that source, since a module holds all of its entry points and each pipeline variant would otherwise parse it again.
``ProgramDescription.label`` names the module in a compile error.  A module joined from WGSL files is labelled with the line each
file starts at (``shadersource.wgsl_label``), and ``conditioned()`` turns the lines of a branch not taken into empty lines, so the
line number in a compile error is the number in that file.

.. _webgpu-slang:

Slang modules: the lit surface (``shaders/slang/pbr_lit.slang`` and the ``_lit_*.slang`` files it includes) and the bloom
(``bloom.slang``) are written in Slang, which :mod:`OpenGLContext.render.slang` translates to WGSL for WebGPU and SPIR-V for
Vulkan.  The translations are built into ``shaders/compiled`` by ``python -m OpenGLContext.render.slang``.  A wheel carries them,
so an installed engine needs no compiler.  They are not in version control: a source checkout builds them with that command, which
takes a few seconds.  Where a source is newer than they are, ``slangc`` compiles it as it is asked for.  Each translation is kept in
the user's cache directory (:doc:`diskcache`), so ``slangc`` runs only for the modules a change reaches.  Every translation is made by one ``slangc`` release,
``slang.COMPILER_VERSION``, which ``shaders/compiled/manifest.json`` records: a ``slangc`` that reports another release is
refused, by the build and by a compile on demand, since two releases translate one source differently.  The releases are at
https://github.com/shader-slang/slang/releases.  ``pbr_lit`` has a variant for each value of ``LAYERS`` and
``BLOCKERS`` (``passes.device.drawpipelines.lit_defines``), and says ``// invariant: position``: its positions are invariant in both
languages, since the G-buffer and motion passes test depth equal against the colour pass's.

.. _webgpu-device-loss:

Closing a device (``WebGPUDevice.close``, which a window system's ``release`` calls) destroys it and gives the driver
its device and queue back at once, with their memory: some 200 MB on a discrete GPU, which wgpu-py would otherwise hold until the
cycle collector next runs, since the device and its queue refer to each other.  ``held_devices()`` in
``OpenGLContext.backends.webgpu.device`` counts the devices of the process that still hold the driver's.

What the passes of every context on a device share, made of the device's own resources (the depth pyramids of the screen-space
passes, the skeletons that pose a batch of crowds together), is held by the device: ``device.kept(key, make)`` answers what
``make()`` made for ``key``, made at the first ask, and ``close`` lets it go (``release_kept``, which calls the ``release``
of each object that has one).  A resource holds the device it was made on, and a released wgpu device keeps its memory
while any resource of it is alive, so such an object kept in a table keyed on the device would keep the device for good.

Device loss: wgpu-py reports a lost device (a GPU reset, a Direct3D 12 device removal) by logging ``DEVICE LOST!`` and then the reason on its ``wgpu``
logger.  ``WebGPUDevice`` reads that logger.  The records name no device, so each open device treats a report as a suspicion and, at its next call
or read of ``lost``, makes a 4-byte buffer: a lost device refuses it with ``Parent device is lost``, and that device sets ``lost`` to the reason and
raises ``DeviceClosed`` from every call after it, while a device that makes the buffer is not lost.  A suspect asks once for each report, and the
check comes before ``submit``, since wgpu-native aborts the process for a ``queue.submit`` on a lost device.  The one gap is a loss that
happens between that check and the submit.  An error from ``submit`` that says the device is lost marks it as well.  Tests make a real loss with
``GPUDevice.destroy``, which wgpu logs the same way.  A Direct3D 12 removal can also arrive with neither record, as the
error of the call that failed (``0x887A0005``), and the device takes that for a report too.

WARP, the software rasteriser of Windows: the release in Windows 10 (10.0.19041) removes the device when it draws the
engine's lit shader, and draws some of the screen-space passes wrongly.  The newer WARP of Microsoft's
``Microsoft.Direct3D.WARP`` package draws both.  It is used by a process that loads its ``d3d10warp.dll`` before wgpu
opens a device (``ctypes.WinDLL`` with the full path).  A loss on a software Direct3D 12 adapter says this.
``WebGPUTargets.liveDevice()`` (the offscreen and the GLFW window systems) answers the open device, or makes a new one on the same adapter choice
with targets of the same size, a surface and a presenter for it where the window has one, and closes the lost one.  The pass takes it at the start of a
frame, finds a device that is not the one its resources were made on and starts them again; a frame that fails on a lost device is dropped
and logged.  Where no device can be made the window system is closed and ``OnDraw`` returns 0.  The joint palette, the overlay renderer
and the crowds' skeletons follow the pass to the new device.

Names wgpu-py keeps to itself: a buffer map's promise has no public call that says whether it has finished, and a canvas context has none that lists
its formats and present modes.  The device reads ``promise._thread_event`` and the surface reads ``_get_capabilities`` and ``_present_info``.
A wgpu that lacks one raises ``DeviceUnavailable`` naming it, the wgpu version in use and the requirement of the ``webgpu`` extra, when the device or
the surface is made.  A queue that cannot give its timestamp period leaves ``WebGPUDevice.timestamps`` false and logs a warning, so the GPU timers
are off rather than scaled by a guess.

A surface that gives no texture is a ``SurfaceLost`` whose message names the error wgpu raised, and ``Presenter`` configures the surface again.  The
first failure of a run is logged at warning, the rest at debug, and ``Presenter.GIVE_UP`` (10) frames in a row without a texture raise ``RuntimeError``
with the last error.  A hidden or covered window (``DrawCancelled``, which wgpu also raises for an outdated surface it has already configured again)
skips the frame and logs nothing.

Retention: the pass lets go of what it kept of a scene that is no longer drawn.  The tables of crowds (``CrowdRows``) that no frame used for 30 frames are
dropped, and so is the memory of the last shadow maps (``ShadowMemory``) after 30 frames with none, since both hold the scene's shapes, meshes
and matrices.  A ``NodeDrawer`` holds its node weakly, and the resources the terrain shares for a ``GroundShading`` do not refer to it, because the pass keeps
both under the node as a weak key.

Joint palette: ``SkinPalette`` gives each skinned mesh a range of joints in one storage buffer.  A range whose mesh was collected joins the free ranges,
the first free range that holds a mesh's joints is split for it, ranges that touch are one, and the end of the palette is given back to ``used`` where it is free,
so characters of different joint counts that come and go reuse one another's space.  The collector runs on whichever thread dropped the mesh, so it queues the
range, and ``flush``, ``stamp`` and a new reservation put the queued ranges in the free ranges on the render thread.

Pass state: ``DevicePass.__init__`` sets only ``DevicePass.PERSISTENT`` (the context, the frame statistics, the log of what was said and the controllers
that follow the frame rate), and ``_reset_device_state`` sets every other attribute.  A pass given a new device calls it, so it holds what a new pass holds
and an attribute added there cannot be left behind.  A pick still in flight at the change is answered as finding no surface, and its staging
buffer is given back without waiting for the GPU.

Pass report: ``DevicePass.report()`` returns a ``PassReport`` (``passes/device/passreport.py``), a frozen copy of what the pass holds: the names of the
targets and stages it has made (``stages``), the counts of its shapes, textures, pipelines, bind groups, state rows, picks in flight and crowd
groups, and whether the last frame traced its shadows or the scene is still loading.  Tests and tools read it in place of the pass's attributes.
It covers the device pass only.

Shadow arrays: the depth array of the shadow maps (and the one of the point lights' cubes) holds the layers of the largest frame drawn at its resolution.  A light that
leaves the view and comes back, so that a frame has 3 layers and then 4, uses the array it had, with the maps it still holds.  More layers or another resolution make a new array,
and every map is drawn again.

Texture memory: the pass identifies the picture of a texture node by its shape and a 16 byte digest, and remakes the texture where either changes.  It holds no copy of the pixels, so
the CPU memory of a scene's textures is the nodes' own.

Present mode: ``WgpuSurface.configure`` sets the ``vsync`` flag with which wgpu-py picks the mode that was asked for (``fifo`` or ``mailbox`` with the flag set, ``immediate``, ``mailbox`` or
``fifo`` with it clear), so ``Presenter.mode`` is the mode in use.  A ``submit`` that raises leaves no timer resolving and gives the staging buffers of its reads back to the pool.  wgpu-native ends the process, with no Python exception, at the submit of a frame that uses a destroyed or a mapped buffer: a read released while its frame is being recorded keeps its buffer until the frame is submitted, and a staging buffer that could not be unmapped is not used again.

.. _webgpu-backends:

WebGPU on each backend
~~~~~~~~~~~~~~~~~~~~~~

wgpu reaches the GPU through Vulkan, Metal, Direct3D 12 and its own OpenGL backend, and an adapter is one of those backends on one
device.  ``OPENGLCONTEXT_WEBGPU_ADAPTER`` or the definition's ``webgpuAdapter`` names the pairing (``hardware:vulkan``,
``software:vulkan``, ``hardware:opengl``, ``software:opengl``, ``hardware:metal``, ``hardware:d3d12``; :ref:`webgpu-window-system`).
``tests/unit/backends/webgpu/test_webgpu_backends.py`` draws a sample of the parity scenes on each pairing the machine has and compares each
picture with desktop GL's; the sample is lit meshes, textures and maps, the three kinds of shadow, bloom, image-based light,
weighted blended transparency, glass, instancing, a skinned mesh, text, a mirror, water, a zone, terrain, grass, the overlay
and volumes.  A pairing that is absent skips with the adapters that are present.

Run on 2026-11-22 on a Radeon 8060S with Mesa 25.2.8 and wgpu 0.33.0.  Metal and Direct3D 12 have not been run.

.. list-table::
   :header-rows: 1
   :widths: 28 18 18 18 18

   * - Feature
     - Vulkan, GPU (RADV)
     - Vulkan, CPU (lavapipe)
     - OpenGL backend, GPU (radeonsi)
     - OpenGL backend, CPU (llvmpipe)
   * - Sampled textures and samplers a stage binds
     - 24 and 20
     - 24 and 20
     - 16 and 16
     - 16 and 16
   * - Lit pipelines (22 textures)
     - yes
     - yes
     - without texture layers
     - without texture layers
   * - Texture layers, MultiTexture, cube and 3D layers
     - yes
     - yes
     - drawn as the material alone
     - drawn as the material alone
   * - Soft spot shadows (blocker search)
     - yes
     - yes
     - fixed filter radius
     - fixed filter radius
   * - Volumes stopped by opaque surfaces
     - yes
     - yes
     - drawn over them
     - drawn over them
   * - ``RenderedTexture`` with ``depthMap``
     - yes
     - yes
     - all far
     - all far
   * - Picking (``r32float`` target)
     - yes
     - yes
     - yes
     - no object is found
   * - Volume scatter (``rgba32float`` target)
     - yes
     - yes
     - yes
     - drawn without it
   * - Array and cube textures
     - as asked
     - as asked
     - one layer more (below)
     - one layer more (below)
   * - Compute passes (GPU skeleton, vegetation culling, pose blending)
     - yes
     - yes
     - yes
     - yes
   * - Reading a cube texture back to the CPU
     - yes
     - yes
     - no, reads zeros
     - no, reads zeros
   * - Mirrors, water, zones, probes, shadows, bloom, glass, OIT, instancing, skinning, text, terrain, grass, overlay, volumes
     - yes
     - yes
     - yes
     - yes
   * - GPU timing (``timestamp-query``)
     - yes
     - yes
     - yes
     - yes

Each fallback is a choice of the pass made once when it meets the device, and the pass logs a warning naming the adapter and what is
left out.  What a fallback costs a scene is in the table; the cases in ``test_webgpu_backends.py`` expect the difference, so a backend
that gains the feature fails them until the entry is removed.

Texture layers: the lit pipelines bind 22 sampled textures to the fragment stage, 13 in the object group (six material maps, the
extension array, four layer textures, a cube array and a 3D texture), 2 of shadows and 7 of the environment.  A device whose
``texture_stage_limit`` is under 22 makes them from ``pbr_lit.slang`` with ``LAYERS`` off, which has no layer bindings, and a
surface with a ``MultiTexture``, a cube or 3D layer, or a texture generator draws as its material.  A device under 16 raises
``DeviceUnavailable`` naming ``max-sampled-textures-per-shader-stage``.

Depth reads: wgpu's OpenGL backend cannot ``textureLoad`` a depth texture.  The soft spot shadow's blocker search (``BLOCKERS``
in ``pbr_lit.slang``) filters over 4 texels where a device that can read depth searches for the blockers and widens the radius
with their distance.  The volume march (``VOLUME_SCENE_DEPTH`` in ``volume.wgsl``) is not stopped by opaque surfaces, so a
volume behind a box is drawn over it.  A ``RenderedTexture`` with ``depthMap`` reads as the far plane.  ``Device.depth_texel_reads``
says which.

Render targets: a driver that cannot render to ``r32float`` has no pick targets, and a click finds no object; one that cannot render
to ``rgba32float`` has no scatter buffer.  ``Device.can_render_to(format)`` makes a one-texel texture to find out.

Cube readback: wgpu's OpenGL backend logs "Not implemented yet: cubemap texture copy to buffer" and the copy reads zeros.  Nothing the
frame draws reads a cube back; the tests of the probe and of generated cubes (``test_webgpu_ibl.py``, ``test_webgpu_generated.py``) do, so they
fail on that backend and pass on Vulkan.

View dimensions: the OpenGL backend takes the dimension a texture is bound as from its layer count (1 layer is a 2D texture, 6 a
cube, a multiple of 6 above that a cube array), and the view's own dimension is ignored.  ``create_texture`` allocates an array of
1 layer or of a multiple of 6 with one more layer, and one cube with a second, on that backend (``gl_layers`` in ``backends/webgpu/device.py``).  The environment
probe's levels are read as the cube, by the direction of each texel's centre with a nearest sampler, since the same texture cannot also
be read as a 2D array.

The face-set probe (``test_a_face_set_lights_the_scene_as_it_does_on_desktop_gl``) differs from desktop GL by up to 42 of 255 on 26
pixels of 9216 on the OpenGL backend, and by 1 on Vulkan.

The tolerances of the comparison are those of ``tests/helpers/webgpu_parity.py`` on lavapipe.  The OpenGL backend adds 2 to the largest
difference, a mean of 0.3 and 2% of the pixels over 1 (naga's GLSL and the driver round floats alone, a mean of 0.34 on the zones); a GPU adds
a largest difference of 22 on up to 32 pixels (a GPU filters a texture in 8 bits, 17 on the sharp map of ``every map``), a mean of 0.3
and 6% of the pixels over 1.  Desktop GL is llvmpipe for those pictures wherever the machine's own GL is a GPU
(``scene_context(software=True)``: :ref:`testing-software-rasteriser`), and the run needs no display (``LIBGL_ALWAYS_SOFTWARE=1``, ``EGL_PLATFORM=surfaceless``,
``PYOPENGL_PLATFORM=egl``, ``OPENGLCONTEXT_TEST_WINDOWING=offscreen``) to run ``hardware:vulkan``, ``software:vulkan`` and
``software:opengl``.  ``hardware:opengl`` is compared with the same GPU's own desktop GL and skips where desktop GL is a CPU rasteriser: a GPU's desktop GL
differs from every other rasteriser by up to 175 of 255 on a few pixels of a minified texture or a zone's edge.

The ``webgpu`` job of ``.github/workflows/test.yml`` runs ``tests/unit/backends/webgpu``, which includes the matrix.  It has lavapipe, and wgpu's
OpenGL backend on llvmpipe where its surfaceless EGL context works, so ``software:vulkan`` always runs, ``software:opengl`` where that adapter exists, and the others skip.  ``test_the_adapters_wgpu_offers_are_listed``
prints the adapters wgpu found and, for each of the six pairings, ``runs`` or the adapters that were there instead, at the top of the log.

.. _frame-cost:

What a frame costs on each API
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

CPU is the time ``OnDraw`` takes to return and wait is the time the GPU takes after that, in milliseconds. The scene is 150 spheres of ten
colours and a floor under a sun with a still camera, 1280 by 720, drawn offscreen on a Radeon 8060S (RADV for WebGPU), each figure the range of three
runs alternated with the other API under the bench lock with the GPU quiet. "Shadows" has two cascades, "extras" adds 3000 points, 200 line segments
and five lines of text, and "bloom" turns the glow on. The engine's GL passes keep what a frame works out while its inputs are the same
(:doc:`renderpasses`), so a still camera and a camera that moves every frame are measured apart.

.. list-table:: A still camera (CPU, wait)
   :header-rows: 1

   * - Scene
     - GL
     - WebGPU on Vulkan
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

With a camera that moves every frame, the sun shadow scene waits 1.85 ms for the GPU on WebGPU against 0.70 ms on GL, because the lit pass reads
maps drawn that frame, and the points, lines and text scene costs 1.29 ms of CPU on GL against 1.07 ms on WebGPU.

A still frame of the 150-sphere scene makes 25 GL calls without shadows, 32 with a sun's shadow and 111 with bloom;
``tests/unit/tooling/test_frame_cost_calls.py`` holds each to a bound.

.. _webgpu-material-maps:

Material maps
~~~~~~~~~~~~~

A lit surface samples the base colour, metallic-roughness, normal, occlusion,
emissive and light maps of its material, the six channels
``framescene.MAP_CHANNELS`` names, with the arithmetic of ``pbr.frag``:

* The base colour and emissive texels are decoded from sRGB where the frame is
  lit in linear light, and the metallic-roughness map scales roughness by its
  green channel and metallic by its blue.
* A normal map turns the shading normal in the frame of the vertex's tangent
  and the handedness in its fourth component, scaled by ``normalScale`` along the
  surface.  A procedural geometry that has no tangents is given the estimate the GL mesh
  makes from its first coordinate set; a ``PBRMesh`` that has none, and a vertex whose tangent is zero, is shaded
  with its own normal.
* An occlusion map scales the ambient light and the environment reflection by
  ``1 + occlusionStrength * (texel - 1)``, and a light map adds baked light, times
  ``lightmapStrength``, to both.  Neither touches the light of a lamp.
* Each map reads the coordinate set its mapping label names (``TEXCOORD_0`` or
  ``TEXCOORD_1``) through the appearance's texture transform for that label, as
  ``texturemapping.texture_mapping`` works it out for GL.  A draw uses up to four
  distinct transforms.
* Each texture node's ``repeatS`` and ``repeatT``, or its ``TextureProperties``,
  and the texture quality choose the filters and edge rules
  (``sampler.sampler_of``), and a texture that is minified has mip levels, the
  2 by 2 box average of the level before.  ``CLAMP_TO_BOUNDARY`` clamps to the
  edge, since WebGPU has no border colour.  A texture whose sides are not powers of
  two takes its coarser levels from a box average that gives the last texel of an
  odd side the extra source texel; GL's driver may weight those texels
  differently.

.. _webgpu-mip-levels:

* A device that makes mip levels itself (``generates_mipmaps``; Vulkan does, by a
  linear blit from each level to the next) makes those of the material pictures, the
  terrain's detail layers, and the vegetation and particle pictures.  An sRGB
  picture is filtered as linear light.  Elsewhere (WebGPU) the processor makes them
  (``framescene.mip_chain``), about 0.15 s for a 2048 by 2048 sRGB picture.

The appearance's ``alphaMode`` is GL's: ``BLEND`` draws the shape blended, back
to front, ``MASK`` discards the fragments whose alpha (the material's opacity times
the base colour texel's and the vertex colour's) is under ``alphaCutoff``, and
``OPAQUE`` draws it solid whatever its ``transparency``; ``AUTO`` blends a shape
with a ``transparency`` or a base colour image that has an alpha channel.

A draw binds six textures and six samplers for the maps, a white texture standing
in for each map the material lacks, and the array of extension maps with its sampler
(:ref:`webgpu-material-extensions`).  The shadow maps add two textures (the map array and
the cube array) and a comparison sampler, the environment probe three textures and a
sampler, and the glass backdrop a texture: 13 of the 16 sampled textures and 9 of
the 16 samplers WebGPU allows a stage by default.  Lines, points, the background and shadow depth passes
bind none of them.  A draw reads a map's pixels as ``rgba8unorm`` texels, a Basis
Universal image as its first level decoded.

.. _webgpu-material-extensions:

Material extensions
~~~~~~~~~~~~~~~~~~~

A ``PhysicalMaterial``'s glTF extensions are drawn with the formulas of ``pbr.frag``:

* ``clearcoat``, ``clearcoatRoughness`` and the clearcoat normal map: a second GGX lobe
  of fixed F0 0.04 over the surface, driven by the geometric normal (the clearcoat
  normal map turns it, the base normal map does not), which takes the energy it reflects
  from the diffuse and specular terms below it and reflects the environment too.
* ``sheenColor`` and ``sheenRoughness``: the Charlie distribution with the Estevez-Kulla
  visibility for each light, and for the environment the sheen's directional albedo, which
  the base layer gives up.  The albedo is the blue channel of the BRDF table in the
  ``full`` probe, built with ``shaders/slang/ibl.slang``, and ``pbr.frag``'s fit of the roughness
  and the view cosine in the analytic sky and with image-based light off.
* ``specular`` and ``specularColor``: the colour tints the dielectric F0 that ``ior``
  gives, and the factor is the reflectance at grazing angles.  A metal keeps a grazing
  reflectance of 1.
* ``ior``: the dielectric F0 of every draw, glass or not.
* ``iridescence``, ``iridescenceIor`` and the thickness range with its map: the thin-film
  Fresnel of the Khronos reference, turned back into an F0 that the lobes' Schlick term
  reproduces.
* ``anisotropyStrength``, ``anisotropyRotation`` and the anisotropy map: the specular lobe
  stretched along a direction in the tangent plane, and the reflection of the environment
  bent toward the bitangent.  A vertex with no tangent is lit without it.
* ``emissiveStrength``: a multiplier on the emissive colour.
* ``diffuseTransmission`` and its colour: light on the far side of the surface, by the
  back-facing cosine, and the environment behind it, take the colour (times the volume's
  ``attenuationColor`` where it has an attenuation distance) in proportion to the factor,
  which the reflected diffuse light gives up.
* ``retroreflection``: the specular lobes evaluated with the view mirrored about the normal,
  blended in by the factor.
* ``transmission``, ``thickness``, ``attenuationColor``, ``attenuationDistance`` and
  ``dispersion`` are :ref:`webgpu-transmission`; the transmission and thickness maps scale
  the factors.

The maps of the extensions (17 channels, ``materialextensions.EXTENSION_CHANNELS``) are the
layers of one ``rgba8unorm`` array texture with a mip chain, a layer for each map the material
has.  The block of factors, and the layer of each map, are at the end of the draw's ``Mapping``
block, so two draws with different extension factors are separate instanced groups.
Each map reads the coordinate set and transform of its channel, as the core maps do.  The
maps of one material are resampled bilinearly to the largest width and height among them,
and are read through the first of their sampler states (filters and edge rules), where GL
reads each with its own.  Where a material's extension maps agree in size, the picture is GL's.
Colour maps (specular colour, sheen colour, diffuse transmission colour) are decoded from sRGB
where the frame is lit in linear light.  The tangents an anisotropic material or a clearcoat
normal map reads are the geometry's, or the estimate of the core normal map.

The retroreflection and multiscatter colour maps share the sampler of the iridescence and clearcoat normal maps on GL, and are
read only where the material has no map for the sampler they share.  The pass drops them in that case too.  The scatter strength
map is carried and read by no shader, as on GL.  ``SpecularGlossinessMaterial`` is :ref:`webgpu-texture-layers`.

.. _webgpu-volume-scatter:

Volume scatter
~~~~~~~~~~~~~~

A material with a ``VolumeScatterMaterialExtension`` (``scatter.has_volume_scatter``, flag bit 256) is drawn as
``pbr.frag`` draws it.  Before the colour passes the opaque and glass draws of such materials are drawn into a 32-bit float
target of the frame's size with a depth buffer of its own (``scattertargets.ScatterTargets``, the ``fragment_scatter`` entry
points): the light their diffuse transmission takes in, lit from the front by the single scatter and from behind through the
volume, and from the environment, in the colour channels, and the distance in front of the eye in the alpha.  The
light scattered many times leaves the back lobes (``back_share``).  The colour passes read the buffer texel by texel
(``textureLoad``, as GL's buffer is read with nearest filtering) at the 55 golden-angle offsets of
``scatter.scatter_samples`` (the uniform of ``scattertargets.samples_block``), weighting each by the Burley profile over the
distance between the two points (``subsurface_light``) and adding the result, tinted by the diffuse transmission colour and by
the multiscatter colour over the single-scatter albedo the buffer was written with, to the lit colour.  The blended draws, the pick draws and the scatter pass itself read an empty buffer, so a scattering material
that blends gets no subsurface light, as on GL.  The buffer is bound at binding 6 of group 3 and the samples at binding 7; the
retroreflection and multiscatter maps are layers 14 and 16 of the extension array, five bits a layer in the block's three
layer words.

The six scenes of ``VOLUME_SCATTER_SCENES`` match desktop GL to 1 of 255.

.. _webgpu-walk:

The walk of the scene
~~~~~~~~~~~~~~~~~~~~~

The frame draws from a walk of the scene's nodes: every shape, light, background, fog, viewpoint, LOD, layer node and the rest, each with its path.  ``framescene.SceneWalk``
keeps the walk across frames.  It is made again when a child is added or removed, a ``Switch`` or ``LOD`` chooses, the children of a node are replaced (the messages the GL
pass's observer of the scenegraph acts on, counted by ``StructureWatch``), the scene's own nodes are not those it was made from, or a node that chooses its rendered
children by more than its children field (a ``Switch``, an ``Inline``, a node that overrides ``renderedChildren``) answers differently.  Every frame reads the shapes and
lights from the kept paths, since a shape is drawn while it has a geometry and a light while it is on.  A joint hierarchy of Transforms with no shape is visited by the
walk that is made, and by no frame that follows it.

A group whose ``walksByChild`` is true has its children walked one at a time, and the walk of a child is kept while its group's path is the
same and nothing under it changes.  ``TilesTerrain`` is such a group: a tile that arrives or leaves costs the walk of that tile and of what
is outside the group, and the other tiles are neither visited nor asked what they hold.  A change to the structure anywhere other than a
streaming group's own list of children walks every child again.  Set it on a group of your own whose children come and go while the
others stay as they are::

    class Chunks(Group):
        walksByChild = True

A node that chooses its rendered children (a ``LOD``, a ``Switch``) has the children it chose walked as a part of their own, so that choosing
others costs the walk of those and not of the group that holds the node: a town of hundreds of LOD nodes in one tile re-walks only the levels
that changed.  The parts of a walk are merged sixteen at a time (``framescene.BUNCH``), which keeps the lists a change remakes to the
bunch it is in.

Nodes made on a loading thread, in a block of ``unattached.building()``, change no scene's walk (:ref:`building-off-the-scene`).

.. _webgpu-skinning:

Skinned meshes
~~~~~~~~~~~~~~

A ``PBRMesh`` with ``skin_joints`` and ``skin_weights`` (a glTF skin, a character's body, an X3D ``HAnimHumanoid``'s skin) is posed in the
vertex stage as ``_skinning_inc.glsl`` poses it, from the matrices of ``set_skin_matrices`` (``jointpalette``).  The mesh's arrays keep
the rest pose and nothing is uploaded when the pose changes except the matrices:

* The matrices of every skinned mesh of the device are one storage buffer, the joint palette (binding 30 of group 1, 64 bytes a
  joint, 1024 joints to start and doubling).  A mesh is given a range of it the first time it is drawn posed and queues its matrices
  for the range when its ``skin_version`` has moved; ``SkinPalette.flush`` writes the frame's queue before the frame is encoded, the ranges that
  follow one another as one write.  A range whose mesh has been collected goes to the next mesh with as many joints.  A draw carries the
  first joint of its range, plus one, in the last float of its object block (``Object.scope.w``); 0 is a mesh that has no pose yet,
  which is drawn at rest, as on GL.
* A vertex's four joints and four weights are a third vertex buffer (locations 7 and 8, as floats, ``SKIN_LAYOUT``), made when the
  mesh is first drawn.  The shader blends the four matrices, turns the position, the normal (normalised) and the tangent, and the
  rest of the vertex stage is the unskinned one.  A skinned draw always binds the tangent buffer, since a posed vertex turns its tangent.
* The normal is normalised in the vertex stage for every draw, as ``pbr.vert`` does, so vertices that a non-uniform scale leaves
  with normals of different lengths interpolate as GL's do.
* A skinned caster is drawn into each shadow map by its own entry point (``shadow_skinned_vertex``) with its own range of the palette.
  Casters of one mesh are one instanced draw in each map (``shadow_skinned_instanced_vertex``): an instance's record is its model-view in the
  light's view and the first joint of its figure's range (``CasterView`` in ``pbr_lit.slang``, 80 bytes, which every instanced caster uses).
  A caster's box for the map's culling is that of the posed mesh (``posed_corners``: ``PBRMesh.posed_extent``, the joints' reach carried by the pose).
* The pick pass draws a skinned shape through ``vertex_skinned_pick``, so a pick finds the shape where it is posed.

* A skinned shape drawn in the ``wireframe`` or ``point`` shading is posed too: those draws read the mesh as storage, and a second storage buffer holds each
  vertex's joints and weights (binding 35, 8 floats a vertex), so that ``vertex_wire_skinned_lines`` and ``vertex_wire_skinned_points`` pose each corner of a
  triangle, determine the culling by the winding of the posed corners and turn the normal.
* A skinned ``InstancedShape`` is one instanced draw (``vertex_skinned_instanced``): each instance's record is the shape's block placed, with the shape's range of the
  palette.  Its shadow is drawn at each placement, by the shadow entry of a skinned caster, as is the shadow of a clipped or waved shape of placements.

* Shapes of one skinned mesh group into one instanced draw (``vertex_skinned_instanced``) as shapes of any mesh do, each instance carrying the first joint of
  its own range.  Meshes whose vertices, joints and weights are the same (the figures of one build, each its own geometry node) share one device mesh
  (``skin_digest`` joins the content key), so a crowd of them is one draw.
* A ``PBRMesh`` with a normal map and no ``tangents`` is drawn without the map, as GL draws it; the meshes of the procedural geometries and the
  other node types are given estimated tangents, as GL's are.

The shadow maps are kept between frames (``shadowlayers.ShadowMemory``).  A layer of the depth array, or a face of the cube array, is drawn from the light's view and
projection, the size of the map and the casters; the key of a layer holds the bytes of the two matrices, the size of the part and the set of casters
(``CasterSet``, one object while each caster's mesh, world matrix, skin version and, for a layer node, ``NodeDrawer.shadow_key`` are the same objects and values).
A layer whose key is what it was last drawn from, in the texture it is in, is left out of the frame: no pass, no clear, no draws planned.  A frame whose lamps (their nodes,
world matrices and, through ``shadowlayers.watch_light``, any field set), casters, camera and settings are as the frame before's reuses the plan and the ``Shadows`` block
as well, so that it fits and culls nothing.  The memory records a frame once the queue has it, so a frame that fails before it is submitted leaves the record of the one before.
A skinned caster's ``skin_version`` is among the casters' inputs, so its maps follow the pose the processor holds (every frame for figures the processor poses, every ``Crowd.BOUNDS_INTERVAL`` frames
for figures a compute pass poses).  A clipped or waving caster, or a layer node with no ``shadow_key``, makes the casters' inputs unequal to any other: its maps are drawn in every frame.
``DevicePass.shadow_passes_drawn`` counts the depth passes a frame encoded.
The world points and the box of each caster, which the maps are fitted and culled by, are rows kept in ``shadowlayers.CasterRows`` for as long as the caster's world matrix object and
bounding volume are the same objects.  A frame whose casters differ from the frame before's by the shapes a tile brought works out the rows of those shapes and joins them to the rest; a shape that moved,
or whose volume was replaced, has its row worked out again.  ``CasterRows.made`` counts the rows worked out.
A directional light's cascades are counted by ``shadowcascades.CascadeCount`` from ``context.frameCounter.recentFps()`` (one, two with sustained headroom), the GL pass's thresholds; ``shadowCascades`` pins the count.

A ``Crowd`` composes its figures' skeletons and palettes in compute passes (``character/deviceskeleton.py`` with the Slang modules ``skeleton_world``,
``skeleton_palette`` and ``pose_blend``), with the dispatches and tables of GL's ``gpuskeleton``: one thread per joint composes the worlds by walking to the root, one thread per
joint of each skin writes ``inverse_bind * world * inverse(world of the mesh node)`` straight into the joint palette, and the blend samples the clips for every figure.  The palette is the
device's ``SkinPalette``: ``reserve`` gives a mesh a range for a pass to fill (``PBRMesh.skin_from_gpu``), the draw reads the range without writing it (``joint_base``), and a palette that outgrows its buffer
copies the filled ranges to the new buffer on the device (``Frame.copy_buffer``).  The inverse of the mesh node's world is the affine inverse of the 3 by 3 block, since a world matrix is built from translations, rotations and scales.
Each call that dispatches records a frame of its own and hands it to ``Device.submit_with_next``, so the queue runs it before the frame that draws (the Vulkan device in the same submission as the frame that draws, the WebGPU device at once); these submissions are not counted among the frames in flight (``Device.submit(frame, counted=False)``), so the host does not wait for the previous picture before it records the next one; inside ``gpuskeleton.skeleton_batch(mode)`` (which a ``Population`` opens round the crowds it poses) the passes of every crowd are recorded into one frame that is submitted when the block ends, and a crowd that dispatches twice in one block (two groups of figures doing different things) starts a frame for the second.  A crowd that blends on the device in the block puts its blend and palettes off to the block's end, where the crowds of one rig layout and one palette run together: one skeleton holds their clips, rest poses and skins end to end, written again where the crowds or their descriptions change, and the figures' rows of ``figure_layers`` name the first joint of each one's rest pose.  A crowd's blend, worlds and palettes are one frame, and the tables only the host writes (layers, figure layers, masks, targets and mesh slots) are written again only where their contents differ from the last write.  The blend binds ten storage buffers to a stage; a device with a lower ``storage_stage_limit`` blends in numpy.
``OPENGLCONTEXT_GPU_SKELETON=0`` and ``OPENGLCONTEXT_GPU_BLEND=0`` apply as on GL.  The palettes and the blended pose match the numpy ones within 1e-5 for a 57-joint rig, a shallow rig,
masked layers, two clips at unequal weights, linear and cubic-spline clips and a figure carrying something (``tests/unit/backends/webgpu/test_webgpu_skeleton.py``).

A crowd is drawn from a table (``DeviceCrowds.crowd_batches``).  Shapes that draw alike (``Static.crowd_key``, and the winding of their placement), in a number that
instancing collapses, are made into one instanced draw from their matrices and material tails with no draw object for each shape, and into one ``_CasterBatch`` (mesh,
worlds, first joints and boxes as arrays) for the shadow maps, whose world points also fit the maps (``shadowlayers.plan_shadows(bounded=...)``).  A frame whose draws
carry state of their own (a LocalFog, ClipPlanes, zones, picking, the wireframe, a capture) draws each shape as a draw of its own.  The boxes of a crowd's figures whose
pose has moved are one product over their poses (``jointpalette.posed_corners_of``).

.. _webgpu-crowd-columns:

The groups are kept as columns (``crowdrows.CrowdRows``, one ``CrowdGroup`` for each set of shapes that draw alike and wind alike): the worlds of the figures, the material half of
each record, each figure's first joint and its palette range.  A frame whose shapes (the walk's, node for node), shape states
(``shapestate.generation``) and palette ranges (``SkinPalette.stamp``) are those of the frame that made them asks no shape for its static, its state or its joint.
Each path's matrix is read from the cache holder it was answered from, and a figure whose holder answers another matrix is read again; the records are made again for the
figures that moved or, as one product, for all of them where the camera has.  The poses of figures the processor poses are one block: the poses that moved are stacked once
(``SkinPalette.place_block``) and the same stack bounds them (``jointpalette.posed_corners_stack``).  A group is not kept where a figure's tail is its own (a scoped light), a texture of
its material is generated, or its figures are posed by both a compute pass and the processor.  A frame is 5 or 6 Python and C calls for each figure of a group
(``test_webgpu_crowd_rows.py`` holds it to 8 and 9).

The twelve scenes of ``SKIN_SCENES`` (bent at the middle, three joints, not yet posed, at rest, moved and scaled, two meshes in two poses,
a normal map, a texture, glass, the shadow on a floor, six bars of one build in poses of their own, and their shadows) match desktop GL to 1 of 255, and so do the seven of ``SKIN_PLACEMENT_SCENES`` (a bent bar in wireframe
and as points, two poses in wireframe, three placements posed and at rest, their shadow, five bars of one mesh), the wireframes by the coverage rule of :ref:`webgpu-document-lighting`; a pick over
the bent bar finds the same shape and depth as GL.

.. _webgpu-local-state:

Local fog, clip planes, fog coordinates, baked light and billboards
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A lit draw reads four things that belong to the draw and not to the frame, as ``pbr.frag`` and ``pbr.vert`` read them
(``statetable``).  The draws of a frame that have any of them are given an index into a table of states (a storage buffer, binding 31 of
group 1) in ``Object.scope.y``; the state at index 0 is all zeros, which a draw with none reads, and equal states are one entry.  A state
is 16 vectors of four floats (256 bytes): the fog colour and density, the LocalFog's mode plus one, flags, the grid's light, up to 8 planes and the
water's wave (:ref:`webgpu-water`).
A frame whose scene has none of the nodes below draws as before: its table is the empty state and its draws carry index 0.

The vertex and fragment stages read the table, the planes, the zones, the mirror, the wave and the impostor's card only in a pipeline compiled for them: the shader's
``FEATURES`` (a pipeline constant, ``statetable.shader_features``) has a bit for each of those six, and a pipeline is made for the union of what its draws
carry (``PipelineDescription.constants``).  A draw with no state is drawn by a pipeline with none of the reads.  Each read left in costs
a fragment about 0.15 ms of a 4K frame of 24 large spheres on a Radeon 8060S (0.85 ms with none, 1.2 ms with the first four): a state read in
a branch of a uniform value is not removed by the driver's compiler, a constant is.

* ``LocalFog`` fogs the siblings in its parent group and their descendants (lines, points and text included: ``line_fragment`` reads the state of its draw as ``shade`` does, and the
  pipelines of lines and points declare the table of states, which a draw with no state reads as index 0) in place of the scene's ``Fog``, the deepest group's where
  they nest, with the fog's own mode, density (the reciprocal of ``visibilityRange`` scaled by the group's matrix) and colour
  (``localfog.fog_for``).  A LocalFog of no range gives its group no fog.  The fragment stage reads the draw's fog in place of the frame's
  (``fog_mode``, ``fog_colour_density`` in the shader).
* ``ClipPlane`` clips the siblings in its parent group and their descendants (``clipscope.ClipPlanes``, the GL pass's own scope rules),
  the nearest 8 planes of each draw, in the drawn shape's own space.  WGSL has no clip distances, so the vertex stage hands the fragment the
  vertex's position in that space and a fragment is discarded where ``a*x + b*y + c*z + d`` is negative.  That is the distance GL
  interpolates, so a pixel is kept where GL keeps it, except for a pixel centre exactly on a plane, which either picture may keep.  A
  shadow caster that is clipped is drawn into each shadow map alone, by a depth pass with a fragment stage of its own that discards the same
  way (``shadow_clipped_vertex``, ``shadow_clipped_fragment``), and the pick pass discards where the lit draw does.  Lines, points and text
  are clipped by the same planes: a draw of lines or points has the vertex's position in the shape's own space (``LineOutput.local``) and its fragment stage discards by
  the state of its block as the lit one does, and a text's quads carry the state of the text's path through the lit stage.  A shape whose appearance brings its own program or whose geometry draws with one of its own is not clipped, as on GL
  (``clipscope.clipped_by_pass``).
* ``FogCoordinate`` on a geometry the lit program draws gives each vertex a fog depth, the share of the fog colour in place of the one the distance gives, where
  the draw is fogged by the scene's Fog or a LocalFog.  The depths are the last float of each vertex of the second vertex buffer
  (``EXTRAS_LAYOUT`` is 44 bytes), which a geometry with a FogCoordinate always binds; the mesh is not shared with another that has the
  same triangles.  A depth list shorter than the coordinates gives its last to the rest, as on GL (``fogcoordinate.vertex_depths``).  Lines and points are fogged by distance on both APIs (``docs/x3d.rst``): a FogCoordinate on a line set or point set changes neither picture
  (``test_a_fog_coordinate_does_not_change_lines_or_points``), and two scenes of them match GL.
* ``LightGrid`` lights a shape that has no lightmap of its own from the grid's sample at the middle of its bounds in the world
  (``LightGrid.sample``, once a frame for each shape): the ambient term and the directional term shaded by the normal join the environment
  terms of the PBR branch as a lightmap does.  A shape with a lightmap is left to it, whether or not the lightmap's picture has loaded, and a document's Phong and unlit draws take no grid
  light, as on GL; desktop GL clears the grid light of the draw before from the program at a shape with a lightmap.
* ``Billboard`` turns toward the camera once a frame (``billboard.Facing``, the GL pass's own): about its ``axisOfRotation``, or with the
  viewer's up where that is zero.  A frame of one part turns them for the context's camera before the generated textures are drawn and for
  the bound camera again once it is known.  A frame of parts binds the cameras of its layers and views first (``stage_stack``) and turns the
  Billboards before the generated textures are planned: each layer of a ``LayerSet`` turns its own toward the camera of its first part, and a window of
  several views turns them toward the first view's, so a generated texture's drawing shows them turned for the frame that draws it, as on GL.  The shadow maps and the pick pass see the turned shape.

Not the same as GL: an instanced draw of shapes that share a mesh keeps a state for each instance, so none of these keeps shapes out of
an instanced group, where GL draws a clipped shape alone.

The scenes of ``FOG_SCENES`` (6), ``FOG_COORDINATE_SCENES`` (6), ``CLIP_SCENES`` (7: a group, a moved and scaled group, nested planes, a
disabled plane, a metal, glass, a shadow), ``GRID_SCENES`` (5), ``BILLBOARD_SCENES`` (4) and ``STACK_SCENES`` (2) match desktop GL to 1 of
255; a pick past a clipped ball finds the shape and depth GL does.  Seven scenes of lines, points and text in a LocalFog or cut by a ClipPlane
(``tests/helpers/webgpu_layer_scenes.py``) match: the points and the text to 1 of 255, the lines as coverage.

.. _webgpu-zones:

Zones
~~~~~

A ``Zone`` (:doc:`zones`) is placed once a frame by ``placed_zones``, and the arithmetic that says what each draw, the camera and the lights get of
it is :mod:`OpenGLContext.passes.zonelayers`, the GL pass's own (``framezones``).  A draw is asked once, and again when its object has new bounds,
a zone is placed again or edited, a probe layer changes or the lights are bound to other slots, or when the object has moved further than its slack (the
distance its bounding sphere had to the nearest edge of a zone's reach when it was classified, ``zonelayers.ZoneTable.sphere_slack``) or has been scaled up; an
object that has not moved, has turned in place or has moved within its slack is a dictionary lookup.  The objects of a frame that are stale are measured
and classified against every zone together (``FrameZones.refresh``, ``zonelayers.measure_objects`` and ``ZoneTable.classify_many``) before the draws ask, as the GL pass's ``refreshZones`` does:
500 objects moving near the edges of eight zones cost 9.1 ms a frame classified one at a time and 2.7 ms together (CPU, Python).  A scene with no zone pays nothing a frame beyond one test.  A frame in which no node on a zone's path and no setting of a zone had a field set places no zone and asks no path for its matrix (``changewatch.Stamp``, ``FrameZones.place(paths, stamp)``).

* The environment layers that reach a draw (at most 4, ``zonelayers.MAX_ZONE_LAYERS``) are a ``ZoneState`` of the table of zone states (a storage
  buffer, binding 32 of group 1, 416 bytes a state, equal states one entry); the draw's state names it in the last float of ``grid_direction``
  (:ref:`webgpu-local-state`).  The shader weighs each layer at the fragment's world position (``zone_distance``, ``zone_weight``, ``zone_shares``:
  the signed distances of a box, sphere, ellipsoid, capsule and cylinder, one inside the surface and none ``blend`` metres out, each layer laid
  over the ones below it) and scales the environment by the shares: ``env_irradiance`` and ``env_radiance`` read the scene's probe at the share
  it keeps and a layer's own probe at the layer's share, the analytic sky and the flat ambient fill are scaled by all of them, as ``pbr.frag`` does.  A
  layer whose setting is not enabled has no environment.
* The probe is an array of cubes, 1 until a zone needs more and then the next power of two, which is made again, and every layer filled again from
  what it was filled from, where a zone needs more (``Probe.layers``, ``environmentprobe.convolve_cube``, ``upload_light``).  Layer 0 is the scene's
  environment.  A zone that names an ``ImageBasedLight`` has it in a layer, uploaded as the scene's own light is.  A zone with ``capture``
  has the scene drawn into a 128 texel ``rgba16float`` cube from its capture centre, a face being the plan of a part through a fixed camera as a generated
  texture's is (:ref:`webgpu-generated`): linear HDR (the frame's ``hdr`` flag), the opaque draws and the background, a transmissive surface as an
  opaque one, no shadows.  The cube's mips are made as a generated cube's and the cube is convolved into the zone's layer in the frame that draws its last
  face (``Planned.convolve``).  The schedule is the GL pass's own (``CaptureSchedule``): a zone is asked for when something it lights is first drawn
  and captured twice, the first with no environment of its own and the second lit by the first, and once more when the camera is first inside it;
  the nearest zone is captured first and ``zoneCaptureFaces`` (``OPENGLCONTEXT_ZONE_CAPTURE_FACES``, 6 by default) faces are drawn a frame.  A zone reads the
  scene's environment until its first capture is convolved.  The faces read the shadow maps the frame's own view made, through their own cameras, as
  the mirror views do, so a room shut from the sun is dark in its capture; those maps are fitted to the frame's view, and a surface the capture sees
  that the view does not take the sun unshadowed.  Probe layers are read only where the frame is lit by the prefiltered probe (``ibl``
  ``full``); in the analytic mode and with the environment off the shares scale the sky or the ambient fill.
* ``ZoneLights`` gives a draw its light mask: a light a zone names lights the draws that reach the zone, and off outside every zone that names it, and a
  zone with its lights setting not enabled darkens every light it does not name for what is wholly inside it (``zonelayers.light_mask``).  The mask is
  joined to the draw's light scope in the first float of its scope row.
* ``ZoneVisibility`` hides the nodes a zone does not show the camera: the draws whose path holds one are left out of the frame, its shadow maps and
  its captures, for the camera of the frame (``zonelayers.hidden_nodes``, which ``zoneHiddenAt`` uses on GL).  The GL shadow pass leaves such a
  node out as well.

``ZoneMirrors`` determines which mirrors draw a reflection for the camera (:ref:`webgpu-mirrors`).  A probe layer is not read in a frame drawn without the prefiltered probe.  An object that
crosses more zones than the shader holds keeps the zones nearest the camera, as on GL, chosen again when the camera moves 32 metres; The audio, reverb and gravity settings are not render settings.

The 14 scenes of ``tests/helpers/webgpu_zone_scenes.py`` (a zone dimming the environment of a rough and of a metal surface, a blended edge, a zone not
enabled, sphere, capsule, cylinder and ellipsoid zones, two zones layered by priority, a zone that names a light, one that switches the lights off,
a node a zone shows and one it hides, a zone lit by an image-based light and a zone that captures its probe) match desktop GL to 1 of 255, except at
the edge of a zone with no ``blend``, where up to 12 pixels (16 for a zone that is not enabled) differ at the edge of the floor.

.. _webgpu-mirrors:

Planar reflections
~~~~~~~~~~~~~~~~~~

A surface whose material carries a ``PlanarReflector`` (:doc:`reflections`) reflects the scene on WebGPU as it does on GL.  The planner, the tile packer and the
mirror's camera are the GL pass's own and hold no GL (``reflectionplanner.ReflectionPlanner``, ``reflectiontiles``, ``reflection.plan_mirror``); the WebGPU
pass makes the draw records they read (``mirroratlas.mirror_record``) and draws what they plan, with the strategy that draws each mirror view as a pass of its own.

* The atlas (``mirroratlas.Atlas``) is one ``rgba16float`` texture and its depth, sized from the window by ``reflectionAtlas`` as on GL.  A tile is cleared
  with its gutter to alpha 0 and the far plane, and its mirror view is the scene's opaque draws through the mirror's camera, as linear HDR, with no sky and no
  transparent shapes.  The mirror's own surface is left out of its view, and a mirror seen in a mirror view is left out until the reflection it would
  show has been drawn (the view is drawn again the next frame).  The rows of the atlas run as GL's, so a tile's rectangle and a lookup's matrix and bounds are
  the planner's numbers unchanged.  A mirror view reads the frame's shadow maps through its own camera, and takes the fog, clip planes, light grid and skinning of
  the scene's draws.
* A mirror's draw reads its reflection through a ``MirrorState`` (``mirror_states``, a storage buffer, binding 33 of group 1, 128 bytes: the matrix, the
  transform, the bounds, the plane normal and distortion, and whether the surface is replaced, its reflectance and the blurred levels).  The draw's state names
  it in ``DrawState.grid_ambient.w`` (:ref:`webgpu-local-state`).  The atlas is a texture of group 3 (binding 8): the one the frame's mirror views are drawn into for the main
  views, and a copy of it made before the frame's mirror views are drawn for a mirror seen in a mirror view, since a pass may not read the texture it draws into.
  ``mirror_reflected`` of ``pbr_lit.slang`` is ``pbr.frag``'s ``mirrorReflected``: the lookup through the lookup matrix, the crop, the distortion by the normal
  map, the blurred level a rough surface reads, what the surface reflects of the environment, a lightmap and the light grid where the tile drew nothing,
  and the surface's own colour and Fresnel, with image-based light on or off; ``planar_reflected``, with ``replace``, is the picture and the probe alone.
* The blurred levels are the bilinear read of the level above, made after the frame's last mirror view where a reflector is rough (``Atlas.mipmap``).
* The budget is the definition's (:doc:`reflections`): ``reflectionViews`` mirror views a frame, 2 where it is 0 (each view is a pass, as under GL's ``sequential`` strategy),
  ``reflectionBounces``, ``reflectionSeparateViews``, ``reflectionAtlas``.  A frame that cannot draw every reflection draws the rest in the frames after, in the planner's
  order.  ``planarReflections`` switches every mirror to the probe.  ``reflectionMilliseconds`` adjusts the planner's time scale by the GPU time of the frame's mirror views, as on GL
  (``DeviceMirrors``, ``passes/device/mirrorstage.py``): the views are bracketed by two timestamps (``render.device.GpuTimer``, ``Frame.stamp``, ``Frame.resolve``; wgpu's ``timestamp-query`` feature, which the device asks the
  adapter for), the measurement is read a frame or two later with no wait, and a frame is not timed while a measurement is outstanding.  An adapter with no timestamp queries measures
  nothing and the scale stays at 1.  An exception drawing a mirror view is logged once and switches planar reflections off for the session
  (``LayerGuard``), as on GL.  ``ZoneMirrors`` is the planner's ``allowed`` (``FrameZones.mirror_allowed``).

A mirror's probe (:ref:`mirror-probes`) is not read by the WebGPU pass: the planner's ``probes`` flag stays off, so a probed mirror is planned a view like any other, and
``DeviceMirrors`` logs one warning the first frame such a mirror is in the scene.

Water is a mirror whose plane is the sheet's mean level (:ref:`webgpu-water`).  A mirror seen in a drawing a capture makes (a generated texture, a zone probe) reflects the probe, as on GL, where the drawing is made with no planar reflection lookups
(``generatedtextures``).

The scenes of ``tests/helpers/webgpu_mirror_scenes.py`` (a wall mirror, from the side, replacing its surface, dim, rough, too rough to reflect, a polished floor, a mirror at a quarter
of the pixels, distortion, two mirrors in one plane, two facing each other, two in a corner, a ball before a mirror, shadows, fog, and a mirror a zone switches off or names) match desktop
GL to 2 of 255.  Where a shape's silhouette stands in the atlas, one texel (of 6400) is covered by one rasteriser and not the other, and the mirror reads it over a few pixels: up to 12 pixels
differ by up to 129.

.. _webgpu-water:

Water
~~~~~

A mesh with a ``waveStyle`` (:doc:`water`: ``water_surface``, ``water_ribbon`` and ``water_glints`` with ``on_gpu=True``, a tagged glTF surface) is
moved and shaded as GL moves and shades it.  Its draw carries the style's amplitude, wavelength, speed, steepness, ripple scale, flow, seed, spread, crest
and wind, the geometry's ``wave_time`` and the metres between its vertices (``wave_spacing``), in four vectors of its state (``statetable.wave_rows``), read from
the table once a frame, so that advancing ``wave_time`` uploads nothing but the table.

* The vertex stage (``waved`` in ``_lit_waves.slang``, from ``_wave_inc.glsl``'s ``applyWave``) sums the swell's 40 waves at the vertex's own x and z, moves the
  vertex up and, for a style with a crest, toward the crests, and sets the normal from the surface's tangents, before the model-view places it.  Every vertex
  entry that places a vertex does this, so the pick pass, the wireframe and point shadings and the mirror views see the moved sheet.
* The fragment stage tilts the normal by the ripple (``wave_ripple``, from ``waveRipple``: sixteen waves in gusts, each fading as its wavelength falls from four
  pixels to two, measured by ``fwidth`` of the position in the sheet) along the sheet's own axes, before a normal map is read.  The position is the vertex's
  place in the undisturbed sheet.
* A shadow map moves water as the lit pass does (``shadow_waved_vertex``).  The caster's bounds are raised and lowered by four standard deviations of the swell
  (``statetable.wave_reach``) where the map is fitted, and where a map determines whether the sheet is in its view.  The desktop shadow pass
  sets the wave of every caster as well.
* Water is a mirror (``reflection.shape_reflector``), so it reflects the scene through the mirror machinery of :ref:`webgpu-mirrors`, and the
  environment probe where nothing was mirrored; a camera under the surface gets no reflection.  A draw of water is never part of an instanced group.
* The medium is the fog of ``submerge`` and ``medium_fog``, which the pass draws as it draws any ``Fog``.

The 17 scenes of ``tests/helpers/webgpu_water_scenes.py`` (still, breeze, choppy and flowing styles at three times, a style of the scene, a sheet at a level,
water built with the wave in its vertices, a shore the sheet reflects, a lake to the horizon, a river, a bed under the sheet, the shadow of the wave, a
camera under water and under slime, and the medium switched off) match desktop GL to 1 of 255 over most of the picture, up to 9 on at most 11 pixels at a crest, a reflected edge or a shadow's edge, with a mean difference of 0.09
to 0.53: the swell and the ripple are sums of sines and cosines of arguments in the hundreds of radians, which the two compilers round differently.

.. _webgpu-lod:

Levels of detail and impostors
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``LOD`` and ``ScreenCoverageLOD`` (:doc:`lod`) draw the level the frame's cameras choose.  The pass finds the LOD nodes in its walk, and once
the frame's camera is bound (each part's, for a window of several views or a layer stack) it asks ``levelchoice.LevelChoice``, the choice the GL passes make
with no GL in it, which level each node draws: the finest any camera asks for, by distance for an ``LOD`` and by the share of the window's height
the node's bounding sphere spans for a ``ScreenCoverageLOD``, with the node's hysteresis.  A frame in which a level changes walks the scene again; a
frame that changes none does not walk it.  The shadow maps and the pick pass see the level the camera chose.

A material with ``octahedralViews`` is an impostor: its draw carries the atlas's views along a side, its layout and half a texel of the atlas in the
card row of its state, and the vertex stage (``place`` in ``pbr_lit.slang``, from ``pbr.vert``) hangs the quad off the object's origin turned flat to the
viewer, scaled by the model-view's mean scale, with the texture coordinate moved into the tile of the direction it is looked at from
(``octahedral_uv``, the arithmetic of ``scenegraph/octahedral.py``).  Impostors of one material may be one instanced draw.  An impostor casts no
shadow, as on GL (``shadowmath.casts_shadow``).

The 22 scenes of ``tests/helpers/webgpu_lod_scenes.py`` (a distance and a coverage node near, in the middle, far and below every coverage, a centre, a row
of nodes, a node in a scaled group, the shadow of a far level, and cards turned about two axes, seen from below on a hemisphere and a sphere atlas, with a
cut-out, lit, scaled, instanced, and as the last level of a chain) match desktop GL to 1 of 255.

.. _webgpu-nodes:

Layer nodes
~~~~~~~~~~~

Terrain, vegetation, particles and the other layers of ``scenegraph/`` draw through programs and buffers of their own
(``GLLayer`` on GL).  On WebGPU a :class:`~OpenGLContext.passes.device.nodedrawers.NodeDrawer` makes those for one node on one
device, and ``passes/device/nodedrawers.py`` is how the frame finds and drives it.  ``register(node_class, drawer)`` names the
renderer of a node class by module path, the class of the node and its parents are looked up (``drawer_class``), and the
renderer's module is imported when a node of the class is first drawn.  A shape whose geometry has a renderer is left out
of the lit draws and handed to it.

For each part of the frame (the whole frame, a layer, a view, a mirror's tile, a face of a generated cube) the pass gives the
renderer a ``NodeFrame``: the camera, the projection and its WebGPU clip form, the display (exposure, tone curve code, encoding
to sRGB), the fog (the scene's bound Fog, or the engine's aerial haze where there is none, as GL layers are fogged), the target's
size and whether the part turns the winding over.  The renderer answers ``NodeDraw`` objects, each of which records itself into a
render pass for the ``NodeTarget`` formats of that pass (the colour and depth formats, or a shadow map's depth alone).  A draw that samples the frame's depth
(``reads_depth``, :ref:`webgpu-volumes`) is recorded into a pass that holds the depth read-only, and ``NodeTarget.depth`` is that texture; a draw that can be picked (``pick``) is recorded again into the pick pass.  Opaque draws
follow the lit shapes' in the colour pass; draws that blend are ordered farthest first with the blended shapes.  A renderer that
casts shadows answers ``shadow_draws`` for each shadow map with the light's view and clip matrices, and a node that casts takes part
in the fitting of the maps as any caster does.  A renderer that raises is logged once and its node is drawn no more; the frame is
drawn without it.

A renderer keeps its uniform blocks in a ``UniformRing``: one buffer, a block to each ``uniform_alignment`` step, started over
each frame and replaced by a larger one when it fills, so every draw of every part and map has a block of its own.  What nodes
share, as terrain tiles share the textures of one ground shading, is held per object in ``SharedResources``.  A layer's shader
ends its colours with ``ld_finish`` of ``shaders/slang/_layer_display.slang``: the aerial haze mixed in linear light, the exposure and tone
curve, a gamma of 2.2, and X3D's Fog mixed into the colour as displayed, in the order the GL layer shaders have them.

The device has compute passes for a renderer that needs one: ``Frame.compute_pass()`` yields a ``ComputePassEncoder`` (``set_pipeline``,
``set_bind_group``, ``dispatch``), ``Device.create_compute_pipeline(ComputePipelineDescription(program, bind_groups, constants))`` makes the
pipeline from a ``SourceProgram.of(text, compute=entry)``, and the binding kinds ``BindingKind.STORAGE`` (read only) and ``STORAGE_READ_WRITE``
with ``ShaderStages.COMPUTE`` declare its buffers.  ``BindingKind.STORAGE_TEXTURE`` is a texture of ``TextureUsage.STORAGE`` that the shader
writes texel by texel, which a Vulkan device binds and a WebGPU device does not.  ``compute_pass(writes=...)`` names the textures a pass
writes, so that a log of the frame's passes can give the pass their size and format.  A buffer a compute
pass writes can be read by a render pass recorded after it, as vertex data or as an indirect draw command.  A renderer's compute work is a
``NodeDraw.compute`` function, which the frame calls inside one compute pass that comes before every render pass.

.. _webgpu-terrain:

Terrain
^^^^^^^

``SplatTerrain`` and the ``GroundPatch`` meshes of a streamed world's tiles are drawn by ``passes/device/terraindrawer.py`` and
``shaders/slang/terrain.slang``, which follow ``terrain_splat.frag``: up to four detail materials blended by the control map over world
XZ, each read at a detail and a macro scale, the detail normals perturbing the surface normal, the baked sun term, the hemispheric
ambient, and the display and fog of the frame.  The detail colours and normals are array textures with their mip levels
(:ref:`mip levels <webgpu-mip-levels>`), the control map and the baked light are 2D textures.  They are made once for
a ``GroundShading`` and shared by every patch drawn with it; each patch has a vertex and an index buffer of its own.  Every layer
is read for every fragment and a layer whose weight is 0.001 or less contributes nothing, which is GL's result without a read
under a condition of the fragment.  The ground casts into the shadow maps with its mesh alone, and with ``occlusion.method``,
``reflections.method='screen'`` or ``gi.method='screen'`` on it writes the G-buffer (``terrain_fragment_gbuffer``, :ref:`webgpu-screen-space`).

Parity with desktop GL (``tests/helpers/webgpu_layer_scenes.py``, ``test_webgpu_layers_parity.py``, 96 by 96 on llvmpipe and
lavapipe): a close view of flat ground, where a texel of a detail layer is several pixels, is within 1 of 255 (mean 0.26).  Seen from
a distance the detail layers are minified to a few texels a pixel and the two rasterisers choose the mip level of a pixel from
slightly different derivatives, so ten scenes (one to four layers, a canopy, a placed ground, a tile of a streamed ground, exponential
and linear fog, the hill curve, a stronger exposure, a shadow on a floor) differ by up to 6 of 255 (9 with the hill curve) with a mean
of 1.0 to 1.9 over the ground.  On the Radeon 8060S (RADV and radeonsi, 1280 by 720, a 257 by 257 field of 300 m, four layers,
completion waited for, three alternating runs under the bench lock): 0.79 ms on GL and 0.55 ms on WebGPU, and 1.73 ms and 1.23 ms
with a sun shadow.

.. _webgpu-vegetation:

Vegetation
^^^^^^^^^^

``InstancedMeshLOD`` (the trees near the camera, an opaque and a foliage part for each species), ``InstancedClumps`` (grass-clump meshes) and
``InstancedBillboards`` (cards that face the camera) are drawn by ``passes/device/vegetationdrawer.py`` with ``shaders/slang/vegetation.slang``, which follows
``veg_mesh``, ``veg_clump`` and ``veg_billboard``: an alpha cutout, the hemispheric ambient and the sun on the instance's shade, the dithered
cross-fades between a mesh, its clump's coarse level and its cards (counted from the lower left of the target, as ``gl_FragCoord`` is, so the
pattern is GL's), and the display and fog of the frame.  The pictures are sRGB textures with their mip levels; a card's is clamped to its edges and
a mesh's and a clump's repeat, as the GL nodes' are.  The meshes and the clumps write the G-buffer the screen-space options read
(``mesh_fragment_gbuffer`` and ``clump_fragment_gbuffer``, :ref:`webgpu-screen-space`); cards write none.

The cull is the GPU's.  A set is uploaded once, as a storage buffer.  Each draw of a node (each part of the frame, each shadow map) has a slot of its
own, a visible buffer and an indirect command, so one draw's rows are not another's, and the frame's single compute pass
(``NodeDraw.compute``, recorded before the render passes) runs ``vegetation_cull.slang`` once for each slot: one thread an instance, which keeps it
where its box reaches into every plane of the view and into the node's ``disc``, packs it into the slot's visible buffer and counts it in the
command.  A shadow map's draw has no planes.  The render pass draws from the command.  The staged set is read again when the node's arrays change
(a card or clump node: the arrays it holds are replaced) or its ``generation`` moves (the near meshes); the slots are used again by the next frame.
Only the near meshes cast shadows, and only where their shape does.

Parity with desktop GL (``tests/helpers/webgpu_layer_scenes.py``, 96 by 96 on llvmpipe and lavapipe): twelve scenes (cards, tree impostors, grass
dissolving by distance, a disc, no cull, a narrow view, shade, fog, clumps, clumps that dither out, tree meshes, tree meshes casting shadows) are
within 4 of 255 except at the texels of a cutout's edge, where a pixel is in on one picture and out on the other: up to 120 pixels of 9216 differ by more
(up to 189 at the edge of a card), with a mean of 0.2 to 1.1.  On the Radeon 8060S (1280 by 720, completion waited for, three alternating runs under the bench
lock, median of the run medians, GL then WebGPU): 60,000 cards 0.97 and 1.04 ms, 20,000 clumps 0.90 and 0.85 ms, 3,000 trees 0.92 and 0.86 ms, and the trees with a sun
shadow 2.55 and 1.73 ms.

.. _webgpu-particles:

Particles
^^^^^^^^^

``ParticleEmitter`` and X3D's ``ParticleSystem`` (every ``geometryType`` but GEOMETRY, whose copies of the geometry are drawn as shapes) are drawn by
``passes/device/particledrawer.py`` with ``shaders/slang/particles.slang``, which follows ``particle.vert`` and ``particle.frag``.  The node simulates as it does on
GL, from its draw, and the living particles are the rows of its pool: one instanced draw of a quad strip for a sprite or a quad, of two vertices for a line, or of a
quad of ``size`` pixels for a point (WebGPU has no point size; the attenuation and the least and most size of ``PointProperties`` apply as they do on GL), and a strip
across a line wider than a pixel.  The particle is its texture, a soft round dot or its flat colour, times its colour between the two ends of its life, with the
texture's frames and transform, and a fragment at or below the alpha cutoff is discarded.  A system whose Material is lit by X3D's rules is shaded by X3D's Phong equation under the
frame's lights (``NodeFrame.lights``), a quad along its +z and a sprite facing the viewer.  An additive or alpha-blended system is depth tested and writes no depth and is ordered
farthest first with the blended shapes; an opaque system writes depth.  A system's rows are written once a frame however many parts the frame draws.  The view's frustum planes, the packed lights, the clip matrix and the camera's matrices are made once for a frame (``NodeFrame.shared``) however many systems it draws, a system's block bytes are kept while its look, the size of the part and the count of lights stay as they were, and a system's sphere is measured when the system is stepped.  An emitter's pose (its world matrix and ``direction``) is worked out again when its path's matrix is another object or its ``direction`` differs, and its look when a field of it was set (``particledrawer.EmitterSaid``, over a ``changewatch.Stamp``); a field edited in place without being set is not seen.  The frame's layer nodes with the emitters gathered into swarms are kept while the nodes and their paths are the same objects and no emitter had a field set (``particledrawer.HeldSwarms``).  A system whose sphere has a radius under ``FAR_PIXELS`` (150) pixels on screen is stepped every ``FAR_INTERVAL``-th (third) frame, as :ref:`stepping` says for GL.  Emitters of one look that the frame draws (four or more) are one ``Swarm`` there: one pool, one step, one upload and one draw, as :ref:`particle-swarms` says. A swarm of this pass is given the pass's changes (``swarms_of(pass, changes=...)``) and counts the signals of its members and of the nodes above them with a stamp: the arrays it emits from (the members' places, rates and velocities) are made again when a signal was counted, or any emitter was restarted, fired or burst, and are otherwise kept without reading the members' matrices or counts.

Parity with desktop GL (``tests/helpers/webgpu_layer_scenes.py``, 96 by 96 on llvmpipe and lavapipe): fifteen engine and X3D scenes (additive, alpha-blended and ramped sprites, a
system in a transform, textured sprites, sprites before a box, quads, translucent sprites, quads under a point light, a texture and a moved texture, points, wide lines) are
within 6 of 255 (a mean under 0.2), and nine are within 1.  Lines one pixel wide, which the two rasterisers light differently along a diagonal, are compared as coverage.  On the Radeon 8060S (1280 by 720, 20,000 additive
sprites, five alternating runs under the bench lock, median of the run medians): 3.00 ms on GL and 2.88 ms on WebGPU.  The ``ClipPlane`` nodes that reach a system (up to 8, ``NodeFrame.clips``) clip it as they do on GL: the block holds them in eye space, the vertex stage gives each vertex its distance from each plane,
and the fragment stage discards where an interpolated distance is negative, so a quad or a line is cut where the plane crosses it.  Six scenes (a plane through the sprites, a turned plane, a system beside a clipped group, streaks, a local system,
an X3D quad system) match GL within 7 of 255 (the lines as coverage).

.. _webgpu-overlay:

The overlay UI
^^^^^^^^^^^^^^

The HUD layers, the developer overlay and the panels of the overlay stack are drawn over the finished frame by ``passes/device/overlayrenderer.py``.  Every widget paints
through the calls of :class:`~OpenGLContext.ui.draw.OverlayRenderer` (``rect``, ``frame``, ``ninepatch``, ``disc``, ``pill``, ``segment``, ``glow``, ``text``,
``pushScissor``), and ``DeviceOverlayRenderer`` keeps that batching and records the batches where the GL renderer draws them: the frame's vertices go to one buffer, and one
render pass over the frame's colour target (its colour kept) draws each batch from its range with its texture, its blend (alpha, or additive for the focus glow) and its scissor
rectangle, which counts from the lower left as the GL box does.  ``shaders/slang/overlay.slang`` is the GL program: a glyph carries its coverage in alpha, artwork modulates in full colour.  The
font is the shader font's atlas read as a device texture (``DeviceFont``), the pictures of nine-slice skins come through the same ``PictureCache`` and are device textures, and a context with
no GL makes its renderer through ``OverlayRenderer.createFor``.  The pass gives the renderer the frame and the target (``DevicePass.overlay_frame``, ``overlay_target``) while it asks the context to draw
the overlay, after the bloom composite.  A renderer that fails to build leaves the frame without an overlay.

Parity with desktop GL (``tests/helpers/webgpu_layer_scenes.py``, 256 by 192): a HUD of read-outs, a meter and a text block over a lit world, the same over an empty one, and a panel of a label, a focused
button, a toggle and a slider over a modal scrim are within 2 of 255 (a mean of 0.02 to 0.4).  On the Radeon 8060S (1280 by 720, a HUD and a panel of 42 widgets, five alternating runs under the bench lock, median of
the run medians): 3.15 ms on GL and 3.09 ms on WebGPU, with 2.37 and 2.24 ms of processor time.  A ``Text`` node is drawn in the fonts of :ref:`webgpu-text`.

.. _webgpu-splats:

Gaussian splats
^^^^^^^^^^^^^^^

X3D's ``GaussianSplats`` are drawn by ``passes/device/splatdrawer.py`` with ``shaders/slang/splats.slang``, which follows ``gaussian_splat.vert`` and ``gaussian_splat.frag``.  The packed set
(``GaussianSplats.splats()``) is kept as two storage buffers of ``float4``, three texels of geometry and the harmonic coefficients a splat (half floats widened to 32 bits, as a GL
texel fetch widens them), made again when the node's ``generation`` moves and cut to what the device's ``storage_limit`` holds.  A draw is one instanced strip of four vertices, an instance
a splat, in a back-to-front order the node keeps for the view (``splatmath.DepthOrder``, sorted again when the camera has moved far enough), which the vertex stage reads as an instance
attribute: it projects the covariance with the Jacobian of the perspective or orthographic map to an ellipse at three deviations, evaluates the harmonics along the view direction, and the fragment
stage blends premultiplied colour (one, one-minus-source-alpha) with the Gaussian falloff, depth tested and not written.  A draw of a frame has an order buffer of its own, up to four for the views
that last used them and more for a frame that draws more views.  A node that casts shadows draws the cores of its splats (opacity of one half) in their own order into each shadow map, from the map's
view, at the map's size.  The splats are blended with the transparent shapes, farthest origin first.  Where bloom is on, a splat's colour is written as the linear light the composite displays as it (``ld_untoned``, the inverse of
the tone curve and of the sRGB encoding, as the GL vertex stage applies it).  A node whose ``pointerEvents`` is true is picked on its cores: a pick frame draws them (opacity of one half) into the id and depth
targets with the node's place in the table of paths as the id (``splat_pick_fragment``, ``NodeDraw.pick``), and the pick's depth buffer keeps the nearest.

Parity with desktop GL (``tests/helpers/webgpu_layer_scenes.py``, 96 by 96): seven scenes (a cloud, view-dependent colour, linear light, a transform, a box in front, an orthographic view, shadows on a floor)
are within 5 of 255, with a mean of 0.5 to 1.0 from the 8-bit rounding of each of the blends; three scenes in bloom (the default curve, the hill curve, linear light) are within 1, with a mean of 0.2, and the picks of a
cloud, of a cloud behind a box and of a cloud without pointer events match GL (``tests/unit/backends/webgpu/test_webgpu_splats.py``).  On the Radeon 8060S (1280 by 720, view-dependent colour, three alternating runs under the bench lock, median of the
run medians): 30,000 splats 7.01 ms on GL and 5.52 ms on WebGPU (four alternating pairs, medians), 200,000 splats 40.8 ms and 36.7 ms.

.. _webgpu-volumes:

Volume rendering
^^^^^^^^^^^^^^^^

``VolumeData``, ``SegmentedVolumeData`` and ``IsoSurfaceVolumeData`` with every render style (:ref:`x3d-volume-rendering`) are drawn by ``passes/device/volumedrawer.py`` with
``shaders/volume.wgsl``, which follows ``volume.vert`` and ``volume.frag``.  The styles are generated from the same ``volumestyles.Plan`` that makes the GLSL
(``passes/volumewgsl.py``: the block, the texture bindings and a function for each style, with the march and the lights hand-written in ``volume.wgsl``), so a plan
that GL draws is drawn here by the same equations, palettes and transfer tables.  The module of a plan is made once for each ``Plan.signature`` and compiled with the node's first draw.

* The box is drawn as its back faces with no depth test, and each fragment marches its ray as ``volume.frag`` does: the near and far points are unprojected with the GL
  projection, the window's rows are counted from the bottom for the per-pixel jitter, and the samples fall where GL's do.  The block is the plan's values packed as std140 packs them
  (an array of scalars is an array of ``vec4``), then the frame's display and fog, the count of lights and the lights as ``LightRecord.pack`` writes them.  A light whose ``global`` is false
  is left out of the volumes outside its group (``NodeFrame.scopes``).  Each texture the styles read is a 3D ``rgba8unorm`` texture made from the node's pixels and kept while they are its pixels, read through the sampler
  of its own node (a transfer table through a linear, clamped one).
* A ray stops at the first opaque surface, which it reads from the frame's own depth buffer.  The depth buffer is a ``depth24plus`` texture, which cannot be copied, and a pass cannot sample the depth it writes, so a
  volume is drawn in a pass that holds the depth read-only (``Frame.render_pass(depth_read_only=True)``, ``DepthOps.read_only``): the buffer is both the pass's depth attachment and a bound ``texture_depth_2d``, and nothing is copied.
  A draw with ``NodeDraw.reads_depth`` makes ``plan_steps`` start a step of its own (``sampled``), so a frame with volumes has one more render pass for each run of volumes between the other transparent draws, and a frame
  without them none.  In the drawings of a generated texture and a mirror the pass holds no depth to read and the volume is drawn without the opaque geometry's depth.
* A volume is blended (straight alpha) with the transparent shapes, farthest origin first, and fogged by the scene's Fog alone: where the scene binds none the volume is not hazed, as on GL (the engine's aerial haze fogs the layers that GL fogs by it).  Where bloom is on its colour is written as the linear light the composite displays as it (``ld_untoned``).  A volume casts and receives no shadow.
* A pick reaches the first sample where the volume is half opaque, as on GL: a ``NodeDraw.pick`` draws the march into the id and depth targets with the volume's place in the table of paths as its id and the hit's window depth
  as the pixel's depth (``volume_pick_fragment``), the ray stopping at the opaque depth the colour pass holds, and a ray that never reaches half passes through.  A volume whose ``pickable`` is false is not drawn into the targets.
* The layer nodes of a scene are drawn in each part of a layer stack and in each drawing of a generated texture (``PartState.restrict`` keeps them), a ``RenderedTexture``'s own ``scene`` among them.

Parity with desktop GL (``tests/helpers/webgpu_volume_scenes.py``, 96 by 96 on llvmpipe and lavapipe): 51 scenes (the three nodes and the ten styles in each arrangement the plan has: a transfer function of 1, 2 and 3 dimensions, boundary, edge and silhouette
enhancement, cartoons of 1 to 4 steps with and without normals, tone mapping, shading by a directional, point and spot light and a scoped light, composed and blended styles with each weight function, maximum, minimum, mean and local maximum projections, segments with one off, isosurfaces
of one, several and a stepped set of values, with gradients and with no style; and an opaque box in front of, around and behind a volume, a camera inside, a plane, a moved and turned volume, two volumes, a volume among blended shapes, fog, an orthographic and a tilted view, 4 voxels a side,
a volume 2 km from the camera, a volume in a rendered texture and bloom) are within 2 of 255 with a mean under 0.45, except the bloom of a tone-mapped volume, whose halo is within 4 on 2% of the picture because the composite inverts a steep part of the tone curve.  The picks of eight scenes (25 points each) answer the same node and a depth within 1e-4.
On the Radeon 8060S (1280 by 720, a ball of 128 voxels a side in a box 4 across about 6 from the camera, three alternating runs under the bench lock, median of the run medians): the default style 1.47 ms on GL and 1.04 ms on WebGPU,
``ToneMappedVolumeStyle`` 1.86 and 1.17 ms, ``ShadedVolumeStyle`` 1.62 and 1.17 ms, an isosurface 1.27 and 1.07 ms, a maximum projection 2.42 and 1.36 ms.  The GL figures include the copy of the depth buffer.

.. _webgpu-text:

Text
^^^^

A ``Text`` node chooses its font as a core-profile GL pass does (``FontProvider.getProviderFont`` with a shader-mode flag), so the formats a context draws are the same on both
APIs: ``texture`` (the default), ``solid`` and ``bitmap``.  An ``outline`` or ``polygon`` format has no provider that a core-profile pass can run, and the text is drawn in the
``texture`` font on both.  ``DeviceShapes.text_draws`` draws each:

* ``texture``: Pillow draws each line into an atlas of lines (``textpages.TextPages``), and each line is a quad over its ink, coloured and lit by the shape's material.
* ``solid``: the font's glyph triangles (``ToolsSolidFont.placed_vertices``: rows of a normal and a position, each glyph placed by the layout's line offset and the advances before it, as
  ``renderShader`` places them) are one lit mesh (``textpages.solid_arrays``), kept while the string, the layout and the font's geometry are the same.  It is drawn with the shape's material,
  back faces culled (the winding follows a mirroring transform), blended in order with the other transparent shapes.  ``FontStyle3D``'s ``thickness``, ``renderFront``, ``renderBack`` and
  ``renderSides`` are the font's, read when a character's geometry is first built, so a style that changes afterwards reaches the characters not yet drawn.  A ``ScreenFontStyle`` text is
  placed in pixels facing the screen.
* ``bitmap``: white glyph quads of the shader font's atlas in pixels of the part's viewport, from the pixel the node's origin projects to (``textpages.anchor_of``), upright at the atlas's own
  size, with no depth test, blended in order with the transparent shapes (``textpages.BitmapText``).  A node behind the eye draws nothing.  The overlay's program and vertex layout are used.

Parity with desktop GL (``tests/helpers/webgpu_layer_scenes.py``, 192 by 128): nine scenes (solid text, extruded and turned, in two lines, in a mirrored group, in the screen style; bitmap text, behind a box, of a larger size; an outline font)
match: the solid and outline scenes within 1 of 255 (a mean under 0.02) and the bitmap scenes identical but for the box edge.

.. _webgpu-view-chrome:

The furniture of several views
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

A window of several views (``MultiViewContext.startViews``) puts its furniture on the overlay stack: each view's name, axes and expand button and the splitters between them
(``ui/viewchrome.py``).  The overlay draws on WebGPU (:ref:`webgpu-overlay`), so a window's furniture is drawn as any panel is; the scene of four views with its furniture matches GL within 1 of 255.  The grid of
a view (``ViewStyle.grid`` with a ``Grid`` node in the scene, ``multiview/grid.py``) is the scene's: ``passes/device/griddrawer.py`` draws the node's own lines (``Grid.linesFor`` and ``vertices``, ruled to the view of each part,
``NodeFrame.view``) as one list of lines under the part's camera, depth tested, with ``shaders/slang/grid.slang`` fogging each colour by the scene's Fog (none where the scene binds none) and displaying it as the GL line program does.  A
window of one view draws no grid, as on GL.  Four scenes (the furniture alone, a grid by each view's scale, a pinned grid in its own colours, a grid in fog; 256 by 256) match GL within 2 of 255
except along a grid line that lies on a view's lower edge, which Vulkan puts on the view's last row and GL's diamond-exit rule leaves out (42 pixels).

.. _webgpu-temporal:

Temporal anti-aliasing and upscaling
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``quality.temporalAA`` of ``taa`` or ``taau`` with ``quality.renderScale`` (:ref:`temporal-aa`) is drawn by
:mod:`OpenGLContext.passes.device.temporalresolve`. The frame plan, the Halton jitter and the settings of the resolve
(the colour box's width, the Gaussian's deviation of 0.24 window pixels and the history length) are the GL
resolve's; the resolve is ``shaders/slang/taa_resolve.slang``, a draw, and on a device that runs SPIR-V ``shaders/slang/taa_compute.slang``,
which also writes the bloom's bright pass (:ref:`vulkan-post-passes`).

* The frame is drawn into an RGBA16F target and a depth target of ``quality.renderScale`` times the window's size.
  The jitter is on the clip matrix of the ``Frame`` block and of the layer nodes' ``NodeFrame``; shadow fitting,
  mirror views, zone captures and picks read the camera's own projection.
* The resolve writes an RGBA16F history texture of the window's size, whose alpha is the weight the colour has accumulated
  at upscale. The bloom composite reads it, tone-maps it and writes the window's colour target; the overlay
  is drawn after, at the window's size. Where ``bloom`` is off the composite adds no glow.
* The history is moved by the camera, and a shape that moves of its own accord is moved by its own motion (:ref:`webgpu-motion`).
* Material maps (base colour, metallic-roughness, normal, occlusion, emissive, light and the extension maps) are
  sampled with ``textureSampleBias`` at ``log2(renderScale) + textureLodBias``, the value in the ``Frame`` block's
  ``target_size.z``. A WebGPU sampler has no bias of its own. Maps of texture layers and the environment probe are sampled as before.
* A frame is resolved where the window is one view. A window of several views or of layers, a frame that has pointer events
  (the pick pass reads the window's texels from the frame's blocks), a capture's drawing, and a device that cannot read
  a depth texel by texel (wgpu's OpenGL backend) are drawn as the option being off would draw them, and the pass logs why once.
  The history survives a frame drawn without it.
* Layer nodes read ``NodeFrame.size`` as the target's size, so their pixel measures (particle sizes, splat sizes) are in scene
  pixels at ``quality.renderScale`` below 1. A shape's point size is placed against the window's size and keeps its pixels.
* ``quality.adapt='resolution'`` moves the scale as it does on GL (:ref:`temporal-upscaling`). Where the adapter has timestamp queries the pass stamps the start of
  the colour passes and the end of the resolve (the screen-space passes are among them) and gives the controller each reading, a frame or two
  late, with the scale its frame was drawn at. An adapter with none leaves the scale at ``quality.renderScale`` and the pass logs it once.
* ``context.framesToConverge()`` and settled captures work as on GL.

Tests: ``tests/unit/backends/webgpu/test_webgpu_resolve.py`` (the resolve on a device, against a supersampled edge) and
``tests/unit/backends/webgpu/test_webgpu_temporal_frame.py`` (a context frame, and the bounds of ``test_taau_quality.py``).


.. _webgpu-motion:

Motion of shapes
^^^^^^^^^^^^^^^^

A shape that moves on its own needs its own motion in the resolve: where its surface point projected in the frame before, less where it
projects now. The G-buffer has no room for it (a seventh attachment takes 36 bytes a sample, over the 32 a device guarantees), so
:mod:`OpenGLContext.passes.device.motionbuffers` draws it in a pass of its own, after the colour passes, in every frame the resolve runs
(``taa`` or ``taau``), with or without the G-buffer options.

* :class:`~OpenGLContext.passes.device.motionbuffers.ShapeHistory` keeps each shape's world transform and pose from one resolved frame to the next, by a
  token on the shape's path, with the camera's model-view and unjittered projection of the frame before. A shape whose transform or pose changed
  has moved; one that did not is carried by the camera, which the resolve's own reprojection follows. A skinned mesh's pose is its
  ``skin_version``, and a pose a compute pass writes (a ``Crowd`` posed on the GPU) is new in every frame.
* The pass draws the opaque lit draws that moved into an RGBA16F texture of the scene's size, cleared to zero. The pipelines are the lit pipelines
  with the vertex entries ``vertex_motion*`` and the fragment entries ``fragment_motion`` and ``fragment_instanced_motion`` of ``shaders/slang/pbr_lit.slang``,
  with the depth the colour passes left held read-only and tested for equality, and ``GBUFFER_ONLY`` skipping the lights. The vertex entry places
  the vertex's own position by the matrices of the frame before and writes the clip position that gives in ``previous``; the fragment writes the
  difference from where the vertex is now in normalised device coordinates in red and green and 1 in alpha. The frame group of the pass holds three
  storage buffers beside the frame block (:class:`~OpenGLContext.passes.device.motionbuffers.MotionBuffers`):

  - ``motion_table``, this frame's unjittered projection, the frame before's, and the model-view each draw of one shape had; that draw's first
    instance is its place in the table.
  - ``previous_palette``, a copy of the joint palette as the frame before left it, made at the end of each resolved frame. A skinned draw's vertex
    is posed by the palette of the frame before and placed by the model-view of the frame before, so a figure whose pose changes on a transform
    that stands still has motion. Where the palette's ranges were given out or back, or its buffer made again, since the copy, the figures
    show the motion of their transform alone for that frame.
  - ``instance_before``, the model-view each instance of an instanced draw had, in the order of the instances' records.
* A draw of one shape is drawn alone. An instanced draw (a crowd, a shape of placements, shapes that draw alike) is drawn whole in the frame any
  shape it stands for moved, from the records of the colour pass: an instance that did not move has the motion of the camera, which is what the
  resolve finds without the pass. A placement of an ``InstancedShape`` is placed within the node's model-view of the frame before, so a placement that
  moves within the node is not followed.
* ``shaders/slang/taa_resolve.slang`` reads the texture at the nearest depth of each pixel's 3 by 3 neighbourhood. Where its alpha is 1 the history is found
  by that motion, as the GL resolve finds it by the G-buffer's; elsewhere by the camera's.
* A mesh drawn in the ``wireframe`` or ``point`` shading (:ref:`webgpu-skinning`) is drawn in the pass as one instance: ``vertex_motion_wire_lines`` and
  ``vertex_motion_wire_points`` take the triangle from the vertex index (six vertices a triangle for the edges, three for the corners) and the
  draw's place in ``motion_table`` from the instance index, since the colour pass's instance index is the triangle. A skinned mesh in those
  shadings is posed by the palette of the frame before (``vertex_motion_wire_skinned_lines`` and ``vertex_motion_wire_skinned_points``). The
  vertex stages of such a draw bind 8 storage buffers, the 8 per stage (``max-storage-buffers-per-shader-stage``) the specification requires of every device.
* An octahedral impostor, water, glass and blended draws are moved by the camera.
* A frame in which nothing moved draws no pass. The first frame, a frame after the option was off and a shape new to the scene have nothing to compare with.

On the ball of ``test_motion_frame.py`` moved 0.4 m the motion at its centre is 0.0406 against the projected shift 0.0408, and a ball moved half a
metre a frame resolves to a mean difference of 0.44 levels from the unresolved frame with the motion and 0.77 without (GL: 0.46 and 0.70). Eight spheres in
one instanced group moved 0.12 m a frame for 14 frames resolve to a mean error of 2.84 grey levels against a 2x supersampled reference, from 6.09 with the
camera's motion alone; the same spheres drawn one at a time give 2.84 (GL: 2.75 and 6.04). A crowd whose pose a compute pass writes has the motion of the
same crowd the processor poses, to 0.002.
A ball drawn as ``wireframe`` and moved half a metre a frame for 12 frames resolves to a mean difference of 0.33 levels from the unresolved frame
with the motion and 0.85 without. A skinned bar as lines or points has motion over the bent part and 1e-4 or less at the held foot.
Tests: ``tests/unit/backends/webgpu/test_webgpu_motion_frame.py`` and ``tests/unit/backends/webgpu/test_webgpu_motion.py``.


.. _webgpu-screen-space:

Ambient occlusion and screen-space reflections
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``occlusion.method``, ``reflections.method='screen'`` and ``gi.method='screen'`` (:ref:`ambient-occlusion`, :ref:`screen-space-reflections`, :ref:`screen-space-gi`) run on a
device that reads a depth texture texel by texel and renders to RG16F, RGBA8 and RGBA16F (reflections also need R32F).
A frame that applies one is drawn as linear HDR into an RGBA16F target, as ``bloom`` and ``quality.temporalAA`` draw it, and the
corrections are recorded after the colour passes and before the temporal resolve or the bloom composite.

The G-buffer pass
    A colour pass is the pass of every pipeline of a frame (terrain, vegetation, particles, text, lines), and a pipeline's
    targets must match its pass, so the lit pass keeps its one colour target. :mod:`OpenGLContext.passes.device.gbuffertargets`
    describes a second pass that draws the frame's opaque lit draws again (instanced groups and crowds included), and the opaque draws of
    the layers that write it (terrain, vegetation meshes and clumps), into six attachments, with the depth the colour passes left held
    read-only and tested for equality. The lit draws' pipelines are the lit pipelines with the fragment entries ``fragment_gbuffer`` and ``fragment_instanced_gbuffer`` of ``shaders/slang/pbr_lit.slang``;
    the vertex stage is the lit pass's, with an invariant position so the depths match. The pipeline constant ``GBUFFER_ONLY``
    skips the loop over the lights, so the pass reads the material and the environment and takes no shadow samples.

    ======  =========  ====================================================================
    index   format     holds
    ======  =========  ====================================================================
    0       RGBA8      the diffuse colour: the base colour less the metal share
    1       RG16F      the view-space shading normal, octahedral (``shaders/slang/_octahedral.slang``)
    2       RGBA8      roughness, metallic, surface class / 255 (1 opaque, 5 planar reflector), base colour luminance
    3       RGBA16F    the image-based diffuse light the surface reflects, before occlusion
    4       RGBA16F    the image-based specular light it reflects, before occlusion, and in alpha the luminance of the environment's irradiance on the surface
    5       RGBA8      what the specular lobe multiplies the radiance arriving along the reflection by
    ======  =========  ====================================================================

    The attachments take 32 bytes a sample, the 32 a device guarantees. They are the GL G-buffer's without the motion: a seventh
    attachment would take the sample over the guarantee, so the shapes' own motion is drawn by a pass of its own (:ref:`webgpu-motion`). A pixel no opaque lit draw owns,
    because nothing drew it, glass or a draw with a renderer of its own is nearer, or the fragment is unlit or a document's
    Phong material, is zero: surface class 0, which the passes leave as it was. The textures are the size of the scene
    target, the window's or ``quality.renderScale`` of it, and ``DeviceScreen.gbuffer_textures`` answers them for a frame that wrote them.

Ambient occlusion
    :mod:`OpenGLContext.passes.device.screenocclusion` records two draws, ``shaders/slang/gtao.slang`` at half size and
    ``shaders/slang/ao_apply.slang`` at the scene's size. They are ``gtao.frag`` and ``ao_apply.frag`` with the pixels counted from the
    bottom, as the GL passes count them, so each texel is the pixel the GL pass computes: on the floor and wall of
    ``test_ambient_occlusion.py`` the half-size result differs from the GL pass's by at most 0.0005 and the corrected colour by 0.
    The projection is the one the frame was drawn with, the jittered one under ``quality.temporalAA``.

Reflections
    :mod:`OpenGLContext.passes.device.screenreflections` builds the nearest-depth pyramid (``shaders/slang/hiz.slang``, a draw a level over an
    R32F texture with a mip chain from half the depth's size, rows from the bottom), traces one ray a pixel at half size
    (``ssr_trace.slang``), filters and blends the rays at their size (``ssr_resolve.slang``) and corrects the colour (``ssr_apply.slang``,
    two targets: the colour and the specular light left uncovered, which the occlusion correction then scales). A hit is checked against
    the pyramid of the frame before, which the pass keeps beside this frame's. The finished frame's colour is copied to
    :class:`~OpenGLContext.passes.device.colorhistory.ColorHistory` after the resolve, for the rays of the next frame. The first
    frame, a frame after a resize and a frame after the option was off trace nothing.

Reflections, bounce light and occlusion together
    A frame with ``reflections.method='screen'`` and ``occlusion.method`` on applies both in one draw,
    ``shaders/slang/screen_apply.slang`` (:mod:`OpenGLContext.passes.device.screencorrections`), which weighs the four half-size texels nearest
    a pixel by how alike their surface is once for the two signals. Where the frame has bounce light too, screen-space or ray traced,
    ``screen_apply_bounced.slang`` applies it between them in the same draw. The colour each leaves and the image-based light it leaves
    uncovered pass to the next as values. The picture is the one the draws make apart, to the rounding of the half-float textures between
    them (``tests/unit/backends/webgpu/test_webgpu_screen_apply.py``), and the frame has none of those textures: three of the frame's size for the bounce
    light. ``screencorrections.FUSE`` set false gives each option a draw of its own, as a frame with only some of them has.

Bounce light
    :mod:`OpenGLContext.passes.device.screenbounce` gathers the light of what is on screen: ``ssgi_trace.slang`` searches two slices through each
    pixel at half size and lends each surface it sees the colour it had a frame ago (the same history the reflections read),
    ``ssgi_resolve.slang`` filters and blends the estimates, and ``ssgi_apply.slang`` replaces the covered share of the image-based
    diffuse light by the seen colour times the diffuse colour attachment, leaving the rest for the occlusion correction to scale.
    The order is reflections, bounce light, occlusion.

* A window of several views or of layers and a capture's drawing are drawn without the options, and the pass logs once for the
  windows. A frame with pointer events keeps them.
* Terrain (``SplatTerrain`` and the ground patches of a streamed world) and the vegetation meshes and clumps write the G-buffer
  through the ``*_gbuffer`` fragment entries of ``shaders/slang/terrain.slang`` and ``vegetation.slang``, which share
  ``_layer_gbuffer.slang`` with the arithmetic of the GL layers' ``_layer_gbuffer_inc.glsl``: class 1, the eye-space
  normal, roughness 0.9, no metal, the ambient light they were lit with times the frame's exposure, and no specular light.
  Their vertex positions are invariant (``// invariant: position``), so the depth the pass tests for equality is the colour pass's. Particles, splats,
  volumes, text, vegetation cards, the other draws with renderers of their own, glass and the draws of the blended passes write
  no G-buffer: they are neither occluded nor reflecting.
* An option the device cannot apply says why once and is drawn as off. Where reflections cannot run and occlusion can, occlusion runs.
* The G-buffer pass walks the opaque lit draws a second time. Occlusion then records 2 full-screen draws, bounce light 3, and
  reflections one draw a level of the pyramid and 3 more (trace, resolve, correction); the frame before is one texture copy.
  Where the shadows are traced (:ref:`vulkan-ray-shadows`) the lit pass writes the G-buffer as it shades, in its own render pass
  with the frame's colour and the six attachments (``fragment_lit_gbuffer``), and the draws are walked once for it and once, for their depth,
  ahead of it.

Tests: ``tests/unit/backends/webgpu/test_webgpu_gbuffer.py`` (the sphere of ``test_gbuffer.py``, instanced and skinned draws, a planar reflector, document materials),
``tests/unit/passes/test_layer_gbuffer.py`` (the meadow's terrain and plants in the G-buffer, and the darkening occlusion makes of it against the GL pass's),
``tests/unit/backends/webgpu/test_webgpu_ambient_occlusion.py`` and ``tests/unit/backends/webgpu/test_webgpu_screen_space_reflections.py`` (the synthetic
frames of the GL tests, and the pyramid at odd sizes), ``tests/unit/passes/test_ambient_occlusion_frame.py``,
``tests/unit/passes/test_screen_space_reflections_frame.py`` and ``tests/unit/passes/test_screen_space_gi_frame.py`` (context frames on GL, WebGPU and Vulkan),
``tests/unit/backends/webgpu/test_webgpu_dynamic_resolution.py`` and ``tests/unit/backends/webgpu/test_webgpu_lighting_options.py``.


.. _webgpu-gaps:

What GL draws that WebGPU does not
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The lit programs of GL (``pbr.frag``, ``pbr.vert``) are drawn by ``pbr_lit.slang`` in full: skinning, ``FogCoordinate``, ``LocalFog``, ``ClipPlane``,
``LightGrid``, planar reflections, water, impostors, levels of detail and the material extensions (:ref:`webgpu-skinning`, :ref:`webgpu-local-state`,
:ref:`webgpu-mirrors`, :ref:`webgpu-water`, :ref:`webgpu-lod`).  What a WebGPU frame leaves out, and why:

* Layers that make GL objects of their own draw through programs, buffers
  and instancing of their own, so a draw of one is a renderer of its own in WGSL and not a change to the lit shader (:ref:`webgpu-nodes`).  Terrain,
  vegetation, particles, Gaussian splats, volumes and a view's grid have one (:ref:`webgpu-terrain`, :ref:`webgpu-vegetation`, :ref:`webgpu-particles`, :ref:`webgpu-splats`,
  :ref:`webgpu-volumes`, :ref:`webgpu-view-chrome`).  The pass draws the shapes whose geometry answers ``meshArrays()``, lines, points and text in the formats of :ref:`webgpu-text`, the layers that have a
  renderer, and skips the rest.
* The path through a real GLFW window and wgpu's surface has run on Linux with Wayland and a Radeon (``oglc-view --api webgpu``, 40 frames at 3839 by 2160 with a capture). What has not run is
  anything beyond that: other platforms, X11, resizing and minimising by hand, a scaled display and input events (:ref:`webgpu-window`).


.. _webgpu-document-lighting:

Document lighting and shading
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A scene read from a VRML97 or X3D document is lit by X3D's rules, as on GL
(``lighting``, :mod:`OpenGLContext.lighting`); a scene built in code is lit by the engine's.
``pbr_lit.slang`` reads the draw's flag bits (``materialflags.PHONG_BIT``, ``DISPLAYED_BIT``,
``BAKED_LIGHT_BIT``) from its ``Mapping`` block and does what ``pbr.frag`` does for each.

* A document's ``Material`` is drawn by X3D's equation (19775-1, 17.2.2.5) on the colour values as
  given: the emissive colour plus, for each light, ``shadow * attenuation * (ambient + diffuse + specular)``.
  The ambient term is the light's ``ambientIntensity`` times its colour times the Material's
  ``ambientIntensity`` and diffuse colour, the specular term has no ``N.L`` condition, and the exponent
  is ``128 * shininess`` (1 where ``shininess`` is 0).  The attenuation is ``1 / max(c0 + c1 d + c2 d^2, 1)``
  and 0 past a light's ``radius``; a spot's cone is a ramp linear in the cosine from the cut-off angle to the
  beam width.  The occlusion map scales the sum of the lights, the ambient, shininess and specular
  maps are on the channels the GL pass gives them (the light map, the alpha of the metallic-roughness map and
  the specular colour map), and the headlight is on unless a ``NavigationInfo`` turns it off.  A scene with no
  appearance is unlit white.  Texture projectors, ``MultiTexture`` and cube and 3D textures are :ref:`webgpu-texture-layers`.
* The colours X3D gives as displayed (a ``Material``, an unlit appearance, lines, points and backgrounds) take
  the context's exposure and tone curve, and are lit in linear light only where ``colorSpace`` is ``linear``.
* ``shading`` (:mod:`OpenGLContext.passes.shading`): ``phong`` multiplies the diffuse colour by the texture;
  ``gouraud``, which ``auto`` chooses for a document, lights the Material without its textures and multiplies
  the result by the main texture; ``flat`` lights each face with the normal worked out from the derivatives
  of its eye-space position, which is the vertex normal's replacement for every material.
* ``point`` and ``wireframe`` draw each triangle's three corners or three edges: a vertex shader reads the
  mesh from storage buffers, one instance for each triangle, and a triangle the draw's culling would drop
  (the winding of its corners as the eye sees them against the geometry's ``solid`` and ``ccw``) is put beyond
  the far plane.  The edges are shaded as the filled triangles are, lit and fogged, one pixel wide.  GL rasterises
  a line by the diamond-exit rule and Vulkan as a rectangle, so a diagonal edge lights different pixels: the
  pictures agree to within a pixel (``tests/unit/backends/webgpu/test_webgpu_parity.py`` compares coverage), and points
  are the same pixels.  These draws are not instanced and read no tangents; a shadow map and a pick still
  draw the triangles.
* A light whose ``global`` is false (X3D's default for a ``DirectionalLight``) lights only the descendants of
  its parent group (:mod:`OpenGLContext.passes.lightscope`): each draw carries a bit for each light it is
  outside, in the last vector of its ``Object`` block, and the shader skips those lights.
* ``TwoSidedMaterial``, and an appearance's back material, on a geometry that is not ``solid``: the front
  faces are drawn with the material and the back faces with the back material, each draw culling the other.
* ``FillProperties``: ``filled`` false draws only the hatch, and a hatch style 1 to 6 colours the pixels of
  its lines, spaced 8 pixels, in the window's coordinates counted from the bottom row as GL counts them.
* Vertex colours that are baked light (``bakedLight``) are added to the surface as emission, and their alpha
  scales the ambient light and the environment reflection.

.. _webgpu-texture-layers:

Texture layers, texture projectors and specular-glossiness
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A ``MultiTexture``, a cube map or a 3D texture in an appearance's ``texture`` field is drawn as the stage chain
of ``texturelayers.texture_layers``, with the arithmetic of ``_layers_inc.glsl`` (``texture_layered`` in
``pbr_lit.slang``).  The chain starts from the diffuse colour (the base colour of a ``PhysicalMaterial``, the
emissive colour of an ``UnlitMaterial``, the vertex colour where the geometry has one) and ends as the surface's
diffuse colour, in a ``PhysicalMaterial`` and, as GL has it, in a document's Material: ``phong`` shading multiplies the
chain into the diffuse colour and ``gouraud`` shading puts the lit colour through it.

* All 20 modes, a different one for the colour and the alpha (``"MODULATE,REPLACE"``), the sources ``DIFFUSE``,
  ``SPECULAR`` and ``FACTOR`` (the MultiTexture's ``color`` and ``alpha``) and the functions ``COMPLEMENT`` and
  ``ALPHA_REPLICATE`` are GL's.  The textures and ``FACTOR`` are decoded from sRGB where the frame is lit in linear light.
* Each layer reads the coordinate set of its position in a ``MultiTextureCoordinate`` (TEXCOORD_0 or TEXCOORD_1) through
  the entry of a ``MultiTextureTransform`` at its position, or a ``TextureCoordinateGenerator``, which makes the
  coordinates per fragment in any of its 11 modes (``texgen.MODES``).  A generator that is the geometry's first
  coordinate set, with or without a MultiTexture, makes it per vertex.  A 3D texture reads the geometry's
  ``TextureCoordinate3D`` or ``4D``, a generator, or its position across the geometry's bounds.  A cube map layer shows
  the world-space reflection of the view.
* At most 4 layers are combined, one cube map and one 3D texture among them, as on GL; the others are reported once and left out.
  A layer whose texture has no pixels yet is left out until it has.
* A 2D layer is read through its own texture's filters, edge rules and mip levels.  A cube map has a mip chain of each face and is
  read through its node's sampler; WebGPU filters across the edges of a cube's faces, which GL does not, and where a
  reflection is exactly as near to two faces the two APIs choose differently (the pixels on the diagonal of a sphere
  seen straight on).  A 3D texture is read from its first level; GL minifies one through a mip chain.  The
  noise generators hash with ``sin``, so a shader compiler that rounds it differently moves the noise.

The chain is 496 bytes at the end of the draw's ``Mapping`` block: a draw with a chain is never part of an instanced group.  Its
textures are bindings 20 to 29 of group 1: a 2D texture and sampler for each of the four places in the chain, a cube array and a 3D
texture.  The lit pipelines read more than the 16 textures a WebGPU stage is guaranteed, so the device asks
for 24 textures where its adapter offers them (``device.STAGE_TEXTURES``); their 13 samplers fit the 16 it is guaranteed.  An adapter that
offers 16, which wgpu's OpenGL backend does, draws a surface with a chain as its material alone (:ref:`webgpu-backends`).

A ``TextureProjector`` or ``TextureProjectorParallel`` that is ``on`` casts its picture as ``_projectors_inc.glsl`` does:
``projectorpass.cast_projectors`` chooses up to 4, each picture is stretched to 512 by 512 texels with a bilinear
read at the texel centres (``framescene.blit_linear``, what ``glBlitFramebuffer`` does) into a layer of one array, and
the projectors' matrices, colours and places are the end of the ``Frame`` block.  A projector multiplies the diffuse
colour on the faces turned toward it, the Phong diffuse colour of a document and the emissive colour of an unlit surface; its
scope is a light's and its bit of the scope mask is 16 and up.  It sends its picture's proportions as ``aspectRatio``.  A picture that
is a ``MovieTexture`` or a texture with no pixels casts nothing.

A ``SpecularGlossinessMaterial`` is drawn by the flag the GL block carries (512): the roughness is 1 less the glossiness
scaled by the alpha of the specular-glossiness map, there is no metal, and the specular colour, scaled by the map's colour, is the
reflectance at normal incidence in place of the index of refraction's.  Its diffuse, emissive, occlusion and normal maps are the
core channels.

The scenes of ``tests/helpers/scenes/`` (``MULTITEXTURE_SCENES``, ``PROJECTOR_SCENES``,
``SPECULAR_GLOSSINESS_SCENES``) match desktop GL to 1 of 255 in every channel.

.. _webgpu-backgrounds:

Backgrounds
~~~~~~~~~~~

The bound Background is drawn first, at the far plane around the camera, so the
camera's position does not move it.  Each kind draws what the GL pass draws:

* ``Background``, ``TextureBackground`` and ``SphereBackground``: the sky and ground
  colours as a gradient sphere, blended at ``1 - transparency``.  A transparency
  above 0 clears the target to transparent black first, and a transparency of 1
  draws no gradient.  The colours are the displayed colours a document gives, as
  for lines and points.
* ``Background`` and ``TextureBackground`` with images, and ``CubeBackground``: a
  quad for each side that has an image, drawn over the gradient with the image's own
  alpha.  A side is read as X3D turns it, or as a GL cube map face where
  ``faceLayout`` is ``CUBEMAP``; its image has mip levels and clamps at its edges.  A
  side with no image yet shows the sky, and is drawn once its image loads.  The
  images are read as ``rgba8unorm`` texels, a PixelTexture's included.
* ``HDRBackground``: the equirectangular panorama on a cube about the viewer, read
  by longitude and latitude (the ``dirToEquirect`` of the GL pass) from a
  half-float texture, so a value above 1 is kept up to 65504.  The node's
  ``exposure``, the context's ``gltf_exposure`` and the frame's exposure scale it, and
  the tone curve and sRGB encoding follow unless bloom is on, as for lit surfaces.
  The panorama also registers as the image-based light's environment, on WebGPU
  as on GL, where ``ibl`` is ``full`` (:ref:`webgpu-environment-probe`).

Several bound backgrounds follow X3D's binding: the one on top of the stack is
drawn.

.. _webgpu-environment-probe:

Environment probe
~~~~~~~~~~~~~~~~~

``ibl='full'`` (and ``auto`` on a hardware adapter, where GL chooses the same) lights a
surface from a probe built on the device with render passes, as ``IBLProbe`` builds it
for GL.  ``shaders/slang/ibl.slang`` holds the passes, ``passes/device/environmentprobe.py`` the choice of
environment and the build, and ``pbr_lit.slang`` reads the result as ``pbr.frag``'s
``iblMode`` 2 does.  The probe is three textures of half floats:

* the irradiance map, a cube of 32 texels a side: the cosine-weighted hemisphere
  about each direction (steps of 0.025 radian), which is the irradiance over pi and
  multiplies the albedo directly.  Each step reads the environment cube at a mip level the bake computes (``cube_quad_level`` of
  ``_cubes.slang``): the level an AMD GPU takes for a cube read of its own, from the pixel's 2x2 quad.  On a software rasteriser the
  bake takes the finest level the specifications allow (``cube_level``), which is the level of llvmpipe's GL, by the pipeline
  constant ``FINEST_LEVELS``;
* the specular map, a cube of 128 texels a side with 5 mip levels: level ``j`` is the
  environment filtered by the GGX lobe of roughness ``j / 4`` (128 importance samples,
  each read from the mip level of the environment cube its solid angle asks for),
  and a surface of roughness ``r`` reads level ``4 r`` between levels;
* the BRDF table, 256 texels a side: the split-sum scale in red and bias in green at
  (cosine of the view angle, roughness), and in blue the sheen lobe's directional albedo
  at (cosine, sheen roughness), 512 uniform samples of the Charlie lobe times the cosine.

The environment is the first of these that exists:

#. The scene's image-based light: its first ``ImageBasedLight``, else the first
   ``EnvironmentLight`` that has one.  The irradiance is the light's nine coefficients
   evaluated into the six faces.  A light whose images are convolved already is read at
   the mip level of its chain that each of the probe's roughness levels falls on, turned
   by its ``rotation`` and scaled by its ``intensity``; a light of one image (an
   ``EnvironmentLight``'s ``specularTexture``) is filtered for each roughness.  A light
   with no images, or fewer than nine coefficients, is not an environment.  An
   ``EnvironmentLight`` whose ``specularTexture`` is a ``GeneratedCubeMapTexture`` has the cube as drawn
   (:ref:`webgpu-generated`).  An ``EnvironmentLight`` 
   whose ``global`` is false lights only the descendants of its parent group: a draw outside
   it is lit as with ``ibl`` off, by the flat ambient fill, through a flag in the draw's block
   (``Object.scope.z``), as GL does with the ``lightsOff`` bit ``ENVIRONMENT_SCOPE_BIT``.  A scene with an
   ``ImageBasedLight`` has no scope; the light lights all of it.
#. The registered panorama: the bound background's (an ``HDRBackground``'s image, or in a
   scene lit by X3D's rules a ``Background``'s sky and ground colours), or ``OPENGLCONTEXT_ENV_HDR``.
   It is projected onto the 128 texel faces of an environment cube, with the mip chain
   of the panorama read trilinearly and the chain of the cube made by 2 by 2 box
   averages.  The panorama's own chain (half floats, box averages down to one texel) and its mean
   radiance are made on the processor once for the array: ``HDRBackground.prepare(image)`` makes
   them on the calling thread, so a loader or worker thread can have them made before the frame
   that installs the panorama, and the build finds them made.  Where none were made ahead, the
   build makes them, which for a 2048 by 1024 panorama is about 75 ms.
#. A face set, ``OPENGLCONTEXT_ENV_CUBEMAP``: the six faces ``<prefix>RT``, ``LF``,
   ``UP``, ``DN``, ``FR`` and ``BK`` as 128 texel cubes decoded from sRGB.
#. The built-in studio: the gradient and soft panels of ``ibl_env.frag``.

A ``CubeBackground`` is drawn but does not light the scene, on either API.  A probe of
the studio is scaled by ``iblStudioFill`` for a non-metal in a scene with lights, and a
document's own lighting turns the studio off and keeps any other environment.  A radiance
is clamped to 50 for each sample of a convolution, so a panorama's sun that is infinite
does not give a black probe.  The probe is built on the first frame that asks for it, in
one submission of 85 passes, and again when the light or its fields, the registered
panorama or the face set changes.  A panorama that replaces the one a probe was made from is
drawn 8 passes a frame (``PROBE_STEP_PASSES``, about 4 ms of recording) by
``environmentprobe.ProbeBuild``, and the previous probe lights the frames until the last pass is
submitted; every other change is drawn in the frame that finds it.  A build that fails is logged once and the frame is lit
by the analytic sky.  With ``ibl`` ``auto`` on an adapter that would choose ``full``, the mode drops to
``analytic`` while the median frame rate of the last frames stays under 45 for 30 frames and climbs back
after 45 frames over 75 and a cooldown of 60 frames (:class:`OpenGLContext.passes.ibl.IBLController`, which the GL pass
uses); a named mode, and every frame of a capture (``renderingForCapture``), are drawn as they are.  A
zone's own probe is the zone's (:ref:`webgpu-zones`).

A draw binds the probe as group 3: two cube-array textures, the table and a sampler, or
one-texel stand-ins where the frame has no probe, and the glass backdrop beside them.

.. _webgpu-transmission:

Transmission
~~~~~~~~~~~~

A ``PhysicalMaterial`` with a ``transmission`` above 0 is drawn as glass, in the mode the
definition's ``transmission`` field names (``OPENGLCONTEXT_TRANSMISSION``), which is chosen as
on GL: ``auto`` is ``full`` on a hardware adapter and ``blend`` on a software one, and the
answer is kept for the life of the device.

* ``full``: the opaque draws and the background are drawn first.  The picture is then copied
  into a backdrop with a mip chain down to one texel on its longer side, and the glass is
  drawn over the same colour and depth targets, farthest first by the eye-space depth of each
  draw's origin.  The backdrop has 8-bit channels where the frame is drawn for the display and
  half floats where it is drawn as linear HDR for the bloom and screen-space passes, so light
  past 1 reaches the glass (``glassdraws.backdrop_format``), as on GL.  Level 0 is the picture,
  and each level is one bilinear read of the level above at the middle of its texels, which is how a GPU blit
  makes it: the 2 by 2 average where the level above has even sides.  A device that makes mip levels
  (``generates_mipmaps``) makes them with blits in one step of the frame (``Frame.generate_mipmaps``), and
  on any other each level is a draw.  The backdrop is made
  again only when the target changes size or format, and a frame with no glass makes none.
* ``blend``: the glass is a blended surface of opacity ``1 - transmission``, not under 0.08, drawn
  after the opaque draws and before the other blended ones, farthest first.
* ``off``: the glass is solid.

In a frame with screen-space or ray-traced corrections (ambient occlusion, reflections, bounce light), the glass and
the blended draws are drawn after them, over the corrected picture, so that glass refracts the corrected light and a
correction for the surface behind it is not added on top of it.  Where reflections are on, ``full`` glass has its own:
it is drawn into a G-buffer of its own and the reflection pass runs a second time over it, at the cost of that pass
again in a frame with glass.  Ambient occlusion and bounce light are not applied to glass, and none of the corrections
to blended surfaces.

A fragment of glass reads the backdrop where the refracted ray leaves a volume of the
material's ``thickness`` (in the draw's own units, times the mean scale of its model-view
matrix), or of its measured thickness where that is less, at the mip level ``roughness * clamp(2 ior - 2, 0, 1) * (levels - 1)`` between levels.
The texel is read back as the light it shows before the exposure, which the surface's colour is
multiplied by: a linear HDR frame holds the exposed light, and a frame drawn for the display has
its tone curve and sRGB encoding undone first, as ``untoned()`` undoes them.  That light is
multiplied by the base colour, by the volume's Beer-Lambert absorption (``attenuationColor`` over
``attenuationDistance``) and by the light the surface did not reflect, and it replaces the
diffuse term in proportion to ``transmission``; the specular term stays.  A ``dispersion``
above 0 reads the three channels at three indices of refraction.  A draw of any material has
its dielectric F0 from ``ior``.

In ``full``, the thickness is measured as on GL (:ref:`pbr-volume-thickness`).  After the backdrop
is copied, the glass draws are drawn once more, front faces culled, into a 32-bit float target of
the frame's size with a depth buffer of its own (``glassdraws.BackFaces``, the ``fragment_back_face``
entry point): the eye-space point of the nearest back face at each pixel, 1 in its alpha.  A
front-facing glass fragment reads its pixel there and is drawn with the smaller of its declared
thickness and its distance to that point; a pixel with no back face, or one whose face is nearer
the eye than the fragment, keeps the declared thickness (``glassdraws.measured_thickness``).  The
target is read in the scatter buffer's binding, which adds no texture to the fragment stage, so
glass whose material scatters light beneath its surface reads the scatter buffer there and keeps
its declared thickness.  Lines, points, the edges of the ``wireframe`` shading and draws that
``ClipPlanes`` clip are not drawn as back faces (``glassdraws.back_face_draws``).  A frame with no
glass in ``full`` draws no back faces, and a device that cannot render to ``rgba32float`` draws
none and keeps the declared thickness.

On Vulkan with ``shadowing.method='rays'`` and ``reflections.method='rays'`` on, a fragment of glass follows its refracted ray
through every surface of glass behind it and reads the backdrop where the ray ends (:ref:`vulkan-ray-glass`), in
place of the thickness and the single refraction above.

The glass lives in the ``Mapping`` block of a draw, so a glass draw is never part of an
instanced group.  A draw whose appearance blends (``alphaMode`` ``BLEND``, a ``transparency``)
is drawn with the blended draws and transmits nothing, in every mode.  The transmission
and thickness maps scale the factors (:ref:`webgpu-material-extensions`).  A level of the
backdrop under an odd side is a bilinear read, which is what GL's drivers do for
``glGenerateMipmap``, and a driver that weights those texels differently draws the
roughest glass slightly differently.

.. _webgpu-oit:

Order-independent transparency
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The definition's ``orderIndependentTransparency`` (``OPENGLCONTEXT_ORDER_INDEPENDENT_TRANSPARENCY``, on
by default, as on GL) draws blended surfaces through two float targets as ``oit.py`` describes, with the
weight and the composite of ``_oit_inc.glsl`` and ``oit.py``:

* The first target (``rgba16float``) adds each fragment's colour times its opacity ``a`` and a weight
  ``w`` and keeps the product of ``1 - a`` in its alpha; the second (``r16float``) adds ``a w``.  Both
  start as nothing added and all of the light let through, and both are tested against the depth the
  opaque draws left, which the pass keeps, without writing it.
* The weight is ``clamp((min(1, 10 a) + 0.01)^3 * 1e8 * (1 - 0.9 z)^3, 0.01, 3000)`` for a fragment of
  window depth ``z`` from 0 to 1, so nearer and more opaque fragments count for more.
* The composite draws ``(1 - product) * sum(c a w) / sum(a w)`` over the frame with the coverage as
  its alpha, blended by (one, one-minus-src-alpha), in a frame of 8-bit channels or of linear HDR under
  bloom.

The blended draws are sorted farthest first by the eye-space z of each shape's origin, which is
the GL pass's order, and drawn as runs: a run of surfaces that go through the targets, and a run of draws
that blend in order, which is text and any shape for which ``Shape.drawsWeighted()`` is false.  A run of
text after a weighted run is drawn over its composite, so a surface drawn after the text hides it.  Glass
in the ``blend`` mode and the background's image sides blend in order ahead of the weighted runs.  A
frame with no blended draw makes no targets, and with the option off the blended draws are one pass in order.
A shape that is alone in its run is still drawn through the targets, since a surface can cover itself.  The
targets are made again when the frame changes size.

.. _webgpu-picking:

Picking
~~~~~~~

A frame that has pointer events (``context.addPickEvent``, as a window's clicks and moves arrive) draws
the pickable surfaces once more into two targets and delivers the events from them on a frame that follows,
once the GPU has finished: the frame that took them does not wait.  ``flushPendingPicks()`` delivers what is
in flight, waiting for the GPU, as it does on GL.

* The events are the GL pass's: ``optimized_pick_events`` (:mod:`OpenGLContext.passes.selection`) drops the
  mouse moves no handler hears and keeps one event for each pixel, as ``SelectionMixin`` does.  A frame
  with none draws nothing extra.
* The targets are the frame's size: an ``r32uint`` target of ids, an ``r32float`` target of window
  depths and a ``depth32float`` buffer that keeps the nearest surface.  Each mesh is drawn on its own,
  never in an instanced group, with its place in the frame's table of paths (from 1) as its first
  instance, which the fragment writes.  A shape of placements is drawn at each placement under one id.
  A line set and a point set are drawn as in the lit pass (one pixel lines, squares of the point's size),
  with the id in the draw's block, since a point's instance index is its place in the set.
  The fragment shades as a lit one does, so an alpha mask discards where it does and a cut-out cell
  is not picked.  Opaque, glass and blended surfaces are drawn alike: the nearest wins whether or not it blends.
  A shape whose ``pickable`` is false is drawn with the id 0, and hides what is behind it.  A layer node that can be picked (a volume, :ref:`webgpu-volumes`) draws itself into the targets with its place in the
  table as its id, and one whose ``pickable`` is false is left out.
* The pointer's texel is read from each target: ``(x, y)`` counts up from the bottom left of the view as
  on GL.  The frame that drew the targets copies the texel under each event into a pooled staging buffer
  (``Frame.read_texels``, a copy of 4 bytes from each target for each event), and the buffer is mapped
  when the frame is submitted.  Nothing waits: the pass asks each batch whether the GPU has finished it
  (``Readback.ready``) after each frame and delivers those that have, oldest first, asking the context for
  another frame while any is in flight so that an application which draws only on change is not left holding a
  click.  A batch keeps the camera of the frame it was drawn in.  Past 4 batches in flight the oldest is
  waited for.  The depth is a colour target because a depth texture can be copied only whole.
* An event is given its path (``[[]]`` over nothing or outside the view), the pixel and the window depth
  as ``viewCoordinate`` (1 where nothing was drawn), the camera's model-view and projection matrices and the
  view's rectangle, through the same dispatch as the GL pass.

The depth is the GL pass's to within 2e-7 because the projection is the same: where every shape has a
bounding volume, the pass trims the projection's far plane as the GL pass does
(``greatestDepth``, a depth of ``-101 * 1.01``, which the perspective matrix reads as a plane depth never
reaches), and draws with the platform's own far plane where one shape has none.  A line is picked where
it is drawn: GL and Vulkan light the pixels of a line that is not parallel to an axis differently, so a diagonal
line is picked at pixels a pixel from GL's.  In a layer stack a pick is resolved through the layer that drew
what it hit (:ref:`webgpu-parts`).

.. _webgpu-parts:

Layer stacks and views
~~~~~~~~~~~~~~~~~~~~~~~

A context with several views (:doc:`multiview`) draws each view of its ``ViewLayout`` as parts too, and a scene with a ``LayerSet``, or with ``Viewport`` nodes or ``LayoutGroup`` viewports that clip their children, is drawn as a stack
of parts (``frameparts``, ``multiview/layers.py``), as :mod:`OpenGLContext.passes.layerpass` draws it.  Each part is a rectangle of
the target drawn through a camera with its own ``Frame`` block, draws, lights, background, fog and bindables:

* The layers of ``order`` are drawn bottom first, each over the one beneath it.  A layer above the bottom clears the depth in its
  rectangle first, by drawing the far depth there (``depth_reset_vertex``, a depth-only pass with the render pass's ``set_area``
  viewport and scissor), and draws the background it binds, if any, within the rectangle.  The bottom layer clears the whole target to
  black, or to transparent where its background blends.  A layer's ``viewport`` and each ``Viewport`` or ``LayoutGroup`` viewport
  in it confine the draws to part of its rectangle (``layers.stack_parts``); a part of no pixels is left out.
* A layer is seen from the viewpoint its bind stack has on top, and from X3D's default one where it binds none (``LayerCameras``), except
  the layer ``activeLayer`` names, which is seen through the context's own camera that navigation moves.  A part projects for its own
  rectangle's proportions.
* The lights, background, fog, viewpoints, navigation info, image-based lights and texture projectors of a part are those of its
  layer where the scene has a ``LayerSet``.  A light lights its own layer; the headlight follows the navigation info bound in the layer.
* The shadow maps are made for the layer navigation drives and only its parts read them (the other layers are drawn with a ``Shadows`` block
  of no shadows).  The environment probe is chosen once for the frame.
* ``LayoutLayer``, ``LayoutGroup`` and ``ScreenGroup`` nodes are placed each frame for the camera and rectangle of the part that draws them
  (``layout.place_layouts``), before any part is planned, as the GL pass places them.
* Order-independent transparency, glass, scatter and bloom work in a part.  The OIT targets and the backdrop are the target's size and a part
  draws into its area of them; a transmissive draw reads the backdrop at the part's area of the target (``Frame.area``).  Bloom is applied
  once to the finished frame.
* A pick is drawn into the id and depth targets part by part, a layer that is not ``pickable`` writing none, with one table of paths.  The
  event is resolved through the part that drew the path it hit (``layers.resolve_pick``): where a layer drawn after it cleared the depth
  at the point the depth is measured on the shape, and a pick that hit nothing goes through the part navigation drives.  The event's
  ``layer`` is that layer node.

A window of several views draws the scene once for each view, which is the GL pass's strategy of one draw per view (the vertex-stage
and geometry-stage routing that serves every view with one submission are GL's).  Each view is a part of its rectangle through its
camera (its own, or the context's for the window's view), projecting for the view's tile.  A view styled with a ``background`` colour is
cleared to it, depth included, in place of the scene's background (``fill_fragment``); ``wireframe`` draws its polygons as edges (the
``wireframe`` shading); ``layers`` false draws the layer navigation drives alone.  Lights are placed in each view's eye space, and the
directional shadow cascades are fitted to the active view and read by every view through a ``Shadows`` block of its own, which holds the
eye-to-light matrices of that view's camera (a dynamic offset into one buffer).  A pick is drawn into the id target view by view and resolved
through the view that contains the pointer.  ``ViewStyle.grid`` and the views' chrome are drawn (:ref:`webgpu-view-chrome`).  Desktop GL draws no blended shape in a
window of several views; WebGPU blends them (``test_webgpu_parts.py``), so the parity scenes leave blending out of the views.

The scenes of ``LAYER_SCENES`` (17: stack order,
a layer left out or hidden, a layer's viewport, a viewport group, a layer's background in its viewport, a layer's own and default viewpoint,
lights, fog and transparency per layer, a ``LayoutLayer`` heads-up display, a ``ScreenGroup``, lit physical materials) and the six scenes of
``VIEW_SCENES`` (a quad of views of a lit scene, of a shadow, of a ``ScreenGroup``, of a ``LayoutLayer`` heads-up display, with the heads-up
display styled out of the orthographic views, and in wireframe) match desktop GL to 1 of 255 (wireframe by the coverage of its edges).
``test_webgpu_parts.py`` resolves a pick through a layer, past a layer that is not pickable and past the layer that did not draw the hit, and in
each of four views, with the shape and depth desktop GL answers.

.. _webgpu-generated:

Generated textures
~~~~~~~~~~~~~~~~~~

A ``GeneratedCubeMapTexture`` is the scene drawn into the six faces of a cube from the local origin of the shape wearing it, and a
``RenderedTexture`` the scene, or its own ``scene``, drawn into a picture from its ``viewpoint`` or the camera's, with its own
``background`` and ``fog`` where it has them (``generatedtargets``, ``generatedtextures``).  They are drawn as the GL pass draws them:

* A shape that wears one asks for it each frame it is drawn, and a texture asked for last frame that its ``update`` makes due is
  drawn before anything else this frame (``GeneratedSchedule``): ``NONE`` once, ``NEXT_FRAME_ONLY`` once more and then ``NONE``,
  ``ALWAYS`` every frame.  The first drawing therefore shows a frame after the shape does, and the pass asks the context for that frame.
* Each drawing is the plan of a part (:ref:`webgpu-parts`) through a fixed camera, without the shapes that wear the texture.  A cube
  face is drawn with the GL face views and a picture through the camera of its viewpoint, both with the rows of the target in GL's order
  (the projection's y negated and the winding turned), so that a texture reads as it does on GL.  A drawing of the frame's own scene reads the shadow maps of the frame through its own camera, as the GL pass's drawings and its mirror views do (``shade_mirror_views``); a ``RenderedTexture`` with a ``scene`` of its own has none.  Its blended
  draws go through the targets of order-independent transparency, of the drawing's own size, where the definition has
  ``orderIndependentTransparency`` on, and are blended in order where it is off, as the frame's are.  A surface that transmits light is
  drawn as an opaque one whatever the ``transmission`` mode, as GL draws it: the draw is the shape's static made with no transmission
  (``Static.captured``), so no copy of the picture is made for glass and a glass ball is its lit base colour.  Lights are those of the
  scene that is drawn and its headlight the one its NavigationInfo says (a ``scene`` of a ``RenderedTexture`` with none has the default
  headlight).  In a scene with a ``LayerSet`` the frame's own scene is drawn in the layer navigation drives, and its Billboards are turned for the cameras of the frame that draws it.
* A ``RenderedTexture`` is read through a copy with a mip chain, each level the bilinear read of the one above
  (``glassdraws.Backdrop``).  A ``GeneratedCubeMapTexture`` has a mip chain down to one texel, made after its six faces are drawn: each level of
  a face is the bilinear read of the one above (``face_downsample_fragment`` in ``shaders/slang/generated.slang``, one pass for each level and
  face), the 2 by 2 average of a face of even sides, as ``glGenerateMipmap`` makes the GL cube's.  A cube read at a distance blurs
  as GL's does.  A ``RenderedTexture`` with ``depthMap`` true is read as the depth buffer as a grey picture (``depth_fragment`` writes the
  depth in every colour channel with an alpha of 1 into a 16-bit float picture the size of the target, made when the node's ``depthMap``
  is true), filtered linearly with no mip levels and its edge texels held, as GL's depth texture is; near is dark and far is white, and a
  depth is a window depth, 0 to 1, as the pick pass's.  Setting ``depthMap`` makes the shape that wears the picture again; a picture that is not drawn again (``update`` of ``NONE``) keeps its depth buffer,
  and the grey picture is made from it in the next frame (``PictureTarget.refresh``).
* A cube read through a ``MultiTexture`` layer or an appearance's ``texture`` reflects the world as a cube map layer does
  (:ref:`webgpu-texture-layers`).  WebGPU filters across the edges of a cube's faces, which GL does not, so the pixels along each
  seam of a reflection on a sphere differ (about 4% of the pixels of the parity scene).
* As the ``specularTexture`` of an ``EnvironmentLight``, the cube is the scene's environment (:ref:`webgpu-environment-probe`):
  it is drawn from the light's ``origin``, copied into the 128 texel environment cube (``cube_copy_fragment``) and convolved
  into the irradiance and specular maps, turned by ``rotation`` and scaled by ``intensity`` and ``color``, each time it is drawn
  again.  Before its first drawing the studio lights the scene.

The scenes of ``GENERATED_SCENES`` and ``GENERATED_ENVIRONMENT_SCENES`` (twelve: a cube that reflects the scene, at ``NONE``, on a
sphere and a lit sphere; pictures from a viewpoint, of their own scene and background, of the camera view, minified; three
environments) match desktop GL to 1 of 255 except along the seams of a cube read across a curved surface and at the edges of a
picture minified to a few pixels.  The scenes of ``REMAINING_GENERATED_SCENES`` (eleven: a depth picture and a minified one, a cube of stripes
read from a few pixels, glass in a picture, lit shapes in a picture with and without a headlight, a veil in a picture, veils drawn
order-independently in a picture of either order and in a cube, and in order in a cube) match to 1 of 255, except the cubes read
across a curved surface, which differ along the sphere's silhouette and its seams, and the depth picture, whose half-float grey rounds
to a neighbouring level over much of the picture.

.. _webgpu-point-shadows:

Point-light shadows
~~~~~~~~~~~~~~~~~~~

A point light, and a spot whose ``cutOffAngle`` makes its cone wider than one
perspective map can hold (the GL pass's limit of 2 pi / 3 of field of view, with its 10%
margin), cast their shadow through a cube map, as on GL.  Six faces are drawn from the
light's position under a 90 degree perspective whose near and far planes are fitted to
the distances of the casters (half the nearest, and 1.1 times the farthest), at half
the resolution of the other maps (1024 where they are 2048, never under 256).  A fragment
reads the cube along the direction from the light with a depth comparison filtered
between texels and the bias, in texels of the cube, that ``shadowBias`` gives, so
a light's shadow looks as it does on GL.

The cubes are the layers of one texture of cubes, six layers for each light that has one,
read with a cube-array view.  A frame with none binds a texture of one cube of one
texel.  Cubes and the other maps share the four shadow slots, in the order of the
lights.  A cube face is drawn with its picture turned over in y, since a cube map is read from
the first row of a face, which is GL's bottom row and WebGPU's top.

Each shadow map, of any kind, draws the casters whose bounding boxes are in its view: a
box is left out when all its corners are beyond one side of the map's frustum.  A caster
off the screen still casts into the map of a light that reaches it, and a cube face draws a
caster only where that face reaches it.  Instanced casters are drawn from the matrices of
those that are in view.  The near and far planes are not tested, since a map's depth range
is fitted to its casters.

.. _webgpu-shadow-casters:

Shadow casters and the lights that cast
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The four shadow slots go to the lights that can light something in view.  A spot or point light
whose ``effectiveRange`` (the distance at which its attenuated intensity falls under 1/255; a light with
no attenuation has none) does not reach into the camera's frustum is passed over, and the slot goes to
the next light, as ``shadowplan`` settles it for GL (``shadowmath.sphere_reaches_frustum``).  A directional
light always casts.

A ``IndexedLineSet`` and a ``PointSet`` cast shadows as the GL pass draws them into its depth maps: the
line list is drawn one texel wide, and each point is a square of the size it has in the lit pass, in
texels of the map.  Neither takes a depth bias, which is a polygon's offset on GL and in WebGPU.  They are
drawn singly, never instanced, and into a map only where their bounding box is in its view.
A line is rasterised by the diamond-exit rule on GL and as a rectangle by Vulkan, so a line that is not
parallel to an axis of the map lights different texels; the parity scenes put the lines along the axes of
a sun's map.  A shape with ``castShadow`` false casts nothing.  A ``Text`` casts no shadow on either API.

.. _webgpu-window:

Presenting into a window
~~~~~~~~~~~~~~~~~~~~~~~~

``Context(api='webgpu', windowsystem='glfw')`` opens the ``webgpu-glfw`` window system
(``windowsystem/webgpuwindow.py``): a GLFW window made with no client API, so it has no GL context, and a
wgpu surface for it.  A context class that pins a window system (``GLFWContext``) and a context that names
none stay offscreen, as the suite needs them to.

* The window's keyboard, pointer, wheel, focus, resize and close callbacks are those of the GL GLFW window
  system, unchanged: it is the same class underneath, so key repeats, wheel notches, pointer capture and
  full screen behave as they do there.
* Each frame is drawn into a colour and a depth target of the size of the window's *framebuffer*, which a
  scaled display makes larger than the window.  The swap copies the colour target into the surface's texture
  with one full-screen draw (``shaders/slang/present.slang``) and presents it.  The target stays what a capture and
  the screenshot key read.
* The surface's format is the target's ``rgba8unorm`` where the surface has it, else ``bgra8unorm``, else any
  other that is not sRGB; a surface that offers only sRGB formats is given linear light, since it encodes
  what is written (``Presenter.decodes``).  The target is not sRGB because the shaders write display values.
* ``vsync`` (``OPENGLCONTEXT_NO_VSYNC``) chooses the present mode: ``fifo``, then ``mailbox`` waiting for the
  refresh; ``immediate``, then ``mailbox``, then ``fifo`` otherwise.  ``fifo`` is the one every surface has.
  A change in ``settingsChanged`` configures the surface again only where the mode changes.
* A resize makes new targets and configures the surface at the new size; a window with a side of 0 (a
  minimised one) draws and presents nothing and keeps its targets, and a surface the platform reports outdated or
  lost is configured again and the frame skipped; a window with nothing to show (wgpu's ``DrawCancelled``, which a hidden or covered
  window raises from ``get_current_texture``) skips the frame with the surface left as it is (``render.device.SurfaceOccluded``).
* ``windowsystem.webgpupresent`` holds the decisions and the copy as a plain object over the
  ``render.device.Surface`` interface (``capabilities``, ``configure``, ``acquire``, ``present``); ``backends.webgpu.surface``
  is that interface over wgpu's canvas context, which wgpu-py makes from the native window and display handles
  GLFW gives (X11, Wayland, Windows, macOS).
* The adapter must be able to present to the window.  The window system makes the canvas context first and
  asks wgpu, once for each backend that has an adapter, which adapters can render to its surface
  (``backends/webgpu/presentable.py``).  Where the adapter that ``OPENGLCONTEXT_WEBGPU_ADAPTER`` or
  ``webgpuAdapter`` chose is not among them, ``open`` raises ``NotPresentable`` (a ``DeviceUnavailable``)
  naming the adapter, the ``webgpu-glfw`` window system and the adapters that can present, and no surface is
  configured.  wgpu configures a surface for any adapter and aborts the process when the adapter cannot
  present to it, so the check is the only place the case can be caught.  The same check runs for the device
  that replaces a lost one.  On Wayland with a Radeon, ``software`` (lavapipe) and ``vulkan`` present and
  ``opengl`` (wgpu's OpenGL backend) is refused; the offscreen ``webgpu`` window system has no surface and
  makes no such check.  The check asks wgpu through ``WGPU_BACKEND_TYPE``, which it sets for the length of
  each request, so another thread requesting an adapter in that moment sees it.
* The main loop's end releases the window system and then ends GLFW through ``GLFWWindowSystem.terminateGLFW()``,
  which dispatches the events the display connection holds (``glfw.poll_events()``) and calls ``glfw.terminate()``.
  On Wayland, Mesa's Vulkan layer reads the display's socket inside a present and queues what arrives for GLFW's own
  objects without dispatching it; an ``xdg_wm_base.ping`` queued for libdecor, which ``terminate`` unloads, makes
  ``wl_display_disconnect`` read an unloaded library's message table and fault.  An application that ends GLFW itself
  after presenting through wgpu calls ``terminateGLFW()`` in place of ``glfw.terminate()``, after the window system's
  ``release()``.
* ``release()`` gives back the presenter's surface, the device, the canvas context's native surface (the wgpu-py context's
  ``_release``, through ``backends.webgpu.surface.release_canvas``) and then the window, in that order.  The canvas
  context is released there rather than with its Python object, so a reference that outlives the window system cannot
  put the release of the surface after the display has closed.

Tested without a display, against real wgpu objects: ``tests/unit/backends/webgpu/test_webgpu_surface.py`` runs ``WgpuSurface`` and ``Presenter`` over the context of ``rendercanvas``'s offscreen
canvas (``rendercanvas.offscreen``, which wgpu-py 0.33 documents as the way to get a context; the surface takes it as its ``context``).  It makes real device textures, configures them
at a size and format, acquires and presents them, and reads back the bitmap the canvas downloads: the formats and present modes the context offers (and the guaranteed set where it will not say), the
vsync flag the context reads when it configures, a frame arriving texel for texel, a resize to a larger and a smaller size, a minimised window, a lost surface, an occluded one, the free present mode, an
sRGB-only surface, and closing.  The presenter is also tested against a surface made of an offscreen texture (``tests/unit/backends/webgpu/test_webgpu_present.py``), and the window system against a stand-in for the GLFW module
(the hints that make a window with no GL context, the sizes, the callbacks bound, the swap, release, a failed open).
``tests/unit/backends/webgpu/test_webgpu_presentable.py`` and the refusal cases of ``test_webgpu_window.py`` answer wgpu's adapter request from a table: which adapters can present, the error, that no
surface is made for a refused adapter, and the environment of the request.  ``test_webgpu_glfw_real_window.py`` opens a window with each of ``software``, ``hardware``, ``vulkan`` and ``opengl`` in a
child process and fails on any end but a presented frame or a ``DeviceUnavailable``.  It also runs four cycles of open, main loop, ``terminateGLFW`` in a child process, with a frame that stalls past
the compositor's ping and presents again, and fails on any end but return code 0; ``test_releasing_*`` and ``test_the_main_loop_ending_*`` in ``test_webgpu_window.py`` hold the release order and what the release leaves referenced, without a display.

**Run on a display**: a GLFW window on Wayland with the Radeon 8060S (hardware adapter) presents through wgpu's native surface; ``oglc-view --api webgpu`` ran 40 frames at 3839 by 2160 and the
capture matches desktop GL (5 pixels of 8.3 million differ by more than 8 of 255).  **Not run**: X11, Windows and macOS handles, the platform's texture statuses (``Suboptimal``, ``Outdated``
and ``Lost``, which wgpu-py handles by configuring again inside ``get_current_texture``) under a live resize or minimise, the refresh a ``fifo`` present waits for, a scaled display's framebuffer size,
and input events through the surface.  The suite opens no window; the display run is by hand.
