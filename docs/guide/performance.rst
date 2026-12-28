.. _guide-performance:

Performance and debugging
=========================

.. rst-class:: introduction

A frame of the Vulkan device pass is 33 to 49 passes that read each other's textures. A defect in it shows as a wrong pixel, a slow frame or a lost device.
Timestamp queries and the pass profile measure a frame. The pass log names its passes and the debug targets read the textures between them. The software device
and the validation layer check it, and the audit's dump says what was happening when the driver takes the device away. The
:ref:`glossary <guide-glossary>` defines ray scene, tile lists and static store.

.. figure:: ../images/frame/hero.jpg
   :alt: The finished frame of the showcase hero view.

   ``hero.jpg``: the finished frame of the showcase hero, the view whose passes, targets and costs this chapter reads.

.. contents:: In this chapter
   :local:
   :depth: 1

.. _guide-performance-measure:

Measuring a frame
-----------------

.. _guide-performance-costs:

The three costs of a frame
~~~~~~~~~~~~~~~~~~~~~~~~~~

A frame costs the CPU thread that records it, then the GPU that runs it, and between them whatever waits. The thread walks the scene, plans the
shadows and the lights, and records each pass into a command buffer. The device submits the buffer and returns without waiting, and up to two
frames run while the next is recorded (:doc:`../vulkan`, "Using the device and the tracer directly"). The GPU then runs the passes in the order they were recorded.

Two numbers separate the costs. The interval between frames is what the player sees. The GPU time of a frame is the time from its first command
to its last. An interval close to the GPU time means the GPU is the limit, and an interval above it means the thread or a wait is. ``scripts/gpu_pass_profile.py``
prints both for the same run. The crane shot of ``oglc-showcase`` at 4K from 1080p, with every ray option and the bounce light on, ran at an interval of 36.4 ms with 35.6 ms of GPU time
(Radeon 8060S through Mesa 25.2, 2026-12-07, :ref:`vulkan-speed`). The GPU was the limit. The first measurement of any slow frame is which of the two it is.

The target is 60 frames a second, 16.6 ms of each. ``plans/VULKAN-GPU-TIME.md`` sets the goal for the showcase paths at 3840 by 2160 drawn from 1920 by 1080
at 16.6 ms of GPU time, with the slowest 1 per cent of frames at 33 ms. A frame at 3840 by 2160 has 8.29 million pixels and a frame at 1920 by 1080 has 2.07 million,
a ratio of 4. The temporal upscaler (:doc:`temporal <temporal>`) turns the first count into the second for every pass that runs at the render size.

.. _guide-performance-timestamps:

Timestamp queries
~~~~~~~~~~~~~~~~~

The GPU runs commands in parallel and out of order, so a CPU clock around a submission measures nothing useful. Vulkan gives the device a counter instead. A timestamp
query writes the counter into a query pool when every earlier command has reached a pipeline stage that the call names. The value is in ticks, and
``VkPhysicalDeviceLimits::timestampPeriod`` is the nanoseconds in a tick. A queue family that has ``timestampValidBits`` of 0 writes no timestamps
(Vulkan specification, "Timestamp Queries"). Two timestamps bracket a stretch of the frame, and the stretch takes

.. math::

   t_{\mathrm{ms}} = (\mathrm{ticks}_1 - \mathrm{ticks}_0)\; p_{\mathrm{ns}}\; 10^{-6}

where :math:`p_{\mathrm{ns}}` is the period. A queue family writes ``timestampValidBits`` of the 64 bits of a result, 36 on some Intel GPUs, and the bits above them are undefined.
Both values are masked to the valid bits before they are subtracted, and the counter wraps at that width, so the ticks are the difference modulo :math:`2^{\mathrm{bits}}`
(``timestamp_ticks`` in ``OpenGLContext/backends/vulkan/device.py``, used by the timers and by ``scripts/gpu_pass_profile.py``). The engine writes each stamp at ``BOTTOM_OF_PIPE``, the stage that completes after the earlier commands have finished:

.. literalinclude:: ../../OpenGLContext/backends/vulkan/frame.py
   :language: python
   :pyobject: _VulkanFrame.stamp
   :lineno-match:
   :caption: OpenGLContext/backends/vulkan/frame.py, _VulkanFrame.stamp

A stamp between two passes ends the first and starts the second. The time of a pass is therefore the time between the stamps around it, and it holds any wait the pass
makes for a barrier on the pass before. The profile's pass times add up to less than the frame's GPU time by the gaps between passes. A query result is read after the frame has run, so
a measurement arrives a frame or two after the frame it measures.

.. _guide-performance-timers:

The engine's timers
~~~~~~~~~~~~~~~~~~~

A pass that needs the GPU time of a stretch asks the device for a ``GpuTimer`` (``Device.create_timer`` in ``render/device.py``). The answer is None where the queue writes no timestamps.
A frame stamps index 0 before the passes, stamps index 1 after them and resolves the timer with a ``tag`` that says what the frame was drawn with. The next frames ``poll`` the timer, which
collects the measurement without waiting once the GPU has finished the frame:

.. literalinclude:: ../../OpenGLContext/backends/vulkan/queries.py
   :language: python
   :pyobject: _VulkanTimer._collect
   :lineno-match:
   :caption: OpenGLContext/backends/vulkan/queries.py, _VulkanTimer._collect

A timer holds one measurement at a time. While one is outstanding (``idle`` is false) the next frame is not timed. ``milliseconds`` holds the newest value, ``reading`` counts the values
read, and ``tag`` is the tag of the frame that produced the newest. Two passes use it:

* The volumetric fog times its three passes when ``DeviceFog.measure`` has been called, and reports ``DeviceFog.milliseconds``.
* ``quality.adapt='resolution'`` times the colour passes, the screen-space passes and the resolve, and passes each reading and the scale it was drawn at to the controller of :ref:`temporal-upscaling`.

.. literalinclude:: ../../OpenGLContext/passes/device/temporalresolve.py
   :language: python
   :start-at: timer.poll()
   :end-at: self._timing = float(self.driver.plan.effective_scale)
   :lineno-match:
   :caption: OpenGLContext/passes/device/temporalresolve.py, DeviceTemporal.start_timing

The tag is the scale. A reading that arrives after the scale has changed carries the old scale, and the controller leaves it out (``dynamicresolution.py``).
The GL passes have a timer of their own with the same name, ``passes/gputimer.GpuTimer``, over ``GL_TIME_ELAPSED`` queries in a ring. The two are different classes.

.. _guide-performance-profile:

The pass profile
~~~~~~~~~~~~~~~~

``scripts/gpu_pass_profile.py`` of openglcontext-raytrace-demo runs ``oglc-showcase`` (or ``garden_main`` or ``bridge_main`` of ``openglcontext_raytrace_demo``, chosen by ``GPU_PROFILE_MAIN``) with
timestamps written around every pass of the frame. It patches the device and does not change what the engine draws. Its parts:

* Each frame is given a query pool of 4096 timestamps, from a ring of four (``STAMPS``, ``RING``). The pool of a frame is read when the ring comes round to it.
* ``render_pass`` and ``compute_pass`` of the Vulkan frame are wrapped. A stamp is written before and after each pass.
* A pass is named ``recorder | first pipeline and target``: the module and function that opened it, the shader module and fragment entry of the first pipeline set
  (with its feature bits, specialisation constants, depth test and vertex entry), then the size and format of the first target, the count of extra attachments, ``clear`` or ``load``, and ``d`` for a depth attachment.
  A pass that sets no pipeline through the encoder is named ``(none)``.
* The passes named by ``GPU_PROFILE_DETAIL`` (by default ``encode_lit_gbuffer,encode_prepass``) get a stamp after every draw call and a pipeline statistics query.
  The query counts the assembled vertices, the vertex shader invocations, the clipped primitives and the fragment shader invocations of the pass.

After ``GPU_PROFILE_SETTLE`` seconds of frames (20) it measures ``GPU_PROFILE_SECONDS`` of them (20), prints the table, and writes the JSON. The report holds:

``frames``, ``frames_are``, ``gpu_ms``, ``gpu_median_ms``, ``gpu_p99_ms``
   The frames divided by, what they are, and the mean, median and 99th percentile of the GPU time from the first stamp of a frame to its last. Only frames that drew the view count: a frame that uploads or reads back has no detailed pass and is left out of the divisor. Where no pass matched ``GPU_PROFILE_DETAIL``, every frame read counts and ``frames_are`` says so.

``passes``
   For each name (the 70 slowest), the milliseconds of a frame and the number of passes of that name in a frame.

``calls``
   The same for the draw calls of the detailed passes, named by the pipelines they drew with (the 60 slowest).

``counts``
   For each detailed pass, the four statistics of a frame.

``mean_ms``, ``median_ms``, ``p99_ms``
   The interval between frames, from the clock of ``Context.OnDraw``.

The command from the script's docstring runs the hero path at 4K from 1080p with the ray options on:

.. code-block:: console

   flock /tmp/gpu.lock env OPENGLCONTEXT_API=vulkan OPENGLCONTEXT_SHADOW_METHOD=rays OPENGLCONTEXT_REFLECTIONS=rays \
       OPENGLCONTEXT_AO=rays OPENGLCONTEXT_TAA=taau OPENGLCONTEXT_RENDER_SCALE=0.5 \
       python scripts/gpu_pass_profile.py hero.json --size 3840x2160 --render-scale 0.5 --path hero --loop

A run takes the GPU for its length. Every process that benchmarks on a machine takes the same advisory lock (``flock`` on a file all of them name), so that two runs do not measure each other.
A number is also read beside another from the same session. On the Radeon 8060S the GPU shares its memory with the CPU, and what else the machine is doing moves a pass by tens of per cent
(``plans/VULKAN-GPU-TIME.md``). The plan compares two trees by the median of three runs of each, alternated inside one hold of the lock.

.. _guide-performance-table:

Reading a pass table
~~~~~~~~~~~~~~~~~~~~

``plans/VULKAN-GPU-TIME.md`` records the passes of the hero path with the global illumination off, drawn at 3840 by 2160 from 1920 by 1080 with every ray option on. Radeon 8060S through Mesa, 2026-12-08,
median of three runs, milliseconds of GPU time a frame, before and after the plan's changes to the lit pass, the bloom and the tile lists:

.. list-table::
   :header-rows: 1
   :widths: 56 22 22

   * - Pass
     - Before
     - After
   * - lit pass (colour and G-buffer)
     - 13.8
     - 6.4
   * - trace of the reflections
     - 11.6
     - 10.8
   * - sampled shadows
     - 3.9
     - 3.9
   * - resolves of the reflections
     - 2.1
     - 2.0
   * - applies of the corrections
     - 1.1
     - 1.1
   * - temporal resolve (4K)
     - 1.1
     - 1.0
   * - light selection
     - 1.0
     - 1.0
   * - bloom blur
     - 0.62
     - 0.28
   * - tile lists of the lights
     - 0.28
     - 0.04
   * - every pass
     - 39.3
     - 30.2

The table reads in three steps. The lit pass is 21 per cent of the 30.2 ms after the change (6.4 of 30.2). The trace of the reflections is 36 per cent (10.8 of 30.2), and it is a ray query pass,
which the plan leaves to ``RT-REALTIME-PARITY.md``. Of the 30 ms, 17 are ray passes and 13 are the rest. The plan's "Left for 16.6 ms" says a frame of 16.6 ms needs the ray passes cut by half and the lit pass at about 4 ms.

The example reads a report in the shape of the profile's JSON and prints the passes by time:

.. literalinclude:: examples/performance_profile.py
   :language: python
   :caption: docs/guide/examples/performance_profile.py
   :pyobject: ranked

Run it with ``python docs/guide/examples/performance_profile.py REPORT.json``. For each pass it prints the milliseconds, the share of ``gpu_ms``, and the running share of the passes up to it. A last line gives
what ``gpu_ms`` holds that no listed pass does (``unattributed``): the gaps between passes, and passes past the 70 the report keeps. ``by_recorder`` adds the passes of one recording function into one number. ``shading_rate`` divides the fragment shader invocations of a counted pass by the pixels of its target.
The plan counts 3.87 million invocations for the lit pass in a frame of 2.07 million pixels, a rate of 1.87, before the pass held the prepass depth read-only. It counts 1.95 million after, a rate of 0.94.
A rate above 1 is overdraw. ``encode_lit_gbuffer`` has a count because ``GPU_PROFILE_DETAIL`` names it. The test of the example (``tests/unit/tooling/test_guide_performance.py``) runs it on a small report with these numbers.

