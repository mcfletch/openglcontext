# One structure for the GL pass and the device pass

Status: in progress 2026-12-27. Step 1 is done. Step 2 is done in the device pass. Steps 3, 4 and 5 are done in the GL pass. The device pass holds its stages as objects, each in a `passes/device*.py` module, and `webgpupass.py` keeps the order of a frame and the planning of its views; `tests/unit/test_webgpupass_size.py` holds its size (R-22). Answers R-22 and R-25 of [the review of 2026-12-26](2026-12-26-review-since-3.0.0a9.md).

`PBRPass` draws on OpenGL and OpenGL ES. `WebGPUPass` draws on Vulkan and WebGPU. The two can share how a frame is described and how its parts are named. The recording of draws stays separate: OpenGL changes state in a context, and a device records pipelines and bind groups into a list of passes.

## What is shared today

- Both passes read `shapestate`, `levelchoice`, `lightchoice`, `lighttable`, `lightscope`, `shadowmath`, `zonelayers`, `reflectionplanner`, `probegridstate`, `temporalaa` and `renderstats`. None of these calls an API.
- The screen-space effects have the same shape on both sides. `AmbientOcclusion.apply`, `ScreenSpaceReflections.apply` and `ScreenSpaceGI.apply` take the lit colour, the depth, the G-buffer and the projection, as `WebGPUAmbientOcclusion.apply`, `WebGPUReflections.apply` and `WebGPUGI.apply` do after the device's frame.
- Both run the effects in the same order: reflections, bounce light, occlusion.

## What each side has that the other needs

| Subject | GL pass | Device pass | Common form |
|---|---|---|---|
| Work before drawing | `Render` decides and draws in turn | `prepare` returns `_Planned`, then `draw_frame` encodes it | The device's: plan, then draw |
| What one view is | `ViewFrame`, passed to each stage | flags on the pass (`_main_part`, `_capturing`, `_flip_winding`) | The GL pass's: a value passed in |
| What a render pass writes and reads | flags such as `_gbuffer_active`, `_bloom_active` | `PassState` and `PassReads` | The device's: values |
| Order of passes | the statements of `Render` | `FrameList` | Named stages in one order |
| Options | read where used | read in `prepare`, held in the plan, some read again while encoding | Read once, in the plan |
| Splitting | mixins sharing one `self` | one class | Objects the pass holds |

## The structure

1. `FramePlan`, no API. The options a frame is drawn with and the stages it has: shadows, zones, mirrors, scene, screen-space effects, fog, temporal resolve, bloom, overlay. Both passes make one from the definition and the capabilities. R-04 cannot occur here, since "a G-buffer is drawn" and "picks read the id buffer" are decided in one place.
2. `ViewRequest`, frozen, no API. A camera, a rectangle, what the view is for (screen, mirror, zone probe, generated texture, shadow map), and whether the winding is flipped. The scene walk returns the shapes of a request.
3. Stage objects, one for each API, with one name and one set of methods on both sides:

   | Stage | Planner, no API | GL | Device |
   |---|---|---|---|
   | Shadows | `shadowplan` | `glshadows` | `deviceshadows` |
   | Zones | `zoneplan` | `glzones` | `devicezones` |
   | Mirrors | `reflectionplanner` | `glmirrors` | `devicemirrors` |
   | Environment | `iblplan` | `glenvironment` | `deviceenvironment` |
   | Screen space | `screenplan` | `glscreen` | `devicescreen` |

   Each has `plan(frame_plan, scene)`, `draw(...)` and `release()`, and owns its textures and caches. A pass holds them as attributes and does not inherit them.
4. `ScreenPass` for GL, with the constructor and the run call of `webgpuscreenpass.ScreenPass`: a program, inputs, targets and a block. It replaces the target, draw and delete code of the GL screen-space modules.

On the device side the parts are `devicestate` (what the parts share), `devicestatics`, `devicetextures`, `deviceshapes`, `devicestored`, `devicecrowds`, `deviceskin`, `devicenodes`, `deviceshadows`, `deviceenvironment`, `devicebackground`, `devicescreen`, `devicemotion`, `devicebloom`, `devicepicks`, `deviceuploads`, `devicemirrors`, `devicerayscene` and `devicepipelines`. They have the names of the stages and not yet the `plan`, `draw` and `release` methods; the zones are in `deviceenvironment` and `deviceshapes`.

Ray tracing, meshes in the static store, bind-group plans and the quality ladder stay with the device pass. Draw runs, the uniform cache and the ES forms stay with the GL pass.

## What it gives

- One test module, parametrised by API, for each planner and stage. This is the merge R-36 asks for.
- A change to when shadows, zones or mirrors are redrawn is made once.
- A reader who knows one pass can find the same subject in the other.

It does not remove the second set of shaders. The GLSL sources stay, because the tutorials and the documentation refer to them. GL cases in `test_slang_screen_passes.py` hold the two sets to the same picture (R-23).

## Order

Each step is a commit with no change of picture on either side, checked by the parity scenes and by `scripts/frame_bench.py` before and after.

1. GL `ScreenPass`, and occlusion, reflections, bounce light and the temporal resolve moved onto it, with the GL cases of R-23. The smallest step, and it shows whether the common form holds.
2. `ViewRequest` in both passes. The device pass loses its planning flags. Device pass done 2026-12-27: `ViewRequest`, `ShapeView` and `ViewShapes` in `passes/deviceview.py`. The GL pass has not taken it.
3. `FramePlan` in both. The GL pass loses the G-buffer, bloom and temporal flags, which fixes R-04 if it is still open. GL done 2026-12-27: `passes/frameplan.py` (`FrameOptions`, `FrameConditions`, `FramePlan`, `FramePlanner`), no API. The device pass can read `FrameOptions` with `read_options` and has not taken it yet. Shadows, zones and mirrors enter the plan with their stage objects.
4. Mirrors, whose planner is already shared. GL done 2026-12-27: `passes/glmirrors.py` (`Mirrors`), held by the pass.
5. Shadows, then zones, each planner first. These are the largest: 1,563 and 1,216 lines of mixin on the GL side. GL shadows done 2026-12-27: `passes/shadowplan.py` (`ShadowPlanner`, no GL calls) and `passes/glshadows.py` (`Shadows`), held by the pass as `shadows`. The planner reads the pass for its options, camera and caster records, and returns a plan for each map. The device pass has not taken it. GL zone planner done 2026-12-27: `passes/zoneplan.py` (`ZonePlanner`, no API), held by the pass as `zonePlanner`. The probe captures are in `passes/glzones.py` (`Zones`), held as `zoneStage`; the per-draw application stays in `ZonesMixin`.
6. The scene walk of `_flat.py`, and the device pass's `shape_draws`, over one `ViewRequest`. The GL walk is in `passes/pathobserver.py`, `scenewalk.py` and `renderset.py` since 2026-12-27, with no graphics API; the GL walk does not take a `ViewRequest`.

## Risks

- Frame time. Plan values are made for each frame. A frame's plan has to be reused while nothing it reads has changed, as `_Planned` is reused today.
- `PBRPass`'s mixin methods are reachable by applications that subclass it. Renames go in before 3.0 final or keep an alias.
- Many test files read private attributes of both passes. The device pass has the read-only report of R-37 (`WebGPUPass.report()`); the GL pass has none.
