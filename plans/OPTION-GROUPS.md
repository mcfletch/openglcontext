# Rendering option groups (R-24, steps 3 and 4)

Status: implemented 2026-12-27 in `9d8c90cf0`. The groups are in `OpenGLContext/rendersettings.py`, and
`tests/unit/backends/test_render_settings_nodes.py` holds them. The call-site counts below are from before the change.

62 option fields move into 9 settings nodes; 5 pairs or triples of switches become 5 choices. The 37 fields that are in
v3.0.0a9 keep their names and stay on `ContextDefinition`, with no forwarding. No name outside v3.0.0a9 gets an alias.

## Rules

- A group is a node class held by an `SFNode` field of `ContextDefinition`, as `audio` and `physics` are, declared in
  `OpenGLContext/rendersettings.py`. Its fields are unstored (`_option`).
- `renderoptions.OPTIONS` is keyed `'group.name'` for a grouped option. `option_*`, `was_set` and `_value` resolve the
  dotted name through `definition.group.name`.
- `SETTINGS_NODES` gains the nine names, so `ContextDefinition(fog={'enabled': True})` works.
- A v3.0.0a9 field keeps its name, default, variable and type. Grouping them would add a forwarding property that
  `getField` and field watchers do not see.
- Environment variables keep their names except those of merged switches, below.
- `ui.session.changed_fields` reports dotted names for a group, so a saved settings file holds the one field moved.
- `ui.generate` shows a section per group; `RENDERING_FIELDS` and `UI_HINTS` use dotted names.
- `ContextDefinition.fromConfig` reads a section `[contextdefinition.<group>]`.
- `passes.qualityladder.SETTINGS` and `webgpuquality.VARIABLES` use dotted names.
- `viewer/sceneviewer.py` (`RENDER_FIELDS`, `_isSet`) takes dotted names.

## Merged switches

| New | Replaces | Variable | Rule |
|---|---|---|---|
| `reflections.method` | `screenSpaceReflections`, `rayTracedReflections` | `OPENGLCONTEXT_REFLECTIONS` replaces `_SSR`, `_RAY_REFLECTIONS` | `rays` traces with ray queries and draws `screen` without |
| `occlusion.method` | `ambientOcclusion`, `rayTracedOcclusion` | `OPENGLCONTEXT_AO` takes `off`, `screen`, `rays`; `_RAY_OCCLUSION` goes | as above |
| `gi.method` | `screenSpaceGI`, `rayTracedGI` | `OPENGLCONTEXT_GI` replaces `_SSGI`, `_RAY_GI` | as above |
| `quality.adapt` | `dynamicResolution`, `qualityLadder` | `OPENGLCONTEXT_QUALITY_ADAPT` replaces both | `resolution`: render scale follows the frame time. `settings`: the ladder at a fixed scale. `ladder`: both |
| `drawing.depthPrepass` | `depthPrepass`, `depthPrepassCutouts`, `depthPrepassAuto` | `OPENGLCONTEXT_DEPTH_PREPASS` takes the values, `1` for `cutouts`, `0` for `off`; `_CUTOUTS`, `_AUTO` go | `default` is off on the GL passes and on in the device pass |
| `shadowing.method` | `rayTracedShadows` | `OPENGLCONTEXT_SHADOW_METHOD` replaces `_RAY_SHADOWS` | `rays` draws maps without ray queries. `shadows` (v3.0.0a9) stays the on/off |

One change of behaviour: `rays` without ray queries draws the screen-space effect. Today `rayTracedReflections=True`
with `screenSpaceReflections=False` draws neither there.

## Fields

