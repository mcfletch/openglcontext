# OpenGLContext - Agent Guidelines

## Project Overview

OpenGLContext is a Python OpenGL framework providing a scenegraph-based rendering system with VRML97 compatibility. It supports both legacy fixed-function OpenGL (compatibility profile) and modern shader-based rendering (core profile).

## Development environment: real OpenGL IS available

This is a **Wayland** dev container with **hardware-accelerated OpenGL** (`WAYLAND_DISPLAY` set).
Real GL runs here — render, benchmark, and reproduce visual bugs directly via the **GLFW default
context** (backend `glfw`; a hidden window with `glfw.window_hint(glfw.VISIBLE, glfw.FALSE)` works).
The `egl` backend renders with no window at all, and `LIBGL_ALWAYS_SOFTWARE=1` gives llvmpipe where
a run wants a deterministic rasteriser. Do **not** claim the sandbox is headless or that GL can't run.

**Ask which GPU this is rather than assuming** — the container has been rebuilt on different
hardware, and faults are commonly specific to one vendor's driver. We also run on software
renderers that have their own faults:

```bash
/workspaces/OpenGL-dev/.venv/bin/python -c \
  "from OpenGLContext.testing.glcontext import describe_gl; print(describe_gl())"
```

## User Documentation

User documentation is in the `docs/` directory as reStructuredText, built into
a site by Sphinx. When asked to "update the docs" or "update the
documentation", update the pages in `docs/`, not this file (AGENTS.md).

Key documentation files:

- `docs/index.rst` - Main landing page, and the toctrees every page hangs from
- `docs/documentation.rst` - Documentation index, annotated
- `docs/structure.rst` - Structural overview: the packages, and the page that describes each
- `docs/backends.rst` - The windowing backends, what each runs on, the methods every one provides, and context teardown
- `docs/profiles.rst` - Core vs. compatibility contexts, and declaring the one a program needs
- `docs/loading.rst` - Loading each format from Python, and the background load pool
- `docs/capturing.rst` - Screenshots, settled still captures, and video recording
- `docs/samples/nodes/` - A sample world for each node (`<Node>.x3d` by hand, `<Node>.wrl`
  converted from it by `python -m docbuild.nodesamples --write`), with its reference
  render in `tests/reference_images/x3d_samples`; `docs/x3d.rst#x3d-node-samples`
- `docs/tutorials/` - The code walkthroughs, a directory per path, written from
  `tests/tutorials/<path>/*.py`
  A path opens with `tests/tutorials/<path>/index.rst` where that file exists
  (background for the reader, in place of the generated description); the list
  of the path's tutorials follows it unless it makes a `toctree` of its own

Two directories beside them are **generated and not in version control**:
`docs/tutorials/**/*.rst` from the `'''`-string commentary in `tests/tutorials`, and
`docs/api/` -- a page per module of the engine, of the packages it is built
from and of the ones built on it. `python build-docs.py` writes both and runs
Sphinx; `--stage DIR` puts a copy somewhere to look at and `--publish` puts it
on `gh-pages`. The module pages need PyOpenGL's `directdocs` package, which is
in the PyOpenGL *repository*: `DIRECTDOCS=../pyopengl` or `--directdocs` says
where. `docbuild/` holds this project's half of it. The class of a scenegraph
node opens with its *Documentation* link (the node's entry in X3D's
specification, read into `docbuild/x3dspec.json` by
`python -m docbuild.x3dreference --refresh`) and its *Fields and events*,
inherited ones included (`docbuild/x3dreference.py`), and ends with *Where this node is used*: the files in the workspace's projects
(Python importing the node from the engine, X3D XML, ClassicVRML and VRML97)
that instantiate it, found by `docbuild/nodeusage.py`; the engine's own
packages, `tests/unit` and `website` are not read.

## Project Plans

Project plans are stored in the `plans/` directory. The main index is [plans/PROJECT-PLAN.md](plans/PROJECT-PLAN.md), which contains a summary table of all plans with their status and links to individual plan documents.

When creating new plans:

1. Create a separate markdown file in `plans/` for detailed planning (e.g., `plans/FEATURE-NAME.md`)
2. Add an entry to the summary table in `plans/PROJECT-PLAN.md` with:
   - Link to the plan file
   - Current status (Planned, In Progress, Complete, etc.)
   - Brief description
3. Keep individual plan files focused on a single feature or initiative




## Directory Structure

Every sub-package of `OpenGLContext/`. **Keep this list complete**: it is how a
change finds the package it belongs in, and a package missing from it is a
package whose code ends up somewhere else.

