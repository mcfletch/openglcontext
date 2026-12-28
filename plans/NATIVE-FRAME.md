# A native frame loop for the Vulkan pass

**Status:** 🟡 Landed in part. In `develop`. Built: steps 1, 2, 3, 6, 7, 8, 9, 10,
11, 13 and 14; step 12 made cheaper. Not built: steps 4 and 5. The native core is
on hold ([RUST-SCENE-CORE.md](RUST-SCENE-CORE.md)). Open points are listed under
each step.

## Goal

The Vulkan pass draws a frame from work that Python does once, when the scene changes, and that native code does each frame. The target is
the showcase hero path at 3840x2160 from 1920x1080 under 16.7 ms on a Radeon 8060S with the quality ladder held at full quality.

## Where the time is

Measured 2026-12-24 at 46330fec: `oglc-showcase` hero path, ray-traced shadows, reflections and occlusion on, bounce light off, ladder held at
full quality.

| | ms a frame |
|---|---|
| Frame interval, mean (p99) | 24.0 (27.1) |
| Main thread busy | 23.9 |
| GPU | 14.9 |

The Radeon 8060S shares its power budget with the processor, whose clock falls from 4.8 to 1.5 GHz during these runs: the same frame costs 6.4 ms of the main
thread at 1280x720 ([RUST-SCENE-CORE.md](RUST-SCENE-CORE.md)).

One Python thread sets the interval. Its time by step, in ms: visiting shapes 4.72, planning the frame 3.70, the ray scene 2.86, recording
geometry 2.73, recording screen passes 2.46, the scene between frames 2.29, the frame loop 1.29, the fog, motion and glow plans 1.09, level of
detail 0.98, outside the pass 0.78, writing buffers 0.65, submit 0.51. A frame makes 581 Vulkan calls from Python.

With bounce light on the GPU takes 20.5 ms, so the target is for bounce light off.

## Decisions, 2026-12-25

- Python keeps the scenegraph, the loaders, the tools, windowing, and the making of the device, memory, buffers, pipelines and surfaces
  through PyOpenGL's `OpenGL.vk`.
- `native/render_core` takes culling, the frame plan, the ray scene's per-frame update and command recording, over the integer handles of
  `OpenGL.vk`, with the interpreter lock released.
- The Python recorder stays. WebGPU records through it, and it is the reference the native recorder is compared with. The comparison keeps
  PyOpenGL's per-frame Vulkan commands exercised.
- Free-threaded Python is not required. The native loop reads its own copy of the scene, which Python changes in batches at the start of a
  frame, so scene code can run on an ordinary interpreter while the frame is recorded.
- This extends the decisions of 2026-12-06 in [rust-engine.md](rust-engine.md).

## Steps

Numbers are those of the list the decisions were made on. A saving is an upper bound: the whole time of the step it removes, from the table
above unless it says otherwise.

| Order | Step | Saving at most | State |
|---|---|---|---|
| 1 | 1. A mesh is static until its vertices are written | 7.4 ms CPU for 1,000 meshes nobody marked; little on the hero path | Built |
| 2 | 7. One immutable description of a pass in place of the flags on the pass object | none by itself | Built |
| 3 | 6. The frame as a list of passes that say what they read and write | barrier calls; no CPU time by itself | Built |
| 4 | 8. One draw route: the static store holds glass, blended, mirrored and repeated shapes | part of 4.7 ms CPU, by scene | Built for the kinds the scenes have |
| 5 | 3. Draw records kept on the GPU, changes sent by row, culling in a compute pass | 5.4 ms CPU | Moves by place built; the rest is 0.8 ms at most |
| 6 | 2. Native recording of every pass | 5.2 ms CPU | Built |
| 7 | 4. The ray scene updated off the main thread | 2.9 ms CPU | Measured: with step 5, 1.5 ms at most until more is native; not built |
| 8 | 5. Scene updates off the main thread | 2.3 ms CPU | Measured: with step 4, 1.5 ms at most until more is native; not built |
| any | 9. One copy of the duplicated shader and filter code | none | Built |
| any | 10. The glass backdrop in one dispatch | 0.45 ms CPU, 0.07 ms GPU | Built, as blits |
| any | 11. The bounce light's three applies in one | 0.1 ms CPU, 0.2 to 0.4 ms GPU | Built |
| any | 12. The shadow filter's passes joined | 0.14 ms CPU, 0.28 ms GPU | Made cheaper, not joined |
| any | 13. The fog's depth read once for each column | 0.2 ms GPU | Built |
| any | 14. Only the probes in use refreshed | 0.4 to 0.9 ms GPU | Built |

