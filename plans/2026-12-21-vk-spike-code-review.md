# Vulkan spike code review: simplicity, cleanliness and performance, 2026-12-21

Status: review only; the findings but S-4 are open, each with a resolution line checked on 2026-12-27, and S-1 to S-5 and A-1 on 2026-12-28. Reviewed commit: `openglcontext` `53040ae8c` on branch `vk-spike` ("frame_bench docs: the grass cards and line ends of the hero town bake"). Line numbers are at that commit.

Correctness and picture quality at an earlier commit were reviewed in [2026-12-09-vulkan-raytracing-review.md](2026-12-09-vulkan-raytracing-review.md), and backend structure in [2026-11-24-rendering-backends-review.md](2026-11-24-rendering-backends-review.md). Whole passes that may be removable are listed in [FRAME-SIMPLIFICATION.md](FRAME-SIMPLIFICATION.md). This review does not repeat those items. It covers the shape of the code on the current `vk-spike` head, the Python and host-side frame path, and the boundaries between the render interface, the passes and the Vulkan backend.

## Scope and method

- Read end to end or in depth: `OpenGLContext/passes/webgpupass.py`, `webgpuscene.py`, `webgpurays.py`, `webgpuscreenpass.py`, `webgpumaptable.py`, `webgpumaterial.py`, `webgpurayfilter.py`, `webgpurayocclusion.py`, `webgpurayshadows.py`, `webgpurayreflections.py`, `webgpuscreenapply.py`, `webgpuoit.py`; `OpenGLContext/render/{device,state,slang}.py`; `OpenGLContext/backends/vulkan/{device,submission,memory,placement,shaders,pipelinecache,quirks,acceleration,raytracing}.py`; the native recorder in `native/render_core/src/*.rs`; and the outlines of the remaining `OpenGLContext/passes/webgpu*.py` modules.
- Metrics gathered by reading and with small AST/grep scans: `passes/webgpu*.py` has 60 modules and 26,074 lines, of which `webgpupass.py` is 8,138, `webgpuscene.py` 2,021 and `webgpurays.py` 1,699. The Vulkan backend is 5,591 lines, `OpenGLContext/render` 7,231, `OpenGLContext/renderapi/webgpu` 1,508 and `native/render_core/src` 2,241.
- AST measurements: `WebGPUPass._reset_device_state` assigns 231 attributes in 367 lines (`webgpupass.py:1692-2058`); `draw_frame` is 239 lines, `shape_draws` 237, `_prepare_part` 218, `pipeline` 197 and `encode` 175. Branch complexity is highest in `draw_frame`, `pipeline`, `shape_draws`, `_prepare_part` and `FrameRays.update` (132 lines).
- Grep counts: 31 non-definition `create_pipeline` calls (27 in passes), 46 non-definition `create_bind_group` calls (43 in passes), 162 `.tobytes()` calls in `passes/`, 121 `np.array([` sites in `passes/`, 23 `release()` methods in 19 `webgpu*.py` modules, 15 `debug_textures()` methods, and 70 reads and 62 assignments of the pass mode flags in `webgpupass.py`.
- No tests, renderer runs, GPU profiling or benchmark runs were made for this review. Statements about cost are from the code's allocation and call counts; the ordering in "Order of work" names the measurements to take before and after each change.

## What is working

- `OpenGLContext/render/device.py` is an API-neutral interface, and `WebGPUPass` draws through it unchanged on WebGPU and Vulkan. Slang is the single source for WGSL and SPIR-V, with committed builds, a manifest digest and a compiler version check (`render/slang.py`, `backends/vulkan/shaders.py`).
- `ScreenPass` and `ComputeScreenPass` (`passes/webgpuscreenpass.py`) give full-screen and ray passes one shared implementation of pipelines, triple-buffered uniform blocks, input bind-group caching and target release. The other pass modules are thinner for it.
- Scene packing and matrix helpers in `webgpuscene.py`, material packing in `webgpumaterial.py`, and the ray scene/block model in `webgpurays.py` are mostly device-free and can be tested without a window. The static store in `webgpustore.py` uses columns and whole-array runs rather than per-shape Python work.
- The Vulkan backend has considered pieces: `Timeline` (`backends/vulkan/submission.py`) batches submissions and retires staging resources by submission number; `MemoryPool` and placement choose memory types per usage; `_programs` and `set_layout` cache programs and descriptor-set layouts; pipeline binaries are kept in a driver pipeline cache; validation and audit hooks exist.
- The native `render_core` has parity tests against the NumPy paths (`tests/unit/test_render_core*.py`), and ray joins and texture-table updates keep explicit version/serial state for cache invalidation.

## Status

<!-- status-board:start -->
| status | findings |
|---|---|
| open | 25 |
| in-progress | 0 |
| fixed | 1 |
| deferred | 0 |
| not-reproduced | 0 |
| declined | 0 |
| total | 26 |

Not yet fixed or settled: S-1, S-2, S-3, S-5, S-6, S-7, C-1, C-2, C-3, C-4, C-5, C-6, P-1, P-2, P-3, P-4, P-5, P-6, P-7, A-1, A-2, A-3, A-4, A-5, A-6.
<!-- status-board:end -->

## Summary

