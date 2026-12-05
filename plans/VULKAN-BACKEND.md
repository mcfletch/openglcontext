# A native Vulkan backend

**Status:** spike on branch `vk-spike`, 2026-12-05. Not merged. It needs the
PyOpenGL branch of the same name, which adds `OpenGL.vk`
(`pyopengl/plans/VULKAN.md`). User documentation is `docs/raytracing.rst`.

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
| GLSL to SPIR-V | `backends/vulkan/shaders.py` |
| acceleration structures and the tracing pipeline | `backends/vulkan/raytracing.py`, `shaders/vulkan/` |
| the scenegraph drawn by tracing | `passes/vulkanraytracepass.py` |
| offscreen window system | `windowsystem/vulkan.py` |
| demo | `oglc-raytrace` (`bin/raytrace_demo.py`) |
| tests | `tests/unit/test_vulkan_device.py`, `test_vulkan_raytracing.py`, the device conformance cases |

## Measured

Radeon 8060S (RADV), 1280x720, `oglc-raytrace`, one run each, not under the
benchmark lock: the demo scene (5 instances, 1,336 triangles, 2 lights) takes
11 ms for the first frame and 1 ms for the next; `tests/gallery/gallery.glb`
(275 instances, 2.1 million triangles, 1 light) 50 ms and 21 ms.

## Decisions

- **Ray tracing is the Vulkan context's renderer.** The raster passes draw
  GLSL for the GL family and WGSL for WebGPU; Vulkan raster would need a third
  shader set or a translation, which `RENDERING-BACKENDS.md` weighed and did not
  take. Tracing needs its own shaders on any route.
- **The device interface is implemented anyway**, so Vulkan raster and compute
  work can be written against it, and the conformance suite holds it.
- **SPIR-V ships beside the source**, so running needs no compiler.
- **Synchronisation is coarse**: a full barrier between uses, textures resting
  in one layout, and `submit` waiting.

## Open

- A window: surface and swapchain (GLFW), then presentation.
- Textures, vertex colours, transparency, fog and environment light in the
  tracer; skinned and deforming meshes (acceleration structure refits).
- Per-frame cost on large scenes: the pass walks the scenegraph and asks each
  geometry for its arrays every frame. The walk should be observed, as the flat
  passes' is.
- Frames in flight, memory suballocation, a GPU timer.
- A hybrid with the raster passes (traced shadows or reflections over a raster
  frame) needs the raster passes on Vulkan, or shared images between APIs.
- The `pyproject.toml` floor on PyOpenGL waits for a PyOpenGL release with
  `OpenGL.vk`.
