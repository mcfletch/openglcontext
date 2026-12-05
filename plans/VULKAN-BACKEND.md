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

## Direction, set 2026-12-05

The engine aims at AAA rendering quality, with many features beyond what it has
now. Vulkan, with ray tracing and current GPU features, is likely to become the
default target. OpenGL/GLSL or WebGPU stay as fallbacks, for macOS in
particular.

Proposed from that, not yet agreed:

- The fallbacks keep the current feature set. A new feature lands on Vulkan
  first, and the parity scenes hold what the APIs share.
- WebGPU, on Metal, is the stronger macOS fallback: macOS OpenGL stops at 4.1,
  which has no compute shaders.
- The Vulkan renderer grows its own pass and its own interface where
  `render.device.Device`, shaped by WebGPU, has no place for a feature: bindless
  resources, indirect draw counts, ray queries, several queues, finer barriers.
  `WebGPUPass` stays the fallback and the reference picture.

Order of work:

1. A window with a swapchain, and frames in flight. A default target needs both.
2. Memory suballocation, and barriers from declared pass inputs and outputs.
3. The shader language, settled before new shaders are written (below).
4. GPU-driven drawing. 2,000 distinct boxes take 52 ms a frame, which per-object
   Python work is the likely cause of; profile before designing. It is the item
   WebGPU and GL 4.3 or later would gain from too: one layout of instance and
   material tables, a culling shader in Slang for WebGPU and Vulkan and in GLSL
   for GL, and submission per API. macOS GL (4.1) has no compute.
5. Ray-traced shadows, reflections and global illumination over the raster frame.
6. What users install: a PyOpenGL release with `OpenGL.vk` and its `.pyi` stubs,
   and the shader compiler or its built output.

## Shader language, under consideration

Probed 2026-12-05 with `naga` 29.0.3 and `slangc` 2026.12 on small shaders.

| need | WGSL through naga | Slang |
|---|---|---|
| ray queries in a raster shader | valid SPIR-V | not probed |
| ray tracing pipeline to SPIR-V | refused by validation (wgpu's changelog lists SPIR-V output in 30.0.0) | valid SPIR-V |
| sized binding arrays | valid SPIR-V | not probed |
| buffer device addresses | WGSL has no pointer from an address | not probed |
| WGSL output | | accepted by naga; `override` constants carried; comparison sampling needs the `DepthTexture*` types |
| GLSL output | | `#version 450` only: a `glsl_330` profile is upgraded |

The Vulkan device takes SPIR-V from any source, so a Vulkan-only pass is not
held to WGSL: the tracer's shaders are GLSL. The limit applies to a Vulkan-only
feature added inside a shader the raster pass shares with WebGPU.

Slang would suit WebGPU and Vulkan, replacing the 6,600 lines of WGSL, with the
GL family's GLSL (8,100 lines) still written by hand, where it is also what a
reader learning GLSL reads. It would revisit "two hand-written sources" in
`RENDERING-BACKENDS.md` only as to which the second one is. To settle before
porting: the shaders composed at run time (`volumewgsl.py`, the `conditioned`
defines), whether the compiler runs for users or its output ships built, and how
readable a compile error is. A first port of one self-contained pass, held by
the parity cases, would answer them.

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
