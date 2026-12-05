# A native Vulkan backend

**Status:** spike on branch `vk-spike`, 2026-12-05. Not merged. It needs the
PyOpenGL branch of the same name, which adds `OpenGL.vk`
(`pyopengl/plans/VULKAN.md`), and `naga`. User documentation is
`docs/vulkan.rst`.

**Goal:** the engine uses what Vulkan has and the other APIs lack, ray tracing
first, through a binding generated from the Khronos registry.

This is the evidence phase 9 of `RENDERING-BACKENDS.md` asked for on Python
bindings: `OpenGL.vk`'s C implementation records a command-buffer call in 44 to
124 ns on the development machine.

## What the spike holds

| part | where |
|---|---|
| backend object, registered as `vulkan` | `backends/vulkan/__init__.py` |
| `Device` interface over Vulkan 1.3 | `backends/vulkan/device.py`, `formats.py` |
| WGSL and GLSL to SPIR-V | `backends/vulkan/shaders.py` |
| acceleration structures and the tracing pipeline | `backends/vulkan/raytracing.py`, `shaders/vulkan/` |
| the scenegraph drawn by tracing | `passes/vulkanraytracepass.py` |
| offscreen window system | `windowsystem/vulkan.py`, `devicewindow.py` |
| demo | `oglc-raytrace` (`bin/raytrace_demo.py`) |
| tests | `tests/unit/test_vulkan_device.py`, `test_vulkan_raytracing.py`, `test_vulkan_parity.py`, `test_vulkan_without_wgpu.py`, the device conformance cases |

## Decisions

- **The raster pass is the WebGPU one.** `WebGPUPass` draws through the device
  interface alone, so a Vulkan context runs it with the same WGSL, translated
  to SPIR-V as each pipeline is made. This keeps two hand-written shader sets
  (`RENDERING-BACKENDS.md`) and adds none.
- **naga translates**, run as a program. It is the translator wgpu uses, and
  version 29.0.3 matches `wgpu` 0.33.0. A translation takes about 20 ms for the
  lit surface and is kept for the process.
- **Ray tracing is an option of the context** (`rayTracing`), with its own GLSL
  shaders, shipped as SPIR-V.
- **Synchronisation is coarse**: a full barrier between uses, textures resting
  in one layout, and `submit` waiting.

## Measured, 2026-12-05

Parity against desktop GL on llvmpipe and lavapipe with the validation layer:
all 447 cases of `test_vulkan_parity.py` pass at the WebGPU tolerances. On the
Radeon 8060S the same cases give the same 31 failures on Vulkan and on WebGPU,
whose tolerances were calibrated on the software rasterisers.

The WebGPU frame tests run with their device replaced by a `VulkanDevice` (a
scratch pytest plugin) fail only where they read `wgpu` internals, expect a
refusal WebGPU makes and Vulkan does not, or use `wgpu`'s adapters, surfaces
and device loss.

Frame times at 1920x1080 are in `docs/vulkan.rst`. Vulkan's pictures of those
four scenes equal WebGPU's pixel for pixel. Desktop GL's picture of
`pyopenglchapel.wrl` differs from both, on 25% of its pixels by more than 2.

Ray tracing, `oglc-raytrace` at 1280x720, one run each, not under the benchmark
lock: the demo scene (5 instances, 1,336 triangles, 2 lights) takes 11 ms for
the first frame and 1 ms for the next; `tests/gallery/gallery.glb` (275
instances, 2.1 million triangles, 1 light) 50 ms and 21 ms.

## Open

- Frames in flight. `submit` waits, so a program drawing back to back loses the
  overlap of CPU and GPU: `gallery.glb` takes 4.5 ms a frame on Vulkan and
  2.7 ms on WebGPU. It needs buffer and texture writes staged behind the frames
  in flight, and destruction held until their fences signal.
- A window: surface and swapchain as a `render.device.Surface`, which
  `webgpupresent.py` already presents through.
- naga for users: a wheel carrying the translator, or SPIR-V built with the
  package for every shader the pass composes.
- The WebGPU suite run against Vulkan in the repository, not by a scratch
  plugin: the tests that read `wgpu` internals need a device-neutral read-back.
- The chapel difference between desktop GL and the device pass.
- Textures, vertex colours, transparency, fog and environment light in the
  tracer; skinned and deforming meshes (acceleration structure refits).
- Per-frame cost of the tracer on large scenes: it walks the scenegraph and
  asks each geometry for its arrays every frame.
- Memory suballocation.
- A hybrid: traced shadows or reflections over a raster frame.
- The `pyproject.toml` floor on PyOpenGL waits for a PyOpenGL release with
  `OpenGL.vk`.
