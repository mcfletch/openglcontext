Light-probe grids
=================

.. rst-class:: introduction

A lightmap lights the surfaces that were there when the world was baked. A character, a vehicle or a door has
no lightmap coordinates, and a ``LightProbeGrid`` lights it. The grid is a box of probes, each holding the light
that reaches its point from every direction as nine spherical-harmonic coefficients of colour, and optionally
the distance to the nearest surface in every direction. A surface inside the box is lit by the probes around it.

.. _probegrid-document:

A grid in a document
--------------------

``LightProbeGrid`` is a node of the engine's ``OpenGLContext`` component, so an X3D document of any encoding
names it (:ref:`x3d-node-samples`):

.. code-block:: xml

   <component name="OpenGLContext" level="1"/>
   ...
   <LightProbeGrid center="0 1.5 0" size="6 3 4" resolution="4 2 3"
                   irradiance='"hall.probes"' visibility='"hall.visibility"'/>

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Field
     - Type, default
     - Meaning
   * - ``center``, ``size``
     - SFVec3f, ``0 0 0`` and ``8 4 8``
     - The box in metres. A negative size is its magnitude.
   * - ``resolution``
     - SFVec3f, ``5 3 5``
     - Probes along x, y and z, rounded to whole numbers of at least 1. The first and last probe of an axis are on
       the box's faces; an axis with one probe puts it at the centre.
   * - ``irradiance``
     - MFString, empty
     - The file of coefficients, or a ``data:`` URL, read in the background relative to the document. A grid with
       no irradiance lights nothing.
   * - ``visibility``
     - MFString, empty
     - The file of distance records. Without it the probes around a surface are weighted by position alone.
   * - ``bias``
     - SFFloat, 0.2
     - Metres a surface is moved along its normal before its lookup, which keeps a surface from reading the probes
       behind it.
   * - ``intensity``
     - SFFloat, 1
     - A multiplier on the grid's light.
   * - ``margin``
     - SFFloat, 0
     - Metres past the outermost probes in which the grid lights fully, before its coverage fades. A negative
       value is 0.
   * - ``interpolation``
     - SFString, ``TRILINEAR``
     - ``TRILINEAR`` blends eight probes; ``TETRAHEDRAL`` four, which is half the probe reads and
       shows creases on smooth surfaces and more places where visibility rejects all four.
   * - ``probesPerFrame``
     - SFInt32, 0
     - Probes captured again each frame; see :ref:`probegrid-fresh`.
   * - ``enabled``
     - SFBool, true
     - False leaves the node in place and the grid unused.

The box is placed by the transforms above the node through its centre. Their rotation and scale do not turn or
resize it, because the lookup is made in an axis-aligned frame. One grid lights a frame: the filled one whose box holds the
camera (the smallest where several do), or with none holding it the nearest. A world with a grid for each tile is lit by
the grid of the tile the camera is in, and the shapes of the other tiles in view are lit by that grid as well.

From Python, ``set_probes(coefficients, tiles)`` holds data made in memory, ``embed()`` writes it into the url
fields as ``data:`` URLs so a document carries it, and ``sample(points, normals)`` answers what the shader would.

.. _probegrid-lighting:

How a surface is lit
--------------------

For a fragment at a point with normal ``n``, the shader moves the point ``bias`` metres along ``n`` and takes the
probes of the cell it is in: eight with trilinear weights, or four of the cell's six tetrahedra. Each probe's weight
is the product of

- the probe's place in the cell (the trilinear or tetrahedral weight),
- how far the probe is in front of the surface, ``((cos + 1) / 2)^2 + 0.2`` with ``cos`` the angle between the
  normal and the direction to the probe,
- the probe's visibility of the point, where the grid has records: Chebyshev's bound on the stored mean and mean
  squared distance in the direction of the point, cubed, held to at least ``1e-6``. A point nearer than the mean
  distance sees the probe fully; a point beyond a wall of no spread sees none of it.

The light is the weighted mean of each probe's irradiance for ``n`` (the nine coefficients are stored already
convolved with the cosine lobe, so one dot product with the nine basis values gives ``E / pi``), clamped at zero,
multiplied by ``intensity``. A receiver hidden from every probe still blends them by position.