| ID | Area | Finding | Effort |
|---|---|---|---|
| S-1 | Simplicity | `WebGPUPass` device state is a 231-attribute bag | M |
| S-2 | Simplicity | Pass mode is 14 mutable flags with three hand-maintained keys | M |
| S-3 | Simplicity | `draw_frame` is 239 lines with manual state save/restore | M |
| S-4 | Simplicity | `pipeline()` is a 197-line kind switch behind a 34-element key | M-L |
| S-5 | Simplicity | `shape_draws` and `_prepare_part` mix several stages | M-L |
| S-6 | Simplicity | `FrameRays.update` uses positional tuples as records | M |
| S-7 | Simplicity | Target lifecycle and cache boilerplate repeated in passes | S-M |
| C-1 | Cleanliness | Shader caches do file, path and hash work before lookup | S |
| C-2 | Cleanliness | Uploads copy buffers twice before Vulkan | S |
| C-3 | Cleanliness | Fixed-size blocks are packed through temporary NumPy arrays | S |
| C-4 | Cleanliness | Byte strings are identity keys in hot paths | M |
| C-5 | Cleanliness | Buffer growth logic duplicated with a side effect | S |
| C-6 | Cleanliness | Draw row layouts are positional magic | S-M |
| P-1 | Performance | No Python-level cache for pipelines or pipeline layouts | S-M |
| P-2 | Performance | Bind-group and texture-table updates rebuild more than changed | M |
| P-3 | Performance | Per-frame uniform buffers are rewritten and staged every frame | M |
| P-4 | Performance | `Ranges` and `MemoryPool` allocate NumPy arrays per alloc/free | S |
| P-5 | Performance | `Timeline.stage` scans free staging buffers linearly | S |
| P-6 | Performance | Ray scene signatures copy records; standalone tracer rebuilds per call | M/S |
| P-7 | Performance | Per-draw encoder path allocates keys, closures and containers | M |
| A-1 | Architecture | Split `WebGPUPass` into planning, resources and encoding | L |
| A-2 | Architecture | Make pass mode and pipeline selection explicit data | M-L |
| A-3 | Architecture | Separate pipeline state from GL context state in `render/state.py` | M |
| A-4 | Architecture | Keep core `Device` small and fast-path recording optional | L |
| A-5 | Architecture | One resource-cache and lifecycle service | L |
| A-6 | Architecture | One owner for each native/Python computation | L |

## Simplicity

S-1. `WebGPUPass` keeps device state in a 231-attribute bag

- Resolution: open, partly: `DevicePass` stores 87 attributes and `_reset_device_state` (`passes/device/devicepass.py`) is 158 lines; the stages and drawers it was split into own the rest
- Evidence - `_reset_device_state` (`OpenGLContext/passes/webgpupass.py:1692-2058`, 367 lines) assigns 231 attributes on `self`. `PERSISTENT` (`:1671`) names the nine attributes that survive a device change. GPU objects, tables, buffers, plans, scene walk state, temporal state and screen-space passes all share one namespace.
- Impact - Every method can read or write any state. Checking what a new device clears means reading a 367-line method, and adding a cached field means remembering whether it belongs in `PERSISTENT` and whether `_reset_device_state` resets it. Logic that only plans draws or picks a pipeline still needs most of `self` to be populated.
- Change - Group the fields into a small number of owned objects: a `DeviceResources` dataclass holding GPU objects and per-device tables that a device change discards wholesale, a `FrameState` object for the per-frame mode and scratch values, and named objects for slow-changing scene/history state. A mechanical first step is to collect fields into dataclasses without changing logic. `_begin_encoding` then resets or replaces `FrameState` rather than assigning 20 attributes.
- Effort - M.

S-2. Pass mode is 14 mutable flags with three hand-maintained keys

- Resolution: open, partly: `PassState` and `PassReads` (`passes/device/passstates.py`) hold what a pass is and reads, and a pipeline is keyed by `DrawTraits` and `PassState`; `draw_kind()` lists its terms by hand
- Evidence - `_begin_encoding` (`webgpupass.py:2274-2285`) resets thirteen of the mode flags and the read slots. `_sighting` is set around the sighting pass and reset in `_reset_device_state` (`:1813`, `:1843`). The full set appears in the pipeline key (`:6726-6732`, 34 elements), `draw_kind()` (`:7921-7926`, 22 elements) and `run_flags()` (`:7928-7932`, 17 elements), with slightly different projections in each (`self._hdr and draw.kind != 'shadow'`, `self._over_prepass and draw.prepassed and (1 + (self._masking and self.traced_past_mask))`, and so on).
- Impact - A new pass mode or draw-dependent term must be added to three keys and to the branch chain in `pipeline()`. A term missing from one key reuses a pipeline or bind group made for other state. Because `draw_frame` mutates individual flags around blocks of code, one missed restore leaks a mode into later passes.
- Change - Define an immutable `PassMode` value (frozen dataclass or NamedTuple of booleans and small enums) and set one `self._mode` per pass. Generate the pipeline key, group key and pipeline specification from that one value and the draw. The three key builders then share a definition instead of restating flags.
- Effort - M, with A-2 as the follow-through.

S-3. `draw_frame` is 239 lines of orchestration with manual state save and restore

- Resolution: open, `draw_frame` is 249 lines, with the state of each pass a `PassState` value and nothing to restore
- Evidence - `draw_frame` (`webgpupass.py:2287-2525`) has a branch complexity of about 121. It resets encoding state and then manually changes and restores pass state around blocks, for example `self._hdr = False`, `self._reading_backdrop = None`, `self._reading_scatter = None`, `self._shadow_slot = self._shadow_off_slot` at `:2330-2333`, with similar resets before layer draws, mirror views and the main part. The body nests loops over generated plans, layer draws, stack parts, captures, mirror views and centres, and conditionally encodes many optional passes.
- Impact - Pass order and the state each pass expects are held in local variables and mutable attributes across 240 lines. A change to one stage requires understanding the surrounding branches and the effect of early exits on state.
- Change - Split the body into named methods that take the frame plan and device and record one group of work (`encode_shadow_layers`, `encode_mirrors_and_captures`, `encode_parts`, `encode_screen_space`, `encode_overlay_and_resolve`), and hold temporary mode/read-slot changes in a small context manager or in a fresh `PassMode` per stage so restore is not manual. Extract first without changing the order of recorded commands; the existing parity and frame tests then guard the split.
- Effort - M.

S-4. `pipeline()` is a 197-line kind switch behind a 34-element key

- Resolution: fixed 11b013da2: `DevicePipelines.pipeline` is 15 lines keyed by `(DrawTraits, PassState)`, and `describe` (`passes/device/drawpipelines.py`) is a pure function from the two to a pipeline description
- Evidence - `pipeline()` (`webgpupass.py:6721-6917`) builds a 34-element tuple from draw fields and mode flags, then selects program entries, vertex layouts, bind-group layouts, pipeline state, color/depth formats and shader constants through an `if`/`elif` chain over `draw.kind` and mode combinations. `draw_kind()` repeats a 22-element subset for bind-group keys.
- Impact - Adding a draw kind or a mode variant touches the key, the branch chain and possibly `draw_kind()`, `shared_groups()` and `bind_object()`. The keys are unlabelled tuples, and expressions such as `draw.kind != 'shadow'` and `draw.prepassed` recur in several places with no shared definition.
- Change - Give each draw kind a builder that returns a `PipelineSpec` (program, layouts, groups, topology, depth, formats, constants, fixed pipeline state), composed with the few mode flags that actually change variants. Build the cache key from the same inputs the spec reads. Put the builders in a module that imports no device so kinds and modes can be tested without a window. Keep the current cache as the fast path.
- Effort - M-L; depends on S-2.