.. _guide-performance-hero:

A profile made for this guide
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The two reports below were made with ``scripts/gpu_pass_profile.py`` on 2026-12-08, on a Radeon 8060S through Mesa, at 3840 by 2160 drawn from 1920 by 1080
(``OPENGLCONTEXT_TAA=taau``, ``OPENGLCONTEXT_RENDER_SCALE=0.5``) with the ray shadows, reflections and occlusion on, over the looping camera path ``hero``, 12 seconds
after 12 seconds of settling, each pass's time being the mean over the frames that drew the view. The second adds ``--gi``, the traced bounce light. The reports are
``docs/guide/profiles/hero-off.json`` and ``hero-gi.json``. The camera moves along the path, so a pass's time is a mean over positions, and the two runs are not a paired
comparison: the lit pass takes 7.6 ms in one and 6.1 ms in the other because the frames each measured were at different places on the path. The figures also differ from
the plan's above, which are medians of three runs. The first report has 344 frames at 26.8 ms of GPU time and the second 304 frames at 27.4 ms.

.. code-block:: console

   $ python docs/guide/examples/performance_profile.py docs/guide/profiles/hero-off.json --top 8 | head -10
   frame 26.83 ms of GPU time over 344 frames
     7.611 ms  28.4%  28.4%  devicepass.encode_lit_gbuffer | (none) 1920x1080 rgba16float +6 load d
     4.276 ms  15.9%  44.3%  fullscreenpass.run | :trace_fragment z- vs=screen_vertex 960x540 rgba16float +0 clear
     3.184 ms  11.9%  56.2%  fullscreenpass.run | :sample_fragment z- vs=screen_vertex 960x540 rgba16float +1 clear
     2.065 ms   7.7%  63.9%  fullscreenpass.run | :resolve_fragment z- vs=screen_vertex 960x540 rgba16float +0 clear
     1.399 ms   5.2%  69.1%  lightselection.run | compute +0 clear
     1.195 ms   4.5%  73.5%  temporalresolve.resolve | :resolve_fragment z- vs=screen_vertex 3840x2160 rgba16float +0 clear
     1.079 ms   4.0%  77.6%  fullscreenpass.run | :apply_fragment z- vs=screen_vertex 1920x1080 rgba16float +0 clear
     0.822 ms   3.1%  80.6%  fullscreenpass.run | :trace_fragment z- vs=screen_vertex 960x540 rgba8unorm +0 clear
     0.471 ms   1.8%  between the passes and in the passes left out

A profile names a pass by its recording function and its first pipeline, so passes of different modules share a name. The size and format tell them apart: the
``rgba16float`` trace at 960 by 540 is the reflections' (the bounce light's is the same size and format, which is why the report with ``--gi`` lists two of them,
6.5 ms together), the ``rgba8unorm`` trace is the occlusion's, the ``960x540 +1`` pass is the sampled shadows, and the two ``resolve`` passes are the reflections' filter
and the occlusion's. With the bounce light on, the same report lists four resolves (2.0 ms): the reflections', the occlusion's and the bounce light's two strides.
The cache's passes are small: the cache 0.89 ms, its lights 0.16 ms and its links 0.005 ms, the last because it runs only while the window or the scene changes.

The lit pass is the largest pass in both reports (7.6 and 6.1 ms, 28 and 22 per cent), and the screen-space and ray passes are most of the rest. The second report
lists 31 distinct pass names and 59.5 recorded passes a frame on average, which counts the shadow-map passes of the posed figures and the nine reduce passes of the
depth pyramid; :doc:`simplifications` weighs a pass's recording cost beside its GPU time for that reason.

.. _guide-performance-bench:

Timing a town and a crowd
~~~~~~~~~~~~~~~~~~~~~~~~~

``scripts/frame_bench.py`` prints the CPU time, the GPU time and the cost of each stage of a frame for a streamed town and for a street of animated figures, on GL and on Vulkan,
offscreen, at 1920 by 1080 and 3840 by 2160, with the quality ladder pinned and free. Each measurement is a process of its own that draws for ``--settle`` seconds (30), times
``--seconds`` of frames (10, and at least ``--min-frames``, 30) and exits.

.. code-block:: console

   $ python scripts/frame_bench.py town --town DIR                  # 5 cameras x 2 APIs x 2 sizes x 2 ladders = 40 measurements
   $ python scripts/frame_bench.py crowd                            # 0, 100, 200 and 400 figures, same matrix
   $ python scripts/frame_bench.py all --town DIR --out run.jsonl   # both, one JSON line a measurement
   $ python scripts/frame_bench.py town --town DIR --apis vulkan --sizes 3840x2160 --ladders pinned --cameras lane,ring --passes
   $ python scripts/frame_bench.py all --town DIR --list            # what would run
   $ python scripts/frame_bench.py all --town DIR --quick           # settle 6 s, a trial of the command
   $ python scripts/frame_bench.py scene --model scene.glb --view-args="--no-cameras --eye 1,2,3 --look-at 4,5,6" --grids off   # any glTF file, at a fixed pose

``--town`` names a baked 3D Tiles town: a folder holding ``tileset.json`` and ``cameras.json``, which maps a camera's name to ``{"eye": [x, y, z], "target": [x, y, z]}``.
``$OPENGLCONTEXT_BENCH_TOWN`` supplies it where the option is absent. The cameras are ``lane``, ``ring``, ``fields``, ``wood`` and ``hearth``
(``--cameras``). Two machines compare only if they draw the same bytes. The run's header prints the first 12 digits of the SHA-256 of the town's ``tileset.json``, and
``frame_bench.py manifest`` compares a whole folder with a manifest.

``scripts/triangle_budget.py --town DIR --camera lane`` reads the town's ``tileset.json``, selects the tiles the viewer draws from the camera by screen-space error (a folder with no
``tileset.json`` is every file in ``tiles/``) and prints how many triangles the camera's frustum holds, how many of them face the camera, and how
many pixels of area they project: the triangles under 1, 4 and 16 square pixels, and the count and median size at 0 to 20, 20 to 40, 40 to 80, 80 to 160 and beyond 160 m. A node with
``MSFT_lod`` counts at the level the camera chooses for it, and the last line says how many chains drew each level. It needs no GL.
``--fov``, ``--size`` and ``--skip NAME`` (a tile whose file name holds the text is left out) change the view. A mesh whose triangles are mostly under 4 square pixels at the distance it is drawn
from has more triangles than a level of detail for that distance needs.

.. _guide-performance-bench-town:

Baking the hero town
^^^^^^^^^^^^^^^^^^^^

The hero town is the gate lane of ``openglcontext-towns``, branch ``hero-night`` at commit ``6b63a0a``. A bake of one commit gives the same bytes on every run, whatever the hash seed or the
number of processes, when it reads the same texture files. The texture files are not all downloadable: 363 of the 960 the bake looks at are pictures made for the hero buildings, so they travel
as one archive, ``towns-textures-hero.tar`` (960 files, 276,604,496 bytes, SHA-256 ``40897525cb13006e220d24af98ca7e4830f17f983dc9d4b6908adf57b7294ce2``).

.. code-block:: console

   $ git clone -b hero-night https://github.com/mcfletch/openglcontext-towns && git -C openglcontext-towns checkout 6b63a0a
   $ pip install numpy pillow opengl_extrusions                 # what the generator imports besides the engine
   $ mkdir textures trees && tar -C textures -xf towns-textures-hero.tar && tar -C trees -xf towns-grass-cards.tar
   $ python scripts/frame_bench.py manifest textures --check towns-textures-hero.manifest
   $ python scripts/frame_bench.py manifest trees --check towns-grass-cards.manifest
   $ export PYTHONPATH=<engine checkout>:<PyOpenGL checkout>:<PyOpenGL checkout>/accelerate:openglcontext-towns/src
   $ export OPENGLCONTEXT_TOWNS_TEXTURES=$PWD/textures OPENGLCONTEXT_TOWNS_TREES=$PWD/trees
   $ python -m openglcontext_towns.herotown.cli slice town            # 80 to 100 s on a 32-thread desktop; writes town/
   $ python scripts/frame_bench.py manifest town --check slice-6b63a0a.manifest

The meadow's four grass cards (``grass_medium_*_card.png``, CC0, 818,082 bytes; ``towns-grass-cards.tar`` has SHA-256 ``fe366e0dc08edac2fec455d94536deff61231fdbe5b9bb2ad8723a88c37ffbfb``) are read from
``$OPENGLCONTEXT_TOWNS_TREES``, or where it is not set from the assets of the ``openglcontext_forest_demo`` package, which an engine-only machine does not have. A bake without them has 204 files and
602,220,741 bytes, with no grass textures and smaller ``land``, ``road``, ``deep-road`` and ``fields-*`` tiles, and says nothing; from openglcontext-towns ``4b26768`` ``slice`` refuses to run
without them (``--trees DIR`` names the folder, ``--allow-missing-inputs`` bakes without). The plants folder (``$OPENGLCONTEXT_TOWNS_PLANTS``) and the component cache
(``$OPENGLCONTEXT_TOWNS_COMPONENTS``, 31 GB on flint) do not change the slice: bakes with no plants and with an empty component cache are the same bytes.

A correct bake is 208 files and 615,539,904 bytes, and ``tileset.json`` is 7,517 bytes with SHA-256 ``ed9769594ca3e462f87152b19ba99da6a02c77f5806fca4df52931b0e55afebf``. ``--check`` names each
file whose bytes differ, are missing or are extra. The manifests are text files with a line ``sha256  size  path`` for each file. The Pillow, NumPy and engine versions go into the bytes of
a PNG, a JPEG and a glTF writer's output, so a difference that ``--check`` names is the first thing to read with ``pip list``. Before engine commit ``b7a71745``, Windows wrote ``tileset.json`` and
``cameras.json`` with CRLF line ends (7,994 and 1,533 bytes where the files are 7,517 and 1,376); ``atomicfiles.write_text`` now writes the text's own line ends on every platform.

Then ``python scripts/frame_bench.py town --town town``.

The scene is drawn with the settings of the hero town's slice view: volumetric fog, weather, bloom, ray occlusion, screen-space reflections, and temporal upscaling from half the size.
A pinned ladder sets ``OPENGLCONTEXT_QUALITY_TARGET_MS=100``, so the ladder keeps the full render scale and every option. A free ladder leaves the target at 15 ms, and the
ladder lowers the render scale and the options to hold it; the ``rung`` column names where it settled. A GL context takes the slice settings it implements.

Each table has one line a camera (or figure count) and API, in milliseconds a frame:

