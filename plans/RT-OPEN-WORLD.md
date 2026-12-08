# A walkable ray-traced world of tiles

**Status:** planned 2026-12-07 on branch `vk-world`. Phase 1 (this plan and the tile prototype in `OpenGLContext/world/`) is built. The work packages below are the rest. The state of the branch, the commands and what to measure first on the 3060 Ti are in [RT-OPEN-WORLD-HANDOFF.md](RT-OPEN-WORLD-HANDOFF.md).

## Goal

Set by the maintainer 2026-12-07: extend the three Vulkan demo areas (the petrol station at dusk, the bridge and canal, the garden) into one multi-tile world
with a cityscape between them, so that the cost of distant geometry shows in a frame time, and so that a player can walk from one area to the next, and later drive.
The renderer's goal is AAA quality at interactive rates on a 3060 Ti-class card (8 GB), measured today as 60 frames a second mean and a 99th percentile frame of at most
33 ms at 3840x2160 drawn from 1920x1080 with `temporalAA='taau'`. The plan says what 1440p native and 1080p native cost relative to that.

## Summary of decisions

- The world is 20 by 10 tiles of 128 m: 2,560 m by 1,280 m. The three areas sit on one east-west spine. The walk from the station to the garden is about 2.2 km: 26 minutes at 1.4 m/s, 7.3 at 5 m/s, 2.4 at 15 m/s. The benchmark walk is out and back along the spine.
- The ground is flat inside the world and rises only as a backdrop outside it. Streets are the tile grid: 14 m wide, 24 m on every fourth line.
- A tile is a few large static shapes, never one shape for each building. The tile prototype makes a block of 21 buildings as 15 shapes, 28,000 triangles and 3 MB of arrays.
- Distance is handled by a hierarchy of tiles (HLOD): full tiles within 192 m, merged flat tiles to 448 m, massing boxes to 1,100 m, silhouettes to 2,000 m. About 60 nodes and 560 shapes are resident at any place in the world.
- The ray scene holds a flat proxy of each tile, never the window detail. One top-level structure covers a bottom-level structure for each shape, held in one block of placements for each tile, so a tile arriving costs the tile and not the world.
- There is one sun, one sky and one clock (`TimeOfDay`, an engine node). Rain is a region of the world (`WeatherRegion`, an engine feature). The engine has neither today.
- Areas that take 20 to 35 s to build are baked once into tiles and streamed. The cityscape is generated at run time in child processes and cached.
- Budget on the Radeon 8060S: 13 ms of GPU and 11 ms of CPU a frame at 4K from 1080p, which leaves 22% for what cannot be measured on a 3060 Ti. A governor holds the rest.
- The measured single scenes do not fit that budget today: they take 25 to 56 ms. The plan allocates the gap to named passes and names the change that closes each.

## What exists

| need | what the engine has | gap |
|---|---|---|
| streaming tiles made on demand | `GeneratedTiles`, `GeneratedTileset`, `TileGenerator` (`keys_near`, `bounds`, `origin`, `generate`), child-process makers (`TileProcesses`) | tiles are all leaves, so there is no coarse parent; `GLTileUploader` releases GL objects and warns under Vulkan |
| streaming baked tiles with HLOD | `TilesetRuntime`, REPLACE refinement, screen-space error, `opengl_towns` bakes a town (`tiles-fantasy-city`) | one town centred on the origin; no multi-town world |
| facade buildings | `FacadeKit` (detail 2, 1, 0), `interiors.room_atlas`, `skyline.BLOCK_LOOKS` | looks and materials live in `bin/showcase`; the three levels are not a tile hierarchy |
| cells and levels | `CellLevels`, `RayProxy`, `visibleToRays`, level warm-up (branch `vk-citylod`, not merged) | merge first |
| roads | `road_mesh`, `RoadProfile`, `roadworks.bridge_meshes`, `RoadCourse`, `RoadColliders`; `opengl_towns.roadnet` (plan geometry) | no network, no junctions, no lane centrelines in the engine |
| terrain | `HeightField`, `SplatTerrain`, `GroundPatch`, `HeightFieldColliders`; draws on Vulkan, not in the ray scene | no carving of roads outside the editor package |
| water | `water_ribbon`, `water_surface`, `rayTracedWater` | the sheet is not in the ray scene; no swim volume sets `platform.submerged` |
| physics | Jolt world on its own thread, collider sources, `Context.follow(view='eyes')`, `maxBodies` 65,536 | tile colliders cook on the render thread; no per-frame budget |
| sky and weather | `Weather` (one, global), `Fog` (one bound), `dusk_panorama`, `WeatherSky`, `DirectionalLight` | no time of day, no regional weather, the panorama paints on the CPU in 0.7 s at 1024 wide and 3.6 s at 2048 |
| people and cars | `CharacterModel` figures, instanced skinned crowds, cars on interpolator routes | no figures or cars in the ray scene; no traffic AI |
| measurement | session telemetry, `tools/walkthrough.py`, `WalkRoute`, `LoopTrace` | no triangles drawn or traced, no per-tile arrival cost |

## 1. World layout

### Grid

Tiles are 128 m on a side, keyed `(i, j)`, i east and j south, 20 by 10. x = 128 i and z = 128 j. A tile holds one city block of 114 m with half of a 14 m street along each edge. 128 m is the length a 10 to 14 m street leaves a block that fits two plots deep with a courtyard, and a size the prototype makes in 90 to 130 ms.

World size is 2,560 m by 1,280 m. That is 200 tiles at the finest level and 5.6 million triangles if every tile were drawn in full, which is why the hierarchy below exists.

### The spine and the three areas

All three areas sit on rows 3 and 4. The spine is the street along the north bank of the canal.

| area | tiles | size | what it keeps from its demo |
|---|---|---|---|
| A: petrol station district | i 1 to 3, j 3 to 4 | 384 x 256 m | forecourt, canopy, mast, road with traffic, palms; its 14 towers and 150 blocks become the cityscape east of it |
| B: bridge and canal | i 8 to 11, j 3 to 4 | 512 x 256 m | street, canal, quay, banks, the highway on piers, brick and glass buildings |
| C: garden | i 16 to 19, j 3 to 4 | 512 x 256 m | lawn, promenade, pond, trees, borders, benches, the river bend |

What the areas weigh, built at `detail` 0.25 as each demo builds for tests (the bridge is `vk-bridge2` at `b54376a9`):

| area | build time | shapes | triangles | lights |
|---|---|---|---|---|
| A: station | 20.6 s | 779 | 1,283,000 | 55 |
| B: bridge and canal | 27.0 s | 1,554 | 2,391,000 | 1 |
| C: garden | 37.2 s | 536 | 1,279,000 | 1 |

