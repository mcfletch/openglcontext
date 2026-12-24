# Light-probe grids on the Vulkan and WebGPU raster passes

Status: implemented; the Vulkan research baselines are still to be reviewed and redrawn.

## Findings

- The device captures have shadow maps of their own (`plan_capture_shadows`). Reading the frame's camera-fitted maps
  left the sun unshadowed outside the view, and Breakfast room's probes held three times desktop GL's light.
- The lamps of `emissiveLights` have shadow maps on the device raster passes (branch `device-lamp-shadows`), budgeted as
  desktop GL budgets them: 8 maps, the scene's lights first.
- A capture holds the whole background as linear light. A batch of GL cube faces has every tile cleared before any
  background is drawn, since a clear reaches the gutter of the tiles beside it; a device capture is cleared to a bound
  `SimpleBackground`'s colour.
- Faults found against the 25 research views, each with a test:
  - A mirror view drew the static store's meshes with the camera's winding, so it showed their insides.
  - Desktop GL drew glass with the full lit program, which has no room for the grid's samplers, so glass reflected the
    environment inside a lit grid. Glass is drawn with the variant holding its parts.
  - `plan_shadows` fitted the sun's cascades to no casters where every caster is mapped, so a caster between the sun and
    the view was clipped.
  - A capture and a mirror chose a sun cascade by depth, where the cascades are not fitted to them. They take the first
    cascade whose map holds the point, as desktop GL does. Classroom 2's probes held 1258 to desktop GL's 1038.
  - The grain of a lamp's soft shadow counted rows from the top of the target, where desktop GL counts from the bottom.
    A mirror's view and a cube face are drawn turned over, and count their rows from the target's first row.

## Open

- The volume scatter pass of desktop GL draws with the full lit program, and so without the grid.
- Spaceship's probes held 17% less light on WebGPU than on desktop GL before the fixes above; not measured since.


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