| Field | In v3.0.0a9 | New name | A v3.0.0a9 field |
|---|---|---|---|
| `fullscreen` | yes | unchanged | keeps its name |
| `vsync` | yes | unchanged | keeps its name |
| `multisampleSamples` | yes | unchanged | keeps its name |
| `uiScale` | yes | unchanged | keeps its name |
| `pickEnabled` | yes | unchanged | keeps its name |
| `renderer` | yes | unchanged | keeps its name |
| `lighting` | yes | unchanged | keeps its name |
| `headlight` | no | unchanged, stays on the definition | |
| `maximumLights` | yes | unchanged | keeps its name |
| `shadows` | yes | unchanged | keeps its name |
| `shadowsSoft` | yes | unchanged | keeps its name |
| `shadowCascades` | yes | unchanged | keeps its name |
| `shadowDistance` | yes | unchanged | keeps its name |
| `shadowFarInterval` | yes | unchanged | keeps its name |
| `layeredCubeShadows` | no | `shadowing.layeredCubes` | |
| `shadowSourceReads` | no | `shadowing.sourceReads` | |
| `shadowReads` | no | `shadowing.mapReads` | |
| `emissiveLights` | no | `lights.emissive` | |
| `emissiveLightThreshold` | no | `lights.emissiveThreshold` | |
| `emissiveMergeDistance` | no | `lights.mergeDistance` | |
| `sampleLightsFrom` | no | `lights.sampleFrom` | |
| `sampleLightsShare` | no | `lights.sampleShare` | |
| `sampleLightsNearest` | no | `lights.sampleNearest` | |
| `rayTracedShadows` | no | `shadowing.method` 'maps' (False) or 'rays' (True) | |
| `rayTracedMaskLights` | no | `shadowing.maskLights` | |
| `rayTracedFigures` | no | `shadowing.figures` | |
| `rayTracedReflections` | no | `reflections.method` 'off', 'screen', 'rays' | |
| `rayTracedReflectionShare` | no | `reflections.rayShare` | |
| `rayTracedOcclusion` | no | `occlusion.method` 'off', 'screen' (was ambientOcclusion='gtao'), 'rays' | |
| `rayTracedOcclusionShare` | no | `occlusion.rayShare` | |
| `rayTracedWater` | no | `water.traced` | |
| `waterReflectionShare` | no | `water.reflectionShare` | |
| `waterReflectionReach` | no | `water.reflectionReach` | |
| `waterReflectionRipple` | no | `water.reflectionRipple` | |
| `waterReflectionScale` | no | `water.reflectionScale` | |
| `rayTracedGI` | no | `gi.method` 'off', 'screen', 'rays' | |
| `rayTracedGIRange` | no | `gi.range` | |
| `rayTracedGIRays` | no | `gi.rays` | |
| `rayTracedGIIntensity` | no | `gi.intensity` | |
| `rayTracedGICell` | no | `gi.cell` | |
| `rayTracedGIReference` | no | `gi.reference` | |
| `rayTracedGIFar` | no | `gi.far` | |
| `volumetricFog` | no | `fog.enabled` | |
| `volumetricFogRange` | no | `fog.range` | |
| `volumetricFogGrid` | no | `fog.grid` | |
| `volumetricFogDensity` | no | `fog.density` | |
| `volumetricFogHaloLights` | no | `fog.haloLights` | |
| `weather` | no | unchanged, stays on the definition | |
| `planarReflections` | yes | unchanged | keeps its name |
| `reflectionViews` | yes | unchanged | keeps its name |
| `reflectionBounces` | yes | unchanged | keeps its name |
| `reflectionSeparateViews` | yes | unchanged | keeps its name |
| `reflectionAtlas` | yes | unchanged | keeps its name |
| `reflectionMilliseconds` | yes | unchanged | keeps its name |
| `zoneCaptureFaces` | yes | unchanged | keeps its name |
| `screenSpaceReflections` | no | `reflections.method` 'off', 'screen', 'rays' | |
| `ssrMaxRoughness` | no | `reflections.maxRoughness` | |
| `ambientOcclusion` | no | `occlusion.method` 'off', 'screen' (was ambientOcclusion='gtao'), 'rays' | |
| `ambientOcclusionRadius` | no | `occlusion.radius` | |
| `screenSpaceGI` | no | `gi.method` 'off', 'screen', 'rays' | |
| `probeGrid` | no | `gi.probeGrid` | |
| `sceneProbeGrid` | no | `gi.sceneProbeGrid` | |
| `ibl` | yes | unchanged | keeps its name |
| `iblIntensity` | yes | unchanged | keeps its name |
| `iblStudioFill` | yes | unchanged | keeps its name |
| `transmission` | yes | unchanged | keeps its name |
| `bloom` | yes | unchanged | keeps its name |
| `toneMapping` | yes | unchanged | keeps its name |
| `exposure` | yes | unchanged | keeps its name |
| `colorSpace` | yes | unchanged | keeps its name |
| `shading` | yes | unchanged | keeps its name |
| `primitiveQuality` | yes | unchanged | keeps its name |
| `textureQuality` | yes | unchanged | keeps its name |
| `orderIndependentTransparency` | yes | unchanged | keeps its name |
| `shaderFeatures` | yes | unchanged | keeps its name |
| `debugView` | no | `drawing.debugView` | |
| `temporalAA` | no | `quality.temporalAA` | |
| `renderScale` | no | `quality.renderScale` | |
| `dynamicResolution` | no | `quality.adapt` 'off', 'resolution', 'settings', 'ladder' | |
| `textureLodBias` | no | `quality.textureLodBias` | |
| `qualityLadder` | no | `quality.adapt` 'off', 'resolution', 'settings', 'ladder' | |
| `qualityTarget` | no | `quality.target` | |
| `levelDetail` | no | `quality.levelDetail` | |
| `litShadingRate` | no | `quality.shadingRate` | |
| `depthPrepass` | no | `drawing.depthPrepass` 'default', 'off', 'opaque', 'cutouts', 'auto' | |
| `depthPrepassCutouts` | no | `drawing.depthPrepass` 'default', 'off', 'opaque', 'cutouts', 'auto' | |
| `depthPrepassAuto` | no | `drawing.depthPrepass` 'default', 'off', 'opaque', 'cutouts', 'auto' | |
| `opaqueDepthBlit` | no | `drawing.opaqueDepthBlit` | |
| `instancing` | yes | unchanged | keeps its name |
| `shapeRecords` | no | `drawing.shapeRecords` | |
| `materialPool` | no | `drawing.materialPool` | |
| `meshPool` | no | `drawing.meshPool` | |
| `drawRuns` | no | `drawing.drawRuns` | |
| `temporalVisibility` | no | `drawing.temporalVisibility` | |
| `temporalVisibilityFrames` | no | `drawing.temporalVisibilityFrames` | |
| `uploadMilliseconds` | no | `drawing.uploadMilliseconds` | |
| `backgroundUploads` | no | `drawing.backgroundUploads` | |
| `vertexLighting` | no | `drawing.vertexLighting` | |
| `gpuSkinning` | yes | unchanged | keeps its name |
| `tessellationLOD` | yes | unchanged | keeps its name |
| `multiview` | yes | unchanged | keeps its name |

