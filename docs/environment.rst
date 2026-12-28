Environment Variables
=====================

.. rst-class:: introduction

Environment variables set the defaults for OpenGLContext's rendering features
and pin them for a script or a CI run. Each switchable rendering feature is a
field on the ``ContextDefinition``, and its environment variable supplies that
field's **default**. A settings screen can show the same field and change it
while the program runs. Passes read these values through
``OpenGLContext.renderoptions``, not from the environment directly.

How values are read
-------------------

Booleans
   A boolean accepts ``1``, ``on``, ``true`` or ``yes`` for true, and ``0``,
   ``off``, ``false``, ``no`` or ``none`` for false, in any capitalisation.
   An unset variable and an empty one both mean the default. Any other value
   is ignored with a logged warning, and the default applies. A mistyped
   value therefore cannot silently reverse the setting a CI run pinned. An
   unparseable number is reported the same way.


``auto``
   The three-valued options take ``auto`` to let the engine choose. For
   example, image-based lighting and transmission reduce their own cost on a
   software rasteriser when set to ``auto``.

When they are read
   These are start-up settings: set them before the program starts.
   ``renderoptions.OPTIONS`` lists each rendering option: its field, variable,
   default, the graphics APIs that act on it and, in ``once``, whether the
   passes read the variable the first time it is needed and keep the answer.
   ``device_once`` marks those that the WebGPU and Vulkan passes read once and
   the OpenGL passes read at each asking.
   The others, such as ``OPENGLCONTEXT_LOD``, ``OPENGLCONTEXT_GPU_SKINNING``,
   ``OPENGLCONTEXT_TAA`` and ``OPENGLCONTEXT_SHADOW_DISTANCE``, are
   read each time the setting is asked for while its ``ContextDefinition``
   field is unassigned. To change a feature while the program runs, assign the
   ``ContextDefinition`` field, which takes precedence over the variable.
   Reading a field answers the variable's value or the default and assigns
   nothing.

.. _rendering-settings-nodes:

The settings nodes
   The definition holds the options of one subject in a node:
   ``shadowing``, ``lights``, ``reflections``, ``occlusion``, ``gi``,
   ``water``, ``fog``, ``quality`` and ``drawing``. A field of a node is
   written ``group.field`` here, as ``fog.density``. Give the definition a
   node or a mapping of its fields, or assign a field of the node it holds::

       ContextDefinition(reflections={'method': 'rays'}, fog={'enabled': True, 'density': 2.0})
       context.contextDefinition.quality.temporalAA = 'taa'

   ``ContextDefinition.fromConfig`` reads a node's fields from a section of its
   own, ``[contextdefinition.fog]``. ``OpenGLContext.rendersettings.merged``
   joins the mappings of two sets of keyword arguments field by field.

   The nodes are ``ShadowSettings``, ``LightSettings``, ``ReflectionSettings``,
   ``OcclusionSettings``, ``GlobalIlluminationSettings``, ``WaterSettings``,
   ``FogSettings``, ``QualitySettings`` and ``DrawingSettings`` of the
   ``OpenGLContext`` component. X3D documents of each encoding and VRML97
   worlds name them and are written with them (:doc:`x3d`).

Setting one from a program
   A program that pins a variable before it opens a context, as its command
   line asks, sets it with ``renderoptions.set_env(name, value)``, or with
   ``renderoptions.default_env(name, value)`` to leave a value the shell set.
   Either forgets the answer already kept for that variable, so the next read
   sees the new value; a write straight to ``os.environ`` would not reach a
   setting already read once. A program that needs the metallic/roughness
   pass declares ``renderer = 'pbr'`` on its context class instead, which
   leaves the environment of every later context alone.

   The engine reads the environment only through ``OpenGLContext.renderoptions``
   (``env_flag``, ``env_number``, ``env_choice``, ``env_text``, their ``_once``
   forms, and ``environment()`` for a function that takes the environment as
   a mapping), and ``OpenGLContext.userpaths`` for the platform's per-user
   directories. Ruff's banned-api check holds the engine to that; a project
   built on the engine can add ``os.environ`` and ``os.getenv`` to its own
   banned-api list the same way.

Reproducible renders
   To start a subprocess whose render must be reproducible, build its
   environment with ``renderoptions.clean_environment()``, then pass the values
   the render needs. It removes every ``OPENGLCONTEXT_`` variable except:

   * the two marked *presentation* (``OPENGLCONTEXT_HIDDEN`` and
     ``OPENGLCONTEXT_NO_VSYNC``);
   * those in ``renderoptions.INHERITED``: sound and diagnostics, the settings
     of a test run, what the Vulkan device audits and where it places buffers,
     ``OPENGLCONTEXT_PHYSICS_ENGINE``, and the paths of tools and data
     (``OPENGLCONTEXT_SLANGC``, ``OPENGLCONTEXT_NAGA``,
     ``OPENGLCONTEXT_CONTENT``, ``OPENGLCONTEXT_PARTHENON``,
     ``OPENGLCONTEXT_PROGRAM_CACHE``).

   The device choices (``OPENGLCONTEXT_EGL_DEVICE``,
   ``OPENGLCONTEXT_VULKAN_ADAPTER``, ``OPENGLCONTEXT_WEBGPU_ADAPTER``) are
   removed, so the subprocess draws on the default device unless you pass one.
   A reference image then does not depend on what the parent process had set.

