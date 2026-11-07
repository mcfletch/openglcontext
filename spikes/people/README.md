# People editor spike

A window with sliders on the left and a dressed, animated MakeHuman figure on the right. It is a
spike for [plans/PEOPLE-GENERATION.md](../../plans/PEOPLE-GENERATION.md): it exists so the sliders,
the update speed, the clothing picker and the animation controls can be judged by hand, and so the
generator's output can be shown to work with the engine's `CharacterModel`.

## Run it

```bash
cd openglcontext/spikes/people
/workspaces/OpenGL-dev/.venv/bin/python fetch_data.py     # once: about 75 MB of CC0 MakeHuman data
/workspaces/OpenGL-dev/.venv/bin/python editor.py
/workspaces/OpenGL-dev/.venv/bin/python editor.py --set gender=1,age=0.8,outfit=male_elegantsuit01,clip=Walk_Loop
/workspaces/OpenGL-dev/.venv/bin/python generate.py person.glb --set gender=0,outfit=female_casualsuit02
/workspaces/OpenGL-dev/.venv/bin/oglc-view person.glb --animation Walk_Loop
cd ../.. && /workspaces/OpenGL-dev/.venv/bin/python -m pytest spikes/people
```

- Left drag turns the figure; the wheel zooms; the camera re-frames when the height changes.
- Tabs: Basics (macro sliders and ancestry), Head, Face, Body (detail sliders), Outfit (hair, outfit,
  shoes, hat), Animation (clip, playing, speed). Turntable spins the figure. Reset returns every
  slider to its default. Export .glb writes `person.glb` in the working directory.
- `--set name=value,...` starts from values; names are the slider keys in `controls.py`
  (`nose_hump_decr_incr=0.8`, `hair=long01`, `clip=Sprint_Loop`). `--page`, `--zoom` and `--focus`
  choose the tab and the camera.
- The clothing is the pack's modern clothing (suits, shoes, a fedora, ten hairstyles), standing in for
  period clothing. It needs `blender-asset-packs/makehuman_system_assets_cc0.zip`. The clips need
  `grass-clumps/ual/male_character_ual.glb`.

## What it does

| File | Job |
|---|---|
| `bodyshape.py` | Reads the `hm08` base mesh and MakeHuman targets and applies them in NumPy. The macro scheme comes from `macro.json`, the detail scheme from `target.json`. No GL |
| `clothing.py` | Reads `.mhclo` garments and hair: each vertex bound to three base-mesh vertices with weights and an offset, scaled by the body's own dimensions. `fit(positions)` is a gather and a sum. Also the body vertices a garment hides |
| `rigging.py` | MakeHuman's `game_engine` rig as VRM-named bones with identity rest rotations; joints are the centres of helper vertex groups, so they follow the shape. Skin weights from the rig's weights file, garments' weights blended from the vertices they are bound to. CPU skinning |
| `motion.py` | The Quaternius clips (43) retargeted onto the rig with `grass-clumps/retarget.py`, once; hips travel scaled by hip height; in place |
| `figure.py` | A shaped, dressed, posed figure as arrays: parts with rest positions, normals, influences and triangles. No GL |
| `export.py` | A figure as a skinned `.glb` with its textures and clips |
| `controls.py` | One node whose fields are the sliders, with `UI_HINTS`; `ui.generate.page_for` builds each tab from a subset of the fields |
| `editor.py` | The window: a non-modal side panel and a `PBRMesh` per part rewritten with `set_vertices` |
| `generate.py` | The same figure as a file, with no window |
| `fetch_data.py` | Sparse checkout of MPFB's data directories (targets, base mesh, rigs) into the user cache |

The data is MakeHuman's, released CC0 1.0 (`LICENSE.md` section C of the MPFB checkout). MPFB's
Python is GPL-3.0 and is neither read nor run. The dark shorts and chest band on an unclothed figure
are painted into the skin texture by a rule over the base mesh, to keep review images plain.

## What the spike shows about the design

- A generated figure is a `CharacterModel`. `export.py`'s file loads with the `Humanoid` resolved,
  all 43 clips present, and the engine's skinned vertices match the editor's CPU skinning to
  4e-7 m at a moment mid-clip (`test_export.py`). `oglc-view person.glb --animation Walk_Loop`
  draws it on the GPU path.
- Every shape shares one set of bone rest rotations (the identity), so one retargeting of the clips
  serves every body; only each body's rest translations and the hips' travel differ.
- Garments follow every slider with no per-garment work beyond a gather.
- The editor skins the body, eyes and every garment on the CPU in about 5 ms (25,000 vertices) on
  top of a 4.5 ms reshape. This path is what the plan's `LiveFigure` replaces on the GPU.

## Measured here (AMD integrated GPU, hidden GLFW window)

| Step | Time |
|---|---|
| Shape the body, targets cached | 4.5 ms |
| Skin body, eyes, hair, outfit and shoes | 5 ms (about 20 ms while the preload thread runs) |
| Retarget all 43 clips | 0.4 s, cached |
| Read one target not yet cached | about 40 ms |
| Read all 348 macro targets | 1.9 s, 200 MB |
| Read one skin (4 MB PNG, resize to 1,024) | about 150 ms |
| Load one garment with its texture | about 100 ms |
| Export a dressed figure with 43 clips | 0.5 s, 8 MB |

The editor reads the macro targets, the 18 skins and the 30 garments on a thread at start. Until it
finishes the status line says "(loading)" and the first change of outfit costs up to a second.

## Review notes

Things to judge by hand, and the ones already visible:

- Height 0 to 1 spans 1.37 m to 2.44 m for an adult man. The slider is unitless, so a world's range
  (a commoner is 1.55 m to 1.9 m) has to be a mapping from metres to the macro.
- The three ancestry sliders are independent and normalised behind the scenes. Moving one does not
  move the others on screen, which reads as a bug.
- The clip selector is a two-arrow cycle through 44 names. A list or a grouped picker is a missing
  widget; so is a tab bar (the tabs are buttons with no selected state).
- Outfit selectors cycle through 12 outfits and 10 hairstyles in the same way. Names are the pack's
  folder names. There are no colour variants, so no accent colour or hair colour control yet.
- Hair and a hat intersect: the hat does not trim the hair under it.
- A garment hides body triangles that have a deleted vertex, which leaves thin skin lines at some
  hems and at the neck.
- The skeleton is the Unreal-style rig. Its thumb and finger bones are rotated by the clips, and the
  hand shapes in the clips come out plausible in a walk and a sprint; no gesture clips were checked.
- Foot contact is not checked: a shorter or longer-legged body plays the same rotations with the
  hips scaled, and a foot can float or sink by a few centimetres. `oglc-gait` would measure it.
- There is no undo, no save, no per-slider reset, no presets and no randomise button.
- Sliders at the extremes of the detail range produce artifacts in the mesh.
- The Animation tab's Playing toggle and Speed slider work on every clip; root motion is removed.
