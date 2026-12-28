# Rendering backends review, 2026-11-24

Status: review only, no code changed. Branch `rendering-backends`, reviewed at 0815c880 (the merge of `fix-webgpu`), with the docs and plan commits up to 1ea2970a read afterwards. The six earlier reviews (`v2_*.txt`) and their merged fixes are not repeated. This review looks at what they did not cover (selection, registration, the two device interfaces, documentation) and at what the four fix branches added.

Method:

- 115 files read or scanned by syntax tree: `render/`, `backends/`, `renderapi/`, `windowsystem/`, `passes/webgpu*.py`.
- 14 small scripts run against the tree (scratchpad `sel/`), each requesting an API a different way, including unavailable ones.
- `oglc-check` over the same files and over 2015 test functions in the render, webgpu, backend and es test files: no finding. No test function lacks an assertion or a check call.
- `tools/gl_surface.py`: 2 modules import a graphics API outside `backends/` (`testing/esreadback.py`, `renderapi/webgpu/device.py`), 1 call in total.
- `test_context_backend`, `test_render_backend`, `test_device_interface_duplicates`, `test_backend_boundary`: 97 passed in 6.2 s on llvmpipe.

Result: no high-severity defect. 21 findings in Part A (8 medium, 13 low). The structural problems are in Part B: the API set is closed to third parties, there are two device interfaces with one implementer, and the GL-family protocols state no contracts.

## Landed on branch api-registry

P1 action 1 (registry), P2 action 8, and A1 to A9 and A14, in `f81ea290`, `4dabd289`, `3fc195dc`, `8a865496`, `2c5eca7a`, `af56d2c0`.

- A1, A2: `render.api.default_api()` is the one reader of `OPENGLCONTEXT_API`, read once through `renderoptions.env_once`; `set_env` forgets it.
- A3: `Context.chooseBackend` removed; `context.backend` is `render.api.for_api(definition.api)`.
- A4: `for_api` raises `DeviceUnavailable` with the registration's install text.
- A5, A6, A7: `windowsystem.choose(api=...)`, the API's window-system mapping applied after the definition and the environment are read, a hint when a window-system name is an API.
- A8: `DeviceUnavailable` from a backend reaches the caller of `detect()`; no context is a debug record. `WebGPUBackend.read_driver` still raises; a report built from device limits is open.
- A9: `Backend.drives_current_context`, the lifecycle calls and `drawing_pass`; the string tests in `Context`, `current_gl`, `renderpass`, `skinning` and `gpuskeleton` removed. `testing/glcontext.py::api_unavailable`, `tools/gl_surface.py::API_BACKENDS` and `BACKEND_IMPORTERS` still name the three APIs.
- A14: wgpu 0.33 names no device in a loss record and `GPUDevice._get_lost_async` is not implemented, so the record cannot be attributed from the log. With several devices open each suspects the loss and settles it with a call of its own.
- P2 action 8: `APIUnavailable`, `ContextDefinition.apiFallback`, one validating function for the field and the variable.

## Part A: low-level findings

Line numbers are at 0815c880.

### Selection and errors

A1. `render/backend.py:144` and `:317`. Medium. `current()` falls back to `default_api()` on every call from a thread with no activation. `default_api()` calls `renderoptions.env_choice`, which logs a warning on every call when `OPENGLCONTEXT_API` holds an invalid value.
- Scenario: `OPENGLCONTEXT_API=bogus`, a loader thread calls `current()` three times, three identical warnings are logged (run, output captured). A loader thread that makes 10,000 buffers logs 10,000 lines.
- Cost with no activation is 1.3 us a call against 0.04 us with one, so the value is also re-read from `os.environ` each time.
- Fix: read the variable once through `env_choice_once` and warn once.

A2. `contextdefinition.py:51` against `render/backend.py:144`. Medium. Two readers of `OPENGLCONTEXT_API` with different caching. The definition's default uses `env_choice_once`, so it is frozen at the first read. `default_api()` re-reads.
- Scenario (run): `CD().api` returns `gl`, then `os.environ['OPENGLCONTEXT_API']='gles'`, then `CD().api` returns `gl` and `default_api()` returns `gles`. A loader thread builds ES objects while the context draws GL.
- `testing/plugin.py:711` and `:743` work around it with `reset_env_cache()`. A program that sets the variable late has no such call.
- Fix: one reader, with `set_env` as the only writer that invalidates it.

A3. `context.py:538`. Medium. `Context.chooseBackend(definition)` is a public static override point, but the window system and the context are made from `definition.api`, not from the backend it returns.
- Scenario (run): a subclass returns `backends.for_api('gles')` and the definition says nothing. Result: `context.backend.api == 'gles'`, `contextDefinition.api == 'gl'`, `GL_VERSION == '4.5 (Core Profile) Mesa'`, `context.capabilities.api == 'gl'`. A desktop context is drawn with the GLES3 binding.
- Fix: delete the override point and derive the backend from the settled definition. Where a program needs its own backend object, it registers an API (action P1-1).

A4. `backends/__init__.py:59-72`, `renderapi/contexts.py:60-77`. Medium. A missing binding raises its raw import error through `for_api`. `explain_import_failure` handles only `WindowSystemImportFailed`.
- Scenario (run, `sys.modules['OpenGL.GLES3']=None`): `EGLContext(definition=CD(api='gles'))` raises `ModuleNotFoundError: import of OpenGL.GLES3 halted`. No install text, and not a `DeviceUnavailable` or `WindowSystemUnavailable`, so a program that tries ES and falls back to GL catches the wrong class. The same for `OpenGL.GL` and for `OpenGL.EGL`.
- Fix: `for_api` converts `ImportError` into `DeviceUnavailable` carrying the `_INSTALL` text.

A5. `windowsystem/__init__.py:102` (`choose`), `renderapi/contexts.py:129`. Low. `choose()` takes no API, so an API-blind pick can be refused afterwards.
- Scenario (run): `choose('', registered=['glfw','glut','egl'], probe=<glfw fails>)` returns `glut`. With `api='gles'`, `require_window_system` then raises, although `egl` makes ES contexts. `egl` is excluded from the empty-request order by `OFFSCREEN_SYSTEMS`.
- Fix: pass the API into `choose` and skip systems that do not list it in their `apis`.

A6. `renderapi/contexts.py:102-127` (`settle`). Low. `OPENGLCONTEXT_BACKEND=glfw` with `api='webgpu'` is ignored.
- Scenario (run): the context opens on `webgpu` (offscreen). `settle` replaces the empty `windowsystem` before `choose` reads the environment variable.
- Fix: let `settle` leave an empty field alone and map `glfw` to `webgpu-glfw` after `choose`.

A7. `windowsystem/__init__.py` error for `OPENGLCONTEXT_BACKEND=gles` (run). Low. The message is `No window system is registered as 'gles'; registered: ...` with no pointer to `OPENGLCONTEXT_API`.
- The reverse, `OPENGLCONTEXT_API=glfw`, draws with GL and logs one warning.
- Fix: when the name is a valid API, add "gles is a graphics API; set OPENGLCONTEXT_API or ContextDefinition.api".

