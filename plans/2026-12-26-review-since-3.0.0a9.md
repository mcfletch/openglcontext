# Review of the changes since 3.0.0a9, 2026-12-26

Status: work started 2026-12-27; the resolution lines say what is done. Range: `v3.0.0a9` (`04ef26886`, 2026-11-04) to `develop` (`4fa7ca91`, 2026-12-26). Line numbers are at `4fa7ca91`.

The range holds 21 findings on defects and 21 on maintenance. Six defects come first: three Vulkan failure paths that can crash or strand a window (R-01 to R-03), OpenGL picks dropped with ambient occlusion on (R-04), rendering changed by opening the settings screen (R-05), and tilesets that share a mutable scene (R-06). Three structural problems cost the most to work with:

- One class, `WebGPUPass`, has 7,172 lines and 307 methods (R-22).
- Lighting effects are written twice, in GLSL and Slang, and four have drifted with no test between them (R-23).
- 95 rendering options state their defaults at about 85 call sites as well as in the definition (R-24).

Each finding carries a `- Resolution:` line. `python scripts/review_status.py plans/2026-12-26-review-since-3.0.0a9.md` prints the counts. Followed by `list --status open` it names what is open, and by `board --write` it rewrites the table.

<!-- status-board:start -->
| status | findings |
|---|---|
| open | 0 |
| in-progress | 0 |
| fixed | 42 |
| deferred | 0 |
| not-reproduced | 0 |
| declined | 0 |
| total | 42 |

Not yet fixed or settled: none.
<!-- status-board:end -->

## The diff in numbers

| Measure | At the tag | At develop |
|---|---|---|
| Commits, merges | | 2,264, of which 211 merges |
| Lines added, removed | | 374,102, 18,003 |
| Engine Python lines (without `OpenGLContext/tests`) | 205,516 | 301,425 |
| Functions over 100 lines | 22 | 36 |
| Functions over 60 lines | 137 | 186 |
| `except Exception` or `BaseException` in the engine | 309 | 417 |
| `# noqa` in the engine | 474 | 799 |
| `ContextDefinition` fields | 58 | 127 |
| Distinct `OPENGLCONTEXT_*` names in the engine | 82 | 167 |

Where the added lines are: `tests/unit` 119,775, `shaders/compiled` 54,560 (generated), `passes` 53,297, `docs` about 31,000, `plans` about 18,000, `shaders/slang` 13,606, `backends` and `render` and `renderapi` about 23,000.

Long functions grew by 64% in number while the engine grew by 47%. 8 of the 40 longest functions are in `webgpupass.py`.

## Method

- Five readers each took one area: the device pass, the GL passes with the GLSL/Slang comparison, the backends with the native core, the tests, and the scenegraph with context and loaders. A sixth pass measured size, unused names, packaging, CI and generated files over the whole engine.
- Evidence is marked. "Verified" means the coordinating reader read the code path or ran a CPU-only script after an area reader reported it. "Read" means one area reader read it. "Inferred" means the effect follows from the code and was not seen.
- No test suite and no GPU work was run.
- Partly read or only scanned: `physics/joltengine.py`, `physics/service.py`, `viewer/sceneviewer.py`, `character/crowd.py`, `lightmap*`, `probegrid*` and `reflection*` passes, `backends/gl` and `backends/gles`, `backends/vulkan/audit.py`, `loaders/gltf/writer.py`, most X3D nodes, `ui/`, and most test modules. No finding there means no reading, and is not a clean result.
- "Unused" means no reference by name in this repository or in the sibling projects of the workspace. The engine is a public library, so a public name still needs a deprecation decision.

Two earlier reviews cover part of the range. [2026-12-09-vulkan-raytracing-review.md](2026-12-09-vulkan-raytracing-review.md) has 49 findings open and 7 in progress of 104. [2026-12-21-vk-spike-code-review.md](2026-12-21-vk-spike-code-review.md) has 26 findings and no resolution lines. This document refers to them by id where they overlap.

## Part A: defects

### High

R-01. Vulkan. Closing a window after a device timeout destroys objects in use.
- Resolution: fixed 1858c29cf; `tests/unit/backends/vulkan/test_vulkan_surface.py`.
- Evidence: verified; the crash is inferred. `VulkanSurface.close` (`backends/vulkan/surface.py:193`) skips its wait when `device.lost` is set, then destroys views, semaphores, swapchain and surface. A device is noted lost when a wait runs out (30 s), while the queue may still be working. `VulkanDevice.close` handles this with `timeline.settle()` and destroys nothing if a submission is still running, but the presenter closes first.
- Fix: call `timeline.settle()` in the surface and leave its objects where the answer is False. One test with a fake timeline.
- Size: small.

R-02. Vulkan. A device loss seen by a poll, acquire or present is not recorded.
- Resolution: fixed 2fe3e053c and 4d3e438d1; `tests/unit/backends/vulkan/test_vulkan_submission.py`, `tests/unit/backends/vulkan/test_vulkan_surface.py`.
- Evidence: verified. Only `Timeline.submit` and `Timeline.wait_for` catch `VkErrorDeviceLost`. `Timeline.finished` (`submission.py:207`), `acquire` and `present` (`surface.py:145-182`) and the idle waits do not. `WebGPUPass.__call__` (`passes/webgpupass.py:2408`) re-raises while `device.lost is None`, and only a device noted lost is replaced.
- Consequence: the frame raises, and the window does not recover.
- Fix: one context manager that notes the loss, used at every fence, queue, acquire, present and idle call.
- Size: small.

R-03. Vulkan. A failure late in `VulkanDevice.__init__` leaves a device on a destroyed instance.
- Resolution: fixed b3e21c911; `tests/unit/backends/vulkan/test_vulkan_device.py`.
- Evidence: verified; the crash at exit is inferred. `create` (`backends/vulkan/device.py:403`) destroys the instance on any exception. The `VkDevice`, pipeline cache and command pool are not destroyed, and `processexit.at_exit(self.save_pipeline_cache)` is registered at line 293, before the quirks are read at line 301.
- Trigger: a misspelt name in `OPENGLCONTEXT_VULKAN_QUIRKS`.
- Fix: read quirks and audit mode before the device is made, destroy the device on failure, register the exit hook last.
- Size: small.

