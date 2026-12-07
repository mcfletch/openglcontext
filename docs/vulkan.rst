.. _vulkan:

Vulkan
======

.. rst-class:: introduction

A context made with ``api='vulkan'`` draws on a Vulkan 1.3 device through
:py:mod:`OpenGL.vk`. It draws its scene with the same raster pass and the same
shaders as ``api='webgpu'``, or by ray tracing where ``rayTracing`` is on. It
renders offscreen, with the finished frame read back, or into a GLFW window.

Requirements
------------

* A PyOpenGL that has :py:mod:`OpenGL.vk`.
* The Vulkan loader (``libvulkan1`` on Debian and Ubuntu; the graphics driver
  on Windows) and a Vulkan 1.3 driver. Mesa's lavapipe draws in software.
* For X3D volume rendering, whose shaders are generated as WGSL: ``naga``, which
  translates them to SPIR-V (``cargo install naga-cli``), found on ``PATH`` or
  named by ``OPENGLCONTEXT_NAGA``.
* ``slangc``, where a Slang source in ``OpenGLContext/shaders/slang`` is newer
  than its translation in ``shaders/compiled`` (:ref:`Slang modules <webgpu-slang>`). It is
  found on ``PATH``, or named by ``OPENGLCONTEXT_SLANGC``.
* For ray tracing, a driver with ``VK_KHR_ray_tracing_pipeline``.
* For a program of your own written in GLSL, ``glslangValidator``
  (``glslang-tools``).

``wgpu`` is not needed.

Drawing a scene
---------------

.. code-block:: python

   from OpenGLContext.context import Context
   from OpenGLContext.scenegraph.basenodes import (
       Appearance, DirectionalLight, Shape, Sphere, Viewpoint, sceneGraph,
   )
   from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

   context = Context(api='vulkan', windowsystem='vulkan', size=(1280, 720))
   context.sg = sceneGraph(children=[
       Viewpoint(position=(0, 0, 5)),
       DirectionalLight(direction=(-1, -1, -1), intensity=2.0),
       Shape(geometry=Sphere(radius=1.0), appearance=Appearance(
           material=PhysicalMaterial(baseColor=(1.0, 0.71, 0.29), metallic=1.0, roughness=0.05))),
   ])
   context.OnDraw(force=1)
   picture = context.windowsystem.readFrame()   # (720, 1280, 3) uint8, top row first
   context.releaseWindow()

``OPENGLCONTEXT_API=vulkan`` names the API for a run, as for the others.

.. _vulkan-window:

A window
--------

``windowsystem='glfw'``, or ``OPENGLCONTEXT_BACKEND=glfw``, presents the frames
to a GLFW window through a swapchain, with the events, resizing and vsync of the
other GLFW contexts:

.. code-block:: console

   $ OPENGLCONTEXT_API=vulkan OPENGLCONTEXT_BACKEND=glfw oglc-view model.glb

Windows, X11 and Wayland windows are presented to. macOS is not: its surface
needs a Metal layer.

What the raster pass draws
--------------------------

What a WebGPU context draws, with the same options and the same gaps
(:ref:`webgpu-gaps`): physically based materials and their glTF extensions,
X3D's Phong materials, shadows, image-based light, transparency, bloom, ambient
occlusion, screen-space reflections, temporal anti-aliasing, volumes, terrain,
vegetation, particles, text, picking and the overlay UI.

A glTF mesh of points or lines is drawn as one-pixel lines and points in its vertex colours, or the material's base colour where it has none;
they are not lit. A node whose ``visible`` is false (``KHR_node_visibility``) and everything under it is left out, and a shape with
``shadowOnly`` is a shadow caster and is not drawn in the frame. The exposure a glTF scene's light meter sets scales the lit surfaces as it
does on desktop GL.

``tests/unit/test_vulkan_parity.py`` draws each of the WebGPU parity scenes on
desktop GL and on Vulkan and compares the pictures.

A GPU timer is available (``Device.create_timer``), so ``dynamicResolution``
works.

.. _vulkan-ray-shadows:

Traced shadows
--------------

With ``rayTracedShadows`` on (``Context(api='vulkan', rayTracedShadows=True)``,
or ``OPENGLCONTEXT_RAY_SHADOWS=1``), on a device with ray queries, the raster
pass traces a ray from each surface to each light that casts. Those shadows are
hard-edged and have no resolution or distance limit. Everything else is drawn as
without it.

