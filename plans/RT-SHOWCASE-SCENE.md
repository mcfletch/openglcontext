# A showcase scene for the Vulkan renderer

**Status:** planned 2026-12-06; the scene is built (below).  The order of work after the scene is the maintainer's.

## What it is for

One world that uses together the features `api='vulkan'` has and the ones
[RT-REALTIME-PARITY.md](RT-REALTIME-PARITY.md) takes from the reconstructed GTA VI
pipeline, so that the backend is judged on a picture and a frame time and not on
test frames.  It is modelled on the article's own scenes, not copied from them:

- a gas station at dusk lit by a red neon strip, a lit sign and car headlights, with a skyline behind;
- a canal at dusk with police lights on a bridge, a yacht, and the lights reflected in the hull and the water;
- spotlights behind figures cast shadowed shafts through fog at night;
- a neon-lit alley, where a ray from the pavement picks up the colour of a wall (traced global illumination).

## The scene: a petrol station at dusk

**Status:** built 2026-12-07 as `oglc-showcase` (`OpenGLContext/bin/showcase/`, `docs/showcase.rst`).

The first sample (`oglc-forecourt`: a flat plain, a box canopy, a floating price sign, coloured bulbs, a flooded ground) was judged
against a mood reference, and the scene was redesigned: concrete that is damp and not flooded, a built environment of real
structures with lights from lamps, panels, tubes and windows, haze, and a place with cars, people and trees. The canal, the yacht and
the water views are not in it (`rayTracedWater` has its own demo).

A forecourt of 88 by 40 metres with a road along its front. A canopy 30 metres long on eight round columns slopes down 1 metre along
its length; its underside has 14 recessed light panels and its front and end edges a red neon tube in an aluminium channel above an
amber one. Behind it a shop with a glazed lit front, a name in channel letters and a roof of plant, and a tyre shop with a half-raised
roll-up door and a painted sign. A lattice mast of 17 metres carries a giant tyre and a neon arrow with chrome-returned letters, and a
price totem stands at the other end. The road has a crowned asphalt carriageway, kerbs with a gutter, two dropped driveways, a
crossing with traffic lights, lamps on both sides and poles with wires. Fourteen towers 300 to 800 metres out stand in haze over 150 lower
blocks. Cars (a lowrider with green underglow, an SUV, a pickup, a police car, a sedan) are parked and two drive; people, a dog, a
cyclist and a rider are about; palms, trees and a hedge line the road. The surfaces are damp (wetness 0.5, puddles 0.18) and rain
comes on a key.

Three camera paths, each 20 s (`paths/*.json`): a crane shot from above the road across the canopy to the mast and the skyline (the
near view from eye height is the second), a walk through the forecourt at eye height, and a slow drive along the near lane.

## The daytime scene: a highway over a street and a canal

**Status:** built 2026-12-07 as `oglc-bridge` (`OpenGLContext/bin/showcase/bridge*.py`, `docs/showcase.rst#showcase-bridge`) on branch `vk-bridge`.

The article's "under the bridge" shot is a daytime picture of traced global illumination: the underside of a concrete highway and the ground
under it are out of the sun, and what lights them is what the sun lights beside the opening. The scene is a street and a canal at midday
under a highway on piers, with grass, palms, brick and glass buildings, cars, people and bicycles. The sun is a directional light with a traced shadow, the sky a day
panorama, and the same views are drawn with `rayTracedGI` off, on and as the reference path trace.

