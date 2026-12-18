# The Vulkan quality ladder

Status: planned, 2026-12-18.

## Goal

A context drawing with `api='vulkan'` runs every lighting feature its device supports, and gives
them up only when the GPU has no time for them, in a fixed order, one rung at a time. A
definition can pin the top rung, which turns the ladder off, for a still, a capture or a player
who wants the best picture at any frame rate.

At present every ray-traced and screen-space option defaults off on every API (`emissiveLights`,
`rayTracedShadows`, `rayTracedReflections`, `rayTracedOcclusion`, `rayTracedGI`,
`rayTracedWater`, `bloom`, `shadowsSoft`, the screen-space options), so a Vulkan context draws
the GL raster picture unless the program names each feature.

## Design

- `quality` on `ContextDefinition`: `auto` (the default: the ladder, starting at the top),
  `max` (the top rung, pinned), or the name of a rung (pinned there). Env:
  `OPENGLCONTEXT_QUALITY`.
- The rungs are data, `passes/qualityladder.py`, no GL: an ordered tuple of the option values
  each rung sets, from the full picture down to the GL raster picture. The order gives up first
  what costs most time for the least change in the picture, from the measurements in
  [VULKAN-GPU-TIME.md](VULKAN-GPU-TIME.md): traced GI at half rate, then traced reflections at
  half the pixels, then traced GI off, traced occlusion for the screen-space search, soft
  sampled shadows for the shadow maps, and so on.
- A rung sets only options the device supports (`optionsupport.unavailable`, extended with the
  ray-query and ray-pipeline features of a Vulkan device).
- An option the definition or its environment variable sets explicitly is the program's
  choice: the ladder neither sets nor drops it. The ladder governs only what was left to it.
- The governor is a plain object like `DynamicResolution`: it takes the GPU's milliseconds a
  frame (`GpuTimer`) and the target, steps down after `drop_after` readings over the target,
  and up after `raise_after` readings at which the rung above is predicted to fit within
  `headroom`. A rung's cost is learnt from the readings at that rung. It runs below dynamic
  resolution: the render scale falls first, and a rung is dropped only once the scale is at its
  floor.
- WebGPU takes the same ladder over the options it runs (no ray queries).

## Conformance and tests

- The roster views compare with their baselines under a named rung, never under `auto`: the
  Vulkan view against GL's baselines is the raster rung, and the ray-traced view
  (`oglc-gltf-regression --rays`) is `max`.
- The ladder's logic is tested with a cost model fed to the governor, as `DynamicResolution`
  is; a test holds every rung to options the device reports, and the pin to no change.

## Open

- The order of the rungs below the top three, from measurement in the showcase, garden and
  research scenes.
- Whether `volumetricFog` and `weather` belong on the ladder: they are scene content rather
  than quality, and are left off it here.