R-04. OpenGL. Picks are dropped with ambient occlusion, SSR or SSGI on and temporal anti-aliasing off.
- Resolution: fixed 83e6b3f66, and `passes/frameplan.py` (9fc523346) now settles the pick route; `tests/unit/context/test_pick_screen_space.py`, `tests/unit/passes/test_frame_plan.py`.
- Evidence: verified. `use_mrt` (`passes/_flat.py:3099`) tests `not self._temporal_frame` only. The id buffer is made only when `not self._gbuffer_active` (line 3162). `_begin_bloom` runs before `Render` and sets that flag. No buffer exists, `submitAsyncPicks` is skipped, and `context.pickEvents.clear()` runs at line 3220. `docs/lighting-pipeline.rst:285` and a comment in `pbr.frag` say the region render is used.
- Fix: add `and not self._gbuffer_active` to `use_mrt`, and one GL test per option asserting that the handler ran.
- Size: one line and a test.

R-05. Options. Reading a definition changes how the scene is drawn.
- Resolution: fixed bb1564ba6; `tests/unit/context/test_option_reads_store_nothing.py`.
- Evidence: verified by script. `renderoptions._value` (`renderoptions.py:310`) treats a field as unset while its name is absent from `__dict__`, and reading a field stores its default there. After one read, `_value` went from None to False for `depthPrepass`, to 0.5 for `reflectionAtlas` and to 15.0 for `qualityTarget`. The settings screen copies a definition with `ui.session.copy_node`, which reads every field.
- Consequence: call sites disagree with the field. The device pass uses True for an unset `depthPrepass` (`webgpupass.py:8109`), and 0.25 for an unset `reflectionAtlas` while tracing (line 6116). Opening settings switches both.
- Fix: the option table of R-24. Until then, make `copy_node` skip fields absent from `__dict__`.
- Test: copying a definition changes no `_value` answer.
- Size: the short fix is small; the table is medium.

R-06. 3D Tiles. Two uploaders of the same files share one mutable scene.
- Resolution: fixed b564d4ba6 and a1065d010; `tests/unit/world/test_tiles_two_worlds.py`, `tests/unit/world/test_tile_scene_holders.py`.
- Evidence: the sharing is verified, the picture is inferred. `_SCENES` (`loaders/tiles3d/gltf_uploader.py:102`) is process-wide, and `_uses` (line 380) is counted per uploader. `mount_ground` (`scenegraph/terrain/ground.py:383`) replaces `shape.geometry` in the shared scene. A second world finds a `GroundPatch` with no `positions`, skips it, and draws with the first world's shading and matrix. The first uploader to finish deletes GL objects the second still draws.
- Trigger: two contexts, or a reload before the first world is collected.
- Fix: hold the table per uploader, or count uses in the shared table and mount ground on a copy.
- Size: about 60 lines.

### Medium

R-07. OpenGL. The temporal resolve lets a NaN into the history.
- Resolution: fixed ff106dbb1 (the bounce and reflection rays), 34569817e; `tests/unit/passes/test_taa_resolve.py`.
- Evidence: the missing guard is verified, the spread is inferred. `shaders/slang/_taa.slang:63` has `finite_colour`; `taa_resolve.frag` has none, and no `.frag`, `.vert` or `.glsl` file calls `isnan` or `isinf`.
- Fix: port `finite_colour` for the scene and the history, with a test that draws a NaN texel. About 10 lines.

R-08. OpenGL. Screen-space bounce light ignores occlusion, clear coat and translucency.
- Resolution: fixed ff106dbb1 (vertex-lit surfaces), dbba201f3; `tests/unit/passes/test_gbuffer_diffuse.py`.
- Evidence: verified. `pbr.frag:1874` writes `albedo * (1.0 - metallic)`; `_lit_shade.slang:758` writes `albedo * (1.0 - metallic) * occlusion * ambient_passed`.
- Consequence: occlusion-mapped crevices and coated surfaces are brighter on GL.
- Fix: write the Slang expression, under the parity test of R-23. About 15 lines.

R-09. Both APIs. Screen-space GI alone asks for no further frames.
- Resolution: fixed 8504f2e64 (GL) and 30a53527b (device pass); `tests/unit/passes/test_screen_space_gi_frame.py`.
- Evidence: verified on GL (`_askForConvergence`, `passes/flateffects.py:1114`, counts TAA, probe grids and SSR); read on the device pass (`webgpupass.py:2749`). The filter blends 0.25 of each new frame.
- Consequence: a window that draws on demand can stop on the first noisy frames.
- Fix: a `converging` count, as SSR has. About 20 lines.

R-10. Options. `env_number_once` keeps the first caller's default.
- Resolution: fixed 8cc20a317; `tests/unit/backends/test_render_options_environment.py`.
- Evidence: verified. `renderoptions.py:418` caches the number including the default. `webgpupass.py:6116` passes 0.25 or 0.5 depending on whether the frame traces, so the first frame decides for the process.
- Fix: cache the parsed variable or a marker for unset, and apply the default after. About 15 lines.

R-11. Device pass. One small view ends the loading phase for the whole frame.
- Resolution: fixed 912e1ba36; `tests/unit/backends/webgpu/test_webgpu_build_budget.py`.
- Evidence: the path is verified, the effect is inferred. `shape_draws` runs once per view and clears `_loading` for any view with shapes and nothing deferred (`webgpupass.py:5325`). It overwrites `_unbuilt` with each view's count (line 5328).
- Trigger: a small bottom layer of a `LayerSet`, or a `RenderedTexture` with its own scene.
- Fix: sum over the frame and decide once at the end of `prepare`. About 30 lines.

R-12. Device pass. A shape that fails to build is retried and logged every frame.
- Resolution: fixed e6e0a8e07; `tests/unit/passes/test_failing_layers.py`.
- Evidence: verified. `webgpupass.py:5246-5251` logs a traceback and continues; nothing records the failure, and the failed work is not charged to the budget. `broken_node` (line 3885) already handles this for layer nodes.
- Fix: keep an empty `_Static` for the shape, watched as others are, so an edit retries it. About 25 lines.