Choosing the renderer
---------------------

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Variable
     - Values
     - Default
     - What it does
   * - ``OPENGLCONTEXT_PROFILE``
     - ``core``, ``compatibility``
     - ``core``
     - Which OpenGL profile the context requests. ``core`` uses GLSL
       throughout; ``compatibility`` provides the fixed-function pipeline. See
       :ref:`OpenGL core profile support <core-profile>` and
       :doc:`Core-profile rendering <renderpasses>`.
   * - ``OPENGLCONTEXT_API``
     - a registered API: ``gl``, ``gles``, ``webgpu``, ``vulkan``, or one a package registers
     - ``vulkan`` on Windows and Linux, else ``gl`` (:ref:`rendering-apis-default`)
     - The graphics API a definition's ``api`` field names where it names none.
       Either case is accepted, the variable is read once, and a value that names no
       registered API is logged once and ignored.
       A program's declared APIs outrank it (:ref:`rendering-apis-declaring`).
       ``gles`` makes an OpenGL ES 3 context through ``egl`` or ``glfw``;
       ``webgpu`` draws through wgpu with no GL context, on the ``webgpu``
       window system. Neither has a compatibility profile. See
       :doc:`rendering-apis` and :ref:`WebGPU <webgpu-window-system>`. ``OPENGLCONTEXT_WEBGPU_ADAPTER`` chooses the WebGPU adapter:
       ``hardware`` or ``software``, a backend (``vulkan``, ``opengl``, ``metal``,
       ``d3d12``), or a part of an adapter's name, joined by ``:`` as in
       ``hardware:vulkan`` or ``software:opengl``. With it unset the definition's
       ``webgpuAdapter`` applies, and then ``LIBGL_ALWAYS_SOFTWARE`` selects software.
   * - ``OPENGLCONTEXT_VULKAN_ADAPTER``
     - ``software``, ``hardware`` or part of a device's name, joined by ``:``
     - a discrete GPU, then an integrated one, then a CPU rasteriser
     - The device an ``api='vulkan'`` context draws on. With it unset,
       ``LIBGL_ALWAYS_SOFTWARE`` selects software. See :doc:`vulkan`.
   * - ``OPENGLCONTEXT_VULKAN_QUIRKS``
     - names of driver workarounds, joined by ``,``; ``-name`` forces one off
     - the rows of the quirk table that hold for the driver
     - Forces a Vulkan driver workaround (`colour-only-after-depth`) on or off. See :ref:`vulkan-empty-depth-pass`.
   * - ``OPENGLCONTEXT_VULKAN_VALIDATION``
     - ``1`` or ``0``
     - ``0``
     - Enables the Khronos validation layer where it is installed.
   * - ``OPENGLCONTEXT_DEBUG_TARGETS``
     - ``1`` or ``0``
     - ``0``
     - Makes the scene colour and depth the frame is drawn into, and the shadow maps, copy sources so that ``debugtargets.read`` can
       read them. The other intermediate targets are readable without it. See :ref:`frame-debug-targets`.
   * - ``OPENGLCONTEXT_MAP_TABLE``
     - ``1`` or ``0``
     - ``1``
     - Whether an ``api='vulkan'`` context reads the maps of its static meshes from one
       table of textures, which makes draws that differ only in their textures one run.
       See :ref:`vulkan-static-store`.
   * - ``OPENGLCONTEXT_STORED_FIGURES``
     - ``1`` or ``0``
     - ``1``
     - Whether an ``api='vulkan'`` context holds its skinned figures in the store of
       static meshes, which draws the figures of a page in one run, or draws them
       as crowds. See :ref:`vulkan-static-store`.
   * - ``OPENGLCONTEXT_NATIVE``
     - ``off``, or unset
     - unset
     - ``off`` computes in NumPy what the native core of ``native/render_core``
       computes where it is installed. The frames are the same.
   * - ``OPENGLCONTEXT_MIRROR_RAYS``
     - ``1`` or ``0``
     - ``1``
     - Whether the planar mirror views of an ``api='vulkan'`` context that traces shadows trace them as well.  ``0`` draws the
       reflection with no shadows, which costs about a quarter as much on a scene with a large mirror.  See :ref:`vulkan-ray-shadows`.
   * - ``OPENGLCONTEXT_SHADOW_METHOD``
     - ``maps``, ``rays``
     - ``maps``
     - The default of the definition's ``shadowing.method``: ``rays`` has an ``api='vulkan'``
       context trace shadows in its raster pass. See :ref:`vulkan-ray-shadows`.
   * - ``OPENGLCONTEXT_REFLECTIONS``
     - ``off``, ``screen``, ``rays``
     - ``off``
     - The default of the definition's ``reflections.method``: reflections of the scene traced in the depth buffer
       (``screen``), falling back to probes where the trace finds nothing, or traced by ray query by an
       ``api='vulkan'`` context (``rays``). A device with no ray queries draws ``screen`` for ``rays``.
       See :doc:`lighting-pipeline` and :ref:`vulkan-ray-reflections`.
   * - ``OPENGLCONTEXT_RAY_REFLECTION_SHARE``
     - ``1`` or ``2``
     - ``1``
     - The default of the definition's ``reflections.rayShare``: with ``2`` half the pixels of the traced reflections trace a frame, in
       a checkerboard that swaps each frame, which the filter fills in. See :ref:`vulkan-ray-reflections`.
   * - ``OPENGLCONTEXT_RAY_OCCLUSION_SHARE``
     - ``1`` or ``2``
     - ``1``
     - The default of the definition's ``occlusion.rayShare``: with ``2`` half the pixels of the traced occlusion trace a frame, in
       a checkerboard that swaps each frame, which the filter fills in. See :ref:`vulkan-ray-occlusion`.
   * - ``OPENGLCONTEXT_RAY_ALPHA``
     - ``1``, ``0``, ``off``, ``exact``, ``thinned`` or ``coarse``
     - ``1`` (``thinned``)
     - How rays meet the surfaces whose material is alpha masked: a leaf card then casts the shadow of the pixels its texture keeps, and
       reflections, bounce light, occlusion and fog shadows meet only those. ``exact`` tests the picture at every candidate. ``thinned`` does so for
       shadow rays and the rays of smooth reflections, and gives the rays that are estimates (bounce light, occlusion, rough reflections, soft shadows of
       sampled lights) a copy of each masked mesh that keeps the share of its triangles the picture keeps, as opaque triangles. ``coarse`` also gives the
       shadow rays the thinned copies, so that a leaf casts the shadow of a whole card. ``off`` (or ``0``) places such surfaces as opaque triangles.
       See :ref:`vulkan-foliage-rays`.
   * - ``OPENGLCONTEXT_RAY_JOIN``
     - ``1`` or ``0``
     - ``1``
     - Meshes of the ray scene that have one transform and one mask are traced as one structure, which is faster where they overlap
       and draws the same picture. See :ref:`vulkan-joined-rays`.
   * - ``OPENGLCONTEXT_EMISSIVE_LIGHTS``
     - ``1`` or ``0``
     - ``0``
     - The default of the definition's ``lights.emissive``: a context lights the surroundings of the shapes whose material glows. See
       :ref:`vulkan-emissive-lights` and, for desktop GL, :ref:`gl-emissive-lights`.
   * - ``OPENGLCONTEXT_EMISSIVE_THRESHOLD``
     - a number
     - ``1``
     - The default of the definition's ``lights.emissiveThreshold``: the emissive colour, in linear radiance, at which a shape lights its
       surroundings. See :ref:`vulkan-emissive-lights`.
   * - ``OPENGLCONTEXT_EMISSIVE_MERGE_DISTANCE``
     - metres
     - ``0``
     - The default of the definition's ``lights.mergeDistance``: the distance from the camera beyond which the lights of glowing
       shapes that are close together are shaded as one, 0 for never. See :ref:`vulkan-distant-lights`.
   * - ``OPENGLCONTEXT_SAMPLE_LIGHTS_FROM``
     - a number
     - ``24``
     - The default of the definition's ``lights.sampleFrom``: the number of lights listed for a tile past which the pixels of an ``api='vulkan'`` view
       with traced shadows are shaded by a selection of them, 0 for never. See :ref:`vulkan-light-selection`.
   * - ``OPENGLCONTEXT_SAMPLE_LIGHTS_SHARE``
     - ``1`` or ``2``
     - ``1``
     - The default of the definition's ``lights.sampleShare``: 2 makes the selection for half the blocks each frame. See
       :ref:`vulkan-light-selection`.
   * - ``OPENGLCONTEXT_SAMPLE_LIGHTS_NEAREST``
     - ``1`` or ``0``
     - ``0``
     - The default of the definition's ``lights.sampleNearest``: 1 shades a pixel that no block of the selection shows by the lights of the nearest block,
       where 0 shades it by every light of its tile. See :ref:`vulkan-light-selection`.
   * - ``OPENGLCONTEXT_QUALITY_ADAPT``
     - ``off``, ``resolution``, ``settings``, ``ladder``
     - ``off``
     - The default of the definition's ``quality.adapt``: what follows the GPU's frame time. ``resolution`` moves the
       render scale of a ``taau`` frame among 0.25, 0.35, 0.5, 0.588, 0.667, 0.8 and 1.0, with
       ``OPENGLCONTEXT_RENDER_SCALE`` as the largest. ``settings`` has an ``api='vulkan'`` context lower settings.
       ``ladder`` lowers settings, then the render scale. See :ref:`vulkan-quality-ladder`.
   * - ``OPENGLCONTEXT_QUALITY_TARGET_MS``
     - milliseconds, 1 to 1000
     - ``15``
     - The default of the definition's ``quality.target``: the GPU time per frame that the quality ladder and dynamic resolution aim at.
       See :ref:`vulkan-quality-ladder`.
   * - ``OPENGLCONTEXT_LEVEL_DETAIL``
     - number, 0.05 to 1
     - ``1``
     - The default of the definition's ``quality.levelDetail``: the share of the screen coverage a ``ScreenCoverageLOD`` is chosen by, so 0.5
       takes each node's coarser levels at twice the distance. See :ref:`the level of detail setting <lod-level-detail>`.
   * - ``OPENGLCONTEXT_VERTEX_LIGHTING``
     - ``off``, ``cutouts`` or ``all``
     - ``off``
     - The default of the definition's ``drawing.vertexLighting``: which draws of the GL lit pass have their lights and shadow reads evaluated at the vertices
       (``cutouts``: the alpha-masked shapes; ``all``: every opaque shape the part can draw). See :ref:`vertex-lit`.
   * - ``OPENGLCONTEXT_SHADOW_READS``
     - ``auto``, ``lazy`` or ``eager``
     - ``auto``
     - The default of the definition's ``shadowing.mapReads``: whether the GL lit programs read a light's shadow map in the light walk (``lazy``) or read every slot's map before
       it (``eager``). ``auto`` is ``eager`` on NVIDIA and Intel drivers. See :ref:`shadow-reads`.
   * - ``OPENGLCONTEXT_LIT_SHADING_RATE``
     - ``1x1``, ``2x1`` or ``2x2``
     - ``1x1``
     - The default of the definition's ``quality.shadingRate``: the pixels one run of an ``api='vulkan'`` context's lit fragment shader
       covers. See :ref:`vulkan-shading-rate`.
   * - ``OPENGLCONTEXT_VOLUMETRIC_FOG``
     - ``1`` or ``0``
     - ``0``
     - The default of the definition's ``fog.enabled``: an ``api='vulkan'`` context scatters the scene's Fog in a grid of cells
       lit by the frame's lights. See :ref:`vulkan-volumetric-fog`.
   * - ``OPENGLCONTEXT_FOG_HALO_LIGHTS``
     - ``0`` to ``8``
     - ``8``
     - The default of the definition's ``fog.haloLights``: the most lights of the volumetric fog whose glow is integrated at each
       pixel instead of in the grid. See :ref:`vulkan-fog-halos`.
   * - ``OPENGLCONTEXT_WEATHER``
     - ``1`` or ``0``
     - ``0``
     - The default of the definition's ``weather``: an ``api='vulkan'`` or ``api='webgpu'`` context draws the scene's ``Weather`` node,
       its wet surfaces, puddles and rain. See :doc:`weather`.
   * - ``OPENGLCONTEXT_RAY_MASK_LIGHTS``
     - ``4`` or ``8``
     - ``4``
     - The default of the definition's ``shadowing.maskLights``: the lights with a ray of their own whose shadows the shadow pass traces from
       the depth alone. It traces the others from the vertex normals the depth prepass writes. See :ref:`vulkan-ray-shadows`.
   * - ``OPENGLCONTEXT_RAY_FIGURES``
     - ``1`` or ``0``
     - ``1``
     - The default of the definition's ``shadowing.figures``: a traced frame poses the skinned figures the static store holds in the ray
       scene, and no shadow map draws them. See :ref:`vulkan-ray-figures`.
   * - ``OPENGLCONTEXT_RAY_WATER``
     - ``1`` or ``0``
     - ``0``
     - The default of the definition's ``water.traced``: an ``api='vulkan'``
       context shades water sheets by tracing their reflection and refraction. See :ref:`water-traced`.
   * - ``OPENGLCONTEXT_WATER_REFLECTION_SHARE``
     - ``1`` or ``4``
     - ``1``
     - The default of the definition's ``water.reflectionShare``: with ``4`` the pixels of each 2 by 2 quad of a traced water sheet share one
       reflection ray. See :ref:`water-traced`.
   * - ``OPENGLCONTEXT_WATER_REFLECTION_REACH``
     - metres
     - ``0``
     - The default of the definition's ``water.reflectionReach``: the length of a traced water sheet's reflection rays, past which they read
       the environment; ``0`` is the 10 km of the frame's other rays. See :ref:`water-traced`.
   * - ``OPENGLCONTEXT_WATER_REFLECTION_RIPPLE``
     - ``traced`` or ``shaded``
     - ``traced``
     - The default of the definition's ``water.reflectionRipple``: ``shaded`` traces a water sheet's reflection rays along the swell's
       normal and applies the ripple where the reflection is read. See :ref:`water-traced`.
   * - ``OPENGLCONTEXT_WATER_REFLECTION_SCALE``
     - ``1`` or ``0.5``
     - ``1``
     - The default of the definition's ``water.reflectionScale``: ``0.5`` traces a water sheet's reflection at half the size in a pass of
       its own. See :ref:`water-traced`.
   * - ``OPENGLCONTEXT_GI``
     - ``off``, ``screen``, ``rays``
     - ``off``
     - The default of the definition's ``gi.method``: diffuse bounce light gathered from what is on screen
       (``screen``), or traced by ray query by an ``api='vulkan'`` context (``rays``). A device with no ray queries
       draws ``screen`` for ``rays``. See :ref:`vulkan-ray-gi`.
   * - ``OPENGLCONTEXT_RAY_GI_RANGE``
     - metres, 1 to 1000
     - ``30``
     - The default of the definition's ``gi.range``: how far a ray of the traced bounce light looks for a surface.
   * - ``OPENGLCONTEXT_RAY_GI_RAYS``
     - 1 to 16
     - ``1``
     - The default of the definition's ``gi.rays``: the rays each traced pixel, which stands for 2 x 2 pixels, sends.
   * - ``OPENGLCONTEXT_RAY_GI_INTENSITY``
     - 0 to 8
     - ``1``
     - The default of the definition's ``gi.intensity``: a multiplier on the light the rays gather.
   * - ``OPENGLCONTEXT_RAY_GI_CELL``
     - metres, 0.25 to 16
     - ``1``
     - The default of the definition's ``gi.cell``: the side of a cell of the traced bounce light's irradiance cache.
   * - ``OPENGLCONTEXT_RAY_GI_FAR``
     - metres, 0 to 1000
     - ``6``
     - The default of the definition's ``gi.far``: the distance from the eye beyond which a pixel takes the traced bounce light's irradiance cache where it is and sends no ray; 0 for rays at every distance.
   * - ``OPENGLCONTEXT_RAY_GI_REFERENCE``
     - 0 to 16
     - ``0``
     - The default of the definition's ``gi.reference``: the path length of the reference trace the traced bounce light is measured against, 0 for the bounce light as it is drawn.
   * - ``OPENGLCONTEXT_NAGA``
     - a path or a command name
     - ``naga`` on ``PATH``
     - The WGSL translator an ``api='vulkan'`` context runs.
   * - ``OPENGLCONTEXT_SLANGC``
     - a path or a command name
     - ``slangc`` on ``PATH``
     - The compiler of the engine's Slang modules, run where a source is newer
       than its translation; it must be the release ``slang.COMPILER_VERSION``
       names. See :ref:`Slang modules <webgpu-slang>`.
   * - ``OPENGLCONTEXT_BACKEND``
     - ``glfw``, ``glut``, ``pygame``, ``tk``, ``wx``, ``qt``, ``egl``,
       ``wgl``, ``offscreen``, or the name a third-party window system
       registers
     - the name in ``defaultcontext.txt`` in the user's OpenGLContext
       app-data directory, otherwise the first that imports, ``glfw`` first
     - The window system a context opens on where its definition's
       ``windowsystem`` field names none.  ``qt`` needs the separate
       ``OpenGLContext-qt`` distribution. ``egl`` (Linux and Android) and
       ``wgl`` (Windows) create no window and render offscreen, and
       ``offscreen`` is whichever of the two the platform has; see
       :doc:`Rendering offscreen <offscreen>`. :ref:`Choosing a window system
       <choosing-a-window-system>` gives the whole order.
   * - ``OPENGLCONTEXT_RENDERER``
     - ``pbr``, ``vrml97``
     - ``pbr``
     - PBR is the only core-profile renderer. ``vrml97`` is accepted, logs a
       warning and draws with PBR; see :ref:`pbr-vrml97-requests`.
   * - ``OPENGLCONTEXT_LIGHTING``
     - ``auto``, ``x3d``, ``engine``
     - ``auto``
     - Which lighting rules a scene is drawn by: ``x3d`` lights it by its own
       lights and headlight alone, with X3D's attenuation; ``engine`` adds the
       studio environment and ambient fill; ``auto`` chooses ``x3d`` for a
       scene loaded from a document. See :doc:`X3D <x3d>`.
   * - ``OPENGLCONTEXT_MULTIVIEW``
     - ``auto``, ``vertex``, ``geometry``, ``sequential``
     - ``auto``
     - How a window with several views is drawn. ``auto`` uses the fastest
       strategy the driver supports. Naming a strategy pins it, for comparing
       them; if the driver cannot run it, a message is logged and another
       strategy is used. See :doc:`Several views on one window <multiview>`.