A frame of one view draws its opaque surfaces' depth first and traces the
shadows of the first four casting lights once for each pixel, ahead of the
colour passes (``shaders/slang/rt_shadow_mask.slang``), so a pixel drawn over
many times traces once. The pass reads the depth alone: a surface's normal is
its triangle's, from the depth about the pixel, turned toward the eye. The
surfaces are then shaded in one pass that writes the frame's colour and the
G-buffer together, at the depth the first pass left, so a pixel is shaded once.
A surface that may discard is shaded in the depth pass too, without its lights,
to discard where the colour pass does. Blended and transmissive surfaces,
further lights, mirror views, generated textures and frames of several views
trace as each surface is shaded.

What rays do not meet casts into shadow maps, which the surfaces read beside
their rays, so it casts as it does without the option: skinned meshes, water and
other shapes moved in their vertex stage, lines and points, and terrain,
vegetation and the other layer nodes. A scene with none of these draws no maps.
Layer nodes receive no shadows on this renderer.

* Cut-out (alpha-masked) surfaces cast the shadow of their whole triangles.
* A shape with ``shadowOnly`` (:ref:`OGLC_shadowOnly <shadowonly>`) casts into the shadow maps and the shadow rays. It is not drawn in
  the frame, the G-buffer or a pick, and reflection and occlusion rays do not hit it.

On a Radeon 8060S at 1920 by 1080, median frame times in ms with a moving
camera, with maps and traced: four shapes and a floor 1.7 and 0.6, 2,000
distinct boxes 51 and 24, ``tests/gallery/gallery.glb`` 2.6 and 1.8,
``tests/wrls/pyopenglchapel.wrl`` 1.0 and 1.0.

.. _vulkan-ray-reflections:

Traced reflections
------------------

With ``rayTracedReflections`` on (``Context(api='vulkan',
rayTracedReflections=True)``, or ``OPENGLCONTEXT_RAY_REFLECTIONS=1``), on a
device with ray queries and a table of 1,024 textures, the raster pass traces
its reflections against the scene, in place of :ref:`screen-space reflections
<screen-space-reflections>`. A surface reflects what is out of view or hidden,
as well as what is on screen. Elsewhere ``screenSpaceReflections`` decides, and
the log says why once.

The rays, the roughness limit (``ssrMaxRoughness``) and the filter are those of
the screen-space reflections: one ray a pixel at half resolution. What differs
is what a ray finds.

* A hit that was on the screen a frame ago takes the colour it had there.
* Any other hit is shaded where the ray meets it: the material's base colour,
  metalness, roughness and emission with their maps and texture transforms,
  vertex colours, the environment light with the zones that reach the surface,
  and each light that reaches it, with a traced shadow where shadows are on.
* A ray that leaves the scene keeps the environment the reflecting surface was
  lit with, which ambient occlusion then leaves as it is.
* A surface reflects with or without an environment light.

Limits of a hit that is shaded where the ray meets it:

* Normal, occlusion and light maps, the light probe grid, local fog and the
  scene's fog, and the material extensions (clearcoat, sheen, transmission and
  the rest) are not applied.
* Skinned meshes, water and other shapes moved in their vertex stage, blended
  and transmissive surfaces, and terrain, vegetation and the other layer nodes
  are not reflected.
* A reflection is not reflected in turn, except where the surface hit was on
  screen.
* The textures of the surfaces of one frame beyond 1,023 are left out, which the
  log reports.
* A rough surface that reflects a small bright light shows grain.

On a Radeon 8060S at 1920 by 1080, median frame times in ms with a moving
camera, with no reflections, screen-space and traced:

.. list-table::
   :header-rows: 1

   * - Scene
     - None
     - Screen space
     - Traced
   * - Four shapes and a floor
     - 1.8
     - 1.9
     - 1.9
   * - The hall of ``oglc-lighting-lab``
     - 2.1
     - 2.9
     - 3.0
   * - ``tests/gallery/gallery.glb``
     - 2.6
     - 3.3
     - 3.9
   * - ``tests/wrls/pyopenglchapel.wrl``
     - 1.0
     - 1.7
     - 1.8
   * - 2,000 distinct boxes
     - 50
     - 61
     - 67

.. _vulkan-ray-occlusion:

