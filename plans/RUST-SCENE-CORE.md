# A native scene core: what it would gain and cost

**Status:** analysis, 2026-12-26. Nothing of it is built. It follows [NATIVE-FRAME.md](NATIVE-FRAME.md) and [rust-engine.md](rust-engine.md).

## The proposal

The scenegraph moves into Rust. Python nodes become thin wrappers over it. Python's changes are collected into transactions that the core takes in
at a frame boundary. The core updates the GPU in batches, and results (picks, physics, bounds) return to Python the same way. The render thread
holds no interpreter lock.

## Answer

- A native core is worth building, for games. A game pays 26 to 39 microseconds of Python for each shape that moves or has a state of its own.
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

### A game

twig-bb, `oa_dm1` with 7 bots, Radeon machine: median 18.5 ms on Vulkan and 18.4 ms on OpenGL, 99th percentile 25 ms, all of it main-thread CPU.

| Work | ms |
|---|---|
| Walking, choosing and grouping shapes | 9.9 |
| Game and simulation (2.2 of it posing the bots) | 5.1 |
| Overlay | 1.7 |
| Everything else of the frame | 2.2 |

The frame draws 349 shapes by themselves and none from the static store. `WebGPUPass.stores` is false for a whole view when the scene has a light grid, a
LocalFog, a clip plane or an active zone, and this map has a light grid. The native loop that serves the showcase is not used at all.

Remembering the light of shapes that did not move, the largest single item, took about 1 to 2 ms off the 19. The rest is spread over many small steps for each shape, so
fixing them one by one gains little.

glisteel and the hill runner were not measured: one could not load its world here (missing tree files) and the other stopped at its menu.

## What would be better

Estimates, from the parts above that a core and a render thread take over:

| Case | Now | With a core | Then limited by |
|---|---|---|---|
| twig-bb | 19 ms | 6 to 8 ms | the game's own Python |
| 5,000 shapes, 500 moving | 16 to 22 ms | 1 to 3 ms | recording and the driver |
| Hero path, 4K, Radeon | 21 ms | about 16 ms | GPU |
| Hero path, 1080p, 3060 Ti | 7.5 ms | about 6.6 ms | GPU |
| Hero path, 4K, 3060 Ti | 18.2 ms | about 17.2 ms | GPU |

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
   still shapes from the store and its frame is under 12 ms.
2. Transforms, bounds, levels and visibility in the core. `Transform`'s fields are written into it through a transaction, with announcements sent only where something listens. Nodes stay Python classes with the
   same fields. Gate: 5,000 shapes with 500 moving under 3 ms.
3. Plans and recording on a render thread, from the core's own copy. The ray scene's native placements (branch `native-rays`) belong to this copy. Gate: twig-bb under 8 ms, and the slowest 1% measured while tiles load.

Loaders, X3D, sensors, physics, tools and the user interface stay in Python through all three.

Beside it, the GPU: at 4K on a discrete card only GPU work shortens a frame, 17.2 ms with rays on the 3060 Ti. Steps 10 to 14 of NATIVE-FRAME.md are of that kind.

## To try on the Radeon machine

Its processor runs under `powersave` with `balance_performance`. A performance power profile set on the host may raise the 85 W limit or give the processor more of it. Not tried.
