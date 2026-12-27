OpenGLContext
=============

A 3D engine for Python, on PyOpenGL.

.. _showcase:

.. gallery:: showcase

.. rst-class:: technical

These are engine captures from various projects. `manifest.toml
<https://github.com/mcfletch/openglcontext/blob/main/docs/images/manifest.toml>`__
holds the recipe for each one, and ``tools/doc_images.py`` renders them again.
`ATTRIBUTION.md
<https://github.com/mcfletch/openglcontext/blob/main/docs/images/ATTRIBUTION.md>`__
credits the models and textures they show.

.. _introduction:

Introduction
------------

.. rst-class:: introduction

OpenGLContext is a 3D engine written in Python on top of `PyOpenGL
<https://github.com/mcfletch/pyopengl>`__. It opens a window through one of
several GUI toolkits and loads glTF 2.0, VRML97, OBJ and 3D Tiles content into
a scenegraph. It draws that scenegraph with a physically based renderer on the
OpenGL 3.3 core profile. Physics, spatial audio, an overlay UI and movement
modes are part of the engine, so an application supplies its world and its
game logic.

The :doc:`tutorials <tutorials/index>` show how to use it: loading a model,
animating it, physics, a character walking a route, and an interface over the
frame. PyOpenGL is tested and taught through this project, so the tutorials
and the :ref:`sample code <sample-code>` also serve as an introduction to
OpenGL for people who have not written any.

To see the engine draw the Khronos glTF sample models, run one command. `uv
<https://docs.astral.sh/uv/>`__ fetches the packages into its own cache and
installs nothing into your environment:

.. code-block:: bash

   uv run --with "OpenGLContext[gltf,glfw]>=3.0.0a4" oglc-gltf-demo

To open your own model:

.. code-block:: bash

   uv run --with "OpenGLContext[gltf,glfw]>=3.0.0a4" oglc-view model.glb

:ref:`Installation <installation>` covers a permanent install and the optional
extras: other backends, Draco-compressed glTF, audio playback and video
recording. :doc:`The viewer <viewer>` lists what ``oglc-view`` can open.

.. _features:

Features
--------

.. container:: thumb-row

   .. figure:: images/features/terrain.jpg
      :alt: A forested hillside receding into haze
      :target: terrain.html

      Terrain & vegetation

   .. figure:: images/features/water.jpg
      :alt: Three panels of water: flat, rippled and choppy, with floats riding each
      :target: water.html

      Water

   .. figure:: images/features/roads.jpg
      :alt: A marked road curving away over open ground
      :target: roads.html

      Roads

   .. figure:: images/features/navmesh.jpg
      :alt: A navigation mesh drawn over a level, with a route through it
      :target: navmesh.html

      Navigation meshes

   .. figure:: images/features/extrusions.jpg
      :alt: Swept and lathed shapes: tubes, screws and spirals
      :target: extrusions.html

      Swept geometry

   .. figure:: images/features/particles.jpg
      :alt: Fire, smoke, sparks and an explosion burning side by side in the dark
      :target: particles.html

      Particle effects

   .. figure:: images/features/nurbs.jpg
      :alt: Four coloured NURBS surfaces meeting in a mound
      :target: nurbs.html

      NURBS surfaces

   .. figure:: images/features/text.jpg
      :alt: Rendered text in a 3D scene
      :target: text.html

      Text

   .. figure:: images/features/hud.jpg
      :alt: A HUD of meters and messages over a live scene
      :target: hud.html

      HUD & overlay UI

   .. figure:: images/features/editing.jpg
      :alt: An editor view with a tri-axis handle on a selected point
      :target: editing.html

      Editing