Traced ambient occlusion
------------------------

With ``rayTracedOcclusion`` on (``Context(api='vulkan',
rayTracedOcclusion=True)``, or ``OPENGLCONTEXT_RAY_OCCLUSION=1``), on a device
with ray queries, the raster pass traces its ambient occlusion against the
scene, in place of the search in the depth buffer of :ref:`ambient occlusion
<ambient-occlusion>`. It turns occlusion on whatever ``ambientOcclusion`` says.
What is out of view or hidden occludes as what is on screen does, and nothing
farther than ``ambientOcclusionRadius`` does. Elsewhere ``ambientOcclusion``
decides, and the log says why once.

* One ray a pixel at half resolution each frame, over the hemisphere above the
  surface. An occluder counts whole as far as 40 per cent of the radius and fades to
  nothing at the radius.
* The rays are filtered over their neighbours and accumulated over frames. A
  view that stays as it is draws 24 more frames, over which the grain goes.
* The correction is that of the screen-space occlusion, which scales diffuse and
  specular light by what is open. Turn ``rayTracedReflections`` on with it:
  without, a metal surface that mirrors what hides the sky from it goes dark,
  where with them it shows what it mirrors.
* Skinned meshes, water and other shapes moved in their vertex stage, blended
  and transmissive surfaces, and terrain, vegetation and the other layer nodes
  occlude nothing. Where those are what should darken a scene, the screen-space
  search sees whatever of them is in view.

On a Radeon 8060S at 1920 by 1080, in a street of the ``opengl_towns`` fantasy
city, the rays take 2.2 ms of the graphics card's time a frame and their filter
1.2 ms.

.. _vulkan-ray-gi:

Traced global illumination
--------------------------

With ``rayTracedGI`` on (``Context(api='vulkan', rayTracedGI=True)``, or ``OPENGLCONTEXT_RAY_GI=1``), on a device with ray
queries and a table of 1,024 textures, the raster pass gathers the diffuse light a surface receives from the surfaces around
it, in place of the environment's diffuse light. A surface the sun does not reach is lit by the surfaces it does reach, and
takes their colour: a white wall beside a lit red wall turns pink, and a wall beside a neon strip takes the strip's colour.
Elsewhere ``screenSpaceGI`` decides, and the log says why once. Turn ``rayTracedShadows`` on with it: the lights that
reach what a ray hits are tested with the rays of the frame's shadow casters, so without it a hit is lit as if nothing
stood between it and the light.

.. list-table::
   :header-rows: 1
   :widths: 25 12 63

   * - Field (environment variable)
     - Default
     - Meaning
   * - ``rayTracedGI`` (``OPENGLCONTEXT_RAY_GI``)
     - off
     - Trace the bounce light. It is off by default and meant for scenes lit by glowing or strongly lit local surfaces, such as a street of
       neon or a room with a sunlit patch. It is not calibrated to replace an environment's ambient light at the same exposure: a scene
       lit by an environment alone is darker with it where the sky is hidden, as the courtyard of Sponza is.
   * - ``rayTracedGIRange`` (``OPENGLCONTEXT_RAY_GI_RANGE``)
     - 30
     - How far a ray looks for a surface, in metres, from 1 to 1,000. A ray that finds none brings the environment's light
       from its direction.
   * - ``rayTracedGIRays`` (``OPENGLCONTEXT_RAY_GI_RAYS``)
     - 1
     - Rays a traced pixel sends each frame, from 1 to 4. A traced pixel stands for 2 x 2 pixels of the frame, so the
       default is a ray for a quarter of them, and 2 is a ray for a half.
   * - ``rayTracedGICell`` (``OPENGLCONTEXT_RAY_GI_CELL``)
     - 1
     - The side of a cell of the irradiance cache in metres, from 0.25 to 16. The cache is 32 x 16 x 32 cells about the camera.
   * - ``rayTracedGIIntensity`` (``OPENGLCONTEXT_RAY_GI_INTENSITY``)
     - 1
     - Multiplies the light the rays gather, from 0 to 8; 1 is the light as it arrives.

How it is drawn, each frame of one view:

* Rays leave each pixel of a target half the frame's size over the cosine-weighted hemisphere of its normal. A ray is
  walked through the nearest-depth pyramid first, for at most 24 steps. Where it meets the front of a surface the screen
  shows, within 0.5 m of it, the light is the colour the frame before gave that surface, which holds that surface's own
  bounce light: the light of further bounces gathers over the frames.