S-5. `shape_draws` and `_prepare_part` mix several stages in one function

- Resolution: open, `shape_draws` (`passes/device/shapestage.py`) is 279 lines and `_prepare_part` 280
- Evidence - `shape_draws` (`webgpupass.py:4583-4819`, 237 lines) updates held worlds, walks or patches retained scene data, groups crowd shapes, prepares static-store entries and constructs draws. `_prepare_part` (`:3216-3433`, 218 lines) reads frame options and environment, builds per-part state and frame blocks, prepares draws and stores plans. `prepare` (`:2854-2930`, 77 lines) sets up frame-wide options and coordinates the parts.
- Impact - Each function needs a context and much of the pass state to exercise, so changes to tracking, batching or draw construction cannot be tested separately. The long functions also hide which locals are inputs and which are cached on `self`.
- Change - Split along the existing stages: update the held walk/store, build draw rows from entries (including instancing and crowd batching), attach materials/resources/motion, and build the frame block. Keep a short orchestrator in the pass. The stage functions that take arrays and entries can be tested directly.
- Effort - M-L.

S-6. `FrameRays.update` uses positional tuples as record types

- Resolution: open, `FrameRays._fixed` and `_steady` are positional tuples
- Evidence - `OpenGlContext/passes/webgpurays.py:989-1120` (`update`, 132 lines, complexity about 63) stores and reads bare tuples: `self._fixed = (token, seen, placed, wanted)` (`:1048`), then `self._fixed[0]`, `held[2], held[3]` (`:1053`), `self._steady[0] == self._state()` and `self._steady[1]` (`:1054`, `:1072`). The update combines fixed, moving, refit, fresh-part and steady branches, and `_place_parts_changed`/`_gather`/`_join_batch` call into the same mutable structures.
- Impact - Field meanings depend on nearby code comments. Adding a state field means updating every index and assignment. The early-exit condition at `:1072-1074` combines six checks across records, state versions, placements, pending builds and actions; its cases are not visible as separate behaviours.
- Change - Declare the state records as `NamedTuple` or dataclasses (`_FixedState`, `_SteadyState`, and explicit fields on `_MovedSet` and `_HeldParts`), split fixed and moving updates into methods that return the next state, and name the "nothing changed" condition in a predicate. Keep the existing cache tokens and versions unchanged.
- Effort - M.

S-7. Target lifecycle and cache boilerplate is repeated in pass modules

- Resolution: open, each pass still sizes and releases its own targets
- Evidence - 19 `OpenGLContext/passes/webgpu*.py` modules define 23 `release()` methods and 15 `debug_textures()` methods. Size-change handling and ping-pong target ownership recur, for example `RayGuide.run` (`webgpurayfilter.py:103-114`), `RayFilter.fit` (`:182-191`), `TracedOcclusion._fit` (`webgpurayocclusion.py:65-72`) and `RayReflections` init/run/release (`webgpurayreflections.py:151-207`). `ScreenPass` already centralizes triple-buffered uniform blocks, input bind-group caching and `release()` (`webgpuscreenpass.py:67-111`).
- Impact - Each pass decides when to free targets, clear bind groups and reset history on a size or device change. Callers have to invoke every pass's `release()`, and a missed call leaves bind groups referring to replaced textures.
- Change - Provide a small reusable target-set/ping-pong helper that owns size checks, recreation, history reset, release and a debug dictionary, and use it in passes whose lifecycle matches. This is a subset of A-5; keep bespoke code in passes with genuinely different histories.
- Effort - S-M.

## Cleanliness

C-1. Cached shader lookups do file, path and hash work before the cache check

- Resolution: open, `slang.load` reads the module in `languages_of` before looking in `_loaded`; `compile_wgsl` looks for naga and hashes first
- Evidence - `OpenGLContext/render/slang.py:297-324`: every `load()` runs `path.is_file()` (`:301`) and `languages_of(path, defines)` (`:303`), which reads the `.slang` file and scans it with regexes (`:189-198`), before it checks `_loaded.get(key)` (`:307-309`). On a hit, the manifest and digest work is skipped. `OpenGLContext/backends/vulkan/shaders.py:96-117`: `compile_wgsl` calls `translator_found()` (`:103`, which reads environment options and runs `shutil.which` at `:66-69`) and hashes the constants and full WGSL source with SHA-256 (`:115`) before `_translated` checks `_compiled` (`:78-80`). `compile_glsl` hashes the full source (`:127`) before its lookup (`:128`).
- Impact - A cache hit still pays a filesystem stat and source read, or a source hash and a `which` lookup. Module programs are requested when pipelines are created, so this is startup, reload, multi-view and pipeline-rebuild cost rather than per-draw cost, but it is avoidable work on every hit.
- Change - Build the cache key first from `(directory, compiled, module, defines, language)` and return a hit before touching the filesystem or environment. Validate module existence, language coverage, compiler presence and source hashes only on a miss. Cache `languages_of` by path metadata or record each variant's allowed languages in the manifest. In `compile_wgsl`/`compile_glsl`, check the cache before `translator_found()` or hash a caller-provided source id when the caller already owns one.
- Effort - S.

C-2. Uploads copy buffers twice before reaching Vulkan