Taken whole they are 2,869 shapes and 4.95 million triangles, so a world that holds them as scenes pays the per-shape CPU of 2,869 shapes (8 microseconds a shape a frame in the prototype below, 23 ms) and cannot drop any of them. Cut into tiles and merged by material they are about 25 shapes a tile, 550 for the 22 tiles. Their triangles are about 160,000 to 300,000 a tile at L0 over the tiles they cover, which is 6 to 10 times a cityscape tile (the station's count includes its skyline, which the cityscape replaces), so an area has a coarse level for each tile too (`opengl_decimate`), and the resident triangles with the camera inside an area are about 2.5 million, not 760,000.

The canal runs east-west along the border of rows 3 and 4 from B to the garden, where it widens into the river bend. A footbridge 100 m east of the viaduct (built with `roadworks.bridge_meshes`, not part of the B demo) takes the walker to the south bank. The highway of B continues as a north-south expressway on piers (`viaduct.py` with bents every 25 m) across the whole world at x = 1,280 m, which gives the driving phase a road and the walker something to stand under.

Distances along the walk (centre of A to centre of B to centre of C): 960 m and 1,020 m, 2.2 km with the detour over the footbridge.

| pace | minutes for 2.2 km |
|---|---|
| 1.4 m/s walking | 26 |
| 5 m/s running | 7.3 |
| 15 m/s driving (the benchmark pace) | 2.4 |

The route is out and back for the benchmark, because a repeatable walk in both directions measures streaming ahead of the camera and behind it. A ring road along row 1 joins the two ends for play and is part of the driving phase, not of the benchmark.

### Districts of the cityscape

| district | tiles | content |
|---|---|---|
| downtown | i 5 to 7, j 1 to 6 | towers of 120 to 330 m on set-back tiers (`skyline.plan_towers`), glazed and office blocks of 8 to 10 storeys at the base |
| mid-rise mixed use | i 4 to 8 outside downtown, i 12 to 14 | tenement, flats and office looks of 4 to 8 storeys, shopfronts on the ground floor of the spine |
| residential | i 12 to 15 and j 6 to 9 | flats and tenement looks of 3 to 5 storeys, trees and parked cars |
| industrial edge | j 8 to 9 and i 0 | warehouse looks, 2 to 3 storeys of 4.2 m, yards |
| backdrop | the ring outside the grid | low massing and terrain to the horizon, never walkable |

A district is a function from a tile key to the parameters of `plan_tile` (the range of storeys, the weights of the looks, the share of towers). The authored areas replace the generated tiles they cover; a transition tile on each side of an area makes the street cross-section of the area match the 14 m street of the grid.

### Terrain

The ground inside the grid is flat to within 0.5 m, with the garden's own swells of 1 m and the canal's cut of 7 m (the section `bridgeplan.ground_height` already describes). Flat ground needs no grading of streets, building bases, lamp posts and colliders, and the engine has no road-carving machinery outside the editor package. Outside the grid a `HeightField` of 4 km at 513 samples (8 m, one draw) rises to 60 m as a backdrop with a wall of buildings and a river in front of it, so the edge of the world is never walkable. Gentle terrain inside the city is a later change that needs `conform_terrain` in the engine.

### Roads

The street grid is the tile grid. `StreetGrid` (work package C, pure arithmetic) answers, for any tile, the street width of each edge, the lane centrelines (two lanes each way on arterials, one each way on streets), the junction nodes, and the kerb and crossing polylines. The tile's street surface is built from that: asphalt, kerbs, painted lines and crossings as part of the tile's merged ground shapes, as the prototype's ground quad is. `RoadColliders` and `RoadCourse` read the same centrelines. The graph of `opengl_towns.roadnet` is not used: it is one town's plan, and an orthogonal grid needs no junction solver.

### Hierarchy

Distance is the cost that grows with the world, so the hierarchy decides it. A node is a square of the grid at 1, 2, 4, 8 or 16 tiles a side. The error of each level is the one the tile runtime's screen-space rule picks: `error = distance x max_sse x 2 tan(fovy / 2) / viewport_height`, which for 16 pixels at 45 degrees and 1,080 lines internal is 0.0123 m for each metre of distance.

| level | node | content | drawn from | geometric error | tris | shapes |
|---|---|---|---|---|---|---|
| L0 | 1 tile, 128 m | full facade, rooms, slabs, balconies, roofs, lamps | to 192 m | 0 | 28,000 | 15 |
| L1 | 2x2 tiles, 256 m | flat walls with a picture of the room in each opening, merged across the four tiles | 192 to 448 m | 2.4 m | 22,000 | 14 |
| L2 | 4x4 tiles, 512 m | massing boxes with a window atlas and roof | 448 to 1,100 m | 5.5 m | 4,000 | 6 |
| L3 | 8x8 tiles, 1,024 m | block silhouettes and towers | 1,100 to 2,000 m | 13.5 m | 3,000 | 4 |

The L0 and L1 triangle counts are measured by the prototype (the flat level of a tile is 5,460 to 5,830 triangles; four of them merge). L2 and L3 are estimates from 12 triangles a box, one box a building at L2 and one box a block at L3; the coarse builders make them from the plan, not by decimating a mesh, so a parent is made in about a tenth of the time of a tile. An authored area that is baked takes its coarse levels from `opengl_decimate` (`collapse_sequence` once, `.at(target_count=)` for each level) and `meshlod`.

With the camera in the middle of the world: 9 to 13 L0 tiles, about 12 L1 nodes, 30 L2 nodes and 5 L3 nodes. That is about 60 nodes, 560 shapes and 760,000 triangles resident, and about 300,000 triangles after the view frustum. Without the hierarchy the same view distance is (2 x 2,000 / 128)^2 = 960 tiles, 27 million triangles and 14,400 shapes.

## 2. Streaming

### The tile generator and the tile sources

`GeneratedTileset` makes every tile a leaf. The first change of work package A is a hierarchical form: a generator that also answers `parent(key)`, `children(key)` and `geometric_error(key)`, with keys `(level, i, j)`. The root has no content and refines; a node with content refines when its error is over the screen-space limit and its children are resident or arriving, and until they arrive the parent is drawn (the runtime already keeps a REPLACE parent resident, `select_tiles(fallbacks=True)`).

Where a tile comes from is a `TileSource` with the two halves of `TileProcesses`: `make(key)` returns arrays, `assemble(key, payload)` makes nodes. Two sources exist:

- `BlockAuthor` (built): the cityscape, generated in 90 to 110 ms a tile at L0 and 35 to 45 ms for its flat level (measured, one core, the machine shared), cached on disk by (seed, key, level, version). `assemble` takes 1 ms and a payload of both levels pickles in 1 to 3 ms (3.9 MB).
- `BakedSource` (work package H): an authored area, baked once. The areas take 20 to 35 s to build as scenes (the bridge builds in 35 s at full detail), so they cannot make a tile on demand. `oglc-world-bake` cuts each built scene into tile content and writes it to the content store (`docs/contentpacks.rst`), with the coarse levels from `opengl_decimate`.

### Making a tile

A tile is arrays first. `BlockMaker.make(key)` returns NumPy arrays and no node, so it runs in a child process (`GeneratedTiles(maker=...)`), where the render thread's hold on the interpreter lock cannot slow it. The town's tile loader took 0.3 s a tile in threads and held the lock for part of that; the prototype measures threads against child processes below. The parent turns the arrays into nodes in `assemble` on a worker thread: `static_shape` for each key, which sets `static` and `unique` so the device pass pools the mesh and does not hash it.

### Arrival without a hitch

A new tile costs render-thread time in four places, from the town's measurements (`plans/rust-engine.md`): the statics of its shapes (0.7 ms a shape), the hit data of its meshes for the ray scene (`upload_rays` up to 340 ms once and 60 to 110 ms for a tile), the bottom-level structures, and the shadow casters. 10% of the town's frames were 33 to 150 ms because of them, and tightening the per-frame budgets four times did not shorten them: the cost is in how much work a tile is.

Three changes make a tile small:

1. A tile is a dozen shapes. The statics cost is per shape. (Built.)
2. Each tile's ray placements are their own `RayBlock`, made once when the tile is prepared, so the top-level structure is the concatenation of cached instance records and a tile's arrival does not gather every placement of the world (work package F).
3. A tile is prepared off to the side and adopted when ready. The pass makes statics, hit rows and bottom-level structures for a tile's shapes under a time budget (`uploadMilliseconds` and the build budget of the pass already exist for statics), and the streaming node adds the tile to the scene only when the pass says it is made. The runtime already draws the nearest prepared ancestor meanwhile (`prepare` in `TilesetRuntime`).

Admission is by a time budget with an estimate for each tile: `TileAdmission` (work package A) adopts the nearest tiles first, at most `max_uploads` a frame and at most an estimated 2 ms of render-thread work a frame, with a prefetch ring ahead of the camera's velocity. A tile that has to arrive in the camera's view because the camera turned is drawn first at the parent's level.

### Dropping

A tile is dropped beyond `retain` (a quarter more than `reach`). Dropping a tile releases its shapes; on the Vulkan device pass the meshes, hit rows and structures go when the nodes are collected, so `GLTileUploader.release` is replaced by an uploader that makes no GL call (work package A). `gcpacing.Pacing` freezes the loaded heap after the first frames; a tile made later is collected normally. Tiles are released at most one a frame (`max_releases_per_update`).

### Memory in the 8 GB

The geometry is the small part. From the prototype's tile (3.0 MB of arrays, 55,500 vertices at L0 with flat shading, four to a quad) and the town's figures (hit data 56 bytes a vertex):

| item | bytes each | resident | total |
|---|---|---|---|
| vertex pool: position, normal, uv, tangent | 48 a vertex | 1.5 M vertices | 72 MB |
| index pool | 12 a triangle | 760,000 triangles | 9 MB |
| ray hit data | 56 a vertex | 0.9 M vertices (proxies only) | 50 MB |
| bottom-level structures | 315 a triangle (measured on the 8060S, section 8; no compaction) | 430,000 triangles | 135 MB |
| build scratch kept by each structure | 0.76 of the structure (measured; see risk 3) | | 100 MB |
| top-level structure | 64 a placement | 1,000 | 0.1 MB |
| material textures and room atlas | | 40 maps | 150 to 300 MB |
| render targets at 4K output, 1080p internal: G-buffer, depth, TAA history, bloom, shadow maps, fog volume, GI cache | | | 700 to 1,100 MB (estimate) |
| image-based light cubes, probe | | | 20 MB |
| window system, driver, compositor | | | 800 to 1,200 MB (estimate on Windows) |

Everything but the targets and the driver adds to about 0.6 GB. The planned total is under 3 GB. The structures are the item that grows with the tile count: 8.7 MB a tile of 28,000 triangles at L0, so 200 tiles at L0 would be 1.7 GB of structures and 1.3 GB of kept scratch, which the proxies and the release of scratch keep to a tenth. The hard limits are two counts the streaming node enforces: resident vertices at most 3 million and ray vertices at most 2 million, past which the farthest tiles coarsen one level. The prototype's `memory_mb` and `structures_mb` columns measure the slope for each tile; the 8060S shares system memory, so its memory figure counts what the pass allocated and not what the card has free.

### Rays across tiles

One top-level structure holds every placement. Its bottom levels are per shape. The rules:

- Rays see proxies. A tile's ray proxy is its flat level (L1's walls, roof and plant, no rooms, reveals, frames or glass), whatever level is drawn. It is what `CellLevels.ray_proxy` and `RayProxy` do in `vk-citylod`, made per tile. The tile's detail shapes are `visibleToRays = False`. This cuts traced triangles five times (5,460 against 28,000 a tile) and the structure and hit data with it.
- Range: the sun's shadow rays reach `shadowDistance`, 450 m, and see L0/L1 proxies and the towers (the L3 tower shapes are always in the ray scene, since a 330 m tower at a low sun throws a shadow of kilometres). Reflection rays stop at 150 m and take the sky beyond. Bounce light uses its camera-centred cache (16 m each way across and 8 m up and down, `rayTracedGIFar` 25 m), so its cost does not depend on the world. Occlusion is metres.
- Bottom-level structures are built on a loading thread (work package F): a command pool of its own, the build recorded there and submitted under the device's queue lock. Today they are recorded on the render thread, with `RayScene.build_seconds` as the only brake.
- Far tiles: L2 massing is in the ray scene to 1,100 m for reflections of towers and for the sun's long shadows; L3 only for towers.

