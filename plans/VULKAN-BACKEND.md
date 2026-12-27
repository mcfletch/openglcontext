# A native Vulkan backend

**Status:** spike on branch `vk-spike`, 2026-12-05. Not merged. It needs the
PyOpenGL branch of the same name, which adds `OpenGL.vk`
(`pyopengl/plans/VULKAN.md`). User documentation is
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
| Slang modules to SPIR-V and WGSL; WGSL and GLSL to SPIR-V | `render/slang.py`, `backends/vulkan/shaders.py` |
| shared memory, frames in flight, swapchain | `backends/vulkan/memory.py`, `submission.py`, `surface.py` |
| acceleration structures | `backends/vulkan/acceleration.py` |
| window systems | `windowsystem/vulkan.py`, `vulkanwindow.py`, `devicewindow.py` |
| tests | `tests/unit/test_vulkan_device.py`, `test_vulkan_context.py`, `test_vulkan_parity.py`, `test_vulkan_without_wgpu.py`, the device conformance cases |

## Decisions

- **The raster pass is the WebGPU one.** `WebGPUPass` draws through the device
  interface alone, so a Vulkan context runs it.
- **Slang is the source of the WebGPU and Vulkan shaders** (2026-12-05),
  built to WGSL and SPIR-V in `shaders/compiled` (`render/slang.py`), which is
  not in version control since 2026-12-27: the release and test workflows build it. It replaces the hand-written WGSL of
  `RENDERING-BACKENDS.md`'s two sources; the GL family's GLSL is unchanged.
  The X3D volume shaders, generated at run time, stay WGSL, which naga
  translates on Vulkan.
- **Ray tracing is a set of options of the raster pass** (`rayTracedShadows` and
  the others), by ray query. The separate tracing pipeline of the spike
  (`rayTracing`, `oglc-raytrace`) was removed on 2026-12-27.
- **Frames in flight**: two, with what the host writes meanwhile staged ahead
  of the next submission (`backends/vulkan/submission.py`). Barriers are
  whole-pipeline between uses.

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

1. Done: a window with a swapchain, and frames in flight.
2. Memory suballocation is done; barriers from declared pass inputs and outputs
   are not.
3. Done: Slang.
4. GPU-driven drawing. 2,000 distinct boxes take 52 ms a frame, which per-object
   Python work is the likely cause of; profile before designing. It is the item
   WebGPU and GL 4.3 or later would gain from too: one layout of instance and
   material tables, a culling shader in Slang for WebGPU and Vulkan and in GLSL
   for GL, and submission per API. macOS GL (4.1) has no compute.
5. Ray-traced shadows, reflections and global illumination over the raster frame.
6. What users install: a PyOpenGL release with `OpenGL.vk` and its `.pyi` stubs,
   and the shader compiler or its built output.

## Shader language: what slangc 2026.12 needed

- `SV_InstanceID` and `SV_VertexID` subtract the base on Vulkan and not on
  WebGPU: the modules use the `SV_Vulkan*` forms.
- WGSL output of a negated vector loses the parentheses of its operand;
  `render/slang.py` puts them back (`_whole_negations`).
- There is no spelling for an invariant position, so a module that asks
  (`// invariant: position`) has it added to the output.
- SPIR-V is built with `-O0`, without which a few pictures differed from
  WebGPU's by a level.
- GLSL output is `#version 450` only.

## Trying the branch on another machine

Both repositories have a `vk-spike` branch. Python 3.12, a current graphics
driver (it carries the Vulkan loader), git, and on Windows the Visual Studio
C++ Build Tools, which compile PyOpenGL's C dispatch. In PowerShell:

```powershell
py -3.12 -m venv vk
vk\Scripts\Activate.ps1
$env:PYOPENGL_REQUIRE_C_DISPATCH = "1"
pip install --pre "PyOpenGL @ git+https://github.com/mcfletch/pyopengl@vk-spike" "PyOpenGL-accelerate @ git+https://github.com/mcfletch/pyopengl@vk-spike#subdirectory=accelerate" "OpenGLContext[webgpu,glfw] @ git+https://github.com/mcfletch/openglcontext@vk-spike"
oglc-forecourt
```

`PYOPENGL_REQUIRE_C_DISPATCH=1` makes the install fail where the C code does
not compile, which would otherwise fall back to ctypes. The window:

```powershell
$env:OPENGLCONTEXT_API = "vulkan"
$env:OPENGLCONTEXT_BACKEND = "glfw"
oglc-view model.glb
```

`OPENGLCONTEXT_VULKAN_VALIDATION=1` with the Vulkan SDK installed reports the
validation layer's errors. The engine's shaders ship built, so no shader
compiler is needed, except to draw X3D volumes on Vulkan, which needs `naga`
(`cargo install naga-cli`). The tests are run from a clone of the branch:
`pytest tests/unit/test_vulkan_device.py tests/unit/test_vulkan_window.py`
(the window test needs `xvfb-run` and is skipped without it).

## Ray features in the raster pass

