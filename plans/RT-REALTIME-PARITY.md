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

## Features

From the article, as this engine would have them.  Its numbers are the
author's estimates unless he names a source.

| feature | the article | here | status |
|---|---|---|---|
| Temporal upscaling | 1440p rendered, 4K shown | `temporalAA='taau'` | to be measured and checked with the ray features |
| Traced shadows once a pixel | shadow rays on PS5 Pro, sun and local lights | shadow pass after a prepass | done 2026-12-06 |
| Soft shadows from finite emitters, denoised | contact-sharp, softening with distance | one jittered ray to the sun's disc or a lamp's radius, filtered and accumulated | open |
| Ray-traced global illumination | about a ray for a quarter to half the pixels; screen first, then the ray scene; simple hit shading; a world cache for further bounces; denoised, accumulated, upsampled | `rayTracedGI` | open |
| Reflections | screen-space first, rays for the rest, low resolution, simpler scene, own denoiser | `rayTracedReflections` has the hybrid and the filter | denoiser for rough surfaces open |
| Ambient occlusion | part of the GI | one ray a pixel at half resolution, accumulated | done; folds into GI |
| Volumetric fog and light shafts | a 160x88x64 camera grid to 160 m, half-resolution march beyond, local lights in it | none | open |
| Coloured shadows through glass | all consoles but Series S | rays treat glass as opaque or absent | open |
| Skinned characters in the ray scene, refitted | in the BVH, refit as they move | shadow maps only | open |
| Clustered local lights | lights assigned to tiles or clusters | 8 lights a frame | open |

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