The grid lights the diffuse term. Where it covers a fragment it takes the place of the environment's diffuse light:

- Coverage is 1 inside the box and ``margin`` metres past it, and eases to 0 over one probe spacing beyond that (half the
  box for a single probe).
- A fragment inside a zone with an environment probe of its own is lit by the zone's capture, and the grid takes the
  share the zones leave: the grid's weight is the coverage times one minus the zones' own shares.
- A surface that a lightmap or a ``LightGrid`` lights is not lit by the probe grid.

The probes' reflection is scaled, channel by channel, by the ratio of the grid's light from the reflected direction to
the probe's own from that direction, held between 0 and 1 and eased in by the coverage. A floor in a closed room stops
reflecting the sky its probe was captured under, a surface takes the colour of what is along its reflected ray, and a
channel the probe holds no light in is left as it is. The light the point and spot lights give the surface is counted
with the grid's, since the captures do not see those lights: a room lit by lamps, or by the lights of its glowing shapes
with ``lights.emissive`` on, reflects as brightly as they light it. With the environment light off (``ibl`` off) there is no probe to reflect,
and a surface reflects the grid's light from the reflected direction, through the same split-sum reflectance as the
environment: the light is as blurred as the probes' cosine lobe, so a mirror shows the colours of the room and not its
shapes. A clear coat (``KHR_materials_clearcoat``) is treated as the base layer: its reflection of the
environment is scaled by the same ratio along its own reflected ray, and with the environment light off it reflects the grid's light where the
grid covers it, rather than the analytic sky.

``shaders/_probegrid_inc.glsl`` is the shader's side. ``OpenGLContext.passes.probegrid`` is the same arithmetic in
NumPy (spherical-harmonic projection by exact texel solid angle, the layout and weights, visibility records and the
whole lookup), and the shader is held to it by a rendered test.

.. _probegrid-bake:

Baking
------

``bake_probe_grid(context, grid)`` mirrors ``bake_zone_lights``. It stands the camera at each probe, has the pass
capture the scene into a cube of 64 texels a face with the distance to what each texel shows, projects the cube to
coefficients and a visibility tile, and writes the result into the node:

.. code-block:: python

   from OpenGLContext.passes.probegridbake import bake_probe_grid

   class Baker(Context):
       api = 'gl'                            # baking draws with the OpenGL pass
       windowSystemName = 'offscreen'
       renderer = 'pbr'
       def OnInit(self):
           self.sg = sceneGraph(children=[sky, sun, world, grid])

   with Baker(size=(256, 256)) as context:
       bake_probe_grid(context, grid, bounces=2)
   grid.embed()

Each capture is drawn with the sun's and the other directional lights' shadows fitted around the probe (see :doc:`shadows`;
the probes of one frame share one fit around all of them), so the light a probe holds does not depend on which way the camera that stands at it faces. ``bounces`` (2 by default) is
how many times the grid is baked. The first pass is lit by the environment and the
scene's lights, and each later one by the grid the pass before made, which adds the light bouncing once more off the
surfaces. ``size`` is the width of a capture's face; ``before_frame(point)`` and ``frames_before`` let a world that
streams in around the camera arrive before a capture, and before the grid's probes are tested for standing inside a solid,
which is done with the camera at the grid's middle; ``progress(done, total)`` is called after each probe of each
bounce. The grid keeps the last pass's data.

A probe that stands inside a solid, a grid laid over a building whose walls some probes fall in, is not captured: a
capture there sees the world behind the wall through the wall's back faces, and the surfaces beside the wall would take
that light. The bake casts fourteen rays from each probe (the axes and the diagonals) against the scene's triangles, and a
probe where at least half of them first meet a triangle from behind is buried
(``probegrid.buried_probes``; the side a triangle is lit on comes from its vertex normals). Where more than half of a
grid's probes would be buried, the grid is in a room whose normals point out of it, as some exporters write one: a
surface drawn from both sides (a geometry that is not ``solid``, as a glTF ``doubleSided`` material makes) then buries no
probe. A buried probe holds no light and a
visibility record of nought, so the probes around it light the surfaces it would have. ``ProbeGridBake.buried`` says
which they were, and a grid kept fresh (``probesPerFrame``) never asks for them.

