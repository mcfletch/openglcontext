Water
=====

.. rst-class:: introduction

``OpenGLContext.scenegraph.water`` models water in two independent parts. The
**surface** is what you see from outside: a sheet on a lake, a ribbon down a
river, and a wave field you can query for its height. The **medium** is what
being inside the water does to the view, to the sound mix and to the body. A
game can use either part alone: it can have lakes that nobody enters, or flood
a level whose water is never drawn.

.. figure:: images/demos/water_demo.jpg
   :alt: Three rectangular pools cut in sand, each carrying a grid of orange floats: the left grid flat, the middle gently uneven, the right thrown about by large waves, with a river running across behind them

   ``python tests/tutorials/world/water_demo.py``: three of the named styles side by side, with a
   river behind them. See :ref:`water-demo`.

.. code-block:: python

   from OpenGLContext.scenegraph.water import (
       STILL, BREEZE, FLOWING, CHOPPY, LAKE,   # how a body of water moves
       water_surface, water_ribbon, water_glints,   # meshes to draw it
       wave_height, wave_normal,        # the surface at a point and time
       wave_point, wave_fold,           # where a sheet's point is drawn, and how pinched it is
       Volume, Volumes, submerge,       # where the water is, and being in it
   )

How water moves: ``WaterStyle``
-------------------------------

A ``WaterStyle`` node describes how a body of water moves. Five styles are
predefined:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Field
     - Unit
     - ``STILL``
     - ``BREEZE``
     - ``FLOWING``
     - ``CHOPPY``
     - ``LAKE``
   * - ``amplitude``
     - metres: the heights stay within it above and below the level, to two standard deviations
     - 0.0
     - 0.02
     - 0.16
     - 0.65
     - 0.16
   * - ``wavelength``
     - metres between crests at the peak of the spectrum
     - 11.0
     - 1.1
     - 4.5
     - 7.0
     - 5.0
   * - ``speed``
     - metres per second a crest of the peak wavelength travels
     - 0.0
     - 1.2
     - 1.6
     - 2.4
     - 0.9
   * - ``spread``
     - radians either side of the wind the swell's waves run, wider for the shorter ones
     - 0.7
     - 1.1
     - 0.45
     - 0.9
     - 1.25
   * - ``crest``
     - 0 to 1: how far the crests are drawn toward breaking
     - 0.0
     - 0.0
     - 0.35
     - 0.85
     - 0.3
   * - ``seed``
     - which of the many ways the waves can line up this water has
     - 0
     - 5
     - 3
     - 7
     - 11
   * - ``steepness``
     - radians the ripple tilts the normals, on top of the displacement
     - 0.045
     - 0.081
     - 0.063
     - 0.099
     - 0.059
   * - ``ripple``
     - metres the ripple's longest wave repeats over
     - 11.0
     - 0.32
     - 3.0
     - 3.5
     - 2.0
   * - ``caustics``
     - how much of the sun's light the waves gather on what is under the water, 0 to 1; read by :ref:`traced water <water-traced>`
     - 0.5
     - 0.5
     - 0.5
     - 0.5
     - 0.5
   * - ``flow``
     - metres per second the surface drifts, ``(x, z)``; also the direction of the wind where it is not zero
     - (0, 0)
     - (0, 0)
     - (1, 0)
     - (0, 0)
     - (0, 0)
   * - ``wind``
     - radians from +x toward +z: the direction of the wind over water that does not flow
     - 0
     - 0
     - 0
     - 0
     - 0

- ``STILL`` is a pond. The surface does not move; the ripple is only in the
  normals, so it shows in the reflected light.
- ``BREEZE`` is a pond or small lake seen from its bank, ruffled by wind:
  waves about a metre apart and a couple of centimetres high, and a ripple a hand's
  breadth across.
- ``FLOWING`` is a river. Short crests run downstream within a narrow range of
  headings and the surface drifts with them.
- ``CHOPPY`` is a sea of wind-driven waves, high enough to move the shoreline,
  with narrow crests, wide troughs and headings up to 50 degrees either side of the wind.
- ``LAKE`` is open water seen from a distance: little swell and many short waves
  scattered over headings spread 70 degrees either side of the wind.

A style is held in a mesh's ``waveStyle`` field. The five predefined styles
are shared nodes, as a VRML97 ``USE`` shares a node: every sheet built with
``LAKE`` moves by that one node, so setting ``LAKE.amplitude`` changes all of
them. For a style of your own, create a ``WaterStyle``, or start from a
predefined one with ``varied``, which returns a copy and leaves the original
unchanged:

.. code-block:: python

   from OpenGLContext.scenegraph.water import CHOPPY, WaterStyle

   storm = CHOPPY.varied(name='storm', amplitude=1.2)
   millpond = WaterStyle(name='millpond', steepness=0.02, ripple=0.2)

``ripple`` sets the scale the water is seen at, and the swell's
``wavelength`` should match it. A 20 m pond drawn with ``LAKE`` shows a few
waves and glitter in bands metres wide, which does not look like
water; the same pond with ``BREEZE`` does.

Where ``flow`` is not zero, it also sets the direction the wind blows and so
the way the crests travel; ``wind`` sets it for water that goes nowhere.
``style.moving()`` returns whether the style changes with time. Use it to skip
updating the clock for water that does not move.