Lighting and shadows
--------------------

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Variable
     - Values
     - Default
     - What it does
   * - ``OPENGLCONTEXT_SHADOWS``
     - yes/no
     - on
     - Dynamic shadow mapping. See :doc:`Shadows <shadows>`.
   * - ``OPENGLCONTEXT_SHADOWS_SOFT``
     - yes/no
     - off
     - Percentage-closer filtering on the shadow lookup: softer edges, more
       samples per fragment.
   * - ``OPENGLCONTEXT_SHADOW_CASCADES``
     - integer 0 to 4
     - ``0``
     - Number of cascades for a directional light; more cascades give sharper
       shadows at a distance. ``0`` lets the pass choose from available video
       memory and frame rate. Set a fixed value when shadow output must be
       reproducible.
   * - ``OPENGLCONTEXT_SHADOW_DISTANCE``
     - number of scene units
     - ``0``
     - How far from the camera a directional light's shadows are made. The
       cascades are fitted to that distance and the shadows fade out over its
       last fifth. ``0`` fits them to the farthest caster.
   * - ``OPENGLCONTEXT_SHADOW_FAR_INTERVAL``
     - integer 1 to 4
     - ``1``
     - Frames between draws of each cascade beyond the nearest. ``1`` draws every
       cascade in every frame whose camera, casters or light changed; above ``1`` they are drawn in turn and used again while the
       slice each serves stays inside it. See :ref:`drawing the far cascades less often <shadows-far-interval>`.
   * - ``OPENGLCONTEXT_LAYERED_CUBE_SHADOWS``
     - yes/no
     - on
     - Draw a point light's instanced casters into all six faces of its cube map by one instanced draw. See
       :doc:`Shadows <shadows>`.
   * - ``OPENGLCONTEXT_SHADOW_SOURCE_READS``
     - 4 to 32 in fours
     - ``32``
     - Reads of a point light's shadow map across the source of a light that has a size, per surface point, on desktop GL.
       Fewer is faster and grainier. See :ref:`shadows`.
   * - ``OPENGLCONTEXT_MAXIMUM_LIGHTS``
     - integer 0 to 1024
     - ``1024``
     - The most lights a frame is shaded by, the headlight among them. A lower
       value is faster in a scene with many lights. See :ref:`many-lights`.
   * - ``OPENGLCONTEXT_SHADER_FEATURES``
     - ``auto``, ``all``, ``none``, or a list
     - ``auto``
     - The optional parts the PBR program is compiled with. ``auto`` draws each opaque shape
       with a program holding the parts its material needs and no others. ``all`` is one
       program with every part, ``none`` one with none, and a comma-separated list one with
       ``clearcoat``, ``sheen``, ``transmission``, ``extension-textures``,
       ``texture-layers``, ``planar-reflection``, ``zone-probes``, ``volume-scatter``, ``probe-grid`` or ``alpha-test``. A part
       left out lightens every pixel's shading, and a scene that draws one it left out of a
       fixed program draws without it. It takes effect when the program is compiled, at the
       first frame.
   * - ``OPENGLCONTEXT_IBL``
     - ``auto``, ``full``, ``analytic``, ``off``
     - ``auto``
     - Image-based lighting. ``full`` uses the precomputed irradiance,
       prefilter and BRDF lookup-table probe; ``analytic`` uses a cheaper sky
       approximation. See :ref:`Environment lighting <environment-lighting>`.
   * - ``OPENGLCONTEXT_IBL_INTENSITY``
     - number
     - ``1.0``
     - Scale on the ambient light from the environment.
   * - ``OPENGLCONTEXT_IBL_STUDIO_FILL``
     - number
     - ``0.15``
     - What the built-in studio environment gives a non-metal in a scene with
       lights of its own, as a fraction of its strength; ``1.0`` lights it at
       the studio's own brightness. A metal's reflection, a scene with no lights
       and an environment the scene supplies are not scaled.
   * - ``OPENGLCONTEXT_ENV_HDR``
     - path or URL
     - unset
     - An equirectangular Radiance ``.hdr`` or OpenEXR ``.exr`` image used for
       lighting and reflections and drawn as the skybox. An ``.exr`` needs the
       ``OpenGLContext[exr]`` extra. Takes precedence over
       ``OPENGLCONTEXT_ENV_CUBEMAP``.
   * - ``OPENGLCONTEXT_ENV_CUBEMAP``
     - face-name prefix
     - unset
     - Six cubemap faces named by a common prefix, for example
       ``/path/pimbackground_`` for the ``_UP``/``_DN`` face set. Used when no
       HDR image is given.
   * - ``OPENGLCONTEXT_BLOOM``
     - yes/no
     - off
     - The bright-pass bloom composite.
   * - ``OPENGLCONTEXT_TONE_MAPPING``
     - ``auto``, ``none``, ``aces_narkowicz``, ``aces_hill``,
       ``aces_hill_exposure_boost``, ``khr_pbr_neutral``
     - ``auto``
     - The tone curve. ``auto`` draws a VRML97 or X3D document with none, as
       X_ITE does, and other scenes with ``aces_narkowicz``. See
       :ref:`tone-mapping`.
   * - ``OPENGLCONTEXT_EXPOSURE``
     - number
     - ``1.0``
     - Multiplier on a lit colour before the tone curve.
   * - ``OPENGLCONTEXT_COLOR_SPACE``
     - ``auto``, ``srgb``, ``linear_when_physical_material``, ``linear``
     - ``auto``
     - Which materials are lit in linear light. ``auto`` is
       ``linear_when_physical_material``.
   * - ``OPENGLCONTEXT_MULTISAMPLING``
     - integer
     - unset
     - Samples a pixel for antialiasing, the default of
       ``ContextDefinition.multisampleSamples``; 0 or less is none. Read as
       the window is made. For the frames after a pointer event over a
       pickable scene, and with bloom on, the frame is drawn into a target
       of one sample a pixel and is not antialiased.
   * - ``OPENGLCONTEXT_ORDER_INDEPENDENT_TRANSPARENCY``
     - yes/no
     - on
     - Transparent surfaces drawn by weighted blending, in no order; ``no`` blends
       them back to front by each shape's origin. See
       :ref:`x3d-browser-options`.
   * - ``OPENGLCONTEXT_PRIMITIVE_QUALITY``
     - ``auto``, ``low``, ``medium``, ``high``
     - ``auto``
     - Sides and rings of a Sphere, Cone and Cylinder, X_ITE's counts.
       ``auto`` is ``medium`` for a document's node and the engine's own
       tessellation elsewhere. See :ref:`x3d-browser-options`.
   * - ``OPENGLCONTEXT_TEXTURE_QUALITY``
     - ``auto``, ``low``, ``medium``, ``high``
     - ``auto``
     - The filters of a texture that names none. ``auto`` is ``medium`` for
       a document's texture and ``high`` elsewhere.
   * - ``OPENGLCONTEXT_SHADING``
     - ``auto``, ``point``, ``wireframe``, ``flat``, ``gouraud``, ``phong``
     - ``auto``
     - How surfaces are shaded. ``auto`` is ``gouraud`` for a document and
       ``phong`` elsewhere. See :ref:`shading`.
   * - ``OPENGLCONTEXT_TRANSMISSION``
     - ``auto``, ``full``, ``blend``, ``off``
     - ``auto``
     - Glass (``KHR_materials_transmission``). ``full`` captures the backdrop
       and refracts it; ``blend`` is a cheaper alpha-blended approximation.
   * - ``OPENGLCONTEXT_PLANAR_REFLECTIONS``
     - yes/no
     - on
     - Mirrors and water reflect the scene around them (:doc:`reflections`).
       Off, they reflect only the sky.
   * - ``OPENGLCONTEXT_REFLECTION_VIEWS``
     - integer
     - 0
     - The most mirror views drawn in a frame; 0 is the multi-view strategy's
       own, 16 or 2.
   * - ``OPENGLCONTEXT_REFLECTION_BOUNCES``
     - integer
     - 2
     - How many reflections deep a chain of mirrors is followed; 1 is the
       mirrors in view only.
   * - ``OPENGLCONTEXT_REFLECTION_SEPARATE_VIEWS``
     - integer
     - 4
     - Of those, the most that also draw particles and text, which a shared
       draw refuses.
   * - ``OPENGLCONTEXT_REFLECTION_ATLAS``
     - share
     - 0.5
     - The reflection atlas's size as a share of the window's pixels; 0.25 where an ``api='vulkan'`` context traces shadows.
   * - ``OPENGLCONTEXT_REFLECTION_MS``
     - milliseconds
     - 0 (none)
     - A GPU time the reflections aim to stay under.
   * - ``OPENGLCONTEXT_MIRROR_PROBES``
     - flag
     - 1
     - 0 draws every mirror a view of the scene whatever probe it names
       (:ref:`mirror-probes`).
   * - ``OPENGLCONTEXT_ZONE_CAPTURE_FACES``
     - 1 to 6
     - 6
     - How many faces of a zone's environment probe are drawn in one frame.
       Fewer spreads a capture over frames. See :doc:`zones`.

