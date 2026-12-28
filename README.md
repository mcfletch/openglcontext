# OpenGLContext

OpenGLContext renders 3D scenes with PyOpenGL, in a window belonging to
whichever GUI toolkit your application already uses. It loads glTF 2.0 and
VRML97 worlds, draws them through a core-profile pipeline with physically based
materials, and lets you walk around inside them with game-style physics and
positional audio.

![A car on a two-lane road through dense forest, seen from behind and above](docs/images/gallery/showcase/glisteel-forest-road.jpg)

*[GLinting Steel](https://github.com/mcfletch/glisteel), a racing game built on
OpenGLContext: a lap of a baked 3D Tiles world, streamed in around the car as it
drives.*

The primary focus of the library has always been to provide a way to create
simple demos and tests for the PyOpenGL library. With the 3.0 release
OpenGLContext is closer to a game engine than a demonstration library.
It is still the primary suite of test cases run to verify PyOpenGL 
behaviour, but it is also a relatively broad framework on which you can
create your own demos or tools.

## What it does

- Renders into six GUI toolkits - GLFW (recommended for core-profile and
  PBR rendering), GLUT, Pygame, Tk, wxPython and Qt/PySide, owning the window
  or embedded as one canvas in a larger application, and offscreen through EGL
  or WGL with no window at all. Backends are plug-ins, so an
  application can register its own.

- Draws with Vulkan (the default on Windows and Linux), desktop OpenGL (the
  default elsewhere and the fallback), OpenGL ES 3 or WebGPU through wgpu.
  The window system chooses where the scene is drawn and the graphics API
  chooses what draws it: `--api {gl,gles,webgpu,vulkan}` on `oglc-view` and the demos,
  `OPENGLCONTEXT_API`, or `ContextDefinition(api=...)`. See
  [docs/rendering-apis.rst](docs/rendering-apis.rst). A package adds another
  API by registering a backend class and a window system, as
  [docs/adding-a-graphics-api.rst](docs/adding-a-graphics-api.rst) describes.

- Loads scenes - glTF 2.0 and GLB with animation, skinning and morph
  targets; VRML97; Wavefront OBJ; and streamed 3D Tiles datasets, from a file or
  over the network. PK3 files with a [secondary package](https://github.com/mcfletch/twig-bb).

- Draws them - physically based materials, image-based lighting, shadows,
  transmission and bloom, particle effects, fog, TrueType text, and instancing
  that collapses repeated shapes into a single draw.

- Lets you interact - click to pick objects in the scene, move through it in
  examine, fly, walk or first-person mode, respond to mouse, keyboard and timer
  events, and put panels, widgets and a settings screen over the top.

- Game-style physics - rigid bodies, collision, joints and gravity zones,
  and a character who walks on the terrain you can see.

- Game-style positional audio - sounds placed in the scene and heard from
  where the listener stands.

- Worlds, not just models - roads swept from a centreline and a
  cross-section, water as still lakes, flowing rivers or choppy weather and as
  a medium you can be inside, streamed 3D Tiles terrain with distance-LOD
  vegetation, and a navigation mesh generated from the collision mesh.

- Rigged characters - skeletal animation with several clips playing at
  once, attachments on a hand, distance LOD, and crowds posed on the GPU.

- Records what it draws - H.264, HEVC, VP9 or AV1 straight from the
  framebuffer to the GPU's video encoder, on a clock that counts frames.

- Viewer Application - `oglc-view model.glb`. With embedded links to sample
  content you can browse through the embedded UI.

| | | |
|:-:|:-:|:-:|
| ![A hillside of firs over undergrowth, seen from standing height](docs/images/gallery/showcase/forest-walk.jpg) | ![A field of a hundred and fifty rigged fox figures, each at a different point in a walk or a run](docs/images/gallery/showcase/crowd.jpg) | ![Inside a Greek temple, looking down the inner colonnade at a painted coffered ceiling](docs/images/gallery/showcase/parthenon.jpg) |
| Half a million instanced trees on a real elevation model | 150 rigged figures posed on the GPU, drawn as one call | A reconstruction walked from the inside |
| ![A city of blocky buildings stretching to the horizon under a clear sky](docs/images/gallery/showcase/tiles-toronto.jpg) | ![A chrome marble on a tilted tiled board of ramps and gaps](docs/images/gallery/showcase/marble-board.jpg) | ![A leather flight helmet with goggles and an oxygen mask, lit from the side](docs/images/gallery/showcase/flight-helmet.jpg) |
| 3D Tiles streamed and refined by screen-space error | Rigid-body physics on a generated board | Physically based materials under an image-based probe |

Every picture here is a frame the engine drew, produced by a recipe declared in
[docs/images/manifest.toml](docs/images/manifest.toml) and run by
`tools/doc_images.py` in the development workspace. What is *in* them is credited
in [docs/images/ATTRIBUTION.md](docs/images/ATTRIBUTION.md).

## Install

Needs Python 3.10+ and a platform with Vulkan 1.3 or Desktop OpenGL 3.3+

```sh
pip install "OpenGLContext[glfw,draco,audio]"
oglc-view model.glb
```

or, with uv:

```sh
uv run --with "OpenGLContext[glfw,draco,audio]" oglc-view
```

On Windows and Linux the default graphics API is Vulkan. It needs the Vulkan
loader and a Vulkan 1.3 driver (on Debian and Ubuntu, `libvulkan1` and
`mesa-vulkan-drivers` or the GPU vendor's driver; on Windows, the graphics
driver) and a PyOpenGL with `OpenGL.vk`. Without them a context that names no
API draws with desktop OpenGL and logs the reason. X3D volume rendering on
Vulkan also needs the `naga` command. See
[docs/vulkan.rst](docs/vulkan.rst).

Physics comes with the install: `pyjoltphysics`, the Jolt Physics engine, is a
requirement. Extras add optional pieces: `audio` for sound you can hear,
`draco` for Draco-compressed glTF, `pygame` and `wx` for those backends,
`webgpu` for WebGPU as a graphics API, and `all` for those together.

## Documentation

[docs/documentation.rst](docs/documentation.rst) is the index — installation,
tutorials, and a page per feature. [docs/structure.rst](docs/structure.rst)
describes how the pieces fit together.

## Development

The 3.0.0 release of OpenGLContext makes use of Large Language models
during the development process. A few of the stand-in models for weapons
were also generated via LLMs.

## Releasing

[.github/workflows/release.yml](.github/workflows/release.yml) runs on every push
to `main`. It compares `__version__` in
[OpenGLContext/\_\_init\_\_.py](OpenGLContext/__init__.py) against PyPI: if that
version is already published the run stops there, and if it is new the sdist and
wheel are built, checked and uploaded. **Bumping the version is what cuts a
release**; a push that leaves it alone does nothing.

The run installs `slangc` and builds the Slang modules first
(`.github/actions/shaders`), since the built shaders are not in version control.
To build a wheel by hand, run `python -m OpenGLContext.render.slang` before
`python -m build`; `scripts/check_release_artifact.py` refuses an artifact
without them.

Three checks stand between the build and the upload — `twine check --strict` on
the metadata, `scripts/check_release_artifact.py` on both artifacts, and a
comparison of the built filenames against the version that was looked up.

The test suite is not among them. It renders real frames and wants a live GL
context, which a stock runner does not have, so **run it locally and confirm it
is green before bumping the version**:

```bash
python -m pytest tests/
python scripts/check_release_artifact.py --source-root . dist/*.whl dist/*.tar.gz
```

Uploading uses PyPI trusted publishing, so no API token is stored anywhere. It
needs a publisher registered on the PyPI project for this repository with
workflow `release.yml` and **the environment field left blank**: the OIDC claim
carries no environment, and a publisher that names one will not match.

## Changelog

### Unreleased

- On NVIDIA with Vulkan, the second lamp, spot light or zone probe of a frame
  is read from its own shadow map or probe layer and not from the third's.
- An EGL context, as an offscreen window has, stays current when a WebGPU
  device is made on its thread.
- **PBR is the only core-profile renderer.** The VRML97 renderer is removed.
  - `renderer='vrml97'` and `OPENGLCONTEXT_RENDERER=vrml97` are accepted, log a
    warning and draw with PBR. A scene built in code changes appearance:
    `lighting='x3d'` with `toneMapping='none'` gives X3D's Phong lighting, and
    `headlight='off'` leaves a scene lit by its own lights.
  - `oglc-x3d-regression` has no `--renderer` option.
  - `passes.shaderpass.VRML97ShaderProgram` is `SceneShaderProgram`, which
    compiles nothing; `PBRShaderProgram` compiles. `pbrpass.renderer_is_pbr`
    and `reset_renderer_cache` are removed. The helper shaders lose their
    `vrml97_` prefix.
  - On a driver with 16 fragment samplers and no cube-map arrays, or lighting
    more than 8 lights, a core-profile context leaves out cube map and 3D
    texture layers and texture projectors, and logs it.
  - PBR reads four 2D `MultiTexture` layers on 16-sampler drivers, draws line sets
    unlit however many share a geometry, and keeps drawing when a helper shader
    does not compile.
- **Vulkan is the default graphics API on Windows and Linux.** macOS keeps
  desktop OpenGL. What to do on upgrading:
  - A program that calls `OpenGL.GL`, `OpenGL.GLU` or `OpenGL.GLUT` declares
    `api = 'gl'` on its context class. Without it such calls reach no GL context
    and most report no error. A class that overrides `Render`, asks for the
    compatibility profile or names `renderer='vrml97'` in its definition is
    given `gl` without it.
  - A program that records video declares `api = 'gl'`, or takes its options
    through `require_recording`, which selects it; `setupRecording` raises on a
    Vulkan context. `oglc-view --capture-video` selects `gl` itself.
  - A program with GLSL shader nodes declares `supportedAPIs = ('gl', 'gles')`.
  - The bakes (`bake_zone_lights`, `bake_probe_grid`, `bake_mirror_probes`,
    `bake_lightmaps`, `capture_cubes`) need a context with `api = 'gl'`.
  - `OPENGLCONTEXT_API=gl` restores the previous default for a run.
  - A context takes `gl`, with a warning, where there is no usable Vulkan
    device, loader or binding, or the window system makes no Vulkan contexts.
    A named `api='vulkan'` raises instead. See
    [docs/rendering-apis.rst](docs/rendering-apis.rst).
  - Debian packages made by `oglc-deb` depend on `libvulkan1` and recommend a
    Vulkan driver.
- The `rayTracing` field, `OPENGLCONTEXT_RAY_TRACING` and the `oglc-raytrace`
  command are removed. `shadowing.method`, `reflections.method`,
  `occlusion.method`, `gi.method` (each `rays`) and `water.traced` trace rays in the
  ordinary Vulkan frame. [docs/vulkan.rst](docs/vulkan.rst).
- The rendering options added since 3.0.0a9 are fields of nine settings nodes
  the `ContextDefinition` holds: `shadowing`, `lights`, `reflections`,
  `occlusion`, `gi`, `water`, `fog`, `quality` and `drawing`, as
  `ContextDefinition(fog={'enabled': True})`. X3D and VRML97 worlds name the
  nodes. [docs/environment.rst](docs/environment.rst).
- One choice replaces each group of switches: `reflections.method`,
  `occlusion.method` and `gi.method` (`off`, `screen`, `rays`),
  `shadowing.method` (`maps`, `rays`), `quality.adapt` (`off`, `resolution`,
  `settings`, `ladder`) and `drawing.depthPrepass`. `rays` on a device with no
  ray queries draws the screen-space effect. Their variables are
  `OPENGLCONTEXT_REFLECTIONS`, `_AO`, `_GI`, `_SHADOW_METHOD`,
  `_QUALITY_ADAPT` and `_DEPTH_PREPASS`; `OPENGLCONTEXT_SSR`, `_RAY_REFLECTIONS`,
  `_RAY_OCCLUSION`, `_SSGI`, `_RAY_GI`, `_RAY_SHADOWS`, `_DYNAMIC_RESOLUTION`,
  `_QUALITY_LADDER`, `_DEPTH_PREPASS_CUTOUTS` and `_DEPTH_PREPASS_AUTO` are
  removed.
- Unused names are removed. Cluster culling: `instancing.cluster_cull`,
  `build_clusters`, `Cluster`, `forget_cull_state` and
  `OPENGLCONTEXT_INSTANCE_CLUSTER_CULL`. `set_anisotropy`,
  `set_diffuse_transmission`, `yeildVertices`, `allIncreasing`,
  `measure_text`, `debugImageTexture`, `getNearFar`, `hasExtension`,
  `appearance_shaders`. In `loaders.tiles3d`: `geomorph`, `grass_tuft`,
  `bush`, `build_forest_patch`, `ground_patch_node`, `ground_patch_split` and
  `textured_ground`.
- `DevicePass.report()` returns what the device pass holds, as a `PassReport`.
- The OpenGL pass holds its shadows and zones as objects (`shadows`,
  `zonePlanner`, `zoneStage`); the probe capture calls are on `zoneStage`.
- The Khronos sample models are read at one commit,
  `loaders.gltf.SAMPLE_MODELS_REVISION`.
- The native core (`native/render_core`) is interface 4: a core built before is
  not used until it is built again. `renderoptions.set_env` switches it on and
  off in a running process.
- Fixed on Vulkan: closing a window after the device timed out leaves what a
  running submission uses; a device lost while polling, acquiring or presenting
  is replaced; a device or resource that cannot be made gives back what it took,
  and the context goes on to its `apiFallback`.
- Fixed: opening a WebGPU window beside a GLX context could abort the process.
- Fixed on OpenGL: picks work with ambient occlusion, screen-space reflections
  or bounce light on; the temporal resolve drops colours that are not finite;
  bounce light follows occlusion maps and clear coats, and a still view goes on
  drawing until it has settled; the filters of reflections and occlusion match
  Vulkan and WebGPU.
- Fixed: two worlds over the same 3D Tiles files no longer share ground meshes;
  particle swarms that are not drawn are dropped; the disk cache makes keys in a
  zipped or frozen application; `CameraPath.to_json` keeps uneven times;
  `lettering.find_font` finds a face by its name.
- The built Slang modules are not in version control. A source checkout builds
  them with `python -m OpenGLContext.render.slang`, which needs `slangc`; a wheel
  carries them.
- OpenGL ES 3 - `ContextDefinition(api='gles')`, `OPENGLCONTEXT_API=gles` or
  `--api gles` draws a scene through OpenGL ES 3.0, 3.1 or 3.2 on the shader
  path, on a window-less EGL context (`egl`) or a GLFW window that asks EGL for
  one (`glfw`). The shader text is the desktop source rewritten for GLSL ES. 21
  parity scenes are pixel-identical to desktop OpenGL on llvmpipe. There is no
  compatibility profile, wireframe and point shading draw filled, and movie
  textures and hardware video recording are not offered. Run on Linux with Mesa;
  ES-only platforms such as ANGLE are not yet run. `docs/rendering-apis.rst`,
  `docs/renderapi.rst`.
- WebGPU - `api='webgpu'` draws through wgpu, which reaches Vulkan, Metal and
  Direct3D 12, with no GL context and WGSL shaders in `shaders/*.wgsl`.
  `pip install "OpenGLContext[webgpu]"` installs wgpu, rendercanvas and GLFW.
  wgpu needs Python 3.11 or newer; on 3.10 the extra installs without it.
  The `webgpu` window system draws offscreen and reads the frame back; the
  `webgpu-glfw` window system presents into a GLFW window. It draws lit
  materials and their glTF extensions, shadows, image-based light, bloom,
  transmission, order-independent transparency, instancing, skinning, planar
  reflections, water, zones, levels of detail, terrain, vegetation, particles,
  Gaussian splats, volumes, text, the overlay UI and picking; the parity scenes
  match desktop OpenGL to 1 of 255 for most. A frame of 150 spheres and a floor
  costs 0.76 to 0.82 ms of CPU time without shadows against 0.65 ms for desktop
  OpenGL, and 1.56 to 1.58 ms with a sun shadow against 0.86 to 0.88 ms. Water,
  volumes and splats cost less on WebGPU. The extra pins `wgpu>=0.33,<0.34`,
  `rendercanvas>=3.0.1,<4` and `glfw>=2.0,<3`. Run on Linux with RADV and
  lavapipe; the GLFW window path has run on Wayland with a Radeon and against
  wgpu's offscreen canvas, and Windows and macOS follow from wgpu's backends and
  have not been run. `docs/rendering-apis.rst`.
- `--api {gl,gles,webgpu,vulkan}` on `oglc-view`, `oglc-x3d`, `oglc-terrain`,
  `oglc-mirrors` and `oglc-lod`, defaulting to `OPENGLCONTEXT_API` and then
  the platform's default. `OpenGLContext.apioption` adds the option to a program of your own. The
  line a `--capture` prints ends with `api=` and the API that drew the frame.
  `docs/viewer.rst`.
- Cheaper desktop OpenGL frames - per-frame uniforms are std140 blocks held in
  buffers, and what a shape draws with is kept on the shape until one of its
  fields changes. A frame of 150 spheres and a floor with a still camera takes
  0.65 ms of CPU time on a Radeon 8060S, with 0.18 ms of GPU wait after it. A
  custom shader that includes the engine's
  `_tonemap_inc.glsl`, `_x3d_fog_inc.glsl` or `_clipplane_inc.glsl` reads
  blocks, not loose uniforms. `docs/renderapi.rst`.
- Missing optional libraries say what to install: `api='webgpu'` without wgpu
  raises `DeviceUnavailable` naming `pip install OpenGLContext[webgpu]`, and
  `api='gles'` where `egl` or `glfw` will not import adds what ES draws through.
  `import OpenGLContext` and every desktop OpenGL program need neither wgpu nor
  EGL. `OpenGLContext[all]` includes `webgpu`.
- The render API is two packages. `OpenGLContext.render` is what the engine
  calls and imports no graphics API. `OpenGLContext.backends` holds one package
  for each API (`gl`, `gles`, `webgpu`), `common` for what the OpenGL ones share,
  and `windowing` for the EGL, GLX, WGL, CGL, GLUT and Tk libraries. A rule of
  the `oglc-check` tool refuses an `OpenGL` or `wgpu` import elsewhere in the
  package. Code that imports from the engine changes as follows:
  - `passes.glstate` keeps `program` and `scissor`. `enabled`, `disabled`,
    `switched`, `cull_face` and `frame_baseline` are pipeline state:
    `render.state.cache().scoped(PipelineState(...))` applies one for a block,
    and a frame starts with `forget()` and `apply(FRAME_STATE)` on the pass's
    `self.pipeline`. `bound_framebuffer` is a render target's pass
    (`render.targets`), which puts the binding and the viewport back as it ends.
    `load_matrix` and `multiply_matrix` are the compatibility profile's, in
    `render.compat`.
  - `capture.presented_buffer` is removed; the buffer a frame is read from is
    the window target's. `capture.read_back_buffer` takes the context as a second
    argument, and reads the window system's frame where the context draws with no
    GL.
  - `Context.drawingPass()` returns the pass that draws a context, and a WebGPU
    context keeps its pass on itself. `passes.renderpass.current_pass()` still
    answers it for a GL context.
  - `Context.backend` is the object that stands for the context's API, and
    `Context.capabilities` is the `RenderCapabilities` of its driver (a WebGPU
    context raises `DeviceUnavailable`). `render.backend.current()` answers the
    backend the calling thread draws with.
  - `passes.tonemapping.upload_display` is `commit_display`, and the loose
    uniform lists `LIGHT_UNIFORMS`, `LightUniforms`, `light_locations` and `FLAT`
    of `passes.volumepass`, `FOG_UNIFORMS` of `scenegraph.instancedgl`, `UNIFORMS`
    of `scenegraph.terrain.ground`, `GL_STAGES` of `scenegraph.x3dshaders` and
    `COVERAGE_ENVIRONMENT` and `INITIAL_ENVIRONMENT` of
    `scenegraph.text.pillowfont` are removed. The values are in the uniform
    blocks of `render.blocks`.
  - `scenegraph.shaders.bind_engine_attributes(program)` is `engine_attributes()`,
    which answers each attribute name and location, and
    `GLSLObject.bindAttributeLocations(program)` is
    `GLSLObject.attributeLocations()`. `GLSLShader.compile()` is
    `stage_source()`; `render.shading.compileProgram` compiles and links.
  - The shadow-map classes hold `target`, a `RenderTarget`, where `fbo` held a
    GL name, and `depth_texture` is a `TextureObject` whose GL name is `.id`
    (`texture` still answers the name). The selection-buffer classes hold
    `color_texture`, `id_texture` and `depth_renderbuffer` as objects of the
    same kind, and their `fbo` is a read-only property. `BloomPass.previous` is
    removed. `PBRPass.batchers` is inherited from `FlatPass`.
  - `Texture.cleanup` is removed, as are `reset_capability_cache` in
    `character.gpuskeleton` and `scenegraph.vegetation.gpucull`,
    and `WRAP_MODES`, `MINIFICATION` and `MAGNIFICATION` of `scenegraph.sampler`.
  - `JointPalette.used` is read-only. `ShaderBuffer.gl_usage()` and
    `gl_target()` are `buffer_hint()` and `buffer_usage()`. `FLAT` of
    `passes.volumepass` is in `passes.volumemath`.
  - `mode.drawnFaces` is `mode.culledFaces`, a `CullMode` naming the faces
    discarded, where `drawnFaces` named the faces kept. `winding.front_face`
    returns a `FrontFace`, `multitexture.fixed_function_mode` a
    `TextureFunction`, `texgen.fixed_function` a `TextureGeneration`,
    `TextureBufferUniform.get_format` a `TextureFormat`, and
    `particles.blend_factors` and `ParticleLook.blendMode` a `BlendState`.
  - `IndexedPolygons.drawTransparent(primitive, mode)` takes a `Primitive`,
    `geometryarrays.bind_named(arrays, vao)` takes the vertex array,
    `instancedgl.upload_fog(fog)` and `apply_views(mode)` take no location
    table, and `setup_instance_attribs(vao, buffer, ...)` takes the array and
    buffer first.
  - The modules of `OpenGLContext.scenegraph` (including `scenegraph.shaders`
    and `scenegraph.text`), `passes`, `debug`, `move` and `context` no longer
    re-export OpenGL names. `from OpenGLContext.scenegraph.shaders import
    glUseProgram` is `from OpenGL.GL import glUseProgram`.

- Planar reflections - a material carrying a `PlanarReflector` is a mirror,
  drawn from a mirrored camera into a shared atlas under a per-frame budget;
  water and polished floors reflect the same way. `oglc-mirrors` is the demo.
  `docs/reflections.rst`.
- Zones - regions of a scene that carry their own image-based light, local
  lamps, ambience and reverb, visibility and gravity, read from glTF's
  `OGLC_zone` extension; `oglc-zones` is the demo. `docs/zones.rst`.
- Several views of one scene - a plan, two elevations and a perspective view
  in one window, with splitters and per-view controls; `oglc-view --views
  quad`. `docs/multiview.rst`.
- Mesh level of detail - glTF's `MSFT_lod` read into `ScreenCoverageLOD`,
  chosen by screen coverage, with octahedral impostors as the coarsest level.
  `oglc-view --pack openglcontext/gallery` opens the demo world.
  `docs/lod.rst`.
- Procedural surfaces - PBR maps for marble, tiles, brick and metals, and
  geometry that wears them by the metre. `docs/surfaces.rst`.
- Engine hooks - glTF's `OGLC_hook` extension places fire, smoke, sparks,
  water and mirrors, with a Blender panel that authors them. `docs/gltf.rst`.
- Collision subscriptions - a callback for a body's collisions, delivered
  once a frame; `oglc-physics-events` is the demo. `docs/physics.rst`.
- Application sounds and area ambience, and `oglc-audio-demo`.
  `docs/audio.rst`.
- Terrain holes, ground relief and stone; vegetation ground cover and plant
  sets. `docs/terrain.rst`, `docs/vegetation.rst`.
- Content packs - release-asset redirects to a CDN are followed for content;
  installs are staged and recorded, so an interrupted one leaves no pack and a
  rebuilt one is fetched again; registry entries are type-checked, `requires`
  is enforced, and plain http needs a digest. `oglc-view` opens an archive's
  `#member` and, with `--pack`, a pack the engine publishes.
  `docs/contentpacks.rst`, `docs/viewer.rst`.
- Overlay UI pointer shapes and tooltips. `docs/overlayui.rst`.
- `castsShadow` on a shape leaves it out of every shadow map.
  `docs/shadows.rst`.
- `OpenGLContext.atomicfiles` - a file or directory written whole or not at
  all, and a lock for two processes writing the same one.
- The documentation is a Sphinx site built by `build-docs.py`, with a page per
  module and the tutorials written from `tests/*.py`.
- Rendering options - `renderoptions.OPTIONS` lists each with its variable and
  default. Reading a `ContextDefinition` rendering field no longer fixes its
  value, `OPENGLCONTEXT_SHADOW_DISTANCE` takes effect, and
  `clean_environment()` removes the adapter choices, `OPENGLCONTEXT_NATIVE` and
  `OPENGLCONTEXT_` names the engine does not list. `docs/environment.rst`.
- Ambient occlusion draws no stripes on open surfaces where the depth buffer's
  steps are coarse.
- WebGPU and Vulkan: a window drawn on demand settles its screen-space bounce
  light; a frame is loading while any of its views is; a shape that cannot be
  built is logged once and tried again when a field of it is set; projector
  pictures are decoded once.
- The OpenGL pass settles a frame's options once, and holds planar reflections
  in an object of their own, `mirrors`.
- `packaging` is a dependency, for content packs' `requires` specifiers.

### 3.0.0a2 to 3.0.0a5

- H.264 recording of the colour buffer on the GPU's own encoder, on a clock
  that counts frames. `docs/recording.rst`.
- Offscreen contexts with no window: EGL on Linux and a WGL pbuffer on
  Windows. `docs/offscreen.rst`.
- Shipping an application - PyInstaller hooks found by entry point, and
  `oglc-deb` for a Debian package of an `/opt` environment.
  `docs/packaging.rst`.
- Session telemetry - a whole session to one file, and replayed from it.
  `docs/telemetry.rst`.
- Water - still lakes, flowing rivers and choppy weather, and a medium you can
  be inside. `docs/water.rst`.
- Content packs - data an application fetches rather than ships: a registry,
  a per-application store, bounded extraction and a download job polled from
  the frame loop. `docs/contentpacks.rst`.
- A `ProgressBar` widget, and height fields that report where the ground is
  not there.

### 3.0.0a1

The major version marks the removals at the end of this entry: several
sub-packages and the visitor-based renderer are gone, so code that imported them
needs changing. Everything else here is additive.

- glTF 2.0, as a loader package (`loaders/gltf/`) and the format the viewer
  leads with: `.gltf`/`.glb`, local or over http(s), with animation, skinning,
  morph targets, sparse accessors, computed tangents and the
  `KHR_materials_*`/`KHR_texture_transform`/unlit/specular-glossiness family.
  `KHR_draco_mesh_compression` decodes when the optional `DracoPy` is installed.
  See `docs/gltf.rst`.

- Physically-based rendering - a metallic/roughness uber-shader and PBR
  render pass, `PhysicalMaterial`, image-based lighting (analytic or a runtime probe,
  with Radiance `.hdr` panoramas), screen-space transmission and emissive bloom.
  `docs/pbr.rst`, `docs/ubershader.rst`.

- Shadow maps, per-light, with cascades for directional lights and an
  fps-adaptive cascade count. Replaces the removed stencil-volume path.
  `docs/shadows.rst`.

- Instanced rendering, automatic: the pass batches shapes that share geometry
  and a compatible appearance into one `glDrawElementsInstanced`, for VRML
  `USE`/`DEF`, shared glTF meshes and `EXT_mesh_gpu_instancing` alike.
  `docs/instancing.rst`.

- One viewer, `oglc-view`, for glTF, VRML97, OBJ and 3D Tiles: format is
  chosen from the source by a registered `SceneAdapter`, so a third party adds a
  format without touching the viewer. It carries a launch menu, a model library,
  and settings and controls screens. `oglc-vrml`
  is removed: use `oglc-view`. `docs/viewer.rst`.

- An overlay UI (`ui/`) - panels, widgets, layout and a skin, drawn in one
  batched call, with a settings screen generated from a node's own fields, a
  console and a key-bindings editor. `docs/overlayui.rst`.

- Rigid-body physics and character movement - collision, gravity, joints and
  gravity zones, stepped by Jolt Physics on its own thread through the
  `pyjoltphysics` package, first-person and examine
  navigation, declared movement modes, and a terrain-walking mode.
  `docs/physics.rst`, `docs/navigation.rst`.

- Terrain and 3D Tiles - an OGC 3D Tiles streaming runtime with
  screen-space-error LOD, async paging and eviction (`docs/tiles3d.rst`);
  splat-textured heightfield terrain, walked (`docs/terrain.rst`); and
  instanced vegetation (`docs/vegetation.rst`).

- Spatial audio - VRML97's `Sound` and `AudioClip` play, alongside glTF's
  `KHR_audio_emitter`, through the `omi_audio` package. `docs/audio.rst`.

- Swept geometry - `Lathe`, `Spiral`, `Screw`, `PolyCylinder`, `PolyCone` and
  VRML97's `Extrusion` generate their vertex arrays with the `opengl_extrusions`
  package, which also provides the constrained Delaunay tessellator that fills
  their end caps. The result is an indexed triangle mesh, so these draw in a core
  profile like any other geometry. `docs/extrusions.rst`.

- Particle systems, fog, and a HUD/debug overlay with frame timing and
  loop instrumentation. `docs/particles.rst`, `docs/hud.rst`.

- Untrusted assets are contained. A document that names external resources —
  a glTF's buffers, images and audio, a 3D Tiles tileset's content and nested
  tilesets — may only reach what its own origin permits: same-origin http(s) for
  a document fetched over the network (re-checked on every redirect hop), and the
  document's own directory for one loaded from disk. Every fetched resource is
  size-capped, and the download cache is per-user rather than in shared
  system temp. The policy lives in one module, `loaders/resolver.py`.

- Packaging modernised - `pyproject.toml` with PEP 639 licence metadata, and
  `scripts/check_release_artifact.py`, which refuses an artifact carrying files
  the source tree no longer has.

- glTF audio codec extensions. A `KHR_audio_emitter` source may offer the same
  sound in Ogg Vorbis through `OMI_audio_ogg_vorbis`, keeping its own MP3 as the
  fallback; the Vorbis is decoded and preferred. Which OMI extensions are
  supported at all is tabulated in `docs/gltf.rst`; the codec rules are in
  `docs/audio.rst`.

- Removed code that nothing reached any more. None of the five GUI backends is
  affected.

  - `browser` sub-package — the unfinished wxPython "browser" shell and the
    VPython-compatible `visual` API (never finished past prototype, see the
    2.0.0c1 note below). The one piece anything outside it used,
    `appdatadirectory()`, is now `OpenGLContext.userpaths`. The `oglc-visual`
    script goes with it.

  - `shadow` sub-package — stencil shadow volumes, which required the
    fixed-function pipeline and an infinite-perspective projection. Dynamic
    shadows are shadow maps (see `docs/shadows.rst`); the `vrml_view_shadow`
    script goes with it.

  - `scenegraph.tree` — the volumetric/space-colonization tree. Shipped
    vegetation is instanced glTF with impostors.

  - The visitor-based multi-pass renderer — `RenderPass`, `VisitingRenderPass`,
    `Opaque`/`Transparent`/`SelectRenderPass`, `OverallPass`, `PassSet` and
    `RenderVisitor`. Rendering has gone through the flat pass
    (`passes/_flat.py`) for some time; these were reachable only from the two
    sub-packages removed above. `renderpass.py` now just selects a flat pass,
    `viewpointbinding.py` just binds the active `Viewpoint`, and `visitor.py` is
    the `find()` traversal. `docs/renderprocess.rst`, which documented the
    removed system, is withdrawn.

  - `DisplayListCompiler` / `DisplayListRenderer` — unreachable: the
    compiler-selection weighting always preferred `ArrayGeometryCompiler` (1.0
    over 0.9), so no `IndexedFaceSet` has compiled to a display list in a long
    time. Display lists themselves remain, for the bitmap font providers that
    use them.

  - `scenegraph.nurbsshader` (superseded by `nurbstess`, which is the one wired
    into `nurbs.py`), `move.fps` (superseded by `move.modes.FPSMode`),
    `passes.flat`, `events.tkevents` and `events.fxevents` (no Tk or FOX
    context exists to reach them).

- `DisplayList.__del__` no longer reports an error when its context has already
  gone away; there is nothing to release in that case.

### 2.0.0c1 -> 2.1.0a1

- PyOpenGL 3.x compatibility

- Support for Numpy

- PyVRML97 project split back out into separate project

- A few more tests/demos

- Register and look up node-types explicitly using plug-in framework.

- Register and look up context-types explicitly using plug-in framework.

- Expose scripts for `vrml_view` and `choosecontext`.

### 2.0.0b1 -> 2.0.0c1

Refactoring and code cleanup:

- Major scripts moved to the `bin` subdirectory.

- Contexts now have classmethods for their "main" functions.

- Scripts to choose the default context class and font.

- Application data directory now hidden on non-Win32 platforms
  (`.OpenGLContext` instead of `OpenGLContext`).

- Mechanism for specifying context attributes (size, depth, buffer type,
  etceteras). See the `contextdefinition.ContextDefinition` Node-class for
  details.

- Default `getScenegraph` implementation of `getattr(self,'sg',None)`.

- Force flush before swap buffers (attempt to compensate for rendering
  artefacts on Linux).

Non-standard `MouseOver` node for constructing buttons.

- PyGame interactivity fixes

  - Work on making the PyGame interactions, particularly keyboard repeats, act
    in the same way as the keyboard interactions under wxPython and GLUT

- `wxTestingContext` icons

  - wxPython testing context now has icons set for the frame so that it isn't
    showing the (ugly) default windows icons.

- A few more tests/demos

  - `wx_with_controls.py` — demo of wxPython context + interacting control
    outside the context

  - `arbwindowpos.py` — ARB extension for pixel-level positioning of bitmap
    position within the rendering window

- Resources directory w/ OpenGLContext icons for easy import

- Dispatcher module completely factored out into the SourceForge pydispatcher
  project.

- Switched `registerCallback` to using class-methods, switched demo to using
  those methods to allow non-context-dependent registration of mouse events.

- Refactoring of mouse-based events, addition of code to allow "captured" and
  "bubbling" events (parent recieves events before/after children and can
  cancel further propagation).

- Bug Fixes:

  - Try `ImageTexture` stub when PIL not available

  - Workaround for strange bug with wxPython where the main thread appears as
    two different objects, depending on whether it's in a callback or not.

  - Test for bugs in PyOpenGL's feedback mode operation

- Additionally, some work has been done on the `browser` sub-package, but it is
  still not finished to even prototype stages yet. It may, however, be useful
  as a source of sample code to some people.

### 2.0.0a4 -> 2.0.0b1

- Optimization and accelerator modules:

  - The entire rendering pipeline has been noticeably sped up, with a number of
    key performance bottlenecks rewritten using C modules (which should compile
    on any Python+Numeric setup).

- Frustum Culling:

  - Bounding box calculation for common geometry types, including caching and
    automatic updating of bounding boxes.

  - Frustum extraction from model view matrix.

- Polygonal and Bitmap Text (TTF):

  - Use of (new) ttfquery package based on the fonttools package allows
    scanning for system fonts (or fonts in a given directory) and doing
    primitive face-name matching for those fonts. Uses direct extraction of
    font outlines for polygonal text.

  - Context customization point for setup

  - Eliminated `BitmapText` node, use `FontStyle.format ='bitmap'` instead.

- All rendering methods and functions are now given a "mode" argument, and
  generally pass that argument to the functions they call to provide access to
  the current renderpass, context, etc.

- GLE-based extrusion geometry types added

- Added object for managing initialized extensions for a given context

- Added some utility mechanisms for dealing with parametric equations of planes
  expressed as 4-item arrays.

- Switch to using Mip-mapped textures by default

- Polygon tessellation code reworked and generalized (used by the polygonal
  text engine, for instance).

- Added (disabled) code to use display lists instead of array geometry for
  rendering indexed face sets.

- Broke out vertex and polygon classes from IFS module

- wxPython context:

  - Added wants-chars style to work properly in panels

  - wxPython context should also be somewhat more stable, particularly when
    used with Python 2.2.3. Workarounds for Python 2.2.2 bugs are still in
    place, but they do not guarantee that no errors will occur, merely reduce
    the likelihood when using Python 2.2.2.

  - Added ability to provide an OpenGL `attribList` for `wxContext`.

- Bug Fixes (too many to list everything):

  - Textures and display-lists in particular have significant bug fixes checked
    in. Many of these were simply making the objects context-specific. Also
    caught strange bug where display list creation is returning 0 rather than
    raising exceptions.

  - Textured transparent geometry (i.e. geometry whose textures have Alpha
    channels) are now rendered during the transparent rendering pass, rather
    than the opaque rendering pass.

  - Fix for unlit textured geometry not showing white as base colour.

  - `TextureTransform` logic bug eliminated (was occasionally leaving the
    texture transform active).

  - The cache API is now easier to use, and hopefully will not be triggering
    Python 2.2.2 errors anymore.

  - Python 2.3 compatibility revisions

  - Removed premature optimisation which was eliminating USE'd transparent
    shapes even though the matrices were different.

  - Fix for `build_normalPerVertex` to properly build the normals (produces
    true smoothing, rather than the rather strange looking results of the
    previous version).

### 2.0.0a3 -> 2.0.0a4

- PROTOs:

  - Initial support for prototyped nodes added, which allows for loading a
    wider swath of VRML content. No support for EXTERNPROTO as-of-yet.

  - Refactored `vrml.vrml97.prototypes` into `vrml.route` and
    `vrml.vrml97.script` modules

- Events:

  - Partial rework of the mouse-events API to allow the events to be handled
    during the event-cascade, addition of support for event-cascade deferal of
    event processing to eventhandler mix-in and Context classes.

  - Addition of support in the event base class for tracking visited node/field
    combinations, calling of base-class initializer from the sub-class
    initializer's.

  - ROUTEs are now active for fields

  - IS mappings now work for PROTO fields (sub-class of ROUTE)

  - Introduction of `Event` class in the vrml package, should become the
    base-class for `OpenGLContext.events.event`

- Cleanup of bugs in `Shape`, `Switch` and `WGLFont` where corner-cases were
  not properly caught (e.g. no geometry, `whichChoice` out-of-bounds, no text
  on a line)

- `IndexedFaceSet`:

  - Reworked generation code extensively, now supports colour-per-face and
    normal-per-face modes of VRML97

  - Added a few sanity checks as well.

- `PixelTexture` node added.

- Preliminary `Cylinder` and `Cone` implementations.

- Stub implementations of `LOD`, `Inline` and `Billboard` nodes.

- Fix for transparent-geometry rendering (depth-buffer-testing enabled).

- Consolidated `vrml.node` and `vrml.vrml97.node` into `vrml.node`. Moved
  fieldtypes to `vrml` package instead of VRML97 package

- Made default testing-context preference-sequence wx, Pygame, then GLUT

- Made all Bindable types also act as Children, since they are present in the
  scenegraph hierarchy.

- Fix for parsing hexidecimal-encoded SFImage fields (as seen in
  `PixelTexture`s).

- Work-around for Python 2.2.2 calling of receiver methods in dispatcher.

- Considerably more robust `getField` implementation in `protofunctions`

### 2.0.0a2 -> 2.0.0a3

- Major Documentation updates (almost all doc-strings are updated in all
  modules).

- Loaders:

  - Fixed bug with local-file loading where a local-file combined with the url
    `../` would give a result of: `z:../` , we now create a file-path url in
    cases where a local-file is loaded.

  - Moved `vrml2pklgz` script to loaders module.

  - Re-added "dump" method to VRML97 loader.

- ViewPlatform:

  - Fix for the `straighten` method

  - Elimination of `distance` attribute

  - Switch to new-style classes

  - Loosening of the API for `setPosition` and `setOrientation`

  - Fix for bug in the "forward" method

  - Mix-in:

    - Eliminated `trackball` attribute and `unProject` method, commented out
      the unused slider interface

- Minor tweaks/optimisations to `vectorutilities`.

- Nodes:

  - Changed `Node.externalURL` back to a simple attribute value of the class
    (bug-fix)

  - Made `SFNode` and `MFNode` donate `rootSceneGraph` to children without them
    when values are set.

  - Eliminated unused `WeakMFNode` field-type

  - Fixed bug in `WeakField` implementation (returned a weak reference)

  - Added a `bound` field to `CubeBackground`.

  - Fixed inheritence for `WeakSFNode`, eliminated cube-background work-around
    for `rootSceneGraph` tracking.

  - Texture/ImageTexture:

    - Refactored PIL texture conversions

    - Fixed typo/copying bug in `Texture.__del__`

    - Fix for image loading (default `baseURI` re-instated), reduced levels on
      a number of log messages

  - Fix for cube-background render when last `glColor` set the color to black.

  - Added fields `Background` to shadow those in `CubeBackground` which prevent
    `ImageTexture` objects being linearised to VRML97 where they shouldn't be.

- Complete rework of the `field.Field` implementation to eliminate the seperate
  "fieldtype" objects in favour of making fieldtypes the actual type (class) of
  the field. [ MAJOR CHANGE ]

- Unused methods deleted from `OverallPass`

- Fixed bug in the `builtin( )` function, it would only properly report for
  Nodes before, instead of working for both Nodes or prototypes/classes.

- Events:

  - Eliminated use of Start and Stop Timer Events as parents for Pause and
    Resume events

  - `InternalTime`'s now generate `FractionalEvent`s in a few more places.

  - Moved the examine manager to the events package

  - `EventManger.registerCallback` raises `NotImplementedError` instead of
    `SystemError` if a sub-class doesn't implement the method.

  - Minor cleanup in `Event` and `EventHandler` classes

- Switch a few classes to being new-style classes.

- Testing Code:

  - `ambient_only` made a sub-class of the `vrml_view` test

  - Removed obsolete glut stencil buffer test script

### 2.0.0a1 -> 2.0.0a2

- Made `scenegraph.regDefName` de-register references to the object by it's
  previous `defName` if possible.

- Added PROTO name declaration to `BitmapText`

- Changed `NurbsTrimmedSurface` name to `TrimmedSurface` to follow the
  nurbs-extension naming scheme

- Added `standardPrototype` function to `loaders.vrml97` to allow for
  programmatic registry of standardPrototypes for the loader

- Documentation updates.

- A few setup and manifest changes.

- Added a texture-specific log to the `debug/logs` module.

- Addition of "root" protofunction for getting the root scenegraph for a node
  (doesn't currently support automatically setting the root field for children,
  however)

- Elimination of weakref dicts for implementating scenegraph, uses
  protofunctions instead

- Elimination of "DEF" and "PROTO" references in favour of
  `protofunctions.defName` and `protofunctions.protoName`

- Image and Texture Loading:

  - Initial support for loading textures across the network, basically it's the
    original VRML97 loader with a bit of refactoring to support both images and
    scenes.

  - Caching textures (only creating a single OpenGL texture if there are
    multiple `ImageTexture`s which use the same PIL image)

  - PIL paletted texture -> RGB

  - PIL resize of non-power-of-two textures

- IFS Tesellation — commented out debugging code when IFS runs out of vertex
  indices before it runs out of other indices, just considers itself done now
  (lets some malformed content load)

- `.cvsignore` files added throughout

- Added missing attribution for glprint test