Steps 3, 2 and 4 together remove at most 13.5 ms, which leaves about 10.5 ms of CPU. The GPU's 14.9 ms then sets the interval.

### 1. A mesh is static until its vertices are written

`PBRMesh.static` is None unless an application sets it. `PBRMesh.is_static` answers what it says, or where it says nothing whether the vertices
have been written. The device pass pools and stores a mesh by `is_static`. The first write sends `VERTICES_CHANGE_SIGNAL`, which clears what the
pass holds for the mesh's shapes, and goes into copies of the arrays, since meshes of equal content share the arrays of one of them.

- Test: an unmarked mesh is drawn from the store; one moved after it was drawn is drawn where it went; its equal twin stays
  (`tests/unit/scenegraph/test_mesh_still_by_default.py`).
- Measure: CPU of `draw_frame` for 1,000 unmarked meshes.
- Open: the GL pass pools by `static` alone. Its pooled arrays need a route back to buffers of their own before it can use `is_static`.
- Open: geometry that is not a `PBRMesh` (a `Box`, an `IndexedFaceSet`) is not pooled. That is part of step 8.

Measured 2026-12-25 on the Radeon 8060S, 888fa1de against dc69371f (steps 1 and 7 together), two runs of each in turn:

| Scene | Before | After |
|---|---|---|
| 1,000 meshes nobody marked, 1080p, median CPU of a draw | 8.53, 8.43 ms | 0.58, 0.57 ms |
| Hero path, 4K from 1080p, median frame interval | 23.7, 24.3 ms | 24.4, 24.4 ms |
| Hero path, mean of the `encode` stage | 2.41, 2.57 ms | 2.67, 2.61 ms |

The hero path's interval is not shorter. The two runs before are 0.5 ms apart, so a cost of a few tenths of a millisecond from step 7 is
neither shown nor ruled out; the `encode` stage is about 0.15 ms longer.

### 7. One description of a pass

`PassState` (`passes/webgpupassstate.py`) holds what a pipeline and the shared bind groups depend on that differs between the passes of a frame.
`encode` takes one, and hands it to whatever makes a pipeline, a plan or a bind group. The textures a pass reads are a value beside it, `PassReads`, which step 6 added.

- Test: the state is a value (equal states are one key), and pictures of the suite are unchanged.
- Measure: the hero path before and after; the change is to cost nothing.

### 6. The frame as a list of passes

Three parts:

- The Vulkan frame leaves a pass's targets in the layout they were drawn in. The next command of the frame returns them to rest in the barrier
  call it begins with, so two passes have one call between them.
- `PassReads` (`passes/webgpupassstate.py`) holds the textures a geometry pass reads. `encode` takes one beside the `PassState`.
- `FrameList` (`render/framelist.py`) is the frame `draw_frame` opens its passes on. Each `FramePass` has its attachments, its commands, and what
  it reads and writes. `play()` records the list into the device's frame.

What a pass reads is taken from the bind groups it sets and the attachments it keeps. The first form of this step had each pass declare it. A
declaration can disagree with the commands and this cannot.

The body of a pass runs where it is written and only the recording is put off, because the draws carry flags (`draw.prepassed`) that change
between the passes of a frame.

- Test: for five sets of options the list names the passes `debug/passlog.py` records, in the same order; a texture read before it is written is
  a known history; the validation layer's synchronization checks report nothing (`tests/unit/passes/test_frame_list_options.py`).
- Open: memory shared between targets. `FrameList.lives()` says which targets are never in use together; every target still has memory of its own.
- Open: the list says nothing of buffers or of textures reached through a texture table.
- Open: the catalogue of the guide's diagram (`docbuild/framegraph.py`) names reads and writes by hand.

Barrier calls of one frame of a small scene on llvmpipe, 2026-12-25; the pictures are identical:

| Options | Passes | Before | After |
|---|---|---|---|
| Traced shadows, reflections and occlusion | 37 | 87 | 41 |
| Screen-space reflections, bounce light and occlusion | 35 | 75 | 39 |
| None of them | 3 | 6 | 4 |

Hero path on the Radeon 8060S, 4K from 1080p, ladder held, 2026-12-25. Each figure is a run; versions are measured in turn, in two sittings:

