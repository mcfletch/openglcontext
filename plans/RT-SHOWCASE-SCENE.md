# A showcase scene for the Vulkan renderer

**Status:** planned 2026-12-06.  Nothing in this plan is built; the table says which parts exist.

## What it is for

One world that uses together the features `api='vulkan'` has and the ones
[RT-REALTIME-PARITY.md](RT-REALTIME-PARITY.md) takes from the reconstructed GTA VI
pipeline, so that the backend is judged on a picture and a frame time and not on
test frames.  It is modelled on the article's own scenes, not copied from them:

- a gas station at dusk lit by a red neon strip, a lit sign and car headlights, with a skyline behind;
- a canal at dusk with police lights on a bridge, a yacht, and the lights reflected in the hull and the water;
- spotlights behind figures cast shadowed shafts through fog at night;
- a neon-lit alley, where a ray from the pavement picks up the colour of a wall (traced global illumination).

## The scene: a forecourt on a canal, after rain

A petrol forecourt on a canal quay at dusk, shortly after rain.  A canopy over four pumps carries a red
neon strip along its edge and a lit price sign.  Two parked cars have their headlights on; a third, a
police car, flashes red and blue.  The quay edge opens onto a canal with a moored yacht; a bridge crosses
it behind the station and a skyline of lit towers stands beyond.  A few pedestrians stand by the pumps and
cross the road.  Palms line the quay.  The asphalt is wet.  Light rain falls and the air has a low fog.

Three camera paths, each 20 s: a walk along the forecourt at eye height (the near view), a slow dolly
along the quay toward the bridge (the water view), and a fly-up from the pumps to the skyline (the
distance view).

## What each part is, and where it stands

Status is for `api='vulkan'` on the branch `rust-core`.

| element of the scene | feature | built from | status |
|---|---|---|---|
| neon strip, price sign | emissive surfaces that glow, with bloom | `PhysicalMaterial` emissive, `bloom` | done: glows and blooms, shows in traced reflections, and bounces through screen-space GI and baked lightmaps |
| light the neon casts on the pavement, cars and canopy | emissive surfaces as direct lights, with traced soft shadows | `emissiveLights`, `rayTracedShadows` | done 2026-12-06 on branch `vk-features`: lights over the shape's box in the light buffer, sampled soft traced shadows; [docs/vulkan.rst](../docs/vulkan.rst) |
| car and police lights | spot lights with traced shadows, animated colour | `SpotLight`, `rayTracedShadows` | any number of lights; the first 8 that cast have a ray each and the rest sampled shadows; a light's colour animated each frame is not checked |
| wet asphalt | low roughness, darker base colour, puddle reflections | `Weather`, `weather` option, `rayTracedReflections` | done 2026-12-06: wetness, puddles and ripples in the lit pass and in the traced hits ([docs/weather.rst](../docs/weather.rst)) |
| reflections in the canal and the yacht's hull | traced reflection and refraction of the water sheet | water nodes, `rayTracedWater` | done: the sheet is shaded after the opaque lighting from the lit picture, a reflection ray and the lights (`passes/webgpuwater.py`); `oglc-water-demo` is the sample; caustics on the bed open |
| skyline beyond the bridge | streamed distant tiles, level of detail | `opengl_towns` tiles, `DetailGovernor` | done |
| the forecourt, bridge, quay | static geometry in one pooled store | `opengl_towns` builders, glTF | done |
| palms | instanced vegetation with wind | `opengl_trees`, vegetation layer | draws on Vulkan; wind on Vulkan not checked |
| pedestrians | skinned figures, crowds | `opengl_people`, `webgpucrowd` | draw with shadow maps; not in the ray scene, so they cast no traced shadow and are not reflected |
| skin | subsurface scattering | `opengl_people` | open (`ScatteringSkull` is waived for it) |
| bounce light from the red neon onto the wet ground and walls | ray-traced global illumination | `rayTracedGI`, `oglc-gi-demo` | done: walls and ground take the colour of emissive surfaces near them; a hit out of sight gets no light bounced from other surfaces |
| ambient occlusion | traced, one ray a pixel at half resolution | `rayTracedOcclusion` | done |
| fog and light shafts from the canopy and spots | volumetric fog with shadowed local lights | `Fog`, `volumetricFog` | done: a camera-aligned grid lit by the sun and local lights with traced or shadow-map visibility (`oglc-fog-demo`); the medium has no ground fog layer or noise |
| rain | falling particles lit by the scene, wet surfaces | `Weather` | done 2026-12-06: 16,384 streaks in a camera-following box, lit by the frame's lights; no shadow or roof occlusion, no splashes |
| coloured shadows through the car windows | glass tints the shadow | none | open: rays treat glass as opaque or absent |
| temporal upscaling | 1080p rendered, 4K shown | `temporalAA='taau'`, `renderScale=0.5` | done |
| frame time | 60 frames a second at 4K from 1080p, slowest 1% under 33 ms | the measure in RT-REALTIME-PARITY.md | met on the tile town and the forest; not measured on this scene |

## Order of work

Set by the maintainer 2026-12-06: implement the features, then make sample content that demonstrates each.
Each step below is a feature in the engine with its tests and its page in `docs/`, and a small sample that
shows it; the showcase scene is assembled from the samples once the steps are in.

1. More local lights than a frame block holds: a light buffer, clustered or tiled by the pass, with the first
   few casting traced shadows.  The base of the next step.  Done 2026-12-06 on branch `vk-features`: the lights are a storage
   buffer of any length; a view over 8 lights reads its pixel's tile list; traced shadows are a ray each for 8 lights and
   sampled for the rest (two strongest traced, one chosen by reservoir sampling).  Tiles against the loop and the sampled
   shadow's error are measured in [docs/vulkan.rst](../docs/vulkan.rst).  Compute binning and a per-light CPU cache are not built.
2. Emissive surfaces as direct lights, with soft traced shadows.  Done 2026-12-06 on branch `vk-features`
   (`emissiveLights`).  The sample for steps 1 and 2 is `oglc-forecourt`: a forecourt at dusk under neon strips, a lit sign and
   120 coloured bulbs, 175 lights with the option on ([docs/vulkan.rst](../docs/vulkan.rst#vulkan-forecourt)).
3. Material wetness and puddles; rain particles lit by the scene.  Done 2026-12-06 (`Weather`, `oglc-weather-demo`).
4. Volumetric fog and light shafts (done 2026-12-06, `docs/vulkan.rst#vulkan-volumetric-fog`).
5. Water traced reflection and refraction (done 2026-12-06, `docs/water.rst#water-traced`).
6. Traced global illumination.
7. Pedestrians and cars in the ray scene; coloured shadows through glass; skin.

Each step is measured by a still beside the OpenGL renderer's picture of the same view and by the
milliseconds it adds at 4K from 1080p.

## How it is judged

- The three camera paths run as a `walk.json` through `worldbench.py`-style captures at 3840x2160 from
  1920x1080: mean at least 60 frames a second, the slowest 1% no longer than 33 ms, with the features
  of each step on.
- Settled stills beside the OpenGL renderer's, with no blotches, seams, ghosting or grain that does not settle.
- A page per step that states what it costs and what it does not do.
