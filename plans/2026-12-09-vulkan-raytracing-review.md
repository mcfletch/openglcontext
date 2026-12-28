# Vulkan device pass and ray tracing review, 2026-12-09

Status: review only, no code changed. Reviewed commit: openglcontext `71c1c112` (branch `vk-combined`, "test_render_options: the Vulkan audit variables and the frame-boundary collection are inherited"). Line numbers are at that commit. Reviewer: Claude Opus 5.5 (one coordinating reader and five sub-readers, each over one area, with the coordinator re-reading the evidence of the findings ranked highest).

Result: 104 findings. 13 correctness bugs (5 confirmed by a run or by the validation layer on lavapipe, 1 by a search of the callers), 20 likely bugs, 36 efficiency, 16 quality of the picture, 19 maintainability. The largest single lever is memory placement (V-36): every buffer, the acceleration structures and their scratch included, is allocated from the first host-visible memory type. The first correctness item is a segmentation fault after `device.close()` (V-01). The GI-on underpass is darker by design and matches the path-traced reference in its mean; the muddiness has five separate causes (V-09 to V-13).

## Status board

Each finding carries a `- Resolution:` line whose first word is its status: `open`, `in-progress`, `fixed` (with the commit and branch), `deferred` (with the reason), `not-reproduced` or `declined` (with the reason).  A change that addresses a finding sets that line in the same commit.  `python scripts/review_status.py plans/2026-12-09-vulkan-raytracing-review.md` prints the counts, `list --status open` names the findings still open, `check` fails on a finding with no resolution line, and `board --write` rewrites the table below.

<!-- status-board:start -->
| status | findings |
|---|---|
| open | 49 |
| in-progress | 7 |
| fixed | 36 |
| deferred | 10 |
| not-reproduced | 1 |
| declined | 1 |
| total | 104 |

Not yet fixed or settled: V-22, V-32, V-37, V-38, V-40, V-41, V-42, V-43, V-44, V-45, V-46, V-47, V-48, V-49, V-51, V-52, V-54, V-56, V-58, V-59, V-60, V-61, V-62, V-63, V-65, V-66, V-68, V-69, V-71, V-73, V-75, V-77, V-78, V-79, V-80, V-81, V-82, V-83, V-84, V-85, V-86, V-87, V-88, V-89, V-90, V-91, V-93, V-94, V-95, V-97, V-98, V-99, V-100, V-101, V-102, V-104.
<!-- status-board:end -->

## Method

- Files read end to end: `passes/webgpupass.py` (6996 lines), `passes/webgpu{rays,rayshadows,rayreflections,raygi,rayfilter,casters,crowd,skin,motion,scene,store,state,temporal,oit,ibl,shadow,lights,nodes,prepare,maptable,fog,water}.py`, `backends/vulkan/{device,submission,acceleration,raytracing,memory,audit,surface,shaders,formats}.py`, `render/device.py`, `render/slang.py`, `native/render_core/src/{lib,record,shadow,lights}.rs`, `character/webgpuskeleton.py`, the Slang shaders `_lit_rays`, `_ray_alpha`, `_ray_shadow`, `_rt_scene_hit`, `_light_select`, `_light_walk`, `light_select`, `light_bin`, `rt_shadow_mask`, `rt_shadow_sampled`, `rt_shadow_filter`, `rt_reflect`, `rt_gi`, `rt_gi_guide`, `rt_gi_links`, `rt_gi_resolve`, `rtao`, `_gi_view`, `pbr_lit` with its `_lit_*` includes, `taa_resolve`, `_upsample`, `bloom`, `_display`, `fog_*`, `water`, `_weather`, `_sampled_choice`, `skeleton_*`, `pose_blend`, `ssgi_apply`, `ssr_resolve`, `ao_apply`.
- Comparable GL code read where logic is shared: `passes/temporalaa.py`, `taapass.py`, `temporaldriver.py`, `tonemapping.py`, `shadowmath.py`, `_flat.py`.
- Plans and docs read and checked against the code: `plans/RT-REALTIME-PARITY.md`, `VULKAN-GPU-TIME.md`, `rust-engine.md`, `RT-SHOWCASE-SCENE.md`, `docs/vulkan.rst`, `docs/renderapi.rst`, `docs/lighting-pipeline.rst`, and the pass catalogue `webgpudebug.TARGETS` of branch `docs-passes` (`c87fabdf`).
- One frame traced through the code in `draw_frame` order (below). The pass log of `c87fabdf` was not run on a recorded showcase frame: the machine was running timing work and the brief forbade GPU load. The trace is from the code and the `TARGETS` catalogue.
- Runs, all CPU or lavapipe, no GPU work, scripts in the session scratchpad (`vkreview/`, `rtreview/`, `passreview/`, `shreview/`):
  - lavapipe with `VK_LAYER_KHRONOS_validation`: buffer read after close (segfault, V-01), texture-table update while bound (V-03), descriptor pool sizes without ray queries (V-02), RGB8 and RGB16F textures (V-04).
  - `FrameRays` driven by a 60-line fake device at 2k, 10k and 40k placements (V-45, V-46, V-54).
  - Bottom-level structure, scratch and input sizes on lavapipe (V-39).
  - `opengl_render_core` called with out-of-range slots, a short group, a NaN sphere and an oversized tile rectangle (V-23).
  - NumPy re-implementation of the tone curves on a skin albedo (V-75).
  - AST scans of `webgpupass.py`: function lengths, attributes written outside `_reset_device_state`, `id()` keys, environment reads.
  - `oglc-check` over the pass files: exit 0, which misses V-46 and V-91 (checker gaps, noted there).
- Not run: slangc (not installed here), cargo or clippy (no Rust toolchain in the container), any GPU timing.

## One frame, in the order `draw_frame` records it

`webgpupass.py:1803-2090`, with the screen-space part from `encode_screen_space`:

