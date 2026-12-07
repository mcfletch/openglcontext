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