| | Before (07a866d5) | Joined barriers (c1e15dbc) | List |
|---|---|---|---|
| Barrier calls a frame | 156 | 82 | 82 |
| Median interval, ms, first sitting | 23.8, 23.9 | 23.9, 24.2 | 24.5, 24.5 |
| Median interval, ms, second sitting | | 24.1, 24.4, 24.3 | 24.7, 24.5, 24.4 |
| Mean interval, ms, second sitting | | 24.5, 24.6, 24.3 | 24.6, 24.6, 24.5 |
| GPU, ms | 15.7, 15.7 | 15.8, 15.4, 15.6, 15.5, 15.5 | 15.5, 15.5, 15.6, 15.4, 15.6 |

The interval is not shorter: the main thread sets it, and the calls saved are 74 short ones. Keeping the commands and recording them after costs 0.1 to
0.5 ms of the main thread. The second sitting has the names of the passes looked up once and each bind group held once a frame, which made no
difference that these runs show. Step 2 takes the replay out of Python.

The same on an RTX 3060 Ti (driver 580.196.07), two runs of each in turn:

| | Before | Joined barriers | List (31ff3e6b) |
|---|---|---|---|
| Barrier calls a frame | 113, 114 | 62, 63 | 63, 62 |
| Median interval, ms | 18.5, 18.5 | 18.7, 18.8 | 18.8, 18.5 |
| CPU of the main thread, ms | 9.3, 9.2 | 9.3, 9.5 | 9.4, 9.2 |
| GPU, ms | 17.9, 17.8 | 18.0, 18.1 | 18.1, 17.9 |

The GPU sets the interval there and the main thread is idle for half of it. On that card steps 10 to 14 shorten a frame and steps 2 to 5 do not,
where on the Radeon 8060S it is the other way about.

The ray-traced test picture on the 3060 Ti differed once between 07a866d5 and 31ff3e6b, by up to 52 of 255 at frame 4. Measured after:

- With no loading budget, 40 frames of 07a866d5, c1e15dbc, 31ff3e6b and 257472a6 are identical, and so is a repeat of the base.
- With the normal budgets, 9 runs of 10 frames (base, head, lean, three each) are identical. The difference did not recur.
- The base with one shape loaded a frame differs from the base with no limit by 108 of 255 at frame 0 and 15 at frame 39.

The versions agree, and arrival order alone makes a difference of that size. Whether it made that one run's difference is not known.
The causes of the picture staying wrong after loading: the traced reflections of a still view weigh a new frame at 1/32 and take their
history unclamped (llvmpipe, anti-aliasing off: 40 of 255 at frame 32, 7 at frame 149, 1 at frame 299), and the noise of the traced passes counts from
the first frame. Fixed: the histories and the noise start again after the first whole traced frame of a load (`passes/firstload.py`), and
captures and recordings build ray structures with no time limit. `tests/unit/backends/vulkan/test_vulkan_ray_loading.py` holds both.

Also measured on the Radeon 8060S (showcase hero, 640x360, 40 frames of a bounded run): a few runs in 30 draw some windows of the distant
skyline otherwise, by up to 104 of 255 on 25 to 130 pixels from frame 2 on. 07a866d5 does it, the frame list's base does it, and it happens
with the ray options off. Its cause is not known. With the same budgets, the showcase, bridge and garden frames are identical between the
native core and `OPENGLCONTEXT_NATIVE=off`.

### 8. One draw route

The store takes a column for each state that keeps a shape out of it today (`WebGPUPass.storable`): blended, glass, mirror, scatter, fog depths,
back faces, origin and placements. Blended runs are sorted by a key made in the native loop.

- Test: a scene of each excluded kind is the same picture from the store and from its own draws.
- Measure: shapes outside the store on the hero path, and the time spent visiting shapes.

Blended shapes under order-independent transparency are in the store, in runs of their own. A run is split at each draw that blends in order. Their
fragment stage reads the material from the instance's record (`fragment_instanced_weighted`). Blended shapes that are drawn in order stay outside.
Glass in the `full` mode of transmission is in the store: it writes depth and does not blend, so its order does not show. Views that capture draw it
as a solid, by itself.

On the hero path, Radeon 8060S:

| | Before | Blended in the store | Glass too |
|---|---|---|---|
| Shapes outside the store a frame | 104 | 33 | 9 |
| `shape_draws`, ms | 5.1 | 4.2 | 3.9 |

The 9 are meshes marked `static=False`, whose vertices the application writes. In the bridge and garden scenes the shapes outside the store are such
meshes (2 and 0) and the water sheet of each. No shape of the three scenes is outside for scatter, fog depths, back faces, an origin of its own or
placements, so those kinds stay outside until a scene has them.

