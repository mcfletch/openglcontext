.. _facades:

Facades and Rooms
=================

.. rst-class:: introduction

``OpenGLContext.scenegraph.facade`` builds the faces of buildings as geometry with depth: a wall round each window opening, the
opening's reveals, a sill, a frame, and a lit room behind every lit window. ``OpenGLContext.scenegraph.interiors`` paints those
rooms into one atlas picture. The parallax between the frame, the back wall and the side walls is the geometry's own, so it holds
under any camera, in shadows and in traced reflections, and the materials involved are ordinary ones.

.. code-block:: python

   import numpy as np
   from OpenGLContext.scenegraph import facade, interiors
   from OpenGLContext.scenegraph.imagedata import ImageDataTexture
   from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

   picture, atlas = interiors.room_atlas(columns=8, rows=6, cell=48, seed=1)
   kit = facade.FacadeKit(atlas)
   rng = np.random.default_rng(1)

   front = facade.Face(a=(-10.0, 8.0), b=(10.0, 8.0), floors=5)      # 20 m wide, facing +z
   kit.add_face(front, facade.WindowStyle(), rng)
   kit.add_slabs(front, facade.WindowStyle())
   kit.add_roof((0.0, 0.0), (20.0, 16.0), front.height, rng)

   rooms = PhysicalMaterial(baseColor=(0.02, 0.02, 0.02), emissiveColor=(1, 1, 1), emissiveStrength=2.5,
                            emissiveTexture=ImageDataTexture(image=PIL.Image.fromarray(picture)))
   for role, geometry in kit.geometries().items():
       ...                     # one shape of `geometry` in the material of `role`

.. _facades-kit:

The kit
-------

A ``FacadeKit`` gathers the pieces of any number of buildings by *role*, in world space, so that one shape of each role carries every
building. The roles are ``wall``, ``slab``, ``reveal``, ``frame``, ``glass``, ``room``, ``roof``, ``plant`` and ``metal``
(``facade.ROLES``); ``kit.geometries()`` returns the :class:`~OpenGLContext.scenegraph.surfaces.Geometry` of each role that holds a
quad, and the caller gives each its material. A building that needs another wall material uses a kit of its own and the roles
other than ``wall`` of the kits are merged with ``surfaces.merge``. The geometry is flat shaded, every quad with its own four
vertices, and a wall's texture coordinates are in repeats of ``WindowStyle.tile`` metres.

A ``Face`` is a rectangle standing on ``base`` metres up, from the plan point ``a`` to ``b``, ``floors`` storeys of ``floor_height``
metres (3.4). Seen from outside ``a`` is on the left, so a building is built from its faces in the order front (+z), +x, back, -x with
``a`` and ``b`` at the corners of the footprint in that sequence; ``face.outward`` is the normal and ``face.at(u, v, w)`` the world
point ``u`` metres along the face, ``v`` up and ``w`` out.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Method
     - Builds
   * - ``add_face(face, style, rng, detail=2, ground=True)``
     - The wall as quads round the openings, each opening's four reveals, a sill and a frame (a bar on each side, a mullion in a wide
       window and a transom), and then either a pane of glass (a dark window) or a room (a lit one). Returns the array of which
       windows are lit. ``ground=False`` leaves the lowest storey without windows.
   * - ``add_wall(face, style)``
     - A plain wall with no openings.
   * - ``add_slabs(face, style, every=1, front_only=False)``
     - The edge of every ``every``-th floor as a band a little proud of the wall, and a coping. ``front_only`` builds each band's front
       alone, a third of the quads.
   * - ``add_balconies(face, style, rng, share, depth)``
     - A slab, a top rail and a front of upright bars on a share of the bays above the lowest storey.
   * - ``add_fire_escape(face, u, style, width)``
     - A landing at each floor and a flight between them, with rails.
   * - ``add_roof(centre, size, y, rng, parapet=1.0, plant=1.0, detail=2)``
     - The roof's membrane, a parapet round it and plant: air-handling boxes, a stair or lift penthouse, a water tank on a stand, vents
       and a mast. ``parapet`` scales the wall's height, 0 for none, and ``plant`` the amount, 0 for none. At ``detail`` -1 the
       parapet is the outward faces of its four walls and the plant leaves out its vents and the thin parts of its boxes, tanks and masts.
   * - ``box(face, u0, v0, w0, u1, v1, w1, role)``
     - A box in a face's frame, for what the methods above do not make.