- Resolution: open, `upload` passes `bytes()` copies to `write`
- Evidence - `WebGPUPass.upload` fills a `bytearray` and then passes `bytes(blocks)`, `bytes(packed)` and `bytes(blocks_packed)` to `.write()` (`webgpupass.py:7022-7034`, `:7054-7057`, `:7064-7069`). `VulkanBuffer.write` (`backends/vulkan/device.py:1350-1362`) calls `_bytes_of` (`:1278-1284`), which wraps the bytes in a memoryview and only copies for a non-contiguous view. `Buffer.fill` and `Timeline.stage` accept a contiguous memoryview or `bytearray` directly. `upload_instances` also joins bytes objects with `b''.join` (`:7114`), and `upload_mappings` builds offsets and writes distinct mapping blocks every frame (`:7138-7162`).
- Impact - The whole per-frame object, frame and shadow data is copied into a temporary `bytes` object on every frame, and the receiving side makes no use of the copy's immutability. This adds host memory bandwidth and allocation to the upload path.
- Change - Pass the `bytearray` or a memoryview over a reusable buffer directly to `write`/`fill`/`stage`, converting only when a caller supplies a non-contiguous array. Keep a reusable buffer per upload target where sizes are stable. Make `Buffer.write`'s documented input type state that contiguous bytes-like objects are accepted without copying.
- Effort - S.

C-3. Fixed-size blocks are packed through temporary NumPy arrays

- Resolution: open, `passes` has 131 `np.array([` sites
- Evidence - 121 sites in `OpenGLContext/passes` build a small array with `np.array([...], dtype=np.float32).tobytes()`. Per-pass blocks include `webgpurayshadows.py:147`, `:218`, `:297`, `:301`; `webgpurayreflections.py:100-102`; `webgpurayocclusion.py:82`; `webgpuscreenapply.py:39-41`; `webgpurayfilter.py:67-68`. `webgpuscene.py` does the same in `object_tail`, `with_pick_id`, `scoped_tail`, `panorama_tail`, `pack_glass`, `pack_frame` and other helpers (`:269-304`, `:346-350`, `:501-512`, `:992-1053`).
- Impact - Each call creates an ndarray, fills it from Python scalars and converts to bytes. Most calls are per pass per frame, not per draw, but they add Python-to-NumPy overhead and spread the fixed binary layouts across many literal tuples.
- Change - Use `struct.Struct('<...f')`/`struct.pack` or a small packing helper writing into a preallocated `bytearray` for fixed blocks of floats and integers. Keep NumPy for matrices and vectors already held as arrays. The `Struct` objects double as a single declaration of each block's layout.
- Effort - S.

C-4. Byte strings are used as identity keys across hot paths

- Resolution: open, `webgpurays.py` and `vulkan/acceleration.py` still key and compare by `tobytes()`
- Evidence - `webgpurays.py` converts transforms to bytes inside placement loops: `places[owner].tobytes()` (`:1232`, `:1252`), `each.transform.tobytes()` when joining (`:1341`), `place.transform.tobytes()` (`:1531`), and `np.asarray(world, np.float32).tobytes()` when gathering casters and seen placements (`:1556`, `:1574`). `webgpuscene.inverse_of` keys a global cache by `(dtype, shape, matrix.tobytes())` (`webgpuscene.py:205-221`). `webgpurayreflections.lit_by` returns light rows converted with `tobytes()` (`:82-89`). `VulkanRayScene.set` computes `records.tobytes()` as its change signature (`backends/vulkan/acceleration.py:624`), and `TopLevel.build`/`_follow` do the same (`:352`, `:534`). `RayTracer.set_scene` includes `np.asarray(each.transform, dtype=np.float32).tobytes()` in its signature (`backends/vulkan/raytracing.py:214-216`).
- Impact - A 4x4 transform becomes a 64-byte copy and a hash on every placement and join lookup. Equal matrices built through different operations can differ in the last bits and miss the cache. Several modules implement their own definition of matrix identity.
- Change - Give placements and matrices a hashable identity where they are created: a precomputed key on `RayPlacement`, `RayColumns` and scene rows, or a version token on the row and scene. Cache inverse matrices by that identity or by source object plus version. For unchanged NumPy rows, keep the row object and its precomputed key together instead of recomputing bytes per lookup.
- Effort - M.

C-5. Buffer growth logic is duplicated with an easy-to-miss side effect

- Resolution: open, `upload` and `upload_states` repeat the growth rule and `_groups.clear()`
- Evidence - `WebGPUPass.upload`, `upload_states`, `upload_instances` and `upload_parts` repeat `if buffer is None or buffer.size < needed: buffer = device.create_buffer(..., max(needed, 2 * held)); self._groups.clear()` at `webgpupass.py:7018-7021`, `:7050-7053`, `:7061-7063`, `:7080-7082`, `:7087-7089`, `:7094-7096`, `:7117-7119` and `:7133-7135`. Clearing `self._groups` is required because cached bind groups name the old buffer, and it is written separately at each site.
- Impact - A new buffer type has to copy the growth formula and remember to invalidate bind groups. Missing the invalidation leaves groups holding the old buffer. The eight copies also differ in usage flag, alignment and capacity floor.
- Change - Add one growth helper or `GrowableBuffer` wrapper that owns device, usage, size, capacity rule and invalidation callback. Call sites become one line per buffer, and the helper can also track the change token for P-3.
- Effort - S.

C-6. Draw row layouts are positional magic

- Resolution: open, partly: run and mesh rows are flat integer lists with `RUN_ROW_WIDTH` and `MESH_ROW_WIDTH`; the fields are positional
- Evidence - `encode()` (`webgpupass.py:7660-7834`) fills run rows with five values (`:7741`) and mesh rows with ten values (`:7771-7781`), with literal row kinds (`0`, `1`, `2`) selecting variants. The field meanings live in `render/device.py` constants `RUN_ROW_WIDTH`/`MESH_ROW_WIDTH`, in the Vulkan and WebGPU row readers, and in `native/render_core/src/record.rs`. Other positional state appears in `webgpupass.py` tuples and in `webgpurays.py` (S-6).
- Impact - Changing one field means matching edits in the Python row builders, the width constants, both backends and the Rust recorder. A wrong field order is only caught by an end-to-end draw test.
- Change - Define named fields or small `RunRow`/`MeshRow` builders in `render/device.py`, or a structured dtype, and have `encode()` call them. Replace row-kind integers with named constants at minimum. Add a width assertion when rows cross the device boundary.
- Effort - S-M.

## Performance

P-1. `VulkanDevice.create_pipeline` has no Python-level cache, and each call makes a fresh pipeline layout

