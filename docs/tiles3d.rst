Streamed 3D Tiles
=================

.. rst-class:: introduction

OpenGLContext streams worlds too large to load at once. Such a world is stored
as an **OGC 3D Tiles** tileset: a tree of tiles, each a **glTF** model, with
finer tiles below coarser ones. Each frame, the engine picks the tiles that
give enough detail for the current view, loads missing tiles on background
threads, and unloads tiles when their memory exceeds a budget. The tile meshes
can also be added to a physics world as colliders, so a character walks on the
same surface it sees and a car drives on it. The technical notes on this page
refer to code under ``OpenGLContext/loaders/tiles3d/``.

Use this for a large world. :doc:`GLinting Steel <glisteel>` drives one, and
:doc:`Baking a world <baking>` describes how to make one. A landscape that
fits in memory does not need streaming: see :ref:`Terrain & Landscapes
<terrain-heightfield>` for the height-field path, which the :doc:`forest demo
<terrain>` uses.

.. figure:: images/gallery/showcase/tiles-toronto.jpg
   :alt: A city of blocky buildings stretching to the horizon under a clear sky
   :class: shot

   An OGC 3D Tiles dataset streamed from an octree, refined by screen-space error
   as the camera moves. City of Toronto 3D massing, Open Government Licence.

Quick start: walk a generated world
-----------------------------------

``oglc-terrain`` is installed with the package. From a source checkout, run
``python -m OpenGLContext.bin.terrain_view`` instead:

.. code-block:: bash

   oglc-terrain                         # walk the default procedural world
   oglc-terrain --fly                   # start in free-fly
   oglc-terrain --extent 4096 --levels 4   # a bigger world with a deeper tree (85 tiles)
   oglc-terrain --dem heightmap.png --height-scale 600   # a real heightmap
   oglc-terrain path/to/tileset.json    # view an existing 3D Tiles tileset
   oglc-terrain --size 1280x720 --sse 12 --memory 512    # window + quality/budget

Controls:

- ``W A S D`` move, and ``Q E`` turn.
- Hold ``Shift`` to sprint. ``Space`` jumps.
- ``G`` switches between walking and flying. While flying, ``R`` rises and
  ``F`` descends.
- ``-`` and ``=`` decrease and increase the speed of flying and sprinting.
  Flying is fast, for crossing a large world quickly.

The world is covered with instanced conifers and knee-high grass. The
vegetation is regenerated around you as you move, and the sun casts shadows
through the trees. Trees and grass are alpha-cut textured cards (procedural
bark, pine-needle and grass-blade textures), not solid geometry.
``--density`` sets how dense the vegetation is (lower is faster), and
``--no-vegetation`` removes it. See :doc:`Vegetation <vegetation>`.

.. rst-class:: technical

For a procedural or DEM world, the ground near the camera is a detailed
textured patch that follows the camera, using a photographic CC0 material. The
coarse streamed tiles are used only when viewing a ``tileset.json``. Materials
come from **ambientCG** (CC0) through ``loaders/cc0.py``, cached under the
per-user app-data directory with a provenance manifest, with a procedural
fallback when offline. The download and each map extracted from its archive
are size-capped (``cc0.MAX_ARCHIVE_BYTES``, ``cc0.MAX_MEMBER_BYTES``).
``cc0.physical_material(name, tint=(1, 1, 1))`` returns a ``PhysicalMaterial``
wearing a material's colour, normal and roughness maps, or ``None`` where they
cannot be had; ``tint`` multiplies the colour. Foliage
textures and textured glTF prototypes are in ``loaders/tiles3d/foliage.py``
(grass, bark and needle generators, an optional CC0 bark, alpha-MASK cards,
instanced). Shadows are the engine's cascaded shadow maps
(``OPENGLCONTEXT_SHADOWS``; see :doc:`Shadow mapping <shadows>`).

.. rst-class:: technical