.. _water-wave-field:

The wave field
~~~~~~~~~~~~~~

The surface is a **spectrum** of waves, computed from the *world* position of a
point of the sheet and the time rather than from a mesh's own coordinates. It
is the sum of two sets of waves:

- The **swell** is 40 waves, which the vertex shader carries. Their
  wavelengths run from 2.5 times the style's ``wavelength`` down to 0.7 of it
  and are not multiples of one another, so the surface does not repeat. Their
  heights follow a Pierson-Moskowitz-shaped spectrum with its peak at
  ``wavelength``: for a wave ``r`` times as long as the peak, a height
  proportional to ``r * exp(-0.625 r²)``. The headings spread over
  ``spread`` radians either side of the wind, wider for the shorter waves. Each wave
  travels at the speed deep water gives a wave of its length: ``speed`` is the
  speed of the peak wavelength and the others follow its square root. Phases come from the
  style's ``seed``, so a style is the same water on every run.
- The **ripple** is 16 waves from 2 times down to 0.3 times the style's
  ``ripple`` over the whole compass. They tilt the normal and move nothing, are
  evaluated per pixel by the fragment stage, and fade out as they become finer than
  a few pixels, so far water settles to a smooth mirror and does not shimmer.
  They are ``steepness`` strong in drifting gusts. This is the continuation
  of the spectrum below the swell's shortest wave, where each wave's slope is
  the same.

A style with a ``crest`` makes each swell wave a **Gerstner** wave: a point of
the sheet moves toward the nearest crest as well as up, by a share of the
wave's height chosen so that ``crest`` is the fraction of the way to vertical
that the steepest possible slope reaches. At 0 the crests are the rounded
crests of sine waves; toward 1 they narrow and the troughs widen. The
surface can fold through itself only at 1, and ``crest`` is held to 0.95.

This has these results:

- Sheets that meet stay joined. A river flowing into a lake has the same
  height as the lake along the join, because both compute the same function at
  the same place.

- You can query the surface. ``wave_height(style, x, z, when)`` and
  ``wave_normal(style, x, z, when)`` take scalars or NumPy arrays and return the
  surface's height and normal over a point of the world. Use them for
  buoyancy, a boat's waterline or a splash. They return the field the shaders
  draw: the GL vertex shader, the shadow depth program, and the Slang vertex and
  fragment stages that WebGPU and Vulkan run all read the same tables of
  constants (``OpenGLContext.scenegraph.water.spectrum``, which
  ``python -m OpenGLContext.scenegraph.water`` writes into them) and agree with
  NumPy to a few millimetres.

- With a ``crest``, a mesh vertex is drawn away from where the flat sheet put it.
  ``wave_point(style, x, z, when)`` is where the sheet's point ``(x, z)`` is
  drawn, as ``(x, height, z)``, and ``wave_height`` answers for a point of the
  world by finding the sheet's point that is under it. ``wave_fold(style, x, z, when)``
  is how pinched the surface is there, from 0 to 1.

.. code-block:: python

   from OpenGLContext.scenegraph.water import CHOPPY, wave_height

   lift = wave_height(CHOPPY, boat[0], boat[2], when=context.time)

``amplitude`` is the field's size: its heights have a standard deviation of half
of it. The surface is therefore within ``amplitude`` of its level 95 per cent
of the time, and a crest rises about half as far again above it. The
swell's own spread of wavelengths is 2.5 to 0.7 of ``wavelength``; a style that
wants a longer swell with the same detail changes ``wavelength`` and leaves
``ripple`` where it is.

Foam is drawn on the crests of ``water.traced`` sheets where the swell's
plan is pinched: where ``wave_fold`` is 0.12 and more, fully from 0.30, in the
pattern the shore's foam has. A style with no ``crest`` has none. Of ``CHOPPY``'s
surface, 15 per cent is at 0.12 or more and 0.25 per cent at 0.30 or more, so
its foam is in patches on the steepest crests; ``FLOWING`` has it on 0.4 per cent
of its surface and ``LAKE`` on less than 0.1.

.. _surfaces:

Drawing water
-------------

A lake: ``water_surface``
~~~~~~~~~~~~~~~~~~~~~~~~~

.. code-block:: python

   mesh = water_surface(x0, x1, z0, z1, level=12.0,
                        resolution=33, style=CHOPPY, on_gpu=True)

``water_surface`` builds a flat sheet over a rectangle, at height ``level``.
``resolution`` is the number of vertices along each side. For still water the
ripple is in the normals, so resolution matters little. For choppy water it
limits how much of the swell the mesh can show: a wave is drawn whole where the
mesh has four vertices to its wavelength, fades out below that and is not
drawn at two. Let :ref:`mesh_across <water-mesh-density>` choose.

A river: ``water_ribbon``
~~~~~~~~~~~~~~~~~~~~~~~~~

.. code-block:: python

   mesh = water_ribbon(course, width=8.0, style=FLOWING, lift=0.15)

A sheet has one level, so it cannot follow a river downhill.
``water_ribbon`` builds a strip along a course instead. ``course`` is an
``(N, 3)`` array of world points giving where the water runs and how high it
is there. ``width`` is the width in metres: one number, or one per point for a
river that widens downstream. The surface lies *across the flow* at every
point, so a bend in the course is a bend in the ribbon. ``lift`` raises the
surface above the course, for a course that traces the river bed rather than
the water surface.

