.. _vulkan:

Vulkan
======

.. rst-class:: introduction

Vulkan is the default graphics API on Windows and Linux
(:ref:`rendering-apis-default`). A Vulkan context draws on a Vulkan 1.3 device through
:py:mod:`OpenGL.vk`. It draws its scene with the same raster pass and the same
shaders as ``api='webgpu'``, or by ray tracing where ``rayTracing`` is on. It
renders offscreen, with the finished frame read back, or into a window.

The measurements on this page and in the rendering guide are taken on the scenes of the separate project
``openglcontext-raytrace-demo``: ``oglc-showcase`` (a petrol station at dusk), ``oglc-bridge`` (a street and canal under a
highway) and ``oglc-garden`` (a park).

The :doc:`Vulkan tutorials <tutorials/vulkan/index>` call the Vulkan API directly: a device,
compute, a triangle and a window with a swapchain. Any of the engine's tutorials draws with
Vulkan unless ``OPENGLCONTEXT_API`` names another API or the tutorial declares ``api = 'gl'``.

.. _vulkan-requirements:

Requirements
------------

* A PyOpenGL that has :py:mod:`OpenGL.vk`.
* The Vulkan loader (``libvulkan1`` on Debian and Ubuntu; the graphics driver
  on Windows) and a Vulkan 1.3 driver. Mesa's lavapipe draws in software.
* For X3D volume rendering, whose shaders are generated as WGSL: ``naga``, which
  translates them to SPIR-V (``cargo install naga-cli``), found on ``PATH`` or
  named by ``OPENGLCONTEXT_NAGA``. Without it a volume node is logged as an error
  once and left out, and the rest of the scene is drawn.
* ``slangc``, where a Slang source in ``OpenGLContext/shaders/slang`` is newer
  than its translation in ``shaders/compiled`` (:ref:`Slang modules <webgpu-slang>`). It is
  found on ``PATH``, or named by ``OPENGLCONTEXT_SLANGC``, and must be the release
  ``OpenGLContext.render.slang.COMPILER_VERSION`` names.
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

The other toolkits that can give a window's native handles open the same way:

``windowsystem='pygame'``
   An SDL window made without the ``OPENGL`` flag. The surface is made from the
   handles ``SDL_GetWindowWMInfo`` reports, which ``OpenGLContext.windowsystem.sdlinfo``
   reads through ctypes: the X window and display, the ``wl_surface`` and
   ``wl_display``, or the ``HWND``. ``SDL_VIDEODRIVER`` chooses X11 or Wayland.

``windowsystem='qt'``
   A ``QWindow`` with the Vulkan surface type, from the ``OpenGLContext-qt``
   distribution (the ``vulkan-qt`` window system). The surface is made from
   ``winId()`` and the display of Qt's native interface under the ``xcb``,
   ``wayland`` and ``windows`` platform plugins.

``windowsystem='wx'``
   A ``wx.Window`` (the ``vulkan-wx`` window system), placed in a layout like the GL
   canvas or opened in a frame of its own. The surface is made from
   ``Window.GetHandle()``, which wxPython answers with the X window under X11, the
   ``wl_surface`` under Wayland and the ``HWND`` under Windows, and from GDK's
   default display (``OpenGLContext.windowsystem.gdkinfo``). Under X11 every wx
   window has an X window of its own, so the view shares a layout with other
   controls. Under Wayland GTK 3 draws a frame's windows into the frame's one
   ``wl_surface``, so the swapchain covers the whole frame and the view has to be
   its only content. wx makes a native window only for a window that is shown, so
   ``OPENGLCONTEXT_HIDDEN`` cannot hide it.

``windowsystem='tk'``
   A plain ``tkinter.Frame`` (the ``vulkan-tk`` window system), placed in a layout
   like the GL frame or opened in a toplevel of its own. The surface is made from
   the widget's native window once Tk has mapped it, through PyOpenGL's
   ``OpenGL.Tk.vulkan.NativeWindow``: the X window and an X connection of its own
   under X11, the ``HWND`` under Windows. Tk on Wayland runs through XWayland.
   Needs a PyOpenGL that has ``OpenGL.Tk.vulkan``.

Each is the toolkit's window system with its GL context left out and its frames
presented through :class:`~OpenGLContext.windowsystem.presented.PresentedTargets`,
which holds the swapchain, the present mode and the resizing every one of them
shares.

What the raster pass draws
--------------------------

What a WebGPU context draws, with the same options and the same gaps
(:ref:`webgpu-gaps`): physically based materials and their glTF extensions,
X3D's Phong materials, shadows, image-based light, transparency, bloom, ambient
occlusion, screen-space reflections, temporal anti-aliasing, volumes, terrain,
vegetation, particles, text, picking and the overlay UI.

The points and lines of a glTF mesh (its ``POINTS``, ``LINES``, ``LINE_STRIP`` and ``LINE_LOOP`` primitives) are shaded as its
triangles are: the material and its maps, the lights, the environment probe, shadows and fog. A vertex with no normal has +Z. A point
is a square of the size ``pointProperties`` gives; without one it is 120 pixels over its distance from the viewer, from 2 to 12, as on
desktop GL. Every pixel of a point is shaded with the vertex's position, normal and texture coordinates. Lines are one pixel wide, and
glass on a line or a point is drawn opaque. A ``PointSet`` or an ``IndexedLineSet`` is drawn unlit, in its own colours. A WebGPU context
draws all of these the same way.

A node whose ``visible`` is false (``KHR_node_visibility``) and everything under it is left out, and a shape with ``shadowOnly`` is a
shadow caster and is not drawn in the frame. The exposure a glTF scene's light meter sets scales the lit surfaces as it does on desktop
GL.

``tests/unit/test_vulkan_parity.py`` draws each of the WebGPU parity scenes on
desktop GL and on Vulkan and compares the pictures. Four scenes of refracting
glass (``ACCEPTED_ON_VULKAN``) are compared with an accepted Vulkan picture in
the reference images' ``vulkan_parity`` folder in place of desktop GL's, under
the same limits; ``python -m tests.unit.test_vulkan_parity --accept`` draws
them on lavapipe.

A GPU timer is available (``Device.create_timer``), so ``dynamicResolution``
works.

.. _vulkan-ray-shadows:

Traced shadows
--------------

With ``rayTracedShadows`` on (``Context(api='vulkan', rayTracedShadows=True)``,
or ``OPENGLCONTEXT_RAY_SHADOWS=1``), on a device with ray queries, the raster
pass traces a ray from each surface to each of the first 8 lights that cast; the lights after them have
:ref:`sampled shadows <vulkan-sampled-shadows>`. Those shadows are
hard-edged and have no resolution or distance limit. Everything else is drawn as
without it.

A frame of one view draws its opaque surfaces' depth first and traces the
shadows of those lights once for each pixel, ahead of the colour passes
(``shaders/slang/rt_shadow_mask.slang``), into the four channels of each of two
textures. A pixel drawn over many times traces once, and the colour pass traces
none. For the first four lights the pass reads the depth alone: a surface's
normal is its triangle's, from the depth about the pixel, turned toward the eye.
For the lights after them it reads the surface's vertex normal, which the depth
prepass of a frame with more than four such lights writes into an attachment of
its own. ``rayTracedMaskLights`` 8 (``OPENGLCONTEXT_RAY_MASK_LIGHTS=8``) traces
all eight from the depth, with no such attachment; the shadows of the lights five
to eight then differ a little. The surfaces are then shaded in one pass that writes the frame's colour and the
G-buffer together, at the depth the first pass left, so a pixel is shaded once.
A surface that may discard (an alpha mask, an unfilled fill, a clip plane) is
shaded in the depth pass too, without its lights, to discard where the colour
pass does; any other surface's depth pass has no fragment stage. Blended and transmissive surfaces,
further lights, mirror views, generated textures and frames of several views
trace as each surface is shaded.

What rays do not meet casts into shadow maps, which the surfaces read beside
their rays, so it casts as it does without the option: skinned meshes other than the figures the static store holds (:ref:`vulkan-ray-figures`), water and
other shapes moved in their vertex stage, lines and points, and terrain,
the vegetation layers other than instanced tree meshes (:ref:`vegetation-rays`) and the other layer nodes. A scene with none of these draws no maps.
Layer nodes receive no shadows on this renderer.

* Cut-out (alpha-masked) surfaces cast the shadow of the pixels their texture keeps (:ref:`vulkan-foliage-rays`).
* A shape with ``shadowOnly`` (:ref:`OGLC_shadowOnly <shadowonly>`) casts into the shadow maps and the shadow rays. It is not drawn in
  the frame, the G-buffer or a pick, and reflection and occlusion rays do not hit it.
* A shape with ``visibleToRays`` false is not in the ray scene: no ray meets it, and its shadow comes from the shadow maps where it
  casts one, unless ``shadowByProxy`` is true, which says that a ``RayProxy`` casts it (:ref:`lod-rays`) and leaves it out of the maps of a traced frame. The shapes of a ``RayProxy`` are in the ray scene and not in the frame, the shadow maps or the bounds of the scene, and they cast
  traced shadows as they would drawn. The two stand a coarse, unchanging model in the ray scene for shapes drawn at levels of detail
  that change with the camera (:ref:`lod-rays`).

On a Radeon 8060S at 1920 by 1080, median frame times in ms with a moving
camera, with maps and traced: four shapes and a floor 1.7 and 0.6, 2,000
distinct boxes 51 and 24, ``tests/gallery/gallery.glb`` 2.6 and 1.8,
``tests/wrls/pyopenglchapel.wrl`` 1.0 and 1.0.

.. _vulkan-traced-maps:

Shadow maps of a traced frame
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The surfaces of a traced frame read a shadow map beside their rays for each of the (up to 8) lights that have one, and take the darker of the two.
The maps hold only the shapes the rays do not meet, so a frame draws a map for a light only where such a shape can shadow what the light
reaches. The frame's planning (``webgpushadow.map_policy``, ``plan_shadows``, ``map_keys``; no device) decides this:

* A point or spot light has a map where one of those shapes is within its range, the distance at which its contribution falls to 1/255 of a
  unit of radiance. A shape farther from the light than that blocks no light that reaches a surface. A light with no such shape has no map, and the next light
  that casts has its place; a light with no range (``attenuation`` constant) is shadowed by all of them.
* The planes of a spot or cube map, and a directional light's cascades, are fitted to those shapes and not to every shape of the scene, so a skyline
  far away does not stretch the depth range of a map of the street.
* A map whose frustum holds none of those shapes is a cleared depth. It is cleared once and is not drawn again while that holds, whatever the light does.
  A cube of a lamp among figures draws the faces that see a figure and no others.
* The near and far planes of a spot or cube map are on steps of a quarter of an octave, and a light keeps the planes it had while the shapes stay between them, so that
  a figure that walks does not change a map it stays within.
* A map that sees none of the shapes that move (posed figures, water, lines and points, and shapes a vertex stage places) is kept while the shapes that stand
  still are the ones it was drawn from. A map that sees one is drawn again when any shape in the frame's maps changes.
* A shape with ``shadowByProxy`` true is in no map of a traced frame: a ``RayProxy`` casts its shadow (:ref:`lod-rays`).
* A receiver beyond a cube map's far plane, which is fitted to the shapes the map holds, is lit by the light as far as that map is concerned.

In the showcase's hero at 3840 by 2160 from 1920 by 1080 on a Radeon 8060S (19 maps planned, 61 batches of posed figures in them), the frame draws 4 maps in the median in place of 19, the CPU of the
shadow stages of a frame takes 4.9 ms in place of 7.3, and the GPU's shadow passes 0.11 ms in place of 0.36. The bridge and the garden draw the sun's three cascades of figures in every frame, 0.15 to 0.2 ms of the GPU, and
their shadow stages take 2.4 to 3.7 ms in place of 4.4 to 5.0. The pictures differ from those of the maps of every caster by no more than two runs of one build differ from each other, except for a figure's shadow on the ground, which the maps now
resolve in more texels.

A frame in which layer nodes (terrain, vegetation) cast keeps every map of every light that casts, as a frame whose shadows are maps does, since a layer node's casters have no
boxes to test against a light's range. A frame with ``shadows`` off has no maps and no traced shadows. ``shadowCascades`` and ``shadowsSoft`` apply to the maps and so
to the shapes in them; the rays have neither. A device with no ray queries draws the maps of every caster (:ref:`vulkan-ray-shadows`).

.. _vulkan-ray-figures:

Figures in the ray scene
~~~~~~~~~~~~~~~~~~~~~~~~

With ``rayTracedFigures`` on (the default; ``OPENGLCONTEXT_RAY_FIGURES=0`` turns it off), a traced frame puts the skinned figures the static store holds
(:ref:`vulkan-static-store`) in the ray scene in their pose, and no shadow map draws them. Each figure has a range of one buffer of positions, which a compute
pass (``shaders/slang/ray_pose.slang``, ``passes/webgpurayfigures.py``) writes in each frame from the figure's vertices at rest, its joints and weights and the
joint palette, as the skinned vertex stage poses them. The ray scene builds a structure of each range once, in the figure's own space, and refits it over the
new positions in a frame in which the figure's range of the palette was written (``SkinPalette.written_at``), so a figure that the level of detail of its
animation (:ref:`characters-population`) poses less often, or leaves still, is refitted as often as it is posed. Its place is its instance's transform. Each frame takes one structure in 120 in turn and builds it anew where its figure was posed since it was built, so no tree is refitted
for longer than 120 frames from the pose it was built over, and a scene whose figures stand still builds nothing. A figure is a caster: shadow rays meet it, and reflection, occlusion and bounce-light rays do not. An
alpha-masked figure is tested as any masked caster is (:ref:`vulkan-foliage-rays`), from the coordinates of its triangles at rest.

