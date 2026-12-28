# GPU time of the Vulkan frame

**Status:** in progress on branches `vk-gpu-lit`, `vk-gpu-rays`, `vk-gpu3`, `vk-water`, `vk-gpu4`, `vk-water2`, `vk-gpu5` and `vk-gpu6`, started 2026-12-08.

## Goal

The frame of the showcase's hero, garden and bridge paths at 3840x2160 drawn from 1920x1080 (`OPENGLCONTEXT_TAA=taau`,
`OPENGLCONTEXT_RENDER_SCALE=0.5`) with the ray options on takes 16.6 ms of GPU time or less, and the slowest 1% of frames 33 ms, with
no loss in the picture.  This plan covers the passes of the frame that are not ray queries: the depth prepass, the lit pass, the light
selection and tile lists, the temporal resolve and the bloom.  The ray passes (traced reflections, shadows, occlusion and bounce
light) are `RT-REALTIME-PARITY.md`'s.

## How it is measured

`scripts/gpu_pass_profile.py` writes a timestamp around every pass of the frame and one after each draw call of the prepass and the lit
pass, and counts the fragment shader invocations of those two.  The Radeon 8060S shares its memory with the CPU, so a run's passes
move together by tens of per cent with what else the machine is doing; the figures below are the median of three runs of each tree
alternated in one hold of the benchmark lock, on a machine at a load of 1 to 3.

## Findings

Hero path, GI off, ms of GPU time a frame (median of 3; the tree before is `vk-combined`):

| pass | before | after |
|---|---|---|
| lit pass (colour and G-buffer) | 13.8 | 6.4 |
| trace of the reflections | 11.6 | 10.8 |
| sampled shadows | 3.9 | 3.9 |
| resolves of the reflections | 2.1 | 2.0 |
| applies of the corrections | 1.1 | 1.1 |
| temporal resolve (4K) | 1.1 | 1.0 |
| light selection | 1.0 | 1.0 |
| bloom blur | 0.62 | 0.28 |
| tile lists of the lights | 0.28 | 0.04 |
| every pass | 39.3 | 30.2 |

With the global illumination on the lit pass takes 14.0 ms before and 6.5 after; the garden walk's 2.6 and 1.6; the bridge underpass's 1.4 and 1.2.

- The lit pass wrote depth.  A colour pass that follows a depth prepass, whose fragment stage can discard and whose pipelines write depth,
  was shaded for fragments behind the surface that shows: 3.87 million fragment shader invocations in a frame of 2.07 million pixels,
  1.95 million with the depth read-only (`encode_lit_gbuffer`).  The pass's time follows the invocations.
- What is left of the lit pass is the lights.  With the lights of the loop left out it takes 2.7 to 3.0 ms of the 6.4, with the material maps
  left out it takes no less, and with the environment's reads left out, or the shadow maps' and the filtered sampled shadows' (earlier runs), it takes the
  same.  44.7 lights reach each pixel of the hero view (a probe of its tile lists, in which 142 to 153 are listed for each tile); each
  pixel is shaded by the 8 strongest of the lights that have no ray of their own, 4 chosen among the others and the lights with a ray.
  A light is about 560 instructions of the loop.  The lights with a ray of their own are the sun and the first seven lamps in the scene's
  order (`casting_mask`), and those past the shadow mask's four channels are traced in the lit pass: with 4 of them in place of 8 the pass takes
  5.2 ms, 1.2 ms less, and the lights 5 to 8 are then sampled as the lights past them are.
- A bright pass, ten blurs and a composite made the bloom.  The blur applied five times is one kernel (`passes/bloomkernel.py`) read in
  two passes of 11 taps; the passes of a frame fall from 41 to 33.
- The tile lists were made by a thread for each tile looping over every light twice.  A work group for each tile, with a lane for each of 64 lights,
  makes the same lists in 0.04 ms.
- Left as they were, because a run of each showed no change: the temporal resolve's second `exp` for each of the 16 taps of its gather (1.17 ms before and
  after), the same pass over the lit loop (a hoisted view term of Smith's visibility, a Schlick power as multiplications, the loop over
  the set bits of the ray mask) at 2% fewer instructions, and a light's range test ahead of its cone and falloff (`light_attenuation`),
  whose pass times matched the tree without it in the quiet runs.  The barriers of a pass are 1 microsecond: an empty pass costs the
  GPU 30 microseconds with them and without.

## The lights of the lit pass, second pass over them

Measured on the hero path (GI off) with the machine quiet; a still is the settled picture of a path's second 2 or 6, compared with the tree
before it.  Two stills of one tree match to a mean of 0.02 to 0.08 levels, the choice of lights being made from the frame's number.

- Lights reaching a pixel.  A probe of the hero's frame (2,632 sample pixels): 59 lights have a non-zero attenuation at a pixel, 43 give more than 1/128
  of a unit of radiance (`CUTOFF` of the emissive lights), 30 more than 1/64, 11 more than 1/16 and 6 more than 1/8.  The strongest 4 carry 69% of the sum of
  what the lights give a pixel, 8 carry 78% (45% at the least of the pixels), 16 carry 86% and 24 carry 91%.  The lights are the scene's 40 light
  nodes (the sun, 39 spots, and the lamps among the points) and 414 point lights of its emissive shapes.
- The tile lists are not what a pixel costs.  A tile lists 142 to 153 lights and 53 of them reach a pixel of the tile; a pixel shades the 8
  strongest, 4 chosen and the lights with a ray, so its cost is those 12 to 20 and not the 44.7 that reach it.  Leaving the lights past
  their range out of the select pass's scan changed neither it nor the lit pass.  Binning by the depth range of a tile as well as its rectangle would shorten the
  lists to about a third, for the passes that walk a whole list (the blended surfaces, the water, the rain: 0.5 ms and 1.0 ms in the hero and the bridge).
- A ladder of the lights shaded in full.  Each rung changes the picture where the cars' lamps and the lit windows are, by more than the
  noise of the choice of lights (mean difference of a pixel against the tree before, over 2 views):

| rung | lit pass, ms | mean level difference | brightness change |
|---|---|---|---|
| 8 lights with a ray, 8 strongest, 4 chosen (as it is) | 6.4 | | |
| 6 lights with a ray | 5.9 to 6.5 | 3.2 to 3.6 | -1.1 to -1.2 |
| 4 lights with a ray | 5.1 to 5.4 | 3.3 to 3.4 | -1.0 to -1.2 |
| 6 strongest, 3 chosen | not told from the noise of the runs | 2.5 to 2.6 | -0.1 to -0.5 |
| 6 strongest, 2 chosen | not told from the noise of the runs | 1.6 to 2.4 | -0.5 |
| 4 strongest, 2 chosen, 4 with a ray | 5.5 to 6.1 | 3.7 to 4.3 | -1.9 to -2.1 |

  The rungs are in `OWN_RAYS` (`webgpurayshadows.py`) and `SELECT_TOP` and `SELECT_PICKS` (`_light_select.slang`); the engine keeps 8, 8 and 4.
- A rough dielectric (roughness 0.5 or more, F0 up to 0.1) left no specular light from the chosen lights and from the strongest past the fourth made no
  difference to the pass's time (6.3 to 6.5 ms against 6.5) and none to the first view's picture: the hero's surfaces are rarely of that kind.

## The other passes, and the mirror views

- The pass of a mirror view that draws the surfaces its depth prepass drew holds the depth read-only, as the lit pass does, with the draws ahead of
  the last of them in a pass before it and the rest in a pass after (`encode_mirror_view`).  It is covered by `tests/unit/backends/vulkan/test_vulkan_mirror_depth.py`
  and the mirror and reflection suites; its time on the town's mirror frames is not measured.
- Left as they were: making the bloom's glow from the picture the frame is drawn as, where it is upscaled, takes the bright pass from 0.34 to 0.11 ms and
  adds 0.1 ms to the composite, which then reads the 4K picture cold (30.4 and 30.0 ms of passes against 30.3).  A rough-dielectric rule for the specular light of the
  chosen lights, above.
- Not made, for want of a measurement: a pixel of `ssr_apply.slang` whose roughness is past the reflections' (`ssrMaxRoughness`, 0.6) is passed through before its
  four-texel upsample, which gives the pixel the colour and the specular light it has; the pass takes 1.1 ms.
- Hero path, GI off, ms a frame, those that take 0.1 ms or more outside the ray passes: lit pass 6.4, temporal resolve 1.05, light selection 1.0, the reflections'
  apply 1.1 and the occlusion's 0.26, fog 0.55, blended surfaces 0.52, prepass 0.5, sampled shadows' filter 0.35, bloom bright 0.34 and blur 0.28 and composite 0.26, motion 0.2,
  skeleton 0.12; 13 ms with the rest.

## Left for 16.6 ms

On this machine the hero's frame with the global illumination off is 30 ms of GPU time.  Of it 17 ms are the passes of the ray queries (the
traces of the reflections and of the occlusion, the sampled shadows, the shadow mask and the resolves), which this plan does not change; the passes
here are 13 ms, the lit pass 6.4 and everything else 1.0 or less.  A frame of 16.6 ms needs the two halves together at 16.6: the ray passes cut by
half and the lit pass to about 4, which the ladder above does not reach without changing the picture.  The levers the lit pass has are the number of lights with a ray of their own (`OWN_RAYS`, 8: 1.2 ms for 4 fewer),
`SELECT_TOP` and `SELECT_PICKS` (8 and 4: the lights shaded in full for each pixel, about 0.3 ms a light) and `sampleLightsFrom` (24), each at a cost
in the picture; and the fragments: the hero's 685,000 triangles cover 2.07 million pixels, 3 each, so most quads of 4 invocations are shared
by two triangles or leave lanes idle, which the geometry's levels of detail shrink.


## Ray reuse, the half-size passes and the lit pass's quads (branch vk-gpu3)

Measured on the Radeon 8060S with `scripts/gpu_pass_profile.py`, whose measured stretch is counted from the start of the camera path (the
passes of one stretch of a path are compared, whatever time the scene took to build), each pair of trees alternated in one hold of the benchmark
lock.  The clock of the card drifts by 5 to 25% between runs, so a changed pass is read after scaling the other passes of the run to the clock of
the run it is compared with (`scaled.py`: the passes the change does not touch, summed).

### The guides of the half-size filters

The filters of the reflections, the occlusion and the bounce light read the depth, the normal and the surface class of the G-buffer for each of 9 to 49
neighbours and worked the position out for each.  One pass now writes what they weigh by as two half-size textures (`RayGuide`), and each neighbour
is a texel of them.  Hero path, GI off, ms a frame: the reflections' filter 1.03 to 0.49, the occlusion's 0.80 to 0.17, the guides 0.05, the
frame 21.8 to 20.6 (two pairs: -1.23 and -1.18).  Settled stills of the hero path at 6 s (300 frames, 960 by 540 drawn into 1920 by 1080) differ from the tree before by a mean of 0.67 and 1.24 levels
(mean level 84.5 and 84.6), and two stills of the tree before by 1.19 (mean level 84.5 and 84.1): the difference is the grain of the rays.
The guide for the upsample of the reflections' and the occlusion's corrections (the flat normal of each
texel in place of the five depth reads of `upsample_weight`) was tried: those two passes took 0.27 and 0.22 ms with and without it, and it was left out.

The guides of the frame before are kept.  The filters of the occlusion and the bounce light take the frame before only where the distance in front of the
eye it shows at the reprojected point is within 3% (and 5 cm) of the distance the pixel's own surface was (`test_ray_filter_history.py`), which stops the
trails the light of a surface leaves where it uncovers another (the review's V-11).  A frame drawn while the ray scene is incomplete traces nothing and
applies the history of the frames before in place of the image-based light and a restart of the filter (V-12).

### Helper lanes of the lit pass

A debug variant of the lit pass (`IsHelperLane` and the quad reads) wrote, for each pixel it shaded, how many lanes of its 2 x 2 quad were
live.  Over four views of the hero path 5.24 million pixels were shaded in 2.18 million quads, 8.38 million lanes: 37.5% of the lanes were helpers
(33.7 to 39.4% a view; 30% of the quads had one live lane, 31% two, 7% three, 32% four).  The lit pass takes 6.0 ms, and its cost follows the quads.
A visibility buffer that shaded each pixel once would take away at most 2.3 ms, and costs an id pass, a full-screen shading pass that rebuilds the
attributes of the triangle and its derivatives for every material and every pipeline the pass has (the 20 or so lit variants, skinning, instancing,
wind, weather), and a second pass over every consumer of the lit pass's outputs.  What is gained is under what the extra passes and the loss of the
early depth rejection cost, and the change is the largest in the renderer: it is not made.  What shrinks the quads is fewer, larger triangles at
a distance, which the levels of detail do (`docs/lod.rst`).

### Measured and left as it was

The figures are the hero path (GI off) or the garden's walk (GI on), the pass in question taking this many ms before and after; the clock is that of the pair.

| change | pass | before | after | the picture |
|---|---|---|---|---|
| lights of a reflection's hit left out | reflection trace | 3.48 | 2.62 | not a change to keep: the hits' lights are the light of the reflection |
| the walk over every light of a hit cut by each light's reach | reflection trace | 3.48 | 3.38 | none; 0.1 ms, left out |
| no shading of a reflection's hit | reflection trace | 3.87 | 2.30 | the traversal and the hit's vertices are 2.3 ms of it, the shading 1.6 |
| reflections traced at half the pixels a frame (checkerboard) | reflection trace | 3.87 | 2.90 | the filter takes half the rays: 1.0 ms, grain on rough surfaces; not made |
| no shadow ray from a bounce ray's hit | bounce trace | 6.73 | 4.37 | the picture without the hits' shadows is not the picture; the rays that find whether the sun reaches a hit are a third of the bounce trace (2 pairs: -2.1 and -2.4 ms) |
| the irradiance cache updated at half its texels a frame | cache | 1.21 | 0.84 | the light follows a change at half the rate; not made |
| `RAY_FLAG_FORCE_OPAQUE` on the bounce, occlusion and sampled-shadow rays, which meet only thinned copies | bounce trace | 9.00 | 8.76 | none; 0.2 ms is within the noise of the run; not made |
| the hero's reflection resolve and the occlusion's with the guides | resolves | 1.8 | 0.65 | the same picture to the filters' tolerance (see above) |
| a quarter of the shadow mask's tiles traced a frame | shadow mask | 4.25 | 2.33 | what the most a reuse of the sun's mask over frames can save; the canopy's leaves move every frame, and a mask is stale where they do |


### The shadow mask with the copies of the masked meshes (`OPENGLCONTEXT_RAY_ALPHA=coarse`)

The garden's shadow mask (the sun's rays through the canopy, 1920 by 1080, each ray offered up to 6 leaf cards) takes 4.0 and 5.0 ms in two pairs of
runs and 1.5 and 2.1 ms where its rays meet the thinned copies of the masked meshes, which are whole opaque cards and are not offered one at a time:
-2.5 and -2.9 ms of the walk's 24 to 28.  The picture is the shadow of the whole card in place of the shadow of its leaf, and a settled still of the
walk (`garden_walk` at 6 s, 500 frames) differs from the exact one by a mean of 8.8 levels, 14% of the pixels by more than 8, against 0.17 levels and 0.3% for two
exact stills (mean level 94.9 and 94.4).  The mode is a rung of the ladder and not the default.

A reuse of the mask over frames (a quarter of the mask's 8 by 8 tiles traced each frame, the rest left lit) takes the pass from 4.25 to 2.33 ms at
most, and the canopy that costs most is the part that moves every frame: a shadow of a leaf is stale where the leaf has moved, and the
tiles under the canopy are the ones whose rays cost most.  Not made.

### Water

A light that gives the water's pixel less than 1/512 of a unit (in place of 1e-4) is left out of the sheet's walk over its tile's list, which is where
its shadow rays are traced from.  The quay's water pass took 14.5 ms with it and 15.8 without (scaled to one clock): no ray is saved by it, since the lights
in the tile that give 1e-4 give more than 1/512.  The pass is 17 ms of the quay's 40 and 5.4 ms of the underpass's 32.  It walks the tile's whole list with
the sheet's lobe and the light's term for each, a ray for each light that has a ray of its own or is sampled, and one reflection ray whose hit is
shaded with the lights of the hit.  A choice of the lights as the lit pass makes it (the strongest few and a chosen few, traced) was tried on `vk-water` and saved no time: the walk is 1.8 ms of the pass and
its rays 1.45 ("The water pass" below).

## The passes after this branch

The hero path, GI off (ms, one pair of runs each, the second scaled to the clock of the first by the passes this branch did not change; the figures
of two other pairs of the same path are within 0.2 ms):

| pass | before | after |
|---|---|---|
| lit pass | 7.2 | 7.5 |
| reflections' trace | 4.4 | 4.3 |
| sampled shadows (trace, filter) | 3.1 | 2.9 |
| temporal resolve | 1.2 | 1.2 |
| light selection | 1.2 | 1.2 |
| reflections' filter | 1.2 | 0.5 |
| occlusion's filter | 0.9 | 0.2 |
| occlusion's trace | 0.9 | 0.8 |
| fog | 1.4 | 1.3 |
| shadow mask | 0.5 | 0.5 |
| guides | 0 | 0.05 |
| every pass | 26.2 | 24.8 |

The same pair on each of the other paths (the pass times of the changed filters, and every pass):

| path | reflection filter | occlusion filter | bounce light resolve | guides | every pass |
|---|---|---|---|---|---|
| hero, GI on | 1.18 to 0.51 | 0.85 to 0.19 | 0.23 to 0.26 | 0.03 to 0.05 | 30.2 to 28.8 |
| garden's walk | 0.76 to 0.38 | 0.96 to 0.24 | 0.29 to 0.33 | 0.05 to 0.06 | 29.7 to 28.6 |
| bridge, quay | 0.57 to 0.28 | 1.36 to 0.28 | 0.28 to 0.37 | 0.05 to 0.06 | 42.1 to 40.8 |
| bridge, underpass | 0.82 to 0.43 | 1.31 to 0.42 | 0.30 to 0.40 | 0.06 to 0.09 | 32.2 to 31.6 (the clocks of the two runs differ by 44%) |

A run's frame is 1.1 to 1.4 ms shorter on every path but the underpass, whose pair ran at clocks 44% apart.  The runs were made at a load of 6 to 17
on the machine, which moves each pass by 5 to 25% and the sum of a run by as much; the pairs are read by the passes that changed.

### What is left for 16.6 ms

The hero path with the global illumination off is 21 to 25 ms of GPU time on this machine at the loads it was measured at, the garden's walk 25 to 29, the quay 40.
The passes by size, hero: the lit pass 6 to 7, the reflections' trace 3.6 to 4.4, the sampled shadows 2.5 to 3, then a dozen passes of 0.5 to 1.2 ms.  Garden: the bounce
trace 6 to 7, the shadow mask 4 to 5.6, the reflections' trace 3 to 4, the cache 1.2 to 1.7.  Quay: the water 15 to 17.

- What the passes of this branch take from the sum is 1.2 ms in each.  16.6 ms is 4 to 8 ms from there in the hero and 9 to 12 in the garden.
- Exact: the ray passes' remaining cost is traversal and shading of hits.  A hit's shadow ray is a third of the bounce trace (2.1 to 2.4 ms in the garden) and a
  hit's lights 0.9 of the reflections' trace's 3.5: those want a cache the hits read in place of tracing (a shadow map of the sun for the hits' sun visibility, which the engine
  makes for cascades and no longer draws where shadows are traced), which is the largest exact item left in the garden, about 2 ms.
