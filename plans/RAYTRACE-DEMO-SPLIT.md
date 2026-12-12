# Raytrace demo split

Decision: the petrol-station, bridge, garden and day-town scenes leave the
engine package and become the project `openglcontext-raytrace-demo`.

## What moves

`OpenGLContext/bin/showcase/` is 12.8k lines in 28 modules and an `assets/`
package of 17 modules (cars, lamps, figures, vegetation, shop, signs, pumps,
bikes, furniture, props, wheels, people, sheet, kit, materials, textures),
plus `paths/*.json` camera paths.

| Moves | Stays in OpenGLContext |
|---|---|
| scenes: station, layout, bridge*, garden*, daytown, skyline, cast, mast, viaduct, ground, signs, flatten | every engine capability the scenes call: scenegraph facade, interiors, vegetation wind, character routes, animation LOD, population, WaterStyle, Weather, device pass, Rust core |
| `assets/` and `paths/` | |
| commands `oglc-showcase`, `oglc-bridge`, `oglc-garden` | |
| the 14 `tests/unit/test_showcase*.py` files | |
| `docs/showcase.rst`, `plans/RT-SHOWCASE-SCENE.md` | |

## What the engine tests use from it

Three engine test files import showcase modules and need a replacement that
lives with the engine:

- `tests/unit/test_population_render.py` uses `assets.figures`.
- `tests/unit/test_vulkan_ray_proxy.py` uses `build` (pooled shapes), two tests.
- `tests/unit/test_vulkan_lod.py` uses `build` (pooled shapes), four tests.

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
