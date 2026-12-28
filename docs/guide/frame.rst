.. _guide-frame:

The frame
=========

.. rst-class:: introduction

A frame of ``api='vulkan'`` is a sequence of render and compute passes that ``WebGPUPass.draw_frame``
(``OpenGLContext/passes/webgpupass.py``) records into one command buffer and submits once. The diagram and the table below list the passes of
one recorded frame in the order they run, with what each reads and writes and the chapter that describes it.

The frame in one diagram
------------------------

.. figure:: ../images/frame/frame-graph.svg
   :alt: The passes of one frame in seven groups, with rails for the resources that cross groups.
   :width: 100%

   One frame of the showcase hero with the ray options and the bounce light on, recorded by ``scripts/record_frame_passes.py`` of openglcontext-raytrace-demo
   (a Vulkan device, 640 by 360, ``quality.temporalAA='taau'`` at ``quality.renderScale=0.5``). The table below lists what each box reads and writes.

A box is one pass or a run of passes of one kind. A rail joins the first and the last pass that touch one resource, with a dot at each.
The lit colour is not a rail: it is written by the sky, the lit pass and the blended surfaces, changed in turn by the water, the three
corrections and the fog, and read by the temporal resolve. The numbers of passes depend on the size of the frame and on the options:

- The bloom blurs its glow in one pass for each axis where the glow target is 160 texels or more across and high, and in ten passes
  where it is smaller (``bloomkernel.blur_plan``). The recording was made at a size that takes the two passes.
- The depth pyramid has one level for each halving of the half-size depth down to one texel, so a 1080p frame has nine reduce passes where the
  trace through the depth buffer reads the levels above the first (:doc:`reflections`). The traced reflections and the traced bounce light
  read the first level alone, so this recording has that level and no reduce pass.
- A frame that traces its shadows draws maps only for the casters its rays do not meet: skinned figures and shapes that are not in the ray scene.
  The recording has none; the hero on the GPU, with its people, has a depth pass for each map. A frame that has mirrors draws a pass for each mirror view and one that counts what
  shows of the mirror surfaces; the hero has none. The motion pass and the overlay are drawn where a shape moves on its own and where there
  is a HUD.

The table lists the same passes with what each reads and writes. The sizes are against the frame's render size (the size the geometry is drawn at; half
of the window's width and height with ``quality.renderScale=0.5``).

.. include:: frame-table.txt

What runs in a frame
--------------------

``draw_frame`` does its work in this order. The passes are in :doc:`geometry`, :doc:`lighting`, :doc:`reflections`,
:doc:`global-illumination`, :doc:`media`, :doc:`temporal` and :doc:`post`.

1. The host plans the frame. ``prepare`` walks the scene and makes the draws, ``upload`` writes their blocks, and ``upload_rays`` makes the ray scene's
   structures where a ray pass runs (:doc:`ray-scene`). Nothing of this is a pass; it is the host's share of the frame time.
2. ``bin_lights`` records the compute dispatches that make the tile lists of the lights. The lists of a view that draws a depth prepass are made after it
   (``bin_lights_behind``), with the farthest depth of each tile, so that a light behind every surface of a tile is not in its list.
