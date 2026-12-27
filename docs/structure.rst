OpenGLContext Structural Overview
=================================

.. rst-class:: introduction

OpenGLContext is a retained-mode scenegraph engine for games and other 3D
applications. It is built from a number of open source packages, most of them
maintained alongside it. The demos and games at the top of the diagram keep
their reusable code in the engine, so each one is a small application on top
of it. Parts that are useful outside OpenGLContext, such as ``omi_audio``,
``pyjoltphysics``, ``opengl_extrusions`` and ``pyopengl-video``, are separate
packages.

:doc:`modules` lists each module of the engine with the first sentence of its
docstring.

.. mermaid::

   block-beta
       columns 8

       glisteel["GLinting Steel"]:2
       twig["Twitchy GLitchy Bang Bang"]:3
       forest["OpenGLContext Forest Demo"]:3

       editor["OpenGLContext-editor"]:5
       space:3

       oglc["OpenGLContext"]:8

       video["pyopengl-video"]:1
       space:7

       pyopengl["PyOpenGL"]:1
       omip["pyjoltphysics"]:1
       omia["omi_audio"]:1
       ext["opengl_extrusions"]:1
       ttf["TTFQuery"]:1
       vrml["PyVRML97"]:2
       gltflib["pygltflib"]:1

       space:2
       mini["miniaudio"]:1
       space:1
       fonttools["fontTools"]:1
       simple["SimpleParse"]:1
       dispatch["PyDispatcher"]:1
       space:1

       numpy["numpy"]:7
       space:1

       classDef ours fill:#dbe7ff,stroke:#5a7ab5,color:#111
       classDef third fill:#ededed,stroke:#999999,color:#111

       class glisteel,twig,forest,editor,oglc,video,pyopengl,vrml,omip,omia,ext,ttf,simple,dispatch ours
       class mini,fonttools,gltflib,numpy third

.. role:: swatch-ours
.. role:: swatch-third

.. rst-class:: diagram-legend

:swatch-ours:`blue` First-party packages :swatch-third:`grey` Third-party packages

The packages it is built on
---------------------------

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Package
     - What it provides
   * - `PyOpenGL <https://mcfletch.github.io/pyopengl/>`__
     - The OpenGL bindings: GL, GLU, GLUT, EGL, WGL and GLX, the extensions,
       array handling, platform abstractions
   * - `PyVRML97 <https://github.com/mcfletch/pyvrml97>`__
     - The node, field, route and prototype model the scenegraph is built
       from, and the readers that fill it: X3D's encodings and VRML97.
   * - `pyopengl-video <https://github.com/mcfletch/pyopengl-video>`__
     - Encodes the colour buffer to H.264, HEVC, VP9 or AV1 on the GPU's own encoder, and
       decodes H.264 into textures on its decoder, without copying a frame off
       the card. An extra: ``OpenGLContext[video]``.
   * - `pygltflib <https://gitlab.com/dodgyville/pygltflib>`__
     - Reads and writes glTF 2.0 and GLB, as the typed records the
       specification describes.
   * - pyjoltphysics
     - Jolt Physics 5.6 in double precision, stepped on a native world thread:
       command batches, snapshots read without copying, an event ring,
       queries, characters, joints, materials and gravity zones
       (:doc:`physicsthread`).
   * - `omi_audio <https://github.com/mcfletch/omi_audio>`__
     - Spatial audio on glTF's ``KHR_audio_emitter`` model: the gain curves,
       the voice pool and the block mixing, in NumPy.
   * - `opengl_extrusions <https://github.com/mcfletch/opengl_extrusions>`__
     - Sweeping, lathing and tubing, and the constrained Delaunay
       tessellator that fills an outline with triangles.
   * - `TTFQuery <https://github.com/mcfletch/ttfquery>`__
     - Finds the fonts installed on the machine and reads their glyph
       outlines.
   * - `SimpleParse <https://mcfletch.github.io/simpleparse/>`__
     - The parser generator the VRML97 grammar is written in.
   * - `PyDispatcher <https://github.com/mcfletch/pydispatcher>`__
     - Signal dispatch. Field changes are sent through it, so code can observe
       changes to the scenegraph.
   * - `fontTools <https://github.com/fonttools/fonttools>`__
     - Reads the tables of a TrueType or OpenType file, for TTFQuery.
   * - `miniaudio <https://github.com/irmen/pyminiaudio>`__
     - Decodes audio files and plays sound through the sound card. An extra:
       ``omi_audio[playback]``. Without it the mixer runs but plays nothing.
   * - `numpy <https://numpy.org/>`__
     - The arrays all of the above compute with, and the memory passed to the
       driver.

The packages inside OpenGLContext
---------------------------------

