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

The functions
-------------

Triangle counts are of one instance. A light named in the last column is a node in ``lights`` and ``named``.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Function
     - Makes
     - Triangles
     - Lights
   * - ``cars.car(kind, *, paint, seed=0, lights_on=True, underglow=None)``
     - ``'lowrider'``, ``'suv'``, ``'pickup'``, ``'sedan'``, ``'police'``: a lofted body cut into paint, tinted glass and underbody, an
       interior, door seams, mirrors, bumpers, grille, plates, exhaust, four wheels (tyre with sidewall lettering and grooved tread, rim,
       brake) as children ``wheel.front.left`` and so on
     - 42,000 to 52,000
     - ``headlamp.left``, ``headlamp.right``; ``underglow`` (a neon tube under each sill and a green or any colour ``PointLight``);
       ``beacon.red`` and ``beacon.blue`` on the police car
   * - ``vegetation.palm(seed, height=9.0)``
     - ringed leaning trunk, about 38 arching fronds as alpha-cut cards with a painted leaflet texture, crossed cards, seven dead
       fronds and a coconut cluster; ``crown.outer``, ``crown.mid``, ``crown.inner`` and ``crown.dead`` pivot at the top of the trunk
     - 10,000
     -
   * - ``vegetation.tree(seed, height=7.5)``
     - forked trunk, limbs as tubes, clusters of leaf cards over a dark inner mass; child ``crown``
     - 28,000
     -
   * - ``vegetation.shrub(seed, radius)``, ``hedge(length)``, ``grass_edge(length)``
     - lumpy foliage masses under leaf cards; a clipped hedge with a lumpy surface; crossed grass cards
     - 1,100; 2,900; 100
     -
   * - ``people.pedestrian(seed, pose='stand', *, clothing=None)``
     - one of twelve ``opengl_people`` figures in ``'stand'``, ``'walk'``, ``'sit'``, ``'wait'`` or ``'phone'`` held in a frozen pose of a
       clip; ``asset.model`` is its ``CharacterModel``
     - 10,000
     -
   * - ``people.dog(seed)``, ``cyclist()``, ``rider()``
     - a dog in three breeds (short-haired tan, black with a tan belly, shaggy) with a lofted torso, neck and head, drooping ears, a curved
       tail and a fur material darker on the back than on the belly; a figure on a bicycle; a figure on a small motorbike
     - 3,000; 16,000; 21,000
     - the vehicle's lamp
   * - ``props.gas_pump(seed)``
     - two-sided pump: lofted housing, lit display and header, keypad and card reader, grade stickers, nozzle in its holster with a
       looping hose
     - 4,400
     -
   * - ``props.street_lamp(style='cobra', height=8.5, lit=True)``
     - ``'cobra'``, ``'led'``, ``'double'`` or ``'post'``: tapered pole on a base plate with bolts and a shroud, service hatch and number
       plate, curved arm and brace, luminaire with a lens
     - 3,200
     - ``luminaire`` (a ``SpotLight``, sodium or LED white, inverse-square from the lens)
   * - ``props.security_floodlight()``, ``traffic_light(arms=2)``, ``pole_with_wires()``, ``cable_span(a, b, sag)``
     - pole-mounted LED floodlight; signal pole with heads and mast arms; utility pole with crossarm, insulators, transformer and
       catenary wires; one hanging wire
     - 500; 6,100; 2,800; 300
     - ``flood``; ``signal.<colour>``
   * - ``props.shop_window(width, height, lit=True)``, ``bus_shelter()``, ``vending_machine()``, ``newspaper_box()``
     - a shop front onto a lit interior; a shelter with a poster box; a lit drinks machine; a newspaper box
     - 3,300; 1,700; 900; 900
     - ``interior``; ``shelter``; ``vending``
   * - ``props.trash_can()``, ``traffic_cone()``, ``tyre_stack(n)``, ``bollard()``, ``bench()``, ``fire_hydrant()``,
       ``air_conditioner_unit()``, ``road_sign(kind)``, ``dumpster()``, ``pallet_stack()``
     - the clutter of a forecourt; ``road_sign`` kinds are ``stop``, ``yield``, ``speed``, ``oneway``, ``noparking`` and ``exit``
     - 300 to 8,000
     -
   * - ``props.bicycle()``, ``motorbike()``
     - frame, wheels (``wheel.front``, ``wheel.rear``), handlebars, saddle, lamp
     - 6,200; 11,000
     - ``lamp``; ``headlamp``
   * - ``signs.lattice_mast(height)``, ``tyre_sign()``, ``price_sign()``, ``neon_sign(text)``, ``arrow_sign(text)``, ``gas_tower()``
     - a lattice mast with ladder, platform and beacon; a giant tyre on a hoop; a lit price board; neon lettering swept from a font's
       glyph outlines; an arrow-shaped light-box; the mast carrying the tyre, the arrow and the price board
     - 4,200; 7,800; 700; 3,400; 3,400; 15,900
     - ``beacon``; ``flood.left``, ``flood.right``; ``cabinet``; ``neon``

