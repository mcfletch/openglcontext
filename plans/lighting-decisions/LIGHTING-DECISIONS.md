# What the lighting pipeline adds, and what it costs

Written for: the maintainer deciding which parts of the temporal and screen-space lighting work
([TEMPORAL-AND-SCREEN-SPACE-LIGHTING.md](../TEMPORAL-AND-SCREEN-SPACE-LIGHTING.md)) stay, change or go.
Nothing here removes anything. Every number comes from a script in this directory, listed at the end, and the live
commands in each section open the same scenes in a window.

## How the evidence was gathered

Content that shows each feature properly did not exist, so it was built:

- A box room with a red wall, a green wall, a white cube and one lamp (`cornell`); the same room with no lamp and a glowing
  red wall (`glow`, which is the best case for anything that gathers coloured bounce light); the room with three white balls
  standing in it (`probes`, the best case for the light probe grid, which lights moving objects).
- Each room is path traced with Blender 4.5 Cycles (1024 samples, 12 bounces, CPU). That picture is the answer the engine's
  modes are measured against, so the question is how close each comes, and not only whether it looks different.
- The engine's pictures are linear light with the tone curve off, so a pixel is the light the surface sends to the camera. The
  lamp's units differ between the two renderers, so the reference is scaled on the direct light alone and what is compared is
  the indirect light. The error is the mean absolute difference in linear light over the lit pixels (0 is identical; the whole
  scale is about 0.1).
- The lighting lab's hall (polished marble, brick, metal spheres) shows anti-aliasing, ambient occlusion and reflections, with
  a 16-sample supersampled frame at the same texture detail as the reference.
- Sponza shows lightmaps on real content.
- Frame times are at 3840 by 2160 on a Radeon 8060S under the GPU lock, median of 60 frames.

Limits: three small rooms and two models, one GPU, a static camera for every image-quality number, and the path tracer is
a different renderer, so a gap of a few per cent is not a verdict. A moving camera was not measured.

## Summary

| Part | What it measured against the path-traced rooms | Frame cost at 4K | Bake cost | Own code (non-blank lines) | Reach into other code |
|---|---|---|---|---|---|
| G-buffer and motion | nothing on its own; the other options read it | none at defaults | none | 656 source, 109 shader, 1392 tests | 210 lines in 26 files |
| TAA and TAAU | +2.9 dB over no AA at native size; at 0.667 +1.7 dB on 44% of the pixels; at 0.5 equal to no AA on 25% | +5.0 ms for `taa`; -1.1 ms at 0.667; -2.5 ms at 0.5 | none | 1334 source, 380 shader, 1400 tests | 67 lines in 11 files |
| Ambient occlusion | error 0.0232 to 0.0233 (no change); visible darkening on metal | +2.0 ms | none | 236 source, 442 shader, 323 tests | 39 lines in 7 files |
| Screen-space reflections | clear gain on a polished floor; blotchy on curved metal | +3.2 ms | none | 498 source, 703 shader, 480 tests | 29 lines in 6 files |
| Screen-space GI | 6 per cent of the true bounce light in the best case; error down 3 to 4 per cent | +12.8 ms | none | 255 source, 467 shader, 89 tests | 21 lines in 5 files |
| Light probe grid | error 0.0245 to 0.0152 on moving objects; they take the wall colours | not measurable (within 1.5 ms of noise) | 3.5 s for 125 probes | 1779 source, 181 shader, 1766 tests, 181 docs | 64 lines in 11 files |
| Lightmaps | error 0.0232 to 0.0097 (lamp) and 0.1661 to 0.0129 (glow) | one texture read a fragment; not measured separately | 2 to 17 s for the box room; 87 to 101 s for Sponza | 2260 source, 194 shader, 2037 tests, 410 docs | 153 lines in 22 files |

Together: 7018 lines of source, 2476 of shader, 7487 of tests and 591 of documentation. Of that, 1011 lines of source, 1068
of WGSL and 1287 of tests are the WebGPU copies of the G-buffer, motion, temporal, occlusion, reflection and bounce passes.

At default settings none of it costs anything measurable. The same 4K walk of `tiles-breton`, two runs each:

| Engine | median ms | p99 ms | fps |
|---|---|---|---|
| before this work (`e09b6e5a`) | 14.6, 14.4 | 26.0, 25.8 | 66.4, 67.0 |
| develop | 14.7, 14.6 | 26.8, 25.9 | 65.3, 65.7 |

The engine is still a forward renderer. The G-buffer is extra attachments written by the lit pass for the options that read
it.

## Decisions so far

Made by the project's owner; the rest of this document is the evidence they were made from and the evidence still wanted.

| Part | Decision | What is still to find out |
|---|---|---|
| Light probe grid | Keep. | |
| Screen-space reflections | Worth having (a visible gain). Not yet decided against world-space reflections. | Measured (above): a planar reflector beats them on a flat floor; a cube at the object beats them on a curved mirror, and a cube at each of two mirrors beats one cube for the room (0.089 against 0.156 on the farther one). |
| TAAU | Useful; keep. | |
| TAA at native size | Leaning against: it seems not worth its cost. Not removed. | Whether anything else needs the machinery it shares with TAAU. |
| Lightmaps | One windowed room looks noticeably better lightmapped than in the engine as it is (0.0067 against 0.0250), and the probe grid, kept, reaches 0.0066 in it. | A scene where the grid and the zone capture are not enough: detail finer than a probe, or a surface the grid cannot light. The Parthenon's cella (below) is not one: lightmaps 0.0086 after a 263 s bake, a zone a room 0.0059, a grid with probes 4 m apart 0.0061 after 10 s. |
| Ambient occlusion, screen-space GI | Open. | Measured in a roofed hall lit only from outside (below): AO moves the picture 2 to 12 per cent and screen-space GI 0.3 per cent, and neither changes a zone's or a grid's picture. |