3. The shadow maps are drawn: one depth pass for each cascade, spot light and cube face. A frame that traces its shadows draws only the casters its rays do not meet.
4. Mirror views and captured textures (a ``GeneratedCubeMapTexture`` or a zone's probe) are drawn into their own targets.
5. The depth prepass writes the depth of the opaque lit surfaces. In a frame that traces its shadows it is followed by the tile lists, the shadow mask, the light select
   dispatch and the sampled shadows with their filter, all of which read that depth.
6. The colour passes draw into the scene target: the sky, the lit pass that writes the colour and the G-buffer, the blended surfaces in weighted
   runs with the rain between them, and the water.
7. The screen-space passes read the G-buffer and the depth: the depth pyramid, reflections, bounce light and occlusion in that order, each a trace, a filter and an apply.
8. The fog grid is lit and integrated by three compute dispatches and applied over the colour.
9. The motion pass draws the shapes that moved, the temporal resolve blends the frame into its history at the window's size, and the bloom and the composite
   tone map the result into the window's colour target.
10. The overlay is drawn over the window's colour. The list of passes is recorded into the device's frame, which is submitted, and the picks the frame
    carried are read back later.

The end of the frame, from the water to the fog, is:

.. literalinclude:: ../../OpenGLContext/passes/webgpupass.py
   :language: python
   :start-at: self.screen.encode_water(device, frame, planned, target, depth,
   :end-before: picks = self.picks.pick_targets(device, target.width, target.height)
   :lineno-match:
   :caption: OpenGLContext/passes/webgpupass.py, WebGPUPass.draw_frame

``encode_screen_space`` records the corrections in the order reflections, bounce light, occlusion, and each reads the colour the one before wrote.
The order matters: the occlusion's apply removes occlusion from the ambient light that the reflections' and the bounce light's passes leave
uncovered (the ``reflections.specular`` and ``gi.diffuse`` targets), so it runs last.

.. _guide-frame-list:

The list of passes
~~~~~~~~~~~~~~~~~~

``draw_frame`` opens its passes on a ``FrameList`` (``OpenGLContext/render/framelist.py``), a ``Frame`` over the device's own. The body of a pass runs
where it is written, and the encoder it is given keeps its commands. ``play()`` records the whole list into the device's frame:

.. code-block:: python

   frame = FrameList(device.begin_frame())
   ...                          # every pass of the frame
   frame.play()
   device.submit(frame.frame)

Each ``FramePass`` of ``frame.passes`` has its attachments, its commands, ``reads()`` and ``writes()``. A pass reads the textures its bind groups show
(``BindGroup.textures()``) and the attachments it keeps or tests against. A compute pass writes the textures it is opened with. Nothing is declared
beside the commands, with two limits: a texture reached through a texture table is not listed, and neither is a buffer.

``frame.carried()`` holds the textures the frame reads before it writes them, which are the ones that keep something of the frame before: the finished
colour the reflections shade with (``WebGPUFrameHistory``), and which probes of the traced bounce light see each other. Any other texture there is a pass recorded ahead of the
one that draws what it reads. ``frame.lives()`` gives the first and last step that uses each target.
``tests/unit/test_frame_list_options.py`` holds both for five sets of options.

``play()`` gives each pass to the device's frame (``Frame.replay``). The Vulkan device plays a pass that equals one of a frame before from what it kept of
it (:ref:`vulkan-tape`); ``FramePass.key()`` is what it compares.

A bind group is counted as in use when it is set, before the list is recorded (``Frame.hold``), so a device that rewrites a group in place leaves that one as it is.

.. literalinclude:: ../../OpenGLContext/passes/webgpupass.py
   :language: python
   :start-at: shown = None
   :end-at: self.encode_overlay(context, frame, system.color)
   :dedent: 4
   :caption: OpenGLContext/passes/webgpupass.py, WebGPUPass.draw_frame (the resolve, the bloom and the overlay, in the block of a frame with a bloom chain)

What the passes keep between them
---------------------------------

A pass writes a texture or buffer that a later pass reads. The textures that matter, with the formats the code gives them:

.. list-table::
   :header-rows: 1
   :widths: 20 18 14 28 20

   * - Resource
     - Format
     - Size
     - Holds
     - Written by
   * - ``scene-depth``
     - depth24plus (a depth format of the device)
     - render
     - depth of the opaque lit surfaces, 0 near and 1 far
     - depth prepass
   * - ``shadow-normals``
     - RG16F
     - render
     - the vertex normals the shadow mask starts the rays of the fifth to eighth lights off; written where there are more than four
     - depth prepass
   * - ``gbuffer.*`` (six)
     - RGBA8, RG16F, RGBA8, RGBA16F, RGBA16F, RGBA8
     - render
     - diffuse colour, octahedral normal, roughness, metallic and class, ambient diffuse and specular light, specular weight
     - lit pass
   * - ``shadow-mask``
     - RGBA8
     - render
     - the share of each of the first four lights with a ray of their own that reaches the surface; ``shadow-mask-second`` holds the next four
     - shadow mask
   * - ``sampled-shadows.filtered``
     - RGBA16F
     - half
     - the share of the sampled lights that reaches the surface, per colour channel, and the eye distance
     - sampled shadows, shadow filter
   * - ``motion``
     - RGBA16F
     - render
     - the shift of a moved surface in clip space; alpha 1 where drawn
     - motion
   * - ``hiz.pyramid``
     - R32F with mips
     - half
     - the nearest depth of each block of the depth
     - depth pyramid
   * - ``reflections.*``, ``gi.*``, ``ray-gi.*``
     - RGBA16F
     - half and render
     - traced samples, filtered samples, the corrected colour and the ambient light left uncovered
     - the traces, filters and applies
   * - ``ray-gi.cache``
     - RGBA16F
     - own size
     - irradiance of each face of each probe of the cache's window
     - the cache pass
   * - ``occlusion.*``
     - RGBA8 and RGBA16F
     - half and render
     - visibility with the bent normal, filtered visibility, the corrected colour
     - the occlusion passes
   * - ``temporal.history``
     - RGBA16F
     - window
     - the resolved frame, read as the history of the next
     - temporal resolve
   * - ``bloom.glow``
     - RGBA16F
     - half of the window
     - the bright part of the frame, blurred
     - bloom
   * - ``output``
     - RGBA8
     - window
     - the frame as shown
     - composite and overlay

Each is a name of :data:`~OpenGLContext.passes.webgpudebug.TARGETS`, and :ref:`frame-debug-targets` says how to read one back.

The options that make the frame
-------------------------------

Each option below is a field of the ``ContextDefinition`` with an environment variable that sets its default
(:doc:`/environment` lists them all). The passes of an option that is off are not recorded.

.. list-table::
   :header-rows: 1
   :widths: 24 28 10 38

   * - Field
     - Environment variable
     - Default
     - Passes it adds
   * - ``shadows``, ``shadowing.method='rays'``
     - ``OPENGLCONTEXT_SHADOWS``, ``OPENGLCONTEXT_SHADOW_METHOD``
     - on, off
     - Traced shadows: the depth prepass of the colour pass, the shadow mask, the light select, the sampled shadows and their filter. Off: shadow maps.
   * - ``reflections.method='rays'``
     - ``OPENGLCONTEXT_REFLECTIONS``
     - off
     - The traced trace in place of the march through the depth pyramid; the filter and the apply.
   * - ``reflections.rayShare``
     - ``OPENGLCONTEXT_RAY_REFLECTION_SHARE``
     - 1
     - 2 traces half the reflections' pixels a frame: the trace is two passes, the traced pixels side by side and them put in place.
   * - ``reflections.method='screen'``
     - ``OPENGLCONTEXT_REFLECTIONS``
     - off
     - The pyramid, the march, the filter and the apply.
   * - ``occlusion.method='rays'``, ``occlusion.method``
     - ``OPENGLCONTEXT_AO``, ``OPENGLCONTEXT_AO``
     - off, off
     - The occlusion trace (rays or the horizon search), the filter and the apply.
   * - ``occlusion.rayShare``
     - ``OPENGLCONTEXT_RAY_OCCLUSION_SHARE``
     - 1
     - 2 traces half the occlusion's pixels a frame, a thread a pair of pixels.
   * - ``gi.method='rays'``, ``gi.method='screen'``
     - ``OPENGLCONTEXT_GI``, ``OPENGLCONTEXT_GI``
     - off, off
     - The cache passes, the bounce trace, its guide and filter, and the apply; or the screen-space gather.
   * - ``water.traced``
     - ``OPENGLCONTEXT_RAY_WATER``
     - off
     - The water pass, after the colour passes.
   * - ``water.reflectionShare``
     - ``OPENGLCONTEXT_WATER_REFLECTION_SHARE``
     - 1
     - 4 traces a quarter of the water's reflection rays.
   * - ``water.reflectionReach``
     - ``OPENGLCONTEXT_WATER_REFLECTION_REACH``
     - 0 (10 km)
     - The length of the water's reflection rays in metres.
   * - ``water.reflectionRipple``
     - ``OPENGLCONTEXT_WATER_REFLECTION_RIPPLE``
     - traced
     - ``shaded`` traces the water's reflection rays along the swell's normal.
   * - ``water.reflectionScale``
     - ``OPENGLCONTEXT_WATER_REFLECTION_SCALE``
     - 1
     - 0.5 traces the water's reflection at half the size.
   * - ``fog.enabled``
     - ``OPENGLCONTEXT_VOLUMETRIC_FOG``
     - off
     - The three compute dispatches of the fog grid and the apply.
   * - ``weather``
     - ``OPENGLCONTEXT_WEATHER``
     - off
     - The rain pass; wet surfaces change the lit pass.
   * - ``quality.temporalAA``, ``quality.renderScale``
     - ``OPENGLCONTEXT_TAA``, ``OPENGLCONTEXT_RENDER_SCALE``
     - off, 1.0
     - The scene target, the motion pass and the resolve; with ``taau`` the geometry is drawn at the render scale.
   * - ``bloom``
     - ``OPENGLCONTEXT_BLOOM``
     - off
     - The bright pass, the blurs and the composite that tone maps; with it off a linear frame still takes the composite.

What a frame costs
------------------

The measurements are those of ``plans/VULKAN-GPU-TIME.md``: the showcase hero path with the bounce light off, at 3840 by 2160 drawn from 1920 by
1080 with ``quality.temporalAA='taau'``, on a Radeon 8060S (a processor with the memory shared with the CPU) through Mesa, on 2026-12-08, median of three runs.
The frame takes 30.2 ms of GPU time. Of it, 17 ms are the passes of the ray queries (the reflections' trace and resolves, the occlusion, the sampled
shadows and the shadow mask), 6.4 ms the lit pass and 7 ms everything else.

.. list-table::
   :header-rows: 1
   :widths: 40 14 46

   * - Pass
     - ms
     - Chapter
   * - Lit pass (colour and G-buffer)
     - 6.4
     - :doc:`geometry`
   * - Trace of the reflections
     - 10.8
     - :doc:`reflections`
   * - Sampled shadows
     - 3.9
     - :doc:`lighting`
   * - Resolves of the reflections
     - 2.0
     - :doc:`reflections`
   * - Applies of the corrections
     - 1.1
     - :doc:`reflections`
   * - Temporal resolve (3840 by 2160)
     - 1.0
     - :doc:`temporal`
   * - Light select
     - 1.0
     - :doc:`lighting`
   * - Bloom: bright pass 0.34, blur 0.28, composite 0.26
     - 0.9
     - :doc:`post`
   * - Fog 0.55, blended surfaces 0.52, prepass 0.5, filter of the sampled shadows 0.35
     - 1.9
     - :doc:`media`
   * - Tile lists of the lights
     - 0.04
     - :doc:`lighting`

The passes cost the thread about 45 microseconds each to record, so the 47 passes of the recording above are about 2 ms of CPU time
(``docs/vulkan.rst``, :ref:`vulkan-speed`). The passes of the options that are off are not recorded. :doc:`performance` says how to measure a
frame, and :doc:`simplifications` lists the passes that look unneeded, with an estimate of what each would save.

Reading order
-------------

A reader who wants the data flow reads this chapter and then the chapters in the order of the frame: :doc:`geometry`, :doc:`lighting`,
:doc:`reflections`, :doc:`global-illumination`, :doc:`media`, :doc:`ray-scene` (what every traced pass traces against), :doc:`temporal`,
:doc:`post` and :doc:`animation`. A reader who is debugging starts with :doc:`performance`, and a reader adding a pass with :doc:`new-pass`.

References
----------

The shape of the frame follows ``plans/RT-REALTIME-PARITY.md``, which took the stages of a reconstruction of a published game's pipeline as goals
for the Vulkan renderer. That reconstruction is `an article by its author <https://ben3d.ca/blog/gta-6-graphics-rendering-what-we-know-so-far>`__,
not a published pipeline, and the passes here are the engine's own. The bibliography (:doc:`bibliography`) holds the papers and talks the chapters
cite.