- Resolution: open, `create_pipeline` has no cache and makes a `VkPipelineLayout` on each call
- Evidence - Programs are cached by `ProgramDescription` in `_programs` (`backends/vulkan/device.py:820-826`), and descriptor-set layouts in `_set_layouts` (`:864-883`). `create_pipeline` (`:911-977`) and `create_compute_pipeline` (`:897-909`) are not cached. Every call builds the `VkGraphicsPipelineCreateInfo`, builds vertex bindings and attributes, calls `_pipeline_layout` (`:885-890`), which always creates a new `VkPipelineLayout`, and calls `vkCreateGraphicsPipelines`. There are 31 non-definition `create_pipeline` calls across the tree, and separate local caches in `WebGPUPass._pipelines` (`:6733`, `:6913`), `ScreenPass` (`webgpuscreenpass.py:115-119`), `webgpuoit.Targets` (`webgpuoit.py:62-78`) and other pass modules.
- Impact - Two passes or views that describe the same pipeline create it twice, and a pass clearing its local cache pays pipeline creation again. Driver pipeline caches save shader compilation and binary creation, but not the host-side validation, info building and `vkCreateGraphicsPipelines`/`vkCreatePipelineLayout` calls or the duplicate layout objects. `VkPipelineLayout` objects are owned per pipeline with no sharing between equal set layouts.
- Change - Cache pipelines on the device by `PipelineDescription` (the frozen description is already hashable), alongside `_programs`. Cache `VkPipelineLayout` by the tuple of set layouts, and let pipelines share it. Keep pass-level dictionaries only if they avoid key construction, or replace them with device lookups. Add tests that two equal descriptions return the same pipeline and layout, and an audit/counter test that `vkCreateGraphicsPipelines` runs once.
- Effort - S-M. First candidate to measure on the CPU frame path.

P-2. Bind group creation and texture-table updates rebuild and rewrite more than changed

- Resolution: open, partly: `update_texture_table` copies the table in one piece and writes the changed places; `create_bind_group` and the per-place writes are as described
- Evidence - `create_bind_group` (`backends/vulkan/device.py:1016-1078`) builds `slots` and `given` dictionaries and compares sets for every call, allocates a descriptor set through `descriptor_set` (`:979-1014`) and calls `vkUpdateDescriptorSets` for all entries. There are 46 non-definition `create_bind_group` calls (43 in passes). `descriptor_set` scans pools backwards, skips pools marked full after an exception, and creates a new 256-set pool (`:979-1001`) on a `VkErrorOutOfPoolMemory` or `VkErrorFragmentedPool`. `update_texture_table` (`:1096-1138`) rebuilds the entry list and, if the group may still be read by a submission, allocates another descriptor set, copies every other binding plus the whole texture table as ranges (`:1122-1128`), then writes each changed place as its own `VkWriteDescriptorSet` (`:1129-1136`). On the free path it mutates `group.entries` in place. `MapTable.sync` batches changes by group, but still enters this path.
- Impact - Every new group pays dictionary/set building and descriptor allocation. Every texture-table change during frames in flight allocates a set and copies the full table even when one entry changed, then writes each changed place separately. Exception-driven pool growth adds pool creation and a retry path that only runs at capacity boundaries.
- Change - Validate and precompute descriptor templates once per `(set layout, group index)` and keep them with the layout; group creation then allocates the set and fills the template. For texture tables, record changed places in sorted order: write changed places with a minimal write list and copy unchanged contiguous ranges once per binding. Reuse a free set from a per-layout free list, and track pool capacity with an allocation count or suballocate from larger pools instead of catching pool errors.
- Effort - M.
- Test - Count descriptor sets allocated and `vkUpdateDescriptorSets` calls for repeated frames with one changing map.

P-3. Per-frame uniform buffers are rewritten and staged every frame

- Resolution: open, `upload` writes the object, frame and shadow buffers on every call
- Evidence - `upload` writes `_objects`, `_frame_buffer` and `_shadow_buffer` on every frame (`webgpupass.py:7022-7034`, `:7054-7057`, `:7064-7069`) with no check for unchanged contents. `upload_mappings` recomputes `mapping_bytes(texturemapping.IDENTITY)` and writes the distinct mapping blocks each frame (`:7138-7162`); `upload_instances` joins and writes instance data each frame (`:7114-7120`); `upload_parts` writes indirect records each frame (`:7123-7136`). `VulkanBuffer.write` (`backends/vulkan/device.py:1350-1362`) takes the direct mapped `fill` path only when `timeline.finished(self.used)`; while the buffer may be read by a submission in flight it records `_copy_in` (`:1364-1372`), which stages a copy through `Timeline.stage` and a `vkCmdCopyBuffer`. `WebGPUPass`'s buffers are single-buffered, unlike `ScreenPass`'s three rotating uniform buffers (`webgpuscreenpass.py:77-96`).
- Impact - With frames in flight, the per-frame uniform writes go through staging plus copy commands rather than direct host writes. For a still view or unchanged shadow/frame blocks, the bytes are recomputed, staged and written again every frame. The Python pack loops (object blocks, per-draw offsets, mapping offsets) also do per-draw work every frame.
- Change - Rotate per-frame uniform buffers or allocate per-frame regions, as `ScreenPass` does, so the current frame writes a buffer that has finished on the GPU and takes the direct map path. Attach a version or change token to each block (camera/view changes, shadow settings, draw set/material changes) and skip writes when the token and bytes are unchanged. Keep the staging path for device-local storage. Reuse bytearrays and avoid the extra `bytes()` conversion (C-2).
- Effort - M.

P-4. `Ranges` and `MemoryPool` allocate NumPy arrays on every allocation and free