## Temporal anti-aliasing and upscaling (`taa`, `taau`, `renderScale`)

Static camera, the hall at 1080p, against the 16-sample supersampled frame:

| Mode | PSNR dB | SSIM | 4K frame, hall |
|---|---|---|---|
| no anti-aliasing | 34.73 | 0.9869 | 12.05 ms |
| `taa`, native size | 37.64 | 0.9927 | 17.00 ms |
| `taau`, scale 0.667 | 36.41 | 0.9914 | 10.93 ms |
| `taau`, scale 0.5 | 34.86 | 0.9866 | 9.59 ms |

`renderScale` below 1 acts only with `taau`. Earlier recorded walk of `tiles-breton` at 4K: no options 11.6 ms, `taa` 14.4,
`taau` at 0.667 10.7, at 0.5 8.9.

![Edges and thin lines, no AA, taa, taau 0.667, taau 0.5, the supersampled reference](img/aa-edges.jpg)

What it argues for: upscaling is the only part with a measured performance gain, and 0.667 is better than not anti-aliasing
at all while being faster. What it argues against: native `taa` costs 41 per cent of the frame for 2.9 dB, a Python-bound
frame hides the GPU saving, and the ghosting a moving camera produces is the usual weakness of the method and is not measured.

Live: `PYTHONPATH=openglcontext .venv/bin/python -m OpenGLContext.bin.lighting_lab --taa taau --render-scale 0.667` (`t` steps off, `taa`, `taau`;
`m` steps the scale).

## Ambient occlusion (`ambientOcclusion`)

It darkens indirect light only. In the lamp-lit box room the error against the path tracer does not move (0.0232 without,
0.0233 with); in the hall it changes 10 per cent of the pixels, and the largest change is on the metal spheres.

![Gold sphere on the marble floor, without and with ambient occlusion](img/ao-sphere.jpg)
![Foot of a column, without and with ambient occlusion](img/ao-column.jpg)

The contact shadow under the sphere is the intended result. The ordered dither across the lower half of the sphere and the
black belly are not, and the grain at the foot of the column is added noise more than occlusion.

Live: `PYTHONPATH=openglcontext .venv/bin/python -m OpenGLContext.bin.lighting_lab --ao` (`o` toggles; `[` and `]` change the radius).

## Screen-space reflections (`screenSpaceReflections`)

On the polished floor it puts the walls, columns and spheres into the marble, which nothing else in the engine does without a
mirror node. On curved metal it is noisy.

![The polished floor without and with screen-space reflections](img/ssr-floor.jpg)
![The grey sphere without and with screen-space reflections](img/ssr-sphere.jpg)

What it argues for: a visible gain on flat reflective floors, the case a game or a showroom has most. What it argues against:
+3.2 ms, reflections only of what is on screen, the blotchy result on curved surfaces, and the engine's planar mirror, which
is exact for a flat floor (not measured here).

Live: `PYTHONPATH=openglcontext .venv/bin/python -m OpenGLContext.bin.lighting_lab --ssr` (`r` toggles).

## Screen-space reflections against world-space reflections