| element of the scene | feature | built from | status |
|---|---|---|---|
| warm bounce from sunlit paving, green from the lawn, onto the underside and the piers | `rayTracedGI`, `rayTracedGIFar` | the sun as a directional light lit exactly at every hit | done; the drawn light is within a mean of 5 to 7 levels of 255 of `rayTracedGIReference` in three views (without it, 18 to 30); the underside near the sunlit ground is at least 12 per cent brighter and warmer than the environment's light, and deeper in the shade darker |
| a strip of sun through the slot between the carriageways | traced shadows, `Fog` shafts | `viaduct.deck_outline`, two carriageways 2 m apart | done |
| the canal and its caustics | `rayTracedWater` | `water_surface`, `BREEZE` | done; the sheet is not in the ray scene, so the bounce light has no water in it |
| sparkle from the water on the underside | | | open: needs the water sheet in the ray scene |
| weathered concrete, cracked asphalt, brick, glass | PBR maps | `bridgemap.py`, `textures.py` | done |
| reflections of the sky in glass and of the deck in the water | `rayTracedReflections` | smooth glass maps | done |
| the day sky and the haze | `dusksky.dusk_panorama`, `Fog` with `aerialPerspective` | | done |
| frame time | 60 frames a second at 4K from 1080p | | not met: 36 to 40 frames a second (99th percentile 36 to 58 ms) with every feature on, 50 to 58 with the bounce light off; see `docs/showcase.rst#showcase-bridge` |

## The garden scene: a park in the afternoon

**Status:** built 2026-12-07 as `oglc-garden` (`OpenGLContext/bin/showcase/garden*.py`, `docs/showcase.rst#showcase-garden`) on branch `vk-garden`.

The article's vegetation shots are a sunlit park: leaves cut against the sky, light through a canopy onto the ground and the people, green bounce light under the
crown, trees in water. The scene is a promenade across a lawn with flowering borders, palms and broad-leaved trees, a pond, benches, people and a skyline in haze.

| element of the scene | feature | built from | status |
|---|---|---|---|
| dappled sun on the path, the lawn and the people | traced shadows with the leaf cards alpha tested | `RayPlacement.masked`, `_ray_alpha.slang`, `FrameRays` (`TESTED`) | done; shadow, reflection, bounce, occlusion and fog rays all test the alpha, at most 6 candidates a shadow ray and 3 a secondary ray |
| green bounce light under the canopy and in its shade | `rayTracedGI` with leaves in the ray scene | leaf cards in the ray scene; translucent hits lit from behind (`light_term`) | done; within 2.3 to 5.6 levels of 255 of `rayTracedGIReference` in three views at 1920 by 1080 (the flat ambient light is 52 to 70 off) |
| leaves glow with the sun behind them | `diffuseTransmission` in the lit pass and in hits | far-side shadow of a translucent surface (`shadow_factor(far_side)`), the shadow mask's `through` | done |
| trees that sway, with their shadows | `WindSway` rotating groups; rays meet the leaning trees | `scenegraph/vegetation/wind.py` | done for groups; leaf flutter, grass and the layers' vertex stage have no wind |
| instanced tree meshes in the ray scene | `NodeDrawer.ray_proxies`, `MeshDrawer` | the near set as proxy meshes, alpha tested | done; ground cover and impostors are not in it |
| veined leaves, bark, mulch, flowers | maps made in code | `gardenmap.py`, `assets/vegetation.py` | done |
| the trees in the pond | `rayTracedWater` | `water_surface` | done; the sheet is not in the ray scene |
| frame time | 60 frames a second at 4K from 1080p | | not met; see `docs/showcase.rst#showcase-garden` |

## What each part is, and where it stands

Status is for `api='vulkan'` on the branch `vk-scene`, which holds the merged feature branches.