.. list-table::
   :header-rows: 1
   :widths: 12 88

   * - Column
     - Meaning
   * - ``frame``
     - The median interval between frames. On Vulkan the device runs frames while the next is recorded, so it is the larger of the CPU and GPU times. On GL it is ``OnDraw`` plus the wait for
       the GPU, since an offscreen context has no swap to pace it and the measurement ends each frame in ``glFinish``, so the CPU and the GPU do not overlap in it. ``FRAME_BENCH_GL_PIPELINE=2`` (the
       ``pipeline-2`` and ``pipeline-3`` ablations) leaves that many frames in flight behind fences, as a swapping window does, and ``frame`` is then the larger of the two times where the frame has no wait of its own.
       It reads one GPU time a frame and cannot be combined with ``--passes`` or ``--draws``. ``FRAME_BENCH_STDERR_DIR=DIR`` keeps each worker's standard error as ``DIR/<case>.stderr``, where a driver's own report (Mesa's ``INTEL_DEBUG=fs``) is.
   * - ``cpu``
     - The CPU time of the process in a frame, all threads. In the crowd tables it is the update and the draw on the main thread.
   * - ``draw``
     - The time ``Context.OnDraw`` holds the main thread.
   * - ``gpu``, ``gpu p95``
     - The median and 95th percentile of the GPU time from a frame's first command to its last. On GL it is a timestamp pair around ``OnDraw``. On Vulkan it is the quality ladder's timer.
   * - ``bound``
     - The larger of ``cpu`` and ``gpu``, the frame time a pipelined run reaches. 60 frames a second needs it under 16.6.

Under each table the stages list the main-thread time of the pass's methods, largest first. They are inclusive and overlap: ``prepare`` contains ``prepare_part``. With ``--passes`` each case
runs a second time with a GPU timestamp pair around every screen-space and compute pass and every encoder that records a whole pass (Vulkan), or around each stage (GL), and the passes
are listed by time. The stamps add a little to the frame, so the ``gpu`` of the ``--passes`` run is not the one in the table. On Vulkan an ``encode_`` row includes the screen passes it records.

Run it with PyOpenGL's accelerators loaded (``OpenGL_accelerate`` importable). Without them a frame's CPU time is 15 to 20 per cent higher, and the table's title says when they were not loaded.
The title also names the engine checkout that was drawn, so two trees are compared by putting each first on ``PYTHONPATH``.

A run holds the file named by ``--lock`` (``/tmp/gpu.lock`` where the platform has file locks; ``--lock ''`` for none) so measurements on one machine never overlap, and waits up to ``--busy-wait``
seconds (60) for the GPU to read 5 per cent busy or less, from ``gpu_busy_percent`` on a Linux AMD card or ``nvidia-smi``. Each JSON line in ``--out`` records the reading before it. Vulkan draws on its
own offscreen window system. GL draws through EGL on Linux with no display and through a WGL pbuffer on Windows, so nothing opens a window.

The crowd is ``tests/helpers/_crowd_street_harness.py``: 120 m of lamp-lit lane between two rows of houses, 60 lamps, a moon, and a population of walking and standing figures. The harness takes
``slice=1 ladder=1`` from the command. Its other options (``lamps=``, ``length=``, ``without=``) are in its docstring.

A glTF research scene is timed with ``scene``, which draws it as ``oglc-gltf-regression`` does (``--scenes``, default ``ResearchKitchen``) and, on GL, with the engine's scene probe grid
off, on or on with four probes a lookup (``--grids off,on,tetra``). A grid starts empty and fills a few probes a frame: ``--fill SECONDS`` waits at most that long for it to hold every
probe before timing, and the row's ``drawn`` column then gives the seconds it took and the milliseconds a capture cost. Vulkan has no scene grid, so it gets one case a scene.

.. code-block:: console

   $ python scripts/frame_bench.py scene --apis gl --sizes 1920x1080 --grids off,on,tetra --fill 240

Timing starts once ``--settle`` seconds have passed and the scene has drawn ``--quiet-frames`` frames (120) in a row in which no shape state changed (``shapestate.generation``), so a town still
streaming in, with its plans being made again, is not timed. A scene that never goes quiet is timed three settle times later; the report's ``quiet`` says whether it did and ``settled_s`` when timing began.
``--quiet-frames 0`` times at the settle time.

``ablate`` measures one town camera (``--cameras``, ``fields`` by default) once with the slice settings and once for each change in ``ABLATIONS`` (``--ablations`` names some of them),
on GL at 1920x1080 unless ``--apis`` and ``--sizes`` say otherwise, with the ladder pinned. Each change is one or two environment variables: a cap of 1, 4 or 10 lights, no shadows, no
image-based light, no bloom, fog, weather, screen-space reflections, temporal upscaling (which also draws at the full size), probe grid, order-independent transparency,
transmission or multisampling, the depth prepass on (``prepass``, and ``prepass-no-cutouts`` with the alpha-masked surfaces left to the lit pass), the opaque depth copied by ``glCopyTexSubImage2D`` (``opaque-depth-copy``), every shader feature compiled in, and the debug views that stop the lit shader after the albedo, the direct diffuse term or the
ambient diffuse term. ``bare`` makes the changes of the options together, which includes drawing at the full size, so it is compared with ``no-taau`` and not with ``baseline``.
Four more change what is read or drawn: ``lod-bias+2`` samples every mipmapped texture two levels coarser, ``white-textures`` gives every 2D texture that receives an image one white texel
(the maps cost their fetch and not their memory), ``hide-ground`` and ``hide-vegetation`` (and both together) leave out the lit draws of the shapes whose names match a pattern, and ``hide-sky``
draws a black background. Two change the lit shader's source: ``flat-shader`` ends it after the base colour read and the alpha test, so a draw costs its fetch, its test and its fill
and no lighting, and ``no-discard`` leaves every ``discard`` out, so that no draw has one (a cutout card then draws as a solid quad; the opaque draws are what it measures). ``no-normal-map``, ``no-metal-rough-map``, ``no-occlusion-map`` and ``no-emissive-map`` have the lit shader read none of that map, and ``no-pbr-maps`` none of the four, so that the difference is the fetch of the maps and what the shader does with them. The patterns (``GROUND`` and ``VEGETATION`` in the script) match the shape names of the hero town's bake; a ``FRAME_BENCH_HIDE`` pattern in the environment hides
another set. The table gives each variant's GPU time and its difference from ``baseline``, so the largest negative number is
the cost of the setting it removed. A variant that fails prints ``FAILED`` and a row of dashes.
With ``--passes`` each variant runs a second time with the GPU timestamps, and the passes and stages of each are listed after the table, so that the cost an ablation removes can be placed in a pass.
A driver that holds commands until a batch is full executes a stamp when its batch is sent, and a stage that issues no GPU work then reads as the CPU time until the next batch.
``stamps-flush`` (``FRAME_BENCH_STAMP_SYNC=flush``) sends the commands after each stamp, and ``stamps-finish`` (``finish``) also waits for the GPU at each stage boundary; the spans of a ``--passes`` run with either are each stage's own GPU time, and the frame is longer by the waits.
``rasterizer-discard`` makes the opaque draws with ``GL_RASTERIZER_DISCARD`` on: a frame that keeps its time is bound by the CPU issuing the draws.

Edits of the lit shader name a part of its work. Each ``end-`` edit ends the shader after a stage and writes a colour that depends on what the stage computed
(``end-normal``: the material and the normal; ``end-lights``: the light loop; ``end-ambient``: the environment light; ``end-compose``: before the exposure), so the difference
between two of them is the cost of the stage between. ``lights-walk`` leaves the light loop with no reflection lobes, ``no-shadow-reads`` gives every light a shadow factor of 1,
``eager-shadows`` and ``lazy-shadows`` set ``shadowing.mapReads`` (:ref:`shadow-reads`), ``shadow-1tap`` reads one tap of each shadow map, ``shadow-cascade-0`` reads a directional light's finest cascade for every fragment, ``shadow-unrolled`` writes each shadow slot out in the lit program in place of the loop over the slots, ``pcf-loop`` filters a hard shadow's 3x3 kernel with the variable loop in place of the unrolled one, ``early-shadows`` resolves the eager shadow slots before the material's maps and the lobes are worked out, in place of just before the light walk, ``no-ripple`` leaves out the water's ripple, ``const-hdr`` leaves out the inverse tone curves of a frame written for the bloom composite, ``material-direct`` reads the material's block where a factor is used and not into a record of the shader's own when it starts, and
``no-zone-probes`` puts every draw outside every zone. ``const-modes`` and ``const-lightmap`` make the macros of the specular-glossiness, baked-light, volume-scatter, displayed and
lightmap modes constants, and ``const-all`` makes those and ``no-ripple`` together, which is the work a program with none of them leaves out. ``prepass-auto`` runs
``drawing.depthPrepass='auto'`` (:ref:`depth-prepass-auto`), and the report gives the form it chose (``prepass_arm``) and what each form cost in its last trial (``prepass_costs``).
``vertex-lit-cutouts`` and ``vertex-lit-all`` run ``drawing.vertexLighting`` (:ref:`vertex-lit`).

With ``--passes`` on GL, the passes of a report also list the stretches of the frame no stage covers as ``gap A > B`` (the stamp before and the stamp after; ``frame start`` and
``frame end`` at the ends) and their sum as ``unstamped``. A stretch is GPU time between two stamped stages: work the stage list does not name, or the GPU waiting for the CPU
to submit the next stage. The GL stage stamps include ``prepareViews``, ``clearUncovered``, ``iblPrepare``, ``beginTemporalDraw``, ``beginMotion``, ``_drawBackground``, ``renderShared``,
``selectRenderViews``, ``submitAsyncPicks`` and ``processPickEventsFromBuffer``.

A driver that holds commands until a batch is full executes a timestamp when its batch is sent. A stage that issues no GPU work (``beginMotion``) then reads as the CPU time until the next batch, and
``gap frame start > prepareViews`` as the CPU time before the first one. The CPU stages of a GL report include ``frame start > prepareViews`` (from the start of ``OnDraw`` to the call of
``prepareViews``) and the calls before it (``DoEventCascade``, ``setCurrent``, ``getPickEvents``, ``prepareLightClusters``, ``prepareShadowReads``), which is the figure to compare with those two rows.

A report of a frame with shadow maps carries ``shadows``: each slot's kind and cascade count, the map's side in texels, whether the filter is soft and the order the programs read the maps in (``reads``).

A report carries ``lit_programs``: the parts of each lit program the pass made, in the order it made them, and whether it compiled.

A report of a scene that lists its lights by cell (:ref:`many-lights`) carries ``light_grid``: the cell's side in metres, the lights every fragment walks (``everywhere``), the buckets that list a light, and the lights a bucket lists (mean, median, 95th percentile, maximum).

``FRAME_BENCH_PROFILE=N`` in the environment runs ``cProfile`` over the timed frames of a GL case and adds ``cpu_profile`` to the report: the ``N`` functions with the most time of their own,
with milliseconds and calls a frame, in the JSON and, with ``--passes``, under the stages. It answers where the main thread's time goes inside a stage; the profiler's own cost makes the frame times of that run
larger, so the numbers of a profiled run are compared with each other and not with the table.

.. code-block:: console

   $ python scripts/frame_bench.py ablate --town DIR --cameras fields
   $ python scripts/frame_bench.py ablate --town DIR --apis gl,vulkan --ablations baseline,lights-4,no-shadows,no-taau

``--draws`` runs each GL town case once more with a GPU timestamp pair around each draw of the lit pass of the main view, and lists the largest by the median of their frames (``--top``, 15).
A row gives the draw's milliseconds, its triangles, the share of the screen its mesh's bounding box covers, the number of maps its material reads and their memory in MiB (four bytes a texel
and a third again for the mip levels), the shape's name and the lit program's features. Where the driver counts fragment shader invocations (``GL_ARB_pipeline_statistics_query``, core in 4.6) a row
also has the fragments the draw ran, those in screens (fragments over the frame's pixels) and the nanoseconds a fragment took, which separates a draw that shades many fragments from one that
shades each slowly; the same draw's fragments on two machines say whether one of them rejects hidden fragments before it shades them. The header line gives the sum over the draws against the lit pass and the frame. The sum is below the pass
where the GPU idles between draws. The pass is drawn as usual except that the draws of pooled meshes are made as they are asked for and not held to be made together. Every GL report also has
``gpu_memory``, the card's video memory in use and the evictions since it was created, from ``GL_NVX_gpu_memory_info`` where the driver has it; ``memory_start`` is the same when timing began, so
evictions during the timed frames are the difference.

.. code-block:: console

   $ python scripts/frame_bench.py town --town DIR --apis gl --sizes 1920x1080 --ladders pinned --cameras fields,lane --draws --top 40

.. _guide-performance-sweep:

The demo commands on each API
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``scripts/demo_sweep.py`` runs the ``oglc-*`` demo commands offscreen on OpenGL, OpenGL ES, Vulkan and Vulkan with traced shadows,
reflections, occlusion and bounce light (``rays``), and prints the frames a second of each at 1920 by 1080:

.. code-block:: console

   $ python scripts/demo_sweep.py run --out sweep
   $ python scripts/demo_sweep.py run --out sweep --demos lod,cloth --modes vulkan,rays
   $ python scripts/demo_sweep.py run --out sweep --demos "" --demo "forest=openglcontext_forest_demo.run"   # another project's
   $ python scripts/demo_sweep.py run --out sweep --demos "" --demo "fog=some.demo --api {api}"   # one that takes its API as an option
   $ python scripts/demo_sweep.py report sweep

The rate is what the demo's own loop sustains with no display to pace it, at full quality. A row marked ``!`` logged errors, ``blank``
drew a picture of one colour and ``FAILED`` gave no measurement; the reasons follow the table. A demo that drew with another API than
the one asked for is ``FAILED``, and a lost device and the messages of Vulkan's validation layer count as errors. The directory holds the picture and
the output of each measurement, and ``results.jsonl``.

Scenes that vary one thing
~~~~~~~~~~~~~~~~~~~~~~~~~~

``scripts/scene_sweep.py`` draws generated scenes that differ from a reference in one structural property and prints the frame, CPU and GPU time of each. The reference is 400 spheres of
192 triangles on a ground plane, under one directional light that casts no shadow, seen from one camera that sways by half a metre, with every screen-space pass off. An axis changes one
setting of that scene. The scene is made from seeded generators and is the same on every machine, so two engine checkouts, two APIs or two machines compare scene for scene.

.. code-block:: console

   $ python scripts/scene_sweep.py list                                              # every scene and what it changes
   $ python scripts/scene_sweep.py run --axes unique,lights --apis gl,vulkan --out run.jsonl
   $ python scripts/scene_sweep.py run --scenes lights/point64,shadows/spot4 --apis gl --out some.jsonl   # named scenes only
   $ python scripts/scene_sweep.py run --tree base=OLD:PYOPENGL --tree head=NEW:PYOPENGL --repeats 3 --out ab.jsonl
   $ python scripts/scene_sweep.py report ab.jsonl --key cpu                         # a table of one field: trees side by side

.. list-table::
   :header-rows: 1
   :widths: 14 86

   * - Axis
     - Scenes
   * - ``camera``
     - ``sway`` and ``still``: a camera that moves every frame and one that does not.
   * - ``unique``
     - 1000 shapes of 96 triangles drawn from 1, 10, 100 and 1000 meshes (``u1`` to ``u1000``). A mesh is a sphere of its own radius profile, so the meshes share no vertex data. ``u1000-static`` marks the 1000 meshes ``static``, as a loaded document's are.
   * - ``size``
     - 96,000 triangles as 8000 shapes of 12, 1000 of 96, 100 of 960 and 10 of 9600 (``t12`` to ``t9600``).
   * - ``lights``
     - 0, 1, 4, 16 and 64 point lights, 1, 4, 16 and 64 spot lights, and 1 and 4 directional lights, none casting shadows. Their reach is 22 m of a field 30 m across; ``point64-near`` and ``spot64-near`` reach 4 m.
   * - ``shadows``
     - Shadow-casting lights: one directional (``sun1``), one to sixteen point lights, four spot lights, the same with 100 shapes moving (``-moving100``), and ``default-point1``, a point light with the engine's own shadow setting.
   * - ``transparency``
     - 0, 10 and 50 per cent of the shapes alpha-blended (``blend``), and 10 and 50 per cent alpha-masked cut-outs (``mask``).
   * - ``materials``
     - 1, 10, 100 and 1000 materials (``m``), and the same with a 64 by 64 colour texture each (``tex``; ``tex1000-static`` with ``static`` meshes).
   * - ``moving``
     - 0, 10, 100 and 400 shapes whose ``translation`` is set every frame.
   * - ``figures``
     - 1, 10, 50 and 200 skinned figures of four joints, each playing its idle clip, among 100 shapes.
   * - ``particles``
     - 1, 10 and 50 fire emitters of 256 particles (``e1``, ``e10``, ``e50``), one of 5000 and ten of 2000.
   * - ``overdraw``
     - 4 and 16 opaque and 4, 16 and 64 blended full-screen layers (``opaque4``, ``blend64``), and ``room``: six walls round the field with the camera inside.
   * - ``tiny``
     - One cube and one light (``cube``), and the same with the engine's own shadow setting (``cube-shadows``): the cost of a frame with nothing in it.
   * - ``reflections``
     - One and four planar mirrors, an explicit ``LightProbeGrid`` node, and the engine's scene probe grid (``OPENGLCONTEXT_SCENE_PROBE_GRID``), timed after ``--settle`` seconds: see :ref:`probegrid-scene` for the length of the fill.
   * - ``screen``
     - The tiny scene with no screen-space pass, with each of ``ssr``, ``ao``, ``bloom``, ``taa`` and ``taau`` and with the four together (``all``), and the reference field with all of them (``all-field``).

Everything not named is the engine's default, so a default that differs between two checkouts shows in the table. ``--settle`` seconds (6) of frames are drawn, then ``--seconds`` (5, at
least ``--min-frames``, 60) are timed in blocks of ten that end in a wait for the GPU. The quality ladder is pinned (``OPENGLCONTEXT_QUALITY_TARGET_MS=100``). A GL measurement draws through
EGL on Linux and a pbuffer on Windows; Vulkan draws on its own offscreen window system. Each measurement is a process, run in each ``--tree`` in turn for each of ``--repeats``, and holds
``--lock`` (``/tmp/gpu.lock``) after waiting up to ``--busy-wait`` seconds for the GPU to read idle. ``--tree LABEL=PATH[:PATH...]`` is a ``PYTHONPATH``: the engine checkout first, then PyOpenGL
and the other projects it needs. ``--capture-dir DIR`` writes the last frame of each case as a PNG, to check what a scene draws.

``--out`` appends one JSON object a measurement. All times are milliseconds a frame.

.. list-table::
   :header-rows: 1
   :widths: 20 80

   * - Field
     - Meaning
   * - ``tree``, ``axis``, ``label``, ``api``, ``size``, ``repeat``
     - What was measured, and which repetition of it.
   * - ``frame``, ``frame_min``, ``frame_max``, ``frame_p90``
     - The median, smallest, largest and 90th percentile of the time per frame of the blocks of ten, which end in a wait for the GPU: what the update and the draw sustain.
   * - ``cpu``
     - The CPU time of the process in a frame, all threads.
   * - ``draw``, ``update``
     - The main thread's time in ``Context.OnDraw`` and in the scene's own per-frame update (moving shapes, figures, the camera), medians.
   * - ``gpu``, ``gpu_p95``
     - The median and 95th percentile of the GPU time of the update and the draw. Absent where the device has no timer.
   * - ``counts``
     - ``renderStats`` of the last frame: ``shapes``, ``draws``, ``instances``, ``instanceGroups``.
   * - ``scene``
     - What was built: ``shapes``, ``triangles``, ``unique``, ``moving``, ``figures``.
   * - ``startup_s``, ``first_frame_s``
     - Seconds from the start of the worker to the end of the first frame, and the first frame's own time (compiles, uploads and the first frame's plans).
   * - ``import_s``, ``build_s``, ``context_s``
     - The engine's import, the scene's construction and the context's creation, in seconds.
   * - ``compiled_shaders``, ``linked_programs``
     - GL calls of ``glCompileShader`` and ``glLinkProgram`` after the context is made, to the end. A program loaded from the program cache is not linked, so ``--env OPENGLCONTEXT_PROGRAM_CACHE=0`` counts every program. Vulkan reports 0.
   * - ``gpu_device``, ``engine``, ``gpu_busy_before``, ``seconds_taken``
     - The device's name, the engine checkout drawn, the GPU's busy reading before the run (per cent) and the process's wall time.
   * - ``error``
     - Present instead of the timings where the process ended without a report: its exit code and the last lines of its output.

