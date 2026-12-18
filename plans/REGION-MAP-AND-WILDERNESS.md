# Region map and wilderness

**Status:** 📋 Planned. Not started. Order of work: finish the town generator (`openglcontext-towns`), generate a reasonable
selection of NPC characters, then this. Nothing here is built.

## Why

A baked town ends at the wall. `oglc-town bake` writes the town's tiles plus `tiles/apron.glb`, a ground sheet that runs to the
horizon, so a walker at the edge of a 420 m city looks out over bare ground with the fog colour behind it. A game built on the town
needs country around it: fields, meadows, forest, roads out, and now and then a building.

Two pieces are missing. The world has no description of what lies outside a town, and the engine has no generators for fields or
meadows. Forests exist as the forest demo's vegetation system (`OpenGLContext.scenegraph.vegetation`, `openglcontext-forest`).

## The picture

Rings around a settlement, measured from the wall of a market town (radius 230 m). The distances are starting values, to be tuned
by looking at them (opinion).

- 0 to 1.5 km: fields worked by the people in the town. Strips, enclosed fields, orchards, pasture, meadow. Field barns and
  sheds only, no farmhouses.
- 1.5 to 5 km: fields with farmhouses and the odd hamlet. The chance of a house rises with distance from the town, because a
  labourer walking 5 km/h takes 35 minutes to reach a field 3 km out and will live nearer to it.
- 5 to 10 km: fields thinning into woodland. Clearings with woodcutters' huts and charcoal burners' camps.
- 10 km and beyond: forest with roads through it. An inn stands where a road leaves the forest, at a ford, or at a crossing,
  about every 10 to 15 km of road.

Roads follow the same fade. Main roads are graded dirt or gravel, 5 to 6 m wide, and run to the edge of the fields. Past that,
tracks narrow to 2 to 3 m and are worn, rutted earth with a grass strip down the middle. Marshy ground gets laid rock, planks (a
corduroy road) or a causeway. Streams get a ford, a plank bridge or a small stone bridge.

## The region map

One `RegionMap` per world, a JSON file (`region.json`) beside the tileset, in the same world metres as the terrain and the town's
`plan.json`. It holds four things.

- Zones: a set of polygons, each with a kind (`forest`, `fields`, `meadow`, `marsh`, `scrub`, `rocky_hills`, `sandy_hills`, `water`)
  and parameters (tree mix and density, field size and crop, ground layer). The author paints and edits them.
- Ways: polylines of kind `road` or `track`, with a width, a surface, and crossings (`bridge`, `ford`, `plank`, `causeway`).
  A town's gate roads are the first ends of its ways.
- Placements: a structure, a position and an angle. Each names either an authored asset (a glTF file or a tile set on disk) or a
  generator with its seed and parameters. Kinds include `town`, `inn`, `farmhouse`, `mill`, `shrine`, `ruin`, `dungeon_entrance`.
- Ground: the height source, a DEM or the synthetic terrain, as the existing terrain system already names it
  (`TERRAIN-SYSTEM.md`).

A generator produces a first region map from a seed and a town: `oglc-region generate --seed N town/plan.json`. Every entry the
generator writes carries `generated: true` and its seed. Entries the author adds or edits do not, and a later regeneration replaces
only generated entries inside zones the author has not locked.

## Tiles

A tile has one of three sources.

- Authored: a baked glTF or 3D Tiles file on disk. The town is this, written by `oglc-town bake` and shipped as it is.
- Placed: a tile holding a few placements. The tile loads each structure (an authored file, or one generated from its seed) and
  fills the rest of the tile from its zones.
- Generated: nothing on disk. The dominant zone names the generator: `generated_forest`, `generated_fields` or
  `generated_meadow`. The tile records its zone ids, the region map revision and a seed, so the same tile builds the same way each
  time.

The marker lives in the tileset as a content extension, `OGLC_generated`, with `generator`, `zones`, `seed` and `revision`. The
engine's `GeneratedTileset` and its `TileGenerator` protocol (`keys_near`, `bounds`, `generate`, `origin`) build these tiles as the
camera nears them (`GENERATED-TILES.md`). A `RegionTiles` generator reads the region map, chooses the generator for each tile and
composes placements with fill. A tile can be overridden by hand, by naming an authored file for its key.