How much work per frame
-----------------------

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Variable
     - Values
     - Default
     - What it does
   * - ``OPENGLCONTEXT_INSTANCING``
     - yes/no
     - on
     - Draw repeated shapes as one instanced draw. See :doc:`Instanced
       geometry <instancing>`.
   * - ``OPENGLCONTEXT_DEPTH_PREPASS``
     - ``default``, ``off``, ``opaque``, ``cutouts``, ``auto``
     - ``default``
     - The default of the definition's ``drawing.depthPrepass``: write depth before lighting, of the opaque surfaces
       (``opaque``) or of the alpha-masked ones too (``cutouts``, which ``1`` and ``yes`` also name; ``0`` and ``no``
       name ``off``). ``auto`` times the three and keeps the fastest. ``default`` leaves it to the renderer.
       See :ref:`depth-prepass`.
   * - ``OPENGLCONTEXT_OPAQUE_DEPTH_BLIT``
     - yes/no
     - on
     - Copy the opaque depth that volumes and order-independent transparency read by a depth blit rather than
       ``glCopyTexSubImage2D``. See :ref:`opaque-depth`.
   * - ``OPENGLCONTEXT_TAA``
     - ``off``, ``taa``, ``taau``
     - off
     - Temporal anti-aliasing, and with ``taau`` a resolve from ``OPENGLCONTEXT_RENDER_SCALE`` to the window's size.
       See :doc:`lighting-pipeline`.
   * - ``OPENGLCONTEXT_RENDER_SCALE``
     - 0.25 to 1.0
     - 1.0
     - The fraction of the window's width and height the scene is rendered at before a ``taau`` resolve.
       0.667, 0.588 and 0.5 are the quality, balanced and performance presets.
   * - ``OPENGLCONTEXT_TEXTURE_LOD_BIAS``
     - number
     - 0
     - Added to the mip bias log2(render scale) that material textures take while rendering below the window's size;
       negative sharpens.
   * - ``OPENGLCONTEXT_AO``
     - ``off``, ``screen``, ``rays``
     - ``off``
     - The default of the definition's ``occlusion.method``: ambient occlusion computed from the frame's depth and
       normals (``screen``), or traced by ray query by an ``api='vulkan'`` context (``rays``). It darkens indirect
       light only. See :ref:`vulkan-ray-occlusion`.
   * - ``OPENGLCONTEXT_AO_RADIUS``
     - metres
     - 0.6
     - The distance within which a surface occludes another for ambient occlusion.
   * - ``OPENGLCONTEXT_SSR_MAX_ROUGHNESS``
     - 0 to 1
     - 0.6
     - Surfaces rougher than this take no screen-space reflection.
   * - ``OPENGLCONTEXT_PROBE_GRID``
     - yes/no
     - on
     - Light what moves from the scene's ``LightProbeGrid``. ``no`` leaves the environment's own diffuse light on
       everything. See :doc:`probegrid`.
   * - ``OPENGLCONTEXT_SCENE_PROBE_GRID``
     - yes/no
     - off
     - Light a scene with no ``LightProbeGrid`` of its own from a grid the pass lays over the scene's box and keeps
       fresh. See :ref:`probegrid-scene`.
   * - ``OPENGLCONTEXT_DEBUG_VIEW``
     - name
     - off
     - Draw one input or term of the PBR lighting in place of the lit colour: ``albedo``, ``normal``, ``roughness``,
       ``metallic``, ``occlusion``, ``shadow``, ``direct-diffuse``, ``direct-specular``, ``ambient-diffuse`` or
       ``ambient-specular``. See :ref:`debug-view`.
   * - ``OPENGLCONTEXT_SHAPE_RECORDS``
     - yes/no
     - on
     - Draw each opaque shape that is one mesh from a record of what it sets and draws. The picture is the same
       either way; ``no`` draws every shape through ``Shape.Render``, for A/B timing and for debugging. See
       :ref:`shape-records`.
   * - ``OPENGLCONTEXT_TEMPORAL_VISIBILITY``
     - yes/no
     - off
     - Leave undrawn the static shapes that put no pixel on screen in the frames before, drawing each again at
       intervals to see whether it is now seen. Desktop OpenGL and OpenGL ES only. See :ref:`temporal-visibility`.
   * - ``OPENGLCONTEXT_TEMPORAL_FRAMES``
     - integer
     - ``6``
     - Frames between the draws of a shape :ref:`temporal visibility <temporal-visibility>` has left out, 2 to 16.
   * - ``OPENGLCONTEXT_MATERIAL_POOL``
     - yes/no
     - off
     - Keep the factors of every material in the pages of one uniform buffer, bound once for each 73 materials and
       indexed by a uniform, in place of a buffer for each material. The picture is the same either way. See
       :ref:`material-pool`.
   * - ``OPENGLCONTEXT_UPLOAD_MS``
     - number
     - ``0``
     - Milliseconds of a frame that may go to making GL objects for what has just arrived. See
       :ref:`upload-budget`.
   * - ``OPENGLCONTEXT_BACKGROUND_UPLOADS``
     - yes/no
     - off
     - Make a streamed world's GL buffers on a thread of its own, through a context that shares
       the window's. See :ref:`background-uploads`.
   * - ``OPENGLCONTEXT_MESH_POOL``
     - yes/no
     - off
     - Keep a streamed world's static meshes in shared buffers and draw runs of them in one call. See
       :ref:`mesh-pool`.
   * - ``OPENGLCONTEXT_DRAW_RUNS``
     - yes/no
     - on
     - Draw neighbouring meshes of a pool in the opaque pass with one multi-draw call, each draw reading its matrices from a
       table. Acts where ``OPENGLCONTEXT_MESH_POOL`` is on. See :ref:`draw-runs`.
   * - ``OPENGLCONTEXT_INSTANCE_MIN``
     - integer
     - ``4``
     - The number of copies of a shape needed before the pass draws them as
       one batch instead of one at a time.
   * - ``OPENGLCONTEXT_INSTANCE_COLLAPSE``
     - yes/no
     - on
     - Group shapes that share a geometry and a compatible appearance.
   * - ``OPENGLCONTEXT_LOD``
     - yes/no
     - on
     - Distance level of detail for procedurally tessellated geometry: the
       teapot, the quadrics (sphere, cone, cylinder) and NURBS surfaces are
       tessellated more coarsely further from the camera. Turn it off for
       full detail at every distance, for example for reference images.
   * - ``OPENGLCONTEXT_GPU_SKINNING``
     - yes/no
     - on
     - Skin a rigged mesh in the vertex shader instead of on the CPU.
   * - ``OPENGLCONTEXT_GPU_SKELETON``
     - yes/no
     - on
     - Compute the skeleton's pose on the GPU, so a crowd needs one upload.
   * - ``OPENGLCONTEXT_GPU_BLEND``
     - yes/no
     - on
     - Blend between animation clips on the GPU.
   * - ``OPENGLCONTEXT_GPU_CULL``
     - yes/no
     - on
     - Cull instanced vegetation on the GPU: the set is uploaded once and a
       compute pass keeps the instances in the view and the disc. Off, or on a
       driver without compute shaders and indirect draws, the processor
       chooses clusters of rows and uploads them.
   * - ``OPENGLCONTEXT_PICKING``
     - yes/no
     - on
     - Object-id picking. When off, the selection pass, its object-id buffer
       and its readback are skipped. Turn it off for a program that never
       picks.
   * - ``OPENGLCONTEXT_EGL_DEVICE``
     - device index
     - the first hardware device
     - The EGL device the offscreen context renders on, for a machine with
       several. ``OpenGL.EGL.devices`` lists them. An index out of range is an
       error. See :doc:`Rendering offscreen <offscreen>`.
   * - ``OPENGLCONTEXT_WGL_ANY_ACCELERATION``
     - yes/no
     - off
     - For the Windows offscreen context, accept a pixel format that does not
       report full acceleration. Some unusual or virtualised adapters offer no
       accelerated pbuffer format; with this set, the context renders slowly
       on them instead of failing. See :doc:`Rendering offscreen <offscreen>`.
   * - ``OPENGLCONTEXT_PHYSICS``
     - yes/no
     - the service on; the viewer not walking
     - The default of ``PhysicsDefinition.enabled``: ``no`` starts no world,
       makes no colliders and leaves every body where it was put. The
       viewer reads the same variable to walk the scene with gravity and
       collision instead of framing it, and ``yes`` turns that on. See
       :doc:`Physics <physics>`.
   * - ``OPENGLCONTEXT_PHYSICS_HANDLER_ERRORS``
     - ``log`` or ``raise``
     - ``log``
     - The default of ``PhysicsDefinition.handlerErrors``: ``raise`` raises an
       exception a physics handler, step code or a posted function raised from
       the next ``frame`` or ``step``, after logging it. The testing plugin sets
       ``raise`` where the variable is unset. See :doc:`Physics <physics>`.
   * - ``OPENGLCONTEXT_PHYSICS_MODE``
     - ``thread`` or ``inline``
     - ``thread``
     - The default of ``PhysicsDefinition.mode``: ``thread`` steps the world on
       a thread of its own, ``inline`` steps it in the frame. A bounded capture
       and a recorded or replayed session step inline whatever this says. A
       value that is neither is reported and ``thread`` is used. See
       :ref:`physics-service-modes`.

