# A native scene core: what it would gain and cost

**Status:** analysis, 2026-12-26. Nothing of it is built. It follows [NATIVE-FRAME.md](NATIVE-FRAME.md) and [rust-engine.md](rust-engine.md).

## The proposal

The scenegraph moves into Rust. Python nodes become thin wrappers over it. Python's changes are collected into transactions that the core takes in
at a frame boundary. The core updates the GPU in batches, and results (picks, physics, bounds) return to Python the same way. The render thread
holds no interpreter lock.

## Answer

- A native core is worth building, for games. The renderer's Python is what holds all three measured games, and without it they would run 1.7 to 3.4 times as fast at best.
- It is not enough for glisteel on the 3060 Ti's machine, where the game's own Python then holds it at about 24 frames a second.
- It does not make the showcase faster at 4K on a discrete card, because the GPU sets that frame.
- It does not change picture quality.
- It should grow out of the static store in stages that each ship. A rewrite of the whole scenegraph at once puts 66,500 lines of nodes and the
  tests over them at risk, for a gain that comes from about a tenth of them.

## Measurements

Engine at 815042ca with the native recorder, Vulkan, offscreen. "Shown" sizes are drawn at half and upscaled, with traced shadows, reflections and
occlusion. Runs with another busy process beside them were repeated.

### The showcase hero path by picture size

| Shown | 3060 Ti: interval, main thread, GPU (ms) | Radeon 8060S: interval, main thread (ms) | Radeon machine's core clock (MHz) |
|---|---|---|---|
| 1280x720 | 7.4, 7.3, 4.0 | 6.5, 6.4 | 4,790 |
| 1920x1080 | 7.5, 7.3, 6.6 | 9.5, 9.5 | 3,300 |
| 2560x1440 | 10.4, 7.8, 9.5 | 14.1, 14.1 | 2,160 |
| 3840x2160 | 18.2, 9.8, 17.2 | 21.1 to 21.8, 20.9 to 21.6 | 1,470 to 1,520 |

The Radeon's GPU time at 3840x2160 is 16.2 ms.

The Radeon 8060S shares an 85 W budget with its processor. As the GPU works harder the core slows to a third of its clock. A frame is about 31 million
cycles at all four sizes, so the main thread's 21 ms at 4K is a 6.5 ms frame on a slow clock. NATIVE-FRAME.md took the Radeon's 4K figures as the cost of the Python.
A fixed Python loop shows the same: 0.6 ms alone, 2.2 ms during the 4K run.

The discrete card has no such effect. Its machine draws 134 frames a second at 1080p, 96 at 1440p and 55 at 4K, where the main thread waits
for the GPU almost half of the time.

### Where the main thread's time goes

Hero path at 4K, Radeon, 22.6 ms sampled:

| Work | Share |
|---|---|
| Recording passes, of which the driver's part is about a tenth | 29% |
| Plans of shadows, lights, motion, fog and levels | 19% |
| Walking, choosing and grouping shapes | 15% |
| Application and simulation | 14% |
| The ray scene | 10% |
| Placing moved nodes | 6% |
| Writing buffers, submitting, the rest | 7% |

Deciding what to draw is 15 to 20% of this frame. The Vulkan calls are native. The Python that prepares them is the largest part.

### Scenes by size

CPU of a frame in ms, 1280x720, one directional light. "Moved" shapes have their rotation set each frame, and the cost of setting it is included.

| Shapes, moved | Radeon machine | 3060 Ti machine | Prototype, Radeon machine |
|---|---|---|---|
| 1,000, 0 | 0.8 | 1.1 | 0.06 |
| 1,000, 100 | 3.7 | 5.6 | 0.06 |
| 5,000, 0 | 1.9 | 2.5 | 0.25 |
| 5,000, 500 | 15.6 | 21.9 | 0.31 |
| 5,000, 500, traced | 8.2 | 15.7 | |
| 20,000, 0 | 12.0 | 9.8 | 1.2 |