The viewer is ``bin/terrain_view.py``. It sets ``OPENGLCONTEXT_RENDERER=pbr``
and the GLFW backend itself, because terrain tiles are PBR glTF and their
per-vertex colours render only under the PBR pass. Keys are bound on both
key-down and character events, because some Wayland/GLFW setups deliver only
character events. The avatar is a character in the context's physics world
(``terrain_view.make_avatar``), stepped by the physics service once a frame; the
camera is put at its eye after the step, and the default free-fly navigator is
unbound so that the two do not both move it. The ground is a body that answers
its height from ``height_fn(x, z)``, the function the visible tiles were baked
from, so the floor needs no collision mesh and a body added to the context lands
on what is drawn. The trees and rocks within 32 m of the avatar are bodies too.
Vegetation is instanced (one shared prototype per layer) in two fields that
follow the camera (dense grass, sparse trees), with the full mesh near the
camera and a single cone far away. Water is a translucent plane at the water
level.

.. _tiles3d:

Viewing 3D Tiles datasets
-------------------------

.. rst-class:: technical

**3D Tiles support is experimental.** A city-sized dataset loads, streams and
can be walked. Known problems, recorded in ``plans/TILES3D-CITY-VIEWING.md``:
some tiles' geometry floats above the ground, the initial load fetches much
more of the dataset than the view needs, and the frame rate is around 30 fps
at city scale. The APIs described here may change.

``oglc-terrain`` works with generated and heightmap worlds. To open a
third-party OGC 3D Tiles dataset, such as a photogrammetry capture, a city
model or a GIS terrain, use ``oglc-view``:

.. code-block:: bash

   oglc-view path/to/tileset.json           # a local tileset
   oglc-view https://host/path/tileset.json     # stream a tileset from the web
   oglc-view tileset.json --sse 8           # more detail (lower screen-space error)
   oglc-view tileset.json --memory 1024     # bigger tile memory budget (MiB)
   oglc-view tileset.json --capture shot.png    # render one offscreen still, then exit

The source is a local path or an ``http(s)://`` URL. For a URL, the root
tileset, its tile content and any nested tilesets are fetched over the network
and cached on disk, so each tile downloads once. The cache is
``openglcontext/tiles3d`` in the user's cache directory:
``$XDG_CACHE_HOME`` (``~/.cache`` by default), or ``%LOCALAPPDATA%`` on
Windows. ``--cache-dir`` sets another. The viewer frames the whole tileset
at startup. Fly with the mouse and ``W A S D`` or the arrow keys. Tiles load
and unload by screen-space error as you move. The error is measured in the pixels of the picture the scene is drawn into: where
``temporalAA`` is ``taau`` that is ``renderScale`` of the window's height, so a window of 2160 rows drawn at 0.5 refines as one of 1080 does.

A tileset on the globe is in metres, and the viewer gives a walking avatar a person's size in it. A local tileset has no way to
say so in the specification's own fields, so one in metres says it in ``asset.extras``:
``{"unit": "metre"}``. Without it the avatar is sized against the extent of the dataset.