### The irradiance cache and the sky across tiles

The cache is centred on the camera and holds 32 x 32 x 16 m (16 m each way across and 8 m up and down), so it is the same cost in any world. It gathers the sun's light at hits and the environment's for escaped rays, so a time of day changes it by changing the sun and the sky. A tile arriving inside the cache's volume is lit as the cache fills, about 400 frames (`framesToConverge`); tiles arrive beyond 192 m, outside the volume.

### Shadow cascades

Two cascades with `shadowDistance` 300 m and `shadowFarInterval` 2. The traced mask carries the sun's shadow for what the rays see, so the maps hold the casters the rays miss (skinned figures, foliage cards). The far cascade draws the flat level, and only casters whose bounds reach it (`docs/shadows.rst`).

### Fog and the far edge

Volumetric fog keeps its camera grid (160 m, `volumetricFogRange`), and aerial perspective carries the medium past it. With an extinction of 0.0011 a metre in daylight (the bridge scene's), 11% of the light of a surface 2 km away reaches the eye, so the far edge dissolves into the sky colour. The clock moves the extinction and the colour (section 3). View distance targets: 1,500 m at the default quality, 2,000 m at high. The camera's far plane is 2,500 m and its near plane 0.25 m.

## 3. One world, three looks

### One clock

A `TimeOfDay` node (an engine feature, work package D) holds `hours` (0 to 24), `speed` (world minutes a second, 0 stops it), `latitude` and `azimuth` of noon. Each frame it writes, in one pass over the scene's bound nodes:

| it sets | from |
|---|---|
| the sun's `DirectionalLight` direction, colour and intensity; a moon light at night | the sun's elevation |
| `HDRBackground` panorama and `iblIntensity`, `exposure` | the sky |
| `Fog` colour, `extinction`, `ambientIntensity`, `sunGlow` | the sun's elevation and the regional weather |
| the room material's `emissiveStrength` and each lit-window group's switch-on time | the night factor |
| every `PointLight` and `SpotLight` of the street lamps and signs, by group | the night factor and a per-lamp offset of up to 20 minutes |

Keys move the clock: `[` and `]` step it an hour, `\` runs it at 60x, and the presets are noon, late afternoon (the start), dusk, night. The three demos' own time keys are removed in the world.

The panorama is the cost. `dusk_panorama` paints on the CPU (0.67 s at 1024 wide, 3.6 s at 2048) and a new image rebuilds the environment cube (128 pixels, five prefilter levels). A clock cannot do that every few seconds. Two ways exist and the plan takes the second:

1. Paint 24 panoramas at start and blend two of them on the GPU. This needs a blend the environment does not have, and 24 images of 2048 x 1024 half floats are 400 MB.
2. A GPU sky: a sky-view lookup table and aerial perspective from the sun's elevation, drawn in a Slang compute pass and written to the environment cube once every 4 to 8 seconds of world time, with the prefilter split over frames. Engine feature, 0.2 to 0.4 ms a frame amortised. The fog already reads its haze from the sky (`hazeSource='sky'`).

### Windows and lamps at dusk

Windows are not lights. The window groups share the room material, so one write to its `emissiveStrength` lights every window in the world. For the windows to come on one at a time, the room geometry is split by atlas variant into four shapes with four materials of different switch-on hours (three more shapes a tile, none at the merged levels). Lamps are lights, and lights cost the CPU about 4 microseconds each a view (`LampTable`). So lamps are `PointLight` and `SpotLight` nodes only in L0 tiles, about 21 a tile and under 256 in the scene. A lamp in an L1 or L2 node is an emissive shape under the light threshold, and bloom does the rest. Neon in the station district is above the threshold and keeps its lights: A is one area, so its 186 lights are a fixed count that the budget carries.

### Rain in one district

`Weather` is one node and the engine takes the first. The lit shader reads wetness and puddles from the frame block, so they apply to every pixel. `WeatherRegion` (work package D) adds regions: a list of discs or boxes in the world, each with `wetness`, `puddles`, `rainIntensity`, `overcast` and a blend width in metres. The frame block gets up to four regions as constants and the lit and ray-hit shaders evaluate the wetness at the pixel's world position (a few instructions). The CPU samples the regions at the camera for the falling rain, which is a box of streaks that follows the camera, and for the overcast of the sky. Rain then falls on the camera inside a region, stops outside it, and the wet streets end at the region's edge.

If the schedule slips, the fallback is the global `Weather` with a key (`r`, as the showcase has), and the station's wet street becomes a setting.

A region can move: a storm cell crosses the world during the evening and is over the station district at dusk. The sky's `overcast` follows the region the camera is in, blended over 30 s.

## 4. Walking and driving

### First person on physics

`Context.follow(character, view='eyes')` is the first-person walk. The character is a Jolt controller: speeds 3, 6 and 9 m/s (walk, run, sprint), a step of 0.35 m, a slope of 50 degrees, a jump of 1.2 m, a radius of 0.3 m and an eye at 1.6 m. `g` toggles walk and free-fly, `f` toggles fly. These are the engine's own settings and the world uses them.

### Colliders for a tile

Colliders are made by the same author as the tile and arrive with it. For a city tile the collision shape is the footprint, not the facade: one box for each building from its plan (21 a tile), the ground as the tile's plane (or the heightfield for the backdrop), and `PropSource` boxes for benches, bollards and bins. That is 25 to 40 static bodies a tile, against `maxBodies` 65,536 and about 400 bodies for the tiles within 192 m.

`TileColliders` is a collider source (`physics.add_collider_source(source, focus=...)`, work package E). Its `update(focus)` returns the bodies to add for the tiles within 192 m and the keys to remove for those beyond 256 m. Adding a body is a command batch; building a trimesh shape on the render thread is not (the sources cook synchronously today), so the boxes are primitive shapes, and a per-frame cap of 64 bodies is the budget. A tile that arrives under the walker has its colliders added before the tile is adopted for drawing, so the walker never stands on air.

The canal is blocked: a low wall with a rail along the promenade and quay edges (a box collider and a shape in the tile), and the banks of B's grass slope into water 4 m deep. A swim volume is not part of the first release; `SwimMode` needs `platform.submerged` and nothing sets it. A walker who reaches the water by a gap is stopped by an invisible ledge box until the swim volume exists.

### Driving

Driving is the third phase. A vehicle is `physics.add_vehicle(chassis, VehicleSettings)` with `set_input(throttle, steer, brake, handbrake)`, and the engine has no keyboard driver; glisteel has the control. Colliders for a fast car must be a ground plane and street surface, not building boxes, because `RoadColliders` is documented as the surface a car uses and tile colliders as the walker's.

### Benchmark route

`WalkRoute` (`viewer/walkroute.py`, `oglc-view --walk-route`) plays eye positions along a JSON file at a speed, and the telemetry marks `walk-start` and `walk-end` bound the frames. `oglc-world-bench` uses the same class. The world ships `walk-spine.json`: the 2.2 km spine out and back with the footbridge detour, at 15 m/s, and `tools/walkthrough.py` judges it by the rules it already has (p99 at most 16.7 ms is its present test; the world's test is the 33 ms of the goal and the 60 frames a second mean).

## 5. Population

### Pedestrians

Figures are `opengl_people` models: 10,000 triangles at `high` and 1,000 at `medium`, one VRM rig, so one skeleton and one pose serve every level. The Vulkan crowd path is instanced skinned draws (`webgpucrowd`, `WebGPUSkeleton`); its timings on the Vulkan pass are not documented (the figures in `plans/CHARACTER-SCALING.md` are for GL on a 3060 Ti: 100 figures 3.5 ms, 250 8.1 ms, 500 16.5 ms a frame). The branch `vk-people` has no work yet.

Density is a function of the tile's district and the distance of its level:

| ring | distance | pedestrians a tile | representation |
|---|---|---|---|
| near | to 60 m | 10 on streets, 20 on the spine | animated, 10,000 triangles |
| mid | 60 to 150 m | 6 | animated, 1,000 triangles, pose rate by distance (`WanderingCrowd.schedule`) |
| far | 150 to 300 m | 3 | static poses of the 1,000-triangle level, a frame of the walk cycle |
| beyond | | 0 | none; L1 nodes carry small dark shapes under the light threshold |

That is at most 80 animated figures within 150 m, about 8 ms on the GL numbers for 250 and under 3 ms by their rate, to be measured on the Vulkan pass (work package G). Figures are not in the ray scene (the plan's gap list); a figure casts a shadow map shadow.

### Traffic

Cars are kinematic movers on the `StreetGrid` lane centrelines: a car is a `Transform` on a path with a speed, moved by writing the columns of its shapes in the static store (about 0.5 ms of `prepare` for 80 shapes), so a car costs about one pedestrian. Cars stop at junctions by a one-token rule at each junction node. Traffic is streamed by tile with the tiles: cars exist in L0 tiles at 2 a street segment and in L1 nodes as parked shapes only. A car that leaves the near ring is deleted, and one is spawned beyond 150 m in the direction of the lane. Headlamps of moving cars are lights, so only the 8 nearest cars have them lit.

The showcase's two cars cost about 0.5 ms each of CPU and the headlamp cube maps cost 2.2 ms of `plan_shadows` (`plans/rust-engine.md`), so the world's headlamps are spot lights without shadows beyond the nearest 2 cars.

## 6. Performance model

### The budget

At 3840x2160 drawn from 1920x1080, on the 8060S, target medians that leave a margin for the 3060 Ti. Today's column is the nearest measurement: the town walk (14.2 ms GPU, 12.4 CPU, 57 frames a second, `plans/rust-engine.md`) for the passes it has, the bridge and garden walks (`docs/showcase.rst`) for those it has not.

GPU, ms a frame:

| stage | today | target | how it scales with the world | what closes the gap |
|---|---|---|---|---|
| depth prepass | 1.75 | 1.2 | triangles of the view, 760,000 resident | the 3 levels cut triangles 35 times against a flat world |
| lit colour pass (G-buffer written) | 3.9 | 3.0 | pixels; lights in the tile lists | the lit-from-the-G-buffer pass (2 to 3 ms, planned in `rust-engine.md`) |
| shadow mask, traced | 1.5 (bridge 1.5, showcase 5.8) | 1.2 | pixels; log of the ray scene | half-resolution mask with a depth-aware upsample (about 1 ms) |
| shadow maps (cascades) | in the above | 0.6 | casters in 300 m | far cascade every second frame, flat-level casters |
| traced reflections | 1.6 (showcase 6.4, garden 7.1) | 1.2 | pixels; ray length, capped at 150 m | lower rate under temporal upscaling; ray cap |
| traced occlusion | 1.0 to 1.8 | 0.7 | pixels | half resolution (done in the demos) |
| bounce light | 5.0 to 11.3 | 1.5 | the camera's cache only | rays at a quarter of the pixels, `rayTracedGIFar` 25 m; if it stays over 3 ms the default quality tier turns it off |
| traced water | 1.0 to 4.7 | 0.5 mean | pixels of canal in view | traced only where the canal fills over 5% of the frame |
| volumetric fog | 0.7 to 2.4 | 0.7 | fixed grid; lights in it (16) | the 16 lights that matter most near the eye |
| resolves, TAAU, bloom, tone map | 2.15 | 1.6 | output pixels | fused resolve |
| sky and environment update | 0 | 0.2 | none | amortised over frames |
| population | 0 | 0.5 | figures within 150 m | instancing |
| sum | 14.2 plus the rows the town lacks | 12.9 | | |

CPU, ms a frame, median:

| stage | today | target | how it scales |
|---|---|---|---|
| prepare: shape_draws | 1.5 | 1.0 | shapes resident (560), 25 microseconds a shape a view in the unpooled path, less in the store |
| plan_shadows | 0.7 | 0.7 | casters per cascade |
| ray scene update | 0.3 | 0.4 | placements that change; per-tile blocks keep it flat |
| encode | 1.4 | 1.4 | draw runs (about 40 for 15 materials) |
| screen-space passes | 1.35 | 1.2 | fixed |
| overlay | 0.8 | 0.5 | fixed |
| submit | 0.35 | 0.35 | fixed |
| physics (walker, colliders) | 1 to 3 | 1.2 | bodies within 192 m |
| population | 0 | 1.0 | figures and cars within 150 m |
| streaming tick | 0 | 0.8 | tiles in flight, nodes resident (60) |
| lights table | 0.3 | 0.4 | lights in L0 tiles, under 256 |
| level choice | 0.4 | 0.5 | LOD nodes, 7.7 microseconds each (`docs/lod.rst`): 60 nodes |
| clock, weather, regions | 0 | 0.1 | fixed |
| collector, other | | 1.0 | `gcpacing` |
| sum | 12.4 | 10.5 | |

Frame budget: 16.7 ms. The p99 must stay at most 33 ms, so tile arrival may add at most 2 ms of CPU and 2 ms of GPU to any frame, and a tile's work is spread over at most 15 frames.

### The gap

Each scene alone is over this budget today. The bridge walk with every ray feature takes 24.9 to 27.4 ms a frame (36 to 40 frames a second, p99 36 to 58 ms); the garden walk 41.2 ms; the showcase 56.1 ms, of which the emissive lights are 16 ms. The world does not add pixels, so the pixel-bound rows cost what they cost in one scene. What the world adds is geometry, shapes, the ray scene's size and arrival, and each of those has a bound in the tables above. The remaining gap is closed by three means, in this order: the optimisations in the table (work packages F and I), a feature ladder by area (global illumination only where a surface is lit by bounce light; traced water only near the canal; the emissive lights of the station only inside A), and the governors that already exist, `dynamicResolution` for the render scale and `DetailGovernor` (`--target-fps`) for the tile error. A world that holds 60 on the 8060S only with the ladder at its second rung says so in the report.

### 1440p native and 1080p native

The town's per-pass table splits each pass into a part fixed by the draws and a part that follows the pixels (`plans/rust-engine.md`: depth prepass 1.66 fixed and 2.32 per-pixel at 1080p; lit 1.32 and 2.57; shadow mask 0.09 and 1.42; reflections 0 and 1.58; resolves 0 and 2.15). By that split:

| setup | internal pixels | pixel-bound work against the benchmark | expected GPU time, ms (8060S) |
|---|---|---|---|
| 4K from 1080p (benchmark) | 2.07 M | 1.0 | 12.9 (target) |
| 1080p native | 2.07 M | 1.0, with the 4K resolve gone | 11.5 to 12.0 |
| 1440p from 1080p | 2.07 M | 1.0, the resolve at 1440p | 12.0 to 12.5 |
| 1440p native | 3.69 M | 1.78 | 18 to 20 |

1440p native does not fit the budget at the benchmark's features. It fits at `renderScale` 0.75 (1920x1080 internal), which is the 1440p from 1080p row, and `dynamicResolution` finds that scale. The prototype's walk at 1920x1080, 2560x1440 and 2560x1440 from 1080p (section 8) is the check of these ratios.

### What cannot be measured here

There is no 3060 Ti in this container. The planned bound has three parts.

1. A margin. The budget is 13 ms of the 16.7, so a pass that runs 1.28 times slower on the 3060 Ti still fits. Passes are measured individually (GPU timestamps around each pass) so that a bound is set for each.
2. Counts that do not depend on the card: triangles drawn and traced, rays a frame, bytes of render targets written, bytes of vertex and hit data read, draws, the VRAM the pass allocates, and CPU stages. The prototype records those.
3. A governor as the safety net on the real card: `dynamicResolution` and the tile error governor are timer-driven and need no knowledge of the card.

Where the cards differ, from the specification sheets (the figures are the vendors' and the opinions are mine):

| property | Radeon 8060S | RTX 3060 Ti |
|---|---|---|
| architecture | RDNA 3.5, 40 compute units, up to 2.9 GHz | Ampere GA104, 38 SMs, 1.67 GHz boost |
| FP32 peak | about 14.8 TFLOPS (counting dual issue) | about 16.2 TFLOPS |
| memory | shared LPDDR5X, about 256 GB/s, with the CPU | 8 GB GDDR6, 448 GB/s, its own |
| cache | 32 MB Infinity Cache | 4 MB L2 |
| ray tracing | 40 ray accelerators; box and triangle tests in hardware, traversal in the shader | 38 second-generation RT cores; traversal in hardware |
| texture table | 4,096 on Mesa (2,048 used) | far more; the pass uses 2,048 |

Expectations, with their uncertainty. Peak shader throughput is about equal, so raster passes that are compute-bound are expected within 0.8 to 1.3 times of the 8060S (opinion). Bandwidth is 1.75 times higher on the 3060 Ti but the 8060S has 32 MB of cache that holds a 1080p G-buffer's hot lines, so bandwidth-bound passes (resolves, denoisers, the fog volume) are expected from equal to 1.5 times faster on the 3060 Ti (opinion, wide). Ray-traced passes are the likeliest to differ: hardware traversal makes a ray against a large scene cheaper on Ampere, and public comparisons put it between equal and two to three times faster at a similar raster tier (opinion, not measured here). The 3060 Ti is therefore not assumed slower in raster or rays, and the margin covers the case where it is. The assumptions that could hurt: 8 GB against an APU with all of system memory (the budget above uses under 3 GB), NVIDIA's acceleration structure sizes and build times (unknown; compaction and the kept scratch memory are removed in work package F to reduce the exposure), and the host CPU, which is unknown and which the 25% CPU margin covers.

## 7. Work packages

Packages run in parallel in separate worktrees off `vk-world` once the interface freeze (M1) is merged. Estimates are agent-rounds, a round being one agent session that builds, tests and commits a package.

| | package | scope | owns (files) | interfaces it provides | acceptance | rounds |
|---|---|---|---|---|---|---|
| I | benchmark harness and curve | extend the prototype: per-pass GPU timestamps, CPU stage table from `LoopTrace` phases, telemetry journal, the world route at three times of day, three resolutions, 1/4/9/16 curve, gates | `world/bench.py`, `world/measure.py`, `tools/walkthrough.py`, `docs/world.rst` | `FrameRecord`, `summarise`, `WalkRoute` files | a run prints the stage tables and fails at p99 over 33 ms or mean under 60 frames a second | 3 |
| A | world service and streaming | hierarchical generated tileset, `TileSource`, `TileAdmission`, device uploader, tile cache, resident-count limits | `loaders/tiles3d/generated.py`, `loaders/tiles3d/deviceuploader.py`, `scenegraph/generatedtiles.py`, `world/hierarchy.py`, `world/admission.py`, `world/cache.py` | `HierarchicalGenerator` (`parent`, `children`, `geometric_error`, keys `(level, i, j)`), `TileSource` (`make`, `assemble`) | a 2.2 km walk at 15 m/s: tile arrival adds at most 2 ms to any frame; resident shapes at most 600; no tile made twice within `retain` | 4 |
| F | ray scene across tiles | per-tile `RayBlock`, bottom-level builds on a loading thread, compaction, release of build scratch, proxy levels, `RayScene` memory accounting, range options | `backends/vulkan/acceleration.py`, `passes/webgpurays.py`, `passes/webgpupass.py` (`upload_rays`), `render/device.py`, `docs/vulkan.rst` | `RayScene.set(placements, blocks)`, `structure_bytes`, `scratch_bytes` | arrival of a 15-shape tile costs at most 2 ms of render-thread time; traced triangles for the 60-node view at most 450,000 | 5 |
| B | cityscape | district map, plan, facade levels L0 to L3 and the coarse builders from the plan, lamps, props, window groups, tiers of towers; moves the looks and materials of the showcase into the engine | `world/city.py`, `world/districts.py`, `world/coarse.py`, `world/looks.py`, `scenegraph/facade.py` | `BlockAuthor` for each level; `District` | tile at L0 made in at most 120 ms and its flat level in at most 50 ms (measured 90 to 110 and 35 to 45), L2 and L3 in at most 15 ms; the same seed gives the same arrays; the 60-node view within the triangle and shape counts of section 1 | 5 |
| C | streets, terrain, canal | `StreetGrid`, street surface, lanes and junction nodes, the backdrop heightfield, the canal ribbon and footbridge, the expressway | `world/streets.py`, `world/ground.py`, `world/canal.py` | `StreetGrid.lanes(tile)`, `.junctions(tile)`, `.mesh(tile)` | the spine is continuous from A to C with no gap or overlap at tile edges; lanes join at junctions | 4 |
| D | one sky | `TimeOfDay`, the GPU sky and environment update, window groups and lamp groups by the clock, `WeatherRegion` | `scenegraph/timeofday.py`, `scenegraph/weatherregion.py`, `passes/webgpuweather.py`, `shaders/slang/sky*.slang`, `docs/weather.rst` | `TimeOfDay.hours`; `Weather.regions` | the clock runs 24 h in 10 minutes with no frame over 33 ms for the sky; rain stops at the region's edge in a rendered frame | 6 |
| E | walking physics | `TileColliders` source, ground and building boxes, props, the canal ledge, free-fly, route recorder | `world/colliders.py`, `world/walk.py` | `TileColliders.update(focus)` | a walk from A to C never leaves the ground and never passes through a building; collider adds at most 0.5 ms a frame | 3 |
| H | the three areas as tiles | `AreaTiler`: cut a built scene into tile content by cells, remove its own sky, fog, time and weather keys, move its lamps to the clock, keep its moving parts as actors of the tile, transition tiles, the baker | `world/areas.py`, `world/bake.py`, `bin/showcase/*` (read only; changes by agreement with the owner of `vk-bridge2`) | `BakedSource`, `AreaSpec` | each area at its tiles looks as its own demo does at the same time of day (a captured still beside the demo's) | 5 |
| G | population | `PopulationSource` for pedestrians and traffic by ring, lanes, junction rule, kinematic cars, figure levels | `world/population.py`, `world/traffic.py` | `PopulationSource.update(focus, tiles)` | 80 animated figures within 150 m and 8 cars cost at most 1.5 ms of CPU and 0.5 of GPU | 5 |

Interfaces frozen at M1 (names and signatures, in the module that owns them):

```python
# loaders/tiles3d/generated.py (A)
NodeKey = tuple[int, int, int]                       # (level, i, j); level 0 is a tile

class HierarchicalGenerator(TileGenerator, Protocol):
    def children(self, key: NodeKey) -> Sequence[NodeKey]: ...
    def parent(self, key: NodeKey) -> NodeKey | None: ...
    def geometric_error(self, key: NodeKey) -> float: ...      # metres; 0 at level 0

# world/tiles.py (built; A extends it)
class TileSource(Protocol):                          # the TileAuthor of the prototype
    def make(self, key: NodeKey) -> Any: ...         # arrays and plain data; runs in a child process
    def assemble(self, key: NodeKey, payload: Any) -> tuple[TileContent, int]: ...

# render/device.py (F)
class RayScene:
    def set(self, placements: Sequence[RayPlacement], fixed: Sequence[RayBlock] = ()) -> bool: ...

# scenegraph/timeofday.py, scenegraph/weatherregion.py (D)
class TimeOfDay(Node):       hours: SFFloat; speed: SFFloat; latitude: SFFloat; azimuth: SFFloat
class WeatherRegion(Node):   center: SFVec3f; radius: SFFloat; wetness, puddles, rainIntensity, overcast: SFFloat; blend: SFFloat

# world/streets.py (C)
class StreetGrid:
    def lanes(self, tile: TileKey) -> list[Lane]: ...        # centrelines, two ways, with width
    def junctions(self, tile: TileKey) -> list[Junction]: ...
    def mesh(self, tile: TileKey) -> dict[str, Geometry]: ...

# world/colliders.py (E), world/population.py (G): collider sources
class TileColliders:   def update(self, focus: np.ndarray) -> Changes: ...   # physics.sources.Changes
class PopulationSource: def update(self, focus: np.ndarray, tiles: Iterable[TileKey]) -> Changes: ...

# world/areas.py (H)
class AreaSpec:  name: str; tiles: range pair; frame: (x, z, yaw); builder: Callable[[], Scene]
```

Tests by package, each written red first:

- I: `test_world_measure.py` (figures of a synthetic walk), `test_world_bench.py` (a walk on the software device), a gate test that a recorded run over budget fails.
- A: the hierarchy's arithmetic with no GL (parent, children, errors, which nodes a camera selects), `GeneratedTileset` with parents, admission order and budget with a fake clock, a device walk that checks no tile is made twice within `retain`.
- F: `RayScene.set` with blocks (a block given again builds nothing; a block added builds only itself), a test that arrival cost is the same with 10 and 100 resident tiles (`check_scaling`), memory counters, a device test of a traced frame with the proxy level.
- B: plan and district determinism, every look at every level, triangle and shape counts against the table in section 1, arrays pickle, the coarse levels are made from the plan only.
- C: lane continuity across tile edges, junction nodes, street widths at area boundaries, a canal section matching `bridgeplan.ground_height`.
- D: the clock's sun against an almanac for 3 latitudes, fog and exposure curves are continuous over 24 h, a regional weather at the camera and at the pixel, no frame over 33 ms in a 24 h run on the software device.
- E: a walker dropped over a loaded tile stands on it, colliders are added before the tile is drawn, none are left after the tile is dropped, the per-frame cap holds.
- H: each area's tiles match its demo's still, an area is cut with no gap or overlap, its keys and sky are removed.
- G: density by ring, lanes and the junction rule, cars delete and spawn at the ring edges, figure counts against the budget.

Total: 40 rounds. Merge order:

1. M0: this branch (prototype, counters, plan).
2. M1 (interface freeze): `TileSource`, `HierarchicalGenerator`, `RayScene.set(placements, blocks)`, `TimeOfDay` field list. The interfaces are in the table above; each package owner reads this plan and the prototype's `GridTiles`, and none changes another's file.
3. Parallel: I, A, F, B, C, D.
4. After A and C: E.
5. After A, B and C: H.
6. After A, C and E: G.
7. Integration: the 2.2 km route at three times of day, all areas, the gap closed or the ladder named.

Files are disjoint but for four shared ones: `passes/webgpupass.py` (F, D), `render/device.py` (F), `scenegraph/facade.py` (B and the `vk-citylod` merge) and `loaders/tiles3d/generated.py` (A). F and A are the first to merge so the others rebase once. `vk-citylod` must merge before B starts. `vk-bridge2` is the owner's until it merges; H takes a commit of it.

## 8. Prototype and measurements

The prototype is `OpenGLContext/world/` (`docs/world.rst`): `TileGrid`, `GridTiles`, `BlockAuthor` and `BlockMaker`, the measurement of a walk and `oglc-world-bench`. It is the tile machinery the plan's riskiest assumptions run on, with counters added to the device pass for triangles submitted (`RenderStats.triangles`), to the ray scene for triangles traced, placements, structure bytes and scratch bytes, and to the memory pool for the bytes it holds.

### Software device: the CPU's part of streaming

160x90 on the Vulkan software rasteriser (llvmpipe), traced shadows, reflections and occlusion on, tile makers in 2 child processes, a 24 s walk at 15 m/s along a street, window of 1, 2, 3 and 4 tiles square. The card columns of this device measure the CPU rasteriser and are not reported. `record` is the CPU's part of a frame (the streaming tick, the pass recording, submission).

| tiles | triangles submitted | triangles traced | placements | steady record median, ms | steady record p99, ms | arrival frames | record in an arrival frame, ms |
|---|---|---|---|---|---|---|---|
| 1 | 55,720 | 27,764 | 15 | 2.0 | 3.7 | 4 | 2, 13, 3, 12 |
| 4 | 124,740 | 117,950 | 59 | 2.6 | 6.5 | 7 | 4, 21, 4, 22, 4, 23, 84 |
| 9 | 295,764 | 268,208 | 134 | 3.0 | 4.8 | 6 | 6, 144, 15, 6, 17, 26 |
| 16 | 484,860 | 483,690 | 239 | 3.9 | 10.7 | 9 | 8, 23, 28, 9, 20, 19, 22, 25, 29 |

- The steady CPU cost grows with the tiles: 2.0, 2.6, 3.0 and 3.9 ms for 1, 4, 9 and 16 tiles, 0.12 ms a tile and 8 microseconds a shape a frame, with the same 15 shapes in each tile. The slope is the pass visiting the resident shapes.
- A tile that is adopted costs 12 to 29 ms of the frame it arrives in, about 1.1 ms a shape. Three arrivals of 84, 124 and 144 ms in the other runs are not explained; the candidates are the growth of the ray hit buffers (`enlarge_buffer`) and a first compile, and work package I isolates them with a profile of the arrival frame alone. Taking the tiles one a frame (`--max-uploads 1`) in place of four changes none of them: a tile is the same work however it is divided, as the town found.
- Dropping a tile costs 2 to 9 ms in the frame it leaves.
- Threads against processes, 9 tiles, same walk: with the makers in threads of the process the frames in which a tile arrived or left cost 26, 41, 109, 112, 153 and 193 ms of CPU and the median record was 5.8 ms; with two child processes they cost 6, 14, 17, 18, 21 and 21 ms and the median was 3.2 ms. The make of a tile is NumPy work that holds the interpreter lock for 100 ms, and the render thread waits behind it. Child processes are the plan's maker.
- Ray structures, traced triangles, and build scratch on this device: 9, 32, 47 and 89 MB of structures and 13, 44, 66 and 123 MB of scratch memory for 1, 4, 9 and 16 tiles. The scratch is 1.4 times the structures and is kept (risk 3). The sizes are a software driver's and the hardware figures replace them.
- Triangles traced equal the tile's L0 triangles because the prototype puts every shape in the ray scene. With the flat proxy of section 2 the traced count is a fifth of that.
- The pass submits about twice the triangles the tiles hold (55,720 against 27,764 for one tile): the depth pass, the lit pass and the shadow maps.
- A tile is made in 108 ms at L0 and 44 ms at its flat level on one core of this machine while it is shared with other work, `assemble` takes 1 ms, and a two-level payload is 3.9 MB and pickles in 1 to 3 ms.

### Radeon 8060S, 4K from 1080p

3840x2160 from 1920x1080 (`temporalAA='taau'`, `renderScale=0.5`), sun, traced shadows, reflections and occlusion, tile makers in 2 child processes, 20 s walks at 15 m/s, one tile level, the card held under `flock /tmp/gpu.lock`. One run for each row; the machine shared a power budget and other work that does not take the lock (a `pytest` of the hardware tests ran during some of them), so read the rows with the spread of the repeats below. Time is the frame as the longer of CPU and card.

| tiles | median ms | p99 ms | worst ms | CPU median ms | card median ms | triangles submitted | triangles traced | device MB | structures MB | scratch MB |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 5.5 | 7.1 | 15 | 3.5 | 5.5 | 55,720 | 27,764 | 739 | 18 | 14 |
| 4 | 9.5 | 11.8 | 29 | 4.0 | 9.5 | 135,476 | 117,950 | 873 | 48 | 37 |
| 9 | 9.4 | 17.6 | 139 | 3.6 | 9.4 | 286,724 | 268,208 | 1,048 | 93 | 71 |
| 16 | 38.9 | 131.9 | 227 | 8.0 | 38.9 | 386,060 | 483,690 | 1,222 | 149 | 113 |

- 1 tile to 4 tiles costs 4 ms of the card, and 4 to 9 tiles costs nothing: the cost of a street view follows the pixels the buildings cover, which saturate once the view is lined with them, and not the triangles behind them.
- The 16-tile run is not a measure of 16 tiles. The card's time was 91 to 103 ms for its first three eighths and 35 to 38 ms for the rest, and a 9-tile run in the same session is a steady 9.4 ms. A second run (below) says whether the step is the tiles.
- The device holds 700 MB with no tile (render targets, the lit and ray pipelines, the room atlas and materials) and 32 MB more for each tile: structures 8.7 MB, scratch 6.6 MB (0.76 of the structures), geometry 3 MB, hit data 3 MB, the rest the pools' slack. The structure of a tile is 315 bytes a triangle on this driver, six times the figure the plan began with.
- The same 9-tile walk with the tile makers in threads: median 10.3 ms and p99 78.9 ms (292 spikes) against 9.4 and 17.6 ms with child processes; the CPU median is 6.1 ms against 3.6. The thread makers' hold on the interpreter lock shows in every frame while tiles are being made.
- A second 9-tile run with the same settings: median 9.3 ms and p99 13.5, against 9.4 and 17.6 (the median repeats to 0.1 ms and the p99 does not).
- Two levels of detail per tile (`--levels 2`) at 9 tiles: median 9.6 ms and p99 31.3, 72 frames a second against 104, with 20 more frames in which a tile arrived: each tile is twice the shapes and twice the arrays, and the level is chosen by distance with both resident.
- Steady CPU is 3.5 to 4.0 ms of recording for 1 to 9 tiles on the card as on the software device.
- Arrival: the frames in which a tile arrived or left cost up to 29 ms of CPU and 22 ms of the card with child processes at 4 and 9 tiles. The 9-tile run also has a 139 ms frame that is not one of them.

### Resolutions

9 tiles, rays on, one run each, the card's median frame time:

| setup | internal pixels | median ms | against 4K from 1080p |
|---|---|---|---|
| 1080p native | 2.07 M | 7.5 | 0.80 |
| 4K from 1080p | 2.07 M | 9.4 | 1.00 |
| 1440p native | 3.69 M | 12.1 | 1.29 |
| 1440p from 1080p (`renderScale` 0.75) | 2.07 M | 72.8 (not a valid row, see below) | |

1080p native is 0.8 times the benchmark: the 4K output's resolve costs 1.9 ms. 1440p native is 1.29 times the benchmark and 1.61 times 1080p native, for 1.78 times the pixels: 78% of the 1080p frame follows the pixels (the plan's estimate for the full feature set was 1.6 to 1.7 times). The 1440p row drawn from 1080p ran at a steady 70 to 74 ms the whole walk, which is a state of the machine and not a cost of the setting (the same walk at 4K from the same internal size is 9.4 ms); it is measured again below.


## 9. Risks

| risk | finding | mitigation |
|---|---|---|
| 1. A tile arriving stalls frames | the town has 10% of frames at 33 to 150 ms; the cause is the work a tile is, not how it is divided | a tile is a dozen shapes; per-tile ray blocks; prepared before adoption; the prototype measures the arrival |
| 2. The ray scene's token changes when any shape is added, so `FrameRays` gathers every placement | `Fixed` is keyed on `(store.generation, ids of the stored entries, ...)` | per-tile `RayBlock` (package F); test: arrival cost independent of resident tiles |
| 3. Build scratch memory is kept for the life of every bottom-level structure | `Structure.scratch` is held as an attribute; its size is about the structure's | release the scratch after the build, share one scratch arena, compaction |
| 4. Tile generation holds the interpreter lock | 0.3 s a tile in threads in the town | child processes (`maker=`), measured below |
| 5. Shared tile generation and the render thread contend for one CPU | the prototype's process run | `processes` of 1 or 2, not more than cores minus 2 |
| 6. A 2.5 km far plane with a 24-bit forward depth buffer | `DEPTH_FORMAT` is DEPTH24: 0.24 m at 1 km with a near plane of 0.25 | near plane 0.25 m; coarse levels have no sub-metre detail; reversed 32-bit float depth as a later engine change |
| 7. Today's scenes are over the budget | 25 to 56 ms a frame | the gap table and the feature ladder; an honest report |
| 8. Light count | 3,000 lights cost 8.5 to 15.6 ms; the loop over all costs 222 ms | lamps only in L0 tiles, under 256 lights |
| 9. LOD node cost | 7.7 microseconds a node a frame | LOD nodes only at hierarchy nodes, 60 |
| 10. Panorama repaint | 0.67 to 3.6 s on the CPU | the GPU sky |
| 11. GC pauses | 50 to 340 ms full collections | `gcpacing`; tile objects made after the freeze collect in the young generation |
| 12. Two owners edit the demo files | `vk-bridge2`, `vk-citylod` change the same files | H reads a commit; B waits for the merge |
| 13. A thin ground plane at tile edges | a tile's ground quad meets its neighbour's at a z-fight seam | the ground of a tile overlaps its neighbours by 0.0 and shares the street cross-section; tested in C |

## 10. What the engine lacks

1. A hierarchical generated tileset (parents with content and a geometric error).
2. A tile uploader for the device pass (`GLTileUploader` is GL).
3. Per-tile ray blocks, bottom-level builds off the render thread, compaction, and release of build scratch.
4. A time-of-day node, a GPU sky and a blend of environments.
5. Regional weather and a `Weather` that is not one node of the walk.
6. Counters for triangles and memory (added in this phase).
7. A street network with lanes (the engine has single roads) and traffic that follows lanes.
8. A swim volume that sets `platform.submerged`, and water in the ray scene.
9. Figures and cars in the ray scene.
10. A cooked-collider budget per frame for sources.
11. Reversed floating point depth for a long view.

## Questions for the maintainer

1. Baked areas: the three areas build in 20 to 35 s as scenes, so the plan bakes them to tiles in the content store and streams the baked tiles. The alternative is to build each area at start and keep it resident. Is a bake step in the shipped world acceptable?
2. The default look at start: the plan opens at late afternoon, so the garden and the bridge are lit and the station is a few minutes from its dusk. Is that the start, or is it the station at dusk?
3. Whether a world that holds 60 on the 8060S only with the feature ladder at its second rung (no bounce light outside the areas that need it) counts as meeting the goal.
4. Whether the GPU sky and the environment update are the next engine feature after this one, ahead of the regional weather.
