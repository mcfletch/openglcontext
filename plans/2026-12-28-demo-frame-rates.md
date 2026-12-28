# Demo frame rates by graphics API, 2026-12-28

Every demo was drawn on OpenGL, OpenGL ES, Vulkan and Vulkan with ray options (`rays`). Each ran in a process of its own, was
timed once it had settled, and its picture was looked at. No run logged an error.

- Machine: Radeon 8060S (integrated), Mesa 25.2.8, radeonsi and RADV
- Size: 1920x1080, full quality, `OPENGLCONTEXT_IBL=full`, no vertical sync
- Timed for 4 seconds after 6 (engine demos), 8 (raytrace scenes) or 25 seconds (worlds); `lorentz` for 30 seconds, the length
  of its cycle
- Command: `python scripts/demo_sweep.py run --out DIR`

Frames a second:

| demo | gl | gles | vulkan | rays |
|---|---|---|---|---|
| gltf | 202 | 236 | 438 | 277 |
| terrain | 326 | 343 | 414 | 83 |
| lorentz | 103 | 104 | 40 | 38 |
| ui | 1210 | 1262 | 1554 | 673 |
| mirrors | 57 | 128 | 119 | 129 |
| lighting-lab | 380 | 385 | 592 | 116 |
| audio | 842 | 857 | 1106 | 375 |
| physics-events | 558 | 561 | 872 | 295 |
| ragdoll | 293 | 343 | 367 | 349 |
| cloth | 528 | 565 | 510 | 301 |
| zones | 824 | 837 | 851 | 249 |
| lod | 758 | 769 | 1438 | 350 |
| cover | 679 | 692 | 912 | 211 |
| deformer | 115 | 119 | 130 | 77 |
| x3d | 496 | 498 | 929 | 270 |
| x3d-nurbs | 288 | 320 | 388 | 305 |
| x3d-rigidbody | 350 | 389 | 394 | 289 |
| x3d-shaders | 458 | 452 | n/a | n/a |
| x3d-particles | 199 | 199 | 415 | 253 |
| x3d-splats | 682 | 689 | 936 | 278 |
| x3d-materials | 397 | 405 | 736 | 184 |
| x3d-sound | 432 | 431 | 744 | 274 |
| x3d-volume | 380 | 374 | 386 | 184 |
| x3d-layering | 243 | 243 | 299 | 269 |
| x3d-movie | 99 | 105 | 115 | 62 |
| showcase | 2.5 | 2.6 | 49 | 48 |
| bridge | 3.7 | 4.0 | 60 | 56 |
| garden | 14 | 14 | 39 | 40 |
| forecourt | 79 | 77 | 98 | 89 |
| fog | 383 | 385 | 411 | 100 |
| weather | n/a | n/a | 184 | 100 |
| water | 15 | 16 | 208 | 112 |
| gi | 98 | 98 | 149 | 144 |
| forest | 153 | n/a | n/a | n/a |
| hill-runner | 106 | 106 | 104 | 40 |
| glisteel | 61 | 69 | 113 | 90 |
| twig-bb | 68 | 65 | 130 | 113 |
| marble | 240 | n/a | n/a | n/a |
| town | 125 | 139 | 163 | 37 |
| parthenon | 175 | 181 | 148 | 131 |

`n/a` is an API the demo does not draw with: `x3d-shaders` has GLSL shader nodes only, `weather` needs a render device, and
`forest` and `marble` ask for OpenGL.

## Reading the table

- The raytrace demos (`showcase`, `bridge`, `garden`, `forecourt`, `gi`) turn on their own ray options on Vulkan, so their `vulkan`
  and `rays` columns are the same picture.
- `mirrors` draws 16 mirror views a frame on OpenGL and 2 on OpenGL ES (`docs/reflections.rst`). With
  `OPENGLCONTEXT_MULTIVIEW=sequential` OpenGL draws 2 as well, at 125 frames a second.
- `glisteel` is the beacon track on autopilot, `twig-bb` is `oa_dm1` with 7 bots.

## Below 60 frames a second

- `showcase` (2.5) and `bridge` (3.7) on OpenGL. Terrain following takes 45% of a `bridge` frame.
- `garden` (14) and `water` (15) on OpenGL.
- `lorentz` on Vulkan (40, against 103 on OpenGL). Its line set grows every frame, and the device pass expands and uploads all
  of it again.
- `hill-runner` (40) and `town` (37) with rays, and the raytrace scenes on Vulkan.

## Differences between the pictures

- `terrain` with rays: foliage is nearly black. Its dense leaf cards close off the occlusion rays, and the demo's ambient light is 0.28.
- `garden` on OpenGL has no shade under the canopy and looks washed out.
- `forecourt` on OpenGL has a white glare of the headlights on the ground, which Vulkan does not.

One `town` run with rays lost the device to a GPU page fault. About 120 more runs, 60 of them from cold caches with a resource
audit, did not repeat it, and its cause is not known.
