# Hand-off: full suite and preflight after the 2026-12-26 merges

The container is restarted before these runs. No test has run on the merged `develop` since `traced-glass` went in (`97712d23`).

## What is on develop

- `native-rays` (`90bf3311`) and `traced-glass` (`97712d23`, light followed through glass by rays). The merge had no conflicts. The code is that of the last `traced-glass` commit, `243389c6`; only `plans/` differs.
- `tests/reference_images` is at `9055781` on its `main`, which holds the seven accepted ray-traced pictures.
- Nothing is pushed. `origin/develop` is more than 90 commits behind.

On `243389c6`, ruff, oglc-check and mypy were clean and the 256 ray and glass tests passed. The wider suite did not run on it.

## Before the runs

1. The display. Until the restart `wayland-0` was a stale mount, and tests failed with "Wayland: Failed to connect to display". This prints the GPU where the display works:

   ```bash
   cd /workspaces/OpenGL-dev/openglcontext
   OPENGLCONTEXT_HIDDEN=1 ../.venv/bin/python -c "from OpenGLContext.testing.glcontext import describe_gl; print(describe_gl())"
   ```

   Without a display, `OPENGLCONTEXT_TEST_WINDOWING=offscreen` and `OPENGLCONTEXT_BACKEND=offscreen` run the tests that need no window. Such a run is not the full gate.
2. The checkout. `git status --short` shows an edit to `plans/rust-engine.md` that belongs to someone else. Preflight tags only a checkout with no edits to tracked files, so with it a passing run leaves no `preflight/openglcontext` tag. Its owner decides what happens to it. The untracked `bis.sh` does not matter.
3. The checkouts it imports. `.venv` uses the working copies of PyOpenGL (`78b256d3`) and the other projects.

## The runs

One suite at a time, at most 10 workers (preflight uses 10), in the background, with the log kept. No other GPU work beside it.

```bash
cd /workspaces/OpenGL-dev
mkdir -p verify-logs
.venv/bin/python tools/preflight.py openglcontext --rebuild-env > verify-logs/preflight-openglcontext.log 2>&1
```

Preflight runs lint, oglc-check, the typecheck and the whole suite: the bulk, then the `serial` tests alone. It is the full suite of this project, so a separate run repeats it. `--rebuild-env` is there because sibling projects changed too.

`python verify-everything.py` then runs every project's suite against this engine. PyOpenGL, openglcontext-towns, glisteel and twig-bb have unpushed commits of their own.

## Failures to expect

These pictures differ from references the user has not agreed to replace. Do not bless them:

| View | API | Last difference | Limit |
|---|---|---|---|
| `ResearchVeachAjar` | OpenGL | 3.35% | 2% |
| `ResearchCoffeeMaker` | OpenGL | 2.75% | 2% |
| `ResearchVeachAjar` | Vulkan without rays | 4.46% | 2% |

`ResearchCoffeeMaker` on Vulkan without rays passes against a reference the user rejected. [CAPTURED-REFLECTIONS.md](CAPTURED-REFLECTIONS.md) has the cause and the shelved fix. The gate stays red until the user decides on these three views.

Any other failure is to be fixed. New pictures go to the user before a reference changes.

## Afterwards

- Report the failures by name with the log's path. Do not push, tag or release.
- Delete this file when the runs are done.
