.. _showcase-assets:

Showcase assets
===============

.. rst-class:: introduction

``OpenGLContext.bin.showcase.assets`` is a library of ready-made scene content for the Vulkan showcase scene
(:doc:`vulkan`): cars, palms and trees, pedestrians, street furniture and signs, each a function that returns a node.
The meshes and the textures are made in code, so the library has no data files and works offline.

Calling a function
------------------

.. code-block:: python

   from OpenGLContext.bin.showcase import assets
   from OpenGLContext.bin.showcase.assets import cars, props, vegetation

   car = cars.car('lowrider', paint='#8a1c2b', underglow='#20ff60')
   car.translation = (4.0, 0.0, -2.0)
   lamp = props.street_lamp(height=8.5)
   scene.children.extend([car, lamp, vegetation.palm(seed=3)])

Every function returns an ``Asset``, a ``Transform`` in metres with y up. Its origin is on the ground at the middle of
the footprint and its front faces -Z, so a car's nose points toward -Z and rotating the asset about y turns it
to the direction it faces. An asset has

* ``lights`` - the ``SpotLight`` and ``PointLight`` nodes it contains. ``named`` holds them by role
  (``'headlamp.left'``, ``'luminaire'``).
* ``named`` - every named part, as the transform that moves it. ``car.wheels`` lists the four wheel transforms of a car,
  which turn about their own x axis.
* ``bounds`` and ``size`` - the two corners of its box in its own space, and the extent of the box.
* ``triangles`` - its triangle count.
* ``material_names`` - the names of the materials it is drawn with. A scene that marks surfaces wet picks them by name:
  ``neon:*``, ``emit:*`` and ``lens:*`` are light sources and are left dry; ``glass.*`` is glass.

What an asset shares
~~~~~~~~~~~~~~~~~~~~