### Capabilities and backends

A8. `render/capabilities.py:399-415`. Medium. `detect()` answers the desktop 3.3 baseline when `read_driver()` raises, whichever the reason.
- Under the WebGPU backend, `read_driver` raises `DeviceUnavailable` by design. Run: `with use(for_api('webgpu')): RenderCapabilities.detect()` returns `api='gl', version=(3, 3), detected=False` and logs a warning on every call.
- `Context.capabilities` (`context.py:550`) raises for the same question, so the two entry points disagree. 20 modules outside `render/` and `backends/` call `detect()`, among them `scenegraph/geometryarrays.py:102`, `scenegraph/skinning.py:75`, `scenegraph/gaussiansplats.py:280`.
- With no context current, the documented baseline is also logged as a warning on every call (run, 3 calls, 3 warnings).
- Fix: no context is a debug-level baseline. A `DeviceUnavailable` from the backend propagates. Better, `WebGPUBackend.read_driver` returns a report built from the device's limits.

A9. `render/backend.py:363-369` (`current_gl`), `context.py:1672, 1677, 1694, 1715`, `passes/renderpass.py:162`, `scenegraph/skinning.py:293`, `character/gpuskeleton.py:136`, `context.py:550, 826, 2090`. Medium. The API name is tested as a string in 10 places outside backends: `current_gl` lists `('gl','gles')`, four `cast('GLFamilyBackend', self.backend)` in `Context`, and seven `== 'webgpu'` branches.
- `Backend` has 3 members, so `Context` must cast to call `context_key`, `release_current_context`, `bind_context`, `forget_context`. `WebGPUBackend` works there by accident: `context_key()` is None and the AttributeError of the others is swallowed at `context.py:1673`.
- A fourth API cannot join without editing each of the 10 places.
- Fix: put the four lifecycle calls on `Backend` (no-ops for WebGPU), add `Backend.drawing_pass(context)`, add `Backend.drives_current_context`, and delete the string tests.

A10. `backends/webgpu/pipelines.py:29-41`, `renderapi/webgpu/device.py:932-934`. Low. `blend_of` raises `DeviceUnavailable` when the colour and alpha operations differ, and `depth_of` truncates a float bias with `int()`.
- Cause: `rhi.BlendState` has no `alpha_operation` and `rhi.DepthState.bias` is an `int`. WebGPU's blend component has an operation per channel.
- Scenario: a state with `BlendOperation.MAX` for alpha and `ADD` for colour is a valid WebGPU blend and is refused. `DepthState(bias=0.5)` becomes 0.
- Fix: add `alpha_operation` to `rhi.BlendState`. Part of the single device interface (P1-2).

A11. `backends/webgpu/draws.py:40`. Low. `PassDraws.draw_elements(format=...)` ignores `format`. The index format is the one given when the index buffer was bound.
- Scenario: a caller written for the GL verb passes `IndexFormat.UINT16` with a UINT32 buffer bound. GL draws what it asked for; WebGPU draws garbage indices.
- Fix: compare with the bound format and raise `ValueError`, or take the format only at `set_index_buffer`.

A12. `backends/common/driver.py:54`. Low (likely). `video_memory_kb` documents "total video memory" and returns the first value of `GL_TEXTURE_FREE_MEMORY_ATI`, which `ATI_meminfo` defines as the free memory of the pool. NVIDIA's `0x9048` is the total.
- Scenario: an AMD driver exposing the extension reports whatever was free at the first query as the device's memory, so a texture-budget rule keyed on it shrinks as other programs run.
- Fix: rename the limit or label the vendor value as free memory.

A13. `renderapi/webgpu/device.py:623-631`. Low. `_queue_period` catches `ImportError` and `AttributeError`. The native call `wgpuQueueGetTimestampPeriod` can raise a cffi `TypeError` for a changed signature, which now leaves `WebGPUDevice.__init__`. The earlier code caught `Exception` and fell back to 1.0 ns.
- Fix: catch `Exception`, log at warning, and turn timestamps off as the `None` branch does.

A14. `renderapi/webgpu/device.py:656-690` (`_LossWatch`). Medium. A logging handler on the `wgpu` logger matches message text (`'DEVICE LOST!'`, the prefix `'The WGPU device was lost ('`) and marks every open device lost.
- Scenario: two WebGPU contexts in one process (two windows, or a window and an offscreen capture). Device A is lost. Device B is told, raises `DeviceClosed` from `_alive()` on its next call, and keeps raising until its window system replaces it. An offscreen `WebGPUContext` used on its own has no replacement step.
- A wgpu-py wording change turns detection off with no signal.
- Fix: install the handler per device with the device label wgpu logs, or use wgpu's `device.lost` future where the pinned version has it, and test the message format against the pinned wgpu in CI.

A15. `plugins.py:190-191`. Low. `discover()` adds the group to `_DISCOVERED` before it reads the entry points. An exception from `_entryPoints` leaves the group unread for the life of the process.
- Fix: add the group after the loop.

### Dead and duplicated code

A16. `backends/webgpu/resources.py` (189 lines), `WebGPUBackend.resources` and `.draws` and `.create_device` (`backends/webgpu/__init__.py:30-47`), most of `backends/webgpu/targets.py` (333 lines). Low. No production module calls them. `WebGPUResources`, `WebGPUBuffer`, `WebGPUTexture`, `WebGPUSampler`, `WebGPUTarget`, `WebGPURenderPass`, `WebGPUReadback`, `DeviceTexture` are imported by 2 test files only. The windowsystem calls `WebGPUDevice.create` directly, so `create_device(prefer=...)` is used by one test (`test_webgpu_small_items.py:95`).
- The WebGPU "implementation of the render protocols" is therefore tested and not run. Production uses `pipelines`, `PassDraws` and `begin_pass`.
- Fix: delete, or route `windowsystem/webgpu.py` and the passes through them. Deleting is cheaper and matches the single-interface decision.

A17. `backends/gl/backend.py:30-140` and `backends/gles/backend.py`. Low. About 105 lines of `name = staticmethod(KIT.name)` repeat in both files. A new GL-family API (a second ES dialect, Vulkan-GL) copies them a third time.
- `gl/{uniforms,depthprobe,draws,targets,resources}.py` and the `gles` twins differ by the import line and 1 to 3 keyword arguments (checked with `diff`: 18 to 28 changed lines each, all binding names and docstring words).
- Fix: `common/family.py` with `class FamilyBackend` that builds the delegations from its kits in `__init__`, and each backend passing `(GL, options)`. Each `backend.py` falls to about 30 lines.

### Tests

