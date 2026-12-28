.. _guide-glossary:

Glossary
========

.. rst-class:: introduction

The engine's terms in alphabetical order, each with the file that holds it and the chapter that explains it. Paths are relative to ``OpenGLContext/``, except ``native/``, which is at the root of the repository.
Each entry has a label ``guide-glossary-<term>`` that a chapter links with ``:ref:``.

.. _guide-glossary-acceleration-structure:

Acceleration structure
   A tree of boxes over triangles that a ray query walks instead of testing every triangle. A bottom level structure holds one mesh and is built once.
   A top level structure holds the placements, each an instance of a bottom level structure under a transform. The code is in ``backends/vulkan/acceleration.py``
   (``bottom_level``, ``top_level``). The device interface is ``RayScene`` in ``render/device.py``. See :doc:`ray-scene` (:ref:`guide-ray-scene-device`).

.. _guide-glossary-bounce-light:

Bounce light
   The diffuse light a surface receives from other surfaces, found by tracing rays over each pixel's hemisphere. The option is ``gi.method='rays'``. The code is in
   ``passes/device/raybounce.py`` and ``shaders/slang/rt_gi.slang``. See :doc:`global-illumination` (:ref:`guide-gi-traced`).

.. _guide-glossary-cell:
.. _guide-glossary-cells:

Cell
   A square of ground (``size`` metres in x and z) that holds the pieces of a built-up area at each of its levels of detail. The store culls cells with the
   view, and a ``ScreenCoverageLOD`` over a cell's levels picks the level. The code is ``CellLevels`` in ``scenegraph/cells.py``. The bounce light's
   irradiance cache and the fog grid use the word for their own cells, which are in :ref:`irradiance cache <guide-glossary-irradiance-cache>` and
   :ref:`froxel <guide-glossary-froxel>`. See :doc:`geometry` and :ref:`lod-cells`.

.. _guide-glossary-colour-box:

Colour box
   The range of colours the temporal resolve accepts for a pixel: the mean of the 3 by 3 neighbourhood in YCoCg plus and minus a number of standard deviations.
   A history colour outside it is moved onto its surface. The code is in ``shaders/slang/taa_resolve.slang``. See :doc:`temporal` (:ref:`guide-temporal-box`).

.. _guide-glossary-columns:
.. _guide-glossary-crowds:
.. _guide-glossary-crowds-and-columns:

Crowds and columns
   A column is an array with one row for each shape or figure, so a frame reads a thousand matrices in one NumPy operation and holds no Python object for each.
   The static store keeps its shapes as columns. A crowd is the figures that draw alike (one mesh, one material, one winding), kept as the columns of one
   instanced draw: ``CrowdRows`` and ``CrowdGroup`` in ``passes/device/crowdrows.py``, used by ``DeviceCrowds.crowds_from_columns``. See :doc:`animation`
   (:ref:`guide-animation-crowds`) and :doc:`geometry`.

.. _guide-glossary-debug-targets:

Debug targets
   The named intermediate textures of a frame (``gbuffer.normal``, ``shadow-mask``, ``reflections.traced`` and the rest) that a context reads back and draws as
   pictures with a legend. ``TARGETS`` lists them; ``names``, ``read`` and ``picture`` read them. The code is ``passes/device/debugtargets.py``.
   ``OPENGLCONTEXT_DEBUG_TARGETS=1`` also keeps the scene colour and depth. See :doc:`performance` (:ref:`frame-debug-targets`).

.. _guide-glossary-depth-prepass:

Depth prepass
   A draw of the opaque lit meshes into a depth texture before any of them is shaded, so each visible pixel is shaded once. In the Vulkan pass it runs when the frame
   traces shadows, because the shadow mask starts from its depth: ``DevicePass.prepasses`` and ``encode_prepass`` in ``passes/device/devicepass.py``. The GL pass has its own
   in ``passes/depthprepass.py``, off by default (``OPENGLCONTEXT_DEPTH_PREPASS``). See :doc:`geometry` (:ref:`guide-geometry-prepass`).

.. _guide-glossary-depth-pyramid:
.. _guide-glossary-hi-z:
.. _guide-glossary-hiz:

Depth pyramid (Hi-Z)
   Levels of the frame's depth, each texel the nearest depth of a block of the level below, from half the depth's size down to one texel. A ray that is nearer than a
   block's nearest depth crosses the block in one step. ``DepthPyramid`` in ``passes/device/screenreflections.py`` builds it with ``shaders/slang/hiz.slang``, and
   the screen-space reflections march it. The GL pass has ``passes/hiz.py``. See :doc:`reflections` (:ref:`guide-reflections-hiz`).

.. _guide-glossary-far-gi:

Far GI
   The distance ``gi.far`` (``OPENGLCONTEXT_RAY_GI_FAR``, metres, default 6) beyond which a pixel sends no bounce ray and takes the irradiance cache's light
   where it is. 0 traces at every distance. The code is ``far`` in ``passes/device/raybounce.py``. See :doc:`global-illumination`.

.. _guide-glossary-frame-block:

Frame block
   The uniform block ``Frame`` of one view: the projection, the fill light, display and fog settings, where the view's lights are in the light buffer
   (``light_info``), the projectors, the view's rectangle, the texture ``lod_bias`` and the weather. ``pack_frame`` writes it and ``FRAME_BYTES`` is its size, both in
   ``passes/device/framescene.py``. The shader side is ``shaders/slang/_frame.slang``. See :doc:`media` (:ref:`guide-media-weather`) and :doc:`temporal`
   (:ref:`guide-temporal-upscaling`).

.. _guide-glossary-froxel:

Froxel
   A cell of the volumetric fog's grid, a frustum voxel: a column of the view in x and y and a slice of its depth. The default grid is 160 by 88 by 64 cells to
   160 m, with slices spaced exponentially from 0.5 m. The code is ``FogGrid`` in ``passes/fogvolume.py`` and ``passes/device/fogpasses.py``. See :doc:`media`
   (:ref:`guide-media-fog`).

.. _guide-glossary-g-buffer:
.. _guide-glossary-gbuffer:

G-buffer
   The six attachments of 32 bytes a sample that the lit pass writes beside the lit colour: diffuse colour, octahedral normal, roughness with metallic and surface class,
   the image-based diffuse and specular light, and the specular weight. Screen-space and traced passes read them to correct the lit colour. The code is
   ``passes/device/gbuffertargets.py``. See :doc:`geometry` (:ref:`guide-geometry-gbuffer`).

.. _guide-glossary-history:

History
   The colour that a pass keeps from earlier frames and blends with the new one. The temporal resolve holds the blended colour and its weight
   (``passes/device/temporalresolve.py``). ``ColorHistory`` holds the previous finished frame for the traced passes that read it
   (``passes/device/colorhistory.py``). The ray filters keep their own accumulation. ``TemporalPlan`` drops the resolve's history when the size, the field of view,
   the view layout or the scene changed (``passes/temporalaa.py``). See :doc:`temporal` (:ref:`guide-temporal-plan`).

.. _guide-glossary-history-rejection:

History rejection
   The test that decides how much of the history a pixel keeps. The resolve clips a history colour that lies outside the colour box and lowers the weight the
   history has accumulated by the distance outside. The code is ``shaders/slang/taa_resolve.slang``. See :doc:`temporal` (:ref:`guide-temporal-resolve`).

.. _guide-glossary-irradiance-cache:

Irradiance cache
   A window of 32 by 16 by 32 probes, each ``gi.cell`` metres wide (default 1), centred on the camera. A probe holds six texels, the mean radiance over the
   cosine-weighted hemisphere of each axis direction. A bounce ray that meets a surface reads the cache in place of tracing on. The code is ``cache_window`` and
   ``CACHE_CELLS`` in ``passes/device/raybounce.py``, and ``cache_at`` in ``shaders/slang/rt_gi.slang``. See :doc:`global-illumination`.

.. _guide-glossary-jitter:

Jitter
   The sub-pixel offset added to the projection each frame, from a Halton sequence in bases 2 and 3 minus 0.5, so successive frames sample different points of each pixel.
   The cycle is 8 offsets at full size and grows to at most 32 as ``quality.renderScale`` falls. The code is ``ProjectionJitter``, ``halton`` and ``phase_count`` in
   ``passes/temporalaa.py``. See :doc:`temporal` (:ref:`guide-temporal-aliasing`).

.. _guide-glossary-kept-walk:

Kept walk
   The result of walking the scenegraph, kept from frame to frame while nothing that shapes it has changed: no node added, removed, shown or hidden. ``SceneWalk``
   in ``passes/device/framescene.py`` keeps the paths, and asks again only the top-level node that holds a ``Switch`` or ``LOD`` that chose another child. ``Settled`` in
   ``passes/device/devicepass.py`` keeps the entries of a view's shapes. See :doc:`ray-scene` (:ref:`guide-ray-scene-proxies`) and :doc:`geometry`.

.. _guide-glossary-level-of-detail:
.. _guide-glossary-levels-of-detail:
.. _guide-glossary-lod:

Level of detail
   One of several models of the same object, finest first, of which a frame draws the one its distance or its size on screen asks for. ``ScreenCoverageLOD`` in
   ``scenegraph/lod.py`` chooses by the share of the window the object covers, so a zoomed lens keeps a finer level. See :doc:`geometry`, :doc:`animation`
   (:ref:`guide-animation-lod`) and :ref:`lod-cells`.

.. _guide-glossary-light-bin:

Light bin
   The compute pass that writes the tile lists on the device. One work group takes each tile, and its 64 lanes test 64 lights at a time against the tile's rectangle.
   The code is ``LightBin`` in ``passes/device/lightbinning.py`` and ``shaders/slang/light_bin.slang``. A device whose shaders are SPIR-V compute shaders bins lights itself;
   otherwise the host does, in ``bin_rows`` of ``passes/device/lighttiles.py``. See :doc:`lighting` (:ref:`guide-lighting-tiles`).

.. _guide-glossary-light-select:

Light select
   The compute pass that chooses, once for each 2 by 2 block of pixels, which lights shade a tile that lists more than ``lights.sampleFrom``. A record of 48 words names
   the strongest lights without a ray of their own, ``SELECT_TOP`` = 8, and ``SELECT_PICKS`` = 4 lights drawn among the rest by strength. The code is
   ``LightSelect`` in ``passes/device/lightselection.py`` and ``shaders/slang/light_select.slang``. See :doc:`lighting` (:ref:`guide-lighting-selection`).

.. _guide-glossary-mesh-plan:
.. _guide-glossary-mesh-plans:
.. _guide-glossary-run-plan:
.. _guide-glossary-run-plans:

Mesh plan and run plan
   What a draw binds that does not change from frame to frame: pipeline, bind group and vertex and index buffers. A ``MeshPlan`` is made once for a mesh draw and a ``RunPlan``
   for a run of the static store, and both are kept by the pass. The encoder's ``draw_meshes`` and ``draw_runs`` take a list of draws over plans, and ``draw_mesh_rows`` and ``draw_run_rows`` rows of integers that name the plans. The code is in
   ``render/device.py`` and ``DevicePipelines.run_plan`` in ``passes/device/drawpipelines.py``. See :doc:`geometry`.

.. _guide-glossary-motion-vectors:

Motion vectors
   For each pixel, where its surface was in the previous frame, written by the motion pass from each draw's model-view of the frame before. The temporal resolve
   reprojects its history with them. The code is ``passes/device/motionbuffers.py``. See :doc:`geometry` (:ref:`guide-geometry-motion`) and :doc:`temporal`.

.. _guide-glossary-native-recorder:

Native recorder
   The Rust code that records a list of draws into a Vulkan command buffer in one call and skips the binds the draw before made. ``record_mesh_rows``,
   ``record_run_rows`` and ``record_mesh_set`` are in ``native/render_core/src/record.rs`` and the Vulkan device calls them from ``backends/vulkan/encoders.py``. A device without it binds each draw itself and the
   picture is the same. See :doc:`geometry`.

.. _guide-glossary-oit:
.. _guide-glossary-order-independent-transparency:

Order-independent transparency (OIT)
   Blending of transparent surfaces that does not depend on their draw order. The engine uses weighted blended OIT: one pass accumulates weighted colour and
   coverage into two targets and a composite pass lays the result over the frame. The option is ``orderIndependentTransparency``. The code is
   ``passes/device/oittargets.py``, ``fragment_weighted`` in ``shaders/slang/pbr_lit.slang`` and ``shaders/slang/oit.slang``. See :doc:`media` (:ref:`guide-media-oit`).

.. _guide-glossary-octahedral-normal:

Octahedral normal
   A unit vector stored as two components in -1 to 1 by folding the octahedron onto a square. The G-buffer's normal attachment holds the view-space shading normal this way
   in two 16-bit floats. The code is ``passes/normalcoding.py`` and ``shaders/slang/_octahedral.slang``. See :doc:`geometry`.