``WindowStyle`` lays the windows out, in metres: the ``pitch`` of a bay (3.4), the ``width`` (1.9) and ``height`` (1.7) of a window with
its ``sill`` 0.9 above the floor, the ``reveal`` depth (0.22), the ``depth`` range of a room (3 to 5), and the shares ``lit`` (0.85,
the windows of a lit floor that show a room), ``lit_floors`` (0.55), ``dim`` (0.08, windows of an unlit floor that show one anyway),
``blank`` (0, columns with no window) and ``narrow`` (0.2, columns with a narrower one). A window is placed in the middle of each bay,
and the columns are the same on every floor. The same ``rng`` makes the same building.

.. _facades-detail:

Detail by distance
~~~~~~~~~~~~~~~~~~

``detail`` is how much of a face is built, and a quad costs the same on the screen whatever its distance, so a face far from the camera is
built with less:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - ``detail``
     - A lit window is
     - Quads for a lit window
   * - 2
     - four reveals, a sill, a frame of six bars (seven in a wide window) and a five-quad room
     - 17 or 18
   * - 1
     - four reveals, a sill and the room's back wall
     - 7
   * - 0
     - a flat picture of the room in the opening, no reveals
     - 1
   * - -1
     - a flat picture of the room 5 cm in front of the wall, which has no openings
     - 1

A dark window is four reveals, a sill, a frame and a pane (13 quads) at detail 2, and a pane alone at 0 and -1. A wall costs about one quad for
each window and one for each storey at detail 0 and above, and one quad at -1.

.. _facades-levels:

Levels of one building
~~~~~~~~~~~~~~~~~~~~~~

A face takes the same draws from ``rng`` at every detail, and ``add_roof`` does too, so the windows lit at detail 2 are the ones lit at detail -1.
``facade.replay(rng, count)`` yields ``count`` generators, each in the state ``rng`` was in when the call began, and leaves ``rng`` where one
build leaves it. A builder that takes the same draws at each level then builds a building once for each:

.. code-block:: python

   for level, draws in enumerate(facade.replay(rng, 3)):
       build_block(draws, kits[level], detail=(2, 1, -1)[level])

Balconies and fire escapes take draws too, so a builder that leaves them out of a coarse level takes the draws all the same, into a kit it
throws away. ``kit.add_slabs(face, style, front_only=True)`` and ``add_roof(..., detail=-1)`` are the coarse level's slabs and roof.
The kits' geometry of each level goes to ``scenegraph.cells.CellLevels``, which makes the levels of each cell a chain that the
render pass chooses among by the camera's distance (:ref:`lod-cells`).

.. _facades-rooms:

Rooms
-----

``interiors.room_atlas(columns, rows, cell, seed)`` returns ``(picture, atlas)``: an ``(H, W, 3)`` uint8 picture and the
``RoomAtlas`` that locates its cells. The picture holds ``columns * rows`` rooms, each a block of 2 by 2 cells of ``cell`` pixels: the back
wall, a side wall, the ceiling and the floor, whose pictures are in the colour of the room's light and brighter at the far end. Room ``n``
is of kind ``interiors.KINDS[n % len(KINDS)]``: a living room under a lamp, an office under tubes, a television's glow, a curtain lit from
behind, a blind half down, a kitchen, a bedroom, shelves of books, a dark room or a club in violet and cyan. A fifth of the rooms are
dim. ``atlas.uv(variant, part)`` is the texture-coordinate rectangle ``(u0, v0, u1, v1)`` of a cell, without its three-pixel border,
which repeats the cell's edge so that a filtered read at its edge does not find the next cell. ``variant`` may be an array.

The picture is what a surface gives off, 0 to 1. The material of the ``room`` role wears it as its emissive texture and scales it with its
emissive strength, 2.5 to 3 at most: under ``lights.emissiveThreshold`` (3 by default) the rooms are seen and light nothing, so a skyline
of ten thousand lit windows adds no light to the frame.

.. _facades-cost:

Cost
----

Geometry is drawn through the pass's pooled store of static meshes. The cost is in vertices: four for each quad, 48 bytes each. The showcase's
skyline (150 blocks and a row of mid-rise buildings) is three levels of 486,000, 297,000 and 47,500 triangles in 107 cells, which is 1.66
million vertices and 80 MB, all of them resident. A view draws one level of each cell it can see: 82,000 to 108,000 triangles of the skyline on the
showcase's camera paths, and a ray scene that holds the flat level has 47,500. The figures are those of the petrol station of openglcontext-raytrace-demo. Setting ``castShadow``
false on the shapes of ``reveal``, ``frame``, ``glass`` and ``room`` leaves their quads out of the shadow maps.