The figures the store does not hold (those of the crowds' instanced columns, and a figure drawn alone before it is held) cast into the maps.
A device that fails to pose the figures logs it once and draws them into the maps from the next frame on.

On a Radeon 8060S, the 121 figures of ``oglc-showcase``'s hero path (220,000 triangles, 138,000 positions) cost 0.02 ms of GPU time to pose, 0.85 ms to
refit all of them and 2.3 ms to build all of them anew; in the walk about 37 are refitted and 2 built in a frame, for about 0.3 ms. The frame
then plans and draws no map for them, which saves 3 to 4 ms of CPU a frame at 4K drawn from 1080p.

.. _vulkan-foliage-rays:

Foliage in rays
~~~~~~~~~~~~~~~

A material that is alpha masked (``Appearance.alphaMode='MASK'``, glTF's ``MASK``) is not opaque to a ray unless its alpha is one number over the
whole surface and at least the cutoff. Where the material has a cutoff, the ray scene places its meshes as not opaque (``RayPlacement.masked``) with a hit record
(``webgpurays.TESTED``), and a ray query offers each triangle it meets as a candidate. The shader (``_ray_alpha.slang``) reads the record,
interpolates the triangle's texture coordinates at the candidate, samples the alpha of the base colour map, multiplies it by the alpha of the vertex colours
where the material has them and commits the hit where the product is at least the cutoff. The record holds the cutoff over the base colour factor's alpha
(``webgpurays.cutoff_of``), which is the raster pass's test of factor times map times vertex alpha, so a material whose factor is under its cutoff keeps no
pixel and casts no shadow. The sample is of the level the ray's footprint covers there, 0.004 radians of the distance along it, so a leaf's edge is
smooth at a distance and sharp up close. The tests of every kind of ray that meets the scene are made so:

* shadow rays toward the lights, in the lit pass, the shadow mask pass and the sampled shadows;
* reflection rays, the rays of the water, and the rays of the bounce light and the reference path trace;
* occlusion rays and the shadow rays of volumetric fog, so that light shafts come through a canopy.

A shadow ray tests at most 6 candidates and any other ray 3, and the next masked triangle it meets stops it, as the depth of a thicket of leaves does. A mesh
whose map found no place in the table of 1,024 textures (``HIT_TEXTURES``) is tested without the map's alpha.
``OPENGLCONTEXT_RAY_ALPHA`` names how rays meet masked meshes (``renderoptions.ray_alpha_mode``), ``thinned`` where it names none:

* ``exact`` tests the picture at every candidate, for every kind of ray.
* ``thinned`` tests it for the shadow rays of the lit pass and the shadow mask and the reflections of surfaces smoother than 0.25,
  and gives the rays that are samples of an estimate that the filters and the frames average a copy of each masked mesh in place of it:
  the bounce light (and its irradiance cache), traced occlusion, the reflections of surfaces of roughness 0.25 and over, the rays of the shadows of sampled
  lights, the shadow rays of volumetric fog, and the shadow rays of the hits those find. The copy keeps the cards of the mesh (a pair of triangles each) by a number hashed from the card's place, as many of
  them as the share of the base colour map's texels that the cutoff keeps, and has them whole and opaque: a ray that meets one stops there and is
  not offered the triangles one at a time. A mesh whose picture is opaque over 0.97 or more of it is placed again, opaque, as it is, and one whose picture
  is clear over all but 0.02 of it has no copy and is not met by those rays. The copy shares the mesh's record, so a hit on it is shaded from the picture's
  colour as a hit on the mesh is.
* ``coarse`` places the copies as ``thinned`` does and gives the shadow rays of the lit pass and the shadow mask the copies too: a leaf casts the shadow of the
  whole card, kept or left out by the hash, which is the average of the shadow of the picture and not its pattern.  The shadow mask of the garden's walk
  takes about half the time (``RT-REALTIME-PARITY.md`` and ``plans/VULKAN-GPU-TIME.md`` have the figures and the difference in the picture).
  Traced water's reflection ray and its rays toward the lights meet the copies as well (:ref:`vulkan-ray-water`); in ``thinned`` and ``exact`` they meet the meshes.
* ``off`` places every masked mesh as opaque, which is what stops a ray as a whole triangle.

The share is counted when the picture is uploaded (``webgpupass.picture_texture``), over at most 256 by 256 of its texels. A texture that did not come
through it has no count, and a map with no alpha below 1 is opaque; neither has a copy, and the rays that would have met one meet the mesh.
The hit record of a caster is made where the frame has none, which costs the lit pass, the shadow passes, the occlusion pass and the fog five bindings
each (the hit records, vertices, indices, the table of textures and its sampler).

A leaf lets light through when its material has ``diffuseTransmission`` (KHR_materials_diffuse_transmission, with ``diffuseTransmissionColor``):

* Where shadows are traced, a surface lit from its far side asks for its shadow from that side: the shadow map is read, and the ray started, on the side the light
  arrives from, so the shadow of the leaf itself does not darken what the sun gives through it. A frame whose shadows are maps shadows such a surface
  as desktop GL does. The shadow mask pass traced the side the eye sees and
  does not hold that answer, so a translucent surface traces its own ray toward each light where the light is behind it.
* A bounce ray or a reflection that meets a leaf from the shaded side finds it lit by the sun and the lamps through it, in the colour of the
  material's transmission colour times its factor (``light_term`` of ``_rt_scene_hit.slang``), with a shadow ray from the lit side.
  The hit record holds the factor and the colour in a word, one byte each.

Cost, on a Radeon 8060S at 3840 by 2160 from 1920 by 1080 with every ray feature on: the card's time by pass (timestamps around each pass, runs of 15
seconds, three for the garden and two for the hero), each run's passes scaled to the clock of the run it is compared with by the time of the passes that no ray
option changes. The garden's walk (``oglc-garden`` of openglcontext-raytrace-demo), in ms with ``exact`` and ``thinned``:

.. list-table::
   :header-rows: 1

   * - pass
     - exact
     - thinned
   * - bounce light, rays
     - 7.5
     - 4.2
   * - bounce light, cache
     - 1.6
     - 0.9
   * - traced reflections
     - 4.7
     - 2.5
   * - shadow mask
     - 3.1
     - 3.4
   * - traced occlusion
     - 1.2
     - 0.5
   * - volumetric fog and the lights' selection
     - 1.9
     - 1.0
   * - the passes above and the filters
     - 21.5
     - 14.2

The whole frame is 27.8 and 20.6 ms. The hero path of ``oglc-showcase`` with the bounce light off is 9.5 and 7.8 ms in the ray passes (reflections 4.8 and 3.9, sampled
shadows 1.9 and 1.2, occlusion 0.6 and 0.4) and the frame 18.6 and 16.8 ms, 15.3 ms where the sampled lights light the hits of reflections whole (the reflections 2.2 ms); with the bounce light on the ray passes are 14.0 and 11.1 ms. The bridge's quay is 14.6 and 11.4 ms
in the ray passes and its underpass 13.5 and 12.3.
A ray through a canopy meets many cards, and each one a ray query offers is a return to the shader from the traversal, so the cost
of a ray follows the cards it meets and not what the shader reads for each: reading the picture's texture coordinates and alpha at a candidate in place of a fixed value
changes no pass by more than the run-to-run difference. The shadow mask and the lit pass trace the unthinned meshes, and each thinned copy is a second instance that the rays which do not meet it pass in the top level
structure: the shadow mask takes 0.3 ms more in the garden's walk and 0.4 ms less on the quay. A shadow ray's limit of 6 candidates costs the shadow mask
0.5 ms more than a limit of 4, which darkens the garden's walk by 0.7 per cent of its mean brightness. Scenes with no masked mesh
pay 0.1 ms of the card for the passes' extra bindings. A frame with a translucent surface has the shadow mask trace the light's side of surfaces that face away
from it, which is most of its 3.2 ms in the town walk.

Limits:

* A frame of masked meshes keeps their textures in the table of 1,024 that hits read, with every other texture the rays read.
* The environment's light on a leaf from behind (the sky through it) is not applied to a hit, whose ambient is that of the environment on
  the side the ray met.
* Instanced tree meshes of a vegetation layer stand in the ray scene as proxies (:ref:`vegetation-rays`); clumps, billboards and terrain do not.
* A blended surface casts the whole shadow of an opaque one, traced or from a shadow map. Reflections, occlusion and bounce light pass it by.

.. _vulkan-joined-rays:

Meshes traced as one
~~~~~~~~~~~~~~~~~~~~

The ray scene joins meshes that have one transform and one mask into one structure (``JoinedRayGeometry``,
``OpenGLContext.passes.rayjoin``): the leaves, bark and trunk of a swaying tree become one instance of each mask, and the still surfaces
of a block of a town a few. The picture is the same. A hit's record is the placement's first record plus the geometry index of the
hit (``committed_record`` in ``_ray_alpha.slang``).

* The still meshes and the meshes that moved lately are joined. What a frame places of its own (posed figures among them) is not.
* Meshes are joined where their centres are in one cell of 256 units, up to 262,144 triangles a structure, so that a tile that
  arrives or leaves makes the structures of its own cell again and no others.
* A frame that first places a set of meshes traces each by itself. The joined structures are built in the frames after it, within the
  time a frame has for building (3 ms), and traced from the frame after the last of them is built.
* Moving meshes whose transforms come apart are traced one by one from that frame on, and those that left are not joined again.
* Still shapes that arrive together are joined among themselves and not with the shapes held before them. A shape that leaves a joined
  structure leaves the others of it traced one by one.
* The structures of the meshes by themselves are kept beside the joined ones, since a cell that changes is traced mesh by mesh until
  its joined structures are built again. Both are compacted (:ref:`vulkan-compaction`). The bottom level structures of the showcase's
  garden take 317 MB (220 MB of the meshes by themselves and 97 MB of the joined), those of the bridge quay 616 MB (353 MB and 263 MB).

On the Radeon 8060S at 3840 by 2160 from 1080p with the ray options on, joining takes 2 to 3 ms off the GPU's frame on the showcase's
walks. ``OPENGLCONTEXT_RAY_JOIN=0`` traces every mesh by itself.

.. _vulkan-lights:

Lights
------

A frame of an ``api='vulkan'`` or ``api='webgpu'`` context has as many lights as the scene has. The lights are records of a storage
buffer, 96 bytes each. The device's storage buffer range divided by 96 is how many a frame holds: about 1.3 million where the range is
128 MB. The lit surface reads a light by its index, and the frame block holds none.

A view with 8 lights or fewer shades each pixel by all of them. A view with more is divided into tiles of 32 by 32 pixels, and each tile
lists the lights that reach it. A compute pass (``shaders/slang/light_bin.slang``, ``passes/webgpulightbin.py``) makes the lists once for each
view on a device that has compute shaders, from each light's reach, which the host works out in NumPy (``webgpulights.py``, which also makes
the lists itself on a device with none). The pass is a work group for each tile, whose 64 lanes test 64 lights at a time
(``tests/unit/test_vulkan_light_bin.py``). A pixel shades by the lights of its tile. A light reaches as far as its colour, intensity and
attenuation leave 1/512 of a unit of radiance, or as far as its ``radius`` or range if that is nearer, so a tiled view differs from the loop
over all the lights by less than half a level of an 8-bit channel. A directional light and a light that attenuation does not end are in every
tile. A tile's list is as long as the number of lights that reach it, in the order of the light buffer. A view that draws a depth prepass is
binned after it, and a light whose reach is wholly behind the farthest surface of a tile is left out of that tile's list. The lists of a view take at most 4 million
words (16 MB). A view whose lists would take more than nine tenths of that room (``webgpulights.listed_words`` counts them from the lights' reaches)
is listed by the host, which leaves the weakest lights out of every tile, in place of by the pass: the work groups take their words in no fixed
order, so the tiles that found no room would change from frame to frame.

Shading by the loop over every light costs the GPU in proportion to the lights of the scene, and shading by tiles in proportion to the lights
that reach a pixel. On the Radeon 8060S at 1920 by 1080, with 200 boxes and a floor under point lights, one to each 8.4 square metres of
floor (about three reach a pixel, and the camera sees 14 of them), median of 60 frames, the loop takes this many milliseconds longer than
tiles do:

.. list-table::
   :header-rows: 1

   * - Lights
     - 20
     - 100
     - 300
     - 1,000
     - 3,000
   * - Loop less tiles, ms
     - 0.9
     - 4.7
     - 17.4
     - 65.9
     - 222.6

The CPU makes the lights of a frame into rows of the buffer in about 4 microseconds a light, once for each view
(:class:`~OpenGLContext.passes.webgpuscene.LampTable`; a lamp whose fields are set again is made again), and works out each light's reach, which
takes 0.03 ms for 400 lights and 0.2 ms for 3,000. The binning pass takes 0.2 ms of the GPU for 395 lights over a 1920 by 1080 view. On a device
that bins on the host, the lists cost the number of (light, tile) pairs they hold: for lights of 4 m reach spread over the view, so that 75 reach
a tile at 300 lights and 700 at 3,000, 3.0 ms at 300 lights and 45 ms at 3,000 for a 1920 by 1080 view.

What a frame works out of its lamps without the camera (which slots cast a ray of their own, the lights whose ``global`` is false and what
they light under, the lights that cast a shadow and the size of the maps they ask for, and the matrices of their places) is made again where the
lamp table made its rows again, a transform above a lamp moved or a light's field was set, and is the same objects otherwise. A frame whose
camera moves over the same lamps asks each lamp for none of it.

With traced shadows on, a frame at 1920 by 1080 of the same floor and boxes takes this many milliseconds of the graphics card's time and of the
CPU (median of 60 frames, Radeon 8060S). In the first scene the lights are spread, one to each 8.4 square metres of floor with a reach of 4 m, as above;
in the second 40 by 40 metres of floor lie under all the lights, each reaching 8 m, so that about an eighth of them reach a pixel:

.. list-table::
   :header-rows: 1

   * - Lights
     - 20
     - 100
     - 300
     - 1,000
     - 3,000
   * - Spread, graphics card
     - 6.0
     - 5.4
     - 5.6
     - 6.1
     - 8.5
   * - Spread, CPU
     - 3.1
     - 4.9
     - 4.1
     - 6.6
     - 12.0
   * - Dense, graphics card
     - 4.6
     - 6.3
     - 7.8
     - 9.5
     - 15.6
   * - Dense, CPU
     - 3.2
     - 3.7
     - 4.6
     - 6.3
     - 13.1

The graphics card's time beside the frame's own is the tile lists and the selection of the lights each 2 by 2 pixels are shaded by; the CPU's is the
rows of the light buffer.

Limits:

* A light's scope (X3D's ``global`` field) applies to the first 16 lights. The lights after them light everything.
* Layer nodes (particles, terrain, vegetation, volumes) read a block of 8 lights of their own: the 8 strongest of the frame, directional
  lights first. Rain is the exception: a streak is lit by the first 16 lights of the list of the tile it is in, which holds the lights of
  the lit surfaces, the glowing shapes' among them. Traced water walks its tile's list too, so a sheet under hundreds of lights costs
  what its tile's lights cost.
* Shadow maps are made for the first 8 lights that cast, directional lights first; a traced frame skips a light that no shape its maps hold is within reach of (:ref:`vulkan-traced-maps`).
* The definition's ``maximumLights`` limits the OpenGL passes; this pass does not read it.
* A ``ParticleEmitter`` whose reach is outside the view is neither stepped nor drawn, and one under 150 pixels of radius on screen is
  stepped every third frame.

.. _vulkan-light-selection:

Selecting among the lights of a pixel
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A tile whose list holds more lights than the definition's ``sampleLightsFrom`` (default 24, ``OPENGLCONTEXT_SAMPLE_LIGHTS_FROM``; 0 shades every
light that reaches a pixel) has its pixels shaded by a selection of its lights instead of by each of them. Shading a light costs the pixel a full
evaluation of the material, so a pixel that a hundred lights reach spends its time on the hundred, most of which add less than a level of
255 each.

In a view whose shadows are traced, and which draws a prepass, a compute pass
(``shaders/slang/light_select.slang``, ``passes/webgpulightselect.py``) runs after it and makes a record for each 2 by 2 pixels from the lights of the
block's tile. Each light is weighed by the brightness it gives a rough surface at the block's corner pixel, with the normal of the triangle there (from
the depth about the pixel) and no material. The record holds:

* the 8 strongest of the lights that have no ray of their own (``SELECT_TOP``), and 4 chosen among the others (``SELECT_PICKS``), each chosen with the
  chance of its weight in the sum of the others, and the share of the others it stands for: the choice is hashed from the block, the frame's number and the
  light, so that it differs from block to block and from frame to frame;
* the irradiance of the lights it leaves out, in front of the surface and behind it, and the part of each that comes from sampled lights.

The lit surface shades the lights with a ray of their own, which a mask or its own rays shadow, the strongest 8 and the chosen 4, each with its own
normal, material and, for the sampled lights, the filtered sampled shadow (:ref:`vulkan-sampled-shadows`). A chosen light gives only the specular
light the others give; the diffuse light of the others is their irradiance at the block's corner times the surface's diffuse colour, less what the filtered
sampled shadow takes from the sampled ones as it does for the lights shaded one by one, and for a surface that lets light through the irradiance behind it
times the transmission. A frame of a scene of 200 lights, each of which reaches a quarter of the floor (``tests/unit/test_webgpu_lightselect.py``), differs
from the frame that shades every light by 0.5 levels of 255 on average over the mean of 16 frames, with the same mean brightness; one frame differs from
the mean of many by 2.4 levels, against 2.5 where every light is shaded and the shadows alone are noise. In the crane shot of ``oglc-showcase``
(395 lights) the difference from the frame that shades every light is 1.2 levels of 255 on average, where two frames that shade every light differ by
0.6, and the frame is 0.7 per cent darker. Where a frame has no temporal anti-aliasing, the choice among the lights is noise in the picture; the
temporal resolve averages it.

A surface whose reflectance at normal incidence is above 0.15 in any colour channel, which is a metal (a dielectric's is 0.04 to 0.08), is shaded by
every light that reaches it, selected from or not. All of a metal's light is specular, and a record weighs the lights without the material, so a few
chosen lights stand for the others badly: a frame of a brushed metal column between two neon strips under 40 bulbs differs from the mean of many frames by 42.8
levels of 255 with the choice, and by 0.4 with every light shaded (``TestMetal`` in ``tests/unit/test_webgpu_lightselect.py``). Such a pixel pays a full
evaluation of the material for each light of its tile. The limit is ``SELECT_SPECULAR`` of ``_light_select.slang``.

``sampleLightsShare`` 2 (``OPENGLCONTEXT_SAMPLE_LIGHTS_SHARE``, 1 by default) makes the records of half the blocks each frame, one half of a
checkerboard and then the other; a block passed over keeps the record the frame before made, so the choice of lights lags a moving camera
or light by a frame there. The pixels weigh the blocks about their own a little more, so that one whose own record is of another surface
takes a neighbour's. In the first view of ``oglc-showcase`` at 3840 by 2160 from 1080p on a Radeon 8060S the selection takes 0.58 ms in
place of 1.06 and the lit pass 4.6 in place of 4.8, and a settled frame is 1.03 mean levels from one with every light shaded, against 1.00
with a share of 1. Every block is made again in a frame that changes the view's size or the number of its lights.

A pixel takes the record of its block and of the three blocks next to it by their distance from it and by how near their surface is to its own, which the
depth of each block's corner pixel gives. A pixel on a line a pixel or two wide (a wire, a lattice, the edge of a leaf) lies between the corner pixels, and
its four blocks show the surface behind it. Where all four blocks lie at least a quarter of the pixel's distance nearer or farther, the pixel
is shaded by every light of its tile in the way of a view that selects nothing, which costs a full evaluation of the material for each light that reaches it,
and a work group of pixels pays for the dearest of them. ``sampleLightsNearest`` (``OPENGLCONTEXT_SAMPLE_LIGHTS_NEAREST``, off by default and on in the ``shared`` rung of :ref:`vulkan-quality-ladder`) shades such a
pixel by the lights of the nearest block instead; the pixel is then lit by lights chosen for another surface. On the hero path of ``oglc-showcase`` at 3840 by 2160 from 1080p
on a Radeon 8060S a frame takes 15.0 ms of GPU time in place of 16.2, and a settled still differs from one without the option by 0.06 mean levels of 255
with 0.13 per cent of its pixels over 8 levels, where two stills without it differ by 0.03 and 0.007 per cent. The garden, the quay and the underpass
take the same time with it and look the same. The differing pixels are those of the lines: up to 142 levels on one pixel of the hero, and 0.02 per cent of its pixels by more than 30.

Limits:

* The pass runs where traced shadows draw a prepass. The views that draw no prepass (mirrors, generated textures, blended and transmissive surfaces),
  and a context with no ray queries (which draws a prepass only for its G-buffer, :ref:`depth-prepass`), shade every light that reaches a pixel.
* A light's scope (X3D's ``global`` field) leaves a light out of the shading of the draws it names, as it does for every light, but the draw's
  selection is made without it: a light the scope leaves out is one of the chosen lights a draw is given and shades nothing.
* The lights that are not selected from are the ones with a ray of their own (:ref:`vulkan-sampled-shadows`), at most 8 of them, and directional lights
  that have none are selected from as the others are.
* A document's Phong materials shade by every light that reaches them.
* The pass also chooses the lights the sampled shadows trace, so it runs for a view with sampled lights whose tiles list no more lights than ``sampleLightsFrom``, and then makes only that part of the record.

.. _vulkan-sampled-shadows:

Shadows of many lights
~~~~~~~~~~~~~~~~~~~~~~

With ``rayTracedShadows`` on, the first 8 lights that cast, directional lights first and then in the scene's order, each trace a ray of
their own from the shadow mask. Every other point or spot light that casts has a sampled shadow, which costs a
fixed number of rays a pixel however many lights reach it.

A view whose shadows are traced, and which draws a prepass, traces the sampled shadows once for each 2 by 2 pixels after it, in a pass of their own
(``shaders/slang/rt_shadow_sampled.slang``), and filters them. The lights it traces are chosen by the compute pass of :ref:`vulkan-light-selection`,
which weighs the sampled lights of the pixel's tile by the brightness each gives the pixel without its material, from the normal of the triangle
(found from the depth about the pixel, as the shadow mask finds it). The two brightest trace a ray each. The others are one choice, made by their weights
with a number hashed from the block, the frame's number and the light, and one ray goes to the light chosen, its share scaled up to stand for all the
others. The pass writes, in each colour channel, the share of the light of the sampled lights that is not blocked, and the pixel's normal.
A sampled light's ray starts off the surface by the larger of 5 mm and 0.1% of the surface's distance from the eye, as the shadow mask's rays do, since the position is
found from a depth buffer whose error grows with the distance.

The shares are filtered by four steps of an a-trous filter (``rt_shadow_filter.slang``, taps 1, 2, 4 and 8 pixels apart, 3 by 3 each),
which weigh a neighbour by its distance from the pixel's plane, by how alike its normal is, and by how far its share is from the pixel's against
how far the two can be by chance, so that it averages pixels of one surface and none across an edge, and keeps an edge that the traced rays
found with no chance in it. How far a share can be by chance is half the share of the light that is in the lights traced by one ray for all of them
and in those with an area, which the pass writes with the normal. The lit surface then takes from the light its sampled lights give it the share the filtered pixel says is blocked, in each
colour channel. A share is a ratio, so the filter does not blur the surface's texture. A block whose normal no sampled light faces has no
share and is left out. On a surface narrower than a block (a rail, the ledge of a moulding, a crack), where all four blocks about a pixel may be
of that kind, the pixel takes the shares of the blocks around those four, and is shadowed as they are. The expected value is the sum with a ray for each
light; one frame of the filtered shares differs from the mean of many frames by 0.3 levels of 255, where one frame of the unfiltered ones differs
by 13 (40 bulbs and a neon strip over a column and a rough floor, ``tests/unit/test_vulkan_light_noise.py``), and the mean of the frames
is within 2 levels of a ray for each of 28 lights. The mean of the frames is within 3.5 levels of 255 of a ray for each of 12 lights over a 192 by 144 picture, which the filter
softens at the edges of shadows where several lights, each a share of the light, are blocked in turn. The shadows of the first 8 lights,
which have rays of their own, are not filtered.

Surfaces that have no prepass (the views of mirrors and generated textures, blended and transmissive surfaces) trace their sampled shadows as
they are shaded, as one choice made light by light for each pixel, with the noise of one ray a pixel and no filter; the temporal resolve averages it.
The filtered shadows ignore a draw's light scope.

A light with a source radius (``LightRecord.source_radius``, which :ref:`emissive lights <vulkan-emissive-lights>` set) has its ray aimed
at a random point of a disc of that radius facing the surface, so its shadow is soft. A device with no ray queries has no sampled shadows, and the lights past the first 4 that cast are unshadowed. Sampled shadows
darken the diffuse and specular light of a surface's base layer: the sheen, clearcoat and transmission terms, and the lights of a document's
Phong materials, are not shadowed by them. The rays of the sampled shadows meet the thinned copies of alpha-masked meshes (:ref:`vulkan-foliage-rays`).

.. _vulkan-emissive-lights:

Emissive lights
---------------

With ``emissiveLights`` on (``Context(api='vulkan', emissiveLights=True)``, or ``OPENGLCONTEXT_EMISSIVE_LIGHTS=1``) a shape whose material
glows lights its surroundings. A shape whose emissive colour, the material's factor times its strength in linear radiance, has a channel of
at least ``emissiveLightThreshold`` (default 1, ``OPENGLCONTEXT_EMISSIVE_THRESHOLD``) is given point lights over its bounding box, in the
light buffer beside the scene's own. The shape is drawn and reflected as it is without the option, and its emissive map is not read.

