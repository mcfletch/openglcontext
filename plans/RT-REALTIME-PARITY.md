# Ray tracing at interactive rates on large worlds

**Status:** in progress on branch `vk-spike`, started 2026-12-06.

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
| Ray-traced global illumination | about a ray for a quarter to half the pixels; screen first, then the ray scene; simple hit shading; a world cache for further bounces; denoised, accumulated, upsampled | `rayTracedGI` | done 2026-12-06 except the world cache; see `docs/vulkan.rst#vulkan-ray-gi` |
| Reflections | screen-space first, rays for the rest, low resolution, simpler scene, own denoiser | `rayTracedReflections` has the hybrid and the filter | denoiser for rough surfaces open |
| Ambient occlusion | part of the GI | one ray a pixel at half resolution, accumulated | done; folds into GI |
| Volumetric fog and light shafts | a 160x88x64 camera grid to 160 m, half-resolution march beyond, local lights in it | `volumetricFog`: that grid, up to 16 lights with traced or shadow-map visibility, temporal reprojection with jitter; aerial perspective past the grid: the medium integrated in closed form with the haze read from the sky and the sun's glow, blended over the last half of the range; unshadowed point and spot lights integrated per view ray for glow and cones | done 2026-12-06; aerial perspective and halo lights 2026-12-07, cost in [docs/vulkan.rst](../docs/vulkan.rst#vulkan-fog-cost) |
| Coloured shadows through glass | all consoles but Series S | rays treat glass as opaque or absent | open |
| Skinned characters in the ray scene, refitted | in the BVH, refit as they move | shadow maps only | open |
| Wet surfaces, puddles and rain | rain on surfaces, wet roughness and darkening, puddle reflections, falling rain lit by the scene, wind | `Weather` node and the `weather` option; wet hits in traced reflections | done 2026-12-06, cost in [docs/weather.rst](../docs/weather.rst) |
| Clustered local lights | lights assigned to tiles or clusters | a light buffer of any length, 32 by 32 pixel tile lists above 8 lights, sampled traced shadows | done 2026-12-06 on branch `vk-features` |

The scene that uses these together, and which of its parts exist, is in [RT-SHOWCASE-SCENE.md](RT-SHOWCASE-SCENE.md).

## Integration of the feature branches

Branch `vk-showcase` holds the features each of `vk-features`, `vk-fog`, `vk-weather` and `vk-water` added to `rust-core`, merged in
that order on 2026-12-07.  `tests/unit/test_vulkan_features_together.py` draws a wet street with a neon strip over a column, thirty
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

- `_rt_scene_hit.slang` holds `build_hit` (`trace_hit` calls it), `limited_sample(radiance, limit)`, `ambient_share` and
  `hit_diffuse`.  The reflections limit a sample to 12 and the bounce light to 32.
- `rt_gi.slang` sets the shared `hit_pixel` for the choice of lights, and its own constant buffer is binding 13 of the trace group,
  after the light buffer.  `webgpuraygi.py` passes `traced.seed` and keys its group by `traced.lights`.
- `webgpurayreflections.hit_bindings` lists the light buffer as binding 12; the reflection, water and bounce passes bind through it.
- `traced_gi` joins `traced_reflections`, `traced_occlusion` and the water draws in `traces_surfaces` and in what the ray scene is
  built for.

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