A18. Tests. Medium. Three gaps:
- `webgpu-glfw` is the window system `oglc-view --api webgpu` selects by default (`apioption.definition_fields(..., windowed=True)`). `tests/unit/backends/webgpu/test_webgpu_window.py` runs it against `FakeGLFW` and `FakeSurface`. Its docstring says the route through a real window and wgpu's surface "has not been run on a display". 22 tests, 20 of them on fakes.
- The `params=['gl', 'gles']` fixture is written out 14 times in 12 test files, each with its own `backend` fixture. Adding an API means editing 12 files.
- `WebGPUDevice.create` is called 33 times in tests across 47 files with an ad-hoc `device` fixture in each (`test_rhi_webgpu.py:120`, `test_webgpu_draws.py:59`). `testing/plugin.py` has `gl_context` and `es_context` and no `webgpu_device`.

### Hot paths

No hot-path defect. Measured on llvmpipe with a stub backend: `render.draws.draw_arrays` costs 0.22 us against 0.05 us for the direct method, so the layers add 0.17 us a draw (1.7 ms for 10,000 draws). `render.immediate.depth_range` 0.16 us. `memo()` 0.09 us. `DrawKit.draw_arrays` resolves the topology with one dict get. The cost is within the headroom target.

### Documentation and plan items found on the way

A19. `plans/RENDERING-BACKENDS.md:213`. Low. The phase 2 row still lists `plugins.RenderAPI` as work of that phase. No such class exists (`grep -rn RenderAPI OpenGLContext` finds none). The Vocabulary section was corrected; this row was not.

A20. `tests/unit/backends/test_device_interface_duplicates.py:3-5`. Low. The docstring says `render.device` "is the one the GL-family backends and the engine's capability checks use". The GL-family backends use its enums and descriptions. No code implements its `Device`, `Frame`, `RenderPassEncoder`, `Surface`, `Buffer` or `Texture` protocols (`grep -rn "device.Device"` finds none).

A21. `CLAUDE.md` environment-variable section. Low. It describes `OPENGLCONTEXT_BACKEND` and has 0 mentions of `OPENGLCONTEXT_API` or `OPENGLCONTEXT_WEBGPU_ADAPTER`. `docs/environment.rst:87` has both.

### Looked at and fine

- `Activation` (enter, close, derive, process fallback): the derive-after-close race resolves because `close()` clears `live` before it takes the lock. Entering a closed activation does not revive it.
- `for_api`: double-checked lock, `RLock`, lazy import per API; a fresh interpreter importing `gles` loads no `OpenGL.GL`.
- `es_versions`: a request of `(3, 3)`, `(2, 1)`, `(9, 9)` and `(0, 0)` gives the expected ceilings; `(9, 9)` ran as ES 3.2.
- Adapter errors: `no WebGPU adapter matches 'bogus'` lists the three adapters on this machine.
- `ShaderDialect`: line numbers stay the author's through `#line`; extension refusals name the feature.
- `DrawKit` and `ResourceKit` memoise per context through `render.backend.memo`, not per module.
- `webgpuscene._children` keys on `(id(parent), id(node))` and checks identity against the held objects.

## Part B: architecture

### Selection traces (used for question 4)

| Way to choose | Run | Result |
|---|---|---|
| `ContextDefinition(api='gles')`, `EGLContext` | yes | ES 3.2 context, window system `egl` |
| `EGLContext(api='gles')` keyword | yes | same |
| `OPENGLCONTEXT_API=gles` | yes | same |
| `oglc-view m.gltf --api gles` / `--api webgpu` | yes | `CAPTURE_STATS ... api=gles` / `api=webgpu` |
| `oglc-view --api vulkan` | yes | argparse error listing `gl, gles, webgpu` |
| subclass overrides `chooseBackend` | yes | desktop 4.5 context with the GLES backend (A3) |
| `ContextDefinition(api='vulkan')` | yes | `ValueError: api 'vulkan' is not one of gl, gles, webgpu` |
| `api='GLES'` | yes | same `ValueError` (case sensitive) |
| `OPENGLCONTEXT_API=vulkan` | yes | warning logged, GL used |
| `OPENGLCONTEXT_API=GLES` | yes | accepted (lower-cased) |
| `api='gles'`, `windowsystem='glut'` | yes | `WindowSystemUnavailable`, lists `egl, glfw` |
| `api='gles'`, `profile='compatibility'` | yes | `ValueError` naming both fields |
| `api='gl'`, `windowsystem='webgpu'` | yes | `WindowSystemUnavailable` |
| `api='webgpu'`, `webgpuAdapter='hardware:metal'` | yes | `DeviceUnavailable` listing adapters |
| `api='webgpu'`, wgpu not importable | yes | `DeviceUnavailable` with the `pip install` text |
| `api='gles'`, `OpenGL.GLES3` or `OpenGL.EGL` not importable | yes | raw `ModuleNotFoundError` (A4) |
| `OPENGLCONTEXT_BACKEND=gles` | yes | `WindowSystemUnavailable`, no hint (A7) |
| test fixtures | read | `gl_context`, `es_context`, `hidden_window(api=...)`; no WebGPU fixture (A18) |

### 1. Could the code be simplified or organised better? Verdict: yes

Evidence:

- Two device interfaces. `render/device.py` (1363 lines) and `renderapi/rhi.py` (643 lines) define 23 classes under the same names: `BindGroup, BindingLayout, BlendState, Buffer, BufferBinding, BufferUsage, ComputePassEncoder, DepthState, Device, Frame, Pipeline, PipelineDescription, Readback, RenderPassEncoder, Sampler, SamplerBinding, Surface, SurfaceCapabilities, Texture, TextureBinding, TextureUsage, VertexAttribute, VertexLayout`.
- They are different shapes, not copies. `render.device.Device.create_texture(description)` takes a `TextureDescription`; `rhi.Device.create_texture(width, height, format: str, usage, layers, ...)` takes strings. `render.device.Device.capabilities` is a `RenderCapabilities`; `rhi.Device` has no `capabilities`, and carries `lost`, `storage_stage_limit`, `texture_stage_limit` and `depth_texel_reads` that the other lacks.
- `render.device.Device` has no implementer. The 270 lines of protocols (lines 1092 to 1363) are used by nothing. The enums and descriptions are used widely (`PrimitiveTopology` imported in 41 places).
- 15 modules import both `render.device` and `rhi` (`passes/webgpupass.py`, `webgpuscene.py`, `backends/webgpu/*`...). `backends/webgpu/pipelines.py` exists to convert one `BlendState` and `DepthState` into the other, and loses information doing it (A10).
- Four top-level names start with `render`: `render/`, `renderapi/`, `renderoptions.py`, `passes/renderpass.py`. `renderapi/__init__.py` says "Everything that names one graphics API", and holds the WebGPU device, the WebGPU interface and the selection rules; the GL names live in `backends/`.
- `backends/` means graphics API; `backends/windowing/` holds the PyOpenGL windowing libraries (EGL, GLX, WGL, CGL, GLUT, Tk); `docs/backends.rst` and `OPENGLCONTEXT_BACKEND` mean window system; `Context.chooseBackend` means the graphics API. Three meanings of one word.
- WebGPU is spread over 6 places: `backends/webgpu` (5 files, 760 lines), `renderapi/webgpu` (device 1125 lines, surface 85), `passes/webgpu*.py` (25 files, 11,483 lines in a directory of 98), `windowsystem/webgpu*.py` (3 files), `shaders/*.wgsl` (19 files, 5,082 lines), `character/webgpuskeleton.py`. That spread needs two exceptions to the layering rule: `renderapi/webgpu/device.py` in `pyproject.toml:589` and the `BACKEND_IMPORTERS` list of 17 modules in `tools/gl_surface.py`.
- Module sizes. `passes/webgpupass.py` is 4,651 lines with one class of 3,925 lines and 166 methods. `_reset_device_state` is 206 lines and assigns 134 attributes. `draw_frame` is 155 lines and `_prepare_part` 130. `shaders/pbr_lit.wgsl` is 2,666 lines with 202 functions and structs and 10 section headers. `render/device.py` holds enums (to line 520), uniform layout (to 725), descriptions (to 1090) and protocols (to 1363).
- Duplication between `gl` and `gles` is small and mechanical (A17). The shared logic is already in `backends/common`: kits take the binding as a parameter. The one shape mismatch is that `common/state.py` holds `GLStateCache`, a GL-family class, in a package whose docstring says "pure Python", and `common` is the name of the GL-family kit package, not of something WebGPU shares.
- The GL-family `Backend` protocols are 4 protocols and 61 methods (`ResourceBackend` 33, `ProgramBackend` 11, `TargetBackend` 10, `DrawBackend` 7) plus `GLFamilyBackend` 30. WebGPU implements none of them.