* A ray that leaves the screen, meets only the back of a surface or passes behind one is traced against the ray scene as far
  as ``rayTracedGIRange``. A hit that was on the screen a frame ago takes the colour it had. Any other hit is shaded where
  the ray meets it, as a traced reflection's hit is (:ref:`vulkan-ray-reflections`): its emission, with the maps of its
  material, and each light that reaches it with a traced shadow. The environment's light reaches it by the share of its
  hemisphere that is open, which one more ray along its normal answers. The light such a hit receives from the surfaces
  about it is read from an irradiance cache and multiplied by the hit's diffuse colour, so that the light of further bounces gathers.
* The rays are filtered by two draws over their neighbours, the first over the 5 x 5 pixels about a pixel and the second over
  the 5 x 5 three pixels apart, each weighing a neighbour by its distance and by its depth and normal against the pixel's.
  The result is accumulated over frames: the first frames are averaged evenly and later ones weigh 8 per cent. A view that
  stays as it is draws 24 more frames, over which the grain goes.
* The cache is a grid of 32 x 16 x 32 probes of ``rayTracedGICell`` metres (1 m) about the camera, which follows it. Each probe holds the
  light that arrives along each of its six axes, as the mean radiance over the cosine-weighted hemisphere of that axis, from one ray a frame
  per axis blended 10 per cent into what it held, and whether it is outside geometry (its ray met the back of a surface first). A hit
  reads the eight probes about it, weighted by distance, by how far each is in front of the hit's surface and by the share of each
  one's faces that face along its normal. A cell the window takes in starts afresh.
* The light replaces the image-based diffuse light of the lit colour: the surface's diffuse colour times the light the rays
  gathered, upsampled to the frame's size with a filter guided by depth and normal.

