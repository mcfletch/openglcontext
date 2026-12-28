# Raytrace demo split

Status: landed on the engine branch `demo-split` (2026-12-12). What landed is
under [What landed](#what-landed).

Decision: the petrol-station, bridge, garden and day-town scenes leave the
engine package and become the project `openglcontext-raytrace-demo`.

The new project is not part of OpenGLContext and is licensed CC0 (decided
2026-12-12), unlike the BSD engine packages. Nothing the scenes need stays
behind in the engine except through public API.

## What moves

`OpenGLContext/bin/showcase/` is 12.8k lines in 28 modules and an `assets/`
package of 17 modules (cars, lamps, figures, vegetation, shop, signs, pumps,
bikes, furniture, props, wheels, people, sheet, kit, materials, textures),
plus `paths/*.json` camera paths.

| Moves | Stays in OpenGLContext |
|---|---|
| scenes: station, layout, bridge*, garden*, daytown, skyline, cast, mast, viaduct, ground, signs, flatten | every engine capability the scenes call: scenegraph facade, interiors, vegetation wind, character routes, animation LOD, population, WaterStyle, Weather, device pass, Rust core |
| `assets/` and `paths/`, `assets/gltfcars.py` (the modelled cars read from `.glb` files, `--cars DIR`) | |
| commands `oglc-showcase`, `oglc-bridge`, `oglc-garden` | |
| the 15 `tests/unit/test_showcase*.py` files, `test_showcase_gltfcars.py` among them | |
| `docs/showcase.rst`, `plans/RT-SHOWCASE-SCENE.md` | |

## What the engine tests use from it

Three engine test files import showcase modules and need a replacement that
lives with the engine:

- `tests/unit/character/test_population_render.py` uses `assets.figures`.
- `tests/unit/backends/vulkan/test_vulkan_ray_proxy.py` uses `build` (pooled shapes), two tests.
- `tests/unit/backends/vulkan/test_vulkan_lod.py` uses `build` (pooled shapes), four tests.

Each becomes a small fixture under `tests/helpers/` that builds the same
pooled shapes from engine API, so the engine suite no longer imports a demo.

## What else references it

- `pyproject.toml`: three script entries and the `bin/showcase/paths/*.json`
  package-data line.
- 109 lines in `docs/` outside `showcase.rst` (guide pages and the Vulkan
  page link to it); each becomes a link to the new project or is dropped.
- `tests/test_all_scripts.py` and the roster scripts name no showcase module.

## Order

1. Wait for the Caramon car work to land on the engine branch, so the car and
   lamp modules move once, in their final shape.
2. Create the project from the "New Projects" rules in the root CLAUDE.md:
   `pyproject.toml` with ruff and mypy, CI, submodule, uv sync.
3. `git mv` the scenes, assets, paths and tests; keep history with
   `git log --follow` in the new repository by filtering the subtree.
4. Anything a scene reaches for that is not public engine API becomes public
   API in OpenGLContext first, with its own test and docs.
5. Replace the engine test imports with helper fixtures.
6. Re-point the docs and the three commands; run the engine unit suite and the
   new project's suite.

## Cars

The modelled cars are the `.glb` files `blender-vehicles` writes (a separate
repository, a submodule of the workspace). Its scripts are GPL-3.0-or-later
because they drive Blender's API; the models are not bound by that. The
project reads the files from a directory (`--cars DIR`) and holds none of them
in git. Open: the licence of the `.glb` files, which the project would
distribute under CC0 if their author licenses them so, and how they reach a
user (a content pack from `release-assets.py`, `docs/contentpacks.rst`).

## What landed

The project is the checkout `openglcontext-raytrace-demo`, a submodule of the
workspace with no remote repository yet. Its history is the 170 commits of the
moved paths, taken from `vk-round13` at `3a89025e` by a rewrite that keeps the
scenes, assets, camera paths, the 15 test files, `docs/showcase.rst`,
`plans/RT-SHOWCASE-SCENE.md`, the four showcase pictures, the bridge and garden
pictures and the two profiling scripts, and renames them into
`src/openglcontext_raytrace_demo/`, `tests/`, `docs/` and `scripts/`; four
commits on top make the package, the metadata, the car pack and the recording
script.

| Item | State |
|---|---|
| Public API only | Every OpenGLContext name the scenes and tests use is public. The scenes reached five private names; the engine now has `Population.is_driven`, `driven_rows`, `walker_of`, `is_carried` and `track`, and `AnimationMixer.apply(adjust)`, and the project uses those and the existing `blended_pose`, `skins` and `HDRBackground.panorama`. |
| Engine tests | `tests/helpers/pooled_shapes.py` (`static_shape`) and `tests/helpers/rigged_figure.py` (a skinned figure with an `Idle_Loop` clip built in memory) replace `build` and `assets.figures` in `test_vulkan_ray_proxy.py`, `test_vulkan_lod.py`, `test_population_render.py` and `test_vulkan_stored_figures.py`. The population tests now run where there is a Vulkan device, whether or not the roster of figures is generated. |
| Documentation | `docs/showcase.rst` and its toctree entry left. The pages that cite the scenes name the project in plain text. `docs/vulkan.rst` and `docs/documentation.rst` say where the commands are. |
| Figure and profiling scripts | `scripts/frame_figures.py` and `scripts/gpu_pass_profile.py` moved with the scenes. `docbuild/framegraph.py` keeps the catalogue, the diagram and the table; the recording of the hero frame is `scripts/record_frame_passes.py` in the project. |
| Cars | The project reads the `blender-vehicles/cars` pack from the content store of the `blender-vehicles` application (`assets.carpack`), with `--cars DIR` and `--procedural-cars`. |

The `.glb` files of the cars are CC0, by the blender-vehicles project; the project's README gives the licences.
