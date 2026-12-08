# Hand-off: the walkable ray-traced world, on the RTX 3060 Ti

For a Claude session with no memory of the one that wrote this. Read `plans/RT-OPEN-WORLD.md` next; it holds the design. This page says what is built, what was measured, and what to do first on the new machine.

## Goal

One walkable world of tiles that joins the station district (`oglc-showcase`), the bridge and canal (`oglc-bridge`) and the garden (`oglc-garden`) with a cityscape between them, so the cost of distant geometry shows in a frame time, and a player can walk from one area to the next and later drive.

The measure: 60 frames a second mean and a 99th percentile frame of at most 33 ms at 3840x2160 drawn from 1920x1080 (`temporalAA='taau'`, `renderScale=0.5`) on an RTX 3060 Ti (8 GB), with the ray options on. The plan also states what 1440p native and 1080p native cost relative to it.

The demo will live in a new project, `openglcontext-raytrace-demo`, split later out of `OpenGLContext/bin/showcase`. The engine pieces stay in OpenGLContext.

## What is built, and where

Branch `vk-world` of the openglcontext repository, branched from `vk-combined` at `7cfef8a9`. `vk-combined` has moved since (it merged `vk-people`; head `66745708`), so merge it first.

| piece | file | tests |
|---|---|---|
| tile grid: keys, places, bounds, `keys_near`, `window` | `OpenGLContext/world/grid.py` | `tests/unit/test_world_grid.py` |
| `GridTiles`: a grid and an author as the generator `GeneratedTiles` streams; `static_shape` | `OpenGLContext/world/tiles.py` | `test_world_tiles.py` |
| `BlockMaker`, `BlockAuthor`, `plan_tile`: a city block of facade buildings for each tile at 1 or 2 levels; arrays that pickle, so child processes make them | `OpenGLContext/world/blocks.py` | `test_world_blocks.py` |
| `FrameRecord`, `spikes`, `summarise` | `OpenGLContext/world/measure.py` | `test_world_measure.py` |
| `oglc-world-bench`: a camera walks a street of streamed tiles on a Vulkan context, each frame recorded and waited for | `OpenGLContext/world/bench.py` | `test_world_bench.py` (software device) |
| device pass counts triangles submitted | `RenderStats.triangles`, `passes/webgpupass.py` (`parts_triangles`, `encode`) | `test_world_bench.py` |
| ray scene counts placements, triangles, structure bytes, scratch bytes | `render/device.py` (`RayScene`), `backends/vulkan/acceleration.py` | `test_world_bench.py` |
| memory pool says its bytes | `backends/vulkan/memory.py` (`MemoryPool.allocated`) | `test_vulkan_memory.py` |
| page for it | `docs/world.rst`, `CLAUDE.md` directory map, `docs/structure.rst`, `docs/documentation.rst` | |

The gates that were run and pass: ruff, `oglc-check`, mypy on `OpenGLContext/world/` and the two Vulkan backend files, the world tests, `test_vulkan_memory`, `test_vulkan_ray_queries`, `test_vulkan_ray_shadows`, `test_webgpu_rays`, `test_vulkan_device`, `test_webgpu_draws`, `test_showcase`, `test_tiles3d_generated`, `test_generated_tiles_node`, and the documentation reference tests. No full suite and no `tools/preflight.py` run was made.

## Work packages (from the plan)

| | package | state |
|---|---|---|
| I | benchmark harness and curve | prototype built (`world/bench.py`, `measure.py`); per-pass GPU timestamps, CPU stage table, world route, gates not built |
| A | hierarchical generated tileset, `TileSource`, admission, device uploader, tile cache | not started; `GridTiles` is the `TileSource` shape |
| F | ray scene across tiles: per-tile `RayBlock`, off-thread BLAS builds, compaction, scratch release, proxy levels | not started; counters built |
| B | cityscape: districts, levels L0 to L3, coarse builders from the plan, lamps | one level pair built (`BlockMaker(levels=2)`) |
| C | streets, terrain, canal | not started |
| D | `TimeOfDay`, GPU sky, `WeatherRegion` | not started |
| E | tile colliders and walking | not started |
| H | the three areas as baked tiles | not started; the areas weigh 779, 1,554 and 536 shapes and 1.28, 2.39 and 1.28 million triangles (plan, section 1) |
| G | population and traffic | not started |