The engine already reflects in world space: a `PlanarReflector` draws the scene again mirrored, a mirror probe or a zone's capture
is a cube read through a box (`docs/reflections.rst`, `docs/zones.rst`). `reflection_spike.py` puts those beside
`screenSpaceReflections` in one room against Cycles. Every surface but the two mirrors is emissive, so a pixel is the radiance the room
sends it and what is compared is where a reflection falls. The room holds a mirror floor (metallic, roughness 0.03), a mirror teapot
(Utah teapot's shell, 2048 triangles, same triangles in both renderers), two balls, a block and a pillar, all in view of a camera
2.6 m to the side. Errors are the mean absolute difference in linear light over the pixels of each surface (floor 96 562 pixels, teapot
17 449), and the share of those pixels within 0.05 of Cycles.

| Mode | Floor error | Floor within 0.05 | Teapot error | Teapot within 0.05 | Frame ms |
|---|---|---|---|---|---|
| no reflection | 0.221 | 0.33 | 0.219 | 0.16 | 2.4 |
| screen-space | 0.131 | 0.53 | 0.205 | 0.17 | 8.1 |
| cube at the teapot's middle, read through the room's box | 0.185 | 0.40 | 0.113 | 0.46 | 7.0 |
| cube captured at the floor, in front of the teapot | 0.164 | 0.39 | 0.124 | 0.44 | 3.5 |
| screen-space over the cube at the teapot | 0.102 | 0.53 | 0.122 | 0.42 | 8.8 |
| planar floor, cube at the teapot | 0.033 | 0.82 | 0.113 | 0.46 | 8.9 |
| planar floor, screen-space teapot | 0.052 | 0.79 | 0.205 | 0.17 | 7.8 |

Frame times are the median of 60 settled frames at 640 by 480 with the read-back included, in a scene of twelve shapes, under
the GPU lock; they say what the passes cost relative to one another in a small scene and nothing of how they scale. The cube at the
teapot's middle costs twice the one captured at the floor, which is not explained by anything the capture does once.

![The room in Cycles and in each mode](img/reflection-modes.jpg)
![The teapot and the floor around it in Cycles and in each mode](img/reflection-close-up.jpg)

What the pictures show:

- The planar floor is the reference's floor to within 0.033: the teapot, the balls and the pillar are where Cycles puts them. It costs a second draw of the scene.
- Screen-space reflections trace the floor's reflection of what is on screen (the ball and the walls), at 0.131 against 0.033, and the reflection is soft at
  roughness 0.03 where Cycles' is sharp. The teapot's reflection of itself in the floor is missing, since the reflected ray
  goes below the visible floor, and the floor's reflection of the teapot and the ball is smeared where the ray hits a surface's edge.
- A curved mirror reflects the hemisphere around it, and for a camera outside the object most of that is behind the camera. Screen-space reflections have
  only the picture to trace in, so the teapot is black except for the edge where its normals turn toward the room in view (0.205, no better than none, 0.219).
  A cube captured at the teapot's middle puts the whole room on it (0.113). Its panels are where Cycles puts them and the distortion of the checkers follows the
  curvature; the detail near the rim differs.
- A cube is captured from one point and read through a box, so a near object in a flat mirror lands in the wrong place: the red ball in the floor is
  twice its size and displaced, and the teapot, which the cube at its own middle cannot see, is not in the floor at all. The cube captured at the floor
  puts the teapot into the floor and is no nearer the reference (0.164).
- Screen-space reflections over the cube keep the cube where the trace finds nothing. They improve the floor over either alone (0.102) and leave the teapot where the
  cube had it (0.122 against 0.113): the trace adds the on-screen floor and ball to the teapot's lower half as a smear.

So, in this room: a flat mirror is served by a planar reflection (0.033), at the cost of drawing the scene again; where a second draw is not affordable,
screen-space reflections are the cheaper approximation for what is on screen (0.131). A curved mirror is served by a cube captured at the object (0.113)
and not by screen-space reflections (0.205). The engine does the cube today as a zone's capture: `ZoneEnvironment(capture=True, captureCentre=...)` in a
`Zone` that spans the room, which parallax-corrects the read. What it does not have is the cube attached to the object: a `PhysicalMaterial` or a shape that
names its own capture point and proxy box, and bakes the cube once with the world (`zonebake`) the way `bake_mirror_probes` does for a flat mirror.

Reproducing it, from the repository root with the workspace virtualenv (Blender 4.5 for the reference, 5 s):

```bash
D=/tmp/spike
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/reflection_spike.py $D
blender --background --python openglcontext/plans/lighting-decisions/scene_reference.py -- $D
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/reflection_spike.py $D --compare
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/reflection_spike.py $D --time
```

`--compare` writes `metrics.json`, `sheet.png` and `close-up.png` in `$D`.

### A cube at each mirror

A zone has one capture point, and a room can hold more than one curved mirror. `reflection_objects.py` adds a chrome ball to the room, 3.1 m
from the room's middle and 3.2 m from the teapot, and draws the room with the cube captured at the room's middle, at the teapot and at the ball.
`per-object` takes the teapot's pixels from the first of those and the ball's from the second, which is what a cube attached to each object draws;
the engine attaches a capture to a zone and not to an object, so that row is composed from two pictures and not drawn in one frame.

| Mode | Floor error | Teapot error | Teapot within 0.05 | Ball error | Ball within 0.05 |
|---|---|---|---|---|---|
| no reflection | 0.224 | 0.221 | 0.16 | 0.254 | 0.19 |
| screen-space | 0.132 | 0.206 | 0.17 | 0.224 | 0.22 |
| one cube, at the room's middle | 0.149 | 0.116 | 0.42 | 0.156 | 0.47 |
| one cube, at the teapot | 0.187 | 0.114 | 0.46 | 0.179 | 0.44 |
| one cube, at the ball | 0.206 | 0.179 | 0.28 | 0.089 | 0.66 |
| a cube at each object | 0.149 | 0.114 | 0.46 | 0.089 | 0.66 |

![The room with two curved mirrors in Cycles, with screen-space reflections, with one cube and with a cube at each object](img/reflection-objects.jpg)

- The teapot, 1.2 m from the room's middle, reads the room's cube as well as its own (0.116 against 0.114). The ball, 3.2 m away, reads its own
  cube at 0.089 and the room's at 0.156: the box correction places the walls, and what is near the ball (the teapot, the red ball, the pillar) is placed
  as the capture point saw it.
- A cube at an object costs one capture (six draws of the scene) when the object is placed. A cube captured at one mirror serves the other less well
  than the room's cube does (0.179 for the teapot with the ball's cube, against 0.116).
- The gain is for the objects far from the capture point; where the mirrors are within a metre or two of it, one cube serves them all.

Reproducing it: `reflection_objects.py $D`, `blender --background --python scene_reference.py -- $D`, `reflection_objects.py $D --compare`, as in the
script's docstring.

## Screen-space global illumination (`screenSpaceGI`)

It replaces part of the environment's diffuse light with the colour of what the pixel sees on screen. In the glow room the
floor beside the red wall should receive about 0.54 red. The engine as it is gives 0.445 of grey, with the green wall and the
ceiling lit the same; SSGI with the environment off adds 0.03 red, about 6 per cent of the bounce; the lightmaps give 0.475.

![The glowing room: path traced, direct only, engine, AO, SSGI, lightmaps](img/glow-modes.jpg)