.. _guide-glossary-own-ray-lights:

Own-ray lights
   The lights that have a traced shadow of their own, at most ``OWN_RAYS`` = 8. The shadow mask traces one ray from each pixel to each of them, and a pixel's selection
   always shades them. A light with a shadow and no ray of its own is a sampled light. The code is in ``passes/device/rayshadows.py``. See :doc:`lighting`
   (:ref:`guide-lighting-selection`).

.. _guide-glossary-palette:
.. _guide-glossary-joint-palette:

Palette
   The joint palette: one storage buffer of joint matrices for the device, in which each posed mesh has a range of rows. A skinned draw carries the first joint of its
   range in the last float of its object block. The code is ``SkinPalette`` in ``passes/device/jointpalette.py``. See :doc:`animation` (:ref:`guide-animation-palette`).

.. _guide-glossary-pass-log:

Pass log
   A record of the render and compute passes of each frame, in order, with the function that opened each pass, the program of its first pipeline and the size and format
   of its target. It keeps the eight most recent frames. The code is ``PassLog`` in ``debug/passlog.py``. See :doc:`performance` (:ref:`guide-performance-passlog`).

.. _guide-glossary-placement:

Placement
   One instance in the ray scene: a ray geometry, a row-vector 4 by 4 transform, a 24-bit ``data`` word that a shader reads as the instance's custom index, an 8-bit
   ``mask`` that says which rays meet it, and a flag for alpha-tested geometry. The code is ``RayPlacement`` in ``render/rays.py``. See :doc:`ray-scene`
   (:ref:`guide-ray-scene-device`).

.. _guide-glossary-ray-filter:

Ray filter
   The filter and accumulation of traced samples at half resolution, one sample for each 2 by 2 pixels. Each pixel takes its neighbours weighted by distance, depth
   and normal, and the result blends with the frame before. The traced occlusion and the bounce light use it. The code is ``RayFilter`` in ``passes/device/rayfilter.py``
   with ``shaders/slang/ao_resolve.slang``. See :doc:`reflections` and :doc:`temporal` (:ref:`guide-temporal-hides`).

.. _guide-glossary-ray-scene:

Ray scene
   The structure every traced pass of a frame asks about: what a ray meets first, or whether it meets anything. It holds the frame's placed shapes with their materials in an
   acceleration structure. ``FrameRays`` in ``passes/device/rayrecords.py`` fills it, through ``RayScene.set`` of ``render/device.py``. See :doc:`ray-scene`.

.. _guide-glossary-rayproxy:
.. _guide-glossary-ray-proxy:

RayProxy
   A scenegraph group that draws nothing and whose shapes are in the ray scene whatever the camera does. A building drawn at levels of detail stays one placement in the
   scene while its drawn levels say ``visibleToRays`` is false. A pass without ray queries ignores the node. The code is ``scenegraph/rayproxy.py``. See :doc:`ray-scene`
   (:ref:`guide-ray-scene-proxies`).

.. _guide-glossary-reach:

Reach
   The distance at which a light's contribution falls to ``CUTOFF`` = 1/512 of a unit of radiance, or its ``range`` or ``radius`` where that is nearer. A tile lists the
   lights whose reach touches it. The code is ``reaches`` in ``passes/device/lighttiles.py``. See :doc:`lighting` (:ref:`guide-lighting-tiles`).

.. _guide-glossary-render-scale:

Render scale
   The fraction of the window's width and height at which the scene is drawn under ``quality.temporalAA='taau'``: ``quality.renderScale``, 0.25 to 1.0, default 1.0
   (``OPENGLCONTEXT_RENDER_SCALE``). The resolve produces the window's size. The code is ``scaled_size`` in ``passes/temporalaa.py`` and ``passes/temporaldriver.py``.
   See :doc:`temporal` (:ref:`guide-temporal-upscaling`).

.. _guide-glossary-sampled-light:

Sampled light
   A point or spot light that casts and has no ray of its own. The lit pass adds it unshadowed, and the sampled shadow pass estimates its shadow from two traced rays toward
   the strongest sampled lights and one toward a chosen light. ``mark_sampled`` in ``passes/device/rayshadows.py`` sets it. See :doc:`lighting` (:ref:`guide-lighting-sampled`).

.. _guide-glossary-sampled-shadows:

Sampled shadows
   The pass that traces the shadows of sampled lights at half resolution and filters the result with an à-trous filter guided by the chance amplitude of the choice. The lit pass
   multiplies the sampled light by the filtered share that reaches the pixel. The code is ``SampledShadows`` in ``passes/device/rayshadows.py``, with
   ``shaders/slang/rt_shadow_sampled.slang`` and ``rt_shadow_filter.slang``. See :doc:`lighting` (:ref:`guide-lighting-sampled`).

.. _guide-glossary-scene-target:

Scene target
   The linear HDR colour target and depth target that the frame is drawn into when ``quality.temporalAA`` is ``taa`` or ``taau``, ``quality.renderScale`` times the window's size. The resolve
   blends it into the history and the bloom composite reads the result. The code is ``passes/device/temporalresolve.py``. See :doc:`temporal`.

.. _guide-glossary-settled-still:

Settled still
   A picture drawn after every part of the frame that accumulates over time has finished: the temporal history, the ray filters and the bounce light. The context counts the
   frames those still want (``Context.framesToConverge()``) and ``settled_image`` in ``testing/scenes.py`` draws until the count is 0. The count comes from
   ``DevicePass.ask_for_convergence``. See :doc:`performance` (:ref:`guide-performance-settled`).

.. _guide-glossary-shadow-mask:

Shadow mask
   Two textures of one traced shadow for each of up to eight own-ray lights, written after the depth prepass: one ray from each visible pixel to each light, in the four channels of
   each of two ``RGBA8_UNORM`` textures at the size of the view's targets. The lit pass reads it. The code is ``ShadowMask`` in ``passes/device/rayshadows.py`` and
   ``shaders/slang/rt_shadow_mask.slang``. See :doc:`lighting` (:ref:`guide-lighting-mask`).

.. _guide-glossary-static-store:

Static store
   The device's table of opaque, unposed shapes with a static mesh, each held as a row in NumPy columns: its place in the world, the material half of its object block, its range
   on a shared page of vertices and indices, and its bounding sphere. It culls on the CPU and makes the matrices, instance records and indirect records of a whole view from
   the columns, so a shape costs no Python object per frame. The code is ``StaticStore`` in ``passes/device/staticstore.py``. See :doc:`geometry`.

.. _guide-glossary-surface-class:

Surface class
   The number in the blue channel of ``gbuffer.surface``, divided by 255: 0 where no opaque lit draw wrote the pixel, 1 for a lit surface and 5 for a mirror. The
   screen-space and traced passes read it to leave pixels they do not light. The code is ``passes/device/gbuffertargets.py`` and ``g_surface`` in ``shaders/slang/_lit_shade.slang``.
   See :doc:`geometry` (:ref:`guide-geometry-gbuffer`).

.. _guide-glossary-taau:
.. _guide-glossary-taa:

TAA and TAAU
   The two resolving modes of ``quality.temporalAA`` besides ``off``. ``taa`` blends jittered frames at the window's size. ``taau`` draws the scene at ``quality.renderScale`` of that size and
   resolves to the window's size. ``MODES`` and the frame plan are in ``passes/temporalaa.py``. See :doc:`temporal`.

.. _guide-glossary-thinned-copies:
.. _guide-glossary-thinned-copy:

Thinned copies
   For each alpha-masked mesh, a second placement with some of its cards removed and the rest opaque, which the rays that are samples of an estimate meet in place of the
   mesh: bounce light, occlusion, rough reflections and the soft shadows of sampled lights. A removed triangle keeps its number with its corners at one vertex. A hash of the card's place
   decides which cards stay, and the share kept is the fraction of the base colour map the cutoff keeps. The code is ``thinned`` in ``passes/device/rayrecords.py``. See :doc:`ray-scene`
   (:ref:`guide-ray-scene-alpha`).

.. _guide-glossary-tile-lists:
.. _guide-glossary-tile-list:

Tile lists
   For a view with more than 8 lights (``TILED_FROM``), the lights whose reach touches each tile of 32 by 32 pixels (``TILE``), as words in a storage buffer: a counter, a first
   word and a length for each tile, then the lights of each tile. A pixel shades by its tile's list. The code is ``passes/device/lighttiles.py`` and
   ``passes/device/lightbuffers.py``; the host or the light bin makes them. See :doc:`lighting` (:ref:`guide-lighting-tiles`).
