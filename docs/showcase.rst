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
     - one of twelve ``opengl_people`` figures doing ``'stand'``, ``'walk'``, ``'sit'``, ``'wait'`` or ``'phone'``, held at a phase of a
       clip until a scene's :class:`~OpenGLContext.bin.showcase.cast.Cast` plays it; ``asset.model`` is its ``CharacterModel`` and
       ``asset.activity`` what it is doing
     - 10,000
     -
   * - ``people.dog(seed)``, ``cyclist()``, ``rider()``
     - a dog in three breeds (short-haired tan, black with a tan belly, shaggy) with a lofted torso, neck and head, drooping ears, a curved
       tail and a fur material darker on the back than on the belly, its legs and tail parts that turn; a figure on a bicycle; a figure on a small motorbike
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

The roster includes a hood, a fedora, a cloche hat, a knitted cap and two long coats. A pedestrian is held at a phase of its clip, and the
trunk and head of one that stands, waits or walks are turned by an amount that depends on ``seed``, so no two share a stance. The instances
of one figure share the parsed document, so they share their vertex and keyframe data and read from the file once.

The dog, the vehicles and everything else are made in code.

.. _showcase-cast:

Who is doing what
~~~~~~~~~~~~~~~~~

Each scene places its people with ``pedestrian`` and hands them to a :class:`~OpenGLContext.bin.showcase.cast.Cast`
(``scene.cast``, started by the scene's ``start(context)`` and run to a time by ``settle(seconds)``), which animates them with the engine's
:ref:`population <characters-population>`:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Activity
     - What plays
   * - ``'stand'``
     - ``Idle_Loop``: breathing and shifting weight
   * - ``'wait'``
     - ``Idle_Talking_Loop``: the hands move as the figure talks
   * - ``'phone'``
     - ``Idle_Talking_Loop`` with the right arm held to the ear (``cast.PHONE_ARM``, a ``constant_pose`` clip) over it; the roster has no phone clip
   * - ``'sit'``
     - ``Sitting_Idle_Loop``, and ``Sitting_Talking_Loop`` for every third seat
   * - ``'walk'``
     - ``Idle_Loop`` and ``Walk_Loop`` mixed by the walker's weight, along the nearest route within 4 m, at a pace of 1.1 to 1.45 m/s and 0.25 to
       0.45 m from the line, on the right of its way; a walker with no route in reach stands
   * - ``'cycle'``
     - ``Sitting_Idle_Loop`` with a swing of the legs (``cast.PEDALLING``) added; rides the nearest road at 3.8 to 5 m/s with its wheels turning, or
       pedals at the speed its node is moved at
   * - ``'ride'``
     - ``Driving_Loop``
   * - dog
     - trots along the nearest walk at 1.4 to 1.9 m/s, its legs swinging in diagonal pairs a cycle to 0.9 m of ground, waits and turns at the
       ends; a dog with no walk in reach stands with its tail wagging

Every figure starts at a point of its clip of its own and plays it at 0.92 to 1.08 times its speed. The routes are lines in each scene's
plan: ``layout.WALKS`` for the station (the far pavement, the western forecourt, the walk in front of the shop, the east kerb and two
road lanes for cyclists), ``garden.WALKS`` (the promenade and the path to the pond, which stops 3 m short of its bench) and
``bridgewalks.WALKS`` (the promenade and the quay, each on either side of the piers). ``tests/unit/test_showcase_cast.py`` builds each scene
and holds every walker's line, on both sides of the way, to 0.4 m or more from every prop, lamp, tree, pier and standing figure in it
(``Cast.obstacles``, ``Cast.clearances``); the pond path has water to the south of its end and nothing between.

Figures are posed by distance and view (:ref:`level of detail <characters-population>`): every frame inside 12 m, at 30, 15 and 7.5 a
second out to 110 m, and not at all beyond it or outside the view. A vehicle that a cast moves is left out of the assets a scene
merges into static meshes (``Cast.moving``).

Limits
------

- A skinned figure is drawn by the skinning path, as a ``CharacterModel`` is; it does not enter the static store and is not in the ray
  scene: it casts into the shadow maps (in the pose it has) and is not in traced reflections, occlusion or bounce light.
- The vegetation layer's wind is not applied to these meshes. A palm's crown, a tree's crown and a bicycle's or car's wheels are child
  transforms, and a scene moves them with rotations.
- ``'phone'`` raises the right hand to the ear with no handset in it.
- A dog has no skeleton: its four legs and tail are parts that turn, so its gait is a swing and not a clip.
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

* The ground is concrete in slabs with expansion joints, tyre marks, oil, cracks, a repair and the fine ridges of a finishing broom, laid as patches over a height
  function that falls 0.4 per cent toward the road and holds five shallow dishes; two trench drains with bars; kerbs with chamfers, a
  gutter and two dropped driveways; an asphalt road crowned at the middle, with a dashed centre line that continues across its patches,
  zebra crossings, arrows, tar and manhole covers. Every map is made in code (``textures.py``) for the place it is laid. The concrete's
  roughness averages 0.85 and never falls under 0.4, and the asphalt's averages 0.52; a wet film takes the surface's roughness (:ref:`weather-wet`), so the lamps and
  neon lie on the ground as soft smears with small glints in the hollows of its grain, and only the puddles are mirrors.
* The station is a canopy of 30 by 11 metres on eight round columns whose underside carries 14 recessed light panels and whose front
  edge carries a red neon tube in an aluminium channel above a second, amber one; the shop has a glazed front lit from inside, a name in
  channel letters and a roof with air-conditioning units, vents, a dish and a water tank; the tyre shop has a half-raised roll-up
  door, a painted sign lit by two lamps and stacks of tyres; there are two pump islands.
* A lattice mast of tubes (four legs, rings and alternating diagonals, platforms, a ladder and conduit) carries a giant tyre (a torus
  with cut tread blocks, lettered sidewalls, a wheel with five spokes, an amber bead and two spot lights) and a neon arrow with
  chrome-returned channel letters (:ref:`text-channel-letters`) and a service door; a price totem repaints its digits on the ``p`` key.
* The air is a ``Fog`` that ``volumetricFog`` scatters the nearest 16 of the frame's lights in; the sky is a generated panorama
  (:func:`~OpenGLContext.scenegraph.dusksky.dusk_panorama`) that lights the scene; ``Weather`` makes the ground damp with a few puddles,
  and ``r`` starts rain. ``Weather.overcast`` is 1, and :class:`~OpenGLContext.scenegraph.weathersky.WeatherSky` paints the dusk sky as a low deck of grey-violet cloud (:ref:`weather-sky`); the
  ``c`` key steps the cloud through clear, broken and overcast.
* The air is warm orange near the ground and deep blue-purple overhead: the sky is a dusk with a raised sun (``sun_elevation`` 1.5) and a
  thick horizon band, the fog takes its colour from the medium and not from the sky, and the key light is blue.
* Fourteen towers 300 to 800 metres out have a window picture of their own (lit floors, rooms of different brightness, blinds, curtains and furniture, a frame in shadow
  round each window), floor slabs across their faces, neon crowns, aircraft lamps, set-back tiers with curtain-wall maps, a parapet and plant on every roof, hip roofs with a lit band, lit banners and helipad rings.
* 150 blocks lie between the towers and the site, and a row of mid-rise buildings with lit shopfronts stands behind the station. They are built as geometry
  (:ref:`facades`): five kinds (tenement and warehouse in brick, office in concrete, flats in render, glazed in curtain wall), each with its own windows,
  walls of brick or concrete or glass, reveals, sills and frames, a lit room behind each lit window (a lamp, a television, curtains, a blind, shelves, an office), balconies,
  fire escapes, a set-back above six storeys and roof plant. The blocks are gathered into 40 m cells, each a chain of three levels
  (:ref:`lod-cells`) that the pass culls with the view and draws by the cell's distance from the camera: within 140 m of its middle a
  face has rooms behind its windows, to 230 m a back wall behind each lit window, and beyond that one wall with a quad for each window in front
  of it. A face that looks away from the site is flat at any distance. The ray scene holds the flat level of every cell in one ``RayProxy``
  (:ref:`lod-rays`). The rooms glow under the emissive threshold and light nothing.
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

``r`` rain, ``c`` clear, broken or overcast sky, ``w`` dry, damp or wet surfaces, ``f`` the fog, ``[`` and ``]`` its density, ``n`` dusk, late dusk or night, ``e`` the
emissive lights, ``s`` ``g`` and ``o`` the traced shadows, reflections and occlusion, ``l`` the street lamps, ``t`` the temporal
mode, ``p`` the prices. ``1``, ``2`` and ``3`` play the crane, walk and drive camera paths of 20 seconds each
(``OpenGLContext/bin/showcase/paths/*.json``, :ref:`viewer-camera-path`) and ``0`` stops one. ``--at hero:6`` holds the camera at
second 6 of a path for a still, ``--loop`` repeats a path, and ``--no-rays``, ``--no-fog``, ``--no-emissive``, ``--no-weather``,
``--no-traffic``, ``--emissive-threshold`` and ``--exposure`` change what is drawn.

The quality ladder is on (:ref:`vulkan-quality-ladder`): while the GPU takes longer than 15 ms a frame, the lights of half the pixels'
blocks and half the reflection rays are traced each frame, fewer lamps have halos in the fog, and then the lit surfaces are shaded once
for two pixels. ``--full-quality`` or ``OPENGLCONTEXT_QUALITY_LADDER=0`` turns it off, which a benchmark of the full frame needs, and
``--at`` turns it off too.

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

The skyline is built in three levels (:ref:`lod-cells`) and the ray scene holds its flat level (:ref:`lod-rays`). On the crane path with global
illumination on (``--gi``), at 3840 by 2160 from 1920 by 1080 on the same card, a frame draws 82,000 to 108,000 of the skyline's 830,000 triangles on
the three paths and the ray scene holds 65,000, where the skyline built as one mesh for each material draws 259,000 on every view and has 260,000 in the
ray scene. The graphics card's time for the crane path's frame is 38 ms against 41: the bounce light's trace is 8.7 ms against 10.5 and the lit pass
14.8 against 15.2. The pass spends more CPU, about 5 ms a frame, on choosing the levels of 107 cells and on a walk of 1,600 shapes in place of 640, so the
mean frame at this size is the same within the run-to-run spread (43 ms against 42). A frame that changes a cell's level costs about 40 ms more CPU: its
shapes are asked of the store again and the shadow casters, the mirrors and the lights are made again.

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

.. _showcase-bridge:

The bridge scene
================

.. rst-class:: introduction

``oglc-bridge`` is a street and a canal in full sun under a highway on piers, drawn on ``api='vulkan'`` with traced global
illumination. The underside of the deck and the ground beneath it are not reached by the sun; what lights them is what the sun
lights beside them, which ``rayTracedGI`` gathers (:ref:`vulkan-ray-gi`).

.. figure:: images/demos/bridge-compare.jpg
   :alt: Three views under a highway deck, each drawn without the bounce light, with it and as a path trace of it: without, the underside, the piers and the paving are an even blue-grey; with it they are darker, warm where the sunlit paving is in view and green where the lawn is, and the lawn in the shade takes the green of the lawn in the sun

   The ``underpass`` path at 13 s, the ``quay`` path at 12 s and the ``lawn`` path at 13 s of ``oglc-bridge`` drawn three ways, from the left: ``rayTracedGI`` off, on, and the reference path trace
   (``rayTracedGIReference``).

.. code-block:: console

   $ oglc-bridge
   $ oglc-bridge --size 3840x2160 --render-scale 0.5 --path underpass --loop
   $ oglc-bridge --at quay:9 --no-gi
   $ oglc-bridge --at quay:9 --reference 6

Modelled cars
-------------

``--cars DIR`` on ``oglc-showcase`` and ``oglc-bridge`` draws the cars from modelled glTF files in ``DIR``, one file for each
model at ``DIR/<model>/<model>.glb`` or ``DIR/<model>.glb``, in place of the procedural cars. The models are ``coupe50``, ``wagon79``,
``cargovan75`` and ``fullvan75`` (the cars of the ``blender-vehicles`` repository, whose ``tools/run.py --export`` writes them to
``out/<model>/``). A ``sedan`` is a ``coupe50`` or a ``wagon79``, an ``suv`` a ``wagon79`` or a ``fullvan75`` and a ``pickup`` a
``cargovan75`` or a ``fullvan75``, chosen by the car's seed; a model missing from ``DIR`` leaves its kinds to the models that are
there. The police car and the car with underglow stay procedural. A car file is read once for each paint, and the cars of one model
and colour share its nodes. The headlamps and tail lamps glow where the scene lights its cars; the files carry ``MSFT_lod``
levels, which draw from the distance a car covers on screen.

.. code-block:: console

   $ oglc-bridge --cars ~/cars --at quay:9

What is in it
-------------

* The highway is two carriageways of 10.5 m with a slot of 2 m between them, 22.5 m across in all, 140 m long. The deck is a box
  section with wings that thin to 0.7 m at the edge; its underside is 5.6 m over the street and its surface 7.6 m. It carries
  three lanes a side with solid edge lines and dashed lane lines, concrete parapets, a steel guard rail, lamp standards in the slot and
  a queue of cars. Four rows of round piers with cap beams, bearing pads and footings carry it (``viaduct.py``). Under each carriageway
  three girders 0.5 m wide and 0.62 m deep run its length, cross beams join them every 7.5 m, a galvanised cable tray with three cables hangs from
  brackets beside the middle girder in stretches between the cap beams, and a caged bulkhead lamp hangs every 9 m (``viaduct.underside``); a collector
  pipe hangs under each carriageway and drops beside the piers, and expansion joints cross the underside at each row. The concrete is cast in boards with panel
  joints and tie holes, with drips running the way water runs on each face, lime where they have dried, soot, cracks, and moss and
  dirt at the foot of a pier (``bridgemap.weathered_concrete``). The columns that stand on the promenade and the quay wear spray-painted tags and
  pasted posters, cards cut out by alpha that follow the curve of the column (``bridgedress.pier_decals``, ``bridgedecals``).
* The street is two lanes of sun-bleached asphalt with crossings, manholes and parked cars, with a pavement of pale concrete slabs
  on either side. South of it a promenade of slabs, a grass bank, a canal about 14 m across and a quay wall of limestone blocks. Bicycles are locked
  to the quay and a pier, people walk the quay, and benches, bins and bollards stand on both.
* The canal is murky water: a ``WaterStyle`` with a body of green-brown silt that takes the blue out of what is under it within a metre or two
  (:ref:`water-body`), a few centimetres of swell and a hand's-breadth ripple that break up the reflections of the buildings, slicks of oil, floating
  litter and lines of foam that drift with a slow current (:ref:`water-films`), and a wake of foam behind a launch that crosses it in thirty seconds.
  The quay wall has a waterline of stained stone with a lime crust at the tide mark and a skirt of algae (``bridgemap.canal_wall``), stone steps down
  to the water, iron mooring rings, bollards with a chain, a ladder, fender piles, two rowing boats, a barge with a cabin and planters, and rafts of leaves, foam, plastic and bottles lying on the water along the wall and the bank (``bridgedress``).
* The grass bank is a mesh cut in squares of a metre whose vertices carry the lawn's colour (``bridgeflora.lawn_maps``, read by ``LawnField``): mown in stripes, patches of lush, yellowed and straw
  grass, clover, trodden earth where three desire paths cross it to the water. It wears one tile of turf 1.6 m across that repeats (``bridgeflora.lawn_detail_maps``: thousands of blades seen from above in grey,
  clover leaflets and a dark mat under them, with a height map for relief), the vertex colour tinting it, so the ground has the detail of blades at 1.5 mm to a pixel and does not repeat to the eye. Where a
  camera path comes within 11 m of the lawn, blades stand on it (``bridgeflora.blades``): tufts of 11 blades, each a tapered strip of two quads and a tip, 10 to 25 cm tall, leaning and curving, with a colour
  at every vertex that runs from a dark foot to a yellower tip with some straw-coloured blades, all taken from the lawn's colour under them; farther from the path the tufts are shorter, their tips take the lawn's colour and
  their blades are one triangle each. A filler of short blades covers the ground within 2.5 m. Blades are opaque and two-sided with ``diffuseTransmission``, so rays meet real triangles, they cast their own shadow and
  they let the sun through. In the deck's shade (``bridgeplanting.shade_span``) the lawn's colour is lifted to 2.2 times on green and 1.65 on red and blue, easing out over 1.5 m,
  because grass grown in shade is a deeper green and skylight alone would draw it black. Beside them are clipped hedges with a leaf-clump surface, and drifts of shrubs (laurel, olive, white and pink hydrangea, lavender): stems that fork, under cards of sprigs of leaves with veins, in five
  tints, whose vertex normals bend away from the shrub's centre so that it shades as a rounded mass (``bridgeflora``, ``bridgeplanting``).
* The buildings that front the street and the canal are built, not textured (``daytown.py``, ``bridgefacade.py``): each wall is the wall itself in strips around
  every opening, with the reveal of the opening, a pane wearing a picture of a room (curtains, a blind, a lamp, shelves), frames, sills and lintels, shutters,
  balconies with railings, awnings of striped canvas, air conditioners, down pipes, a cornice, and on the ground floor a shopfront with a fascia that
  names the shop. The stone, brick, render and concrete of the walls have a stain below every sill and streaks from the head down. The roofs are hipped tile with
  chimneys and pots, or flat with a parapet, a plant room, a tank on legs and aerials. Blocks beyond the street's front rows have the walls, reveals and glass; the towers
  that stand out to 900 m are glass and concrete walls of bays that repeat (``bridgemap.bay_tile``), whose glass is smooth and not metallic, so traced reflections
  show the sky in it. Nothing glows.
* Cars, people, cyclists, a dog, palms, trees, lamps, benches and bins are the assets above, with their lights and glow taken out. Two
  cars and two bicycles drive the street on routes.
* A seated figure is placed by the plan, not by eye: ``bridgeplan.benches()`` lists the benches and ``bridgeplan.seated_origin`` answers the origin that puts the figure's hip joint over the middle of a
  bench's seat with its pelvis on the slats, from the figure's own hip joint. The cloth of a figure is held to a mean linear albedo of 0.22 (``Bridge.CLOTH_ALBEDO``), since a pale coat in this sun is white.
* The sun is a ``DirectionalLight`` 54 degrees up at azimuth 250 (from -z toward +x), of intensity 8.5, with a traced shadow. The sky is
  :func:`~OpenGLContext.scenegraph.dusksky.dusk_panorama` as a day sky with the same sun, which is the environment light; ``Fog`` hazes
  the air (extinction 0.0014 per metre) and takes its colour from the sky with ``aerialPerspective``. The surfaces are slightly damp
  (``Weather`` wetness 0.12).

Where the light comes from
--------------------------

The sun is in the south-west, so at noon the shade of the deck lies on the street from 5 m inside the deck's west edge to 6 m beyond its east edge,
with a strip of sun about 1 m wide that comes through the slot. The ground in the sun beside the shade is pale paving
(albedo about 0.45), grass, sun-bleached asphalt and walls of brick and glass; a ray from the underside that meets them finds them lit
by the sun with its traced shadow, because a directional light is lit exactly at every hit (:ref:`vulkan-ray-gi`). The underside near the
open end is lit warm by the paving, and green by the lawn where the lawn is in its view. Without the option the underside has the
environment's diffuse light: the lower half of the panorama, a flat blue-grey, scaled by occlusion.

Drawn at 1920 by 1080 in the three views of the figure, the picture with the bounce light on differs from the reference by a mean of 6, 5
and 6 levels of 255, and the picture without it by 36, 27 and 22. The frames' means fall from 86, 86 and 88 without the bounce light to 53, 56 and 68 with
it and 52, 60 and 73 in the reference: where the sky is hidden by the deck the light is less than the environment's, and where the sunlit paving
or the lawn is in view of the underside it is more and takes their colour. In the view the test holds, from the sunlit edge of the shade looking up and east
at the underside, the upper rows are at least 12 per cent brighter than without, with a red over blue ratio at least 1.3 times as
high, and fall off into the shade faster than the even light without it (``tests/unit/test_showcase_bridge.py``, on a device with ray tracing).

.. figure:: images/demos/bridge-underpass.jpg
   :alt: A promenade under a highway deck with a pier on the left wearing a tag and posters, a bench and bicycle, a hedge and the canal on the right and a street of shopfronts and palms beyond the shade

   The ``underpass`` path at 13 s: the pier's concrete and its tag and posters in the shade, the girders and cross beams above, a bicycle locked to a rail, and the bright street
   beyond the opening.

.. figure:: images/demos/bridge-quay.jpg
   :alt: Looking along a canal from its quay at the underside of a highway on piers, with the lawn of the far bank in sun and in shade, the canal below and a pier close on the right

   The ``quay`` path at 12 s: the canal is green-brown and wears litter and oil, the far bank is lawn with hedges and shrubs, and bicycles and people stand on the quay.

.. figure:: images/demos/bridge-canal.jpg
   :alt: Looking up a canal at water level between a grass bank and a stone quay wall, under the deck of a highway, with building fronts and palms beyond

   The ``canal`` path at 14 s: dark water in the shade of the deck, the quay wall with its mooring ring and ladder, and the bright opening beyond.

.. figure:: images/demos/bridge-lawn.jpg
   :alt: The grass bank at knee height with tufts of grass, shrubs with pink flowers, a hedge, a bench and a bicycle beside the pier

   The ``lawn`` path at 13 s: tufts of grass standing in a lawn of mixed greens, flowering shrubs and a clipped hedge, with the pier and the deck beyond.

.. figure:: images/demos/bridge-rise.jpg
   :alt: From above the promenade, a highway on piers crossing a street and a canal, with the buildings of the far bank

   The ``rise`` path at 14 s, 7 m over the promenade: the deck and its piers over the street and the canal, shopfronts, balconies and awnings on the buildings that front them.

Keys and options
----------------

``i`` the bounce light, ``p`` the reference path trace, ``n`` noon, afternoon and late afternoon, ``s`` ``g`` and ``o`` the traced shadows,
reflections and occlusion, ``f`` the fog, ``[`` and ``]`` its density, ``w`` dry, damp or wet surfaces, ``t`` the temporal mode and ``e`` the exposure.
``1`` to ``5`` play the camera paths ``underpass`` (a walk along the promenade from the sun into the shade past a pier with its tags and posters, with the street
and the bright opening beyond), ``quay`` (a walk along the quay looking across the canal, with a column passing close on the right), ``rise`` (a climb from the water's edge of the bank, over the promenade and the street to 8 m,
looking all the way at the bridge and its piers), ``canal`` (a boat's-eye ride along the water under the deck) and ``lawn`` (a walk
at knee height over the grass bank, past shrubs and hedges) of 20 seconds each (``OpenGLContext/bin/showcase/paths/*.json``), and ``0`` stops one. ``--at quay:9`` holds the camera at second 9 of a
path for a still, ``--loop`` repeats a path.

.. list-table::
   :header-rows: 1
   :widths: 25 12 63

   * - Option
     - Default
     - Meaning
   * - ``--no-gi``
     - off
     - Draw without ``rayTracedGI``.
   * - ``--gi-far``
     - 40
     - ``rayTracedGIFar``, in metres: beyond it a pixel takes the irradiance cache's light and sends no ray. The cache is 16 m about the camera
       each way across and 8 m up and down.
   * - ``--gi-rays``
     - 1
     - ``rayTracedGIRays``.
   * - ``--reference``
     - 0
     - Draw the bounce light as a path trace of that many surface hits (16 rays a pixel, range 1,000 m).
   * - ``--time``
     - 0
     - The sun's height: 0 noon (54 degrees), 1 afternoon (40), 2 late afternoon (24).
   * - ``--exposure``
     - 0.7
     - The exposure the frame is tone mapped at.
   * - ``--no-rays``, ``--no-fog``, ``--no-traffic``, ``--omit``
     -
     - As ``oglc-showcase`` (``--omit`` takes ``people``, ``skyline``, ``palms``, ``highway``, ``flora``, ``dress``, ``facades`` and ``films``).

``Bridge`` (``OpenGLContext/bin/showcase/bridge.py``) holds no GL and builds in about 30 seconds at ``--detail 1``; ``--detail 0.5`` halves
the resolution of the maps and builds in 20.

Cost
----

At 3840 by 2160 drawn from 1920 by 1080 (``temporalAA='taau'``, ``renderScale=0.5``) on a Radeon 8060S through Mesa, with the defaults of
the command (traced shadows, reflections, occlusion, water and bounce light, volumetric fog, bloom), each of the five camera paths played for 450 frames with
the camera moving at the path's pace along it, in one process that held the card (``flock``). The frame is the time between two
frames; the last column is the card's time by pass, measured with timestamps around each pass over 30 frames spread along the path, which
serialise the passes, in milliseconds, medians. The card and the processor were shared with other work during these runs (a load average of 5 to 10),
which lengthens every frame time: the figures are a ceiling, and the second table sets each path beside the earlier scene of boxes
measured in the same interval on the same engine.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Path
     - Features
     - Mean frame (ms)
     - Frames a second
     - 99th percentile (ms)
     - Passes' sum (ms)
   * - ``underpass``
     - all
     - 34.8
     - 28.7
     - 49.9
     - 31.1
   * - ``underpass``
     - no bounce light
     - 25.6
     - 39.0
     - 32.3
     - 20.9
   * - ``quay``
     - all
     - 44.5
     - 22.5
     - 56.6
     - 35.4
   * - ``quay``
     - no bounce light
     - 33.7
     - 29.7
     - 45.6
     - 25.8
   * - ``rise``
     - all
     - 35.6
     - 28.1
     - 49.6
     - 26.7
   * - ``rise``
     - no bounce light
     - 27.3
     - 36.6
     - 35.7
     - 18.9
   * - ``canal``
     - all
     - 46.2
     - 21.6
     - 56.0
     - 37.7
   * - ``canal``
     - no bounce light
     - 34.2
     - 29.2
     - 49.1
     - 28.8
   * - ``lawn``
     - all
     - 40.2
     - 24.9
     - 56.1
     - 30.5
   * - ``lawn``
     - no bounce light
     - 28.5
     - 35.1
     - 35.9
     - 21.3

The same paths drawn by the earlier scene of boxes with flat textures (the same lights and options), measured in the same interval:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Mean frame (ms)
     - ``underpass``
     - ``quay``
     - ``rise``
     - ``canal``
     - ``lawn``
   * - this scene, all features
     - 34.8
     - 44.5
     - 35.6
     - 46.2
     - 40.2
   * - the earlier scene of boxes, all features
     - 33.3
     - 34.9
     - 30.8
     - 35.6
     - 32.1
   * - this scene, no bounce light
     - 25.6
     - 33.7
     - 27.3
     - 34.2
     - 28.5
   * - the earlier scene of boxes, no bounce light
     - 26.1
     - 28.1
     - 24.7
     - 29.8
     - 26.3

The scene's frame is 1.5 to 10.6 ms longer than the earlier scene's with the bounce light on and 0.5 less to 5.6 ms longer with it off, and none of the paths reaches 60 frames a second
at this size. The card's passes sum to 1 to 8 ms more with the bounce light on (the longest on ``quay`` and ``canal``) and 0 to 5 ms more with it off. Where the extra goes, in the
card's time by pass on ``quay`` and ``canal`` with the bounce light on, the boxes' scene then this one: the traced water 6.7 to 10.8 ms and 8.7 to 11.9 ms (the canal fills the lower third of the frame there, and the surface carries
the body colour and the films), the bounce light's rays 5.4 to 7.2 ms and 5.6 to 7.4 ms, the lit surfaces 3.0 to 3.8 ms and 2.8 to 3.8 ms and the traced reflections 2.0 to 2.4 ms and 2.2 to 3.0 ms.
The shrubs, hedges and blades (``flora``) are 2 to 6 ms of the card's time, following the number of blades in view (about 175,000 triangles of shrubs and hedges
in 280 shapes, and blades within 11 m of a camera path). Rays that hit a blade or a leaf alpha test the leaf cards (:ref:`vulkan-foliage-rays`), so the bounce light and the reflections cost more
with the planting present than without it. ``facades`` (the built walls of the front rows, about 440,000 triangles in 470 shapes), ``dress`` (girders, trays, decals, steps, boats, a barge
and rafts) and ``films`` (the water's oil, litter and foam) are left out with ``--omit facades``, ``--omit dress`` and ``--omit films``; the runs that left them out fell in load averages of 11 to 19 and
their differences from a complete run are inside the noise of the frame time, so no figure is given for them. The films are cut early where a pixel is wider than their pattern and where they are absent,
and the ``films`` runs and ``--omit`` show where the traced water's time goes on a quieter machine.

The levers that cost the least in how the scene looks are the number of blades (``bridgeplanting.plant`` places them within 11 m of a camera path, with ``near`` and ``far`` spacing), the share of facades built with frames, sills,
shutters and balconies (``DayTown.near``) and the cell the shapes are merged within (``Flora.cell``). On the shortest paths the frame is within 1 ms of the processor's time, so the processor binds it.

Limits
------

* Water is not in the ray scene, so the bounce light does not gather the canal's glints or its caustics, and the underside of the deck takes no
  sparkle from it. The traced water shades the canal itself, with its caustics on the bed.
* The people and the other skinned meshes are not in the ray scene. Vegetation cards are, and rays alpha test them (:ref:`vulkan-foliage-rays`).
* The blades stand only within 11 m of a camera path; a camera elsewhere sees the lawn's mesh and its tile alone beyond it.
* The water's films fade where a pixel is wider than their pattern (the litter at 3 cm a pixel, the foam lines at 12 cm), so the canal is clean-looking at a distance of a hundred metres; what collects at a
  wall and the bank is rafts of cards at the water's level.
* The irradiance cache covers 16 m about the camera horizontally and 8 m vertically, so the underside is lit from the rays of the
  pixels within ``--gi-far`` and from the cache beyond, to the cache's resolution of 1 m.
* The bounce light is one bounce a frame gathered over frames; a view that is moved quickly shows the light of the places it has left for some tens of frames.


.. _showcase-garden:

The garden scene
================

.. rst-class:: introduction

``oglc-garden`` is a park in the afternoon: a promenade across a lawn, flowering borders, palms and broad-leaved trees, a pond, benches
and people, with a skyline in haze beyond the trees. It is drawn on ``api='vulkan'`` with traced shadows, bounce light, reflections and
occlusion, and shows what the rays do with leaves: the sun reaches the ground through the gaps in a canopy, the leaves above glow where
it is behind them, and the shade under a tree is lit by what the leaves around it are lit by, in green.

.. figure:: images/demos/garden-compare.jpg
   :alt: One view under a canopy drawn three ways: with a flat ambient light, with the traced bounce light and as the reference path trace

   The same view of ``oglc-garden`` drawn three ways, from the left: with the environment's flat light and no bounce light, with
   ``rayTracedGI`` and as the reference path trace (``rayTracedGIReference``).

.. code-block:: console

   $ oglc-garden
   $ oglc-garden --size 3840x2160 --render-scale 0.5 --path garden_walk --loop
   $ oglc-garden --at garden_canopy:8 --no-gi
   $ oglc-garden --at garden_canopy:8 --reference 6

What is in it
-------------

* The lawn is one surface of 300 by 160 m in swells of up to 0.5 m that level out toward the promenade, with a bowl for the pond; beyond it the ground
  is flat to the horizon. The promenade is 3.4 m of pale paving slabs along x with a stone kerb and a path of 2 m to the pond. The pond is 44 by 20 m
  between ashlar walls, with a water sheet (``rayTracedWater``) over a silty bed.
* Trees: 11 palms along the south side of the promenade and 6 on the north (``vegetation.palm``), and 27 broad-leaved trees behind them and around the pond
  (``vegetation.tree`` with ``vegetation.CANOPY``), 7 to 14 m tall. A crown is 700 to 1,000 cards, each a spray of 24 or 26 leaves of its own tone with a midrib,
  side veins, a darker rim and a lighter half (``gardenmap.leaf_spray``), in three pictures. Each leaf material has ``diffuseTransmission`` 0.5 in a yellow-green
  tint, so a leaf with the sun behind it glows. Bark has rings and fissures.
* 27 flowering borders of 4.4 by 1.2 m on both sides of the promenade (``vegetation.flower_bed``): mulch, and crossed cards of flower heads on stalks
  over broad leaves in pink, white, yellow, red and violet, with 46 shrubs of 0.7 to 1.3 m behind them, 73 patches of long grass (``vegetation.grass_patch``)
  on the lawn, benches, lamp posts and bins, ten pedestrians and a dog (``people.pedestrian``), and towers 320 to 900 m out (``daytown.py``). Nothing glows.
* The sun is a ``DirectionalLight`` 38 degrees up at azimuth 200 (from -z toward +x, so it stands over the park's south and a little to the west), of intensity 7.5,
  with a traced shadow. The sky is the day :func:`~OpenGLContext.scenegraph.dusksky.dusk_panorama`, which is the environment light; ``Fog``
  hazes the air with ``aerialPerspective``.
* The trees lean and sway in the wind of the scene's ``Weather`` (5 m/s, from the west, at 12 s when held for a still): each tree is a group that leans about its base
  and its crown groups turn further about the top of the trunk (``WindSway``, :ref:`vegetation-wind`): 44 trees in 122 groups, set at 24 Hz within 70 m of the camera.
  The shadow rays meet the leaning tree where it is drawn.

Where the light comes from
--------------------------

The sun reaches the ground through the gaps between the leaves of a crown, and every ray that meets a leaf card tests the picture's alpha, so the shadow of a
crown is a mottle of leaf-shaped shade and light on the path, the lawn and the people. A leaf has its own light: from the sun in front of it, from the sun
behind it through ``diffuseTransmission``, and from the bounce light, which a ray from a leaf's underside finds on the leaves around it lit by the sun through them. Under a
crown that light is green and dim, because the leaves above stop most of what the sky and the sun give and the leaves that pass it on are of albedo 0.18.

Without the bounce light the environment's flat light stands in for it, and a flat light does not know about the crown: the canopy's underside is as bright as the open lawn.
Drawn at 1920 by 1080 in the three views of the figure with the exposure of the command, the picture with the bounce light differs from the reference path trace
(``--reference 6 --gi-rays 4``) by a mean of 5.0, 2.3 and 5.6 levels of 255 (the walk, the canopy and the rise), the picture with the traced shadows and the flat ambient
light by 53.2, 64.2 and 45.2, and the picture of the shadow maps and the flat light, which is what a frame draws with no rays and no bounce light, by 58.4, 69.8 and 51.7. The frames' means with the bounce light are 78.9, 87.4 and 86.5, in the
reference 83.2, 88.7 and 91.5, and with the flat light 137.0, 153.5 and 138.2: the bounce light is darker than the flat light by about 40 per cent over the frame, and by more under the crowns. ``tests/unit/test_showcase_garden.py`` holds both: on a device with ray
tracing the traced bounce light is within 8 levels of the reference in all three views at 256 by 144 and the flat light is at least three times as far, and the ground under
the trees has a standard deviation over 25 levels with a fifth of its pixels in shade and a tenth in sun, which the same view without shadows does not show.

.. figure:: images/demos/garden-walk.jpg
   :alt: A promenade between palms and broad-leaved trees in afternoon sun, the path dappled with leaf-shaped light and flowering borders along it

   The ``garden_walk`` path at 10 s, at 3840 by 2160.

.. figure:: images/demos/garden-canopy.jpg
   :alt: Looking up through the crown of a tree toward the sun, the leaves dark green with veins, glowing where the sun is behind them

   The ``garden_canopy`` path at 8 s: the crown from beneath, with the sun behind it.

.. figure:: images/demos/garden-rise.jpg
   :alt: A lawn from above the promenade with the shadows of trees on it as leaf-shaped patches, flowers in a border and a pond beyond

   The ``garden_rise`` path at 3 s.

Keys and options
----------------

``i`` the bounce light, ``p`` the reference path trace, ``n`` afternoon, late afternoon and noon, ``s`` ``g`` and ``o`` the traced shadows,
reflections and occlusion, ``f`` the fog, ``[`` and ``]`` its density, ``v`` still air, a breeze or a gale, ``t`` the temporal mode and ``e`` the exposure.
``1``, ``2`` and ``3`` play the camera paths ``garden_walk`` (along the promenade at eye height from the lawn into the shade of the trees and out), ``garden_canopy``
(from the ground under a tree, looking up through its crown toward the sun) and ``garden_rise`` (from the promenade up and back over the park) of 20 seconds each
(``OpenGLContext/bin/showcase/paths/garden_*.json``), and ``0`` stops one. ``--at garden_canopy:8`` holds the camera at second 8 of a path for a still, with the wind held at
``--clock`` (12 s); ``--loop`` repeats a path.

.. list-table::
   :header-rows: 1
   :widths: 25 12 63

   * - Option
     - Default
     - Meaning
   * - ``--no-gi``, ``--gi-far``, ``--gi-rays``, ``--reference``
     -
     - As ``oglc-bridge``, except that ``--gi-rays`` above 1 is also the rays a pixel of the reference, which are 16 otherwise; 4 are enough for a picture, and a reference frame of
       1920 by 1080 with 16 lost the device on the Radeon 8060S.
   * - ``--wind``
     - 5
     - The wind's speed, in metres a second.
   * - ``--clock``
     - -1
     - Hold the wind's clock at that many seconds; below 0 it is the engine's.
   * - ``--time``
     - 0
     - The sun's height: 0 afternoon (38 degrees), 1 late afternoon (26), 2 noon (58).
   * - ``--exposure``
     - 1.6
     - The exposure the frame is tone mapped at.
   * - ``--no-rays``, ``--no-fog``, ``--omit``
     -
     - As ``oglc-showcase`` (``--omit`` takes ``people``, ``skyline``, ``trees``, ``beds``, ``grass``, ``sway``).

``Garden`` (``OpenGLContext/bin/showcase/garden.py``) holds no GL and builds in about 60 seconds at ``--detail 1``; ``--detail 0.5`` builds in 27.

Cost
----

At 3840 by 2160 drawn from 1920 by 1080 (``temporalAA='taau'``, ``renderScale=0.5``) on a Radeon 8060S through Mesa, with the defaults of the command (traced shadows,
reflections, occlusion, water and bounce light, volumetric fog, bloom), each camera path played for 30 seconds after 45 of settling, with the camera moving at the path's pace
along it, in one process that held the card (``flock``). The frame is the time between two frames; the thread's time is the median of the CPU time of a frame.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Path and features
     - Mean frame (ms)
     - Frames a second
     - 99th percentile (ms)
     - Thread (ms)
   * - ``garden_walk``, all
     - 41.2
     - 24.3
     - 47.9
     - 27.0
   * - ``garden_walk``, no bounce light
     - 29.7
     - 33.7
     - 43.2
     - 26.7
   * - ``garden_walk``, rays do not test alpha (``OPENGLCONTEXT_RAY_ALPHA=0``)
     - 27.2
     - 36.7
     - 36.8
     - 19.0
   * - ``garden_walk``, no rays and no bounce light
     - 24.2
     - 41.4
     - 46.3
     - 23.8
   * - ``garden_walk``, no sway (``--omit sway``)
     - 42.4
     - 23.6
     - 55.8
     - 15.6
   * - ``garden_canopy``, all
     - 40.9
     - 24.4
     - 43.3
     - 27.1
   * - ``garden_canopy``, no bounce light
     - 27.0
     - 37.1
     - 39.4
     - 23.1
   * - ``garden_rise``, all
     - 44.7
     - 22.4
     - 65.7
     - 21.4
   * - ``garden_rise``, no bounce light
     - 28.5
     - 35.0
     - 41.0
     - 23.6

The card's time by pass on the walk, from timestamps around each pass over 20 seconds, which serialise the passes, in milliseconds:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Pass
     - All
     - Rays do not test alpha
   * - bounce light's rays (960 by 540)
     - 11.3
     - 4.8
   * - traced reflections
     - 7.1
     - 2.8
   * - shadow mask
     - 4.5
     - 1.3
   * - lit surfaces
     - 4.4
     - 4.3
   * - bounce light's cache
     - 2.4
     - 1.2
   * - fog injection
     - 2.4
     -
   * - traced occlusion
     - 1.8
     - 1.0
   * - the passes of the frame
     - 42.5
     - 24.6

The scene does not reach 60 frames a second at this size, nor a 99th percentile of 33 ms. The alpha test of the rays is 14.0 ms of the walk's frame and the bounce light 11.5 ms; the processor is 27 ms a frame with the groups of the
trees moving and 16 without them, so the ray scene's top level and the static store's moving shapes cost 11 ms of it, and with the bounce light off the frame is bound by the processor and by the card
together. A broad-leaved tree is about 25,000 triangles, a palm 10,000, a shrub or a patch of grass 1,100; the lit pass costs 4.4 ms because each pixel is shaded once, after the depth pass, and reads the shadow mask.

Limits
------

* Grass, flowers and shrubs do not sway, and leaves have no flutter: the wind turns the groups a tree is built from.
* The people are not in the ray scene.
* The pond's water is not in the ray scene, so the bounce light has no glint from it; the traced water shades the pond itself, with the trees in it.
* A leaf's shade is that of the leaves above it: the bounce light gathers one bounce a frame, and the sun's light through the first leaf of a crown is
  scattered on by the leaves behind it as the cache fills, which takes about 400 frames.

