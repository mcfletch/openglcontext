# People editor spike

A window with sliders on the left and a MakeHuman body, shaped live, on the right. It is a spike
for [plans/PEOPLE-GENERATION.md](../../plans/PEOPLE-GENERATION.md): it exists so the sliders,
the update speed and the look of the generated body can be judged by hand. It has no clothing,
hair, rig or animation.

## Run it

```bash
cd openglcontext/spikes/people
/workspaces/OpenGL-dev/.venv/bin/python fetch_data.py     # once: about 45 MB of CC0 MakeHuman data
/workspaces/OpenGL-dev/.venv/bin/python editor.py
/workspaces/OpenGL-dev/.venv/bin/python editor.py --set gender=1,age=0.8,weight=0.7
/workspaces/OpenGL-dev/.venv/bin/python -m pytest .       # from openglcontext/: pytest spikes/people
```

- Left drag turns the figure; the wheel zooms; the camera re-frames when the height changes.
- The tabs on the left are Basics (the macro sliders and ancestry), Head, Face and Body (detail
  sliders). Turntable spins the figure. Reset returns every slider to its default.
- The status line shows the figure's height, the time of the last reshape and the skin chosen.
- `--set name=value,...` starts from values; field names are the slider keys in `controls.py`
  (for example `nose_hump_decr_incr=0.8`). `--zoom 0.4` starts closer.

## What it does

| File | Job |
|---|---|
| `bodyshape.py` | Reads the `hm08` base mesh and MakeHuman targets and applies them in NumPy. The macro scheme comes from `macro.json`, the detail scheme from `target.json`. No GL |
| `controls.py` | One node whose fields are the sliders, with `UI_HINTS`; `ui.generate.page_for` builds each tab from a subset of the fields |
| `editor.py` | The window: a non-modal side panel, a `PBRMesh` rewritten with `set_vertices`, a skin picked from the MakeHuman pack by age band, ancestry and gender |
| `fetch_data.py` | Sparse checkout of MPFB's data directories into the user cache |
| `test_bodyshape.py` | The shape code against the data: macro weights, files, heights, details, normals |

The data is MakeHuman's, released CC0 1.0 (`LICENSE.md` section C of the MPFB checkout). MPFB's
Python is GPL-3.0 and is neither read nor run. The shorts and chest band are painted into the skin
texture by a rule over the base mesh, to keep review images plain; they stand in for the garment
system and are not part of the design.

## Measured here (AMD integrated GPU, hidden GLFW window)

| Step | Time |
|---|---|
| Shape the body, targets cached | 4.5 ms |
| Read one target not yet cached | about 40 ms |
| Read all 348 macro targets | 1.9 s, 200 MB |
| Read one skin (4 MB PNG, resize to 1,024) | about 150 ms |

The editor reads the macro targets and the 18 skins on a thread at start, so a drag does not stall.
Until that finishes the status line says "loading targets".

## Review notes

Things to judge by hand, and the ones already visible:

- Height 0 to 1 spans 1.37 m to 2.44 m for an adult man. The slider is unitless, so a world's range
  (a commoner is 1.55 m to 1.9 m) has to be a mapping from metres to the macro.
- The three ancestry sliders are independent and normalised behind the scenes. Moving one does not
  move the others on screen, which reads as a bug. One control that edits the mix (three linked
  sliders or a triangle) would show what is applied.
- The tab strip is four full-width buttons with no selected state. A tab bar is a missing widget.
- 41 sliders is too many to scan. The pages group them, and presets and a randomise button would
  make the first minute of use quicker.
- A slider shows its number only. Units and the named ends ("female / male", "decrease /
  increase") are in the data and would help.
- There is no undo, no save, no per-slider reset.
- Sliders at the extremes of the detail range produce artifacts in the mesh (see the plan's linear
  sum risk); the sliders have no soft limit.
- The helper eye spheres take the eye patch of the skin texture. Eye colour is not a control.
