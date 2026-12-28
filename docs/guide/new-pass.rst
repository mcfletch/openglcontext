.. _guide-new-pass:

How to add a pass
=================

.. rst-class:: introduction

A pass of the device frame has five parts: a Slang entry point, a Python object that owns its pipeline and its targets and records one draw or dispatch
into a ``Frame``, a call to it in ``DevicePass.draw_frame``, an option that switches it, and a test. The first half of this page builds a pass on a device of
its own, which shows the parts with nothing else around them. The second half says where each part goes in the frame.

A pass on a device of its own
-----------------------------

``docs/guide/examples/newpass_tint.py`` multiplies a texture by a colour. It is the smallest pass that has what every pass of the frame has.

The shader
~~~~~~~~~~

A module is a file ``<name>.slang`` with its entry points marked ``[shader(...)]``. Bindings are numbered by group: the engine's screen
passes put their uniform block in group 0 and the textures they read in group 1, in the order the pass lists them.

.. literalinclude:: examples/newpass_tint.slang
   :language: hlsl
   :caption: docs/guide/examples/newpass_tint.slang

``screen_vertex`` is one triangle that covers the target. A module in the engine's directory includes ``shaders/slang/_fullscreen.slang`` for it
instead of repeating it; the compiler looks for an include beside the module, so the example carries a copy.

The engine's modules are translated by ``slangc`` into SPIR-V for Vulkan and WGSL for WebGPU and built into ``OpenGLContext/shaders/compiled``,
with each module's constants recorded in ``manifest.json``. A wheel carries the built files. They are not in version control, so a source checkout
builds them once and again after a change:

.. code-block:: bash

   python -m OpenGLContext.render.slang        # compiles the modules whose sources changed; OPENGLCONTEXT_SLANGC names slangc