## Call sites

Counted by syntax tree at the branch that adds this file: reads through `renderoptions` and the quality pacer,
attribute reads and writes of a definition, and keyword arguments. Strings (field lists, `UI_HINTS`, `setattr` names,
documentation) are not counted; search for the name as a string too. `renderoptions.py` and `contextdefinition.py` are
left out. Only the fields that move are listed below; line numbers will differ after the other streams merge.

| Field | Engine | Engine tests | Siblings |
|---|---|---|---|
| `rayTracedShadows` | 13 | 92 | openglcontext-raytrace-demo 17 |
| `rayTracedMaskLights` | 1 | 1 | 0 |
| `rayTracedFigures` | 1 | 2 | 0 |
| `layeredCubeShadows` | 1 | 1 | 0 |
| `shadowSourceReads` | 2 | 1 | 0 |
| `shadowReads` | 1 | 8 | 0 |
| `screenSpaceReflections` | 18 | 39 | openglcontext-raytrace-demo 8 |
| `rayTracedReflections` | 9 | 48 | openglcontext-raytrace-demo 20 |
| `rayTracedReflectionShare` | 2 | 5 | 0 |
| `ssrMaxRoughness` | 3 | 8 | 0 |
| `ambientOcclusion` | 20 | 85 | openglcontext-raytrace-demo 13 |
| `rayTracedOcclusion` | 6 | 13 | openglcontext-raytrace-demo 22 |
| `ambientOcclusionRadius` | 10 | 24 | 0 |
| `rayTracedOcclusionShare` | 1 | 6 | 0 |
| `screenSpaceGI` | 16 | 14 | openglcontext-raytrace-demo 6 |
| `rayTracedGI` | 6 | 27 | openglcontext-raytrace-demo 15 |
| `rayTracedGIRange` | 1 | 1 | openglcontext-raytrace-demo 8 |
| `rayTracedGIRays` | 1 | 0 | openglcontext-raytrace-demo 8 |
| `rayTracedGIIntensity` | 4 | 3 | 0 |
| `rayTracedGICell` | 1 | 0 | 0 |
| `rayTracedGIReference` | 1 | 3 | openglcontext-raytrace-demo 12 |
| `rayTracedGIFar` | 2 | 5 | openglcontext-raytrace-demo 3 |
| `probeGrid` | 8 | 5 | openglcontext-editor 2 |
| `sceneProbeGrid` | 2 | 6 | 0 |
| `volumetricFog` | 5 | 8 | openglcontext-raytrace-demo 9 |
| `volumetricFogRange` | 1 | 2 | openglcontext-raytrace-demo 3 |
| `volumetricFogGrid` | 1 | 6 | 0 |
| `volumetricFogDensity` | 5 | 3 | openglcontext-raytrace-demo 18 |
| `volumetricFogHaloLights` | 2 | 2 | 0 |
| `rayTracedWater` | 5 | 8 | openglcontext-raytrace-demo 3 |
| `waterReflectionShare` | 1 | 4 | 0 |
| `waterReflectionReach` | 1 | 3 | 0 |
| `waterReflectionRipple` | 1 | 4 | 0 |
| `waterReflectionScale` | 1 | 5 | 0 |
| `emissiveLights` | 6 | 62 | openglcontext-raytrace-demo 5 |
| `emissiveLightThreshold` | 2 | 6 | openglcontext-raytrace-demo 1 |
| `emissiveMergeDistance` | 1 | 3 | 0 |
| `sampleLightsFrom` | 1 | 40 | openglcontext-raytrace-demo 2 |
| `sampleLightsShare` | 1 | 12 | 0 |
| `sampleLightsNearest` | 1 | 9 | 0 |
| `temporalAA` | 34 | 188 | openglcontext-raytrace-demo 23 |
| `renderScale` | 19 | 56 | openglcontext-raytrace-demo 11 |
| `textureLodBias` | 1 | 9 | 0 |
| `dynamicResolution` | 2 | 19 | 0 |
| `qualityLadder` | 2 | 39 | 0 |
| `qualityTarget` | 4 | 3 | 0 |
| `levelDetail` | 2 | 2 | 0 |
| `litShadingRate` | 1 | 7 | 0 |
| `depthPrepass` | 2 | 11 | 0 |
| `depthPrepassCutouts` | 1 | 1 | 0 |
| `depthPrepassAuto` | 1 | 1 | 0 |
| `opaqueDepthBlit` | 1 | 1 | 0 |
| `meshPool` | 4 | 11 | 0 |
| `materialPool` | 1 | 16 | 0 |
| `drawRuns` | 2 | 10 | 0 |
| `shapeRecords` | 1 | 15 | 0 |
| `temporalVisibility` | 1 | 8 | 0 |
| `temporalVisibilityFrames` | 1 | 1 | 0 |
| `uploadMilliseconds` | 1 | 1 | 0 |
| `backgroundUploads` | 1 | 10 | 0 |
| `vertexLighting` | 1 | 16 | 0 |
| `debugView` | 2 | 5 | 0 |