## Engine pieces each package needs

- A: `GeneratedTiles`, `GeneratedTileset`, `TileProcesses` (`loaders/tiles3d/`, `docs/tiles3d.rst#tiles3d-generated`). Tiles are leaves today and `GLTileUploader` warns under Vulkan; both are part of A.
- F and B: the ray-scene levels of branch `vk-citylod` (`CellLevels`, `RayProxy`, `visibleToRays`, the fixed placements' token made in C, `LevelChoice` warm-up). Merge it before F or B.
- CPU of the frame: branch `vk-cpu2` (`plans/rust-engine.md`: the static store, the kept walk, `gcpacing`, native recording) and `vk-perf-cpu`. They decide how far the per-shape cost goes down.
- People: `vk-people` is merged into `vk-combined`; `docs/showcase.rst` has the cost of a population. G reads its routes and cast.
- The bridge scene is edited on `vk-bridge2`; H takes a commit of it, it does not edit it.

## Measured

Radeon 8060S (shared memory), Mesa RADV, offscreen Vulkan, `flock /tmp/gpu.lock`, 3840x2160 from 1920x1080, sun, traced shadows, reflections and occlusion, 2 child-process tile makers, 20 s walks at 15 m/s, one tile level. One run for each row, on a machine other work also used.

| tiles | median ms | p99 ms | worst ms | CPU median ms | card median ms | triangles submitted | triangles traced | device MB | structures MB | scratch MB |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 5.5 | 7.1 | 15 | 3.5 | 5.5 | 55,720 | 27,764 | 739 | 18 | 14 |
| 4 | 9.5 | 11.8 | 29 | 4.0 | 9.5 | 135,476 | 117,950 | 873 | 48 | 37 |
| 9 | 9.4 | 17.6 | 139 | 3.6 | 9.4 | 286,724 | 268,208 | 1,048 | 93 | 71 |
| 16 | 38.9 | 131.9 | 227 | 8.0 | 38.9 | 386,060 | 483,690 | 1,222 | 149 | 113 |

- The 16-tile row is not trustworthy: the card's time was 91 to 103 ms for the first three eighths of the run and 35 to 38 ms after, while 9 tiles in the same session was a steady 9.4 ms. It was not repeated. Neither was the 1440p-from-1080p run (a steady 73 ms against 9.4 at 4K from the same internal size). Treat both as machine state until repeated.
- Repeat of 9 tiles: median 9.3 ms, p99 13.5. Tile makers in threads: median 10.3, p99 78.9 and CPU 6.1 ms against 3.6.
- Resolutions at 9 tiles: 1080p native 7.5 ms, 1440p native 12.1 ms.
- Structures are 315 bytes a triangle on RADV with no compaction, and each keeps scratch memory of 0.76 of its size.
- Software device (llvmpipe, 160x90, tile makers in processes), CPU only: steady record 2.0, 2.6, 3.0 and 3.9 ms for 1, 4, 9 and 16 tiles; a tile arriving costs 12 to 29 ms of the frame it arrives in; threads for the makers cost 26 to 193 ms in those frames against 6 to 26 with processes.
- Tile make: 108 ms at L0 and 44 ms for the flat level on one core; `assemble` 1 ms.

The JSON of each run was written to the session's scratch directory and is not kept; the rows above are all that survives.

## Open and risky

- The 16-tile and 1440p-from-1080p anomalies above.
- A tile arrival costs 12 to 29 ms of CPU even with child-process makers, and the first arrival of a run sometimes 80 to 140 ms (unexplained; candidates: ray hit buffer growth, first pipeline use). A profile of the arrival frame alone has not been made; `cProfile` on 3.12 profiles every thread, so the maker threads pollute it (use `--processes 2`).
- The ray scene's fixed-placement token changes when any shape is added, so a tile arrival gathers every placement (plan, risk 2). `vk-citylod` made the token in C; check how much of this is left.
- The bench puts every shape in the ray scene. The plan's proxy level (flat shell only) is not built.
- NVIDIA differences are unknown: acceleration structure size and build time, the 2,048-entry texture table, descriptor limits, 8 GB. Section 6 of the plan lists what is expected and the uncertainty.
- `GLTileUploader` logs "Tile GL resources cannot be freed deterministically" once under Vulkan; harmless there.
- `DEPTH_FORMAT` is 24-bit forward depth; a 2.5 km far plane resolves 0.24 m at 1 km with a 0.25 m near plane.

## Commands

Environment, in a worktree of openglcontext on branch `vk-world` (here `WT=/workspaces/OpenGL-dev/openglcontext/.claude/worktrees/vk-world`):

```bash
# the PyOpenGL branch vk-spike (origin/vk-spike of the pyopengl repository) checked out as a worktree
PYOPENGL=/workspaces/OpenGL-dev/pyopengl/.claude/worktrees/vk-spike

export PYTHONPATH=$WT:$PYOPENGL:$PYOPENGL/accelerate
export PYTHONFAULTHANDLER=1
export OPENGLCONTEXT_SLANGC=$HOME/.local/bin/slangc
export OPENGLCONTEXT_GLTF_BASELINE=/workspaces/OpenGL-dev/openglcontext/tests/reference_images/gltf_baseline
export OPENGLCONTEXT_PARTHENON=/workspaces/OpenGL-dev/parthenon/parthenon.glb
export EGL_PLATFORM=surfaceless
PY=/workspaces/OpenGL-dev/.venv/bin/python        # any interpreter that has the workspace packages and numpy, Pillow
```

Run offscreen, with no display: `env -u WAYLAND_DISPLAY -u DISPLAY $PY ...`. `slangc` is the Slang compiler; the Vulkan pass needs it to build its shaders. A worktree's script tests import the main checkout's code (see the memory notes of the workspace), so test from the worktree with `PYTHONPATH` as above.

Tests:

```bash
env -u WAYLAND_DISPLAY -u DISPLAY $PY -m pytest -p no:cacheprovider tests/unit/test_world_grid.py tests/unit/test_world_tiles.py \
    tests/unit/test_world_blocks.py tests/unit/test_world_measure.py tests/unit/test_world_bench.py tests/unit/test_vulkan_memory.py -q
```

`test_world_bench.py` draws on the software device and skips without `OpenGL.vk`.

The bench, on the card, one hold of the lock for the whole curve:

```bash
flock /tmp/gpu.lock env -u WAYLAND_DISPLAY -u DISPLAY OPENGLCONTEXT_VULKAN_ADAPTER=hardware $PY -m OpenGLContext.world.bench \
    --size 3840x2160 --render-scale 0.5 --seconds 20 --speed 15 --processes 2 --tiles 1 2 3 4 --json /path/curve.json
```

(`--tiles 1 2 3 4` is 1, 4, 9 and 16 tiles; `--no-rays`, `--levels 2`, `--max-uploads N`, `--size 2560x1440`, `--size 1920x1080` are the variants. The command sets `OPENGLCONTEXT_VULKAN_ADAPTER=hardware` itself for a non-`--software` run.) On a machine with no lock, drop `flock`.

## Measure first on the 3060 Ti

1. Run the curve above three times, with the tile counts in a different order each time (`--tiles 4 1 3 2`), and keep the JSON. Report median, p99 and the spread. If 16 tiles is again several times 9 tiles, find why before anything else: read the card time per frame and the placements, and run with `--no-rays`.
2. The same at 1080p native and 2560x1440 native and from 1080p (`--render-scale 0.75`), 9 tiles, to put the plan's ratios against the 3060 Ti.
3. `structures_mb` and `scratch_mb` per tile on NVIDIA. If a structure is far from 315 bytes a triangle, the memory table of the plan changes.
4. The arrival frames: `worst_spikes` of each run, with `--processes 2` and with threads.
5. Then the plan's order: merge `vk-combined` and `vk-citylod`, freeze the interfaces of section 7, and start A, F and I.