.. mermaid::

   block-beta
       columns 8

       bin["bin"]:2
       viewer["viewer"]:3
       demos["demos"]:3

       ui["ui"]:2
       edit["edit"]:1
       multiview["multiview"]:1
       testing["testing"]:1
       telemetry["telemetry"]:1
       debug["debug"]:1
       packaging["packaging · __pyinstaller"]:1

       passes["passes"]:2
       physics["physics"]:1
       nav["nav"]:1
       character["character"]:1
       move["move"]:1
       audio["audio"]:1
       video["video"]:1

       scenegraph["scenegraph"]:3
       loaders["loaders"]:2
       shaders["shaders · resources"]:2
       contentpacks["contentpacks"]:1

       render["render"]:2
       backends["backends"]:2
       renderapi["renderapi"]:2
       windowsystem["windowsystem"]:2

       context["context"]:3
       events["events"]:2
       resources["contextresources"]:3

Each layer uses the layers below it. At the bottom are the window and its
events. Above them is the scenegraph, which the render passes draw and the
simulation packages update.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Package
     - What it does
     - Described in
   * - ``bin``
     - The console commands: ``oglc-view``, ``oglc-terrain``,
       ``oglc-gltf-demo`` and the rest.
     - :ref:`Console commands <commands-list>`
   * - ``viewer``
     - The embeddable viewer the commands are built on, and the per-format
       adapters it selects between.
     - :doc:`The viewer <viewer>`
   * - ``demos``
     - A GL view inside a Tk or wx application, for a tool with an interface
       around the scene.
     - :doc:`Embedding <embedding>`
   * - ``ui``
     - The overlay: panels, widgets, a generated settings screen, the
       key-binding editor, the console and the in-world HUD.
     - :doc:`Overlay UI <overlayui>`, :doc:`HUD <hud>`
   * - ``edit``
     - The editor toolkit: tool modes, plan and orbit views, the tri-axis
       handle, and a NURBS node's control points.
     - :doc:`Editing <editing>`
   * - ``multiview``
     - Several views of one scene in one window: the views and their layout,
       orthographic cameras, the scene's own cameras as views, the gestures
       that move each, and the quad arrangement.
     - :doc:`Several views <multiview>`
   * - ``testing``
     - The machinery a test suite imports: a hidden GL context, the pytest
       fixtures that provide one, capture and comparison.
     - :doc:`Testing what you draw <testing>`
   * - ``telemetry``
     - Records a whole session (input, frame times, exceptions, marks) to one
       file, to read back or replay.
     - :doc:`Session telemetry <telemetry>`
   * - ``debug``
     - Developer aids: buffer dumps, GL state, leak counts, and the log of a device frame's passes.
     - :doc:`Performance and debugging <guide/performance>`
   * - ``packaging``, ``__pyinstaller``
     - Shipping an application: a PyInstaller bundle, or a Debian package
       carrying its own interpreter; ``__pyinstaller`` holds the hooks
       PyInstaller finds by entry point.
     - :doc:`Packaging <packaging>`
   * - ``passes``
     - The render passes: the flat core and compatibility passes, the PBR
       uber-shader, shadows, image-based lighting, planar reflections, zones,
       level of detail and instancing.
     - :doc:`Core-Profile Rendering <renderpasses>`, :doc:`Core vs.
       Compatibility Contexts <profiles>`, :doc:`PBR <pbr>`,
       :doc:`Shadows <shadows>`, :doc:`Reflections <reflections>`,
       :doc:`Temporal rendering <lighting-pipeline>`, :doc:`Lightmaps <lightmaps>`, :doc:`Zones <zones>`,
       :doc:`Light-probe grids <probegrid>`, :doc:`Weather <weather>`, :doc:`Level of detail <lod>`,
       :doc:`Instancing <instancing>`; the device pass's frame, pass by pass: :doc:`Rendering guide <guide/index>`
   * - ``render``, ``backends``
     - The render device interface, what a device can do, the shader text
       step and the calls the APIs spell differently, with no graphics
       API imported (``render``); and the code that names an API's own calls
       and constants, one package each for desktop OpenGL, OpenGL ES and the
       pure Python they share, and the windowing libraries PyOpenGL binds
       (``backends``). The engine's programs read their uniforms from
       std140 blocks that ``render.uniforms`` packs and the backends upload, make their
       buffers, textures, samplers and vertex arrays through ``render.resources``,
       are compiled, linked and introspected through ``render.programs``, are drawn with
       ``render.draws``, and draw into render targets that a pass begins and ends through
       ``render.targets``. The fixed-function pipeline the nodes' legacy branches draw
       with is ``render.compat``, implemented by the ``compat`` package of the desktop
       backend and by no other.
       ``render.api`` registers the graphics APIs by name; a distribution adds one
       through the ``openglcontext.renderapis`` entry-point group.
     - :doc:`Rendering APIs <renderapi>`, :doc:`Choosing a Graphics API <rendering-apis>`,
       :doc:`Adding a Graphics API <adding-a-graphics-api>`,
       :doc:`Core vs. Compatibility Contexts <profiles>`
   * - ``renderapi``
     - The ``api`` field's values and the window systems that make each API's
       contexts, and the WebGPU device (``webgpu/``).
     - :doc:`Rendering APIs <renderapi>`, :doc:`Window Systems <backends>`,
       :doc:`Adding a Graphics API <adding-a-graphics-api>`
   * - ``physics``
     - The physics service a context hosts (``Physics``, ``Body``,
       ``Character``, ``Joint``, events, queries, materials, collision and
       contact filters, colliders that stream), the walking view platform and
       the debug overlay. ``engine.py`` is the interface the service drives an
       engine through; ``joltengine.py`` is the Jolt engine, and
       ``x3djolt.py`` X3D's rigid bodies on it, read from the nodes by
       ``x3drigid.py``. ``omigltf.py`` reads glTF's ``OMI_physics_*``
       extensions into the engine's own types, ``cooking.py`` cooks triangles
       into hulls and convex pieces, and ``massprops.py`` gives a shape's
       inertia and bounds.
     - :doc:`Physics <physics>`, :doc:`The world thread <physicsthread>`
   * - ``nav``
     - The navigation mesh generated from the collision mesh, and routes
       pulled taut through its portals.
     - :doc:`Navigation meshes <navmesh>`
   * - ``character``
     - Rigged characters: the rig, the clips, the mixer, attachments,
       crowds, locomotion from a character's state, and stride measurement.
     - :doc:`Rigged characters <characters>`
   * - ``move``
     - The camera and the movement modes (examine, fly, walk, swim and
       mouse-look), the walking model under them, the follow camera and
       running along a course, and a character seen from behind or through
       its eyes (``context.follow``).
     - :doc:`Movement <navigation>`
   * - ``audio``
     - The scenegraph's audio nodes, the per-context engine that plays them, and
       the ``Audio`` a context hosts for sounds played with a call, on
       ``omi_audio``; ``sounds`` makes clips in code and says how far a sound
       carries.
     - :doc:`Spatial audio <audio>`
   * - ``video``
     - Video capture of what a context drew, and a ``MovieTexture``'s movie
       played into a texture, through ``pyopengl-video``.
     - :doc:`Capturing the Render <capturing>`, :doc:`Recording <recording>`,
       :ref:`Movies <x3d-movies>`
   * - ``scenegraph``
     - Every node type: shapes, materials, lights, text, NURBS, extrusions,
       terrain, water, roads, vegetation, procedural surfaces, zones,
       particles and the PBR mesh.
     - :doc:`X3D nodes <x3d>`, :doc:`VRML97 nodes <vrml97>`, :doc:`PBR materials <pbr>`,
       :doc:`Text <text>`, :doc:`NURBS <nurbs>`, :doc:`Extrusions <extrusions>`,
       :doc:`Terrain <terrain>`, :doc:`Water <water>`, :doc:`Roads <roads>`,
       :doc:`Vegetation <vegetation>`, :doc:`Surfaces <surfaces>`,
       :doc:`Zones <zones>`, :doc:`Light-probe grids <probegrid>`, :doc:`Weather <weather>`, :doc:`Particles <particles>`
   * - ``loaders``
     - File formats into the scenegraph: glTF and GLB, X3D, VRML97, OBJ and
       streamed 3D Tiles, and the ``SceneLoader`` every context holds to read
       any of them in the background.
     - :doc:`Loading Content <loading>`, :doc:`Loading X3D <x3d>`
   * - ``shaders``, ``resources``
     - The GLSL sources the passes compile, and the icons, font atlases and
       shader text stored as generated modules.
     - :doc:`GLSL in OpenGLContext <glslversions>`
   * - ``contentpacks``
     - Data an application downloads instead of shipping: the registry, the
       store, safe extraction and the polled download.
     - :doc:`Content packs <contentpacks>`
   * - ``diskcache``
     - What a function generated, kept in the user's cache directory between
       runs: a content-addressed store of NumPy arrays, and the decorator and
       procedural-surface recipes that use it.
     - :doc:`Cached generated data <diskcache>`
   * - ``context``
     - The context class, the main loop, the profile and the context
       definition.
     - :doc:`Window Systems <backends>`
   * - ``windowsystem``
     - The window each context draws in, one module per toolkit (``glfw``,
       ``glut``, ``pygame``, ``tk``, ``wx``) and per offscreen binding
       (``egl``, ``wgl``), and the choice between them.
     - :doc:`Window Systems <backends>`
   * - ``events``
     - One keyboard, mouse and window event model across the window systems,
       the dispatch that carries a change through the scenegraph, and the
       ``Inbox`` and ``Updates`` that carry commands to a service's worker and
       its changes back to the render thread, and ``Animations``, what
       ``context.animate`` steps once a frame and ``context.after`` calls later.
     - :doc:`Event Model <eventmodel>`
   * - ``contextresources``
     - The caches that release a GL context's objects when the context is
       destroyed.
     - :ref:`When a context goes away <context-resources>`
