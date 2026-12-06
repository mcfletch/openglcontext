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

.. _vulkan-volumetric-fog:

Volumetric fog and light shafts
-------------------------------

With ``volumetricFog`` on (``Context(api='vulkan', volumetricFog=True)``, or ``OPENGLCONTEXT_VOLUMETRIC_FOG=1``), the scene's
bound ``Fog`` is a medium that the frame's lights scatter in, in place of a fade of the colour by distance. A light that
casts a shadow lights only the air it reaches, so light that comes through a window or between shapes shows as shafts.
``oglc-fog-demo`` (:ref:`below <vulkan-fog-demo>`) is a hall with this.

.. code-block:: python

   from OpenGLContext.scenegraph.fog import Fog

   haze = Fog(color=(1.0, 0.86, 0.70), extinction=0.04, anisotropy=0.5, ambientIntensity=0.02)
   context = Context(api='vulkan', windowsystem='vulkan', volumetricFog=True, rayTracedShadows=True)

The medium
~~~~~~~~~~

The Fog node's fields describe the medium. The new fields are carried through X3D documents as the engine's metadata set
(``OpenGLContext``), and are read in the node's own coordinates, so a transform above the node scales them as it scales
``visibilityRange``.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Field
     - Default
     - Meaning
   * - ``visibilityRange``
     - 0
     - In metres. With no ``extinction``, the extinction is ``4 / visibilityRange``, which leaves a surface at that distance
       2 per cent of its light.
   * - ``extinction``
     - 0
     - The fraction of light the medium takes out of a ray per metre, at ``baseHeight``. 0 takes it from ``visibilityRange``.
   * - ``color``
     - 0.6 0.7 0.85
     - The colour the medium scatters.
   * - ``anisotropy``
     - 0.4
     - The Henyey-Greenstein anisotropy, -1 to 1. 0 scatters evenly and a positive value scatters toward where the light is going,
       which makes the shaft of a light that is looked at brighter than the same shaft seen from the side.
   * - ``ambientIntensity``
     - 0.1
     - The radiance the medium scatters evenly from every direction, in the units of a light's intensity, tinted by ``color``.
   * - ``heightFalloff``
     - 0
     - The extinction is multiplied by ``exp(-heightFalloff * h)`` for h metres above ``baseHeight``, in 1/m. 0 is one density at every
       height.
   * - ``baseHeight``
     - 0
     - The height in metres, along the up axis, at and below which the medium has its full extinction.

A Fog with neither ``extinction`` nor ``visibilityRange`` has no medium and the frame is drawn with no fog. A ``LocalFog`` keeps
its fade by distance on the draws it covers, and a layer node (terrain, vegetation, particles) takes no fog from the scene.

The grid
~~~~~~~~

The medium is held in a grid of cells over the camera's view: ``volumetricFogGrid`` cells across the view, up it and in depth,
out to ``volumetricFogRange`` metres. The slices are spaced exponentially from 0.5 m, so a slice is 9 per cent thick at 10 m and the
cells near the eye are small.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Option
     - Default
     - Meaning
   * - ``volumetricFog``
     - off
     - The option itself (env: ``OPENGLCONTEXT_VOLUMETRIC_FOG``).
   * - ``volumetricFogGrid``
     - 160, 88, 64
     - Cells across, up and in depth, at most 320, 180 and 128. The default is 901,120 cells of four 32-bit floats: 14.4 MB for
       the grid, 43 MB with the history and the integrated copy.
   * - ``volumetricFogRange``
     - 160
     - Metres from the eye to the last slice.
   * - ``volumetricFogDensity``
     - 1
     - A scale on the Fog's extinction, 0 and up.

Each frame is three passes between the lit colour and the temporal resolve
(``shaders/slang/fog_inject.slang``, ``fog_integrate.slang``, ``fog_apply.slang``):

* Each cell takes the light the medium scatters toward the eye. A light contributes its intensity and attenuation, the
  medium's phase function and the visibility of the light from the cell, up to 16 lights (the frame's records, as the lit
  surfaces read them, except the headlight). The visibility is a ray from the cell to the light where the frame traces
  its shadows (``rayTracedShadows``), for the first four lights that cast, and a read of the shadow maps where it does
  not. A cell whose point lies behind the nearest surface of its column is sampled just in front of that surface, so
  the light of what is outside a wall or a ceiling is not scattered into the room.
* Each cell is blended with the cell the frame before had at the same place in the world, 0.1 of the new frame to
  0.9 of the history, at a point of the cell that moves over a 16-frame sequence. A moving camera reprojects the
  history. A frame whose ray scene is still being built leaves the history as it was.
* Each column of cells is integrated from the eye, which gives the light scattered toward the eye and the share of
  light that reaches it from behind, at the end of every slice.
* The lit colour is multiplied by the share at each pixel's depth and the light is added to it. The frame is then drawn as
  linear light, as it is with ``bloom``, and tone-mapped after the fog.

Beyond ``volumetricFogRange`` the last slice's medium continues to the surface, and to eight times the range for a pixel that
shows the sky.

Limits:

* Blended surfaces are fogged as if they were at the depth of the opaque surface behind them.
* A hit shaded by traced reflections takes no fog.
* The visibility of a light in the grid is that of the rays (the casters of :ref:`vulkan-ray-shadows`) or of the shadow maps,
  so a shape that neither holds casts no shaft.
* At most 16 lights scatter and the first four that cast have their visibility read; the others scatter with none.
* Devices that run WGSL (``api='webgpu'``) draw the frame with no volumetric fog.

.. _vulkan-fog-cost:

Cost
~~~~

The hall of ``oglc-fog-demo`` on a Radeon 8060S, drawn at 1920 by 1080 and upscaled to 3840 by 2160 (``temporalAA='taau'``,
``renderScale=0.5``) with bloom, in ms for a frame, the mean of 200 to 300 frames. The three passes are timed on the card with
timestamp queries.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Visibility of the lights
     - Without fog
     - With fog
     - The three passes
   * - Shadow maps
     - 4.1
     - 4.6
     - 0.52
   * - Traced shadows, reflections and occlusion
     - 7.8
     - 8.5
     - 0.54

The inject pass runs one thread for each cell (901,120 at the default grid) and the apply pass one thread for each pixel of
the rendered frame, so the grid's cells and the frame's size are what the cost follows.

.. _vulkan-fog-demo:

Demo
~~~~

.. figure:: images/demos/fog_demo.jpg
   :alt: A dark hall of red brick and pale half columns with a checkered marble floor, in a warm haze, where a shaft of orange sunlight from a window ends in a bright patch on the floor

   ``oglc-fog-demo``: the low sun comes through a window of the hall into a haze, and the glazing bars lay their shadow in the shaft.

``oglc-fog-demo`` is the hall of ``oglc-mirrors`` at dusk: a low orange sun comes in through its two windows into a haze (a
``Fog`` with an extinction of 0.04 per metre), two spots hang over the dais and the lamps on the columns are lit warm.
``f`` switches the fog, ``[`` and ``]`` halve and double its density, ``a`` steps its anisotropy, ``s`` switches the sun and
``l`` the lamps. ``--api vulkan`` is its default; ``--ray-shadows`` traces the shadows, which shadows the shafts by rays, and
``--taa taau --render-scale 0.5`` draws at half size and upscales.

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