| element of the scene | feature | built from | status |
|---|---|---|---|
| neon tubes, panels, windows, letters, lamps | emissive shapes as direct lights, with traced soft shadows | `PhysicalMaterial` emissive over `emissiveLightThreshold`; every glowing piece its own shape | done: more than 200 lights; cost about 16 ms of a frame at 4K from 1080p (light selection, `docs/vulkan.rst#vulkan-light-selection`) |
| street lamps, headlamps, spots over signs | spot lights with traced shadows | asset lights, `SpotLight` | done; the first 8 casting lights are traced, the others sampled |
| damp concrete, puddles, rain | wetness, puddles, rain streaks | `Weather` | done; a puddle follows a noise mask and not the dishes of the ground model |
| reflections of the neon, lamps and towers in the ground | traced reflections | `rayTracedReflections` | done |
| haze and the shafts of lamps | volumetric fog | `Fog`, `volumetricFog` | done; the 16 lights that scatter are those that matter most to the eye (changed for this scene) |
| the sky and the light it gives | HDR panorama as background and image-based light | `dusksky.dusk_panorama`, `HDRBackground` | done; dusk, late dusk and night on a key |
| towers with their own lit windows | emissive texture under the light threshold | `skyline.py` | done |
| blocks and mid-rise buildings as buildings | `facade.FacadeKit`: openings with reveals, sills and frames, a lit room behind each lit window, balconies, fire escapes, set-backs, roof plant; `interiors.room_atlas` | `skyline.py` | done 2026-12-07 on branch `vk-look`; ~127,000 quads, built less finely beyond 140 and 230 m and on faces that look away from the site (`docs/facades.rst`) |
| an overcast sky for the rain | `dusksky.dusk_panorama(overcast=)`, `Weather.overcast`, `WeatherSky` | `scene.py` key `c` | done 2026-12-07 |
| damp concrete that is not a mirror | the water film takes the surface's roughness, smooth only in hollows of the grain and in puddles (`_weather.slang`); broom marks and aggregate in `textures.concrete_apron` | `ground.py` | done 2026-12-07 |
| cars, people, palms, lamps, wires, props | static pooled meshes, folded by material | `showcase.assets`, `flatten.py` | done; the people are not in the ray scene |
| lettering | channel letters from glyph outlines | `scenegraph.lettering` | done |
| camera paths | timed paths with look points | `viewer.camerapath` | done |
| bounce light from the neon onto walls and the ground | ray-traced global illumination | `rayTracedGI`, key `i` | off by default: it cost about 27 ms when the frame was 65 ms; its effect on this picture is slight (`--gi`, key `i`) |
| coloured shadows through glass; skin scattering | | | open |
| frame time | 60 frames a second at 4K from 1080p, slowest 1% under 33 ms | the measure in RT-REALTIME-PARITY.md | not met: see below |

### Frame time

On the Radeon 8060S at 3840 by 2160 from 1920 by 1080 the scene with all features on runs at the figures in
`docs/showcase.rst#showcase-scene`; with the emissive lights, fog, rays, weather and global illumination off it is CPU-bound at about 29 ms (21 ms of CPU). The pass records
about 200 draws in 80 render passes a frame whatever the scene holds, and the emissive lights (the scene's 186 and the assets') add about 16 ms
(2026-12-07: 43 ms before the light selection pass, the tile lists made on the device and fewer lights shaded by a hit; the frame is 56.1 ms, 17.8 frames a
second, with the lit pass 22.3 ms of it). `--emissive-threshold` trades lights for time, though the assets' own glowing parts reach 14. The cars that drive are moved by writing the columns of their
shapes in the static store (`plans/rust-engine.md`). Levers that were found and used: shapes made `unique` so that the pass pools
them (890 shapes asked each frame at 35 microseconds each otherwise), assets folded by material, a reach for each emissive light
(`webgpuemitters.CUTOFF`), a selection of the lights that shade each 2 by 2 pixels (the strongest 8 and 4 chosen among the rest, with the rest's
diffuse light as the sum of their irradiance), tile lists made by a compute pass, and 2 or 3 strongest and 2 chosen lights for a hit. Levers that were
not taken: a partial settled walk that tolerates a few moving shapes, fewer render passes a frame, and the lit pass's cost per light: with the lights
selected it still takes 22.3 ms, 11 ms more than without the emissive lights, and a pass over a G-buffer of the lights it selects was not built because
the G-buffer holds no base colour for a metal.

#### The hero frame by merge (2026-12-08)