- Rungs of a ladder, each with its picture: `OPENGLCONTEXT_RAY_ALPHA=coarse` (-2.5 ms in the garden, a mean of 8.8 levels), reflections traced at half the pixels a frame
  (-1.0 ms in the hero), the irradiance cache updated at half its texels (-0.4 ms), `OWN_RAYS` of 4 (-1.2 ms) and the lights shaded in the lit pass.
- The water pass of the bridge paths is 4 to 17 ms, and its time is the reflection ray ("The water pass" below).
- The lit pass's helper lanes (37.5%) are 2.3 ms at most, and shrink with the levels of detail, not with a change to the pass.

## The water pass (branch vk-water)

Measured on the Radeon 8060S with `scripts/gpu_pass_profile.py` at 3840 by 2160 drawn from 1920 by 1080, on the bridge's quay and underpass paths, the machine
at a load of 5 to 12 from the other work on it.  A pair of trees is alternated in one hold of the benchmark lock, three rounds each, and the clock of the card
differs by 5% between two rounds, so a figure is the median of the rounds and a change smaller than 0.5 ms is not claimed.  The water pass is one pass of
1920 by 1080 (`webgpuwater.run`); the quay's frame is 32 to 34 ms of GPU time and the underpass's 25 to 28.

Where the time goes on the quay: each part left out of the shader in turn, the change in the pass and the pass of the run it is compared with (the clock scaled by the
passes that did not change; the sessions differ by their clocks, so each row is read against its own).

| left out | change, ms | the pass before it |
|---|---|---|
| the reflection ray, the shading of its hit and the frame before's colour | -12.2 | 13.3 |
| the shading of the hit (material, environment, lights, shadow rays), the ray still traced | -4.5 | 13.3 |
| the ripple's slope in the reflected direction (the ray follows the swell's normal) | -5.6 | 15.1 |
| the alpha test of the masked meshes' candidates (`RAY_FLAG_FORCE_OPAQUE`) | -3.6 | 15.1 |
| the reflection ray's length cut from 10 km to 60 m | -2.5 | 15.1 |
| the caustics | -1.6 | 13.3 |
| the sun's shadow ray of the caustics | -2.0 | 18.0 |
| the walk over the tile's lights, their rays 1.45 of it | -1.8 | 13.3 |
| the shadow rays of the lights of the hit | -1.7 | 13.3 |
| the maps of the hit's material | -0.9 | 13.3 |
| the films (foam, litter, oil, scum) | -0.8 | 13.3 |
| the weights of all 454 lights of a hit (a 57th of them kept) | -0.1 | 13.3 |
| 3 of every 4 reflection rays (the other pixels read the environment) | -8.1 | 16.7 |

The pass runs 360,000 fragment shader invocations a frame.  Of the pixels that show the water's reflection on the quay, 52% meet nothing and read the environment, 29% meet
something the frame before showed and read it, and 18% meet something that is shaded; on the underpass 54% of them are shaded.  The reflection is one ray a pixel and its traversal is the cost, which the
ripple's divergence makes so: a ray along the smooth swell's normal takes 5.6 ms less.  The walk over the lights is 1.8 ms.

What changed:

- Not made: the sheet's lights chosen as the lit pass's are (the 4 strongest and 4 chosen among the rest past `sampleLightsFrom` lights in a tile).  The walk over the tile's
  lights is 1.8 ms of the quay's 13.3 and their rays 1.45 of that, and the choice took the pass from 12.3 and 12.5 to 12.4 and 12.6 (the old shader and the choice, alternated), which is no time
  saved.  Stills with the time frozen (240 frames, TAA on) differ over the water's pixels from two stills of the tree before, which differ from each other by a mean of 0.38 levels
  and 0.01% of the pixels over 8, by a mean of 2.3 to 3.6 and 5.7 to 14.8% of them: the choice is noise that buys nothing.
- The caustics read the sun's shadow on the bed from the frame's shadow mask (`SHEET_FLAGS` bit 0) in place of a ray from each pixel.
- With `OPENGLCONTEXT_RAY_ALPHA=coarse` the sheet's rays meet the opaque copies of the masked meshes (bit 1).
- `waterReflectionShare` 4 (`OPENGLCONTEXT_WATER_REFLECTION_SHARE=4`, bit 2) traces one reflection ray for each 2 by 2 pixels (`shared_reflection`).  Of the quad's pixels the one
  the frame's number names traces (the next that is covered where it is not), and the others take its reflection with a quad read, so that the four rays of a quad are traced over four frames.  Pixels that are discarded wait for the exchange only where rays are shared; the lane of a quad that is discarded stays alive for the
  others and would run the rest of the shader.
- The three are constants of the sheet's pipeline.  As flags of a block read at run time they cost 0.6, 0.8 and 2.4 ms on the quay (11.4 and 11.7 without them, with the mask 12.0
  and 12.2, with the coarse flag 12.2 and 12.5, with the branch structure the shared rays need 13.6 and 14.5), since the pipeline then holds the code of what it does not ask for.
- The vertex stage is a module of its own (`water_vertex.slang`, `render.slang.stage_modules`): the fragment stage uses the operations of a quad, which a device may not have in its
  vertex stage (the validation layer says so of lavapipe).

The water pass in ms, the median of three alternated rounds each, with the frame's GPU time, every pass, in brackets (the final tree, at a load of 8 to 12):

| path | tree before | this tree | `waterReflectionShare` 4 |
|---|---|---|---|
| quay | 12.4 (32.0) | 12.5 (32.4) | 8.6 (28.0) |
| underpass | 4.0 (24.7) | 3.6 (24.7) | 3.0 (23.9) |
| garden's walk (a pond) | 0.18 (23.7) | 0.13 (23.7) | 0.13 (23.2) |

The hero path has no water.  The clock of the card was 7% faster for these rounds than for the first measurements above (13.4 ms and 34.0 on the quay for the tree before in an
earlier set of rounds, 9.7 and 30.3 for the shared rays), and the figures of a row are read against its own tree before.  The default tree takes what the tree before does on the quay and
0.4 ms less on the underpass, where the caustics read the shadow mask; the shared rays take the quay's pass to 69% and the underpass's to 75%.  The pass takes 69% and not a quarter of its time, as the 8.1 ms for a quarter of
the rays says too; probably a wave of 64 lanes with one lane in four tracing takes about as long as a wave with all of them.

Stills of the settled paths (the time frozen with `OPENGLCONTEXT_AUTO_EXIT_FRAMES` and `OPENGLCONTEXT_CAPTURE_FPS`, 1920 by 1080 drawn from 960 by 540, TAA on, 600 frames on the quay and
240 on the underpass), the difference over the pixels the water covers (852,524 of the quay's, 41% of its picture, and 135,092 of the underpass's), as the mean of the absolute
difference in levels of 255 and the share of the pixels with a channel over 8 levels:

| compared | quay | underpass |
|---|---|---|
| the tree before, two stills (the noise floor) | 0.06, 0.00% | 0.07, 0.00% |
| this tree against the tree before | 0.02 to 0.06, 0.00% | 0.10 to 0.15, 0.00 to 0.01% |
| `waterReflectionShare` 4 against the tree before | 1.8, 8.8% | 2.2 to 2.3, 12.1% |
| `waterReflectionShare` 4, two stills | 0.04, 0.00% | 0.26, 0.01% |

The mean level of the water's pixels is 65.0 for the tree before and 64.8 with the shared rays on the quay, and 41.3 and 41.2 to 41.4 on the underpass.  The worst 160 by 160 window
of the quay (row 760, column 1040, a reflected facade and steps) has a mean difference of 12.9 levels: at 100% the reflection is made of 2 by 2 blocks of the quad's one ray where the tree
before has a ray for each pixel, which a settled still shows although the traced pixel rotates over four frames.

Left, with the cost of each:

- A reflection pass at 960 by 540 that fills its waves with traced pixels, read by the water pass with a filter that weighs the texels the sheet covers: 3 of every 4 rays left out
  took 8.1 ms of 16.7 with waves of one lane in four tracing, so four full waves in place of one should take at least that, a day's work and a second target.
- The ripple's divergence is 5.6 ms: the reflected direction follows the ripple of every pixel.  A direction taken from the ripple at half its detail changes the picture.
- The alpha test of the leaves the reflection ray meets is 3.6 ms on the quay; with `coarse` the sheet meets the copies.  `thinned` gives smooth reflections the meshes, and the water is smooth.
- The reflection ray's length: 60 m takes 2.5 ms and puts the environment in place of what lies past it.
- The 16.6 ms of the goal are not reachable by the water alone: the quay's 32 ms are 12.4 of the water pass and 19.6 of the others.

## The shadow maps

With the shadows traced the maps hold the shapes rays do not meet (posed figures, and shapes with `visibleToRays` false that no `RayProxy` casts for).  Their passes take 0.30 to 0.36 ms of the hero's frame
before `vk-shadows` (10.3 passes of 1024 by 1024) and 0.11 ms after (1.7), and 0.15 to 0.22 ms of the garden's and the bridge's (three cascades of 2048 by 2048, drawn every frame, unchanged), so the maps are
not where the GPU's frame goes; the CPU's cost of planning and recording them was 7 to 11 ms in the hero and is 5 to 7 (`rust-engine.md`, "Shadow maps of a traced frame").


## Waves, tile depths and the prepass's fragments (branch vk-gpu4)

Measured on the Radeon 8060S with `scripts/gpu_pass_profile.py` at 3840 by 2160 drawn from 1920 by 1080 with every ray option on.  The trees of a pair are
alternated over three rounds, the benchmark lock held for each run alone, and other agents' runs held it for up to 45 minutes at a time with the machine at a
load of 8 to 20; a run's passes moved by 10 to 25% with the clock of the card.  A changed pass is read after scaling the run's other passes to the clock of
the run it is paired with (the passes the change does not touch, summed), and a figure is the median of the rounds.  The tree before each change is the
branch's commit before it (`b87bafbe` for the ones measured beside each other).

### What changed

| change | path | passes it changes | before | after | the picture |
|---|---|---|---|---|---|
| bounce light's checkerboard drawn compact (`c6fa388a`) | garden | bounce trace, compact and expand | 6.98 | 5.56 (-1.41; rounds -1.57, -1.32, -1.54) | none: the samples are the same, texel for texel |
| the fog's slices dispatched in turn (`ad1c5f58`) | garden | fog inject and integrate | 1.54 | 1.23 (-0.30; rounds -0.30, -0.41, -0.28) | none: each cell's arithmetic is the same |
| a traced hit built only where it is shaded (`b87bafbe`) | quay | water, reflections' trace | 14.97 | 15.04 (+0.07; rounds -0.41, +0.07, +0.02) | none; no time measured |
| | garden | reflections' trace | 3.30 | 3.27 (-0.03; rounds +0.07, -0.29, -0.03) | |
| no fragment stage for draws that cannot discard (`94b7434d`) | garden | prepass, motion | 1.11 | 0.99 (-0.12; rounds +0.16 at a clock 49% apart, -0.12, -0.09) | none: the depth is the vertex stage's either way |
| a mask of eight lights (`e793f3aa`, then `rayTracedMaskLights` 8, `b8ddff2f`) | hero | lit pass, shadow mask | 6.91 | 6.58 (-0.33; rounds -0.33, -0.51, -0.39) | past the noise: an option, not the default |
| lights behind a tile's farthest surface left out of its list (`79bcb3bd`) | hero | light select, tile lists, blended, water, rain | 1.68 | 1.72 (+0.04; rounds -0.05, +0.04, -0.06) | within the noise |
| | quay | the same | 13.03 | 12.90 (-0.13; rounds -0.13, -0.17, -0.18) | within the noise |
| `rayTracedReflectionShare` 2 (`81666c42`), against 1 | hero | reflections' trace and filter | 4.03 | 2.54 (-1.49; rounds -1.63, -1.40, -1.50) | past the noise: an option |
| | garden | the same | 3.64 | 2.29 (-1.35; rounds -1.35, -1.35, -1.38) | |
| the bounce light's pyramid at its first level (`bd9d59a2`) | hero GI | depth pyramid | 0.07 | 0.03 | none; 8 passes, about 0.36 ms of CPU, fewer |

- The bounce light's checkerboard drew the half-size target with half its pixels tracing, so half the lanes of each wave waited while the others traced.
  `compact_trace_fragment` draws the traced pixels of a row side by side into a target half as wide, and `expand_fragment` puts them in their places and gives
  the pixels between them the cache's light where they are far (`WebGPURayGI.COMPACT`).  The samples are the one draw's, texel for texel
  (`tests/unit/backends/vulkan/test_vulkan_ray_gi_checkerboard.py`).  The bounce light also builds the first level of the depth pyramid alone: it reads the frame before's
  first level and nothing of this frame's above it, and the other eight reduce passes were recorded for nothing (0.36 ms of CPU, 0.05 ms of GPU).
- The fog's inject pass dispatched the 8 by 8 columns of a slice as its first two axes and the slices as the third, so the 64 cells of a column ran far
  apart and each read its column's 16 depths and traced its rays cold.  The slices are now the first axis.
