# GPU time of the Vulkan frame

**Status:** in progress on branch `vk-gpu-lit`, started 2026-12-08.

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

## The shadow maps

With the shadows traced the maps hold the shapes rays do not meet (posed figures, and shapes with `visibleToRays` false that no `RayProxy` casts for).  Their passes take 0.30 to 0.36 ms of the hero's frame
before `vk-shadows` (10.3 passes of 1024 by 1024) and 0.11 ms after (1.7), and 0.15 to 0.22 ms of the garden's and the bridge's (three cascades of 2048 by 2048, drawn every frame, unchanged), so the maps are
not where the GPU's frame goes; the CPU's cost of planning and recording them was 7 to 11 ms in the hero and is 5 to 7 (`rust-engine.md`, "Shadow maps of a traced frame").