| Room | direct only | engine as it is | + AO | + SSGI |
|---|---|---|---|---|
| lamp | 0.0436 | 0.0232 | 0.0233 | 0.0223 |
| glow | 0.0703 | 0.1661 | 0.1618 | 0.1605 |

It costs +12.8 ms at 4K (the largest single option; the hall's frame went from 12.05 to 24.84 ms) and was judged by eye when
it was built. Its code is 255 lines of source and 467 of shader, with a WebGPU copy of each.

Live, from the repository root on a display (`g` toggles):

```bash
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/compare_live.py glow
```

## Light probe grid (`LightProbeGrid`)

A grid of probes baked into the world lights things that move through it, which a lightmap cannot. With three white balls in
the box room, the ball beside the red wall should come out red-tinted at 0.026, 0.020, 0.015. The engine as it is lights every
ball with the same 0.05 of grey; the grid gives 0.022, 0.018, 0.016. The ball in the cube's shadow should be at 0.005: the
engine gives 0.048 and the grid 0.027.

![The box room with three balls: path traced, direct only, engine, probe grid](img/probes-modes.jpg)

Over the whole picture the error goes from 0.0245 to 0.0152. The grid bakes in 3.5 s (125 probes, two bounces) and costs
nothing measurable per frame (four runs at 4K between 3.3 and 5.6 ms, overlapping). It is also the only part that works on a
shape that moves.

Live, from the repository root on a display (the grid is baked before the window opens; `p` toggles it; `j` and `k` move the middle ball):

```bash
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/compare_live.py probes
```

### The grid in a windowed room

In the sunroom (the room of "A room lightmaps should win") the grid baked at two bounces was brighter than the room: error 0.0516, mean
light 0.085 against 0.036. The grid's arithmetic is not the cause. A closed white box with one emissive wall, where a radiosity solve (24 by 24 patches a wall) gives each
bounce for a probe at the middle, matches the first bounce to within 2 per cent (0.559 against 0.554 toward the wall, 0.109 against 0.112 across it),
the second 3 to 8 per cent under, and the fourth 4 to 18 per cent under: the grid falls short of the solve by a share that grows with
the bounce, which is the opposite of a gain error and was not run down.

The cause was the sun's shadow. A capture moves the camera to the probe and looks in all six directions, and the directional shadow
cascades are fitted to that camera's view, so the red wall, behind and beside the camera, took the sun that enters only through the window. The
same probe captured with the camera turned three ways held 0.109, 0.055 and 0.148 on the red wall's face. Each capture now draws the
directional shadows as nested cubes about its own point (`ZonesMixin.shadowsAround`, tested in `test_capture_shadows_gl.py`) and the same
probe holds 0.017 however the camera faces. This applies to every cube capture: a zone's environment, a mirror probe and a grid's probes.

| Light probe grid in the sunroom | Error before | Error after |
|---|---|---|
| 1 bounce | 0.0263 | 0.0148 |
| 2 bounces | 0.0516 | 0.0066 |
| 2 bounces, environment off | 0.0473 | 0.0097 |

The grid's mean light is now 0.031 against the reference's 0.036 (86 per cent), and its error is below the zone capture's (0.0122) and not far from
the lightmaps' (0.0049 to 0.0076).

## Lightmaps (`Lightmap`, `oglc-bake-lightmaps`)

In both rooms they are the closest to the path tracer:

| Room | engine as it is | lightmaps, 1 bounce | lightmaps, 3 bounces |
|---|---|---|---|
| lamp | 0.0232 | 0.0152 | 0.0097 |
| glow | 0.1661 | 0.0369 | 0.0129 |

![The lamp-lit room: path traced, direct only, engine, AO, SSGI, lightmaps](img/cornell-modes.jpg)

In the lamp room the white floor beside the red wall should be 0.126, 0.078, 0.067: the engine as it is gives a neutral
0.109, the lightmaps 0.125, 0.089, 0.080. The cube's shadow on the floor should be 0.084, 0.031, 0.024 and comes out 0.074,
0.036, 0.031 from the lightmaps and a flat 0.067 from the engine. The lightmaps are slightly too bright overall (mean 0.100
against 0.092).

Costs:

| Bake | Time |
|---|---|
| box room, 51 000 texels, 3 bounces, a cube every 0.33 m | 2.0 s |
| the same, a cube every 0.08 m | 16.7 s |
| Sponza (262 000 triangles, 103 shapes, 2 texels a metre), 3 bounces | 87 to 101 s, of which about 75 s is the shadow rays on the CPU |
| a town tile, when first measured | about 10 minutes |

Any change to geometry or to a lamp bakes the affected tiles again; there is no incremental bake. The baked light cannot move.
A dynamic light still lights a baked surface: the pictures below add a warm lamp to the baked and the unbaked model.

Artefacts: the 8-bit lightmap shows contour lines on smooth walls (the lamp room's back wall, contrast stretched, below); a bake
darkens a few texels in a crease where a surface meets the floor; the bounce light assumes the surfaces are diffuse.

![The baked back wall and the same with contrast stretched](img/lightmap-banding.jpg)

Sponza, three views. The unbaked model has the same sun as a directional light and the engine's analytic sky. The baked one
is the tile `oglc-bake-lightmaps` wrote, shown at the exposure the bake measured (6.91). The unbaked model is shown at the
viewer's exposure (1.0, dark) and at the exposure that gives its pictures the baked ones' mean light (3.67), so the middle
and right columns differ in how the light falls and not in how much there is.

![Sponza unbaked at exposure 1, unbaked at matched exposure, baked](img/sponza-views.jpg)
![Sponza with a warm lamp added, unbaked and baked](img/sponza-lamp.jpg)

What it argues for: the one part that reproduces the room's colour and shade against a path tracer, at the cost of one texture
read a fragment, and it works with dynamic lights on top. What it argues against: the bake time and the rebake on every change, a static sun, the
code (2260 lines of source with the editor tools, 22 shared files) and the second use case it needs, an editor step in the
content pipeline.

Live, from the repository root on a display, `cornell` or `glow` (`b` switches between the baked and unbaked room, `l` the lamp). For Sponza,
with the bake used here:

```
PYTHONPATH=openglcontext .venv/bin/oglc-view ~/oglc-demos/sponza/sun9/Sponza.gltf --lights off --physics
PYTHONPATH=openglcontext .venv/bin/oglc-view ~/oglc-demos/sponza/base/Sponza.gltf --physics
```

## A room lightmaps should win

The rooms above are lit by a lamp, which the engine draws with a shadow and its own environment light, and the lightmaps' gain there
is mostly the colour bleed. A baked room earns its keep where most of the light is indirect: a closed room lit through one window,
where the sky and the sun's patch reach the walls and ceiling only by bouncing. The engine's environment light is the engine's own
sky and does not know where the window is, so that is the case it can least answer.

![The sunroom drawn by Cycles and by each lighting mode](img/sunroom-modes.jpg)

The room is 6 m by 7 m by 3 m, a red wall on the left, white walls, a light floor, two blocks of furniture and one window in the
right wall. The sun (intensity 3, 20 degrees above the horizon) shines through the window across the floor to the red wall. The sky
is a constant colour outside. Nothing else lights the room. The walls are exact quads facing in, which are what is baked, with a black
shell of boxes a millimetre behind them so that no sun or sky gets in except at the window; the furniture is baked too. Materials are
matte. The reference is Cycles at 3072 samples with 12 diffuse bounces.

The two renderers' light was made the same in two steps. Cycles drew the room with the sun alone and no sky, and the engine's
sun-only picture divided by it over the 16 600 pixels the sun lights gave a gain of 2.99, 3.01 and 3.07 for the three channels, that
is, a Cycles sun of 3.02 W/m2 for an engine intensity of 3.0; that gain is in the reference's sun. The sky is the radiance the engine
draws in the window, so a ray that leaves through the window finds the same light in both. Errors are the mean absolute difference in
linear light over the picture outside the window (the window is the same pixels in every mode); the light is a mean of 0.036 there.

What each mode does with the sky and the sun's patch:

* Sun only: the patch, and nothing else.
* The engine as it is: the engine's own environment light, which it draws from its built-in sky and which does not depend on the
  room. It is the same in a room with no window.
* Ambient occlusion and screen-space GI: the same environment light, darkened in creases by AO; SSGI gathers bounce light from the
  frame's lit pixels, which here is the small patch.
* Zone capture: a `Zone` with `capture` over the room, captured once from its middle, read by direction with the box correction.
* Light probe grid: 7 by 4 by 8 probes over the room, baked in a context of its own with the environment off.
* Lightmaps: baked with the sun, the sky seen through the window and the room's own bounces; drawn with the sun and the
  environment off. 24 texels a metre, a radiance cube at every second texel.

| Mode | Error (linear) | Share of the light | Bake |
|---|---|---|---|
| Sun only | 0.0261 | 74 % | |
| The engine as it is | 0.0250 | 70 % | |
| Ambient occlusion | 0.0242 | 68 % | |
| Screen-space GI | 0.0242 | 68 % | |
| Zone capture | 0.0104 | 29 % | one capture, at load |
| Light probe grid, 1 bounce | 0.0148 | 42 % | 5 s |
| Light probe grid, 2 bounces | 0.0066 | 19 % | 12 s |
| Lightmaps, 1 bounce | 0.0153 | 43 % | 15 s |
| Lightmaps, 3 bounces | 0.0067 | 19 % | 39 s |
| Lightmaps, 3 bounces, 32 texel cubes (16 above) | 0.0049 | 14 % | 66 s |

At six places in the picture (luminance, linear):

| Place | Cycles | The engine as it is | Zone capture | Probe grid, 2 bounces | Lightmaps (3 bounces, 32 texel cubes) |
|---|---|---|---|---|---|
| Floor in the sun | 0.2065 | 0.2472 | 0.2139 | 0.2069 | 0.2122 |
| Floor in the shade, in front | 0.0168 | 0.0537 | 0.0201 | 0.0169 | 0.0150 |
| Floor in the sideboard's shadow | 0.0152 | 0.0537 | 0.0201 | 0.0160 | 0.0140 |
| Ceiling | 0.0364 | 0.0044 | 0.0374 | 0.0318 | 0.0418 |
| Back wall | 0.0185 | 0.0382 | 0.0198 | 0.0152 | 0.0163 |
| Blue chest, the face toward the camera | 0.0052 | 0.0110 | 0.0038 | 0.0016 | 0.0049 |

The engine as it is lights the shade three times too brightly and the ceiling eight times too dimly, because its sky lights what
faces up and the ceiling faces down; ambient occlusion and screen-space GI leave that where it is. The zone capture takes the
room's colour and its brightness from the room itself and gets the ceiling right, but it is one light for the whole room (the
floor in the shade and the floor in the sideboard's shadow both read 0.0201) and its tint is warm where Cycles' is blue. The probe grid
and the lightmaps both follow the gradient from the window across the ceiling and the back wall, the blue of the sky in the shade and the
red of the wall on the floor beside it. The lightmaps are within about 20 % at every place measured; the grid is within 20 % at five of the six,
and reads the blue chest's face at 0.0016 against 0.0052.

Looked at, the grid's and the lightmaps' rooms read as the path traced one and the engine's as a different light: the shade is blue and falls
off from the window, the ceiling is lit, the red wall tints the floor at its foot. The lightmaps' limits show too: the sun's patch has a stepped edge (a texel is 4 cm and the sun is baked), a
baked sun does not move, and a block of furniture that was moved would take its baked light with it.

**Findings** (engine):

* The bake drew a bright line along every edge of a room. A texel at the rim of a chart has its middle on the chart's edge, which is on the
  plane of the wall beside it, so half of the radiance cube captured from there looked out through that wall to the sky behind it
  (the edge texel on the back wall held 0.23 where the wall holds 0.008). Rim texels are now left out of the capture lattice and take their light
  from the samples around them (`lightmapbake.rim_texels`); the 3-bounce error went from 0.0076 to 0.0067.
* A radiance cube of 16 texels a face gives streaks and blotches in a 3-bounce room; 32 texels takes the error from 0.0067 to 0.0049
  for 27 s more on a 39 s bake.
* The light probe grid baked in this room was brighter than the room (1.5 times at one bounce, 2.4 at two) until the sun's shadow was drawn in
  the captures: see "The grid in a windowed room", under the light probe grid. The zone capture's error went from 0.0122 to 0.0104 with it.

In this room the two bakes are level. The probe grid at two bounces has an error of 0.0066 in 12 s, and the lightmaps 0.0067 in 39 s (0.0049
in 66 s with 32 texel cubes). The grid is a box of probes with no texture coordinates, a texture read a fragment and no atlas, and it lights what moves
through the room; the lightmaps need a chart layout, an image a surface and a bake of the room again where a wall moves. What the lightmaps can hold that the grid cannot
is detail finer than a probe (the grid here has a probe every 0.9 m); this room's six places measured do not show that difference, and a room with
such detail would be the one to compare them in. Either bake beats the engine's 0.0250 by
about four times, and the zone capture alone (29 %) is already nearer than the engine's own sky (70 %). A world whose interiors are windowed rooms, authored once and
lit by a sun that does not move, is what both are for; the forest, towns, racing and marble demos are mostly open and dynamic (see Choices).

Live, from the repository root on a display (`b` switches between the baked and unbaked room; the room is baked, about 75 s, before the
window opens):

```bash
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/sunroom_live.py
```

The pictures, the reference and the numbers (`sunroom_engine.py`, `sunroom_compare.py`, `sunroom_figures.py`), from the repository
root:

```bash
ENGINE="env -u WAYLAND_DISPLAY -u DISPLAY EGL_PLATFORM=surfaceless PYOPENGL_PLATFORM=egl OPENGLCONTEXT_TEST_WINDOWING=offscreen PYTHONPATH=openglcontext"
$ENGINE .venv/bin/python openglcontext/plans/lighting-decisions/sunroom_engine.py /tmp/sunroom
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/sunroom_compare.py calibrate /tmp/sunroom
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/sunroom_compare.py reference /tmp/sunroom
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/sunroom_compare.py compare /tmp/sunroom
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/sunroom_figures.py /tmp/sunroom openglcontext/plans/lighting-decisions/img
```

## A roofed hall lit from outside (the Parthenon's cella)

AO and screen-space GI were measured in rooms a lamp lights or the sun and sky fill. The hall here has no lamp: `parthenon_scene.py` reads
`parthenon/parthenon.gltf` without the two doorway spot lights and the zones it carries, gives every material a matte colour, leaves out the pool's
water and stands the model on a ground plane. The cella is 46 m by 21 m by 10 m under a ceiling, with a doorway 5.4 m wide at each end. The sun (intensity 3, 15 degrees
above the horizon) comes from the east and reaches the floor through the east doorway as a strip about 1.6 m wide from the door to 17 m inside; the
rest of the light is the sky seen through the two doorways and what the walls, columns and ceiling send back. The camera stands at (3, 6.5, 8.6) looking at
(17, 2, -1.5). The reference is Cycles at 2048 samples with 12 diffuse bounces. Errors are the mean absolute difference in linear light over the picture;
the reference holds a mean light of 0.017.

![The cella in Cycles and in each lighting mode, at four times the exposure the numbers are taken at](img/parthenon-modes.jpg)

| Mode | Error | Share of the reference's light | Mean light | Bake |
|---|---|---|---|---|
| sun only | 0.0107 | 62% | 0.007 | |
| the engine as it is (studio sky, full strength) | 0.0343 | 197% | 0.049 | |
| AO, radius 0.6 m | 0.0335 | 193% | 0.049 | |
| AO, radius 4 m | 0.0325 | 187% | 0.047 | |
| AO, radius 12 m | 0.0301 | 173% | 0.045 | |
| screen-space GI | 0.0342 | 197% | 0.049 | |
| a zone capturing each room from its middle | 0.0059 | 34% | 0.018 | |
| the zones with AO (1.5 m) | 0.0058 | 33% | 0.017 | |
| the zones with screen-space GI | 0.0058 | 33% | 0.017 | |
| probe grid, 2 bounces, probes 4 m apart (216) | 0.0061 | 35% | 0.012 | 10.5 s |
| the same without the environment light | 0.0069 | 40% | 0.011 | 8.5 s |
| probe grid, 4 bounces, probes 4 m apart | 0.0055 | 32% | 0.012 | 22 s |
| probe grid, 2 bounces, probes 2.5 m apart (720, 40 inside walls) | 0.0069 | 40% | 0.011 | 34 s |
| the 2.5 m grid with AO (1.5 m) | 0.0070 | 40% | 0.011 | 42 s |
| lightmaps, 3 bounces, 3 texels a metre (364 000 texels) | 0.0086 | 49% | 0.019 | 263 s |

A second view, from (16, 4.5, 6) at the statue (reference mean light 0.023): the engine as it is 0.0288, AO at 12 m 0.0237, screen-space GI 0.0284,
the zones 0.0055, the 2.5 m grid 0.0074, sun only 0.0120. `parthenon_engine.py --view=naos-statue` makes those pictures.

The cella is two rooms, the naos (x from -7.5 to 22.1 m) and the west chamber (-22.1 to -8.5 m), between side walls whose inner faces are at
z = ±9.53 m, under a ceiling at 11.6 m. Each room has a zone whose box is its walls, floor and ceiling; the grid spans both rooms 0.4 m inside the outer
walls, and the probes that fall inside the wall between the rooms are found buried by the bake and left out.

What the numbers and pictures show:

- The engine's own environment light puts the full studio sky into a roofed hall: 2.9 times the light Cycles finds. The environment light is read from the
  scene's sky and is not occluded by the roof.
- AO moves the picture 2 to 12 per cent, more at larger radii, and never closer than 173% of the true light. It samples the frame's depth within a radius
  projected on the screen; for a floor pixel the ceiling 10 m above is out of that neighbourhood in this view, so room-scale occlusion is not
  seen. At 12 m the floor shows an ordered dither. With the zones or the grid supplying the ambient light, AO changes the error by 0.0001.
- Screen-space GI changes the error by 0.0001. It gathers from the frame before, which is lit by the same sky.
- A zone that captures its room reaches 0.0059, with the mean light of the reference. It is one probe a room: the picture is evenly dim, and the light the
  sun strip sends to the floor beside it, to the column bases and to the walls is not there (the reference's floor is brighter beside the strip).
- The probe grid reaches 0.0055 to 0.0069 and has the strip's bounce on the floor and the lower walls, but holds two thirds of the reference's light
  (0.011 to 0.012 against 0.017). More bounces bring it nearer (0.0055 at four). Spacing makes little difference here, 4 m or 2.5 m.
- Lightmaps reach 0.0086 with the strip's bounce on the floor and the lower walls, after 263 s. Along the sides of the pool's curb, the figure shows thin sky-blue
  lines that Cycles does not have. The curb's faces are 0.18 m high, narrower than a texel (0.33 m): the one texel such a face owns has its sample on the
  face's edge, at the foot on the floor for a vertical face, and what is baked there is bluer than the face is in the reference: in a 12 m room with a
  0.2 m curb the engine's curb is blue-white and Cycles' is white. The cause of the colour is not established and nothing is changed for it.

Engine defects this room found, and what changed:

- A probe inside a wall saw the sky behind it through the wall's back faces and lit the foot of the wall blue. The first grid here spanned the side
  walls and the wall between the rooms, and read 0.0209 at 4 m spacing, 120 per cent of the light. A bake now finds the probes inside a solid and leaves them
  out (`docs/probegrid.rst`, `probegrid.buried_probes`).
- A zone's box whose face the floor lies on decided its floor by rounding (the floor read the scene's sky, or each fragment chose by chance). A zone
  with no blend has a hard edge 2 mm outside its shape (`zones.EDGE`).
- The sun's shadows crawled and jumped as the camera walked: each cascade's texel size followed the slice's extent, and its texels were snapped in a
  frame that moved with the camera. A cascade is now a square about the slice's smallest sphere on a texel grid fixed in the world (`docs/shadows.rst`).
  Seen from above as the camera steps 9 cm, with the picture's shift taken out, the old fit changed 340 to 1000 pixels of the floor at each of five
  steps; the new one changes 0 to 25 at four of them and 520 at the fifth. The square about a sphere has fewer texels to the metre than the tight box:
  four demo scripts' reference images (the fox of `character_*.py`) moved past their 2 per cent tolerance, the fox's shadow a little softer, and were
  made again.
- The engine chooses the number of cascades by the frame rate: one, a second above 90 frames a second, back to one below 60. The cella with every
  screen-space pass on at 3840 by 2056 draws at about 13 frames a second, so it has one cascade over the whole view, out to the far edge of the ground,
  with texels more than a decimetre wide; the porch columns' shadows on the floor are then blurred and loose at their bases. The live
  window pins four cascades within 60 m (`shadowCascades`, `shadowDistance`). The rule that picks the count is unchanged.

```bash
ENGINE="env -u WAYLAND_DISPLAY -u DISPLAY EGL_PLATFORM=surfaceless PYOPENGL_PLATFORM=egl OPENGLCONTEXT_TEST_WINDOWING=offscreen PYTHONPATH=openglcontext"
$ENGINE .venv/bin/python openglcontext/plans/lighting-decisions/parthenon_engine.py /tmp/parthenon          # every mode; the lightmaps take 4 minutes
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/parthenon_compare.py calibrate /tmp/parthenon
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/parthenon_compare.py reference /tmp/parthenon
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/parthenon_compare.py compare /tmp/parthenon
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/parthenon_figures.py /tmp/parthenon openglcontext/plans/lighting-decisions/img
```

Live, with every pass the G-buffer feeds switched on and a key for each (`--grid` bakes the 2.5 m probe grid first, about 30 s):
`PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/parthenon_live.py --grid`. The model as it ships, with its doorway
lamps, zones, textures and pool, under the same options:
`OPENGLCONTEXT_TAA=taa OPENGLCONTEXT_AO=gtao OPENGLCONTEXT_AO_RADIUS=1.5 OPENGLCONTEXT_SSR=1 OPENGLCONTEXT_SSGI=1 OPENGLCONTEXT_SHADOW_CASCADES=4 OPENGLCONTEXT_SHADOW_DISTANCE=80 .venv/bin/oglc-view parthenon/parthenon.gltf --camera 5-naos-entering`.

## What each part adds to the code around it

| Part | Own files | Shared files it reaches into, by lines | Needs |
|---|---|---|---|
| G-buffer and motion | 20 | `webgpupass.py` 35, `pbr.frag` 33, `flateffects.py` 31, `bloom.py` 17, `pbrpass.py` 13 | the lit pass writes it; every other draw class has to write or mask it |
| TAA and TAAU | 23 | `flateffects.py` 26, `contextdefinition.py` 16, `webgpupass.py` 6, `renderoptions.py` 5 | motion, the frame history, a jittered projection, a render target of its own |
| Ambient occlusion | 10 | `flateffects.py` 12, `contextdefinition.py` 10, `webgpupass.py` 10 | the G-buffer |
| Screen-space reflections | 16 | `flateffects.py` 10, `webgpupass.py` 8, `contextdefinition.py` 7 | the G-buffer, the frame history |
| Screen-space GI | 10 | `flateffects.py` 8, `webgpupass.py` 7, `contextdefinition.py` 4 | the G-buffer, the frame history |
| Light probe grid | 18 | `pbrpass.py` 34, `contextdefinition.py` 6, `pbr.frag` 6 | nothing |
| Lightmaps | 28 | `pbr.frag` 28, `pbrpass.py` 22, `physicalmaterial.py` 21, `materials.py` 13, `shapedraw.py` 11 | nothing |

`pbr.frag` is 1659 lines. It carries 5 G-buffer blocks, 9 lightmap sites, 4 probe grid sites and 8 occlusion sites; a change to
the option set recompiles the lit programs. The frame orchestration (`flateffects.py` for GL, `webgpupass.py` for WebGPU)
carries every screen-space option's branches, so a new frame-level feature changes both. The G-buffer, AO, reflection and
bounce options also need seven or more draw buffers, which the GLES backend refuses below.

## Choices

These are the options as I see them, so they can be argued with. None is done.

| Part | Keep as an option | Keep and cap | Remove |
|---|---|---|---|
| G-buffer and motion | needed while any of the next four stays | | goes only with all of them |
| TAA and TAAU | upscaling at 0.667 as the supported setting | drop native `taa` (+41% for 2.9 dB) and keep `taau` only | |
| Ambient occlusion | as it is | limit to non-metals | no measured gain in the lamp room; the noise and dither on metal are defects |
| Screen-space reflections | flat floors | limit to a roughness band and to flat surfaces | |
| Screen-space GI | | | 6 per cent of the bounce for +12.8 ms and 722 lines with WebGPU copies; no demo uses it |
| Light probe grid | as it is | | |
| Lightmaps | an editor-side tool for static interiors | a cap on the bake (texel density, cube spacing) with a time estimate | whole path, if no shipped content wants a static baked room |

Questions that would change the picture and that I cannot answer from here:

- Which shipped demos have reflective floors, interiors, or moving objects among static ones? The forest, towns, racing,
  FPS and marble demos are mostly open and dynamic, which is where lightmaps do least and a probe grid or reflections may do most.
- Is the Python-bound frame the real limit? If it is, the GPU savings of upscaling matter less than they look here.
- Would a cheaper static light (a per-room ambient colour, or the zone captures the engine already has) close enough of the
  glow room's gap to make the bake unnecessary? The engine as it is has an error of 0.1661 there against 0.0129 for the lightmaps,
  and a per-zone ambient is not measured.

## Reproducing it

From the repository root, with the workspace virtualenv and a GPU:

```
# the rooms, the path-traced reference, and the comparison (scene: cornell, glow, probes)
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/cornell_engine.py /tmp/ld --scene glow
blender --background --python openglcontext/plans/lighting-decisions/cornell_reference.py -- /tmp/ld/glow
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/cornell_compare.py /tmp/ld/glow

# the hall: pictures (and the supersampled reference), then frame times (hold the GPU lock for these)
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/lab_hall.py stills /tmp/hall
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/hall_compare.py /tmp/hall
flock /tmp/gpu.lock env PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/lab_hall.py timing

# Sponza: SPONZA is the downloaded model, BAKED the same model after oglc-bake-lightmaps
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/sponza_compare.py SPONZA BAKED /tmp/sponza

# the figures of this document
PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/make_figures.py /tmp openglcontext/plans/lighting-decisions/img
```

The code-size table counts non-blank lines in the files each part owns (source, shaders, the tests named for it, its own
documentation) and, separately, the lines in other files that mention it. Tests that exercise several parts at once are not
attributed. The default-settings walk is `tools/walkthrough.py openglcontext-towns/samples/tiles-breton --size 3840x2160` with
`PYTHONPATH` set to each engine in turn.
