# glTF Sample-Model Conformance — reach 100% reference parity

**Status: DONE** — **the feature/triage catalogue is resolved** (iridescence, second
UV, negative-scale normals, per-channel texture-transform, transmission/clearcoat
textures, env-cubemap IBL for specular>1/EnvironmentTest, and bloom/HDR all landed —
see the sections below) **and the acceptance layer is now in place**:

- **Full-catalogue regression test:** [tests/test_gltf_conformance.py](../../tests/test_gltf_conformance.py)
  gates **every** Khronos glTF-Sample-Assets model. The roster
  ([gltf_demos.py](../OpenGLContext/loaders/gltf_demos.py)) holds **150 scenes**
  (all 148 catalogue models, the local Parthenon build and the XR Publisher example
  scene → 159 rendered views) so no known sample is untested. It reuses the existing machinery — `oglc-gltf-regression`'s
  `render_view`/`compare`/`is_regression` and the shared `ComparisonResult` pixel gate —
  rather than a new framework: a fast no-GL test asserts every view is baselined-or-waived,
  and a `slow`+`visual` test renders each view and fails on any divergence from its blessed
  baseline (skips cleanly with no display / offline).
- **Blessed baselines** for all 157 non-waived views live in the sibling
  `reference-images/gltf_baseline` repo (`oglc-gltf-regression --bless`).
- **Two waived demos** (feature not yet implemented, `WAIVERS`): **ScatteringSkull**
  (full volumetric subsurface / `KHR_materials_volume` scatter) and **USDShaderBallForGltf**
  (nested-shell transmission). These render but not to full parity, so they are `xfail`ed
  rather than gated.
**Relates to:** [GLTF-COMPLETE-SUPPORT.md](GLTF-COMPLETE-SUPPORT.md) (feature
implementation — animation ✔, skinning ✔, morph ✔, material extensions ✔ — now
Resolved) and [PBR-MATERIALS.md](PBR-MATERIALS.md) (§3.1 IBL). This plan is the
**QA/acceptance track**: drive every Khronos sample model to visual parity with
its reference render before glTF support ships.

## Goal

We intend to release glTF support as a **full, compliant, fully baked**
implementation. That bar means: **every** model in `KhronosGroup/glTF-Sample-Models`
2.0 renders to reference parity (within a perceptual tolerance), with a **repeatable,
automated** check that gates the release. Failing on the core demos is not
acceptable for a "compliant" claim.

Today a spread of models still diverge from their reference; this plan catalogues
them, roots each cause, and tracks them to green.

## Methodology — an automated conformance harness

Build `tests/gltf_conformance.py` (a driver, not only a pytest) that, per model:

1. **Fetch** the model (`load_sample`) and its **reference screenshot** (the
   catalogue already carries `screenshot_url`; the demo overlays it live).
