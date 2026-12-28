# Ray tracing at interactive rates on large worlds

**Status:** 🟡 Landed, goal not closed. The work of `vk-spike` and its feature
branches is in `develop`. Skinned characters are in the ray scene
(`rayTracedFigures`, `docs/vulkan.rst#vulkan-ray-figures`). Open: the "Open"
points under "Integration of the feature branches", soft traced shadows, and the
quality phase.

## Goal

Set by the maintainer 2026-12-06: continue until `api='vulkan'` with the
ray-tracing features reaches performance and quality parity with the OpenGL
renderer, and implement the quality features of the reconstructed GTA VI
pipeline (<https://ben3d.ca/blog/gta-6-graphics-rendering-what-we-know-so-far>,
an author's reconstruction, not a published pipeline), optimised to run at 60
frames a second or better with at least 1920x1080 rendered and temporally
upscaled to 3840x2160.

## How it is measured

- Radeon 8060S through Mesa, offscreen, nothing else using the card
  (`flock` on the benchmark lock).
- Output 3840x2160, `temporalAA='taau'`, `renderScale=0.5` (1920x1080
  rendered), all ray-tracing options on.
- Two walks: `opengl_towns` `samples/tiles-fantasy-city` at dusk along
  `walk.json` at 15 m/s; the forest demo at quality `high`.
- Pass: mean at least 60 frames a second on both walks, and the slowest 1% of
  frames no longer than 33 ms.
- Quality: settled pictures beside the OpenGL renderer's from the same view,
  with no artefacts of the ray features (blotches, seams, ghosting, grain that
  does not settle).

## Progress, 2026-12-06

Mean frames a second, all ray options on; OpenGL `develop` for comparison.

| walk, setup | OpenGL | traced at the start | traced now |
|---|---|---|---|
| town 1080p native | 114 | 10 | 34 |
| town 4K from 1080p | 74 | — | 21 |
| forest 1080p native | 120 | 79 | 82 |
| forest 4K native | 109 | 37 | 42 |
| forest 4K from 1080p | 104 | — | 65 (slowest 1% 40 ms) |

The town at 4K from 1080p: CPU about 23 ms in a frame without a mirror view and
48 ms with one; the graphics card about 21 ms.  What would close it, measured:

- The planar mirror of the river is drawn every third frame where its water is
  out of sight (the mirror's box spans the town): 8 ms of the card and a second
  walk of the scene.  Traced reflections do not reach water: the water surface
  is blended and so not in the G-buffer.  Either mirrors are skipped while
  nothing of them is seen (the device has no occlusion queries), or water traces
  its reflection as it is shaded.
- Per-shape Python, about 25 us a shape a view for 300 to 400 shapes: the static
  renderer below.

## Static renderer (branch `gpu-driven`)

Static pooled meshes registered once, as columns: world matrices, material
tails, bounds, pipeline variant and pool range.  Each view's matrices, culling
and indirect records are then NumPy over the columns, with no per-shape Python;
one multi-draw per variant and page.  What it needs:

- a lit shader variant that reads material maps and `Mapping` blocks from a
  table indexed per instance (the instance index into a material column), maps
  in a texture table, one sampler; materials with extension maps, texture
  layers, states, zones, light scopes, mirrors, waves or clip planes keep the
  per-draw path;
- the ray scene fed from the columns, changing only when shapes do;
- in traced mode these casters need no shadow maps; the picking frames use the
  per-draw path.

## Features

From the article, as this engine would have them.  Its numbers are the
author's estimates unless he names a source.

| feature | the article | here | status |
|---|---|---|---|
| Temporal upscaling | 1440p rendered, 4K shown | `temporalAA='taau'` | to be measured and checked with the ray features |
| Traced shadows once a pixel | shadow rays on PS5 Pro, sun and local lights | shadow pass after a prepass | done 2026-12-06 |
| Soft shadows from finite emitters, denoised | contact-sharp, softening with distance | one jittered ray to the sun's disc or a lamp's radius, filtered and accumulated | open |
| Ray-traced global illumination | about a ray for a quarter to half the pixels; screen first, then the ray scene; simple hit shading; a world cache for further bounces; denoised, accumulated, upsampled | `rayTracedGI` | done 2026-12-07 with the irradiance cache; calibrated to the environment's light, measured against a reference path trace; see `docs/vulkan.rst#vulkan-ray-gi` |
| Reflections | screen-space first, rays for the rest, low resolution, simpler scene, own denoiser | `rayTracedReflections` has the hybrid and the filter | denoiser for rough surfaces open |
| Ambient occlusion | part of the GI | one ray a pixel at half resolution, accumulated | done; folds into GI |
| Volumetric fog and light shafts | a 160x88x64 camera grid to 160 m, half-resolution march beyond, local lights in it | `volumetricFog`: that grid, up to 16 lights with traced or shadow-map visibility, temporal reprojection with jitter; aerial perspective past the grid: the medium integrated in closed form with the haze read from the sky and the sun's glow, blended over the last half of the range; unshadowed point and spot lights integrated per view ray for glow and cones | done 2026-12-06; aerial perspective and halo lights 2026-12-07, cost in [docs/vulkan.rst](../docs/vulkan.rst#vulkan-fog-cost) |
| Coloured shadows through glass | all consoles but Series S | rays treat glass as opaque or absent | open |
| Skinned characters in the ray scene, refitted | in the BVH, refit as they move | `rayTracedFigures`, for the figures the static store holds | done |
| Wet surfaces, puddles and rain | rain on surfaces, wet roughness and darkening, puddle reflections, falling rain lit by the scene, wind | `Weather` node and the `weather` option; wet hits in traced reflections | done 2026-12-06, cost in [docs/weather.rst](../docs/weather.rst) |
| Clustered local lights | lights assigned to tiles or clusters | a light buffer of any length, 32 by 32 pixel tile lists above 8 lights, sampled traced shadows | done 2026-12-06 on branch `vk-features` |

The scene that uses these together, and which of its parts exist, is in `plans/RT-SHOWCASE-SCENE.md` of openglcontext-raytrace-demo.

## Integration of the feature branches

Branch `vk-showcase` holds the features each of `vk-features`, `vk-fog`, `vk-weather` and `vk-water` added to `rust-core`, merged in
that order on 2026-12-07.  `tests/unit/backends/vulkan/test_vulkan_features_together.py` draws a wet street with a neon strip over a column, thirty
lamps, a canal, haze and rain with every option on, and checks for each option that switching it off changes the region it acts in.

Where the branches met:

| place | what it holds after the merge |
|---|---|
| light buffer and the frame block | `Frame` holds `light_info` (where the view's lights are in the light buffer, its tile lists, tiles across) in place of the lights, and ends with the two weather vectors; `webgpuscene.FRAME_BYTES` counts both |
| hit shading | `_rt_scene_hit.slang` is the one place a traced hit is shaded, for `rt_reflect.slang` and `water.slang`: the hit's light buffer (`light_list`, binding 12 of the trace group), exact lights up to 8 and a strength-weighted choice of 8 above that, a ray toward each light that has one or is sampled, and the weather's wet surface |
| water lights | the highlights of `water.slang` and its caustics read the light buffer, with the rays of the lights that cast and of the sampled lights; the water pass binds the buffer and the frame's number as the reflection pass does |
| fog lights | `fogvolume.fog_lights` takes the 16 strongest rows of the light buffer, the emissive shapes' among them and not the headlight; a light traces its visibility where it has a ray of its own or is sampled, four at most, and a light's shadow map is found by its lamp's index (`FogParams.origins`) |
| rain | lit by the 8 lamps that matter most near the eye (`NodeFrame.lamps`) and by the panorama's mean radiance; a far box of streaks to 3.2 times `rainRadius`; the lights of emissive shapes are not among them |
| options | `renderoptions.ENVIRONMENT`, `ContextDefinition`, `[project.scripts]`, the documentation index and `CLAUDE.md` list the options and the commands of all four branches once each |

Open after this merge:

- water lights are summed over every light of the view for each water pixel, with no tile list;
- rain takes no light from the emissive shapes.

### `vk-gi`

Merged 2026-12-07 as the fifth.  Its hit shading, which it had moved into `_rt_hit.slang`, is in `_rt_scene_hit.slang` with the
light buffer, the sampled light choice and the wet surface; `_rt_hit.slang` is gone.

- `_rt_scene_hit.slang` holds `build_hit` (its callers call it after `trace_hit` for a hit they shade), `limited_sample(radiance, limit)`, `ambient_share` and
  `hit_diffuse`.  The reflections limit a sample to 12 and the bounce light to 32.
- `rt_gi.slang` sets the shared `hit_pixel` for the choice of lights, and its own constant buffer is binding 13 of the trace group,
  after the light buffer.  `webgpuraygi.py` passes `traced.seed` and keys its group by `traced.lights`.
- `webgpurayreflections.hit_bindings` lists the light buffer as binding 12; the reflection, water and bounce passes bind through it.
- `traced_gi` joins `traced_reflections`, `traced_occlusion` and the water draws in `traces_surfaces` and in what the ray scene is
  built for.

### `vk-gi2`

The traced bounce light of 2026-12-07, measured against a reference path trace (`rayTracedGIReference`).

- Sponza under a sun with the bounce light matches the reference within 5 per cent in the regions measured
  (`tests/unit/backends/vulkan/test_vulkan_ray_gi_sponza.py`); the atrium is dark because the courtyard is a slot 6 m wide and 11 m high under a studio sky and a
  sun that reaches strips of its floor, as the reference finds it. The earlier picture was no darker than the reference was.
- An escaped ray brought the environment's irradiance in its direction, so a surface under an open analytic sky took 88 per cent of the
  light it took without the option. A pixel is now lit by the environment's irradiance on its surface times the share of its radiance, weighted by
  direction, that the escaped rays carry, and an open surface is within 1 per cent.
- The 1.66 times of the box lit through a hole was light of the probes the walls separate from the room, which a lookup took through the walls, and
  the outside of the box was lit by the sun. A lookup counts a probe only where the links (`rt_gi_links.slang`) join it to the probe that weighs most.
  The 7 per cent a bounce of the furnace was the time the cache takes to fill, not a loss: a box of albedo 0.6 is 90 per cent there at 150 frames
  and 97 at 400.
- The filter read the frame before a quarter of a texel off each frame, which carried the light 3 texels across a surface, and clamped
  the history to the neighbours, which took 10 to 35 per cent from sparse bright light. Both are gone.
- Cost at 4K from 1080p: the courtyard 7.8 to 4.3 ms standing and 3.9 walking; the showcase hero 18.2 to 4.5 ms and its walk 54.6 to 4.9 ms.
  The hit's lights read per-cell lists, which took the light choice of a hit from a hundred lights to four.
- The settled bounce light is not the radiosity: a box of 8 m lit through a hole, with the cache's cells of 1 m, is 1.13 of the radiosity once it
  has converged (1,200 frames; 1.25 with cells of 2 m), where the path-traced reference is 0.93 and a box lit by a glowing patch is 1.13 against the reference's 1.04.
  How the light gathers depends on how many frames came before the ray scene was whole: 400 frames after it, the same box is between 1.04 and 1.15, and
  at 100 frames between 0.66 and 1.27. `Context.framesToConverge` asks for 400 frames after the ray scene last changes (`BOUNCE_FRAMES`);
  `tests/unit/backends/vulkan/test_vulkan_ray_gi.py` builds the scene in its first frame (`built_at_once`) so the frames drawn are the same on every run. Open: the cache's
  bias with the size of its cells, and the dependence of the first hundreds of frames on the frames before the scene was whole.
- Open: the bounce light under the showcase's canopy is 5 levels of 255 brighter than the reference's; the cache's light at a pixel is within
  20 per cent of the rays' in a box of 8 m; a scene lit by glowing surfaces that are not lamps shows grain; Sponza's picture with the bounce light is a third
  of its flat ambient in the shade, as the reference is.

### `vk-bridge`

A daytime scene for the bounce light, `oglc-bridge` (`docs/showcase.rst` and `plans/RT-SHOWCASE-SCENE.md` of openglcontext-raytrace-demo).

- A hit that a ray from the shaded underside of the highway meets on sunlit ground is lit by the sun with its traced shadow: a directional light is lit exactly
  at every hit (`gi_light_terms` of `rt_gi.slang`), and the picture agrees with the reference path trace in three views to a mean of 5 to 7 levels of 255 (the
  environment's light alone is 18 to 30 off). The shaders are as `vk-gi2` has them.
- Where the sky is hidden by the deck, the traced light is less than the environment's diffuse light (the frame means in the three views fall from 98, 96 and 83 to
  76, 63 and 63, the reference having 76, 68 and 67); where the sunlit paving or lawn is in view it is more, and takes their colour.
- Cost at 4K from 1080p with every feature on: 36 to 40 frames a second and a 99th percentile of 36 to 58 ms; the bounce light is 5.0 to 6.0 ms of the card's time and 5.6
  to 8.5 ms of the frame. The traced water is 4.7 ms where the canal fills a third of the frame.
- Open: water, vegetation cards and skinned meshes are not in the ray scene, so the underside takes no sparkle from the canal and foliage is darker than the reference's.

### `vk-garden`

Foliage in the ray scene and a park to show it, 2026-12-07 (`oglc-garden`, `docs/vulkan.rst#vulkan-foliage-rays`, `docs/showcase.rst#showcase-garden`).

- Alpha-masked materials are alpha tested by every ray: shadow rays of the lit pass, the shadow mask and the sampled shadows, reflection, water and bounce rays,
  the reference path trace, occlusion rays and the shadow rays of the fog. A masked placement is flagged not opaque (`RayPlacement.masked`), carries a hit record, and
  `_ray_alpha.slang` samples the base colour map's alpha at the candidate; 6 candidates a shadow ray and 3 a secondary ray. `OPENGLCONTEXT_RAY_ALPHA=0` places such meshes as opaque.
- Instanced tree meshes (`InstancedMeshLOD`) stand in the ray scene as proxy meshes of their near set (`NodeDrawer.ray_proxies`) and are left out of a traced frame's shadow maps.
- A translucent leaf (`diffuseTransmission`) is shadowed from the side the light arrives from, in the lit pass and the shadow mask (`RayShadows.casting.z`), and a bounce or reflection ray that meets one from the shaded side finds it lit through.
- Wind: `scenegraph/vegetation/wind.py` turns groups about pivots in the weather's wind (`WindSway`); the rays meet the groups where they are drawn. No vertex-stage wind: leaves do not flutter, and grass,
  flowers, shrubs and the vegetation layers' vertex stages do not sway. The 122 groups of the garden cost 11 ms of CPU a frame.
- With the leaves in the ray scene the traced bounce light in three views of the garden is within 2.3 to 5.6 levels of 255 of the reference path trace at 1920 by 1080 (the test holds 8 at 256 by 144);
  the flat ambient light is 52 to 70 levels off.
- Cost at 4K from 1080p: the walk 41.2 ms a frame (24 frames a second) with every option, 29.7 without the bounce light, 27.2 without the alpha test, 24.2 with neither the rays nor the bounce light;
  the town walk is unchanged (73.9 frames a second against 74.0).
- Open: the alpha test is 14.0 ms of the garden walk, 6.5 of the card's time the bounce light's rays; an opacity micromap, a coverage atlas read without the table of textures or a lower rate for the bounce rays would be the levers.
  A reference frame of 1920 by 1080 and one of 3840 by 2160 with 16 rays a pixel lost the device on this card, whose cause was not found; the stills use `--gi-rays 4`. Vertex-stage wind and proxies for ground cover are not built.
  The sway's CPU cost scales with the groups moved, and each frame that moves any rebuilds the ray scene's top level.

### Research scenes, 2026-12-19

The 25 views of the glTF research scenes (`gltf-research-scenes` pack, `oglc-gltf-regression --rays`) against the path traces they were
published with, the mean linear brightness of ours over the reference's on our picture cropped to the reference's frame: 17 within 0.75
to 1.3, Classroom, VeachAjar and Bathroom2 at 0.65 to 0.67, LivingRoom 1.37, Dragon 1.45 (framing), Kitchen and VeachMis 1.6, Bathroom 2.0.

- A traced reflection's hit takes the light of the bounces from the irradiance cache, as a bounce ray's hit does (`_gi_cache.slang`, shared by
  `rt_gi.slang` and `rt_reflect.slang`), where the bounce light is on.
- A still view's reflections average evenly down to 1/32 a frame, without the history clamp (`ReflectionSettling`); the rough wood floor of
  LivingRoom lost its blotches. The reflections' and the occlusion's filters read the frame before a quarter of a texel off, as the bounce
  light's did before `vk-gi2`; they read it where it is.
- Reflections in a scene with traffic: a car driving through the ray scene changes its version every frame, so the reflections never counted as
  still and weighed 0.3 a frame, which left rough metal and wet pavement as confetti, worse while the camera moved. `ReflectionSettling` now
  weighs 1/12 while the camera moves, and averages down to 1/16 where the camera stays over a changing ray scene, keeping the history
  clamp (on the showcase's station at 1280 by 720, a car roof's temporal standard deviation fell from 1.64 to 1.00 levels and a puddle's from 1.03
  to 0.54, where the same view with nothing moving gives 0.68 and 0.27). A metal under many lights is shaded by every light that reaches
  it (`SELECT_SPECULAR`), where a choice among the lights gave it grain.
- A pixel past `rayTracedGIFar` and a reflection's hit take as their reference probe the heaviest one a ray reaches: the probes above
  Kitchen's ceiling, valid and dark, blacked out the top of its walls.
- Each probe face traces four rays a frame (0.2 to 0.3 ms more of a 15.4 ms frame on a GeForce RTX 3060 Ti, VeachBidir at 1920 by 1080),
  and a cache whose window and light stay as they are averages evenly down to 1/256 after 40 frames; the filter of a still view averages
  down to 1/64. The cell-sized blotches of VeachBidir's walls are gone.
- The cache's window is centred 0.3 of its extent ahead of the eye: VeachBidir's camera stands 12 m outside its 8 m room, and the room's
  far half was outside a window centred on the camera.
- The box lit through a hole (`test_vulkan_ray_gi.py`) settles at 1.12 of its radiosity at the default `rayTracedGIFar` (1.16 before).
  Read from the cache at every pixel it is 1.28 with cells of 1 m and 1.62 with 2 m, where one ray a face gave 1.17 and 1.25: the frame
  number the rays step by is taken modulo 64, so one ray a face saw 64 directions and four see 256, and 256 spaced a cycle apart give the
  same 1.28. The excess is in the corners (the floor 1.13 in the middle, 1.55 at the corners; the foot of the walls 1.47), where the
  probes nearest stand in the walls and the lookup takes probes a cell away. Those probes are in sight of the corner, so a visibility
  term would keep them; what they lack is the corner's own occlusion, which a pixel's rays give within `rayTracedGIFar` and the
  occlusion options give past it.
- The traced bounce light scales the environment's specular light the reflections leave by the light its rays found over the
  environment's irradiance on the surface (the lit pass writes that irradiance's luminance in the alpha of the G-buffer's specular light).
  Classroom2's sky reflection lay over the room as a grey haze and its chalkboard read grey; the board is black and the room keeps the
  reference's contrast (0.98 to 0.79 by brightness, the reference's view taking in more of the windows). Kitchen has no environment and is
  unchanged at 1.60: its view is wider than the reference's and its walls whiter.
- On desktop GL the research views are lit by `sceneProbeGrid` (`SceneSpec.probe_grid`), and a grid kept fresh by captures counts the
  frames until every probe has arrived three times in `framesToConverge`, which a settled capture waits for.
- A capture on GL (probe grid, zone, mirror probe) drew an `HDRBackground` through the frame's tone curve and clamped to 1 unless bloom
  was on, and drew its sun where the sun lit the scene as a directional light. It draws the sky in linear radiance, and the sky without
  its sun where `sunLight` is set (`ZonesMixin.capturingLight`).
- On GL a clear coat's reflection of the environment was added after the grid's scale of the specular light, and with the environment
  off the coat reflected an analytic sky at `iblIntensity`: LivingRoom's coated floor reflected the sky at 13 indoors (2.26 of the
  reference). The grid scales the coat's reflection as the base layer's, and with no environment the coat reflects the grid's light
  (0.85). GL with the grid against the references: Kitchen 1.01, LivingRoom2 0.99, CornellBox 1.28, BreakfastRoom 0.99, Classroom 1.30,
  BmwM6 1.38, VintageCar 1.48. VeachBidir is black and Spaceship (0.45) and CoffeeMaker (0.56) dark: their light is small, bright
  emitters that a capture face of 64 texels mostly misses. Vulkan makes such shapes lights (`emissiveLights`); GL has no counterpart.
- The filter's history and the cache are half floats, and their least blends (1/64 and 1/256) moved a texel by less than a half float's
  step once it was within 3 and 12 per cent of what its frames found: each froze where its first frames put it, and those depend on what the
  scene had built by then, so `--rays` drew BreakfastRoom and Classroom2 differently each run (13 to 44 per cent of pixels). Both are now
  stored rounded down or up at random (`_half_rounding.slang`), so they move by the blend on average: two runs differ in under 0.6 per cent of
  pixels. The rounding is to a half float in the shader, since lavapipe truncates when it converts. A box of glowing walls of albedo 0.8
  settles at 0.92 of its radiance (0.89 frozen), and 0.6 at 0.994 (0.982).
- Unfrozen, the box lit through a hole reads 1.21 (rays) and 1.41 and 1.79 (the cache alone, cells of 1 m and 2 m): the frozen 1.12,
  1.28 and 1.62 had been held down by the freeze, and the reference trace is 0.96. The test bounds are 1.25 and 1.45. A probe at its
  cell's centre is half a cell into the room from the wall it lights, where everything the room sends is nearer.
- Tried and taken out: measuring each face just short of the side of its cell behind it, a lookup interpolating where the faces were
  measured. The box went to 1.17 and 1.31 (2 m cells 1.90) and Classroom from 0.72 to 0.86 of its reference, but CornellBox, a 2 m room
  on the cell boundaries, from 1.01 to 0.85 where the reference trace gives 1.02; testing the setback for a surface in between with the
  shadow or the seen mask left it at 0.85. The cause was not found.
- Open: VeachBidir's walls lit only by the bounce are 0.5 to 0.7 of the reference: the metal insides of its two lamps reflect the emitter,
  which a panel light (`webgpuemitters`) does not carry, and a bounce ray's hit on metal takes no specular light. Bathroom, Kitchen and
  VeachMis are brighter than their references around their windows and on VeachMis's back wall. The references are square or wider than the
  900 by 640 views, so the comparison crops ours.

## Performance

Measured before this plan (`VULKAN-BACKEND.md`, "Large worlds"): the traced
town walk at 31 frames a second at 1920x1080 native, the traced forest walk at
42 at 3840x2160 native.

Work, by what the profiles show:

1. Per-draw Python in the device pass (about 700 draws a frame in the town):
   draw runs from shared vertex pools with multi-draw indirect.
2. The per-frame cost of the ray scene's collection (`_reflected`,
   `FrameRays.update`).