R-13. Device pass. The diffuse-transmission memo has an incomplete key.
- Resolution: fixed 32912ee4d; `tests/unit/scenegraph/test_memo_inputs.py`.
- Evidence: verified. `_translucent` (`webgpupass.py:2362`) keys on `(store.generation, len(main.stored))`. Swapping one held level of detail for another changes neither.
- Consequence: traced shadows keep the wrong answer for the light's far side.
- Fix: use `stored_token`, as the caches beside it do, with a `check_memo_inputs` test. About 5 lines.

R-14. Device pass. Texture projectors decode their picture for every view of every frame.
- Resolution: fixed 1eeb67e6c; `tests/unit/backends/webgpu/test_webgpu_layers.py`.
- Evidence: verified. `projectors` (`webgpupass.py:3941`) calls `texture_texels`, which converts and flips the image; `projector_picture` then compares every texel.
- Fix: keep texels by node and image identity. About 15 lines, and a `check_still_frame` case.

R-15. Device pass. Watched ids are never removed.
- Resolution: fixed 680aa6064; `tests/unit/backends/webgpu/test_webgpu_static_store.py`.
- Evidence: verified. `Changes._ids` and `_placing` (`passes/webgpuwatch.py:91`) only grow. A reused id counts an unrelated node's signal as a change. The comment accepts this for one node; a streamed world adds every tile's nodes.
- Fix: rebuild the sets from live store entries when the walk's structure changes. About 40 lines.

R-16. Particles. Swarms are never dropped.
- Resolution: fixed ff106dbb1 (frames whose layer nodes are held), 7d2b9798a; `tests/unit/backends/webgpu/test_webgpu_swarm_hold.py`.
- Evidence: read, and no removal from `_swarms` exists in `scenegraph/particleswarm.py`. An unused swarm holds its emitters and their paths, so the old scene stays in memory. Animating a look field makes a swarm per value.
- Fix: drop swarms not formed for a set number of frames. About 15 lines.

R-17. Disk cache. Making a key raises in a frozen application.
- Resolution: fixed 2c83e82a3; `tests/unit/scenegraph/test_diskcache_frozen.py`.
- Evidence: an area reader reproduced it with a zipped module (`NotADirectoryError`); inferred for PyInstaller. `_file_digest` (`diskcache.py:126`) calls `os.stat` on a module's `__file__`, and `cached_array` makes the key with no guard.
- Trigger: `dusksky.dusk_panorama` at 1,024 wide or more, or a tileset with a dusk record.
- Fix: fall back to the loader's source or the distribution version, and skip the key when the cache is disabled. About 20 lines.

R-18. Ray tracing pass. A mesh written in place stays frozen.
- Resolution: fixed 98d17196 by removing the pass, 2026-12-27
- Evidence: verified by reading; an area reader reproduced it on the CPU. `mesh_of` (`passes/vulkanraytracepass.py:81`) compares cached positions with the mesh's own buffer, which `PBRMesh.set_vertices` writes in place. The arrays are the same memory, so they always match.
- Scope: contexts with `rayTracing=True` only. In the engine that is `oglc-raytrace`.
- Fix: key on `deform_version` and copy the arrays, or remove the pass (R-38).

R-19. Vulkan. Smaller faults on error paths.
- Resolution: fixed d8af39d10; `tests/unit/backends/vulkan/test_vulkan_device.py`, `tests/unit/backends/vulkan/test_vulkan_surface.py`.
- Evidence: read.
  - `VulkanBuffer.__init__` and `VulkanTexture.__init__` leak the handle when memory runs out.
  - `VkError` from adapter enumeration or `vkCreateDevice` is not turned into `DeviceUnavailable`, so an explicit `apiFallback` does not run.
  - A swapchain that stays suboptimal is reconfigured on every second frame, and that frame is dropped (`surface.py:183`; the persistent case is inferred).
  - `immediate()` leaks its command buffer when the body raises.
- Fix: four small changes, each with a fake-device test.

R-20. Lookup and round-trip faults in new helpers.
- Resolution: fixed 2976e49f8; `tests/unit/scenegraph/test_lettering.py`, `tests/unit/viewer/test_camerapath.py`.
- Evidence: verified.
  - `lettering.find_font('DejaVu Serif')` answers `DejaVuSans-Bold.ttf`. `matchName` returns a list, `Path(list)` raises, and `except Exception: pass` hides it (`scenegraph/lettering.py:46`).
  - `CameraPath.to_json` (`viewer/camerapath.py`) omits `times`, so a path with uneven times comes back evenly spaced.
- Fix: about 15 lines, and a round-trip test with uneven times.

R-21. Captures. Child processes inherit device-selection variables.
- Resolution: fixed 5b21b36c7; `tests/unit/backends/test_render_options.py`.
- Evidence: read. `renderoptions.ENVIRONMENT` lists `OPENGLCONTEXT_EGL_DEVICE` and omits `OPENGLCONTEXT_VULKAN_ADAPTER`, `OPENGLCONTEXT_WEBGPU_ADAPTER` and `OPENGLCONTEXT_NATIVE`. A reference capture can then run on another device.
- Fix: derive the set from the `OPENGLCONTEXT_` prefix with named exceptions.

## Part B: structure

