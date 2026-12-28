# Temporal rendering and screen-space lighting

**Status:** 🟡 Landed, with open items. Phases 1 to 11 are in `develop`, on GL and
WebGPU, off by default ("Status by phase"). Open: parts of phase 0 (the three
starting facts, the cost of a fragment-stage prepass), the 4 by 4 reference exit
of phase 4, and the lists under "Progress". The sections from "Why this belongs
in the engine" on are the design as decided on 2026-11-27.

The engine draws every frame from nothing: no history, no per-pixel normals, no motion, no
ambient occlusion, no screen-space reflections. This plan adds a thin G-buffer, temporal
anti-aliasing and upscaling, ambient and specular occlusion, screen-space reflections with a
coverage cascade, a light-probe grid for moving objects, and baked lightmaps. Screen-space global
illumination (SSGI) is a follow-on, gated on the measurements of the earlier phases.

The design follows Ben Houston, "Building the AAA Lighting Pipeline in Three.js" (part 5 of a
series, 2026-11-09), which measures Three.js against the pipeline shipped games use. The article is
the checklist. The algorithms come from the published papers listed under "References", and no
Three.js code is copied. Its timings are from Three.js on other hardware (an Apple M3 for the SSGI
figures) and are not targets here.

## Progress (branch `temporal-lighting`, 2026-11-27; render scaling on branch `taau`)

Built, with tests, off by default:

- The options `temporalAA`, `renderScale`, `dynamicResolution`, `textureLodBias`, `ambientOcclusion`,
  `ambientOcclusionRadius`, `screenSpaceReflections` and `ssrMaxRoughness`, their environment variables and settings
  entries.
- `passes/temporalaa.py` (jitter, frame plan), `passes/taapass.py` and `shaders/taa_resolve.*` (the resolve:
  camera reprojection of the nearest surface, Catmull-Rom history, variance-clipped colour box), and
  `passes/temporaldriver.py`, with tests against a supersampled edge and a context frame.
- `passes/normalcoding.py` and `shaders/_octahedral_inc.glsl`, the shader held to the NumPy twin by a rendered test.
- The G-buffer (D1 revised above): `pbr.frag` with `PBR_GBUFFER` writes normal, roughness, metallic, surface class,
  base colour luminance, image-based diffuse and specular light and the specular lobe's weight to attachments 2 to 6
  of the scene target (`passes/gbuffer.py`); only an opaque PBR draw writes it; `PBRShaderProgram.set_gbuffer`
  recompiles the programs when the option changes; a context with fewer than seven draw buffers draws without it.
- Ambient occlusion (`passes/ambientocclusion.py`, `shaders/gtao.frag`, `ao_apply.frag`): two-slice GTAO at
  half resolution, bent normal, joint bilateral upsample, multi-bounce diffuse, specular occlusion by cone overlap.
  Tests: a synthetic floor and wall (the visibility profile into the crease, the bent normal leaning away, an open
  floor keeping its normal, class 0 untouched, specular) and a context frame.
- Screen-space reflections (`passes/hiz.py`, `passes/screenspacereflections.py`, `shaders/hiz.frag`,
  `ssr_trace.frag`, `ssr_resolve.frag`, `ssr_apply.frag`): Hi-Z pyramid held to NumPy by a test, GGX visible-normal
  rays traced through it, previous-frame colour at the reprojected hit, coverage-aware filter, clamped temporal blend,
  correction of the covered share of the image-based specular light. Tests: a mirror floor against the analytic
  reflection of a striped wall, and a context frame.
- `taau` (phase 4): the scene is drawn into a target of `renderScale` times the window's size and the
  resolve is the window's. Each output pixel gathers the scene's samples by a Gaussian of 0.24 window
  pixels standard deviation (in scene pixels, `0.24 * scale`) about the jittered sample centres, 4 by 4
  samples, and adds the weight to the alpha of its history; the history is capped at
  `max(historyLength, jitter cycle)` frames of weight. Motion is the nearest depth's in the scene's 3 by 3.
  A `renderScale` change drops the history.
- Readers of the viewport (`passes/drawingsize.py`, `docs/lighting-pipeline.rst#temporal-upscaling`): the
  views' rectangles are in the scene's pixels while a `taau` frame is drawn; measures authored in the
  window's pixels (line width and dashes, point sizes, particle sizes, screen-aligned text, layouts in
  pixels, world-space glyph raster density) read the window's. Tile screen-space error and the reflection
  atlas's size stay the window's. The HUD and overlay draw after the resolve at the window's size.
- Picking while a frame is resolved uses the selection render at the window's size with the unjittered
  projection (D2); the id buffer is not used.
- Texture mip bias (`render/lodbias.py`): each mipmapped texture's `GL_TEXTURE_LOD_BIAS` is
  `log2(renderScale) + textureLodBias`, written to the textures of a context when the bias changes and to a
  texture when its sampling is set. `pbr.frag`, `terrain_splat` and the vegetation shaders are unchanged.
- Dynamic resolution (`passes/dynamicresolution.py`): a GL-free controller over 0.5, 0.588, 0.667, 0.8 and
  1.0, with `renderScale` as the ceiling and a `GpuTimer` around the world's draw and the resolve.
- On-demand drawing: a resolved frame tells the context how many frames a still camera wants
  (`Context.framesToConverge`) and requests the next; `wantsMoreFrames` and `SettleCapture` wait for 0.
- `docs/lighting-pipeline.rst`, `docs/capturing.rst`, `docs/multiview.rst`, `docs/environment.rst`.

- `oglc-lighting-lab` and `docs/lighting-pipeline.rst`.

Measured on llvmpipe at 96 by 96, `renderScale` 0.5, after 32 frames, against the scene drawn at 192 by 192 and
averaged over 2 by 2 blocks in linear light (mean absolute error in levels of 255, `tests/unit/passes/test_taau_quality.py`):

| Scene | `taau` 0.5 | One sample a pixel at 96 | Bilinear upscale of one 48 frame | `taa` at 96, 20 frames |
|---|---|---|---|---|
| Slanted edge | 0.85 (32.5 dB) | 1.93 (24.3 dB) | 4.42 | 0.72 |
| Two-texel checker floor | 7.17 | 7.92 | 21.46 | 6.20 |
| Two-texel checker floor, mip bias cancelled (`textureLodBias` 1) | 15.18 | | | |

The edge's error after 8, 16, 32 and 40 frames is 1.39, 0.99, 0.85 and 0.89. In the pixels within one pixel of a
slanted edge (the 3 by 3 dilation of the partial-coverage pixels) the error is 0.025 of the range at 0.5, 0.030 at 0.588,
0.027 at 0.667 and 0.023 at 0.8, against 0.056 for one sample a pixel at full size and 0.023 for a converged `taa`;
a bilinear upscale has 0.12, 0.09, 0.08 and 0.07. The Gaussian's deviation was chosen from a sweep of
0.16 to 0.4 window pixels: 0.24 has the least error at 0.588, 0.667 and 0.8, and 0.005 more than the least at 0.5, where 0.16 reads
0.020 and has 0.039 at 0.588. A moving camera at 1.4, 2.9 and 5.8
pixels a frame for 14 frames leaves no pixel more than 30 levels from the reference outside 3 pixels of an
edge, and the mean error is 2.78, 1.81 and 0.99 against 3.13, 2.28 and 1.36 for the bilinear upscale of
a half-size frame without history. The history length of a moving image changes the error little
(2.5 to 2.8 at 1.4 pixels a frame for lengths of 4 to 32). Phase 4's exit asks for 2 dB of a 4 by 4 reference at 0.67, which these tests do not measure; the figures above are against 2 by 2.

Measured (2026-11-27, Radeon 8060S, Mesa 25.2.8, offscreen EGL under the bench lock, `oglc-lighting-lab` scene, no
shadows, median of 40 frames of `OnDraw` plus `glFinish`, so CPU and GPU together):

| Option | 1920 x 1080 | 3840 x 2160 |
|---|---|---|
| none | 8.06 ms | 9.90 ms |
| bloom (the HDR wrap alone) | 8.96 | 12.34 |
| `temporalAA='taa'` | 9.64 | 11.96 |
| `ambientOcclusion='gtao'` | 9.03 | 13.96 |
| `screenSpaceReflections` | 10.87 | 16.05 |
| all three | 10.94 | 19.77 |

Every option includes the HDR wrap, the full-size HDR target and, for the last three, the G-buffer attachments.
Writing the G-buffer costs 0.3 ms at 4K; the rest of each option is its passes. Per stage, serialised with
`glFinish` at 4K: occlusion search and correction 2.5 ms; reflections: pyramid 1.0, trace 0.8, filter 0.9,
apply 1.1, colour copy 0.5. After the reflection filter moved to the rays' size and the pyramid started at half the
depth's size (no depth copy), 4K reads 10.2 ms for the wrap, 13.4 with reflections (3.2 over the wrap, from 4.6),
12.4 with occlusion and 17.1 with all three. The phase targets of 1.0 ms for occlusion and 1.5 ms for reflections are replaced by what the passes cost at their cheapest setting: occlusion runs at half size with two slices of six steps (2.2 ms at 4K), reflections trace at half size with a pyramid, a filter and a resolve (3.2 ms). The exit that matters is the frame: with `renderScale` 0.5 all of them together cost 0.1 ms less than no option (walk table below).
The costs fall with the area drawn, which is what `renderScale` is for.

Measured on a walk (2026-11-27, same machine, `tools/walkthrough.py` over `openglcontext-towns/samples/tiles-breton` at 3840 x 2160,
the whole route through the viewer, frame interval from the session telemetry, options by environment variable; nothing in the world moves
on its own, so a resolved frame writes no motion):

| Configuration | fps | median frame | 99th percentile | frames over 16.7 ms |
|---|---|---|---|---|
| none | 85.4 | 11.6 ms | 21.5 | 4928 |
| `taa` | 70.4 | 14.4 | 23.2 | 7349 |
| `taau`, scale 0.667 | 91.4 | 10.7 | 19.2 | 2440 |
| `taau`, scale 0.5 | 109.7 | 8.9 | 15.6 | 213 |
| `taa`, occlusion and reflections | 53.3 | 18.3 | 30.9 | 9912 |
| `taau` 0.667, occlusion and reflections | 70.3 | 14.5 | 22.4 | 7319 |
| `taau` 0.5, occlusion and reflections | 85.8 | 11.5 | 19.9 | 3808 |

- At the window's size the pipeline costs frame time: `taa` 2.8 ms, with occlusion and reflections 6.7 ms.
- `taau` pays for itself: at 0.667 it is anti-aliased and 0.9 ms faster than no option, at 0.5 it is 2.7 ms faster and the
  walk holds 60 fps for all but 213 frames.