- **Rendering**

  - :doc:`Shader pipeline <flat>` on the OpenGL 3.3 core profile, and a
    fixed-function pipeline on the compatibility profile

  - :doc:`Physically based materials <pbr>`: a metallic/roughness
    :doc:`uber-shader <ubershader>` with image-based lighting

  - :doc:`Procedural surfaces <surfaces>`: marble, tiles, brick, plaster,
    stone and brushed metals made with NumPy, and geometry that wears them by
    the metre

  - :doc:`Facades and rooms <facades>`: building faces as geometry with depth, a
    lit room behind each lit window, balconies, fire escapes and roof plant

  - :ref:`HDR backgrounds <environment-lighting>`: a Radiance ``.hdr`` or
    OpenEXR ``.exr`` panorama drawn as the sky, tone-mapped with the scene and reflected by
    metallic surfaces

  - :doc:`Dynamic shadows <shadows>` from cascaded shadow maps, shared by the
    core lighting and PBR passes

  - :doc:`Planar reflections <reflections>`: mirrors, polished floors and water
    that reflect the scene, a dozen in a frame within a budget

  - :doc:`Temporal anti-aliasing <lighting-pipeline>`: a frame blended into
    the frames before it, off by default

  - :doc:`Lightmaps <lightmaps>`: light baked into static surfaces, with a
    dominant direction so normal maps still respond to it
  - :doc:`Light-probe grids <probegrid>`: a box of baked probes that lights
    what moves, with visibility so a probe behind a wall adds nothing

  - :doc:`Weather <weather>`: wet surfaces, puddles that mirror and rain lit by the
    scene, from one node, on the Vulkan and WebGPU renderers

  - :doc:`Zones <zones>`: regions of a scene with their own image-based light,
    lamps that light only their room, local ambience and reverb, visibility
    and gravity

  - :doc:`Several views of one scene <multiview>` in one window, such as the
    split and quad layouts an editor uses

  - :doc:`Levels of detail <lod>`, chosen by a model's size on screen

  - :doc:`Particle effects <particles>`: fire, smoke, sparks and explosions in
    one instanced draw

  - :doc:`Instanced geometry <instancing>`, frustum culling and a
    scenegraph-wide cache, so repeated shapes cost one draw call

  - Shader scenegraph nodes, for programs you write yourself (see
    :doc:`GLSL in OpenGLContext <glslversions>`)

- **Geometry**

  - Points and point sprites, lines, polygons and indexed face sets

  - Boxes, spheres, cylinders, cones and the Utah teapot

  - :doc:`NURBS surfaces and curves <nurbs>`: rational and trimmed, and
    tessellated more coarsely with distance from the camera

  - :doc:`Extrusions, lathes, screws, spirals and tubes <extrusions>`,
    generated as vertex arrays so they draw in either profile

  - :doc:`Tessellation <tessellation>`: a constrained Delaunay tessellator
    that turns 2D outlines, including holes, into triangles

  - :doc:`Text <text>`: TrueType fonts as 3D polygonal solids or outlines, and
    screen-space text from a built-in texture atlas

  - :doc:`glTF meshes <gltf>`: skinned, morph-target and vertex-deformed

  - :doc:`Rigged characters <characters>`: blended animation clips, weapons
    attached to a hand, and crowds

- **Worlds**

  - :doc:`Terrain <terrain>`: splat-textured height fields you can walk on,
    and :doc:`streamed 3D Tiles <tiles3d>` datasets with screen-space-error LOD
    and per-tile colliders

  - :doc:`Vegetation <vegetation>`: instanced billboards, grass clumps and
    mesh LOD close to the camera

  - :doc:`Water <water>`: lakes, rivers and choppy weather from one wave field,
    and the view from under the surface

  - :doc:`Roads <roads>`: a centreline and a cross-section swept into a
    drivable surface

  - :doc:`Baking <baking>` an authored world into a streamable 3D Tiles octree,
    and :doc:`building an editor <editing>` to author it in

  - :doc:`Content packs <contentpacks>`: levels and art an application
    downloads after it is installed

  - :doc:`Cached generated data <diskcache>`: textures, skies and meshes a
    program makes with NumPy, read back from the user's cache directory on
    later runs

  - :doc:`GLinting Steel <glisteel>` and its :doc:`track editor
    <glisteel-editor>`, a racing game that uses all of the above

- **Simulation**

  - :doc:`Physics and collision <physics>`: rigid bodies on the OMI glTF model,
    gravity zones, triggers, joints and a character controller, stepped by Jolt

  - :doc:`The physics world thread <physicsthread>`: commands, snapshots,
    callbacks on the world thread, lockstep replay and free-threaded builds

  - :doc:`Navigation mesh <navmesh>` generated from the collision mesh, with
    routes pulled taut through its portals

  - :doc:`Spatial audio <audio>`: sound placed in the scene on glTF's
    ``KHR_audio_emitter`` model, mixed in NumPy

  - Timers, interpolators and the :doc:`event model <eventmodel>` that carries
    a change through the scenegraph

- **Interaction**

  - :doc:`Movement modes <navigation>`: examine, fly, walk, swim and FPS
    mouse-look, with rebindable keys

  - Selection and picking, rendered through unique-colour buffers

  - :doc:`Overlay UI <overlayui>`: panels, a generated settings screen, a
    key-binding editor and a console, scaled to the window

  - :doc:`HUD and debug overlay <hud>`: a reticule, meters and messages over
    the world, and a debug overlay showing frame rate, renderer, audio and any
    numbers the application registers

- **Loading content**

  - :doc:`glTF 2.0 and GLB <gltf>`, and the :doc:`viewer <viewer>` that opens
    them

  - :doc:`OGC 3D Tiles <tiles3d>`, streamed from an octree of glTF tiles

  - :doc:`VRML97 <vrml97>` worlds, and Wavefront OBJ, STL, PLY and OFF
    models (:doc:`loading`)

  - Quake III BSP levels and PK3 archives, through the `twig-bb
    <https://github.com/mcfletch/twig-bb>`__ project

  - Textures through Pillow, and system fonts through TTFQuery

  - :doc:`Limits on what a loaded file can reach <untrusted>`, for content from
    other sources