R-22. `WebGPUPass` holds most of the renderer.
- Resolution: fixed; steps 1 to 5 in 3f81cbdc0, 90a2a7ce1, 031737d68, a1aafbe60 and 11b013da2, and step 6 in 195993eb0, a9fc41316, 47636b8bd, ca86f3936, 63f0a0bfc, 781a57786 and a2a3f0633. `passes/device/devicepass.py` has 2,309 lines, and `tests/unit/tooling/test_devicepass_size.py` limits its statements. What else could leave it is in [SHARED-PASS-STRUCTURE.md](SHARED-PASS-STRUCTURE.md). The frame's cost, the commit before the split (680aa6064) against 2026-12-28, on a Radeon 8060S at 1920 by 1080 with no native core (`scripts/scene_sweep.py`, median of 3): camera/sway 0.71 and 0.78 ms, shadows/point4 1.06 and 1.07, materials/tex100 1.45 and 1.52, figures/f10 2.42 and 2.50, moving/n400 6.19 and 6.26, unique/u1000 11.01 and 11.70. The later tree also holds the fixes made after the split.
- Overlaps: V-88, S-1, A-1. Those are open, and the file grew from 6,996 lines on 2026-12-09 to 8,138 on 2026-12-21 and 8,960 now.
- Evidence: verified by syntax tree. The class spans 7,172 lines with 307 methods and 245 attributes, of which 236 are set in one 384-line method, `_reset_device_state`. `shape_draws` is 263 lines, `_prepare_part` 237, `draw_frame` 212, `pipeline` 210, `encode` 173.
- `PassState` and `PassReads` (`webgpupassstate.py`) landed after the earlier reviews and replaced the encoding flags. The planning flags remain: `_prepare_part` reads or sets `_main_part`, `_capturing`, `_capture_hdr`, `_part_view`, `_lit_by`, `_sources`, `_flip_winding` and five more, and `shape_draws` returns results through `_stored*` and `_crowd_*`. R-11 is a defect of this kind.
- Fix, in order, one commit each and with no change of behaviour:
  1. `ViewRequest` (frozen) in and `ViewShapes` out for `_prepare_part` and `shape_draws`. About 200 lines.
  2. `devicedraw.py`: `_Mesh`, `_Draw`, `_Static`, `_Planned`, `_Settled`, `_BuildBudget`. About 1,650 lines with no pass state.
  3. `devicerayscene.py` (`upload_rays`, `moved_rays`, `posed_rays`), about 190 lines.
  4. `devicemirrors.py`, about 380 lines.
  5. `devicepipelines.py`: `pipeline`, `encode`, plans, groups, bindings, about 650 lines. A pure function from draw traits and `PassState` to a pipeline description replaces three hand-kept keys (`pipeline`, `mesh_plan`, `draw_kind`).
  6. `devicestatics.py`, `deviceshapes.py`, `deviceshadowplan.py`, `deviceenvironment.py`, `devicescreen.py`.
- Each part is an object that owns its attributes. The 15 attributes four or more parts use go in one `FrameState`. About 1,300 lines stay in the pass. About 60 test files read its private attributes and change with it.
- Hold the line meanwhile: a size limit for this file in the gates, lowered with each extraction.

R-23. Lighting effects exist twice, and four have drifted.
- Resolution: fixed c435de701, 34569817e and dbba201f3; `tests/unit/backends/test_slang_screen_passes.py` compares each GL screen pass with its Slang one. Decided 2026-12-27: the GLSL stays hand-written, with this differential test in place of generation.
- Evidence: R-07 and R-08 are verified; the other rows are read. `test_slang_screen_passes.py` compares WebGPU with Vulkan. No test compares GL with either for these four.

| Effect | Drift on the GL side |
|---|---|
| TAA | no guard against non-finite colours (R-07) |
| SSGI | diffuse colour without occlusion and coat (R-08) |
| SSR filter | sigma to 1.6 and reach to 2, against 2.2 and 3 in Slang (verified) |
| SSR history | does not reject texels of another surface |
| SSR roughness | no weight across roughness edges |
| AO and SSR upsample | depth and normal weights differ from `_upsample.slang` |

- Bloom, IBL, shadows, OIT, zones, probe grid and water also have two sources. Their constants match and picture tests cover them.
- Fix:
  1. Add GL to the cases of `test_slang_screen_passes.py`. It should fail on the rows above. Half a day.
  2. Port the Slang versions to GLSL. One to two days.
  3. Move shared numbers into Python constants written into both sources.
- Decision for the owner: Slang can emit GLSL. Generating the full-screen passes from one source would end this class of defect. A trial on `taa_resolve` would show whether the output meets the GLSL 330 and ES 300 floors. This was not tried.

R-24. 127 definition fields, with defaults in two places.
- Resolution: fixed a9f011b78, 444ca819f, bb1564ba6 and 9d8c90cf0; `tests/unit/context/test_option_table.py`, `tests/unit/backends/test_render_settings_nodes.py`.
- Evidence: the count is verified; the grouping is read. About 95 fields are rendering options. About 31 are read only by the device pass and about 18 only by the GL pass, and nothing in the definition says which. About 85 call sites repeat a default beside the field's own. R-05 and R-10 follow from that.
- Overlaps: `depthPrepass`, `depthPrepassCutouts` and `depthPrepassAuto`; separate screen-space and ray-traced switches for GI, reflections and occlusion; `renderScale`, `dynamicResolution`, `qualityLadder` and `qualityTarget`.
- Fix:
  1. Extend the `LIGHTING_OPTIONS` table in `renderoptions` to every rendering option: name, variable, default, APIs, and a default that may depend on the frame. Every reader goes through it.
  2. Make reading an option field store nothing.
  3. Group fields into nodes, as `audio`, `physics` and `navigation` are: `rays`, `gi`, `fog`, `water`, `reflections`, `shadows`, `quality`, and `drawing` for GL diagnostics.
  4. Replace paired switches with one choice, for example `reflections = off | screen | rays`.
- Do steps 3 and 4 before 3.0 final. These names become public API there.

R-25. `PBRPass` is 23 classes sharing one `self`.
- Resolution: fixed 9fc523346, 29da62b8a, 75e4569ad, 806e610b2, 7b854fd45 and 04a442338; `tests/unit/passes/test_frame_plan.py`, `tests/unit/passes/test_glscreenpass.py`. The device side of the shared structure is in [SHARED-PASS-STRUCTURE.md](SHARED-PASS-STRUCTURE.md).
- Evidence: the class count is verified. The area reader counted 549 method definitions and 261 stored attributes, 21 of them stored by more than one class. `FlatPass` is 2,798 lines. `Render` is 269 lines and `_shaderRenderOpaque` 273. R-04 comes from two mixin flags that describe one frame.
- Fix, in order:
  1. A `FrameTargets` value made by `_begin_bloom` (HDR, G-buffer, temporal, pick route) in place of the flags. About 200 lines.
  2. The scene walk out of `_flat.py` (`GatheredPaths`, `WalkMemo`, `RenderSet`). About 900 lines with no GL.
  3. `ShadowMapMixin` (1,780 lines, 72 methods) into a `CasterPool` with no GL and a renderer that the pass holds.
  4. `ZonesMixin` (1,439 lines, 72 methods) the same way.