A shape lights by its mesh's surface: its area ``A`` and the vector ``N``, the sum of its triangles' areas each along the way the
triangle faces, both in world units after the shape's place (``webgpuemitters.surface_of``). ``|N|`` of the area faces one way, as a
panel does, and is a light of intensity ``|N|`` that lights only the side it faces, falling off with the cosine to ``N``: a point at
distance ``d`` before the panel is lit by ``L |N| cos / d^2``, ``L`` the emissive colour. The rest, ``A - |N|``, lights every way as a
convex body of radiance ``L`` does, with intensity ``(A - |N|) / 4``, the area the body shows on average. A flat one-sided panel is all
of the first and a closed body all of the second; a part under 1 per cent of the shape's light is left out. A shape whose mesh has no
surface to measure is the body of its box, ``A = 2(ab + bc + ca)`` for extents ``a``, ``b`` and ``c``. A shape longer than it is wide is divided along
its longest side into one light for each width of it, at most 16, which share the intensity equally. A light's source radius is half the
larger of a part's length and the shape's greatest width. The light's attenuation floor is the square of twice the radius: a point nearer
the light than that is lit as if it were that far off, so the lights of a strip do not show as spots on a surface beside it. A point is
lit from the distance ``d`` less three quarters of the shape's smallest extent, its attenuation ``1 / (d - r)^2``, since a body is nearer a point
that faces it than its centre is. A block 0.4 by 1 by 0.4 m over a white floor, a metre from a white wall, lights the wall with its lamps
directly to 0.8 of what the traced bounce light of the block gives it (``rayTracedGI`` with ``emissiveLights`` off), and to 1.2 of it with
the bounce light the lamps make, where lit twice it would be 1.8; a thin tube is shifted by a few centimetres at most. The block does not
shadow its own lamps, so ``rayTracedShadows`` takes none of that light.
A light's reach for the tile lists is its ``range``: where that is set from the inverse-square distance at which the light falls to a
cutoff, it needs ``NEAR`` of the smallest extent (``webgpuemitters.Emitters.near``) added, since the attenuation is ``1 / (d - r)^2``.

Where ``rayTracedShadows`` is on, the lights are sampled lights (:ref:`vulkan-sampled-shadows`) with soft traced shadows, each ray aimed at
a point of its light's source. Without it, and on WebGPU, they cast into shadow maps (:ref:`device-emissive-shadows`). A glowing shape is placed in the ray scene without the instance-mask bits
of the casters that do not glow (``webgpurays.DARK_CASTS`` and ``THINNED_DARK_CASTS``), and its lights are marked in the light buffer
(``LightRecord.glowing``, the ``webgpulights.GLOWS`` flag of the fourth float of the position). The shadow rays toward such a light are
traced with those bits alone and go the whole way to it, so the shape does not shadow its own light, and every other caster shadows it
however near the light it is: the can around a small glowing quad keeps the quad's light inside it. A glowing shape does not shadow the
lights of other glowing shapes either; it shadows the scene's own lights. A shape held by the static store lights from the store's columns of
places, boxes and materials, which are made into lights again only when a shape is held, moved or changed; the other opaque meshes of the
frame, the moving ones, are looked at once a frame. A frame with the option off does neither.

Limits:

* A shape's lights are placed over its box. A ring, a long curve or a shape that is mostly hollow has its light at the places its box
  would, with its own surface's intensity.
* A panel's lights face one way; a far panel merged with other lights (:ref:`vulkan-distant-lights`) lights every way with a quarter of
  its intensity.
* A skinned, waved, transparent or crowd shape lights nothing.
* The lights count with the scene's: a frame with 8 lights and a glowing sign has more than 8, and is tiled.

.. _device-emissive-shadows:

Shadow maps of emissive lights
""""""""""""""""""""""""""""""

A WebGPU frame, and a Vulkan frame without ``rayTracedShadows``, draws a cube map for each emissive light that a shadow map is left for,
as desktop GL does (:ref:`gl-emissive-lights`), while ``shadows`` is on:

* A frame has 8 shadow maps. The scene's casting lights have theirs first and the emissive lights take the rest, brightest first. A light
  whose reach is outside the view takes none, and neither does one with no caster within its reach.
* A long shape is split into lights only as far as leaves each a map, where the maps left are at least as many as the shapes.
* A light's map leaves out the shape it was made from and every blended or transmissive shape. Every other shape casts, other glowing
  shapes among them.
* The cube is half the side of the frame's shadow maps (1024 texels by default), and is read ``shadowSourceReads`` times (32 by default,
  :ref:`shadows`) across a disc of the light's source radius, so a panel casts a soft shadow.
* A facing light's cube is drawn from 0.35 of its source radius before it, so the frame and glazing bars of a window cast no shadow from it.
* Light-probe and zone captures draw maps of their own, for the brightest lights whether or not they are in view.

A map is drawn again only when its light, or a caster it sees, moves or changes, so a still scene draws none after its first frame. A
lit pixel in reach of ``n`` shadowed lights costs ``32 n`` depth comparisons at the default reads. A moving caster redraws the faces that
see it, at most 6 depth passes for each shadowed light. 8 cubes of 1024 texels take 192 MB.

Frame times in milliseconds for a room of glowing boxes at 1920x1080 on a Radeon 8060S, without and with shadows:

=========== =============== ====================== =======================
Lights      Shadows off     On, nothing moving     On, a caster moving
=========== =============== ====================== =======================
1, WebGPU   0.9             1.0                    1.8
4, WebGPU   0.9             2.5                    4.7
8, WebGPU   1.0             4.8                    10.0
1, Vulkan   1.1             1.0                    1.7
4, Vulkan   1.1             2.8                    4.5
8, Vulkan   1.4             6.3                    9.7
=========== =============== ====================== =======================

A light merged with others (``emissiveMergeDistance``, :ref:`vulkan-distant-lights`) has no map.

.. _gl-emissive-lights:

Emissive lights on desktop GL
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The GL renderer takes the same option (``Context(emissiveLights=True)``, ``OPENGLCONTEXT_EMISSIVE_LIGHTS=1``) and the same threshold.
Its pass makes the lights of the glowing shapes into light nodes (``OpenGLContext.passes.glowlights``), under a group it walks beside the
scene, so they take light slots or the clustered lights (:ref:`many-lights`) and zones' masks as the scene's own lights do. A light
placed by ``webgpuemitters.emitters_of`` that faces one way is a ``SpotLight`` along that way with ``cutOffAngle`` of a right angle and
``beamWidth`` 0 that is marked as facing: the lit shader gives it the cosine to its direction in place of a cone's squared ramp, as
the Vulkan pass gives its facing lights. One that lights every way is a ``PointLight``. Each has the
emissive colour scaled to a brightest channel of 1, an ``intensity`` of that channel times the light's area, an ``attenuation`` of
``(d - near)^2``, the same floor as on Vulkan, and a ``radius`` of the light's reach.

A floor under a glowing panel, and a wall beside it about 54 degrees off its axis, are lit on GL to within 25 per cent of what the
Vulkan pass gives them (``tests/unit/test_glow_lights.py``).

The shapes that glow are found again when a path is added or removed or a shape's state changes; between those, only their world
matrices are read each frame, and the light nodes are made again where one moved. With ``sceneProbeGrid`` on, the grid's captures leave
out the glow of the shapes that have lights (:ref:`probegrid-scene`).

The lights cast shadows, with the shape a light is made from left out of its shadow map, since the light sits inside it, and so are
the shapes whose material has a transmission or a transparency above 0: a window's glass lets its light through, as the rays of the
Vulkan pass pass through it. Every other shape casts, however near the light it is, as on Vulkan. The rays of a Vulkan frame with
``rayTracedShadows`` leave every glowing shape out of the shadows of the glowing shapes' lights, where the shadow maps leave out only the
shape a light is made from, so in such a frame one glowing shape does not shadow another's light. A light's
shadow map is read at ``shadowSourceReads`` points (32 by default, :ref:`shadows`) across a disc of its source's radius about each surface it lights, so a window or a ceiling panel
casts a soft shadow, as the many rays of the Vulkan pass give it. The disc is turned by a different angle at each pixel, so an
occluder finer than the gap between the reads, such as a blind's slats, shows as fine grain in the light and not as stripes. They are
listed after the scene's own lights, the most intense first, so where a frame has more lights that cast than shadow maps (at most 4 on
GL, 8 where the driver has cube-map arrays and 8 on Vulkan and WebGPU, :ref:`shadows`), the scene's lights and the brightest glowing shapes have them.

A long shape is lit by several lights along its length. Where shadows are drawn, a shape is split only as far as leaves every glowing
light a shadow map beside the scene's own casting lights, so two strip lights with four maps free are two lights each. Where even
whole shapes are more than the maps free, the shapes are split as they are with shadows off.

A panel stands behind the frame and glazing bars of its window, so the shadow of a light that faces one way is drawn from a point
moved along that way by 0.35 of the source's radius. What stands nearer the panel than that casts no shadow from it.

Limits on GL:

* A light past the shadow maps casts no shadow, and lights what is behind a wall from it.
* A shape's material is read for its emissive colour and strength, not its emissive texture.
* A blended shape, and geometry with no triangles, has no lights.

.. _vulkan-distant-lights:

Distant lamps as one
~~~~~~~~~~~~~~~~~~~~

With ``emissiveMergeDistance`` set (``OPENGLCONTEXT_EMISSIVE_MERGE_DISTANCE``, metres, 0 by default) the lights of glowing shapes farther
from the camera than that are made one light for each cell of a grid fixed to the world, a fifth of the distance on a side.

* The merged light is at the centre of what its members give, has their summed intensity and colour, and a source radius that takes them in.
* Its reach is just enough to take in its members' reaches, so a tile that listed several of them lists one.
* A cell is merged when the whole of it is beyond the distance, and lit by its own lights again when the camera comes within it.
* The scene's own lights are not merged.

The last rung of :ref:`vulkan-quality-ladder` sets it to 20 in a frame with no traced shadows. A frame that traces its shadows shades a
selection of each pixel's lights (:ref:`vulkan-light-selection`), and its ladder leaves the distance alone.

``oglc-showcase``'s ``hero`` path at 1920 by 1080 on a Radeon 8060S with no ray queries, fog or weather, 331 lamps, the median one 47 m
from the camera, and stills at three times of the path:

.. list-table::
   :header-rows: 1
   :widths: 46 18 36

   * - Lamps beyond 20 m
     - GPU ms a frame
     - Mean difference from every lamp, levels of 255
   * - Each shaded
     - 9.8
     - 0 (two runs differ by 0.02)
   * - Merged, cells of 4 m
     - 6.9
     - 0.8 to 0.9
   * - Merged, cells of 7 m
     - 6.5
     - 2.2 to 2.8
   * - Left out
     - 5.7
     - 13 to 16

.. _vulkan-forecourt:

Demo: a forecourt at dusk
-------------------------

``oglc-forecourt`` is a petrol forecourt after dusk: a canopy over four pumps with a red neon strip along its front edge and a blue one
along its back, a brick shop with lit windows, a pole sign with a price board, two cars with their headlights on, and three strings of 40
coloured festoon bulbs. The ground is wet asphalt. It runs on ``api='vulkan'`` (``--api`` names another) with ``emissiveLights``,
``rayTracedShadows``, ``rayTracedReflections``, ``rayTracedOcclusion`` and ``bloom`` on:

.. code-block:: console

   $ oglc-forecourt
   $ oglc-forecourt --no-rays --render-scale 0.5 --taa taau

The neon strips, the sign and the windows are emissive shapes (:ref:`vulkan-emissive-lights`, ``emissiveLightThreshold`` 3) and light the
ground, the pumps and the canopy. The 120 bulbs are point lights with an emissive sphere each (strength 2, under the threshold, so a bulb is lit by
its point light alone), and the cars' headlights are spot lights. The frame has 120 point lights, 4 spot lights and a directional light, and with ``emissiveLights``
50 lights more, from the 2 strips (16 each), the windows, the sign and the headlamps: 175 lights. ``e`` switches the emissive lights, ``s`` the traced shadows, ``b`` the bulbs and ``t``
steps ``temporalAA`` through ``taa``, ``taau`` and ``off``. ``temporalAA`` averages the noise of the sampled shadows: with it off a still
frame shows that noise.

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
is what a ray finds, and how a reflection ends at the limit: screen-space
reflections fade to the environment over its last fifth, and traced ones over its
last twentieth, so that a surface under the limit (a car tyre's coat, at 0.57)
has what is in the way of its reflection, the floor under it, in place of the
environment behind that.

A planar mirror (:doc:`reflections`) is reflected by the trace as well, and is
drawn no mirror view: the trace's hits have the frame's bounce light, which a
mirror view drawn with the raster pass has not. Water keeps its mirror view
unless it is traced itself (:ref:`water-traced`). A mirror rougher than
``ssrMaxRoughness`` shows the environment probe.

* A hit that was on the screen a frame ago takes the colour it had there. The
  side of a surface that faces away from the camera, or is seen more than 76
  degrees from the line of sight, is shaded where the ray met it. A bounce ray
  that crosses a gap narrower than 0.3 of a cache cell takes stored light only
  from a probe the point it met can see. A reflected point has room about it
  where one of five rays about its normal goes a cell without meeting anything.
  A point with no room, within 0.3 of a cell of the far side of the surface that
  reflects it, takes stored light only from a probe it can see, and one with no
  probe in sight and no room takes no light from the environment.
* Any other hit is shaded where the ray meets it: the material's base colour,
  metalness, roughness and emission with their maps and texture transforms,
  vertex colours, the environment light with the zones that reach the surface,
  and the lights that reach it, with a traced shadow for each light that has a ray of its own (:ref:`vulkan-ray-shadows`) and the sampled lights
  (:ref:`vulkan-sampled-shadows`) lighting it whole. A frame with 8 lights or fewer lights a hit by all of them; a frame with more
  lights it by the 3 that give it the most light and 2 chosen among the others by the light each gives it, each chosen light standing for its share of the
  others and lit with the chance that the others are of the whole light (2 and 2 for the bounce light of :ref:`vulkan-ray-gi`).
  In a frame of 64 lights or more, a compute pass lists for each cell of a grid about the lights those whose range or radius reaches it
  (``shaders/slang/light_grid.slang``), and a reflection's hit weighs the lights of its cell alone. The picture is the same as weighing
  every light; a light with neither a range nor a radius is in every cell, so give the lamps of a scene with many of them one.
* With ``rayTracedGI`` on as well, the diffuse colour of such a hit is lit by the light the bounce light's irradiance cache
  (:ref:`vulkan-ray-gi`) held a frame before where the hit is, in place of the environment light, as the bounce light's own hits are:
  a wall of a room the sky does not reach is mirrored as dark as it is drawn. A hit outside the cache's window, and every hit of the
  first frame, takes the environment light. Without the traced bounce light a hit takes the environment light as though nothing
  covered it.
* A hit lit by the cache mirrors as well: where it reflects more than a tenth of the light, one ray along its mirror direction says
  whether the sky is there, and it mirrors the sky or, where something is in the way, the light the cache holds about it. Metal
  seen in metal, as inside a hubcap, therefore shows the sky two mirrors away. A hit does not show the shape of what it mirrors.
* A sampled direction that points below the surface is mirrored above it, so
  every pixel that traces sends a ray.
* A ray that leaves the scene brings the sky in the direction it went, held to
  a luminance of 12 as a hit is. The reflecting surface's environment light, the
  sky averaged over its whole lobe, is replaced as it is for a hit.
* A surface reflects with or without an environment light.
* A clear-coated surface (or one under a film of rain) is traced as one lobe of its two layers: the weight a ray's radiance is
  multiplied by is the base layer's, attenuated by the coat, plus the coat's Fresnel reflectance, and the roughness the ray is
  sampled with is the base's and the coat's by the share each reflects. A mirror coat over a rough base is traced as the mirror it is,
  so a ray that meets a surface and a ray that leaves the scene give the surface the same reflectance, and ``ssrMaxRoughness`` limits
  the lobe and not the base alone.

.. _vulkan-ray-glass:

Glass
~~~~~

With ``rayTracedShadows`` on as well, light is followed through glass (a material with ``transmission``, drawn with ``transmission`` ``full``).
The ray bends into the glass at the pixel, and at each surface of glass it meets after that it bends out, bends in or is turned back inside, by the
index of refraction of that surface's material. A solid ball turns what is behind it round, and the four surfaces of a hollow vessel (a teapot, a
bottle) each show. Where the ray ends, at an opaque surface or in the sky, the light is that of the picture behind the glass there, blurred by the
roughness and by how much of the picture the glass draws together into one pixel.

* Glass whose material has no ``thickness`` is thin-walled, as glTF defines it: a car's windows, a shell modelled as one sheet. It is
  drawn as in :ref:`webgpu-transmission`, and a followed ray that meets it goes straight on, less what its two sides reflect. Give a solid or a vessel with
  walls a ``thickness`` above 0 for its light to bend; how much above does not matter here.
* Each surface takes from the light what it reflects, and the stretches inside the glass what the volume absorbs (``attenuationColor`` over
  ``attenuationDistance``, along the distance the ray goes).
* Each surface adds the light it mirrors: the opaque surface there, or the environment.
* The ray is followed through 8 surfaces after the first. The opaque surface behind them is shown as though the rest were not there.
* A surface the picture does not show has no colour to read. Seen through the glass it takes the colour of the picture straight behind
  the glass where something hides the surface or it is behind the camera, and at the picture's edge where it is outside. Mirrored inside the
  glass it takes its base colour, lit as the picture is on average, and adds what it gives off.
* ``dispersion`` is not applied to followed light, and the glass behind the first is taken as smooth and of its material's base values, without its maps.
* A sheet with one side, and glass the ray scene does not hold (a skinned or blended shape), is drawn as in :ref:`webgpu-transmission`,
  as all glass is without the traced shadows.

Glass casts the shadow of a solid shape unless the ``Shape``'s ``castShadow`` is off, and no reflection shows it. The code is ``shaders/slang/_lit_glass.slang``.

Rays shared among frames
~~~~~~~~~~~~~~~~~~~~~~~~

``rayTracedReflectionShare`` 2 (``OPENGLCONTEXT_RAY_REFLECTION_SHARE=2``) traces half the pixels of the half-size target a frame, in a
checkerboard that swaps each frame: the traced pixels of a row are drawn side by side into a target half as wide, so that every lane of a wave
traces, and then put in their places, and a pixel the frame does not trace is filled by the filter from the pixels about it and the frames before.
A traced pixel takes the ray it takes with the default of 1 (``tests/unit/test_vulkan_reflection_share.py``). The picture has more grain on
rough surfaces, where the filter takes half the rays; ``plans/VULKAN-GPU-TIME.md`` measures the time and the picture.

Limits of a hit that is shaded where the ray meets it:

* A ray from a surface of roughness 0.25 or more, and the shadow rays of what it hits, meet the thinned copies of alpha-masked meshes
  (:ref:`vulkan-foliage-rays`); the rays of smoother surfaces test the picture.
* Normal, occlusion and light maps, the light probe grid, local fog and the
  scene's fog, and the material extensions (clearcoat, sheen, transmission and
  the rest) are not applied.
* Skinned meshes, water and other shapes moved in their vertex stage, blended
  and transmissive surfaces, and terrain, the vegetation layers other than instanced tree meshes and the other layer nodes
  are not reflected.
* A reflection is not reflected in turn, except where the surface hit was on
  screen.
* The textures of the surfaces of one frame beyond 1,023 are left out, which the
  log reports.
* A rough surface that reflects a small bright light shows grain where one ray in a few finds it. The filter holds a ray far brighter than
  the rays about it (twice their mean brightness and a little) to a share of its weight that falls with the square of the excess, over a
  radius that grows with roughness (3, 5 and 7 rays across at half the size of the frame); a small bright light seen in a rough lobe is
  smoothed and a little dimmer for it.
* A ray's direction is the mirror of the view about a visible normal of the lobe (Heitz 2018), taken from a point of the unit square
  made of a per-pixel offset (interleaved gradient noise) advanced each frame by the R2 sequence. The G-buffer's normal of a
  clear-coated surface is that of its lobe (the base's and the coat's by the share each reflects), so the normal map of the paint
  under a smooth coat does not ripple the mirror reflection.
* The filtered rays are half the size of the frame and are taken to the frame's pixels by the four nearest, weighted by how near they
  are, how far their surface is from the pixel's plane (so a floor seen at a slant is one surface), how alike their normal and
  their roughness are.