3. Mirror views trace their shadows as they shade.
4. Resolves and corrections at the rendered size (about 6 ms of the card at 4K
   native in the forest).
5. New tiles: buffers made on the render thread (the traced town's slowest 1%
   of frames, 237 ms).

## Quality phase, after interactive 4K

Set by the maintainer 2026-12-06.  Once the traced renderer runs interactively at 3840x2160 (the
measures above), the work turns to what the picture shows, so that whether `api='vulkan'` with ray
tracing becomes the default backend is decided on the quality it gives for its cost.  The features
to work through, each judged against the OpenGL renderer's picture of the same view and by its frame
cost:

- neon and emissive lighting from the article: emissive surfaces and signs lighting their
  surroundings (local lights from emissive meshes, traced soft shadows, bounce from the traced GI),
  with the bloom and fog they sit in;
- weather: rain on surfaces (wet roughness and darkening, puddle reflections), falling rain and
  snow particles lit by the scene, wind on vegetation and cloth, lightning as a light source,
  fog and volumetric light shafts;
- water: traced reflection and refraction of the sheet itself (`rayTracedWater`, done 2026-12-06: the sheet is shaded in a pass of
  its own over the lit picture), shoreline foam (done), underwater, caustics, wet surfaces beside it;
- skin and characters: subsurface scattering of skin (the opengl_people figures), hair, eyes,
  cloth sheen, skinned meshes in the ray scene so a character casts traced shadows and shows in
  reflections;
- the features of the table above that are open: soft denoised shadows, traced global illumination,
  coloured shadows through glass, clustered local lights, rough-reflection denoiser.

The measure is a still and a walk of each of the worlds with each feature on and off, the picture
beside the OpenGL renderer's, and the milliseconds the feature adds at 4K from 1080p.