``report FILE`` prints the median of one field (``--key``, ``frame`` by default) of each tree's repeats for every scene and API, and the change of each later tree from the first.

.. _guide-performance-fixed:

The cost of a frame with nothing in it
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A frame of one cube and one light (``tiny/cube``) is about 0.6 ms of CPU time on a GL context, all of it fixed cost that every scene pays. A pass reads each
``ContextDefinition`` option once a frame and keeps the answer in the frame's state (``FlatPass.frameAnswer``, ``passes/framestate.py``), which is dropped when the frame ends: ``shadows``,
``maximumLights``, ``instancing``, ``gi.sceneProbeGrid``, whether the scene has a headlight and the lighting rules of the scene are each worked out once. Code that reads an option in a loop
or in each of several stages of a frame asks ``frameAnswer(key, work)`` instead. ``tests/unit/tooling/test_frame_cost_empty.py`` holds a still frame of a cube and a light to 49 reads of
``renderoptions._value`` and one ask for the headlight, and a scene whose lights fit the slots counts none of them for listing.

A scene of more than 8 lights places the camera and the lights' grid with one matrix inverse each frame (``numpy.linalg.inv``, ``passes/lightclusterpass.py``), and the slots of the lamps nearest the
camera are written to the light block together (``frameblocks.writing_lights``) and uploaded once. ``tests/unit/tooling/test_frame_cost_lights.py`` holds a frame of listed lights to no pseudo-inverse and a frame
that moves 16 lights to 3 writes of the block.

.. _guide-performance-cpu:

Recording cost
~~~~~~~~~~~~~~