- **Windowing**

  - GLFW, recommended for core-profile and PBR rendering

  - GLUT, Pygame, Tk and wxPython

  - Qt 6 through PySide6, from the separate `OpenGLContext-qt
    <https://github.com/mcfletch/openglcontext-qt>`__ distribution

  - :doc:`Offscreen rendering <offscreen>` with no window: EGL on Linux and a
    WGL pbuffer on Windows

  - :doc:`A view embedded in a Tk, Qt or wx application <embedding>`

  - One keyboard, mouse and window event model across all of them

- **Shipping an application**

  - :doc:`Testing what you draw <testing>`: a hidden GL context in the test
    process, pytest fixtures that provide one, and pixel comparison against a
    baseline

  - :doc:`Session telemetry <telemetry>`: a whole session recorded to one file,
    to read back or replay

  - :doc:`Video recording <recording>`: a context's frames encoded to H.264, HEVC, VP9 or AV1
    on the GPU's own encoder, on NVIDIA and AMD cards under Linux and Intel
    under Windows

  - :doc:`Packaging <packaging>`: a PyInstaller bundle, using hooks the engine
    ships, or a Debian package that carries its own interpreter

  - :ref:`Settings <overlayui-settings>`: each renderer option is a field on
    the context definition. It takes its default from an :doc:`environment
    variable <environment>`, appears on the generated settings screen, and can
    be saved and restored by the application

Documentation
-------------

.. toctree::
   :maxdepth: 2
   :caption: Getting started

   documentation
   viewer
   tutorials/index
   structure
   backends

.. toctree::
   :maxdepth: 2
   :caption: Rendering

   flat
   renderpasses
   pbr
   surfaces
   facades
   ubershader
   glslversions
   shadows
   reflections
   lighting-pipeline
   lightmaps
   instancing
   lod
   multiview
   particles
   profiles
   rendering-apis
   vulkan
   renderapi
   adding-a-graphics-api

.. toctree::
   :maxdepth: 2
   :caption: Rendering guide

   guide/index
   guide/frame
   guide/geometry
   guide/lighting
   guide/reflections
   guide/global-illumination
   guide/media
   guide/ray-scene
   guide/temporal
   guide/post
   guide/animation
   guide/performance
   guide/new-pass
   guide/simplifications
   guide/glossary
   guide/bibliography

.. toctree::
   :maxdepth: 2
   :caption: Geometry and text

   extrusions
   tessellation
   nurbs
   text
   characters

.. toctree::
   :maxdepth: 2
   :caption: Worlds and content

   loading
   gltf
   x3d
   vrml97
   tiles3d
   terrain
   vegetation
   zones
   zones-internals
   probegrid
   weather
   water
   roads
   baking
   osmcity
   contentpacks
   diskcache
   untrusted

.. toctree::
   :maxdepth: 2
   :caption: The application around it

   navigation
   navmesh
   physics
   physicsthread
   audio
   audio-internals
   overlayui
   hud
   eventmodel
   editing
   embedding

.. toctree::
   :maxdepth: 2
   :caption: Shipping it

   testing
   checks
   telemetry
   capturing
   recording
   packaging
   offscreen

.. toctree::
   :maxdepth: 2
   :caption: Built with it

   glisteel
   glisteel-editor

.. toctree::
   :maxdepth: 2
   :caption: Reference

   environment
   extensions/OGLC_zone
   extensions/OGLC_hook
   extensions/OGLC_materials_lightmap
   typing
   numeric_arrays
   modules
   api/index

Source and support
------------------

.. code-block:: console

   $ git clone https://github.com/mcfletch/openglcontext.git

A checkout does not hold the built shaders of the Vulkan and WebGPU renderers. Build them
with ``python -m OpenGLContext.render.slang``, which needs ``slangc``
(:ref:`Slang modules <webgpu-slang>`). A wheel carries them.

Report bugs and request features on the `issue tracker
<https://github.com/mcfletch/openglcontext/issues>`__. OpenGLContext is
BSD-licensed. It is built on `PyOpenGL <https://github.com/mcfletch/pyopengl>`__,
`PyVRML97 <https://github.com/mcfletch/pyvrml97>`__, `TTFQuery
<https://github.com/mcfletch/ttfquery>`__, `SimpleParse
<https://github.com/mcfletch/simpleparse>`__ and `PyDispatcher
<https://github.com/mcfletch/pydispatcher>`__; :doc:`the structural overview
<structure>` lists every package underneath it.

Indices
-------

* :ref:`genindex`
* :ref:`modindex`
* :ref:`search`