```text
OpenGLContext/
├── audio/            # Spatial audio nodes + the per-context engine -- docs/audio.rst
│   ├── acoustics.py  # X3D's AcousticProperties: surfaces between a sound and
│   │                 # the listener, and the room's reverb -- no GL -- docs/x3d.rst
│   ├── manager.py    # Audio: sounds played by call (play, load, volume,
│   │                 # muffle) from any thread, started on the render thread
│   │                 # -- no GL -- docs/audio.rst#audio-play
│   ├── sounds.py     # Clips made in code (tones, impacts, rumbles) and how
│   │                 # far a sound carries (positional) -- no GL -- docs/audio.rst#audio-synth
│   ├── x3dgraph.py   # A scene's X3D sound nodes as one engine's processing
│   │                 # graph, kept in step once a frame -- no GL
│   └── vehicle.py    # A road vehicle's motor, tyres, wind and impacts as
│                     # scene nodes -- docs/audio.rst#audio-vehicle
├── backends/         # The graphics APIs, one package each, registered in render/api.py
│   │                 # -- docs/renderapi.rst, docs/adding-a-graphics-api.rst
│   ├── common/       # Pure Python the backends share; no API import: the draws
│   │                 # recorded into a device's render pass (passdraws.py), shader
│   │                 # text parsing, draw-buffer and pixel arithmetic, depth
│   │                 # probe shaders, the driver's limit names, uniform ring
│   │                 # arithmetic, the buffer, texture, sampler, vertex array
│   │                 # and program objects, the draw verbs and meshes, the render
│   │                 # targets, fences and timer queries, and the pipeline state
│   │                 # cache, over a binding the backend hands in; the programs
│   │                 # linked, kept as the driver's binaries (programbinaries.py
│   │                 # -- docs/diskcache.rst#program-binaries); and
│   │                 # FamilyBackend (family.py), which the gl and gles backend
│   │                 # objects subclass
│   ├── gl/           # Desktop OpenGL; imports OpenGL.GL: driver reading, the
│   │   │             # text step, compile, immediate calls, depth probe,
│   │   │             # uniform buffers and block binding, extension lists and
│   │   │             # the fixed-function state tables of debug/state.py
│   │   └── compat/   # The fixed-function pipeline (the compatibility profile):
│   │                 # the verbs of render/compat.py over matrix stacks, state,
│   │                 # lights, texture environment, immediate mode, client
│   │                 # arrays, display lists and raster text. The only place
│   │                 # that calls a fixed-function entry point; no other
│   │                 # backend has it -- docs/renderapi.rst#render-compat
│   ├── gles/         # OpenGL ES 3; imports OpenGL.GLES3 only: the same, with
│   │                 # ShaderDialect, the ES compile and the ES forms of each call
│   ├── vulkan/       # Vulkan 1.3 through OpenGL.vk: device.py (render/device.py's
│   │                 # Device), memory.py (resources in shared blocks, no API),
│   │                 # submission.py (frames in flight and uploads), commands.py (a frame's
│   │                 # commands as calls or as a tape, and the passes kept), surface.py
│   │                 # (the swapchain), acceleration.py (ray scenes), shaders.py (WGSL and GLSL to SPIR-V, with naga and
│   │                 # glslang), formats.py (the enums as Vulkan's) -- docs/vulkan.rst
│   ├── windowing/    # The windowing libraries PyOpenGL binds, a module each
│   │                 # (EGL, GLX, WGL, CGL, GLUT, Tk): window systems and
│   │                 # swapcontrol import them here and name no OpenGL package
│   └── webgpu/       # The WebGPU backend object; targets.py begins a render pass, and pipelines.py
│                     # makes the device's PipelineDescription from a PipelineState
├── bin/              # The console commands (see [project.scripts]) -- docs/viewer.rst
│   ├── lighting_lab.py  # oglc-lighting-lab: the hall with a polished floor and metal spheres
│   │                 # and keys for the screen-space lighting options -- docs/lighting-pipeline.rst#lighting-lab
│   ├── forecourt.py  # oglc-forecourt: a petrol forecourt at dusk under a neon strip, a lit
│   │                 # sign and 120 coloured bulbs -- docs/vulkan.rst#vulkan-forecourt
│   ├── fog_demo.py   # oglc-fog-demo: the hall at dusk in a haze with window shafts and spots
│   │                 # -- docs/vulkan.rst#vulkan-volumetric-fog
│   ├── weather_demo.py  # oglc-weather-demo: a street and forecourt at dusk that goes
│   │                 # from dry to wet to a storm with keys 1 to 4 -- docs/weather.rst#weather-demo
│   ├── harbour.py    # The canal oglc-water-demo is set in: quays, houses,
│   │                 # a bridge, lamps and a boat with a lofted hull; scenery,
│   │                 # not a command -- docs/water.rst#water-demo-traced
│   ├── gi_demo.py    # oglc-gi-demo: a neon-lit alley at night and keys for traced
│   │                 # global illumination, reflections and bloom -- docs/vulkan.rst#gi-demo
│   ├── gi_alley.py   # The alley oglc-gi-demo lights with its glowing surfaces; scenery,
│   │                 # not a command
│   ├── mirrorhall.py # The room oglc-mirrors hangs its mirrors in; scenery,
│   │                 # not a command
│   ├── x3d_geospatial_demo.py  # The valley tests/tutorials/world/x3d_geospatial.py opens,
│   │                 # as an X3D Geospatial document; scenery, not a command
│   ├── x3d_sound_stress.py  # oglc-x3d-sound-stress: a document of many
│   │                 # sounds, and the frame and block time playing it costs
│   │                 # -- docs/audio.rst#audio-stress
│   ├── water_demo.py # oglc-water-demo: a canal at dusk with traced water
│   │                 # -- docs/water.rst#water-demo-traced
│   ├── cloth_demo.py # oglc-cloth: a banner, a drape and a sheet -- docs/physics.rst#physics-softbodies
│   ├── ragdoll_demo.py  # oglc-ragdoll: a figure knocked down and stood up
│   └── gait.py       # oglc-gait: the ground speed and foot landings of a
│                     # model's locomotion clips -- docs/characters.rst#characters-gait-measure
├── character/        # Rigged characters: rig, clips, mixer, crowds -- docs/characters.rst
│   ├── locomotion.py # ClipMap (roles to clips), Locomotion: a character's
│   │                 # speed and state as clips, rates and footsteps -- no GL
│   │                 # -- docs/characters.rst#characters-locomotion
│   ├── gaitmeasure.py  # A clip's ground speed and foot landings, measured
│   │                 # from its pose -- no GL -- docs/characters.rst#characters-gait-measure
│   ├── facing.py     # Heading, ground tilt and lean of a character's node,
│   │                 # and the fit of a model to its capsule -- no GL
│   │                 # -- docs/characters.rst#characters-facing
│   ├── wander.py     # Crowds that walk about on their own: headings, strides,
│   │                 # run_share between the walk and the run -- no GL
│   ├── gpuskeleton.py   # SkeletonCompute (what a crowd asks of the GPU's skeleton
│   │                 # arithmetic), GPUSkeleton (GLSL compute) and skeleton_for
│   │                 # -- docs/characters.rst
│   ├── webgpuskeleton.py  # WebGPUSkeleton: the same on a WebGPU or Vulkan device, with
│   │                 # shaders/slang/skeleton_*.slang and pose_blend.slang -- docs/renderapi.rst#webgpu-skinning
│   ├── routes.py     # Route (a line on the ground) and Walkers (figures along routes:
│   │                 # lanes, gaps, turns at the ends, foot speed = ground speed)
│   │                 # -- no GL -- docs/characters.rst#characters-population
│   ├── animationlod.py  # ViewCone, AnimationLOD (poses a second by distance and view)
│   │                 # and PoseSchedule (which figures are due, with a budget) -- no GL
│   ├── population.py # Population: figures standing, sitting, walking and riding, one
│   │                 # crowd per build, posed only where the level of detail says
│   │                 # -- docs/characters.rst#characters-population
│   ├── proclips.py   # Clips made in code: constant_pose and swing -- no GL
│   ├── crowdbodies.py  # A crowd's figures as bodies in the physics world: held
│   │                 # apart, and the one that walked into another turns away
│   │                 # -- no GL -- docs/characters.rst#characters-crowd-contacts
│   ├── ragdoll.py    # RagdollRig (a rig's bones as a ragdoll, sized from the skin),
│   │                 # RagdollFigure (animation to targets, bones to skins) and
│   │                 # CharacterRagdoll (a character's fall and get-up)
│   │                 # -- docs/characters.rst#characters-ragdoll
│   └── hanim.py      # X3D HAnim's arithmetic: names and levels, skin weights,
│                     # BVH channels, poses, limits -- no GL -- docs/characters.rst#characters-hanim
├── contentpacks/     # Data an application fetches rather than ships: the
│                     # registry, the store, safe extraction and the polled
│                     # download job -- docs/contentpacks.rst
│   ├── application.py  # One application's packs: its registry, its store,
│   │                 # the first-run fetch and where its art is now
│   ├── publish.py    # The release command every release-assets.py runs
│   ├── vehicles.py   # The cars of the installed vehicle packs
│   │                 # -- docs/contentpacks.rst#contentpacks-vehicles
│   └── bundletags.py # The annotated git tag of each archive a release
│                     # builds, named content-<archive>-v<N> -- docs/contentpacks.rst#bundle-tags
├── packs.json        # The engine's content packs: the bust-gallery world and
│                     # the CC0 textures (written by release-assets.py), and
│                     # the glTF research scenes' release (kept as written),
│                     # each with its URL, digest and terms; read by
│                     # oglc-view --pack KEY[#member] -- docs/contentpacks.rst#engine-packs
├── debug/            # Developer aids: buffer dumps, GL state, leak counts, and passlog.py, the
│                     # passes a device records for each frame -- docs/guide/performance.rst
├── demos/            # A view inside a Tk or wx application -- docs/embedding.rst
│                     # (the Qt one is in the openglcontext-qt distribution)
├── edit/             # Editor toolkit: tool modes, plan/orbit views, handles -- docs/editing.rst
│   ├── gizmo.py      # The tri-axis handle; a drag held to one axis
│   └── controlnet.py # A NURBS node's control points, as pickable markers
├── events/           # Cross-backend event generation and dispatch -- docs/eventmodel.rst
│   ├── loadwait.py   # How long a bounded run waits for loads before it
│   │                 # counts frames -- no GL
│   ├── framestep.py  # A simulation's time step each frame, from the clock:
│   │                 # the longest step and a frame cap; TickBlend, where a
│   │                 # frame is drawn between a free-running world's last two
│   │                 # snapshots -- no GL
│   ├── animations.py # What Context.animate steps once a frame and
│   │                 # Context.after calls later -- no GL -- docs/eventmodel.rst
│   ├── renderqueue.py  # Calls background threads queue to be made on the
│   │                 # render thread before OnIdle -- docs/loading.rst#render-queue
│   ├── handoff.py    # Inbox (commands from any thread to a service's worker)
│   │                 # and Updates (the worker's scene changes, applied once a
│   │                 # frame) -- no GL -- docs/eventmodel.rst
│   └── wheel.py      # Rotation reports into whole notches, for the backends
│                     # whose toolkit states a detent size
├── loaders/          # File formats into the scenegraph -- docs/loading.rst, gltf.rst, vrml97.rst
│   ├── background.py # The pool a url field hands its fetch to, and the rule
│   │                 # that its imports are made by the submitting thread
│   ├── sceneloader.py  # SceneLoader, the loader package's front door and
│   │                 # the one every Context holds: a path, URL or bytes read
│   │                 # on a worker, delivered on the render thread
│   │                 # -- docs/loading.rst#scene-loader
│   ├── readers.py    # SceneReader: what a format provides to the loader;
│   │                 # registered under plugins.Adapter
│   ├── formats.py    # Which registered adapter opens a source: by content
│   │                 # type, name or content
│   ├── documentvalues.py  # A document's values, checked: JSONObject, a
│   │                 # default or a bound and one report, or DocumentError
│   │                 # for a part the document cannot be read without
│   ├── textureimages.py  # Cube maps and volumes from DDS, KTX, NRRD and
│   │                 # laid-out pictures -- no GL -- docs/x3d.rst
│   ├── basisu.py     # Basis Universal KTX 2 and .basis files through the
│   │                 # optional opengl_basisu: the image, and the formats
│   │                 # to upload it in -- no GL -- docs/gltf.rst#gltf-basisu
│   ├── panorama.py   # Environment panoramas: which sources are (.hdr, .pic,
│   │                 # .exr) and one decode for all of them -- docs/pbr.rst
│   ├── hdr.py        # Radiance .hdr read and written (save_hdr) -- no GL
│   ├── panoramasun.py  # A panorama's sun as a directional light and the
│   │                 # sky without it (split_sun) -- no GL -- docs/pbr.rst#pbr-panorama-sun
│   ├── probegridfile.py  # The baked light-probe grid file, irradiance or
│   │                 # visibility records as half floats -- no GL
│   │                 # -- docs/probegrid.rst#probegrid-file
│   ├── notices.py    # A file's copyright and licence notices, as Notice
│   │                 # records a loader fills -- docs/viewer.rst#viewer-notices
│   ├── resolver.py   # Where a document's references may lead; ContainedPath
│   │                 # and CheckedURL, and the openers that take only them
│   │                 # -- docs/untrusted.rst
│   ├── x3d.py        # X3D in every encoding, read by vrml.x3d into the
│   │                 # engine's nodes (prototypes()) -- docs/loading.rst
│   ├── archives.py   # A model in a zip or tar: unpacked whole, once, then read
│   │                 # by the reader its name chooses -- docs/loading.rst#loading-archives
│   ├── meshfiles.py  # STL, PLY (and splat PLY) and OFF, one mesh each
│   │                 # -- docs/loading.rst#loading-meshfiles
│   ├── obj.py        # Wavefront OBJ into the scenegraph: a Transform per part,
│   │                 # a Shape per material -- docs/loading.rst#loading-obj
│   ├── objfile.py    # OBJ text into triangle, line and point arrays: relative
│   │                 # indices, polygon triangulation, smoothing groups,
│   │                 # vertex colours -- no scenegraph, no GL
│   ├── mtlfile.py    # MTL libraries into MtlMaterial records, the PBR
│   │                 # extensions and map options included -- no GL
│   ├── objmaterials.py  # MtlMaterial as a PhysicalMaterial, and where the
│   │                 # libraries and textures are found beside the model
│   ├── objimages.py  # The picture arithmetic a material's maps need:
│   │                 # channel packing, bump to normal map, alpha merge
│   ├── gltf/         # glTF 2.0 / GLB
│   │   ├── animationwriter.py  # Animation and AnimationChannel for the
│   │   │             # writer, and spin, swing, bob, pulse, flicker, scroll
│   │   │             # -- docs/baking.rst#writing-animation
│   │   ├── lod.py    # MSFT_lod: a node's coarser levels, and when each is
│   │   │             # worth drawing -- docs/gltf.rst#lod. Making them is
│   │   │             # openglcontext-editor's job, not the engine's
│   │   ├── lodasset.py  # A chain read one level at a time, sidecars
│   │   │             # opened only when asked -- docs/baking.rst#writing-lod
│   │   ├── splats.py # KHR_gaussian_splatting primitives read as, and
│   │   │             # written from, GaussianSplats nodes -- docs/gltf.rst
│   │   ├── meshopt.py   # KHR_/EXT_meshopt_compression: buffer views
│   │   │             # decoded in NumPy -- docs/gltf.rst
│   │   ├── pool.py   # MaterialPool: the appearances the documents of one
│   │   │             # dataset share, by what makes two materials draw alike
│   │   │             # -- docs/gltf.rst#gltf-material-pool
│   │   ├── variants.py  # KHR_materials_variants: GLTFScene.select_variant
│   │   │             # -- docs/gltf.rst#gltf-variants
│   │   ├── vehicle.py   # A car in a glTF: its vehicle extensions as engine
│   │   │             # tuning and wheels, and its wheels, steering wheel,
│   │   │             # needles and lamps posed -- no GL -- docs/gltf.rst#gltf-vehicles
│   │   └── notices.py   # asset.copyright, exporter extras and
│   │                 # KHR_xmp_json_ld packets, as Notice records
│   └── tiles3d/      # Streamed OGC 3D Tiles -- docs/tiles3d.rst
│                     # (reader.py: the SceneReader registered for it;
│                     # generated.py: a tileset whose tiles a generator makes
│                     # as the camera nears them -- docs/tiles3d.rst#tiles3d-generated;
│                     # tileprocess.py: worker processes that make them --
│                     # docs/tiles3d.rst#tiles3d-processes)
├── move/             # Camera, movement modes, walking -- docs/navigation.rst
│   ├── thirdperson.py  # context.follow: FollowMode (keys relative to the
│   │                 # camera), the camera behind a character and out of walls
│   │                 # -- docs/navigation.rst#navigation-follow
│   ├── firstperson.py  # context.follow(view='eyes'): the camera at a
│   │                 # character's eyes, walked by the walk and fly modes
│   │                 # -- docs/navigation.rst#navigation-eyes
│   ├── navigationdefinition.py  # Navigation, Views, ViewDefinition: the
│   │                 # modes and views a definition declares -- no GL
│   ├── navigationinfo.py  # A scene's bound NavigationInfo: its headlight
│   │                 # and the movement mode its type asks for -- no GL
│   ├── orbit.py      # The examine gestures: orbit, dolly, pan -- no GL, no events
│   ├── followcam.py  # FollowCamera: look-ahead, damped following, an arm that
│   │                 # keeps out of the scenery -- no GL -- docs/navigation.rst#navigation-follow
│   ├── pathmover.py  # PathMover: the velocity that runs a character along a
│   │                 # RoadCourse and hops between its lanes -- no GL
│   │                 # -- docs/navigation.rst#navigation-pathmover
│   └── terrainfollow.py  # A WALK document's viewer kept on the ground under
│                     # gravity -- no GL -- docs/x3d.rst
├── multiview/        # Several views of one scene -- docs/multiview.rst
│   ├── views.py      # View, ViewStyle, ViewLayout: what is drawn where, and
│   │                 # which view an event belongs to -- no GL
│   ├── strategy.py   # How a frame reaches every view: vertex-stage routing,
│   │                 # a geometry stage, or the scene drawn once per view
│   ├── cameras.py    # OrthoView: a view along one axis at a scale
│   ├── viewpoints.py # The scene's cameras (VRML97 Viewpoints, glTF cameras)
│   │                 # as the render pass finds them, and a view looking
│   │                 # through one
│   ├── navigation.py # What the pointer does in one view: the gestures its
│   │                 # camera offers, and the bindings that raise them
│   ├── gestures.py   # Reading the pointer, and asking the view it is in
│   ├── grid.py       # The grid a view is measured against: how closely it
│   │                 # is ruled, and where its lines are
│   ├── viewset.py    # Several arrangements of one set of views, by name
│   ├── mixin.py      # Context's views, built from navigation.views, over
│   │                 # the camera it already had -- docs/multiview.rst
│   ├── quad.py       # Three orthographic views around a perspective one
│   └── layers.py     # X3D's layer stack as a frame draws it: which layers, in
│                     # what order, each part's rectangle and camera, and the
│                     # layer a pick is resolved through -- no GL -- docs/x3d.rst#x3d-layers
├── nav/              # Navigation mesh generated from a collision mesh
├── packaging/        # Shipping an application: /opt environments, .deb -- docs/packaging.rst
├── passes/           # Rendering passes -- docs/renderpasses.rst, flat.rst, pbr.rst
│   ├── _flat.py      # What both flat passes share; not instantiated directly
│   ├── flatcore.py   # What a core-profile pass reads from the context; the base of PBRPass
│   ├── flatcompat.py # Compatibility-profile pass (fixed function)
│   ├── renderpass.py # Chooses between the two and caches the choice
│   ├── disposal.py   # The chain that deletes a pass's GL objects on a scene
│   │                 # swap or a context's teardown -- docs/renderpasses.rst
│   ├── framestate.py # What one frame shares among its stages (the walk of
│   │                 # the scene), dropped when the frame ends
│   ├── frameblocks.py # Writes the shared uniform blocks of a frame: fog, clip
│   │                 # planes, lights, the OIT flag and the view route -- docs/renderapi.rst
│   ├── glstate.py    # The program and scissor box set for a block and put
│   │                 # back however it ends; pipeline state is render/state.py
│   │                 # and a framebuffer is a pass on a render/targets.py
│   │                 # target -- docs/renderpasses.rst
│   ├── drawrecords.py # The modelview and normal matrices of a run of draws, made
│   │                 # for all of them in NumPy and read by row -- no GL -- docs/renderapi.rst
│   ├── drawruns.py   # Neighbouring pooled meshes drawn with one multi-draw call: which
│   │                 # rows form a run, and the texel buffer of each draw's matrices and
│   │                 # material index -- docs/renderpasses.rst#draw-runs
│   ├── instanceruns.py # Neighbouring instanced groups drawn with one multi-draw indirect
│   │                 # call: which groups are a run, their commands, their buffers
│   │                 # -- docs/renderpasses.rst#instance-runs
│   ├── depthruns.py  # Shadow casters in a mesh pool drawn with one multi-draw call a
│   │                 # pool, their light-space modelviews read from the draw records
│   │                 # -- docs/renderpasses.rst#depth-runs
│   ├── pbrpass.py    # Metallic/roughness uber-shader -- docs/ubershader.rst
│   ├── shaderfeatures.py # Which optional parts of the PBR program a
│   │                 # material needs, no GL -- docs/ubershader.rst
│   ├── shapestate.py # What a shape is drawn with, kept on its holder until a
│   │                 # field it was made from is set; every backend's passes
│   │                 # read it, no GL -- docs/renderpasses.rst#shape-state
│   ├── priming.py    # A subtree's shape states, needs, volumes and matrices
│   │                 # made from a loader thread before the first frame draws
│   │                 # it, no GL -- docs/renderpasses.rst#tile-priming
│   ├── shapedraw.py  # A shape's draw in the lit pass, kept while nothing it
│   │                 # was made from changes, and drawn by comparing it with
│   │                 # the draw before -- docs/renderpasses.rst#shape-records
│   ├── selfdraw.py   # The draw of a shape whose geometry draws itself (points,
│   │                 # lines): resolved once, replayed while nothing it was
│   │                 # made from changes -- docs/renderpasses.rst#shape-records
│   ├── textdraw.py   # A Text node drawn from a record: its layout and quads kept
│   │                 # until the text, style or size on screen changes
│   │                 # -- docs/renderpasses.rst#shape-records
│   ├── temporalvisibility.py # Which static shapes the frames before showed
│   │                 # nothing of, and the ring of occlusion queries that
│   │                 # answers it -- no API import -- docs/renderpasses.rst#temporal-visibility
│   ├── temporalpass.py # The flat pass's side of it: the shapes left out of a
│   │                 # view's colour draw and those drawn inside a query
│   ├── pathanswers.py # What a pass works out for a path, found by the path's
│   │                 # identity and held weakly -- no GL
│   ├── walklooks.py  # What each path of a walk is drawn with (appearance group,
│   │                 # blend or depth state, lit program parts), asked of the
│   │                 # shapes a frame draws and kept as columns of the walk
│   │                 # -- no GL -- docs/renderpasses.rst
│   ├── shadowcascades.py # How many cascades a directional light has in a frame,
│   │                 # from the frame rate; the GL and WebGPU passes count with
│   │                 # it -- no GL
│   ├── variantdraw.py # An opaque run drawn with a lit program for each
│   │                 # set of parts: which, the order, the switch -- docs/ubershader.rst
│   ├── ibl.py        # Image-based lighting probe
│   ├── texturelayerpass.py  # A texture layer chain's units and uniforms
│   ├── generatedtextures.py # GeneratedCubeMapTexture and RenderedTexture
│   │                 # drawn before the views; when, from where -- docs/x3d.rst
│   ├── projectorpass.py     # The frame's texture projectors and their pictures
│   ├── lightscope.py # Which lights light a draw: X3D/VRML97 light scope as
│   │                 # a per-draw lightsOff mask -- no GL -- docs/x3d.rst
│   ├── lightclusters.py # More lights than the shader has slots: the point and spot
│   │                 # lights listed by the cells of a grid over the world -- no GL
│   │                 # -- docs/pbr.rst#many-lights
│   ├── lightchoice.py # Which of many lights take the slots (the most important
│   │                 # to the camera past the limit), the groups the rest are
│   │                 # switched off in, and LightRows, the listed lights as
│   │                 # arrays rewritten by row -- no GL
│   ├── lighttable.py # A scene's lights kept from frame to frame: the LightSet
│   │                 # with each light's values, rewritten by row where a value
│   │                 # field is set or a light moves -- no GL
│   │                 # -- docs/renderpasses.rst#light-cost
│   ├── glowlights.py # emissiveLights on desktop GL: the lights of the glowing shapes as light
│   │                 # nodes under a group the pass walks beside the scene -- no GL
│   │                 # -- docs/vulkan.rst#gl-emissive-lights
│   ├── lightclusterpass.py # The pass's side: reading the lights, the texel buffer
│   │                 # they are uploaded in, the ClusterBlock
│   ├── reflection.py # Planar reflections' arithmetic: which surfaces are
│   │                 # mirrors, their planes, a mirror's camera -- docs/reflections.rst
│   ├── layerpass.py  # The pass's side of X3D's layers: a view drawn as its
│   │                 # layer stack, each layer's lights, bindables and picks
│   ├── multiviewpass.py      # The pass's side of several views: layout, a
│   │                         # cull per view, the shared draw, pick routing
│   ├── reflectionpass.py     # The pass's side: a frame's mirror views drawn
│   │                         # into the atlas, and each mirror told its tile
│   ├── reflectionplanner.py  # A frame's mirrors: what to draw and read -- no GL
│   ├── reflectiontiles.py    # The atlas packer and the schedule -- no GL
│   ├── reflectionatlas.py    # The texture every reflection is a tile of
│   ├── mirrorprobe.py        # A mirror's probe: faces, file, store, lookup -- no GL
│   │                         # -- docs/reflections.rst#mirror-probes
│   ├── mirrorprobetextures.py  # A probe's texture, on the atlas's unit for its draws
│   ├── mirrorprobecapture.py # Capturing a probe from a point: bake_mirror_probes
│   ├── volumepass.py # The pass's side of volumes: the opaque depth copy,
│   │                 # the programs by plan, the march's draw and pick
│   ├── volumemath.py # What the GL and WebGPU volume passes share: the box,
│   │                 # the march's constants, the block's members -- no GL
│   ├── volumewgsl.py # The WGSL of a volume plan: the block, the texture
│   │                 # bindings and the styles -- no GL, no wgpu
│   ├── webgpuvolume.py  # Volumes on WebGPU: textures, blocks, the draw and
│   │                 # the pick -- docs/renderapi.rst#webgpu-volumes
│   ├── webgpugrid.py # A view's Grid node on WebGPU -- docs/renderapi.rst#webgpu-view-chrome
│   ├── gputimer.py   # GPU time of a stretch of a frame, read without waiting
│   ├── pickids.py    # The object ids of the id buffers and the paths they name,
│   │                 # kept for the frames a removed path's id may still be in a
│   │                 # buffer or a pick in flight -- no GL -- docs/offscreen.rst
│   ├── renderstats.py # What a frame cost in shapes and draws, for the
│   │                 # developer overlay -- docs/hud.rst
│   ├── localfog.py   # Which LocalFog fogs a draw: its scope -- no GL
│   ├── tonemapping.py  # The tone curve, exposure and colour space a frame
│   │                 # is written with (X_ITE's options) -- docs/pbr.rst#tone-mapping
│   ├── shading.py    # Points, wireframe, flat, Gouraud or Phong -- no GL
│   │                 # -- docs/pbr.rst#shading
│   ├── oit.py        # Order-independent transparency: the weighted blended
│   │                 # targets and their composite -- docs/x3d.rst#x3d-browser-options
│   ├── quality.py    # Primitive tessellation and texture filters by quality
│   │                 # (X_ITE's options) -- no GL -- docs/x3d.rst#x3d-browser-options
│   ├── clipscope.py  # Which ClipPlanes clip a draw, in its own frame -- no GL
│   │                 # -- docs/x3d.rst
│   ├── clippass.py   # The pass's side: each draw given its planes, the
│   │                 # shaders' clip distances or glClipPlane
│   ├── levelchoice.py # Which level each LOD node of a frame draws, from the
│   │                 # frame's cameras, and each level shown once first
│   │                 # (warm) -- no GL -- docs/lod.rst
│   ├── zonepass.py   # The pass's side of zones: placing them each frame,
│   │                 # what each draw is given, captures -- docs/zones-internals.rst
│   ├── zonelayers.py # What zones give a draw, a camera, a listener -- no GL
│   ├── zoneprobes.py # When a zone's probe is captured, and the cube it is
│   │                 # drawn into
│   ├── zonebake.py   # Every capturing zone captured once and read back,
│   │                 # for a world to ship as image lights -- docs/zones.rst
│   ├── lightmapcoding.py  # The directional lightmap's texels: ambient light, a
│   │                 # dominant direction and its colour in two RGBA8 images,
│   │                 # encoded and decoded -- no GL -- docs/lightmaps.rst#lightmap-directional
│   ├── lightmapbake.py  # The arithmetic of baking lightmaps: charts and packing,
│   │                 # texels, direct light with shadows, radiance cubes, the
│   │                 # fit to the directional terms -- no GL -- docs/lightmaps.rst#lightmap-bake
│   ├── lightmapcapture.py  # bake_lightmaps: a scene's static shapes baked into
│   │                 # Lightmap nodes, the bounces captured by the render pass
│   │                 # -- docs/lightmaps.rst#lightmap-bake
│   ├── probegrid.py  # A light-probe grid's arithmetic: SH projection and
│   │                 # irradiance, probe layout and weights, visibility
│   │                 # records, the lookup, ProbeSchedule -- no GL -- docs/probegrid.rst
│   ├── probegridstate.py # What a pass decides about its grid: which lights the frame, the captured ones kept
│   │                 # fresh, the frames to settle -- no API import
│   ├── webgpuprobegrid.py  # The grid on WebGPU and Vulkan: its block and storage buffer, and the pass's
│   │                 # choosing and updating of it -- docs/probegrid.rst
│   ├── webgpuprobecapture.py  # A grid's captures on WebGPU and Vulkan: the cubes drawn and the light and depth
│   │                 # read back the frame after
│   ├── probegridpass.py  # The pass's side of the grid: its textures, uniforms
│   │                 # and the probes kept fresh a few a frame
│   ├── probegridbake.py  # bake_probe_grid, and ProbeUpdater (no GL), which keeps
│   │                 # a grid's probes fresh -- docs/probegrid.rst#probegrid-bake
│   ├── scenegrid.py  # The grid sceneProbeGrid lays over a scene's box: its probes'
│   │                 # spacing and budget, the node held while the box stays -- no GL
│   │                 # -- docs/probegrid.rst#probegrid-scene
│   ├── layerguard.py # An optional frame layer, switched off at its first
│   │                 # failure while the frame is drawn without it
│   ├── shadow*.py    # Shadow mapping -- docs/shadows.rst
│   ├── instancing.py # Collapsing repeated shapes -- docs/instancing.rst
│   ├── depthprepass.py # The opaque surfaces' depth, written before they are
│   │                 # lit -- docs/renderpasses.rst#depth-prepass
│   ├── trialchoice.py # The frame setting that costs least on this machine, found by timing
│   │                 # each in turn (depthPrepassAuto) -- no GL
│   ├── gbuffer.py    # The attachments the lit pass writes for the screen-space passes
│   │                 # that follow it: normal, surface, image-based light -- docs/lighting-pipeline.rst
│   ├── motionhistory.py # Each shape's modelview a frame ago, for the G-buffer's motion -- no GL
│   ├── instancemotion.py # The texel buffer of each instance's modelview a frame ago, for an
│   │                 # instanced group's motion -- docs/lighting-pipeline.rst
│   ├── ambientocclusion.py # Ground-truth ambient occlusion over the G-buffer and its
│   │                 # correction of the lit colour -- docs/lighting-pipeline.rst#ambient-occlusion
│   ├── optionsupport.py # Which lighting options an API and a context can run, with the reason, for the settings page -- no GL
│   ├── framehistory.py # The finished colour and camera of the frame before, for the passes that shade hits with it
│   ├── screenspacegi.py # Bounce light gathered from the frame's own picture -- docs/lighting-pipeline.rst#screen-space-gi
│   ├── hiz.py        # The nearest-depth pyramid of a frame's depth, for traces
│   ├── screenspacereflections.py # Rays traced through the pyramid, filtered, applied to the lit
│   │                 # colour -- docs/lighting-pipeline.rst#screen-space-reflections
│   ├── normalcoding.py # Octahedral coding of unit vectors, NumPy and the shader's twin -- no GL
│   ├── taapass.py    # The temporal resolve: history textures and the blend draw
│   ├── temporaldriver.py # One pass's temporal anti-aliasing for a frame: option, jitter, resolve
│   ├── temporalaa.py # The sub-pixel jitter a frame is drawn with and whether its
│   │                 # history is usable: TemporalPlan, ProjectionJitter -- no GL
│   │                 # -- plans/TEMPORAL-AND-SCREEN-SPACE-LIGHTING.md
│   ├── taapass.py    # The temporal resolve: the history textures and the draw that
│   │                 # blends a frame into them, scene and history at their own
│   │                 # sizes -- docs/lighting-pipeline.rst
│   ├── temporaldriver.py # One pass's temporal option a frame at a time: the
│   │                 # plan, the jitter, the resolve, the scene's size, the
│   │                 # frames still wanted -- docs/lighting-pipeline.rst
│   ├── drawingsize.py # Which size a reader of the viewport means while a frame
│   │                 # is drawn at renderScale -- no GL
│   │                 # -- docs/lighting-pipeline.rst#temporal-upscaling
│   ├── dynamicresolution.py # The render scale that follows the GPU's frame
│   │                 # time, stepping among presets -- no GL
│   │                 # -- docs/lighting-pipeline.rst#temporal-upscaling
│   ├── qualityladder.py # The quality settings that give way when the GPU cannot hold
│   │                 # the frame time, and which of the ladder or dynamic resolution
│   │                 # moves -- no GL -- docs/vulkan.rst#vulkan-quality-ladder
│   ├── materialpool.py # The material blocks of a context in the pages of one
│   │                 # pool, read by an index -- docs/renderpasses.rst#material-pool
│   ├── uploadbudget.py # The time a frame may spend making GL objects --
│   │                 # docs/renderpasses.rst#upload-budget
│   ├── shaderpass.py # SceneShaderProgram -- uniforms and binding of the programs
│   ├── webgpupass.py # The raster pass of an api='webgpu' or api='vulkan' context: opaque
│   │                 # then blended draws through a render device -- docs/backends.rst#webgpu-window-system
│   ├── devicedraw.py # What the webgpu pass makes before it records a frame: meshes, statics, draws, kept
│   │                 # walks, build budgets and plans -- docs/vulkan.rst
│   ├── devicemirrors.py # The webgpu pass's planar reflections: the mirror views of a frame, their atlas,
│   │                 # what each mirror reads and which mirrors showed (DeviceMirrors) -- docs/renderapi.rst#webgpu-mirrors
│   ├── devicerayscene.py # What the webgpu pass's rays meet: the ray scene of a frame made from its plan,
│   │                 # kept from frame to frame (RayScene) -- docs/guide/ray-scene.rst
│   ├── webgpupassstate.py  # PassReads: the textures one render pass reads, and PassState: what it is, as a value its pipelines,
│   │                 # plans and bind groups are keyed on -- no device
│   ├── webgpuscene.py  # What a WebGPU frame is made from, with no device: clip space,
│   │                 # vertex and uniform packing, light records, the scene walk
│   ├── webgpumaterial.py  # The glTF material extensions of a WebGPU draw: the factor
│   │                 # block, the array of maps, the winding of a wireframe draw, with no
│   │                 # device -- docs/renderapi.rst#webgpu-material-extensions
│   ├── webgpulayers.py  # MultiTexture layers and texture projectors on WebGPU: the
│   │                 # chain's block and the projectors' -- docs/renderapi.rst#webgpu-texture-layers
│   ├── webgpuscatter.py  # Volume scatter on WebGPU: the buffer the scattering draws fill and
│   │                 # the samples it is read by -- docs/renderapi.rst#webgpu-volume-scatter
│   ├── webgpuparts.py  # The parts of a WebGPU frame: each view and each layer of an X3D
│   │                 # layer stack, a rectangle drawn through a camera -- docs/renderapi.rst#webgpu-parts
│   ├── webgpugenerated.py  # GeneratedCubeMapTexture and RenderedTexture on WebGPU: the
│   │                 # targets (a cube's mips, a picture's depth as grey) and the cameras of each
│   │                 # drawing -- docs/renderapi.rst#webgpu-generated
│   ├── webgpuprepare.py  # What the device pass reads of a streamed shape, read when it is
│   │                 # primed on a loader thread: pictures, digests, packed meshes -- no
│   │                 # device -- docs/vulkan.rst#vulkan-streaming
│   ├── webgpuskin.py  # Skinned meshes on WebGPU: each vertex's joints and weights, and
│   │                 # the joint palette of the device -- docs/renderapi.rst#webgpu-skinning
│   ├── webgpuzones.py  # Zones on WebGPU: what they give each draw, the camera and the lights,
│   │                 # and the layers of the probe -- no device -- docs/renderapi.rst#webgpu-zones
│   ├── webgpumirrors.py  # Planar reflections on WebGPU: the atlas the mirror views are
│   │                 # drawn into, and what a mirror reads -- docs/renderapi.rst#webgpu-mirrors
│   ├── webgpustate.py  # What a few draws of a WebGPU frame have: a LocalFog, ClipPlanes, a
│   │                 # baked light and fog depths, as the table of states -- docs/renderapi.rst#webgpu-local-state
│   ├── webgpuglass.py  # Transmissive draws on WebGPU: which are glass in each
│   │                 # mode, and the backdrop they refract -- docs/renderapi.rst#webgpu-transmission
│   ├── webgpupick.py # Picking on WebGPU: the id and depth targets, the pointer's texels
│   │                 # and the paths they name -- docs/renderapi.rst#webgpu-picking
│   ├── webgpuoit.py  # Order-independent transparency on WebGPU: the weighted targets,
│   │                 # their composite and the runs of draws -- docs/renderapi.rst#webgpu-oit
│   ├── webgpuibl.py  # The environment probe of a WebGPU frame: which environment it
│   │                 # is made of, and the irradiance, specular and BRDF textures
│   │                 # built with shaders/slang/ibl.slang -- docs/renderapi.rst#webgpu-environment-probe
│   ├── webgputext.py # Text on WebGPU: the font atlas's pages on a device and the
│   │                 # quads over each line's ink
│   ├── webgpurays.py # What a frame's rays meet: the ray scene, the hit records and the
│   │                 # table of textures -- no API import -- docs/vulkan.rst#vulkan-ray-reflections
│   ├── rayjoin.py    # Which placements of the ray scene are traced as the parts of one
│   │                 # structure, no API import
│   ├── firstload.py  # When a traced view starts its histories again after loading -- no API import
│   │                 # -- docs/vulkan.rst
│   ├── webgpurayshadows.py  # rayTracedShadows: the block the lit surface traces with
│   │                 # -- docs/vulkan.rst#vulkan-ray-shadows
│   ├── webgpurayreflections.py  # rayTracedReflections: the trace of
│   │                 # shaders/slang/rt_reflect.slang in place of the screen-space one
│   │                 # -- docs/vulkan.rst#vulkan-ray-reflections
│   ├── webgpulights.py  # The lights of a frame as rows of the light buffer, and the tile
│   │                 # lists of a view with many: how far each reaches, which tiles it
│   │                 # touches -- no device -- docs/vulkan.rst#vulkan-lights
│   ├── webgpuemitters.py  # emissiveLights: the lights a glowing shape is made into, from its
│   │                 # place, box, surface and emissive colour -- no device -- docs/vulkan.rst#vulkan-emissive-lights
│   ├── webgpulightstore.py  # The light buffer and the tile buffer of a device, rewritten
│   │                 # each frame -- docs/vulkan.rst#vulkan-lights
│   ├── webgpushadow.py  # The shadow maps of a WebGPU frame, with no device: which
│   │                 # lights make them, their matrices and the Shadows block
│   ├── webgpunodes.py  # Layer nodes on WebGPU: the registry of their renderers, the
│   │                 # NodeFrame they are given, UniformRing and SharedResources
│   │                 # -- docs/renderapi.rst#webgpu-nodes
│   ├── webgputerrain.py  # SplatTerrain and GroundPatch on WebGPU, with
│   │                 # shaders/slang/terrain.slang -- docs/renderapi.rst#webgpu-terrain
│   ├── webgpuvegetation.py  # Tree meshes, clumps and cards on WebGPU: the compute cull
│   │                 # and the indirect draws, and the near trees' proxy meshes in the ray scene
│   │                 # -- docs/renderapi.rst#webgpu-vegetation, docs/vegetation.rst#vegetation-rays
│   ├── webgpuweather.py  # The weather of a WebGPU or Vulkan frame, with no device: the
│   │                 # Weather node's words in the Frame block, and the option -- docs/weather.rst
│   ├── webgpurain.py # The rain of a Weather node: one instanced draw of streaks placed by
│   │                 # shaders/slang/rain.slang -- docs/weather.rst#weather-rain
│   ├── webgpuparticles.py  # Particle emitters and systems on WebGPU, with
│   │                 # shaders/slang/particles.slang -- docs/renderapi.rst#webgpu-particles
│   ├── webgpusplats.py  # Gaussian splats on WebGPU: the storage buffers, the sorted
│   │                 # instances and shaders/slang/splats.slang -- docs/renderapi.rst#webgpu-splats
│   ├── webgpucrowd.py  # A crowd's figures on WebGPU kept as columns from frame to
│   │                 # frame, drawn as instanced groups -- no device
│   ├── webgpugridlight.py  # A light grid's light on the shapes of the static store: a row of the
│   │                 # table of states for each, rewritten as it moves -- docs/vulkan.rst#vulkan-static-store
│   ├── webgpurayfigures.py  # The static store's skinned figures in the ray scene: a
│   │                 # compute pass poses their positions, their structures are
│   │                 # refitted each frame -- docs/vulkan.rst#vulkan-ray-figures
│   ├── webgpucasters.py  # The single casters of a frame's shadow maps as columns, and the
│   │                 # casters a map sees with their object blocks made in a few array
│   │                 # calls -- no device -- docs/vulkan.rst#vulkan-static-store
│   ├── webgpuquality.py  # The quality ladder in the device pass: the GPU timer of the
│   │                 # whole frame and the settings the frame is drawn with
│   │                 # -- docs/vulkan.rst#vulkan-quality-ladder
│   ├── webgputemporal.py  # temporalAA on WebGPU: the scene target, the history and the
│   │                 # resolve, with shaders/slang/taa_resolve.slang (a draw) or
│   │                 # taa_compute.slang (Vulkan's compute pass, which writes the
│   │                 # bloom's bright pass too) -- docs/renderapi.rst#webgpu-temporal
│   ├── webgpugbuffer.py  # The G-buffer on WebGPU: its five attachments and the entries of
│   │                 # pbr_lit.slang that write them -- docs/renderapi.rst#webgpu-screen-space
│   ├── webgpumotion.py  # The motion of the shapes that move on their own on WebGPU: which
│   │                 # shapes moved or changed pose, the pass that draws them (single draws,
│   │                 # skinned figures, instanced groups, crowds, lines and points) and the buffers it reads,
│   │                 # the joint palette of the frame before among them -- docs/renderapi.rst#webgpu-motion
│   ├── webgpuscreenpass.py  # A pass over every texel of a target: ScreenPass, a full-screen draw
│   │                 # (shaders/slang/_fullscreen.slang) the screen-space passes are built from, and
│   │                 # ComputeScreenPass, a compute dispatch (_screen_compute.slang) the ray passes use
│   ├── webgpuambientocclusion.py  # ambientOcclusion on WebGPU, with shaders/slang/gtao.slang and
│   │                 # ao_apply.slang -- docs/renderapi.rst#webgpu-screen-space
│   ├── webgpuscreenapply.py  # The reflections and the occlusion applied in one draw, with
│   │                 # screen_apply.slang -- docs/renderapi.rst#webgpu-screen-space
│   ├── webgpurayocclusion.py  # rayTracedOcclusion: the rays of rtao.slang and the filter of
│   │                 # ao_resolve.slang in place of the search -- docs/vulkan.rst#vulkan-ray-occlusion
│   ├── webgpuframehistory.py  # The finished colour of the frame before on WebGPU, which the
│   │                 # reflections and the bounce light shade with
│   ├── webgpuwater.py  # rayTracedWater: sheets of water shaded by ray query over the
│   │                 # lit picture, with shaders/slang/water.slang -- docs/water.rst#water-traced
│   ├── webgpugi.py   # screenSpaceGI on WebGPU, with shaders/slang/ssgi_*.slang
│   │                 # -- docs/renderapi.rst#webgpu-screen-space
│   ├── webgpuraygi.py  # rayTracedGI on Vulkan: rays over the hemisphere of each pixel, their filter and the
│   │                 # correction of the lit colour, with shaders/slang/rt_gi*.slang -- docs/vulkan.rst#vulkan-ray-gi
│   ├── webgpurayfilter.py  # The filter and accumulation of traced samples at half the frame's size, which
│   │                 # traced occlusion and the traced bounce light share
│   ├── webgpureflections.py  # screenSpaceReflections on WebGPU: the nearest-depth pyramid,
│   │                 # the trace, the filter and the correction, with shaders/slang/hiz.slang and
│   │                 # ssr_*.slang -- docs/renderapi.rst#webgpu-screen-space
│   ├── fogvolume.py  # Volumetric fog's arithmetic: the froxel grid, the lights a medium is lit by, the
│   │                 # jitter and the blocks of its shaders -- no GL -- docs/vulkan.rst#vulkan-volumetric-fog
│   ├── atmosphere.py # Aerial perspective: the medium past the froxel grid in closed form, the haze
│   │                 # from the sky, and a point or spot light's scattering along a view ray, as
│   │                 # the NumPy reference of fog_apply.slang -- no GL -- docs/vulkan.rst#vulkan-aerial-perspective
│   ├── webgpufog.py  # volumetricFog on a device with compute: the grid's buffers and the inject, integrate and
│   │                 # apply passes, with shaders/slang/fog_*.slang -- docs/vulkan.rst#vulkan-volumetric-fog
│   ├── webgpudebug.py  # The intermediate targets of a device frame, named, read back and drawn
│   │                 # as pictures: TARGETS, names, read, picture -- docs/guide/performance.rst
│   └── webgpuoverlay.py  # The HUD and the overlay panels on WebGPU: the batches of
│                     # ui/draw.py recorded into the frame, with shaders/slang/overlay.slang
│                     # -- docs/renderapi.rst#webgpu-overlay
├── __pyinstaller/    # PyInstaller hooks, found by entry point -- docs/packaging.rst
├── physics/          # The physics service every context hosts, and what it needs -- docs/physics.rst
│   ├── service.py    # Physics: add_static/dynamic/kinematic/trigger, add_ground,
│   │                 # add_character, queries, events, zones; context.physics -- no GL
│   ├── body.py       # Body, the handle of one body: reads, commands, handlers
│   ├── checks.py     # number and vector: physical inputs made finite floats, or
│   │                 # a ValueError naming the argument
│   ├── character.py  # Character: a walker's facing, locomotion, footsteps and handlers
│   │                 # over the engine's controller
│   ├── engine.py     # Engine, the interface the service drives a world through;
│   │                 # make_engine, EngineUnavailable -- docs/physics.rst#physics-engine
│   ├── joltengine.py # JoltEngine, the engine: the world on pyjoltphysics' native
│   │                 # thread, lockstep or free-running; JoltController -- docs/physicsthread.rst
│   ├── vehicles.py   # Vehicle, VehicleSettings, Wheel, VehicleState, CarTuning: a
│   │                 # dynamic chassis on wheels -- no GL -- docs/physics.rst#physics-vehicles
│   ├── joltvehicles.py  # The Jolt engine's vehicles: one input batch a frame or
│   │                 # tick, states from the newest snapshot
│   ├── joltsoft.py   # The Jolt engine's ragdoll and soft-body commands and frames
│   ├── ragdolls.py   # RagdollSpec, RagdollBone, RagdollMode, Ragdoll: the engine-neutral
│   │                 # ragdoll and its handle -- docs/physics.rst#physics-ragdolls
│   ├── softbodies.py # SoftBodySpec, SoftBody, SoftBodyFrame: cloth, ropes, pressure
│   │                 # balls -- docs/physics.rst#physics-softbodies
│   ├── softmesh.py   # SoftMesh: a mesh welded and simulated as a soft body, its
│   │                 # vertices written back by version -- no GL
│   ├── x3djolt.py    # X3D's RigidBodyPhysics on a pyjoltphysics world, a
│   │                 # CollisionSensor's touches by Jolt's narrow phase; the
│   │                 # engine's choice (make_rigid_system, make_sensing) -- docs/x3d.rst
│   ├── massprops.py  # A Proxy's volume, centroid, inertia and bounds -- no GL
│   ├── omigltf.py    # glTF's OMI_physics_* extensions read into the engine's own
│   │                 # types (Proxy, Material, CollisionFilter) -- docs/physics.rst#model
│   ├── cooking.py    # Hulls, convex pieces and their volumes: what Proxy.from_mesh
│   │                 # cooks triangles into -- no GL
│   ├── types.py      # Material, CollisionFilter, CharacterCapabilities, CharacterState,
│   │                 # EngineInfo, Poses, GravityZone, Hit: the engine-neutral types
│   ├── stepview.py   # StepView: what on_step code reads and posts on the world thread
│   ├── handlers.py   # Handler and HandlerTable: who hears which event, held weakly
│   ├── callbacks.py  # physics_callback: marks a function that runs on the physics thread
│   ├── records.py    # Command, BodySpec, PhysicsEvent, Step, Snapshot: the plain data
│   │                 # that crosses between the render thread and the engine
│   ├── proxy.py      # Proxy: the collision shape of a node, cooked or by hand
│   ├── materials.py  # Materials: presets, defined materials, pair friction, sounds
│   ├── sources.py    # Collider sources: bodies made as a focus nears them
│   ├── colliders.py  # Scenery: the shapes of a scene as static bodies, cooked off the frame
│   ├── settings.py   # PhysicsDefinition: the node ContextDefinition.physics holds
│   ├── eventmanager.py  # 'physics-hit' and the other events as context event types
│   ├── zones.py      # Gravity zones: Box and Sphere regions, a Zone node's gravity
│   ├── landscape.py  # A HeightField as ground, trunks and rocks as bodies
│   ├── heightfield.py, road.py, props.py  # Colliders for ground chunks, road
│   │                 # sections and props near a focus
│   ├── gltf_world.py # A scene's triangles and glTF OMI bodies, for scenery
│   ├── debugdraw.py  # ProxyOverlay: the box and sphere bodies as wireframes
│   │                 # (show_proxies)
│   ├── events.py     # Collision: one collision as a body's handler is given it
│   ├── poses.py      # Quaternions to axis-angle, and a pose written onto a Transform
│   ├── joints.py     # Joint, JointSpec, JointTable: hinges, balls, sliders and
│   │                 # distances made by the service -- docs/physics.rst#physics-joints
│   ├── filters.py    # Collision filters by system, and the contact filter asked
│   │                 # as two bodies meet -- docs/physics.rst#physics-presolve
│   ├── x3dcollision.py  # X3D Collision groups' collideTime and isActive from
│   │                 # the walker's touches -- no GL
│   └── x3drigid.py   # X3D's RigidBodyPhysics read from the nodes: collidables
│                     # as Proxy, ContactRule, RigidSystem the engines' base -- no GL
├── renderapi/        # Everything that names one graphics API -- docs/renderapi.rst,
│   │                 # plans/RENDERING-BACKENDS.md
│   ├── contexts.py   # The api field's values, the ES versions to try, which
│   │                 # window systems make which API's contexts, and when a
│   │                 # default context takes gl instead of vulkan -- no GL
│   └── webgpu/       # WebGPUDevice: render/device.py's Device over wgpu-py, its
│                     # adapter choice, and WgpuSurface, a window's surface;
│                     # presentable.py: which adapters can present to a window
│                     # -- docs/renderapi.rst#webgpu-window
├── render/           # What the engine calls to draw, with no API import -- docs/renderapi.rst
│   ├── api.py        # The registry of graphics APIs (plugins.RenderAPI, group
│   │                 # openglcontext.renderapis): names, for_api, default_api, the
│   │                 # one reader of OPENGLCONTEXT_API -- docs/renderapi.rst#renderapi-registry,
│   │                 # docs/adding-a-graphics-api.rst
│   ├── backend.py    # Backend (one API's object), GLFamilyBackend and the backend
│   │                 # a thread draws with
│   ├── capabilities.py  # RenderCapabilities: a device's API, version, shading
│   │                 # language, extensions, limits and named features, from the
│   │                 # driver's strings; detect() reads through the backend
│   ├── blocks.py     # The engine's uniform blocks: GLSL name, binding point, layout
│   ├── compat.py     # The fixed-function verbs the nodes' legacy branches and the
│   │                 # compatibility pass call (mode.compat), and the enums that
│   │                 # name what they act on; the gl backend alone has them
│   │                 # -- docs/renderapi.rst#render-compat
│   ├── depthprobe.py # Depth read where the API cannot read it: the byte
│   │                 # encoding and the probe's interface
│   ├── device.py     # The device interface, the only one: enums, descriptions and
│   │                 # the abstract classes a device implements (Device, Frame, Buffer ...)
│   ├── draws.py      # draw_arrays, draw_elements, multi_draw_*, draw_indirect and
│   │                 # create_mesh (a vertex array or vertex buffers with a
│   │                 # topology), on the current backend -- docs/renderapi.rst#draws
│   ├── framelist.py  # FrameList: a frame as a list of its passes with their commands, and so what
│   │                 # each reads and writes, recorded into the device's frame by play()
│   │                 # -- docs/guide/frame.rst#guide-frame-list
│   ├── immediate.py  # The calls the APIs spell differently (depth range,
│   │                 # draw buffers, read-back, polygon mode), on the current backend
│   ├── lodbias.py    # The LOD bias the mipmapped textures of a context are
│   │                 # sampled with, a registry per context -- docs/lighting-pipeline.rst
│   ├── programs.py   # Programs from stage sources: create_program, ProgramObject
│   │                 # (introspection, validate), ProgramError, compute dispatch
│   ├── state.py      # PipelineState (depth, blend, cull, colour mask, stencil) and
│   │                 # the per-context StateCache that applies it with no call for
│   │                 # a field already in force; viewport and scissor
│   ├── resources.py  # Buffer, texture, sampler and vertex array protocols for a
│   │                 # GL-family backend, and create_buffer, create_texture ... on
│   │                 # the current backend
│   ├── slang.py      # The engine's Slang modules (shaders/slang) as WGSL for WebGPU
│   │                 # and SPIR-V for Vulkan: built into shaders/compiled
│   │                 # (python -m OpenGLContext.render.slang; not in version control),
│   │                 # or compiled by slangc where a source is newer -- docs/vulkan.rst
│   ├── shading.py    # compileShader, compileProgram and translate, on the
│   │                 # current backend; ShaderDialectError
│   ├── targets.py    # RenderTarget and RenderPass (attachments, load and store
│   │                 # ops, read-backs, blits), Fence, TimerQuery and the
│   │                 # create_target, window_target ... calls on the current backend
│   └── uniforms.py   # UniformValues (a block record by name), BlockRegistry,
│                     # UniformBuffer and make_buffer, sampler units, foreign uniforms
├── resources/        # Generated Python modules holding icons and shader text
├── py.typed          # The engine's declarations are real -- docs/typing.rst
├── scenegraph/       # VRML97-style nodes
│   ├── basenodes.py  # Every registered node class, by name
│   ├── basenodes.pyi # ...declared, since that namespace is filled at import
│   │                 # time. `scripts/write_basenodes_stub.py` writes it
│   ├── _basenodes_stub.py  # ...and this works out what it should say
│   ├── shape.py      # Binds Appearance to geometry
│   ├── meshpool.py   # Static meshes in shared buffers, and the queue that draws a run of
│   │                 # them in one call -- docs/renderpasses.rst#mesh-pool
│   ├── extrusions.py # Swept geometry nodes -- docs/extrusions.rst
│   ├── nurbs*.py     # NURBS surfaces, curves, trims, sampling -- docs/nurbs.rst
│   ├── nurbsx3d.py   # X3D's NURBS geometry, trims, texture coordinates and
│   │                 # NurbsSet, drawn as meshes and lines
│   ├── nurbsinterpolators.py  # X3D's three NURBS interpolators -- no GL
│   ├── coordinatedeformer.py  # The VRML97 NURBS extension's CoordinateDeformer:
│   │                 # coordinates moved through a NURBS volume -- docs/nurbs.rst
│   ├── nurbseval.py  # X3D's NURBS field rules; curves, surfaces, trims and
│   │                 # sweeps evaluated -- no GL
│   ├── generatedtiles.py  # GeneratedTiles: the node that streams a generator's
│   │                 # tiles, made as the camera nears them -- docs/tiles3d.rst
│   ├── frommesh.py   # Generated glTF-shaped arrays -> scenegraph nodes
│   ├── composedgeometry.py  # X3D triangle/line sets and ElevationGrid as
│   │                 # glTF-shaped arrays -- NumPy only, no GL
│   ├── meshdata.py   # Any geometry's triangles as arrays (meshArrays()), and
│   │                 # a scene's shapes joined into one -- no GL
│   ├── inlinegeometry.py  # X3D's InlineGeometry: a file's triangles as one
│   │                 # geometry, read as an Inline reads
│   ├── geometry2d.py # X3D's Geometry2D nodes in the z=0 plane -- docs/x3d.rst
│   ├── x3druntime.py # X3D's TimeTrigger on the engine clock and KeySensor on
│   │                 # the context's keys; the other event utilities are
│   │                 # vrml.x3d.runtime's -- docs/x3d.rst
│   ├── x3dsound.py   # X3D's Sound component: each node as an omi_audio
│   │                 # graph node -- no GL -- docs/x3d.rst#x3d-sound
│   ├── x3dsensors.py # X3D's environmental sensors told each frame what they
│   │                 # sense: the viewer, a target, the views -- no GL
│   ├── softnodes.py  # The engine's Cloth and Ragdoll nodes (OpenGLContext
│   │                 # component) and the glTF cloth hook -- docs/x3d.rst#x3d-cloth-ragdoll
│   ├── x3drigidbody.py  # X3D's RigidBodyCollection and CollisionSensor on the
│   │                 # engine clock; collidables drawn where they are
│   ├── layering.py   # X3D's Layering and Layout nodes: LayerSet, Layer,
│   │                 # LayoutLayer, LayoutGroup, ScreenGroup, Viewport
│   ├── layout.py     # X3D's Layout arithmetic and the placing of Layout and
│   │                 # ScreenGroup nodes each frame -- no GL
│   ├── framed.py     # A group whose frame the node works out itself
│   │                 # (geospatial frames, screen placements)
│   ├── x3dpointing.py   # X3D's pointing-device sensors told of each
│   │                 # context's picked pointer -- no GL
│   ├── x3dpicking.py # X3D's pick sensors told each frame what their picking
│   │                 # geometry touches -- no GL -- docs/x3d.rst
│   ├── pickgeometry.py  # Segments, points, boxes and solids against
│   │                 # triangles, for the pick sensors -- NumPy only
│   ├── anchor.py     # Anchor: a group whose geometry, clicked, asks the
│   │                 # context to follow its url (Context.OnAnchor)
│   ├── gaussiansplats.py  # X3D's GaussianSplats: sorted, blended splats
│   │                 # drawn from buffer textures -- docs/x3d.rst#x3d-gaussian-splats
│   ├── splatmath.py  # Splats' covariance, harmonic colour, projection,
│   │                 # back-to-front order and fitting -- no GL
│   ├── volumedata.py # X3D's VolumeData, SegmentedVolumeData and
│   │                 # IsoSurfaceVolumeData, ray-marched with the blended
│   │                 # geometry -- docs/x3d.rst#x3d-volume-rendering
│   ├── volumestyles.py  # X3D's volume render styles as the GLSL a march
│   │                 # compiles: plans, palettes, transfer tables -- no GL
│   ├── geospatial.py # X3D's Geospatial nodes: GeoLocation, GeoTransform,
│   │                 # GeoCoordinate, GeoElevationGrid, GeoViewpoint, GeoLOD
│   │                 # -- docs/x3d.rst
│   ├── coordinates.py  # A coordinate node's points in the scene's
│   │                 # coordinates, which geometry reads -- no GL
│   ├── hanim.py      # X3D's HAnim nodes: humanoids drawn, skinned, posed and
│   │                 # animated -- docs/characters.rst#characters-hanim
│   ├── coordinatedeform.py  # Which Coordinate nodes something deforms; the
│   │                 # geometry reading one is drawn through its deformer
│   ├── x3dgroups.py  # X3D's CADAssembly, CADLayer, PickableGroup and
│   │                 # StaticGroup as groups, CADFace as its shape
│   │                 # (CADPart is in transform.py)
│   ├── viewpointgroup.py  # X3D's ViewpointGroup: which viewpoints the
│   │                 # next-viewpoint key offers
│   ├── texturebackground.py  # X3D's TextureBackground: the engine's
│   │                 # sky-and-cube background with texture-node sides
│   ├── texgen.py     # X3D's TextureCoordinateGenerator as the vertex
│   │                 # shader's texture-coordinate mode -- no GL
│   ├── x3dshaders.py # X3D's ComposedShader, ProgramShader, PackagedShader:
│   │                 # an Appearance's shaders, linked and drawn with X3D's
│   │                 # bindings -- docs/x3d.rst#x3d-shaders
│   ├── x3dglsl.py    # ...and their text, values and attribute places:
│   │                 # GLSL 1.x translated, Table I.3 -- no GL
│   ├── meshgeometry.py   # X3D's triangle sets, ElevationGrid and LineSet,
│   │                 # drawn as the PBRMesh their fields build; MeshDrawn and
│   │                 # LevelledMesh, which IndexedFaceSet, Box and the
│   │                 # quadrics draw through; double-precision points drawn
│   │                 # from their own origin -- docs/x3d.rst
│   ├── dusksky.py    # A sky from noon to night as an HDR panorama for an HDRBackground:
│   │                 # day, dusk, late and night, NumPy only -- docs/pbr.rst#pbr-dusk-sky
│   ├── instancedshape.py  # InstancedShape, InstancedModel and InstancedLOD (each
│   │                 # placement at its own level of detail) -- docs/instancing.rst
│   ├── cutout.py     # The colour under a cut-out picture's transparent pixels,
│   │                 # bled for mipmapping -- NumPy and Pillow only
│   ├── physicalmaterial.py, pbrmesh.py   # The metallic/roughness material
│   │                 # (X3D's PhysicalMaterial) and mesh
│   ├── skinstate.py  # SKIN_STATE: every skinned mesh's pose count and whether its
│   │                 # pose is computed on the GPU, in two arrays a pass reads
│   │                 # for all figures at once -- no GL -- docs/characters.rst#characters-figure-table
│   ├── unlitmaterial.py  # UnlitMaterial (X3D's): a colour drawn without
│   │                 # lighting; KHR_materials_unlit loads as one
│   ├── imagedata.py  # ImageDataTexture: a texture node for a decoded image
│   ├── sampler.py    # A texture's wrap modes and filters (TextureProperties)
│   ├── texturelayers.py  # The stage chain a MultiTexture, cube map or 3D
│   │                 # texture is drawn as -- no GL -- docs/x3d.rst
│   ├── multitexture.py, cubemaptexture.py, texture3d.py, renderedtexture.py
│   │                 # X3D's MultiTexture, cube maps, 3D textures, RenderedTexture
│   ├── textureprojector.py  # Where a TextureProjector casts -- no GL
│   ├── texturemapping.py  # Which coordinate set and transform each material
│   │                 # channel reads, from mapping labels -- no GL -- docs/pbr.rst
│   ├── reflector.py  # PlanarReflector: a material's surfaces are mirrors
│   ├── mirrorhooks.py    # The mirror OGLC_hook kind -- docs/reflections.rst
│   ├── lettering.py  # Channel letters and extruded outlines as Geometry, from a
│   │                 # TrueType face's glyph outlines -- no GL -- docs/text.rst#text-channel-letters
│   ├── facade.py     # Building faces as geometry with depth: walls round window
│   │                 # openings, reveals, sills, frames, a lit room behind each lit
│   │                 # window, slabs, balconies, fire escapes and roofs, by role,
│   │                 # with less detail further off -- NumPy only -- docs/facades.rst
│   ├── interiors.py  # An atlas of lit rooms (back wall, side wall, ceiling, floor)
│   │                 # for the rooms behind a facade's windows -- NumPy only
│   │                 # -- docs/facades.rst#facades-rooms
│   ├── cells.py      # Geometry gathered by cell of the ground and level of
│   │                 # detail: a ScreenCoverageLOD for each cell, and the RayProxy
│   │                 # of one level of all of them -- NumPy only -- docs/lod.rst#lod-cells
│   ├── rayproxy.py   # RayProxy: shapes the ray scene holds and the frame does not
│   │                 # draw -- docs/lod.rst#lod-rays
│   ├── weathersky.py # WeatherSky: an HDRBackground whose panorama follows a
│   │                 # Weather's overcast, a painted sky for each level -- no GL
│   │                 # -- docs/weather.rst#weather-sky
│   ├── surfaces.py   # Procedural PBR maps (marble, tiles, brick, metals) and
│   │                 # geometry that wears them by the metre; NumPy only,
│   │                 # so Blender loads it too -- docs/surfaces.rst
│   ├── natural.py    # Rocks (scraped spheres), timber and dry-stone walls as
│   │                 # Geometry, NumPy only -- docs/surfaces.rst
│   ├── rockwork.py   # Rock cut into a mesh: edge splitting that leaves no cracks,
│   │                 # and flat discs scraped in at every scale -- docs/surfaces.rst
│   ├── rockfield.py  # RockField/RockScatter: streamed rocks over any ground --
│   │                 # docs/surfaces.rst
│   ├── rockground.py # RockGround/RockyGround/beneath: bare rock ground meshed
│   │                 # finely over the coarse terrain -- docs/terrain.rst
│   ├── varied.py     # Varied: a node's copy with some fields changed
│   ├── lightgrid.py  # Baked irradiance grid: lights what a lightmap cannot
│   ├── lightmap.py   # Lightmap: light baked into a material's surfaces, and the
│   │                 # texture the pass binds for it -- docs/lightmaps.rst
│   ├── lightprobegrid.py  # LightProbeGrid: a box of SH probes with visibility,
│   │                 # read from data files, in X3D's OpenGLContext component
│   │                 # -- docs/probegrid.rst
│   ├── probegridhooks.py  # The probegrid OGLC_hook kind: a tagged glTF node as
│   │                 # a LightProbeGrid -- docs/probegrid.rst#probegrid-gltf
│   ├── weather.py    # Weather: wet surfaces, puddles and rain, in X3D's OpenGLContext
│   │                 # component -- docs/weather.rst
│   ├── zone.py       # Zone and its settings nodes; placing a frame's zones
│   │                 # -- docs/zones.rst
│   ├── zones.py      # Zones' arithmetic: shapes, distances, layering -- no GL
│   ├── environmentlight.py  # X3D's EnvironmentLight as the scene's
│   │                 # image-based light, from its SH coefficients
│   ├── imagebasedlight.py  # A document's own convolved environment
│   │                 # (EXT_lights_image_based) -- docs/pbr.rst
│   ├── octahedral.py # The fold an impostor's views are laid out by; the same
│   │                 # arithmetic is in pbr.vert -- docs/lod.rst#impostors
│   ├── geometryarrays.py   # What a geometry offers a shader, and binding it
│   ├── vertexsemantics.py  # Which attribute location each vertex array is read at
│   ├── road*.py      # Roads, roadworks, signs -- docs/roads.rst
│   ├── roadcourse.py # Where something is on a road at run time: along it,
│   │                 # off it, across it -- no GL -- docs/roads.rst#roadcourse
│   ├── particles.py  # Emitters, presets, one instanced draw -- docs/particles.rst
│   ├── particlesim.py  # The particle pool, emission sources, physics models
│   │                 # and ramps, stepped as arrays -- no GL
│   ├── particleswarm.py  # Emitters of one look gathered into one pool, stepped
│   │                 # and drawn once; Swarm, Swarms -- docs/particles.rst#particle-swarms
│   ├── x3dparticles.py  # X3D's ParticleSystem, emitters and physics models
│   │                 # on the engine's particles -- docs/particles.rst
│   ├── particlehooks.py  # The fire, smoke and sparks OGLC_hook kinds
│   ├── water/        # Wave field, surface, medium -- docs/water.rst
│   ├── terrain/      # Height fields and splat materials -- docs/terrain.rst
│   ├── vegetation/   # Instanced cover and fields -- docs/vegetation.rst
│   │   ├── treeart.py   # The fir and Noel pine of the forest art pack: where
│   │   │             # they are, and the offer to fetch them -- docs/vegetation.rst#pack-trees
│   │   ├── treemesh.py  # A TreeSpecies as PBRMesh: the tree and its card -- no GL
│   │   └── wind.py   # The sway of plants in the weather's wind: rotations of the
│   │                 # groups a plant is built from, WindSway -- no GL -- docs/vegetation.rst#vegetation-wind
│   └── text/         # Text rendering and font providers -- docs/text.rst
│       └── fontlibrary.py  # X3D's FontLibrary: a document's own font files,
│                     # by family -- docs/text.rst#text-font-library
├── shaders/          # GLSL sources (.vert/.frag plus shared _*.glsl includes);
│                     # slang/, the Slang modules of WebGPU and Vulkan (pbr_lit.slang the
│                     # lit surface, with _lit_*.slang; files named _*.slang are included),
│                     # built into compiled/ (render/slang.py); volume.wgsl and
│                     # layer_display.wgsl, the volume shaders generated at run time
├── telemetry/        # A whole session to one file, and back -- docs/telemetry.rst
├── testing/          # The shipped test machinery conftest.py imports
│   ├── scriptapi.py  # Which graphics APIs a demo script can run on, read from
│   │                 # its source -- docs/testing.rst#testing-scripts-api
│   ├── vehicle.py    # car_document and glb: a car in a glTF made in code, with no
│   │                 # meshes -- docs/testing.rst#testing-vehicle
│   ├── audio.py      # RecordingAudio: an Audio that plays nothing and records
│   │                 # its calls -- docs/testing.rst#audio-testing-calls
│   ├── gltfconformance.py  # What each glTF roster view is held to against its baseline:
│   │                 # waivers and tolerances, read by the suite and by
│   │                 # oglc-gltf-regression -- no GL -- docs/testing.rst#reference-images
│   ├── groups.py     # The scheduler of a --dist loadgroup run, which goes on
│   │                 # past a worker that dies -- docs/testing.rst#testing-tiers
│   ├── lastwords.py  # What an xdist worker wrote to standard error in the test it died in,
│   │                 # printed at the end of the run -- docs/testing.rst#testing-tiers
│   ├── renderregression.py  # The comparison, report and exit status the two
│   │                 # regression commands share
│   ├── conformance.py  # The cases a graphics API's backend passes, one class
│   │                 # per protocol, and the `conformance` fixture's target
│   │                 # -- docs/testing.rst#conformance
│   ├── esreadback.py # RGB glReadPixels answered on an ES run of the suite, for
│   │                 # the tests that read RGB; the engine does not call it
│   └── desktopgl.py  # The guard that refuses desktop OpenGL imports in an ES
│                     # process, and the child process that runs under it
│                     # -- docs/testing.rst#testing-es-only
├── tests/            # A second test root; new unit tests go in tests/unit/
├── ui/               # Overlay UI: panels, widgets, skin -- docs/overlayui.rst
│   ├── overlay.py    # OverlayStack + OverlayStackMixin (a base of Context):
│   │                 # the stack and input routing
│   ├── panel.py      # One screen: focus, accelerators, modality
│   ├── widgets.py    # Label/Button/Toggle/Select/Slider/Text+NumberField
│   ├── hudwidgets.py # The in-world HUD: reticule, meters, messages -- docs/hud.rst
│   ├── debugoverlay.py  # The developer overlay, fed by registered providers
│   ├── contentscreen.py # Downloading content packs: the offer, its terms,
│   │                 # a progress bar, Stop -- docs/contentpacks.rst
│   ├── viewchrome.py # A window of several views: each one's name, axes and
│   │                 # controls, and the splitters between them -- docs/multiview.rst
│   ├── tooltip.py    # What a control says when the pointer rests on it
│   ├── layout.py     # Row/Column/Grid (built on hud.GUIBox)
│   ├── draw.py       # The GL renderer: one program, one batched buffer
│   └── generate.py   # A settings page from a node's fields (UI_HINTS)
├── video/            # Capture of the colour buffer in H.264, HEVC, VP9 or AV1 -- docs/recording.rst
│   ├── codecs.py     # The codec names a recording takes; no GL
│   ├── commandline.py  # The --record options a program offers and the
│   │                 # request they make; no GL -- docs/recording.rst#recording-commandline
│   ├── playback.py   # A MovieTexture's movie decoded into one texture per
│   │                 # context -- docs/x3d.rst#x3d-movies
│   └── hostframes.py # The same for a WebGPU or Vulkan context: decoded in a
│                     # private GL context on its own thread, read back to
│                     # host memory -- docs/x3d.rst#x3d-movies
├── viewer/           # The embeddable viewer behind oglc-view -- docs/viewer.rst
│   ├── walkroute.py  # A route file's eye positions walked by the camera, and
│   │                 # where it faces -- no GL -- docs/viewer.rst#viewer-walk-route
│   ├── camerapath.py # A timed camera path with look points, read from JSON -- no GL
│   │                 # -- docs/viewer.rst#viewer-camera-path
│   └── adapters/     # One per format: read it, and present it to a viewer
├── windowsystem/     # The window a Context draws in, one module per toolkit,
│   │                 # and choose(): which one a definition opens -- docs/backends.rst
│   ├── base.py       # WindowSystem: the protocol, and the shared main loop
│   ├── glfw.py, glut.py, pygame.py, tk.py, wx.py   # A window through each toolkit
│   ├── egl.py, wgl.py  # No window: a pbuffer on Linux or Windows -- docs/offscreen.rst
│   ├── devicewindow.py  # The targets of the APIs that draw through a device, and the
│   │                 # window system with no window that webgpu and vulkan share
│   ├── vulkan.py     # No window, no GL: a Vulkan device and offscreen targets
│   │                 # for api='vulkan' -- docs/vulkan.rst
│   ├── vulkanwindow.py  # api='vulkan' in a GLFW window, presented to a swapchain
│   │                 # -- docs/vulkan.rst
│   ├── vulkanpygame.py  # api='vulkan' in a Pygame (SDL 2) window with no GL context
│   ├── sdlinfo.py    # An SDL window's native handles through SDL_GetWindowWMInfo
│   │                 # and ctypes: the surface's platform, window and display
│   ├── vulkanwx.py   # api='vulkan' in a wx window with no GL context
│   ├── vulkantk.py   # api='vulkan' in a Tk frame with no GL context
│   ├── gdkinfo.py    # A wx (GTK 3) window's handle with GDK's display, through
│   │                 # ctypes: the surface's platform, window and display
│   ├── presented.py  # PresentedTargets: a device's frames presented into a
│   │                 # toolkit's window; the webgpu and vulkan window systems
│   │                 # of GLFW, Pygame and Qt are built on it
│   ├── webgpu.py     # No window, no GL: a wgpu device and offscreen targets for
│   │                 # api='webgpu', the frame read back -- docs/backends.rst#webgpu-window-system
│   ├── pixelsize.py  # A window asked for in pixels: the toolkit size whose framebuffer
│   │                 # has them on a scaled display -- ContextDefinition.sizeInPixels
│   ├── glfwdestroy.py  # destroy_window: a GLFW window destroyed once the messages
│   │                 # sent to it have been delivered -- docs/backends.rst
│   ├── webgpuwindow.py  # api='webgpu' in a GLFW window: those targets presented to a
│   │                 # surface -- docs/renderapi.rst#webgpu-window
│   └── webgpupresent.py # The surface format and present mode, the copy into a surface and
│                     # keeping it configured: a plain object over device.Surface, no device
├── apioption.py      # The --api option: add_api_argument, apply_api and the
│                     # definition fields that name the graphics API -- docs/viewer.rst
├── atomicfiles.py    # A file or directory written whole or not at all:
│                     # staged beside its path, moved in with one rename, and
│                     # a lock for two processes writing the same one
├── diskcache.py      # What a function generated, kept between runs in the user's
│                     # cache directory: keys from the arguments and the source,
│                     # whole-or-nothing entries of NumPy arrays -- no GL -- docs/diskcache.rst
├── gpuupload.py      # UploadThread: GL work made on a thread of its own through a
│                     # context sharing the window's -- docs/loading.rst#background-uploads
├── warmup.py         # OptionWarmup: boolean options of a definition drawn flipped for a few
│                     # frames after a scene loads, so the key that switches them draws
│                     # no first frame of its own -- no GL -- docs/vulkan.rst
├── gcpacing.py       # Collecting once and freezing what a loaded program holds, so
│                     # a full collection is not in a frame -- docs/viewer.rst#viewer-walk-route
├── hud.py            # Screen-space layout GUINode/GUIBox use (see ui/)
├── textconv.py       # as_str and as_bytes: text and bytes converted for callers
│                     # that accept either
├── noise.py          # Value noise over the ground plane (fbm, ridged): the
│                     # grain landscapes and what is added to them are made
│                     # of -- numpy only
├── outline.py        # The scenegraph as rows, for a tree control -- no GL, no
│                     # toolkit -- docs/embedding.rst
├── lighting.py       # Which lighting rules a scene is drawn by: X3D's for a
│                     # document, the engine's for code -- docs/x3d.rst
├── processexit.py    # Ending the process at once, output and coverage flushed:
│                     # what a capture or a bounded run exits through
├── renderoptions.py  # How a pass reads a rendering feature from the definition
├── nativecore.py     # native/render_core where it is installed and built for this
│                     # engine's INTERFACE; None otherwise -- docs/vulkan.rst
├── screenshot.py     # The F2 key every context binds -- docs/capturing.rst
├── swapcontrol.py    # Waiting for the refresh, for backends that name nothing
├── contextresources.py   # Caches let go of a GL context's names as it dies;
│                         # ContextKey, what a per-context table keys on
├── contextdefinition.py  # The fields a context is configured by
├── context.py        # Context: ContextCore plus the event, camera and scene
│                     # mix-ins, holding a WindowSystem
├── glfwcontext.py, glutcontext.py, pygamecontext.py, tkcontext.py,
│   wxcontext.py, eglcontext.py, wglcontext.py
│                     # Context with one window system pinned, plus the
│                     # *interactive*, *vrml* and *testing* names for it
├── interactivecontext.py  # The event-handler mix-in under its published name
├── vrmlcontext.py    # VRMLSceneMixin: load() and lazily loaded font providers
└── testingcontext.py      # getInteractive(): Context, or one pinned by name
```

