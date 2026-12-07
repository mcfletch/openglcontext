.. _world:

Tiled worlds
============

.. rst-class:: introduction

``OpenGLContext.world`` makes a world of square tiles. A grid names the tiles near the camera, a generator fills each one with a block of
buildings, :doc:`GeneratedTiles <tiles3d>` makes them as the camera nears them and drops them as it leaves, and
``oglc-world-bench`` walks a street of them on an ``api='vulkan'`` context and records each frame. The plan for the world this
machinery is the first part of is ``plans/RT-OPEN-WORLD.md``.

.. _world-grid:

The grid
--------

``TileGrid(edge)`` is a grid of square tiles ``edge`` metres across on the ground plane. A key is ``(i, j)``: the tile whose square runs
from ``i * edge`` to ``(i + 1) * edge`` along x and from ``j * edge`` to ``(j + 1) * edge`` along z, measured from the grid's ``origin``.
y is up.

.. code-block:: python

   from OpenGLContext.world.grid import TileGrid

   grid = TileGrid(128.0)
   grid.key_of(300.0, -20.0)             # (2, -1)
   grid.origin((2, -1))                  # (320.0, 0.0, -64.0): the middle of the square, at y 0
   grid.bounds((2, -1))                  # a box from the grid's floor to its ceiling
   grid.keys_near((300.0, 1.7, -20.0), 200.0)   # tiles within 200 m of the ground under the point, nearest first
   grid.window((300.0, 1.7, -20.0), 3)          # the 3 by 3 tiles round it

A tile builds its geometry around ``origin(key)``, so its vertices are small numbers however far the tile is from the world's origin, and
:class:`~OpenGLContext.scenegraph.generatedtiles.GeneratedTiles` draws it translated there. ``window(point, n)`` holds ``n`` by ``n`` tiles
whatever the node's ``reach`` is: an odd ``n`` is centred on the tile holding the point and an even one on the corner of the tiles
nearest to it.

.. _world-generator:

A generator of tiles
--------------------

``GridTiles(grid, author, window=None)`` answers the generator protocol of ``GeneratedTiles`` (``keys_near``, ``bounds``, ``origin``,
``generate``) for a grid. What a tile holds is its *author's*: an object whose ``make(key)`` returns the tile's arrays and plain data, and
whose ``assemble(key, payload)`` makes the nodes from them and answers ``(TileContent, nbytes)``. The two halves are those of
:ref:`tiles made in worker processes <tiles3d-processes>`: ``generate`` runs them one after the other on a worker thread, and
``GeneratedTiles(maker=...)`` runs ``make`` in child processes, where a busy render thread does not slow it.

.. code-block:: python

   from OpenGLContext.scenegraph.generatedtiles import GeneratedTiles
   from OpenGLContext.world.blocks import BlockAuthor, BlockMaker
   from OpenGLContext.world.grid import TileGrid
   from OpenGLContext.world.tiles import GridTiles

   grid = TileGrid(128.0)
   author = BlockAuthor(grid, materials, BlockMaker(seed=1, edge=128.0))
   city = GeneratedTiles(GridTiles(grid, author), reach=300.0)
   scene.children.append(city)

   # once a frame
   city.update_for_camera(eye, viewport_height)

A tile is a few large static shapes, one for each material, whatever it holds. The render pass spends CPU in proportion to the shapes of a
frame and the device pass makes a shape's statics on the render thread, so a tile of a hundred buildings as a dozen shapes costs a tenth of
the same tile as a hundred and twenty. ``static_shape(geometry, material)`` makes the shape: a static mesh nothing else repeats, which the pass
pools and does not hash.

.. _world-blocks:

Blocks of buildings
-------------------

``BlockMaker`` and ``BlockAuthor`` fill a tile with one city block: a ring of buildings of 3 to 9 storeys round a courtyard, with half a
14 m street along each edge of the tile. ``plan_tile(key, seed, edge, street)`` places the buildings and is a function of the seed and the tile's
key alone. The buildings are built with :class:`~OpenGLContext.scenegraph.facade.FacadeKit` (:doc:`facades`): walls with window openings,
reveals, sills, frames and a lit room behind each lit window, slabs, balconies, and roofs with plant. The pieces of every building are gathered by
role, so a tile of 21 buildings is 15 shapes, 28,000 triangles and 3 MB of arrays.

