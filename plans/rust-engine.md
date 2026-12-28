# Rust Engine

Let's look at options for how we could address the python overhead for per-draw costs. We have a large number of places that individually have a small expense, but in aggregate block us from achieving reasonable performance. Consider whether we could create a rust or similar model that would store the low-level structures for the renderer to display, with the iteration algorithms similarly coded in rust, such that the code that runs in the actual rendering pass would be entirely rust over rust-webgpu. The python level code would merely generate updates to the set of low-level objects and pass them to the backend, with all python code running off the render thread.

The obvious issue is that we wind up not being an OpenGL, and specifically not a PyOpenGL project any more... in many ways our reason for existing drops away. On the other side, we would have a practical API for 3D graphics in Python that could hold its own with real game engines.

## Decisions, 2026-12-06

Branch `rust-core`, from `vk-spike` at 8703d6ff, which stays as it is.

- The native render loop is written in Rust.
- Proposed: it records into Vulkan command buffers of the device PyOpenGL's
  `OpenGL.vk` made (through the `ash` crate, over the same handles), so PyOpenGL
  stays the binding and the Python scene model stays.  Rust over `wgpu` is the
  alternative; the engine's ray features use ray queries, which `wgpu` offers as
  an experimental feature.
- Python keeps the scenegraph, the loaders and the renderers of special nodes
  (terrain, vegetation, text, overlay), and hands the loop batches of changes to
  a store of plain arrays, applied at the start of a frame.
- The loop does culling, matrices, grouping, indirect records and command
  recording with the interpreter lock released.

Measured, the reason: about 25 us of Python a shape a view in the device pass;
the traced `opengl_towns` walk at 4K upscaled from 1080p runs at 29.5 frames a
second against a target of 60 (`RT-REALTIME-PARITY.md`).

## Steps

1. The array store (instances, materials, mesh ranges) with a NumPy loop over
   it, drawing static pooled shapes: the reference the native loop is tested
   against.  The lit shader reads maps from a texture table by a per-instance
   material.
2. A Rust crate with PyO3, built as the workspace's other native packages are,
   with the same inputs and outputs as the NumPy loop, compared by test.
3. The pass hands the static shapes to it; the rest keep the Python path.

## Landed on `rust-core`

- `passes/webgpustore.py`: the array store and its NumPy loop (step 1), with the
  pass drawing static pooled shapes from it; `tests/unit/backends/webgpu/test_webgpu_static_store.py`
  compares its pictures with the per-shape path's, shadows and traced options
  included.
- `native/render_core`: a Rust crate (PyO3, `abi3`) holding `view_runs`, the
  store's view loop (step 2).  It equals the NumPy loop in
  `tests/unit/backends/test_render_core.py`, singular and mirrored matrices included, and
  runs with the interpreter lock released.  For 400 shapes in 8 runs: 57 us
  native, 157 us NumPy.  Built with `cargo build --release` and imported as
  `opengl_render_core`; `OPENGLCONTEXT_NATIVE=off` uses NumPy.

Measured at the town's still view, 1080p, all ray options: preparing a frame
4.7 ms and recording it 5 ms, with 308 runs for 323 shapes, so that the cost is
now per run in Python.  Next is recording: a run's pipeline and bind groups
cached by key, and one native call that binds and draws every run into the
frame's command buffer through `ash` over the device handles of `OpenGL.vk`.

- `native/render_core` `record_runs` (step 3): one call binds and draws every run
  of a pass into its command buffer through `ash`, over the integer handles of
  `OpenGL.vk`, skipping the binds the run before made.  A run's plan (pipeline,
  bind group, buffers) is made once per pass kind and kept; the Vulkan device
  turns it into handles once (`RunPlan.prepared`) and keeps the objects alive
  with the frame.  `tests/unit/backends/webgpu/test_webgpu_static_store.py` draws the same scene
  through the native and the Python recorder and requires identical pictures,
  with the validation layers silent.

- `passes/webgpumaptable.py`, the `TABLE` variant of `pbr_lit.slang`, and
  `Device.update_texture_table`: the maps of stored shapes are places of one table
  of 2048 textures, each shape's six places a row of a storage buffer named in
  `Object.scope.y`; runs are keyed by their samplers alone.  The town's 4K-from-1080p
  walk 28.5 to 32.9 frames a second, CPU median 25.1 to 21.0 ms.  Texture arrays by
  size class are the equivalent for the GL, GLES and WebGPU backends, which have
  no table that is indexed freely.

Measured on the 8060S, town walk at 3840x2160 from 1920x1080, all ray options, 2026-12-06:

| step | frames a second | CPU median ms |
|---|---|---|
| Python recording | 28.3 | 26.7 |
| native view loop and recorder | 28.5 | 25.1 |
| table of textures | 32.9 | 21.0 |
| fixed ray block, store in mirror views, frustum culling, nearest first | 36 | 19.7 |

Where a frame goes now (medians, ms): CPU draw_frame 21, of which prepare 10.5 (shape_draws 3.4,
plan_shadows 3.2, mirror planning 0.9, rays 0.9), prepass encode 1.1, colour encode 1.5, screen
space 2.0; GPU 19.8 (G-buffer prepass 4.7, colour 4.5, a planar mirror pass of 14 ms every fifth
frame, shadow mask 1.7, reflection trace 2.2, resolves 3.1).  The views draw about 2.3 million
triangles, one pixel each at 1080p, so both geometry passes are triangle-rate bound; culling spheres
outside the view, nearest-first order and dropping shapes under 4 pixels changed the GPU time by
under 0.4 ms.  The slowest 1% of frames are 160 to 190 ms: new tiles' statics (shape_draws p99 50),
ray structures and the mirror view.

Open, in order of what the numbers say: one geometry pass instead of two (a depth-only prepass and
a colour pass that writes the G-buffer), triangle budgets by distance (levels from opengl_decimate),
the planar mirror's cost, an event-driven store with no per-frame walk of the shapes, tile statics
made off the render thread.

## Measured 2026-12-06, later

3840x2160 from 1920x1080 with `temporalAA='taau'`, `renderScale=0.5` and every ray option, Radeon 8060S, 60 s walks:

| world | frames a second | median frame ms | p95 ms | p99 ms | frames over 33 ms | over 50 ms |
|---|---|---|---|---|---|---|
| forest (quality high) | 69.0 to 69.6 | 12.4 to 13.2 | 25.7 to 26.2 | 34 to 37 | 46 to 61 of 4100 | 10 to 24 |
| town (`tiles-fantasy-city`, 15 m/s) | 37.6 | 22.9 | 47.3 | 66.5 | 434 of 2270 | 92 |

The forest holds 60 frames a second on average and its slowest 1% are 34 to 37 ms, just over the
33 ms the plan asks.  The town holds about 37.

Full collections of Python's garbage collector were 50 to 340 ms inside frames (16 in a town walk, 2.9 s
in all).  `gcpacing.pace` (thresholds 2000, 10, 1000) and a freeze of the loaded heap take them out;
the viewer does both when a world has settled and the forest demo after 120 frames
(`gcpacing.Pacing`).  The forest's frames over 50 ms went from 24 to 10 and its p99 from 40 to 35 ms;
the town's p99 from 115 to 88 ms.

What remains in the town is the arrival of tiles: 17% of frames are 33 to 150 ms because a new tile costs
about a second of render-thread work spread over the frames after it (statics 0.7 ms a shape, ray
structures, hit data, shadow casters, a mirror view); a slow frame averages 43 ms against 19 for the rest.
Per-frame budgets now bound each part (statics 4 ms after 16, ray structures 3 ms, 120 000 hit
vertices, hit buffers given back as meshes go) and cut the town's p99 from about 190 to 66 ms.
Open: make the work of a new tile smaller (a native pack of a tile's statics and ray data, ray
structures built in one batch), and move it to the loading thread.