- A GL `ScreenPass` like the device pass's would remove the repeated target, draw, delete and `except Exception` code in the seven screen-space modules.

R-26. The native core is a second implementation nothing checks.
- Resolution: fixed c613eed29 (the CI job), f5a0766e6 and 2cfad1d7b (fixes 1 to 4), 24cec0bfe (five functions that did not pay for two copies removed) and 7b8b9633f (the command tape removed; the measurements are in [NATIVE-FRAME.md](NATIVE-FRAME.md)); `tests/unit/backends/test_nativecore.py`. The core is at interface 4, and a build of interface 3 is refused.
- Overlaps: V-94, A-6.
- Evidence: verified. `native/render_core` is 2,443 lines of Rust. No workflow builds it and the wheel does not carry it. The build in the workspace virtualenv, dated 2026-12-10, declares no interface, so the engine refuses it and uses NumPy. `test_render_core.py` then skips with the reason "OPENGLCONTEXT_NATIVE is off", which is wrong. The other native tests skip, or call the refused build directly. Nothing in this container compares interface 2 with Python.
- Correction, 2026-12-27. The refusal came from a stale build in this workspace's virtualenv, not from the core. A build of the current source loads, and since `3b1ce85c` the tests take the build the engine takes. The refusal began on 2026-12-20 with the interface check (`257ce233`), so a run from the virtualenv between then and 2026-12-26 23:56 used NumPy unless a rebuilt library was on its path. The figures of [RUST-SCENE-CORE.md](RUST-SCENE-CORE.md) and [NATIVE-FRAME.md](NATIVE-FRAME.md) report native recorder calls, so they had the core. The glisteel and twig-bb runs of 2026-12-26 put a rebuilt core on their path in most of the recorded commands.
- Measured 2026-12-27 on the Radeon 8060S at 1920x1080, Vulkan, core on against off, two runs each: glisteel (Ashdown, autopilot) 11.4 ms a frame against 13.3; the showcase (hero path, full quality) 23.0 against 24.1.
- Ten module-level `NATIVE = nativecore.load()` assignments fix the answer at import, so `renderoptions.set_env` cannot change it (V-91, partly fixed).
- About ten computations have both forms, and the 18 tape opcodes are written in `backends/vulkan/commands.py:32` and in `tape.rs`.
- Fix while the core is on hold:
  1. One CI job that builds it and runs the comparison tests, with a skip there counted as a failure.
  2. Skip reasons that name the refused interface.
  3. Call `nativecore.load()` where the core is used.
  4. Drop the `hasattr` probes, since the interface number covers them.
- Then measure each function. Remove those that do not pay for two copies. [RUST-SCENE-CORE.md](RUST-SCENE-CORE.md) says the changes that reached 60 frames a second on the RTX 3060 Ti did not need the core.

R-27. Package and module names do not say what they hold.
- Resolution: fixed 4570a5be3 (log text and gate) and 2bd47cae7 (the moves); `tests/unit/backends/test_backend_boundary.py`. The device pass is `passes/device/`, the wgpu device `backends/webgpu/`, the neutral modules `backends/common/`, and `renderapi` is gone.
- Evidence: verified for the counts. `renderapi/` holds the wgpu device and `contexts.py`, while Vulkan's device is in `backends/vulkan`. 20 pass modules import `backends.webgpu.pipelines` or `.targets`, which name no API (V-90, still open). The `webgpu*` pass modules serve Vulkan too, and the ray modules among them run only on Vulkan. A Vulkan user's log says a shape "could not be prepared for WebGPU".
- `tools/gl_surface.py:102` checks imports of `gl`, `gles` and `webgpu` and not `vulkan`, so `passes/vulkanraytracepass.py` passes the layering gate unlisted.
- Fix: correct the log text and the gate now. Then move `renderapi/webgpu` to `backends/webgpu`, `contexts.py` beside `render/api.py`, and the two neutral modules to `backends/common`. Move the pass modules to `passes/device/` in one mechanical commit, after the R-22 split so files move once.

R-28. `backends/vulkan/device.py` is 2,706 lines.
- Resolution: fixed 872604a20 and 3e3bad8a4; `device.py` has 892 lines, and `tests/unit/backends/vulkan/test_vulkan_device.py` holds its behaviour.
- Overlaps: V-97.
- Evidence: read. The loop that binds shared and listed groups is written four times. Buffers, textures, pipelines, queries, encoders and adapter choice share the module.
- Fix after R-01 to R-03: `adapters.py`, `resources.py`, `pipelines.py`, `queries.py`, `encoders.py`, `frame.py`. Keep lifetime and submission in `device.py`.

R-29. The shared device interface carries one backend's fast path.
- Resolution: fixed ed963eeb1 (one error type), 7b8b9633f and 4f2e81885; `tests/unit/backends/vulkan/test_vulkan_mesh_plans.py`, `tests/unit/backends/vulkan/test_vulkan_ray_queries.py`. Rays are in `render/rays.py` and batched draws in `render/batcheddraws.py`. A plan holds one field of its backend, `recorded`.
- Overlaps: V-89, A-4.
- Evidence: read. Five batched draw methods in `render/device.py` are overridden by Vulkan alone. `RunPlan`, `MeshPlan` and `MeshSet` hold native-recorder fields (`prepared`, `registered`, `kept_in`). `update_texture_table` raises `NotImplementedError` where the other optional calls raise `DeviceUnavailable`.
- Fix: optional protocols for ray queries, texture tables and batched draws. Raise one error type. Keep recorder state in a table the backend owns.