Proposed layout:

```text
OpenGLContext/
  render/                     API-free, as now
    api.py                    NEW: the API registry (names, for_api, availability, install hint, window systems)
    types.py                  enums, frozen descriptions, UniformBlockLayout (device.py lines 1-1090)
    backend.py                Backend base with the lifecycle calls (A9)
    ...                       capabilities, state, uniforms, blocks, shading, immediate, compat, depthprobe
  backends/
    __init__.py               re-exports for_api from render.api
    glfamily/                 renamed from common/; adds family.py (FamilyBackend base, A17)
    gl/  gles/                binding, dialect, extensions, immediate; gl/compat
    webgpu/
      backend.py device.py surface.py rhi.py pipelines.py draws.py targets.py
      passes/                 the 25 passes/webgpu*.py files
      shaders/                the .wgsl files, split by include
      window.py present.py    windowsystem/webgpu*.py stay registered as window systems
  renderapi/                  removed; contexts.py moves to render/api.py
  windowsystem/               unchanged; WindowSystem gains `apis`
  windowsystem/libs/          from backends/windowing, so "backends" means one thing
```

Order, each step green on its own:

1. `render/api.py` registry and `WindowSystem.apis` (P1-1). Moves nothing. Removes `ES_WINDOW_SYSTEMS`, `WEBGPU_WINDOW_SYSTEMS`, `_make`, `_INSTALL`, `APIS`.
2. `Backend` lifecycle calls and `drawing_pass`; delete the 10 string tests (A9).
3. `FamilyBackend` (A17). About 210 lines out.
4. One device interface (P1-2): delete the unimplemented protocols from `render/device.py` (270 lines) or make `rhi` implement them; migrate `rhi.BlendState`, `DepthState`, `VertexLayout`, `PipelineDescription` onto the `render` descriptions one class per commit, with `test_device_interface_duplicates.py` ratcheting `DUPLICATED` down from 23. The enum values are already WebGPU's strings, so `.value` conversions disappear.
5. Move `renderapi/webgpu`, `renderapi/rhi.py` and `passes/webgpu*.py` into `backends/webgpu/`. The two OGC171 exceptions and `BACKEND_IMPORTERS` are deleted because the boundary rule then holds without them. Wheel and PyInstaller manifests need the WGSL move checked (`test_wheel_contents.py`).
6. `WebGPUPass`: one `DeviceState` dataclass for the 134 attributes (reset is one assignment), then collaborators for shadows, crowds, mirrors, text and picks. Split `pbr_lit.wgsl` into 8 to 10 files joined by the include step the GLSL side already uses (`passes/shadersource.resolve_includes`).
7. `backends/windowing` to `windowsystem/libs`, and the `render/device.py` split into `types.py`.

Do not reorder 1 to 3 after 4: the registry and base class change the fewest lines and make steps 4 and 5 smaller.

### 2. Is it thoroughly documented? Verdict: partly

Present:

- Module docstrings: 115 of 115 files in the scanned packages.
- Public top-level functions and classes with a docstring: 667 of 744.
- User pages: `docs/rendering-apis.rst` (326 lines: install, selection, support matrix, speed), `docs/renderapi.rst` (2439 lines, 60 sections: capabilities, blocks, state, targets, per-feature WebGPU notes), `docs/backends.rst` (731 lines: window systems and how to add one).
- Design record with decisions and measurements: `plans/RENDERING-BACKENDS.md` (2367 lines).

Gaps:

- Protocol methods with no docstring: `ResourceBackend` 33 of 33, `ProgramBackend` 11 of 11, `TargetBackend` 10 of 10, `DrawBackend` 7 of 7, `GLFamilyBackend` 19 of 30, `TextureObject` 16 of 17, `VertexArrayObject` 7 of 8, `StateCache` 10 of 30, `Compat` 28 of 78, `BufferObject` 3 of 7, `SamplerObject` 2 of 2. The contracts sit in the docstrings of the module-level wrappers (`render.draws.draw_arrays`), which a backend author does not implement. 80 methods in the five backend protocols alone.
- 77 public functions in `backends/gl/compat/*.py` have no docstring (`state.py` 21, `lists.py` 20, `lighting.py` 14, `matrices.py` 10, `immediate.py` 6, `texturing.py` 6).
- `docs/renderapi.rst:189-232` describes the `render` and `backends` packages as one 30-line paragraph and one list sentence. There is no per-module table.
- No page says how to add an API (question 7).
- `docs/structure.rst` has two diagrams. The package diagram lists 24 packages and omits `render`, `backends`, `renderapi` and `windowsystem`.
- `Context.chooseBackend` appears only in its docstring.
- `CLAUDE.md` lacks `OPENGLCONTEXT_API` and `OPENGLCONTEXT_WEBGPU_ADAPTER` (A21).
- The three docs repeat the window-system matrix and the adapter selector; they have drifted before (earlier reviews, items 3 and 8).
- `renderapi.rst` is one 2439-line page. The WebGPU per-feature notes (lines 996 to 2439, 59% of it) have no index of which pass file each section describes.

### 3. Does the documentation use diagrams and show how the API plugins work? Verdict: no