A visibility record is the mean distance and mean squared distance to the nearest surface, gathered over the cube's
texels around each of 36 octahedral directions with weights of solid angle and the cosine to the power 50, and held
at twice the box's diagonal (sky and anything farther are that distance).

.. _probegrid-fresh:

Keeping a grid fresh
--------------------

A grid with ``probesPerFrame`` above 0 has up to that many probes captured each frame by the render pass, the ones nearest
the camera and the scene's point and spot lights first (``ProbeSchedule``), and each probe again after one sweep of
the grid. A node with no data is filled once every probe has been captured, so it never lights with a half-made
grid, and a node with data is updated a few probes at a time; the context uploads only the probes that changed.
Each capture is six views of the scene, so the rate is a cost the application chooses. A frame is drawn every
frame until the grid holds (below). Where the driver draws one submission into several views (:doc:`multiview`), the
faces of a frame's captures are drawn together, up to sixteen faces to a walk of the scene, each into a tile of an atlas
whose colour and depth are read back once. Probes recaptured this way are lit by the grid as it stands, which adds a bounce over
time. The grid's light has settled once every probe has been captured three times (``probegridbake.SETTLE_SWEEPS``)
and none has moved between its last two captures (a coefficient differing by more than 0.0002 and 2 per cent,
``MOVED_ABSOLUTE`` and ``MOVED_RELATIVE``), or after 8 captures of each (``MOST_SWEEPS``). Until then the context
counts the most frames it may still want in ``framesToConverge``, which a settled capture (``testing.scenes.settled_image``,
``oglc-view --capture``) draws through. WebGPU and Vulkan make a scene's shapes over the first frames it is drawn,
and capture no probe until they are all made.