Where ``emissiveLights`` is on, the lamps of a glowing shape light what is near it directly, so the traced bounce light does not count
the emission of what a ray hits as light: the shape still shows its glow where it is seen and in reflections, and a ray that hits it
brings what it is lit by but not its glow (the screen march and the frame's colour, which hold the glow, are not used for those rays).
With it off the rays count it. Either way a surface near a glowing shape is lit once.

An emissive material lights what is near it through its hits: a glowing strip, sign or window needs no light node, and a
surface it cannot be seen from is dark. A small bright emitter is hit by few rays, so the light it casts shows grain, which
the filter and the frames spread out; ``rayTracedGIRays`` of 2 or more lowers it at the price of the rays.

``oglc-gi-demo`` is an alley lit by neon alone (:ref:`gi-demo`).

Ambient occlusion
~~~~~~~~~~~~~~~~~

The rays take in what stands near a surface, as occlusion does, so the diffuse light the traced bounce light leaves for
ambient occlusion to scale is none where a ray was traced: its darkening of the diffuse light has nothing to act on, and the
bounce light is not darkened twice. What ambient occlusion still scales is the specular light, which traced reflections
replace where they are on. ``rayTracedOcclusion`` traces rays of its own for that; leave it off with ``rayTracedGI``
unless the specular occlusion of a surface without reflections is wanted.

On a Radeon 8060S through Mesa, drawing 3840 by 2160 from 1920 by 1080 (``temporalAA='taau'``, ``renderScale=0.5``) in the
courtyard of the Khronos Sponza under a sun, with traced shadows, reflections and occlusion, one ray a traced pixel, the graphics
card's time (timestamp queries) is 0.06 ms for the pyramid, 0.44 ms for the cache, 5.3 ms for the rays, 1.66 ms for the filter and
0.31 ms for the correction: about 7.8 ms. The frame took 18.1 ms with the traced bounce light and traced occlusion, on a machine
that was in use by others (the traced reflections read 1.74 ms against 1.5 ms in a quieter run). Before the cache, the frame took 13.9 ms with the traced bounce light, 11.4 ms with traced occlusion in its place, and
15.7 ms with both. In a street of the ``opengl_towns`` fantasy city at dusk, walked at 15 m/s with traced shadows, reflections and
occlusion, a frame takes 12.8 ms without the traced bounce light and 20.5 ms with it. ``rayTracedGIRays`` multiplies the cost of the rays, and the cost of a ray grows with the size of the ray scene and with how far
the ray goes before it hits something or leaves.

Limits:

* Normal, occlusion and light maps, the light probe grid, local fog and the scene's fog, and the material extensions
  (clearcoat, sheen, transmission and the rest) are not applied to a hit. The environment a ray brings is the scene's: the
  zones that reach the surface are not read.
* A hit that was not on the screen a frame ago is lit by the lights, its emission and the cache's light, and by nothing else:
  no ray is traced from the hit. The cache has the resolution of its cells: a patch of light smaller than a cell is spread over it. Where the
  light that reaches a place differs much from the light that reaches the surfaces it sees out of the screen's sight, the
  picture differs from a path tracer's, and ``rayTracedGIIntensity`` scales the whole.
* Skinned meshes, water and other shapes moved in their vertex stage, blended and transmissive surfaces, and terrain,
  vegetation and the other layer nodes are not in the ray scene, so rays pass through them where they are not on screen.
* Light baked into a lightmap or the probe grid is part of the surface's image-based diffuse light, and is replaced.
* A mirror (a planar reflection) takes none of it.
* The filter spreads the light over surfaces of one plane for up to 12 pixels of the half-size target, so a gradient of
  the light finer than 24 pixels of the frame is smoothed.
* A frame drawn while the ray scene is being built is left as it was, and its colour is not kept for the rays of the next: a light
  whose shadow rays pass through geometry that is not built yet would be gathered as lit.
* A frame with no frame before it (the first, a resize) traces every ray against the ray scene.
* In a closed box whose walls all glow, the light settles to the radiance that every bounce adds up to (the glow over one less the
  albedo) within 10 per cent (4 per cent short at an albedo of 0.4, 8 at 0.6 and 23 at 0.8: about 7 per cent of the light is lost in each bounce), in a
  closed box with one glowing patch it settles to the box's radiosity within 10 per cent, and in a closed box lit through a small opening it
  settles to 1.66 times its radiosity, an inaccuracy that is not explained (cells of 0.5 m give 1.4 and of 2 m give 1.8) (``tests/unit/test_vulkan_ray_gi.py`` solves it for diffuse patches). The light of a wall that is removed fades over a few tens of frames.

.. _gi-demo:

The alley
~~~~~~~~~

``oglc-gi-demo`` is a service alley 3.4 m wide and 27 m long between white plaster walls, with a brick plinth, wet stone
setts and puddles, wooden doors and crates, a rolled steel shutter, brushed steel pipes, a fire escape and a dumpster, each
wearing generated colour, roughness and normal maps (``OpenGLContext.scenegraph.surfaces``). The scene has no light but a faint moon.
What lights it glows: a magenta strip along the left wall, a cyan one along the right, an orange blade sign, a green cross,
a shop window and a doorway at the far end. The walls and the stone take the colour of the strip nearest them, and the
puddles and the wet setts show the strips through ``rayTracedReflections``.

.. code-block:: console

   $ oglc-gi-demo
   $ oglc-gi-demo --no-gi --render-scale 0.5

It opens with ``rayTracedShadows``, ``rayTracedReflections``, ``rayTracedGI``, ``bloom`` and ``temporalAA='taau'`` on, drawn at
two thirds of the window's size. ``g`` switches the bounce light (``rayTracedGI`` and ``screenSpaceGI``, so that a device
with no ray queries draws the screen-space one), ``r`` the reflections, ``b`` the bloom, ``[`` and ``]`` halve and double
``rayTracedGIIntensity`` between 0.25 and 8, and ``m`` steps the render scale among 1.0, 0.667 and 0.5. The scene is
``OpenGLContext.bin.gi_alley.Alley``, which holds no GL.

.. _vulkan-ray-tracing:

Ray tracing
-----------

With ``rayTracing`` on (``Context(api='vulkan', rayTracing=True)``, or
``OPENGLCONTEXT_RAY_TRACING=1``) every light casts a traced shadow, and smooth
metals reflect the scene around them.

.. code-block:: console

   $ oglc-raytrace -o metals.png
   $ oglc-raytrace model.glb --size 1920x1080 -o model.png

What the tracer draws:

* Every shape whose geometry gives triangles (``meshArrays``): boxes, spheres,
  cylinders, face sets, extrusions, glTF meshes. Shapes sharing a geometry node
  share its acceleration structure.
