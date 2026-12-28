# Swappable rendering backends

**Status:** 🟡 Built on branch `rendering-backends` (2026-11-24), not merged to `develop`. Desktop OpenGL,
OpenGL ES and WebGPU are independent backends behind the `render/` protocols, and every
import of an API binding is inside `backends/` apart from two listed modules.

- Phases 1 to 6 (the GL family, desktop OpenGL and OpenGL ES) landed 2026-11-21.
- Phase 7, the extraction ("Backends as packages"), landed in nine seams: `render/` holds the
  protocols, `RenderCapabilities`, shader compiling and the immediate calls; `backends/{gl,gles,webgpu,common,windowing}`
  hold what names an API; OGC171 holds the boundary, with `renderapi/webgpu/device.py` and
  `testing/esreadback.py` as the only listed importers outside `backends/`. The open items of a seam are in its
  entry under "Seams, in order".
- Phase 8 (WebGPU) draws through the shared passes where its draws match (seam 9) and has its own
  passes, `passes/webgpu*.py`, for the rest. Its parity and frame costs are in "Parity sweep on
  the final tip" and "Frame cost on the final tip".
- Phase 11 (the GLES-only backend) was checked on Linux with Mesa on branch `gles-only`
  (2026-11-22): an ES process imports no desktop module and maps no desktop library. ANGLE on
  Windows and Android were not checked (spike S1).
- Not started: phase 9, a native Vulkan backend. Open: the items under "Open against the rule
  after the sweep". The device interface is one: `render/device.py` (section "One device interface").

## Decision

The engine reaches other graphics APIs in two layers, built in this order. Decided
2026-11-21: the second layer is the goal. Phases 1 to 6 below are the first layer, which
delivered GLES quickly and are replaced, not extended, by the extraction in "Backends as
packages".

1. **The GL family.** Desktop OpenGL and OpenGL ES are one backend with two
   dialects. They share the call surface, so ES comes from a capability model, a
   shader dialect and a short list of replaced calls. The passes keep calling GL.
   This is phases 1 to 6 and delivers GLES.
2. **A render device interface.** Metal, Direct3D 12, Vulkan and WebGPU share a
   shape that GL does not: explicit resource objects, pipeline-state objects,
   render passes with load and store actions, uniforms in buffers and no global
   state. The interface is extracted from the GL code in phase 7, one seam at a
   time, and proven by a WebGPU backend in phase 8.

The interface is extracted after GLES and not designed before it. About 2,670 GL
call sites in 129 files would move behind it, and an interface designed against a
single API reflects that API. GLES is a cheap second dialect of the first one, so
it costs little and teaches the interface nothing. WebGPU is the first API that
disagrees with GL, and phase 7 is shaped by what that disagreement shows.

The API is chosen by the context definition, as the window system is:
`ContextDefinition.api` is `'gl'` (the default), `'gles'`, and later `'webgpu'`.
The window system and the API are independent choices on one definition. A
window system supplies a surface, and the API draws into it.

## What was measured (2026-11-21)

All numbers are from this tree, on the container's Radeon 8060S through Mesa
25.2.8 with EGL's device platform.

| Fact | Value |
|---|---|
| `gl*` call sites in the engine, excluding tests and demos | about 2,670 in 129 files |
| of those, in `scenegraph/` and `passes/` | 1,333 in 61 files and 1,043 in 33 files |
| distinct `gl*` functions, distinct `GL_*` constants | 227 and 598 |
| draw call sites | 60: `glDrawArrays` 33, `glDrawElements` 12, instanced 11, indirect 2, base vertex 2 |
| files creating buffers, files using VAOs | 40 and 35 |
| loose `glUniform*` calls | 197 in 29 files |
| files using uniform buffers | 6 |
| shader compile units | 47 (25 fragment, 17 vertex, 4 compute, 1 geometry), plus 23 include files |
| `#version` lines | 58: 55 at `330 core`, 2 at `410 core`, 1 at `400 core` |
| `glDispatchCompute` sites | 4 in 2 files (`vegetation/gpucull.py`, `character/gpuskeleton.py`) |
| fixed-function call sites (`glBegin` 21, `glMatrixMode` 32, `glMaterial*` 13, display lists) | confined to the compatibility profile |

The probes behind the next four rows were scratch scripts. Phase 2 and phase 3
turn them into tests.

| Probe | Result |
|---|---|
| ES context through the engine's own EGL device selection | ES 3.2 Mesa 25.2.8, GLSL ES 3.20, pbuffer current |
| ES 3.2 extensions on that context | 161, including `EXT_color_buffer_float`, `EXT_clip_cull_distance`, `EXT_disjoint_timer_query`, `EXT_depth_clamp`, `EXT_geometry_shader`, `EXT_texture_cube_map_array`; `OVR_multiview2` absent |
| Every shader compiled on ES 3.2 after three text changes (header to `#version 320 es`, precision statements, `GL_ARB_*` `#extension` lines removed, `GL_EXT_clip_cull_distance` enabled where `gl_ClipDistance` appears) | 46 of 47. The one failure, `volume.frag`, needs the `volumeStyle` function its generator appends, so the probe's input was incomplete |
| `OpenGL.GL` entry points called with an ES context current | framebuffer clear and readback work through `OpenGL.GL` and through `OpenGL.GLES3` alike; `glPolygonMode` raises `GLError(1282)` |

The last row holds on Linux, where Mesa's GL dispatch routes both libraries to
the current context. PyOpenGL's ANGLE page documents the opposite on Windows:
the platform's `GL` library is `None`, so `OpenGL.GL.glClear` raises
`NullFunctionError` even though ES has `glClear`. A portable GLES backend cannot
rely on the Linux behaviour (Decision G below).

ES 3.2's 44 entry points and 213 enums are bound in
`OpenGL.GLES2.ES.VERSION_3_2`. `OpenGL.GLES3` exports them from pyopengl commit
8ef46254 (2026-11-21); before it, `from OpenGL.GLES3 import glDrawElementsBaseVertex`
raised `ImportError`. The generated stubs describe each API's own declarations, so
`OpenGL/GLES3/__init__.pyi` omits the GLES2 core and the ES 3.2 names, and a checker
reads them through the stub's `__getattr__` as `Any`.

## Vocabulary

`docs/backends.rst` already uses "backend" for window systems. Here the word
"window system" keeps that meaning, and the new axis is the **render API**:

- `OpenGLContext/backends/` holds everything that names one API, one package for each
  (`gl`, `gles`, `webgpu`), with `common` for what the OpenGL backends share and `windowing`
  for the windowing libraries. `OpenGLContext/render/` is what the engine calls.
  `OpenGLContext/renderapi/` holds `contexts.py` and the WebGPU device (`webgpu/`), which
  implements the device interface of `render/device.py`. A backend is chosen by name through
  `backends.for_api`; there is no plug-in kind or entry-point group for backends.
- `OPENGLCONTEXT_API` is the start-up default, read once through
  `renderoptions` like the other switches. The field outranks it.

## Layer 1: the GL family, phases 1 to 6

### Decisions

- **A.** `api='gles'` implies the shader path (`use_shaders`). The fixed-function
  pipeline has no ES equivalent, so `api='gles'` with `profile='compatibility'`
  fails at `resolveDefinition` with an error naming both fields. The
  compatibility profile exists to catch regressions in desktop OpenGL and is used
  by tests and tutorials only. No other API gets a fixed-function path, now or
  later, and the engine's normal use is the core profile.
- **B.** The ES floor is 3.0 for the VRML97 and base PBR path, the same role GL
  3.3 has today. Compute, storage buffers and indirect draws need 3.1. Geometry
  stages, texture buffers and cube map arrays need 3.2 or the matching `EXT`.
  The capability model (Decision C) states which, and a feature absent on a
  device takes its fallback or turns off. No code compares a version number.
- **C.** One `RenderCapabilities` object holds the API, the version, the GLSL
  dialect, named features and numeric limits. It absorbs
  `passes/shadowcaps.ShadowCapabilities`, `extensionmanager.ExtensionManager` and
  the extension scan in `passes/instancing.py`, which are three readings of the
  same driver. It is plain Python built from a dictionary of strings and integers,
  so tests construct a device with no GL.
- **D.** Shader sources stay GLSL 330 core as authored. A `ShaderDialect` rewrites
  the header and extensions per target when the source is assembled, at the point
  `shadersource.inject_defines` already edits the `#version` line.
- **E.** Desktop-only calls are replaced by a form both dialects have. Where none
  exists, the capability says so and the pass takes a fallback. The table below
  lists them.
- **F.** `api` is per context, and the shared GL objects, pass caches and
  disposal chains keep their existing context keys.
- **G.** An ES-only platform needs no desktop library, and the engine's ES path
  never names an `OpenGL.GL` function (replaced 2026-11-21 by phase 11 below, which
  the maintainer decided on: GL and GLES are independent backends). The first form of
  this decision, resolving the `OpenGL.GL` names through the ES library in PyOpenGL
  so that 167 engine import lines could stay, is not taken: `backends/gles` imports
  `OpenGL.GLES3` and no module an ES process imports imports `OpenGL.GL`. Done and
  checked on Linux with Mesa 2026-11-22 (phase 11, "Status"). Not checked on ANGLE
  or Android; spike S1 is that check.

### Desktop-only GL in the engine

| Use | Where | ES form |
|---|---|---|
| `glPolygonMode` (7 calls) | `teapot.py`, `nurbs.py`, `_flat.py` (wireframe shading) | a line index buffer built from the triangles, or barycentric edge distance in the fragment shader |
| `glGetTexImage` (2) | `passes/ibl.py` | attach the level to a framebuffer and `glReadPixels` |
| `glGetBufferSubData` (2) | `vegetation/gpucull.py` | `glMapBufferRange` for read |
| `glDrawBuffer(GL_NONE)` (3) | `passes/shadowmap.py` | `glDrawBuffers([GL_NONE])`, valid in both |
| `glPointSize` (3) | `pointset.py`, `text/toolsfont.py` | `gl_PointSize` written by the vertex shader; `shaders/_pointsize_inc.glsl` exists |
| `glDepthRange` (2) | `scenegraph/rendermodes.py` | `glDepthRangef` |
| `glBindFragDataLocation` (1) | `scenegraph/x3dshaders.py`, for an X3D shader's outputs | `x3dglsl.py` writes `layout(location = N) out` into the translated text |
| `GL_PROGRAM_POINT_SIZE`, `GL_TEXTURE_CUBE_MAP_SEAMLESS` | 3 and 2 files | skip the `glEnable`; ES always has both |
| `GL_FRAMEBUFFER_SRGB`, `GL_POLYGON_SMOOTH`, `GL_LINE_SMOOTH` | 1 file each | capability off; sRGB conversion by shader |
| `GL_DEPTH_CLAMP` | `shadowmixin.py`, `spherebackground.py` | `EXT_depth_clamp` where present, else clamp `gl_Position.z` in the shader |
| `GL_CLAMP_TO_BORDER`, `GL_TEXTURE_BORDER_COLOR` | 3 and 2 files | ES 3.2 or `EXT_texture_border_clamp`, else clamp-to-edge |
| `GL_TEXTURE_BUFFER` | 4 files (Gaussian splats) | ES 3.2 or `EXT_texture_buffer`, else a 2D data texture |
| `GL_TEXTURE_CUBE_MAP_ARRAY` | 4 files (shadow cube arrays) | ES 3.2 or `EXT_texture_cube_map_array`; the shadow code already has a non-array tier |
| `GL_TIME_ELAPSED` | `passes/gputimer.py` | `EXT_disjoint_timer_query`, else no GPU timing |
| `glPatchParameteri` | `scenegraph/x3dshaders.py`, an X3D shader's tessellation stages | ES 3.2 or `EXT_tessellation_shader`, else the node reports its stage unsupported |
| `glDrawElementsInstancedBaseVertex`, `glMultiDrawElementsBaseVertex` | `scenegraph/meshpool.py` | ES 3.2 or `EXT_draw_elements_base_vertex`; else indices rebased at upload, or one draw per mesh |
| `GL_LUMINANCE` family | 5 files | audited per use; sized `R8` with a swizzle where the call is a data texture |
| Float render targets (`GL_RGBA16F`, `GL_RGBA32F`, `GL_R32F`) | 6, 3 and 1 files | `EXT_color_buffer_float` on ES 3.0 and 3.1, core in 3.2 |
| `GL_QUADS`, `glBegin`, matrix stack, lists | compatibility paths | stay on `api='gl'` |

### Shader dialect

The probe row above is the evidence that text rewriting is enough for the files
on disk. Eight Python files carry inline sources (`ui/draw.py`,
`scenegraph/x3dglsl.py`, `scenegraph/shaders.py`, `passes/oit.py`, `passes/bloom.py`,
`passes/shadersource.py`, and the two generated `resources/simpleshader_*`
modules) and go through the same function. `x3dglsl.py` already translates
GLSL 1.x for X3D's shader nodes and gains an ES target.

`ShaderDialect` carries:

- the `#version` text (`320 es`, `310 es`, `300 es`, `330 core`) chosen from the
  capability's GLSL version;
- the precision block an ES fragment shader needs, `highp` throughout, with a
  per-shader `mediump` override left to the mobile phase;
- an extension table: `GL_ARB_compute_shader`, `GL_ARB_shader_storage_buffer_object`
  and `GL_ARB_shader_image_load_store` are core in ES 3.1 and are dropped;
  `GL_ARB_texture_cube_map_array` becomes `GL_EXT_texture_cube_map_array` below
  3.2; `gl_ClipDistance` adds `GL_EXT_clip_cull_distance`;
- the geometry stage's header. `shadersource.geometry_stage_source` already picks
  one by GL version, and gains the `EXT_geometry_shader` form below ES 3.2.

A mechanical rewrite passes Mesa, which is lenient. Adreno, Mali, PowerVR and
ANGLE's translator reject more, so the compile gate runs on every ES device the
project can reach, and a rewrite rule added for one device is tested on all.

### Windowing

The window system creates an ES context when `api='gles'`:

| Window system | ES context | Work |
|---|---|---|
| `egl` | yes | `chooseConfig` binds `EGL_OPENGL_API` and `configAttributes` asks for `EGL_OPENGL_BIT` (`windowsystem/egl.py`, two lines); both take the API from the definition |
| `glfw` | yes, through `CLIENT_API` and `CONTEXT_CREATION_API=EGL` hints | the hint block in `windowsystem/glfw.py` |
| `qt` | yes, `QSurfaceFormat.OpenGLES` | the `openglcontext-qt` format builder |
| `pygame` | yes, SDL's `GL_CONTEXT_PROFILE_ES` | the context-attribute block |
| `glut`, `tk`, `wx`, `wgl` | no | a definition naming one raises at `resolveDefinition` |
| ANGLE on Windows | yes, through PyOpenGL's `angle` platform | spike S1 |

### Phases

| Phase | Work | Exit gate |
|---|---|---|
| 0 | Spikes S1 to S4 below | each answered in this file |
| 1 | `RenderCapabilities` in `renderapi/capabilities.py`; the three existing readers become views of it | `tests/unit` green; a `RenderCapabilities.from_strings` fixture builds an ES 3.0, ES 3.1 and ES 3.2 device with no GL |
| 2 | `ContextDefinition.api`, `plugins.RenderAPI`, ES in `egl` then `glfw`; an `es_context` fixture beside `gl_context` | `describe_gl()` reports ES 3.2 on this machine; a clear-and-readback test passes on `es_context` |
| 3 | `ShaderDialect`; every shader assembled for ES in a unit test | all 47 compile units compile on ES 3.0, 3.1 and 3.2 contexts that support them, and on llvmpipe |
| 4 | The desktop-only table, one row per commit, each with a test on both dialects | no call from the table reaches an ES context; a frame drawn with `PYOPENGL_CHECK_ERRORS` raises no GL error |
| 5 | ES fallbacks for each absent feature in the table | a capability set with every optional feature off draws the base PBR scene |
| 6 | Visual parity: the reference-image suite on ES, `oglc-view --api gles`, docs, frame-time A/B | below |

Phase 6 gates:

- the 145 demo scripts render on ES with the existing percentage tolerance; each
  script that differs is a defect or an entry in a recorded list with its reason;
- frame time on the hill-runner and towns scenes, `api='gl'`, is within 2% of the
  commit before phase 1, measured on real data with settled captures (a render
  change is a default-off change until this A/B passes);
- `docs/profiles.rst` or a new `docs/renderapi.rst` states the field, the ES
  floors, the feature table and the window-system matrix, and `docs/structure.rst`
  and the directory map in `CLAUDE.md` list `renderapi/`.

### PyOpenGL work

Done in PyOpenGL, each with its own tests there:

1. Decision G, as phase 11 settled it: a program that uses only `OpenGL.GLES3`
   and `OpenGL.EGL` imports no desktop table and maps no desktop library
   (done 2026-11-22: `tests/gles/test_no_desktop_gl.py`; the changes are listed
   under phase 11).
2. Done: `OpenGL.GLES3` exports ES 3.2 (pyopengl 8ef46254). Open: the `OpenGL.GLES3`
   stub lists the GLES2 core and ES 3.2 names with their types, which needs
   `src/cdispatch/generate.py` to compose a namespace from the modules it imports.
3. The `OpenGL.GL` and `OpenGL.GLES3` constant tables agree on every shared
   name's value, checked by a test, so the engine's 598 constants mean one thing.

## Backends as packages, phase 7 (decided 2026-11-21)

Direction from the maintainer: the API is entirely swappable, and all API-specific code is
isolated in the backend. GL and GLES are independent backends, not one backend with two
dialects. A device that has desktop OpenGL does not need the ES backend; the ES backend is
for platforms that only have ES, and loads no desktop binding.

### What is measured

Today 589 files in `OpenGLContext/` import from `OpenGL`, and 2,702 calls to 227 distinct
`gl*` functions sit in them. By package: `scenegraph/` 1,320 calls in 160 files, `passes/`
1,019 in 56, the top-level modules 94, `renderapi/` 93, `ui/` 42, `multiview/` 34, `video/` 34,
`character/` 24, `windowsystem/` 18. The commonest are `glBindTexture` (152),
`glTexParameteri` (114), `glEnable` (104), `glBindVertexArray` (104), `glDisable` (100),
`glGetIntegerv` (81), `glBindBuffer` (81), `glActiveTexture` (78), `glBindFramebuffer` (76),
`glUseProgram` (64), `glUniform1i` (61). Fixed-function calls (`glVertex3f` 35,
`glEnableClientState` 32, `glMatrixMode` 31) are the compatibility profile's. The count is
produced by a script that the extraction keeps (`tools/` in this project) and reports per
package, so progress is a number going to zero.

### Not rewritten

The legacy tests and the tutorials that are explicitly about desktop OpenGL keep calling
`OpenGL.GL` directly: `tests/tutorials/`, the demo scripts in `tests/` and the unit tests whose
subject is a desktop GL call or the compatibility profile. They are run on the GL backend and
are not moved behind the interface. The banned-import rule and `tools/gl_surface.py` cover the
`OpenGLContext/` package only. A test that checks engine behaviour on every API goes through the
interface or `glcompat`'s successor, as the ES-run tests already do.

### Layout

```text
OpenGLContext/render/            what the engine calls; no API import
    device.py                    Device, Buffer, Texture, Sampler, Target, Program,
                                 Pipeline, BindGroup, CommandList, Readback (protocols)
    capabilities.py              RenderCapabilities (moves from renderapi/)
    shading.py                   one shader source model, with the per-backend text step
OpenGLContext/backends/
    gl/                          imports OpenGL.GL; core profile, and a compat/ subpackage
                                 that holds the fixed-function pipeline
    gles/                        imports OpenGL.GLES3 only; no desktop library loaded
    webgpu/                      imports wgpu; WGSL beside the GLSL
    common/                      pure Python the backends share: state tracking, uniform
                                 packing, mip counts, format tables. No API import.
```

A backend module may import its own API binding and `common`; it may not import another
backend. GL and GLES may share logic only through `common`, which is how they stay
independent. `OpenGL`, `OpenGL.GL*`, `wgpu` imports are refused in `OpenGLContext/` outside `backends/` by
the `oglc-check` rule OGC171 (a `boundary` scope and `per-file-ignores`, with the allowed
modules between markers in `pyproject.toml`) and by `tests/unit/backends/test_backend_boundary.py`.
Ruff's banned-api list does not name an API, because a per-file ignore of TID251 also turns
off its `os.environ` and `urllib` checks. Each seam shrinks the list. A package
not yet moved is on the list; a package off the list cannot regress.

### What the interface is

The level every modern API shares: resources by object, pipelines as immutable objects,
render passes with load and store actions, uniforms in buffer blocks, commands recorded
through a pass and submitted. Storage formats, filters, wrap modes, blend factors and
topologies are named by the interface's own enums, mapped to `GL_*` or WebGPU values inside
the backend. The scene, passes and nodes build draws and never name an API constant.

### Constraints

- **Python cost.** A draw is one call with a prebuilt pipeline and bind group. The interface
  does not add a call per GL call. Each seam reports the per-frame Python call count and the
  frame time on the 150-sphere, 500-shape and 1500-sphere scenes (CPU-bound, so the
  indirection shows first), on the real GPU under the bench lock, GL against its own
  figure before the seam. A seam that costs more than noise on any of them is reworked
  before it lands.
- **Quality.** The 21 ES parity scenes and the WebGPU parity scenes stay pixel-identical
  to the figures recorded; the suite on desktop and on ES passes at every seam.
- **Fixed function.** The compatibility profile is the GL backend's `compat/` and exists to
  prevent regressions in desktop GL. No other backend implements it.

### Seams, in order

Each seam lands with the suite green on GL and GLES and the cost gate above.

1. Scaffolding: `render/` protocols, `backends/{gl,gles,common}`, the counting script and the
   banned-import rule with the full current list as exceptions. `renderapi/capabilities.py`,
   `dialect.py`, `shaders.py`, `glcompat.py` and `depthprobe.py` move into the backends or
   `render/`. WebGPU moves under `backends/webgpu/` and implements the same protocols.
   Landed 2026-11-21: `render/{device,capabilities,backend,shading,immediate,depthprobe}.py`;
   `backends/{gl,gles,common}` hold the text step, compile and link, the immediate calls and the
   depth probe, and `backends/webgpu` is a stub that makes the existing `renderapi/webgpu`
   device. `renderapi/rhi.py` and `renderapi/webgpu/` stay where they are and still speak
   WebGPU's string vocabulary; moving them under `backends/webgpu/` onto `render.device` is
   a later seam. `tools/gl_surface.py` went from 2,702 calls in 155
   modules to 2,609 in 151 (the 93 calls moved into the backends); the banned-import list has
   148 modules.
2. Uniform blocks: the 197 loose `glUniform*` calls in 29 files become blocks (also a GL win).
   Landed on branch `backends-uniforms`: `render/uniforms.py` (std140 packing with structs and
   arrays, `UniformValues`, `BlockRegistry`, `BlockState`, the per-context `BlockStore`,
   `set_sampler_units`, `foreign_setter`), `render/blocks.py` (each block's GLSL name, binding
   point and layout), the GL and GLES uniform buffers (a ring that writes each distinct content
   once and starts over with fresh storage), and block binding with a size check against the
   driver at link. Blocks: display, fog, clip planes, OIT flag, lights, multiview route and the
   material and view tables (shared, bindings 1 to 8); the UI overlay, sky, bloom, OIT composite,
   IBL convolutions, terrain ground, vegetation and its cull compute program, Gaussian splats,
   particles, volumes, the skeleton compute programs and the backgrounds (local, binding 16).
   No module outside `backends/` calls `glUniform*`: the uniforms that are not in a block (samplers
   and what the scene programs set one at a time) go through `render.uniforms.foreign_setter`.
   Open: the scene programs' per-draw uniforms (matrices, the lit program's material, shadows,
   texture layers, projectors, zones, wave, skinning, texture generation, fill, point size,
   dashes, object id). A per-draw record of the matrices was built and measured: on llvmpipe the
   CPU frame time rose 5 to 6 percent at 150 and 500 shapes (0 at 1500) and on the GPU
   0.6 to 1.8 percent, because each draw rebinds a uniform buffer range where it used to make
   one or two uniform calls. It is not landed. A block per draw needs a form that does not
   rebind per draw (records indexed by an instance attribute) before it is a win.
3. Resources: buffers, textures, samplers, vertex layouts.
   Landed on branch `backends-resources`. `render/resources.py` holds the protocols a GL-family
   backend's objects answer (`BufferObject`, `TextureObject`, `SamplerObject`,
   `VertexArrayObject`) and the module-level calls that make them on the current backend;
   `backends/common/resources.py` implements them once over a binding the backend passes in
   (`OpenGL.GL` for `gl`, `OpenGL.GLES3` for `gles`); `backends/webgpu/resources.py` answers
   `create_buffer`, `create_texture` and `create_sampler` over `WebGPUDevice`.
   `render.device` gained `TextureKind`, `Swizzle`, `BufferHint`, `TextureDescription.array`,
   and the formats and usages the engine's sites needed. Every buffer, texture, sampler and
   vertex-array call outside `backends/` goes through it: `texture.py` (a `Texture` holds a
   backend texture in `gpu`; source layouts are `ImageLayout`), `gpuupload.py`,
   `scenegraph/instancedgl.py`, `meshpool.py`, terrain, vegetation, splats, particles, text,
   NURBS, geometry nodes, backgrounds, the passes' textures and buffers (IBL, shadows, bloom, OIT,
   transmission, reflection atlas, generated textures, projectors, volumes, picks, material and
   view blocks, instance buffers), `ui/draw.py`, `video/`, `character/gpuskeleton.py` and
   `multiview/grid.py`. `tools/gl_surface.py` went from 2,360 calls in 150 modules to 1,402 in 139.
   What remains is draws, state, framebuffers, programs and the compatibility profile: the
   fixed-function texturing and client-array calls (`glTexEnv`, `glTexGen`, `glVertexPointer`,
   `glTexCoordPointer`), the legacy `ImageTexture` node's GL-valued `minFilter` and `magFilter`
   fields, and the pixel-store calls of the read-backs and `DrawPixels` paths.
   Backend lifetime: a context owns its backend and an `Activation` that it enters on each
   thread that makes it current and closes when it is destroyed, on any thread.
   `render.backend.current()` answers the calling thread's open activation and otherwise
   `OPENGLCONTEXT_API`; the process-wide "last activated" fallback is gone, and the upload
   thread enters its owner's activation. The 12 failures of `test_webgpu_pick.py` in the full
   ES run came from `Context.flushPendingPicks`, which asked `renderpass.current_pass()` for a
   WebGPU context's pass. A WebGPU context has no GL key, so that answered a pass an earlier test
   had cached under the key None; `Context.drawingPass()` now answers the context's own.
   Cost, measured against the tree before this seam (150, 500 and 1500 spheres, 1280 by 720):
   a frame of the 150-sphere scene makes 54,722 Python calls before and 54,735 after; CPU frame
   time on llvmpipe is within 1 percent at all three sizes, and on the Radeon 8060S the CPU time of
   `OnDraw` and the frame time with `glFinish` differ by 3 percent or less in either direction,
   the spread between two runs of the unchanged tree. Uploading 64 textures of 512 by 512, 16 of
   4096 by 4096 and a mipmapped cube of 1024 faces takes the same time to within noise.
   Open: the WebGPU pass does not yet draw from the shared resource objects (item 9).
4. Programs and pipelines: `passes/shaderpass.py`, `passes/glstate.py` becomes pipeline state.
   Branch `backends-programs`. Programs landed: `render/programs.py` (`create_program` from a
   `ProgramDescription`, `build_program` with the stages as keywords, `ProgramObject` with
   `uniforms()`, `attributes()`, `validate()`, `ProgramError` that keeps the driver's log and the
   source lines it names, `use_program`, `delete_program`, `uniform_location`, `attribute_location`,
   `dispatch_compute`, `memory_barrier`) over `backends/common/programs.py`, which `gl` and `gles`
   instantiate on their own binding. Every `glUseProgram`, `glDeleteProgram`, `glGetUniformLocation`,
   `glGetAttribLocation`, shader compile and link, and compute dispatch outside `backends/` goes
   through it: the passes' programs, the VRML97 and X3D shader nodes (X3D introspects through
   `uniforms()`), backgrounds, vegetation, terrain, particles, splats, volumes, OIT, bloom, IBL, the
   overlay and the skeleton compute programs. CPU frame time on llvmpipe against the branch it was cut
   from, 150, 500 and 1500 shapes, median of five alternating runs: 11.38 and 11.43 ms, 27.42 and
   27.75 ms, 62.50 and 62.62 ms.
   Pipeline state landed: `render/state.py` (`PipelineState`: cull, front face, depth with bias,
   blend, colour mask with per-attachment overrides, stencil, topology; frozen, hashable, `but()`
   for a changed copy, `pipeline()` for a `PipelineDescription`) and the `StateCache` each context's
   activation owns, made by the backend (`backends/common/state.py` over `OpenGL.GL` or `OpenGL.GLES3`):
   `apply` makes a call only for a field that differs, `scoped` puts the previous state back from the
   memo with no query, `forget` drops the memo after raw calls, and `before_change` flushes the mesh
   pool's queue first. Viewport and scissor are set and scoped without a memo. A frame starts with
   `forget()` and `apply(FRAME_STATE)`. Every blend, depth, cull, front-face, colour-mask, polygon-offset,
   viewport and scissor call outside `backends/` that is not fixed-function goes through it: the flat
   pass's opaque and transparent phases, transmission, instancing and mesh culling, shadow and depth
   pre-pass, OIT, bloom, IBL, reflection atlas, multiview, volumes, vegetation, terrain, particles,
   splats, the overlay, backgrounds and text. `passes/glstate.py` keeps the framebuffer, program and scissor
   managers; the X_ITE blend and depth modes (`scenegraph/rendermodes.py`) read as `render.device` enums and
   apply as a scoped state. What stays raw: the fixed-function calls of the compatibility profile, the legacy
   text paths and `glClear`/`glClearColor` (seam 5). `tools/gl_surface.py` went from 1,402 calls in 139 modules to
   1,021 in 132 (programs and state together). CPU frame time on llvmpipe, median of five alternating
   runs against the seam 3 tip, 150, 500 and 1500 spheres: 10.01 and 10.08 ms, 25.37 and 26.49 ms (26.30 and
   26.37 ms in eight runs), 60.20 and 60.30 ms.
   Per-draw matrices: the scene programs' loose uniforms went through the form seam 2 measured (a buffer
   range bound for each draw, +5 to 6 percent) and two others. Calls to the driver are not where a draw's
   time goes in this binding: a modelview and a normal matrix upload together take 0.39 microseconds,
   `glVertexAttribI1ui` 0.03 and `glBindBufferRange` 0.05, so a record buffer read through a per-draw index
   attribute, or by dynamic offsets, saves at most the 0.4 microseconds and adds a buffer read to the shader
   and a variant for ES 3.0 and 3.1 (no base instance). What a draw spends is the Python around the upload:
   `np.ascontiguousarray` of the modelview, the cofactor solve of the normal matrix, the projection's
   conversion. `passes/drawrecords.py` (`DrawRecords`, no GL) makes the modelview and normal matrices of every
   shape of the run in a few NumPy calls (the flat pass installs them before its single-shape loop), and
   `set_matrices` reads the row; the programs' per-draw setters are resolved from the frame's backend once
   (`program.setters`), where they looked the backend up at each call. Median CPU frame time on llvmpipe,
   single-shape draws (instancing off), against the tree before this change: 150, 500 and 1500 boxes 9.34 and
   8.66 ms, 34.26 and 33.71 ms, 116.57 and 112.95 ms. The instanced scenes (150, 500 and 1500 spheres) make
   no per-shape draw and read 10.37 and 10.49 ms, 26.13 and 25.91 ms, 59.72 and 60.46 ms against the seam 3 tip,
   and with instancing off 13.76 and 13.69 ms, 40.46 and 39.97 ms, 79.81 and 79.29 ms. The WebGPU pass builds
   its matrices with `webgpuscene.normal_matrix_bytes` (a LAPACK inverse, identity for a singular matrix) and
   does not read `DrawRecords` yet.
5. Render targets and passes: shadow, reflection, bloom, OIT, IBL and transmission targets.
   Branch `backends-targets`. `render/targets.py` holds `RenderTarget` (attachments, `begin(colors, depth,
   viewport, frame)`, `read_color`, `read_depth`, `read_stencil`, `read_points`, `blit`, `copy_color`),
   `RenderPass` (`set_viewport`, `set_scissor`, `clear`, `end`), `Fence` and `TimerQuery`, with `ColorOps`,
   `DepthOps`, `Renderbuffer` and `TargetIncomplete` in `render/device.py`. `backends/common/targets.py`
   implements them once over each GL-family binding: a target is a framebuffer made at its first pass,
   attached and checked only when a texture or format changes, cleared by the ops whatever the colour mask,
   depth mask and scissor are, with `glInvalidateFramebuffer` for a `DISCARD` store on ES. Beginning and ending
   a pass ask the driver nothing once a frame has asked for the framebuffer binding and viewport, which the
   `StateCache` remembers (`bind_framebuffer`, `framebuffer`, `viewport`, `scissor_test`, `clear_attachments`;
   `forget_framebuffers()` at the start of each frame and after raw calls). A pass puts the binding and
   viewport back as it ends, so every `glBindFramebuffer` and save-and-restore pair is a `with` block.
   `backends/webgpu/targets.py` answers the same protocol on the rhi frame; `rhi.Frame.render_pass` takes
   per-attachment clears and a depth clear value, `RenderPassEncoder` has `set_viewport` and `set_scissor`,
   `Frame.copy_texture` backs `blit`, and a frame readback of an 8-bit format returns every channel.
   Sites moved: shadow maps (`passes/shadowmap.py`, `shadowmixin.py`), the reflection atlas, bloom, OIT,
   volume scatter, transmission, the IBL probe and its layers, zone probe captures, generated and rendered
   textures, projector pictures, the selection buffers and picking (`selection.py`, `asyncpick.py`, the colour
   pick in `_flat.py`), the backgrounds' and views' clears, `capture.py`, the video recorder's copy,
   `debug/bufferimage.py`, the GPU timer (timer queries), the fences of picks, and the flushes of the
   context and the offscreen window systems. `passes/glstate.py` lost `bound_framebuffer`;
   `capture.presented_buffer` is the window target's read buffer. `tools/gl_surface.py` went from 1,001 calls
   in 131 modules to 691 in 115. What remains of this seam's calls is the compatibility profile's
   fixed-function pixel paths (`wxfont` and `pygamefont`: `glDrawPixels`, pixel store). `RenderPass.switch`
   continues a pass on another target with no restore between, which keeps the bloom blur (twelve steps a
   tile), the shadow cascades and cube faces and the zone probe faces to one restore each.
   Cost, CPU frame time of `OnDraw` against the tip the seam was cut from (8f55c712), median of five
   alternating runs, 1280 by 720, base and new: llvmpipe 150, 500 and 1500 spheres 11.60 and 11.53,
   29.70 and 28.88, 66.55 and 65.48 ms; no shadows, shadows, bloom and extras (points, lines, text)
   12.23 and 11.99, 26.29 and 26.85, 21.59 and 22.09, 13.23 and 13.11 ms (shadows and bloom are 2 percent
   up in the median and equal in the minimum, which is inside the spread of two runs of the unchanged tree).
   Radeon 8060S under the bench lock, five alternating runs: CPU of 150 and 500 spheres 4.55 and 4.10,
   15.51 and 14.41 ms; bloom 6.18 and 5.86 ms; shadows 8.15 and 8.02 ms; frame with `glFinish`, bloom
   7.45 and 7.33, shadows 9.96 and 9.97 ms. The first GPU measurement, before `switch`, showed bloom 10 to
   20 percent slower in CPU time: each pass of the blur bound and restored a framebuffer.
   The groups landed as one change: the framebuffer binding a pass restores comes from the state cache's memo,
   so a persistent raw binder left beside it (the selection buffer under a bloom, an OIT or an atlas
   pass) restores the wrong framebuffer, and every one is converted together.
