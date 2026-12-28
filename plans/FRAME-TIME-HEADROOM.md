# Frame time headroom

The hill-runner demo (3840 x 2160, PBR with three shadow cascades, about 113 shapes and
75 draws a frame) ran at 33 to 55 frames a second on a Radeon 8060S, and slowest where the
ground cover was densest. The GPU took 7 to 11 ms a frame. The main thread's Python did the
rest, so the work was on the main thread's CPU time, not on drawing.

## Measuring

Four numbers decide a change, none of them a window's average frame rate:

- Main-thread CPU per frame (`time.thread_time` between frames): median and 99th percentile.
  It does not move with the display's 60 Hz rate, and moves less with what else is running.
- Frame interval percentiles and the count over 25 ms, with the stall tracer
  (`OPENGLCONTEXT_STALL_MS`, `OPENGLCONTEXT_STALL_TRACE`) for what the main thread was doing in
  a slow period.
- Wall time of each stage, by wrapping the stage's method and summing over a window.
- Calls a frame of the function being replaced, which does not drift with the machine.

Other work on the machine moves every timing. A 32-thread machine with 16 cores shares each core
between two threads, and another busy process on the sibling thread slows the main thread by
10 to 30 per cent. Comparisons were run one after the other on a quiet machine, and a change was
kept where its call counts and its CPU time agreed.

## Results

Same course, seed 1, 175 s, 4K, windows of 10 s after a 20 s start:

| Build | Mean fps | Worst window | CPU a frame (idle + submit) |
|---|---|---|---|
| Original | 43.4 | 33.5 | 21.9 ms |
| Disc cull on the processor | 46.5 | 39.6 | 20.2 ms |
| Culling on the GPU (grass, impostors, trees) | 50.4 | 45.4 | 18.6 ms |
| Ground cover scattered in processes | 58 to 60 | 58 | 16.6 ms |
| Game update, fog and display memo, own-program shapes | 59.3 to 60 | 59.3 | median 11 to 12 ms |

On the last build the median frame is the display's 16.7 ms, the 99th percentile 18 to 22 ms, and
no frame in 5,200 took more than 20 ms in the stall harness. Cutting the grass density by a fifth
added one frame a second: what is left costs the same for any number of instances.

## What landed

- `CulledRows` takes a disc: `GroundCover.select` sets the disc on each clump node, which
  stages the whole cache once per scatter (`viewcull.py`, `cover.py`).
- `GPUCulledRows` and `shaders/veg_cull.comp`: the set is uploaded once, a compute pass keeps the
  instances in the view and the disc and counts them in an indirect draw command. Clumps, cards
  and impostors use it; so do the near-mesh trees, with a command for each of the trunk and the
  crown (`gpucull.py`, `nearmesh.py`). `OPENGLCONTEXT_GPU_CULL=0` keeps the processor's culling.
- `CoverProcess` and `CoverScatterMaker`: the scatter runs in a child process
  (`coverprocess.py`). With the scatter off the game held 59 to 60 fps, which is how much the
  threads cost the render thread through the interpreter lock.
- `FrameState` holds the frame's tone curve and fog, each worked out once.
- A geometry that draws with its own program (`drawsOwnProgram`) is not given the pass's
  material state. About 50 of 85 `configure_appearance` calls a frame were for vegetation nodes
  that ignore it.
- `GLLayer.ensure_gl` makes a node's objects again in a context other than the one it made them
  in.
- hill-runner: coins placed once, the camera floor looked up once per 2 m, and the course's
  arithmetic on plain numbers (5.1 ms to 2.8 ms for the update); the runner's scatter processes
  (`--no-scatter-process` turns them off).

## Open

- Restarting a run takes 3.8 s against 2.5 s before: 0.55 s of that is closing and starting the
  scatter processes. The rest is the rebuild of the course and the first scatter, in line.
- A fullscreen window that the compositor stops presenting blocks in the swap. That is the
  display's frame callback and not the game.
- A glisteel frame captured under load can come out with the road dark and lit in another run of
  the same scene, with either culling. Image-based lighting that adapts to the frame rate is the
  likely cause and has not been confirmed.
- Remaining main-thread cost by stage: the opaque pass 3.4 ms (the PBR shapes, 0.7 ms of it the
  material setup for each), shadow maps 2.0 ms, view preparation 2.3 ms, the update 2.3 ms.

## Pass work, measured one change at a time

Each change was measured on identical frames (a fixed clock, so every run plays the same course),
by main-thread CPU per frame over 2,400 frames, alternating the builds for three rounds. The
benchmark's own repeat of the same code differs by 1.5 per cent, so a change under about 0.3 ms
was kept only where a call count, or a stage's time with the work it replaced, shows it.

Kept:

- An instance grouping works a shape out once: the key's answer serves the flag, so the
  grouping's 288 shape lookups a frame are 185. 0.83 ms to 0.57 ms in the grouping's own timer;
  about 0.1 ms of the frame.
- The opaque pass sets up no draw for a shape whose geometry draws with its own program: matrix
  uploads a frame 146 to 95, zone setups 83 to 32, 0.4 ms of that pass's timer.
- `shadowFarInterval`, off by default: the cascades beyond the nearest drawn every second or third
  frame. Depth draws a frame 3 to 2 (interval 2) and 1.7 (3); the main thread 11.8 ms to 11.1
  (2) and 10.8 (3). At 3 the hill runner's frame differs from every-frame shadows in 0.017 per
  cent of its pixels, none by more than 12 of 255.

All kept together, the main thread's CPU per frame on the same frames is 11.68 ms before, 11.49
with the interval at 1 and 10.87 with it at 2.

Not kept, with what was measured:

- A memo of `appearance_alpha`, `x3d_lit` and `Appearance.sortKey`: they cost 0.13, 0.12 and 0.21 ms
  a frame in all, at about one call for each shape. A cross-frame memo wants field-observer
  invalidation, including a texture's alpha, which changes as its image loads.
- Keeping the walk's rows from one frame to the next: 0.04 to 0.07 ms off a 0.77 ms walk. The time is
  the scenegraph's per-path lookups (`transformMatrix` 2.4 us, `getPoints` 1.2 us, twice a path),
  and not the array writes.
- Skipping the per-shape fill style, texgen, wave, vertex colour and solid colour setters when
  nothing changed: with all of them stubbed out the frame is 0.14 ms shorter.
- The per-draw transforms in one buffer: the matrix upload is 0.25 ms of a frame, under 2 per
  cent, for a change to both shaders and a second draw path.
- `greatestDepth` reading the walk's answer in place of asking each volume again: at most 0.18 ms.

Left, each under 0.3 ms: the second `getPoints` per path, the caster-geometry arrays rebuilt each
frame (`_casterWorldGeometry`, 0.23 ms), and the PBR shape's `configure_appearance`, which costs
0.66 ms for 34 shapes and whose same-material early-out also wants the same `Appearance`.

## Cover latency through the scatter process (2026-11-06)

Grass and plants appeared inside the drawn disc after about 3 km of a hill-runner run, at top
speed (24 m/s), in every country. The session journal of an on-screen run at 3840 x 2160 from 3000 m
(`oglc-hill-runner --demo --start-distance 3000 --speed 24`, `OPENGLCONTEXT_TELEMETRY`) held the
cover's own marks: `cover-staged`, `cover-warmed` and `cover-gap`.

- Before: 45 episodes in 90 s in which the camera was past the staged ground, 17.1 s in all, the
  worst 26.6 m past it; a near scatter waited 0.7 s (grass) and 1.05 s (plants) at the median and
  2.3 s at the worst.
- Cause: `tileprocess` sent each message as two writes on a TCP socket with Nagle's algorithm on, so
  the second write waited for the receiver's delayed acknowledgement, 40 ms each way. A trivial
  request took 80 ms; a near scatter makes one request per species and rung, 14 for the plants and
  16 for the grass, in turn. The scatter itself, on ground already made, takes 0.01 s in line.