### 3. Draw records on the GPU

A shape has a permanent row in a device buffer. A frame sends the rows that changed, and a compute pass writes the indirect records of each view.

- Test: the records the compute pass writes are those of `view_runs` for the same cameras.
- Measure: bytes written a frame (365 KB today), visiting shapes, writing buffers.

Where the time is, hero path, Radeon 8060S, after step 8: the native loop makes the records of 892 shapes in 0.35 ms (186 KB), the runs become draws
in 0.22 ms and their upload is 0.25 ms. That is what a compute pass would take over: 0.8 ms at most. Placing the shapes that moved took 1.9 ms, so it
was done first.

Shapes under one transforming path are one `Place` of the store (`webgpustore.Place`): 98 places for the 521 shapes that move in a hero frame. A
place is asked for its matrix once, and the columns of its shapes are written together.

| | Before | By place |
|---|---|---|
| `place_moved`, hero path, ms | 1.9 | 1.2 |
| `place_moved`, garden, ms | 4.1 | 3.7 |
| Median interval, hero path, ms | 23.5 | 22.5 |

What is left is the matrix of each moved node, about 20 microseconds of the scenegraph's Python: the garden's wind sets 101 rotations a frame. That is
part of step 5, whose batch of changes can carry the matrices.

### 2. Native recording of every pass

`record_run_rows` and `record_mesh_rows` record the draws of a geometry pass today. The native loop takes the list of step 6: it begins each
pass, makes its barriers, and records its draws or its full-screen draw or dispatch.

- Test: each scene of the suite is the same picture from the native and the Python recorder, with the validation layers silent.
- Measure: Vulkan calls made from Python a frame (581 at the start).

Built. A Vulkan frame's encoders write words on a tape (`backends/vulkan/commands.py`) and `record_tape` makes the calls. A pass equal to one of the
last 12 frames is recorded by copying its words. `tests/unit/test_vulkan_taped_frames.py` compares the two recorders command by command and over
eight frames of a scene drawn plain, with the screen-space passes and with rays: every picture is the same, with synchronization validation silent.
The same three scenes over 24 frames are the same on the Radeon 8060S.

What was measured first, on the hero path of the showcase on the Radeon 8060S at 3840x2160:

- The 556 calls a frame made through PyOpenGL took 0.9 ms, 1.6 microseconds each. The replay took 2.8 ms, so most of it was the Python around the calls.
- 47 of the 55 passes of a frame were the same commands with the same resources as one of the six frames before. The other 8 draw rows.

| | Calls | Tape |
|---|---|---|
| Vulkan calls made from Python a frame | 556 | 66 |
| Native recorder calls a frame | 11 | 23 |
| `FrameList.play`, mean ms, two runs in turn | 2.88, 2.77 | 2.35, 2.27 |

The 66 are uploads and the allocation of command buffers. Of the 2.3 ms, 0.4 is the driver recording the tape, 0.25 the driver recording the rows
of runs, and most of the rest the eight passes that draw rows.

The tape, the passes kept from frame to frame, `record_runs` and `record_meshes` were removed on 2026-12-28. PyOpenGL's compiled Vulkan calls take
0.35 to 0.6 microseconds, not the 1.6 above. Time to record a frame, median ms, each switched off in turn inside one run (Radeon 8060S, 1920x1080):

| | Showcase, hero path | GLinting Steel | twig-bb |
|---|---|---|---|
| Everything on | 2.17 | 1.57 | 0.50 |
| Tape off | 2.22 | 1.53 | 0.43 |
| `record_run_rows` off | 3.37 | 1.59 | 0.55 |
| `record_mesh_rows` off | 2.42 | 1.88 | 0.51 |
| `record_mesh_set` off | 2.23 | 1.79 | 0.48 |
| All off | 3.61 | 2.01 | 0.47 |

`record_runs` and `record_meshes` were called only where one of the other three was switched off or the audit was on.

### 4. The ray scene off the main thread

The design was to gather the moved placements and make the instance rows in native code, from the store's rows, on a thread beside the frame plan.

Measured, not built. On the hero path (Radeon 8060S, 2026-12-25) the step takes 2.2 ms of the main thread, median 1.5, spread over about 50 Python
functions with none above a few tenths. In the bridge scene it takes 3.9 ms of 26.9. A thread that runs this Python takes the interpreter lock from
the main thread and saves nothing. The parts that are arithmetic over arrays, and so could be native, come to about 1 ms.