- Unit tests are in `tests/unit/`; the runnable demo scripts the visual
  regression suite drives are in `tests/`, and the tutorials among them in
  `tests/tutorials/<path>/`, one directory per path of `docbuild/tutorials.PATHS`
- Shaders are in `OpenGLContext/shaders/` as `.vert` and `.frag` files
- User documentation is `docs/*.rst`; plans are `plans/*.md`

**A capability a game would also want belongs in the engine, not in a demo or
a tool.** If the natural home is a new module, add it to a package that already
owns the subject and add it to the directory map above.


## Rendering Architecture

### Multi-Pass Rendering System

The rendering system uses a **FlatPass** that observes the scenegraph structure and renders objects in multiple passes:

1. **Background Pass** - Renders sky/ground colors or cube maps
2. **Opaque Pass** - Renders non-transparent geometry (front-to-back)
3. **Transparent Pass** - Renders transparent geometry (back-to-front, depth-sorted)
4. **Selection Pass** - Color-based picking using unlit shader
5. **Overlay Pass** - Frame counter, HUD elements

### Shader vs Legacy Rendering

The system supports two rendering modes, controlled by `use_shaders` on FlatPass:

**Shader Mode (use_shaders=True)**:

- `OpenGLContext.passes.pbrpass.PBRPass`
- Uses GLSL shaders: PBR, and X3D's Phong equation for a document's `Material`
- Compatible with OpenGL 3.3+ core profile
- Geometry nodes check `mode.shader_mode` and use VAO/VBO rendering
- Shader program manages uniforms for matrices, materials, lights