* Each material's base colour, metalness, roughness and emission. X3D and
  VRML97 ``Material`` colours are display colours and are converted to linear
  light.
* Directional, point and spot lights with their attenuation, each with a traced
  shadow. A scene with no light gets a headlight where its ``NavigationInfo``
  asks for one.
* The bound ``Viewpoint``; the first sky colour of the ``Background`` for rays
  that leave the scene.

The tracer does not draw textures, vertex colours, transparency, fog,
image-based light, skinning, instanced layers, or the nodes that draw
themselves (text, points, lines, terrain, vegetation, particles). An enclosed
room lit only from outside is dark apart from a small ambient term.

``VulkanRayTracePass.bounces`` (default 2) is how many mirror reflections a ray
follows.

.. code-block:: python

   context.backend.drawing_pass(context).bounces = 4

Ray queries
~~~~~~~~~~~

Where :py:attr:`Device.ray_queries` is true, a shader traces rays against a
:py:class:`~OpenGLContext.render.device.RayScene` from any stage:

.. code-block:: python

   from OpenGLContext.render.device import AccelerationBinding, RayGeometry, RayPlacement

   scene = device.create_ray_scene()
   scene.set([RayPlacement(RayGeometry(positions, indices), transform, data=7)])
   group = device.create_bind_group(pipeline, 0, [AccelerationBinding(0, scene)])

The slot is a ``BindingKind.ACCELERATION_STRUCTURE``. A geometry is built into
what rays traverse once, and kept while the ``RayGeometry`` is; the scene is
built again when ``set`` is given other placements, after which the bind groups
naming it are made again. A build runs ahead of the next frame submitted, so
``set`` does not wait for the graphics card. ``data`` is what a shader reads as the instance's
custom index, and ``mask`` (8 bits) says which rays meet the placement: those
whose own mask shares a bit with it.

A ``BindingKind.TEXTURE_TABLE`` slot holds an array of 2D textures that a shader
picks from by any index it computes. The slot's ``count`` is at most
:py:attr:`Device.texture_table_size`, which is 0 where the device binds none and
4,096 at most on Vulkan; a
:py:class:`~OpenGLContext.render.device.TextureTableBinding` fills it:

.. code-block:: python

   layout = BindingLayout(1, BindingKind.TEXTURE_TABLE, ShaderStages.FRAGMENT, count=1024)
   group = device.create_bind_group(pipeline, 0, [TextureTableBinding(1, (white, bricks, tiles))])

Places past the textures given read the first of them.

.. _vulkan-streaming:

Streamed worlds
---------------

A tile that a loader thread primes has its pictures decoded and digested and its
static meshes packed and bounded on that thread
(``passes/webgpuprepare.py``), so the frame that first draws it makes the
device's buffers and textures from what is ready. Vulkan fills a texture's mip
levels on the device. A mesh a loader marks ``unique`` is not compared with
others for one to share.

.. _vulkan-static-store:

Static meshes in few draws
--------------------------

Opaque meshes a loader marks ``static`` are kept as columns (``passes/webgpustore.py``)
and drawn as multi-draws: one call for each page of the shared mesh pool, set of
samplers and winding, whose matrices, instance records and indirect records are made
over the whole column at once, in the native loop of ``native/render_core`` where it is
installed (``OPENGLCONTEXT_NATIVE=off`` uses NumPy).  The native loop also records the
binds and draws of a pass's runs into the command buffer, and fits the cascades of a
directional light's shadow maps (``native/render_core/src/shadow.rs``, the arithmetic of
``passes/shadowmath.py``), which every graphics API's shadow planning calls.

The native loop is the Rust crate ``native/render_core`` (``opengl_render_core``).  It is installed with
``pip install ./native/render_core`` where a Rust toolchain (``rustup``) is present, which builds it with ``maturin``; a
build of it found on ``PYTHONPATH`` is used the same way.  Without it the loops run in NumPy and draw the same pictures
at a higher cost per frame.

On a device with a table of textures (4096 textures on the Radeon 8060S through Mesa) the
maps of these meshes are places of one table of 2048 textures (``passes/webgpumaptable.py``).
A shape's six maps are a row of a storage buffer, named in the object block, so shapes that
differ only in their textures are one run.  A material with extension maps or texture layers,
or one the table has no room for, binds its own textures and is its own run.  The table is
updated before a frame records its commands, in place or, where a frame in flight still
reads it, in a copy.  ``OPENGLCONTEXT_MAP_TABLE=0`` binds each material's textures instead.