- A traced hit's record and vertices are read after `drawn_before`, which needs the hit's position alone (`trace_hit` answers a `Committed`).
- The prepass ran the lit fragment stage, to discard where the lit pass does, for every draw that was not a run of the static store, and the motion pass
  shaded every draw before writing its shift.  A draw says whether it may discard (`Draw.discards`: an alpha-masked material, an unfilled fill, a clip plane),
  and one that cannot takes the vertex stage alone into the prepass and `fragment_motion_shift` into the motion pass (the review's V-69 for those draws).
- The shadow mask held the first four lights with a ray of their own and the lit pass traced the next four, ahead of its material's arithmetic.  The mask
  writes a second texture for lights five to eight (`MASKED_LIGHTS` 8), and a lit pipeline that reads the mask holds no ray query; a frame given more lights
  of their own (`OWN_RAYS` past 8, which only a test does) has pipelines that trace the rest (`PAST_MASK`).
- The view that draws a prepass is binned after it, with the largest depth of each tile, and a light whose sphere of reach is wholly behind it is left out of
  the tile's list (`tile_depths`, `bin_lights_behind`).  The length word keeps the count the rectangle alone lists in its high 16 bits, which the choice of
  whether a pixel's lights are selected reads, so the choice is the one the rectangle's list made.
- `rayTracedReflectionShare` 2 (`OPENGLCONTEXT_RAY_REFLECTION_SHARE`) traces half the reflections' pixels a frame in a checkerboard drawn as the bounce light's
  is, and the filter fills the others from the pixels about them and the frames before.  It is a rung of the ladder and not the default.

The picture: settled stills (`--at`, 1920 by 1080 from 960 by 540, the clock fixed at 60 frames a second, 500 frames), the mean absolute difference in levels of
255 and the share of pixels with a channel more than 8 levels apart:

| compared | hero at 6 s | hero at 2 s | quay at 6 s | garden at 6 s |
|---|---|---|---|---|
| two stills of the tree before (the floor) | 0.021, 0.07% | 0.025, 0.08% | 0.062, 0.09% | 0.72, 1.6% (the garden's moving leaves) |
| tile lists with the depth | 0.020, 0.07% | 0.023, 0.07% | 0.059, 0.09% | |
| a mask of eight lights | 0.27, 1.3%, mean level +0.24 | 0.32, 1.6%, +0.30 | | |
| `rayTracedReflectionShare` 2 | 0.24, 0.39% | | | 1.12, 2.0%, -0.23 |

The mask of eight finds a surface from the depth and its normal from the depth about it, where the lit surface's own ray starts from its interpolated
position along its vertex normal, so lights five to eight shadow it a little differently: past the floor, so `rayTracedMaskLights` stays 4 and 8 is a rung.
The other exact changes were not given stills: their arithmetic is unchanged (the bounce light's texel for texel by test).

### The passes before and after

The base (`83cf0bca`) against the branch's commit `bd9d59a2`, every path, ms of GPU time a frame, the median of three alternated rounds (the clocks of the two
trees' runs are not scaled here).

hero:

| pass | base | branch |
|---|---|---|
| lit pass | 5.84 | 5.22 |
| prepass | 0.44 | 0.44 |
| reflections trace | 3.67 | 3.59 |
| shadow mask | 0.51 | 0.75 |
| sampled shadows | 2.79 | 2.83 |
| occlusion trace | 0.74 | 0.74 |
| light select | 0.94 | 0.93 |
| tile lists | 0.04 | 0.06 |
| fog | 1.16 | 0.95 |
| motion | 0.18 | 0.19 |
| temporal resolve | 1.15 | 1.16 |
| filters | 0.64 | 0.65 |
| applies | 0.52 | 0.51 |
| blended | 0.48 | 0.48 |
| every pass | 20.33 | 19.70 |
| frame, GPU median | 20.45 | 19.75 |

hero_gi:

| pass | base | branch |
|---|---|---|
| lit pass | 5.67 | 5.11 |
| prepass | 0.43 | 0.42 |
| reflections trace | 3.96 | 3.93 |
| bounce trace | 2.53 | 1.92 |
| irradiance cache | 1.06 | 1.08 |
| shadow mask | 0.48 | 0.76 |
| sampled shadows | 2.97 | 3.01 |
| occlusion trace | 0.78 | 0.79 |
| light select | 0.93 | 0.93 |
| tile lists | 0.04 | 0.06 |
| fog | 1.14 | 0.95 |
| motion | 0.17 | 0.16 |
| temporal resolve | 1.14 | 1.14 |
| filters | 0.84 | 0.84 |
| applies | 0.70 | 0.70 |
| blended | 0.42 | 0.43 |
| every pass | 24.60 | 23.56 |
| frame, GPU median | 24.67 | 23.64 |

garden:

| pass | base | branch |
|---|---|---|
| lit pass | 1.50 | 1.40 |
| prepass | 0.69 | 0.68 |
| reflections trace | 3.37 | 3.35 |
| bounce trace | 5.71 | 4.19 |
| irradiance cache | 1.38 | 1.44 |
| shadow mask | 4.51 | 4.45 |
| occlusion trace | 0.69 | 0.70 |
| water | 0.20 | 0.20 |
| fog | 1.48 | 1.27 |
| motion | 0.39 | 0.32 |
| temporal resolve | 1.15 | 1.15 |
| filters | 0.80 | 0.82 |
| applies | 0.88 | 0.88 |
| every pass | 23.96 | 22.05 |
| frame, GPU median | 23.59 | 21.89 |

underpass:

| pass | base | branch |
|---|---|---|
| lit pass | 1.67 | 1.65 |
| prepass | 0.69 | 0.69 |
| reflections trace | 3.07 | 3.05 |
| bounce trace | 5.69 | 4.12 |
| irradiance cache | 1.07 | 1.10 |
| shadow mask | 3.01 | 3.06 |
| occlusion trace | 0.68 | 0.71 |
| water | 3.63 | 3.64 |
| fog | 1.11 | 0.99 |
| motion | 0.16 | 0.17 |
| temporal resolve | 1.15 | 1.16 |
| filters | 0.84 | 0.86 |
| applies | 0.95 | 0.95 |
| blended | 0.09 | 0.09 |
| every pass | 25.14 | 23.54 |
| frame, GPU median | 26.07 | 24.55 |

quay:

| pass | base | branch |
|---|---|---|
| lit pass | 1.67 | 1.63 |
| prepass | 0.66 | 0.66 |
| reflections trace | 2.24 | 2.26 |
| bounce trace | 5.31 | 3.86 |
| irradiance cache | 1.02 | 1.03 |
| shadow mask | 2.95 | 2.85 |
| occlusion trace | 0.68 | 0.68 |
| water | 12.80 | 12.76 |
| fog | 1.08 | 0.86 |
| motion | 0.18 | 0.16 |
| temporal resolve | 1.16 | 1.17 |
| filters | 0.77 | 0.79 |
| applies | 0.95 | 0.96 |
| blended | 0.10 | 0.10 |
| every pass | 32.94 | 31.03 |
| frame, GPU median | 33.49 | 31.81 |

The branch's commit measured has the mask of eight on by default (`e793f3aa`); with `rayTracedMaskLights` 4, the default from `b8ddff2f`, the hero's lit
pass and mask are those of the base (the pair above: 0.33 ms more than the table's branch column).

### Tried and left out

- The irradiance cache's atlas with a face's probes side by side (`face * cells + x` in place of `x * 6 + face`), so that a wave's rays share a direction:
  the cache pass took 0.17 ms less in one round and the trace no less; left out, since the atlas's layout is what the guide's pictures of the cache show.
- The water's reflection ray traced ahead of the rest of its shading, so that what the rest works out is not held while the ray is traced: the water's
  fragment stage is 11.7 thousand instructions in 144 vector registers, 10 waves a SIMD, with the ray first and without (RADV's statistics).
- Waves of 32 lanes for the ray passes: RADV lets a pipeline choose the wave size of a compute, task or mesh stage and not of a fragment stage
  (`requiredSubgroupSizeStages` 0xe0); `RADV_PERFTEST=pswave32` sets it for every fragment stage of the process.  An NVIDIA card's waves are 32 lanes.

### Found and not changed

- The screen-space corrections (the reflections', the bounce light's and the occlusion's applies) run after the water and read the G-buffer of the opaque
  surfaces under it, so a pixel of the water is corrected as the bed or the quay under it would be: the bed's occlusion darkens the water and the bed's
  bounce light is added to it, and their traces run for those pixels.  On the quay 41% of the picture is water.  Drawing the water after the corrections
  would correct the bed the water shows and leave the water alone; it changes the picture, and is left for the water's own work.
  Branch `vk-water2` makes the water's pixels a surface the corrections skip (below).

### What is left for 16.6 ms

- Across the paths the branch's commit takes 0.7 ms (hero) to 1.7 ms (garden, quay) of GPU time from a frame, 1.0 ms with the bounce light on the hero, and
  0.33 ms less on the hero with the mask of four that is the default; most of it
  is the bounce light's trace (1.4 to 1.6 ms of 5.3 to 5.7 where it is on) and the fog (0.1 to 0.2 ms).  The frame is 19.7 ms (hero), 23.6 (hero with GI),
  21.9 (garden), 24.6 (underpass) and 31.8 (quay) on this machine at the loads measured.
- The rungs measured here: `rayTracedReflectionShare` 2 (-1.35 to -1.5 ms) and `rayTracedMaskLights` 8 (-0.33 ms on the hero), with
  `OPENGLCONTEXT_RAY_ALPHA=coarse` and `waterReflectionShare` 4 from before.  Together on the hero they reach about 18 ms.
- What is left is traversal: the bounce trace (3.9 to 4.2 ms), the shadow mask through the garden's canopy (4.5 ms), the reflections' trace (2.3 to 3.9),
  the sampled shadows (2.8 to 3.0), the quay's water (12.8).  The exact levers left need a structure: the water's reflection traced in a pass of its own
  over the water's pixels, a cache of the sun's visibility for the hits, fewer and larger bottom levels, and the water drawn after the screen-space
  corrections, which also takes their traces off the water's pixels.

## The water pass, second round (branch vk-water2)

Measured as the rounds before: `scripts/gpu_pass_profile.py` at 3840 by 2160 drawn from 1920 by 1080, the ray options on, the trees and settings of a set
alternated within one hold of the benchmark lock per round, three rounds, the median of the rounds.  The tree before is `vk-combined` at 0db13c37
(`vk-cpu6` and `vk-gpu4` merged); the tree after is the branch with it merged.  A third round on the quay and the underpass had another process's work
on the card partway through (frames of 52 to 82 ms in some of its runs); the medians stand on the first two rounds there.

Stills are the settled picture of the quay (600 frames) and the underpass (240) at 6 s with the time frozen, 1920 by 1080 drawn from 960 by 540, TAA on.
A difference is the mean absolute difference in levels of 255 and the share of pixels with a channel more than 8 apart, over the water's pixels (706,679
of the quay, 34%; 137,073 of the underpass, 6.6%) and over the rest, each mask eroded by 2 pixels.  Two stills of one tree differ over the water by 0.02
(quay) and 0.06 to 0.10 (underpass); off the water by 0.07 to 0.10 (quay) and 1.2 to 1.6 (underpass, whose crowd stands in different places in every still).

### The screen-space passes leave the water alone

The water writes surface class 0 into the G-buffer's surface attachment where it covers the bed (`water_gbuffer_fragment`, a second colour target of
the water pass), and the G-buffer is drawn before the water.  Every screen-space pass skips a pixel of class 0, so the bounce light, the occlusion and
the reflections trace nothing for the water's pixels and their applies leave its colour as the water made it.  This is the default: the corrections had
lit and darkened the water with the bed's values.

Passes in ms, before and after, median of three alternated rounds:

| pass | quay | underpass | garden |
|---|---|---|---|
| bounce light (trace, cache, expand) | 4.79 to 4.37 | 5.35 to 5.02 | 6.67 to 6.39 |
| reflections' trace | 2.12 to 1.81 | 3.07 to 2.94 | 3.87 to 3.71 |
| occlusion's trace | 0.65 to 0.65 | 0.69 to 0.68 | 0.78 to 0.76 |
| resolves (occlusion, reflections, bounce) | 0.74 to 0.66 | 0.83 to 0.78 | 0.86 to 0.86 |
| applies (occlusion, reflections, bounce) | 0.97 to 0.93 | 0.97 to 0.95 | 0.91 to 0.92 |
| water | 12.57 to 12.54 | 3.74 to 3.71 | 0.14 to 0.14 |
| shadow mask (not changed) | 2.83 to 2.83 | 3.06 to 3.14 | 5.06 to 5.04 |
| frame's GPU time, median of the frames, rounds 1 and 2 | 30.77, 31.19 to 30.54, 30.57 | 24.02, 24.56 to 24.11, 23.50 | 23.83, 24.18 to 23.96, 24.44 |

The quay's traces and resolves take 0.8 ms less.  The underpass's water is 6.6% of its picture, and the garden's pond a few thousand pixels: their
passes move by about as much as the shadow mask, which nothing here changes, and the garden does not regress.  The shadow mask is still traced for the
bed under the water, which the lit pass shades and the water refracts.

The picture: the quay's water has a mean level of 63.9 before and 68.6 after (4.69 levels apart, 39.6% of its pixels over 8), the underpass's 42.6 and
54.3 (11.8 levels, 62.9% over 8): the occlusion of the bed under the bridge had darkened the water most there.  Off the water the quay's picture
changes by 0.12 to 0.13 levels against its floor of 0.07 to 0.10, at the water's edge, where the filters of the corrections no longer take the water's
pixels as neighbours; the underpass's by 1.9 to 2.6 against its crowd's 1.2 to 1.6.

### Rungs of the water's reflection

Each is a definition field with its `OPENGLCONTEXT_*` default, off by default, since each changes the picture past the noise.

- `waterReflectionReach` (`OPENGLCONTEXT_WATER_REFLECTION_REACH`): the reflection ray's length in metres.  A ray stops there and reads the environment.
- `waterReflectionRipple` "shaded" (`OPENGLCONTEXT_WATER_REFLECTION_RIPPLE`, pipeline bit 3): the ray follows the swell's normal, which neighbouring
  pixels share.  A hit the frame before showed is read where the rippled ray would be at the hit's distance, and a miss reads the environment along the
  rippled direction.  A hit shaded where the ray meets it has the swell's distortion alone.
- `waterReflectionScale` 0.5 (`OPENGLCONTEXT_WATER_REFLECTION_SCALE`, pipeline bit 4): the reflection traced in a pass of its own at 960 by 540
  (`water_reflection_fragment`, `rgba16float`, alpha the distance to the hit, -1 for a miss, 0 where the sheet does not cover the texel), traced along the
  swell with the ripple's waves of 8 or more pixels, and read by the water pass where the pixel's own rippled ray lands in it (`half_reflection_at`, below).
  `waterReflectionShare` does not apply with it.

The water pass in ms (the half-size pass included where there is one) and the frame's GPU time, median of three alternated rounds:

| setting | quay water | quay frame | underpass water | underpass frame | garden water | garden frame |
|---|---|---|---|---|---|---|
| default | 12.54 | 30.57 | 3.71 | 24.11 | 0.14 | 23.99 |
| reach 60 m | 10.62 | 28.45 | 3.50 | 24.21 | | |
| ripple shaded | 7.75 | 25.62 | 2.30 | 22.52 | | |
| scale 0.5 | 5.23 | 23.38 | 2.14 | 22.46 | 0.19 | 23.97 |
| scale 0.5 and ripple shaded | 4.04 | 22.20 | | | | |
| `waterReflectionShare` 4, for comparison | 7.38 | 25.56 | 2.55 | 23.45 | | |

The half-size pass is a fixed 0.05 ms on the garden, whose pond is small.

The picture against the default, over the water's pixels:

| setting | quay | underpass |
|---|---|---|
| reach 60 m | 4.00, 8.9% over 8 | 9.07, 13.2% |
| ripple shaded | 3.27, 15.3% | 1.69, 11.2% |
| scale 0.5 | 2.46, 13.0% | 2.69, 15.3% |
| scale 0.5 and ripple shaded | 3.57, 17.9% | 3.11, 19.1% |
| `waterReflectionShare` 4 | 2.17, 10.6% | 2.28, 12.1% |

Off the water each is within the floor on the quay (0.05 to 0.10).  At each one's worst 160 by 160 window of the quay: the reach of 60 m puts the sky in
place of the facades across the water (34.9 levels); the shaded ripple reflects a facade the frame before did not show as a mirror would (20.3); the
half-size reflection is softer, with a pattern of single dots where the four texels' coverage differs, and the near water's ripple reads weaker (12.9).

### The half-size reflection, polished (2026-12-10, branch vk-water3)

Stills at 1920 by 1080 from 960 by 540 with the temporal upscale, against the default, over the water's exact pixels (a red-water still, eroded by 2).
Two runs of the default differ by 0.02 levels, 0.00% over 8.

Causes, each found by switching it off:

- The single dots in the near water: the half-size pass traced the ripple down to waves 2 to 4 of the 1920 by 1080 pixels long, one sample for each 2 by
  2 pixels, so those waves aliased, and the jitter of the temporal upscale turned the aliasing into a fixed lattice.  With the temporal resolve off at
  render scale 1 the half-size picture has no dots, only blur.  Turning off the coverage weights of the four texels changed nothing (0.04 levels).
- The lost near ripple: the near water's ripple is its waves 2 to 8 pixels long.  A full-rate pass with the ripple kept to waves wider than 2 pixels
  loses it entirely (7.55 levels against the default), and a texel 2 pixels wide cannot carry it.
- The softness and the dots of the far water: a texel is 4 of the output's pixels, so facades reflected at a glance blur.  The dots there remain with
  the clock stopped; reading the frame before at the hit point (n2) or with a tolerance of 4% of the distance (n5) did not remove them.

The fix (n6): the half-size pass traces along the swell with the ripple's waves of 8 or more pixels on it, and keeps the hit distance in alpha.  Each
pixel of the sheet takes the mean hit distance of its four covered texels, the point its own fully rippled ray reaches at that distance, and solves, from
the screen derivatives of the traced ray and of the sheet's point, for the shift (at most 48 pixels) that brings the traced reflection of that point
under it; it reads the four texels there.  A miss reads the environment along the pixel's own direction.

| variant | quay mean | over 8 | worst 160 window | detail ratio | breeze probe | choppy probe | stripes probe |
|---|---|---|---|---|---|---|---|
| old half size (d900a64b) | 5.61 | 29.9% | 13.3 | 0.62 | 1.36 | 0.52 | 4.15 |
| n1: rays with waves of 8 or more, read at the mirror-plane projection | 5.59 | 29.6% | 10.5 | 0.80 | 0.82 | 0.48 | 5.79 |
| n3: rays along the swell, projection read | 5.31 | 28.2% | 10.5 | 0.85 | 0.95 | 3.36 | 2.40 |
| n4: rays along the swell, derivative solve | 6.00 | 31.6% | 11.6 | 0.82 | 0.87 | 1.86 | 2.48 |
| n6: rays with waves of 8 or more, derivative solve (committed) | 6.14 | 34.4% | 11.7 | 0.77 | 0.84 | 0.48 | 4.49 |

The probes are lavapipe renders low over a striped wall and a panel (tests/unit/backends/vulkan/test_vulkan_ray_water.py), the half size against each pixel's own ray.
By band of the quay's water, far to near (rows 644 to 1078 in fifths), mean levels:

| variant | far | | middle | | near |
|---|---|---|---|---|---|
| old half size | 7.03 | 7.20 | 9.34 | 4.48 | 3.34 |
| n6 | 7.02 | 7.15 | 7.80 | 6.09 | 4.58 |

The middle water has its ripple and the facade's reflection back, without dots; the mean level difference does not reward that, since a sharp picture
slightly out of place differs more than a blurred one.  The near water loses the pale patches where the default's short waves turn rays to the sky past
what the half-size rays met; the far water is as soft as before.

Cost, median of three alternated rounds at 3840 by 2160 from render scale 0.5 (water pass, frame GPU):

| setting | quay | underpass | garden |
|---|---|---|---|
| default | 12.66, 30.77 | 3.69, 24.13 | 0.14, 22.02 |
| old half size | 5.17, 23.13 | 2.12, 22.66 | 0.19, 21.90 |
| n6 | 4.93, 23.08 | 2.04, 22.62 | 0.19, 21.80 |

The underpass: old half size 4.11 levels, 23.4% over 8, detail 0.61; n6 4.26, 25.7%, detail 0.69.

In motion (the quay's moving camera, frames 340 to 363, over the water eroded by 24 pixels), the mean change from one frame to the next and the flicker
(the mean of |f(t+1) - 2 f(t) + f(t-1)|): default 4.73 and 7.11; old half size 5.88 (1.24 times) and 9.29 (1.31 times); n6 4.70 (0.99 times) and
7.28 (1.02 times).  Each frame of n6 is 5.37 levels from the default's, the old half size's 5.05.

The default stays 1: the half-size picture is 4 to 6 levels from the default against a floor of 0.02.

### What is left

- The half-size reflection's soft far water and the near water's short-wave sky patches.  Untried: the far water read from the frame before through a
  filter as wide as the texel's footprint, and a shift that falls back to the pixel's own ray where the solve leaves the texels' reach.
- The temporal resolve reprojects the water's pixels with the bed's motion, and the fog is applied at the bed's depth (review V-27).
- A device loss (GPUVM fault, SQC data read, radv calling the context innocent) in one still of the quay with a reach of 60 m, at 01:38 UTC on
  2026-12-10, with an interactive viewer running on the card outside the benchmark lock.  The same still twice more, the three profile rounds of that
  setting and every other run here completed without one.
- The quay's frame is 22 to 31 ms here with these settings; an RTX 3060 Ti has not been measured.

## The ray passes in compute (branch vk-gpu5)

On the Radeon 8060S a ray query runs faster in a compute shader than in a fragment shader.  The full-screen passes that trace (the shadow mask, the sampled
shadows, the reflections, the occlusion, the bounce light, its links and its cache) are compute dispatches that write their targets as storage images
(`09656388`, `ComputeScreenPass`), and the water's reflection rays are drawn by the sheets into two textures, traced by a compute pass and read by the
sheet's draw (`ef17d7b5`).  The arithmetic of each is unchanged.

Measured at 3840 by 2160 drawn from 1920 by 1080 with every ray option, the base `09737642`.

### Frames

The walks (`BENCH_SETTLE=20`, 30 s), the mean of two alternated rounds, ms:

| walk | frame mean, before to after | CPU median | GPU median | p99 |
|---|---|---|---|---|
| hero | 23.5 to 22.9 | 18.0 to 17.8 | 21.6 to 19.8 | 29.9 to 29.5 |
| hero with GI | 27.3 to 24.4 | 18.9 to 18.6 | 25.8 to 23.0 | 33.1 to 31.1 |
| garden | 26.2 to 21.7 | 15.4 to 12.0 | 25.6 to 21.1 | 39.6 to 35.1 |
| underpass | 23.1 to 20.1 | 15.8 to 15.7 | 21.1 to 16.9 | 27.7 to 23.8 |
| quay | 30.7 to 21.0 | 16.6 to 16.1 | 28.4 to 18.9 | 35.8 to 25.1 |
| town | 14.8 to 13.8 | 10.9 to 10.5 | 9.7 to 8.5 | 38.4 to 36.0 |

The hero's frame follows its CPU time, so its GPU saving shows little in the mean.

### Passes

`scripts/gpu_pass_profile.py`, one run of each tree, alternated, ms of GPU time a frame:

| pass | hero | hero with GI | garden | underpass | quay |
|---|---|---|---|---|---|
| reflections' trace | 4.00 to 3.30 | 4.00 to 3.23 | 3.77 to 2.56 | 2.40 to 1.75 | 1.72 to 1.10 |
| sampled shadows | 2.62 to 1.87 | 2.59 to 1.83 | | | |
| shadow mask | 0.52 to 0.33 | 0.51 to 0.33 | 4.77 to 2.95 | 2.69 to 1.85 | 2.81 to 1.57 |
| occlusion's trace | 0.77 to 0.43 | 0.76 to 0.42 | 0.79 to 0.44 | 0.59 to 0.39 | 0.63 to 0.36 |
| bounce light's trace | | 2.19 to 1.81 | 4.66 to 3.68 | 3.91 to 3.27 | 3.49 to 2.79 |
| irradiance cache | | 1.14 to 0.85 | 1.47 to 1.05 | 1.11 to 0.90 | 1.11 to 0.79 |
| water | | | 0.26 to 0.30 | 3.31 to 1.83 | 12.03 to 4.67 |
| every pass | 21.25 to 19.20 | 24.89 to 22.04 | 23.58 to 18.86 | 21.35 to 17.40 | 29.08 to 18.58 |

The garden's pond is a few thousand pixels, and its water costs 0.04 ms more: the compute pass has a thread for every pixel of the frame, most of which
find no ray.  The water's three textures are 40 bytes for each pixel of the render size, 83 MB at 1920 by 1080.

### The picture

Stills at 1920 by 1080 from 960 by 540 with the engine's clock held, the 160th frame; the mean absolute difference in levels of 255 and the share of
pixels with a channel more than 8 apart:

| view | before against after | two stills of the tree before |
|---|---|---|
| hero | 0.023, 0.07% | 0.022, 0.06% |
| hero with GI | 0.028, 0.09% | 0.024, 0.08% |
| garden (ray passes alone) | 0.98, 2.0% | 0.88, 1.8% |
| underpass | 0.14, 0.30% | 1.7, 2.1% |
| quay | 0.048, 0.06% | 0.022, 0.03% |

What differs on the garden, the underpass and the quay is on the walking figures and the dog, which stand in different places from one run to the next,
and on the underpass the grass, which takes one of two states in a run.  The water's rungs, on the quay, before against after: `waterReflectionScale` 0.5
0.030, 0.04%; `waterReflectionRipple` shaded 0.032, 0.04%; `waterReflectionShare` 4 0.087, 0.19%, in single pixels of the reflections, since the pixels
that share a ray are those of a 2 by 2 square of the screen and no longer those of one triangle's quad.

### The water's rungs now

The water's passes and the frame's GPU time on the quay, one run each:

| setting | water | frame |
|---|---|---|
| default | 4.67 | 18.9 |
| `waterReflectionScale` 0.5 | 2.29 | 17.1 |
| `waterReflectionRipple` shaded | 2.87 | 17.3 |
| `waterReflectionShare` 4 | 3.15 | 18.0 |

The half-size reflection saves 1.8 ms of the frame here.  Its default stays 1.

### Tried and left out

- Waves of 32 lanes for the compute passes: the hero's shadow and reflection passes took 4.99 ms against 5.32, in a run whose unchanged passes were 3 to
  7% faster too.

### What is left for 14 ms

- The GPU time is 19.8 ms (hero), 23.0 (hero with GI), 21.1 (garden), 16.9 (underpass), 18.9 (quay) and 8.5 (town).
- Hero: the lit pass is 6.1 ms, the largest, then the reflections' trace 3.3, the sampled shadows 1.9, the temporal resolve 1.2 and the light selection 1.1.
  The lit pass still traces the lights 5 to 8 in its fragment stage; `rayTracedMaskLights` 8 moves them to the mask, from the depth, which changes the
  picture.  An exact version needs the position and the vertex normal ahead of the lit pass.
- Garden: the bounce light's trace 3.7 ms, the shadow mask through the canopy 3.0, the reflections 2.6, the fog and the temporal resolve 1.2 each.
- Quay: the water 4.7 ms, the bounce light 2.8, the mask 1.6, the lit pass 1.5.
- The water's rays toward the lights and the caustics' are still in the sheet's fragment stage.
- The rungs are the way to 14 ms from here: `rayTracedReflectionShare` 2, `rayTracedMaskLights` 8, `OPENGLCONTEXT_RAY_ALPHA=coarse` (their savings above
  were measured with the fragment passes), the water's, and a lower render scale.

## Lights five to eight in the shadow mask (branch vk-gpu6)

The shadow mask traces all eight lights that have a ray of their own, so the lit pass holds no ray query.  It starts the rays of the lights five to eight
off the vertex normal, which the depth prepass writes into an `RG16F` attachment in a frame with more than four such lights.  `rayTracedMaskLights`
is the number of lights the mask traces from the depth alone, 4 by default.

Radeon 8060S, hero path, 3840 by 2160 from 1080p with every ray option, the tree before (`e1898866`) and this one alternated, three rounds, medians in ms:

| pass | before | after |
|---|---|---|
| lit pass | 6.24 | 5.17 |
| shadow mask | 0.36 | 0.79 |
| depth prepass | 0.40 | 0.44 |
| every pass | 19.79 | 19.05 |

Settled stills of the hero view differ from the tree before by a mean of 0.034 levels with 0.09% of pixels over 8, and with the bounce light by 0.026 and
0.08%.  Two stills of the tree before differ by 0.026 and 0.08%, and by 0.027 and 0.08% with the bounce light.

On an RTX 3060 Ti the change is neutral: 27.70 ms of GPU time against 27.66 over three alternated runs of the hero path, the lit pass 11.20 against
11.45, the shadow mask 0.72 against 0.27, the depth prepass 0.29 against 0.45.  The lit pass's time there is the light loop's.

## The reflection hits' light grid (branch vk-gpu6)

On the RTX 3060 Ti the hero is the one showcase scene over the frame budget, and its emissive lights are why: without them the GPU takes 14.89 ms in
place of 27.67.  The hero has about 450 lights with them.  A traced reflection's hit weighed every one of them to choose the five it is shaded by, and
there the walk was nearly the whole of the trace's time:

| 3060 Ti, hero path, ms | every pass | reflections' trace |
|---|---|---|
| every light weighed | 27.60 | 6.39 |
| no lights at a hit | 21.84 | 0.45 |
| walk made, nothing shaded | 28.03 | 6.77 |
| light grid, a thread walking its own cell | 22.84 | 1.24 |

`light_grid.slang` makes a grid over the reach of the view's lights ahead of the trace (`passes/webgpulightgrid.py`): up to 4096 cells, each a bit
for every light that reaches it.  A hit weighs the lights of its cell, in the order of the light buffer.  A light left out of a cell weighs nothing
there, so the choice a hit makes is the one it made before.  The grid is made where the view has 64 lights or more.  It takes 0.09 ms on the 3060 Ti and 0.03 ms
on the Radeon.  A point of the hero near lights is reached by 103 of them on average, and its cell lists 130.

The grid's header is written when it changes, and its buffer has room for 4096 cells.  The quay view has one light, makes no grid and writes nothing.
A run on the 3060 Ti read quay's p99 at 23.7 ms against 14.1 in two rounds of three, with the GPU's median the same; on the Radeon the grid takes
0.017 ms of the host's time a frame on quay, with no dispatch, no allocation after load and no collection in the long frames.

The threads of a wave step through the union of their cells' lights, so that each light is read through an address they share.  Radeon 8060S, the
reflections' trace on the hero: 3.27 ms for every light, 3.40 with each thread walking its own cell, 2.80 with the wave's union.

## The lit pass's light loop (branch vk-gpu6)

A selecting pixel's loop does not walk its tile's list: it takes the lights with a ray of their own (8 on the hero) and the 12 its block's record
names.  `light_select` is what walks the tile lists, 147 lights a tile on average on the hero.

Parts of the loop switched off in turn on the RTX 3060 Ti, hero path, the lit pass's ms:

| the loop | lit pass |
|---|---|
| as it is | 11.44 |
| none | 1.21 |
| without the lights with a ray of their own | 10.87 |
| without shadow lookups | 8.57 |
| a light's read and its attenuation, no BRDF | 7.30 |
| rounds with no light read | 2.84 |
| as it is, helper lanes taking no round | 8.35 |

A helper lane takes no round (`IsHelperLane()` in `_lit_shade.slang`).  The device enables `shaderDemoteToHelperInvocation` for it.  The shader's
registers on the Radeon are the same with it, and the picture is unchanged.

Tried and left out, each of them a step of vector registers on the Radeon (96 to 108, 14 waves a SIMD in place of 16):

- Reading the shadow mask once for all of a pixel's lights, as two texels or packed into two words.  The lit pass took 5.71 ms against 5.28.
- A round for each light with a ray of its own, in place of 32 rounds that test a bit each.

With both changes the 3060 Ti's hero takes 20.16 ms of GPU time against 23.07, the lit pass 8.49 against 11.48; the frame is 21.09 ms mean and
22.80 at p99.  On the Radeon 8060S the helper lanes' change is within the noise: lit pass 5.48 to 5.43 ms, every pass 18.17 to 18.09, three
alternated rounds.

## Shadow map code in a frame with no map (branch vk-gpu6)

None of the showcase views has a shadow map: rays reach everything that casts.  The maps' lookups, PCF and cube reads, were compiled into the
light loop all the same.  A frame none of whose views reads a map now makes its lit pipelines with `SHADOW_MAPS=0`, which leaves them out
(`_lit_shadows.slang`).  A frame that has a map makes them as before; each of the two sets is compiled when it is first drawn.

Radeon 8060S, hero path, three alternated rounds:

| | with the code | without |
|---|---|---|
| lit pass, ms | 5.42 | 4.98 |
| vector registers of the main lit shader | 96 | 84 |
| waves a SIMD | 16 | 18 |
| its memory read instructions | 106 | 64 |
| its spilled scalar registers | 29 | 0 |

## Where the light selection's time goes

Radeon 8060S, hero path, `light_select` with parts of its scan switched off:

| left out | pass, ms |
|---|---|
| nothing | 1.10 |
| the loop over the tile's lights | 0.72 |
| all but each light's read and attenuation | 0.82 |
| the strength's specular lobe | 1.03 |
| keeping the strongest and picking among the rest | 0.87 |
| the picks among the rest | 0.97 |
| the sampled lights' choice | 0.98 |

A tile lists 146 lights on average and 47% of them reach a given block; 40% are out of reach of the box about a work group's blocks.  Culling
them for each group would save about 0.05 ms here, where reading a light and finding it out of reach is the cheap part of the scan.

## The resolve's kernel and the fog's phase function (branch vk-gpu6)

The temporal upscaler's gather weighs 16 samples by a Gaussian of their distance, which is the product of one along each axis: 4 weights for the
columns and 4 for the rows, in place of 32 calls of `exp` a pixel for 9.  The fog's Henyey-Greenstein phase is `x * sqrt(x)` in place of
`pow(x, 1.5)`.

Radeon 8060S, hero path: the resolve 1.21 to 1.06 ms, `fog_apply` 0.70 to 0.68.  Settled stills differ from the build before by 0.032 and 0.037
mean levels, and two stills of that build by 0.030.

`fog_apply`'s time is its halo lights: 0.70 ms with the hero's eight, 0.23 with none, each of them 8 samples along every pixel's ray.  Leaving out a
halo whose range ends short of the ray saves nothing, so the hero's reach its rays.

## A limit on the fog's halo lights (branch vk-gpu6)

`volumetricFogHaloLights` (`OPENGLCONTEXT_FOG_HALO_LIGHTS`, 8) limits the lights `fog_apply` integrates along each ray; the others scatter in the
grid.  Radeon 8060S, hero path, two rounds:

| halo lights | `fog_apply`, ms | settled still against 8: mean levels | pixels over 8 levels |
|---|---|---|---|
| 8 | 0.69 | | |
| 4 | 0.40 | 0.17 | 0.4% |
| 0 | 0.23 | 0.28 | 0.7% |

## Fewer selected lights shaded a pixel, tried and left out

Shading 9 or 6 of a record's 12 lights (6 strongest and 3 picks, or 4 and 2).  Radeon 8060S, hero path:

| shaded | lit pass, ms | `light_select`, ms | settled still against 12: mean levels | pixels over 8 levels |
|---|---|---|---|---|
| 12 | 4.73 | 1.06 | | |
| 9 | 4.60 | 0.99 | 0.84 | 3.8% |
| 6 | 4.68 | 0.95 | 1.77 | 7.6% |

The wet road shows grain: the specular light of the lights that leave the strongest is estimated from the picks.

## Choosing lights for half the blocks a frame (branch vk-gpu6)

`sampleLightsShare` 2 (`OPENGLCONTEXT_SAMPLE_LIGHTS_SHARE`, 1 by default) makes the selection records of one half of a checkerboard of 2 by 2
blocks each frame.  A block passed over keeps the record of the frame before.  Every block is made in a frame that changes the view's size or the
number of its lights (`webgpulightselect.Alternation`).

Radeon 8060S, hero path, two rounds, ms:

| share | `light_select` | lit pass | every pass |
|---|---|---|---|
| 1 | 1.06 | 4.81 | 17.60 |
| 2 | 0.58 | 4.63 | 16.73 |

Settled stills of the hero view, 1920 by 1080:

| | mean levels apart | pixels over 8 levels |
|---|---|---|
| share 1 twice | 0.023 | 0.07% |
| share 2 against share 1 | 0.77 | 2.9% |
| share 1 against every light shaded | 1.00 | 3.9% |
| share 2 against every light shaded | 1.03 | 4.0% |

Share 2 is as near the picture with every light shaded as share 1 is.  The two differ from each other in which lights the picks landed on, most
on the wet road and at thin edges.  Six frames of a moving camera differ by 0.90 to 1.04 mean levels between the shares, and by 0.01 between two
runs of share 1.

A record a frame old can be another surface's, and then the block's weight in `block_selection` is near zero.  Where all four neighbours weighed
that little, the pixel walked its tile's whole list and the lit pass took 5.39 ms.  With a share of 2 the lit pipelines are made with
`SHARED_SELECTION`, which adds 0.05 to each neighbour's bilinear weight; the lit pass takes 4.63.

## Deeper changes for the 14 ms target

The RTX 3060 Ti's hero takes 18.5 ms of GPU time: lit 6.9, `light_select` 2.2, resolve 1.6, reflections 1.37, fog 0.98.

| change | saving on the 3060 Ti, ms | the picture | state |
|---|---|---|---|
| `sampleLightsShare` 2 | about 1 (estimate; 0.87 on the Radeon) | as near the exact one as before; light choice a frame late | option |
| `rayTracedReflectionShare` 2 | 0.57 (measured) | 0.19 mean levels | option |
| `volumetricFogHaloLights` 4 | about 0.35 (estimate; 0.29 on the Radeon) | 0.17 mean levels, blockier halos | option |
| cull a work group's lights before `light_select` scans them | 0.3 to 0.6 (estimate) | the same | prototype, not measured |
| shade the lit pass at 2 by 1 (variable rate shading) | 2 to 2.5 (estimate) | softer texture detail | not started |
| render scale under 0.5 | about 2.5 at 0.45 (estimate) | softer; changes what the target is measured at | not started |
| shade 9 of the 12 selected lights | about 0.2 (estimate; 0.2 on the Radeon) | grain on the wet road, 0.84 mean levels | left out |

## Walks before and after the branch

Radeon 8060S, 3840 by 2160 from 1080p with the ray options on, 30 second walks, `e1898866` against `7e45d216` with no new option set.  Each is the
mean of two alternated runs, the underpass of four.  Frame mean / p99 / CPU median / GPU median, ms.

| path | before | after |
|---|---|---|
| hero | 21.10 / 26.55 / 15.70 / 19.98 | 20.45 / 26.78 / 15.87 / 17.87 |
| hero with GI | 24.07 / 29.33 / 16.48 / 22.84 | 22.20 / 28.04 / 16.60 / 21.01 |
| garden | 21.14 / 32.56 / 11.29 / 20.73 | 21.27 / 31.62 / 11.49 / 20.88 |
| underpass | 19.07 / 22.65 / 14.36 / 17.06 | 19.13 / 22.58 / 14.40 / 17.19 |
| quay | 20.70 / 24.05 / 14.73 / 19.09 | 20.44 / 23.99 / 14.81 / 18.80 |

The passes that changed, ms, from `scripts/gpu_pass_profile.py` on the same walks:

| path | lit pass | ray reflections | shadow mask | resolve | every pass |
|---|---|---|---|---|---|
| hero | 6.23 to 4.79 | 3.30 to 2.73 | 0.34 to 0.76 | 1.25 to 1.08 | 21.62 to 19.81 |
| hero with GI | 6.07 to 4.69 | 3.22 to 2.73 | 0.33 to 0.86 | 1.23 to 1.09 | 24.48 to 23.05 |
| garden | 1.38 to 1.30 | 2.63 to 2.66 | 3.00 to 3.01 | 1.20 to 1.07 | 19.68 to 19.51 |
| underpass | 1.51 to 1.47 | 1.71 to 1.69 | 1.71 to 1.72 | 1.18 to 1.05 | 17.63 to 17.46 |
| quay | 1.55 to 1.50 | 1.13 to 1.13 | 1.73 to 1.72 | 1.19 to 1.05 | 19.64 to 19.45 |

The options, one run each:

| setting | hero: mean / p99 / GPU | garden: mean / p99 / GPU |
|---|---|---|
| none | 20.32 / 26.65 / 17.93 | 21.10 / 35.98 / 20.63 |
| `OPENGLCONTEXT_SAMPLE_LIGHTS_SHARE=2` | 20.32 / 25.61 / 17.14 | 21.11 / 30.73 / 20.70 |
| `OPENGLCONTEXT_RAY_REFLECTION_SHARE=2` | 20.12 / 25.76 / 16.66 | 20.17 / 30.76 / 19.63 |
| `OPENGLCONTEXT_FOG_HALO_LIGHTS=4` | 20.19 / 26.26 / 18.14 | 21.00 / 31.15 / 20.56 |
| those three | 20.03 / 25.89 / 15.38 | 20.21 / 32.66 / 19.72 |
| `OPENGLCONTEXT_RAY_MASK_LIGHTS=8` | 20.52 / 26.07 / 18.34 | 21.33 / 33.16 / 20.91 |
| `OPENGLCONTEXT_RAY_ALPHA=coarse` | 20.56 / 27.08 / 18.29 | 19.45 / 30.21 / 18.89 |

On the hero the frame's mean moves little as the GPU's time falls: with the three options the GPU takes 15.4 ms, the CPU 15.6 and the frame 20.0.

## Meshes of one transform traced as one structure (branch vk-gpu7)

A ray goes into the bottom level structure of every instance whose box it crosses.  The showcase places a tree as several meshes (leaves,
bark, trunk) at one transform, and a town block as many meshes at one transform, so a ray went through several overlapping structures.
`passes/rayjoin.py` groups the placements that have one transform, mask and alpha mode, by cell (256 units) and up to 262,144 triangles,
and the device builds one structure with a geometry for each (`JoinedRayGeometry`).  A hit's record is the instance's index plus the
geometry index.  It is on by default; `OPENGLCONTEXT_RAY_JOIN=0` turns it off.

### Walks

Radeon 8060S, 3840 by 2160 from 1080p with the ray options on, 30 second walks, `f5911e9f` against the branch, one run each, alternated.
Frame mean / p99 / GPU mean, ms.

| path | before | after |
|---|---|---|
| garden | 21.35 / 32.04 / 20.38 | 18.40 / 31.40 / 17.32 |
| quay | 20.93 / 26.23 / 18.64 | 18.39 / 22.36 / 16.39 |
| underpass | 19.12 / 22.18 / 17.48 | 17.56 / 21.39 / 14.97 |
| hero | 19.60 / 25.62 / 18.00 | 19.28 / 26.58 / 15.82 |
| hero with GI | 22.65 / 30.02 / 20.85 | 20.94 / 28.74 / 17.92 |

Two earlier rounds with joining agree on the GPU's time within 1 ms.  Their p99 moved by up to 5 ms between runs of the same code, as
another session loaded the machine.

The options on the garden, one run each:

| setting | frame mean / p99 / GPU mean |
|---|---|
| none | 18.40 / 31.40 / 17.32 |
| `OPENGLCONTEXT_RAY_REFLECTION_SHARE=2` | 17.55 / 31.09 / 16.40 |
| `OPENGLCONTEXT_RAY_ALPHA=coarse` | 17.21 / 30.33 / 15.92 |
| both | 16.69 / 30.52 / 15.08 |

### Passes

Radeon 8060S, the same size and options, `scripts/gpu_pass_profile.py`, `f5911e9f` against `6b4c613d`, ms.

| pass | garden | quay | underpass | hero |
|---|---|---|---|---|
| GI trace | 3.64 to 2.68 | 2.78 to 1.94 | 3.03 to 2.17 | |
| water trace | | 3.82 to 2.88 | 0.96 to 0.78 | |
| shadow mask | 2.97 to 2.43 | 1.74 to 1.22 | 1.63 to 1.31 | 0.88 to 0.52 |
| ray reflections | 2.65 to 1.89 | 1.15 to 0.81 | 1.61 to 1.17 | 2.75 to 1.95 |
| sampled shadows | | | | 1.93 to 1.19 |
| GI cache | 1.08 to 0.77 | 0.82 to 0.54 | 0.79 to 0.56 | |
| fog inject | 0.99 to 0.73 | 0.71 to 0.50 | 0.61 to 0.49 | |
| ray occlusion | 0.47 to 0.34 | 0.40 to 0.32 | 0.36 to 0.33 | 0.45 to 0.29 |
| water G-buffer | | 0.84 to 0.61 | 0.74 to 0.53 | |
| every pass | 19.54 to 16.60 | 19.68 to 16.17 | 17.19 to 14.81 | 17.96 to 15.67 |

### The picture

Settled 1920 by 1080 stills, mean difference in 8-bit levels, with the difference between two runs of `f5911e9f` beside it.

| view | joined against not | two runs of the same code | pixels over 8 levels, joined |
|---|---|---|---|
| garden | 0.005 | 0.025 | 0.000% |
| quay | 0.083 | 0.025 | 0.143% |
| underpass | 0.044 | 0.132 | 0.016% |
| hero | 0.017 | 0.011 | 0.005% |

The quay's differences are in the water's reflection of the far bank's palm leaves.  A ray tests three masked candidates and takes the
next as opaque, and one structure offers the leaf cards in another order than several do.

### What it costs

The structures of the meshes by themselves are kept beside the joined ones.  Bottom level structures: garden 314 MB to 476 MB, quay
549 MB to 981 MB, hero 279 MB to 532 MB.

The CPU's frame is unchanged where the placed set holds still (the quay's walk: `FrameRays.update` 1.1 ms with joining, 1.2 without).
On the garden's walk the set of moving meshes changes about 18 times in 30 seconds, and making its columns takes about 6 ms in place of
3.6.  A set is made once more when the joined structures it wants are all built.  Making it again after each frame that built some took 8
frames of 10 to 14 ms in 30 seconds, and the walk's p99 was 32.9 ms against 31.7 without joining (three runs of each).

### Tried and left out

- Opaque and masked meshes of one transform in one structure, each geometry with its own opaque flag, the opaque ones in both the exact
  instance and the thinned one.  Garden, every pass, 16.69 and 16.71 to 16.44 and 16.64; quay 16.54 to 16.75.
- Culling a work group's lights before `light_select` scans them.  The pass on the Radeon's hero takes 1.05 ms with it and 1.09 without.
- `RADV_PERFTEST=cswave32`: no change.

### What is left

- The shadow rays' alpha test.  With every leaf card opaque the garden's shadow mask takes 0.99 ms in place of 2.32, so about 1.3 ms of
  it is the test.  `OPENGLCONTEXT_RAY_ALPHA=coarse` takes 1.4 ms off the garden and changes the picture by 8.8 mean levels.
- The garden at 17.3 ms and the hero with GI at 17.9 are the furthest from 15.
- The temporal resolve, 1.05 ms at 3840 by 2160, as a compute pass that reads each texel of the neighbourhood once.  Not tried.
- Releasing a part's own structure once the joined one is built, for the memory.  A part traced by itself again would need it built again.

## The temporal resolve as a compute pass, and compacted structures (branch vk-gpu8)

Starting point: `6f2881af` (vk-round12).  Radeon 8060S, 3840 by 2160 from 1080p, every ray option on, `OPENGLCONTEXT_QUALITY_LADDER=0`.
The target was 15 ms of GPU time: garden 2 ms, hero with GI 3 ms and quay 1.5 ms to find.  This branch finds 0.3 to 0.4 ms in each and takes 30%
off the bottom level structures' memory.  The rest of the way is not found yet.

### What landed

- The temporal resolve is a compute pass on a SPIR-V device (`taa_compute.slang`, arithmetic shared with the draw in `_taa.slang`).  A
  group of 8 by 8 pixels reads its scene colour and depth, with a border of two texels, into group shared memory once.  The resolve is
  the same arithmetic as the draw's; the history differs from it by 0 or 1 level of 255 in a few texels.
- The same pass writes the bloom's bright pass: the glow target is half the size, each of its texels is the mean of a 2 by 2 square of the
  resolved picture, and the threads of the even rows and columns write it from group shared memory.  The bright draw does not run.
- Bottom level structures that are built once are built with `ALLOW_COMPACTION`, their compacted sizes are asked for in the uploads of the
  frame after the build, and `RayScene.compact()` copies each into a structure of that size once the answer has run.  The top level
  structure, the block and column caches and the joined structures' lists are renamed to the copies, and the top level structure is built
  again in place (`tests/unit/backends/vulkan/test_vulkan_ray_queries.py`).

### Passes

`scripts/gpu_pass_profile.py`, ms, `6f2881af` against the branch.

| pass | garden | hero GI | quay |
|---|---|---|---|
| temporal resolve | 1.05 to 1.09 | 1.09 to 1.17 | 1.05 to 1.09 |
| bloom bright | 0.39 to 0 | 0.36 to 0 | 0.38 to 0 |
| bloom blur | 0.29 to 0.33 | 0.28 to 0.32 | 0.27 to 0.31 |
| bloom composite | 0.27 to 0.42 | 0.25 to 0.39 | 0.26 to 0.43 |
| resolve and bloom together | 2.00 to 1.84 | 1.98 to 1.87 | 1.96 to 1.83 |
| GI trace | 2.67 to 2.58 | 1.15 to 1.11 | 1.97 to 1.92 |
| shadow mask | 2.46 to 2.35 | 0.50 to 0.53 | 1.29 to 1.21 |
| ray reflections | 1.86 to 1.77 | 1.97 to 1.88 | 0.81 to 0.79 |
| water trace | | | 2.96 to 2.90 |
| every pass (GPU mean) | 16.61 to 16.18 | 18.13 to 17.75 | 16.52 to 16.15 |

The composite takes 0.14 to 0.17 ms longer where the bright pass is not drawn before it.  It does not follow the glow target's usage: giving
the bright pass a storage target of its own, so that the textures the composite reads are render targets only, leaves it at 0.42.  The
ray passes are 2 to 3 per cent faster over the compacted structures.

### Walks

30 second walks after 20 seconds of settling, `6f2881af` twice (the second run is the noise) and the branch.  Frame mean / p99 / GPU mean, ms.

| path | before | before again | after |
|---|---|---|---|
| garden | 18.06 / 30.41 / 17.06 | 18.10 / 30.12 / 17.12 | 17.74 / 30.34 / 16.72 |
| hero GI | 18.85 / 20.39 / 18.00 | 18.80 / 20.77 / 17.96 | 18.61 / 20.61 / 17.78 |
| quay | 17.46 / 20.10 / 16.54 | 17.32 / 20.51 / 16.38 | 17.19 / 19.83 / 16.26 |
| hero | 16.85 / 19.18 / 15.94 | 16.81 / 19.20 / 15.84 | 16.66 / 19.01 / 15.74 |
| underpass | 16.27 / 19.09 / 14.80 | 16.30 / 18.69 / 14.72 | 16.16 / 18.69 / 14.76 |

The GPU mean falls by 0.3 to 0.4 ms on garden, hero GI, quay and hero, and does not move on the underpass.  The garden's p99 of 30 ms is single frames of 40 to 55 ms (13 of them in 30 seconds) whose GPU time is
normal; they are the same before and after.

### The picture

Settled 1920 by 1080 stills, mean difference in 8-bit levels and pixels over 8 levels, with two runs of `6f2881af` against each other beside the
branch against the first.

| view | two runs of the base | branch against base |
|---|---|---|
| garden | 0.043 / 0.000% | 0.004 / 0.000% |
| quay | 0.024 / 0.002% | 0.029 / 0.002% |
| hero | 0.015 / 0.003% | 0.010 / 0.002% |
| hero GI | 0.022 / 0.004% | 0.021 / 0.003% |
| underpass | 0.039 / 0.001% | 0.012 / 0.001% |

The branch's differences are inside the difference between two runs of the base.

### Memory

Bottom level structures of a settled still, MB: garden 458 to 317, quay 875 to 616, hero 413 to 296.  The meshes by themselves
(garden 314 to 220, quay 490 to 353) and the joined structures (garden 144 to 97, quay 386 to 263) both shrink by about 30%, which is what
the joining added.  Device memory in use falls by 141 MB (garden), 215 MB (quay) and 134 MB (hero).

### The device loss

One settled still of the garden on the branch, taken between about 19:10 and 19:40 UTC on 2026-12-11, ended in `VK_ERROR_DEVICE_LOST`:
`radv: GPUVM fault detected at address 0x8001101000`, a read by the scalar data cache, preceded by `The CS has been cancelled because the
context is lost. This context is innocent.`  RADV prints that line for a context that did not cause the reset, so another context's work
or this one's may have caused it.  The log was overwritten by later runs and the kernel log is not readable, so the time is an estimate.
The generation service had no job between 17:00 and 20:14 UTC; `proxy.py` in the scratchpad runs on the CPU.  What else used the GPU is not
known.

The compaction code was read for lifetime.  A structure that was copied is held by `timeline.keep` until the submission that copies it
retires, and by `TopLevel.build`'s hold on the list it replaced; the uploads that record the copy begin with a barrier after every earlier
submission, so the frames in flight that traced the source have finished reading it; the top level, the block, column and joined caches are
renamed to the copies before the next frame records.  `TestCompaction` in `tests/unit/backends/vulkan/test_vulkan_audit.py` holds this: the source lives
until the copying submission has run, and a source released earlier raises `LifetimeError`.

Stress, 20:57 to 22:26 UTC (service idle, no job from 20:44 to the end, the job list unchanged at 107), with the GPU lock held
throughout, on the branch and on 6f2881af:

| Runs | Branch | 6f2881af |
|---|---|---|
| Settled stills, garden and quay | 43 | 42 |
| Stills with synchronization validation | 10 | 10 |
| Walks of 30 s after 20 s settle, `OPENGLCONTEXT_VULKAN_AUDIT=serial` (garden 5, quay 5) | 10 | 10 |

None of the 125 runs printed a fault, a validation message or an audit violation.  `gpu_busy_percent` read 14 to 55% before each run,
which is the previous run of the same sequence and whatever else was on the card.  The loss has not recurred and is not attributed.

### Tried and left out

- The irradiance cache's atlas with a face's probes side by side (`face * cells + x` in place of `x * 6 + face`), so that a wave's rays share a direction:
  the cache pass took 0.17 ms less in one round and the trace no less; left out, since the atlas's layout is what the guide's pictures of the cache show.
- The water's reflection ray traced ahead of the rest of its shading, so that what the rest works out is not held while the ray is traced: the water's
  fragment stage is 11.7 thousand instructions in 144 vector registers, 10 waves a SIMD, with the ray first and without (RADV's statistics).
- Waves of 32 lanes for the ray passes: RADV lets a pipeline choose the wave size of a compute, task or mesh stage and not of a fragment stage
  (`requiredSubgroupSizeStages` 0xe0); `RADV_PERFTEST=pswave32` sets it for every fragment stage of the process.  An NVIDIA card's waves are 32 lanes.

### Found and not changed

- The screen-space corrections (the reflections', the bounce light's and the occlusion's applies) run after the water and read the G-buffer of the opaque
  surfaces under it, so a pixel of the water is corrected as the bed or the quay under it would be: the bed's occlusion darkens the water and the bed's
  bounce light is added to it, and their traces run for those pixels.  On the quay 41% of the picture is water.  Drawing the water after the corrections
  would correct the bed the water shows and leave the water alone; it changes the picture, and is left for the water's own work.
  Branch `vk-water2` makes the water's pixels a surface the corrections skip (below).

### What is left for 16.6 ms

- Across the paths the branch's commit takes 0.7 ms (hero) to 1.7 ms (garden, quay) of GPU time from a frame, 1.0 ms with the bounce light on the hero, and
  0.33 ms less on the hero with the mask of four that is the default; most of it
  is the bounce light's trace (1.4 to 1.6 ms of 5.3 to 5.7 where it is on) and the fog (0.1 to 0.2 ms).  The frame is 19.7 ms (hero), 23.6 (hero with GI),
  21.9 (garden), 24.6 (underpass) and 31.8 (quay) on this machine at the loads measured.
- The rungs measured here: `rayTracedReflectionShare` 2 (-1.35 to -1.5 ms) and `rayTracedMaskLights` 8 (-0.33 ms on the hero), with
  `OPENGLCONTEXT_RAY_ALPHA=coarse` and `waterReflectionShare` 4 from before.  Together on the hero they reach about 18 ms.
- What is left is traversal: the bounce trace (3.9 to 4.2 ms), the shadow mask through the garden's canopy (4.5 ms), the reflections' trace (2.3 to 3.9),
  the sampled shadows (2.8 to 3.0), the quay's water (12.8).  The exact levers left need a structure: the water's reflection traced in a pass of its own
  over the water's pixels, a cache of the sun's visibility for the hits, fewer and larger bottom levels, and the water drawn after the screen-space
  corrections, which also takes their traces off the water's pixels.

## The water pass, second round (branch vk-water2)

Measured as the rounds before: `scripts/gpu_pass_profile.py` at 3840 by 2160 drawn from 1920 by 1080, the ray options on, the trees and settings of a set
alternated within one hold of the benchmark lock per round, three rounds, the median of the rounds.  The tree before is `vk-combined` at 0db13c37
(`vk-cpu6` and `vk-gpu4` merged); the tree after is the branch with it merged.  A third round on the quay and the underpass had another process's work
on the card partway through (frames of 52 to 82 ms in some of its runs); the medians stand on the first two rounds there.

Stills are the settled picture of the quay (600 frames) and the underpass (240) at 6 s with the time frozen, 1920 by 1080 drawn from 960 by 540, TAA on.
A difference is the mean absolute difference in levels of 255 and the share of pixels with a channel more than 8 apart, over the water's pixels (706,679
of the quay, 34%; 137,073 of the underpass, 6.6%) and over the rest, each mask eroded by 2 pixels.  Two stills of one tree differ over the water by 0.02
(quay) and 0.06 to 0.10 (underpass); off the water by 0.07 to 0.10 (quay) and 1.2 to 1.6 (underpass, whose crowd stands in different places in every still).

### The screen-space passes leave the water alone

The water writes surface class 0 into the G-buffer's surface attachment where it covers the bed (`water_gbuffer_fragment`, a second colour target of
the water pass), and the G-buffer is drawn before the water.  Every screen-space pass skips a pixel of class 0, so the bounce light, the occlusion and
the reflections trace nothing for the water's pixels and their applies leave its colour as the water made it.  This is the default: the corrections had
lit and darkened the water with the bed's values.

Passes in ms, before and after, median of three alternated rounds:

| pass | quay | underpass | garden |
|---|---|---|---|
| bounce light (trace, cache, expand) | 4.79 to 4.37 | 5.35 to 5.02 | 6.67 to 6.39 |
| reflections' trace | 2.12 to 1.81 | 3.07 to 2.94 | 3.87 to 3.71 |
| occlusion's trace | 0.65 to 0.65 | 0.69 to 0.68 | 0.78 to 0.76 |
| resolves (occlusion, reflections, bounce) | 0.74 to 0.66 | 0.83 to 0.78 | 0.86 to 0.86 |
| applies (occlusion, reflections, bounce) | 0.97 to 0.93 | 0.97 to 0.95 | 0.91 to 0.92 |
| water | 12.57 to 12.54 | 3.74 to 3.71 | 0.14 to 0.14 |
| shadow mask (not changed) | 2.83 to 2.83 | 3.06 to 3.14 | 5.06 to 5.04 |
| frame's GPU time, median of the frames, rounds 1 and 2 | 30.77, 31.19 to 30.54, 30.57 | 24.02, 24.56 to 24.11, 23.50 | 23.83, 24.18 to 23.96, 24.44 |

The quay's traces and resolves take 0.8 ms less.  The underpass's water is 6.6% of its picture, and the garden's pond a few thousand pixels: their
passes move by about as much as the shadow mask, which nothing here changes, and the garden does not regress.  The shadow mask is still traced for the
bed under the water, which the lit pass shades and the water refracts.

The picture: the quay's water has a mean level of 63.9 before and 68.6 after (4.69 levels apart, 39.6% of its pixels over 8), the underpass's 42.6 and
54.3 (11.8 levels, 62.9% over 8): the occlusion of the bed under the bridge had darkened the water most there.  Off the water the quay's picture
changes by 0.12 to 0.13 levels against its floor of 0.07 to 0.10, at the water's edge, where the filters of the corrections no longer take the water's
pixels as neighbours; the underpass's by 1.9 to 2.6 against its crowd's 1.2 to 1.6.

### Rungs of the water's reflection

Each is a definition field with its `OPENGLCONTEXT_*` default, off by default, since each changes the picture past the noise.

- `waterReflectionReach` (`OPENGLCONTEXT_WATER_REFLECTION_REACH`): the reflection ray's length in metres.  A ray stops there and reads the environment.
- `waterReflectionRipple` "shaded" (`OPENGLCONTEXT_WATER_REFLECTION_RIPPLE`, pipeline bit 3): the ray follows the swell's normal, which neighbouring
  pixels share.  A hit the frame before showed is read where the rippled ray would be at the hit's distance, and a miss reads the environment along the
  rippled direction.  A hit shaded where the ray meets it has the swell's distortion alone.
- `waterReflectionScale` 0.5 (`OPENGLCONTEXT_WATER_REFLECTION_SCALE`, pipeline bit 4): the reflection traced in a pass of its own at 960 by 540
  (`water_reflection_fragment`, `rgba16float`, alpha the distance to the hit, -1 for a miss, 0 where the sheet does not cover the texel), traced along the
  swell with the ripple's waves of 8 or more pixels, and read by the water pass where the pixel's own rippled ray lands in it (`half_reflection_at`, below).
  `waterReflectionShare` does not apply with it.

The water pass in ms (the half-size pass included where there is one) and the frame's GPU time, median of three alternated rounds:

| setting | quay water | quay frame | underpass water | underpass frame | garden water | garden frame |
|---|---|---|---|---|---|---|
| default | 12.54 | 30.57 | 3.71 | 24.11 | 0.14 | 23.99 |
| reach 60 m | 10.62 | 28.45 | 3.50 | 24.21 | | |
| ripple shaded | 7.75 | 25.62 | 2.30 | 22.52 | | |
| scale 0.5 | 5.23 | 23.38 | 2.14 | 22.46 | 0.19 | 23.97 |
| scale 0.5 and ripple shaded | 4.04 | 22.20 | | | | |
| `waterReflectionShare` 4, for comparison | 7.38 | 25.56 | 2.55 | 23.45 | | |

The half-size pass is a fixed 0.05 ms on the garden, whose pond is small.

The picture against the default, over the water's pixels:

| setting | quay | underpass |
|---|---|---|
| reach 60 m | 4.00, 8.9% over 8 | 9.07, 13.2% |
| ripple shaded | 3.27, 15.3% | 1.69, 11.2% |
| scale 0.5 | 2.46, 13.0% | 2.69, 15.3% |
| scale 0.5 and ripple shaded | 3.57, 17.9% | 3.11, 19.1% |
| `waterReflectionShare` 4 | 2.17, 10.6% | 2.28, 12.1% |

Off the water each is within the floor on the quay (0.05 to 0.10).  At each one's worst 160 by 160 window of the quay: the reach of 60 m puts the sky in
place of the facades across the water (34.9 levels); the shaded ripple reflects a facade the frame before did not show as a mirror would (20.3); the
half-size reflection is softer, with a pattern of single dots where the four texels' coverage differs, and the near water's ripple reads weaker (12.9).

### The half-size reflection, polished (2026-12-10, branch vk-water3)

Stills at 1920 by 1080 from 960 by 540 with the temporal upscale, against the default, over the water's exact pixels (a red-water still, eroded by 2).
Two runs of the default differ by 0.02 levels, 0.00% over 8.

Causes, each found by switching it off:

- The single dots in the near water: the half-size pass traced the ripple down to waves 2 to 4 of the 1920 by 1080 pixels long, one sample for each 2 by
  2 pixels, so those waves aliased, and the jitter of the temporal upscale turned the aliasing into a fixed lattice.  With the temporal resolve off at
  render scale 1 the half-size picture has no dots, only blur.  Turning off the coverage weights of the four texels changed nothing (0.04 levels).
- The lost near ripple: the near water's ripple is its waves 2 to 8 pixels long.  A full-rate pass with the ripple kept to waves wider than 2 pixels
  loses it entirely (7.55 levels against the default), and a texel 2 pixels wide cannot carry it.
- The softness and the dots of the far water: a texel is 4 of the output's pixels, so facades reflected at a glance blur.  The dots there remain with
  the clock stopped; reading the frame before at the hit point (n2) or with a tolerance of 4% of the distance (n5) did not remove them.

The fix (n6): the half-size pass traces along the swell with the ripple's waves of 8 or more pixels on it, and keeps the hit distance in alpha.  Each
pixel of the sheet takes the mean hit distance of its four covered texels, the point its own fully rippled ray reaches at that distance, and solves, from
the screen derivatives of the traced ray and of the sheet's point, for the shift (at most 48 pixels) that brings the traced reflection of that point
under it; it reads the four texels there.  A miss reads the environment along the pixel's own direction.

| variant | quay mean | over 8 | worst 160 window | detail ratio | breeze probe | choppy probe | stripes probe |
|---|---|---|---|---|---|---|---|
| old half size (d900a64b) | 5.61 | 29.9% | 13.3 | 0.62 | 1.36 | 0.52 | 4.15 |
| n1: rays with waves of 8 or more, read at the mirror-plane projection | 5.59 | 29.6% | 10.5 | 0.80 | 0.82 | 0.48 | 5.79 |
| n3: rays along the swell, projection read | 5.31 | 28.2% | 10.5 | 0.85 | 0.95 | 3.36 | 2.40 |
| n4: rays along the swell, derivative solve | 6.00 | 31.6% | 11.6 | 0.82 | 0.87 | 1.86 | 2.48 |
| n6: rays with waves of 8 or more, derivative solve (committed) | 6.14 | 34.4% | 11.7 | 0.77 | 0.84 | 0.48 | 4.49 |

The probes are lavapipe renders low over a striped wall and a panel (tests/unit/backends/vulkan/test_vulkan_ray_water.py), the half size against each pixel's own ray.
By band of the quay's water, far to near (rows 644 to 1078 in fifths), mean levels:

| variant | far | | middle | | near |
|---|---|---|---|---|---|
| old half size | 7.03 | 7.20 | 9.34 | 4.48 | 3.34 |
| n6 | 7.02 | 7.15 | 7.80 | 6.09 | 4.58 |

The middle water has its ripple and the facade's reflection back, without dots; the mean level difference does not reward that, since a sharp picture
slightly out of place differs more than a blurred one.  The near water loses the pale patches where the default's short waves turn rays to the sky past
what the half-size rays met; the far water is as soft as before.

Cost, median of three alternated rounds at 3840 by 2160 from render scale 0.5 (water pass, frame GPU):

| setting | quay | underpass | garden |
|---|---|---|---|
| default | 12.66, 30.77 | 3.69, 24.13 | 0.14, 22.02 |
| old half size | 5.17, 23.13 | 2.12, 22.66 | 0.19, 21.90 |
| n6 | 4.93, 23.08 | 2.04, 22.62 | 0.19, 21.80 |

The underpass: old half size 4.11 levels, 23.4% over 8, detail 0.61; n6 4.26, 25.7%, detail 0.69.

In motion (the quay's moving camera, frames 340 to 363, over the water eroded by 24 pixels), the mean change from one frame to the next and the flicker
(the mean of |f(t+1) - 2 f(t) + f(t-1)|): default 4.73 and 7.11; old half size 5.88 (1.24 times) and 9.29 (1.31 times); n6 4.70 (0.99 times) and
7.28 (1.02 times).  Each frame of n6 is 5.37 levels from the default's, the old half size's 5.05.

The default stays 1: the half-size picture is 4 to 6 levels from the default against a floor of 0.02.

### What is left

- The half-size reflection's soft far water and the near water's short-wave sky patches.  Untried: the far water read from the frame before through a
  filter as wide as the texel's footprint, and a shift that falls back to the pixel's own ray where the solve leaves the texels' reach.
- The temporal resolve reprojects the water's pixels with the bed's motion, and the fog is applied at the bed's depth (review V-27).
- A device loss (GPUVM fault, SQC data read, radv calling the context innocent) in one still of the quay with a reach of 60 m, at 01:38 UTC on
  2026-12-10, with an interactive viewer running on the card outside the benchmark lock.  The same still twice more, the three profile rounds of that
  setting and every other run here completed without one.
- The quay's frame is 22 to 31 ms here with these settings; an RTX 3060 Ti has not been measured.

## The ray passes in compute (branch vk-gpu5)

On the Radeon 8060S a ray query runs faster in a compute shader than in a fragment shader.  The full-screen passes that trace (the shadow mask, the sampled
shadows, the reflections, the occlusion, the bounce light, its links and its cache) are compute dispatches that write their targets as storage images
(`09656388`, `ComputeScreenPass`), and the water's reflection rays are drawn by the sheets into two textures, traced by a compute pass and read by the
sheet's draw (`ef17d7b5`).  The arithmetic of each is unchanged.

Measured at 3840 by 2160 drawn from 1920 by 1080 with every ray option, the base `09737642`.

### Frames

The walks (`BENCH_SETTLE=20`, 30 s), the mean of two alternated rounds, ms:

| walk | frame mean, before to after | CPU median | GPU median | p99 |
|---|---|---|---|---|
| hero | 23.5 to 22.9 | 18.0 to 17.8 | 21.6 to 19.8 | 29.9 to 29.5 |
| hero with GI | 27.3 to 24.4 | 18.9 to 18.6 | 25.8 to 23.0 | 33.1 to 31.1 |
| garden | 26.2 to 21.7 | 15.4 to 12.0 | 25.6 to 21.1 | 39.6 to 35.1 |
| underpass | 23.1 to 20.1 | 15.8 to 15.7 | 21.1 to 16.9 | 27.7 to 23.8 |
| quay | 30.7 to 21.0 | 16.6 to 16.1 | 28.4 to 18.9 | 35.8 to 25.1 |
| town | 14.8 to 13.8 | 10.9 to 10.5 | 9.7 to 8.5 | 38.4 to 36.0 |

The hero's frame follows its CPU time, so its GPU saving shows little in the mean.

### Passes

`scripts/gpu_pass_profile.py`, one run of each tree, alternated, ms of GPU time a frame:

| pass | hero | hero with GI | garden | underpass | quay |
|---|---|---|---|---|---|
| reflections' trace | 4.00 to 3.30 | 4.00 to 3.23 | 3.77 to 2.56 | 2.40 to 1.75 | 1.72 to 1.10 |
| sampled shadows | 2.62 to 1.87 | 2.59 to 1.83 | | | |
| shadow mask | 0.52 to 0.33 | 0.51 to 0.33 | 4.77 to 2.95 | 2.69 to 1.85 | 2.81 to 1.57 |
| occlusion's trace | 0.77 to 0.43 | 0.76 to 0.42 | 0.79 to 0.44 | 0.59 to 0.39 | 0.63 to 0.36 |
| bounce light's trace | | 2.19 to 1.81 | 4.66 to 3.68 | 3.91 to 3.27 | 3.49 to 2.79 |
| irradiance cache | | 1.14 to 0.85 | 1.47 to 1.05 | 1.11 to 0.90 | 1.11 to 0.79 |
| water | | | 0.26 to 0.30 | 3.31 to 1.83 | 12.03 to 4.67 |
| every pass | 21.25 to 19.20 | 24.89 to 22.04 | 23.58 to 18.86 | 21.35 to 17.40 | 29.08 to 18.58 |

The garden's pond is a few thousand pixels, and its water costs 0.04 ms more: the compute pass has a thread for every pixel of the frame, most of which
find no ray.  The water's three textures are 40 bytes for each pixel of the render size, 83 MB at 1920 by 1080.

### The picture

Stills at 1920 by 1080 from 960 by 540 with the engine's clock held, the 160th frame; the mean absolute difference in levels of 255 and the share of
pixels with a channel more than 8 apart:

| view | before against after | two stills of the tree before |
|---|---|---|
| hero | 0.023, 0.07% | 0.022, 0.06% |
| hero with GI | 0.028, 0.09% | 0.024, 0.08% |
| garden (ray passes alone) | 0.98, 2.0% | 0.88, 1.8% |
| underpass | 0.14, 0.30% | 1.7, 2.1% |
| quay | 0.048, 0.06% | 0.022, 0.03% |

What differs on the garden, the underpass and the quay is on the walking figures and the dog, which stand in different places from one run to the next,
and on the underpass the grass, which takes one of two states in a run.  The water's rungs, on the quay, before against after: `waterReflectionScale` 0.5
0.030, 0.04%; `waterReflectionRipple` shaded 0.032, 0.04%; `waterReflectionShare` 4 0.087, 0.19%, in single pixels of the reflections, since the pixels
that share a ray are those of a 2 by 2 square of the screen and no longer those of one triangle's quad.

### The water's rungs now

The water's passes and the frame's GPU time on the quay, one run each:

| setting | water | frame |
|---|---|---|
| default | 4.67 | 18.9 |
| `waterReflectionScale` 0.5 | 2.29 | 17.1 |
| `waterReflectionRipple` shaded | 2.87 | 17.3 |
| `waterReflectionShare` 4 | 3.15 | 18.0 |

The half-size reflection saves 1.8 ms of the frame here.  Its default stays 1.

### Tried and left out

- Waves of 32 lanes for the compute passes: the hero's shadow and reflection passes took 4.99 ms against 5.32, in a run whose unchanged passes were 3 to
  7% faster too.

### What is left for 14 ms

- The GPU time is 19.8 ms (hero), 23.0 (hero with GI), 21.1 (garden), 16.9 (underpass), 18.9 (quay) and 8.5 (town).
- Hero: the lit pass is 6.1 ms, the largest, then the reflections' trace 3.3, the sampled shadows 1.9, the temporal resolve 1.2 and the light selection 1.1.
  The lit pass still traces the lights 5 to 8 in its fragment stage; `rayTracedMaskLights` 8 moves them to the mask, from the depth, which changes the
  picture.  An exact version needs the position and the vertex normal ahead of the lit pass.
- Garden: the bounce light's trace 3.7 ms, the shadow mask through the canopy 3.0, the reflections 2.6, the fog and the temporal resolve 1.2 each.
- Quay: the water 4.7 ms, the bounce light 2.8, the mask 1.6, the lit pass 1.5.
- The water's rays toward the lights and the caustics' are still in the sheet's fragment stage.
- The rungs are the way to 14 ms from here: `rayTracedReflectionShare` 2, `rayTracedMaskLights` 8, `OPENGLCONTEXT_RAY_ALPHA=coarse` (their savings above
  were measured with the fragment passes), the water's, and a lower render scale.

## Lights five to eight in the shadow mask (branch vk-gpu6)

The shadow mask traces all eight lights that have a ray of their own, so the lit pass holds no ray query.  It starts the rays of the lights five to eight
off the vertex normal, which the depth prepass writes into an `RG16F` attachment in a frame with more than four such lights.  `rayTracedMaskLights`
is the number of lights the mask traces from the depth alone, 4 by default.

Radeon 8060S, hero path, 3840 by 2160 from 1080p with every ray option, the tree before (`e1898866`) and this one alternated, three rounds, medians in ms:

| pass | before | after |
|---|---|---|
| lit pass | 6.24 | 5.17 |
| shadow mask | 0.36 | 0.79 |
| depth prepass | 0.40 | 0.44 |
| every pass | 19.79 | 19.05 |

Settled stills of the hero view differ from the tree before by a mean of 0.034 levels with 0.09% of pixels over 8, and with the bounce light by 0.026 and
0.08%.  Two stills of the tree before differ by 0.026 and 0.08%, and by 0.027 and 0.08% with the bounce light.

On an RTX 3060 Ti the change is neutral: 27.70 ms of GPU time against 27.66 over three alternated runs of the hero path, the lit pass 11.20 against
11.45, the shadow mask 0.72 against 0.27, the depth prepass 0.29 against 0.45.  The lit pass's time there is the light loop's.

## The reflection hits' light grid (branch vk-gpu6)

On the RTX 3060 Ti the hero is the one showcase scene over the frame budget, and its emissive lights are why: without them the GPU takes 14.89 ms in
place of 27.67.  The hero has about 450 lights with them.  A traced reflection's hit weighed every one of them to choose the five it is shaded by, and
there the walk was nearly the whole of the trace's time:

| 3060 Ti, hero path, ms | every pass | reflections' trace |
|---|---|---|
| every light weighed | 27.60 | 6.39 |
| no lights at a hit | 21.84 | 0.45 |
| walk made, nothing shaded | 28.03 | 6.77 |
| light grid, a thread walking its own cell | 22.84 | 1.24 |

`light_grid.slang` makes a grid over the reach of the view's lights ahead of the trace (`passes/webgpulightgrid.py`): up to 4096 cells, each a bit
for every light that reaches it.  A hit weighs the lights of its cell, in the order of the light buffer.  A light left out of a cell weighs nothing
there, so the choice a hit makes is the one it made before.  The grid is made where the view has 64 lights or more.  It takes 0.09 ms on the 3060 Ti and 0.03 ms
on the Radeon.  A point of the hero near lights is reached by 103 of them on average, and its cell lists 130.

The grid's header is written when it changes, and its buffer has room for 4096 cells.  The quay view has one light, makes no grid and writes nothing.
A run on the 3060 Ti read quay's p99 at 23.7 ms against 14.1 in two rounds of three, with the GPU's median the same; on the Radeon the grid takes
0.017 ms of the host's time a frame on quay, with no dispatch, no allocation after load and no collection in the long frames.

The threads of a wave step through the union of their cells' lights, so that each light is read through an address they share.  Radeon 8060S, the
reflections' trace on the hero: 3.27 ms for every light, 3.40 with each thread walking its own cell, 2.80 with the wave's union.

## The lit pass's light loop (branch vk-gpu6)

A selecting pixel's loop does not walk its tile's list: it takes the lights with a ray of their own (8 on the hero) and the 12 its block's record
names.  `light_select` is what walks the tile lists, 147 lights a tile on average on the hero.

Parts of the loop switched off in turn on the RTX 3060 Ti, hero path, the lit pass's ms:

| the loop | lit pass |
|---|---|
| as it is | 11.44 |
| none | 1.21 |
| without the lights with a ray of their own | 10.87 |
| without shadow lookups | 8.57 |
| a light's read and its attenuation, no BRDF | 7.30 |
| rounds with no light read | 2.84 |
| as it is, helper lanes taking no round | 8.35 |

A helper lane takes no round (`IsHelperLane()` in `_lit_shade.slang`).  The device enables `shaderDemoteToHelperInvocation` for it.  The shader's
registers on the Radeon are the same with it, and the picture is unchanged.

Tried and left out, each of them a step of vector registers on the Radeon (96 to 108, 14 waves a SIMD in place of 16):

- Reading the shadow mask once for all of a pixel's lights, as two texels or packed into two words.  The lit pass took 5.71 ms against 5.28.
- A round for each light with a ray of its own, in place of 32 rounds that test a bit each.

With both changes the 3060 Ti's hero takes 20.16 ms of GPU time against 23.07, the lit pass 8.49 against 11.48; the frame is 21.09 ms mean and
22.80 at p99.  On the Radeon 8060S the helper lanes' change is within the noise: lit pass 5.48 to 5.43 ms, every pass 18.17 to 18.09, three
alternated rounds.

## Shadow map code in a frame with no map (branch vk-gpu6)

None of the showcase views has a shadow map: rays reach everything that casts.  The maps' lookups, PCF and cube reads, were compiled into the
light loop all the same.  A frame none of whose views reads a map now makes its lit pipelines with `SHADOW_MAPS=0`, which leaves them out
(`_lit_shadows.slang`).  A frame that has a map makes them as before; each of the two sets is compiled when it is first drawn.

Radeon 8060S, hero path, three alternated rounds:

| | with the code | without |
|---|---|---|
| lit pass, ms | 5.42 | 4.98 |
| vector registers of the main lit shader | 96 | 84 |
| waves a SIMD | 16 | 18 |
| its memory read instructions | 106 | 64 |
| its spilled scalar registers | 29 | 0 |

## Where the light selection's time goes

Radeon 8060S, hero path, `light_select` with parts of its scan switched off:

| left out | pass, ms |
|---|---|
| nothing | 1.10 |
| the loop over the tile's lights | 0.72 |
| all but each light's read and attenuation | 0.82 |
| the strength's specular lobe | 1.03 |
| keeping the strongest and picking among the rest | 0.87 |
| the picks among the rest | 0.97 |
| the sampled lights' choice | 0.98 |

A tile lists 146 lights on average and 47% of them reach a given block; 40% are out of reach of the box about a work group's blocks.  Culling
them for each group would save about 0.05 ms here, where reading a light and finding it out of reach is the cheap part of the scan.

## The resolve's kernel and the fog's phase function (branch vk-gpu6)

The temporal upscaler's gather weighs 16 samples by a Gaussian of their distance, which is the product of one along each axis: 4 weights for the
columns and 4 for the rows, in place of 32 calls of `exp` a pixel for 9.  The fog's Henyey-Greenstein phase is `x * sqrt(x)` in place of
`pow(x, 1.5)`.

Radeon 8060S, hero path: the resolve 1.21 to 1.06 ms, `fog_apply` 0.70 to 0.68.  Settled stills differ from the build before by 0.032 and 0.037
mean levels, and two stills of that build by 0.030.

`fog_apply`'s time is its halo lights: 0.70 ms with the hero's eight, 0.23 with none, each of them 8 samples along every pixel's ray.  Leaving out a
halo whose range ends short of the ray saves nothing, so the hero's reach its rays.

## A limit on the fog's halo lights (branch vk-gpu6)

`volumetricFogHaloLights` (`OPENGLCONTEXT_FOG_HALO_LIGHTS`, 8) limits the lights `fog_apply` integrates along each ray; the others scatter in the
grid.  Radeon 8060S, hero path, two rounds:

| halo lights | `fog_apply`, ms | settled still against 8: mean levels | pixels over 8 levels |
|---|---|---|---|
| 8 | 0.69 | | |
| 4 | 0.40 | 0.17 | 0.4% |
| 0 | 0.23 | 0.28 | 0.7% |

## Fewer selected lights shaded a pixel, tried and left out

Shading 9 or 6 of a record's 12 lights (6 strongest and 3 picks, or 4 and 2).  Radeon 8060S, hero path:

| shaded | lit pass, ms | `light_select`, ms | settled still against 12: mean levels | pixels over 8 levels |
|---|---|---|---|---|
| 12 | 4.73 | 1.06 | | |
| 9 | 4.60 | 0.99 | 0.84 | 3.8% |
| 6 | 4.68 | 0.95 | 1.77 | 7.6% |

The wet road shows grain: the specular light of the lights that leave the strongest is estimated from the picks.

## Choosing lights for half the blocks a frame (branch vk-gpu6)

`sampleLightsShare` 2 (`OPENGLCONTEXT_SAMPLE_LIGHTS_SHARE`, 1 by default) makes the selection records of one half of a checkerboard of 2 by 2
blocks each frame.  A block passed over keeps the record of the frame before.  Every block is made in a frame that changes the view's size or the
number of its lights (`webgpulightselect.Alternation`).

Radeon 8060S, hero path, two rounds, ms:

| share | `light_select` | lit pass | every pass |
|---|---|---|---|
| 1 | 1.06 | 4.81 | 17.60 |
| 2 | 0.58 | 4.63 | 16.73 |

Settled stills of the hero view, 1920 by 1080:

| | mean levels apart | pixels over 8 levels |
|---|---|---|
| share 1 twice | 0.023 | 0.07% |
| share 2 against share 1 | 0.77 | 2.9% |
| share 1 against every light shaded | 1.00 | 3.9% |
| share 2 against every light shaded | 1.03 | 4.0% |

Share 2 is as near the picture with every light shaded as share 1 is.  The two differ from each other in which lights the picks landed on, most
on the wet road and at thin edges.  Six frames of a moving camera differ by 0.90 to 1.04 mean levels between the shares, and by 0.01 between two
runs of share 1.

A record a frame old can be another surface's, and then the block's weight in `block_selection` is near zero.  Where all four neighbours weighed
that little, the pixel walked its tile's whole list and the lit pass took 5.39 ms.  With a share of 2 the lit pipelines are made with
`SHARED_SELECTION`, which adds 0.05 to each neighbour's bilinear weight; the lit pass takes 4.63.

## Deeper changes for the 14 ms target

The RTX 3060 Ti's hero takes 18.5 ms of GPU time: lit 6.9, `light_select` 2.2, resolve 1.6, reflections 1.37, fog 0.98.

| change | saving on the 3060 Ti, ms | the picture | state |
|---|---|---|---|
| `sampleLightsShare` 2 | about 1 (estimate; 0.87 on the Radeon) | as near the exact one as before; light choice a frame late | option |
| `rayTracedReflectionShare` 2 | 0.57 (measured) | 0.19 mean levels | option |
| `volumetricFogHaloLights` 4 | about 0.35 (estimate; 0.29 on the Radeon) | 0.17 mean levels, blockier halos | option |
| cull a work group's lights before `light_select` scans them | 0.3 to 0.6 (estimate) | the same | prototype, not measured |
| shade the lit pass at 2 by 1 (variable rate shading) | 2 to 2.5 (estimate) | softer texture detail | not started |
| render scale under 0.5 | about 2.5 at 0.45 (estimate) | softer; changes what the target is measured at | not started |
| shade 9 of the 12 selected lights | about 0.2 (estimate; 0.2 on the Radeon) | grain on the wet road, 0.84 mean levels | left out |

## Walks before and after the branch

Radeon 8060S, 3840 by 2160 from 1080p with the ray options on, 30 second walks, `e1898866` against `7e45d216` with no new option set.  Each is the
mean of two alternated runs, the underpass of four.  Frame mean / p99 / CPU median / GPU median, ms.

| path | before | after |
|---|---|---|
| hero | 21.10 / 26.55 / 15.70 / 19.98 | 20.45 / 26.78 / 15.87 / 17.87 |
| hero with GI | 24.07 / 29.33 / 16.48 / 22.84 | 22.20 / 28.04 / 16.60 / 21.01 |
| garden | 21.14 / 32.56 / 11.29 / 20.73 | 21.27 / 31.62 / 11.49 / 20.88 |
| underpass | 19.07 / 22.65 / 14.36 / 17.06 | 19.13 / 22.58 / 14.40 / 17.19 |
| quay | 20.70 / 24.05 / 14.73 / 19.09 | 20.44 / 23.99 / 14.81 / 18.80 |

The passes that changed, ms, from `scripts/gpu_pass_profile.py` on the same walks:

| path | lit pass | ray reflections | shadow mask | resolve | every pass |
|---|---|---|---|---|---|
| hero | 6.23 to 4.79 | 3.30 to 2.73 | 0.34 to 0.76 | 1.25 to 1.08 | 21.62 to 19.81 |
| hero with GI | 6.07 to 4.69 | 3.22 to 2.73 | 0.33 to 0.86 | 1.23 to 1.09 | 24.48 to 23.05 |
| garden | 1.38 to 1.30 | 2.63 to 2.66 | 3.00 to 3.01 | 1.20 to 1.07 | 19.68 to 19.51 |
| underpass | 1.51 to 1.47 | 1.71 to 1.69 | 1.71 to 1.72 | 1.18 to 1.05 | 17.63 to 17.46 |
| quay | 1.55 to 1.50 | 1.13 to 1.13 | 1.73 to 1.72 | 1.19 to 1.05 | 19.64 to 19.45 |

The options, one run each:

| setting | hero: mean / p99 / GPU | garden: mean / p99 / GPU |
|---|---|---|
| none | 20.32 / 26.65 / 17.93 | 21.10 / 35.98 / 20.63 |
| `OPENGLCONTEXT_SAMPLE_LIGHTS_SHARE=2` | 20.32 / 25.61 / 17.14 | 21.11 / 30.73 / 20.70 |
| `OPENGLCONTEXT_RAY_REFLECTION_SHARE=2` | 20.12 / 25.76 / 16.66 | 20.17 / 30.76 / 19.63 |
| `OPENGLCONTEXT_FOG_HALO_LIGHTS=4` | 20.19 / 26.26 / 18.14 | 21.00 / 31.15 / 20.56 |
| those three | 20.03 / 25.89 / 15.38 | 20.21 / 32.66 / 19.72 |
| `OPENGLCONTEXT_RAY_MASK_LIGHTS=8` | 20.52 / 26.07 / 18.34 | 21.33 / 33.16 / 20.91 |
| `OPENGLCONTEXT_RAY_ALPHA=coarse` | 20.56 / 27.08 / 18.29 | 19.45 / 30.21 / 18.89 |

On the hero the frame's mean moves little as the GPU's time falls: with the three options the GPU takes 15.4 ms, the CPU 15.6 and the frame 20.0.

## Meshes of one transform traced as one structure (branch vk-gpu7)

A ray goes into the bottom level structure of every instance whose box it crosses.  The showcase places a tree as several meshes (leaves,
bark, trunk) at one transform, and a town block as many meshes at one transform, so a ray went through several overlapping structures.
`passes/rayjoin.py` groups the placements that have one transform, mask and alpha mode, by cell (256 units) and up to 262,144 triangles,
and the device builds one structure with a geometry for each (`JoinedRayGeometry`).  A hit's record is the instance's index plus the
geometry index.  It is on by default; `OPENGLCONTEXT_RAY_JOIN=0` turns it off.

### Walks

Radeon 8060S, 3840 by 2160 from 1080p with the ray options on, 30 second walks, `f5911e9f` against the branch, one run each, alternated.
Frame mean / p99 / GPU mean, ms.

| path | before | after |
|---|---|---|
| garden | 21.35 / 32.04 / 20.38 | 18.40 / 31.40 / 17.32 |
| quay | 20.93 / 26.23 / 18.64 | 18.39 / 22.36 / 16.39 |
| underpass | 19.12 / 22.18 / 17.48 | 17.56 / 21.39 / 14.97 |
| hero | 19.60 / 25.62 / 18.00 | 19.28 / 26.58 / 15.82 |
| hero with GI | 22.65 / 30.02 / 20.85 | 20.94 / 28.74 / 17.92 |

Two earlier rounds with joining agree on the GPU's time within 1 ms.  Their p99 moved by up to 5 ms between runs of the same code, as
another session loaded the machine.

The options on the garden, one run each:

| setting | frame mean / p99 / GPU mean |
|---|---|
| none | 18.40 / 31.40 / 17.32 |
| `OPENGLCONTEXT_RAY_REFLECTION_SHARE=2` | 17.55 / 31.09 / 16.40 |
| `OPENGLCONTEXT_RAY_ALPHA=coarse` | 17.21 / 30.33 / 15.92 |
| both | 16.69 / 30.52 / 15.08 |

### Passes

Radeon 8060S, the same size and options, `scripts/gpu_pass_profile.py`, `f5911e9f` against `6b4c613d`, ms.

| pass | garden | quay | underpass | hero |
|---|---|---|---|---|
| GI trace | 3.64 to 2.68 | 2.78 to 1.94 | 3.03 to 2.17 | |
| water trace | | 3.82 to 2.88 | 0.96 to 0.78 | |
| shadow mask | 2.97 to 2.43 | 1.74 to 1.22 | 1.63 to 1.31 | 0.88 to 0.52 |
| ray reflections | 2.65 to 1.89 | 1.15 to 0.81 | 1.61 to 1.17 | 2.75 to 1.95 |
| sampled shadows | | | | 1.93 to 1.19 |
| GI cache | 1.08 to 0.77 | 0.82 to 0.54 | 0.79 to 0.56 | |
| fog inject | 0.99 to 0.73 | 0.71 to 0.50 | 0.61 to 0.49 | |
| ray occlusion | 0.47 to 0.34 | 0.40 to 0.32 | 0.36 to 0.33 | 0.45 to 0.29 |
| water G-buffer | | 0.84 to 0.61 | 0.74 to 0.53 | |
| every pass | 19.54 to 16.60 | 19.68 to 16.17 | 17.19 to 14.81 | 17.96 to 15.67 |

### The picture

Settled 1920 by 1080 stills, mean difference in 8-bit levels, with the difference between two runs of `f5911e9f` beside it.

| view | joined against not | two runs of the same code | pixels over 8 levels, joined |
|---|---|---|---|
| garden | 0.005 | 0.025 | 0.000% |
| quay | 0.083 | 0.025 | 0.143% |
| underpass | 0.044 | 0.132 | 0.016% |
| hero | 0.017 | 0.011 | 0.005% |

The quay's differences are in the water's reflection of the far bank's palm leaves.  A ray tests three masked candidates and takes the
next as opaque, and one structure offers the leaf cards in another order than several do.

### What it costs

The structures of the meshes by themselves are kept beside the joined ones.  Bottom level structures: garden 314 MB to 476 MB, quay
549 MB to 981 MB, hero 279 MB to 532 MB.

The CPU's frame is unchanged where the placed set holds still (the quay's walk: `FrameRays.update` 1.1 ms with joining, 1.2 without).
On the garden's walk the set of moving meshes changes about 18 times in 30 seconds, and making its columns takes about 6 ms in place of
3.6.  A set is made once more when the joined structures it wants are all built.  Making it again after each frame that built some took 8
frames of 10 to 14 ms in 30 seconds, and the walk's p99 was 32.9 ms against 31.7 without joining (three runs of each).

### Tried and left out

- Opaque and masked meshes of one transform in one structure, each geometry with its own opaque flag, the opaque ones in both the exact
  instance and the thinned one.  Garden, every pass, 16.69 and 16.71 to 16.44 and 16.64; quay 16.54 to 16.75.
- Culling a work group's lights before `light_select` scans them.  The pass on the Radeon's hero takes 1.05 ms with it and 1.09 without.
- `RADV_PERFTEST=cswave32`: no change.

### What is left

- The shadow rays' alpha test.  With every leaf card opaque the garden's shadow mask takes 0.99 ms in place of 2.32, so about 1.3 ms of
  it is the test.  `OPENGLCONTEXT_RAY_ALPHA=coarse` takes 1.4 ms off the garden and changes the picture by 8.8 mean levels.
- The garden at 17.3 ms and the hero with GI at 17.9 are the furthest from 15.
- The temporal resolve, 1.05 ms at 3840 by 2160, as a compute pass that reads each texel of the neighbourhood once.  Not tried.
- Releasing a part's own structure once the joined one is built, for the memory.  A part traced by itself again would need it built again.

## The temporal resolve as a compute pass, and compacted structures (branch vk-gpu8)

Starting point: `6f2881af` (vk-round12).  Radeon 8060S, 3840 by 2160 from 1080p, every ray option on, `OPENGLCONTEXT_QUALITY_LADDER=0`.
The target was 15 ms of GPU time: garden 2 ms, hero with GI 3 ms and quay 1.5 ms to find.  This branch finds 0.3 to 0.4 ms in each and takes 30%
off the bottom level structures' memory.  The rest of the way is not found yet.

### What landed

- The temporal resolve is a compute pass on a SPIR-V device (`taa_compute.slang`, arithmetic shared with the draw in `_taa.slang`).  A
  group of 8 by 8 pixels reads its scene colour and depth, with a border of two texels, into group shared memory once.  The resolve is
  the same arithmetic as the draw's; the history differs from it by 0 or 1 level of 255 in a few texels.
- The same pass writes the bloom's bright pass: the glow target is half the size, each of its texels is the mean of a 2 by 2 square of the
  resolved picture, and the threads of the even rows and columns write it from group shared memory.  The bright draw does not run.
- Bottom level structures that are built once are built with `ALLOW_COMPACTION`, their compacted sizes are asked for in the uploads of the
  frame after the build, and `RayScene.compact()` copies each into a structure of that size once the answer has run.  The top level
  structure, the block and column caches and the joined structures' lists are renamed to the copies, and the top level structure is built
  again in place (`tests/unit/backends/vulkan/test_vulkan_ray_queries.py`).

### Passes

`scripts/gpu_pass_profile.py`, ms, `6f2881af` against the branch.

| pass | garden | hero GI | quay |
|---|---|---|---|
| temporal resolve | 1.05 to 1.09 | 1.09 to 1.17 | 1.05 to 1.09 |
| bloom bright | 0.39 to 0 | 0.36 to 0 | 0.38 to 0 |
| bloom blur | 0.29 to 0.33 | 0.28 to 0.32 | 0.27 to 0.31 |
| bloom composite | 0.27 to 0.42 | 0.25 to 0.39 | 0.26 to 0.43 |
| resolve and bloom together | 2.00 to 1.84 | 1.98 to 1.87 | 1.96 to 1.83 |
| GI trace | 2.67 to 2.58 | 1.15 to 1.11 | 1.97 to 1.92 |
| shadow mask | 2.46 to 2.35 | 0.50 to 0.53 | 1.29 to 1.21 |
| ray reflections | 1.86 to 1.77 | 1.97 to 1.88 | 0.81 to 0.79 |
| water trace | | | 2.96 to 2.90 |
| every pass (GPU mean) | 16.61 to 16.18 | 18.13 to 17.75 | 16.52 to 16.15 |

The composite takes 0.14 to 0.17 ms longer where the bright pass is not drawn before it.  It does not follow the glow target's usage: giving
the bright pass a storage target of its own, so that the textures the composite reads are render targets only, leaves it at 0.42.  The
ray passes are 2 to 3 per cent faster over the compacted structures.

### Walks

30 second walks after 20 seconds of settling, `6f2881af` twice (the second run is the noise) and the branch.  Frame mean / p99 / GPU mean, ms.

| path | before | before again | after |
|---|---|---|---|
| garden | 18.06 / 30.41 / 17.06 | 18.10 / 30.12 / 17.12 | 17.74 / 30.34 / 16.72 |
| hero GI | 18.85 / 20.39 / 18.00 | 18.80 / 20.77 / 17.96 | 18.61 / 20.61 / 17.78 |
| quay | 17.46 / 20.10 / 16.54 | 17.32 / 20.51 / 16.38 | 17.19 / 19.83 / 16.26 |
| hero | 16.85 / 19.18 / 15.94 | 16.81 / 19.20 / 15.84 | 16.66 / 19.01 / 15.74 |
| underpass | 16.27 / 19.09 / 14.80 | 16.30 / 18.69 / 14.72 | 16.16 / 18.69 / 14.76 |

The GPU mean falls by 0.3 to 0.4 ms on garden, hero GI, quay and hero, and does not move on the underpass.  The garden's p99 of 30 ms is single frames of 40 to 55 ms (13 of them in 30 seconds) whose GPU time is
normal; they are the same before and after.

### The picture

Settled 1920 by 1080 stills, mean difference in 8-bit levels and pixels over 8 levels, with two runs of `6f2881af` against each other beside the
branch against the first.

| view | two runs of the base | branch against base |
|---|---|---|
| garden | 0.043 / 0.000% | 0.004 / 0.000% |
| quay | 0.024 / 0.002% | 0.029 / 0.002% |
| hero | 0.015 / 0.003% | 0.010 / 0.002% |
| hero GI | 0.022 / 0.004% | 0.021 / 0.003% |
| underpass | 0.039 / 0.001% | 0.012 / 0.001% |

The branch's differences are inside the difference between two runs of the base.

### Memory

Bottom level structures of a settled still, MB: garden 458 to 317, quay 875 to 616, hero 413 to 296.  The meshes by themselves
(garden 314 to 220, quay 490 to 353) and the joined structures (garden 144 to 97, quay 386 to 263) both shrink by about 30%, which is what
the joining added.  Device memory in use falls by 141 MB (garden), 215 MB (quay) and 134 MB (hero).

### The device loss

One settled still of the garden on the branch ended in `VK_ERROR_DEVICE_LOST`: `radv: GPUVM fault detected at
address 0x8001101000`, a read by the scalar data cache, preceded by `The CS has been cancelled because the context is lost. This context is
innocent.`  RADV prints that line for a context that did not cause the reset; other sessions' processes draw on this GPU without the lock
(a `proxy.py` was running when the runs were checked).  The same still afterwards ran 4 times with the validation layer (no messages), 4 times without it, and every walk and
still above ran clean; the structure lifetimes are checked in `tests/unit/backends/vulkan/test_vulkan_ray_queries.py` under `OPENGLCONTEXT_VULKAN_AUDIT=1`
and `=serial`.  The loss is not reproduced and is not attributed to the branch's code.

### Tried and left out

- Dropping the per-part structures that joined structures replaced.  A joined structure is made again when its cell changes, and the
  parts are traced one by one until it is; a part without a structure would be missing from the picture for those frames.
- The bloom's two blurs as compute passes with the 21 weight kernel in group shared memory: 0.41 ms against the draws' 0.30 on the garden.
- The global illumination cache's compute passes overlapped with the frame's graphics: 0.1 to 0.15 ms on the garden and the hero with
  GI, for barrier changes in the passes between.
- Motion into the lit pass as an 8th attachment (Vulkan, where `max_color_attachments` allows).  The motion pass takes 0.32 ms on the garden
  and 0.12 to 0.13 ms on hero GI and quay, for a change in every pipeline of the lit pass that also moves the previous frame's matrices
  into the lit pass's vertex stage.  Under 0.2 ms in three of the four paths, so it was left.

### What is left

- The three apply passes of the screen-space options (`ssr_apply`, `ao_apply`, `ssgi_apply`, 0.22 to 0.29 ms each on hero GI) each read and
  write the lit colour at 1080p; one pass that applies all three saves two reads and two writes.
- The lit pass (4.7 ms on hero GI) and the shadow mask's alpha test (1.3 ms on the garden) are as the sections above describe them.
- Single frames of 30 to 60 ms in every walk, with normal GPU time.  On hero GI over 60 seconds: 58 to 62 ms frames at the three wraps of the
  20 second path, and nine of 30 to 44 ms elsewhere.  No structure is built in any of them.

## The cost of the emissive lights (branch vk-lights)

The hero path with `emissiveLights` on has 411 lights from glowing shapes besides the scene's own.  Radeon 8060S, 3840 by 2160 from 1080p, full
quality (`OPENGLCONTEXT_QUALITY_LADDER=0`), GPU ms a frame, mean of a 30 s walk:

| | GPU mean |
|---|---|
| all 411 lights | 15.94 |
| `--no-emissive` | 13.32 |

On the RTX 3060 Ti another agent measured the hero at 17.79 ms of GPU time, and 12.36 without the emissive lights.

### The cost does not follow the number of lights

Lights kept, strongest by power first (`LIGHTS_KEEP`), and lights under a power left out (`LIGHTS_MINPOWER`):

| lights | GPU mean | note |
|---|---|---|
| 411 | 15.94 | |
| 200 | 15.57 | |
| 163 (power 0.4 and over) | 15.69 | 248 lights dropped |
| 100 | 15.12 | |

348 of the 411 lights carry under 1% of the strongest light's power, and dropping 248 of them takes 0.25 ms of the 2.64 the emissive lights cost.
Runs of one tree at the same settings differ by 0.1 to 0.5 ms on this machine (a load of 7 and the CPU's use of the shared memory).

Every rule that removes or merges lights changes the picture by more than the noise of two runs.  Settled stills at 1280 by 720 on the software
Vulkan device against a first still of the base tree; two stills of the base tree differ by 0.030 mean levels and 0.007% of pixels over 8 levels on
the hero, 0.003 and 0.000% on the canopy:

| rule | lights | hero: mean levels, pixels over 8 | canopy |
|---|---|---|---|
| power under 0.05 dropped | 311 | 0.29, 0.63% | 0.18, 0.23% |
| power under 0.2 dropped | | 0.60, 1.8% | 0.80, 2.5% |
| power under 0.4 dropped | 163 | 0.62, 1.9% | 2.0, 4.6% |
| reach under 12 m dropped | 269 | 0.56, 1.65% | 0.77, 2.4% |
| reach under 20 m dropped | | 0.61, 1.8% | 1.86, 3.5% |
| a part to at most 0.03 of the shape's reach | | 1.9, 8.8% | 3.9, 28% |
| a part to at most 0.05 of the shape's reach | 164 | 5.6, 43% | 5.4, 36% |

A footprint test of each light against the view does not separate them: every light reaches at least 100 pixels at 1080p.

### Where the time goes

Per-pass profile of the hero (`gpuprofshowcase.py`; its units sum to 5.4 for a frame the benchmark measures at 16, so ratios carry over and the
values do not):

| | lit pass | rays of the reflections | sampled shadows | light selection | fog | frame |
|---|---|---|---|---|---|---|
| all lights | 1.86 | 0.64 | 0.41 | 0.38 | 0.24 | 5.44 |
| `--no-emissive` | 1.16 | 0.59 | 0.33 | 0.35 | 0.19 | 4.55 |

The lit pass is three quarters of the difference.  Switches in the lit pass, on the hero:

| | lit pass |
|---|---|
| nothing switched | 1.86 |
| the selected lights not shaded (a floor of 1 on the share of a pixel's light) | 1.69 |
| no light loop for the selected pixels | 1.55 |
| no light loop and no read of the blocks' records | 0.64 |
| lights not sampled (`Emitters.rows(sampled=False)`) | 1.83 |
| lights of a source radius of 1 mm | 1.85 |

Shading the 12 selected lights is 0.17 of it.  The records are read for each pixel from the four blocks about it, weighed by the nearness of their
surface to the pixel's, and a pixel for which all four weigh less than 1e-4 (the four blocks lie at least a quarter of the pixel's distance
nearer or farther) walks every light of its tile.  Those are the pixels of lines a pixel or two wide: the lattice of the tower, the wires and
the poles, the edges of the palm fronds.  Each pays for the tile's list, and a work group of 64 pixels pays for the longest.  Taking the nearest block's
record for them, `sampleLightsNearest`, takes the lit pass from 1.86 to 1.33 against 1.16 for a frame without the emissive lights.

Reading the records four words at a time and leaving out the far side's irradiance for a surface that lets no light through: 1.87, no change.

### What `sampleLightsNearest` costs

Hero path, GPU ms a frame, mean of a 30 s walk, two runs of each alternated in one hold of the benchmark lock (a load of 7 to 8 from other work, the
GPU's busy reading 33 to 35 during a hero run and 2 to 3 after it, and 51 to 54 during the runs of the other three paths):

| path | off | on |
|---|---|---|
| hero | 16.23, 16.20 | 14.94, 15.03 |
| hero with GI | 18.62, 18.84 | 17.55, 17.51 |
| quay | 16.81 | 16.82 |
| underpass | 15.25 | 15.34 |
| garden | 17.41 | 17.47 |

Frame times of the hero: 17.06 and 16.94 ms off, 15.93 and 15.84 on.  The hero's emissive lights cost 2.6 ms of GPU time here, and the option takes 1.2 ms of it.

Once the machine was quiet (a load of 0.5 to 1.2, the busy reading 38 to 40 during a run and 1 to 2 after it), two runs of each of the hero: GPU mean
15.73 and 15.65 ms off, 14.48 and 14.36 on, a frame mean of 16.95 ms in all four (the window presents at 60 Hz).

Settled stills at 1280 by 720 on the software Vulkan device, the mean level difference and the share of pixels over 8 levels against the
first still of the base tree (two stills of the base tree in the brackets):

| view | on | base twice |
|---|---|---|
| hero | 0.063, 0.126% | 0.030, 0.007% |
| hero with GI | 0.045, 0.122% | 0.003, 0.001% |
| underpass | 0.043, 0.001% | 0.045, 0.001% |
| quay | 0.036, 0.001% | 0.043, 0.001% |
| garden | 0.010, 0.000% | 0.020, 0.000% |
| station canopy, close | 0.005, 0.002% | 0.003, 0.000% |
| station edge, close | 0.006, 0.002% | 0.010, 0.000% |

The differences are on the lines described above: a pixel there is lit by the lights chosen for the surface behind it and not by its own tile's lights, up
to 142 levels on one pixel of the hero; 0.021% of the hero's pixels differ by more than 30 levels, where two stills of the base tree differ by 0.001%.  The option is off
by default for that reason.

### Tried and left out

- A floor on the share of a pixel's light a selected light must carry to be shaded of its own, in `light_select.slang` (an experiment, no option).  A floor of 1/128 changes
  no still (hero 0.037 mean levels and 0.011% over 8) and the hero takes 16.09 and 16.22 ms of GPU time with it off and on; a floor of 1 takes the lit
  pass from 1.86 to 1.69.
- Capping the parts of a shape by its reach, and dropping the shapes whose reach is under a number of metres (the table above).
- Reading the records as vectors.

### What is left

- The rounds of the lit pass's loop for the selected pixels are 32 tests of the own-ray lights' bits and 12 record slots; 0.14 of the lit pass is the
  rounds that name no light.  Iterating the set bits and the slots that hold a light is a change that gives the same picture.
- A pixel that no block shows could be given a record of its own from a short scan of its tile, as `light_select` makes one for a block, in place of
  the nearest block's.  The lit shader would hold a second selection's registers.
- The sampled shadows take 0.08 and the reflections' traces 0.05 more with the emissive lights, and the fog 0.05.