**Compatability Mode (use_shaders=False)**:

- Uses OpenGL fixed-function pipeline
- Requires compatibility profile
- Uses `glLight*`, `glMaterial*`, display lists
- Geometry nodes use `glVertexPointer`, `glColorPointer`, etc.
- Solely for testing/demonstrating fixed-function rendering in tutorials/demos/tests

### Key Mode Attributes

During rendering, geometry nodes receive a `mode` object with:

```python
mode.shader_mode       # True if using shader-based rendering
mode.shader_program    # PBRShaderProgram instance (if shader_mode)
mode.matrix            # Current modelview matrix
mode.projection        # Current projection matrix
mode.visible           # True for visible pass, False for selection
mode.transparent       # True during transparent pass
mode.lighting          # True if lighting is enabled
mode._bound_texture_id # Texture ID bound by Shape (for geometry nodes)
```

### Adding Shader Support to Geometry Nodes

To add shader support to a geometry node:

```python
def render(self, mode=None, **kwargs):
    # Check for shader mode
    if getattr(mode, 'shader_mode', False):
        return self._render_shader(mode)

    # Legacy rendering path
    # ... glVertexPointer, glDrawArrays, etc.

def _render_shader(self, mode):
    shader_program = mode.shader_program

    # Switch to appropriate shader if needed
    shader_program.use(lit=True)  # or use_point(), use(lit=False), etc.

    # Set matrices
    shader_program.set_matrices(mode.matrix, mode.projection)

    # A mesh: vertex buffers with their layouts, at the locations
    # scenegraph/vertexsemantics.py declares, and the topology that draws them
    mesh = draws.create_mesh(
        PrimitiveTopology.TRIANGLE_LIST, [(vertex_buffer, layout)], vertex_count)
    mesh.draw()           # binds the vertex array, draws, binds none

    # Cleanup
    mesh.delete()
```