The meshes of an asset are made the first time its kind is asked for, with the arguments that shape it (a car's kind
and paint colour, a palm's seed and height). Each later call makes new nodes that share those meshes and the
registry's ``Appearance`` nodes, so any number of cars of one kind are one geometry and one appearance and the renderer
draws them in a batch. Opaque meshes are marked ``static`` and live in the Vulkan pass's pooled store
(:ref:`vulkan-static-store`); blended ones (glass) are drawn in the blended pass. Lights are new nodes for
each asset, as a light is placed and switched by the scene.

Materials
---------

``assets.materials`` is the registry the assets are dressed from. ``materials.appearance(name)`` is a shared
``Appearance``, ``materials.material(name)`` its ``PhysicalMaterial`` (whose ``DEF`` is the name) and
``materials.names()`` the registered names. A name with a colour in it is made on demand: ``paint:#c8102e`` is
clear-coated enamel, ``enamel:#d8c020`` enamel on steel with grime, chips and rust, ``plastic:#3050a0`` moulded plastic,
``neon:#ff2030`` and ``emit:#ffb060`` emissive surfaces, ``lens:#ff1010`` a lamp lens. ``materials.register`` and
``materials.image_material`` add materials of one's own.

The textures are made with NumPy and PIL when a material is first used: painted steel with rain streaks, edge wear and rust,
galvanised steel with its zinc spangle, rubber with moulded lettering, concrete and asphalt, bark, and the alpha-cut pictures of
fronds, leaves and grass. They repeat seamlessly where they are meant to tile.

Contact sheets
--------------

.. code-block:: console

   $ python -m OpenGLContext.bin.showcase.assets.sheet "cars.car('lowrider', paint='#9c1c2a')" -o car.png
   $ python -m OpenGLContext.bin.showcase.assets.sheet --family props -o props.png

``sheet`` renders an asset, or a list of them set side by side, from three cameras: a close three-quarter view at
about 3 m, a front view, and a distant view at 25 m. Each is 1280 by 720 on the software Vulkan device with traced
shadows, reflections and occlusion, and the three are stacked in one PNG.

.. _showcase-scene:

The showcase scene
==================

.. rst-class:: introduction

``oglc-showcase`` is a petrol station at dusk beside a damp road, with a skyline of lit towers in haze. It runs on
``api='vulkan'`` with ``emissiveLights``, ``volumetricFog``, ``weather``, traced shadows, reflections and occlusion, bloom and
temporal upscaling on together, and is built from this package's own pieces and the library above.

.. figure:: images/demos/showcase-hero.jpg
   :alt: A petrol station at dusk seen from above: a sloped canopy edged by a red neon tube, a lattice mast carrying a tyre and a neon arrow, cars, people, palms and a skyline

   The crane shot (``hero``) of ``oglc-showcase``.

.. code-block:: console

   $ oglc-showcase
   $ oglc-showcase --size 3840x2160 --render-scale 0.5 --path hero --loop
   $ oglc-showcase --at walk:5 --rain

What is in it
-------------

* The ground is concrete in slabs with expansion joints, tyre marks, oil, cracks and a repair, laid as patches over a height
  function that falls 0.4 per cent toward the road and holds five shallow dishes; two trench drains with bars; kerbs with chamfers, a
  gutter and two dropped driveways; an asphalt road crowned at the middle, with a dashed centre line that continues across its patches,
  zebra crossings, arrows, tar and manhole covers. Every map is made in code (``textures.py``) for the place it is laid.
* The station is a canopy of 30 by 11 metres on eight round columns whose underside carries 14 recessed light panels and whose front
  edge carries a red neon tube in an aluminium channel above a second, amber one; the shop has a glazed front lit from inside, a name in
  channel letters and a roof with air-conditioning units, vents, a dish and a water tank; the tyre shop has a half-raised roll-up
  door, a painted sign lit by two lamps and stacks of tyres; there are two pump islands.
* A lattice mast of tubes (four legs, rings and alternating diagonals, platforms, a ladder and conduit) carries a giant tyre (a torus
  with cut tread blocks, lettered sidewalls, a wheel with five spokes, an amber bead and two spot lights) and a neon arrow with
  chrome-returned channel letters (:ref:`text-channel-letters`) and a service door; a price totem repaints its digits on the ``p`` key.
* The air is a ``Fog`` that ``volumetricFog`` scatters the nearest 16 of the frame's lights in; the sky is a generated panorama
  (:func:`~OpenGLContext.scenegraph.dusksky.dusk_panorama`) that lights the scene; ``Weather`` makes the ground damp with a few puddles,
  and ``r`` starts rain.
* Fourteen towers 300 to 800 metres out have a window picture of their own, neon crowns and aircraft lamps, and 150 lower blocks lie
  between them and the site.
* Cars, people, palms, lamps, poles with wires, traffic lights, a shelter and the rest are the assets above, placed by
  ``Showcase._populate``; two cars drive the road on ``TimeSensor`` and ``PositionInterpolator`` routes.

Lights
~~~~~~

The scene has more than 200 lights: its light nodes (the street lamps, the spot lights over the tyre and the tyre shop, the cars'
headlamps) and the lights ``emissiveLights`` makes of its glowing shapes, each one a shape of its own: the neon tubes, the 14 canopy
panels, the shop windows, the sign letters, the lamps' luminaires. ``Showcase.light_counts()`` gives the numbers. A shape under the
emissive threshold (the tower windows, the aircraft lamps) glows and lights nothing.

Keys
~~~~

``r`` rain, ``w`` dry, damp or wet surfaces, ``f`` the fog, ``[`` and ``]`` its density, ``n`` dusk, late dusk or night, ``e`` the
emissive lights, ``s`` ``g`` and ``o`` the traced shadows, reflections and occlusion, ``l`` the street lamps, ``t`` the temporal
mode, ``p`` the prices. ``1``, ``2`` and ``3`` play the crane, walk and drive camera paths of 20 seconds each
(``OpenGLContext/bin/showcase/paths/*.json``, :ref:`viewer-camera-path`) and ``0`` stops one. ``--at hero:6`` holds the camera at
second 6 of a path for a still, ``--loop`` repeats a path, and ``--no-rays``, ``--no-fog``, ``--no-emissive``, ``--no-weather``,
``--no-traffic``, ``--emissive-threshold`` and ``--exposure`` change what is drawn.

Building for the pass
~~~~~~~~~~~~~~~~~~~~~

Every shape the scene makes is a static ``PBRMesh`` marked ``unique``, which the Vulkan pass keeps in its pooled store
(:ref:`vulkan-static-store`); a mesh that is not unique is looked up among the others for one to share, and is not pooled.
``build.Kit`` gathers the pieces of a building by material into one shape each, except for glowing materials, whose pieces each
stay a shape so that each is a light. ``flatten.flatten`` merges the opaque meshes of the placed assets by material into cells of
64 metres and takes them out of the assets. The cars that drive are not static: a moved static shape is held again each frame, which
makes the pass walk every shape each frame.

Cost
~~~~

At 3840 by 2160 drawn from 1920 by 1080 (``temporalAA='taau'``, ``renderScale=0.5``) on a Radeon 8060S through Mesa, with all the features
on, ``oglc-showcase`` plays the crane path at the frame times in the table; the graphics card was shared with other work, so the
figures are a ceiling.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Features
     - Mean frame (ms)
     - Frames a second
     - CPU a frame (ms)
   * - all
     - SHOWCASE_ALL_MS
     - SHOWCASE_ALL_FPS
     - SHOWCASE_ALL_CPU
   * - no emissive lights
     - 22.4
     - 44.6
     - 20.7
   * - no emissive lights, fog, rays or weather
     - 19.7
     - 50.9
     - 18.8

The emissive lights cost about 19 ms of a frame at 223 lights, and 8 ms where ``--emissive-threshold 12`` leaves only the neon and the
lamps as lights; the traced shadows, reflections and occlusion add under 1 ms at this size. The remaining CPU time is the pass
recording about 200 draws in 80 render passes.
