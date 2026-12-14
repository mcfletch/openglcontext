OpenGLContext Documentation
===========================

.. rst-class:: introduction

This page covers installing :doc:`OpenGLContext <index>`, the commands it
installs, and every page of its documentation with a line on what each one
covers. For PyOpenGL itself and links to the OpenGL reference, see the
`PyOpenGL documentation <https://mcfletch.github.io/pyopengl/>`__.

.. gallery:: conformance

.. rst-class:: technical

These are Khronos glTF sample models drawn by the PBR pass. The
:doc:`regression suite <testing>` compares each render against a stored
baseline. :doc:`Loading glTF <gltf>` lists the parts of the format the loader
supports, and :doc:`physically based rendering <pbr>` describes the material
model the samples use. `ATTRIBUTION.md
<https://github.com/mcfletch/openglcontext/blob/main/docs/images/ATTRIBUTION.md>`__
credits every model.

.. _installation:

Installation
------------

OpenGLContext needs Python 3.10 or newer. Install it from PyPI:

.. code-block:: bash

   pip install OpenGLContext

This installs the core dependencies: NumPy, PyOpenGL, Pillow, PyVRML97,
TTFQuery, SimpleParse, PyDispatcher, pygltflib, opengl_extrusions, omi_audio
and pyjoltphysics, the Jolt Physics engine the physics service steps its
world with.

Optional extras add the packages for particular features:

``OpenGLContext[glfw]``
   The GLFW backend, recommended for core-profile and PBR rendering.
``OpenGLContext[pygame]``
   The Pygame backend, through ``pygame-ce``.
``OpenGLContext[draco]``
   Draco-compressed glTF geometry, through DracoPy. The :doc:`glTF loader
   <gltf>` itself is part of the core install, so :doc:`oglc-view <viewer>`
   reads ``.gltf`` and ``.glb`` files without any extra.
``OpenGLContext[exr]``
   OpenEXR ``.exr`` panoramas as the :ref:`environment <environment-lighting>`,
   through the OpenEXR project's own bindings (BSD-3-Clause). Radiance ``.hdr``
   panoramas need no extra.
``OpenGLContext[audio]``
   The playback backend that sends sound to a sound card. :doc:`Audio <audio>`
   is part of the core install and mixes without it, but plays nothing.
``OpenGLContext[video]``
   :doc:`Recording what the engine draws <recording>` to an MP4 file in H.264, HEVC, VP9
   or AV1, using the video encoder in the graphics driver.
``OpenGLContext[basisu]``
   Basis Universal textures, through ``opengl_basisu``: glTF's
   :ref:`KHR_texture_basisu <gltf-basisu>`, and KTX 2 or ``.basis`` files named
   by X3D's texture nodes, uploaded in the block formats the GPU samples.
``OpenGLContext[webgpu]``
   WebGPU as a :doc:`graphics API <rendering-apis>` (``api='webgpu'``,
   ``--api webgpu``), through wgpu-py, with ``rendercanvas`` and GLFW for the
   window it presents into. Needs Python 3.11 or newer.
``OpenGLContext[all]``
   GLFW, Pygame, Draco, OpenEXR, audio playback and WebGPU together.

The wxPython window system needs ``wxPython`` installed separately. The Tk
window system needs Tcl/Tk, which some Linux distributions package apart from
Python (``apt install python3-tk``). The Qt window system is the separate
``OpenGLContext-qt`` distribution. :ref:`Which window systems are supported
<backends>` has the details for each.

Using ``uv``
~~~~~~~~~~~~

`uv <https://docs.astral.sh/uv/>`__ resolves and installs the whole dependency
set from PyPI. In a checkout:

.. code-block:: bash

   uv venv
   uv pip install -e ".[glfw,gltf]"

To run a command without managing a virtual environment yourself:

.. code-block:: bash

   uv run --with "OpenGLContext[glfw,gltf]" oglc-view model.glb

.. _commands-list:

Console commands
~~~~~~~~~~~~~~~~

Installing the package puts these commands on your path:

``oglc-view``
   Opens a glTF, VRML97, OBJ or 3D Tiles scene and lets you walk around it. It
   works out the format from the source. See :doc:`The viewer <viewer>`.
``oglc-terrain``
   Generates a streamed terrain world and lets you walk it: hills, a river
   canyon, a lake and snow-capped mountains, with gravity, collision with the
   ground, distance-LOD conifers and a translucent water surface. ``--dem``
   takes a real heightmap, and it also opens an existing 3D Tiles tileset. See
   :doc:`Streamed 3D Tiles <tiles3d>`.
``oglc-gltf-demo``
   Shows a gallery of the Khronos glTF sample models, each with its own
   picture, and opens the one you choose in the viewer. See :ref:`Sample
   Gallery <gallery>`.