2. **Capture deterministically** in the reference orientation:
   - turntable **off** and a **fixed orientation** (see Tooling below),
   - animated models pinned with `--anim-time` to a representative pose (or the
     reference's implied `t`),
   - fixed lights/IBL/size, shadows off, fps overlay off.
3. **Diff** the capture against the reference with a **perceptual** metric
   (per-channel tolerance + fraction-of-changed-pixels, as the existing visual
   regression uses) — references differ by renderer/AA/gamma, so this is a
   tolerance gate, not byte equality. Alpha/background normalised first.
4. **Report** an HTML grid (ours | reference | diff) with a pass/fail verdict and
   the failure category, mirroring `tests/report.html`.

Gate: the release checklist requires the harness green (or an explicit, documented
waiver per model — e.g. a reference that bakes a specific HDR environment we
substitute procedurally).

### Tooling landed to enable this (2026-07-11)

- **Deterministic capture orientation.** `oglc-gltf-demo --capture` now **freezes
  the turntable** (`demo_config`), so a capture is a fixed pose, not a random spin
  frame. A runtime **`t`** key toggles the turntable and, when stopping, snaps back
  to the **default orientation** (`_default_model_rotation`), so you can line a
  frame up with the reference by eye. `--anim-time` pins animated models.
- **Per-model profile table** (`bin/gltf_demo.py`: `ModelProfile` / `MODEL_PROFILES`
  / `profile_for` / `resolve_view` / `resolve_physics`). Each model sets its facing
  `yaw`, whether to `turntable`, and whether to run `physics` (and start `fly`ing).
  The turntable now **spins from the profile yaw** (not a hard 0), so a face-on aim
  is kept while rotating. Wired into the demo at load (`_build_scenegraph` applies
  view; `_setup_physics` + `_apply_physics_profile` apply physics, rebuilding the
  collision world per scene). New flag **`--no-rotate`** freezes rotation for any
  model; `--yaw` / `--turntable` / `--physics` still override per run. Seeded:
  **Sponza** → walk (physics, no turntable), **VirtualCity** → fly inside; objects
  keep the default (yaw 0, turntable) — verified correct for DamagedHelmet (visor
  faces the camera at 0) and Duck. Tests: `tests/test_gltf_demo_cli.py`.
- **Still open — fill in per-model yaw from the harness.** yaw 0 is correct for many
  objects (Duck, DamagedHelmet), so **do not** guess non-zero yaws (a wrong value
  turns a front-facing model backwards). The harness's reference diff is what should
  drive adding `yaw=` entries; the table + `--no-rotate` + `--yaw` make it easy to
  dial each in. "Start in the courtyard / inside the city" currently relies on the
  character spawn sampling clear floor — an explicit spawn position per profile is a
  future refinement.

## QA pass 2 (2026-07-11, session 2)

**Environment reflection — FIXED (SpecularTest, ToyCar, NegativeScaleTest metals,
MetalRoughSpheres).** These read black/flat because metals + dielectric specular +
sheen reflect the *environment*, and the browser reflected a near-black one. The
demo now loads the **bundled env cubemap** into the IBL probe and **pins full IBL**
at a browsing intensity (`gltf_demo.apply_environment`; the earlier hang was the
CubeBackground *skybox*, not the IBL env — the env-for-reflection path is verified
safe on heavy models). Metals now reflect the garden env (verified: MetalRoughSpheres
shows the sky/foliage/ground reflection, SpecularTest reads grey with Fresnel rims).
Tests: `test_gltf_demo_cli.py::TestEnvironmentReflection`.

**Triaged, not yet fixed (QA pass 2):**
- **NormalTangentTest / NormalTangentMirrorTest** — the gold-section columns look
  inverted to QA. Investigated: the mesh ships **no TANGENT** (computed via
  `_estimate_tangents`), but the computed **handedness is verifiably correct** — `w`
  flips to −1 for a mirrored-U UV island and the shader reconstructs +Y bitangent
  (unit-checked). Not instancing-related (identical with instancing off). The gold
  section is **metallic**, so with env reflection now on it reads dark-centre /
  bright-rim (correct reflective behaviour), which may be what looked "inverted"
  pre-env. Needs a side-by-side with the actual model to confirm whether a real
  normal-map-convention bug remains vs. correct metallic reflection.
- **TextureTransformTest** — the U/UV *offset* cells look wrong to QA, but a
  controlled render shows a +0.5 U offset shifts the texture correctly (green→red).
  Likely a wrap-mode (CLAMP vs REPEAT) or combined-transform detail on the arrow
  cells; needs a per-cell comparison.
- **Sponza collision** — slanted barriers cross the courtyard (curtains/banners
  become collision walls under full-trimesh collision). Needs a walkable-surface
  heuristic or the `min_hull_size`/decimation pass (see PHYSICS-COLLISION §Large-scene).
- **RecursiveSkeletons** — background reads as a bright centre + dark ring (framing /
  background), minor.

## Progress (2026-07-11)

**Fixed + tested (Red/Green):**
- **Second UV set `TEXCOORD_1`** — loader reads it; each material carries a
  per-channel `texCoordMask` (packed into the unused std140 pad word 29, so the UBO
  didn't grow); `pbr.vert`/`pbr.frag` sample each texture from its own UV set via
  `uvFor(bit)`. Clears **MultiUVTest** and the mortar-on-rook of **Beautiful Game**;
  the UV-set half of **TextureTransformMultiTest**. Tests: `test_gltf_second_uv.py`,
  `test_gltf_second_uv_render.py`. (Real MultiUVTest now loads `texCoordMask=16` —
  emissive on UV1.)
- **NegativeScaleTest** — root cause was the **instanced draw path**: one
  `glFrontFace` per batch can't serve mixed +/− determinant instances, so mirrored
  ones lit inside-out. Fixed by folding the modelview winding sign into the instance
  bucket key (`build_instance_groups`), so each batch is uniform and
  `_drawInstanceGroup`'s existing per-group winding is correct. The ±1.0 columns now
  match. Tests: `test_instance_winding.py`, `test_gltf_negative_scale_render.py`.
- **KHR_materials_iridescence** — full Khronos thin-film model ported into
  `pbr.frag` (replaces F0 by the interference Fresnel); loader parses factor/ior/
  thickness(+textures); the material block grew a trailing `vec4` (44→48 words /
  192 B, `MAX_INSTANCE_MATERIALS` 90→85). **IridescenceMetallicSpheres** renders the
  rainbow sphere grid, closely matching the reference. Tests:
  `test_gltf_iridescence.py`, `test_gltf_iridescence_render.py`, `test_material_ubo.py`.

**Texture-unit budget — RESOLVED via sampler-budget gating.** The core maps +
shadows + transmission backdrop + IBL fill the 16-unit GL 3.3 minimum; **extension
textures now live at units 16+ and are gated on `GL_MAX_TEXTURE_IMAGE_UNITS`**
(`pbrpass.ext_texture_channels` / `ext_textures_supported`, `#define PBR_EXT_TEXTURES`
injected at compile). On a capable GPU (this RTX 3060 Ti reports **32**) they compile
in and bind; on a 16-unit min-spec GPU or **llvmpipe** they compile out, so the
program still fits 16 units. Shipped gated: **transmission map** (`transmissionTexture`
.r) and **iridescence thickness map** (.g → min..max) — the latter gives
IridescenceSuzanne its proper per-texel gradient (now matches the reference).
Clearcoat textures follow the same pattern (units 18-20). Tests:
`test_pbr_texture_budget.py`. **Still open:** material UBO at 192 B (≤85 instanced
materials) — per-texture UV transforms need a compact offset/rotation/scale packing;
`EmissiveStrengthTest` bloom needs an HDR target (not a unit).

## Failure catalogue (from QA, 2026-07-11)

Root cause verified against `loaders/gltf.py` and `shaders/pbr.frag` where noted.

| # | Model(s) | Symptom | Category | Root cause / fix |
|---|----------|---------|----------|------------------|
| 1 | IridescenceLamp, IridescenceMetallicSpheres, IridescenceSuzanne | No thin-film iridescence | **Extension unimplemented** | `KHR_materials_iridescence` has **zero** references in loader/material/shader (confirmed). Add: loader parse (iridescence factor/ior/thickness + textures), `PBRMaterial` fields, UBO packing, and the thin-film Fresnel term in `pbr.frag`. |
| 2 | EmissiveStrengthTest | Bars don't read as increasingly bright | **Shading / tone-map** | Wiring *exists* (`emissive = emissiveFactor * emissiveStrength` in `pbr.frag`). Likely the ACES/clamp tone map compresses all high strengths to ~white so they look identical, and/or no **bloom** to convey >1 emission. Verify strength reaches the shader (UBO) and add a bloom/exposure path or an HDR-aware emissive so steps are distinguishable. |
| 3 | MultiUVTest, "Beautiful Game" (rook), TextureTransformMultiTest (bottom 3) | Wrong/duplicate texture; missing checkmarks; a color-map appears where the reference has none (mortar lines on the rook) | **Second UV set missing** | Loader reads only `TEXCOORD_0`; each `textureInfo.texCoord` (0/1) is ignored. Read `TEXCOORD_1`, pass a second UV to the shader, and select per texture by `texCoord`. |
| 4 | TextureTransformTest (U, UV cells) | Those cells don't transform | **Extension partial** | Only a **single** `KHR_texture_transform` (from the base-color texture) is applied to **all** channels. Support a per-texture transform (and per-texture `texCoord`), not one shared matrix. |
| 5 | TransmissionRoughnessTest | Bottom-right stays opaque; reference is translucent | **Extension partial** | Transmission is **factor-only** — the loader never parses `transmissionTexture`/`thicknessTexture` (`shaders/pbr.frag` has the sampler but nothing feeds it). Parse the transmission/thickness/roughness textures and sample them so transmission varies per region. |
| 6 | NegativeScaleTest | Surface mis-lit; normals appear negated | **Shading bug** | Front-face winding follows the modelview determinant (fixed earlier), but per-vertex **normals** are not corrected for a negative-determinant transform. Confirm the normal matrix (inverse-transpose) sign handling and the `gl_FrontFacing` flip interact correctly under mirror/negative scale. |
| 7 | SpecularTest (specularColorFactor > 1.0 cell) | That cell looks wrong | **IBL — FIXABLE (env cubemap)** | `KHR_materials_specular` factor/colour/texture is applied correctly; the gap was our procedural env being dimmer/different than the reference. **Now the IBL probe can load a real environment cubemap** (`OPENGLCONTEXT_ENV_CUBEMAP`, or `--environment`): metals reflect it and it renders as the skybox. Choosing an env close to the reference's closes most of the gap. Tests: `test_ibl_cubemap*.py`. |
| 8 | EnvironmentTest | Expects environment mapping | **IBL — FIXABLE (env cubemap)** | Same mechanism as #7: point `--environment` at a cubemap face set; it becomes both the reflected IBL environment and the skybox (`CubeBackground`, now core-profile). Remaining polish: the env's **vertical orientation** convention (shared with the procedural env) and shipping a default HDR-ish env set. |

Categories in one line:
- **Unimplemented extension:** iridescence (1).
- **Partial extension:** texture-transform per-channel (4), transmission textures (5).
- **Missing core feature:** second UV set `TEXCOORD_1` (3).
- **Shading bugs:** emissive-strength visibility / tone-map (2), negative-scale normals (6).
- **IBL/environment (may waiver):** specular>1 reflection (7), EnvironmentTest (8).
- **Tooling/QA:** deterministic capture ✔, per-model reference orientation (open).

## More fixed (2026-07-11, session 2)

- **TransmissionRoughnessTest** — the rough (high-roughness) glass rendered **opaque
  black**: the screen-space transmission refracts the captured backdrop, and the
  demo's **black background** made the blurred backdrop black. Root cause was
  demo-setup, not a transmission bug. Fixed with a **per-model background profile**
  (`gltf_demo.ModelProfile.background` / `resolve_background`, same table mechanism
  as yaw/physics): transmissive + reflective sub-demos get a **lit ('sky')
  background** so glass has something to refract and metals something to reflect.
  (An image-cube skybox is available via `--environment` in the single-file viewer;
  it is not used for the browser because loading six `ImageTexture` faces per model
  switch is costly. A default env is bundled under `resources/environment/`.)
  Tests: `test_gltf_demo_cli.py::TestResolveBackground`.
- **ClearCoatTest** — clearcoat factor/roughness **textures** now sampled (gated ext
  units 18-19); the partial-coating / roughness-variation cells render.
- **Env reflection orientation** — the reflected environment was Y-inverted (sky on
  the bottom of a metal) on **real models** (MetalRoughSpheres, MetalRoughSpheres
  textureless, EnvironmentTest, IridescenceMetallicSpheres, IridescenceSuzanne).
  Root cause: a `flipY` hack in `pbr.frag` negated the world-space env sample
  direction. It was originally "validated" against `test_ibl_cubemap_render`'s
  `_uv_sphere`, which was wound **inside-out** (CCW-normal inward) — the reversed
  winding rotated that fixture's reflection 180°, so flipY looked right on it while
  inverting every correctly-wound model. Verified at high res with a solid-colour
  synthetic env (UP=red/DN=blue/RT=green): with flipY the top-left mirror sphere
  read blue-on-top (scene upright, "Metal" label readable); removing flipY gives
  red(UP)-top + green(RT)-right = correct mirror-ball optics. Fix: **remove flipY**
  (sample `e2w*N` / `e2w*reflect` directly) and fix the test sphere's winding.
  Tests: `test_ibl_cubemap_render.py::test_mirror_sphere_reflects_env_right_way_up`
  (decisive per-face check) + `::test_env_reflection_is_not_upside_down`.
- **Per-texture KHR_texture_transform** (TextureTransformMultiTest / TextureTransformTest)
  — the transform is per-texture, so a material may transform only its emissive /
  normal / MR / occlusion map. The loader now records, per channel, whether it carries
  a transform (the high bits `<<8` of `texCoordMask`, no UBO growth) and `uvFor`
  applies the shared `uvTransform` only to those channels. Verified: the real
  TextureTransformMultiTest marks 12 materials on their correct channels. Tests:
  `test_gltf_texture_transform.py` (loader + GL render).

**Only EmissiveStrengthTest remains.** It needs an HDR + bloom pipeline (blueprint
below): the emissive strengths (1..16) parse and reach the shader, but tone-mapping
clamps them without the glow the reference shows. This is the one item that reroutes
*every* frame of *every* demo (tone-mapping is inline in both `pbr.frag` and
`vrml97_lighting.frag`), so it must be built + validated against the whole visual
suite behind `OPENGLCONTEXT_BLOOM`, not bolted on quickly.

## Browser backdrop roster derived from the table (2026-08-02)

**LightsPunctualLamp** browsed near-black on a black background: the model has no
lit backdrop of its own, and a scene lit only by its own `KHR_lights_punctual`
bulb goes through the loader's light meter, which read 345 lux at the scene centre
(the 180 cd bulb sits ~0.7 units from it) and stopped the camera down to
**exposure 0.017**. Everything the bulb does not reach went to black, and the
glimpses of the lit shade interior as the turntable turned read as the bulb
flashing through.

The scene table already said this model needs an environment
(`_studiobright('LightsPunctualLamp')`, "its own bulb only lights the shade, so
render against the image-cube, not black") — the capture harness honoured it and
the browser did not. The browser was reading a **hand-maintained** frozenset,
`ENV_BACKGROUND_MODELS`, which had drifted from the table: 12 scenes asked for an
environment and were missing from it (LightsPunctualLamp, StainedGlassLamp,
DamagedHelmet, SimpleMaterial, LightVisibility, ScatteringSkull,
IridescenceDielectricSpheres, CompareEmissiveStrength, NormalTangentTest,
PrimitiveModeNormalsTest, BoomBoxWithAxes, AnimationPointerUVs).

Fixed by **deriving** the roster from `DEMO_SCENES` instead of restating it:
`SceneSpec.background` now defaults to `''` — *no opinion*, leaving each tool its
own default (the sky for a capture via the new `capture_background`, black for the
browser) — so a non-empty value is a deliberate statement that the materials need
that backdrop, which is exactly what `needs_env_background` /
`ENV_BACKGROUND_MODELS` now read. No capture-side value changes, so the blessed
baselines are untouched. Tests:
`test_gltf_demos_metadata.py::TestSharedDerivations`.

## A roster scene published outside the catalogue (2026-08-02)

Until now a `SceneSpec.source` was either a Khronos sample name or a path in this
tree, so an authored scene published on someone else's site could only join the
roster by being copied in — which vendors a third-party asset of unknown licence
into a BSD tree. A `source` may now be an `http(s)` URL, resolved the same way a
Khronos sample is: `resolve_source` reports it as *not local*, and the runner
fetches it through the security-hardened resolver's sha1-keyed cache, so it is
downloaded once and loaded as the untrusted remote resource it is.

First user: **XRPublisherExampleScene** — an authored valley with a village in it
(terrain, corrugated buildings, `OMI_collider` bodies, and a document-level audio
block with two positional emitters). It is framed by its own authored camera
rather than by the auto-fit, because the terrain is ~700 units across and an
on-axis fit of that sphere renders the built area as a speck. It has no upstream
Khronos reference (`upstream=False`), so its baseline is ours alone; three
consecutive renders were pixel-identical before it was blessed.

Its audio block is written under the pre-rename extension name `KHR_audio`,
while the loader reads `KHR_audio_emitter` (see `omi_audio.model.EXTENSION`), so
the emitters are **not** picked up today. Reading the older name is a separate
change to `omi_audio`, not to this roster.

## Bloom / HDR (EmissiveStrengthTest) — IMPLEMENTED (gated)

Done as blueprinted, behind `OPENGLCONTEXT_BLOOM` (default off, so the visual suite
is unchanged — confirmed by the PBR/IBL regressions passing with it off):
- `pbr.frag` gained a `hdrOutput` uniform: when the bloom pass is active the scene
  renders into a linear `RGBA16F` target (>1 emissive survives) and the tone map
  moves to the composite.
- `passes/bloom.py` (`BloomPass`): bright-pass → separable Gaussian (half-res
  ping-pong) → `toneMap(scene + strength*bloom)` back to the framebuffer. Wired into
  `_flat.__call__` (`_begin_bloom`/`_end_bloom`), `set_hdr_output` driven from
  `iblSetup`.
- The demo enables it **per model** (profile `bloom`, `_BLOOM_MODELS`) so only
  emissive-heavy demos get it. Verified in-process: `test_bloom_pass.py` proves the
  glow halo; `test_gltf_bloom_render.py` is the end-to-end capture (skips when no GL).

Follow-ups: extend `hdrOutput` to `vrml97_lighting.frag` for VRML scenes; expose
threshold/strength; consider always-on with an fps-adaptive gate.

## (historical) Bloom / HDR blueprint

The emissive strengths (1,2,4,8,16) parse and reach the shader correctly; the
reference conveys them as a **glow**, which needs HDR + bloom. Tone-mapping is
currently **inline** in both `pbr.frag` (line ~514) and `vrml97_lighting.frag`
(line ~175), rendering straight to the default framebuffer — so bloom is a
cross-cutting change touching all rendering, not just glTF. Plan (isolate behind
`OPENGLCONTEXT_BLOOM`, default off, so the visual-regression suite is untouched
until validated):

1. **HDR scene target.** Render the opaque+transparent passes into an `RGBA16F`
   FBO (reuse the `TransmissionBuffer` FBO patterns in `passes/transmission.py`).
2. **Linear output.** Add a `uniform bool hdrOutput` to `pbr.frag` /
   `vrml97_lighting.frag`: when set, emit **linear HDR** (skip the ACES + sRGB
   encode) so the emissive keeps its >1 values. The single tone-map now lives in
   the composite (one place, not two).
3. **Bright pass + blur.** New `passes/bloom.py` + `shaders/bloom_*`: threshold the
   HDR target, downsample a small mip chain, separable Gaussian blur (ping-pong).
   These live in their own program with their own 16 texture units — no contention
   with the PBR sampler budget.
4. **Composite.** `final = toneMap(hdr + bloomStrength * blurred)` → sRGB → default
   framebuffer.
5. **Tests:** unit test the bright-pass threshold + composite math; a GL render test
   that EmissiveStrengthTest's cubes are **monotonically brighter/glowier** left→
   right (fraction of bloomed pixels increases with strength).

Risk: it reroutes every frame through an FBO + post pass, so gate it and re-run the
whole visual-regression suite before defaulting it on.

## Phasing to 100%

1. **Harness first.** Land `gltf_conformance.py` + per-model orientation table + HTML
   report, so every fix is measured against the reference and regressions are caught.
2. **Second UV set** (3) — one feature clears MultiUVTest, unblocks Beautiful Game
   and TextureTransformMulti, and is a prerequisite for per-channel texture
   transform.
3. **Per-channel `KHR_texture_transform`** (4) + finish TextureTransformMulti.
4. **Transmission textures** (5) — TransmissionRoughnessTest and friends.
5. **NegativeScale normals** (6) — contained shading fix.
6. **Emissive strength visibility** (2) — tone-map/bloom.
7. **`KHR_materials_iridescence`** (1) — new BRDF lobe.
8. **IBL-dependent cells** (7, 8) — fold into PBR §3.1 `full` IBL; document any
   procedural-env waivers explicitly (a "compliant" release states where it
   substitutes an environment the reference baked).

## Definition of done

- Conformance harness green across the 2.0 catalogue (waivers explicitly listed
  with justification and a reference/ours/diff image).
- Each fixed model has a regression assertion (unit where possible; GL capture-diff
  where it needs the renderer).
- `GLTF-COMPLETE-SUPPORT.md` extension rows and this catalogue reconciled to "done".

## The roster on Vulkan (2026-12-07)

`oglc-gltf-regression --api vulkan` and `test_view_matches_baseline_on_vulkan` hold every view
to the baselines desktop GL blessed. Both read `testing/gltfconformance.py` for a view's
tolerance and waiver. The 159 views of the roster come out as 157 within their standing,
2 waived (ScatteringSkull, USDShaderBallForGltf) and none failing, with the Parthenon model
named by `OPENGLCONTEXT_PARTHENON` in a git worktree.

- Of the 149 views that are not the Parthenon's, 22 differ from their baselines by more than 0.5% of
  the frame and 19 of those by less than 2%, from reflections, image-based light and specular.
- `PrimitiveModeNormalsTest` (6.3%) and `GlassBrokenWindow` (3.7%) are held to the figures their
  entries give.
- ScatteringSkull draws the subsurface scatter on Vulkan, tinted by the multiscatter albedo; the
  baseline is GL's translucent bone without it.
- Parthenon interior views (`cam01` to `cam06`) differed by 2.3% to 92% until the capture of a
  zone's probe on WebGPU and Vulkan read the frame's shadow maps (`shade_mirror_views`); the
  capture had drawn the room lit by the sun with no shadow. They now differ by 0.4% to 4.1%:
  `cam05` and `cam06` keep tolerances for the blue of the naos floor's reflection.
- Vulkan is held to `VULKAN_TOLERANCES` and the general tolerance, not to the GL driver
  tolerances: GlassBrokenWindow 4.0%, PrimitiveModeNormalsTest 6.5%, `cam05` 3.5%, `cam06` 4.5%.
- `--first-run` on both regression commands says the baselines are yet to be made; without it a
  run over an empty baseline directory fails.

## The glTF research scenes, and a ray-traced view (2026-12-18)

The 25 scenes of the gltf-research-scenes v1.3.0 release (`openglcontext/gltf-research-scenes`
in `packs.json`) join `DEMO_SCENES` as `Research*`, read from the installed pack by
`KEY#member` (`viewer.source.open_pack`, `installed_member`). Each is compared with the
release's own reference picture, a Cycles render (PBRT's SPPM for the caustic box), in the report.

- `oglc-gltf-regression --rays` is a third view: Vulkan with ray-traced shadows, reflections
  and bounce light and the emissive surfaces as lights, blessed into `vulkan_rays/`.
- Not yet joined, each for an engine defect to fix first: glass-of-water (haze over the
  glass), head and sss-dragon (black skin from `KHR_materials_scatter`), cornell-caustic
  (the volume slab), teapot-full (no tea), transparent-machines (blank). sss-dragon and
  transparent-machines are to join waived, with no committed baselines, for their licences.
- modern-hall's green glass is the asset's own: `thicknessFactor` 8.84 over an
  `attenuationDistance` of 2.
- Glass read the backdrop wrongly in a frame drawn as linear HDR (bloom, any screen-space
  option, every ray option): the texel was decoded from sRGB a second time, which turned the
  crown's ruby black. The backdrop is now read back as light before the exposure in both
  kinds of frame (`untoned()` undoes a display frame's curve and encoding), and an HDR
  frame's backdrop is half floats (`tests/unit/passes/test_transmission_hdr.py`).
- Measured against the references at 32 by 32, the renders are a median 1.5 times as
  bright, with a luminance correlation of 0.40 for raster and 0.59 for the ray view.
  Framing differs where the reference's aspect does; the dragon (5.9 times) and the Cornell
  and Veach boxes (sky past the open box) are the largest differences.