Measured again on 2026-12-26 (the same machine, render scale 0.5, ray options on, one run each, ms of the main thread a frame as mean and median).
The main core's clock falls while the GPU is loaded at 4K, since they share a power budget:

| Scene, window | Core MHz | Frame interval | `upload_rays` | of which `FrameRays.update` |
|---|---|---|---|---|
| hero, 1280x720 | 5050 | 6.3 | 0.47, 0.37 | 0.29, 0.22 |
| hero, 3840x2160 | 1474 | 21.5 | 1.60, 1.36 | 1.00, 0.82 |
| underpass, 1280x720 | 5084 | 8.3 | 0.65, 0.44 | 0.43, 0.27 |
| underpass, 3840x2160 | 1478 | 22.6 | 2.56, 1.52 | 1.79, 0.93 |
| garden, 1280x720 | 3577 | 11.0 | 0.40, 0.39 | 0.20, 0.20 |
| garden, 3840x2160 | 1485 | 33.0 | 1.20, 1.25 | 0.56, 0.55 |

The 2.2 ms above is this step at the low clock. Split at 1280x720, hero and underpass, mean ms a frame: posing the figures 0.10 and 0.12,
`RayScene.set` 0.09 and 0.10 (0.03 of it the top level build), writing records 0.05 and 0.08, refit 0.04 and 0.04, moving columns 0.04
and 0.06, gathering 0.02 and 0.02. Posing, refit and the build record Vulkan commands. What a native store of placements could take over is
under 0.3 ms mean at 5 GHz and about 1 ms at 1.5 GHz; the part that runs in every frame (the rows of `set`) is 0.06. The frames that
make the moving columns again take 0.6 to 0.8 ms in that call. Not built.

- What would make it worth building: native code that keeps the placements themselves (which shapes the rays meet, their structures and records), so
  that Python names only what changed. That is a second static store, for the rays.
- Test, if it is built: the rows are those the Python gather makes; a moved shape's shadow is where the shape is.

### 5. Scene updates off the main thread

The design was to run scene code while the native loop records the frame before, its changes reaching the native copy in one batch at the start of
the next frame.

Measured, not built. Scene code is Python, so it can overlap only what runs with the interpreter lock released. In a hero frame that is about 1.0 ms:
0.4 recording the tape, 0.25 recording the rows of runs, 0.35 making the records of the shapes. The submit adds at most 0.5. So steps 4 and 5 together
gain 1.5 ms at most of a 23.8 ms interval until more of the frame is native. The garden is limited by its GPU and gains nothing.

Two costs of a moved node were taken down instead:

- `physics.poses.write_rotations` writes a frame's rotations from one array, and the wind uses it.
- A signal is kept once and told to the stamps of `passes/webgpuwatch.py` when one is read. It was compared with each stamp as it was sent.

| Garden, canopy, two runs of each in turn | Before | After |
|---|---|---|
| `WindSway.update`, ms | 3.00, 2.94 | 2.17, 2.06 |
| Main thread, ms | 22.38, 21.45 | 20.81, 20.75 |
| Frame interval, ms (GPU limited) | 31.50, 31.17 | 31.35, 31.30 |

The hero path is the same (23.9, 24.1 before; 24.5, 23.4 after).

Tried and not kept: the matrices of a frame's moved paths worked out together in NumPy, a depth at a time, into the paths' own cache. It takes 45% less
time for 600 paths under one parent. In the scenes it was 2.45 to 2.29 ms for the garden's 139 paths and 0.71 to 1.15 ms for the hero path's 99,
where most moved paths are under a moved parent and do not turn themselves.

- Test, if the overlap is built: a frame shows the whole of one update and no part of the next.
- Measure: the frame interval, and the frames between an input and its picture.
- Decision to make then: nodes that record from Python (terrain, text, vegetation, the overlay) take the interpreter lock while they do. Either they
  hand the loop records too, or they are recorded before the scene code runs.

### 9. One copy of the duplicated shader code

| Include | Holds | Read by |
|---|---|---|
| `_light.slang`, `_phong.slang` | the light record and X3D's equation over it | the lit surfaces, the particles |
| `_half_taps.slang` | the four texels of a half-size signal nearest a pixel | the four apply shaders |
| `_ao_terms.slang`, `_reflection_fade.slang` | the light the occlusion hides, the light a reflection replaces | the separate and the joined apply |
| `_ray_resolve.slang` | the block, the inputs and the weight of a neighbour | the filters of the traced occlusion and the bounce light |
| `_rt_scene_hit.slang` | `light_arriving`, a lamp's light at a point with its shadow ray | reflection hits, bounce-light hits |
| `_shadows_block.slang` | the depth a point light's cube is read at | the lit surfaces, the fog |
| `_display.slang`, `_hash.slang`, `_fullscreen.slang` | the fog's curves, the hash of an index, the covering triangle | the shaders that had their own |