``oglc-gltf-regression``
   Renders every glTF demo and compares it with a verified baseline, to check
   that a rendering change affected only what it was meant to. It prints a
   verdict for each view and exits 1 if one regressed. ``--api vulkan`` draws the
   demos on Vulkan. See :ref:`Reference images <reference-images>`.
``oglc-x3d-regression``
   Renders Web3D's X3D example archives and compares each with a blessed
   baseline, showing X_ITE's render of the document, or Web3D's, beside ours.
   See :doc:`Loading X3D <x3d>`.
``oglc-ui-demo``
   Demonstrates the overlay UI: the settings screen, the key-binding editor,
   the console and a skin. See :doc:`The overlay UI <overlayui>`.
``oglc-lighting-lab``
   The hall with a polished floor and metal spheres, with keys for temporal anti-aliasing, ambient occlusion
   and screen-space reflections. See :doc:`Temporal rendering <lighting-pipeline>`.
``oglc-showcase``
   The Vulkan renderer's showcase: a petrol station at dusk with a sloped neon canopy, a lattice mast carrying a giant tyre and a
   neon arrow, a tyre shop, street lamps, cars, people, palms and a skyline in haze, with every feature on. See :ref:`the
   scene <showcase-scene>`.
``oglc-bridge``
   A street and a canal in full sun under a highway on piers, drawn with traced global illumination: the underside of the
   deck and the ground beneath it are lit by what the sun lights beside them. See :ref:`the bridge scene <showcase-bridge>`.
``oglc-garden``
   A park in the afternoon with palms, broad-leaved trees, flowering borders and a pond, drawn with traced shadows through the leaves, traced bounce light
   and trees that sway in the wind: leaves are alpha tested by every ray and glow with the sun behind them. See :ref:`the garden scene <showcase-garden>`.
``oglc-forecourt``
   A petrol forecourt at dusk lit by a neon strip, a sign and 120 coloured bulbs, with emissive lights
   and traced shadows on ``api='vulkan'``. See :ref:`the forecourt <vulkan-forecourt>`.
``oglc-fog-demo``
   A hall at dusk with sunlight shafts through its windows, spots over the dais and a haze of its own, drawn with volumetric
   fog on Vulkan. See :ref:`Volumetric fog <vulkan-volumetric-fog>`.
``oglc-weather-demo``
   A street and a petrol forecourt at dusk with neon, lamps and lit windows, that goes from dry to wet to a storm with
   keys ``1`` to ``4``. See :doc:`Weather <weather>`.
``oglc-water-demo``
   A canal at dusk on ``api='vulkan'``: a bridge, lamps, lit windows and a moored boat reflected in water that is shaded by
   ray query, with keys for the water, the traced reflections and shadows. See :ref:`water-demo-traced`.
``oglc-gi-demo``
   A narrow alley at night lit only by neon strips, signs and windows, whose white walls take their colours through
   traced global illumination, with keys for it, reflections and bloom. See :ref:`gi-demo`.
``oglc-raytrace``
   Metals and a cylinder on a floor, or a model file, ray traced on Vulkan into
   a picture. See :ref:`Vulkan ray tracing <vulkan-ray-tracing>`.
``oglc-mirrors``
   A hall of mirrors: a polished marble floor, a large wall mirror, a corridor
   of small mirrors, a pool and a window that shows only its reflection, with
   keys to switch reflections and change their budget. ``--movie-url`` adds a
   screen playing a movie. See :doc:`Reflections <reflections>`.
``oglc-audio-demo``
   Demonstrates sound: collisions, events, fading areas and a pitch that
   follows the simulation. See :ref:`Sound <audio-demos>`.
``oglc-physics-events``
   Demonstrates physics events: crates that thud at any frame rate, two panes
   of glass broken after and before the solve, a hitscan gun and a pressure
   plate that opens a door. See :ref:`Events <physics-events>`.
``oglc-ragdoll``
   A walking figure with a ragdoll for a skeleton: struck, it staggers and
   recovers; knocked down, it falls limp; then it gets up and walks on. See
   :ref:`Ragdolls <physics-ragdolls>`.
``oglc-cloth``
   A banner in a gusting wind, a cloth draped over a stone ball and a sheet
   pinned to a beam that a thrown ball strikes. See
   :ref:`Soft bodies and cloth <physics-softbodies>`.
``oglc-zones``
   Two rooms off a courtyard, each a zone: one shaded and lit by its own warm
   lamp, one lit by a probe captured inside it and a cool lamp, and a statue
   shown only from inside its room, with keys to take the zones away. See
   :ref:`The zones demo <zones-demo>`.

``oglc-x3d``
   A gallery read from an X3D 4 document: metal, marble, brick and sandstone
   surfaces, a lamp that lights only its alcove, shadows, X3D's triangle sets
   and an Inlined glTF model, with keys to switch the lamp, hide a node and
   write the scene back out as X3D. See :doc:`Loading X3D <x3d>`.
