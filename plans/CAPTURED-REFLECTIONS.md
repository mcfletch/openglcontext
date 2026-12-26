# Captured reflections for the raster renderers

Status: shelved 2026-12-26. A prototype was drawn. None of it is in the engine.

## Problem

The `ResearchCoffeeMaker` view is wrong on OpenGL and on Vulkan without rays. The chrome pipe is black, the glossy paint has no broad highlights and the glass pot is dark. The ray-traced view is right.

The machine stands between three glowing panels, and its look comes from their reflections. The raster renderers have no source for them:

- The scene has no background, so there is no environment to reflect.
- Screen-space reflections read what is on screen. The left and top panels are off screen.
- The probe grid (`sceneProbeGrid`) holds light as blurred as a diffuse surface sees it.

The user rejected the OpenGL and Vulkan pictures of this view on 2026-12-26. The Vulkan check still passes, because its stored reference has the same fault.

## Prototype

A `Zone` whose `ZoneEnvironment` has `capture` on draws the scene into a cube from one point, and the surfaces in the zone reflect that cube. The prototype added such a zone to the model (`OGLC_zone`, capture point `(0, 0.43, 0)`, just above the machine, faces of 256 texels).

| Variant | Result |
|---|---|
| Capture as the engine reads it today, OpenGL and Vulkan | Chrome and glass right. Everything else washed out: the panels light surfaces once through the probe grid and again through the capture's diffuse light. |
| Capture used for reflections only, whole scene in the zone, OpenGL | Machine close to the ray-traced view. The backdrop turns grey, because it reflects a cube captured between the panels. |
| Reflections only, on the machine only, OpenGL | Machine close to the ray-traced view, floor and backdrop unchanged. |

The third variant was not drawn on Vulkan. Its bounds were typed into the shader.

## Work

1. `ZoneEnvironment` gets a field for reflections only. `envRadiance` reads the layer, `envIrradiance` skips it, and the probe grid keeps lighting the surface (`probeGridShare`). The grid's scaling of reflections (`probeGridNormalisation`) is not applied to the layer. The fourth component of `zoneLight` is unused and can carry the flag to both shaders. `loaders/gltf/zoning.py` reads the field from `OGLC_zone`.
2. The region that reflects and the box the reflections are corrected against become separate shapes. The first is the machine. The second is the box of the panels. Today one shape does both.
3. `_environment.slang` gets the correction that `zoneParallax` makes in `_zone_inc.glsl`. The device pass reads the cube by direction alone, and the pot's base ring showed the difference.
4. The viewer sets `OPENGLCONTEXT_IBL=off` for a scene with no background (`viewer/environment.py`), which switches zone captures off too. Captures need to work with the analytic sky and the studio environment off. Outside the zone, the surfaces then take their reflections from the probe grid.
5. The regression roster (`loaders/gltf_demos.py`) gets a way to place a zone in a downloaded model, since the research scenes are not edited.

## Open questions

- Who places the zone. An author can put one around an object. Placing one automatically needs a capture point outside every object, and a rule for which surfaces reflect it.
- Cost. A capture draws the scene six times, and a zone is captured at least twice. The prototype did not measure it.
- The far wall of a glass pot is not drawn on OpenGL or on Vulkan without rays. Captured reflections do not change that. `ResearchVeachAjar` has the same fault.

## Tests

- A mirror sphere between two glowing panels reflects both on OpenGL and Vulkan, with no background.
- A reflections-only zone leaves the diffuse light of a matt surface unchanged.
- The two shaders agree on a surface away from the capture point.
- `ResearchCoffeeMaker` is redrawn on both APIs, and its references change only once the user has accepted the pictures.