The hero path at 3840 by 2160 from 1920 by 1080, traced shadows, reflections and occlusion, no global illumination, on the Radeon 8060S. The GPU
time of a frame is the sum of its render and compute passes (`gpuprofshowcase`, two runs each, in a quiet window); the wall time is the
interval between frames.

| tree | GPU ms | lit pass | reflections | sampled shadows | occlusion |
|---|---|---|---|---|---|
| vk-litcost | 31.7 | 13.4 | 5.8 | 2.6 | 0.7 |
| + vk-look | 35.1 | 15.2 | 7.0 | 2.5 | 0.9 |
| + vk-garden | 39.2 | 15.1 | 9.4 | 4.0 | 1.3 |
| + vk-garden, `OPENGLCONTEXT_RAY_ALPHA=0` | 36.4 | 15.3 | 7.7 | 2.7 | 1.0 |
| + vk-people | 38.6 | 14.2 | 9.4 | 4.0 | 1.3 |
| + vk-people, `OPENGLCONTEXT_RAY_ALPHA=0` | 34.4 | 14.1 | 7.2 | 2.4 | 0.9 |

- vk-look adds 3.4 ms: facades and interiors add triangles to every ray pass and to the lit pass.
- vk-garden adds 4.1 ms, 2.8 of it the alpha test of rays: the hero scene places 61 masked meshes of 60512 triangles among 688 placements of 1.06 million
  triangles. Of the 6.2 ms the alpha test costs in one measured run, 2.2 ms is the ray queries offering candidates and reading a record, 1.6 ms is
  reading the triangle's texture coordinates through the index and vertex buffers, and 2.4 ms is the texture read. Reading the vertex buffer as
  bytes in place of floats changes no pass by more than the run-to-run difference.
- vk-people adds 0.3 ms of GPU time (the motion pass 0.19, the pose compute 0.11, skinned shadow casters) and a wait on the CPU: the pose of a crowd was
  submitted as a frame, and a submission counted among the two frames in flight made the host wait for the previous picture, about 70 ms in the
  frame in which figures were posed. Crowd poses are submitted uncounted (`Device.submit(frame, counted=False)`).
  The frame interval of the hero loop fell from a mean of 52 to 60 ms (95th percentile 118 to 137 ms) to 46 to 47 ms (66 to 75 ms) while other
  processes used the machine. The CPU time of a frame rose from 21 to 27 ms to 33 to 44 ms, since the host now records a frame while the
  processor draws the one before and the two share memory.
- The figures of the hero loop were posed in one frame in three: those at 15 and 7.5 poses a second that a long frame had left behind were all due
  again in one frame (`PoseSchedule`). They keep their phases now; the 95th percentile of the frame interval did not change.

## Order of work

Set by the maintainer 2026-12-06: implement the features, then make sample content that demonstrates each.
Each step below is a feature in the engine with its tests and its page in `docs/`, and a small sample that
shows it; the showcase scene is assembled from the samples once the steps are in.

1. More local lights than a frame block holds: a light buffer, clustered or tiled by the pass, with the first
   few casting traced shadows.  The base of the next step.  Done 2026-12-06 on branch `vk-features`: the lights are a storage
   buffer of any length; a view over 8 lights reads its pixel's tile list; traced shadows are a ray each for 8 lights and
   sampled for the rest (two strongest traced, one chosen by reservoir sampling).  Tiles against the loop and the sampled
   shadow's error are measured in [docs/vulkan.rst](../docs/vulkan.rst).  Compute binning and a per-light CPU cache are not built.