.. _glints:

A distant river: ``water_glints``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. code-block:: python

   mesh = water_glints(course, width=8.0, spacing=60.0, style=FLOWING)

A river a kilometre away is two pixels wide and mostly hidden by trees. What
the eye sees is flashes of light from the surface between them.
``water_glints`` draws those flashes as a few small quads, in place of a full
ribbon. It is the river's far level of detail.

``spacing`` is the distance between glints, in metres. Increase it with
distance. A coarser tile also covers more ground, so a spacing that grows
with the tile's geometric error keeps the number of glints per tile roughly
constant. ``size`` is the fraction of the river's width each glint covers. The
glint positions depend on distance along the course, not on random numbers,
so a world baked twice has its glints in the same places.

.. _on_gpu:

Animating on the GPU: ``on_gpu``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

All three builders take ``on_gpu``. Without it, the wave is built into the
vertices at time ``when``. Use that for still water, or when you need the
mesh vertices to match the surface. With ``on_gpu=True``, the mesh is built
**flat** and the style is passed to the vertex shader, which displaces it:

.. code-block:: python

   mesh = water_surface(0, 200, 0, 200, level=0.0, style=CHOPPY, on_gpu=True)
   ...
   mesh.wave_time = context.time      # once a frame; nothing is re-uploaded

The mesh is uploaded once, and each frame sets only a few uniforms. Skinning
uses the same approach for a pose.

Do not use both methods on one mesh, or the wave is applied twice. ``Shape``
sets the wave uniforms for every shape it draws, turning the wave off for
shapes that are not water, so the ground beside a lake does not ripple.

The vertex stage is 40 waves a vertex: on a Radeon 8060S 440,000 vertices of waved sheets add about 1 ms of GPU time to a frame on GL (2 to 3 ms a million
vertices), and a sheet's draw sets the same uniforms it did, a few more.

The shadow depth program applies the wave too, so moving water casts the
shadow of its displaced shape. A mesh built without ``on_gpu`` has the wave in
its vertices, drawn to the limit of the mesh's own spacing.

.. _water-mesh-density:

How finely to mesh a sheet
~~~~~~~~~~~~~~~~~~~~~~~~~~

A sheet is meshed once across its whole area, so no single vertex count suits
both a pond and a lake. ``mesh_across(side, style)`` returns a vertex count
for a sheet ``side`` metres across, based on the *shortest wave of the swell*,
which is ``SWELL_SHORTEST`` (0.7) of the style's ``wavelength``:

- ``MESH_PER_WAVE`` (4) samples per wavelength of that wave, so the vertices
  are ``0.7 * wavelength / 4`` apart or closer;
- at most ``MESH_LIMIT`` (33) vertices across, because a sheet is one draw and
  its size counts in the frame and in the file of a baked world;
- at least ``MESH_FLOOR`` (9) vertices across for any style with a non-zero
  amplitude.

A wave that the mesh samples fewer than four times is not drawn whole. The
vertex shader fades it out as the samples fall from four a wavelength to two,
and draws none of it below two, because a wave sampled too coarsely aliases to
a longer wave that is not in the field. The mesh's vertex spacing is
``mesh.wave_spacing``, which the builders set and the shaders read; 0 draws
every wave. ``wave_height`` and ``wave_normal`` take ``spacing`` too, for a
caller that wants the surface a coarse sheet draws, and return the whole field
without it.

So a sheet at the budget's limit carries the whole swell to a side of
``(MESH_LIMIT - 1) / MESH_PER_WAVE * 0.7 * wavelength``: 28 m for ``LAKE``, 39 m for
``CHOPPY`` and 6.2 m for ``BREEZE``. A wider sheet draws the longer waves of the swell and
leaves the shorter ones to the ripple, which is the same at any mesh
density. A world with a lake wider than that draws it in tiles, finer near the
camera than far from it. Tiles that meet agree where their vertices meet, and
the waves a coarser tile leaves out are the shorter ones, which are smaller
than a pixel at the distance where the tile is coarse.

The fine ripple is not in the mesh. The fragment shader's ``waveRipple`` tilts
the surface normal, so the glitter looks the same at any mesh density and the
mesh only needs to carry the swell. The ripple is sixteen waves, with
wavelengths from 0.3 to 2 times the style's ``ripple`` and headings spread
around the compass, so no two repeat together and the surface does not tile.
On moving water each wave travels at the speed a real water wave of its
length does, sqrt(g/k), so long waves outrun short ones and the glitter changes
as it travels; still water's ripple does not move.

The ripple's strength varies across the surface in gusts. Two long, slow
trains, 23 and 37 times the ``ripple`` length, vary it from a tenth of
``steepness`` in the calmest patch to 1.6 times it in the gustiest, and drift
at 0.6 of the style's ``speed``. A ripple of one strength everywhere looks
like a texture laid over the water.

Each wave also fades with the size of the pixel it lands in: it fades out as
its wavelength falls from four pixels to two, measured per fragment from the
derivative of the surface position. Far water is therefore a smooth mirror,
not a grid. ``wave_normal`` returns the unfiltered field.

.. _water-reflection:

What it reflects
~~~~~~~~~~~~~~~~

