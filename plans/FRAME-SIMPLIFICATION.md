# Simplifications of the Vulkan frame

**Status:** notes written 2026-12-08 with the rendering guide on branch `docs-passes`. Notes 2, 5, 8 and 10 are made on branch `vk-gpu4`
(`VULKAN-GPU-TIME.md`, "Waves, tile depths and the prepass's fragments"), and note 1 on branch `vk-gpu6` ("Lights five to eight in the shadow mask").

## Goal

The pass graph of one frame of the device pass (`docs/guide/frame.rst`, drawn from `docs/guide/frame-passes.json`) has 47 passes with the bounce
light on. Some are mergeable, some write what nothing reads, some cost more to record than to run. This plan lists them with an estimate of each
saving, in priority order, so a pass can be taken up when its frame budget matters. The reasoning and the code locations of each note are in
`docs/guide/simplifications.rst`.

## Method

A saving in GPU time is a measured pass time from `VULKAN-GPU-TIME.md` (hero path, 3840 by 2160 from 1080p, Radeon 8060S, 2026-12-08) or arithmetic on the sizes
(RGBA16F at 1920 by 1080 is 16.6 MB, about 0.07 ms to read or write at 250 GB/s). A saving in CPU time is 45 microseconds a pass recorded. Every figure is a
bound; the change has not been made.

## Notes, in priority order

| # | Note | Saving | Exact | Cheap |
|---|------|--------|-------|-------|
| 1 | Lights five to eight of the own-ray set are traced in the lit pass; the mask has four channels | up to 1.2 ms | no | no |
| 2 | Tile lists have no depth range | 0.3 to 0.7 ms | yes | no |
| 3 | Reflections, bounce light and occlusion each apply to the full-size colour | 0.2 to 0.4 ms, 0.1 ms CPU | yes | no |
| 4 | The irradiance cache traces every probe whether or not it was read | 0.4 to 0.9 ms | no | no |
| 5 | The prepass runs the material for draws that cannot discard | up to 0.5 ms | yes | yes |
| 6 | The sampled shadows' filter is four render passes | 0.1 to 0.35 ms, 0.14 ms CPU | yes | no |
| 7 | Each fog cell reads the surface depth sixteen times | up to 0.55 ms | yes | yes |
| 8 | The motion pass shades before it shifts | up to 0.2 ms | yes | yes |
| 9 | Ambient light is RGBA16F with an unused alpha | 0.1 ms | no | no |
| 10 | The bounce light builds the whole depth pyramid and reads level 0 of the one before | 0.05 ms, 0.36 ms CPU | yes | yes |
| 11 | The apply passes write a second output only the occlusion reads | 0.07 to 0.15 ms with occlusion off | yes | yes |
| 12 | Two weighted runs of blended surfaces and their composites, split by the rain | up to 0.1 ms | no | no |
| 13 | Nine reduce passes for the depth pyramid | 0.4 ms CPU | yes | no |

The cheap and exact notes are 5, 7, 8, 10 and 11. Each is a change inside one pass and one shader that leaves the picture as it is.

## Left as they are

Measured and found to change nothing: the temporal resolve's second `exp`, the lit pass's arithmetic variants and the bloom's bright pass at the pre-upscale
size (`VULKAN-GPU-TIME.md`). Complexity only: the duplicated hash and light-choice logic of `_light_select.slang` and `_ray_shadow.slang`, the near copies in
`ssr_resolve.slang` and `ao_resolve.slang`, and the two settle counters of the bounce light. `OPENGLCONTEXT_INSTANCE_CLUSTER_CULL` does nothing on `api='vulkan'`.

## Open

- Measure notes 5, 7 and 8, the cheap ones, with `scripts/gpu_pass_profile.py` before and after.
- Note 1 needs a profile of the lit pass with the four rays moved to a second mask texture.