``oglc-x3d-nurbs``
   X3D's NURBS nodes read from a document: a marble shell with a trimmed
   window, a swung gold vase, a swept brass rail, a bead riding a brick
   banner and a dart flying along a curve, with a key to change the
   ``NurbsSet``'s tessellation scale. See :doc:`NURBS <nurbs>`.
``oglc-deformer``
   ``CoordinateDeformer`` read from an X3D document: a marble NURBS column
   bent, twisted and swollen by an animated lattice, and a brass NURBS
   capsule carried through a lattice with a narrow neck, with a key to hide
   the lattices. See :doc:`NURBS <nurbs>`.
``oglc-x3d-rigidbody``
   X3D's RigidBodyPhysics nodes read from a document: brick crates falling
   into a heap, a marble ball bounced by a sensor's contacts, a brass door
   against its stop, a steel chain, a driven wheel, a cardan shaft, a piston
   and a dumbbell. The p key pauses it and r starts it again. See
   :ref:`x3d-rigid-bodies`.
``oglc-x3d-shaders``
   An X3D document whose shapes are drawn by their own GLSL: a toon-shaded
   sphere, a GLSL 1.20 marble column, a geometry stage, a packaged shader, a
   vertex-attribute heat bar and a rippling pool. See :ref:`x3d-shaders`.
``oglc-x3d-particles``
   X3D's particle systems read from a document: a brazier, a fountain, a
   firework, snow in gusting wind, a sphere shedding sparks and gold beads
   bouncing in a glass case, one for each emitter and physics model, with
   keys to set the firework off and switch the wind. See :ref:`X3D particle
   systems <x3d-particles>`.
``oglc-x3d-splats``
   X3D's ``GaussianSplats`` read from a document: a brass vase of splats
   whose spherical harmonics carry its sheen, and a hedge read from a
   ``KHR_gaussian_splatting`` glTF, on a marble terrace, with keys to take
   the higher harmonics away, switch their shadows and write the vase as
   glTF. See :ref:`x3d-gaussian-splats`.
``oglc-x3d-materials``
   X_ITE's nodes read from a document: spheres of PhysicalMaterial with
   material extension nodes (clearcoat, sheen, iridescence, glass,
   anisotropy, a wax candle with volume scatter) and a
   SpecularGlossinessMaterial, instanced pillars, a retroreflective sign,
   blend and depth modes, a banner fogged by its FogCoordinate and a crate
   wearing an ImageTextureAtlas, with keys to switch the retroreflection,
   the scatter and the fog depths. See :ref:`x3d-xite`.
``oglc-x3d-volume``
   X3D's VolumeRendering component read from a document: three CT scans of
   an ammonite, generated, on marble plinths: one through a transfer
   function, one by segment with its shell lit and its septa tone-mapped,
   one as isosurfaces, with keys to give the first each of the ten render
   styles. See :ref:`x3d-volume-rendering`.
``oglc-x3d-sound``
   X3D's Sound component read from a document and heard: a bronze bell on a
   ``Sound``, a copper pipe circling on a ``SpatialSound`` with Doppler, its
   oscillator shaped and filtered, and a steel drum through an
   ``AudioDestination`` with an echo, a room, a compressor and an analyser
   raising a meter, with keys to pause the bell, shape and filter the pipe,
   swap the chimes between the ears and move the listener. See :ref:`X3D
   sound <x3d-sound>`.
``oglc-x3d-sound-stress``
   What a scene's sound costs: a document of 128 sounding stations using
   every node and mode of the Sound component, played through a silent
   device, and the time each frame and each audio block took. See
   :ref:`audio-stress`.
``oglc-x3d-layering``
   X3D's Layering and Layout nodes read from a document: a courtyard in
   layer 0, a plan view of it in an inset viewport through its own
   viewpoint, a brass frame, and a wooden panel placed in pixels with text
   in a ``ScreenFontStyle`` and a button that shows and hides the inset.
   See :ref:`x3d-layers`.
``oglc-x3d-movie``
   X3D's ``MovieTexture`` read from a document and decoded on the GPU: one
   film, drawn by the engine and recorded with the hardware encoder, on three
   screens in a brick and plaster room, looped, reversed, and once from a
   key inside a ``MultiTexture``. An MP4 file named on the command line is
   played in the film's place. See :ref:`x3d-movies`.
``oglc-lod``
   A marble hall of metal orbs on plinths, each a chain of four levels of
   detail: one row built in code, one written to glTF with ``MSFT_lod`` and
   read back, and columns between them chosen by distance, with keys to tint
   each level and to switch hysteresis off. See :ref:`The levels-of-detail
   demo <lod-hall>`.
``oglc-cover``
   A meadow of grass, ferns and flowers over low hills, with a well cut into
   the ground, with keys to close the well and to thin the cover. See
   :ref:`The ground cover demo <cover-demo>`.