Each render or compute pass costs the recording thread about 45 microseconds, whatever it draws: its barriers, attachments and bind groups (:ref:`vulkan-speed`, "The passes of a frame"). The hero frame records
33 passes with the bounce light off and 49 with it on, which is about 1.5 and 2.2 ms of the thread. The second pass over the showcase's CPU frame in ``plans/rust-engine.md`` (2026-12-08) lists 41 passes at 45 microseconds
in a CPU frame of 28 to 30 ms. Beside them it lists the ray scene's placement of moving shapes (2.2 ms), the shadow maps of posed figures (2.2 ms) and 116 single draws (1.2 ms).
A pass added to a frame costs the CPU frame before it costs the GPU. A pass that does little (a clear, a one-texel copy) still costs the 45 microseconds, and an empty pass costs the GPU 30 microseconds
(the plan's measurement of barriers).

.. _guide-performance-scaling:

What scales with what
~~~~~~~~~~~~~~~~~~~~~

A cost scales with a count, and the first question about a slow pass is which count. The counts of the engine, with a measurement of each from the plans (Radeon 8060S, 2026-12-08 unless stated):

.. list-table::
   :header-rows: 1
   :widths: 18 40 42

   * - Count
     - Passes that scale with it
     - What the plans measured
   * - Render pixels
     - The prepass, the lit pass, the G-buffer, the screen-space passes at the render size, the applies of the corrections. Half-size passes (the traced samples, the filters) scale with a quarter of them.
     - 4K from 1080p draws 2.07 million pixels a frame. The lit pass takes the time of its fragment stage, 6.4 ms for 1.95 million invocations.
   * - Output pixels
     - The temporal resolve, the bloom composite and the overlay. The bloom's bright pass and blur run at half of them.
     - The resolve at 4K takes 1.1 ms, with the bloom's bright pass in it. The bloom's blur takes 0.3 ms and its composite 0.4 ms.
   * - Lights reaching a pixel
     - The lit pass, the light selection, the shadow mask, the sampled shadows.
     - A light that reaches a pixel costs the lit pass 0.5 to 1 ms at 1920 by 1080 (:ref:`vulkan-speed`). With the selection each pixel shades the 8 strongest lights, 4 chosen and the lights with a ray: 44.7 reach each pixel of the hero view.
   * - Lights in the scene
     - The tile lists and the light selection, and the CPU's light rows.
     - The hero has 40 light nodes and 414 point lights of emissive shapes. Its tile lists take 0.04 ms and its light selection 1.0 ms.
   * - Shapes and draws
     - The CPU recording, then the vertex stage and the number of quads the rasteriser shades.
     - The hero's 685,000 triangles cover 2.07 million pixels, 3 each, so most quads of 4 invocations are shared by two triangles or leave lanes idle (``plans/VULKAN-GPU-TIME.md``).
   * - Rays
     - The traced shadows, reflections, occlusion and bounce light: pixels traced times rays for each pixel times the cost of a ray through the scene.
     - The trace of the reflections takes 10.8 ms and the sampled shadows 3.9 ms. The traced bounce light costs about 27 ms at 4K from 1080p (the help text of ``oglc-showcase --gi``).

A change that moves one count moves the passes of its row, so one run answers a hypothesis. Draw at half the render scale and see which passes fall to a quarter.
The passes that stay where they were scale with something else.

.. _guide-performance-see:

Seeing a frame
--------------

A timing says which pass is slow. A picture says which pass is wrong. The engine provides two views of a frame: the list of its passes, and the textures the passes leave.

.. _guide-performance-passlog:

The pass log
~~~~~~~~~~~~

``OpenGLContext.debug.passlog.PassLog`` watches a device and keeps one ``PassRecord`` for each pass of each frame it begins, the eight most recent frames. It replaces ``begin_frame``, ``create_pipeline`` and ``create_compute_pipeline`` on the
device it is attached to, and ``detach`` puts them back. A record holds:

.. literalinclude:: ../../OpenGLContext/debug/passlog.py
   :language: python
   :pyobject: PassRecord
   :lineno-match:
   :caption: OpenGLContext/debug/passlog.py, PassRecord

``recorder`` is the module and function that opened the pass (``devicepass.encode_prepass``), found from the Python stack past helpers that only open passes. ``program`` is the shader module and entry (fragment or compute) of the first
pipeline the pass set (``rt_shadow_mask:mask_compute``), known for pipelines made after the log was attached. ``name`` is the program where there is one, and the recorder otherwise.
With the native recorder installed (``native/render_core``), the lit passes name no program. They record their draws in bulk from plans that hold a pipeline each (``draw_runs`` and ``draw_meshes`` of the encoder) and make no ``set_pipeline`` call on the encoder, so the log has no first pipeline
to name. A pass named by its recorder is a pass of many pipelines. Without the recorder each draw sets its own pipeline, and a lit pass is named by the first.

The example attaches a log to a small scene and prints the frame:

.. literalinclude:: examples/performance_passes.py
   :language: python
   :caption: docs/guide/examples/performance_passes.py
   :pyobject: frame_passes

Run it with ``python docs/guide/examples/performance_passes.py [--size 64] [--gpu]``. On the software device (lavapipe, LLVM 20.1.2, Vulkan 1.4.318, a 64 by 64 window, 2026-12-08) it prints 20 passes
for a frame with traced shadows and occlusion, ``taau`` at half scale and bloom:

.. code-block:: text

    0 render  devicepass.encode_prepass                32x32 depth24plus depth
    1 compute rt_shadow_mask:mask_compute              32x32 rgba8unorm +1
    2 render  devicepass.draw_frame                    32x32 rgba16float depth clear
    3 render  devicepass.encode_lit_gbuffer            32x32 rgba16float +6 depth
    4 compute rtao:trace_compute                       16x16 rgba8unorm
    5 render  rt_gi_guide:guides_fragment              16x16 rgba16float +1 clear
    6 render  ao_resolve:resolve_fragment              16x16 rgba16float clear
    7 render  ao_apply:apply_fragment                  32x32 rgba16float clear
    8 compute taa_compute:resolve_compute              64x64 rgba16float +1
    9 render  bloom:blur_fragment                      32x32 rgba16float clear
   10 render  bloom:blur_fragment                      32x32 rgba16float clear
    ...
   19 render  bloom:composite_fragment                 64x64 rgba8unorm clear

Pass 0 is the depth prepass, which has no colour attachment. Pass 1 is the traced shadow mask at the render size (32 of 64, the half scale). Pass 2 is the fill that clears the scene target to the background
(``encode_fill``, opened from ``draw_frame``). Pass 3 is the lit pass: six extra attachments, which are the G-buffer, and the depth held from the prepass. Passes 4 to 7 are the occlusion's trace at a quarter of the pixels,
the guides its filter reads, the filter and the apply. Pass 8 is the temporal resolve at the output size, a compute pass on a Vulkan device, which also writes the bloom's bright pass (the extra target of the listing), and passes 9 to 19 are ten blurs (a glow target under 160 texels takes the blur one application at a time) and the composite.
The test (``tests/unit/tooling/test_guide_performance.py``) holds the order of the prepass, the mask, the lit pass, the resolve and the composite, and the sizes.

The pass order is also drawn. ``docs/guide/frame-passes.json`` holds the passes one frame of the hero recorded. ``python -m docbuild.framegraph --record docs/guide/frame-passes.json`` draws the hero
on the software device with the bounce light on, and ``python -m docbuild.framegraph --write`` makes the diagram and the table from the recording. The catalogue in ``docbuild/framegraph.py`` names every recorded pass, its group, what it reads and writes, and its chapter of this guide. A pass the catalogue
does not name is an error of ``entry_for``, so a pass added to the frame is described before the diagram is made again (:doc:`frame`).

.. _frame-debug-targets:

The debug targets
~~~~~~~~~~~~~~~~~

The passes write their results into textures that the next pass reads and the next frame overwrites. ``OpenGLContext.passes.device.debugtargets`` names these textures, copies one to the host and draws it as an 8-bit
picture with a legend that says what the colours mean. ``TARGETS`` is the catalogue, in the order of the frame that writes them:

.. literalinclude:: ../../OpenGLContext/passes/device/debugtargets.py
   :language: python
   :pyobject: Target
   :lineno-match:
   :caption: OpenGLContext/passes/device/debugtargets.py, Target

The functions of the module take a context after it has drawn frames:

* ``names(context)`` lists the targets the last frame left, in the order of ``TARGETS``. A target the last frame did not write (the option is off, or the pass has not run) is absent.
* ``read(context, name, layer=0)`` copies the texels to a NumPy array of shape ``(height, width, channels)``, top row first. 8-bit formats read as ``uint8`` and float formats as ``float32``. It raises ``KeyError`` for a target the last frame
  did not leave, and the message lists the ones it did.
* ``picture(context, name, exposure=1.0)`` returns the image as ``(height, width, 3)`` ``uint8`` and the legend. ``draw(name, texels)`` is the same from texels already read.
* ``light_counts(context)`` returns the lights each 32 by 32 pixel tile of the first view lists, as an array of tiles down by tiles across, or None where the frame had no tiled lights.

.. figure:: ../images/frame/lights-tile-counts.jpg
   :alt: The hero view with each 32 by 32 pixel tile tinted from blue to red by the number of lights it lists.

   ``lights-tile-counts.jpg``: the hero view with each tile tinted by the lights it lists, from ``debugtargets.light_counts(context)``. Blue tiles list few lights and red tiles list the most. This one is not
   a texture: the function runs ``lighttiles.bin_rows`` on the host over the light rows of the first view (``DevicePass.debug_view_lights``) and counts the lights each tile lists.

How the pass finds them
^^^^^^^^^^^^^^^^^^^^^^^

``DevicePass.debug_targets()`` gathers the textures. Each part of the frame that keeps a texture across passes has a ``debug_textures()`` method that returns its textures by short name, and the pass prefixes them:

.. literalinclude:: ../../OpenGLContext/passes/device/screenstage.py
   :language: python
   :pyobject: DeviceScreen.debug_textures
   :lineno-match:
   :caption: OpenGLContext/passes/device/screenstage.py, DeviceScreen.debug_textures

The holder of the shadow mask shows the smallest case:

.. literalinclude:: ../../OpenGLContext/passes/device/rayshadows.py
   :language: python
   :pyobject: ShadowMask.debug_textures
   :lineno-match:
   :caption: OpenGLContext/passes/device/rayshadows.py, ShadowMask.debug_textures

The method returns nothing before a frame has traced a mask, so the name is absent before it exists. Every texture a holder lists is created with ``TextureUsage.COPY_SRC``, which a read-back needs, as the G-buffer's
(``gbuffertargets.GBufferTextures``) and the ray filters' (``rayfilter``) usage flags do.

.. _frame-debug-environment:

``OPENGLCONTEXT_DEBUG_TARGETS``
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Every target is readable without a switch except two. ``scene`` is the HDR colour the frame was drawn into and ``scene-depth`` is the depth it was tested against. They are the targets of the temporal resolve, and a texture
used as a render target is a copy source only if the pass makes it one. ``OPENGLCONTEXT_DEBUG_TARGETS=1`` does that (``FrameState.keeps_targets``), and the two targets then exist for a frame drawn into the temporal
scene target, which means ``quality.temporalAA`` is on. The shadow-map array is made a copy source by the same switch, and ``TARGETS`` has no entry for it. The variable is a start-up switch, read once. Set it before the first frame, in the
environment or through ``renderoptions.set_env``, or through the ``environment`` argument of ``scene_context``, as the examples do.

The catalogue
^^^^^^^^^^^^^

The size column is ``render`` (the size the frame is drawn at), ``half`` (half the render size each way, rounded up), ``output`` (the window's size), ``half-output`` (half the window's size) or ``cache`` (its own size). A frame drawn with
``quality.temporalAA='taau'`` at ``quality.renderScale`` 0.5 has a render size of half the window's width and height, so ``output`` is 4 times the texels of ``render``.

.. list-table::
   :header-rows: 1
   :widths: 22 8 8 16 46

   * - Target
     - Size
     - View
     - Pass
     - Texels
   * - ``scene``
     - render
     - colour
     - lit pass
     - the HDR colour the frame was drawn into, lit and jittered, before the screen-space passes
   * - ``scene-depth``
     - render
     - depth
     - depth prepass
     - the depth the prepass wrote and the lit pass tested against; 0 at the near plane, 1 at the far plane
   * - ``shadow-maps``
     - own
     - depth
     - shadow maps
     - the depth of the shadow maps, one array layer for each cascade or spot light (the layer argument of read); 0 near the light, 1 far
   * - ``shadow-normals``
     - render
     - normal
     - depth prepass
     - the view-space vertex normal of each surface, octahedral, in a frame with more than four lights with a ray of their own
   * - ``shadow-mask``
     - render
     - unit
     - shadow mask
     - for each of the first four lights with a ray of their own, the share of its light that reaches the surface: red to alpha
   * - ``shadow-mask-second``
     - render
     - unit
     - shadow mask
     - for each of the fifth to eighth lights with a ray of their own, the share of its light that reaches the surface: red to alpha
   * - ``sampled-shadows.filtered``
     - half
     - unit
     - sampled shadows
     - the share of the light of the sampled lights that reaches the surface, in each colour channel; alpha is the eye distance
   * - ``sampled-shadows.normals``
     - half
     - vector
     - sampled shadows
     - the geometric view-space normal in red to blue, which the filter weights by, and half the root of the shadow's amplitude in alpha
   * - ``gbuffer.diffuse``
     - render
     - colour
     - lit pass
     - the base colour less the metal share
   * - ``gbuffer.normal``
     - render
     - normal
     - lit pass
     - the view-space shading normal, octahedral, two components in -1 to 1
   * - ``gbuffer.surface``
     - render
     - surface
     - lit pass
     - roughness, metallic, surface class over 255 and base colour luminance
   * - ``gbuffer.ambient-diffuse``
     - render
     - colour
     - lit pass
     - the image-based diffuse light the surface reflects, before occlusion
   * - ``gbuffer.ambient-specular``
     - render
     - colour
     - lit pass
     - the image-based specular light the surface reflects, before occlusion
   * - ``gbuffer.specular-weight``
     - render
     - unit
     - lit pass
     - what the specular lobe multiplies the radiance arriving along the reflection by
   * - ``motion``
     - render
     - motion
     - motion pass
     - where a surface that moved on its own projects now, less where it projected in the frame before, in normalised device coordinates; alpha 1 where drawn
   * - ``hiz.pyramid``
     - half
     - depth
     - depth pyramid
     - the nearest depth of each 2 by 2 block of the depth, the first level of the pyramid, its rows counted from the bottom
   * - ``reflections.traced``
     - half
     - colour
     - reflections
     - the colour each pixel found along its reflected ray, and its confidence
   * - ``reflections.filtered``
     - half
     - colour
     - reflections
     - the traced colour after the filter and the accumulation of the frames before
   * - ``reflections.corrected``
     - render
     - colour
     - reflections
     - the frame with the reflections applied
   * - ``reflections.specular``
     - render
     - colour
     - reflections
     - the image-based specular light the reflections left uncovered
   * - ``occlusion.rays``
     - half
     - alpha
     - occlusion
     - the visibility along one ray for each 2 by 2 pixels (alpha) and the bent normal (rgb)
   * - ``occlusion.occlusion``
     - half
     - alpha
     - occlusion
     - the filtered visibility (alpha) and bent normal (rgb) the correction reads
   * - ``occlusion.corrected``
     - render
     - colour
     - occlusion
     - the frame with the occlusion taken out of its ambient light
   * - ``gi.traced``
     - half
     - colour
     - screen-space bounce light
     - the bounce light gathered from the frame before along one ray for each 2 by 2 pixels
   * - ``gi.filtered``
     - half
     - colour
     - screen-space bounce light
     - the gathered light after the filter and the accumulation of the frames before
   * - ``gi.corrected``
     - render
     - colour
     - screen-space bounce light
     - the frame with the bounce light added
   * - ``gi.diffuse``
     - render
     - colour
     - screen-space bounce light
     - the image-based diffuse light the bounce light left uncovered
   * - ``ray-gi.traced``
     - half
     - colour
     - traced bounce light
     - the light one ray for each 2 by 2 pixels found, from the irradiance cache or the sky where it escaped
   * - ``ray-gi.guide``
     - half
     - colour
     - traced bounce light
     - the normal and distance the filter weights the samples by
   * - ``ray-gi.filtered``
     - half
     - colour
     - traced bounce light
     - the traced light after the filter and the accumulation of the frames before
   * - ``ray-gi.corrected``
     - render
     - colour
     - traced bounce light
     - the frame with the traced bounce light added
   * - ``ray-gi.diffuse``
     - render
     - colour
     - traced bounce light
     - the image-based diffuse light the bounce light left uncovered
   * - ``ray-gi.cache``
     - cache
     - cache
     - traced bounce light
     - the irradiance cache: a texel for each face of each probe of the window, probes of a row side by side
   * - ``ray-gi.cache-links``
     - cache
     - unit
     - traced bounce light
     - whether each face of each probe has a clear line to the probe next to it
   * - ``ray-gi.cache-lights``
     - cache
     - index
     - traced bounce light
     - for each cell of the cache, the indices in the frame's lights of the four that count most there, the strongest first, and -1 where fewer
   * - ``fog.corrected``
     - render
     - colour
     - fog
     - the frame with the medium applied: its light added and the surface behind it attenuated
   * - ``oit.accumulated``
     - render
     - colour
     - order-independent transparency
     - red to blue: the sum of colour, opacity and weight over the blended surfaces; alpha: the product of one minus each opacity
   * - ``oit.weights``
     - render
     - colour
     - order-independent transparency
     - one channel: the sum of opacity times weight over the blended surfaces
   * - ``temporal.history``
     - output
     - colour
     - temporal resolve
     - the resolved frame at the output size, which the next frame is blended into
   * - ``bloom.glow``
     - half-output
     - colour
     - bloom
     - the bright part of the frame blurred at half the output size
   * - ``output``
     - output
     - colour
     - bloom composite
     - the frame as shown: tone mapped, with the glow, the overlay and the window's encoding

The pictures
^^^^^^^^^^^^

The ``view`` column says how ``picture`` draws a texel. The legend returned with the picture is the text in the second column.

.. list-table::
   :header-rows: 1
   :widths: 14 34 52

   * - View
     - How the texels are drawn
     - Legend
   * - ``colour``
     - Linear radiance times ``exposure``, tone mapped as :math:`x/(1+x)`, encoded to sRGB.
     - ``linear radiance times 1, tone mapped as x / (1 + x) and shown in sRGB``. A value above 1 is compressed and not clipped.
   * - ``depth``
     - The depth between its 1st and 99th percentile over the pixels a surface covers, on a ramp from blue to white.
     - ``depth 0.97762 (blue, near) to 0.98317 (white, far) on a ramp; black is the far plane``. The figures are those of the frame.
   * - ``normal``
     - The octahedral code decoded to a unit vector, each component halved and shifted by a half.
     - ``view-space normal: red is +x (right), green is +y (up), blue is +z (toward the eye); black is no surface``. The pixels no surface covers come from ``gbuffer.surface``.
   * - ``vector``
     - The first three channels times 0.5 plus 0.5, so a unit vector component of -1 to 1 is drawn 0 to 1.
     - ``view-space unit vector: red is +x (right), green is +y (up), blue is +z (toward the eye); alpha is not drawn``.
   * - ``index``
     - The first channel as an index into a list: each index has a colour found by stepping the hue by the golden ratio, and -1 is black.
     - ``the strongest light of each cell as a colour, one colour for each index in the frame's lights; black is a cell with no light``.
   * - ``surface``
     - Roughness, metallic and surface class over 8 as red, green and blue.
     - ``red is roughness, green is metallic, blue is surface class / 8 (0 no surface, 1 a lit surface, 5 a mirror)``.
   * - ``unit``
     - The first three channels as they are, 0 to 1.
     - ``each channel in 0 (none of the light) to 1 (all of it); alpha is not drawn``.
   * - ``alpha``
     - The alpha channel as grey.
     - ``the alpha channel in 0 (black) to 1 (white); the other channels are not drawn``.
   * - ``motion``
     - Hue is the direction of the screen-space shift, brightness its length against the longest in the frame.
     - ``hue is the direction of the shift (red right, cyan left), brightness its length, full at N pixels``. Black is a surface the camera moves alone.
   * - ``cache``
     - Irradiance of each face of each probe, scaled so the 99.5th percentile is white.
     - ``irradiance of each face of each probe, scaled so the 99.5th percentile is white``.

A name that is not in ``TARGETS`` draws as ``colour``.

.. figure:: ../images/frame/gbuffer.normal.jpg
   :alt: The view-space normals of the hero frame, drawn as colours.

   ``gbuffer.normal``: the view-space shading normal of each pixel, octahedral in the texture and decoded for the picture. Red is +x, green is +y and blue is +z toward the eye. A floor facing up is a flat tint,
   a wall facing the camera is blue, and an edge between two faces is a hard change of colour. A pixel that looks wrong here is lit wrong in the lit pass.

.. figure:: ../images/frame/shadow-mask.jpg
   :alt: The shadow mask of the hero frame.

   ``shadow-mask``: for each of the first four lights with a ray of their own, the share of its light that reaches the surface, one light for each of red, green, blue and alpha. The picture draws the first three. A pixel that is white in
   a channel is lit by that light and black is shadowed. Look at the edge of a shadow and at the pixels outside every light's reach.

A reader writes the pictures of a frame to files with the second example:

.. literalinclude:: examples/performance_targets.py
   :language: python
   :caption: docs/guide/examples/performance_targets.py
   :pyobject: save_targets

Run it with ``python docs/guide/examples/performance_targets.py DIRECTORY [--size 64] [--gpu]``. The script makes a context with ``OPENGLCONTEXT_DEBUG_TARGETS=1``, draws four frames of the
scene of the first example, and writes ``<DIRECTORY>/<name>.png`` for each name of ``debugtargets.names``. On the software device at 64 by 64 it writes 15 targets. They are ``scene`` and ``scene-depth`` (32 by 32), the shadow mask, the six G-buffer attachments, ``occlusion.rays`` and ``occlusion.occlusion`` (16 by 16),
``occlusion.corrected``, ``temporal.history`` (64 by 64), ``bloom.glow`` and ``output``. The shadow mask of that scene is white
except for a patch of 8 per cent of its pixels under the plate. ``gbuffer.normal`` is one tint, ``[128, 128, 255]``, since every surface faces up and the camera looks down.
The tests hold the sizes, the order, the absence of the targets of options that are off, and the patch.

Adding a target for a new pass
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

A pass that keeps a texture across passes makes it readable in four steps (the pass-writing chapter, :doc:`new-pass`, has the whole recipe):

#. Create the texture with ``TextureUsage.COPY_SRC`` among its usage flags.
#. Give the holder of the texture a ``debug_textures()`` method that returns ``{short name: texture}``, and nothing before the texture holds a frame.
#. Add the holder to ``DeviceScreen.debug_textures``, or to ``DevicePass.debug_targets`` for one outside the screen stage, with the prefix of its
   target names (a new tuple in the loop above, or one ``add`` call).
#. Add a line to ``TARGETS`` in the place of the frame order: ``_t(name, holds, size, view, owner)``. ``holds`` names each channel and its units. ``view`` is one of the views above. A texture whose
   channels no view draws needs a new branch in ``draw``, with a legend.

Then add a case to ``tests/unit/passes/test_frame_debug_targets.py``: draw a small scene with the option on, assert that the name is in ``names(context)``, that ``read`` has the size the catalogue gives, and that the
name is absent with the option off.

.. _guide-performance-figures:

How the figures were made
^^^^^^^^^^^^^^^^^^^^^^^^^

``scripts/frame_figures.py`` of openglcontext-raytrace-demo makes the pictures of this guide. Each job opens one context on a showcase scene and draws frames until the context needs no more (a settled still, :ref:`below <guide-performance-settled>`). It writes
JPEGs of four kinds:

* a picture of every target ``debugtargets`` names, ``<target>.jpg``, with its legend in ``legends.json``;
* a sheet of one camera under several options, ``compare-<topic>.jpg``;
* a 2 times crop of the region that changes, ``compare-<topic>-crop.jpg``;
* the amplified difference of each panel from the first, ``compare-<topic>-diff.jpg``.

One command runs one job:

.. code-block:: console

   python scripts/frame_figures.py docs/images/frame --only hero --size 1280x720 --software

The jobs are ``hero``, ``sampled``, ``bridge``, ``garden``, ``glass``, ``motion`` and ``plots``. A GPU run waits for the benchmark lock and holds it while a context is open. ``--software`` draws on the CPU rasteriser.
Every picture of one job is of one camera, so two targets compare pixel for pixel.

.. _guide-performance-settled:

Settled stills
--------------

A still of a frame that accumulates over time shows the first frame of the accumulation unless it waits. Three parts of the frame accumulate: the temporal history, the ray filters and the bounce light.
The context counts the frames they still need (``Context.framesToConverge()``), and a capture draws until the count is 0. ``ask_for_convergence`` takes the largest of three counts at the end of each frame:

.. literalinclude:: ../../OpenGLContext/passes/device/devicepass.py
   :language: python
   :pyobject: DevicePass.ask_for_convergence
   :lineno-match:
   :caption: OpenGLContext/passes/device/devicepass.py, DevicePass.ask_for_convergence

* The temporal resolve needs ``accumulation - 1 - still`` frames. ``accumulation`` is the history length of 16 (``temporalaa.HISTORY_LENGTH``), or the jitter cycle where that is longer. A ``taau`` frame at ``quality.renderScale`` 0.5 has a cycle of 32 phases,
  because an output pixel takes each of the cycle's offsets once and a shorter history never holds them all (:doc:`temporal <temporal>`). A still with ``quality.temporalAA`` on and fewer frames shows the staircase of one jittered sample for each pixel.
* The ray filters (the occlusion's and the bounce light's) need ``SETTLE`` frames, 24 (``rayfilter.SETTLE``), with the camera and the scene where they are, before the grain of the one ray a pixel is gone. A camera that moves restarts the count.
* The traced bounce light needs ``BOUNCE_FRAMES``, 400 (``raybounce``), frames after the ray scene last changed. Each bounce reads the frame and the irradiance cache of the frame before it, so the light builds up over frames:

.. literalinclude:: ../../OpenGLContext/passes/device/raybounce.py
   :language: python
   :pyobject: BounceSettling
   :lineno-match:
   :caption: OpenGLContext/passes/device/raybounce.py, BounceSettling

The comment on the constant gives the reason for 400: a scene of albedo 0.5 has 0.9 to 1.0 of the light it settles to after that many frames. A still of a scene with the bounce light on therefore takes 400 frames after the last change to the ray scene, and a change
(a moving shape in the ray scene, a light) restarts the count.

The test machinery waits for the count:

.. literalinclude:: ../../OpenGLContext/testing/scenes.py
   :language: python
   :pyobject: settled_image
   :lineno-match:
   :caption: OpenGLContext/testing/scenes.py, settled_image

``settled_image`` also waits for ``shapesPreparing()``, the shapes a large scene still has to prepare over later frames. It raises ``AssertionError`` where ``limit`` frames did not settle (600 by default), which for the bounce light
is 400 plus the build of the scene. ``scripts/frame_figures.py`` (``Rig.settle``) is the same loop with a limit of 900. A viewer capture (``oglc-view --capture-image``) and ``SettleCapture`` wait for
``framesToConverge()`` too (``docs/capturing.rst``, :ref:`still-capture`). A test that compares a still of the bounce light against a baseline must draw the frames; a comparison of a few frames compares the filter's grain.

.. _guide-performance-check:

Checking that a frame is right
------------------------------

.. _guide-performance-software:

The software device
~~~~~~~~~~~~~~~~~~~

A frame drawn on a CPU rasteriser is the reference run for a frame that looks wrong on a GPU. Lavapipe is Mesa's Vulkan driver over a CPU rasteriser. It is slow. ``OPENGLCONTEXT_VULKAN_ADAPTER=software`` names it (``hardware``, or text found in the device name, names a GPU; ``:`` joins alternatives), and
``LIBGL_ALWAYS_SOFTWARE=1`` asks for it too (:doc:`../vulkan`, "Choosing the device"). With neither set a GPU is taken before a CPU rasteriser. In tests and examples, ``scene_context(..., software=True)`` makes
the context on it, and ``vulkan_unavailable(prefer='software')`` answers why a machine has none. The lavapipe of the container this chapter was written in offers ray queries (LLVM 20.1.2, Vulkan 1.4.318), and the examples check ``device.ray_queries`` and say so where a device has none.

Mesa documents ``LP_NUM_THREADS`` as the number of rendering threads of llvmpipe, and the runs of this chapter's tests set it to 2 with ``nice`` on lavapipe to keep a shared machine usable. A frame at 64 by 64 takes a fraction of a second, and one at
1280 by 720 with every ray option takes minutes. Keep the window small:

.. code-block:: console

   LP_NUM_THREADS=2 nice -n 10 python -m pytest tests/unit/backends/vulkan/test_vulkan_ray_shadows.py -q -p no:cacheprovider -n 0

A picture that differs between the two devices has one of three causes. The shader does something the specification leaves undefined (an uninitialised read, a missing barrier), the GPU's driver has a fault, or the picture depends on
a thing that is device-specific, such as the order of float additions. The first is the engine's. A hash made of integer arithmetic matches across devices, and a sine of a large number does not
(``docs/testing.rst``, :ref:`testing-software-rasteriser`). The parity suites hold desktop GL on llvmpipe and Vulkan on lavapipe to 2 of 255 for most scenes (``tests/unit/backends/vulkan/test_vulkan_parity.py``).

.. _guide-performance-validation:

The validation layer
~~~~~~~~~~~~~~~~~~~~

The Khronos validation layer (``VK_LAYER_KHRONOS_validation``) checks each call against the specification and reports a call that breaks a rule, where the driver would give a wrong picture or a crash.
``OPENGLCONTEXT_VULKAN_VALIDATION=1`` enables it. The engine collects the layer's error messages (the severity filter is error) into ``device.messages``, a list of ``name: text`` strings, and logs them. Where the layer is not installed the device logs a
warning and runs without it. A test reads the list:

.. code-block:: python

   context.OnDraw(force=1)
   assert not context.windowsystem.device.messages

``OPENGLCONTEXT_VULKAN_VALIDATION_FEATURES=sync`` also enables the layer's synchronization validation. It reports a hazard where one command writes memory that another reads or writes with no barrier between them,
which the driver does not report and which gives a picture that is wrong on one GPU and right on another. The layer documents the setting as ``validate_sync`` in its ``syncval_usage.md`` guide. A name that is no feature raises
an error that lists the ones that are. ``tests/unit/backends/vulkan/test_vulkan_audit.py`` holds two copies into one buffer with no barrier between them as reported.

The layer's other mode, GPU-assisted validation, instruments the shaders to check descriptor and buffer accesses at run time. The engine does not enable it. The layer's own settings turn it on for any Vulkan program, with
a cost the layer's guide calls large, and it was not tried with this engine.

.. _guide-performance-audit:

The device audit
~~~~~~~~~~~~~~~~

The validation layer cannot see the engine's own lifetime rules: a buffer freed while a submission still reads it, or written in place while the GPU is using it. ``OPENGLCONTEXT_VULKAN_AUDIT=1`` makes the device keep a
``DeviceAudit`` that records each resource, the place that made it and the last submission that used it, and enforces three rules. A destruction needs no live user. A host write needs no running reader.
A submission holds what its commands name. A broken rule raises ``LifetimeError`` that names the resource and its maker. :ref:`vulkan-audit` has the rules and the dump format. The modes are ``1`` (raise), ``log`` (log and go on, so
the work runs to the fault it causes) and ``serial`` (wait for each submission before the next, so a lost device is reported by the submission that lost it).

.. _guide-performance-roster:

The tests and the glTF roster
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The 36 files ``tests/unit/test_vulkan_*.py`` draw small scenes on the device and read the result. Each pass of the guide names its file, and a subset is a ``-k`` or a file name:

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - File
     - What it holds
   * - ``test_vulkan_device.py``
     - The device interface over Vulkan, drawing cases with the validation layer watching.
   * - ``test_vulkan_ray_shadows.py``, ``test_vulkan_ray_reflections.py``, ``test_vulkan_ray_occlusion.py``, ``test_vulkan_ray_gi.py``
     - The traced passes.
   * - ``test_vulkan_lights.py``, ``test_vulkan_light_bin.py``
     - The light records and the tile lists.
   * - ``test_vulkan_lit_depth.py``
     - The lit pass holds the prepass depth read-only.
   * - ``test_vulkan_audit.py``
     - The audit, its dump, and the synchronization validation.
   * - ``test_vulkan_parity.py``
     - The same scene on desktop GL and on Vulkan, to a tolerance of 2 of 255.
   * - ``test_frame_debug_targets.py``
     - The debug targets and the pass log.

``oglc-gltf-regression --api vulkan`` draws the glTF conformance roster on Vulkan against the baselines desktop GL blessed (:doc:`../vulkan`, "The glTF roster on Vulkan"). It prints a verdict for each view and exits 1 where one regressed.
A view on Vulkan must show the geometry, materials, textures and orientation the baseline shows, and the tone and exposure in its range. Shadows, reflections and bounce light may differ.
Run it after a change to the lit pass or to a shared shader, since a model in the roster uses a material feature that the small scenes of the unit tests do not.

.. _guide-performance-lost:

A lost device
-------------

A logical device becomes lost for implementation-specific reasons: an execution timeout, a power management event or an implementation error. Vulkan reports it as ``VK_ERROR_DEVICE_LOST``, and the device cannot be returned to a usable state (Vulkan specification, "Lost Device").
A lost device is the symptom of a wrong access: an out-of-range read, a freed buffer, a missing barrier or an endless loop. The call that reports it is rarely the call that caused it, because the GPU runs behind the CPU.

What the engine does when a device is lost:

* ``VulkanDevice.lost`` is None while the device is usable and the driver's reason afterwards.
* ``note_lost(reason)`` records the reason, once. The submission code calls it where ``vkQueueSubmit`` or ``vkWaitForFences`` raises ``VkErrorDeviceLost``, and then raises the error to the caller:

.. literalinclude:: ../../OpenGLContext/backends/vulkan/submission.py
   :language: python
   :start-at: vk.vkQueueSubmit(device.queue, 1, [info], fence)
   :end-at: raise
   :lineno-match:
   :caption: OpenGLContext/backends/vulkan/submission.py, Timeline.submit

* Every later call on the device (``alive()``) raises ``DeviceClosed('the Vulkan device was lost: ...')``.
* ``liveDevice()`` of the window system answers the device that frames are drawn on. Where the device is lost, ``replaceDevice()`` closes it, logs ``making a new ... device after ... was lost``, and makes a new device and new targets of the same size.
  The pass finds a device other than the one its resources were made on and builds them again (``windowsystem/devicewindow.py``). Where no device can be made the window system is closed.
  A program that holds its own device or textures catches ``DeviceClosed`` and makes them again from the new device.
* With the audit on, ``note_lost`` writes the audit's report to the log and its dump to ``vulkan-audit-<pid>.json`` in the temporary directory (``OPENGLCONTEXT_VULKAN_AUDIT_FILE`` names another file,
  ``{pid}`` in it is the process).