A dataset opens over its content unless it names a camera. ``asset.extras.camera`` is an eye and a target in the tileset's own
coordinates, ``{"camera": {"eye": [x, y, z], "target": [x, y, z]}}``, and the viewer starts there, with a walking avatar
standing at the eye. An ``--eye`` and ``--look-at`` on the command line take precedence over it.
A content file that several tiles name (a prop placed many times, a glTF node carrying ``MSFT_lod``) is parsed once while any tile
draws it: each tile gets the same nodes through a transform of its own, and their GL objects are deleted when the last of those
tiles is released. The file is read again when its size or time changes. The tiles' memory accounting still counts the file for each.
A picture file that several tiles name (a baked world's textures) is read, digested and decoded once; the second tile
that names it finds the first's texture by the file, its size and its time.
A dataset in metres opens with a near clipping plane no farther than 0.1 m, inside the walking avatar's 0.3 m radius.
``asset.extras.memory`` is the resident tile memory the dataset asks for, in MiB, for tiles large enough that the default
512 MiB evicts tiles about to be drawn again; a budget the caller chose (``--memory``, ``memory=``) is used instead.
A root document names the hour the dataset is seen at in ``asset.extras.environment``: ``sky`` and ``ground`` are lists of RGB
colours from the zenith (or nadir) to the horizon, ``light`` is one directional light (``direction``, ``color``,
``intensity``) and ``fog`` is exponential haze (``color``, ``range`` in metres). A second root document over the same tile
files is a second hour; the tiles are not read again for it. A part that is absent is not made, and one that cannot be
read is logged and left out (``OpenGLContext.loaders.tiles3d.environment``). ``fog`` also carries the medium that volumetric
fog and aerial perspective read (``extinction``, ``heightFalloff``, ``baseHeight``, ``anisotropy``, ``ambientIntensity``,
``aerialPerspective``, ``aerialDistanceScale``, ``sunGlow``, ``hazeSource``), ``weather`` makes a ``Weather`` node
(``wetness``, ``puddles``, ``overcast``, ``rainIntensity``, ``puddleScale``, ``windSpeed``, ``clock``), and ``dusk`` paints a
twilight or night sky that also lights the scene (``night``, ``sunAzimuth``, ``sunElevation``, ``cloud``, ``overcast``,
``haze``, ``brightness``, ``stars``, ``seed``, ``width``)::

    "asset": {"version": "1.1", "extras": {"environment": {
        "dusk": {"night": 0.8, "cloud": 0.4, "brightness": 0.6},
        "fog": {"color": [0.05, 0.07, 0.13], "range": 260.0, "extinction": 0.015, "heightFalloff": 0.04},
        "weather": {"wetness": 0.7, "puddles": 0.35}}}}

Volumetric fog and weather drawing are switched on in the context (:doc:`vulkan`, :doc:`weather`); the tileset says what is in
the air and on the ground. The environment sets nothing the tiles carry, so lit windows are in the tiles of the hour they were
baked at.
A dataset in metres also loads every tile within 80 m of the camera (``SURROUND_METRES``) whether or not it is in view, so what
lies beside or behind a walker is resident when they turn to it; only what is in view is drawn. The frustum tiles are culled against
takes the camera's position, the direction its view platform faces and the field of view it draws with, and has a near
plane of at most 1 m. The first tile with content on every branch of the tree, the coarsest picture of the whole dataset, stays
resident wherever the camera faces, so a turn toward ground not yet seen has those tiles to show until the finer ones arrive.

What the loader supports
~~~~~~~~~~~~~~~~~~~~~~~~

- Local files and ``http(s)://`` URLs for the root, tile content and nested
  tilesets, with an on-disk fetch cache.

- glTF/GLB and ``b3dm`` tile content. The loader unwraps a Batched 3D Model
  (``b3dm``) to its embedded GLB and renders it with the glTF loader.

- Box, sphere and geodetic ``region`` bounding volumes. Regions are converted
  to WGS 84 ECEF coordinates, as used by Cesium ion, Google Photorealistic 3D
  Tiles and most GIS tilesets.

- External (nested) tilesets. A tile whose content is another ``.json`` is
  loaded and added to the tree.

- Multiple contents per tile (3D Tiles 1.1 ``contents``), for example
  buildings and trees as separate glTF files in one tile.

- Tile transforms other than the identity.

- The glTF up axis. 3D Tiles frames are Z-up and glTF content is Y-up, so
  content is rotated a quarter turn into its tile's frame, as
  ``asset.gltfUpAxis`` specifies. The default is ``Y``. ``Z`` means the
  content is already in the tile frame, which is what the bakers in this
  project write. Without this rotation, a conforming export renders on its
  side.

The engine draws a Y-up world, so the viewer turns a Z-up dataset to match:

- A dataset in Earth-centred (ECEF) coordinates is moved to the origin, for
  32-bit float precision, and levelled at that point, so the ground lies in
  the XZ plane instead of tilting toward the centre of the Earth.

- A dataset in local coordinates is turned the same quarter turn as its
  content.

``--no-recenter`` turns off both, and shows the dataset in its own
coordinates.

.. rst-class:: technical

The loader is tested against Cesium's ``TilesetWithDiscreteLOD`` sample: a
``tileset.json`` with an ECEF root transform and a ``low→medium→high``
``b3dm`` chain of levels. The framed view selects the coarse tile, and flying
closer (or ``--sse 0.02``) refines to the finest. Like ``oglc-terrain``, the
viewer uses the core profile and the PBR renderer.

Limits
~~~~~~

- Point clouds (``.pnts``), instanced models (``.i3dm``), composite tiles
  (``.cmpt``) and implicit tiling (``.subtree``). The viewer skips these or
  reports an error, so Cesium's ``TilesetWithTreeBillboards`` (i3dm),
  ``TilesetWithRequestVolume`` (pnts) and ``SparseImplicit*`` samples do not
  render.

- Services that need an API key, such as Cesium ion and Google Photorealistic
  3D Tiles. The loader does not send authentication headers or tokens. Export
  or download the tiles first. Plain ``http(s)://`` tilesets stream without
  this.

- After a sudden camera jump, the view can have holes until the tiles for the
  new place load. With REPLACE refinement, a tile that has content and is an
  ancestor of a wanted tile is loaded too, while the budget is under 80% used,
  and is drawn in place of the finer tiles until they arrive. A camera inside a
  tile's bounds always refines it, so a tile of coarser detail over a dataset's
  middle is loaded as a fallback and not drawn once the finer ones are in.

.. _samples:

Sample datasets to try
~~~~~~~~~~~~~~~~~~~~~~

The `CesiumGS 3D Tiles sample tilesets
<https://github.com/CesiumGS/3d-tiles-samples>`__ (Apache 2.0) are small and
self-contained, and GitHub serves them without authentication. Stream them
directly from the URL, with no download step. These samples load:

.. code-block:: bash

   # Cesium "dragon": b3dm, an ECEF transform and a low/medium/high LOD chain
   oglc-view https://raw.githubusercontent.com/CesiumGS/3d-tiles-samples/main/1.0/TilesetWithDiscreteLOD/tileset.json
   #   add --sse 0.02 to load the finest level of detail over the network

   # 1.1 glTF-native scene: houses and trees, several glTF contents per tile
   oglc-view https://raw.githubusercontent.com/CesiumGS/3d-tiles-samples/main/1.1/MetadataGranularities/tileset.json

   # 1.1 multiple-contents plane
   oglc-view https://raw.githubusercontent.com/CesiumGS/3d-tiles-samples/main/1.1/MultipleContents/tileset.json

Each tile is cached on its first fetch, so later runs need no network. To use
a local copy instead, clone the repository (``git clone
https://github.com/CesiumGS/3d-tiles-samples``) and pass the path to
``…/1.0/TilesetWithDiscreteLOD/tileset.json``; the result is the same.

The viewer also opens a tileset you make with ``oglc-terrain`` (see
:ref:`Making a world <making>`), a world :doc:`baked from an authored
description <baking>`, :doc:`a city exported from OpenStreetMap <osmcity>`,
or your own captures exported to 3D Tiles (RealityCapture, Cesium ion,
py3dtiles, and others).

.. _tiles3d-generated:

Tiles made on demand
--------------------

A world that is endless, or cheaper to compute than to store, has no
``tileset.json`` to read. ``GeneratedTiles`` streams one from a **generator**:
an object that names the tiles near a point, bounds each, and builds a tile's
content when the camera comes near it. No tile exists before the camera asks
for it, and a tile is dropped when the camera is far enough away.

.. code-block:: python

   import math
   from types import SimpleNamespace

   from OpenGLContext.loaders.tiles3d.boundingvolume import BoxBV
   from OpenGLContext.scenegraph.basenodes import Group
   from OpenGLContext.scenegraph.generatedtiles import GeneratedTiles

   class Hill:
       def keys_near(self, point, radius):
           """Keys of the tiles within ``radius`` metres of ``point``."""
           first = max(0, int(-(point[2] + radius) // 64))
           return range(first, int(-(point[2] - radius) // 64) + 1)

       def bounds(self, key):
           """The tile's bounding volume, in world coordinates."""
           return BoxBV(...)

       def origin(self, key):
           """Optional: where the tile's local origin lies, in world coordinates."""
           return (0.0, 0.0, -(key + 0.5) * 64.0)

       def generate(self, key):
           """``(scene, nbytes)``; called on a worker thread, so no GL."""
           return SimpleNamespace(group=Group(children=[...])), nbytes

   terrain = GeneratedTiles(Hill(), reach=250.0, fovy=math.radians(60))
   sg.children = [terrain, ...]

   # once a frame, with the GL context current
   terrain.update_for_camera(eye, viewport_height)

A key is any hashable value: a segment number, a grid cell. ``scene`` is
anything with a ``group`` node to draw, as a loaded glTF has, and ``nbytes``
is what the tile counts against ``memory_budget``. The node runs ``workers``
loads at once (two by default), so ``generate`` is called from several threads
together: it reads shared state and does not change it. ``reach`` is how far from
the camera a tile is made, in metres, and ``retain`` how far one is kept
(a quarter more than ``reach`` unless given), so a camera at a boundary does
not make and drop the same tile every frame.

When the world a generator reads from changes, ``terrain.invalidate(match)`` takes a function of a key and drops the tiles it accepts (the
number dropped is returned). The next ``update_for_camera`` releases their GL objects, makes the ones within ``reach`` again from the
generator and leaves every other tile as it is, so an edit to one street rebuilds the tiles around it and none of the rest. The generator
answers with the new content from then on; a generator that works in child processes (``maker``) has to be changed in the children too.

A generator that defines ``origin(key)`` builds each tile around that point and
the tile is drawn translated to it. Vertices of a tile far from the world's
origin are then small numbers, which 32-bit floats hold to micrometres; world
coordinates of ten kilometres resolve to a millimetre and those of a hundred
kilometres to eight. The bounding volumes from ``bounds``
stay in world coordinates.

``update_for_camera`` makes the tiles now in reach, drops the tiles beyond
``retain`` and deletes their GL buffers, then runs one streaming tick: load on
the worker threads, upload up to ``max_uploads_per_update`` tiles, and draw the
tiles that are ready. Call it with the GL context current, as the deletion
needs one. ``prime(eye, viewport_height)`` repeats that until the view is
drawn, for the frame before the first.

Tiles made from materials the generator shares keep those materials when they
are dropped (``own_materials=False``, the default): deleting a tile deletes its
meshes and leaves the textures to the next tile. Pass ``own_materials=True``
for a generator whose every tile builds its own.

``dispose()`` deletes the GL objects of every tile drawn and empties the
tileset, so the node makes its tiles again at the next ``update_for_camera``.
``shutdown()`` stops the workers. Call both when the world is taken out of a
scene that goes on, ``shutdown`` alone when the program ends.

.. _tiles3d-processes:

Tiles made in worker processes
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``workers`` are threads, and the threads of one process share an interpreter
lock. While the render thread is running Python, a tile that takes 0.3 s alone
takes several seconds, and the tiles arrive after the camera has passed them.
``maker=("package.module:function", args)`` has the tiles built in ``processes``
child processes (two by default) instead:

.. code-block:: python

   class Hill:
       MAKER = "mygame.tiles:TileMaker"

       def assemble(self, key, payload):
           """Nodes from what a child made, on a worker thread of this process."""
           return SimpleNamespace(group=Group(children=[...])), payload.nbytes

   terrain = GeneratedTiles(Hill(), reach=250.0, maker=(Hill.MAKER, (seed,)))

   # in mygame/tiles.py, run in each child
   class TileMaker:
       def __init__(self, seed): ...
       def make(self, key):
           """The tile's arrays, and whatever else pickles; no node, no GL call."""

Each child calls the factory once, with ``args``, and ``make(key)`` for each tile
it is given; the payload goes back to the generator's ``assemble(key, payload)``,
which builds the nodes that share the parent's materials and returns the same
``(scene, nbytes)`` as ``generate``. ``generate`` is then not called. A child is a
new interpreter started with ``python -m``, so it holds no GL context and the
program's main module is not run again in it. It talks to the parent over a
loopback socket that needs a token the parent made for it, and ends when the
socket closes. Anything the payload holds has to pickle; a factory that raises, a
``make`` that raises and a child that stops each raise ``TileProcessError`` for
the tile, which is asked for again at a later update, and a stopped child is
replaced. A terminal's Ctrl-C reaches every child as well as the program: a child
ends on it, or on the parent closing the connection, without printing a
traceback, and a request it was making raises ``TileProcessInterrupted`` (a
``TileProcessError``) to say the program is ending. ``shutdown()`` stops the children;
:class:`~OpenGLContext.loaders.tiles3d.tileprocess.TileProcesses` is the pool
itself, for use without the node.

``GeneratedTileset`` is the tree underneath, usable with ``TilesetRuntime``
directly. Its root has no content and always refines; its children are the
tiles made so far, each a leaf. ``TilesetRuntime.discard(tile)`` releases what
a tile that has left the tree drew, and ignores a load of it still in flight.
``GeneratedTileset.invalidate(match)`` drops the tiles whose key ``match`` accepts and returns them. ``GeneratedTileset.clear()`` drops every tile made so far and the cached
generator results, so a restarted scene regenerates from nothing.

``openglcontext-hill-runner`` streams its hill this way, with the tiles made in worker processes.

.. _tiles3d-reach:

What a tileset may reach
------------------------

A ``tileset.json`` names its own tile files and nested tilesets. For a tileset
from anywhere other than this machine, whoever wrote it chose those URIs. They
follow the same rules as a glTF document's external references:

- A tileset served over ``http(s)`` may reference only its **own origin**: the
  scheme, host and port it was fetched from. The check is repeated on every
  redirect, so a tile URI cannot name another host or an address on the local
  network.

- A tileset loaded from disk may read only files **under its own directory**.

- Every tile file is **size-capped**: ``tiles3d.fetch.DEFAULT_MAX_TILE_BYTES``,
  256 MiB by default. For a dataset with larger tiles, pass ``max_bytes`` to
  ``read_bytes``.

- The files a world names in its ``extras`` -- the height and control maps, the
  tree table and each species' meshes and textures, the ground cover's cards
  and clumps, the zones document -- follow the same two rules. They resolve
  through ``tiles3d.fetch.beside(base, name)``, and a served world's files are
  fetched to the cache by ``tiles3d.fetch.local_copy(uri)``, so every reader
  is handed a path on this machine. A name outside the tileset's reach raises
  ``IOError`` and the world is not built, except for the zones document: a
  zones document that is refused or does not load is logged, and the world is
  built without zones.

The URL or path you give the viewer is not restricted: the viewer fetches what
you name, as ``curl`` would. The file it fetches is untrusted like any other.
Its size is capped, redirects of that first fetch must stay on the origin you
named (so a server cannot redirect it to a link-local address), and every URI
the file names follows the rules above. For a dataset split across two hosts,
pass your own resolver to ``build_runtime_tileset``. The rules are defined in
``loaders/resolver.py``; :doc:`Loading content you did not write <untrusted>`
describes them for every loader.

.. rst-class:: technical

The *number* of tiles a tileset may name is not limited. Each tile is capped,
and the loaded tiles are held to the memory budget, but a hostile tileset can
name any number of tiles and fill the on-disk fetch cache. This is recorded in
``plans/TILES3D-CITY-VIEWING.md``.

How it works
------------

A tileset is a ``tileset.json`` that describes a tree of bounding volumes,
with glTF meshes as tile content. Every frame, the runtime walks the tree. For
each tile it converts the tile's *geometric error* to a *screen-space error*
in pixels for the current camera. It refines a tile into its children only
while that error is above a threshold, so detail concentrates near the viewer.
Frustum culling skips tiles outside the view, which limits the number of
tiles in use.

.. rst-class:: technical

``screenspaceerror.py`` computes the perspective screen-space error.
``tileset.py`` parses the tree into world space; it parses box and sphere
volumes itself, because the py3dtiles reader rejects sphere volumes.
``traversal.py`` (``select_tiles``) returns a render set and a set of tiles
wanted soon. ``frustum.py`` extracts the frustum planes (Gribb-Hartmann) and
tests bounding spheres against them.

The traversal decides which tiles to stream:

- Wanted tiles that are not loaded are queued for loading in the background,
  nearest first.

- Finished loads are uploaded to GL, a limited number per frame.

- Tiles that are no longer wanted are unloaded, least recently wanted first,
  once the loaded tiles exceed the memory budget.

A tile that is still loading is replaced by its nearest loaded ancestor, so
the world gains detail as tiles arrive rather than showing holes.

.. rst-class:: technical

``loadmanager.py`` is the priority queue and worker pool; loads can be
cancelled. ``residency.py`` tracks each tile's state
(``UNLOADED→LOADING→READY→RENDERABLE``) and evicts least recently used tiles
under a byte budget. ``runtime.py`` (``TilesetRuntime.update``) runs these
steps each frame. Loading and glTF parsing run off the render thread; only
mounting and drawing run on the GL thread.

The runtime is mounted in the scene as a scenegraph node, ``TilesTerrain``, so
it renders, casts shadows and can be picked like any other geometry. Each
loaded tile can also add its mesh to a physics world as a static triangle-mesh
collider, which makes the terrain walkable.

.. rst-class:: technical

``scenegraph/tilesterrain.py`` is the node; call
``update_for_camera(camera, viewport_height, view_projection=…)`` each frame
before rendering. Given ``physics=``, a physics service, ``physics_colliders.py``
adds and removes a static body for each drawn tile through the runtime's
``on_drawn`` and ``on_evicted`` hooks. See
:doc:`Physics & Collision <physics>` for the character controller.

A tile's timed ``OGLC_hook`` content, the waves of tagged water, is moved by ``TilesTerrain.advance(when)``, which advances the scene
of each tile drawn once. A viewer calls it each frame through the scene it holds; an application with its own loop calls it with the
time in seconds.

.. _making:

Making a world
--------------

The engine has three ways to generate a tileset. Each writes a
``tileset.json`` with its ``.glb`` tiles and returns the tileset's path.

.. code-block:: python

   from OpenGLContext.loaders.tiles3d import procedural, dem

   # 1. Procedural: hills, canyon, lake, mountains (per-vertex coloured, with skirts).
   procedural.build_terrain_tileset("world/", extent=2048, levels=3, tile_res=33)

   # 2. A real heightmap (grayscale DEM from QGIS/USGS/SRTM, any format PIL reads):
   dem.build_dem_tileset("dem.png", "world/", extent=4096,
                         height_scale=600, base=-40, levels=4)

   # 3. Your own function y = f(x, z) (numpy arrays in, heights out):
   procedural.build_terrain_tileset("world/", height_fn=my_height_fn)

Mount the result and update it from the camera each frame:

.. code-block:: python

   from OpenGLContext.scenegraph.tilesterrain import TilesTerrain
   terrain = TilesTerrain("world/tileset.json", max_sse=16.0,
                          physics=context.physics)      # physics optional
   # in your render/idle callback, before the pass runs:
   terrain.update_for_camera(eye_xyz, viewport_height, view_projection=vp_matrix)

.. rst-class:: technical

A quadtree of depth *L* has ``sum(4**l)`` tiles for ``l`` from 0 to *L*-1.
Each tile is meshed at ``tile_res`` vertices per edge, so deeper tiles cover
less ground with the same vertex count, giving finer detail. The procedural
height field (value-noise fBM, ridged mountains, a carved canyon and a lake
basin) is ``procedural.terrain_height``; ``terrain_colors`` colours it by
height and slope. A skirt is dropped around every tile edge
(``terrain_patch(skirt_depth=…)``) so that no gaps show between neighbouring
tiles at different levels.

:ref:`Terrain profiles <terrainprofile>` describe the shipped landscape and
how to describe another. For a world with roads, water, vegetation and placed
props, use the octree baker instead; see :doc:`Baking a world <baking>`.

Tuning detail and memory
------------------------

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Setting
     - Effect
   * - ``--sse`` / ``max_sse``
     - Screen-space-error target in pixels (default 16). Lower gives more detail:
       more tiles, at a higher cost.
   * - ``--target-fps``
     - Frame rate to hold by raising the screen-space error (to at most four times ``--sse``) while frames are slower
       than it and lowering it again while they are well within it (``loaders/tiles3d/detail.py``). Off by default.
   * - ``--memory`` / ``memory_budget``
     - Budget for loaded tiles (default 256 MiB; ``--memory`` is in MiB,
       ``memory_budget`` in bytes). A smaller budget unloads tiles sooner.
   * - ``--extent``, ``--levels``, ``--tile-res``
     - World size in metres, tree depth (and so tile count), and vertices along
       each tile edge.
   * - ``prefetch_factor``
     - How far ahead finer tiles load before they are needed (default 2.0).
       Reduces tiles appearing late while you move.
   * - ``fallbacks``
     - Not an option: ``select_tiles(..., fallbacks=True)`` returns ``fallbacks``, the
       content-bearing ancestors of the wanted tiles, which ``TilesetRuntime`` loads
       first while under ``FALLBACK_HEADROOM`` (0.8) of its memory budget, with the
       coarsest content tile of every branch.
   * - ``max_releases_per_update``
     - On ``TilesetRuntime`` (default 1). How many evicted tiles have their GL objects deleted in one update; the
       rest wait for the updates after, so a budget that falls under many tiles at once does not cost one frame.
   * - ``hysteresis``
     - On ``TilesetRuntime`` (default 0). Keeps a tile refined until the error falls
       further below the threshold, so the level does not flicker at the threshold.
   * - ``backgroundUploads`` / ``OPENGLCONTEXT_BACKGROUND_UPLOADS``
     - On ``ContextDefinition`` (default off). Makes each tile's GL buffers on a thread of its
       own, through a context that shares the window's, when the tile is about to be drawn; the tile appears
       once they are made, and the frame it appears in makes only its vertex arrays. See
       :ref:`background-uploads`. ``TilesTerrain.use_uploads(context)`` attaches it; the viewer does so on
       its first update.
   * - ``--dem``, ``--height-scale``, ``--base``
     - Use a real heightmap. A negative ``--base`` lowers low areas below the water
       level, so they show as lakes or sea.

.. rst-class:: technical

``TilesetRuntime`` and ``TilesTerrain`` take these as constructor arguments.
Frustum culling is on when you pass a ``view_projection`` to
``update_for_camera``. Without it, tiles are chosen by distance only, which
suits tests but loads more tiles than a real view needs.

Caves, overhangs and other 3D shapes
------------------------------------

Tiles are ordinary glTF meshes, so terrain is not limited to a height surface.
A cave, an arch or an overhang is a tile with arbitrary geometry, streamed,
culled and collided like any other tile. A height field has one height per
point, so it cannot represent an overhang with open air between two solid
layers; a glTF tile can.

.. rst-class:: technical

``sample.build_overhang_tileset`` bakes a raised slab over the ground (solid,
then air, then solid) that streams, renders and gives a walkable collider. A
procedural cave baker (voxel or Transvoxel) would follow the same pattern.

Demos and tests
---------------

- ``oglc-terrain`` - the procedural/DEM viewer (above).

- ``oglc-view`` - stream and fly a real OGC 3D Tiles ``tileset.json`` (b3dm,
  region volumes, nested and ECEF tilesets).

- ``tests/tiles_landscape.py`` - an aerial view of terrain and vegetation.

- ``tests/tiles_walk.py`` - a first-person walk/fly.

- :doc:`GLinting Steel <glisteel>` - a full-size baked world streamed around a
  car, with its tiles as the surface the car drives on.

.. rst-class:: technical

The tests in ``tests/tiles3d/`` cover screen-space error, traversal,
residency, the load manager, the runtime, the frustum, procedural terrain,
DEMs, scattering and vegetation, geomorphing and skirts, and navigation
(gravity settles the avatar on the surface, walking follows it, flying
rises, and switching from flying to walking drops to the surface, including
on streamed colliders). Offscreen render regressions are in
``tests/unit/test_tiles_*_render.py``. Run the tile tests with ``python -m
pytest tests/tiles3d/``.