`grep` for `mermaid`, `figure`, `image`, `digraph`, box-drawing characters and `+---` finds 0 hits in `rendering-apis.rst`, `renderapi.rst` and `backends.rst` (3,496 lines, 12 code blocks, all code or shell). The docs build already has `sphinxcontrib.mermaid` (`docs/conf.py:42`) and `structure.rst` uses it, so adding diagrams costs no tooling.

Diagrams needed, with source in Appendix B:

1. Layers: application, scenegraph and passes, `render` protocols, backends, driver; which package imports which API.
2. Selection flow: field, environment, default, `settle`, window system choice, `require_window_system`, `for_api`, activation.
3. Per-frame flow for the GL family and for WebGPU side by side.
4. Activation and resource lifetime: create, enter on each thread, loader fallback, `derive()` for the upload thread, release while current, close.
5. Protocol map: `Backend`, `GLFamilyBackend` as four protocols, the two device interfaces, who implements what.

### 4. Is it easy and simple for code that needs a specific backend to specify it? Verdict: partly

Findings from the trace table:

- One main way exists and works: `ContextDefinition.api`, with `OPENGLCONTEXT_API` and `--api` as the same choice at other levels. Precedence (field, then environment, then `gl`) is consistent and documented in `docs/rendering-apis.rst` "Selecting".
- Entry points: 7 (field, keyword, class `contextDefinition`, `OPENGLCONTEXT_API`, `--api` on 5 of 40 commands, `chooseBackend` override, test fixtures). 6 agree. `chooseBackend` does not (A3). `--api` is on `oglc-view`, `oglc-x3d`, `oglc-terrain`, `oglc-mirrors`, `oglc-lod`; 35 other commands accept the environment variable and reject the flag.
- Pinning by subclass has no counterpart to `windowSystemName`. A class pins an API by assigning `contextDefinition = ContextDefinition(api=...)`, which works and is not documented as the way.
- Every selector requires: an unavailable API raises and nothing falls back. A program that prefers ES and accepts GL writes its own try and except. It has to catch `DeviceUnavailable` (WebGPU, `RuntimeError`), `WindowSystemUnavailable` (also `RuntimeError`), `ValueError` (compatibility profile) and, until A4 is fixed, `ImportError`. There is no common base class, so no one `except` clause catches "this API cannot run here".
- The API spelling is case sensitive in the field and case insensitive in the environment variable. An invalid environment value is a logged warning and a GL context; an invalid field value is a `ValueError`. For a program that must have ES, a typo in the variable gives GL silently apart from one log line.
- `OPENGLCONTEXT_BACKEND` (window system) and `OPENGLCONTEXT_API` have confusable names (A7). `OPENGLCONTEXT_BACKEND=glfw` with `api='webgpu'` is ignored (A6).
- Error text is good where it exists: unavailable adapters are listed, ES window systems are listed, the wgpu install command is given.

Changes:

- A `require` and a `prefer` form: `ContextDefinition(api='gles', apiFallback=('gl',))`, an empty tuple by default. `prefer` is a list; `require` is a list of one.
- A shared base class `APIUnavailable(RuntimeError)` for `DeviceUnavailable` and `WindowSystemUnavailable`.
- Environment values validated by the same function as the field, with a warning that names `OPENGLCONTEXT_API` once.
- `add_api_argument` on the commands that build a viewer (`oglc-gltf-demo`, `oglc-zones`, `oglc-cover`, `oglc-x3d-*`) through the shared `viewer.options`.
- Document the class form.

### 5. Is there a common structure among the backends? Verdict: partly

Modules each backend provides against the protocol the module implements (`yes` provides, `-` absent, `test` provided and called only from tests):

| Protocol (`render/`) | `gl/` | `gles/` | `webgpu/` | `common/` |
|---|---|---|---|---|
| `backend.Backend` | `backend.py` | `backend.py` | `__init__.py` | `driver.py` (report reading) |
| `capabilities.DriverReport` (`read_driver`) | yes | yes | raises `DeviceUnavailable` | `driver.py` |
| `resources` | `resources.py` | `resources.py` | `resources.py` (test) | `resources.py` |
| `programs` | `programs.py`, `shaders.py` | `programs.py`, `shaders.py` | `pipelines.py` (a different shape) | `programs.py` |
| `draws` | `draws.py` | `draws.py` | `draws.py` | `draws.py` |
| `targets` | `targets.py` | `targets.py` | `targets.py` (`begin_pass` only in production) | `targets.py` |
| `state` | `make_state_cache` | `make_state_cache` | - | `state.py` (`GLStateCache`) |
| `uniforms` | `uniforms.py` | `uniforms.py` | - (blocks go through `rhi` buffers) | `uniforms.py` |
| `immediate` | `immediate.py` | `immediate.py` | - | `immediate.py` |
| `shading` (dialect) | `dialect.py` (identity) | `dialect.py` (rewrite) | - (WGSL files) | `shadertext.py` |
| `depthprobe` | `depthprobe.py` | `depthprobe.py` | - | `depthprobe.py` |
| `compat` | `compat/` (6 modules) | property raises `DeviceUnavailable` | attribute absent | - |
| extensions and state report | `extensions.py`, `statereport.py` | `extensions.py` | - | - |
| device (`render.device.Device`) | - | - | - (implements `rhi.Device`) | - |

Mismatches:

- `gl` and `gles` have the same 11 modules plus 2 for desktop (`statereport`, `compat/`). They are a family.
- `webgpu` provides 5 of the 11 and 2 of those only in tests. It shares the vocabulary (enums, descriptions) and none of the verbs.
- Unavailable features have three spellings: `gles.compat` raises `DeviceUnavailable`, `WebGPUBackend.compat` is absent (AttributeError), `WebGPUBackend.read_driver` raises. `current_gl()` guards the WebGPU case with a name test.
- `render.device.Device` has no provider; `rhi.Device` has one and is not in `render/`.
- `Backend` (3 members) and `GLFamilyBackend` (4 protocols and about 30 methods) are the only declared forms of a backend. `WebGPUBackend` has 3 extra public methods (`resources`, `draws`, `create_device`) in no protocol.
- Capability reporting: `_RULES` in `render/capabilities.py` holds columns for `gl` and `gles` only (`_RULES[feature].get(api, _NOWHERE)`), `parse_version` derives the API from a GL version string, and `RenderCapabilities.api` documents `'gl'` or `'gles'`. WebGPU reports capabilities as bare attributes on the device.

A common structure that holds all three: `Backend` base (name, availability, lifecycle, `drawing_pass`), then a `FamilyBackend` for call-driven APIs and a `DeviceBackend` for device-driven ones, with `RenderCapabilities` built by each.

### 6. Is it clear what each component in a backend has to do? Verdict: partly

Protocol methods with a contract docstring (inputs, units, errors, threading, caller guarantees):