- After `TCP_NODELAY` on both ends: a round trip is 0.06 ms; a near scatter waits 0.05 s (grass) and
  0.02 s (plants) at the median; 28 episodes in 90 s, 2.7 s in all, the worst 6.1 m (inside the
  fade band of the disc's edge). What is left waits 0.3 to 0.5 s on ground `prepare` had not yet
  made.
- Not done: one request per scatter in place of one per species and rung; the scatter process
  reports no block count (`scattered` is 0 in `cover-staged` while a process scatters).

## Market town at 3840 x 2160 (2026-11-08)

The baked market town (openglcontext-towns, 144 leaf tiles of 49 m, joined 2 x 2 and 4 x 4 above them) on
the Radeon 8060S, standing in an arcade street at 3840 x 2160 with the tile selector's default
16 pixel error. Averages are over 150 frames after the town has loaded; a scripted run takes about
2400 frames to load, and averaging from the first frame measures an empty scene.

What a frame is made of: a full tile is about 38 primitives, one for each of its texture sets (34
of 43 in the median tile are different image sets, not colour variants), and a median full tile
is 159 000 triangles; the eleven or so full tiles in view are 440 to 540 draws.

| Part | ms |
|---|---|
| Frame interval | 23.0 |
| Render CPU | 21.5 |
| Opaque pass | 13.0 to 14.0 |
| Shadows | 2.8 |
| Culling | 1.8 |
| Instance grouping, finding no group | 1.3 |
| Transparent pass | 1.0 |
| GPU, opaque pass | 11.3 |

A shape's draw is 20 us of Python (`Shape.Render` with wrappers that add about 25 per cent):
`configure_appearance` 8.8, the mesh's `render` 6.7, the rest of `Shape`'s setters 4.8. No step is
more than a few microseconds. cProfile reports the same steps 3.5 times larger and points at the
`getattr` calls; the clocks do not.

The draw count scales with the resolution: the tile selector's error is in pixels, so 4K refines at
twice the distance of 1080p and draws 537 shapes where 1080p draws 271. The cost of a draw does
not change. `oglc-view --sse 32` at 4K selects what 1080p does, and takes the opaque pass from 14.1
to 10.4 ms.

Built (the depth pre-pass is off by default, see "Artifacts seen with the pre-pass, the pool and the upload budget on" below; the other two are on):

- The depth pre-pass (`passes/depthprepass.py`, docs/renderpasses.rst#depth-prepass) writes the
  depth of the opaque shapes that write every fragment they cover, and the lit pass draws with
  `GL_LEQUAL`. GPU time in the opaque pass falls from 11.3 to 6.5 ms. At the default error the frame
  is limited by the CPU and stays at 23 ms; at `--sse 32` the frame goes from 19.7 to 13.6 ms.
  A first version that put alpha-masked cards in the pre-pass wrote their whole quads as depth and
  left holes in leaves, planters and window greenery; the shape of that failure is a test.
- `GroupingBackoff`: after 30 frames in a row with no group, the search for shapes to instance is
  made one frame in 16. A scene of unique tiles gets 1.3 ms of a frame back.
- Repeated draw state: a shape drawn after one with the same appearance, in a mesh kind that
  answers `drawSignature()` the same, goes straight to the mesh's draw and skips the preamble. The
  pass sorts by material, so about four draws in five qualify at the default error.

All three together, at 3840 x 2160 in the same street: the frame interval goes from 23.0 to 18.1 ms
(43 to 55 fps) at the default error, and from 19.7 to 12.4 ms (51 to 80 fps) at `--sse 32`. The
opaque pass's CPU time goes from 13.0 to 9.3 ms and from 9.9 to 5.3 ms.

Not done:

- Draws across tiles. Each tile's 38 primitives repeat the town's few dozen texture sets, so the
  draws grow with the tiles in view and not with the materials. Pooling each material's vertex data
  from all resident tiles in one buffer, with the tile's placement in world coordinates or read by
  `gl_DrawID`, would draw each material once with `glMultiDrawElementsBaseVertex` over the visible
  tiles' ranges: the draw count becomes the number of materials in view, and the 440 to 540 shape
  draws of the opaque pass become about as many as the town has texture sets. It needs an allocator
  that frees a tile's ranges when the tile is released, and a visibility list built each frame from
  the culling's survivors.
- The draw steps that remain after a repeat: the mesh's `render`, the matrices and the draw state
  are about 10 us a shape.
- The tile selector's error scaled by the viewport height, so that a 4K display and a 1080p display
  select the same tiles for the same view.
- The river: its reflection draws the opaque set a second time (11.5 ms of 35 at the bank).

## Walking each sample (2026-11-08)

`tools/walkthrough.py` walks each baked sample along the `walk.json` its bake wrote (`oglc-view --walk-route`), with session
telemetry recording every frame between the marks `walk-start` and `walk-end`, at 3840 x 2160, and judges the frames: the 99th
percentile at most 16.7 ms, no frame over 33.4 ms, no second under 60 frames. The walk starts once every tile asked for has
loaded and the collector has been told to leave what is loaded alone (a mark `gc-frozen`).

The first walk of `tiles-breton` at 5 m/s: 73 fps on average, a median frame of 12.1 ms, a 99th percentile of 26.4 ms, a worst
frame of 335 ms and a worst second of 31 frames. The stall tracer (`OPENGLCONTEXT_STALL_TRACE`) said what the long frames were:

| Cause | Where | Change | Worst frame after |
|---|---|---|---|
| Every array of each new tile's meshes hashed to look for a copy to batch with | render thread, first draw of the tile | the tile loader marks meshes `unique` | 244 ms |
| Images decoded from their files | render thread, first use | decoded on the loading thread | 244 ms |
| Full garbage collections of the loaded world | any frame, every few seconds | one collection and `gc.freeze()` once the world has loaded (`gcpacing`) | 63 ms |
| GL buffers and textures of a new tile made in one frame | render thread | `uploadMilliseconds` (4 ms a frame): a shape whose objects are not made waits | 40 ms at tile arrival |
| Bounds of each mesh worked out with strided argmax | render thread, first walk of the tile | `fromPoints` by `min` and `max`; bounds made on the loading thread | |

Worker threads doing the bounds through the scenegraph's cache (`Shape.boundingVolume`, which connects dispatcher signals)
starved the main thread, and it was removed; a mesh's own `boundingVolume` holds no signals and is made on the loading thread.
A shorter interpreter switch interval did not change the frame times.

Pooled static meshes (`meshpool`, docs/renderpasses.rst#mesh-pool) hold a tile's vertices in shared buffers and draw runs of
them with `glMultiDrawElementsBaseVertex`. They draw the same pixels in fewer calls; the frame time is within noise of
drawing each mesh singly, because the Python work per shape is what remains.

Not done: GL objects made on the loading thread through a context that shares the main one, with a fence before the main thread
draws what it made. It removes the 4 ms a frame a tile's arrival still takes on the render thread, and needs a window system that
can make a shared context (GLFW can; the others differ).

## Artifacts seen with the pre-pass, the pool and the upload budget on (2026-11-08)

The three features above went on by default and the viewer showed, in the market town: long plain-colour and stretched bars across
the screen, flashing and popping on surfaces with nothing else behind them, and ground showing plaster textures. Each of the three
accounts for part, and all three are now off by default (`ContextDefinition.depthPrepass`, `meshPool` and `uploadMilliseconds`; the
environment variables are `OPENGLCONTEXT_DEPTH_PREPASS`, `OPENGLCONTEXT_MESH_POOL` and `OPENGLCONTEXT_UPLOAD_MS`).

| Feature | What it did | State |
|---|---|---|
| Upload budget | A shape whose GL objects the frame had no time to make was skipped, so the geometry behind it showed until the tile's objects were made | off; the loader-thread shared-context upload above is the way to remove the hitch without holes |
| Depth pre-pass | The lit pass drew with `GL_LEQUAL`, which changes which of two coplanar surfaces wins from the first drawn to the last drawn: plaster over ground | off; fixed 2026-11-20: the pre-pass writes its depth behind by polygon offset and the lit pass keeps `GL_LESS`, with a test that coplanar surfaces have the same winner either way; not yet checked on the user's GLFW display |
| Mesh pool | Meshes of 300 to 3000 vertices drew as streaks across the frame under GLFW on the radeonsi driver. The uploaded data, the draw arguments and the vertex array state read back correct, and the EGL backend draws the pooled and unpooled paths identically | off; cause not found. The radeonsi culling fault in plans/MESA-NGG-CULLING-W0.md is a candidate and `AMD_DEBUG=nonggc` the test |

The comparison that should have caught them was a settled capture at several poses along a walk, the same scene twice for the noise
floor (0.2 % of pixels), and each feature against it, with the images looked at. The earlier comparisons were of small scenes and fixed
poses. A feature is switched on by default after that comparison, on the display a player has.

Walks of the samples at 3840 x 2160 with the three off: `tiles-breton` 65.7 fps (median 14.6 ms, 99th percentile 25.9 ms, worst
81.7 ms), `tiles-english` 70.4 fps (14.0, 24.0, 68.1), `tiles-fantasy` 48.1 fps (21.5, 36.3, 67.7), the gallery 154 fps (6.3, 15.3,
56.5, worst second 43 fps). None passes. What is left to find is the 35 to 60 ms of a tile's arrival, the per-draw Python cost at 4K
(about 20 us a shape, 100 to 140 materials in view) and the river's reflection.

## Uploads on a thread of their own (2026-11-09)

`ContextDefinition.backgroundUploads` (`OPENGLCONTEXT_BACKGROUND_UPLOADS`, off by default) has a streamed world's static
meshes get their GL buffers on an `UploadThread` (docs/loading.rst#background-uploads), through a context that shares the
window's. `TilesetRuntime` draws a tile once `GLTileUploader.prepare` has finished its meshes, and its nearest prepared
ancestor until then. PyOpenGL's `dispatch.share_context` gives the shared context its window's identity so buffers are
deleted from either thread.

Walks of `tiles-breton` at 3840 x 2160, default error, offscreen through EGL on the 8060S, no stall tracer:

| | fps | median | p99 | worst frame | frames over 33 ms | worst second |
|---|---|---|---|---|---|---|
| uploads off | 68.0 | 14.5 | 22.5 | 118 ms | 11 | 42 |
| meshes and textures | 66.6 | 14.9 | 24.0 | 59.5 ms | 4 | 41 |
| meshes only | 68.3 | 14.4 | 23.2 | 61.3 ms | 3 | 40 |

What the measurements showed:

- Before the change the stall tracer put 40 to 70 % of the arrival stalls in `glBufferData` (a tile's first draw) and the rest in
  `Image.tobytes` and `texture.store`.
- Preparing every tile the loader finishes, instead of the tiles selected for drawing, made frames worse: it makes objects for
  tiles that are prefetched, around the camera or held as fallbacks, and the walk's worst frames went to 250 to 430 ms.
- A job for one tile's 45 meshes takes 70 to 100 ms on the upload thread. The time is in `glBufferData` of fresh memory, about
  0.4 GB a second, and a tile's meshes are about 35 MB: 64 bytes a vertex, of which the vec4 tangent and vec4 colour are 32.
  Frames that overlap a job are 1.5 ms slower than the rest.
- Stored and mipmapped through the shared context, textures block the render thread's `glDrawElements` for a second or more
  at times. A stress loop of the route at three times its speed, eight runs each: no upload thread, 2 runs with a stall over
  400 ms (5 stalls, the longest 964 ms); meshes and textures, 4 runs (22 stalls, the longest 4.4 s); meshes only, 2 runs (4
  stalls). The tile uploader prepares meshes only; `imagetexture.texture_job` and `prepare_textures` remain for a caller
  that wants them.

Not done:

- The default error at 4K still gives a median of 14.4 ms: 537 draws at about 20 us each, the shadow pass, the cull and the
  scene walk. A walk of the same route at `--sse 32` has a median of 13.8 ms, so the draws of the near tiles are most of it.
- The vertex data: an interleaved or quantised layout (positions at float, normals, tangents and colours as 8-bit
  normalised, texture coordinates as 16-bit) is 24 to 28 bytes a vertex instead of 64, and a constant colour need not be
  stored.
- The rare stalls of a first draw on the render thread (the stress loop's control).
- The setting is verified offscreen through EGL. GLFW on the window's own display is not.

## Clean baseline of every sample, and the river's reflection (2026-11-20)

All eleven samples walked at 3840 x 2160 on an idle GPU, uploads off and on back to back (table in
`/workspaces/OpenGL-dev/plans/2026-11-09-frame-rate-gate-handoff.md`). None passes. The tile worlds sit at a median of
14.4 to 18 ms; the gallery is at 7.3 ms and misses only on single frames of 44.9 ms (off) and 33.7 ms (on).

`tiles-fantasy-city-night`, the worst (807 frames over 33 ms, p99 40 ms), spends 134 of 467 seconds of render time in the
`reflections` phase. Measured on that world:

| Reflection setting | median | p99 | frames over 33 ms |
|---|---|---|---|
| default (`rest` 3, `range` 150 m, two bounces) | 17.4 ms | 40.0 ms | 807 |
| `OPENGLCONTEXT_PLANAR_REFLECTIONS=0` | 16.2 ms | 26.3 ms | 51 |
| `OPENGLCONTEXT_REFLECTION_BOUNCES=1` | 17.1 ms | 39.5 ms | 680 |
| `OPENGLCONTEXT_REFLECTION_MS=3` | 17.4 ms | 40.8 ms | 702 |
| mirror size cull at 6 texels instead of 2 | 17.2 ms | 40.2 ms | 735 |
| mirror size cull at 12 texels | 17.6 ms | 40.8 ms | 884 |

Where the river is in view, frames alternate between about 19 and about 36 ms: the mirror view is a second draw of the
town and costs as much as the main view, and it is drawn every other frame. Its cost is the CPU of drawing the same large
shapes again, so a GPU-time target (`reflectionMilliseconds`), fewer bounces and a coarser small-shape cull do nothing.
What would is a mirror view that draws less: tiles one level coarser than the main view's (the reflection is a quarter
of the pixels and rippled), or the draw split over frames. Neither exists; both need the pass to give a view its own
set of drawables.

### What a 4K frame is made of (2026-11-20)

`tiles-breton`, 3840 x 2160 against 1920 x 1080 at the same tile selection (`--sse 32`): 13.2 and 8.1 ms. A frame at 4K
is bounded by the GPU, not the CPU: 5 ms of it is the cost of the pixels. Along the route the frame is about 12 ms plus 9 to
12 us a draw, so the draws are 2.6 to 6.6 ms of the median.

Medians at 4K, one change at a time, against 13.4 ms:

| Change | median |
|---|---|
| shadows off | 10.0 ms |
| image-based lighting off | 12.6 ms |
| screen-space transmission off | 13.1 ms |
| depth pre-pass on (fixed) | 12.3 ms |
| shadow cascades 1, 2, 3 | 12.9, 13.7, 14.3 ms |
| soft shadows off; shadow distance 150 m; far interval 3 | 13.5, 13.1, 12.9 ms |
| Python garbage collector off | no change |

Shadows are 3.5 ms in all and no setting of theirs moves more than 0.5 ms: the cost is the machinery (the caster draws,
the per-frame cascade and depth-range work, the lit shader's shadow lookups at 4K). A cheaper shadow pass is the next
lever, ahead of the draw count.

### The lit shader's optional parts (2026-11-21)

`ContextDefinition.shaderFeatures` compiles the PBR program's optional parts in or out once for the whole scene. GPU time of
`shaderRenderOpaque` on `tiles-breton` at 3840 x 2160 (two runs of each agree to 0.15 ms):

| Compiled in | opaque pass | frame interval |
|---|---|---|
| all (default) | 7.9 to 8.0 ms | 12.9 to 13.8 ms |
| none | 5.65 ms | 11.8 ms |
| one group: lobes (clearcoat, sheen, transmission); extension-textures with texture-layers; planar-reflection with zone-probes; volume-scatter | 5.8 to 5.9 ms | 12.0 to 12.3 ms |
| lobes + extension-textures + texture-layers | 7.1 ms | 12.6 ms |
| lobes + planar-reflection + zone-probes + volume-scatter | 7.1 ms | 12.6 ms |
| all but volume-scatter | 7.8 ms | 13.3 ms |

The cost is not additive: one group costs 0.15 to 0.25 ms, two together 1.5 ms, all of them 2.3 ms. The program's register
footprint crosses a threshold between one group and two. A town draws plain metallic-roughness materials, so a program
with none of the parts, chosen per material, would take about 2.3 ms off the opaque pass. Not measured: how the frame
looks without the transmission lobe (breton's windows), and the cost of a program switch per material group.

### Per-material lit programs (2026-11-21)

`shaderFeatures='auto'` (now the default) compiles the lit program once for each set of optional parts the scene's
materials need and draws each opaque shape with its own. The classifier is `passes/shaderfeatures.py`; the selection,
ordering and program switch are `passes/variantdraw.py`; the variants are `PBRShaderProgram.variant_for`. Documentation:
`docs/ubershader.rst`, "Programs Per Material".

`tiles-breton`, 3840 x 2160, offscreen EGL on the 8060S, 50 s walks alternated, the bench lock held:

| shaderFeatures | opaque pass (GPU) | frame interval p50 |
|---|---|---|
| all | 8.64 and 7.98 ms | 14.24 and 14.45 ms |
| auto | 5.83 and 5.64 ms | 12.86 and 12.05 ms |
| none | 5.64 and 5.72 ms | 12.12 and 12.24 ms |

Breton's materials need no optional part, so `auto` draws it with the program holding `zone-probes` alone and reaches the
`none` ceiling. The GPU timer for shadows reads 0.8 ms under `all` and 1.2 to 1.5 ms under the others; the frame interval
is the measure that holds.

The gate (`tools/walkthrough.py`, offscreen EGL, one walk each):

| world | all | auto |
|---|---|---|
| tiles-breton | 65.8 fps, p50 15.1, p99 24.2 ms | 73.8 fps, p50 13.3, p99 20.8 ms |
| tiles-fantasy-city | 50.1 fps, p50 18.1, p99 40.7 ms | 54.7 fps, p50 16.3, p99 41.6 ms |

No world passes the 60 fps gate at 4K yet; the p99 of both towns is dominated by frames the program choice does not touch.

Checks: the 157 conformance views drawn with `all` and `auto` on llvmpipe are pixel-identical; a mixed scene (plain, clearcoat,
sheen, extension maps, texture layers, mirror) is pixel-identical drawn singly and instanced, with zones, a clip plane, fog and
shadows on (`tests/unit/passes/test_shader_variants.py`).

Limits: `zone-probes` stays in every program the driver can have it in (the scene's probe is a cube-map array when a
program reads zone probes). Picking, a frame with texture projectors, a frame drawn for several views, the depth pre-pass,
shadow depth and the transmissive and blended passes use the full program. Shapes drawn at one depth by two programs come
out in the order their programs are drawn, which differs from the order `all` draws them. A variant compiled on the render
thread is a first-draw hitch; with `backgroundUploads` on it compiles on the upload thread and the full program draws
meanwhile.


## Gallery at 4K, `shaderFeatures` `all` against `auto` (2026-11-21)

Three alternating pairs on the offscreen EGL gate, 3840 x 2160, Radeon 8060S, under the GPU lock. Other sessions ran CPU
work beside the runs (a unit suite on one core, with bursts to several), so the pairs differ from one another by more than
the modes differ.

| Run | all | auto |
|---|---|---|
| 1 | p50 7.6, p99 17.1, worst second 50 fps | p50 7.0, p99 20.3, worst second 41 fps |
| 2 | p50 7.7, p99 15.7, worst second 58 fps | p50 6.9, p99 15.2, worst second 55 fps |
| 3 | p50 7.8, p99 16.5, worst second 56 fps | p50 7.0, p99 17.8, worst second 48 fps |

Both modes miss the gate. `auto` lowers the median by 0.7 to 0.8 ms (and the p99 outside the stretch below, 11.5 to 9.7 ms).
Every frame over 16.7 ms but a handful falls in one stretch of the walk, 200 to 222 s in, near x 640, z -2890: in that
stretch the median is 8.3 to 8.5 ms with `auto` and 9.2 to 9.8 ms with `all`, and the p99 is 21 to 26 ms in both. Draw time
there is 5.6 ms of CPU, so the stretch is GPU-bound. The quietest pair (run 2) shows the modes equal in the stretch;
the runs where `auto` is worse overlapped bursts of other work. Neither mode has a frame over 33 ms.


## The river's reflection as a probe, on the render-API layers (2026-11-24)

The `river-probe` branch (cut 2026-11-21 from the develop before the render-API restructuring) is ported onto the
layered passes. Where the branch is documented: `docs/reflections.rst` (Probes), `docs/extensions/OGLC_hook.rst`
(`reflectionProbe`), `docs/rendering-apis.rst` (per API).

What each piece became:

| Branch piece | Port |
|---|---|
| `loaders.hdr.save_hdr`, `save_hdr_bytes` | cherry-picked unchanged |
| `passes.mirrorprobe` (faces, file, store, `equirect`, `box_direction`) | the branch's final module; no GL |
| `PlanarReflector` `probe`, `probeCentre`, `probeExtent` | unchanged |
| `passes.mirrorprobegl` (GL calls) | `passes.mirrorprobetextures`: the textures are made through `render.resources` as `RGBA16F`, bound on `REFLECTION_UNIT`; no API import |
| `pbr.frag` probe lookup | as written, in the `PBR_PLANAR_REFLECTION` block; compiles as GLSL 330 and through the ES dialect |
| uniforms set by `set_mirror_probe` in `mirrorprobegl` | `PBRShaderProgram.set_mirror_probe` beside `set_planar_reflection` |
| `reflectionpass` per-draw probe | as on the branch, plus `mirrorsRead` and `readsMirror` for the planned-draw paths of `_flat.py` and `shapedraw.py`, and `_probe_applied` in `variantdraw.PASS_MEMOS` |
| capture (`drawCubeFaces`, `requestMirrorProbe`, `mirrorprobecapture`) | `read_faces` reads each face with `TextureObject.read`; the rest as on the branch |
| water tag `reflectionProbe*` | unchanged |
| the intermediate commits (cube sampler of its own on unit 36) | dropped: the branch's last two commits replaced that design |

Added in the port: `OPENGLCONTEXT_MIRROR_PROBES` (1 reads probes, 0 draws every mirror a view), and the unit's picture is
tracked apart from the program's uniform memo (`MirrorProbePictures.current`), because the reflection unit is shared by
every lit program while the memos are per program.

The shapes of a run that read a probe are left to `Shape.Render` as the shapes that read a reflection are, so the shape-draw
records do not batch a probed mirror with shapes that read none.

Per API: GL and ES read probes (`tests/unit/passes/test_mirror_probe_gl.py` passes on llvmpipe GL, llvmpipe ES and the Radeon 8060S
through GLFW). WebGPU has no probe lookup: `mirrors.wgsl` and `pbr_lit.wgsl` read the atlas through a `MirrorState` table and a
texture of group 3, one atlas for a plan, so a second picture per mirror needs a probe texture array and a `MirrorState` of
two more vectors. A probed mirror is planned a view there and `WebGPUPass.note_mirror_probes` logs one warning. Open: the
WebGPU lookup.

Pixel parity with the branch: `oglc-view` captures of `tiles-fantasy-night-probe` at three poses along the river (1280 x 720,
llvmpipe) differ from the branch's by 9, 1172 and 5 pixels of 921600 over 8; the 1172 are the animated mill wheel and its
building. The probe water against the planar water of the same poses differs over 14000 to 53000 pixels, as on the branch
(lighter, with the reflected sky as white patches where a ripple tilts the ray).

Walk at 3840 x 2160 (`tools/walkthrough.py`, the day tileset, the offscreen EGL gate on the Radeon 8060S, each run under the bench
lock after `quiet_run.sh`; other sessions' CPU work ran beside them, so a repeat of the same configuration moves by a few ms):

| World | Engine | Reflection | fps | p50 ms | p99 ms | worst frame ms | frames over 33 ms | worst second |
|---|---|---|---|---|---|---|---|---|
| tiles-fantasy-night-probe | develop | planar (the tag's probe not read) | 45.3 | 17.8 | 53.3 | 286.7 | 2422 | 21 fps |
| tiles-fantasy-night-probe | port, `OPENGLCONTEXT_MIRROR_PROBES=0` | planar | 42.9 | 19.0 | 56.4 | 209.8 | 2685 | 23 fps |
| tiles-fantasy-night-probe | port | probe | 68.3 | 14.3 | 25.0 | 188.8 | 27 | 42 fps |
| tiles-fantasy-city-night-probe | develop | planar | 59.2 | 14.2 | 45.8 | 679.3 | 1277 | 15 fps |
| tiles-fantasy-city-night-probe | port, `OPENGLCONTEXT_MIRROR_PROBES=0` | planar | 49.5 | 15.9 | 51.5 | 718.0 | 2677 | 12 fps |
| tiles-fantasy-city-night-probe | port | probe | 75.6 | 13.1 | 23.1 | 368.9 | 51 | 34 fps |

The probe cuts the median by 2.9 to 4.7 ms and the p99 by 23 to 31 ms against the planar rows of the same build. The rows
for develop and for the port with probes off are the same code path and differ by 2.4 ms (night) and 1.7 ms (city) in the
median, which is the size of the run-to-run movement; the probe's difference is larger than that. Every walk still
fails the 60 fps gate on its worst frames (tile arrivals, 190 to 370 ms), which the probe does not touch.

## Port of the draw-cost work onto the swappable-API develop (2026-11-24)

Branch `port-draw-cost`, cut from `develop` at `36edbe96`. The branches `draw-cost` (27 commits) and `draw-cost-temporal`
(32) were cut from `df786aec`, before the shape records, the walk memo and the draw records. Each commit was read against
the code that is there now, and what is wanted was measured before anything was ported.

### Where the town gallery stood on `develop`

Offscreen EGL, 3840 x 2160, Radeon 8060S, `tools/walkthrough.py`, one walk each, GPU lock held, other agents' runs
alternating with these on the same lock. The walk of the gallery passes the gate (188.9 fps, 4 frames over 16.7 ms), where
the `draw-cost-temporal` branch's tip, option off, had 148.1 fps and 62 frames over (its own walk, on the code before the
shape records; the same code had 379 frames over in another run that day). The tile worlds fail on the median: their frame is the
GPU's at 4K, and the main thread's cost is under it (6 to 8.5 ms of CPU against a 12 to 14 ms frame in `tiles-breton`).

| World | fps | p50 ms | p99 ms | max ms | over 16.7 ms | over 33 ms | worst second |
|---|---|---|---|---|---|---|---|
| gallery | 188.9 | 4.9 | 11.2 | 17.0 | 4 | 0 | 86 fps |
| tiles-breton | 81.0 | 12.2 | 24.5 | 176.4 | 3311 | 21 | 55 fps |
| tiles-english | 75.5 | 12.9 | 24.7 | 207.8 | 3757 | 23 | 44 fps |
| tiles-fantasy | 45.5 | 17.5 | 53.1 | 179.7 | 7369 | 2517 | 24 fps |
| tiles-german | 69.6 | 14.0 | 26.6 | 166.5 | 5453 | 34 | 33 fps |

After the port (the port at `0736027d`, the option off unless said), the same walks:

| World | Run | fps | p50 ms | p99 ms | max ms | over 16.7 ms | over 33 ms | worst second |
|---|---|---|---|---|---|---|---|---|
| gallery | `develop` | 188.9 | 4.9 | 11.2 | 17.0 | 4 | 0 | 86 fps |
| gallery | port | 189.8 | 5.0 | 10.4 | 17.1 | 1 | 0 | 98 fps |
| gallery | port, second walk | 190.5 | 4.8 | 10.5 | 16.2 | 0 | 0 | 98 fps |
| gallery | port, temporal visibility on | 190.8 | 4.9 | 10.2 | 16.5 | 0 | 0 | 102 fps |

Breton, the one tile world walked under the port, with the option off and then on (one walk each):

| World | Run | fps | p50 ms | p99 ms | max ms | over 16.7 ms | over 33 ms | worst second |
|---|---|---|---|---|---|---|---|---|
| tiles-breton | `develop` | 81.0 | 12.2 | 24.5 | 176.4 | 3311 | 21 | 55 fps |
| tiles-breton | port | 86.4 | 11.5 | 21.1 | 142.7 | 4589 | 10 | 59 fps |
| tiles-breton | port, temporal visibility on | 88.2 | 11.0 | 21.7 | 156.5 | 5241 | 14 | 59 fps |

The port's walk has more frames over 16.7 ms (4589 against 3311) with a lower median and p99; one walk of each tree does not
separate them. The other nine samples were not walked under the port: other sessions' benchmarks held the GPU lock for
30 to 40 minutes at a time and the queue did not reach them. The tile worlds are GPU-bound at 4K (6 to 8.5 ms of main-thread
time under a 12 to 14 ms frame in `tiles-breton`), so the port's CPU work does not move their median beyond the 4 to 7 percent
seen here, which is inside the spread of two walks of one tree.

The gallery's stretch (about 550 opaque draws, x 565 to 700, z -2910) by stage, main-thread CPU a frame in milliseconds,
a thread-time wrapper on each stage of `FlatPass` and no sampling, windows of 10 s at 30 to 40 s and 40 to 50 s:

| Tree | Windows | CPU p50 | `shaderRenderOpaque` | `prepareViews` | `renderFrameShadows` | Runs |
|---|---|---|---|---|---|---|
| `develop` `36edbe96` | 30 to 40 s | 9.2, 10.7 | 4.9, 5.8 | 0.77, 0.89 | 1.17, 1.27 | 2 |
| the port, option off | 30 to 40 s | 9.25, 9.35, 9.5, 9.6 | 4.9 to 5.5 | 0.33 to 0.37 | 1.10 to 1.15 | 4 |
| `develop` `36edbe96` | 40 to 50 s | 8.0, 9.7 | 4.2, 5.3 | 0.69, 0.83 | 1.02, 1.13 | 2 |
| the port, option off | 40 to 50 s | 7.3, 7.7, 8.2, 8.5 | 4.2 to 4.7 | 0.29 to 0.36 | 0.90 to 0.93 | 4 |

The runs of one tree differ from one another by as much as the trees do (the machine's other work moves a main-thread time by
10 to 20 percent), so the table gives each run. The walk of the scene, `prepareViews`, halves; the opaque stage, which is
about 10 microseconds a draw from a record, does not move.

Python function calls a frame in the same stretch, counted with `sys.setprofile` on every 60th frame (`develop` against the port,
`46a6e419`), a frame of 547 and 525 opaque draws:

| Tree | Window | Calls a frame | Calls a draw | `shaderRenderOpaque` | `renderFrameShadows` | `prepareViews` | CPU p50 ms |
|---|---|---|---|---|---|---|---|
| `develop` | 30 to 40 s | 50 114 | 91.6 | 15 595 | 4 905 | 231 | 8.84 |
| the port | 30 to 40 s | 31 980 | 58.5 | 11 491 | 2 639 | 118 | 8.80 |
| `develop` | 40 to 50 s | 48 413 | 91.7 | | | | 7.87 |
| the port | 40 to 50 s | 31 180 | 59.4 | | | | 6.82 |

The stage columns are the means over every sampled frame of the run, the 150-draw part of the route included.

### What the numbers showed

- 96 percent of the shapes in the stretch are drawn from records (536 of 557 draws); a frame draws 25 Python calls a shape
  from a record, 32 where the camera has moved. The `draw-cost` branch's per-draw items for `Shape.Render` serve the 4
  percent that are not, and the frames that allow no records (zones, scoped lights, local fog, clip planes, a light grid,
  picking). That path cost 81 calls a shape against the branch's 51.
- One renderable that is no shape defeated the walk's memos for every shape beside it. The viewer's `Grid` is one; so are a
  splat cloud, a volume and a particle emitter. `shapestate.all_shapes`, the walk's entry for a path (`kept`), the opaque order
  from columns, the casters, the scan for glass and the instance grouping each fell back to asking every record, and the
  walk made a new table every frame that lost everything derived from it. A moving frame of 500 shapes cost 11 672 Python
  calls without a grid and 15 985 with one; with an emitter 16 453.
- Temporal visibility leaves half of the stretch's shapes undrawn and the CPU of the frame does not move.

### Audit of the 32 commits

| # | Commit | What it changed | Outcome and evidence |
|---|---|---|---|
| 1 | `efc02bec` | no per-shape light grid, zone or reflection call in a quiet frame | Duplicated for shapes drawn from records: `shapedraw.plan_run` and the opaque loop apply them once for each program. Ported for `Shape.Render` (`FlatPass.shapeStateIdle`): 8 of its 81 calls a shape, 0 now |
| 2 | `256e9787` | an unchanged int or float uniform answered in one call | Ported (`_set_uniform1i`, `_set_uniform1f`): 3 calls to 1 on `Shape.Render`, `test_shape_render_cost.py` |
| 3 | `b36b503e` | pbrmesh helpers imported at module level | Dropped: one `_handle_fromlist` a shape on `Shape.Render` of the 53 calls left, under the 62 budget |
| 4 | `ca1a1f07` | `variant_of` reads the node's memo first | Dropped: 1 call a shape in the sort of the shapes instancing leaves |
| 5 | `f69113c8` | order and shape keys computed once | Ported in part: `opaqueDrawOrder` and `VariantSelection.ordered` key each record once. `FlatPass.appearanceKeys` is obsolete, the walk holds each shape's key (`PLAIN_SORT_KEY`, `BY_VIEW`; `test_plain_shapes_are_keyed_without_asking_the_node_at_any_size`). `drawnAppearance` read without `_standing`: ported |
| 6 | `e863261c` | frame scans ask each appearance or volume once | Obsolete: `walk_effects` answers the scan for glass and scattering from the walk's column (`test_a_scene_of_shapes_that_transmit_nothing_and_a_neutral_node_scans_no_record`), `greatestDepth` reads `RenderSet.unbounded`. `VariantSelection.ordered` keyed once: ported |
| 7 | `b4eb8d7b` | an unskinned mesh does not ask for the joint palette | Ported (`PBRMesh.skin_claim`): `palette_for` 1 call a shape on `Shape.Render`, 0 now |
| 8 | `b06d41a9` | `has_modes` reads the two fields itself | Ported: 2 calls to 0 for each answer |
| 9 | `fc0360b3` | `ExtensionValue` default read once | Dropped: not among the calls of a shape on either path (a record reads a material once into its `Look`) |
| 10 | `2cbfd69d` | gather rows the last walk wrote are not written again | Obsolete: `WalkMemo` keeps each path's entry and rows; a still walk asks no entry and no volume at any size (`test_frame_cost_walk.py`) |
| 11 | `0d27a4b1` | annotation of the record list | Obsolete with 10 |
| 12 | `d87abe09` | `ignoresSolidColor`, `set_fill_style` returns when held | Dropped: a run of one appearance skips the preamble on `Shape.Render` (`repeatsDrawState`) and a record sets neither |
| 13 | `df4c26de` | the vertex array unbound once after the loop | Duplicated: a run of records binds with `bind_own_vertex_array` and unbinds once in `end_planned` |
| 14 | `5487e9c3` | docs: work per shape | Superseded by `docs/renderpasses.rst`, Work per Shape |
| 15 | `27c4dc77` | plan: walk before and after | Superseded by the tables below |
| 16 | `a2dccab6` | slots and units of a draw kept, appearance read once | Dropped: a material change from a record is a block bind; 6 calls on `Shape.Render` for a change of material, not for a shape |
| 17 | `87b663e4` | box corners compared by bytes, last mesh check remembered | Obsolete: the walk reads corners for a path whose entry changed only (`WalkedPath.unchanged`) |
| 18 | `bd177ea9` | modes asked once for each appearance in the three sorts | Ported (`rendermodes.mode_memo`) |
| 19 | `701aad89` | the state of a plain mesh asked of the program once; object id only with a pick map | Ported (`holdsPlainMeshState`, `_writeShapeId` only with a pick map) |
| 20 | `cd1edc7e` | caster walk, projection and upload budget asked less often | Obsolete: casters come from the walk's column (`ShadowMapMixin._castingRecords`), the projection is compared as bytes (`DrawRecords.projection_bytes`), `waitsForObjects` is 1 call |
| 21 | `a43b7eb2` | budget of 55 Python calls a shape | Ported as three budgets, 29 (still camera), 37 (camera moved), 62 (`Shape.Render`), `test_python_calls_per_shape.py` |
| 22 | `0194a702` | docs and plan, second pass | Superseded |
| 23 | `2e8c325d` | plan: gallery walk after the second pass | Superseded |
| 24 | `599e712f` | `passes.occlusion` | Not ported, below |
| 25 | `83fae4db` | revert 24 | Not applicable |
| 26 | `b161d805` | plan: census of the stretch's draws | Kept as the source of the numbers in the section above it |
| 27 | `b8fe935b` | plan wording | Not applicable |
| 28 | `8c506823` | temporal visibility | Ported, off by default, on the render protocol's occlusion queries |
| 29 | `9f8ee2f5` | docs: temporal visibility | Ported (`docs/renderpasses.rst`, `environment.rst`, `overlayui.rst`) |
| 30 | `571338a6` | `scripts/temporal_pop.py` | Ported, rewritten to lint cleanly |
| 31 | `db800a94` | plan: temporal visibility | Superseded |
| 32 | `bdfec50f` | plan: temporal visibility counts | Superseded |

### What was ported

Commits on `port-draw-cost`, each with its tests; calls are Python function calls counted with `sys.setprofile`, which are the
same on every machine.

- `render.targets` gained occlusion queries (`OcclusionQuery`, `occlusion_queries_available`, `create_occlusion_queries`,
  `delete_occlusion_queries`), as the timer queries are: `GL_ANY_SAMPLES_PASSED` on the gl and gles backends through
  `backends/common/targets.py`, the conformance suite's case, and none on WebGPU.
- A neutral renderable (`shapestate.neutral`: no shape, no appearance, no geometry) is read from the walk's columns as a shape
  with no material. A moving frame of 500 shapes, Python calls: `develop` 11 672 without a grid, 15 985 with a grid, 16 453
  with a particle emitter; the port 9 430, 9 467 and 10 196. A shape adds 25 calls to a still frame and 29 to 32 to a moved one,
  whether the scene has a grid or an emitter or not; on `develop` it added 46 (grid) and 50 (emitter) to a still frame and 51
  and 60 to a moved one. On llvmpipe, pinned to one core, the main-thread time of that moving frame (the median of each of
  5 alternating runs, and the minimum of 200 frames in brackets): without a grid `develop` 2.1 to 2.9 ms (2.0), port 2.0 to
  2.4 ms (1.9); with a grid `develop` 2.5 to 3.0 ms (2.5), port 2.1 to 2.6 ms (1.95); with an emitter `develop` 2.9 to
  3.0 ms (2.75 to 2.8) and the port, with the answers made from the nodes carried from frame to frame, 2.4 to 3.4 ms (2.4 to 2.8).
- `rendermodes.has_modes` reads its two fields and `mode_memo` asks once for each appearance; `opaqueDrawOrder` and
  `VariantSelection.ordered` key each record once.
- `Shape.Render` frames: `FlatPass.shapeStateIdle`, an unchanged int or float uniform answered from the cache,
  `PBRShaderProgram.holdsPlainMeshState`, `skin_claim` returning before `palette_for`, `drawnAppearance` and `drawsNothing` without
  `_standing`. A shape adds 53 calls to such a frame where it added 81 (still camera) and 56 where it added 86 (moved camera).
- `tests/unit/scenegraph/test_python_calls_per_shape.py` holds a shape to 29 calls (still), 37 (moved) and 62 (`Shape.Render`), alone, with a
  grid and with an emitter. The branch's budget was 55 for the old `Shape.Render`.
- In a run of the whole suite the `Shape.Render` count was 72 and the moved count with an emitter 38.2, where alone they are 53
  and 32. A test that imports PySide6 makes `shibokensupport` answer each `import` statement with 5 Python calls, and
  `PBRMesh` and `shape_needs` ran four of them for each shape; those imports are now at the top of their modules, the test
  leaves the import machinery's calls out of the count, and counts the statements a shape runs (none). The emitter has a burst and no
  rate, because an emission in one of the two counted frames added its calls to the difference.
- The still-camera numbers are the records' (25 calls a shape); they do not move with this work, which is why the stretch's
  opaque stage does not either.

### Temporal visibility

`ContextDefinition.temporalVisibility` (`OPENGLCONTEXT_TEMPORAL_VISIBILITY`, `temporalVisibilityFrames` 6), off by default, on the
render protocol's occlusion queries: desktop OpenGL and OpenGL ES. A WebGPU frame draws every shape and the setting changes
nothing (`test_the_option_changes_nothing_on_an_api_that_draws_without_the_flat_pass`). A refused query switches the option off
through `LayerGuard`, once, logged with its traceback (`check_failing_layer`). Shapes drawn in an instanced group, shapes with
no answer yet, shapes that are not static and everything within 5 m of the camera are drawn in every frame, as on the branch.

Stage cost, the gallery's stretch, 4K, CPU p50 of the main thread (windows of 10 s at 30 and 40 s; the port at `0736027d`):

| Option | Windows | CPU p50 | `shaderRenderOpaque` | Shapes left out, queried | Runs |
|---|---|---|---|---|---|
| off | 30 to 40 s | 9.25, 9.35, 9.5, 9.6 | 4.9 to 5.5 | 0, 0 | 4 |
| on | 30 to 40 s | 9.25, 8.57 | 4.5, 4.0 | 258 to 261 of 547, 100 to 102 | 2 |
| off | 40 to 50 s | 7.3, 7.7, 8.2, 8.5 | 4.2 to 4.7 | 0, 0 | 4 |
| on | 40 to 50 s | 8.0, 7.8 | 3.7, 3.4 | 230 to 235 of 528, 119 | 2 |

Half of the stretch's shapes are left out and the opaque stage drops by 0.7 to 1.2 ms; the frame's CPU does not move beyond what
two runs of one tree differ by. The ring's cost (one query for each of about 110 draws a frame, a poll, and the plan over the
records) takes what the draws saved.

What it draws differently. `scripts/temporal_pop.py` draws each tick of a walk with the option on, then twice off, at 1920 x
1080 and a fixed clock, and compares the first with the second where the two with the option off agree (`stable`):

| Case | Frames | Differ | Most pixels | Total pixels | Longest run |
|---|---|---|---|---|---|
| Walk to 140 m, k = 6, 60 fps | 2802 | 313 (11.2 %) | 16 465 | 17 575 | 12 |
| Walk to 140 m, k = 3, 60 fps | 2801 | 167 (6.0 %) | 16 466 | 16 878 | 6 |
| Walk to 140 m, k = 6, 30 fps | 1403 | 177 (12.6 %) | 35 817 | 53 742 | 10 |
| The stretch, 200 m, k = 6, 60 fps | 4003 | 323 (8.1 %) | 1 513 059, once | 1 542 499 | 16 |
| Turn 15 degrees a second | 746 | 5 (0.7 %) | 769 | 1 521 | 5 |
| Turn 30 degrees a second | 386 | 1 (0.3 %) | 165 | 165 | 1 |
| Turn 90 and 360 degrees a second | 198 | 0 | 0 | 0 | 0 |

The median frame of every walk differs in no pixel and the 99th percentile frame of the stretch in 6. One frame of the stretch,
at 84 m, differs in 1.51 million pixels where the frames on both sides differ in none: a change between the draws of that tick
(the three frames the branch excluded were the same), not a run of frames. The largest runs are of 12 to 16 frames, each frame
a few pixels, at the places a street opens behind a corner: a shape revealed between two of its turns is missing until the next.
Settled captures of the gallery at three poses in the stretch at 640 x 360 on llvmpipe, with 306 of 547 shapes left out in the
first, differ from the option off in 1, 0 and 0 pixels, where two captures with it off differ in none.

Whole walks of the gallery at 4K, option off against on, one walk each: 190.5 against 190.8 fps, p50 4.8 against 4.9 ms,
p99 10.5 against 10.2 ms, 0 frames over 16.7 ms in both, worst second 98 against 102 fps. The gallery's stretch is CPU-bound,
and the walks do not tell the two apart.

Decision: off. The option changes the picture in 8 to 12 percent of the frames of a walk and by most of the frame at the
turn of a street, which a default cannot do; and it saves no frame time in the gallery, where its saving in the opaque stage
(0.7 to 1.2 ms) is the ring's cost. In `tiles-breton`, whose 4K frame is the GPU's, the walk with the option on has 86.4 against 88.2 fps and p50 11.5
against 11.0 ms, p99 21.1 against 21.7 and the longest frame 142.7 against 156.5 ms: one walk each, inside the spread of two
walks of one tree.

### Occlusion culling by an earlier frame's depth

Not ported. The branch built it (`draw-cost-occlusion`), measured it as a 15 percent cull (76 to 84 of 520 shapes) whose
depth copy, reduction, readback and test cost what the cull saved (stretch 12.6 against 12.5 ms, the rest of the walk 0.5
to 0.8 ms slower), and reverted it in `draw-cost-temporal`. Nothing in `develop` changes that arithmetic: the margin a moving
camera needs is the 8-pixel cell widened by the distance moved, which takes the 384 boxes the census found hidden at no
margin down to 6. Temporal visibility asks each shape's own draw instead and takes the answer a frame late.

### What is left

- The opaque stage of the stretch, 4.2 to 5.5 ms for about 550 draws, is 8 to 10 microseconds a draw from a record. The
  records draw 25 calls a shape and 32 when the camera moves; a shape's draw compares the program's state, binds a block and
  matrices and draws.
- A frame with zones, scoped lights, local fog, clip planes, a baked light grid or picking draws every shape through
  `Shape.Render` at 53 calls a shape, twice the records.
- With `instancing` on, the shapes batching leaves are ordered by program again after the columns have ordered them
  without the programs (`shaderRenderOpaque` passes no selection to the columns when instancing); the second sort is 6 calls a
  shape.
- A particle emitter's volume is a new object each frame, so its entry and the table are made again each frame (the
  answers made from the nodes alone are kept).
- The shadow pass draws its casters through `Shape.Render`: 0.9 to 1.2 ms of the stretch's frame.
- The tile worlds at 4K are GPU-bound, and no change here lowers the GPU's time except leaving shapes undrawn.

## twig-bb cost against the engine before the swappable APIs (2026-11-25)

Radeon 8060S, hidden GLFW window, the twig-bb replay of a scripted match on `oa_dm3` with 3 bots, shadow cascades 3, image-based light
full, seed 1, under the bench lock with the GPU quiet. CPU ms is `time.thread_time` of the main thread between frame ends; each sitting
runs `df786aec` (before), `7f9f9751` (develop) and the fix one after the other, and the table is the median of the sittings with the
range in brackets. Python calls are `cProfile` over frames 300 to 900, divided by 600.

| | before (`df786aec`) | develop (`7f9f9751`) | fix |
|---|---|---|---|
| 1920x1080, CPU ms a frame, 6 sittings | 11.14 (11.11 to 11.33) | 12.30 (12.25 to 12.44) | 11.21 (11.08 to 11.32) |
| 3840x2160, CPU ms a frame, 3 sittings | 11.16 (11.14 to 11.22) | 12.32 (12.32 to 12.40) | 11.25 (11.22 to 11.27) |
| Python calls a frame | 99 974 | 118 764 | 91 645 |
| CPU time against before, each sitting, 1080p | | +9.8 to +10.4 percent | -1.3 to +1.2 percent |
| CPU time against before, each sitting, 4K | | +9.8 to +11.3 percent | 0.0 to +1.2 percent |

The fix ran last in each of those sittings. Three more sittings at 1080p with the fix first and the before engine last give 11.15 (11.10 to 11.25)
for the fix and 11.10 (11.10 to 11.16) for before, +0.0 to +0.8 percent. The hamlet walk of `openglcontext-towns` at 4K, develop and the fix in
alternating sittings, is 11.84, 11.92 and 11.95 ms on develop and 11.99, 11.99 and 12.04 ms with the fix (+0.6 to +1.3 percent). The
glisteel replay at 1080p is 46.69 ms on develop and 46.80 with the fix, the hill-runner demo at 4K 12.71 and 12.72 ms, the Breton walk
12.40 and 12.38 ms (single sittings).

Where the calls came from, by walking `git rev-list --reverse df786aec..1f6fdce7` (the branch) in steps of 40 commits, then the two
merges after it, each a 600-frame profile of the same replay. The branch adds 2 300 calls (99 880 at `df786aec`, 102 189 at `1f6fdce7`,
steps of at most 2 900 between samples); `port-draw-cost` adds 16 600 (102 189 to 118 783 at `7f9f9751`). The sample points:
`df786aec` 99 880, `8fd44cc7` 99 896, `6ed670a7` 99 964, `8a8fe9c0` 100 274, `f3be6008` 98 703, `ec43f37f` 98 440, `93eba084` 101 284,
`a60b4b12` 101 240, `07f64c82` 102 255, `5eb5b30f` 102 282, `1f6fdce7` 102 189, `7f9f9751` 118 783.

The cause of the 16 600 calls. A level has about 550 paths and a view draws about 57 of them. One shape of the map has a texture
transform that is set every frame (a scrolling surface), which clears that shape's state, so `shapestate.generation()` moves every
frame. A walk made at another generation made again everything it holds of its nodes over every path: the order's per-shape looks
(`_looksOf`: 1.35M `has_state`, 0.36M `shape_needs` and 0.41M `getHolder` calls a 600 frames), whether each shape casts, transmits and
scatters, and the check of each path's entry (`unchanged`, `state_of`: 683k calls). That work grew with the shapes in the scene and not
with the shapes drawn.

What changed:

- `shapestate.changed_since(count)` names the shapes whose states moved the generation on from `count`, or answers None where any other
  change did (a bounding volume, the environment, a material edited in place) or the last 4096 changes do not reach back that far.
- The walk asks again only the paths that moved, the paths whose entry is made afresh every frame and the paths of the shapes named.
- A table made after a change that named its shapes starts from what the table before held of its nodes: the answers that follow from
  the nodes' types, and the columns of whether each shape casts, transmits and scatters (`GatheredPaths.column`, which asks again only
  the shapes named).
- `passes/walklooks.py` (`WalkLooks`) holds each path's appearance group, blend or depth state and lit program parts as columns of the
  walk, asked of a path the first time a frame draws it and marked unknown again for the paths of the shapes named. The order of the
  opaque records reads the columns for the records it orders, so it asks the shapes drawn that it has not asked before and not every
  path of the walk.
- `changed_since` scans the record from its newest end, so a frame in which the generation moved by a few changes reads a few entries.

Tests: `tests/unit/tooling/test_frame_cost_culled.py` (calls a frame at 8 drawn shapes among 40 and 160 culled ones, which must not grow; a
change that names its shape, names none, or is past the record; each column held to every input it is made from) and
`tests/unit/character/test_walk_looks.py` (the looks held to every input they are made from; a path asked once until its shape changes).

Not ported to the walk: a shape whose geometry is drawn from an origin of its own (107 shapes of this level) has its entry made again
every frame, 157 paths a frame including the moving ones, because its volume is asked of the geometry each frame.

The synthetic scenes (150 spheres, floor and light, 1280 by 720, offscreen EGL on the GPU, median CPU ms of `OnDraw` over 120 frames,
Python calls a frame) are 4 to 7 times cheaper on `7f9f9751` than on `df786aec`: spheres 3.75 ms and 54 700 calls against 0.53 ms
and 3 000, sun shadow 5.30 and 64 200 against 0.83 and 4 700, bloom 4.14 and 55 700 against 0.84 and 4 400, points, lines and text
6.65 and 60 200 against 0.91 and 4 500, 200 boxes 4.99 and 73 600 against 0.74 and 4 300, every sphere moved each frame 5.24 and
71 600 against 2.97 and 25 900. A crowd of 100 skinned figures with GPU skeletons is 4.53 ms a frame on `df786aec` and 1.96 ms on
`7f9f9751`, and 73.4 against 72.6 ms with processor skeletons.


## Tile arrival on the swappable-API develop (2026-11-25)

Radeon 8060S, hidden GLFW window, 3840 x 2160, shadow cascades 3, image-based light full, seed 1, under the bench lock with the GPU
quiet. Each sitting runs `df786aec` plus `river-probe` and `draw-cost-temporal` (before-towns), `develop` at `ae275e93` and the fix
one after the other; three sittings each. Frame ms is the wall interval between frame ends, which is the main thread's CPU time
(`time.thread_time` between frame ends) to within 0.1 ms in these runs. The cell is the median of the sittings; worst is the median
of each sitting's longest frame with the range below it.

| walk | engine | median | p95 | p99 | worst | over 16.7 ms | over 33 ms |
|---|---|---|---|---|---|---|---|
| breton | before-towns | 12.51 | 16.62 | 18.83 | 80.0 (77.9 to 82.4) | 4.9% | 0.00% |
| | develop | 12.48 | 17.09 | 19.04 | 194.5 (150.5 to 202.1) | 6.7% | 0.00% |
| | fix | 12.49 | 17.22 | 19.16 | 84.2 (82.1 to 84.3) | 7.2% | 0.00% |
| fantasy-city | before-towns | 16.01 | 25.62 | 35.16 | 358.1 (353.7 to 370.9) | 45.8% | 1.20% |
| | develop | 15.43 | 24.65 | 29.64 | 535.6 (493.4 to 570.1) | 42.4% | 0.50% |
| | fix | 15.51 | 24.76 | 29.50 | 398.0 (387.2 to 404.2) | 43.1% | 0.60% |
| fantasy-hamlet | before-towns | 12.42 | 16.84 | 18.49 | 35.4 (33.7 to 41.2) | 5.9% | 0.00% |
| | develop | 12.02 | 16.77 | 18.67 | 61.3 (56.2 to 65.4) | 5.5% | 0.00% |
| | fix | 12.08 | 16.76 | 18.75 | 40.1 (39.5 to 56.9) | 5.4% | 0.00% |
| glisteel ashdown replay | before-towns | 38.48 | 107.39 | 122.18 | 276.5 (276.5 to 278.7) | 100% | 98.6% |
| | develop | 41.05 | 112.77 | 125.86 | 356.1 (315.9 to 760.7) | 100% | 99.5% |
| | fix | 40.98 | 112.50 | 126.94 | 343.2 (303.0 to 510.4) | 100% | 99.5% |

The longest frames of the breton walk fall where tiles arrive, at the same route points on every engine. The longest frame there in
each of the three sittings, ms:

| route point | before-towns | develop | fix |
|---|---|---|---|
| 124 m | 71, 70, 73 | 106, 107, 105 | 72, 73, 68 |
| 156 m | 74, 79, 76 | 114, 111, 123 | 74, 79, 74 |
| 308 m | 78, 80, 82 | 150, 147, 149 | 84, 76, 82 |
| 357 m | 75, 70, 79 | 107, 115, 113 | 77, 84, 80 |
| 468 m | 71, 64, 67 | 104, 202, 194 | 73, 68, 71 |

### Where the arrival frames spent their time

A cProfile of the slow breton frames (`develop`, 795k Python calls in a 248 ms profiled frame; before-towns 486k in 165 ms):

- `shapestate.watch` made 342 calls, each walking the nodes a shape reaches: 3,062 `getFields` calls and 3,062 `dispatcher.connect`
  calls, nine nodes for each shape, of which the appearance, its material and its textures are the same nodes for every shape of the tile.
  A connection a shape made to a shared node is removed from that node's list of receivers with `list.remove` when the shape goes, which
  is a scan of every other shape's connection: 123,000 `remove` calls in one frame of a 500-shape tile.
- A texture's first upload set its `components` field with a signal, which cleared the state of every shape that held the texture,
  and the next frame made all of them again (a second frame of 100 to 125 ms for 500 shapes, with textures not yet uploaded).
- Each shape's state asked the alpha mode of its appearance five times to see whether an image had arrived, and made the same answers
  about its appearance as every other shape that holds it.
- The first frame made each transform's matrices (15 connections a transform) and each shape's volume (6 connections) and needs of the
  lit program (4 connections), all on the render thread.

### What changed

- `NodeWatch` (`shapestate.node_watch`): one connection to every signal of a node, however many holders depend on it. A holder depends on
  a node and the nodes below it (`watch`), or on one signal of it (`watch_signal`, and `depend(node, field)` of a holder made by
  `shapestate.holder`). A tile of shapes makes two connections for each shape (the shape, its geometry) and one for each node the
  shapes share.
- `Look` (`shapestate.look_of`): the sort key, view sorting, transmission, scattering and alpha probe of an appearance, made once
  for the shapes that hold it. The alpha probe asks the base texture `hasAlpha()`.
- A state made for a shape that had none does not move `generation()`.
- `ImageTexture.compile` stores the channel count without a signal.
- `passes.priming.prime(root)` makes the state, needs, volume and matrices of a subtree on the loader thread; the tile loader calls it
  after parsing each tile.

### Deterministic measure

One frame that draws 500 new shapes of 24 shared appearances (a quad each, in a transform each), 640 x 360 on llvmpipe, thread CPU of
the first frame after the shapes are added, the appearances and their textures already drawn by an earlier tile. Four tiles each:

| engine | first frame, ms | second frame, ms |
|---|---|---|
| before-towns | 74 to 82 | 11 |
| develop | 131 to 137 | 8 |
| fix without `prime` | 98 to 103 | 7 |
| fix, `prime` on the loader thread | 54 to 55 | 7 |

`prime` takes 41 ms of the loader thread's CPU for the 500 shapes. With the appearances not yet drawn (a world's first tile) `develop`
spends 164 to 167 ms in the first frame and 100 to 125 ms in the second; the fix 137 to 145 ms and 29 to 33 ms without `prime`.

The cases are in `tests/unit/passes/test_shape_state.py` (connections and field scans for each shape added to a tile, each look made
once, field-level dependence, replaced nodes, cycles, a chain of 3,000 nodes), `tests/unit/passes/test_priming.py` (a walk of a primed tile
makes no state, no volume and no matrix) and `tests/unit/world/test_tile_arrival_gl.py` (each state and look made once across the frames that
upload a tile's textures).

### What is left

- The breton arrival frames are 68 to 84 ms, the before-towns 64 to 82. A cProfile of one (419k calls in a 151 ms profiled frame,
  `develop` 795k in 248 ms) is 42 percent `plan_run`, the draw records and the GL objects of the 179 new meshes (`PBRMesh._gpu`
  alone is 30 percent: 179 vertex arrays and 1,078 `glBufferData` calls, which `backgroundUploads` moves to the upload thread), and 21
  percent the shadow depth pass over the new shapes.
- The share of frames over 16.7 ms on breton is 7.2 percent on the fix and 6.7 percent on `develop` against 4.9 percent on before-towns.
  The arrival frames are not where it is made: the 8 longest frames are 0.03 percent of the walk's frames, and the excess is about 600
  more frames over 16.7 ms in 300 to 400 separate clusters along the route. In the stretches where it appears the frames alternate between
  about 12 and 17 ms. The GPU time of the colour pass in such a stretch is 9.7 ms against a frame of 14.3 ms, so the main thread is the
  limit; `shapestate.generation()` does not move in them; no Python collection runs in them; every stage of the frame (gather, shadows,
  view, opaque pass) is 1.2 to 1.8 times slower in the long frames, with the same number of calls and casters; `UniformBuffer.update` writing
  new storage instead of a sub-range left the share at 6.9 percent. The cause has not been found. The same walk on `df786aec` has 9
  percent.
- Glisteel's longest frames are 303 to 510 ms against 277 ms on before-towns, and its median 41.0 ms against 38.5; a replay at 3840 x 2160
  is limited by the main thread at that rate, and the frames have not been profiled.
- A loader thread running `prime` shares the interpreter with the render thread while it runs. The frames it overlaps take its share of
  the interpreter's time instead of one long frame.

## The hero town's lamp-lit lanes, on GL and Vulkan (2026-12-18)

The hero town of `openglcontext-towns` (997 lights, 81 particle emitters for flames, zones, tiles streamed through `oglc-view`)
ran at 5 to 7 fps on GL and 15 to 20 fps on Vulkan on `vk-spike`. The numbers are from offscreen runs at 3840 x 2160 with the
`slice-view` settings (Vulkan, render scale 0.5, temporal upscaling, volumetric fog, weather, bloom, ray occlusion, SSR) on the
Radeon 8060S, GL through EGL, under the bench lock, medians over 10 to 20 s after a 30 s settle.

The machine's state moves the numbers. Another job (a local language model) held the GPU at 97 percent busy and the CPU cores for
the first measurements; every stage of a frame, GL and Vulkan, took about twice as long then, and the main thread's CPU time was
inflated with it (the process CPU equals the frame time in both states). The tables are from a run with that job finished: GPU busy
0 at the start of each run, the engine's unit suite running on 5 of 32 cores. The before and after of each camera were run in the
same state, one after the other.

### Causes

- Shadow maps redrawn every frame. A `ParticleEmitter`'s `boundingVolume` follows its living particles and is a new object each
  frame. The shadow pass's caster signature is made from the caster volumes, so with 81 emitters in the caster pool the signature
  changed every frame, and every cube face of both point lights, the directional cascades and the grouping cache were rebuilt
  although `RenderTransparent` draws nothing in a shadow pass. `ParticleEmitter.castShadow` is False.
- Shape records refused by zones. `shapedraw.frame_allows` returned False for every frame whose pass had zones, so every shape of the
  scene took `Shape.Render` (about 87 us a draw against 26 us from a record). The pass applies the zones that reach each shape before
  its draw from a record, as it does before `Shape.Render`.
- Per-emitter work in the Vulkan particle drawer, 114 emitters a frame: the view's frustum planes (`np.stack`, `np.linalg.norm`), the
  light records' `pack`, the clip matrix, the normal matrix and the look's rows were made again for each emitter. The frame makes
  the planes, lights, clip matrix and camera matrices once (`NodeFrame.shared`), the drawer keeps its block's bytes while its look
  stays, and a sphere is measured when the emitter is stepped. `ParticleEmitter.worldSphere` takes lengths without
  `np.linalg.norm`.
- Every emitter stepped at every GL draw. The Vulkan drawer steps an emitter whose sphere has a radius under 150 pixels every third
  frame; the GL emitter had no such rule. `StepThrottle` and `screen_radius` in `scenegraph/particles.py` are the rule and the measure,
  and both APIs use them. The lane's emitters have a median radius of 45 pixels, and 42 percent of their draws step.
- `ParticleEmitter.boundingVolume` (114 calls a frame) works on six scalars instead of NumPy arrays, and `ramp_colors` answers one
  shared empty ramp.

### Numbers

Median frame time in ms, GL (`OnDraw`) and Vulkan (frame interval), `vk-spike` 99e272c4 against `vk-spike-perf`:

| camera | GL before | GL after | Vulkan before | Vulkan after |
| --- | --- | --- | --- | --- |
| lane | 95.9 | 44.9 | 31.4 | 23.8 |
| ring | 82.0 | 32.1 | 26.8 | 22.5 |
| fields | 11.8 | 9.1 | 9.3 | 9.2 |
| wood (forest edge) | 4.9 | 5.0 | 7.8 | 7.8 |
| hearth (inside the tavern) | 94.3 | 31.2 | 26.7 | 23.3 |

GL stages, ms, before and after:

| camera | shadows | opaque | transparent | gather |
| --- | --- | --- | --- | --- |
| lane | 42.5 to 4.7 | 23.1 to 12.9 | 14.5 to 14.6 | 5.0 to 4.6 |
| ring | 43.7 to 4.3 | 15.7 to 7.8 | 9.0 to 6.8 | 4.5 to 4.2 |
| hearth | 56.7 to 4.1 | 18.9 to 10.4 | 6.1 to 5.2 | 3.9 to 3.5 |

In the loaded state of the first measurements the lane was 166 to 201 ms on GL and 59 to 62 ms on Vulkan before, 96 ms and 40 ms
after. Settled captures at 1920 x 1080 after 240 frames (a fixed frame count, so the jitter phase of temporal upscaling is the same)
are byte-identical between `vk-spike` and `vk-spike-perf` at the lane and the hearth, GL and Vulkan, and byte-identical with the
step rule set to throttle every emitter: the flames contribute nothing to those four pictures.

The tests that hold the changes are `tests/unit/passes/test_per_frame_gather.py` (an emitter is not a shadow caster),
`tests/unit/scenegraph/test_shape_draw.py` (a frame with a zone draws from records, and as it draws without them),
`tests/unit/backends/webgpu/test_webgpu_particles.py` (the planes and lights are made once for many systems, a distant system is measured when it is
stepped), `tests/unit/scenegraph/test_particles.py` (the throttle, the radius on screen, the emitter's box) and
`tests/unit/x3d/test_x3d_particles_gl.py` (a distant emitter steps every third draw and a near one every draw).

### What is left

- Neither API reaches 60 fps at the lane or the ring on this machine. Vulkan is 23.8 ms of main-thread time at the lane. In a cProfile
  of the loaded state the 114 emitters a frame were a third of it (each a `ParticleDrawer.draws`: stepping about a third of them, the
  sphere, the block, one instanced draw each). A pass that gathers the emitters of one look into one instanced draw would take the per-emitter record
  and ring writes out.
- GL at the lane is 44.9 ms: 14.6 ms the 81 emitters, 12.9 ms opaque for 551 draws, 4.7 ms shadows, 4.6 ms gather, and the lights
  (`shading_lights()` runs over 997 lights three times a frame).
- The lane's Vulkan frame has a 48 ms maximum in 425 frames in one run and no frame over twice the median in the others; no dip to
  15 fps appeared with the GPU idle.

## Emitters gathered by look, and the walk of a streamed town (2026-12-18, second pass)

The target for the hero town is 60 fps on both APIs at the lane, the ring street and the hearth at 4K with the `slice-view` settings,
with room left for animated characters, simulation and combat. This pass takes the particle emitters, the Vulkan main-thread frame and
the frames that stutter while a camera walks through streaming tiles. It builds on the section above (`vk-spike-perf` 42a60fb6).

### What changed

- Emitters of one look are one swarm (`scenegraph/particleswarm.py`). Four or more emitters drawn in a frame that share their look
  (`ParticleEmitter.swarmKey`: the fields that shape a particle, a world-space emitter with no `source`, `physics` or `colorRamp`)
  are replaced in that frame's draw by a `Swarm`, a node holding the particles of all of them in one `ParticlePool`. Each member emits
  from where it stands (`ParticlePool.emit_many`, rows of one array: counts, positions, cone directions), the swarm is stepped and
  uploaded once, and it is drawn in one instanced draw. On GL the swarm replaces its members in
  `FlatPass.shaderRenderTransparent` (a record at the mean depth of the members); on WebGPU and Vulkan `WebGPUPass.node_draws` asks
  `swarms_of(pass).gather_nodes`. A swarm's step rule is the emitters' (`StepThrottle`), measured by its nearest member, and
  the first step of each drawer is staggered so far systems do not all step on one frame. The roster of a swarm (members, their
  matrices, rates and owed particles) is kept while no member's fields or path matrix change, so a still frame costs one
  comparison per member.
- The lane has 114 emitters in 8 swarms of 38, 15, 10, 10, 8, 8, 8 and 7 members and about 10 emitters left single or in pairs, so
  18 drawers where there were 114. The settled picture at 1920 x 1080 after 240 frames is byte-identical before and after at the
  lane and the hearth, GL and Vulkan.
- A node that chooses its rendered children (a `LOD`, a `Switch`) has the children it chose walked as a part of their own
  (`webgpuscene._selection`, `_renewed`). A town is one streamed tile of 2,249 shapes with 378 `LOD` nodes: any one changing level
  re-walked the whole tile (7.3 ms, 257 times in 30 s of walking). It now walks the level it changed to. Parts are merged sixteen at
  a time (`webgpuscene.BUNCH`) and `_chosen` slices the kept answers of the candidates no field announces, so a change remakes the
  lists of its own bunch. `SceneWalk.walked` on the frames that had a level change: 8.0 ms, now 2.0 ms.

### Numbers

Median frame time in ms, a pair of runs back to back on the 8060S offscreen (EGL for GL, `OPENGLCONTEXT_BACKEND=offscreen` for
Vulkan), 4K, `slice-view` settings. `vk-spike` 99e272c4 against `vk-spike-perf` eb9c2841. Other agents were running on the machine
(load 1.8 to 6, `gpu_busy_percent` 48 to 81 at the start of the runs after the first), so the figures carry that noise; the pairs
were taken one after the other for each camera.

| camera | GL before | GL after | Vulkan before | Vulkan after |
| --- | --- | --- | --- | --- |
| lane | 73.5 | 34.8 | 27.3 | 18.2 |
| ring | 96.5 | 20.3 | 19.0 | 16.6 |
| fields | 8.0 | 5.8 | 11.3 | 11.8 |
| wood (forest edge) | 5.2 | 4.1 | 7.6 | 7.6 |
| hearth (inside the tavern) | 71.1 | 21.9 | 18.8 | 17.6 |

Gap to 16.6 ms (60 fps), after: Vulkan lane +1.6, ring 0.0, hearth +1.0; GL lane +18.2, ring +3.7, hearth +5.3. The Vulkan
p95 is 22.7 ms at the lane and 20.4 ms at the hearth, and no frame is over twice the median standing at a camera. GL's remainder is
in the opaque pass (12.0 ms at the lane for 551 draws), the lights (`setupViewLighting` and `setupShaderLights`, 6.2 ms at the lane)
and the gather (4.3 ms); those are the GL pass's own and are not changed here. The swarms took the lane's transparent stage on GL
from 12.6 to 5.1 ms.

Vulkan at the lane, ms of main-thread time per stage on a standing camera, after the swarms: `draw_frame` 18.0, `prepare` 11.3,
`node_draws` 4.2 to 4.6 (18 drawers, 3.9 to 4.2 of it in `ParticleDrawer.draws`, of which stepping 2.0 to 2.3 and the swarms'
`advance` 1.1 to 1.4), `shape_draws` 1.6 to 1.9, `upload_rays` 1.1 to 1.5, the scene walk 0.85, `level_walk` 0.76, `plan_shadows`
0.66, `collapse` 0.63; encode and submit about 5.5 together. No item is above a quarter of the frame.

### The walk

Standing at a camera there is no stutter. Walking the route `0.2,4.2,153` to `0,4.2,10` at 3 m/s (`--walk-route`), the
median is 15.1 to 15.8 ms and about 9 percent of frames (one in eight, 33 to 48 ms) are slow. Per-stage means of the slow frames against the
fast ones before the walk change: `level_walk` 8.1 against 0.5, `plan_shadows` 9.4 against 1.5, `upload_rays` 4.6 against 1.3,
`shape_draws` 3.8 against 1.8. The scene walk part is fixed (`level_walk` 1.9 on the slow frames). The rest happens on the frames whose set of shadow casters differs
from the last frame's (about 200 of 1,940 asked, by one to six casters, as shapes are made and enter the static store every `HOLD_EVERY`
(8) frames), and each consumer of the set of shapes remakes what it holds over all of them: the shadow casters (`caster_records` over
the 695 casters that are not in the store, then `steady_columns` and `caster_arrays`), the ray block and the shape draws. `OPENGLCONTEXT_LEVEL_INTERVAL=3` (choosing levels every third frame)
left the number of slow frames unchanged (127, 138 at 3, 152 at 4), so level changes are not what triggers them, and the option was not kept.

The startup loads (the first 12 s) are separate: `VulkanDevice.__init__`, `picture_texture`, `rayjoin` and `acceleration._create`
stall for 100 to 976 ms each.

### Tests

- `tests/unit/scenegraph/test_particle_swarm.py`, `TestEmittersOfOneLook` in `tests/unit/x3d/test_x3d_particles_gl.py` and in
  `tests/unit/backends/webgpu/test_webgpu_particles.py`, and `TestEmissionFromManyPlaces` in `tests/unit/scenegraph/test_particles.py`: which emitters gather, what the swarm emits, adopts and
  steps, that a member that moves, is edited or leaves is followed, that a swarm is drawn once for its members, and the throttle.
- `TestALevelChangingWalksOnlyTheLevel` in `tests/unit/backends/webgpu/test_webgpu_scene_walk.py`: a building changing level in a tile of forty visits the
  new level's nodes and no other (counted by `ChildrenTypedField.byType`), the walk after any sequence of level changes is the walk
  made afresh, bunches of 2, 3 and 16.

- `tests/unit/test_webgpu_ambient_occlusion_frame.py` draws its frames settled (`settled_image`): the first frame of a context holds
  the shapes made so far, so a single drawn frame was a picture of how far the pass had got.

The unit suite on eb9c2841 plus that change: 29,757 passed in the parallel pass, 25 in the serial pass (8 skipped under llvmpipe, which the
timing tests do not accept). The five failures and two errors of the parallel pass were the host's Wayland compositor going away during the run
(the socket refuses connections; two workers died with it) and the worktree's script subprocess importing the main checkout's engine
for `water_demo`; the tests that need a desktop GL context pass under Xvfb with llvmpipe, and `water_demo` with `PYTHONPATH` set to the worktree.

### What is left

- Vulkan at the lane is 18.2 ms and at the hearth 17.6. A further 2 ms comes from the per-item cost of loose shapes (`shape_draws`
  evaluates the 218 loose draws each frame; `upload_rays` and `plan_shadows` re-read them), from the 18 particle drawers and the swarms'
  per-step NumPy calls (about 0.15 ms a swarm), or from stepping and sorting on the GPU.
- The hold frame: making the shadow casters, the ray block and the shape draws incremental over the set of shapes would remove the
  slow frame of the walk (+15 ms every eighth frame). The caster records of the shapes outside the store are the largest part (40 percent).
- GL at the lane needs 18 ms more: opaque, lights, gather and shadows, the GL pass's own.

## A population of animated people in the lamp-lit street, on GL and Vulkan (2026-12-18)

Branch `vk-spike-perf-crowd` from `vk-spike-perf` a9475066. The measure is `tests/helpers/_crowd_street_harness.py`: 120 m of street, 60
point lamps (two cast shadows), a moon with three cascades, the hero town's slice settings with the quality ladder off, 3840 x 2160 drawn from
half that, offscreen on a Radeon 8060S (GL through EGL, Vulkan offscreen), figures from the roster's twelve builds (10,000 triangles, 53
joints, 5 skinned meshes each), 60 percent walking, the pose rate of `AnimationLOD`. Each build also has a 1,000-triangle level past 12 m.
The GPU was shared with other agents (busy 0 to 50 percent before runs, load 1 to 8); each figure is the best of the runs made, `after`
of up to four and `before` of two.

### Where a figure's cost was

- GL, per figure 0.31 to 0.33 ms of the main thread and 0.05 to 0.09 ms of GPU. The shadow stage was 75 to 80 percent of it. Each cube
  face and each cascade took the casters that reach it, and grouped them again: `build_instance_groups`, then `instance_joint_bases`
  (`skin_claim` per member) and the world matrices per view. 14 views a frame, 177,000 `skin_claim` calls in 40 frames at 200 figures.
- GL, a fixed cost with the first figures. 0 to 50 figures took the frame from 5.3 to 30.6 ms: a walking figure changes the caster set
  every frame, so the cube maps of both shadow lamps and the street's casters in them were drawn again every frame.
- Vulkan, per figure 0.09 to 0.11 ms of the main thread and 0.05 to 0.06 ms of GPU, flat over `LevelChoice.choose`,
  `_Structure.current`, `pose_stored`, `place_moved`, the shadow planning and the field events of moved walkers. A figure had one
  `LOD` node per skinned part, 5.5 on average, and each of them was asked for its level, its path and its children.
- The GPU is not the limit on either API at these counts. At 1,000 figures the GPU time of the frame is 55 to 60 ms with 10,000-triangle meshes
  and 7 to 10 ms with the 1,000-triangle level at 12 m (the machine was busy at the first figure and idle at the second, so the two are not
  one measurement of the same hardware). The 10,000-triangle mesh costs about 2 ms of GPU at 200 figures.

### What changed

- `character.levels`: the coarse level pairs parts by node name (a level may leave a part out, as the 1,000-triangle build drops the
  hair mesh and paints the scalp), and the parts standing where the first part stands share one `LOD` node.
- Shadow views cut their instance groups from the grouping of the frame's casters (`InstanceGroup.subset`, `group_world`), take the
  joint bases of the frame's group once a frame (`_jointBases`), and the grouping of the frame's casters is kept while the shapes are
  the same (`GroupMemo`).
- A point light with a radius draws only the casters not wholly past it into its cube, fits the depth range to them, and keeps the cube
  while those casters and their poses are as they were (`_ReachState`).

### Numbers

Frame time in ms, 3840 x 2160 from half that, 1,000-triangle levels past 12 m. GL is the sustained frame (the CPU of `OnDraw` plus the
wait), Vulkan the sustained frame interval.

| figures | GL before | GL after | Vulkan before | Vulkan after |
| --- | --- | --- | --- | --- |
| 0 | 5.3 | 5.1 | 4.6 | 4.5 |
| 50 | 30.6 | 20.0 | 7.7 | 6.9 |
| 100 | 44.0 | 23.5 | 14.6 | 8.2 |
| 200 | 59.7 | 35.3 | 16.9 | 12.4 |
| 300 | | 49.3 | | 17.4 |
| 400 | 116.0 | 67.0 | 38.3 | 23.4 |
| 1000 | 241.1 | 149.0 | 80.4 | 64.9 |

GL stages at 200 figures, ms, before and after: shadows 34.5 to 17.8, opaque 11.9 to 9.6, gather 1.8 to 1.4. At 1,000 figures: shadows 171.2
to 85.9, opaque 33.9 to 36.5, gather 6.6 to 6.0. Vulkan main thread at 1,000 figures: 72.9 to 57.8 ms of draw and 6.4 to 5.8 of update; the GPU
time of the frame is 7.2 to 7.3.

A settled capture of 40 figures through llvmpipe, with the cube reuse and the subset grouping on and off, differs by 0.05 to 0.3 percent of the
pixels, which is what two runs of one build differ by (the edges of walking figures).

### Where the budget lands

- Vulkan holds 16.6 ms to about 280 figures here: 4.5 ms for the street, about 0.045 ms of the main thread for each figure after the
  first hundred. The GPU is 5.5 ms there.
- GL holds 16.6 ms to about 35 figures: 5.1 ms for the street, about 15 ms for the first figures (the shadow maps drawn again every frame),
  then 0.13 ms a figure. At 1,000 figures GL is 149 ms and 58 percent of it is the shadow stage.

### What is left

- GL shadows draw a build's meshes as one instanced draw each into every view: 12 builds x 5 skinned parts x 2 levels is up to 120
  draws a view, and 14 views a frame. A figure's parts are separate meshes with their own materials, so the draws do not merge. A multi-draw
  into the shadow views, or the parts of a figure in one mesh with a material per vertex range, would take the per-draw overhead out.
- Directional cascades and spot lights fit and key their maps on the whole caster set; the point-light rule (casters inside the radius)
  applies to them with a spot's cone and a cascade's volume.
- GL's per-figure 0.13 ms is Python in the shadow and lit passes; the Rust recording that Vulkan uses for its draws has no GL counterpart.
- Vulkan's main thread is flat over per-figure Python (level choice, pose, placement, shadow planning); the next step is native recording
  of the stored figures' rows.

## 2026-12-18: the stored figures as columns, and boxes in the native core

Branch `vk-spike-perf2-native`, from `vk-spike-perf2` at 44f6b761.  Every figure's pose count and GPU-computed flag are rows of two
arrays (`scenegraph/skinstate.py`, `SKIN_STATE`), the store lists its stored figures with their slots (`StaticStore.figures()`), and the
questions the pass asked of each mesh in turn are one index into those arrays.

- `pose_stored` finds the figures to pose by comparing the pose counts of all of them with the counts last posed from; a profile at 400
  figures had 396,000 `skin_version` reads and 132,000 `skin_is_computed` reads in 60 frames, and has none.
- `begin_frame` reads the posed entries from the figure table plus the moving set instead of iterating a `WeakSet`.
- `shadow_casters` keys on the bytes of the world and count columns, `figure_casters` places the boxes from the store's world column and
  refreshes only the figures whose count changed, and `stored_caster_arrays` keeps the posed figures' columns by the identity of the posed list.
- `native/render_core/src/boxes.rs`: `world_corners` (a box's eight corners through a world matrix, in the multiply and add order of the
  NumPy einsum, so the results are equal bit for bit) and `boxes_inside` (every box against every shadow frustum).
  `tests/unit/test_render_core_boxes.py` compares both with the NumPy code on random, shared-box, empty and non-finite inputs.

Measured with `tests/helpers/_crowd_street_harness.py vulkan N 60 size=3840x2160 slice=1`, offscreen, under `flock /tmp/gpu.lock`, the base
and the branch alternating, two runs each, the median of the two, in milliseconds on the Radeon 8060S.  The machine was quiet (load 1.1
to 1.7 at 200 and 400 figures; `gpu_busy_percent` read 0 to 4 there and up to 32 at the smaller counts, read just after the previous run
ended):

| Figures | frame, base | frame, branch | draw CPU, base | draw CPU, branch | GPU, base | GPU, branch |
|---|---|---|---|---|---|---|
| 0 | 4.53 | 4.49 | 3.85 | 3.93 | 4.03 | 4.07 |
| 50 | 7.61 | 6.39 | 6.05 | 5.07 | 4.87 | 4.96 |
| 100 | 9.11 | 7.33 | 7.21 | 5.48 | 5.78 | 5.59 |
| 200 | 12.89 | 9.59 | 10.05 | 7.08 | 7.28 | 6.93 |
| 400 | 21.98 | 13.89 | 17.57 | 10.23 | 9.48 | 9.38 |

The draw CPU time per figure past the first 50 falls from about 0.033 ms to 0.015 ms.  A 30-figure capture of the base differs from a
second capture of the base in 1.3 percent of pixels (walking figures are not deterministic at their edges), and from the branch's in the same
amount.

### What per-figure Python remains

- `place_moved`: each walking figure's `Path.transformMatrix` (about 270 matrix products a frame at 400 figures; the scenegraph's own cost).
- The population's `translation` and `rotation` field sets, which fan out through pydispatcher (about 4 ms of the 6.6 ms update at 400 figures).
- `plan_motion` for the figures that moved, `webgpucrowd._flat`, and the Python part of `CasterColumns.seen`.

## 2026-12-18: arrival frames, the staging buffers and the fixed floor

Branch `vk-spike-perf2`.  Four items: the walking stutter, the Vulkan start-up stalls, native recording, and the floor of a frame with
little in view.  Native recording is the section above.

### Walking stutter

On a walk through the town, about one frame in eight runs 52 to 60 ms against 12 to 15 ms for the others.  The slow frames are the ones
(`HOLD_EVERY`) that take the shapes made since the last such frame into the static store.  Profiled slow minus fast, in milliseconds:

| Stage | Excess | Of which |
|---|---|---|
| `plan_shadows` | 7.5 to 11 | `caster_records` 2.8 to 3.5, `caster_arrays` 1.7, `shadow_casting` 1.8, `shadow_layer_draws` 1.7 |
| `upload_rays` | 7 to 8 | `_block_of` 1.7, `_set` 1 to 2.4 (BLAS builds), `_gather` 0.6 to 1.8, `_placements_of` 1 |
| `shape_draws` | 8 | `build_static` 5.4: about 1.4 ms per new shape (`map_textures`, `picture_texture`, mipmaps) |
| `walked`, `node_draws`, `level_walk` | 8.5 | the shape walk, asked again over every shape once the tree has new members |
| garbage collection | 2.4 to 5 | young collections inside the stages above |

Counts of per-shape calls in a hold frame at 40 and 160 shapes (`groups_of` 96 and 336, `caster_records` 88 and 328, `_write_records` 96 and
336) show each consumer working over every shape the scene holds.

`webgpushadow.CasterRows` keeps each caster's world points and box while its world matrix and volume are the same objects, so a hold frame
works out the rows of the shapes that arrived and not of every caster.  `tests/unit/backends/webgpu/test_webgpu_caster_rows.py` counts `CasterRows.made` for a
scene of 16 and of 64 stored and loose shapes with four arrivals: the same number of rows in both.  On the town walk, paired and
alternating, `plan_shadows` in slow frames fell from 12.1 and 13.2 ms to 10.5 and 10.7.  The totals of the walk did not separate from
the noise of a machine at load 11 to 15 (median frame 23.2 and 22.0 ms on the base, 22.4 and 22.4 on the branch; p95 51.8 and 42.9 on the base,
47.8 and 43.6 on the branch).

Still O(shapes) in a hold frame: `caster_records` (validation of every caster), `steady_columns` and `shadow_casting`, the ray scene's
`_gather`, `_block_of`, `_placements_of` and `_write_records`, and the shape walk.  Each rebuilds from every shape when the store's token
moves.  Making them incremental needs the token to say which shapes were appended, so that a consumer extends what it holds: the stored
arrays by the prefix they extend, the ray block by an unjoined tail of placements consolidated at intervals, `CasterColumns` as a set per
batch of arrivals, and the walk by the subtrees that changed.  Staggering the consumers over the frames after a hold spreads the same work
over three slower frames and does not reduce it.

### Start-up stalls

A stall trace of the first 12 seconds (`OPENGLCONTEXT_STALL_MS=60`, `OPENGLCONTEXT_STALL_TRACE`) put most of the time in the staging
buffers `picture_texture` takes from `Timeline.stage`: each new 4 MB buffer was zero-filled by `VulkanBuffer.__init__`.  Staging
buffers are created with `clear=False`, since a copy writes what it reads (`tests/unit/backends/vulkan/test_vulkan_device.py`).  The rest is the 64 MB
memory blocks, `create_texture`, and the creation of one bottom-level structure per mesh (five buffers, about 0.9 ms) in
`acceleration._create`; the first static of a scene costs about 78 ms on a cold device.  `tests/unit/backends/webgpu/test_webgpu_shadow_reuse.py` counts
frames from the end of loading (`Frames.load`), since a first shape over the 50 ms loading slice leaves the next to the following frame.

### The floor

The crowd street with no figures is GPU bound (frame 4.5, GPU 4.1, draw CPU 4.0 ms at 3840x2160 from half).  With one option off at a
time, `tests/helpers/_crowd_street_harness.py` `without=` (GPU ms): none 4.12, fog 4.10, weather 4.19, bloom 3.63, ray occlusion 3.60, SSR 2.90.
SSR, bloom and ray occlusion cost 1.25, 0.5 and 0.5 ms; fog and weather cost nothing measurable there.  All five off leave 2.21 ms; temporal
upscaling off at the same render scale costs 4.5 ms more.  The wood camera is CPU bound with a flat profile (`prepare` 2.8, screen-space
encode 1.9 of which the reflection apply is 1.3, the HUD's `drawTrees` about 1, fog 0.7, 48 `render_pass` calls about 1.2 ms in a 10 ms
profiled frame).  Nothing was cut.

### Numbers

Offscreen at 3840x2160 on the Radeon 8060S, under `flock /tmp/gpu.lock`, the base (`vk-spike` 44f6b761) and the branch alternating, two
runs each, median of the two.  The machine was shared: load 10 to 17, `gpu_busy_percent` 0 to 87 before a run, so the town figures are
about 40 to 60 percent above those of an idle machine and are comparable with each other.

| Camera | Vulkan frame, base | Vulkan frame, branch | GL OnDraw, base | GL OnDraw, branch |
|---|---|---|---|---|
| lane | 20.7 | 20.7 | 35.4 | 33.4 |
| ring | 23.2 | 23.5 | 27.9 | 27.5 |
| fields | 10.2 | 9.9 | 12.0 | 9.2 |
| wood | 8.9 | 8.8 | 5.3 | 5.3 |
| hearth | 24.7 | 24.7 | 27.5 | 27.5 |

The crowd street (Vulkan, `size=3840x2160 slice=1`, 60 frames), frame and draw CPU in milliseconds:

| Figures | frame, base | frame, branch | draw CPU, base | draw CPU, branch |
|---|---|---|---|---|
| 0 | 5.1 | 5.2 | 4.6 | 4.4 |
| 50 | 11.2 | 11.3 | 9.5 | 9.1 |
| 100 | 17.3 | 12.5 | 14.8 | 10.1 |
| 200 | 23.0 | 14.2 | 19.9 | 11.0 |
| 400 | 34.8 | 21.6 | 29.9 | 17.0 |

GPU time is the same on both (4.6 to 4.8 at 0 figures, 9.9 to 12.5 at 400).  The crowd rows are the fork's columns, which the camera table does
not exercise: the town has no stored figures.

### What is left

- Arrival frames in the town stay at 40 to 50 ms until the consumers above take appended shapes.
- The town at lane, ring and hearth is 21 to 25 ms on Vulkan and 28 to 35 ms on GL on this machine; 60 fps needs the frame under 16.7 ms with
  headroom.  The steady frame is CPU bound in the walk and the draw recording.
- The crowd at 400 figures is 21.6 ms against a GPU time of 10 to 12.

## GL lights and shadows: rows, not rebuilds (2026-12-18)

The GL frame of the hero town at 3840 x 2160 from half that, on the quiet RTX machine under EGL (`gpu_busy_percent` 0 to 37 at the start of each
run, load average 1.1 to 3.7). Medians of the stage timers over a settled run, ms, two runs each, `vk-spike` 44f6b761 against this branch.

### What changed

- `LightTable` keeps the scene's lights as arrays from frame to frame (`passes/lighttable.py`). A frame with no light change compares no path;
  a changed value field re-reads that row; a structural change makes the set again and reuses the rows whose matrix is the same object.
- `LightRows` (`passes/lightchoice.py`) holds the listed lights as arrays and the packed records. A light that changed is a row rewritten and
  uploaded as a run of neighbouring rows, not a list rebuilt.
- Past `maximumLights` the lights are chosen by strength over squared distance to the camera, and the choice is made again when the camera
  moves a quarter of the distance to the nearest light left out.
- The shadow caster pool is cut from the walk's casts column and the casting lights are memoised per set. A flicker of intensity or colour
  draws no shadow face again.
- `MotionHistory` finds rows by one dict lookup per key. `_eye_radius` reads plain floats.

### Numbers

| stage | lane before | lane after | ring before | ring after | hearth before | hearth after |
| --- | --- | --- | --- | --- | --- | --- |
| OnDraw | 25.7 | 23.5 | 22.9 | 18.7 | 25.1 | 21.9 |
| renderFrameShadows | 3.5 | 1.4 | 4.1 | 1.6 | 4.5 | 2.4 |
| shaderRenderOpaque | 8.8 | 9.5 | 6.0 | 6.1 | 8.5 | 8.5 |
| shaderRenderTransparent | 3.8 | 3.8 | 2.3 | 2.3 | 2.7 | 2.6 |
| gatherPaths | 3.2 | 3.5 | 3.5 | 3.4 | 2.9 | 3.0 |
| prepareViews | 4.6 | 5.1 | 4.9 | 4.9 | 4.5 | 4.6 |
| setupViewLighting | 2.6 | 0.8 | 2.5 | 0.8 | 1.8 | 0.8 |
| setupShaderLights | 2.3 | 0.5 | 2.2 | 0.5 | 1.5 | 0.5 |
| GPU frame | 14.0 | 13.9 | 11.9 | 12.2 | 11.0 | 11.2 |

CPU per frame falls 2.2, 4.2 and 3.2 ms. The GPU frame does not change. Fields and wood have no light list to speak of and were not measured.

Per-frame light cost with no GL (`min` of 30 frames, three listing requests a frame), microseconds:

| case | before | after |
| --- | --- | --- |
| still, 1000 lights | 1942 | 2 |
| still, 4000 lights | 8360 | 2 |
| 100 lights flickering of 1000 | 4389 | 1342 |
| 100 lights flickering of 4000 | 12067 | 1327 |
| 10 lights flickering of 1000 | | 143 |

A flicker costs about 13 us a light (6.6 us of it reading the light's values) and does not depend on the number of lights in the scene. At the
lane, 100 flickering lamps took OnDraw from 36.3 to 23.7 ms against 22.0 with none.

### Light measurements

- Authored ranges equal the radii: lane 3 m at the minimum, 5 m at the median and 90th percentile, 22 m at the maximum. The engine's falloff
  reach at 1/255 is 9.7 to 83 m, median 19. The authored range is always the smaller, so deriving an effective radius from intensity would
  shrink nothing in this town.
- Lights within the frustum plus their radius: lane 914 of 997, ring 601 of 831, hearth 232 of 521.
- Lights reaching a surface point, exact against the cell list the shader walks (2.5 m cells, 4096 cells at most): lane median 10 and 31,
  ring 4 and 28, hearth 12 and 21. Capping the list to 8 lights leaves the GPU opaque time unchanged, so the cell list is not what limits
  the GPU frame here.

### Correctness

Settled llvmpipe captures of the lane and the hearth differ between two runs of the same build by 0.26 to 1.5 percent of the pixels (flames,
streaming) and between this branch and `vk-spike` by 0.8 to 1.4 percent. Mean brightness is equal. The comparison cannot be exact because
the capture is not repeatable; the tests that pin the light rows, the listing, the caster pool and the shadow reuse are in
`tests/unit/passes/test_light_table.py`, `test_light_listing.py`, `test_light_choice.py` and `test_shadow_caching.py`.

### What is left

- The gap to 16.6 ms is 7 ms at the lane, 2 at the ring and 5 at the hearth. The GPU frame is 14 ms at the lane.
- 114 emitters are re-walked every frame because their entries are volatile, and each builds a new bounding box node, so `GatheredPaths` is
  rebuilt every frame. That is most of the 3 ms of gather. A cheap `boundingVolume` on the emitter, or a walk that keeps the table's
  identity when only volatile entries changed, removes it.
- Opaque draws about 10 us each in `plan_run` and `draw_planned`. A multi-draw or indirect path for static geometry would need a native GL
  recording; the mesh pool measured slower and was dropped.
- Shadow cascades and spot lights still key their maps on the whole caster set.
- Light merging with distance-based detail is not built; lights are no longer the dominant cost.

## GL shadow volumes and per-view draws, 2026-12-18

Branch `vk-spike-perf-gl-shadow`, from `vk-spike-perf-gl` 6e2a44a3. Two changes to the shadow pass and the measurements that say what each moved.

### Spot lights and cascades key their maps on the casters in their volume

A spot map and each cascade layer were kept while the whole caster set stood still, so one moving caster anywhere drew the spot and every cascade
again. They are now drawn from `_castersWithin(pool, view, proj, reach)`, the casters whose boxes reach the cone (within the light's radius) or the
cascade's fitted volume, and kept by what those casters were: their world matrices, volumes and poses (`_ReachState`, the key the point-light
cubes use). The spot's near and far planes are fitted to the casters inside the cone, so a cone that holds none is a cleared layer with no depth
draw. A cascade's near plane is extended only by casters over its footprint, so a caster outside every footprint changes no view or projection.

Depth draws for one frame in which one caster moves (`tests/unit/passes/test_shadow_caching.py`):

| caster | spot, before | spot, after | cascades, before | cascades, after |
| --- | --- | --- | --- | --- |
| outside the cone, outside the near cascade | 1 | 0 | 3 | the cascades that reach it |
| inside the cone and the near cascade | 1 | 1 | 3 | 3 |
| pose changes outside the cone | 1 | 0 | 3 | the cascades that reach it |

The test classes are `TestSpotMapOfCastersInItsCone` and `TestCascadeLayersFollowTheirCasters`.

### Depth-pass state is set once for a run of groups

`_renderDepthGroups` sets the depth program's matrices, instancing and wave uniforms once for the batches of a map and skinning where one batch is
skinned and the next is not; the draws leave instancing and skinning off for the singles that follow. Uniform calls per frame at 1000 figures
(13 depth passes, 372 batch draws):

| call | per frame, before | per frame, after |
| --- | --- | --- |
| `set_matrices` | 525 | 160 |
| `set_instancing` | 878 | 148 |
| `set_skinning` | 897 | 174 |

`_JointClaims` claims every figure of the frame's casters in the palette once and writes their poses in one call. A figure with no pose to draw
leaves unskinned only the batches it is a member of: the claim of a group that holds one used to return before the figures ahead of it were
written, so a view of posed figures cut from a crowd that held an unposed one was drawn in the rest pose. `TestJointBasesAreClaimedOncePerFrame`
and `TestDepthGroupsSetTheProgramOnce` hold both.

### What it moved

Crowd street on GL (`tests/helpers/_crowd_street_harness.py`, 3840x2160 drawn from half that, the slice settings), Radeon 8060S, offscreen EGL.
Other agents' work held the machine's load average between 2.3 and 17 during the runs and `gpu_busy_percent` between 3 and 40 before each run, so a
run's wall time varies by up to 30 percent with when it ran. The table is the least of four interleaved runs of each tree (base, item 2 alone, item 2
and the state change) and the median in brackets; frame and shadow stage in ms.

| figures | frame, base | frame, item 2 | frame, item 2 and state | shadows, base | shadows, item 2 | shadows, item 2 and state |
| --- | --- | --- | --- | --- | --- | --- |
| 100 | 35.7 (39.2) | 34.4 (42.7) | 33.5 (40.9) | 17.0 (19.3) | 16.7 (20.6) | 15.3 (19.8) |
| 200 | 50.5 (63.1) | 48.5 (66.2) | 48.4 (63.0) | 26.4 (33.9) | 25.8 (36.5) | 24.9 (33.8) |
| 1000 | 161.3 (193.0) | 167.8 (211.7) | 165.6 (193.5) | 99.6 (121.8) | 107.5 (139.4) | 105.7 (125.3) |

An earlier set of two interleaved rounds each, at 0, 50, 100, 200, 400 and 1000 figures and a quieter machine, read base 5.3, 24.1, 31.1, 49.5, 75.5,
157.8 ms and item 2 5.3, 21.7, 31.2, 46.1, 70.3, 157.3 ms. The two sets agree that the street does not move: in the street every
figure walks through every volume, so each of the 13 depth passes a frame has a mover in it and is drawn again, with or without the volume keys.
The keys are for a world of still scenery with a few movers, and the town (lane 1.3 to 1.4 ms of shadow stage, ring 1.6, hearth 2.5, the same on base and
on this branch) has little left to save in the stage.

### Where the shadow stage's time is at 1000 figures

cProfile of the street at 1000 figures (profiled ms a frame; the profile and the load inflate it by about a third). The shadow stage is 152 of the frame's 235:

| part | ms a frame |
| --- | --- |
| batch draws into the 13 views (372 a frame) | 42 |
| `_castersWithin`: the cull of the pool by a view's volume | 27 |
| `_refreshCasterData`: the pool's boxes and corners, once a frame | 26 |
| `_subsetGrouping`: a view's batches cut from the frame's | 13 |
| `_ReachState`: the key of a view's casters | 12 |
| `_visibleCasters` | 9 |
| `_cascadeCasters` | 8 |

The GPU side of the stage is small: 15 ms of GPU time for the whole frame at 1000 figures. The stage is Python bookkeeping per caster per view, not
draw calls: a batch draw is about 118 profiled microseconds, 20 of them the instanced draw with its packing and upload, 28 the world matrices of a
cut group and the rest the joint bases.

### What is left

- The colour pass (`pbrpass.py`) claims the same figures' palette ranges again through `instance_joint_bases`, 11k `skin_claim` calls a frame at 1000
  figures. `_JointClaims` held on the frame, used by both passes, makes one claim of it.
- The per-view selection (`_castersWithin`, `_subsetGrouping`, `_ReachState`, about 52 of the 152 ms) loops over records in Python. A cull that
  returns pool indices and a group index and row array for the pool would cut a view's batches with a sort and a `subset`, and a key made of the
  indices and the pool's version would replace `_ReachState`'s walk over each record.
- A batch draw uploads its instance buffer once for each view because the members differ by view. One per-frame buffer of every batch's world
  matrices, with the light's view as a uniform and a base instance for each batch's slice, uploads once a frame; it is a change to `draw_instanced_mesh`
  and the instance mesh in `instancing.py`.

## 2026-12-18: the gather of a scene with burning emitters

The GL gather stage (`FlatPass.gatherPaths`) cost about 3 ms at lane, ring and hearth.  The town's 114 flame emitters (swarms now) answered
a new `AABoundingBox` from `boundingVolume` on every ask, so the walk held none of their entries (`kept` is false while the node's cached
volume is not the volume it answered) and made a new `GatheredPaths` each frame, which dropped everything derived from the last one.

`ParticleEmitter.boundingVolume` answers the node's cached volume, made with a quarter of its own size added on each side
(`VOLUME_SLACK`), as the same object while the reach and the living particles stay inside it.  `_fit_volume` runs where the pool changes
(`simulate`, `burst_at`, `restart`, `Swarm.advance`, the swarm's roster) and drops the volume where the pool has left it or fills under a
quarter of it (`VOLUME_SHRINK`), so the walk, which no longer asks a kept entry, is asked again for exactly the frames that need it.
`tests/unit/tooling/test_frame_cost_particles.py` holds that a walk of burning emitters is the walk it made and asks no entry again.

Measured with `stage.py` (the GL stage timings of the slice at 3840x2160 offscreen on EGL, under `flock /tmp/gpu.lock`), `vk-spike`
458e826f against the branch, alternating, two runs each, the mean of the two, in milliseconds.  Load was 2 to 5 and `gpu_busy_percent` 3
to 54 before each run:

| Camera | gatherPaths, base | gatherPaths, branch | OnDraw, base | OnDraw, branch |
|---|---|---|---|---|
| lane | 3.33 | 0.29 | 22.2 | 18.2 |
| ring | 3.17 | 0.29 | 16.8 | 12.8 |
| fields | 0.96 | 0.04 | 5.9 | 5.3 |
| wood | 0.03 | 0.03 | 4.5 | 4.7 |
| hearth | 2.81 | 0.21 | 21.0 | 15.1 |

Hearth's two branch runs read 12.8 and 17.4 ms of OnDraw; the others agree within 1 ms.

## 2026-12-18: shared shapes in the store, and lamp facts kept

Branch `vk-spike-perf3`, from `vk-spike` 9276d8d9.  The Vulkan town cameras were CPU bound at 21 to 25 ms (`OnDraw` median 20 to 25 ms).

### What the frame was doing

A cProfile of 60 lane frames (profiled time runs about 1.55 times wall time) put 32.9 ms profiled in a frame, 20 of them in `_prepare_part`.  The
store excluded every Shape node used at more than one path (`_shared_shapes`): 86 shapes at 496 of the lane's 1082 pairs.  Those went through the
generic per-frame path as 218 loose `mesh_draw`s, each walked, keyed and recorded in Python every frame.

### Changes

- `StaticStore` holds a shape at several paths as an entry for each path (`hold(shape, ..., at=path)`, `find(shape, at)`).  The entry holds its
  path weakly and is let go when the path is collected; a shape that comes to a second path, or is left at one, is held again by the walk.
  Loose draws at the lane fell from 218 to 9 and stored entries rose from 438 to 647; draws recorded fell from 98 to 72.
  `tests/unit/backends/webgpu/test_webgpu_store_shared.py`.
- `LampTable.epoch` and `placed_version` count the times the lamp rows were made again and a lamp's place changed.  The casting mask, the
  scoped lights, the light bound to each slot, the casting lights with the size of their maps and the lamps' share of the shadow inputs are
  kept while those counts and `lights_generation()` are, where each was worked out over all 997 lamps every frame.
  `tests/unit/backends/webgpu/test_webgpu_lamp_facts.py` counts the calls of `casting_mask` and `scoped_lights` over still and moving-camera frames and
  holds that a light whose `shadows` or `global` is set, and one under a transform that moves, are asked again.

### Measured

`vktime.py` at 3840x2160 on the 8060S offscreen under `flock /tmp/gpu.lock`, `vk-spike` against the branch, alternating, two runs each, frame
median in milliseconds.  Load was 10 to 13 and `gpu_busy_percent` 3 to 88 before the runs, which means other processes used the GPU during most
of them.  Fields and wood agree between base and branch within the spread of the runs.

| Camera | Base | Branch | Branch CPU ms | Draws, base to branch |
|---|---|---|---|---|
| lane | 20.8, 20.2 | 15.7, 16.0 (second run on the `shared` rung) | 15.8, 16.2 | 98 to 72 |
| ring | 23.0, 22.2 | 14.1, 14.3 | 14.3, 14.6 | 109 to 61 |
| fields | 10.1, 10.0 | 9.7, 10.1 | 8.9, 8.7 | 29 |
| wood | 8.9, 8.7 | 8.7, 8.9 | 5.7, 5.7 | 10 |
| hearth | 24.0, 24.6 | 14.3, 15.0 | 14.6, 15.1 | 116 to 54 |

The crowd street (`_crowd_street_harness.py`, 60 lamps, 3840x2160, frame ms, two runs each):

| Figures | Base | Branch |
|---|---|---|
| 0 | 5.6, 5.3 | 5.3, 5.4 |
| 50 | 12.3, 11.5 | 9.2, 10.2 |
| 100 | 12.6, 13.3 | 12.2, 13.3 |
| 200 | 15.3, 16.9 | 16.3, 16.6 |
| 400 | 23.2, 24.6 | 23.0, 21.7 |

The street holds 113 shapes, so what the store change removes is not in it; 100 to 400 figures agree within the spread, and the cost a figure
adds (about 0.04 ms of CPU each) is the crowd's.  Walking the route (`vkwalk2.py`, lane, 36 s after 8 s of settling) took a median of 23.2 and
22.3 ms a frame on the base and 18.0 and 16.9 on the branch; the 95th percentile stayed at 43 to 48 ms on both.

### Frames where shapes arrive

Walking, 11 to 14 percent of frames take 1.4 times the median or more, and these frames were 12 ms of CPU in `upload_rays` against 0.13 ms in
the others, 7 to 10 ms in `plan_shadows` and 5 to 6 ms each in `shape_draws` and `node_draws`.  A profile of the slow `upload_rays` calls
(126 of 1513, 21 ms profiled each) puts 0.65 s of 2.68 s in `_gather`, 1.0 s in `_block_of` (0.43 in `_placements_at`, 0.44 in the joins) and 0.4 s in the scene's
`_place`.  Each is a pass over every fixed placement when the token of the fixed set moves, where the set changed by the shapes that arrived or
left.  This is not done: the ray block, the joins and `RayBlock` take a list of all placements, and making them incremental changes the device's
`RayBlock`, which `rayjoin.groups_of` and the scene's `set` also depend on.

### What is left

- The lane, ring and hearth are 14 to 16 ms against 10 to 12 wanted.  The profile of a lane frame is now 21.6 ms profiled, of which particles
  4.2 (18 emitters asked for their radius, 9 stepped), `webgpuscene.current` 1.5 (378 LOD nodes asked for their rendered children), the level
  choice 1.3 (378 paths' matrices), light rows 0.75, zones 0.7, local sources 0.7 and reflection apply 0.65.
- Incremental ray block and joins for arrivals, as above.
- Startup stalls and the Vulkan floor (SSR 1.25 ms, bloom 0.5, ray occlusion 0.5 of GPU time on an empty street) are as the 2026-12-18 pass 2
  section left them.

## 2026-12-18: the opaque pass drawn in runs

The opaque pass draws one planned shape at a time: `set_up_draw`, three matrix writes, a vertex array bind and a draw, about 10 microseconds
of Python for each of the 450 to 550 draws of lane and hearth.  Static meshes in a pool share one vertex array, so neighbours the lit program is
set up alike for can be one `glMultiDrawElementsBaseVertex` call if the vertex shader finds each draw's own matrices by `gl_DrawIDARB`.

`OpenGLContext/passes/drawruns.py` forms the runs and holds the records.  A run is two or more neighbouring rows of the frame's order with the
same `DrawState`, texture binds, program variant, pool, `solid` flag, winding, material page and zone key (`zoneKey` in `zonepass.py`).  The
modelview, the modelview of the frame before and the material index of every draw of the frame are packed once into a texel buffer on unit 42,
nine RGBA32F texels a draw; `pbr.vert` reads them by draw id and derives the normal matrix and the local eye as the instanced path does.
`ShapeDrawMixin.draw_run` draws a run and `_flat._shaderRenderOpaque` takes the rows of a run in one step.  The option is `drawRuns`
(`OPENGLCONTEXT_DRAW_RUNS`, on by default) and acts where `meshPool` is on; `materialPool` lets a run span materials.  The tests are
`tests/unit/passes/test_draw_runs.py` (forming runs and records, no GL) and `tests/unit/passes/test_draw_runs_gl.py` (runs formed, the frame equal to the frame
drawn one draw at a time to within one level, a mirrored placement, a zone's edge).

### Numbers

Real GPU (Radeon 8060S), 3840x2160 offscreen EGL with the town's `SLICE_SETTINGS`, `stage6.py` under `flock /tmp/gpu.lock`.  Base is `vk-spike`
9276d8d9 with the pools off (their default); branch is this tree with `OPENGLCONTEXT_MESH_POOL=1 OPENGLCONTEXT_MATERIAL_POOL=1`.  Alternating,
two runs each, mean of the two, milliseconds; load 1.8 to 5.6; `gpu_busy_percent` read 3 to 52 before each run, the higher ones being the previous
run's own tail.

| Camera | draws, base | draws, branch | OnDraw, base | OnDraw, branch | opaque, base | opaque, branch | GPU frame, base | GPU frame, branch |
|---|---|---|---|---|---|---|---|---|
| lane | 486 | 168 | 17.45 | 15.65 | 8.44 | 7.21 | 14.15 | 14.33 |
| ring | 340 | 128 | 11.70 | 12.40 | 4.63 | 4.99 | 12.28 | 12.46 |
| hearth | 362 | 157 | 17.35 | 17.35 | 8.22 | 8.11 | 11.42 | 11.27 |
| fields | 85 | 61 | 5.45 | 5.50 | 1.88 | 2.10 | 9.55 | 9.55 |
| wood | 41 | 38 | 4.75 | 4.70 | 1.43 | 1.59 | 8.78 | 8.74 |

The lane gains 1.8 ms of OnDraw.  Ring and hearth do not move although their draws fall by more than half, and ring, fields and wood read
0.05 to 0.7 ms higher with the pools on.  The two runs of each hearth pair differ by 2 ms, which is more than any gain here.  Draws are not what
the time is spent on: a run costs about what a single draw costs, because `set_up_draw`, the texture binds and the program state are paid for each
distinct set of them, and the lane holds 116 distinct texture sets in 446 draws.

### Where the opaque pass's time is now

cProfile of 10 frames, with the profiler's inflation (about 2.5x), in milliseconds a frame:

| Part | lane | hearth |
|---|---|---|
| instanced groups (`_drawInstanceGroup`) | 3.9 (18 groups) | 5.5 (26 groups) |
| `plan_run` | 3.1 | 2.6 |
| `draw_run` (runs) | 2.9 (68) | 2.2 (54) |
| `draw_planned` (single draws) | 1.9 (68) | 2.3 (56) |
| `variantdraw.ordered` | 2.0 | 1.6 |
| `formDrawRuns` | 1.2 | 1.0 |

Within an instanced group `configure_appearance` is 64 microseconds and `_instanceMotionBase` 40 microseconds, profiled.

### What is left

- A group of draws costs what a draw costs, so fewer groups is the lever: texture sets that differ would have to be one draw, which is
  `GL_ARB_bindless_texture` handles or a texture array indexed from the record.  radeonsi lists `GL_ARB_bindless_texture`,
  `GL_ARB_shader_draw_parameters` and `GL_ARB_multi_draw_indirect`.
- `plan_run` rebuilds each row's `Planned` every frame the order changes; the row is a function of the shape's state generation, its level and
  the variant, and a memo on them removes about 1 ms.
- Instanced groups pay 100 microseconds of setup a group, mostly `configure_appearance` and `_instanceMotionBase`; groups with the same
  program state can share the setup.
- The town's settings turn `meshPool` and `materialPool` on for runs to act; the defaults stay off.

## 2026-12-18: pass 4, frames where shapes arrive and a walk that does not ask its LOD nodes

Branch `vk-spike-perf4` from `vk-spike` 9bcb2bcb.  Timed on the Radeon 8060S offscreen under `flock /tmp/gpu.lock`, two alternating rounds of base
(`vk-spike`) and branch, 3840x2160 with the town's `SLICE_SETTINGS`.  Other users shared the machine: `gpu_busy_percent` was 3 to 85 and the load
average 2 to 15 across the runs, so differences under about 1 ms are inside the spread.

### What landed

- `webgpuscene.current`: a kept walk asked 378 LOD nodes what they render on every frame (1.5 ms profiled).  A `Switch` and an `LOD` announce a
  change of choice (`SWITCH_CHANGE_SIGNAL`), so the walk counts the announcements and asks those nodes only after one was counted; any other node that chooses its
  children is asked each frame.
- Fixed ray placements in parts.  `Fixed.in_parts` takes one part per held entry of the static store, keyed by the entry and its `serial`; the
  frame gathers the parts it does not hold, drops the ones that went, and builds the block with `RayBlock.extended(added, removed)`.  The Vulkan scene
  places only the difference when it holds the block's parent.  Arrivals are joined among themselves (`rayjoin`), and a placement that leaves a join leaves
  the rest of it traced one by one (`RayJoins.release`).  The median `upload_rays` of a frame where shapes arrive fell from 11.1 ms to 0.9 ms
  (hero-town lane walk, 103 and 142 arrival frames).
- `FrameZones.hidden_at` keeps the nodes zones hide while the zones and the camera point are the same.

### Paired numbers

Frame ms, median, base round 1 and 2, then branch round 1 and 2 (GPU ms of the same runs after the slash).  Every row is on the full rung.

| Camera | Base | Branch |
|---|---|---|
| lane | 17.9, 15.4 (GPU 11.8, 13.0) | 17.9, 15.2 (GPU 11.8, 14.3) |
| ring | 15.8, 14.0 (10.5, 11.5) | 14.8, 13.9 (10.5, 12.8) |
| fields | 12.1, 9.5 (8.6, 8.7) | 11.5, 9.8 (8.6, 9.7) |
| wood | 7.7, 7.9 (7.5, 7.7) | 7.7, 8.9 (7.7, 8.8) |
| hearth | 16.7, 14.0 (11.0, 11.8) | 16.5, 13.7 (11.0, 12.9) |

The steady cameras did not move: the two changes act on frames where shapes arrive and on walks that ask LOD nodes, and the camera frames hold still.  The two
rounds differ by 2 to 3 ms in both builds, with `gpu_busy_percent` between 3 and 85 at their starts.

Walking the route (`vkwalk2.py`, lane, 36 s after 8 s of settling), base then branch, two rounds each:

| | Base | Branch |
|---|---|---|
| frame median | 16.8, 18.0 ms | 16.1, 16.1 ms |
| CPU of a frame under 1.4 times the median (`total`) | 14.4, 15.3 ms | 11.8, 11.8 ms |
| `node_draws` of those frames | 3.2, 3.5 ms | 2.1, 2.2 ms |
| `upload_rays` of the slower frames | 7.9, 10.3 ms | 3.7, 3.9 ms |
| `plan_shadows` of the slower frames | 10.6, 10.7 ms | 8.7, 8.8 ms |
| frames drawn in the 36 s | 1821, 1695 | 2148, 2190 |

The crowd street at 200 figures (frame ms; load 3 to 15 over the runs): base 11.9, 11.6, 11.8, 10.0, 14.4; branch 12.3, 15.8, 9.3, 17.0, 10.8.  The spread is wider
than any difference, and neither change touches the street, which holds 113 shapes and no LOD nodes.  At 0, 50, 100 and 400 figures the first round gave 4.5, 6.4, 8.6 and 15.2 on the base and 4.5, 6.0, 6.8 and 16.9 on the branch, and the second round's load
was 9 on the branch's runs.

### What the profile and the GPU stages say

- The lane is not CPU-bound alone.  With the ladder's target raised to 100 ms (so that the rung stays full), a frame of the lane is 14.2 ms of GPU
  (lit pass 4.6, screen-space 3.4, fog 1.8, depth pre-pass 1.35, bloom 0.8, the rest shadows, rays and TAA), against 14 to 15 ms of CPU.  Switching an
  option off at the lane takes this much from the GPU frame: ray occlusion 1.6 ms, volumetric fog 1.3, SSR 1.0, bloom 0.9, weather 0.6.
- The quality ladder's target is 15 ms (`quality_ladder.target_milliseconds`).  A GPU time that falls below it is spent back as higher rungs, so a frame time
  of 10 to 12 ms needs both a lower target and the CPU and GPU costs under it.
- Particles are 4.9 ms of the 18.8 ms profiled of a lane frame (about a quarter of the CPU).  Sixteen systems are drawn: ten single emitters
  with 3 to 21 live particles, stepped every third frame, and eight swarms, five of which have a member near enough to step every frame (one of them
  holds 4277 particles).  A step is about 30 numpy calls on arrays of a few hundred rows, so its cost is the calls: 0.27 ms profiled each, 9 of them a frame.  A
  native step that also returns the extent would remove about a third of that.
- Level choice is 0.7 ms profiled, with `lod_levels` already native; what is left is the 378 matrices read for the choice.

### What is left

- Particles: a native step and extent, or a step rate chosen from the pixels a swarm covers (its near members are the ones that force every frame).
- The floor: ray occlusion, fog, SSR and bloom as above, and an engine setting for the ladder's target so that a game says what frame time it wants.
- Zones `place` (66 matrices and keys a frame), local sources and the light rows, each under 0.5 ms real.
- Startup stalls (64 MB blocks, textures, BLAS creation) were not looked at in this pass.

## 2026-12-19: shadow depth runs, held plans, and the shadow stage at large caster counts

Branch `vk-spike-perf-gl2`, from vk-spike c8f7c964.  The slice is the hero town at 3840 by 2160 with the town's `SLICE_SETTINGS` on a
Radeon 8060S, offscreen through EGL, under `flock /tmp/gpu.lock`.  Before and after are paired, alternating runs of the same worktree
state: base is c8f7c964 with the pools off, branch is this branch with `meshPool` and `materialPool` on.  `gpu_busy_percent` read before
each run was 3 to 53 (the higher values are the tail of the previous run draining) and the load average was 1.2 to 4.4, except the
first pair of hearth runs (load 11) which was repeated.

### What changed

- Shadow depth runs (`passes/depthruns.py`).  The depth pass of a shadow map draws the casters that are in a mesh pool with one
  `glMultiDrawElementsBaseVertex` call a pool, and the depth program reads each caster's light-space modelview from the draw records by
  `gl_DrawIDARB`.  `DrawRecordBuffer.append` takes the records of several calls in a frame.  Casters that are skinned, waving, in no pool,
  or in a pass with clip planes, view copies or a stereo pair are drawn as before.  A moving camera draws every caster in view for each
  cascade it renders, which is where a walking player's frame spent 4 to 6 ms in shadows.
- `plan_run` holds each draw's plan (`ShapeDraw.plan`) while the state generation, the level, the material pooling, the program and the
  placement are the same.  A steady frame makes no `DrawState`.
- `_castersInReach` is held per light while the casters and their poses stand.  The boxes of a caster list are placed in world space once
  and kept for eight lists; a light's far boxes are found once.  The two lights of the hearth cost 0.8 ms a frame to decide that their cube
  maps were still good, and cost nothing now.
- The colour pass and every shadow view claim a skinned mesh's palette range once a frame (`jointClaims`).  Each claimed twice before.

### Numbers

Still camera, OnDraw median in ms (shadows, opaque pass in brackets), base then branch:

| Camera | draws | OnDraw | shadows | opaque | GPU frame |
|---|---|---|---|---|---|
| lane | 486, 177 | 14.7, 13.65 | 0.63, 0.63 | 6.95, 5.90 | 14.0, 13.95 |
| ring | 340, 129 | 10.2, 9.55 | 0.60, 0.61 | 3.94, 3.35 | 12.3, 12.5 |
| hearth | 362, 158 | 17.3, 15.15 | 1.57, 0.75 | 8.26, 7.2 | 11.3, 11.3 |
| fields | 85, 61 | 5.1, 5.25 | 0.26, 0.27 | 1.75, 1.87 | 9.4, 9.5 |
| wood | 41, 36 | 4.45, 4.6 | 0.11, 0.11 | 1.40, 1.52 | 8.9, 8.9 |

Moving camera (`MOVE=0.02`, one step a frame, reversing every 40 frames), measured with the depth runs alone:

| Camera | OnDraw base, branch | shadows base, branch |
|---|---|---|
| lane | 19.15, 16.8 | 4.25, 2.11 |
| ring | 13.1, 12.0 | 2.9, 1.85 |
| hearth | 19.45, 17.05 | 5.6, 3.4 |

Crowd street on GL (`tests/helpers/_crowd_street_harness.py`, slice on, 3840 by 2160), frame ms, least of two interleaved runs; the two
runs of 1000 figures differ by 10 to 19 ms:

| figures | base | branch, pools off | branch, pools on |
|---|---|---|---|
| 100 | 22.6 | 21.0 | 21.2 |
| 200 | 35.1 | 32.8 | 33.0 |
| 1000 | 140.2 | 135.6 | 120.6 |

cProfile at 1000 figures, profiled ms a frame (the profiler inflates by about 2x): OnDraw 200.8 to 177.2, shadows 131.2 to 122.7, opaque pass
43.9 to 28.6 (`instance_joint_bases` 17.7 to 3.2, `skin_claim` 10989 calls to 5501), `_castersWithin` 26.0 to 17.2, `_renderPoint` 36.7 to 27.3.

### The pools by default

With the pools on, the opaque pass is faster at lane, ring and hearth, still and moving, and the shadow pass is faster wherever the scene has static
pooled casters.  Fields (85 shapes) and wood (41) read 0.15 ms slower: the run machinery has a fixed cost a frame and these scenes have no runs
worth forming.  Both are 5 ms frames.  The pools stay off by default; an application with a scene of several hundred shapes turns them on.

### Texture sets

Merging texture sets into one draw would take `GL_ARB_bindless_texture` handles or a texture array indexed from the record.  The lane has 130
distinct bind sets among its runs and 56 if the binds are ignored, so the ceiling is 1 to 1.8 ms of CPU.  The engine sets `GL_TEXTURE_LOD_BIAS`
as a texture parameter for the temporal upscaler (`render/lodbias.py`) and a bindless handle freezes its texture's parameters, so a change of
bias would rebuild every handle (or the handles would be made from sampler objects), and the handles need residency, a table the shared `pbr.frag`
indexes, an ES fallback and tests.  Not started.

### The hearth's run to run difference

On a machine with a load of 2 to 3 the hearth's medians are 15.6, 16.1 and 15.7 ms in three runs, with a standard deviation of 1.3 ms inside a
run.  The collector runs twice (generation 0, 0.8 ms in all) in a 12 second window, nothing is uploaded, and the opaque pass carries the spread
(standard deviation 0.77 ms, correlation 0.84 with the frame).  The 16 to 18.5 ms seen earlier coincides with a load of 8 to 20 from other
processes: the same state read 23.7 and 22.9 ms at a load of 19 to 21.  What is left is 8 per cent of the Python work of one pass and has no
single cause in the engine.

### What is left

- The remaining CPU at lane, ring and hearth is the instanced groups (18 to 26 groups, about 50 microseconds each real), the transparent pass
  (2.5 to 3.5 ms, mostly 16 emitters each drawn and advanced alone), `variantdraw.ordered` with `formDrawRuns` (about 1 ms) and the texture sets above.
  Drawing instanced groups through the records, and the emitters from one buffer, are the two changes of that size.
- The crowd street's shadow stage at 1000 figures is 122 profiled ms: 13 views each placing and uploading the instances of about 29 groups, the caster
  poses and signatures (23 ms), `_ReachState` (11 ms) and `_depthGrouping` (13.5 ms).  A depth program that reads the instances' world matrices
  from one buffer made once a frame, with the light's view as a uniform, would remove the per-view matrix product and upload.

## 2026-12-19: pass three, the opaque pass's order and runs, group motion and additive swarms

Branch `vk-spike-perf-gl2`, from vk-spike c75c0f97.  The slice is the hero town at 3840 by 2160 with the town's `SLICE_SETTINGS` on a Radeon 8060S,
offscreen through EGL, under `flock /tmp/gpu.lock`.  Before and after are paired, alternating runs, both with `meshPool` and `materialPool` on:
base is c75c0f97, branch is this branch.  `gpu_busy_percent` read before each run was 3 to 58 (other users of the card; the GPU frame is unchanged by
the work below and reads the same in both) and the load average was 2.4 to 6.2.

### What changed

- The order the opaque pass draws in is kept with the grouping (`GroupMemo.arranged`, `FlatPass._arranged`).  The blend and depth mode sort of the
  shapes batching leaves, the order of the instanced groups by lit program and the order of the singles by program were made again every frame, 322
  shapes asking `variant_of` and the mode memo each time (`variantdraw.ordered` 1.3 ms profiled).  They are kept while `GroupMemo.matches` holds and the
  variants are the same, and the variants the order was made under are put in use again from what it recorded (`selection.note`).
- A plan holds the key that says which neighbours it can be drawn with in one call (`Planned.run`, `drawruns.make_run_key`), and `formDrawRuns`
  keeps the runs while the sequence of keys with the zones that reach each shape is the frame before's (`drawruns.run_keys`, `runs_of`).  `formDrawRuns`
  went from 0.87 to 0.47 ms profiled.
- The groups of a frame ask the motion history where their members stood a frame ago in one call (`PBRPass.prepareGroupMotion`); each used to ask for itself
  (`previous` 27 calls a frame at the hearth).
- The GL pass forms the swarm of an additive look from two emitters, a blended look from four (`ADDITIVE_SWARM_MINIMUM`, `swarms_of(holder, additive_minimum)`).
  At the hearth 29 emitters are drawn: 12 smoke emitters of one look and 7 flame emitters of another were swarms, and 10 were drawn alone.  Six of those ten
  are three additive pairs of one look and are three swarms now; the transparent pass's draws of particles went from 12 to 9.

### Numbers

Still camera, OnDraw median in ms and the pieces that moved, base then branch, two interleaved runs each (the runs agree within 0.2 ms):

| Camera | OnDraw | opaque | transparent | GPU frame |
|---|---|---|---|---|
| lane | 18.0, 14.75 | 8.25, 6.2 | 4.0, 3.5 | 14.2, 14.5 |
| ring | 11.9, 10.65 | 4.55, 3.8 | 2.7, 2.1 | 12.5, 12.6 |
| hearth | 15.4, 13.25 | 7.4, 5.95 | 2.75, 2.3 | 11.4, 11.4 |
| fields | 5.4, 5.3 | 1.95, 1.9 | 0, 0 | 9.6, 9.6 |
| wood | 4.65, 4.55 | 1.55, 1.5 | 0, 0 | 8.9, 8.9 |

Crowd street (slice on, 3840 by 2160, two interleaved runs each, a load of 10 to 22 from other processes), `draw_cpu_ms`: 100 figures 35.0, 38.4 to 35.9,
33.9; 200 figures 57.4, 53.3 to 51.5, 51.0; 1000 figures 181.8, 178.6 to 175.4, 173.2.  The crowd is not changed by this pass beyond noise.

### Instanced groups

The hearth draws 26 instanced groups of 4 to 10 members each (150 shapes), 5.1 profiled ms of the opaque pass's 14.5.  Per group the profile reads
`configure_appearance` 60 microseconds, `_instanceMotionBase` 37 (now 1 call for all the groups), `draw_instanced_mesh` 25, `set_matrices` 19,
`applyZonesToGroup` 12 and `_bind_material_array` 8.  At this size a group costs about what its members cost as singles drawn in runs (about 15
microseconds real each against 12), so drawing the members of a small group from records would not pay; a group's setup is the state of its
appearance, which differs from the group before it.  Drawing groups through the records means an indirect multi-draw over pooled meshes with the instances'
matrices in the record buffer (`gl_BaseInstanceARB` plus `gl_InstanceID` as the record), which is a draw path of its own and is not started.

### Particles at the hearth

The ten emitters drawn alone are looks that differ by one factor: a lamp's flame is the same look with `speed`, `gravity`, `size` and `endSize` multiplied
by the lamp's scale (flame sizes 0.468, 0.702, 1.217 and 0.54 in four of the looks; the sparks the same).  A trajectory is linear in that factor, so one swarm could hold
them all (13 flames in one swarm and the 4 sparks in another, 3 draws of particles in all instead of 9) if the pool carried a scale a particle was made with: it multiplies the gravity a
step applies, and the size the emitter's row gives.  `ParticlePool.step` takes one gravity for the pool and `emit_many` one size, so this is a change in
`particlesim` (a `scale` array moved through `spawn`, `_bury`, `adopt`, `resized` and read by `step`), which the Vulkan particle work owns; it is not made here.
Data-URI textures that carry the same sheet under different strings (looks 6206 and 6231) are also different keys.

### The crowd street's per-view instance upload

Not done, and the premise did not hold.  A depth program that read the instances' world matrices from a buffer made once a frame and took the light's view as a
uniform was built (`instanceWorld` in `shadow_depth.vert`, the instances packed once for a group and drawn from one array) and measured with cProfile at 200 figures: the
depth groups cost 16.3 profiled ms before and 16.5 after.  The groups of each view are cut from the casters in that view's reach, so no two views of the
crowd hold the same group, and every view's instances are different data and are uploaded as before.  The costs in the stage are per view and per group
(`_jointBases` 4.6 ms for 132 `_claim` calls, `group_world` 3.0, `instanceGPU` 0.8 and 262 draws a frame), and drawing the full master group in each view
would need the instances culled on the GPU.  The change was reverted.

### What is left

- Hearth is at 13.25 ms of OnDraw, lane 14.75 and ring 10.65.  Against 10 to 12 ms for the engine with a crowd and game logic beside it, the hearth and lane are
  1.3 to 2.8 ms over with nothing else running.
- A swarm that holds scaled looks (above) would take about 0.8 ms of the transparent pass at the hearth.
- The opaque pass's 111 draw groups (62 single draws, 51 runs) and the 26 instanced groups are state changes between neighbours that differ in textures; the
  texture sets above are the 1 to 1.8 ms ceiling on the lane.
- The crowd street at 1000 figures is the stage per view and per group above.

## 2026-12-19: pass 5, the native particle step, the ladder's target and the fog and occlusion passes

Branch `vk-spike-perf5` from `vk-spike` 96c259d6.  The target machine is an RTX 3060 Ti; the 8060S used here is an integrated GPU, so its GPU
milliseconds overstate that machine's and its CPU milliseconds transfer.

### Measuring: the ladder is pinned

The quality ladder's default target is 15 ms, and a GPU time under it is spent back as quality.  Every number below was taken with the target at
100 ms (`OPENGLCONTEXT_QUALITY_TARGET_MS=100` on the branch, `temporaldriver.TARGET_MILLISECONDS` through `LADDER_TARGET=100` for both builds), so the
rung is `full` in every row and a saving shows as milliseconds.  CPU and GPU milliseconds are given apart.

### What changed

- Particles (`a3f917d0`).  `ParticlePool.step` runs in the Rust core (`particles.rs`: `pool_drift`, `pool_move`, `pool_age`), with the physics
  models' `accelerate` and `confine` called between the kernels, and the extent corners carried out of the aging loop and kept until the pool changes.  The NumPy step stays
  as the fallback (`OPENGLCONTEXT_NATIVE=off`), and `tests/unit/test_render_core_particles.py` holds the two to the same bits over drag, gravity, the models, deaths and extents.  The
  profiled cost of the swarms' `draws` fell about 11 % (0.296 to 0.263 s a 60 frames): the rest of a draw is emission, the pose, `screen_radius`, the ring upload and the block
  building, which the kernel does not touch.  The step rate of far swarms is already throttled on Vulkan (`FAR_PIXELS` 150, `FAR_INTERVAL` 3 through `nearestSphere`):
  three of the lane's eight swarms step every third frame, and the other five have a member near enough to step every frame.
- The ladder's target (`13d6f6a6`).  `ContextDefinition.qualityTarget` and `OPENGLCONTEXT_QUALITY_TARGET_MS` (default 15, 1 to 1000), below the pass's own
  `target_milliseconds` and above the driver's.  `docs/vulkan.rst` says how to pin a rung for a measurement.
- Fog (`41cb32db`, `330a83e2`).  The halo of a lamp is sampled only inside the lamp's reach, and drawn at one pixel of each 2 x 2 block with the apply pass filling the
  rest.  The lane's fog apply fell from 1.2 to 0.4 ms in GPU time (halo pass 0.13 and apply 0.26), the hearth's from 1.4 to 0.5.  The settled captures differ by a mean of 0.14 to 0.23
  levels, inside the 0.21 to 0.24 two captures of one build differ by.
- Ray occlusion (`688fce70`).  `rayTracedOcclusionShare` (`OPENGLCONTEXT_RAY_OCCLUSION_SHARE`, default 1, 2 on the ladder's `shared` rung) traces every second pixel and the
  history filter reads 5 x 5 where pixels were left out; the share-1 picture is unchanged.  The lane saves 0.2 to 0.4 ms and the hearth 0.2 on that rung.
- The compiled shader modules were stale after the fog change, so every shader compiled at runtime on the render thread (3 to 4 s stalls); they are rebuilt (`6025ca6b`).
- The alpha count of a picture (`cd23a469`) is made on the prepare worker beside its digest, since the strided read of a large picture out of cold memory was 28 % of a
  1.4 s startup stall.  `particlesim.unit` takes its length from `math` (`e94afc76`).

### Paired numbers

Base `vk-spike` 96c259d6, branch `vk-spike-perf5` ec66ff33, alternating base then branch, full rung, offscreen on the RDNA 3.5 8060S at 3840 x 2160 internal, `flock /tmp/gpu.lock`.  Frame ms is the
median; CPU is the mean ms a frame the CPU spends; GPU is the median of the timestamp readings.

| Camera | Base round 1 | Branch round 1 | Base round 2 | Branch round 2 (loaded) |
|---|---|---|---|---|
| lane | 18.7 (CPU 18.4, GPU 11.7) | 16.8 (16.6, 11.1) | 17.8 (17.7, 11.9) | 14.2 (14.6, 13.2) |
| ring | 16.4 (16.2, 10.3) | 14.8 (14.7, 9.8) | 15.8 (15.7, 10.5) | 13.0 (13.2, 11.4) |
| fields | 12.0 (12.1, 8.5) | 11.3 (11.4, 7.8) | 11.6 (11.6, 8.7) | 9.2 (8.8, 8.8) |
| wood | 7.7 (7.5, 7.6) | 7.8 (7.4, 7.7) | 7.9 (6.8, 7.8) | 8.6 (5.9, 8.5) |
| hearth | 16.5 (16.4, 10.8) | 15.3 (15.1, 10.1) | 16.6 (16.3, 11.1) | 13.0 (13.2, 11.2) |

`gpu_busy_percent` and load at the start of each run: base round 1 20 to 77 and 1.5 to 3.7; branch round 1 48 to 77 and 2.0 to 3.5; base round 2 as round 1; branch
round 2 3 to 79 and 11.6 to 13.1, because another user's job was running on the GPU and the CPU.  The branch's round-2 GPU column (11.2 to 13.2) is above its round-1 column
and is not a result of the change; its frame times are the least reliable of the table, and its CPU column is the mean of frames the loaded machine stretched.  The reading that holds is round 1: 1.2 to 1.9 ms off the lane, ring and hearth frames, with 0.5 to 0.7 ms off their GPU and 1.0 to 1.8 off their CPU, and nothing at the wood.

The crowd street (3840 x 2160, 60 frames; frame ms, with draw CPU and GPU ms after it), figures 0 / 50 / 100 / 200 / 400:

| | 0 | 50 | 100 | 200 | 400 |
|---|---|---|---|---|---|
| Base round 1 | 4.5 (4.0, 4.1) | 7.3 (5.9, 4.9) | 8.6 (6.9, 5.7) | 9.6 (7.7, 7.1) | 15.2 (11.4, 9.3) |
| Branch round 1 | 4.5 (3.9, 4.1) | 6.5 (5.2, 5.2) | 7.4 (5.8, 5.7) | 10.0 (7.7, 7.3) | 16.7 (12.6, 9.7) |

The street holds no fog, occlusion or particles to speak of, and 200 figures hold at 10 ms in both builds.  Round 2 of both builds (base at load 2.5 to 4.5, branch at 11 to 15) is
spread from 7.3 to 54 ms and is not usable.

The walk (`vkwalk2.py`, lane, 36 s after 8 s of settling):

| | Base 1 | Base 2 | Branch 1 | Branch 2 (loaded) |
|---|---|---|---|---|
| frame median | 16.9 | 16.5 | 15.5 | 17.2 |
| CPU of a frame under 1.4 times the median | 13.7 | 13.3 | 12.0 | 11.4 |
| `node_draws` of those frames | 3.3 | 2.6 | 2.3 | 1.7 |
| `plan_shadows` of the slower frames | 9.0 | 8.8 | 7.9 | 8.9 |
| frames in the 36 s | 1939 | 1900 | 2143 | 1979 |

### Startup

First 25 s of the lane, offscreen, `OPENGLCONTEXT_STALL_MS=60`: frames over 60 ms and the sum of them.  With the stale shader modules the total was 8.7 s; after they were rebuilt it was 3.7 s, and after
the alpha count moved to the worker 3.9 s in one run (11 frames, the longest 1.47 s at 7.5 s), which is inside the spread of the runs.  The stall trace puts 48 % of the
render thread's time in `Texture.__init__` (`vkCreateImage` and the bind, from `picture_texture` while a shape is built), 9 % in `_allocate_block` (64 MB blocks) and 15 % in
NumPy reductions in the particle prewarm.  The build budget (`_BuildBudget`) already spreads shapes across frames, so the longest stall is one shape whose own pictures take that long to create.

### What is left

- CPU, at the lane: 16.6 ms in these runs against 11 to 12 for a frame under the 1.4 times the median; the rest is the arrival frames, the particle draws (about 4.5 ms of the profiled
  18.8) and the `_prepare` of shapes.  A 60 fps frame needs 16.7 ms of both CPU and GPU, and on the 8060S the GPU is 11 ms and the CPU 16.6, so the lane is CPU-bound by a margin that
  the 3060 Ti does not change.
- GPU, at the lane, on the full rung (ms): lit G-buffer 4.6, screen-space 3.4, depth pre-pass 1.35, fog about 1.1 (from 1.8), bloom 0.8, ray occlusion about 1.6 (the share is 1 on the full rung, so the saving is on the `shared` rung and below).  Bloom's blur and the
  reflection and occlusion apply passes were not changed, and the SSR and weather costs are as measured in pass 4.
- Startup: texture creation and device memory blocks on the render thread; creating them from the prepare workers needs `Device.reserve` and the timeline's upload buffer to be safe from two threads.
- Zones `place`, local sources and the light rows, each under 0.5 ms and untouched.

### The suite at the end of pass 5

`tests/unit` on llvmpipe and software Vulkan, `-n 8 -m "not serial"`: 30101 passed, 623 skipped, 15 xfailed; the serial pass: 27 passed, 8 skipped.  Two tests failed in the first run:

- `test_ray_filter_history[occlusion]`.  `ao_resolve.slang` treats a traced texel of three zeros as a pixel the checkerboard left out, and the test's samples were exact zeros and ones.  The grain is 0.1 and 0.9.
- `test_self_draw` (`a point or line set costs a bounded number of Python calls a frame`) read 55.5 calls a shape against a bound of 55, in the worker that had run `PySide6` earlier and 53.5 in a process of its own.  PySide6 installs an
  import hook (`shibokensupport`), and each import statement executed inside a function costs four more Python calls once it is there.  `render.state.cache()`, which every draw asks for, imported
  `render.backend` in its body; it imports it at the top of the module (`render.backend` does not import `render.state`).  `tests/unit/backends/test_render_state.py` holds that finding the cache executes no import statement.
  The same function-level import stands in `render/programs.py` (`_backend`), `resources.py` and `targets.py` (`_current`) and `capabilities.py`, which the creation paths call and the draws do not, because `render.backend` imports those modules.

## 2026-12-19: pass three, follow-up: swarms and clip planes, and the merge of pass 5

- A swarm is drawn under the clip planes of the one emitter whose record stands for it, so emitters of one look that different `ClipPlane` nodes reach
  were drawn under one set of planes.  Swarm keys now include a scope that the pass names for a path: the GL pass gives the planes reaching it
  (`ClipPlanes.reaching`), and the WebGPU node draws the same.  Emitters in different scopes are swarms of their own and count toward the minimum
  separately.  The alpha swarms (four emitters) had the same fault; the additive pair of `test_webgpu_layers_parity` ("sprites beside a clipped group")
  found it.
- `vk-spike` 3897fb41 is merged.  The native library is rebuilt from `native/render_core` in this worktree, and the particle, draw-run, order and
  motion tests pass on the merge.  The full `tests/unit` bulk pass is 30404 passed, 629 skipped, 15 xfailed; the serial pass 27 passed, 8 skipped.
- `test_a_point_or_line_set_costs_a_bounded_number_of_python_calls_a_frame` read 55.5 calls a shape (limit 55) in one bulk run before the merge and
  passed in the next; a fresh process counts 53.5 on this branch and on the base for each of 200 frames, and the cause of the one high reading is not
  found.  `test_gltf_player_speed` read 1.65 ms against 0.9 in a serial pass run while the crowd measurements held the machine at a load of 10 to 22,
  and passes with the machine quiet.

## 2026-12-19: pass 6, work held while nothing moved, the particle drawer, material factors and the collector at load

Measured as in pass 5: the ladder pinned (`OPENGLCONTEXT_QUALITY_TARGET_MS=100`, `LADDER_TARGET=100` on the base), real GPU offscreen under `flock /tmp/gpu.lock`, CPU and GPU ms
apart, base `vk-spike` 3897fb41 against `vk-spike-perf6`, two alternating rounds.  The machine is shared: `gpu_busy_percent` read 3 to 80 and the load 1.9 to 8.3 before
the runs, except the second branch round, whose fields, wood and hearth runs and street read a load of 22 to 38 and are not used.

### What changed

- `webgpuwatch.Stamp`: a count of the signals of the nodes on the paths it watches (`Changes.stamp()`).  `LevelChoice.choose(motion=)` answers a frame whose cameras, field
  generation and stamp are those of the last without asking a path for its matrix, and `FrameZones.place(paths, stamp)` places no zone for the same paths and count; the
  settings of a zone are nodes of their own beside its path and are watched with it.  `level_walk` 0.55 to 0.10 ms a frame and `local_sources` 0.35 to 0.02 ms at the lane
  (`partcost.py`, real ms a frame, ladder pinned).
- `webgpuparticles.HeldSwarms` keeps the layer nodes with their emitters gathered into swarms (`Swarms.gather_nodes`, 0.40 ms a frame) while the entries are the same objects
  and no emitter had a field set; 0.11 ms of comparing remains.  `EmitterSaid` keeps an emitter's pose by its world matrix and `direction`, and its look by a stamp of its
  fields; `ParticleDrawer.block` takes a look that is the same object without making its key.  The particle drawer's frame, 4.4 ms a frame of 18 draws before, is 3.6.
- `ParticlePool.instances` writes the rows of the instance buffer in the native loop (`pool_instances`); the rows equal NumPy's.
- `webgpuprepare.factors_of`: the uniform factors of a PhysicalMaterial, made once for the node (0.63 ms each, 942 times in the walk) and from the loader thread by `prepare()`.
- `gcpacing.Settling`: the collector is paced from the viewer's first frame, and the freeze comes once the source has stayed settled.  Thirteen full collections of 36 to 546 ms
  (3.2 s) fell in the first eleven seconds of the lane's load; there are two (0.6 s, the freeze) now.

Not changed: `scenegraph/particleswarm.py` and `scenegraph/particles.py`, which the GL particle work shares.  `_Roster.holds` (0.23 ms a frame at the lane) asks every member's path for its
matrix each frame, and `Swarm.worldSphere` and `nearestSphere` (0.3 ms) rebuild from NumPy each step; a stamp over the members' paths in `_rostered` is the change, and is the GL
agent's to make or to allow.

### Paired numbers

The lane, ring, fields, wood and hearth (3840 x 2160; frame median, then CPU mean and GPU median in brackets):

| Camera | Base 1 | Branch 1 | Base 2 | Branch 2 |
|---|---|---|---|---|
| lane | 16.8 (16.5, 11.1) | 16.4 (16.3, 11.1) | 17.7 (17.4, 11.1) | 15.7 (16.0, 11.3) |
| ring | 14.7 (14.6, 9.7) | 14.3 (14.1, 9.8) | 13.9 (14.0, 11.8) | 14.4 (14.5, 9.8) |
| fields | 11.5 (11.5, 7.8) | 10.7 (10.8, 8.0) | not used | not used |
| wood | 7.8 (7.5, 7.7) | 7.8 (7.2, 7.8) | not used | not used |
| hearth | 15.3 (15.2, 10.1) | 13.8 (14.0, 10.1) | 15.6 (15.2, 10.1) | 12.3 (12.5, 11.1; load 38) |

The lane is 0.2 and 1.4 ms of CPU lower, the ring is within the noise, the fields 0.7 and the hearth 1.2 and 2.7 ms lower; GPU ms are the same (the branch changes none).  The GPU column of
base round 2 at the ring (11.8) was read at a load of 1.9 with another job on the GPU.  A frame is 16.4 ms at the lane in round 1 and 15.7 in round 2, so the lane is at 60 fps
on this machine in the branch's better round and 0.6 ms off it in the other; the GPU is 11.1 ms in both.

The crowd street (frame ms with draw CPU and GPU after it), 0 / 50 / 100 / 200 / 400 figures: base round 1 4.5 / 6.9 / 8.6 / 10.1 / 18.1, branch round 1 4.7 / 6.7 / 8.9 / 11.8 / 17.5, base round 2
4.5 / 6.8 / 7.3 / 10.0 / 15.6.  The street holds no level choice, zone or particle, so it does not move; the round-2 branch run was at a load of 23 to 36 and is not used.

The walk (`vkwalk2.py`, lane, 36 s after 8 s of settling):

| | Base 1 | Base 2 | Branch 1 | Branch 2 (load 15) |
|---|---|---|---|---|
| frame median / p95 | 15.9 / 28.7 | 15.6 / 26.9 | 16.2 / 28.0 | 15.7 / 33.5 |
| longest frame | 580 | 1054 | 37.8 | 423 |
| frames over 1.4 times the median | 194 | 184 | 171 | 250 |
| `prepare` of those frames | 27.4 | 30.7 | 23.7 | 25.4 |
| `shape_draws` of those | 5.7 | 7.9 | 3.5 | 4.4 |
| `gc` of those | 0.64 | 6.5 | 0.24 | 2.6 |
| `level_walk`, quiet frames | 0.76 | 0.82 | 0.55 | 1.16 |
| frames in the 36 s | 2003 | 2029 | 2084 | 1893 |

The arrival frames lose 2 to 5 ms of `prepare` and the longest frame of a walk is 38 ms in the quiet run against 580 and 1054 for the base.  A walking camera changes the level choice's
stamp every frame, so the quiet frames' `level_walk` is what the choice itself costs.

### Startup

First 25 s of the lane, offscreen, `OPENGLCONTEXT_STALL_MS=60`: base 11 to 13 frames over 60 ms summing 3.8 to 4.3 s with a longest of 1.5 s; branch 6 frames summing 1.6 s with a longest of
0.59 s.  The 1.4 s stall was not one shape's textures: texture creation is 61 ms for 377 textures (`VulkanTexture.__init__`, the sampled stacks put the Python line that calls into the driver at
the top because the interpreter's lock is let go there).  It was the collector: 3.4 s of the 4.2 s over 60 ms, in 13 full collections that grew with the heap.  What stays is the build
budget's frames (shapes, textures, the particle prewarm: 133 ms of `node_draws` in the 594 ms frame) and the freeze (574 ms, once, where the source has settled).

### GPU

The GPU stages at the lane were measured again and not changed (ms: lit G-buffer 4.4, screen space 2.8 to 3.4, fog 1.9, pre-pass 1.5, bloom 0.8; with SSR off the screen-space stage is 2.1, with ray occlusion off 1.5, with
bloom off the bloom stage 0.44).  Those readings were taken at a `gpu_busy_percent` of 67 to 75 and a load of 13 to 17 (pass 5's runs), and a change to a screen-space pass needs a settled-capture A/B at a quiet
machine, which this pass did not have.

### What is left

- CPU at the lane is 16 ms: arrival frames, `plan_shadows` (8 to 9 ms of the slower frames, `caster_records` 5.6 ms where the caster set changes, a record built for every shape each time), `walked` on a
  structure change (4 ms), the swarms' roster and spheres (above), and particle emission (`emit_many` and `emit` 0.7 ms: a native step that takes the draws made in NumPy keeps the random stream).
- `level_walk` and the zones re-watch every path when the set of LOD nodes changes; 0.5 ms on an arrival frame.
- GPU: the screen-space apply passes read and write the full-resolution colour each; fusing them is the next saving.

## 2026-12-19: pass four, GL: instanced groups in runs, swarm scales, the 55.5

### The unexplained 55.5 (`test_self_draw`)

The import hook of PySide6 is not the cause.  Per-function call counts of the readings in a full `-n 8` run (a `sys.setprofile` counter that wrote each
reading with its function counts) show two readings of the same scene 273 calls apart, and the extra calls are `shapestate.state_of`, `shape_reflector`,
`getCachedVolume`, `transformMatrix`, `_flat.unchanged` and `cache.getData`, once for each of the 20 shapes: the frame made the state of every shape again.
That happens when `shapestate.generation()` moves between two frames, and `_Holder` moves it whenever any holder is cleared or dropped, which is what the collector does
with an earlier test's scenes at an arbitrary moment in the worker.  A frame after a change costs about 9 calls a shape more than a still one (3356 and 3535 calls
for 20 shapes with a change made between the two frames), so a change that lands in the reading of one size moves the per-shape figure by up to 12.  The reading of 55.5 itself was not caught: the diagnostic run was stopped at 78 % once the mechanism
reproduced.  `_steady_frame_calls` in `tests/unit/passes/test_self_draw.py` takes a reading in a frame after one in which the generation did not move and retakes it
where the generation moved during the reading; `test_a_reading_of_a_frame_is_not_one_that_follows_a_change_to_the_shapes_state` makes the change itself and holds the
two readings equal (it reads 3535 against 3356 with the plain reading).  The earlier attribution to `render.state.cache()` in the pass 5 section stands for the
import statements it removed, and is not what produced 55.5.

### Instanced groups in runs

Instanced groups were one `glDrawElementsInstanced` each, with the state of a group set for each: appearance, matrices, draw state, zones, the material array, the
motion and instance buffers.  At the hearth 26 groups of 4 to 10 members cost 5.5 ms of the opaque pass profiled, 130 µs a group.  All 26 share one texture and pass state and
differ in mesh, so a whole run of neighbouring groups is one `glMultiDrawElementsIndirect` over the pooled meshes (`passes/instanceruns.py`, `docs/renderpasses.rst#instance-runs`):

- `draws.multi_draw_indirect` is the new verb (GL family: the multi-draw call where present, a `draw_indirect` each otherwise; the WebGPU pass records one each).
- Groups are neighbours of a run when their meshes are static `PBRMesh` nodes in one `MeshPool` (`PBRMesh.instance_slot`), their keys past the geometry agree, the program variant,
  `solid`, front face and zone key (`ZonesMixin.groupZoneKey`, the value `applyZonesToGroup` hands the program, with the scoped lights off) agree, and the materials stay within 73.
  Local fog, clip planes, view copies and picking draw groups singly, as before.
- The instances of the run's groups are one buffer in order; each command carries its group's mesh, instance count and `baseInstance`.  The pool's vertex arrays are made again with the
  instance attributes (`MeshPool.vertex_inputs`).  The one shader change is `instance += gl_BaseInstanceARB` in the motion fetch of `pbr.vert`; the instance attributes advance from
  the base on their own.  The motion test (`test_the_instances_of_a_run_have_the_motion_they_have_drawn_a_group_at_a_time`) reads wrong without it.
- Materials of the run's groups are one array in order, built from the per-group packed arrays that are already memoised and kept while each is.

Measured (offscreen EGL, 3840x2160, the slice's settings, `OPENGLCONTEXT_MESH_POOL=1` and `MATERIAL_POOL=1`, interleaved twice under the GPU lock; base is the commit before the change, `13523c91`;
two readings each, base then branch; `gpu_busy_percent` before each run and the one-minute load in the last two columns):

| camera | OnDraw ms base | OnDraw ms branch | opaque CPU base | opaque CPU branch | draws | GPU FRAME base | GPU FRAME branch | busy % b / n | load b / n |
|---|---|---|---|---|---|---|---|---|---|
| hearth | 16.5, 15.2 | 14.1, 13.5 | 7.01, 6.61 | 5.16, 5.01 | 151 to 129 | 11.65, 11.47 | 11.53, 11.55 | 3 and 42 / 39 and 40 | 9.3, 6.1 / 7.9, 5.3 |
| lane | 17.8, 14.8 | 13.8, 13.6 | 7.15, 6.30 | 5.45, 5.34 | 162 to 153 | 14.69, 14.20 | 14.73, 14.66 | 42 and 49 / 42 and 45 | 5.1, 4.3 / 4.8, 3.4 |
| ring | 10.5, 10.8 | 10.4, 10.4 | 3.78, 3.85 | 3.76, 3.72 | 124 | 12.63, 12.63 | 12.75, 12.70 | 51 and 48 / 48 and 49 | 3.1, 3.4 / 3.2, 2.7 |
| fields | 5.3, 5.3 | 5.3, 5.2 | 1.90, 1.90 | 1.89, 1.84 | 61 to 59 | 9.57, 9.58 | 9.59, 9.57 | 48 and 55 / 55 and 55 | 2.4, 2.1 / 2.3, 2.4 |
| wood | 4.6, 4.9 | 4.4, 4.5 | 1.51, 1.64 | 1.44, 1.45 | 39 to 38 | 9.01, 8.91 | 8.88, 8.90 | 55 and 55 / 55 and 57 | 2.9, 2.4 / 2.6, 2.1 |

The hearth's 26 groups are one run and one indirect call (draws 151 to 129); the profiled cost of the pass's instanced draws is 5.47 ms before and
1.96 ms after (run key 0.41, the run's state and buffers 1.35).  The lane has fewer groups in a run, and the other cameras have none to merge.  GPU time does not change.  The crowd street on GL
(`_crowd_street_harness.py gl N 60 size=3840x2160 slice=1`, the figures are skinned and not instanced) reads the same on both builds within the load's spread: frame ms at 0, 100, 200 figures are
5.3, 26.0 and 34.3 against 5.3, 26.3 and 41.5 in the first pair and 5.3, 31.2 and 39.1 against 5.3, 26.2 and 40.5 in the second (load 1.5 to 4.6); draw CPU 3.2, 23.6, 31.0 against 2.9, 23.5, 35.9.
Of those, `renderFrameShadows` is 12 to 17 ms at 100 to 200 figures on GL, which is not the lit pass's.

### Particle swarms of different scales

`ParticleEmitter.swarmKey` now holds `speed`, `gravity`, `size` and `endSize` divided by the emitter's `size` where the pool keeps a `scale` for each particle (`particles.POOL_SCALES`, true where
`ParticlePool.emit_many` takes `scale`).  A swarm is then the look at a size of 1, its members emit with their own scale (`emit_many(scale=roster.scales)`), the particles an emitter made alone join with
its scale, and the swarm's reach is its largest member's.  The hearth's four flame sizes (0.468, 0.702, 1.217, 0.54) are one swarm where `scale` exists.  Nothing changes while the pool has no `scale`.  The interface the swarm needs from `ParticlePool`:

- `ParticlePool.scale`: `float32[capacity]`, 1.0 for a particle made without one.  It is carried by `spawn`, `adopt`, `resized`, `_bury` and the native `pool_age` compaction like `size`.
- `spawn(..., scale=1.0)` and `emit_many(..., scale=None)`: `scale` is a float, or for `emit_many` an array of one value for each row of `counts` (each emitter's).  The particle's `size` at birth is `vary(size, variation) * scale`
  and its `scale` is stored.  `emit_many` needs no other change; the swarm passes `size=1.0`.
- `step(dt, gravity, drag, models)`: the gravity pulls each particle by `gravity * scale[i]`.  A pool whose particles all have scale 1 keeps the present arithmetic (a flag set by `spawn` when any scale is not 1);
  the native `pool_drift` takes the `scale` array or None.

### What is left

- Hearth CPU is 13.5 to 14.1 ms of OnDraw and the lane 13.6 to 13.8 against 10 to 12 ms for a frame with room for a crowd.  The opaque pass is 5.0 to 5.4 ms, of which the profile (about 2.4 times the real cost) puts 3.1 ms in
  `draw_planned` (66 a frame), 2.6 in `draw_run` (49 runs of singles), 1.6 in `plan_run` and 0.8 in `formDrawRuns`; the transparent pass is 2.5 to 3.3 ms, 4.5 profiled in `draw_all` (the flames and glass, which the swarm scale
  merges once `ParticlePool.scale` exists).  The singles that remain are meshes not in a pool or in a state of their own (skinned, wave, texGen) and shapes whose zones differ.
- The lane is GPU-bound on the 8060S at 4K (GPU FRAME 14.7 ms), so CPU savings there show in OnDraw only up to that.

## 2026-12-19: pass 7, particle scales, the swarm roster, announcers, shadow candidates and one apply draw

Measured as in pass 6: the ladder pinned (`OPENGLCONTEXT_QUALITY_TARGET_MS=100`, `LADDER_TARGET=100`), real GPU offscreen under `flock /tmp/gpu.lock`, CPU and GPU ms apart,
base `vk-spike` d62cbf75 against `vk-spike-perf6`, two alternating rounds.  The machine is shared: `gpu_busy_percent` read 3 to 75 and the load 1.0 to 2.5 before the runs (the
`pre` lines of `vk2-G*.txt`); the base and the branch were read under the same spread, alternating.

### What changed

- `ParticlePool.scale` (`float32[capacity]`, 1.0 by default) is carried by `spawn`, `adopt`, `resized`, `_bury` and the native `pool_age` compaction like `size`.  `spawn(..., scale=1.0)` and
  `emit_many(..., scale=None)` take a float or, for `emit_many`, one value for each row of `counts`; a particle's size at birth is `vary(size, variation) * scale`.  `step` pulls each particle by
  `gravity * scale[i]`, and a pool whose scales are all 1 keeps the earlier arithmetic bit for bit.  `pool_drift` takes the scale array or None; `render_core` reports `POOL_SCALES`, and a library
  without it steps in NumPy.  `particles.POOL_SCALES` is true, so the swarm code merges emitters that differ only in size: the hearth's flames go from 7 swarms and 20 output entries to
  5 swarms and 10 (`swarmcount.py`).  Tests: `tests/unit/scenegraph/test_particle_scale.py`.
- `_Roster.holds` compares a swarm's members in one pass over a flat list and asks the emitters nothing while the swarm's `webgpuwatch.Stamp` and `ParticleEmitter.touched` (bumped by `restart`,
  `fire` and `burst_at`, which set no field) are those of the last frame.  A mutation that disables the count fails `TestARosterHeldByAStamp`.
- `_Choices` keeps the senders of the last 4096 switch and level announcements, and `_Structure.current()` asks only the nodes that announced since it last asked, with the nodes that cannot
  announce asked every time.  A walk that re-asked 1360 level nodes now asks the few that announced (`TestAChoiceAsksOnlyWhoAnnouncedIt`: 79 asks to 8 or fewer).
- `plan_shadows(candidates=)`: `_LampFacts.casting_at` names the lamps that can cast, and the loop asks `_casts` of those only.  At the lane the loop went through 997 lamps a frame.
- `WebGPUScreenApply` (`screen_apply.slang`): a frame with `screenSpaceReflections` and `ambientOcclusion` and no bounce light applies both in one draw.  `WebGPUReflections.trace`/`correct`
  and `WebGPUAmbientOcclusion.search`/`correct` are `apply` in two parts; `webgpuscreenapply.FUSE` false draws the two passes.  `tests/unit/backends/webgpu/test_webgpu_screen_apply.py` holds the fused frame to
  the unfused one (at most 4 levels, mean within 0.5), and `test_slang_screen_passes.py` holds the WebGPU and Vulkan pictures of the fused frame to 2.
- `test_slang_screen_passes.py` builds at once (`built_at_once`).  The pass makes statics in slices of wall-clock time, so the first context of a process drew a frame with fewer shapes than the
  later ones and the WebGPU and Vulkan pictures differed by 4 to 10 levels in whichever case ran first; that failure depended on which cases a worker ran first.

### Measured

Lane, ring, fields, wood and hearth at 3840x2160 from the ladder's full rung, 30 frames settled and 10 s timed, two readings each, base then branch (CPU ms/frame, OnDraw median, GPU median):

| camera | CPU base | CPU branch | OnDraw base | OnDraw branch | GPU base | GPU branch | draws base / branch |
|---|---|---|---|---|---|---|---|
| lane | 16.6, 16.3 | 14.9, 14.8 | 15.1, 14.8 | 13.4, 13.3 | 11.2, 11.2 | 10.9, 11.0 | 72 / 63 |
| ring | 14.8, 14.5 | 13.9, 14.0 | 13.4, 13.0 | 12.3, 12.4 | 9.7, 9.9 | 9.4, 9.5 | 61 / 58 |
| fields | 11.0, 10.9 | 11.0, 10.9 | 9.7, 9.6 | 9.7, 9.6 | 7.9, 7.9 | 7.6, 7.7 | 29 / 29 |
| wood | 7.4, 7.3 | 7.3, 7.2 | 6.6, 6.7 | 6.3, 6.3 | 7.7, 7.7 | 7.4, 7.4 | 10 / 10 |
| hearth | 14.7, 14.8 | 14.0, 14.1 | 13.2, 13.3 | 12.6, 12.7 | 10.0, 10.0 | 9.8, 9.7 | 54 / 52 |

The walk at the lane (8 s settle, 36 s): `plan_shadows` in the slow frames is 9.3 ms in both base rounds and 9.0 and 8.9 on the branch, and 1.75 and 1.84 ms in the fast frames against 1.57 and 1.43;
`node_draws` slow 3.49 and 3.52 against 2.70 and 2.76; `prepare` slow 28.5 and 28.6 against 27.5 and 27.4, fast 7.88 and 8.28 against 7.86 and 7.16; total fast 13.29 and 13.57 against 13.10 and 12.09.
The slow frames' `plan_shadows` is in `caster_records` where the caster set changes; a memo of the records by shape needs the shape's points to be read to know they have not changed, which costs
about what the records do, and is not made.

GPU stages at the lane (`gpustages2`, 8060S, medians): `ssr_apply` 0.37 and `ao_apply` 0.40 ms are `screen_apply` 0.51 and 0.52, which is 0.25 ms less; the whole frame is 10.95 and 11.12 ms on the base
and 10.88 and 10.89 on the branch.  The fog apply is not in the draw: it reads the volumetric grid and composes after the frame's other corrections.

### What is not done

- Emission in Rust: `emit_many` and `cone_directions_rows` are 0.45 ms of NumPy call overhead at the hearth, and a native emitter would have to consume the random stream as NumPy does, which
  `uniform` and the trigonometry of the cone do not allow to be reproduced to the bit.
- `Swarm.worldSphere` and `nearestSphere` are as they were.
- The fog apply is a separate draw (0.27 ms) and the occlusion trace (`rtao.trace_compute`, 0.8 ms) is the largest single stage of the screen-space group.

## 2026-12-19: merge of vk-spike and vk-spike-quality

`vk-spike-quality` (probe grids, traced bounce light and reflection settling, `specularFactor`, sun from a panorama, the `headlight` field, glow lights by surface, the glTF research scenes,
vehicles, slangc 2026.24) merged with `vk-spike` at pass 7.  Both feature sets are kept.

- `RENDERING_FIELDS` holds `sceneProbeGrid` and `qualityTarget`.
- `WebGPUReflections.trace` and `apply` take `traced_frame`, `share` and `unjittered`: the quality side's settling and bounce-lit frame, and the unjittered projection this side's fused apply needs.
  `encode_screen_space` picks the traced frame (the held cache with bounce light and traced GI) and passes the same arguments to the fused trace or to `apply`.
- `ao_resolve.slang` takes the quality side's `same_surface` rejection of the history.  Every `.spv` and `manifest.json` under `shaders/compiled` was rebuilt with slangc 2026.24 and is not a merge of
  the two sides' binaries.
- `tests/reference_images` is at `e70a267`, which contains this side's `70761ab`.
- `test_vulkan_audit` creates its devices with unified placement where the `memory` fixture names none.

Two defects the merge exposed:

- `webgpu_unavailable` made a probe device and closed it, and the collector released it later.  With another OpenGL-backend device live, `wgpuDeviceRelease` reached
  `get_fence_value`, wgpu-hal's EGL `eglMakeCurrent` answered `BadAccess`, and Rust aborted: "Fatal Python error: Aborted" from whichever test the collection happened in
  (`test_webgpu_backends` under `-n 8` aborted in 5 of 5 runs).  The probe now deletes the device and collects before returning; `test_webgpu_probe.py` holds the count of live devices.
- The first frames of a process hold fewer shapes while statics are built in slices of time.  The three screen-space frame test files request `built_at_once`.

`OPENGLCONTEXT_SCENE_PROBE_GRID` is in `renderoptions.ENVIRONMENT`, since the field it sets changes the frame; `test_flateffects_logic` gives its bare pass the `paths` a constructed pass has,
which the probe grids' convergence now reads.

The research-pack conformance views and the ray-traced ones skip before rendering on a CPU rasteriser: a view takes longer than the 300 s test timeout, which killed the worker.


## 2026-12-19: pass 8, what the quality merge costs

Baseline is `0f87a53e` (`vk-spike-perf6`), the other side is `c4768523` (the merge) and then the commits below.  Timings are 3840 by 2160 at half-scale rendering on the 8060S, offscreen, under
`flock /tmp/gpu.lock`, one run at a time, the ladder pinned (`OPENGLCONTEXT_QUALITY_TARGET_MS=100`, `slice=0` in the crowd harness).  Noise is 0.1 to 0.3 ms on the town and 0.15 ms on the crowd street.
CPU and GPU are listed apart, A then B, two rounds where two are shown.

### Defaults, merge against baseline

| API | Camera | CPU A to B | GPU A to B |
|---|---|---|---|
| Vulkan | lane | 15.3/14.9 to 14.9/14.9 | 10.8/11.0 to 11.3/11.3 |
| Vulkan | ring | 14.2/14.1 to 14.0/13.9 | 9.3/9.5 to 9.7/9.7 |
| Vulkan | fields | 11.0/11.1 to 10.9/11.0 | 7.6/7.6 to 7.8/7.8 |
| Vulkan | wood | 7.3/7.3 to 7.4/7.3 | 7.4/7.4 to 7.5/7.6 |
| Vulkan | hearth | 14.1/14.0 to 14.1/14.3 | 9.7/9.8 to 10.0/10.0 |
| GL | lane | 12.5/12.4 to 12.9/12.7 | 14.3 to 14.1/14.2 |
| GL | ring | 9.5/9.4 to 9.4/9.5 | 12.5/12.4 to 12.4/12.3 |
| GL | fields | 5.4/5.5 to 5.7/5.6 | 9.4 to 9.3/9.4 |
| GL | wood | 5.3/5.4 to 5.4/5.4 | 8.8 to 8.7/8.8 |
| GL | hearth | 11.9/11.3 to 11.7/11.8 | 11.4/11.3 to 11.4/11.4 |

The Vulkan GPU time is 0.1 to 0.5 ms higher at every camera.  GL is unchanged.  At the lane the per-pass table puts it in `ao_resolve` (0.26 to 0.38 ms: the `same_surface` rejection and the
rounding of the history to the half-scale texel), with 0.02 ms each in `rtao`, `screen_apply` and `ssr_resolve`; the rest is the lit shader, which writes the diffuse environment light for the
screen-space group.  A bit trick for the rounding and a shared `env_irradiance` call were tried and measured inside the noise.  The scene probe grid does nothing on the town, which gets no scene grid.

Crowd street (200 figures, 3840 by 2160, `slice=0`), GPU ms: Vulkan 6.81 to 6.90 before and 7.01 to 7.27 after (mean 7.12, +0.2), frame about +0.15; GL 9.9 and 9.8 before, 9.6 and 9.7 after.

### Options a definition can reach, merge against baseline (GPU ms)

| Option | lane | ring | fields | wood | hearth |
|---|---|---|---|---|---|
| traced bounce, A to B | 16.8 to 21.1 | 14.9 to 19.7 | 9.6 to 10.9 | 9.8 to 11.5 | 13.5 to 16.3 |
| reflections, A to B | +0.1 to +0.3 | | | | |
| glow lights, A to B | 14.5 to 12.4 | 12.9 to 11.2 | 10.8 to 8.6 | | 13.3 to 12.3 |
| shadows, reflections, bounce and glow, A to B | 32.3 to 36.6 | 29.5 to 32.9 | 16.8 to 14.6 | 11.3 to 13.0 | 23.0 to 28.4 |

Glow lights draw cheaper on the merge and cost 0.4 to 0.7 ms more CPU.  The bounce light is where the merge lost the most.

### Where the bounce light's time went (lane, GPU ms)

| Stage | baseline | merge | with the stride |
|---|---|---|---|
| `cache_compute` | 1.20 | 4.31 | 1.25 |
| `compact_trace` | 3.60 | 4.11 | 4.18 |
| `expand` | 0.12 | 0.59 | 0.59 |
| `lights` | 0.35 | | |
| frame | 16.89 | 21.23 | 18.15 |

The merge's `cache_compute` took 4.31 ms against 1.20 ms, with `compact_trace` +0.5 and `expand` +0.47 ms for the shadow ray of the far-pixel lookup.  The bounce light is held for
400 frames after the ray scene last changed (`BounceSettling.wanted`), and the cache update is the stage the hold can thin.

### Fixes

- Probe captures project through tables made once per cube size (`probegrid._capture_tables`, `visibility_weights`, `cube_directions`).  The projection of a 64-texel capture was a 23.7 ms NumPy product and is 0.76 ms.
- `project_cube` and `project_visibility` use `einsum(optimize=False)`.  A `@` product of that size wakes the OpenBLAS threads, which spin for 0.1 s a capture and burn seven cores while captures keep
  arriving (cpu time 7.15 times wall time); the einsum leaves them asleep.  `test_a_capture_does_not_leave_threads_spinning_after_it`.
- A settled scene grid in a still world asks for no frame and captures one probe every 8 frames (`ProbeUpdater.observe`, `holding`, `REFRESH_FRAMES`).  A moved shape, a moved light or a changed path
  set starts the settle again; a trickle probe that changed starts one more sweep.  The settle ends when under 2% of the probes moved by more than `MOVED_RELATIVE` of their light between sweeps
  (`MOST_SWEEPS` 8), which a dark closed room needs and a fixed three sweeps does not give.
- The scene grid asks for the captures its cost allows (`CAPTURE_BUDGET` 4 ms a frame, `COST_BLEND`), from the measured cost of `mirrorprobecapture.serve`, and no probe is starved: probes asked for
  come before those only due by age, and `max_age` follows the rate.  The engine's own scene grid is budgeted; a grid an application places is not.
- `lightPositions` reads the `nodetypes.Light` paths.  It read `paths[PointLight]`, which a pass never fills, so no light was nearest-first.
- Settled bounce light updates one group of the cache's probes a frame (`CACHE_STRIDE` 4, `cache_stride`, the last vector of the GI block, `cache_at`).  The light has gathered after
  `SETTLE_AFTER` frames; before that the whole cache updates as it did.  `test_a_settled_cache_is_updated_by_one_group_of_probes_in_a_frame` is red with a stride of 1.

### After the fixes

Traced bounce (`OPENGLCONTEXT_RAY_GI=1`), Vulkan, GPU ms, two rounds:

| Camera | baseline | merge | with the fixes | CPU baseline and fixed |
|---|---|---|---|---|
| lane | 16.6/16.8 | 21.1 | 18.4/18.2 | 16.0/15.7 and 16.2/15.9 |
| ring | 15.0/15.3 | 19.7 | 16.7/16.8 | 15.0/15.0 and 15.2/15.2 |
| fields | 9.8/9.6 | 10.9 | 10.0/10.0 | 11.6/11.4 and 11.5/11.5 |
| wood | 9.8/9.9 | 11.5 | 10.3/10.4 | 8.0/7.9 and 8.1/8.0 |
| hearth | 13.5/13.4 | 16.3 | 14.9/14.8 | 15.1/14.8 and 15.1/15.2 |

The merge's cost at the lane fell from +4.3 ms to +1.6 ms and at the ring from +4.8 to +1.5.  With all four ray options (shadows, reflections, bounce, glow; one round):
lane 32.2 to 33.1, ring 30.8 to 30.0, fields 16.7 to 13.6, wood 11.3 to 11.8, hearth 23.4 to 26.0; CPU within 0.5 ms.

Scene probe grid, GL, `ResearchKitchen` at 1920 by 1080, `OPENGLCONTEXT_SCENE_PROBE_GRID=1`:

| State | frame ms | GPU ms | draws |
|---|---|---|---|
| no scene grid | 5.8 | 2.1 | 290 |
| merge | 148 | 82 | 2998 |
| after the fixes, held | 14.0 | 8.3 | 290 |
| held, `TETRAHEDRAL` | 10.4 | 5.8 | 290 |

The merge captured 8 probes of up to 1024 a frame for as long as the scene was open, each capture six face draws with two readbacks, and the draw count shows the captures.  The fixed grid takes 1 probe
a frame while it fills, 6 to 8 sweeps and about 130 s before it holds on this scene, then 1 probe in 8 frames.  Research scenes on the Vulkan raster path are equal on both sides (CPU 3.0, 2.3, 0.8, 1.1 ms).
On the Vulkan ray path the Kitchen's CPU rose from 12.0 to 13.7 to 14.1 ms and the living room's from 12.0 to 12.5 to 13.3 to 13.4 ms; those were not profiled.

### Over budget or not done

- The GL scene grid costs 6 ms of GPU at 1080p when held (8.3 against 2.1 ms): the eight-probe lookup of `_probegrid_inc.glsl`.  `TETRAHEDRAL` brings it to 5.8 ms, a change in the image
  that every scene-grid baseline would carry, so the engine's grid stays `TRILINEAR`.  A frame held at 8.3 ms is not a 60 fps frame with the rest of a scene on a 8060S.
- Filling the grid takes about two minutes on a scene of this size because a capture costs 10 to 15 ms and the budget allows 4 ms a frame.  A capture that drew the six faces in one pass (layered
  rendering or a cube target) is the lever; the readbacks of colour and depth are serial in `mirrorprobecapture.serve`.
- Far pixels with bounce light cast a shadow ray to the heaviest probe (`cache_irradiance(..., seeing=true)`): +0.5 ms in `compact_trace` and +0.47 in `expand` at the lane.  The reflection hits do the
  same lookup: `rt_reflect` 4.30 to 5.87 ms with the four options.
- Vulkan defaults are 0.1 to 0.5 ms GPU over the baseline (`ao_resolve`, the lit shader).
- Glow lights add 0.4 to 0.7 ms of CPU.
- The four ray options together are 33 ms of GPU at the lane.

### For the other machines

- The 3060 Ti worker: the lane, ring and hearth with `OPENGLCONTEXT_RAY_GI=1` and with all four ray options, to see whether the stride's 2.7 ms at the lane holds on a card with hardware ray tracing;
  the crowd street on Vulkan; the GL kitchen with the scene grid, held and while it fills, `TRILINEAR` and `TETRAHEDRAL`.
- The GTX 1650 worker: GL defaults and the scene grid (held cost, the fill time, the clear-coat room tests), and the crowd on GL and Vulkan.  No ray options there.

### Test not green

`test_vulkan_ray_gi_sponza.py::test_the_bounce_light_of_sponza_is_the_light_the_reference_trace_finds[arcade]` fails on a Vulkan device with hardware ray tracing: the arcade floor reads 1.67 of 255 against
a reference of 2.59 and a lower bound of 1.70.  It fails the same way at `0212a762` (the head of `vk-spike-quality`), at the merge and with the cache stride at 1, so the fixes above do not cause it.
Bisected on the quality branch, the arcade read 14.3 up to `3a286ea4` and 1.66 from `86d66a67`, which stops the sky's specular light reaching surfaces the bounce light does not see: the arcade is now
lit by bounce light alone, at a level where the test's slack is a third of the value.  The default draw (one ray for a quarter of the pixels) reads 1.68, four rays or more 1.92, 16 rays 1.90 and the reference's six hits
2.19 to 2.45, so the default loses 13% to the ray count and a further 22% to light the cache does not carry.  The test skips without a hardware ray-tracing device, which is why a software run does not meet it.


## 2026-12-20: pass 9, the bench command and the work list

Branch `vk-spike-perf9` from `vk-spike-testmerge` d13ca5cb (`vk-spike` with the quality branch and its test machinery).  The goal is 60 fps (16.6 ms of CPU and of GPU a frame) in the hero town on
Vulkan and on GL, on this machine (Radeon 8060S, "flint"), the RTX 3060 Ti (Caramon) and the GTX 1650 Max-Q (Windows worker).

### The bench command

`scripts/frame_bench.py` measures the frame CPU time, GPU time and per-stage costs of the hero town at the named cameras and of the crowd street, on GL and Vulkan, offscreen, at 1920 by 1080 and
3840 by 2160, with the quality ladder pinned (`OPENGLCONTEXT_QUALITY_TARGET_MS=100`) and free (the 15 ms default).  The page is `docs/guide/performance.rst`, "Timing a town and a crowd".

    python scripts/frame_bench.py town --town DIR                  # lane, ring, fields, wood, hearth: 40 measurements, about 35 minutes
    python scripts/frame_bench.py crowd                            # 0, 100, 200 and 400 figures: 32 measurements
    python scripts/frame_bench.py all --town DIR --out run.jsonl   # both, one JSON line a measurement
    python scripts/frame_bench.py town --town DIR --apis vulkan --sizes 3840x2160 --ladders pinned --cameras lane,ring --passes   # per-pass GPU table
    python scripts/frame_bench.py all --town DIR --list            # what would run

`DIR` is the baked hero town (`tileset.json` and `cameras.json`).  The folder is baked from `openglcontext-towns` `hero-night` at 6b63a0a with
`python -m openglcontext_towns.herotown.cli slice DIR` and the textures archive `towns-textures-hero.tar` (the recipe, the manifests and the expected hashes are in `docs/guide/performance.rst`,
"Baking the hero town").  Four bakes on flint (32 logical CPUs, 81 to 102 s each) gave identical bytes: 208 files, 615,539,904 bytes, `tileset.json` sha256 `ed9769594ca3e462...`.  The flint
copy is `/workspaces/OpenGL-dev/.worktrees/hero-views/bake-a`; the manifests `slice-6b63a0a.manifest` and `towns-textures-hero.manifest` and the archive are beside it, and
`python scripts/frame_bench.py manifest DIR --check FILE` compares a folder with one.  The older `hero-night` folder there (baked before 6b63a0a) is not used.  Each run needs `PYTHONPATH` to hold the
engine checkout and the PyOpenGL floor checkout, and `OPENGLCONTEXT_SLANGC` where the shaders are compiled; the command holds `/tmp/gpu.lock` for each measurement (`--lock ''` on Windows) and waits up
to 60 s for the GPU to read 5 per cent busy or less.  `scene` times a research scene on GL with the scene probe grid off, on and tetrahedral, and waits `--fill` seconds for the grid to fill.

The per-camera tables list `frame`, `cpu`, `draw`, `gpu`, `gpu p95` and `bound` (the larger of CPU and GPU), then the main-thread stages.  The crowd harness (`tests/helpers/_crowd_street_harness.py`)
takes `ladder=1`, which leaves the ladder running at the target the environment names; `slice=1` otherwise holds it still.

PyOpenGL's C accelerators change the CPU numbers by 15 to 20 per cent: the Vulkan lane read 17.5 ms of CPU without `OpenGL_accelerate` on the path and 15.0 with it (the engine tree and the PyOpenGL
tree identical, `perf7` and `perf9` equal within 0.1 ms either way).  Pass 8 ran with `$P/accelerate` on `PYTHONPATH`.  A run is made like this on flint:

    P=/workspaces/OpenGL-dev/pyopengl/.claude/worktrees/vk-spike-floor
    PYTHONPATH=$PWD:$P:$P/accelerate OPENGLCONTEXT_SLANGC=/home/mcfletch/.local/share/slang-2026.24/bin/slangc python scripts/frame_bench.py ...

The table's title names the device, the engine checkout and whether the accelerators loaded, and a run without them says so.  Another machine installs `PyOpenGL-accelerate` or builds
`pyopengl/accelerate` and puts it on `PYTHONPATH`.  An A/B of two engine trees puts the other tree first on `PYTHONPATH`; the title shows which was measured.

With the accelerators, the lane at 3840 by 2160, ladder pinned, flint, GPU idle (3 per cent): Vulkan frame 14.8, CPU 15.0, draw 13.4, GPU 11.2; GL frame 24.1 (serial: `OnDraw` 11.3 plus the wait), CPU 14.2, GPU 14.4.

### Pass 9: the GL probe grid lookup

The kitchen (`oglc-gltf-regression` ResearchKitchen) at 1920 by 1080 on GL, flint, `frame_bench.py scene --grids off,on,tetra --fill 240`: the held scene grid cost 2.2 ms of GPU and 1.9 ms of CPU
over no grid (GPU median 2.1 off, 4.3 on, 3.5 tetrahedral).  Ablations of the lookup (grid on): no reflected lookup 3.2, no visibility reads 4.1, no coefficient fetches 4.2.  The
lookup's cost is its arithmetic and not its fetches, and a version that read each probe's coefficients once for the diffuse and the reflected lookups gave 4.4, so it was dropped.

`probeGridDiffuse` kept the eight probes' cells and weights in global arrays indexed by a running count.  Each probe now has a slot written and read by constant index (the eight corners
and the eight reads are written out), so the compiler holds them in registers.  GPU median, grid on 4.3 to 3.5 ms and tetrahedral 3.5 to 3.1 ms; the answers are the same
(`tests/unit/passes/test_probegrid_glsl.py` against NumPy).  The p95 of the GPU time stays 17 to 19 ms: it is the capture of one probe, 11.5 to 12 ms, every 8th frame while the grid holds.

### Pass 9: the refresh of a held probe grid, drawn in slices

A held grid captured one probe every 8 frames, six faces and the read-back in one frame (11.5 to 14 ms against a frame of 8).  `ProbeUpdater.faces_per_frame` gives the faces
drawn in a frame: 6 while the grid fills, and once it holds, the share of six that `CAPTURE_BUDGET` (4 ms) holds at the cost of a capture, one at least.  `requestMirrorProbe(..., faces_per_serve=)`
draws that many faces a serve and the request finishes on its sixth; the radiance and depth are the same as a whole capture (`tests/unit/passes/test_mirror_probe_capture_gl.py`), the
cost the pass notes is the sum of the serves.  A first version sliced the fill too: the fill took 374 s against 145 s, since a frame of 7 ms of its own paid for one face.  Slicing only the held refresh leaves the fill at 130 to 142 s.

Kitchen, GL, 1080p, flint, `frame_bench.py scene --grids on,tetra --fill 400`, GPU idle 3 to 4 per cent:

| held grid | frame median | frame p95 | frame max | GPU p95 | fill |
|---|---|---|---|---|---|
| on, whole refresh | 8.45 | 20.64 | 28.9 | 17.6 | 142 s |
| on, sliced refresh | 9.21 | 12.77 | 14.6 | 8.9 | 130 s |
| tetra, whole refresh | 8.04 | 19.86 | 25.4 | 16.9 | 130 s |
| tetra, sliced refresh | 9.02 | 11.97 | 16.9 | 8.3 | 128 s |

The median rises because capture lands in 178 of 400 held frames instead of 85, each about a third as dear.  Frames over 16.6 ms in 400 held frames: 56 whole, 0 sliced (interval mean 15.56 to 11.22 ms, p95 28.95 to 14.44).
What the capture costs is Python per-face draw work (`shaderRenderOpaque` 5.7 ms of 8.7 for six faces and the main frame, `read_depth` 1.8); the fill is paced by it.  Capturing the six faces in one layered draw with depth is the way to a faster fill.

### Pass 9: the nearest lights of a scene with many lights

With `maximumLights` at or under the lights a scene holds, `FlatPass.sceneLamps` ordered every light by a per-light NumPy distance and a Python `sorted`, in three calls a frame
(`setupShaderLights` and two `shadowCandidates`), about 3000 small NumPy calls a frame in the hero town lane (994 lights).  `lightchoice.nearest_lamps` takes all the locations and
matrices at once, and the choice is kept for the frame by view, light revision and ceiling.  Lights without a place come first, as before
(`tests/unit/passes/test_light_choice.py::TestNearestLamps`, `tests/unit/passes/test_nearest_lights.py`).

Flint, GL, lane, 1080p pinned, `frame_bench.py ablate --cameras lane`, CPU ms: `lights-1` 25.3 to 11.7, `lights-4` 25.0 to 11.7, `lights-10` 12.0 to 11.8, baseline (8 lights) 12.4 to 12.1.
A cap under the lights a scene holds is now cheaper than no cap, which `maximumLights` documents.

### Pass 9: GL on NVIDIA, per-draw timing and the ablations of what is read

The GTX 1650 draws the fields camera on GL at 1080p in 72 ms of GPU (3060 Ti 12.5, flint 3.5) and the Vulkan frame of the same card in 5 ms.  The 1650's `ablate` rows leave lighting, shadows and the
screen effects at 0 to 23 per cent of the frame; `debug-albedo` (no lighting) is 75 ms and `no-taau` is 188 ms.  `bare` is 100 ms because it also draws at the full size, so it is compared with
`no-taau` (188): the changes it makes save 47 per cent of the full-size frame.  The GL `gpu` figure is a timestamp pair around `OnDraw`, so it includes any time the GPU waits for the CPU.

`frame_bench.py town --draws` puts a timestamp pair around each draw of the lit pass of the main view (`shapedraw` `draw_planned`, `draw_run`, `draw_own`, `Shape.Render`, instanced groups) and lists the
largest with triangles, share of the screen, maps and map memory, and the sum of the draws against the lit pass and the frame; the sum below the frame is GPU idle time.  `--top` sets how many are listed.  Every GL
report carries `gpu_memory` and `memory_start` (`GL_NVX_gpu_memory_info`: memory in use, evictions).  New ablations: `lod-bias+2`, `white-textures`, `hide-ground`, `hide-vegetation`,
`hide-ground-vegetation`, `hide-sky` (`FRAME_BENCH_HIDE`, `FRAME_BENCH_HIDE_SKY`, `FRAME_BENCH_WHITE_TEXTURES` in the worker's environment).  Tests: `tests/unit/tooling/test_frame_bench.py`.

What the town's materials read: every ground and building material has four map entries over three images of 1024 by 1024 (base colour, occlusion-roughness-metal read as both occlusion and metal-roughness, normal), 15.9 MiB of RGB8 with mips (the `MiB` column counts the shared image twice, 21.3), sampled
trilinear with no anisotropy (nothing sets `max_anisotropy`, so the engine never asks for it), with the base colour decoded from sRGB in the shader.  Foliage materials have one map of 0.3 to 1.3 MiB.
The images are JPEG sources uploaded as `RGB8_UNORM`, with no block compression on GL.

Flint, GL, 1080p, GPU idle, `ablate` (GPU ms, difference from baseline):

| camera | baseline | lod-bias+2 | white-textures | hide-ground | hide-vegetation | hide-ground-vegetation | hide-sky |
|---|---|---|---|---|---|---|---|
| fields | 3.5 | 3.4 (-4%) | 2.7 (-23%) | 3.3 (-6%) | 1.6 (-54%) | 1.4 (-59%) | 3.5 (0) |
| lane | 5.6 | 5.3 (-5%) | 5.2 (-7%) | 5.6 (0) | 5.3 (-6%) | 5.2 (-7%) | 5.6 (0) |

The fields frame on flint is half foliage (alpha-tested leaf and card draws, most with a mesh box over the whole screen) and a fifth texture reads.  The lane frame is geometry: 438 draws sum to 4.7 ms of the
lit pass's 4.9 ms, and the three largest (one 198k-triangle `oak_dark` mesh, `plaster_ochre`, `plaster_worn`, each with a box over the whole screen) are 2.6 ms of it.  The ring is 309 draws, 4.1 of 4.2 ms.


### Pass 9: the hero town bake on another machine

The Windows worker's bake of 6b63a0a had 204 files and 602,216,269 bytes.  Three causes, found by baking on flint with each input taken away (one bake is 82 s):

- The four grass cards of the meadow come from `$OPENGLCONTEXT_TOWNS_TREES`, or the forest demo's assets; with neither the bake has no grass and says nothing.  A flint bake with an empty trees folder is 204 files, 602,220,741 bytes, with the same seven tiles smaller (`deep-road` 17.7 MB against 25.1, `road`, `land`, `fields-*`) as on Windows.  A trees folder of just the four cards gives the 208-file town.  `towns-grass-cards.tar` carries them.  openglcontext-towns 4b26768 makes `slice` refuse to run without them.
- `atomicfiles.write_text` wrote text mode, so Windows had CRLF in `tileset.json` (477 lines: 7,517 + 477 = 7,994) and `cameras.json` (157 lines: 1,376 + 157 = 1,533).  Engine b7a71745 writes the bytes.
- The plants folder and the component cache are not inputs of the slice (bakes without them are byte-identical).

Not yet explained: `flame_sheet.png` and a few small files that differed on Windows beyond these.

### Pass 9: GL crowd shadows, point-light cubes

Flint, GL 1080p, ladder on, crowd street, CPU ms per frame (`tests/helpers/_crowd_street_harness.py gl N`, 60 frames, GPU quiet):

| figures | start | cube faces cut from the reach set | layered cube draw |
|---:|---:|---:|---:|
| 100 | 19.7 | 19.0 | 18.4 |
| 200 | 29.0 | 29.0 | 28.3 |
| 400 | 52.8 | 51.6 | 48.1 |

Shadow maps are 10.3 / 15.4 / 32.2 ms at the start and 8.8 / 15.0 / 27.7 ms after. Vulkan does not use this path.

What changed:

- A point light with a radius cuts every face from the casters inside its radius (`_ReachState.records`), not from the frame's pool. Their boxes are derived from the pool's boxes (`_CasterBoxes.subset`), so no box is rebuilt for a reach set. A face that sees no caster draws nothing; the full-list fallback of `_cullOccluders` drew every caster into it.
- `_castersWithin` keeps its decision as one boolean array.
- The instanced casters of that set are drawn into all six faces by one instanced draw (`shadow_depth.vert` with `SHADOW_LAYERS`: copy `i` of an instance goes to layer `base + i` through `gl_Layer`, `shadowViews[6]` holding the face views). Capability `vertex_layer` (4.6, `ARB_shader_viewport_layer_array`, `AMD_vertex_shader_layer`), option `layeredCubeShadows` (`OPENGLCONTEXT_LAYERED_CUBE_SHADOWS`, on). The casters that are not instanced stay face by face. A driver that will not attach all six layers to one pass returns to the per-face draw for good.
- Joint bases of a cut group are rows of an array made once for its master group; `group_has_sets` tells a group once.
- The crowd harness takes `detail=1` to time the shadow methods.

Equality: `tests/unit/passes/test_layered_cube_shadows_gl.py` reads the cube back both ways and compares every texel (llvmpipe: identical; a face mapping reversed in the shader fails it).

Not done. The vertex stage runs every instance for all six faces, so a GPU bound on vertices (the GTX 1650 on GL) may lose what the CPU gains; the option is the switch for the A/B. At 400 figures the 28 ms of shadow work is per-record Python over about 2,000 casters: `_refreshCasterData` 5.1, `_depthGrouping` 4.7, `_visibleCasters` 2.8, the cascade placement and draws 14.9 (4 cascades by about 25 groups). The next lever is the caster table as columns (one array per frame for transform, volume, group and row) so that the grouping, culling and placement of every cascade and cube are array operations, or those loops in the Rust core.


### Pass 9: the alpha test as a part of the lit program

The 1650 GL ablations put 49 of 63 ms of the fields frame in tree leaf and card draws, and `no-discard` and `flat-shader` (`frame_bench ablate`) take the discard and the shading out of the lit shader to say which of them the cost follows. On flint they are 3.5 to 2.4 ms and 2.2 ms (fields), 5.6 to 5.0 and 3.0 ms (lane). A shader holding a `discard` writes its depth after the shader runs on most drivers, so the hardware cannot reject a hidden fragment before shading it, and every opaque shape pays that for the cutouts' sake.

What changed:

- `alpha-test` is a part of the lit program (`SHADER_FEATURES`, `USE_ALPHA_TEST`, `PBR_OPTIONAL_FEATURES`). Without it `pbr.frag` has no `discard` for the alpha mask and `_fill_inc.glsl` none for a hatch.
- A shape needs it when its appearance is alpha-masked (`appearance_alpha` answers `MASK`) or has fill properties. `shaderFeatures=auto` draws every other shape with a variant without it; a fixed program (`all`, `none`, a list) always has it.
- The needs of an appearance now follow `alphaMode` and `fillProperties` as well as the material and texture.

Tests: `tests/unit/passes/test_shader_feature_needs.py` (the needs and their memo), `tests/unit/passes/test_shader_variants.py` `TestTheAlphaTestIsAPartOfTheVariant` (opaque scene compiles no variant with the part, a cutout does, `auto` and `all` draw the same holes, a fixed program has it). With the need removed from `compute_needs`, the cutout tests and the needs tests fail.

Flint does not show a gain; the acceptance is `ablate --ablations baseline,no-discard` on the 1650 and the 3060 Ti: the opaque draws of the lane (plaster, stone) should move to the `no-discard` time. The foliage draws stay alpha-tested, so their cost is the next measurement (`--draws` fragment counts against flint, and the alpha-tested prepass that `depthPrepass` does not yet draw).

### Pass 9: the triangle budget of the Vulkan lane, and what bounds it

The GTX 1650's Vulkan lane draws 2.6 million triangles in 49 draws of 599 records: the depth prepass 4.0 ms and the lit pass 7.7 ms.  The prepass reads the lit vertex layout and runs `vertex_main`, the lit pass tests `LESS_EQUAL` against the prepass depth, cutouts are in the prepass (`CUTOUT_ENTRY`), and each pixel is shaded once.  Two passes of 2.6 million triangles at about two clocks a triangle for setup and cull is the 4.0 ms of the prepass, so the frame is bound by the triangle count, not by the pixel count or the fetch (2.6 million triangles of 1.5 million vertices of 48 bytes is 72 MB a pass, 0.6 ms of the card's bandwidth).

What the lane draws, from the baked town's glTF (`scripts/triangle_budget.py --town DIR --camera lane --skip tavern`: every triangle of the 16 tiles with LODs, placed by its node matrices, against the lane camera at 60 degrees vertical, 1920 by 1080):

| | triangles |
|---|---:|
| in the tiles whose boxes the frustum touches | 2,595,852 |
| inside the frustum | 2,134,034 |
| of those, facing the camera | 1,081,979 |
| facing the camera, under 1 pixel of projected area | 601,739 (56%) |
| facing the camera, under 4 pixels | 832,311 (77%) |
| inside the frustum at 0 to 80 m | 489,945 |
| inside the frustum beyond 80 m | 1,644,089 (median 0.25 to 0.7 pixels squared) |

The ring camera is the same shape: 2.29 million submitted, 1.50 million in the frustum, 0.75 million facing, 75% of those under 4 pixels.

Why the engine draws them all: the bake emits 17 flat tiles (`ADD`, geometric error 0) whose geometry is one joined mesh a material (`lane.glb`: 36 meshes for 483,111 triangles; the three ring tiles about 31 meshes each for 360,000 to 414,000), so the box of a mesh is the box of its tile, a mesh is never outside the frustum while its tile is inside it, and `levelchoice` has no level to choose (only `tavern.glb` holds `MSFT_lod` nodes, 382 of them).  The static store's frustum cull and the multi-draw records work on those boxes.

What follows from it:

- Cluster culling by frustum is worth 18% of the triangles (2.60 to 2.13 million) and back-face cones another 50% of what is left, which the hardware already discards at a part of the cost of a drawn triangle.  Occlusion by a depth pyramid of the frame before is the larger part for a street, and the branch that measured it on GL (`draw-cost-occlusion`) found the copy, reduction and readback cost what they saved; on Vulkan the cull is a compute pass writing the indirect records with no readback, which changes that sum, and needs the cluster table, the pyramid, the compute pass and a conservative test against camera motion.  It is several weeks of work; the margin a moving camera needs can show as popping at the edge of what is hidden, and the saving, the hidden share of the triangles, is not known until measured.
- Level of detail is worth three quarters of the triangles by arithmetic: 77% of the facing triangles are under 4 pixels of area, and 1.64 of the 2.13 million in the frustum are beyond 80 m.  A level whose triangles are 4 pixels or more at the distance it is chosen for holds about a tenth of them there.  Counting the beyond-80 m share at a tenth and the rest as drawn, the lane's 2.6 million become about 0.8 million, and both passes follow: the prepass 4.0 to about 1.3 ms and the lit pass 7.7 to about 3 ms (the lit pass keeps its pixel cost).  That is 7 to 8 ms of the 1650's frame, from data the engine already draws (`LOD` nodes, `MSFT_lod`, `levelchoice`) and a reducer that exists (`opengl_decimate`, `MESH-DECIMATION.md`).
- The bake should emit chunks, not joined tiles: each material's mesh cut by space into pieces of 8 to 20 thousand triangles (a building, or a cell of 16 to 24 m), each piece an `MSFT_lod` node with its full level and two reductions from `opengl_decimate` (a quarter and a sixteenth of the triangles, error bounded in screen pixels at the distance each level is chosen for), with the screen coverage thresholds in the node's `extras.MSFT_screencoverage` as `tavern.glb` has them, and the distant ring and horizon tiles emitted as `REPLACE` children of a root with a geometric error so that the streamer loads the coarse tile first.  The boxes of chunks then cull, the levels choose, and the records stay few because a material's chunks of one level still join into one multi-draw.
- What the engine can do before the bake changes: a loader option that cuts a joined glTF mesh into chunks and builds the levels at load (`opengl_decimate` is already a dependency of the LOD work), so that an existing bake draws the same.  That is the same work as the bake's, moved to load time and paid once per tile on the upload thread; it is the way for a game's own large merged meshes too.

Not done here: none of the above is built.  The prepass could take a position-only entry (`depth_vertex`) in place of `vertex_main` with its normal, tangent and colour outputs; a pipeline with no fragment stage has no consumer for those outputs, so the gain is expected to be small, and a card has to show the vertex stage in the prepass before it is worth a pipeline key.

### Pass 9: the alpha-masked surfaces in the GL depth pre-pass

The 1650's GL ablations (fields, GPU ms): baseline 74.5, no-discard 28.0, flat-shader 12.3, `prepass` 74.7.  The pre-pass drew only the surfaces that write every fragment they cover, so the foliage (46 of the 62 ms of the lit shader) was not in it, and a covered leaf or card ran the lit fragment shader to its alpha test and past it.

What changed:

- The pre-pass has a second step for the alpha-masked shapes (`DepthPrepassMixin.renderCutoutDepth`). Each shape is drawn by `Shape.Render` as the lit pass draws it, with a variant of the lit program whose fragment stage ends after the alpha test (`USE_CUTOUT_DEPTH`, the `cutout-depth` part), colours masked off and the pre-pass's polygon offset. The variants hold only the parts that decide a fragment's alpha (`CUTOUT_ALPHA_PARTS`: the alpha test, texture layers, extension maps), so a scene has a handful of them (`variantdraw.CutoutDepthSelection`).
- The lit pass is unchanged and keeps its alpha test: a masked fragment that survives is nearer than the offset depth the step wrote, a covered one is rejected by the depth test, and a hole that is nearer than what is behind it runs the colour read and is discarded.
- Option `depthPrepassCutouts` (`OPENGLCONTEXT_DEPTH_PREPASS_CUTOUTS`, on), effective where `depthPrepass` is on (off by default on GL). Four or more masked shapes; automatic `shaderFeatures` only; members of instanced groups, waving and skinned shapes and those with a program of their own stay with the lit pass.
- `frame_bench ablate` has `prepass-no-cutouts`.

Equality: `tests/unit/passes/test_depth_prepass.py` draws a scene of masked cards with and without the step and compares every pixel (llvmpipe: identical), and checks that a variant ending after the alpha test was compiled; with the step disabled the test fails.

Flint (Radeon 8060S, GL 1080p pinned, fields, GPU ms; the machine was shared with other jobs, so the lane's rows are not kept): baseline 3.5, `prepass-no-cutouts` 3.4, `prepass` 2.7. The step costs 0.08 ms of GPU in the lane (61 masked records, 214,000 triangles) against 0.99 ms for the opaque step.

Acceptance is on the 1650 and the 3060 Ti: `ablate --ablations baseline,prepass-no-cutouts,prepass` on fields and lane. The step is not on by default because the pre-pass is not: `prepass` shows whether the whole option pays on a card.

### Pass 9: the opaque depth copy as a depth blit

Volumes and order-independent transparency read the opaque depth as a texture, and `OpaqueDepth.capture` made it with `glCopyTexSubImage2D` into a `DEPTH24` texture: 2.8 ms of CPU in `copy_from_framebuffer` on the 3060 Ti and 6.7 ms of GPU for `opaqueDepth` on the 1650's lane. The copy was already on the GPU; its cost is the driver's path for a texture copy from a depth buffer, which converts formats where the two differ.

What changed:

- `Target.depth_format()` reads the format of the bound depth from its attachment (`DEPTH16`, `DEPTH24`, `DEPTH24_STENCIL8`, `DEPTH32_FLOAT`, or None).
- `OpaqueDepth` makes its texture at the first capture in that format and copies with `glBlitFramebuffer` into a target around the texture (`Target.blit(..., color=False, depth=True)`). A format no texture holds, or `opaqueDepthBlit` off (`OPENGLCONTEXT_OPAQUE_DEPTH_BLIT`, on), keeps the `glCopyTexSubImage2D` path into `DEPTH24`. A source of another format than the last capture's makes the texture again.
- `frame_bench ablate` has `opaque-depth-copy`, which restores the copy.

Tests (`tests/unit/passes/test_opaque_depth_copy.py`): a ramp of depth values blitted from `DEPTH24` and `DEPTH32_FLOAT` targets equals the copy of it; a capture calls no `glReadPixels`, `glGetTexImage`, `glFinish`, `glGetBufferSubData` or `glCopyTexSubImage2D`; a second capture makes no texture or target; a frame with a volume behind an opaque box draws within one level of 255 of the frame the copy draws. With the blit disabled in `capture` five of them fail.

Not measured: flint's `opaqueDepth` stamp is 0.011 ms (Radeon 8060S), so there is nothing to gain there, and the machine was loaded (load average 11) during the check. Acceptance is on the 1650 and the 3060 Ti: `frame_bench ablate --cameras lane --ablations baseline,opaque-depth-copy`, with `--passes` for the `opaqueDepth` stamp. If the blit does not pay on a card, the ablation shows it and `opaqueDepthBlit` is the switch.

### Pass 9: the 1650 ablations, Vulkan call cost and the field set path

GTX 1650 Max-Q at 1080p, GL, `frame_bench ablate`, GPU ms at the `fields` and `lane` cameras (baseline 71.27 and 65.61):

| variant | fields | lane |
| --- | --- | --- |
| prepass | 50.37 | 61.44 |
| prepass-no-cutouts | 70.64 | 55.30 |
| no-discard | 30.78 | 64.11 |
| flat-shader | 12.14 | 37.65 |
| no-normal-map | 69.20 | 62.32 |
| no-metal-rough-map | 71.86 | 64.85 |
| no-occlusion-map | 70.09 | 65.44 |
| no-emissive-map | 74.44 | 64.47 |
| no-pbr-maps | 70.31 | 60.72 |
| no-shadows | 58.26 | 56.91 |
| no-ibl | 63.64 | 63.17 |
| lights-1 | 71.18 | 46.55 |
| features-all | 110.45 | 91.65 |

- The lit fragment cost of the leaf cards bounds `fields` (flat shader 12 ms against 71 ms); the maps are 4 to 5 ms together at the lane, the normal map 3.3 of them.
- A cutout prepass takes `fields` from 71 to 50 ms and costs the lane 6 ms more than the plain prepass; the NVIDIA default waits on the 3060 Ti.
- The opaque depth blit saves 6.4 ms of 57.9 (11 per cent) on the lane.
- A light cap of 1 saves 19 ms at the lane; shadows 12 to 14 ms.

`frame_bench ablate --passes` stamps each variant and prints the passes and stages after the table (it printed none before; `tests/unit/tooling/test_frame_bench.py`).

Vulkan call cost. A profiled run on the 1650 had `ctypes_impl.py __call__` as the largest own time: about 20.4k calls for 90 frames, a call 38 us profiled and 1.3 to 3.2 us unprofiled, against 0.35 to 0.6 us through `OpenGL_accelerate.vkdispatch`. The 1650 ran the ctypes binding because its PyOpenGL-accelerate was built for another PyOpenGL version. On flint at ten figures the ctypes binding costs 1.5 ms of CPU and 1.9 ms of frame time over the C one. `OpenGL._vk.unavailable_reason()` says why the C binding was not chosen. The ctypes binding now makes each command's function object once per table and takes plain numbers and handles without conversion (PyOpenGL `vk-callplan`, 06742fb1): SetLineWidth 1.89 to 1.30 us, SetStencilReference 2.35 to 1.42, SetViewport 3.28 to 2.43, SetScissor 2.85 to 1.99, PushConstants 4.48 to 3.19.

Vulkan calls per frame (flint, ten figures, 100 frames): 426.8 in all, of them `vkCmdPipelineBarrier` 104.6, `vkCmdBindDescriptorSets` 38.7, `vkCmdBeginRendering`, `vkCmdSetViewport`, `vkCmdSetScissor`, `vkCmdSetFragmentShadingRateKHR` and `vkCmdEndRendering` 28.6 each, `vkCmdBindPipeline` 26.7, `vkCmdDraw` 17, `vkCmdDispatch` 9.7, `vkCmdCopyBuffer` 6. About 230 a frame remain in steady state. Through the C binding a call is 0.6 us, so the 230 are 0.14 ms; the Python in `device.render_pass` around them costs more than the calls, and batching them in the Rust core is not worth a second recording path.

Field set path (pyvrml97 `fieldset-perf`, d93855b): a flat tuple or list of numbers set on a vector field is read without flattening, and a clear prunes the holder list only when a holder has gone. A field set of 4.1 to 4.3 us is 3.4 to 3.5 us. A first profile put a set at 37 us because cProfile inflates Python-heavy functions about eight times; unprofiled a crowd figure costs 17 us for update and draw together. Vulkan crowd at 1080p, unprofiled draw CPU ms: 10 figures 4.0, 100 figures 5.2, 400 figures 10.9. The `place_moved` path is 4.3 us a figure and stays as it is.


## 2026-12-20: pass 10, the lit shader's parts, per-light shadow reads, the prepass choice

Branch `vk-spike-perf10` from `vk-spike-perf9` c61d4769. The goal is the GL path under 16.6 ms on the GTX 1650 Max-Q, then the RTX 3060 Ti and the Radeon 8060S. Worker runs (messages 79 and after
on `frame-perf`) were not back when this was written; the numbers below are flint's, taken with the GPU quiet and used as relative checks.

### What landed

- Lit shader parts: `extension-lobes` (iridescence, anisotropy, retroreflection, diffuse transmission, absorbing volumes), `phong` (a non-PBR material with a diffuse colour), `water`
  (a geometry's wave style) and `zone-loops` (the loops over a zone's layers, present when the frame has zones). A variant without a part has its factors as constants. Flint fields, GPU: baseline
  3.13 ms, `features-all` 4.22 ms, so the lean variants save about 26 per cent against a program with every part.
- Shadow maps are read per light inside the light loop (`shadowOfLight`), for fragments the light reaches and faces. `eager-shadows` (every slot read before the loop) and baseline read 2.86 and 3.13 ms
  on flint fields, equal within the noise of the runs. `no-shadow-reads` reads 2.28 ms, so the reads cost about 0.8 ms (26 per cent) of that frame. `tests/unit/passes/test_lazy_shadows.py` holds the frames identical.
- The clustered light walk tests a light's reach in grid units before the eye-space transform (`tests/unit/passes/test_light_reach.py`). Flint lane GPU, `benchP` (before) against `benchH` (after):
  4.64 and 4.61 ms. The lane on flint is bound by the stages before the normal (3.2 of 4.5 ms) and the lights cost about 0.6 ms, so a change in the walk does not show there; the 1650's lane has
  19 ms in the lights (`lights-1`), where it can.
- `depthPrepassAuto` (`OPENGLCONTEXT_DEPTH_PREPASS_AUTO`, off by default): a frame is drawn with no prepass, the opaque prepass and the cutout prepass in turn, each for blocks of frames, timed
  by CPU and GPU, and the cheapest by the larger of the two is kept for 900 frames (`passes/trialchoice.py`). Flint fields: costs off 2.30, opaque 2.12, cutouts 2.99 ms; it chooses `opaque`.
- Bench: stage-ending and constant edits of the lit shader (`end-*`, `const-*`, `no-zone-probes`, `no-shadow-reads`, `eager-shadows`, `shadow-1tap`, `lights-walk`), `prepass-auto`, `gap A > B` and
  `unstamped` rows with `--passes`, ten more GL stage stamps, and `FRAME_BENCH_PROFILE=N`.

### Findings

- 3060 Ti (Caramon, ablate3, GL 1080p): fields baseline 12.4 ms GPU, `flat-shader` 5.2, `no-discard` 5.8, `prepass` 12.9; lane 23.6, 16.3, 19.5 and 23.3. The prepass gains nothing there.
  `plan_run` runs three times a frame at 0.19 ms (0.58 ms a frame) in the lane and is rebuilt every frame.
- Flint fields, CPU: the cutout prepass costs 16.9 ms of CPU a frame against 11.3 without cutouts (profiled runs). The profile shows the added time in `dict.get`, `getattr`, `isinstance`,
  `draw_elements` (169 against 132 calls) and the matrix and uniform setters: the cutout step draws each shape through `Shape.Render`, which makes about 37 draws at ~150 us of Python each.
  The GPU gain is 0.1 to 0.3 ms.
- Flint lane GPU (older tree): the stages before the normal cost 3.2 ms of 4.5, `end-normal` 3.39, `end-lights` 3.82, `end-ambient` 4.04, `end-compose` 4.17.

### Open

- The cutout prepass draws through `Shape.Render`. Drawing it from records (`plan_run` and `draw_planned`) needs the plan memo of a `ShapeDraw`, which holds one program's fit, to hold the
  cutout variant's as well; with one slot the lit pass and the cutout step replace each other's plan every frame.
- The NVIDIA default for `depthPrepass`, `depthPrepassCutouts` and `depthPrepassAuto` waits for the 1650 and 3060 Ti rows of Run 1; it stays off until all three machines have numbers.
- Whether the 1650's `const-all` and `no-zone-probes` savings justify parts for the specular-glossiness, baked-light, volume-scatter and lightmap modes.
- Whether `gap` rows name the 9.5 ms of unstamped lane GPU time on the 1650 (Run 2).
- A pixel-changing cheap lit variant for small or distant shapes, and a cheaper shadow filter (edge detection or fewer taps), both off by default.
- `trialchoice.py` is not in the passes map of `CLAUDE.md` in the main checkout.


## 2026-12-20: pass 11, the vertex-lit class, light lists by draw, the plan of a run

Branch `vk-spike-perf11` from `vk-spike-perf10` 642c6d98 (which holds `vk-spike-herolod`). Numbers are flint's (Radeon 8060S, GL, 1920x1080, GPU quiet, `flock /tmp/gpu.lock`); the 1650 and 3060 Ti rows are requested
on `frame-perf` and not back when this was written.

### What landed

- `vertex-lit` part of the lit program (`docs/renderpasses.rst#vertex-lit`): the light walk, one shadow read per shadowed light and the image-based diffuse term evaluated in `pbr.vert`, interpolated, and
  multiplied by the base colour in `pbr.frag` after the alpha test; the emissive term, baked occlusion and fog stay per fragment. No specular, normal map or metallic-roughness map. Off by default.
  Chosen by `PhysicalMaterial.lighting` (`auto`, `vertex`, `pixel`) and `ContextDefinition.vertexLighting` (`off`, `cutouts`, `all`; `OPENGLCONTEXT_VERTEX_LIGHTING`). A frame with zones or a probe grid
  leaves the context rule to the pixel. The shared parts moved into includes: `attenuationAt` and `spotAttenuation` (`_lights_inc.glsl`), `envColor` (`_envsky_inc.glsl`) and the shadow macros of `_shadow_inc.glsl`.
- Settled software-GL frames, `cutouts` against `off`, 160x120 scene of four cards, a floor and one light: sun mean difference 0.3 of 255, point light 1.6 (1 per cent of pixels differ by more than 48; the pixels
  are a card turned to catch the lamp at a grazing angle, which loses the specular glare). `tests/unit/scenegraph/test_vertex_lit.py` holds the bounds, the shadow of a wall on a card, diffuse transmission from behind and a scene with listed lights.
- Bench: `vertex-lit-cutouts` and `vertex-lit-all` ablations; `light_grid` in a report (cell side, buckets, lights per bucket).
- `plan_run` keeps the plan of a run while the shapes, their facing, their levels, the program variants and the state of the shapes hold (`shapedraw._RunPlan`, `tests/unit/passes/test_plan_run_memo.py`).

### Numbers (flint)

- Fields, per-draw GPU (`--draws`), `off` against `cutouts`: oak_3_leaves 0.191 to 0.136 ms (3.22 M fragments), the second oak_3_leaves draw 0.162 to 0.073, maple_2 leaves 0.126 to 0.048, spruce_3 card
  0.117 to 0.072, spruce_2 card 0.074 to 0.044, red_maple_3 leaves 0.087 to 0.038. Lit pass 2.3 to 1.9 ms, frame GPU 2.8 to 2.4 (`ablate`: baseline 2.8, `vertex-lit-cutouts` 2.5, 2.4 in another pair).
  Flint draws these cards at 0.1 ns a fragment, so the saving is 0.4 ms; a GPU whose fragment cost is higher gains in proportion to the fragments.
- Lane GPU: baseline 4.2 to 4.4, `vertex-lit-cutouts` 4.7 (+0.3 to +0.5): its cutout draws are small (`clump_leaf_light` 10.8 k fragments) and take a vertex cost. `vertex-lit-all` is 8.2 to 8.9 (+3.8 to +4.7): the
  buildings have 1 to 4 fragments a triangle (oak_dark 197,640 triangles, 466 k fragments), so a vertex is shaded about as often as a fragment, and the vertex stage walks the lights and reads shadow
  maps. `all` suits draws with many fragments for each vertex; a draw of small triangles is lit by the pixel.
- Fields with `all`: 2.3 to 2.5 against 2.8 (the ground and crops are large faces with few triangles).

### Light lists by draw

- The lane lists lights in a grid of 2.5 m cells: 9,282 buckets that list a light, 8.15 lights a bucket on average (median 6, p95 25, max 51) and 9 lights every fragment walks. The fields: 5,784 buckets, mean 3.03, max 17.
- A list by draw (every light whose reach meets the draw's bound) holds the lights of a volume at least the draw's size plus two reaches across; a bucket's holds those of a 2.5 m cell plus two reaches.
  For a building 12 m across with 5 m reaches the ratio of volumes is ((12 + 10) / (2.5 + 10))^3, 5.4, so a per-draw list holds about 44 lights where a cell lists 8. A conservative list by draw is longer than the cell's for
  any draw larger than a cell, and the lane's costly draws are the buildings (`plaster_ochre`, `oak_dark`, `plaster_worn`: 1.6 of the 3.3 ms in draws). It is shorter only for a draw of a cell's size or less (a prop, a card), which skips
  the header fetch and could read its lights from a uniform array.
- The loop count is per fragment, from the header of the fragment's cell; neighbouring fragments share a cell, so the count is uniform over a warp except at cell edges.
- `lights-1` on the 1650 saves 19 ms for about 17 iterations a fragment (8 listed, 9 everywhere) against flint's 0.5 ms: 1.1 ms an iteration against 0.03. An ALU cost would not differ by 35 times, so the 1650's cost is the dependent
  texel fetches of an iteration (entry, then the record) or the registers the loop holds. `lights-4` and `lights-10` on the 1650 give the cost by iteration; `end-lights` against `end-normal` there gives the loop.

### The plan of a run

- `plan_run` was called three times a frame: the opaque run (446 shapes) and two runs of transparent shapes that draw themselves (about 5 shapes each). A profiled lane frame: 0.563 ms in `plan_run` itself, `draw_of` 0.117 (456 calls),
  `has_state` 0.082 (575 calls); nearly all of it was the opaque run's loop at about 1.2 us a shape under the profiler.
- With the plan kept: `plan_run` and `draw_of` drop out of the profile's 60 largest. Lane CPU 11.3 to 11.6 ms against 11.7 to 12.2, fields 4.3 to 4.4 against 4.5 to 4.6. The comparison is `O(shapes)` in C
  (a list of weak references against the run's shapes, the facings and the levels); a heavier scene keeps its per-shape cost out of the plan.

### Open

- A shape's vertex-lit variant is a program of its own; the lane's +0.3 ms for `cutouts` may be that program's switch. A per-draw estimate of fragments a vertex (from the bound and the screen) would let `cutouts` leave the small ones to the pixel.
- The 1650 and 3060 Ti rows: `vertex-lit-cutouts` and `vertex-lit-all` for fields and lane, `lights-1`, `lights-4`, `lights-10`, and `--draws --top 14` for the fragment cost of the leaf cards.
- The cutout prepass still draws through `Shape.Render`.


### Follow-up: the 1650 lane, shadow reads, the stamps

Pass 10 rows from the 1650 (GL 1080p pinned, 4a01a0e2): fields GPU 23.7 ms, lane 37.6. `eager-shadows` 20.8 on fields and 36.9 on the lane; `no-shadow-reads` 16.0 and 33.8; `shadow-1tap` 21.2 and 36.7;
`end-normal` 11.6 and 32.1. The flint rows for the same edits: fields baseline 2.6, `eager-shadows` 2.6, `lazy-shadows` 2.7, `shadow-1tap` 2.5, `no-shadow-reads` 2.4; lane 4.5, 4.4, 4.4, 4.4, 4.3.

- Shadow read order: `ContextDefinition.shadowReads` (`OPENGLCONTEXT_SHADOW_READS`: `auto`, `lazy`, `eager`). `auto` is `eager` on an NVIDIA driver (`GL_VENDOR`) and `lazy` elsewhere, from the 1650 fields row (-2.9 ms) and
  flint's equal rows. The order is a compile-time define, `SHADOW_READS_EAGER`; the 3060 Ti has not been measured. A uniform choosing the order in one program was measured on flint: fields GPU 5.8 ms for
  the lazy value and 6.2 for the eager one against 2.6, so the arms are two programs and a trial choice between them would recompile every variant per arm. `shadow_read_order` in `passes/shadowmixin.py` is the policy.
- What a frame reads: the fields frame has one slot, the sun with 4 cascades of 2048 texels, a hard filter (9 taps); the lane has the sun and two point-light cubes (`shadows` in the report). On the 1650 the fields
  frame spends 7.7 ms of 23.7 on that one slot's reads: 2.5 ms of it is the taps (`shadow-1tap`), 2.9 is the order (`eager-shadows`), and about 5 ms remains after one tap, which is the cascade choice, the matrix,
  the bias lookup and the first fetch. `pcfArray` now writes the 3x3 kernel (every hard shadow) in constant loops (`PCF_UNROLL_3X3`), pixel-identical to the variable loop; flint fields 2.5 against 2.7 for
  `pcf-loop`, lane equal. The 1650 rows for `pcf-loop`, `eager-shadows` with it, and `shadow-cascade-0` (the finest cascade for every fragment, which leaves out the cascade choice and spreads the reads over one map) are requested.
- The stamps. A driver that holds commands until a batch is full (NVIDIA on Windows) executes a timestamp when its batch is sent. `beginMotion` makes no GL call (it stores matrices and the joint palette for later
  uniforms), so its 10.9 ms span on the lane and 5.5 on fields is the CPU time until the next batch was sent, and `gap frame start > prepareViews` (5.0 and 1.5) is the CPU time of the prelude of `OnDraw`
  plus the start of `prepareViews` until the first send. Both rise with the CPU work between (`prepass` 18.8 and 9.7 for `beginMotion`) and not with the GPU work, and flint, whose driver sends at flush, reads 0.005 and 0.053.
  The sum of the lane's stamps (renderViewShader 17.0, `_end_bloom` 3.0, applyScreenSpace 0.6) is 20.6 ms; the other 16 of the 36.2 is the GPU waiting for the CPU. The frame draws 28 ms of main-thread time
  on that host (`draw` 25.5 to 31.6 across the rows, 2.4 times flint's 11.4), so the lane on the 1650 is CPU-bound if the stamps read as above, its `gpu` column then includes the wait, and `rasterizer-discard` tests it. Fields is GPU-bound: `draw` is 8.4 to 10 ms in every row
  while its GPU time varies from 11.6 to 85.
- `frame_bench` has `FRAME_BENCH_STAMP_SYNC` (`flush` sends the commands at each stamp, `finish` also waits for the GPU at each stage boundary; the `stamps-flush` and `stamps-finish` ablations), the
  `rasterizer-discard` ablation (the opaque draws with `GL_RASTERIZER_DISCARD`: a frame that keeps its length is bound by the CPU), CPU stages for the calls before `prepareViews` and for `frame start > prepareViews`, and
  `shadows` in the report. Flint under those: lane `rasterizer-discard` GPU 4.1 against 4.5, so on flint the lane's GPU time is the vertex and draw front end and not the fragments. With `flush` or `finish` a stage's span is at
  least the CPU time that issues it (opaque 7.7 and 8.0 against 3.4 unstamped, the issue time being 4.7 ms), so the spans of a CPU-bound frame are not each stage's GPU work.
- Open: the 1650 rows for `stamps-flush`, `stamps-finish` and `rasterizer-discard` (requested, patch `stampsync-on-pass11.diff`); if `rasterizer-discard` leaves the lane at 28 to 30 ms the lane's work on that host is the
  main thread's: `renderViewShader` 20.2 ms of CPU (opaque 14.2, transparent 4.2), `prepareViews` 2.6, `_end_bloom` 2.0, `setupViewLighting` 1.4, `applyScreenSpace` 1.1, `renderFrameShadows` 1.1, `setupShaderLights` 0.8.

## 2026-12-20: pass 12, the shapes pass 8 to 11 slowed, and static meshes on Vulkan

Branch `vk-spike-perf12` from `vk-spike-perf11` e83d97f2 with `audit-driver` merged. The audit that started it drew the scenes of `scripts/scene_sweep.py` with BASE `632eb1d4` and HEAD `642c6d98`
(flint, Radeon 8060S, GL, 1920x1080, ladder pinned, alternating repeats) and found six shapes slower than BASE. Medians of 5 repeats, frame ms, `--settle 3 --seconds 3`.

### Numbers (flint, GL)

| Scene | BASE | HEAD 642c6d98 | pass 12 |
|---|---|---|---|
| `tiny/cube` | 0.597 | 0.623 | 0.602 |
| `shadows/spot4` | 1.422 | 2.179 | 1.204 |
| `screen/ao` | 1.081 | 1.208 | 1.101 |
| `screen/all` | 1.706 | 1.713 | 1.744 |
| `lights/point16` | 1.348 | 1.630 | 1.630 |
| `lights/point64` | 1.378 | 3.911 | 3.887 |
| `lights/spot64` | 1.420 | 3.971 | 3.682 |
| `lights/point64-near` | 1.295 | 1.070 | 0.991 |
| `unique/u1000` (GL, 3 repeats) | 5.946 | 5.014 | 4.177 |
| `materials/tex1000` (GL) | 3.792 | 3.394 | 3.102 |
| `shadows/point4-moving100` | 16.93 | 9.86 | 9.90 |
| `particles/e50` | 9.90 | 1.651 | 1.638 |
| `overdraw/opaque16` | 5.385 | 3.390 | 3.275 |
| `reflections/scene-probe-grid` (fill, `--settle 3`) | 0.870 (no such option) | 10.77 | 10.50 |
| `reflections/scene-probe-grid` (`--settle 40`) | | | 2.33 |
| `unique/u1000` Vulkan | | 8.30 | 8.20 |
| `unique/u1000-static` Vulkan | | 8.35 | 0.768 |
| `materials/tex1000` Vulkan | | 3.87 | 3.85 |
| `materials/tex1000-static` Vulkan | | 3.87 | 0.695 |

BASE has no Vulkan renderer, so the Vulkan rows have no BASE.

### What landed

- Spot-light shadows: `ShadowMapMixin._castersInCone` holds the casters of a cone, the view and projection of its map and the reach state, under the key of the light's position, direction, cone and reach,
  while the casters and the light hold (`_heldReaches`, the same validation as the point light's). A still frame of 4 spots over 24 casters makes no `_casterEntries`, `_castersWithin`, `_ReachState` or
  `_spotViewProjection` call; moving one caster makes one `_castersWithin` for each light. `spot4` 2.18 to 1.20 ms (BASE 1.42). `tests/unit/tooling/test_frame_cost_spots.py`.
- The empty frame: `renderoptions._value` answers a name that is not a field of the definition before `getField`; `FrameState.answers` and `FlatPass.frameAnswer(key, work)` keep what a frame asks of an option once
  (`shadows`, `maximumLights`, `instancing`, `sceneProbeGrid`), the headlight and `x3dLighting`; `prepareLightClusters` counts the shading lights from the light set and asks for the headlight only when the count is at
  the slots. A still frame of a cube and a light reads `renderoptions._value` 49 times where it read 63, and asks for the headlight once where it asked twice. `tests/unit/tooling/test_frame_cost_empty.py`. `tiny/cube` is 0.602 ms,
  BASE's 0.597 within the 0.03 spread. The option reads also lower `unique/u1000` GL (5.01 to 4.18) and `tex1000` (3.39 to 3.10).
- Listed lights: the camera and the grid are placed with `numpy.linalg.inv` and not `pinv` (a singular value decomposition twice a frame), the 8 slot lights and the count are written to the block in one commit
  (`frameblocks.writing_lights`; 8 writes of the block a frame became 1), and the range window is two squarings and not `pow(x, 4.0)`. `tests/unit/tooling/test_frame_cost_lights.py`. The saving is below the 0.1 ms spread
  of `point16` (1.455 against HEAD's 1.476 CPU).
- Vulkan: a static, non-skinned mesh that is shared by content (`content_key` is not None, which is every `PBRMesh` that is not `unique`) takes a range of a page of the mesh pool, as a `unique` one did, so 1000 distinct
  static meshes are held by the static store and drawn as multi-draws. `unique/u1000-static` 8.35 to 0.77 ms, `tex1000-static` 3.87 to 0.70 ms; on GL the same scenes are 4.2 and 3.1.
  `tests/unit/backends/webgpu/test_webgpu_mesh_pool.py`.
- `scene_sweep`: `--scenes AXIS/LABEL`, `lights/point64-near`, `lights/spot64-near`, `unique/u1000-static`, `materials/tex1000-static`, and the `light_radius` and `static` parameters.

### Findings

- Many lights: a lamp that reaches a fragment costs about 50 microseconds of GPU time at 1920x1080 on flint (`point64`: 3.40 ms GPU, 64 lamps reaching nearly every fragment; `point16` 0.83 ms). Lamps that reach 4 m cost 0.13 ms for 64
  (`point64-near`, 0.99 ms a frame, BASE 1.30). The cost follows the lamps that reach a fragment. BASE's 1.38 ms for `point64` is a frame that shades 8 lamps, and HEAD's `maximumLights` of 1024 shades all of them.
  Ablating `pbr.frag`'s loop on `point64` (GPU ms): the walk alone (list fetch, record fetches, reach test, no shading) 1.13, with attenuation 1.72, with the `NdotL` test 2.10, whole 3.31. So the walk is 30 per cent,
  attenuation 18, the rest of the lamp's terms 12 and the BRDF 36.
- `maximumLights`: 8 on `point64` gives 0.98 ms and a picture lit by the 8 nearest lamps; 1024 gives 3.9 ms and the picture of all of them. The default stays at 1024: a scene whose lamps overlap this much and needs a frame
  budget sets `maximumLights` or gives its lamps shorter reaches (`point64-near`).
- Ambient occlusion and screen all: GPU time is equal in all three trees (0.44 and 0.60 ms). The CPU difference is the fixed cost every frame pays: `screen/ao` 1.101 against BASE 1.081 and HEAD 1.208.
- Vulkan: `u1000` and `tex1000` as `scene_sweep` builds them are not `static`, so each shape is walked and drawn singly on every frame, about 8 microseconds of Python each; GL draws them in 4.2 and 3.1 ms. A mesh a
  loader marks `static` is held by the store and costs 0.7 to 0.8 ms for 1000 shapes. Code that builds `PBRMesh` nodes that never change sets `static = True`.
- Scene probe grid: the 10.5 ms of `scene-probe-grid` is the filling of the grid (1024 probes captured in 4 ms of frame each frame and three times over: 384 frames or more). Settled (`--settle 40`) the frame is 2.33 ms: one probe
  of 1024 captured every 8 frames. BASE has no such option, so its 0.87 is a scene with no grid. The refresh of a settled grid is how a change nothing reports is found, one probe at a time; a backed-off interval would
  make that search 8 times slower or more, so it is kept at 8. Documented in `docs/probegrid.rst`.

### Open

- `lights/point16` CPU 1.455 against BASE 1.243: listing, the 8 slot lights and `pinv`-free placement remain; the rest is the per-light `configure_light_from_node` (about 15 microseconds each) and `listLights`.
- The GL light walk's 7 dependent fetches a lamp: a record of 4 texels (a point lamp needs none of the cone, direction or ambient texels) would remove 2 or 3 of them from the walk's 30 per cent; not tried.
- A `PBRMesh` that is not `static` on Vulkan: the per-shape walk (`shape_draws`, `mesh_draw`, `build_instance_groups`, `encode`) is about 8 microseconds a shape with no single term above 10 per cent of it.
- Nothing of the branch is pushed.


## 2026-12-20: pass 13, Intel RPL-P under Mesa

Branch `vk-spike-perf13` from `vk-spike-perf12` 40cfb9c7. The Intel RPL-P (Mesa 25.2.8, 1080p, pinned ladder, TAAU render scale 0.5, bake-a, engine 076981c2) measured GL lane 107.9 ms frame, 34.3 CPU, 81.9 GPU; fields 96.1, 20.6, 80.5;
Vulkan (ANV) lane 42.3 and fields 23.2.

- Frame time on GL. The GL worker ends every frame in `glFinish`, so its `frame` is `OnDraw` plus the wait for the GPU (107.9 against 20.6 + 81.9 on the lane). `FRAME_BENCH_GL_PIPELINE=N` (ablations `pipeline-2`,
  `pipeline-3`) leaves N frames in flight behind fences and reads the GPU time from a timestamp pair read when the fence has signalled. Flint: lane frame 12.1 serial, 10.3 pipelined (CPU 11.0); fields 6.9, 4.0. The engine's frame
  loop has no `glFinish`, readback or fence wait of its own (`resources.finish` is in the upload path of the background upload context). The pipelined row on the Intel is requested.
- Shadow read order. The Intel baseline was lazy. `eager-shadows` is 30.1 ms on fields against 80.4 and 54.6 on the lane against 81.7; `no-shadow-reads` in the lazy form is 28.8 and 67.1, so the lane is faster with every
  map read up front than with no map read in the walk. The cost is the form of the walk, not the fetches: the lookup of every light kind written out four times inside the loop over lights. `shadowReads` `auto` is eager on
  an Intel driver (`shadow_read_order` matches `intel` and `nvidia` in the vendor and renderer strings).
- Slots read in a loop. With cube-map arrays `resolveShadows` and `shadowOfLight` loop over the slots (`SHADOW_SLOT_LOOP`), so the program holds one spot, one directional and one point lookup in place of twelve, the
  shape the Vulkan lit path has (`mapped_shadow` loops over the slots; a bitmask of the lights that have a map skips the search). Frames are equal to the written-out form on software GL for both read orders; flint is equal
  in both (fields 2.5 and 2.5, lane 4.4 and 4.4, lazy; the same eager). `shadow-unrolled` is the old form.
- Open on the Intel: `shadow-1tap` is 95 ms slower on the lane (176.4 against 81.7) and `lights-1` slower than the baseline on both cameras (+9.9, +20.5) although each removes work. Less code that runs slower points at a
  compiler cliff, a different SIMD width or spills for one code shape; `FRAME_BENCH_STDERR_DIR` with `INTEL_DEBUG=fs` keeps the compiler's report for each case. Requested with the eager baseline, `shadow-unrolled`, `pipeline-2`, and the
  `end-` edits for the cost of each stage of the lit shader.
- The per-fragment cost of 25 to 40 ns on the opaque lit draws, and the draws of the vegetation, are measured with the lazy form of the walk; the eager rows replace them.

### The size of the lit program (Intel INTEL_DEBUG=fs, lane, d81c1d36)

- The driver compiles the lit programs of the lane as SIMD8 only: SIMD16 and SIMD32 fail to allocate registers ("Reduce number of live scalar values"). Four programs are 52 000 to 56 000 instructions with
  27 or 28 loops and 1 300 to 1 550 spills and about 5 000 fills; the next programs that compile at SIMD16 and SIMD32 have 900 to 1 600 instructions and none. `shadow-unrolled` is 87 000
  instructions and 3 000 spills, so the slot loop is the smaller form. `lights-1` and `no-shadow-reads` compile the baseline's program (a uniform and an edit of the lazy branch the eager program does not hold).
- `scripts/shader_cost.py` sizes the lit program of a set of parts without drawing: glslang to SPIR-V, `spirv-opt -O`, a count of values, blocks, loops and fetches; `--edit` replaces a text, so a section's cost is the
  difference to the variant with its call made a constant; `--intel` tabulates the driver's own report. The ratio of SPIR-V values to Intel instructions is about 7 for the lane's plain program (7 395 values, about
  52 000 instructions), and constant-bound loops are unrolled by the driver and not by the optimiser, so the count is a lower bound for a program with them.
- Where the values of a plain opaque program (5 578 before) were: the debug views 2 610 (a branch on a uniform that no frame takes), the texture-layer chain 1 805 (the texture-coordinate generators with value noise, 20
  colour modes, cube map and 3D layers; a branch on `textureLayerCount`), the shadow lookup 724 with 14 loops (the cascade and slot loops are bounded by constants and so unrolled; spot and directional
  lights each had a filter call), the tone curve and fog about 380, the lightmap and light grid about 180, the X3D hatch 76.
- Changed: `PBR_DEBUG_VIEWS` (the debug views are compiled in while the context names one; `set_debug_views` releases the programs on a change), `USE_TEXTURE_LAYERS` (the `texture-layers` part decides
  the chain; `textureLayerCount` is the constant 0 without it), the chain and the zone loop take their counts from uniforms, `mapFactor` makes the spot and the directional lookup through one `pcfArray` call and
  its cascade loops and the slot loops are bounded by `cascadeCount` and `shadowCount`. Frames are equal to the previous shaders' on software GL for the sun, spot and point, soft shadows, the shadow and normal
  debug views and the `all` features. Sizes (values, blocks, loops, fetches): plain 5 578 to 1 893 (16 loops to 9), zones 5 870 to 2 184, extension-lobes 6 118 to 2 433, glass 6 892 to 3 198, phong 8 469 to
  2 974, layers 7 173 to 5 091, every part 14 881 to 12 602.
- `finished()` works out the fog share once (`fogShare()`, from `x3dFogShare`) and lays it over the colour at the early or the late point; plain 1 893 to 1 809 values, every part 12 602 to 12 437. Frames are equal on software GL for exponential and linear fog, with and without bloom.
- Candidates left, by measured values of the plain program: the tone curve and the inverse for a bloom frame (`hdrOutput` as a constant removes about 215), the lightmap and light grid (about 180), the shadow part for draws that receive no shadows (about 320), `uvFor` sites (about 190).

### Intel run of the size cuts (pass 13d, d81c1d36 plus ace0f74d and the ablations) and what the driver's listing holds

- The lane's lit programs after the cuts: four of 34 000 to 39 000 instructions (25 loops, 780 to 1 180 spills, 2 400 to 2 950 fills; before: 52 000 to 56 000, 28 loops, 1 300 to 1 550 spills,
  5 089 fills at most) and two of about 3 900 (6 loops, 83 and 88 spills). All six compile at SIMD8 only; SIMD16 and SIMD32 fail with "Failure to register allocate". GL gpu ms, baseline: fields 27.7 to 23.0, lane 49.1 to 43.1.
  The ablations on the lane: lazy-shadows +10.7, prepass-auto +18.3 (worse than the baseline on this machine), pipeline-2 35.8 (the frame is gpu alone), material-direct +2.7 (the largest program 48 103 instructions: the
  per-fragment index of the material block makes each read a pull load), const-hdr -0.4.
- The NIR the driver wrote to the standard error says which program is which. The four large ones declare the uniforms of every part (planar reflection, transmission backdrop, projectors, texture layers, waves): they are the
  base program with every part. The blended pass drew with it (lane, passes run: opaque 67 ms, blended 9.9 ms of 82). The two small ones are the opaque variants (no parts, and the alpha test) the lane draws with.
- Live scalar values of the 3 900-instruction program, counted from its NIR (a value from its definition to its last use, widened over a loop that contains a use): peak about 134 at the light loop. A SIMD8 thread has 128
  registers, so the program spills; a SIMD16 thread has room for about 64 live values. 27 of the 134 were the six G-buffer attachments, assigned zero at the top of `shadeFragment` and written at the end. Without
  them the peak is about 107 and the program before the light loop holds 50 to 60.
- Changed: the attachments are cleared by `main()` after the body for a fragment that wrote none (`gbufferWritten`); the blended pass draws each shape with the variant of its parts, in the sorted order
  (`VariantSelection` as the opaque pass uses it, planned runs fitted to the variant); `scripts/shader_cost.py --compile [--gbuffer] [--clustered]` compiles and draws a variant on the current driver, so
  `INTEL_DEBUG=fs` lists it, and `--intel` names each program; `frame_bench` reports `lit_programs` (the parts of each program made); an ES dialect defect that left the precision defaults inside a `#if` block
  whose branch is not taken (every ES lit program without water failed to compile: `test_es_parity`).
- SIMD16 needs about half the live values the program has after the cuts; the sections that hold them are found with `shader_cost.py --compile --edit` on the target (the sweep in the pass 13e message).

### Intel runs of 13e and 13i, and the parts that followed

- Opaque lit programs of the lane (INTEL_DEBUG=fs): 13d 3 900 instructions and 83 to 88 spills; 13e 3 464 / 25 spills, 3 317 / 23, 3 141 / 16; 13i 2 245 / 8, 2 199 / 7, 2 042 / 0 (4 loops). The sweep of 13i
  gives the plain program 2 004 instructions, 4 loops, 0 spills, 0 fills, 75 sends (13f: 3 755 / 55). Removing one section from it: constant `hdrOutput` 1 849, no shadow reads 1 643 (1 loop), no fog 1 872, no
  image-based light 1 876, no normal map 1 914, no X3D hatch 1 933, no light grid 1 957, no occlusion map 1 970, no irradiance environment 1 942. No opaque variant compiles at SIMD16: every one fails to allocate registers,
  also at 0 spills and also with the shadow reads removed.
- The three programs of every part (the base program) are 36 866, 33 676 and 29 065 instructions (20 to 21 loops, 677 to 1 005 spills). On a software-GL run of the lane the base program is bound about 6 000 times
  for its uniforms and never draws: with `depthPrepassAuto` and the variant selection every draw has its own variant, so the base program is start-up compile time only.
- GPU ms on the Intel, 13d / 13e / 13i: fields 23.0 / 19.9 / 19.0; lane 43.1 / 37.9 / 58.0 in one run, and 76.0 and 65.2 (13e), 45.5 and 63.2 (13i) in alternating repeats. The host rewrites `gt_min_freq`, so the mean
  clock of a run is 650 to 1 140 MHz and lane ms of runs a few minutes apart do not rank two builds. Builds are ranked by instructions, spills and SIMD widths, and timed in alternating rounds with the clock sampled.
- `depthPrepassAuto` on by default (7cd5c425, its own commit). Intel lane: +18 ms (13d) and +29 ms (13e, 13i); fields -1.2 ms. RTX 3060 Ti: neutral automatic, forced +2 ms on fields and +7 ms on the lane. The change
  alters coplanar pixels. The default stays the coordinator's decision; the commit reverts alone.
- Parts that left the program: soft-shadow code (`SHADOW_SOFT_CODE`, on while `shadowsSoft` is on; about 85 values and 4 loops), the lightmap (`lightmap` part, about 142 values), every tone curve but the display's
  (`TONE_CURVE`; 1 658 values to about 1 400 in the plain clustered program). The shadow slots were resolved before the material was worked out for a stretch of the pass (a35f3501, reverted in 10a7bfd8): the SPIR-V proxy is equal for both positions, and the Intel lane's gpu
  ms medians favour the resolve just before the walk (13i 59.5 against 13e 38.9 and 13i with it moved 35.4; 13k 49.9 against 36.3; the resolve before the walk is lower in 6 of 7 pairs, lane ms bimodal, n small). Frames are equal to the earlier shaders' on software GL for each (hard and soft shadows, point, debug views, `all` features, every tone operator with and
  without bloom).
- Live scalars, by the SPIR-V of the plain program with the shadow reads before the walk, the G-buffer and clustered lights (`scripts/shader_cost.py --source`, then glslang, `spirv-opt -O`, a liveness count that
  ignores uniform loads and treats vector extracts and constructs as aliases): peak 86 at the fetch of a cluster light record inside the light loop; the program holds 15 to 30 values through the material. The loop
  header carried 26 scalars: the light's members, because `walkLight` left `light` unwritten when it answered false and the value of the iteration before reached the next. `walkLight` now writes `noLight()` first
  (2dff4af4): carried values 20 to 9 (`shader_cost.py` column `carried`), peak 72. The plain program with lights in uniforms peaks at 58. At 72 the program is a texel-fetch light record (14 values), the walk (7) and
  the loop's counter and sums (7) over the 25 to 30 of the surface.
- Open: SIMD16 on the Intel is not reached by any lane variant before 2dff4af4; a run of the lights-in-uniforms form (58) and the clustered form (72) is requested. The base program compiles three times at start-up and is
  never drawn; a lazy compile removes about 100 000 driver instructions of start-up work. The fog part (-425 instructions and -18 spills on the Intel) needs the frame to say whether any draw has fog.
- The programs of every part (31 000 to 38 000 instructions on the Intel, 760 to 1 000 spills) are the base program, the one the frame's uniforms are set on and the pass binds at the end of each frame. In an
  automatic pass no draw is made with it on the lane (software GL: bound about 4 500 times, no draw). It was compiled up to three times in the first frame: the listing of lights compiled it to check it, then the shadow
  read order and the tone curve released and compiled it again (adbc29d5: the settings are applied first, the listing last). Open: the base program as a lean state holder with the every-part program compiled only for
  a refused variant, a multi-view draw or a draw needing every part. The multi-view programs and the capabilities `_apply_variant` copies (ext_channels, planar reflection, zone probes, layer samplers, volume scatter, probe grid)
  are read from the base, so that change reaches `select_program_set`, `variant_key` (which caps the parts by `base.features`) and `_refused`.
- Sizes on the Intel after 2dff4af4: plain 2 089 instructions, 0 spills, SIMD8 only; with lights in uniforms and the shadow reads before the walk 4 055 and 46 spills; lazy reads and no G-buffer 1 955 and 16 spills.
  No variant compiles at SIMD16, also with the walk's shadow reads removed (1 727, 1 loop).