``oglc-character-sheet``
   Draws every clip a rigged character plays as one picture, with a row per
   view and a column per moment of the cycle, plus an overview sheet and an
   ``index.html`` for the set. Use it to spot a foot through the floor or an
   arm through the body without scrubbing through each clip. It renders
   through the ordinary PBR pass. See :doc:`Rigged characters <characters>`.
``oglc-gait``
   Measures how fast each locomotion clip of a rigged character carries it, the
   length of its cycle and the times its feet land, and prints a ``ClipMap`` to
   paste. See :ref:`Measuring a stride <characters-gait-measure>`.
``oglc-test``
   Runs a context's automated tests. The visual-regression suite runs through
   it.
``oglc-deb``
   Builds a Debian package for an application built on the engine. The package
   holds the application and the Python that runs it under ``/opt``, and needs
   nothing else installed. See :doc:`Packaging an application <packaging>`.
``oglc-lorentz``
   Draws a Lorentz attractor as a line set of ten thousand points, as a small
   example of animated line geometry.

.. rst-class:: technical

``oglc-vrml`` is a deprecated alias for ``oglc-view``. Use ``oglc-view``
in new scripts.

The documentation pages
-----------------------

The pages are grouped as in the site's navigation. If you are new to OpenGL,
start with the tutorials; the NeHe translations among them teach OpenGL
directly. To understand how a frame is drawn, read :doc:`Core-Profile
Rendering <renderpasses>` and then the other Rendering pages.

Getting started
~~~~~~~~~~~~~~~

- :doc:`The viewer <viewer>` -- ``oglc-view``: one command that opens a glTF
  model, a VRML97 world, an OBJ file or a streamed 3D Tiles dataset. Covers its
  sample library, screens and controls, :ref:`embedding it <viewer-embedding>`
  as a component, and :ref:`adding a format <adapters>`.

- :doc:`Tutorials <tutorials/index>` -- code walkthroughs, each built from a
  runnable script in ``tests/tutorials/``, one directory per path:

  - Using the Engine: loading a glTF, VRML97 or OBJ model, animating it, clips,
    a crowd, and an NPC on a navigation mesh

  - Physics: a ball down a flight of stairs that changes colour, takes a
    shape, a material and a sound, a gravity zone, joints, triggers, and
    responding to a collision

  - Characters on Land: a rigged character that runs across a landscape, jumps
    and lands with a sound, and steps differently on grass and on stone

  - Interface and Tools: panels, the HUD, a settings page, a console, choosing
    a level, picking and dragging, and the editor's tool modes

  - Building a World: water, roads, particles, audio, baking and recording

  - Swept Geometry and Tessellation

  - Introduction to Shaders and the NeHe translations, for writing OpenGL
    directly

  - Low-Level and Legacy OpenGL: the fixed-function drawing calls, pixel
    transfers, state queries, GLU tessellation, extensions, and text through
    GLUT, pygame, WGL and wxPython

- :doc:`Structural Overview <structure>` -- the packages the engine is built
  on and the packages inside it, each with the page that describes it.

- :doc:`Window Systems <backends>` -- the six GUI toolkits and the two
  windowless window systems, choosing one in the context definition, what
  each runs on, the window-level methods every one provides, filling the
  screen, writing a window system, and what happens when a context is
  destroyed.

Rendering
~~~~~~~~~

- :doc:`Flat Rendering <flat>` -- the "flat" render pass that draws the
  scenegraph in both profiles.

- :doc:`Core-Profile Rendering <renderpasses>` -- the shader-based
  core-profile pass, its shader programs, the fixed attribute locations, and a
  Shape that brings its own shader.

- :doc:`Physically Based Rendering <pbr>` -- the metallic/roughness pass, its
  materials and image-based lighting.

- :doc:`Procedural Surfaces <surfaces>` -- marble, tiles, brick, plaster, stone
  and brushed metals as maps made with NumPy; the geometry that wears them at
  their real size; making a surface of your own and writing it to files.

- :doc:`Facades and Rooms <facades>` -- the faces of buildings as geometry: walls round window openings with reveals, sills and frames, a
  lit room behind every lit window from an atlas of rooms, balconies, fire escapes and roofs with plant, built less finely the further they are.

- :doc:`PBR Uber-Shader <ubershader>` -- a line-by-line walkthrough of the PBR
  fragment shader: its textures, uniforms and lobes.

- :doc:`GLSL in OpenGLContext <glslversions>` -- the inputs and uniforms the
  engine gives a shader, and how to convert a shader between GLSL 1.20 and
  GLSL 330.

- :doc:`Shadows <shadows>` -- dynamic shadow mapping, shared by the core
  lighting and PBR passes.

- :doc:`Reflections <reflections>` -- mirrors, polished floors and water that
  reflect the scene: marking a surface in code, in Blender or in a glTF, how
  the reflections are drawn as views of their own, the budget they are drawn
  within, and the ``oglc-mirrors`` demo.