A settled grid in a world that has not changed holds: it captures one probe every 8 frames
(``probegridbake.REFRESH_FRAMES``), going round the grid, and asks the context for no frame. The world is what
``probeWorld()`` answers: the paths drawn, the state of every shape, the places of the point and spot lights,
whether any path moved, and how many shapes the pass has left out of a frame to make later (``drawing.uploadMilliseconds`` on GL,
the frame's build budget on WebGPU and Vulkan). A change in any of them starts the sweeps again at the full rate. A change the world
does not report (a light's colour or intensity, a mesh deformed in place) shows when the one probe in 8 frames
differs from what it held, which has every probe captured once more.

.. _probegrid-scene:

A grid over the whole scene
---------------------------

``ContextDefinition.sceneProbeGrid`` (environment ``OPENGLCONTEXT_SCENE_PROBE_GRID``, off by default) gives a scene
with no ``LightProbeGrid`` of its own one that the render pass holds: a grid over the scene's bounding box, kept fresh
as above. A capture draws the scene as the frame does, so a surface that glows lights what is about it through the
probes, the walls of a room stand between its surfaces and the environment, and each sweep of the grid adds one more
bounce of light. It is the raster counterpart of the traced irradiance cache of ``gi.method='rays'``
(:ref:`vulkan-ray-gi`), at the probes' resolution and with no shadow of the glowing surfaces' own. While
``gi.method='rays'`` is in effect, no such grid is laid. A ``LightProbeGrid`` of the scene's own is light its author placed: it goes on
lighting what it covers, and the traced bounce light lights the rest.

With ``lights.emissive`` on, a shape glowing at ``lights.emissiveThreshold`` or more has lights of its own that light its surroundings
directly (:ref:`gl-emissive-lights`), and the captures of a grid kept fresh draw it without its glow, so its surroundings are lit by it
once. A shape glowing less than the threshold has no lights and is captured with its glow. The frame, mirrors and zone probes show
every glow. A grid baked with ``bake_probe_grid`` captures every glow.

``OpenGLContext.passes.scenegrid`` lays it out:

- Probes are 0.5 m apart (``SPACING``), or farther apart by one factor on every axis where the box would take more
  than 1024 (``MOST_PROBES``).
- The probes start half a spacing in from each face of the box, so that none stands in the walls of a room whose
  box it is, and the grid's ``margin`` is that half spacing, so that it lights the walls fully. An axis shorter than
  a spacing has one probe at its middle.
- The grid's ``bias`` is 0.2 m at a spacing of 0.5 m and the same share of the spacing where the probes are farther
  apart (``scenegrid.bias_for``). A surface near a wall is otherwise lit by the probes on the wall's far side, which
  shows as a light and dark pattern of the grid's cells across the wall.
- Up to 8 probes are captured a frame (``PER_FRAME``), each six draws of the scene into faces of 64 texels. The pass times the
  captures and asks for no more in a frame than 4 ms (``probegridbake.CAPTURE_BUDGET``) holds at what a capture has taken, and
  for one where a capture takes longer, so a scene that costs more to draw takes more frames to fill and settle its grid. While a
  settled capture waits (``Context.settlingCapture``, which a :ref:`settled still capture <still-capture>`
  sets), the budget does not apply and every frame captures 8. A grid of
  1024 probes lights nothing until every probe has arrived, which takes 128 frames at 8 a frame, adds a bounce each
  sweep after that, and has settled after 3 sweeps at the least (384 frames).
- Once the grid has settled, one probe is captured every 8 frames (``probegridbake.REFRESH_FRAMES``) to take up a change nothing
  reports. A capture that costs more than the budget is drawn a few faces a frame, in as many frames as the budget asks, so a
  refresh adds a few milliseconds to a run of frames and not a frame of its own; while the grid fills, each capture is drawn whole.
  In the closed room below the longest frame of a held grid is 14.6 ms, against 28.9 ms with each refresh drawn whole.
- A frame costs more while the grid fills than after it has settled. A field of 400 shapes 30 m across has 1024 probes (the most): in its first seconds, at the 4 ms
  of captures a frame (``CAPTURE_BUDGET``), a frame takes 11 to 12 ms on a Radeon 8060S at 1920 by 1080 (``reflections/scene-probe-grid`` of ``scripts/scene_sweep.py`` with ``--settle 3``), and 2.3 ms
  with ``--settle 40``, when the grid has settled and takes one capture in 8 frames. The sweep of 1024 probes takes 1024 captures a few at a time, 3 times over, before it settles. A scene that is
  cheaper to draw settles sooner, since the pass asks for as many captures a frame as the budget holds.
- The refresh of a settled grid captures one probe of the 1024 every 8 frames, whether or not anything reported a change, and it is how a change nothing reports (a light's colour, a mesh deformed in place)
  is found. A longer interval between refreshes would take correspondingly longer to find such a change in the one probe of the grid it looks at; the scene's own reported changes (paths, shapes, lights'
  places) start the sweeps again at once and are not affected by it.
- The box is measured again when a node is added to the scene or removed from it, and a grid over another box starts
  empty. A shape that moves within the scene does not move the box.

The option is read only where ``gi.probeGrid`` is on, and the scene's own grids take its place.

.. _probegrid-gltf:

In a glTF document
------------------

A node tagged with the ``probegrid`` kind of ``OGLC_hook`` is a ``LightProbeGrid`` centred on the node's origin:

.. code-block:: json

   {"OGLC_hook": {"kind": "probegrid", "size": [6, 3, 4], "resolution": [4, 2, 3],
                  "irradiance": "hall.probes", "visibility": "hall.visibility"}}

The parameters are ``size``, ``resolution``, ``bias``, ``intensity`` and ``interpolation`` of the node, and
``irradiance`` and ``visibility``, each a ``data:`` URI or a file beside the document. A file that does not read, or
holds other counts than ``resolution``, leaves the grid empty with one warning. The node's children are kept.
``OpenGLContext.scenegraph.probegridhooks.hook_for(grid)`` writes the block a grid loads back from, with its data as
``data:`` URIs. See :ref:`hooks` and :doc:`extensions/OGLC_hook`.

.. _probegrid-file:

The data files
--------------

An irradiance file and a visibility file share one layout, little-endian:

.. list-table::
   :widths: auto

   * - 4 bytes
     - ``OGPG``
   * - 1 byte each
     - version (1), kind (1 irradiance, 2 visibility)
   * - 2 bytes
     - zero
   * - 12 bytes
     - probe counts along x, y, z, three uint32
   * - then
     - half floats. Irradiance: per probe 9 coefficients of RGB (27 values). Visibility: per probe an 8 x 8 tile of
       (mean distance, mean squared distance); the tile's outer texel is the border the octahedral map is filtered
       through, and holds the texels across the map's fold.

Probes are in the grid's order, ``i + nx * (j + ny * k)``. A file is read only if its length is the header plus
exactly the values its counts name and it holds at most 262144 probes. ``OpenGLContext.loaders.probegridfile``
reads and writes them. A probe is 54 bytes of coefficients and 256 bytes of visibility, so a grid of 32 by 8 by 32
probes is 0.4 MB and 2.1 MB.

On desktop OpenGL and OpenGL ES the coefficients are a 3D texture of ``9 * nz`` slices, probe ``(i, j, k)`` coefficient ``n`` at texel
``(i, j, 9k + n)``, and the visibility an atlas ``8 * nx`` wide and ``8 * ny * nz`` tall. A driver whose texture
limits are below those sizes does not make them, and the grid is not used.

On WebGPU and Vulkan the probes are one storage buffer of 656 bytes a probe (``passes/device/probegridbuffers.py``): the nine
coefficients and the visibility tile as 41 rows of four floats. It takes no sampled texture of a stage.

.. _probegrid-zones:

Zone captures
-------------

A zone that captures its environment (:doc:`zones`) takes a probe of 128 texels a face by default. ``captureSize``
of its ``ZoneEnvironment`` (``capture.size`` in ``OGLC_zone``) asks for another: a request is rounded down to a
power of two from 32 to 512. A face of 64 costs a quarter of the memory of one of 128.

Configuration
-------------

``ContextDefinition.probeGrid`` (environment ``OPENGLCONTEXT_PROBE_GRID``, :doc:`environment`) is on by default,
and a scene with no grid pays nothing. Off, every surface is lit by the environment's diffuse light.

Cost
----

A lookup reads the weights of the cell's probes first (the visibility records, eight probes or four with ``TETRAHEDRAL``) and the nine
coefficients of the probes that carry weight. The diffuse blend of a fragment takes one lookup, its reflection's scale a second, along
the reflected ray, where the surface reflects anything, and a clear coat a third. The eight probes are held in slots indexed by constants, which keeps them in registers.
On a 3840 by 2160 walk of a streamed town the lookup cost 5.9 ms of a 11.4 ms frame with ``TRILINEAR`` and 3.8 ms with ``TETRAHEDRAL``.

On a 1920 by 1080 frame of a closed room with the engine's own scene grid held (Radeon 8060S), the GPU time is 3.5 ms with ``TRILINEAR`` and
3.1 ms with ``TETRAHEDRAL``, against 2.1 ms with no grid. The engine's own scene grid is ``TRILINEAR``; a ``LightProbeGrid`` an
application places sets ``interpolation`` itself.

Limits
------

- The grid runs on desktop OpenGL, OpenGL ES, WebGPU and Vulkan.
- On desktop OpenGL and OpenGL ES the grid lights the opaque draws of a program that has the ``probe-grid`` part. The part needs two fragment
  samplers (units 38 and 39) and is compiled into the variants the frame needs (``shaderFeatures`` ``auto``) even
  where the program holding every other part has none left. Blended and transparent draws are drawn with that
  program and take the environment's diffuse light.
- On WebGPU and Vulkan the grid lights every draw of the lit surface, blended and transmissive ones among them.
- On WebGPU and Vulkan the captures have shadow maps of their own, drawn in each frame that captures: cascades that
  are cubes about the points captured from, and a map for every light that casts, in view of the camera or not, as on
  desktop OpenGL. A capture draws the opaque surfaces in each face's view, and the background behind them.
- The captures of WebGPU and Vulkan read shadow maps of the lights of ``lights.emissive``, drawn for the captures
  (:ref:`shadow maps of emissive lights <device-emissive-shadows>`).
- On WebGPU and Vulkan captures need a device that reads a depth texture texel by texel (``depth_texel_reads``). On a
  device without, a grid with data lights the scene and no grid is captured.
- Metals have no diffuse light, so a metal in a scene with no environment shows no light from the grid.
- Spherical harmonics of three bands rings below zero beside a bright patch and the lookup clamps it.