| Protocol | Documented / methods | Contract text |
|---|---|---|
| `render.device.Device` and its 12 resource protocols | 100% | yes, with errors; no implementer |
| `renderapi.rhi.*` (9 abstract classes) | 100% | yes |
| `render.backend.Backend` | 2 of 2 | yes |
| `GLFamilyBackend` | 11 of 30 | partial; none for the 19 calls that differ by API |
| `ResourceBackend` | 0 of 33 | none |
| `ProgramBackend` | 0 of 11 | none |
| `TargetBackend` | 0 of 10 | none |
| `DrawBackend` | 0 of 7 | none |
| `StateCache` | 20 of 30 | partial |
| `TextureObject`, `VertexArrayObject`, `BufferObject`, `SamplerObject` | 1 of 17, 1 of 8, 4 of 7, 0 of 2 | mostly none |
| `Compat` | 50 of 78 | partial |

What is missing from the ones that exist: no statement of threading (which thread may call), of the caller's guarantees (context current, program bound), or of behaviour on a destroyed context. The `memo`, `Activation` and `context_key` rules are in the `render/backend.py` module docstring, which is the only place that describes them.

Conformance tests: none a new backend can run.

- GL-family cases (`test_render_resources.py`, `test_render_programs.py`, `test_render_draws.py`, `test_render_state.py`, `test_render_targets.py`, `test_render_queries.py`, `test_uniform_buffers.py`, `test_depthprobe.py`) parametrise over a literal `['gl', 'gles']` and call `hidden_window(api=...)`. They are written against `render_backend.current_gl()` and `backend.resource_kit.api`, so WebGPU cannot join them.
- WebGPU has its own suites against `rhi` (`test_rhi_webgpu.py` 112 tests, `test_webgpu_targets.py`, `test_webgpu_draws.py`) and image parity against GL (`test_webgpu_parity.py`).
- Protocols with no conformance test of either kind: `StateCache` on WebGPU (not implemented), `DepthProbe` on WebGPU, `Compat` on `gles` (raise path only), `render.device.Device` (no implementer), `Surface` on a real window (A18).

Needed: `OpenGLContext.testing.conformance` with one parametrised class per protocol, a registry-driven `api` fixture, and a `requires` marker per capability so a backend states which cases it skips with a reason.

### 7. Is there documentation on how to add a new backend? Verdict: no

Searched `docs/*.rst`, `plans/RENDERING-BACKENDS.md`, `CLAUDE.md`, module docstrings for "new backend", "add a backend", "adding a", "another backend", "fourth": 0 hits. The Vulkan item is a status line in the plan header ("a native Vulkan backend, phase 9").

What exists for a neighbour: `docs/backends.rst` has an "Adding a window system" section (the method table, `plugins.WindowSystem(...)` and the `openglcontext.windowsystems` entry point, lines 520 to 600). The render API has no such section.

The draft guide is Appendix A. It states both what is true today (edit 10 places) and what is true once action P1-1 lands (one entry point).

### 8. Plugin registration and discovery. Verdict: no (third-party backends are not possible without editing the engine)

How `for_api` works: `backends/__init__.py:59-72` `_make(api)` is an `if` chain on three literal names that imports the package and instantiates the class. `_BACKENDS` caches the instance under a lock.

What a third party would have to edit for a fourth API `vulkan` (each verified in code):

1. `renderoptions.CHOICES['api']` (`renderoptions.py:211`) and `LABELS['api']` (`:227`).
2. `renderapi/contexts.py`: `APIS` (`:38`), `_INSTALL`, `settle`, `ES_WINDOW_SYSTEMS` and `WEBGPU_WINDOW_SYSTEMS` (`:48-53`), `require_window_system` (`:129`).
3. `backends/__init__.py:_make` and its error text.
4. `render/backend.py:366` (`current_gl` name list).
5. `context.py:550, 826, 2090`, and the four casts at `1672-1715`.
6. `passes/renderpass.py:162` (which pass draws the context).
7. `scenegraph/skinning.py:293`, `character/gpuskeleton.py:136`.
8. `testing/glcontext.py:983` (`api_unavailable`).
9. `apioption.py` (`definition_fields` special-cases `webgpu`), `viewer/options.py`.
10. `render/capabilities.py` (`_RULES` columns, `parse_version`).

And `tools/gl_surface.py` (`API_BACKENDS`, `BACKEND_IMPORTERS`), `pyproject.toml` OGC171 and the CI matrix.

The pattern to follow already exists. `plugins.discover(registry, group)` (`plugins.py:182`) reads entry points without importing, and `WindowSystem`, `MovementMode` and `ViewGestures` use it. `openglcontext-qt` registers its window system this way through `openglcontext.windowsystems`.