6. Geometry draws: `ArrayGeometry`, `MeshDrawn`, `LevelledMesh`, which move most of the 1,320
   `scenegraph/` calls.
   Landed on branch `backends-draws`, in two groups.
   Per-shape state: `passes/shapestate.py` (`ShapeState`, `state_of`, `watch`, `generation`,
   `environment_changed`) keeps on a shape's holder in vrml's cache the sort key of an opaque shape,
   whether it draws, the point its geometry is drawn from, whether its material transmits or scatters,
   whether it casts a shadow and the batch each class of pass puts it in. The holder is cleared by any
   field of the shape, its geometry, appearance and the nodes those hold (one dispatcher connection a node,
   to every signal, where `holder.depend` made three a field: 171 connections a sphere shape against 4);
   quality, lighting, deformers and mesh appearances move a process-wide environment count instead.
   `build_instance_groups(memo=GroupMemo())` keeps the layout of a grouping, its group objects, each
   group's material table and the program parts its members need, and answers the same groups while the
   shapes, their states, the instance minimum, each record's winding and each record's scope are the
   same; `FlatPass._walkPaths` keeps an entry for each path while its matrix, state, bounding volume and
   corners are the ones it had, and a scene where nothing moved answers the table of the frame before.
   A frame of the 150-sphere scene makes 54,852 Python calls before and 14,335 after (cProfile, 20 frames:
   `build_instance_groups` 0.130 s to 0.001 s, the walk 0.062 s to 0.024 s, `group_material_table` 0.027 s
   to 0.000 s). CPU frame time on llvmpipe (median of five alternating runs, 1280 by 720, no shadows),
   instanced: 150 spheres 11.16 to 7.93 ms, 500 mixed 27.34 to 16.21 ms, 1500 spheres 63.13 to 42.75 ms;
   instancing off: 150 spheres 15.00 to 14.08 ms, 1500 spheres 81.63 to 74.32 ms, 150 boxes 10.69 to 10.83 ms,
   500 boxes 36.15 to 34.17 ms, 1500 boxes 63.33 to 58.54 ms. On the Radeon 8060S through EGL under the bench
   lock (median of three, `OnDraw` return and with `glFinish`): 150 spheres 4.35 to 1.53 ms and 4.93 to 1.88 ms,
   500 mixed 15.72 to 5.34 ms and 16.62 to 6.18 ms, 1500 spheres 34.46 to 10.70 ms and 36.07 to 12.43 ms;
   instancing off, 150 spheres 11.35 to 10.48 ms and 500 boxes 31.99 to 30.18 ms. The WebGPU pass watches its
   shapes through `shapestate.watch` and reads whether a shape draws and casts a shadow from the state;
   its uniform block bytes, mesh, textures and draw key name device resources and stay its own.
   Draws: `render/draws.py` (`draw_arrays`, `draw_elements`, `draw_elements_from`, `multi_draw_arrays`,
   `multi_draw_elements`, `draw_indirect`, `create_mesh`, `MeshObject`) over `backends/common/draws.py`
   (`DrawKit`, `Mesh`), which `gl` and `gles` instantiate on their binding. The verbs are those of
   `RenderPassEncoder`; `PrimitiveTopology` gained `LINE_LOOP`, `TRIANGLE_FAN` and `PATCH_LIST` (GL family
   only) and `from_mode`, `IndexFormat` gained `size` and `from_component_type`, both reading glTF's numbers,
   which the geometry nodes carry. A multi-draw is one call where the API has it and a loop on ES 3; a base
   vertex needs the `base_vertex` capability, except through a `Mesh`, which moves its per-vertex inputs;
   an indirect draw needs `indirect_draw` and a first instance needs desktop GL 4.2. WebGPU:
   `backends/webgpu/draws.py` (`PassDraws`, `Mesh`) records the same verbs into a render pass, and
   `rhi.RenderPassEncoder` gained `first_vertex`, `first_index`, `base_vertex`, `draw_indirect`, uint16
   index buffers and the `INDIRECT` buffer usage. Every `glDraw*` call outside `backends/` that is not a
   compatibility-profile client-array draw goes through it: the multi-view strategy (and so
   `geometryarrays`, `PBRMesh`, terrain ground), instanced groups (`draw_instanced_mesh` builds its vertex
   array and instance buffer as a `Mesh`), the mesh pool (a multi-draw with a base vertex per mesh), NURBS,
   lines, points, particles, Gaussian splats, vegetation (near meshes, view-culled and GPU-culled draws, the
   last two indirect), the skies, text, the overlay, the grid, bloom, IBL, OIT and volumes.
   `tools/gl_surface.py` went from 1,001 calls in 131 modules to 958 in 126 (`glDrawArrays` 33 to 10,
   `glDrawElements` 11 to 6, the instanced, indirect and multi-draw calls to none; what is left of the total is state,
   framebuffers and the compatibility profile). The banned-import list lost `ui/draw.py`, `meshpool.py`, `viewcull.py`,
   `nearmesh.py` and `gpucull.py`. What stays raw: `glDrawArrays` and
   `glDrawElements` with client arrays beside `glVertexPointer` (the nodes' compatibility paths), seam 8's.
   Cost of the draw interface against the tree after the per-shape state (CPU frame time on llvmpipe,
   median of five alternating runs, instancing off, which makes a draw call for every shape): 150 spheres 14.61
   and 14.76 ms, 500 mixed 39.73 and 39.99 ms, 150 boxes 11.44 and 11.30 ms (nine runs), 500 boxes 35.05 and
   34.89 ms; instanced, 150, 500 and 1500 spheres 8.02 and 7.95 ms, 17.63 and 17.45 ms, 41.91 and 42.80 ms. A geometry's draw reaches the frame's backend through the program of the frame
   (`shader_program.draw_backend`, set where `begin_frame` finds the setters) and not through the current-backend lookup, which
   cost 2.5 microseconds a draw.
   The `test_ibl_layers` case of the caller's state set pipeline state behind the cache's memo and now says so
   with `forget()`.
7. The rest: `ui/draw.py`, `multiview/`, `video/`, `character/`, `windowsystem/`, read-backs.
   Branch `backends-rest`. `ui/`, `character/` and `renderapi/` (but its WebGPU device) were clean after seam 6.
   Everything outside `backends/` that names a graphics API and is not fixed-function client code goes through the
   interface or a backend verb. Context description: `RenderCapabilities` gained `vendor`, `renderer`, `version_text`
   and the limits `max_viewports` and `video_memory_kb`, read once with the rest of the driver report
   (`backends/common/driver.read_report`, which `gl` and `gles` share). `render.immediate` gained
   `disable_attachment_blend`, `set_viewport_array`, `set_clip_distances`, `set_srgb_framebuffer` and
   `compatibility_context`, with `PolygonMode` for `polygon_mode`. A backend has `api_error` (the exception its binding
   raises), `list_extensions`, `read_state` (the debug state tables, desktop GL only), `bind_context`,
   `release_current_context` and `forget_context` (the context calls `Context` made on PyOpenGL), and programs answer
   `attribute_names` and `uniform_offsets`. `PrimitiveTopology.mode` and `IndexFormat.component_type` are the numbers
   geometries carry; `winding.front_face` answers a `FrontFace`, `set_cull_state` takes one, and `mode.culledFaces`
   (a `CullMode`) replaces `mode.drawnFaces`. A generated texture's holder carries a `TextureKind`.
   Window systems: `backends/windowing/` has a module for each windowing library PyOpenGL binds (EGL, GLX, WGL, CGL,
   GLUT, Tk); `windowsystem/`, `swapcontrol`, `events/glutevents` and the test context helpers import them there.
   `OpenGLContext.plugins` has its own `Plugin`, `importByName` and `registered_modules`, and `textconv` replaces
   `OpenGL._bytes`. `backends.binding(api)` and `backends.bindings()` name the binding module of a GL-family backend
   for the test helpers that count or probe calls. `MultiviewCapabilities` reads `RenderCapabilities`.
   `tools/gl_surface.py` went from 648 calls in 109 modules to 602 in 53 (it no longer counts `glX` and `glHandle`,
   which are a windowing library's and an engine method's). What remains outside `backends/` is the fixed-function
   client code of seam 8 and `testing/esreadback.py` (the helper that makes `glReadPixels` answer RGB reads for the
   desktop-GL tests of an ES run), and the WebGPU device's `wgpu` import (`renderapi/webgpu/device.py`).
   Cost, CPU frame time of `OnDraw` on llvmpipe at 1280 by 720 against the tip the branch was cut from (1644a724),
   median of five alternating runs, base and new: 150, 500 and 1500 spheres instanced 7.64 and 7.83 ms, 16.94 and
   16.09 ms, 42.73 and 41.51 ms; instancing off, 500 shapes 38.93 and 35.79 ms; median of nine runs, instancing off,
   150 spheres 12.22 and 12.20 ms, and 150 boxes 1.92 and 1.84 ms. The minima agree to 0.2 ms, which is inside the
   spread of two runs of one tree on this machine.
8. Compatibility profile into `backends/gl/compat/`.
   Landed on branch `backends-compat`. `render/compat.py` is the protocol (`Compat`, 77 verbs) and the enums that
   name what a verb acts on (`Face`, `MatrixStack`, `Primitive`, `ArrayKind`, `Feature`, `StateGroup`,
   `MaterialComponent`, `Light`, `TextureGeneration`, `TextureFunction`, `TextureSource`, `TextureCombine`), with no
   API constant in it; `backends/gl/compat/` implements it in six modules (`matrices`, `state`, `lighting`,
   `texturing`, `immediate`, `lists`) and `GLBackend.compat` holds the one object. `GLESBackend.compat` raises
   `DeviceUnavailable` naming the missing pipeline; the WebGPU backend has no `compat`, and `render.compat.of(backend)`
   raises the same for it. `FlatPass.compat` (a cached property) finds the context backend's verbs once, and a node
   reads `render.compat.of_mode(mode)`, which answers `mode.compat` or the current backend's verbs for a call with no
   pass. The groups: matrix stacks (transform, texture transform, billboard, framed, node path, view platform, atlas,
   `doInChildMatrix`, frustum, polygon sort, screen-space text), lights and materials (`Light.Light` takes a light
   number, and reads `GL_LIGHT0 + n` as `n`; four materials use `set_material`), display lists (`DisplayList` holds
   the verbs of its context), client-array geometry (`ArrayGeometry`, `IndexedPolygons`, `Extrusion`, NURBS surface
   and curve, `PBRMesh`'s legacy draw, `PointSet`, `Teapot`, `SphereBackground`, `drawCube`), immediate mode (`Gear`,
   `IndexedLineSet`, the bounding-box debug draw, the view grid, the volume pick box, polygonal text, `Text` quads,
   `PillowTextFont`'s fixed path and `ShaderBitmapFont`'s), the font families (GLUT bitmap fonts named without their
   prefix, GLUT's teapot, GLE contours, WGL glyphs, the wx and pygame pixel lists), and the texture environment
   (appearance, image, multi, cube map, 3D and rendered textures, texture projectors, `TextureGeneration` for
   `texgen.fixed_function`), clip planes, `Shape`'s lighting, hatch and generated coordinates. A loop that made a Python
   call for each vertex is one `draw_immediate(primitive, positions, normals, colors, texcoords)` that loops in the
   backend. `PolygonMode`, `FrontFace` (for `set_cull_state`) and `IndexFormat.component_type` name constants three
   shader-path callers took from `OpenGL.GL`. `tools/gl_surface.py` went from 648 calls in 109 modules to 51 in 63; every
   call left is not fixed-function (`glGetString`, `glGetIntegerv`, `glTexParameteri`, `glDisablei`, the window
   systems' `glHandle`) and is seam 7's. The banned-import list lost 46 modules, and `boundary_violations` reports a
   fixed-function call (`FIXED_FUNCTION` names them) anywhere but `backends/gl/compat`. Not moved, because each also
   holds shader-path constants or calls: `scenegraph/{imagetexture,pbrmesh,pointset,winding}.py`,
   `multiview/grid.py` and `passes/{_flat,instancing}.py`. With seams 7 and 8 merged none of those still imports an
   API except `imagetexture.py`, and `tools/gl_surface.py` reports 5 calls in 3 modules (`imagetexture.py`'s four
   `glTexParameteri`, `testing/esreadback.py`'s one, and the `wgpu` import of `renderapi/webgpu/device.py`).
   `PolygonMode` is `render.device`'s (the seam 7 enum); `render.immediate` takes it and no longer defines its own.
   Cost, CPU frame time of `OnDraw` on llvmpipe at 1280 by 720 (median of five alternating runs against `1644a724`),
   150, 500 and 1500 spheres, base and new: 7.15 and 8.16 ms (eight more alternating runs of the 150 scene read 8.05
   and 8.20, inside the 7.3 to 9.1 spread of either tree), 17.17 and 17.18 ms, 42.36 and 42.35 ms. The core and ES
   paths make no compat call. Compatibility profile, 640 by 480, median of three: 30 gears (display lists) 1.28 and
   1.27 ms, 20 teapots 27.22 and 26.56 ms, 60 indexed face sets 1.37 and 1.49 ms, 3000 points, 200 lines and five
   texts 1.02 and 1.09 ms. 203 scripts of `tests/` and `tests/tutorials` run under `OPENGLCONTEXT_PROFILE=compatibility`
   on offscreen EGL: 162 captures, each pixel-identical to the tree before the seam (two scripts that read
   `GL_LIGHT0` and the pygame font pixel list drew wrong until the light number and the pixel dimensions were
   corrected); the GLUT, wx and WGL scripts cannot run here, so those font verbs are checked against the calls
   they replace and not by a picture.
9. WebGPU pass onto the shared passes where its draws match; what stays separate is listed.
   Landed on branch `wgpu-layers`. The pass's pipelines are made from `render/state.PipelineState`
   (`backends/webgpu/pipelines.py`: `description(state, ...)` makes the device's `PipelineDescription`; a colour mask or
   stencil state raises `DeviceUnavailable`, the device having neither), the shadow depth offset is
   `shadowmath.SHADOW_POLYGON_OFFSET_*` (moved out of `shadowmixin`), and the OIT blends are `render.device.BlendState`s. Model-view and
   normal matrices are the rows of `DrawRecords.of_stack`, so a singular matrix has the engine's normal matrix (its upper 3 by 3) where
   the pass had the identity; `_normals` writes the cross products out, which is 21 microseconds for one matrix and 30 for 150 where
   `np.cross` took 85 for one. The colour, scatter, weighted, pick, depth-reset and shadow passes begin through
   `backends/webgpu/targets.begin_pass` (a `WebGPUTarget` over the device's textures, `DeviceTexture`), and mesh draws record through
   `PassDraws`. What stays in the pass: mesh buffers, textures, bind groups, the uniform bytes, and the passes that draw into a layer or
   level of a texture the pass makes itself (glass, mirrors, generated textures, IBL, bloom), which keep `Frame.render_pass`.
   A WebGPU context's `mainLoop` ended without closing its thread's activation, which left the thread answering `webgpu` to
   later GL tests (`test_draw_records` failed after `test_webgpu_windowsystem`); it closes it now.
   Frame time (Radeon 8060S, RADV, 1280 by 720, 150 spheres and a floor, completion waited for, three alternating runs under the bench lock,
   median of run medians, GL for reference): spheres 1.31 ms before and 1.35 after (GL 2.31), shadows 3.63 and 3.77 (GL 5.88), spheres with
   3000 points, 400 line segments and ten text lines 1.82 and 1.75 (GL 3.97). CPU time of `OnDraw` is 1.18, 2.70 and 1.64 ms before and
   1.21, 2.73 and 1.60 after. A first cut that made each text shape's normal matrix alone and a `np.cross` solve cost 0.4 ms on the third scene.

The WebGPU gaps that remain (vegetation, terrain, particles, volumes, Gaussian splats, the
overlay UI, and the lit shader's local state on lines, points and text) are the nodes whose
draws seams 6 and 7 move behind the device interface. They are not ported to WebGPU one by one
against the GL code: each node's draw is written once against the interface, with a shader for
each backend, and WebGPU gets it from there.

The ES-only platform item (Decision G, and phase 11 below) is the by-product: once `backends/gles`
imports `OpenGL.GLES3` only, an ES-only platform needs no desktop library.

## Layer 2: the render device interface, phases 7 to 9

### Shape

The interface sits at the level every modern API has in common. The scene, the
passes and the materials stay above it and stay API-free.

- **Resources.** Buffer, texture (2D, 3D, cube, array; storage format named by the
  interface, not by a GL enum), sampler.
- **Pipelines.** One immutable object per combination of program, vertex layout,
  primitive topology, blend, depth, stencil, cull and colour formats. GL implements
  a pipeline as a program, a VAO and a state record applied with a redundancy
  filter. The other APIs need the object to exist before the draw.
- **Render passes.** Attachments with load and store actions, replacing
  `glBindFramebuffer` plus `glClear` plus `glInvalidateFramebuffer`. Tiled GPUs
  (Apple, most phones) need the load and store actions to avoid copies.
- **Bindings.** Uniforms, textures and storage buffers grouped into sets bound
  together. Loose `glUniform*` has no counterpart outside GL.
- **Commands.** Draw, draw instanced, draw indirect, dispatch, copy, readback, and
  a timestamp where the device has one.

### Constraints that shape it

- **Python cost.** The towns and hill-runner work found the frame CPU-bound by
  per-shape Python. The interface must not add a call per GL call. A draw is one
  call that takes a prebuilt pipeline and a prebuilt binding set, and
  `passes/glstate.py`, `passes/instancing.py` and `scenegraph/meshpool.py` already
  collapse state and draws this way. Phase 7 reports the per-frame Python call
  count before and after each seam.
- **Uniforms.** The 197 loose `glUniform*` calls in 29 files become uniform-buffer
  blocks (6 files use them today). That change benefits the GL backend too, since
  one buffer update replaces many calls, and it lands first inside phase 7.
- **Clip space and origin.** Metal, Direct3D and WebGPU use clip depth 0 to 1 and a
  top-left framebuffer origin; GL uses -1 to 1 and bottom-left. One projection helper
  and one flip flag carry the difference. Both appear in the shadow and
  reflection passes, which build their own matrices.
- **Features without an equivalent.** WebGPU has no geometry stage, no
  `glPolygonMode`, no point size, no triangle fans and no loose uniforms. The wide-line
  geometry shader (`vrml97_wide_line.geom`) and the multiview geometry stage become
  instanced quads and instanced draws. Gaussian splats' buffer texture becomes a
  storage buffer. Each is in the capability model as a feature the API either
  has or replaces.
- **Binding limits.** WebGPU's default per-stage limit on sampled textures is 16.
  The PBR uber-shader's unit count is measured in phase 7 against that limit
  before the pass is moved.

### Seams, in order of how ready they are

1. `passes/glstate.py`, the context managers that set and restore state, which
   becomes the GL implementation of pipeline state.
2. Texture and buffer upload: `texture.py` (57 calls), `gpuupload.py`,
   `scenegraph/instancedgl.py`, `scenegraph/meshpool.py`.
3. Programs: `passes/shaderpass.py` compile and link, and the uniform blocks above.
4. Render targets: the shadow, reflection, bloom, OIT, IBL and transmission passes,
   which are the most self-contained users of framebuffers.
5. The geometry nodes' draws, 1,333 call sites in 61 files, last, because they go
   through `ArrayGeometry`, `MeshDrawn` and `LevelledMesh`, and moving those three
   moves most of them.

Each seam lands with the GL implementation passing the whole suite and with the
frame-time A/B of phase 6.

### Shaders across APIs

Shaders stay in one source language, GLSL, with the existing `#include` and define
injection. They are not hand-written per API, because 47 compile units written 4
times is 188 files to keep in step. A target is reached by translation:

- GL and ES, text rewrite (above).
- WebGPU, a WGSL source written by hand beside the GLSL (see "Shaders: two hand-written
  sources"). Metal and Direct3D 12 are reached through wgpu, which translates WGSL with
  naga.

The `layout(location = N)` attribute numbering in `scenegraph/vertexsemantics.py`
is the vertex-layout contract the pipeline objects reuse.

### WebGPU through wgpu, phase 8

wgpu is the Rust WebGPU implementation Firefox uses for its own WebGPU. It
reaches Vulkan, Metal and Direct3D 12 from one code base, and has an OpenGL ES
backend of its own for machines without those. wgpu-native exposes it through a C
API, and `wgpu` on PyPI (wgpu-py, pygfx) binds that API and bundles the binaries
in its wheels. The project is MIT licensed. Using it adds Metal and Direct3D 12
to the engine without writing either, and it adds one runtime dependency, which
stays optional in the way `opengl_basisu` and Qt are.

Measured 2026-11-21 in this container (wgpu 0.33.0, Mesa 25.2.8):

- wgpu enumerates three adapters: the Radeon 8060S over Vulkan (RADV, Vulkan 1.4.318),
  llvmpipe over Vulkan (lavapipe), and the Radeon through wgpu's own OpenGL backend.
- A WGSL compute shader runs on the RADV device and returns the expected values.
- `create_shader_module` accepts GLSL 450 when the module's label names the stage
  (`'compute'`, `'vertex'`, `'fragment'`). A GLSL 450 compute shader with a storage
  buffer returns the same values.
- The engine's shaders with the header rewritten to `#version 450` fail in naga's GLSL
  front end. `vrml97_unlit.vert`, `vrml97_unlit.frag` and `pbr.frag` fail on loose
  uniforms ("uniform/buffer blocks require layout(binding=X)"). `pbr.vert` and
  `shadow_depth.vert` fail on a variable qualifier naga does not implement. Moving the
  uniforms into blocks, planned in phase 7, is therefore required for this route and
  not only an improvement for GL.

Still open: how wgpu-py presents into a GLFW or Qt window (`rendercanvas` is its
canvas layer and installs with it), and its threading rules against the engine's
background upload thread. Spike S3 answers those.

### Native APIs, phase 9

Metal and Direct3D 12 are not implemented directly: wgpu reaches both. A native Vulkan
backend is the one candidate, a decision after phase 8 reports: its frame time against
the WebGPU backend (wgpu already runs on Vulkan) on the hill-runner scene, the Python
bindings available for Vulkan, and which features users need that WebGPU does not expose.
The interface from phase 7 is the same one.

## Shaders: two hand-written sources, decided 2026-11-21

The engine keeps `OpenGLContext/shaders/*.vert|frag|glsl` for GL and GLES (through
`ShaderDialect`) and `shaders/*.wgsl` for WebGPU, each written and edited by hand. A
single Vulkan-flavoured GLSL source with SPIR-V compiled from it was considered and not
taken: the second copy would exist anyway as a generated translation, with a toolchain
(glslang or shaderc, naga's SPIR-V support, a sampler-pairing pass for GL) between the
author and what runs, and a WGSL error would point into generated text. The shaders change
rarely, so keeping two readable sources in step costs less than that.

Drift between the two is held by the parity scenes in `tests/unit/backends/webgpu/test_webgpu_parity.py`:
the same scene on GL and WebGPU, largest channel difference 1 of 255. A change to the
lighting model, a material channel or a display step in either shader needs a scene that
exercises it and a matching change in the other.

Open item that stands on its own: uniform blocks in the GLSL. The PBR path already keeps
lights, materials and shadows in blocks; moving the remaining loose uniforms of the engine's
programs into std140 blocks makes them one upload each instead of a `glUniform` call per
value, and brings the two shader models closer in layout. Take it per program with a frame
time measured before and after, on the real GPU under the bench lock. `layout(binding = n)`
is not available at the GL 3.3 and ES 3.0 floor, so bindings are set after link
(`glUniformBlockBinding`).

## A GLES-only backend, phase 11 (goal, 2026-11-21)

Direction from the maintainer: after the multi-backend work, make a clean GLES-only
backend. A device that has a desktop OpenGL implementation does not need the ES one; the
point is the platforms that only have ES (ANGLE on Windows, Android, an embedded Linux with
no libGL). On those the engine must run with no desktop `OpenGL.GL` library loaded.

This replaces the shortcut recorded under Decision G, where `api='gles'` sends ES calls
through the desktop `OpenGL.GL` module and relies on Mesa's dispatch to reach the current
ES context.

Shape of the work:

- A process that makes ES contexts imports no desktop module and maps no desktop library.
  `backends/gles` imports `OpenGL.GLES3` only, `backends/common` imports the binding a backend
  hands it, and an engine module reached on the ES path imports no `OpenGL.GL`, `OpenGL.GLU` or
  `OpenGL.GLUT`. A desktop-only call written in an ES code path is an import error, not a run-time
  `GL_INVALID_ENUM`.
- `OpenGLContext.testing.desktopgl` is the guard that shows it (`docs/testing.rst`): a finder that
  refuses the desktop modules and records each refusal, `run_without_desktop_gl` for a child process
  that installs it before the first engine import, and the `no_desktop_gl` fixture and marker and
  `--forbid-desktop-gl` for pytest.
- Spike S1 on ANGLE settles whether an ES-only PyOpenGL platform runs the engine's ES call surface
  through the ES library.
- Not in scope: any change for desktop GL contexts, which stay on `OpenGL.GL`.

### Status (2026-11-22)

Done, and checked on Linux with Mesa llvmpipe through EGL surfaceless:

- `tests/unit/backends/test_gles_without_desktop_gl.py` runs a child process that installs the guard before
  importing OpenGLContext, makes an ES context, and draws 34 scenes (the 21 parity scenes, transmission,
  a glTF load, splat terrain with and without tree canopy, instanced cards, clumps and tree meshes, a
  particle emitter, X3D particle systems of quads and points, three overlay scenes), picks, checks that a settled frame makes no GL objects, uploads or compiles, and
  reads `/proc/self/maps` for `libGL.so` and `libOpenGL.so`. It asserts that no desktop module was
  imported, caught or not, and that neither library is mapped. `libGLX` is mapped by PyOpenGL's Linux
  platform when it asks which context is current; it is the X11 window-system library.
- What the guard found in the engine: `scenegraph/imagetexture.py` imported `OpenGL.GL` and
  `OpenGL.GLU` by star import, which every scenegraph node reaches through `basenodes`, and set four
  texture parameters through desktop calls. The node's filter fields are now
  `sampler.LegacyFilter` values (the numbers of the GL constants), the node sets a
  `SamplerDescription` through `gpu.set_sampling`, and the fixed-function clamp is a `Compat` verb
  (`set_texture_clamp`). A texture remembers the description it was given (`Texture.sampling`), so a
  frame that changed nothing makes no call. `backends/gles/resources.py` names its context to PyOpenGL
  with `dispatch.make_current(handle, api='GLES3')`.
- What it found in PyOpenGL (`pyopengl` develop, `f96bf753` "OpenGL ES programs load no desktop GL" and
  `6f670efd` "GL_KHR_debug error checking for OpenGL ES contexts", with tests in
  `tests/gles/test_no_desktop_gl.py` and `tests/gles/test_es_debug_output.py`): importing `OpenGL.GLES2`
  loaded `OpenGL.raw.GL.VERSION.GL_1_1` through `OpenGL.arrays` and `OpenGL.images`; the C dispatch layer
  offered `GL_KHR_debug` through `OpenGL.GL` at the first entry point of any API and at every
  `make_current`; the C layer sent `GL_PACK_SWAP_BYTES` and the rank packing before every ES image
  transfer; a `glGet` whose size is another query asked `OpenGL.GL.glGetIntegerv`; and
  `OpenGL.extensions.hasGLExtension` and the ES `glInit...` functions read the version and extensions
  through the desktop `glGetString`. An ES context is now offered `GL_KHR_debug` error checking through the
  ES entry points. The desktop-on-ES workaround that sent no byte-order state to an ES context is removed
  with the cause it worked around.
- The ES run of the render, backend, ES, glTF, text, font, glyph, UI, overlay and HUD test files (242
  files) with `--forbid-desktop-gl`: 4,108 passed, 472 skipped as desktop tests, 24 failed. Twelve of the
  failures are the video and real-GPU cases (`test_movietexture` 11, `test_gltf_texture_video` 1). The other
  twelve were desktop tests the plugin did not yet recognise (the Tk and GLUT window systems, the default
  backend of a thread, an ES test that read pixels through `OpenGL.GL`, three context-resource tests, which
  failed on desktop too); the plugin skips the first kind and the tests are fixed. The 382 refusals that came
  from making the desktop backend are tests of that backend.
- Cost: CPU time of `OnDraw` on llvmpipe, 1280 by 720, desktop GL, three alternating runs of the tree before
  and after: 150 spheres 9.07 and 9.11 ms (median of three), 500 shapes 19.66 and 19.35 ms, 1500 spheres
  45.70 and 44.98 ms, measured while a test run shared the machine.

Not checked here, and how to check it:

- ANGLE on Windows (S1). Install ANGLE's `libEGL.dll` and `libGLESv2.dll`, set `PYOPENGL_ANGLE_PATH` to
  their directory and run `test_gles_without_desktop_gl.py` with `PYOPENGL_PLATFORM=angle`. The test starts its
  child with `run_without_desktop_gl`, which takes `environment=` for the platform and window system
  (`PYOPENGL_PLATFORM=angle`, `OPENGLCONTEXT_TEST_WINDOWING=egl`). The engine's `egl` window system opens a
  display with `eglGetPlatformDisplayEXT(EGL_PLATFORM_DEVICE_EXT, ...)` on a device from `eglQueryDevicesEXT`;
  ANGLE may not offer that pair, in which case the window system needs a display from `eglGetPlatformDisplay`
  with `EGL_PLATFORM_ANGLE_ANGLE`, which is the first thing the spike answers. The `angle` platform's `GL` is
  `None`, so a stray `OpenGL.GL` call raises `NullFunctionError` there.
- Android. The same child with Python built for Android, `PYOPENGL_PLATFORM=egl` and the system
  `libEGL.so` and `libGLESv2.so`. Android's EGL has no device platform either, so the display question
  above applies, and the surface is a pbuffer or an `ANativeWindow`.
- A GPU driver other than llvmpipe. The ES run used the software rasteriser; the Radeon 8060S was not used
  for ES here (the protocol forbids windows on the user's display and the bench lock was not taken).
- `PyOpenGL_accelerate` has to be rebuilt from the same source for the C layer's ES image and glGet
  fixes; an older build passes no API to the Python side and keeps the desktop behaviour for ES entry
  points.

## Why WebGPU frames are shorter than GL frames (measured 2026-11-22)

Radeon 8060S, 1280 by 720, 150 spheres and a floor, offscreen, under the bench lock. CPU is the time `OnDraw`
takes to return; wait is the time the GPU takes after that. Medians of three runs of each state, alternated
with the others. Branch `gl-frame-cost`, cut from `rendering-backends` at bb26ff33.

The sections after it (the per-shape draw cost, the GL shadow wait and the moving camera, the non-mesh shapes, and the material pool and the moving camera) carry the later measurements.

The first measurement put engine GL at 2.0 to 3.0 times WebGPU on Vulkan in CPU and 2.6 to 5.4 times in wait, and wgpu's
own OpenGL backend within 13 to 22 per cent of Vulkan, so the gap was in the engine's GL passes and not in the API. A GL frame
made 25 to 111 GL calls costing 0.02 to 0.09 ms; everything else was Python between them: about 15,000 calls a frame for
150 shapes, each of them asking a shape something it had been asked the frame before.

### What was found, in the order it was removed

Each is one commit with its own tests. The numbers are CPU and wait for a still camera, one cell for each scene, no shadows,
sun shadow, points lines and text, bloom.

| State | no shadows | sun shadow | points, lines, text | bloom |
|---|---|---|---|---|
| before | 1.65, 0.48 | 4.25, 2.10 | 2.61, 1.03 | 2.05, 1.30 |
| walk: a still scene validates no entry | 1.21, 0.28 | 3.43, 1.79 | 1.92, 1.19 | 1.49, 0.86 |
| instanced groups: matrices and material array | 1.12, 0.50 | 3.44, 2.01 | 1.85, 0.67 | 1.44, 0.87 |
| overlay: nothing shown measures no font | 1.09, 0.41 | 3.23, 1.80 | 1.92, 1.17 | 1.38, 0.85 |
| records: a still view reads what it made | 0.67, 0.19 | 3.01, 2.02 | 1.84, 0.63 | 0.85, 0.33 |
| shadows: a still view draws no cascade | 0.66, 0.20 | 0.85, 0.27 | 1.86, 0.81 | 0.87, 0.51 |
| records: shapes sorted by the view | 0.66, 0.18 | 0.85, 0.29 | 1.29, 0.36 | 0.90, 0.34 |
| shadows: a moving camera over still casters | 0.68, 0.19 | 1.07, 0.37 | 1.32, 0.78 | 0.88, 0.55 |
| records: a moving view, from columns of the walk | 0.67, 0.19 | 0.83, 0.24 | 1.33, 0.67 | 0.89, 0.73 |
| text: pixels_per_unit | 0.68, 0.20 | 0.84, 0.46 | 1.25, 0.29 | 0.87, 0.32 |
| options: instancing read once | 0.65, 0.19 | 0.86, 0.41 | 1.28, 0.57 | 0.85, 0.58 |
| WebGPU on Vulkan | 0.79, 0.16 | 1.63, 0.42 | 1.08, 0.17 | 1.09, 0.33 |
| WebGPU on OpenGL | 0.94, 0.27 | 2.45, 1.52 | 1.26, 0.28 | 1.42, 0.50 |

The wait varies by 0.2 to 0.4 ms from one process to the next in the scenes with many calls (the three runs of
points, lines and text waited 0.35, 0.57 and 0.72 ms at the end), so a row's wait is read with that spread.

1. The walk validated every shape every frame. `_walkPaths` asked each of 151 paths for its state, its volume and the
   volume's corners (`AABoundingBox.getPoints` worked out two tuples of numpy scalars to answer), 0.25 ms of a 1.6 ms frame,
   and `greatestDepth` asked every record for its corners again, 0.19 ms. The walk now compares two lists by identity (each path's
   matrix holder against the matrix its entry was made from) while `shapestate.generation()` is the value it was made at, and
   bounding volumes move the generation when they are cleared or a field of a box is set. `GatheredPaths.unbounded` answers `greatestDepth`.
   Share of the gap: 44 per cent of no shadows, 24 of sun shadow, 52 of points lines and text, 47 of bloom.
2. Instanced groups stacked a matrix per record through `np.asarray` and `record_placements` (450 calls a frame) and packed
   and compared their material array every frame. Records whose nodes stand for no placement set are stacked in one call, and the
   packed array is kept on the group with the stamp of its table. 9 per cent of no shadows.
3. The overlay measured its font and laid out its layers in a frame with nothing on it (0.11 ms). 3 per cent.
4. The records. `renderSet` asked each shape for its sort key, built a tuple and sorted; `opaqueDrawOrder` read each record's
   appearance twice and compared keys through a lambda; `transmissiveRecords`, `scatterRecords`, the winding of each matrix and the instance
   grouping's node list were each made from the records again. A record set is answered again while the walk, the view matrix, the frustum
   planes, the layer mask, the projection and the viewport are the same, and keeps what the stages make from it (`RenderSet.derive`). Shapes
   whose key a state holds are keyed from the walk (`PLAIN_SORT_KEY`, and `BY_VIEW` for blended and soft-edged shapes, whose key is
   made from their fields and the view). 42 per cent of no shadows, 6 of sun shadow, 44 of bloom, and with the by-view keys 43 of points lines and text.
5. The shadow pass fitted two cascades, culled the casters and drew both cascades into the maps every frame, a still one included
   (1.9 ms of 4.3), and made 3 `glGetIntegerv` and 3 `glBufferData` calls a frame. A directional light now answers the same binding while its
   light, the camera, the occluder points, the caster signature and the settings are as the frame before left them, and the layers are intact. The
   still frame makes 32 GL calls instead of 69. 64 per cent of the gap of sun shadow. The `shadowFarInterval` tests, which counted a still
   view's cascades, move the camera a little each frame.
6. A moving camera. The fit, the cull and the cascades' reach worked out per-caster lists each frame; `look_at_matrix`,
   `frustum_corners_world` and `_extend_near_for_casters` made 20 to 40 numpy calls on three-vectors; the opaque order, the classifiers and the frustum
   test read every record. They read arrays kept with the caster pool and columns kept with the walk (`_casterBoxes`, `_casterCorners`, `RenderSet.rows`, `blended`, `depths`).
7. `pbrpass.instancing_is_enabled` read `os.environ` each call, `renderoptions.definition` imported a module each call and
   `pillowtext.pixels_per_unit` made four numpy products: 0.07 ms.

### Camera that moves every frame

A moving camera leaves the maps, the records and the order to be made again. CPU and wait:

| Scene | before | now | WebGPU on Vulkan | WebGPU on OpenGL |
|---|---|---|---|---|
| no shadows | 1.40, 0.30 | 0.90, 0.27 | 0.80, 0.18 | 1.24, 0.22 |
| sun shadow | 3.93, 2.01 | 2.24, 1.87 | 1.63, 0.86 | 1.94, 1.57 |
| points, lines, text | 2.32, 1.13 | 1.65, 0.83 | 1.07, 0.18 | 1.21, 0.31 |
| bloom | 1.69, 0.55 | 1.10, 0.49 | 1.14, 0.37 | 1.27, 0.36 |

### Against the target of 20 per cent

A still camera: CPU is within 20 per cent of WebGPU on Vulkan in every scene (0.82, 0.53, 1.19 and 0.78 times). Wait is within
20 per cent in no shadows (0.19 against 0.16) and sun shadow (0.41 against 0.42); it is 3.4 times in points lines and text and 1.8 times in bloom
at the medians; the least waits seen in separate runs, 0.23 and 0.29 ms, are 1.4 and 0.9 times.

A moving camera: no shadows 1.13 times and bloom 0.96 times in CPU; sun shadow 1.37 times and points lines and text 1.54 times.

What is left, and why:

- Mesa's threaded GL dispatch is not the cause of the wait: with `mesa_glthread=false` no shadows, sun shadow, points lines and
  text and bloom waited 0.18, 0.27 to 0.29, 0.23 to 0.88 and 0.29 to 0.61 ms against 0.19 to 0.20, 0.25 to 0.45, 0.28 to 0.79 and 0.34 to 0.40 with it. The GPU time of the
  frame is 0.10, 0.14 and 0.20 ms for the plain scene, points lines and text, and bloom by GL timer queries and 0.09, 0.10 and 0.26 ms
  by WebGPU timestamps on Vulkan.
- A moving camera over shadows waits 1.6 to 2.5 ms on GL, 1.1 to 1.6 ms through wgpu's OpenGL backend (the same driver, none of the engine's code) and 0.4 to 0.9 ms on
  Vulkan. GL timer queries give 0.27 ms for the two depth passes and 0.5 to 0.6 ms for the lit pass reading the maps, against 0.23 ms for all of
  WebGPU's frame by timestamps. A 32-bit float depth array changed neither figure. A still camera skips the passes and the wait is
  0.41 ms. The engine's two cascades at 2048 by 2048 and the 3 by 3 taps are those of the WGSL.
- A shape drawn alone costs 5 to 6 microseconds of Python and is drawn from a record (the next section).

### Decisions for the maintainer

- A directional light's cascades are not drawn in a frame whose inputs are those of the frame before. The picture is the same (the
  tests draw both and compare), and `shadowFarInterval` now matters only for a view that moves.
- `OPENGLCONTEXT_INSTANCING` is read once for the PBR pass, as it already was for the VRML97 pass and as the other start-up switches are.
- No shadow filter, resolution or cascade count was changed.

### Per-shape draw cost (branch `gl-shape-draw`, cut from `rendering-backends` at 0c3999eb, 2026-11-22)

The rule is that 30 per cent over WebGPU is extreme and 300 per cent is a blocker. A shape drawn alone cost 54 microseconds of Python, 5 to 8
times WebGPU's, and 150, 500 and 1500 of them took 8.2, 30.6 and 91.9 ms. Measured by wall-clock wrappers (cProfile's own overhead moves the
shares), `Shape.Render` was 45 microseconds of those 54, and everything else a frame does for 151 shapes was 7.5. The GL calls were cheap
(a `glBindBufferBase` or a matrix upload takes 0.04 to 0.12 microseconds through this binding, and replaying the 1083 calls of the frame
takes 0.10 ms): the cost was the questions the draw asked of the scene, 607 Python calls a shape, 100 of them `getattr`. Each was one of
`configure_appearance` (17 microseconds: the material, its block, its maps, slots, alpha, mapping), the geometry's render (14: the level of detail
by a NumPy norm, the mesh key, the cull state, the skin, vertex colour and fog switches), the fill style, the texture mapping, the solid colour
and the per-shape calls of the pass (`set_matrices`, zones, light grid, planar reflection, shape id).

Causes, in the order they were removed; each is a commit with tests. CPU and wait in ms, median of three alternated runs under the bench lock,
1280 by 720, instancing off, spheres of 0.4 radius on a grid under a sun with a floor; WebGPU on Vulkan is the figure measured with the
before column, and does not change.

1. A shape that is one mesh is drawn from a record (`passes/shapedraw.py`). A `ShapeDraw` holds the shape's look (material, mapping, alpha,
   fill, maps), its fit to each lit program variant (maps on units, `materialTextures`, slots), and a piece for each level of detail (mesh, vertex
   array, draw call), in the context's cache, watched through `shapestate`. A draw compares a `DrawState` (interned, compared with `is`), the material
   block, the maps' texture names per unit, the vertex array and the cull state with the draw before, writes the two matrices from the run's
   `DrawRecords`, and draws. The level of detail of a run is one NumPy call and the winding another. Python calls a shape 607 to 92, GL calls
   7.17 to 5.19. 85 to 90 per cent of the gap.
2. The shapes drawn alone were ordered by program with `opaqueDrawOrder` every frame, 12 calls a shape. The walk holds the parts of the lit program each
   path needs and one `lexsort` orders by group, program and depth; the order is kept with the record set. 92 to 57 calls a shape, 20 to 25 per cent of what
   remained.
3. The shared shadow depth array had 16 layers (4 lights of 4 cascades). It holds the layers the casting lights use, 2 for a sun with two cascades:
   the depth passes take 0.18 ms of GPU time where they took 0.28.
4. A moving camera asked each shape whether it casts and stacked each instance group's world matrices per cascade; both are kept (the walk's column, the group).
   `_renderDepthGroup` 128 to 82 microseconds, `_visibleCasters` 63 to 43.
5. A shape that draws itself (text) is set up from its record: 213 to 163 microseconds a line (cProfile).

| Scene (GL CPU, wait) | before | 1 records | 2 ordering | now | WebGPU Vulkan | CPU now / WebGPU |
|---|---|---|---|---|---|---|
| 150 spheres, still | 7.88, 0.59 | 1.45, 0.48 | 1.19, 0.30 | 1.20, 0.28 | 1.48, 0.18 | 0.81 |
| 150 spheres, moving | 8.02, 0.72 | 1.62, 0.18 | 1.40, 0.27 | 1.41, 0.57 | 1.50, 0.21 | 0.94 |
| 500 spheres, still | 24.74, 0.51 | 3.79, 0.48 | 2.80, 0.51 | 2.80, 0.30 | 3.84, 0.65 | 0.73 |
| 500 spheres, moving | 24.81, 0.55 | 4.22, 0.48 | 3.50, 0.46 | 3.35, 0.43 | 3.78, 0.65 | 0.89 |
| 1500 spheres, still | 81.93, 0.53 | 10.56, 0.16 | 7.21, 0.16 | 7.47, 0.14 | 11.19, 0.86 | 0.67 |
| 1500 spheres, moving | 83.12, 0.50 | 11.66, 0.26 | 8.54, 0.18 | 8.39, 0.17 | 11.24, 1.05 | 0.75 |
| 500 boxes, still | 20.30, 0.52 | 3.61, 0.56 | 2.69, 0.33 | 2.68, 0.46 | 3.78, 0.54 | 0.71 |
| 500 boxes, moving | 20.20, 0.53 | 3.95, 0.45 | 3.13, 0.57 | 3.15, 0.42 | 3.79, 0.59 | 0.83 |
| 1500 boxes, still | 65.85, 0.53 | 9.91, 0.22 | 6.76, 0.15 | 6.96, 0.14 | 11.11, 0.61 | 0.63 |
| 1500 boxes, moving | 68.36, 0.53 | 11.00, 0.23 | 8.23, 0.25 | 8.10, 0.18 | 11.25, 0.76 | 0.72 |
| 500 meshes of their own, still | 20.25, 0.66 | 3.73, 0.44 | 2.73, 0.57 | 2.76, 0.54 | 4.72, 0.48 | 0.58 |
| 500 meshes of their own, moving | 20.37, 0.55 | 4.01, 0.47 | 3.20, 0.49 | 3.23, 0.52 | 4.71, 0.47 | 0.69 |
| 1500 meshes of their own, still | 65.70, 0.64 | 9.99, 0.21 | 6.83, 0.17 | 7.03, 0.19 | 14.97, 0.99 | 0.47 |
| 1500 meshes of their own, moving | 68.46, 0.53 | 10.93, 0.23 | 8.09, 0.21 | 8.20, 0.20 | 14.80, 0.93 | 0.55 |
| 500 extrusions, still | 19.69, 0.55 | 3.66, 0.41 | 2.87, 0.49 | 2.72, 0.34 | 4.70, 0.57 | 0.58 |
| 500 extrusions, moving | 19.94, 0.67 | 4.00, 0.55 | 3.31, 0.51 | 3.31, 0.43 | 4.64, 0.78 | 0.71 |

The meshes of their own are indexed face sets of 56 vertices with their own arrays, and the extrusions are generated with their own cross sections.
Boxes and spheres were measured at 150 as well (box 6.41 to 1.15 still, 6.50 to 1.37 moving; own meshes 6.46 to 1.18 and 6.65 to 1.36).

The four scenes of the earlier tables, GL before and now with WebGPU on Vulkan (CPU, wait), instancing on:

| Scene | before still | now still | WebGPU still | before moving | now moving | WebGPU moving |
|---|---|---|---|---|---|---|
| no shadows | 0.65, 0.18 | 0.64, 0.19 | 0.79, 0.17 | 0.86, 0.26 | 0.84, 0.23 | 0.78, 0.18 |
| sun shadow | 0.82, 0.31 | 0.80, 0.49 | 1.57, 0.88 | 2.67, 1.39 | 1.85, 1.58 | 1.56, 0.44 |
| points, lines, text | 1.23, 0.32 | 1.19, 0.42 | 1.05, 0.19 | 1.54, 0.80 | 1.49, 0.56 | 1.05, 0.19 |
| bloom | 0.84, 0.51 | 0.83, 0.37 | 1.11, 0.36 | 1.05, 0.50 | 1.03, 0.59 | 1.07, 0.38 |

CPU now against WebGPU is 0.81, 0.51, 1.13 and 0.75 with a still camera and 1.08, 1.19, 1.42 and 0.96 with a moving one. The waits vary by
0.3 to 0.5 ms from process to process (six alternated runs of the sun shadow with a moving camera before and now waited 1.78 and 1.77).

Python calls a frame for 150 spheres alone, cProfile, 40 frames: 91,731 before and 10,269 now. Before, the largest `tottime` entries were `getattr`
(1777 microseconds a frame, 15,464 calls), `dict.get` (945, 9056 calls), `configure_appearance` (729 and 9443 cumulative), `bind_pbr_textures`
(679) and `_uniform_unchanged` (643, 2649 calls). Now they are `plan_run` (297, 776 cumulative), `draw_planned` (285, 1123 cumulative),
`dict.get` (197), `bind_look` (125) and `draw_elements` (117).

What is left:

- Text in a frame with a moving camera. Five lines of text cost 0.30 ms of the 1.49 ms of "points, lines, text" (CPU 1.42 times WebGPU's 1.05): each lays
  itself out and draws through the coverage texture (`pillowfont.render`, 60 microseconds a line after its set-up). The camera moves the
  walk's culling, 0.22 ms where a still camera's is 0.05.
- The sun shadow with a moving camera is 1.19 times WebGPU in CPU (1.85 against 1.56) and waits 1.6 to 1.8 ms against 0.4 to 0.9. Of the 1.8 ms
  wrapped by wall clock, 0.82 is `renderShadowMaps` (depth passes 0.18, per-cascade casters 0.12, culls 0.07, visible casters 0.04, the rest the cascade fits and map passes), 0.35 the
  instanced lit draw and 0.21 `setupViewLighting`.
  The GPU timer puts a lit pass that reads maps drawn that frame at 0.65 to 0.88 ms against 0.16 for one that reads unchanged maps,
  and the frame's GPU time at 1.2 to 1.5 ms against 0.23 by WebGPU's timestamps. A micro-benchmark of one 2048 by 2048 depth array in a context of its own
  (`D24`, `D32F` and `D16` alike) takes 0.088 ms to draw one sphere into 2 layers and 0.04 to sample them; two separate 2D depth textures take
  0.013 and 0.024. The array pays a full memory clear for each layer (0.033 ms, with no fast clear) and cost grows with the layers it holds (16 layers
  0.20 and 0.11). The shader reads cascades through one `sampler2DArrayShadow` to keep texture units; reading them as one `sampler2DShadow` each
  would need a unit for each cascade and a change to `_shadow_inc.glsl`, which is the maintainer's decision.
- A moving camera still makes a record set, a plan list (`plan_run`, 2 microseconds a shape) and a `DrawRecords` for each frame. A still camera
  keeps the record set but not the plan list, which is made again each frame.

Not changed: no shadow filter, resolution, cascade count or depth format. The per-draw uniform block (one buffer of draw records bound once, a record chosen
by a uniform index) was not built: the matrices and the material block make 4 of a draw's 5 GL calls and the calls cost 0.04 to 0.12 microseconds
each, so the block would remove calls that take a tenth of a microsecond and add a buffer fill. The GL calls of 150 spheres are 784 a frame.

### GL calls a frame, still camera

| Scene | before | now |
|---|---|---|
| no shadows | 25 | 25 |
| sun shadow | 69 | 32 |
| points, lines, text | 75 | 75 |
| bloom | 111 | 111 |

The calls cost 0.02 to 0.05 ms a frame in this binding.

### Other scenes, GL, no shadows, CPU and wait (before, now; WebGPU on Vulkan), still and moving camera

| Shapes | Instanced, still | Instanced, moving | Alone, still | Alone, moving |
|---|---|---|---|---|
| 150 | 1.84, 0.39 to 0.93, 0.16 (0.79, 0.12) | 1.85, 0.40 to 1.17, 0.16 | 9.30, 0.65 to 8.17, 0.65 (1.51, 0.46) | 8.71, 0.78 to 8.72, 0.69 |
| 500 | 4.72, 0.93 to 1.59, 0.52 (1.43, 0.15) | 5.30, 0.94 to 2.44, 0.94 | 32.40, 0.62 to 30.60, 0.58 (3.80, 0.68) | 33.28, 0.61 to 30.63, 0.65 |
| 1500 | 14.32, 1.76 to 3.75, 1.80 (3.93, 1.01) | 14.83, 1.95 to 5.06, 1.72 | 104.11, 0.50 to 91.89, 0.45 (13.81, 0.89) | 105.79, 0.49 to 92.24, 0.58 |

Crowd of skinned figures on GL (57 joints, 4096 vertices, 640 by 360, `tests/helpers/_crowd_api_perf_harness.py`, `Crowd.update` plus the draw to the end of the
GPU's work, median of three alternating runs of 60 frames), update + draw in ms, before to now: 100 figures posed on the processor 10.3 to 6.0, on the GPU 6.6 to 2.3;
1000 figures posed on the processor 51.9 to 30.9, on the GPU 26.6 to 12.1. The terrain, vegetation and particle scenes were not run again; the code they draw through that
changed is the walk, the record set and `instance_matrices`.

### GL shadow wait and the moving camera (branch `gl-shadow-wait`, cut from `rendering-backends` at e0e9768d, 2026-11-23)

The rule is that 30 per cent over WebGPU is extreme and 300 per cent is a blocker. The remaining gaps were the sun shadow with a moving camera
(wait 1.6 to 1.8 ms against 0.4 to 0.9), the points, lines and text scene (CPU 1.4 times WebGPU's with a moving camera) and the moving-camera
frame that rebuilds its record set, plan list and `DrawRecords`.

What was found, in the order it was measured:

1. The GPU's clock decides the wait. `pp_dpm_sclk` reads 600 MHz in some processes and 740 to 840 MHz in others, with the same code and the same
   quiet GPU, and a frame that takes 0.41 ms of GPU time in the second takes 1.0 to 1.3 ms in the first. WebGPU's whole frame by timestamps is
   0.265 ms in the faster mode and 0.78 ms in the slower. A comparison of GL and WebGPU is read within one mode: 1.55 times in the faster, 1.3 to 1.6
   in the slower. A wait is read as the minimum and the median of at least five alternated processes, which is what the tables below hold. The clock
   also changes inside a process: the 90th percentile of a frame is 2 to 3 times its 10th.
2. The two depth passes of a moving camera took 0.626 ms of GPU time and the lit pass 0.62 (GL timestamps between the stages, 300 frames in
   each of 8 alternated processes). With the layers cleared one at a time the second cascade's draw took 0.41 ms and the first 0.13, and 2
   instances still took 0.26 ms of its pass, so the cost was the second pass on the texture and not its geometry. A depth clamp, a polygon offset,
   the instance buffer's hint, `glBufferSubData` in place of `glBufferData` and a skipped instance upload each left it as slow, the pass time followed the shadow
   resolution (512 to 4096) and `AMD_DEBUG=nohyperz` made both passes slow.
3. The storage and clear alternatives, measured in one process with the variants taking turns (`micro2`: two depth passes of 150 instanced spheres
   and a floor at 2048 by 2048, then a 1280 by 720 pass of 9 PCF taps over both layers, GL timestamps, medians of 300 rounds; the depth passes took
   0.422 to 0.435 ms in every variant, so the sampling pass is what differs):

   | Storage and clear | sampling pass |
   |---|---|
   | array of 2 layers, D24, each layer cleared with `glClearBufferfv` (before) | 0.207 to 0.227 |
   | the same with `glClear`, a quad at depth 1, `glClearTexSubImage` or `glInvalidateFramebuffer` then clear | 0.231, 0.179, 0.166, 0.180 |
   | array, D32F | 0.162 |
   | array of 2, 4 or 16 layers, one clear of the whole array, each layer then drawn with its contents kept | 0.053 to 0.067 |
   | array of 4 layers, each of 2 cleared alone | 0.251 |
   | two 2D textures, D24 or D32F | 0.055 to 0.068 |
   | one 4096 by 2048 atlas, one clear, a viewport for each cascade | 0.069 |

   A depth texture cleared as a whole is sampled at a quarter of the cost of one whose layers were cleared one at a time, and the format, the
   array and the atlas make no further difference. `AMD_DEBUG=tex` reports `tc_compatible_htile=0` for every one of these textures (D24, D32F,
   array and 2D), which is why a sampled depth texture is expanded before the lit pass whichever way it was cleared. No call made a texture parameter
   in a frame (`glTexParameteri`), so that alternative has nothing to remove.
4. Landed: the only light drawing into the shared array clears every layer in one `glClearBufferfv` on an attachment of the whole array
   (`ALL_LAYERS`, `glFramebufferTexture`, the `framebuffer_texture` feature) and draws each layer with its contents kept. The array's layers
   hold nothing afterwards, so two casting lights, kept far cascades (`shadowFarInterval` above 1) and OpenGL ES 3.0 and 3.1 (which have no
   `glFramebufferTexture`) clear each layer as it is drawn, as before. The picture is the per-layer picture to the last bit
   (`tests/unit/passes/test_shadow_clear.py`, one light and two). One texture for each cascade (`sampler2DShadow` for each) and the atlas were not built:
   they read as fast as the whole clear, and need a change to `_shadow_inc.glsl`, a texture unit for each map and for each raw PCSS view (ES 3.0 has
   units 4 and 5 for the shadow maps and cubes 6 to 9 beyond them), and the atlas lets the taps at a cascade's edge read its neighbour where the border
   colour answered. That is the maintainer's decision, which would also serve the two-light case.

   | GL timestamps, sun shadow, moving camera, 8 alternated processes | before | now |
   |---|---|---|
   | depth passes | 0.626 | 0.359 |
   | lit pass | 0.621 | 0.714 |
   | the two | 1.246 (least 1.140) | 1.073 (least 1.011) |

   In the faster clock mode, in a hand-made version of the same change, the depth passes took 0.07 and the lit pass 0.15 against 0.19 each. The lit
   pass took 0.16 with maps unchanged since the frame before, 0.63 with the same code and `shadowCount` set to 0 (the program does not sample, and the
   textures are bound), and 0.126 in the scene with no shadows, so the cost is in drawing with a texture the passes before it wrote, which is
   consistent with the depth expansion of item 3 and was not measured further.
5. A moving camera. The by-view sort key of a blended shape is `-` the window depth of its origin, worked out from its *world* matrix and the
   projection, so it does not move with the camera: the walk keeps each key for the projection and viewport it was made for, and a camera that moves
   asks no shape (`Shape.sortKey` made 5 calls and 0.10 ms of a frame by cProfile in the points, lines and text scene). `renderSet` makes its
   records, columns and sort from lists in one pass, the blended run draws from one `DrawRecords` (the opaque run already did), and a text reads its
   size on screen from a product over the run (`pillowtext.pixels_per_unit_stack`, 15 microseconds for 8 rows against 9 for each of 5 texts).
   `renderSet` 162 to 117 microseconds and `prepareViews` 210 to 160 (wall clock).
6. `compat.push_matrix` (the flaky `test_a_full_stack_saves_the_matrix_in_the_token`): a push onto a full stack is reported by a later call as often as
   by the push, so the test failed in 1 of 8 to 1 of 5 contexts with `None` for the token and a stale `GL_STACK_OVERFLOW` for the next call. It reads
   the stack's depth and maximum before pushing. The test runs in 30 contexts and for the projection and texture stacks.

CPU and wait in ms, 1280 by 720, median and least of 7 alternated processes under the bench lock; GL before is `e0e9768d`, GL now is
this branch, WebGPU is the Vulkan adapter:

| Scene, camera | GL before | GL now | WebGPU Vulkan | CPU now / WebGPU | wait now / WebGPU (median, least) |
|---|---|---|---|---|---|
| no shadows, still | 0.64, 0.18 (least 0.63, 0.17) | 0.64, 0.18 (0.62, 0.18) | 0.79, 0.16 (0.77, 0.15) | 0.81 | 1.1, 1.2 |
| no shadows, moving | 0.84, 0.23 (0.82, 0.21) | 0.85, 0.31 (0.83, 0.21) | 0.78, 0.18 (0.77, 0.17) | 1.09 | 1.7, 1.2 |
| sun shadow, still | 0.82, 0.26 (0.81, 0.24) | 0.83, 0.27 (0.81, 0.25) | 1.58, 0.67 (1.55, 0.41) | 0.53 | 0.4, 0.6 |
| sun shadow, moving | 1.90, 1.60 (1.83, 1.20) | 1.94, 1.85 (1.84, 1.38) | 1.57, 0.70 (1.54, 0.41) | 1.24 | 2.6, 3.4 |
| points, lines, text, still | 1.17, 0.52 (1.15, 0.28) | 1.19, 0.50 (1.17, 0.28) | 1.04, 0.18 (1.01, 0.17) | 1.14 | 2.8, 1.6 |
| points, lines, text, moving | 1.51, 0.35 (1.44, 0.24) | 1.41, 0.43 (1.39, 0.29) | 1.03, 0.19 (1.01, 0.18) | 1.37 | 2.3, 1.6 |
| bloom, still | 0.85, 0.37 (0.82, 0.30) | 0.81, 0.32 (0.80, 0.31) | 1.08, 0.59 (1.05, 0.36) | 0.75 | 0.5, 0.9 |
| bloom, moving | 1.01, 0.41 (1.00, 0.33) | 1.02, 0.37 (1.01, 0.32) | 1.08, 0.38 (1.06, 0.36) | 0.94 | 1.0, 0.9 |

Against the target (CPU within 20 per cent, wait within 30):

- CPU is within 20 per cent in six of the eight rows and at 1.24 (least 1.19) in the sun shadow with a moving camera and 1.37 in the points, lines and text scene
  with a moving camera.
- Wait is within 30 per cent in the bloom rows and the still sun shadow, and at 1.1 to 1.7 times at the median in the plain rows, where the least waits are 0.17
  to 0.21 against 0.15 to 0.17. The sun shadow with a moving camera waits 2.6 times at the median and 3.4 at the least. The GPU time of that frame is 1.07 ms in the
  slower mode and 0.41 in the faster, against WebGPU's 0.78 and 0.265, so the GPU explains 1.3 to 1.6 times of it, and the rest is 0.3 to 0.5 ms
  between `OnDraw` returning and the fence, which also appears in the plain scenes (0.18 against 0.16 still, 0.21 to 0.31 against 0.17 to 0.18 moving).
  Mesa's `mesa_glthread=false` waited 0.3 ms less in 4 of 6 pairs and was not a change the engine can make for an application.
- The points, lines and text scene draws 7 shapes that are not meshes. Each costs 47 to 65 microseconds through `Shape.RenderTransparent` and
  `Shape.Render` (wall clock: configure_look 14, `set_fill_style` twice for 4, the text's layout and quads 22, `render_geometry` 11, matrices and shape id
  the rest), against 4 microseconds for a draw of WebGPU's, so 0.40 ms of the frame's 1.41 is those 7 shapes against about 0.2 for WebGPU's. A text, a line
  set and a point set drawn from records as a mesh is, with the quads of every text of a frame in one buffer, is what would close it; it was not built.
- The frame of a moving camera stays 0.2 to 0.3 ms over a still one: the opaque order (`lexsort` and three `numpy.unique`) and the frustum test of
  157 paths, which depend on the camera.

Decisions for the maintainer:

- Whether the shadow maps become one 2D depth texture for each map (and so a texture unit for each, with the shader's sampler count a feature of
  the program variant) or stay an array that one light clears as a whole. The measurements are item 3; the second reads as fast with one light and keeps
  the units, and the first is the one that serves two casting lights.
- `compat.push_matrix` makes two more `glGetIntegerv` calls a push in the compatibility profile.

Tests run: the files of every site touched and the list in the brief, on desktop (2614 passed, 1 failed, the push-matrix test of item 6, fixed afterwards) and on ES
(2516 passed, 103 skipped); `test_shadow_clear.py`, `test_view_keys.py` and `test_text_frame_cost.py` are new.

### Non-mesh shapes on the GL path (branch `gl-nonmesh-draw`, cut from `rendering-backends` at 66ab937d, 2026-11-23)

The rule is that 30 per cent over WebGPU is extreme and 300 per cent is a blocker. The seven non-mesh shapes of the points, lines and text scene
(a point set, a line set, five two-line texts) cost 47 to 65 microseconds each through `Shape.Render`, 0.4 ms of a 1.2 ms frame, against 4 microseconds
for a WebGPU draw.

Python calls for each non-mesh shape a frame (cProfile, 40 frames, the difference between the scene with and without 50 shapes of one kind, 100 for text):

| Shape | before | after |
|---|---|---|
| line set | 355 | 70 |
| point set | 435 | 72 |
| text, two lines | 510 | 93 |

The calls were the ones a mesh made before its record: `Shape._render_shader` (forget the draw state, solid colour, fill style, `configure_look` and its 14 uniforms
set for a program the draw then left), the geometry's `render` (a program switch to the point, line or unlit program and back, `set_matrices` on both, the
point size, the colour, a texture probe and an unbind, the buffer and vertex array found again, the blend set and put back) and, for text, the layout (`font.layout`,
an atlas lookup for each line, the key of the kept buffers made from every line's place, `bind_coverage` and its three alpha uniforms, `release_coverage`, a vertex array
found through `bind_geometry` for each page). Both buffers of a point set and a line set were kept on the node and not for each context, so a node drawn in two
contexts drew from the buffer of the first (GL error in the second).

What was found, in the order it was removed. Each is one commit with its tests.

1. Points and lines draw from a record (`passes/selfdraw.py`). The geometry makes it (`ownDraw`), the shape's `ShapeDraw` keeps it, and the pass plans it with the
   meshes of the opaque run and, with `own_only`, in the blended run. A draw binds the program where it is not bound, sets the uniforms of its `OwnState` (one object for
   each distinct set of values) where the program holds another, writes the run's matrices row, binds the vertex array and draws. The point-size and blend state is entered once
   for a run of point draws and the lit program is bound again once, when a mesh follows or the run ends. The buffers are kept in the context's cache and uploaded again,
   into the same buffer, when a field changes. 355 to 70 and 435 to 72 Python calls a shape.
2. Text draws from a record (`passes/textdraw.py`). It keeps the layout for the pixel em the text is drawn at, asks the atlas to keep the pages of its lines
   (`SnippetAtlas.lease` and `renew`) instead of finding each line, keeps the vertex array and draw of each page, and follows the font's compile through its holder.
   The look is set up from the shape's record with the alpha mode blended and the page as the only map, so a text is one `DrawState` and a run of texts sets the
   uniforms once. 510 to 93 Python calls a text.

CPU and wait in ms, 1280 by 720, median and least of 7 alternated processes under the bench lock. Base is `66ab937d`, commit 1 is points and lines,
now is this branch, WebGPU is the Vulkan adapter. The machine was running two whole suites, so the figures are for this load.

| Scene, camera | base | commit 1 | now | WebGPU Vulkan | CPU now / WebGPU |
|---|---|---|---|---|---|
| points, lines, text (extras), still | 1.35, 0.33 (1.31, 0.24) | 1.32, 0.40 (1.28, 0.26) | 1.04, 0.26 (0.92, 0.23) | 1.09, 0.17 (1.07, 0.16) | 0.95 |
| extras, moving | 1.72, 0.77 (1.56, 0.28) | 1.63, 0.90 (1.50, 0.45) | 1.29, 0.44 (1.21, 0.27) | 1.07, 0.19 (1.06, 0.17) | 1.21 |
| 100 texts of two lines, still | 7.91, 1.70 (7.33, 1.14) | 7.94, 1.78 (7.60, 1.22) | 2.61, 1.78 (2.16, 1.45) | 4.77, 1.07 (4.20, 0.89) | 0.55 |
| 100 texts, moving | 7.98, 1.67 (7.37, 1.33) | 8.45, 1.64 (7.95, 1.53) | 2.84, 1.55 (2.54, 1.06) | 6.22, 1.14 (4.85, 0.95) | 0.46 |
| 50 line sets of 100 segments, still | 2.28, 1.09 (1.98, 0.67) | 0.93, 0.29 (0.87, 0.25) | 0.91, 0.28 (0.88, 0.22) | 1.24, 0.26 (1.21, 0.22) | 0.73 |
| 50 line sets, moving | 2.81, 1.28 (2.42, 1.04) | 1.18, 0.31 (1.12, 0.26) | 1.21, 0.52 (1.15, 0.29) | 1.24, 0.24 (1.23, 0.22) | 0.98 |
| 50 point sets of 1000, still | 2.88, 0.91 (2.34, 0.75) | 0.94, 0.28 (0.90, 0.21) | 0.93, 0.23 (0.92, 0.21) | 1.25, 0.35 (1.20, 0.26) | 0.74 |
| 50 point sets, moving | 2.94, 1.10 (2.67, 0.96) | 1.19, 0.37 (1.16, 0.29) | 1.23, 0.45 (1.16, 0.25) | 1.25, 0.27 (1.21, 0.23) | 0.98 |
| mixed (20 point sets, 20 line sets, 40 texts), still | 5.70, 1.81 (5.07, 1.33) | 4.58, 1.55 (4.40, 1.44) | 1.92, 1.21 (1.50, 0.76) | 2.84, 1.22 (2.60, 0.94) | 0.68 |
| mixed, moving | 6.07, 1.14 (5.37, 0.92) | 4.73, 1.07 (4.24, 0.92) | 2.25, 0.88 (1.93, 0.84) | 3.05, 0.96 (2.63, 0.66) | 0.74 |

Each scene is the 150 spheres and floor of the earlier tables with no shadows, plus the shapes named.

Against the target (CPU within 20 per cent in the extras scene, 30 per cent in the larger ones):

- The larger scenes are 0.46 to 0.98 of WebGPU's CPU. The extras scene is 0.95 still and 1.21 (least 1.14) with a moving camera.
- The 0.22 ms by which the moving extras frame is longer than WebGPU's is the moving camera's cost with no non-mesh shape in the scene: the 150 spheres and floor alone
  take 0.85 ms moving against 0.64 still on GL and 0.78 against 0.79 on WebGPU (the walk's culling, `renderSet`, the opaque order and the instance matrices, 0.2 to 0.3 ms).
- Wait is within 30 per cent of WebGPU's in the line and point scenes (0.28 against 0.26, 0.23 against 0.35 still). A scene of texts waits 1.78 ms against 1.07 for 100 texts.
  The same texts sharing one `Appearance` wait 1.05 (three alternated processes), so the 0.7 ms is the 100 material blocks bound one after another: each text has a
  material object of its own, so each draw makes one `glBindBufferBase`, 6 to 7 microseconds of wait each. The extras scene's wait is 0.26 against 0.17 (least 0.23 against 0.16).

What was not built, and why:

- The quads of every text in one buffer and one draw for each page. Texts differ in their material block, which a draw binds as one buffer, so a draw can hold only the
  texts of one material object. The 100 texts of the scene have 100 of them. The per-text CPU is now 20 microseconds against WebGPU's 40, and the wait follows the number
  of blocks bound. A block pool keyed on the packed values, so that equal materials bind one buffer, serves the texts and every other shape; it changes how a block is repacked
  on a live edit and how a buffer is deleted, and is the maintainer's decision.
- A text with `ScreenFontStyle` and a text of another format draw through `Text.render`. Neither is a record.

Decisions for the maintainer:

- `PointSet` and `IndexedLineSet` keep their buffers in the context's cache, for each context. Before, a node drawn in a second context drew from a buffer made in the first.
- A point draw no longer unbinds texture unit 0 (the lightmap unit) before drawing; the point program samples no texture there unless `hasTexture` is set, which the lit pass never sets.
- `draws.multi_draw_arrays` takes arrays as well as sequences.

Tests run: the files of every site touched and the list in the brief on desktop (2112 passed, 9 skipped) and on ES (1994 passed, 124 skipped);
`test_self_draw.py` is new (picture identity with records off and on for every kind of point set, line set and text, one edit for each input of the records, a still frame, Python calls
a shape and scaling at n and 4n, a node drawn in two contexts) and `test_snippet_atlas.py` gained the lease.

### Material pool and the moving camera (branch `gl-material-pool`, cut from `rendering-backends` at 6a342f9a, 2026-11-23)

The rule is that 30 per cent over WebGPU is extreme and 300 per cent is a blocker. Two gaps were open: the points, lines and text scene
with a moving camera (CPU 1.29 ms against 1.07) and 100 texts with a material each (wait 1.78 ms against 1.07, attributed to 100 material
blocks bound one after another). CPU and wait in ms, 1280 by 720, no shadows, median and least (in brackets) of 7 processes alternated under the bench
lock with the GPU quiet, 60 warm-up frames and 200 measured, the clock read from `pp_dpm_sclk` in every run (1060 to 1590 MHz).

Gap 2, the material blocks.

1. The 0.7 ms was not the blocks. In one process, 100 texts with an `Appearance` of their own and then sharing one wait the same
   (0.37, 0.61 and 0.37, 0.34 over two rounds). A run of 15 warm-up frames and 80 measured gave GL 1.95 and 1.51 ms of wait for the
   texts with a material each and for the shared one, and WebGPU 0.96 and 1.00; 60 and 200 give GL 0.49 and 0.48 and WebGPU 0.73 and 0.73. The first
   100 to 150 frames of a text scene wait longer on GL, whichever material the texts hold.
2. The pool is built (`passes/materialpool.py`, `docs/renderpasses.rst#material-pool`): one uniform buffer for each 73 records, a record written
   when its material is packed or edited, the changed span uploaded in one `glBufferSubData`, a slot given back when its material is collected, a draw that
   binds the page and sets the `materialIndex` uniform. It is off by default (`OPENGLCONTEXT_MATERIAL_POOL`, `ContextDefinition.materialPool`).
   Raw GL, 100 draws of a quad, each reading its own record, wait in ms: a buffer bound for each draw 0.101, one buffer bound once 0.041, a uniform
   for each draw 0.043, a vertex attribute's current value for each draw 0.055. In the engine, 500 spheres of meshes of their own, instancing off,
   index set by the vertex stage's uniform, by the fragment stage's uniform and by the attribute's current value: CPU 3.27, 3.33 and 3.14 against 3.02 with a buffer bound for each
   draw, wait 0.65, 0.62 and 0.65 against 0.44. A uniform for each draw costs what a buffer bind does on radeonsi, and the 500 binds become 7 with no change in what the GPU is
   told for each draw.

| Scene, still camera (CPU, wait) | GL, a block for each material | GL, pool | WebGPU Vulkan |
|---|---|---|---|
| 100 texts, a material each | 1.59, 0.49 (1.58, 0.44) | 1.62, 0.87 (1.58, 0.45) | 3.87, 0.73 (3.78, 0.70) |
| 100 texts, one `Appearance` | 1.45, 0.48 (1.40, 0.46) | 1.45, 0.47 (1.41, 0.46) | 3.85, 0.73 (3.75, 0.70) |
| 500 spheres, a material each | 3.19, 0.27 (3.14, 0.23) | 3.28, 0.45 (3.22, 0.42) | 3.83, 0.40 (3.80, 0.35) |
| 500 meshes of their own, a material each | 3.05, 0.36 (3.01, 0.30) | 3.16, 0.49 (3.11, 0.47) | 4.90, 0.39 (4.72, 0.38) |

Both scenes are inside the target without the pool: CPU is 0.4 to 0.8 of WebGPU's, and wait is 0.67, 0.68 and 0.92 of it for the texts, the spheres and the
meshes. The pool adds 0.1 CPU and 0.13 to 0.18 wait to the 500 shapes, so it stays off; it serves a driver where binding a buffer costs more than setting a uniform.

Gap 1, the moving camera. Wall-clock stages of 200 frames (cProfile's overhead moves the shares) put the moving frame of the 150 spheres and floor at 0.896 ms
against 0.623 still. The 0.27 ms was, in microseconds: the frustum test 49 (carrying each of six planes into every box's space), the windings of every record 22 (a list of 157 row views
stacked by `np.asarray`), the group's instance matrices 14 (the same rows stacked again), the opaque order 37 (two `numpy.unique` calls and a lexsort), the record set's keys, columns, blended
flags and tuples 49 (98 for `renderSet` with the frustum test), the group's draw 14 more and the light's direction 14. Each cause is one commit with its tests:

1. The frustum test reads each box placed in world space once (`frustum.place_boxes`, kept with the walk) and tests it against the planes in one product: 49 to 30.
2. A record set holds its modelviews as one array (`RenderSet.stack`); the windings and each group's matrices are rows of it: windings 22 to 11, instance matrices 14 to 2.5, the group's draw 125 to 107.
3. A frame that keeps the same paths of the same walk reads the keys, columns, sort order and rows of the frame before (`_layoutMemo`), and the opaque order keeps its group, program and
   state ranks while the rows and blended flags are those of the frame before (`_orderMemo`): `renderSet` 98 to 63 with the frustum test, the opaque order, windings and grouping 70 to 37.

| Scene, camera (CPU, wait) | GL before | GL now | WebGPU Vulkan | CPU now / WebGPU |
|---|---|---|---|---|
| 150 spheres, moving | 0.87, 0.22 (0.86, 0.20) | 0.79, 0.24 (0.77, 0.22) | 0.79, 0.18 (0.77, 0.18) | 1.00 |
| points, lines, text, moving | 1.16, 0.27 (1.14, 0.23) | 1.08, 0.32 (1.03, 0.25) | 1.05, 0.18 (1.03, 0.17) | 1.03 |
| 150 spheres, still | 0.65, 0.19 (0.65, 0.17) | 0.66, 0.20 (0.64, 0.19) | 0.78, 0.15 (0.78, 0.14) | 0.85 |
| points, lines, text, still | 0.92, 0.25 (0.88, 0.22) | 0.92, 0.24 (0.91, 0.23) | 1.05, 0.31 (1.03, 0.16) | 0.88 |

The moving frame of the plain scene is 0.14 ms longer than a still one (wall clock, 0.273 before). What is left of that: the frustum test 30, the opaque order, windings and grouping 37, the draw records and
plan list of the opaque run 44 (`DrawRecords` 27, `plan_run` 17, in a still frame as well), the light's direction 14. The records, the pairs, the group members, the `DrawRecords` and the plan
list are made again in each moving frame because a record holds its matrices as objects that the stages memoise on by identity; keeping them across frames would need a record set whose matrices are
updated in place and a signal to every stage that reads one. It is not built.

Sun shadow, moving camera: the wait is the driver's. Six processes of each alternated, 200 frames after 40, the clock 1320 to 1480 MHz in every configuration, CPU and wait in ms:

| Same frame through | CPU, wait | least wait |
|---|---|---|
| engine GL (radeonsi) | 1.78, 1.19 | 1.00 |
| wgpu's OpenGL backend (radeonsi) | 1.75, 1.25 | 1.20 |
| WebGPU on Vulkan (RADV) | 1.56, 0.36 | 0.35 |
| engine GL, no `glFlush` at the end of the frame | 1.83, 1.17 | 1.14 |
| engine GL, `mesa_glthread=false` | 1.75, 1.25 | 1.17 |

The wait is 0.83 ms longer through radeonsi than through RADV. The same work through wgpu's OpenGL backend waits 0.89 ms longer than on Vulkan, so the whole of the gap is the driver, and the engine waits 0.06 ms
less than wgpu does through that driver. The 0.3 to 0.5 ms that earlier runs put on the engine did not reproduce with the clock controlled. Removing the frame's `glFlush` and turning Mesa's threaded dispatch off change nothing.
The two depth passes and the lit pass that reads them are the cost, as the GL timer queries of the section above found, and radeonsi expands a sampled depth texture before the pass that samples it.

Decisions for the maintainer:

- The material pool is off by default. Its measurement is above; `OPENGLCONTEXT_MATERIAL_POOL=1` turns it on.
- The vertex stage reads its record from `materialIndex` for a draw that is not instanced, and the fragment stage reads `vMaterialIndex` for every draw.

## Frame cost on the final tip (2026-11-23)

Radeon 8060S, 1280 by 720, 150 spheres and a floor, still camera, offscreen EGL, under the bench lock
with the GPU quiet, three alternating runs on `edc7980e`. CPU ms of `OnDraw`, then GPU wait ms.

| Scene | Engine GL | WebGPU on Vulkan (RADV) |
|---|---|---|
| no shadows | 0.65, 0.18 (all three runs) | 0.76 to 0.82, 0.14 to 0.17 |
| sun shadow | 0.86 to 0.88, 0.26 to 0.55 | 1.56 to 1.58, 0.55 to 1.35 |
| points, lines, text | 0.89 to 1.26, 0.26 to 0.46 | 1.07 to 1.08, 0.17 |
| bloom | 0.80 to 0.86, 0.32 to 0.54 | 1.13 to 1.14, 0.35 to 0.50 |

Open against this table: the moving-camera sun shadow (GPU wait 1.85 ms against 0.70, the lit pass reading
maps drawn that frame) and the points, lines and text scene with a moving camera (CPU 1.29 against 1.07).
The still-camera figures above do not include them.

## Parity sweep on the final tip (2026-11-23)

Branch `final-sweep`, cut from `rendering-backends` at `6a342f9a`. Two suites ran on the CPU rasterisers (llvmpipe for GL, lavapipe for WebGPU), offscreen, with no window.

`tests/unit/test_webgpu_*.py` (42 files): 1717 passed, 78 skipped, 5 xfailed in 18 minutes. The 78 skips are the 26 cases of `test_webgpu_backends.py` for each of the adapters
`hardware:opengl`, `hardware:metal` and `hardware:d3d12`, which this machine does not have. The 5 xfails are the 4 gaps of wgpu's OpenGL backend on the `software:opengl` pairing (`OPENGL_GAPS`: soft spot shadow, one layer, a rendered texture of its depth, a volume behind an opaque box) and the one driver gap (no 32-bit float colour target in llvmpipe's OpenGL, for the scatter scene).
`tests/unit/backends/test_es_parity.py`: 21 scenes passed, and each ES picture equals its desktop GL picture (`LIMITS` is empty and the test allows a mean difference of 0).

The table is every scene of the GL against WebGPU parity suites, 578 of them, drawn by the suite's own `render()` under the suite's fixtures
(`test_webgpu_parity.py`: 447 scenes, `test_webgpu_layers_parity.py`: 80, `test_webgpu_volume.py`: 51). Differences are in levels of 255 over the pictures' 96 by 96 pixels
(256 by 192 for the overlay, 128 by 128 for the views) and are the numbers the tests assert against. Every scene is inside its limit.

| Class | Scenes | Identical | Largest difference of 255 | Mean difference, average and worst | Limit in the test (largest, mean) |
|---|---|---|---|---|---|
| lit meshes | 46 | 46 | 0 (a ball outside a light grid) | 0.000, 0.000 | 2, mean 0.1 |
| material maps and extensions | 103 | 86 | 13 (extension maps of two sizes) | 0.002, 0.049 | 2, mean 0.1; two map sizes 16, mean 0.3 |
| document lighting | 28 | 26 | 1 (a document spot light) | 0.000, 0.000 | 2, mean 0.1 |
| instancing | 10 | 9 | 2 (instanced spheres among glass) | 0.000, 0.002 | 2, mean 0.1 |
| backgrounds | 13 | 6 | 1 (cube background of part transparent sides) | 0.028, 0.177 | 2, mean 0.1; blended and cube backgrounds mean 1.0 |
| shadows | 22 | 15 | 154 (a line that casts no shadow) | 0.002, 0.033 | 2, mean 0.1; a line caster 4 to 6 pixels over 2 |
| IBL | 20 | 9 | 1 (a global environment light in a group) | 0.002, 0.010 | 2, mean 0.1 |
| transmission | 26 | 22 | 1 (clear glass) | 0.000, 0.000 | 2, mean 0.1 |
| OIT | 13 | 13 | 0 (veils blended in order) | 0.000, 0.000 | 2, mean 0.1 |
| bloom | 5 | 1 | 1 (bloom at a stronger exposure) | 0.002, 0.003 | 2, mean 0.1 |
| lines | 15 | 0 | 255 (lines in front of a box) | 1.515, 7.821 | coverage: each lit pixel has one beside it, counts within 12%, brightness within 10% |
| points | 8 | 7 | 1 (solid points) | 0.002, 0.019 | 2, mean 0.1 |
| text | 20 | 17 | 2 (textured sprites) | 0.004, 0.081 | 2, mean 0.1 |
| terrain | 12 | 0 | 9 (terrain with the hill curve) | 1.370, 1.913 | 10, mean 2.5 (close view 3, mean 0.3) |
| vegetation | 12 | 0 | 189 (grass cards dissolving by distance) | 0.757, 1.115 | 4, mean 1.2, 100 edge pixels (trees 250, mean 1.5) |
| particles | 20 | 17 | 255 (streaks cut by a plane) | 0.016, 0.186 | 6, mean 0.2; lines as coverage |
| overlay UI | 3 | 3 | 0 (overlay of a hud over a lit world) | 0.000, 0.000 | 2, mean 0.5 |
| splats | 10 | 0 | 1 (splats) | 0.000, 0.001 | 5, mean 1.3 |
| volumes | 51 | 47 | 1 (volume around an opaque box) | 0.000, 0.009 | 2, mean 0.5 (tone mapped bloom 4, mean 0.3) |
| skinning and crowds | 16 | 16 | 0 (a moved skinned bar) | 0.000, 0.000 | 2, mean 0.1 |
| zones | 14 | 8 | 102 (a zone lit by an image light) | 0.033, 0.146 | 2, mean 0.1; hard edges 12 to 16 pixels over 2 |
| mirrors | 17 | 1 | 132 (a mirror that replaces the surface) | 0.036, 0.072 | 2, mean 0.1; 16 pixels over 2 |
| water | 17 | 2 | 9 (moving water casts a shadow) | 0.003, 0.020 | 10, 16 pixels over 2, mean 0.6 |
| LOD and impostors | 22 | 22 | 0 (a coverage lod far) | 0.000, 0.000 | 2, mean 0.1 |
| layers and views | 28 | 24 | 173 (views ruled by a pinned grid) | 0.008, 0.111 | 2, mean 0.1; grid lines 64 edge pixels; wireframe views as coverage |
| generated textures | 27 | 12 | 148 (shadows in a generated cube) | 0.195, 1.076 | 2, mean 0.1; cube seams up to 600 pixels over 2, mean up to 2.0 |
| total | 578 | 409 | | | |

Notes on the table:

- A scene counted as identical has a largest difference of 0. Scenes of lines compare by coverage, so their raw 255 is one end pixel of a segment where GL's diamond-exit rule and Vulkan's differ.
- Terrain, vegetation and splats differ over most of the picture by a level or two because the two rasterisers choose a different mip level for a minified detail layer, and at the edge of an alpha cutout.
- The 12 picks of `PICK_SCENES` (25 points each), the 2 `LAYER_PICK_SCENES` (4 points), 8 volume pick scenes and 3 splat pick scenes agree with GL in node and depth to 1e-5 (1e-4 for volumes and splats).
- The compute skeleton agrees with NumPy to 6e-8 over 57 joints, and the picture of a posed crowd agrees with the processor skeleton to 2 of 255 (`test_webgpu_skeleton.py`, 27 tests).

## Frame time sweep on the final tip (2026-11-23)

Radeon 8060S, 1280 by 720, offscreen EGL for GL and `OPENGLCONTEXT_WEBGPU_ADAPTER=hardware:vulkan` for WebGPU (RADV), `glFinish` or `on_submitted_work_done_sync` after every frame, 80 frames after 20 of warm-up, image-based light off.
Each cell is the median of 5 processes that alternate GL and WebGPU, each run under the bench lock after a check that the GPU is at most 10% busy; the clock mode (`pp_dpm_sclk` 600 to 1100 MHz) differs from process to process, so the ratio is of
medians over alternating pairs. Total is the median frame in ms and its minimum, CPU is the median ms of `OnDraw`, wait is the rest of the frame until the GPU is done. The ratio is GL total over WebGPU total.
The sun shadow rows use `shadows=True` on the light. The harness is `tests/helpers/_layer_frame_harness.py`; its scenes are built from `tests/helpers/webgpu_layer_scenes.py`, `webgpu_volume_scenes.py`, `webgpu_water_scenes.py`, `webgpu_mirror_scenes.py` and `tests/gallery/gallery.glb`.
The three reflection rows are measured after the change of the next section; the others are measured before it, which does not touch them.

Still camera:

| Scene | Runs | GL total, minimum | GL CPU, wait | WebGPU total, minimum | WebGPU CPU, wait | GL over WebGPU |
|---|---|---|---|---|---|---|
| terrain, 4 layers | 5 | 0.71, 0.65 | 0.54, 0.17 | 0.57, 0.51 | 0.39, 0.18 | 1.25 |
| terrain, 4 layers, sun shadow | 5 | 0.89, 0.81 | 0.70, 0.18 | 1.18, 1.12 | 0.83, 0.34 | 0.76 |
| vegetation, 60,000 cards | 5 | 0.81, 0.73 | 0.61, 0.19 | 0.85, 0.80 | 0.60, 0.25 | 0.96 |
| vegetation, 20,000 clumps | 5 | 0.79, 0.71 | 0.62, 0.19 | 0.85, 0.79 | 0.59, 0.25 | 0.93 |
| vegetation, 3,000 trees | 5 | 0.79, 0.73 | 0.60, 0.18 | 0.81, 0.75 | 0.60, 0.21 | 0.97 |
| vegetation, 3,000 trees, sun shadow | 5 | 1.01, 0.93 | 0.79, 0.21 | 1.62, 1.50 | 1.19, 0.42 | 0.62 |
| particles, 20,000 additive sprites | 5 | 3.00, 2.13 | 1.62, 1.40 | 3.21, 2.02 | 1.50, 1.75 | 0.93 |
| particles, 20,000 points | 5 | 3.01, 2.16 | 1.64, 1.41 | 3.12, 2.04 | 1.49, 1.64 | 0.97 |
| particles, 20,000 lines | 5 | 2.39, 1.82 | 1.61, 0.77 | 1.80, 1.67 | 1.50, 0.28 | 1.32 |
| particles, 20,000 quads | 5 | 3.02, 2.15 | 1.60, 1.43 | 2.61, 2.02 | 1.49, 1.12 | 1.16 |
| overlay, HUD and 42 widgets | 5 | 2.85, 2.30 | 2.17, 0.69 | 2.84, 2.33 | 2.21, 0.63 | 1.01 |
| splats, 30,000 | 5 | 8.38, 5.55 | 1.96, 6.35 | 5.84, 5.10 | 0.52, 5.32 | 1.44 |
| splats, 200,000 | 5 | 40.23, 37.63 | 5.33, 35.25 | 35.92, 33.37 | 2.67, 33.39 | 1.12 |
| volume 128 voxels, default style | 5 | 1.09, 1.04 | 0.58, 0.51 | 0.78, 0.73 | 0.43, 0.34 | 1.40 |
| volume, tone mapped | 5 | 1.30, 1.26 | 0.65, 0.65 | 0.91, 0.83 | 0.49, 0.42 | 1.43 |
| volume, shaded | 5 | 1.27, 1.18 | 0.67, 0.57 | 0.89, 0.84 | 0.49, 0.40 | 1.42 |
| volume, isosurface | 5 | 1.08, 1.00 | 0.70, 0.39 | 0.85, 0.79 | 0.52, 0.33 | 1.27 |
| volume, maximum projection | 5 | 1.53, 1.38 | 0.59, 0.94 | 0.93, 0.86 | 0.43, 0.49 | 1.65 |
| water, lake to the horizon | 5 | 4.71, 2.62 | 2.94, 1.77 | 1.64, 1.50 | 1.34, 0.30 | 2.87 |
| water, river | 5 | 3.39, 1.83 | 2.22, 1.16 | 1.53, 1.43 | 1.23, 0.27 | 2.22 |
| mirror on a wall, sun shadow | 5 | 3.31, 2.26 | 2.34, 0.93 | 2.04, 1.91 | 1.73, 0.31 | 1.62 |
| glass sphere over stripes | 5 | 1.09, 0.81 | 0.86, 0.20 | 0.96, 0.91 | 0.74, 0.21 | 1.14 |
| glTF gallery, 150 busts | 5 | 1.98, 1.68 | 1.20, 0.83 | 1.90, 1.75 | 1.32, 0.56 | 1.04 |
| forest mix with sun shadow | 5 | 1.14, 1.08 | 0.87, 0.25 | 1.61, 1.45 | 1.17, 0.43 | 0.70 |
| forest mix, no shadow | 5 | 1.00, 0.93 | 0.74, 0.28 | 0.90, 0.87 | 0.61, 0.30 | 1.11 |

Camera moving 0.3 m in a circle each frame (the sun's cascades are fitted again, and GL's depth passes are not skipped); Runs counts the alternating pairs, 6 for the shadow rows and 2 for the rows without one:

| Scene | Runs | GL total, minimum | GL CPU, wait | WebGPU total, minimum | WebGPU CPU, wait | GL over WebGPU |
|---|---|---|---|---|---|---|
| terrain, 4 layers | 2 | 0.73, 0.68 | 0.56, 0.17 | 0.57, 0.53 | 0.40, 0.17 | 1.29 |
| terrain, 4 layers, sun shadow | 6 | 0.93, 0.80 | 0.76, 0.18 | 1.20, 1.11 | 0.86, 0.33 | 0.78 |
| vegetation, 3,000 trees | 2 | 0.80, 0.76 | 0.62, 0.18 | 0.82, 0.79 | 0.61, 0.21 | 0.98 |
| vegetation, 3,000 trees, sun shadow | 6 | 1.06, 0.94 | 0.85, 0.22 | 1.79, 1.51 | 1.19, 0.57 | 0.60 |
| forest mix with sun shadow | 6 | 1.20, 1.10 | 0.92, 0.28 | 1.66, 1.45 | 1.19, 0.42 | 0.72 |
| forest mix, no shadow | 2 | 1.14, 0.98 | 0.77, 0.37 | 0.93, 0.88 | 0.63, 0.30 | 1.22 |

Crowd of skinned figures (57 joints, 4096 vertices, 640 by 360, `tests/helpers/_crowd_api_perf_harness.py`, `Crowd.update` plus the draw to the end of the GPU's work, median of 5 alternating runs of 60 frames), update + draw in ms:

| Figures, skeleton | GL, update + draw = frame | GL minimum | WebGPU, update + draw = frame | WebGPU minimum | GL over WebGPU |
|---|---|---|---|---|---|
| 100, GPU | 0.5 + 2.1 = 2.7 | 2.0 | 0.5 + 4.6 = 5.2 | 4.0 | 0.51 |
| 100, processor | 2.8 + 3.2 = 6.0 | 5.2 | 2.5 + 5.0 = 7.5 | 7.4 | 0.80 |
| 1000, GPU | 7.4 + 7.7 = 15.2 | 13.5 | 7.8 + 22.9 = 30.7 | 27.2 | 0.49 |
| 1000, processor | 21.3 + 10.4 = 31.9 | 31.4 | 22.7 + 29.1 = 52.4 | 50.6 | 0.61 |

Results against the rule (WebGPU not slower than GL on any layer, GL within 30 per cent of WebGPU):

- Equal or inside 30 per cent, both ways: terrain (1.25), vegetation cards, clumps and trees (0.93 to 0.97), additive sprites, points and quads (0.93 to 1.16), the overlay (1.01), 200,000 splats (1.12), isosurface volume (1.27), glass (1.14), the glTF gallery (1.04) and the forest mix without a shadow (1.11).
  The 200,000 splat cloud is GPU-bound: the wait is 88 and 93 per cent of the frame on GL and WebGPU.
- GL more than 30 per cent slower: 20,000 line particles (1.32; GL waits 0.77 ms against 0.28 for the same lines), 30,000 splats (1.44; GL's GPU time is 6.35 ms against 5.32, the minimums are 5.55 and 5.10),
  four volumes (1.40 to 1.65; CPU 0.58 to 0.67 against 0.43 to 0.49 and wait 0.5 to 0.9 against 0.3 to 0.5), and water, river and mirror (2.87, 2.22, 1.62; the next section).
- WebGPU slower than GL: every scene with a sun shadow (terrain 0.76, trees 0.62, forest mix 0.70, still, and 0.78, 0.60, 0.72 with the camera moving) and every crowd (0.49 to 0.80).

## Reflection frames draw their shapes from records (final-sweep)

A frame with a planar reflection (a mirror, water) drew every shape through `Shape.Render`, in the viewer's view and again in each mirror view, because `shapedraw.frame_allows` refused records where `_reflection_lookups` was not empty.
A shape costs 100 to 120 microseconds that way and 10 to 20 as a record. The frame now draws from records and leaves only the shapes that read a reflection (the mirrors themselves, `ReflectionsMixin.reflectionLookupOf`) to `Shape.Render`,
which sets the lookup a mirror reads; a shape drawn from a record sets none where a mirror drawn before it left one.

GL, 1280 by 720, 5 alternating processes of the commit before (`6a342f9a`) and after, instancing off (`OPENGLCONTEXT_INSTANCE_MIN=999`) so that every shape is a draw of its own; total ms, with CPU and wait:

| Scene | Before | After | WebGPU, the same scene |
|---|---|---|---|
| lake and 150 spheres | 25.26 (23.80, 1.49) | 8.96 (7.40, 1.50) | 5.11 (3.85, 1.23) |
| mirror and 150 spheres | 13.49 (12.47, 0.93) | 5.68 (4.99, 0.69) | 4.57 (3.70, 0.72) |

With instancing on, the default, the 150 spheres are one instanced draw and the two scenes do not change (GL 7.96 and 6.08 before, 8.61 and 5.87 after; WebGPU 3.92 and 3.26).
The lake of the table above, with 3 cylinders and the water, goes from 2.34 to 2.09 ms of `OnDraw` without the per frame `glFinish` (wall clock, 60 frames). The room with a mirror makes 1.3 `Shape.Render` calls a frame where it made 7.3.
`test_shape_draw.py` holds both: the room draws one shape through `Shape.Render`, and its picture with records on equals the picture with them off. The reflection, water, mirror, zone, shape record and ES parity suites pass (462 and 291 tests).

What is left of the GL reflection cost, measured by wall clock around the pass's calls (ms of a 2.09 ms frame of the lake): `ReflectionPlanner.plan` 0.41 (WebGPU runs the same planner), the lighting set again for each of the two views 0.29,
the blended water drawn through `Shape.Render` 0.31, and OIT's begin and end 0.13 of CPU; `OPENGLCONTEXT_ORDER_INDEPENDENT_TRANSPARENCY=0` takes 0.6 to 0.9 ms off the frame of the lake, and `OPENGLCONTEXT_PLANAR_REFLECTIONS=0` takes it from 4.2 and 4.5 ms to 1.3 and 1.5 (frame total with `glFinish`).
The mirror view itself costs 0.08 ms of GPU time (`stats.mirrorMilliseconds`) on the lake and 0.015 on the mirror room.

## WebGPU sun shadows and crowds against the rule (branch `wgpu-shadow-crowd`, cut from `rendering-backends` at `145ae993`, 2026-11-23)

The rule: WebGPU is not slower than GL on any layer. The sweep above left every scene with a sun shadow (a WebGPU frame 1.3 to 1.7 times GL's) and every crowd (1.25 to 2.0 times) on the wrong side of it. Ratios in this section are WebGPU's time over GL's, so below 1 is faster.
Radeon 8060S, 1280 by 720 for the layer scenes and 640 by 360 for the crowds, offscreen EGL for GL and `hardware:vulkan` for WebGPU, the harnesses of the sweep (`tests/helpers/_layer_frame_harness.py`, `_crowd_api_perf_harness.py`), every process under the bench lock
with the GPU at most 10% busy, GL, WebGPU of `145ae993` ("before") and WebGPU of the branch ("now") run in turn in each repetition. The camera of the "moving" rows is placed 0.3 m round a circle each frame through the view platform
(`platform.setPosition`); the sweep's harness set the position of the `Viewpoint` node, which moves nothing after the first frame, so its moving rows were still-camera rows.

### What cost what, in the order it was removed

1. A WebGPU frame planned its shadow maps and drew every depth pass in every frame. `WebGPUPass.plan_shadows` was 30 per cent of a still terrain frame by cProfile (38 of 128 ms over 40 frames) and the passes another 10;
   now 4 of 87 ms. A layer of the depth array is drawn from its light's view and projection, its size and the casters; the key of the casters is each caster's mesh, world matrix and `skin_version`, a layer node's
   `NodeDrawer.shadow_key`, and `shapestate.generation()`. A layer whose key is what it was last drawn from, in the texture it is in, is left out of the frame, and a frame whose lamps, casters, camera and settings are the frame before's keeps the plan.
   `ShadowMemory` records a frame once it is submitted.
2. A camera that moves over still casters made the casters' world points, boxes and instanced groups again each frame. They are kept on the `CasterSet`; what a moving camera redoes is the fit of each cascade and the cull of each map.
3. A crowd was drawn by asking each figure for its matrix (1.4 microseconds), its static (1.5), its state and its joint (1.3) and by joining a record for each: 13 microseconds a figure, 8.1 ms of a 13.4 ms frame at 1000 figures (lavapipe, where the Python time is the same).
   `CrowdRows` keeps each group as columns; a frame whose shapes, shape states and palette ranges are as they were reads each path's matrix from its cache holder and makes the records as arrays: 0.34 ms for 1000 figures posed on the GPU, 2.5 for
   1000 posed by the processor (the poses that moved are one block of the palette and one product for the boxes). Python and C calls a frame for each figure: 33 to 5 (instanced spheres), 43 to 6 (figures the GPU poses).
4. GL's shadows of a skinned caster never changed once drawn while the camera stood still: the caster signature is the identity of each caster's matrix and volume, and a pose moves neither. A crowd of 1000 figures, still camera, drew its depth passes in the first frame and in no other (`_renderDepth` called 1, 0, 0, ...;
   `renderShadowMaps` 0.5 ms with a `glFinish` round it). `ShadowMapMixin._casterPoses` adds each skinned caster's `skin_version` to the directional memo's key and to the owner of a spot or point map. The WebGPU pass keys the same way.
   A figure the processor poses is drawn into the maps every frame, a figure a compute pass poses at each `Crowd.BOUNDS_INTERVAL`, which is when the crowd gives its mesh the pose its bounds are made from.
5. A WebGPU directional light had two cascades in every frame; GL's controller starts with one and adds a second after 45 frames above 90 a second. The depth passes of 1000 figures cost 5.8 ms (the near cascade) and 3.1 ms on the GPU (timestamps of each pass),
   2.6 ms for one cascade over the same figures; the time does not change with the map size (1024 or 2048), so it is the 1.4 million triangles of the figures, a triangle a texel or less in a cascade, and not the pixels. `shadowcascades.CascadeCount` counts as GL's does, capped at 2 where no video memory is reported.

### Sun shadows, still camera (4 runs; total ms of a frame with its minimum, CPU of `OnDraw`, wait)

| Scene | GL total, CPU, wait | WebGPU before | WebGPU now | Now over GL | Before over GL |
|---|---|---|---|---|---|
| terrain, 4 layers, sun shadow | 0.89 (0.82), 0.70, 0.17 | 1.18 (1.10), 0.84, 0.33 | 0.62 (0.56), 0.44, 0.17 | 0.70 | 1.33 |
| 3,000 trees, sun shadow | 1.03 (0.96), 0.81, 0.23 | 1.72 (1.57), 1.22, 0.44 | 0.90 (0.83), 0.66, 0.24 | 0.87 | 1.67 |
| forest mix, sun shadow | 1.21 (1.10), 0.91, 0.29 | 1.65 (1.46), 1.18, 0.45 | 0.99 (0.96), 0.68, 0.31 | 0.82 | 1.37 |
| 150 spheres, sun shadow | 1.73 (1.38), 1.22, 0.55 | 2.27 (1.86), 1.60, 0.64 | 0.81 (0.74), 0.60, 0.21 | 0.47 | 1.31 |
| 150 spheres, no shadow | 1.23 (1.08), 0.91, 0.32 | 0.99 (0.94), 0.80, 0.18 | 0.74 (0.69), 0.57, 0.17 | 0.60 | 0.80 |
| terrain, 4 layers, no shadow | 0.72 (0.67), 0.55, 0.17 | 0.57 (0.52), 0.40, 0.18 | 0.58 (0.53), 0.41, 0.18 | 0.80 | 0.79 |
| forest mix, no shadow | 1.03 (0.97), 0.75, 0.28 | 0.94 (0.90), 0.64, 0.30 | 0.95 (0.88), 0.64, 0.30 | 0.92 | 0.92 |

The ratio of each of the four alternating pairs of a shadow row: terrain 0.54 to 0.73, trees 0.81 to 0.89, forest 0.68 to 0.87, spheres 0.40 to 0.50.

### Sun shadows, camera moved 0.3 m in a circle each frame (3 runs)

The harness of these runs read the camera's position before the first frame bound the scene's viewpoint, so the moved camera was placed about the default position (0, 0, 10). Moving frames of the 150 spheres and of the river then drew one colour (checked on GL, 160 by 90). `moved` now draws one frame first, and `test_a_camera_moved_about_its_start_still_sees_the_scene` holds it. The moving rows of this section and the 150 spheres row of the section below were measured before that and are to be taken again with it.

| Scene | GL total, CPU, wait | WebGPU before | WebGPU now | Now over GL | Before over GL |
|---|---|---|---|---|---|
| terrain, 4 layers, sun shadow | 1.55 (1.26), 1.29, 0.26 | 1.13 (1.03), 0.86, 0.24 | 1.00 (0.80), 0.77, 0.22 | 0.65 | 0.73 |
| 3,000 trees, sun shadow | 2.14 (1.44), 1.56, 0.58 | 1.52 (1.43), 1.18, 0.32 | 1.35 (1.06), 1.09, 0.27 | 0.63 | 0.71 |
| forest mix, sun shadow | 2.10 (1.67), 1.68, 0.42 | 1.58 (1.39), 1.28, 0.43 | 1.49 (1.15), 1.14, 0.34 | 0.71 | 0.75 |
| 150 spheres, sun shadow | 1.88 (1.38), 1.71, 0.16 | 1.78 (1.66), 1.55, 0.23 | 1.36 (1.07), 1.19, 0.18 | 0.73 | 0.95 |
| 150 spheres, no shadow | 0.72 (0.68), 0.64, 0.07 | 0.89 (0.87), 0.79, 0.10 | 0.74 (0.70), 0.64, 0.10 | 1.03 | 1.24 |

A camera that really moves costs GL 1.3 to 1.7 ms of CPU in these scenes, where the sweep's moving rows (a `Viewpoint` field set, which moved nothing) had it at 0.7 to 0.9.

### Crowds (57 joints, 4096 vertices, 640 by 360, 3 runs), `Crowd.update` + draw = frame, ms

"GL before" is GL of `145ae993`, whose shadows of a posed figure were drawn once (cause 4); "GL" is GL with the pose in the signature, which is the GL these figures are drawn by now.

| Figures, skeleton | GL | GL before | WebGPU before | WebGPU now | Now over GL | Now over GL before |
|---|---|---|---|---|---|---|
| 100, GPU | 0.6 + 2.3 = 2.8 (2.7) | 0.6 + 2.4 = 3.2 (2.0) | 1.0 + 4.5 = 5.5 (4.5) | 0.5 + 1.0 = 1.5 (1.3) | 0.54 | 0.47 |
| 100, processor | 3.6 + 4.8 = 8.3 (8.3) | 2.9 + 3.1 = 6.1 (6.0) | 3.0 + 6.1 = 9.1 (8.1) | 2.8 + 4.4 = 7.7 (7.0) | 0.93 | 1.26 |
| 1000, GPU | 7.0 + 7.7 = 14.8 (13.5) | 6.5 + 7.6 = 13.9 (13.9) | 7.3 + 22.0 = 29.3 (28.9) | 5.1 + 4.9 = 10.4 (9.0) | 0.70 | 0.75 |
| 1000, processor | 21.7 + 16.4 = 38.2 (37.6) | 21.4 + 10.7 = 32.1 (31.8) | 21.7 + 28.6 = 50.3 (50.0) | 22.1 + 14.8 = 37.3 (35.9) | 0.98 | 1.16 |

Stages of the WebGPU frame at 1000 figures with the GPU skeleton (ms of update + draw, medians): 29.3 before, 21.1 with the columns, 10.4 with the pose key and the frame rate's cascades. `OnDraw` of the same frame, as lavapipe's Python time: 13.4 ms before, 5.9 with the columns, 3.5 now;
on the Radeon, with the columns and not the pose key, 5.0 ms (`prepare` 4.7 of it, `plan_shadows` 2.8, `shape_draws` 0.3).

### GPU time of the depth passes of 1000 figures (timestamps of each pass, two cascades)

Near cascade 5.77 ms, far cascade 3.05, colour pass 1.44; one cascade over the same figures 2.63. Without the polygon offset 8.85 for both, at a 1024 map 8.93 (2048: 9.05). GL's `renderShadowMaps` for the same crowd posed by the processor, which it draws every frame since cause 4: 12.3 ms of wall time round a `glFinish`.

### What is left

- 150 spheres, no shadow, camera moving: 1.03 of GL (CPU 0.64 against 0.64 ms, wait 0.10 against 0.07). Not a shadow or a crowd row; the records of the instanced group are made again each frame (`CrowdGroup.blocks`, about 15 NumPy calls).
- The crowds against GL as the sweep measured it, with shadows that never follow a pose: 1.26 (100, processor) and 1.16 (1000, processor). A WebGPU frame draws the shadows of figures the processor poses in every frame, as it must; the 100 and 1000 figure GPU rows are below GL either way.
- The shadow of figures a compute pass poses follows the pose the crowd gives their meshes at each `Crowd.BOUNDS_INTERVAL` (6) frames, on GL and on WebGPU. A shadow that follows the GPU's pose in every frame needs the depth pass to read the palette the compute pass wrote, 2.6 ms of GPU time for 1000 figures in one cascade.
- The depth pass of a crowd is 1.4 million triangles of a texel or less: its time does not follow the size of the map. A coarser mesh for the shadows (the level of detail the figures have) is the lever.
- The fit of each cascade is 0.11 ms of NumPy calls (`shadowmath.directional_cascade`), GL's as well; a moving camera pays it in both.

## Open against the rule after the sweep

- WebGPU sun shadows and crowds: the section above. A WebGPU frame with a sun shadow is 0.47 to 0.87 of GL's still and 0.63 to 0.73 moving; the four crowd rows are 0.54 to 0.98 of GL.
- GL volumes copy the depth buffer to a texture for each volume phase (`VolumePassMixin.opaqueDepth`) where WebGPU reads the frame's depth attachment read-only. Leaving the copy out takes 0.02 ms off a volume frame (1.12 to 1.10 ms median of 5 alternating runs), so it is not the gap; the section below has the gap.
- GL draws a blended surface through `Shape.RenderTransparent`, one shape at a time; only self-drawing shapes have records in the blended run.

## Water, mirrors, volumes and splats on GL (gl-water-volume, 2026-11-23)

Branch `gl-water-volume`, cut from `rendering-backends` at `145ae993`. Radeon 8060S, 1280 by 720, offscreen EGL, `OPENGLCONTEXT_WEBGPU_ADAPTER=hardware:vulkan`, `glFinish` or the queue's work-done wait after every frame, 80 frames after 20 of warm-up,
every run under the bench lock after a check that the GPU is at most 10% busy. A pair is one GL and one WebGPU process (or the old tree and the new one) run one after the other inside one lock hold, the first alternating from pair to pair; a cell is the median
of the pairs. The ratio is the median of each pair's GL total over its WebGPU total. Total is the median frame in ms and its minimum, CPU the median of `OnDraw`, wait the rest of the frame. The harness is `tests/helpers/_layer_frame_harness.py`.

GL against WebGPU on the tip of the branch (4 pairs each):

| Scene | Runs | GL total, minimum | GL CPU, wait | WebGPU total, minimum | WebGPU CPU, wait | GL over WebGPU |
|---|---|---|---|---|---|---|
| water, lake to the horizon | 4 | 1.95, 1.81 | 1.59, 0.37 | 1.49, 1.36 | 1.22, 0.27 | 1.31 |
| water, river | 4 | 1.56, 1.42 | 1.26, 0.30 | 1.51, 1.34 | 1.19, 0.33 | 1.03 |
| mirror on a wall, sun shadow | 4 | 2.28, 1.74 | 1.96, 0.32 | 2.03, 1.84 | 1.75, 0.29 | 1.09 |
| particles, 20,000 lines | 4 | 2.00, 1.87 | 1.72, 0.27 | 1.97, 1.75 | 1.62, 0.29 | 1.01 |
| volume, default style | 4 | 0.97, 0.89 | 0.63, 0.34 | 0.82, 0.76 | 0.48, 0.34 | 1.16 |
| volume, tone mapped | 4 | 1.20, 1.14 | 0.72, 0.49 | 0.94, 0.84 | 0.52, 0.42 | 1.28 |
| volume, shaded | 4 | 1.11, 1.06 | 0.70, 0.41 | 0.93, 0.85 | 0.53, 0.40 | 1.17 |
| volume, isosurface | 4 | 1.06, 1.00 | 0.69, 0.37 | 0.86, 0.80 | 0.52, 0.34 | 1.25 |
| volume, maximum projection | 4 | 1.29, 1.14 | 0.59, 0.69 | 0.93, 0.90 | 0.45, 0.48 | 1.39 |
| splats, 30,000 | 4 | 7.01, 5.81 | 1.39, 5.70 | 5.52, 5.19 | 0.46, 5.06 | 1.27 |

Before and after on GL, the tree at `145ae993` against the tip of the branch (4 pairs each; 10 for lines, shaded and isosurface volumes and splats; 9 for the gallery and the overlay; 3 for the rows after the splats):

| Scene | Runs | Before total, minimum | Before CPU, wait | After total, minimum | After CPU, wait | After over before |
|---|---|---|---|---|---|---|
| water, lake to the horizon | 4 | 3.66, 2.53 | 2.25, 1.42 | 1.98, 1.81 | 1.61, 0.36 | 0.54 |
| water, river | 4 | 3.46, 1.89 | 2.30, 1.18 | 1.56, 1.39 | 1.24, 0.31 | 0.45 |
| mirror on a wall, sun shadow | 4 | 3.31, 2.28 | 2.40, 0.77 | 1.93, 1.71 | 1.74, 0.19 | 0.58 |
| particles, 20,000 lines | 10 | 2.18, 1.83 | 1.74, 0.42 | 2.33, 1.86 | 1.75, 0.60 | 1.07 |
| volume, default style | 4 | 1.16, 1.08 | 0.65, 0.51 | 1.00, 0.89 | 0.65, 0.35 | 0.86 |
| volume, tone mapped | 4 | 1.35, 1.29 | 0.69, 0.66 | 1.21, 1.09 | 0.69, 0.51 | 0.90 |
| volume, shaded | 10 | 1.29, 1.18 | 0.69, 0.58 | 1.20, 1.05 | 0.70, 0.49 | 0.93 |
| volume, isosurface | 10 | 1.06, 1.00 | 0.69, 0.38 | 1.11, 1.00 | 0.72, 0.38 | 1.04 |
| volume, maximum projection | 4 | 1.52, 1.40 | 0.63, 0.89 | 1.19, 1.13 | 0.60, 0.58 | 0.78 |
| splats, 30,000 | 10 | 8.08, 5.83 | 1.78, 6.18 | 7.57, 5.96 | 1.52, 6.01 | 0.94 |
| terrain, 4 layers | 3 | 0.76, 0.66 | 0.60, 0.16 | 0.77, 0.66 | 0.61, 0.16 | 1.02 |
| forest mix, no shadow | 3 | 1.06, 0.99 | 0.76, 0.30 | 1.03, 0.97 | 0.76, 0.26 | 0.97 |
| glTF gallery, 150 busts | 9 | 2.31, 1.73 | 1.52, 0.67 | 1.99, 1.71 | 1.29, 0.64 | 0.86 |
| glass sphere over stripes | 3 | 0.93, 0.83 | 0.71, 0.22 | 0.89, 0.84 | 0.70, 0.20 | 0.95 |
| particles, 20,000 additive sprites | 3 | 3.19, 2.22 | 1.89, 1.35 | 3.29, 2.18 | 1.76, 1.53 | 1.03 |
| overlay, HUD and 42 widgets | 9 | 3.21, 2.39 | 2.53, 0.67 | 3.15, 2.49 | 2.54, 0.61 | 0.98 |
| lake and 150 spheres | 3 | 8.84, 6.77 | 6.99, 1.85 | 6.08, 4.16 | 5.38, 0.70 | 0.69 |
| mirror and 150 spheres | 3 | 4.34, 4.05 | 3.71, 0.63 | 3.57, 2.84 | 3.13, 0.39 | 0.82 |

Water, the mirror, volumes and 20,000 lines are inside 30 per cent of WebGPU on the median of the pairs, with two exceptions that sit just outside it: the lake (1.31) and the maximum projection volume (1.39). Splats are at 1.27 in the pairs above;
the GL medians of the before and after runs (7.26 and 7.57 ms) are 1.31 and 1.37 of the WebGPU median of 5.52. The pictures of every scene of the two tables, drawn at 320 by 180 on llvmpipe by the old tree and the new one, are identical (largest difference 0 of 255).

### What was found, in the order it was removed

Each is one commit with its own tests; the numbers are alternating runs of the tree before the commit and the tree after it.

1. The mirror views were left in the driver until the end of the frame (`92aa5320`). A lake frame made its mirror view and then recorded the viewer's view, and radeonsi held both until the frame was finished: the GPU's time for the mirror view
   serialised is 0.02 ms (a `GL_TIME_ELAPSED` query between two `glFinish` calls: reflections 0.018 ms, the viewer's opaque phase 0.013, its transparent phase 0.23), and the frame still waited 1.4 ms after `OnDraw` returned. `renderReflections` now calls `render.resources.flush()`
   after the mirror views of a frame that drew any, so that the GPU draws the atlas while the CPU records the viewer's view. Lake 4.03 to 3.02 ms, river 2.82 to 2.03, mirror 3.40 to 2.83 (5 pairs); the lake's wait goes from 1.61 to 0.87 ms.
   A flush after the viewer's opaque phase as well gives 3.00 and 3.00 ms (3 runs each), and 5 alternating runs without the atlas's mip levels or with order-independent transparency off are within the spread of the runs.
2. A mirror frame worked out again what the frame before had worked out of the same scene (`e4285565`, `5f4471ed`). `renderSet` kept one set of records, so the viewer's view and the mirror's each evicted the other's every frame; it keeps the last six (and at most 20,000 records, `RECORD_MEMO_ROWS`). With the material pool merged, `_layoutMemo` is kept for each view as well (by the mask, projection and viewport of the view), and `_orderMemo` for each of the last six sets, so a moving camera reuses a view's layout and order while a mirror's view is drawn between two frames of the viewer's.
   Which shapes a mirror view draws apart from a shared draw, where each shape is and how far it reaches, and what the frustum of a camera keeps (the last 8) are kept with the walk (`GatheredPaths.derive`) instead of in the frame's state; a scene with one mirror
   looks for no mirror in a mirror's view (`ReflectionPlanner._inside` ran every frame); a mirror whose camera, plane and rectangle are those of the frame before keeps its `MirrorView`; its plane and corners in the world are kept while its matrix is the same.
   CPU of `OnDraw` on the lake 2.85 to 2.27 ms, mirror 2.60 to 2.30, river 1.81 to 1.52 (5 pairs). With the first cause the lake goes from 3.66 to 1.98 ms, the river 3.46 to 1.56 and the mirror 3.31 to 1.93 (4 pairs); the lake and 150 spheres from 8.84 to 6.08 (3 pairs).
3. The volume march asked the volume's texture for its size at every sample (`73b4499d`). `inside()` called `textureSize(uVolume, 0)` in each iteration of the march, which radeonsi issues as a texture fetch of its own. The size is in the block as `uVoxels`.
   GPU time of the frame (a `GL_TIME_ELAPSED` query on the whole frame): default style 0.41 to 0.25 ms, tone mapped 0.55 to 0.38, shaded 0.46 to 0.32, maximum projection 0.74 to 0.48, isosurface 0.27 unchanged. Frame totals in the table above: default 1.16 to 1.00, tone mapped 1.35 to 1.21, shaded 1.29 to 1.20, maximum 1.52 to 1.19.
   `gl_FragDepth` written for every fragment costs nothing measurable (the same frame without it, 0.244 against 0.243 ms), and moving the division of each sample's texture coordinate out of the loop changes the maximum projection by 3 per cent, so neither is in the tree.
4. Splats (`ea6e002f`). A draw packed all the harmonics (30,000 by 16 floats, clipped) to read their width (0.26 ms of CPU a frame, now 0.01), the vertex stage evaluated the harmonics in all four vertices of a quad where two carry the flat colour, and a large draw
   waited for the end of the frame to be sent (`SEND_AT`, 4096 splats). The CPU of the splat frame inside `OnDraw` is 0.5 ms shorter measured by wall clock (2.32 to 1.80 ms with the timing wrappers in), the GPU time of the frame 5.6 to 5.5 ms, and the frame total in the
   harness moves 1 to 6 per cent (7.36 to 7.26 ms in 4 pairs, 8.08 to 7.57 ms in 10): the GPU's 5.5 ms is the fill of 30,000 large quads.
5. 20,000 line particles are inside the rule without a change (2.00 against 1.97 ms, ratio 1.01 in 4 pairs; the sweep measured 1.32, with a GL wait of 0.77 ms where it is 0.27 here). Drawing them as strips of quads as the wide lines are (`LINEQUAD`, a width of 1.0001 pixels) takes 2.21 against 1.96 ms, so lines of a pixel stay lines.

### What is left, and why it is not in these files

- The lake is 0.5 ms over WebGPU (1.98 against 1.49): CPU 1.61 against 1.22. By wall clock around the calls, per frame: `shaderRenderOpaque` 0.45 ms for the three cylinders drawn in each of the two views, in `shapedraw` and `variantdraw`; `setupViewLighting` 0.31 for two views,
  of which `configure_light_from_node` and the light block upload are 0.1: the lights block is one buffer that each view writes in its own eye space;
  the blended phase 0.3 to 0.4, of which OIT's begin and end are 0.13 to 0.17 (only self-drawing shapes are planned in the blended run, `plan_run(own_only=True)`, so the water goes through `Shape.RenderTransparent`). These are the material pool, uniform pooling and records work of another branch, and are left to it.
- The maximum projection volume is 1.39 of WebGPU: CPU 0.59 against 0.45, which is the base cost of a frame (`prepareViews`, `setupViewLighting`, the pass's own overhead; a terrain frame is 0.6), and wait 0.69 against 0.48 for a GPU time of 0.47 ms.
- A GPU-bound frame costs the GL harness 1 ms of CPU that the WebGPU one does not pay. Splats at 30,000: GL `OnDraw` 1.67 ms (0.76 with the thread spinning on a fence in place of sleeping in `glFinish`), total 7.68 against 6.35 ms (4 alternating pairs of each, `SPIN`),
  WebGPU 0.46. The same Python takes 3 to 4 times as long in the splat frame (`Frustum.fromViewingMatrix` 0.035 ms in a terrain frame and 0.144 in the splat frame), and the harness's numbers for GPU-bound GL frames carry it.

## Interface review fixes (branch `fix-interface`, cut from `rendering-backends` at `9fd6ad9d`, 2026-11-23)

An independent review of the interface and the GL and GLES backends gave 25 findings. What changed,
by the review's numbers:

- 1: a thread with no activation answers the backend of the activation a context entered last in the
  process and has not closed, then `OPENGLCONTEXT_API`. The list of entered activations is weak and
  ordered; `close()` drops an entry. A loader thread of an ES process whose context came from its
  definition no longer imports `OpenGL.GL` (`tests/unit/loading/test_loader_thread_backend.py`). A process
  drawing with contexts of two APIs at once gives such a thread the API of the one entered last.
- 2, 5, 17: `GLStateCache.clear_buffers` with a stencil value forgets the applied state; `set_scissor`, the
  scissor scope and `bind_read_framebuffer` call `before_change` before the call that changes state.
- 3: the upload thread enters `Activation.derive()`, an activation of the same backend with a state cache of
  its own that closes with the owner. `Activation.state()` is made at the first ask without a lock; each
  activation is entered by one thread at a time.
- 4: `RenderCapabilities.detect` drops the answers of a context that is torn down.
- 6, 7: `DrawKit.has` and the uniform buffer offset alignment are kept in `render.backend.memo(owner)`, a table
  of the calling thread's activation, so each context is asked once. `Mesh` keeps its own base-vertex answer.
- 8: `FlatPass.__call__` clears the pipeline cache's `before_change` when the frame ends. The thread-local
  keeps its activation strongly: `activate()` returns the activation for its caller to close and callers drop
  the result, so a weak thread-local would end claims early.
- 9: the `try` in `Context.__init__` covers the window system's creation.
- 10: `DeviceUnavailable`, `DeviceClosed` and `SurfaceLost` are the `render.device` classes; `renderapi.rhi`
  re-exports them.
- 11: `UniformBuffer`, `UniformKit`, the depth probe, `read_buffer`, `read_pixels_rgb` and `read_texture_rgba` are
  written once in `backends/common` over a binding that `gl` and `gles` name.
- 12: `tools/gl_surface.py` `BACKEND_IMPORTERS` lists the 14 WebGPU pass modules that import
  `backends.webgpu`; `test_backend_boundary.py` refuses any other module outside `backends/` that imports
  `backends.gl`, `backends.gles` or `backends.webgpu`.
- 13, 14, 15, 16, 18, 19, 20, 22, 23: the tolerance of `check_block_size`; a deleted `Buffer` binds buffer 0;
  the ES `compile_program` deletes a failed program and its shaders; `report_once` names the API and keys on the
  renderer; `UniformField(array=True)`; a target's attachment includes the object; a scratch state cache for each
  thread; `geometry_stage` on `gl` without `GL_ARB_geometry_shader4`; `for_api` takes an `RLock`.
- 21: the viewport is remembered for reads until `forget_framebuffers()`; the `render.state` docstring says so.
- 25: the status line above.

Left open, with the reason:

- A rule for backend-package imports in `openglcontext-checks`: OGC171 names APIs, not packages of this
  project, and the check lives in `tools/gl_surface.py` and its test.
- PyOpenGL's `compileShader` and `compileProgram` leave a failed shader and program in the driver, which the desktop
  path uses. The fix is in PyOpenGL.
- 24: `OpenGLContext.context` no longer re-exports `OpenGL.GL` names, which an ES process cannot import. Nothing in
  the workspace reads them from there.

Cost, llvmpipe, 320 by 180, 150 spheres and a floor, `OnDraw` CPU in thread time, median of runs against
`9fd6ad9d` (alternating, 3 runs; 9 for shadows): no shadows 6.95 ms before and 6.87 after, sun shadows 7.45 and 7.64,
points, lines and text 7.69 and 7.65. A cProfile of 60 shadow frames makes the same number of calls before and
after, 275,821 and 275,881, the 60 extra being `Activation.enter` once a frame. The hot paths are unchanged:
`DrawKit.has` is not called in these scenes except once a frame for `glMultiDrawArrays` in the third.

## Spikes (phase 0)

| | Question | Done when |
|---|---|---|
| S1 | Does the engine's ES path (`OpenGL.GLES3` only, no desktop module) run on ANGLE on Windows, and which display does its `egl` window system open there? | `test_gles_without_desktop_gl.py` green on ANGLE, or a recorded reason the window system needs another display call |
| S2 | closed 2026-11-21: WGSL is written by hand beside the GLSL (section above) | |
| S3 | Does wgpu-py present into the engine's GLFW and Qt windows, and from which threads can it be called? | a window clears to a colour; thread rules written down |
| S4 | What ES level does ANGLE's Metal backend reach on macOS, and which ES devices can the project reach for the compile gate (Raspberry Pi 4 and 5 through Mesa, an Android device, llvmpipe)? | each device's ES version and the shader gate run on it |

## Open questions

- Whether `mediump` precision is worth a per-shader override on phones. It needs a
  device to measure on.
- Which of the geometry-shader-free replacements (instanced quads, compute
  expansion) the multiview strategy takes under WebGPU.

## Documentation

Each phase's user-visible change updates `docs/` in the same commit: the `api`
field and `OPENGLCONTEXT_API` in `docs/profiles.rst`, the window-system matrix in
`docs/backends.rst`, `docs/structure.rst` and the directory map in `CLAUDE.md` for
`renderapi/`, and PyOpenGL's own docs for the platform and `GLES3` changes.

## Relationship to other plans

- [WINDOWSYSTEM-COMPOSITION.md](WINDOWSYSTEM-COMPOSITION.md) separates the window
  system from the context. `api` is the second independent choice on the definition.
- [CORE-PROFILE-DEFAULT.md](CORE-PROFILE-DEFAULT.md) and
  [CORE-PROFILE-COMPATIBILITY.md](CORE-PROFILE-COMPATIBILITY.md) moved rendering
  onto shaders and buffers, the shape every API here shares.
- [OFFSCREEN-EGL-CONTEXT.md](OFFSCREEN-EGL-CONTEXT.md) provides the EGL device
  selection the ES test lane runs on.
- [FRAME-TIME-HEADROOM.md](FRAME-TIME-HEADROOM.md) is the CPU-cost baseline the
  interface is measured against.
- [MULTI-VIEW-RENDERING.md](MULTI-VIEW-RENDERING.md) owns the geometry-stage
  strategy that WebGPU needs replaced.

## Landed: the GL family (2026-11-21)

`ContextDefinition.api` is `'gl'` (default) or `'gles'`, from `OPENGLCONTEXT_API`. The user
documentation is `docs/renderapi.rst`.

| Phase | What | Where |
|---|---|---|
| 1 | `RenderCapabilities`: API, version, shading language, extensions, limits, 32 named features; `ShadowCapabilities` and the instancing capabilities read it; an ES version string no longer parses as 3.3 | `render/capabilities.py` |
| 2 | ES contexts through EGL and GLFW; ES versions tried 3.2 down to 3.0; window systems refused by name; `es_context`, `es_window`, `hidden_window(api=)`, `scene_context(api=)` | `renderapi/contexts.py`, `windowsystem/egl.py`, `windowsystem/glfw.py`, `testing/` |
| 3 | `ShaderDialect` and `render.shading.compileShader`; all 47 shader files compile on ES 3.2; every engine compile goes through it | `backends/gl/dialect.py`, `backends/gles/dialect.py`, `render/shading.py` |
| 4 | The desktop-only calls of the table above, replaced where the engine makes them | `render/immediate.py`, `render/depthprobe.py` |
| 5 | Fallbacks: wireframe on ES draws filled, picking depth by a depth probe, RGBA float uploads for RGBA16F, byte uploads for R8 | the passes and nodes named in the commits |
| 6 | Parity and speed, below | `tests/unit/backends/test_es_parity.py` |

PyOpenGL fixes made on the way: `OpenGL.GLES3` exports ES 3.2 (`8ef46254`), and the ES path no longer
sends desktop pixel-store state to an ES context (`f96bf753`), which had left a stale `GL_INVALID_ENUM`
that a later unrelated call reported. That was the cause of one intermittent bloom failure and of an
intermittent depth-probe failure.

### Picture parity

`tests/unit/backends/test_es_parity.py` renders 21 scenes on desktop GL and on ES on the same device and
compares the pictures; every scene is pixel-identical (llvmpipe): box, sphere, cone, cylinder,
two lights, spot light, textured, vertex colours, lines, points, fog, background, shadows,
transparency, bloom, image-based light, a metallic PBR mesh, transmission, order-independent
transparency, instancing and text. An error the engine logs during either render fails the test.
The existing GL suites also run on ES (`OPENGLCONTEXT_API=gles`): of the 77 `*_gl.py` render
test files, 132 tests failed at first and the ES-specific causes found were fixed in the engine
(`glReadPixels` of depth, `glDrawBuffers` lists, `R8` uploads, `glGetTexImage`, RGB float
uploads), with the rest being tests that read RGB or desktop-only state directly.

Whole `tests/unit` run on llvmpipe, 2026-11-21: 217 failures on ES at the first full run, 7 at
the last, against 8 on desktop GL. The engine causes fixed after the first run: compute and GPU
culling asked the extension list (ES 3.1 has them as core), `compileShader` left a list of
source strings untranslated, `glsl_version()` could not read an ES string, non-power-of-two
textures were resized on ES, and the planar-reflection planner stopped asking for frames one
frame before a mirror seen in a mirror was drawn into the mirror that shows it. The seven that
remain on ES: `test_multisampling` and `test_x3d_movie_demo` (and on desktop, with
`test_movietexture` and `test_gltf_texture_video`) need a hardware rasteriser and pass on the
Radeon 8060S; four physics tutorial tests wait on a ball falling within a time limit and fail
under the load of a full run; `test_x3d_particles_gl::test_a_line_is_drawn_as_wide_as_its_line_properties`
counts 7 pixels against a lower bound of 8 in a full run and passes alone and in the V to X
files.

### Speed (Radeon 8060S through EGL, `glFinish` per frame, runs locked under the bench lock and alternated)

| Scene | Desktop GL | OpenGL ES | WebGPU (RADV) |
|---|---|---|---|
| 150 lit spheres and a floor, 1280 by 720, shadows on | 12.32, 12.32, 12.33 ms | 12.31, 12.23, 12.12 ms | not drawn |
| the same with bloom | 12.23, 12.78, 13.14 ms | 12.85, 12.91, 12.78 ms | not drawn |
| 500 shapes, 640 by 360 (CPU bound) | 34.07, 34.41, 34.23 ms | 33.99, 34.29, 34.23 ms | not measured |
| 150 spheres and a floor, 1280 by 720, no shadows or image-based light | 9.10, 9.41, 9.23 ms | 9.33, 9.28, 9.30 ms | 7.57, 7.55, 7.59 ms |

The desktop GL path of this branch against `develop` at the start of the work, same device and
method: 150 spheres 12.33, 12.03, 12.07 ms against 12.37, 12.23, 12.08 ms; 500 shapes 33.74,
33.81, 33.96 ms against 34.12, 33.89, 33.56 ms. WebGPU draws less than GL (no shadows, image-based
light or picking), so its row compares the work it does and no more.

### Known issues and limits

- ES draws wireframe and point shading, and the teapot's unsolid look, filled.
- A pick with no selection buffer reports depth 1.0 on ES.
- An ES-only platform such as ANGLE on Windows has no `OpenGL.GL` library. The engine's ES path
  calls `OpenGL.GLES3` only (phase 11, "Status"); it has not been run on ANGLE or Android.
- GLFW and EGL are the only window systems that make ES contexts. The GLFW path is covered by
  tests of its hints. On 2026-11-22, with a monitor connected, a GLFW window with an OpenGL ES 3.2
  context on the Radeon 8060S (radeonsi, through EGL and `OpenGL.GLES3`) ran `oglc-view --api gles`
  for 40 frames; its 3839 by 2160 capture is identical to desktop GL's (0 of 255).
- The Mesa on-disk shader cache is keyed by source text, so an ES context can be handed a desktop
  compile of the same string and accept it. A test that checks a translation asserts what the engine
  sends the driver.
- `OpenGL/GLES3/__init__.pyi` omits the GLES2 core and ES 3.2 names, which a checker reads as `Any`.

## WebGPU status (branch `rendering-backends-wgpu`, 2026-11-21)

`api='webgpu'` renders scenes through wgpu with no GL context. Phases 7 and 8
landed in a first cut that does not port the GL passes: the RHI exists and has
one implementation, and one pass is written against it.

What exists:

- `renderapi/rhi.py`: buffer, texture, sampler, pipeline description, bind group
  (with dynamic offsets), render pass, frame and device. `renderapi/webgpu/device.py`
  implements it over wgpu-py. Adapter choice is `OPENGLCONTEXT_WEBGPU_ADAPTER`, then
  `LIBGL_ALWAYS_SOFTWARE`.
- `windowsystem/webgpu.py`: a device and offscreen colour and depth targets, `readFrame()`,
  resize and release. `Context` makes its GL calls (`glFlush`, `glViewport`) only where
  the window system draws with GL (`drawsWithGL`).
- `passes/webgpuscene.py` and `passes/webgpupass.py`, with `shaders/pbr_lit.wgsl`: the
  shapes' triangles from `meshArrays()`, the GL pass's camera, light records
  (`configure_light_from_node`), material factors, ambient rule and display settings;
  directional, point and spot lights and the headlight; vertex colours; PixelTexture and
  ImageTexture; exposure, the four tone curves and sRGB; blended shapes back to front.
- Mesh buffers and textures are reused while their arrays and texels are equal to what was
  uploaded; one object buffer and cached bind groups serve every draw of a frame.

Measured (llvmpipe for GL, lavapipe for WebGPU, 96 by 96, image-based light off):

| Scenes | Largest channel difference | Mean difference |
|---|---|---|
| box, sphere, cone, cylinder, two lights, spot light, headlight, textured, image texture, vertex colours, transparency, moved shapes | 1 of 255 | under 0.02 |
| the sphere with exposure 2.5 and with the hill, neutral and no tone curve | 1 of 255 | under 0.02 |
| points, text (5 scenes, identical) | 1 of 255 | under 0.02 |

CPU cost of a frame of unique shapes on a 32 by 32 target (WebGPU over GL, median of 40
frames, instancing off in GL): 0.96 at 25 shapes, 1.02 at 100, 1.05 at 400. GPU frame time
was not measured: the GPU was in use by another job (busy 76%, a walkthrough holding the
bench lock), which the benchmark protocol rules out. GL's instancing has no WebGPU counterpart
yet, so a scene of many identical shapes costs more draws on WebGPU than on GL.

Increment 2026-11-21: the bound gradient `Background` and `Fog` (linear, exponential) draw. Five sky and fog scenes
match desktop GL to 1 of 255 (mean under 0.08). The background is a sphere of strips drawn at the far plane
with the view's rotation; fog is applied in the order `pbr.frag`'s `finished()` has it.

Increment 2026-11-21 (lines, points, text): `IndexedLineSet` is a line list (one pixel wide), `PointSet` is
instanced quads sized by `x3dPointSize`, and `Text` in the `texture` font is quads over an atlas of lines drawn by
Pillow (`passes/webgputext.py`; the packing and the drawing are the GL font's own, the page textures are
device textures). Fog and the display step are applied in the GL line and point shaders' order. The RHI texture
`write` takes a region. Parity over the 31 scenes: 21 identical, text in all 5 scenes identical, points within 1
of 255, line scenes differ at 1 or 2 end pixels (up to 255 there; the diamond-exit rule of GL and Vulkan's end
rule disagree), the rest as before. Not drawn: line width and dashes, point textures,
X3D's `LineSet`, `Polyline2D`, `Arc2D` and the other line and point nodes.

Increment 2026-11-21 (shadows): spot and directional lights cast shadows (`passes/webgpushadow.py`, the `Shadows`
block and group 2 of `shaders/pbr_lit.wgsl`). The depth passes run before the colour pass into one depth32float
array, a layer for each spot light and each cascade, with the matrices, bias terms, normal offset, fade, intensity
and 3 by 3 / 5 by 5 filtering of `_shadow_inc.glsl`; the soft spot shadow is the same blocker search and filter radius.
The pure parts of `shadowmixin` (`casts_shadow`, `light_depth_bias`, `shadow_intensity`, `per_light_shadow_resolution`,
the caster geometry, the spot fit) moved to `shadowmath` for the planner to share. The RHI gained depth array
textures, a depth-only pass into one layer, comparison samplers, a pipeline depth bias and a dynamic frame binding.
Scenes with a `Viewpoint` or `NavigationInfo` now bind them as GL does. Parity over the 40 scenes: 30 identical, the
nine shadow scenes at most 1 of 255 (mean under 0.001). Point-light shadows and a spot wider than
one perspective map (a cube map on GL) came after. Not drawn: shadows of lines, points and text, the far-interval option.

Increment 2026-11-21 (analytic sky): `ibl` `analytic`, `auto` and `full` draw `pbr.frag`'s iblMode 1 (the studio
gradient for diffuse and reflection, Karis' split-sum fit, `iblIntensity`, `iblStudioFill`; off for a document's own lighting), with the
camera's eye-to-world matrix in the `Frame` block. Six parity scenes (diffuse sphere, metal, rough metal, no lights,
two lights, half strength): identical to GL, largest difference 0 of 255.

Increment 2026-11-21 (bloom): the frame is drawn as linear HDR into rgba16float (`Frame.extras.w`), then `shaders/bloom.wgsl`
runs the bright pass, ten blur passes between two half-size targets and the composite (tone curve, sRGB where the frame is
encoded), with `bloom.py`'s threshold, strength and iteration count. An emissive colour is now scaled by `emissiveStrength`
on WebGPU as on GL. Five parity scenes (glowing sphere, two spheres, a stronger exposure, the hill curve, a lit sphere with
nothing bright): at most 1 of 255, mean under 0.004. Desktop GL draws a gradient `Background` lighter with bloom on (its sky
shader does not know `hdrOutput`, so the composite tone-maps display colours as if they were linear); WebGPU keeps the sky as
it is without bloom, and the pair is not a parity scene. That GL behaviour is open.

Frame cost, 2026-11-21 (Radeon 8060S, RADV for WebGPU and radeonsi for GL on a surfaceless EGL context, 1280 by 720, 150 lit
spheres under a sun and a floor, image-based light off, `glFinish` and `queue.on_submitted_work_done_sync()` after each
frame, 80 frames a run, GPU idle before each run (gtt 108 MB, busy 0 to 5%), three alternating pairs under the bench lock,
median of the three run medians; the runs are in the table):

| Scene | GL ms | WebGPU ms | Run medians GL | Run medians WebGPU |
|---|---|---|---|---|
| spheres and floor, shadows off | 4.71 | 1.64 | 4.78, 4.70, 4.71 | 1.73, 1.64, 1.62 |
| the same with shadows (sun, two cascades, 2048) | 8.02 | 7.13 | 8.01, 8.02, 8.06 | 8.08, 6.16, 7.13 |
| spheres, floor, 3000 points, 200 line segments, ten text lines, shadows off | 5.84 | 1.94 | 5.84, 5.69, 7.22 | 3.36, 1.94, 1.92 |

With bloom on (spheres and floor, shadows off, same method, 1280 by 720): GL 6.83 ms (6.49, 6.83, 7.80), WebGPU 2.93 ms (3.18, 2.93, 2.79).
The WebGPU shadows runs vary from 6.2 to 8.1 ms (p90 to 15.8 ms); GL's from 8.0 to 8.1. GL batches the spheres into
instanced draws. What a shape draws with (mesh, material block,
texture, order) is kept on the shape's cache holder, dependent on every field of the shape and the nodes it holds; paths
are kept between frames so their transforms hit the scenegraph's cache; model-view and normal matrices are worked out for
all shapes in one NumPy call. Before that the same scene cost 11.8 ms on WebGPU (CPU bound, per-shape matrix, material and
array work).

Increment 2026-11-21 (capture): `capture.read_back_buffer`, `capture_to_png` and `SettleCapture` take the context and read
the window system's frame where it does not draw with GL; the F2 screenshot, `OnSaveImage` and the auto-exit capture
pass it. The base loop draws `OPENGLCONTEXT_AUTO_EXIT_FRAMES` frames in an offscreen window system (`tests/unit/backends/webgpu/test_webgpu_capture.py`,
including a subprocess run of a context under the loop).

Increment 2026-11-21 (material maps, branch `wgpu-parity`): a lit draw samples the base colour, metallic-roughness, normal,
occlusion, emissive and light maps of its material (`pbrpass.drawn_material`'s `textures`, so a PhysicalMaterial's own maps and an
appearance's `texture` both read), each through `texturemapping`'s coordinate set and transform and the texture's own
filters, edge rules and mip levels (`sampler.sampler_of`; the RHI texture and sampler gained mip levels, a minification
filter and a wrap for t). Six textures and six samplers sit in the object group (7 of the 16 a stage allows with the shadow array);
lines, points, backgrounds and depth passes bind a group of the object block alone. Tangents and the second coordinate set are a
second vertex buffer, bound only for a draw with a normal map or a channel on TEXCOORD_1, and `PBRMesh.meshArrays()` now answers them.
The appearance's `alphaMode` is read as GL reads it: `BLEND` sorts and blends, `MASK` discards under `alphaCutoff`, `OPAQUE` ignores
the material's transparency. Nineteen parity scenes (each map alone, all together, texture transforms by label, a second
coordinate set, clamped and repeated edges, a minified noise map, four alpha modes): at most 2 of 255, mean under 0.04. A sphere with a point light and a normal map differs
from GL at the terminator (up to 18 of 255) because GL shadows it from the point light.

Increment 2026-11-21 (instancing, branch `wgpu-parity`): opaque shapes that share a mesh, textures, mapping, culling and winding draw
as one instanced draw (`instancing.build_instance_groups`, `OPENGLCONTEXT_INSTANCE_MIN`, the `instancing` field). Each instance is
a 192-byte record (model-view, normal matrix, material factors) of a storage buffer read by `instance_index`, so a group takes any
number of materials; shadow casters of one mesh are one draw per map from a table of matrices. Geometries with equal triangles share
one device mesh (`webgpuscene.content_key`). `InstancedShape` draws its placements, an empty one draws nothing, and a shape under a
mirroring matrix has its winding turned (a group splits by it). Eight parity scenes, at most 2 of 255.

Frame cost with instancing, 2026-11-21 (Radeon 8060S, RADV for WebGPU and radeonsi for GL, surfaceless EGL, 1280 by 720, spheres of one radius
and a floor under a sun, image-based light off, completion waited for after each frame, 60 frames a run, three alternating runs under the
bench lock with the GPU idle before each, median of the run medians in ms):

| Scene | GL, instancing off | WebGPU, off | GL, on | WebGPU, on |
|---|---|---|---|---|
| 150 spheres, no shadows | 9.97 | 1.37 | 4.95 | 1.14 |
| 150 spheres, sun shadow (2 cascades, 2048) | 13.04 | 4.41 | 8.42 | 3.13 |
| 1500 spheres, no shadows | | | 49.73 | 9.84 |
| 1500 spheres, sun shadow | | | 65.06 | 24.96 |

WebGPU without instancing draws one shape at a time at 1.37 ms against 1.56 ms before the maps and instancing work (CPU time of a frame 1.30 ms against
1.43 ms); the 150 shapes are 2 draws with it.

Increment 2026-11-21 (backgrounds, branch `wgpu-parity`): `Background`, `TextureBackground` and `CubeBackground` draw their image sides (a quad each, blended
over the gradient, X3D or cube-map layout, mip levels), `HDRBackground` draws its panorama from an `rgba16float` texture at the node's, the context's and the
frame's exposure, and `transparency` blends the gradient at `1 - transparency` over a target cleared to transparent black. The sides and the panorama are drawn
at the far plane, so a view whose far plane is nearer than the GL pass's cube of 100 units still sees them. Eleven parity scenes, at most 1 of 255; the three
that blend at a fraction or tone-map a half float differ by 1 over much of the picture (mean up to 0.9). The panorama does not light the scene on WebGPU.

Increment 2026-11-21 (point-light shadows, branch `wgpu-parity`): a point light, and a spot wider than one perspective map, cast through a cube
(`texture_depth_cube_array`, six layers a cube, half the resolution of the other maps, near and far fitted to the caster distances as in `shadowmixin`,
one comparison tap). A face is drawn with the projection's y negated so that its first row is GL's, which made the six GL face views usable as they
are. The RHI gained textures of cubes and the `depth-cube-array` binding. Every shadow map, spot and cascade included, now draws only the casters whose
bounding boxes are in its frustum (`inside_frustum`), instanced casters by their matrices that are. Eight parity scenes (a point light, with a sun,
at half intensity, a wide spot, a light in a room of six walls, instanced casters, four lights, one without a shadow), at most 1 of 255, and the sphere with
a point light and a normal map that differed from GL at the terminator now matches with shadows on.
GPU frame time of the cube passes was not measured: another job held the GPU (busy 71%). CPU time of `prepare` for 150 spheres under a sun shadow is 2.83 ms against 2.48 ms before the culling, and 38.3 ms against 38.8 ms for 1500.

Increment 2026-11-21 (environment probe, branch `wgpu-parity`): `ibl` `full`, and `auto` on a hardware adapter, light a surface from a
prefiltered probe built on the device (`passes/webgpuibl.py`, `shaders/ibl.wgsl`, group 3 of `pbr_lit.wgsl`): a 32 texel irradiance cube, a
128 texel specular cube of 5 roughness levels and a 256 texel BRDF table, drawn as full-screen passes into one face and level at a time.
The environment is chosen as `IBLProbe` chooses it: the scene's ImageBasedLight or EnvironmentLight (convolved chains read at each
roughness's level, a single image filtered, rotation and intensity applied), the registered panorama, the `OPENGLCONTEXT_ENV_CUBEMAP`
face set, then the studio. The RHI gained write by layer, a pass into one layer and mip level, bindings of float cube arrays, 2D arrays
and a range of levels, and float read-back by layer and level. Twelve parity scenes (panorama with and without a sun, half strength,
exposure 2, the studio with and without a sun, an image light, turned, with a sun, of one level, an EnvironmentLight, a face set): at most 1 of
255, mean under 0.01. Not done: the sheen albedo channel of the table (sheen is not drawn), a `GeneratedCubeMapTexture` environment, the
`global` false scope of an EnvironmentLight, zone probes, and the frame-rate adaptation of `auto`. A CubeBackground does not light on GL
either. Building the probe takes 1.5 to 2.1 s on lavapipe, and on the Radeon 8060S (RADV, GPU idle, under the bench lock) 311 ms for the
first build, which compiles the 7 pipelines, then 30 ms for the studio and 42 ms for a 1024 by 512 panorama. The CPU cost of a frame of 150 spheres
(lavapipe, 32 by 32, median of 40) is 22.0 to 22.8 ms with the change and 22.4 to 22.6 ms before it.

Increment 2026-11-21 (transmission, branch `wgpu-parity`): `PhysicalMaterial` glass draws as the GL pass draws it (`passes/webgpuglass.py`,
`shaders/transmission.wgsl`, `transmitted_light` of `pbr_lit.wgsl`). `transmission` `full` ends the colour pass after the opaque draws, copies the
target into an 8-bit backdrop with a mip chain (each level one bilinear read of the one above, which is what llvmpipe's `glGenerateMipmap` does
and matched GL exactly where a 2 by 2 box average and a weighted average of an odd side did not), and draws the glass in a second pass that keeps
colour and depth (the RHI render pass gained `keep_depth`), farthest first by origin depth; `blend` blends at opacity `1 - transmission` (at least 0.08);
`off` draws solid. The volume's thickness (times the draw's scale), attenuation and dispersion, the roughness and index blur of the mip level and the
index's F0 are `pbr.frag`'s. The glass is 32 bytes at the end of the `Mapping` block (176 bytes), so a glass draw is not instanced. The target
gained the sampled usage. Twenty parity scenes (clear, rough, full roughness, tinted, absorbing, half, high and low index, dispersive, scaled, two panes,
glass over and in front of a blended shape, behind a box, bloom, exposure, the probe, `blend`, `off`, a dielectric of index 2.4): at most 1 of 255,
mean under 0.03, and 0 of 255 for 16 of them. The CPU time of a frame of 150 spheres (lavapipe, 32 by 32, median of 40) is 21.9 and 22.1 ms with the change and 22.1 and 23.9 ms before it. Not done: the transmission and thickness maps, diffuse transmission, volume scatter and a view of
several tiles of one target.

Increment 2026-11-21 (order-independent transparency, branch `wgpu-parity`): `orderIndependentTransparency` (on by default) draws blended
surfaces through weighted blended targets (`passes/webgpuoit.py`, `shaders/oit.wgsl`, `fragment_weighted` of `pbr_lit.wgsl`) as `oit.py` does:
`rgba16float` accumulation of colour times opacity times weight with the product of `1 - a` in alpha, an `r16float` sum of `a w`, the opaque depth kept and
tested without writes, and a composite over the frame by (one, one-minus-src-alpha). The RHI pipeline gained further colour formats and the render pass
`extra_colors`. A frame is now a list of steps (colour, backdrop copy, weighted) that `plan_steps` builds, with runs of weighted draws and of draws that blend
in order (text) as `_weightingRuns` makes them. Blended draws are sorted by the eye-space z of the origin, the GL rule, where they were by the mean of the
vertices. Thirteen parity scenes (three overlapping veils in two orders, different opacities, in front of and behind a box, a pane that covers itself,
text between two runs, glass, a clear sky, bloom, exposure, the option off): 0 of 255 for all of them. A tie between the origins of two shapes is ordered by
the scene on WebGPU and by the GL pass's sort key on GL; the scenes avoid one. GPU frame time (Radeon 8060S, RADV, 1280 by 720, 60 overlapping
transparent spheres under a sun, completion waited for after each frame, 60 frames a run, GPU idle before each, three alternating runs under the bench
lock, median of the run medians): 2.15 ms with the option off, 2.20 ms on (runs 2.15, 2.15, 1.99 and 1.93, 2.33, 2.20).

Increment 2026-11-21 (picking, branch `wgpu-parity`): a frame with pointer events draws the surfaces once more into an `r32uint` id target, an `r32float`
depth target and a `depth32float` buffer (`passes/webgpupick.py`, `vertex_pick` and `fragment_pick` of `pbr_lit.wgsl`), each mesh on its own with its place in the frame's table
of paths as its first instance, and delivers the events through `_AsyncPickMixin._dispatchPickEvent` in the frame that took them. The event filter moved out of
`SelectionMixin` to `optimized_pick_events`. The depth target is a colour target because wgpu copies a depth texture only whole. The pass trims its projection's far plane
to `-101 * 1.01` where every shape has a bounding volume, as `greatestDepth` does, which makes the window depth the GL pass's (it differed by 0.003 before). The RHI
reads a region of a texture, `r32uint` and `depth32float`. Eight pick scenes of 25 points (a row of shapes, a veil in front of a box, glass, a shape that cannot be picked, a
cut-out, eight spheres of one instanced group, placements, text): the shape at every point and the depth within 1.8e-7 of GL's. Not done: lines, points and X3D layers are not picked, and the readback is synchronous (a texel
is a submit and a wait). Cost (Radeon 8060S, RADV, 1280 by 720, 150 spheres under a sun, shadows on, completion waited for, GPU idle, under the bench lock, median of 40
frames in each of three runs): 3.36, 3.36 and 3.58 ms a frame, and 7.53, 7.70 and 7.84 ms for a frame that takes one pick (150 draws one by one into the targets and two
texel reads). A frame with no event is unchanged: `prepare` for 1500 spheres is 16.8, 16.9 and 16.7 ms against 17.0, 16.6 and 16.7 ms before the work of this branch's
transparency and picking steps (lavapipe, median of 60).

Increment 2026-11-21 (material extensions, branch `wgpu-parity`): clearcoat (with its roughness and normal map), sheen, specular and `ior`,
iridescence, anisotropy, diffuse transmission, retroreflection, emissive strength, and the transmission and thickness maps are drawn with the
formulas of `pbr.frag` (`shaders/pbr_lit.wgsl`, `shaders/brdf_terms.wgsl` for the terms `ibl.wgsl` shares, `passes/webgpumaterial.py`). The factors
are at the end of the `Mapping` block; the 14 extension maps are the layers of one `rgba8unorm` array texture with mips, resampled bilinearly to the largest
map and read through the first map's sampler (GL reads each with its own; parity holds where the maps agree in size, and differs by up to 13 of 255 where one is
resampled by 4). The BRDF table's blue channel is the sheen directional albedo, 512 uniform samples of the Charlie lobe. Thirty-six parity scenes
(factors, each map alone, maps through a transform and a second coordinate set, instanced groups of one coat and of twelve): at most 1 of 255, mean under 0.08,
apart from the two sizes. `pbr.frag`'s `irF0FromIor` squares its ratio, since `pow` of a negative ratio is undefined and gave NaN on a GPU. Not done: volume scatter,
the retroreflection and scatter maps, `SpecularGlossinessMaterial`.

Increment 2026-11-21 (document lighting, branch `wgpu-parity`): a document's Material is drawn by X3D's Phong equation (per-light ambient intensity, X3D attenuation,
radius and linear spot cone, `shininess * 128`), with the `flat`, `gouraud` and `phong` shadings, the display values of a document (exposure, tone curve, linear light
only for `colorSpace` linear), light scope per draw, `TwoSidedMaterial` and back materials, `FillProperties` hatches and unfilled polygons, unlit documents, and baked
vertex light. The `point` and `wireframe` shadings draw the triangles' corners and edges: one instance a triangle, the vertices read from storage buffers of the mesh, a triangle
the draw's culling drops put beyond the far plane. `Object` grew to 208 bytes (the scope vector) and `Mapping` to 320. Thirty-three parity scenes: at most 1 of 255, mean under 0.08; points and
box edges identical; the edges of other meshes light pixels that differ from GL's by up to a pixel (coverage compared: no lit pixel is without a lit pixel of the other picture beside it,
counts of lit pixels within 12%). Not drawn: texture projectors, `MultiTexture`, cube and 3D textures, shading modes in the compatibility sense for lines and points.

Increment 2026-11-21 (shadow casters, branch `wgpu-parity`): `IndexedLineSet` and `PointSet` cast shadows as GL draws them into its depth maps (a one texel line list, point squares in map texels, no depth bias), and the four
shadow slots go to the spot and point lights whose `effectiveRange` reaches the camera frustum (`shadowmath.sphere_reaches_frustum`, which `shadowmixin._lightInView` calls as well). A `Text` casts nothing on GL and does not on WebGPU. Five parity scenes
(a line, points, a line beside a sphere, a line that does not cast, five lights of which three cannot reach the view): at most 1 of 255 for the points and the lights, 154 on at most 6 pixels for the lines, whose texels GL and Vulkan choose differently at a line's end.

Increment 2026-11-21 (picking, branch `wgpu-parity`): the pick readback is asynchronous. `Frame.read_texels` copies the texel under each event of both targets into a pooled `MAP_READ` buffer in the frame
that drew them, the device maps it when the frame is submitted, and `WebGPUPass.deliver_ready_picks` delivers the batches whose map has completed (`Readback.ready` reads the event wgpu-native's polling
thread sets on the buffer-map promise, a private attribute of wgpu-py 0.33) on the frames that follow, as `asyncpick` does with its fences; `flushAsyncPicks` (`Context.flushPendingPicks`) waits. Lines and points
are picked: `pick_line_vertex`, `pick_point_vertex` and `fragment_pick_stream` write the id kept in the draw's block. Ten pick scenes over a 5 by 5 grid, and 58 pixels across a line and 120 across a point set: the same
shape at every pixel as GL, depth within 1.2e-7. Not done: X3D layers, which are not drawn on WebGPU, so there is no layer to resolve a pick through.

Increment 2026-11-21 (environment scope and adaptation, branch `wgpu-parity`): an `EnvironmentLight` whose `global` is false lights only its group (`Object.scope.z`, read as `ibl_mode()` in `pbr_lit.wgsl`), and `ibl` `auto`
moves between `full` and `analytic` by the frame rate through `ibl.IBLController`, pinned for a named mode and a capture. Three parity scenes (scoped, global in a group, scoped under the analytic sky):
at most 1 of 255 against 51 and 164 before. Not done: a `GeneratedCubeMapTexture` environment and zone probes, which need the scene drawn into cubes (six frames from a point, with update modes and the wearer left out)
and the zones' weighting per draw; neither is drawn on WebGPU.

Increment 2026-11-21 (window, branch `wgpu-parity`): `Context(api='webgpu', windowsystem='glfw')` opens `webgpu-glfw` (`windowsystem/webgpuwindow.py`), a `GLFWWindowSystem` made with `CLIENT_API NO_API` that draws into
the offscreen targets of `WebGPUTargets` at the framebuffer's size and presents through `webgpupresent.Presenter` into an `rhi.Surface` (`renderapi/webgpu/surface.py` over wgpu's canvas context, made from the native
handles of the GLFW window). The Presenter chooses the format (`rgba8unorm`, `bgra8unorm`, other non-sRGB, sRGB decoded by `present.wgsl`) and the present mode (`fifo`, `mailbox`, `immediate` by `vsync`), configures
again on a resize or a changed mode or a lost surface, and copies by pixel with one full-screen draw. 59 tests cover the choices, the copy's pixels, resize, minimise, a lost surface, vsync, the window system's hints, sizes,
callbacks, swap and release, with a stand-in for GLFW and a surface made of a texture. **No window was opened in this increment. On 2026-11-22, with a monitor connected, `oglc-view --api webgpu` opened a GLFW window on Wayland and presented through wgpu's native surface on the Radeon 8060S (hardware adapter) for 40 frames at 3839 by 2160; the capture differs from desktop GL's in 5 of 8.3 million pixels by more than 8 of 255. Resizing by hand, X11, other platforms, a scaled display and input events have not been run.** Input events are
the GL GLFW window system's own callbacks.

Increment 2026-11-21 (texture layers, projectors, specular-glossiness, branch `wgpu-parity`): `MultiTexture`, a cube map and a 3D texture in an
appearance draw as `texturelayers.texture_layers` says (`texture_layered` of `pbr_lit.wgsl` is `_layers_inc.glsl`, `passes/webgpulayers.py` packs
the 496 byte chain at the end of `Mapping`): all 20 modes with split colour and alpha, sources, functions, `FACTOR`, per-layer coordinate sets and
transforms, `TextureCoordinateGenerator` in its 11 modes per fragment (`tex_gen_make` is `_texgen_inc.glsl`) and for the first coordinate set per vertex,
`TextureCoordinate3D` and `4D` and the bounds for a 3D texture, the reflected view for a cube map; in a `PhysicalMaterial`, an unlit material and a
document's Phong and Gouraud shading. The four 2D places, a cube array and a 3D texture are bindings 20 to 29 of group 1, so the lit pipelines need 20 sampled
textures and 17 samplers: the device now asks for 24 and 20 where the adapter offers more than the 16 WebGPU guarantees (every Vulkan, Metal and D3D12 adapter
here does; wgpu's OpenGL backend offers 16 and cannot make the lit pipelines). The RHI gained 3D textures (`depth` of `create_texture`, the `texture-3d` binding,
`wrap_r`). `TextureProjector` and `TextureProjectorParallel` (`projected_color` is `_projectors_inc.glsl`) cast up to four pictures, each stretched to 512 texels
with `glBlitFramebuffer`'s bilinear read (`webgpuscene.blit_linear`; Pillow's resize averages alpha as premultiplied and differed by 17), with the GL pass's scope
bits and `aspectRatio`; their fields are the end of `Frame` (464 bytes) and their array is binding 5 of group 3. `SpecularGlossinessMaterial` draws by flag
512 of the block it already carried. `PBRMesh.meshArrays()` answers `TEXCOORD_3D`; the extras vertex buffer is 40 bytes (tangent, second set, 3D set).
Forty-eight parity scenes (28 MultiTexture, 13 projector, 7 specular-glossiness), at most 1 of 255, mean under 0.22. Differences left: a 3D texture is read
from its first level (GL builds a mip chain), a cube map is filtered across its edges (GL's is not seamless) and at a pixel exactly between two faces the two choose
differently (the scenes view the cube off its axes), `MovieTexture` and `RenderedTexture` pictures do not cast, a `GeneratedCubeMapTexture` layer has no faces to read.
CPU time of `prepare` for 1500 spheres is the same with and without (0.30 and 0.32 s for 20 frames, lavapipe); GPU frame time on the Radeon 8060S (RADV, 1280 by 720, under
the bench lock with the GPU idle, three alternating runs, completion waited for, median of the run medians) is 1.26 ms before and 1.27 ms after for 150 spheres, 9.0 and 9.7 for
1500 (runs 12.2, 9.0, 9.0 and 10.1, 9.7, 9.0), 4.5 and 4.1 for 150 with a sun shadow.

Increment 2026-11-21 (volume scatter, branch `wgpu-parity`): a material with a `VolumeScatterMaterialExtension` draws as `pbr.frag` draws it. Its opaque and glass draws are
drawn first into an `rgba32float` target with a depth buffer of its own (`passes/webgpuscatter.py`, the `fragment_scatter` entry points, `shade` takes `scatter_pass`): the
light the diffuse transmission takes in, from the lamps and the environment, and the distance in front of the eye. The colour passes read it with `textureLoad` at the 55
offsets of `scatter.scatter_samples` (a uniform, binding 7 of group 3) weighted by the Burley profile (`subsurface_light`), and the back lobes give up the light scattered
many times (`back_share`). Blended draws, pick draws and the scatter pass read an empty one-texel buffer, which is GL's `hasScatterBuffer` false. The RHI gained the
`texture-unfilterable` binding. The retroreflection and multiscatter colour maps are layers 14 and 16 of the extension array, read only where the sampler they share on GL
(iridescence, clearcoat normal) has no map; the layer words are now five bits a map in three words. `Mapping` is 832 bytes. Six parity scenes (no scatter, scatter, a
point light, two spheres, under the analytic sky, behind glass): at most 1 of 255, mean under 0.13; without the buffer they differ from GL by 105 to 135. The diff of GL's
lit programs against the pass found these left, each listed in `docs/renderapi.rst#webgpu-gaps` with what it needs: `FogCoordinate`, `LocalFog`, `ClipPlane`, `LightGrid`,
skinning, impostors, the water wave, zones and planar reflections. CPU time of 20 frames of 1500 spheres is the same with and without (profile: `shape_draws` 0.34 and 0.33 s); GPU frame time on the Radeon 8060S
(under the bench lock, alternating runs, completion waited for, 1280 by 720): 1.26 and 1.29 ms for 150 spheres (medians of three), 4.0 and 4.0 ms with a sun shadow, 12.4 and 13.7 ms
for 1500 (seven runs each, 9.0 to 14.8 ms, the spread of the machine).

Increment 2026-11-21 (layer stacks, branch `wgpu-parity`): a scene with a `LayerSet`, `Viewport` nodes or `LayoutGroup` viewports draws as a stack of parts
(`passes/webgpuparts.py`, which uses `multiview/layers.py` as `layerpass.py` does): `prepare` answers the plan of the part navigation drives with `stack` holding
the plan of every part, bottom first, each with its own `Frame` block (the slots of the frame buffer), draws, lights, background, fog, bindables and camera. The RHI render pass
gained `set_area` (viewport and scissor); a layer above the bottom clears the depth in its rectangle with a depth-only draw of the far plane (`depth_reset_vertex`);
`Frame` gained the part's area and the target's size, which glass, the scatter buffer and the hatch read; layout nodes are placed per view before its parts are planned;
shadow maps are made for the navigated layer and the others read a `Shadows` block of none; the pick pass draws part by part, skips a layer that is not `pickable`, shares one table of
paths, and `resolve_pick` (the GL pass's `layers.resolve_pick`) takes an event through the layer that drew what it hit. Seventeen layer parity scenes: at most 1 of 255 (0 for 13
of them), and a pick through a layer, past a layer that is not pickable and beyond a layer that cleared the depth, with the shape, the layer and the depth GL's. Without the work
12 of the 17 scenes differ from GL by up to 255. `Billboard` nodes are not turned on WebGPU. `frame_parts` costs 2.2 microseconds a frame for a scene that is one part. GPU frame time
was not measured: another job held the GPU (busy 57 to 62%) for the whole of the attempt.

Increment 2026-11-21 (several views, branch `wgpu-parity`): each view of the context's `ViewLayout` is a part of the same machinery (`webgpuparts.frame_parts`): the view's rectangle,
its camera or the context's, the tile projection, a `background` colour as a fill (`fill_fragment`, depth included) in place of the scene's background, `wireframe` as the wireframe shading, `layers`
false as the navigated layer alone, layout nodes placed for each view before its parts are planned. The scene is drawn once for each view, GL's per-view strategy. The directional shadow cascades are
fitted to the active view, and each view reads them through a `Shadows` block of its own (the eye-to-light matrices of its camera; the `Shadows` binding takes a dynamic offset); before that a
view other than the fitted one was shadowed wrongly (the parity scene of a lit scene differed by 162 on 4% of its pixels). A pick resolves through the view that holds the pointer. Six parity scenes
and a pick in each of four views (24 points of shape and depth): at most 1 of 255 and the same shapes and depths as desktop GL. `ViewStyle.grid` and the views' chrome are not drawn. Desktop GL
draws no blended shape in a window of several views (a veil sphere in front of a box is absent in all four views; it is drawn in a window of one), which is a defect in the GL pass left for its
own change; WebGPU blends them and a test of its own holds that.

Increment 2026-11-21 (generated textures, branch `wgpu-parity`): `GeneratedCubeMapTexture` and `RenderedTexture` draw as `generatedtextures.py` draws them (`passes/webgpugenerated.py`):
a shape that wears one asks each frame (`GeneratedSchedule`, unchanged), and the frame after, the texture is drawn before anything else as the plans of parts through a `FixedCamera`
(six GL face views of a cube, or a picture from the node's viewpoint or the camera's), without the wearer, into a `CubeTarget` (rgba8 cube, depth) or a `PictureTarget` (picture, depth and a mip-mapped
copy made with `webgpuglass.Backdrop`). The drawings use the projection with y negated (`Part.clip` of `flipped`, the winding turned) so the rows are GL's. A picture's own scene, background and fog
and its viewpoint's camera are read. An `EnvironmentLight` whose `specularTexture` is a generated cube is the scene's environment: the cube is copied into the 128 texel environment cube
(`cube_copy_fragment`) and convolved, turned and scaled (the irradiance pass takes the turn and scale now), each time it is drawn again. Twelve parity scenes: at most 1 of 255 except
along the seams of a cube read across a sphere (4% of the pixels, up to 140: WebGPU filters across face edges and GL does not) and at the edges of stripes minified to a few pixels (4%, up to 49).
Without the work the nine texture scenes differed by up to 255. Not done: zone probes and the per-draw weighting of zones (`zonepass.py`, `zoneprobes.py`, `zonelayers.py` are not ported: a layer of the
environment array for each zone's probe, the zones' arithmetic in the shader and the capture schedule), `depthMap`, mips of a generated cube, glass and order-independent transparency inside a generated texture.

Frame cost of the session's six increments (Radeon 8060S, RADV, 1280 by 720, under the bench lock with the GPU idle, alternating runs against the commit the work started from, completion waited for, median
of three runs, ms): 150 spheres 1.36 before and 1.42 after, 150 spheres with a sun shadow 4.40 and 4.15. 1500 spheres is CPU bound and the machine's other jobs moved it between 9.6 and 21.7 ms in both
trees, so no difference can be read from it; a profile of 20 frames of 1500 spheres on lavapipe gives `shape_draws` 0.41 s before and 0.36 s after, and `frame_parts` is 2.2 microseconds a frame.

Increment 2026-11-21 (skinning, branch `wgpu-parity`): a `PBRMesh` with `skin_joints` and `skin_weights` is posed in the vertex stage as `_skinning_inc.glsl` poses it
(`passes/webgpuskin.py`, `vertex_skinned` and `shadow_skinned_vertex` in `pbr_lit.wgsl`). The joint matrices of the device are one storage buffer (`SkinPalette`: ranges by mesh, written
when `PBRMesh.skin_version` moves, freed with the mesh, doubled with a CPU copy); the vertices' joints and weights are a third vertex buffer; a draw carries the first joint of its range in
`Object.scope.w`. Skinned casters are single draws in every shadow map with the box of the posed mesh for culling, and the pick pass poses a shape too. `place()` now normalises the normal as
`pbr.vert` does: a non-uniform scale over a shape whose normals differ in length (a posed bar at scale 1.2 0.8 1) differed from GL by 2 on 1% of its pixels before. Ten parity scenes
(`SKIN_SCENES`): at most 1 of 255, mean under 0.25; a pick over the bent bar matches GL at 64 points. Without the work the bent scenes differed by up to 127.
Not done: shapes sharing one skinned mesh are not collapsed, and GL's compute skeleton is not run.
A `PBRMesh` with no `tangents` and a normal map is drawn with estimated tangents on WebGPU and without the map on GL.

Increment 2026-11-21 (local fog, clip planes, fog coordinates, light grid, billboards, branch `wgpu-parity`): each draw that has one of them carries an index into a
table of states (`passes/webgpustate.py`, `DrawState` in `pbr_lit.wgsl`, storage binding 31, `Object.scope.y`); the lit fragment reads the draw's LocalFog in place of the frame's
(`fog_mode`, `x3d_fogged`), discards where a plane of the shape's own space is negative (the vertex stage passes the vertex's position; WGSL has no clip distances, and the
test is the distance GL interpolates), adds the grid's light beside the lightmap's, and fogs by the vertex's FogCoordinate depth (the last float of the second vertex buffer, 44 bytes
a vertex now). Clipped casters are drawn alone into each map by a depth pass with a discarding fragment stage (`RHI` pipelines may have a fragment entry and no colour target now).
Billboards are turned once a frame by the GL pass's `billboard.Facing`, per layer for a `LayerSet` (the context's camera first, for the generated textures drawn before the camera
is bound). Without the work the scenes with an effect differed from GL by up to 255 (the fog, clip and grid scenes by 148 to 253, with a mean up to 139); now the 30 scenes are within 1 of 255, mean under 0.3.
X3D's `DirectionalLight.shadows` is false by default, so the shadow scenes say `shadows='true'`.