The report lists the last 256 submissions: the number, whether the frame counted, the place that began the frame, how many resources the commands used and how many the submission held.
It also lists every allocation, live or freed, with its memory block and the block's device address. A GPU page fault reports an address, and the audit names what was there:

.. code-block:: console

   python -m OpenGLContext.backends.vulkan.audit /tmp/vulkan-audit-1234.json 0x80016e2a6000

The command prints the block that holds the address and each allocation that has had those bytes, with its maker, the submission that created it and the one that destroyed it. An address in no block was in memory the device had freed.

What to do on ``VK_ERROR_DEVICE_LOST``:

#. Keep the first message. The error that reaches the application is the first call that failed, and ``device.lost`` and the log have the reason.
#. Look for the fault in the kernel log. On Linux, ``dmesg`` reports a GPU page fault with the address it read. The address goes to the command above.
#. Run again with ``OPENGLCONTEXT_VULKAN_AUDIT=serial``, so the device is lost at the submission that lost it and the dump names that submission and the place that began its frame.
#. Run with ``OPENGLCONTEXT_VULKAN_AUDIT=log`` where a rule is broken: the run goes on to the fault, and the log lists each rule that was broken before it.
#. Run with ``OPENGLCONTEXT_VULKAN_VALIDATION=1`` and ``OPENGLCONTEXT_VULKAN_VALIDATION_FEATURES=sync``. Read ``device.messages`` for the first error. A missing barrier often gives a device loss only on a GPU that reorders the work.
#. Find the pass. With ``PassLog`` attached, the last frame's records say which passes were recorded, and the submission's place gives the recorder. Switch the options off one at a time until the loss stops (:ref:`the checklist below <guide-performance-wrong>`).
#. Run the same scene on the software device. A scene that runs on lavapipe and loses the device on a GPU probably has a barrier, an address or a driver fault that the CPU rasteriser does not reproduce.
#. Shrink the scene until the fault stays with one shape, one light or one texture. Test what the dump names: a freed block is a lifetime bug in the engine, and a live block is an out-of-range read in a shader.