- Still shapes are cheap up to 5,000. At 20,000 about half of the time is one Python loop, in `WebGPUPass.shadow_casters`.
- A moved shape costs 27 microseconds on one machine and 39 on the other: 7 to 12 to set the field and announce it, the rest to place, cast and record it.
- The prototype is 100 lines of Rust on one thread. It commits staged changes, updates matrices, culls and sorts five views, writes the instance records of the
  main view, and writes the ray rows of what moved. Setting a field through its wrapper takes 0.09 microseconds. It has no signals, levels of detail, materials, shadow plans or
  Vulkan calls, so it shows what the traversal costs in native code and is a lower bound for a real core.

### Three games

Vulkan, 2026-12-26, each game playing itself: the hill runner (`--demo`, 1920x1080), glisteel (`--autopilot` on Ashdown, 1920x1080) and twig-bb (`oa_dm1`, 7 bots).
"Renderer free" is the same run with `WebGPUPass.draw_frame` doing nothing after 9 seconds. It is the most any change to the renderer can gain on the main thread, and a real core
does not reach it. The picture stops there, so the overlay's time is gone too. Mean frame intervals in ms:

| Game, machine | At the start (72b56c23) | Now (815042ca) | Renderer free | GPU |
|---|---|---|---|---|
| Hill runner, Radeon | 9.3, 9.4 | 9.5, 9.5 | 1.2 | 5.2 |
| twig-bb, Radeon | 20.7, 21.3 | 19.8, 18.6 | 4.4 | 0.3 |
| glisteel, Radeon | 53.1 (five runs, 50.5 to 55.5) | 53.7 (five runs, 50.9 to 54.9) | 14.8 | 4.5 |
| glisteel, 3060 Ti | 94.5, 93.5, 88.2 | 85.3, 99.7, 94.9 | 38.2, 38.5, 43.6 | 6.5 to 10 |

The 3060 Ti's machine was not idle in these runs (load 1.2, core at about 4.1 GHz against 4.7).

- The steps of NATIVE-FRAME.md have not changed the frame rate of the hill runner or glisteel. twig-bb is perhaps 8% faster, which two runs of each do not settle.
- All three are limited by the main thread, on both machines.
- glisteel's slowest 1% of frames take 180 to 250 ms on the Radeon, and 49 ms with the renderer free.

The main thread now, Radeon, ms:

| | Hill runner | glisteel | twig-bb |
|---|---|---|---|
| Renderer | 7.0 | 20.9 | 12.1 |
| Overlay | 0.2 | 1.0 | 1.7 |
| Engine: physics, streaming, posing | 1.4 | 9.6 | 2.8 |
| The game's own code | 0.7 | 8.1 | 2.2 |
| Not running | 0.1 | 13.4 | 0.3 |

glisteel's 13.4 ms are frames in which the main thread waits. Its GPU takes 4.5, so the likely cause is the interpreter lock, held by the threads that make tiles and ground cover. Not
proven. With the renderer free the wait is 3.7 ms.

In glisteel the renderer's time is spread: walking and grouping 6.8, shadow maps 4.7, vegetation 4.2, recording 2.9, the rest 2.3. In twig-bb 10.0 ms is walking and grouping. The frame
draws 349 shapes by themselves and none from the static store: `WebGPUPass.stores` is false for a whole view when the scene has a light grid, a LocalFog, a clip plane or an active zone,
and this map has a light grid. twig-bb takes the same 18.4 ms on OpenGL. Remembering the light of shapes that did not move, its largest single item, took 1 to 2 ms off.

glisteel's tracks have to be installed to be run (`release-assets.py --from dist/worlds --install`): a bake under `dist/worlds` has its shared trees in `_art`.

### Why glisteel is slow

Added 2026-12-26, after the sections around it. These runs have no profiler; the figures in "Three games" were taken with a stack sampler, which adds to the main thread's time (glisteel on the
Radeon is 43.7 ms without it, against 53.7), so they compare versions but are not frame rates. glisteel at 1920x1080 with `--autopilot`, a hidden GLFW window, Radeon, 12 seconds
after a 12-second warm-up, two runs each. The older track is the Ashdown bake of 2026-09-14, the newer one the bake of 2026-09-20, which players install.