- Occlusion and reflections at 0.5 cost 0.1 ms less than no option at all, and at 0.667 2.9 ms more.
- The lab hall at 3840 x 2160 shows the same order: occlusion and reflections 19.9 ms at the window's size, 14.9 ms at 0.667 and
  12.9 ms at 0.5, against 11.0 ms for none.
- A first run of this walk with the options set by environment variable changed nothing: a field nobody wrote answered from
  the pass's own default, not from its variable. `renderoptions.LIGHTING_OPTIONS` now holds each option's variable and default for the
  fields and the passes alike (`tests/unit/scenegraph/test_lighting_options_environment.py`).
- Dynamic resolution on the same walk with occlusion and reflections on: median frame 16.8 ms against 18.6 ms at a fixed scale of 1.0, 99th percentile 26.5 against 31.0, worst second 46 fps against 41.

Differences from the design above, and what is open:

- There is no `FrameTargets` object; `BloomPass` owns the HDR scene target and the G-buffer attachments, and the
  resolve and the screen-space passes own their textures.
- Object motion (phase 3b) is built for the shapes the PBR program draws one at a time, through the uniform path
  and shape records: `MotionHistory` keeps each path's modelview, `pbr.vert` writes the motion between the unjittered
  projections to attachment 7, and the resolve reprojects a surface the lit pass drew by it. Skinned vertices carry their
  pose's motion: `JointPalette.track_previous` keeps a buffer copy (`Buffer.copy_from`, on the device, at the start
  of each frame) of the palette as the frame before left it on texture unit 31, and `pbr.vert` skins the position
  by both. Instance groups carry the modelview of each instance a frame ago: `InstanceMotionBuffer`
  (`passes/instancemotion.py`) is one texel buffer per pass on texture unit 40, written by each group that moved
  (`PBRPass._instanceMotionBase`, from `previousMatrices` and the group's placements) and read in `pbr.vert` by
  `gl_InstanceID`. A vertex attribute could not carry it: locations 0 to 15 are taken. An 8-sphere group moving
  0.12 m a frame resolved to an error of 2.75 grey levels against a 2x supersampled reference, from 6.04 with
  the camera's motion alone (single shapes 2.69). An `InstancedShape` keeps its placements from the frame before in
  `MotionHistory.previous_placements` (by index, under the node's motion key; a changed count starts the history again), and
  `instance_matrices(..., within=)` puts the node's previous modelview through them, so a placement that slides within
  the node carries its own motion. The placements the view keeps are matched to the frame before by `InstancedShape.visibleRows`,
  which the gather stores as the third element of its `visiblePlacements` entry (`tests/unit/passes/test_motion_frame.py`). Impostors are moved by the camera
  alone, and the reflections still reproject by the camera.
- Terrain and the vegetation meshes write the G-buffer through programs compiled with `LAYER_GBUFFER` (`ViewPrograms` forms are keyed by it). The vegetation cards write it too (a normal leaning from the view towards up); other own-program draws write none, so they are not occluded.
- Terrain, vegetation and the unlit and background programs wrote display-referred colour into the linear HDR frame, which the composite tone-mapped and encoded a second time: a meadow was 60 levels brighter with `taa` on. `Display.hdr` / `DisplayBlock.frameHdr` make them write `untoned()` of the colour, and `SimpleBackground` clears to `displayed_to_hdr` of its colour (`tests/unit/passes/test_hdr_frame_layers.py`).
- Reflection rays are not shared between neighbouring pixels: sharing was built (each pixel reweighting its neighbours' rays by
  the ratio of its own GGX lobe to the lobe each ray was sampled from) and measured on a rough floor against a converged
  image, where it raised single-frame noise from 0.0237 to 0.0249 and added bias, so it was not kept. A hit is checked
  against the previous frame's depth.
- Phase 4's exit against a 4 by 4 reference at 0.667: a converged still edge resolves to 32.6 dB (mean error 0.82
  levels) against 24.3 dB for one sample a pixel at the window's size (`test_taau_quality.py`). The dynamic
  resolution controller is run on the walk below.
- Blended surfaces and OIT are composited into the scene before the resolve; the measured trail is in `test_taa_blended.py`.
- Vegetation dither moves each jittered frame (`uDitherShift` of the vegetation block).
- A window of several views or of layers is not resolved and ignores `renderScale`.
- WebGPU runs `taa`, `taau`, `dynamicResolution`, `ambientOcclusion`, `screenSpaceReflections` and `screenSpaceGI` ("WebGPU parity" below). The GL passes
  refuse bloom, the resolve and the screen-space passes where the context cannot render to RGBA16F
  (`float_render_target`), and the screen-space passes where it has fewer than 8 draw buffers or colour attachments.
- Phase 11 (SSGI) is built: `passes/screenspacegi.py` with `ssgi_trace`, `ssgi_resolve` and `ssgi_apply`, and the frame's
  previous picture in the shared `FrameHistory`. Attachment 1 of the G-buffer holds the diffuse colour while it is written.
  The estimate is qualitative: a gather over what is on screen, coverage a few per cent where a wall is a metre away, so a
  floor beside a glowing wall gains about a third of the red a lightmap gives it (`test_screen_space_gi_frame.py`). It costs
  6.4 ms at 4K over the HDR wrap with five steps a side, and all four options together 25 ms at 4K.
- Lightmaps (phase 9) are built; see "Lightmap track" below.

## Lightmap track (phase 9, branch `lightmaps`, 2026-11-27)

Built, with tests:

- `passes/lightmapcoding.py` and `shaders/_lightmap_directional_inc.glsl`: ambient colour, a dominant
  direction and its colour in two RGBA8 images (the first holds the ambient irradiance and the red share
  of the directional colour; the second the direction scaled by the root of the directional strength and
  the green share). The two images are bound as one texture, the second beside the first, so the lit
  program needs no sampler beyond the lightmap's (the 16-sampler budget has none to spare). The shader's
  decode is held to the NumPy one by a rendered test. Round trip error: ambient under 3 per cent from 0.25
  upward, direction under 0.4 degrees at full strength, directional colour 0.6 per cent of its mean.
- `scenegraph/lightmap.py`: the `Lightmap` node (`texture`, `directionTexture`, `uvSet`, `intensity`),
  the value of `PhysicalMaterial.lightmap`, in X3D's `OpenGLContext` component; the glTF material
  extension `OGLC_materials_lightmap` ([GLTF-ENGINE-HOOKS.md](GLTF-ENGINE-HOOKS.md)); the sample
  `docs/samples/nodes/Lightmap.x3d`.
- `pbr.frag`: one include, one `#define` (bit 23 of `materialTextures`) and a branch in the
  `hasLightmap` block. A directional lightmap replaces the environment's diffuse term and a light grid
  does not touch a lightmapped surface; an irradiance-only lightmap is added to the environment as
  before.
- `passes/lightmapbake.py` (no GL) and `passes/lightmapcapture.py`: `bake_lightmaps(context, shapes)`.
  Layout by charts and shelf packing; direct light per texel with shadows from ray tests; bounces from
  radiance cubes the pass captures at a coarse lattice of texels, reduced to ambient cubes and
  interpolated. A baked room matches the room lit by its lamp within 4 per cent of its mean, and
  turning a normal map changes the baked room's picture about 80 times as much as it changes one with
  irradiance alone (`tests/unit/passes/test_lightmap_bake_room.py`).
- `passes/lightmapgpu.py`: the bounces' cubes drawn by a program of their own. The scene's shapes are
  gathered once (`CaptureScene`); every face of a batch of up to 128 cubes is one instance of one indexed
  draw of each shape, landing in a layer of an array texture (`gl_Layer` from the vertex stage, or a
  geometry stage), the tiles laid out in a 2D texture and read once. A cube costs 0.15 ms against 4.8 ms
  for the render pass at 16 to a frame; Sponza (262 000 triangles, 103 lightmaps) bakes three bounces in
  87 s, 75 of them the direct light, where the scene capture took 7.6 minutes. The cubes equal the render
  pass's for the same lightmaps (`tests/unit/passes/test_lightmap_gpu.py`). `bake_lightmaps(capture='auto')`
  uses it where the driver can draw into array layers.
- `docs/lightmaps.rst`.

Not done:

- WGSL: the WebGPU pass draws a surface with a directional lightmap without it.
- Direct light by ray tests is binned in a grid across a directional lamp and on each face of a cube
  around a point or spot lamp; a bounding volume hierarchy is not built. A bake of a town tile is the
  work of `openglcontext-editor`, which calls the same functions per tile and writes the images through
  the glTF extension.
- A lightmap per shape needs a material per shape; a shared material cannot carry one.
- Shadows are exact (ray tests) in the bake and soft-shadow-mapped in the dynamic render, so the
  edge of a shadow differs by a texel.

### Lightmap bake spike

Question: gather the light that bounces once with a GPU radiance cube at each sample point (the
hemicube), or with a CPU path tracer? `tools/lightmap_spike.py` gathers it both ways at 42 points
spread over the surfaces of the test room (brick walls, a wood floor, a plaster ceiling, a sandstone
table, one lamp; flat colours; llvmpipe, 256 bits, one thread) and compares each with the path tracer
at 65 536 rays a point (8 192 for the larger scenes). The error is the sum of absolute differences over
the points as a share of the reference's sum.

| Triangles | Method | ms a point | Error |
|---|---|---|---|
| 24 | path tracer, 64 rays | 0.3 | 5.9 per cent |
| 24 | path tracer, 256 rays | 0.6 | 3.1 |
| 24 | path tracer, 1024 rays | 1.9 | 1.9 |
| 24 | path tracer, 4096 rays | 7.0 | 0.9 |
| 24 | path tracer, 16 384 rays | 37.8 | 0.4 |
| 24 | cube, 8 texel faces | 4.5 | 8.0 |
| 24 | cube, 16 texel faces | 4.6 | 6.8 |
| 24 | cube, 32 texel faces | 4.8 | 6.7 |
| 24 | cube, 64 texel faces | 5.7 | 6.6 |
| 384 | path tracer, 256 rays | 5.8 | 3.1 |
| 384 | path tracer, 1024 rays | 25.6 | 1.5 |
| 384 | cube, 16 texel faces | 4.7 | 8.5 |
| 1824 | path tracer, 256 rays | 38.7 | 2.5 |
| 1824 | path tracer, 1024 rays | 158.3 | 1.4 |
| 1824 | cube, 16 texel faces | 5.7 | 11.8 |

What the numbers say:

- The path tracer's cost grows with the triangle count (a ray against every triangle, no hierarchy):
  at 256 rays it is faster than a cube below about 300 triangles and 7 times slower at 1824. The cube's
  cost is flat, 4.5 to 5.7 ms, because the rasteriser does the intersection. A town tile has tens of
  thousands of triangles.
- The cube's error does not fall with its resolution (8.0 per cent at 8 texels to 6.6 at 64). What
  remains is the engine's own shading, which the cube captures and the path tracer, a Lambert surface
  with the 96 per cent diffuse share, does not: the mean of the cubes' answer is 6.3 per cent above the
  path tracer's at 24 triangles and 9.9 per cent above at 1824. The bake is meant to hold what the
  engine draws, so this is the lightmap's reference rather than its error. The quadrature error of
  the cube is the 1.4 points between 8 and 64 texels.
- 16 texels a face is the choice: 4.6 ms against 5.7 at 64 for 0.2 points of quadrature.

Choice: the GPU cube for bounces, as the plan says. Direct light stays on the CPU because a point
lamp is not in the cube (it is not geometry the pass draws) and its shadows are exact there. A bounding
volume hierarchy for the direct light's ray tests is the first thing a larger bake needs; the same
hierarchy would make the path tracer competitive again, and it is a second baker's work with no
change to the lightmap format.

## Status by phase (2026-11-27)

| Phase | State |
|---|---|
| 0 Spikes and baselines | Costs of each option measured at 1080p and 4K (Progress). The fragment-stage prepass was not built (D1 revised), so its cost was not measured. The three starting facts were not confirmed. |
| 1 Frame targets, jitter, previous-frame matrices | Options, jitter and plan, previous matrices in `MotionHistory`, the bloom target carrying the scene and the G-buffer. No `FrameTargets` object. |
| 2 G-buffer | Written by the lit pass for opaque PBR draws, the ground of a `SplatTerrain` and the vegetation tree and clump meshes (attachments 1 to 7, `_layer_gbuffer_inc.glsl`). Vegetation cards write it as well; other own-program draws write none. On WebGPU the same draws write it in the second pass (`_layer_gbuffer_inc.wgsl`, "WebGPU parity"). |
| 3 Motion | Camera motion by depth; per-shape motion for shapes drawn one at a time, skinned vertices (previous joint palette) and instance groups (previous modelviews in a texel buffer). A resolved frame writes it while a shape moved on its own in the frame before. Octahedral impostors move with their origin. |
| 4 TAA and TAAU | Done: `taa`, `taau`, render scale, mip bias, dynamic resolution, convergence frames, vegetation dither. The transparency decision: blended surfaces and OIT stay composited before the resolve; a pane crossing a textured wall leaves 0.01 levels of red excess one frame after it leaves (`test_taa_blended.py`), so no reactive mask is built. The 4 by 4 reference exit is not measured. |
| 5 Ambient occlusion | Done. 2.2 ms at 4K over the wrap at half size, two slices of six steps; the exit is the frame cost at `renderScale` 0.5 (Progress). |
| 6 Screen-space reflections | Done. 3.2 ms at 4K over the wrap; ray sharing between pixels was built, measured (noise 0.0237 to 0.0249) and removed. |
| 7 Probe grid | Done: arithmetic, GLSL lookup with visibility, `LightProbeGrid` node in X3D and glTF, bake, runtime probe updates, probe normalisation, zone capture size. See the probe grid track. |
| 8 Probe grid content in the editor | Done on branch `lighting-bake` of `openglcontext-editor`: `oglc-bake-probes` (a grid for each tile of a baked world, recorded through the `probegrid` hook and the tileset) and `oglc-bake-lightmaps` (lightmaps for the static shapes of each tile), with tests and docs. A frame is lit by the grid whose box holds the camera. X3D documents are not edited. |
| 9 Lightmaps | Done (the Lightmap track). |
| 10 WebGPU and GLES parity | WebGPU: `taa`, `taau`, `dynamicResolution`, the G-buffer pass, `ambientOcclusion`, `screenSpaceReflections`, `screenSpaceGI` and the shapes' own motion in a pass of its own ("WebGPU parity"; skinned figures, instanced groups and crowds included). The GLES backend refuses the G-buffer options below seven draw buffers. |
| 11 SSGI | Built (`screenSpaceGI`): a gather over two screen-space slices that replaces the covered share of the image-based diffuse light, with the previous frame's colour. The estimate is qualitative; it costs 6.4 ms at 4K over the HDR wrap (17.6 ms against 11.3). |

## Progress: the light-probe grid (branch `probe-grid`, 2026-11-27)

Phase 7 is built on `temporal-lighting`, with tests, and phase 8 is not:

- `passes/probegrid.py` (NumPy, no GL): L2 projection of a radiance cube by exact texel solid angle
  (reconstruction error 0.008 per cent of a band-2 radiance at 64 texels a face, 0.03 per cent at 32),
  cosine-lobe convolution, trilinear and tetrahedral weights, Chebyshev visibility with octahedral
  records and tiles, the whole lookup, `ProbeSchedule`, probe normalisation.
- `shaders/_probegrid_inc.glsl`: the lookup, held to the NumPy one by rendered tests in both modes, with
  visibility and with the zone share. `pbr.frag` takes an include and one block beside the `LightGrid`
  block.
- `LightProbeGrid` (fields `center`, `size`, `resolution`, `irradiance`, `visibility`, `bias`,
  `intensity`, `interpolation`, `probesPerFrame`, `enabled`): X3D in the `OpenGLContext` component, the
  `probegrid` `OGLC_hook` kind ([GLTF-ENGINE-HOOKS.md](GLTF-ENGINE-HOOKS.md)), the data file
  (`loaders/probegridfile.py`) and `docs/samples/nodes/LightProbeGrid.x3d`.
- `bake_probe_grid(context, grid)` (`passes/probegridbake.py`): per-probe cube captures with depth,
  multi-bounce, visibility from the depth cube; `ProbeUpdater` keeps probes fresh a few a frame.
- Zone captures: `ZoneEnvironment.captureSize` (default 128, from 32 to 512), `IBLProbe.convolve` takes
  the cube's size.
- `docs/probegrid.rst`.

Open:

- Phase 8: the editor's bake commands and the 3D Tiles output of grids per tile, in
  `openglcontext-editor`. The engine side is `bake_probe_grid`, `probegridfile` and the hook.
- Eight probes a pass through an array of cameras (the batching line of the design) is not built; each
  probe is one cube capture of six draws.
- The WebGPU pass draws without the grid. Blended and transparent draws use the program holding every
  part that fits and take the environment's diffuse light.
- The grid has no specular term of its own; it scales the probes' reflection.
- The reference comparison a character crossing a street is held to is made on a room: the grid
  between probes against a capture made at that point, within 20 per cent of the peak.

## WebGPU parity

Survey of `passes/webgpupass.py` (2026-11-27), before phase 10's code.

How a WebGPU frame is drawn:

- `draw_frame` encodes, in order: the shadow maps (depth-only passes into the map and cube arrays), the generated
  plans (mirror views into the atlas, zone probe faces, rendered textures), the stack's colour passes, the pick
  pass, the bloom chain and the overlay. One `Frame` is submitted.
- The colour passes draw into `system.color` (RGBA8, the window's size) or, where `planned.bloom` is set, into
  `chain.scene` (RGBA16F, the window's size, `_Bloom`). Depth is always `system.depth` (DEPTH24, the window's size),
  made by `WebGPUTargets.makeTargets(width, height)` when the window opens or resizes. A pipeline's colour format is
  `HDR_FORMAT` while `self._hdr` is set, else `COLOR_FORMAT`, and its depth format is `DEPTH_FORMAT`.
- HDR path: `_prepare_part` sets `bloom` from the `bloom` option (or a capture's `_capture_hdr`). The frame block's
  `hdr` flag makes `pbr_lit.wgsl` write linear light, and `encode_bloom` runs a bright pass, a separable blur at half
  size (`BloomPass.BLUR_ITERATIONS * 2` draws) and a composite into `system.color` that adds the glow, applies the
  tone curve and sRGB-encodes (`bloom.wgsl`). The overlay is drawn after it, at the window's size.
- Projection: `camera()` answers `(projection, model_view)` from the view platform. `_prepare_part` keeps the
  unjittered `projection` (with the far plane trimmed where every shape has bounds) in `self._projection` and
  `planned.projection`, and packs `webgpu_clip(projection)` into the `Frame` block and into `NodeFrame.clip` for the
  layer nodes. Shadow fitting, mirror views, zone captures and picks read `planned.projection`.
  A jitter goes on the clip matrix of the frame block and of `NodeFrame`, for the plan of the main frame of one part,
  and nowhere else.
- Sizes: the transmission backdrop, scatter buffer, OIT targets and pick targets are made from `target.width` and
  `target.height`, so a scene target of another size than the window's needs no change in them. The frame block's
  `target` size feeds the shader's texel reads of the backdrop and scatter buffers and is the scene target's size;
  its `viewport` is the size a point's pixel size is placed against and stays the window's.
- Reading depth: a sampled `DEPTH_TEXTURE` binding with `textureLoad` reads a depth texel. `Device.depth_texel_reads`
  is False on wgpu's OpenGL backend, which cannot.
- Colour attachments: a pipeline takes `extra_color_formats` (the pick and OIT passes use them). The default limit on
  bytes per sample across the attachments is 32, and the G-buffer of the GL passes is 40 bytes with its colour (RGBA16F
  8, RG16F 4, RGBA8 4, RGBA16F 8, RGBA16F 8, RGBA8 4, RG16F 4) before the object id.

Per option:

| Option | Built in the pass as it is | Needs | Estimate |
|---|---|---|---|
| `temporalAA='taa'` | Yes | A scene target and depth of the internal size; the jitter on the frame block's clip matrix; `taa_resolve.wgsl`; two history textures; an HDR composite where bloom is off | 3 days; built |
| `temporalAA='taau'` with `renderScale` | Yes, with the same changes | As above at `renderScale` of the window; node layers read `NodeFrame.size`, so their pixel measures are in scene pixels; a frame with pointer events is drawn without the option; a sampler bias, which WebGPU lacks, as `textureSampleBias` on the material maps | included; built |
| `ambientOcclusion='gtao'` | Yes (below) | The G-buffer: normal, surface and the two light terms written by a second pass of the opaque lit draws (28 bytes a sample); `gtao.wgsl` at half size; the bilateral upsample and apply; the frame's depth sampled | estimated 5 to 7 days; built |
| `screenSpaceReflections` | Yes (below) | The G-buffer above; a Hi-Z pyramid (a pass a level, WGSL has no `textureGather` on depth mips); the trace, resolve and apply; the previous frame's colour and depth kept | estimated 8 to 10 days after the G-buffer; built |

Result (branch `webgpu-lighting`, 2026-11-27, llvmpipe through wgpu's Vulkan backend, 64 by 64 and 96 by 96):

- `taa` and `taau` run on WebGPU with `shaders/taa_resolve.wgsl`, `passes/webgputemporal.py` and a jitter on the clip matrix
  of the main frame. The resolve's settings are computed by the GL resolve's own helpers (`camera_motion_pixels`,
  `colour_box_sigmas`, `kernel_sigma`).
- On a device the resolve of a slanted edge at 64 by 64 has a mean error of 0.0017 against the 8 by 8 supersampled
  reference after 16 frames of `taa`, against 0.0042 for one sample a pixel; `taau` at 0.5 after 32 frames is 0.0021 against
  0.0090 for a bilinear upscale of one 32 by 32 frame (`tests/unit/backends/webgpu/test_webgpu_resolve.py`).
- On a context at 96 by 96 the bounds of `test_taau_quality.py` hold for the slanted edge (error below 1.1 levels, 0.6
  of one sample a pixel, 0.3 of a bilinear upscale, over 30 dB), the checker floor's bias test (1.5 times) and the moving
  camera. The checker floor's comparison with one sample a pixel reads 7.74 against 6.62 levels on WebGPU (7.17 against 7.92 on
  GL), and its bound is 1.25 times: a two-texel checker at the horizon is a moire pattern whose error depends on the
  sampling of the texture unit (`tests/unit/backends/webgpu/test_webgpu_temporal_frame.py`).
- An option a WebGPU context does not apply (`ambientOcclusion`, `screenSpaceReflections`, `dynamicResolution` with
  `taau`, `taa` on a device with no depth texel reads, in a window of several views or with a pointer event) draws as off and
  logs once (`tests/unit/backends/webgpu/test_webgpu_lighting_options.py`).
- Built on the branch `webgpu-gbuffer`: the G-buffer pass, `gtao.wgsl`, `ao_apply.wgsl`, the Hi-Z pyramid, `ssr_*.wgsl` and the
  previous-frame buffers (results below).

Result (branch `webgpu-gbuffer`, 2026-11-27, llvmpipe through wgpu's Vulkan backend, 96 by 96, measured against the GL passes on llvmpipe):

- The G-buffer pass (`passes/webgpugbuffer.py`, the entries `fragment_gbuffer` and `fragment_instanced_gbuffer`) draws `planned.gbuffer_draws`, the
  opaque lit `mesh` draws, with depth `equal` and read-only after the colour passes. `@invariant` on the position of `VertexOutput` keeps
  the depths equal; without it wgpu warns that an `Equal` pipeline can see different depths. `GBUFFER_ONLY` skips the lights.
  The sphere of `test_gbuffer.py` reads normal, roughness 0.3, metallic 0.8, class 1 and nonzero ambient light on a device
  (`tests/unit/backends/webgpu/test_webgpu_gbuffer.py`, 16 cases: instanced and skinned draws, a planar reflector as class 5, document materials).
- Ambient occlusion (`passes/webgpuambientocclusion.py`, `gtao.wgsl`, `ao_apply.wgsl`): both shaders count pixels from the bottom, as the GL
  passes do, so a texel is the pixel the GL pass computes. On the floor and wall of `test_ambient_occlusion.py` the half-size result is within 0.0005
  of the GL pass's and the corrected colour identical. On the room of `test_ambient_occlusion_frame.py` the crease darkens by 43.7 levels
  (GL 44.0) and 97 per cent of the frame is unchanged (GL 97 per cent). The tests keep the GL cases' thresholds.
- Reflections (`passes/webgpureflections.py`, `hiz.wgsl`, `ssr_trace.wgsl`, `ssr_resolve.wgsl`, `ssr_apply.wgsl`; the half-size filter, the pyramid from half the depth's size and the
  check against the previous frame's pyramid of the GL pass): on the mirror floor of `test_screen_space_reflections.py` the specular light left is
  identical to the GL pass's, and the pyramid's levels and the rays' start are equal to the texel. The match of a ray's stripe to the analytic one is
  0.68 against the GL pass's 0.74 (the test's bound for WebGPU is 0.6, for GL 0.7). Both read the pyramid at a different level of the traversal: the
  GL pass on llvmpipe reads 0.0 from `nearestAt` for a level above 0 inside its loop and the correct minimum outside it, which the WebGPU
  pass reads correctly. In the room of `test_screen_space_reflections_frame.py` the lower half's redness (red minus blue) goes from 3.0 to 14.2 after 5
  frames, on both backends. The pyramid is held to a NumPy reduction at 96 by 96, 37 by 21 and 64 by 17.
- Bounce light (`passes/webgpugi.py`, `ssgi_trace.wgsl`, `ssgi_resolve.wgsl`, `ssgi_apply.wgsl`, the diffuse colour attachment 0 of the
  G-buffer): in the room of `test_screen_space_gi_frame.py` the floor's redness (red minus blue) goes from 2.00 to 3.08 after 6 frames (GL 3.09).
  The G-buffer is now 32 bytes a sample.
- `dynamicResolution` (`WebGPUTemporal.start_timing` and `stop_timing`): a timestamp at the start of the colour passes and one after the resolve,
  with the scale the frame was drawn at as the tag, read a frame or two late and given to `DynamicResolution`. With a cost model of 4 ms and
  25 ms a square of the scale the scale settles at the same 94 by 56 of a 160 by 96 window as on GL. An adapter without timestamp queries leaves
  the scale at `renderScale` and the pass logs it once.
- `passes/webgpuframehistory.py` is the frame before that the reflections and the bounce light share; `passes/webgpuscreenpass.py` is the
  full-screen draw the passes share.
- `optionsupport.WEBGPU_UNSUPPORTED` is empty: every option runs where the device can, and the pass logs the ones a device cannot.

Result (branch `webgpu-layers`, 2026-11-27, the Radeon 8060S through wgpu's Vulkan backend, 96 by 96):

- Terrain and the vegetation meshes and clumps write the G-buffer on WebGPU (`terrain_fragment_gbuffer`, `mesh_fragment_gbuffer`,
  `clump_fragment_gbuffer`; `shaders/_layer_gbuffer_inc.wgsl` is the twin of `_layer_gbuffer_inc.glsl`). A `NodeDraw` with `gbuffer` is drawn
  again in the G-buffer pass through a `NodeTarget` with `gbuffer` set; the vertex outputs are `@invariant` so the equal depth test holds.
  Cards write none, as on GL. The ground patches of a streamed world's tiles write it (they do on GL too).
- On the meadow of `oglc-cover` (`Meadow(background=False)`, four frames, `ambientOcclusion='gtao'` at radius 1.0) the mean darkening of the frame is
  6.22 levels on WebGPU and 6.54 on GL (5 per cent), over the ground with its cover; 0.45 against 0.46 for the ground alone; 4.65 against 5.08 for the
  cover alone (9 per cent). The test bound is 25 per cent (`tests/unit/passes/test_layer_gbuffer.py`, 13 cases).

Result (branch `webgpu-layers`, 2026-11-27, the Radeon 8060S through wgpu's Vulkan backend, 96 by 96): per-shape motion (phase 3b) on WebGPU.

- `passes/webgpumotion.py`: `ShapeHistory` finds the draws whose world transform changed since the last resolved frame (a token on the shape's path),
  and the motion pass draws only those, alone, into an RGBA16F texture against the colour passes' depth (equal, read-only). `fragment_motion` of
  `pbr_lit.wgsl` places the vertex's own position by this frame's and the frame before's matrices (`motion_table`, a storage buffer binding 1 of the
  frame group); `taa_resolve.wgsl` reads the texture at the nearest depth of the 3 by 3 neighbourhood and, where its alpha is 1, finds the history by it.
- It runs in every resolved frame, with or without the G-buffer options (GL writes the motion only with them). A frame in which nothing moved draws no pass.
- The ball of `test_motion_frame.py` moved 0.4 m: motion at its centre 0.0406, the projected shift 0.0408 (GL: within 10 per cent by the test's bound).
  Moved half a metre a frame for 12 frames and resolved, its mean difference from the unresolved frame is 0.44 levels with the motion and 0.77 without
  (GL 0.46 and 0.70). `tests/unit/backends/webgpu/test_webgpu_motion_frame.py` (10 cases) and `test_webgpu_motion.py` (8, no device).
- A skinned figure and an instanced group are covered below (branch `webgpu-motion-more`).

Result (branch `webgpu-motion-more`, 2026-11-27, the Radeon 8060S through wgpu's Vulkan backend, 96 by 96): skinned figures and instanced groups.

- `ShapeHistory.step` takes a pose stamp for each row beside the world transform (a skinned mesh's `skin_version`; the frame number for a pose a compute pass
  writes) and answers, for every row, whether it moved and the transform it had; a skinned figure whose pose changes on a still node has moved.
- `MotionBuffers` keeps `previous_palette`, a copy of the `SkinPalette` buffer (`Frame.copy_buffer`, on the device) made after the resolve of each resolved
  frame, and `instance_before`. `pbr_lit.wgsl` gains the vertex entries `vertex_motion`, `_mapped`, `_skinned`, `_instanced`, `_instanced_mapped` and
  `_skinned_instanced`, which write the clip position of the vertex in the frame before (`VertexOutput.previous`, location 11: the rest position posed by
  `previous_palette` and placed by the model-view of the frame before), and the fragment entry `fragment_instanced_motion`.
- An instanced draw is drawn whole, from the colour pass's records, in a frame where any shape it stands for moved: crowds (`Movers` from `CrowdGroup`
  or `crowd_batch`), shapes collapsed by `collapse` (their members are no longer drawn one at a time in the pass) and a shape of placements. Each
  instance's previous model-view is `placement @ world_before @ camera_before`, so a placement that moves within its node is not followed (on GL it is).
- Where the palette's ranges were given out or back, or its buffer made again, since the last copy, `MotionBuffers.prepare` copies the present palette
  first and the figures show the motion of their transform alone for that frame.
- Eight spheres in one instanced group moving 0.12 m a frame, 14 frames, `taa`, 96 by 96: a mean error of 2.84 grey levels against the 2x
  reference, from 6.09 with the camera's motion alone; the same spheres drawn singly give 2.84 (GL: 2.75 and 6.04; the test's bound is 1.5 times).
  The skinned bar of `test_motion_frame.py` bends with motion over the bent part and 1e-4 or less at the held foot; in a crowd of six bars one
  re-posed has motion in its columns alone; a crowd a compute pass poses has the motion of the processor-posed crowd to 0.002
  (`tests/unit/backends/webgpu/test_webgpu_motion_frame.py`, 21 cases; `test_webgpu_motion.py`, 16, no device).
- Not built: a placement that moves within its node on WebGPU (done on GL); a pose that moves while its palette range moves in the same frame (the frame has the node's
  motion only).

Result (branch `webgpu-wire-motion`, 2026-11-27, the Radeon 8060S through wgpu's Vulkan backend, 96 by 96): lines and points.

- `plan_motion` takes the draws of the `wireframe` and `point` shadings (`_Draw.wire`) as it takes any single draw. The vertex entries
  `vertex_motion_wire_lines`, `_points`, `_skinned_lines` and `_skinned_points` draw the mesh as one instance, whose index is the draw's row in
  `motion_table`, and take the triangle from the vertex index (6 vertices a triangle for lines, 3 for points). The colour entries use the instance
  index for the triangle, so the motion pass cannot share them. `previous_skin` is `skin_of` over `previous_palette`.
- The skinned entries bind 3 motion buffers beside 5 storage buffers of the wire group: 8 vertex-stage storage buffers, the 8 the
  WebGPU specification requires of every device. No part is blocked by a limit.
- A ball in `wireframe` moved 0.5 m a frame for 12 frames, `taa`, 96 by 96: a mean difference from the unresolved frame of 0.33 grey levels with the
  motion, 0.85 with the camera's alone. A skinned bar as lines or points: motion over the bent part, 1e-4 or less at the held foot
  (`tests/unit/backends/webgpu/test_webgpu_motion_frame.py`, 31 cases).

Differences from the GL passes:

- The G-buffer has no motion attachment: a seventh attachment (RG16F, 4 bytes) takes it from 32 bytes a sample, the limit a device guarantees, to 36, and
  the device has no 4-byte float format to pack the image-based terms into. The shapes' own motion (phase 3b) is a pass of its own (below).
- The G-buffer is a second walk of the opaque lit draws. Its fragments read the material and the environment and skip the lights, so the
  cost is the vertex work, the material reads and the environment lookups of every opaque lit pixel; it was not timed against the lit pass.
- A surface hidden by glass, or one a draw with a renderer of its own covers, fails the depth test and has class 0. On GL the attachments
  of a covered PBR pixel keep what the PBR draw wrote.
- A frame with pointer events keeps both options (`temporalAA` does not).
- A document's Phong material writes class 0 on both backends.
- Open: a timing of the G-buffer pass at 1080p and 4K on a GPU adapter.

Parity per option:

| Option | GL | GLES | WebGPU |
|---|---|---|---|
| `taa` | yes | where the context renders to RGBA16F | where the device reads depth texels |
| `taau`, `renderScale` | yes | as `taa` | as `taa` |
| Texture mip bias | every mipmapped texture | none (no LOD bias on ES) | the material maps of the lit surface |
| `dynamicResolution` | with timer queries | with timer queries | with timestamp queries |
| `ambientOcclusion` | yes | with 8 draw buffers and 8 colour attachments | where the device reads depth texels and renders to RG16F, RGBA8, RGBA16F |
| `screenSpaceReflections` | yes | with 8 draw buffers and 8 colour attachments | as `ambientOcclusion`, and where it renders to R32F |
| `screenSpaceGI` | yes | with 8 draw buffers and 8 colour attachments | as `ambientOcclusion` |
| Own motion of shapes | yes | yes | yes, in a pass of its own |

### WebGPU G-buffer, occlusion and reflections: design (branch `webgpu-gbuffer`, 2026-11-27)

The three ways to write the G-buffer, weighed against the code of `webgpupass.py` and `pbr_lit.wgsl`:

| Way | Cost | Result |
|---|---|---|
| Multiple render targets in the lit pass | Every pipeline a lit pass draws (terrain, vegetation, particles, splats, volumes, text, lines, layer nodes, the sky) declares the five extra target formats, since a pipeline's targets must match its pass and `pipelines.description` refuses a colour write mask. The lit colour (RGBA16F, 8 bytes) with the G-buffer's 28 is 36 bytes a sample, over the 32 a device guarantees. | Not taken. |
| The device's raised `maxColorAttachmentBytesPerSample` | Adapter-dependent; the lit pass still needs every pipeline changed. | Not taken. |
| A second pass of the opaque lit draws into the G targets | One more walk of `planned.draws`, recorded in the same way as the first (the pick pass already draws the same blocks through other entry points and runs `shade` for its alpha-mask `discard`). Nothing else changes. | Taken. |

The G pass writes no colour, no object id (the pick pass has its own) and no motion (a WebGPU frame has none of its own), so its
attachments are normal RG16F (4 bytes), surface RGBA8 (4), image-based diffuse RGBA16F (8), image-based specular RGBA16F (8) and
specular weight RGBA8 (4): 28 bytes a sample, inside the guaranteed 32 with no raised limit.

- `pbr_lit.wgsl` keeps what `shade` works out (normal, roughness, metallic, class, albedo luminance, the two image-based terms and the
  weight) in private variables and gains the entries `fragment_gbuffer` and `fragment_instanced_gbuffer`, which return them. The
  override `GBUFFER_ONLY` skips the loop over the lights, so the pass costs the texture reads and the environment terms and no shadow taps.
- The pass draws `planned.gbuffer_draws` (the opaque `mesh` draws, instanced groups and crowds included) with a depth test of `equal`
  against the depth the colour passes left, which it holds read-only. A surface the colour passes hid, or one glass overdrew, fails
  the test and keeps class 0. The vertex entry is the lit pass's, so its depth is the same.
- `ambientOcclusion` and `screenSpaceReflections` turn the frame into the HDR path (a linear RGBA16F scene target, as `bloom` and `temporalAA` do) and the
  correction is applied after the G pass and before the temporal resolve or the bloom composite.
- `webgpuambientocclusion.py` and `shaders/gtao.wgsl`, `ao_apply.wgsl`: the two GL draws, with the arithmetic of `gtao.frag` and
  `ao_apply.frag` and the rows counted from the top.

## Why this belongs in the engine

The 4K frame is GPU-bound in the demos. [FRAME-TIME-HEADROOM.md](FRAME-TIME-HEADROOM.md) records
the hill-runner GPU at 7 to 11 ms a frame at 3840 x 2160, and the towns work recorded 23 ms (arcade)
and 35 ms (river) at 4K on 2026-11-08. A game built on the engine has more on screen than a demo.
Rendering at a lower internal resolution and resolving to the display's resolution is the largest
lever left, and it needs motion vectors and a history buffer. The same buffers carry occlusion and
reflections.

Visible gaps today, each a defect for an author building on the engine:

- Sky image-based lighting reaches every surface evenly. Nothing darkens a corner or the base of a
  wall. [MIRROR-HALL-SHADOWS.md](MIRROR-HALL-SHADOWS.md) records shadows hidden behind unshadowed sky
  ambient.
- Glossy surfaces reflect a blurred probe. Planar mirrors work only on flat surfaces.
- Anti-aliasing is MSAA chosen when the window is created (`multisampleSamples`). It does not touch
  shader aliasing (specular, alpha-tested foliage), and its cost at 4K with an HDR target is high.
  The bloom target has no multisample handling that this survey found.
- A character walking through a town is lit by the scene environment. Only a zone's capture volume
  has local light.

## Starting point (read from the tree 2026-11-27)

| Part | What exists |
|---|---|
| Prepass | [depthprepass.py](../OpenGLContext/passes/depthprepass.py): position-only depth, written a polygon offset behind the surface. Alpha-tested, blended, skinned, waving, impostor and own-program draws are left out. |
| HDR target | [bloom.py](../OpenGLContext/passes/bloom.py): a linear RGBA16F scene target, a bright-pass and blur chain, and a composite that tone-maps. Started by `FlatPass._begin_bloom` in [flateffects.py](../OpenGLContext/passes/flateffects.py). |
| Colour attachments | The device takes several (`extra_colors` in [render/device.py](../OpenGLContext/render/device.py)). `pbr.frag` writes an object id to location 1 for picking ([selectionbuffers.py](../OpenGLContext/passes/selectionbuffers.py)). |
| Motion | No previous-frame matrix, model matrix, skin palette or wave state exists anywhere in the passes or shaders. |
| Occlusion | `pbr.frag` applies the authored occlusion texture to lit colour. Nothing is computed from the scene. |
| Indirect light | IBL (`full` and `analytic`), zone captures with bounces ([zoneprobes.py](../OpenGLContext/passes/zoneprobes.py)) baked by [zonebake.py](../OpenGLContext/passes/zonebake.py) into `EXT_lights_image_based` data, planar mirrors in an atlas ([reflectionplanner.py](../OpenGLContext/passes/reflectionplanner.py)), water reflection. |
| Projection | Programs read `mode.projection` (`_flat.get_projection`, `shapedraw.set_projection`) or `views[view].refToClip` ([_multiview_inc.glsl](../OpenGLContext/shaders/_multiview_inc.glsl)); terrain and vegetation programs take `uProjection`. `pbr.vert` and `shadow_depth.vert` declare `invariant gl_Position`. |
| Compute | Available at GL 4.3 through the `compute` capability; `veg_cull.comp`, `skeleton_palette.comp` and `pose_blend.comp` use it. |
| Backends | Desktop GL, GLES and WebGPU behind `render/` and `backends/`, with two hand-written shader sources (GLSL and WGSL). |

Facts to confirm in phase 0 because the survey did not establish them: whether the bloom target
multisamples; whether zone captures are parallax-corrected and blend where zones overlap; the
combined cost of a fragment-stage prepass against the position-only one.

## Scope

In:

1. Frame targets with a thin G-buffer written by a prepass.
2. Motion vectors: camera, rigid, skinned, waving and instanced.
3. TAA and temporal upscaling (TAAU), with texture mip bias.
4. Ambient occlusion with bent normals, specular occlusion and a joint bilateral upsample.
5. Screen-space reflections: Hi-Z trace, half resolution, ray reuse, coverage, previous-frame
   colour, denoise.
6. The indirect cascade in `pbr.frag`: indirect diffuse and indirect specular each take sources in
   order, with coverage.
7. A light-probe grid (L2 spherical harmonics, visibility, tetrahedral option) for moving objects,
   and the zone-probe additions the article lists: normalisation, small probes.
8. Baked lightmaps with a directional term.
9. Octahedral normal encoding, used by 1.

Follow-on: SSGI (phase 11).

Not in this plan, each recorded elsewhere or unplanned: auto-exposure; the physical sky
([PROJECT-PLAN.md](PROJECT-PLAN.md), OMI_environment_sky); a standard glTF reflection-probe record
(none exists; the grid and zone records here use engine extensions, see "Content I/O").

## Design

### Principles

- Forward renderer with a prepass. There is no deferred lit pass. The G-buffer exists so
  screen-space effects can read the surface before the lit pass shades it.
- Everything is off by default, as bloom is. A frame with every new option off draws as it does
  today, bit for bit, so the visual baselines hold. Defaults change only after a real A/B on real
  scenes (settled captures, the GPU benchmark protocol).
- Each pass has a GL-free planner holding its decisions (jitter sequence, history validity,
  which draws enter the prepass, probe update order) and a thin GL shell, as zone captures and
  reflections do now. Nothing in a planner needs a window to test.
- Options are `ContextDefinition` fields with an environment variable as default, read through
  `renderoptions`, shown on the settings page.
- Authored state is a node with fields (`LightProbeGrid`, `Lightmap`), readable and writable in
  X3D, with a glTF extension for glTF scenes.

### Frame order

1. Shadow maps, planar mirror views, water reflection and zone captures. Their own targets,
   unjittered, with no G-buffer and no screen-space effects.
2. G-buffer prepass at internal resolution, with jittered projection.
3. Hi-Z build from the prepass depth.
4. Ambient occlusion at half resolution, then the joint bilateral upsample to internal resolution.
5. SSR trace, reuse and denoise at half resolution, reading the previous frame's resolved colour.
6. Lit pass into the internal-resolution HDR target. It reads occlusion, bent normal and the SSR
   pair.
7. Transparent draws (weighted blended OIT) composited into the HDR target.
8. TAAU resolve to output resolution. Its result is the history for the next frame and the colour
   SSR and SSGI trace.
9. Bloom at output resolution, tone mapping, then the overlay UI, text and HUD at output resolution.

With TAA off the order collapses to today's: no step 2 through 5 and 8, and the lit pass writes
the target bloom or the window supplies.

### Frame targets

A `FrameTargets` object (new, `passes/frametargets.py`) owns the per-context textures, sized from
the output size and `renderScale`, and replaces the HDR target `BloomPass` keeps for itself.
`BloomPass` takes its input from `FrameTargets`. Resize, view-layout changes and loss of the
context rebuild what it holds. [multiview](../docs/multiview.rst) views each get a history
rectangle in it, so one view's history never reads from another's tile.

| Texture | Format | Resolution | Holds |
|---|---|---|---|
| lit colour | RGBA16F | internal | linear HDR from the lit pass |
| depth | D32F | internal | sampled by every consumer |
| normal | RG16F (RG16_SNORM where the capability exists) | internal | octahedral view-space shading normal |
| motion | RG16F | internal | current minus previous position in output UV, unjittered |
| surface | RGBA8 | internal | roughness, metalness, surface class, spare |
| Hi-Z | R32F, full mip chain | internal | nearest depth of each 2 x 2 below |
| occlusion | RGBA8 | half, then internal | visibility, bent normal in the other three |
| reflection | RGBA16F | half | radiance premultiplied by coverage, coverage in alpha |
| history colour (two) | RGBA16F | output | the resolve and the one before it |
| history depth | R32F | internal | previous frame's depth, for disocclusion and SSR hit validation |

Estimated memory from these formats, 3840 x 2160 output: about 210 MB at `renderScale` 0.5 and
about 430 MB at 1.0. Phase 0 measures the real figures.

Surface class values: 0 no data (sky, points, lines, splats, particles), 1 static opaque, 2 skinned,
3 foliage, 4 terrain, 5 planar reflector. TAA's history rule, SSR's skip rule and the occlusion
pass's treatment of absent pixels read it.

### The prepass becomes the G-buffer pass

When any consumer is on, the depth prepass runs with a fragment stage that writes normal, motion
and surface into three colour attachments, with the colour attachment of the lit pass not bound.
The lit pass then tests against that depth as the prepass does today (`invariant gl_Position` in
both vertex stages keeps the depths equal).

A fragment stage lets the prepass take alpha-tested and masked materials by `discard`, which the
position-only prepass cannot. The draws the position-only prepass leaves out are handled in
phase 2 one by one:

| Draw | G-buffer treatment |
|---|---|
| Opaque PBR mesh | G variant of `pbr.vert` and a minimal fragment: normal map, roughness and metalness textures sampled. |
| Alpha-tested | Same variant with the alpha test. |
| Skinned, waving | G variant carrying the skin palette and wave code, plus the previous frame's (see "Motion"). |
| Terrain (`terrain_splat`) | G variant. Its splat weights decide roughness. |
| Vegetation (clumps, cards, impostors, near meshes) | G variants of `veg_*`; GPU-culled instances draw from the same indirect commands. Dithered fades use the frame-varying pattern (see TAA). |
| Octahedral impostor | Writes its sampled normal and the instance's motion. |
| Blended, OIT, transmissive | No G-buffer. They read depth and cannot write it. |
| Splats, particles, points, lines, text | No G-buffer, surface class 0. |

Picking. The MRT object id written by `pbr.frag` moves out of the lit pass. While TAA is on, a pick
uses the existing region render path with the unjittered projection, because an id buffer drawn
with a half-pixel jitter picks the neighbouring object at silhouettes.

Debug views: `oglc-view --gbuffer normal|motion|roughness|class|depth|occlusion|reflection`.

### Normal encoding

Octahedral, after Cigolle et al. Two components in RG16F by default, RG16_SNORM where the
capability exists (its error in the article's table is 0.0013 degrees mean against 0.011 for RG16F;
RGB8 is 0.17 and bands curved reflections). Nearest filtering only, since filtering across the
octahedron's folds gives wrong directions. `shaders/_octahedral_inc.glsl` and `octahedral.wgsl`
hold encode and decode; a NumPy twin in `OpenGLContext/passes/normalcoding.py` is the test reference.

### Motion

A `MotionPlan` (GL-free) holds the previous frame's view and unjittered projection, and a
per-shape previous model matrix keyed by the shape record, dropped when the shape leaves.

- Phase 3a, camera only: motion from depth and the two matrices. Correct for static worlds (the
  forest, towns).
- Phase 3b, objects: the previous model matrix goes in each draw record
  ([drawrecords.py](../OpenGLContext/passes/drawrecords.py)), doubling that matrix's upload.
  Skinned meshes keep the previous palette: the palette buffer written by
  `skeleton_palette.comp` becomes a two-frame ring. Waves read the previous frame's time uniform.
  Instanced vegetation has static instance transforms, so its motion is the camera's.
  Backgrounds and the sky carry rotation-only motion.
- A draw whose previous matrix is unknown (first frame, just spawned, teleported by
  `Transform.discontinuity`) writes zero object motion and class 0 in the history rule's mask so
  its history is rejected, not smeared.

### Jitter

`ProjectionJitter` (GL-free): a Halton(2,3) sequence of 8 phases at `renderScale` 1.0 and 16 or 32
when upscaling (FSR 2 scales the phase count with the ratio squared), the offset in clip space as a
translation of the projection's third column. It is applied to the projection a view draws with and
nowhere else:

- Jittered: `mode.projection` for the G prepass and lit pass, and `views[view].refToClip`.
- Unjittered: culling frusta, shadow fitting, picking, oblique mirror projections
  ([reflection.py](../OpenGLContext/passes/reflection.py) `oblique_projection`), zone captures, and
  the matrices motion uses.

The three sites that hand a projection to a program, listed above, take it from one accessor in
phase 1, so the jitter is applied once.

### TAA and TAAU

One resolve shader (`shaders/taau.frag`, `taau.wgsl`) in the form of Karis's temporal supersampling
and FSR 2's upsampling:

- Each output pixel gathers the internal-resolution samples around it, weighted by distance from
  the jittered sample centres (a Lanczos-like kernel at upscale; one tap at 1.0).
- The motion vector is taken from the nearest-depth pixel in the 3 x 3 neighbourhood.
- The history sample uses Catmull-Rom filtering (5 taps), since bilinear history blurs each frame the
  camera moves.
- The history colour is clamped to the neighbourhood's mean and standard deviation in YCoCg
  (variance clipping). The box is 2 sigma at rest and tightens toward 0.5 sigma with speed. The
  article measured a 1 sigma box at rest clipping converged detail: +2.15 dB static, +1.3 dB for
  still camera with moving objects, within 0.06 dB in fast motion for the wider box.
- `historyLength` caps the accumulation (default 16) and is lowered by disocclusion (depth or
  normal mismatch against history depth) and by a surface class that changes between frames.
- An optional sharpening step after the resolve.
- Reset triggers, all in the GL-free `TemporalPlan`: viewpoint cut, FOV change, resize, a `renderScale` change,
  a scene or world load, a view-layout change, a quality change that alters the image, and any
  frame in which a pass failed.

Texture mip bias: with upscaling, material textures sample at `log2(renderScale)` (a negative
number), which restores the detail the lower resolution would lose. Applied as a sampler bias; the
value is a field (`textureLodBias`) so a game can sharpen it one level further, as the DLSS and Arm
guidance suggest.

Vegetation dither: [vegetation fades](../docs/vegetation.rst) dither a clump out across a distance
window with a fixed pattern. Under TAA the pattern is blue noise offset by the frame index, so the
resolve integrates the fade into a smooth one.

On-demand drawing and settled captures. TAA converges over several frames, and the engine draws
only when something changes. When the camera stops, the context requests `historyLength` further
frames and then stops asking. Settled captures
([CAPTURE-CLOCK-FOR-SETTLE-CAPTURES.md](CAPTURE-CLOCK-FOR-SETTLE-CAPTURES.md)) wait for the same
count, and a converged TAAU capture of a still scene is the reference-quality frame. Video
recording draws continuously and needs nothing added.

Transparency. Blended surfaces and OIT are composited into the HDR target before the resolve. The trail
one frame after a pane leaves a textured wall is 0.01 levels of red (`tests/unit/passes/test_taa_blended.py`), which is
below what compositing after the resolve at internal resolution would buy back, so it stays.

### Ambient occlusion

GTAO (Jimenez et al. 2016) with bent normals, in one pass at half internal resolution:

- One slice direction per pixel per frame from interleaved gradient noise rotated by the frame
  index, 8 steps a side by default, and the cosine-weighted horizon integral.
- Outputs visibility and the bent normal (the average unoccluded direction).
- Multi-bounce approximation of Jimenez et al. (brightens occlusion on light albedo), with the
  albedo from the surface class's material colour in the lit pass.
- The result is upsampled to internal resolution by a joint bilateral filter guided by full
  resolution depth and normal (Kopf et al. 2007), which prevents the dark outlines a bilinear
  upsample gives at depth edges.
- Temporal accumulation is the TAAU resolve's, not the pass's.

Specular occlusion (GTSO): the intersection of the specular cone (from roughness and the
reflection vector) with the visibility cone around the bent normal gives a scalar that scales the
indirect specular. Metal in a fold stops reflecting the open sky.

Routing, in `pbr.frag`:

- Indirect diffuse (sky IBL, zone probe, probe grid, lightmap) is multiplied by
  `min(AO, material occlusion map)`.
- Indirect specular from probes and the environment is multiplied by GTSO.
- Direct light is not occluded.
- Occlusion darkens a source's colour and leaves its coverage unchanged, so the next source in the
  cascade does not leak light into the corner.
- Where SSGI is on (phase 11), its coverage already accounts for occlusion and diffuse sources skip
  AO there.

### Screen-space reflections

A pass at half internal resolution, one ray a pixel:

- Ray direction: GGX visible-normal sampling (Heitz 2018) from the G-buffer's normal and
  roughness.
- Trace: Hi-Z hierarchical traversal (Uludag, GPU Pro 5), with a thickness parameter and an
  iteration cap. The mip chain is built by a compute pass where the `compute` capability exists and
  by one fragment pass a level where it does not (GLES 3.0).
- Colour: the previous frame's resolved HDR, taken at the hit's position moved back by the motion
  vector at the hit. A hit that fails a depth comparison against history depth has coverage 0. A
  mirror facing a mirror gains a bounce a frame.
- Feedback guards: input is the linear HDR after the TAAU resolve and before bloom and tone mapping;
  radiance is luminance-clamped before it is stored, so fireflies do not compound through the loop.
- Reuse: each pixel also shades the neighbours' rays that land near its own hit, weighted by the
  BRDF (Stachowiak and Uludag, 2015).
- Denoise: spatial filter radius by roughness, then temporal accumulation. Radiance and coverage are
  filtered as a pair and statistics are computed only from covered samples, so misses are never
  averaged with hits (the flicker the article traced to hit and miss averaging at reflection edges).
  The history length follows roughness, and a mirror or a rough surface skips the denoiser.
- Output: radiance multiplied by coverage, coverage 1 for a hit and 0 for a miss, fading over the
  last 8 per cent of the screen border.
- Skipped for roughness above `ssrMaxRoughness` (default 0.6), for surface class 5, and for class 0.

The denoiser filters incoming light. The material applies its BRDF afterwards in the lit pass with
the existing split-sum terms, so no albedo demodulation is needed.

### The indirect cascade

`pbr.frag`'s indirect terms become ordered sources, each giving a colour and a coverage:

Indirect specular: planar reflection (where the surface is a reflector, coverage from the atlas
lookup), then SSR, then zone or grid probe, then the environment.

```
result = planar
remaining = 1 - planar.coverage
result += remaining * ssr.radiance            (radiance already carries coverage)
remaining *= 1 - ssr.coverage
result += remaining * gtso * probe
```

Indirect diffuse: SSGI (phase 11), then lightmap on static geometry or probe grid on the rest, then
the zone probe, then the environment, each scaled by what is left and by AO.

SSR and the environment no longer double-count, since the environment is added only for the
uncovered remainder.

### Light-probe grid

A `LightProbeGrid` node (fields: `center`, `size`, `resolution` as SFVec3f, SFVec3f, SFVec3f;
`irradiance`, `visibility` as references to baked data; `bias`, `intensity`). It lights moving
and dynamic objects that no lightmap covers.

- Data: per probe, L2 spherical harmonics, 9 coefficients of RGB (27 half floats), stored in 3D
  textures, plus optionally a visibility record per probe (octahedral mean distance and mean
  squared distance, as DDGI), 8 x 8 texels.
- Bake: the capture machinery of [zoneprobes.py](../OpenGLContext/passes/zoneprobes.py) renders a
  cube at 64 x 64 a face per probe; the cube projects to SH with exact integration (the article's
  fix took its error from 2.4 to 0.08 per cent). Multi-bounce by re-capturing lit by the previous
  grid, as zone captures bounce now. The baker lives in `openglcontext-editor` and calls the
  engine's capture; `bake_probe_grid(context, grid)` mirrors `bake_zone_lights`.
- Batching: eight probes a pass through an array of cameras where the multiview machinery allows
  it.
- Sampling: eight-probe trilinear by default, with DDGI's visibility weights (Chebyshev test on the
  stored distance moments) so a probe behind a wall contributes nothing. Tetrahedral interpolation,
  four probes, as an option: the article measured 10 per cent added render time against 30 for the
  trilinear eight on Sponza, at the cost of creases on smooth surfaces and more cases where
  visibility rejects all four.
- Runtime update: a `ProbeSchedule` (GL-free, like `CaptureSchedule`) re-captures a budgeted number
  of probes a frame, nearest to the camera and the dynamic lights first.
- Precedence: a zone's own capture where the fragment is inside a zone that captures; otherwise
  the grid; otherwise the environment. The grid is under the zone (decision D5); phase 0 records how
  zones overlap today, which settles the edge between them.

Zone-probe additions from the article:

- Probe normalisation: the probe's reflection is scaled by the ratio of the pixel's diffuse light
  (from the grid or lightmap) to the probe's own diffuse light, after the Black Ops II method. A
  dark corner stops reflecting a bright room.
- Small probes: 128 x 128 faces for room captures, where SSR gives the sharp part. The IBL
  convolution's minimum size is lowered to allow it; a quarter of the memory of 256 x 256.

### Lightmaps

Baked indirect and static light for geometry that never moves, in the second UV set (glTF
`TEXCOORD_1`, generated by the baker where absent).

- Storage: ambient colour plus one dominant direction and its intensity, in two textures
  (the approach of The Last of Us and Call of Duty), so a normal map still responds to baked
  light. L1 spherical harmonics (Frostbite) is the recorded alternative if the dominant direction
  fails on the test scenes.
- Bake: GPU hemicube rendering from texel positions batched on a coarse sample grid and
  interpolated, with multi-bounce by iteration. A spike in phase 9 compares this against a path
  tracer on the CPU for time and quality on one town tile.
- Runtime: a `Lightmap` node on a material (`texture`, `directionTexture`, `uvSet`, `intensity`), and the cascade above.
- Packing and UV generation are the baker's work. The engine holds them (`passes/lightmapbake.py`),
  since a game bakes its own levels; `openglcontext-editor`'s tile baker calls them.

### Content I/O

Every engine component is readable and writable in X3D ([PROJECT-PLAN.md](PROJECT-PLAN.md)
policy). `LightProbeGrid` and `Lightmap` are X3D nodes in the engine's extension namespace with
`.x3d` and `.wrl` samples under `docs/samples/nodes/`. glTF scenes carry them through an engine
extension recorded in [GLTF-ENGINE-HOOKS.md](GLTF-ENGINE-HOOKS.md) alongside the `mirror` hook.
The 3D Tiles baker writes grids and lightmaps per tile through the same records.

### Configuration

| Field | Environment | Values |
|---|---|---|
| `temporalAA` | `OPENGLCONTEXT_TAA` | `off` (default), `taa`, `taau` |
| `renderScale` | `OPENGLCONTEXT_RENDER_SCALE` | 0.5 to 1.0, per axis; 0.667 Quality, 0.588 Balanced, 0.5 Performance |
| `textureLodBias` | `OPENGLCONTEXT_TEXTURE_LOD_BIAS` | added to `log2(renderScale)`; default 0 |
| `ambientOcclusion` | `OPENGLCONTEXT_AO` | `off` (default), `gtao` |
| `screenSpaceReflections` | `OPENGLCONTEXT_SSR` | `off` (default), `on` |
| `ssrMaxRoughness` | `OPENGLCONTEXT_SSR_MAX_ROUGHNESS` | 0 to 1, default 0.6 |
| `probeGrid` | `OPENGLCONTEXT_PROBE_GRID` | `on` (default where a grid is authored), `off` |

Dynamic resolution (a `renderScale` that follows the GPU timer in
[gputimer.py](../OpenGLContext/passes/gputimer.py)) is `renderScale='auto'`, built in phase 4b.

### Backends

GL is first. Each pass has a GLSL and a WGSL source under the two-source rule. WebGPU follows in
phase 10 with the same GL-free planners: every option runs on WebGPU, the shapes' own motion included ("WebGPU parity"). The G-buffer
as built has eight attachments, so GLES runs the screen-space passes where the context reports 8 draw buffers and 8 colour attachments (ES
guarantees 4); bloom, the resolve and the screen-space passes need `float_render_target` (RGBA16F). A
backend without a needed feature does not enable the option, and the log says so once
([BACKEND-PARITY.md](BACKEND-PARITY.md)); the settings page dims an option the backend cannot run (`optionsupport`).

## Phases

| Phase | Work | Exit |
|---|---|---|
| 0 | Spikes and baselines. A fragment-stage G prepass against the depth prepass on hill-runner and a towns tile (GPU ms, 1080p and 4K). A jittered, upscaled scene with the existing HDR target. Memory at 4K. Confirm the three starting facts. | Numbers recorded in this plan; the prepass cost checked against D1. |
| 1 | `FrameTargets`; the projection accessor and `ProjectionJitter`; previous-frame matrices; bloom moved onto `FrameTargets`; options plumbed, all off. | Suite and baselines unchanged with every option off. Unit tests for jitter and targets. |
| 2 | G-buffer prepass: variants for each draw class in the table; octahedral pair; surface classes; picking via the region path; `oglc-view --gbuffer`. | Every opaque and masked draw class in the hill-runner, a towns tile and the PBR sample set writes a G-buffer pixel; the audit counts draws without a variant and reports zero. |
| 3 | Motion: camera (3a), then rigid, skinned, waving (3b). | A moving camera over the sample scenes gives reprojection error under 0.25 pixel on static geometry; a spinning shape and a skinned figure under 0.5 pixel. |
| 4 | TAA at scale 1.0, then TAAU; mip bias; dither; reset rules; on-demand and settle integration; transparency decision; 4b dynamic resolution. | Static scene converges within 2 dB PSNR of a 4 x 4 supersampled reference at `renderScale` 0.67; fast camera shows no ghost trail over 5 pixels; GPU time at 4K Performance at least 40 per cent under native on the lit pass (target, set after phase 0). |
| 5 | GTAO, bent normal, GTSO, bilateral upsample; `pbr.frag` routing. | Analytic corner and plane cases within tolerance; no depth-edge halos on the test pair of overlapping boxes; AO at 4K under 1 ms at half resolution (target). |
| 6 | SSR: Hi-Z, trace, reuse, denoise, coverage, previous-frame colour; the cascade. | On a flat floor SSR matches the planar mirror render within a stated error; a mirror pair gains a bounce a frame without brightening unboundedly; 4K under 1.5 ms (target). |
| 7 | `LightProbeGrid`: node, bake, SH, visibility, runtime update, X3D and glTF I/O, probe normalisation, small probes. Independent of phases 2 to 6 after phase 1. | A character crossing a street lit by the grid matches a per-position reference capture; a probe behind a wall contributes nothing. |
| 8 | Content: editor bake commands and tile output for grids. | A baked town tile ships grid data through a content pack. |
| 9 | Lightmaps: spike, then baker, node and the cascade. | A baked room matches a reference render within a stated error and responds to a normal map. |
| 10 | WebGPU and GLES parity for what the capability model allows. | The parity sweep lists each option per backend with its result. |
| 11 | SSGI follow-on (below). | Decision recorded. |

Documentation, tests and demos are part of each phase, not a phase of their own. The default of
each option changes only through a recorded A/B.

Rough size: phases 0 to 4 are the longest (8 to 11 weeks), phases 5 and 6 about 3 to 4 weeks each,
phases 7 and 8 about 5 weeks and can overlap 2 to 6, phase 9 4 to 6 weeks, phase 10 3 to 4 weeks.
Estimates are for planning and are revised at the end of phase 0.

## SSGI follow-on (phase 11)

Not committed. It starts when phases 4, 5 and 6 are in and measured at 4K, because it uses all
three.

- Method: the visibility-bitmask horizon search (Therrien 2023, the basis of SSRT3), 24 depth
  samples a pixel, giving GI and occlusion from one search. The article reports it much less noisy
  than a single random ray because each sample covers an arc of directions.
- Previous-frame colour: the search reads a half-resolution buffer the resolved frame is
  reprojected into once, by velocity. The article measured no frame-rate cost for this, against
  14 to 22 per cent for reprojecting every sample by camera motion and 32 to 44 per cent by
  per-pixel velocity (Apple M3).
- Output: GI colour and coverage (1 minus occlusion) as a pair into the cascade. When on, it
  supplies occlusion and the bent normal in place of GTAO, which runs only when SSGI is off, and
  diffuse probe and lightmap sources are scaled by 1 minus coverage with AO skipped.
- Gate: a go or no-go from the 4K cost against the visible gain on the lighting-lab scenes, and
  from whether the TAAU denoise leaves residual noise on moving cameras.
- Configuration: `screenSpaceGI` (`OPENGLCONTEXT_SSGI`), off by default.

## Testing

Red then green for each piece; the GL-free planners carry most of it.

- Planners and arithmetic in NumPy, in `tests/unit`: Halton and jitter matrices; octahedral round
  trip against a rendered readback; motion reprojection against known camera moves; the
  `TemporalPlan` reset rules; `ProbeSchedule` order; SH projection of known radiance functions and
  its reconstruction error; Hi-Z build and traversal against a linear march on random depth fields;
  the cascade's composition identities (coverage 1 hides everything below, coverage 0 adds nothing).
- Rendered cases with the existing settled-capture harness and reference images:
  - a corner and a plane for GTAO against the analytic visibility;
  - a polished floor against the planar mirror, since the engine has the ground truth for a
    flat reflector;
  - a TAAU still against a supersampled render, with a PSNR threshold;
  - a moving camera over a checker and a text card for ghosting and blur measures;
  - the probe grid against per-position captures.
- Offscreen EGL on llvmpipe for correctness; GPU timings only under the benchmark protocol
  (lock held, GPU quiet, per-pass timestamps from `gputimer`, no windows).
- Script tests for each demo script changed.
- A crash anywhere in these paths stops the work.

## Demo

`oglc-lighting-lab` (new, installed command) shows each option live and switchable with the
settings page: a hall with polished marble and brushed metal, a wet cobbled street, foliage,
a moving character, glass, and a corner and a base-of-wall set for occlusion. Materials follow the
[PBR texture library](PBR-TEXTURE-LIBRARY.md), not flat grey. The hill-runner and towns demos gain
`--render-scale` and `--taa`.

## Documentation

Changed in the same pieces of work as the code:

- New `docs/lighting-pipeline.rst`: the frame order, each option with units and defaults, limits,
  and the demo; linked from `docs/index.rst`, `docs/documentation.rst` and `docs/structure.rst`.
- `docs/renderpasses.rst` (prepass, frame targets), `docs/pbr.rst` (the cascade, occlusion),
  `docs/reflections.rst` (SSR beside planar mirrors), `docs/environment.rst` (every new variable),
  `docs/vegetation.rst` (frame-varying dither), `docs/capturing.rst` (convergence frames),
  `docs/multiview.rst` (per-view history), `docs/rendering-apis.rst` and `docs/backends.rst`
  (capability notes), `docs/testing.rst`.
- Node pages and X3D samples for `LightProbeGrid` and `Lightmap`; `docs/x3d.rst`.
- `plans/PROJECT-PLAN.md` row and this plan's status as phases land; `plans/GLTF-ENGINE-HOOKS.md`
  for the glTF extension.

## Risks

- Every opaque program must write the G-buffer. A draw class left without a variant shows as a
  hole in occlusion and reflections. Phase 2's audit exists to find them, and the surface class 0
  rule makes an absent draw invisible to the effects, not wrong.
- Velocity for skinned, waving and instanced draws is where ghosting defects collect, and the
  previous-matrix upload adds CPU cost per draw against the headroom work in
  [FRAME-TIME-HEADROOM.md](FRAME-TIME-HEADROOM.md). Phase 3 measures main-thread CPU, not only GPU.
- A fragment-stage prepass costs more than a position-only one. Phase 0 measures it. The fallback
  is camera-only motion and normals taken from the lit pass one frame late for the draws that
  cost most.
- Jitter must agree between the prepass, the lit pass, vegetation, terrain and every multiview
  view, or edges tear. One accessor and a test that renders the same triangle through each program
  guard it.
- TAA convergence conflicts with draw-on-demand. The convergence frames and the reset rules are
  tested together.
- Transparent surfaces ghost under motion until the transparency decision is made in phase 4.
- Screen-space effects cannot see off-screen geometry or behind surfaces. SSR falls through to
  probes, and AO is limited to what is on screen. The cascade makes both cases degrade to the old
  appearance.
- Visual baselines. New options are off by default and their own baselines are added alongside
  the existing ones. Preflight checks the visual baselines on the main checkout only, so a
  worktree run of the script tests renders the main checkout's code.

## D1 revised during implementation (2026-11-27)

D1 chose a fragment-stage prepass. Implementing it meant running the opaque walk twice, once with a G
variant of every lit program key and once lit. `shaderRenderOpaque` is the CPU-optimised walk (shape
records, instance groups, material pool, temporal visibility queries), and a second pass over it doubles
the per-shape Python that FRAME-TIME-HEADROOM.md removes. The plan's own fallback applies instead: the
lit pass writes the G-buffer as it shades (`pbr.frag` with `PBR_GBUFFER`, attachments 2 to 5 of the scene
target), and what a screen-space pass needs before the lit light is applied is decomposed. The lit pass
also writes the image-based diffuse and specular light it reflects (attachments 4 and 5, before occlusion),
so ambient occlusion and reflections run after the lit pass on the same frame's G-buffer and correct the
colour by the difference: `colour - (1 - occlusion) * diffuse - (1 - specular occlusion) * specular`. The
sum the lit pass makes is linear in those terms, so the correction is exact for the plain PBR path; terms
the lit pass adds outside them (clearcoat, sheen, transmission) are not occluded. Only an opaque draw with
the PBR program writes the G-buffer; the attachments are masked for every other draw and cleared to
surface class 0, so terrain, vegetation and other own-program draws are absent from it until their
programs write it. The frame order below is therefore: shadows and captures, lit pass (with the G-buffer),
Hi-Z build, ambient occlusion correction, reflection correction, transparent draws, resolve.

## Decisions (made 2026-11-27)

- D1. The G-buffer is written by a fragment-stage prepass for every consumer. Occlusion and
  reflections then read the frame they are applied to, with no frame of lag. If phase 0 measures
  the prepass cost as unaffordable, the fallback in "Risks" applies and D1 is reopened.
- D2. Picking uses the existing region render path with the unjittered projection while TAA is on.
  The id attachment leaves the lit pass.
- D3. Lightmaps stay in this plan, as phase 9.
- D4. Normals are RG16_SNORM where the capability exists and RG16F otherwise.
- D5. Where the probe grid and a zone capture overlap, the zone capture wins and the grid fills the
  rest.

## References

- B. Karis, "High Quality Temporal Supersampling", SIGGRAPH 2014.
- AMD, FidelityFX Super Resolution 2 technical documentation (MIT licence).
- L. Yang et al.; M. Salvi, "An Excursion in Temporal Supersampling", GDC 2016 (variance clipping).
- J. Jimenez, X. Wu, A. Pesce, A. Jarabo, "Practical Real-Time Strategies for Accurate Indirect
  Occlusion", SIGGRAPH 2016 (GTAO, bent normals, specular occlusion, multi-bounce).
- Z. Cigolle et al., "A Survey of Efficient Representations for Independent Unit Vectors", JCGT 2014.
- J. Kopf et al., "Joint Bilateral Upsampling", SIGGRAPH 2007.
- T. Stachowiak and Y. Uludag, "Stochastic Screen-Space Reflections", SIGGRAPH 2015.
- Y. Uludag, "Hi-Z Screen-Space Cone-Traced Reflections", GPU Pro 5, 2014.
- E. Heitz, "Sampling the GGX Distribution of Visible Normals", JCGT 2018.
- Z. Majercik et al., "Dynamic Diffuse Global Illumination with Ray-Traced Irradiance Fields",
  JCGT 2019.
- R. Ramamoorthi and P. Hanrahan, "An Efficient Representation for Irradiance Environment Maps",
  SIGGRAPH 2001.
- O. Therrien et al., "Screen Space Indirect Lighting with Visibility Bitmask", 2023 (SSGI).
- B. Houston, "Building the AAA Lighting Pipeline in Three.js", ben3d.ca, 2026-11-09.

All are published papers and documentation. No copyleft source is read for this plan.