The window, capture and the interface
-------------------------------------

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Variable
     - Values
     - Default
     - What it does
   * - ``OPENGLCONTEXT_HIDDEN``
     - yes/no
     - off
     - *Presentation.* Render without showing a window. A hidden window
       renders and reads back the same as a visible one, so a test suite can
       open hundreds of GL contexts without covering the desktop. Not
       supported by the Qt backend, or by wx on GTK. See :doc:`Testing what you draw <testing>`.
   * - ``OPENGLCONTEXT_NO_VSYNC``
     - yes/no
     - off
     - *Presentation.* Do not wait for the compositor when swapping buffers.
   * - ``OPENGLCONTEXT_FULLSCREEN``
     - yes/no
     - off
     - Open the window filling the screen at the display's current resolution
       instead of at ``ContextDefinition.size``. This is the default for the
       ``fullscreen`` field, which a program can set and the settings screen
       offers. ``OPENGLCONTEXT_HIDDEN`` takes precedence. Supported by the
       GLFW, GLUT, Pygame and wx backends. See :ref:`Filling the screen
       <fullscreen>`.
   * - ``OPENGLCONTEXT_UI_SCALE``
     - number
     - ``1.0``
     - Multiplier on the size of the overlay interface. The window height
       already sets the font size; this scales the result. See :doc:`Overlay
       UI <overlayui>`.
   * - ``OPENGLCONTEXT_DISABLE_FPS_DISPLAY``
     - yes/no
     - off
     - Hide the frame-rate readout, which otherwise differs between two runs
       of the same capture.
   * - ``OPENGLCONTEXT_VIEW_YAW``
     - number, radians
     - ``-0.62``
     - The angle the viewer turns a model that has no camera of its own when
       it frames it, giving a three-quarter view.
   * - ``OPENGLCONTEXT_AUTO_EXIT_FRAMES``
     - integer
     - unset
     - Quit after this many frames. Together with the capture settings below,
       this takes a screenshot without anyone present. Frames drawn while the
       context's ``sceneLoader`` still has a scene loading or waiting to be
       delivered are not counted, and the capture clock below does not
       advance, so the frames counted are of the scene that was loaded.
   * - ``OPENGLCONTEXT_AUTO_EXIT_SETTLE``
     - integer
     - ``0``
     - Frames drawn after ``OPENGLCONTEXT_AUTO_EXIT_FRAMES`` and before the
       capture, with the capture clock standing still. Traced bounce light
       takes about 400 frames to settle; the capture shows the same moment of
       an animation as one without them.
   * - ``OPENGLCONTEXT_AUTO_EXIT_CAPTURE_DIR``
     - path
     - unset
     - Where the automatic capture is written.
   * - ``OPENGLCONTEXT_AUTO_EXIT_CAPTURE_NAME``
     - filename
     - the script's name
     - The file name of the automatic capture.
   * - ``OPENGLCONTEXT_CAPTURE_DELAY``
     - seconds
     - ``0.5``
     - How long the comparison harness waits for a scene to settle before
       reading the framebuffer.
   * - ``OPENGLCONTEXT_CAPTURE_FPS``
     - frames per second
     - ``60`` during a bounded run, otherwise off
     - How far a capture's world clock advances for each frame drawn. During
       a bounded run (``OPENGLCONTEXT_AUTO_EXIT_FRAMES``), the engine's clock
       counts frames from zero instead of reading the wall clock. A scene
       animated by a ``Timer`` or a ``TimeSensor`` then reaches the same point
       in every run, however long the process took to start. ``0`` keeps the
       wall clock. See :ref:`The clock a recording runs on <recording-clock>`.
   * - ``OPENGLCONTEXT_LOAD_WAIT``
     - seconds
     - ``30``
     - The longest a bounded run waits for its scene, the urls its nodes name
       and the overlay's pictures to load before it counts frames. See :doc:`Loading <loading>`.
   * - ``OPENGLCONTEXT_CAPTURE_START``
     - seconds
     - ``0``
     - The world time a capture's first frame is drawn at. A VRML97 or X3D
       world is written against seconds since 1970, and started at ``0`` its
       TimeSensors with ``startTime 0`` run at load; ``oglc-x3d-regression``
       starts each document at 2000-01-01 (``946684800``).
   * - ``OPENGLCONTEXT_GLTF_BASELINE``
     - path
     - ``tests/reference_images/gltf_baseline``
     - Where ``oglc-gltf-regression`` finds the images it compares against.
   * - ``OPENGLCONTEXT_PARTHENON``
     - path
     - ``../parthenon/parthenon.glb`` beside the checkout
     - The Parthenon ``.glb`` the glTF roster draws its ten Parthenon views from, for a checkout that is not beside the
       ``parthenon`` project (a git worktree). A view with no model is reported as failed to draw by
       ``oglc-gltf-regression`` and skipped by the suite.
   * - ``OPENGLCONTEXT_X3D_BASELINE``
     - path
     - ``tests/reference_images/x3d_baseline``
     - Where ``oglc-x3d-regression`` finds the images it compares against.