## Generators

Fields
- Parcels: each fields zone is cut by roads, streams and hedges into parcels. Open-field style gives strips about 10 m by 200 m.
  Enclosed style gives 1 to 5 hectares.
- Ground: a splat layer per parcel (ploughed furrows, green crop, ripe crop, stubble, pasture), oriented along the parcel.
- Crops: instanced cards within 300 m of the camera, ground texture beyond.
- Boundaries: hedgerow, wall, fence or ditch. The town generator's hedge clumps and fences move to the engine for this.
- Props: haystacks, field barns, wells, stone piles, scarecrows.

Meadows
- Grass cover and flowers from the forest demo's ground-cover layer, with scattered shrubs, rocks and the odd tree.

Forests
- The vegetation system, driven by the zone's tree mix and density. Zone edges blend over 30 to 60 m. Clearings and tracks cut
  the cover. Impostors hold the distance.

Tracks and crossings
- A track mesher drapes a ribbon on the terrain with ruts (two dark depressions through a mask and a normal map), a worn centre and
  grass at the edges. Laid rock and plank surfaces replace the mask on wet ground. The town's `roadnet` and `roadmesh` modules
  already build kerbed road surfaces; the track mesher shares their way graph and junction code.
- Small bridges reuse the town's arch bridge builder at a narrower width, with a plank deck variant.

Inns and farmhouses
- Placement rules, then the building generators. The inn is the town's tavern trade (`trade='tavern'`) in a freestanding plot with a
  yard, stables and a sign. The farmhouse is a house with a yard and outbuildings.

## Placement rules

- Farmhouse chance per square kilometre rises with distance from the nearest town, from near zero at 1.5 km to one per 2 km^2 at 5 km.
- Inns go at forest-edge road exits, fords and road crossings, no closer than 10 km to each other on one road.
- Placements keep off water, off slopes steeper than 20 degrees and at least 30 m from another placement. Poisson-disc sampling
  inside the zone, seeded by the region seed and the placement kind, so a rebuild repeats.
- Authored placements win. A generated placement that overlaps one is dropped.

## Authoring

`openglcontext-editor` gets a region mode beside its octree baker: paint zone polygons, draw ways, drop placements, lock a zone.
The glisteel editor's road drawing is the starting point for ways. The editor writes `region.json` and, for a tile the author
finishes by hand, an authored tile file the region map then names.

## Cost

A 10 km radius is 314 km^2. Anything instanced stays within about 300 m. Beyond that a field is a ground texture, a forest is
impostors and a way is a ribbon. The targets are 60 fps at 4K on the Radeon 8060S, an RTX 3060 Ti as the baseline card and an
RTX 1650 mobile as the minimum. Each generator builds on a worker thread and a tile must build in under 50 ms of GL-thread time.
Coordinates 10 km from the origin lose float32 precision, so tiles use `TileGenerator.origin` as the town tiles do.

## Phases

1. Prerequisites: the town generator finished, and a reasonable selection of generated NPC characters
   (`CHARACTER-CROWD-BEHAVIOUR.md`), so farms, roads and inns have people to put in them.
2. `RegionMap`, its JSON schema, zone and way queries, and the town's export of its footprint and gate roads. Tests on the schema and
   the queries.
3. `RegionTiles` and the meadow generator. The town's apron is replaced by meadow, so the edge of a town meets grass with
   scattered growth.
4. Fields.
5. Forests, with the zone edge blend.
6. Ways: main roads, tracks, wet-ground surfaces, fords and small bridges.
7. Placements: farmhouses, inns, ruins, authored assets, and the fill around a placed structure.
8. The editor mode.

Each phase ends with an installed `oglc-*` demo that walks the result, tests, and the documentation for what it adds.

## Open questions

- Whether `roadnet` and `roadmesh` move from `openglcontext-towns` into the engine, or the track mesher imports them from there.
- How zone kinds map to the splat terrain's layers, and whether a zone carries its own layer set.
- Season: whether a map has one crop state or a calendar the application sets.
- Whether a region map covers one town or a whole world with several, and how two overlapping authored tiles resolve.
- Where a `dungeon_entrance` leads: a placement can name an interior tile, and the loading of that tile is not designed here.