Later the same day, the town walk (all ray options, 4K from 1080p): 39.9 frames a second, median 21.0 ms, p99 68 ms;
40.8 with `OPENGLCONTEXT_MIRROR_RAYS=0` (mirror views draw without per-fragment shadow rays: the mirror pass
costs 3.7 ms in place of 14 on the frames that draw it, the whole frame's GPU time 17.9 ms in place of 20.0).
CPU steady-state median 18.9 ms: prepare 7.7 (shape_draws 2.0, plan_shadows 2.2, rays 1.4, mirrors 0.9), encodes
about 6.  Changes since: the shape walk kept while nothing the store's shapes are drawn from changed
(`webgpuwatch.Changes`, `_Settled`), the stored shapes' shadow-caster arrays made once for the set, the
mirror setting, hit data budgeted by vertices.

Both CPU and GPU are about 19 to 20 ms, so each needs 3 ms and more to reach 16.6.  GPU: the two geometry
passes cost 2.4 ms each that does not scale with pixels (triangle rate; the views draw about 2.3 million
triangles) and 2.1 ms each that does.  One geometry pass in place of two, and a triangle budget by
distance, are the changes that move it.

Then, the town (all ray options, 4K from 1080p): 46.0 frames a second, median 17.8 ms, CPU median 15.5 ms, GPU 18.1 ms,
p95 40 ms, p99 59 ms (47 and p99 55 with `OPENGLCONTEXT_MIRROR_RAYS=0`).  Two changes since the last figure:
tile detail is judged at the height the scene is drawn at (`drawingsize.configured_scale`: a tileset refined for a
2160-row window while 1080 rows were drawn drew about twice the geometry; 39.9 to 44.4 frames a second), and the Vulkan
device makes its barriers and attachment descriptions once (44 to 46).

What is left in the town is the 10% of frames, 33 to 150 ms, in which tiles arrive: statics, ray hit data, ray structures,
shadow casters and the mirror view all cost more together; tightening the per-frame budgets 4x does not shorten them, so
the cost is in how much work a tile is, not in how it is divided.  The tile loader (about 0.3 s a tile in Python, on its
own threads) holds the interpreter lock for part of that.  GPU: 18.1 ms; the mirror pass (14 ms on the frames that draw it)
and the two geometry passes are the large parts.

Then: mirror atlas a quarter of the frame's pixels where shadows are traced, and no shadow ray for a surface facing away
from its light.  Town, same settings: 47.8 to 48.0 frames a second, median 17.4 to 17.6 ms, CPU median 15.2 to 15.6 ms,
GPU 16.75 ms, p95 37 to 38 ms, p99 54 to 58 ms, 209 to 248 frames of 2900 over 33 ms.  The mean frame (20.9 ms) is 3.4 ms
over the median because of the frames in which tiles arrive; while a tile's shapes arrive over some 15 frames every
cache made over the whole set of stored shapes (the shapes' walk, the ray block, the shadow-caster arrays, the crowd
columns) is made again each frame.  Open: those caches in chunks of the store's columns, so a shape arriving makes only its chunk again.

New shapes are held every 8th frame (`HOLD_EVERY`): 48.3 to 48.4 frames a second, p95 37.7 ms, p99 52 to 56 ms, 241 to 243 of
2900 frames over 33 ms.  The slow frames (190, averaging 43 ms against 16 for the rest) are still those in which statics
(+8.6 ms) and ray data (+10 ms) arrive, whatever the per-frame budgets; what an arriving tile costs the render thread
is the open item, with the one-geometry-pass change for the GPU.

Forest frames over 25 ms were not in the draw: `OnDraw` took 11 ms in them as in the others, and the loop's `idle` and `render`
phases stretched to 20 to 30 ms while the scatter workers held the interpreter.  `gcpacing.switch_often` (a half-millisecond
switch interval from 5 ms, set with the collector pacing once a world has settled) took the forest's longest frame from 150 to
210 ms to 77 to 89 ms and its frames over 50 ms from 8 to 10 to 4 to 6; the forest holds 68 to 70 frames a second (one run 76.5, median
10.4 ms) with p99 34.8 to 35.6 ms and 52 to 57 of 4100 frames over 33 ms.  Town 49.1.

Tile error threshold (`oglc-view --sse`, pixels of the drawn picture; 16 is the default), town walk, 4K from 1080p:

| `--sse` | frames a second | median ms | CPU median ms | p99 ms |
|---|---|---|---|---|
| 16 | 48.9 | 17.25 | 15.2 | 53 |
| 24 | 53.2 | 16.4 | 14.3 | 49 |
| 32 | 54.5 | 16.0 | 13.9 | 49 |
| 48 | 56.8 | 15.8 | 13.5 | 46 |
| 96 | 58.7 | 15.5 | 13.2 | 43 |

Coarser tiles alone do not reach 60: with almost no geometry the frame is still 15.5 ms, CPU 13.2.  The default measures error
in the pixels of the picture drawn, so with `renderScale` 0.5 a tile is refined to 16 pixels of the 1080-row image, which is 32 of
the 4K image's; judging it at the window's rows (16 of 4K) draws about twice the geometry (the 39.9 against 44.4 figure above) and is
the setting to use where detail is wanted over speed (`drawingsize.configured_scale` returns 1 with `temporalAA` off).  The fixed cost
under the geometry is about 13 ms of CPU, of which about 6 ms is the encodes of some 50 passes a frame; that is what the native
recorder of the rust-engine plan is for, applied to the whole of a frame and not only to the static store's runs.

The planar mirror pass of the town (the river), longest GPU frame of each run, against the atlas share
(`OPENGLCONTEXT_REFLECTION_ATLAS`): 480x272 12.0 ms, 960x544 15.8 ms, 1360x768 27.9 ms; with `OPENGLCONTEXT_MIRROR_RAYS=0` 3.7 ms
at the last size.  About 10 ms of it does not fall with the pixels: the view draws the whole town's geometry with a ray query in each
fragment.  Those frames (33 to 46 ms of GPU, a twelfth of them) are the spikes of the town's GPU time.  What removes them is the
river reflected by the traced reflections in place of a second view of the town, which needs the water in the G-buffer (it is blended,
and so is not); a depth-only prepass for the mirror view would remove the overdraw of the ray queries but not cutouts' handling,
since a run does not know its alpha-masked shapes.  Distance cut-off of occlusion rays (60 m) and the viewport/recording-call
experiments changed nothing and were not kept.

A mirror view whose fragments trace shadow rays now writes the depth of the static store's surfaces that are not alpha-masked in a
pass of its own (vertex stage only, `_depth_only`) and shades over it at `LESS_EQUAL` (`_primed`, the draws in the reverse order as
the main view's prepass has them), so that each pixel is shaded once.  The run key of the store carries `cutout` so that masked shapes
are runs of their own.  The mirror colour pass of the town went from 15.5 to 9.8 ms and the depth pass costs 0.7 ms; the longest
GPU frame from 33.8 to 29.1 ms, the mean GPU frame 16.98 to 16.65 ms.  What is left in the 9.8 ms is the masked shapes and the
draws that are not the store's, each with a ray in its fragment, and the vertex work of the view.

Town, 4K from 1080p, all ray options, with the two settings that trade the picture for time together
(`oglc-view --sse N`, `OPENGLCONTEXT_MIRROR_RAYS=0`):

| `--sse` | mirror rays | frames a second | median ms | CPU median ms | p99 ms | frames over 33 ms |
|---|---|---|---|---|---|---|
| 16 (default) | on | 49.3 | 17.3 | 15.3 | 53 | 195 to 213 of 2980 |
| 32 | off | 56.0 | 15.8 | 14.1 | 44 | 108 of 3385 |
| 48 | off | 58.3 | 15.4 | 13.4 | 42 | 99 of 3525 |
| 96 | off | 60.3 | 15.2 | 13.1 | 43 | 75 of 3643 |

The town reaches 60 frames a second only with tiles refined at six times the default error and the river reflected without shadows;
at the default quality it holds 49.  The 33 ms bound on the slowest 1% is not met in any of these (p99 42 to 53 ms).

## Where the 4K frame goes, 2026-12-06

Town walk at 3840x2160 shown from 1920x1080 (`OPENGLCONTEXT_TAA=taau`, `OPENGLCONTEXT_RENDER_SCALE=0.5`), all ray options, default tile
error: 49.5 frames a second, median 17.2 ms, p99 53 ms, 223 of 2995 frames over 33 ms.  CPU median 15.0 ms; GPU median 16.3 ms.  The
GPU time is the floor: with the CPU at zero the walk would still run at 61 frames a second with nothing slow.

GPU, ms a frame at 1080p internal (1440p output, 720p internal, in brackets):

| pass | 1080p | 720p | fixed part | per-pixel part |
|---|---|---|---|---|
| G-buffer prepass | 3.98 | 2.69 | 1.66 | 2.32 |
| lit colour pass | 3.89 | 2.46 | 1.32 | 2.57 |
| shadow mask | 1.51 | 0.72 | 0.09 | 1.42 |
| reflection trace | 1.58 | 0.83 | 0 | 1.58 |
| resolves (two 540p, one 4K) | 2.15 | 0.87 | 0 | 2.15 |

Tried, with the result on GPU time:

- image-based lighting off: G-buffer 3.98 to 3.68, colour pass 3.89 to 3.68.
- texture LOD bias 3: 3.98 to 3.42 and 3.89 to 3.51; the passes are not bound by texture fetch.
- `OPENGLCONTEXT_MAP_TABLE=0`: no change in any pass, so the texture table costs the GPU nothing.
- tile error 32 in place of 16: frame 16.3 to 15.4 ms, 55.1 frames a second at the same quality of ray features.
- a depth-only pass ahead of the G-buffer prepass (as the mirror views have): G-buffer 3.98 to 3.30 and a 0.95 ms depth pass,
  so the frame is unchanged; overdraw is not what the prepass pays for.

The G-buffer prepass and the lit colour pass each run the whole material (maps, image-based terms) on every visible pixel; the lit
shader holds 144 vector registers.  The next GPU steps, by what they are expected to return:

1. Light the surfaces from the G-buffer in one full-screen pass (the surface classes that need the forward shader stay forward):
   removes the second material evaluation and the second geometry pass, 2 to 3 ms.
2. The shadow mask at half resolution with a depth-aware upsample, about 1 ms.
3. The reflection trace and its resolves at a lower rate under TAAU.

CPU, the same walk, median ms a frame: prepare 6.7 (shape_draws 1.5, plan_shadows 2.0, upload_rays 1.1, plan_mirrors 0.9), prepass
0.8, encode 1.4, screen space 1.35, overlay about 1, submit 0.35.  A frame over 33 ms is a tile arriving: `upload_rays` reaches 340 ms
once, `shape_draws` and `plan_mirrors` 40 to 60 ms.

Forest walk, same settings: 66.6 frames a second, p99 35 ms, 33 frames of 2666 over 33 ms.  GPU 9.2 ms, `draw_frame` 8.8 ms, so the
rest of the 14 ms interval is outside the draw: the loop's idle phase (the benchmark's own per-frame teleport of the character
through the physics world among it) takes 3.7 ms a frame.

## Depth prepass, G-buffer in the colour pass, 2026-12-06

A frame whose shadows are traced draws the depth of its opaque lit surfaces first (the surfaces of the static store that cannot discard
with the vertex stage alone, the rest with `fragment_depth_cutout`, which shades without lights and writes nothing), traces the
shadow mask from that depth, and then shades the surfaces once into the frame's colour and the six G-buffer attachments
(`fragment_lit_gbuffer`).  The mask reads depth alone, taking each surface's normal from the triangle the depth shows.  The lit pass
is a render pass of its own, between the draws ahead of the last lit surface and those after it.

Town, 4K from 1080p, all ray options: GPU 16.6 to 14.6 ms a frame (the G-buffer prepass 4.0 ms became a 1.75 ms depth pass and 0.4 ms
more in the lit pass).

Beside it:

- the overlay keeps the vertices of each line of text it draws (`LINE_CACHE` lines) and gathers a batch as arrays: `encode_overlay`
  1.64 to 0.76 ms a frame.
- the hit-vertex and hit-index buffers of the ray scene give the room of meshes unplaced for `STALE` calls to the meshes that arrive, and
  where that is not enough are enlarged on the device (`VulkanDevice.enlarge_buffer`: a copy on the device, no host copy or clear) with
  every mesh where it was.  Growing them by rebuilding every mesh took 340 ms at the town's size; the largest frame of a walk is now under
  200 ms.  The town's resident meshes hold 9 to 19 million vertices of hit data (56 bytes each).

Town walk: 49.5 frames a second at the start of the day, 54 now, with 160 of 3270 frames over 33 ms (223 before); CPU median 14.0 ms,
GPU median 14.2 ms.  The remaining distance to 60 is CPU: prepare 6.5 ms, recording about 5 ms, the HUD 0.8 ms.

Cascade fit in the native module (`shadow.rs`: `frustum_corners_world`, `directional_cascade`): the town's `plan_shadows` 2.0 ms to
about 0.7 ms a frame; hit-vertex rows made when a tile is primed; the BLAS storage and scratch buffers are not cleared; HUD lines kept
where they were drawn.  Town walk 56.0 frames a second, CPU median 13.3 ms, 165 of 3380 frames over 33 ms.

The ray scene's fixed placements are not visited again while the frame adds the same to them and the records and meshes in the hit
buffers are where they were (`FrameRays._steady`): `upload_rays` 1.25 ms to about 0.3 ms.  `depth01` and the camera's inverse in the
shadow block are made once.  Town walk 57.2 frames a second, CPU median 12.4 ms (GPU 14.2 ms), 160 of 3460 frames over 33 ms.



`oglc-view --target-fps N` (`loaders/tiles3d/detail.py`, `DetailGovernor`): the tile error the runtime selects by follows the median of
30 frame times, from `--sse` up to four times it.  Town, 4K from 1080p, all ray options, `--target-fps 62`: 68.6 frames a second,
p99 38 ms, 65 of 4150 frames over 33 ms; GPU and CPU medians 13.3 and 11.0 ms.

Where the town's frames over 33 ms come from, with `--target-fps` (65 to 70 of 4130 frames, 1.6%): single frames in which
`plan_mirrors` takes 17 to 26 ms, `upload_rays` 60 to 110 ms (the hit rows and buffer writes of a tile's meshes), `shape_draws` 7 to 14 ms
or `encode_screen_space` 15 to 20 ms.  Fewer tile workers (1 in place of 4: 62 frames) and a shorter thread switch interval change the count
by under 10%, so the interpreter lock is not what makes them.  cProfile on Python 3.12 profiles every thread, which put the loader's
glTF build into the render thread's profiles.


Wrong textures in the town (2026-12-06): a tile's `shadow_proxy` node (`OGLC_shadowOnly`: one mesh of the tile's solid triangles, stone
material) was drawn into the frame because the device pass did not read `Shape.shadowOnly`.  It covered the plaster, timber and roof
shapes drawn from the store, and z-fought the window mullions under the temporal jitter.  A shadow-only draw is now a caster and no other
list's member (`tests/unit/backends/webgpu/test_webgpu_shadow_only.py`).  The cause was found by drawing the store's runs and the unpooled meshes
separately in the town capture; a scene of hundreds of distinct multi-map materials through the store, with and without the texture
table, with shapes replaced every frame, draws as the shapes drawn one at a time do.

Measured after the shadow-only fix (Radeon 8060S, 3840 by 2160 from 1920 by 1080 with `OPENGLCONTEXT_TAA=taau`, all three ray options, 60 s walks):

| run | fps | median ms | p95 ms | p99 ms | frames over 33 ms |
|---|---|---|---|---|---|
| town | 66.8 | 13.4 | 26.8 | 38.7 | 77 of 4041 |
| town, `--target-fps 62` (3 runs) | 77.4 to 77.8 | 11.8 | 19.7 to 20.2 | 31.7 to 32.4 | 38 to 39 of about 4700 |
| forest | 66.6 | 13.6 | 27.6 | 34.7 | 37 of 2664 |

The proxy was the largest draw in the frame (the tile's solid triangles as one mesh of 500,000 to 650,000 indices, each tile), so the median fell
from 17.5 ms to 13.4 ms without a change to the rest of the pass.

glTF roster on Vulkan against the blessed baselines (2026-12-06).  `oglc-gltf-regression` renders on desktop GL unless it is told otherwise, and
the repository has no gate that renders the roster on Vulkan; the roster's own settings (shadows off, a cube background) also hide much of what
the demo shows.  A run of the tool with `OPENGLCONTEXT_API=vulkan` and `OPENGLCONTEXT_BACKEND=vulkan` over the main checkout's `gltf_baseline`
(the `reg.py` driver in the session scratchpad wraps `renderregression.capture_environment`) flagged 7 views on Vulkan and 1 on GL.  Found and
fixed from it and from the demo:

- `Shape.shadowOnly` was not read, so a tile's `shadow_proxy` was drawn in the frame (stone walls over the town, mullion flicker).
- `visible` false (`KHR_node_visibility`) was not read by the walk (NodeVisibilityTest).
- `context.gltf_exposure` was not applied to the lit frame (PlaysetLightTest blown out).
- A scene whose fields are set each frame (`KHR_animation_pointer`) spent the whole per-frame build budget on the first shapes it asked about
  and drew the rest never (AnimationPointerUVs drew two of five columns); the budget is now shared and a deferred shape keeps its last static.
- Morph weights were never seen after a mesh was first drawn (MorphStressTest, SimpleMorph).
- A glTF mesh of points or lines was reported as drawing no triangles and left out; it is drawn unlit (PrimitiveModeNormalsTest).
- The viewer's default tilt looked up by 0.10 rad, putting the model below the middle of the frame (`framing.DEFAULT_TILT`).

Reported and not reproduced offscreen: models right of the middle and no model label in a window of 3840 by 2160 on Wayland at a 1.45 scale
(a 5568 by 3132 offscreen run with the same options is centred and labelled), BlinkingBlueLight (the bulb's region changes between frames on
GL and on Vulkan alike), diffuse transmission (present on Vulkan with each ray option), sheen (the same on GL and Vulkan under the demo's sky).
Not a Vulkan difference: no global illumination in Sponza (neither path draws it by default); the dark halo on the back-facing checkmark of
NegativeScaleTest and TextureSettingsTest is on desktop GL with shadows on, on develop as well.
Left: points and lines are unlit on Vulkan where GL lights them.

## CPU of the showcase frame, 2026-12-07

`oglc-showcase`, hero path, 3840x2160 from 1920x1080, Radeon 8060S; the CPU is the draw call's thread time. The cars of the scene
were not driving in the figures that came before (the pass did not bind the scene's `TimeSensor`s), so the later figures hold more
work: two cars of 80 shapes move each frame.

| | CPU median ms, before | CPU median ms, after | frame ms, before | frame ms, after |
|---|---|---|---|---|
| every feature on | 27.1 to 31.7 | 24.1 | 80.9 to 89.8 | 86 (GPU bound) |
| emissive lights, fog, rays, weather and GI off | 22.7 | 20.3 | 27.6 | 29.1 (GPU bound) |

Landed (each with its test in `tests/unit`): moved static shapes are written to the store's columns (`webgpustore.move`, `Changes.take_moved`;
50 moved shapes among 600 cost 0.46 ms of `prepare` where 1.3 ms was; with the sun's shadow maps on, a frame in which any caster
moves plans every caster's draw again, 3.2 ms for 50); the ray scene takes the fixed placements as one `RayBlock` and builds its
top level structure in place (`RayScene.version` counts the changes, `serial` the structures); the lights of a view are listed by
`tile_lists` in the native loop (6.4 ms to 0.3); the lamp rows, the emissive lights and the stored casters are kept while nothing
changed; the settled walk looks at the statics that wait for a picture instead of asking every shape every thirty frames; one
pyramid of the depth is shared by the reflections and the bounce light (10 passes a frame); the Vulkan device binds each vertex
and index buffer once a pass, makes the barriers of a pass in two calls, and one barrier a frame for its uploads; the collector
is off while the showcase builds its scene and the scene is frozen (a full collection took 127 ms, twelve of them in the build);
the texture mapping and layers of a material depend on its node with one subscription (92,000 dispatcher connections for 610
shapes became 10,000); the pass binds the nodes of its scene that are bound to a context, which makes a `TimeSensor` route work.

Where the frame goes now (thread ms, every feature on): `shape_draws` 3.7 (the 69 skinned and blended figures are single draws),
`plan_shadows` 2.2 (the cars' headlamps move four cube maps each frame), `upload_rays` 2.0, `encode_prepass` 2.3, `encode_lit_gbuffer` 1.4,
`encode_screen_space` 2.0 (17 passes), `upload` 0.8, `encode_bloom` 0.6; 64 render passes a frame.

Open, in order of what the numbers say: shadow maps for casters that move (a cache of the static casters' depth, copied into the
map each frame, with the movers drawn over it, in place of every caster's draw again); the single draws of skinned figures through
the native recorder, or their static poses as runs; the screen-space passes as fewer render passes; the first-build cost of a
shape (0.8 ms, of which the material's `_material_factors`, `texture_layers` and `texture_mapping` are half).

NodePerformanceTest (10,000 nodes, meshes, materials and textures), `oglc-gltf-regression --api vulkan`: 114.8 s before, 28.6 s now. The
device's memory pool searched its free ranges in Python (46 of 62 s of building at the first measure); a scene's first frames build
in slices of 250 ms.


## CPU of the showcase frame, second pass, 2026-12-08

`oglc-showcase`, hero path, 3840x2160 from 1920x1080, every ray option, Radeon 8060S.  The scene is 778 shapes, 642 of them held by the static
store, 54 skinned figures (101 single draws) and 5 crowd groups.  `base` is the tree before this pass with the native build it had, `head` this
pass.  The machine and its GPU are shared with other jobs, so the figure to compare is the CPU time of the draw call's thread (median ms).
The runs were made one after the other under `/tmp/gpu.lock`; the first four of them (the GI off pairs) overlapped other runs of mine, so the GI off
figures are those of the stage-timed pair, which carry the cost of the timers, and of three runs of the head alone.

| run | base | head |
|---|---|---|
| hero, GI off, CPU (stage-timed pair) | 39.3 | 29.9 |
| hero, GI off, CPU, head alone (three runs) | | 27.8, 29.1, 29.9 |
| hero, GI off, frame ms (median / p99 / slowest) | 40.1 / 60.0 / | 36.3 / 55.7 / |
| hero, GI off, frame ms, head alone (mean / p99 / slowest) | | 49.9 / 98.6 / 102, 40.2 / 53.1 / 54.9, 37.0 / 41.4 / 51.6 |
| hero, GI on, CPU (two runs each) | 38.9, 41.3 | 31.2, 26.5 |
| hero, GI on, frame ms (mean / p99 / slowest; two runs each) | 41.5 / 50.5 / 67.8, 42.2 / 51.2 / 56.0 | 41.4 / 46.5 / 77.0, 41.3 / 43.5 / 44.1 |
| `oglc-bridge` underpass, CPU / fps / p99 (no shadow plans in head) | 29.5 / 34.1 / 36.5 | 29.2 / 33.5 / 41.9 |
| town walk, CPU / fps / p99 | 11.25 / 75.2 / 35.5 | 10.75 / 73.3 / 37.8 |

The same walks drawn by the two trees side by side, which puts the same load on both, gave CPU medians 34.9 to 26.2 (hero, GI off), 41.6 to 31.5
(GI on), 37.9 to 33.2 (bridge underpass) and 54.5 to 44.1 (bridge quay); the bridge's CPU with the stage timers on is 46.8 to 37.5.  The shadow
maps' plans are in the last of these and the first of the table is without them.

The thread's CPU time includes the time the driver spends waiting for the GPU, so a walk the GPU limits shows a CPU about equal to its frame (the
bridge at 29.5 and 29.2 ms in the quiet runs, a frame of 29.4 ms), and the CPU saved is hidden; the runs side by side, where both trees are
slowed by the load, show it (bridge underpass drawn one after the other with the machine at a load of 4 to 8: 54.0 and 53.2 ms of CPU for the
base, 40.6 and 28.7 for the head).

The frame is the GPU's from here on this machine: the GPU time of the hero path with the GI off is 35.9 ms now (lit pass 15.5, reflection trace
7.2, sampled shadows 2.5) and 41 ms with it on, against a CPU of 28 to 30 ms; the frames are 37 to 41 ms.  The town's CPU is the store's runs
and did not change.  The bridge's CPU at rest is shadow maps and loose draws (below).

What the profile found, in the order of its size:

- The settled walk of the store (`_Settled`) was off in any frame that drew a crowd from columns, so the 778 shapes were each asked for a path
  matrix and a store entry every frame (905 `transformMatrix` calls a frame, 12 microseconds a shape).  A walk is now kept with the crowd's
  members it was made with.  `shape_draws` 10.8 to 6.3 ms.
- The 101 single draws of skinned figures and blended shapes, and the draws of the shadow maps, went through the Python recorder (pipeline key, bind
  group key, four vertex binds, a draw), 25 microseconds each; 228 draws a frame in the showcase and 990 in the bridge.  `MeshPlan` keeps what a draw
  binds for the static it is made from (a shadow map's draw, for its mesh) and the state of the pass, and `record_meshes` in `native/render_core`
  records the draws of a pass in one call.  `encode` 8.0 to 3.6 ms in the showcase and 16.4 to 7.8 in the bridge; the pipeline keys are 876 lookups
  of a tuple of the pass's state in the bridge, 114 pipelines made by the draws that stay with the Python recorder.
- `webgpumaterial.omissions` read a 400-byte block with NumPy for each of those draws (86,000 calls in a 380 frame run, 8 microseconds each);
  its answer is kept by the block.
- The crowd table and the settled walk compared the 1556 shapes and paths by building two tuples and by a generator; they compare them with
  `operator.is_` over `itertools.chain`.
- The lit pass was drawn after a pass that only cleared the G-buffer; it clears as it begins.  The depth pyramid is made to its first level where
  the reflections are traced by ray query: 8 passes a frame less, 0.35 ms of CPU.  A frame is 41 passes at 1080p where it was 51.
- `native/render_core` was found built before `tile_lists`: the lights of a view were listed in NumPy, 6 ms where the native list takes 0.3.

Long frames.  A frame that meets shapes it has not drawn before made sixteen of them whatever they cost (`STATIC_FREE`) and only then
looked at the clock, and a shape of the showcase takes 20 to 27 ms to make: its mesh, and maps of 1 to 2 megapixels that are decoded, hashed
and uploaded.  Sixteen of them are 320 to 430 ms in one frame, the length of the stalls seen after the first frames.  `_BuildBudget` now makes
the first, then up to sixteen while the frame has spent under `STATIC_FREE_SECONDS` (16 ms), then to the 4 ms budget.  A test makes shapes of
10 ms each arrive after the first frames and finds at most 3 in a frame (16 with the old rule).  A picture's hash was a third of the cost of
a map; it is made in eight parts on threads (7 ms for a 4096 by 4096 picture where 48 was).  Those stalls did not come back in the runs of one process:
the slowest of 821 frames of the hero path was 51 ms, all of 3686 frames over 150 s of the bridge's underpass were
under 59 ms, and the town walk's 4445 frames were under 66 ms (its stalls of 200 to 900 ms are in the first seconds, which are the loading
frames, slices of 250 ms by design).  Garbage collection (paced and frozen), the walk asked again every 600 frames, pipeline creation and the
ray scene's builds were looked for with `OPENGLCONTEXT_STALL_TRACE` in those runs and were not in a frame over 100 ms after the first frames.
With two processes drawing at once, frames of 450 ms appear in both trees: the card is shared.

A core dump found on the way.  The native loop kept the function pointers of a device by its raw handles.  A device made after another was
destroyed can be given the first one's handles by the allocator (122 times in 400 cycles of devices made and destroyed in random order), and
a table that still named the first called its driver's functions with the second's command buffers: that run crashed in `record_runs` at its
394th device, and three workers of a 4,800 test run crashed in the native recorders.  The table forgets a device when it closes and checks the
driver's address for a command at each call; 900 cycles with 76 reused handles ran clean, and 4,051 tests ran without a crash.

Left, for 60 frames a second (16.6 ms of CPU from the 28 to 30 here in the showcase, 37 in the bridge, and a GPU of 36 ms in the showcase's
hero path with the GI off on this machine): the CPU is a long list of items of 0.5 to 2 ms.  The showcase: the ray scene's per-frame placement of
the moving cars' and figures' shapes (`upload_rays` 2.2), the shadow maps of the posed figures (`plan_shadows` 2.2: a cascade fit and the cars'
cube maps each frame), X3D event routing for the animated figures (1.7), the scene walk's list (0.9), `mesh_draw` for 116 single draws (1.2), and
41 passes at 45 microseconds.  The bridge, after the plans: `plan_shadows` 7.7 (5.1 of it in the pass's own code, over the 253 loose casters; not read line by line yet),
`encode` 7.8, `shape_draws` 7.1 (253 single draws), `shadow_layer_draws` 2.6.  A native recorder of whole passes (pipeline, groups and the draws of
a plan as data, one call a pass), figures in the ray scene so that their shadows stop being maps, the single draws of figures as runs of the
store, and the caster comparison made from columns kept between frames are the changes that move more than a millisecond each.


## CPU of the showcase frame, third pass, 2026-12-08

Branch `vk-cpu3`, from `vk-combined` e4184e38 and merged with 119d18eb.  Each figure below is the median of 30 s to 60 s of a camera path on a loop,
read from the draw call's thread CPU time, with the other jobs of the machine at a load of 1 to 5 (the figures that are paired were run one after
the other under `/tmp/gpu.lock`, base first).

Building the native loop: `native/render_core` with the rustup of the earlier sessions
(`RUSTUP_HOME`, `CARGO_HOME` under the session scratchpad; `cargo build --release --target-dir <dir>`), the library copied as `opengl_render_core.abi3.so` to a
directory first on `PYTHONPATH`.  The copy has to be a new file moved into place: writing over a library that a running process has mapped crashes that process.

Where the CPU of a frame is measured matters.  At 3840x2160 from 1080p the hero and the bridge are limited by the GPU on the Radeon 8060S: the frame
interval and the draw call's thread CPU are the same number (hero 30.0 and 30.5 ms, bridge 37.1 and 38.3) because the driver spins while the GPU
finishes the frame before, so a Python saving there is spent waiting and shows nowhere.  The paired runs below are at 1280x720 from 640x360, where the GPU is
not what the frame waits for; the stage timers, which are wall times of the Python stages, show the same changes at 4K.

| walk (1280x720 from 640x360) | CPU median ms, base | CPU median ms, vk-cpu3 | CPU mean ms, base | CPU mean ms, vk-cpu3 |
|---|---|---|---|---|
| hero, GI off (2 pairs) | 19.96, 19.82 | 18.34, 17.39 | 23.7, 22.7 | 20.0, 18.7 |
| hero, GI on | 20.15 | 20.10 | 23.5 | 21.3 |
| bridge underpass (2 pairs) | 31.41, 25.98 | 23.91, 22.72 | 31.4, 26.2 | 23.3, 22.9 |
| bridge quay | 25.15 | 23.82 | 25.1 | 24.3 |
| garden (3 pairs) | 11.20, 13.76, 11.69 | 11.15, 12.19, 11.42 | 13.2, 16.1, 13.9 | 14.0, 14.8, 14.6 |

A later pair of pairs on the final head (the machine was at a load of 3 to 5 from other jobs, and the bridge's base ran 31.3 and 17.3 ms in two runs of one build,
so only the hero and garden rows are read): hero GI off 17.16 and 18.32 ms against 17.50 and 15.44 (means 19.2 and 21.2 against 18.7 and 16.1, p99 41.5 and 42.6
against 32.7 and 29.8), garden 11.25 and 9.29 against 10.43 and 8.86.

The first stage-timed profile of the base (4K from 1080p, self time of each stage, ms) ranked the hero by `encode` 4.2, `shape_draws` 5.1, `upload_rays` 4.0,
`plan_shadows` 2.9, `shadow_layer_draws` 3.2; the bridge by `encode` 7.4, `shape_draws` 6.9, `plan_shadows` 6.1, `upload_rays` 3.5, `shadow_layer_draws` 3.2.  cProfile
over the hero put the scene walk (`SceneWalk.walked`, `_resolve`) at 4% of the frame, the three TimeSensors' event routing (`DoEventCascade`: field sets,
dispatcher sends and routes in pyvrml97 and pydispatcher) at 4%, `scene_mirrors` at 2.5%, and 67 render passes a frame at 27 microseconds each, 4%.

What changed, with its stage figure (4K from 1080p, base to head):

- A shadow map's single casters are one draw (`passes/webgpucasters.py`, `RenderPassEncoder.draw_mesh_set`, `record_mesh_set`, `register_plan`).  The casters of
  the maps, instanced batches included, are columns; a map tests every box against its frustum in one call and makes its records and blocks from arrays.  The
  1216 `_Draw` objects a hero frame made for its maps and the Python recording of them are one call a map.  `shadow_layer_draws` 3.19 to 1.46 (hero), 3.17 to 0.58
  (bridge underpass), 3.51 to 0.67 (quay); `encode` 4.2 to 3.8, 7.4 to 6.4, 7.9 to 6.9.  The columns are built when the casters change, which costs
  `shadow_casting` 0.3 to 1.4 (hero) and 0.6 to 1.4 (bridge), so the shadow total of a frame is 6.4 to 6.9 (hero, GI off), 9.0 to 6.1 (hero, GI on), 9.9 to 8.3
  and 10.6 to 8.8 (bridge), 3.9 to 3.3 (garden).
- The motion pass's draws of moved shapes name their static's token and are recorded through `draw_meshes`: 107 (hero) and 261 (bridge) draws a frame left the
  recorder that binds each draw itself (`WebGPUPass.pipeline` 0.24 to 0.04 and 0.54 to 0.01).
- `SceneWalk.walked` asks the parts that hold a node that chooses its children and no other part.
- A caster's bounding points are made double precision once for the volume (`webgpushadow.points_of`).

What did not pay: the CPU at 4K, for the reason above; the garden, whose maps hold few casters, which is where the columns' fixed cost shows (medians equal,
means 0.8 ms over in the last three pairs).  A strong reference to a bounding volume kept the previous volume of an edited shape alive and made the next frame's
shadow inputs differ once more, which `test_webgpu_shadow_reuse` found; the cache holds weak references.

### Frames over 33 ms

Method: `tail.py` of the session scratchpad (a row for each frame: the interval, the draw call's wall and thread time, the self time of 45 stages, the
collector's pauses by generation, the GPU time from two timestamps, and the number of casters whose world or pose changed), and an analysis that names for each
frame over 33.4 ms the stage whose time exceeds its median by the most.

1. The three-frame period in the intervals of the earlier harness (`benchall.py` with `gpustamps.py`) is made by the harness.  `gpustamps` keeps four
   query pools and takes one for each `begin_frame`, and the compute poses of `Population.update` (`submit(counted=False)`) are frames of their own: after
   a posing frame the pool a frame asks for is that of a frame submitted one or two frames before, and `vkGetQueryPoolResults` with `WAIT_BIT` waits for it.
   `VulkanDevice.begin_frame` took 10 to 37 ms in every third frame, and the intervals of the hero were median 31.0, mean 33.9, p99 77.7 ms with the stamps and
   median 32.3, mean 33.0, p99 60.4 ms (maximum 67 ms, none over 100 ms) without them, from the same code.  A ring of 24 pools or a pool for the counted frames only
   removes it.
2. What remains is a CPU spike in every third frame, hero and garden alike.  `Population.update` poses the figures that are due (15 or 16 of the figures
   in the hero's view, in the same frame: 2 to 5 ms with `Cast.update` 1 ms), and the frame after it holds the figures' new worlds: the casters' inputs differ,
   so the shadow plan makes its caster columns, the arrays the cascades are fitted to (`stored_caster_arrays` 2.4 ms, of the moving cars) and the draws of every map
   again (`shadow_casting` 2.5, `shadow_layer_draws` 2.2, `plan_shadows` +2.4, `encode` +1.5, `plan_motion`, `place_moved`, `FrameRays.update` +5 in the
   garden).  Thread CPU by phase of the frame number modulo 3: 36.9, 16.9, 28.8 ms (hero), 43.3, 21.4, 22.8 ms (garden).  The figures of one rate are due together
   because a figure that is frozen and then live begins at once and `PoseSchedule` then keeps its period, so they stay in step.  Spreading them over the frames
   without more would make every frame pay the whole rebuild, which is a cost of all the casters and not of the ones that changed.
   On the final head, without the stamps: intervals median 32.3, mean 32.5, p95 53.8, p99 58.7, maximum 68.5 ms (stage timers on, CPU median 31.3); thread CPU by
   phase of the frame number modulo 3: 41.0, 16.3, 31.3 ms.  `stored_caster_arrays` fell from 2.4 to 1.55 ms in the pose frames.
3. The collector: 718 young collections of 2.1 ms (one for every 2.7 frames, 1.5 s in 60 s) and a collection of the first generation every 27 frames of 10 to
   18 ms (66 of them, 0.9 s).  The objects they scan are those made since the last and still held, some 700 containers a frame.
4. Single frames over 40 ms: `shadow_casting` 14 to 15 ms and `plan_motion` 18 to 28 ms and `shape_draws` 10 to 17 ms in frames in which the collector ran (the pause is in
   those stages' self time).

Left, for the tail: the shadow plan made from the casters that changed and not from all of them (columns that are patched, arrays of the cars' points kept apart from
the figures'), the pose schedule's figures spread over the frames once that holds, and the collector's survivors per frame (what is allocated and kept for a few
frames is the draws, plans and groups of the frame) removed at their source.

Left, for the median (28 to 30 ms at 4K from 1080p, about 18 ms hero and 23 ms bridge when the GPU is not waited for): the scene walk's `_resolve` and `current` (2 ms), the
moving cars' ray placements (`FrameRays._gather`, `_placements_of`, `scene.set`: 3 to 4 ms), the 116 single draws of figures and the 115 unpooled shapes of the bridge that are
instanced in `collapse` each frame (they have a content key and so no place in the mesh pool; as entries of the static store they would cost the Python of no frame), event routing of the
TimeSensors (1.8 ms, in pyvrml97's field sets and the dispatcher), 67 render passes a frame (1.8 ms), `scene_mirrors` and `level_walk` (1 ms each).

### Frames over 33 ms, second pass

The three-frame period of the CPU is made by the offscreen driver.  The offscreen `vulkan` window system runs `WindowSystem.drawRequestedFrames`, which does not defer
redraws as the window's `mainLoop` does (`deferRedraw`), so each `triggerRedraw(True)` of an idle phase (the camera path in `OnIdle`, the animations' hook) drew a frame there
and then, before the rest of the idle phases had run: three draws to each step of the world (counted in the garden: one `Population.update` of 100 ms, the step clamped, to
every three `OnDraw`).  Every benchmark of this tree and of the earlier passes drew the world at that cadence: two draws in three show the same camera and poses, which is why the thread CPU by
phase of the frame number was 41, 16 and 31 ms and why the figures seemed to be posed in lockstep.  `drawRequestedFrames` now defers redraws while it runs, and `oglc-showcase`,
`oglc-bridge` and `oglc-garden` keep the loop in its idle phases every frame while a camera path plays (`wantsMoreFrames` is true while `playing`), so a run has the frames of a window.

The frame-time series at 4K from 1080p with the world advancing every frame (no GPU stamps, stage timers on; intervals in ms):

| series | median | mean | p95 | p99 | max | over 33 ms | thread CPU median |
|---|---|---|---|---|---|---|---|
| hero GI off | 56.0 | 55.0 | 69.3 | 88.7 | 120.0 | 99.7% | 50.1 |
| hero GI on | 41.4 | 41.1 | 52.4 | 58.2 | 66.7 | 83.3% | 38.0 |
| garden | 40.6 | 37.7 | 44.5 | 47.0 | 50.9 | 74.9% | 33.4 |
| bridge underpass | 39.3 | 38.1 | 46.1 | 48.4 | 60.3 | 78.1% | 36.6 |

(the hero GI off run was made while another job loaded the machine; GI on is the lighter figure.)  The tail is gone, since mean and median now agree and p99 is 1.15 to 1.25 times the median for
the garden and the bridge, and what is left is the frame's own cost, which is the cost of the frame that advances the world (the 41 ms of the stage-timed hero in the table above, against its 31 ms median):
the stage-timed hero frame holds the shadow plan made from all the casters each frame (6 ms), `Population.update` and `Cast.update` (5 ms), the cars' ray placements and `place_moved`.  A frame of 12 ms of CPU
needs those made from what changed.

The earlier series, on the three-draw cadence, with the poses spread (`PoseSchedule`: a figure that begins at once is due again by its phase) and the collections made at the frame boundary
(`gcpacing.Pacing(between_frames=True)`, `OPENGLCONTEXT_GC_BETWEEN_FRAMES=1`), intervals in ms:

| series | median | mean | p95 | p99 | max | over 33 ms | gc ms in 60 s |
|---|---|---|---|---|---|---|---|
| hero GI off, before | 32.3 | 32.5 | 53.8 | 58.7 | 68.5 | 43.6% | 2337 |
| hero GI off, poses spread | 31.7 | 33.3 | 52.8 | 57.2 | 73.7 | 39.7% | 2202 |
| hero GI off, and boundary collections | 31.0 | 32.8 | 54.5 | 62.0 | 72.2 | 37.4% | 1518 |
| hero GI on, poses spread | 33.6 | 38.3 | 56.8 | 62.4 | 74.9 | 52.6% | 1995 |
| hero GI on, and boundary collections | 33.2 | 38.7 | 57.6 | 68.2 | 75.5 | 45.3% | 1622 |
| garden, before | 24.1 | 32.1 | 57.0 | 59.7 | 64.5 | 33.3% | 14 |
| garden, poses spread | 22.2 | 29.5 | 48.8 | 53.8 | 59.8 | 33.3% | 13 |
| garden, and boundary collections | 22.2 | 30.1 | 48.5 | 58.8 | 65.0 | 34.0% | 505 |
| bridge underpass, before | 39.4 | 36.6 | 46.9 | 48.7 | 54.3 | 70.1% | 33 |
| bridge underpass, poses spread | 38.7 | 37.2 | 46.4 | 49.2 | 52.5 | 73.3% | 33 |
| bridge underpass, and boundary collections | 38.8 | 37.7 | 46.6 | 50.3 | 55.2 | 75.3% | 319 |

Neither change moves the tail on that cadence, which posed the figures once in three draws whatever their phases, and the collection at the boundary lowers what
the hero's collector spends (1.5 s against 2.2 s) and raises the garden's (a young collection every third frame where the program made few objects), so it is off unless asked for.
The bridge has no collector's time to speak of (33 ms in 60 s) and no periodic spike: its p99 is 49 ms against a median of 39 (CPU and GPU together).


## CPU of the showcase frame, fourth pass, 2026-12-08

Branch `vk-cpu4`, from `vk-cpu3` 8c5eebbe.  The frame that advances the world (figures posed, cars and trees moved, shadow casters that moved) was profiled
first, with the offscreen loop of the third pass that draws it every frame.  Stage times are the self time of each Python stage, in milliseconds a frame.

### The profile of the base (4K from 1080p, `oglc-showcase` and `oglc-garden`, ray options on, the machine at a load of 8 to 11)

| stage | hero GI off | hero GI on | garden | bridge underpass | bridge quay |
|---|---|---|---|---|---|
| `plan_shadows` | 4.97 | 5.34 | 3.00 | 6.20 | 6.69 |
| `shape_draws` | 4.60 | 4.68 | 5.60 | 6.90 | 7.30 |
| `upload_rays` | 4.21 | 4.18 | 7.84 | 3.83 | 3.88 |
| `encode` | 3.70 | 3.87 | 2.40 | 5.74 | 6.03 |
| `prepare` and `_prepare_part` | 4.05 | 4.05 | 1.77 | 2.37 | 2.66 |
| `shadow_casting` and `shadow_layer_draws` | 2.66 | 3.00 | 0.82 | 1.31 | 1.44 |
| draw call, thread CPU median | 34.8 | 36.2 | 28.0 | 35.0 | 37.5 |
| the loop outside the draw call (`Cast.update`, `WindSway`, TimeSensors) | 3.2 | 3.6 | 4.4 | 2.5 | 3.7 |

What the frame holds, counted with `diag.py` of the session scratchpad: the hero draws 99 skinned figures a frame as single draws (every one of them has a
crowd key of its own, the textures of its figure being its own, so `crowd_batches` took none of 114), 128 shapes that moved lately, about 1,500 held shapes and 26
other loose casters; the garden has about 370 swaying shapes (`WindSway` sets about 130 rotations a frame, 24 times a second) and 60 figures; the bridge
has 152 skinned figures and 102 unpooled shapes with a content key.  Two scans of every held shape ran each frame, `tuple(compress(map(id, stored), ...))` for the
fixed placements of the ray scene and for the shadow arrays (1.35 ms each at 1,500 shapes), and `FrameRays.update` gathered a tuple, a key of bytes and a
`RayPlacement` for each moving shape each frame (the garden's 370 placements were 7.8 ms, 3,200 young objects that live a few frames).

### What changed

- Ray placements of the shapes that moved lately are columns (`RayColumns`, `webgpurays.Moved`): mesh, mask and hit record once for as long as the set is the same,
  the places written from the store's `worlds_at(slots)` with one assignment, and the instance records of `VulkanRayScene` made from the array.  Software adapter,
  `FrameRays.update` with 400 moving placements: 1.90 ms as tuples, 0.17 ms as columns (`rays_bench.py`).  4K from 1080p, `upload_rays` 4.21 to 1.11 (hero) and 7.84 to 0.90 (garden).
- What a frame asks of every held shape (casts, in the ray scene, moved lately, the column) is asked once while the walk is kept (`_Settled.token`, `moving`, `slots`):
  the two 1.35 ms scans and the column read of `StaticStore.runs` are gone from a settled frame.
- A shape posed by a skeleton is a crowd from one figure (`crowd_minimum`), so the hero's 99 figures are 99 groups of one drawn from columns, and the records of all
  groups are worked out in one stack (`blocks_of`), the boxes of all groups placed in one stack (`world_corners_of`).  Software adapter, 640x360: hero `shape_draws` 3.28 to 1.52,
  `plan_shadows` 3.92 to 2.00, `plan_motion` 0.94 to 0.34, `crowds_from_columns` 0.46 to 1.39.  The three stages save 4.3 ms for 100 figures (43 microseconds each) and the columns cost 14 microseconds a figure.  The same rule for shapes that are not posed made the bridge slower (a software-adapter
  stage sum of 21 to 29 ms: 270 groups at 27 microseconds each against loose draws that `collapse` instances), so it is for posed figures only.
- A latent defect the change exposed: a group of columns kept drawing a figure that left the compute pass's crowd without writing its pose (`CrowdGroup.pose` did not look
  at `skin_is_computed`); it is reached by a crowd of four or more as well.  `test_a_figure_taken_out_of_the_crowd_is_posed_from_its_own_matrices_again` runs with 2 and 5 figures.

Software adapter at 640x360 (the Python stages are the same code and the same work as at 4K; the GPU is not waited for), thread CPU median of the draw call, base to head:
hero 26.3 to 20.5 ms, garden 20.4 to 15.9, bridge quay 27.4 to 24.7; the bridge underpass is 26.9 and 35.9 for the base and 32.0, 39.5 and 27.0 for the head in
five runs, which the machine's load does not let a difference be read from.

### What did not pay, and the decisions

- The garbage collector's thresholds: young collections every 10,000 allocations instead of every 2,000 took the frames that hold a collection from 47% to 11% and the
  collector's time in 60 s from 2.54 s to 2.13 s (hero, 4K from 1080p), the median frame and the p99 unchanged and the longest pause from 19 to 26 ms.  The cost of a collection is the objects
  it scans, so only what is allocated and kept per frame lowers it; the default stays.
- At 4K from 1080p the draw call's thread CPU is the frame interval where the GPU limits the frame (the driver spins), so the saving of `upload_rays` in the garden does not
  move the median there (26.3 ms before and after in `tail.py`); the stage times and the software adapter show it.
- A native per-frame step for the caster, placement and pose columns: the columns are already NumPy arrays and the step is a few array operations (400 placements, 0.17 ms: 0.4 microsecond
  each), so a Rust kernel for them saves under 0.1 ms.  What is left is Python walking objects (the scene walk, `shape_draws` for the shapes that are not crowds, `Population` and `Crowd.update`
  for each figure, the field sets of `WindSway` and the TimeSensors), which a kernel does not reach without the scene graph's objects being columns.

### Left for 12 ms

Per frame, 640x360 software adapter, hero after the changes: `encode` 2.9, `Crowd.update` 2.4 (a loop over the figures and their layers, 12 compute dispatches of 5 buffer writes each), `plan_shadows` 2.0 and
`shadow_layer_draws` 2.0 (19 maps, the culling of every caster for each, 100 one-figure batches), `shape_draws` 1.5 (the 13 blended shapes and the walk), `crowds_from_columns` 1.4,
`prepare` 1.7, the loop outside the draw (events 0.6, `Cast.update` 0.6, `Population._pose_rows` 0.3).  The garden's `WindSway` sets about 130 fields a frame
(3.0 ms in `_frameAnimations`: a dispatcher send, three receivers and a cache clear each), and `place_moved` takes 3.0 ms to work the paths' matrices of the shapes under them.
Changes that move more than a millisecond each: figures whose pose columns the `Population` owns (no `mixer`, no field set per figure), the shadow plan made from the casters that changed
and kept maps whose casters in their frustum did not (19 maps are drawn each frame), a `WindSway` that writes the matrices of its groups where a transform is not read by anything else,
and skinned figures in the ray scene so that their shadow maps are not drawn.

### Later changes of the fourth pass, and the numbers on `vk-combined` 71c1c112

- Shadow casters that are one draw of a mesh at a place are kept columns (`WebGPUPass.steady_casters`); a map reads them and the frame's own columns, so a frame in which a figure moved asks nothing of the casters that stand still.
- A posed figure that is a crowd of one is a single caster of each map, recorded with the other single casters (one-figure instanced batches were a draw each: `encode` +1.5 ms in the garden, 2.97 to 2.33 and
  `shadow_layer_draws` 0.59 to 0.23 on the software adapter after).
- `scene_mirrors` keeps the mirrors of the frame before where the frame's shapes and paths are its objects; `_resolve` reads which shapes have a geometry and which lights are on in two passes of C calls.
- The bridge's cars and launch are static unique meshes held by the store like the hero's (their `_pool(moving=True)` made them content-keyed loose shapes, instanced in `collapse` each frame).
- `test_showcase_garden`: the settled frame of the garden without traced bounce light waited 80 frames, and a loaded machine needs more to make every shape (400 now); the test failed on the base under load the same way.
- The device losses (`VK_ERROR_DEVICE_LOST`, a GPUVM fault reported as innocent) of the first head runs, 7 of 9 on one build, are the instance-buffer write behind the build that reads it, which vk-fault's fix (bfcf2752) answers: three runs of the head after the merge (cc2) and three of the base lost no device.
  Frames that rebuild the top level structure every frame made it frequent.

Stage times at 4K from 1080p, `vk-combined` 71c1c112 against `vk-cpu4` after the merge (`finH`; one run each, the machine at a load of 3), self time in milliseconds a frame:

| stage | hero GI off | hero GI on |
|---|---|---|
| draw call, thread CPU median | 32.1 to 29.8 | 39.2 to 39.0 |
| Python stages, sum of self times | 33.6 to 31.7 | 39.2 to 37.7 |
| `plan_shadows` | 4.81 to 3.02 | 5.45 to 3.86 |
| `shape_draws` | 4.00 to 2.35 | 3.91 to 2.52 |
| `upload_rays` | 3.81 to 1.03 | 4.08 to 1.18 |
| `encode` | 3.29 to 3.89 | 4.16 to 4.82 |
| `shadow_layer_draws` | 1.84 to 2.67 | 3.00 to 3.84 |
| `crowds_from_columns` | 0.65 to 2.07 | 0.74 to 2.23 |

Frame interval of the hero (60 s, no GPU stamps): GI off 35.6 to 33.6 ms median (`finH`), GI on 42.2 to 42.4 median, 41.4 to 40.3 mean, p99 59.5 to 57.2, share over 33 ms 82.3% to 75.4%.
A group of one costs 20 microseconds a frame in `crowds_from_columns`, 0.8 ms in the maps' draws and 0.7 ms in `encode` for the hero's figures at 4K, which is most of what the
other stages save; at 640x360 the figures are fewer and the same change saved 5.8 ms.  At 4K the hero's CPU stays at 29 to 39 ms and the GPU's 23 to 28 ms, so the frame is the CPU's.

The town walk (`worldbench.py town`, 4K from 1080p, 40 s): `119d18eb` without the loop fix 75.1 and 75.6 fps (12.1 ms median, CPU 10.8); with it 66.2 and 65.6 (13.9, CPU 11.4);
`71c1c112` 65.7 and 66.0; `vk-cpu3` 65.5 and 65.6; this branch 66.1.  The drop from 76 fps is the loop fix, which makes the town's world advance in every frame it draws; the cpu3 changes cost it nothing.

What stops 12 ms: the sum of the Python stages is 30 to 38 ms in the showcase at 4K, in about thirty stages of 0.5 to 4 ms.  The largest are `encode` (4 to 5, one `MeshDraw` and a plan lookup for each
draw of each pass: about 660 a frame in the hero), `plan_shadows` with the maps' draws (6 to 7, 19 maps a frame), `Crowd.update` (1.5 to 2.4, a loop over figures and layers) and the loop outside the draw (3 to 4).  Each needs the
objects it walks to be columns (draws as one array a pass, the poses as columns the `Population` writes, maps kept where their casters did not move) and not the Python of one more stage.



## Shadow maps of a traced frame, 2026-12-09

Branch `vk-shadows`, from `vk-combined` b37b5832.  Method: a stage-timer probe (self time of `plan_shadows`, `shadow_layer_draws`, `shadow_casting`, `shadow_casters`, `shadow_lamps`,
`stored_caster_arrays`, `steady_casters`) and `scripts/gpu_pass_profile.py` over the showcase paths at 3840x2160 from 1920x1080 with the three ray options, the base and the head run one after the
other, three pairs for the hero with GI off and one for each other path.  The GPU lock was held for hours by an idle process (`frame_figures.py --hold`), so these runs did not take it, at loads of 4 to
20 from other jobs; the machine's speed drifted by 40% between two sessions (the hero's base sum of the shadow stages was 11.4 ms in one and 7.3 in the other), so only the pairs run together are compared.

What the maps held before (hero, settled): 19 maps a frame, drawn in 12 to 19 passes a frame.  The first 4 lights that cast take the maps: a spot (the neon sign, 2048 by 2048) and three
street lamps 12 m apart at 84, 72 and 60 m from the forecourt, each a cube of six faces at 1024 by 1024 (a spot of 1.2 radians is wider than one perspective map).  With the shadows traced the maps hold
only what rays do not meet: 61 batches of posed figures and 147 walls of the skyline's levels of detail (`visibleToRays` false, in the ray scene by the `RayProxy` that stands for them, so cast twice).
The planes were fitted to every caster of the scene, 0.15 to 1,100 m, and the faces of a cube drew 109, 29, 0, 0, 40 and 43 casters.  The maps were drawn again in 78% of frames: the figures move,
and the cars' lamps (in the lights' own list) move, so the plan was made again, and every layer's key held the one set of casters.

Findings, each read from the stage timers or the pass counts:

- GPU: the shadow passes are 0.30 to 0.36 ms of the hero's frame (10.3 passes of 1024 by 1024 at 0.025 ms) and 0.15 to 0.22 ms of the garden's and the bridge's (three cascades of 2048 by 2048).  Dropping
  maps does not move the GPU's frame.  The cost is the CPU's: 7.3 to 11.4 ms a frame in the hero's shadow stages.
- Every light class with a ray (the first 8 that cast: the sun, the first lamps) or a sampled shadow has traced shadows, so no light class has map shadows alone where the device has ray queries.
  What the maps add are the shapes rays do not meet: posed figures, water, lines and points, shapes with `visibleToRays` false, and the casters of layer nodes.
- The sun's cascades of a traced frame hold figures only.  The garden and the bridge draw their three cascades in every frame (the camera moves, and the figures); the cascades are fitted to the figures'
  depth range, and a figure is in one of them, so fewer cascades would draw the same figures once each at a lower resolution.  Not changed.
- In the garden the base's maps differed from the frame with no maps over the whole picture (mean 0.59 levels, the foliage's fine detail, against a repeat's 0.21 and 0.25 for the new maps): a map fitted to every caster of the scene
  gives a receiver far from every figure a bias in a deep depth range.  The new maps' picture equals the frame with no maps except where a figure shadows the ground.
- A receiver beyond a cube map's far plane was shadowed by it (the compare against a depth of 1 failed).  The old far plane was past every caster of the scene; a plane fitted to the figures is not, so
  `cube_shadow` returns lit past depth 1 in the traced variants of `pbr_lit`.

Changes (`passes/webgpushadow.py`, `passes/webgpupass.py`, `_lit_shadows.slang`; the policy is `map_policy`, `plan_shadows(needed=, previous=)`, `map_keys`, `snap_planes` and `boxes_in_reach`, with no device):

- A traced frame fits its maps to the boxes of the casters they hold (`made.drawn`), and a light takes a slot where one is within its range (the distance at which it falls to 1/255).
- The planes of a spot or cube are on steps of a quarter octave and are kept while the casters stay between them.
- A map whose frustum holds no caster is a cleared depth with one key (`EMPTY`), drawn once.
- A map that sees no moving caster (posed, instanced, clipped or waved shapes, lines and points) is kept by the steady casters' columns, so a figure walking elsewhere does not draw it again.
- `Shape.shadowByProxy` (set by `CellLevels.nodes(in_rays=False)`) leaves the skyline's walls out of the maps of a traced frame: a `RayProxy` casts their shadow.
- A cube keeps its face views while its light stays; `inside_frusta` tests all the maps of a light in one product.

Stage times, ms a frame (median of the run; the pair run together, base then head):

| path | shadow stages, base to head | `plan_shadows` | `shadow_layer_draws` | `stored_caster_arrays` | passes a frame, median |
|---|---|---|---|---|---|
| hero, GI off (3 pairs) | 7.3 to 4.9 (6.7 to 4.4 least) | 2.7 to 3.1 | 3.2 to 1.2 | 0.56 to 0 | 19 to 4 |
| hero, GI on | 8.0 to 6.7 | 2.9 to 4.2 | 3.8 to 1.8 | 0.63 to 0 | 19 to 4 |
| garden | 4.4 to 2.4 | 1.6 to 1.4 | 0.39 to 0.39 | 1.75 to 0 | 3 to 3 |
| bridge underpass | 4.8 to 3.7 | 2.7 to 2.1 | 0.81 to 0.91 | 0.68 to 0 | 3 to 3 |
| bridge quay | 5.0 to 3.4 | 2.8 to 1.9 | 0.83 to 0.85 | 0.73 to 0 | 3 to 3 |

An earlier session on the head before the last two commits (hero GI off, three pairs) gave 11.4 to 7.3 ms, `shadow_layer_draws` 5.9 to 1.8.  `plan_shadows` rose in the hero because it now holds the planning that
`stored_caster_arrays` and the layers' culls did: the planner (`webgpushadow.plan_shadows`) takes 1.2 to 2.4 ms for four lights (a few numpy calls each), the crowd boxes 0.7, the keys 0.5.

GPU of the shadow passes, ms: hero 0.36 to 0.11, garden 0.147 to 0.146, underpass 0.217 to 0.201, quay 0.223 to 0.209.

Pictures (stills at 960 by 540, time frozen, temporal anti-aliasing on, settled; mean absolute difference in levels of 255 of the head against the base, and of the base against a second run of itself, which is the
floor; the figures' poses differ from run to run and make most of both):

| still | head against base | base against base |
|---|---|---|
| hero 2 s (no weather) | 0.43 | 0.41 |
| hero 8 s (no weather) | 0.73 | 0.59 |
| garden walk 8 s | 0.61 | 0.67 |
| bridge underpass 6 s (GI on) | 3.63 | 3.14 |
| bridge quay 6 s (GI on) | 0.38 | 0.43 |

The 100% crops of the largest differences beyond the floor are figures' outlines and edge pixels, and no edge of a shadow.  The same frame with the maps taken out (`none`) and with the maps differ by 0.25 in the garden, which
the floor (0.21) explains but for the figure's own shadow on the ground, which the maps cast; the base's maps differ from `none` by 0.59 over the foliage.

Left: the 4 slots go to the first 4 lights that cast and have a caster in reach, which are the street lamps at the far end of the road, not the lamps nearest the figures; choosing them by what they light of the
figures in view changes the picture.  Figures in the ray scene (V-83) end the maps of the hero.  The directional fit's cascades are the camera's and move with it.


## CPU of the showcase frame, fifth pass, 2026-12-09

Branch `vk-cpu5`, from `vk-combined` aa216a17, with `vk-combined` c1283bfc merged.  The method is the fourth pass's: stage self times of the world-advancing frame (the offscreen loop), the
showcase's five paths at 4K from 1080p with the three ray options, and the software adapter at 640x360 (thread CPU time) for the changes whose cost is Python alone.

### What the profile showed

- The 58 instanced draws of the hero's motion pass had no token, so none had a `MeshPlan`: each was bound by itself (a pipeline key, a 21-field draw kind, bind groups, vertex buffers and a draw:
  about 20 microseconds each), where every other draw of a mesh is one tuple of arguments.  `encode_motion` was 1.44 ms of the software hero's frame and is 0.5 now.
- A draw of a mesh was a `MeshDraw` named tuple that the device converted again to a 12-tuple and a dictionary update of what it keeps alive: 3.3 microseconds a draw for 300 plain boxes of their own
  meshes, 2.7 as rows (`encbench.py`, thread time, software adapter).
- The motion pass wrote the instance records of each group that moved as a write of its own (61 a frame in the hero), and each skeleton dispatch wrote its three records as three writes (36 a frame):
  163 writes a frame in the hero, each a staged copy and a command.
- `_GroupTable` was replaced every 16 frames by a pruned copy, which made every caster set's plans and `MeshSet` again (V-50).
- `LevelChoice.choose` asked each of the hero's 107 `ScreenCoverageLOD` nodes for its centre, radius and thresholds and called `selectAt`: 487 microseconds a frame for 107 nodes, 161 as columns.
- A sampling thread reading the main thread's frame every 2 ms put 70% of the software frame in one native call, and `cProfile` put 0.66 ms in `_Draw.__init__`, which takes 0.32 microseconds
  a call; the stage timers and a line profile of the software adapter's frame were what the changes were chosen by.

### What changed

- `draw_mesh_rows` and `record_mesh_rows`: the draws of meshes of an encoded pass are rows of ten integers recorded by one native call; the plans a frame draws are registered with the native loop once and kept alive
  once a frame.
- The motion pass's instanced draws name their static and are recorded with plans.
- `MotionBuffers.write_instances` joins the spans that follow one another; a skeleton's records are one write (V-54).
- `_GroupTable.let_go` prunes in place and a caster set is made again after 16 frames undrawn (V-50).
- `LevelColumns`: the levels of ordinary `LOD` and `ScreenCoverageLOD` nodes in array expressions; the same levels as node by node over random cameras, bands and viewers.
- `VulkanDevice.rendering_info`: the `VkRenderingInfo` of a pass is made once for its targets (17 to 8 microseconds a pass begun and ended on the software adapter).
- `SceneWalk` reads the geometry and `on` fields of its candidates from lists kept with the structure.
- V-25: a thinned copy takes the share of its own material (one mesh with two masked materials kept the share noted last).  V-56: hit vertices are made ready once a frame wants records.

### Numbers

Stage self times in milliseconds a frame at 4K from 1080p with the three ray options, `vk-combined` c1283bfc (base) against `vk-cpu5` 9500bef8 (head), stage timers on, 25 s settled and 30 s measured, the machine
at a load of 3 to 10 from other jobs (one run of each: the GPU's clock and the others' jobs moved the same path's frame by up to 15% between two runs of one tree, which is more than the changes make).
The draw call's thread CPU median and the frame interval's median are the whole frame.

| path | draw call CPU median | frame interval median | `encode` | `LevelChoice.choose` | `ScreenPass.run` | `plan_motion` |
|---|---|---|---|---|---|---|
| hero GI off | 29.0 to 28.0 | 32.7 to 32.0 | 4.10 to 2.84 | 0.92 to 0.51 | 1.10 to 0.78 | 1.05 to 0.95 |
| bridge underpass | 30.5 to 26.7 | 34.5 to 31.0 | 5.63 to 3.74 | | 1.26 to 0.94 | 1.28 to 1.02 |
| bridge quay | 32.9 to 29.5 | 39.1 to 35.7 | 5.87 to 3.95 | | 1.28 to 0.97 | 1.29 to 1.05 |
| garden | 20.6 to 19.5 | 29.9 to 31.0 (GPU-bound) | 2.98 to 2.20 | | 0.90 to 0.74 | 0.87 to 0.82 |

The hero with GI on (two pairs, `stC` and `stD`, base and head alternated in order) gave a frame interval median of 33.5 to 34.6 and 33.6 to 35.0 ms, with `encode` 3.78 to 2.99 and `LevelChoice.choose` 1.01 to 0.58 and the stages the
changes did not touch (`Population.update`, `DoEventCascade`, `plan_shadows`, `crowds_from_columns`) 5 to 25% slower in the head's runs: the pairs differ by the machine's state, not by what was changed, and the frame interval of the
hero is the same within it.  The hero with GI off gave a frame interval median of 32.7 to 32.0 (`stB`), 29.2 to 30.4 (`stC`) and 31.0 to 28.4 ms (`stD`), and a draw call CPU of 29.0 to 28.0, 25.4 to 26.3 and 27.4 to 24.8.  The software adapter at 640x360 (thread CPU time, the Python stages and not the GPU), `swC` and `swG`:
hero 22.1 and 22.2 to 20.5 and 21.8 ms (`swC`), 18.2 to 16.8 (`swG`); quay 18.2 and 15.9 to 14.2 and 14.3 (`swD`).  The sum of the stage self times is 1 to 3 ms lower in every pair
(`encode` 3.2 to 2.6, `encode_motion` 1.4 to 0.5, `level_walk` 0.87 to 0.47 on the software hero).

The changes together take 1.3 to 1.9 ms from `encode` on the three figure-heavy paths, 0.4 from the levels of the hero, 0.3 from the screen-space passes, and 0.1 to 0.9 from the motion pass: 2 to 4 ms of 27 to 33 ms of CPU, 5 to 12%.

### Left for 12 ms

What is left is the flat tail the fourth pass named.  Hero GI off at 4K, head: `plan_shadows` 3.6 (the planner's numpy calls for four lights and the maps' culling; 19 maps a frame are 4), `encode` 2.8 (about 450 draws of figures
in six passes: the prepass, the lit pass, the motion pass and three maps), `_prepare_part` 2.4 and `prepare` 1.3 (the sum of about a hundred lines of 20 to 50 microseconds), `crowds_from_columns` 2.2 and `Crowd.update` 1.7
(a group of columns and a `_Draw` for each of 61 figures, and the tables of 10 crowds, each its own set of tables, one compute pass and one submission), `shape_draws` 1.6, `shadow_layer_draws` 1.5, `upload_rays` 1.2, the loop's events 1.1
(three `TimeSensor`s of the showcase, each three field sets with a dispatcher send), `place_moved` 1.0 (a path matrix for each of 127 shapes under a transform that moved), `plan_motion` 0.95.  Each is Python walking objects, and
a kernel does not reach them without the objects being columns.  What would take the CPU frame to 12 ms, in the order of what it saves (the savings and the days are estimates from the stage tables above and from the size of each change, not measurements):

- Skinned figures drawn as one run of the static store (a table of materials, the palette's first joint in each instance record), so that 61 figures are one draw in each pass and not a draw, a plan, a record row and a motion draw
  each: about 6 ms on the hero and 10 on the bridge.  The store's runs are made over pooled meshes in one vertex page and the figures' joints and weights are in vertex buffers of their own, so the vertex page gains the skin attributes
  and the lit and motion shaders a vertex format for them (a change to `pbr_lit.slang`, which `vk-review2` and `vk-water` are in): 4 to 6 days.
- Figures as one table of columns the `Population` owns: poses, worlds, tokens and versions in arrays, the crowd's tables made once for all crowds that share a skeleton layout, no `AnimationMixer` per figure, no field set per figure:
  about 3 ms (`Crowd.update`, `Population`, `crowds_from_columns`, the figures' part of `plan_motion` and of the shadow plan).  3 to 5 days.
- The shadow maps' figures as columns (`CasterColumns` for every figure with a first joint and a box, the culling of all maps in one product), and figures in the ray scene (V-83) so that the hero has no map: 3 to 4 ms.  2 to 3 days, and the second needs
  a skinned bottom-level structure built on the GPU each frame.
- A transform column (the world matrices of the shapes under the transforms that moved, made in one product from the local matrices) for `place_moved` and the garden's `WindSway`: 1 to 3 ms (the garden's 130 sets a frame are 2.4 ms in `_frameAnimations`
  and 3 in `place_moved`).  3 to 4 days in `pyvrml97` and the pass.
- Events: the `TimeSensor`s of the showcase as one column of clocks and their interpolators evaluated together (1 ms).  1 day.

None of these is a Python-level saving of the kind the passes so far made; each moves a loop over objects into arrays.  The sum is about 15 ms, which leaves the hero's CPU frame at 12 to 14 ms.


## CPU of the showcase frame, sixth pass, 2026-12-09

Branch `vk-cpu6`, from `vk-combined` 83cf0bca.  The method is the fifth pass's: stage self times of the world-advancing frame at 4K from 1080p with the three ray
options, base and head run one after the other under one hold of the GPU lock, the order alternated from pair to pair, and the collector's time a frame
(`gc.callbacks`) beside them.  The machine was shared with other agents' suites and benchmarks at loads of 10 to 28 throughout, which moved stages the changes do
not touch by 15 to 20% between the two runs of a pair; the stages a change touches are read from the pairs, and the frame's medians are given for each pair.

### What changed

- Skinned figures are held by the static store (`webgpustore.Entry.posed`): their meshes are on pages of skinned meshes with a third buffer of joints and weights
  (`webgpumeshpool.Page.skin`), each record names its figure's first joint, and the figures of a page and a set of tabled maps are one run, drawn by one
  indirect multi-draw in each pass.  The native loop binds the third buffer (`RUN_BUFFERS = 3` in `record.rs`).  The hero's 121 figures are 11 runs where they
  were 61 crowd groups; the bridge's 155 are 7.
- `WebGPUPass.pose_stored`: a frame asks a figure nothing where the palette's ranges stand and a compute pass poses it.
- `WebGPUPass.figure_casters`: the stored figures' shadow casters are one set of columns, their worlds and pose boxes written in place each frame.
- A crowd keeps the palette ranges of its group, their packing and its layers' mask bits while the group and the palette's ranges stand.
- `webgpustore.Entry.place`: a moved shape is placed from the path to the last transform of its path, asked once for every shape under it.
- Smaller: the traced maps' store casters are kept with the walk's list, posed entries are apart from the entries that come to rest, `begin_frame` copies without sorting.
- The fox test of `test_character_tutorials` draws its next goal from a pinned seed: one session seed in 25 drew a cell within a second's walk of where it stood.
- The crowds of one rig layout are posed by one set of dispatches in a `dispatch_batch` (`webgpuskeleton._Merged`): each crowd's blend and palettes are put off
  to the end of the batch, one skeleton holds every crowd's clips, rest poses and skins end to end, and `pose_blend.slang` reads each figure's rest from the
  joint its `figure_layers` row names.  60 figures of 12 builds made 12 sets of dispatches a frame and make one (`crowdbench`, 2.2 dispatches a frame with the bounds refreshes).
- A crowd's kept palette targets answer to its skins' meshes, so a level of a figure made later is given its range.

### Measurements away from the frame

Each on the software Vulkan device (thread time, the machine loaded) and alternated with the tree before the change:

| what | before | after |
|---|---|---|
| `Population.update`, 60 figures of 12 builds, every figure due (`crowdbench`), the crowd caches | 3.41, 2.49, 3.35 ms | 2.10, 2.23, 2.62 ms |
| the same, the crowds posed together | 2.88, 1.77, 2.01, 2.08, 3.30, 4.30, 4.41, 3.28, 2.90 ms | 2.58, 1.38, 3.00, 1.33, 2.11, 2.47, 1.79, 1.95, 1.75 ms |
| the same, sets of skeleton dispatches a frame | 12.2 | 2.2 (one, and the bounds refreshes) |
| the same 60 figures of one build | 0.82 ms | |
| `place_moved`, 200 shapes each under a transform of its own that moves (`movebench`) | 5.09, 4.00, 3.90 ms | 4.11, 3.54, 3.51 ms |
| `place_moved`, 200 shapes ten under each of 20 transforms that move | 1.69, 1.59 ms | 0.76, 0.78 ms |
| `webgpushadow.plan_shadows`, a spot and three cubes over 121 moving figure boxes (`planbench`) | 0.85 ms | |

The twelve builds cost 2.45 ms where one build of the same 60 figures cost 0.82: 0.15 ms a crowd, most of it the crowd's own tables and dispatches, which the
batch now makes once.  What is left of a crowd is Python for each figure: `_blend_tables`, `_signature`, `writable_slots` and the layers' `_settle`, about
14 microseconds a figure.

### What did not pay, and the decisions

- The shadow planner (`webgpushadow.plan_shadows`) takes 0.85 ms for the hero's four lights over 121 figure boxes away from the frame, half of it
  `inside_frusta` in `_drop_empty`; in the frame it is 2 to 3 ms of `plan_shadows`.  Planning the lights together saves a few calls of 30 microseconds;
  what ends the cost is figures in the ray scene (V-83), after which the hero has no map.  Not changed.
- A crowd's per-figure Python (`_blend_tables`, `_signature`, `writable_slots`, the layers' `_settle`) is about 14 microseconds a figure; a crowd
  whose tables the `Population` writes as columns, with no mixer walked per figure, is what removes it.  Not changed.
- The showcase's three `TimeSensor`s set 21 fields a frame, which reach 94 receivers (software profile); a sensor's `time` and `elapsedTime` are
  sent whether or not anything is routed from them.  Not changed.

### Pairs of the hero (GI off), 4K from 1080p, stage self times in ms a frame

Base is `vk-combined` 83cf0bca; A the figures held by the store (df8e7f83); B A with the figures' casters as columns (e0eddcc0).  Each pair ran under one hold of the
GPU lock, in the order given, and each cell is the base's number to the head's.  The frame interval of these runs is the GPU's (its busy share 97 to 100%), so the draw call's thread CPU median is the number to read.

| pair | draw call CPU median | stage self sum | collector a frame | `crowds_from_columns` | `encode` | `plan_motion` | `shadow_layer_draws` | `shadow_casting` | `shape_draws` | `pose_stored` |
|---|---|---|---|---|---|---|---|---|---|---|
| base, then B | 24.51 to 23.63 | 29.35 to 26.51 | | 2.30 to 0.02 | 2.65 to 1.30 | 0.77 to 0.38 | 1.20 to 0.68 | 0.29 to 0.30 | 1.67 to 2.08 | 0.23 |
| B, then base | 23.21 to 22.55 | 27.03 to 26.50 | | 2.17 to 0.02 | 2.40 to 1.28 | 0.76 to 0.36 | 1.03 to 0.63 | 0.24 to 0.30 | 1.56 to 2.12 | 0.22 |
| base, then A | 22.41 to 23.92 | 26.49 to 28.26 | | 2.09 to 0.03 | 2.35 to 1.58 | 0.73 to 0.33 | 1.02 to 0.74 | 0.21 to 0.97 | 1.60 to 2.25 | 0.27 |
| A, then base | 30.01 to 25.65 | 35.27 to 30.28 | 2.07 to 0.83 | 2.97 to 0.02 | 3.30 to 1.75 | 1.01 to 0.31 | 1.42 to 0.68 | 0.31 to 1.04 | 2.15 to 2.51 | 0.32 |

The stages the change does not touch (the events, `Population.update`, `LevelChoice.choose`) ran 15 to 25% slower in the head's run of the first three pairs and the same in the
fourth, which is the machine; the stages it touches move by the same amounts in all four.  The store takes 2.2 to 3.0 ms of `crowds_from_columns`, 1.1 to 1.6 of
`encode`, 0.4 to 0.7 of `plan_motion` and 0.3 to 0.7 of `shadow_layer_draws`, and the collector's time halves (397 young collections in 30 s to 174); it adds 0.4 to 0.7 ms to
`shape_draws` (the posed entries in the moving lists, which the later changes take out) and 0.3 of `pose_stored`.  A's casters drawn one by one cost 0.7 ms of
`shadow_casting`, which B's columns take back.
- The town walk raised `KeyError` in `ReflectionPlanner._pack` on base and head alike (a mirror that `hidden` says shows nothing held a tile, and had no
  weight to sort by), which the layer guard answered by switching the mirrors off for the walk; the kept tile of such a mirror now weighs nothing.

The town walk (`worldbench.py town`, 4K from 1080p, 40 s), base then F under one hold of the lock: 66.9 fps (13.96 ms median, CPU 11.78) and 67.6 fps
(14.11 ms, CPU 12.03).  It has no figures, and the changes leave it as it was.

### The head against the base, 4K from 1080p, three ray options

Base `vk-combined` 83cf0bca against `vk-cpu6` 6f44993b (H), one hold of the lock a pair, base first.  The draw call's thread CPU median, the frame interval's
median and its p99, in ms; the machine at loads of 10 to 25 and its cores at about 1950 MHz.

| path | CPU median | frame interval median | p99 | stage self sum | collector a frame |
|---|---|---|---|---|---|
| hero, GI off (two pairs) | 27.51 to 23.89, 28.66 to 22.30 | 31.23 to 28.84, 33.44 to 27.01 | 43.5 to 37.6, 43.2 to 34.5 | 29.50 to 27.74, 31.46 to 26.20 | 1.25 to 0.53, 1.16 to 0.40 |
| hero, GI on | 29.99 to 23.35 | 35.99 to 28.07 | 50.5 to 36.0 | 34.13 to 27.16 | 1.16 to 0.40 |
| garden | 21.05 to 17.21 | 28.86 to 26.76 | 40.0 to 36.5 | 26.17 to 22.42 | |
| bridge underpass | 25.22 to 18.32 | 29.18 to 25.01 | 33.5 to 29.9 | 28.30 to 21.91 | |
| bridge quay | 26.07 to 21.87 | 33.60 to 32.54 | 39.3 to 37.5 | 30.64 to 25.17 | |

Stages, hero GI off (second pair): `crowds_from_columns` 2.20 to 0.02, `encode` 2.95 to 1.19, `plan_motion` 0.91 to 0.41, `shadow_layer_draws` 1.60 to 0.80,
`plan_shadows` 3.81 to 3.16, `shape_draws` 1.65 to 1.80, `pose_stored` 0.10, `Crowd.update` 1.95 to 1.28 and `Population.update` 1.22 to 1.97 (the batch's
joined dispatch runs at the end of `Population.update`).  In the frame the crowds' two stages together are about where they were (3.2 to 3.3 ms); the joined
dispatch's saving that `crowdbench` shows is taken by the joining of each frame's tables.  The bridge: `plan_shadows` 2.25 to 1.00 and `encode` 3.39 to 1.33.

GPU of the hero (`gpu_pass_profile.py`, base then H): 20.76 to 21.32 ms a frame, every pass 2 to 6% slower in the second run, the lit pass 6.01 to 6.10 and the
prepass 0.44 to 0.40; the frame interval of that pair 32.89 to 26.82.

Pictures, hero stills at 2 s and 8 s of the path (4K from 1080p, stepped clock, no weather): head against base 0.003 and 0.001 levels mean, 0.001% of pixels over
8 levels; base against a second base run 0.003 and 0.001, 0.001%.  The garden walk and the bridge underpass at frames 600 and 840 of the stepped clock, the head
after the merge of `vk-combined` eaf2e1ea against eaf2e1ea: garden 0.016 and 0.011 (a second base run 0.016 and 0.010), underpass 0.020 and 0.023 (0.020 and
0.023), 0.001 to 0.002% of pixels over 8 levels in each.

Gates after the merge (1317fbf1): the Vulkan, WebGPU, character, LOD, crowd, shadow and frame-cost subset on the software device 5200 passed (the 13 `serial`
tests alone, passed); the showcase tests on the GPU 632 passed; `test_gltf_conformance.py -k vulkan` 157 passed, 2 xfailed; `gltf_regression --api vulkan` 157
match, 2 waived; ruff and `oglc-check` clean on the files changed.

### Left for 12 ms

Hero GI off at the head is 22 to 24 ms of draw call CPU.  The largest stages left: `plan_shadows` 3.2 (the figures' maps, ended by figures in the ray scene,
V-83), `_prepare_part` and `prepare` 4 (the flat tail), `Crowd.update` with `Population.update` 3.3 (per-figure Python and the joining of a frame's crowd tables:
the `Population` writing its figures' tables as columns), `shape_draws` 1.8, `upload_rays` 1.3, `encode` 1.2, events 1.1 (TimeSensors as clock columns), `place_moved`
0.9 (a transform column in pyvrml97).

## CPU of the showcase frame, seventh pass, 2026-12-10

Branch `vk-cpu7`, from `vk-combined` e006d0ec.  Method as in the sixth pass: stage self times at 4K from 1080p with the three ray options, the two
sides of a pair run one after the other under one hold of the GPU lock, the order alternated between pairs.  The machine was rebooted at 03:35 and was
quiet for the first pairs (loads 1 to 7); other agents' suites ran beside the later ones.

### What changed

- Figures in the ray scene (V-83, shadows only): the static store's skinned figures are posed into a buffer of positions by a compute pass
  (`ray_pose.slang`, `passes/webgpurayfigures.py`), each has a bottom level built with `ALLOW_UPDATE` and refitted in the frames its range of the
  palette was written (`SkinPalette.written_at`), one in 120 is built anew a frame, and no shadow map plans or draws them.  `rayTracedFigures`
  (`OPENGLCONTEXT_RAY_FIGURES`), on by default.
- The `Population` holds each crowd's blend as tables (`Crowd.play_tables`, `PlayTables`) made when figures join or change clips, writes the due
  figures' clip times and walk weights into them as columns and poses them with `Crowd.pose_tables`.  Riders, additive layers, bounds refreshes and
  joints read outside the rig go through the mixers.
- `SceneGraph.renderedChildren` keeps its typed view until `children` changes (`grouping.typed_children`), as grouping nodes do.

### Measurements away from the frame

GPU of the hero's 121 figures (220,000 triangles, 138,000 positions, `gpucost.py`, wait-idle timings less an empty submission): pose 0.02 ms,
refit of all 0.85 ms, build of all 2.3 ms; the CPU of the call 0.28 ms (refit) and 0.36 ms (build).  In the walk 37.2 are refitted and 2 built a frame
on average (327 frames), about 0.3 ms of GPU.  A tree of 600 triangles per figure would refit in 0.72 ms for all 121, 250 triangles in 0.45 ms
(`blasbench`); no coarse proxy was made, since the selective refit costs less.

`Population.update` over 120 roster figures in four crowds, every figure due (`popbench`, software device): 0.65 to 0.44 ms and 1.94 to 1.24 ms in
two alternated pairs.

### Pairs, figures in the maps (`OPENGLCONTEXT_RAY_FIGURES=0`) against figures in the ray scene, head d7097ccb

Each cell is the maps' number to the rays'; the row says which ran first.  Times in ms a frame.

| path | draw call CPU median | frame interval median | p99 | stage sum | `plan_shadows` | `shadow_layer_draws` + `shadow_casting` | `upload_rays` |
|---|---|---|---|---|---|---|---|
| hero, maps then rays | 23.14 to 19.59 | 28.37 to 25.84 | 40.4 to 35.5 | 27.52 to 24.37 | 3.05 to 0.05 | 1.15 to 0 | 1.21 to 1.94 |
| hero, rays then maps | 24.02 to 17.33 | 29.39 to 27.33 | 39.1 to 37.6 | 27.97 to 21.09 | 3.09 to 0.05 | 1.19 to 0 | 1.26 to 1.62 |
| garden, maps then rays | 15.25 to 15.48 | 25.87 to 27.20 | 32.3 to 35.5 | 21.08 to 20.27 | 0.75 to 0.02 | 0.75 to 0 | 0.82 to 1.14 |
| garden, rays then maps | 16.60 to 15.20 | 25.73 to 25.45 | 35.8 to 34.2 | 21.45 to 20.19 | 0.76 to 0.02 | 0.78 to 0 | 0.85 to 1.13 |
| quay, maps then rays | 19.69 to 16.78 | 35.39 to 33.94 | 59.5 to 47.5 | 25.36 to 20.67 | 0.89 to 0.03 | 1.23 to 0 | 1.07 to 1.43 |
| quay, rays then maps | 20.54 to 19.70 | 30.40 to 31.31 | 35.9 to 37.2 | 24.77 to 23.15 | 1.03 to 0.04 | 1.40 to 0 | 1.05 to 1.52 |

The hero gains 3.5 to 6.7 ms of draw call CPU and 2 to 2.5 ms of frame interval (the second pair's rays run had its cores at 2510 MHz, the maps run at
2001).  The garden and the quay are GPU-bound (98 to 100% busy) and their intervals move by -1.3 to +1.5 ms between pairs, within what the
two orders give.  `upload_rays` gains 0.3 to 0.7 ms (the refit call, the pose and the top level built every frame); `VulkanDevice.submit` grows where
the GPU is the bound, which is waiting.  Default on.

### Pairs, the population's tables, snapshot before (82161e1f) against d7097ccb, figures in the ray scene

| path | draw call CPU median | frame interval | `Population.update` incl | `Crowd.update` incl (calls a frame) |
|---|---|---|---|---|
| hero | 17.96 to 18.31 | 22.95 to 23.43 | 3.27 to 3.41 | 1.22 (5.4) to 0.60 (0.4) |
| hero, after then before | 18.32 to 18.46 | 23.28 to 23.33 | 3.33 to 3.46 | 1.27 (5.3) to 0.63 (0.4) |
| quay | 17.47 to 17.16 | 31.38 to 30.78 | 3.92 to 3.91 | 1.45 to 0.38 |

The tables move the work from `Crowd.update` into `Population.update` and leave the sum where it was: with the animation's level of detail 10 to 25
figures are due in a frame, in 5 or 6 crowds, and what is left is per crowd and per frame.  A cProfile of the hero (600 frames, cProfile's own cost
in it): `_pose_rows` 3.4 ms a call, of which the batch's flush 1.4 (the joined dispatch), `_pose_tabled` 1.3 over 5.3 crowds, `pose_tables` 0.9,
`_pack_targets` 0.3; `_move_walkers` 1.3 (`Walkers.step`, `_place` 0.9).

### The scene root's children

Hero, two pairs, before then after: `prepare` self 1.09 to 0.98 and 1.08 to 1.04 ms; the frame medians 17.75 to 17.85 and 17.93 to 18.18 (noise).

### Left for 12 ms

Hero GI off at the head is 17.3 to 18.3 ms of draw call CPU (the brief's base: 21.8).  The largest stages: `_prepare_part` self 2.7 and `prepare`
1.0 (line profile: `shape_draws` and `place_moved` within it, the scene walk 1.2, `plan_motion` 0.8, `ray_proxy_statics` 0.7, `emissive_lights`
0.7, the fog plan 0.6), `Population.update` 3.4 (per crowd: one `pose_tables` across crowds would leave one blend and one set of tables a frame;
`Walkers.step` 1.3), `upload_rays` 2.0 (the refit call on RADV, 1.6 ms in a line profile against 0.1 ms on lavapipe for the same 40, and the pose),
`shape_draws` 1.8, events 1.4 (three `TimeSensor`s, 9 field sets and 90 receivers a frame), `encode` 1.1, `place_moved` 0.9.

### Pictures, validation and gates

Hero stills at 4, 9 and 15 s of the path (frames 600, 720 and 840 of the stepped clock), figures in the maps against figures in the ray scene: 0.05,
0.04 and 0.02 levels of 255 mean, 0.025% of pixels over 8 levels; the figures' shadows on the forecourt at night are faint under either.  The validation
layer over 400 frames of the hero and of the quay with figures in the ray scene: no message.

The first subset run found that a still showcase frame never settled with figures in the ray scene: the schedule's turn built one structure anew in
every frame whether or not its figure had moved, which changed the scene each frame.  A structure is now built anew in its turn only where it was refitted
since its last build or its figure was posed in the frame (a365f7a1).

Gates at a365f7a1: the Vulkan, WebGPU, character, LOD, showcase, crowd, shadow, ray and frame-cost subset 6317 passed, 86 skipped, 4 xfailed (the 13
`serial` tests alone, passed); `test_gltf_conformance.py -k vulkan` 157 passed, 2 xfailed; `gltf_regression --api vulkan` 157 match, 2 waived; ruff, `oglc-check` and mypy clean on the files changed (mypy's `OpenGL.vk` attribute error in `acceleration.py` is the
preflight environment's PyOpenGL, as on the base).

## CPU of the showcase frame, eighth pass, 2026-12-10

Branch `vk-cpu8`, from 09737642.  Radeon 8060S, 4K from 1080p, three ray options.

### What changed

- Scene walk (`webgpuscene.SceneWalk`): a node's geometry and light fields are read again only after one of the fields watched was set, or for
  a node that answers one from something other than a field.  The kept walk's pairs and the mirrors' are compared by the pair objects
  (`webgpupass.same_pairs`).
- `view_runs` (Rust): each run's vector is allocated once at its size, records are copied as bytes, the sort is by an integer key of the
  distance and the position.  1600 shapes in 40 runs, away from the frame: 0.19 to 0.077 ms.
- `ViewCone.from_platform` and `from_camera` in float arithmetic: 0.046 to 0.006 ms a call.
- Ray proxies: the shapes and paths under `RayProxy` nodes are found once (`rayproxy.ProxyShapes`), so each path's matrix stays cached, and
  their placements are part of the ray scene's fixed block, made again when one is drawn with other materials or at another matrix.
- The static store's moving shapes are listed once for a set of drawn shapes (`StaticStore.emitters`), and a kept walk lists its moving,
  posed and ray-traced entries once for a generation of the store (`_Settled.among`).
- `LampTable` finds the lamps under a moved node by the node, in place of reading every lamp's path.

### Before and after, 4K from 1080p, three ray options

09737642 against the head, each with its own build of the Rust core, `benchall.py` and `worldbench.py` (25 s settling, 30 s of the walk, 40 s in the
town), two pairs a walk with the order alternated, load under 2 at the start of each run.  Times in ms a frame, the two runs of a side separated by
a slash.

| walk | frame mean | draw call CPU median | GPU median | p99 |
|---|---|---|---|---|
| hero, GI off | 22.8 / 23.1 to 23.1 / 22.8 | 17.6 / 17.8 to 15.9 / 15.8 | 21.3 / 21.6 to 21.9 / 21.5 | 29.0 / 29.0 to 28.0 / 27.4 |
| hero, GI on | 26.8 / 27.1 to 26.8 / 26.6 | 18.8 / 19.3 to 16.8 / 16.8 | 25.6 / 25.6 to 25.4 / 25.4 | 31.8 / 33.4 to 30.9 / 30.9 |
| garden | 25.8 / 25.7 to 25.5 / 25.5 | 15.4 / 15.4 to 14.6 / 14.7 | 25.2 / 25.1 to 24.8 / 24.8 | 33.3 / 34.2 to 32.1 / 33.2 |
| underpass | 23.5 / 23.8 to 23.7 / 24.0 | 16.0 / 15.8 to 14.7 / 14.8 | 21.8 / 21.8 to 21.9 / 22.0 | 27.5 / 27.7 to 27.4 / 27.9 |
| quay | 31.4 / 30.5 to 31.1 / 31.2 | 19.5 / 16.7 to 18.0 / 15.9 | 29.2 / 28.4 to 28.9 / 28.9 | 36.6 / 35.0 to 37.1 / 35.6 |
| town | 14.8 / 14.8 / 14.8 / 14.9 / 14.9 to 14.7 / 14.7 / 14.8 / 14.8 / 14.7 | 10.9 / 10.9 / 11.0 / 11.0 / 10.9 to 10.7 / 10.5 / 10.7 / 10.6 / 10.5 | 9.7 to 9.7 | 36.8 / 37.3 / 37.1 / 37.1 / 37.7 to 37.9 / 39.2 / 36.2 / 39.0 / 37.7 |

The draw call's CPU is down 1.8 ms in the hero, 2.2 with GI, 0.8 in the garden, 1.2 in the underpass, 0.8 to 1.5 in the quay and 0.3 in the
town.  The frame means do not move in the first five, where the GPU is the bound.

The town had five pairs.  Its first two ran before d289d658, which moved the walk's field lookup from each shape to each class (a walk of 3000
shapes made again: 2.31 ms at the base, 2.83 before the fix, 2.46 after).  In the last three the frame interval's p95 is 0.4 ms higher at the head
(25.1 to 25.5 against 25.5 to 26.0) with the draw call's CPU median 0.3 ms lower.  A probe of four more runs timing the calls of each frame has the
draw call's CPU lower at the head at the median (10.96 to 10.6), the mean (12.1 to 11.95) and p95 (20.9 to 20.65), and higher at p99 (31.2 to
33.4), where the walk made again (p99 4.3 to 4.8 ms) and `upload_rays` (11.2 to 12.0 ms, the same code in the town on both sides) are what differ.

### What the view cone reads

`ViewCone.from_platform` passes `platform.frustum[0]`, which is in degrees, to `from_camera`, which takes radians.  At the platform's default 60
degrees the cone has negative side tangents and reaches nothing ahead of the eye; at the showcase gardens' 57.3 degrees it is 21 degrees of half
height in place of 28.6.  The showcase therefore poses fewer figures than are in view.  The fix is on its own branch, `vk-cpu8-viewcone`, since it
changes the picture.  Two alternated pairs of the stage profile, before and with the fix: the draw call's CPU median 16.15 and 16.12 to 16.01
and 16.08 ms in the hero, 14.79 and 14.91 to 14.96 and 15.08 ms in the garden.

### Pictures

Stills of the hero, the garden and the underpass at 4, 9 and 15 s of each path on a stepped clock, base twice and head once: the head differs from
the base by no more than the base differs from itself in all nine (0.000 to 0.014 levels of 255 mean).

### Left for 12 ms

Hero GI off is 15.8 ms of draw call CPU, 3.8 ms over.  Stage self times at the head, ms a frame: `Population.update` 2.7, `Cast.update` 0.8 and
`Crowd.update` 0.6; `_prepare_part` 2.4; `submit` 2.1; `upload_rays` 1.5; `shape_draws` 1.5; events 1.4; `encode`, `encode_screen_space` and
`encode_prepass` 2.8 together; `place_moved` 0.8.  The garden is 14.7 ms, with `place_moved` 3.1 and the context's animations 2.5.

What is left is spread over per-node Python, and the passes over caches have taken the parts that were repeated work.  The next steps move work
out of Python:

- Path matrices of moved nodes in the Rust core, as columns: `place_moved` (garden 3.1 ms, hero 0.8).  It needs the paths' parents held as
  arrays, which pyvrml97's per-path cache does not give.
- The walkers' step, their placing and the pose tables' columns in the Rust core: most of the 4.1 ms of the population.
- Interpolator fan-out evaluated as one array per clock and written to the transforms without a message per receiver: events 1.4 ms and the
  garden's animations.
- Command recording for the screen-space and prepass stages in the core, as the lit draws are.

### Gates

At baa446ad: the Vulkan, WebGPU, character, LOD, showcase, crowd, shadow, ray and frame-cost subset 6376 passed, 86 skipped, 4 xfailed, and the 4
glass pictures of `test_vulkan_parity.py`, which need the `tests/reference_images` submodule, passed with it in place (the file 448 passed); the 14
`serial` tests alone, passed; `gltf_regression --api vulkan` 155 match, 4 waived, none regressed (the Parthenon views with `--parthenon`); ruff,
`oglc-check` and mypy clean on the files changed.

## The town's slow frames and the walkers, ninth pass, 2026-12-11

Branch `vk-cpu9`, from e1898866.  Radeon 8060S, 4K from 1080p, three ray options.  Neither target is met: the hero's draw call CPU is 15.8 ms
against 12, and the town's p99 is 35.6 ms against 33.

### What the town's slow frames do

A 40 s walk of the base draws 4385 frames, 69 of them over 33 ms.  The mean slow frame takes 42 ms, with 33 ms of the main thread's CPU, 9.5 ms
of GPU and 28 ms of the other threads' CPU (1.1 ms in a frame near the median).  The slow frames are the ones in which tiles arrive.

- A tile loader thread's parsing sent messages that the scene walk, the mirror list and the LOD list took for changes to the scene, so each was
  made again while the thread parsed.  The walk was made again in 617 frames of the 40 s; with the fix, 241.
- Each tile that arrived or left made the walk of every tile again.  The walk's total over the 40 s: 1873 ms at the base, 473 ms at the head.

What is still in the slow frames, by how often each is the largest excess over its median: `shape_draws` walking every shape in a frame that
holds new ones, `build_static` (its budget allows 16 ms a frame), `create_buffer` and `create_bind_group` for what a tile brings, the ray scene
reading and gathering its meshes, generation 1 collections (about 6 ms each) and waits for the interpreter lock while a loader thread runs.
Three settings changed nothing beyond the spread between runs: the collector's thresholds, one loader thread, a 0.1 ms switch interval.

The town's p99 varies by 2 ms or more between runs of the same code.

### What changed

- `scenegraph.unattached.building()` marks a thread as making nodes that are not in a scene; the structure watch, the mirror list and the LOD
  list ignore what it sends.  The 3D Tiles uploader parses and primes each tile inside it.
- A group with `walksByChild` (`TilesTerrain`) has its children's walks kept apart: a tile that arrives or leaves costs the walk of that tile.
  80 tiles of 40 shapes after one arrives: 22.3 to 1.3 ms.
- `_Settled.patched` compares the shape and path pairs by object first: 3000 shapes with 40 changed, 2.5 to 0.9 ms.
- `Walkers.step` runs in the Rust core (`walkers_step`): 120 walkers, 0.47 to 0.013 ms.  It is outside the draw call: the main loop's CPU per
  frame in the hero went from 20.2 to 19.3 ms in one pair of stage profiles, the draw call's did not move.

### Before and after

e1898866 against the head, each with its own build of the Rust core, `benchall.py` and `worldbench.py` (25 s settling, 30 s of the walk, 40 s in
the town), load under 2.5 at the start of each run.  Times in ms a frame, base to head.

| walk | frame mean | p99 | draw call CPU median | GPU median |
|---|---|---|---|---|
| hero, GI off | 21.0 to 21.3 | 26.4 to 26.6 | 15.7 to 15.8 | 19.7 to 20.0 |
| hero, GI on | 24.0 to 24.0 | 28.5 to 28.2 | 16.6 to 16.7 | 22.6 to 22.7 |
| garden | 21.1 to 21.3 | 31.4 to 30.6 | 11.2 to 11.2 | 20.7 to 20.9 |
| underpass | 19.4 to 19.3 | 22.6 to 22.6 | 14.3 to 14.3 | 17.9 to 17.8 |
| quay | 20.8 to 21.4 | 24.0 to 24.4 | 14.9 to 14.8 | 19.0 to 19.7 |
| town, six pairs | 13.7 to 13.8 | 35.5 to 35.6 | 10.3 to 10.3 | 8.5 to 8.5 |

The town's figures are the means of six pairs with the order alternated.  Its p99 ran from 34.5 to 37.1 ms at the base and 33.6 to 36.7 at the head.
Its p95 is lower at the head in all six (23.9 to 23.2 ms in the mean), and it has 56 frames over 33 ms against 59.  The other walks are one pair
each, and nothing that changed is in their draw call.

Stills of the hero, the garden and the underpass at three points of each path on a stepped clock, base twice and head once.  In all nine, the
head's mean difference from the base is within 0.013 levels of 255 of the difference between the two runs of the base.

### Left for 12 ms

Hero GI off, stage times at the head, ms a frame: `_prepare_part` 2.4 outside the stages under it; events 1.4, most of it `pydispatch` sending to
the receivers of the interpolators' routes; `shape_draws` 1.2 and `place_moved` 0.8; `FrameRays.update` 1.0; the screen-space, fog and bloom
passes' recording 1.7; `encode` 1.1 and `encode_prepass` 0.75; `level_walk` 0.6; `submit` 1.6 of wall time, part of it a wait for the GPU.

No one item is more than 2.4 ms.  The candidates, in the order of what they hold:

- Command recording for the screen-space, prepass and fog passes in the core, as the lit draws are (about 3 ms together).
- Signal delivery for routed values without `pydispatch` per receiver, or interpolators written to transforms as one array (1.4 ms).
- Path matrices of moved nodes in the core (`place_moved`: 0.8 ms in the hero, 3 ms in the garden).

### Left for the town

- The static builds' 16 ms allowance per frame (`STATIC_FREE_SECONDS`).  Lowering it changes when a tile's shapes appear, so it is an option to
  add, off by default.
- Holding a new shape in the store moves the change generation, so the frame walks every shape.  Adding the held shapes to the kept walk would
  keep the frame at the cost of the new ones.
- On Vulkan an unmounted tile logs `Tile GL resources cannot be freed deterministically: no GL context is current at release`.

### Gates

At 67395461: `gltf_regression --api vulkan --parthenon` 157 match, 2 waived, none regressed; the walk, tiles, LOD, mirror, still-frame and
scaling tests 1219 passed; the population, walker, showcase cast and Rust core tests 211 passed; the first 400 of the 1410 files of `tests/unit`
(to `test_hdr_loader.py`) 8791 passed, 185 skipped, 10 xfailed; ruff, `oglc-check` and mypy clean on the files changed.  Not run here: the rest
of `tests/unit`, the `serial` tests, clippy.

## The town's p99 and the scene's first frames, tenth pass, 2026-12-11

Branch `vk-cpu10`, from aca3f0be.  Radeon 8060S, 4K from 1080p, three ray options.

### The town

Four pairs of the 40 s walk with the order alternated, load 1.3 to 2.7 at the start of each run.  Means, with the range over the four runs.

| | frame mean | p95 | p99 | frames over 33 ms | worst frame |
|---|---|---|---|---|---|
| aca3f0be | 13.74 | 23.5 | 35.6 (34.7 to 36.6) | 56 | 81 to 106 |
| head | 13.72 | 23.0 | 33.7 (32.8 to 34.4) | 45 | 82 to 92 |

The p99 target of 33 ms is met in one run of the four.

What changed:

- A view's walk is kept while a tile's shapes are being made: the shapes left for later are among those it asks again.
- The hit vertices of a mesh that leaves the ray scene's buffers are kept, up to 64 MiB.
- The views of a frame share one allowance for making statics.  Each had its own, so a frame with a mirror made twice as many.
- The free shapes of a frame have 8 ms, not 16.
- A frame that takes shapes into the static store, or follows one whose ray scene left meshes to take in, makes one new shape.  Of about 50
  slow frames, 20 both built statics and did 4 ms or more of ray work; with this, 6 to 11.

The first two alone did not move the p99 (35.2 to 35.0 over three pairs).  The 8 ms allowance gave 34.8 over five runs against 35.5 over two with
16 ms.  Keeping builds off the busy frames gave 34.0 against 35.1 over three pairs.  Eight free shapes instead of sixteen was no better (37.6, 35.5).

### The first frames of a scene

The hero from its first frame, two pairs.  The time before the first draw (60 s, the scene's generation in `OnInit`) is not in these.

| | worst frame (the first) | frames over 100 ms | frames over 333 ms | nothing left to make after |
|---|---|---|---|---|
| aca3f0be | 517, 525 ms | 12, 12 | 2, 3 | 3.77, 3.72 s |
| head | 396, 401 ms | 7, 6 | 1, 1 | 3.47, 3.28 s |

Loading frames are 70 to 100 ms where they were about 300.

- A loading frame builds for 50 ms, not 250, and for as long as the rest of the frame takes where that is more, up to 250 ms.
- `webgpuprepare.Ahead` decodes pictures and packs meshes on threads while a view loads.

Two things measured on a scene of 10,000 shapes of 24 vertices, each with a mesh and material of its own (aca3f0be: 15.2 s to load, first frame
1.6 s; head: 15.8 s and 1.0 s):

- A fixed 50 ms slice took 24 s, since drawing the frame takes more than 100 ms there.  Hence the slice that follows the frame.
- Giving every mesh to the workers added 2.5 s to the first frame, in handing them over and in waits for the interpreter lock.  Hence the size
  thresholds (4,096 vertices, 128 by 128 texels) and the limit on the time spent asking shapes in one frame.

### Left for the town

The slow frames that build nothing take 43 ms, of which 29 ms is the main thread's CPU.  Their largest excesses over a median frame: `shape_draws`
walking every shape (3 to 5 ms), generation 0 and 1 collections (4 to 6 ms), bind groups made after a tile (3 ms), the ray scene reading and
gathering meshes (8 to 10 ms in all).  The main thread waits for the rest, part of it for the interpreter lock while a loader thread runs.

### Left for 12 ms

The hero's draw call was not worked on in this pass.  The list of the ninth pass stands.  The hero walk, two pairs, aca3f0be to the head:
frame mean 21.2 to 21.0 ms, p99 26.3 to 25.5 ms, draw call CPU median 15.9 to 15.7 ms.

### Pictures

Stills at three points of a path on a stepped clock, aca3f0be twice and the head once; mean differences in levels of 255.

| walk | head against base | base against base |
|---|---|---|
| hero | 0.001 to 0.002 | 0.000 |
| underpass | 0.009 to 0.036 | 0.001 to 0.003 |
| garden, frames 150, 180 and 210 | 0.060, 0.013, 0.004 | 0.014, 0.006, 0.003 |

No still has more than 0.001% of its pixels over 8 levels apart.  The underpass difference is 1 level of grain on shaded surfaces, and comes from
the number of frames the load takes: the head with 250 ms slices and no worker threads is within 0.002 to 0.004 of the base.

### Gates

At 6ce71de3: the 163 files of `tests/unit` that name the Vulkan pass, its ray scene, priming, the scene walk or a bounding volume, 3649 passed;
ruff, `oglc-check` and mypy clean on the files changed.  Not run here: the rest of `tests/unit`, the `serial` tests, the glTF roster, clippy (no
Rust changed).

## What bounds the showcase frame, eleventh pass, 2026-12-11

Branch `vk-cpu11`, from f5911e9f (vk-gpu6 with vk-cpu10 merged).  Radeon 8060S, 4K from 1080p, three ray options.  The target of a 16.7 ms mean is
not met in any scene.  The p99 target of 33 ms is met in all of them.

### The 4 ms between the frame and the larger of CPU and GPU

The CPU column of the earlier passes is the median thread time of the draw call (`Context.OnDraw`).  The same thread also runs the idle phases
before each draw (the render queue, `OnIdle`, the frame hooks), which in the showcase are 2.7 to 3.6 ms, most of it `Population.update`.  The
frame interval is the sum of the two.  In the hero with the three GPU settings (`OPENGLCONTEXT_SAMPLE_LIGHTS_SHARE=2`,
`OPENGLCONTEXT_RAY_REFLECTION_SHARE=2`, `OPENGLCONTEXT_FOG_HALO_LIGHTS=4`) the main thread's CPU is 19.30 ms of a 19.31 ms interval, the fence
wait 0.007 ms, and the GPU idle 3.4 ms a frame.  CPU and GPU overlap as `frames_in_flight = 2` allows.  A frame time under 16.7 ms needs the
main thread's whole frame under it, idle phases included.

A measurement of the CPU bound has to take the thread time from one frame's end to the next, not around the draw call.

### What changed

- A frame's plan was in a reference cycle: `NodeFrame.lighting` was a lambda holding the `_Planned` that held the `NodeFrame`.  It is made for
  a view with layer nodes, which in the hero is the rain.  Each frame left about 300 objects to the collector (72 draws among them), and a
  young collection of 2.5 ms came in about one frame in ten.  The callback now refers to the plan weakly.  Collection in the hero: 0.29 ms a
  frame to 0.01.
- `test_vulkan_stored_figures` draws with its scene built at once.  Its motion comparison failed on a loaded machine, where the 50 ms
  loading slice left the two drawings with different histories.

### Before and after

f5911e9f against 54071adf, two pairs a walk with the order alternated, 20 s settling and 30 s of the walk, load under 3 at the start of each
run, one probe on both sides (fence status at each submission, two GPU timestamps a frame).  Means of the two runs, ms a frame.

| walk | frame mean | p99 | draw call CPU median | main thread CPU mean | GPU median |
|---|---|---|---|---|---|
| hero, GI off | 19.54 to 19.43 | 24.9 to 22.9 | 15.89 to 15.85 | 19.40 to 19.09 | 18.33 to 18.30 |
| hero, GI on | 22.53 to 22.21 | 27.9 to 25.5 | 16.79 to 16.89 | 20.71 to 20.49 | 21.47 to 21.12 |
| underpass | 18.87 to 18.75 | 23.2 to 22.6 | 14.65 to 14.56 | 18.20 to 17.93 | 16.95 to 17.03 |
| quay | 20.57 to 20.45 | 24.9 to 23.6 | 14.99 to 14.93 | 18.86 to 18.74 | 18.94 to 18.90 |
| hero, three GPU settings | 19.18 to 18.78 | 24.1 to 22.3 | 15.70 to 15.70 | 19.17 to 18.77 | 15.91 to 15.77 |

The change is in the hero's frames alone: the underpass and the quay have no layer nodes and collected 0.01 ms a frame before it, so their
differences are the spread between runs.

### Left for 16.7 ms

To bring main thread CPU and GPU both under 16.7 ms, the hero with the three GPU settings has to lose 2.1 ms of CPU.  Without those
settings the underpass has to lose 1.2 ms of CPU and 0.3 ms of GPU, and the quay 2.0 ms of CPU and 2.2 ms of GPU.  py-spy samples of the hero at 19.7 ms a frame, before this pass:

| work | ms a frame |
|---|---|
| `Population.update` (idle phase): `_pose_tabled` 0.8, `Crowd.update` 0.7, the skinning batch 0.7 | 2.8 |
| `shape_draws`, of which `place_moved` 0.8 (1.1 in the underpass) | 2.4 |
| `upload_rays`: the refit call 0.4, the figures' pose 0.5, the top level 0.3 | 1.8 |
| events: three `TimeSensor`s through `pydispatch` | 1.3 |
| recording of the screen-space passes and of the prepass | 2.2 |
| `level_walk`, `plan_motion`, the light rows, the emitters, the fog plan | 2.3 |

Of the 4.7 ms of NumPy's own time, no line of the engine has more than 0.2 ms.  Candidates:

- One `pose_tables` and one set of tables for all crowds: the cost is for each crowd in each frame.  Posing the near figures 30 times a second
  in place of every frame saved 0.3 ms (19.44 to 19.10 ms of main thread CPU, one run each) and none of it in the idle phases, so it was not
  added as an option.
- Path matrices of moved nodes in the Rust core.  `localMatrices` in pyvrml97 works out the inverse of each matrix whether or not it is asked
  for.
- Signal delivery for routed values without a `pydispatch` call for each receiver.  The hero calls 116 receivers a frame, about 90 of them
  `webgpuwatch.Changes`, which receives every signal of the program.
- PyOpenGL's `OpenGL/_vk/support.py` `pointers()` makes `c_void_p * n` for each call.  CPython keeps such a type only while an instance
  lives, so about 1.3 types a frame are made and collected.
- Command recording for the screen-space and prepass stages in the core.

The town's slow frames were not measured or worked on in this pass.

### Gates

At 3b0b7ecb: the `tests/unit/test_vulkan_*.py` and `test_webgpu_*.py` files without the `serial` tests, 3953 passed, 86 skipped, 4 xfailed and
5 failed.  Four of the five are the glass pictures of `test_vulkan_parity.py`, which need the `tests/reference_images` submodule and pass with
it; the fifth is the stored figures test fixed in 54071adf (10 passed there).  The `serial` test of those files, passed.  ruff, `oglc-check` and
mypy clean on the files changed.  Not run here: the rest of `tests/unit`, the glTF roster, clippy (no Rust changed).

## The main thread's frame, twelfth pass, 2026-12-11

Branch `vk-cpu12`, from `vk-cpu11` (e520dbe4), with branches of the same name in pyvrml97 and pydispatcher.  Radeon 8060S, 4K from
1080p, three ray options.

The main thread's CPU is 1.1 to 2.2 ms a frame lower.  The 16.7 ms mean is not met in any walk: the hero with the three GPU settings is at
17.20 ms.  The p99 target of 33 ms is met in all of them.

e520dbe4 against 5bc5c1c9, runs alternated, 20 s settling and 30 s of the walk, `flock` on the GPU.  Means of the runs during which the load
average stayed under 4 (two or three of each), ms a frame.  CPU is the main thread's time from one frame's end to the next.

| walk | frame mean | p99 | main thread CPU mean | GPU median |
|---|---|---|---|---|
| hero, GI off | 19.50 to 19.31 | 23.3 to 21.0 | 19.19 to 17.03 | 18.32 to 18.32 |
| hero, three GPU settings | 18.84 to 17.20 | 22.8 to 19.5 | 18.84 to 16.87 | 15.91 to 16.18 |
| underpass | 18.70 to 18.56 | 21.7 to 21.7 | 17.95 to 16.86 | 16.98 to 17.03 |
| quay | 20.41 to 20.20 | 23.6 to 22.5 | 18.64 to 17.26 | 18.90 to 18.65 |

Without the three settings the GPU sets the frame time in all three walks.

### What changed

- `Population` joins the pose tables of the crowds of a rig layout, and poses them with one dispatch (`character/crowd.py`
  `JoinedCrowds`, `webgpuskeleton.py`).
- Riders are posed from tables on WebGPU and Vulkan: `pose_blend.slang` adds additive layers.  The GL blend has none, and a rider on GL
  is posed from its mixer.  With the joined tables, `Population.update` in the hero is 1.55 ms in py-spy samples where it was 2.84.
- The native core places the lights of glowing shapes, sizes the reflections' light grid and chooses level-of-detail levels (400
  nodes: 10 us, NumPy 130).
- The passes of a frame share one inverse of each matrix (`webgpuscene.inverse_of`; the samples had 0.33 ms a frame in
  `np.linalg.inv`).
- `np.allclose` in the temporal driver and the ray filter, `max(axis=1)` over the lights' colours and `copy.copy` of the motion pass's
  draws are replaced with cheaper forms of the same arithmetic.
- pyvrml97: an interpolator of one value of a few numbers works on floats (an orientation: 37.6 us to 9.2), and a field asked for by
  another of its names is found once for the class.
- pydispatcher: looking up receivers no longer raises and catches `KeyError` for a sender with none.

The three repositories' branches are needed together for the numbers above.  OpenGLContext runs with the released pyvrml97 and
pydispatcher, at about 0.2 ms more CPU in the hero's events.

### Pictures

Settled stills of the hero, the underpass and the quay at three places of each (the clock stepped a sixtieth of a second a frame),
vk-cpu11 twice and 5bc5c1c9 once: the head differs from the base by what two runs of the base differ by (mean 0.001 to 0.018 of 255, at
most 0.001% of pixels more than 8 levels apart).

### Left for 16.7 ms

The main thread has to lose 0.2 ms more in the hero with the three settings and in the underpass, 0.3 ms in the hero and 0.6 ms on the quay.
The GPU has to lose 1.6 ms in the hero without the settings, 0.3 ms in the underpass and 2.0 ms on the quay.  Candidates on the CPU, with the
cost in py-spy samples of the hero taken in the middle of this pass:

- Recording of the screen-space passes and the prepass, 2.2 ms, in Python for each pass.
- The ray scene's upload, 1.6 ms: the refit call 0.35, the figures' pose 0.45, the instances 0.27.  `refit_levels` makes its build ranges
  on each call.
- Moved nodes, 0.9 ms of `shape_draws`: their paths' matrices 0.45 (`localMatrices` works out the inverse whether or not it is read) and
  `StaticStore.move` 0.25.
- Events, 1.1 ms, of which `pydispatch`'s `robustApply` and receiver lookup are 0.4.  Most receivers called in a frame are the two
  `webgpuwatch.Changes`, which receive every signal of the program.
- The idle phases outside the population: the camera 0.4, the dogs 0.35.

Posing figures on a second thread was not tried: what is left of `Population.update` is Python, which holds the GIL.

The town's slow frames were not measured or worked on in this pass.

### Gates

At 5bc5c1c9: the `tests/unit` files for Vulkan, WebGPU, characters, the native core, skeletons, level choice, the temporal passes and Slang,
5022 passed, 86 skipped and 4 xfailed, and their 6 `serial` tests passed.  ruff, `oglc-check` and mypy clean on the files changed; clippy
clean with `-D warnings`.  pydispatcher's suite passed.  Not run here: the rest of `tests/unit` and the glTF roster.

## The main thread's frame, thirteenth pass, 2026-12-11

Branch `vk-cpu13`, from `vk-round12` (6f2881af), with branches of the same name in pyvrml97 (from `vk-cpu12`) and pydispatcher (from
`vk-cpu12`).  Radeon 8060S, 4K from 1080p, three ray options.

The main thread's CPU is 0.6 to 1.4 ms a frame lower; the aim of 1.5 ms is not met.  The underpass loses most (1.36 ms with the quality
ladder on).  The quay is now set by the GPU: its CPU is 0.7 ms lower and its mean 0.3 ms.  The p99 of 33 ms is met in every walk; the garden
stays at 30 ms.

6f2881af against the head, runs alternated, 20 s settling and 30 s of the walk, `flock` on the GPU, one run of each side (two of the hero's
base).  ms a frame.  CPU is the main thread's time from one frame's end to the next.  The GPU busy percentage was not recorded for the runs
of the first two tables, which were taken before the gate on it was added; the hero with GI and the ladder off was taken under the gate.

Quality ladder on (`OPENGLCONTEXT_QUALITY_LADDER=1`):

| walk | frame mean | p99 | main thread CPU mean | GPU median |
|---|---|---|---|---|
| hero | 16.82 to 16.22 | 19.3 to 18.7 | 16.82 to 16.22 | 14.08 to 14.03 |
| hero, GI | 17.21 to 16.61 | 19.6 to 19.1 | 17.20 to 16.60 | 15.62 to 15.56 |
| underpass | 16.91 to 15.58 | 21.6 to 18.5 | 16.90 to 15.54 | 13.94 to 14.01 |
| quay | 16.86 to 16.54 | 19.8 to 19.1 | 16.77 to 16.08 | 15.80 to 15.96 |
| garden | 17.27 to 16.80 | 30.0 to 29.9 | 16.06 to 15.22 | 16.80 to 16.71 |

Quality ladder off (`OPENGLCONTEXT_QUALITY_LADDER=0`):

| walk | frame mean | p99 | main thread CPU mean | GPU median |
|---|---|---|---|---|
| hero | 16.86 to 16.62 | 19.6 to 18.6 | 16.82 to 16.16 | 15.91 to 16.11 |
| hero, GI | not measured cleanly; head 18.70 | head 19.7 | head 16.87 | head 18.20 |
| underpass | 16.51 to 15.97 | 19.1 to 18.8 | 16.43 to 15.73 | 14.58 to 14.89 |
| quay | 17.55 to 17.17 | 22.2 to 19.8 | 17.39 to 16.32 | 16.41 to 16.53 |
| garden | 18.29 to 17.84 | 31.2 to 29.7 | 16.32 to 15.72 | 17.89 to 17.90 |

The hero with GI and the ladder off has no base figure: one base run was disturbed by other work on the GPU (a mean of 32.6 ms), the
second ran at a load average of 7.8 (18.94 mean, 17.56 CPU), and the gated third waited more than 40 minutes for the GPU lock and was
stopped.  With the ladder off the GPU is the larger of the two in the hero, the hero with GI, the quay and the garden, and the frame mean
does not follow the CPU.

### What changed

- `Device.submit_with_next(frame)` (`render/device.py`) hands a frame to the next submission.  The Vulkan device (`Timeline.follow`) runs it
  inside that submission, after the uploads recorded before it and ahead of those recorded after, so the crowds' pose passes, the figures'
  ray pose and the scene's frame leave in one `vkQueueSubmit` where they were three.  Other devices submit it at once, as before.  Up to
  `MOST_WAITING` (8) frames wait; the next one submits them.
- The skeleton batch, the lone skeleton dispatch and `FigureRays._dispatch` use it.
- `VulkanDevice` keeps its command-buffer allocate and begin infos, and `Structure` its build range, instead of making them for each call.
  `_taken` marks the buffers of a frame as used without a call each.
- `webgpuscene.indirect_records` lays out the indirect draw records of a frame in NumPy, with the index arrays kept for the frame's draw
  sizes; `mirrored` uses a triple product in place of `np.linalg.det`.
- pydispatcher `send` follows each reference once (the old path dereferenced a bound method's weak reference twice) and sorts out
  the receivers in one loop.
- pyvrml97 `localMatrices` of a node with only a translation, a rotation and a scale of one makes the matrix and its inverse from the
  rotation's cosine and sine (`transformmatrix.TurnedAndMoved`, the inverse made when asked for): 13.9 us to 3.5.

The three branches are needed together for the figures above.

### Pictures

Settled stills of the underpass at three places (the clock stepped a sixtieth of a second a frame, quality ladder off): the head differs from
the base by 0.003 to 0.007 of 255 and at most 0.002% of pixels more than 8 levels apart, where two runs of the base differ by 0.006 to
0.013 and at most 0.001%.  The hero and the quay with the ladder on differ by what two runs of the base differ by.  The underpass with the
ladder on differed by 1.1 of 255 in two of its stills: that run was taken with a load average above 10 from other work, and the ladder
changed the picture's quality with the load.  Stills are taken with the ladder off.

### Device loss that was the benchmark's

The first head run ended in `VK_ERROR_DEVICE_LOST` from `vkGetQueryPoolResults` in `pace.py`, the benchmark's own timer hook.  The hook
wrote the second timestamp of a frame in `submit` only, and a frame handed to `submit_with_next` never had one, so the read of its pair
with `VK_QUERY_RESULT_WAIT_BIT` waited for a query no submission would write.  The hook now writes it in `submit_with_next` too.  With the
hook fixed all ten walks of the first two tables ran to the end with no device loss.  Nothing in the engine waits on a frame it has not
submitted.

### Left for 16.7 ms

The main thread lost 0.6 to 1.4 ms of the 1.5 aimed at.  What remains in the hero, from py-spy samples of the head (ms a frame):

- `shape_draws` 2.1, of which the moved nodes' paths 0.7 (`transformMatrix` 0.3, `StaticStore.move` 0.2), the runs 0.4.
- Recording: `render_pass` 0.4, `draw_runs` 0.4, `bind` 0.2 and the contextlib managers of the passes 0.2, all Python.
- Idle phases 2.2: `Population.update` 1.35 (`_pose_rows` 1.0, of which the skeleton's pose 0.5), the dogs 0.3, the events 0.9
  (`TimeSensor` to interpolator to route to transform).
- The ray scene: `update` 0.9 (`_set` 0.3, `refit` 0.25), the figures' pose 0.4.
- Per-frame plans that depend on the camera or the moved set and are made again: the fog plan 0.35, the motion plan 0.34, glowing
  shapes 0.45, view lights 0.2.
- The garden's p99 of 30 ms is the rebuild of the moving set (`rayjoin`), about 6 ms on 18 frames of a 30 s walk; not worked on in this pass.

Each is below 0.5 ms and spread over many small functions; the next gain is likely to come from recording the screen-space and prepass
commands in the native core, as the runs are.

### Gates

`tests/unit` files for Vulkan, WebGPU, rays, level choice, the temporal passes, characters, skeletons, the native core and Slang: 5668 passed,
86 skipped, 4 xfailed; their 5 `serial` tests passed.  ruff, `oglc-check` and mypy clean on the files changed (mypy cannot import `OpenGL.vk`
in the preflight environment; that is the one finding, and it is on the unchanged import).  No Rust changed, so clippy was not run.
pydispatcher: 40 tests passed, ruff and mypy clean.  pyvrml97: 1887 passed outside `tests/test_x3d_corpus.py`, ruff and mypy clean; the
corpus file reached 98% in 25 minutes with no failure and was stopped by the limit set for it.  Not run here: the rest of `tests/unit` and the
glTF roster.

## The main thread's frame, fourteenth pass, 2026-12-12

Branch `vk-cpu14`, from `vk-round13` (d36f9c99), with branches of the same name in pyvrml97 (from `vk-cpu13`) and pydispatcher (from
`vk-cpu13`).  Radeon 8060S, 4K from 1080p, three ray options.

### Result

Ladder on, 3840x2160 from 1920x1080, frame mean / p99 / `cpu_median` (the time of `OnDraw`) in ms.  Head is `vk-cpu14`, base is
`vk-round13`; the tip column is the brief's.  Round 1 ran with a load average of 1 to 3 on both sides unless noted.

| scene | head round 1 | head round 2 | base round 1 | tip |
|---|---|---|---|---|
| hero | 16.27 / 18.87 / 14.09 | 16.41 / 19.04 / 14.21 | 17.59 / 21.83 / 15.08 (load to 3.8) | 16.78 / 19.0 / 14.67 |
| underpass | 15.88 / 18.22 / 13.64 | not run | 16.56 / 19.32 / 14.26 | 16.60 |
| quay | 16.33 / 19.30 / 13.82 | not run | 17.29 / 20.77 / 14.80 (load 2.8) | 17.13 |
| hero GI | 17.17 / 21.03 / 14.94 | not run | 18.21 / 24.21 / 15.59 | 17.41 / 19.8 / 15.3 |
| garden | 16.54 / 29.70 / 12.33 | 17.12 / 28.55 / 12.24 (load to 7.7) | 16.68 / 30.40 / 11.09 | 16.55 / 29.2 / 11.0 |

Discarded as disturbed by other work on the machine: base hero round 2 (load to 15.6, 16.70 / 22.00) and a first head garden round 2 (load
to 15.6, 25.73), which the head garden figure of round 2 above replaces.  The garden base gave 16.86 / 30.65 / 11.22 in a second run and
17.77 / 30.20 / 10.88 in a third (load to 4.0).

- Hero, underpass and quay are under 16.4 ms in round 1 (hero 16.41 in round 2, 0.01 over).  Hero GI is 17.17, 0.77 over: its GPU time is
  15.5 ms and its main thread 17.0 ms.
- The garden's mean is set by the GPU (`gpu_med` 16.4), not the main thread.  Its frames over 33 ms went from 10 to 14 on the base to 1
  to 4 on the head; p99 went from 30.2 to 30.4 to 28.6 to 29.7, against 25 aimed at.  The draw median rose from 11.1 to 12.3 because the
  wind work of the rest of a frame is spread over every frame; the main thread's mean CPU is unchanged at 15.7 to 15.9.
- Full quality (ladder off) was not run.  Round 2 of underpass, quay and hero GI was not run: the machine's load average stayed above 3.

Picture: settled stills of the mesh-plan scene (plain, shadows, traced, TAA, moving) on llvmpipe, base against head at the last commit:
largest difference 0 and 0 pixels over 8 levels in all five.

### Where the 14.7 ms of CPU became a 16.8 ms interval

The benchmark's `cpu_median` is the time of `OnDraw` alone.  The interval is the main thread's whole loop, and the process has one thread
(process CPU, main-thread CPU and interval agree), so every millisecond of the interval is Python on the main thread.  Measured with
`pace.py` on the hero, ladder on (ms a frame):

| part | hero | garden |
|---|---|---|
| draw (`OnDraw`) | 15.46 | 11.19 (median) |
| idle phases (events, `Population.update`, dogs, `WindSway`, `OnIdle`) | 2.15 | 2.24 (median), 3.4 with the wind spread |
| rest of the loop | 0.05 | |
| of which `vkQueueSubmit` | 0.09 | |
| of which device submit, all | 0.38 | |
| of which `begin_frame` | 0.14 | |
| of which fence waits | 0.004 | 0.70 |
| of which GC | 0.011 | |
| swapchain acquire and present | none (offscreen) | |

No wait explains the gap: the idle phases do.  The garden's median CPU is 13.5 ms and its mean 16.1: the difference is the frames in which
the wind or the ray scene's moving set did their work.

### What changed

- `WindSway.update` sets each group at its own offset in the period of `1 / rate` (golden-ratio offsets), so a frame sets about 50 of the
  122 groups of `oglc-garden` and none sets them all; before, every third frame set about 110 in 7 to 8 ms and the others none.
  `update(every=True)` sets all (the garden's `settle`).
- `FrameRays._moved_set` keeps each entry's gathered placements from one set to the next, and `_make_columns` keeps each row's placement
  by geometry, mask, record number and record.  A token change that adds entries asks only the entries it has not seen.  Entries gathered
  while a mesh waited for room, or before their picture's alpha was counted, are gathered again.  `rayjoin.groups_of` measures a geometry
  once for the call.
- `RenderPassEncoder.draw_run_rows` and `record_run_rows`: the runs of the static store are rows of five integers over registered run plans,
  and one native call records the runs of a pass between draws of another kind, binding the shared groups again where their list changes.
  `encode` adds a row for each run in place of a ten-element tuple and a dictionary update.
- pydispatcher `tap(receiver)`: a receiver of every signal is called as `receiver(signal, sender)` with no `robustApply`; `webgpuwatch.Changes`
  is one.  A Transform rotation set with two `Changes` watching: 15.2 us to 10.2.
- pyvrml97 `localMatrices` of a rotation about a centre has the `TurnedAndMoved` pair: 9.4 us to 2.0.  Every swaying group has a centre.

### Tests, red then green

Each test was run with the change taken out (a copy of the tree with the file of the base) and failed, then passed with the change.

| change | tests | red |
|---|---|---|
| `WindSway` groups in turn | `test_vegetation_wind.py`: `test_the_groups_are_set_in_turn_over_the_frames_and_not_all_in_one`, `test_every_group_is_set_where_every_is_asked_for` | 2 failed |
| moving set asks the unseen entries | `test_webgpu_rays.py::test_a_moving_set_made_again_asks_only_the_entries_it_has_not_seen` | failed |
| moving set keeps placements | `test_webgpu_rays.py::test_a_moving_set_made_again_makes_the_placements_of_the_entries_it_has_made`; `test_a_moving_set_made_again_thins_a_masked_mesh_once_its_picture_is_counted` guards the thinning and passes either way | failed |
| `groups_of` measures once | `test_ray_join.py::test_a_geometry_of_many_rows_is_measured_once` | failed |
| `Changes` as a tap | `test_webgpu_moving_statics.py` | failed with the watch taken out |
| run rows | `test_vulkan_run_rows.py` (8) | 2 failed with the implementation stashed |
| pydispatcher `tap` | `tests/test_send_receivers.py` (5) | 5 failed |
| pyvrml97 centre | `tests/test_transform_composition.py`: a rotation about a centre made with no matrices | failed |

Rendering subset, `tests/unit` files `test_webgpu*`, `test_vulkan*`, `test_slang*`, `test_temporal*`, `test_quality*`, `test_render*`,
`test_backend*`, `test_ray_join`, `test_vegetation_wind`, `test_showcase_garden` (208 files), `-n 3 -m "not serial"`, on llvmpipe
(`OPENGLCONTEXT_WEBGPU_ADAPTER=llvmpipe`, the container's default WebGPU adapter being the radeonsi OpenGL one, which draws no G-buffer):

- Native on: 6176 passed, 282 skipped, 4 xfailed, 8 failed.
- `OPENGLCONTEXT_NATIVE=off`: 6137 passed, 296 skipped, 4 xfailed, 22 failed; 14 of the failures were `test_render_core*.py`, which call the
  native loop, and are skipped where it is off since `ff2e433d`.
- The 8 that remain are the same on `vk-round13`: 4 `test_vulkan_parity` glass cases (the `tests/reference_images` submodule is not
  checked out in the worktree), `test_a_noise_generator_draws_the_same_noise_on_a_gpu_and_a_cpu[webgpu]`, two `TestBillboardsInADrawingInALayerSet`
  cases and `test_a_full_probe_is_built_once_and_lights_the_scene_it_is_asked_for`.  They are not fixed here.

ruff and `oglc-check` clean on the files changed, mypy clean but for the `OpenGL.vk` import it cannot resolve, clippy clean on the native
crate; `cargo fmt` is not installed here and was not run.

### Left for 16.7 ms

- Garden p99 is 28.6 to 29.7 against 25: the rebuild of the moving set is 1.6 ms on 440 entries in the micro-benchmark where it was 9.3, and
  what remains of the slow frames was not taken apart again after the placements were kept.
- Hero GI is 0.77 ms over 16.4: GPU 15.5 ms and main thread 17.0 ms.
- Screen-space and prepass commands are not recorded in the native core.  `ScreenPass.run` measures 7.3 us of its own; the cost is spread over
  the Python around it, in a flat profile of functions under 0.5 ms each.
- Full quality and round 2 of three scenes were not measured.
- pydispatcher `tap` and the pyvrml97 centre path are needed for the figures above; `Changes` falls back to `connect` without a tap, so the
  floor on pydispatcher stays where it is and a release brings both.