Recording a session, and making one repeatable
----------------------------------------------

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Variable
     - Values
     - Default
     - What it does
   * - ``OPENGLCONTEXT_TELEMETRY``
     - path, or ``1``
     - unset
     - Record the whole session to this JSON-lines file: every input, stamped
       with the frame that handled it; every frame's time and phase breakdown;
       every exception with its traceback; and the developer overlay's
       sections, sampled as the session runs. ``1`` writes a dated file under
       the user's app-data directory. Read it with ``python -m
       OpenGLContext.telemetry <file>``. See :doc:`Session telemetry
       <telemetry>`.
   * - ``OPENGLCONTEXT_TELEMETRY_REPLAY``
     - path
     - unset
     - Run a recorded session again: the same keys and clicks in the same
       places on the same frames, with the engine's clock driven by the
       recorded frame times.
   * - ``OPENGLCONTEXT_TELEMETRY_MAX_MB``
     - number
     - ``128``
     - Maximum size of the recording, in megabytes. Beyond it, only
       exceptions and marks are written.
   * - ``OPENGLCONTEXT_SEED``
     - integer
     - unset
     - Fix the session's randomness. ``OpenGLContext.entropy`` holds one seed
       per session and seeds the standard ``random`` and ``numpy.random``
       generators from it, so a scene that scatters vegetation or throws
       sparks renders the same way twice. It must be set before anything draws
       from a generator. See :ref:`Randomness <randomness>`.
   * - ``OPENGLCONTEXT_GLTF_HOOKS``
     - yes/no
     - ``1``
     - Whether a glTF's :ref:`OGLC_hook <hooks>` tags are read. Off, every tag
       in every file is ignored, and a tagged lake loads as the flat sheet the
       file draws. It is listed here because a tag changes what a frame shows,
       so a reference image captured with it off is of a different scene.

