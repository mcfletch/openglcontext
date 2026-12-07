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
* The grass bank wears one lawn map 144 m long that does not repeat (``bridgeflora.lawn_maps``): mown in stripes, patches of lush, yellowed and straw grass,
  clover with white flowers, dandelions, leaf litter, trodden earth where three desire paths cross it to the water, and a fringe of long growth along the cut
  edge of the promenade. Where a camera path comes within 11 m of the lawn, tufts of grass stand on it, 28 to the square metre within 4 m of the path and none beyond 11 m,
  with a filler of short growth, 70 to the square metre, within 2.5 m: two crossed cards cut out by the alpha of a picture of blades that are dark at the foot and yellow at the tip, which let light through
  (``diffuseTransmission``) and cast no shadow of their own. Beside them are clipped hedges with a leaf-clump surface and cards of leaves standing out of it,
  and drifts of shrubs (laurel, olive, white and pink hydrangea, lavender): stems that fork, under cards of sprigs of leaves with veins, in five tints, whose vertex
  normals bend away from the shrub's centre so that it shades as a rounded mass (``bridgeflora``, ``bridgeplanting``).
* The buildings that front the street and the canal are built, not textured (``daytown.py``, ``bridgefacade.py``): each wall is the wall itself in strips around
  every opening, with the reveal of the opening, a pane wearing a picture of a room (curtains, a blind, a lamp, shelves), frames, sills and lintels, shutters,
  balconies with railings, awnings of striped canvas, air conditioners, down pipes, a cornice, and on the ground floor a shopfront with a fascia that
  names the shop. The stone, brick, render and concrete of the walls have a stain below every sill and streaks from the head down. The roofs are hipped tile with
  chimneys and pots, or flat with a parapet, a plant room, a tank on legs and aerials. Blocks beyond the street's front rows have the walls, reveals and glass; the towers
  that stand out to 900 m are glass and concrete walls of bays that repeat (``bridgemap.bay_tile``), whose glass is smooth and not metallic, so traced reflections
  show the sky in it. Nothing glows.
* Cars, people, cyclists, a dog, palms, trees, lamps, benches and bins are the assets above, with their lights and glow taken out. Two
  cars and two bicycles drive the street on routes.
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
serialise the passes, in milliseconds, medians.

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
     - 24.8
     - 40.3
     - 41.4
     - 24.3
   * - ``underpass``
     - no bounce light
     - 17.4
     - 57.3
     - 27.5
     - 16.5
   * - ``quay``
     - all
     - 32.8
     - 30.5
     - 45.1
     - 29.0
   * - ``quay``
     - no bounce light
     - 26.6
     - 37.6
     - 39.4
     - 22.0
   * - ``rise``
     - all
     - 25.8
     - 38.8
     - 41.5
     - 24.8
   * - ``rise``
     - no bounce light
     - 20.1
     - 49.8
     - 29.0
     - 16.2
   * - ``canal``
     - all
     - 33.2
     - 30.1
     - 46.3
     - 29.8
   * - ``canal``
     - no bounce light
     - 26.5
     - 37.7
     - 39.3
     - 22.1
   * - ``lawn``
     - all
     - 30.2
     - 33.1
     - 43.5
     - 25.2
   * - ``lawn``
     - no bounce light
     - 24.1
     - 41.5
     - 33.7
     - 17.3

The same paths drawn by the first version of ``oglc-bridge`` (a scene of boxes with flat textures, with the same lights and options), measured in the same interval:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Mean frame (ms)
     - ``underpass``
     - ``quay``
     - ``rise``
     - ``canal``
     - ``lawn``
   * - the scene of the first version of ``oglc-bridge``, all features
     - 22.4
     - 27.2
     - 24.1
     - 28.8
     - 25.7
   * - this scene, all features
     - 24.8
     - 32.8
     - 25.8
     - 33.2
     - 30.2
   * - the first version, no bounce light
     - 16.2
     - 22.4
     - 17.3
     - 22.8
     - 19.3
   * - this scene, no bounce light
     - 17.4
     - 26.6
     - 20.1
     - 26.5
     - 24.1

The scene is 2 to 6 ms (14 per cent on average) slower than the first version's with every feature on and 1 to 4 ms with the bounce light off,
and none of the paths reaches 60 frames a second at this size or a 99th percentile of 33 ms. The bounce light costs 6 to 7 ms of the frame in both scenes. The card's
passes that grow with the scene's content are the bounce light's rays (1.4 to 2.1 ms), the traced reflections (0.5 to 1.4 ms), the lit surfaces (0.5 to 1.1 ms) and, where the canal
fills the lower third of the frame (``quay``, ``canal``), the traced water (1.7 to 2.0 ms), whose reflections meet a richer scene and whose surface carries the films.

The shapes that were added, each left out with ``--omit``, change the card's time by about this much, as the median of the passes' sum on the paths where the runs stayed steady
(``underpass``, ``rise``, ``lawn``): ``flora`` (shrubs, hedges and tufts; 175,000 triangles in 280 shapes) 0 to 4 ms, following the number of tufts in view; ``dress`` (girders, trays, decals,
steps, boats, a barge and rafts) 2 to 3 ms; ``facades`` (the built walls of the front rows, about 440,000 triangles in 470 shapes) 2 to 3 ms; and ``films`` (the water's oil, litter and foam)
0.3 to 0.5 ms of the water pass where the canal is small in the frame and 2.8 ms where it fills a third of it. Other processes shared the card and the processor in these runs
(a load average of 11 to 17), which moves the frame time of a run by 10 to 25 ms and the card's by 1 to 3 ms, so the frame means above are from a run in a quiet interval (a load average under 2)
and the per-shape figures are the card's, to within 2 ms.

The levers that cost the least in how the scene looks are the number of tufts (within 11 m of a camera path, two crossed cards each), the share of facades built with frames, sills, shutters
and balconies (``DayTown.near``) and the cell the shapes are merged within (``Flora.cell``). On the shortest paths the frame is 3 to 6 ms longer than the card's passes, so the processor binds it.

Limits
------

* Water is not in the ray scene, so the bounce light does not gather the canal's glints or its caustics, and the underside of the deck takes no
  sparkle from it. The traced water shades the canal itself, with its caustics on the bed.
* Vegetation cards (palms, trees, hedges) are not in the ray scene either, and are lit by the bounce light as surfaces: their shade is
  darker than a path trace's. The people and the other skinned meshes are not in it.
* The tufts, shrubs and hedges are alpha-cut cards, whose alpha the rays do not test: the tufts are left out of the shadow rays, and the bounce light that reaches the lawn in the
  deck's shade is little, so the tufts there are fewer, shorter and nearly black. The tufts stand only within 11 m of a camera path; a camera elsewhere sees the lawn's map alone beyond it.
* The water's films fade where a pixel is wider than their pattern (the litter at 3 cm a pixel, the foam lines at 12 cm), so the canal is clean-looking at a distance of a hundred metres; what collects at a
  wall and the bank is rafts of cards at the water's level.
* The irradiance cache covers 16 m about the camera horizontally and 8 m vertically, so the underside is lit from the rays of the
  pixels within ``--gi-far`` and from the cache beyond, to the cache's resolution of 1 m.
* The bounce light is one bounce a frame gathered over frames; a view that is moved quickly shows the light of the places it has left for some tens of frames.