.. _vulkan-speed:

Speed
-----

Median frame times in ms at 1920 by 1080 on a Radeon 8060S through Mesa, with
two shadow cascades and a camera that moves each frame. Each frame is timed to
the end of the GPU's work:

.. list-table::
   :header-rows: 1
   :widths: 40 20 20 20

   * - Scene
     - ``gl``
     - ``webgpu``
     - ``vulkan``
   * - four shapes and a floor
     - 4.2
     - 1.8
     - 1.6
   * - 2,000 boxes, each its own geometry and material
     - 61
     - 72
     - 52
   * - ``tests/gallery/gallery.glb`` (2.1 million triangles)
     - 7.8
     - 4.7
     - 4.4
   * - ``tests/wrls/pyopenglchapel.wrl``
     - 6.3
     - 1.4
     - 1.3

A program that draws frames one after another gets less from ``vulkan`` than
those figures suggest, because :py:meth:`submit` waits for the GPU and so the
next frame's Python work does not overlap it. Mean time per frame over 120
frames drawn back to back, the same scenes: 2.0, 77, 4.5 and 1.5 ms on
``vulkan``; 1.3, 90, 2.7 and 1.1 ms on ``webgpu``; 1.7, 73, 3.2 and 2.8 ms on
``gl``.

Choosing the device
-------------------

``OPENGLCONTEXT_VULKAN_ADAPTER`` names it: ``software`` (lavapipe),
``hardware``, or text found in the device name, joined by ``:``.
``LIBGL_ALWAYS_SOFTWARE=1`` asks for software. With nothing asked, a GPU is
taken before a CPU rasteriser. ``OPENGLCONTEXT_VULKAN_VALIDATION=1`` enables
the Khronos validation layer; its errors are logged and collect in
``context.windowsystem.device.messages``.

Using the device and the tracer directly
----------------------------------------

:py:class:`~OpenGLContext.backends.vulkan.device.VulkanDevice` implements the
engine's :py:class:`~OpenGLContext.render.device.Device` interface: buffers,
textures, samplers, render and compute pipelines, bind groups, frames,
readback, GPU timers and surfaces. ``submit`` does not wait: up to two frames
run while the next is recorded. Its programs are SPIR-V, WGSL, or Vulkan GLSL
(``layout(set = group, binding = slot)``, separate textures and samplers).
Clip space is y up with depth 0 to 1.

:py:class:`~OpenGLContext.backends.vulkan.raytracing.RayTracer` traces meshes
of your own into a storage texture:

.. code-block:: python

   import numpy as np
   from OpenGLContext.backends.vulkan.device import VulkanDevice
   from OpenGLContext.backends.vulkan.raytracing import RayInstance, RayLight, RayMesh, RayTracer
   from OpenGLContext.render.device import TextureFormat, TextureUsage

   device = VulkanDevice.create()
   mesh = RayMesh(positions, normals, indices)
   tracer = RayTracer(device)
   tracer.set_scene([RayInstance(mesh, np.eye(4))])
   target = device.create_texture(640, 480, TextureFormat.RGBA8_UNORM, TextureUsage.STORAGE)
   tracer.render(target, np.linalg.inv(view @ projection), [RayLight(direction=(0, -1, -1))])
   picture = device.read_texture(target)
   device.close()

A device that makes mip levels (``generates_mipmaps``, which the Vulkan device
does) fills a texture's chain from what has been written to its first level:

.. code-block:: python

   picture = device.create_texture(
       512, 512, TextureFormat.RGBA8_UNORM,
       TextureUsage.SAMPLED | TextureUsage.COPY_DST, mip_levels=10)
   picture.write(texels)
   device.generate_mipmaps(picture)

Each level is the one above through a linear filter, in every array layer. A 3D
or depth texture is refused with ``ValueError``.

A mesh's acceleration structure is built once and kept while the ``RayMesh``
object is; the top level structure is rebuilt when an instance, its place or
its material changes.

Limits
------

* No window on macOS.
* One graphics and compute queue.

The ray tracing shaders are in ``OpenGLContext/shaders/vulkan``, each with its
compiled ``.spv``; ``python -m OpenGLContext.backends.vulkan.shaders``
recompiles them.