- :doc:`Temporal rendering <lighting-pipeline>` -- temporal anti-aliasing, its
  options and limits.

- :doc:`Lightmaps <lightmaps>` -- light baked into static surfaces: the
  ``Lightmap`` node, the directional form that keeps a normal map responding
  to baked light, where a lightmap sits among the other indirect light, X3D and
  glTF.

- :doc:`Instanced Geometry <instancing>` -- drawing many copies of one shape in
  a single draw call: grouping, per-instance data, picking, caching and cluster
  culling.

- :doc:`Levels of detail <lod>` -- drawing a model at a detail level chosen by
  its size on screen, drawing copies at one level in a single draw, authoring a
  chain of levels in Blender, and the bust-gallery demo.

- :doc:`Several views on one window <multiview>` -- one scene seen through
  several cameras, each in its own rectangle: split and quad layouts, per-view
  backgrounds and wireframe, picking in the view that was clicked, and the
  work the views share (one scene traversal, one level-of-detail choice, one
  set of shadow maps).

- :doc:`Particle Systems <particles>` -- fire, smoke, sparks, explosions and
  trails as camera-facing quads in one instanced draw: the emitter node and its
  fields, six presets, bursts, and how the NumPy particle pool, the update step
  and the renderer work.

- :doc:`Core vs. Compatibility Contexts <profiles>` -- the two OpenGL
  profiles, which one a program gets, declaring the one it needs, and what
  each pass does differently.

- :doc:`Choosing a Graphics API <rendering-apis>` - desktop OpenGL, OpenGL ES
  and WebGPU: when to choose which, installing the ``webgpu`` extra, selecting
  the API with ``OPENGLCONTEXT_API``, ``ContextDefinition(api=)`` or ``--api``,
  what each API draws, measured frame times and the platforms it has been run on.

- :doc:`Vulkan <vulkan>` - ``api='vulkan'``: requirements, what the raster pass
  and the ray tracer draw, measured frame times, ``oglc-raytrace``, and the
  Vulkan device and ray tracer used directly.

- :doc:`Rendering guide <guide/index>` - how the Vulkan device pass draws a frame: a chapter for each family of passes (geometry and
  visibility, lighting and shadows, reflections and occlusion, global illumination, fog and water, the ray scene, temporal upscaling,
  post-processing, animation on the GPU), with the pass list as a diagram, the targets each pass writes as figures, what each costs, the
  alternatives, and guides to adding a pass and debugging a frame.

- :doc:`Showcase assets <showcase>` - the library of cars, vegetation, people, street furniture and signs
  the Vulkan showcase scene is built from, their lights, materials and contact sheets.

- :doc:`Rendering APIs <renderapi>` - the engineering reference: the ``api`` field (desktop OpenGL,
  OpenGL ES 3 and WebGPU), the render package and the backends, the device
  description every pass asks what a driver can do, the shader dialect that
  rewrites GLSL 330 core for ES, the calls that desktop GL and ES spell
  differently, and testing on each API.

- :doc:`Adding a Graphics API <adding-a-graphics-api>` - what a graphics API
  package contains: the backend object and its members, call-driven and
  device-driven APIs, registration by entry point or in code, the window system,
  capability reporting, shader text, threading and lifetime rules, the
  conformance suite, per-frame cost, and a worked example the test suite runs.

Geometry and text
~~~~~~~~~~~~~~~~~

- :doc:`Swept Geometry <extrusions>` -- lathes, spirals, screws, tubes and
  VRML97's ``Extrusion``, generated as vertex arrays and drawn in a core
  profile: join styles and miter limits, spline paths sampled to a curvature
  tolerance, rotation-minimizing frames and closed loops.

- :doc:`Tessellation <tessellation>` -- the constrained Delaunay tessellator:
  winding rules, refinement by minimum angle or maximum area, and how it treats
  an outline that crosses itself, has holes, or touches itself at a
  T-junction.

- :doc:`NURBS Surfaces & Curves <nurbs>` -- surfaces, trimmed surfaces and
  curves from control nets and knot vectors, evaluated to indexed triangle
  meshes without GL: rational weights, per-control-point colour, trimming
  loops, and coarser tessellation for a surface far from the camera.

- :doc:`Rendering Text <text>` -- the Text and FontStyle nodes, the font
  providers, and extruded solid text.

- :doc:`Rigged characters <characters>` -- mapping joints to bones, playing
  several clips at once, attaching a weapon to a hand, and
  ``oglc-character-sheet`` for viewing every clip at once, and the clips
  a character plays chosen from its speed and state.

Worlds and content
~~~~~~~~~~~~~~~~~~

- :doc:`Loading Content <loading>` -- loading X3D, VRML97, glTF, OBJ, STL,
  PLY, OFF and 3D Tiles from your own code, what each call returns, and waiting for the textures
  and inlined files a scene names.