- Resolution: open, partly: `Ranges.take` refuses a request longer than the longest free range without a scan; it still allocates NumPy arrays, and `MemoryPool.release` searches the blocks
- Evidence - `Ranges.take` (`backends/vulkan/memory.py:41-66`) computes `starts = (offsets + ...)` and `fits = starts + size <= ...` arrays on every request and rebuilds `_offsets`/`_lengths` with `np.concatenate` of slices plus new `np.array` pieces. `Ranges.give` (`:68-84`) also concatenates arrays each free. `MemoryPool.release` (`:139-143`) finds the block with `next(each for each in blocks if each.handle == allocation.handle)`.
- Impact - Each buffer/image allocation or release creates several small NumPy arrays and concatenated copies. Streaming scenes and per-frame target replacement call these paths repeatedly. NumPy vectorisation pays off when a block has many free ranges; typical blocks have a handful, where array allocation dominates.
- Change - Use small Python lists with `bisect` for free ranges in the common case, or keep a preallocated NumPy array with a length and update in place. Keep the largest-free-range value tracked directly for the quick reject. Store the block on the `Allocation` or keep a `{handle: block}` dictionary in `MemoryPool` so release is O(1). Benchmark against the current implementation on both a fragmented block and a typical single-digit-range block.
- Effort - S.

P-5. `Timeline.stage` scans the free staging list linearly

- Resolution: open, `Timeline.stage` searches the free list in order
- Evidence - `backends/vulkan/submission.py:140-155`: when the active staging buffer has no room, `stage` looks up a fit with `next((each for each in self._free if each.size >= size), None)`, removes it with `list.remove`, and otherwise creates a new buffer of `max(size, STAGING_SIZE)`. `_free` is an unsorted list, and staging is used for every write to a buffer or image that is in use by a submission.
- Impact - Every staged upload scans and possibly filters the free list, and list removal is another scan. With many frames or varying upload sizes, staging history makes this grow. It is small compared with the data copies in P-3 but is on the same path.
- Change - Keep free staging buffers sorted by size with `bisect` (take the smallest that fits) or in size buckets, or use a bump-allocated ring reset when submissions complete. Keep one reusable single-block path for uploads larger than `STAGING_SIZE`.
- Effort - S.

P-6. Ray scene change detection copies records; the standalone tracer rebuilds per call

- Resolution: open, partly: the stand-alone `RayTracer` is removed; `VulkanRayScene.set` still compares `records.tobytes()`
- Evidence - `VulkanRayScene.set` (`backends/vulkan/acceleration.py:593-637`) concatenates record arrays for fixed, moving and own placements (`:611-620`), computes `signature = records.tobytes()` (`:624`) on every call, and returns early when bytes match. `_follow` recomputes `records.tobytes()` after compaction moves structures (`:533-534`). `TopLevel.build` writes `records.tobytes()` to the input buffer (`:349-356`). The standalone `RayTracer.set_scene` (`backends/vulkan/raytracing.py:211-237`) builds a per-instance signature with transforms converted to bytes and, on any change, recreates all instance and geometry records, bottom levels and the top level. `RayTracer.render` (`:239-294`) allocates a new descriptor set and `_Binding` holder every call, writes five descriptors, runs `device.immediate()` with full barriers and waits for completion.
- Impact - `set` runs every frame in a traced frame. Copying every instance record to bytes for equality duplicates information already tracked by block and column versions, and adds allocation proportional to scene size. The standalone tracer pays descriptor creation, updates, barriers and a synchronisation wait for each rendered frame.
- Change - In `VulkanRayScene.set`, derive change detection from the inputs: fixed block identity/version, moving column version, own placement count and versions. Use `records.view(np.uint8)` or `memoryview(records)` where the array can be written directly instead of `tobytes()`. In `RayTracer`, keep the descriptor set and buffer bindings across frames, update only changed bindings, and allow the caller to submit through the device timeline instead of waiting immediately. The standalone tracer is separate from the main `FrameRays` path, so this is lower priority than P-1 to P-3.
- Effort - M for `VulkanRayScene`; S for the standalone tracer.

P-7. Per-draw encoder path allocates keys, closures and container entries

- Resolution: open, partly: rows are flat integer lists; `encode` makes its containers on each call and `shared_groups` builds a `functools.partial` per group
- Evidence - `encode()` (`webgpupass.py:7660-7834`) creates `verbs`, `common`, `runs`, `run_table`, `run_slots`, `run_lists`, `run_listed`, `rows`, `table`, `slots`, `lists` and `listed` for every call (`:7676-7701`), converts rows with `np.array(..., dtype=np.int64)` on each flush (`:7705`, and the matching run flush), and appends 5- or 10-element tuples for every run/mesh row (`:7741`, `:7771-7781`). `shared_groups` (`:7951-7981`) constructs `functools.partial(...)` for each group (frame, shadow, environment, rays) on every call, even when `group_for` hits its cache; `group_for` (`:6919-6929`) updates `self._asked[key] = self._frames` on every lookup. `pipeline()` evaluates `webgpumaterial.omissions(draw.mapping)` and `getattr(draw.mesh, 'shaded_stream', False)` (`:6723-6725`) and builds the full 34-element key before checking `_pipelines`.
- Impact - A 700-draw town frame runs these allocations and key constructions per draw per encode, across layers, shadow passes and views. `VULKAN-BACKEND.md` already identifies per-draw Python as the main remaining CPU cost for plain Vulkan. Most of this work repeats for draws whose pipeline and bind groups are already known.
- Change - Keep reusable encoder scratch containers per pass and clear them in place, or have the backend accept column lists directly instead of 10-tuples. Make `group_for` take a factory and arguments and call it only on a miss. Cache invariant draw facts (`omissions`, `shaded_stream`, the draw half of the pipeline key) on `_Draw` when it is constructed or its material changes, and compose the mode key once per pass rather than rebuilding it per draw.
- Effort - M.

## Architectural improvements

A-1. Split `WebGPUPass` into planning, device resources and encoding