1. `upload` (per-frame blocks, instances, lights, the texture table), `upload_rays` (the ray scene's top level and the bottom levels within the build budget).
2. Mirror views (`encode_mirror_view`), then for each part of the view stack: depth prepass (`encode_prepass`), the fill, the lit pass with the G-buffer (`encode_lit_gbuffer`), the blended draws, the sight pass. The shadow mask, light selection and tile lists run before the lit pass.
3. `encode_water`, `encode_gbuffer`, then `encode_screen_space`: traced reflections (`_reflections.apply`), traced bounce light (`_traced_bounce.apply`), occlusion (`_occlusion.apply`).
4. `encode_fog`, picks, the temporal resolve with `encode_motion`, `remember_frame` (the frame history the next frame's GI and reflections read), `encode_bloom`, `encode_overlay`.

The order matters for V-11: the history GI shades its hits with is taken after fog and after the temporal resolve.

## Where this overlaps work in progress

- vk-cpu4 (CPU and recording): V-37, V-45 to V-48, V-50, V-51, V-53, V-54, V-59, V-60, V-86 to V-88. Read those before starting there.
- vk-gpu3 (ray reuse, the lit pass): V-29, V-57, V-67, V-69, V-70, V-72, V-74, V-76, and the GI history items V-11, V-12, V-55.
- The docs agent (docs/guide): V-100 and V-103 (docs drift), and the per-pass descriptions should state the limits V-22 and V-81 name.

## Part A: correctness

### Crashes, hangs and validation errors

V-01. Vulkan device, lifetimes. Correctness bug, confirmed by a run. Cheap and exact.
- Resolution: fixed 444be752 (branch vk-review-fixes)
- Evidence: `backends/vulkan/device.py:1099-1103`. `VulkanBuffer.read` does not check `self.device.alive()`. After `device.close()` it reads the unmapped view. Run on lavapipe: create, write, close, `buffer.read(4)` gives "Fatal Python error: Segmentation fault ... device.py, line 1103 in read", exit 139. `_VulkanReadback.result` (`:1667-1675`) reaches it too, and `_VulkanTimer` and `_VulkanOcclusion` `poll`, `wait`, `_collect` (`:1711-1784`) call `vkGetQueryPoolResults` on a destroyed pool.
- Why: a readback or timer held across a context teardown takes the process down. The workspace rule treats a core dump as stop-and-fix.
- Fix: `self.device.alive()` at the top of `read`, `Readback.result` and the query `poll`, `wait`, `_collect`; it raises `DeviceClosed`.
- Test: `tests/unit/backends/vulkan/test_vulkan_device.py`, close the device then call each; each raises `DeviceClosed`.
- Effort: 1 hour.

V-02. Descriptor pools. Correctness bug, confirmed by the validation layer. Cheap and exact.
- Resolution: fixed fcbfee2e (branch vk-review-fixes)
- Evidence: `device.py:751-755`. `set(BINDINGS.values()) | {...} - ({AS} if not ray else set())` parses as `A | (B - C)`, so the acceleration-structure type stays in the pool sizes. With `ray_tracing=False` lavapipe reports `VUID-VkDescriptorPoolSize-type-parameter ... pPoolSizes[7].type (1000150000)`.
- Why: every device without ray queries makes an invalid pool; a strict driver may refuse it.
- Fix: `(set(BINDINGS.values()) | {...}) - {...}`.
- Test: a validating device with `ray_tracing=False` makes a bind group with no messages.
- Effort: 15 minutes.

V-03. Texture table. Correctness bug in the device, latent at today's caller; confirmed by the validation layer.
- Resolution: fixed 8d0ed116 (branch vk-review-fixes); per-run groups of the native paths are not marked, only the shared ones and those set_bind_group takes
- Evidence: `device.py:872-875`. `update_texture_table` writes the set in place when `timeline.finished(group.used)`. `used` is set only at submit, so a set bound in the frame being recorded counts as finished. Probe: bind, update, submit gives `VUID-vkEndCommandBuffer-commandBuffer-00059`. The only caller (`webgpupass.py:6047`) runs before recording; the rule is a docstring (`render/device.py:1878`).
- Fix: when an encoder binds a group (`set_bind_group`, and the native paths at `device.py:1535, 1570, 1622`) set `group.used = timeline.next_number`, so the copy branch is taken.
- Test: the probe above under validation.
- Effort: 2 hours.

V-04. Texture formats. Correctness bug, confirmed by the validation layer. Cheap and exact.
- Resolution: fixed c6956d23 (branch vk-review-fixes); refused as WebGPU refuses them, nothing in the engine makes a Vulkan texture of them
- Evidence: `formats.py:24, 31`, `device.py:1253`, `submission.py:107`. RGB8 and RGB16F are created with no format-support query. lavapipe reports `VUID-VkImageCreateInfo-imageCreateMaxMipLevels-02251`, `VUID-vkCmdClearColorImage-image-01993` and `VUID-vkCmdCopyBufferToImage-dstImage-07975` (staging offset 16 is not a multiple of the texel size 3). The WebGPU device refuses both (`renderapi/webgpu/device.py:64`).
- Fix: refuse 3-channel formats in `create_texture` with the same error WebGPU gives, or widen them to 4 channels at upload. Staging alignment `lcm(16, texel_bytes)`.
- Test: create each format in `formats.py` under validation.
- Effort: 2 hours.

V-05. Native recorder, threading. Correctness bug (deadlock), by reading; the code shape is certain, the trigger needs a second thread.
- Resolution: fixed dfe42439 (branch vk-review-fixes); needs a rebuilt opengl_render_core
- Evidence: `native/render_core/src/record.rs:316` takes `plans().lock()` and holds the guard across `py.allow_threads` (`:328`). When the closure returns, the thread waits for the GIL while holding the mutex. `release_plans` (`:272-273`) locks the same mutex while holding the GIL, and it runs from `weakref.finalize(plan, _release_plan, ...)` (`device.py:1597`), which runs on whichever thread drops the plan (a tile loader, a collection on a worker).
- Why: the process hangs with no error.
- Fix: copy the plan entries the set uses (pipeline, layout, set, buffers, counts) into a local `Vec` under the lock, drop the guard, then `allow_threads`. Alternatively, make `release_plans` push to a lock-free queue drained by the recorder, as `SkinPalette` does.
- Test: a thread looping `register_plan` and `release_plans` while the main thread records 10,000 mesh sets (needs the recorder seam of V-94 to run without a device).
- Effort: 2 hours.

V-06. Native boundary, bounds. Correctness (panic, not memory unsafety), confirmed by runs.
- Resolution: fixed a3707da0 (branch vk-review-fixes); needs a rebuilt opengl_render_core; an offset plus the block's size is not checked against the buffer, which the recorder is not told the size of
- Evidence: `lib.rs:131-160`: an out-of-range slot gives `PanicException: range start index 80 out of range for slice of length 16`; slot -1 wraps to 18446744073709551600; a short `group` panics. `PanicException` is not an `Exception`, so it escapes the layer guards. `lights.rs:29-38`: `tile_lists` accepts `x1 >= grid_width` and wraps into the next row (`[9 10 11 12 13 14 15 15 15 7 ...]` for [0, 5] on width 4). `record.rs:351, 367`: `first_offset + position as u32 * stride` wraps silently, `args[...] as u32` turns a negative count into a huge one, nothing checks offset plus block size against the buffer. `lib.rs:135-140`: `partial_cmp(...).unwrap_or(Equal)` is not a total order for NaN and Rust 1.81+ `sort_by` may panic; native keeps a NaN sphere (`< -reach`) while NumPy drops it (`webgpustore.py:384-386`, `>= -reach`).
- Why: an index error from Python becomes an uncatchable panic or an out-of-bounds GPU read.
- Fix: validate shapes and ranges before `allow_threads` and raise `IndexError` or `ValueError`; checked arithmetic; `f64::total_cmp` and non-finite treated as outside in both implementations.
- Test: one test per check, and a NaN-world case added to `test_the_native_loop_culls_the_shapes_the_numpy_loop_does`.
- Effort: half a day.

V-07. Native recorder, device identity. Likely bug (use after free in the case it guards).
- Resolution: not-reproduced, VulkanDevice.close() calls forget_device before vkDestroyDevice on every path that destroys the device, so no entry names a destroyed device; the serial key is not made
- Evidence: `record.rs:53-87`. The cache canary calls `get_device_proc_addr` on the cached `(instance, device)` to detect a reused handle. If a device was destroyed without `forget_device`, that call dereferences a freed `VkDevice`. The plan registry is process-global (`record.rs:235-289`), so a dead device's plans stay until collection.
- Fix: Python passes a never-reused device serial (a counter on `VulkanDevice`) as the table key; drop the canary; key plans by serial and drop them in `forget_device`.
- Effort: 2 hours.

V-08. Frame lifetime. Likely bug.
- Resolution: fixed 63e4ae39 (branch vk-review-fixes); draw_frame is not wrapped, a collected frame is abandoned by the device, and WebGPU has the explicit abandon() only
- Evidence: `webgpupass.py:1849-2042` has no try/finally around recording and `Frame` has no cancel. On Vulkan `_VulkanFrame.__init__` allocates a command buffer (`device.py:1787-1801`). `frame.resolve(timer)` sets `timer._outstanding` (`:1699-1701`) and only `submit` clears it (`:932`). `audit.abandon` exists (`audit.py:279`) and nothing calls it.
- Why: after one frame raises inside a layer guard, `GpuTimer.idle` is false for the session, so the mirror budget (`webgpupass.py:1876`) and `dynamicResolution` (`webgputemporal.py:305`) stop measuring. With the audit on, every resource that frame named raises `LifetimeError` later.
- Fix: `Frame.abandon()` in `render/device.py`, implemented by both backends (end and free the command buffer, cancel timers and occlusion, release readbacks, `audit.abandon`). `draw_frame` uses `with device.frame() as frame:`.
- Test: make `encode_overlay` raise outside its guard; the next frame stamps its timer and the audit reports nothing.
- Effort: half a day.

V-09. Skin palette growth. Likely bug, by reading.
- Resolution: fixed bc7b290f (branch vk-review-fixes); held by an order test, the pose of a crowd after a growth is not compared with the CPU palette
- Evidence: `passes/webgpuskin.py:346-366` with `character/population.py:324`, `crowd.py:423, 583`. Inside one `skeleton_batch`, crowd A records compute writes to the palette buffer, then crowd B's `reserve` calls `_grow`, which makes a new buffer and submits its own copy frame (old to new) at once. The batch frame is submitted later, so the copy runs before A's compute. A's figures read last frame's pose from the new buffer; a range reserved in this update reads zeros for a frame. `_grow` submits with the default `counted=True`.
- Fix: `_grow` flushes the open batch (`_OPEN.get(device)`) before it copies, or every crowd reserves before any dispatch. Submit the copy uncounted.
- Test: two crowds whose second reservation crosses `INITIAL_JOINTS`; read A's range from the new buffer and compare with the CPU palette.
- Effort: 2 hours.

V-10. GPU skeleton. Likely bug, by reading.
- Resolution: fixed 324c2b5a (branch vk-review-fixes); the baked-matrix table in the shader is not made
- Evidence: `shaders/slang/skeleton_world.slang:124-151`, `character/crowd.py:543-560, 639-642`. The CPU path substitutes `layout.baked_matrices` for `MatrixTransform` joints; the GPU path packs TRS only (`gpuskeleton.py:541`) and `_compute_skeleton` never checks `layout._any_baked`.
- Why: a rig with a sheared or mirrored joint is posed differently on the GPU.
- Fix: `_compute_skeleton` returns None when `layout._any_baked` (30 minutes); later, a baked-matrix table read by `local_of`.
- Test: CPU against GPU palette for a rig with one `MatrixTransform` joint.

V-11 to V-13 are in the GI section below.

V-14. Present path, frames in flight. Likely bug against the docs.
- Resolution: fixed bb0fd924 (branch vk-review-fixes); measured on the Radeon 8060S: a loop of GPU-heavy scene submissions each followed by a small copy submission, with the host spinning 2 or 14 ms at random (mean 8) against about 7.5 ms of GPU, takes 10.8 ms a frame with the copy counted (4 valid runs, host blocked 2.8 ms a frame) and 9.1 ms with it not counted (host blocked 1.2 ms), 16% less; a GPU-bound loop (12 ms) and a CPU-bound loop (12 ms of host against 4 ms of GPU) are the same either way, and the showcase hero frame at 1920x1080 is CPU-bound (the host blocks on the GPU 0.00 to 0.02 ms a frame in the window and offscreen, base and fix alike), so the gain is the absorption of a slow host frame and one frame more latency, not throughput
- Evidence: `windowsystem/webgpupresent.py:196` submits the present copy counted; `device.py:938-939` then calls `wait_for_frames(2)`, and `submission.py:192-195` waits while more than 2 counted submissions pend. Each picture is two counted submissions (the scene at `webgpupass.py:2042` and the copy), so the host never records more than one picture ahead. `docs/vulkan.rst:1471` says two frames run while the next is recorded.
- Fix: submit the copy with `counted=False`, or count pictures.
- Test: a fake timeline asserting pending pictures after scene plus present.
- Gain: one more frame of CPU and GPU overlap; on a CPU-bound frame this is up to a whole frame of latency hiding. Unmeasured.
- Effort: 1 hour.

V-15. Swapchain reconfigure. Likely bug, unverified.
- Resolution: fixed 458b60ba (branch vk-review-fixes); not reproduced as a validation error on lavapipe, the queue wait is held by an ordering test
- Evidence: `backends/vulkan/surface.py:112, 125-138`. `configure` waits with `device.wait_idle()` (fences only) and then destroys the present semaphores (`:187-188`) and the old swapchain (`:134`). A `vkQueuePresentKHR` may still wait on them. `close()` adds `vkQueueWaitIdle` (`:198`) for this reason; `configure` does not.
- Fix: `vkQueueWaitIdle` in `configure`, or `VK_EXT_swapchain_maintenance1` present fences.
- Test: a resize loop under validation.
- Effort: 1 hour.

V-16. Deferred destruction. Quality, by reading. Cheap and exact.
- Resolution: fixed acaf22eb (branch vk-review-fixes)
- Evidence: `submission.py:201-214`. An exception from one `destroy` in `_retire` skips the rest of `done.retired` after the fence was reset, and they leak. `docs/vulkan.rst:1416-1419` says only the offending resource is kept.
- Fix: run every destroyer, collect errors, raise the first afterwards.
- Effort: 1 hour.

V-17. Occlusion queries. Possible hang, unverified.
- Resolution: fixed b578dc11 (branch vk-review-fixes); on lavapipe the wait returned NOT_READY and the queries stayed outstanding, a driver that waits would hang
- Evidence: `device.py:1776-1778`. `_collect` uses `VK_QUERY_RESULT_WAIT_BIT` over `[0, used)`. A query reset but never begun never becomes available.
- Fix: the fence has signalled when `_collect` runs, so drop `WAIT_BIT` and read `NOT_READY` as "not drawn".
- Effort: 1 hour.

V-18. Instance storage binding. Likely bug, unverified at scale.
- Resolution: deferred until vk-cpu4 merges (upload and the instance block in webgpupass.py); would give each part a base offset and a bounded binding size, or count the capacity across the stack and the mirror views, with a fake device of storage_limit 4 * OBJECT_BYTES and two parts as the test
- Evidence: `collapse` and `crowd_batches` check capacity per part (`webgpupass.py:5015, 4134`); `upload` concatenates all parts' instances into one buffer (`:6078-6080`) bound whole (`:6913`); size `max(storage_limit, len(data))` (`:6156`) admits overflow.
- Why: main view plus mirror views plus generated textures can pass `maxStorageBufferBindingSize`, a validation error.
- Fix: per-plan base offsets with a bounded binding size, or a capacity counted across the stack.
- Test: a fake device with `storage_limit=4*OBJECT_BYTES` and two parts.
- Effort: half a day.

### Temporal history and camera cuts

V-19. Temporal AA, camera cuts. Correctness bug, confirmed by search. Overlap: vk-gpu3.
- Resolution: fixed 9c744ad4 (branch vk-review-fixes); the GL pass's screen-space histories are not given up on a cut, only its temporal resolve
- Evidence: `temporalaa.py:185-186` `begin_frame(..., cut=False, moved=False)` resets on a cut. No caller in `passes/` passes `cut=` (`temporaldriver.py:129` passes only `moved`). `ShapeHistory.step` (`webgpumotion.py:257-291`) treats a teleported figure or a recycled crowd member as motion the length of the jump.
- Why: a viewpoint bind or teleport blends up to `HISTORY_LENGTH = 16` frames of the old view, held back only by the colour clip. GL and device passes both.
- Fix: a cut from the view platform (bound viewpoint changed, or a translation or rotation past a threshold) passed by `TemporalDriver.begin_draw`, forwarded to the reflection, GI and occlusion filters. In `ShapeHistory`, a translation over k times the bounding radius counts as not seen before.
- Test: bind a second viewpoint and assert `FramePlan.reset_reason == 'camera cut'`; step a figure 100 m and assert no motion row.
- Effort: half a day.

V-20. TAA NaN and Inf. Correctness (numerical), by reading. Cheap and exact.
- Resolution: fixed 50b5e96b (branch vk-review-fixes); the GL resolve's shader is not changed
- Evidence: `taa_resolve.slang:49-55, 177, 211`: no `isfinite` guard. `compress(Inf) = Inf/Inf = NaN`; the Catmull-Rom history filter spreads it; `max(sum, 0)` (`:98`) does not reliably remove NaN under SPIR-V `FMax`.
- Why: one bad pixel (a water glint, V-26) stays in the history and grows.
- Fix: `select(isfinite(c), c, 0)` and a clamp to 65000 on the scene and history samples.
- Test: inject a NaN pixel into the scene target; the history is finite the next frame.
- Effort: 1 hour.

## Part B: the bounce light and the underpass

The brief asked why the bridge underpass with GI on is darker and muddier than with GI off. The mechanism, with references:

- GI off: ambient is `env_irradiance(n) * albedo * (1 - metallic) * occlusion` (`_lit_shade.slang:605`), the unoccluded sky; only the occlusion pass darkens it, to its radius (`rtao.slang:171`).
- GI on: `ssgi_apply.slang:62` computes `colour - coverage * ambient + diffuse_colour * found`, replacing the ambient. `found` (`rt_gi.slang:361`) is the hit radiance plus sky irradiance times the share of rays that escaped. Under a deck few escape. Occlusion is applied once (`ssgi_apply.slang:64`), and exposure matches on both sides.
- Darker is the physical answer. `plans/RT-REALTIME-PARITY.md:160-161` records the three views falling from 98, 96, 83 to 76, 63, 63 against a path-traced 76, 68, 67. GI off is the one too bright.
- Muddier has five causes, V-11 to V-13 below and V-21, V-22. Water missing from the ray scene (`RT-REALTIME-PARITY.md:164`) is a sixth: rays toward the canal reach the bed.

V-11. GI history. Correctness bug, by reading. Overlap: vk-gpu3.
- Resolution: fixed 4b8b1330 (branch vk-gpu3) for the distance test, and the cut is read through V-19 (9c744ad4): a camera cut releases the traced bounce light, the occlusion and the frame before, so the next frame has a fresh filter; the normal test and the 3x3 clamp are declined: tried in rt_gi_resolve.slang (the frame before's normal carried to this frame's eye space through the world, and held to the mean plus or minus 1.5 standard deviations of the traced rays in the 3 x 3 pixels), the clamp settles the box open to a flat sky at 41 and 49 per cent of its light (0.88 required) as the rare bright rays are cut from the history, and the normal test, with the shading normal the guide holds, drops the history of the Sponza arcade floor under a still camera (corner view drawn at 16.7 against a reference trace of 13.6, at a cosine of 0.85 and of 0.3), the normal map changing it from one jittered frame to the next; documented in docs/vulkan.rst
- Evidence: `rt_gi_resolve.slang:71-80`. History is accepted when the reprojected point is on screen (`all(previous_uv >= 0) && all(previous_uv <= 1)`), with no depth, normal or neighbourhood test; new-frame weight 0.08 (`webgpurayfilter.NEW_FRAME`). `RayFilter` never resets its age on a cut (V-19) and does not read the motion buffer. `ao_resolve.slang` and `ssr_resolve.slang:100` do clamp.
- Why: at disocclusions (behind a pier, a moving car, a walker) the old surface's bounce light persists at 92% a frame, about 30 frames to fade: the dark trails beside the piers.
- Fix: in `resolve_fragment`, compare the previous guide's depth (its `w`) and normal at `before_uv` with the same plane-distance and normal terms the spatial weights use at `:62-64`; drop history past the tolerance; add a 3x3 moment clamp as `ssr_resolve.slang` does. Read motion vectors for moving shapes. Reset on the cut of V-19.
- Test: on lavapipe, draw scene A, cut to scene B; frame 1 equals a fresh filter. A strafing capture past a pier: measure the trail length before and after.
- Risk: more noise for one or two frames at disocclusions.
- Effort: 1 day.

V-12. GI while the ray scene is incomplete. Correctness bug, by reading. Overlap: vk-gpu3.
- Resolution: fixed 4b8b1330 (branch vk-gpu3), a frame with the ray scene incomplete traces nothing and applies the history the filter holds
- Evidence: `webgpupass.py:6421` passes `not (rays.scene.pending or rays.waiting)`; `webgpuraygi.py:220-224` then releases the filter, clears the window, resets settling and returns the unlit scene.
- Why: while streaming, a frame with any pending bottom level drops GI to image-based light and discards the history, so the bounce light pops and its grain restarts. With a 3 ms build budget a walk has pending builds on many frames (inference; count them with the pass log).
- Fix: trace against the incomplete scene and keep the history; only skip counting the frame toward settling. Or treat as incomplete only pending placements within `reach` of the eye.
- Test: set `pending=1` for one frame mid-run; the filter's age is kept and the frame is lit.
- Effort: 2 hours.

V-13. Frame history used as bounce radiance includes fog. Correctness bug, by reading.
- Resolution: fixed bce65ba3 (branch vk-review2); a frame with a medium remembers the lit colour before the fog, at the render size and with the jitter of the temporal resolve, not the resolved frame, so reflections and bounce light read a hit unfogged and fog it once; the water's own remembered frame (webgpuwater.remember) is not changed
- Evidence: `webgpupass.py:2003` applies fog, `:2036` `remember_frame(frame, planned, image)` saves the post-fog, post-TAA image. `_rt_scene_hit.slang:264-282` (`drawn_before`) returns that colour as surface radiance; it is multiplied by albedo and fogged again.
- Why: in fog, the bounce light carries fog colour twice, which shifts the underpass hue toward the fog and lifts dark surfaces.
- Fix: remember the frame before `encode_fog` (`corrected` from `encode_screen_space`), at the cost of one copy, and reproject with the unjittered camera as now.
- Test: GI on and off in dense fog; the underpass hue matches within a tolerance.
- Effort: half a day.

V-21. GI removes one term and adds another. Likely bug, by reading.
- Resolution: fixed fd31bd80 (branch vk-review2); g_colour is albedo * (1 - metallic) * occlusion * coat attenuation * (1 - translucency) and g_diffuse the front ambient light times that share, so the back-lit term is not replaced; baked-light and grid ambient light are in both as they were
- Follow-up (branch vk-gifix): left unreplaced, the back-lit term is the unoccluded environment under a canopy: the garden's leaves and flower petals kept the sky from behind and the flowers turned lavender. g_diffuse now holds the back-lit term as well, its alpha is the whole over the front part, at most 3, and ssgi_apply multiplies the bounce light by it, so the light from behind is covered as the light in front is. The cap keeps the bounce light's error in front from being multiplied more than 3 times; at 16 the garden's walk view was 8.8 levels of 255 from the reference. A leaf open behind and covered in front is darker than it should be; tracing the back hemisphere would need the translucency in the G-buffer, which has no room at 32 bytes a sample.
- The rise view's failure after the filter fix (ad89de72) had a second cause: GI hits (gi_light_term) were not lit through a translucent surface, and the reference's hits (light_term) were, so the traced light under the trees was 10 levels of 255 darker than the reference. Before the filter fix the reference was drawn before its accumulation had caught up, which hid it. gi_light_term lights a hit from its far side through hit_transmission now.
- Evidence: `ssgi_apply.slang:62` against `_lit_shade.slang:605-691`. The removed `g_diffuse` includes the occlusion map, the translucent back-light and the coat attenuation; the added `g_colour * found` has none of them.
- Why: foliage loses its back light (darker); crevices lose their occlusion map (brighter). Both read as mud.
- Fix: write `g_colour` as the exact factor that multiplies irradiance in `ambient` (`albedo * (1 - metallic) * occlusion * coat_attenuation * (1 - translucency)`), and keep the back-lit term out of `g_diffuse`.
- Test: glTF sample spheres with an occlusion map and with translucency, against the 2-bounce reference.
- Effort: 1 day.

V-22. Irradiance cache far field. Quality, by reading.
- Resolution: open
- Evidence: `rt_gi.slang:441-446`: beyond `DEFAULT_FAR = 6` m pixels take only the cache. Each texel gets 1 ray a frame (`cache_fragment`, `:491-505`) blended at 0.1, about 20% noise in 1 m blotches. The cache window is 32x16x32 cells of 1 m (`webgpuraygi.py:55`): plus or minus 16 m across and 8 m up; `cache_irradiance` returns 0 outside it (`rt_gi.slang:110, 129`), so a hit beyond it has direct light only (unverified on a frame). The switch at 6 m can show as a ring.
- Fix: cross-fade rays to cache over 1 to 2 m; more cache rays for cells near the eye; a second, coarser cascade of the cache for the far field; return the environment's irradiance times a visibility estimate outside the window, not 0.
- Effort: 1 to 3 days.

V-23. Off-screen hits of reflections and water. Likely bug, by reading.
- Resolution: deferred until vk-water merges (water.slang shares shade_hit) and the cache update is ordered ahead of the reflections; would bind the irradiance cache, its links and the GI block to the reflection pass (webgpuraygi writes them after the reflections of a frame, with the window of the cache it reads in gi_view.before), move the lookup to an include of rt_gi.slang and rt_reflect.slang, and take cache_irradiance at an off-screen hit when traced GI is on
- Evidence: `_rt_scene_hit.slang:246-247`: an off-screen hit gets `ambient_share * env_irradiance(n)` with `ambient_share = 1`, the full unoccluded sky.
- Why: the bridge underside reflected in the canal is brighter than the underside seen directly, and disagrees with GI.
- Fix: when traced GI is on, use `cache_irradiance` at the hit.
- Effort: half a day.

V-24. Ray alpha test ignores the factor and vertex alpha. Likely bug, by reading.
- Resolution: fixed e4094869 and 8ac4a4b4 (branch vk-review2); the cutoff a ray applies is the material's over the base colour factor's alpha (webgpurays.cutoff_of), the map's alpha is multiplied by the vertex alpha of a material with vertex colours, a material with a cutoff and no map is tested too, and a map with no place in the table is read as opaque where the rest of the alpha is; no new field in the hit record
- Evidence: `_ray_alpha.slang:96-114` reads the base map's alpha only; the raster test multiplies by `base_color.a` and vertex alpha (`_lit_shade.slang:76-81`). `HitRecord.base.w` holds the weather flag, so the factor is not stored.
- Fix: store the alpha factor and a vertex-alpha flag in the hit record and multiply.
- Effort: half a day.

V-25. Coverage of thinned copies keyed by geometry. Bug, by reading. Cheap and exact.
- Resolution: fixed on branch vk-cpu5 (commit "Thinned copies take the share of their own material"); `_coverage` holds each geometry's materials by tail and resources, and `_placements_at` reads the share of the placement's own record
- Evidence: `webgpurays.py:548, 799-810`: `_coverage` is keyed by geometry. One geometry with two masked materials keeps whichever share was noted last.
- Fix: key by `(geometry, tail, resources)`.
- Effort: 1 hour.

### Shading and sampling

V-26. Water specular. Likely bug, by reading; first candidate for the far-water shimmer with V-27.
- Resolution: deferred, widening alpha by the variance of the ripples a pixel leaves out (`ripple_slope_variance`, the energy of the waves faded below 4 pixels) takes the mean level of a low sun's path on a breeze-rippled sheet from 41.5 to 114.6 of 255 (grazing sun, 128 by 96 on lavapipe), which is a picture of its own and wants a rung of the quality ladder before it is a default; a clamp of the lights' highlight at a luminance of 64 changes no pixel of that view (the red flecks in it are the litter's leaves)
- Evidence: `water.slang:318, 368`: roughness down to 0.02, no specular anti-aliasing, no clamp on the lights' lobe. A sun glint on rippled normals peaks near `1/(pi * alpha^2)`, about 2e6 times the light.
- Fix: widen alpha by the ripple normal variance over the pixel footprint (the `footprint` already computed), and clamp specular as reflections are clamped (`rt_reflect.slang:91`, 12).
- Effort: half a day.

V-27. Water and temporal reprojection. Likely bug, by reading.
- Resolution: deferred, the screen-space passes after the water (occlusion, reflections, bounce light, fog) read the depth and G-buffer the opaque surfaces wrote, so a water depth in the frame depth changes the input of each of them; it wants a surface class for water in the G-buffer and the motion pass's water entry (V-85) together. Branch vk-water2 (commit "Traced water marks its pixels surface class 0 for the screen-space passes"): the sheet writes surface class 0 where it covers the bed, so the occlusion, bounce light and reflections trace nothing for the water's pixels and leave its colour alone (`test_vulkan_ray_water.py`); the temporal resolve's reprojection and the volumetric fog still read the bed's depth there
- Evidence: water writes a private depth (`webgpuwater.py:228`), not the frame depth. `taa_resolve.slang:174-194` reprojects water pixels with the bed's or the far plane's depth, misaligning the history whenever the camera translates. Wave motion is not in the motion pass.
- Fix: write water depth into the frame depth after the opaque passes, or give water its own depth and motion target read by the resolve. A reactive mask (V-85) for water lowers the history weight there.
- Test: a translating camera over open water; per-pixel temporal variance before and after.
- Effort: 1 day.

V-28. Sampled shadows, ray lift. Likely bug. Cheap and exact.
- Resolution: fixed d0279ecb (branch vk-water); `ray_lift` in `_sampled_choice.slang`, held by `test_vulkan_sampled_lift.py`: a ground 300 m and more from the eye under a lamp with no ray of its own has a mean level of 16 before and 112 after (96 by 96 on lavapipe)
- Evidence: `rt_shadow_sampled.slang:91, 97` via `_sampled_choice.slang:59` lifts by the constant `reach.x` (5 mm). The mask uses `max(reach.x, 0.001 * -p.z)` (`rt_shadow_mask.slang:192`).
- Why: distant surfaces shadow themselves (speckle).
- Fix: pass the distance-scaled lift.
- Effort: 1 hour.

V-29. Light selection blocks. Likely bug, by reading, not seen on a frame. Overlap: vk-gpu3.
- Resolution: declined, measured on lavapipe over means of 8 frames of the selected picture (sampleLightsFrom 24) against every light shaded: a floor under 200 lamps has a mean error of 0.061 levels and a 99.9th percentile of 0.95 with the rest blended from four blocks, and 0.134 and 1.0 (largest 1.96) with the rest taken from the block that gives the lights, which is the fix named here; lamps close to the floor (height 0.3, radius 1.2 to 1.5) leave 26 levels at the 99.9th percentile either way, along the edge of each lamp's disc where the block's corner pixel is inside it and its neighbour is not, so the double count at a flip of rank (bounded by the difference of the two lights, which is near zero where the ranks cross) is not what the picture shows; V-70 removes the scheme
- Evidence: `_lit_rays.slang:109-151` with `_lit_shade.slang:456-458, 472`: the rest irradiance is blended from 4 neighbouring blocks; the top and picked lights come from the block of best weight (`result.at`). A light in the top set of one block and in the rest of another is counted twice or dropped.
- Why: 2-pixel seams at block edges with many lights.
- Fix: take rest and selection from one block, or subtract the chosen block's top lights from the blended rest. V-70 removes the scheme.
- Effort: half a day.

V-30. Light tile lists overflow. Likely bug, by reading.
- Resolution: fixed 73fff7af (branch vk-review2); the host counts the words a view's lists need (webgpulights.listed_words) and lists a view that would use more than nine tenths of the device's room itself, leaving out the weakest lights of every tile, in place of an overflow flag read a frame later: no readback, and the lights left out are the same each frame
- Evidence: `light_bin.slang:136`: `count = min(count, room - start)` truncates silently. Tiles claim space with `InterlockedAdd`, so which tiles lose lights changes between frames.
- Why: light flicker in dense scenes.
- Fix: write an overflow flag the host reads a frame later and grows the buffer by; keep the strongest lights.
- Effort: half a day.

V-31. Tangent normalisation. Correctness (numerical). Cheap and exact.
- Resolution: fixed 266b9931 (branch vk-review2); the coat's tangent and the anisotropy tangent are normalised only where they have a part across the normal, and a mapped coat normal of no length keeps the geometry's
- Evidence: `_lit_shade.slang:242, 352`: `normalize(tangent - n * dot(...))` on the coat and anisotropy paths has no length guard; the normal-map path guards it (`:232`).
- Fix: the same guard. Effort: 30 minutes.

V-32. Bounds on indices from the host. Quality. Cheap and exact.
- Resolution: open
- Evidence: `_ray_alpha.slang:113`, `_rt_scene_hit.slang:71`: `map - 1` into `hit_textures[1024]` unchecked. `_lit_vertex.slang:205-208`: `joint_palette[first + uint(joints.x)]` unchecked against the skin's joint count.
- Fix: validate at load in NumPy (joints below the joint count, map slots below 1024) and assert in `webgpurays`; a `min` in the shader where the cost is nil.
- Effort: 2 hours.

V-33. Hidden statics in hit shading. Likely bug, by reading.
- Resolution: fixed af439383 (branch vk-review2); HitContext (pixel, ray masks, ambient and emission shares) and the diffuse colour as an output replace six of the seven statics, the zone is cleared after each hit shaded, and an unlit hit no longer keeps the diffuse colour of the hit before it; hit_pixel and shade_hit without a context remain for water.slang, which vk-water owns
- Evidence: `_rt_scene_hit.slang:163-182`: `hit_pixel`, `ambient_share`, `emitted_share`, `hit_diffuse`, `hit_seen`, `hit_casts`, `zone_slot` are module statics used as parameters. `gi_shade_hit` never sets `zone_slot`, so a GI hit takes the zone of the last hit shaded.
- Fix: pass a `HitContext` struct; set the zone in every caller.
- Effort: 1 day.

V-34. Skinned normals. Likely bug for non-uniform scale.
- Resolution: fixed 0341c6a6 (branch vk-review2); skin_normal in _lit_vertex.slang, used by the lit and the wire vertex paths; _lit_motion.slang has no normals
- Evidence: `_lit_vertex.slang:214-217, 304-307` and `_lit_motion.slang`: `normalize(mul((float3x3)skin, normal))` uses the blended matrix, not its inverse transpose.
- Fix: the cofactor of the blended 3x3 (three cross products, as `normal_matrix` in `lib.rs`).
- Test: a joint scaled (2, 1, 1), shader normals against the CPU-skinned path.
- Effort: 2 hours.

V-35. Instance custom index. Quality. Cheap and exact.
- Resolution: fixed abbc70ec (branch vk-review-fixes) for the custom index; RayTracer on VulkanRayScene is not done
- Evidence: `acceleration.py:129` `instance_records` does not mask the custom index to 24 bits; above 16.7M it overflows into the mask byte. `raytracing.py:210-236` (`RayTracer.set_scene`) makes a new top level and records buffer on every change with no budget, beside `VulkanRayScene`.
- Fix: validate the index; build `RayTracer` on `VulkanRayScene`.
- Effort: 2 hours for the check.

## Part C: efficiency

### Memory and the acceleration structures

V-36. Buffer memory placement. Efficiency, the largest item. Confirmed by reading.
- Resolution: fixed bbd79482 (branch vk-review-fixes); the placement table and the staged paths are held on lavapipe and by fake layouts, the speed on a discrete card is not measured; per-frame blocks are V-37 (vk-cpu4)
- Evidence: `device.py:1035-1037`: every `VulkanBuffer` (vertex, index, storage, acceleration-structure storage, scratch, staging) reserves `HOST_VISIBLE | HOST_COHERENT`; `memory_type` (`:404-409`) takes the first type with those flags. Only images ask for `DEVICE_LOCAL` (`:1153`). `BufferHint` (`render/device.py:490`) is never read. The sub-reader's `vulkaninfo` on this machine (RADV, Radeon 8060S, unified memory) listed a host-visible type of the non-device-local heap first. On the usual NVIDIA layout without resizable BAR, the first host-visible coherent type is system memory (layout unverified on an RTX 3060 Ti).
- Why: on a discrete card, BVH traversal, vertex fetch, hit records and scratch would read over PCIe. This is the probable first-order cost for the 3060 Ti target in `RT-REALTIME-PARITY.md`, and on this unified-memory machine it is invisible.
- Fix, in order:
  1. A placement table by use: static vertex, index, acceleration storage, scratch and hit buffers `DEVICE_LOCAL` filled through the staging path (`submission.py` has it); per-frame stream data `DEVICE_LOCAL | HOST_VISIBLE` where offered (BAR or ReBAR), else host; readback `HOST_CACHED`.
  2. `create_buffer` reads `BufferHint` and the usage.
  3. Report the heap sizes and `VK_EXT_memory_budget` (V-66).
- Test: memory type chosen per hint against a fake `memory_properties` with the RADV and NVIDIA orders.
- Gain: on a discrete card, probably several ms of ray and vertex time; unmeasured here, measure on the 3060 Ti.
- Risk: device-local writes need the staging path, which every write from the host then takes; V-37 is the remedy for per-frame data.
- Effort: 2 days.

V-37. Per-frame blocks and the upload barrier. Efficiency, structural. Overlap: vk-cpu4.
- Resolution: open
- Evidence: `submission.py:96-100`, `webgpupass.py:6059-6075, 6091-6097`. The object, frame and instance blocks are one buffer each, written every frame. With a frame in flight `write` always takes the staged copy, and the uploads command buffer opens with an ALL_COMMANDS to ALL_COMMANDS memory barrier, so frame N+1's GPU work waits for frame N to finish.
- Fix: a per-device transient ring of `frames_in_flight + 1` regions for stream data, written directly (host-visible device-local where available), bound with dynamic offsets.
- Test: a still scene's second frame records no staged copy (`check_still_frame`).
- Gain: frames overlap on the GPU; removes one copy and one global barrier per block per frame.
- Effort: 2 days.

V-38. Barriers and render pass layouts. Efficiency.
- Resolution: open
- Evidence: every barrier is MEMORY_WRITE to MEMORY_READ|WRITE at ALL_COMMANDS: `device.py:467-477` (`barrier`), `:505-507, 519-521` (`transition(s)`), after every dispatch (`:1650-1654`), at both ends of a compute pass (`:1804-1807`), around copies (`:1867-1870`), at every render pass begin (`:1971`). Each render pass moves its attachments to the drawn layout and back on exit (`:1971-1985`). `docs/vulkan.rst:1378` counts 33 to 49 passes a showcase frame and 45 us of CPU a pass.
- Fix: typed barriers with stage and access per use (colour write to fragment read, compute write to compute read, transfer to vertex input, AS build to ray query read with `ACCELERATION_STRUCTURE_READ`), batched per pass boundary; attachments stay in their drawn layout across consecutive passes on one target. V-87 (frame graph) derives these.
- Gain: CPU 0.3 to 1 ms a frame (from the 45 us per pass); GPU idle bubbles between dependent passes. Unmeasured.
- Effort: 3 days without the frame graph, part of it with.

V-39. Bottom-level scratch and inputs held for life. Efficiency (memory), measured on lavapipe. Cheap and exact.
- Resolution: fixed 8e8d380d (branch vk-review-fixes); the shared scratch arena is not made
- Evidence: `acceleration.py:57-70, 104-117`. Each bottom-level `Structure` keeps `scratch` and `inputs` for its life. Per triangle on lavapipe: structure 104 B, scratch 129 to 153 B, inputs 48 B. With no update mode both are dead after the build; `timeline.keep` already holds them until it runs.
- Fix: do not store them on the structure after the build is submitted; a shared scratch arena per `set()` call sized to the largest build of the batch.
- Test: after a submission, weak references to scratch and inputs are dead and the audit reports nothing.
- Gain: about 55% of ray-scene memory (2.2x the structure today). On an 8 GB card with the town loaded this is the difference between fitting and not (estimate).
- Effort: half a day.

V-40. No compaction. Efficiency (memory).
- Resolution: open
- Evidence: `acceleration.py:52`: only `PREFER_FAST_TRACE`; no `ALLOW_COMPACTION`.
- Fix: static bottom levels built with `ALLOW_COMPACTION`; a query pool of compacted sizes read a frame later; `vkCmdCopyAccelerationStructureKHR` in compact mode; destroy the original through deferred destruction.
- Gain: typically 30 to 50% of structure size (driver dependent, unverified on RADV and NVIDIA).
- Effort: 2 days.

V-41. One build call and two global barriers per bottom level. Efficiency.
- Resolution: open
- Evidence: `acceleration.py:85-92`: each structure is its own `vkCmdBuildAccelerationStructuresKHR` between two ALL_COMMANDS barriers. 16 builds are 16 calls and 32 barriers, strictly serial.
- Fix: collect the builds of a `set()` and record one call with an array of infos, one barrier after (separate scratch regions, so none between).
- Gain: streaming frames build in parallel on the GPU. Unmeasured.
- Effort: 1 day.

V-42. Top-level rebuild flags. Efficiency.
- Resolution: open
- Evidence: `acceleration.py:52-53, 170-177, 247-263`: any moving placement rebuilds the whole top level with `PREFER_FAST_TRACE`; no `ALLOW_UPDATE`. `RT-REALTIME-PARITY.md:183` records the garden's sway rebuilding it every frame.
- Fix: `PREFER_FAST_BUILD | ALLOW_UPDATE` on the top level; `MODE_UPDATE` with update scratch when the instance count and the bottom-level set are unchanged; a full rebuild every N updates or when the moved share passes a threshold.
- Effort: 1 day.

V-43. Build budget clock. Efficiency. Cheap and exact.
- Resolution: open
- Evidence: `acceleration.py:207, 228`: the 3 ms clock starts at `set()`, so it includes the Python loop over fixed placements, which runs every frame while anything is pending. On a large scene the loop spends the budget and only the one guaranteed structure is built a frame.
- Fix: time only the `bottom_level` calls; add a triangle budget so GPU cost is bounded too.
- Effort: 2 hours.

V-44. Thinned copies are full-size. Efficiency (memory).
- Resolution: open
- Evidence: `webgpurays.py:175-185`: the copy keeps dropped triangles as degenerates, so every masked mesh has a second bottom level the size of the original, with its own scratch.
- Fix: build from the kept triangles with a primitive remap table the hit shading reads; the subsets-of-larger-shares property stays.
- Effort: 1 day.

### CPU work per frame

V-45. Ray block rebuilt on every arrival. Efficiency, measured with a fake device. Overlap: vk-cpu4.
- Resolution: open
- Evidence: `webgpurays.py:740-756`: `_block_of` rebuilds the whole fixed block when `_state()` changes, and `_state()` (both versions) changes on every `add` and `_take`. At 10k fixed placements: steady 0.01 ms; first moving mesh 52 ms; one mesh arriving 21 ms; a token change 103 ms; 75% in `_placements_at` (10k frozen dataclasses at about 2.4 us). `_placements_of` (`:706-709, 747`) constructs placements before it looks them up (24 ms at 10k on any change).
- Fix: an entry's slot changes only on `reset()` or when meshes move: key the block on `(held.generation, moved_meshes_counter)` and rebuild only the new entries. Look up by `(geometry, world, mask, data)` before constructing.
- Test: `check_scaling` on an arrival frame, counting `_placements_at` calls: O(new).
- Gain: arrival frames from about 21 ms to under 1 ms.
- Effort: 1 day.

V-46. `id()` tokens rebuilt every frame. Efficiency and a workspace rule. Overlap: vk-cpu4.
- Resolution: in-progress vk-cpu4: the two scans a frame are answered once per kept walk (c405990e), the ids remain inside that one pass; the serial per Entry and the OGC131 extension are left
- Evidence: `webgpupass.py:1738` `tuple(itertools.compress(map(id, stored), ...))`, then `:1742, 1750` two more passes over the stored entries; the same at `:3358`. `webgpuwater.py:189` `(id(pipeline), index, *key)`. Measured: 0.2 ms at 2k, 1.6 ms at 10k, 5.0 ms at 40k entries a frame. `oglc-check` passes all three: OGC131 misses `map(id, ...)` and `id()` inside a tuple.
- Why: an address can be reused within one store generation, so a key can match a different entry.
- Fix: a serial per `Entry` from `itertools.count`, and the token from `store.generation` plus the settled snapshot held as an object; `store.dynamic_entries()` for the movers; the pipeline object in the water key. Extend OGC131.
- Test: `check_memo_inputs` over the token; OGC131 test cases for both spellings.
- Effort: 1 day.

V-47. O(stored) Python per frame with nothing moving. Efficiency, measured on stand-ins. Overlap: vk-cpu4.
- Resolution: in-progress vk-cpu4: the slots array, the ray token, the casting token and the moving entries are cached on the kept walk (c405990e); the stored part of MapInputs in shadow_casters and list(settled.worlds) are left
- Evidence at 20k entries: `shadow_casters` loop (`webgpupass.py:3399-3407`) 0.9 ms; `runs()` `np.fromiter(entry.slot ...)` (`webgpustore.py:358`) 0.42 ms per view; the ray token (V-46) 0.74 ms; `list(settled.worlds)` (`:3869`).
- Fix: cache on `_Settled` by snapshot and age: the slots array, the stored part of `MapInputs`, the ray token. Leave only movers per frame.
- Gain: about 2 ms at 20k entries.
- Effort: 1 day.

V-48. Static instances re-multiplied and re-uploaded per view. Efficiency. Overlap: vk-cpu4.
- Resolution: open
- Evidence: `webgpustore.py:391-392` and native `view_runs` compute `worlds @ view` and normal matrices for every stored shape per view per frame (208 B each, `webgpuscene.OBJECT_BYTES`); `upload_instances` writes all of it (`webgpupass.py:6153-6159`), staged on Vulkan.
- Why: about 4 MB a view a frame at 20k shapes, again per mirror view.
- Fix: world matrices and tails resident in a storage buffer written on move (`_store.move` tracks movers); the view in the frame block; model-view and normal matrices in the vertex stage. Per-view data falls to a slot index and the indirect record.
- Gain: per-view upload from n x 208 B to n x 4 B plus movers.
- Risk: vertex-stage cost of one more matrix multiply; precision for large worlds (keep camera-relative worlds).
- Effort: 3 days.

V-49. WebGPU gets no static store. Efficiency.
- Resolution: open
- Evidence: `stores()` requires `device.multi_draw` (`webgpupass.py:4036`) and `meshing = self.MESH_PLANS and device.multi_draw` (`:6590`); the WebGPU device never sets `multi_draw`. Every WebGPU frame walks every shape through `static_for` and `mesh_draw`.
- Fix: serve the store without multi-draw: a run's rows become direct `draw_indexed(count, 1, first_instance=...)` calls (the default `draw_indexed_indirect_many` at `render/device.py:1493` already loops).
- Effort: 2 days.

V-50. Bind-group pruning makes a new table. Likely efficiency bug, confirmed by reading. Cheap and exact.
- Resolution: fixed on branch vk-cpu5 (commit "Bind groups are pruned in place"); `_GroupTable.let_go` removes the old groups and plans and keeps the table and its epoch, and a caster set no frame drew for `GROUP_FRAMES` frames is made again
- Evidence: `let_go_groups` (`webgpupass.py:5987-5993`) builds a new `_GroupTable` every 16 frames; `caster_set_plan` sees `found.table is not table` (`:6718`) and rebuilds every caster set plan and `MeshSet`. The old plan holds the old table and its textures.
- Fix: prune in place and keep the table's identity; plans hold the epoch, not the table.
- Test: 17 still frames; `columns.resolved` is the same object.
- Gain: removes a periodic spike sized by the caster templates.
- Effort: 2 hours.

V-51. Buffer growth drops every group and plan. Efficiency and fragility.
- Resolution: open
- Evidence: 27 `self._groups.clear()` sites. The shadow buffer is sized exactly (`webgpupass.py:6101-6104`), so one more part rebuilds every group and every run, mesh and caster plan.
- Fix: a `BufferSlot` that carries a version; group keys include the versions of the buffers they bind; double the shadow buffer as the others are.
- Effort: 1 day.

V-52. Resized targets held by bind groups. Likely memory spike, unverified magnitude.
- Resolution: open
- Evidence: group keys hold textures (`webgpupass.py:6825`; the ray mask and sampled targets). A drag-resize makes new targets each frame while `_groups` keeps the old ones for `GROUP_FRAMES = 16`.
- Fix: drop groups naming a target when it is remade (V-87 owns this).
- Effort: 2 hours.

V-53. Per-block writes in `UniformRing`. Efficiency. Cheap and exact.
- Resolution: deferred (vk-cpu5): the showcase's frame makes 1.9 ring writes of 163 buffer writes, so the saving is a flush point before every submit that no path of the showcase pays for; the writes of the motion pass (61 a frame) and of the skeleton's records (36) were the ones joined
- Evidence: `webgpunodes.py:285`: one buffer write per block; on Vulkan each is a staging copy and a `vkCmdCopyBuffer`.
- Fix: accumulate in a `bytearray` and flush once before encoding.
- Effort: 2 hours.

V-54. Per-draw allocation and per-placement work. Efficiency. Overlap: vk-cpu4.
- Resolution: in-progress vk-cpu4 and vk-cpu5: moving shapes are ray columns (c405990e), posed figures are crowd columns of one (1ebfcdad), steady shadow casters are kept columns (32a37ddf), and the draws of meshes are one `int64` row each recorded by one call (`draw_mesh_rows`, commit "Draws of meshes are recorded as rows of integers"), the motion pass's instanced draws included; the per-draw keys, RayProxy shapes and rigid crowd casters are left
- Evidence: each unplanned draw in `encode` makes a lambda (`webgpupass.py:6913, 6918, 6956`), a 32-field pipeline key, a 21-field `draw_kind` (0.22 us measured), a 14-field mesh-plan key, a `MeshDraw` and a dict write (`:5984`). Rigid crowd figures are own placements re-placed each moving frame (`:1746`, `webgpurays.py:675-679`), about 3 to 4 ms per 1000 moving figures; `RayProxy` shapes are walked every frame (`webgpupass.py:1748, 1781-1793, 2863`); each own placement costs `np.asarray(world).tobytes()` and a hash, 6.6 ms per 10k (`webgpurays.py:767, 785`). `draw_meshes` builds a 12-tuple per draw and PyO3 extracts two `Vec`s per draw (`device.py:1547-1566`, `record.rs:165-179`).
- Fix: compute `kind` once per pass with `PassMode` (V-86); a columnar crowd path writing instance records from `batch.worlds` in one NumPy step; `RayProxy` shapes into `Fixed` with a token of the proxy paths; float32 world bytes carried on the draw; draws to `draw_meshes` as one `int32 (n, 8)` array.
- Gain: 1 to 2 us a draw; crowd ray records to about 0.2 ms.
- Effort: 3 days in all.

V-55. Bounce settling never ends with anything moving. Efficiency.
- Resolution: deferred, not started
- Evidence: `webgpuraygi.py:115-118, 241` and `webgpupass.py:2055-2069`: `BounceSettling` restarts on any `rays.version` change. A car 500 m away keeps `converging` at 400, so `ask_for_convergence` triggers a redraw every frame and on-demand drawing never idles.
- Fix: restart only for changes inside the cache window or GI range; `FrameRays` reports the bounds of what changed.
- Effort: 1 day.

V-56. Hit rows wanted process-wide. Efficiency (memory).
- Resolution: in-progress vk-cpu5 (commit "Hit vertices are made ready once a frame wants records"): the flag is set when the ray scene first writes records, so a process that traces shadows alone makes none; once set it stays set for the process, and `FrameRays._vertices` is not dropped after `_take`
- Evidence: `webgpurays.py:550` sets the module global `webgpuprepare.hit_rows_wanted = True` (`webgpuprepare.py:29, 90`). From then on every static mesh prepared in the process carries 56 B a vertex of hit rows, freed only when a record reads them; with shadows-only rays nothing does. `FrameRays._vertices` keeps a second CPU copy. 5M vertices is about 280 MB each.
- Fix: a per-pass flag set only while records are wanted; drop `_vertices` after `_take`.
- Effort: 2 hours.

V-57. Lights with a ray of their own chosen by scene order. Efficiency and quality. Overlap: vk-gpu3.
- Resolution: deferred, the ladder of OWN_RAYS is measured in plans/VULKAN-GPU-TIME.md and the ranking by contribution is not made
- Evidence: `webgpurayshadows.py:63-75`: the 8 own-ray lights are the directional lights then lamps in scene order. `VULKAN-GPU-TIME.md` records the same.
- Fix: rank by estimated contribution at the camera (intensity over squared distance, range and frustum) with hysteresis. That makes `OWN_RAYS = 4` acceptable (1.2 ms cheaper per the plan).
- Effort: 1 day.

V-58. Skin motion lost when a palette range changes. Quality.
- Resolution: open
- Evidence: `webgpumotion.py:137-156`: any range given out or back changes `palette.stamp`, and `prepare` copies the present palette, so every figure loses skin motion that frame.
- Fix: keep the previous palette per range, so only new ranges fall back.
- Effort: half a day.

V-59. Crowd compute barriers. Efficiency.
- Resolution: open
- Evidence: `webgpuskeleton.py:278-293`, `device.py:1649-1654, 1804-1807`: each crowd opens its own compute pass (full barriers before and after) plus one after each dispatch, up to 5 per crowd; three 32-byte records are three staged writes to one buffer.
- Fix: one 96-byte write per skeleton; one compute pass per batch ordered by stage (all blends, barrier, all worlds, barrier, all palettes).
- Effort: half a day.

V-60. Native outputs copied twice. Efficiency, small.
- Resolution: open
- Evidence: `view_runs` builds bytes float by float (`lib.rs:150-152, 169`), copies into `PyBytes`, then Python copies into the buffer; `tile_lists` output is re-laid out by `_words_of` (`webgpulights.py:331-334`).
- Fix: return an `f32` array without a copy, or write into a caller buffer; emit the shader layout from Rust.
- Effort: 2 hours.

V-61. Present path. Efficiency, small.
- Resolution: open
- Evidence: the acquire semaphore is waited at ALL_COMMANDS on whatever is submitted next (`submission.py:150-152`, `surface.py:163`); `present()` makes an empty `vkQueueSubmit` to signal the image semaphore (`surface.py:174`); the copy uses `LOAD_OP_LOAD` on a fresh image (`webgpupresent.py:192`, `device.py:1937`).
- Fix: wait at `COLOR_ATTACHMENT_OUTPUT` on the submission that draws the image; signal on the copy's own submit; `DONT_CARE`; later fold the copy into the last pass.
- Effort: half a day.

V-62. Readback and staging memory. Efficiency.
- Resolution: open
- Evidence: a new uncached host buffer per readback (`device.py:951, 1843`); the staging free list is never trimmed and first-fit hands a 200 MB buffer to small writes (`submission.py:112, 211`).
- Fix: `HOST_CACHED` readback ring; trim staging to a high-water mark over N frames; best-fit.
- Effort: half a day.

V-63. No pipeline cache on disk. Efficiency (start-up).
- Resolution: open
- Evidence: `device.py:671, 737`, `shaders.py:77-93`: no `VkPipelineCache`; naga output cached for the process only.
- Fix: a disk cache for both, keyed on content hash and device UUID, under the user cache directory through `atomicfiles`.
- Effort: 1 day.

V-64. Descriptor pool search. Efficiency, minor. Cheap and exact.
- Resolution: fixed 5dd76d69 (branch vk-review-fixes)
- Evidence: `device.py:746-750`: once pools fill, each new set tries every pool in reverse, one Python exception per full pool.
- Fix: track full pools and skip them. Effort: 1 hour.

V-65. Texture writes. Efficiency, minor.
- Resolution: open
- Evidence: a one-layer write transitions the whole image with two global barriers (`device.py:1255-1258`); every new image is cleared even when written whole next (`:1167`).
- Fix: subresource ranges; skip the clear when the first write covers the image.
- Effort: 2 hours.

V-66. No memory budget. Quality.
- Resolution: open
- Evidence: no `VK_EXT_memory_budget` query (`device.py:422`); out-of-memory from `vkAllocateMemory` propagates as the raw binding error.
- Fix: read the budget per heap at frame boundaries; a named `DeviceOutOfMemory`; the ray scene's build budget backs off near the limit.
- Effort: 1 day.

### GPU work in the shaders

V-67. Alpha test cost. Efficiency. Overlap: vk-gpu3.
- Resolution: fixed 63eb5165 (branch vk-gpu3) for NO_DUPLICATE_ANY_HIT_INVOCATION; RAY_FLAG_FORCE_OPAQUE on the rays that meet only thinned copies measured 0.2 ms of 9.0 in the garden bounce trace (within the noise of the run) and is not made; the coverage atlas and micromaps are not made; OPENGLCONTEXT_RAY_ALPHA=coarse gives the shadow rays the copies, 2.5 ms of the garden walk
- Evidence: `_ray_alpha.slang:118-127`: a divergent bindless sample per candidate; 14.0 ms of the garden walk (`RT-REALTIME-PARITY.md:181`). Thinned copies are opaque yet the queries use `RAY_FLAG_NONE`. Geometry flags lack `NO_DUPLICATE_ANY_HIT_INVOCATION` (`acceleration.py:114`), so a candidate can be offered twice and spend the budget of 6 or 3 twice (unverified per driver).
- Fix, in order: `RAY_FLAG_FORCE_OPAQUE` for rays that only meet thinned copies (cheap); `NO_DUPLICATE_ANY_HIT_INVOCATION` (cheap); a 1-bit coverage atlas read without the texture table; opacity micromaps (`VK_EXT_opacity_micromap`, https://docs.vulkan.org/refpages/latest/refpages/source/VK_EXT_opacity_micromap.html) where the driver has them.
- Effort: 1 hour for the flags, 3 to 5 days for micromaps.

V-68. Occlusion rays to the closest hit. Efficiency.
- Resolution: open
- Evidence: `rtao.slang:172` runs to the closest hit to read `CommittedRayT` for a falloff.
- Fix: `ACCEPT_FIRST_HIT_AND_END_SEARCH` with two segments (near, far) for the falloff.
- Effort: half a day.

V-69. Cut-out depth prepass runs the whole shade. Efficiency, unverified.
- Resolution: in-progress vk-gpu4: a draw that cannot discard (no alpha mask, unfilled fill or clip plane) takes the vertex stage alone into the prepass and the shift alone into the motion pass (94b7434d); a masked draw still runs `shade()`, and the entry with the alpha test alone is not made
- Evidence: `pbr_lit.slang` `fragment_depth_cutout` calls the full `shade()` (16 extension texture reads, the light loop, ray-query setup) to discard. Whether the compiler removes the dead work is unverified (no slangc here).
- Fix: an entry point running only the alpha test.
- Effort: 2 hours, plus a SPIR-V size comparison.

V-70. Shadows paid twice. Efficiency and quality.
- Resolution: fixed af9cdd04 (branch vk-shadows): the maps of a traced frame hold the casters rays do not meet, fitted to those, and a light has one where such a caster is within its range; a map that holds none is cleared once; the lit pass still takes the darker of the two for a light that has a map. The cube's far plane fitted to those casters is 871e6e66; the skyline's walls, cast by their proxy, are left out by 4d8b2788
- Evidence: `_lit_shadows.slang:191-195`: with ray shadows on, a light that also has a map takes `min(traced, mapped)`, paying for both and bringing map acne into traced shadows.
- Fix: skip the maps for lights with a ray; keep maps only for skinned figures until V-83 lands.
- Effort: half a day.

V-71. Irradiance cache reads. Efficiency.
- Resolution: open
- Evidence: `rt_gi.slang:91-164`: each `cache_irradiance` reads 24 probe texels and 12 link texels, per GI hit and per far pixel.
- Fix: pack the links into one texel per probe (6 bits); resolve each probe's faces once per frame into one texel per face set; about 8 reads.
- Effort: 2 days.

V-72. Material extension reads. Efficiency. Overlap: vk-gpu3.
- Resolution: deferred, the pipelines of the lit pass already leave out the extension reads a material does not use (webgpumaterial.omissions); not measured again
- Evidence: `_lit_shade.slang:151-166`: 16 extension texels read in every lit fragment whatever the material has.
- Fix: branch by a feature bit per group (wave-uniform for most draws).
- Effort: 1 day.

V-73. G-buffer width. Efficiency, unverified.
- Resolution: open
- Evidence: `LitGBufferOutput` writes 7 targets; `weight` and the diffuse and specular ambient could be narrower (R11G11B10) or derived.
- Fix: measure bandwidth with the GPU-time tables; narrow formats where the debug pictures show no loss.
- Effort: 1 day.

## Part D: algorithms

V-74. Light sampling: ReSTIR DI in place of top-N plus picks. Quality and efficiency. Overlap: vk-gpu3.
- Resolution: deferred, not started; the half-size filters now read guides (RayGuide) a reservoir resampling can take its depth and normal tests from
- Now: `light_select.slang` per 2x2 block, once a frame, no reuse: weighted reservoir sampling over the tile's lights, the 8 strongest kept (`SELECT_TOP`), 4 single-sample reservoirs for the rest, and the rest's diffuse as an unshadowed sum. Sampled shadows trace 2 top lights and 1 pick per block, then a 4-step a-trous filter.
- Proposal (Bitterli et al. 2020, https://research.nvidia.com/publication/2020-07_spatiotemporal-reservoir-resampling-real-time-ray-tracing-dynamic-direct):
  1. Per-pixel reservoirs (light index, W, M, target p-hat) in a double-buffered storage buffer replacing the block records of `_select_records`.
  2. p-hat from the pixel's BRDF, light intensity and geometry term, evaluated in a pre-pass from the G-buffer.
  3. Temporal reuse with the depth and normal test of V-11 and M capped near 20.
  4. Spatial reuse over about 5 neighbours with the bias-correcting weight.
  5. One visibility ray for the final sample through `ray_to_source`.
- Gains: drops the unshadowed rest sum (V-76) and the block seams (V-29); 1 ray a pixel against 3 a block. Risk: correlation under motion; needs the cut signal of V-19.
- Effort: 1 to 2 weeks. Do V-11 and V-19 first.

V-75. Tone curve and colour. Quality; the pink and pale hypothesis.
- Resolution: open
- Evidence: `ENGINE_OPERATOR = 'aces_narkowicz'` (`tonemapping.py:75`), applied per channel (`_display.slang:12-15`). NumPy check: a skin albedo of sRGB (0.85, 0.64, 0.55) at exposure 1 comes out (0.86, 0.74, 0.66): g/r 0.86 against 0.75, b/r 0.77 against 0.65. Per-channel curves wash warm colours toward white, blue gaining most, which reads as pale pink. Skin has no subsurface term (`RT-SHOWCASE-SCENE.md:97`) and the bridge holds cloth and skin to a linear albedo of 0.4 (`RT-SHOWCASE-SCENE.md:197`).
- Status: hypothesis for the pink tint. Not confirmed on a frame.
- Diagnostic: render the showcase hero with `khronos_neutral` and with `aces_hill`, same exposure; read a grey card and a skin patch with `webgpudebug.read(context, 'scene')` before the curve. If the tint is in `scene`, the curve is not the cause and fog colour (V-13) and the IBL are next.
- Fix: `khronos_neutral` (hue-preserving, already in `_display.slang`) as the engine default for physical scenes; a skin translucency term on the `diffuseTransmission` path.
- Effort: 1 hour for the switch, 1 day for the measurement.

V-76. Rest-of-lights diffuse from the block. Quality.
- Resolution: deferred until V-74
- Evidence: `_lit_shade.slang:456, 54` and `light_select.slang:159`: the rest uses the block's geometric normal and corner position, with no normal map.
- Fix: store the rest as an L1 SH or ambient cube per block, evaluated with the pixel's normal. V-74 replaces it.
- Effort: 2 days.

V-77. No multiple-scattering compensation. Quality.
- Resolution: open
- Evidence: `_lit_shade.slang:605, 621`: single-scattering GGX and no `(1 - F * E)` weighting of the image-based diffuse. Rough metals lose about 30 to 50% at roughness 1 in a furnace test (estimate from the standard energy curve, not measured here).
- Fix: the split-sum energy compensation using the `ab_table` already sampled: specular times `1 + f0 * (1 / (A + B) - 1)`, diffuse times `1 - (f0 * A + f90 * B)`.
- Test: white furnace spheres at roughness 0 to 1, flat within 2%.
- Effort: half a day, in the GL `pbr.frag` too.

V-78. Ray origins and the shadow terminator. Quality.
- Resolution: open
- Evidence: constant `BIAS = 0.005` world units and positions rebuilt as `origin + dir * t` (`_ray_shadow.slang:33-62`, `_rt_scene_hit.slang:83-93`); the lit-pass ray starts 5 mm along the interpolated normal and self-shadow is decided by it (`_lit_shade.slang:83, 492`). Low-polygon curved meshes (figures at 1k to 10k triangles) show a stepped terminator; far from the origin the constant offset is below float error.
- Fix: hit positions from object-space barycentrics transformed by the instance matrix; an offset along the geometric normal scaled by the position's magnitude (integer ULP steps); for the terminator, move the shading point toward the vertices' tangent planes (the "hacking the shadow terminator" construction). This replaces `reach.x`, `0.001 * z` and `0.3 * cell`.
- Effort: 3 days.

V-79. Hard sun. Quality.
- Resolution: open
- Evidence: `_ray_shadow.slang:36-38`: the directional light has no angular size, so shadows are binary through a one-sample mask (`rt_shadow_mask.slang`).
- Fix: sample a cone of about 0.27 degrees half-angle with blue noise and route the sun through the sampled-shadow filter.
- Effort: 1 day.

V-80. Occlusion rays below the horizon count as visible. Quality. Cheap and exact.
- Resolution: open
- Evidence: `rtao.slang:166` sets `taken = 0` for rays below the flat normal, so normal-mapped crevices read bright.
- Fix: reflect them, as `rt_gi.slang:459` does. Effort: 1 hour.

V-81. Ray alpha budget commits. Quality (bias).
- Resolution: open
- Evidence: `_ray_alpha.slang:93-97`: after 6 candidates (shadow) or 3 (secondary) the next commits. Candidates come in traversal order, so a shadow ray through a sparse canopy with more than 6 candidates is fully occluded.
- Fix: for shadow rays, return the product of transmittances seen so far instead of committing; state the remaining bias in `docs/vulkan.rst#vulkan-foliage-rays`.
- Effort: half a day.

V-82. Thinned-copy coverage and alpha mips. Quality (bias).
- Resolution: open
- Evidence: `webgpurays.py:154-185`: the kept share is the alpha coverage of the whole texture, so an atlas's empty gutters lower it; which cards are kept depends on the card index alone, identical in every instance and frame. `_ray_alpha.slang:110-113` with `webgpupass.py:283-291` reads alpha at a footprint mip of box-filtered mips, which shrinks coverage at the cutoff. `RT-REALTIME-PARITY.md:149` records the canopy bounce 5 levels brighter than the reference.
- Fix: coverage per mesh and material from alpha sampled at each card's UVs, each card kept with its own coverage as probability, the pattern rotated per instance; coverage-preserving alpha mips for masked materials.
- Effort: 2 days.

V-83. Skinned figures absent from the ray scene. Quality (known gap).
- Resolution: in-progress 76cea022, 82161e1f (branch vk-cpu7); the static store's figures are in the ray scene as casters (a compute pass writes their posed positions, one bottom level each with `ALLOW_UPDATE`, refitted in the frames their palette range is written, one in 120 rebuilt a frame) and draw into no shadow map; reflection, occlusion and bounce-light rays do not meet them yet, and the crowds' instanced columns still cast into maps
- Evidence: `_rays_meet` returns False for `draw.skin is not None` (`webgpupass.py:949-951`); `_reflected` and the crowd loop skip skinned draws (`:1000, 1009-1010`). `RT-REALTIME-PARITY.md:84` lists it open.
- Effect: figures cast no traced shadow, are absent from reflections, and occlude nothing for AO and GI, their own surfaces included: flatter and paler than the traced scenery around them (a plausible part of the grey figures, unverified).
- Fix: a compute pass writing posed positions; one bottom level per figure built with `ALLOW_UPDATE`, refitted on pose change and rebuilt every N refits; hit records pointing at the posed buffer; LOD of the refit rate by distance. Interim: capsule proxies per bone.
- Effort: 1 week.

V-84. Reflection reprojection. Quality.
- Resolution: open
- Evidence: `ssr_resolve.slang:94-102`: reflection history is reprojected by the reflector's motion, not the reflected point's, so smooth reflections smear under parallax.
- Fix: for smooth surfaces, reproject the virtual point (surface plus view direction times hit distance).
- Effort: 1 day.

V-85. The temporal upscaler against FSR 2. Quality.
- Resolution: open
- Done: Halton(2,3) with a phase count of 8 over the scale squared (`temporalaa.py:40, 66`), luminance compression, YCoCg variance clip with a box that widens with camera speed, depth-nearest 3x3 reprojection, per-surface motion, Catmull-Rom history.
- Missing against FSR 2 (https://github.com/GPUOpen-Effects/FidelityFX-FSR2): a reactive mask (transparent, water, particles, rain lower the history weight; V-27), a lock or thin-feature mask, and contrast-adaptive sharpening after the resolve (RCAS). No camera cut (V-19) and no NaN guard (V-20).
- Fix, in order: V-20, V-19, a reactive mask written by the water, blended and particle passes (one R8 target), RCAS on the output.
- Effort: 3 days.

## Part E: maintainability and architecture

V-86. Hidden mode flags and three hand-kept keys. Maintainability with correctness risk. Overlap: vk-cpu4.
- Resolution: open
- Evidence: 17 "pass being encoded" flags written outside `_reset_device_state` and read elsewhere (`_shadow_slot` with 7 writers, `_hdr`, `_depth_only`, `_masking`, `_moving`, `_gbuffering`, `_reading_depth`, `_mask_read`). `pipeline()` builds a 32-field key (`webgpupass.py:5795`), `draw_kind()` 21 fields (`:6787`), `run_flags()` 13 (`:6794`). Bind groups are keyed by `draw_kind` without the pipeline (`:6912, 6937`), safe only while layouts agree. `shape_draws` hands 12 results to `_prepare_part` as attributes on `self`; `_flip_winding` and `_sources` (`:2749-2766`) have no finally, so an exception leaves `_flip_winding=True` for the next part. `queue_picks` reads `self._projection`, the last part planned (`:2233`).
- Fix: a frozen `PassMode` dataclass replacing the flags, passed to `encode`, `pipeline` and the group functions; all three keys derived from it; `shape_draws` returns a `ShapeDraws` NamedTuple; plans carry their projection.
- Test: a property test that each `PassMode` field changes the pipeline key, and the group key where it changes a layout.
- Gain: about 300 lines of reset and restore code removed; V-54's per-draw keys computed once per pass.
- Effort: 1 week.

V-87. A frame graph with declared resources. Architecture.
- Resolution: open
- Evidence: `draw_frame` orders 19 `begin_pass` sites by hand; every Vulkan render pass round-trips layouts and issues a global barrier (V-38); pick, scatter and OIT depths are stored and never read; target lifetimes and group invalidation are by hand (V-51, V-52); a new pass touches seven places (a flag in `_reset_device_state`, `_begin_encoding`, the `pipeline` key, `draw_kind`, `run_flags`, `draw_frame`, `webgpudebug.TARGETS`).
- What it derives: barriers with exact stages and masks; layouts kept across consecutive passes; `DONT_CARE` stores for transient depth; culling of disabled options' targets; target lifetimes and aliasing of transient targets (memory on 8 GB); the pass log for free.
- Shape: nodes declare reads and writes of named targets (the `TARGETS` catalogue is the start); planning returns the node list; recording walks it. Start with the screen-space chain (`encode_screen_space` to bloom), which is linear and has the most targets.
- Effort: 2 to 3 weeks; the first step (screen-space chain) 1 week.

V-88. `webgpupass.py` responsibilities. Maintainability.
- Resolution: open
- Evidence: one class of 5657 lines, 208 state attributes. Clusters: layouts (112-257), records and settle (307-1337), `_reset_device_state` (1364-1683, 307 lines), ray feed (1685-1801), `draw_frame` and mirror encode (1803-2342), planning (2343-3060), shadow planning (3281-3505), environment (3506-3822), shapes and crowds (3823-4373), mirrors and zones (4374-4910), statics and textures (4911-5791), pipelines and upload (5792-6207), screen-space encode (6208-6565), encode and bindings (6566-6996). Functions over 150 lines: `_reset_device_state` 307, `draw_frame` 221, `_prepare_part` 213, `shape_draws` 191, `pipeline` 182. `_Planned` is a 70-attribute bag (`:1112-1218`).
- Fix, in order: move the ray feed into `webgpurays.RaySceneFeed` taking plan columns (V-93); `webgpudraws.py` for the records; `ShapePlanner` and `ShadowPlanner` returning records; `webgpuencoder.py`; split `_Planned` into `ViewPlan`, `ShadowPlan`, `CapturePlan`, frozen after planning. Each move is a commit with no behaviour change, held by the existing suite.
- Effort: 2 weeks, in pieces.

V-89. Device interface leaks the Vulkan recorder. Maintainability.
- Resolution: open
- Evidence: `draw_runs` hard-codes "binds the group of its plan at index 1" (`render/device.py:1435`), the pass's numbering. `MeshPlan.registered`, `.prepared` and `MeshSet.kept_in` (`:1599-1632`) are native-recorder state on the generic dataclasses; nothing clears `prepared` if a plan's group or buffers are reassigned (none are today). WebGPU implements 0 of 8 batch verbs and falls back silently. `RenderPassDescription`, `ColorAttachment`, `DepthAttachment` (`:1084-1143`) are unused, and `render_pass` has no store op. `Device.api` and the module docstring name only WebGPU (`:16, 1787`).
- Fix: batched-recording types into `render/recording.py` with the group index a parameter; `prepared` as a per-device side table; frozen plans; delete the unused types or make `render_pass` take `RenderPassDescription` (V-87 wants the latter); a conformance test that a device either implements the batch verbs or reports `multi_draw=False`, logged once.
- Effort: 3 days.

V-90. Layering. Maintainability. Cheap and exact.
- Resolution: open
- Evidence: the Vulkan pass imports `backends.webgpu.pipelines` and `backends.webgpu.targets.begin_pass` (`webgpupass.py:82, 84`), as do 19 other `passes/webgpu*.py`; those modules import only `render.device`.
- Fix: move them to `render/pipelines.py` and `render/passes.py`. Effort: half a day.

V-91. Environment read at import, four copies. Workspace rule. Cheap and exact.
- Resolution: open
- Evidence: `NATIVE = None if renderoptions.env_text('OPENGLCONTEXT_NATIVE')... == 'off' else _native` at module level in `backends/vulkan/device.py:1443`, `passes/webgpustore.py:29`, `passes/webgpulights.py:33`, `passes/shadowmath.py:29`. `set_env` cannot reach them; OGC161 misses an environment read inside a conditional expression.
- Fix: one `OpenGLContext/nativecore.py` with `native()` through `env_flag_once`, also checking the module's API level (V-95). Extend OGC161.
- Effort: 2 hours.

V-92. Options re-read from the environment per call. Workspace rule. Cheap and exact.
- Resolution: fixed 1996f7e6 and 668041e7 (branch vk-review-fixes) for bloom, shadowCascades and instancing; the two IBL variables stay as they were because the viewer reads the same names as text through the same memo
- Evidence: `env_flag`/`env_number` (not `_once`) for `bloom` (`webgpupass.py:2743`), `shadowCascades` (`:3372`), `iblIntensity` and `iblStudioFill` (`:3533, 3535`), `instancing` (`:4985`, about 8 calls a view).
- Fix: `_once`. Effort: 30 minutes.

V-93. Ray option sprawl and test seams. Maintainability.
- Resolution: open
- Evidence: `OPENGLCONTEXT_RAY_ALPHA` and `OPENGLCONTEXT_MIRROR_RAYS` are environment-only and process-wide (`renderoptions.py:420`, `webgpupass.py:1719, 2109`), unlike every other ray option. The field defaults read the variables with `env_flag` while the pass uses `env_flag_once` (`contextdefinition.py:277-278` against `webgpupass.py:1689`). GI defaults are written twice (`webgpuraygi.py:48, 61, 63` and `renderoptions.py:562-567`). `FrameRays` tests need a real Vulkan device (`tests/unit/backends/webgpu/test_webgpu_rays.py:126-137`) although the bookkeeping is pure Python; a 60-line fake ran all of it.
- Fix: definition fields for both; one reader per variable; GI defaults in one table; the ray feed (`upload_rays`, `_reflected`, `_stored_*`, `webgpupass.py:1686-1801, 936-1016`) moved into a `RaySceneFeed` in `webgpurays` taking plan columns; the fake `RayScene` and device shipped in `OpenGLContext.testing`.
- Effort: 1 day.

V-94. Native module build and tests. Maintainability.
- Resolution: open
- Evidence: no workflow builds `native/render_core`; `version()` is 0.0.1; every native test uses `importorskip`, so CI runs no differential test; callers fall back silently through `getattr(NATIVE, ..., None)`. `plans/rust-engine.md:421` records a stale build that listed lights in NumPy at 6 ms against 0.3 native. There are no Rust `#[test]`s and every recorder needs a real device (`loaded()`).
- Fix: an `API_LEVEL` in `lib.rs` checked by `nativecore.native()`, warning once on a stale build; a CI job (`maturin build`, install, run `test_render_core*.py`); split each recorder into resolve-and-validate and emit behind a `Recorder` trait with an `ash` emitter and a `Vec<Command>` emitter, exposed to Python for differential tests without a GPU.
- Effort: 2 days.

V-95. Single-thread rule not stated or asserted. Maintainability.
- Resolution: open
- Evidence: native recording runs with the GIL released on command buffers from `device.command_pool` (`device.py:446-451`), which Vulkan requires to be externally synchronised. No lock and no assertion keep recording on the render thread. Only `finalize` callbacks run elsewhere, and they append to a deque (safe).
- Fix: assert the owning thread in `begin_commands` and `Timeline._commands`; state the rule in `docs/vulkan.rst`.
- Effort: 2 hours.

V-96. Audit gaps. Maintainability. Cheap and exact.
- Resolution: fixed 0ebe61c5 (branch vk-review-fixes)
- Evidence: `draw_mesh_set` (`device.py:1605-1627`) never calls `audit.uses`; `draw_runs` (`:1536`) and `draw_meshes` (`:1572`) do. The command hooks patch `OpenGL.vk` process-wide and are never removed at `close()` (`audit.py:479-487`, `device.py:186`).
- Fix: `audit.uses` with the plans' handles and shared sets; remove the hooks when the last auditing device closes.
- Effort: 2 hours.

V-97. `device.py` size and duplication. Maintainability.
- Resolution: open
- Evidence: 2010 lines, `VulkanDevice` about 830. `VulkanSwapImage.__init__` copies `VulkanTexture`'s attributes by hand (`:1265-1277`). The memory barrier is built twice (`:470-474, 513-517`), the shared-group list three times (`:1531-1535, 1564-1571, 1616-1623`), timer and occlusion `poll`/`wait`/`_collect` are near copies (`:1711-1731, 1764-1784`). `self.used = timeline.next_number` repeats `timeline.keep` (`:1076-1077`).
- Fix: `resources.py`, `encoders.py`, `queries.py`, `frame.py`, `barriers.py` (V-38's home); helpers for the duplicates.
- Effort: 2 days.

V-98. Duplicated temporal arithmetic and constants. Maintainability. Cheap and exact.
- Resolution: open
- Evidence: `webgputemporal.resolve_settings` (`:92-104`) repeats `taapass.TemporalResolve.resolve` (`taapass.py:137-148`); `TRIMMED_DEPTH = -(101*1.01)` at `_flat.py:2785` and `webgpupass.py:2346`.
- Fix: `temporalaa.resolve_terms(...)` returning the numbers; the constant in `shadowmath`; a differential test between the two packers.
- Effort: half a day.

V-99. Small code faults in the pass. Maintainability. Cheap and exact.
- Resolution: open
- Evidence: `self._cull` written at `webgpupass.py:4689, 4694` and never read; `shape_mask` uses `any(path is gone for gone in left)` per shape (`:4687`), `collapse` calls `singles.remove` in a loop (`:5013`), `each not in planned.proxy_casters` on a list (`:2880`); the same fog lookup three times in `_prepare_part` (`:2745, 2842, 2846`).
- Fix: delete; identity sets; compute once. Effort: 2 hours.

V-100. Docs drift in `docs/vulkan.rst`. Documentation. Overlap: the docs agent.
- Resolution: in-progress, branch vk-testfix; the audited recorders list names `record_mesh_set`; the placement section exists; the sections on barrier policy, when deferred destruction runs and the single-thread rule (V-95) are not written
- Evidence: `:1323-1330` says `submit` waits for the GPU so the next frame's Python does not overlap it, against `:1471` and the code; `:1471` says two frames run while the next records (V-14); `:1416-1419` on retirement (V-16); `:1432-1433` lists only `record_runs` and `record_meshes` as audited; no section on memory placement, barrier policy or when deferred destruction runs.
- Fix: correct each, and add a "Memory and synchronisation" section stating placement, barriers, frames in flight and the single-thread rule.
- Effort: half a day after V-14 and V-36.

V-101. Error reporting in skeleton and palette paths. Maintainability.
- Resolution: open
- Evidence: `_grow` (V-09) and pose submissions have no audit label distinct from frames; `audit.py:304` labels by `counted` only.
- Fix: pass a label through `submit` for pose, grow and upload submissions.
- Effort: 1 hour.

V-102. GL and device passes share options but not their readers. Maintainability.
- Resolution: open
- Evidence: the GL pass and the device pass each read `bloom`, `instancing`, `shadowCascades` and the IBL options with their own default expressions (V-92); the temporal terms are duplicated (V-98); `TRIMMED_DEPTH` (V-98).
- Fix: an `options.FrameOptions` read once per frame from the context (`renderoptions`), passed to both passes; the GL and device passes keep only what differs.
- Effort: 2 days.

V-103. Pose and palette submissions in the frame count. Maintainability, documentation.
- Resolution: fixed (branch vk-testfix, the commit that sets this line); `Device.submit` and `docs/vulkan.rst` list the counted and the uncounted submissions
- Evidence: pose submissions are `counted=False` and are paced by the render frames; `_grow`'s copy is counted (V-09); this rule is written nowhere.
- Fix: document which submissions are counted, in `render/device.py`'s `submit` docstring and `docs/vulkan.rst`.
- Effort: 1 hour.

V-104. Ray scene in `raytracing.py` beside `acceleration.py`. Maintainability.
- Resolution: open
- Evidence: `RayTracer` (`raytracing.py:210-236`) keeps its own top level, records buffer and full builds; `VulkanRayScene` has the budget, growth in place and the held bottom levels.
- Fix: `RayTracer` built on `VulkanRayScene`; one place for build flags (V-40 to V-42).
- Effort: 1 day.

## Prioritised roadmap

1. Crashes and invalid API use, cheap and exact, this week: V-01, V-02, V-04, V-05, V-06, V-20, V-31, V-91, V-92. About 2 days together. V-03, V-07, V-08 next (2 days).
2. Memory placement and frame overlap: V-36, then V-14, then V-37. Measure on the 3060 Ti before and after V-36; it changes every GPU number in `VULKAN-GPU-TIME.md` on a discrete card. 1 week.
3. GI and temporal correctness, the visible defects: V-19 (cut signal, everything temporal depends on it), V-11, V-12, V-13, V-21, V-27, V-26. 1 to 2 weeks. Coordinate with vk-gpu3.
4. Ray-scene memory and build cost: V-39 (cheap), V-43, V-41, V-42, then V-40 and V-44. 1 week. V-39 before any memory measurement on 8 GB.
5. CPU spikes and per-frame cost: V-45, V-46, V-47, V-50, V-53, V-56. 1 week. Coordinate with vk-cpu4.
6. Shading quality: V-28, V-80, V-24, V-25, V-29, V-30, V-77, V-75 measurement. 1 week.
7. Structure: V-86 (`PassMode`), then V-87 on the screen-space chain, then V-88 in pieces, V-89, V-90, V-94. Several weeks; V-86 first because V-54 and V-87 build on it.
8. Larger algorithm work, after 3 and 7: V-74 (ReSTIR DI), V-83 (skinned figures in the ray scene), V-85 (reactive mask and sharpening), V-78 (ray origins), V-22 (cache far field), V-67 micromaps.

Dependencies: V-74 needs V-11 and V-19. V-85 needs V-19, V-20, V-27. V-87 needs V-86 and makes V-38, V-51, V-52 fall out. V-36 makes V-37 necessary (device-local per-frame data). V-70 waits for V-83 where figures still need maps. Defer V-63, V-71, V-73 until the GPU-time tables show them.

## Done well, to keep

- Deferred destruction by `weakref.finalize` with serials and destroyers that hold no reference to the resource (`device.py:326-353`, `submission.py:161-163, 201-214`); writes to in-flight buffers staged behind the frame (`device.py:1059-1077`, `submission.py:79-93`); copy-on-in-flight for texture tables (`device.py:876-886`).
- The `vk-fault` fix (`bfcf2752`): `Timeline.keep` and `Structure.rebuild` keep inputs until the build runs, with an audit test (`tests/unit/backends/vulkan/test_vulkan_audit.py`). No other host write of that shape was found in the ray passes.
- The lifetime audit (`audit.py`): fault address to allocation, submission journal, serial mode.
- The top level rebuilt in place within capacity so bind groups survive, with 1.5x growth and the bottom levels held until the next build (`acceleration.py:151-177, 257-265`); scratch aligned to `minAccelerationStructureScratchOffsetAlignment` (`:66-69`); the build budget always builds one structure, so streaming progresses (`:207`); the 3x4 instance transform vectorised and correct (`:128`).
- Weak-keyed caches on objects in the ray feed (`acceleration.py:187`, `webgpurays.py:548-563`); the steady ray frame at 0.01 ms for 10k placements (`webgpurays.py:660-665`); hit buffers that grow in place, evict and return ranges (`:248-384`).
- Distance-scaled ray lift for depth-reconstructed origins (`rt_shadow_mask.slang:192`, `rtao.slang:156`, `rt_gi.slang:435`); geometric normal from the nearer depth (`_geometric_normal.slang`); below-horizon GI rays reflected; probe link visibility against leaks; `limited_sample` handling NaN, half range and fireflies; every bindless index through `NonUniformResourceIndex`; GGX visible-normal reflection sampling.
- A reference path trace inside the GI pass with tests measured against it (`tests/unit/backends/vulkan/test_vulkan_ray_gi.py`).
- The temporal plan shared by GL and device passes, history reset on resize, field of view, layout and scene change; a jitter phase count that follows the upscale ratio (`temporalaa.py:66`).
- Shadow memory committed only after `submit` (`webgpupass.py:2070-2084`); shadow maps skipped when inputs are identical (`MapInputs`, `ShadowMemory`).
- Native code: every `unsafe` block is FFI over handles Python owns; Python indices are bounds-checked in Rust (panic, not memory corruption); differential tests native against NumPy for `view_runs`, `tile_lists` and the shadow fits, and a test that the loop runs without the GIL; `SkinPalette` returns ranges through a render-thread queue.
- No `isinstance` on backend types in the passes; features go through capability flags; GC collection at the frame boundary (`gcpacing.collect_between_frames`).

## Open questions for the maintainer

1. Memory placement (V-36): is resizable BAR assumed on the target machines? With it, per-frame data can be device-local and host-visible; without it, every per-frame write needs the staging path and V-37's ring.
2. Should GI with an incomplete ray scene (V-12) trace what is built, or wait only for structures within reach? The first is simpler; the second keeps the picture closer to the settled one.
3. Is a hue-preserving tone curve (`khronos_neutral`) acceptable as the engine default for physical scenes (V-75), or does the showcase's look depend on the per-channel ACES fit?
4. Is skin translucency on the `diffuseTransmission` path enough for the figures, or is a screen-space subsurface pass wanted (V-75, V-83)?
5. ReSTIR DI (V-74) replaces `light_select`, `_select_records` and the sampled-shadow scheme. Is that acceptable while vk-gpu3 is reworking ray reuse, or should it land after that branch merges?
6. The frame graph (V-87): build it in the engine for both device backends, or only for Vulkan first?
7. Thread rule (V-95): is recording on one thread a permanent constraint, or is parallel recording of shadow and view passes on the plan?
