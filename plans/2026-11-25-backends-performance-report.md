# Backends change, performance comparison

**One workload is still over +3%: the opengl_towns breton walk has the same CPU ms per frame but a heavier tail (p95 +6%, p99 +3.6%, frames over 16.7 ms 4% to 9%, worst frame 80 to 198 ms), caused by tile-arrival frames that do more per-shape setup. twig-bb is fixed (-0.9% at 1080p, +0.6% at 4K); nothing is over 10%.**

## What was compared

- before: openglcontext `df786aec`. before-towns: `df786aec` plus `river-probe` and `draw-cost-temporal` (temporal visibility off). after: `develop` at `ae275e93` (mirror probes, draw-cost port, the twig-bb fix from `fix-twig-cost`; temporal visibility off).
- Same for every run: PyOpenGL (its ES and GL_KHR_debug commits are off the desktop-GL path measured here), project code, content, machine, display. Engine selected with `PYTHONPATH=<tree>` and read back from each run.
- Every run: hidden GLFW window, `OPENGLCONTEXT_NO_VSYNC=1`, shadow cascades 3, IBL full, seed 1, GPU lock plus quiet check, before and after alternating inside one lock sitting, no other load during sittings. twig-bb replays one recorded scripted match (oa_dm3, 3 bots); glisteel replays one recorded autopilot drive (ashdown); hill-runner is the demo from 3.2 km at 24 m/s (45 s after a 20 s warm-up); the towns are `tools/walkthrough.py` walks.
- CPU ms per frame is `time.thread_time` of the main thread between frame ends (hook outside the engine). Cell: CPU ms/frame median (min to max over runs) / p99 frame ms / share of frames over 16.7 ms. Rows use sittings with both engines (towns: before-towns and after paired; the before column is three earlier sittings).

## Tables

Towns walk, 3840x2160 (CPU ms/frame median (min-max) / p99 ms / % frames over 16.7 ms)

| row | before | before-towns | after |
|---|---|---|---|
| tiles-breton | 13.4 (13.2-20.2) / 20.4 / 9% (n=3) | 12.5 (12.4-12.7) / 18.8 / 4% (n=3) | 12.5 (12.4-12.7) / 19.4 / 9% (n=3) |
| tiles-fantasy-city | 17.7 (17.4-17.7) / 43.2 / 55% (n=3) | 16.0 (15.7-16.0) / 34.8 / 46% (n=3) | 15.3 (15.2-15.4) / 29.8 / 41% (n=3) |
| tiles-fantasy-hamlet | 13.4 (12.8-14.0) / 22.0 / 12% (n=4) | 12.3 (12.3-12.3) / 18.4 / 5% (n=3) | 12.1 (12.0-12.1) / 18.6 / 5% (n=3) |

hill-runner demo, 3840x2160

| row | before | after |
|---|---|---|
| seed 1, start 3200 m, 24 m/s, 45 s | 12.2 (12.1-12.2) / 24.9 / 12% (n=3) | 12.0 (12.0-12.1) / 25.4 / 10% (n=3) |

twig-bb replay of a scripted match on oa_dm3, 3 bots

| row | before | after |
|---|---|---|
| 1920x1080 | 10.9 (10.8-10.9) / 17.0 / 1% (n=6) | 10.8 (10.7-10.9) / 16.9 / 1% (n=6) |
| 3840x2160 | 10.9 (10.8-10.9) / 17.2 / 1% (n=3) | 10.9 (10.9-10.9) / 17.1 / 1% (n=3) |

glisteel replay, ashdown, autopilot

| row | before | after |
|---|---|---|
| 1920x1080 | 38.5 (37.9-38.6) / 123.3 / 100% (n=3) | 38.1 (37.5-38.4) / 127.6 / 100% (n=3) |
| 3840x2160 | 40.5 (39.9-41.3) / 127.6 / 100% (n=3) | 40.4 (40.3-40.8) / 127.4 / 100% (n=3) |

## Reading