2. Emissive surfaces as direct lights, with soft traced shadows.  Done 2026-12-06 on branch `vk-features`
   (`emissiveLights`).  The sample for steps 1 and 2 is `oglc-forecourt`: a forecourt at dusk under neon strips, a lit sign and
   120 coloured bulbs, 175 lights with the option on ([docs/vulkan.rst](../docs/vulkan.rst#vulkan-forecourt)).
3. Material wetness and puddles; rain particles lit by the scene.  Done 2026-12-06 (`Weather`, `oglc-weather-demo`).
4. Volumetric fog and light shafts (done 2026-12-06, `docs/vulkan.rst#vulkan-volumetric-fog`).
5. Water traced reflection and refraction (done 2026-12-06, `docs/water.rst#water-traced`).
6. Traced global illumination.
7. Pedestrians and cars in the ray scene; coloured shadows through glass; skin.  Cars are in the ray scene.  The pedestrians are animated
   (2026-12-08, branch `vk-people`): `character.population` poses them by distance and view, `routes` walks them along the pavement,
   promenade and quay with their feet on the ground, and `bin/showcase/cast.py` hands each scene's people to it
   ([docs/characters.rst](../docs/characters.rst#characters-population), [docs/showcase.rst](../docs/showcase.rst#showcase-cast)).  A skinned mesh is
   still not in the ray scene: its shadow comes from the shadow maps, in the pose it has, and it is absent from traced reflections, occlusion and
   bounce light.  Putting it there takes a compute pass that writes each due figure's posed vertices and a refit of its bottom level structure,
   rate-limited by the same level of detail; it is not built.

Each step is measured by a still beside the OpenGL renderer's picture of the same view and by the
milliseconds it adds at 4K from 1080p.

## How it is judged

- The three camera paths run as a `walk.json` through `worldbench.py`-style captures at 3840x2160 from
  1920x1080: mean at least 60 frames a second, the slowest 1% no longer than 33 ms, with the features
  of each step on.
- Settled stills beside the OpenGL renderer's, with no blotches, seams, ghosting or grain that does not settle.
- A page per step that states what it costs and what it does not do.

## The bridge scene reworked (branch vk-bridge2)

**Status:** 2026-12-07; art direction was that the first bridge scene showed no detail but a railing, a clean water sheet, stand-in buildings, plastic grass and bean-bag shrubs.

What changed, by the complaint:

- Composition: five camera paths (`underpass`, `quay`, `rise`, `canal`, `lawn`) put a pier, the underside, a bank or the water within 10 m of the eye in every frame, with a bright opening beyond the shade.
  The quay's continuous railing is a chain between bollards.
- Water: `WaterStyle` has a body (`bodyVisibility`, `bodyColor`, `bodyAbsorption`) and films (`oil`, `litter`, `scum`), drawn by `water.slang`; the canal is a green-brown silt with oil slicks, litter and foam lines,
  flotsam rafts along the wall and the bank, and a launch with a wake.
- Buildings: `bridgefacade.py` builds the front rows with openings, reveals, glass that wears a room, frames, sills, shutters, balconies, laundry, awnings, shopfronts, cornices and roofs.
- Grass and shrubs: `bridgeflora.py` and `bridgeplanting.py`: a lawn map 144 m long that does not repeat, tufts near the camera paths, shrubs of cards of leaves with bent normals, clipped hedges.
- Dressing: girders, cross beams, cable trays and lamp cages under the deck, tags and posters on the piers, a waterline of stained stone, steps, rings, boats and a barge (`viaduct.underside`, `bridgedress.py`).

Landed on the merged engine (2026-12-08): the lawn is a vertex-coloured mesh wearing a 1.6 m tile, and the blades over it are opaque tapered strips (one to three triangles a blade, a colour gradient foot to tip,
`diffuseTransmission`) that cast shadows and are seen by the bounce light. The deck's shade lifts the lawn's colour (`bridgeplanting.shade_lift`) so the shaded bank is dark green. Seated people take their hips
from the bench plan (`bridgeplan.seated_origin`) and cloth and skin are held to a linear albedo of 0.4 (`bridge.CLOTH_ALBEDO`). Open: the water pass is the largest cost on `quay` and `canal`, and the people are not in the ray scene.