* The upsample of the half-size reflections and occlusion (``_upsample.slang``) weighs a ray by its distance from the pixel's plane and by
  the angle between the two triangles' normals, both found from the depth, so the tilt of a normal map does not make one surface of
  two. The filter of the occlusion holds the frame before to the mean plus or minus 1.5 standard deviations of the 3 x 3 rays about the
  pixel; the reflections' filter does where the next item says. A curved coated panel under a sky 3 times as bright as the sheet's differs from the picture with a
  ray for each pixel by under 30 levels (99th percentile 21) over its interior (``tests/unit/test_vulkan_traced_edges.py``). The rays
  carry no hit distance.
* The reflections' filter weighs a new frame by what the view does. Where the camera or the ray scene has changed, the frame before
  counts only from texels that show the pixel's own surface, as for the bounce light, and is held to the mean and spread of the rays
  about the pixel as follows:

  * the ray scene or the lights changed: it is held to them. A ray's coverage is 1 for a hit and 0 for a miss, so beside the rays of
    a rough surface two misses and two hits are counted that the frame did not trace: nine rays that all met something do not show
    that every ray would;
  * only the camera moved: a surface of roughness 0.2 or more keeps its history, since it reflects what it did; one under 0.08, a
    mirror, is held to the rays about the pixel, since its reflection slides with the camera; between the two the history is blended.

  In a still view the frame before is taken as it is. The first frames of a view, after a resize or a reset, are averaged evenly, a new one weighing 1 / (n + 1), as far as the
  weights below allow:

  * the camera moves: a new frame weighs 1/12;
  * the camera stays and the ray scene or the lights change (a car driving through the scene changes the ray scene every frame, wherever
    it is): the frames are averaged evenly, a new one weighing 1 / (n + 1) after n frames of the camera staying, down to 1/16;
  * the camera, ray scene and lights all stay: the frames are averaged evenly down to 1/32, and the frame before is not held to the
    rays about the pixel, which would hold the reflection of a bright light that one ray in a few finds down to the dark of the others. Such a view
    draws up to 31 more frames for it.

  This is ``reflectionsettling.ReflectionSettling``. The screen-space trace has no ray scene to tell a change on screen by: its
  history is always held to the rays about the pixel, a new frame weighs 0.3 while the camera moves, and while the camera stays the
  frames are averaged down to 1/16, such a view drawing up to 15 more frames for it.
* ``webgpureflections.FILTER`` switches the filter off, for measuring: a rough ground rippled by a normal map under 20 small bright
  bulbs differs from the mean of 32 frames of the same view by 0.75 levels of 255 with the filter and 28 without
  (``tests/unit/test_vulkan_reflection_noise.py``).
* The lights of a hit with more than 8 lights are 8 chosen by systematic sampling of their weights, one number a pixel spread
  evenly among neighbouring pixels, so that where the lights that matter are 8 or fewer the sum is theirs.

The lobe of a clear-coated surface, the lobe filter and the low-discrepancy sequence add no rays and no passes: the lit pass writes
a weight, a roughness and a normal it wrote before, and ``ssr_apply`` reads one more texel of the G-buffer's surface for each of the
four rays it takes. On a Radeon 8060S at 3840 by 2160 drawn from 1920 by 1080, walks of the ``opengl_towns`` fantasy
city (``rayTracedShadows``, ``rayTracedReflections`` and ``rayTracedOcclusion`` on, ``taau``) run at 72.2 and 72.2 frames a second
before and 72.8 and 71.8 after (99th percentile 42 and 45 ms before, 33 and 34 ms after), and the showcase's crane path at 14.5 and 15.1
before and 15.4 and 15.5 after, the showcase being limited by the CPU.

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
  and transmissive surfaces, and terrain, the vegetation layers other than instanced tree meshes and the other layer nodes
  occlude nothing. Where those are what should darken a scene, the screen-space
  search sees whatever of them is in view.
* Alpha-masked meshes occlude as their thinned copies do (:ref:`vulkan-foliage-rays`): the share of their cards that the picture's alpha keeps, whole.

``rayTracedOcclusionShare`` 2 (``OPENGLCONTEXT_RAY_OCCLUSION_SHARE=2``) traces half the pixels of the half-size target a frame, in a
checkerboard that swaps each frame; a thread traces one pixel of a pair side by side in a row. The filter fills a pixel the frame does not
trace from the pixels about it and the frames before, and holds the frame before to the rays of the 5 by 5 pixels about a pixel rather than
the 3 by 3. A pixel's rays follow the sequence they follow at 1, one for each frame the pixel traces, and a still view settles to the
picture of 1 (``tests/unit/test_vulkan_ray_occlusion.py``). A narrow face seen at a slant, a few pixels of the half-size target across,
keeps more grain. The quality ladder's ``shared`` rung sets it (:ref:`vulkan-quality-ladder`).

On a Radeon 8060S at 1920 by 1080, in a street of the ``opengl_towns`` fantasy
city, the rays take 2.2 ms of the graphics card's time a frame and their filter
1.2 ms. In the lane of the hero town at 1920 by 1080, the rays take 0.82 to 0.99 ms at a share of 1 and 0.49 to 0.55 ms at 2,
and at the hearth 0.55 ms and 0.30 ms.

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
   * - ``aerialPerspective``
     - 1
     - How much of the haze's radiance the medium beyond the grid scatters toward the eye (:ref:`below <vulkan-aerial-perspective>`), 0 and up.
       0 continues the last slice of the grid to the surface.
   * - ``aerialDistanceScale``
     - 1
     - A multiple of the extinction beyond the grid, 0 and up. Above 1 hazes the distance faster than the near air.
   * - ``hazeSource``
     - sky
     - ``sky`` reads the haze's radiance from the frame's environment in the direction of the ray, ``color`` takes ``color`` times
       ``ambientIntensity``.
   * - ``sunGlow``
     - 1
     - A multiple of the light the brightest directional light scatters toward the eye beyond the grid, 0 and up.
   * - ``sunGlowAnisotropy``
     - 0.8
     - The Henyey-Greenstein anisotropy of the sun's glow, 0 to 0.99.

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
   * - ``volumetricFogHaloLights``
     - 8
     - The most lights whose glow is integrated at each pixel (:ref:`vulkan-fog-halos`), 0 to 8
       (env: ``OPENGLCONTEXT_FOG_HALO_LIGHTS``).

Each frame is four passes between the lit colour and the temporal resolve
(``shaders/slang/fog_columns.slang``, ``fog_inject.slang``, ``fog_integrate.slang``, ``fog_apply.slang``):

* The depth of the nearest surface each column of cells covers is read from the depth buffer.
* Each cell takes the light the medium scatters toward the eye. A light contributes its intensity and attenuation, the
  medium's phase function and the visibility of the light from the cell, for the 16 lights of the frame that matter most to the eye
  (rows of the light buffer of :ref:`vulkan-lights`, the lights of emissive shapes among them, except the headlight). The
  visibility is a ray from the cell to the light where the frame traces its shadows (``rayTracedShadows``), for the first
  four lights that cast or are sampled lights, and a read of the shadow maps of the lamps where it does not. The rays meet the thinned copies of alpha-masked meshes
  (:ref:`vulkan-foliage-rays`). A cell whose point lies behind the nearest surface of its column is sampled just in front of that surface, so
  the light of what is outside a wall or a ceiling is not scattered into the room.
* Each cell is blended with the cell the frame before had at the same place in the world, 0.1 of the new frame to
  0.9 of the history, at a point of the cell that moves over a 16-frame sequence. A moving camera reprojects the
  history. A frame drawn while the ray scene is being built (shapes the frame has not yet made, or structures not yet built from
  them) lights its cells afresh, and the frame after it does not blend with them.
* Each column of cells is integrated from the eye, which gives the light scattered toward the eye and the share of
  light that reaches it from behind, at the end of every slice.
* The lit colour is multiplied by the share at each pixel's depth and the light is added to it. The frame is then drawn as
  linear light, as it is with ``bloom``, and tone-mapped after the fog.
* The frame before that reflections and bounce light read is the lit colour the medium was applied to, at the size the frame was drawn
  at and with the jitter of the temporal resolve, so that a reflected or bounced surface is fogged once, by the distance of the pixel it
  reaches. A frame with no medium keeps the finished colour of the temporal resolve.

Beyond ``volumetricFogRange`` the medium is integrated in closed form (:ref:`vulkan-aerial-perspective`), to the surface, and to eight
times the range for a pixel that shows the sky. The point and spot lights that nothing shadows are not in the grid: the apply pass
integrates their scattering along each view ray (:ref:`vulkan-fog-halos`).

.. _vulkan-aerial-perspective:

Aerial perspective
~~~~~~~~~~~~~~~~~~

Past the grid, ``fog_apply.slang`` takes the medium of the Fog, an extinction ``s`` at and below ``baseHeight`` that falls as
``exp(-heightFalloff * (h - baseHeight))`` above it, and integrates it along the ray from the eye. The optical depth between two
distances along a ray that climbs ``m`` metres for each metre is an exponential's integral, so each pixel has its transmittance in
closed form, as far as the surface or, for a pixel that shows the sky, eight ranges. The haze scatters its radiance
``S`` toward the eye from the part of the ray between ``a`` and ``b`` as ``S * (T(a) - T(b))``, ``T`` being the transmittance, so a
far surface is the lighter, and the nearer to the haze's colour, the more medium lies between it and the eye. Towers 300 to 800 metres
off separate into layers: the nearer darker and crisper, the farther lighter and toward the horizon's colour.

* ``hazeSource`` ``sky``: ``S`` is the radiance of the frame's prefiltered environment (the level 2.5 of the 5 of
  :mod:`~OpenGLContext.passes.webgpuibl`, a blur of about a quarter of the sky) in the direction of the ray, raised to 1.7 degrees above
  the horizon where the ray looks lower, at the exposure of the bound ``HDRBackground``. A ray that looks at the ground takes the haze of the
  sky's horizon band, so a bright warm horizon (:func:`~OpenGLContext.scenegraph.dusksky.dusk_panorama`) is the colour the distance
  fades to. A frame with no environment of its own (the studio, or ``ibl`` ``off``) has the ``color`` source.
* ``hazeSource`` ``color``: ``S`` is ``color * ambientIntensity``, the radiance the grid's cells scatter evenly.
* ``aerialPerspective`` mixes ``S`` between the two: 0 is the medium's own ambient radiance and 1 the whole haze.
* ``sunGlow`` adds the brightest directional light's radiance times its colour and the Henyey-Greenstein lobe of
  ``sunGlowAnisotropy`` toward the sun, beyond the grid, so the haze about the sun is bright.
* The hand-over is continuous. Over the last half of the grid's range (from 0.5 of ``volumetricFogRange`` to the range) the haze
  replaces the grid's even ambient light by the weight of a smooth step, and what the grid has integrated to the range is what the
  medium beyond starts from. The glow starts at the range, where its segment has no length.
* A pixel that shows the sky is hazed by the optical depth of its whole ray: a medium that thins with height leaves the zenith clear and
  veils the horizon, which is the horizon band.

.. figure:: images/vulkan-aerial-perspective.jpg
   :alt: Two stills of a petrol station at dusk with a skyline of towers behind it: on the left the towers are dark and alike, on the right the farther ones are lighter and pinker

   A city skyline at dusk behind a petrol station, with ``aerialPerspective`` 0 (left) and 1 (right): the towers at 100 to 700 metres separate into layers.

``aerialPerspective`` 0 has the last slice of the grid continue to the surface, as a medium of one density does. The arithmetic is
:mod:`~OpenGLContext.passes.atmosphere`, whose NumPy functions are the shader's reference (``tests/unit/test_atmosphere.py``) and whose
``composite`` is checked against a drawn floor that runs to the horizon (``tests/unit/test_vulkan_aerial.py``).

.. _vulkan-fog-halos:

Light shafts, cones and the glow about a lamp
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

What a light shows in a medium is its radiance at each point of the ray times the extinction, the phase function and the transmittance
back to the eye, so it follows the medium's density: a medium of 0.0013 per metre (a visibility of 3 kilometres) leaves a lamp of
intensity 70 a few thousandths of its own radiance along a ray, and a medium of 0.02 (150 metres) shows its glow and a cone plainly.
A scene that wants shafts near the ground and a clear distance gives its Fog an ``extinction`` of 0.01 to 0.03 with a ``heightFalloff`` of
0.03 to 0.05 per metre.

Of the 16 lights that scatter, the point and spot lights whose visibility is not read, at most eight, are the halo lights: they are not in the grid, and
the apply pass integrates their scattering along each view ray at the pixel's own resolution. The integral takes 8 samples
at equal steps of the angle the light sees along the ray, where the integrand is smoothest, over the part of the ray inside the
cone of a spot light (ray against cone, solved exactly) and within the light's reach, the smaller of its ``radius`` and its range
where it has either (ray against sphere); the radiance at each is the light's intensity with its distance, range and
cone attenuation. A ray that passes a lamp outside its reach takes no samples for it, so a lamp costs only the pixels whose rays
cross its sphere. The integral is taken for one pixel of each 2 by 2 block (``webgpufog.HALO_SCALE``), with the distance its ray
ends at, and the composite takes each pixel's halo from the four blocks about it, of those whose rays end within 5% of the pixel's
own distance, or from the one that ends nearest where none does: a glow across a surface is interpolated, and a glow beside an
edge is taken from the same side of the edge. In the hero town at 1920 by 1080 on a Radeon 8060S, with eight lamps of 9 metres,
the halos and the composite take 0.39 ms in the lane and 0.54 ms by the hearth, where the whole ray at every pixel takes 1.16
and 1.40 ms. The glow about a lamp and the wedge of a headlamp are then as sharp as the pixels, with no noise, where a grid cell
of 12 pixels at 1080p gives a blocky halo. A light whose visibility is read stays in the grid: a traced ray where the frame traces
its shadows (the first four lights that cast, and sampled lights), or the shadow map of a lamp that casts where it does not, and a
directional light, whose shafts through a gap between shapes are the grid's, shadowed.

``volumetricFogHaloLights`` lowers the number of halo lights, 0 for none. The lights past it scatter in the grid, shadowed as the grid's
lights are: their halos are softer and follow the cells, and the apply pass takes no samples for them. In the first view of
``oglc-showcase`` at 3840 by 2160 from 1080p on a Radeon 8060S, the apply pass takes 0.69 ms with 8, 0.40 with 4 and 0.23 with 0. A
settled frame with 4 differs from the one with 8 by 0.17 levels of 255 on average, and the one with 0 by 0.28.

The halo lights are not shadowed, so a headlamp's cone shows behind a pillar that stands in it. A light of the emissive shapes is a
point light of the radius of its source, and the closest a sample comes to it is 0.3 metres.

Limits:

* The haze reads the sky where the frame has an environment of its own (``ibl`` ``full`` with an ``HDRBackground``, an image-based
  light or a face set); with the studio or ``ibl`` ``off`` it is the medium's own colour.
* The halo lights are not shadowed.
* Blended surfaces are fogged as if they were at the depth of the opaque surface behind them.
* A hit shaded by traced reflections takes no fog.
* The visibility of a light in the grid is that of the rays (the casters of :ref:`vulkan-ray-shadows`) or of the shadow maps,
  so a shape that neither holds casts no shaft.
* At most 16 lights scatter and the first four that cast have their visibility read; the others scatter with none. A frame with
  more lights scatters those that matter most to the eye: each is ranked by its brightness times intensity over
  ``1 + (d / 30)^2`` for its distance ``d`` in metres from the camera, and a directional light ranks above all.
* Devices that run WGSL (``api='webgpu'``) draw the frame with no volumetric fog.

.. _vulkan-fog-cost:

Cost
~~~~

The hall of ``oglc-fog-demo`` on a Radeon 8060S, drawn at 1920 by 1080 and upscaled to 3840 by 2160 (``temporalAA='taau'``,
``renderScale=0.5``) with bloom, in ms for a frame, the mean of 200 to 300 frames. The passes are timed on the card with
timestamp queries.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Visibility of the lights
     - Without fog
     - With fog
     - The fog passes
   * - Shadow maps
     - 4.1
     - 4.6
     - 0.52
   * - Traced shadows, reflections and occlusion
     - 7.8
     - 8.5
     - 0.54

The inject pass runs one thread for each cell (901,120 at the default grid), the slices of a block of 8 by 8 columns in turn, and the apply pass one thread for each pixel of
the rendered frame, so the grid's cells and the frame's size are what the cost follows.

In a petrol station street at dusk with 436 lights, 16 of which scatter, at 3840 by 2160 from 1080p, the fog's passes take 0.70 ms with neither aerial perspective nor halo lights.
Aerial perspective adds 0.03 ms: one more read of the integrated grid and a closed-form integral for each pixel past half the range. Eight
halo lights add 0.35 ms: each pixel takes 8 samples for each of them. With both the passes take 1.07 ms. The four configurations were drawn
in turn in one run of 520 frames, 30 frames each, so that the card's clock is the same for all four; each figure is the median of its
timestamps.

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

.. _vulkan-weather:

Weather
-------

With ``weather`` on (``Context(api='vulkan', weather=True)``, or ``OPENGLCONTEXT_WEATHER=1``) the scene's ``Weather`` node wets the
surfaces of the lit pass, stands water on the ground, and draws rain lit by the frame's lights. The traced reflections shade
what a ray meets with the same darkening, roughness and puddles, so wet ground and wet walls show wet in each other. The
option is off by default and a frame drawn with it off is drawn as without it. :doc:`weather` is the guide: the node's
fields, what a wet surface is, the puddles and the rain, and what the option costs.

.. _vulkan-ray-water:

Traced water
------------

With ``rayTracedWater`` on (``Context(api='vulkan', rayTracedWater=True)``, or ``OPENGLCONTEXT_RAY_WATER=1``), on a device with
ray queries and a table of 1,024 textures, a frame shades each sheet of :doc:`water <water>` once the opaque surfaces are lit, from the lit
picture under it, a ray along its reflection and the frame's lights (:ref:`water-traced`). The sheet is not blended and is no planar
mirror, so a frame draws no mirror view for it. Its waves are the spectrum of :ref:`water-wave-field`: the swell in the vertex stage, the ripple per pixel, foam on
pinched crests, and caustics from the waves' curvature. A style can give its sheet its own body of water (:ref:`water-body`) and films of oil, litter and
foam on the surface (:ref:`water-films`). Elsewhere the sheet is drawn as with the option off, and the log says why once.

At 3840 by 2160 drawn from 1920 by 1080 on a Radeon 8060S, a canal of a sheet 120 m by 12 m adds about 1.2 to 1.8 ms to a frame of 10.9 ms
(:ref:`water-traced`). The sheet walks the lights of its tile, as the lit surfaces do, so a scene of hundreds of lights costs a sheet the
lights that reach each of its tiles; this changes no draw's cost where the frame has 8 lights or fewer. The reflection rays share the frame's ray scene with the traced shadows, reflections and occlusion, and the frame's colour of a
frame before is kept for them whether or not ``rayTracedReflections`` is on. A frame with water is drawn as linear HDR.
``waterReflectionShare`` 4 (``OPENGLCONTEXT_WATER_REFLECTION_SHARE``) traces one reflection ray for each 2 by 2 pixels of a sheet, and
``waterReflectionReach`` (``OPENGLCONTEXT_WATER_REFLECTION_REACH``) ends its reflection rays at a distance in metres, and
``waterReflectionRipple`` ``shaded`` (``OPENGLCONTEXT_WATER_REFLECTION_RIPPLE``) traces them along the swell's normal, and
``waterReflectionScale`` 0.5 (``OPENGLCONTEXT_WATER_REFLECTION_SCALE``) traces them at half the size (:ref:`water-traced`).
The screen-space passes after the water trace no ray for the pixels a sheet covers and leave their colour as the sheet made it.

.. _vulkan-probe-grid:

Light-probe grids
-----------------

The raster pass of ``api='vulkan'`` and ``api='webgpu'`` lights surfaces from a ``LightProbeGrid``, and lays one over the
scene with ``sceneProbeGrid``, as the OpenGL passes do (:doc:`probegrid`). With ``rayTracedGI`` in effect the traced
irradiance cache takes its place (:ref:`vulkan-ray-gi`).