| Game and engine | Track | Traffic | Frames a second |
|---|---|---|---|
| 2026-08-20, OpenGL | older | 6, its default | 62, 60 |
| Now, Vulkan | older | 6 | 59, 61 |
| 2026-09-05, OpenGL | older | default, now 16 less a limit by road length | 42 |
| 2026-09-19, OpenGL | older | default | 37, 36 |
| Now, OpenGL | older | default | 36, 35 |
| Now, Vulkan | older | default | 47, 43 |
| Now, Vulkan | newer | default | 23, 22 |
| Now, Vulkan | newer | 6 | 28, 29 |
| Now, Vulkan | newer | none | 41, 42 |
| Now, Vulkan | newer, no loose stones | default | 23, 24 |
| Now, Vulkan | newer, no ground cover | default | 38, 31 |
| Now, Vulkan | newer, no cover or stones | none | 71, 66 |
| Now, Vulkan | older | none | 107 |

- With the same track and traffic, the game runs at the rate it did in August.
- The two changes that cost the most are traffic (6 cars to 16) and the ground cover (one plant to eleven). The 58,010 loose stones cost nothing measurable.
- No ray tracing option is on in any of these runs.
- The 2026-08-20 and 2026-09-05 runs use the pyvrml97 of 2026-09-19, since their own does not run with the installed accelerators.

What follows for this plan: the cost of a traffic car and of a plant species are to be brought down first, and the case for stages 2 and 3 measured again after that.

### glisteel after its costs were brought down

Branch `game-cost` of the engine and of glisteel, 2026-12-26. The newer track with its default traffic and every plant, 1920x1080, no profiler, Vulkan on the Radeon. Each row adds to
the ones above it:

| Change | Milliseconds a frame | Frames a second |
|---|---|---|
| Start | 46.4 | 21, 22 |
| Traffic cars are placed on the road together (`RoadCourse.places`) | 34.5 | 29, 30 |
| Trees are chosen by patch of ground, not one at a time (`vegetation/patches.py`) | 24.5 | 41 |
| The whole forest is uploaded once and the GPU chooses its cards | 23.5 | 42, 43 |
| Garbage collection is paced (`gcpacing`) | 21.0 | 48 |
| A body is read from the physics world once a tick | 20.1 | 48, 51 |
| Ground cover scatters in a child process (`GroundCover.scatter_in_process`) | 18.6 | 53, 54 |
| Plant rows are made by the worker and staged into the buffers already there | 17.4 | 57, 58 |
| The blocks of a frame's placed props are made in one piece of arithmetic | 15.3 | 65, 65 |

- The slowest 1% of frames went from 170 ms to 26 ms. Most of that was full garbage collections.
- OpenGL on the same track went from 20 to 48 frames a second. The last two changes are in the WebGPU and Vulkan pass and do not reach it.
- A settled picture from the start line is the same before and after, within the difference between two runs of one version.
- On the RTX 3060 Ti's machine, the same track and traffic, Vulkan went from 14 frames a second to 48 with the rows above, and to 65 with the ones below. OpenGL went from 12 to 36.
- Hill runner is unchanged at 106 to 108 frames a second.

The changes after those, measured on the RTX 3060 Ti's machine at 1920x1080 on Vulkan with no profiler:

| Change | glisteel | twig-bb |
|---|---|---|
| Before | 48 | 28 to 35 |
| Shapes a light grid or a baked light reaches are kept in the static store, and the walk is kept while things move | 52 to 60 | 53 to 55 |
| Physics transforms and the cars' blocks are written together | 65, 65, 65 | |
| A shape whose look is set every frame is drawn by itself (`webgpupass.RESTLESS_AFTER`), and the developer overlay asks its providers ten times a second | 65, 67 | 70, 73, 75 |

twig-bb's scrolling lava, beam and flames ended the kept walk in every frame; with them drawn by themselves 399 frames in 400 keep it. OpenGL draws twig-bb at 36 frames a second and glisteel
at 36: the store and the kept walk are the Vulkan and WebGPU pass's.