- twig-bb: after against before is -0.9% (six sittings, -1.3% to 0.0%) at 1080p and +0.6% at 4K (three). cProfile over 600 replay frames: 91.7k Python calls per frame against 100.0k before (the fix agent: 91.6k against 99.9k, +0.4% CPU), which agrees. The same replay on `7f9f9751` was +10.7% and +11.4%, with 118.8k calls per frame.
- The 11% came from the draw-cost port's per-frame `_looksOf` walk over all 547 walked paths (57 drawn); the fix asks only the paths whose shape state moved. The earlier +6% on `36edbe96` (render-protocol layer, `shapestate`) is gone with it.
- Synthetic scenes from the fix agent's table (150 spheres 3.75 to 0.53 ms, sun shadow 5.30 to 0.83 ms, moved every frame 5.24 to 2.97 ms) are faster than the original too.
- Breton, the one finding: CPU median 12.5 ms on both (paired ratio 1.006); fps 80 on both. The tail differs: p95 17.5 against 16.5 ms, p99 19.4 against 18.8, worst 193 to 199 ms against 79 to 83. The hitches fall at the same route points (124, 156, 308, 357, 468 m) on both engines and are single frames of pure main-thread CPU: 70 to 80 ms before-towns, 105 to 200 ms after (468 m: 73 to 198).
- Cause of the breton tail (cProfile of slow frames, one before-towns frame against four after): a frame where tiles arrive spends more per new shape. `shapestate.watch` runs 347 times and `make_shape_draw` 176 times in the slow frame; pydispatch `connect` makes 8.0k calls against 5.0k, `saferef` 7.6k against 5.0k, `vrml getFields` scans 25.7k against 0.1k. The per-shape state and draw records are built when a shape first draws. The `7f9f9751` breton run had the same tail (worst 149 to 156 ms), so the fix did not touch it.
- Towns, after against before-towns, CPU per frame: hamlet -1.8%, breton +0.6%, city -3.9%; city p99 29.8 against 34.8 ms and share over 16.7 ms 46% to 41%. After against `df786aec`: hamlet -10%, breton -7%, city -14%.
- hill-runner at 4K: 12.0 against 12.2 ms (-1.1%), p99 25.4 against 24.9 (+2%, inside the run spread). glisteel: -0.9% at 1080p, -0.4% at 4K; the main thread and tile workers set its 38 to 40 ms frame.
- No town sample passes `walkthrough.py` on any engine (p99 above 16.7 ms or a second under 60 frames). Not measured: the EGL 8-bit config and the compat-pass state forgetting (every run used GLFW).

## Files

`/tmp/claude-1000/-workspaces-OpenGL-dev/78462443-3672-4b51-8eef-707026871bf3/scratchpad/bench-compare/`: `bench.py`, `run_one.py`, `hook/sitecustomize.py`, `twigrun.py`, `report_tables.py`, per-run JSON and sidecars in `runs/`, earlier after runs in `runs-old-after-36edbe96/` and `runs-old-after-7f9f9751/` (`report-7f9f9751.md` is the previous report), profiles in `prof/`.

## Update: tile arrival (develop 94fb2ef1)

The breton walk's worst frame was 194 ms on `ae275e93` and is 84 ms after the tile-arrival work (before-towns: 80 ms). The five hitches at 124, 156, 308, 357 and 468 m cost 68 to 84 ms, as before-towns (64 to 82). Three sittings each, 3840x2160, real GPU, before-towns / develop `ae275e93` / fix, median of sittings:

| walk | median ms | p99 ms | worst ms | over 16.7 ms |
|---|---|---|---|---|
| breton | 12.51 / 12.48 / 12.49 | 18.83 / 19.04 / 19.16 | 80 / 195 / 84 | 4.9% / 6.7% / 7.2% |
| fantasy-city | 16.01 / 15.43 / 15.51 | 35.2 / 29.6 / 29.5 | 358 / 536 / 398 | 45.8% / 42.4% / 43.1% |
| hamlet | 12.42 / 12.02 / 12.08 | 18.5 / 18.7 / 18.8 | 35 / 61 / 40 | 5.9% / 5.5% / 5.4% |

What changed: each shared node is connected once for all the shapes that read it, an appearance's look is computed once for its shapes, a texture's first upload no longer clears the state of every shape holding it, and a parsed tile's shape states are made on the loader thread.

Open:

- The share of breton frames over 16.7 ms is 7.2% against 4.9% before-towns and 9% on `df786aec`. It is not made in the arrival frames; in the stretches that carry it, frames alternate between about 12 and 17 ms with every stage 1.2 to 1.8 times slower and identical call counts. The cause is not found.
- Arrival frames still make GL objects on the render thread (1,078 `glBufferData` calls for a tile); `backgroundUploads` is off by default.
- glisteel worst frames were 303 to 510 ms against 277 ms on before-towns in the tile-hitch agent's sittings, and its median there was 41.0 against 38.5 ms; the benchmark above has glisteel level with `df786aec`. The two sets of sittings disagree and need a joint run.
