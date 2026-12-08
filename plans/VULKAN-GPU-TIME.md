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

## Left for 16.6 ms

On this machine the hero's frame with the global illumination off is 30 ms of GPU time.  Of it 17 ms are the passes of the ray queries (the
traces of the reflections and of the occlusion, the sampled shadows, the shadow mask and the resolves), which this plan does not change; the passes
here are 13 ms, the lit pass 6.4 and everything else 1.0 or less.  A frame of 16.6 ms needs the two halves together at 16.6: the ray passes cut by
half and the lit pass to about 4.  The levers the lit pass has are the number of lights with a ray of their own (`OWN_RAYS`, 8: 1.2 ms for 4 fewer),
`SELECT_TOP` and `SELECT_PICKS` (8 and 4: the lights shaded in full for each pixel, about 0.3 ms a light) and `sampleLightsFrom` (24), each at a cost
in the picture; and the fragments: the hero's 685,000 triangles cover 2.07 million pixels, 3 each, so most quads of 4 invocations are shared
by two triangles or leave lanes idle, which the geometry's levels of detail shrink.