`render.draws` is the only way geometry draws on the GL family; it names no
graphics API, and the GL and GLES backends answer its module-level verbs on the
current backend (docs/renderapi.rst#draws). A WebGPU draw is recorded into a
render pass: `Backend.draws(encoder)` of the `webgpu` backend returns the same verbs
over that pass (`backends/common/passdraws.py`), and `render.backend.current_gl()`
raises for it.

### Shader Programs

* `OpenGLContext.passes.pbrpass.PBRShaderProgram` -- compiles the programs
* `OpenGLContext.passes.shaderpass.SceneShaderProgram` -- its base: uniforms and binding

Manage multiple shader programs:

- `program` - Main lit shader (PBR, and X3D's Phong equation)
- `unlit_program` - For selection/picking and unlit rendering
- `vertex_color_program` - For per-vertex colored geometry (NURBS)
- `point_program` - For PointSet/particles with per-vertex colors
- `line_program` - For IndexedLineSet with per-vertex colors
- `depth_program` - Position-only, for the shadow depth passes

**Attribute locations are fixed, and `OpenGLContext/scenegraph/vertexsemantics.py`
is where they are decided** -- keyed by glTF's vertex semantics, which is the
vocabulary the loaders already speak:

| Location | Semantic | Shader name |
|---|---|---|
| 0 | `TEXCOORD_0` | `aTexCoord` (vec2) |
| 1 | `NORMAL` | `aNormal` (vec3) |
| 2 | `POSITION` | `aPosition` (vec3) |
| 3 | `TANGENT` | `aTangent` (vec4) |
| 4 | `COLOR_0` | `aColor` (vec4) |
| 5-10, 14 | -- | reserved for the per-instance inputs |
| 11 | `TEXCOORD_1` | `aTexCoord1` (vec2) |
| 12, 13 | `JOINTS_0`, `WEIGHTS_0` | `aJoints`, `aWeights` (vec4 each) |

Locations rather than names, because a VAO records locations: with them fixed,
one VAO per geometry serves the lit pass, the unlit pass and the depth pass
alike. Import the `LOC_*` constants rather than writing the number. A program
that owns both its geometry and its shader (the overlay UI batcher, particles,
the vegetation and terrain layers) numbers its own inputs, but must not spell one
of the names above and mean something else by it --
`tests/unit/test_vertex_semantics.py` holds every shader in the package to that.

**Each input in a shader a pass binds says whether it can be drawn without.**
The first word of the declaration's own comment is the marker: `required`, or
`optional` and what the default value means there. An uber-shader declares every
array any geometry might carry and reads most of them only where a uniform says
this one did, so `required` is the short list, and it is what
`report_missing_inputs` names a geometry against
(`passes/shadersource.required_inputs`, `docs/renderpasses.rst`).

```glsl
layout(location = 1) in vec3 aNormal;    // required: shading has no direction without it
layout(location = 3) in vec4 aTangent;   // optional: zero disables normal mapping
```

## Environment

Use the virtualenv at `/workspaces/OpenGL-dev/.venv` for all Python operations. It
is a Python 3.12 environment with OpenGL installed as an editable install from
`pyopengl/`; it is the only interpreter here that imports OpenGL and OpenGLContext.

```bash
source /workspaces/OpenGL-dev/.venv/bin/activate
```

Or run directly with:

```bash
/workspaces/OpenGL-dev/.venv/bin/python <script.py>
```

Do **not** use `../.env` or the project-local `openglcontext/.venv` — neither can
`import OpenGL` in this devcontainer.

## Environment Variables

**Most of these are `ContextDefinition` fields**, and the environment
variable is the field's *default*: a shell variable
still pins a feature for a script or a CI run, while the settings screen
(`OpenGLContext.ui.settings`) writes the field and takes precedence from then on.
The engine reads the environment only through `OpenGLContext.renderoptions`
(and `userpaths` for the platform's per-user directories), which ruff's
banned-api list holds it to; a program pins a variable with
`renderoptions.set_env` / `default_env`, which forget an answer already read
once. The fields are `shadows`, `shadowsSoft`, `shadowCascades`,
`maximumLights`, `bloom`, `ibl`, `iblIntensity`, `transmission`,
`planarReflections` (with the reflection budget: `reflectionViews`,
`reflectionBounces`, `reflectionSeparateViews`, `reflectionAtlas`,
`reflectionMilliseconds`),
`instancing`, `tessellationLOD`, `vsync` and `uiScale`; see
[docs/overlayui.rst](docs/overlayui.rst).

**These are start-up switches, and each is read once.** A pass that changed its
mind mid-session because something else edited `os.environ` would be
unpredictable, and the field is the thing meant to change at runtime. So the
variable settles the default the first time it is asked for — through
`renderoptions.env_flag_once` / `env_number_once`, which is the one place that
memo lives — and the field outranks it from then on. Never read one at import
time: the answer is then frozen before any application or test can set it, and
nothing can reach it afterwards. `renderoptions.reset_env_cache()` clears the
memo, and `tests/unit/conftest.py` calls it around every test.

A value that is neither a yes nor a no is **reported rather than swallowed**:
these variables are how a feature is pinned for a CI run, and a typo that
silently reverses the pin makes that run's result a lie. An unset variable and
an empty one mean the same thing, because that is what an unexported shell
variable expands to.

`uiScale` (env: `OPENGLCONTEXT_UI_SCALE`) is the player's own multiplier on the
overlay's size. It is *on top of* the automatic scaling the window's height
already applies, so a 4K display gets a larger interface without anyone setting
it. Every pixel measurement in the UI — skin insets, widget margins,
`maximumWidth`, grid row padding — goes through that scale; see
`OpenGLContext.ui.metrics`.

### OPENGLCONTEXT_PROFILE

Controls the OpenGL profile used for rendering:

- `core` (default) - OpenGL 3.3+ core profile, rendered through shaders
- `compatibility` - the fixed-function pipeline

```bash
export OPENGLCONTEXT_PROFILE=compatibility
```

All six backends (`glfw`, `glut`, `pygame`, `tk`, `wx`, `qt`) create a real core
context and render identically in one.

**A program that needs a profile declares it**, rather than relying on whoever
runs it to set the variable:

```python
class TestContext( BaseContext ):
    profile = 'compatibility'   # this demo draws with the fixed-function pipeline
```

`Context.profile` is applied over whatever `contextDefinition` the class
declares, so it composes rather than replacing; it settles the OpenGL version to
match; and a definition passed to the constructor outranks both. Declare it for
anything calling `glBegin`, `glVertexPointer`, `glMaterial`, `glLight`, the
matrix stack, display lists, or GLSL's `gl_ModelViewProjectionMatrix` — none of
which exist in core. `Context.resolveDefinition` is where the order is decided,
and every backend calls it before it opens a window, since the profile, version
and buffer formats are all window-creation parameters. See
[docs/profiles.rst](docs/profiles.rst).

**`scripts/profile_sweep.py` compares the two profiles by what they drew.** A
fixed-function call in a core context raises `GLError(1282)`, and the render pass
catches it per node and carries on — so the process exits 0 and the frame is
black. An exit code is therefore not evidence that anything rendered; the sweep
runs every script under both profiles through the auto-exit capture path and
reports the drawn fraction of each capture.

```bash
scripts/profile_sweep.py --out /tmp/sweep            # both profiles, every script
scripts/profile_sweep.py --out /tmp/sweep shader_1.py molehill.py
scripts/profile_sweep.py --report /tmp/sweep/results.json
```

**GL feature floor.** All shaders target `#version 330 core` and the VRML97/base
shader path runs on GL 3.3. The **advanced render paths** — runtime IBL
(`passes/ibl.py`), shadow maps (`passes/shadowmap.py`), bloom and screen-space
transmission — additionally use **immutable texture storage**
(`glTexStorage2D/3D`), which is **GL 4.2 core / `ARB_texture_storage`**. That
extension is present on every desktop GPU driver since ~2012 (integrated Intel/AMD
included) and on macOS 4.1, so it is not a practical restriction, but it means the
effective floor for those paths is GL 4.1 + `ARB_texture_storage`, not 3.3. There
is no per-level `glTexImage` fallback; a driver lacking immutable storage raises
during IBL/shadow setup (IBL then degrades to the analytic path, see
`resolve_ibl_mode`).

### OPENGLCONTEXT_LOD

Distance level-of-detail for procedurally tessellated geometry (teapot, quadrics,
NURBS surfaces). On by default: geometry far from the camera is tessellated (and
cached) more coarsely, scaled by object size. Set to `0`/`off`/`false` to force
full detail at every distance (deterministic output, e.g. reference-image
regression). The finest level (0, close up) is the full tessellation.

```bash
export OPENGLCONTEXT_LOD=off
```

### OPENGLCONTEXT_API

Names the graphics API a context draws with where its definition's `api` names none:
`gl`, `gles`, `webgpu`, `vulkan`, or an API a package registers
(`OpenGLContext.render.api.names()`). Where neither names one the default is `vulkan` on
Windows and Linux and `gl` elsewhere, and a context whose API came from that default takes
`gl` where Vulkan is unusable. `OpenGLContext.render.api.default_api()` is the
one reader: it is read at the first ask, either case is accepted, a value that names
no registered API is logged once and the default is used, and `renderoptions.set_env` is the
call that makes it read again. `OPENGLCONTEXT_BACKEND` names a window system, not an
API. See [docs/rendering-apis.rst](docs/rendering-apis.rst).

### OPENGLCONTEXT_BACKEND

Selects the window system a context opens on where its definition's
`windowsystem` field names none (the field wins; then this; then the user's
`defaultcontext.txt`; then the first that imports, GLFW first -- see
`OpenGLContext.windowsystem.choose` and docs/backends.rst):

- `glut` - Use GLUT/freeglut (default on many systems)
- `glfw` - Use GLFW (recommended for core profile)
- `pygame` - Use Pygame
- `tk` - Use Tkinter, through PyOpenGL's own `OpenGL.Tk.GLFrame` widget. Needs
  no package installed, and needs an X display: Tk has no Wayland backend, so a
  headless machine runs it under `xvfb-run`.
- `wx` - Use wxPython
- `qt` - Use Qt 6 / PySide6, from the separate `OpenGLContext-qt` distribution
  (`openglcontext-qt/`). Needs a Qt platform plugin that gives a drawable GL
  surface.
- `egl` - Offscreen on Linux: no window and no display server (`windowsystem/egl.py`)
- `wgl` - Offscreen on Windows: a pbuffer, no window on screen (`windowsystem/wgl.py`)
- `offscreen` - whichever of `egl` and `wgl` this platform has

```bash
export OPENGLCONTEXT_BACKEND=glfw
```

A program pins one with `ContextDefinition(windowsystem='egl')`, or on its
class with `windowSystemName = 'offscreen'`. See
[docs/offscreen.rst](docs/offscreen.rst).


### OPENGLCONTEXT_STALL_MS / OPENGLCONTEXT_TRACE_STALLS

Diagnostics for a loop that stutters while the frame rate reads healthy. The
frame counter times only the inside of `OnDraw`, only for frames that changed
something, and publishes a *median* — so an application whose simulation lives
in `OnIdle` can crawl at a few updates a second with no number contradicting
another. `OpenGLContext.looptrace` measures wall-clock time per **loop
iteration**, divided among phases that sum to it (`poll`, `handoff`, `repeats`, `idle`,
`wait`, `draw`, and `cascade`/`render` inside the draw).

`OPENGLCONTEXT_STALL_MS` sets what counts as a stall (default 50) *and*
switches logging on; `OPENGLCONTEXT_TRACE_STALLS` logs at the default
threshold. Counting is always on and costs a few clock reads per iteration.

```bash
OPENGLCONTEXT_STALL_MS=40 /workspaces/OpenGL-dev/.venv/bin/python -m twig_bb
# WARNING OpenGLContext.looptrace: main loop stalled 912ms: idle 901ms, render 9ms, poll 1ms
```

Unlike the variables above, these change nothing about what a frame looks like,
so they are **not** in `renderoptions.ENVIRONMENT` and a subprocess capture
inherits them. See [docs/hud.rst](docs/hud.rst) and
[plans/LOOP-INSTRUMENTATION.md](plans/LOOP-INSTRUMENTATION.md).

### OPENGLCONTEXT_STALL_TRACE

Records each slow period to a JSON-lines file, with the main thread's Python
stack **sampled while the stall is happening** — the only way to learn which
code was running, since the stack has unwound by the time the iteration closes.
Sampling is gated on the stall itself, so healthy frames are never profiled.

```bash
OPENGLCONTEXT_STALL_TRACE=/tmp/stalls.jsonl /workspaces/OpenGL-dev/.venv/bin/twig-bb ...
/workspaces/OpenGL-dev/.venv/bin/python -m OpenGLContext.stalltrace /tmp/stalls.jsonl
```

The file is not meant to be read by eye — always go through the reader. Each
record is one *episode* (a whole slow period, not a frame) and leads with a
per-function `self`/`cumulative` tally; the whole stacks under it are the
evidence for that tally, not the answer. `OpenGLContext.stalltrace`.

### OPENGLCONTEXT_TELEMETRY / OPENGLCONTEXT_TELEMETRY_REPLAY

Records a **whole session** to one JSON-lines file: every input the platform
delivered (stamped with the frame that acted on it), every frame's wall-clock
time and phase breakdown, every exception with its traceback, logged warnings,
and the developer overlay's own sections sampled every few seconds. Read it
back with the module; **replay** it to run the session again.

```bash
OPENGLCONTEXT_TELEMETRY=/tmp/session.jsonl /workspaces/OpenGL-dev/.venv/bin/twig-bb
/workspaces/OpenGL-dev/.venv/bin/python -m OpenGLContext.telemetry /tmp/session.jsonl
OPENGLCONTEXT_TELEMETRY_REPLAY=/tmp/session.jsonl /workspaces/OpenGL-dev/.venv/bin/twig-bb
```

`OPENGLCONTEXT_TELEMETRY=1` writes a dated file under the user's app-data
directory; `OPENGLCONTEXT_TELEMETRY_MAX_MB` caps the file (default 128), past
which exceptions and marks still get through. An application switches it on for
itself with `context.startTelemetry(path)` and marks its own events with
`context.mark('level-loaded', map='ztn3dm1')` — a call whether or not anything
is recording. A replay compares those marks with the recorded ones and logs how
the two accounts agreed as it ends, which is how a session says whether it
played out the same way.

Unlike the stall switches these **are** in `renderoptions.ENVIRONMENT`: a
journal names one file for one session, so a subprocess capture that inherited
the name would overwrite its parent's, and a replay drives the camera. See
[docs/telemetry.rst](docs/telemetry.rst) and
[plans/SESSION-TELEMETRY.md](plans/SESSION-TELEMETRY.md).

### OPENGLCONTEXT_SEED

Fixes the session's randomness — `OpenGLContext.entropy` owns one seed per
session, and setting this seeds the ordinary `random` and `numpy.random`
generators from it as well, so a whole run is reproducible. Useful well beyond
telemetry: a reference image whose scene scatters vegetation or throws sparks is
deterministic under a pinned seed.

```bash
OPENGLCONTEXT_SEED=4242 /workspaces/OpenGL-dev/.venv/bin/python -m twig_bb
```

Unset, the engine still chooses a seed for its own **named streams**
(`entropy.generator('trees')`, `entropy.randomizer('bots')`) but leaves the
process's generators exactly as it found them — a library that reseeded them
would silently undo an application's own `random.seed(...)`. Telemetry records
the seed *and* where those generators stood, and a replay puts both back.
Also in `renderoptions.ENVIRONMENT`: a capture that wants a fixed sequence pins
it rather than inheriting one.

### OPENGLCONTEXT_CAPTURE_FPS

What a capture's world clock advances by per frame. A bounded run
(`OPENGLCONTEXT_AUTO_EXIT_FRAMES`) puts the engine's time source on a
`FixedStepClock` starting at zero and advancing one frame's worth per `OnDraw`,
so a scene animated from a `Timer` or a `TimeSensor` reaches the same point on
every machine and the frame read back is a picture of the scene rather than of
how long the process took to start. This names a rate other than 60, or `0` for
a capture that wants to watch real time pass.

```bash
OPENGLCONTEXT_CAPTURE_FPS=30 /workspaces/OpenGL-dev/.venv/bin/python tests/tutorials/nehe/nehe4.py
```

Only what reads `OpenGLContext.events.systemtime` follows — every `Timer` and
`TimeSensor`. A demo calling `time.time()` itself does not, and asks
`systemtime.systemTime()` instead; nor does state advanced from `OnIdle`, which
the main loop calls as often as it has room for. `OpenGLContext.video.clock`.

## Code Conventions

### File Locations

See: [Directory Structure](#directory-structure)

### Writing Style

Use simple, plain-spoken text. Omit needless adjectives and adverbs.

**State facts; never dare the reader to check them.** A sentence that invites
verification — "grep it and see", "count them yourself", "if you don't believe
me", "check the code" — reads as anxiety about being believed, and it makes the
claim *less* trustworthy, not more: nobody hedges a fact they are sure of. It
also wastes the reader's attention on something trivial, which is the opposite
of what documentation is for. Write the fact and move on. This applies to
documentation, docstrings, comments, plans and commit messages alike.

```text
Bad:  The mixer imports no path, no matrix and no listener -- grep it and see.
Good: The mixer imports no path, no matrix and no listener: it is handed gains
      and produces blocks.

Bad:  This really is O(1), honestly -- look at the loop.
Good: This is O(1): the table is indexed, not scanned.
```

The same instinct shows up as defensive padding — "to be clear", "note that
this genuinely does", "as you can verify" — and as needless self-justification
in a report. Cut all of it. If a claim is load-bearing and hard to believe, the
answer is to *state the mechanism* that makes it true, or point at the test that
holds it, not to challenge the reader.

A **pointer** is not a dare: "see `tests/unit/test_x.py` for the cases this
covers" is useful, because it tells the reader where to go for more than the
sentence can hold. The difference is whether the reader is being *offered*
something or being *challenged* to prove you right.

**Never write about this software as a failure or a confession.** It is our own
code, described for someone deciding whether to use it. A feature is not
"unrendered until now", "declared for twenty-odd years and never implemented",
"barely tested", "crude", "naive", or "not really finished" — that is either
history (see below) or an apology, and neither tells the reader anything they can
act on. The tone matters as much as the content: a page that runs itself down
reads as a warning, and the reader takes the warning.

A **limit** is not an apology, and limits must still be stated. The difference is
that a limit is a fact with a boundary the reader can work inside, while an
apology is a judgement on the work:

```text
Bad:  UTF-8 should allow non-English content, but this has never been tested
      beyond the most rudimentary sample content.
Good: The string field is Unicode; what a non-English string renders as is a
      question of the chosen font carrying the glyphs for it.

Bad:  A crude, naive frustum test that really ought to be a proper BVH.
Good: Culling is a per-object frustum test. Scenes of tens of thousands of
      small objects spend measurable time in it; a spatial index would not.

Bad:  Fog is VRML97's own node, declared for twenty-odd years and unrendered
      until now.
Good: Fog is VRML97's own node, with the fields that specification gives it.
```

The same instinct reversed — "blazingly fast", "state of the art", "the right
way to do it" — is equally unwelcome. State what it does and what it costs, and
let the reader judge.

**Comments:** Leave off "what I'm doing" comments in non-tutorial code. Comments should explain a hidden idea, an underlying motivation, or an intention that isn't clear from the code itself.

```python
# Bad: Set the color to red
color = (1.0, 0.0, 0.0)

# Good: Red indicates selection failure in legacy GL implementations
color = (1.0, 0.0, 0.0)
```

**Describe what is, never history.** A docstring is for a reader who
opens the file today with no memory of how it got here. Say why the module/class
exists, what it does for the caller, and where and how it is used. Do **not**
record how the code came to be — that provenance is dead the day it lands, git
blame already keeps it, and it crowds out the description a reader actually needs.

This applies to every docstring, comment and module header **and to the user
documentation in `docs/`**. A user reading `docs/audio.rst` has even less use
for the backstory than a maintainer does: "nothing has ever played them, they
work now" tells them nothing about how to play a sound, dates the page the moment
it lands, and reads as the project congratulating itself. Write what the feature
does and how to use it.

```text
Bad:  pyvrml97 has declared Sound and AudioClip for twenty-odd years and nothing
      has ever played them. They work now:
Good: VRML97's own Sound and AudioClip play, with the fields pyvrml97 declares
      for them:

Bad:  This replaces the frame-rate display FrameCounter used to draw through
      glOrtho, which means nothing in a core profile. It no longer draws.
Good: FrameCounter measures the frame rate and does not draw it: the provider
      reads its number and the HUD puts it on screen. Drawing it from there would
      mean glOrtho, which means nothing in a core profile.
```

Note what survives in each: the *reason* (glOrtho is meaningless in a core
profile) is worth keeping, stated in the present tense as a fact about the code
that is there. It is the narrative around it that goes.

`plans/` is the exception, and the only one: a plan document records what was
decided and what landed, so a status note, a dated entry or a "still open" list
belongs there. Nowhere else.

Phrasings that are always history, never description — if you write one, delete it:

- **Origin of the code:** "Split out of X", "moved from / extracted from Y",
  "promoted to a package", "was part of Z".
- **Review/ticket bookkeeping:** "finding 7c", "(finding 4.14)", "per the code
  review", any bare issue/finding number.
- **A former state or behavior:** "previously this was…", "the old default
  was…", "used to be…", "was doubled, which…", "originally we…".
- **A replaced or rejected alternative:** "replaces the …-lists pattern that X
  used", "instead of the old closure approach", "rather than the previous
  helper", "no longer needs the …". The reader does not care about the design
  that never landed or the one that was removed — describe only the code that is
  there now.
- **Continuity reassurance:** "still works", "keeps resolving", "as they always
  have", "for backward compatibility with the old path".
- **The size of what changed:** "~22% of the god class", "the ~250-line cluster",
  "cut from 1857 lines".

When a *reason* survives the history (why a path is chosen, why a subtle branch
exists), state the reason in the present tense and drop the backstory.

```python
# Bad: "Split out of :mod:`context` (finding 7c): the config factory made up
#       ~22% of the god class and was mostly classmethods with no state."
# Good: "Per-user configuration and backend selection for `Context`: resolves the
#        app-data directory, reads/writes the default-font and default-backend
#        preferences, and loads a backend `Context` subclass from entry points."

# Bad: "The old default (<system-temp>/oglc_gltf_cache) is world-writable and
#       shared between accounts, so another user could pre-seed a cache (finding 4.14)."
# Good: "Cache under the per-user app-data directory, not world-writable system
#        temp, so another account cannot pre-seed an entry this user then loads."
```

### File Locations

The full map is under [Directory Structure](#directory-structure); this is the
short answer for the places a change most often lands.

- Unit tests are in `tests/unit/`; the runnable demo scripts the visual
  regression suite drives are in `tests/`, and the tutorials among them in
  `tests/tutorials/<path>/`, one directory per path of `docbuild/tutorials.PATHS`
- Scenegraph nodes are in `OpenGLContext/scenegraph/`
- Rendering passes are in `OpenGLContext/passes/`
- Shaders are in `OpenGLContext/shaders/` as `.vert` and `.frag` files
- The window systems (GLFW, GLUT, Pygame, Tk, wx, EGL, WGL) are in
  `OpenGLContext/windowsystem/`; `Context` itself is `OpenGLContext/context.py`
- User documentation is `docs/*.rst`; plans are `plans/*.md`

**A capability a game would also want belongs in the engine, not in a demo or
a tool.** If the natural home is a new module, add it to a package that already
owns the subject and add it to the directory map above.

### Geometry Node Pattern

Geometry nodes typically follow this pattern:

```python
class MyGeometry(basenodes.MyGeometry):
    def render(self, visible=1, lit=1, textured=1, transparent=0, mode=None):
        # Early exit if nothing to render
        if not self.data:
            return 1

        # Check for shader mode
        if getattr(mode, 'shader_mode', False):
            return self._render_shader(mode, textured=textured)

        # Legacy rendering path
        # ...
        return 1

    def _render_shader(self, mode, textured=False):
        # Shader-based rendering
        # ...
        return 1
```

### Instanced Rendering

`render()` above is the **per-object** path — one draw per shape. When many shapes
share one geometry (a sphere field, repeated glTF parts, a scatter of props), the
pass collapses them into a single instanced draw instead of calling `render()` once
each. There are two distinct instancing paths, and **neither goes through
`render()`**:

**1. Pass-level automatic batching (the common case).** The pass groups opaque
records that share geometry + a compatible appearance
(`passes/instancing.build_instance_groups`) and draws each group with one
one instanced draw (`draw_instanced_mesh`) — see `_drawInstanceGroup` in
`passes/pbrpass.py`. A geometry node opts in by exposing
two methods; it does **not** touch its own `render()`:

```python
def instanceContentKey(self):
    # Cheap content signature: distinct nodes with an equal key batch together.
    # Boxes of equal size, spheres of equal radius, etc.
    return ('Box', tuple(round(float(v), 6) for v in self.size))

def instanceGPU(self, mode):
    # A separate-VBO _MeshGPU (position=2, normal=1, texcoord=0) that
    # draw_instanced_mesh() can draw. build_mesh_gpu caches it on the context and
    # rebuilds it when a depend_field changes (e.g. size / radius).
    from OpenGLContext.passes.instancing import build_mesh_gpu
    return build_mesh_gpu(
        mode, self, positions, normals, texcoords, indices=None,
        cache_key='instance_gpu',
        depend_fields=('size',))     # names or field objects; names are clearer
```

Working examples: `teapot.py`; `box.py`, `quadrics.py` (Sphere/Cone/Cylinder)
and `indexedfaceset.py` answer their mesh's `instanceGPU`
(`meshgeometry.LevelledMesh`, `MeshDrawn`). The batcher is format-neutral, so VRML
`USE`/`DEF` sharing, glTF shared meshes and `EXT_mesh_gpu_instancing` all feed it.

**2. Node-driven raw-GL instancing (vegetation / terrain).** Nodes under
`scenegraph/vegetation/` and `scenegraph/terrain/` drive core-profile GL directly
inside their own `render()` — their own program, VAO, per-instance buffer and
`draws.draw_*` with instances — bypassing the VRML97/Shape path entirely. They restream
per-frame instance data (camera-following fields) via the shared helpers in
`scenegraph/instancedgl.py`: `InstanceBuffer` (grow-or-`glBufferSubData`, no
per-frame realloc), `setup_instance_attribs`, and the `GLLayer` base, whose
`ensure_gl()` makes the node's GL objects at its first draw (a failure sets `failed`,
so a driver quirk drops the layer instead of crashing the frame) and whose `drawn`
switch leaves a layer undrawn. To compose with the
driving pass's GL state they use the pass's own CPU state memo, not a `glGet`
snapshot: they restore the pass's bound program with `mode.current_program()` and
route face-cull through `passes.instancing.set_cull_state(mode, ...)` (the same memo
`PBRMesh._apply_draw_state` uses), which the pass resets once per frame. Reach for
this path only when the standard batcher can't express the node (dynamic instance
sets, array textures, custom shaders).

### Shape/Geometry Interaction

The `Shape` node handles material and texture setup, then calls `geometry.render()`:

1. Shape sets up material uniforms via `configure_material_from_node()`
2. Shape binds texture and stores ID in `mode._bound_texture_id`
3. Shape calls `geometry.render(textured=True/False, mode=mode)`
4. Geometry can access the bound texture via `mode._bound_texture_id`

## Requirements for New Code

**The goal is perfect code quality, not merely code that runs.** "It works" is the
floor, not the bar. Every one of the following applies to new code before a task is
done:

### Workspace-wide rules also apply

[../AGENTS.md](../AGENTS.md) binds every project here. Three of its requirements
are easy to skip and must not be:

- **Never destroy work to run an experiment.** Do not revert, restore over or
  delete files you did not create this session — no `git checkout HEAD --`, no
  `git clean`, no archive-extract over the working tree — to get a baseline or
  test a hypothesis. Experiment in a `git worktree` or a scratchpad copy, use
  absolute paths for anything that writes files, and remember that untracked
  files (`plans/`, design notes) have no undo. A red test is to be **fixed, not
  attributed**, so the blame experiment that tempts this is never needed.
- **Documentation ships with the change.** New feature, new option, changed
  default, changed public API — update `docs/` (and `plans/` where a design note
  exists) in the same piece of work, and say in your report what you changed.
- **Never copy copyleft code.** Any task that would involve reading a GPL/LGPL/
  AGPL/CC-BY-SA codebase must follow [../CLEAN-ROOM.md](../CLEAN-ROOM.md):
  prefer a non-copyleft source, split the Reader and Implementer roles, and let
  only a spec in [../specs/](../specs/) cross the wall.

### Red/Green TDD

Write the failing test first, watch it fail (red), then write the code that makes
it pass (green). The test must genuinely exercise the new behavior and fail for the
right reason before the implementation exists — a test that was never red proves
nothing.

### Coverage: 100% on new code, 80-100% on existing code

New code is fully covered by tests. Where a line is genuinely impractical to
reach (a defensive branch that needs a broken GL driver, say), cover everything
around it and leave the gap deliberate and explained, not accidental. Existing
code a change touches is held to 80-100%.

```bash
/workspaces/OpenGL-dev/.venv/bin/python -m pytest --cov=OpenGLContext --cov-report=term-missing tests/
```

### Test real machinery, not mocks of the whole world

Tests should drive as much of the actual code path as practical. Do not mock out
the entire world just to assert one line — a test that replaces every collaborator
with a stub proves the stubs work, not the code. Prefer real objects, real
geometry, a real GL context (this container has one — see the top of this file)
over a mock whenever it is feasible. Reserve mocks for the genuinely
hard-to-instantiate edges (a specific GL error, missing hardware, network).

### Types: annotated, mypy-clean

All new code is fully type annotated and passes mypy with the project config in
[pyproject.toml](pyproject.toml). No new `# type: ignore` without a reason, and no
widening the `physics.*` override to escape a real error.

```bash
/workspaces/OpenGL-dev/.venv/bin/python -m mypy --follow-imports=silent OpenGLContext/<path>/
```

**Per path, not the whole package.** `OpenGLContext/` as a whole carries a
backlog of errors, mostly `name-defined` from the star imports in the older
modules. The gate is that the path you touched is clean; do not re-suppress the
backlog package-wide.

### Lint: ruff-clean

New code passes `ruff check` with no warnings under the project config
(`E`/`W`/`F`/`B`).

```bash
/workspaces/OpenGL-dev/.venv/bin/python -m ruff check OpenGLContext/<path>/
```

### Caches

A cache answers what the computation would answer, for every input the
computation reads.

Key on the object, never on `id()` alone. An `id()` is reused as soon as its
object is collected, so a cache keyed on `id(positions)` or on a raw context
address answers a new object with an old object's result. Hold the key object
(a `WeakKeyDictionary`, or the object itself in the key or the entry), or key
on something the object carries that is not reused.

Cover every input. A memo that checks only some of what its answer depends on
keeps a stale answer when one of the others changes: a field of the node
itself, a setting, a scale, a texture edited in place. Compare every input, or
key on a generation count that the scenegraph's field observers bump when any
of them is set -- a `('set', field)` signal through `pydispatch.dispatcher`
(`passes.reflection.mirror_generation` is one), or a `vrml.cache` holder whose
`depend(node, field)` names them (`scenegraph.boundingvolume`).

A cache's tests edit each input in turn and assert that the answer changes,
so an input the key misses fails a test rather than a frame.

### Before a change is finished

The static gates (ruff, mypy, `oglc-check`) catch what the syntax and the
types show. These defect classes they do not, so a change that can introduce
one carries the test that holds it, from `OpenGLContext.testing` (the
conventions are in [docs/testing.rst](docs/testing.rst#conventions)):

- A memo or cache - `check_memo_inputs`, one edit per input its answer is
  made from (`tests/unit/test_memo_inputs.py`).
- Anything drawn every frame - `check_still_frame`: a still scene's second
  frame makes, fills and compiles nothing (`tests/unit/test_still_frames.py`).
- Per-frame work over the scene's objects - `check_scaling` at n and 4n, by
  count where the work can report one, by time under `serial`
  (`tests/unit/test_scaling.py`).
- An optional frame layer - `check_failing_layer`: made to fail, it is tried
  once, reported once and asks for no frames (`tests/unit/test_failing_layers.py`).
- A geometry node or a draw path - `check_mirrored_render`, and a case in
  `tests/unit/test_mirrored_geometry.py` for a new geometry class.
- A numeric entry point - the suite's `numpy_errors = "raise"`, and tests at
  zero, negative, huge and non-finite inputs.
- A module that opens files - the suite's open audit: through the resolver or
  `atomicfiles`, or listed in `open_audit_sanctioned` in `pyproject.toml` with
  the reason its paths are its own.
- A second implementation of one API, or a specification's format - a
  differential test between the implementations, or the specification's own
  sample assets.
- Logic in a window-bound class - hoisted into a plain object and tested
  there.
- A user-visible change - its page in `docs/` updated in the same commit.

### Built and binary files

Do not commit a file that a tool builds from a source in the repository:
compiled shaders (`OpenGLContext/shaders/compiled`), native libraries, wheels,
rendered pictures of a test run. Every version of a binary stays in every clone
for good: 107 built shaders made 145 MB of history. Ignore the
file in `.gitignore`, build it in the release workflow, and make the tests build
it.

Do not commit a binary asset over 1 MB either. Art and worlds go in a content
pack (`release-assets.py`, [docs/contentpacks.rst](docs/contentpacks.rst)) and
reference images in the `tests/reference_images` submodule, which uses Git LFS.
Ask the maintainer before adding a larger file.

After a clone, or after a change to a `.slang` file, build the Slang modules:

```bash
/workspaces/OpenGL-dev/.venv/bin/python -m OpenGLContext.render.slang
```

The test suite does so itself where `slangc` is found.

### Imports

`from x import *` is traditional in this codebase and should **not** be churned out
of *old* code — leave existing star imports alone. In **new** code, prefer explicit
imports; `from OpenGL import GL as gl` (and similar aliased module imports) is the
preferred style where a qualified namespace helps readability.

## Testing

**The test suite must pass. Always. It does not matter who broke a test or when —
if it is red, it is your job to make it green before you are done.** Never dismiss
a failure as "pre-existing", "environmental", "unrelated to my change", or
"flaky". A failure in the full run is a real failure; investigate and fix it (or
fix the test if the test itself is wrong). "It passes in isolation" is not passing
— if a test only fails in the full run, that is a real test-isolation bug to fix,
not to wave away.

### The suite renders offscreen

`tests/conftest.py` sets `OPENGLCONTEXT_HIDDEN=1` and `OPENGLCONTEXT_NO_VSYNC=1`
for the whole session, and both reach subprocess tests through `os.environ` and
survive `renderoptions.clean_environment()` (see `renderoptions.PRESENTATION`).
A hidden window renders and reads back identically, so nothing is traded away —
and several hundred *mapped* windows flashing over whatever you are doing, and
stealing focus while you type, is not something to inflict on anyone.

It also stops swaps blocking: a compositor throttles the swap to its own frame
callback, and a window nothing is showing never gets one.

**Set `OPENGLCONTEXT_HIDDEN=0` to watch a test render** — which is how you find
out why one looks wrong. A scratch script outside the suite has to set both
itself.

**`OPENGLCONTEXT_TEST_WINDOWING=offscreen` runs it with no window at all**, on
the platform's offscreen backend (a WGL pbuffer on Windows), which is what a
machine with no desktop or no GLFW needs. The default is `glfw`, the hidden
window. A test that reaches past the context to the window it came from uses
`testing.glcontext.make_current` / `release_current` / `framebuffer_size`, which
work under both, and one that genuinely asks GLFW about a window skips on
`glcontext.windowing() != 'glfw'`. See [docs/testing.rst](docs/testing.rst).

Order-dependent GL failures are almost always **context/state pollution** between
tests. The fix is better isolation, not weaker assertions: prefer the test harness
that creates a **fresh window/GL context per test** (and tears it down), so no test
inherits another's GL state. Run the *whole* suite after a merge; before a
commit, `--tier commit` (see *How much of the suite*, below).

### Asking for a GL context: `gl_context`

A test that renders in-process asks for the `gl_context` fixture and gets a
hidden core-profile 3.3 window, current for that test and gone afterwards. It
comes from `OpenGLContext.testing.plugin`, which `pyproject.toml` turns on with
`addopts = "-p OpenGLContext.testing.plugin"`, so an application built on the
engine turns the same fixtures on the same way -- see
[docs/testing.rst](docs/testing.rst).

```python
def test_the_glow_spreads(gl_context):
    ...                                   # the context is current here

@pytest.fixture                           # a bigger one, or another profile
def gl_context(gl_window):
    return gl_window('bloom', size=(96, 96))
```

`gl_context_compat` is the compatibility-profile one, for the fixed-function
paths; `gl_window` is the factory both are built on. **Do not hand-roll the
GLFW calls in a test module**: GLFW's window hints are sticky, so a hand-rolled
window gets the context the previous test asked for. `OpenGLContext.testing.glcontext.hidden_window` is
the same thing without pytest, for a module-scoped fixture or a scratch script,
and `gl_available()` answers "can this machine render at all" once for the
process instead of once per test file.

### The tests that need a quiet machine: `serial`

A test that measures against the *clock* rather than against a value passes on
an idle machine and fails on one busy with the rest of the suite --
`test_instancing_performance.py` compares wall-clock frame times with instancing
on and off, and under load the margin between them closes. Those carry the
`serial` marker, so a full run is two passes:

```bash
/workspaces/OpenGL-dev/.venv/bin/python -m pytest tests/unit -q -m "not serial"
/workspaces/OpenGL-dev/.venv/bin/python -m pytest tests/unit -q -m serial
```

The second pass is short and has the machine to itself, which is the whole of
what it needs. The sibling `omi_physics` project marks its own timing checks the
same way, for the same reason.

The marker is for **a wall-clock margin and nothing else**: every other failure
in a full run is a real failure to fix.

**Conformance views are not `serial`.** A capture pins image-based lighting's
adaptation to the frame rate and the shadow cascades
(`renderoptions`/`ibl.ibl_is_adaptive`), and an animated scene entry pins
`anim_time`, so a view renders the same bytes every time. A conformance view
that differs is a regression.

### How much of the suite: `--tier`

The whole unit suite is over 31,000 tests and several CPU-hours, most of it a few
hundred cases that draw a scene on two graphics APIs on the CPU rasterisers.
`--tier` runs a part chosen from `tests/test-costs.json` (docs/testing.rst,
*Tiers*):

```bash
# about a minute: each file's cheapest test and a sample -- while working
/workspaces/OpenGL-dev/.venv/bin/python -m pytest tests/unit -m "not serial" --tier canary
# about fifteen minutes: every test under half a second and a sample of the rest of a minute or less -- before a commit
/workspaces/OpenGL-dev/.venv/bin/python -m pytest tests/unit -m "not serial" --tier commit -n 10 --dist loadgroup
# everything -- after a merge, and in preflight
/workspaces/OpenGL-dev/.venv/bin/python -m pytest tests/unit -m "not serial" -n 10 --dist loadgroup
```

Record the table again (`--record-costs tests/test-costs.json`) after adding
expensive tests.

Run tests from the project root:

```bash
/workspaces/OpenGL-dev/.venv/bin/pytest tests/<testname>.py
```

Many tests are interactive demos that display OpenGL content.

### Automated Test Suite

The automated test suite runs all test scripts in subprocesses with coverage collection:

```bash
# Run every script once, comparing the frames of those that draw with the reference images
/workspaces/OpenGL-dev/.venv/bin/python -m pytest tests/test_all_scripts.py::TestScripts -v

# View the HTML report after tests complete
open tests/report.html
```

The test infrastructure provides:

- **Auto-exit**: Scripts exit automatically after N frames via `OPENGLCONTEXT_AUTO_EXIT_FRAMES` env var
- **Screenshot capture**: Auto-capture on exit via `OPENGLCONTEXT_AUTO_EXIT_CAPTURE_DIR` and `OPENGLCONTEXT_AUTO_EXIT_CAPTURE_NAME`
- **FPS display toggle**: Disable FPS overlay via `OPENGLCONTEXT_DISABLE_FPS_DISPLAY` for clean screenshots
- **Visual regression**: Compare result images against reference images in `tests/reference_images/`
- **HTML reports**: Generated at `tests/report.html` with side-by-side image comparisons

### Test Categories

Scripts are categorized for appropriate testing:

- **Visual scripts**: Produce graphical output; `TestScripts` compares their frame with a reference image
- **Non-visual scripts**: Functionality tests with stdout output (glget.py, boundingvolume.py, etc.) - `TestScripts` checks that they run
- **Platform-specific**: Windows-only (WGL), wxPython, pygame scripts with automatic skip logic
- **Randomized**: Scripts whose captured frame does not follow from the scene,
  marked with `expect_visual_diff` and run for their exit status. A capture
  counts frames rather than seconds, so an animated scene is compared normally;
  what is left here advances its state from `OnIdle`. See
  `RANDOMIZED_SCRIPTS` in `tests/test_all_scripts.py`.

### Unit Test Requirements

**All new functionality must have unit tests before a task is considered complete.**

**Coverage goal:** 100% on new code, 80-100% on existing code (see *Coverage*, above). Use coverage reports to identify uncovered lines and target new test cases accordingly:

```bash
/workspaces/OpenGL-dev/.venv/bin/python -m pytest --cov=OpenGLContext --cov-report=term-missing tests/
```

**Test framework:** Use pytest. A test that renders asks for the `gl_context` fixture (see *Asking for a GL context*); run a test in a subprocess only when it needs a process of its own, such as a demo script or an environment variable read once at start-up.

**Test naming:** Name tests after the use case or condition being tested, not the implementation detail.

Unit tests should:

1. **Verify code execution** - Tests must actually exercise the new code paths. A common failure mode is tests that pass but don't call the code being tested (mocking too much, testing the wrong class, or import errors that silently skip tests).

2. **Test with realistic inputs** - Use inputs that exercise the actual logic, not just edge cases that short-circuit.

3. **Verify outputs** - Assert on actual behavior/output, not just that code didn't crash.

4. **Run independently** - Logic that needs no GL is hoisted into a plain object and tested without a context; code that draws is tested on a real one through `gl_context`.

5. **Review for refactoring** - After tests pass, review for opportunities to create fixtures or helper functions to reduce duplicate code.

**Tutorial code:** Files with embedded triple-quoted strings describing the code at length are tutorials. Do not modify tutorial code as part of test suite changes.

### Testing the compatibility profile

```bash
OPENGLCONTEXT_PROFILE=compatibility /workspaces/OpenGL-dev/.venv/bin/pytest tests/<testname>.py
```

#### wxPython, GTK3 and EGL

wxPython on GTK3 makes its GL context through EGL rather than GLX, and on X11
it may be either. **Do not set `PYOPENGL_PLATFORM` for it.** PyOpenGL's Linux
platform loads both interfaces and probes for the live context
(`OpenGL/platform/linux.py`), so the calls are routed to whichever API owns the
context the toolkit made — naming one pins it and breaks the other. Pinning is
for an offscreen render (`PYOPENGL_PLATFORM=egl`, or `osmesa`), where there is
no toolkit to ask.

Key test files:

- `tests/tutorials/scenegraph/particles_simple.py` - Particle system (PointSet with colors/textures)
- `tests/tutorials/scenegraph/nurbsobject.py` - NURBS with per-vertex colors
- `tests/shader_*.py` - Shader-specific tests
- `tests/lighting_*.py` - Lighting model tests

### Headless / CI rendering

The visual suite renders real frames, so it needs *some* GL target. Without one
it skips every visual test, which reads as green even though nothing rendered.
On a headless runner provide a target explicitly:

- **Offscreen GL:** set `PYOPENGL_PLATFORM=egl` (or `osmesa`). The suite treats
  EGL/OSMesa as a usable display and runs instead of skipping.
- **Virtual X server:** wrap the run in
  `xvfb-run -a /workspaces/OpenGL-dev/.venv/bin/python -m pytest ...`.

Reference images are compared with a **percentage tolerance** (default 2% of
pixels, per-channel delta > 5), not byte-for-byte, because cross-GPU
rasterization, anti-aliasing and gamma differ. The references are drawn on a
GPU: on a CPU rasteriser the scripts and the glTF views are drawn and their
comparisons skipped (`skip_without_gpu` in `OpenGLContext.testing.plugin`; a
whole test that needs a GPU is marked `gpu`).
`OPENGLCONTEXT_CAPTURE_DELAY` (seconds) makes the
pre-capture stabilization wait more generous on slow CI; capture also waits for
a minimum frame count, so it is a floor, not the only readiness signal.

Directional-shadow cascade count is normally fps-adaptive, which makes shadowed
frames nondeterministic. Set `OPENGLCONTEXT_SHADOW_CASCADES=<n>` to pin the
rendered cascade count (bypassing the fps probe) so shadow output is reproducible
for reference-image regression.

## Common Debugging

PyOpenGL raises `GLError` at the failing call while `PYOPENGL_ERROR_CHECKING`
is on, which is its default; a run that sets it to `0` reports nothing. Shader
compilation errors are logged by `PBRShaderProgram.compile()`. Attribute
locations are the `LOC_*` constants of `scenegraph/vertexsemantics.py`. The
shaders read matrices column-major, as contiguous `float32` arrays.