- Test: the picture tests of the passes above, with validation on. The GPU times of the passes are the same before and after.

### 10. The glass backdrop in one step

`Frame.generate_mipmaps` makes a texture's mip levels between the passes of a frame, with a blit a level, and the backdrop uses it where the
device makes mip levels. A level was a bilinear read at the middle of each texel, which is what a filtered blit is, so no shader was added.

- Test: `tests/unit/backends/vulkan/test_vulkan_device.py` holds the levels of a 61 by 37 backdrop to those the draws make.
- Measured on the showcase hero path: the eleven levels took 0.106 ms to list and 0.169 ms to record, and take 0 and 0.162. The frame's GPU
  time, two runs of each in turn (medians), is 15.60 and 15.52 ms before and 15.48 and 15.45 after.

### 11. The three applies in one

`screen_apply_bounced.slang` applies the reflections, the bounce light and the occlusion in one draw. It is `_screen_apply.slang`, which
`screen_apply.slang` is without the bounce light, and `_bounce_terms.slang` holds the bounce light's arithmetic for it and for `ssgi_apply.slang`.
`trace` and `correct` are the two halves of `apply` in both bounce passes, and the full-size targets of `correct` are made when it first runs.

- Test: `tests/unit/backends/webgpu/test_webgpu_screen_apply.py` and `tests/unit/backends/vulkan/test_vulkan_ray_gi.py` hold the picture to that of the separate draws.
- Measured on the showcase hero path, 3840x2160 from half, `--gi`, the two forms in turn every 24 frames of one run: the three applies
  0.27, 0.24 and 0.24 ms become one of 0.43, and the frame's GPU time 23.89 becomes 23.48 ms (means).

### 12. The shadow filter

Joined, two steps a compute dispatch with the texels in shared memory, the filter takes 0.296 ms against 0.26 for four render passes: a group
filters the first step for 1.9 times the pixels it writes. The four passes stay, and each finds its taps' places from the eye distance in the
alpha of the shares in place of a depth read and an inverse projection a tap.

- Test: `tests/unit/passes/test_shadow_filter.py` holds each step to the guide's NumPy of the same weights, with a perspective and an orthographic view.
- Measured on the showcase hero path, medians: a step 0.060 and 0.063 ms becomes 0.030, so 0.13 ms for the four.

### 13. The fog's depth read once for each column

`fog_columns.slang` writes the depth of the nearest surface of each column into a buffer, which `fog_inject.slang` reads.

- Test: `tests/unit/backends/vulkan/test_vulkan_volumetric_fog.py` holds the cells in front of a wall. A scene of 40 boxes at 640x360, with traced shadows and
  with shadow maps, is drawn the same to the bit as with a read in each cell.
- Measured on the showcase hero path, two runs of each in turn (medians): the fog 0.688 and 0.685 ms become 0.643 and 0.653.

### 14. Only the probes in use refreshed

The lookups of the pixels and of the reflections write the frame's number at the first of the eight probes they read, in an R32F texture of a
texel a probe. The cache's pass updates a probe with such a mark in the last 8 frames every frame and any other one frame in 4. It applies while
the light gathers, which is always where something in the scene moves; a settled cache updates every probe one frame in 4 already.

- Test: `tests/unit/backends/vulkan/test_vulkan_ray_gi.py`: how often each probe changes, and that the light is that of a cache whose probes are all updated.
- Measured with the two forms in turn every 24 frames of one run, 3840x2160 from half (means, ms of GPU time):

| Scene | Probes in use | Cache pass | Frame |
|---|---|---|---|
| Showcase, hero path, `--gi` | 0.2 | 1.88 to 1.06 | 22.97 to 22.14 |
| Garden, canopy | 0.55 | 4.86 to 4.23 | 31.93 to 31.11 |
| Bridge, underpass | 0.33 | 2.40 to 1.64 | 18.85 to 17.87 |

The traced reflections are the garden's largest pass, 12.2 of its 31 ms.

## Method

Timings are taken offscreen on the Radeon 8060S under the GPU lock, base and head in turn in one sitting, the ladder held. Correctness is held on
llvmpipe with the validation layers on.