- :doc:`Loading glTF <gltf>` -- the glTF 2.0 loader: what it supports, calling
  it from your own code, :ref:`driving a model by its authored names <names>`,
  and :ref:`loading a package's own art <assets>`.

- :doc:`Loading X3D <x3d>` -- X3D 3.0 to 4.1 in its XML, ClassicVRML and
  JSON encodings: the nodes the engine draws, and what is kept and not drawn.

- :doc:`Loading VRML97 <vrml97>` -- the VRML97 loader, which covers part of
  the specification, and the nodes it creates.

- :doc:`Streamed 3D Tiles <tiles3d>` -- a world too large to load at
  once, stored as an octree of glTF tiles: screen-space-error LOD,
  frustum-culled paging within a memory budget, per-tile walkable colliders,
  procedural and DEM heightmaps, caves and overhangs, the ``oglc-terrain``
  viewer, and what a third-party ``tileset.json`` is allowed to reference.
  Support is :ref:`experimental <tiles3d>`.

- :doc:`Terrain & Landscapes <terrain>` -- choosing between a height field and
  streamed tiles, and the :ref:`height field <terrain-heightfield>`: one
  splat-textured mesh, the control map that places each ground material,
  chunked colliders for vehicles, and the mix-in for walking on it.

- :doc:`Vegetation <vegetation>` -- a quarter of a million trees stored as a
  table and drawn as an instanced set chosen for the current view, ground cover
  scattered on a world-anchored grid instead of stored, canopy shade on
  everything under the trees, and how a plant meets the ground.

- :doc:`Zones <zones>` -- regions of space whose settings hold inside them:
  a room lit by an environment captured inside it, lamps that light only
  their room, ambience and reverb heard only in a place, nodes and mirrors
  shown only from inside, and gravity volumes, from code, from glTF's
  ``OGLC_zone`` and in a streamed world.

- :doc:`Zone Internals <zones-internals>` -- how zones are placed, layered
  by priority, weighted per fragment, captured into probe layers, and handed
  to the audio and physics engines.

- :doc:`Light-probe Grids <probegrid>` -- a box of probes holding spherical-harmonic
  irradiance and visibility records that lights what moves: the node in X3D
  and glTF, how a surface blends the probes around it, baking a grid from the
  scene, keeping probes fresh as frames are drawn, the data files and the
  capture size of a zone's probe.

- :doc:`Weather <weather>` -- the ``Weather`` node: wet surfaces with a darker, saturated colour, a lower roughness and a film of
  water that takes the surface's own roughness, puddles in a world-space mask that mirror and ring in the rain, rain streaks lit by the
  scene's lights, an overcast sky that follows the node, the option, the traced reflections of wet surfaces, the limits and the cost.

- :doc:`Water <water>` -- lakes, rivers and choppy weather from one wave field
  computed from world position and time and applied in the vertex shader,
  glints as a river's level of detail, and the view from underwater, where the
  view closes in and sound is muffled.

- :doc:`Roads <roads>` -- a centreline and a cross-section swept into a
  drivable surface with a wet/dry tarmac material, and how a baked road passes
  its centreline to the game that streams it.

- :doc:`Baking a World <baking>` -- writing glTF from the scenegraph, and
  turning an authored world of terrain, scattered vegetation and placed meshes
  into a streamable 3D Tiles octree.

- :doc:`A city from OpenStreetMap <osmcity>` -- building footprints extruded
  into a 3D Tiles dataset: the vector tiles the generator reads, laying out the
  output so its URIs resolve, adding ground, and walking the result.

- :doc:`Content Packs <contentpacks>` -- data an application downloads instead
  of shipping: the registry of levels, worlds and art, consent and progress for
  a download that does not block the frame loop, digests, the base pack a first
  run needs, thumbnails for third-party content before it is downloaded, and
  ``OPENGLCONTEXT_CONTENT`` for packaged, offline or CI runs.

- :doc:`Cached generated data <diskcache>` -- what a function generated, kept
  in the user's cache directory: keys made from the arguments and the source
  of the generator, procedural surfaces as recipes, the sky, and the Vulkan
  pipeline cache.

- :doc:`Loading content you did not write <untrusted>` -- what a model, world
  or texture from another source is allowed to reach: the containment every
  loader resolves references through, what each loader confines, and what is
  left to the application.

The application around it
~~~~~~~~~~~~~~~~~~~~~~~~~

- :doc:`Movement Modes & Navigation <navigation>` -- walking, flying,
  swimming and mouse-look as declared nodes: sampled input, key bindings a
  settings screen can change, modes the world imposes, and pointer capture,
  a camera that follows a target and keeps out of walls, and running along a
  course.

- :doc:`Navigation Mesh <navmesh>` -- the walkable area of a level, generated
  from the collision mesh at load time: walkable cells by slope, an A\*
  search for a corridor across them, and the route pulled taut through the
  portals.