.. _env-diagnostics:

Sound and diagnostics
---------------------

These variables do not change what a frame looks like, so
``clean_environment()`` passes them to a subprocess unchanged. A diagnostic
switched on for a run therefore also applies to the subprocesses it starts.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Variable
     - Values
     - Default
     - What it does
   * - ``OPENGLCONTEXT_AUDIO``
     - yes/no
     - on
     - Whether the audio engine mixes at all. See :doc:`Spatial audio <audio>`.
   * - ``OPENGLCONTEXT_AUDIO_VOLUME``
     - number
     - ``1.0``
     - Master gain.
   * - ``OPENGLCONTEXT_AUDIO_MICROPHONE``
     - yes/no
     - off
     - Whether a scene's X3D ``MicrophoneSource`` and ``StreamAudioSource`` may
       open an audio input. See :ref:`audio-x3d`.
   * - ``OPENGLCONTEXT_STALL_MS``
     - milliseconds
     - unset (threshold 50)
     - Log a main-loop iteration longer than this as a stall. Setting it also
       turns stall logging on. See :ref:`the developer overlay <hud-loop>`.
   * - ``OPENGLCONTEXT_TRACE_STALLS``
     - yes/no
     - off
     - Log each stall's phase breakdown, at the default 50 ms threshold.
   * - ``OPENGLCONTEXT_STALL_TRACE``
     - path
     - unset
     - Write each slow period to this JSON-lines file, with the main thread's
       Python stack sampled during the stall. Read it with ``python -m
       OpenGLContext.stalltrace <file>``. See :ref:`Recording a slow period
       <stalltrace>`.
   * - ``OPENGLCONTEXT_DEBUG_WHEEL``
     - yes/no
     - off
     - Log each scroll notch as the GLFW backend translates it.
   * - ``OPENGLCONTEXT_PHYSICS_ENGINE``
     - ``jolt``
     - ``jolt``
     - The physics engine of the run. See :doc:`Physics <physics>`.
   * - ``OPENGLCONTEXT_PROGRAM_CACHE``
     - path, or ``0``
     - the user's cache directory
     - Where linked GL programs are kept, or off. See :ref:`program-binaries`.
   * - ``OPENGLCONTEXT_GC_BETWEEN_FRAMES``
     - yes/no
     - off
     - Collect garbage at the frame boundary. See :doc:`Viewer <viewer>`.
   * - ``OPENGLCONTEXT_VULKAN_AUDIT``
     - ``1``, ``serial`` or ``0``
     - off
     - Audit the Vulkan device's use of its resources. See :doc:`Vulkan <vulkan>`.
   * - ``OPENGLCONTEXT_VULKAN_AUDIT_FILE``
     - path
     - a file in the temporary directory
     - Where the audit writes its report.
   * - ``OPENGLCONTEXT_VULKAN_VALIDATION_FEATURES``
     - list, such as ``sync``
     - unset
     - Enable the validation layer with these checks.
   * - ``OPENGLCONTEXT_VULKAN_PLACEMENT``
     - ``auto``, ``discrete``, ``unified``
     - ``auto``
     - Which memory the Vulkan device places buffers in.
   * - ``OPENGLCONTEXT_VULKAN_MEMORY``
     - a discrete card's memory layout, such as ``window``
     - unset
     - Place buffers as that card would. See :doc:`Vulkan <vulkan>`.
   * - ``OPENGLCONTEXT_TEST_WINDOWING``
     - ``offscreen``
     - unset
     - How the test harness makes a GL context. See :doc:`Testing <testing>`.
   * - ``OPENGLCONTEXT_PERFORMANCE_TESTS``
     - yes/no
     - by the rasteriser
     - Whether performance tests run. See :doc:`Testing <testing>`.
   * - ``OPENGLCONTEXT_FORBID_DESKTOP_GL``
     - yes/no
     - off
     - A pytest run refuses desktop OpenGL imports. See :doc:`Testing <testing>`.
   * - ``OPENGLCONTEXT_GLFW_TEARDOWN``
     - the answer of the probe
     - probed
     - Whether a test process releases its GL contexts on exit. See :doc:`Testing <testing>`.
   * - ``OPENGLCONTEXT_NGG_CULLING``
     - the answer of the probe
     - probed
     - Whether the driver's vertex-stage culling is switched off. See :doc:`Testing <testing>`.

.. _env-content:

Content packs
-------------

``clean_environment()`` passes this one to a subprocess unchanged, so a run
pointed at a local copy of the content points its subprocesses there too.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Variable
     - Values
     - Default
     - What it does
   * - ``OPENGLCONTEXT_CONTENT``
     - directories, separated by ``:`` (``;`` on Windows)
     - unset
     - Directories searched for content packs before the application's store,
       laid out as ``<namespace>/<directory>``. A packaged build, a machine
       with no network or a CI job points it at a local copy and downloads
       nothing. See :ref:`Offline, packaged and CI runs <offline>`.

PyOpenGL's variable
-------------------

``PYOPENGL_PLATFORM`` belongs to PyOpenGL and selects the GL platform binding.
On Linux, leave it unset for a windowed program: PyOpenGL then loads both GLX
and EGL and uses whichever owns the current context, so a GLX toolkit and an
EGL toolkit both work in one install. Set it for an offscreen render
(``PYOPENGL_PLATFORM=egl``, or ``osmesa`` for the software rasteriser), where
there is no toolkit context to detect.