All of these are changes to Python that did work again, or did it one object at a time. None needed the core. The figures under "What would be better" for glisteel and twig-bb are from before
them.

## What would be better

The bound is measured (the renderer free, or the GPU where that is longer). The last column adds the overlay and is the figure to expect at best:

| Case | Now | Bound | At best |
|---|---|---|---|
| Hill runner, Radeon | 9.5 ms (105 a second) | 5.2, GPU | 5.5 ms |
| twig-bb, Radeon | 19 ms (52) | 4.4 | 6 ms (165) |
| glisteel, Radeon | 54 ms (19) | 14.8 | 16 ms (62) |
| glisteel, 3060 Ti's machine | 93 ms (11) | 40 | 42 ms (24) |
| Hero path, 4K, Radeon | 21 ms (48) | 16.2, GPU | 16.5 ms |
| Hero path, 4K, 3060 Ti | 18.2 ms (55) | 17.2, GPU | 17.5 ms |

glisteel on the 3060 Ti's machine stays under 30 frames a second with a renderer that costs nothing. Its traffic, streaming and physics callbacks are Python on the main thread, and need work
of their own: `TrafficCar` asks NumPy for one car's position, heading and speed at a time.

- Loading: tiles and models made ready by native threads do not stop the main thread for the interpreter lock. The slowest 1% of frames are where that shows
  (41 ms on the hero path at 4K on the Radeon). How much of that a core removes is not measured.
- Ordinary Python is enough. Game code runs on the interpreter while the core records the frame before it, so free threading is not needed.
- One route. A core that holds each shape's state as columns has no slow route for a scene to fall onto.

## What would be worse

- Latency: a frame shows the transaction before it. That adds up to one frame between an input and its picture (17 ms at 60 frames a second).
- Reading back: a value Python set is read at once from the wrapper, but matrices, bounds and picks are those of the last commit unless Python waits for the core.
  The engine calls `transformMatrix()` at 110 places.
- Events: fields announce each change through pydispatcher, and routes, sensors and 223 cache calls depend on it. The core has to keep that where something listens
  and skip it where nothing does.
- Extension in Python: 105 `render` or `draw` methods in the engine, and 13 in games and editors, record from Python. Each takes the lock during the frame, hands the core records, or is written in Rust.
- Installing: today the Rust crate is optional and NumPy is the fallback. A core is compulsory, with a wheel for each platform, and a person changing the renderer needs Rust.
- Debugging: a fault in the core can be a crash where it is an exception now.
- PyOpenGL: the device's setup and uploads still go through `OpenGL.vk`, but the per-frame Vulkan commands do not (66 of 556 calls a frame are left in Python now).
  The GL and GLES passes stay PyOpenGL programs and keep exercising it, if they read the core's columns as NumPy views. A core that drew for them too would end that.
- Two renderers for a time: WebGPU records through the Python route.

## Recommendation

Build the core in stages. Stop where a stage does not pay.

1. Every shape on the store's route. Light grid, LocalFog, clip planes and zones become columns of a shape, and `shadow_casters` a column operation. Gate: twig-bb draws its
   still shapes from the store and its frame is under 12 ms, from 19.
2. Transforms, bounds, levels and visibility in the core. `Transform`'s fields are written into it through a transaction, with announcements sent only where something listens. Nodes stay Python classes with the
   same fields. Gate: 5,000 shapes with 500 moving under 3 ms, and glisteel under 35 on the Radeon.
3. Plans and recording on a render thread, from the core's own copy. The ray scene's native placements (branch `native-rays`) belong to this copy. Gate: twig-bb under 8 ms, glisteel under 20 on the Radeon, and glisteel's slowest 1% under 60.

Loaders, X3D, sensors, physics, tools and the user interface stay in Python through all three.

Beside it, the GPU: at 4K on a discrete card only GPU work shortens a frame, 17.2 ms with rays on the 3060 Ti. Steps 10 to 14 of NATIVE-FRAME.md are of that kind.

## To try on the Radeon machine

Its processor runs under `powersave` with `balance_performance`. A performance power profile set on the host may raise the 85 W limit or give the processor more of it. Not tried.
