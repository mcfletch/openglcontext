# GPU time of the Vulkan frame

**Status:** in progress on branches `vk-gpu-lit`, `vk-gpu-rays` and `vk-gpu3`, started 2026-12-08.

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
  the last of them in a pass before it and the rest in a pass after (`encode_mirror_view`).  It is covered by `tests/unit/test_vulkan_mirror_depth.py`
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
shaded with the lights of the hit.  What it needs is the light selection the lit pass has (the strongest few and a chosen few, traced) in place of the walk.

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
- The water pass of the bridge paths wants the lit pass's selection of lights: 5 to 17 ms.
- The lit pass's helper lanes (37.5%) are 2.3 ms at most, and shrink with the levels of detail, not with a change to the pass.

## The shadow maps

With the shadows traced the maps hold the shapes rays do not meet (posed figures, and shapes with `visibleToRays` false that no `RayProxy` casts for).  Their passes take 0.30 to 0.36 ms of the hero's frame
before `vk-shadows` (10.3 passes of 1024 by 1024) and 0.11 ms after (1.7), and 0.15 to 0.22 ms of the garden's and the bridge's (three cascades of 2048 by 2048, drawn every frame, unchanged), so the maps are
not where the GPU's frame goes; the CPU's cost of planning and recording them was 7 to 11 ms in the hero and is 5 to 7 (`rust-engine.md`, "Shadow maps of a traced frame").