- :doc:`Physics & Collision <physics>` -- rigid-body physics on the OMI glTF
  model, hosted by every context as ``context.physics``: bodies added with one
  call, :ref:`events <physics-events>` and which thread runs their handlers,
  scenery and glTF bodies, shapes, materials, gravity zones, triggers, joints,
  queries, characters that walk and run over land, colliders that stream in
  and out, a motion debug overlay, and :ref:`walking <walking>` in every
  interactive context. ``oglc-physics-events`` shows the events.

- :doc:`The Physics World Thread <physicsthread>` -- how Jolt steps on its own
  thread: commands applied at the next tick, snapshots read without copying,
  free-running and lockstep worlds, handlers and world-thread callbacks,
  queries under the world lock, determinism and replay, free-threaded builds.

- :doc:`Sound <audio>` -- sound placed in the scene on glTF's
  ``KHR_audio_emitter`` model: file formats, sound in glTF files, and how to
  play a sound on a collision, on an event and for an area; volume, muffling
  and running with no sound device. ``oglc-audio-demo`` shows each of them.

- :doc:`Audio Engine Internals <audio-internals>` -- how ``omi_audio`` and
  OpenGLContext's audio nodes work: the threads, the gain curves, the mixer
  and voice stealing, the clip cache and codec selection, and testing sound
  without a device.

- :doc:`Overlay UI <overlayui>` -- panels drawn over the frame and driven by
  the pointer: a settings screen generated from the ``ContextDefinition``
  fields, key rebinding, dialogs, a scrolling licence notice, a console,
  nine-slice skinning, scaling with the window up to 4K, and the
  ``oglc-ui-demo`` command.

- :doc:`HUD & Developer Overlay <hud>` -- screen elements drawn over the world
  that take no input: a reticule, meters coloured by thresholds, an
  icon-and-number readout and a fading message queue. Also the developer
  overlay, which shows the frame rate and whatever the registered providers
  report.

- :doc:`Event Model <eventmodel>` -- how changes propagate through the VRML97
  scenegraph.

- :doc:`Building an Editor <editing>` -- tool modes that receive the pointer
  before the camera does, finding the point in the world under the cursor,
  dragging against a plane, a tri-axis handle that constrains a drag to one
  axis, and an orthographic plan view to draw on.

- :doc:`Embedding a view <embedding>` -- the engine as one widget in a Tk, Qt
  or wx application: the call that puts the view in the layout, which loop
  drives the frames, the scenegraph shown as a tree, following a scene that a
  worker thread changes, and a sample program for each toolkit.

Shipping it
~~~~~~~~~~~

- :doc:`Testing What You Draw <testing>` -- a hidden GL context in the test
  process, the pytest fixtures that provide one, running the suite with no
  window, running a whole application in a child process, and comparing the
  pixels it produced.

- :doc:`Static Checks <checks>` -- the ``oglc-check`` command and pytest
  plugin from openglcontext-checks: configuring the OGC rules for an
  application, suppressing a finding with its reason, and the engine API each
  rule points to.