Water reflects the scene standing around it: the far bank, a jetty, a fire on
the shore. Water is one of the engine's :doc:`planar reflections
<reflections>`: each sheet in view is a mirror, drawn through the camera
mirrored in its plane, and read pushed by how far the ripple and swell tilt
the surface from flat. Where nothing was mirrored -- the sky -- it reflects the
environment probe. Water's Fresnel weights both, so the reflection is faint
looking straight down and strong across the surface at a glance.

Nothing has to be asked for: any geometry with a ``waveStyle`` is water, and
water is a mirror whatever its material. ``water_material()`` and the ``water``
hook give the material ``reflector.WATER``, redrawn every frame with the
ripple's distortion; a lake of one's own is ``WATER.varied(...)``.
``ContextDefinition.planarReflections`` (env
``OPENGLCONTEXT_PLANAR_REFLECTIONS``) switches every reflection off, water's
included, and the budget it draws within is :doc:`reflections`'.

Its limits, beside the reflections' own:

- Transparent things -- particles, glass -- are not in the reflection.
- A camera under the surface gets none: it is looking up through the water.

A frame with water draws the mirror view into the reflection atlas first and sends it to the GPU before it records the
viewer's view (:doc:`reflections`). On a Radeon 8060S at 1280 by 720, a 200 m lake seen to the horizon with three shapes on its
far shore takes 1.98 ms a frame on GL, 1.61 ms of it CPU, and a 3 m wide river 1.56 ms. The same lake takes 1.49 ms
on WebGPU and the river 1.51 ms.

.. _water-traced:

Traced water
~~~~~~~~~~~~

On an ``api='vulkan'`` context whose device has ray queries over a table of textures, ``water.traced`` (env
``OPENGLCONTEXT_RAY_WATER=1``, off by default) draws each sheet in a pass of its own once the opaque surfaces are lit
(``shaders/slang/water.slang``, ``passes/device/tracedwater.py``). The sheet's vertices are moved by the wave field as before, and each pixel
of it in front of the opaque depth takes its colour from:

- What is under it. The lit opaque picture is read where the view ray bends at the surface (``refract``, at the ``ior`` of
  the water's material, 1.33), unless that point is in front of the water or off the screen. The picture is then mixed with the
  medium's own colour by Beer-Lambert absorption over the distance along the view ray from the sheet to the surface behind it: the
  ``Medium``'s ``visibility`` (``MEDIA['water']``) is the distance in which green falls to a fiftieth, red goes sooner, and ``color`` is
  what deep water becomes, as a multiple of the light that arrives at it. Water over open sky is the medium's colour.
- What it reflects. A ray along the reflection of the rippled normal is traced against the frame's ray scene. A point of
  the scene that was on the screen a frame ago takes the colour it had there, and any other is shaded where the ray meets it with
  its material, the environment light and the frame's lights, as :ref:`traced reflections <vulkan-ray-reflections>` do. A ray that leaves
  the scene reads the environment. The reflection is one ray a pixel at the rendered size, along the normal the ripple gives, so
  the ripple breaks it up as it does a real one. The sheets' rays are drawn first and traced by a compute pass, whose result the
  sheet's shading reads (:ref:`guide-media-water`).

  With the definition's ``water.reflectionShare`` (``OPENGLCONTEXT_WATER_REFLECTION_SHARE``) at 4, one pixel of each 2 by 2 quad traces the ray and
  the other three take its reflection: the pixel is the one the frame's number names, so the four pixels of a quad take turns, and a quad whose
  named pixel is not covered by the sheet takes the next that is. The reflection then has the detail of every second
  pixel along each axis. 1, the default, traces a ray for each pixel.

  ``water.reflectionReach`` (``OPENGLCONTEXT_WATER_REFLECTION_REACH``) is the length of the reflection ray in metres. What lies further
  is not met, and the ray reads the environment as a ray that leaves the scene does. 0, the default, is the reach of the frame's other
  rays, 10 km.

  ``water.reflectionRipple`` (``OPENGLCONTEXT_WATER_REFLECTION_RIPPLE``) is the normal the ray follows. ``traced``, the default, is the
  normal the ripple gives each pixel. ``shaded`` is the swell's normal, which neighbouring pixels share, so their rays cross the scene
  together; the ripple then moves where a hit that was on the screen a frame ago is read, to the point at the hit's distance along the
  rippled direction, and a ray that meets nothing reads the environment along the rippled direction. A hit shaded where the ray meets it
  shows the swell's distortion and not the ripple's.

  ``water.reflectionScale`` (``OPENGLCONTEXT_WATER_REFLECTION_SCALE``) at 0.5 traces the reflection in a pass of its own at half the water
  pass's width and height, one ray for each 2 by 2 pixels, before the sheet is shaded. Those rays follow the swell and the ripple's
  waves that are 8 or more of the water pass's pixels long, and each texel keeps the distance to what its ray met. A pixel of the
  sheet reads that distance from the four nearest texels the sheet covers, takes the point its own rippled ray reaches at that
  distance, and reads the colour where the half-size reflection shows that point, up to 48 pixels away. The ripple's shorter waves
  so move what each pixel reads as they would move its own ray. A pixel whose texels met nothing reads the environment along its own
  rippled direction. Texels the sheet did not cover are left out, so that what stands beside the sheet does not bleed into its
  reflection. What the water reflects has the detail of every second pixel along each axis: far reflections, seen at a glance, are
  softer than at 1, and a short wave that would turn a pixel's ray past the edge of what its neighbours' rays met reads what they met.
  The water's passes then take about half the GPU time they take with a ray for each pixel (2.3 ms against 4.7 at 3840 by 2160 over the showcase's quay, on a Radeon 8060S).
  ``water.reflectionShare`` does not apply then. 1, the default, traces a ray for each pixel.
- Fresnel's equation weighs the two: about 2 per cent of the light is reflected looking straight down and most of it across the
  surface at a glance.
- The highlights of the frame's lights on the rippled surface, each with a ray toward it where the light casts a traced shadow, and
  the light they give the medium.
- Caustics on what is under the water: the sun (the first directional light) is bent by the swell and ripple of the sheet, and
  the light a point of the bed receives is that of a flat sheet divided by the area its patch of the surface has become, so crests
  gather it into bright patterns that move with the waves. They are weighted by the style's ``caustics`` and fade with the water's
  depth, and a point the sun does not reach, by a traced shadow, has none. The sun's shadow on the bed is read from the frame's
  shadow mask (:ref:`vulkan-ray-shadows`) where the frame has one, and traced by the sheet where it has not.
- Foam where the water is shallower than 0.3 m, which is where the sheet meets the quay, a hull or a post: a pattern 0.4 m across that
  drifts with the surface and thins with depth, lit by the environment and the lights. The same pattern is drawn on crests that are pinched
  (:ref:`water-wave-field`).
- The body of the water, from the style when it has one (:ref:`water-body`): the colour its own light has, the distance it is seen
  through and the multiple of that attenuation each of red, green and blue suffers.
- Films on the surface (:ref:`water-films`): oil slicks, floating litter and foam in lines along the current.

The result replaces the picture under the sheet, so the sheet is opaque to what is behind it and no blended draw is involved. The
water material's colour, transparency and planar reflector do not take part; its roughness and index of refraction do.

With the option on:

- The sheet is no planar mirror, so a frame draws no mirror view for it: the second walk of the scene that
  :doc:`reflections <reflections>` make for a sheet in view, and the copy of its result into the atlas, are not made. Mirrors that are
  not water are drawn as before. Water that a mirror view or a zone probe sees is drawn blended and reflects the environment.
- The sheet casts no shadow. The light that reaches what is under it is what the opaque surfaces were lit with.
- The screen-space passes that follow the water (ambient occlusion, bounce light, screen-space and traced reflections) trace nothing for the
  pixels the sheet covers and leave their colour as the sheet made it: the sheet writes surface class 0 into the G-buffer there, which holds
  the bed under the water. The bed seen through the water is the lit picture before those passes.
- The frame is drawn as linear HDR (``bloom``'s target), since the pass reads and writes that picture.

Its cost, on a Radeon 8060S through Mesa at 3840 by 2160 drawn from 1920 by 1080 (``quality.temporalAA='taau'``, ``quality.renderScale=0.5``) with
traced shadows, reflections and occlusion on: the canal of ``oglc-water-demo`` takes a median 10.9 ms a frame with no water, 12.1 to
12.7 ms with its water traced and 17.9 to 19.1 ms with it blended and planar-mirrored (two runs of 300 frames each). The caustics add less
than the runs differ by, a few tenths of a millisecond. In the walk of the ``opengl_towns`` fantasy city at dusk along its river at
15 m/s, the mean is 77.7 frames a second with the option off and 82.7 with it on, which no longer draws the river's mirror view.

The wave field's share, measured as the GPU time of the water pass on a Radeon 8060S over a 9 by 9 field of 28 m sheets (33 vertices across each)
seen to the horizon at 3840 by 2160 with no upscaling, median of 200 frames: ``LAKE`` takes 3.8 ms and ``CHOPPY`` 4.6 ms with the style's ``caustics`` at
0.5, and ``LAKE`` 1.8 ms with them at 0. The caustics read the curvature of the swell's and ripple's heights in closed form, one evaluation of each
sum a pixel; the ripple's 16 waves are 0.3 ms of the rest.

Its limits:

- A frame of several views or an X3D layer stack draws its water blended, as with the option off.
- A camera under the surface sees no sheet. Fog from :func:`~OpenGLContext.scenegraph.water.submersion.submerge` still applies.
- The picture under the water is read from the screen. Where the bent ray lands off the frame, or on something in front of the
  sheet, the picture at the pixel's own place is read instead.
- Skinned meshes, water and other shapes moved in their vertex stage are not in the ray scene, so they are not reflected, and a sheet
  does not reflect another.
- The medium is ``MEDIA['water']`` for every sheet; changing its fields changes them all.
- Temporal anti-aliasing reprojects a pixel of the sheet with the motion of the opaque surface under it, as it does for a blended sheet.

.. _water-body:

The body of the water
~~~~~~~~~~~~~~~~~~~~~

Where a style has a ``bodyVisibility`` above 0, a sheet of that style is traced with its own body in place of the ``water``
:class:`~OpenGLContext.scenegraph.water.medium.Medium`: a canal and a lake in one world can be different waters.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Field
     - Unit
     - Default
   * - ``bodyVisibility``
     - metres in which green falls to a fiftieth over a surface seen through the water; 0 leaves the medium's visibility and colour
     - 0.0
   * - ``bodyColor``
     - linear colour the water's own scattered light has, as a multiple of the light that arrives at its surface
     - (0.004, 0.022, 0.030)
   * - ``bodyAbsorption``
     - the multiple of the attenuation that red, green and blue suffer; clear water takes red soonest
     - (1.0, 0.55, 0.4)

A silty canal with a ``bodyVisibility`` of 1.2, a ``bodyColor`` of ``(0.012, 0.013, 0.005)`` and a ``bodyAbsorption`` of
``(0.75, 0.5, 1.15)`` takes the blue out of what is under it within a metre and closes to a green-brown. ``bodyColor`` is scaled by the sun
and the sky that reach the surface: it is a fraction of that light, so the colour of water in sun is brighter than in the shade of a bridge. The light has a floor of
0.25 of a white diffuse surface's (0.5 for the films), the share the surroundings give back where the sun does not reach, so shaded water is not black.

.. _water-films:

Films on the surface
~~~~~~~~~~~~~~~~~~~~

``oil``, ``litter`` and ``scum`` are how much of the surface wears each film, 0 for none to 1. They are functions of the sheet's
world position and the time, so sheets that meet agree along their seam, and they drift with the style's ``flow``. Each fades where
a pixel is wider than its pattern, so they are not seen from far off.

- ``oil`` is slicks 5 m across, drawn out along the wind. A slick calms the ripple it lies on and reflects in the colours of a thin
  film, which change with the film's thickness and the angle it is seen from.
- ``litter`` is floating leaves, flecks of paper and bits of foam, 5 to 10 cm long, one at most in each 16 cm cell of the world's grid, lit by
  what arrives at the surface. They gather in patches several metres across and leave clear water between them; ``litter`` widens the patches.
- ``scum`` is foam in lines along the wind about 1.3 m apart that bend with the current, broken into stretches a few metres long and flecked, 3 to 13 cm wide.

A film does not know where an obstacle is, so what collects against a wall or a pier is geometry in the scene: floating shapes at the
water's level. The cost is in the measurements of the bridge scene of openglcontext-raytrace-demo.

.. _media:

Being in the water: media and volumes
-------------------------------------

A ``Medium`` describes one substance from the inside. Three are predefined.
The values are chosen for games; no standard specifies them:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Name
     - ``visibility``
     - ``muffle``
     - ``harm``
   * - ``water``
     - 9 m
     - 0.75
     - 0
   * - ``slime``
     - 4.5 m
     - 0.85
     - 12 health per second
   * - ``lava``
     - 2 m
     - 0.90
     - 32 health per second

- ``visibility`` is the distance, in metres, over which the view fades to the
  medium's ``color``.
- ``color`` is in **linear** RGB. The fog blends in linear HDR before tone
  mapping, so the colours are much darker than water looks from above. Water
  *absorbs* light from what is behind it. A pale, long-range fog would look
  like haze in air.
- ``muffle`` is how much of the sound mix's high frequencies is removed, from
  0 to 1. The predefined values stay below 1, because complete silence sounds
  like a fault.
- ``harm`` is damage per second, for a game to apply.

A ``Medium`` is a scenegraph node with ``name``, ``color``, ``visibility``,
``muffle`` and ``harm`` fields. The substances are in the ``MEDIA`` dictionary
in ``OpenGLContext.scenegraph.water.medium``, keyed by name. A volume names
its substance, and every volume naming ``'lava'`` is inside the one
``MEDIA['lava']`` node, so changing that node's fields changes lava
everywhere. To add a substance, add a ``Medium`` to the dictionary:

.. code-block:: python

   from OpenGLContext.scenegraph.water import MEDIA, Medium

   MEDIA['acid'] = Medium(name='acid', color=(0.02, 0.05, 0.0),
                          visibility=3.0, muffle=0.8, harm=20.0)

A name that is not in ``MEDIA`` is treated as water (``UNKNOWN``), not as dry
air.

Where the water is
~~~~~~~~~~~~~~~~~~

.. code-block:: python

   from OpenGLContext.scenegraph.water import Volume, Volumes

   volumes = Volumes([
       Volume.below(minimum=(-40, -40), maximum=(40, 40), level=2.0, depth=30.0),
       Volume(minimum=(10, -8, 10), maximum=(14, -4, 14), medium='lava'),
   ])
   volumes.medium_at(point)               # 'water', 'lava' or '' for dry air

A ``Volume`` is an axis-aligned box in world metres. ``Volume.below`` makes the
box under a water level. The boundary counts as inside, so a body exactly at
the waterline is in the water. A ``Volume`` is a node whose ``minimum``,
``maximum`` and ``medium`` fields are the box and what fills it; the corners
are world coordinates wherever the node is held.

Where boxes overlap, ``medium_at(point, rule=...)`` chooses the result:

- ``'worst'`` (the default) returns the most harmful medium, for a body half in
  a pool and half in the lava beneath it;
- ``'smallest'`` returns the medium of the smallest box. Use it when the boxes
  are the bounds of a spatial partition, such as BSP leaves or tiles.

Putting the camera under water
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. code-block:: python

   from OpenGLContext.scenegraph.water import medium_fog, submerge

   self.fog = medium_fog()                       # once, bound into the scene
   ...
   name = submerge(self, volumes, self.platform.position)   # once a frame

``medium_fog()`` returns a :ref:`Fog <fog>` node that starts switched off.
Call ``submerge`` once a frame with the viewer's position. It sets the
context's ``fog`` to the medium's colour and visibility, and sets the audio
engine's whole-mix :ref:`muffle <audio-muffle>` to the medium's ``muffle``. It
returns the name of the medium, or ``''`` for dry air, so the caller can report
it or apply ``harm``. Because the effect is fog with depth, not a coloured
overlay, nearby objects stay clear while distant ones fade.

Every part is optional:

- ``volumes`` may be ``None``, for a world with no water.
- A context with no ``fog`` attribute gets no fog change.
- On a machine with no sound, the audio device is not opened just to muffle
  silence.

``volumes`` can be any object with a ``medium_at(point)`` method. A game whose
water comes from a BSP's content flags can pass its own object, with no
conversion.

.. _water-demo:

Demo
----

``python tests/tutorials/world/water_demo.py`` shows three of the named styles side by side over
one bed, with a ``water_ribbon`` running behind them along a course that drops
from one end to the other. Each pool holds a grid of floats placed on the
surface with ``wave_height`` once a frame, so you can see the scale of the
waves. Over one pool, ``STILL`` (left) is flat, ``FLOWING``
(middle) typically spans 0.9 m from trough to crest, and ``CHOPPY`` (right)
1.5 m. Every sheet is built with ``on_gpu=True``, so a frame costs five
``wave_time`` writes (the three pools, the lake and the river) and no
uploads. Behind the river is a 180 m ``LAKE``,
meshed by ``mesh_across``, which stops at its limit of 33 vertices across a
sheet that wide: the lake draws flat, with its ripple in the normals. The
demo runs with ``OPENGLCONTEXT_SHADOWS=0``.

Keys:

- :kbd:`v` moves the camera under the middle pool, and prints the medium
  ``submerge`` found as the camera crosses the surface:

  .. code-block:: text

     medium under the camera: water
     medium under the camera: air

- :kbd:`h` prints the ``wave_height`` at each pool's centre:

  .. code-block:: text

     STILL    surface at +0.000 m (t=0.05s)
     FLOWING  surface at -0.009 m (t=0.05s)
     CHOPPY   surface at -0.339 m (t=0.05s)

- :kbd:`d` switches the lake between the mesh ``mesh_across`` returns and one
  with its ``limit`` raised far enough to carry the whole swell, and prints how
  much of the swell each draws:

  .. code-block:: text

     lake 180 m across, as mesh_across meshes it:   33 vertices, draws 0% of its swell
     lake 180 m across, with the limit raised:     204 vertices, draws 100% of its swell

A minimal application with a body of water, and a check for whether the
camera is in it:

.. code-block:: python

   import time

   from OpenGLContext.scenegraph.basenodes import Shape, sceneGraph
   from OpenGLContext.scenegraph.water import (
       CHOPPY, Volume, Volumes, medium_fog, submerge, water_surface,
   )

   # Built once: 80 m square at sea level, meshed 65 x 65, moved by the card.
   sheet = water_surface(-40, 40, -40, 40, level=0.0, resolution=65,
                         style=CHOPPY, on_gpu=True)
   lake = Shape(geometry=sheet, appearance=sheet.appearance)
   scene = sceneGraph(children=[lake, medium_fog()])

   # Where the water is, for a body that may end up inside it.
   volumes = Volumes([Volume.below(minimum=(-40, -40), maximum=(40, 40),
                                   level=0.0, depth=30.0)])
   start = time.monotonic()


   def step(context):
       """Once a frame: move the surface, and put the camera in or out of it."""
       sheet.wave_time = time.monotonic() - start
       return submerge(context, volumes, context.getViewPlatform().position)

.. _authoring:

Authoring water in a model
--------------------------

An artist can also mark water in the model. Give the lake's material a custom
property called ``OGLC_hook`` and export it, and the surface loads moving
(:doc:`specification <extensions/OGLC_hook>`). The
``water`` kind is built in, so a tagged file opens in ``oglc-view`` as water
with nothing registered.

.. code-block:: javascript

   OGLC_hook = {"kind": "water", "style": "choppy", "depth": 6.0}

In Blender this is a custom property on the material, exported with
**Include ‣ Custom Properties** ticked; Blender 4.x needs no add-on for it.
The add-on in ``tools/blender/oglc_hook`` is the other way to author it: an
**Engine Hook** panel with a field for each parameter below, which writes the
extension form on export. ``OGLC_hook = "water"``, the kind on its own, is a
pond. :ref:`Engine hooks <hooks>` describes the mechanism, including how to
tag a node rather than a material and how to register a kind of your own.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Parameter
     - Default
     - Meaning
   * - ``style``
     - ``still``
     - ``still``, ``breeze``, ``flowing``, ``choppy`` or ``lake``, or an
       object naming one as its ``style`` and overriding any ``WaterStyle``
       field (``amplitude``, ``wavelength``, ``speed``, ``steepness``,
       ``ripple``, ``flow``): ``{"style": "breeze", "ripple": 0.3}`` is a finer
       ruffle. An unknown name draws a pond and logs a warning.
   * - ``material``
     - ``keep``
     - ``keep`` shades the surface with the material in the file. ``engine``
       uses ``water_material()`` instead.
   * - ``medium``
     - ``water``
     - ``water``, ``slime`` or ``lava``: what being inside it is like. Lava is
       this kind with another medium and another material. A name ``MEDIA``
       does not hold is water, with a warning.
   * - ``depth``
     - ``0.0``
     - How far below the surface the body reaches, in metres, at least 0. A
       surface has no thickness, so a sheet with no ``depth`` bounds a box
       that nothing is inside except exactly at the waterline.

A value that is no finite number is logged once and left at its default. A
written-out style's ``amplitude`` and ``steepness`` are at least 0 and its
``wavelength`` and ``ripple`` at least a centimetre (``STYLE_RANGES`` in
``scenegraph.water.gltf``).

Each tagged primitive becomes one ``WaterBody`` in
``scene.hook_data['water']``: the mesh whose wave a frame advances, the style
it moves with, and the ``Volume`` it fills, in world metres around that copy
of the surface. The style is the primitive's own copy of the one it names, so
changing a loaded model's water changes neither ``CHOPPY`` nor another model. Two nodes sharing one tagged mesh are two bodies of water,
each with its own box.

.. code-block:: python

   scene = gltf.load_gltf("valley.glb")
   volumes = Volumes([body.volume for body in scene.hook_data.get('water', ())])
   ...
   submerge(self, volumes, self.platform.position)   # once a frame

The card holds the wave field, but something has to set the time.
``scene.advance(seconds)`` moves every body's surface and returns whether
anything changed. The viewer calls it from its idle; a game driving its own
loop calls it itself. A scene of still ponds returns ``False``, since their
ripple is in the normals and nothing needs redrawing.
``oglc-view --anim-time SECONDS`` holds the water at that time, as it holds the
animation, so a capture of a tagged lake is the same frame on every run.

The wave moves the sheet's vertices, so model the surface as a grid rather
than a single quad: a grid with a vertex every 30 to 50 cm moves as water,
while a four-cornered plane only tilts at its corners. Give the shore a bank
steeper than the swell is high, or the troughs uncover it and the crests
flood it.

``tools/blender/demos/lakeside.glb``, in a checkout of the OpenGLContext
repository (``tools/`` is not in the installed package), is a world authored
this way, built by
``tools/blender/demos/lakeside.py`` with the add-on's panel: a lake whose
material is tagged ``{"kind": "water", "style": "breeze", "depth": 2.0}`` in a
grass basin, with a jetty, a brazier and a campfire tagged as
:ref:`particle effects <authored-particles>`.
``oglc-view tools/blender/demos/lakeside.glb`` opens it through its own camera.

.. _water-demo-traced:

Demo: a canal at dusk
---------------------

.. figure:: images/demos/water_demo_canal.jpg
   :alt: A canal at dusk between cobbled quays, with a stone arch bridge strung with coloured bulbs, brick houses with lit windows, a lamp on the quay and a moored boat, all reflected in rippled water

   ``oglc-water-demo`` (from ``openglcontext-raytrace-demo``): the canal at dusk, drawn at 1280 by 720 on a software Vulkan device with the traced options on.

.. figure:: images/demos/water_demo_boat.jpg
   :alt: A moored boat with a teal hull and a lit cabin beside a bridge, a white foam line where the hull meets the water

   The moored boat: foam at the waterline, the lit windows and the bridge's arch in the water.

``oglc-water-demo``, a command of ``openglcontext-raytrace-demo``, opens a stone-walled canal at dusk on ``api='vulkan'``: cobbled quays over walls of dressed stone, brick houses
with lit windows, a stone arch bridge strung with coloured bulbs, lamps along the quays and a moored boat with a varnished hull, a cabin and
a lantern. The scenery is ``openglcontext_raytrace_demo.harbour``, built from :mod:`~OpenGLContext.scenegraph.surfaces` with the boat's hull
lofted as a ``Geometry``; the sheet is a ``water_surface`` of a ``BREEZE`` style that the boat floats on, bobbing and rolling with the
wave field (``wave_height`` and ``wave_normal``). The lights are the moon, four lamps, two coloured lights on the bridge and the
boat's lantern: the eight a frame carries.

.. code-block:: console

   $ oglc-water-demo
   $ oglc-water-demo --size 1280x720 --no-ray-water

Walk with the arrow keys. The keys switch what draws the scene: ``w`` the water between traced and blended and planar-mirrored,
``r`` the traced reflections, ``s`` the traced shadows, ``t`` temporal anti-aliasing and ``c`` a calm canal and a choppy one.

Limits
------

- No fluid simulation. The wave field is analytic (a spectrum of waves summed at
  each point), so it is cheap to evaluate and gives the same surface on every
  run. Water does not find its own level or pour.

- No physics body. Buoyancy and drag code can read ``wave_height``; the object
  being moved decides what to do with it.

- Blended water does not refract what is behind it. It is a :doc:`PBR <pbr>`
  material with an index of refraction of 1.33, which sets its reflectance;
  the bed shows through its transparency undisplaced. :ref:`Traced water <water-traced>` refracts it.

- A volume is a box. To give a sloping river a medium, cut it into several
  boxes.

- The shoreline is where the mesh meets the ground. Nothing blends the edge,
  and a sheet that ends inside a hill shows its edge.