R-30. `ContextCore` has 122 methods in 2,403 lines.
- Resolution: fixed 1ad933e5b, e3a0aed47, 9c7b792a2 and a8a084ae4; `tests/unit/context/test_windowopening.py`, `tests/unit/context/test_capturerun.py`, `tests/unit/context/test_sessionhooks.py`, `tests/unit/context/test_contextservices.py`, `tests/unit/context/test_pickqueue.py`.
- Evidence: verified for the size.
- Fix: held objects with one-line delegates on `Context`. Start with window opening and API fallback (`context.py:540-685`) and auto-exit with the capture clock (723-860). Both can then be tested without a window. Telemetry, services and the pick queue follow.
- `Physics` (142 methods), `JoltEngine` (142) and `SceneViewerMixin` (82) are the next largest. The first two grew by under 90 lines in this range and can wait.

R-31. Scenegraph nodes import render passes.
- Resolution: fixed c613eed29, e9716547c and 21994784a; no scenegraph module imports a render pass, and `tests/unit/backends/test_backend_boundary.py` holds it.
- Evidence: read. `scenegraph/hdrbackground.py:290` calls `passes.webgpuibl`, `scenegraph/nurbs.py:213` takes bit flags from `passes.pbrpass`, and `character/webgpuskeleton.py:29` uses a global of `passes.webgpuskin`. The engine has 1,180 function-local imports of its own modules, 63 of them in `webgpupass.py`.
- Fix: flags in a module with no API, and passes that register what a node needs.

R-32. Showcase scenery ships in the engine wheel.
- Resolution: fixed 0796b0c7e and 5c3224e1d; `tests/unit/tooling/test_demoshell.py`. The demos are in b862649 on `develop` of `openglcontext-raytrace-demo`.
- Evidence: read. `weather_demo`, `forecourt`, `harbour` with `water_demo`, `gi_alley` with `gi_demo`, and `fog_demo` are about 1,800 lines, each used by its own command. `openglcontext-raytrace-demo` exists for this content.
- These five and `lighting_lab` also repeat the parser, `--size` parsing, `help()` and a `main()` of about 28 lines, and choose their API in three different ways.
- Fix: a `bin/demoshell.py` of about 60 lines, which saves about 180. Then move the five to the demo project, with their commands, tests and docs references. `fog_demo` and `lighting_lab` need `mirrorhall`, which stays.
- `scenegraph/facade.py` and `interiors.py` are generic and documented. Keep them in the engine.

R-33. Built shaders are in version control.
- Resolution: fixed 2026-12-27; the workflows build the files, and the history was rewritten without them
- Evidence: verified. `shaders/compiled` holds 107 built files and is 11 MB. Its 54,560 added lines are 15% of the diff. The range stored 2,880 versions of these files, 145 MB of git objects, so each edit to a shared include adds several megabytes to every clone. Two branches that edit the same shader conflict there as well as in the source.
- The files are needed at run time where `slangc` is absent.
- Fix: build them in the release workflow and in a CI job that also checks the manifest, and fetch or build them for a checkout. If they stay in the repository, commit them once at each release or merge to `develop`, and mark them `linguist-generated` and `-diff` in `.gitattributes`.
- Decided 2026-12-27: build them in CI, in the release and in the dev container, and rewrite the history without them.
- The rewrite, 2026-12-27: `git filter-repo --invert-paths --path OpenGLContext/shaders/compiled`, pushed to `develop`, `gltf-scenes-test` and the 24 `vk-*` branches. A clone of `develop` went from 216 MB to 102 MB. `main`, `master` and the release tags kept their hashes. The hashes written in `plans/` and `docs/` are the new ones, except `6025ca6b`, whose commit held only built files and is gone.
- A clone made before the rewrite must be cloned again, or reset to `origin/develop` with its own commits rebased. A merge from an old clone brings the files back.

## Part C: tests

R-34. Seven modules skip when the rendering child fails.
- Resolution: fixed 6077faace; `tests/unit/tooling/test_child_crashes_are_failures.py`.
- Evidence: two verified in full. `test_shadow_rendering.py:48-60` discards the child's stderr, then skips on a timeout, a missing picture or a size mismatch. `test_gltf_environment_sky_render.py:56-72` does the same. A crash in the shadow pass reads as "OpenGL context unavailable".
- Also: `test_tiles_terrain_render.py:38` (verified), `test_tiles_vegetation_render.py:42`, `test_octahedral_impostor_gl.py:186`, and two that skip when the application does not start, `test_event_injection_interactive.py:46` (verified: only where its event socket never opened) and `test_pick_delivery_interactive.py:42`.
- Fix: `tests/unit/viewcapture.run_child` or the plugin's `skip_if_child_had_no_context`, which skip only where there is no context. Treat as urgent, since these can hide a crash.

R-35. Set-up code is copied; test bodies are not.
- Resolution: fixed c613eed29, 1a48c8fbc, 08f174b11, 3865f4415, 1bb7ffe96, 7853f7229, 94c2f0ba6, 1537c6590, 8daa106b4, 3bfe99834 and 717ac01cb: every replacement of the table exists and its copies use it; [docs/testing.rst](../docs/testing.rst) describes them.
- Evidence: counted by syntax tree over 1,546 modules in `tests/unit`. 233 groups of identical bodies hold 685 copies. Whole tests are copied in only 12 pairs. Savings are estimates.

| Copied | Copies | Replacement | Lines saved |
|---|---|---|---|
| Open a scene, draw, return pixels (`drawn`, `frame`) | 201 | `testing.scenes.draw_scene(children, *, frames=1, each=None, settle=False, **definition) -> ndarray` | 700 |
| "Is this API here" fixtures (`available`, `core`) | 113 in 111 files | plugin marker `needs_api(*apis, software=False, profile='core', validation=False)` | 500 |
| Fixtures that open a device | 29 | plugin fixtures `vulkan_device` and `open_vulkan_device(...)`, beside `webgpu_device` | 170 |
| Evaluate a GLSL function per pixel | 9 | `tests/helpers/glsl_eval.py`: `evaluate(fragment, values, **uniforms)` | 145 |
| Physics `make`, `physics`, `run_for` | 26 | `testing.physics.inline_physics()` and `run_for()` | 120 |
| `metrics`, clock and queue doubles | 29 | fixtures in `tests/unit/conftest.py` | 95 |
| Tree walks for shapes | 13 | `tests/helpers/scenegraphs.shapes_in(node)` | 80 |
| Camera matrices | 8 | `tests/helpers/cameras.py` | 72 |
| Pick doubles | 4 | `tests/helpers/doubles.py` | 60 |