Light intensities follow the renderer's model: inverse-square from the node, ``attenuation=(0, 0, 1)``, in the units a
``SpotLight`` of the renderer has; a scene scales them with ``asset.lights[i].intensity`` or with the ``light_scale`` of
``Template.instance``.

The people
----------

``figures.FIGURES`` is the roster of twelve: sliders and garments for ``opengl_people`` (body shapes, ages, ancestries; the outfits,
hair, shoes and hats of its CC0 packs). The files are generated, not committed:

.. code-block:: console

   $ python -m OpenGLContext.bin.showcase.assets.figures          # makes the .glb files and manifest.json
   $ python -m OpenGLContext.bin.showcase.assets.figures --list   # which are present

They go in ``showcase/figures`` under the engine's directory in the user's application data directory
(``figures.figure_directory()``), 6.8 to 9.4 MB each with the 43 Quaternius clips. ``manifest.json`` beside them records each file's size,
SHA-256 and recipe and the licences of the data: MakeHuman's base mesh, targets and system assets are CC0 1.0, garments from packs
marked CC-BY carry their credit in the exported file, and the Quaternius Universal Animation Library is CC0 1.0. ``opengl_people`` is
imported only by the generator. Where the files are absent ``pedestrian`` returns a mannequin of the same pose with ``asset.model``
None.

The roster includes a hood, a fedora, a cloche hat, a knitted cap and two long coats. Pedestrians of the walking, standing and waiting poses
are frozen at a phase of their clip and turned at the trunk and head by an amount that depends on ``seed``, so no two share a stance.

The dog, the vehicles and everything else are made in code.

Limits
------

- A skinned figure is drawn by the skinning path, as a ``CharacterModel`` is; it does not enter the static store and is not in the ray
  scene.
- The vegetation layer's wind is not applied to these meshes. A palm's crown, a tree's crown and a bicycle's or car's wheels are child
  transforms, and a scene moves them with rotations.
- ``'phone'`` raises the right hand to the ear with no handset in it.
- Text in textures (plates, price board, road signs) is drawn with the first bold sans font found (DejaVu Sans Bold, Open Sans, Arial);
  neon lettering needs one of them as a TrueType file.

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
* The air is warm orange near the ground and deep blue-purple overhead: the sky is a dusk with a raised sun (``sun_elevation`` 1.5) and a
  thick horizon band, the fog takes its colour from the medium and not from the sky, and the key light is blue.
* Fourteen towers 300 to 800 metres out have a window picture of their own, neon crowns, aircraft lamps, set-back tiers with curtain-wall maps, hip roofs with a lit band, lit banners and helipad rings, and 150 lower blocks lie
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
64 metres and takes them out of the assets. The cars that drive keep their shapes in the store: a route sets the car's ``translation``,
which writes the columns of the car's shapes and asks nothing of the others.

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
     - 56.1
     - 17.8
     - 25.2
   * - no emissive lights
     - 40.2
     - 24.9
     - 24.4
   * - no emissive lights, fog, rays, weather or global illumination
     - 28.9
     - 34.6
     - 21.3

The emissive lights, the scene's 186 and those of the assets' lamps, lenses and displays, cost about 16 ms of a frame. The graphics
card's time for the frame with all the features is 56.0 ms: the lit pass 22.3, the bounce light's rays 8.0, traced reflections 6.4, the shadow mask 5.8,
the sampled shadows 3.1, the selection of the lights each 2 by 2 pixels are lit by 1.0 and the tile lists of the lights 0.2 (:ref:`vulkan-light-selection`);
the frame is bound by the graphics card, with 25 ms of CPU. The scene does not reach 60 frames a second at this size. With the emissive lights, fog, rays,
weather and global illumination off the frame is CPU-bound: the pass records about 200 draws in 80 render passes a frame.

What each part costs
~~~~~~~~~~~~~~~~~~~~

``--omit litter,midrise,people,planters,sway`` and ``--no-traffic`` leave a part out, for measuring. The mean frame and the CPU time of a
frame at 3840 by 2160 from 1920 by 1080, with all else on, on a Radeon 8060S that other work shared (the means move by 10 ms or more
from run to run; the CPU medians by 5 ms):

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Left out
     - Mean frame (ms)
     - CPU a frame (ms)
   * - nothing
     - 80.2
     - 40.4
   * - the litter (340 pieces in 4 meshes)
     - 83.3
     - 39.6
   * - the mid-rise row
     - 72.4
     - 50.8
   * - the extra pedestrians
     - 66.9
     - 41.0
   * - the planters and their shrubs
     - 66.6
     - 46.7
   * - the palms' sway (8 crowns of 3 groups)
     - 63.3
     - 42.3
   * - the two driving cars
     - 63.4
     - 40.9
   * - all of the above
     - 67.6
     - 25.7

The litter costs nothing measurable; the sway, the cars that drive and the pedestrians each cost 10 ms or more of the frame, and
together the additions are about 15 ms of CPU. The sway then moves the outer fronds of four palms, the planters are three, the
mid-rise row shares 12 window pictures in place of 36, and the extra pedestrians number nine.