.. _vulkan-ray-gi:

Traced global illumination
--------------------------

With ``rayTracedGI`` on (``Context(api='vulkan', rayTracedGI=True)``, or ``OPENGLCONTEXT_RAY_GI=1``), on a device with ray
queries and a table of 1,024 textures, the raster pass gathers the diffuse light a surface receives from the surfaces around
it, in place of the environment's diffuse light. A surface the sun does not reach is lit by the surfaces it does reach, and
takes their colour: a white wall beside a lit red wall turns pink, and a wall beside a neon strip takes the strip's colour.
Elsewhere ``screenSpaceGI`` decides, and the log says why once. Turn ``rayTracedShadows`` on with it: the lights that
reach what a ray hits are tested with the rays of the frame's shadow casters, so without it a hit is lit as if nothing
stood between it and the light. Turn ``emissiveLights`` on for a scene lit by glowing surfaces (:ref:`vulkan-emissive-lights`).
The rays, those of the irradiance cache and the shadow rays of what they hit meet the thinned copies of alpha-masked meshes (:ref:`vulkan-foliage-rays`).

.. list-table::
   :header-rows: 1
   :widths: 25 12 63

   * - Field (environment variable)
     - Default
     - Meaning
   * - ``rayTracedGI`` (``OPENGLCONTEXT_RAY_GI``)
     - off
     - Trace the bounce light. A surface nothing covers is lit as the environment's diffuse light lights it without the option; one that
       is covered has less of the environment and more of what stands around it.
   * - ``rayTracedGIRange`` (``OPENGLCONTEXT_RAY_GI_RANGE``)
     - 30
     - How far a ray looks for a surface, in metres, from 1 to 1,000. A ray that finds none brings the environment's light
       from its direction.
   * - ``rayTracedGIRays`` (``OPENGLCONTEXT_RAY_GI_RAYS``)
     - 1
     - Rays a traced pixel sends each frame it is traced, from 1 to 16. A traced pixel stands for 2 x 2 pixels of the frame, and
       half of them are traced each frame, so the default is a ray for an eighth of the frame's pixels. Each ray takes the next
       direction of a pixel's low-discrepancy sequence, which comes round after 1,024 frames. Each pixel's sequence is
       offset by a hash of its place, so what error the rays leave is grain.
   * - ``rayTracedGICell`` (``OPENGLCONTEXT_RAY_GI_CELL``)
     - 1
     - The side of a cell of the irradiance cache in metres, from 0.25 to 16. The cache is 32 x 16 x 32 cells about the camera.
   * - ``rayTracedGIIntensity`` (``OPENGLCONTEXT_RAY_GI_INTENSITY``)
     - 1
     - Multiplies the light the rays gather, from 0 to 8; 1 is the light as it arrives.
   * - ``rayTracedGIFar`` (``OPENGLCONTEXT_RAY_GI_FAR``)
     - 6
     - The distance in metres from the eye beyond which a pixel takes the irradiance cache's light where it is and sends no ray, from 0 to 1,000;
       0 sends rays at every distance. A pixel's light from the cache has the cache's resolution, and in a box of 8 m with cells of 1 m it is within about
       20 per cent of the rays' where the rays are within 12.
   * - ``rayTracedGIReference`` (``OPENGLCONTEXT_RAY_GI_REFERENCE``)
     - 0
     - From 1 to 16, the bounce light is a path trace of that many surface hits for each ray, lit by the frame's lights and the surfaces'
       emission, with no cache and no frame before it, and every pixel is traced every frame. Each hit traces a shadow ray toward every
       light that casts, the lights with a sampled shadow among them, as the cache's hits do. It is what the bounce light as it is drawn is
       measured against (``tests/unit/test_vulkan_ray_gi_sponza.py``); with 16 rays and a range of 1,000 it settles to the light of
       the scene within the noise that remains. 0 draws the bounce light.

How it is drawn, each frame of one view:

* Rays leave each pixel of a target half the frame's size over the cosine-weighted hemisphere of its normal. The pixels are
  traced in a checkerboard that swaps each frame, and the filter fills in the others. The traced pixels of a row are drawn side by side
  into a target half as wide and then put in their places, so that every lane of a wave of the trace sends rays.
* A ray that meets a surface the screen showed a frame ago takes the colour it had then, which holds that surface's own
  bounce light: the light of further bounces gathers over the frames. Any other hit is shaded where the ray meets it, as a traced
  reflection's hit is (:ref:`vulkan-ray-reflections`) without its specular term: its emission, with the maps of its material, and each
  light that reaches it with a traced shadow, on a translucent surface (``diffuseTransmission``) from either side, so that the shaded side of a
  sunlit leaf is lit through. The light such a hit receives from the surfaces about it is read from an irradiance cache and
  multiplied by the hit's diffuse colour.
* A ray that finds nothing within ``rayTracedGIRange`` brings the environment. A pixel is lit by the environment's diffuse light
  on its surface, the term the lit colour has without the option, times the share of the environment's radiance that the rays
  which left carry, each weighted by the radiance of its direction. A pixel whose rays all leave has exactly that term and no
  grain; one whose rays all meet a surface has none of it.
* The cache is a grid of 32 x 16 x 32 probes of ``rayTracedGICell`` metres (1 m) that follows the camera, its centre 0.3 of its extent
  ahead of the eye along the way the camera looks, so that most of it is in front of the camera. Each probe holds the
  light that arrives along each of its six axes, as the mean radiance over the cosine-weighted hemisphere of that axis, from four rays a frame
  per axis blended into what it held, and whether it is outside geometry (its ray met the back of a surface first). A hit
  reads the eight probes about it, weighted by distance, by how far each is in front of the hit's surface and by the share of each
  one's faces that face along its normal. The probe that weighs most is taken to be in the hit's own room, and a probe counts only where the
  links between the probes along the edges of the cell join it to that one: each probe has a flag for each of its six neighbours,
  set where nothing is between their centres. A wall between two probes cuts them apart, and the light of the room beyond it does not
  reach the near side. A pixel past ``rayTracedGIFar`` and a traced reflection's hit take as that probe the
  heaviest one a ray from the point reaches with nothing in between, and take no light from the cache where none is reached: a probe above
  a ceiling weighs most for the top of a wall below it, and holds the dark of the space above. A cell the window takes in starts afresh. The first frames of a cache are averaged evenly, and later ones weigh 0.1;
  where the window stays where it is and the ray scene and the lights stay as they are (the lights are compared where they are in the world, so a
  camera that moves does not change them), the frames after the 40th are averaged evenly again,
  down to 1/256, which takes the grain of the probes out of a still view (``webgpuraygi.cache_blend``). The cache and the filter's history
  are half floats, and a blend that small moves a texel by less than a half float's step: each is stored rounded down or up at random, so
  that it moves by the blend on average and a still view settles on the mean of its frames (``shaders/slang/_half_rounding.slang``).
  While something in the scene moves, the probes the pixels' rays and the reflections read are updated each frame and the others one frame in 4;
  the later bounces of a light that changes follow it up to 3 frames later.
* A pixel more than ``rayTracedGIFar`` metres from the eye sends no ray: it takes the cache's light where it is, to the cache's resolution.
* The rays are filtered by three draws over their neighbours: the 5 x 5 pixels about a pixel, the 5 x 5 three pixels apart,
  and, for a pixel that has gathered fewer than 16 frames of its own, the 5 x 5 seven pixels apart, so that a surface that has just
  come into view is smooth from its first frame. Each weighing a neighbour that was traced by its distance and by its depth and normal against the pixel's.
  The neighbours' depth and normal are read from a texture of the target's size that a draw of its own makes. The result is accumulated over
  frames, found where the surface was: each of the four texels about that point counts only where the distance in front of the eye it shows is
  within 0.5 per cent of the pixel's, and what one texel of its slant moves the distance by, so that a column does not take the light of the
  wall behind it, and the weights of the texels that count are made to sum to one. The first frames are averaged evenly. While the ray scene or the
  lights change, later ones weigh 8 per cent. While they stay as they are the light a surface receives stays too, wherever the camera is:
  the frames go on being averaged evenly down to 1/64, a new one weighing no less than 1/32 while the camera moves and in the first 31
  frames after it stops (``webgpurayfilter.view_weight``). A still view draws up to 64 more frames, over which the grain goes.
  A pixel also counts the frames its own history holds and averages them evenly until that weighs less than the weights above, so
  that the light of a surface newly in view settles at the rate its own frames allow.
  The light of the bounces takes longer to gather: ``context.framesToConverge()`` stays above 0 until 400 frames have been drawn since the
  ray scene last changed, so a settled capture and an on-demand window draw the scene lit by its bounces and not by the first of them.
* The light replaces the image-based diffuse light of the lit colour: the surface's diffuse colour times the light the rays
  gathered, upsampled to the frame's size with a filter guided by depth and normal. A translucent surface (``diffuseTransmission``)
  takes the environment's light from behind as well, and the rays, which leave its front, stand for both: their light is multiplied by the
  brightness of the whole over that of the light in front. A leaf in a canopy is then covered from behind as from in front; a leaf
  covered in front and open behind is darker than the light from behind gives it.

Where ``emissiveLights`` is on, the lamps of a glowing shape light what is near it directly, so the traced bounce light does not count
the emission of a hit on a shape whose emissive colour reaches ``emissiveLightThreshold`` as light: the shape still shows its glow where
it is seen and in reflections, and a ray that hits it brings what it is lit by but not its glow (the colour of the frame before, which
holds the glow, is not read for those rays). The emission of a shape below the threshold, which has no lamps, is counted, and with
the option off the rays count all of it. Either way a surface near a glowing shape is lit once.

An emissive material lights what is near it through its hits: a glowing strip, sign or window needs no light node, and a
surface it cannot be seen from is dark. A small bright emitter is hit by few rays, and the light it casts by them is grain that the filter
and the frames only partly remove: the filter spreads it into a mottle, which changes from frame to frame. With ``emissiveLights`` on, the emitter is a lamp, sampled by a ray toward it, and the surfaces
about it are lit without grain; ``oglc-gi-demo`` turns it on and ``e`` switches it to show the difference.

``oglc-gi-demo`` is an alley lit by neon alone (:ref:`gi-demo`); ``oglc-bridge`` of openglcontext-raytrace-demo is a street and a canal in full sun under a highway, whose underside is
lit by the sunlit ground beside it.

Ambient occlusion
~~~~~~~~~~~~~~~~~

The rays take in what stands near a surface, as occlusion does, so the diffuse light the traced bounce light leaves for
ambient occlusion to scale is none where a ray was traced: its darkening of the diffuse light has nothing to act on, and the
bounce light is not darkened twice. What ambient occlusion still scales is the specular light, which traced reflections
replace where they are on.

The rays also say how much of the environment reaches a surface, which the environment's specular light does not: the
walls of a room hide the sky from a cupboard door as they hide it from the floor. Where the traced bounce light covers a
pixel, the specular light of the environment that the reflections leave (all of it with ``rayTracedReflections`` off,
the share too rough for them with it on) is scaled by the light the rays found over the environment's irradiance on the
surface, by luminance and held to 1. A surface under the open sky keeps its reflection of it; one in a closed room
reflects as much of the sky as its rays see. ``rayTracedOcclusion`` traces rays of its own for that; leave it off with ``rayTracedGI``
unless the specular occlusion of a surface without reflections is wanted.

What the bounce light costs
~~~~~~~~~~~~~~~~~~~~~~~~~~~

On a Radeon 8060S through Mesa, drawing 3840 by 2160 from 1920 by 1080 (``temporalAA='taau'``, ``renderScale=0.5``) with traced shadows and
reflections, the graphics card's time (timestamp queries) of each stage of the bounce light, in milliseconds, medians:

.. list-table::
   :header-rows: 1

   * - View
     - Pyramid
     - Links
     - Cache
     - Rays
     - Guide
     - Filter
     - Correction
     - Total
   * - The courtyard of the Khronos Sponza under a sun, standing
     - 0.05
     - 0 (0.05 where the window moves)
     - 0.37
     - 3.2
     - 0.07
     - 0.27
     - 0.31
     - 4.3
   * - The same, walking its length at 2 m/s
     - 0.05
     - 0.05
     - 0.37
     - 2.9
     - 0.05
     - 0.26
     - 0.28
     - 3.9
   * - ``oglc-showcase --gi``, the camera path ``hero`` at 6 s (120 lights, ``emissiveLights``)
     - 0.05
     - 0.10
     - 0.93
     - 2.9
     - 0.03
     - 0.27
     - 0.20
     - 4.5
   * - ``oglc-showcase --gi``, the camera path ``walk`` at 8 s
     - 0.05
     - 0.09
     - 0.76
     - 3.5
     - 0.04
     - 0.29
     - 0.20
     - 4.9