Increment 2026-11-21 (the rest of the generated textures, branch `wgpu-parity`): `depthMap` (a `RenderedTexture` read as its depth buffer: `depth_fragment` of the new `shaders/generated.wgsl` writes the
depth into a `rgba16float` grey picture, sampled clamped with no mips as GL's depth texture is; the RHI gained the `depth-texture` binding), the mips of a `GeneratedCubeMapTexture` (a chain to one texel, each level of
each face drawn from the one above after the sixth face; the cube's sampler reads them), and the transparent and glass draws of a drawing. GL draws glass in a generated texture as an opaque surface in every
transmission mode, so a drawing uses the shape's static made with no transmission (`_Static.captured`) and has no backdrop copy; before that glass drew dark (`full`) or clear (`blend`). GL
runs order-independent transparency in a drawing, so a drawing has weighted runs into targets of its own size (`PictureTarget.oit_targets`, `Targets.compose(layer)`); the picture was blended in order and differed from GL by 53
(mean 36) on three overlapping veils. The scenes also found that a drawing took its headlight from no NavigationInfo, so a lit surface in a picture was headlit
in a scene whose NavigationInfo has none (up to 250 of 255 on a ball); it takes the NavigationInfo of the scene it draws. Eleven parity scenes: 1 of 255 for 8 of them; the cube scenes (3) within the seam allowance
(200 to 600 pixels over 2, mean under 1.5: the sphere's silhouette and its seams, as the earlier cube scenes). Without the work the depth picture differed by 228, the cube of stripes by 183 and the glass pictures by 128 to 204.
A depth picture of a texture whose `update` is `NONE` is not made after `depthMap` is set, and a drawing has no shadows.

Increment 2026-11-21 (zones, branch `wgpu-parity`): per-draw environment layers (`passes/webgpuzones.py` over `zonelayers`; a `ZoneState` table, binding 32, indexed from `DrawState.grid_direction.w`; `zone_shares` and the environment
reads of `pbr_lit.wgsl` ported from `_zone_inc.glsl` and `pbr.frag`), the light masks `ZoneLights` gives, the nodes `ZoneVisibility` hides (`zonelayers.hidden_nodes`, shared with GL's `zoneHiddenAt`), layered probes
(`Probe.layers`, arrays of the next power of two cubes, `convolve_cube` and `upload_light` into a layer, the probe made again and refilled where a zone needs more) and the captures that fill them
(`plan_zone_captures`: the GL `CaptureSchedule`, a 128 texel `rgba16float` cube drawn as HDR from the capture centre, convolved in the frame of its last face). A probe's convolution can be recorded into the frame being encoded. A hidden node cast a
shadow on GL, against `docs/zones-internals.rst`, which says the active view's set stands for the shadows: GL's shadow casters leave it out now (`ShadowMapMixin._shadowCasterRecords`, `tests/unit/passes/test_shadow_casters_zone_hidden.py`). Fourteen parity
scenes: 1 of 255 except at the hard edge of a zone with no blend (up to 12 pixels, 16 for a zone not enabled). Without the work the dimming scenes differed from GL by up to 99 (mean 17 to 25 over the picture), the capture
scene by 117 and the light scenes by up to 152. Not done: `ZoneMirrors`, with the planar reflections, and GL's batched classification and slack, so a moved object is classified when it is next drawn.

Increment 2026-11-21 (planar reflections, branch `wgpu-parity`): the mirror views of a frame are drawn into an atlas and read by the mirror's draws (`passes/webgpumirrors.py`: `Atlas`, `pack_mirror`, `mirror_record`;
`shaders/mirrors.wgsl`: clear, copy and downsample passes; `planar_reflected` of `pbr_lit.wgsl` from `pbr.frag`'s `planarReflection`). The planner, the tile packer and the mirror's camera are the GL pass's own (`ReflectionPlanner`,
`reflectiontiles`, `reflection.plan_mirror`); the strategy is the sequential one, a pass for each mirror view, with a default budget of 2 views a frame. A `MirrorState` table (binding 33, 128 bytes, indexed from
`DrawState.grid_ambient.w`) holds each mirror's lookup, and the atlas is group 3 binding 8: the atlas itself for the main views and a copy made before the frame's mirror views for a mirror seen in a mirror view. A mirror view
reads the frame's shadow maps through its own camera, and `ZoneMirrors` is the planner's `allowed` (`FrameZones.mirror_allowed`); a capture (generated texture, zone probe) has its mirrors reflect the probe. Seventeen parity scenes
(`tests/helpers/webgpu_mirror_scenes.py`): 2 of 255 except one texel of a sphere's silhouette in the atlas, which one rasteriser covers and the other does not (up to 12 pixels, a difference of up to 129 at the edge of a reflected ball).
With planar reflections off, so that a mirror shows the probe, the scenes differ from GL by up to 178 (mean 0.95 to 7.4 over the picture; the polished floor 53, the mirror in fog 31). The default budget is a difference from GL on a machine whose strategy draws many views in one submission
(16 views); the parity scenes set `reflectionViews` to 4 on both. Not done: mirrors reflecting in captures.

Increment 2026-11-21 (frame cost, branch `wgpu-parity`): 150 spheres with a sun shadow (1280 by 720, 2 cascades, Radeon 8060S, queue wait included, six alternating runs) took 4.01 ms at `2fb581dd`
and 4.17 ms at `fb44b3aa`. The CPU side did not move: 60 wgpu calls a frame in both trees, the throughput of 60 frames in flight 2.73 against 2.75 ms, `prepare` 2.24 against 2.28 ms on lavapipe.
The GPU side did, and a fragment-bound scene shows it (24 large spheres at 3840 by 2160, no shadows): 0.85 ms at `2fb581dd`, 0.87 at the skinning commit, 1.0 with the state table,
1.07 with zones, 1.15 with mirrors, 1.23 at `fb44b3aa`. `shade` read the draw's state, looped over its planes, and set up the zones and the mirror for every fragment of every draw, a read the driver's compiler cannot remove
where the index is a value of the draw. The shader's `FEATURES` override (`webgpustate.shader_features`) compiles each of the four out of a pipeline whose draws do not carry it; the fragment-bound scene is 0.86 ms again
(1.5 ms against 1.9 with shadows) and the 150 spheres are 4.11 ms (4.05 median). The 150, 500 and 1500 sphere frames, with and without shadows, are CPU bound in `shape_draws`, `walk`, `collapse` and, with shadows, `caster_records`
(`getPoints` 4.5 us and `casts_shadow` twice a shape); a shape's `casts_shadow` is kept in its `_Static` now. The frame times of those six scenes on the adapter agree between the trees to within the run-to-run spread (150: 1.16, 1.18, 1.20 ms; 1500: 14.3, 14.3, 14.7).

Increment 2026-11-21 (water, branch `wgpu-parity`): a mesh with a `waveStyle` is moved in the vertex stage by the three trains and tilted in the fragment stage by the ripple
(`waved`, `wave_ripple` of `pbr_lit.wgsl`), from the last two vectors of the draw's state (`webgpustate.wave_rows`, `FEATURE_WAVES`); the shadow depth pass moves it too (`shadow_waved_vertex`, bounds raised
by `wave_reach`); its planar reflection is the mirror machinery's, and the medium is the exponential fog. Seventeen parity scenes (`tests/helpers/webgpu_water_scenes.py`): 1 of 255 over most of the picture, up to 9 on at most 11 pixels, mean 0.09 to 0.53.
The shadow scenes found a defect on desktop GL: `Shape._render_shader` returned from its shadow branch before `set_wave`, so the depth program never moved water (a sheet that on_gpu moved in the lit pass cast the shadow of the flat sheet,
mean picture level 21.5 against 28.2 for the same wave built into the vertices), and a wave left set on the depth program by one caster stayed set for the instanced groups of the next frame. The shadow branch sets the wave of every caster now and
`_renderDepthGroup` clears it (`tests/unit/world/test_water_shadow.py`, both APIs).

Increment 2026-11-21 (levels of detail and impostors, branch `wgpu-parity`): the pass did not choose the levels of `LOD` and `ScreenCoverageLOD` nodes, so every chain drew its finest level. The choice is
`passes/levelchoice.py` now (`LevelChoice`, moved out of `FlatPass.chooseLevels` and shared by the GL passes), made once the frame's cameras are bound, with a second walk where a level changed (`WebGPUPass.level_walk`).
An octahedral impostor is a card in the vertex stage (`FEATURE_CARDS`, `card` row of the state, `octahedral_uv`). Twenty-two parity scenes (`tests/helpers/webgpu_lod_scenes.py`): 1 of 255. Without the work the chains differed by up to 172
and the cards by up to 223. Tessellation levels of procedural geometry (`tessellationLOD`): see the gap list.

Increment 2026-11-21 (skinned wireframe, placements, the millisecond budget and a lightmap with no picture, branch `wgpu-parity`): the `wireframe` and `point` shadings pose a skinned mesh (`vertex_wire_skinned_lines`,
`wire_skin`, binding 35); a skinned `InstancedShape` is one instanced draw (`vertex_skinned_instanced`) and its shadow, and that of a clipped or waved one, is drawn at each placement;
`reflectionMilliseconds` is measured by `rhi.GpuTimer` (two timestamps around the frame's mirror views, `WebGPUDevice.create_timer`) and moves the planner's time scale (`WebGPUPass.measure_mirror_views`).
A lightmap whose picture has not loaded is bound by neither API; desktop GL left the grid light of the draw before set on the program for it (a stale sample), and clears it now. Parity scenes: six of `SKIN_PLACEMENT_SCENES` and one of `GRID_SCENES`: 1 of 255, wireframes by coverage.

Increment 2026-11-21 (skinned meshes that share a mesh, tangents, the gap list, branch `wgpu-parity`): shapes of one posed skinned mesh are one instanced draw; a `PBRMesh` with a normal map and no tangents is drawn without the map
as GL draws it (WebGPU estimated tangents, a difference of up to 174 of 255 on the scene). Three more parity scenes: 1 of 255. The gap list of `docs/renderapi.rst#webgpu-gaps` is what the pass leaves out and why.

Left undone on WebGPU, as the gap list gives it (2026-11-22, after the layer increments below): the native surface of a GLFW window, which needs a display.
The GL implementation of the RHI (phase 7's extraction) is not done: the GL and ES passes still
call GL directly.

Increment 2026-11-22 (layer nodes and terrain, branch `wgpu-layers`): the nodes whose GL objects are their own renderers draw on WebGPU through
`passes/webgpunodes.py` (the registry of renderers by node class, `NodeFrame`, `NodeDraw`, `UniformRing`, `SharedResources`; `docs/renderapi.rst#webgpu-nodes`),
which the pass drives for every part, shadow map and capture it draws. `SplatTerrain` and `GroundPatch` are the first (`passes/webgputerrain.py`,
`shaders/terrain.wgsl`, `shaders/layer_display.wgsl`). Eleven parity scenes (`tests/helpers/webgpu_layer_scenes.py`): a close view within 1 of 255, the rest up to
6 (9 with the hill curve) with a mean of 0.6 to 1.9, a mip level chosen differently by the two rasterisers for the minified detail layers. Radeon 8060S, 1280 by 720, 257 by 257
field, four layers, three alternating runs: GL 0.79 ms, WebGPU 0.55 ms; with a sun shadow GL 1.73 ms, WebGPU 1.23 ms. `ground.layer_images`, `ground.shading_texels` and
`instancedgl.rgba_image` are the decoding both APIs read.

Increment 2026-11-22 (vegetation, compute, branch `wgpu-layers`): the RHI has compute (`Frame.compute_pass()`, `Device.create_compute_pipeline`,
`ComputePipelineDescription`, the `storage-write` binding and the `compute` stage; `tests/unit/backends/webgpu/test_webgpu_compute.py`). `InstancedMeshLOD`, `InstancedClumps`
and `InstancedBillboards` draw through `passes/webgpuvegetation.py`, `shaders/vegetation.wgsl` and `vegetation_cull.wgsl`: a set is a storage buffer, each draw of
it (each part of the frame, each shadow map) has a slot of a visible buffer and an indirect command, one compute pass before the frame's render passes culls
every slot (`NodeDraw.compute`), and the render pass draws indirect. The cull is `veg_cull.comp`'s test, so the GL and WebGPU culls keep the same instances. Twelve
parity scenes: within 4 of 255 except up to 120 pixels (250 for trees) at the edge of a cutout. Radeon 8060S, 1280 by 720, three alternating runs: 60,000 cards GL 0.97
ms, WebGPU 1.04; 20,000 clumps 0.90 and 0.85; 3,000 trees 0.92 and 0.86; the trees with a sun shadow 2.55 and 1.73.
`InstancedMeshLOD.species_parts` reads a species' arrays for both APIs.

Increment 2026-11-22 (particles, branch `wgpu-layers`): `ParticleEmitter` and X3D's `ParticleSystem` draw through `passes/webgpuparticles.py` and `shaders/particles.wgsl`
(sprites, quads, lines, points as quads of their pixels, wide lines, texture frames and transform, X3D's Phong lighting under `NodeFrame.lights`). A layer node that is not
the geometry of a shape is found by the walk (`Walked.layers`). Fifteen parity scenes: within 6 of 255 (a mean under 0.2), nine within 1, one pixel lines compared as coverage.
Radeon 8060S, 20,000 additive sprites, five alternating runs: GL 3.00 ms, WebGPU 2.88 ms. `particles.CORNERS`, `DRAWS`, `WIDE_LINE` and the cutoffs are public for both renderers.

Increment 2026-11-22 (the overlay UI, branch `wgpu-layers`): the HUD layers, the developer overlay and the overlay stack's panels are drawn over a WebGPU frame
(`passes/webgpuoverlay.py`, `shaders/overlay.wgsl`; `OverlayRenderer.createFor` picks the renderer, `overlayMetrics` and `renderShaderOverlay` ask it). The widgets paint through the
same calls; the batches are recorded into one render pass over the frame's colour target. Three parity scenes (a HUD over a lit world and over nothing, a panel with a focused button,
a toggle, a slider and a scrim): within 2 of 255, mean 0.02 to 0.4. Radeon 8060S, 1280 by 720, HUD and 42-widget panel: GL 3.15 ms, WebGPU 3.09 ms. Not drawn: a view's chrome, the polygon,
solid, outline and bitmap fonts of a `Text` node.

Increment 2026-11-22 (Gaussian splats, branch `wgpu-layers`): `GaussianSplats` draw through `passes/webgpusplats.py` and `shaders/splats.wgsl` (storage buffers of geometry and harmonics, a sorted
instance order for each draw of a frame, premultiplied blending, cores into the shadow maps). `NodeDrawer.shadow_draws` is given the map's size, and a layer node that casts is among the casters the maps are fitted to.
Seven parity scenes within 5 of 255, mean 0.5 to 1.0. Radeon 8060S, 1280 by 720: 30,000 splats GL 7.77 ms, WebGPU 6.19; 200,000 splats 40.8 and 36.7.

Increment 2026-11-22 (local state on lines, points and text, branch `wgpu-parity`/`wgpu-layers`): `line_fragment` of `pbr_lit.wgsl` reads the state of its draw (`object.scope.y`) as `shade` does: a LocalFog
fogs lines and points, and the planes of a ClipPlane discard their fragments (`LineOutput.local` is the vertex in the shape's own space). The pipelines of lines and points declare the table of states
(binding 31 is statically used, so the layout has it whatever `FEATURES` says) and are compiled with the draw's `FEATURES`. A text's quads carry the state of the text's path (`text_draws` takes the static, the path and the world matrix).
Seven parity scenes (lines, points and text in a LocalFog or cut by a ClipPlane): points and text within 1 of 255, lines as coverage. Not done: `FogCoordinate` on lines and points.

Increment 2026-11-22 (volumes, branch `wgpu-final`): `VolumeData`, `SegmentedVolumeData` and `IsoSurfaceVolumeData` draw through `passes/webgpuvolume.py` and `shaders/volume.wgsl`, with
the styles generated from `volumestyles.Plan` by `passes/volumewgsl.py` (the block, the texture bindings, a function for each of the ten styles) and the march and lights hand-written beside `volume.frag`.
`passes/volumemath.py` holds the box and the block's members both passes read. The scene depth is the frame's own `depth24plus` buffer held read-only in the volume's pass (`Frame.render_pass(depth_read_only=True)`,
`DepthOps.read_only`, `NodeDraw.reads_depth`, the `sampled` step of `plan_steps`) and bound as a `texture_depth_2d`: no copy, no extra target, one more pass begin for each run of volumes; a depth-as-colour
pre-pass or a second colour target would write the whole view's depth again, and `copy_texture_to_texture` of a depth texture needs `depth32float` for every frame. A pick draws the march into the pick targets
(`NodeDraw.pick`). `PartState.restrict` had dropped the walk's layer nodes and levelled nodes from each layer and each generated texture's drawing; it keeps them. Fifty-one parity scenes within 2 of 255 (mean under 0.45; the bloom
of a tone-mapped volume within 4), eight pick scenes agree with GL within 1e-4 in depth. Radeon 8060S, 1280 by 720, 128 voxels a side, three alternating runs: default style GL 1.47 ms, WebGPU 1.04; tone mapped 1.86 and 1.17; shaded 1.62 and 1.17;
isosurface 1.27 and 1.07; maximum projection 2.42 and 1.36.

Increment 2026-11-22 (splats, branch `wgpu-final`): bloom reaches a splat's colour (`ld_untoned`; the splat block carries the display) and a node with `pointerEvents` is picked on its cores through `NodeDraw.pick`.
Three parity scenes in bloom within 1 of 255 (mean 0.2); three pick scenes agree with GL in node and depth (1e-4).

Increment 2026-11-22 (particles, branch `wgpu-final`): the ClipPlanes that reach a particle system clip it on WebGPU (`NodeFrame.clips`, nine rows of the block, `clip_low`/`clip_high` varyings of `particles.wgsl`). Six parity scenes within 7 of 255.

Note 2026-11-22 (FogCoordinate on lines and points, branch `wgpu-final`): desktop GL fogs lines and points by distance and ignores a FogCoordinate on them (`docs/x3d.rst`); WebGPU does the same, a test holds that on both APIs and two scenes
match. No gap remains there.

Increment 2026-11-22 (the fonts of a Text node, branch `wgpu-final`): the solid font draws as one lit mesh of its glyph triangles (`ToolsSolidFont.placed_vertices`, `prepare`; `buildShaderGeometry` answers arrays and makes no GL buffer) and the bitmap font as
white glyph quads over the shader font's atlas with no depth test (`webgputext.BitmapText`, the overlay's program); an outline format is the texture font on both APIs, as no core-profile provider runs it. Nine parity scenes: solid and outline within 1 of 255, bitmap
identical but for a box edge.

Increment 2026-11-22 (views' furniture, branch `wgpu-final`): the names, axes, buttons and splitters of a window of several views were already drawn through the overlay (four views with their furniture match GL within 1 of 255); the `Grid` node is the part that was
missing and draws through `passes/webgpugrid.py` and `shaders/grid.wgsl` (`NodeFrame.view`, `NodeFrame.fog_bound`, `webgpunodes.VertexRing`). Four parity scenes within 2 of 255 but for one view-edge row of 42 pixels.

Increment 2026-11-22 (generated textures, branch `wgpu-final`): the drawing of a generated texture of the frame's own scene reads the frame's shadow maps through its own camera (`shade_mirror_views`, `_Planned.of_frame`), as GL's drawings do; a picture
whose `depthMap` is set after its last drawing makes its grey picture from the depth buffer it kept (`PictureTarget.refresh`). A mirror seen in a drawing reflects the probe on GL too (`_reflection_lookups` is empty while a drawing is made), so that
item is not a difference. Two parity scenes (a picture and a cube of a shadowed scene) and a test of the late `depthMap`.

Increment 2026-11-22 (the window's surface, branch `wgpu-final`): `WgpuSurface` takes a `context` and `tests/unit/backends/webgpu/test_webgpu_surface.py` runs it and the `Presenter` over `rendercanvas.offscreen`'s wgpu context (19 tests: capabilities, configure,
acquire, present, resize both ways, minimised, lost, occluded, vsync, sRGB, close). Review against wgpu-py 0.33 found one defect: a hidden or covered window raises `DrawCancelled` from `get_current_texture`, which the surface took for a lost surface and the presenter
answered by configuring again; it is `rhi.SurfaceOccluded` now and the frame is skipped. Unshown: the native surface of a real window and the platform's present.

Increment 2026-11-22 (zones, branch `wgpu-final`): the objects that moved are classified against the zones together and keep their answer within a slack, as `zonepass.refreshZones` does (`FrameZones.refresh`, `_current`; `zonelayers.measure_objects`, `world_box` and
`largest_scale` hoisted out of `zonepass` for both passes). 500 objects moving near the edges of eight zones: 9.1 ms a frame one at a time, 2.7 ms together.

Increment 2026-11-22 (compute skeleton, branch `wgpu-skeleton`): a `Crowd` on a WebGPU context composes its skeletons, blends its clips and writes the joint palettes in WGSL compute passes
(`character/webgpuskeleton.py`, `skeleton_world.wgsl`, `skeleton_palette.wgsl`, `pose_blend.wgsl`, `_skeleton_inc.wgsl`), the same three dispatches over the same tables as `gpuskeleton.GPUSkeleton`.
`gpuskeleton.SkeletonCompute` is the interface a crowd talks to and holds the packing both share; `skeleton_for(mode, ...)` chooses by the context's API and answers the skeleton with the joint palette it writes
(`skinning.ranges_for`: `JointPalette` on GL, the device's `SkinPalette` on WebGPU, which gained `reserve`, `reserved_base` and a copy of the filled ranges on the device when it grows, `Frame.copy_buffer`).
`PBRMesh.skin_is_computed` makes `WebGPUPass.joint_base` read a filled range and not write it. The blend binds ten storage buffers, so a device whose `storage_stage_limit` is under ten keeps it on the processor.
Compute dispatch on WebGPU is the RHI's compute pass, as the vegetation cull uses it; `render/programs.py` is the GL family's. Palettes and poses against numpy: 6e-8 over 57 joints and 5e-7 over a shallow rig, 1.3e-7 for blended rotations
(two clips, linear and cubic spline, a masked layer), and a mesh node inside the rig (a rotation, a non-uniform scale) within 1e-4 of float64 (`tests/unit/backends/webgpu/test_webgpu_skeleton.py`, 27 tests); the picture of a posed crowd matches the processor path within 2 of 255.
Crowd of skinned figures (57 joints, 4096 vertices, 640 by 360, Radeon 8060S, `tests/helpers/_crowd_api_perf_harness.py`, median of three alternating runs of 60 frames, `Crowd.update` plus the draw to the end of the GPU's work), update and draw in ms:
GL 100 figures: skeleton on the processor 3.9 + 8.1 = 11.9, on the GPU 1.1 + 7.3 = 8.5; GL 1000 figures: 24.4 + 41.5 = 66.4 and 9.3 + 35.7 = 44.9.
WebGPU 100 figures: 4.1 + 109.2 = 113.2 and 1.3 + 25.6 = 26.9; WebGPU 1000 figures: 27.8 + 1032.6 = 1061 and 10.5 + 243.5 = 254.
The WebGPU draw is Python time in the pass. Profiled at 100 figures under cProfile, the pass's own Python time is 60 ms a frame, 32 ms of it the scene walk (`webgpuscene.walk`, over the 57 joint Transforms of every figure).
The processor path adds 87 ms of draw at 100 figures over the GPU skeleton, where each mesh's matrices change every frame; the GPU skeleton leaves them to the compute pass and refreshes the processor-side joints every sixth frame. Open: a walk that skips subtrees no draw reads.

Increment 2026-11-22 (crowd frame cost, branch `wgpu-crowd`): the WebGPU pass now spends on a crowd what its figures change and no more.
The walk of the scene is kept across frames (`webgpuscene.SceneWalk`, made again on a child added or removed, a Switch or LOD choosing, a node's children replaced, other top-level nodes, or a node that chooses its own rendered children answering differently; `StructureWatch` counts the messages the GL pass's observer acts on), so the 57 joint Transforms of every figure are visited by the walk that is made and by no frame after it.
A pose placed in a frame is written once (`SkinPalette.place` queues, `flush` writes before encoding, neighbouring ranges in one write), and a mesh the shader poses is bounded from its joints (`PBRMesh.posed_extent`) and no longer skinned a second time to be bounded; `joint_reach` no longer raises under `numpy_errors` for a joint that reaches no vertex.
Figures of one build share one device mesh (the content key gains the digest of the joints and weights), so a crowd is one instanced draw; its records are made from a table of the figures (`WebGPUPass.crowd_batches`) with no draw object for each, and its shadows are one instanced draw in each map (`CasterView` records of 80 bytes carry each figure's first joint; `shadow_skinned_instanced_vertex`), the boxes of the figures whose pose moved made as one product (`webgpuskin.posed_corners_of`) and fitting the maps from arrays (`plan_shadows(bounded=...)`).
Crowd of skinned figures (57 joints, 4096 vertices, 640 by 360, Radeon 8060S, `tests/helpers/_crowd_api_perf_harness.py`, `Crowd.update` plus the draw to the end of the GPU's work), update + draw in ms, median of three alternating runs of GL and WebGPU on the last commit; WebGPU before is one run of the commit the work started from:

| Figures, skeleton | GL | WebGPU before | WebGPU after |
|---|---|---|---|
| 100, GPU | 1.1 + 6.6 = 7.6 | 1.1 + 23.2 = 24.3 | 0.6 + 4.5 = 5.1 |
| 100, processor | 2.9 + 6.3 = 9.2 | 3.7 + 99.6 = 103.3 | 2.4 + 5.4 = 7.7 |
| 1000, GPU | 6.4 + 24.8 = 31.3 | 9.5 + 219.4 = 228.8 | 7.8 + 23.3 = 31.1 |
| 1000, processor | 21.2 + 30.7 = 51.9 | 25.1 + 963.1 = 988.1 | 22.1 + 29.7 = 51.8 |

WebGPU one run per commit, update + draw in ms (100 GPU, 100 processor, 1000 GPU, 1000 processor): the work's start 24.3, 103.3, 228.8, 988.1; the kept walk 10.9, 91.0, 86.6, 848.5; the palette written once and the bounds from the joints 11.3, 14.9, 95.0, 117.4; the crowd drawn from a table 5.2, 8.9, 26.9, 58.7.
At 1000 figures with the GPU skeleton the frame is about 8 ms of update, 12 ms of Python in the pass and 12 ms of GPU work after the submit.
The runs of the two APIs overlap at 1000 figures: GPU skeleton 28.4 to 33.5 ms on GL and 26.8 to 31.7 ms on WebGPU, processor skeleton 51.2 to 54.6 ms and 50.4 to 52.2 ms.
The Python that is left is about 12 microseconds a figure: the shape's matrix, static and state (`shape_draws`), its tail and first joint (`crowd_batch`), its palette write (`SkinPalette.place`, a conversion to float32 of the 57 matrices of a processor-posed figure), and the product that bounds those that moved.
A frame with picking, a LocalFog, ClipPlanes, zones, the wireframe or a capture draws each shape as a draw of its own, as before.
Non-crowd scenes (150 spheres and a floor, 1280 by 720, CPU time of `OnDraw`, median of three alternating runs, commit before against commit after): no shadows 1.24 to 0.82 ms, a sun shadow 2.94 to 1.80 ms, with 3000 points, 200 lines and five texts 1.50 to 1.11 ms.
Parity against desktop GL (llvmpipe and lavapipe): the two added `SKIN_SCENES` (six bars of one build in poses of their own, their shadows) within 1 of 255, and the instanced draws equal the draws one at a time within 1 of 255.
`tests/unit/x3d/test_hanim_nodes.py::test_the_skin_is_drawn_where_the_pose_puts_it` fails for `pbr-core-0` and `vrml97-core-1` on llvmpipe at the commit the work started from and after it.

Increment 2026-11-22 (generated textures in a stack of layers, branch `wgpu-skeleton`): a frame of parts (a `LayerSet`, several views) binds its cameras and turns its Billboards (`WebGPUPass.stage_stack`) before the generated textures
are planned, as GL's `prepareViews` does before `renderGeneratedTextures`; the drawings had been planned first and showed the Billboards turned for the previous frame's camera, 229 of 255 off GL in the frame that moves the camera.
GL has no such lag (its moved frame equals the settled one). The frame's scene in a drawing is also drawn in the layer navigation drives alone, as `layerMask` does on GL; the drawing had included the shapes of every layer.
Three parity scenes (`a billboard in a picture in a layer set` within 1 of 255, `billboards in a generated cube in a layer set` as the other cube scenes, 27 pixels over 2 along the face seams, mean 0.05) and a test of each in the frame that moves the camera.
`WebGPUPass.prepare_stack` takes the walk and NavigationInfo `stage_stack` answers. The gap list of `docs/renderapi.rst#webgpu-gaps` is now the native surface of a GLFW window.

Increment 2026-11-22 (WebGPU on each wgpu backend, branch `wgpu-backends`): `OPENGLCONTEXT_WEBGPU_ADAPTER` and the definition's `webgpuAdapter` take `hardware`, `software`,
`vulkan`, `opengl` (`gl`, `gles`), `metal`, `d3d12` and device-name text joined by `:`. `tests/unit/backends/webgpu/test_webgpu_backends.py` draws 26 parity scenes on each pairing the machine has and
compares them with desktop GL; the OpenGL backend of wgpu (llvmpipe and radeonsi, headless on surfaceless EGL) runs them with these changes: the lit pipelines are made without the
texture layers where the stage binds 16 sampled textures (22 needed), arrays and cubes get the layer count that names their view dimension, the environment probe reads the level above by
direction, and the soft shadow blocker search, the volume march's depth, the `depthMap` picture, the scatter buffer and the pick targets have stated fallbacks. The table of what each backend
does is `docs/renderapi.rst#webgpu-backends`. Metal and Direct3D 12 are not run. The existing parity suites (658 cases, `OPENGLCONTEXT_WEBGPU_ADAPTER=software:opengl`) pass 587 on llvmpipe's OpenGL backend; the 71 that differ are about 37 texture layer, generated cube and
sphere map scenes, 8 volume pick cases (no `r32float` target), 6 scatter scenes (no `rgba32float` target), 2 depth pictures, 1 soft spot shadow, 1 volume behind a box, 8 zone scenes whose mean
difference is 0.17 to 0.34 with no pixel over 2, 4 image-light probes within 3 of 255, and 4 more at 1 to 3 pixels over tolerance or with a mean over 0.1.
Open: texture layers on that backend (fold the four layer textures into one array and the cube and 3D layers into the extension array), a depth read for
the volume march and the depth picture (a depth32float frame depth bound as `unfilterable-float`), cube readback.

Measured 2026-11-22 (WebGPU on Vulkan against WebGPU on wgpu's OpenGL backend against the engine's GL, Radeon 8060S, 1280 by 720, 150 lit spheres and a floor under a sun, image-based light off, 15 warm-up and 80 timed
frames, `OnDraw` CPU time and the wait on `glFinish` or `on_submitted_work_done_sync`, surfaceless EGL, each run under the bench lock with `gpu_busy_percent` at 10 or less and GTT under 300 MB, three alternating rounds, load average 2 on 32 cores).
Run medians (CPU ms, three rounds), engine GL, WebGPU Vulkan, WebGPU OpenGL backend: no shadows 1.59 1.69 1.58, 0.79 0.82 0.80, 0.93 0.91 0.91; sun shadow 3.87 4.53 4.33, 1.77 1.76 1.76, 2.08 2.15 2.40;
3000 points, 200 lines, five texts 3.28 3.29 2.97, 1.08 1.10 1.08, 1.22 1.30 1.22; bloom 2.43 2.50 2.49, 1.14 1.18 1.13, 1.35 1.31 1.30. GPU wait medians in the order no shadows, shadows, extras, bloom: engine GL 0.41, 2.38, 1.03, 1.31; WebGPU Vulkan 0.16, 0.66, 0.19, 0.38; WebGPU OpenGL backend 0.17, 1.73, 0.41, 0.34. The OpenGL backend costs 13 to 22% more CPU than Vulkan; engine GL costs 2.0 to 3.0
times Vulkan, so the difference between GL and WebGPU is in the passes and not the API under them.

## Review of the GL pass caches and records (2026-11-24, branch `fix-passes`)

An independent review of `passes/shapestate.py`, `shapedraw.py`, `selfdraw.py`, `textdraw.py`, `_flat.py`'s memos, `instancing.py`, the shadow and reflection modules and the material pool gave 16 findings. Each was checked against the code and a test written first.

Fixed, with the test that holds it:

- `ShapeDraw.own_maker` held its shape through a `functools.partial`, so a point set, line set or text under a dropped tile was never freed. The shape is now an argument of `ShapeDraw.own(mode, shape)`, and `TextDraw` holds its shape and `ShapeDraw` weakly (`test_self_draw.py::test_a_shape_that_draws_itself_is_freed_when_its_tile_leaves_the_scene`).
- `shapestate._changes` was counted before a holder was cleared, so a thread preempted between the two let the render thread tag a stale state with the new number. It is counted after, under a lock (`test_shape_state.py`, the two tests under "the generation, read from another thread").
- The spot and point depth-map reuse key held `id(light)` and `id(transform)` and none of the light's fields. A routed `location`, `direction` or `cutOffAngle` left the map frozen. The slot now records the light (weakly, by identity), the view and projection or the cube's position, near and far, and `_caster_version`, a count of the caster signatures taken, which replaces the signature in the directional memo and the depth grouping key. The directional path had no such hole: its key holds the light, the world direction, the camera and the bias (`test_shadow_caching.py`, `TestSpotMapFollowsTheLight`, `TestPointMapFollowsTheLight`, `test_a_caster_set_whose_signature_equals_an_earlier_one_rerenders`).
- `_placings`, `ScopeMasks._masks` and `ClipPlanes._reaching` held every path until 50,000 entries and then cleared whole. `PathAnswers` holds each path weakly and drops the entry when the path is freed (`test_flatpass_purge.py::TestAnswersKeptForAPath`, `test_path_answers.py`).
- `DrawState` held its `Look`, and with it the material, appearance and maps, in a table of 4,096 that outlives every scene. It copies the values it sets. `selfdraw._STATES` holds only numbers and was not changed (`test_shape_draw.py::test_the_states_that_are_kept_hold_no_node_of_the_scene`).
- A draw whose texture's load state is `FAILED` is settled, and the shape draws without the map. A texture still loading keeps the draw unsettled (`test_shape_draw.py`, the two tests on a failed and a loading texture).
- `_geometry_content_id` kept its hash on the mesh with no record of what it was made from. The hash is kept with the arrays and `deform_version` it was made from, and an `instanceContentKey` that raises is logged once for the kind of geometry (`test_instance_content_collapse.py`).
- `reflection._watch_mirror_fields()` ran at import with receivers that were never disconnected. It runs from the first `mirror_generation()` call with weak receivers. The `environment_changed()` call on a mesh's own appearance is gone: the shape states that watch the mesh are made again by its signal, and no other shape's state is (`test_mirror_watch.py`).
- `zonepass` marks held `id(scene)`, `id(prefilter)` and `id(probe)`. They hold the objects (`test_environment_light.py`).
- `invalidate_material_ubo` and `materialpool.stale` marked the current context's entries only. `ContextNames.in_every_context` lists an owner's entries in every context (`test_material_pool.py`, `test_contextresources.py`).
- `_keepRecords` and `_keepLayout` shared their eviction in `_make_room`.

Checked and not changed:

- The batch answer is kept under `(type(pass), collapse)` and `_instanceable` reads `geometry.skin_on_gpu`. That attribute belongs to the mesh and `_resolve_skin_path` settles it once, before the first answer is made, so a second pass of the same class reads the value the first settled. A per-pass key would not change the answer. Two passes with different skinning support still share one mesh state, which is a limit of a mesh being skinned one way in a process.
- The path-table handlers run on the thread that set the field. The shipped loaders that run off the render thread deliver on it (`SceneLoader`, `LoadManager.poll_ready`, `BackgroundCompute.drain`), and an Inline's read sets `inlined` and sends the one signal the pass defers to the next frame (`walkPending`). The rule is stated in `docs/loading.rst` and on `FlatPass.onChildrenChange`; `test_x3d_layering_nodes.py::test_an_inline_read_on_a_worker_is_walked_by_the_render_thread` holds the deferral.

Not done:

- `_keepRecords` and `_keepLayout` evict every other view's memo for a set over `RECORD_MEMO_ROWS` (20,000 records), so a scene over that size alternating a main view with a shadow view keeps neither. A rule that keeps the sets of the last frame beyond the cap is a memory decision (a set of 100,000 records is tens of megabytes held for each view).
- `ShapeState.batch` holds the content key it made until a field of a node the shape reaches is set, so a mesh whose arrays are replaced afterwards is regrouped when such a field is set (`docs/instancing.rst`). A mesh that signalled its deformation would clear every state that watches it each frame it deforms.
- `shapestate._STATEFUL`, `_HAS_STATE` and `_SORTS_BY_STATE` hold classes strongly. They are read for every shape in a walk, where a `WeakKeyDictionary` lookup costs about three times a `dict` lookup, and the classes are the distinct types of a scene.
- `ShapeDraw._fits` holds each variant it was asked for until the shape's state is cleared. A recompiled variant stays until then.
- `PLAIN_SORT_KEY` keeps its two lists, which other shapes' keys hold in the same places and a comparison of two keys needs; the lists are never changed.
- A shape state made while a field is set on another thread, between its construction and `watch()`, is not guarded. The two steps are in `state_of`.

Frame cost against `9fd6ad9d` (llvmpipe, offscreen EGL, 320 by 180, median of three alternating runs of 200 frames, thread time of `OnDraw`): 150 spheres 8.18 and 8.02 ms, 500 spheres 20.54 and 20.45, points, lines and text 6.91 and 7.08, cascaded sun shadow 6.91 and 7.13, spot shadow 7.29 and 6.97. The spread between runs of one tree is 10 percent. Python calls per frame, which do not vary between runs: 1670 and 1670, 2591 and 2591, 2538 and 2539, 2431 and 2432.

## WebGPU review fixes (branch `fix-webgpu`, cut from `rendering-backends` at `9fd6ad9d`, 2026-11-24)

The independent review of the WebGPU backend gave 14 findings. All 14 were checked against the code and all hold. The changes are in `renderapi/webgpu/`, `passes/webgpu*.py`, `windowsystem/webgpu*.py`, `ui/draw.py` (one hook) and `docs/renderapi.rst`.

### What changed

- Device loss: wgpu-py 0.33 reports a lost device by logging `DEVICE LOST!` and the reason on its `wgpu` logger, and `GPUDevice.lost_async` raises `NotImplementedError`. `WebGPUDevice` watches that logger (and the error text of a failed `submit`), sets `lost` and raises `DeviceClosed`. `WebGPUTargets.liveDevice()` makes a new device on the same adapter choice with new targets, surface and presenter; the pass starts its resources again, the joint palette and the overlay renderer follow, a frame that fails on a lost device is dropped, and a window system that cannot make a device closes. The records name no device, so every open device is marked.
- Shader modules are made once for each source on a device. `create_shader_module` of the lit surface takes 7.3 ms on lavapipe and 0.0015 ms from the table. A whole lit pipeline takes 170 to 180 ms on lavapipe, so the saving there is about 4%.
- Compile errors: `conditioned()` keeps line numbers and `SHADER_LABEL` gives the line each joined file starts at.
- wgpu names without a public call (`promise._thread_event`, the canvas context's `_get_capabilities` and `_present_info`) are checked when the device or surface is made, and the error carries the requirement of the `webgpu` extra read from the package metadata. A queue that cannot give its timestamp period turns the GPU timers off.
- Surface errors reach the log at warning with the exception, once for a run, and `Presenter` raises after 10 frames in a row without a texture. `vsync_for` makes wgpu-py's flag pick the mode `Presenter` chose.
- Retention: crowd tables unused for 30 frames, the shadow memory after 30 frames without shadow maps, `NodeDrawer.node` (now weak) and `_Ground.shading` no longer keep a replaced scene alive.
- `SkinPalette` has a free list that splits and merges and gives the end of the palette back to `used`; a collected mesh queues its range and the render thread takes it in.
- `WebGPUPass.__init__` sets only `PERSISTENT`; `_reset_device_state` sets the rest and is what `_forget` calls. Picks in flight at a device change are answered as finding no surface.
- Encoding flags are reset at the start of a frame and cleared in `finally`. Shadow depth arrays are kept when a frame needs fewer layers. Textures are known by a digest. A failed `submit` frees its timers. `_PickBatch.parts` is an empty tuple. The device asks for 24 sampled textures and no more samplers (13 are bound).

### Cost

A/B of `OnDraw` CPU against `9fd6ad9d`, 150 spheres and a floor at 320 by 180, medians of alternated runs.

| scene | llvmpipe before | llvmpipe after | Radeon 8060S (RADV) before | after |
| --- | --- | --- | --- | --- |
| plain | 1.53 ms | 1.39 ms | 0.548 ms | 0.533 ms |
| shadows, 2 cascades | 1.59 ms | 1.52 ms | 0.577 ms (10 runs) | 0.577 ms |
| 16 by 16 texture on every sphere | 3.42 ms (8 runs) | 3.10 ms | 1.841 ms | 1.826 ms |

The per-frame additions are one `liveDevice()` call, `CrowdRows.advance()`, `_begin_encoding()` and one counter in the shadow memory.

### Left, and why

- Pipelines are compiled at their first draw. A warm-up needs the set of variants a scene will draw, which only the scene knows; the first skinned, scattering, pick or wire draw still hitches by one pipeline compile.
- `WebGPUPass` is one class of about 170 methods. Splitting it into shadows, crowds, mirrors, text and picks is a change of its own: `_reset_device_state` is where a collaborator's state would move to.
- `backends/webgpu/resources.py` and `targets.create_target` are used by tests alone, and `rhi.Device` has WebGPU-shaped strings. Both need a decision on whether a second RHI implementation is planned.
- The `wgpu` upper bound is the `webgpu` extra in `pyproject.toml`, which another branch changes. `wgpu_requirement()` reads whatever it says.
- A real device loss could not be provoked here: the tests send the log records wgpu sends. The GLFW path through a real window was not run; `test_webgpu_window.py` runs it against a stand-in for GLFW and a surface made of a texture.

## webgpu-glfw: an adapter that cannot present, and glfw.terminate (branch `glfw-surface-abort`, 2026-11-24)

### The abort

`WebGPUGLFWWindowSystem` with `webgpuAdapter='opengl'` (wgpu's OpenGL backend, radeonsi) on a Wayland window aborted the process:

```
thread '<unnamed>' panicked at src/lib.rs:605:5:
Error in wgpuSurfaceConfigure: Validation Error
  Surface does not support the adapter's queue family
fatal runtime error: failed to initiate panic, error 5, aborting
```

- Faulting frame: `wgpuSurfaceConfigure`, called from `GPUCanvasContext._configure_screen_real` (wgpu-py), from `WgpuSurface.configure`, `Presenter.configure` and `WebGPUGLFWWindowSystem.bindDevice`.
- Cause: the device was made before the window's surface existed, from an adapter chosen by name only. wgpu configures a surface for any adapter and panics when the adapter cannot present to it. The panic unwinds into wgpu-native's `extern "C"` frame, Rust aborts there, and Python gets no exception, so no `try` around the call can catch it.
- `GPUCanvasContext._get_capabilities(adapter)` answers normally for the failing adapter: wgpu-py fills in `bgra8unorm`, `fifo` and `opaque` where the native call returns null lists (`_get_capabilities_screen`). The capability query does not detect the case.
- `request_adapter_sync(canvas=context)` passes the surface as `compatibleSurface` and raises `RuntimeError` for a backend with no compatible adapter: `gl not compatible with provided surface` for the OpenGL backend, Vulkan RADV and lavapipe accepted. It names no adapter and takes no backend, so `presentable.py` asks once for each backend with an adapter (`WGPU_BACKEND_TYPE`, which wgpu-py reads at each request), with and without `force_fallback_adapter` for a CPU adapter and with both power preferences, and reads which enumerated adapters came back (backend, type, vendor id, device id, name).

### The fix

- `windowsystem/webgpuwindow.py`: `open` makes the canvas context (`canvasFactory`, `renderapi.webgpu.surface.canvas_context`) before the device and keeps it as `canvas`; `WgpuSurface` is made over it (`surfaceFactory(device, info, canvas)`), so a window has one native surface.
- `WebGPUTargets.makeDevice` passes `canvas` to `WebGPUDevice.create(prefer, canvas=...)`; `create` chooses the adapter as before and calls `presentable.require_presentable`. `replaceDevice` goes through `makeDevice`, so a replacement device is held to the same rule.
- `renderoptions.scoped_env(changes)` sets and removes variables for a body and restores them; the request's `WGPU_BACKEND_TYPE` goes through it.
- `NotPresentable(DeviceUnavailable)` names the adapter, the window system and the adapters that can present. `device.py` changed by a parameter and a call.
- Tests: `test_webgpu_presentable.py` (table-driven), the refusal, acceptance and replacement cases in `test_webgpu_window.py` (no surface is made for a refused adapter), and `test_webgpu_glfw_real_window.py::test_an_adapter_opens_a_window_or_is_refused_and_never_aborts_the_process`, which runs `software`, `hardware`, `vulkan` and `opengl` in a child process. Without the fix the `opengl` case returns -6.

### glfw.terminate after a WebGPU window (branch `glfw-terminate-crash`, 2026-11-24)

`glfw.terminate()` segfaulted in `wl_display_disconnect` (libwayland-client 1.22.0) after a `webgpu-glfw` window was opened and released. The first handling was `terminatesGLFW = False`, which left GLFW initialised at the end of `mainLoop`; the flag is deleted and `terminate` runs.

Rates before the fix, by script (`glfw.terminate()` called directly after `system.release()`, software adapter): 8 of 60 runs crashed with 3 presented frames; 15 of 20 with `time.sleep(1.0)` and 3 more presents, no event dispatch, after the first 3; 0 of 20 when `glfw.poll_events()` came before `terminate`.

Cause 1, a queued event for an unloaded library (the crash in `terminate`):

- gdb on a crash: `SIGSEGV` at libwayland offset 0x6245, the closure destructor called from `wl_event_queue_release` from `wl_display_disconnect`. The closure in `rdi`: sender id 0x1f, opcode 0, one argument 0x1ad9, `message` pointer 0x7fa9e58d4550. That address is in a gap of the process map, between `libxcb-dri3` and `libffi`, where `libdecor-0.so` was mapped before `glfw.terminate()` unloaded it: its `.data.rel.ro` (offsets 0x9520 to 0x9c90 from the base) holds the protocol message tables, and `strings` shows `xdg_wm_base`, `ping`, `pong` in it.
- `WAYLAND_DEBUG=1` shows two `xdg_wm_base` binds, GLFW's (`@16`) and libdecor's (`@31`, 0x1f). KWin sends `xdg_wm_base@31.ping(serial)` shortly after a window's first buffer; a loop that dispatched events at the end saw it in 4 of 12 runs, and a loop that slept 1.5 s before releasing in every run.
- Mesa's Vulkan window-system layer reads the display socket inside a present, and libwayland files every event it reads in the queue of the proxy it is for. A ping for libdecor's proxy lands in the default queue, which only `glfw.poll_events()` dispatches (3 more presents after a 1 s stall with no dispatch crashed 19 of 20 runs; the same with a `poll_events` before `terminate`, 0 of 20). `glfw.terminate()` unloads libdecor, then `wl_display_disconnect` destroys the queued closure, whose message table is gone.
- It needs a read by Mesa after the last dispatch and a ping that has arrived by then, so it is intermittent. Nothing in it is a wgpu object: the faulting data is libdecor's.

Cause 2, the canvas context released after the display (a different crash, at interpreter exit or in a later collection):

- `presentable.request_for` asks wgpu-py for an adapter with `canvas=` for each backend, and wgpu-py raises `RuntimeError` for a backend that cannot present (the OpenGL one on this machine). The error sits in a promise that is a local of `request_adapter_sync`, whose frame the error's traceback holds, and that frame holds `canvas`. The cycle kept the `GPUCanvasContext` alive after `release()` until the cycle collector ran; with `gc.disable()` the context was alive at `glfw.terminate()` (its referrers after release were frames of `request_adapter_sync` and `request_for`).
- The collector then ran `GPUCanvasContext.__del__`, `wgpuSurfaceRelease`, Mesa's `wsi_wl` surface destroy and `wl_proxy_marshal_flags` on a display that `terminate` had freed: segfault, or `pthread_mutex_lock` assertion, or a hang in the next `glfw.init`. With the dispatch in place and these two changes removed, 4 cycles of open, main loop and terminate crashed or hung in 8 of 8 runs.
- It also made the earlier script results look random: a collection that happened to run in `release()` hid it.

Not causes: the window's surface and the presenter (released before `terminate` in both), the device and adapter (alive until a collection, and `gc.collect()` before `terminate` left the rate at 2 and 3 of 30), wgpu's OpenGL/EGL backend, a poller thread (the other threads of the crashing process were idle in futex waits and the faulting thread is the main thread in libwayland).

The fix:

- `GLFWWindowSystem.terminateGLFW()` (static): `glfw.poll_events()`, then `glfw.terminate()`; `mainLoop` ends through it. After the release of everything that reads the display, one dispatch empties the default queue, and `terminate` reads no socket.
- `presentable.request_for` sets `err.__traceback__ = None` for the refused request, so no frame holds the canvas.
- `renderapi.webgpu.surface.release_canvas(context)` calls the wgpu-py context's `_release` (what its `__del__` runs, once), and `WebGPUGLFWWindowSystem.abandon` calls it after the device is closed and before the window is destroyed: the native surface goes in a fixed place in the order, whoever else holds the Python object.
- `terminatesGLFW` is deleted from both window systems; `webgpuwindow.py` and `glfw.py` keep their direct `glfw.terminate()` where `create_window` failed, since nothing has read that display.

Tests:

- `test_webgpu_window.py::test_the_main_loop_ending_destroys_the_window_dispatches_the_display_events_and_terminates_glfw` and `test_releasing_gives_the_canvas_surface_back_before_the_window_and_before_glfw_ends` (the order `release_canvas`, `destroy_window`, `poll_events`, `terminate`), and `test_releasing_leaves_nothing_holding_the_canvas_the_surface_the_presenter_or_the_device` (weakrefs dead with the collector off).
- `test_webgpu_presentable.py::test_a_request_wgpu_refuses_leaves_nothing_holding_the_canvas`: real wgpu, the `Null` backend, collector off. Red without the `__traceback__` line.
- `test_webgpu_glfw_real_window.py::test_the_main_loop_ending_terminates_glfw_after_frames_were_presented_through_mesa` (gated by `OPENGLCONTEXT_REAL_WINDOW=1`): a child process, 4 cycles of open, `mainLoop`, `terminateGLFW`; the frame presents, sleeps 1 s and presents 3 more times with no dispatch.

Red and green, 4 cycles per run, software adapter, real Wayland window: with `terminatesGLFW` removed and none of the three changes, the gated test returned -11 in 10 of 10 pytest runs; with them it passed in 10 of 10. The same child with only the `poll_events` removed: 8 of 8 runs crashed. With only the two canvas changes removed: 8 of 8 crashed or hung. With all three: 8 of 8 passed.

### Adapters on a Wayland window with the Radeon 8060S

| adapter | result |
| --- | --- |
| `software` (lavapipe) | window opens, 3 frames presented |
| `vulkan` (RADV) | window opens, 3 frames presented |
| default (RADV) | window opens, 3 frames presented |
| `opengl` | `NotPresentable` naming the adapter and the two that can present |

## One device interface (branch `device-unify`, cut from `rendering-backends` at `e8be8cc2`, 2026-11-24)

`render/device.py` is the one device interface. `renderapi/rhi.py` is deleted. `tests/unit/backends/test_device_interface_duplicates.py` fails when a module of `render`, `renderapi` or `backends/webgpu` defines a class that `render/device.py` defines (23 names shared before).

### Which interface survived

- Vocabulary (enums and frozen descriptions): `render.device`. It is API-free, validates on construction, is used by the GL, GLES and WebGPU backends (`PrimitiveTopology` is imported in 41 places) and has the members `rhi` lacked (`BindingKind`, `ShaderStages`, `VertexStep`, `BlendOperation` for alpha, `IndexFormat`). Its enum values are WebGPU's strings, so `WebGPUDevice` passes `.value` to wgpu and a misspelled `'triangle-lst'` is a `ValueError` in the enum, not a wgpu validation error at a pipeline.
- Abstract classes (`Device`, `Frame`, the two encoders, `Buffer`, `Texture`, `Sampler`, `Pipeline`, `BindGroup`, `Readback`, `GpuTimer`, `Surface`): those of `rhi`, moved into `render/device.py` in place of the protocols. The protocol `Device` had no implementer; `WebGPUDevice` implements the abstract one, and 28 production modules (22 of them passes, window systems and the character code) and 21 test files import it. Implementing the protocol's description-taking calls would rewrite 205 production and 270 test call sites, and `create_texture`, `create_buffer`, `create_bind_group` and `Frame.render_pass` are called many times a frame. Those calls keep plain arguments; `create_pipeline`, which runs once for a pipeline, takes a `PipelineDescription`.
- `Device.capabilities` (`RenderCapabilities`) was in the protocol and in no device. It is not in the abstract class; WebGPU reports its limits as attributes of the device (`uniform_alignment`, `storage_limit`, `texture_stage_limit`).

### Commits, one class or group each

| commit | classes |
| --- | --- |
| `5eb5b30f` | `BufferUsage`, `TextureUsage` |
| `24224973` | `VertexAttribute`, `VertexLayout`, `BlendState`, `DepthState` |
| `ccb58a04` | `backends/webgpu/resources.py`, `WebGPUTarget` and the rest of `targets.py` but `begin_pass`, `WebGPUBackend.resources` |
| `aa093fce` | `BindingLayout` |
| `4a95940f` | `PipelineDescription`, `ComputePipelineDescription`, `TextureFormat` and `IndexFormat` in the device's calls |
| `f0888fe1` | the abstract classes, `BufferBinding`, `TextureBinding`, `SamplerBinding`, `SurfaceCapabilities`; `rhi.py` deleted |
| `3ec6b6d9` | `_LossWatch` |

`24224973` has four classes in one commit because `DepthState` and `BlendState` are fields of `PipelineDescription` and the passes build the layouts and the states together.

### Behaviour that changed

- Review finding A10: `BlendState.alpha_operation` reaches wgpu as the alpha channel's own operation (the device used the colour operation for both); a blend with MAX for alpha and ADD for colour is made. A fractional `DepthState.bias` raises `DeviceUnavailable`; it was truncated by `int()`.
- A16: `backends/webgpu/resources.py` (189 lines) and 270 of the 333 lines of `targets.py` are deleted with `WebGPUBackend.resources` and `create_device`. `begin_pass` stays, because every colour, scatter, weighted, pick and shadow pass of `WebGPUPass` begins through it; it yields the encoder, sets the rect with `set_area` and refuses attachments of different sizes or of the wrong kind of texel. `test_render_resources_shared.py` ran the shared resource tests on WebGPU through that adapter; it now runs on `gl` and `gles`.
- A20: the docstring of the duplicates test said `render.device` was used by the GL-family backends; the module is the enums and descriptions they use, and now also the classes `WebGPUDevice` implements. The GL-family `PointRead` is a `Readback`.
- `_LossWatch` (review finding A14). wgpu logs `DEVICE LOST!` and `The WGPU device was lost (<reason>):` with no device in either record. The thread name is not a handle: wgpu calls the callback on the thread that made the failing call, which is any thread of the process. Each open device is now a suspect with the reason, and at its next call or read of `lost` it makes a 4-byte buffer; a lost device refuses it with `Parent device is lost` and is marked, a device that makes it is not. Measured with wgpu 0.33.0: after `GPUDevice.destroy`, `create_buffer` and `queue.write_buffer` raise `GPUValidationError`, and `queue.submit` aborts the process (`Error in wgpuQueueSubmit ... Parent device is lost`, exit 134). The check runs in `_alive`, which `submit` calls first, so a reported loss raises `DeviceClosed` there. The gap is a loss between the check and the submit, and a loss that wgpu does not log before the submit. `tests/unit/backends/webgpu/test_webgpu_device_loss.py` makes real losses with `destroy`, shows that of two open devices only the destroyed one is marked, and checks the two records' wording against the installed wgpu in a process of its own: wgpu logs the reason record in full for the first ten losses of a process and then only its first line, and `DEVICE LOST!` every time, which is why the first record alone makes a device a suspect. `_alive` tests one flag where it tested two attributes.

### Cost

`OnDraw` CPU of a WebGPU context, 150 spheres and a floor at 320 by 180, ms, median of alternated runs (base `e8be8cc2`, then this branch).

| scene | lavapipe before | after | Radeon 8060S (RADV) before | after |
| --- | --- | --- | --- | --- |
| plain | 1.717 | 1.630 | 0.570 | 0.557 |
| shadows, 2 cascades | 1.791 | 1.772 | 0.606 | 0.586 |
| 16 by 16 texture on every sphere | 4.845 | 4.824 | 2.216 | 2.161 |

Lavapipe: 9 alternated runs of 200 frames each. Radeon: 14 alternated runs of 300 frames each, the process pinned to two cores (`taskset -c 6,7`), under the bench lock with the quiet check. Unpinned, the textured scene on the Radeon is bimodal in both trees (2.1 to 3.6 ms a run); 38 runs of each gave medians of 2.441 before and 2.606 after, first quartiles of 2.253 and 2.272, minima of 2.089 and 2.025. A `cProfile` of 150 frames of that scene on the Radeon shows the same call counts in both trees (2.79 and 2.78 million calls) and no function that grew. `OnDraw` makes no more calls than before: `_alive` is one flag test, a usage flag is found once per combination (seven flag tests cost 0.48 us a buffer, one lookup costs 0.08 us), `begin_pass` no longer builds a target object and `Mesh.layouts` copies nothing.

### Left

- `Device.create_sampler(filter, wrap, compare, ...)` takes WebGPU's strings (`'clamp'`) where the GL family's `SamplerDescription` has `FilterMode` and `WrapMode`; 30 production and 22 test call sites. The classes are not duplicated; the spelling is.
- `Device.create_texture(width, height, format, usage, ...)`, `create_buffer` and `Frame.render_pass(color, depth, ...)` take plain arguments where the GL family's `render.resources` and `render.targets` take `TextureDescription` and `RenderPassDescription`. A caller written for one cannot be pointed at the other.
- `WebGPUDevice` has no `RenderCapabilities`; `RenderCapabilities.detect()` under the WebGPU backend still answers the desktop baseline (review finding A8).
- `PassDraws.draw_elements(format=...)` ignores `format` (review finding A11).
- `begin_pass` and `PassDraws` are imported by the pass modules from `backends/webgpu`; `BACKEND_IMPORTERS` and the two OGC171 exceptions stay until the passes move.

### Tests

The device-interface set (`tests/unit/test_webgpu_*.py`, `test_rhi_webgpu.py`, `test_render_*.py`, `test_device_interface_duplicates.py`, `test_backend_boundary.py`, `test_es_parity.py`, `test_webgpu_parity.py`, `test_wheel_contents.py`, `test_optional_dependencies.py`) on llvmpipe and lavapipe offscreen: 3198 passed, 86 skipped, 5 xfailed at `e8be8cc2`, and 3209 passed, 86 skipped, 5 xfailed at the tip. The set was run whole on the interim states of this branch; the commits between were run on the files they touched and the files that import them, so a commit in the middle of the table can have a test of another file that fails there and passes at the next commit. `mypy` over `OpenGLContext` (842 files), `ruff` and `oglc-check` on the touched files pass at the tip.

## Parity suites on a machine with a GPU (branch `preflight-webgpu`, cut from `develop` at `1f6fdce7`, 2026-11-24)

### The failures

The full preflight of `develop` on Wayland with a hidden GLFW window on the Radeon 8060S (desktop GL is radeonsi, the WebGPU default adapter is RADV) failed 58 cases: 36 of `test_webgpu_parity.py`, 17 of `test_webgpu_layers_parity.py`,
`TestGlass::test_a_software_adapter_blends_glass_by_default` and the maximum-projection pick of `test_webgpu_volume.py`.  The suites passed on llvmpipe and lavapipe, the pair their tolerances were measured on (2 of 255, a mean of 0.1).

### Which picture differs

527 scenes of the parity and layer suites drawn on desktop GL on radeonsi, on llvmpipe, and on WebGPU on RADV, lavapipe and wgpu's OpenGL backend on radeonsi.  Scenes with a largest difference over 2:

| pair | scenes |
|---|---|
| llvmpipe GL against lavapipe | 89 (most carry a tolerance of their own: lines, wireframes, mirrors, cube seams, water) |
| radeonsi GL against RADV | 96 |
| radeonsi GL against llvmpipe GL | 138 |
| radeonsi GL against lavapipe | 151 |
| radeonsi GL against wgpu's OpenGL backend on radeonsi | 101 |
| RADV against lavapipe | 126 |

On the scenes named below WebGPU on RADV, lavapipe and wgpu's OpenGL backend agree with each other and with llvmpipe GL, except the noise scene and `point light in a room` (RADV is the odd one there); radeonsi's desktop GL is the odd one, and wgpu's OpenGL backend on the same radeonsi agrees with it.  The differences are the driver's:

- Points and the shadow of points: 11 to 24 pixels differ by up to 255, a sprite a pixel away from where the other rasterisers put it.
- A hard edge: `a clipped shadow` 2 pixels by 255; nine zone scenes 2 pixels (6 in one) by 69 to 105 (the sign of an interpolated distance one ulp from zero); solid and extruded text 1 pixel by 147 and 171; a skinned bar 1 pixel by 149; ten terrain scenes 1 pixel by 119 to 213; four water scenes 1 to 2 pixels by 60 to 161; `a scoped light` 6 pixels by 27; `instanced shadows of a spot` 1 pixel by 11; `splats casting shadows` 1 pixel by 12.
- A mean: `terrain close to the ground` 0.38 against 0.26 between llvmpipe and lavapipe (a minified detail texture).
- Rounding: the HDR backgrounds 2 to 25 pixels by 4 to 7, the LOD and glass scenes 1 to 2 pixels by 3, `point light in a room` 12 pixels by 14 on RADV only.

A tolerance of 2 of 255 is a statement about two CPU rasterisers that share a compiler lineage; it does not describe radeonsi.  The tolerance is unchanged.  Each parity comparison draws both sides on CPU rasterisers.

Two causes were the engine's:

- Noise generators: the hash of a lattice cell was `fract(sin(dot(cell, k)) * 43758.5453)`, so the pattern is the device's rounding of a sine.  `noise generators` differs between radeonsi GL and llvmpipe GL by 225 of 255 on 1142 pixels (mean 12.1) and between RADV and lavapipe alike, while radeonsi GL and RADV differ by 87 on 3.  The volume march started each pixel's ray at `fract(sin(dot(pixel, k)) * 43758.5453)` of a step, which put the first sample that is half opaque at another place on radeonsi: the pick of `volume with a maximum projection` at (30, 30) answered the volume on lavapipe, RADV and llvmpipe and nothing on radeonsi.
- The EGL window system took the first config `eglChooseConfig` returned.  EGL lists wider channels first, so the colour buffer of a context asked for 8 bits was 10 bits on both the radeonsi device and the software device (`GL_FRAMEBUFFER_ATTACHMENT_RED_SIZE` 10), and bytes read from it are rounded differently from a window's 8-bit buffer (`the shadow of points` mean 0.104 against 0.1, `a clipped glass ball` 0.16 against 0.1 between the same two software rasterisers).  The llvmpipe offscreen run had 8 bits because its display is the surfaceless platform's.

### What changed

- `scene_context(..., software=True)` and `glcontext.software_settings`, `software_unavailable`, `api_unavailable(api, software=True)`: desktop GL on the software device of an EGL display (`windowsystem='egl'`, `LIBGL_ALWAYS_SOFTWARE` for the block) and WebGPU on the software adapter (`OPENGLCONTEXT_WEBGPU_ADAPTER=software` for the block); nothing changes where the run's GL is a CPU rasteriser.   A machine whose desktop GL is a GPU and which has no CPU device for it (Windows, macOS) skips the parity comparisons with that reason.
- `test_webgpu_parity.py`, `test_webgpu_layers_parity.py` and `test_webgpu_volume.py` draw both sides with `software=True`.  `test_webgpu_backends.py` pairs `hardware:opengl` with the GPU's own desktop GL and every other adapter with the CPU one, so `hardware:vulkan` and `software:vulkan` run on this machine (77 passed, 4 xfailed, 78 skipped for lack of an adapter) where 52 skipped before.
- `TestGlass::test_a_software_adapter_blends_glass_by_default` and the software-sky test name `webgpuAdapter='software'`: the test was written for lavapipe and asked for the default adapter, which is RADV here (`transmission_mode()` was `full`).
- `chooseConfig` of `windowsystem/egl.py` reads up to 64 configs and takes the first whose colour channels are the widths asked for.
- `texGenHash` of `_texgen_inc.glsl`, `tex_gen_hash` of `pbr_lit.wgsl`, `pixelJitter` of `volume.frag` and `pixel_jitter` of `volume.wgsl` hash with 32-bit integer arithmetic (a multiplicative combine of the cell's integers and a two-round xorshift-multiply finaliser, the top 24 bits as a float).  `noise generators` drawn on radeonsi GL and on llvmpipe GL differ by at most 1 (mean 0.06, 225 and 1142 pixels before); radeonsi GL and RADV are identical; the pick of the maximum projection is the same node at all 25 points on both GL devices and both WebGPU adapters.
- `tests/unit/backends/webgpu/test_webgpu_device_agreement.py`: the noise scene and the pick drawn on the GPU and on the CPU rasteriser, and every shader scanned for a hash made of a sine.  `tests/unit/tooling/test_scene_software.py`: the settings and the keyword.  `tests/unit/context/test_eglcontext.py`: the channel widths of a config on each device.

Red and green: the agreement tests failed on the four sine hashes (`noise generators` on GL and on WebGPU, the GL pick, four shader scans) and pass with the integer hashes; the EGL widths failed with `[10, 10, 10]` on both devices and pass with `[8, 8, 8]`; `test_scene_software.py` fails 9 of 9 without the keyword.  The preflight's 58 failures pass on the GPU machine (916 passed in the parity, layer, volume, pass, EGL and agreement files, and the same files pass on llvmpipe and lavapipe offscreen).

### Left

- The suites compare CPU rasterisers on a GPU machine.  What the GPU draws is compared by `test_webgpu_backends.py` with the slack it carries (`hardware:vulkan` against llvmpipe GL, `hardware:opengl` against radeonsi GL).  No comparison holds radeonsi GL and RADV to a measured tolerance of their own; the 96 scenes that differ between them are the table above.
- `test_pick`, `test_parts`, `test_splats` and `test_generated` compare picks and one picture with desktop GL on the machine's own GL; they pass and are not changed.

## Release readiness (2026-11-24)

State of `develop` at `4a6c5c1e`, local only:

- Full preflight: every project passes except `openglcontext-towns`, whose typecheck imports `OpenGLContext.passes.mirrorprobe` from the unmerged `river-probe` branch and whose `spikes/lod_pop_baseline.py` has an OGC121 finding. `openglcontext` passes 5 of 5 gates (tag `preflight/openglcontext` at `8f18809`; three commits of test fixes follow it, so run `tools/preflight.py openglcontext` again before releasing).
- ES suite on the final tip: 3 failures of 23720; `test_multisampling` and `test_the_film_is_recorded_by_the_hardware_encoder` need a GPU and pass on one, the third is fixed in `4a6c5c1e`.

Steps for the release, in the order `tools/release.py` takes them:

1. Push `tests/reference_images` (recorded by `openglcontext` at `630325c`; the release refuses until a branch of its remote contains it).
2. Re-run `tools/preflight.py` over the projects being released, so each `preflight/<project>` tag is at its HEAD.
3. `tools/release.py --dry-run` with credentials that can fetch `origin`: it lists the last tag, the diff and the CI state per project.
4. Versions to choose: `openglcontext` (516 commits since v3.0.0a9), `pyopengl` (12 commits since v4.0.0b1), `pyvrml97`, `pyopengl-video` and `openglcontext-checks`, each with unreleased commits. Dependent floors in `glisteel-editor` and `marble-editor` are written once their dependencies are on PyPI.
5. `tools/release.py --bump <level> --apply <projects>`.