- Resolution: open, partly: the pass is `passes/device/`, whose `devicepass.py` is 2,309 lines ([SHARED-PASS-STRUCTURE.md](SHARED-PASS-STRUCTURE.md)); planning and encoding are still both called from it
- Evidence - `webgpupass.py` is 8,138 lines and 31% of the 60 `webgpu*.py` pass modules. One class holds scene/history state, device resources, frame planning (`prepare`, `shape_draws`, `_prepare_part`), pipeline and bind-group management, encoding (`upload`, `encode`, `encode_*` methods), temporal/quality control, mirror/capture planning, picking (`queue_picks`, `deliver_ready_picks`, `resolve_pick`) and screen-space/ray orchestration (`encode_screen_space`). S-1 to S-5 are its internal symptoms.
- Impact - Most rendering changes edit one 8k-line file and share a mutable 231-attribute namespace. Pure planning logic cannot be tested or reviewed without a context and device. Cache ownership and reset rules are distributed across methods rather than belonging to one object.
- Change - A staged split into owned components with explicit interfaces: device resources and caches (`_DeviceResources`); scene tracking and draw planning (`PassPlanner` or `FramePlanner`); frame upload and command encoding (`FrameEncoder`); screen-space/ray features; capture, pick and overlay helpers. `WebGPUPass` becomes a short facade that owns the components and keeps the existing public entry points. Start by moving pure planning/key and block-packing code into new modules with unit tests, then move state in groups. Keep the existing render tests passing at each step.
- Effort - L, across several commits. Coordinate with open correctness work that edits `webgpupass.py` and `backends/vulkan/device.py`.

A-2. Make pass mode and pipeline selection explicit data

- Resolution: open, partly: `PassState` is an immutable value that keys plans and groups; there is no `PipelineSpec`
- Evidence - S-2 and S-4: 14 boolean flags, three separate key builders, a 197-line kind switch, and 31 pipeline plus 46 bind-group call sites whose local caches are mostly ad hoc. The pipeline/bind-group choice is closed inside `WebGPUPass` and reads mutable instance state.
- Impact - Without a single data description of a pass mode and a draw's pipeline needs, each new mode or backend repeats combinations, and tests cannot enumerate the valid combinations. Device-level caching (P-1) and pass-level caching duplicate each other because there is no shared description to key on.
- Change - Define `PassMode` as an immutable value and `PipelineSpec`/`BindingSpec` as plain data. Provide pure functions `pipeline_spec(mode, draw)` and `group_entries(mode, draw, resources)`, with a small table or per-kind builders. Tests can enumerate draw kinds and mode combinations without a device and assert that keys cover every field each builder reads. In the future backend, passes describe modes and bindings and the device cache resolves pipelines and groups.
- Effort - M-L; builds on S-2 and supports A-5.

A-3. Separate shared pipeline state from GL context state in `render/state.py`

- Resolution: open, `StateCache` still holds the framebuffer and clear calls
- Evidence - `StateCache` (`OpenGLContext/render/state.py:160-275`) is a Protocol of 30 methods and four attributes. It mixes pipeline state (`apply`, `snapshot`, `scoped`, `set_cull`, `set_depth`, `set_depth_test`, `set_depth_write`, `set_blend`, `set_color_mask`, `set_stencil`, viewport/scissor) with GL context commands and queries (`bind_framebuffer`, `bind_read_framebuffer`, `framebuffer`, `read_framebuffer`, `forget_framebuffers`, `framebuffer_deleted`, `clear`, `clear_attachments`, `clear_buffers`, `set_blend_color`, `blend_color`, `set_line_width`, `set_front_face`). `PipelineState` itself is shared with device pipelines (`render/device.py`, `webgpuscreenpass.py`), and passes import `render.state` in 98 places.
- Impact - The API-neutral `render` package carries a GL-context contract. Another API that wants a state cache must implement or stub framebuffer and clear methods it does not have, and callers importing `render.state` for pipeline state see GL-only operations. This blurs which state is part of `PipelineState` and which belongs to a context.
- Change - Keep `PipelineState` and a `PipelineStateCache` protocol for pipeline fields in `render/state.py`. Move context commands (framebuffer binding and queries, clears and the other non-pipeline calls) to a GL-family module beside the GL state implementation, and update pass imports to the narrower protocol where only pipeline state is used.
- Effort - M.

A-4. Keep the core `Device` interface small and make fast-path recording optional

- Resolution: open, the run, mesh, texture table and ray calls are on the core `Device` interface
- Evidence - `render/device.py` is 2,147 lines. Around `Device`, `Frame` and `RenderPassEncoder` it declares batch and native recording contracts: `RunPlan`, `MeshPlan`, `MeshDraw`, `MeshSet`, `RUN_ROW_WIDTH`, `MESH_ROW_WIDTH`, `draw_runs`, `draw_run_rows`, `draw_meshes`, `draw_mesh_rows`, `draw_mesh_set`, `draw_indexed_indirect_many`, occlusion queries, texture tables (`TextureTableBinding`, `update_texture_table`), ray scenes and acceleration/ray-query bindings. `WebGPUPass.encode` checks device/plan capabilities before using batch methods (`webgpupass.py:7687-7806`). The WebGPU device is 1,262 lines and the Vulkan device 2,526 lines.
- Impact - A backend implementing the core renderer must still satisfy or inherit defaults for a large optional surface, and the pass has to know which capabilities apply. The interface couples portable drawing semantics to one fast path's row format and indirect encoding. This compounds as ray tracing, texture tables and occlusion queries are added.
- Change - Divide the interface into a small core (`Device`, `Frame`, `RenderPassEncoder` with resource creation and basic draws) and optional capability protocols/mixins: batch/multi-draw row recording, texture tables, ray queries/ray scenes, occlusion/timing, indirect multi-draw. Passes check capabilities explicitly or receive a small capability set; a generic fallback path records individual draws or bindings. Check `2026-11-24-rendering-backends-review.md` and `RENDERING-BACKENDS.md` for naming and the planned RHI extraction before changing the public names.
- Effort - L.

A-5. One resource-cache and lifecycle service for pipelines, bind groups, targets and buffers