The cost of the rays grows with the lights of the frame, since each hit is lit: a hit chooses among the few lights its cell of the cache holds
(the four that count most at the cell's centre, a directional light among them) in place of all of the frame's, and samples one. The traced reflections
of the two views of the showcase take 13 and 27 ms of their own. ``rayTracedGIRays`` multiplies the cost of the rays, ``rayTracedGIFar`` lowers it
(6 m in place of 12 saves a millisecond in the courtyard), and the cost of a ray grows with the size of the ray scene and with how far the ray goes
before it hits something or leaves. A walk through a street of the ``opengl_towns`` fantasy city at dusk at 15 m/s with ``rayTracedGI`` off takes 72 fps
and a 99th percentile of 34 ms, with or without this pass in the build.

Limits:

* Normal, occlusion and light maps, the light probe grid, local fog and the scene's fog, and the material extensions
  (clearcoat, sheen, transmission and the rest) are not applied to a hit. The environment a ray brings is the scene's: the
  zones that reach the surface are not read. A material's occlusion map is not applied to the pixel either: the rays find the occlusion.
* A hit that was not on the screen a frame ago is lit by the lights, its emission and the cache's light, and by nothing else:
  no ray is traced from the hit. The cache has the resolution of its cells and covers 16 m about the camera each way
  horizontally and 8 m vertically: a patch of light smaller than a cell is spread over it, and a hit outside the window gets no further bounce.
  Where the light that reaches a place differs much from the light that reaches the surfaces it sees out of the
  screen's sight, the picture differs from a path tracer's, and ``rayTracedGIIntensity`` scales the whole.
* Skinned meshes, water and other shapes moved in their vertex stage, blended and transmissive surfaces, and terrain,
  the vegetation layers other than instanced tree meshes and the other layer nodes are not in the ray scene, so rays pass through them where they are not on screen.
* Light baked into a lightmap or the probe grid is part of the surface's image-based diffuse light, and is replaced.
* A mirror (a planar reflection) takes none of it.
* The filter spreads the light over surfaces of one plane for up to 12 pixels of the half-size target, so a gradient of
  the light finer than 24 pixels of the frame is smoothed, and a bright small patch of light is lowered by the filter's spread.
* A frame drawn while the ray scene is being built (shapes the frame has not yet made, or structures not yet built from them) is left as it was, and its colour is not kept for the rays of the next: a light
  whose shadow rays pass through geometry that is not built yet would be gathered as lit.
* A frame with no frame before it (the first, a resize) traces every ray against the ray scene.
* Each bounce takes a frame, so a scene whose surfaces reflect much of the light (an albedo of 0.6 or more) takes some tens of frames to
  settle: a closed box of glowing walls of albedo 0.6 is within 10 per cent of the radiance every bounce adds up to after 150 frames and
  within 4 per cent after 400. The light of a wall that is removed fades over a few tens of frames.
  ``framesToConverge()`` asks for the 400. A scene whose surfaces reflect more than that takes longer, and a picture drawn with fewer
  frames is darker than the one it settles to. In a box of 8 m lit through a hole, with the cache's cells of 1 m, the light of the walls
  the sun does not reach settles at 1.21 of the box's radiosity, and the reference trace at 0.96. Read from the cache alone at every
  pixel, as a pixel past ``rayTracedGIFar`` is, it is 1.41 with cells of 1 m and 1.79 with cells of 2 m: a probe stands at the centre
  of its cell, half a cell nearer than a wall beside it to everything the room sends, and in a corner the lookup takes probes a cell
  away, which see more of the room than the corner does. The floor of that box is at about 1.2 of its radiosity in the middle, where it
  is 10 levels of 255 and a level is a tenth of it, and about 2 in the corners.
* Light that comes from a small bright patch, such as the sunlit square of that box's floor, is met by few rays. A view that moves sees it
  vary from frame to frame; a still view averages it as it settles.
* ``tests/unit/test_vulkan_ray_gi.py`` solves the radiosity of boxes of diffuse patches (an open top under a flat sky, a hole the sun comes through, a glowing patch) and compares the
  light of the context once it wants no more frames with it: the open top to within 12 per cent, and the boxes lit by a small patch, averaged
  over 64 frames, to within 20 per cent above and 12 below.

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
   $ oglc-gi-demo --no-lamps

It opens with ``rayTracedShadows``, ``rayTracedReflections``, ``rayTracedGI``, ``emissiveLights``, ``bloom`` and ``temporalAA='taau'`` on, drawn at
two thirds of the window's size. ``g`` switches the bounce light (``rayTracedGI`` and ``screenSpaceGI``, so that a device
with no ray queries draws the screen-space one), ``r`` the reflections, ``e`` the glowing surfaces as lamps (``emissiveLights``; off, the
neon's light reaches the walls by the rays alone and shows as grain), ``b`` the bloom, ``[`` and ``]`` halve and double
``rayTracedGIIntensity`` between 0.25 and 8, and ``m`` steps the render scale among 1.0, 0.667 and 0.5. The scene is
``OpenGLContext.bin.gi_alley.Alley``, which holds no GL.

.. _vulkan-ray-tracing:

Ray tracing
-----------

With ``rayTracing`` on (``Context(api='vulkan', rayTracing=True)``, or
``OPENGLCONTEXT_RAY_TRACING=1``) every light casts a traced shadow, and smooth
metals reflect the scene around them. The tracer draws the frame in place of the
raster pass, so ``rayTracedShadows``, ``rayTracedReflections``, ``rayTracedGI``
and ``emissiveLights``, which add rays to the raster pass, have no effect while
``rayTracing`` is on; with it off they draw the textured raster frame with those
rays.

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
built again when ``set`` is given other placements. A scene built over as many
placements as it has room for (room is made for half as many again as the
first ``set`` gives, and for 64 at least) is built in place, which leaves the
bind groups naming it as they were: ``set`` answers ``False`` for it and
``scene.version`` counts the change. ``set`` answers ``True`` where the scene is
another structure, after which the bind groups naming it are made again. A
``RayBlock`` of placements given as ``fixed`` beside the placements that move
is made into instance records once and kept while the same block is given
again, so a frame in which a few of many placements move works on those few.
``block.extended(added, removed)`` is the block of the same placements but
``removed`` (placements of the block, by identity), with ``added`` after them;
a scene set with the block it was extended from makes records for ``added``
alone and lets go of those of ``removed``, so a block that a few placements
join or leave costs those few. The block holds the one it was extended from
weakly, and a scene that does not hold that one places the block whole. The
placements of a block left out for want of time to build their structures
(``scene.pending``) are the only ones of it the next ``set`` places.
A build runs ahead of the next frame submitted, so ``set`` does not wait for the graphics card. ``data`` is what a shader reads as the instance's
custom index, and ``mask`` (8 bits) says which rays meet the placement: those
whose own mask shares a bit with it.

A ``PosedRayGeometry`` is triangles whose positions the device writes: its
``vertices`` is a buffer from ``scene.posed_buffer(count)``, which a compute
pass writes three floats a position into, and ``first`` is the position its
triangles' indices count from. Its structure is built so that it can be made
again over new positions: ``scene.refit(refitted, rebuilt)`` refits the
structures of the first list (fast, and the tree keeps the shape it was built
with) and builds those of the second anew, in one command ahead of the next
frame, and the next ``set`` builds the scene over them. A tree refitted from a
pose far from the one it was built over is slower to trace, so a caller that
refits every frame builds each anew now and then.

.. code-block:: python

   from OpenGLContext.render.device import PosedRayGeometry

   buffer = scene.posed_buffer(len(positions))
   figure = PosedRayGeometry(positions, indices, vertices=buffer)
   scene.set([RayPlacement(figure, transform)])
   # ... a compute pass writes the posed positions into buffer ...
   scene.refit([figure])
   scene.set([RayPlacement(figure, transform)])

A ``JoinedRayGeometry`` is two ``RayGeometry`` or more in one frame, placed by
one placement. A ray goes into the structure of every placement whose box it
crosses, so parts that overlap are traced faster joined than placed one by one.
A shader reads which part a ray met as the geometry index of the hit
(``CommittedGeometryIndex()`` in Slang), and the primitive index counts the
triangles of that part. ``scene.prepare(geometries)`` builds their structures
ahead of the ``set`` that places them, within ``scene.build_seconds``, and
returns how many are left; ``scene.built(geometry)`` says whether one is made.

.. code-block:: python

   from OpenGLContext.render.device import JoinedRayGeometry

   tree = JoinedRayGeometry([trunk, bark, leaves])
   if not scene.prepare([tree]):
       scene.set([RayPlacement(tree, transform, data=first_record)])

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
device's buffers and textures from what is ready. The uniform factors of a
``PhysicalMaterial`` (``webgpuprepare.factors_of``) are made there too, once for
the material node whichever shapes share it, and kept until a field of the
material or of a node it holds is set. Vulkan fills a texture's mip
levels on the device. A mesh a loader marks ``unique`` is not compared with
others for one to share.

.. _vulkan-build-pace:

Building a scene over frames
----------------------------

A shape's draw is made from its mesh, material and maps the first time a frame asks for it.  A frame
makes that for the first shape that has none, for up to 16 more while it has spent under 8 ms, and for as many more as fit in 4 ms
(``STATIC_FREE``, ``STATIC_FREE_SECONDS`` and ``STATIC_SECONDS`` in ``passes/webgpupass.py``), and leaves the others for the
frames that follow, so a world that arrives does not stop the frame it arrives in: shapes that take 25 ms each to make,
a mesh and several maps of a megapixel or more, are one to a frame, where sixteen of them would be a frame of 400 ms.  Shapes the pass
holds as columns (:ref:`vulkan-static-store`) join the columns on every eighth frame once it holds
any.  A mesh declared static (``PBRMesh.static = True``, as a streamed tile's are) is first drawn in that frame; any other shape is drawn by
itself until then, from the first frame after it is made.  The views of a frame, its mirrors' among them,
share the allowance.  A frame that takes shapes into the columns, and one after a frame whose ray scene left meshes to take in, makes
one new shape (``STATIC_BUSY_SECONDS`` is what it has after that one, 0), so that a frame does not do both kinds of work for a tile.
A shape whose field was set is made again at the same pace in every frame.  The
number of meshes, materials and textures a scene may have is not limited by this: every shape is
drawn once its draw is made, and a scene of several hundred shapes is whole after a few dozen
frames.

The pictures of a shape's maps are read, named and uploaded in the frame that makes it, unless a loader or the loading phase below made
them ready (``passes/webgpuprepare.py``).  A picture's name is a hash of its texels, which is made in eight parts on threads for a picture of
4 MiB or more: a 4096 by 4096 picture of four channels takes 7 ms to name where one hash takes 48.

A captured run (a settle capture, or ``OPENGLCONTEXT_AUTO_EXIT_FRAMES``) and a recording spread nothing: each frame
makes every shape it is asked to draw and every ray structure it meets, so the frame read back is the one desktop GL draws after as
many frames, on a fast machine and on a slow one.

``Context.shapesPreparing()`` is the number of shapes, levels of detail and ray structures still to be made, meshes the ray scene has not
taken in among them, and a bounded run asks for
frames until it is 0 (``Context.wantsMoreFrames()``; a settled capture waits for it).  A program
that draws a fixed number of frames and reads the last has the shapes made by then: sixteen or a few more after one frame.  ``OpenGLContext.testing.scenes.settled_image`` draws until the
count is 0 and returns that frame; ``tests/unit/test_webgpu_many_meshes.py`` draws a hundred
different meshes each way.

Until the pass has drawn a frame with every shape its scene had, no frame shows what is already on screen, and each frame builds for a
slice of 50 ms (``webgpupass.LOADING_SECONDS``) and holds what it made.  Where the rest of a frame takes longer than that, the slice is as
long as the rest, up to 250 ms (``LOADING_STRETCH`` times the slice).  A glTF scene of ten thousand shapes, each with a mesh and a material
of its own, is drawn in under half a minute.

In the loading phase, worker threads (``webgpuprepare.Ahead``, up to four) decode and digest the pictures of 128 by 128 texels or more
(``LARGE_PICTURE``) and count the alpha values of those with a non-opaque texel (the histogram the ray tracer's alpha test reads), and pack and bound the static meshes of 4,096 vertices or more (``LARGE_MESH``).  Half of each slice, at most, goes to
asking the shapes what they read.  A frame builds a shape when its pictures and triangles are ready: it waits for the first shape it makes,
and for the others only while its slice lasts.  Smaller meshes and pictures are read by the frame, which takes it no longer than handing
them over would.

With the ray options on, a frame of a loading view can show a shape that its rays do not meet yet: the ray structures are built a few
milliseconds at a time.  Such a shape casts no traced shadow and is missing from reflections and bounced light until it is built.  The frame
after the first traced frame with the whole scene starts the histories again (temporal anti-aliasing, reflections, bounce light, occlusion,
fog, water and the noise sequence of the traced passes), so the picture does not keep light gathered while the scene was incomplete, and a
view settles to the same picture whatever order its shapes and structures arrived in (``passes/firstload.py``).  A window keeps the
history of temporal anti-aliasing, so that no frame is shown without it, and the earlier light fades from it over the frames that follow;
a context with no window, and a frame that is read back, drop it with the others.  Shapes that stream in later
restart nothing: their light enters the histories at the rate of each filter, and the traced reflections of a still view take some hundreds
of frames to lose the earlier light.

Switching an option on or off draws one frame that builds what the new state needs: the pipelines of rasterised shadows when traced
shadows go off, the ray scene's structures when traced reflections come on, the bounds of every caster.  That frame takes 50 to 160 ms.
``OpenGLContext.warmup.OptionWarmup`` flips named boolean options of a context definition for a few frames once the scene has loaded
(``ready``, usually ``not context.shapesPreparing()``) and puts them back, so the first press of the key finds what it needs built;
``attach(context)`` runs it from the context's animation list and takes it off when the options are back.  In the showcase, with the three
traced options flipped for two frames, the frame of the first press of the reflections key went from 64 ms to 20 ms and of the shadows
key from 164 ms to 80 ms at 1280 by 720.  The frames drawn with the options flipped show the other state of each.

.. _vulkan-static-store:

Static meshes in few draws
--------------------------

A shape at more than one path (a glTF mesh that several nodes name, a ``DEF`` used again) has a column for each of its
paths, found by the path's identity (``StaticStore.find(shape, at)``). A path made again by a walk of the scene is a new
entry, and the entry of a path that is collected is let go with it. A shape that comes to a second path, or is left at
one, is held again as the walk finds it.

A static mesh is on a page of the pool whether or not another shape has the same triangles: shapes of equal triangles draw from one range, and meshes
that differ from ranges of the same pages, so 1000 distinct static meshes are a few multi-draws.

A ``PBRMesh`` is static until its vertices are written (``PBRMesh.is_static``), with nothing to set. The first call that writes them
(``set_vertices``, ``set_surface_deformer``) gives the mesh buffers of its own from the next frame, and it is drawn by its shape on every frame from then
on, at a few microseconds of Python for each shape. A mesh with morph targets or a skin is not static. ``PBRMesh.static`` says so in place of the engine:
``True`` for a mesh that is never written, which the GL pass's pool needs (:ref:`mesh-pool`) and ``GLTFScene.mark_static()`` sets on a loaded model, and
``False`` for one the application will write soon, which is then never put in the pool. Writing into ``mesh.positions`` directly is not seen; call
``set_vertices``.

Opaque static meshes, glass and meshes blended in any order are kept as columns (``passes/webgpustore.py``)
and drawn as multi-draws: one call for each page of the shared mesh pool, set of
samplers and winding, whose matrices, instance records and indirect records are made
over the whole column at once, in the native loop of ``native/render_core`` where it is
installed (``OPENGLCONTEXT_NATIVE=off`` uses NumPy).  A core declares the interface it was
built for (``INTERFACE`` in ``src/lib.rs``), and one built for another, from older or newer sources
than the engine, is refused with a warning and NumPy used (``OpenGLContext/nativecore.py``).  The native loop also records the
binds and draws of a pass's runs into the command buffer, fits the cascades of a
directional light's shadow maps (``native/render_core/src/shadow.rs``, the arithmetic of
``passes/shadowmath.py``), which every graphics API's shadow planning calls, and lists the lights
that cover each tile of a view with many lights (``native/render_core/src/lights.rs``, the
arithmetic of ``bin_rows`` in ``passes/webgpulights.py``: 395 lights over 8160 tiles take
0.3 ms where NumPy takes 6.4).  It also places the lights of glowing shapes (``emitters_of`` in
``passes/webgpuemitters.py``), which a frame with a moving glowing shape does again, and sizes the
grid a reflection's hit finds its lights in (``shape_of`` in ``passes/webgpulightgrid.py``).  Every
graphics API's pass chooses the levels of its level-of-detail nodes in it too
(``native/render_core/src/lod.rs``, ``passes/levelchoice.py``): 400 nodes take 10 microseconds where
NumPy takes 130.

With order-independent transparency on (:ref:`webgpu-oit`) the store holds blended static meshes as well, in runs of their own that the
weighted pass draws. A draw that blends in order (text, particles, a volume, a shape with a ``BlendMode``) splits a run into the shapes behind it and the
shapes before it, by the depth of each shape's origin (``WebGPUPass.stored_through``). With the option off, a blended shape is drawn by itself, farthest
first. Glass that refracts the picture behind it (``transmission`` in its ``full`` mode) is in runs of its own too: it writes its depth and
blends with nothing, so the nearest shows in whatever order it is drawn. A generated texture or a probe draws glass as a solid, each shape by itself. In the ``blend`` mode glass is drawn by itself, farthest first. Switching the option lets the blended shapes of the store go, or has them asked for again; until the store takes them each is drawn by itself.

A shape that a light grid lights (``LightGrid``, :doc:`pbr`) has a row of its own in the table of states, which stays from frame to frame, and is in runs of its own
beside the lightmapped shapes, which read no grid (``passes/webgpugridlight.py``). The grid is read again for the shapes that came or moved, in one call,
and for every shape where a field of the grid is set; an array written in place is not seen, so set the field. The views of a frame that draw from the store have one grid:
a layer with another draws its shapes by themselves. A LocalFog, a ClipPlane or a zone that is in the scene has every static shape drawn by itself. A shape whose material, texture transform or picture is set in four frames close together (a scrolling texture, a pulsing colour) is drawn by itself until it has been left alone for 120 frames, and the frames in between ask nothing of the shapes the store holds.

The runs of the store are rows too (``RenderPassEncoder.draw_run_rows``, ``record_run_rows``): a row of five integers names the run's ``RunPlan`` by its
place in the pass's table of plans, the list of shared groups it reads, its mapping offset, and the byte offset and number of its records in the frame's
indirect buffer, and one call records the runs of a pass between draws of another kind, binding the shared groups again where the list changes. A
plan is registered under a number with ``register_plan``, as a mesh plan is, with its vertex buffers (vertices, extras and the joints and weights of a
skinned run, in the slots they take). A device with no ``record_run_rows``, and a device whose audit is on, record each list of rows with ``draw_runs``.

The draws that are not runs of the store, a skinned figure's, a shape that blends in order, a car's shapes, and those of the shadow maps, are recorded
together too (``RenderPassEncoder.draw_mesh_rows``, ``record_mesh_rows`` in ``native/render_core/src/record.rs``): what a
draw binds that does not change from frame to frame (its pipeline, its group at index 1, its vertex and index buffers) is a
``MeshPlan``, made once for the draw's static and the state of the pass and kept with the bind groups, so a frame
adds a row of ten integers for each draw (the plan's place in the pass's table of plans, the list of shared groups it reads, its
dynamic offsets and its draw arguments) and one call records the lot.  A plan is registered with the native loop as a number the first time
a frame records it, and a frame keeps the resources of each plan it drew until it has run.  A draw that counts samples for
a mirror's sight, a wireframe, a line or point set and a layer node's draw are recorded one at a time.  ``MeshPlan``
and the call are on the device interface: a device with no native recorder, and a device whose audit is on, bind each draw itself
(``draw_meshes``, the same draws as one ``MeshDraw`` each).

The casters of a shadow map are held as columns (``passes/webgpucasters.py``): each one's world matrix, box and first joint, and for a caster
drawn alone the end of its object block and the template draw it is drawn as, a template being one mesh drawn posed, clipped or waved or not.
A map tests every caster's box against its light's frustum in one call, writes the model-views in the light's view with one matrix product, and
makes the records of each instanced batch and the object blocks of the casters drawn alone from those arrays.  The casters drawn alone are one
draw of the map, not one each (``RenderPassEncoder.draw_mesh_set``, ``record_mesh_set`` in ``native/render_core/src/record.rs``), recorded by
one call whose cost in Python does not depend on how many there are.  A template's ``MeshPlan`` is made once, kept with the columns while the casters are the same
and the pass's bind groups are the ones it was made from, and registered with the native loop as a number
(``register_plan``, ``release_plans``) that the call names.

The casters that are one draw of a mesh at a place are columns of their own (``WebGPUPass.steady_casters``), made once for as long as the same meshes are at the same places
(each caster's world is the one array its path's matrix is while the transform has not moved) and read by every map beside the columns of the frame's other casters (the posed
figures, the casters of placements and the clipped and waved, and the casters that moved in the last 30 frames, ``STILL_FRAMES``).  A frame in which a figure or a car moved asks nothing of the casters that stand still.  A posed figure that is a crowd
of one is a single caster of a map, recorded with the other single casters, and a crowd of two or more is an instanced batch.  The scene walk
(``webgpuscene._resolve``) reads which shapes have a geometry and which lights are on in two passes of C calls and keeps the lists of the frame before while both are as they were;
the mirrors among the shapes (``scene_mirrors``) are kept while the shapes and paths are the objects of the frame before.
A kept walk asks the ``Switch`` and ``LOD`` nodes in it what they render only after one of them announced a change of choice
(``SWITCH_CHANGE_SIGNAL``), and asks any other node that chooses its children each frame; a scene of hundreds of ``LOD`` nodes costs no per-node call on a frame in which none changed.
The nodes that announced since the walk was last current are the ones asked: the walk remembers the senders of the last 4096 announcements, and asks every node it holds where more than that were made since.

A view's walk of its shapes is kept while nothing the store's shapes are drawn from changes
(:ref:`vulkan-build-pace`), crowds drawn from their columns among them: a frame asks the shapes that are not in the store or a
crowd and no others.  Shapes a frame left to be made later are among those it asks, so the frames over which a tile's shapes are made
ask for those shapes and not for the whole scene.  A shape the store holds that is made again, because its material or geometry was set,
ends the kept walk.

.. _vulkan-tape:

A frame's other commands are recorded by one native call too. The encoders of a Vulkan frame write each command as a few 64-bit words on a tape
(``TapedCommands`` in ``backends/vulkan/commands.py``), and ``record_tape`` (``native/render_core/src/tape.rs``) makes the calls in order. The tape is
played before the frame is submitted and ahead of anything else that records into the frame's command buffer: a native list of draws, a copy, or a
caller that asks for the buffer (``frame.recording()``). A device with no ``record_tape``, and a device whose audit is on, make each call as it is
asked for (``DirectCommands``). ``device.taped`` says which, and may be set between frames. The pictures are the same.

Most passes of a frame are the same commands with the same resources as a pass of a frame before. The device keeps the words of the passes of the
last 12 frames (``KeptPasses``, ``device.kept_passes``), and a pass of the frame's list (:ref:`guide-frame-list`) that equals one of them is recorded
by copying its words behind the barrier this frame needs. A pass equals another where its attachments, clear values, pipelines, bind groups, dynamic offsets,
buffers and draw arguments all do. The table keeps no resource alive. A pass that draws rows of runs or meshes is recorded anew each frame, and so is every pass of a frame a
``PassLog`` watches.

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

A held shape that moves is placed by writing its columns: setting a field of a transform above it (a route
into ``translation``, a ``rotation`` set in code) names the transform, the frame asks the shapes under that
transform for their paths' matrices and writes them with one NumPy assignment, and nothing else of the held
shapes is visited.  A shape's matrix is that of the path to the last transform of its path, the same array, so the shapes
under one transform (a car's parts, a figure's meshes) are placed from one ask of that path (``webgpustore.Place``).  The shapes' vertices, materials and signals stay as they were, the ray scene places the
moved shapes' instances again, and the motion pass draws them with the model-view they had a frame ago, so
temporal anti-aliasing follows them.  A shape that moved is drawn in runs of its own, apart from the runs of the
shapes that stand still, so that what is made once for those (the ray scene's fixed placements, the shadow
casters' arrays) is not made again for each move; it returns to the runs of the shapes that stand still after
``webgpustore.REST_FRAMES`` (120) frames without moving.  A frame in which fifty shapes move costs the paths'
matrices of those fifty shapes and the writes of their columns.  A set that is not a transform's field
(a ``children`` change, a material, a geometry) is a change, and the next frame asks every shape.

The ray scene places the shapes that moved lately from columns as well (``RayColumns`` in ``render/device.py``, ``webgpurays.Moved``,
``RayScene.set(placements, fixed, moving)``): each one's mesh, mask and hit record are made once for as long as the set of those shapes is the
same, and a frame writes their places from the store's world matrices with one array assignment into the scene's instance records.  No object is
made for a moving shape in a frame that moves it.  What a frame asks of every held shape (whether it casts, whether it is in the ray scene, which
moved lately, its column) is asked of the entries of a kept walk once while the walk is kept (``_Settled.token``, ``moving`` and ``slots`` in
``passes/webgpupass.py``).

A shape that comes to move, or comes to rest, changes the token of the set, and the set is made again.  A set made again asks only the entries
the one before did not hold (``FrameRays._moved_items``, by entry and whether reflections show it), and keeps the placement of each row, by its geometry, mask and
record (``FrameRays._unplaced``), while the thinning of masked meshes and the shares noted of their pictures are as they were.  ``FrameRays.update`` on
440 entries, one of which comes to move, takes 1.6 ms where it took 9.3, against 0.6 ms for a frame whose set is unchanged.  An entry gathered while a mesh waited for room in the hit buffers, or
before its picture's alpha was counted, is gathered again by the next frame.

The shapes that stand still are given to the ray scene in parts (``webgpurays.FixedParts``, ``Fixed.in_parts``): one part for each held entry,
keyed by the entry and the count of the holds and moves that gave it another static or place (``webgpustore.Entry.serial``), and one for the
proxies, stand-ins and materials together.  A frame whose token is another gathers the parts it did not hold and lets go of those it no longer
has; a place that two parts place (one mesh at one matrix) is gathered from those parts together, in their order.  The fixed block is extended
by the placements that changed (``RayBlock.extended``), so a tile of shapes that arrives or leaves costs the ray scene those shapes.  Parts left
out for want of room in the hit buffers are gathered again in their order until one is left out again; those after it wait for the room of a
later frame, and a part gathered again as it was is not placed again.  Where the records are made again (the buffers moved, or the shapes
reflections show changed), every placement is made again with them, in one batch.  On the Radeon 8060S, a walk down a lane of the hero town
spends a median of 0.9 ms in ``WebGPUPass.upload_rays`` on a frame at which shapes arrive or leave, against 11 ms where every fixed placement
is gathered and placed again; what is left of it is mostly the bottom level structures of the meshes that arrived.

A skinned figure is held by the static store on a device that makes multi-draws (``WebGPUPass.storable``, ``webgpustore.Entry.posed``).  Its mesh is
on a page of skinned meshes, whose third vertex buffer holds each vertex's joints and weights (``webgpumeshpool.Page.skin``), and its record names the
first joint of its range of the joint palette in the last float of its material half.  The figures of one page and one set of maps (the table's, where it
holds their textures) are one run, drawn by one indirect multi-draw in each pass that draws them, the native loop binding the three vertex buffers
(``RUN_BUFFERS`` in ``native/render_core/src/record.rs``).  A held figure is drawn in the runs of the shapes that move while it is held, so the motion pass draws its run with
the palette of the frame before; it is not one of the shapes that moved lately, which come to rest after ``REST_FRAMES``.  Its bounding sphere is
``webgpustore.POSED_REACH`` (2) times its mesh's, which holds a pose that reaches past the rest pose.  A frame asks a held figure nothing unless its pose is one the CPU holds and it changed, or the palette's ranges did
(``WebGPUPass.pose_stored``); a pose a compute pass writes is in the palette already.  It casts into the shadow maps in its pose, from its record's
first joint and the box of its pose, or, in a traced frame, stands in the ray scene in its pose (:ref:`vulkan-ray-figures`).  A figure not yet posed, and one that arrives on a frame that holds no new shapes
(``HOLD_EVERY``), is drawn alone until it is held.  ``OPENGLCONTEXT_STORED_FIGURES=0`` draws figures from the crowds' columns instead.

An ``InstancedShape`` that stands still is held by the static store as one entry with a column for each placement (``webgpustore.Entry.columns``,
``StaticStore.hold(placements=...)``), so each placement is culled, ordered by distance and drawn in the run of the shapes that draw as it does.  It is held once its
path and its placements have been the same for ``webgpupass.PLACED_STILL`` (30) frames, and stays held while the path moves: a move is one product over
the placements.  Placements that change, whether the field is set or the array is edited in place, let the entry go, and the set is one instanced draw made each frame until it has stood still again.  A set
that is skinned, blended or glass, that a ``LightGrid`` lights, or that has a placement turned inside out is always that one draw
(``WebGPUPass.still_placements``).  On the Radeon 8060S at 1920x1080, a glisteel circuit with 49 such sets of 1,600 placements in all takes 12.0 to 12.5 ms a frame
where it took 13.8.

Where the store does not hold them (a device without multi-draws, or a frame with picking, scoped lights or zones), a shape posed by a skeleton is
drawn from the crowds' columns however few shapes draw as it does (``WebGPUPass.crowd_minimum``): a figure whose mesh and
textures are its own is a group of one, whose records, pose and shadow caster are rows of columns and not a draw, a caster record and a motion draw made
each frame.  Any other shape is a crowd from ``OPENGLCONTEXT_INSTANCE_MIN`` (4) shapes that draw alike.  The records of every group that needs them are
worked out together (``webgpucrowd.blocks_of``): the model-views, normal matrices and windings of all the groups' figures are one stack.

A render pass begins with a ``VkRenderingInfo`` that the device keeps for the targets it draws to (``VulkanDevice.rendering_info``, by each target's weak
reference, level, layer and clear), so a pass over the targets an earlier frame drew to makes none; a pass begun and ended with nothing recorded takes
8 microseconds on the software adapter where it took 17.

The motion pass writes the instance records of the groups that moved with one copy for each run of groups that follow one another in the table
(``MotionBuffers.write_instances``), and a skeleton's compute passes read their three records from one buffer that one write fills
(``WebGPUSkeleton._dispatch``): a write to a buffer the device reads is a staged copy and a command.  The bind groups and plans a pass keeps are
pruned every ``GROUP_FRAMES`` (16) frames in place (``_GroupTable.let_go``), so the plans of the casters' sets stay the same objects, and a set no frame
drew for that long is made again.

The nodes a route runs through are polled and bound as the GL pass does it: a ``TimeSensor`` or a ``KeySensor`` in the
scene is bound to the context when the walk of the scene finds it, so a ``TimeSensor`` routed through a
``PositionInterpolator`` into a transform's ``set_translation`` drives the shapes under that transform.

.. _vulkan-quality-ladder:

Quality that follows the frame time
-----------------------------------

``qualityLadder`` (``OPENGLCONTEXT_QUALITY_LADDER``, off by default) lowers settings while the GPU takes longer than its frame time, and
puts them back when it has room again. ``oglc-showcase`` has it on.

.. code-block:: python

   ContextDefinition(api='vulkan', qualityLadder=True)

A frame starts on the ``full`` rung. Each rung below it changes what the one above did not:

.. list-table::
   :header-rows: 1
   :widths: 14 66 20

   * - Rung
     - Settings
     - GPU time beside ``full``
   * - ``full``
     - The definition's own.
     - 1.00
   * - ``shared``
     - ``sampleLightsShare`` 2 and ``sampleLightsNearest`` (:ref:`vulkan-light-selection`), ``rayTracedReflectionShare`` 2
       (:ref:`vulkan-ray-reflections`), ``rayTracedOcclusionShare`` 2 (:ref:`vulkan-ray-occlusion`), ``volumetricFogHaloLights`` 4
       (:ref:`vulkan-fog-halos`).
     - 0.82
   * - ``coarse``
     - The above and ``litShadingRate`` ``'2x1'`` (:ref:`vulkan-shading-rate`).
     - 0.74
   * - ``distant``
     - The above, ``emissiveMergeDistance`` 20 (:ref:`vulkan-distant-lights`) in a frame with ``emissiveLights`` on and no traced
       shadows, and ``levelDetail`` 0.5 (:ref:`lod-level-detail`) in a scene with level-of-detail nodes.
     - 0.52

The ladder predicts a climb by the times beside ``full``. They are from ``oglc-showcase``'s ``hero`` view at 3840 by 2160 drawn from
1920 by 1080. An RTX 3060 Ti took 19.2 ms of GPU time at ``full`` and 15.9 on ``shared``. A Radeon 8060S took 17.8 ms at ``full``,
15.7 on ``shared`` and 15.1 on ``coarse``. The two lower rungs differed from ``full`` by 1.1 and 1.5 mean levels of 255, where two frames
at ``full`` differ by 0.9. The ``distant`` rung's time is from the same view at 1920 by 1080 with no ray queries, fog or weather on
the 8060S, where merging took a frame from 9.8 to 6.9 ms.

The target is 15 ms of GPU time, a 60 Hz frame with 1.7 ms to spare. ``qualityTarget`` (``OPENGLCONTEXT_QUALITY_TARGET_MS``, milliseconds,
1 to 1000) sets another, and ``dynamicResolution`` follows it:

.. code-block:: python

   ContextDefinition(api='vulkan', qualityLadder=True, qualityTarget=10.0)

A ladder spends the GPU time a change saves: a frame that takes 12 ms under a 15 ms target climbs a rung until it takes 13 to 15. A measurement
of a change to the GPU cost of a frame therefore pins the rung, with a ``qualityTarget`` that no frame reaches (100), or reports the GPU time
beside the rung the frame was drawn on. ``webgpu_pass(context).quality_ladder.target_milliseconds`` sets the target on a running pass
and outranks the field.

* A frame is timed on the GPU from its first command to its last. A time arrives two or three frames after the frame it is of.
* 6 times in a row over the target move the ladder down, to the first rung whose predicted time fits.
* 90 times in a row at which the rung above is predicted under 85% of the target move the ladder up one rung.
* A climb that is taken back within 360 times doubles the wait for the next climb, up to 2880; a climb that lasts longer ends the waiting.
* A frame whose CPU time is as long as its GPU time moves nothing down. The CPU time is that of preparing and recording the frame; what
  an application does between frames is not in it.
* Times taken while a scene is still loading are left out.

A change of rung makes no pipeline: the shares are values the shaders read, and the shading rate is set in the command buffer. In the
view above on the 8060S, the longest of the six frames after each of 12 changes took 20.5 ms, and 1 frame in 100 between changes took
longer than 20.9 ms.

A setting the application assigns or the environment names is left as it is, and a rung with nothing left to change is dropped.
Assigning means giving it to the definition's constructor or setting the field, to any value, the default included. Reading a field, or
opening the settings screen, leaves it with the ladder. A run whose frames are read back (``OPENGLCONTEXT_AUTO_EXIT_FRAMES``, a settled
capture, a recording) is drawn at full quality.

On a ``taau`` frame (:ref:`temporal-upscaling`) the render scale is the last step of the ladder, and one controller moves both. Over the
target, the ladder goes to its last rung first and the render scale drops after that, to 0.5 at the lowest. Under it, the render scale
returns to ``renderScale`` first and the ladder climbs after. The rungs save 18% and 26% of the GPU time of a scene whose cost is ray
queries and the lights of each pixel; a scene on a device with no ray queries is mostly lit surfaces, which only the scale reduces, in
proportion to its square. ``dynamicResolution`` assigned to the definition, to any value, or named in the environment, is left as it is:
``False`` keeps the scale at ``renderScale`` with the ladder running.

``context.renderStats.qualityRung`` is the rung of the last frame, None while the ladder is off, and the developer overlay shows it as
``quality``. ``context.renderStats.renderScale`` is the fraction of the window's width and height the frame was drawn at; streamed tiles choose their
level of detail by it, and so do ``ScreenCoverageLOD`` nodes (:doc:`lod`). Each change of rung and of render scale is logged at ``info`` with the GPU time that caused it. The log also says, once each
time it holds, when a frame stays over the target on the last rung at the lowest scale (with the GPU and CPU times), when the CPU took as long as the GPU to make a frame and so
holds the ladder where it is, and when readings wait because the scene is still making shapes. The arithmetic is
:mod:`OpenGLContext.passes.qualityladder`; the Vulkan pass's side is :mod:`OpenGLContext.passes.webgpuquality`.

.. _vulkan-shading-rate:

Shading the lit surfaces once for two pixels
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``litShadingRate`` (``OPENGLCONTEXT_LIT_SHADING_RATE``) is the pixels one run of the lit surface's fragment shader covers: ``'1x1'``
(the default), ``'2x1'`` or ``'2x2'``. Which pixels a triangle covers is still decided pixel by pixel, so silhouettes are as sharp; the
colour and the G-buffer of the pixels of a block are one value. On a Radeon 8060S, ``2x1`` took 0.6 ms off the GPU time of the ``hero``
view on the ``shared`` rung. ``2x2`` saves more and shows more: on an RTX 3060 Ti, with every lit surface coarse, it saved 2.9 ms to the
2.1 of ``2x1``, and differed from full rate by 2.1 mean levels of 255 to 1.3.

It needs a device with ``VK_KHR_fragment_shading_rate`` (``device.coarse_shading``); lavapipe has none, and a device without it shades
every pixel and says so once in the log.

Limits:

* It applies to the opaque surfaces of a frame that draws a prepass, which is a frame of one view with traced shadows
  (:ref:`vulkan-ray-shadows`) or with screen-space options (:ref:`depth-prepass`). Other views, and the passes of blended and transmissive surfaces, shade every pixel.
* A surface that may discard (an alpha mask, an unfilled fill, a clip plane) is shaded at every pixel, since a discarded fragment takes
  its whole block with it. Shading those coarsely too saved 0.4 ms more in the view above and differed from ``full`` by 2.6 mean levels
  in place of 1.5.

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

:py:meth:`submit` does not wait for the GPU, so the Python work of a frame
overlaps the GPU work of the two before it; a program that reads each frame back
waits for the GPU at the read. Mean time per frame over 120
frames drawn back to back, the same scenes: 2.0, 77, 4.5 and 1.5 ms on
``vulkan``; 1.3, 90, 2.7 and 1.1 ms on ``webgpu``; 1.7, 73, 3.2 and 2.8 ms on
``gl``.

What the lit pass costs
~~~~~~~~~~~~~~~~~~~~~~~

A view that draws a prepass shades each visible pixel once, in a pass that writes the frame's colour and the G-buffer. The pass tests against the
prepass's depth and does not write it: a pass that may write depth is shaded for fragments behind the surface that shows, and in the crane shot of
``oglc-showcase`` shaded 1.9 fragments for each pixel of the frame. The pass takes the time of its fragment stage, which grows with the vector
registers the stage needs, since the registers decide how many pixels a SIMD keeps in flight while their textures, lights and shadows are read.
Three things set the registers and the instructions of the stage.

* The material's parts. A pipeline leaves out the code for a clearcoat, sheen, anisotropy, iridescence, diffuse transmission with the scattering
  volume, the transmission of glass, the extension maps and a document's lighting (X3D's Phong equation, its texture chain, hatches and unfilled
  polygons) where the ``Mapping`` block of every draw it serves has zeros for them (the ``OMIT_COAT`` bit and the others of ``FEATURES`` in
  ``_lit_frame.slang``, set by ``webgpumaterial.omissions``). A scene whose materials differ in these has a pipeline for each combination it
  uses, made when a draw of the combination is first drawn. The shader of a plain metallic-roughness material is 6.7 thousand instructions in 108
  registers; with every part it is 19 thousand in 244.
* The rays of the lights past the eight the shadow mask holds, in a program that gives more than eight lights a ray of their own. The pixel
  traces them first, before the arithmetic of its material, so that the ray query's registers are not held beside the material's. The lit pass of a
  frame with eight or fewer holds no ray query.
* The lights. Each light that reaches a pixel costs the pass 0.5 to 1 ms at 1920 by 1080, whatever its kind: the lights with rays of their own and
  the strongest and the chosen lights of :ref:`vulkan-light-selection`. A light's cost is its evaluation of the material, so the lights that
  reach a pixel are what an application can change.

The shadow mask traces a light for the pixels it reaches. It takes the attenuation at a point a tenth of the way to the light from the position
the depth gives, so that a surface just outside the light's reach keeps its ray. The mask costs what the rays of the lights in range cost, 0.6 ms
in the crane shot of ``oglc-showcase`` where it took 4.9 ms when every pixel traced each of its four lights.

Measured on a Radeon 8060S through Mesa 25.2 over the camera path of the crane shot of ``oglc-showcase`` played in a loop, at 3840 by 2160 from
1080p with ``temporalAA='taau'``, every ray option and the global illumination on, the lit pass takes 23.5 ms before and 13.0 ms after. The
frame's GPU time falls from 50.4 ms to 35.6 ms, and the interval between frames from 50.9 ms to 36.4 ms.

The passes of a frame
~~~~~~~~~~~~~~~~~~~~~

A texture rests in the layout it is read in. A pass takes its targets to the layout they are drawn in and leaves them there, and the next
pass, copy or read-back takes them to rest in the ``vkCmdPipelineBarrier`` it begins with. A frame therefore makes one barrier call for each
pass, one between two dispatches of a pass, and one as it is submitted. A target the next pass draws into again changes no layout.

Each render or compute pass costs the thread about 45 microseconds to record whatever it draws: its barriers, its attachments and
its bind groups.  The crane shot of ``oglc-showcase`` at 3840 by 2160 from 1080p with every ray option on records 33 passes
(49 with the bounce light traced): the prepass and the lit pass that writes the G-buffer as it shades, six passes of the traced
shadow mask and the filters of the sampled shadows, the passes of the screen-space options (the trace of the traced reflections, the
resolves and the corrections), the fog's grid, the temporal resolve, and the bloom, which is a bright pass (written by the resolve where it is a compute pass, :ref:`vulkan-post-passes`), two blurs and a composite.  The
lit pass clears the G-buffer's attachments as it begins.  The pyramid of the depth, which the trace through the depth buffer and
the traced bounce light read, is made to its last level (nine passes) for those and to its first level (one pass) where the
reflections are traced by ray query and nothing else reads the levels above it.

The bloom blurs its glow, at half the size of the output, along each axis in one pass: the nine tap blur it is defined by, applied five
times, is one convolution with a kernel that reaches 20 texels either side of the centre, which a pass reads in 11 linearly filtered taps
(``passes/bloomkernel.py``).  A glow target under 160 texels across or high takes the five applications one by one, since the clamp of each at
the target's edge shows in a target that small.

.. _vulkan-post-passes:

The temporal resolve as a compute pass
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

On a device that runs SPIR-V (Vulkan) the temporal resolve is a compute pass that also writes the bloom's bright pass.

* ``shaders/slang/taa_compute.slang`` resolves a group of 8 by 8 pixels. It reads the scene's colour and depth for the group and a
  border of two texels once into group shared memory, where the 3 by 3 neighbourhoods of the colour box and of the nearest depth are
  read from, in place of nine texture reads a pixel. The arithmetic is ``shaders/slang/_taa.slang``, which ``taa_resolve.slang`` (the
  fragment resolve of the other devices) includes too, so the two write the same history. A frame whose scene target is larger than the
  history is resolved by the draw.
* The glow target is half the window's size, so each of its texels is the mean of a 2 by 2 square of the resolved picture. The threads
  of the even rows and columns read their square's resolved colours from group shared memory and write
  ``colour * clamp((luminance - threshold) / max(threshold, 0.001), 0, 1)`` into the bloom's bright target, and the bright draw does not
  run. The window's output must be an even number of texels each way and ``bloom`` on.
* The bright target is a texture of its own with storage usage, and the blur writes the two textures that the composite reads: a
  texture written by a compute shader is read more slowly by a shader that samples it, on Radeon drivers, and only the composite samples
  the glow's last blur.

The passes take 0.15 ms less than the resolve and the bright draw did, on the garden's walk at 3840 by 2160 from 1080p. The picture
matches the draw path's to within one level of 255 in a few texels, from the order the half precision sums are made in
(``tests/unit/test_vulkan_resolve_glow.py``).

The filters of the half-size passes (the traced reflections, occlusion and bounce light) weigh each neighbouring texel by how near its surface is to the
pixel's plane and how alike its normal and roughness are.  One pass ahead of them writes what they need to know of each texel as two half-size textures, the
guides (``RayGuide`` of ``passes/webgpurayfilter.py``, ``shaders/slang/rt_gi_guide.slang``): the shading normal and the distance in front of the eye, and the
roughness and surface class.  Each filter reads a texel of a guide for each neighbour where it would read the depth, the normal and the surface class of the
G-buffer and work out the position, and the guides are drawn once for a view's frame however many filters read them.  The guides are 16-bit floats: a
distance is held to 0.05 per cent.  The guides of the frame before are kept, and the filters of the bounce light and the occlusion take the frame before only
where the surface it shows at the point a pixel reprojects to is within 3 per cent (and 5 cm) of the distance the pixel's own surface was: a pixel that shows
what was behind a pier or a car a frame ago starts again, in place of showing the light of what was there for the 30 frames the history takes to fade.
The bounce light's filter does not compare the two frames' normals and does not hold the frame before to the spread of the rays about the pixel, as the
reflections' and occlusion's filters do. The guide holds the shading normal, which a normal map changes from one jittered frame to the next: the Sponza
arcade floor with the normals compared (down to a cosine of 0.3) is drawn at a mean of 16.7 where the reference trace finds 13.6, as the history is dropped
where it is wanted. A pixel traces one ray, the light of the rare bright ones (the sky seen through a gap) is part of its mean, and a spread taken from the
rays of the 3 x 3 pixels about it cuts them from the history, which settled a box open to a flat sky at 41 and 49 per cent of the light it has.  On a
Radeon 8060S at 3840 by 2160 from 1920 by 1080 the filters of the reflections and the occlusion take 1.0 and 0.8 ms of the hero path without the guides and
0.5 and 0.15 ms with them.

``scripts/gpu_pass_profile.py`` of openglcontext-raytrace-demo runs ``oglc-showcase`` and prints the GPU time of each pass of its frame, of each draw call of the prepass and the lit pass,
and the fragment shader invocations of those two passes, which a pass that shades fragments behind the surface that shows counts more of than the
frame has pixels.  A camera path loops and a frame's cost follows the camera's place on it, so the settle time and the measured time are counted from
the start of the path: two runs measure the same stretch of it.  The pass names carry the Slang module of the pipeline.

The lit pass shades each pixel in a quad of 2 by 2 whose lanes all run the shader, and a triangle that covers one pixel of a quad leaves three
helper lanes.  On the hero path 37.5% of the lanes of the lit pass are helpers (33.7 to 39.4% over four views; 30% of the quads have one live lane).
The pass's time follows its quads, so the triangles of the hero's 685,000 cost it the lanes of the pixels they do not cover; the levels of detail
(:doc:`lod`) are what reduce them.

Choosing the device
-------------------

``OPENGLCONTEXT_VULKAN_ADAPTER`` names it: ``software`` (lavapipe),
``hardware``, or text found in the device name, joined by ``:``.
``LIBGL_ALWAYS_SOFTWARE=1`` asks for software. With nothing asked, a discrete
GPU is taken before an integrated one and either before a CPU rasteriser;
devices of one kind keep the order the driver lists them in. A submission that
has not finished after 30 seconds, or 120 seconds on a CPU rasteriser, counts as a lost device: the window system
makes a new one, as it does for ``VK_ERROR_DEVICE_LOST``. A CPU rasteriser compiles shaders in the submission that
first draws with them, which is what the longer limit allows for. A device that counts as lost on the wait alone may only
be slow, so closing it waits for its pending submissions for the same time again. A submission still running after that
leaves the device undestroyed, since the driver faults on destroying what a running submission uses:
``VulkanDevice.leaked`` is true, an error is logged, and the device's memory is returned when the process ends.
A device the driver reports as gone (``VK_ERROR_DEVICE_LOST``) has no work running and is destroyed at once.
``OPENGLCONTEXT_VULKAN_VALIDATION=1`` enables the Khronos validation layer; its errors are logged and collect in
``context.windowsystem.device.messages``.

.. _vulkan-pipeline-cache:

The pipeline cache
------------------

A driver compiles a pipeline's shaders when the pipeline is made. Every pipeline
of a device is made through a ``VkPipelineCache``, which the device loads at
creation from the blob the last run on the same driver stored, and writes it back
where the driver has added to it (``VulkanDevice.save_pipeline_cache()``): in a
submitted frame once ``pipeline_quiet`` seconds (2) pass with no pipeline made, when the
process ends through ``OpenGLContext.processexit.flush_and_exit`` (a bounded run, which
skips ``close()``), and at ``close()``. A second run of a program compiles the
pipelines the first one made in the time the driver takes to read them.

The blob is an entry of the ``vulkan-pipelines`` namespace of
:doc:`diskcache` (``<cache directory>/OpenGLContext/generated/vulkan-pipelines/``), named by the vendor, device id, driver version and pipeline
cache UUID the device reports, so another GPU or a driver update reads another
entry. A blob whose header is not this device's is not given to the driver.
``diskcache.disable()`` turns storing and reading off. A software rasteriser such
as lavapipe puts nothing in the driver's cache, and stores nothing.

Mesa drivers also keep their compiled shaders in ``mesa_shader_cache`` under the
same cache directory, so a program that sets ``XDG_CACHE_HOME`` to a new
directory starts both afresh.

.. _vulkan-audit:

Auditing a device
-----------------

``OPENGLCONTEXT_VULKAN_AUDIT=1`` (or ``VulkanDevice.create(audit='on')``) makes a device keep an
:py:class:`~OpenGLContext.backends.vulkan.audit.DeviceAudit`. The audit records, for each buffer, texture, bind
group, pipeline and acceleration structure, the place in the program that made it (the first frame outside
``backends/vulkan``), the range of device memory it holds, what it names (a bind group names its buffers, textures
and samplers, a top level structure its bottom levels) and the last submission that read or wrote it. It checks three rules:

* A resource is destroyed only when no submission that uses it is still to run and no command buffer being
  recorded uses it. A destruction that breaks the rule raises
  :py:class:`~OpenGLContext.backends.vulkan.audit.LifetimeError`, naming the resource and its maker, and the
  resource is left undestroyed.
* The host writes a buffer in place only where every submission that reads or writes it has run. A write that
  breaks the rule raises ``LifetimeError`` where the write is made. The bytes a buffer's instances, vertices or
  records hold are read by the commands that name the buffer, by the shaders of a bind group that shows it and by
  an acceleration structure's build.
* A submission holds what its commands name. A command that binds a buffer, image, pipeline or descriptor set that the
  frame's ``kept`` list (or what a kept bind group names) does not hold raises ``LifetimeError`` at the submit.
  Each frame is held to its own ``kept`` list, and the uploads that run ahead of it to what they keep and the staging
  they read: a buffer that the uploads of the same submission keep (a buffer the host writes by a copy, on a device
  whose memory the host cannot reach) is not held for a frame that names it. A submission the caller waits for at once
  (``read_texture``, the tracer's ``render``) holds nothing and is not checked.

The commands are seen where they are recorded: the audit wraps ``vkCmdBindPipeline``,
``vkCmdBindDescriptorSets``, ``vkCmdBindVertexBuffers``, ``vkCmdBindIndexBuffer``, the indirect draws and
dispatches, and the copies, blits and clears, and reads the handles in the arguments of the native recorder
(``record_runs``, ``record_meshes``, ``record_mesh_set``). A resource used by a command the audit does not see (an image barrier, a
buffer address inside another buffer's data) is not checked.

When the driver reports the device lost, the audit writes to the log the last 256 submissions (number, counted or not,
the place that began the frame, how many resources the commands used and how many the submission held) and writes
every allocation, live or destroyed, with its memory block and the block's device address to
``vulkan-audit-<pid>.json`` in the temporary directory (``OPENGLCONTEXT_VULKAN_AUDIT_FILE`` names another file;
``{pid}`` in it is the process). A GPU page fault reports the address it read; the allocation that held it is found with

.. code-block:: console

   python -m OpenGLContext.backends.vulkan.audit /tmp/vulkan-audit-1234.json 0x80016e2a6000

which prints the block that contains the address and each allocation that has had those bytes, with its maker, the
submission that created it and the submission that destroyed it. An address in no block was in memory the device had
freed.

``OPENGLCONTEXT_VULKAN_AUDIT=serial`` also waits for each submission to finish before the next is made, so that a lost
device is reported by the submission that lost it. ``OPENGLCONTEXT_VULKAN_AUDIT=log`` logs
a violation and runs on, so that the work that breaks a rule can be run to the fault it causes; with the dump of
the lost device, the fault's address names the allocation the work read. The audit makes every memory block allocate with device addresses
(and puts a 256 byte buffer at the start of each to read the block's address), which takes a little more
address space.

``OPENGLCONTEXT_VULKAN_VALIDATION_FEATURES=sync`` enables the validation layer with its synchronization checks, which
report a write that follows a read or write of the same memory with no barrier between. The messages collect in
``device.messages`` as the layer's other errors do.

.. _vulkan-empty-depth-pass:

A colour-only pass after a pass with depth
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A depth-only pass (``Frame.render_pass(None, depth)``), with or without draws in it, records for a depth image that rests in
``DEPTH_STENCIL_READ_ONLY_OPTIMAL``:

#. one ``vkCmdPipelineBarrier`` with a global memory barrier and the image barrier from the resting layout to
   ``DEPTH_STENCIL_ATTACHMENT_OPTIMAL`` (both stages ``ALL_COMMANDS``);
#. ``vkCmdBeginRendering`` with no colour attachment and a depth attachment that is cleared to ``depth_clear`` and stored
   (loaded where ``keep_depth`` is set);
#. ``vkCmdEndRendering``;
#. the image barrier back to the resting layout, in the barrier call the next command of the frame begins with, or the one at the end of the frame.

The validation layer, with its core and synchronization checks, reports nothing for this sequence followed by a colour pass that
samples the depth (``tests/unit/test_vulkan_resolve_finite.py``), and the pass, the barriers and the ``VkRenderingInfo`` follow the
specification.  The sequence runs on lavapipe, a Radeon 8060S (RADV) and an NVIDIA GPU.

Intel's Windows driver 31.0.101.2114 (Vulkan 1.3.215, ``driverID`` ``INTEL_PROPRIETARY_WINDOWS``) takes an access violation, reading
address 0x68 inside the driver, at the ``vkCmdBeginRendering`` of a pass that has one colour attachment and no depth attachment when an earlier
pass of the command buffer had a depth attachment and a number of colour attachments other than one, and no pass with one colour attachment and a
depth attachment came between.  Three fresh processes of each recording on an Intel UHD 630:

.. list-table::
   :header-rows: 1

   * - recording
     - crashes
   * - a depth-only pass, then a colour-only pass
     - 5 of 5 (also with every optional member of the ``VkRenderingInfo`` null)
   * - two colours and depth, then a colour-only pass
     - 3 of 3
   * - three colours and depth, then a colour-only pass
     - 3 of 3
   * - two colours and depth, two colours without depth, then a colour-only pass
     - 3 of 3
   * - one colour and depth, then a colour-only pass
     - 0 of 3
   * - two colours and depth, one colour and depth, then a colour-only pass
     - 0 of 3
   * - two colours without depth, then a colour-only pass
     - 0 of 3
   * - a colour-only pass alone, or after another
     - 0
   * - a depth-only pass, a submit, then a colour-only pass in a new frame
     - 0 of 5
   * - any of the first four, with a pass of no draws, one colour and one depth attachment (``DONT_CARE`` loads and stores) before the colour-only pass
     - 0 of 3

The same fault ends 14 of 145 scenes of ``python -m OpenGLContext.bin.gltf_regression --api vulkan`` there with the rays off, among them
``ClearCoatTest`` at the composite of the order-independent transparency and the ambient occlusion passes after the G-buffer's.

:mod:`OpenGLContext.backends.vulkan.quirks` holds each such driver as a row of a table: the ``driverID``, the name the device tests, the
reason with this evidence, and ``fixed_in``, the first ``driverVersion`` without the fault (empty until a driver is known to be
fixed).  A device with the ``colour-only-after-depth`` row keeps one state for each command buffer, *tainted*: set by a pass with a depth attachment and
a colour count other than one, cleared by a pass with one colour attachment and a depth attachment and by the submit, and unchanged by any other
pass.  A pass with one colour attachment and no depth attachment that begins while the buffer is tainted is preceded by a reset pass: no draws, one
colour attachment (``RGBA8_UNORM``) and one depth attachment (``DEPTH32_FLOAT``), no load or store, over the render area of the pass that follows.
The images are one pair for the device, replaced by a larger pair when a pass outgrows them.  ``RESET_RULE`` (the colour counts) and
``RESET_SIZE`` (``None`` for the area of the pass that follows, or a size) are the two constants that change it.  Other drivers record
what they always did.  ``VulkanDevice.quirks`` lists the rows that apply, and the device logs each at ``INFO`` when it is made.

``OPENGLCONTEXT_VULKAN_QUIRKS`` forces a row on (``colour-only-after-depth``) or off (``-colour-only-after-depth``), joined by ``,``, so that the
recording is run and validated on any device (``tests/unit/test_vulkan_quirk_recording.py``).

Using the device and the tracer directly
----------------------------------------

:py:class:`~OpenGLContext.backends.vulkan.device.VulkanDevice` implements the
engine's :py:class:`~OpenGLContext.render.device.Device` interface: buffers,
textures, samplers, render and compute pipelines, bind groups, frames,
readback, GPU timers and surfaces. ``submit`` does not wait: up to two frames
run while the next is recorded. ``submit(frame, counted=False)`` leaves a submission out of that
count, for compute poses and uploads that are not a picture: it takes no place among the frames in
flight, and the host does not wait for the previous picture because of it. The scene's frame is the counted
submission. ``submit_with_next(frame)`` takes such a frame without submitting it: the device runs it inside the next submission,
after the uploads recorded before it and ahead of those recorded after, so a frame of compute poses and the scene's frame go to the
queue in one ``vkQueueSubmit``. It counts nothing among the frames in flight. The device submits at once where more than
``MOST_WAITING`` (8) frames wait, and a wait for the device (``wait_idle``, a read-back) submits them. A device without the
call (every other one) submits the frame with ``counted=False``. The submissions of the skin palette (the poses of a frame, and the copy that fills a buffer
grown to hold more joints), those of a crowd's skeleton compute passes and a window's present copy are
not counted: the picture is the scene's submission, a pose is paced by the frame that draws it, and a window has the same
two pictures in flight as an offscreen context. Uploads made by the device itself are not frames either. A frame that is dropped without being submitted (the recording of a
layer raised) is given up at the next ``begin_frame``: its command buffer is freed and a timer or occlusion query it was
to measure is free for the next frame; ``Frame.abandon()`` does the same at once. Its programs are SPIR-V, WGSL, or Vulkan GLSL
(``layout(set = group, binding = slot)``, separate textures and samplers).
Clip space is y up with depth 0 to 1.

``Buffer.write`` puts the bytes in place where every submission that uses the buffer has run, and otherwise records
a copy that runs ahead of the next submission, after those that use the buffer. A buffer a frame's commands name,
a buffer a bind group of the frame shows, and a buffer the uploads read (the instances and the vertices of an
acceleration structure's build, the source of a copy) are in use by the submission they are recorded into.

.. _vulkan-destruction:

Destroying what Python lets go of
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A buffer, texture, pipeline, bind group or acceleration structure is destroyed once Python has collected it and every
submission that was recorded before the next one has run: the collector queues the destruction and the next submission
carries it, so nothing the GPU may still read is freed. The destructions of one submission all run: a destruction that
raises does not stop the ones after it, and the first error is raised once they have run. ``VulkanDevice.close()``
waits for the device and destroys what is left in the reverse of the order it was made. A device counted as lost is
waited for up to 30 seconds and left undestroyed if a submission is still running (``VulkanDevice.leaked``).

.. _vulkan-memory-placement:

Where buffers are placed
~~~~~~~~~~~~~~~~~~~~~~~~

A device whose memory is shared with the host (an integrated GPU, a software rasteriser) places every buffer in its first
host-visible, coherent memory type, which the host reads and writes in place. A discrete GPU
(``VkPhysicalDeviceType`` ``DISCRETE_GPU``) reads device-local memory at the speed of its VRAM and host-visible memory across
the bus, so its buffers are placed by use (:mod:`~OpenGLContext.backends.vulkan.placement`):

.. list-table::
   :header-rows: 1
   :widths: 25 35 40

   * - Use
     - Memory
     - How the host reaches it
   * - vertex, index, storage and indirect buffers, acceleration structures and their scratch
     - device-local
     - ``Buffer.write`` is a copy from staging memory that runs ahead of the next submission; ``Buffer.read`` copies the bytes out and waits
   * - uniform buffers, and any buffer made with ``hint=BufferHint.STREAM`` or ``DYNAMIC``
     - device-local and host-visible where the window of the host onto the VRAM is at least 1 GiB (resizable BAR), device-local otherwise
     - in place while no submission uses it, by a copy otherwise; by a copy always where the memory is not host-visible
   * - the source of a copy (staging)
     - host-visible, coherent, not device-local
     - in place
   * - the target of a copy (read-back, ``hint=BufferHint.READBACK``)
     - host-visible, coherent and cached where the device has it, not device-local
     - in place

``OPENGLCONTEXT_VULKAN_PLACEMENT`` (or ``VulkanDevice.create(placement=...)``) is ``auto`` (the device's type decides),
``discrete`` or ``unified``. ``discrete`` on a device that shares its memory runs the copies a discrete GPU needs, with the
validation layer to watch them, whatever the memory types are.

``OPENGLCONTEXT_VULKAN_MEMORY`` (or ``VulkanDevice.create(memory=...)``) goes further and gives the device the memory types of
a discrete card to place its buffers among: ``window`` is a card whose window onto the VRAM is 256 MiB (a stream buffer is in
VRAM the host cannot reach), ``resizable`` one whose window is the VRAM
(:data:`~OpenGLContext.backends.vulkan.placement.LAYOUTS`; a ``MemoryLayout`` made by hand is also taken). Each memory type of
the layout is allocated from a type of the device that the host reaches as the layout's type says it does, and is mapped only
where the layout's type is host-visible, so a device that shares its memory with the host runs the paths of a card that does
not, and an ``auto`` placement is ``discrete``. The suite's tests of buffers and of the audit run on the device's own memory and
on each layout (``glcontext.VULKAN_MEMORY``).

Buffers and images are ranges of shared blocks of device memory (``backends/vulkan/memory.py``), kept apart by memory type,
by buffer or image and by device address.  The first block of each kind is 4 MiB and each after it twice the one before, up
to 64 MiB (``BLOCK_SIZE``); a resource larger than half of that has a block of its own.  A device with a few small resources
of a kind holds a few megabytes for them.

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

.. _vulkan-compaction:

Compacting acceleration structures
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Bottom level structures of geometry that does not move are built with ``ALLOW_COMPACTION``. A build writes the size the structure would
need if it were compacted into a query pool, and ``RayScene.compact()`` (called once a frame from ``FrameRays.update``) reads the sizes
of the builds that have finished, copies each structure into a buffer of that size with ``vkCmdCopyAccelerationStructureKHR`` in
``COMPACT`` mode, and moves what refers to it: the top level structure's instances, the joined structures' lists and the block and
column caches that hold the addresses. The structure it replaced is released after the submission that last used it has finished. One batch moves
in a frame, and the top level structure is rebuilt in place, so a frame that compacts traces what it would have without. Meshes that
are posed each frame are not compacted. The call answers the number of structures it moved.

Radeon drivers shrink a structure by about 30 per cent: the garden's bottom level structures take 458 MB before and 317 MB after, the
bridge quay's 875 MB and 616 MB. A driver that answers the built size (lavapipe) moves each structure into a buffer of the same size.
The ray passes trace 2 to 5 per cent faster over the smaller structures.

The glTF roster on Vulkan
-------------------------

Vulkan draws each view of the glTF conformance roster with passes and shaders
of its own, so it has baselines of its own: ``gltf_baseline/vulkan`` in the
reference images, blessed from renders on Vulkan after each was reviewed beside
desktop GL's baseline, which was checked against Khronos' own picture.

.. code-block:: bash

   oglc-gltf-regression --api vulkan --out-dir /tmp/vk-roster
   oglc-gltf-regression --api vulkan --out-dir /tmp/vk-roster --bless Duck   # after review
   pytest tests/unit/test_gltf_conformance.py -k vulkan

The command prints a verdict per view against its Vulkan baseline and exits 1
if one regressed; the suite fails the same views, and a view with no Vulkan
baseline. Each verdict line ends with how much of the frame differs from desktop
GL's baseline, and the report shows that baseline in a column beside the
render; that comparison does not fail the run. ``--bless`` with ``--api
vulkan`` writes only the Vulkan baselines, and only from renders drawn on
Vulkan. Both hold a view to the standing it has in
``OpenGLContext.testing.gltfconformance`` (:ref:`reference-images`); a scene
whose frame differs between Vulkan devices by more than the general tolerance
has an entry in ``VULKAN_TOLERANCES``, and a scene Vulkan draws short of the
feature it shows has one in ``VULKAN_WAIVERS`` and no Vulkan baseline. The baselines come from the
``tests/reference_images`` submodule or from ``OPENGLCONTEXT_GLTF_BASELINE``,
whose ``vulkan`` folder holds Vulkan's. The Parthenon views need the Parthenon
model, found beside the checkout or named by ``OPENGLCONTEXT_PARTHENON``; the
command reports them as failed to draw without it and the suite skips them. A
zone that captures its probe, as the Parthenon's rooms do, reads the frame's
shadow maps in its capture, so a room shut from the sun is dark on Vulkan as it
is on GL.

A capture draws the prefiltered environment probe and refracting transmission
on every device. On lavapipe, ``auto`` would choose the analytic sky and blended
glass, as it does on llvmpipe.

Limits
------

* No window on macOS.
* One graphics and compute queue.

The ray tracing shaders are in ``OpenGLContext/shaders/vulkan``, each with its
compiled ``.spv``; ``python -m OpenGLContext.backends.vulkan.shaders``
recompiles them.