- 79 of the modules with an API guard also use `scene_context`, which already skips where the API is missing. Many of those guards can be deleted.

R-36. The suite is one flat directory whose modules import each other.
- Resolution: fixed c613eed29, d0b46d095, 311a955b7 and 89a70301c (step 1), 99d8e0afa (step 2) and d72aa36d7 (step 3); `tests/unit/tooling/test_no_test_module_is_imported.py`. The directories are listed in [AGENTS.md](../AGENTS.md).
- Evidence: counted. 122 files import from another test module, most from `test_webgpu_mesh_pool` (15), `test_depth_prepass` (14) and `test_webgpu_parity` (12). `webgpu_scenes.py` is 3,677 lines and 423 functions, and 72 files import it, 19 of them Vulkan tests.
- Fix:
  1. Move shared parts to `tests/helpers`. Split `webgpu_scenes.py` along its 23 section comments into `tests/helpers/scenes/`.
  2. Make one module, parametrised by API, of each GL and WebGPU pair: `screen_space_reflections_frame`, `screen_space_gi_frame`, `ambient_occlusion_frame`, `layer_gbuffer`. This also closes the test gap of R-23.
  3. Then sort into directories by subject (`gltf`, `physics`, `x3d`, `ui`, `passes`, `scenegraph`, `tooling`), with `backends/vulkan` and `backends/webgpu` for tests of one API. Update the globs in `test.yml` and the paths in `test-costs.json`.

R-37. Tests and gates that let a fault through.
- Resolution: fixed; the CI jobs, the strict waivers, the wall-clock limits, the device pass report and the shared `percentile` are done (f5a0766e6, 530945563, dfc863267, 144431e88, 4008d0771, 2a7b49fe4; `tests/unit/gltf/test_gltf_conformance.py`, `tests/unit/backends/webgpu/test_webgpu_pass_report.py`), and the tests that read engine source to check behaviour now run it (cb9dc5a4f, 2cd6f9407; `tests/unit/scenegraph/test_object_id_blend.py`). `test_declared_shims.py` still reads source, for `TYPE_CHECKING` declarations that exist nowhere else, and `test_webgpu_device_loss.py` reads wgpu's.
- Evidence: the CI and `xfail` items are verified, the others read.
  - No workflow runs ruff, mypy or `oglc-check`. They run in preflight and the edit hook only. The `serial` and `visual` tests run in no CI job.
  - A waived glTF view calls `pytest.xfail` before it compares, so a fixed view is not reported (`test_gltf_conformance.py:182`). Use a strict marker.
  - Nine wall-clock limits are not marked `serial`. The tightest are `test_landscape_colliders.py:429` (40 ms) and `test_webgpu_emitters.py:168` (50 ms).
  - 15 files read engine source with `inspect.getsource`. `test_transparent_blend.py:15` has a pixel test beside it and can go.
  - Private attributes are used 3,382 times in 453 files, 1,448 of them in asserts. This raises the cost of R-22. Give the pass a read-only report of the state tests ask for.
  - `scripts/frame_bench.py` and `scripts/scene_sweep.py` have different `percentile` functions, so their p95 figures cannot be compared. Share a `scripts/benchlib.py`.

## Part D: what can be removed

R-38. Unused and superseded code.
- Resolution: fixed 586406db6, a96572aae, a1dceb7f3, c928d08a3, 8a67528e9, 8802703a8 (removals) and dca76baad (`_check_regression_capture` is called); no name of the table is left in the engine.
- Evidence: verified by name search unless marked.

| What | Where | Note |
|---|---|---|
| Cluster culling | `passes/flateffects.py:675-748`, `instancing.cluster_cull`, `OPENGLCONTEXT_INSTANCE_CLUSTER_CULL`, `docs/instancing.rst`, `docs/environment.rst` | No caller outside tests. It unpacks 5 names from 6-item records and raises `ValueError`; the handler falls back, so its test passes. About 150 lines. Older than the tag. |
| `set_anisotropy`, `set_diffuse_transmission` | `passes/pbrpass.py:2256-2273` | They set names that are macros over the material block, so the calls do nothing |
| `_split_figures`, `self._cull` | `passes/webgpupass.py:1249`, `2133`, `6279`, `6284` | `_cull` is written and never read (V-99) |
| `MirrorRecord` | `passes/webgpumirrors.py:64` | |
| `caster_set` | `passes/webgpushadow.py:261` | `caster_set_plan` is a different function and is in use |
| `forget_cull_state` | `passes/instancing.py:449` | |
| `watch_all` | `scenegraph/lightmap.py:220` | |
| `appearance_shaders` | `scenegraph/x3dshaders.py:981` | |
| `_GLSLObjectCache` | `scenegraph/shaders.py:608` | |
| `_check_regression_capture` | `testing/framebuffer_comparison.py:406` | Nothing calls it, so the capture its class sets up does not happen |
| `yeildVertices`, `allIncreasing`, `measure_text`, `debugImageTexture`, `getNearFar`, `_rest_value`, `hasExtension` | `scenegraph/indexedlineset.py`, `scenegraph/nurbs.py`, `text/shadertext.py`, `atlas.py`, `move/viewplatform.py`, `character/mixer.py`, `extensionmanager.py` | Older than the tag |
| `loaders/tiles3d/geomorph.py`, four builders in `tiles3d/vegetation.py`, two in `foliage.py` | about 220 lines | Tests only (read) |
| Caster helpers | `passes/shadowmixin.py:1627-1776` | Four methods, tests only (read) |
| `oglc-vrml` | `bin/vrml_view.py`, `pyproject.toml:171` | Marked for removal after one release cycle, added 2026-07-22 |
| Two `.orig` files | `plans/OMI-ENVIRONMENT-SKY.md.orig`, `plans/TERRAIN-ASSET-FORMATS.md.orig` | Merge leftovers in version control |
| `tests/perf.data`, `tests/failing-on-pbr.txt` | | The first is empty; neither is referenced (read) |
| `scripts/test_core_compatibility.py`, `tests/run_core_tests.py`, `tests/runalltests.py` | | Overlap `profile_sweep.py` and `test_all_scripts.py` (read) |