A module whose sources are newer than its built files is compiled when it is asked for, where ``slangc`` is found. The conventions of the
modules (column-major matrices, ``SV_VulkanVertexID``, a constant set by name with ``[[vk::constant_id(n)]]``, ``// variants:`` lines for
preprocessor combinations, ``// spirv only`` for what WGSL lacks) are in the docstring of ``OpenGLContext/render/slang.py``.
``tests/unit/backends/test_slang_modules.py`` holds the translation and the manifest.

The pass
~~~~~~~~

.. literalinclude:: examples/newpass_tint.py
   :language: python
   :pyobject: TintPass
   :caption: docs/guide/examples/newpass_tint.py, TintPass

``slang.module_program`` makes the program from the module and the entry points. ``pipelines.description`` turns a ``PipelineState`` and the
program into the description of a pipeline, with the layouts of its bind groups and the format of its colour target. A ``ScreenPass``
(``OpenGLContext/passes/device/fullscreenpass.py``) does these steps and the three that follow for a module in the engine's directory: it makes
three uniform buffers that its runs take turns writing, binds the textures it is given, and records the render pass.
``run`` writes the block, binds the textures and draws three vertices into the target:

.. literalinclude:: ../../OpenGLContext/passes/device/fullscreenpass.py
   :language: python
   :pyobject: ScreenPass.run
   :lineno-match:
   :caption: OpenGLContext/passes/device/fullscreenpass.py, ScreenPass.run

A pass made from a ``ScreenPass`` is run once a frame, because the block is written when it is run. A pass that runs several times in a frame
(the shadow filter's four steps) holds one ``ScreenPass`` for each; the bloom writes a block for each of its draws into one buffer and binds each at
its own offset (``encode_bloom`` and ``post_block`` in ``bloomstage.py``).

The passes that trace rays are ``ComputeScreenPass``es, on the Vulkan device. The entry is a compute shader that runs a thread for each texel of
the textures it writes, in groups of 8 by 8, and writes them itself (``shaders/slang/_screen_compute.slang``). The textures are made with
``TextureUsage.STORAGE`` and the module declares them, with their formats, at bindings 1 on of group 0:

.. code-block:: hlsl

   [[vk::binding(1, 0)]] [[vk::image_format("rgba16f")]] RWTexture2D<float4> written;

   [shader("compute")]
   [numthreads(8, 8, 1)]
   void trace_compute(uint3 id : SV_DispatchThreadID) {
       if (outside(written, id.xy)) return;
       written[id.xy] = trace_at(texel_centre(id.xy));
   }

A ray query keeps a stack of the boxes it has still to visit. Mesa's driver for AMD keeps that stack in memory a compute group shares,
which a fragment shader does not have, and traces the same rays in less time from a compute shader (``plans/VULKAN-GPU-TIME.md``). A
pass that only reads textures and does arithmetic stays a ``ScreenPass``.

The example runs on a software Vulkan device and prints what it draws:

.. code-block:: bash

   python docs/guide/examples/newpass_tint.py

A pass in the frame
-------------------

A pass of the frame has the same parts, held by ``DevicePass`` and recorded in ``draw_frame``. The steps, with the code each one touches:

1. The holder. A class in ``OpenGLContext/passes/webgpu<name>.py`` that owns the ``ScreenPass``es, the textures they write and the state kept from
   frame to frame (a history, a counter of frames since the scene changed). ``ScreenReflections`` is the model of a pass with a trace, a filter and an
   apply. The holder makes its textures for a size on the first frame and again when the size changes, and gives them back in ``release()``.
2. A place in the frame. A correction of the lit colour is called from ``encode_screen_space``, which makes the holder when its option is first on,
   passes it the colour the pass before wrote, and gives it back when the option is off:

   .. literalinclude:: ../../OpenGLContext/passes/device/screenstage.py
      :language: python
      :pyobject: DeviceScreen.encode_screen_space
      :lines: 1-24
      :lineno-match:
      :caption: OpenGLContext/passes/device/screenstage.py, DeviceScreen.encode_screen_space

   A pass that reads the G-buffer takes the six textures of ``GBufferTextures``; one that reads the depth takes the scene target's depth; one that reads
   the frame before takes the ``ColorHistory``. A pass elsewhere in the frame is called from ``draw_frame`` itself.
3. The option. An entry of ``renderoptions.OPTIONS``: the field's name, its environment variable, kind, default, the graphics APIs that act on it and, for a
   number, its range. The field of ``ContextDefinition`` (``OpenGLContext/contextdefinition.py``) is declared ``name = _option('name')``, and the pass reads it
   with ``renderoptions.option_flag``, ``option_choice``, ``option_number``, ``option_integer`` or ``option_sequence``; no default is stated at the call. A
   default that depends on the frame is a function of ``renderoptions.Drawing``. ``screen_space_options`` turns the options into the three booleans ``encode_screen_space`` takes.
   The variable goes into ``renderoptions.ENVIRONMENT`` where a capture that compares frames must not inherit it, and into
   ``docs/environment.rst``; ``tests/unit/tooling/test_documentation_references.py`` fails for a variable of the first list that the second lacks and for one the
   page names that no module does.
4. Frames that settle. A pass that accumulates over frames reports how many more frames a still camera needs in ``converging``, and
   ``ask_for_convergence`` takes the largest. ``OpenGLContext.testing.scenes.settled_image`` then draws until nothing needs more.
5. Its targets, readable. ``debug_textures()`` on the holder names the textures; ``DevicePass.debug_targets`` adds them under a prefix; an entry of
   ``debugtargets.TARGETS`` says what each holds and how ``picture`` draws it (:ref:`frame-debug-targets`).
6. Its entry in the catalogue of passes. ``docbuild/framegraph.py`` names each pass the frame records; a pass it does not name stops
   ``tests/unit/passes/test_frame_graph.py``. Add an ``Entry`` with the program name the pass log shows (``module:entry``), the group, the resources it reads and writes
   and the chapter that describes it, then record the frame again with ``scripts/record_frame_passes.py`` of openglcontext-raytrace-demo and make the diagram:

   .. code-block:: bash

      python record_frame_passes.py docs/guide/frame-passes.json    # in openglcontext-raytrace-demo/scripts
      python -m docbuild.framegraph --write

   The names of an ``Entry``'s resources are for the reader. What the pass binds is in the frame's list (:ref:`guide-frame-list`): a texture the pass
   keeps from one frame to the next is added to ``histories`` in ``tests/unit/passes/test_frame_list_options.py``.
7. A test. Draw a tiny scene with the option on, on the software device, and assert what the pass changes. The pattern is
   ``tests/unit/backends/vulkan/test_vulkan_ray_occlusion.py`` for a traced pass and ``tests/unit/passes/test_frame_debug_targets.py`` for reading targets:

   .. literalinclude:: ../../tests/unit/passes/test_frame_debug_targets.py
      :language: python
      :pyobject: frame
      :caption: tests/unit/passes/test_frame_debug_targets.py, the fixture that draws frames and logs their passes

   A pass of a ray option skips where ``context.windowsystem.device.ray_queries`` is false. Write the test to fail first: remove the option's effect and
   watch it fail, then restore it. ``OPENGLCONTEXT_VULKAN_VALIDATION=1`` makes a layer's errors collect in ``device.messages``, which a test can assert empty.
8. Documentation. The chapter of the guide for its family, the glossary for each new term, and ``docs/environment.rst`` for each new variable.

Where a pass goes
~~~~~~~~~~~~~~~~~

The order of the passes in the frame follows what each reads:

- A pass that needs the opaque depth runs after the prepass; one that needs the G-buffer runs after the lit pass.
- A pass that changes the lit colour (a correction, the fog, the water) runs before the temporal resolve, so the resolve blends the corrected frame.
- A pass at the window's size (the bloom, the overlay) runs after the resolve.
- A pass that reads the lit colour of the frame before reads ``ColorHistory``, which ``remember_frame`` fills after the resolve.

Try it
------

- Change the tint in ``newpass_tint.py`` and run it; the green and the red of the first row change as the block says.
- Add a second texture to ``newpass_tint.slang`` (binding 1 of group 1) and mix it with the first by the tint's alpha. The bind group in ``TintPass.run``
  takes a ``TextureBinding(1, other)``.
- Copy ``TintPass`` into a ``ScreenPass`` by putting the module in ``OpenGLContext/shaders/slang``, building it with ``python -m OpenGLContext.render.slang``
  and making ``ScreenPass(device, 'newpass_tint', 'tint_fragment', (FORMAT,), (COLOUR,), BLOCK_BYTES)``.

References
----------

The Slang user guide (``https://shader-slang.com/slang/user-guide/``) documents the language, the ``[shader(...)]`` attributes and the ``-target spirv`` and
``-target wgsl`` outputs the engine builds. The Vulkan specification's chapters on render passes with dynamic rendering and on descriptor sets describe what
``render_pass`` and the bind groups map to. The bibliography (:doc:`bibliography`) lists both with their versions.