.. _guide-performance-wrong:

Debugging a wrong frame
-----------------------

The checklist runs from the cheapest check to the dearest. Each step either finds the pass or removes a family of causes.

#. Look at the picture and name what is wrong: the pixels, where they are, whether they change between frames. A wrong value that is the same every frame is a rule. A value that changes is a race, a missing barrier, or
   a history that was not rejected. A wrong value that appears at the edge of the screen or on a moving shape is a reprojection.
#. Find the pass that makes it. ``PassLog.attach(context.windowsystem.device)``, draw a frame, and read the list of passes. The chapter that owns a pass names its debug targets, and the diagram of
   :doc:`frame` gives the order.
#. Read the targets from the first pass that could be wrong to the last. ``debugtargets.picture(context, name)`` for ``gbuffer.normal``, ``gbuffer.surface``, ``shadow-mask``, ``occlusion.occlusion``,
   ``reflections.filtered`` and the others. The first target that shows the fault, with the target before it correct, finds the pass between them.
#. Switch the option off. Each option has a field of the definition and a variable. The picture that comes right without it is the option's.
#. Settle the picture. A still needs ``framesToConverge()`` frames (:ref:`guide-performance-settled`), and a fault that goes away with frames is the filter or the history.
#. Compare against the software device. Draw the same scene with ``software=True`` and compare the targets pixel for pixel. A match on lavapipe and a mismatch on the GPU is a driver, a barrier, an alignment or a
   precision issue. A mismatch on both is the engine.
#. Shrink the scene. Remove shapes, lights and materials until the fault is in one. A fault that stays at 64 by 64 can be debugged on the software device in seconds.
#. Run the validation layer with the synchronization checks and the audit (:ref:`guide-performance-validation`, :ref:`guide-performance-audit`). A message from either is a rule that the pass broke.
#. Capture the frame in a frame debugger (:ref:`below <guide-performance-tools>`) when the question is what one shader invocation read.
#. Write the test before the fix: a small scene that draws the fault, with the target and the value that proves it (``tests/unit/passes/test_frame_debug_targets.py`` is the pattern).