- :doc:`Session Telemetry <telemetry>` -- recording a session to one file
  (every input, every frame time, every exception with its traceback, and the
  application's own marks) and then reading it back with ``python -m
  OpenGLContext.telemetry`` or replaying it to reproduce a failure.

- :doc:`Capturing the Render <capturing>` -- the screenshot key, writing one
  settled frame to a PNG from the viewer or your own code, and recording
  video with pyopengl-video.

- :doc:`Recording Video <recording>` -- writing a context's frames to an MP4
  file in any of four codecs, from the framebuffer to the GPU's video encoder, on a clock that
  counts frames.

- :doc:`Packaging an Application <packaging>` -- giving someone a game with no
  Python to install: freezing a bundle with PyInstaller, using the hooks the
  engine ships, and building a Debian package that carries its own interpreter
  under ``/opt`` with ``oglc-deb``.

- :doc:`Rendering Offscreen <offscreen>` -- a GL context with no window and no
  display server: an EGL device on Linux and a pbuffer on Windows, choosing a
  device, driving a scene with synthetic events, and the alternatives where
  neither is available.

Built with it
~~~~~~~~~~~~~

- :doc:`GLinting Steel <glisteel>` -- a racing game on a streamed world: which
  engine feature each part of it uses, the game code on top, and how its
  screenshots are made reproducible.

- :doc:`The GLinting Steel track editor <glisteel-editor>` -- drawing a circuit
  on a landscape and baking a world to drive: a route planned before it becomes
  a road, sculpting the ground under the road, reading relief from a map, and
  the contents of a project.

Reference
~~~~~~~~~

- :doc:`Environment Variables <environment>` -- every variable that changes
  what a frame looks like or how it is produced, in tables giving the accepted
  values, the default, and the page that describes the feature. Also how
  invalid values are handled, and how to build a clean environment for a
  reproducible render.

- :doc:`OGLC_hook <extensions/OGLC_hook>` -- the specification of the glTF
  tag that names what a material or an object is (water, a mirror, cloth,
  fire, smoke, sparks), with every kind's parameters and its JSON schema.

- :doc:`OGLC_materials_lightmap <extensions/OGLC_materials_lightmap>` -- the
  specification of the glTF material extension that carries a ``Lightmap``.

- :doc:`OGLC_zone <extensions/OGLC_zone>` -- the specification of the glTF
  extension that marks a region and the extensions that apply inside it, for
  glTF 2.0 with ``KHR_implicit_shapes`` and glTF 2.1, with its JSON schema
  and examples.

- :doc:`Type Declarations <typing>` -- the ``py.typed`` marker that lets a
  type checker check a project's calls into the engine, the generated stub
  that declares the node namespace, regenerating it after adding a node, and
  what remains ``Any``.

- :doc:`Using NumPy Arrays <numeric_arrays>` -- array maths in OpenGLContext
  and PyOpenGL: creating arrays, the dtype for each GL type, slicing, the
  vector utilities, and passing an array to OpenGL as geometry.

- :doc:`API reference <api/index>` -- a generated page per module, for
  :py:mod:`OpenGLContext <OpenGLContext>`, :py:mod:`OpenGLContext_qt
  <OpenGLContext_qt>` (the Qt 6 backend, packaged separately so that Qt is not
  a dependency of the engine), :py:mod:`PyVRML97 <vrml>`, :py:mod:`TTFQuery
  <ttfquery>` and :py:mod:`PyOpenGL <OpenGL>`.

.. _sample-code:

Sample code
-----------

`OpenGLContext <https://github.com/mcfletch/openglcontext>`__ exists partly
as a platform for testing PyOpenGL and for sample code, so the source tree
holds many examples. These show particular techniques:

- Shader-based drawing

  - `Instanced rendering sample
    <https://github.com/mcfletch/openglcontext/blob/main/tests/tutorials/shaders/shader_instanced.py>`__

  - `Shader-based geometry scenegraph nodes
    <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/shaders.py>`__

- Polygon tessellation of faces and glyph outlines (see :doc:`Tessellation <tessellation>`)

  - `Tessellator
    <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/polygontessellator.py>`__

  - `Usage sample
    <https://github.com/mcfletch/openglcontext/blob/main/tests/tutorials/legacy/glu_tess.py>`__

- `Sorting transparent polygons by depth
  <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/polygonsort.py>`__

- `Multi-texturing
  <https://github.com/mcfletch/openglcontext/blob/main/tests/tutorials/nehe/nehe6_multi.py>`__

- `Saving buffers to disk
  <https://github.com/mcfletch/openglcontext/blob/main/tests/saveimage.py>`__
  (screen capture)

- `Select render mode
  <https://github.com/mcfletch/openglcontext/blob/main/tests/selectrendermode.py>`__
  (mouse interaction)

- `Particle systems
  <https://github.com/mcfletch/openglcontext/blob/main/tests/tutorials/scenegraph/particles_simple.py>`__

- `Display lists
  <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/displaylist.py>`__
  (compatibility profile)

- Geometry

  - `Box
    <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/box.py>`__

  - `Sphere, cone and cylinder
    <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/quadrics.py>`__

  - :doc:`NURBS <nurbs>` surfaces and curves, with trimming

    - `Scenegraph node
      <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/nurbs.py>`__

    - `Usage sample
      <https://github.com/mcfletch/openglcontext/blob/main/tests/tutorials/scenegraph/molehill.py>`__

  - Array-based geometry

    - `ArrayGeometry
      <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/arraygeometry.py>`__

    - `IndexedFaceSet
      <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/indexedfaceset.py>`__

    - `IndexedPolygons
      <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/indexedpolygons.py>`__

    - `IndexedLineSet
      <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/indexedlineset.py>`__

    - `PointSet
      <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/pointset.py>`__,
      including point sprites

  - `Teapot
    <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/teapot.py>`__

  - `Gear
    <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/gear.py>`__

  - :doc:`Swept geometry <extrusions>`: lathes, spirals, screws, tubes and
    VRML97's ``Extrusion``, generated as vertex arrays

- Text

  - `Solid 3D fonts
    <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/text/toolsfont.py>`__,
    with outlines read through TTFQuery

  - `Pygame bitmap fonts
    <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/text/pygamefont.py>`__

- Scene setup

  - `SphereBackground
    <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/spherebackground.py>`__:
    spherical gradient backgrounds

  - `CubeBackground
    <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/cubebackground.py>`__:
    a skybox

  - `Lights
    <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/light.py>`__

- Materials

  - `Material
    <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/material.py>`__

  - `Appearance
    <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/appearance.py>`__

  - `Textures
    <https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/texture.py>`__,
    loaded with Pillow