Change, sketched in Appendix C: a `plugins.RenderAPI` kind, the entry-point group `openglcontext.renderapis`, and a `Backend` that answers its own availability, install hint, window systems and drawing pass. `WindowSystem.apis` replaces the two hard-coded sets, so a third-party window system can declare that it makes ES contexts (the plan's table says `qt` and `pygame` can; the code says only `egl` and `glfw`).

## Prioritised actions

P1:

1. Render API registry (effort 2 to 3 days). `plugins.RenderAPI`, group `openglcontext.renderapis`, `render/api.py`, `Backend` lifecycle calls, `drawing_pass`, `drives_current_context`, `WindowSystem.apis`; delete the 10 string tests and the four hard-coded sets. Fixes A3, A4, A5, A9 and question 8.
2. One device interface (3 to 5 days). Migrate `rhi` onto the `render` descriptions class by class; delete the unimplemented protocols; delete or wire `backends/webgpu/resources.py` and `targets.py`. Fixes A10, A16, A20 and the 23 duplicate names.
3. Contracts and conformance (2 to 3 days). Docstrings on the 80 GL-family protocol methods stating threading, caller guarantees and errors; `OpenGLContext.testing.conformance` with a registry-driven fixture; one shared `webgpu_device` fixture. Fixes A18 (two of three gaps).
4. Diagrams and the "Adding a graphics API" page (1 day with Appendices A and B as the base). Add the 4 `render`/`backends` boxes to the `structure.rst` package diagram.
5. Capability and logging defects (1 day): A1, A2, A8, A14.

P2:

6. `FamilyBackend` base for `gl` and `gles` (1 day, A17).
7. Run `webgpu-glfw` against a real window in CI or a manual gate, and assert the present path (1 day, A18).
8. `APIUnavailable` base class, `apiFallback`, validated environment value (1 day, question 4).
9. A5, A6, A7, A11, A13, A15 (half a day together).

P3:

10. Move `renderapi/webgpu`, `rhi.py` and `passes/webgpu*.py` into `backends/webgpu/` (2 days), then delete both OGC171 exceptions and `BACKEND_IMPORTERS`.
11. `DeviceState` dataclass for `WebGPUPass`, then collaborators (3 to 5 days). Split `pbr_lit.wgsl` by include (1 day).
12. Rename `backends/windowing` to `windowsystem/libs` and `backends/common` to `backends/glfamily` (half a day).
13. A12, A19, A21 (30 minutes).

## What is good

- API isolation holds. `tools/gl_surface.py` finds 2 modules and 1 call outside `backends/`, and `test_backend_boundary.py` fails when that grows. An ES process loads no desktop binding.
- `backends/common` kits take the binding as a parameter, so GL and ES share one implementation of state, resources, targets, draws and programs.
- `Activation` gives each context an owned, closable claim with process fallback for loader threads and `derive()` for the upload thread. The per-context memo table replaces module-level caches.
- `RenderCapabilities` is plain data built from strings, so tests construct any device without GL.
- Error text for selection is specific: the compatibility-profile conflict names both fields, the ES window-system refusal lists the systems that work, the adapter error lists the adapters present.
- `ShaderDialect` keeps the author's line numbers and refuses a feature the device lacks with a sentence about the feature.
- `plugins.discover` and the window-system registration are the right model; the render API should copy it unchanged.
- `render.device`'s description classes validate themselves when made; std140 offsets were checked by hand in the earlier review.
- The test suite runs real contexts on llvmpipe for GL and ES, and WebGPU image parity against GL; `oglc-check` is clean on the 115 files.
- Documentation exists at three levels (selection, reference, plan) with measured numbers, and 115 of 115 modules carry a docstring.

## Appendix A: draft of "Adding a graphics API" (docs page)

The text below is for `docs/adding-a-graphics-API.rst` or a section of `docs/renderapi.rst`. Steps 6 and 7 describe the state after action P1-1; the "today" list under them is what is true now.

```rst
.. _adding-a-graphics-api:

Adding a graphics API
=====================

A graphics API is a package under ``OpenGLContext/backends/`` that makes one
object, a ``Backend``, and registers it under a name. ``api='<name>'`` in a
context definition, ``OPENGLCONTEXT_API=<name>`` and ``--api <name>`` then
select it. The scenegraph is shared; the render passes either call the
``render`` protocols (a call-driven API) or are written for the API.

Choose a family
---------------

Call-driven
   The API draws through calls on a current context, as OpenGL and OpenGL ES
   do. The backend implements ``GLFamilyBackend``: the resource, program,
   draw and target protocols of ``OpenGLContext.render``. The existing render
   passes then draw with it unchanged. Build it from the kits of
   ``backends/common``, which take the API's binding module as a parameter.

Device-driven
   The API makes buffers, textures and pipelines on a device and records a
   frame, as WebGPU, Vulkan, Metal and Direct3D 12 do. The backend makes a
   device (``rhi.Device`` today) and ships its own render pass, as
   ``passes/webgpupass.py`` does for WebGPU.

Steps
-----

1. Create ``OpenGLContext/backends/<name>/__init__.py`` exporting
   ``<Name>Backend``. Import the API's binding in this package and nowhere
   else: the OGC171 rule in ``pyproject.toml`` refuses the import elsewhere
   in ``OpenGLContext/``.

2. Implement ``Backend``:

   * ``api``: the name, lower case.
   * ``context_key()``: a hashable name for the API context current on the
     calling thread, or ``None``.
   * ``read_driver()``: a ``DriverReport`` (version string, extensions,
     shading-language string, numeric limits, vendor, renderer). Raise
     ``DeviceUnavailable`` where the API has no such report.
   * ``bind_context``, ``release_current_context``, ``forget_context``: what
     the context lifecycle calls. A device-driven API makes them no-ops.
   * ``availability()``: ``None`` where the API can run here, else the reason
     as one sentence.
   * ``install_hint``: the install command shown when ``availability()``
     returns a reason.

3. Report capabilities. A call-driven API fills ``DriverReport`` and the
   rules in ``render/capabilities.py`` name which extensions provide each
   feature. A device-driven API builds a ``RenderCapabilities`` from the
   device's limits. A feature the API lacks is absent from ``features``; a
   pass checks ``capabilities.has(name)`` and never a version number.

4. Take the shader text. A call-driven API translates the engine's GLSL 330
   (``translate_shader``); see ``backends/gles/dialect.py``. A device-driven
   API ships its shaders in its own language and joins them with the
   include step of ``passes/shadersource.py``.

5. Write the window system. A ``WindowSystem`` subclass makes the surface or
   context, sets ``apis = frozenset({'<name>'})`` and is registered as
   ``windowsystem`` (see :ref:`adding-a-window-system`).

6. Register the API. In the distribution that ships it:

   .. code-block:: toml

      [project.entry-points."openglcontext.renderapis"]
      vulkan = "oglc_vulkan:VulkanBackend"

   Nothing is imported until a context asks for the name.

7. Drawing. A call-driven API needs nothing more. A device-driven API
   implements ``Backend.drawing_pass(context)`` and returns the callable
   that draws a frame.

Today, before the registry exists, steps 6 and 7 are edits to these places:
``renderoptions.CHOICES['api']`` and ``LABELS['api']``;
``renderapi/contexts.py`` (``APIS``, ``_INSTALL``, ``settle``, the window
system sets, ``require_window_system``); ``backends/__init__.py::_make``;
``render/backend.py::current_gl``; ``context.py`` (the ``webgpu`` branches and
the four casts); ``passes/renderpass.py``; ``scenegraph/skinning.py``;
``character/gpuskeleton.py``; ``testing/glcontext.py::api_unavailable``;
``apioption.py``; ``render/capabilities.py``.

Tests
-----

* ``OpenGLContext.testing.conformance`` (planned): one class per protocol,
  each case runs on every registered API that provides the protocol. Run
  ``pytest --api <name>`` to add the API to the matrix.
* A parity scene (``tests/unit/webgpu_scenes.py`` is the model) drawn on the
  new API and on ``gl``, with a stated per-scene tolerance.
* ``tests/unit/backends/test_backend_boundary.py`` holds the rule that nothing outside
  ``backends/<name>/`` imports the binding.
* ``tools/gl_surface.py`` reports the API calls left outside the package.
* ``oglc-check`` with OGC171 on, and ``tools/preflight.py openglcontext``.

Checklist
---------

.. list-table::
   :header-rows: 1

   * - Item
     - Where
   * - Backend object and availability
     - ``backends/<name>/__init__.py``
   * - Driver report or device limits
     - ``read_driver`` or the device
   * - Feature rules
     - ``render/capabilities.py``
   * - Shader text
     - ``translate_shader`` or the API's shader directory
   * - Window system with ``apis``
     - ``windowsystem/`` or the distribution
   * - Entry point
     - the distribution's ``pyproject.toml``
   * - Install hint
     - ``install_hint``
   * - Conformance and parity tests
     - ``tests/``
   * - Docs: support matrix and feature table
     - ``docs/rendering-apis.rst``, ``docs/renderapi.rst``
```

## Appendix B: diagram sources (mermaid, for `docs/renderapi.rst` and `docs/structure.rst`)

Diagram 1, layers.

```mermaid
flowchart TB
    app["Application, demos, games"]
    sg["Scenegraph and render passes<br/>scenegraph/, passes/"]
    render["render/<br/>protocols, enums, RenderCapabilities,<br/>Backend, Activation, shading, immediate"]
    subgraph backends["backends/"]
        common["common/<br/>kits shared by the GL family"]
        gl["gl/<br/>imports OpenGL.GL"]
        gles["gles/<br/>imports OpenGL.GLES3"]
        wgpu["webgpu/<br/>imports wgpu"]
    end
    ws["windowsystem/<br/>glfw, egl, wgl, pygame, tk, wx, qt, webgpu, webgpu-glfw"]
    driver["Driver<br/>OpenGL, OpenGL ES, Vulkan, Metal, Direct3D 12"]
    app --> sg
    sg --> render
    render -. "current() / for_api()" .-> backends
    gl --> common
    gles --> common
    gl --> driver
    gles --> driver
    wgpu --> driver
    ws --> driver
    app --> ws
```

Diagram 2, selection flow.

```mermaid
flowchart TD
    start["Context(definition)"] --> field{"definition.api set?"}
    field -->|yes| api["api"]
    field -->|no| env{"OPENGLCONTEXT_API valid?"}
    env -->|yes| api
    env -->|no| gl["api = gl"]
    gl --> api
    api --> settle["settle(): api in registry?<br/>profile core for gles and webgpu"]
    settle -->|"invalid"| verr["ValueError"]
    settle --> wsname{"definition.windowsystem set?"}
    wsname -->|yes| ws["window system name"]
    wsname -->|no| envws{"OPENGLCONTEXT_BACKEND,<br/>then defaultcontext.txt,<br/>then first that imports"}
    envws --> ws
    ws --> req{"window system lists api<br/>in its apis?"}
    req -->|no| wsun["WindowSystemUnavailable<br/>names both"]
    req -->|yes| backend["for_api(api): import backend package"]
    backend -->|"ImportError"| dun["DeviceUnavailable<br/>with install hint"]
    backend --> open["WindowSystem.open():<br/>make GL context or device"]
    open --> act["Activation.enter()"]
```

Diagram 3, per-frame flow.

```mermaid
sequenceDiagram
    participant L as Main loop
    participant C as Context
    participant P as Render pass
    participant B as Backend
    participant D as Driver
    L->>C: OnDraw
    C->>C: drawingPass() via backend
    alt call-driven (gl, gles)
        C->>P: FlatPass(context), cached under the GL context key
        P->>B: render.draws.* and render.state.* via current_gl()
        B->>D: glDrawElements and friends on the current context
        L->>C: SwapBuffers (window system)
    else device-driven (webgpu)
        C->>P: WebGPUPass(context), held on the context
        P->>B: device.begin_frame(), passes, device.submit(frame)
        B->>D: queue.submit
        L->>C: present or readFrame (window system)
    end
```

Diagram 4, activation and resource lifetime.

```mermaid
sequenceDiagram
    participant Ctx as Context
    participant Act as Activation
    participant T as Main thread
    participant U as Loader thread
    participant Up as Upload thread
    Ctx->>Act: Activation(backend)
    Ctx->>Act: enter() (records as newest in the process)
    T->>Act: enter() on each setCurrent
    U->>Act: current() has no activation of its own,<br/>takes the newest open one
    Ctx->>Act: derive() for the upload thread
    Up->>Act: derived.enter() (own state cache)
    Ctx->>Ctx: releaseContextResources(handle)<br/>caches delete names while the context is current
    Ctx->>Ctx: windowsystem.release()
    Ctx->>Act: close() from any thread
    Act-->>T: current() no longer answers this backend
    Act-->>Up: derived activation closes with it
```

Diagram 5, protocol map.

```mermaid
classDiagram
    class Backend {
        api
        context_key()
        read_driver()
    }
    class GLFamilyBackend {
        ResourceBackend 33
        ProgramBackend 11
        TargetBackend 10
        DrawBackend 7
        immediate calls 19
    }
    class GLBackend
    class GLESBackend
    class WebGPUBackend {
        resources()
        draws()
        create_device()
    }
    class RenderDevice["render.device.Device (no implementer)"]
    class RhiDevice["renderapi.rhi.Device"]
    class WebGPUDevice
    Backend <|-- GLFamilyBackend
    GLFamilyBackend <|.. GLBackend
    GLFamilyBackend <|.. GLESBackend
    Backend <|.. WebGPUBackend
    RhiDevice <|-- WebGPUDevice
    WebGPUBackend ..> WebGPUDevice : makes
```

## Appendix C: registration sketch and conformance outline

Registration:

```python
# plugins.py
class RenderAPI(Plugin):
    """A graphics API, registered under its name by the dotted path of its Backend class."""
    registry: ClassVar[list[Plugin]] = []
    type_key = 'renderapi'

# render/api.py
ENTRY_POINT_GROUP = 'openglcontext.renderapis'

def names() -> tuple[str, ...]:
    plugins.discover(plugins.RenderAPI, ENTRY_POINT_GROUP)
    return tuple(p.name for p in plugins.RenderAPI.all())

def for_api(name: str) -> Backend:
    ...  # cached; ImportError becomes DeviceUnavailable(install_hint)

# the engine's own, registered at import of OpenGLContext.render.api
plugins.RenderAPI('gl', 'OpenGLContext.backends.gl.GLBackend')
plugins.RenderAPI('gles', 'OpenGLContext.backends.gles.GLESBackend')
plugins.RenderAPI('webgpu', 'OpenGLContext.backends.webgpu.WebGPUBackend')
```

`renderoptions.CHOICES['api']`, `apioption.add_api_argument(choices=...)` and `settle()` read `names()`. `windowsystem.choose(..., api=...)` skips window systems whose `apis` omits the API.

Conformance (`OpenGLContext.testing.conformance`), one class per protocol, run against every API that provides it:

| Protocol | Cases the class holds |
|---|---|
| `Backend` | `api` is a registered name; `context_key()` is None with no context and stable with one; `read_driver()` or `DeviceUnavailable`; `availability()` is None or a sentence |
| `ResourceBackend` | buffer write and read-back; replace keeps the name; texture upload and read-back per `TextureFormat`; sampler parameters; delete twice does nothing; a deleted buffer's `bind` binds nothing |
| `ProgramBackend` | link, introspect attributes and uniform offsets; a link error carries the log; compute where `has('compute')` |
| `DrawBackend` | every topology draws or raises `DeviceUnavailable` naming it; base vertex and first instance gated by capability |
| `TargetBackend` | colour and depth targets; incomplete target raises `TargetIncomplete`; read-back orientation; fences |
| `StateCache` | apply twice makes one call; `forget()` after raw calls reapplies |
| `RenderCapabilities` | every feature name answers a bool; limits are positive integers |
| Lifecycle | a context destroyed on another thread leaves no thread answering its backend; two contexts of one API keep separate memo tables |

Each case takes a `requires` marker (`@requires('compute')`) so a backend skips with a reason and the reason shows in the report.