- Traced shadows (`rayTracedShadows`), done 2026-12-05:
  `passes/webgpurayshadows.py`, `shaders/slang/_lit_rays.slang`.  2026-12-06:
  traced once a pixel in a pass after a G-buffer prepass
  (`rt_shadow_mask.slang`) for a frame of one view; in the `opengl_towns`
  street at 1080p the colour pass fell from 20 ms of the 8060S to 3 ms with 2 ms
  of shadow pass.
- Traced reflections (`rayTracedReflections`), done 2026-12-05:
  `passes/webgpurays.py`, `webgpurayreflections.py`,
  `shaders/slang/rt_reflect.slang`. A hit on screen a frame ago takes that
  frame's colour; any other is shaded from a record per material and a table of
  1,024 textures. A mirror floor in the lab hall matches the view from the
  mirrored camera within a few levels.
- Traced ambient occlusion (`rayTracedOcclusion`), done 2026-12-05:
  `passes/webgpurayocclusion.py`, `shaders/slang/rtao.slang`, `ao_resolve.slang`.
  Where reflections are traced too, occlusion leaves the specular light of rays
  that left the scene.
- Casters rays do not meet (skinned and vertex-moved meshes, lines, layer
  nodes) cast into maps that surfaces read beside their rays.
- Not yet: those meshes in reflections and occlusion (acceleration structures
  refitted from a compute skinning pass), and alpha-masked cut-outs
  (candidate hits).
- For reflections later: a denoiser for rough surfaces (one ray a pixel
  shows grain where a bright lamp is in the lobe), the light probe grid and
  lightmaps at a hit, and a second bounce.
- Not traced yet: soft shadows.

## Large worlds, 2026-12-06

Frames a second on the Radeon 8060S offscreen, mean over a walk; OpenGL is
`develop` with default features, "traced" is all three ray options.  Target set
by the maintainer: traced no worse than about 10% under OpenGL, at least 60.

| walk | OpenGL | Vulkan before | Vulkan | traced before | traced |
|---|---|---|---|---|---|
| town 1080p | 114 | 39 | 72 | 10 | 31 |
| forest 1080p | 120 | 150 | 151 | 79 | 82 |
| forest 4K | 109 | 103 | 104 | 37 | 42 |

Town slowest 1% of frames: OpenGL 30 ms, Vulkan 55 (was 179), traced 237 (was
1,663).

What is left, by what it costs:

- Per-draw Python.  The town draws about 700 times a frame, each recorded from
  Python; OpenGL draws runs from a mesh pool.  Plain Vulkan needs about half its
  CPU time to reach OpenGL, which multi-draw indirect over shared vertex pools
  gives (the groundwork of GPU-driven drawing).
- Traced town frames: the per-frame cost of the ray scene, the G-buffer's draws,
  and mirror views, which trace their shadows as they shade.
- Graphics card time at 4K in the forest: the two half-resolution resolves
  (4 ms) and the corrections (2 ms).  Rendering below the window's size with
  temporal upscaling has not been measured.
- New tiles: buffers are made on the render thread.

## Teardown fault, 2026-12-18

A parallel run of the unit suite (8 workers, the machine loaded by other jobs)
segfaulted twice in `Device.close()`, in the destroy of a shader module or
pipeline, both under `scene_context` exit while an exception propagated.

- Cause: a wait on a submission that ran out after 30 s notes the device lost,
  and `close()` skipped `vkDeviceWaitIdle` for a lost device. The queue was
  slow, not gone, so lavapipe destroyed pipelines, buffers and the command pool
  under running work.
- Reproduction: a long compute dispatch in flight, `note_lost`, `close()`:
  6 of 6 runs fault at 256 groups, about half at 16 and 64. The fix gives 0 of
  45. `TestAFenceThatNeverSignals` in fresh processes, 32 at a time, faulted in
  20 of 480 runs and in 0 of 480 after.
- Fix: `close()` of a lost device waits for its pending submissions another 30 s
  (`Timeline.settle`), returns at once where the driver reports the device gone,
  and leaves the device undestroyed (`VulkanDevice.leaked`) where work is still
  running.
- The crash in the suite itself was not observed again in 25000 tests under
  load, so that it was this path is inferred from the identical frame and the
  exception path of both traces.

## Open

- Barriers per use, in place of whole-pipeline ones.
- A window on macOS (a Metal layer, through MoltenVK).
- A second queue for compute and transfers.
- Volume shaders in Slang, which needs the compiler at run time or the plans
  built ahead.
- A compiler for users who change shaders, and naga for volumes: neither
  installs with the package.
- The WebGPU suite run against Vulkan in the repository, not by a scratch
  plugin.
- The chapel difference between desktop GL and the device pass.
- Textures, vertex colours, transparency, fog and environment light in the
  tracer; skinned and deforming meshes (acceleration structure refits).
- Per-frame cost of the tracer on large scenes: it walks the scenegraph and
  asks each geometry for its arrays every frame.
- The `pyproject.toml` floor on PyOpenGL waits for a PyOpenGL release with
  `OpenGL.vk`.
