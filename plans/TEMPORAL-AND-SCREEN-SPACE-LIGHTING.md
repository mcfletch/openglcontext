# Temporal rendering and screen-space lighting

**Status:** 📋 Planned (2026-11-27). The five design decisions were made the same day. Nothing is built.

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

## Progress (branch `temporal-lighting`, 2026-11-27)

Built, with tests, off by default:

- The six options (`temporalAA`, `renderScale`, `textureLodBias`, `ambientOcclusion`,
  `screenSpaceReflections`, `ssrMaxRoughness`), their environment variables and the settings screen
  entries. Only `temporalAA` acts; the rest are read by nothing yet.
- `passes/temporalaa.py`: Halton jitter, `ProjectionJitter` (a clip-space shift, same pixels at every
  depth, perspective and orthographic), `TemporalPlan` (sizes, reset reasons, frames to converge, mip
  bias).
- `passes/normalcoding.py` and `shaders/_octahedral_inc.glsl`: the octahedral pair, with the shader held
  to the NumPy one by a rendered test.
- `passes/taapass.py` with `shaders/taa_resolve.*`: the resolve. Tests render a slanted edge with
  the jittered projection and compare the resolve with the same edge drawn at eight times the size:
  the error falls to under half of the aliased frame's after 16 frames (the mean of eight exact samples
  is the bound, 0.0011 against the resolve's 0.0016 and the aliased 0.0042), and a camera told it stood
  still smears the edge at more than twice the error of one given its matrices.
- `passes/temporaldriver.py`, `BloomPass` (depth as a texture, composite from a given source, optional
  glow) and `FlatEffects`: a window of one view draws jittered and shows the resolve. A context test
  draws a sphere with `temporalAA='taa'`: the converged edge has partial-coverage pixels the plain frame
  lacks, the interior is unchanged, and frame to frame change is under a twelfth of the range.
- `docs/lighting-pipeline.rst`.

Differences from the design above, and what is open:

- There is no `FrameTargets` object yet; `BloomPass` still owns the HDR scene target and the resolve
  owns the history. Previous-frame matrices live in the resolve.
- `taau` draws at the window's size. Drawing at `renderScale` needs every reader of the window's
  viewport inside the world draw (text and UI nodes, level of detail, picking, line widths) to read the
  internal size, which is the work of phase 4 still to do. `textureLodBias` and the mip bias follow it.
- Phase 0's measurements (fragment-stage prepass cost, memory at 4K) are not made.
- Not started: the G-buffer prepass and its draw variants (phase 2), object motion (3b), GTAO (5), SSR
  (6), the probe grid (7, 8), WebGPU and GLES (10), SSGI (11). Lightmaps (9) are built on branch
  `lightmaps`; see "Lightmap track".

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
  irradiance alone (`tests/unit/test_lightmap_bake_room.py`).
- `docs/lightmaps.rst`.

Not done:

- WGSL: the WebGPU pass draws a surface with a directional lightmap without it.
- Direct light by ray tests against every triangle (about 20 million tests a second): a scene of
  100 000 triangles wants a bounding volume hierarchy. A bake of a town tile is the work of
  `openglcontext-editor`, which calls the same functions per tile and writes the images through the
  glTF extension.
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

Transparency. The first implementation composites OIT into the HDR target before the resolve.
Transparent edges ghost slightly under motion. Phase 4 measures this against compositing after the
resolve at internal resolution; the decision is recorded in the plan.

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
phase 10 with the same GL-free planners. GLES gets TAA and the G-buffer; its draw-buffer minimum
(4 in ES 3.0) is enough for the three-attachment prepass, and Hi-Z uses the fragment path. A
backend without a needed feature does not enable the option, and the settings page marks it
unavailable with the capability named ([BACKEND-PARITY.md](BACKEND-PARITY.md)).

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