### openglcontext

- `OpenGLContext/bin/fog_demo.py`: volumetricFog 106, 107, 186; volumetricFogDensity 109, 110, 111, 186; rayTracedShadows 186; renderScale 188; temporalAA 188
- `OpenGLContext/bin/forecourt.py`: emissiveLights 242, 243, 294; rayTracedShadows 245, 246, 296; temporalAA 253, 254, 255, 293; renderScale 293; emissiveLightThreshold 294; rayTracedOcclusion 296; rayTracedReflections 296
- `OpenGLContext/bin/gi_demo.py`: rayTracedGI 69, 70; screenSpaceGI 70; rayTracedReflections 73, 74; emissiveLights 76, 77; rayTracedGIIntensity 82, 83, 84; renderScale 86, 88, 89
- `OpenGLContext/bin/lighting_lab.py`: temporalAA 82, 83, 84, 159; ambientOcclusion 86, 87, 159; screenSpaceReflections 89, 90, 160; ambientOcclusionRadius 92, 93, 94; renderScale 96, 98, 99, 160
- `OpenGLContext/bin/water_demo.py`: rayTracedWater 104, 105, 209; rayTracedReflections 107, 108, 209; rayTracedShadows 110, 111, 209; temporalAA 113, 114, 115, 208; renderScale 208; rayTracedOcclusion 209
- `OpenGLContext/bin/weather_demo.py`: renderScale 363; ambientOcclusion 364; temporalAA 364; rayTracedOcclusion 366; rayTracedReflections 366; rayTracedShadows 366
- `OpenGLContext/context.py`: backgroundUploads 1568
- `OpenGLContext/passes/_flat.py`: uploadMilliseconds 2982
- `OpenGLContext/passes/depthprepass.py`: depthPrepassAuto 210; depthPrepass 253; depthPrepassCutouts 273
- `OpenGLContext/passes/drawingsize.py`: temporalAA 35; renderScale 37
- `OpenGLContext/passes/flateffects.py`: debugView 309, 323; temporalAA 921; ambientOcclusion 922, 954, 1046; screenSpaceReflections 923, 955, 1032, 1123, 1246; screenSpaceGI 924, 956, 1039, 1247; ssrMaxRoughness 1037; ambientOcclusionRadius 1049; levelDetail 1085
- `OpenGLContext/passes/fogvolume.py`: volumetricFogGrid 97; volumetricFogRange 100
- `OpenGLContext/passes/glowlights.py`: emissiveLights 48; emissiveLightThreshold 50
- `OpenGLContext/passes/materialpool.py`: materialPool 37
- `OpenGLContext/passes/pbrpass.py`: drawRuns 2354, 2396; meshPool 2356
- `OpenGLContext/passes/probegridpass.py`: sceneProbeGrid 190; probeGrid 203, 263
- `OpenGLContext/passes/shadowmixin.py`: shadowReads 298; shadowSourceReads 647; layeredCubeShadows 1200
- `OpenGLContext/passes/shapedraw.py`: shapeRecords 70
- `OpenGLContext/passes/temporaldriver.py`: temporalAA 76; renderScale 81; textureLodBias 90; qualityLadder 98; qualityTarget 100, 101; dynamicResolution 107, 109
- `OpenGLContext/passes/temporalpass.py`: temporalVisibility 83; temporalVisibilityFrames 93; meshPool 107
- `OpenGLContext/passes/variantdraw.py`: vertexLighting 54
- `OpenGLContext/passes/volumepass.py`: opaqueDepthBlit 258
- `OpenGLContext/passes/webgpufog.py`: volumetricFog 120; volumetricFogDensity 128; volumetricFogHaloLights 132
- `OpenGLContext/passes/webgpupass.py`: rayTracedShadows 2217; rayTracedFigures 2222; rayTracedReflections 2229, 3809; rayTracedOcclusion 2234, 3813; rayTracedWater 2239, 3125; rayTracedGI 2244, 3811; rayTracedMaskLights 2299; sampleLightsShare 2300; sampleLightsNearest 2302; ssrMaxRoughness 2729, 8257; rayTracedReflectionShare 2731, 8267; ambientOcclusion 3157, 3799; screenSpaceReflections 3157, 3800; screenSpaceGI 3158, 3801; levelDetail 3351; emissiveMergeDistance 3544; volumetricFogHaloLights 3552; sampleLightsFrom 3574; temporalAA 3821, 6113; shadowSourceReads 4389; renderScale 6115; depthPrepass 8114; rayTracedGIRays 8286; rayTracedGIRange 8287; rayTracedGIIntensity 8288; rayTracedGICell 8289; rayTracedGIReference 8290; rayTracedGIFar 8291; ambientOcclusionRadius 8312; rayTracedOcclusionShare 8315
- `OpenGLContext/passes/webgpuprobegrid.py`: probeGrid 89; sceneProbeGrid 92
- `OpenGLContext/passes/webgpuquality.py`: litShadingRate 108; qualityLadder 121; qualityTarget 135, 136
- `OpenGLContext/passes/webgpuwater.py`: waterReflectionRipple 146; waterReflectionShare 148; waterReflectionReach 149; waterReflectionScale 151
- `OpenGLContext/scenegraph/pbrmesh.py`: meshPool 1125, 1316
- `docs/guide/examples/animation_crowd.py`: temporalAA 92
- `docs/guide/examples/geometry_gbuffer.py`: ambientOcclusion 77; rayTracedOcclusion 77; rayTracedShadows 77; renderScale 79; temporalAA 79
- `docs/guide/examples/gi_room.py`: rayTracedShadows 71; rayTracedGI 98, 99; rayTracedGIFar 99
- `docs/guide/examples/lighting_shadow_mask.py`: rayTracedShadows 54, 81
- `docs/guide/examples/media_fog.py`: volumetricFog 70
- `docs/guide/examples/reflections_floor.py`: screenSpaceReflections 77; ambientOcclusion 82
- `docs/guide/examples/temporal_upscale.py`: renderScale 69; temporalAA 69
- `plans/lighting-decisions/compare_live.py`: ambientOcclusion 140, 141, 201; screenSpaceGI 143, 144, 202; screenSpaceReflections 146, 147, 202; temporalAA 149, 150, 151, 201; renderScale 153, 154, 155; probeGrid 157, 158, 202
- `plans/lighting-decisions/parthenon_live.py`: ambientOcclusion 89, 90, 163; ambientOcclusionRadius 90, 92, 93, 94, 163; screenSpaceGI 96, 97, 164; screenSpaceReflections 99, 100, 164; temporalAA 102, 103, 104, 163; probeGrid 164
- `plans/lighting-decisions/sunroom_live.py`: ambientOcclusion 70, 71, 107; screenSpaceGI 73, 74, 107; temporalAA 76, 77, 78, 107; screenSpaceReflections 107; probeGrid 108