- `rayTracing=True` was removed on 2026-12-27: the pass, `RayTracer`, `shaders/vulkan` and `oglc-raytrace`. The ray options of the raster pass cover the same effects.

## Part E: documentation

R-39. `AGENTS.md` is 145 KB and is out of step with the packages.
- Resolution: fixed ce52ba019; `tests/unit/tooling/test_module_list.py`.
- Evidence: verified. The directory map is 83 KB over 1,061 lines and is loaded into every agent session. It lists `taapass.py` and `temporaldriver.py` twice. It says it must be complete, and 21 pass modules appear in it neither by name nor under a wildcard, among them `flateffects.py`, `shadersource.py`, `selection.py`, `bloom.py`, `transmission.py`, `webgpustore.py`, `webgpumeshpool.py`, `webgpumaptable.py` and `webgpulightselect.py`.
- Fix: one line per package in `AGENTS.md`. Generate the module list from the first line of each docstring into `docs/`, with a test that fails on a module that has none.

R-40. Text that is wrong or hard to read.
- Resolution: fixed c613eed29, 6454350b9, a9f011b78, 2cd6f9407 (the text) and d65d507db (E501 at 120 for `passes/`).
- Evidence: read.
  - `contextdefinition.py`, near line 177, calls compatibility the default profile. Core is the default.
  - `backends/__init__.py` calls WebGPU a stub and omits Vulkan.
  - The docstring of `webgpupass.py` says the overlay is not drawn; `encode_overlay` draws it.
  - `character/population.py`, `add_walker`: the text stops in mid-sentence.
  - The comment "None where it is not installed is built for another interface" is copied into about nine modules with a word missing.
  - `_shadow_inc.glsl:67` calls the light size an artist's setting. `_lightSize()` returns a constant 0.02.
- 2,976 of the 28,603 lines in `webgpu*.py` are over 120 characters, against 90 lines in `pbrpass.py` and `_flat.py` together. `line-length` is 100 and E501 is ignored. Enable E501 at 120 for `passes/`, reflowing each file as R-22 moves it.

R-41. Plans do not show what landed.
- Resolution: fixed c613eed29, 6e30a5cc8; a change to plans only, with no test.
- Evidence: verified. `PROJECT-PLAN.md` describes `VULKAN-BACKEND.md`, `TEMPORAL-AND-SCREEN-SPACE-LIGHTING.md`, `RT-REALTIME-PARITY.md` and `NATIVE-FRAME.md` as work on branches, "not merged" for the first two. All four are in `develop`. The review of 2026-12-21 has no resolution lines, so its state has to be found from the code.
- Still true at `develop`, checked for this review: P-1 (no device cache of pipelines or layouts), P-4 (NumPy arrays made per allocation), V-90, V-98 (`TRIMMED_DEPTH` in two files) and V-99. S-2 and A-2 are partly done by `PassState`.
- Fix: set the statuses, and give the 26 findings resolution lines.

## Part F: broad excepts

R-42. The render path catches everything in 187 places.
- Resolution: fixed 87f446991, f87866a02, a82a58562, 040e2a051, f06eca4e4 and 5137717fc; `tests/unit/passes/test_device_pass_failures.py`, `tests/unit/passes/test_failing_layers.py`. BLE001 is on. `passes`, `render` and `backends` hold 78 broad handlers, from 193. Those of the device pass raise under the pytest plugin.
- Evidence: counted. `passes` went from 113 to 157, and `render`, `backends` and `renderapi` hold 30. Most log. Three found here hid a defect: the cluster-cull `ValueError` (R-38), the font lookup (R-20), and per-frame retries (R-12). `webgpushadow.py:361` and `:508` are two identical blocks that log nothing (read).
- Fix:
  1. One helper for "delete, and log at debug", through `disposal`.
  2. `LayerGuard` for optional layers, which logs once and stops.
  3. A test mode in which those handlers re-raise, switched on by the pytest plugin. The cluster-cull test would then have failed.
  4. Ruff's BLE001 for new code.

## Order of work

1. Before the next release: R-01 to R-06, R-34, and the one-line parts of R-07, R-10, R-13 and R-20. Each is small except R-06. Start with R-34, so that the rest is tested by a suite that reports crashes.
2. Next: the remaining defects of Part A, the removals of R-38, the CI jobs of R-26 and R-37, and the re-raise mode of R-42.
3. Parity: the GL cases of R-23 and the merged test modules of R-36, then the GLSL ports.
4. Before 3.0 final, because they set public names: R-24, R-27 and R-32.
5. Structure, in pieces: `ViewRequest` and `FrameTargets` first, then the splits of R-22, R-25 and R-28. The fixtures of R-35 go in before those splits, since they reduce the test files each split touches.
6. Owner's decisions: R-33 (built shaders), generated GLSL in R-23, the native core in R-26, and `rayTracing` in R-38.

## To keep

- Resources are destroyed by submission number after their last use, and a device is left undestroyed while a submission runs.
- `render/` imports no graphics API, and a gate checks it.
- Slang is one source for WGSL and SPIR-V, with a manifest that detects a stale build.
- `PassState` and `PassReads` as values, and the frame as a list of passes.
- `webgpustore`, `rayjoin`, `firstload`, `lighttable`, `shapestate` and the shared temporal plan work without a device.
- `check_memo_inputs`, `check_still_frame`, `check_scaling` and the conformance classes, which are also run against flawed backends to prove they fail. `testing/conformance.py` belongs in the package, since outside backends subclass it.
- `quirks.py`: a table with the evidence, the reason and the fixed version for each entry.
- All 167 environment names appear in `docs/`.
