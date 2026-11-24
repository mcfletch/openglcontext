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

The baked market town (opengl_towns, 144 leaf tiles of 49 m, joined 2 x 2 and 4 x 4 above them) on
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
shadows on (`tests/unit/test_shader_variants.py`).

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

Per API: GL and ES read probes (`tests/unit/test_mirror_probe_gl.py` passes on llvmpipe GL, llvmpipe ES and the Radeon 8060S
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