- Resolution: open, pipelines and bind groups are cached in each pass
- Evidence - Cache and lifetime logic is distributed across the device (`_programs`, `_set_layouts`, descriptor pools, pipeline cache file), `WebGPUPass` (`_pipelines`, `_groups` with `_GroupTable.let_go`, `_textures`, `_meshes`, `_states`, buffers and frame tables), `ScreenPass` (`_blocks`, `_groups` with clear-all at 8 entries, `release`), `webgpuoit.Targets` (`_pipelines`, `_group`), `webgpurayfilter` (`RayGuide` and the `_GUIDES` weak map, `RayFilter` targets), the reflections/occlusion/shadow passes, and `webgpumaptable`. 19 pass modules define 23 `release()` methods. Eviction rules differ: per-frame generation (`GROUP_FRAMES`), clear all at 8 entries, weak-keyed maps, or no eviction shown.
- Impact - Equal pipelines and bind groups can be created in several places (P-1, P-2). Device replacement requires `_reset_device_state` plus every pass releasing targets and caches, with no single place guaranteeing what is freed. Eviction policy is inconsistent, and a pass cache clearing all entries at a small limit causes pipeline/group churn when a view uses more bindings than the limit.
- Change - Add a resource service with clear scopes: device lifetime (pipelines, layouts, samplers, descriptor-set templates), frame-generation scoped (bind groups, texture views, per-view tables, evicted by last-use frame and flushed on device change) and size-scoped (targets and uniform rings recreated at a new size). Passes ask for a pipeline, bind group or target set by description and get an owned handle; the service handles release, invalidation and debug reporting. Begin with device pipeline/layout memoisation and the `ScreenPass` pattern, then migrate the larger pass-private caches. A retained/debug mode can report cached object counts by pass.
- Effort - L.

A-6. One owner for each computation across the native/Python boundary

- Resolution: open, the native core is on hold ([RUST-SCENE-CORE.md](RUST-SCENE-CORE.md)); `record.rs` keeps process-global plan tables
- Evidence - `native/render_core/src/lib.rs:161-260` implements `view_runs` in Rust with NumPy equivalents in `OpenGLContext/passes/webgpustore.py` that parity tests compare. `record.rs` (590 lines) records runs and meshes from raw Vulkan handles through a process-global device/plan registry (`record.rs:52-116`, `:270-304`), wrapped by `backends/vulkan/device.py` with `register_plan`/`release_plans` and native `draw_*` calls. `view_runs` returns each run's member, block and part data as Python objects (bytes and copied NumPy arrays, `lib.rs:240-258`), which Python then writes to buffers. Other Rust modules (`boxes.rs`, `lights.rs`, `lod.rs`, `particles.rs`, `shadow.rs`, `walkers.rs`) add selected kernels behind `NATIVE`.
- Impact - Two implementations must stay aligned as row layouts (C-6), record fields and scene rules change; parity tests catch differences only where the test cases cover them. Data crosses the FFI boundary as per-run copies each view each frame, immediately to be uploaded. Raw-handle tables and native plan lifetimes are a correctness-sensitive area already covered in the 2026-12-09 review (V-05, V-06, V-07).
- Change - Choose one authority per computation. Either move run/mesh-row assembly and plan lifetime fully into the native extension and return reusable arrays/buffer views (or record directly), or keep Python as the authority and make the native extension a small recorder over prebuilt descriptor arrays. Replace process-global handle tables with an explicit device handle object and typed plan registrations, and avoid `PyBytes` copies by letting the caller write from a memoryview or shared buffer. Keep the NumPy fallback and parity tests. This is separate from the pure-Python cleanups and should follow the correctness work on `record.rs`.
- Effort - L.

## Order of work

Small, low-risk changes first. They are independent enough to land one at a time, and each can be checked with `scripts/frame_bench.py` for CPU frame cost and with the listed unit tests.

1. C-1: check caches before filesystem/compiler/hash work in `slang.load` and `compile_*`. Add a test that a cached load performs no file read or hash.
2. C-2 and C-3: pass bytearrays/memoryviews through uploads, and replace fixed-block `np.array([...]).tobytes()` with `struct.Struct` helpers. No behaviour change.
3. P-1: add device-level pipeline and pipeline-layout caches, counting created pipelines in a test. Measure pipeline-creation time in a multi-pass frame.
4. P-4 and P-5: replace NumPy range churn and linear free-list scans with small-list/bisect structures; benchmark both fragmented and normal cases using `tests/unit/backends/vulkan/test_vulkan_memory.py` scenarios.
5. C-5 and C-6: centralize buffer growth/invalidation and name row fields; this makes P-3 and A-1 easier.

Medium changes that shape the hot path.

6. S-2 and A-2: introduce `PassMode` and derive the pipeline/group keys and spec builders from it. Add device-free tests over draw kinds and modes.
7. P-2: precompute descriptor templates and make texture-table updates touch only changed places and ranges.
8. P-3 and P-7: rotate per-frame uniform buffers with version tokens, reuse encode scratch containers, and defer group-factory calls to cache misses. Use `frame_bench` before and after on the 700-draw town scene.
9. C-4, S-5 and S-6: give transforms and rows stable identities, then split `shape_draws`, `_prepare_part` and `FrameRays.update` into named stages.
10. S-7: extract a shared target-set helper only after A-5's scope is agreed, so passes are not migrated twice.

Structural work, in an order that keeps the tree green.

11. S-1, S-3 and A-1: split `WebGPUPass` into resources, planning/encoding and feature components, starting with state dataclasses and pure planning helpers.
12. A-5: move pipeline, bind-group and target caches into one service; remove duplicated pass caches as they migrate.
13. A-3 and A-4: split GL context state from `render.state`, and split optional device capabilities from the core `Device` interface.
14. A-6: settle the native boundary ownership together with the correctness fixes in the 2026-12-09 review.

## Measurements and tests to add

- CPU frame time and stage costs with `scripts/frame_bench.py` on the hero town and crowd street scenes before each performance change. `frame_bench` already reports CPU, GPU and stage costs on this branch, so its output gives a baseline without inventing a new harness.
- Counts per frame for `vkCreateGraphicsPipelines`, `vkCreatePipelineLayout`, `create_bind_group`, descriptor-set allocations, `vkUpdateDescriptorSets`, `Timeline.stage` calls and buffer writes. A small audit/counter hook or test double can record them; `backends/vulkan/audit.py` already tracks resource lifetimes.
- Unit tests for `PassMode` and `PipelineSpec` that enumerate draw kinds and mode combinations without a device.
- A cache-hit test for `slang.load` and `compile_*` that asserts no source read, `which`, or hash occurs when the key is present.
- An upload test that a still view with an unchanged frame/shadow token performs no buffer write on the second frame.
- Memory allocator tests with a small number of ranges and with a fragmented block, asserting both correctness and the absence of per-call NumPy concatenation if the list implementation is adopted.
- Existing Vulkan parity, device, pipeline-cache and memory tests remain the guard for behaviour after each extraction.