``levels=2`` makes each tile twice, with every detail and as flat walls with a picture of the room in each opening (about a fifth of the
triangles), and the tile is then a ``ScreenCoverageLOD`` that draws the second beyond ``handover`` metres from its middle.

``BlockAuthor`` takes a materials table by name: each role of a facade kit (``slab``, ``reveal``, ``frame``, ``glass``, ``room``,
``roof``, ``plant``, ``metal``), each wall (``brick``, ``brick_dark``, ``concrete_wall``, ``render_warm``, ``spandrel_glass``), and ``ground``
and ``pad``. ``OpenGLContext.world.bench.showcase_materials()`` makes one from the showcase's materials.

.. _world-bench:

Walking a street of tiles
-------------------------

.. code-block:: console

   $ oglc-world-bench --size 3840x2160 --render-scale 0.5
   $ oglc-world-bench --tiles 1 2 3 4 --levels 2 --processes 2 --json walk.json
   $ oglc-world-bench --size 1920x1080 --tiles 3 --no-rays

The camera walks along a street of the grid at ``--speed`` metres a second for ``--seconds``, by the clock, while a square window of
``--tiles`` by ``--tiles`` tiles streams round it: ``--tiles 1 2 3 4`` is the cost of 1, 4, 9 and 16 tiles, one run for each. The window is drawn
with a sun, traced shadows, reflections and occlusion (``--no-rays`` leaves them out), and temporal upscaling when ``--render-scale`` is under 1.
The command needs ``OpenGL.vk``; on a machine with a GPU it takes the hardware device (``OPENGLCONTEXT_VULKAN_ADAPTER=hardware``) and
``--software`` takes the software rasteriser, which tells nothing about speed.

Every frame is recorded by the pass and then waited for, so the figures separate the CPU's part from the card's part:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Column
     - Meaning
   * - ``med ms``, ``p99 ms``, ``worst``
     - the frame as the longer of the CPU's part and the card's (recording and drawing overlap in a loop that does not wait)
   * - ``cpu med``
     - the CPU's part: the streaming tick, and the pass recording the frame and submitting it
   * - ``gpu med``, ``gpu p99``
     - the time from the submission to the device idle again
   * - ``tris``
     - triangles the pass submitted in every pass of the frame (depth, shadow, lit, mirror): ``RenderStats.triangles``
   * - ``traced``
     - triangles of the ray scene, each counted once for each placement (``RayScene.triangles``)
   * - ``MB``, ``AS MB``
     - device memory the pass's device holds, and the part of it that is the ray scene's acceleration structures (``RayScene.structure_bytes``)
   * - ``spikes``
     - frames over twice the median and 8 ms over it; ``arrived`` counts the tiles that appeared

``--json`` writes each run's figures and every frame's record. :class:`~OpenGLContext.world.measure.FrameRecord` names the fields of a frame
and :func:`~OpenGLContext.world.measure.summarise` makes the figures, with each spike listed with the tiles that arrived and dropped in it.

.. _world-limits:

Limits
------

- A tile is one block: the buildings are the showcase's looks, and there is no street furniture, vegetation, population or colliders yet.
- Every tile is a leaf of the generated tileset. There is no coarse parent for a tile that is far away, so the number of tiles is the number of
  shapes drawn; ``levels=2`` chooses a flat level of each tile by distance, and keeps both resident.
- ``GeneratedTiles`` releases a tile with ``GLTileUploader``, which deletes GL objects; under ``api='vulkan'`` there are none, the call logs a
  warning once and the device frees a tile's buffers when its nodes are collected.
- The measured time of a frame on a machine that other work uses is a ceiling; ``flock`` on a lock file taken by the other work makes the figures comparable.