.. _guide-performance-tools:

Other tools
-----------

The engine's own tools answer questions at the level of passes and targets. A capture tool answers questions at the level of a draw call and a shader invocation.

.. list-table::
   :header-rows: 1
   :widths: 20 32 24 24

   * - Tool
     - What it gives
     - What it costs here
     - Use it for
   * - Pass profile (``gpu_pass_profile.py``)
     - GPU milliseconds of every pass and draw call, with fragment counts.
     - Patches the device. Needs the GPU alone for 40 s.
     - Which pass is slow, and by how much a change moved it.
   * - Timestamp queries (``GpuTimer``)
     - The time of a stretch of one frame, in the frame, a frame late.
     - Two stamps. One measurement at a time.
     - A control loop (``quality.adapt='resolution'``), or a number for the overlay.
   * - Pipeline statistics query
     - Counts of vertices, invocations and primitives of a pass.
     - One query for each detailed pass, 8 a frame.
     - Overdraw, and whether a pass shades what it should.
   * - Pass log and debug targets
     - The list of passes, and the texels between them.
     - A copy of one texture to the host.
     - A wrong value: which pass made it.
   * - Validation layer
     - A message for a call or a hazard that breaks the specification.
     - Slows the run. Errors only are collected.
     - A missing barrier, a wrong usage flag, a bad argument.
   * - GPU-assisted validation
     - Run-time checks of shader accesses to descriptors and buffers.
     - Slow, and the layer's guide advises against running it beside core validation. Not tried with the engine.
     - An out-of-range read in a shader.
   * - RenderDoc
     - A capture of one frame: each call, its state and each texture at each event.
     - Runs the program under it. Whether it replays this engine's ray query passes was not tried.
     - What one draw read. The same frame replayed on the same GPU.
   * - Radeon GPU Profiler
     - Event timing, wavefront occupancy, barriers and their cache flushes, instruction timing.
     - Radeon GPUs only.
     - Why a pass is slow on Radeon: occupancy, barriers, cache misses.
   * - Nsight Graphics
     - Frame debugging, a GPU trace of throughput and caches, and a ray tracing inspector.
     - NVIDIA GPUs.
     - Why a pass is slow on GeForce: stalls, cache rates, ray traversal.
   * - The GL overlay (``passes/renderstats.py``, :doc:`../hud`)
     - Shapes, draws, instanced groups and the mirror views' time in the developer overlay.
     - Counts at the places the pass already knows them.
     - A scene that draws more than it should. The GL passes set ``context.renderStats``, and the device pass keeps the same
       counts in ``DevicePass.stats`` without setting it.
   * - Telemetry (:doc:`../telemetry`)
     - A session in one file: inputs, frame times and phases, exceptions and logged warnings, replayable.
     - A line for each frame.
     - A stall the player saw. Replay the journal and the frame returns.

Timestamp queries and pipeline statistics answer different questions. A timestamp query measures time and includes every wait. A pipeline statistics query counts work and
says nothing about time. A slow pass whose fragment count is the same as the fast pass beside it has a time problem in the shader, the cache or a barrier. A slow pass with ten times the invocations has an overdraw problem.

A capture tool replays the frame on the GPU and shows state the engine's tools do not: the contents of every texture at every call, the bound descriptors, a shader stepped invocation by invocation. RenderDoc supports Vulkan, D3D11,
D3D12, OpenGL and OpenGL ES (RenderDoc documentation), and a capture is taken by launching the program under it and pressing the capture key. The vendor profilers read hardware counters that a capture
tool cannot. Radeon GPU Profiler shows wavefront occupancy and the barriers that flushed caches. NVIDIA's best-practice article on ray tracing (Sjoholm, 2022) names Nsight Graphics for the ray tracing heat map and the traversal cost.
For a frame of ray queries, the vendor tool is the tool that says whether the cost is in the acceleration structure or in the shading of hits. None of the three was run against this engine's frame for this chapter.

Try it
------

#. ``python docs/guide/examples/performance_passes.py``. Pass ``--size 128`` and read the sizes. Call ``frame_passes(64, quality={'temporalAA': 'off'})`` from Python: the temporal resolve goes away, and the passes that ran at 32 by 32 draw at 64 by 64.
#. ``python docs/guide/examples/performance_targets.py /tmp/targets``. Open ``shadow-mask.png`` and ``gbuffer.normal.png``. Move the plate in ``performance_passes.scene()`` and watch the patch move.
   Remove ``OPENGLCONTEXT_DEBUG_TARGETS`` from ``save_targets`` and read which two files are gone.
#. ``python scripts/gpu_pass_profile.py hero.json --size 3840x2160 --render-scale 0.5 --path hero --loop`` under the lock, with the environment of the docstring, then
   ``python docs/guide/examples/performance_profile.py hero.json``. Run it again with ``--render-scale 0.75`` and compare which passes scale.
#. Read the ``calls`` of the report: the pipelines of the slowest draws of the prepass and the lit pass, and with ``GPU_PROFILE_DETAIL=encode_lit_gbuffer`` alone, the lit pass's draws without the prepass's.
#. ``OPENGLCONTEXT_VULKAN_ADAPTER=software python docs/guide/examples/performance_passes.py``, then the same on your GPU with ``--gpu``. Compare the two lists of passes.
#. ``OPENGLCONTEXT_VULKAN_VALIDATION=1 OPENGLCONTEXT_VULKAN_VALIDATION_FEATURES=sync`` on a scene of your own. Print ``context.windowsystem.device.messages`` after ten frames.
#. ``OPENGLCONTEXT_VULKAN_AUDIT=log`` on the same scene, then read the log for the first ``LifetimeError``.
#. In a context with ``gi.method='rays'`` on, count the frames ``settled_image`` draws before it returns, and compare the number with ``BOUNCE_FRAMES``.

.. _shader-cost:

The size of the lit program
---------------------------

The lit program is the largest shader of a frame, and a driver that runs out of registers compiles it narrower: Mesa's Intel driver dispatches eight pixels to a hardware thread
(SIMD8) where a program of a few thousand instructions gets sixteen or thirty-two, and the instructions it spills to memory and reads back are time. ``scripts/shader_cost.py``
sizes the program without drawing a frame::

   $ python scripts/shader_cost.py                  # every named variant
   $ python scripts/shader_cost.py plain zones      # some of them
   $ python scripts/shader_cost.py --parts clearcoat,sheen --eager
   $ python scripts/shader_cost.py --edit 'old text=>new text' plain
   $ python scripts/shader_cost.py --intel run.stderr --minimum 1000

A variant is ``pbr.frag`` as the lit pass assembles it for a set of parts (:ref:`per-material-programs`), compiled by ``glslangValidator`` to SPIR-V and optimised by ``spirv-opt -O``,
which inlines every function as a driver's front end does. The table counts the instructions that make a value (``ops``), the basic blocks, the loops the optimiser kept and the texture fetches. The count is a relative size:
a vector operation is several instructions on the GPU, and a driver unrolls a loop whose trip count is constant, so a loop bounded by ``MAX_CASCADES`` is several copies there and one bounded by a uniform is one.
``--edit`` replaces a text of the source before measuring, so the cost of a section is the difference between the variant and the variant with the section's call replaced by a constant.
``--shaders DIR`` reads the sources from another copy of ``OpenGLContext/shaders``, for before and after.

``--compile`` compiles each variant, with the ``--edit`` texts applied, on the driver of an offscreen context and draws one triangle with it, which is what makes a driver compile its fragment program. With ``--gbuffer`` the triangle is drawn into a target of the eight colour attachments a frame that writes the G-buffer has: a driver leaves out the outputs no attachment receives, so a program drawn into one attachment is smaller than the one the frame runs.
Before each compile it writes ``shader_cost: compiling <variant>`` to standard error, and the ``program`` column of the ``--intel`` table shows that variant name for the program the driver lists next:

.. code-block:: console

   $ INTEL_DEBUG=fs MESA_SHADER_CACHE_DISABLE=true python scripts/shader_cost.py --compile plain cutout 2> run.stderr
   $ python scripts/shader_cost.py --intel run.stderr

``--gbuffer`` and ``--clustered`` compile the program of a frame with screen-space passes and of a scene that lists its lights by cell.
A change to the shader is measured on the hardware in a second a variant, without a scene.

``--intel`` reads the standard error of a process run with ``INTEL_DEBUG=fs`` and lists each fragment program the driver compiled: the SIMD widths that compiled and those that failed to allocate registers, the instructions,
loops, spills, fills and sends of the widest.

Code that a frame does not use is code of every pixel's register allocation, so a part of the program that a draw does not ask for is a part left out of its program, not a branch on a uniform. The debug views
(:ref:`debug-view`) and the texture layers (``texture-layers``) are compiled in only for the draws that use them, and the loops over a light's shadow cascades and over the shadow slots take their bounds from uniforms.
The lit program holds one tone curve, the display's, and not the four curves and their inverses.
The code that reads a lightmap is the ``lightmap`` part: only the draws of a material with a lightmap are drawn by a program that has it.
The blocker search and the wide filter of soft shadows are compiled in only while ``shadowsSoft`` is on; the programs of a frame with hard shadows read one 3 by 3 kernel, and changing the option compiles the programs again. ``scripts/shader_cost.py --soft`` sizes the program with them.
A light the walk skips (switched off, out of reach, outside a scope) is written as a light with every member zero, so no member of the light before it is carried round the loop; the loop carries the two sums and its counter. The ``carried`` column of ``scripts/shader_cost.py`` counts the values the loops pass from one iteration to the next.
A frame's settings that change how the lit programs are compiled (the shadow read order, the debug views, the tone curve, the listed lights, the G-buffer) are all applied before the first program is compiled, so the program holding every part, which is the largest, is compiled once at start-up and not once for each setting.

References
----------

* Khronos Group, `Vulkan specification, Queries, Timestamp Queries <https://docs.vulkan.org/spec/latest/chapters/queries.html>`_. ``vkCmdWriteTimestamp``, the meaning of ``timestampValidBits`` and the conversion of ticks with ``timestampPeriod``.
* Khronos Group, `Vulkan specification, Devices and Queues, Lost Device <https://docs.vulkan.org/spec/latest/chapters/devsandqueues.html>`_. What makes a logical device lost, and that it stays lost.
* Khronos Group, `Synchronization Validation (syncval_usage.md) <https://github.com/KhronosGroup/Vulkan-ValidationLayers/blob/main/docs/syncval_usage.md>`_, Vulkan-ValidationLayers. The hazards the layer finds (read-after-write, write-after-read, write-after-write), the message layout and how to enable it.
* Khronos Group, `GPU-Assisted Validation (gpu_validation.md) <https://github.com/KhronosGroup/Vulkan-ValidationLayers/blob/main/docs/gpu_validation.md>`_, Vulkan-ValidationLayers. The run-time shader checks, their cost and the descriptor set slot they take.
* `RenderDoc documentation, Quick Start <https://renderdoc.org/docs/getting_started/quick_start.html>`_. Capturing a frame of a Vulkan program and reading it in the event browser, texture viewer and pipeline state.
* AMD GPUOpen, `RDNA Performance Guide <https://gpuopen.com/learn/rdna-performance-guide/>`_, 22 March 2023, updated for RDNA 3. Barriers, memory, descriptors, async compute and ray tracing on Radeon, with the cost of each.
* AMD GPUOpen, `Radeon GPU Profiler <https://gpuopen.com/rgp/>`_. Event timing, wavefront occupancy, barriers and instruction timing for Vulkan and DirectX 12.
* Juha Sjoholm, `Best Practices for Using NVIDIA RTX Ray Tracing (Updated) <https://developer.nvidia.com/blog/best-practices-for-using-nvidia-rtx-ray-tracing-updated/>`_, NVIDIA Technical Blog, 25 July 2022. Acceleration structure builds, hit shading, and profiling with Nsight Graphics.
* NVIDIA, `Nsight Graphics <https://developer.nvidia.com/nsight-graphics>`_. The frame debugger and GPU trace for Vulkan and Direct3D, with a ray tracing inspector.
* Mesa 3D, `Environment variables <https://docs.mesa3d.org/envvars.html>`_. ``LP_NUM_THREADS``, the rendering threads of llvmpipe.
