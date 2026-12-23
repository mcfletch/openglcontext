# Light-probe grids on the Vulkan and WebGPU raster passes

Status: implemented on the branch `device-probe-grid`; the Vulkan research baselines are still to be reviewed and redrawn.

## Findings

- The device captures have shadow maps of their own (`plan_capture_shadows`). Reading the frame's camera-fitted maps
  left the sun unshadowed outside the view, and Breakfast room's probes held three times desktop GL's light.
- With shadows on, desktop GL shadows the lamps of `emissiveLights` and the WebGPU raster pass does not, so scenes lit
  by glowing shapes (Cornell box, Staircase) stay lighter on WebGPU and Vulkan than desktop GL's baselines. With
  shadows off the two agree: Staircase 1.4% of pixels differ. Shadow maps for those lamps are not part of this plan.
- A capture holds the whole background as linear light. A batch of GL cube faces has every tile cleared before any
  background is drawn, since a clear reaches the gutter of the tiles beside it; a device capture is cleared to a bound
  `SimpleBackground`'s colour.
- Roster against desktop GL's baselines on an AMD 8060S: desktop GL 36 of 36 views match, WebGPU 17 match and 19
  differ. With the shadows of the lamps switched off in desktop GL, 15 of the 16 research views that differ are within
  8% of pixels of WebGPU's picture; Classroom 2 differs by 14%.

## Open

- Spaceship's probes hold 17% less light on WebGPU than on desktop GL, with or without lamps and shadows.
- Classroom 2's probes agree within 3% and its pictures differ in sunlit chair backs and door panels at the edges.
- Zone probe captures on WebGPU and Vulkan read the frame's camera-fitted shadow maps.
- Shadow maps for the lamps of `emissiveLights` on the device raster pass.

## The gap

`LightProbeGrid` nodes and `ContextDefinition.sceneProbeGrid` are implemented by the GL and GLES passes only
(`passes/probegridpass.py`, `shaders/_probegrid_inc.glsl`). The raster views of `api='vulkan'` and
`api='webgpu'` light diffuse surfaces from the environment probe alone.

The glTF roster lights its research scenes with the scene grid (`SceneSpec.probe_grid`), so on those two APIs:

- surfaces that only bounce light reaches are black (Cornell box front faces, the Staircase's near walls);
- a room is lit by the sky through its walls (the Breakfast room is washed out);
- WebGPU, compared with desktop GL's baselines, fails 28 views on the AMD 8060S (25 research views, two
  Parthenon cameras and NormalTangentTest), each by the percentage by which Vulkan differs from desktop GL.

The Parthenon and NormalTangentTest differences are within 4% and may have another cause; check them after the grid.

Vulkan's research baselines were blessed from these pictures and have to be redrawn.

## What exists

- `passes/probegrid.py`: SH projection, layout, weights, visibility records, `ProbeSchedule`. No GL.
- `passes/scenegrid.py`: the grid over a scene's box. No GL.
- `passes/probegridbake.py`: `ProbeUpdater` (no GL) keeps probes fresh; `_capture` draws the cubes through a pass.
- `passes/webgpuzones.py` (`ProbeLayers`): zone probe layers and the cube captures that fill them, on a device.

## Work

1. Hoist what `ProbeGridMixin` decides (which grid is current, the scene grid's node, what to recapture, frames to
   settle, the glow cutoff) into an object with no API in it, used by both passes.
2. Device textures for the grid: the SH volume and the visibility atlas, uploaded by probe as
   `ProbeGridTextures._upload_probes` does.
3. `shaders/slang/_lit_probegrid.slang`: the lookup of `_probegrid_inc.glsl`, replacing the diffuse environment term
   where the grid covers a surface. A differential test holds it to `probegrid.py`'s NumPy lookup.
4. Captures through the device pass's cube targets, under `ProbeSchedule`, leaving out the glow of shapes that have
   emissive lights.
5. `renderoptions` and `passes/optionsupport.py`: report the option as available on both APIs.
6. Ray-traced views keep their traced irradiance cache; confirm the grid is off under `rayTracedGI`.

## Done when

- A unit test per step, red first, on Vulkan (lavapipe for correctness) and WebGPU.
- The roster's research views on WebGPU match desktop GL's baselines, or each remaining difference is explained.
- Vulkan's research baselines are reviewed beside desktop GL's and redrawn.
- `docs/probegrid.rst`, `docs/lighting-pipeline.rst` and `docs/vulkan.rst` say the grid runs on all four APIs.
- A still scene's second frame after the grid settles captures and uploads nothing (`check_still_frame`).