### glisteel

None.

### glisteel-editor

None.

### twig-bb

None.

### hill-runner

None.

### openglcontext-forest

None.

### openglcontext-editor

- `tests/test_bake_probegrids.py`: probeGrid 108, 109

### openglcontext-qt

None.

### openglcontext-raytrace-demo

- `scripts/frame_figures.py`: rayTracedShadows 267, 268, 271, 459, 585; rayTracedReflections 275, 276, 277, 459, 464, 465, 466, 471; screenSpaceReflections 275, 276, 277, 460, 464, 465, 466, 471; ambientOcclusion 283, 284, 285, 460, 474, 475, 476, 493, 494, 495; rayTracedOcclusion 283, 284, 285, 459, 474, 475, 476, 493, 494, 495; sampleLightsFrom 300, 302; temporalAA 306, 308, 310, 314, 316, 330, 360, 459, 548, 585; renderScale 308, 310, 316, 330, 360, 459, 548, 585; rayTracedGI 409, 414, 418, 420; screenSpaceGI 409, 411, 414; rayTracedGIRange 430, 433; rayTracedGIRays 430, 433; rayTracedGIReference 430, 433; rayTracedWater 447
- `src/openglcontext_raytrace_demo/assets/sheet.py`: rayTracedShadows 188; rayTracedOcclusion 189; rayTracedReflections 189; temporalAA 189
- `src/openglcontext_raytrace_demo/bridge.py`: rayTracedGI 633, 634; screenSpaceGI 634; rayTracedGIReference 637, 638; rayTracedGIRange 640; rayTracedGIRays 640; rayTracedShadows 648, 649; rayTracedReflections 651, 652; rayTracedOcclusion 654, 655; volumetricFog 657, 658; volumetricFogDensity 660, 661, 662; temporalAA 671, 672, 673
- `src/openglcontext_raytrace_demo/bridge_main.py`: renderScale 57; temporalAA 57; ambientOcclusion 58; rayTracedWater 58; volumetricFog 58; volumetricFogDensity 58; volumetricFogRange 58; emissiveLights 59; rayTracedOcclusion 61; rayTracedReflections 61; rayTracedShadows 61; rayTracedGI 62, 64; rayTracedGIFar 62; rayTracedGIRange 62, 64; rayTracedGIRays 62, 64; rayTracedGIReference 64
- `src/openglcontext_raytrace_demo/garden.py`: rayTracedGI 376, 377; screenSpaceGI 377; rayTracedGIReference 380, 381; rayTracedGIRange 383; rayTracedGIRays 383; rayTracedShadows 397, 398; rayTracedReflections 400, 401; rayTracedOcclusion 403, 404; volumetricFog 406, 407; volumetricFogDensity 409, 410, 411; temporalAA 414, 415, 416
- `src/openglcontext_raytrace_demo/garden_main.py`: renderScale 56; temporalAA 56; ambientOcclusion 57; rayTracedWater 57; volumetricFog 57; volumetricFogDensity 57; volumetricFogRange 57; emissiveLights 58; rayTracedOcclusion 60; rayTracedReflections 60; rayTracedShadows 60; rayTracedGI 61, 63; rayTracedGIFar 61; rayTracedGIRange 61, 63; rayTracedGIRays 61, 63; rayTracedGIReference 63
- `src/openglcontext_raytrace_demo/main.py`: renderScale 94; temporalAA 94; ambientOcclusion 95; emissiveLightThreshold 95; emissiveLights 95; volumetricFog 95; volumetricFogDensity 96; volumetricFogRange 96; rayTracedGI 98; rayTracedOcclusion 98; rayTracedReflections 98; rayTracedShadows 98
- `src/openglcontext_raytrace_demo/scene.py`: volumetricFog 381, 382; volumetricFogDensity 384, 385, 386; emissiveLights 401, 402; rayTracedShadows 404, 405; rayTracedReflections 407, 408; rayTracedOcclusion 410, 411; rayTracedGI 413, 414; screenSpaceGI 414; temporalAA 424, 425, 426
- `tests/test_bridge.py`: rayTracedGIReference 209, 210; volumetricFogDensity 231, 233, 236; rayTracedGIFar 310
- `tests/test_garden.py`: rayTracedGIReference 153, 154
- `tests/test_showcase.py`: volumetricFogDensity 133, 135, 138; rayTracedOcclusion 426, 433; rayTracedReflections 426, 433; rayTracedShadows 426, 433

### openglcontext-towns

None.

### openglcontext-trees

None.

### openglcontext-people

None.

### marble-demo

None.

### marble-editor

None.

## Order

1. `rendersettings.py`, dotted names in `OPTIONS`, `_value` and `was_set`, `changed_fields`, `ui.generate`, with no
   field moved.
2. One commit per group: the fields, their readers, docs and sibling projects.
3. The merged choices, each in its own commit, after its group.
